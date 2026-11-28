"""MEMORY-ENTITIES-S08: the chat marking stage — task, result and the `after` cursor (Р21, Р33)."""
import json
import re

import pytest
from fastapi.testclient import TestClient

from storygen.application.chat_entities import DONE, STALE_CURSOR, entities_result, entities_task
from storygen.application.chat_stages import STALE_TASK
from storygen.application.settings import AppSettings
from storygen.domain import ExternalOrigin, RevisionConflict
from storygen.memory.entity_marking import MARK_PROTOCOL
from storygen.storage.memory_entities import entity_targets
from storygen.web.app import create_app
from storygen.web.long_prose_guard import GENERATIVE_GET
from tests.characters.test_extract_plan import local_role
from tests.generation.test_audit_run import remove_memory
from tests.generation.test_entities_plan import book
from tests.series.helpers import card, publish_cards

ORIGIN = ExternalOrigin(client='test-chat', model='m')
BRIDGE = {'X-Obscura-Client': 'mcp'}
PAIRS = local_role(max_input_chars=1500)  # four records fit as two groups of two


def answer_for(task, people=True, places=True):
    """c1 for a record that needs participants, l1 for one that needs locations (what the task asks for)."""
    answers = []
    for name, label in re.findall(r'^(r\d+) \[([^\]]*)\]', task['material'], re.M):
        needed = label.split('потрібно:')[-1] if 'потрібно:' in label else ''
        answers.append({'record': name, 'participants': ['c1'] if people and 'учасники' in needed else [],
                        'locations': ['l1'] if places and 'локації' in needed else []})
    return json.dumps({'records': answers}, ensure_ascii=False)


def targets(repo, story):
    return entity_targets(repo.context_view(story.id), repo.get_story(story.id)).records


@pytest.mark.req('MEMORY-ENTITIES')
def test_task_and_result_apply_one_group_and_move_the_cursor(tmp_path):
    repo, story, _, _ = book(tmp_path, PAIRS)
    task = entities_task(repo, story.id)
    assert task['result_format'] == 'json' and task['stage'] == 'memory_entities' and 'c1:' in task['material']
    assert task['records_count'] == 2 and task['next_after'] and task['after'] is None and task['next_offset'] is None
    assert len(task['task_fingerprint']) == 64 and task['instructions'] and task['total_chars'] == len(task['material'])
    first = [r.claim_id for r in targets(repo, story)[:2]]
    assert task['next_after'] == first[-1]
    out = entities_result(repo, story.id, None, task['task_fingerprint'], answer_for(task), ORIGIN)
    assert out['marked'] == 2 and out['nothing_found'] == 0 and out['skipped'] == [] and out['next_after'] == task['next_after']
    assert out['revision'] == repo.get_story(story.id).revision
    marks = repo.get_story(story.id).memory_entities
    assert set(marks) == set(first) and all(m.source == 'model' and m.participant_ids == ['c-ola'] for m in marks.values())
    # the group is marked and no longer a target, yet its last record is a valid cursor (Р33)
    second = entities_task(repo, story.id, after=task['next_after'])
    assert second['after'] == task['next_after'] and second['records_count'] == 2 and second['next_after'] is None
    last = entities_result(repo, story.id, task['next_after'], second['task_fingerprint'], answer_for(second), ORIGIN)
    assert last['marked'] == 2 and last['next_after'] is None
    assert targets(repo, story) == []
    done = entities_task(repo, story.id, after=second_last(repo, story))
    assert done['records_count'] == 0 and done['next_after'] is None and done['message'] == DONE and 'task_fingerprint' not in done


def second_last(repo, story):
    keys = entity_targets(repo.context_view(story.id), repo.get_story(story.id)).keys
    return max(keys, key=keys.get)


@pytest.mark.req('MEMORY-ENTITIES')
def test_nothing_found_records_are_not_repeated_by_the_cursor(tmp_path):  # Р21
    repo, story, _, _ = book(tmp_path, PAIRS)
    first = entities_task(repo, story.id)
    out = entities_result(repo, story.id, None, first['task_fingerprint'], '{"records":[]}', ORIGIN)
    assert out['marked'] == 0 and out['nothing_found'] == 2
    assert len(targets(repo, story)) == 4  # nothing was found, so the two records are still targets
    assert entities_task(repo, story.id)['material'] == first['material']  # without a cursor the same group again
    after = entities_task(repo, story.id, after=first['next_after'])
    assert after['material'] != first['material'] and after['records_count'] == 2


@pytest.mark.req('MEMORY-ENTITIES')
def test_stale_task_is_refused_and_nothing_applied(tmp_path):  # Review Focus 4
    repo, story, _, _ = book(tmp_path, PAIRS)
    task = entities_task(repo, story.id)
    publish_cards(repo, repo.get_story(story.id), [card('c-ola', 'Оля'), card('c-petro', 'Петро'), card('c-new', 'Іван')])
    before = repo.get_story(story.id)
    with pytest.raises(RevisionConflict, match=re.escape(STALE_TASK)):
        entities_result(repo, story.id, None, task['task_fingerprint'], answer_for(task), ORIGIN)
    assert repo.get_story(story.id).memory_entities == {} and repo.get_story(story.id).revision == before.revision


@pytest.mark.req('MEMORY-ENTITIES')
def test_task_is_stale_when_a_memory_head_changes_before_the_answer(tmp_path):  # Review Focus 4: a new memory head
    repo, story, scenes, _ = book(tmp_path, PAIRS)
    task = entities_task(repo, story.id)
    remove_memory(repo, scenes[3])  # the last scene loses its memory: the lineage heads change
    with pytest.raises(RevisionConflict, match=re.escape(STALE_TASK)):
        entities_result(repo, story.id, None, task['task_fingerprint'], answer_for(task), ORIGIN)
    assert repo.get_story(story.id).memory_entities == {}
    assert entities_task(repo, story.id)['task_fingerprint'] != task['task_fingerprint']


@pytest.mark.req('MEMORY-ENTITIES')
def test_task_taken_for_another_cursor_is_stale(tmp_path):
    repo, story, _, _ = book(tmp_path, PAIRS)
    task = entities_task(repo, story.id)
    with pytest.raises(RevisionConflict, match=re.escape(STALE_TASK)):
        entities_result(repo, story.id, task['next_after'], task['task_fingerprint'], answer_for(task), ORIGIN)
    assert repo.get_story(story.id).memory_entities == {}


@pytest.mark.req('MEMORY-ENTITIES')
def test_unknown_cursor_is_stale(tmp_path):
    repo, story, _, _ = book(tmp_path, PAIRS)
    with pytest.raises(RevisionConflict, match=re.escape(STALE_CURSOR)):
        entities_task(repo, story.id, after='no-such-claim')
    task = entities_task(repo, story.id)
    with pytest.raises(RevisionConflict, match=re.escape(STALE_CURSOR)):
        entities_result(repo, story.id, 'no-such-claim', task['task_fingerprint'], answer_for(task), ORIGIN)


@pytest.mark.req('MEMORY-ENTITIES')
def test_material_comes_in_parts(tmp_path):
    repo, story, _, _ = book(tmp_path, PAIRS)
    whole = entities_task(repo, story.id)
    first = entities_task(repo, story.id, offset=0, max_chars=100)
    rest = entities_task(repo, story.id, offset=first['next_offset'], max_chars=100000)
    assert first['material'] + rest['material'] == whole['material'] and rest['next_offset'] is None
    assert first['content_sha256'] == whole['content_sha256'] == rest['content_sha256']
    assert first['task_fingerprint'] == whole['task_fingerprint']
    with pytest.raises(ValueError):
        entities_task(repo, story.id, offset=len(whole['material']) + 1)


@pytest.mark.req('MEMORY-ENTITIES')
def test_empty_answer_keeps_existing_model_marks(tmp_path):  # Р18 in the chat too
    repo, story, _, _ = book(tmp_path, PAIRS)
    first = entities_task(repo, story.id)
    entities_result(repo, story.id, None, first['task_fingerprint'], answer_for(first, places=False), ORIGIN)
    claims = [r.claim_id for r in targets(repo, story)[:2]]
    assert set(repo.get_story(story.id).memory_entities) == set(claims)
    again = entities_task(repo, story.id)  # the two records still need locations
    assert again['records_count'] == 2 and 'потрібно: локації' in again['material']
    out = entities_result(repo, story.id, None, again['task_fingerprint'], '{"records":[]}', ORIGIN)
    assert out['marked'] == 0 and out['nothing_found'] == 0  # a mark exists, so the empty answer is not "nothing found"
    marks = repo.get_story(story.id).memory_entities
    assert all(marks[c].participant_ids == ['c-ola'] and marks[c].location_ids == [] and marks[c].source == 'model' for c in claims)


@pytest.mark.req('MEMORY-ENTITIES')
def test_contract_violation_is_422_with_violations(tmp_path):
    app = create_app(AppSettings(data_dir=tmp_path / 'data', env_file=tmp_path / 'absent.env'))
    repo, story, _, _ = book(tmp_path / 'books', PAIRS, repo=app.state.repo)
    client = TestClient(app, base_url='http://127.0.0.1:8765')
    task = client.get(f'/api/stories/{story.id}/memory-entities/chat-task').json()
    body = {'after': None, 'task_fingerprint': task['task_fingerprint'], 'text': 'not json', 'external_origin': {'client': 'chat'}}
    refused = client.post(f'/api/stories/{story.id}/memory-entities/chat-result', json=body)
    assert refused.status_code == 422
    detail = refused.json()
    assert MARK_PROTOCOL in detail['detail'] and detail['violations'] and MARK_PROTOCOL in detail['violations'][0]
    assert repo.get_story(story.id).memory_entities == {}
    ok = client.post(f'/api/stories/{story.id}/memory-entities/chat-result', json={**body, 'text': answer_for(task)})
    assert ok.status_code == 200 and ok.json()['marked'] == 2


@pytest.mark.req('MEMORY-ENTITIES')
def test_stale_results_are_409_over_http(tmp_path):
    app = create_app(AppSettings(data_dir=tmp_path / 'data', env_file=tmp_path / 'absent.env'))
    repo, story, _, _ = book(tmp_path / 'books', PAIRS, repo=app.state.repo)
    client = TestClient(app, base_url='http://127.0.0.1:8765')
    assert client.get(f'/api/stories/{story.id}/memory-entities/chat-task', params={'after': 'nope'}).status_code == 409
    task = client.get(f'/api/stories/{story.id}/memory-entities/chat-task').json()
    body = {'task_fingerprint': 'a' * 64, 'text': answer_for(task), 'external_origin': {'client': 'chat'}}
    assert client.post(f'/api/stories/{story.id}/memory-entities/chat-result', json=body).status_code == 409


@pytest.mark.req('MEMORY-ENTITIES')
@pytest.mark.parametrize('mode', ['chat', 'obscura', 'author'])
def test_chat_routes_work_in_every_mode_from_the_bridge(tmp_path, mode):  # Р26
    app = create_app(AppSettings(data_dir=tmp_path / 'data', env_file=tmp_path / 'absent.env'))
    repo, story, _, _ = book(tmp_path / 'books', PAIRS, repo=app.state.repo)
    revision = repo.get_story(story.id).revision
    own = TestClient(app, base_url='http://127.0.0.1:8765')
    assert own.put(f'/api/stories/{story.id}/writing-mode', json={'writing_mode': mode, 'expected_revision': revision}).status_code == 200
    assert repo.get_story(story.id).writing_mode == mode
    bridge = TestClient(app, base_url='http://127.0.0.1:8765', headers=BRIDGE)
    task = bridge.get(f'/api/stories/{story.id}/memory-entities/chat-task')
    assert task.status_code == 200, task.text
    task = task.json()
    body = {'task_fingerprint': task['task_fingerprint'], 'text': answer_for(task), 'external_origin': {'client': 'chat'}}
    saved = bridge.post(f'/api/stories/{story.id}/memory-entities/chat-result', json=body)
    assert saved.status_code == 200, saved.text
    assert saved.json()['marked'] == 2


@pytest.mark.req('MEMORY-ENTITIES')
def test_chat_task_route_is_guarded_for_long_prose():
    assert '/api/stories/{story_id}/memory-entities/chat-task' in GENERATIVE_GET
