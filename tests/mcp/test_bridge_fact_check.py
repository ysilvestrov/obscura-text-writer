"""MCP-BRIDGE-S58: the memory supplement and the fact check from the chat, through the real
Obscura app. Both write no text of the book: every writing mode; the plan fingerprint the author saw is the consent."""
import pytest

pytest.importorskip('mcp')

import anyio  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from mcp import Client  # noqa: E402

from storygen.application.settings import AppSettings  # noqa: E402
from storygen.domain import StoryCreate  # noqa: E402
from storygen.mcp.bridge import AUTHOR_RUNS, BRIDGE_HEADERS, INSTRUCTIONS, NOT_PROOF, RUN_ACTIONS, build_server  # noqa: E402
from storygen.storage import fact_check as rows  # noqa: E402
from storygen.web.app import create_app  # noqa: E402
from storygen.web.bridge_marker import CHECK_PLAN_REQUIRED, FACTS_PLAN_REQUIRED  # noqa: E402

from tests.generation.test_fact_check_plan import book  # noqa: E402
from tests.generation.test_fact_check_run import check  # noqa: E402
from tests.mcp.test_bridge import call, text  # noqa: E402
from tests.mcp.test_bridge_manuscript import author_mode  # noqa: E402
from tests.mcp.test_bridge_settings import ok  # noqa: E402

ACTIONS = ('memory_facts', 'fact_check')
FIELD = {'memory_facts': 'memory_facts_plan_fingerprint', 'fact_check': 'fact_check_plan_fingerprint'}
REQUIRED = {'memory_facts': FACTS_PLAN_REQUIRED, 'fact_check': CHECK_PLAN_REQUIRED}


def setup(tmp_path, mode='chat', facts=False):
    app = create_app(AppSettings(data_dir=tmp_path / 'data', env_file=tmp_path / 'absent.env'))
    repo, story, scenes = book(tmp_path, 2, facts, repo=app.state.repo)
    if mode != repo.get_story(story).writing_mode:
        author_mode(app, repo.get_story(story), mode)
    http = TestClient(app, base_url='http://127.0.0.1:8765')
    http.headers.update(BRIDGE_HEADERS)
    return app, http, build_server(http), story, scenes


def runs(app):
    return app.state.coordinator.list_runs()


@pytest.mark.req('MCP-BRIDGE')
@pytest.mark.parametrize('action', ACTIONS)
@pytest.mark.parametrize('mode', ['chat', 'obscura', 'author'])
def test_preview_then_confirm_in_every_mode(tmp_path, action, mode):
    app, http, server, story, scenes = setup(tmp_path, mode)
    data = ok(call(server, 'start_run', {'story_id': story, 'action': action}))
    assert data['started'] is False and runs(app) == []
    shown = data['preview']
    assert shown['ready'] is True, shown['reason']
    assert {'cost', 'budget', 'calls_bound', 'measured', 'experimental', 'scenes', 'skipped', 'roles'} <= set(shown)
    assert shown['scenes'] == scenes and len(shown['plan_fingerprint']) == 64 and 'незворотн' in shown['notice']
    if action == 'fact_check':
        assert shown['warning']['scenes_without_facts'] == 2 and {'models', 'untagged', 'limits_hint', 'prompt_json'} <= set(shown)
    started = ok(call(server, 'start_run', {'story_id': story, 'action': action, 'confirm': True, 'budget_limit_usd': '0.50',
                                            'plan_fingerprint': shown['plan_fingerprint']}))
    run = app.state.coordinator.get_run(started['run_id'])
    assert (run.origin, run.request.mode, run.request.scene_id, run.request.budget_limit_usd) == ('mcp', action, None, '0.50')
    assert getattr(run.request, FIELD[action]) == shown['plan_fingerprint'] and run.request.fact_check_again is False
    assert ok(call(server, 'get_run', {'run_id': run.id}))['action'] == action


@pytest.mark.req('MCP-BRIDGE')
@pytest.mark.parametrize('action', ACTIONS)
def test_one_scene(tmp_path, action):
    app, http, server, story, scenes = setup(tmp_path)
    args = {'story_id': story, 'action': action, 'scene_id': scenes[1]}
    shown = ok(call(server, 'start_run', args))['preview']
    assert shown['scenes'] == [scenes[1]]
    started = ok(call(server, 'start_run', {**args, 'confirm': True, 'plan_fingerprint': shown['plan_fingerprint']}))
    assert app.state.coordinator.get_run(started['run_id']).request.scene_id == scenes[1]
    again = call(server, 'start_run', {**args, 'confirm': True, 'plan_fingerprint': shown['plan_fingerprint']})
    assert again.is_error and 'же виконується' in text(again) and len(runs(app)) == 1


@pytest.mark.req('MCP-BRIDGE')
@pytest.mark.parametrize('action', ACTIONS)
def test_confirm_needs_the_fingerprint_the_author_saw(tmp_path, action):
    app, http, server, story, scenes = setup(tmp_path, 'author')
    args = {'story_id': story, 'action': action, 'confirm': True}
    missing, stale = call(server, 'start_run', args), call(server, 'start_run', {**args, 'plan_fingerprint': 'a' * 64})
    assert missing.is_error and 'plan_fingerprint' in text(missing)
    assert stale.is_error and 'новий перегляд' in text(stale)
    # Past the bridge tool: the server refuses before it looks at the writing mode.
    direct = http.post('/api/runs', json={'request_id': 'mcp-x', 'request': {'story_id': story, 'mode': action}})
    assert direct.status_code == 409 and REQUIRED[action] in direct.text
    old = http.post('/api/runs', json={'request_id': 'mcp-y', 'request': {'story_id': story, 'mode': action, FIELD[action]: 'a' * 64}})
    assert old.status_code == 409 and runs(app) == []


@pytest.mark.req('MCP-BRIDGE')
def test_unknown_scene_starts_nothing(tmp_path):
    app, http, server, story, scenes = setup(tmp_path)
    refused = call(server, 'start_run', {'story_id': story, 'action': 'fact_check', 'scene_id': 'absent', 'confirm': True, 'plan_fingerprint': 'a' * 64})
    assert refused.is_error and runs(app) == []


@pytest.mark.req('MCP-BRIDGE')
def test_get_run_has_the_summary(tmp_path):
    app, http, server, story, scenes = setup(tmp_path, facts=True)
    run, _ = check(app.state.repo, story)
    block = ok(call(server, 'get_run', {'run_id': run.id}))['fact_check']
    assert block == {'phase': 'done', 'calls_made': run.checkpoint['summary']['calls'], 'summary': run.checkpoint['summary']}
    assert block['summary']['findings'] == 1
    run.state, run.checkpoint = 'paused', {'phase': 'reading', 'calls': 3}
    run.request = run.request.model_copy(update={'mode': 'memory_facts', 'fact_check_plan_fingerprint': None})
    app.state.repo.requeue_run(run)
    assert ok(call(server, 'get_run', {'run_id': run.id}))['memory_facts'] == {'phase': 'reading', 'calls_made': 3, 'summary': None}


@pytest.mark.req('MCP-BRIDGE')
def test_findings_are_read_only(tmp_path):
    app, http, server, story, scenes = setup(tmp_path, facts=True)
    repo = app.state.repo
    check(repo, story)
    key, = rows.load_findings(repo, story)
    book_state = ok(call(server, 'get_fact_findings', {'story_id': story}))
    assert [(s['scene_id'], s['state'], s['findings']) for s in book_state['scenes']] == [(scenes[0], 'complete', 0), (scenes[1], 'complete', 1)]
    assert book_state['notice'] == NOT_PROOF == 'Порожній список не доводить, що суперечностей немає'
    one = ok(call(server, 'get_fact_findings', {'story_id': story, 'scene_id': scenes[1]}))
    found, = one['findings']
    assert found['key'] == key and found['own']['quote'] and found['book']['quote'] and found['confidence'] == 60
    assert [(found[side]['slot_name'], found[side]['slot_owner']) for side in ('own', 'book')] == [(None, None), (None, None)]
    assert found['judge']['reason'] == 'бо' and one['state'] == 'complete' and one['warning']['scenes_without_facts'] == 0
    assert one['notice'] == NOT_PROOF
    foreign = app.state.repo.create_story(StoryCreate(title='Інша книга'))
    other = call(server, 'get_fact_findings', {'story_id': foreign.id, 'scene_id': scenes[1]})
    assert other.is_error and 'Сцени немає в цьому творі' in text(other)


@pytest.mark.req('MCP-BRIDGE')
def test_chat_changes_no_threshold_and_no_finding(tmp_path):
    app, http, server, story, scenes = setup(tmp_path, facts=True)
    check(app.state.repo, story)
    key, = rows.load_findings(app.state.repo, story)
    revision = app.state.repo.get_story(story).revision
    assert http.put(f'/api/stories/{story}/fact-findings/{key}', json={'dismissed': True}).status_code == 403
    assert http.put(f'/api/stories/{story}/fact-threshold', json={'value': 5, 'expected_revision': revision}).status_code == 403
    call(server, 'update_story', {'story_id': story, 'expected_revision': revision, 'fact_threshold': 5})  # an unknown field: refused or ignored
    writing = ok(call(server, 'get_settings', {'story_id': story}))['writing']
    assert call(server, 'update_settings', {'story_id': story, 'section': 'writing', 'expected_fingerprint': writing['fingerprint'],
                                            'fields': {'fact_threshold': 5}}).is_error
    assert app.state.repo.get_story(story).fact_threshold == 80


@pytest.mark.req('MCP-BRIDGE')
def test_tools_and_actions(tmp_path):
    app, http, server, story, scenes = setup(tmp_path)

    async def listing():
        async with Client(server) as client:
            return {tool.name: tool for tool in (await client.list_tools()).tools}
    tools = anyio.run(listing)
    assert set(ACTIONS) <= set(RUN_ACTIONS) and 'again' not in tools['start_run'].input_schema['properties']
    assert list(tools['get_fact_findings'].input_schema['properties']) == ['story_id', 'scene_id']
    assert [name in tools['get_fact_findings'].description for name in ('slot_name', 'slot_owner')] == [True, True]
    for allowed in (AUTHOR_RUNS, INSTRUCTIONS):  # what the chat may start in the author's own book
        assert 'доповнення пам’яті й перевірку фактів' in allowed
    assert 'action=fact_check' in INSTRUCTIONS and 'action=memory_facts' in INSTRUCTIONS
