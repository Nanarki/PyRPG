from __future__ import annotations

from pathlib import Path
import pygame


ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
SPRITES_DIR = ASSETS_DIR / "sprites"
TILES_DIR = ASSETS_DIR / "tiles"


class AssetLoader:
    """Loads, scales, and caches PNG sprites with automatic white-flash and KO variants."""

    _sprite_cache: dict[tuple[str, tuple[int, int] | None, bool], pygame.Surface | None] = {}
    _flash_cache: dict[int, pygame.Surface] = {}
    _ko_cache: dict[int, pygame.Surface] = {}

    @classmethod
    def get_sprite(
        cls,
        filename: str,
        size: tuple[int, int] | None = None,
        flip_x: bool = False,
        base_dir: Path = SPRITES_DIR,
    ) -> pygame.Surface | None:
        """
        Load a PNG sprite from `assets/sprites/` (or `base_dir`) and cache it.
        Returns None if the file does not exist so callers can fall back to procedural shapes.
        """
        cache_key = (f"{base_dir}:{filename}", size, flip_x)
        if cache_key in cls._sprite_cache:
            return cls._sprite_cache[cache_key]

        filepath = base_dir / filename
        if not filepath.exists():
            cls._sprite_cache[cache_key] = None
            return None

        try:
            surface = pygame.image.load(str(filepath)).convert_alpha()
        except pygame.error:
            cls._sprite_cache[cache_key] = None
            return None

        if flip_x:
            surface = pygame.transform.flip(surface, True, False)

        # Nearest-neighbor scaling preserves crisp pixel-art edges
        if size is not None and surface.get_size() != size:
            surface = pygame.transform.scale(surface, size)

        cls._sprite_cache[cache_key] = surface
        return surface

    @classmethod
    def get_tile(
        cls,
        filename: str,
        size: tuple[int, int] | None = None,
    ) -> pygame.Surface | None:
        """Load and cache a terrain or POI tile PNG from `assets/tiles/`."""
        return cls.get_sprite(filename, size=size, flip_x=False, base_dir=TILES_DIR)

    @classmethod
    def get_white_flash(cls, surface: pygame.Surface) -> pygame.Surface:
        """Return a solid-white silhouette matching the non-transparent pixels of `surface`."""
        key = id(surface)
        if key in cls._flash_cache:
            return cls._flash_cache[key]

        mask = pygame.mask.from_surface(surface)
        flash_surf = mask.to_surface(
            setcolor=(255, 255, 255, 235),
            unsetcolor=(0, 0, 0, 0),
        ).convert_alpha()
        cls._flash_cache[key] = flash_surf
        return flash_surf

    @classmethod
    def get_ko_sprite(cls, surface: pygame.Surface) -> pygame.Surface:
        """Return a darkened, semi-transparent silhouette for knocked-out party members."""
        key = id(surface)
        if key in cls._ko_cache:
            return cls._ko_cache[key]

        ko_surf = surface.copy()
        ko_surf.fill((95, 95, 110, 175), special_flags=pygame.BLEND_RGBA_MULT)
        cls._ko_cache[key] = ko_surf
        return ko_surf

    @classmethod
    def slice_sheet(
        cls,
        filename: str,
        frame_width: int,
        frame_height: int,
        scale: int = 2,
        flip_x: bool = False,
        base_dir: Path = SPRITES_DIR,
    ) -> list[list[pygame.Surface]]:
        """
        Slice a horizontal/grid sprite sheet into rows of frames: frames[row][col].
        Returns an empty list if the sheet file does not exist.
        """
        sheet = cls.get_sprite(filename, size=None, flip_x=False, base_dir=base_dir)
        if sheet is None:
            return []

        sheet_w, sheet_h = sheet.get_size()
        rows: list[list[pygame.Surface]] = []

        for y in range(0, sheet_h - frame_height + 1, frame_height):
            row_frames: list[pygame.Surface] = []
            for x in range(0, sheet_w - frame_width + 1, frame_width):
                frame = pygame.Surface((frame_width, frame_height), pygame.SRCALPHA)
                frame.blit(sheet, (0, 0), pygame.Rect(x, y, frame_width, frame_height))
                if flip_x:
                    frame = pygame.transform.flip(frame, True, False)
                if scale > 1:
                    frame = pygame.transform.scale(
                        frame, (frame_width * scale, frame_height * scale)
                    )
                row_frames.append(frame)
            if row_frames:
                rows.append(row_frames)

        return rows

    @classmethod
    def clear_cache(cls) -> None:
        cls._sprite_cache.clear()
        cls._flash_cache.clear()
        cls._ko_cache.clear()