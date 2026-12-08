from __future__ import annotations

import math
from typing import Any, Callable
import pygame

from core.ctb_battle import Battler, load_json_data
from core.dungeon_gen import DungeonChest, DungeonEnemy, DungeonMap, generate_dungeon
from core.meta_state import MetaState
from core.run_state import RunState
from core.world_gen import PointOfInterest
from engine.asset_loader import AssetLoader
from engine.scene_manager import BaseScene, SceneManager
from scenes.battle_scene import BattleScene
from scenes.inventory_scene import InventoryScene
from settings import COLORS, CONTROLS, SCREEN_HEIGHT, SCREEN_WIDTH, TILE_SIZE


DUNGEON_COLORS = {
    "void": (14, 15, 22),
    "wall": (58, 62, 78),
    "wall_top": (82, 88, 110),
    "floor": (34, 38, 50),
    "floor_alt": (30, 34, 45),
    "corridor": (42, 46, 60),
    "entrance": (74, 158, 255),
    "exit_stairs": (78, 204, 120),
}


class DungeonScene(BaseScene):
    """Multi-room procedural Cave/Dungeon crawler with PNG sprites, chests, floor drops, and bosses."""

    def __init__(
        self,
        manager: SceneManager,
        poi: PointOfInterest,
        run: RunState,
        meta: MetaState,
        on_dungeon_exit: Callable[[str], None] | None = None,
        on_party_defeat: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(manager)
        self.poi = poi
        self.run = run
        self.meta = meta
        self.on_dungeon_exit = on_dungeon_exit
        self.on_party_defeat = on_party_defeat

        self.title_font = pygame.font.Font(None, 32)
        self.body_font = pygame.font.Font(None, 24)
        self.small_font = pygame.font.Font(None, 20)

        self.jobs_data = load_json_data("jobs.json")
        self.items_data = load_json_data("items.json")
        self.equipment_data = load_json_data("equipment.json")
        self.enemies_data = load_json_data("enemies.json")

        floor_seed = hash((self.run.world_seed, self.poi.id)) & 0x7FFFFFFF
        self.dungeon: DungeonMap = generate_dungeon(
            name=self.poi.name,
            poi_type=self.poi.poi_type,
            danger_level=self.poi.danger_level,
            seed=floor_seed,
        )

        self.player_x, self.player_y = self.dungeon.spawn_pos
        self.visual_x = float(self.player_x * TILE_SIZE)
        self.visual_y = float(self.player_y * TILE_SIZE)
        self.facing_left = False
        self.move_timer = 0.0
        self.move_delay = 0.11

        self.revealed: set[tuple[int, int]] = set()
        self._reveal_around_player(radius=5)

        self.cam_x = 0.0
        self.cam_y = 0.0
        self._snap_camera()

        self.minimap_scale = 3
        self.anim_time = 0.0
        self.status_msg = (
            f"Entered {self.dungeon.name} (Danger Lv.{self.dungeon.danger_level}) — "
            f"Find chests, loot drops, and defeat the Guardian! [I: Satchel]"
        )

    def _reveal_around_player(self, radius: int = 5) -> None:
        for dy in range(-radius, radius + 1):
            for dx in range(-radius, radius + 1):
                if dx * dx + dy * dy <= radius * radius + 2:
                    nx, ny = self.player_x + dx, self.player_y + dy
                    if self.dungeon.in_bounds(nx, ny):
                        self.revealed.add((nx, ny))

    def _snap_camera(self) -> None:
        world_px_w = self.dungeon.width * TILE_SIZE
        world_px_h = self.dungeon.height * TILE_SIZE
        target_x = self.visual_x + TILE_SIZE // 2 - SCREEN_WIDTH // 2
        target_y = self.visual_y + TILE_SIZE // 2 - SCREEN_HEIGHT // 2
        self.cam_x = max(0.0, min(float(max(0, world_px_w - SCREEN_WIDTH)), target_x))
        self.cam_y = max(0.0, min(float(max(0, world_px_h - SCREEN_HEIGHT)), target_y))

    # ==========================================================================
    # INPUT & MOVEMENT
    # ==========================================================================

    def handle_events(self, events: list[pygame.event.Event]) -> None:
        for event in events:
            if event.type != pygame.KEYDOWN:
                continue

            if event.key in CONTROLS["cancel"]:
                self._leave_dungeon(f"Retreated from {self.dungeon.name} back to the overworld.")
                return
            if event.key == pygame.K_i:
                self.manager.push(InventoryScene(self.manager, run=self.run, meta=self.meta))
            elif event.key == pygame.K_h:
                self._quick_use_health_potion()
            elif event.key in CONTROLS["confirm"]:
                self._interact_current_tile()

    def _quick_use_health_potion(self) -> None:
        injured = [m for m in self.run.party if m.is_alive and m.hp < m.max_hp]
        if not injured:
            self.status_msg = "Everyone is already at full HP!"
            return
        most_hurt = min(injured, key=lambda m: m.hp / max(1, m.max_hp))
        for potion_id in ("health_potion", "hi_potion"):
            if self.run.get_item_count(potion_id) > 0:
                _, msg = self.run.use_consumable_on_member(potion_id, most_hurt, self.items_data)
                self.status_msg = msg
                return
        self.status_msg = "No Health Potions remaining in satchel!"

    def _interact_current_tile(self) -> None:
        pos = (self.player_x, self.player_y)
        chest = self.dungeon.get_chest_at(self.player_x, self.player_y)
        if chest is not None and not chest.opened:
            self._open_chest(chest)
            return

        if pos == self.dungeon.exit_pos:
            if self.dungeon.is_boss_defeated:
                self._leave_dungeon(f"Cleared {self.dungeon.name} and ascended back to the overworld!")
            else:
                self.status_msg = "The Exit Stairs are sealed until the Guardian is defeated!"
            return

        if pos == self.dungeon.spawn_pos:
            self._leave_dungeon(f"Exited {self.dungeon.name} via the entrance stairs.")

    def update(self, dt: float) -> None:
        self.anim_time += dt
        self.move_timer = max(0.0, self.move_timer - dt)

        target_vx = float(self.player_x * TILE_SIZE)
        target_vy = float(self.player_y * TILE_SIZE)
        lerp_speed = min(1.0, dt * 18.0)
        self.visual_x += (target_vx - self.visual_x) * lerp_speed
        self.visual_y += (target_vy - self.visual_y) * lerp_speed

        world_px_w = self.dungeon.width * TILE_SIZE
        world_px_h = self.dungeon.height * TILE_SIZE
        desired_cam_x = self.visual_x + TILE_SIZE // 2 - SCREEN_WIDTH // 2
        desired_cam_y = self.visual_y + TILE_SIZE // 2 - SCREEN_HEIGHT // 2
        desired_cam_x = max(0.0, min(float(max(0, world_px_w - SCREEN_WIDTH)), desired_cam_x))
        desired_cam_y = max(0.0, min(float(max(0, world_px_h - SCREEN_HEIGHT)), desired_cam_y))

        cam_lerp = min(1.0, dt * 10.0)
        self.cam_x += (desired_cam_x - self.cam_x) * cam_lerp
        self.cam_y += (desired_cam_y - self.cam_y) * cam_lerp

        if self.move_timer > 0.0:
            return

        keys = pygame.key.get_pressed()
        dx, dy = 0, 0
        if any(keys[k] for k in CONTROLS["up"]):
            dy = -1
        elif any(keys[k] for k in CONTROLS["down"]):
            dy = 1
        elif any(keys[k] for k in CONTROLS["left"]):
            dx = -1
            self.facing_left = True
        elif any(keys[k] for k in CONTROLS["right"]):
            dx = 1
            self.facing_left = False

        if dx != 0 or dy != 0:
            nx = self.player_x + dx
            ny = self.player_y + dy
            if self.dungeon.is_walkable(nx, ny):
                self.player_x, self.player_y = nx, ny
                self.move_timer = self.move_delay
                self._reveal_around_player(radius=5)
                self._on_step_dungeon_tile()

    # ==========================================================================
    # TILE TRIGGERS, CHESTS, FLOOR DROPS & COMBAT
    # ==========================================================================

    def _on_step_dungeon_tile(self) -> None:
        drop = self.dungeon.get_floor_drop_at(self.player_x, self.player_y)
        if drop is not None:
            drop.collected = True
            self.run.add_item(drop.item_id, drop.quantity)
            item_name = self.items_data.get(drop.item_id, {}).get("name", drop.item_id)
            self.status_msg = f"Picked up floor drop: +{drop.quantity} {item_name}!"

        enemy = self.dungeon.get_enemy_at(self.player_x, self.player_y)
        if enemy is not None:
            self._start_dungeon_battle(enemy)
            return

        chest = self.dungeon.get_chest_at(self.player_x, self.player_y)
        if chest is not None and not chest.opened:
            self._open_chest(chest)
            return

        pos = (self.player_x, self.player_y)
        if pos == self.dungeon.exit_pos:
            if self.dungeon.is_boss_defeated:
                self.status_msg = "Exit Stairs unlocked! Press ENTER to ascend back to the overworld."
            else:
                self.status_msg = "Exit Stairs (Sealed) — Defeat the room Guardian first!"
        elif pos == self.dungeon.spawn_pos:
            self.status_msg = "Entrance Stairs — Press ENTER or ESC to return to the overworld."

    def _open_chest(self, chest: DungeonChest) -> None:
        chest.opened = True
        self.run.gold += chest.gold
        if chest.shards > 0:
            self.meta.add_shards(chest.shards)

        loot_labels: list[str] = []
        for item_id, qty in chest.items.items():
            self.run.add_item(item_id, qty)
            item_name = self.items_data.get(item_id, {}).get("name", item_id)
            loot_labels.append(f"+{qty} {item_name}")

        for eq_id in getattr(chest, "equipment", []):
            if eq_id in self.equipment_data:
                self.run.gear_bag.append(eq_id)
                loot_labels.append(f"[GEAR] {self.equipment_data[eq_id]['name']}")

        loot_str = ", ".join(loot_labels) if loot_labels else "No items"
        self.status_msg = (
            f"Opened Chest! +{chest.gold}g, +{chest.shards} Shards, {loot_str}"
        )

    def _start_dungeon_battle(self, dungeon_enemy: DungeonEnemy) -> None:
        enemies = self._build_battle_pack(dungeon_enemy)
        merged_abilities = self.run.build_battle_abilities()

        def handle_battle_end(outcome: str, rewards: dict[str, Any]) -> None:
            if outcome == "victory":
                dungeon_enemy.defeated = True
                xp = int(rewards.get("xp", 0))
                jp_bonus = int(rewards.get("jp", 0))
                shards = int(rewards.get("astral_shards", 0))
                dropped_items: dict[str, int] = rewards.get("items", {})
                dropped_equipment: list[str] = rewards.get("equipment", [])
                gold_earned = (40 if dungeon_enemy.is_boss else 18) * dungeon_enemy.danger_level
                poi_type = self.poi.poi_type if dungeon_enemy.is_boss else None

                notes = self.run.award_battle_victory(
                    xp=xp,
                    shards=shards,
                    gold=gold_earned,
                    jp_bonus=jp_bonus,
                    dropped_items=dropped_items,
                    dropped_equipment=dropped_equipment,
                    meta=self.meta,
                    poi_type=poi_type,
                    jobs_data=self.jobs_data,
                )

                if dungeon_enemy.is_boss:
                    self.poi.cleared = True

                loot_parts = [f"+{qty} {self.items_data[iid]['name']}" for iid, qty in dropped_items.items()]
                loot_parts.extend(
                    [f"[GEAR] {self.equipment_data[gid]['name']}" for gid in dropped_equipment if gid in self.equipment_data]
                )
                loot_str = f" | Drops: {', '.join(loot_parts)}" if loot_parts else ""
                note_suffix = f" ({' | '.join(notes)})" if notes else ""

                if dungeon_enemy.is_boss:
                    self.status_msg = (
                        f"Guardian defeated! Exit Stairs unlocked! +{xp} XP, +{shards} Shards{loot_str}{note_suffix}"
                    )
                else:
                    self.status_msg = (
                        f"Victory! +{xp} XP, +{gold_earned}g, +{shards} Shards{loot_str}{note_suffix}"
                    )
            else:
                self.manager.pop()
                if self.on_party_defeat:
                    self.on_party_defeat()

        self.manager.push(
            BattleScene(
                self.manager,
                party=self.run.party,
                enemies=enemies,
                abilities_data=merged_abilities,
                inventory=self.run.inventory,
                on_battle_end=handle_battle_end,
                on_party_action=lambda job_id, jp: self.run.award_job_points(job_id, jp, self.jobs_data),
            )
        )

    def _build_battle_pack(self, dungeon_enemy: DungeonEnemy) -> list[Battler]:
        lvl = dungeon_enemy.danger_level
        scale = 1.18 ** max(0, lvl - 1)
        is_dungeon = self.poi.poi_type == "dungeon"

        if dungeon_enemy.is_boss:
            boss_mult = 1.55 if is_dungeon else 1.30
            boss_shields = (6 if is_dungeon else 4) + min(2, lvl // 2)
            boss_gear_pool = (
                ["astral_greatsword", "dusk_daggers", "seraph_vestments", "titan_gauntlets"]
                if (lvl >= 3 or is_dungeon)
                else ["mythril_saber", "sanctuary_mace", "hourglass_wand", "titan_gauntlets"]
            )
            chosen_boss_gear = boss_gear_pool[(lvl + self.run.battles_won) % len(boss_gear_pool)]

            guard_tpl = self.enemies_data.get(
                "aether_wisp",
                {
                    "name": "Aether Wisp",
                    "job_id": "spirit",
                    "sprite": "enemy_spirit.png",
                    "hp_mult": 0.9,
                    "atk_mult": 0.7,
                    "def_mult": 0.85,
                    "mag_mult": 1.25,
                    "speed_bonus": 2,
                    "abilities": ["chrono_bolt", "slow_field"],
                    "weaknesses": ["light", "time"],
                    "base_shields": 3,
                    "xp_mult": 1.0,
                    "shard_mult": 1.0,
                    "jp_mult": 1.0,
                    "drop_table": [{"item_id": "aether_dust", "chance": 0.70}],
                },
            )

            return [
                Battler(
                    id="e_guard_1",
                    name=f"{guard_tpl['name']} Lv.{lvl}",
                    team="enemy",
                    job_id=guard_tpl["job_id"],
                    level=lvl,
                    max_hp=int(95 * scale * float(guard_tpl.get("hp_mult", 1.0))),
                    hp=int(95 * scale * float(guard_tpl.get("hp_mult", 1.0))),
                    max_mp=35,
                    mp=35,
                    atk=int(12 * scale * float(guard_tpl.get("atk_mult", 1.0))),
                    defense=int(8 * scale * float(guard_tpl.get("def_mult", 1.0))),
                    mag=int(15 * scale * float(guard_tpl.get("mag_mult", 1.0))),
                    speed=max(6, 11 + lvl + int(guard_tpl.get("speed_bonus", 0))),
                    abilities=list(guard_tpl.get("abilities", ["chrono_bolt"])),
                    xp_reward=int(40 * lvl * float(guard_tpl.get("xp_mult", 1.0))),
                    shard_reward=int(10 * lvl * float(guard_tpl.get("shard_mult", 1.0))),
                    jp_reward=int(9 * lvl * float(guard_tpl.get("jp_mult", 1.0))),
                    weaknesses=list(guard_tpl.get("weaknesses", ["light", "time"])),
                    max_shields=int(guard_tpl.get("base_shields", 3)),
                    drop_table=list(guard_tpl.get("drop_table", [])),
                    sprite_name=guard_tpl.get("sprite"),
                ),
                Battler(
                    id="e_boss",
                    name=dungeon_enemy.name,
                    team="enemy",
                    job_id="construct",
                    level=lvl,
                    max_hp=int(185 * scale * boss_mult),
                    hp=int(185 * scale * boss_mult),
                    max_mp=35,
                    mp=35,
                    atk=int(20 * scale * boss_mult),
                    defense=int(14 * scale),
                    mag=int(14 * scale),
                    speed=11 + lvl,
                    abilities=["delay_strike", "lionheart_cleave"],
                    xp_reward=90 * lvl,
                    shard_reward=28 * lvl,
                    jp_reward=20 * lvl,
                    weaknesses=["sword", "dagger", "time", "light"],
                    max_shields=boss_shields,
                    drop_table=[
                        {"item_id": "golem_core", "chance": 0.90},
                        {"item_id": "aether_elixir", "chance": 0.45},
                        {"item_id": chosen_boss_gear, "chance": 0.65},
                        {"item_id": "chrono_draught", "chance": 0.25 if is_dungeon else 0.0},
                    ],
                    sprite_name="enemy_boss.png",
                ),
            ]

        biome_key = "dungeon" if is_dungeon else "cave"
        pool = [
            edef
            for edef in self.enemies_data.values()
            if biome_key in edef.get("biomes", [])
        ]
        if not pool:
            pool = list(self.enemies_data.values())

        mob_gear_pool = ["iron_blade", "bronze_mace", "oak_staff", "twin_dirks", "iron_cuirass", "scholar_robe"]
        if lvl >= 2:
            mob_gear_pool.extend(["aegis_plate", "shadow_cloak", "swift_boots"])
        chosen_mob_gear = mob_gear_pool[(lvl + dungeon_enemy.x + dungeon_enemy.y) % len(mob_gear_pool)]

        pack_size = 3 if (is_dungeon and lvl >= 2) else 2
        enemies: list[Battler] = []

        for idx in range(pack_size):
            tpl = pool[(idx + dungeon_enemy.x + dungeon_enemy.y) % len(pool)]
            drops = list(tpl.get("drop_table", []))
            if idx == 0:
                drops.append({"item_id": chosen_mob_gear, "chance": 0.28})

            max_hp = int(110 * scale * float(tpl.get("hp_mult", 1.0)))
            display_name = (
                f"{dungeon_enemy.name}"
                if idx == 0 and dungeon_enemy.name.startswith(("Shadow Stalker", "Aether Wisp", "Ruin Sentinel"))
                else f"{tpl['name']} Lv.{lvl}"
            )
            enemies.append(
                Battler(
                    id=f"e{idx + 1}",
                    name=display_name,
                    team="enemy",
                    job_id=tpl["job_id"],
                    level=lvl,
                    max_hp=max_hp,
                    hp=max_hp,
                    max_mp=30,
                    mp=30,
                    atk=int(15 * scale * float(tpl.get("atk_mult", 1.0))),
                    defense=int(9 * scale * float(tpl.get("def_mult", 1.0))),
                    mag=int(13 * scale * float(tpl.get("mag_mult", 1.0))),
                    speed=max(6, 11 + lvl + int(tpl.get("speed_bonus", 0))),
                    abilities=list(tpl.get("abilities", ["slash"])),
                    xp_reward=int(42 * lvl * float(tpl.get("xp_mult", 1.0))),
                    shard_reward=int(11 * lvl * float(tpl.get("shard_mult", 1.0))),
                    jp_reward=int(9 * lvl * float(tpl.get("jp_mult", 1.0))),
                    weaknesses=list(tpl.get("weaknesses", ["sword", "time"])),
                    max_shields=int(tpl.get("base_shields", 3)) + min(2, lvl // 2),
                    drop_table=drops,
                    sprite_name=tpl.get("sprite"),
                )
            )

        return enemies

    def _leave_dungeon(self, exit_msg: str) -> None:
        if self.on_dungeon_exit:
            self.on_dungeon_exit(exit_msg)
        self.manager.pop()

    # ==========================================================================
    # RENDERING
    # ==========================================================================

    @staticmethod
    def _wrap_text_lines(text: str, font: pygame.font.Font, max_width: int) -> list[str]:
        """Wrap text by pixel width so HUD banners never overflow into the minimap."""
        words = text.split(" ")
        lines: list[str] = []
        current = ""

        for word in words:
            candidate = word if not current else f"{current} {word}"
            if font.size(candidate)[0] <= max_width:
                current = candidate
            else:
                if current:
                    lines.append(current)
                current = word

        if current:
            lines.append(current)
        return lines or [text]

    def draw(self, surface: pygame.Surface) -> None:
        surface.fill(DUNGEON_COLORS["void"])

        start_col = max(0, int(self.cam_x // TILE_SIZE))
        end_col = min(self.dungeon.width, int((self.cam_x + SCREEN_WIDTH) // TILE_SIZE) + 2)
        start_row = max(0, int(self.cam_y // TILE_SIZE))
        end_row = min(self.dungeon.height, int((self.cam_y + SCREEN_HEIGHT) // TILE_SIZE) + 2)

        for row in range(start_row, end_row):
            for col in range(start_col, end_col):
                if (col, row) not in self.revealed:
                    continue
                sx = int(col * TILE_SIZE - self.cam_x)
                sy = int(row * TILE_SIZE - self.cam_y)
                self._draw_dungeon_tile(surface, self.dungeon.tiles[row][col], col, row, sx, sy)

        self._draw_entities(surface, start_col, end_col, start_row, end_row)
        self._draw_player(surface)
        self._draw_hud(surface)
        self._draw_minimap(surface)

    def _draw_dungeon_tile(
        self,
        surface: pygame.Surface,
        tile: str,
        col: int,
        row: int,
        sx: int,
        sy: int,
    ) -> None:
        rect = pygame.Rect(sx, sy, TILE_SIZE, TILE_SIZE)
        if tile == "void":
            return

        if tile == "wall":
            pygame.draw.rect(surface, DUNGEON_COLORS["wall"], rect)
            pygame.draw.rect(surface, DUNGEON_COLORS["wall_top"], pygame.Rect(sx, sy, TILE_SIZE, 10))
            pygame.draw.rect(surface, (36, 38, 48), rect, width=1)
        elif tile == "floor":
            color = DUNGEON_COLORS["floor"] if (col + row) % 2 == 0 else DUNGEON_COLORS["floor_alt"]
            pygame.draw.rect(surface, color, rect)
            pygame.draw.rect(surface, (26, 29, 38), rect, width=1)
        elif tile == "corridor":
            pygame.draw.rect(surface, DUNGEON_COLORS["corridor"], rect)
            pygame.draw.rect(surface, (30, 33, 44), rect, width=1)
        elif tile == "entrance":
            pygame.draw.rect(surface, DUNGEON_COLORS["floor"], rect)
            stairs = rect.inflate(-10, -10)
            pygame.draw.rect(surface, DUNGEON_COLORS["entrance"], stairs, border_radius=5)
        elif tile == "exit_stairs":
            pygame.draw.rect(surface, DUNGEON_COLORS["floor"], rect)
            stairs = rect.inflate(-10, -10)
            col_stairs = DUNGEON_COLORS["exit_stairs"] if self.dungeon.is_boss_defeated else COLORS["text_muted"]
            pygame.draw.rect(surface, col_stairs, stairs, border_radius=5)

    def _draw_entities(
        self,
        surface: pygame.Surface,
        start_col: int,
        end_col: int,
        start_row: int,
        end_row: int,
    ) -> None:
        pulse = int(math.sin(self.anim_time * 6.0) * 2)
        for drop in self.dungeon.floor_drops:
            if drop.collected or (drop.x, drop.y) not in self.revealed:
                continue
            if not (start_col <= drop.x < end_col and start_row <= drop.y < end_row):
                continue
            cx = int(drop.x * TILE_SIZE - self.cam_x) + TILE_SIZE // 2
            cy = int(drop.y * TILE_SIZE - self.cam_y) + TILE_SIZE // 2
            pygame.draw.circle(surface, (80, 220, 190), (cx, cy), 8 + pulse)
            pygame.draw.circle(surface, (245, 255, 250), (cx, cy), 4)

        for chest in self.dungeon.chests:
            if (chest.x, chest.y) not in self.revealed:
                continue
            if not (start_col <= chest.x < end_col and start_row <= chest.y < end_row):
                continue
            sx = int(chest.x * TILE_SIZE - self.cam_x)
            sy = int(chest.y * TILE_SIZE - self.cam_y)
            box = pygame.Rect(sx + 7, sy + 10, TILE_SIZE - 14, TILE_SIZE - 16)
            chest_col = (95, 86, 76) if chest.opened else COLORS["gold"]
            pygame.draw.rect(surface, chest_col, box, border_radius=5)
            pygame.draw.rect(surface, (25, 20, 16), box, width=2, border_radius=5)
            if not chest.opened:
                pygame.draw.rect(surface, (255, 250, 220), pygame.Rect(box.centerx - 3, box.centery - 3, 6, 6))

        for enemy in self.dungeon.enemies:
            if enemy.defeated or (enemy.x, enemy.y) not in self.revealed:
                continue
            if not (start_col <= enemy.x < end_col and start_row <= enemy.y < end_row):
                continue
            sx = int(enemy.x * TILE_SIZE - self.cam_x)
            sy = int(enemy.y * TILE_SIZE - self.cam_y)
            bob = int(math.sin(self.anim_time * 5.0 + enemy.x) * 2)

            sprite_name = "enemy_boss.png" if enemy.is_boss else f"enemy_{enemy.archetype}.png"
            target_size = (36, 36) if enemy.is_boss else (30, 34)
            enemy_sprite = AssetLoader.get_sprite(sprite_name, size=target_size)

            if enemy_sprite is not None:
                ox = (TILE_SIZE - enemy_sprite.get_width()) // 2
                oy = (TILE_SIZE - enemy_sprite.get_height()) // 2 + bob
                surface.blit(enemy_sprite, (sx + ox, sy + oy))
            elif enemy.is_boss:
                body = pygame.Rect(sx + 3, sy + 3 + bob, TILE_SIZE - 6, TILE_SIZE - 6)
                pygame.draw.rect(surface, COLORS["purple"], body, border_radius=8)
                pygame.draw.rect(surface, COLORS["gold"], body, width=2, border_radius=8)
            else:
                body = pygame.Rect(sx + 7, sy + 7 + bob, TILE_SIZE - 14, TILE_SIZE - 14)
                pygame.draw.rect(surface, COLORS["red"], body, border_radius=7)
                pygame.draw.rect(surface, (245, 230, 235), body, width=2, border_radius=7)

    def _draw_player(self, surface: pygame.Surface) -> None:
        sx = int(self.visual_x - self.cam_x)
        sy = int(self.visual_y - self.cam_y)
        bob = int(math.sin(self.anim_time * 7.0) * 2)

        pygame.draw.ellipse(surface, (10, 12, 18), pygame.Rect(sx + 8, sy + TILE_SIZE - 10, TILE_SIZE - 16, 8))

        hero_sprite = AssetLoader.get_sprite("overworld_hero.png", flip_x=self.facing_left)
        if hero_sprite is not None:
            offset_x = (TILE_SIZE - hero_sprite.get_width()) // 2
            offset_y = (TILE_SIZE - hero_sprite.get_height()) // 2 - 2 + bob
            surface.blit(hero_sprite, (sx + offset_x, sy + offset_y))
        else:
            body = pygame.Rect(sx + 7, sy + 5 + bob, TILE_SIZE - 14, TILE_SIZE - 12)
            pygame.draw.rect(surface, COLORS["blue"], body, border_radius=8)
            pygame.draw.rect(surface, (245, 248, 255), body, width=2, border_radius=8)

    def _draw_hud(self, surface: pygame.Surface) -> None:
        mm_w = self.dungeon.width * self.minimap_scale
        minimap_left = SCREEN_WIDTH - mm_w - 22
        bar_w = max(400, minimap_left - 26)
        lines = self._wrap_text_lines(self.status_msg, self.body_font, bar_w - 28)

        line_height = 24
        bar_h = max(42, 18 + len(lines) * line_height)
        top_bar = pygame.Rect(14, 14, bar_w, bar_h)
        pygame.draw.rect(surface, COLORS["panel_bg"], top_bar, border_radius=8)
        pygame.draw.rect(surface, COLORS["panel_border"], top_bar, width=1, border_radius=8)

        text_block_h = len(lines) * line_height
        start_y = top_bar.y + (bar_h - text_block_h) // 2 + 2
        for idx, line in enumerate(lines):
            msg_surf = self.body_font.render(line, True, COLORS["text_light"])
            surface.blit(msg_surf, (top_bar.x + 14, start_y + idx * line_height))

        bottom_bar = pygame.Rect(14, SCREEN_HEIGHT - 54, SCREEN_WIDTH - 28, 40)
        pygame.draw.rect(surface, COLORS["panel_bg"], bottom_bar, border_radius=8)
        pygame.draw.rect(surface, COLORS["panel_border"], bottom_bar, width=1, border_radius=8)

        party_summary = " | ".join(
            f"{m.name} Lv.{m.level} [J.{self.run.get_job_level(m.job_id)}] ({m.hp}/{m.max_hp} HP)"
            for m in self.run.party
        )
        p_surf = self.small_font.render(party_summary, True, COLORS["text_light"])
        surface.blit(p_surf, (bottom_bar.x + 14, bottom_bar.y + 12))

        unopened = sum(1 for c in self.dungeon.chests if not c.opened)
        remaining_mobs = sum(1 for e in self.dungeon.enemies if not e.defeated)
        info_txt = (
            f"Chests: {unopened}/{len(self.dungeon.chests)}   "
            f"Foes: {remaining_mobs}   "
            f"Gold: {self.run.gold}g   "
            f"[I: Satchel] [H: Heal] [ESC: Exit]"
        )
        info_surf = self.small_font.render(info_txt, True, COLORS["gold"])
        surface.blit(info_surf, (bottom_bar.right - info_surf.get_width() - 14, bottom_bar.y + 12))

    def _draw_minimap(self, surface: pygame.Surface) -> None:
        s = self.minimap_scale
        mm_w = self.dungeon.width * s
        mm_h = self.dungeon.height * s
        frame = pygame.Rect(SCREEN_WIDTH - mm_w - 22, 14, mm_w + 8, mm_h + 24)

        pygame.draw.rect(surface, COLORS["panel_bg"], frame, border_radius=8)
        pygame.draw.rect(surface, COLORS["panel_border"], frame, width=2, border_radius=8)

        map_x = frame.x + 4
        map_y = frame.y + 4
        pygame.draw.rect(surface, DUNGEON_COLORS["void"], pygame.Rect(map_x, map_y, mm_w, mm_h))

        for (col, row) in self.revealed:
            tile = self.dungeon.tiles[row][col]
            if tile == "void":
                continue
            col_rgb = DUNGEON_COLORS.get(tile, (60, 60, 70))
            pygame.draw.rect(surface, col_rgb, pygame.Rect(map_x + col * s, map_y + row * s, s, s))

        for chest in self.dungeon.chests:
            if not chest.opened and (chest.x, chest.y) in self.revealed:
                pygame.draw.rect(surface, COLORS["gold"], pygame.Rect(map_x + chest.x * s, map_y + chest.y * s, s + 1, s + 1))

        for enemy in self.dungeon.enemies:
            if not enemy.defeated and (enemy.x, enemy.y) in self.revealed:
                e_col = COLORS["purple"] if enemy.is_boss else COLORS["red"]
                pygame.draw.rect(surface, e_col, pygame.Rect(map_x + enemy.x * s, map_y + enemy.y * s, s + 1, s + 1))

        if int(self.anim_time * 4) % 2 == 0:
            pygame.draw.rect(
                surface,
                (255, 255, 255),
                pygame.Rect(map_x + self.player_x * s, map_y + self.player_y * s, s + 1, s + 1),
            )

        legend = self.small_font.render("Chest  Foe  Boss", True, COLORS["text_muted"])
        surface.blit(legend, (frame.x + 12, map_y + mm_h + 3))