"""FACT-CHECK-S02: rows of the fact check, the trust threshold and their fsck (neutral texts)."""
import json

import pytest

from storygen.domain import RevisionConflict, SceneCreate, Story, StoryCreate
from storygen.factcheck.models import FactCanon, FactCoverage, FactFinding, FactSide, FindingJudge, Tag
from storygen.storage import fact_check as rows
from storygen.storage.backup import create_backup, restore_backup
from storygen.storage.integrity import check_integrity
from storygen.storage.repository import Repository

KEY = 'a' * 64


def book(tmp_path):
    repo = Repository(tmp_path / 'data')
    story = repo.create_story(StoryCreate(title='Книга'))
    scenes = [repo.create_scene(story.id, SceneCreate(title=title)) for title in '12']
    return repo, repo.get_story(story.id), *scenes


def side(text, quote='цитата', claim='c'):
    return FactSide(claim_id=claim, text=text, quote=quote)


def judge(decision='keep', reason='так'):
    return FindingJudge(decision=decision, reason=reason, model='m', prompt_id='p', scene_prose_sha=KEY, source_paragraph_sha=KEY, at='t')


def finding(story, scene, source='series_start', text='Анні дев’ять', **update):
    data = dict(story_id=story.id, scene_id=scene.id, own=side('Анні десять'), source=source, book=side(text), confidence=70,
                explanation='вік', dismissed_at=None, judge=None, run_id='r', attempt_id='a')
    return FactFinding(**{**data, **update})


def key(item):
    return rows.finding_key(item.scene_id, item.own, item.source, item.book)


def coverage(story, scene, keys, **update):
    data = dict(story_id=story.id, scene_id=scene.id, input_fingerprint=KEY, records_sha=KEY, models={'arbiter': 'm'}, prompts={'arbiter': 'p'},
                finding_keys=keys, scenes_without_facts=0, state='complete', reasons=[], run_id='r', at='t')
    return FactCoverage(**{**data, **update})


def publish(repo, story, scene, *items):
    found = {key(item): item for item in items}
    return rows.publish_scene(repo, coverage(story, scene, list(found)), found)


@pytest.mark.req('FACT-CHECK')
def test_story_with_default_threshold_is_byte_identical():
    old = Story(title='Т', id='s').model_dump_json()
    assert 'fact_threshold' not in old and Story.model_validate_json(old).model_dump_json() == old


@pytest.mark.req('FACT-CHECK')
def test_threshold_bounds(tmp_path):
    repo, story, *_ = book(tmp_path)
    for bad in (0, 100, True):
        with pytest.raises(ValueError, match='від 1 до 99'):
            repo.update_fact_threshold(story.id, bad, story.revision)
    for good in (1, 99, 80):
        story = repo.update_fact_threshold(story.id, good, story.revision)
        assert repo.get_story(story.id).fact_threshold == good


@pytest.mark.req('FACT-CHECK')
def test_threshold_is_cas(tmp_path):
    repo, story, *_ = book(tmp_path)
    changed = repo.update_fact_threshold(story.id, 60, story.revision)
    assert changed.revision == story.revision + 1
    assert repo.update_fact_threshold(story.id, 60, changed.revision).revision == changed.revision
    with pytest.raises(RevisionConflict):
        repo.update_fact_threshold(story.id, 70, story.revision)


@pytest.mark.req('FACT-CHECK')
def test_finding_key_ignores_claim_ids_and_changes_with_text_or_quote():
    base = rows.finding_key('s', side('a', 'q', 'c1'), 'x', side('b', 'q', 'c2'))
    assert base == rows.finding_key('s', side('a', 'q', 'c3'), 'x', side('b', 'q', 'c4')) and len(base) == 64
    others = [rows.finding_key('t', side('a', 'q'), 'x', side('b', 'q')), rows.finding_key('s', side('a!', 'q'), 'x', side('b', 'q')),
              rows.finding_key('s', side('a', 'q!'), 'x', side('b', 'q')), rows.finding_key('s', side('a', 'q'), 'y', side('b', 'q')),
              rows.finding_key('s', side('a', 'q'), 'x', side('b!', 'q')), rows.finding_key('s', side('a', 'q'), 'x', side('b', ''))]
    assert len({base, *others}) == 7


@pytest.mark.req('FACT-CHECK')
def test_dismissal_made_during_a_run_survives_publish(tmp_path):
    repo, story, _, scene = book(tmp_path)
    item = finding(story, scene)
    publish(repo, story, scene, item)
    dismissed = rows.set_dismissed(repo, story.id, key(item), True)
    assert dismissed.dismissed_at
    publish(repo, story, scene, item.model_copy(update={'confidence': 90}))
    saved = rows.load_findings(repo, story.id)[key(item)]
    assert (saved.dismissed_at, saved.confidence) == (dismissed.dismissed_at, 90)
    assert rows.set_dismissed(repo, story.id, key(item), False).dismissed_at is None


@pytest.mark.req('FACT-CHECK')
def test_dismissing_unknown_finding(tmp_path):
    repo, story, _, scene = book(tmp_path)
    with pytest.raises(ValueError, match='Знахідки немає'):
        rows.set_dismissed(repo, story.id, KEY, True)


@pytest.mark.req('FACT-CHECK')
def test_republish_replaces_finding_keys_and_keeps_rows(tmp_path):
    repo, story, _, scene = book(tmp_path)
    a, b = finding(story, scene), finding(story, scene, text='Анні вісім')
    publish(repo, story, scene, a)
    publish(repo, story, scene, b)
    assert rows.load_coverage(repo, story.id, scene.id)[scene.id].finding_keys == [key(b)]
    assert set(rows.load_findings(repo, story.id)) == {key(a), key(b)}
    assert set(rows.load_findings(repo, story.id, [key(a)])) == {key(a)}


@pytest.mark.req('FACT-CHECK')
def test_publish_keeps_a_judge_decision_when_the_new_one_is_missing(tmp_path):
    repo, story, _, scene = book(tmp_path)
    item = finding(story, scene)
    publish(repo, story, scene, item)
    rows.set_judge(repo, story.id, {key(item): judge('drop', 'старе')})
    publish(repo, story, scene, item)
    assert rows.load_findings(repo, story.id)[key(item)].judge == judge('drop', 'старе')
    publish(repo, story, scene, item.model_copy(update={'judge': judge('keep', 'нове')}))
    assert rows.load_findings(repo, story.id)[key(item)].judge.reason == 'нове'


@pytest.mark.req('FACT-CHECK')
def test_publish_to_a_trashed_or_foreign_scene_or_changed_material_writes_nothing(tmp_path):
    repo, story, first, scene = book(tmp_path)
    other = repo.create_story(StoryCreate(title='Інша'))
    foreign = repo.create_scene(other.id, SceneCreate(title='1'))
    item = finding(story, scene)
    assert not rows.publish_scene(repo, coverage(story, scene, [key(item)]), {key(item): item}, still=lambda view: False)
    assert not publish(repo, story, foreign)
    repo.set_scene_trashed(story.id, scene.id, repo.get_scene(scene.id).revision, False)
    assert not publish(repo, story, scene, item)
    assert rows.load_findings(repo, story.id) == {} == rows.load_coverage(repo, story.id)
    assert publish(repo, story, first)


@pytest.mark.req('FACT-CHECK')
def test_tags_of_another_model_or_prompt_are_not_used(tmp_path):
    repo, story, *_ = book(tmp_path)
    tag = Tag(('Анна',), 'other')
    rows.save_tags(repo, story.id, {KEY: tag}, 'm', 'p')
    assert rows.load_tags(repo, story.id, [KEY, 'b' * 64], 'm', 'p') == {KEY: tag}
    assert rows.load_tags(repo, story.id, [KEY], 'other', 'p') == {} == rows.load_tags(repo, story.id, [KEY], 'm', 'other')
    rows.save_tags(repo, story.id, {KEY: Tag((), 'traits_preferences')}, 'm2', 'p')
    assert rows.load_tags(repo, story.id, [KEY], 'm2', 'p') == {KEY: Tag((), 'traits_preferences')}


@pytest.mark.req('FACT-CHECK')
def test_canon_round_trip(tmp_path):
    repo, story, *_ = book(tmp_path)
    assert rows.load_canon(repo, story.id) is None
    canon = FactCanon(names_sha=KEY, model='m', prompt_id='p', map={'Аня': 'Анна'})
    rows.save_canon(repo, story.id, canon)
    assert rows.load_canon(repo, story.id) == canon


def damaged(story, scene, other):
    good, where = finding(story, scene), f'{story.id}:'
    tag = {'entities': [], 'category': 'other', 'model': 'm', 'prompt_id': 'p'}
    canon = FactCanon(names_sha=KEY, model='m', prompt_id='p', map={}).model_dump_json()
    moved = finding(story, other)
    return {
        'tags_key': ('fact_tags:' + where + 'x', json.dumps(tag)), 'tags_story': ('fact_tags:none:' + KEY, json.dumps(tag)),
        'tags_json': ('fact_tags:' + where + KEY, '{'), 'canon_story': ('fact_canon:none', canon), 'canon_json': ('fact_canon:' + story.id, '[]'), 'canon_key': ('fact_canon:' + story.id + ':x', canon),
        'finding_key': ('fact_finding:' + where + KEY, good.model_dump_json()), 'finding_json': ('fact_finding:' + where + key(good), '{}'),
        'finding_scene': ('fact_finding:' + where + key(moved), moved.model_dump_json()),
        'coverage_scene': ('fact_check:' + where + other.id, coverage(story, other, []).model_dump_json()),
        'coverage_key': ('fact_check:' + where + scene.id, coverage(story, scene, []).model_copy(update={'scene_id': other.id}).model_dump_json()),
        'coverage_json': ('fact_check:' + where + scene.id, 'null'),
        'coverage_finding': ('fact_check:' + where + scene.id, coverage(story, scene, [KEY]).model_dump_json()),
    }


@pytest.mark.parametrize('case', ['tags_key', 'tags_story', 'tags_json', 'canon_story', 'canon_json', 'canon_key', 'finding_key', 'finding_json', 'finding_scene',
                                  'coverage_scene', 'coverage_key', 'coverage_json', 'coverage_finding'])
@pytest.mark.req('FACT-CHECK')
def test_fsck_reports_each_damaged_row(tmp_path, case):
    repo, story, _, scene = book(tmp_path)
    other = repo.create_scene(repo.create_story(StoryCreate(title='Інша')).id, SceneCreate(title='1'))
    row = damaged(story, scene, other)[case]
    with repo.db.connection() as db:
        db.execute('INSERT INTO app_settings VALUES(?,?)', row)
    assert [(i.code, i.path) for i in check_integrity(repo.root).issues] == [('invalid_fact_row', row[0])]


@pytest.mark.req('FACT-CHECK')
def test_backup_and_trash_keep_rows(tmp_path):
    repo, story, first, scene = book(tmp_path)
    item = finding(story, scene, source=first.id)
    publish(repo, story, scene, item)
    rows.save_tags(repo, story.id, {KEY: Tag(('Анна',), 'other')}, 'm', 'p')
    rows.save_canon(repo, story.id, FactCanon(names_sha=KEY, model='m', prompt_id='p', map={}))
    repo.update_fact_threshold(story.id, 60, story.revision)
    for s in (scene, first):
        repo.set_scene_trashed(story.id, s.id, repo.get_scene(s.id).revision, False)
    assert check_integrity(repo.root).ok
    for s in (scene, first):
        repo.set_scene_trashed(story.id, s.id, repo.get_scene(s.id, include_trashed=True).revision, True)
    copy = Repository(restore_backup(create_backup(repo.root, tmp_path / 'backup'), tmp_path / 'restored'))
    assert check_integrity(copy.root).ok and copy.get_story(story.id).fact_threshold == 60
    assert rows.load_findings(copy, story.id) == {key(item): item}
    assert rows.load_coverage(copy, story.id).keys() == {scene.id}
