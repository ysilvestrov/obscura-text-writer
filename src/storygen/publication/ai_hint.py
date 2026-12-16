"""R16-META-S05: a hint for the card's AI involvement from each scene's prose head and the scene's drafts.

The hint is only shown to the author; it is never written to the card."""
from collections import Counter, defaultdict
from typing import Iterable, Literal

from ..domain import VersionRef
from ..publication_models import AiInvolvement

HintReason = Literal['no_prose', 'imported_or_unknown', 'all_manual', 'all_generated', 'mixed']

# A read failure in storage (missing row or file, unparsable payload, StorageCorruption) — the hint degrades, the card
# read does not fail. pydantic's ValidationError and StorageCorruption are both ValueError.
READ_FAILURES = (KeyError, ValueError, OSError)
UNKNOWN_HINT = {'value': 'unknown', 'reason': 'imported_or_unknown', 'scenes': {}}

PROSE_KINDS = frozenset({'manual', 'edited'})


def is_model_draft(draft: VersionRef) -> bool:
    """Obscura stages carry source_run_id; chat text through MCP carries external_origin, even without a model name."""
    return draft.source_run_id is not None or draft.external_origin is not None


def _draft_value(draft: VersionRef, author: AiInvolvement) -> AiInvolvement:
    """What the draft a prose head came from says: Ghost Mode is an author rewrite of a model draft."""
    if draft.ghost_rewrite is not None:
        return 'assisted'
    return 'generated' if is_model_draft(draft) else author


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


def _same_text(head: VersionRef, drafts: list[VersionRef]) -> VersionRef | None:
    """The draft whose text the manual head kept as is; a model draft without Ghost Mode wins, then Ghost Mode, then
    the author's own (an author draft restored from a model draft has the model's sha)."""
    same = [d for d in drafts if d.sha256 == head.sha256]
    order = ([d for d in same if d.ghost_rewrite is None and is_model_draft(d)], [d for d in same if d.ghost_rewrite],
             same)
    return next((_newest(group) for group in order if group), None)


def classify_scene(head: VersionRef, versions: list[VersionRef]) -> AiInvolvement:
    """One scene from its prose head and all of the scene's versions (drafts and prose)."""
    if head.manuscript_import is not None or any(v.manuscript_import is not None for v in versions if v.kind in PROSE_KINDS):
        return 'unknown'
    drafts = [v for v in versions if v.kind == 'draft']
    if head.kind == 'edited':
        # The edit stage is always a model: the author's own text under it makes the scene assisted, not manual.
        source = _edited_source(head, drafts)
        return 'assisted' if source is None else _draft_value(source, 'assisted')
    if head.kind != 'manual':
        raise ValueError(f'prose head of kind {head.kind}')
    kept = _same_text(head, drafts)
    if kept is not None:
        return _draft_value(kept, 'manual')
    # The author's own text over a model: any model draft or any Obscura edit of the scene's prose.
    touched = any(is_model_draft(d) for d in drafts) or any(v.kind == 'edited' for v in versions)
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
