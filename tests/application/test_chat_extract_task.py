"""CHARACTER-EXTRACT-S18: chat tasks and answers of the character search build a completed run with the proposal."""
import json
import re
import threading

import pytest

from storygen.application.chat_extract import (
    NO_SESSION, extract_result, extract_task, load_session, open_session)
from storygen.application.chat_stages import STALE_TASK, ChatStageRejected
from storygen.characters.extract_accept import AcceptRequest, accept_proposal, current_proposal
from storygen.characters.extract_plan import EXTRACT_PROSE_CHANGED, extract_plan
from storygen.domain import ExternalOrigin, RevisionConflict
from storygen.generation.dependencies import save_manual_prose
from tests.application.test_chat_extract_session import client_of
from tests.characters.test_extract_plan_chat import book
from tests.onboarding.helpers import proposal_run

ORIGIN = ExternalOrigin(client='Claude', model='claude-test')
MARKO = 'Марко махнув їй з човна, і Олена засміялася. ' + ' '.join(['слово'] * 600) + '.'
OLENA = 'Олена чекала на пірсі до самого вечора. ' + ' '.join(['слово'] * 600) + '.'


def opened(tmp_path, texts=(MARKO, OLENA), group_words=1000):
    repo, story, scenes = book(tmp_path, list(texts))
    fingerprint = extract_plan(repo, story.id, group_words, executor='chat')['plan_fingerprint']
    open_session(repo, story.id, group_words=group_words, plan_fingerprint=fingerprint)
    return repo, story, scenes


def answer(task, name='Марко', quote='Марко махнув їй з човна'):
    """A valid answer for the task's first scene; the material marks scenes `[s<N>]`."""
    number = next(line.strip()[1:-1] for line in task['material'].splitlines() if line.strip().startswith('[s'))
    return json.dumps({'new_cards': [{'key': 'n1', 'name': name, 'other_names': [], 'quotes': [quote]}],
                       'card_updates': [], 'scenes': [{'scene': number, 'participants': ['n1']}],
                       'protagonist_candidates': []}, ensure_ascii=False)


def session_of(repo, story):
    with repo.db.connection() as db:
        return load_session(db, story.id)


@pytest.mark.req('CHARACTER-EXTRACT')
def test_task_describes_first_group(tmp_path):
    repo, story, scenes = opened(tmp_path)
    task = extract_task(repo, story.id)
    assert (task['group'], task['groups_total'], task['done']) == (1, 2, False)
    assert task['scene_ids'] == [scenes[0].id] and task['result_format'] == 'json' and task['stage'] == 'character_extract'
    assert task['instructions'] and 'Марко' in task['material'] and len(task['task_fingerprint']) == 64
    part = extract_task(repo, story.id, offset=10, max_chars=1000)
    assert part['material'] == task['material'][10:1010] and part['content_sha256'] == task['content_sha256']


@pytest.mark.req('CHARACTER-EXTRACT')
def test_no_session_is_lookup_error(tmp_path):
    repo, story, _ = book(tmp_path, [MARKO])
    with pytest.raises(LookupError, match=re.escape(NO_SESSION)):
        extract_task(repo, story.id)


@pytest.mark.req('CHARACTER-EXTRACT')
def test_good_answer_moves_to_next_group(tmp_path):
    repo, story, scenes = opened(tmp_path)
    task = extract_task(repo, story.id)
    out = extract_result(repo, story.id, task['task_fingerprint'], answer(task), ORIGIN)
    assert out == {'done': False, 'group': 2, 'groups_total': 2, 'groups_left': 1}
    assert extract_task(repo, story.id)['scene_ids'] == [scenes[1].id]


@pytest.mark.req('CHARACTER-EXTRACT')
def test_bad_answer_is_rejected_and_counted(tmp_path):
    repo, story, _ = opened(tmp_path)
    task = extract_task(repo, story.id)
    with pytest.raises(ChatStageRejected) as rejected:
        extract_result(repo, story.id, task['task_fingerprint'], '{"new_cards": 5}', ORIGIN)
    assert rejected.value.details['violations']
    session = session_of(repo, story)
    assert session.rejected_in_row == 1 and len(session.checkpoint['pending']) == 2
    again = extract_task(repo, story.id)
    assert again['task_fingerprint'] == task['task_fingerprint']  # the same group is asked again
    extract_result(repo, story.id, again['task_fingerprint'], answer(again), ORIGIN)
    assert session_of(repo, story).rejected_in_row == 0


@pytest.mark.req('CHARACTER-EXTRACT')
def test_same_group_twice_is_stale(tmp_path):
    repo, story, _ = opened(tmp_path)
    task = extract_task(repo, story.id)
    extract_result(repo, story.id, task['task_fingerprint'], answer(task), ORIGIN)
    with pytest.raises(RevisionConflict, match=re.escape(STALE_TASK)):
        extract_result(repo, story.id, task['task_fingerprint'], answer(task), ORIGIN)


@pytest.mark.req('CHARACTER-EXTRACT')
def test_changed_prose_is_409(tmp_path):
    repo, story, scenes = opened(tmp_path)
    task = extract_task(repo, story.id)
    save_manual_prose(repo, scenes[1].id, 'Зовсім інша проза.', repo.get_scene(scenes[1].id).revision)
    with pytest.raises(RevisionConflict, match=EXTRACT_PROSE_CHANGED):
        extract_result(repo, story.id, task['task_fingerprint'], answer(task), ORIGIN)
    with pytest.raises(RevisionConflict, match=EXTRACT_PROSE_CHANGED):
        extract_task(repo, story.id)
    assert len(session_of(repo, story).checkpoint['pending']) == 2


@pytest.mark.req('CHARACTER-EXTRACT')
def test_concurrent_answers_one_wins(tmp_path):
    repo, story, _ = opened(tmp_path)
    task = extract_task(repo, story.id)
    outcomes, barrier = [], threading.Barrier(2)

    def send():
        barrier.wait()
        try:
            outcomes.append(extract_result(repo, story.id, task['task_fingerprint'], answer(task), ORIGIN))
        except RevisionConflict as conflict:
            outcomes.append(conflict)
    threads = [threading.Thread(target=send) for _ in range(2)]
    [thread.start() for thread in threads]
    [thread.join() for thread in threads]
    assert sum(isinstance(item, dict) for item in outcomes) == 1
    assert sum(isinstance(item, RevisionConflict) for item in outcomes) == 1
    assert session_of(repo, story).groups_done == 1


def finish(repo, story):
    out = None
    while True:
        task = extract_task(repo, story.id)
        if task['done']:
            return out, task
        out = extract_result(repo, story.id, task['task_fingerprint'], answer(task), ORIGIN)


@pytest.mark.req('CHARACTER-EXTRACT')
def test_last_group_publishes_completed_run(tmp_path):
    repo, story, _ = opened(tmp_path)
    out, task = finish(repo, story)
    assert out['done'] is True and task == {'story_id': story.id, 'stage': 'character_extract', 'done': True,
                                            'run_id': out['run_id']}
    run = repo.get_run(out['run_id'])
    assert run.state == 'completed' and run.request.mode == 'character_extract'
    assert run.request.external_origin == ORIGIN and run.request.group_words == 1000
    proposal = run.checkpoint['proposal']
    assert run.checkpoint['phase'] == 'done' and proposal['partial'] is False and proposal['cost_usd'] is None
    assert [card['name'] for card in proposal['cards']] == ['Марко']
    assert current_proposal(repo, story.id)['run_id'] == run.id
    session = session_of(repo, story)
    assert session.done is True and session.run_id == run.id


@pytest.mark.req('CHARACTER-EXTRACT')
def test_repeated_last_answer_returns_done(tmp_path):
    repo, story, _ = opened(tmp_path, texts=(MARKO,))
    task = extract_task(repo, story.id)
    first = extract_result(repo, story.id, task['task_fingerprint'], answer(task), ORIGIN)
    again = extract_result(repo, story.id, task['task_fingerprint'], answer(task), ORIGIN)
    assert again == first == {'done': True, 'run_id': first['run_id']}
    assert len([run for run in repo.list_runs(story.id) if run.request.mode == 'character_extract']) == 1


@pytest.mark.req('CHARACTER-EXTRACT')
def test_proposal_accepts_like_a_model_one(tmp_path):
    repo, story, _ = opened(tmp_path, texts=(MARKO,))
    out, _ = finish(repo, story)
    proposal = repo.get_run(out['run_id']).checkpoint['proposal']
    before = repo.get_story(story.id)
    preview = accept_proposal(repo, story.id, AcceptRequest(run_id=out['run_id'], fingerprint=proposal['fingerprint'],
                                                            cards=[{'key': proposal['cards'][0]['key']}], dry_run=True))
    assert preview['skipped'] == [] and len(preview['changed_card_ids']) == 1, preview
    assert preview['applied'] == [{'kind': 'card', 'key': proposal['cards'][0]['key']}], preview
    after = repo.get_story(story.id)
    assert (after.revision, after.characters_version_id) == (before.revision, before.characters_version_id)


@pytest.mark.req('CHARACTER-EXTRACT')
def test_later_model_run_supersedes_chat(tmp_path):
    repo, story, scenes = opened(tmp_path, texts=(MARKO, OLENA))
    out, _ = finish(repo, story)
    later = proposal_run(repo, story, scenes)
    assert current_proposal(repo, story.id)['run_id'] == later.id != out['run_id']


@pytest.mark.req('CHARACTER-EXTRACT')
def test_unfit_group_is_halved_before_the_task(tmp_path):
    repo, story, scenes = opened(tmp_path, group_words=5000)  # one group of two scenes
    session = session_of(repo, story)
    assert session.checkpoint['pending'] == [[scenes[0].id, scenes[1].id]]
    from storygen.authoring.blueprints import save_role_settings
    from storygen.providers.models import ProviderSettings, RoleSettings
    small = RoleSettings(provider=ProviderSettings(model='memory'), context_tokens=32768, max_input_chars=9000)
    save_role_settings(repo, story.id, 'memory', small, repo.get_story(story.id).revision)
    task = extract_task(repo, story.id)
    assert task['scene_ids'] == [scenes[0].id] and task['groups_total'] == 2


@pytest.mark.req('CHARACTER-EXTRACT')
def test_spent_calls_publish_a_partial_proposal(tmp_path):
    repo, story, scenes = opened(tmp_path)
    task = extract_task(repo, story.id)
    extract_result(repo, story.id, task['task_fingerprint'], answer(task), ORIGIN)  # the first group is read
    bound = session_of(repo, story).checkpoint['calls_bound']
    for _ in range(bound - 1):
        task = extract_task(repo, story.id)
        assert task['done'] is False and task['scene_ids'] == [scenes[1].id]
        with pytest.raises(ChatStageRejected):
            extract_result(repo, story.id, task['task_fingerprint'], 'не JSON', ORIGIN)
    task = extract_task(repo, story.id)
    assert task['done'] is True
    run = repo.get_run(task['run_id'])
    proposal = run.checkpoint['proposal']
    assert proposal['partial'] is True and proposal['calls'] == bound
    assert scenes[1].id in [item['scene_id'] for item in proposal['skipped_scenes']]
    assert run.request.external_origin == ORIGIN  # the chat that read the first group


@pytest.mark.req('CHARACTER-EXTRACT')
def test_routes(tmp_path):
    repo, story, _ = book(tmp_path, [MARKO])
    client = client_of(tmp_path)
    base = f'/api/stories/{story.id}/character-extract'
    missing = client.get(base + '/chat-task')
    assert missing.status_code == 404 and missing.json()['detail'] == NO_SESSION
    fingerprint = extract_plan(repo, story.id, executor='chat')['plan_fingerprint']
    assert client.post(base + '/chat-session', json={'extract_plan_fingerprint': fingerprint}).status_code == 200
    task = client.get(base + '/chat-task').json()
    origin = {'client': 'Claude', 'model': None}
    bad = client.post(base + '/chat-result', json={'task_fingerprint': task['task_fingerprint'], 'text': 'не JSON',
                                                   'external_origin': origin})
    assert bad.status_code == 422 and bad.json()['violations']
    stale = client.post(base + '/chat-result', json={'task_fingerprint': '0' * 64, 'text': '{}', 'external_origin': origin})
    assert stale.status_code == 409
    done = client.post(base + '/chat-result', json={'task_fingerprint': task['task_fingerprint'], 'text': answer(task),
                                                    'external_origin': origin})
    assert done.status_code == 200 and done.json()['done'] is True


@pytest.mark.req('CHARACTER-EXTRACT')
def test_queue_refuses_external_origin(tmp_path):
    from storygen.generation.worker import RunCoordinator
    from storygen.run_models import RunRequest
    repo, story, _ = book(tmp_path, [MARKO])
    coordinator = RunCoordinator(repo, lambda settings: None)
    with pytest.raises(ValueError, match='external_origin'):
        coordinator.enqueue(RunRequest(story_id=story.id, mode='character_extract', external_origin=ORIGIN), 'r-1')
