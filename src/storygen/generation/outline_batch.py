"""SCENE-OUTLINE §4.2: what a whole-scene or rest-of-book run does with a scene written from an outline."""
from typing import Literal

from ..storage.outline import is_outline

OUTLINE_BATCH_STOP = 'Напишіть сцену в Ghost Mode з конспекту'
AUTHOR_TEXT_STALE_STOP = 'Текст автора застарів після змін попередніх сцен — перегляньте й збережіть його'
STOP_MESSAGES = {'stop_outline': OUTLINE_BATCH_STOP, 'stop_stale': AUTHOR_TEXT_STALE_STOP}

Decision = Literal['run', 'skip', 'stop_outline', 'stop_stale']


def batch_decision(repo, scene) -> Decision:
    """Checked before the scene's first task: an unwritten outline or stale author text stops the run; author text in
    outline mode skips the brief and the draft (the edit is errors-only on its own, §4.1). The author text is the draft
    head, the text the edit reads."""
    draft_id = scene.heads.get('draft')
    head = repo.get_version(draft_id) if draft_id else None
    if head is not None and is_outline(head):
        return 'stop_outline'
    if not scene.outline_mode:
        return 'run'
    if head is None or head.stale:
        return 'stop_stale'
    return 'skip'
