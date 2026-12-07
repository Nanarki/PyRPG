from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
from pathlib import Path
from typing import Any


DEFAULT_SAVE_PATH = Path(__file__).resolve().parent.parent / "saves" / "meta_save.json"

# Cost to upgrade from current slot count -> next slot count
PARTY_SLOT_UPGRADE_COSTS: dict[int, int] = {
    2: 120,  # Unlock 3rd party slot
    3: 250,  # Unlock 4th party slot
}
MAX_ALLOWED_PARTY_SLOTS = 4


@dataclass
class MetaState:
    """Persistent roguelike progression saved to saves/meta_save.json across runs."""

    astral_shards: int = 100
    max_party_slots: int = 2
    unlocked_jobs: list[str] = field(default_factory=lambda: ["warrior", "cleric"])
    unlocked_summons: list[str] = field(default_factory=list)
    unlocked_equipment: list[str] = field(default_factory=lambda: ["iron_blade", "leather_vest"])
    runs_played: int = 0
    runs_won: int = 0
    dungeons_cleared: int = 0
    save_path: Path = field(default=DEFAULT_SAVE_PATH, repr=False, compare=False)

    # ==========================================================================
    # PERSISTENCE (LOAD / SAVE)
    # ==========================================================================

    @classmethod
    def load(cls, save_path: Path | str = DEFAULT_SAVE_PATH) -> MetaState:
        """Load meta-progression from disk, or create a fresh save file if none exists."""
        path = Path(save_path)
        if not path.exists():
            state = cls(save_path=path)
            state.save()
            return state

        with path.open("r", encoding="utf-8") as f:
            raw: dict[str, Any] = json.load(f)

        return cls(
            astral_shards=int(raw.get("astral_shards", 100)),
            max_party_slots=max(2, min(MAX_ALLOWED_PARTY_SLOTS, int(raw.get("max_party_slots", 2)))),
            unlocked_jobs=list(raw.get("unlocked_jobs", ["warrior", "cleric"])),
            unlocked_summons=list(raw.get("unlocked_summons", [])),
            unlocked_equipment=list(raw.get("unlocked_equipment", ["iron_blade", "leather_vest"])),
            runs_played=int(raw.get("runs_played", 0)),
            runs_won=int(raw.get("runs_won", 0)),
            dungeons_cleared=int(raw.get("dungeons_cleared", 0)),
            save_path=path,
        )

    def save(self) -> None:
        """Write current meta-progression to saves/meta_save.json."""
        self.save_path.parent.mkdir(parents=True, exist_ok=True)
        payload = asdict(self)
        payload.pop("save_path", None)

        with self.save_path.open("w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)

    def reset_progress(self) -> None:
        """Reset save file back to starter roguelike state."""
        fresh = MetaState(save_path=self.save_path)
        self.astral_shards = fresh.astral_shards
        self.max_party_slots = fresh.max_party_slots
        self.unlocked_jobs = fresh.unlocked_jobs
        self.unlocked_summons = fresh.unlocked_summons
        self.unlocked_equipment = fresh.unlocked_equipment
        self.runs_played = 0
        self.runs_won = 0
        self.dungeons_cleared = 0
        self.save()

    # ==========================================================================
    # CURRENCY & UNLOCK TRANSACTIONS
    # ==========================================================================

    def add_shards(self, amount: int) -> None:
        """Bank Astral Shards immediately so progress persists even if a run ends in defeat."""
        if amount <= 0:
            return
        self.astral_shards += amount
        self.save()

    def get_next_party_slot_cost(self) -> int | None:
        """Return Shard cost to unlock the next party slot, or None if already at max (4)."""
        if self.max_party_slots >= MAX_ALLOWED_PARTY_SLOTS:
            return None
        return PARTY_SLOT_UPGRADE_COSTS.get(self.max_party_slots)

    def can_upgrade_party_slots(self) -> bool:
        cost = self.get_next_party_slot_cost()
        return cost is not None and self.astral_shards >= cost

    def unlock_next_party_slot(self) -> bool:
        """Spend Astral Shards to permanently increase max party slots by 1."""
        cost = self.get_next_party_slot_cost()
        if cost is None or self.astral_shards < cost:
            return False
        self.astral_shards -= cost
        self.max_party_slots += 1
        self.save()
        return True

    def unlock_job(self, job_id: str, jobs_data: dict[str, Any]) -> bool:
        """Spend Astral Shards to permanently unlock a character class."""
        if job_id in self.unlocked_jobs or job_id not in jobs_data:
            return False
        cost = int(jobs_data[job_id].get("unlock_cost", 100))
        if self.astral_shards < cost:
            return False

        self.astral_shards -= cost
        self.unlocked_jobs.append(job_id)
        self.save()
        return True

    def unlock_summon(self, summon_id: str, summons_data: dict[str, Any]) -> bool:
        """Spend Astral Shards to permanently unlock a summon for future runs."""
        if summon_id in self.unlocked_summons or summon_id not in summons_data:
            return False
        cost = int(summons_data[summon_id].get("unlock_cost", 150))
        if self.astral_shards < cost:
            return False

        self.astral_shards -= cost
        self.unlocked_summons.append(summon_id)
        self.save()
        return True

    def unlock_equipment(self, item_id: str, equipment_data: dict[str, Any]) -> bool:
        """Spend Astral Shards to add high-tier equipment into the run loot pool."""
        if item_id in self.unlocked_equipment or item_id not in equipment_data:
            return False
        cost = int(equipment_data[item_id].get("unlock_cost", 100))
        if self.astral_shards < cost:
            return False

        self.astral_shards -= cost
        self.unlocked_equipment.append(item_id)
        self.save()
        return True

    def record_run_end(self, victory: bool, dungeons_cleared_in_run: int = 0) -> None:
        """Update lifetime run statistics and save."""
        self.runs_played += 1
        if victory:
            self.runs_won += 1
        self.dungeons_cleared += max(0, dungeons_cleared_in_run)
        self.save()