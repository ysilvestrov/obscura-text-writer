"""LOCATION-ENTRIES §5: the chat session of the pass over places — opened by scope, read with the scene plans pinned,
parsed with the places schema, applied with the `e<N>` map and published as a `places` proposal, as the queue run."""
import json
import re

import pytest

from storygen.application.chat_extract import extract_result, extract_task, open_session, session_summary
from storygen.application.chat_stages import ChatStageRejected
from storygen.characters.extract import EXTRACT_SCHEMA
from storygen.characters.extract_accept import current_proposal
from storygen.characters.extract_plan import EXTRACT_PLAN_CHANGED, EXTRACT_PROSE_CHANGED, extract_plan
from storygen.domain import ExternalOrigin, RevisionConflict
from storygen.storage import locations as store
from tests.application.test_chat_extract_session import client_of
from tests.generation.test_extract_run import PLACES, places_book, prose
from tests.generation.test_memory_build import written_book
from tests.generation.test_place_setting_run import local_role

ORIGIN = ExternalOrigin(client='Claude', model='claude-test')


def seen(repo, story, scope='places'):
    """The fingerprint of the chat plan the author saw for `scope`."""
    return extract_plan(repo, story.id, 1000, executor='chat', scope=scope)['plan_fingerprint']


def opened(tmp_path):
    repo, story, scenes, kitchen = places_book(tmp_path)
    summary = open_session(repo, story.id, group_words=1000, plan_fingerprint=seen(repo, story), scope='places')
    return repo, story, scenes, kitchen, summary


@pytest.mark.req('LOCATION-ENTRIES')
def test_places_session_reads_a_plan_only_scene_and_publishes_a_places_proposal(tmp_path):
    repo, story, (s1, s2), kitchen, summary = opened(tmp_path)
    assert (summary['continued'], summary['groups_total'], summary['groups_left']) == (False, 1, 1)
    task = extract_task(repo, story.id)
    assert task['scene_ids'] == [s1.id, s2.id]
    assert 'Кухня: дубовий стіл біля вікна.' in task['material']  # the plan of s2, which has no prose
    done = extract_result(repo, story.id, task['task_fingerprint'], PLACES, ORIGIN)
    found = current_proposal(repo, story.id)
    assert done == {'done': True, 'run_id': found['run_id']}
    run = repo.get_run(found['run_id'])
    assert (run.state, run.request.extract_scope, run.request.external_origin) == ('completed', 'places', ORIGIN)
    result = found['proposal']
    assert (found['scope'], result['scope']) == ('places', 'places')
    plan = repo.get_version(s2.heads['plan'])
    assert result['source']['scenes'][s2.id] == {'version_id': None, 'sha256': None, 'plan_version_id': plan.id,
                                                 'plan_sha256': plan.sha256}
    assert [(row['id'], row['scene_id'], row['card_id'], row['aspect'], row['source'], row['selected'])
            for row in result['entries']] == [('pe1', s1.id, kitchen, 'floor', 'prose', True),
                                              ('pe2', s2.id, kitchen, 'furniture', 'plan', False)]
    assert (result['conflicts'], result['cards'], result['casts'], result['calls']) == ([], [], [], 1)


@pytest.mark.req('LOCATION-ENTRIES')
def test_places_session_refuses_an_answer_of_the_character_schema(tmp_path):
    repo, story, (s1, _), _, _ = opened(tmp_path)
    task = extract_task(repo, story.id)
    characters = json.dumps({'new_cards': [], 'card_updates': [], 'scenes': [], 'protagonist_candidates': []})
    with pytest.raises(ChatStageRejected, match=re.escape(EXTRACT_SCHEMA)):
        extract_result(repo, story.id, task['task_fingerprint'], characters, ORIGIN)
    assert current_proposal(repo, story.id) is None
    assert session_summary(repo, story.id)['rejected_in_row'] == 1


@pytest.mark.req('LOCATION-ENTRIES')
def test_places_session_after_a_scene_plan_changed_opens_anew(tmp_path):
    """Review focus 5: the changed plan head changes the fingerprint; the old session is not continued."""
    repo, story, (_, s2), _, first = opened(tmp_path)
    before = seen(repo, story)
    repo.update_scene_plan(s2.id, 'Кухня: сосновий стіл.', repo.get_scene(s2.id).revision)
    with pytest.raises(RevisionConflict, match=re.escape(EXTRACT_PROSE_CHANGED)):
        extract_task(repo, story.id)  # the pinned plan of a scene still to read moved
    after = seen(repo, story)
    assert after != before
    with pytest.raises(RevisionConflict, match=re.escape(EXTRACT_PLAN_CHANGED)):
        open_session(repo, story.id, group_words=1000, plan_fingerprint=before, scope='places')
    again = open_session(repo, story.id, group_words=1000, plan_fingerprint=after, scope='places')
    assert (again['continued'], again['groups_left']) == (False, 1)
    assert again['session_id'] != first['session_id']
    assert 'Кухня: сосновий стіл.' in extract_task(repo, story.id)['material']


@pytest.mark.req('LOCATION-ENTRIES')
def test_session_continues_only_with_the_same_scope(tmp_path):
    repo, story, _, _, places = opened(tmp_path)
    same = open_session(repo, story.id, group_words=1000, plan_fingerprint=seen(repo, story), scope='places')
    assert (same['continued'], same['session_id']) == (True, places['session_id'])
    every = open_session(repo, story.id, group_words=1000, plan_fingerprint=seen(repo, story, 'all'))
    assert every['continued'] is False and every['session_id'] != places['session_id']
    assert session_summary(repo, story.id)['scope'] == 'all'
    back = open_session(repo, story.id, group_words=1000, plan_fingerprint=seen(repo, story), scope='places')
    assert back['continued'] is False and back['session_id'] not in (places['session_id'], every['session_id'])


@pytest.mark.req('LOCATION-ENTRIES')
def test_places_fingerprint_does_not_open_a_session_of_all(tmp_path):
    repo, story, _, _ = places_book(tmp_path)
    with pytest.raises(RevisionConflict, match=re.escape(EXTRACT_PLAN_CHANGED)):
        open_session(repo, story.id, group_words=1000, plan_fingerprint=seen(repo, story))


@pytest.mark.req('LOCATION-ENTRIES')
def test_route_opens_a_places_session_and_the_preview_names_its_scope(tmp_path):
    repo, story, _, _ = places_book(tmp_path)
    client = client_of(tmp_path)
    base = f'/api/stories/{story.id}/character-extract'
    opened = client.post(f'{base}/chat-session', json={'group_words': 1000, 'scope': 'places',
                                                        'extract_plan_fingerprint': seen(repo, story)})
    assert opened.status_code == 200, opened.text
    preview = client.post(f'{base}/preview', json={'group_words': 1000, 'scope': 'places', 'executor': 'chat'}).json()
    assert preview['chat_session']['scope'] == 'places' and preview['chat_session']['session_id'] == opened.json()['session_id']
    assert client.post(f'{base}/chat-session', json={'scope': 'rooms', 'extract_plan_fingerprint': '0' * 64}).status_code == 422


@pytest.mark.req('LOCATION-ENTRIES')
def test_places_session_translates_same_as_of_an_earlier_group(tmp_path):
    """The second task's catalogue numbers the first group's entry `e1`; its answer is applied with that map."""
    repo, story, scenes = written_book(tmp_path, [prose(600, 'Оля сиділа на кухні.'),
                                                  prose(600, 'Біля вікна стояв стіл з дуба.')], memory_role=local_role())
    repo.update_scene_plan(scenes[0].id, 'Кухня: дубовий стіл.', repo.get_scene(scenes[0].id).revision)
    with repo.write_transaction() as db:
        (kitchen,) = store.ensure_locations(db, story.id, [('Кухня',)])
    s1, s2 = scenes
    open_session(repo, story.id, group_words=1000, plan_fingerprint=seen(repo, story), scope='places')
    first = extract_task(repo, story.id)
    assert first['scene_ids'] == [s1.id]
    extract_result(repo, story.id, first['task_fingerprint'], json.dumps({'entries': [
        {'scene': 's1', 'place': 'l1', 'aspect': 'furniture', 'text': 'дубовий стіл', 'quote': 'дубовий стіл',
         'same_as': None, 'source': 'plan'}]}, ensure_ascii=False), ORIGIN)
    second = extract_task(repo, story.id)
    assert 'l1: Кухня\n  e1: furniture: дубовий стіл (з плану)' in second['material']
    extract_result(repo, story.id, second['task_fingerprint'], json.dumps({'entries': [
        {'scene': 's2', 'place': 'l1', 'aspect': 'furniture', 'text': 'стіл з дуба', 'quote': 'стояв стіл з дуба',
         'same_as': 'e1', 'source': 'prose'}]}, ensure_ascii=False), ORIGIN)
    result = current_proposal(repo, story.id)['proposal']
    assert result['entries'] == [{
        'id': 'pe1', 'scene_id': s2.id, 'card_id': kitchen, 'path': 'Кухня', 'aspect': 'furniture',
        'text': 'стіл з дуба', 'quote': 'стояв стіл з дуба', 'source': 'prose', 'selected': True,
        'sources': [{'scene_id': s2.id, 'quote': 'стояв стіл з дуба', 'kind': 'prose'},
                    {'scene_id': s1.id, 'quote': 'дубовий стіл', 'kind': 'plan'}]}]
    assert (result['entries_repeats'], result['entries_dropped']) == (1, 0)
