from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import random
from typing import Any


DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DEFEND_DELAY_MULTIPLIER = 0.70
BREAK_DELAY_PENALTY = 65
BREAK_DAMAGE_MULTIPLIER = 1.75
MAX_BOOST_PER_TURN = 3

ARCHETYPE_DEFAULT_WEAKNESSES: dict[str, list[str]] = {
    "beast": ["sword", "fire"],
    "spirit": ["light", "time"],
    "construct": ["dagger", "lightning"],
    "boss": ["sword", "dagger", "time", "light"],
}

SUMMON_ELEMENTS: dict[str, str] = {
    "summon_ignis": "fire",
    "summon_aeon": "time",
    "summon_sylph": "lightning",
}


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
    sprite_name: str | None = None

    # Octopath-style Weakness Break & Boost Point state
    weaknesses: list[str] = field(default_factory=list)
    revealed_weaknesses: set[str] = field(default_factory=set)
    max_shields: int = 0
    shields: int = 0
    is_broken: bool = False
    bp: int = 1
    max_bp: int = 5
    bp_locked: bool = False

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
    boost_used: int = 0
    jp_gained: int = 0
    logs: list[str] = field(default_factory=list)
    damage_dealt: dict[str, int] = field(default_factory=dict)
    healing_done: dict[str, int] = field(default_factory=dict)
    mp_restored: dict[str, int] = field(default_factory=dict)
    ctb_shifts: dict[str, int] = field(default_factory=dict)
    shield_damage: dict[str, int] = field(default_factory=dict)
    weakness_hit_ids: list[str] = field(default_factory=list)
    broken_ids: list[str] = field(default_factory=list)
    defeated_ids: list[str] = field(default_factory=list)


class CTBBattleEngine:
    """Conditional Turn-Based (FFX-style) combat manager with Weakness Break and Boost Points."""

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
            unit.is_broken = False
            unit.action_tick = unit.base_delay + index

            if unit.team == "party":
                unit.bp = 1
                unit.bp_locked = False
            else:
                if not unit.weaknesses:
                    unit.weaknesses = list(
                        ARCHETYPE_DEFAULT_WEAKNESSES.get(unit.job_id, ["sword", "time"])
                    )
                if unit.max_shields <= 0:
                    unit.max_shields = 5 if unit.id == "e_boss" else 3
                unit.shields = unit.max_shields
                unit.revealed_weaknesses = set()

            self.battlers[unit.id] = unit

    def _record_party_jp(self, actor: Battler, amount: int) -> int:
        if actor.team != "party" or amount <= 0:
            return 0
        self.action_jp_earned[actor.job_id] = self.action_jp_earned.get(actor.job_id, 0) + amount
        return amount

    def get_ability_element(self, ability_id: str) -> str | None:
        if ability_id in SUMMON_ELEMENTS:
            return SUMMON_ELEMENTS[ability_id]
        ability = self.abilities.get(ability_id, {})
        if "element" in ability:
            return ability["element"]
        ab_type = ability.get("type")
        if ab_type == "physical":
            return "sword"
        if ab_type == "magical":
            return "time"
        return None

    def start_unit_turn(self, unit_id: str) -> str | None:
        """
        Prepare a unit at the start of their CTB turn:
        - Enemies in BREAK recover their shields and skip their action.
        - Party members gain +1 BP unless they spent BP on their previous turn.
        Returns a status message if the unit skipped their turn to recover from BREAK.
        """
        unit = self.battlers[unit_id]
        unit.is_defending = False

        if unit.is_broken:
            unit.is_broken = False
            unit.shields = unit.max_shields
            unit.action_tick += max(1, unit.base_delay)
            return f"{unit.name} recovers from BREAK! ({unit.shields} Shields restored)"

        if unit.team == "party":
            if unit.bp_locked:
                unit.bp_locked = False
            else:
                unit.bp = min(unit.max_bp, unit.bp + 1)

        return None

    def _spend_boost_points(self, actor: Battler, boost_level: int) -> int:
        if actor.team != "party":
            return 0
        clamped = max(0, min(MAX_BOOST_PER_TURN, boost_level, actor.bp))
        if clamped > 0:
            actor.bp -= clamped
            actor.bp_locked = True
        return clamped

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
        preview_boost_level: int = 0,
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
                "shields": b.shields,
                "is_broken": b.is_broken,
                "weaknesses": b.weaknesses,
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
            element = self.get_ability_element(preview_ability_id)
            ab_type = ability.get("type")
            shield_hits = (1 + preview_boost_level) if ab_type == "physical" else (2 if preview_boost_level > 0 else 1)

            targets = self.resolve_targets(active, preview_ability_id, preview_target_id)
            for target in targets:
                if target.id not in sim_map:
                    continue
                t_sim = sim_map[target.id]
                if ctb_shift != 0:
                    shifted = t_sim["tick"] + ctb_shift
                    t_sim["tick"] = max(current_tick + 1, shifted)

                # Simulate shield break delay on the timeline
                if (
                    element
                    and not t_sim["is_broken"]
                    and element in t_sim["weaknesses"]
                    and t_sim["shields"] > 0
                ):
                    if t_sim["shields"] - shield_hits <= 0:
                        t_sim["tick"] = max(current_tick + 1, t_sim["tick"] + BREAK_DELAY_PENALTY)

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
        boost_level: int = 0,
    ) -> ActionResult:
        """Execute an ability with Boost Points, smooth mitigation, and Weakness Break checks."""
        actor = self.battlers[actor_id]
        ability = self.abilities[ability_id]

        mp_cost = ability.get("mp_cost", 0)
        if actor.mp < mp_cost:
            raise ValueError(f"{actor.name} does not have enough MP for {ability['name']}.")

        actor.is_defending = False
        actor.mp -= mp_cost
        used_bp = self._spend_boost_points(actor, boost_level)
        current_tick = actor.action_tick
        targets = self.resolve_targets(actor, ability_id, selected_target_id)
        jp = self._record_party_jp(actor, (8 if mp_cost > 0 else 6) + used_bp * 2)

        boost_tag = f" [Boost x{used_bp}]" if used_bp > 0 else ""
        result = ActionResult(
            actor_id=actor.id,
            actor_name=actor.name,
            actor_job_id=actor.job_id,
            ability_id=ability_id,
            ability_name=ability["name"],
            boost_used=used_bp,
            jp_gained=jp,
        )
        result.logs.append(f"{actor.name} uses {ability['name']}{boost_tag}!")

        ability_type = ability["type"]
        base_power = ability.get("power", 1.0)
        ctb_shift = ability.get("ctb_shift_target", 0)
        element = self.get_ability_element(ability_id)

        # Physical boosts multiply hit count (1..4 hits); Magical/Heal boosts amplify power
        hit_count = (1 + used_bp) if ability_type == "physical" else 1
        potency_mult = 1.0 if ability_type == "physical" else (1.0 + 0.65 * used_bp)

        for target in targets:
            if not target.is_alive:
                continue

            if ability_type in ("physical", "magical"):
                raw_offense = actor.atk if ability_type == "physical" else actor.mag
                def_weight = 2.0 if ability_type == "physical" else 1.5
                mitigation = 100.0 / (100.0 + max(0, target.defense) * def_weight)

                is_weak = bool(element and element in target.weaknesses)
                if is_weak and element:
                    target.revealed_weaknesses.add(element)
                    if target.id not in result.weakness_hit_ids:
                        result.weakness_hit_ids.append(target.id)

                total_dmg = 0
                total_shield_loss = 0
                just_broke = False

                for _ in range(hit_count):
                    if not target.is_alive:
                        break

                    # Check shield damage BEFORE applying hit damage so the breaking hit gets 1.75x
                    if is_weak and not target.is_broken and target.shields > 0:
                        bonus_chips = int(ability.get("shield_break_bonus", 0))
                        chips = (1 if ability_type == "physical" else (2 if used_bp > 0 else 1)) + bonus_chips
                        actual_chips = min(target.shields, chips)
                        target.shields -= actual_chips
                        total_shield_loss += actual_chips

                        if target.shields == 0:
                            target.is_broken = True
                            target.is_defending = False
                            just_broke = True

                    variance = self.rng.uniform(0.93, 1.07)
                    dmg = max(1, int(raw_offense * base_power * potency_mult * mitigation * variance))

                    if target.is_broken:
                        dmg = max(1, int(dmg * BREAK_DAMAGE_MULTIPLIER))
                    elif is_weak:
                        dmg = max(1, int(dmg * 1.25))

                    if target.is_defending:
                        dmg = max(1, dmg // 2)

                    target.hp = max(0, target.hp - dmg)
                    total_dmg += dmg

                result.damage_dealt[target.id] = total_dmg
                if total_shield_loss > 0:
                    result.shield_damage[target.id] = total_shield_loss

                tags: list[str] = []
                if hit_count > 1:
                    tags.append(f"{hit_count} hits")
                if is_weak:
                    tags.append("WEAK!")
                if target.is_broken and not just_broke:
                    tags.append("BROKEN 1.75x")
                tag_str = f" ({', '.join(tags)})" if tags else ""

                result.logs.append(
                    f"  -> {target.name} takes {total_dmg} damage{tag_str} ({target.hp}/{target.max_hp} HP)."
                )

                if just_broke and target.is_alive:
                    result.broken_ids.append(target.id)
                    old_tick = target.action_tick
                    target.action_tick = max(current_tick + 1, target.action_tick + BREAK_DELAY_PENALTY)
                    result.ctb_shifts[target.id] = target.action_tick - old_tick
                    result.logs.append(f"  -> BREAK! {target.name}'s guard shattered (+{BREAK_DELAY_PENALTY} CTB delay)!")

                if not target.is_alive:
                    target.is_defending = False
                    target.is_broken = False
                    result.defeated_ids.append(target.id)
                    result.logs.append(f"  -> {target.name} is defeated!")

            elif ability_type == "heal":
                variance = self.rng.uniform(0.95, 1.05)
                heal_amt = max(1, int(actor.mag * base_power * potency_mult * 1.6 * variance))
                actual_heal = min(target.max_hp - target.hp, heal_amt)
                target.hp += actual_heal
                result.healing_done[target.id] = actual_heal
                result.logs.append(
                    f"  -> {target.name} recovers {actual_heal} HP ({target.hp}/{target.max_hp} HP)."
                )

            if target.is_alive and ctb_shift != 0:
                scaled_shift = int(ctb_shift * (1.0 + 0.25 * used_bp))
                old_tick = target.action_tick
                target.action_tick = max(current_tick + 1, target.action_tick + scaled_shift)
                actual_shift = target.action_tick - old_tick
                result.ctb_shifts[target.id] = result.ctb_shifts.get(target.id, 0) + actual_shift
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