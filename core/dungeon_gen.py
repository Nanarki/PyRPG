from __future__ import annotations

from dataclasses import dataclass, field
import math
import random


DUNGEON_WALKABLE = {"floor", "corridor", "entrance", "exit_stairs"}


@dataclass
class DungeonRoom:
    id: int
    x: int
    y: int
    w: int
    h: int

    @property
    def center(self) -> tuple[int, int]:
        return (self.x + self.w // 2, self.y + self.h // 2)

    def intersects(self, other: DungeonRoom, padding: int = 1) -> bool:
        return not (
            self.x + self.w + padding <= other.x
            or other.x + other.w + padding <= self.x
            or self.y + self.h + padding <= other.y
            or other.y + other.h + padding <= self.y
        )

    def interior_tiles(self) -> list[tuple[int, int]]:
        coords: list[tuple[int, int]] = []
        for ty in range(self.y + 1, self.y + self.h - 1):
            for tx in range(self.x + 1, self.x + self.w - 1):
                coords.append((tx, ty))
        return coords


@dataclass
class DungeonChest:
    id: str
    x: int
    y: int
    gold: int
    shards: int
    items: dict[str, int] = field(default_factory=dict)
    equipment: list[str] = field(default_factory=list)
    opened: bool = False


@dataclass
class DungeonFloorDrop:
    id: str
    x: int
    y: int
    item_id: str
    quantity: int = 1
    collected: bool = False


@dataclass
class DungeonEnemy:
    id: str
    name: str
    archetype: str
    x: int
    y: int
    danger_level: int
    is_boss: bool = False
    defeated: bool = False


@dataclass
class DungeonMap:
    name: str
    poi_type: str
    danger_level: int
    width: int
    height: int
    seed: int
    tiles: list[list[str]]
    rooms: list[DungeonRoom] = field(default_factory=list)
    spawn_pos: tuple[int, int] = (0, 0)
    exit_pos: tuple[int, int] = (0, 0)
    chests: list[DungeonChest] = field(default_factory=list)
    floor_drops: list[DungeonFloorDrop] = field(default_factory=list)
    enemies: list[DungeonEnemy] = field(default_factory=list)

    def in_bounds(self, x: int, y: int) -> bool:
        return 0 <= x < self.width and 0 <= y < self.height

    def get_tile(self, x: int, y: int) -> str:
        if not self.in_bounds(x, y):
            return "void"
        return self.tiles[y][x]

    def is_walkable(self, x: int, y: int) -> bool:
        return self.get_tile(x, y) in DUNGEON_WALKABLE

    def get_chest_at(self, x: int, y: int) -> DungeonChest | None:
        for chest in self.chests:
            if chest.x == x and chest.y == y:
                return chest
        return None

    def get_floor_drop_at(self, x: int, y: int) -> DungeonFloorDrop | None:
        for drop in self.floor_drops:
            if not drop.collected and drop.x == x and drop.y == y:
                return drop
        return None

    def get_enemy_at(self, x: int, y: int) -> DungeonEnemy | None:
        for enemy in self.enemies:
            if not enemy.defeated and enemy.x == x and enemy.y == y:
                return enemy
        return None

    @property
    def is_boss_defeated(self) -> bool:
        bosses = [e for e in self.enemies if e.is_boss]
        return all(b.defeated for b in bosses)


def _roll_chest_contents(
    rng: random.Random,
    danger_level: int,
    is_dungeon: bool,
    is_boss_chest: bool = False,
) -> tuple[int, int, dict[str, int], list[str]]:
    gold = rng.randint(20, 40) * danger_level + (25 if is_dungeon else 0)
    shards = rng.randint(8, 16) * danger_level + (10 if is_dungeon else 0)
    items: dict[str, int] = {}
    equipment: list[str] = []

    consumable_pool = ["health_potion", "mana_tonic"]
    if danger_level >= 2 or is_dungeon:
        consumable_pool.extend(["hi_potion", "aether_elixir"])
    if danger_level >= 3 and is_dungeon:
        consumable_pool.append("phoenix_ash")

    items[rng.choice(consumable_pool)] = 1

    if rng.random() < 0.80:
        mat_pool = ["crimson_herb", "beast_fang", "aether_dust"]
        if danger_level >= 2 or is_dungeon:
            mat_pool.append("golem_core")
        items[rng.choice(mat_pool)] = rng.randint(1, 2)

    gear_chance = 1.0 if is_boss_chest else (0.50 if is_dungeon else 0.35)
    if rng.random() < gear_chance:
        t1_gear = [
            "iron_blade",
            "bronze_mace",
            "oak_staff",
            "twin_dirks",
            "iron_cuirass",
            "scholar_robe",
            "swift_boots",
        ]
        t2_gear = [
            "mythril_saber",
            "sanctuary_mace",
            "hourglass_wand",
            "aegis_plate",
            "shadow_cloak",
            "chrono_orb",
        ]
        t3_gear = [
            "dusk_daggers",
            "astral_greatsword",
            "seraph_vestments",
            "titan_gauntlets",
        ]

        if is_boss_chest and (danger_level >= 3 or is_dungeon):
            equipment.append(rng.choice(t2_gear + t3_gear))
        elif danger_level >= 2 or is_dungeon:
            equipment.append(rng.choice(t1_gear + t2_gear))
        else:
            equipment.append(rng.choice(t1_gear))

    return gold, shards, items, equipment


def _roll_floor_drop(rng: random.Random, danger_level: int, is_dungeon: bool) -> tuple[str, int]:
    weighted_pool = [
        ("crimson_herb", 2),
        ("beast_fang", 1),
        ("aether_dust", 1),
        ("health_potion", 1),
        ("mana_tonic", 1),
    ]
    if danger_level >= 2 or is_dungeon:
        weighted_pool.append(("golem_core", 1))
    return rng.choice(weighted_pool)


def _carve_corridor(tiles: list[list[str]], start: tuple[int, int], end: tuple[int, int], rng: random.Random) -> None:
    x1, y1 = start
    x2, y2 = end

    if rng.random() < 0.5:
        step_x = 1 if x2 >= x1 else -1
        for x in range(x1, x2 + step_x, step_x):
            if tiles[y1][x] in ("void", "wall"):
                tiles[y1][x] = "corridor"
        step_y = 1 if y2 >= y1 else -1
        for y in range(y1, y2 + step_y, step_y):
            if tiles[y][x2] in ("void", "wall"):
                tiles[y][x2] = "corridor"
    else:
        step_y = 1 if y2 >= y1 else -1
        for y in range(y1, y2 + step_y, step_y):
            if tiles[y][x1] in ("void", "wall"):
                tiles[y][x1] = "corridor"
        step_x = 1 if x2 >= x1 else -1
        for x in range(x1, x2 + step_x, step_x):
            if tiles[y2][x] in ("void", "wall"):
                tiles[y2][x] = "corridor"


def _build_perimeter_walls(tiles: list[list[str]]) -> None:
    height = len(tiles)
    width = len(tiles[0])
    for y in range(height):
        for x in range(width):
            if tiles[y][x] != "void":
                continue
            has_walkable_neighbor = False
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < width and 0 <= ny < height and tiles[ny][nx] in DUNGEON_WALKABLE:
                        has_walkable_neighbor = True
                        break
                if has_walkable_neighbor:
                    break
            if has_walkable_neighbor:
                tiles[y][x] = "wall"


def generate_dungeon(
    name: str = "Echoing Grotto",
    poi_type: str = "cave",
    danger_level: int = 1,
    seed: int | None = None,
) -> DungeonMap:
    actual_seed = seed if seed is not None else random.randint(1000, 999999)
    rng = random.Random(actual_seed)

    is_dungeon = poi_type == "dungeon"
    width = 50 if is_dungeon else 38
    height = 36 if is_dungeon else 28
    target_rooms = 7 if is_dungeon else 5

    tiles: list[list[str]] = [["void"] * width for _ in range(height)]
    rooms: list[DungeonRoom] = []

    for _ in range(90):
        if len(rooms) >= target_rooms:
            break
        rw = rng.randint(6, 9)
        rh = rng.randint(5, 8)
        rx = rng.randint(2, width - rw - 3)
        ry = rng.randint(2, height - rh - 3)
        candidate = DungeonRoom(id=len(rooms), x=rx, y=ry, w=rw, h=rh)

        if any(candidate.intersects(existing, padding=2) for existing in rooms):
            continue

        for ty in range(ry + 1, ry + rh - 1):
            for tx in range(rx + 1, rx + rw - 1):
                tiles[ty][tx] = "floor"

        if rooms:
            _carve_corridor(tiles, rooms[-1].center, candidate.center, rng)
        rooms.append(candidate)

    start_room = rooms[0]
    spawn_pos = start_room.center
    tiles[spawn_pos[1]][spawn_pos[0]] = "entrance"

    other_rooms = sorted(
        rooms[1:],
        key=lambda r: math.hypot(r.center[0] - spawn_pos[0], r.center[1] - spawn_pos[1]),
    )
    boss_room = other_rooms[-1]
    middle_rooms = other_rooms[:-1]

    bx, by = boss_room.center
    exit_pos = (bx, max(boss_room.y + 1, by - 1))
    if exit_pos == (bx, by):
        exit_pos = (max(boss_room.x + 1, bx - 1), by)
    tiles[exit_pos[1]][exit_pos[0]] = "exit_stairs"

    _build_perimeter_walls(tiles)

    occupied: set[tuple[int, int]] = {spawn_pos, exit_pos, (bx, by)}
    chests: list[DungeonChest] = []
    floor_drops: list[DungeonFloorDrop] = []
    enemies: list[DungeonEnemy] = []

    boss_title = f"Dungeon Warden Lv.{danger_level}" if is_dungeon else f"Cavern Alpha Lv.{danger_level}"
    enemies.append(
        DungeonEnemy(
            id="boss_0",
            name=boss_title,
            archetype="boss",
            x=bx,
            y=by,
            danger_level=danger_level,
            is_boss=True,
        )
    )

    boss_corners = [
        p for p in boss_room.interior_tiles() if p not in occupied and tiles[p[1]][p[0]] == "floor"
    ]
    if boss_corners:
        cx, cy = rng.choice(boss_corners)
        occupied.add((cx, cy))
        gold, shards, items, eq = _roll_chest_contents(
            rng, danger_level + 1, is_dungeon, is_boss_chest=True
        )
        chests.append(
            DungeonChest(
                id="chest_boss",
                x=cx,
                y=cy,
                gold=gold,
                shards=shards,
                items=items,
                equipment=eq,
            )
        )

    enemy_archetypes = [
        ("beast", "Shadow Stalker"),
        ("spirit", "Aether Wisp"),
        ("construct", "Ruin Sentinel"),
    ]

    for room in middle_rooms:
        candidates = [
            p for p in room.interior_tiles() if p not in occupied and tiles[p[1]][p[0]] == "floor"
        ]
        rng.shuffle(candidates)

        if candidates and rng.random() < 0.85:
            ex, ey = candidates.pop()
            occupied.add((ex, ey))
            arch, label = rng.choice(enemy_archetypes)
            enemies.append(
                DungeonEnemy(
                    id=f"mob_{len(enemies)}",
                    name=f"{label} Lv.{danger_level}",
                    archetype=arch,
                    x=ex,
                    y=ey,
                    danger_level=danger_level,
                    is_boss=False,
                )
            )

        if candidates and rng.random() < 0.70:
            cx, cy = candidates.pop()
            occupied.add((cx, cy))
            gold, shards, items, eq = _roll_chest_contents(
                rng, danger_level, is_dungeon, is_boss_chest=False
            )
            chests.append(
                DungeonChest(
                    id=f"chest_{len(chests)}",
                    x=cx,
                    y=cy,
                    gold=gold,
                    shards=shards,
                    items=items,
                    equipment=eq,
                )
            )

        drop_rolls = rng.randint(1, 2) if is_dungeon else rng.randint(0, 2)
        for _ in range(drop_rolls):
            if not candidates:
                break
            dx, dy = candidates.pop()
            occupied.add((dx, dy))
            item_id, qty = _roll_floor_drop(rng, danger_level, is_dungeon)
            floor_drops.append(
                DungeonFloorDrop(
                    id=f"drop_{len(floor_drops)}",
                    x=dx,
                    y=dy,
                    item_id=item_id,
                    quantity=qty,
                )
            )

    return DungeonMap(
        name=name,
        poi_type=poi_type,
        danger_level=danger_level,
        width=width,
        height=height,
        seed=actual_seed,
        tiles=tiles,
        rooms=rooms,
        spawn_pos=spawn_pos,
        exit_pos=exit_pos,
        chests=chests,
        floor_drops=floor_drops,
        enemies=enemies,
    )