"""SCENE-OUTLINE §4.1: in a scene written from an outline the editor only fixes errors."""
from ..domain import Scene
from ..providers.models import RoleSettings

OUTLINE_ERRORS_ONLY_WARNING = 'Сцену пишуть із конспекту: Стиліст лише виправляє помилки, власний промпт редактури не застосовано'


def editor_settings_for(scene: Scene | None, settings: RoleSettings) -> RoleSettings:
    """Errors-only (`diff` with the built-in `rewrite_editor` prompt) for an outline-mode scene; otherwise `settings` as is."""
    if scene is None or not scene.outline_mode:
        return settings
    if settings.edit_mode == 'diff' and settings.prompt_version_id is None:
        return settings
    return settings.model_copy(update={'edit_mode': 'diff', 'prompt_version_id': None})
