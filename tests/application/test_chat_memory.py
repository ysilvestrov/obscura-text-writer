"""CHARACTER-EXTRACT-S19 (ONBOARDING-CLAUDE §3а): the chat builds the memory of a range scene by scene."""
import re

import pytest

from storygen.application.chat_memory import CAST_FIRST, load_limit, memory_task, note_memory_answer, set_limit
from storygen.domain import RevisionConflict
from storygen.run_models import RANGE_STRANGER, RANGE_TRASHED
from storygen.storage.repository import Repository
from storygen.web.bridge_marker import BRIDGE_HEADER
from tests.application.test_chat_extract_session import client_of
from tests.generation.test_memory_build import with_cards
from tests.onboarding.helpers import imported_book

PROSE = ['Марко махнув їй з човна, і Олена засміялася.', 'Олена чекала на пірсі до вечора.', 'Ніч упала на море.']


def three(tmp_path, texts=PROSE):
    repo = Repository(tmp_path)
    story, scenes = imported_book(repo, [(f'Розділ {i + 1}', text, len(text.split())) for i, text in enumerate(texts)])
    return repo, story, scenes


def remember_first(repo, scenes):
    """A real memory of the first scene: the next scene's task is built over it."""
    from tests.onboarding.helpers import current_memory
    current_memory(repo, scenes[0], fact='Марко пливе до Олени.', quote='Марко махнув їй з човна')


def keep(repo, story, scene):
    """A valid memory head (`test_memory_build.give_memory`)."""
    from tests.generation.test_memory_build import give_memory
    give_memory(repo, story, scene)


@pytest.mark.req('CHARACTER-EXTRACT')
def test_next_task_is_first_scene_without_memory(tmp_path):
    repo, story, scenes = three(tmp_path)
    remember_first(repo, scenes)
    task = memory_task(repo, story.id)
    assert task['scene_id'] == scenes[1].id and task['stage'] == 'memory' and task['done'] is False
    assert (task['remaining'], task['total']) == (2, 3) and task['instructions'] and task['task_fingerprint']


@pytest.mark.req('CHARACTER-EXTRACT')
def test_limit_stops_at_until(tmp_path):
    repo, story, scenes = three(tmp_path)
    out = set_limit(repo, story.id, scenes[1].id, 0)
    assert out['until_scene_id'] == scenes[1].id and out['revision'] == 1
    keep(repo, story, scenes[0])
    keep(repo, story, scenes[1])
    assert memory_task(repo, story.id) == {'story_id': story.id, 'stage': 'memory', 'done': True, 'remaining': 0, 'total': 2,
                                           'place_setting_scene_ids': []}


@pytest.mark.req('CHARACTER-EXTRACT')
def test_target_advances_after_accept(tmp_path):
    repo, story, scenes = three(tmp_path)
    with_cards(repo, story, 'Марко')  # accepted cards; the cast of the scenes is still empty
    out = set_limit(repo, story.id, None, 0)
    assert out['cast_changed'] == [scenes[0].id] and repo.get_scene(scenes[0].id).character_ids == ['c0']
    assert memory_task(repo, story.id)['scene_id'] == scenes[0].id
    remember_first(repo, scenes)
    assert memory_task(repo, story.id)['scene_id'] == scenes[1].id


@pytest.mark.req('CHARACTER-EXTRACT')
def test_cast_mismatch_is_409(tmp_path):
    repo, story, scenes = three(tmp_path, PROSE[:2])
    keep(repo, story, scenes[0])
    keep(repo, story, scenes[1])
    with_cards(repo, story, 'Марко')
    with pytest.raises(RevisionConflict, match=re.escape(CAST_FIRST)):
        memory_task(repo, story.id)
    set_limit(repo, story.id, None, 0)
    assert memory_task(repo, story.id)['scene_id'] == scenes[0].id


@pytest.mark.req('CHARACTER-EXTRACT')
def test_scene_without_prose_is_refused(tmp_path):
    repo, story, scenes = three(tmp_path, PROSE[:1])
    from storygen.domain import SceneCreate
    repo.create_scene(story.id, SceneCreate(title='Порожній'))
    keep(repo, story, scenes[0])
    with pytest.raises(ValueError):
        memory_task(repo, story.id)


@pytest.mark.req('CHARACTER-EXTRACT')
def test_bad_limits_are_refused(tmp_path):
    repo, story, scenes = three(tmp_path)
    from storygen.authoring.trash import trash_scene
    trash_scene(repo, story.id, scenes[2].id, repo.get_scene(scenes[2].id).revision)
    with pytest.raises(ValueError, match=RANGE_TRASHED):
        set_limit(repo, story.id, scenes[2].id, 0)
    other, _ = imported_book(repo, [('Інший', 'Текст іншої книги.', 3)], title='Інша')
    with pytest.raises(ValueError, match=RANGE_STRANGER):
        set_limit(repo, story.id, repo.list_scenes(other.id)[0].id, 0)
    set_limit(repo, story.id, None, 0)
    with pytest.raises(RevisionConflict):
        set_limit(repo, story.id, None, 0)


@pytest.mark.req('CHARACTER-EXTRACT')
def test_rejections_count_only_with_a_limit(tmp_path):
    repo, story, _ = three(tmp_path)
    note_memory_answer(repo, story.id, accepted=False)
    assert load_limit(repo, story.id).rejected_in_row == 0
    set_limit(repo, story.id, None, 0)
    note_memory_answer(repo, story.id, accepted=False)
    note_memory_answer(repo, story.id, accepted=False)
    assert load_limit(repo, story.id).rejected_in_row == 2
    note_memory_answer(repo, story.id, accepted=True)
    assert load_limit(repo, story.id).rejected_in_row == 0


@pytest.mark.req('CHARACTER-EXTRACT')
def test_routes(tmp_path):
    repo, story, scenes = three(tmp_path)
    client = client_of(tmp_path)
    base = f'/api/stories/{story.id}'
    assert client.get(base + '/chat-memory').json() == {'until_scene_id': None, 'revision': 0, 'rejected_in_row': 0}
    assert client.put(base + '/chat-memory', json={'until_scene_id': scenes[1].id, 'expected_revision': 0}).status_code == 200
    assert client.put(base + '/chat-memory', json={'until_scene_id': None, 'expected_revision': 0}).status_code == 409
    task = client.get(base + '/memory/chat-task').json()
    assert task['scene_id'] == scenes[0].id and task['total'] == 2
    bad = client.post(f'/api/scenes/{scenes[0].id}/chat-result/memory',
                      json={'task_fingerprint': task['task_fingerprint'], 'text': 'не JSON',
                            'external_origin': {'client': 'Claude'}})
    assert bad.status_code == 422 and client.get(base + '/chat-memory').json()['rejected_in_row'] == 1


@pytest.mark.req('CHARACTER-EXTRACT')
def test_obscura_mode_gives_no_chat_task(tmp_path):
    repo, story, _ = three(tmp_path)
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        repo._save_story(db, repo._active_story(db, story.id).model_copy(update={'writing_mode': 'obscura'}))
    refused = client_of(tmp_path).get(f'/api/stories/{story.id}/memory/chat-task', headers={BRIDGE_HEADER: 'mcp'})
    assert refused.status_code == 409


@pytest.mark.req('CHARACTER-EXTRACT')
def test_obscura_mode_refusal_comes_before_the_task(tmp_path):
    from storygen.web.bridge_marker import OBSCURA_WRITES
    repo, story, _ = three(tmp_path)
    with_cards(repo, story, 'Марко')  # the task itself would be CAST_FIRST
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        repo._save_story(db, repo._active_story(db, story.id).model_copy(update={'writing_mode': 'obscura'}))
    refused = client_of(tmp_path).get(f'/api/stories/{story.id}/memory/chat-task', headers={BRIDGE_HEADER: 'mcp'})
    assert refused.status_code == 409 and OBSCURA_WRITES in refused.json()['detail']


@pytest.mark.req('CHARACTER-EXTRACT')
def test_empty_book_refuses_bad_limits(tmp_path):
    repo, story, scenes = three(tmp_path, PROSE[:1])
    from storygen.authoring.trash import trash_scene
    trash_scene(repo, story.id, scenes[0].id, repo.get_scene(scenes[0].id).revision)
    with pytest.raises(ValueError, match=RANGE_TRASHED):
        set_limit(repo, story.id, scenes[0].id, 0)
    other, _ = imported_book(repo, [('Інший', 'Текст іншої книги.', 3)], title='Інша')
    with pytest.raises(ValueError, match=RANGE_STRANGER):
        set_limit(repo, story.id, repo.list_scenes(other.id)[0].id, 0)


@pytest.mark.req('CHARACTER-EXTRACT')
def test_cast_follows_the_read_snapshot(tmp_path, monkeypatch):
    """The cast is inferred from the view read at the start: a change of the book after it refuses the write."""
    from storygen.generation.dependencies import save_manual_prose
    from storygen.storage import scene_cast
    repo, story, scenes = three(tmp_path)
    with_cards(repo, story, 'Марко')
    original = scene_cast.propose_cast

    def racing(view, cards):
        proposal = original(view, cards)
        save_manual_prose(repo, scenes[0].id, 'Олена сама.', repo.get_scene(scenes[0].id).revision)
        return proposal
    monkeypatch.setattr(scene_cast, 'propose_cast', racing)
    with pytest.raises(RevisionConflict):
        set_limit(repo, story.id, None, 0)
    assert repo.get_scene(scenes[0].id).character_ids == []


@pytest.mark.req('CHARACTER-EXTRACT')
def test_same_limit_keeps_rejections(tmp_path):
    """«Open Claude again» sets the same limit: the rejections in a row stay, as in the search session; another limit resets them."""
    repo, story, scenes = three(tmp_path)
    set_limit(repo, story.id, scenes[1].id, 0)
    note_memory_answer(repo, story.id, accepted=False)
    note_memory_answer(repo, story.id, accepted=False)
    set_limit(repo, story.id, scenes[1].id, 1)
    assert load_limit(repo, story.id).rejected_in_row == 2
    set_limit(repo, story.id, None, 2)
    assert load_limit(repo, story.id).rejected_in_row == 0


@pytest.mark.req('LOCATION-ENTRIES')
def test_memory_done_lists_place_setting_scenes(tmp_path):
    """LOCATION-ENTRIES (design §4.1): `done` carries the scenes up to the limit whose `place_setting` would run, in book
    order: «Ранок» and «Сад» (places, prose) are listed; «Ліс» between them (its setting already saved) is not."""
    from tests.storage.test_location_setting_store import PROSE as ROOM, apply, book, capture
    repo, story, living, kitchen = book(tmp_path)
    (garden,) = [s for s in repo.list_scenes(story.id) if s.title == 'Сад']
    for scene in (kitchen, garden):
        prose = repo.save_version(story.id, scene.id, 'manual', ROOM, [])
        repo.set_head(scene.id, 'prose', prose.id, repo.get_scene(scene.id).revision)
    set_limit(repo, story.id, None, 0)
    for scene in (living, kitchen, garden):
        keep(repo, story, scene)
    apply(repo, story, kitchen, [], capture(repo, story, kitchen))
    assert memory_task(repo, story.id) == {'story_id': story.id, 'stage': 'memory', 'done': True, 'remaining': 0, 'total': 3,
                                           'place_setting_scene_ids': [living.id, garden.id]}
