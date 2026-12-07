import pygame

# Window & Loop
TITLE = "Octo-CTB Roguelike"
SCREEN_WIDTH = 1280
SCREEN_HEIGHT = 720
FPS = 60

# Grid & Map
TILE_SIZE = 40

# Color Palette (R, G, B)
COLORS = {
    "bg_dark": (20, 22, 30),
    "panel_bg": (34, 38, 52),
    "panel_border": (110, 120, 150),
    "text_light": (240, 242, 248),
    "text_muted": (160, 168, 190),
    "gold": (245, 197, 66),
    "blue": (74, 158, 255),
    "red": (235, 87, 87),
    "green": (78, 204, 120),
    "purple": (168, 100, 245),
    "grass": (46, 92, 62),
    "grass_alt": (41, 84, 56),
}

# Controls
CONTROLS = {
    "up": (pygame.K_w, pygame.K_UP),
    "down": (pygame.K_s, pygame.K_DOWN),
    "left": (pygame.K_a, pygame.K_LEFT),
    "right": (pygame.K_d, pygame.K_RIGHT),
    "confirm": (pygame.K_RETURN, pygame.K_SPACE),
    "cancel": (pygame.K_ESCAPE, pygame.K_BACKSPACE),
}