from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import random
from typing import Any


DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DEFEND_DELAY_MULTIPLIER = 0.70


def load_json_data(filename: str) -> dict[str, Any]:
    """Load a JSON file from the project's data/ directory."""
    filepath = DATA_DIR / filename
    content = filepath.read_text(encoding="utf-8").strip()
    if not content:
        raise ValueError(f"Data file is empty or unsaved: {filepath}")
    return json.loads(content)


@dataclass
class Battler:
    """Represents a party member or enemy participating in a CTB battle."""

    id: str
    name: str
    team: str  # "party" or "enemy"
    job_id: str
    level: int
    max_hp: int
    hp: int
    max_mp: int
    mp: int
    atk: int
    defense: int
    mag: int
    speed: int
    abilities: list[str] = field(default_factory=list)
    action_tick: int = 0
    xp_reward: int = 0
    shard_reward: int = 0
    jp_reward: int = 0
    drop_table: list[dict[str, Any]] = field(default_factory=list)
    is_defending: bool = False

    @property
    def is_alive(self) -> bool:
        return self.hp > 0

    @property
    def base_delay(self) -> int:
        return max(10, 1000 // max(1, self.speed))

    @classmethod
    def from_job(
        cls,
        battler_id: str,
        name: str,
        job_id: str,
        jobs_data: dict[str, Any],
        level: int = 1,
        team: str = "party",
    ) -> Battler:
        job = jobs_data[job_id]
        base = job["base_stats"]
        growth = job["growth_per_level"]
        lvl_bonus = max(0, level - 1)

        max_hp = base["max_hp"] + growth["max_hp"] * lvl_bonus
        max_mp = base["max_mp"] + growth["max_mp"] * lvl_bonus
        atk = base["atk"] + growth["atk"] * lvl_bonus
        defense = base["def"] + growth["def"] * lvl_bonus
        mag = base["mag"] + growth["mag"] * lvl_bonus
        speed = base["speed"] + growth["speed"] * lvl_bonus

        abilities = list(job["starting_abilities"])
        for unlock in job.get("unlockable_abilities", []):
            if level >= unlock["level"] and unlock["ability_id"] not in abilities:
                abilities.append(unlock["ability_id"])

        return cls(
            id=battler_id,
            name=name,
            team=team,
            job_id=job_id,
            level=level,
            max_hp=max_hp,
            hp=max_hp,
            max_mp=max_mp,
            mp=max_mp,
            atk=atk,
            defense=defense,
            mag=mag,
            speed=speed,
            abilities=abilities,
        )


@dataclass
class TurnPreviewEntry:
    battler_id: str
    name: str
    team: str
    projected_tick: int
    is_active_actor: bool = False


@dataclass
class ActionResult:
    actor_id: str
    actor_name: str
    actor_job_id: str
    ability_id: str
    ability_name: str
    jp_gained: int = 0
    logs: list[str] = field(default_factory=list)
    damage_dealt: dict[str, int] = field(default_factory=dict)
    healing_done: dict[str, int] = field(default_factory=dict)
    mp_restored: dict[str, int] = field(default_factory=dict)
    ctb_shifts: dict[str, int] = field(default_factory=dict)
    defeated_ids: list[str] = field(default_factory=list)


class CTBBattleEngine:
    """Pure-Python Conditional Turn-Based (FFX-style) combat manager with JP & loot drops."""

    def __init__(
        self,
        party: list[Battler],
        enemies: list[Battler],
        abilities_data: dict[str, Any] | None = None,
        items_data: dict[str, Any] | None = None,
        equipment_data: dict[str, Any] | None = None,
        inventory: dict[str, int] | None = None,
        rng_seed: int | None = None,
    ) -> None:
        self.abilities = abilities_data or load_json_data("abilities.json")
        self.items = items_data or load_json_data("items.json")
        self.equipment = equipment_data or load_json_data("equipment.json")
        self.inventory: dict[str, int] = inventory if inventory is not None else {}
        self.rng = random.Random(rng_seed)
        self.battlers: dict[str, Battler] = {}
        self.action_jp_earned: dict[str, int] = {}

        for index, unit in enumerate(party + enemies):
            unit.is_defending = False
            unit.action_tick = unit.base_delay + index
            self.battlers[unit.id] = unit

    def _record_party_jp(self, actor: Battler, amount: int) -> int:
        if actor.team != "party" or amount <= 0:
            return 0
        self.action_jp_earned[actor.job_id] = self.action_jp_earned.get(actor.job_id, 0) + amount
        return amount

    def get_living_battlers(self, team: str | None = None) -> list[Battler]:
        units = [b for b in self.battlers.values() if b.is_alive]
        if team is not None:
            units = [b for b in units if b.team == team]
        return units

    def get_fallen_battlers(self, team: str) -> list[Battler]:
        return [b for b in self.battlers.values() if b.team == team and not b.is_alive]

    def get_active_battler(self) -> Battler | None:
        living = self.get_living_battlers()
        if not living:
            return None
        return min(living, key=lambda b: (b.action_tick, -b.speed, b.id))

    def get_usable_consumables(self) -> list[str]:
        usable: list[str] = []
        for item_id, count in self.inventory.items():
            if count > 0 and item_id in self.items:
                if self.items[item_id].get("category") == "consumable":
                    usable.append(item_id)
        return usable

    def get_valid_targets(self, actor: Battler, ability_id: str) -> list[Battler]:
        ability = self.abilities[ability_id]
        target_mode = ability["target"]
        enemy_team = "enemy" if actor.team == "party" else "party"

        if target_mode in ("single_enemy", "all_enemies"):
            return self.get_living_battlers(team=enemy_team)
        if target_mode in ("single_ally", "all_allies"):
            return self.get_living_battlers(team=actor.team)
        if target_mode == "self":
            return [actor] if actor.is_alive else []
        return []

    def get_valid_item_targets(self, actor: Battler, item_id: str) -> list[Battler]:
        item = self.items[item_id]
        target_mode = item.get("target", "single_ally")
        if target_mode == "dead_ally":
            return self.get_fallen_battlers(team=actor.team)
        return self.get_living_battlers(team=actor.team)

    def resolve_targets(
        self, actor: Battler, ability_id: str, selected_target_id: str | None = None
    ) -> list[Battler]:
        ability = self.abilities[ability_id]
        target_mode = ability["target"]
        valid = self.get_valid_targets(actor, ability_id)
        if not valid:
            return []

        if target_mode in ("all_enemies", "all_allies", "self"):
            return valid

        if selected_target_id:
            for candidate in valid:
                if candidate.id == selected_target_id:
                    return [candidate]
        return [valid[0]]

    def preview_turn_order(
        self,
        steps: int = 8,
        preview_ability_id: str | None = None,
        preview_target_id: str | None = None,
        preview_item_id: str | None = None,
        preview_defend: bool = False,
    ) -> list[TurnPreviewEntry]:
        active = self.get_active_battler()
        if not active:
            return []

        sim_units = [
            {
                "id": b.id,
                "name": b.name,
                "team": b.team,
                "speed": b.speed,
                "base_delay": b.base_delay,
                "tick": b.action_tick,
            }
            for b in self.get_living_battlers()
        ]
        sim_map = {u["id"]: u for u in sim_units}
        current_tick = active.action_tick

        if preview_defend:
            actor_sim = sim_map[active.id]
            actor_sim["tick"] += max(1, int(actor_sim["base_delay"] * DEFEND_DELAY_MULTIPLIER))
        elif preview_item_id and preview_item_id in self.items:
            item = self.items[preview_item_id]
            actor_sim = sim_map[active.id]
            actor_sim["tick"] += max(1, int(actor_sim["base_delay"] * item.get("delay_multiplier", 0.75)))
        elif preview_ability_id and preview_ability_id in self.abilities:
            ability = self.abilities[preview_ability_id]
            actor_sim = sim_map[active.id]
            actor_sim["tick"] += max(1, int(actor_sim["base_delay"] * ability["delay_multiplier"]))

            ctb_shift = ability.get("ctb_shift_target", 0)
            if ctb_shift != 0:
                targets = self.resolve_targets(active, preview_ability_id, preview_target_id)
                for target in targets:
                    if target.id in sim_map:
                        shifted = sim_map[target.id]["tick"] + ctb_shift
                        sim_map[target.id]["tick"] = max(current_tick + 1, shifted)

        timeline: list[TurnPreviewEntry] = []
        for idx in range(steps):
            next_unit = min(sim_units, key=lambda u: (u["tick"], -u["speed"], u["id"]))
            timeline.append(
                TurnPreviewEntry(
                    battler_id=next_unit["id"],
                    name=next_unit["name"],
                    team=next_unit["team"],
                    projected_tick=next_unit["tick"],
                    is_active_actor=(
                        idx == 0
                        and preview_ability_id is None
                        and preview_item_id is None
                        and not preview_defend
                    ),
                )
            )
            next_unit["tick"] += next_unit["base_delay"]

        return timeline

    def execute_defend(self, actor_id: str) -> ActionResult:
        actor = self.battlers[actor_id]
        actor.is_defending = True

        current_tick = actor.action_tick
        mp_gain = min(actor.max_mp - actor.mp, max(3, actor.max_mp // 10))
        actor.mp += mp_gain
        jp = self._record_party_jp(actor, 4)

        result = ActionResult(
            actor_id=actor.id,
            actor_name=actor.name,
            actor_job_id=actor.job_id,
            ability_id="defend",
            ability_name="Defend",
            jp_gained=jp,
        )
        if mp_gain > 0:
            result.mp_restored[actor.id] = mp_gain
            result.logs.append(f"{actor.name} defends (halves damage) and recovers {mp_gain} MP!")
        else:
            result.logs.append(f"{actor.name} takes a defensive stance (halves incoming damage)!")

        recovery = int(actor.base_delay * DEFEND_DELAY_MULTIPLIER)
        actor.action_tick = current_tick + max(1, recovery)
        return result

    def execute_ability(
        self,
        actor_id: str,
        ability_id: str,
        selected_target_id: str | None = None,
    ) -> ActionResult:
        actor = self.battlers[actor_id]
        ability = self.abilities[ability_id]

        mp_cost = ability.get("mp_cost", 0)
        if actor.mp < mp_cost:
            raise ValueError(f"{actor.name} does not have enough MP for {ability['name']}.")

        actor.is_defending = False
        actor.mp -= mp_cost
        current_tick = actor.action_tick
        targets = self.resolve_targets(actor, ability_id, selected_target_id)
        jp = self._record_party_jp(actor, 8 if mp_cost > 0 else 6)

        result = ActionResult(
            actor_id=actor.id,
            actor_name=actor.name,
            actor_job_id=actor.job_id,
            ability_id=ability_id,
            ability_name=ability["name"],
            jp_gained=jp,
        )
        result.logs.append(f"{actor.name} uses {ability['name']}!")

        ability_type = ability["type"]
        power = ability.get("power", 1.0)
        ctb_shift = ability.get("ctb_shift_target", 0)

        for target in targets:
            if not target.is_alive:
                continue

            if ability_type in ("physical", "magical"):
                raw_offense = actor.atk if ability_type == "physical" else actor.mag
                mitigation = target.defense * (0.5 if ability_type == "physical" else 0.35)
                variance = self.rng.uniform(0.92, 1.08)
                dmg = max(1, int((raw_offense * power - mitigation) * variance))

                guard_note = ""
                if target.is_defending:
                    dmg = max(1, dmg // 2)
                    guard_note = " [Guarded]"

                target.hp = max(0, target.hp - dmg)
                result.damage_dealt[target.id] = dmg
                result.logs.append(
                    f"  -> {target.name} takes {dmg} damage{guard_note} ({target.hp}/{target.max_hp} HP)."
                )

                if not target.is_alive:
                    target.is_defending = False
                    result.defeated_ids.append(target.id)
                    result.logs.append(f"  -> {target.name} is defeated!")

            elif ability_type == "heal":
                variance = self.rng.uniform(0.95, 1.05)
                heal_amt = max(1, int(actor.mag * power * 1.6 * variance))
                actual_heal = min(target.max_hp - target.hp, heal_amt)
                target.hp += actual_heal
                result.healing_done[target.id] = actual_heal
                result.logs.append(
                    f"  -> {target.name} recovers {actual_heal} HP ({target.hp}/{target.max_hp} HP)."
                )

            if target.is_alive and ctb_shift != 0:
                old_tick = target.action_tick
                target.action_tick = max(current_tick + 1, target.action_tick + ctb_shift)
                actual_shift = target.action_tick - old_tick
                result.ctb_shifts[target.id] = actual_shift
                direction = "delayed" if actual_shift > 0 else "accelerated"
                result.logs.append(
                    f"  -> {target.name}'s turn is {direction} by {abs(actual_shift)} ticks!"
                )

        recovery = int(actor.base_delay * ability.get("delay_multiplier", 1.0))
        actor.action_tick = current_tick + max(1, recovery)
        return result

    def execute_item(
        self,
        actor_id: str,
        item_id: str,
        selected_target_id: str | None = None,
    ) -> ActionResult:
        actor = self.battlers[actor_id]
        item = self.items[item_id]

        if self.inventory.get(item_id, 0) <= 0:
            raise ValueError(f"No {item['name']} remaining in inventory.")

        valid_targets = self.get_valid_item_targets(actor, item_id)
        if not valid_targets:
            raise ValueError(f"No valid targets for {item['name']}.")

        target = valid_targets[0]
        if selected_target_id:
            for candidate in valid_targets:
                if candidate.id == selected_target_id:
                    target = candidate
                    break

        actor.is_defending = False
        self.inventory[item_id] -= 1
        if self.inventory[item_id] <= 0:
            del self.inventory[item_id]

        jp = self._record_party_jp(actor, 4)
        current_tick = actor.action_tick
        result = ActionResult(
            actor_id=actor.id,
            actor_name=actor.name,
            actor_job_id=actor.job_id,
            ability_id=item_id,
            ability_name=item["name"],
            jp_gained=jp,
        )
        result.logs.append(f"{actor.name} uses {item['name']} on {target.name}!")

        effect = item.get("effect_type")
        if effect == "heal_hp":
            healed = min(target.max_hp - target.hp, int(item.get("power", 50)))
            target.hp += healed
            result.healing_done[target.id] = healed
            result.logs.append(f"  -> {target.name} recovers {healed} HP ({target.hp}/{target.max_hp} HP).")
        elif effect == "heal_mp":
            restored = min(target.max_mp - target.mp, int(item.get("power", 25)))
            target.mp += restored
            result.mp_restored[target.id] = restored
            result.logs.append(f"  -> {target.name} recovers {restored} MP ({target.mp}/{target.max_mp} MP).")
        elif effect == "heal_both":
            healed = min(target.max_hp - target.hp, int(item.get("hp_power", 60)))
            restored = min(target.max_mp - target.mp, int(item.get("mp_power", 20)))
            target.hp += healed
            target.mp += restored
            if healed > 0:
                result.healing_done[target.id] = healed
            if restored > 0:
                result.mp_restored[target.id] = restored
            result.logs.append(f"  -> {target.name} recovers {healed} HP and {restored} MP!")
        elif effect == "revive":
            revived_hp = max(1, int(target.max_hp * float(item.get("power", 0.45))))
            target.hp = revived_hp
            target.action_tick = current_tick + target.base_delay
            result.healing_done[target.id] = revived_hp
            result.logs.append(f"  -> {target.name} is revived with {revived_hp} HP!")

        recovery = int(actor.base_delay * item.get("delay_multiplier", 0.75))
        actor.action_tick = current_tick + max(1, recovery)
        return result

    def choose_enemy_action(self, enemy_id: str) -> tuple[str, str | None]:
        enemy = self.battlers[enemy_id]
        affordable = [
            ab_id for ab_id in enemy.abilities if self.abilities[ab_id].get("mp_cost", 0) <= enemy.mp
        ]
        chosen_ability = self.rng.choice(affordable) if affordable else "slash"
        valid_targets = self.get_valid_targets(enemy, chosen_ability)
        target_id = self.rng.choice(valid_targets).id if valid_targets else None
        return chosen_ability, target_id

    def is_battle_over(self) -> str | None:
        if not self.get_living_battlers(team="enemy"):
            return "victory"
        if not self.get_living_battlers(team="party"):
            return "defeat"
        return None

    def calculate_rewards(self) -> dict[str, Any]:
        """Sum XP, JP, Astral Shards, consumable/material drops, and equipment drops."""
        enemies = [b for b in self.battlers.values() if b.team == "enemy"]
        dropped_items: dict[str, int] = {}
        dropped_equipment: list[str] = []

        for enemy in enemies:
            for drop in enemy.drop_table:
                drop_id = drop.get("item_id")
                chance = float(drop.get("chance", 0.0))
                if not drop_id or self.rng.random() >= chance:
                    continue

                if drop_id in self.items:
                    qty = int(drop.get("quantity", 1))
                    dropped_items[drop_id] = dropped_items.get(drop_id, 0) + qty
                elif drop_id in self.equipment:
                    dropped_equipment.append(drop_id)

        return {
            "xp": sum(e.xp_reward for e in enemies),
            "jp": sum(e.jp_reward for e in enemies),
            "astral_shards": sum(e.shard_reward for e in enemies),
            "items": dropped_items,
            "equipment": dropped_equipment,
        }