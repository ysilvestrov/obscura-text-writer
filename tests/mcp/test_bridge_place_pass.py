"""LOCATION-ENTRIES §5: the pass over places from the chat — `start_run(action=character_extract, scope=…)`,
`open_character_search(scope=…)`, the proposal's scope, entries and conflicts in `get_run`, and accepting chosen entries
with `accept_character_proposal(entries, conflicts)`, through the real Obscura app."""
import json

import pytest

pytest.importorskip('mcp')

from storygen.characters.extract_plan import extract_plan  # noqa: E402
from storygen.mcp.bridge import BRIDGE_HEADERS, build_server  # noqa: E402
from storygen.storage.locations import locations_view  # noqa: E402

from tests.generation.test_extract_run import PLACES, places_book  # noqa: E402
from tests.mcp.test_bridge import call, obscura, text  # noqa: E402
from tests.mcp.test_bridge_settings import ok  # noqa: E402


def setup(tmp_path):
    """`places_book`: s1 with prose in the kitchen, s2 with no prose and a plan about the kitchen; the card «Кухня»."""
    _, story, scenes, kitchen = places_book(tmp_path / 'data')
    app, http = obscura(tmp_path)
    http.headers.update(BRIDGE_HEADERS)
    return app, build_server(http), app.state.repo, story, scenes, kitchen


@pytest.mark.req('LOCATION-ENTRIES')
def test_start_run_of_the_pass_over_places(tmp_path):
    app, server, repo, story, scenes, _ = setup(tmp_path)
    args = {'story_id': story.id, 'action': 'character_extract', 'group_words': 1000, 'scope': 'places'}
    preview = ok(call(server, 'start_run', args))['preview']
    assert (preview['ready'], preview['scope'], preview['scenes_count']) == (True, 'places', 2)
    assert preview['plan_fingerprint'] == extract_plan(repo, story.id, 1000, scope='places')['plan_fingerprint']
    started = ok(call(server, 'start_run', {**args, 'confirm': True, 'plan_fingerprint': preview['plan_fingerprint']}))
    run = app.state.coordinator.get_run(started['run_id'])
    assert (run.request.extract_scope, run.request.extract_plan_fingerprint) == ('places', preview['plan_fingerprint'])
    assert ok(call(server, 'get_run', {'run_id': run.id}))['character_extract']['scope'] == 'places'


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('scope', [{}, {'scope': 'all'}], ids=['none', 'all'])
def test_start_run_of_all_is_the_search_of_before(tmp_path, scope):
    """`scope='all'` and no scope both send no scope: the plan, the request and the preview of before LOCATION-ENTRIES."""
    app, server, repo, story, _, _ = setup(tmp_path)
    every = extract_plan(repo, story.id, 1000)['plan_fingerprint']
    args = {'story_id': story.id, 'action': 'character_extract', 'group_words': 1000, **scope}
    preview = ok(call(server, 'start_run', args))['preview']
    assert (preview['scope'], preview['plan_fingerprint'], preview['scenes_count']) == ('all', every, 1)
    started = ok(call(server, 'start_run', {**args, 'confirm': True, 'plan_fingerprint': every}))
    run = app.state.coordinator.get_run(started['run_id'])
    assert 'extract_scope' not in run.request.model_dump() and run.request.extract_scope == 'all'
    assert ok(call(server, 'get_run', {'run_id': run.id}))['character_extract']['scope'] == 'all'


@pytest.mark.req('LOCATION-ENTRIES')
def test_pass_over_places_by_the_chat_from_preview_to_acceptance(tmp_path):
    app, server, repo, story, (s1, s2), kitchen = setup(tmp_path)
    args = {'story_id': story.id, 'group_words': 1000, 'scope': 'places'}
    preview = ok(call(server, 'open_character_search', args))['preview']
    assert (preview['scope'], preview['scenes_count'], preview['chat_session']) == ('places', 2, None)
    opened = ok(call(server, 'open_character_search', {**args, 'confirm': True, 'plan_fingerprint': preview['plan_fingerprint']}))
    assert opened['session']['groups_left'] == 1
    shown = ok(call(server, 'open_character_search', args))['preview']['chat_session']
    assert (shown['scope'], shown['session_id']) == ('places', opened['session']['session_id'])
    task = ok(call(server, 'get_stage_task', {'stage': 'character_extract', 'story_id': story.id}))
    assert task['scene_ids'] == [s1.id, s2.id] and 'Кухня: дубовий стіл біля вікна.' in task['material']
    saved = ok(call(server, 'save_stage_result', {'stage': 'character_extract', 'story_id': story.id,
                                                  'task_fingerprint': task['task_fingerprint'], 'result': PLACES}))
    block = ok(call(server, 'get_run', {'run_id': saved['run_id']}))['character_extract']
    assert (block['scope'], block['proposal_scope'], block['proposal']['scope']) == ('places', 'places', 'places')
    proposal = block['proposal']
    assert [(row['id'], row['aspect'], row['text'], row['source'], row['selected']) for row in proposal['entries']] == [
        ('pe1', 'floor', 'плитка', 'prose', True), ('pe2', 'furniture', 'дубовий стіл', 'plan', False)]
    assert (proposal['conflicts'], proposal['cards'], proposal['casts']) == ([], [], [])
    accept = {'story_id': story.id, 'run_id': saved['run_id'], 'fingerprint': proposal['fingerprint'], 'entries': ['pe1'],
              'conflicts': []}
    dry = ok(call(server, 'accept_character_proposal', accept))
    assert dry['accepted'] is False and dry['preview']['changed_location_ids'] == [kitchen]
    assert locations_view(repo, story.id)['locations'][0]['entries'] == []  # the dry run wrote nothing
    done = ok(call(server, 'accept_character_proposal', {**accept, 'confirm': True}))
    assert done['accepted'] is True and done['result']['changed_location_ids'] == [kitchen]
    card, = locations_view(repo, story.id)['locations']
    assert [(row['aspect'], row['text'], row['origin']) for row in card['entries']] == [('floor', 'плитка', 'model')]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_conflict_of_the_pass_is_shown_and_accepted_with_its_entry(tmp_path):
    """A plan of s2 says the kitchen floor is linoleum, the prose of s1 says tiles: the plan item is a conflict with the
    prose entry of the same proposal, accepted only together with it."""
    app, server, repo, story, (s1, s2), kitchen = setup(tmp_path)
    repo.update_scene_plan(s2.id, 'Кухня: на підлозі лінолеум.', repo.get_scene(s2.id).revision)
    answer = json.dumps({'scenes': [{'scene': 's1', 'locations': ['l1']}], 'entries': [
        {'scene': 's1', 'place': 'l1', 'aspect': 'floor', 'text': 'плитка', 'quote': 'Плитка на підлозі блищала',
         'same_as': None, 'source': 'prose'},
        {'scene': 's2', 'place': 'l1', 'aspect': 'floor', 'text': 'лінолеум', 'quote': 'на підлозі лінолеум',
         'same_as': None, 'source': 'plan'}]}, ensure_ascii=False)
    args = {'story_id': story.id, 'group_words': 1000, 'scope': 'places'}
    seen = ok(call(server, 'open_character_search', args))['preview']['plan_fingerprint']
    ok(call(server, 'open_character_search', {**args, 'confirm': True, 'plan_fingerprint': seen}))
    task = ok(call(server, 'get_stage_task', {'stage': 'character_extract', 'story_id': story.id}))
    saved = ok(call(server, 'save_stage_result', {'stage': 'character_extract', 'story_id': story.id,
                                                  'task_fingerprint': task['task_fingerprint'], 'result': answer}))
    proposal = ok(call(server, 'get_run', {'run_id': saved['run_id']}))['character_extract']['proposal']
    assert [(row['id'], row['text']) for row in proposal['entries']] == [('pe1', 'плитка')]
    assert [(row['id'], row['scene_id'], row['aspect'], row['text'], row['source']) for row in proposal['conflicts']] == [
        ('pc1', s2.id, 'floor', 'лінолеум', 'plan')]
    assert proposal['conflicts'][0]['actions'] == ['keep', 'replace', 'both', 'from_scene']
    assert proposal['not_offered'] == []
    accept = {'story_id': story.id, 'run_id': saved['run_id'], 'fingerprint': proposal['fingerprint'], 'confirm': True}
    shown = ok(call(server, 'accept_character_proposal', {**accept, 'confirm': False, 'conflicts': ['pc1'], 'entries': ['pe1'],
                                                          'resolutions': {'pc1': {'action': 'from_scene'}}}))
    assert shown['preview']['applied'] == [{'kind': 'entry', 'id': 'pe1'}, {'kind': 'conflict', 'id': 'pc1'}]
    refused = ok(call(server, 'accept_character_proposal', {**accept, 'confirm': False, 'declined': ['pe1']}))
    assert (refused['preview']['applied'], refused['preview']['changed_location_ids']) == ([], [kitchen])
    done = ok(call(server, 'accept_character_proposal', {**accept, 'entries': ['pe1'], 'conflicts': ['pc1']}))
    assert done['result']['changed_location_ids'] == [kitchen]
    card, = locations_view(repo, story.id)['locations']
    assert [(row['aspect'], row['text']) for row in card['entries']] == [('floor', 'плитка')]
    assert [(row['aspect'], row['text'], row['origin'], row['scene_id'], row['entry_id']) for row in card['conflicts']] == [
        ('floor', 'лінолеум', 'model', s2.id, card['entries'][0]['id'])]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_moved_places_session_is_reopened_with_its_scope(tmp_path):
    """The refusal of a session whose unread scene moved names the scope to open it with again: a plain
    `open_character_search` would open the character search, not the pass over places."""
    app, server, repo, story, (_, s2), _ = setup(tmp_path)
    args = {'story_id': story.id, 'group_words': 1000, 'scope': 'places'}
    preview = ok(call(server, 'open_character_search', args))['preview']
    ok(call(server, 'open_character_search', {**args, 'confirm': True, 'plan_fingerprint': preview['plan_fingerprint']}))
    repo.update_scene_plan(s2.id, 'Кухня: сосновий стіл.', repo.get_scene(s2.id).revision)
    result = call(server, 'get_stage_task', {'stage': 'character_extract', 'story_id': story.id})
    assert result.is_error
    assert text(result) == (
        "Error executing tool get_stage_task: Проза сцени, яку пошук ще не прочитав, змінилася: відкрийте пошук заново — "
        "open_character_search(scope='places') без confirm, згода автора, потім з confirm=true, plan_fingerprint і restart=true")
