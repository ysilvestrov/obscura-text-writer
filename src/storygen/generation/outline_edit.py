"""SCENE-OUTLINE §4.1 / STYLIST-MODE §2: in an errors-only scene the editor only fixes errors.

Errors-only comes from the scene's effective Stylist mode: an outline-mode scene, or the author's «Тільки помилки»
(set on its own after a Ghost Mode rewrite)."""
from ..domain import Scene
from ..providers.models import RoleSettings
from ..storage.stylist_mode import effective_stylist_mode

OUTLINE_ERRORS_ONLY_WARNING = 'Сцену пишуть із конспекту: Стиліст лише виправляє помилки, власний промпт редактури не застосовано'
STYLIST_ERRORS_ONLY_WARNING = 'Режим Стиліста «Тільки помилки»: Стиліст лише виправляє помилки, власний промпт редактури не застосовано'


def errors_only_warning(scene: Scene | None) -> str | None:
    """The note an edit context carries, naming why the Stylist only fixes errors; None for a «Стиль і помилки» scene."""
    if scene is None or effective_stylist_mode(scene) != 'errors':
        return None
    return OUTLINE_ERRORS_ONLY_WARNING if scene.outline_mode else STYLIST_ERRORS_ONLY_WARNING


def editor_settings_for(scene: Scene | None, settings: RoleSettings) -> RoleSettings:
    """Errors-only (`diff` with the built-in `rewrite_editor` prompt) for an errors-only scene; otherwise `settings` as is."""
    if scene is None or effective_stylist_mode(scene) != 'errors':
        return settings
    if settings.edit_mode == 'diff' and settings.prompt_version_id is None:
        return settings
    return settings.model_copy(update={'edit_mode': 'diff', 'prompt_version_id': None})
