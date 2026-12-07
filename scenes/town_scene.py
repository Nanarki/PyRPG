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
}


class TownScene(BaseScene):
    """Interactive Town hub with Inn healing, Gold Equipment Shop, and Astral Shrine."""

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
        self.jobs_data: dict[str, Any] = load_json_data("jobs.json")
        self.summons_data: dict[str, Any] = load_json_data("summons.json")

        # Ensure default unlocked gear exists in MetaState even on older saves
        for item_id, item in self.equipment_data.items():
            if item.get("unlocked_by_default") and item_id not in self.meta.unlocked_equipment:
                self.meta.unlocked_equipment.append(item_id)

        # Track equipped item IDs per battler on RunState: {battler_id: {"weapon": item_id, ...}}
        if not hasattr(self.run, "equipped_gear"):
            setattr(self.run, "equipped_gear", {})
        self.equipped_gear: dict[str, dict[str, str]] = getattr(self.run, "equipped_gear")
        for member in self.run.party:
            self.equipped_gear.setdefault(member.id, {})

        # Active party member selected to receive purchased gear
        self.selected_member_idx: int = 0

        # Navigation focus: col 0 = Inn & Party, col 1 = Equipment Shop, col 2 = Astral Shrine
        self.active_col: int = 0
        self.col_cursors: list[int] = [0, 0, 0]

        # Clickable hitboxes rebuilt each frame: (col, row_idx, pygame.Rect)
        self.item_rects: list[tuple[int, int, pygame.Rect]] = []
        self.leave_rect = pygame.Rect(SCREEN_WIDTH - 250, SCREEN_HEIGHT - 62, 234, 46)

        self.status_msg = f"Welcome to {self.poi.name}! Rest at the Inn, buy gear, or visit the Astral Shrine."

    # ==========================================================================
    # DATA HELPERS
    # ==========================================================================

    def _get_shop_items(self) -> list[str]:
        """Return unlocked equipment IDs sorted by tier then price."""
        unlocked = [
            item_id
            for item_id in self.equipment_data
            if item_id in self.meta.unlocked_equipment
        ]
        return sorted(
            unlocked,
            key=lambda iid: (self.equipment_data[iid].get("tier", 1), self.equipment_data[iid].get("buy_price", 0)),
        )

    def _get_shrine_entries(self) -> list[dict[str, Any]]:
        """Build list of permanent Astral Shard unlocks available at the Town Shrine."""
        entries: list[dict[str, Any]] = []

        # 1. Party Slot Expansion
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

        # 2. High-Tier Equipment Blueprints (adds immediately to Town Shop!)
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

        # 3. Unlockable Jobs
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

        # 4. Unlockable Summons (usable immediately if unlocked mid-run!)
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
            # Row 0 = Inn Rest, Rows 1..N = Party Members
            return 1 + len(self.run.party)
        if col == 1:
            return max(1, len(self._get_shop_items()))
        return max(1, len(self._get_shrine_entries()))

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
        """Apply (+1) or remove (-1) equipment stat bonuses on a Battler."""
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
        # Column 0: Inn & Party Selection
        if col == 0:
            if row_idx == 0:
                self._use_inn()
            else:
                self.selected_member_idx = row_idx - 1
                member = self.run.party[self.selected_member_idx]
                self.status_msg = f"Selected {member.name} to equip purchased gear."

        # Column 1: Equipment Shop (Gold)
        elif col == 1:
            shop_items = self._get_shop_items()
            if not shop_items or row_idx >= len(shop_items):
                return
            self._buy_and_equip_item(shop_items[row_idx])

        # Column 2: Astral Shrine (Astral Shards)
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
            # Free fallback rest if player has less than 15g so they are never stuck
            for member in self.run.party:
                member.hp = max(member.hp, member.max_hp // 2)
                member.mp = max(member.mp, member.max_mp // 2)
            self.status_msg = f"Not enough gold ({INN_REST_COST}g) — Innkeeper offered a free cot (50% HP/MP)."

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
                self.status_msg = f"Unlocked {item_name} blueprint! Now available in the Equipment Shop."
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
                # Also grant the newly unlocked summon immediately to the current run's party!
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
        self._draw_shop_column(surface)
        self._draw_shrine_column(surface)
        self._draw_bottom_bar(surface)

    def _draw_top_bar(self, surface: pygame.Surface) -> None:
        bar = pygame.Rect(16, 14, SCREEN_WIDTH - 32, 58)
        pygame.draw.rect(surface, COLORS["panel_bg"], bar, border_radius=10)
        pygame.draw.rect(surface, COLORS["panel_border"], bar, width=2, border_radius=10)

        title = self.title_font.render(f"Town of {self.poi.name}", True, COLORS["gold"])
        surface.blit(title, (bar.x + 18, bar.y + 14))

        # Gold Pill
        gold_pill = pygame.Rect(bar.right - 490, bar.y + 10, 220, 38)
        pygame.draw.rect(surface, (52, 48, 34), gold_pill, border_radius=8)
        pygame.draw.rect(surface, COLORS["gold"], gold_pill, width=2, border_radius=8)
        gold_surf = self.header_font.render(f"Run Gold: {self.run.gold}g", True, COLORS["gold"])
        surface.blit(gold_surf, gold_surf.get_rect(center=gold_pill.center))

        # Astral Shards Pill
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

        header = self.header_font.render("1. Inn & Active Party", True, COLORS["gold"])
        surface.blit(header, (panel.x + 16, panel.y + 14))

        # Row 0: Inn Rest Card
        inn_card = pygame.Rect(panel.x + 14, panel.y + 48, panel.width - 28, 72)
        self.item_rects.append((0, 0, inn_card))
        is_inn_cursor = self.active_col == 0 and self.col_cursors[0] == 0

        pygame.draw.rect(surface, (56, 68, 92) if is_inn_cursor else (42, 54, 68), inn_card, border_radius=8)
        if is_inn_cursor:
            pygame.draw.rect(surface, COLORS["gold"], inn_card, width=2, border_radius=8)

        inn_title = self.body_font.render("Rest at Town Inn", True, COLORS["green"])
        cost_lbl = self.small_font.render(f"{INN_REST_COST} Gold", True, COLORS["gold"])
        inn_desc = self.small_font.render("Fully restores party HP & MP.", True, COLORS["text_light"])
        surface.blit(inn_title, (inn_card.x + 12, inn_card.y + 12))
        surface.blit(cost_lbl, (inn_card.right - cost_lbl.get_width() - 12, inn_card.y + 14))
        surface.blit(inn_desc, (inn_card.x + 12, inn_card.y + 42))

        # Rows 1..N: Party Member Gear & Stats Cards
        sub = self.small_font.render("Select hero to equip purchased gear:", True, COLORS["text_muted"])
        surface.blit(sub, (panel.x + 16, panel.y + 132))

        for idx, member in enumerate(self.run.party):
            card = pygame.Rect(panel.x + 14, panel.y + 156 + idx * 96, panel.width - 28, 88)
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
            surface.blit(name_surf, (card.x + 10, card.y + 8))

            hp_mp = f"HP {member.hp}/{member.max_hp}   MP {member.mp}/{member.max_mp}"
            hp_surf = self.small_font.render(hp_mp, True, COLORS["green"])
            surface.blit(hp_surf, (card.right - hp_surf.get_width() - 10, card.y + 10))

            stats_txt = f"ATK {member.atk}  DEF {member.defense}  MAG {member.mag}  SPD {member.speed}"
            surface.blit(self.small_font.render(stats_txt, True, COLORS["text_muted"]), (card.x + 10, card.y + 34))

            # Equipped items line
            gear = self.equipped_gear.get(member.id, {})
            wpn = self.equipment_data[gear["weapon"]]["name"] if "weapon" in gear else "—"
            arm = self.equipment_data[gear["armor"]]["name"] if "armor" in gear else "—"
            acc = self.equipment_data[gear["accessory"]]["name"] if "accessory" in gear else "—"
            gear_txt = f"Wpn: {wpn} | Arm: {arm} | Acc: {acc}"
            if len(gear_txt) > 52:
                gear_txt = gear_txt[:49] + "..."
            surface.blit(self.small_font.render(gear_txt, True, COLORS["blue"]), (card.x + 10, card.y + 58))

    def _draw_shop_column(self, surface: pygame.Surface) -> None:
        panel = pygame.Rect(422, 86, 420, 556)
        border_col = COLORS["gold"] if self.active_col == 1 else COLORS["panel_border"]
        pygame.draw.rect(surface, COLORS["panel_bg"], panel, border_radius=10)
        pygame.draw.rect(surface, border_col, panel, width=2, border_radius=10)

        target_hero = self.run.party[self.selected_member_idx]
        header = self.header_font.render("2. Equipment Shop (Gold)", True, COLORS["gold"])
        surface.blit(header, (panel.x + 16, panel.y + 14))

        sub = self.small_font.render(
            f"Equipping onto: {target_hero.name} (50% trade-in on replaced gear)",
            True,
            COLORS["blue"],
        )
        surface.blit(sub, (panel.x + 16, panel.y + 42))

        shop_items = self._get_shop_items()
        max_visible = 5
        cursor = min(self.col_cursors[1], max(0, len(shop_items) - 1))
        scroll_offset = max(0, min(cursor - 2, len(shop_items) - max_visible))

        if len(shop_items) > max_visible:
            cnt = self.small_font.render(f"({cursor + 1}/{len(shop_items)})", True, COLORS["text_muted"])
            surface.blit(cnt, (panel.right - cnt.get_width() - 16, panel.y + 16))

        member_gear = self.equipped_gear.get(target_hero.id, {})

        for visible_idx in range(min(max_visible, len(shop_items))):
            item_idx = scroll_offset + visible_idx
            item_id = shop_items[item_idx]
            item = self.equipment_data[item_id]

            card = pygame.Rect(panel.x + 14, panel.y + 68 + visible_idx * 94, panel.width - 28, 84)
            self.item_rects.append((1, item_idx, card))

            is_cursor = self.active_col == 1 and self.col_cursors[1] == item_idx
            already_equipped = member_gear.get(item["slot"]) == item_id

            bg = (56, 64, 92) if is_cursor else ((40, 56, 48) if already_equipped else (42, 47, 65))
            pygame.draw.rect(surface, bg, card, border_radius=8)
            if is_cursor:
                pygame.draw.rect(surface, COLORS["gold"], card, width=2, border_radius=8)

            slot_tag = SLOT_LABELS.get(item["slot"], "GEAR")
            title_surf = self.body_font.render(
                f"[{slot_tag}] {item['name']} (T{item.get('tier', 1)})",
                True,
                COLORS["text_light"],
            )
            surface.blit(title_surf, (card.x + 12, card.y + 10))

            if already_equipped:
                price_surf = self.small_font.render("EQUIPPED", True, COLORS["green"])
            else:
                price = int(item.get("buy_price", 50))
                can_afford = self.run.gold >= price
                price_surf = self.small_font.render(
                    f"{price}g",
                    True,
                    COLORS["gold"] if can_afford else COLORS["red"],
                )
            surface.blit(price_surf, (card.right - price_surf.get_width() - 12, card.y + 12))

            bonus_str = self._format_stat_bonuses(item.get("stat_bonuses", {}))
            surface.blit(self.small_font.render(bonus_str, True, COLORS["green"]), (card.x + 12, card.y + 36))
            surface.blit(self.small_font.render(item["description"], True, COLORS["text_muted"]), (card.x + 12, card.y + 58))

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