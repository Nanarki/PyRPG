from __future__ import annotations

from typing import Any
import pygame

from core.ctb_battle import load_json_data
from core.meta_state import MetaState
from core.run_state import MAX_JOB_LEVEL, RunState
from engine.scene_manager import BaseScene, SceneManager
from settings import COLORS, CONTROLS, SCREEN_HEIGHT, SCREEN_WIDTH


class InventoryScene(BaseScene):
    """Overlay satchel screen for inspecting party gear, Job Levels/JP, using potions, and equipping dropped gear."""

    def __init__(
        self,
        manager: SceneManager,
        run: RunState,
        meta: MetaState,
    ) -> None:
        super().__init__(manager)
        self.run = run
        self.meta = meta

        self.title_font = pygame.font.Font(None, 42)
        self.header_font = pygame.font.Font(None, 28)
        self.body_font = pygame.font.Font(None, 23)
        self.small_font = pygame.font.Font(None, 19)

        self.items_data: dict[str, Any] = load_json_data("items.json")
        self.equipment_data: dict[str, Any] = load_json_data("equipment.json")
        self.jobs_data: dict[str, Any] = load_json_data("jobs.json")
        self.recipes_data: dict[str, Any] = load_json_data("recipes.json")

        self.material_uses: dict[str, list[str]] = self._build_material_usage_map()
        self.selected_member_idx: int = 0

        # Center column mode: "potions" or "gear_bag"
        self.center_mode: str = "potions"

        self.active_col: int = 1
        self.col_cursors: list[int] = [0, 0, 0]

        self.item_rects: list[tuple[int, int, pygame.Rect]] = []
        self.potions_tab_rect = pygame.Rect(442, 98, 190, 30)
        self.gear_tab_rect = pygame.Rect(640, 98, 194, 30)
        self.close_rect = pygame.Rect(SCREEN_WIDTH - 250, SCREEN_HEIGHT - 62, 234, 46)

        self.status_msg = "Inspect Job Levels & gear, use potions, or switch to Gear Bag [TAB] to equip drops."

    def _build_material_usage_map(self) -> dict[str, list[str]]:
        usage: dict[str, list[str]] = {}
        for recipe in self.recipes_data.values():
            result_id = recipe.get("result_item_id", "")
            result_name = self.items_data.get(result_id, {}).get("name", result_id)
            for mat_id in recipe.get("ingredients", {}):
                usage.setdefault(mat_id, [])
                if result_name not in usage[mat_id]:
                    usage[mat_id].append(result_name)
        return usage

    def _format_allowed_jobs(self, allowed_jobs: list[str] | None) -> str:
        if not allowed_jobs or "all" in allowed_jobs or len(allowed_jobs) >= len(self.jobs_data):
            return "All Classes"
        names = [self.jobs_data[j]["name"] for j in allowed_jobs if j in self.jobs_data]
        return ", ".join(names)

    def _format_stat_bonuses(self, bonuses: dict[str, int]) -> str:
        labels = {"max_hp": "HP", "max_mp": "MP", "atk": "ATK", "def": "DEF", "mag": "MAG", "speed": "SPD"}
        parts = [f"+{val} {labels.get(stat, stat.upper())}" for stat, val in bonuses.items() if val != 0]
        return ", ".join(parts) if parts else "No bonus"

    # ==========================================================================
    # INVENTORY FILTER HELPERS
    # ==========================================================================

    def _get_consumable_entries(self) -> list[tuple[str, int]]:
        entries: list[tuple[str, int]] = []
        for item_id, qty in self.run.inventory.items():
            if qty > 0 and item_id in self.items_data:
                if self.items_data[item_id].get("category") == "consumable":
                    entries.append((item_id, qty))
        return entries

    def _get_material_entries(self) -> list[tuple[str, int]]:
        entries: list[tuple[str, int]] = []
        for item_id, qty in self.run.inventory.items():
            if qty > 0 and item_id in self.items_data:
                if self.items_data[item_id].get("category") == "material":
                    entries.append((item_id, qty))
        return entries

    def _get_gear_bag_entries(self) -> list[str]:
        return [gid for gid in self.run.gear_bag if gid in self.equipment_data]

    def _col_item_count(self, col: int) -> int:
        if col == 0:
            return max(1, len(self.run.party))
        if col == 1:
            if self.center_mode == "gear_bag":
                return max(1, len(self._get_gear_bag_entries()))
            return max(1, len(self._get_consumable_entries()))
        return max(1, len(self._get_material_entries()))

    def _switch_center_mode(self, mode: str) -> None:
        if self.center_mode != mode:
            self.center_mode = mode
            self.col_cursors[1] = 0
        self.active_col = 1

    # ==========================================================================
    # INPUT HANDLING (KEYBOARD + MOUSE)
    # ==========================================================================

    def handle_events(self, events: list[pygame.event.Event]) -> None:
        for event in events:
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_i or event.key in CONTROLS["cancel"]:
                    self.manager.pop()
                    return
                if event.key == pygame.K_TAB:
                    next_mode = "gear_bag" if self.center_mode == "potions" else "potions"
                    self._switch_center_mode(next_mode)
                    return
                self._handle_key(event.key)

            elif event.type == pygame.MOUSEMOTION:
                for col, row_idx, rect in self.item_rects:
                    if rect.collidepoint(event.pos):
                        self.active_col = col
                        self.col_cursors[col] = row_idx
                        if col == 0:
                            self.selected_member_idx = row_idx

            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if self.close_rect.collidepoint(event.pos):
                    self.manager.pop()
                    return
                if self.potions_tab_rect.collidepoint(event.pos):
                    self._switch_center_mode("potions")
                    return
                if self.gear_tab_rect.collidepoint(event.pos):
                    self._switch_center_mode("gear_bag")
                    return

                for col, row_idx, rect in self.item_rects:
                    if rect.collidepoint(event.pos):
                        self.active_col = col
                        self.col_cursors[col] = row_idx
                        if col == 0:
                            self.selected_member_idx = row_idx
                        self._activate_selection(col, row_idx)
                        break

    def _handle_key(self, key: int) -> None:
        if key in CONTROLS["left"]:
            self.active_col = (self.active_col - 1) % 3
        elif key in CONTROLS["right"]:
            self.active_col = (self.active_col + 1) % 3
        elif key in CONTROLS["up"]:
            count = self._col_item_count(self.active_col)
            self.col_cursors[self.active_col] = (self.col_cursors[self.active_col] - 1) % count
            if self.active_col == 0:
                self.selected_member_idx = self.col_cursors[0]
        elif key in CONTROLS["down"]:
            count = self._col_item_count(self.active_col)
            self.col_cursors[self.active_col] = (self.col_cursors[self.active_col] + 1) % count
            if self.active_col == 0:
                self.selected_member_idx = self.col_cursors[0]
        elif key in CONTROLS["confirm"]:
            self._activate_selection(self.active_col, self.col_cursors[self.active_col])

    def _activate_selection(self, col: int, row_idx: int) -> None:
        if col == 0:
            self.selected_member_idx = row_idx
            member = self.run.party[self.selected_member_idx]
            self.status_msg = f"Selected {member.name} as target for potions and equipment."

        elif col == 1:
            member = self.run.party[self.selected_member_idx]
            if self.center_mode == "gear_bag":
                gear_list = self._get_gear_bag_entries()
                if not gear_list or row_idx >= len(gear_list):
                    self.status_msg = "No unequipped gear in Gear Bag."
                    return
                gear_id = gear_list[row_idx]
                ok, msg = self.run.equip_gear_on_member(member, gear_id, self.equipment_data, from_bag=True)
                if not ok:
                    allowed = self._format_allowed_jobs(self.equipment_data[gear_id].get("allowed_jobs"))
                    self.status_msg = f"{msg} (Allowed: {allowed})"
                else:
                    self.status_msg = msg
            else:
                consumables = self._get_consumable_entries()
                if not consumables or row_idx >= len(consumables):
                    self.status_msg = "No consumable potions in your satchel."
                    return
                item_id, _ = consumables[row_idx]
                _, msg = self.run.use_consumable_on_member(item_id, member, self.items_data)
                self.status_msg = msg

        elif col == 2:
            materials = self._get_material_entries()
            if not materials or row_idx >= len(materials):
                self.status_msg = "Defeat enemies or open chests to gather alchemy drops."
                return
            mat_id, _ = materials[row_idx]
            mat_name = self.items_data[mat_id]["name"]
            crafts = self.material_uses.get(mat_id, [])
            if crafts:
                self.status_msg = f"{mat_name} — Brews into: {', '.join(crafts)} at any Town Cauldron."
            else:
                self.status_msg = f"{mat_name}: {self.items_data[mat_id]['description']}"

    # ==========================================================================
    # RENDERING
    # ==========================================================================

    def draw(self, surface: pygame.Surface) -> None:
        surface.fill(COLORS["bg_dark"])
        self.item_rects.clear()

        self._draw_top_bar(surface)
        self._draw_party_gear_column(surface)
        self._draw_center_column(surface)
        self._draw_materials_column(surface)
        self._draw_bottom_bar(surface)

    def _draw_top_bar(self, surface: pygame.Surface) -> None:
        bar = pygame.Rect(16, 14, SCREEN_WIDTH - 32, 58)
        pygame.draw.rect(surface, COLORS["panel_bg"], bar, border_radius=10)
        pygame.draw.rect(surface, COLORS["panel_border"], bar, width=2, border_radius=10)

        title = self.title_font.render("Party Satchel, Jobs & Gear", True, COLORS["gold"])
        surface.blit(title, (bar.x + 18, bar.y + 14))

        xp_surf = self.small_font.render(
            f"Run XP Pool: {self.run.run_xp}   |   Battles Won: {self.run.battles_won}",
            True,
            COLORS["text_muted"],
        )
        surface.blit(xp_surf, (bar.centerx - xp_surf.get_width() // 2 + 20, bar.y + 22))

        gold_pill = pygame.Rect(bar.right - 490, bar.y + 10, 220, 38)
        pygame.draw.rect(surface, (52, 48, 34), gold_pill, border_radius=8)
        pygame.draw.rect(surface, COLORS["gold"], gold_pill, width=2, border_radius=8)
        gold_surf = self.header_font.render(f"Gold: {self.run.gold}g", True, COLORS["gold"])
        surface.blit(gold_surf, gold_surf.get_rect(center=gold_pill.center))

        shard_pill = pygame.Rect(bar.right - 255, bar.y + 10, 238, 38)
        pygame.draw.rect(surface, (46, 42, 66), shard_pill, border_radius=8)
        pygame.draw.rect(surface, COLORS["purple"], shard_pill, width=2, border_radius=8)
        shard_surf = self.header_font.render(f"Shards: {self.meta.astral_shards}", True, COLORS["text_light"])
        surface.blit(shard_surf, shard_surf.get_rect(center=shard_pill.center))

    def _draw_party_gear_column(self, surface: pygame.Surface) -> None:
        panel = pygame.Rect(16, 86, 396, 556)
        border_col = COLORS["gold"] if self.active_col == 0 else COLORS["panel_border"]
        pygame.draw.rect(surface, COLORS["panel_bg"], panel, border_radius=10)
        pygame.draw.rect(surface, border_col, panel, width=2, border_radius=10)

        header = self.header_font.render("1. Party, Job Levels & Gear", True, COLORS["gold"])
        surface.blit(header, (panel.x + 16, panel.y + 14))

        sub = self.small_font.render("Select a hero to use potions or equip gear:", True, COLORS["text_muted"])
        surface.blit(sub, (panel.x + 16, panel.y + 42))

        card_h = 114 if len(self.run.party) <= 3 else 110
        card_gap = 122 if len(self.run.party) <= 3 else 116

        for idx, member in enumerate(self.run.party):
            card = pygame.Rect(panel.x + 14, panel.y + 68 + idx * card_gap, panel.width - 28, card_h)
            self.item_rects.append((0, idx, card))

            is_cursor = self.active_col == 0 and self.col_cursors[0] == idx
            is_selected = idx == self.selected_member_idx

            bg = (56, 64, 92) if is_cursor else (42, 47, 65)
            pygame.draw.rect(surface, bg, card, border_radius=8)
            if is_cursor or is_selected:
                outline = COLORS["gold"] if is_cursor else COLORS["blue"]
                pygame.draw.rect(surface, outline, card, width=2, border_radius=8)

            job_name = self.jobs_data.get(member.job_id, {}).get("name", member.job_id.title())
            job_lvl = self.run.get_job_level(member.job_id)
            jp_cur = self.run.get_job_jp(member.job_id)
            jp_next = self.run.get_jp_for_next_level(member.job_id)
            jp_str = f"{jp_cur}/{jp_next} JP" if jp_next is not None else "MAX"

            name_surf = self.body_font.render(
                f"{member.name} (Lv.{member.level}) — {job_name} J.Lv.{job_lvl}",
                True,
                COLORS["text_light"],
            )
            surface.blit(name_surf, (card.x + 12, card.y + 8))

            vitals = f"HP {member.hp}/{member.max_hp}  MP {member.mp}/{member.max_mp}  [{jp_str}]"
            vitals_col = COLORS["green"] if member.hp > member.max_hp * 0.35 else COLORS["red"]
            surface.blit(self.small_font.render(vitals, True, vitals_col), (card.x + 12, card.y + 32))

            stats = f"ATK {member.atk}  DEF {member.defense}  MAG {member.mag}  SPD {member.speed}"
            surface.blit(self.small_font.render(stats, True, COLORS["text_muted"]), (card.x + 12, card.y + 52))

            gear = self.run.equipped_gear.get(member.id, {})
            wpn = self.equipment_data[gear["weapon"]]["name"] if gear.get("weapon") in self.equipment_data else "None"
            arm = self.equipment_data[gear["armor"]]["name"] if gear.get("armor") in self.equipment_data else "None"
            acc = self.equipment_data[gear["accessory"]]["name"] if gear.get("accessory") in self.equipment_data else "None"

            gear_line_1 = f"Wpn: {wpn}  |  Arm: {arm}"
            gear_line_2 = f"Acc: {acc}"
            if len(gear_line_1) > 48:
                gear_line_1 = gear_line_1[:45] + "..."
            surface.blit(self.small_font.render(gear_line_1, True, COLORS["blue"]), (card.x + 12, card.y + 72))
            surface.blit(self.small_font.render(gear_line_2, True, COLORS["blue"]), (card.x + 12, card.y + 90))

    def _draw_center_column(self, surface: pygame.Surface) -> None:
        panel = pygame.Rect(428, 86, 420, 556)
        border_col = COLORS["gold"] if self.active_col == 1 else COLORS["panel_border"]
        pygame.draw.rect(surface, COLORS["panel_bg"], panel, border_radius=10)
        pygame.draw.rect(surface, border_col, panel, width=2, border_radius=10)

        is_pot = self.center_mode == "potions"
        is_bag = self.center_mode == "gear_bag"

        pygame.draw.rect(surface, (56, 68, 88) if is_pot else (36, 40, 54), self.potions_tab_rect, border_radius=6)
        if is_pot:
            pygame.draw.rect(surface, COLORS["green"], self.potions_tab_rect, width=1, border_radius=6)
        pot_lbl = self.body_font.render("Potions", True, COLORS["green"] if is_pot else COLORS["text_muted"])
        surface.blit(pot_lbl, pot_lbl.get_rect(center=self.potions_tab_rect.center))

        bag_count = len(self._get_gear_bag_entries())
        pygame.draw.rect(surface, (56, 64, 92) if is_bag else (36, 40, 54), self.gear_tab_rect, border_radius=6)
        if is_bag:
            pygame.draw.rect(surface, COLORS["gold"], self.gear_tab_rect, width=1, border_radius=6)
        bag_lbl = self.body_font.render(
            f"Gear Bag ({bag_count})",
            True,
            COLORS["gold"] if is_bag else COLORS["text_muted"],
        )
        surface.blit(bag_lbl, bag_lbl.get_rect(center=self.gear_tab_rect.center))

        if is_bag:
            self._draw_gear_bag_list(surface, panel)
        else:
            self._draw_consumables_list(surface, panel)

    def _draw_consumables_list(self, surface: pygame.Surface, panel: pygame.Rect) -> None:
        target_hero = self.run.party[self.selected_member_idx]
        sub = self.small_font.render(
            f"Click or press ENTER to use on {target_hero.name}:",
            True,
            COLORS["blue"],
        )
        surface.blit(sub, (panel.x + 16, panel.y + 48))

        consumables = self._get_consumable_entries()
        if not consumables:
            empty = self.body_font.render("No potions in satchel.", True, COLORS["text_muted"])
            hint = self.small_font.render("Buy potions in Town or brew them via Alchemy.", True, COLORS["text_muted"])
            surface.blit(empty, (panel.x + 20, panel.y + 90))
            surface.blit(hint, (panel.x + 20, panel.y + 118))
            return

        max_visible = 5
        cursor = min(self.col_cursors[1], len(consumables) - 1)
        scroll_offset = max(0, min(cursor - 2, len(consumables) - max_visible))

        for visible_idx in range(min(max_visible, len(consumables))):
            entry_idx = scroll_offset + visible_idx
            item_id, qty = consumables[entry_idx]
            item = self.items_data[item_id]

            card = pygame.Rect(panel.x + 14, panel.y + 72 + visible_idx * 93, panel.width - 28, 83)
            self.item_rects.append((1, entry_idx, card))

            is_cursor = self.active_col == 1 and self.col_cursors[1] == entry_idx
            pygame.draw.rect(surface, (56, 68, 88) if is_cursor else (42, 49, 64), card, border_radius=8)
            if is_cursor:
                pygame.draw.rect(surface, COLORS["gold"], card, width=2, border_radius=8)

            name_surf = self.body_font.render(f"{item['name']}  (x{qty})", True, COLORS["green"])
            surface.blit(name_surf, (card.x + 12, card.y + 10))

            use_lbl = self.small_font.render(f"USE -> {target_hero.name.upper()}", True, COLORS["gold"])
            surface.blit(use_lbl, (card.right - use_lbl.get_width() - 12, card.y + 12))

            delay = item.get("delay_multiplier", 0.75)
            speed_surf = self.small_font.render(f"Battle CTB Recovery: x{delay:.2f}", True, COLORS["blue"])
            surface.blit(speed_surf, (card.x + 12, card.y + 36))

            desc_txt = item["description"]
            if len(desc_txt) > 54:
                desc_txt = desc_txt[:51] + "..."
            surface.blit(self.small_font.render(desc_txt, True, COLORS["text_muted"]), (card.x + 12, card.y + 58))

    def _draw_gear_bag_list(self, surface: pygame.Surface, panel: pygame.Rect) -> None:
        target_hero = self.run.party[self.selected_member_idx]
        sub = self.small_font.render(
            f"Click or press ENTER to equip onto {target_hero.name}:",
            True,
            COLORS["gold"],
        )
        surface.blit(sub, (panel.x + 16, panel.y + 48))

        gear_list = self._get_gear_bag_entries()
        if not gear_list:
            empty = self.body_font.render("Gear Bag is empty.", True, COLORS["text_muted"])
            hint = self.small_font.render("Find equipment in Dungeon Chests, Monster Drops, or Shops.", True, COLORS["text_muted"])
            surface.blit(empty, (panel.x + 20, panel.y + 90))
            surface.blit(hint, (panel.x + 20, panel.y + 118))
            return

        max_visible = 5
        cursor = min(self.col_cursors[1], len(gear_list) - 1)
        scroll_offset = max(0, min(cursor - 2, len(gear_list) - max_visible))

        for visible_idx in range(min(max_visible, len(gear_list))):
            gear_idx = scroll_offset + visible_idx
            gear_id = gear_list[gear_idx]
            eq = self.equipment_data[gear_id]

            card = pygame.Rect(panel.x + 14, panel.y + 72 + visible_idx * 93, panel.width - 28, 83)
            self.item_rects.append((1, gear_idx, card))

            is_cursor = self.active_col == 1 and self.col_cursors[1] == gear_idx
            can_equip, _ = self.run.can_equip_item(target_hero, gear_id, self.equipment_data)

            bg = (56, 64, 92) if is_cursor else ((42, 47, 65) if can_equip else (30, 32, 42))
            pygame.draw.rect(surface, bg, card, border_radius=8)
            if is_cursor:
                pygame.draw.rect(surface, COLORS["gold"], card, width=2, border_radius=8)

            slot_tag = eq["slot"].upper()
            title_col = COLORS["text_light"] if can_equip else COLORS["text_muted"]
            name_surf = self.body_font.render(f"[{slot_tag}] {eq['name']}", True, title_col)
            surface.blit(name_surf, (card.x + 12, card.y + 10))

            status_lbl = (
                self.small_font.render(f"EQUIP -> {target_hero.name.upper()}", True, COLORS["green"])
                if can_equip
                else self.small_font.render("RESTRICTED", True, COLORS["red"])
            )
            surface.blit(status_lbl, (card.right - status_lbl.get_width() - 12, card.y + 12))

            bonus_str = self._format_stat_bonuses(eq.get("stat_bonuses", {}))
            surface.blit(
                self.small_font.render(bonus_str, True, COLORS["green"] if can_equip else COLORS["text_muted"]),
                (card.x + 12, card.y + 36),
            )

            allowed_str = f"Classes: {self._format_allowed_jobs(eq.get('allowed_jobs'))}"
            surface.blit(
                self.small_font.render(allowed_str, True, COLORS["blue"] if can_equip else COLORS["red"]),
                (card.x + 12, card.y + 58),
            )

    def _draw_materials_column(self, surface: pygame.Surface) -> None:
        panel = pygame.Rect(864, 86, 400, 556)
        border_col = COLORS["gold"] if self.active_col == 2 else COLORS["panel_border"]
        pygame.draw.rect(surface, COLORS["panel_bg"], panel, border_radius=10)
        pygame.draw.rect(surface, border_col, panel, width=2, border_radius=10)

        header = self.header_font.render("3. Alchemy Materials", True, COLORS["purple"])
        surface.blit(header, (panel.x + 16, panel.y + 14))

        sub = self.small_font.render("Monster drops & forage for Town Cauldron:", True, COLORS["text_muted"])
        surface.blit(sub, (panel.x + 16, panel.y + 42))

        materials = self._get_material_entries()
        if not materials:
            empty = self.body_font.render("No alchemy drops collected yet.", True, COLORS["text_muted"])
            hint = self.small_font.render("Defeat monsters or search dungeon floors.", True, COLORS["text_muted"])
            surface.blit(empty, (panel.x + 20, panel.y + 90))
            surface.blit(hint, (panel.x + 20, panel.y + 118))
            return

        max_visible = 5
        cursor = min(self.col_cursors[2], len(materials) - 1)
        scroll_offset = max(0, min(cursor - 2, len(materials) - max_visible))

        for visible_idx in range(min(max_visible, len(materials))):
            entry_idx = scroll_offset + visible_idx
            mat_id, qty = materials[entry_idx]
            mat = self.items_data[mat_id]

            card = pygame.Rect(panel.x + 14, panel.y + 68 + visible_idx * 94, panel.width - 28, 84)
            self.item_rects.append((2, entry_idx, card))

            is_cursor = self.active_col == 2 and self.col_cursors[2] == entry_idx
            pygame.draw.rect(surface, (58, 52, 86) if is_cursor else (42, 42, 62), card, border_radius=8)
            if is_cursor:
                pygame.draw.rect(surface, COLORS["gold"], card, width=2, border_radius=8)

            name_surf = self.body_font.render(f"{mat['name']}  (x{qty})", True, COLORS["text_light"])
            surface.blit(name_surf, (card.x + 12, card.y + 10))

            sell_val = mat.get("sell_value", 10)
            val_surf = self.small_font.render(f"Value: {sell_val}g", True, COLORS["text_muted"])
            surface.blit(val_surf, (card.right - val_surf.get_width() - 12, card.y + 12))

            crafts = self.material_uses.get(mat_id, [])
            craft_line = "Brews: " + (", ".join(crafts) if crafts else "Special Catalyst")
            if len(craft_line) > 50:
                craft_line = craft_line[:47] + "..."
            surface.blit(self.small_font.render(craft_line, True, COLORS["gold"]), (card.x + 12, card.y + 36))

            desc_txt = mat["description"]
            if len(desc_txt) > 52:
                desc_txt = desc_txt[:49] + "..."
            surface.blit(self.small_font.render(desc_txt, True, COLORS["text_muted"]), (card.x + 12, card.y + 58))

    def _draw_bottom_bar(self, surface: pygame.Surface) -> None:
        bar = pygame.Rect(16, SCREEN_HEIGHT - 62, SCREEN_WIDTH - 282, 46)
        pygame.draw.rect(surface, COLORS["panel_bg"], bar, border_radius=10)
        pygame.draw.rect(surface, COLORS["panel_border"], bar, width=1, border_radius=10)

        msg_surf = self.body_font.render(self.status_msg, True, COLORS["text_light"])
        surface.blit(msg_surf, (bar.x + 16, bar.y + 13))

        pygame.draw.rect(surface, COLORS["blue"], self.close_rect, border_radius=10)
        pygame.draw.rect(surface, (235, 245, 255), self.close_rect, width=2, border_radius=10)
        btn_surf = self.header_font.render("CLOSE [I / ESC]", True, COLORS["bg_dark"])
        surface.blit(btn_surf, btn_surf.get_rect(center=self.close_rect.center))