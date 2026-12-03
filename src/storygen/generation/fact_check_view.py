"""What the author sees of the fact check: the state of a scene and its shown findings (FACT-CHECK-S04). No model is called."""
import hashlib

from ..factcheck.judging import paragraph
from ..factcheck.models import FactFinding
from ..storage import fact_check as rows
from .fact_check_input import SERIES_START, coverage_warning, has_input, layer_gaps, prose_text, records_sha, scene_input


def text_sha(text: str | None) -> str:
    return hashlib.sha256((text or '').encode('utf-8')).hexdigest()


def source_paragraph(view, source: str, quote: str) -> str | None:
    """The paragraph of the earlier fact in the current prose of its scene; None when there is none to show."""
    return None if source == SERIES_START else paragraph(prose_text(view, source), quote)


def judge_valid(view, finding: FactFinding) -> bool:
    """The decision holds while the prose of the scene and the paragraph of the source are the ones it read."""
    judge = finding.judge
    return (judge is not None and judge.scene_prose_sha == text_sha(prose_text(view, finding.scene_id))
            and judge.source_paragraph_sha == text_sha(source_paragraph(view, finding.source, finding.book.quote)))


def is_pending(view, finding: FactFinding, threshold: int) -> bool:
    return finding.confidence < threshold and not judge_valid(view, finding)


def _shown(view, finding, threshold) -> bool:
    return finding.confidence >= threshold or not judge_valid(view, finding) or finding.judge.decision == 'keep'


def _current(item, findings: dict[str, FactFinding]) -> dict[str, tuple[FactFinding, str]]:
    """key -> (finding, state of the book fact): those whose two facts are in the input of the scene."""
    own = {(r.text, r.quote) for r in item.own}
    book = {(r.source, r.text, r.quote): r.state for r in item.past}
    out = {}
    for key, finding in findings.items():
        state = book.get((finding.source, finding.book.text, finding.book.quote))
        if state is not None and (finding.own.text, finding.own.quote) in own:
            out[key] = (finding, state)
    return out


def _row(view, key, finding, state, threshold) -> dict:
    judge = finding.judge if judge_valid(view, finding) else None
    return {'key': key, 'own': finding.own.model_dump(), 'source': finding.source, 'book': {**finding.book.model_dump(), 'state': state},
            'confidence': finding.confidence, 'explanation': finding.explanation, 'pending': is_pending(view, finding, threshold),
            'judge': {'decision': judge.decision, 'reason': judge.reason} if judge else None, 'dismissed_at': finding.dismissed_at}


def _state(view, scene, coverage, findings, threshold) -> dict:
    result = {'state': 'unchecked', 'reasons': [], 'findings': [], 'dismissed': [], 'checked_at': coverage.at if coverage else None}
    item = scene_input(view, scene) if coverage else None
    if item is None:
        return result
    result['state'] = coverage.state if records_sha(item) == coverage.records_sha else 'stale'
    result['reasons'] = list(coverage.reasons)
    for key, (finding, state) in _current(item, {k: findings[k] for k in coverage.finding_keys if k in findings}).items():
        row = _row(view, key, finding, state, threshold)
        if finding.dismissed_at:
            result['dismissed'].append(row)
        elif _shown(view, finding, threshold):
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
