from __future__ import annotations

from typing import Any, Callable
import pygame

from core.ctb_battle import Battler, load_json_data
from core.meta_state import MAX_ALLOWED_PARTY_SLOTS, MetaState
from core.run_state import RunState
from core.world_gen import PointOfInterest
from engine.scene_manager import BaseScene, SceneManager
from settings import COLORS, CONTROLS, SCREEN_HEIGHT, SCREEN_WIDTH


INN_REST_COST = 15

SLOT_LABELS = {
    "weapon": "WPN",
    "armor": "ARM",
    "accessory": "ACC",
    "consumable": "POTION",
}


class TownScene(BaseScene):
    """Interactive Town hub with Inn, Potion/Gear Shop, Alchemy Cauldron, and Astral Shrine."""

    def __init__(
        self,
        manager: SceneManager,
        poi: PointOfInterest,
        run: RunState,
        meta: MetaState,
        on_town_exit: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(manager)
        self.poi = poi
        self.run = run
        self.meta = meta
        self.on_town_exit = on_town_exit

        self.title_font = pygame.font.Font(None, 42)
        self.header_font = pygame.font.Font(None, 28)
        self.body_font = pygame.font.Font(None, 23)
        self.small_font = pygame.font.Font(None, 19)

        self.equipment_data: dict[str, Any] = load_json_data("equipment.json")
        self.items_data: dict[str, Any] = load_json_data("items.json")
        self.recipes_data: dict[str, Any] = load_json_data("recipes.json")
        self.jobs_data: dict[str, Any] = load_json_data("jobs.json")
        self.summons_data: dict[str, Any] = load_json_data("summons.json")

        for item_id, item in self.equipment_data.items():
            if item.get("unlocked_by_default") and item_id not in self.meta.unlocked_equipment:
                self.meta.unlocked_equipment.append(item_id)

        if not hasattr(self.run, "equipped_gear"):
            setattr(self.run, "equipped_gear", {})
        self.equipped_gear: dict[str, dict[str, str]] = getattr(self.run, "equipped_gear")
        for member in self.run.party:
            self.equipped_gear.setdefault(member.id, {})

        self.selected_member_idx: int = 0
        # Center column mode: "shop" or "alchemy"
        self.center_mode: str = "shop"

        # Navigation focus: col 0 = Inn & Party, col 1 = Shop / Alchemy, col 2 = Astral Shrine
        self.active_col: int = 0
        self.col_cursors: list[int] = [0, 0, 0]

        # Clickable hitboxes rebuilt each frame
        self.item_rects: list[tuple[int, int, pygame.Rect]] = []
        self.shop_tab_rect = pygame.Rect(436, 98, 190, 30)
        self.alchemy_tab_rect = pygame.Rect(634, 98, 194, 30)
        self.leave_rect = pygame.Rect(SCREEN_WIDTH - 250, SCREEN_HEIGHT - 62, 234, 46)

        self.status_msg = (
            f"Welcome to {self.poi.name}! Buy gear, brew drops in Alchemy [TAB], or visit the Shrine."
        )

    # ==========================================================================
    # DATA HELPERS
    # ==========================================================================

    def _get_shop_entries(self) -> list[dict[str, Any]]:
        """Combine purchasable Consumable Potions and unlocked Equipment."""
        entries: list[dict[str, Any]] = []

        for item_id, item in self.items_data.items():
            if item.get("category") == "consumable" and item.get("buy_price", 0) > 0:
                entries.append(
                    {
                        "kind": "consumable",
                        "id": item_id,
                        "name": item["name"],
                        "slot": "consumable",
                        "tier": 1,
                        "buy_price": int(item["buy_price"]),
                        "subtitle": item["description"],
                        "bonus_line": f"In Satchel: {self.run.get_item_count(item_id)}",
                    }
                )

        unlocked_eq = sorted(
            [iid for iid in self.equipment_data if iid in self.meta.unlocked_equipment],
            key=lambda iid: (self.equipment_data[iid].get("tier", 1), self.equipment_data[iid].get("buy_price", 0)),
        )
        for eq_id in unlocked_eq:
            eq = self.equipment_data[eq_id]
            entries.append(
                {
                    "kind": "equipment",
                    "id": eq_id,
                    "name": f"{eq['name']} (T{eq.get('tier', 1)})",
                    "slot": eq["slot"],
                    "tier": eq.get("tier", 1),
                    "buy_price": int(eq.get("buy_price", 50)),
                    "subtitle": eq["description"],
                    "bonus_line": self._format_stat_bonuses(eq.get("stat_bonuses", {})),
                }
            )

        return entries

    def _get_alchemy_entries(self) -> list[dict[str, Any]]:
        """Build list of alchemy recipes with live ingredient availability checks."""
        entries: list[dict[str, Any]] = []
        for recipe_id, recipe in self.recipes_data.items():
            result_id = recipe["result_item_id"]
            if result_id not in self.items_data:
                continue
            result_item = self.items_data[result_id]
            result_qty = int(recipe.get("result_quantity", 1))
            ingredients: dict[str, int] = recipe.get("ingredients", {})

            can_craft = True
            ing_parts: list[str] = []
            for mat_id, req_qty in ingredients.items():
                owned = self.run.get_item_count(mat_id)
                if owned < req_qty:
                    can_craft = False
                mat_name = self.items_data.get(mat_id, {}).get("name", mat_id)
                ing_parts.append(f"{mat_name} ({owned}/{req_qty})")

            entries.append(
                {
                    "recipe_id": recipe_id,
                    "result_item_id": result_id,
                    "result_qty": result_qty,
                    "name": f"{result_item['name']} x{result_qty}",
                    "owned_result": self.run.get_item_count(result_id),
                    "ingredients": ingredients,
                    "ingredients_line": "Requires: " + ", ".join(ing_parts),
                    "subtitle": recipe.get("description", result_item["description"]),
                    "can_craft": can_craft,
                }
            )
        return entries

    def _get_shrine_entries(self) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []

        slot_cost = self.meta.get_next_party_slot_cost()
        entries.append(
            {
                "kind": "party_slot",
                "id": "party_slot",
                "title": (
                    f"Unlock Party Slot {self.meta.max_party_slots + 1} (Next Run)"
                    if slot_cost is not None
                    else f"Party Capacity Maxed ({MAX_ALLOWED_PARTY_SLOTS}/{MAX_ALLOWED_PARTY_SLOTS})"
                ),
                "subtitle": "Permanently increases max party size for future runs.",
                "cost": slot_cost or 0,
                "unlocked": slot_cost is None,
            }
        )

        for item_id, item in self.equipment_data.items():
            if item.get("unlocked_by_default"):
                continue
            entries.append(
                {
                    "kind": "equipment",
                    "id": item_id,
                    "title": f"Blueprint: {item['name']}",
                    "subtitle": f"Adds Tier {item.get('tier', 2)} {item['slot']} to all Town Shops.",
                    "cost": int(item.get("unlock_cost", 100)),
                    "unlocked": item_id in self.meta.unlocked_equipment,
                }
            )

        for job_id, job in self.jobs_data.items():
            if job.get("unlocked_by_default") and job_id in self.meta.unlocked_jobs:
                continue
            entries.append(
                {
                    "kind": "job",
                    "id": job_id,
                    "title": f"Job Tome: {job['name']}",
                    "subtitle": "Unlocks class for party selection on future runs.",
                    "cost": int(job.get("unlock_cost", 120)),
                    "unlocked": job_id in self.meta.unlocked_jobs,
                }
            )

        for summon_id, summon in self.summons_data.items():
            entries.append(
                {
                    "kind": "summon",
                    "id": summon_id,
                    "title": summon["name"],
                    "subtitle": "Grants summon ability immediately & on all future runs.",
                    "cost": int(summon.get("unlock_cost", 150)),
                    "unlocked": summon_id in self.meta.unlocked_summons,
                }
            )

        return entries

    def _col_item_count(self, col: int) -> int:
        if col == 0:
            return 1 + len(self.run.party)
        if col == 1:
            if self.center_mode == "alchemy":
                return max(1, len(self._get_alchemy_entries()))
            return max(1, len(self._get_shop_entries()))
        return max(1, len(self._get_shrine_entries()))

    def _switch_center_mode(self, mode: str) -> None:
        if self.center_mode != mode:
            self.center_mode = mode
            self.col_cursors[1] = 0
        self.active_col = 1

    def _format_stat_bonuses(self, bonuses: dict[str, int]) -> str:
        labels = {
            "max_hp": "HP",
            "max_mp": "MP",
            "atk": "ATK",
            "def": "DEF",
            "mag": "MAG",
            "speed": "SPD",
        }
        parts = [f"+{val} {labels.get(stat, stat.upper())}" for stat, val in bonuses.items() if val != 0]
        return ", ".join(parts) if parts else "No stat bonus"

    def _apply_item_stats(self, member: Battler, item: dict[str, Any], sign: int = 1) -> None:
        bonuses = item.get("stat_bonuses", {})
        for stat, val in bonuses.items():
            delta = val * sign
            if stat == "max_hp":
                member.max_hp = max(1, member.max_hp + delta)
                member.hp = max(1, min(member.max_hp, member.hp + max(0, delta)))
            elif stat == "max_mp":
                member.max_mp = max(0, member.max_mp + delta)
                member.mp = max(0, min(member.max_mp, member.mp + max(0, delta)))
            elif stat == "atk":
                member.atk = max(1, member.atk + delta)
            elif stat == "def":
                member.defense = max(0, member.defense + delta)
            elif stat == "mag":
                member.mag = max(1, member.mag + delta)
            elif stat == "speed":
                member.speed = max(1, member.speed + delta)

    # ==========================================================================
    # INPUT HANDLING (KEYBOARD + MOUSE)
    # ==========================================================================

    def handle_events(self, events: list[pygame.event.Event]) -> None:
        for event in events:
            if event.type == pygame.KEYDOWN:
                if event.key in CONTROLS["cancel"]:
                    self._leave_town()
                    return
                if event.key == pygame.K_TAB:
                    next_mode = "alchemy" if self.center_mode == "shop" else "shop"
                    self._switch_center_mode(next_mode)
                    self.status_msg = (
                        "Opened the Alchemy Cauldron — brew enemy drops into potions & elixirs!"
                        if next_mode == "alchemy"
                        else "Opened the Supply & Gear Shop."
                    )
                    return
                self._handle_key(event.key)

            elif event.type == pygame.MOUSEMOTION:
                for col, row_idx, rect in self.item_rects:
                    if rect.collidepoint(event.pos):
                        self.active_col = col
                        self.col_cursors[col] = row_idx
                        if col == 0 and row_idx >= 1:
                            self.selected_member_idx = row_idx - 1

            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if self.leave_rect.collidepoint(event.pos):
                    self._leave_town()
                    return
                if self.shop_tab_rect.collidepoint(event.pos):
                    self._switch_center_mode("shop")
                    return
                if self.alchemy_tab_rect.collidepoint(event.pos):
                    self._switch_center_mode("alchemy")
                    return

                for col, row_idx, rect in self.item_rects:
                    if rect.collidepoint(event.pos):
                        self.active_col = col
                        self.col_cursors[col] = row_idx
                        if col == 0 and row_idx >= 1:
                            self.selected_member_idx = row_idx - 1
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
            if self.active_col == 0 and self.col_cursors[0] >= 1:
                self.selected_member_idx = self.col_cursors[0] - 1
        elif key in CONTROLS["down"]:
            count = self._col_item_count(self.active_col)
            self.col_cursors[self.active_col] = (self.col_cursors[self.active_col] + 1) % count
            if self.active_col == 0 and self.col_cursors[0] >= 1:
                self.selected_member_idx = self.col_cursors[0] - 1
        elif key in CONTROLS["confirm"]:
            self._activate_selection(self.active_col, self.col_cursors[self.active_col])

    def _activate_selection(self, col: int, row_idx: int) -> None:
        if col == 0:
            if row_idx == 0:
                self._use_inn()
            else:
                self.selected_member_idx = row_idx - 1
                member = self.run.party[self.selected_member_idx]
                self.status_msg = f"Selected {member.name} to equip purchased gear."

        elif col == 1:
            if self.center_mode == "alchemy":
                recipes = self._get_alchemy_entries()
                if not recipes or row_idx >= len(recipes):
                    return
                self._brew_recipe(recipes[row_idx])
            else:
                entries = self._get_shop_entries()
                if not entries or row_idx >= len(entries):
                    return
                entry = entries[row_idx]
                if entry["kind"] == "consumable":
                    self._buy_consumable(entry["id"])
                else:
                    self._buy_and_equip_item(entry["id"])

        elif col == 2:
            shrine_entries = self._get_shrine_entries()
            if not shrine_entries or row_idx >= len(shrine_entries):
                return
            self._purchase_shrine_unlock(shrine_entries[row_idx])

    def _use_inn(self) -> None:
        needs_healing = any(m.hp < m.max_hp or m.mp < m.max_mp for m in self.run.party)
        if not needs_healing:
            self.status_msg = "Your party is already at full HP and MP!"
            return

        if self.run.gold >= INN_REST_COST:
            self.run.gold -= INN_REST_COST
            self.run.rest_party()
            self.status_msg = f"Rested at {self.poi.name} Inn (-{INN_REST_COST}g). Full HP & MP restored!"
        else:
            for member in self.run.party:
                member.hp = max(member.hp, member.max_hp // 2)
                member.mp = max(member.mp, member.max_mp // 2)
            self.status_msg = f"Not enough gold ({INN_REST_COST}g) — Innkeeper offered a free cot (50% HP/MP)."

    def _buy_consumable(self, item_id: str) -> None:
        item = self.items_data[item_id]
        price = int(item.get("buy_price", 25))
        if self.run.gold < price:
            self.status_msg = f"Need {price}g for {item['name']} (You have {self.run.gold}g)."
            return

        self.run.gold -= price
        self.run.add_item(item_id, 1)
        total = self.run.get_item_count(item_id)
        self.status_msg = f"Bought {item['name']} for {price}g! (Now carrying {total})"

    def _brew_recipe(self, recipe_entry: dict[str, Any]) -> None:
        ingredients: dict[str, int] = recipe_entry["ingredients"]
        if not recipe_entry["can_craft"]:
            missing = [
                f"{req - self.run.get_item_count(mid)}x {self.items_data[mid]['name']}"
                for mid, req in ingredients.items()
                if self.run.get_item_count(mid) < req
            ]
            self.status_msg = f"Missing ingredients: {', '.join(missing)}."
            return

        # Consume required monster drops from satchel
        for mat_id, req_qty in ingredients.items():
            self.run.inventory[mat_id] -= req_qty
            if self.run.inventory[mat_id] <= 0:
                del self.run.inventory[mat_id]

        # Add brewed consumable to satchel
        result_id = recipe_entry["result_item_id"]
        result_qty = recipe_entry["result_qty"]
        self.run.add_item(result_id, result_qty)

        item_name = self.items_data[result_id]["name"]
        total_owned = self.run.get_item_count(result_id)
        self.status_msg = f"Brewed {result_qty}x {item_name} in the Alchemy Cauldron! (Satchel: {total_owned})"

    def _buy_and_equip_item(self, item_id: str) -> None:
        item = self.equipment_data[item_id]
        member = self.run.party[self.selected_member_idx]
        slot = item["slot"]
        member_gear = self.equipped_gear[member.id]

        if member_gear.get(slot) == item_id:
            self.status_msg = f"{member.name} already has {item['name']} equipped!"
            return

        price = int(item.get("buy_price", 50))
        old_item_id = member_gear.get(slot)
        refund = 0
        if old_item_id and old_item_id in self.equipment_data:
            refund = int(self.equipment_data[old_item_id].get("buy_price", 0)) // 2

        net_cost = max(0, price - refund)
        if self.run.gold < net_cost:
            self.status_msg = f"Need {net_cost}g for {item['name']} (You have {self.run.gold}g)."
            return

        self.run.gold -= net_cost
        if old_item_id and old_item_id in self.equipment_data:
            self._apply_item_stats(member, self.equipment_data[old_item_id], sign=-1)

        self._apply_item_stats(member, item, sign=1)
        member_gear[slot] = item_id

        trade_note = f" (traded old gear for {refund}g)" if refund > 0 else ""
        self.status_msg = f"Equipped {item['name']} on {member.name} for {net_cost}g{trade_note}!"

    def _purchase_shrine_unlock(self, entry: dict[str, Any]) -> None:
        if entry["unlocked"]:
            self.status_msg = f"{entry['title']} is already unlocked!"
            return

        cost = entry["cost"]
        kind = entry["kind"]
        target_id = entry["id"]

        if kind == "party_slot":
            if self.meta.unlock_next_party_slot():
                self.status_msg = (
                    f"Unlocked Party Slot {self.meta.max_party_slots} for {cost} Shards! "
                    f"(Active on your next expedition)"
                )
            else:
                self.status_msg = f"Need {cost} Astral Shards (You have {self.meta.astral_shards})."

        elif kind == "equipment":
            if self.meta.unlock_equipment(target_id, self.equipment_data):
                item_name = self.equipment_data[target_id]["name"]
                self.status_msg = f"Unlocked {item_name} blueprint! Now available in the Supply Shop."
            else:
                self.status_msg = f"Need {cost} Astral Shards (You have {self.meta.astral_shards})."

        elif kind == "job":
            if self.meta.unlock_job(target_id, self.jobs_data):
                job_name = self.jobs_data[target_id]["name"]
                self.status_msg = f"Unlocked {job_name} class for future runs!"
            else:
                self.status_msg = f"Need {cost} Astral Shards (You have {self.meta.astral_shards})."

        elif kind == "summon":
            if self.meta.unlock_summon(target_id, self.summons_data):
                if target_id not in self.run.equipped_summons:
                    self.run.equipped_summons.append(target_id)
                for member in self.run.party:
                    if target_id not in member.abilities:
                        member.abilities.append(target_id)
                summon_name = self.summons_data[target_id]["name"]
                self.status_msg = f"Unlocked {summon_name}! Added immediately to your party's battle skills."
            else:
                self.status_msg = f"Need {cost} Astral Shards (You have {self.meta.astral_shards})."

    def _leave_town(self) -> None:
        if self.on_town_exit:
            self.on_town_exit(f"Departed {self.poi.name}. Gold: {self.run.gold}g | Shards: {self.meta.astral_shards}")
        self.manager.pop()

    # ==========================================================================
    # RENDERING
    # ==========================================================================

    def draw(self, surface: pygame.Surface) -> None:
        surface.fill(COLORS["bg_dark"])
        self.item_rects.clear()

        self._draw_top_bar(surface)
        self._draw_inn_and_party_column(surface)
        self._draw_center_column(surface)
        self._draw_shrine_column(surface)
        self._draw_bottom_bar(surface)

    def _draw_top_bar(self, surface: pygame.Surface) -> None:
        bar = pygame.Rect(16, 14, SCREEN_WIDTH - 32, 58)
        pygame.draw.rect(surface, COLORS["panel_bg"], bar, border_radius=10)
        pygame.draw.rect(surface, COLORS["panel_border"], bar, width=2, border_radius=10)

        title = self.title_font.render(f"Town of {self.poi.name}", True, COLORS["gold"])
        surface.blit(title, (bar.x + 18, bar.y + 14))

        gold_pill = pygame.Rect(bar.right - 490, bar.y + 10, 220, 38)
        pygame.draw.rect(surface, (52, 48, 34), gold_pill, border_radius=8)
        pygame.draw.rect(surface, COLORS["gold"], gold_pill, width=2, border_radius=8)
        gold_surf = self.header_font.render(f"Run Gold: {self.run.gold}g", True, COLORS["gold"])
        surface.blit(gold_surf, gold_surf.get_rect(center=gold_pill.center))

        shard_pill = pygame.Rect(bar.right - 255, bar.y + 10, 238, 38)
        pygame.draw.rect(surface, (46, 42, 66), shard_pill, border_radius=8)
        pygame.draw.rect(surface, COLORS["purple"], shard_pill, width=2, border_radius=8)
        shard_surf = self.header_font.render(f"Shards: {self.meta.astral_shards}", True, COLORS["text_light"])
        surface.blit(shard_surf, shard_surf.get_rect(center=shard_pill.center))

    def _draw_inn_and_party_column(self, surface: pygame.Surface) -> None:
        panel = pygame.Rect(16, 86, 390, 556)
        border_col = COLORS["gold"] if self.active_col == 0 else COLORS["panel_border"]
        pygame.draw.rect(surface, COLORS["panel_bg"], panel, border_radius=10)
        pygame.draw.rect(surface, border_col, panel, width=2, border_radius=10)

        header = self.header_font.render("1. Inn, Party & Satchel", True, COLORS["gold"])
        surface.blit(header, (panel.x + 16, panel.y + 14))

        inn_card = pygame.Rect(panel.x + 14, panel.y + 46, panel.width - 28, 66)
        self.item_rects.append((0, 0, inn_card))
        is_inn_cursor = self.active_col == 0 and self.col_cursors[0] == 0

        pygame.draw.rect(surface, (56, 68, 92) if is_inn_cursor else (42, 54, 68), inn_card, border_radius=8)
        if is_inn_cursor:
            pygame.draw.rect(surface, COLORS["gold"], inn_card, width=2, border_radius=8)

        inn_title = self.body_font.render("Rest at Town Inn", True, COLORS["green"])
        cost_lbl = self.small_font.render(f"{INN_REST_COST} Gold", True, COLORS["gold"])
        inn_desc = self.small_font.render("Fully restores party HP & MP.", True, COLORS["text_light"])
        surface.blit(inn_title, (inn_card.x + 12, inn_card.y + 10))
        surface.blit(cost_lbl, (inn_card.right - cost_lbl.get_width() - 12, inn_card.y + 12))
        surface.blit(inn_desc, (inn_card.x + 12, inn_card.y + 38))

        sub = self.small_font.render("Select hero to equip purchased gear:", True, COLORS["text_muted"])
        surface.blit(sub, (panel.x + 16, panel.y + 120))

        card_h = 74 if len(self.run.party) >= 4 else 82
        card_gap = 78 if len(self.run.party) >= 4 else 88

        for idx, member in enumerate(self.run.party):
            card = pygame.Rect(panel.x + 14, panel.y + 142 + idx * card_gap, panel.width - 28, card_h)
            self.item_rects.append((0, idx + 1, card))

            is_cursor = self.active_col == 0 and self.col_cursors[0] == idx + 1
            is_selected_hero = idx == self.selected_member_idx

            bg = (56, 64, 92) if is_cursor else (42, 47, 65)
            pygame.draw.rect(surface, bg, card, border_radius=8)
            if is_cursor or is_selected_hero:
                outline = COLORS["gold"] if is_cursor else COLORS["blue"]
                pygame.draw.rect(surface, outline, card, width=2, border_radius=8)

            job_name = self.jobs_data.get(member.job_id, {}).get("name", member.job_id.title())
            name_surf = self.body_font.render(
                f"{member.name} (Lv.{member.level} {job_name})",
                True,
                COLORS["text_light"],
            )
            surface.blit(name_surf, (card.x + 10, card.y + 6))

            hp_mp = f"HP {member.hp}/{member.max_hp}  MP {member.mp}/{member.max_mp}"
            hp_surf = self.small_font.render(hp_mp, True, COLORS["green"])
            surface.blit(hp_surf, (card.right - hp_surf.get_width() - 10, card.y + 8))

            stats_txt = f"ATK {member.atk}  DEF {member.defense}  MAG {member.mag}  SPD {member.speed}"
            surface.blit(self.small_font.render(stats_txt, True, COLORS["text_muted"]), (card.x + 10, card.y + 30))

            gear = self.equipped_gear.get(member.id, {})
            wpn = self.equipment_data[gear["weapon"]]["name"] if "weapon" in gear else "—"
            arm = self.equipment_data[gear["armor"]]["name"] if "armor" in gear else "—"
            acc = self.equipment_data[gear["accessory"]]["name"] if "accessory" in gear else "—"
            gear_txt = f"Wpn: {wpn} | Arm: {arm} | Acc: {acc}"
            if len(gear_txt) > 52:
                gear_txt = gear_txt[:49] + "..."
            surface.blit(self.small_font.render(gear_txt, True, COLORS["blue"]), (card.x + 10, card.y + 52))

        # Satchel & Alchemy Materials summary footer inside left panel
        satchel_box = pygame.Rect(panel.x + 14, panel.bottom - 76, panel.width - 28, 64)
        pygame.draw.rect(surface, (28, 32, 44), satchel_box, border_radius=8)
        pygame.draw.rect(surface, (66, 74, 96), satchel_box, width=1, border_radius=8)

        potions = [
            f"{self.items_data[iid]['name']} x{qty}"
            for iid, qty in self.run.inventory.items()
            if iid in self.items_data and self.items_data[iid].get("category") == "consumable"
        ]
        mats = [
            f"{self.items_data[iid]['name']} x{qty}"
            for iid, qty in self.run.inventory.items()
            if iid in self.items_data and self.items_data[iid].get("category") == "material"
        ]
        pot_line = "Potions: " + (", ".join(potions) if potions else "None")
        mat_line = "Alchemy Drops: " + (", ".join(mats) if mats else "None yet")
        if len(pot_line) > 54:
            pot_line = pot_line[:51] + "..."
        if len(mat_line) > 54:
            mat_line = mat_line[:51] + "..."

        surface.blit(self.small_font.render(pot_line, True, COLORS["green"]), (satchel_box.x + 10, satchel_box.y + 10))
        surface.blit(self.small_font.render(mat_line, True, COLORS["gold"]), (satchel_box.x + 10, satchel_box.y + 34))

    def _draw_center_column(self, surface: pygame.Surface) -> None:
        """Draw Column 1 with switchable tabs for Supply & Gear Shop vs. Alchemy Cauldron."""
        panel = pygame.Rect(422, 86, 420, 556)
        border_col = COLORS["gold"] if self.active_col == 1 else COLORS["panel_border"]
        pygame.draw.rect(surface, COLORS["panel_bg"], panel, border_radius=10)
        pygame.draw.rect(surface, border_col, panel, width=2, border_radius=10)

        is_shop = self.center_mode == "shop"
        is_alchemy = self.center_mode == "alchemy"

        # Shop Tab Pill
        pygame.draw.rect(surface, (60, 68, 96) if is_shop else (36, 40, 54), self.shop_tab_rect, border_radius=6)
        if is_shop:
            pygame.draw.rect(surface, COLORS["gold"], self.shop_tab_rect, width=1, border_radius=6)
        shop_lbl = self.body_font.render("Supply & Gear", True, COLORS["gold"] if is_shop else COLORS["text_muted"])
        surface.blit(shop_lbl, shop_lbl.get_rect(center=self.shop_tab_rect.center))

        # Alchemy Cauldron Tab Pill
        pygame.draw.rect(
            surface,
            (54, 46, 82) if is_alchemy else (36, 40, 54),
            self.alchemy_tab_rect,
            border_radius=6,
        )
        if is_alchemy:
            pygame.draw.rect(surface, COLORS["purple"], self.alchemy_tab_rect, width=1, border_radius=6)
        alch_lbl = self.body_font.render(
            "Alchemy [TAB]",
            True,
            COLORS["purple"] if is_alchemy else COLORS["text_muted"],
        )
        surface.blit(alch_lbl, alch_lbl.get_rect(center=self.alchemy_tab_rect.center))

        if is_alchemy:
            self._draw_alchemy_list(surface, panel)
        else:
            self._draw_shop_list(surface, panel)

    def _draw_shop_list(self, surface: pygame.Surface, panel: pygame.Rect) -> None:
        target_hero = self.run.party[self.selected_member_idx]
        sub = self.small_font.render(
            f"Potions -> Satchel | Gear -> {target_hero.name} (50% trade-in)",
            True,
            COLORS["blue"],
        )
        surface.blit(sub, (panel.x + 16, panel.y + 48))

        entries = self._get_shop_entries()
        max_visible = 5
        cursor = min(self.col_cursors[1], max(0, len(entries) - 1))
        scroll_offset = max(0, min(cursor - 2, len(entries) - max_visible))

        if len(entries) > max_visible:
            cnt = self.small_font.render(f"({cursor + 1}/{len(entries)})", True, COLORS["text_muted"])
            surface.blit(cnt, (panel.right - cnt.get_width() - 16, panel.y + 48))

        member_gear = self.equipped_gear.get(target_hero.id, {})

        for visible_idx in range(min(max_visible, len(entries))):
            entry_idx = scroll_offset + visible_idx
            entry = entries[entry_idx]

            card = pygame.Rect(panel.x + 14, panel.y + 72 + visible_idx * 93, panel.width - 28, 83)
            self.item_rects.append((1, entry_idx, card))

            is_cursor = self.active_col == 1 and self.col_cursors[1] == entry_idx
            is_consumable = entry["kind"] == "consumable"
            already_equipped = (not is_consumable) and member_gear.get(entry["slot"]) == entry["id"]

            bg = (56, 64, 92) if is_cursor else ((40, 56, 48) if already_equipped else (42, 47, 65))
            pygame.draw.rect(surface, bg, card, border_radius=8)
            if is_cursor:
                pygame.draw.rect(surface, COLORS["gold"], card, width=2, border_radius=8)

            slot_tag = SLOT_LABELS.get(entry["slot"], "GEAR")
            title_col = COLORS["green"] if is_consumable else COLORS["text_light"]
            title_surf = self.body_font.render(f"[{slot_tag}] {entry['name']}", True, title_col)
            surface.blit(title_surf, (card.x + 12, card.y + 10))

            if already_equipped:
                price_surf = self.small_font.render("EQUIPPED", True, COLORS["green"])
            else:
                price = entry["buy_price"]
                can_afford = self.run.gold >= price
                price_surf = self.small_font.render(
                    f"{price}g",
                    True,
                    COLORS["gold"] if can_afford else COLORS["red"],
                )
            surface.blit(price_surf, (card.right - price_surf.get_width() - 12, card.y + 12))

            bonus_col = COLORS["blue"] if is_consumable else COLORS["green"]
            surface.blit(self.small_font.render(entry["bonus_line"], True, bonus_col), (card.x + 12, card.y + 36))
            surface.blit(self.small_font.render(entry["subtitle"], True, COLORS["text_muted"]), (card.x + 12, card.y + 58))

    def _draw_alchemy_list(self, surface: pygame.Surface, panel: pygame.Rect) -> None:
        sub = self.small_font.render(
            "Combine enemy material drops into potions & elixirs:",
            True,
            COLORS["purple"],
        )
        surface.blit(sub, (panel.x + 16, panel.y + 48))

        recipes = self._get_alchemy_entries()
        max_visible = 5
        cursor = min(self.col_cursors[1], max(0, len(recipes) - 1))
        scroll_offset = max(0, min(cursor - 2, len(recipes) - max_visible))

        if len(recipes) > max_visible:
            cnt = self.small_font.render(f"({cursor + 1}/{len(recipes)})", True, COLORS["text_muted"])
            surface.blit(cnt, (panel.right - cnt.get_width() - 16, panel.y + 48))

        for visible_idx in range(min(max_visible, len(recipes))):
            rec_idx = scroll_offset + visible_idx
            rec = recipes[rec_idx]

            card = pygame.Rect(panel.x + 14, panel.y + 72 + visible_idx * 93, panel.width - 28, 83)
            self.item_rects.append((1, rec_idx, card))

            is_cursor = self.active_col == 1 and self.col_cursors[1] == rec_idx
            can_craft = rec["can_craft"]

            bg = (58, 52, 86) if is_cursor else ((42, 54, 58) if can_craft else (34, 37, 48))
            pygame.draw.rect(surface, bg, card, border_radius=8)
            if is_cursor:
                pygame.draw.rect(surface, COLORS["gold"], card, width=2, border_radius=8)

            name_col = COLORS["text_light"] if can_craft else COLORS["text_muted"]
            title_surf = self.body_font.render(f"[BREW] {rec['name']}", True, name_col)
            surface.blit(title_surf, (card.x + 12, card.y + 10))

            status_txt = "READY TO BREW" if can_craft else f"Owned: {rec['owned_result']}"
            status_col = COLORS["green"] if can_craft else COLORS["text_muted"]
            status_surf = self.small_font.render(status_txt, True, status_col)
            surface.blit(status_surf, (card.right - status_surf.get_width() - 12, card.y + 12))

            ing_col = COLORS["gold"] if can_craft else COLORS["red"]
            surface.blit(self.small_font.render(rec["ingredients_line"], True, ing_col), (card.x + 12, card.y + 36))

            desc_txt = rec["subtitle"]
            if len(desc_txt) > 54:
                desc_txt = desc_txt[:51] + "..."
            surface.blit(self.small_font.render(desc_txt, True, COLORS["text_muted"]), (card.x + 12, card.y + 58))

    def _draw_shrine_column(self, surface: pygame.Surface) -> None:
        panel = pygame.Rect(858, 86, 406, 556)
        border_col = COLORS["gold"] if self.active_col == 2 else COLORS["panel_border"]
        pygame.draw.rect(surface, COLORS["panel_bg"], panel, border_radius=10)
        pygame.draw.rect(surface, border_col, panel, width=2, border_radius=10)

        header = self.header_font.render("3. Astral Shrine (Shards)", True, COLORS["gold"])
        surface.blit(header, (panel.x + 16, panel.y + 14))

        sub = self.small_font.render("Permanent unlocks saved to meta_save.json", True, COLORS["text_muted"])
        surface.blit(sub, (panel.x + 16, panel.y + 42))

        entries = self._get_shrine_entries()
        max_visible = 5
        cursor = min(self.col_cursors[2], max(0, len(entries) - 1))
        scroll_offset = max(0, min(cursor - 2, len(entries) - max_visible))

        if len(entries) > max_visible:
            cnt = self.small_font.render(f"({cursor + 1}/{len(entries)})", True, COLORS["text_muted"])
            surface.blit(cnt, (panel.right - cnt.get_width() - 16, panel.y + 16))

        for visible_idx in range(min(max_visible, len(entries))):
            entry_idx = scroll_offset + visible_idx
            entry = entries[entry_idx]

            card = pygame.Rect(panel.x + 14, panel.y + 68 + visible_idx * 94, panel.width - 28, 84)
            self.item_rects.append((2, entry_idx, card))

            is_cursor = self.active_col == 2 and self.col_cursors[2] == entry_idx
            is_unlocked = entry["unlocked"]

            bg = (56, 64, 92) if is_cursor else ((44, 42, 68) if is_unlocked else (34, 38, 52))
            pygame.draw.rect(surface, bg, card, border_radius=8)
            if is_cursor:
                pygame.draw.rect(surface, COLORS["gold"], card, width=2, border_radius=8)

            title_col = COLORS["purple"] if entry["kind"] == "summon" else COLORS["text_light"]
            title_surf = self.body_font.render(entry["title"], True, title_col)
            surface.blit(title_surf, (card.x + 12, card.y + 12))

            if is_unlocked:
                badge = self.small_font.render("UNLOCKED", True, COLORS["green"])
            else:
                cost = entry["cost"]
                b_col = COLORS["gold"] if self.meta.astral_shards >= cost else COLORS["red"]
                badge = self.small_font.render(f"{cost} Shards", True, b_col)
            surface.blit(badge, (card.right - badge.get_width() - 12, card.y + 14))

            sub_txt = entry["subtitle"]
            if len(sub_txt) > 52:
                sub_txt = sub_txt[:49] + "..."
            surface.blit(self.small_font.render(sub_txt, True, COLORS["text_muted"]), (card.x + 12, card.y + 46))

    def _draw_bottom_bar(self, surface: pygame.Surface) -> None:
        bar = pygame.Rect(16, SCREEN_HEIGHT - 62, SCREEN_WIDTH - 282, 46)
        pygame.draw.rect(surface, COLORS["panel_bg"], bar, border_radius=10)
        pygame.draw.rect(surface, COLORS["panel_border"], bar, width=1, border_radius=10)

        msg_surf = self.body_font.render(self.status_msg, True, COLORS["text_light"])
        surface.blit(msg_surf, (bar.x + 16, bar.y + 13))

        pygame.draw.rect(surface, COLORS["gold"], self.leave_rect, border_radius=10)
        pygame.draw.rect(surface, (255, 248, 220), self.leave_rect, width=2, border_radius=10)
        btn_surf = self.header_font.render("LEAVE TOWN [ESC]", True, COLORS["bg_dark"])
        surface.blit(btn_surf, btn_surf.get_rect(center=self.leave_rect.center))