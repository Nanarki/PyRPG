from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Callable
import pygame

from core.ctb_battle import (
    ActionResult,
    Battler,
    CTBBattleEngine,
    DEFEND_DELAY_MULTIPLIER,
    TurnPreviewEntry,
    load_json_data,
)
from engine.asset_loader import AssetLoader
from engine.scene_manager import BaseScene, SceneManager
from settings import COLORS, CONTROLS, SCREEN_HEIGHT, SCREEN_WIDTH


@dataclass
class FloatingPopup:
    text: str
    x: float
    y: float
    color: tuple[int, int, int]
    timer: float = 1.15
    vy: float = -38.0

    def update(self, dt: float) -> None:
        self.y += self.vy * dt
        self.timer -= dt

    @property
    def is_expired(self) -> bool:
        return self.timer <= 0.0


class BattleScene(BaseScene):
    """Octopath-inspired 2D side-view battle scene with pixel-art PNG sprites and FFX CTB logic."""

    ENEMY_SLOTS = [
        (300, 235),
        (210, 325),
        (335, 395),
        (230, 465),
    ]
    PARTY_SLOTS = [
        (930, 240),
        (1015, 325),
        (910, 400),
        (1000, 470),
    ]

    COMMAND_MODES = ("abilities", "items", "defend")

    def __init__(
        self,
        manager: SceneManager,
        party: list[Battler] | None = None,
        enemies: list[Battler] | None = None,
        abilities_data: dict[str, Any] | None = None,
        inventory: dict[str, int] | None = None,
        on_battle_end: Callable[[str, dict[str, Any]], None] | None = None,
        on_party_action: Callable[[str, int], list[str]] | None = None,
    ) -> None:
        super().__init__(manager)
        self.on_battle_end = on_battle_end
        self.on_party_action = on_party_action

        jobs_data = load_json_data("jobs.json")
        resolved_abilities = abilities_data or load_json_data("abilities.json")
        items_data = load_json_data("items.json")
        equipment_data = load_json_data("equipment.json")
        resolved_inventory = inventory if inventory is not None else {"health_potion": 2, "mana_tonic": 1}

        if party is None:
            party = [
                Battler.from_job("p1", "Alden", "warrior", jobs_data, level=2, team="party"),
                Battler.from_job("p2", "Lyra", "chronomancer", jobs_data, level=2, team="party"),
                Battler.from_job("p3", "Sera", "cleric", jobs_data, level=2, team="party"),
            ]

        if enemies is None:
            enemies = self._create_demo_enemies()

        self.party = party
        self.enemies = enemies
        self.engine = CTBBattleEngine(
            self.party,
            self.enemies,
            abilities_data=resolved_abilities,
            items_data=items_data,
            equipment_data=equipment_data,
            inventory=resolved_inventory,
        )

        self.title_font = pygame.font.Font(None, 44)
        self.header_font = pygame.font.Font(None, 28)
        self.body_font = pygame.font.Font(None, 24)
        self.small_font = pygame.font.Font(None, 20)

        self.command_mode = "abilities"
        self.state = "select_command"
        self.selected_command_idx = 0
        self.selected_target_idx = 0
        self.valid_targets: list[Battler] = []

        self.anim_time = 0.0
        self.enemy_turn_timer = 0.0
        self.flash_timers: dict[str, float] = {}
        self.popups: list[FloatingPopup] = []
        self.combat_log: list[str] = ["Battle started! Choose an Ability, Item, or press [D] to Defend."]
        self.battle_outcome: str | None = None
        self.rewards: dict[str, Any] = {"xp": 0, "jp": 0, "astral_shards": 0, "items": {}, "equipment": []}

        self.command_rects: list[tuple[int, pygame.Rect]] = []
        self.tab_ability_rect = pygame.Rect(34, 538, 108, 28)
        self.tab_item_rect = pygame.Rect(148, 538, 108, 28)
        self.tab_defend_rect = pygame.Rect(262, 538, 108, 28)
        self.battler_rects: dict[str, pygame.Rect] = {}

        self._prepare_next_turn()

    @staticmethod
    def _create_demo_enemies() -> list[Battler]:
        return [
            Battler(
                id="e1",
                name="Clockwork Hound",
                team="enemy",
                job_id="beast",
                level=2,
                max_hp=125,
                hp=125,
                max_mp=20,
                mp=20,
                atk=16,
                defense=9,
                mag=6,
                speed=13,
                abilities=["quick_jab", "slash"],
                xp_reward=45,
                shard_reward=12,
                jp_reward=12,
                drop_table=[
                    {"item_id": "beast_fang", "chance": 0.65},
                    {"item_id": "twin_dirks", "chance": 0.25},
                ],
            ),
            Battler(
                id="e2",
                name="Ruin Golem",
                team="enemy",
                job_id="construct",
                level=2,
                max_hp=175,
                hp=175,
                max_mp=15,
                mp=15,
                atk=20,
                defense=14,
                mag=5,
                speed=8,
                abilities=["slash", "delay_strike"],
                xp_reward=65,
                shard_reward=18,
                jp_reward=16,
                drop_table=[
                    {"item_id": "golem_core", "chance": 0.5},
                    {"item_id": "titan_gauntlets", "chance": 0.25},
                ],
            ),
        ]

    # ==========================================================================
    # TURN FLOW MANAGEMENT
    # ==========================================================================

    def _prepare_next_turn(self) -> None:
        outcome = self.engine.is_battle_over()
        if outcome is not None:
            self.battle_outcome = outcome
            self.state = "battle_over"
            if outcome == "victory":
                self.rewards = self.engine.calculate_rewards()
                self._push_log(
                    f"Victory! +{self.rewards['xp']} XP, +{self.rewards['astral_shards']} Astral Shards."
                )
            else:
                self._push_log("The party has fallen...")
            return

        active = self.engine.get_active_battler()
        if active is None:
            return

        if active.team == "party":
            active.is_defending = False
            self.state = "select_command"
            self.command_mode = "abilities"
            self.selected_command_idx = 0
            self.valid_targets = []
        else:
            active.is_defending = False
            self.state = "enemy_turn"
            self.enemy_turn_timer = 0.65

    def _push_log(self, message: str) -> None:
        self.combat_log.append(message)
        if len(self.combat_log) > 3:
            self.combat_log = self.combat_log[-3:]

    def _apply_action_result(self, result: ActionResult) -> None:
        for line in result.logs:
            self._push_log(line.strip())

        if result.jp_gained > 0 and self.on_party_action:
            jp_notes = self.on_party_action(result.actor_job_id, result.jp_gained)
            for note in jp_notes:
                self._push_log(f"★ {note}")

        for target_id, dmg in result.damage_dealt.items():
            self.flash_timers[target_id] = 0.25
            x, y = self._get_battler_center(target_id)
            self.popups.append(FloatingPopup(f"-{dmg}", x, y - 45, COLORS["red"]))

        for target_id, heal in result.healing_done.items():
            x, y = self._get_battler_center(target_id)
            self.popups.append(FloatingPopup(f"+{heal} HP", x, y - 45, COLORS["green"]))

        for target_id, mp_gain in result.mp_restored.items():
            x, y = self._get_battler_center(target_id)
            self.popups.append(FloatingPopup(f"+{mp_gain} MP", x, y - 65, COLORS["blue"]))

        for target_id, shift in result.ctb_shifts.items():
            x, y = self._get_battler_center(target_id)
            if shift > 0:
                self.popups.append(FloatingPopup(f"DELAY +{shift}", x, y - 70, COLORS["gold"]))
            elif shift < 0:
                self.popups.append(FloatingPopup(f"HASTE {shift}", x, y - 70, COLORS["blue"]))

    def _get_current_command_ids(self, active: Battler) -> list[str]:
        if self.command_mode == "defend":
            return ["defend"]
        if self.command_mode == "items":
            return self.engine.get_usable_consumables()
        return [ab_id for ab_id in active.abilities if ab_id in self.engine.abilities]

    def _toggle_command_mode(self, new_mode: str | None = None, step: int = 1) -> None:
        if new_mode is not None:
            self.command_mode = new_mode
        else:
            idx = self.COMMAND_MODES.index(self.command_mode)
            self.command_mode = self.COMMAND_MODES[(idx + step) % len(self.COMMAND_MODES)]
        self.selected_command_idx = 0

    # ==========================================================================
    # INPUT HANDLING (KEYBOARD + MOUSE)
    # ==========================================================================

    def handle_events(self, events: list[pygame.event.Event]) -> None:
        for event in events:
            if self.state == "battle_over":
                if event.type == pygame.KEYDOWN and (
                    event.key in CONTROLS["confirm"] or event.key in CONTROLS["cancel"]
                ):
                    if self.on_battle_end and self.battle_outcome:
                        self.on_battle_end(self.battle_outcome, self.rewards)
                    self.manager.pop()
                elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    if self.on_battle_end and self.battle_outcome:
                        self.on_battle_end(self.battle_outcome, self.rewards)
                    self.manager.pop()
                return

            if self.state == "select_command":
                self._handle_command_input(event)
            elif self.state == "select_target":
                self._handle_target_input(event)

    def _handle_command_input(self, event: pygame.event.Event) -> None:
        active = self.engine.get_active_battler()
        if not active or active.team != "party":
            return

        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_d:
                self._execute_defend_turn(active)
                return
            if event.key == pygame.K_TAB or event.key in CONTROLS["right"]:
                self._toggle_command_mode(step=1)
                return
            if event.key in CONTROLS["left"]:
                self._toggle_command_mode(step=-1)
                return

        commands = self._get_current_command_ids(active)
        if commands:
            self.selected_command_idx = min(self.selected_command_idx, len(commands) - 1)

        if event.type == pygame.KEYDOWN:
            if not commands:
                return
            if event.key in CONTROLS["up"]:
                self.selected_command_idx = (self.selected_command_idx - 1) % len(commands)
            elif event.key in CONTROLS["down"]:
                self.selected_command_idx = (self.selected_command_idx + 1) % len(commands)
            elif event.key in CONTROLS["confirm"]:
                self._confirm_command_choice(active, commands[self.selected_command_idx])

        elif event.type == pygame.MOUSEMOTION:
            for cmd_idx, rect in self.command_rects:
                if rect.collidepoint(event.pos):
                    self.selected_command_idx = cmd_idx

        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.tab_ability_rect.collidepoint(event.pos):
                self._toggle_command_mode("abilities")
                return
            if self.tab_item_rect.collidepoint(event.pos):
                self._toggle_command_mode("items")
                return
            if self.tab_defend_rect.collidepoint(event.pos):
                self._toggle_command_mode("defend")
                return
            for cmd_idx, rect in self.command_rects:
                if rect.collidepoint(event.pos) and commands:
                    self.selected_command_idx = cmd_idx
                    self._confirm_command_choice(active, commands[cmd_idx])
                    break

    def _confirm_command_choice(self, active: Battler, command_id: str) -> None:
        if self.command_mode == "defend" or command_id == "defend":
            self._execute_defend_turn(active)
            return

        if self.command_mode == "items":
            item = self.engine.items[command_id]
            targets = self.engine.get_valid_item_targets(active, command_id)
            if not targets:
                self._push_log(f"No valid target for {item['name']}!")
                return
            self.valid_targets = targets
            self.selected_target_idx = 0
            self.state = "select_target"
        else:
            ability = self.engine.abilities[command_id]
            if active.mp < ability.get("mp_cost", 0):
                self._push_log(f"Not enough MP for {ability['name']}! (Use Items or [D] Defend)")
                return
            targets = self.engine.get_valid_targets(active, command_id)
            if not targets:
                self._push_log("No valid targets available.")
                return
            self.valid_targets = targets
            self.selected_target_idx = 0
            self.state = "select_target"

    def _execute_defend_turn(self, active: Battler) -> None:
        result = self.engine.execute_defend(active.id)
        self._apply_action_result(result)
        self.valid_targets = []
        self._prepare_next_turn()

    def _handle_target_input(self, event: pygame.event.Event) -> None:
        active = self.engine.get_active_battler()
        if not active:
            return

        commands = self._get_current_command_ids(active)
        command_id = commands[self.selected_command_idx]
        is_multi = False
        if self.command_mode == "abilities":
            ability = self.engine.abilities[command_id]
            is_multi = ability["target"] in ("all_enemies", "all_allies", "self")

        if event.type == pygame.KEYDOWN:
            if event.key in CONTROLS["cancel"]:
                self.state = "select_command"
                self.valid_targets = []
            elif not is_multi and (event.key in CONTROLS["up"] or event.key in CONTROLS["left"]):
                self.selected_target_idx = (self.selected_target_idx - 1) % len(self.valid_targets)
            elif not is_multi and (event.key in CONTROLS["down"] or event.key in CONTROLS["right"]):
                self.selected_target_idx = (self.selected_target_idx + 1) % len(self.valid_targets)
            elif event.key in CONTROLS["confirm"]:
                self._execute_player_turn(active, command_id)

        elif event.type == pygame.MOUSEMOTION and not is_multi:
            for idx, target in enumerate(self.valid_targets):
                rect = self.battler_rects.get(target.id)
                if rect and rect.collidepoint(event.pos):
                    self.selected_target_idx = idx

        elif event.type == pygame.MOUSEBUTTONDOWN:
            if event.button == 3:
                self.state = "select_command"
                self.valid_targets = []
            elif event.button == 1:
                if is_multi:
                    self._execute_player_turn(active, command_id)
                else:
                    for idx, target in enumerate(self.valid_targets):
                        rect = self.battler_rects.get(target.id)
                        if rect and rect.collidepoint(event.pos):
                            self.selected_target_idx = idx
                            self._execute_player_turn(active, command_id)
                            break

    def _execute_player_turn(self, active: Battler, command_id: str) -> None:
        target = self.valid_targets[self.selected_target_idx]
        if self.command_mode == "items":
            result = self.engine.execute_item(active.id, command_id, target.id)
        else:
            result = self.engine.execute_ability(active.id, command_id, target.id)
        self._apply_action_result(result)
        self.valid_targets = []
        self._prepare_next_turn()

    # ==========================================================================
    # UPDATE LOOP
    # ==========================================================================

    def update(self, dt: float) -> None:
        self.anim_time += dt

        for popup in self.popups:
            popup.update(dt)
        self.popups = [p for p in self.popups if not p.is_expired]

        for unit_id in list(self.flash_timers.keys()):
            self.flash_timers[unit_id] -= dt
            if self.flash_timers[unit_id] <= 0:
                del self.flash_timers[unit_id]

        if self.state == "enemy_turn":
            self.enemy_turn_timer -= dt
            if self.enemy_turn_timer <= 0:
                active = self.engine.get_active_battler()
                if active and active.team == "enemy":
                    ab_id, tgt_id = self.engine.choose_enemy_action(active.id)
                    result = self.engine.execute_ability(active.id, ab_id, tgt_id)
                    self._apply_action_result(result)
                self._prepare_next_turn()

    # ==========================================================================
    # SPRITE RESOLUTION & RENDERING
    # ==========================================================================

    def _resolve_unit_sprite(self, unit: Battler) -> pygame.Surface | None:
        """Resolve a PNG sprite from assets/sprites/ for a party member, enemy, or boss."""
        if unit.team == "party":
            return AssetLoader.get_sprite(f"{unit.job_id}.png")

        is_boss = (
            unit.id == "e_boss"
            or unit.job_id == "boss"
            or "Warden" in unit.name
            or "Alpha" in unit.name
        )
        if is_boss:
            boss_sprite = AssetLoader.get_sprite("enemy_boss.png")
            if boss_sprite is not None:
                return boss_sprite

        return AssetLoader.get_sprite(f"enemy_{unit.job_id}.png")

    def _get_battler_center(self, battler_id: str) -> tuple[int, int]:
        for idx, enemy in enumerate(self.enemies):
            if enemy.id == battler_id:
                return self.ENEMY_SLOTS[idx % len(self.ENEMY_SLOTS)]
        for idx, member in enumerate(self.party):
            if member.id == battler_id:
                return self.PARTY_SLOTS[idx % len(self.PARTY_SLOTS)]
        return (SCREEN_WIDTH // 2, SCREEN_HEIGHT // 2)

    def draw(self, surface: pygame.Surface) -> None:
        self._draw_backdrop(surface)
        self._draw_combatants(surface)
        self._draw_ctb_sidebar(surface)
        self._draw_combat_log(surface)
        self._draw_bottom_hud(surface)
        self._draw_popups(surface)

        if self.state == "battle_over":
            self._draw_battle_over_overlay(surface)

    def _draw_backdrop(self, surface: pygame.Surface) -> None:
        surface.fill((18, 20, 30))

        pygame.draw.rect(surface, (26, 30, 46), pygame.Rect(0, 0, SCREEN_WIDTH, 210))
        pygame.draw.line(surface, (58, 66, 94), (0, 210), (SCREEN_WIDTH, 210), 2)

        arena_rect = pygame.Rect(0, 210, SCREEN_WIDTH, 320)
        pygame.draw.rect(surface, (32, 36, 48), arena_rect)

        for y in (260, 325, 400, 485):
            pygame.draw.line(surface, (44, 50, 66), (0, y), (SCREEN_WIDTH, y), 1)
        for x in range(120, SCREEN_WIDTH, 180):
            pygame.draw.line(surface, (40, 45, 60), (x, 210), (x - 60, 530), 1)

    def _draw_combatants(self, surface: pygame.Surface) -> None:
        active = self.engine.get_active_battler()
        highlighted_target_ids = self._get_highlighted_target_ids()
        self.battler_rects.clear()

        for idx, enemy in enumerate(self.enemies):
            if not enemy.is_alive:
                continue
            cx, cy = self.ENEMY_SLOTS[idx % len(self.ENEMY_SLOTS)]
            is_active = active is not None and active.id == enemy.id
            is_targeted = enemy.id in highlighted_target_ids
            rect = self._draw_unit_sprite(surface, enemy, cx, cy, is_active, is_targeted)
            self.battler_rects[enemy.id] = rect

        for idx, member in enumerate(self.party):
            is_targeted = member.id in highlighted_target_ids
            if not member.is_alive and not is_targeted:
                continue
            cx, cy = self.PARTY_SLOTS[idx % len(self.PARTY_SLOTS)]
            is_active = active is not None and active.id == member.id
            rect = self._draw_unit_sprite(surface, member, cx, cy, is_active, is_targeted)
            self.battler_rects[member.id] = rect

    def _get_highlighted_target_ids(self) -> set[str]:
        if self.state != "select_target" or not self.valid_targets:
            return set()
        active = self.engine.get_active_battler()
        if not active:
            return set()
        commands = self._get_current_command_ids(active)
        if not commands:
            return set()
        command_id = commands[self.selected_command_idx]
        if self.command_mode == "abilities":
            ability = self.engine.abilities[command_id]
            if ability["target"] in ("all_enemies", "all_allies", "self"):
                return {t.id for t in self.valid_targets}
        return {self.valid_targets[self.selected_target_idx].id}

    def _draw_unit_sprite(
        self,
        surface: pygame.Surface,
        unit: Battler,
        cx: int,
        cy: int,
        is_active: bool,
        is_targeted: bool,
    ) -> pygame.Rect:
        bob = int(math.sin(self.anim_time * 4.0 + cx) * (4 if is_active else 2)) if unit.is_alive else 0
        is_enemy = unit.team == "enemy"

        sprite = self._resolve_unit_sprite(unit)
        if sprite is not None:
            width, height = sprite.get_size()
        else:
            width = 76 if is_enemy else 58
            height = 92 if is_enemy else 84

        # Ground contact shadow anchored to unit feet
        shadow_w = max(54, int(width * 0.85))
        shadow_rect = pygame.Rect(cx - shadow_w // 2, cy + height // 2 - 10, shadow_w, 18)
        pygame.draw.ellipse(surface, (14, 16, 22), shadow_rect)

        if is_active:
            aura_rect = shadow_rect.inflate(18, 8)
            pygame.draw.ellipse(surface, COLORS["gold"], aura_rect, width=3)

        if unit.is_defending and unit.is_alive:
            guard_rect = shadow_rect.inflate(14, 6)
            pygame.draw.ellipse(surface, COLORS["blue"], guard_rect, width=2)

        body_rect = pygame.Rect(cx - width // 2, cy - height // 2 + bob, width, height)

        if sprite is not None:
            if not unit.is_alive:
                render_surf = AssetLoader.get_ko_sprite(sprite)
            elif unit.id in self.flash_timers:
                render_surf = AssetLoader.get_white_flash(sprite)
            else:
                render_surf = sprite
            surface.blit(render_surf, body_rect.topleft)
        else:
            # Automatic fallback to procedural shapes if PNG is missing
            if not unit.is_alive:
                body_color = (70, 72, 82)
            elif unit.id in self.flash_timers:
                body_color = (255, 255, 255)
            elif is_enemy:
                body_color = (195, 68, 74) if unit.job_id != "construct" else (140, 120, 165)
            else:
                job_colors = {
                    "warrior": (72, 138, 235),
                    "chronomancer": (156, 96, 235),
                    "cleric": (76, 196, 142),
                    "shadowblade": (90, 102, 135),
                }
                body_color = job_colors.get(unit.job_id, COLORS["blue"])

            pygame.draw.rect(surface, body_color, body_rect, border_radius=10)
            outline_col = COLORS["blue"] if unit.is_defending else (230, 235, 245)
            pygame.draw.rect(surface, outline_col, body_rect, width=3 if unit.is_defending else 2, border_radius=10)

            if unit.is_alive:
                eye_x = body_rect.right - 20 if is_enemy else body_rect.left + 10
                pygame.draw.rect(surface, (245, 245, 255), pygame.Rect(eye_x, body_rect.y + 18, 10, 6), border_radius=2)

        guard_tag = " [GUARD]" if unit.is_defending else ""
        name_col = COLORS["blue"] if unit.is_defending else COLORS["text_light"]
        name_surf = self.small_font.render(f"{unit.name}{guard_tag}", True, name_col)
        surface.blit(name_surf, (cx - name_surf.get_width() // 2, body_rect.y - 30))

        bar_w = 84
        bar_rect = pygame.Rect(cx - bar_w // 2, body_rect.y - 12, bar_w, 7)
        pygame.draw.rect(surface, (20, 22, 30), bar_rect)
        hp_ratio = max(0.0, unit.hp / max(1, unit.max_hp))
        fill_color = COLORS["green"] if hp_ratio > 0.35 else COLORS["red"]
        pygame.draw.rect(
            surface,
            fill_color,
            pygame.Rect(bar_rect.x, bar_rect.y, int(bar_w * hp_ratio), bar_rect.height),
        )

        if is_targeted:
            bounce = int(math.sin(self.anim_time * 10.0) * 4)
            tip_y = body_rect.y - 38 + bounce
            triangle = [(cx, tip_y), (cx - 10, tip_y - 14), (cx + 10, tip_y - 14)]
            pygame.draw.polygon(surface, COLORS["gold"], triangle)

        return body_rect

    def _draw_ctb_sidebar(self, surface: pygame.Surface) -> None:
        panel = pygame.Rect(SCREEN_WIDTH - 275, 16, 255, 305)
        pygame.draw.rect(surface, COLORS["panel_bg"], panel, border_radius=10)
        pygame.draw.rect(surface, COLORS["panel_border"], panel, width=2, border_radius=10)

        header = self.header_font.render("CTB Turn Order", True, COLORS["gold"])
        surface.blit(header, (panel.x + 16, panel.y + 12))

        baseline = self.engine.preview_turn_order(steps=8)
        preview = self._get_live_ctb_preview(baseline)

        baseline_first_pos: dict[str, int] = {}
        for idx, entry in enumerate(baseline):
            if entry.battler_id not in baseline_first_pos:
                baseline_first_pos[entry.battler_id] = idx

        preview_seen: set[str] = set()
        for idx, entry in enumerate(preview):
            row_y = panel.y + 48 + idx * 30
            row_rect = pygame.Rect(panel.x + 12, row_y, panel.width - 24, 25)

            is_now = idx == 0
            bg_color = (62, 68, 92) if is_now else (42, 46, 64)
            pygame.draw.rect(surface, bg_color, row_rect, border_radius=5)

            badge_color = COLORS["blue"] if entry.team == "party" else COLORS["red"]
            pygame.draw.rect(surface, badge_color, pygame.Rect(row_rect.x + 4, row_rect.y + 4, 6, 17), border_radius=2)

            label_prefix = "NOW " if is_now else f"{idx + 1}. "
            text_color = COLORS["gold"] if is_now else COLORS["text_light"]
            name_surf = self.small_font.render(f"{label_prefix}{entry.name}", True, text_color)
            surface.blit(name_surf, (row_rect.x + 16, row_rect.y + 4))

            if entry.battler_id not in preview_seen:
                preview_seen.add(entry.battler_id)
                old_idx = baseline_first_pos.get(entry.battler_id, idx)
                delta = old_idx - idx
                if delta > 0:
                    shift_surf = self.small_font.render(f"▲{delta}", True, COLORS["green"])
                    surface.blit(shift_surf, (row_rect.right - 34, row_rect.y + 4))
                elif delta < 0:
                    shift_surf = self.small_font.render(f"▼{abs(delta)}", True, COLORS["red"])
                    surface.blit(shift_surf, (row_rect.right - 34, row_rect.y + 4))

    def _get_live_ctb_preview(self, baseline: list[TurnPreviewEntry]) -> list[TurnPreviewEntry]:
        active = self.engine.get_active_battler()
        if not active or active.team != "party":
            return baseline

        if self.state in ("select_command", "select_target"):
            if self.command_mode == "defend":
                return self.engine.preview_turn_order(steps=8, preview_defend=True)

            commands = self._get_current_command_ids(active)
            if commands:
                command_id = commands[self.selected_command_idx]
                if self.command_mode == "items":
                    return self.engine.preview_turn_order(steps=8, preview_item_id=command_id)
                target_id = None
                if self.state == "select_target" and self.valid_targets:
                    target_id = self.valid_targets[self.selected_target_idx].id
                return self.engine.preview_turn_order(
                    steps=8,
                    preview_ability_id=command_id,
                    preview_target_id=target_id,
                )
        return baseline

    def _draw_combat_log(self, surface: pygame.Surface) -> None:
        log_panel = pygame.Rect(20, 16, 620, 86)
        pygame.draw.rect(surface, COLORS["panel_bg"], log_panel, border_radius=8)
        pygame.draw.rect(surface, COLORS["panel_border"], log_panel, width=1, border_radius=8)

        for idx, line in enumerate(self.combat_log):
            color = COLORS["text_light"] if idx == len(self.combat_log) - 1 else COLORS["text_muted"]
            surf = self.small_font.render(line, True, color)
            surface.blit(surf, (log_panel.x + 14, log_panel.y + 10 + idx * 24))

    def _draw_bottom_hud(self, surface: pygame.Surface) -> None:
        hud_top = 530
        hud_height = SCREEN_HEIGHT - hud_top - 14

        cmd_panel = pygame.Rect(20, hud_top, 610, hud_height)
        pygame.draw.rect(surface, COLORS["panel_bg"], cmd_panel, border_radius=10)
        pygame.draw.rect(surface, COLORS["panel_border"], cmd_panel, width=2, border_radius=10)

        active = self.engine.get_active_battler()
        self.command_rects.clear()

        if active and active.team == "party" and self.state in ("select_command", "select_target"):
            ab_active = self.command_mode == "abilities"
            it_active = self.command_mode == "items"
            df_active = self.command_mode == "defend"

            pygame.draw.rect(surface, (62, 70, 98) if ab_active else (38, 42, 58), self.tab_ability_rect, border_radius=6)
            if ab_active:
                pygame.draw.rect(surface, COLORS["gold"], self.tab_ability_rect, width=1, border_radius=6)
            ab_lbl = self.small_font.render("Abilities", True, COLORS["gold"] if ab_active else COLORS["text_muted"])
            surface.blit(ab_lbl, ab_lbl.get_rect(center=self.tab_ability_rect.center))

            usable_count = sum(
                qty for iid, qty in self.engine.inventory.items()
                if iid in self.engine.items and self.engine.items[iid].get("category") == "consumable"
            )
            pygame.draw.rect(surface, (62, 70, 98) if it_active else (38, 42, 58), self.tab_item_rect, border_radius=6)
            if it_active:
                pygame.draw.rect(surface, COLORS["green"], self.tab_item_rect, width=1, border_radius=6)
            it_lbl = self.small_font.render(
                f"Items ({usable_count})",
                True,
                COLORS["green"] if it_active else COLORS["text_muted"],
            )
            surface.blit(it_lbl, it_lbl.get_rect(center=self.tab_item_rect.center))

            pygame.draw.rect(surface, (62, 70, 98) if df_active else (38, 42, 58), self.tab_defend_rect, border_radius=6)
            if df_active:
                pygame.draw.rect(surface, COLORS["blue"], self.tab_defend_rect, width=1, border_radius=6)
            df_lbl = self.small_font.render(
                "Defend [D]",
                True,
                COLORS["blue"] if df_active else COLORS["text_muted"],
            )
            surface.blit(df_lbl, df_lbl.get_rect(center=self.tab_defend_rect.center))

            hint_txt = f"{active.name} [TAB: Switch]" if self.state == "select_command" else "Pick Target [ESC: Back]"
            hint_surf = self.small_font.render(hint_txt, True, COLORS["text_light"])
            surface.blit(hint_surf, (cmd_panel.right - hint_surf.get_width() - 16, cmd_panel.y + 14))

            if self.command_mode == "defend":
                row_rect = pygame.Rect(cmd_panel.x + 14, cmd_panel.y + 46, cmd_panel.width - 28, 36)
                self.command_rects.append((0, row_rect))
                pygame.draw.rect(surface, (60, 68, 96), row_rect, border_radius=6)
                pygame.draw.rect(surface, COLORS["blue"], row_rect, width=1, border_radius=6)

                mp_gain = max(3, active.max_mp // 10)
                name_surf = self.body_font.render(
                    f"▶ Defend Stance (Halve Damage + Recover {mp_gain} MP)",
                    True,
                    COLORS["blue"],
                )
                surface.blit(name_surf, (row_rect.x + 10, row_rect.y + 8))

                meta_surf = self.small_font.render(
                    f"[Fast x{DEFEND_DELAY_MULTIPLIER:.2f}]   0 MP",
                    True,
                    COLORS["gold"],
                )
                surface.blit(meta_surf, (row_rect.right - meta_surf.get_width() - 12, row_rect.y + 10))

                desc_surf = self.small_font.render(
                    "Reduces incoming damage by 50% until next turn and restores minor MP.",
                    True,
                    COLORS["text_muted"],
                )
                surface.blit(desc_surf, (cmd_panel.x + 16, cmd_panel.bottom - 24))
            else:
                commands = self._get_current_command_ids(active)
                if not commands:
                    empty_msg = "No consumable potions in satchel! Press [D] to Defend or TAB for Abilities."
                    empty_surf = self.body_font.render(empty_msg, True, COLORS["text_muted"])
                    surface.blit(empty_surf, (cmd_panel.x + 18, cmd_panel.y + 62))
                else:
                    max_visible = 3
                    total_cmds = len(commands)
                    scroll_offset = max(0, min(self.selected_command_idx - 1, total_cmds - max_visible))

                    for visible_row in range(min(max_visible, total_cmds)):
                        cmd_idx = scroll_offset + visible_row
                        cmd_id = commands[cmd_idx]
                        row_rect = pygame.Rect(
                            cmd_panel.x + 14,
                            cmd_panel.y + 42 + visible_row * 34,
                            cmd_panel.width - 28,
                            30,
                        )
                        self.command_rects.append((cmd_idx, row_rect))

                        is_selected = cmd_idx == self.selected_command_idx
                        if is_selected:
                            pygame.draw.rect(surface, (60, 68, 96), row_rect, border_radius=6)
                            pygame.draw.rect(surface, COLORS["gold"], row_rect, width=1, border_radius=6)

                        prefix = "▶ " if is_selected else "   "
                        if self.command_mode == "items":
                            item = self.engine.items[cmd_id]
                            qty = self.engine.inventory.get(cmd_id, 0)
                            name_surf = self.body_font.render(f"{prefix}{item['name']}", True, COLORS["green"])
                            surface.blit(name_surf, (row_rect.x + 8, row_rect.y + 5))

                            delay = item.get("delay_multiplier", 0.75)
                            meta_surf = self.small_font.render(f"[Fast x{delay:.2f}]   x{qty}", True, COLORS["gold"])
                            surface.blit(meta_surf, (row_rect.right - meta_surf.get_width() - 12, row_rect.y + 7))
                        else:
                            ab = self.engine.abilities[cmd_id]
                            can_afford = active.mp >= ab.get("mp_cost", 0)
                            is_summon = ab["name"].startswith("Summon:")
                            name_col = (
                                COLORS["text_muted"]
                                if not can_afford
                                else (COLORS["purple"] if is_summon else COLORS["text_light"])
                            )
                            name_surf = self.body_font.render(f"{prefix}{ab['name']}", True, name_col)
                            surface.blit(name_surf, (row_rect.x + 8, row_rect.y + 5))

                            delay = ab.get("delay_multiplier", 1.0)
                            speed_label = "Fast" if delay < 0.9 else ("Slow" if delay > 1.15 else "Normal")
                            mp_cost = ab.get("mp_cost", 0)
                            meta_surf = self.small_font.render(
                                f"[{speed_label} x{delay:.2f}]   {mp_cost} MP",
                                True,
                                COLORS["blue"] if can_afford else COLORS["red"],
                            )
                            surface.blit(meta_surf, (row_rect.right - meta_surf.get_width() - 12, row_rect.y + 7))

                    current_id = commands[self.selected_command_idx]
                    desc = (
                        self.engine.items[current_id]["description"]
                        if self.command_mode == "items"
                        else self.engine.abilities[current_id]["description"]
                    )
                    desc_surf = self.small_font.render(desc, True, COLORS["text_muted"])
                    surface.blit(desc_surf, (cmd_panel.x + 16, cmd_panel.bottom - 24))
        else:
            wait_surf = self.header_font.render("Enemy Turn...", True, COLORS["text_muted"])
            surface.blit(wait_surf, (cmd_panel.x + 20, cmd_panel.y + 20))

        status_panel = pygame.Rect(646, hud_top, SCREEN_WIDTH - 666, hud_height)
        pygame.draw.rect(surface, COLORS["panel_bg"], status_panel, border_radius=10)
        pygame.draw.rect(surface, COLORS["panel_border"], status_panel, width=2, border_radius=10)

        card_spacing = 40 if len(self.party) >= 4 else 52
        card_height = 36 if len(self.party) >= 4 else 46

        for idx, member in enumerate(self.party):
            card_y = status_panel.y + 10 + idx * card_spacing
            card_rect = pygame.Rect(status_panel.x + 12, card_y, status_panel.width - 24, card_height)
            is_active = active is not None and active.id == member.id

            pygame.draw.rect(surface, (42, 47, 65), card_rect, border_radius=6)
            if is_active:
                pygame.draw.rect(surface, COLORS["gold"], card_rect, width=2, border_radius=6)

            name_color = COLORS["text_light"] if member.is_alive else COLORS["red"]
            name_surf = self.body_font.render(f"{member.name} (Lv.{member.level})", True, name_color)
            surface.blit(name_surf, (card_rect.x + 12, card_rect.y + (card_height - 18) // 2))

            hp_x = card_rect.x + 215
            self._draw_stat_bar(
                surface,
                hp_x,
                card_rect.y + 5,
                165,
                11,
                member.hp,
                member.max_hp,
                COLORS["green"],
                f"HP {member.hp}/{member.max_hp}",
            )

            mp_x = card_rect.x + 395
            self._draw_stat_bar(
                surface,
                mp_x,
                card_rect.y + 5,
                165,
                11,
                member.mp,
                member.max_mp,
                COLORS["blue"],
                f"MP {member.mp}/{member.max_mp}",
            )

    def _draw_stat_bar(
        self,
        surface: pygame.Surface,
        x: int,
        y: int,
        w: int,
        h: int,
        current: int,
        maximum: int,
        fill_color: tuple[int, int, int],
        label: str,
    ) -> None:
        bg_rect = pygame.Rect(x, y, w, h)
        pygame.draw.rect(surface, (20, 22, 30), bg_rect, border_radius=4)
        ratio = max(0.0, current / max(1, maximum))
        pygame.draw.rect(surface, fill_color, pygame.Rect(x, y, int(w * ratio), h), border_radius=4)
        txt = self.small_font.render(label, True, COLORS["text_light"])
        surface.blit(txt, (x, y + h + 2))

    def _draw_popups(self, surface: pygame.Surface) -> None:
        for popup in self.popups:
            surf = self.header_font.render(popup.text, True, popup.color)
            rect = surf.get_rect(center=(int(popup.x), int(popup.y)))
            surface.blit(surf, rect)

    def _draw_battle_over_overlay(self, surface: pygame.Surface) -> None:
        overlay = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT), pygame.SRCALPHA)
        overlay.fill((10, 12, 18, 185))
        surface.blit(overlay, (0, 0))

        box = pygame.Rect(SCREEN_WIDTH // 2 - 310, SCREEN_HEIGHT // 2 - 135, 620, 270)
        pygame.draw.rect(surface, COLORS["panel_bg"], box, border_radius=12)
        border_col = COLORS["gold"] if self.battle_outcome == "victory" else COLORS["red"]
        pygame.draw.rect(surface, border_col, box, width=3, border_radius=12)

        headline = "VICTORY!" if self.battle_outcome == "victory" else "DEFEAT"
        head_surf = self.title_font.render(headline, True, border_col)
        surface.blit(head_surf, head_surf.get_rect(center=(box.centerx, box.y + 42)))

        if self.battle_outcome == "victory":
            reward_text = f"Earned +{self.rewards['xp']} Run XP   |   +{self.rewards['astral_shards']} Astral Shards"
            rew_surf = self.body_font.render(reward_text, True, COLORS["text_light"])
            surface.blit(rew_surf, rew_surf.get_rect(center=(box.centerx, box.y + 98)))

            dropped_items: dict[str, int] = self.rewards.get("items", {})
            dropped_gear: list[str] = self.rewards.get("equipment", [])
            loot_names = [f"+{qty} {self.engine.items[iid]['name']}" for iid, qty in dropped_items.items()]
            loot_names.extend([f"[GEAR] {self.engine.equipment[gid]['name']}" for gid in dropped_gear])

            if loot_names:
                loot_text = "Drops: " + ", ".join(loot_names)
                if len(loot_text) > 64:
                    loot_text = loot_text[:61] + "..."
                loot_col = COLORS["green"]
            else:
                loot_text = "Drops: None"
                loot_col = COLORS["text_muted"]
            loot_surf = self.body_font.render(loot_text, True, loot_col)
            surface.blit(loot_surf, loot_surf.get_rect(center=(box.centerx, box.y + 138)))
        else:
            rew_surf = self.body_font.render(
                "Your party was wiped out. Return to view your run summary.",
                True,
                COLORS["text_light"],
            )
            surface.blit(rew_surf, rew_surf.get_rect(center=(box.centerx, box.y + 115)))

        prompt_surf = self.small_font.render("Press ENTER or Click to Continue", True, COLORS["text_muted"])
        surface.blit(prompt_surf, prompt_surf.get_rect(center=(box.centerx, box.y + 220)))