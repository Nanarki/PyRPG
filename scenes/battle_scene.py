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
    MAX_BOOST_PER_TURN,
    TurnPreviewEntry,
    load_json_data,
)
from engine.asset_loader import AssetLoader
from engine.scene_manager import BaseScene, SceneManager
from settings import COLORS, CONTROLS, SCREEN_HEIGHT, SCREEN_WIDTH


ELEMENT_BADGES: dict[str, tuple[str, tuple[int, int, int]]] = {
    "sword": ("SWD", (215, 224, 240)),
    "dagger": ("DAG", (165, 215, 195)),
    "staff": ("STF", (195, 165, 120)),
    "time": ("TIM", (176, 118, 255)),
    "light": ("LGT", (255, 232, 120)),
    "fire": ("FIR", (255, 112, 86)),
    "ice": ("ICE", (110, 215, 255)),
    "lightning": ("LTN", (245, 215, 72)),
}


@dataclass
class FloatingPopup:
    text: str
    x: float
    y: float
    color: tuple[int, int, int]
    timer: float = 1.2
    vy: float = -38.0

    def update(self, dt: float) -> None:
        self.y += self.vy * dt
        self.timer -= dt

    @property
    def is_expired(self) -> bool:
        return self.timer <= 0.0


class BattleScene(BaseScene):
    """Octopath-inspired 2D side-view battle scene with Weakness Break, Boost Points, and FFX CTB."""

    ENEMY_SLOTS = [
        (300, 245),
        (205, 335),
        (335, 405),
        (225, 475),
    ]
    PARTY_SLOTS = [
        (890, 245),
        (985, 335),
        (875, 405),
        (970, 475),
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
        self.tiny_font = pygame.font.Font(None, 17)

        self.command_mode = "abilities"
        self.state = "select_command"
        self.selected_command_idx = 0
        self.selected_target_idx = 0
        self.boost_level = 0
        self.valid_targets: list[Battler] = []

        self.anim_time = 0.0
        self.enemy_turn_timer = 0.0
        self.flash_timers: dict[str, float] = {}
        self.popups: list[FloatingPopup] = []
        self.combat_log: list[str] = [
            "Battle started! Hit weaknesses to BREAK shields, and press [E] to Boost!"
        ]
        self.battle_outcome: str | None = None
        self.rewards: dict[str, Any] = {"xp": 0, "jp": 0, "astral_shards": 0, "items": {}, "equipment": []}

        self.command_rects: list[tuple[int, pygame.Rect]] = []
        self.tab_ability_rect = pygame.Rect(34, 538, 96, 28)
        self.tab_item_rect = pygame.Rect(136, 538, 96, 28)
        self.tab_defend_rect = pygame.Rect(238, 538, 96, 28)
        self.boost_minus_rect = pygame.Rect(466, 538, 28, 28)
        self.boost_plus_rect = pygame.Rect(588, 538, 28, 28)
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
                weaknesses=["sword", "dagger"],
                max_shields=3,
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
                weaknesses=["dagger", "time", "light"],
                max_shields=4,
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
        while True:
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

            recovery_msg = self.engine.start_unit_turn(active.id)
            if recovery_msg is not None:
                self._push_log(recovery_msg)
                x, y = self._get_battler_center(active.id)
                self.popups.append(FloatingPopup("RECOVERED", x, y - 50, COLORS["blue"]))
                continue

            self.boost_level = 0
            if active.team == "party":
                self.state = "select_command"
                self.command_mode = "abilities"
                self.selected_command_idx = 0
                self.valid_targets = []
            else:
                self.state = "enemy_turn"
                self.enemy_turn_timer = 0.65
            return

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
                self._push_log(f"* {note}")

        for target_id, dmg in result.damage_dealt.items():
            self.flash_timers[target_id] = 0.25
            x, y = self._get_battler_center(target_id)
            is_weak = target_id in result.weakness_hit_ids
            dmg_col = COLORS["gold"] if is_weak else COLORS["red"]
            prefix = "WEAK -" if is_weak else "-"
            self.popups.append(FloatingPopup(f"{prefix}{dmg}", x, y - 45, dmg_col))

        for target_id in result.broken_ids:
            x, y = self._get_battler_center(target_id)
            self.popups.append(FloatingPopup("BREAK!", x, y - 78, COLORS["gold"]))

        for target_id, chips in result.shield_damage.items():
            if target_id not in result.broken_ids:
                x, y = self._get_battler_center(target_id)
                self.popups.append(FloatingPopup(f"SHIELD -{chips}", x, y - 74, COLORS["blue"]))

        for target_id, heal in result.healing_done.items():
            x, y = self._get_battler_center(target_id)
            self.popups.append(FloatingPopup(f"+{heal} HP", x, y - 45, COLORS["green"]))

        for target_id, mp_gain in result.mp_restored.items():
            x, y = self._get_battler_center(target_id)
            self.popups.append(FloatingPopup(f"+{mp_gain} MP", x, y - 65, COLORS["blue"]))

        for target_id, shift in result.ctb_shifts.items():
            if target_id in result.broken_ids:
                continue
            x, y = self._get_battler_center(target_id)
            if shift > 0:
                self.popups.append(FloatingPopup(f"DELAY +{shift}", x, y - 92, COLORS["gold"]))
            elif shift < 0:
                self.popups.append(FloatingPopup(f"HASTE {shift}", x, y - 92, COLORS["blue"]))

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
        if self.command_mode != "abilities":
            self.boost_level = 0

    def _adjust_boost(self, delta: int) -> None:
        active = self.engine.get_active_battler()
        if not active or active.team != "party" or self.command_mode != "abilities":
            return
        max_avail = min(MAX_BOOST_PER_TURN, active.bp)
        if max_avail <= 0:
            self.boost_level = 0
            return
        self.boost_level = max(0, min(max_avail, self.boost_level + delta))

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
            if event.key in (pygame.K_e, pygame.K_EQUALS, pygame.K_KP_PLUS):
                if self.command_mode == "abilities":
                    max_avail = min(MAX_BOOST_PER_TURN, active.bp)
                    if max_avail > 0:
                        self.boost_level = (self.boost_level + 1) % (max_avail + 1)
                return
            if event.key in (pygame.K_q, pygame.K_MINUS, pygame.K_KP_MINUS):
                self._adjust_boost(-1)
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
            if self.boost_minus_rect.collidepoint(event.pos):
                self._adjust_boost(-1)
                return
            if self.boost_plus_rect.collidepoint(event.pos):
                self._adjust_boost(1)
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
            elif event.key in (pygame.K_e, pygame.K_EQUALS, pygame.K_KP_PLUS):
                self._adjust_boost(1)
            elif event.key in (pygame.K_q, pygame.K_MINUS, pygame.K_KP_MINUS):
                self._adjust_boost(-1)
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
                if self.boost_minus_rect.collidepoint(event.pos):
                    self._adjust_boost(-1)
                    return
                if self.boost_plus_rect.collidepoint(event.pos):
                    self._adjust_boost(1)
                    return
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
            result = self.engine.execute_ability(
                active.id,
                command_id,
                target.id,
                boost_level=self.boost_level,
            )
        self._apply_action_result(result)
        self.valid_targets = []
        self.boost_level = 0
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
        self._draw_combat_log(surface)
        self._draw_ctb_bar(surface)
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
        bob = (
            int(math.sin(self.anim_time * 4.0 + cx) * (4 if is_active else 2))
            if (unit.is_alive and not unit.is_broken)
            else 0
        )
        is_enemy = unit.team == "enemy"

        sprite = self._resolve_unit_sprite(unit)
        if sprite is not None:
            width, height = sprite.get_size()
        else:
            width = 76 if is_enemy else 58
            height = 92 if is_enemy else 84

        shadow_w = max(54, int(width * 0.85))
        shadow_rect = pygame.Rect(cx - shadow_w // 2, cy + height // 2 - 10, shadow_w, 18)
        pygame.draw.ellipse(surface, (14, 16, 22), shadow_rect)

        if is_active:
            aura_pad = 18 + self.boost_level * 4
            aura_col = (110, 235, 255) if self.boost_level > 0 else COLORS["gold"]
            aura_rect = shadow_rect.inflate(aura_pad, 8 + self.boost_level * 2)
            pygame.draw.ellipse(surface, aura_col, aura_rect, width=3)

        if unit.is_defending and unit.is_alive:
            guard_rect = shadow_rect.inflate(14, 6)
            pygame.draw.ellipse(surface, COLORS["blue"], guard_rect, width=2)

        body_rect = pygame.Rect(cx - width // 2, cy - height // 2 + bob, width, height)

        if sprite is not None:
            if not unit.is_alive or unit.is_broken:
                render_surf = AssetLoader.get_ko_sprite(sprite)
            elif unit.id in self.flash_timers:
                render_surf = AssetLoader.get_white_flash(sprite)
            else:
                render_surf = sprite
            surface.blit(render_surf, body_rect.topleft)
        else:
            if not unit.is_alive or unit.is_broken:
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

        # Enemy Shield Count + Weakness Badges strip beneath feet
        if is_enemy and unit.is_alive:
            self._draw_enemy_weakness_strip(surface, unit, cx, body_rect.bottom + 6)

        if is_targeted:
            bounce = int(math.sin(self.anim_time * 10.0) * 4)
            tip_y = body_rect.y - 38 + bounce
            triangle = [(cx, tip_y), (cx - 10, tip_y - 14), (cx + 10, tip_y - 14)]
            pygame.draw.polygon(surface, COLORS["gold"], triangle)

        return body_rect

    def _draw_enemy_weakness_strip(
        self,
        surface: pygame.Surface,
        enemy: Battler,
        cx: int,
        top_y: int,
    ) -> None:
        if enemy.is_broken:
            brk_rect = pygame.Rect(cx - 42, top_y, 84, 18)
            pygame.draw.rect(surface, (110, 32, 38), brk_rect, border_radius=4)
            pygame.draw.rect(surface, COLORS["gold"], brk_rect, width=1, border_radius=4)
            brk_surf = self.tiny_font.render("BROKEN!", True, COLORS["gold"])
            surface.blit(brk_surf, brk_surf.get_rect(center=brk_rect.center))
            return

        # Shield badge + 28px badge per weakness
        badge_w = 28
        shield_w = 26
        gap = 3
        total_w = shield_w + gap + len(enemy.weaknesses) * (badge_w + gap) - gap
        start_x = cx - total_w // 2

        # Shield hexagon/badge
        sh_rect = pygame.Rect(start_x, top_y, shield_w, 18)
        pygame.draw.rect(surface, (36, 62, 96), sh_rect, border_radius=4)
        pygame.draw.rect(surface, (110, 215, 255), sh_rect, width=1, border_radius=4)
        sh_surf = self.tiny_font.render(f"S:{enemy.shields}", True, (235, 248, 255))
        surface.blit(sh_surf, sh_surf.get_rect(center=sh_rect.center))

        cur_x = start_x + shield_w + gap
        for weak in enemy.weaknesses:
            w_rect = pygame.Rect(cur_x, top_y, badge_w, 18)
            if weak in enemy.revealed_weaknesses:
                code, col = ELEMENT_BADGES.get(weak, (weak[:3].upper(), COLORS["gold"]))
                pygame.draw.rect(surface, (28, 32, 46), w_rect, border_radius=4)
                pygame.draw.rect(surface, col, w_rect, width=1, border_radius=4)
                w_surf = self.tiny_font.render(code, True, col)
            else:
                pygame.draw.rect(surface, (26, 28, 38), w_rect, border_radius=4)
                pygame.draw.rect(surface, (74, 80, 102), w_rect, width=1, border_radius=4)
                w_surf = self.tiny_font.render("?", True, COLORS["text_muted"])
            surface.blit(w_surf, w_surf.get_rect(center=w_rect.center))
            cur_x += badge_w + gap

    @staticmethod
    def _short_ctb_name(full_name: str) -> str:
        clean = full_name.split(" Lv.")[0].strip()
        parts = clean.split()
        if len(parts) >= 2 and parts[0] in ("Wild", "Aether", "Ruin", "Clockwork", "Cavern", "Shadow"):
            return parts[-1]
        return clean[:10]

    def _draw_ctb_bar(self, surface: pygame.Surface) -> None:
        panel = pygame.Rect(500, 14, SCREEN_WIDTH - 516, 86)
        pygame.draw.rect(surface, COLORS["panel_bg"], panel, border_radius=10)
        pygame.draw.rect(surface, COLORS["panel_border"], panel, width=2, border_radius=10)

        header = self.body_font.render("CTB Turn Order", True, COLORS["gold"])
        surface.blit(header, (panel.x + 14, panel.y + 8))

        hint = self.small_font.render("NOW  >>>  UPCOMING", True, COLORS["text_muted"])
        surface.blit(hint, (panel.right - hint.get_width() - 14, panel.y + 10))

        baseline = self.engine.preview_turn_order(steps=8)
        preview = self._get_live_ctb_preview(baseline)

        baseline_first_pos: dict[str, int] = {}
        for idx, entry in enumerate(baseline):
            if entry.battler_id not in baseline_first_pos:
                baseline_first_pos[entry.battler_id] = idx

        inner_x = panel.x + 12
        inner_w = panel.width - 24
        gap = 6
        card_w = (inner_w - gap * 7) // 8
        card_y = panel.y + 32
        card_h = 44

        preview_seen: set[str] = set()
        for idx, entry in enumerate(preview):
            card_x = inner_x + idx * (card_w + gap)
            card_rect = pygame.Rect(card_x, card_y, card_w, card_h)

            is_now = idx == 0
            bg_color = (64, 70, 96) if is_now else (42, 46, 64)
            pygame.draw.rect(surface, bg_color, card_rect, border_radius=6)
            if is_now:
                pygame.draw.rect(surface, COLORS["gold"], card_rect, width=1, border_radius=6)

            badge_color = COLORS["blue"] if entry.team == "party" else COLORS["red"]
            pygame.draw.rect(surface, badge_color, pygame.Rect(card_x + 3, card_y + 3, card_w - 6, 4), border_radius=2)

            rank_txt = "NOW" if is_now else f"#{idx + 1}"
            rank_col = COLORS["gold"] if is_now else COLORS["text_muted"]
            rank_surf = self.small_font.render(rank_txt, True, rank_col)
            surface.blit(rank_surf, (card_x + 6, card_y + 10))

            if entry.battler_id not in preview_seen:
                preview_seen.add(entry.battler_id)
                old_idx = baseline_first_pos.get(entry.battler_id, idx)
                delta = old_idx - idx
                if delta > 0:
                    shift_surf = self.small_font.render(f"+{delta}", True, COLORS["green"])
                    surface.blit(shift_surf, (card_rect.right - shift_surf.get_width() - 5, card_y + 10))
                elif delta < 0:
                    shift_surf = self.small_font.render(f"-{abs(delta)}", True, COLORS["red"])
                    surface.blit(shift_surf, (card_rect.right - shift_surf.get_width() - 5, card_y + 10))

            short_name = self._short_ctb_name(entry.name)
            name_col = COLORS["gold"] if is_now else COLORS["text_light"]
            name_surf = self.small_font.render(short_name, True, name_col)
            surface.blit(name_surf, (card_x + 6, card_y + 26))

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
                    preview_boost_level=self.boost_level,
                )
        return baseline

    def _draw_combat_log(self, surface: pygame.Surface) -> None:
        log_panel = pygame.Rect(16, 14, 470, 86)
        pygame.draw.rect(surface, COLORS["panel_bg"], log_panel, border_radius=8)
        pygame.draw.rect(surface, COLORS["panel_border"], log_panel, width=1, border_radius=8)

        for idx, line in enumerate(self.combat_log):
            color = COLORS["text_light"] if idx == len(self.combat_log) - 1 else COLORS["text_muted"]
            surf = self.small_font.render(line, True, color)
            surface.blit(surf, (log_panel.x + 12, log_panel.y + 10 + idx * 24))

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

            # Boost Point Selector Widget ([Q/-] Boost: X [E/+])
            if self.command_mode == "abilities":
                pygame.draw.rect(surface, (42, 48, 68), self.boost_minus_rect, border_radius=6)
                pygame.draw.rect(surface, (42, 48, 68), self.boost_plus_rect, border_radius=6)
                m_lbl = self.body_font.render("-", True, COLORS["text_light"])
                p_lbl = self.body_font.render("+", True, COLORS["gold"] if active.bp > self.boost_level else COLORS["text_muted"])
                surface.blit(m_lbl, m_lbl.get_rect(center=self.boost_minus_rect.center))
                surface.blit(p_lbl, p_lbl.get_rect(center=self.boost_plus_rect.center))

                boost_box = pygame.Rect(496, 538, 90, 28)
                b_col = (110, 235, 255) if self.boost_level > 0 else COLORS["text_muted"]
                boost_lbl = self.small_font.render(f"Boost {self.boost_level} [E]", True, b_col)
                surface.blit(boost_lbl, boost_lbl.get_rect(center=boost_box.center))

            if self.command_mode == "defend":
                row_rect = pygame.Rect(cmd_panel.x + 14, cmd_panel.y + 46, cmd_panel.width - 28, 36)
                self.command_rects.append((0, row_rect))
                pygame.draw.rect(surface, (60, 68, 96), row_rect, border_radius=6)
                pygame.draw.rect(surface, COLORS["blue"], row_rect, width=1, border_radius=6)

                mp_gain = max(3, active.max_mp // 10)
                name_surf = self.body_font.render(
                    f"> Defend Stance (Halve Damage + Recover {mp_gain} MP)",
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
                            outline = (110, 235, 255) if self.boost_level > 0 else COLORS["gold"]
                            pygame.draw.rect(surface, (60, 68, 96), row_rect, border_radius=6)
                            pygame.draw.rect(surface, outline, row_rect, width=1, border_radius=6)

                        prefix = "> " if is_selected else "   "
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
                            elem = self.engine.get_ability_element(cmd_id)
                            elem_tag = f"[{ELEMENT_BADGES[elem][0]}] " if elem in ELEMENT_BADGES else ""

                            boost_suffix = ""
                            if self.boost_level > 0:
                                if ab["type"] == "physical":
                                    boost_suffix = f" ({1 + self.boost_level} Hits)"
                                else:
                                    boost_suffix = f" (x{1.0 + 0.65 * self.boost_level:.2f})"

                            name_col = (
                                COLORS["text_muted"]
                                if not can_afford
                                else (COLORS["purple"] if is_summon else COLORS["text_light"])
                            )
                            name_surf = self.body_font.render(
                                f"{prefix}{elem_tag}{ab['name']}{boost_suffix}",
                                True,
                                name_col,
                            )
                            surface.blit(name_surf, (row_rect.x + 8, row_rect.y + 5))

                            delay = ab.get("delay_multiplier", 1.0)
                            mp_cost = ab.get("mp_cost", 0)
                            meta_surf = self.small_font.render(
                                f"[x{delay:.2f}]   {mp_cost} MP",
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

        # Right Panel: Party HP, MP & BP Pips Status Cards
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
                outline = (110, 235, 255) if self.boost_level > 0 else COLORS["gold"]
                pygame.draw.rect(surface, outline, card_rect, width=2, border_radius=6)

            name_color = COLORS["text_light"] if member.is_alive else COLORS["red"]
            name_surf = self.small_font.render(f"{member.name} (Lv.{member.level})", True, name_color)
            surface.blit(name_surf, (card_rect.x + 12, card_rect.y + 4))

            # Draw 5 Boost Point (BP) diamonds beneath hero name
            queued_spend = self.boost_level if is_active else 0
            self._draw_bp_pips(surface, card_rect.x + 12, card_rect.y + 22, member.bp, member.max_bp, queued_spend)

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

    def _draw_bp_pips(
        self,
        surface: pygame.Surface,
        x: int,
        y: int,
        current_bp: int,
        max_bp: int,
        queued_spend: int,
    ) -> None:
        lbl = self.tiny_font.render("BP", True, COLORS["gold"])
        surface.blit(lbl, (x, y - 3))
        pip_x = x + 22
        for i in range(max_bp):
            cx = pip_x + i * 14
            cy = y + 3
            diamond = [(cx, cy - 5), (cx + 5, cy), (cx, cy + 5), (cx - 5, cy)]
            if i < current_bp:
                is_queued = i >= (current_bp - queued_spend)
                col = (110, 235, 255) if is_queued else COLORS["gold"]
                pygame.draw.polygon(surface, col, diamond)
            else:
                pygame.draw.polygon(surface, (74, 82, 106), diamond, width=1)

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

    @staticmethod
    def _wrap_loot_tokens(
        prefix: str,
        tokens: list[str],
        font: pygame.font.Font,
        max_width: int,
    ) -> list[str]:
        if not tokens:
            return [f"{prefix}None"]

        lines: list[str] = []
        current_line = prefix

        for token in tokens:
            sep = "" if current_line == prefix else ", "
            candidate = f"{current_line}{sep}{token}"
            if font.size(candidate)[0] <= max_width:
                current_line = candidate
            else:
                if current_line.strip():
                    lines.append(current_line)
                current_line = token

        if current_line.strip():
            lines.append(current_line)
        return lines

    def _draw_battle_over_overlay(self, surface: pygame.Surface) -> None:
        overlay = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT), pygame.SRCALPHA)
        overlay.fill((10, 12, 18, 185))
        surface.blit(overlay, (0, 0))

        box_w = 640
        max_text_w = box_w - 64
        line_height = 26

        if self.battle_outcome == "victory":
            dropped_items: dict[str, int] = self.rewards.get("items", {})
            dropped_gear: list[str] = self.rewards.get("equipment", [])
            loot_tokens = [f"+{qty} {self.engine.items[iid]['name']}" for iid, qty in dropped_items.items()]
            loot_tokens.extend([f"[GEAR] {self.engine.equipment[gid]['name']}" for gid in dropped_gear])

            loot_lines = self._wrap_loot_tokens("Drops: ", loot_tokens, self.body_font, max_text_w)
            extra_lines = max(0, len(loot_lines) - 1)
            box_h = 245 + extra_lines * line_height
            box = pygame.Rect(SCREEN_WIDTH // 2 - box_w // 2, SCREEN_HEIGHT // 2 - box_h // 2, box_w, box_h)

            pygame.draw.rect(surface, COLORS["panel_bg"], box, border_radius=12)
            pygame.draw.rect(surface, COLORS["gold"], box, width=3, border_radius=12)

            head_surf = self.title_font.render("VICTORY!", True, COLORS["gold"])
            surface.blit(head_surf, head_surf.get_rect(center=(box.centerx, box.y + 40)))

            jp_val = self.rewards.get("jp", 0)
            reward_text = (
                f"Earned +{self.rewards['xp']} Run XP   |   "
                f"+{self.rewards['astral_shards']} Astral Shards   |   +{jp_val} JP"
            )
            rew_surf = self.body_font.render(reward_text, True, COLORS["text_light"])
            surface.blit(rew_surf, rew_surf.get_rect(center=(box.centerx, box.y + 88)))

            start_y = box.y + 128
            for idx, line in enumerate(loot_lines):
                if not loot_tokens:
                    line_col = COLORS["text_muted"]
                elif "[GEAR]" in line and not line.startswith("Drops:"):
                    line_col = COLORS["gold"]
                else:
                    line_col = COLORS["green"]

                loot_surf = self.body_font.render(line, True, line_col)
                surface.blit(loot_surf, loot_surf.get_rect(center=(box.centerx, start_y + idx * line_height)))
        else:
            box_h = 230
            box = pygame.Rect(SCREEN_WIDTH // 2 - box_w // 2, SCREEN_HEIGHT // 2 - box_h // 2, box_w, box_h)

            pygame.draw.rect(surface, COLORS["panel_bg"], box, border_radius=12)
            pygame.draw.rect(surface, COLORS["red"], box, width=3, border_radius=12)

            head_surf = self.title_font.render("DEFEAT", True, COLORS["red"])
            surface.blit(head_surf, head_surf.get_rect(center=(box.centerx, box.y + 44)))

            rew_surf = self.body_font.render(
                "Your party was wiped out. Return to view your run summary.",
                True,
                COLORS["text_light"],
            )
            surface.blit(rew_surf, rew_surf.get_rect(center=(box.centerx, box.y + 112)))

        prompt_surf = self.small_font.render("Press ENTER or Click to Continue", True, COLORS["text_muted"])
        surface.blit(prompt_surf, prompt_surf.get_rect(center=(box.centerx, box.bottom - 32)))