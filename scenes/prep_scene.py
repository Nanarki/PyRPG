from __future__ import annotations

from typing import Any
import pygame

from core.ctb_battle import load_json_data
from core.meta_state import MetaState
from engine.scene_manager import BaseScene, SceneManager
from scenes.overworld_scene import OverworldScene
from settings import COLORS, CONTROLS, SCREEN_HEIGHT, SCREEN_WIDTH


class PrepScene(BaseScene):
    """Expedition Setup & Permanent Astral Altar screen with scrollable Job Roster."""

    COLUMNS = ("party", "jobs", "altar")

    DEFAULT_HERO_NAMES: dict[str, str] = {
        "warrior": "Alden",
        "cleric": "Sera",
        "chronomancer": "Lyra",
        "shadowblade": "Kael",
        "elementalist": "Vesper",
        "runesmith": "Bram",
    }

    def __init__(self, manager: SceneManager) -> None:
        super().__init__(manager)
        self.title_font = pygame.font.Font(None, 42)
        self.header_font = pygame.font.Font(None, 28)
        self.body_font = pygame.font.Font(None, 22)
        self.small_font = pygame.font.Font(None, 19)

        self.jobs_data: dict[str, Any] = load_json_data("jobs.json")
        self.abilities_data: dict[str, Any] = load_json_data("abilities.json")
        self.summons_data: dict[str, Any] = load_json_data("summons.json")
        self.meta: MetaState = MetaState.load()

        self.job_ids: list[str] = list(self.jobs_data.keys())
        self.summon_ids: list[str] = list(self.summons_data.keys())

        # Ensure party selection list matches current unlocked max_party_slots
        self.selected_jobs: list[str] = ["warrior", "cleric", "chronomancer", "shadowblade"][: self.meta.max_party_slots]
        while len(self.selected_jobs) < self.meta.max_party_slots:
            self.selected_jobs.append(self.meta.unlocked_jobs[0])

        self.active_column = 0  # 0 = party, 1 = jobs, 2 = altar
        self.cursor_party = 0
        self.cursor_job = 0
        self.cursor_altar = 0
        self.target_slot = 0

        # Scroll state for the middle Job Roster column
        self.job_scroll_y = 0
        self.max_job_scroll = 0
        self.job_list_viewport = pygame.Rect(0, 0, 1, 1)

        self.status_msg = "Spend Astral Shards to unlock slots, jobs & summons, or Embark on your run."

        # Hitboxes populated during draw()
        self.party_card_rects: list[tuple[int, pygame.Rect]] = []
        self.job_card_rects: list[tuple[int, pygame.Rect]] = []
        self.altar_card_rects: list[tuple[int, pygame.Rect]] = []
        self.embark_rect = pygame.Rect(SCREEN_WIDTH - 295, SCREEN_HEIGHT - 64, 275, 46)
        self.left_start_rect = pygame.Rect(0, 0, 1, 1)

    def _sync_party_slots(self) -> None:
        while len(self.selected_jobs) < self.meta.max_party_slots:
            fallback = next(
                (jid for jid in self.meta.unlocked_jobs if jid not in self.selected_jobs),
                self.meta.unlocked_jobs[0],
            )
            self.selected_jobs.append(fallback)
        self.selected_jobs = self.selected_jobs[: self.meta.max_party_slots]
        self.target_slot = min(self.target_slot, self.meta.max_party_slots - 1)
        self.cursor_party = min(self.cursor_party, self.meta.max_party_slots)

    def _get_hero_name(self, job_id: str, slot_idx: int) -> str:
        job = self.jobs_data.get(job_id, {})
        if "default_hero_name" in job:
            return str(job["default_hero_name"])
        if job_id in self.DEFAULT_HERO_NAMES:
            return self.DEFAULT_HERO_NAMES[job_id]
        fallback_slots = ("Alden", "Sera", "Lyra", "Kael")
        return fallback_slots[slot_idx % len(fallback_slots)]

    def _get_summon_display_info(self, summon_id: str) -> dict[str, Any]:
        """Safely resolve summon fields regardless of whether stats are flat or nested."""
        summon = self.summons_data.get(summon_id, {})
        nested_ab = summon.get("ability", {}) if isinstance(summon.get("ability"), dict) else {}
        ab_id = summon.get("ability_id", summon_id if summon_id in self.abilities_data else f"summon_{summon_id}")
        linked_ab = self.abilities_data.get(ab_id, {})

        return {
            "name": summon.get("name", summon_id.replace("_", " ").title()),
            "title": summon.get("title", "Astral Guardian"),
            "unlock_cost": int(summon.get("unlock_cost", 150)),
            "mp_cost": int(
                summon.get("mp_cost", nested_ab.get("mp_cost", linked_ab.get("mp_cost", 24)))
            ),
            "delay_multiplier": float(
                summon.get(
                    "delay_multiplier",
                    nested_ab.get("delay_multiplier", linked_ab.get("delay_multiplier", 1.5)),
                )
            ),
            "description": str(
                summon.get(
                    "description",
                    nested_ab.get("description", linked_ab.get("description", "Calls forth an Astral Guardian.")),
                )
            ),
        }

    def _ensure_job_visible(self, job_idx: int) -> None:
        """Auto-scroll the middle column when navigating jobs via keyboard."""
        card_step = 108
        card_top = job_idx * card_step
        card_bottom = card_top + 96
        view_h = max(100, self.job_list_viewport.height)

        if card_top < self.job_scroll_y:
            self.job_scroll_y = card_top
        elif card_bottom > self.job_scroll_y + view_h:
            self.job_scroll_y = card_bottom - view_h

        self.job_scroll_y = max(0, min(self.max_job_scroll, self.job_scroll_y))

    # ==========================================================================
    # INPUT HANDLING
    # ==========================================================================

    def handle_events(self, events: list[pygame.event.Event]) -> None:
        for event in events:
            if event.type == pygame.MOUSEWHEEL:
                mouse_pos = pygame.mouse.get_pos()
                if self.job_list_viewport.collidepoint(mouse_pos) or self.active_column == 1:
                    self.job_scroll_y = max(
                        0,
                        min(self.max_job_scroll, self.job_scroll_y - event.y * 42),
                    )
                continue

            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_TAB:
                    self._start_expedition()
                    return

                if event.key in CONTROLS["left"]:
                    self.active_column = (self.active_column - 1) % 3
                elif event.key in CONTROLS["right"]:
                    self.active_column = (self.active_column + 1) % 3
                elif event.key in CONTROLS["up"]:
                    self._move_cursor(-1)
                elif event.key in CONTROLS["down"]:
                    self._move_cursor(1)
                elif event.key in CONTROLS["confirm"]:
                    self._activate_selected()

            elif event.type == pygame.MOUSEMOTION:
                pos = event.pos
                for idx, rect in self.party_card_rects:
                    if rect.collidepoint(pos):
                        self.active_column = 0
                        self.cursor_party = idx
                if self.job_list_viewport.collidepoint(pos):
                    for idx, rect in self.job_card_rects:
                        if rect.collidepoint(pos):
                            self.active_column = 1
                            self.cursor_job = idx
                for idx, rect in self.altar_card_rects:
                    if rect.collidepoint(pos):
                        self.active_column = 2
                        self.cursor_altar = idx

            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                pos = event.pos
                if self.embark_rect.collidepoint(pos) or self.left_start_rect.collidepoint(pos):
                    self._start_expedition()
                    return

                for idx, rect in self.party_card_rects:
                    if rect.collidepoint(pos):
                        self.active_column = 0
                        self.cursor_party = idx
                        self._activate_selected()
                        return

                if self.job_list_viewport.collidepoint(pos):
                    for idx, rect in self.job_card_rects:
                        if rect.collidepoint(pos):
                            self.active_column = 1
                            self.cursor_job = idx
                            self._activate_selected()
                            return

                for idx, rect in self.altar_card_rects:
                    if rect.collidepoint(pos):
                        self.active_column = 2
                        self.cursor_altar = idx
                        self._activate_selected()
                        return

    def _move_cursor(self, delta: int) -> None:
        if self.active_column == 0:
            total = self.meta.max_party_slots + 1  # slots + Start Expedition button
            self.cursor_party = (self.cursor_party + delta) % total
            if self.cursor_party < self.meta.max_party_slots:
                self.target_slot = self.cursor_party
        elif self.active_column == 1:
            self.cursor_job = (self.cursor_job + delta) % len(self.job_ids)
            self._ensure_job_visible(self.cursor_job)
        else:
            total = 1 + len(self.summon_ids)  # +1 Party Slot card + summons
            self.cursor_altar = (self.cursor_altar + delta) % total

    def _activate_selected(self) -> None:
        if self.active_column == 0:
            if self.cursor_party >= self.meta.max_party_slots:
                self._start_expedition()
                return
            self.target_slot = self.cursor_party
            current_job = self.selected_jobs[self.target_slot]
            unlocked = self.meta.unlocked_jobs
            next_idx = (unlocked.index(current_job) + 1) % len(unlocked) if current_job in unlocked else 0
            self.selected_jobs[self.target_slot] = unlocked[next_idx]
            job_name = self.jobs_data[self.selected_jobs[self.target_slot]]["name"]
            self.status_msg = f"Slot {self.target_slot + 1} assigned to {job_name}."

        elif self.active_column == 1:
            job_id = self.job_ids[self.cursor_job]
            job = self.jobs_data[job_id]
            if job_id in self.meta.unlocked_jobs:
                self.selected_jobs[self.target_slot] = job_id
                self.status_msg = f"Equipped {job['name']} into Party Slot {self.target_slot + 1}!"
            else:
                cost = int(job["unlock_cost"])
                if self.meta.unlock_job(job_id, cost):
                    self.selected_jobs[self.target_slot] = job_id
                    self.status_msg = f"Unlocked {job['name']} for {cost} Shards and equipped to Slot {self.target_slot + 1}!"
                else:
                    self.status_msg = f"Need {cost} Astral Shards to unlock {job['name']} (have {self.meta.astral_shards})."

        elif self.active_column == 2:
            if self.cursor_altar == 0:
                if self.meta.max_party_slots >= 4:
                    self.status_msg = "Maximum party size (4/4) already unlocked!"
                    return
                cost = self.meta.next_party_slot_cost()
                if self.meta.unlock_party_slot(cost):
                    self._sync_party_slots()
                    self.status_msg = f"Expanded active party to {self.meta.max_party_slots}/4 slots for {cost} Shards!"
                else:
                    self.status_msg = f"Need {cost} Astral Shards to expand party size (have {self.meta.astral_shards})."
            else:
                summon_id = self.summon_ids[self.cursor_altar - 1]
                s_info = self._get_summon_display_info(summon_id)
                if summon_id in self.meta.unlocked_summons:
                    self.status_msg = f"{s_info['name']} is already bound to your party!"
                else:
                    cost = s_info["unlock_cost"]
                    if self.meta.unlock_summon(summon_id, cost):
                        self.status_msg = f"Bound {s_info['name']} ({s_info['title']}) for {cost} Shards!"
                    else:
                        self.status_msg = f"Need {cost} Astral Shards to bind {s_info['name']}."

    def _start_expedition(self) -> None:
        self.meta.save()
        self.manager.switch(OverworldScene(self.manager, selected_jobs=list(self.selected_jobs)))

    # ==========================================================================
    # RENDERING
    # ==========================================================================

    def draw(self, surface: pygame.Surface) -> None:
        surface.fill(COLORS["bg_dark"])
        self._draw_top_bar(surface)

        col_y = 92
        col_h = SCREEN_HEIGHT - 168
        col_w = 392

        self._draw_party_column(surface, pygame.Rect(20, col_y, col_w, col_h))
        self._draw_jobs_column(surface, pygame.Rect(432, col_y, col_w + 24, col_h))
        self._draw_altar_column(surface, pygame.Rect(868, col_y, col_w, col_h))
        self._draw_bottom_bar(surface)

    def _draw_top_bar(self, surface: pygame.Surface) -> None:
        bar = pygame.Rect(20, 16, SCREEN_WIDTH - 40, 62)
        pygame.draw.rect(surface, COLORS["panel_bg"], bar, border_radius=10)
        pygame.draw.rect(surface, COLORS["panel_border"], bar, width=2, border_radius=10)

        title = self.title_font.render("Expedition Setup & Astral Altar", True, COLORS["gold"])
        surface.blit(title, (bar.x + 18, bar.y + 16))

        stats_txt = (
            f"Runs: {self.meta.runs_played}   |   "
            f"Dungeons Cleared: {self.meta.dungeons_cleared}   |   "
            f"Summons: {len(self.meta.unlocked_summons)}/{len(self.summon_ids)}"
        )
        stats_surf = self.small_font.render(stats_txt, True, COLORS["text_muted"])
        surface.blit(stats_surf, (bar.x + 495, bar.y + 23))

        shard_pill = pygame.Rect(bar.right - 235, bar.y + 12, 215, 38)
        pygame.draw.rect(surface, (46, 42, 68), shard_pill, border_radius=8)
        pygame.draw.rect(surface, COLORS["gold"], shard_pill, width=2, border_radius=8)
        shard_surf = self.header_font.render(f"Shards: {self.meta.astral_shards}", True, COLORS["gold"])
        surface.blit(shard_surf, shard_surf.get_rect(center=shard_pill.center))

    def _draw_party_column(self, surface: pygame.Surface, panel: pygame.Rect) -> None:
        is_focused = self.active_column == 0
        pygame.draw.rect(surface, COLORS["panel_bg"], panel, border_radius=10)
        pygame.draw.rect(
            surface,
            COLORS["gold"] if is_focused else COLORS["panel_border"],
            panel,
            width=2,
            border_radius=10,
        )

        hdr = self.header_font.render(f"1. Active Party ({self.meta.max_party_slots}/4 Slots)", True, COLORS["gold"])
        surface.blit(hdr, (panel.x + 16, panel.y + 14))
        sub = self.small_font.render("Click or press ENTER on a slot to cycle job", True, COLORS["text_muted"])
        surface.blit(sub, (panel.x + 16, panel.y + 42))

        self.party_card_rects.clear()
        for slot_idx in range(4):
            card = pygame.Rect(panel.x + 16, panel.y + 68 + slot_idx * 82, panel.width - 32, 72)
            if slot_idx < self.meta.max_party_slots:
                self.party_card_rects.append((slot_idx, card))
                job_id = self.selected_jobs[slot_idx]
                job = self.jobs_data[job_id]
                hero_name = self._get_hero_name(job_id, slot_idx)
                is_target = slot_idx == self.target_slot
                is_cursor = is_focused and self.cursor_party == slot_idx

                pygame.draw.rect(surface, (44, 50, 70) if is_target else (36, 40, 56), card, border_radius=8)
                border_col = COLORS["gold"] if is_cursor else (COLORS["blue"] if is_target else COLORS["panel_border"])
                pygame.draw.rect(surface, border_col, card, width=2, border_radius=8)

                slot_lbl = self.body_font.render(
                    f"Slot {slot_idx + 1}: {hero_name} — {job['name']}",
                    True,
                    COLORS["text_light"],
                )
                surface.blit(slot_lbl, (card.x + 12, card.y + 10))

                stats = job["base_stats"]
                stat_line = (
                    f"HP {stats['max_hp']}  MP {stats['max_mp']}  "
                    f"ATK {stats['atk']}  DEF {stats['def']}  MAG {stats['mag']}  SPD {stats['speed']}"
                )
                stat_surf = self.small_font.render(stat_line, True, COLORS["text_muted"])
                surface.blit(stat_surf, (card.x + 12, card.y + 40))
            else:
                pygame.draw.rect(surface, (26, 28, 38), card, border_radius=8)
                pygame.draw.rect(surface, (55, 60, 78), card, width=1, border_radius=8)
                lock_surf = self.body_font.render(
                    f"Slot {slot_idx + 1}: Locked (Unlock in Astral Altar ->)",
                    True,
                    COLORS["text_muted"],
                )
                surface.blit(lock_surf, (card.x + 14, card.y + 26))

        start_btn = pygame.Rect(panel.x + 16, panel.bottom - 58, panel.width - 32, 44)
        self.left_start_rect = start_btn
        self.party_card_rects.append((self.meta.max_party_slots, start_btn))
        btn_selected = is_focused and self.cursor_party == self.meta.max_party_slots
        pygame.draw.rect(surface, (46, 138, 86), start_btn, border_radius=8)
        pygame.draw.rect(
            surface,
            COLORS["gold"] if btn_selected else (120, 230, 165),
            start_btn,
            width=2,
            border_radius=8,
        )
        btn_lbl = self.header_font.render("> START EXPEDITION", True, (255, 255, 255))
        surface.blit(btn_lbl, btn_lbl.get_rect(center=start_btn.center))

    def _draw_jobs_column(self, surface: pygame.Surface, panel: pygame.Rect) -> None:
        is_focused = self.active_column == 1
        pygame.draw.rect(surface, COLORS["panel_bg"], panel, border_radius=10)
        pygame.draw.rect(
            surface,
            COLORS["gold"] if is_focused else COLORS["panel_border"],
            panel,
            width=2,
            border_radius=10,
        )

        hdr = self.header_font.render("2. Job Roster (Equip / Unlock)", True, COLORS["gold"])
        surface.blit(hdr, (panel.x + 16, panel.y + 14))

        target_hero = self._get_hero_name(self.selected_jobs[self.target_slot], self.target_slot)
        sub = self.small_font.render(
            f"Target: Slot {self.target_slot + 1} ({target_hero})  |  Scroll: Mouse Wheel",
            True,
            COLORS["blue"],
        )
        surface.blit(sub, (panel.x + 16, panel.y + 42))

        # Define scrollable viewport inside the column
        viewport = pygame.Rect(panel.x + 12, panel.y + 66, panel.width - 24, panel.height - 78)
        self.job_list_viewport = viewport

        card_h = 96
        card_gap = 12
        card_step = card_h + card_gap
        total_content_h = max(0, len(self.job_ids) * card_step - card_gap)
        self.max_job_scroll = max(0, total_content_h - viewport.height)
        self.job_scroll_y = max(0, min(self.max_job_scroll, self.job_scroll_y))

        has_scrollbar = self.max_job_scroll > 0
        card_w = viewport.width - (14 if has_scrollbar else 4)

        self.job_card_rects.clear()
        prev_clip = surface.get_clip()
        surface.set_clip(viewport)

        for idx, job_id in enumerate(self.job_ids):
            job = self.jobs_data[job_id]
            card_y = viewport.y + idx * card_step - self.job_scroll_y
            card = pygame.Rect(viewport.x + 2, card_y, card_w, card_h)
            self.job_card_rects.append((idx, card))

            # Skip drawing cards completely outside the clipped viewport
            if card.bottom < viewport.top or card.top > viewport.bottom:
                continue

            unlocked = job_id in self.meta.unlocked_jobs
            is_cursor = is_focused and self.cursor_job == idx

            bg_col = (40, 46, 66) if unlocked else (28, 30, 42)
            pygame.draw.rect(surface, bg_col, card, border_radius=8)
            border_col = COLORS["gold"] if is_cursor else (COLORS["panel_border"] if unlocked else (62, 66, 84))
            pygame.draw.rect(surface, border_col, card, width=2, border_radius=8)

            name_surf = self.header_font.render(
                job["name"],
                True,
                COLORS["text_light"] if unlocked else COLORS["text_muted"],
            )
            surface.blit(name_surf, (card.x + 12, card.y + 10))

            if unlocked:
                tag_surf = self.small_font.render("UNLOCKED — Click to Equip", True, COLORS["green"])
            else:
                tag_surf = self.small_font.render(f"LOCKED — {job['unlock_cost']} Shards", True, COLORS["gold"])
            surface.blit(tag_surf, (card.right - tag_surf.get_width() - 12, card.y + 14))

            stats = job["base_stats"]
            stat_txt = (
                f"HP {stats['max_hp']} | MP {stats['max_mp']} | "
                f"ATK {stats['atk']} | DEF {stats['def']} | MAG {stats['mag']} | SPD {stats['speed']}"
            )
            stat_surf = self.small_font.render(stat_txt, True, COLORS["text_light"] if unlocked else COLORS["text_muted"])
            surface.blit(stat_surf, (card.x + 12, card.y + 42))

            ab_names = [self.abilities_data[aid]["name"] for aid in job["starting_abilities"] if aid in self.abilities_data]
            ab_surf = self.small_font.render(f"Skills: {', '.join(ab_names)}", True, COLORS["text_muted"])
            surface.blit(ab_surf, (card.x + 12, card.y + 66))

        surface.set_clip(prev_clip)

        # Draw vertical scrollbar thumb when content exceeds viewport
        if has_scrollbar:
            track_rect = pygame.Rect(viewport.right - 7, viewport.y + 2, 5, viewport.height - 4)
            pygame.draw.rect(surface, (28, 32, 46), track_rect, border_radius=3)

            thumb_h = max(28, int(track_rect.height * (viewport.height / max(1, total_content_h))))
            scroll_ratio = self.job_scroll_y / max(1, self.max_job_scroll)
            thumb_y = track_rect.y + int((track_rect.height - thumb_h) * scroll_ratio)
            thumb_rect = pygame.Rect(track_rect.x, thumb_y, track_rect.width, thumb_h)
            pygame.draw.rect(surface, COLORS["gold"] if is_focused else COLORS["panel_border"], thumb_rect, border_radius=3)

    def _draw_altar_column(self, surface: pygame.Surface, panel: pygame.Rect) -> None:
        is_focused = self.active_column == 2
        pygame.draw.rect(surface, COLORS["panel_bg"], panel, border_radius=10)
        pygame.draw.rect(
            surface,
            COLORS["gold"] if is_focused else COLORS["panel_border"],
            panel,
            width=2,
            border_radius=10,
        )

        hdr = self.header_font.render("3. Astral Altar (Permanent)", True, COLORS["gold"])
        surface.blit(hdr, (panel.x + 16, panel.y + 14))
        sub = self.small_font.render("Unlocks persist forever in meta_save.json", True, COLORS["text_muted"])
        surface.blit(sub, (panel.x + 16, panel.y + 42))

        self.altar_card_rects.clear()

        slot_card = pygame.Rect(panel.x + 16, panel.y + 68, panel.width - 32, 92)
        self.altar_card_rects.append((0, slot_card))
        is_cursor = is_focused and self.cursor_altar == 0
        maxed = self.meta.max_party_slots >= 4

        pygame.draw.rect(surface, (42, 46, 68) if not maxed else (34, 42, 52), slot_card, border_radius=8)
        pygame.draw.rect(
            surface,
            COLORS["gold"] if is_cursor else COLORS["panel_border"],
            slot_card,
            width=2,
            border_radius=8,
        )

        slot_title = "Party Capacity Maxed" if maxed else f"Expand Party Size ({self.meta.max_party_slots} -> {self.meta.max_party_slots + 1})"
        surface.blit(self.header_font.render(slot_title, True, COLORS["text_light"]), (slot_card.x + 12, slot_card.y + 10))
        cost_txt = "MAX (4/4)" if maxed else f"{self.meta.next_party_slot_cost()} Shards"
        cost_surf = self.small_font.render(cost_txt, True, COLORS["green"] if maxed else COLORS["gold"])
        surface.blit(cost_surf, (slot_card.right - cost_surf.get_width() - 12, slot_card.y + 14))

        desc_surf = self.small_font.render(
            "Bring an additional hero into every future run.",
            True,
            COLORS["text_muted"],
        )
        surface.blit(desc_surf, (slot_card.x + 12, slot_card.y + 48))

        for idx, summon_id in enumerate(self.summon_ids):
            card = pygame.Rect(panel.x + 16, panel.y + 174 + idx * 106, panel.width - 32, 94)
            self.altar_card_rects.append((idx + 1, card))
            s_info = self._get_summon_display_info(summon_id)
            unlocked = summon_id in self.meta.unlocked_summons
            is_cursor = is_focused and self.cursor_altar == (idx + 1)

            pygame.draw.rect(surface, (48, 38, 68) if unlocked else (32, 34, 48), card, border_radius=8)
            pygame.draw.rect(
                surface,
                COLORS["gold"] if is_cursor else (COLORS["purple"] if unlocked else COLORS["panel_border"]),
                card,
                width=2,
                border_radius=8,
            )

            s_name = self.header_font.render(s_info["name"], True, COLORS["purple"] if unlocked else COLORS["text_light"])
            surface.blit(s_name, (card.x + 12, card.y + 10))

            s_tag = "BOUND TO PARTY" if unlocked else f"{s_info['unlock_cost']} Shards"
            s_tag_surf = self.small_font.render(s_tag, True, COLORS["green"] if unlocked else COLORS["gold"])
            surface.blit(s_tag_surf, (card.right - s_tag_surf.get_width() - 12, card.y + 14))

            meta_line = f"Cost: {s_info['mp_cost']} MP   |   CTB Delay: x{s_info['delay_multiplier']:.2f}"
            surface.blit(self.small_font.render(meta_line, True, COLORS["blue"]), (card.x + 12, card.y + 40))

            desc_text = s_info["description"]
            if len(desc_text) > 54:
                desc_text = desc_text[:51] + "..."
            surface.blit(self.small_font.render(desc_text, True, COLORS["text_muted"]), (card.x + 12, card.y + 64))

    def _draw_bottom_bar(self, surface: pygame.Surface) -> None:
        status_rect = pygame.Rect(20, SCREEN_HEIGHT - 64, SCREEN_WIDTH - 330, 46)
        pygame.draw.rect(surface, COLORS["panel_bg"], status_rect, border_radius=8)
        pygame.draw.rect(surface, COLORS["panel_border"], status_rect, width=1, border_radius=8)

        msg_surf = self.body_font.render(self.status_msg, True, COLORS["text_light"])
        surface.blit(msg_surf, (status_rect.x + 16, status_rect.y + 14))

        pygame.draw.rect(surface, (72, 188, 118), self.embark_rect, border_radius=8)
        pygame.draw.rect(surface, (235, 255, 240), self.embark_rect, width=2, border_radius=8)
        emb_lbl = self.header_font.render("EMBARK ON RUN [TAB]", True, (16, 22, 20))
        surface.blit(emb_lbl, emb_lbl.get_rect(center=self.embark_rect.center))