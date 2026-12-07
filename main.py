import sys
import pygame
from settings import COLORS, CONTROLS, FPS, SCREEN_HEIGHT, SCREEN_WIDTH, TITLE
from engine.scene_manager import BaseScene, SceneManager
from scenes.prep_scene import PrepScene


class TitleScene(BaseScene):
    def __init__(self, manager: SceneManager) -> None:
        super().__init__(manager)
        self.title_font = pygame.font.Font(None, 72)
        self.body_font = pygame.font.Font(None, 32)

    def handle_events(self, events: list[pygame.event.Event]) -> None:
        for event in events:
            if event.type == pygame.KEYDOWN and event.key in CONTROLS["confirm"]:
                self.manager.switch(PrepScene(self.manager))

    def draw(self, surface: pygame.Surface) -> None:
        surface.fill(COLORS["bg_dark"])

        title_surf = self.title_font.render(TITLE, True, COLORS["gold"])
        title_rect = title_surf.get_rect(center=(SCREEN_WIDTH // 2, SCREEN_HEIGHT // 2 - 60))
        surface.blit(title_surf, title_rect)

        prompt_surf = self.body_font.render("Press ENTER or SPACE to Prepare Expedition", True, COLORS["text_light"])
        prompt_rect = prompt_surf.get_rect(center=(SCREEN_WIDTH // 2, SCREEN_HEIGHT // 2 + 20))
        surface.blit(prompt_surf, prompt_rect)


def main() -> None:
    pygame.init()
    screen = pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT))
    pygame.display.set_caption(TITLE)
    clock = pygame.time.Clock()

    scene_manager = SceneManager()
    scene_manager.push(TitleScene(scene_manager))

    running = True
    while running:
        dt = min(clock.tick(FPS) / 1000.0, 0.05)

        events = pygame.event.get()
        for event in events:
            if event.type == pygame.QUIT:
                running = False

        scene_manager.handle_events(events)
        scene_manager.update(dt)
        scene_manager.draw(screen)

        pygame.display.flip()

    pygame.quit()
    sys.exit()


if __name__ == "__main__":
    main()