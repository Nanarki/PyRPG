from __future__ import annotations

from dataclasses import dataclass, field
import random
from typing import Any

from core.ctb_battle import Battler, load_json_data
from core.meta_state import MetaState


DEFAULT_HERO_NAMES = ["Alden", "Sera", "Lyra", "Kael"]
MAX_JOB_LEVEL = 5


@dataclass
class RunState:
    """Ephemeral state for a single roguelike expedition."""

    party: list[Battler]
    equipped_summons: list[str] = field(default_factory=list)
    inventory: dict[str, int] = field(default_factory=dict)
    equipped_gear: dict[str, dict[str, str]] = field(default_factory=dict)
    gear_bag: list[str] = field(default_factory=list)
    job_jp: dict[str, int] = field(default_factory=dict)
    job_levels: dict[str, int] = field(default_factory=dict)
    gold: int = 60
    run_xp: int = 0
    battles_won: int = 0
    caves_cleared: int = 0
    dungeons_cleared: int = 0
    world_seed: int = field(default_factory=lambda: random.randint(1000, 999999))

    @classmethod
    def start_new_run(
        cls,
        meta: MetaState,
        selected_jobs: list[str] | None = None,
        jobs_data: dict[str, Any] | None = None,
        world_seed: int | None = None,
    ) -> RunState:
        jobs = jobs_data or load_json_data("jobs.json")

        chosen = [j for j in (selected_jobs or []) if j in meta.unlocked_jobs and j in jobs]
        if not chosen:
            chosen = [j for j in meta.unlocked_jobs if j in jobs]
        if not chosen:
            chosen = ["warrior"]

        capped_jobs = chosen[: meta.max_party_slots]

        party: list[Battler] = []
        equipped_gear: dict[str, dict[str, str]] = {}
        job_jp: dict[str, int] = {jid: 0 for jid in jobs}
        job_levels: dict[str, int] = {jid: 1 for jid in jobs}

        for idx, job_id in enumerate(capped_jobs):
            hero_name = DEFAULT_HERO_NAMES[idx % len(DEFAULT_HERO_NAMES)]
            member = Battler.from_job(
                battler_id=f"p{idx + 1}",
                name=hero_name,
                job_id=job_id,
                jobs_data=jobs,
                level=1,
                team="party",
            )
            for summon_id in meta.unlocked_summons:
                if summon_id not in member.abilities:
                    member.abilities.append(summon_id)
            party.append(member)
            equipped_gear[member.id] = {}

        starter_inventory = {
            "health_potion": 2,
            "mana_tonic": 1,
        }

        return cls(
            party=party,
            equipped_summons=list(meta.unlocked_summons),
            inventory=starter_inventory,
            equipped_gear=equipped_gear,
            gear_bag=[],
            job_jp=job_jp,
            job_levels=job_levels,
            gold=60,
            run_xp=0,
            world_seed=world_seed if world_seed is not None else random.randint(1000, 999999),
        )

    # ==========================================================================
    # JOB POINT (JP) & JOB LEVEL SYSTEM
    # ==========================================================================

    def get_job_level(self, job_id: str) -> int:
        return self.job_levels.get(job_id, 1)

    def get_job_jp(self, job_id: str) -> int:
        return self.job_jp.get(job_id, 0)

    def get_jp_for_next_level(self, job_id: str) -> int | None:
        lvl = self.get_job_level(job_id)
        if lvl >= MAX_JOB_LEVEL:
            return None
        return lvl * 60

    def award_job_points(
        self,
        job_id: str,
        amount: int,
        jobs_data: dict[str, Any] | None = None,
    ) -> list[str]:
        """
        Add JP to a job class during the current run. Increasing Job Level grants
        bonus stats and unlocks new job abilities for every party member of that class.
        """
        if amount <= 0:
            return []
        jobs = jobs_data or load_json_data("jobs.json")
        if job_id not in jobs:
            return []

        job_def = jobs[job_id]
        job_name = job_def.get("name", job_id.title())
        self.job_jp[job_id] = self.job_jp.get(job_id, 0) + amount
        current_lvl = self.job_levels.get(job_id, 1)
        notes: list[str] = []

        while current_lvl < MAX_JOB_LEVEL:
            needed = current_lvl * 60
            if self.job_jp[job_id] < needed:
                break

            self.job_jp[job_id] -= needed
            current_lvl += 1
            self.job_levels[job_id] = current_lvl
            notes.append(f"{job_name} reached Job Lv.{current_lvl}!")

            bonuses = job_def.get("job_level_bonuses", {})
            jp_unlocks = job_def.get("jp_unlocks", [])

            for member in self.party:
                if member.job_id != job_id:
                    continue

                member.max_hp += int(bonuses.get("max_hp", 8))
                member.hp = min(member.max_hp, member.hp + int(bonuses.get("max_hp", 8)))
                member.max_mp += int(bonuses.get("max_mp", 4))
                member.mp = min(member.max_mp, member.mp + int(bonuses.get("max_mp", 4)))
                member.atk += int(bonuses.get("atk", 1))
                member.defense += int(bonuses.get("def", 1))
                member.mag += int(bonuses.get("mag", 1))
                member.speed += int(bonuses.get("speed", 1))

                for unlock in jp_unlocks:
                    ab_id = unlock["ability_id"]
                    if current_lvl >= unlock["job_level"] and ab_id not in member.abilities:
                        insert_pos = len(member.abilities)
                        for i, existing in enumerate(member.abilities):
                            if existing in self.equipped_summons:
                                insert_pos = i
                                break
                        member.abilities.insert(insert_pos, ab_id)
                        notes.append(f"{member.name} unlocked {ab_id}!")

        return notes

    # ==========================================================================
    # EQUIPMENT RESTRICTIONS & GEAR BAG HELPERS
    # ==========================================================================

    def can_equip_item(
        self,
        member: Battler,
        item_id: str,
        equipment_data: dict[str, Any] | None = None,
    ) -> tuple[bool, str]:
        eq_data = equipment_data or load_json_data("equipment.json")
        if item_id not in eq_data:
            return False, "Unknown equipment."
        item = eq_data[item_id]
        allowed = item.get("allowed_jobs")
        if not allowed or "all" in allowed or member.job_id in allowed:
            return True, ""
        return False, f"{member.name} cannot equip {item['name']}."

    def apply_equipment_stats(self, member: Battler, item: dict[str, Any], sign: int = 1) -> None:
        for stat, val in item.get("stat_bonuses", {}).items():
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

    def equip_gear_on_member(
        self,
        member: Battler,
        item_id: str,
        equipment_data: dict[str, Any] | None = None,
        from_bag: bool = False,
    ) -> tuple[bool, str]:
        eq_data = equipment_data or load_json_data("equipment.json")
        allowed, reason = self.can_equip_item(member, item_id, eq_data)
        if not allowed:
            return False, reason

        item = eq_data[item_id]
        slot = item["slot"]
        member_gear = self.equipped_gear.setdefault(member.id, {})

        if from_bag:
            if item_id not in self.gear_bag:
                return False, f"{item['name']} is not in the Gear Bag."
            self.gear_bag.remove(item_id)

        old_item_id = member_gear.get(slot)
        if old_item_id and old_item_id in eq_data:
            self.apply_equipment_stats(member, eq_data[old_item_id], sign=-1)
            self.gear_bag.append(old_item_id)

        self.apply_equipment_stats(member, item, sign=1)
        member_gear[slot] = item_id
        return True, f"Equipped {item['name']} on {member.name}!"

    # ==========================================================================
    # INVENTORY & CONSUMABLE HELPERS
    # ==========================================================================

    def add_item(self, item_id: str, quantity: int = 1) -> None:
        if quantity <= 0:
            return
        self.inventory[item_id] = self.inventory.get(item_id, 0) + quantity

    def get_item_count(self, item_id: str) -> int:
        return self.inventory.get(item_id, 0)

    def use_consumable_on_member(
        self,
        item_id: str,
        member: Battler,
        items_data: dict[str, Any] | None = None,
    ) -> tuple[bool, str]:
        items = items_data or load_json_data("items.json")
        if self.get_item_count(item_id) <= 0 or item_id not in items:
            return False, "Item not available."

        item = items[item_id]
        if item.get("category") != "consumable":
            return False, f"{item['name']} is an alchemy material and cannot be consumed directly."

        effect = item.get("effect_type")
        if effect == "heal_hp":
            if not member.is_alive or member.hp >= member.max_hp:
                return False, f"{member.name} does not need HP healing."
            healed = min(member.max_hp - member.hp, int(item.get("power", 50)))
            member.hp += healed
            msg = f"Used {item['name']} on {member.name} (+{healed} HP)."
        elif effect == "heal_mp":
            if not member.is_alive or member.mp >= member.max_mp:
                return False, f"{member.name} does not need MP recovery."
            restored = min(member.max_mp - member.mp, int(item.get("power", 25)))
            member.mp += restored
            msg = f"Used {item['name']} on {member.name} (+{restored} MP)."
        elif effect == "heal_both":
            if not member.is_alive or (member.hp >= member.max_hp and member.mp >= member.max_mp):
                return False, f"{member.name} is already at full HP and MP."
            healed = min(member.max_hp - member.hp, int(item.get("hp_power", 60)))
            restored = min(member.max_mp - member.mp, int(item.get("mp_power", 20)))
            member.hp += healed
            member.mp += restored
            msg = f"Used {item['name']} on {member.name} (+{healed} HP, +{restored} MP)."
        elif effect == "revive":
            if member.is_alive:
                return False, f"{member.name} is already conscious."
            member.hp = max(1, int(member.max_hp * float(item.get("power", 0.4))))
            msg = f"Revived {member.name} with {member.hp} HP!"
        else:
            return False, "Unknown item effect."

        self.inventory[item_id] -= 1
        if self.inventory[item_id] <= 0:
            del self.inventory[item_id]
        return True, msg

    # ==========================================================================
    # COMBAT & REWARD PROGRESSION
    # ==========================================================================

    def build_battle_abilities(
        self,
        base_abilities: dict[str, Any] | None = None,
        summons_data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        merged = dict(base_abilities or load_json_data("abilities.json"))
        summons = summons_data or load_json_data("summons.json")

        for summon_id in self.equipped_summons:
            if summon_id in summons and "ability" in summons[summon_id]:
                merged[summon_id] = summons[summon_id]["ability"]
        return merged

    def award_battle_victory(
        self,
        xp: int,
        shards: int,
        gold: int = 0,
        jp_bonus: int = 0,
        dropped_items: dict[str, int] | None = None,
        dropped_equipment: list[str] | None = None,
        meta: MetaState | None = None,
        poi_type: str | None = None,
        jobs_data: dict[str, Any] | None = None,
    ) -> list[str]:
        jobs = jobs_data or load_json_data("jobs.json")
        events: list[str] = []

        self.battles_won += 1
        self.gold += max(0, gold)
        self.run_xp += max(0, xp)

        if dropped_items:
            for item_id, qty in dropped_items.items():
                self.add_item(item_id, qty)

        if dropped_equipment:
            self.gear_bag.extend(dropped_equipment)

        if poi_type == "cave":
            self.caves_cleared += 1
        elif poi_type == "dungeon":
            self.dungeons_cleared += 1

        if shards > 0 and meta is not None:
            meta.add_shards(shards)

        # Award victory Job Points per active party member (more used classes grow faster)
        for member in self.party:
            if member.is_alive:
                jp_notes = self.award_job_points(member.job_id, 18 + jp_bonus, jobs_data=jobs)
                events.extend(jp_notes)

        # Character Run Level progression
        for member in self.party:
            xp_needed = member.level * 100
            while self.run_xp >= xp_needed:
                self.run_xp -= xp_needed
                member.level += 1
                growth = jobs[member.job_id]["growth_per_level"]

                member.max_hp += growth["max_hp"]
                member.hp = min(member.max_hp, member.hp + growth["max_hp"])
                member.max_mp += growth["max_mp"]
                member.mp = min(member.max_mp, member.mp + growth["max_mp"])
                member.atk += growth["atk"]
                member.defense += growth["def"]
                member.mag += growth["mag"]
                member.speed += growth["speed"]
                events.append(f"{member.name} reached Lv.{member.level}!")

                for unlock in jobs[member.job_id].get("unlockable_abilities", []):
                    ab_id = unlock["ability_id"]
                    if member.level >= unlock["level"] and ab_id not in member.abilities:
                        insert_pos = len(member.abilities)
                        for i, existing in enumerate(member.abilities):
                            if existing in self.equipped_summons:
                                insert_pos = i
                                break
                        member.abilities.insert(insert_pos, ab_id)
                        events.append(f"{member.name} learned {ab_id}!")

                xp_needed = member.level * 100

        return events

    def rest_party(self) -> None:
        for member in self.party:
            member.hp = member.max_hp
            member.mp = member.max_mp

    def is_party_wiped(self) -> bool:
        return all(not member.is_alive for member in self.party)

    def finish_run(self, meta: MetaState, victory: bool) -> dict[str, int]:
        meta.record_run_end(victory=victory, dungeons_cleared_in_run=self.dungeons_cleared)
        return {
            "battles_won": self.battles_won,
            "caves_cleared": self.caves_cleared,
            "dungeons_cleared": self.dungeons_cleared,
            "total_astral_shards": meta.astral_shards,
        }