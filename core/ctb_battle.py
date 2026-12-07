from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import random
from typing import Any


DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def load_json_data(filename: str) -> dict[str, Any]:
    """Load a JSON file from the project's data/ directory."""
    filepath = DATA_DIR / filename
    with filepath.open("r", encoding="utf-8") as f:
        return json.load(f)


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

    @property
    def is_alive(self) -> bool:
        return self.hp > 0

    @property
    def base_delay(self) -> int:
        """Lower tick cost means faster turns. Speed 10 -> 100 ticks; Speed 20 -> 50 ticks."""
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
        """Create a scaled Battler instance from a job definition in jobs.json."""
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
    """Lightweight entry used by the UI to draw the FFX turn-order sidebar."""

    battler_id: str
    name: str
    team: str
    projected_tick: int
    is_active_actor: bool = False


@dataclass
class ActionResult:
    """Structured outcome of a combat action for UI animations and battle logs."""

    actor_id: str
    actor_name: str
    ability_id: str
    ability_name: str
    logs: list[str] = field(default_factory=list)
    damage_dealt: dict[str, int] = field(default_factory=dict)
    healing_done: dict[str, int] = field(default_factory=dict)
    ctb_shifts: dict[str, int] = field(default_factory=dict)
    defeated_ids: list[str] = field(default_factory=list)


class CTBBattleEngine:
    """Pure-Python Conditional Turn-Based (FFX-style) combat manager."""

    def __init__(
        self,
        party: list[Battler],
        enemies: list[Battler],
        abilities_data: dict[str, Any] | None = None,
        rng_seed: int | None = None,
    ) -> None:
        self.abilities = abilities_data or load_json_data("abilities.json")
        self.rng = random.Random(rng_seed)
        self.battlers: dict[str, Battler] = {}

        for index, unit in enumerate(party + enemies):
            # Initial action_tick equals base_delay plus a tiny index tie-breaker
            unit.action_tick = unit.base_delay + index
            self.battlers[unit.id] = unit

    def get_living_battlers(self, team: str | None = None) -> list[Battler]:
        units = [b for b in self.battlers.values() if b.is_alive]
        if team is not None:
            units = [b for b in units if b.team == team]
        return units

    def get_active_battler(self) -> Battler | None:
        """Return the living battler with the lowest action_tick."""
        living = self.get_living_battlers()
        if not living:
            return None
        return min(living, key=lambda b: (b.action_tick, -b.speed, b.id))

    def get_valid_targets(self, actor: Battler, ability_id: str) -> list[Battler]:
        """Return all valid living targets for an ability."""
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

    def resolve_targets(
        self, actor: Battler, ability_id: str, selected_target_id: str | None = None
    ) -> list[Battler]:
        """Resolve which battlers are affected given an ability and optional target ID."""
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
    ) -> list[TurnPreviewEntry]:
        """
        Simulate the next `steps` turns without mutating real battle state.
        Passing `preview_ability_id` and `preview_target_id` shows how hovering over
        an ability shifts future turns on the FFX timeline.
        """
        active = self.get_active_battler()
        if not active:
            return []

        # Create lightweight simulation copies of living units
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

        # If previewing a specific ability, apply its delay and CTB shift on step 0
        if preview_ability_id and preview_ability_id in self.abilities:
            ability = self.abilities[preview_ability_id]
            actor_sim = sim_map[active.id]
            actor_sim["tick"] += int(actor_sim["base_delay"] * ability["delay_multiplier"])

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
                    is_active_actor=(idx == 0 and preview_ability_id is None),
                )
            )
            # Advance simulated actor by standard 1.0 delay for subsequent turns
            next_unit["tick"] += next_unit["base_delay"]

        return timeline

    def execute_ability(
        self,
        actor_id: str,
        ability_id: str,
        selected_target_id: str | None = None,
    ) -> ActionResult:
        """Execute an ability, apply damage/healing/CTB shifts, and advance turn ticks."""
        actor = self.battlers[actor_id]
        ability = self.abilities[ability_id]

        mp_cost = ability.get("mp_cost", 0)
        if actor.mp < mp_cost:
            raise ValueError(f"{actor.name} does not have enough MP for {ability['name']}.")

        actor.mp -= mp_cost
        current_tick = actor.action_tick
        targets = self.resolve_targets(actor, ability_id, selected_target_id)

        result = ActionResult(
            actor_id=actor.id,
            actor_name=actor.name,
            ability_id=ability_id,
            ability_name=ability["name"],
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

                target.hp = max(0, target.hp - dmg)
                result.damage_dealt[target.id] = dmg
                result.logs.append(f"  -> {target.name} takes {dmg} damage ({target.hp}/{target.max_hp} HP).")

                if not target.is_alive:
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

            # Apply CTB timeline push/pull to living targets
            if target.is_alive and ctb_shift != 0:
                old_tick = target.action_tick
                target.action_tick = max(current_tick + 1, target.action_tick + ctb_shift)
                actual_shift = target.action_tick - old_tick
                result.ctb_shifts[target.id] = actual_shift
                direction = "delayed" if actual_shift > 0 else "accelerated"
                result.logs.append(
                    f"  -> {target.name}'s turn is {direction} by {abs(actual_shift)} ticks!"
                )

        # Advance the acting unit's own CTB recovery tick
        recovery = int(actor.base_delay * ability.get("delay_multiplier", 1.0))
        actor.action_tick = current_tick + max(1, recovery)
        return result

    def choose_enemy_action(self, enemy_id: str) -> tuple[str, str | None]:
        """Simple AI helper that picks an affordable ability and a living target."""
        enemy = self.battlers[enemy_id]
        affordable = [
            ab_id for ab_id in enemy.abilities if self.abilities[ab_id].get("mp_cost", 0) <= enemy.mp
        ]
        chosen_ability = self.rng.choice(affordable) if affordable else "slash"
        valid_targets = self.get_valid_targets(enemy, chosen_ability)
        target_id = self.rng.choice(valid_targets).id if valid_targets else None
        return chosen_ability, target_id

    def is_battle_over(self) -> str | None:
        """Returns 'victory', 'defeat', or None if combat is ongoing."""
        if not self.get_living_battlers(team="enemy"):
            return "victory"
        if not self.get_living_battlers(team="party"):
            return "defeat"
        return None

    def calculate_rewards(self) -> dict[str, int]:
        """Sum XP (for current run) and Astral Shards (for meta progression)."""
        enemies = [b for b in self.battlers.values() if b.team == "enemy"]
        return {
            "xp": sum(e.xp_reward for e in enemies),
            "astral_shards": sum(e.shard_reward for e in enemies),
        }


# ==============================================================================
# STANDALONE TERMINAL TEST (Run: python -m core.ctb_battle)
# ==============================================================================

if __name__ == "__main__":
    jobs = load_json_data("jobs.json")
    abilities = load_json_data("abilities.json")

    party = [
        Battler.from_job("p1", "Alden (Vanguard)", "warrior", jobs, level=2, team="party"),
        Battler.from_job("p2", "Lyra (Chrono)", "chronomancer", jobs, level=2, team="party"),
    ]
    enemies = [
        Battler(
            id="e1",
            name="Clockwork Hound",
            team="enemy",
            job_id="beast",
            level=2,
            max_hp=115,
            hp=115,
            max_mp=20,
            mp=20,
            atk=15,
            defense=9,
            mag=6,
            speed=13,
            abilities=["quick_jab", "slash"],
            xp_reward=45,
            shard_reward=12,
        ),
        Battler(
            id="e2",
            name="Stone Golem",
            team="enemy",
            job_id="construct",
            level=2,
            max_hp=160,
            hp=160,
            max_mp=10,
            mp=10,
            atk=19,
            defense=14,
            mag=4,
            speed=8,
            abilities=["slash"],
            xp_reward=60,
            shard_reward=18,
        ),
    ]

    battle = CTBBattleEngine(party, enemies, abilities, rng_seed=42)

    print("=== INITIAL CTB TURN ORDER ===")
    for idx, entry in enumerate(battle.preview_turn_order(6), start=1):
        print(f"  {idx}. {entry.name} (tick {entry.projected_tick})")

    print("\n=== PREVIEW IF LYRA USES 'HASTE PULSE' ON ALDEN ===")
    for idx, entry in enumerate(
        battle.preview_turn_order(6, preview_ability_id="haste_pulse", preview_target_id="p1"),
        start=1,
    ):
        print(f"  {idx}. {entry.name} (tick {entry.projected_tick})")

    print("\n=== SIMULATING FULL BATTLE ===")
    turn_count = 0
    while battle.is_battle_over() is None and turn_count < 30:
        turn_count += 1
        active = battle.get_active_battler()
        assert active is not None

        if active.team == "party":
            # Pick a tactical move if MP allows
            if active.job_id == "chronomancer" and active.mp >= 12 and turn_count == 1:
                ab_id, tgt_id = "haste_pulse", "p1"
            elif active.job_id == "warrior" and active.mp >= 8:
                ab_id, tgt_id = "delay_strike", None
            else:
                ab_id, tgt_id = "slash", None
        else:
            ab_id, tgt_id = battle.choose_enemy_action(active.id)

        outcome = battle.execute_ability(active.id, ab_id, tgt_id)
        for line in outcome.logs:
            print(line)

    print(f"\nBattle Result: {battle.is_battle_over()} | Rewards: {battle.calculate_rewards()}")