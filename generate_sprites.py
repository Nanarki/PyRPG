from __future__ import annotations

import os
from pathlib import Path
import pygame


# Run headless without opening a game window
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

OUTPUT_DIR = Path(__file__).resolve().parent / "assets" / "sprites"


def render_pixel_art(
    grid: list[str],
    palette: dict[str, tuple[int, int, int, int]],
    scale: int = 3,
) -> pygame.Surface:
    """Convert an ASCII pixel grid into a crisp, nearest-neighbor scaled pygame Surface."""
    height = len(grid)
    width = max(len(row) for row in grid)

    native = pygame.Surface((width, height), pygame.SRCALPHA)
    native.fill((0, 0, 0, 0))

    for y, row in enumerate(grid):
        for x, ch in enumerate(row):
            if ch != "." and ch in palette:
                native.set_at((x, y), palette[ch])

    if scale <= 1:
        return native
    return pygame.transform.scale(native, (width * scale, height * scale))


# ==============================================================================
# SPRITE DEFINITIONS (1x NATIVE GRIDS + COLOR PALETTES)
# ==============================================================================

SPRITE_DEFINITIONS: dict[str, dict[str, object]] = {
    # 16x16 native -> 32x32 px (fits cleanly inside 40x40 Overworld & Dungeon tiles)
    "overworld_hero.png": {
        "scale": 2,
        "palette": {
            "O": (18, 20, 28, 255),
            "B": (46, 98, 205, 255),
            "G": (245, 197, 66, 255),
            "S": (242, 198, 165, 255),
            "E": (245, 248, 255, 255),
            "A": (72, 138, 235, 255),
            "R": (205, 68, 78, 255),
            "D": (92, 64, 48, 255),
        },
        "grid": [
            "....OOOOOO......",
            "...OBBBBBBO.....",
            "..OBGGGGGGGO....",
            "..OSSSSSSSSO....",
            "..OSEOSSOESO....",
            "..OSSSSSSSSO....",
            ".ORAAAAAAAAO....",
            "ORRAAAAAAAAGO...",
            "ORRAAAAAAAAAO...",
            "OR.OAAAAAAO.O...",
            "...OAAAAAAO.....",
            "...OBBBBBBO.....",
            "...OAA..AAO.....",
            "...OAA..AAO.....",
            "..ODDO..ODDO....",
            "..OOOO..OOOO....",
        ],
    },
    # 24x32 native -> 72x96 px (Vanguard: steel armor, shield on left, sword raised)
    "warrior.png": {
        "scale": 3,
        "palette": {
            "O": (18, 20, 28, 255),
            "A": (72, 138, 235, 255),
            "B": (42, 82, 168, 255),
            "G": (245, 197, 66, 255),
            "W": (215, 224, 240, 255),
            "S": (242, 198, 165, 255),
            "E": (250, 252, 255, 255),
            "D": (86, 62, 48, 255),
        },
        "grid": [
            "..............OO........",
            ".............OWWO.......",
            "............OWWWO.......",
            ".......OOOOOOWWWO.......",
            "......OBBBBBOWWWO.......",
            ".....OBBBBBBBOWO........",
            ".....OBGGGGGGGO.........",
            ".....OSSSSSSSSO.........",
            ".....OSEOSSOESO.........",
            ".....OSSSSSSSSO.........",
            "......OSSSSSSO..........",
            "....OOOOOOOOOOOO........",
            "...OAAAAAAAAAAAAO.......",
            "..OAAAAAAAAAAAAAAO......",
            ".OBBBBOAAAAAAOSSSSO.....",
            "OBGGGGBOAAAAOOGGGGO.....",
            "OBGWWGBOAAAAOOWWWWO.....",
            "OBGWWGBOAAAAO.OOOO......",
            "OBGWWGBOAAAAO...........",
            "OBGGGGBOAAAAO...........",
            ".OBBBBOAAAAAAO..........",
            "..OOOO.OAAAAO...........",
            ".......OGGGGO...........",
            ".......OAAAAO...........",
            "......OAA..AAO..........",
            "......OAA..AAO..........",
            "......OBB..BBO..........",
            "......OAA..AAO..........",
            ".....ODDO..ODDO.........",
            ".....ODDO..ODDO.........",
            "....OOOOO..OOOOO........",
            "........................",
        ],
    },
    # 24x32 native -> 72x96 px (Chronomancer: pointed hat & hourglass staff)
    "chronomancer.png": {
        "scale": 3,
        "palette": {
            "O": (18, 20, 28, 255),
            "A": (146, 86, 228, 255),
            "B": (94, 52, 166, 255),
            "G": (245, 197, 66, 255),
            "C": (92, 218, 245, 255),
            "W": (148, 106, 72, 255),
            "S": (242, 198, 165, 255),
            "E": (250, 252, 255, 255),
            "D": (72, 54, 88, 255),
        },
        "grid": [
            "..........OO............",
            ".........OAAO...........",
            "........OAAAAO..........",
            ".......OAAAAAAO.........",
            "......OAAAGGGAAO........",
            ".....OAAAAAAAAAAO.......",
            "...OOOOOOOOOOOOOOOO.....",
            ".....OSSSSSSSSSO........",
            ".....OSEOSSOESOO........",
            ".....OSSSSSSSSOO........",
            "..OOOO.OSSSSSOOO........",
            ".OGGGGOOOOOOOAAOO.......",
            ".OGCCGOAAAAAAAOAO.......",
            ".OGGGGOAAAAAAAAAO.......",
            "..OWWO.OAAAAAAAO........",
            "..OWWO.OAAAGAAAO........",
            "..OWWO.OAAAAAAAO........",
            "..OWWO.OAAAAAAAO........",
            "..OWWO.OAAAAAAAO........",
            "..OWWO.OAAAAAAAO........",
            "..OWWO.OAAAAAAAO........",
            "..OWWO.OAAAAAAAO........",
            "..OWWO.OAAAAAAAO........",
            "..OWWO.OBBBBBBBO........",
            "..OWWO.OAAAAAAAO........",
            "..OWWO.OAAAAAAAO........",
            "..OWWO.OAAAAAAAO........",
            "..OWWO.OAAAAAAAO........",
            "..OWWO..ODDOODDO........",
            "..OWWO..ODDOODDO........",
            "...OO...OOOOOOOO........",
            "........................",
        ],
    },
    # 24x32 native -> 72x96 px (Cleric: emerald & white vestments, crystal staff)
    "cleric.png": {
        "scale": 3,
        "palette": {
            "O": (18, 20, 28, 255),
            "A": (72, 188, 134, 255),
            "B": (235, 242, 248, 255),
            "G": (245, 197, 66, 255),
            "C": (110, 235, 210, 255),
            "W": (168, 128, 86, 255),
            "S": (242, 198, 165, 255),
            "E": (250, 252, 255, 255),
            "D": (96, 72, 54, 255),
        },
        "grid": [
            "........................",
            ".......OOOOOOOO.........",
            "......OAAAAAAAAO........",
            ".....OAAAGGGGAAAO.......",
            ".....OAAOOOOOOAAO.......",
            ".....OAOSSSSSSOAO.......",
            ".....OAOSEOSSOEOO.......",
            ".....OAOSSSSSSOOO.......",
            "..OO.OAOSSSSSOOO........",
            ".OCCO.OOOOOOOOO.........",
            "OCCCCOOAAAAAAAO.........",
            "OGGGGGOAAAAAAAO.........",
            ".OWWO.OABBBBBAO.........",
            ".OWWO.OABBBBBAO.........",
            ".OWWO.OABBBBBAO.........",
            ".OWWO.OABBBBBAO.........",
            ".OWWO.OABBBBBAO.........",
            ".OWWO.OAAAAAAAO.........",
            ".OWWO.OAAAAAAAO.........",
            ".OWWO.OAAAAAAAO.........",
            ".OWWO.OAAAAAAAO.........",
            ".OWWO.OAAAAAAAO.........",
            ".OWWO.OAAAAAAAO.........",
            ".OWWO.OGGGGGGGO.........",
            ".OWWO.OAAAAAAAO.........",
            ".OWWO.OAAAAAAAO.........",
            ".OWWO.OAAAAAAAO.........",
            ".OWWO.OAAAAAAAO.........",
            ".OWWO..ODDOODDO.........",
            ".OWWO..ODDOODDO.........",
            "..OO...OOOOOOOO.........",
            "........................",
        ],
    },
    # 24x32 native -> 72x96 px (Shadowblade: dark hood, crimson scarf, twin daggers)
    "shadowblade.png": {
        "scale": 3,
        "palette": {
            "O": (16, 18, 24, 255),
            "A": (68, 78, 106, 255),
            "B": (44, 50, 72, 255),
            "R": (212, 66, 78, 255),
            "G": (245, 197, 66, 255),
            "W": (210, 222, 238, 255),
            "S": (238, 194, 162, 255),
            "E": (250, 252, 255, 255),
            "D": (34, 38, 52, 255),
        },
        "grid": [
            "........................",
            ".......OOOOOOOO.........",
            "......OAAAAAAAAO........",
            ".....OAAAAAAAAAAO.......",
            ".....OAAAAAAAAAAO.......",
            ".....OAOSSSSSSOAO.......",
            ".....OAOSEOSSOEOO.......",
            ".....OAOSSSSSSOOO.......",
            ".....OARRRRRRROOO.......",
            "....OARRRRRRRRROOO......",
            "...OARROAAAAAAO.OOO.....",
            "..OARROAAAAAAAAO.OOO....",
            ".OWWWO.OAAAAAAO..OOO....",
            "OWWWOO.OABBBBAO.........",
            "OOOO...OABBBBAO.........",
            ".......OAAAAAAO.OWWWOO..",
            ".......OAAAAAAOOWWWWOO..",
            ".......OAAAAAAO.OOOOO...",
            ".......OGGGGGGO.........",
            ".......OAAAAAAO.........",
            "......OAAAAAAAAO........",
            "......OAA....AAO........",
            ".....OAA......AAO.......",
            ".....OAA......AAO.......",
            ".....OBB......BBO.......",
            ".....OAA......AAO.......",
            "....ODDO......ODDO......",
            "....ODDO......ODDO......",
            "...OOOOO......OOOOO.....",
            "........................",
            "........................",
            "........................",
        ],
    },
    # 28x32 native -> 84x96 px (Beast Enemy: Clockwork Hound / Wild Stalker facing right)
    "enemy_beast.png": {
        "scale": 3,
        "palette": {
            "O": (18, 18, 26, 255),
            "A": (176, 64, 72, 255),
            "B": (124, 42, 50, 255),
            "G": (235, 178, 58, 255),
            "W": (235, 240, 248, 255),
            "E": (255, 230, 90, 255),
            "R": (255, 70, 70, 255),
        },
        "grid": [
            "............................",
            "............................",
            "............................",
            "............................",
            "............OO....OO........",
            "...........OAAO..OAAO.......",
            "...........OAAOOOOAAO.......",
            "..........OAAAAAAAAAAO......",
            ".........OAAAAAAAAAAAAO.....",
            "........OAAAAAAEOOAAAAAO....",
            ".......OAAAAAAAEERAAAAAAO...",
            "......OAAAAAAAAAAAAAAAAAAO..",
            "....OOAAAAAAAAAAAAAAAAAAAO..",
            "...OAAAAAAAAAAAAAAAAWOOOO...",
            "..OAAAAAGGGGAAAAAAAAWOO.....",
            ".OAAAAAGWWWWGAAAAAAAWOOOO...",
            "OAAAAAAGWWWWGAAAAAAAAAAAO...",
            "OAAAAAAAGGGGAAAAAAAAAAAAO...",
            "OAAAAAAAAAAAAAAAAAAAAAAO....",
            ".OAAAAAAAAAAAAAAAAAAAAO.....",
            ".OAAAAAAAAAAAAAAAAAAAO......",
            "..OAAO.OAAAAAAAAO.OAAO......",
            "..OAAO.OAAAAAAAAO.OAAO......",
            "..OAAO..OOOOOOOO..OAAO......",
            "..OAAO............OAAO......",
            "..OAAO............OAAO......",
            "..OBBO............OBBO......",
            "..OAAO............OAAO......",
            ".OWWWO...........OWWWO......",
            ".OOOOO...........OOOOO......",
            "............................",
            "............................",
        ],
    },
    # 28x32 native -> 84x96 px (Spirit Enemy: Aether Wisp with golden halo)
    "enemy_spirit.png": {
        "scale": 3,
        "palette": {
            "O": (18, 20, 32, 255),
            "A": (84, 152, 242, 255),
            "B": (146, 218, 255, 255),
            "G": (245, 197, 66, 255),
            "E": (255, 255, 255, 255),
            "C": (255, 232, 110, 255),
        },
        "grid": [
            "............................",
            "............................",
            "..........OOOOOOOO..........",
            "........OOGGGGGGGGOO........",
            ".......OGG........GGO.......",
            "........OOGGGGGGGGOO........",
            "..........OOOOOOOO..........",
            "............OOOO............",
            "..........OOAAAAOO..........",
            "........OOAAAAAAAAOO........",
            ".......OAAAAAAAAAAAAO.......",
            "......OAAAABBBBBBAAAAO......",
            ".....OAAAABBBBBBBBAAAAO.....",
            ".....OAAABBBEOOBBBBAAAO.....",
            "....OAAABBBBECCBBBBBBAAO....",
            "....OAAABBBBBBBBBBBBBAAO....",
            "....OAAABBBBBBBBBBBBBAAO....",
            ".....OAAABBBBBBBBBBBAAO.....",
            ".....OAAAABBBBBBBBAAAAO.....",
            "......OAAAABBBBBBAAAAO......",
            ".......OAAAAAAAAAAAAO.......",
            "........OOAAAAAAAAOO........",
            ".........OOAAAAAAOO.........",
            "..........OOAAAAOO..........",
            "...........OOAAOO...........",
            "............OAAO............",
            ".............OO.............",
            "............................",
            "............................",
            "............................",
            "............................",
            "............................",
        ],
    },
    # 28x32 native -> 84x96 px (Construct Enemy: Stone & Runic Ruin Golem)
    "enemy_construct.png": {
        "scale": 3,
        "palette": {
            "O": (20, 22, 30, 255),
            "A": (126, 124, 146, 255),
            "B": (88, 86, 108, 255),
            "G": (245, 197, 66, 255),
            "C": (94, 226, 245, 255),
            "E": (255, 110, 95, 255),
        },
        "grid": [
            "............................",
            "............................",
            ".........OOOOOOOOOO.........",
            "........OAAAAAAAAAAO........",
            "........OAAEEOOEEAAO........",
            "........OAAAAAAAAAAO........",
            ".....OOOOOOOOOOOOOOOOOO.....",
            "...OOAAAAAAAAAAAAAAAAAAOO...",
            "..OAAAAAAAAAAAAAAAAAAAAAAO..",
            ".OAAABBBBBAAAAAAAAABBBBBAAO.",
            ".OAAABBBBBAAOGGGOAABBBBBAAO.",
            "OAAAABBBBBAOGCCCGOAABBBBBAAO",
            "OAAAAAAAAAOOGCCCGOOAAAAAAAAO",
            "OAAAAAAAAAOOOGGGOOOAAAAAAAAO",
            "OAAAAOAAAAAAAAAAAAAAAAOAAAAO",
            "OAAAAOAAAAAAAAAAAAAAAAOAAAAO",
            "OAAAAOAAAAAAAAAAAAAAAAOAAAAO",
            "OAAAAO.OAAAAAAAAAAAAO.OAAAAO",
            "OBBBBO.OAAAAAAAAAAAAO.OBBBBO",
            ".OOOO..OAAAAAAAAAAAAO..OOOO.",
            "........OAAAAAAAAAAO........",
            "........OBBBBBBBBBBO........",
            "........OAAAA..AAAAO........",
            "........OAAAA..AAAAO........",
            "........OAAAA..AAAAO........",
            "........OBBBB..BBBBO........",
            "........OAAAA..AAAAO........",
            ".......OAAAAA..AAAAAO.......",
            ".......OOOOOO..OOOOOO.......",
            "............................",
            "............................",
            "............................",
        ],
    },
    # 40x40 native -> 120x120 px (Dungeon Warden / Cavern Alpha Boss)
    "enemy_boss.png": {
        "scale": 3,
        "palette": {
            "O": (16, 16, 24, 255),
            "A": (96, 76, 134, 255),
            "B": (62, 48, 92, 255),
            "G": (245, 197, 66, 255),
            "P": (196, 108, 255, 255),
            "W": (222, 230, 246, 255),
            "E": (255, 82, 92, 255),
        },
        "grid": [
            "........................................",
            "..................................OO....",
            "...........OO..........OO........OWWO...",
            "..........OGGO........OGGO......OWWWWO..",
            "..........OGGGO......OGGGO.....OWWWWWWO.",
            "...........OGGGOOOOOOGGGO......OWWWWWWO.",
            "............OAAAAAAAAAAO........OWWWWO..",
            "...........OAAAAAAAAAAAAO........OWWO...",
            "...........OAAAEEOOEEAAAO........OWWO...",
            "...........OAAAAAAAAAAAAO........OWWO...",
            ".......OOOOOOOOOOOOOOOOOOOOOO....OWWO...",
            ".....OOAAAAAAAAAAAAAAAAAAAAAAOO..OWWO...",
            "...OOAAAAAAAAAAAAAAAAAAAAAAAAAAOOOWWO...",
            "..OAAAAABBBBBBBAAAAAAABBBBBBBAAAAOWWO...",
            ".OAAAAAABBBBBBBAAOOOAABBBBBBBAAAAOWWO...",
            ".OAAAAAABBBBBBBAOGGGOABBBBBBBAAAAOWWO...",
            "OAAAAAAABBBBBBAOGPPPGOABBBBBBBAAAOWWO...",
            "OAAAAAAAAAAAAAOOGPPPGOOAAAAAAAAAAOWWO...",
            "OAAAAAAAAAAAAAOOOGGGOOOAAAAAAAAAAOWWO...",
            "OAAAAAOAAAAAAAAAAAAAAAAAAAAOAAAAAOWWO...",
            "OAAAAAOAAAAAAAAAAAAAAAAAAAAOAAAAAOWWO...",
            "OAAAAAOAAAAAAAAAAAAAAAAAAAAOAAAAAOWWO...",
            "OAAAAAO.OAAAAAAAAAAAAAAAAO.OAAAAAOWWO...",
            "OBBBBBO.OAAAAAAAAAAAAAAAAO.OBBBBBOOWO...",
            ".OOOOO..OAAAAAAAAAAAAAAAAO..OOOOO.OO....",
            ".........OAAAAAAAAAAAAAAO.........OO....",
            ".........OGGGGGGGGGGGGGGO.........OO....",
            ".........OAAAAAAAAAAAAAAO.........OO....",
            ".........OAAAAAA..AAAAAAO.........OO....",
            ".........OAAAAAA..AAAAAAO.........OO....",
            ".........OAAAAAA..AAAAAAO.........OO....",
            ".........OBBBBBB..BBBBBBO.........OO....",
            ".........OAAAAAA..AAAAAAO.........OO....",
            ".........OAAAAAA..AAAAAAO.........OO....",
            "........OAAAAAAA..AAAAAAAO........OO....",
            "........OAAAAAAA..AAAAAAAO........OO....",
            ".......OOOOOOOOO..OOOOOOOOO.......OO....",
            "........................................",
            "........................................",
            "........................................",
        ],
    },
}


def main() -> None:
    pygame.init()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    for filename, spec in SPRITE_DEFINITIONS.items():
        surface = render_pixel_art(
            grid=spec["grid"],  # type: ignore[arg-type]
            palette=spec["palette"],  # type: ignore[arg-type]
            scale=int(spec["scale"]),  # type: ignore[arg-type]
        )
        out_path = OUTPUT_DIR / filename
        pygame.image.save(surface, str(out_path))
        print(f"Saved {out_path} ({surface.get_width()}x{surface.get_height()} px)")

    pygame.quit()
    print(f"\nGenerated {len(SPRITE_DEFINITIONS)} sprites in {OUTPUT_DIR}")


if __name__ == "__main__":
    main()