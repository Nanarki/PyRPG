from __future__ import annotations

from dataclasses import dataclass, field
import random
from typing import Any

from core.ctb_battle import Battler, load_json_data
from core.meta_state import MetaState


DEFAULT_HERO_NAMES = ["Alden", "Sera", "Lyra", "Kael"]


@dataclass
class RunState:
    """Ephemeral state for a single roguelike expedition."""

    party: list[Battler]
    equipped_summons: list[str] = field(default_factory=list)
    gold: int = 50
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
        """
        Build a starting party constrained by MetaState's unlocked jobs and max_party_slots.
        Any unlocked summons from MetaState are attached to the party's battle abilities.
        """
        jobs = jobs_data or load_json_data("jobs.json")

        chosen = [j for j in (selected_jobs or []) if j in meta.unlocked_jobs and j in jobs]
        if not chosen:
            chosen = [j for j in meta.unlocked_jobs if j in jobs]
        if not chosen:
            chosen = ["warrior"]

        capped_jobs = chosen[: meta.max_party_slots]

        party: list[Battler] = []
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

        return cls(
            party=party,
            equipped_summons=list(meta.unlocked_summons),
            gold=50,
            run_xp=0,
            world_seed=world_seed if world_seed is not None else random.randint(1000, 999999),
        )

    def build_battle_abilities(
        self,
        base_abilities: dict[str, Any] | None = None,
        summons_data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Merge abilities.json with unlocked summons from summons.json so CTBBattleEngine
        can execute summons seamlessly alongside normal job skills.
        """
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
        meta: MetaState | None = None,
        poi_type: str | None = None,
        jobs_data: dict[str, Any] | None = None,
    ) -> list[str]:
        """
        Apply post-battle rewards:
        - XP levels up the active party for the current run
        - Gold adds to in-run spending money
        - Astral Shards bank directly into MetaState (persistent across runs)
        """
        jobs = jobs_data or load_json_data("jobs.json")
        events: list[str] = []

        self.battles_won += 1
        self.gold += max(0, gold)
        self.run_xp += max(0, xp)

        if poi_type == "cave":
            self.caves_cleared += 1
        elif poi_type == "dungeon":
            self.dungeons_cleared += 1

        if shards > 0 and meta is not None:
            meta.add_shards(shards)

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
        """Restore full HP and MP to all party members (used at Towns)."""
        for member in self.party:
            member.hp = member.max_hp
            member.mp = member.max_mp

    def is_party_wiped(self) -> bool:
        return all(not member.is_alive for member in self.party)

    def finish_run(self, meta: MetaState, victory: bool) -> dict[str, int]:
        """Finalize the run, update MetaState records, and return a run summary."""
        meta.record_run_end(victory=victory, dungeons_cleared_in_run=self.dungeons_cleared)
        return {
            "battles_won": self.battles_won,
            "caves_cleared": self.caves_cleared,
            "dungeons_cleared": self.dungeons_cleared,
            "total_astral_shards": meta.astral_shards,
        }


if __name__ == "__main__":
    jobs = load_json_data("jobs.json")
    summons = load_json_data("summons.json")

    meta = MetaState.load()
    print(
        f"Loaded MetaSave -> Shards: {meta.astral_shards} | "
        f"Slots: {meta.max_party_slots} | Jobs: {meta.unlocked_jobs} | Summons: {meta.unlocked_summons}"
    )

    run = RunState.start_new_run(meta, selected_jobs=["warrior", "cleric", "shadowblade"], jobs_data=jobs)
    print(f"Active Run Party ({len(run.party)}/{meta.max_party_slots} slots): {[m.name for m in run.party]}")

    notes = run.award_battle_victory(xp=120, shards=65, gold=40, meta=meta, poi_type="dungeon", jobs_data=jobs)
    print("Post-Battle Notes:", notes)
    print(f"Banked Astral Shards in saves/meta_save.json: {meta.astral_shards}")

    if meta.unlock_next_party_slot():
        print(f"Unlocked 3rd party slot! Remaining Shards: {meta.astral_shards}")
    if meta.unlock_summon("ignis_warden", summons):
        print(f"Unlocked Summon: Ignis! Remaining Shards: {meta.astral_shards}")