from __future__ import annotations

import os
import traceback
import pygame

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

from core.ctb_battle import Battler, load_json_data
from core.dungeon_gen import generate_dungeon
from core.meta_state import MetaState
from core.run_state import RunState
from core.world_gen import PointOfInterest, generate_world
from engine.scene_manager import SceneManager
from scenes.battle_scene import BattleScene
from scenes.dungeon_scene import DungeonScene
from scenes.inventory_scene import InventoryScene
from scenes.overworld_scene import OverworldScene
from scenes.prep_scene import PrepScene
from scenes.run_end_scene import RunEndScene
from scenes.town_scene import TownScene
from settings import SCREEN_HEIGHT, SCREEN_WIDTH


def audit_json_schemas() -> list[str]:
    errors: list[str] = []
    jobs = load_json_data("jobs.json")
    abilities = load_json_data("abilities.json")
    items = load_json_data("items.json")
    equipment = load_json_data("equipment.json")
    enemies = load_json_data("enemies.json")
    summons = load_json_data("summons.json")

    for jid, job in jobs.items():
        for ab_id in job.get("starting_abilities", []):
            if ab_id not in abilities:
                errors.append(f"[jobs.json] '{jid}' references missing starting_ability '{ab_id}'")
        for unl in job.get("unlockable_abilities", []):
            ab_id = unl.get("ability_id")
            if ab_id not in abilities:
                errors.append(f"[jobs.json] '{jid}' references missing unlockable_ability '{ab_id}'")

    for eid, enemy in enemies.items():
        for ab_id in enemy.get("abilities", []):
            if ab_id not in abilities:
                errors.append(f"[enemies.json] '{eid}' references missing ability '{ab_id}'")
        for drop in enemy.get("drop_table", []):
            did = drop.get("item_id")
            if did not in items and did not in equipment:
                errors.append(f"[enemies.json] '{eid}' drops unknown item/gear '{did}'")

    for eq_id, eq in equipment.items():
        for allowed in eq.get("allowed_jobs", []):
            if allowed not in jobs:
                errors.append(f"[equipment.json] '{eq_id}' lists unknown job '{allowed}'")

    for sid, summon in summons.items():
        if "unlock_cost" not in summon:
            errors.append(f"[summons.json] '{sid}' missing 'unlock_cost'")

    return errors


def audit_scenes(screen: pygame.Surface) -> list[str]:
    errors: list[str] = []
    mgr = SceneManager()
    jobs = load_json_data("jobs.json")
    meta = MetaState()
    meta.unlocked_jobs = list(jobs.keys())
    meta.max_party_slots = 4
    run = RunState.start_new_run(
        meta,
        selected_jobs=["warrior", "cleric", "elementalist", "runesmith"],
        jobs_data=jobs,
        world_seed=12345,
    )
    world = generate_world(width=84, height=64, seed=12345)
    town_poi = next((p for p in world.pois if p.poi_type == "town"), PointOfInterest("t1", "Oakhaven", "town", 10, 10, 1))
    dung_poi = next((p for p in world.pois if p.poi_type == "dungeon"), PointOfInterest("d1", "Astral Vault", "dungeon", 20, 20, 2))

    scene_factories = [
        ("PrepScene", lambda: PrepScene(mgr)),
        ("OverworldScene", lambda: OverworldScene(mgr, seed=12345, selected_jobs=["warrior", "elementalist"])),
        ("TownScene", lambda: TownScene(mgr, poi=town_poi, run=run, meta=meta)),
        ("DungeonScene", lambda: DungeonScene(mgr, poi=dung_poi, run=run, meta=meta)),
        ("InventoryScene", lambda: InventoryScene(mgr, run=run, meta=meta)),
        ("BattleScene", lambda: BattleScene(mgr, party=run.party, abilities_data=run.build_battle_abilities(), inventory=run.inventory)),
        ("RunEndScene", lambda: RunEndScene(mgr, run=run, meta=meta, world=world, victory=True, shards_earned=50)),
    ]

    for name, factory in scene_factories:
        try:
            scene = factory()
            scene.update(0.016)
            scene.draw(screen)
            print(f"  [PASS] {name}")
        except Exception as exc:
            errors.append(f"[{name}] {type(exc).__name__}: {exc}\n{traceback.format_exc()}")

    # Also verify dungeon chest opening and enemy pack generation
    try:
        d_scene = DungeonScene(mgr, poi=dung_poi, run=run, meta=meta)
        for chest in d_scene.dungeon.chests:
            d_scene._open_chest(chest)
        for enemy in d_scene.dungeon.enemies:
            d_scene._build_battle_pack(enemy)
        print("  [PASS] Dungeon chests & battle packs")
    except Exception as exc:
        errors.append(f"[Dungeon interactions] {type(exc).__name__}: {exc}\n{traceback.format_exc()}")

    return errors


def main() -> None:
    pygame.init()
    screen = pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT))

    print("1. Auditing JSON data cross-references...")
    schema_errors = audit_json_schemas()

    print("2. Auditing headless Scene instantiation, update & draw...")
    scene_errors = audit_scenes(screen)

    pygame.quit()

    all_errors = schema_errors + scene_errors
    if all_errors:
        print(f"\nFound {len(all_errors)} issue(s):")
        for err in all_errors:
            print("-" * 60)
            print(err)
    else:
        print("\nALL CHECKS PASSED! Zero schema or scene errors detected.")


if __name__ == "__main__":
    main()