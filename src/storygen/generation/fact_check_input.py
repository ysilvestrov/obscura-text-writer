"""What the fact check compares in a scene: its own facts and the facts of the book before it (FACT-CHECK-S04).

Reads only a context view: no dependency is recorded and nothing is written. A quote counts while it is verbatim in the
current prose of the scene it names. «Передавати далі» does not act here: a record hidden from later requests is still a fact
of the book."""
import hashlib
import json
from dataclasses import dataclass
from typing import Literal

from ..memory.journal import MemoryEvent
from ..memory.projection import candidate_events
from ..memory.series_start import SERIES_START_KIND
from ..storage.context_view import memo
from ..storage.fact_check import version_key
from ..storage.memory_facts import SceneFacts, scene_facts

SERIES_START = 'series_start'
NO_MEMORY, QUOTE_LOST = 'no_memory', 'quote_lost'


@dataclass(frozen=True)
class CheckRecord:
    key: str  # version_key
    claim_id: str
    text: str
    quote: str  # empty unless it is verbatim where the record says
    source: str  # a scene id or SERIES_START
    state: Literal['quoted', 'author', 'series', 'quote_lost']


@dataclass(frozen=True)
class SceneInput:
    scene_id: str
    own: tuple[CheckRecord, ...]
    past: tuple[CheckRecord, ...]
    prior: dict[str, str]  # own key -> key of the earlier text of the same claim
    reasons: tuple[str, ...]  # why the check of the scene cannot be complete
    stale_facts: int
    scenes_without_facts: int
    series_start: bool


def prose_text(view, scene_id: str) -> str:
    """Current prose of an active scene; empty without one."""
    def read():
        try:
            prose_id = view.peek_scene(scene_id).heads.get('prose')
            ref = view.peek_version(prose_id) if prose_id else None
        except KeyError:
            return ''
        return view.read_blob(ref.relative_path, ref.sha256).decode('utf-8') if ref else ''
    return memo(view, ('fact_check_prose', scene_id), read)


def _record(view, event: MemoryEvent) -> CheckRecord | None:
    """The record as any later scene sees it; None when its source is gone from the book."""
    def build():
        try:
            ref = view.peek_version(event.evidence_version_id or event.source_version_id)
        except KeyError:
            try:
                ref = view.peek_version(event.source_version_id)
            except KeyError:
                return None
        key = version_key(event.claim_id, event.text)
        if ref.kind == SERIES_START_KIND:
            return CheckRecord(key, event.claim_id, event.text, event.quote or '', SERIES_START, 'series')
        if event.quote is None:
            return CheckRecord(key, event.claim_id, event.text, '', ref.scene_id, 'author')
        held = event.quote in prose_text(view, ref.scene_id)
        return CheckRecord(key, event.claim_id, event.text, event.quote if held else '', ref.scene_id, 'quoted' if held else 'quote_lost')
    return memo(view, ('fact_check_record', event.event_id, event.claim_id, event.text, event.quote,
                       event.evidence_version_id or event.source_version_id), build)


def _layer(view, scene) -> SceneFacts:
    return memo(view, ('fact_check_layer', scene.id), lambda: scene_facts(view, scene))


def _layer_records(view, scene) -> list[CheckRecord]:
    return memo(view, ('fact_check_layer_records', scene.id), lambda: [
        CheckRecord(version_key(e.claim_id, e.text), e.claim_id, e.text, e.quote, scene.id, 'quoted') for e in _layer(view, scene).events])


def _journal(view, memory_id: str):
    from ..memory.previous import PreviousMemory, read_previous_journal
    return read_previous_journal(view, PreviousMemory(memory_id), peek=True)


def _events(view, memory_id: str | None, journal) -> dict[str, MemoryEvent]:
    """`candidate_events` of a version, replayed once per view."""
    return memo(view, ('fact_check_events', memory_id), lambda: candidate_events(journal)) if memory_id else candidate_events(journal)


def has_input(view, scene) -> bool:
    """Scenes the check reads: finished prose, not a flashback, not a world bible."""
    from ..memory.story_time import is_flashback
    from .memory_build import finished_prose
    return not view.peek_story(scene.story_id).series_bible and not is_flashback(scene) and finished_prose(view, scene)


def _lineage(view, scene) -> list:
    from ..book.lineage import previous_scenes
    return previous_scenes(view.peek_story(scene.story_id), view.peek_scenes(scene.story_id), scene)


def layer_gaps(view, scenes) -> tuple[int, int]:
    """(scenes without a layer, scenes with a layer of an older prose) among those that may have one."""
    story, without, stale = view.story, 0, 0
    for scene in scenes:
        if has_input(view, scene):
            if scene.id not in story.memory_facts_heads:
                without += 1
            elif not _layer(view, scene).fresh:
                stale += 1
    return without, stale


def _past_journal(view, scene):
    """(journal before the scene, its version id) when the memory of the scene and before it is valid; None otherwise."""
    from ..memory.previous import previous_memory
    from ..memory.reuse import memory_for_update
    from .memory_build import _memory_valid
    memory_id = scene.heads.get('memory')
    try:
        # A memory the author or the auditor confirmed after an edit keeps its stored mark; its links say it is valid.
        if not memory_id or not (_memory_valid(view, memory_id, scene) or not view.is_stale(memory_id)):
            return None
        past, _, _ = memory_for_update(view, scene.id)
        return past, previous_memory(view, scene, peek=True).memory_id
    except (ValueError, KeyError, OSError):  # MemoryApprovalRequired and MergeRequired too
        return None


def scene_input(view, scene) -> SceneInput | None:
    """None for a flashback, a scene of a world bible and a scene without finished prose."""
    if not has_input(view, scene):
        return None
    lineage = _lineage(view, scene)
    without, stale = layer_gaps(view, [*lineage, scene])
    found = _past_journal(view, scene)
    try:
        after = None if found is None else _events(view, scene.heads['memory'], _journal(view, scene.heads['memory']))
    except (ValueError, KeyError, OSError):
        after = None
    if after is None:
        return SceneInput(scene.id, (), (), {}, (NO_MEMORY,), stale, without, False)
    past_journal, past_id = found
    before = _events(view, past_id, past_journal)
    prose, own, prior, lost = prose_text(view, scene.id), {}, {}, False
    for claim, event in after.items():
        if (claim in before and before[claim].text == event.text) or event.quote is None or _source_scene(view, event) != scene.id:
            continue
        if event.quote not in prose:
            lost = True
            continue
        key = version_key(claim, event.text)
        own[key] = CheckRecord(key, claim, event.text, event.quote, scene.id, 'quoted')
        if claim in before:
            prior[key] = version_key(claim, before[claim].text)
    own.update((record.key, record) for record in _layer_records(view, scene) if record.claim_id not in after)
    past = [record for event in before.values() if (record := _record(view, event))]
    known = set(before)
    for item in lineage:
        for record in _layer_records(view, item):
            if record.claim_id not in known:
                known.add(record.claim_id)
                past.append(record)
    return SceneInput(scene.id, tuple(own.values()), tuple(past), prior, (QUOTE_LOST,) if lost else (), stale, without,
                      any(record.source == SERIES_START for record in past))


def _source_scene(view, event) -> str | None:
    try:
        return view.peek_version(event.source_version_id).scene_id
    except KeyError:
        return None


def story_inputs(view, scenes=None) -> dict[str, SceneInput]:
    """Inputs of the scenes (all of the book by default) in book order; scenes the check does not read are left out."""
    found = ((scene.id, scene_input(view, scene)) for scene in (view.peek_scenes(view.story.id) if scenes is None else scenes))
    return {id: item for id, item in found if item is not None}


def coverage_warning(view, inputs: dict[str, SceneInput]) -> dict:
    """What the checked scenes and everything before them lack, each scene counted once."""
    scenes = {}
    for id in inputs:
        scene = view.peek_scene(id)
        scenes.update({s.id: s for s in [*_lineage(view, scene), scene]})
    without, stale = layer_gaps(view, scenes.values())
    return {'scenes_without_facts': without, 'stale_facts': stale, 'series_start': any(i.series_start for i in inputs.values())}


def records_sha(item: SceneInput) -> str:
    """Keys, sources and quotes of both sides and what is missing: what a check of the scene was made from."""
    rows = [[[[r.key, r.source, r.quote] for r in side] for side in (item.own, item.past)], list(item.reasons)]
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode('utf-8')).hexdigest()
