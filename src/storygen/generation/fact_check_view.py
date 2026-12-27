"""What the author sees of the fact check: the state of a scene and its shown findings (FACT-CHECK-S04). No model is called."""
import hashlib
import json

from ..factcheck.judging import paragraph
from ..factcheck.models import FactFinding
from ..storage import fact_check as rows
from .fact_check_input import SERIES_START, CheckRecord, coverage_warning, find_fact, has_input, layer_gaps, prose_text, records_sha, scene_input


def text_sha(text: str | None) -> str:
    return hashlib.sha256((text or '').encode('utf-8')).hexdigest()


def source_paragraph(view, source: str, quote: str) -> str | None:
    """The paragraph of the earlier fact in the current prose of its scene; None when there is none to show."""
    return None if source == SERIES_START else paragraph(prose_text(view, source), quote)


def judged_sha(prose: str | None, slots=()) -> str:
    """What the judge read of the scene: its prose and, FACT-CHECK-S13, which constant fields the two facts were shown as.
    A decision about a field made before the fields had labels does not match; a renamed card changes nothing."""
    return text_sha(json.dumps([prose or '', *slots], ensure_ascii=False)) if any(slots) else text_sha(prose)


def judge_valid(view, finding: FactFinding, slots=()) -> bool:
    """The decision holds while the prose of the scene and the paragraph of the source are the ones it read. `slots` are the
    fields of the scene fact and the book fact."""
    judge = finding.judge
    return (judge is not None and judge.scene_prose_sha == judged_sha(prose_text(view, finding.scene_id), slots)
            and judge.source_paragraph_sha == text_sha(source_paragraph(view, finding.source, finding.book.quote)))


def is_pending(view, finding: FactFinding, threshold: int, slots=()) -> bool:
    return finding.confidence < threshold and not judge_valid(view, finding, slots)


def _shown(view, finding, threshold, slots) -> bool:
    return finding.confidence >= threshold or not judge_valid(view, finding, slots) or finding.judge.decision == 'keep'


def _current(item, findings: dict[str, FactFinding]) -> dict[str, tuple[FactFinding, CheckRecord, CheckRecord]]:
    """key -> (finding, its scene fact, its book fact): those whose two facts are in the input of the scene."""
    found = {key: (finding, find_fact(item.own, finding.own), find_fact(item.past, finding.book, finding.source)) for key, finding in findings.items()}
    return {key: row for key, row in found.items() if row[1] is not None and row[2] is not None}


def _side(side, record: CheckRecord) -> dict:
    return {**side.model_dump(), 'slot_name': record.slot, 'slot_owner': record.owner}


def _row(view, key, finding, own, book, threshold) -> dict:
    slots = (own.slot, book.slot)
    judge = finding.judge if judge_valid(view, finding, slots) else None
    return {'key': key, 'own': _side(finding.own, own), 'source': finding.source, 'book': {**_side(finding.book, book), 'state': book.state},
            'confidence': finding.confidence, 'explanation': finding.explanation, 'pending': is_pending(view, finding, threshold, slots),
            'judge': {'decision': judge.decision, 'reason': judge.reason} if judge else None, 'dismissed_at': finding.dismissed_at}


def _state(view, scene, coverage, findings, threshold) -> dict:
    result = {'state': 'unchecked', 'reasons': [], 'findings': [], 'dismissed': [], 'checked_at': coverage.at if coverage else None}
    item = scene_input(view, scene) if coverage else None
    if item is None:
        return result
    result['state'] = coverage.state if records_sha(item) == coverage.records_sha else 'stale'
    result['reasons'] = list(coverage.reasons)
    for key, (finding, own, book) in _current(item, {k: findings[k] for k in coverage.finding_keys if k in findings}).items():
        row = _row(view, key, finding, own, book, threshold)
        if finding.dismissed_at:
            result['dismissed'].append(row)
        elif _shown(view, finding, threshold, (own.slot, book.slot)):
            result['findings'].append(row)
    return result


def scene_state(repo, view, scene_id: str) -> dict:
    scene, threshold = view.peek_scene(scene_id), view.peek_story(view.story.id).fact_threshold
    coverage = rows.load_coverage(repo, scene.story_id, scene_id).get(scene_id)
    findings = rows.load_findings(repo, scene.story_id, coverage.finding_keys) if coverage else {}
    item = scene_input(view, scene)
    return {**_state(view, scene, coverage, findings, threshold), 'threshold': threshold,
            'warning': coverage_warning(view, {scene_id: item} if item else {})}


def story_state(repo, view) -> dict:
    """Every scene the check reads, in book order; the input is built only for scenes that were checked."""
    story = view.peek_story(view.story.id)
    coverage, findings = rows.load_coverage(repo, story.id), rows.load_findings(repo, story.id)
    scenes, read = [], []
    for scene in view.peek_scenes(story.id):
        if not has_input(view, scene):
            continue
        found = _state(view, scene, coverage.get(scene.id), findings, story.fact_threshold)
        scenes.append({'scene_id': scene.id, 'state': found['state'], 'findings': len(found['findings'])})
        read.append(scene)
    total, without, stale = layer_gaps(view, read)
    # The warning of the whole book, without the inputs of its unchecked scenes: a start snapshot heads the first scene.
    warning = {'scenes': total, 'scenes_without_facts': without, 'stale_facts': stale, 'series_start': bool(story.series_start_version_id)}
    return {'scenes': scenes, 'warning': warning, 'threshold': story.fact_threshold}
