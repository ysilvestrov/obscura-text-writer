"""LITERARY-EDITOR: rows behind the literary editor — dismissed notes, proposals that wait for the author, model limits."""
import json

from ..authoring.comments import Comment, DismissedNote, NoteMark
from ..authoring.literary_notes import find_whole, paragraphs
from ..authoring.repeats import phrase_stands
from .chat_work import write_payload_in_transaction


def kept_dismissals(dismissed: list[DismissedNote], text: str, content_format: str) -> list[DismissedNote]:
    """Dismissed notes whose quote still stands in the text, a repeat up to word endings; the first record of a quote is enough.

    A text the parser cannot map keeps them all: this bookkeeping never refuses a save."""
    unique = {(item.kind, item.key): item for item in reversed(dismissed)}
    if not unique:
        return []
    kept = list(reversed(unique.values()))
    try:
        parts = paragraphs(text, content_format)
    except ValueError:
        return kept
    return [item for item in kept if (phrase_stands if item.kind == 'repeat' else find_whole)(parts, item.quote)]


def new_dismissals(before: list[Comment], after_ids: set[str], fixed: set[str]) -> list[DismissedNote]:
    """The notes of the removed comments; one the author closed as fixed is not dismissed and may be found again."""
    marks: list[NoteMark] = [mark for comment in before if comment.id not in after_ids | fixed for mark in comment.marks]
    return [DismissedNote(kind=mark.kind, key=mark.key, quote=mark.quote, title=mark.title) for mark in marks]


def has_live_proposal(db, scene) -> bool:
    """An editor's import, or a proposal of the Stylist or the writer while the heads it was made from stand."""
    def stands(context, head):
        target = context.get('target_cas') or {}
        return (target.get('version_id'), target.get('head_revision')) == (scene.heads.get(head), scene.head_revisions.get(head, 0))

    for (raw,) in db.execute("SELECT json_extract(payload,'$.context') FROM stage_attempts WHERE scene_id=? "
                             "AND json_extract(payload,'$.state')='needs_review'", (scene.id,)):
        context = json.loads(raw)
        if context.get('editor_import') or context.get('rewrite_proposal') and stands(context, 'draft'):
            return True
        edits = context.get('copyedit_proposal')
        if edits and edits.get('draft_id') == scene.heads.get('draft') and stands(context, 'prose'):
            return True
    return False


def awaits_author(repo, scene) -> bool:
    with repo.db.connection() as db:
        return has_live_proposal(db, scene)


def awaits_import(repo, scene) -> bool:
    """Only the changes of an editor from a DOCX: they wait whatever text the scene gets next."""
    with repo.db.connection() as db:
        return db.execute("SELECT 1 FROM stage_attempts WHERE scene_id=? AND json_extract(payload,'$.state')='needs_review' "
                          "AND json_extract(payload,'$.context.editor_import') IS NOT NULL", (scene.id,)).fetchone() is not None


def save_model_limits(repo, key: str, payload: str) -> None:
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        write_payload_in_transaction(db, key, payload)
