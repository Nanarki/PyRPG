from __future__ import annotations

from typing import Any
import pygame

from core.ctb_battle import load_json_data
from core.meta_state import MAX_ALLOWED_PARTY_SLOTS, MetaState
from core.run_state import DEFAULT_HERO_NAMES
from engine.scene_manager import BaseScene, SceneManager
from scenes.overworld_scene import OverworldScene
from settings import COLORS, CONTROLS, SCREEN_HEIGHT, SCREEN_WIDTH


class PrepScene(BaseScene):
    """Pre-run party assembly and Astral Shard meta-progression screen."""

    def __init__(self, manager: SceneManager) -> None:
        super().__init__(manager)
        self.title_font = pygame.font.Font(None, 42)
        self.header_font = pygame.font.Font(None, 30)
        self.body_font = pygame.font.Font(None, 24)
        self.small_font = pygame.font.Font(None, 20)

        self.meta: MetaState = MetaState.load()
        self.jobs_data: dict[str, Any] = load_json_data("jobs.json")
        self.abilities_data: dict[str, Any] = load_json_data("abilities.json")
        self.summons_data: dict[str, Any] = load_json_data("summons.json")

        self.job_ids: list[str] = list(self.jobs_data.keys())
        self.summon_ids: list[str] = list(self.summons_data.keys())

        # Active party job selection (length always matches meta.max_party_slots)
        self.selected_jobs: list[str] = []
        self.focused_slot_idx: int = 0
        self._sync_party_slots()

        # Navigation focus:
        # col 0 = Party Slots, col 1 = Job Roster, col 2 = Astral Altar (Slot Upgrade + Summons)
        self.active_col: int = 0
        self.col_cursors: list[int] = [0, 0, 0]

        # Clickable hitboxes rebuilt each frame: list of (col, row_idx, pygame.Rect)
        self.item_rects: list[tuple[int, int, pygame.Rect]] = []
        self.embark_rect = pygame.Rect(SCREEN_WIDTH - 310, SCREEN_HEIGHT - 64, 290, 48)

        self.status_msg = "Spend Astral Shards to unlock slots, jobs & summons, or Embark on your run."

    def _sync_party_slots(self) -> None:
        """Ensure selected_jobs only uses unlocked jobs and fills all available slots."""
        unlocked = [j for j in self.meta.unlocked_jobs if j in self.jobs_data]
        if not unlocked:
            unlocked = ["warrior"]

        self.selected_jobs = [j for j in self.selected_jobs if j in unlocked]
        while len(self.selected_jobs) < self.meta.max_party_slots:
            # Pick a distinct unlocked job if possible, otherwise repeat first unlocked
            next_job = unlocked[len(self.selected_jobs) % len(unlocked)]
            self.selected_jobs.append(next_job)

        self.selected_jobs = self.selected_jobs[: self.meta.max_party_slots]
        self.focused_slot_idx = min(self.focused_slot_idx, len(self.selected_jobs) - 1)

    def _col_item_count(self, col: int) -> int:
        if col == 0:
            # Unlocked party slots + 1 "Start Expedition" action row
            return self.meta.max_party_slots + 1
        if col == 1:
            return len(self.job_ids)
        # Col 2: Slot upgrade row + all summons
        return 1 + len(self.summon_ids)

    # ==========================================================================
    # INPUT HANDLING (KEYBOARD + MOUSE)
    # ==========================================================================

    def handle_events(self, events: list[pygame.event.Event]) -> None:
        for event in events:
            if event.type == pygame.KEYDOWN:
                self._handle_key(event.key)
            elif event.type == pygame.MOUSEMOTION:
                for col, row_idx, rect in self.item_rects:
                    if rect.collidepoint(event.pos):
                        self.active_col = col
                        self.col_cursors[col] = row_idx
                        if col == 0 and row_idx < self.meta.max_party_slots:
                            self.focused_slot_idx = row_idx
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if self.embark_rect.collidepoint(event.pos):
                    self._launch_run()
                    return
                for col, row_idx, rect in self.item_rects:
                    if rect.collidepoint(event.pos):
                        self.active_col = col
                        self.col_cursors[col] = row_idx
                        if col == 0 and row_idx < self.meta.max_party_slots:
                            self.focused_slot_idx = row_idx
                        self._activate_selection(col, row_idx)
                        break

    def _handle_key(self, key: int) -> None:
        if key == pygame.K_TAB:
            self._launch_run()
            return

        if key in CONTROLS["left"]:
            self.active_col = (self.active_col - 1) % 3
        elif key in CONTROLS["right"]:
            self.active_col = (self.active_col + 1) % 3
        elif key in CONTROLS["up"]:
            count = self._col_item_count(self.active_col)
            self.col_cursors[self.active_col] = (self.col_cursors[self.active_col] - 1) % count
            if self.active_col == 0 and self.col_cursors[0] < self.meta.max_party_slots:
                self.focused_slot_idx = self.col_cursors[0]
        elif key in CONTROLS["down"]:
            count = self._col_item_count(self.active_col)
            self.col_cursors[self.active_col] = (self.col_cursors[self.active_col] + 1) % count
            if self.active_col == 0 and self.col_cursors[0] < self.meta.max_party_slots:
                self.focused_slot_idx = self.col_cursors[0]
        elif key in CONTROLS["confirm"]:
            self._activate_selection(self.active_col, self.col_cursors[self.active_col])

    def _activate_selection(self, col: int, row_idx: int) -> None:
        # Column 0: Party Lineup & Embark
        if col == 0:
            if row_idx >= self.meta.max_party_slots:
                self._launch_run()
                return

            unlocked = [j for j in self.meta.unlocked_jobs if j in self.jobs_data]
            current_job = self.selected_jobs[row_idx]
            next_idx = (unlocked.index(current_job) + 1) % len(unlocked)
            new_job = unlocked[next_idx]
            self.selected_jobs[row_idx] = new_job
            hero_name = DEFAULT_HERO_NAMES[row_idx]
            self.status_msg = f"Assigned {self.jobs_data[new_job]['name']} to Slot {row_idx + 1} ({hero_name})."

        # Column 1: Job Roster (Equip if unlocked, or Purchase if locked)
        elif col == 1:
            job_id = self.job_ids[row_idx]
            job_name = self.jobs_data[job_id]["name"]

            if job_id in self.meta.unlocked_jobs:
                self.selected_jobs[self.focused_slot_idx] = job_id
                hero_name = DEFAULT_HERO_NAMES[self.focused_slot_idx]
                self.status_msg = f"Equipped {job_name} onto Slot {self.focused_slot_idx + 1} ({hero_name})."
            else:
                cost = int(self.jobs_data[job_id].get("unlock_cost", 100))
                if self.meta.unlock_job(job_id, self.jobs_data):
                    self.selected_jobs[self.focused_slot_idx] = job_id
                    self.status_msg = f"Unlocked {job_name} for {cost} Shards and equipped to Slot {self.focused_slot_idx + 1}!"
                else:
                    self.status_msg = f"Need {cost} Astral Shards to unlock {job_name} (You have {self.meta.astral_shards})."

        # Column 2: Astral Altar (Party Slot Upgrade & Summons)
        elif col == 2:
            if row_idx == 0:
                cost = self.meta.get_next_party_slot_cost()
                if cost is None:
                    self.status_msg = f"Party capacity is already at maximum ({MAX_ALLOWED_PARTY_SLOTS} slots)."
                elif self.meta.unlock_next_party_slot():
                    self._sync_party_slots()
                    self.status_msg = f"Expanded party to {self.meta.max_party_slots} slots for {cost} Astral Shards!"
                else:
                    self.status_msg = f"Need {cost} Astral Shards to unlock Slot {self.meta.max_party_slots + 1}."
            else:
                summon_id = self.summon_ids[row_idx - 1]
                summon = self.summons_data[summon_id]
                if summon_id in self.meta.unlocked_summons:
                    self.status_msg = f"{summon['name']} is already unlocked and active for all runs!"
                else:
                    cost = int(summon.get("unlock_cost", 150))
                    if self.meta.unlock_summon(summon_id, self.summons_data):
                        self.status_msg = f"Unlocked {summon['name']} for {cost} Shards! Available in all battles."
                    else:
                        self.status_msg = f"Need {cost} Astral Shards to unlock {summon['name']}."

    def _launch_run(self) -> None:
        self.manager.switch(OverworldScene(self.manager, selected_jobs=list(self.selected_jobs)))

    # ==========================================================================
    # RENDERING
    # ==========================================================================

    def draw(self, surface: pygame.Surface) -> None:
        surface.fill(COLORS["bg_dark"])
        self.item_rects.clear()

        self._draw_top_bar(surface)
        self._draw_party_column(surface)
        self._draw_jobs_column(surface)
        self._draw_altar_column(surface)
        self._draw_bottom_bar(surface)

    def _draw_top_bar(self, surface: pygame.Surface) -> None:
        bar = pygame.Rect(16, 14, SCREEN_WIDTH - 32, 58)
        pygame.draw.rect(surface, COLORS["panel_bg"], bar, border_radius=10)
        pygame.draw.rect(surface, COLORS["panel_border"], bar, width=2, border_radius=10)

        title = self.title_font.render("Expedition Setup & Astral Altar", True, COLORS["gold"])
        surface.blit(title, (bar.x + 18, bar.y + 14))

        stats_text = (
            f"Runs: {self.meta.runs_played}   |   "
            f"Dungeons Cleared: {self.meta.dungeons_cleared}   |   "
            f"Summons: {len(self.meta.unlocked_summons)}/{len(self.summon_ids)}"
        )
        stats_surf = self.small_font.render(stats_text, True, COLORS["text_muted"])
        surface.blit(stats_surf, (bar.centerx - stats_surf.get_width() // 2 + 40, bar.y + 22))

        shard_pill = pygame.Rect(bar.right - 255, bar.y + 10, 238, 38)
        pygame.draw.rect(surface, (46, 42, 66), shard_pill, border_radius=8)
        pygame.draw.rect(surface, COLORS["gold"], shard_pill, width=2, border_radius=8)
        shard_surf = self.header_font.render(f"Shards: {self.meta.astral_shards}", True, COLORS["gold"])
        surface.blit(shard_surf, shard_surf.get_rect(center=shard_pill.center))

    def _draw_party_column(self, surface: pygame.Surface) -> None:
        panel = pygame.Rect(16, 86, 380, 554)
        border_col = COLORS["gold"] if self.active_col == 0 else COLORS["panel_border"]
        pygame.draw.rect(surface, COLORS["panel_bg"], panel, border_radius=10)
        pygame.draw.rect(surface, border_col, panel, width=2, border_radius=10)

        header = self.header_font.render(
            f"1. Active Party ({self.meta.max_party_slots}/{MAX_ALLOWED_PARTY_SLOTS} Slots)",
            True,
            COLORS["gold"],
        )
        surface.blit(header, (panel.x + 16, panel.y + 14))

        sub = self.small_font.render("Click or press ENTER on a slot to cycle job", True, COLORS["text_muted"])
        surface.blit(sub, (panel.x + 16, panel.y + 44))

        for slot_idx in range(MAX_ALLOWED_PARTY_SLOTS):
            card = pygame.Rect(panel.x + 14, panel.y + 74 + slot_idx * 94, panel.width - 28, 82)
            is_unlocked = slot_idx < self.meta.max_party_slots

            if is_unlocked:
                self.item_rects.append((0, slot_idx, card))
                is_cursor = self.active_col == 0 and self.col_cursors[0] == slot_idx
                is_target_slot = slot_idx == self.focused_slot_idx

                bg = (56, 64, 92) if is_cursor else (42, 47, 65)
                pygame.draw.rect(surface, bg, card, border_radius=8)
                if is_cursor or is_target_slot:
                    outline = COLORS["gold"] if is_cursor else COLORS["blue"]
                    pygame.draw.rect(surface, outline, card, width=2, border_radius=8)

                job_id = self.selected_jobs[slot_idx]
                job = self.jobs_data[job_id]
                hero_name = DEFAULT_HERO_NAMES[slot_idx]

                title_surf = self.body_font.render(
                    f"Slot {slot_idx + 1}: {hero_name} — {job['name']}",
                    True,
                    COLORS["text_light"],
                )
                surface.blit(title_surf, (card.x + 12, card.y + 12))

                st = job["base_stats"]
                stat_line = f"HP {st['max_hp']}  MP {st['max_mp']}  ATK {st['atk']}  MAG {st['mag']}  SPD {st['speed']}"
                stat_surf = self.small_font.render(stat_line, True, COLORS["text_muted"])
                surface.blit(stat_surf, (card.x + 12, card.y + 46))
            else:
                pygame.draw.rect(surface, (28, 31, 42), card, border_radius=8)
                pygame.draw.rect(surface, (66, 72, 92), card, width=1, border_radius=8)
                lock_surf = self.body_font.render(f"Slot {slot_idx + 1}: [LOCKED]", True, COLORS["text_muted"])
                hint_surf = self.small_font.render("Unlock at the Astral Altar ->", True, COLORS["text_muted"])
                surface.blit(lock_surf, (card.x + 14, card.y + 16))
                surface.blit(hint_surf, (card.x + 14, card.y + 46))

        # Action row at bottom of Party Column to launch the run via keyboard
        start_row = pygame.Rect(panel.x + 14, panel.bottom - 66, panel.width - 28, 50)
        self.item_rects.append((0, self.meta.max_party_slots, start_row))
        is_start_selected = self.active_col == 0 and self.col_cursors[0] == self.meta.max_party_slots
        pygame.draw.rect(surface, COLORS["green"] if is_start_selected else (48, 128, 78), start_row, border_radius=8)
        if is_start_selected:
            pygame.draw.rect(surface, COLORS["gold"], start_row, width=2, border_radius=8)
        start_txt = self.header_font.render("▶ START EXPEDITION", True, COLORS["bg_dark"])
        surface.blit(start_txt, start_txt.get_rect(center=start_row.center))

    def _draw_jobs_column(self, surface: pygame.Surface) -> None:
        panel = pygame.Rect(412, 86, 420, 554)
        border_col = COLORS["gold"] if self.active_col == 1 else COLORS["panel_border"]
        pygame.draw.rect(surface, COLORS["panel_bg"], panel, border_radius=10)
        pygame.draw.rect(surface, border_col, panel, width=2, border_radius=10)

        header = self.header_font.render("2. Job Roster (Equip / Unlock)", True, COLORS["gold"])
        surface.blit(header, (panel.x + 16, panel.y + 14))

        sub = self.small_font.render(
            f"Target Slot: Slot {self.focused_slot_idx + 1} ({DEFAULT_HERO_NAMES[self.focused_slot_idx]})",
            True,
            COLORS["blue"],
        )
        surface.blit(sub, (panel.x + 16, panel.y + 44))

        for idx, job_id in enumerate(self.job_ids):
            job = self.jobs_data[job_id]
            card = pygame.Rect(panel.x + 14, panel.y + 74 + idx * 114, panel.width - 28, 102)
            self.item_rects.append((1, idx, card))

            is_unlocked = job_id in self.meta.unlocked_jobs
            is_cursor = self.active_col == 1 and self.col_cursors[1] == idx

            bg = (56, 64, 92) if is_cursor else ((42, 47, 65) if is_unlocked else (31, 34, 46))
            pygame.draw.rect(surface, bg, card, border_radius=8)
            if is_cursor:
                pygame.draw.rect(surface, COLORS["gold"], card, width=2, border_radius=8)

            name_col = COLORS["text_light"] if is_unlocked else COLORS["text_muted"]
            name_surf = self.body_font.render(job["name"], True, name_col)
            surface.blit(name_surf, (card.x + 12, card.y + 10))

            if is_unlocked:
                badge = self.small_font.render("UNLOCKED — Click to Equip", True, COLORS["green"])
            else:
                cost = job.get("unlock_cost", 100)
                badge = self.small_font.render(f"LOCKED — {cost} Shards", True, COLORS["gold"])
            surface.blit(badge, (card.right - badge.get_width() - 12, card.y + 12))

            st = job["base_stats"]
            stats_str = f"HP {st['max_hp']} | MP {st['max_mp']} | ATK {st['atk']} | DEF {st['def']} | MAG {st['mag']} | SPD {st['speed']}"
            surface.blit(self.small_font.render(stats_str, True, COLORS["text_light"]), (card.x + 12, card.y + 40))

            skill_names = [
                self.abilities_data[ab]["name"]
                for ab in job.get("starting_abilities", [])
                if ab in self.abilities_data
            ]
            skills_str = f"Skills: {', '.join(skill_names)}"
            surface.blit(self.small_font.render(skills_str, True, COLORS["text_muted"]), (card.x + 12, card.y + 68))

    def _draw_altar_column(self, surface: pygame.Surface) -> None:
        panel = pygame.Rect(848, 86, 416, 554)
        border_col = COLORS["gold"] if self.active_col == 2 else COLORS["panel_border"]
        pygame.draw.rect(surface, COLORS["panel_bg"], panel, border_radius=10)
        pygame.draw.rect(surface, border_col, panel, width=2, border_radius=10)

        header = self.header_font.render("3. Astral Altar (Permanent)", True, COLORS["gold"])
        surface.blit(header, (panel.x + 16, panel.y + 14))

        sub = self.small_font.render("Unlocks persist forever in meta_save.json", True, COLORS["text_muted"])
        surface.blit(sub, (panel.x + 16, panel.y + 44))

        # Row 0: Expand Party Slots Upgrade
        slot_card = pygame.Rect(panel.x + 14, panel.y + 74, panel.width - 28, 96)
        self.item_rects.append((2, 0, slot_card))
        is_slot_cursor = self.active_col == 2 and self.col_cursors[2] == 0

        pygame.draw.rect(surface, (56, 64, 92) if is_slot_cursor else (42, 47, 65), slot_card, border_radius=8)
        if is_slot_cursor:
            pygame.draw.rect(surface, COLORS["gold"], slot_card, width=2, border_radius=8)

        next_cost = self.meta.get_next_party_slot_cost()
        if next_cost is not None:
            title_txt = f"Expand Party to {self.meta.max_party_slots + 1} Slots"
            cost_txt = f"{next_cost} Shards"
            cost_col = COLORS["gold"] if self.meta.astral_shards >= next_cost else COLORS["red"]
        else:
            title_txt = "Party Capacity Maxed"
            cost_txt = "MAX (4/4)"
            cost_col = COLORS["green"]

        surface.blit(self.body_font.render(title_txt, True, COLORS["text_light"]), (slot_card.x + 12, slot_card.y + 12))
        cost_surf = self.small_font.render(cost_txt, True, cost_col)
        surface.blit(cost_surf, (slot_card.right - cost_surf.get_width() - 12, slot_card.y + 14))
        desc_surf = self.small_font.render(
            "Bring an additional hero into every future run.",
            True,
            COLORS["text_muted"],
        )
        surface.blit(desc_surf, (slot_card.x + 12, slot_card.y + 48))

        # Rows 1..N: Unlockable Summons
        for idx, summon_id in enumerate(self.summon_ids):
            summon = self.summons_data[summon_id]
            card = pygame.Rect(panel.x + 14, panel.y + 186 + idx * 116, panel.width - 28, 104)
            self.item_rects.append((2, idx + 1, card))

            is_unlocked = summon_id in self.meta.unlocked_summons
            is_cursor = self.active_col == 2 and self.col_cursors[2] == idx + 1

            bg = (56, 64, 92) if is_cursor else ((44, 42, 68) if is_unlocked else (31, 34, 46))
            pygame.draw.rect(surface, bg, card, border_radius=8)
            if is_cursor:
                pygame.draw.rect(surface, COLORS["gold"], card, width=2, border_radius=8)

            name_surf = self.body_font.render(summon["name"], True, COLORS["purple"] if is_unlocked else COLORS["text_light"])
            surface.blit(name_surf, (card.x + 12, card.y + 10))

            if is_unlocked:
                badge = self.small_font.render("UNLOCKED", True, COLORS["green"])
            else:
                s_cost = summon.get("unlock_cost", 150)
                b_col = COLORS["gold"] if self.meta.astral_shards >= s_cost else COLORS["red"]
                badge = self.small_font.render(f"{s_cost} Shards", True, b_col)
            surface.blit(badge, (card.right - badge.get_width() - 12, card.y + 12))

            ab = summon["ability"]
            meta_line = f"Cost: {ab['mp_cost']} MP   |   CTB Delay: x{ab['delay_multiplier']:.2f}"
            surface.blit(self.small_font.render(meta_line, True, COLORS["blue"]), (card.x + 12, card.y + 38))

            # Trim description neatly to fit card width
            short_desc = summon["description"]
            if len(short_desc) > 54:
                short_desc = short_desc[:51] + "..."
            surface.blit(self.small_font.render(short_desc, True, COLORS["text_muted"]), (card.x + 12, card.y + 66))

    def _draw_bottom_bar(self, surface: pygame.Surface) -> None:
        bar = pygame.Rect(16, SCREEN_HEIGHT - 64, SCREEN_WIDTH - 340, 48)
        pygame.draw.rect(surface, COLORS["panel_bg"], bar, border_radius=10)
        pygame.draw.rect(surface, COLORS["panel_border"], bar, width=1, border_radius=10)

        msg_surf = self.body_font.render(self.status_msg, True, COLORS["text_light"])
        surface.blit(msg_surf, (bar.x + 16, bar.y + 14))

        # Right-side Embark Button
        pygame.draw.rect(surface, COLORS["green"], self.embark_rect, border_radius=10)
        pygame.draw.rect(surface, (235, 250, 240), self.embark_rect, width=2, border_radius=10)
        btn_surf = self.header_font.render("EMBARK ON RUN [TAB]", True, COLORS["bg_dark"])
        surface.blit(btn_surf, btn_surf.get_rect(center=self.embark_rect.center))