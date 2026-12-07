import pygame


class BaseScene:
    """Template class that all game scenes inherit from."""

    def __init__(self, manager: "SceneManager") -> None:
        self.manager = manager

    def on_enter(self) -> None:
        """Called when this scene becomes the active scene."""
        pass

    def on_exit(self) -> None:
        """Called when this scene is removed or covered."""
        pass

    def handle_events(self, events: list[pygame.event.Event]) -> None:
        """Process keyboard, mouse, and window events."""
        pass

    def update(self, dt: float) -> None:
        """Update game logic. dt is delta time in seconds."""
        pass

    def draw(self, surface: pygame.Surface) -> None:
        """Render the scene onto the main screen surface."""
        pass


class SceneManager:
    """Manages a stack of active scenes."""

    def __init__(self) -> None:
        self.stack: list[BaseScene] = []

    @property
    def current_scene(self) -> BaseScene | None:
        return self.stack[-1] if self.stack else None

    def push(self, scene: BaseScene) -> None:
        """Pause the current scene and place a new one on top."""
        self.stack.append(scene)
        scene.on_enter()

    def pop(self) -> None:
        """Remove the top scene and return to the one beneath it."""
        if self.stack:
            removed = self.stack.pop()
            removed.on_exit()

    def switch(self, scene: BaseScene) -> None:
        """Replace the current scene completely (e.g., Title -> Overworld)."""
        self.pop()
        self.push(scene)

    def handle_events(self, events: list[pygame.event.Event]) -> None:
        if self.current_scene:
            self.current_scene.handle_events(events)

    def update(self, dt: float) -> None:
        if self.current_scene:
            self.current_scene.update(dt)

    def draw(self, surface: pygame.Surface) -> None:
        if self.current_scene:
            self.current_scene.draw(surface)