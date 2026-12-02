"""SCENE-OUTLINE §4.2: what a whole-scene or rest-of-book run does with a scene written from an outline."""
from typing import Literal

from ..storage.outline import is_outline

OUTLINE_BATCH_STOP = 'Напишіть сцену в Ghost Mode з конспекту'
# Saving the same text creates no version and leaves it stale. The Store edition has no acceptance in the history, so
# the advice names the changed save first.
AUTHOR_TEXT_STALE_STOP = ('Текст автора застарів після змін попередніх сцен — збережіть чернетку зі змінами '
                          'або натисніть в історії сцени «Переглянути й прийняти текст»')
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


def batch_plan(repo, scenes, changed: bool = False) -> list[tuple[object, Decision]]:
    """The decisions a batch run will meet, in scene order, up to and including the first stop (readiness previews).
    The run's own earlier scenes (run, or skip: their edit and memory still write heads) change what later author text
    depends on, so author text after them is predicted stale, as the worker will find it (§4.2)."""
    plan = []
    for scene in scenes:
        decision = batch_decision(repo, scene)
        if decision == 'skip' and changed:
            decision = 'stop_stale'
        plan.append((scene, decision))
        if decision in STOP_MESSAGES:
            break
        changed = True
    return plan
