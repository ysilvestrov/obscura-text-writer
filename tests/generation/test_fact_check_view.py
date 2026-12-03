"""FACT-CHECK-S04: the state of a scene and the findings the author sees (neutral texts)."""
import pytest

from storygen.factcheck.models import FactCoverage, FactFinding, FactSide, FindingJudge
from storygen.generation.fact_check_input import records_sha, scene_input
from storygen.generation.fact_check_view import judge_valid, scene_state, source_paragraph, story_state, text_sha
from storygen.generation import stages
from storygen.storage import fact_check as rows
from tests.generation.test_audit_context import auditor
from tests.link_helpers import approve_links
from tests.storage.test_memory_facts_store import MILL, P1, P2, TOM, book, layer, set_prose, world


def checked(tmp_path, *confidences, state='complete', reasons=(), judge=None):
    """A book whose scene 2 has a finding per confidence against «Том — брат Анни» of scene 1's layer."""
    repo, story, s1, s2 = book(tmp_path)
    layer(repo, s1, rows=(TOM, MILL))
    layer(repo, s2, rows=[(f'Анна йде {n}', 'Анна йде до млина.') for n in range(len(confidences))])
    view = repo.context_view(story)
    item = scene_input(view, view.peek_scene(s2.id))
    past = next(r for r in item.past if r.text == TOM[0])
    found = {}
    for record, confidence in zip(item.own, confidences):
        own, side = FactSide(claim_id=record.claim_id, text=record.text, quote=record.quote), FactSide(claim_id=past.claim_id, text=past.text, quote=past.quote)
        key = rows.finding_key(s2.id, own, past.source, side)
        found[key] = FactFinding(story_id=story, scene_id=s2.id, own=own, source=past.source, book=side, confidence=confidence,
                                 explanation='чому', dismissed_at=None, judge=judge, run_id='r', attempt_id='a')
    rows.publish_scene(repo, FactCoverage(
        story_id=story, scene_id=s2.id, input_fingerprint='a' * 64, records_sha=records_sha(item), models={}, prompts={},
        finding_keys=list(found), scenes_without_facts=0, state=state, reasons=list(reasons), run_id='r', at='t'), found)
    return repo, story, repo.get_scene(s1.id), repo.get_scene(s2.id), list(found)


def decide(repo, story, key, decision):
    view = repo.context_view(story)
    finding = rows.load_findings(repo, story)[key]
    judge = FindingJudge(decision=decision, reason='бо', model='m', prompt_id='p', at='t',
                         scene_prose_sha=text_sha(view.read_text(view.peek_scene(finding.scene_id).heads['prose'])),
                         source_paragraph_sha=text_sha(source_paragraph(view, finding.source, finding.book.quote)))
    rows.set_judge(repo, story, {key: judge})


def state(repo, scene):
    return scene_state(repo, repo.context_view(scene.story_id), scene.id)


def keys(found, name='findings'):
    return [row['key'] for row in found[name]]


@pytest.mark.req('FACT-CHECK')
def test_threshold_shows_by_confidence_then_by_the_judge(tmp_path):
    repo, story, s1, s2, (high, drop, keep, none) = checked(tmp_path, 80, 79, 79, 79)
    decide(repo, story, drop, 'drop')
    decide(repo, story, keep, 'keep')
    found = state(repo, s2)
    assert (found['state'], found['threshold'], found['checked_at']) == ('complete', 80, 't')
    assert set(keys(found)) == {high, keep, none}
    assert {row['key']: (row['pending'], row['judge']) for row in found['findings']} == {
        high: (False, None), keep: (False, {'decision': 'keep', 'reason': 'бо'}), none: (True, None)}
    row = next(r for r in found['findings'] if r['key'] == high)
    assert (row['source'], row['book']['state'], row['confidence'], row['explanation']) == (s1.id, 'quoted', 80, 'чому')
    assert story_state(repo, repo.context_view(story))['scenes'] == [
        {'scene_id': s1.id, 'state': 'unchecked', 'findings': 0}, {'scene_id': s2.id, 'state': 'complete', 'findings': 3}]


@pytest.mark.req('FACT-CHECK')
def test_changing_threshold_calls_no_model(tmp_path, monkeypatch):
    repo, story, s1, s2, (a, b) = checked(tmp_path, 60, 40)
    for key in (a, b):
        decide(repo, story, key, 'drop')
    monkeypatch.setattr(stages, 'execute_stage', None)
    assert keys(state(repo, s2)) == []
    repo.update_fact_threshold(story, 50, repo.get_story(story).revision)
    assert keys(state(repo, s2)) == [a]
    repo.update_fact_threshold(story, 40, repo.get_story(story).revision)
    assert keys(state(repo, s2)) == [a, b] and state(repo, s2)['state'] == 'complete'


@pytest.mark.req('FACT-CHECK')
def test_edit_of_prose_hides_finding_and_makes_state_stale(tmp_path):
    repo, story, s1, s2, (key,) = checked(tmp_path, 90)
    assert keys(state(repo, s2)) == [key]
    set_prose(repo, s1, 'Млин стоїть у Фордгемі.')
    found = state(repo, s2)
    assert found['findings'] == [] and found['state'] == 'stale'


@pytest.mark.parametrize('which', ['scene', 'paragraph', 'other'])
@pytest.mark.req('FACT-CHECK')
def test_judge_decision_expires_with_scene_prose_or_paragraph(tmp_path, which):
    repo, story, s1, s2, (key,) = checked(tmp_path, 50)
    decide(repo, story, key, 'drop')
    finding = rows.load_findings(repo, story)[key]
    assert judge_valid(repo.context_view(story), finding) and keys(state(repo, s2)) == []
    scene, text = {'scene': (s2, P2 + ' І далі.'), 'paragraph': (s1, P1 + ' Ще речення.'), 'other': (s1, P1 + '\n\nІнший абзац.')}[which]
    set_prose(repo, scene, text)
    assert judge_valid(repo.context_view(story), finding) == (which == 'other')


@pytest.mark.req('FACT-CHECK')
def test_dismissed_listed_apart_and_restorable(tmp_path):
    repo, story, s1, s2, (a, b) = checked(tmp_path, 90, 85)
    rows.set_dismissed(repo, story, a, True)
    found = state(repo, s2)
    assert (keys(found), keys(found, 'dismissed')) == ([b], [a])
    assert story_state(repo, repo.context_view(story))['scenes'][1]['findings'] == 1
    rows.set_dismissed(repo, story, a, False)
    assert keys(state(repo, s2)) == [a, b]


@pytest.mark.req('FACT-CHECK')
def test_dismissed_stays_hidden_after_recheck(tmp_path):
    repo, story, s1, s2, (key,) = checked(tmp_path, 90)
    rows.set_dismissed(repo, story, key, True)
    coverage = rows.load_coverage(repo, story)[s2.id]
    finding = rows.load_findings(repo, story)[key]
    rows.publish_scene(repo, coverage, {key: finding.model_copy(update={'dismissed_at': None, 'confidence': 99})})
    assert keys(state(repo, s2)) == [] and keys(state(repo, s2), 'dismissed') == [key]


@pytest.mark.req('FACT-CHECK')
def test_partial_names_its_reasons(tmp_path):
    repo, story, s1, s2, _ = checked(tmp_path, state='partial', reasons=['names_not_merged'])
    found = state(repo, s2)
    assert (found['state'], found['reasons'], found['warning']) == (
        'partial', ['names_not_merged'], {'scenes': 2, 'scenes_without_facts': 0, 'stale_facts': 0, 'series_start': False})
    assert state(repo, s1)['state'] == 'unchecked'


@pytest.mark.req('FACT-CHECK')
def test_shown_quotes_are_verbatim_in_current_prose(tmp_path, monkeypatch):
    repo, story, s1, s2, found_keys = checked(tmp_path, 90, 50)
    first, shown = s1.heads['prose'], []
    for text in (P1, P1 + ' Далі.', 'Том — брат Анни.', 'Нічого.'):
        prose = set_prose(repo, s1, text)
        approve_links(repo, story)  # the author kept the memory after each edit
        monkeypatch.setattr('storygen.storage.link_records.equivalent_pairs', lambda *_: {(first, prose.id)})
        found = state(repo, s2)['findings']
        shown.append(len(found))
        for row in found:
            assert row['own']['quote'] in P2 and row['book']['quote'] in text and row['key'] in found_keys
    assert shown == [2, 2, 2, 0]


@pytest.mark.req('FACT-CHECK')
def test_reads_record_no_dependencies(tmp_path):
    repo, story, s1, s2, keys_ = checked(tmp_path, 90, 50)

    auditor(repo, repo.get_story(story))

    with_rows = world(repo, story)
    with repo.db.connection() as db:
        before = db.execute('SELECT COUNT(*) FROM dependency_edges').fetchone()
    state(repo, s2)
    story_state(repo, repo.context_view(story))
    with repo.db.connection() as db:
        assert db.execute('SELECT COUNT(*) FROM dependency_edges').fetchone() == before
        db.execute("DELETE FROM app_settings WHERE key LIKE 'fact_%'")
    assert world(repo, story) == with_rows
