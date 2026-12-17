"""R16-META-S05: a hint for the card's AI involvement from each scene's prose head and the scene's drafts.

The hint is only shown to the author; it is never written to the card."""
from collections import Counter, defaultdict
from typing import Iterable, Literal

from ..domain import VersionRef
from ..publication_models import AiInvolvement
from ..storage.outline import is_outline

HintReason = Literal['no_prose', 'imported_or_unknown', 'all_manual', 'all_generated', 'mixed', 'ai_with_author_edits',
                     'author_with_ai_edits']

# A read failure in storage (missing row or file, unparsable payload, StorageCorruption) — the hint degrades, the card
# read does not fail. pydantic's ValidationError and StorageCorruption are both ValueError.
READ_FAILURES = (KeyError, ValueError, OSError)
UNKNOWN_HINT = {'value': 'unknown', 'reason': 'imported_or_unknown', 'scenes': {}}

PROSE_KINDS = frozenset({'manual', 'edited'})


def is_model_draft(draft: VersionRef) -> bool:
    """Obscura stages carry source_run_id; chat text through MCP carries external_origin, even without a model name."""
    return draft.source_run_id is not None or draft.external_origin is not None


def _model_drafts(versions: list[VersionRef]) -> frozenset[str]:
    """Ids of the scene's drafts that hold a model's prose: a model-origin draft whose sha256 equals no earlier
    author-made version (manual prose or an author draft) is the model's; one that does is a copy of the author's text
    (the editor loop's initial draft) and counts as an author draft. Earlier is the smaller created_at, on a tie the
    earlier position in storage order (`versions` comes in rowid order). An outline is AI involvement but not the
    model's prose, and a Ghost Mode rewrite is the author's text; neither is in the set (storage/outline.py::_model_prose)."""
    order = {v.id: (v.created_at, i) for i, v in enumerate(versions)}
    author = [v for v in versions if v.kind == 'manual' or (v.kind == 'draft' and not is_model_draft(v))]
    return frozenset(d.id for d in versions if d.kind == 'draft' and is_model_draft(d) and not is_outline(d)
                     and d.ghost_rewrite is None and not any(a.sha256 == d.sha256 and order[a.id] < order[d.id] for a in author))


def _ghost_value(draft: VersionRef, by_id: dict[str, VersionRef], models: frozenset[str]) -> AiInvolvement:
    """A Ghost Mode rewrite is the author's rewrite of its source draft: of the model's prose → the model's text with
    the author's edits; of an outline or the author's own draft → the author's text with AI involvement. A source no
    longer in the scene cannot be checked; Ghost Mode starts from model drafts, so it counts as the model's."""
    seen: set[str] = set()
    while draft.ghost_rewrite is not None and draft.id not in seen:
        seen.add(draft.id)
        source = by_id.get(draft.ghost_rewrite.source_draft_id)
        if source is None:
            return 'ai_edited'
        draft = source
    return 'ai_edited' if draft.id in models else 'assisted'


def _draft_value(draft: VersionRef, author: AiInvolvement, models: frozenset[str],
                 by_id: dict[str, VersionRef]) -> AiInvolvement:
    """What the draft a prose head came from says."""
    if draft.ghost_rewrite is not None:
        return _ghost_value(draft, by_id, models)
    return 'generated' if draft.id in models else author


def _newest(drafts: Iterable[VersionRef]) -> VersionRef | None:
    """The latest by created_at; on a tie the later one in storage order (drafts come in rowid order)."""
    ordered = sorted(drafts, key=lambda d: d.created_at)
    return ordered[-1] if ordered else None


def _edited_source(head: VersionRef, drafts: list[VersionRef]) -> VersionRef | None:
    """The draft the Obscura editor worked on: named in the head's input_refs, else the newest one created before it."""
    named = [d for d in drafts if d.id in head.input_refs]
    if named:
        return _newest(named)
    return _newest(d for d in drafts if d.created_at < head.created_at)


def _same_text(head: VersionRef, drafts: list[VersionRef], models: frozenset[str]) -> VersionRef | None:
    """The draft whose text the manual head kept as is; a model draft without Ghost Mode wins, then Ghost Mode, then
    the author's own (an author draft restored from a model draft has the model's sha)."""
    same = [d for d in drafts if d.sha256 == head.sha256]
    order = ([d for d in same if d.ghost_rewrite is None and d.id in models], [d for d in same if d.ghost_rewrite],
             same)
    return next((_newest(group) for group in order if group), None)


def classify_scene(head: VersionRef, versions: list[VersionRef]) -> AiInvolvement:
    """One scene from its prose head and all of the scene's versions (drafts and prose)."""
    if head.manuscript_import is not None or any(v.manuscript_import is not None for v in versions if v.kind in PROSE_KINDS):
        return 'unknown'
    drafts = [v for v in versions if v.kind == 'draft']
    models = _model_drafts(versions)
    by_id = {d.id: d for d in drafts}
    if head.kind == 'edited':
        # The edit stage is always a model: the author's own text under it makes the scene assisted, not manual.
        source = _edited_source(head, drafts)
        return 'assisted' if source is None else _draft_value(source, 'assisted', models, by_id)
    if head.kind != 'manual':
        raise ValueError(f'prose head of kind {head.kind}')
    kept = _same_text(head, drafts, models)
    if kept is not None:
        return _draft_value(kept, 'manual', models, by_id)
    # The author changed the text over the model's prose: the model's text with the author's edits. Without it, a model
    # outline or an Obscura edit of the scene's prose makes it the author's text with AI involvement.
    if models:
        return 'ai_edited'
    touched = any(is_outline(d) and is_model_draft(d) for d in drafts) or any(v.kind == 'edited' for v in versions)
    return 'assisted' if touched else 'manual'


def aggregate(values: list[AiInvolvement]) -> tuple[AiInvolvement, HintReason]:
    """The book from its classified scenes (scenes without prose are not passed)."""
    present = set(values)
    if not present:
        return 'unknown', 'no_prose'
    if 'unknown' in present:
        return 'unknown', 'imported_or_unknown'
    if present == {'manual'}:
        return 'manual', 'all_manual'
    if present == {'generated'}:
        return 'generated', 'all_generated'
    # The model's text, some of it with the author's edits; the author's text edited by AI; anything else is mixed.
    if present <= {'ai_edited', 'generated'}:
        return 'ai_edited', 'ai_with_author_edits'
    if present == {'assisted'}:
        return 'assisted', 'author_with_ai_edits'
    return 'assisted', 'mixed'


def _scene_value(view, head_id: str, versions: list[VersionRef]) -> AiInvolvement:
    try:
        return classify_scene(view.versions[head_id], versions)
    except READ_FAILURES:
        return 'unknown'


def ai_involvement_hint(repo, story_id: str) -> dict:
    """Prose heads of active scenes and the scenes' version metadata from one snapshot: no plan, idea or text blob is
    read."""
    view = repo.context_view(story_id)
    by_scene: dict[str, list[VersionRef]] = defaultdict(list)
    for version in view.versions.values():
        by_scene[version.scene_id].append(version)
    values: list[AiInvolvement] = []
    for scene in view.list_scenes(story_id):
        head_id = view.effective_scene(scene.id).heads.get('prose')
        if head_id:
            values.append(_scene_value(view, head_id, by_scene[scene.id]))
    value, reason = aggregate(values)
    return {'value': value, 'reason': reason, 'scenes': dict(Counter(values))}
