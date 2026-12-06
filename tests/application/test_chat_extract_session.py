"""CHARACTER-EXTRACT-S17: the chat character search session — open, continue, replace, refusals."""
import pytest
from fastapi.testclient import TestClient

from storygen.application.chat_extract import load_session, open_session, save_session
from storygen.characters.extract_plan import EXTRACT_PLAN_CHANGED, NO_PROSE, extract_plan
from storygen.domain import RevisionConflict
from storygen.generation.dependencies import save_manual_prose
from tests.characters.test_extract_plan_chat import WORDS, book



def fingerprint(repo, story, scene_range=None, group_words=1000):
    return extract_plan(repo, story.id, group_words, scene_range=scene_range, executor='chat')['plan_fingerprint']


def two_groups(tmp_path):
    repo, story, scenes = book(tmp_path, [WORDS, WORDS, WORDS])
    return repo, story, scenes


def accept_first_group(repo, story):
    """Stand in for an accepted chat answer: the first pending group leaves the session."""
    with repo.write_transaction() as db:
        session = load_session(db, story.id)
        checkpoint = dict(session.checkpoint, pending=session.checkpoint['pending'][1:])
        save_session(db, session.model_copy(update={'checkpoint': checkpoint, 'groups_done': 1}), session.revision)


@pytest.mark.req('CHARACTER-EXTRACT')
def test_open_creates_a_session_in_any_mode(tmp_path):
    repo, story, scenes = two_groups(tmp_path)
    opened = open_session(repo, story.id, group_words=1000, plan_fingerprint=fingerprint(repo, story))
    assert opened['continued'] is False and opened['done'] is False and opened['run_id'] is None
    assert (opened['groups_total'], opened['groups_left']) == (3, 3)
    with repo.db.connection() as db:
        session = load_session(db, story.id)
    assert session.id == opened['session_id'] and 'cost_nanos' not in session.checkpoint
    assert session.checkpoint['pending'] == [[s.id] for s in scenes] and session.rejected_in_row == 0


@pytest.mark.req('CHARACTER-EXTRACT')
def test_reopen_same_range_continues(tmp_path):
    repo, story, _ = two_groups(tmp_path)
    first = open_session(repo, story.id, group_words=1000, plan_fingerprint=fingerprint(repo, story))
    accept_first_group(repo, story)
    again = open_session(repo, story.id, group_words=1000, plan_fingerprint=fingerprint(repo, story))
    assert again['continued'] is True and again['session_id'] == first['session_id']
    assert (again['groups_total'], again['groups_left']) == (3, 2)


@pytest.mark.req('CHARACTER-EXTRACT')
def test_restart_replaces(tmp_path):
    repo, story, _ = two_groups(tmp_path)
    first = open_session(repo, story.id, group_words=1000, plan_fingerprint=fingerprint(repo, story))
    accept_first_group(repo, story)
    fresh = open_session(repo, story.id, group_words=1000, plan_fingerprint=fingerprint(repo, story), restart=True)
    assert fresh['continued'] is False and fresh['session_id'] != first['session_id'] and fresh['groups_left'] == 3


@pytest.mark.req('CHARACTER-EXTRACT')
def test_other_range_replaces(tmp_path):
    repo, story, scenes = two_groups(tmp_path)
    open_session(repo, story.id, group_words=1000, plan_fingerprint=fingerprint(repo, story))
    span = (scenes[0].id, scenes[1].id)
    narrow = open_session(repo, story.id, from_scene_id=span[0], until_scene_id=span[1], group_words=1000,
                          plan_fingerprint=fingerprint(repo, story, span))
    assert narrow['continued'] is False and narrow['groups_left'] == 2


@pytest.mark.req('CHARACTER-EXTRACT')
def test_done_session_is_replaced(tmp_path):
    repo, story, _ = two_groups(tmp_path)
    first = open_session(repo, story.id, group_words=1000, plan_fingerprint=fingerprint(repo, story))
    with repo.write_transaction() as db:
        session = load_session(db, story.id)
        save_session(db, session.model_copy(update={'done': True, 'run_id': 'run-1'}), session.revision)
    again = open_session(repo, story.id, group_words=1000, plan_fingerprint=fingerprint(repo, story))
    assert again['continued'] is False and again['session_id'] != first['session_id']


@pytest.mark.req('CHARACTER-EXTRACT')
def test_changed_plan_is_409(tmp_path):
    repo, story, scenes = two_groups(tmp_path)
    old = fingerprint(repo, story)
    save_manual_prose(repo, scenes[0].id, 'Інший текст.', repo.get_scene(scenes[0].id).revision)
    with pytest.raises(RevisionConflict, match=EXTRACT_PLAN_CHANGED):
        open_session(repo, story.id, group_words=1000, plan_fingerprint=old)


@pytest.mark.req('CHARACTER-EXTRACT')
def test_not_ready_plan_is_refused(tmp_path):
    repo, story, _ = book(tmp_path, ['', ''])
    with pytest.raises(ValueError, match=NO_PROSE):
        open_session(repo, story.id, plan_fingerprint=fingerprint(repo, story, group_words=5000))


@pytest.mark.req('CHARACTER-EXTRACT')
def test_save_session_is_compare_and_swap(tmp_path):
    repo, story, _ = two_groups(tmp_path)
    open_session(repo, story.id, group_words=1000, plan_fingerprint=fingerprint(repo, story))
    with repo.write_transaction() as db:
        session = load_session(db, story.id)
        save_session(db, session, session.revision)
    with pytest.raises(RevisionConflict), repo.write_transaction() as db:
        save_session(db, session, session.revision)


def client_of(path):
    from storygen.web.app import AppSettings, create_app
    return TestClient(create_app(AppSettings(data_dir=path)), base_url='http://127.0.0.1:8765')


@pytest.mark.req('CHARACTER-EXTRACT')
def test_route_opens_session(tmp_path):
    repo, story, _ = two_groups(tmp_path)
    client = client_of(tmp_path)
    url = f'/api/stories/{story.id}/character-extract/chat-session'
    ok = client.post(url, json={'group_words': 1000, 'extract_plan_fingerprint': fingerprint(repo, story)})
    assert ok.status_code == 200 and ok.json()['groups_left'] == 3
    assert client.post(url, json={'group_words': 1000, 'extract_plan_fingerprint': '0' * 64}).status_code == 409
    assert client.post(url, json={'from_scene_id': 'x', 'extract_plan_fingerprint': '0' * 64}).status_code == 422
    empty, empty_story, _ = book(tmp_path / 'empty', [''])
    refused = client_of(tmp_path / 'empty').post(f'/api/stories/{empty_story.id}/character-extract/chat-session',
                                                 json={'extract_plan_fingerprint': fingerprint(empty, empty_story, group_words=5000)})
    assert refused.status_code == 400 and NO_PROSE in refused.json()['detail']


@pytest.mark.req('CHARACTER-EXTRACT')
def test_chat_task_routes_are_guarded_for_long_prose():
    from storygen.web.long_prose_guard import GENERATIVE_GET
    assert {'/api/stories/{story_id}/character-extract/chat-task', '/api/stories/{story_id}/memory/chat-task'} <= GENERATIVE_GET
