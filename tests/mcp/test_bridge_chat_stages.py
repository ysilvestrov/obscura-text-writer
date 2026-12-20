"""MCP-BRIDGE package 3: stage tasks and results from the chat through the real Obscura app (S41, S46)."""
import json

import pytest

pytest.importorskip('mcp')

from storygen.domain import ContentRating, SceneCreate, StoryCreate  # noqa: E402
from storygen.mcp.bridge import build_server  # noqa: E402

from tests.mcp.test_bridge import call, obscura, text  # noqa: E402
from tests.mcp.test_bridge_settings import ok, spy_writes  # noqa: E402
from tests.web.test_chat_stage_routes import MEMORY, PROSE  # noqa: E402


def scene_with_prose(tmp_path, prose=True):
    app, http = obscura(tmp_path)
    repo = app.state.repo
    story = repo.create_story(StoryCreate(title='Маяк', content_rating=ContentRating(sexual=0, violence=0, themes=0)))
    scene = repo.create_scene(story.id, SceneCreate(title='Туман', beats='Марта виявляє зламаний маяк.', character_ids=['marta']))
    if prose:
        version = repo.save_version(story.id, scene.id, 'manual', PROSE, [])
        repo.set_head(scene.id, 'prose', version.id, repo.get_scene(scene.id).revision)
    return app, http, repo, story, repo.get_scene(scene.id)


@pytest.mark.req('MCP-BRIDGE')
def test_unknown_stage_is_refused_without_request(tmp_path):
    app, http, repo, story, scene = scene_with_prose(tmp_path)
    requests = []
    original = http.request
    http.request = lambda method, url, **kwargs: requests.append(url) or original(method, url, **kwargs)
    server = build_server(http)
    for tool, arguments in (('get_stage_task', {'scene_id': scene.id, 'stage': 'draft'}),
                            ('save_stage_result', {'scene_id': scene.id, 'stage': 'prepare', 'task_fingerprint': 'a' * 64, 'result': '{}'})):
        result = call(server, tool, arguments)
        assert result.is_error and 'brief, edit, memory' in text(result)
    assert requests == []


@pytest.mark.req('MCP-BRIDGE')
def test_memory_round_trip_through_bridge(tmp_path):
    """MCP-BRIDGE-S41: the result goes as an object; the origin is the MCP client."""
    app, http, repo, story, scene = scene_with_prose(tmp_path)
    server = build_server(http, client_name='Claude Desktop')
    task = ok(call(server, 'get_stage_task', {'scene_id': scene.id, 'stage': 'memory'}))
    assert task['instructions'] and '[f000001]' in task['material'] and task['result_format'] == 'json'
    saved = ok(call(server, 'save_stage_result', {'scene_id': scene.id, 'stage': 'memory', 'task_fingerprint': task['task_fingerprint'],
                                                  'result': MEMORY, 'model': 'test-model'}))
    assert saved['state'] == 'completed' and repo.get_scene(scene.id).heads['memory'] == saved['version_id']
    origin = repo.get_version(saved['version_id']).external_origin
    assert (origin.client, origin.model) == ('Claude Desktop', 'test-model')


@pytest.mark.req('MCP-BRIDGE')
def test_violations_reach_the_chat(tmp_path):
    app, http, repo, story, scene = scene_with_prose(tmp_path)
    server = build_server(http)
    task = ok(call(server, 'get_stage_task', {'scene_id': scene.id, 'stage': 'memory'}))
    broken = json.loads(json.dumps(MEMORY))
    broken['core'] = [row for row in broken['core'] if row['slot'] != 'body']
    result = call(server, 'save_stage_result', {'scene_id': scene.id, 'stage': 'memory', 'task_fingerprint': task['task_fingerprint'],
                                                'result': json.dumps(broken, ensure_ascii=False)})
    assert result.is_error and '422' in text(result) and 'core.marta.body' in text(result)
    assert 'memory' not in repo.get_scene(scene.id).heads


@pytest.mark.req('MCP-BRIDGE')
def test_scene_context_carries_instructions(tmp_path):
    """MCP-BRIDGE-S46."""
    app, http, repo, story, scene = scene_with_prose(tmp_path)
    data = ok(call(build_server(http), 'get_scene_context', {'scene_id': scene.id}))
    assert data['instructions'] and data['instructions_error'] is None


@pytest.mark.req('MCP-BRIDGE')
def test_next_steps_suggests_memory_after_prose(tmp_path):
    app, http, repo, story, scene = scene_with_prose(tmp_path)
    writes = spy_writes(http)
    steps = text(call(build_server(http), 'next_steps', {'scene_id': scene.id}))
    assert "get_stage_task(stage='memory')" in steps
    assert writes == []


@pytest.mark.req('MEMORY-003')
def test_chat_memory_claims_are_bound_to_the_scene(tmp_path):
    """MEMORY-003-S09: the same chat memory from a new prose version of the scene keeps the claim IDs."""
    from storygen.memory.journal import load_memory
    EXTRA = chr(10) * 2 + 'За вікном стемніло.'  # a new paragraph after the quoted fragments
    app, http, repo, story, scene = scene_with_prose(tmp_path)
    server = build_server(http)

    def memory_ids():
        task = ok(call(server, 'get_stage_task', {'scene_id': scene.id, 'stage': 'memory'}))
        saved = ok(call(server, 'save_stage_result', {'scene_id': scene.id, 'stage': 'memory',
                                                      'task_fingerprint': task['task_fingerprint'], 'result': MEMORY}))
        journal = load_memory(repo.read_text(saved['version_id']))
        return journal.source_prose_ids[-1], [e.claim_id for e in journal.events if e.operation == 'add']
    first_prose, first = memory_ids()
    version = repo.save_version(story.id, scene.id, 'manual', PROSE + EXTRA, [])
    repo.set_head(scene.id, 'prose', version.id, repo.get_scene(scene.id).revision)
    second_prose, second = memory_ids()
    assert first and (first_prose, second_prose) == (scene.heads['prose'], version.id)
    assert second == first


def place_book(tmp_path, mode='chat'):
    """The location book of the stage tests behind the bridge: «Ранок» (Дім / Вітальня, prose), «Ліс», «Сад»."""
    from tests.storage.test_location_setting_store import book
    book(tmp_path / 'data')
    app, http = obscura(tmp_path)
    repo = app.state.repo
    (story,) = repo.list_stories()
    repo.update_writing_mode(story.id, mode, repo.get_story(story.id).revision)
    living, kitchen, garden = sorted(repo.list_scenes(story.id), key=lambda s: s.position)
    return app, http, repo, story, living


PARQUET = {'entries': [{'place': 'l2', 'aspect': 'floor', 'text': 'світлий паркет', 'quote': 'світлий паркет', 'same_as': None}]}


@pytest.mark.req('LOCATION-ENTRIES')
def test_place_setting_round_trip_through_bridge(tmp_path):
    app, http, repo, story, living = place_book(tmp_path)
    server = build_server(http, client_name='Claude Desktop')
    task = ok(call(server, 'get_stage_task', {'scene_id': living.id, 'stage': 'place_setting'}))
    assert task['material'].startswith('МІСЦЯ (місця сцени: Дім / Вітальня):') and task['result_format'] == 'json'
    saved = ok(call(server, 'save_stage_result', {'scene_id': living.id, 'stage': 'place_setting',
                                                  'task_fingerprint': task['task_fingerprint'], 'result': PARQUET}))
    assert saved == {'state': 'completed', 'revision': living.revision, 'added': 1, 'repeats': 0, 'conflicts': 0, 'dropped': 0,
                     'over_cap': 0, 'stale': False, 'dependent_scene_ids': [], 'warnings': []}


@pytest.mark.req('LOCATION-ENTRIES')
def test_place_setting_violations_reach_the_chat(tmp_path):
    app, http, repo, story, living = place_book(tmp_path)
    server = build_server(http)
    task = ok(call(server, 'get_stage_task', {'scene_id': living.id, 'stage': 'place_setting'}))
    result = call(server, 'save_stage_result', {'scene_id': living.id, 'stage': 'place_setting',
                                                'task_fingerprint': task['task_fingerprint'], 'result': {'entries': 5}})
    assert result.is_error and text(result) == ('Error executing tool save_stage_result: Obscura відповіла 422: '
                                                'Відповідь етапу обстановки не відповідає схемі\n'
                                                '{"violations": ["Відповідь етапу обстановки не відповідає схемі"]}')


def place_step(number, scene_id):
    return (f"{number}. Після пам’яті сцени запишіть сталу обстановку її місць у картки локацій: "
            f"get_stage_task(stage='place_setting', scene_id='{scene_id}') і save_stage_result.")


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('mode, memory_line, number', [('chat', 5, 5), ('author', 2, 3)])
def test_next_steps_suggests_place_setting_after_memory(tmp_path, mode, memory_line, number):
    app, http, repo, story, living = place_book(tmp_path, mode)
    writes = spy_writes(http)
    lines = text(call(build_server(http), 'next_steps', {'scene_id': living.id})).splitlines()
    assert "get_stage_task(stage='memory')" in lines[memory_line]
    assert lines[memory_line + 1:] == [place_step(number, living.id)]
    assert writes == []


@pytest.mark.req('LOCATION-ENTRIES')
def test_next_steps_has_no_place_setting_for_a_scene_without_places(tmp_path):
    app, http, repo, story, scene = scene_with_prose(tmp_path)
    steps = text(call(build_server(http), 'next_steps', {'scene_id': scene.id}))
    assert "get_stage_task(stage='memory')" in steps.splitlines()[-1] and 'place_setting' not in steps


@pytest.mark.req('LOCATION-ENTRIES')
def test_next_steps_has_no_place_setting_once_it_is_saved(tmp_path):
    app, http, repo, story, living = place_book(tmp_path)
    server = build_server(http)
    task = ok(call(server, 'get_stage_task', {'scene_id': living.id, 'stage': 'place_setting'}))
    ok(call(server, 'save_stage_result', {'scene_id': living.id, 'stage': 'place_setting',
                                          'task_fingerprint': task['task_fingerprint'], 'result': PARQUET}))
    assert 'place_setting' not in text(call(server, 'next_steps', {'scene_id': living.id}))


@pytest.mark.req('LOCATION-ENTRIES')
def test_next_steps_has_no_place_setting_task_in_obscura_mode(tmp_path):
    """The bridge refuses the chat's stage tasks in «obscura»: the waiting scene goes to the separate run instead."""
    app, http, repo, story, living = place_book(tmp_path, 'obscura')
    steps = text(call(build_server(http), 'next_steps', {'scene_id': living.id}))
    assert "get_stage_task(stage='place_setting'" not in steps
    assert steps.splitlines()[-1] == ("5. Сцени, що чекають на обстановку місць (1): start_run(action='place_setting') — спершу "
                                      "перегляд без confirm, запуск із plan_fingerprint лише після згоди автора (коштує грошей).")
