"""MCP-BRIDGE-S59–S60: the chat runs the character search and the memory of a range itself, through the real Obscura app."""
import re

import pytest

pytest.importorskip('mcp')

from fastapi.testclient import TestClient  # noqa: E402

from storygen.application.settings import AppSettings  # noqa: E402
from storygen.mcp.bridge import BRIDGE_HEADERS, STAGES, build_server  # noqa: E402
from storygen.web.app import create_app  # noqa: E402

from tests.application.test_chat_extract_task import MARKO, OLENA, answer  # noqa: E402
from tests.mcp.test_bridge import call, text  # noqa: E402
from tests.mcp.test_bridge_manuscript import author_mode  # noqa: E402
from tests.mcp.test_bridge_settings import ok  # noqa: E402
from tests.onboarding.helpers import imported_book  # noqa: E402


def setup(tmp_path, mode='chat', texts=(MARKO, OLENA)):
    app = create_app(AppSettings(data_dir=tmp_path / 'data', env_file=tmp_path / 'absent.env'))
    story, scenes = imported_book(app.state.repo, [(f'Розділ {i + 1}', t, len(t.split())) for i, t in enumerate(texts)])
    if mode != story.writing_mode:
        author_mode(app, story, mode)
    http = TestClient(app, base_url='http://127.0.0.1:8765')
    http.headers.update(BRIDGE_HEADERS)
    return app, build_server(http), story, scenes


def refused(result, pattern):
    assert result.is_error and re.search(pattern, text(result)), text(result)


@pytest.mark.req('MCP-BRIDGE')
@pytest.mark.parametrize('mode', ['chat', 'obscura', 'author'])
def test_character_search_by_the_chat(tmp_path, mode):
    app, server, story, scenes = setup(tmp_path, mode)
    preview = ok(call(server, 'open_character_search', {'story_id': story.id, 'group_words': 1000}))
    assert preview['opened'] is False and preview['preview']['ready'] is True and preview['preview']['groups_count'] == 2
    assert preview['preview']['chat_session'] is None
    with app.state.repo.db.connection() as db:
        assert db.execute("SELECT COUNT(*) FROM app_settings WHERE key LIKE 'chat_extract:%'").fetchone()[0] == 0
    refused(call(server, 'open_character_search', {'story_id': story.id, 'group_words': 1000, 'confirm': True}), 'plan_fingerprint')
    opened = ok(call(server, 'open_character_search', {'story_id': story.id, 'group_words': 1000, 'confirm': True,
                                                        'plan_fingerprint': preview['preview']['plan_fingerprint']}))
    assert opened['opened'] is True and opened['session']['groups_left'] == 2
    while True:
        task = ok(call(server, 'get_stage_task', {'stage': 'character_extract', 'story_id': story.id}))
        if task['done']:
            break
        bad = call(server, 'save_stage_result', {'stage': 'character_extract', 'story_id': story.id,
                                                 'task_fingerprint': task['task_fingerprint'], 'result': {'new_cards': 5}})
        refused(bad, r'(?s)422.*violations')
        saved = ok(call(server, 'save_stage_result', {'stage': 'character_extract', 'story_id': story.id,
                                                      'task_fingerprint': task['task_fingerprint'], 'result': answer(task),
                                                      'model': 'claude-test'}))
    run = app.state.repo.get_run(saved['run_id'])
    assert run.state == 'completed' and run.request.external_origin.model == 'claude-test'
    got = ok(call(server, 'get_run', {'run_id': run.id}))
    assert [card['name'] for card in got['character_extract']['proposal']['cards']] == ['Марко']


@pytest.mark.req('MCP-BRIDGE')
def test_stage_scope_of_character_extract(tmp_path):
    _, server, story, scenes = setup(tmp_path)
    assert 'character_extract' in STAGES
    refused(call(server, 'get_stage_task', {'stage': 'character_extract'}), 'story_id')
    refused(call(server, 'get_stage_task', {'stage': 'character_extract', 'scene_id': scenes[0].id, 'story_id': story.id}),
            'scene_id')
    refused(call(server, 'get_stage_task', {'stage': 'character_extract', 'story_id': story.id}), '404')


@pytest.mark.req('MCP-BRIDGE')
def test_memory_of_a_range_by_the_chat(tmp_path):
    app, server, story, scenes = setup(tmp_path, texts=('Марко махнув їй з човна.', 'Олена чекала.', 'Ніч.'))
    preview = ok(call(server, 'set_memory_limit', {'story_id': story.id, 'until_scene_id': scenes[1].id}))
    assert preview['set'] is False and preview['limit']['revision'] == 0 and preview['scenes_count'] == 2
    assert app.state.repo.get_scene(scenes[0].id).character_ids == []
    with app.state.repo.db.connection() as db:
        assert db.execute("SELECT COUNT(*) FROM app_settings WHERE key LIKE 'chat_memory:%'").fetchone()[0] == 0
    written = ok(call(server, 'set_memory_limit', {'story_id': story.id, 'until_scene_id': scenes[1].id, 'confirm': True}))
    assert written['set'] is True and written['limit']['until_scene_id'] == scenes[1].id
    task = ok(call(server, 'get_stage_task', {'stage': 'memory', 'story_id': story.id}))
    assert task['scene_id'] == scenes[0].id and (task['remaining'], task['total']) == (2, 2)
    refused(call(server, 'save_stage_result', {'stage': 'memory', 'scene_id': scenes[0].id,
                                               'task_fingerprint': task['task_fingerprint'], 'result': 'не JSON'}), '422')
    assert app.state.repo.get_story(story.id) and ok(call(server, 'get_stage_task', {'stage': 'memory', 'story_id': story.id}))


@pytest.mark.req('MCP-BRIDGE')
def test_memory_scene_task_unchanged(tmp_path):
    _, server, story, scenes = setup(tmp_path, texts=('Марко махнув їй з човна.',))
    task = ok(call(server, 'get_stage_task', {'stage': 'memory', 'scene_id': scenes[0].id}))
    assert task['scene_id'] == scenes[0].id and 'remaining' not in task
    refused(call(server, 'get_stage_task', {'stage': 'memory'}), 'scene_id')


@pytest.mark.req('MCP-BRIDGE')
def test_changed_prose_points_to_open_character_search(tmp_path):
    app, server, story, scenes = setup(tmp_path)
    preview = ok(call(server, 'open_character_search', {'story_id': story.id, 'group_words': 1000}))
    ok(call(server, 'open_character_search', {'story_id': story.id, 'group_words': 1000, 'confirm': True,
                                              'plan_fingerprint': preview['preview']['plan_fingerprint']}))
    from storygen.generation.dependencies import save_manual_prose
    repo = app.state.repo
    save_manual_prose(repo, scenes[1].id, 'Зовсім інша проза.', repo.get_scene(scenes[1].id).revision)
    refused(call(server, 'get_stage_task', {'stage': 'character_extract', 'story_id': story.id}),
            r'open_character_search.*restart')
