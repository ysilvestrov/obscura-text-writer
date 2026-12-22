"""What the literary editor reads (LITERARY-EDITOR): the working text of a scene and why a scene is not reviewed."""
from dataclasses import dataclass
from typing import Literal

from ..storage.outline import is_outline

OUTLINE = 'Чинна чернетка — конспект'
NO_TEXT = 'Сцена не має тексту'
PENDING = 'Спершу вирішіть пропозицію правок цієї сцени'

Head = Literal['draft', 'prose']


@dataclass(frozen=True)
class WorkingText:
    scene_id: str
    number: int  # 1-based, as in the interface
    title: str
    head: Head
    version_id: str
    content_format: str
    source: str


def _heads(view, scene) -> dict[Head, object]:
    refs = {head: view.get_version(scene.heads[head]) for head in ('draft', 'prose') if scene.heads.get(head)}
    return {head: ref for head, ref in refs.items() if ref.complete}


def _chosen(refs, source: Head | None) -> Head | None:
    """The head the author chose, else the later one; the prose on a tie."""
    if source is not None:
        return source if source in refs else None
    return max(refs, key=lambda head: (refs[head].created_at, head == 'prose')) if refs else None


def working_text(view, scene, source: Head | None = None) -> WorkingText | None:
    """A scene whose current draft is an outline gives its prose; None without a text to read."""
    refs = _heads(view, scene)
    head = _chosen(refs, source)
    if head == 'draft' and is_outline(refs[head]):
        head = 'prose' if source is None and 'prose' in refs else None
    if head is None:
        return None
    ref = refs[head]
    return WorkingText(scene.id, scene.position + 1, scene.title, head, ref.id, ref.content_format, view.read_text(ref.id))


def skip_reason(repo, view, scene, source: Head | None = None) -> str | None:
    """Why the scene cannot be reviewed, or None."""
    refs = _heads(view, scene)
    head = _chosen(refs, source)
    if head is None:
        return NO_TEXT
    if head == 'draft' and is_outline(refs[head]):
        return OUTLINE
    return PENDING if _has_live_proposal(repo, scene) else None


def _has_live_proposal(repo, scene) -> bool:
    """A proposal awaits the author while the heads it was made from stand: a new draft would make it unusable."""
    def stands(context, head):
        target = context.get('target_cas') or {}
        return (target.get('version_id'), target.get('head_revision')) == (scene.heads.get(head), scene.head_revisions.get(head, 0))

    for key in ('editor_import', 'copyedit_proposal', 'rewrite_proposal'):
        for attempt in repo.list_attempts(scene.story_id, scene_id=scene.id, context_key=key):
            if attempt.state != 'needs_review':
                continue
            context = attempt.context
            if key == 'editor_import' or key == 'rewrite_proposal' and stands(context, 'draft'):
                return True
            if key == 'copyedit_proposal' and context[key].get('draft_id') == scene.heads.get('draft') and stands(context, 'prose'):
                return True
    return False
