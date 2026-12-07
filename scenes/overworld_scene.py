from __future__ import annotations

import math
import random
from typing import Any
import pygame

from core.ctb_battle import Battler, load_json_data
from core.meta_state import MetaState
from core.run_state import RunState
from core.world_gen import PointOfInterest, WorldMap, generate_world
from engine.asset_loader import AssetLoader
from engine.scene_manager import BaseScene, SceneManager
from scenes.battle_scene import BattleScene
from scenes.dungeon_scene import DungeonScene
from scenes.inventory_scene import InventoryScene
from scenes.run_end_scene import RunEndScene
from scenes.town_scene import TownScene
from settings import COLORS, CONTROLS, SCREEN_HEIGHT, SCREEN_WIDTH, TILE_SIZE


TERRAIN_COLORS = {
    "water": (34, 78, 128),
    "water_detail": (46, 98, 156),
    "sand": (194, 174, 118),
    "plains": (54, 108, 68),
    "plains_alt": (48, 99, 62),
    "forest": (32, 74, 48),
    "forest_canopy": (24, 58, 37),
    "mountain": (98, 96, 108),
    "mountain_peak": (168, 168, 182),
    "road": (148, 126, 94),
}

POI_COLORS = {
    "town": (245, 197, 66),     # Gold
    "cave": (72, 202, 212),     # Cyan
    "dungeon": (176, 96, 245),  # Purple
}


class OverworldScene(BaseScene):
    """Free-roaming 2D procedural overworld wired to MetaState, RunState, Town, Dungeon, and RunEnd."""

    def __init__(
        self,
        manager: SceneManager,
        seed: int | None = None,
        selected_jobs: list[str] | None = None,
    ) -> None:
        super().__init__(manager)
        self.title_font = pygame.font.Font(None, 32)
        self.body_font = pygame.font.Font(None, 24)
        self.small_font = pygame.font.Font(None, 20)

        self.jobs_data = load_json_data("jobs.json")
        self.items_data = load_json_data("items.json")
        self.equipment_data = load_json_data("equipment.json")
        self.selected_jobs = selected_jobs or ["warrior", "cleric", "chronomancer", "shadowblade"]

        self.meta: MetaState = MetaState.load()
        self.starting_shards: int = self.meta.astral_shards
        self.run: RunState = RunState.start_new_run(
            self.meta,
            selected_jobs=self.selected_jobs,
            jobs_data=self.jobs_data,
            world_seed=seed,
        )
        self.world: WorldMap = generate_world(width=84, height=64, seed=self.run.world_seed)

        self.player_x, self.player_y = self.world.spawn_pos
        self.visual_x = float(self.player_x * TILE_SIZE)
        self.visual_y = float(self.player_y * TILE_SIZE)
        self.facing_left = False
        self.move_timer = 0.0
        self.move_delay = 0.11

        self.cam_x = 0.0
        self.cam_y = 0.0
        self._snap_camera()

        self.minimap_scale = 2
        self.minimap_surface = self._build_minimap_surface()

        self.rng = random.Random(self.world.seed)
        self.anim_time = 0.0

        total_dungeons = sum(1 for p in self.world.pois if p.poi_type == "dungeon")
        self.status_msg = (
            f"Arrived at {self.world.pois[0].name} — Clear all {total_dungeons} Dungeons to win! "
            f"[ENTER: Town/Dungeon | I: Satchel]"
        )

    def _are_all_dungeons_cleared(self) -> bool:
        dungeons = [p for p in self.world.pois if p.poi_type == "dungeon"]
        return len(dungeons) > 0 and all(d.cleared for d in dungeons)

    def _complete_run(self, victory: bool, summary_subtitle: str = "") -> None:
        self.run.finish_run(self.meta, victory=victory)
        shards_earned = max(0, self.meta.astral_shards - self.starting_shards)
        self.manager.switch(
            RunEndScene(
                self.manager,
                run=self.run,
                meta=self.meta,
                world=self.world,
                victory=victory,
                shards_earned=shards_earned,
                summary_subtitle=summary_subtitle,
            )
        )

    def _snap_camera(self) -> None:
        world_px_w = self.world.width * TILE_SIZE
        world_px_h = self.world.height * TILE_SIZE
        target_x = self.visual_x + TILE_SIZE // 2 - SCREEN_WIDTH // 2
        target_y = self.visual_y + TILE_SIZE // 2 - SCREEN_HEIGHT // 2
        self.cam_x = max(0.0, min(float(world_px_w - SCREEN_WIDTH), target_x))
        self.cam_y = max(0.0, min(float(world_px_h - SCREEN_HEIGHT), target_y))

    def _build_minimap_surface(self) -> pygame.Surface:
        s = self.minimap_scale
        surf = pygame.Surface((self.world.width * s, self.world.height * s))
        for y in range(self.world.height):
            for x in range(self.world.width):
                tile = self.world.tiles[y][x]
                color = TERRAIN_COLORS.get(tile, (40, 40, 40))
                surf.fill(color, pygame.Rect(x * s, y * s, s, s))
        return surf

    # ==========================================================================
    # INPUT & MOVEMENT
    # ==========================================================================

    def handle_events(self, events: list[pygame.event.Event]) -> None:
        for event in events:
            if event.type != pygame.KEYDOWN:
                continue

            if event.key in CONTROLS["confirm"]:
                poi = self.world.get_poi_at(self.player_x, self.player_y)
                if poi is not None:
                    self._interact_with_poi(poi)
            elif event.key == pygame.K_i:
                self.manager.push(InventoryScene(self.manager, run=self.run, meta=self.meta))
            elif event.key == pygame.K_h:
                self._quick_use_health_potion()
            elif event.key == pygame.K_b:
                danger = self.world.get_danger_level(self.player_x, self.player_y)
                self._start_battle(danger_level=danger, source_poi=None)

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
        self.status_msg = "No Health Potions in satchel! Visit a Town Shop to buy some."

    def update(self, dt: float) -> None:
        self.anim_time += dt
        self.move_timer = max(0.0, self.move_timer - dt)

        target_vx = float(self.player_x * TILE_SIZE)
        target_vy = float(self.player_y * TILE_SIZE)
        lerp_speed = min(1.0, dt * 18.0)
        self.visual_x += (target_vx - self.visual_x) * lerp_speed
        self.visual_y += (target_vy - self.visual_y) * lerp_speed

        world_px_w = self.world.width * TILE_SIZE
        world_px_h = self.world.height * TILE_SIZE
        desired_cam_x = self.visual_x + TILE_SIZE // 2 - SCREEN_WIDTH // 2
        desired_cam_y = self.visual_y + TILE_SIZE // 2 - SCREEN_HEIGHT // 2
        desired_cam_x = max(0.0, min(float(world_px_w - SCREEN_WIDTH), desired_cam_x))
        desired_cam_y = max(0.0, min(float(world_px_h - SCREEN_HEIGHT), desired_cam_y))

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
            if self.world.is_walkable(nx, ny):
                self.player_x, self.player_y = nx, ny
                self.move_timer = self.move_delay
                self._on_step_tile()

    def _on_step_tile(self) -> None:
        poi = self.world.get_poi_at(self.player_x, self.player_y)
        if poi is not None:
            if poi.poi_type == "town":
                self.status_msg = f"{poi.name} (Town) — Press ENTER to visit Inn, Shop, Alchemy & Shrine"
            elif poi.cleared:
                self.status_msg = f"{poi.name} (Cleared) — Press ENTER to Delve Again"
            else:
                self.status_msg = f"{poi.name} (Danger Lv.{poi.danger_level}) — Press ENTER to Enter"
            return

        tile = self.world.get_tile(self.player_x, self.player_y)
        danger = self.world.get_danger_level(self.player_x, self.player_y)
        self.status_msg = f"Terrain: {tile.capitalize()} | Danger Lv.{danger} | Coords: ({self.player_x}, {self.player_y})"

        chance = self.world.get_encounter_chance(self.player_x, self.player_y)
        if chance > 0.0 and self.rng.random() < chance:
            self.status_msg = "Ambushed by wilderness monsters!"
            self._start_battle(danger_level=danger, source_poi=None)

    # ==========================================================================
    # POI INTERACTIONS & BATTLE LAUNCHING
    # ==========================================================================

    def _interact_with_poi(self, poi: PointOfInterest) -> None:
        if poi.poi_type == "town":
            self.manager.push(
                TownScene(
                    self.manager,
                    poi=poi,
                    run=self.run,
                    meta=self.meta,
                    on_town_exit=lambda msg: setattr(self, "status_msg", msg),
                )
            )
        elif poi.poi_type in ("cave", "dungeon"):
            def handle_dungeon_exit(msg: str) -> None:
                if self._are_all_dungeons_cleared():
                    self._complete_run(
                        victory=True,
                        summary_subtitle=f"Conquered {poi.name} and cleared every Dungeon on Seed #{self.world.seed}!",
                    )
                else:
                    self.status_msg = msg

            def handle_dungeon_defeat() -> None:
                self._complete_run(
                    victory=False,
                    summary_subtitle=f"Your party was defeated inside {poi.name}.",
                )

            self.manager.push(
                DungeonScene(
                    self.manager,
                    poi=poi,
                    run=self.run,
                    meta=self.meta,
                    on_dungeon_exit=handle_dungeon_exit,
                    on_party_defeat=handle_dungeon_defeat,
                )
            )

    def _start_battle(self, danger_level: int, source_poi: PointOfInterest | None) -> None:
        enemies = self._build_encounter_enemies(danger_level, source_poi)
        merged_abilities = self.run.build_battle_abilities()

        def handle_battle_end(outcome: str, rewards: dict[str, Any]) -> None:
            if outcome == "victory":
                xp = int(rewards.get("xp", 0))
                jp_bonus = int(rewards.get("jp", 0))
                shards = int(rewards.get("astral_shards", 0))
                dropped_items: dict[str, int] = rewards.get("items", {})
                dropped_equipment: list[str] = rewards.get("equipment", [])
                gold_earned = 15 * danger_level + (35 * danger_level if source_poi else 0)
                poi_type = source_poi.poi_type if source_poi is not None else None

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
                if source_poi is not None:
                    source_poi.cleared = True

                if self._are_all_dungeons_cleared():
                    self._complete_run(
                        victory=True,
                        summary_subtitle=f"Cleared every Dungeon on Seed #{self.world.seed}!",
                    )
                    return

                loot_parts = [f"+{qty} {self.items_data[iid]['name']}" for iid, qty in dropped_items.items()]
                loot_parts.extend(
                    [f"[GEAR] {self.equipment_data[gid]['name']}" for gid in dropped_equipment if gid in self.equipment_data]
                )
                loot_str = f" | Loot: {', '.join(loot_parts)}" if loot_parts else ""
                note_suffix = f" ({' | '.join(notes)})" if notes else ""
                self.status_msg = (
                    f"Victory! +{xp} XP, +{gold_earned}g, +{shards} Shards{loot_str}{note_suffix}"
                )
            else:
                self._complete_run(
                    victory=False,
                    summary_subtitle="Your party fell in a wilderness ambush.",
                )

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

    def _build_encounter_enemies(
        self, danger_level: int, source_poi: PointOfInterest | None
    ) -> list[Battler]:
        scale = 1.18 ** max(0, danger_level - 1)
        beast_gear_drop = "mythril_saber" if danger_level >= 3 else "twin_dirks"
        spirit_gear_drop = "chrono_orb" if danger_level >= 3 else "oak_staff"

        enemies = [
            Battler(
                id="e1",
                name=f"Wild Stalker Lv.{danger_level}",
                team="enemy",
                job_id="beast",
                level=danger_level,
                max_hp=int(105 * scale),
                hp=int(105 * scale),
                max_mp=20,
                mp=20,
                atk=int(15 * scale),
                defense=int(9 * scale),
                mag=6,
                speed=12 + danger_level,
                abilities=["quick_jab", "slash"],
                xp_reward=40 * danger_level,
                shard_reward=10 * danger_level,
                jp_reward=8 * danger_level,
                weaknesses=["sword", "fire"],
                max_shields=2 + min(2, danger_level // 2),
                drop_table=[
                    {"item_id": "beast_fang", "chance": 0.55},
                    {"item_id": "crimson_herb", "chance": 0.35},
                    {"item_id": "health_potion", "chance": 0.20},
                    {"item_id": beast_gear_drop, "chance": 0.16},
                ],
            ),
            Battler(
                id="e2",
                name=f"Aether Wisp Lv.{danger_level}",
                team="enemy",
                job_id="spirit",
                level=danger_level,
                max_hp=int(90 * scale),
                hp=int(90 * scale),
                max_mp=35,
                mp=35,
                atk=9,
                defense=int(8 * scale),
                mag=int(16 * scale),
                speed=13 + danger_level,
                abilities=["chrono_bolt", "slow_field"],
                xp_reward=45 * danger_level,
                shard_reward=12 * danger_level,
                jp_reward=9 * danger_level,
                weaknesses=["light", "time"],
                max_shields=2 + min(2, danger_level // 2),
                drop_table=[
                    {"item_id": "aether_dust", "chance": 0.55},
                    {"item_id": "mana_tonic", "chance": 0.20},
                    {"item_id": spirit_gear_drop, "chance": 0.16},
                ],
            ),
        ]
        return enemies

        if source_poi is not None:
            boss_title = "Dungeon Warden" if source_poi.poi_type == "dungeon" else "Cavern Alpha"
            boss_mult = 1.45 if source_poi.poi_type == "dungeon" else 1.25
            enemies.append(
                Battler(
                    id="e_boss",
                    name=f"{boss_title} Lv.{danger_level}",
                    team="enemy",
                    job_id="construct",
                    level=danger_level,
                    max_hp=int(150 * scale * boss_mult),
                    hp=int(150 * scale * boss_mult),
                    max_mp=30,
                    mp=30,
                    atk=int(18 * scale * boss_mult),
                    defense=int(12 * scale),
                    mag=int(12 * scale),
                    speed=10 + danger_level,
                    abilities=["delay_strike", "lionheart_cleave"],
                    xp_reward=80 * danger_level,
                    shard_reward=25 * danger_level,
                    jp_reward=18 * danger_level,
                    drop_table=[
                        {"item_id": "golem_core", "chance": 0.85},
                        {"item_id": "aether_elixir", "chance": 0.40},
                        {"item_id": "titan_gauntlets", "chance": 0.35},
                    ],
                )
            )
        return enemies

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
        surface.fill(TERRAIN_COLORS["water"])

        start_col = max(0, int(self.cam_x // TILE_SIZE))
        end_col = min(self.world.width, int((self.cam_x + SCREEN_WIDTH) // TILE_SIZE) + 2)
        start_row = max(0, int(self.cam_y // TILE_SIZE))
        end_row = min(self.world.height, int((self.cam_y + SCREEN_HEIGHT) // TILE_SIZE) + 2)

        for row in range(start_row, end_row):
            for col in range(start_col, end_col):
                screen_x = int(col * TILE_SIZE - self.cam_x)
                screen_y = int(row * TILE_SIZE - self.cam_y)
                self._draw_terrain_tile(surface, self.world.tiles[row][col], col, row, screen_x, screen_y)

        self._draw_pois(surface, start_col, end_col, start_row, end_row)
        self._draw_player(surface)
        self._draw_hud(surface)
        self._draw_minimap(surface)

    def _draw_terrain_tile(
        self,
        surface: pygame.Surface,
        terrain: str,
        col: int,
        row: int,
        sx: int,
        sy: int,
    ) -> None:
        rect = pygame.Rect(sx, sy, TILE_SIZE, TILE_SIZE)

        if terrain == "plains":
            color = TERRAIN_COLORS["plains"] if (col + row) % 2 == 0 else TERRAIN_COLORS["plains_alt"]
            pygame.draw.rect(surface, color, rect)
        elif terrain == "water":
            pygame.draw.rect(surface, TERRAIN_COLORS["water"], rect)
            if (col + row) % 3 == 0:
                wave_offset = int(math.sin(self.anim_time * 2.5 + col) * 3)
                pygame.draw.line(
                    surface,
                    TERRAIN_COLORS["water_detail"],
                    (sx + 8 + wave_offset, sy + 20),
                    (sx + 26 + wave_offset, sy + 20),
                    2,
                )
        elif terrain == "forest":
            pygame.draw.rect(surface, TERRAIN_COLORS["forest"], rect)
            pygame.draw.circle(surface, TERRAIN_COLORS["forest_canopy"], (sx + 14, sy + 16), 9)
            pygame.draw.circle(surface, TERRAIN_COLORS["forest_canopy"], (sx + 26, sy + 22), 10)
        elif terrain == "mountain":
            pygame.draw.rect(surface, TERRAIN_COLORS["plains_alt"], rect)
            peak = [(sx + TILE_SIZE // 2, sy + 5), (sx + 5, sy + TILE_SIZE - 5), (sx + TILE_SIZE - 5, sy + TILE_SIZE - 5)]
            snow = [(sx + TILE_SIZE // 2, sy + 5), (sx + 13, sy + 17), (sx + TILE_SIZE - 13, sy + 17)]
            pygame.draw.polygon(surface, TERRAIN_COLORS["mountain"], peak)
            pygame.draw.polygon(surface, TERRAIN_COLORS["mountain_peak"], snow)
        else:
            pygame.draw.rect(surface, TERRAIN_COLORS.get(terrain, COLORS["grass"]), rect)

    def _draw_pois(
        self,
        surface: pygame.Surface,
        start_col: int,
        end_col: int,
        start_row: int,
        end_row: int,
    ) -> None:
        for poi in self.world.pois:
            if not (start_col <= poi.x < end_col and start_row <= poi.y < end_row):
                continue

            sx = int(poi.x * TILE_SIZE - self.cam_x)
            sy = int(poi.y * TILE_SIZE - self.cam_y)
            color = COLORS["text_muted"] if poi.cleared else POI_COLORS[poi.poi_type]

            marker_rect = pygame.Rect(sx + 4, sy + 4, TILE_SIZE - 8, TILE_SIZE - 8)
            if poi.poi_type == "town":
                pygame.draw.rect(surface, color, marker_rect, border_radius=6)
                pygame.draw.rect(surface, COLORS["bg_dark"], marker_rect, width=2, border_radius=6)
            elif poi.poi_type == "cave":
                pygame.draw.circle(surface, color, (sx + TILE_SIZE // 2, sy + TILE_SIZE // 2), TILE_SIZE // 2 - 4)
                pygame.draw.circle(surface, COLORS["bg_dark"], (sx + TILE_SIZE // 2, sy + TILE_SIZE // 2), 6)
            elif poi.poi_type == "dungeon":
                cx, cy = sx + TILE_SIZE // 2, sy + TILE_SIZE // 2
                diamond = [(cx, sy + 3), (sx + TILE_SIZE - 3, cy), (cx, sy + TILE_SIZE - 3), (sx + 3, cy)]
                pygame.draw.polygon(surface, color, diamond)
                pygame.draw.polygon(surface, COLORS["bg_dark"], diamond, width=2)

            tag_text = f"{poi.name} (Lv.{poi.danger_level})" if poi.poi_type != "town" else poi.name
            label_surf = self.small_font.render(tag_text, True, COLORS["text_light"])
            bg_pill = pygame.Rect(
                sx + TILE_SIZE // 2 - label_surf.get_width() // 2 - 6,
                sy - 20,
                label_surf.get_width() + 12,
                18,
            )
            pygame.draw.rect(surface, (20, 22, 30), bg_pill, border_radius=4)
            surface.blit(label_surf, (bg_pill.x + 6, bg_pill.y + 2))

    def _draw_player(self, surface: pygame.Surface) -> None:
        sx = int(self.visual_x - self.cam_x)
        sy = int(self.visual_y - self.cam_y)
        bob = int(math.sin(self.anim_time * 7.0) * 2)

        pygame.draw.ellipse(surface, (16, 18, 24), pygame.Rect(sx + 8, sy + TILE_SIZE - 10, TILE_SIZE - 16, 8))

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
        # Leave a clean 12px gap before the minimap frame on the top-right
        mm_w = self.minimap_surface.get_width()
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

        party_bar = pygame.Rect(14, SCREEN_HEIGHT - 54, SCREEN_WIDTH - 28, 40)
        pygame.draw.rect(surface, COLORS["panel_bg"], party_bar, border_radius=8)
        pygame.draw.rect(surface, COLORS["panel_border"], party_bar, width=1, border_radius=8)

        party_summary = " | ".join(
            f"{m.name} Lv.{m.level} [J.{self.run.get_job_level(m.job_id)}] ({m.hp}/{m.max_hp} HP)"
            for m in self.run.party
        )
        p_surf = self.small_font.render(party_summary, True, COLORS["text_light"])
        surface.blit(p_surf, (party_bar.x + 14, party_bar.y + 12))

        dungeons_total = sum(1 for p in self.world.pois if p.poi_type == "dungeon")
        dungeons_done = sum(1 for p in self.world.pois if p.poi_type == "dungeon" and p.cleared)
        meta_surf = self.small_font.render(
            f"Dungeons: {dungeons_done}/{dungeons_total}   Gold: {self.run.gold}g   "
            f"Shards: {self.meta.astral_shards}   [I: Satchel] [H: Heal]",
            True,
            COLORS["gold"],
        )
        surface.blit(meta_surf, (party_bar.right - meta_surf.get_width() - 14, party_bar.y + 12))

    def _draw_minimap(self, surface: pygame.Surface) -> None:
        mm_w = self.minimap_surface.get_width()
        mm_h = self.minimap_surface.get_height()
        frame = pygame.Rect(SCREEN_WIDTH - mm_w - 22, 14, mm_w + 8, mm_h + 24)

        pygame.draw.rect(surface, COLORS["panel_bg"], frame, border_radius=8)
        pygame.draw.rect(surface, COLORS["panel_border"], frame, width=2, border_radius=8)

        map_x = frame.x + 4
        map_y = frame.y + 4
        surface.blit(self.minimap_surface, (map_x, map_y))

        s = self.minimap_scale
        for poi in self.world.pois:
            col = COLORS["text_muted"] if poi.cleared else POI_COLORS[poi.poi_type]
            pygame.draw.rect(surface, col, pygame.Rect(map_x + poi.x * s - 1, map_y + poi.y * s - 1, 4, 4))

        if int(self.anim_time * 4) % 2 == 0:
            pygame.draw.rect(
                surface,
                (255, 255, 255),
                pygame.Rect(map_x + self.player_x * s - 1, map_y + self.player_y * s - 1, 4, 4),
            )

        legend = self.small_font.render("Town  Cave  Dungeon", True, COLORS["text_muted"])
        surface.blit(legend, (frame.x + 12, map_y + mm_h + 3))