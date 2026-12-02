"""MEMORY-FACTS-S01: the data of the stable-facts layer, old payloads unchanged, fsck (neutral texts)."""
import json

import pytest
from pydantic import ValidationError

from storygen.domain import MemoryFactRemoved, SceneCreate, Story, StoryCreate
from storygen.memory.facts_models import FactsSettings, MemoryFacts
from storygen.memory.journal import MemoryEvent, _add_event
from storygen.run_models import RunRequest
from storygen.storage.integrity import check_integrity
from storygen.storage.repository import Repository

PROSE = 'Том — брат Анни. Млин стоїть у Фордгемі.'
SETTINGS = FactsSettings(provider='anthropic', model='m', effort='medium')


def facts(prose_id, events=None):
    if events is None:
        events = [_add_event('facts', 'Том — брат Анни', prose_id, 'Том — брат Анни.', 0)]
    return MemoryFacts(prose_version_id=prose_id, pass_id='x', settings=SETTINGS, events=events)


def book(tmp_path):
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Книга'))
    scene = repo.create_scene(story.id, SceneCreate(title='Сцена'))
    prose = repo.save_version(story.id, scene.id, 'manual', PROSE, [])
    repo.set_head(scene.id, 'prose', prose.id, scene.revision)
    return repo, story, scene, prose


def update_story(repo, story, **update):
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        repo._save_story(db, repo._active_story(db, story.id).model_copy(update=update))


def save(repo, story, scene, value, head=True, **update):
    ref = repo.save_version(story.id, scene.id, 'memory_facts', value if isinstance(value, str) else value.model_dump_json(), [])
    update_story(repo, story, **({'memory_facts_heads': {scene.id: ref.id}} if head else {}), **update)
    return ref


def codes(repo):
    return [issue.code for issue in check_integrity(repo.root).issues]


def event(**update):
    base = dict(event_id='e', claim_id='c', operation='add', category='facts', text='Том', source_version_id='p', quote='Том')
    return MemoryEvent(**{**base, **update})


@pytest.mark.req('MEMORY-FACTS')
def test_story_without_layer_has_no_new_keys():
    dump = json.loads(Story(title='Т', id='s').model_dump_json())
    assert not {'memory_facts_heads', 'memory_facts_removed'} & dump.keys()


@pytest.mark.req('MEMORY-FACTS')
def test_story_payload_round_trips_bytes():
    old = Story(title='Т', id='s').model_dump_json()
    assert Story.model_validate_json(old).model_dump_json() == old


@pytest.mark.req('MEMORY-FACTS')
def test_ordinary_run_request_has_no_new_key():
    dump = json.loads(RunRequest(story_id='s', mode='prepare').model_dump_json())
    assert 'memory_facts_plan_fingerprint' not in dump


@pytest.mark.req('MEMORY-FACTS')
def test_fingerprint_belongs_to_memory_facts_only():
    with pytest.raises(ValidationError):
        RunRequest(story_id='s', mode='prepare', memory_facts_plan_fingerprint='a' * 64)
    request = RunRequest(story_id='s', mode='memory_facts', memory_facts_plan_fingerprint='a' * 64)
    assert RunRequest.model_validate_json(request.model_dump_json()) == request


@pytest.mark.req('MEMORY-FACTS')
def test_scene_id_is_optional():
    assert RunRequest(story_id='s', mode='memory_facts').scene_id is None
    assert RunRequest(story_id='s', mode='memory_facts', scene_id='x').scene_id == 'x'


@pytest.mark.parametrize('bad', [
    {'category': 'timeline'}, {'operation': 'update'}, {'source_version_id': 'other'}, {'quote': None, 'source_kind': 'author'},
], ids=['category', 'operation', 'source', 'quote'])
@pytest.mark.req('MEMORY-FACTS')
def test_memory_facts_rejects_other_events(bad):
    with pytest.raises(ValidationError):
        facts('p', [event(**bad)])


@pytest.mark.req('MEMORY-FACTS')
def test_memory_facts_rejects_a_repeated_claim():
    with pytest.raises(ValidationError):
        facts('p', [event(), event(event_id='e2')])


@pytest.mark.req('MEMORY-FACTS')
def test_saved_version_is_json(tmp_path):
    repo, story, scene, prose = book(tmp_path)
    ref = save(repo, story, scene, facts(prose.id))
    assert ref.format == 'json' and MemoryFacts.model_validate_json(repo.read_text(ref.id)) == facts(prose.id)


@pytest.mark.parametrize('events', [None, []], ids=['facts', 'empty'])
@pytest.mark.req('MEMORY-FACTS')
def test_fsck_is_clean_for_a_correct_layer(tmp_path, events):
    repo, story, scene, prose = book(tmp_path)
    save(repo, story, scene, facts(prose.id, events),
         memory_facts_removed=[MemoryFactRemoved(scene_id=scene.id, claim_id='c', quote='q')])
    assert codes(repo) == []


@pytest.mark.req('MEMORY-FACTS')
def test_fsck_reports_invalid_versions(tmp_path):
    repo, story, scene, prose = book(tmp_path)
    other = repo.create_scene(story.id, SceneCreate(title='Інша'))
    foreign = repo.save_version(story.id, other.id, 'manual', PROSE, [])
    draft = repo.save_version(story.id, scene.id, 'draft', PROSE, [])
    missing = _add_event('facts', 'Том', prose.id, 'немає в тексті', 0)
    for value in ('{}', facts(foreign.id), facts(draft.id), facts('none'), facts(prose.id, [missing])):
        save(repo, story, scene, value, head=False)
    assert codes(repo) == ['invalid_memory_facts'] * 5


@pytest.mark.parametrize('case', ['missing', 'kind', 'scene', 'removed'])
@pytest.mark.req('MEMORY-FACTS')
def test_fsck_reports_invalid_heads(tmp_path, case):
    repo, story, scene, prose = book(tmp_path)
    other = repo.create_scene(story.id, SceneCreate(title='Інша'))
    ref = save(repo, story, scene, facts(prose.id), head=False)
    update_story(repo, story, **{
        'missing': {'memory_facts_heads': {scene.id: 'none'}}, 'kind': {'memory_facts_heads': {scene.id: prose.id}},
        'scene': {'memory_facts_heads': {other.id: ref.id}},
        'removed': {'memory_facts_removed': [MemoryFactRemoved(scene_id='none', claim_id='c', quote='q')]}}[case])
    assert codes(repo) == ['invalid_memory_facts_head']
