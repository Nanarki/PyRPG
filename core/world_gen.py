from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import math
import random


WALKABLE_TERRAINS = {"sand", "plains", "forest", "road"}

ENCOUNTER_RATES = {
    "water": 0.0,
    "mountain": 0.0,
    "road": 0.0,
    "sand": 0.05,
    "plains": 0.08,
    "forest": 0.14,
}


@dataclass
class PointOfInterest:
    """A Town, Cave, or Dungeon placed on the overworld map."""

    id: str
    name: str
    poi_type: str  # "town", "cave", or "dungeon"
    x: int
    y: int
    danger_level: int = 1
    cleared: bool = False
    description: str = ""


@dataclass
class WorldMap:
    """Pure-Python container for the procedural 2D overworld grid and POIs."""

    width: int
    height: int
    seed: int
    tiles: list[list[str]]
    pois: list[PointOfInterest] = field(default_factory=list)
    spawn_pos: tuple[int, int] = (0, 0)

    def in_bounds(self, x: int, y: int) -> bool:
        return 0 <= x < self.width and 0 <= y < self.height

    def get_tile(self, x: int, y: int) -> str:
        if not self.in_bounds(x, y):
            return "water"
        return self.tiles[y][x]

    def is_walkable(self, x: int, y: int) -> bool:
        return self.get_tile(x, y) in WALKABLE_TERRAINS

    def get_poi_at(self, x: int, y: int) -> PointOfInterest | None:
        for poi in self.pois:
            if poi.x == x and poi.y == y:
                return poi
        return None

    def get_encounter_chance(self, x: int, y: int) -> float:
        # Towns and cleared/active POI tiles do not trigger random wilderness ambush
        if self.get_poi_at(x, y) is not None:
            return 0.0
        return ENCOUNTER_RATES.get(self.get_tile(x, y), 0.0)

    def get_danger_level(self, x: int, y: int) -> int:
        """Danger scales gently with distance from the starting town."""
        sx, sy = self.spawn_pos
        dist = math.hypot(x - sx, y - sy)
        return max(1, min(5, 1 + int(dist // 14)))


# ==============================================================================
# MULTI-OCTAVE VALUE NOISE (STANDARD LIBRARY ONLY)
# ==============================================================================

def _smoothstep(t: float) -> float:
    return t * t * (3.0 - 2.0 * t)


def _generate_noise_layer(width: int, height: int, cell_size: int, rng: random.Random) -> list[list[float]]:
    grid_w = (width // cell_size) + 3
    grid_h = (height // cell_size) + 3
    anchors = [[rng.random() for _ in range(grid_w)] for _ in range(grid_h)]

    layer = [[0.0] * width for _ in range(height)]
    for y in range(height):
        gy = y / cell_size
        y0 = int(gy)
        ty = _smoothstep(gy - y0)
        for x in range(width):
            gx = x / cell_size
            x0 = int(gx)
            tx = _smoothstep(gx - x0)

            top = anchors[y0][x0] * (1.0 - tx) + anchors[y0][x0 + 1] * tx
            bottom = anchors[y0 + 1][x0] * (1.0 - tx) + anchors[y0 + 1][x0 + 1] * tx
            layer[y][x] = top * (1.0 - ty) + bottom * ty
    return layer


def _largest_walkable_region(tiles: list[list[str]]) -> set[tuple[int, int]]:
    """Find the largest connected set of walkable tiles via BFS."""
    height = len(tiles)
    width = len(tiles[0])
    visited: set[tuple[int, int]] = set()
    best_region: set[tuple[int, int]] = set()

    for y in range(height):
        for x in range(width):
            if (x, y) in visited or tiles[y][x] not in WALKABLE_TERRAINS:
                continue

            region: set[tuple[int, int]] = set()
            queue = deque([(x, y)])
            visited.add((x, y))

            while queue:
                cx, cy = queue.popleft()
                region.add((cx, cy))
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = cx + dx, cy + dy
                    if (
                        0 <= nx < width
                        and 0 <= ny < height
                        and (nx, ny) not in visited
                        and tiles[ny][nx] in WALKABLE_TERRAINS
                    ):
                        visited.add((nx, ny))
                        queue.append((nx, ny))

            if len(region) > len(best_region):
                best_region = region

    return best_region


def _carve_road(
    tiles: list[list[str]],
    start: tuple[int, int],
    goal: tuple[int, int],
    mainland: set[tuple[int, int]],
) -> None:
    """Connect two towns along walkable tiles using shortest-path BFS."""
    queue = deque([start])
    came_from: dict[tuple[int, int], tuple[int, int] | None] = {start: None}

    while queue:
        curr = queue.popleft()
        if curr == goal:
            break
        cx, cy = curr
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nxt = (cx + dx, cy + dy)
            if nxt in mainland and nxt not in came_from:
                came_from[nxt] = curr
                queue.append(nxt)

    if goal not in came_from:
        return

    step: tuple[int, int] | None = goal
    while step is not None:
        sx, sy = step
        if tiles[sy][sx] in ("plains", "sand"):
            tiles[sy][sx] = "road"
        step = came_from[step]


# ==============================================================================
# MAIN WORLD GENERATOR
# ==============================================================================

def generate_world(width: int = 84, height: int = 64, seed: int | None = None) -> WorldMap:
    """Generate a procedural 2D continent with biomes, roads, towns, caves, and dungeons."""
    base_seed = seed if seed is not None else random.randint(1000, 999999)

    for attempt in range(10):
        current_seed = base_seed + attempt
        rng = random.Random(current_seed)

        coarse = _generate_noise_layer(width, height, cell_size=14, rng=rng)
        medium = _generate_noise_layer(width, height, cell_size=7, rng=rng)
        fine = _generate_noise_layer(width, height, cell_size=3, rng=rng)

        tiles: list[list[str]] = [["water"] * width for _ in range(height)]
        cx_mid, cy_mid = width / 2.0, height / 2.0

        for y in range(height):
            for x in range(width):
                elevation = 0.58 * coarse[y][x] + 0.28 * medium[y][x] + 0.14 * fine[y][x]

                # Gentle radial falloff so borders form a natural coastline
                nx = (x - cx_mid) / cx_mid
                ny = (y - cy_mid) / cy_mid
                edge_dist = math.hypot(nx, ny)
                elevation -= max(0.0, (edge_dist - 0.62) * 0.65)

                if elevation < 0.34:
                    tiles[y][x] = "water"
                elif elevation < 0.39:
                    tiles[y][x] = "sand"
                elif elevation < 0.63:
                    tiles[y][x] = "plains"
                elif elevation < 0.77:
                    tiles[y][x] = "forest"
                else:
                    tiles[y][x] = "mountain"

        mainland = _largest_walkable_region(tiles)
        if len(mainland) >= int(width * height * 0.35):
            break
    else:
        mainland = _largest_walkable_region(tiles)

    pois: list[PointOfInterest] = []
    occupied: set[tuple[int, int]] = set()

    def is_far_enough(x: int, y: int, min_dist: float) -> bool:
        return all(math.hypot(x - ox, y - oy) >= min_dist for ox, oy in occupied)

    # 1. Starter Town near the center of the connected continent
    center_candidates = sorted(
        mainland,
        key=lambda pos: (
            0 if tiles[pos[1]][pos[0]] == "plains" else 1,
            math.hypot(pos[0] - width // 2, pos[1] - height // 2),
        ),
    )
    start_x, start_y = center_candidates[0]
    starter_town = PointOfInterest(
        id="town_0",
        name="Oakhaven",
        poi_type="town",
        x=start_x,
        y=start_y,
        danger_level=1,
        description="Starter Town — Rest at the inn to restore full HP & MP.",
    )
    pois.append(starter_town)
    occupied.add((start_x, start_y))

    # 2. Outer Towns (3 additional towns spread across the continent)
    town_names = ["Brineport", "Emberwatch", "Highwind", "Silverbrook"]
    rng.shuffle(town_names)
    town_pool = [p for p in mainland if tiles[p[1]][p[0]] in ("plains", "sand")]
    rng.shuffle(town_pool)

    for idx in range(3):
        for tx, ty in town_pool:
            if is_far_enough(tx, ty, min_dist=18.0):
                dist = math.hypot(tx - start_x, ty - start_y)
                danger = max(1, min(3, 1 + int(dist // 18)))
                town = PointOfInterest(
                    id=f"town_{idx + 1}",
                    name=town_names[idx],
                    poi_type="town",
                    x=tx,
                    y=ty,
                    danger_level=danger,
                    description="Outpost Town — Rest to restore HP & MP.",
                )
                pois.append(town)
                occupied.add((tx, ty))
                _carve_road(tiles, (start_x, start_y), (tx, ty), mainland)
                break

    # 3. Caves (4 single-floor monster dens near forests and foothills)
    cave_names = ["Mossy Cavern", "Echoing Grotto", "Crystal Hollow", "Whispering Den", "Obsidian Pit"]
    rng.shuffle(cave_names)
    cave_pool = [p for p in mainland if tiles[p[1]][p[0]] in ("forest", "plains")]
    rng.shuffle(cave_pool)

    for idx in range(4):
        for cx, cy in cave_pool:
            if is_far_enough(cx, cy, min_dist=10.0):
                dist = math.hypot(cx - start_x, cy - start_y)
                danger = max(1, min(4, 1 + int(dist // 14)))
                pois.append(
                    PointOfInterest(
                        id=f"cave_{idx}",
                        name=cave_names[idx],
                        poi_type="cave",
                        x=cx,
                        y=cy,
                        danger_level=danger,
                        description=f"Danger Lv.{danger} Cave — Defeat the den guardian for extra Shards.",
                    )
                )
                occupied.add((cx, cy))
                break

    # 4. Dungeons (3 multi-wave boss strongholds in outer regions)
    dungeon_names = ["Sunken Reliquary", "Clockwork Vault", "Ashen Sanctum", "Abyssal Spire"]
    rng.shuffle(dungeon_names)
    dungeon_pool = sorted(
        [p for p in mainland if tiles[p[1]][p[0]] != "road"],
        key=lambda pos: -math.hypot(pos[0] - start_x, pos[1] - start_y),
    )

    for idx in range(3):
        for dx, dy in dungeon_pool:
            if is_far_enough(dx, dy, min_dist=14.0):
                dist = math.hypot(dx - start_x, dy - start_y)
                danger = max(2, min(5, 2 + int(dist // 14)))
                pois.append(
                    PointOfInterest(
                        id=f"dungeon_{idx}",
                        name=dungeon_names[idx],
                        poi_type="dungeon",
                        x=dx,
                        y=dy,
                        danger_level=danger,
                        description=f"Danger Lv.{danger} Dungeon — Clear the boss to unlock high-tier rewards.",
                    )
                )
                occupied.add((dx, dy))
                break

    return WorldMap(
        width=width,
        height=height,
        seed=current_seed,
        tiles=tiles,
        pois=pois,
        spawn_pos=(start_x, start_y),
    )