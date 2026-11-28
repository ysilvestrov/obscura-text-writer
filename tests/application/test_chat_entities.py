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


def refuse(monkeypatch, repo, story, *indexes):
    """Make the records at `indexes` of the targets not fit the role alone (SKIP_INPUT_LIMIT), the others fit as before."""
    from storygen.characters.extract import SKIP_INPUT_LIMIT
    from storygen.generation import entities_context
    refused = {targets(repo, story)[i].claim_id for i in indexes}
    real = entities_context.build_entities_context

    def build(repo_, story_id, settings, catalogue, group, memory_ids):
        if any(r.claim_id in refused for r in group):
            return SKIP_INPUT_LIMIT
        return real(repo_, story_id, settings, catalogue, group, memory_ids)
    monkeypatch.setattr(entities_context, 'build_entities_context', build)
    return refused


def plan_first(repo, story, after=None, maximum=60):
    """The first group of `plan_entity_groups` over all the targets after the cursor, with the real fits of the preview."""
    from storygen.generation.entities_context import build_entities_context, resolve_marker
    from storygen.memory.entity_marking import plan_entity_groups
    from storygen.storage.memory_entities import entity_catalogue
    view, current = repo.context_view(story.id), repo.get_story(story.id)
    found = entity_targets(view, current)
    records = [r for r in found.records if after is None or (r.scene_number, r.claim_id) > found.keys[after]]
    marker = resolve_marker({'memory': PAIRS})
    catalogue = entity_catalogue(view, current)
    groups, unfit = plan_entity_groups(records, lambda g: not isinstance(
        build_entities_context(repo, story.id, marker, catalogue, g, found.memory_ids), str), maximum)
    return [r.claim_id for r in groups[0]] if groups else [], [r.claim_id for r in unfit]


@pytest.mark.req('MEMORY-ENTITIES')
def test_window_doubles_until_the_first_group_is_certain(tmp_path, monkeypatch):
    from storygen.application import chat_entities
    monkeypatch.setattr(chat_entities, 'MAX_GROUP_RECORDS', 1)  # the first window holds two records
    repo, story, _, _ = book(tmp_path, local_role())
    all_ids = [r.claim_id for r in targets(repo, story)]
    refused = refuse(monkeypatch, repo, story, 0, 1, 2)  # the whole first window is unfit, so the window has to double
    task = entities_task(repo, story.id)
    assert task['records_count'] == 1 and task['next_after'] is None
    assert {w['claim_id'] for w in task['warnings']} == refused and all(w['reason'] for w in task['warnings'])
    assert 'Подія сцени 4' in task['material'] and 'Подія сцени 3' not in task['material']
    # the reference planner, with the same refusals and maximum, picks the group the doubled window found
    assert plan_first(repo, story, maximum=1) == ([all_ids[3]], all_ids[:3]) and task['task_fingerprint']
    monkeypatch.undo()  # removes both patches (the refusals and the maximum); the maximum is set again for the walk
    monkeypatch.setattr(chat_entities, 'MAX_GROUP_RECORDS', 1)
    assert all_ids and plan_first(repo, story, maximum=1)[0] == [all_ids[0]]  # the reference planner with the same maximum
    seen, after = [], None
    while True:  # the cursor walk asks every target exactly once and ends in DONE
        task = entities_task(repo, story.id, after=after)
        if not task['records_count']:
            assert task['message'] == DONE
            break
        assert task['records_count'] == 1
        seen.append(task['material'])
        out = entities_result(repo, story.id, after, task['task_fingerprint'], '{"records":[]}', ORIGIN)
        assert out['nothing_found'] == 1
        after = task['next_after']
        if after is None:
            break
    assert len(seen) == 4 and len(set(seen)) == 4
    done = entities_task(repo, story.id, after=all_ids[-1])  # after the last group's last claim
    assert done['records_count'] == 0 and done['message'] == DONE and done['next_after'] is None


@pytest.mark.req('MEMORY-ENTITIES')
def test_first_group_equals_the_planner_over_all_targets(tmp_path):
    repo, story, _, _ = book(tmp_path, PAIRS)
    ids = [r.claim_id for r in targets(repo, story)]
    task = entities_task(repo, story.id)
    assert plan_first(repo, story)[0] == ids[:2] and task['next_after'] == ids[1]
    second = entities_task(repo, story.id, after=ids[1])
    assert plan_first(repo, story, ids[1])[0] == ids[2:] and second['next_after'] is None


@pytest.mark.req('MEMORY-ENTITIES')
def test_trailing_records_that_do_not_fit_are_warned_and_end_the_cursor(tmp_path, monkeypatch):
    repo, story, _, _ = book(tmp_path, PAIRS)
    ids = [r.claim_id for r in targets(repo, story)]
    refuse(monkeypatch, repo, story, 2, 3)
    task = entities_task(repo, story.id)
    assert task['records_count'] == 2 and task['next_after'] is None
    assert [w['claim_id'] for w in task['warnings']] == ids[2:] and all(w['reason'] for w in task['warnings'])
    assert entities_result(repo, story.id, None, task['task_fingerprint'], answer_for(task), ORIGIN)['next_after'] is None
    done = entities_task(repo, story.id, after=ids[1])
    assert done['records_count'] == 0 and done['message'] == DONE and [w['claim_id'] for w in done['warnings']] == ids[2:]


@pytest.mark.req('MEMORY-ENTITIES')
def test_skipped_head_records_are_warned(tmp_path, monkeypatch):
    repo, story, _, _ = book(tmp_path, PAIRS)
    ids = [r.claim_id for r in targets(repo, story)]
    refuse(monkeypatch, repo, story, 0)
    task = entities_task(repo, story.id)
    assert [w['claim_id'] for w in task['warnings']] == ids[:1] and task['records_count'] == 2
    assert 'Подія сцени 1' not in task['material'] and task['next_after'] == ids[2]


@pytest.mark.req('MEMORY-ENTITIES')
def test_vanished_cursor_claim_is_stale(tmp_path):
    repo, story, scenes, _ = book(tmp_path, PAIRS)
    ids = [r.claim_id for r in targets(repo, story)]
    task = entities_task(repo, story.id, after=ids[2])  # the group of the last record
    assert task['records_count'] == 1 and 'Подія сцени 4' in task['material']
    remove_memory(repo, scenes[3])  # the memory head with the last claim is gone
    assert ids[3] not in entity_targets(repo.context_view(story.id), repo.get_story(story.id)).keys
    with pytest.raises(RevisionConflict, match=re.escape(STALE_CURSOR)):
        entities_task(repo, story.id, after=ids[3])
    with pytest.raises(RevisionConflict, match=re.escape(STALE_TASK)):
        entities_result(repo, story.id, ids[2], task['task_fingerprint'], answer_for(task), ORIGIN)
    assert repo.get_story(story.id).memory_entities == {}


@pytest.mark.req('MEMORY-ENTITIES')
def test_book_without_any_cards_says_no_catalogue_not_done(tmp_path):
    from storygen.generation.entities_plan import NO_CATALOGUE
    repo, story, _, _ = book(tmp_path, PAIRS, cards=False, place=False)
    task = entities_task(repo, story.id)
    assert task['records_count'] == 0 and task['message'] == NO_CATALOGUE and task['message'] != DONE
    assert 'task_fingerprint' not in task and task['next_after'] is None
