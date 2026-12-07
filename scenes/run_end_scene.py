from __future__ import annotations

from typing import Any
import pygame

from core.ctb_battle import load_json_data
from core.meta_state import MetaState
from core.run_state import RunState
from core.world_gen import WorldMap
from engine.scene_manager import BaseScene, SceneManager
from settings import COLORS, CONTROLS, SCREEN_HEIGHT, SCREEN_WIDTH


class RunEndScene(BaseScene):
    """Displays Victory or Defeat summary at the end of a run and returns to PrepScene."""

    def __init__(
        self,
        manager: SceneManager,
        run: RunState,
        meta: MetaState,
        world: WorldMap,
        victory: bool,
        shards_earned: int = 0,
        summary_subtitle: str = "",
    ) -> None:
        super().__init__(manager)
        self.run = run
        self.meta = meta
        self.world = world
        self.victory = victory
        self.shards_earned = max(0, shards_earned)
        self.summary_subtitle = summary_subtitle or (
            "All dungeons on the continent have been conquered!"
            if victory
            else "Your expedition ended in defeat, but your Astral Shards remain."
        )

        self.title_font = pygame.font.Font(None, 48)
        self.header_font = pygame.font.Font(None, 28)
        self.body_font = pygame.font.Font(None, 24)
        self.small_font = pygame.font.Font(None, 20)

        self.jobs_data: dict[str, Any] = load_json_data("jobs.json")
        self.items_data: dict[str, Any] = load_json_data("items.json")

        self.total_dungeons = sum(1 for p in self.world.pois if p.poi_type == "dungeon")
        self.cleared_dungeons = sum(1 for p in self.world.pois if p.poi_type == "dungeon" and p.cleared)
        self.total_caves = sum(1 for p in self.world.pois if p.poi_type == "cave")
        self.cleared_caves = sum(1 for p in self.world.pois if p.poi_type == "cave" and p.cleared)

        self.continue_rect = pygame.Rect(SCREEN_WIDTH // 2 - 190, SCREEN_HEIGHT - 74, 380, 50)

    # ==========================================================================
    # INPUT HANDLING
    # ==========================================================================

    def handle_events(self, events: list[pygame.event.Event]) -> None:
        for event in events:
            if event.type == pygame.KEYDOWN:
                if event.key in CONTROLS["confirm"] or event.key in CONTROLS["cancel"]:
                    self._return_to_prep()
                    return
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if self.continue_rect.collidepoint(event.pos):
                    self._return_to_prep()
                    return

    def _return_to_prep(self) -> None:
        # Local import avoids circular dependency between OverworldScene and PrepScene
        from scenes.prep_scene import PrepScene

        self.manager.switch(PrepScene(self.manager))

    # ==========================================================================
    # RENDERING
    # ==========================================================================

    def draw(self, surface: pygame.Surface) -> None:
        surface.fill(COLORS["bg_dark"])

        self._draw_header_banner(surface)
        self._draw_stats_column(surface)
        self._draw_party_column(surface)
        self._draw_continue_button(surface)

    def _draw_header_banner(self, surface: pygame.Surface) -> None:
        banner = pygame.Rect(24, 18, SCREEN_WIDTH - 48, 96)
        accent = COLORS["gold"] if self.victory else COLORS["red"]

        pygame.draw.rect(surface, COLORS["panel_bg"], banner, border_radius=12)
        pygame.draw.rect(surface, accent, banner, width=3, border_radius=12)

        headline = "EXPEDITION VICTORY!" if self.victory else "EXPEDITION FAILED"
        head_surf = self.title_font.render(headline, True, accent)
        surface.blit(head_surf, head_surf.get_rect(center=(banner.centerx, banner.y + 34)))

        sub_surf = self.body_font.render(self.summary_subtitle, True, COLORS["text_light"])
        surface.blit(sub_surf, sub_surf.get_rect(center=(banner.centerx, banner.y + 70)))

    def _draw_stats_column(self, surface: pygame.Surface) -> None:
        panel = pygame.Rect(24, 132, 595, 496)
        pygame.draw.rect(surface, COLORS["panel_bg"], panel, border_radius=10)
        pygame.draw.rect(surface, COLORS["panel_border"], panel, width=2, border_radius=10)

        header = self.header_font.render("Expedition Report & Meta Progress", True, COLORS["gold"])
        surface.blit(header, (panel.x + 20, panel.y + 16))

        rows: list[tuple[str, str, tuple[int, int, int]]] = [
            ("World Seed", f"#{self.world.seed}", COLORS["text_light"]),
            ("Battles Won", str(self.run.battles_won), COLORS["text_light"]),
            (
                "Dungeons Conquered",
                f"{self.cleared_dungeons} / {self.total_dungeons}",
                COLORS["purple"],
            ),
            (
                "Caves Cleared",
                f"{self.cleared_caves} / {self.total_caves}",
                COLORS["blue"],
            ),
            ("Unspent Run Gold", f"{self.run.gold}g", COLORS["gold"]),
            (
                "Astral Shards Earned",
                f"+{self.shards_earned} Shards",
                COLORS["green"],
            ),
            (
                "Total Banked Astral Shards",
                f"{self.meta.astral_shards} Shards",
                COLORS["gold"],
            ),
            (
                "Lifetime Record (Wins / Runs)",
                f"{self.meta.runs_won} / {self.meta.runs_played}",
                COLORS["text_muted"],
            ),
        ]

        for idx, (label, value, val_color) in enumerate(rows):
            row_rect = pygame.Rect(panel.x + 18, panel.y + 56 + idx * 44, panel.width - 36, 36)
            pygame.draw.rect(surface, (42, 47, 65), row_rect, border_radius=6)

            lbl_surf = self.body_font.render(label, True, COLORS["text_light"])
            val_surf = self.body_font.render(value, True, val_color)
            surface.blit(lbl_surf, (row_rect.x + 14, row_rect.y + 8))
            surface.blit(val_surf, (row_rect.right - val_surf.get_width() - 14, row_rect.y + 8))

        # Unlock readiness hint at bottom of stats panel
        hint_box = pygame.Rect(panel.x + 18, panel.bottom - 72, panel.width - 36, 54)
        pygame.draw.rect(surface, (34, 32, 52), hint_box, border_radius=8)
        pygame.draw.rect(surface, COLORS["purple"], hint_box, width=1, border_radius=8)

        next_slot_cost = self.meta.get_next_party_slot_cost()
        if next_slot_cost is not None and self.meta.astral_shards >= next_slot_cost:
            hint_text = f"Astral Altar Ready: You can unlock Party Slot {self.meta.max_party_slots + 1} ({next_slot_cost} Shards)!"
            hint_col = COLORS["green"]
        else:
            hint_text = "Return to the Astral Altar to unlock new Jobs, Summons, or Party Slots."
            hint_col = COLORS["text_light"]

        hint_surf = self.small_font.render(hint_text, True, hint_col)
        surface.blit(hint_surf, hint_surf.get_rect(center=hint_box.center))

    def _draw_party_column(self, surface: pygame.Surface) -> None:
        panel = pygame.Rect(638, 132, 618, 496)
        pygame.draw.rect(surface, COLORS["panel_bg"], panel, border_radius=10)
        pygame.draw.rect(surface, COLORS["panel_border"], panel, width=2, border_radius=10)

        header = self.header_font.render("Final Party Roster", True, COLORS["gold"])
        surface.blit(header, (panel.x + 20, panel.y + 16))

        for idx, member in enumerate(self.run.party):
            card = pygame.Rect(panel.x + 18, panel.y + 56 + idx * 86, panel.width - 36, 76)
            pygame.draw.rect(surface, (42, 47, 65), card, border_radius=8)

            job_name = self.jobs_data.get(member.job_id, {}).get("name", member.job_id.title())
            name_surf = self.body_font.render(
                f"{member.name} — Lv.{member.level} {job_name}",
                True,
                COLORS["text_light"],
            )
            surface.blit(name_surf, (card.x + 14, card.y + 10))

            status_txt = f"SURVIVED ({member.hp}/{member.max_hp} HP)" if member.is_alive else "FALLEN"
            status_col = COLORS["green"] if member.is_alive else COLORS["red"]
            st_surf = self.small_font.render(status_txt, True, status_col)
            surface.blit(st_surf, (card.right - st_surf.get_width() - 14, card.y + 12))

            stats_line = (
                f"ATK {member.atk}   |   DEF {member.defense}   |   "
                f"MAG {member.mag}   |   SPD {member.speed}"
            )
            surface.blit(
                self.small_font.render(stats_line, True, COLORS["text_muted"]),
                (card.x + 14, card.y + 42),
            )

        # Collected Satchel summary at bottom of right panel
        satchel_box = pygame.Rect(panel.x + 18, panel.bottom - 86, panel.width - 36, 68)
        pygame.draw.rect(surface, (28, 32, 44), satchel_box, border_radius=8)
        pygame.draw.rect(surface, (66, 74, 96), satchel_box, width=1, border_radius=8)

        loot_items = [
            f"{self.items_data[iid]['name']} x{qty}"
            for iid, qty in self.run.inventory.items()
            if qty > 0 and iid in self.items_data
        ]
        loot_str = ", ".join(loot_items) if loot_items else "None"
        if len(loot_str) > 68:
            loot_str = loot_str[:65] + "..."

        surface.blit(
            self.small_font.render("Final Satchel Contents:", True, COLORS["gold"]),
            (satchel_box.x + 12, satchel_box.y + 10),
        )
        surface.blit(
            self.small_font.render(loot_str, True, COLORS["text_light"]),
            (satchel_box.x + 12, satchel_box.y + 36),
        )

    def _draw_continue_button(self, surface: pygame.Surface) -> None:
        btn_col = COLORS["gold"] if self.victory else COLORS["blue"]
        pygame.draw.rect(surface, btn_col, self.continue_rect, border_radius=10)
        pygame.draw.rect(surface, (245, 248, 255), self.continue_rect, width=2, border_radius=10)

        label = self.header_font.render("RETURN TO ASTRAL ALTAR [ENTER]", True, COLORS["bg_dark"])
        surface.blit(label, label.get_rect(center=self.continue_rect.center))