"""SCENE-OUTLINE: the outline draft and the outline mode of a scene (spec docs/superpowers/specs/2026-12/2026-12-01-scene-outline-design.md)."""
from typing import Literal

from ..domain import Scene, VersionRef

OUTLINE_NOT_PROSE = 'Конспект не редагують — напишіть сцену в Ghost Mode'

HeadPath = Literal['stage', 'manual', 'comments', 'docx', 'accept', 'rewrite', 'unmark']


def is_outline(ref: VersionRef) -> bool:
    return ref.kind == 'draft' and ref.draft_form == 'outline'


def _model_prose(ref: VersionRef) -> bool:
    """A draft a model wrote: a chat draft, or a stage result the author did not write over."""
    if is_outline(ref):
        return False
    return ref.external_origin is not None or (ref.source_run_id is not None and ref.author_lineage is None and ref.ghost_rewrite is None)


def outline_mode_after(scene: Scene, new_head: VersionRef, path: HeadPath) -> bool:
    """The outline mode of `scene` once `new_head` becomes its draft head along `path` (spec §1.2).

    An outline turns the mode on; model prose entering the scene turns it off; author text keeps it."""
    if is_outline(new_head):
        return True
    if path in {'rewrite', 'stage'}:  # a stage result that is not an outline is always the model's prose
        return False
    if path in {'manual', 'accept'} and _model_prose(new_head):
        return False
    return scene.outline_mode
