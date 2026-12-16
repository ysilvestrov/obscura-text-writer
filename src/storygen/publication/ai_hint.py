"""R16-META-S05: a hint for the card's AI involvement from the provenance of each scene's prose head.

The hint is only shown to the author; it is never written to the card."""
from collections import Counter
from typing import Callable, Literal

from ..domain import VersionRef
from ..publication_models import AiInvolvement

HintReason = Literal['no_prose', 'imported_or_unknown', 'all_manual', 'all_generated', 'mixed']

# The walk follows at most this many parent links from the head.
MAX_STEPS = 50

# A read failure in storage (missing row or file, unparsable payload, StorageCorruption) — the hint degrades, the card
# read does not fail. pydantic's ValidationError and StorageCorruption are both ValueError.
READ_FAILURES = (KeyError, ValueError, OSError)
UNKNOWN_HINT = {'value': 'unknown', 'reason': 'imported_or_unknown', 'scenes': {}}


def walk_chain(head: VersionRef, lookup: Callable[[str], VersionRef]) -> list[VersionRef] | None:
    """The head and its author_lineage parents, newest first; None for a cycle, a missing or broken parent, or a chain
    longer than MAX_STEPS links."""
    chain = [head]
    seen = {head.id}
    while chain[-1].author_lineage is not None:
        if len(chain) > MAX_STEPS:
            return None
        parent_id = chain[-1].author_lineage.parent_version_id
        if parent_id in seen:
            return None
        try:
            parent = lookup(parent_id)
        except READ_FAILURES:
            return None
        seen.add(parent_id)
        chain.append(parent)
    return chain


def _model(version: VersionRef) -> bool:
    # Obscura stages carry source_run_id; chat text through MCP carries external_origin, even without a model name;
    # the edit stage ('edited') is always model output.
    return version.kind == 'edited' or version.source_run_id is not None or version.external_origin is not None


def classify_chain(chain: list[VersionRef]) -> AiInvolvement:
    """One scene from its chain, head first and oldest last."""
    if any(v.manuscript_import is not None for v in chain):
        return 'unknown'
    models = [v for v in chain if _model(v)]
    if not models:
        return 'manual'
    head = chain[0]
    if _model(chain[-1]) and head.sha256 == models[0].sha256 and all(v.ghost_rewrite is None for v in chain):
        return 'generated'
    return 'assisted'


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


def _scene_value(repo, head_id: str) -> AiInvolvement:
    try:
        head = repo.get_version(head_id)
    except READ_FAILURES:
        return 'unknown'
    chain = walk_chain(head, repo.get_version)
    return 'unknown' if chain is None else classify_chain(chain)


def ai_involvement_hint(repo, story_id: str) -> dict:
    """Prose heads of active scenes only: no plan, idea or text blob is read."""
    values: list[AiInvolvement] = [_scene_value(repo, scene.heads['prose'])
        for scene in repo.list_scenes(story_id) if scene.heads.get('prose')]
    value, reason = aggregate(values)
    return {'value': value, 'reason': reason, 'scenes': dict(Counter(values))}
