from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Callable
import pygame

from core.ctb_battle import (
    ActionResult,
    Battler,
    CTBBattleEngine,
    TurnPreviewEntry,
    load_json_data,
)
from engine.scene_manager import BaseScene, SceneManager
from settings import COLORS, CONTROLS, SCREEN_HEIGHT, SCREEN_WIDTH


@dataclass
class FloatingPopup:
    """Floating combat text (damage numbers, heals, or CTB delay indicators)."""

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
    """Octopath-inspired 2D side-view battle scene powered by FFX CTB turn logic."""

    # Staggered stage coordinates (Octopath-style depth formation)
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

    def __init__(
        self,
        manager: SceneManager,
        party: list[Battler] | None = None,
        enemies: list[Battler] | None = None,
        abilities_data: dict[str, Any] | None = None,
        on_battle_end: Callable[[str, dict[str, int]], None] | None = None,
    ) -> None:
        super().__init__(manager)
        self.on_battle_end = on_battle_end

        jobs_data = load_json_data("jobs.json")
        resolved_abilities = abilities_data or load_json_data("abilities.json")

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
        self.engine = CTBBattleEngine(self.party, self.enemies, resolved_abilities)

        # Fonts
        self.title_font = pygame.font.Font(None, 44)
        self.header_font = pygame.font.Font(None, 30)
        self.body_font = pygame.font.Font(None, 24)
        self.small_font = pygame.font.Font(None, 20)

        # UI State: "select_ability" | "select_target" | "enemy_turn" | "battle_over"
        self.state = "select_ability"
        self.selected_ability_idx = 0
        self.selected_target_idx = 0
        self.valid_targets: list[Battler] = []

        # Timing & animation state
        self.anim_time = 0.0
        self.enemy_turn_timer = 0.0
        self.flash_timers: dict[str, float] = {}
        self.popups: list[FloatingPopup] = []
        self.combat_log: list[str] = ["Battle started! Choose an ability."]
        self.battle_outcome: str | None = None
        self.rewards: dict[str, int] = {"xp": 0, "astral_shards": 0}

        # Cached clickable rectangles: list of (ability_index, pygame.Rect)
        self.ability_rects: list[tuple[int, pygame.Rect]] = []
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
            ),
            Battler(
                id="e3",
                name="Aether Wisp",
                team="enemy",
                job_id="spirit",
                level=2,
                max_hp=95,
                hp=95,
                max_mp=40,
                mp=40,
                atk=8,
                defense=8,
                mag=18,
                speed=15,
                abilities=["chrono_bolt", "slow_field"],
                xp_reward=50,
                shard_reward=15,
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
                    f"Victory! Gained {self.rewards['xp']} XP and {self.rewards['astral_shards']} Astral Shards."
                )
            else:
                self._push_log("The party has fallen...")
            return

        active = self.engine.get_active_battler()
        if active is None:
            return

        if active.team == "party":
            self.state = "select_ability"
            self.selected_ability_idx = 0
            self.valid_targets = []
        else:
            self.state = "enemy_turn"
            self.enemy_turn_timer = 0.65

    def _push_log(self, message: str) -> None:
        self.combat_log.append(message)
        if len(self.combat_log) > 3:
            self.combat_log = self.combat_log[-3:]

    def _apply_action_result(self, result: ActionResult) -> None:
        for line in result.logs:
            self._push_log(line.strip())

        for target_id, dmg in result.damage_dealt.items():
            self.flash_timers[target_id] = 0.25
            x, y = self._get_battler_center(target_id)
            self.popups.append(FloatingPopup(f"-{dmg}", x, y - 45, COLORS["red"]))

        for target_id, heal in result.healing_done.items():
            x, y = self._get_battler_center(target_id)
            self.popups.append(FloatingPopup(f"+{heal} HP", x, y - 45, COLORS["green"]))

        for target_id, shift in result.ctb_shifts.items():
            x, y = self._get_battler_center(target_id)
            if shift > 0:
                self.popups.append(FloatingPopup(f"DELAY +{shift}", x, y - 70, COLORS["gold"]))
            elif shift < 0:
                self.popups.append(FloatingPopup(f"HASTE {shift}", x, y - 70, COLORS["blue"]))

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

            if self.state == "select_ability":
                self._handle_ability_input(event)
            elif self.state == "select_target":
                self._handle_target_input(event)

    def _handle_ability_input(self, event: pygame.event.Event) -> None:
        active = self.engine.get_active_battler()
        if not active or active.team != "party":
            return

        # Filter to abilities registered in engine (safely ignores missing IDs)
        abilities = [ab_id for ab_id in active.abilities if ab_id in self.engine.abilities]
        if not abilities:
            return

        self.selected_ability_idx = min(self.selected_ability_idx, len(abilities) - 1)

        if event.type == pygame.KEYDOWN:
            if event.key in CONTROLS["up"]:
                self.selected_ability_idx = (self.selected_ability_idx - 1) % len(abilities)
            elif event.key in CONTROLS["down"]:
                self.selected_ability_idx = (self.selected_ability_idx + 1) % len(abilities)
            elif event.key in CONTROLS["confirm"]:
                self._confirm_ability_choice(active, abilities[self.selected_ability_idx])

        elif event.type == pygame.MOUSEMOTION:
            for ab_idx, rect in self.ability_rects:
                if rect.collidepoint(event.pos):
                    self.selected_ability_idx = ab_idx

        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for ab_idx, rect in self.ability_rects:
                if rect.collidepoint(event.pos):
                    self.selected_ability_idx = ab_idx
                    self._confirm_ability_choice(active, abilities[ab_idx])

    def _confirm_ability_choice(self, active: Battler, ability_id: str) -> None:
        ability = self.engine.abilities[ability_id]
        if active.mp < ability.get("mp_cost", 0):
            self._push_log(f"Not enough MP for {ability['name']}!")
            return

        targets = self.engine.get_valid_targets(active, ability_id)
        if not targets:
            self._push_log("No valid targets available.")
            return

        self.valid_targets = targets
        self.selected_target_idx = 0
        self.state = "select_target"

    def _handle_target_input(self, event: pygame.event.Event) -> None:
        active = self.engine.get_active_battler()
        if not active:
            return

        abilities = [ab_id for ab_id in active.abilities if ab_id in self.engine.abilities]
        ability_id = abilities[self.selected_ability_idx]
        ability = self.engine.abilities[ability_id]
        is_multi = ability["target"] in ("all_enemies", "all_allies", "self")

        if event.type == pygame.KEYDOWN:
            if event.key in CONTROLS["cancel"]:
                self.state = "select_ability"
                self.valid_targets = []
            elif not is_multi and (event.key in CONTROLS["up"] or event.key in CONTROLS["left"]):
                self.selected_target_idx = (self.selected_target_idx - 1) % len(self.valid_targets)
            elif not is_multi and (event.key in CONTROLS["down"] or event.key in CONTROLS["right"]):
                self.selected_target_idx = (self.selected_target_idx + 1) % len(self.valid_targets)
            elif event.key in CONTROLS["confirm"]:
                self._execute_player_turn(active, ability_id)

        elif event.type == pygame.MOUSEMOTION and not is_multi:
            for idx, target in enumerate(self.valid_targets):
                rect = self.battler_rects.get(target.id)
                if rect and rect.collidepoint(event.pos):
                    self.selected_target_idx = idx

        elif event.type == pygame.MOUSEBUTTONDOWN:
            if event.button == 3:
                self.state = "select_ability"
                self.valid_targets = []
            elif event.button == 1:
                if is_multi:
                    self._execute_player_turn(active, ability_id)
                else:
                    for idx, target in enumerate(self.valid_targets):
                        rect = self.battler_rects.get(target.id)
                        if rect and rect.collidepoint(event.pos):
                            self.selected_target_idx = idx
                            self._execute_player_turn(active, ability_id)
                            break

    def _execute_player_turn(self, active: Battler, ability_id: str) -> None:
        target = self.valid_targets[self.selected_target_idx]
        result = self.engine.execute_ability(active.id, ability_id, target.id)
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
    # RENDERING
    # ==========================================================================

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
        """Octopath-inspired moody twilight horizon and tiled stone arena floor."""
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
            if not member.is_alive:
                continue
            cx, cy = self.PARTY_SLOTS[idx % len(self.PARTY_SLOTS)]
            is_active = active is not None and active.id == member.id
            is_targeted = member.id in highlighted_target_ids
            rect = self._draw_unit_sprite(surface, member, cx, cy, is_active, is_targeted)
            self.battler_rects[member.id] = rect

    def _get_highlighted_target_ids(self) -> set[str]:
        if self.state != "select_target" or not self.valid_targets:
            return set()
        active = self.engine.get_active_battler()
        if not active:
            return set()
        abilities = [ab_id for ab_id in active.abilities if ab_id in self.engine.abilities]
        ability_id = abilities[self.selected_ability_idx]
        ability = self.engine.abilities[ability_id]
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
        """Render a stylized 2D sprite silhouette, shadow, active ring, and HP bar."""
        bob = int(math.sin(self.anim_time * 4.0 + cx) * (4 if is_active else 2))
        is_enemy = unit.team == "enemy"
        width = 76 if is_enemy else 58
        height = 92 if is_enemy else 84

        shadow_rect = pygame.Rect(cx - width // 2, cy + height // 2 - 10, width, 18)
        pygame.draw.ellipse(surface, (14, 16, 22), shadow_rect)

        if is_active:
            aura_rect = shadow_rect.inflate(18, 8)
            pygame.draw.ellipse(surface, COLORS["gold"], aura_rect, width=3)

        if unit.id in self.flash_timers:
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

        body_rect = pygame.Rect(cx - width // 2, cy - height // 2 + bob, width, height)
        pygame.draw.rect(surface, body_color, body_rect, border_radius=10)
        pygame.draw.rect(surface, (230, 235, 245), body_rect, width=2, border_radius=10)

        eye_x = body_rect.right - 20 if is_enemy else body_rect.left + 10
        pygame.draw.rect(surface, (245, 245, 255), pygame.Rect(eye_x, body_rect.y + 18, 10, 6), border_radius=2)

        name_surf = self.small_font.render(unit.name, True, COLORS["text_light"])
        surface.blit(name_surf, (cx - name_surf.get_width() // 2, body_rect.y - 32))

        bar_w = 84
        bar_rect = pygame.Rect(cx - bar_w // 2, body_rect.y - 14, bar_w, 7)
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
            tip_y = body_rect.y - 40 + bounce
            triangle = [(cx, tip_y), (cx - 10, tip_y - 14), (cx + 10, tip_y - 14)]
            pygame.draw.polygon(surface, COLORS["gold"], triangle)

        return body_rect

    def _draw_ctb_sidebar(self, surface: pygame.Surface) -> None:
        """
        FFX-style Conditional Turn-Based timeline sidebar.
        Shows baseline order vs. live preview when hovering over an ability or target.
        """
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

        abilities = [ab_id for ab_id in active.abilities if ab_id in self.engine.abilities]
        if self.state in ("select_ability", "select_target") and abilities:
            ability_id = abilities[self.selected_ability_idx]
            target_id = None
            if self.state == "select_target" and self.valid_targets:
                target_id = self.valid_targets[self.selected_target_idx].id
            return self.engine.preview_turn_order(
                steps=8,
                preview_ability_id=ability_id,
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
        """Bottom HUD split into Scrollable Ability Menu (left) and Party Status Cards (right)."""
        hud_top = 530
        hud_height = SCREEN_HEIGHT - hud_top - 14

        cmd_panel = pygame.Rect(20, hud_top, 610, hud_height)
        pygame.draw.rect(surface, COLORS["panel_bg"], cmd_panel, border_radius=10)
        pygame.draw.rect(surface, COLORS["panel_border"], cmd_panel, width=2, border_radius=10)

        active = self.engine.get_active_battler()
        self.ability_rects.clear()

        if active and active.team == "party" and self.state in ("select_ability", "select_target"):
            abilities = [ab_id for ab_id in active.abilities if ab_id in self.engine.abilities]
            title_text = f"{active.name}'s Turn — Select Ability"
            if self.state == "select_target":
                title_text = "Select Target (ENTER to Confirm, ESC to Back)"
            header = self.header_font.render(title_text, True, COLORS["gold"])
            surface.blit(header, (cmd_panel.x + 16, cmd_panel.y + 10))

            # Scrollable window showing up to 3 rows comfortably above description footer
            max_visible = 3
            total_abilities = len(abilities)
            scroll_offset = max(0, min(self.selected_ability_idx - 1, total_abilities - max_visible))

            if total_abilities > max_visible:
                scroll_hint = self.small_font.render(
                    f"({self.selected_ability_idx + 1}/{total_abilities})",
                    True,
                    COLORS["text_muted"],
                )
                surface.blit(scroll_hint, (cmd_panel.right - scroll_hint.get_width() - 16, cmd_panel.y + 14))

            for visible_row in range(min(max_visible, total_abilities)):
                ab_idx = scroll_offset + visible_row
                ab_id = abilities[ab_idx]
                ab = self.engine.abilities[ab_id]
                row_rect = pygame.Rect(
                    cmd_panel.x + 14,
                    cmd_panel.y + 42 + visible_row * 34,
                    cmd_panel.width - 28,
                    30,
                )
                self.ability_rects.append((ab_idx, row_rect))

                is_selected = ab_idx == self.selected_ability_idx
                can_afford = active.mp >= ab.get("mp_cost", 0)
                is_summon = ab["name"].startswith("Summon:")

                if is_selected:
                    pygame.draw.rect(surface, (60, 68, 96), row_rect, border_radius=6)
                    pygame.draw.rect(surface, COLORS["gold"], row_rect, width=1, border_radius=6)

                if not can_afford:
                    name_color = COLORS["text_muted"]
                elif is_summon:
                    name_color = COLORS["purple"]
                else:
                    name_color = COLORS["text_light"]

                prefix = "▶ " if is_selected else "   "
                name_surf = self.body_font.render(f"{prefix}{ab['name']}", True, name_color)
                surface.blit(name_surf, (row_rect.x + 8, row_rect.y + 5))

                delay = ab.get("delay_multiplier", 1.0)
                speed_label = "Fast" if delay < 0.9 else ("Slow" if delay > 1.15 else "Normal")
                mp_cost = ab.get("mp_cost", 0)
                meta_text = f"[{speed_label} x{delay:.2f}]   {mp_cost} MP"
                meta_color = COLORS["blue"] if can_afford else COLORS["red"]
                meta_surf = self.small_font.render(meta_text, True, meta_color)
                surface.blit(meta_surf, (row_rect.right - meta_surf.get_width() - 12, row_rect.y + 7))

            if abilities:
                selected_ab = self.engine.abilities[abilities[self.selected_ability_idx]]
                desc_surf = self.small_font.render(selected_ab["description"], True, COLORS["text_muted"])
                surface.blit(desc_surf, (cmd_panel.x + 16, cmd_panel.bottom - 24))
        else:
            wait_surf = self.header_font.render("Enemy Turn...", True, COLORS["text_muted"])
            surface.blit(wait_surf, (cmd_panel.x + 20, cmd_panel.y + 20))

        # Right Panel: Party HP/MP Status Cards (supports 1 to 4 party slots)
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

        box = pygame.Rect(SCREEN_WIDTH // 2 - 270, SCREEN_HEIGHT // 2 - 110, 540, 220)
        pygame.draw.rect(surface, COLORS["panel_bg"], box, border_radius=12)
        border_col = COLORS["gold"] if self.battle_outcome == "victory" else COLORS["red"]
        pygame.draw.rect(surface, border_col, box, width=3, border_radius=12)

        headline = "VICTORY!" if self.battle_outcome == "victory" else "DEFEAT"
        head_surf = self.title_font.render(headline, True, border_col)
        surface.blit(head_surf, head_surf.get_rect(center=(box.centerx, box.y + 48)))

        if self.battle_outcome == "victory":
            reward_text = f"Earned +{self.rewards['xp']} Run XP   |   +{self.rewards['astral_shards']} Astral Shards"
        else:
            reward_text = "Your party was wiped out. Return to begin a new run."
        rew_surf = self.body_font.render(reward_text, True, COLORS["text_light"])
        surface.blit(rew_surf, rew_surf.get_rect(center=(box.centerx, box.y + 112)))

        prompt_surf = self.small_font.render("Press ENTER or Click to Continue", True, COLORS["text_muted"])
        surface.blit(prompt_surf, prompt_surf.get_rect(center=(box.centerx, box.y + 168)))