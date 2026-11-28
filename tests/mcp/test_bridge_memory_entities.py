"""MEMORY-ENTITIES-S08: the MCP bridge — start_run(action='memory_entities'), the chat stage `memory_entities` with the cursor
`after`, and the summary in get_run, through the real Obscura app. Marking writes no text of the book: every writing mode."""
import json
import re

import pytest

pytest.importorskip('mcp')

import anyio  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from mcp import Client  # noqa: E402

from storygen.application.settings import AppSettings  # noqa: E402
from storygen.domain import new_id  # noqa: E402
from storygen.mcp.bridge import (  # noqa: E402
    BRIDGE_HEADERS, ENTITIES_FINGERPRINT, ENTITIES_PLAN_STALE, RUN_ACTIONS, STAGES, build_server)
from storygen.run_models import Run, RunRequest  # noqa: E402
from storygen.web.app import create_app  # noqa: E402

from tests.characters.test_extract_plan import local_role  # noqa: E402
from tests.generation.test_entities_plan import book  # noqa: E402
from tests.mcp.test_bridge import call, text  # noqa: E402
from tests.mcp.test_bridge_manuscript import author_mode  # noqa: E402
from tests.mcp.test_bridge_settings import ok  # noqa: E402

PAIRS = local_role(max_input_chars=1500)  # four records fit as two groups of two


def setup(tmp_path, mode='chat'):
    app = create_app(AppSettings(data_dir=tmp_path / 'data', env_file=tmp_path / 'absent.env'))
    repo, story, scenes, _ = book(tmp_path / 'books', PAIRS, repo=app.state.repo)
    if mode != story.writing_mode:
        author_mode(app, story, mode)
    http = TestClient(app, base_url='http://127.0.0.1:8765')
    http.headers.update(BRIDGE_HEADERS)
    return app, http, build_server(http), story, scenes


def runs(app):
    return app.state.coordinator.list_runs()


def preview(server, story, **extra):
    return ok(call(server, 'start_run', {'story_id': story.id, 'action': 'memory_entities', **extra}))


def answer_for(task):
    answers = []
    for name, label in re.findall(r'^(r\d+) \[([^\]]*)\]', task['material'], re.M):
        needed = label.split('потрібно:')[-1] if 'потрібно:' in label else ''
        answers.append({'record': name, 'participants': ['c1'] if 'учасники' in needed else [],
                        'locations': ['l1'] if 'локації' in needed else []})
    return json.dumps({'records': answers}, ensure_ascii=False)


@pytest.mark.req('MEMORY-ENTITIES')
@pytest.mark.parametrize('mode', ['chat', 'obscura', 'author'])
def test_start_run_preview_then_confirm(tmp_path, mode):
    app, http, server, story, scenes = setup(tmp_path, mode)
    data = preview(server, story)
    assert data['started'] is False and runs(app) == []
    shown = data['preview']
    assert shown['ready'] is True, shown['reason']
    assert shown['records_count'] == 4 and shown['groups_count'] == 2 and shown['calls_bound'] == 6
    assert shown['cards_count'] == 2 and shown['locations_count'] == 2 and len(shown['plan_fingerprint']) == 64
    assert shown['roles']['memory']['model'] == 'memory' and shown['skipped'] == []
    assert {'cost', 'budget', 'warnings', 'reason'} <= set(shown)
    started = ok(call(server, 'start_run', {'story_id': story.id, 'action': 'memory_entities', 'confirm': True,
                                            'plan_fingerprint': shown['plan_fingerprint'], 'budget_limit_usd': '0.50'}))
    assert started['started'] is True and started['state'] == 'queued'
    run = app.state.coordinator.get_run(started['run_id'])
    assert run.origin == 'mcp' and run.request.mode == 'memory_entities' and run.request.scene_id is None
    assert run.request.entities_plan_fingerprint == shown['plan_fingerprint'] and run.request.budget_limit_usd == '0.50'
    assert ok(call(server, 'get_run', {'run_id': run.id}))['action'] == 'memory_entities'


@pytest.mark.req('MEMORY-ENTITIES')
def test_confirm_without_or_with_stale_fingerprint_refused(tmp_path):
    app, http, server, story, scenes = setup(tmp_path)
    refused = call(server, 'start_run', {'story_id': story.id, 'action': 'memory_entities', 'confirm': True})
    assert refused.is_error and ENTITIES_FINGERPRINT in text(refused)
    stale = call(server, 'start_run', {'story_id': story.id, 'action': 'memory_entities', 'confirm': True, 'plan_fingerprint': 'a' * 64})
    assert stale.is_error and ENTITIES_PLAN_STALE in text(stale)
    assert runs(app) == []


@pytest.mark.req('MEMORY-ENTITIES')
def test_scene_id_is_refused(tmp_path):
    app, http, server, story, scenes = setup(tmp_path)
    refused = call(server, 'start_run', {'story_id': story.id, 'action': 'memory_entities', 'scene_id': scenes[0].id})
    assert refused.is_error and 'scene_id' in text(refused) and runs(app) == []


@pytest.mark.req('MEMORY-ENTITIES')
def test_server_guard_requires_the_fingerprint_from_the_bridge(tmp_path):
    app, http, server, story, scenes = setup(tmp_path, 'chat')
    body = {'request_id': 'mcp-x', 'request': {'story_id': story.id, 'mode': 'memory_entities'}}
    refused = http.post('/api/runs', json=body)
    assert refused.status_code == 409 and runs(app) == []
    author = TestClient(app, base_url='http://127.0.0.1:8765').post('/api/runs', json={**body, 'request_id': 'own-x'})
    assert author.status_code == 200, author.text


@pytest.mark.req('MEMORY-ENTITIES')
def test_get_stage_task_memory_entities_needs_story_id_not_scene_id(tmp_path):
    app, http, server, story, scenes = setup(tmp_path)
    for arguments, word in (({'stage': 'memory_entities', 'scene_id': scenes[0].id}, 'scene_id'),
                            ({'stage': 'memory_entities'}, 'story_id'),
                            ({'stage': 'memory', 'scene_id': scenes[0].id, 'after': 'x'}, 'after'),
                            ({'stage': 'memory'}, 'scene_id')):
        refused = call(server, 'get_stage_task', arguments)
        assert refused.is_error and word in text(refused), arguments
    plain = call(server, 'get_stage_task', {'stage': 'memory', 'scene_id': scenes[0].id})
    stray = call(server, 'get_stage_task', {'stage': 'memory', 'scene_id': scenes[0].id, 'story_id': story.id})
    assert text(stray) == text(plain) and stray.is_error == plain.is_error  # a stray story_id is ignored for scene stages
    saved = call(server, 'save_stage_result', {'stage': 'memory_entities', 'scene_id': scenes[0].id,
                                               'task_fingerprint': 'a' * 64, 'result': '{}'})
    assert saved.is_error and 'scene_id' in text(saved)
    missing = call(server, 'save_stage_result', {'stage': 'memory_entities', 'story_id': story.id})
    assert missing.is_error and 'task_fingerprint' in text(missing)
    task = ok(call(server, 'get_stage_task', {'stage': 'memory_entities', 'story_id': story.id}))
    assert task['stage'] == 'memory_entities' and task['records_count'] == 2 and task['next_after']
    second = ok(call(server, 'get_stage_task', {'stage': 'memory_entities', 'story_id': story.id, 'after': task['next_after']}))
    assert second['records_count'] == 2 and second['after'] == task['next_after']
    stale = call(server, 'get_stage_task', {'stage': 'memory_entities', 'story_id': story.id, 'after': 'nope'})
    assert stale.is_error and '409' in text(stale)


@pytest.mark.req('MEMORY-ENTITIES')
def test_chat_walks_the_book_with_the_cursor(tmp_path):
    app, http, server, story, scenes = setup(tmp_path, 'author')
    repo = app.state.repo
    after, saved_total = None, 0
    for _ in range(2):
        arguments = {'stage': 'memory_entities', 'story_id': story.id, **({'after': after} if after else {})}
        task = ok(call(server, 'get_stage_task', arguments))
        out = ok(call(server, 'save_stage_result', {**arguments, 'task_fingerprint': task['task_fingerprint'],
                                                    'result': answer_for(task), 'model': 'm'}))
        assert out['marked'] == 2 and out['next_after'] == task['next_after']
        saved_total += out['marked']
        after = task['next_after']
    assert after is None and saved_total == 4 and len(repo.get_story(story.id).memory_entities) == 4
    finished = ok(call(server, 'get_stage_task', {'stage': 'memory_entities', 'story_id': story.id}))
    assert finished['records_count'] == 0 and finished['message']
    bad = call(server, 'save_stage_result', {'stage': 'memory_entities', 'story_id': story.id,
                                             'task_fingerprint': 'a' * 64, 'result': '{}'})
    assert bad.is_error and '409' in text(bad)


@pytest.mark.req('MEMORY-ENTITIES')
def test_chat_violation_reaches_the_chat(tmp_path):
    app, http, server, story, scenes = setup(tmp_path)
    task = ok(call(server, 'get_stage_task', {'stage': 'memory_entities', 'story_id': story.id}))
    refused = call(server, 'save_stage_result', {'stage': 'memory_entities', 'story_id': story.id,
                                                 'task_fingerprint': task['task_fingerprint'], 'result': 'nonsense'})
    assert refused.is_error and '422' in text(refused) and 'violations' in text(refused)
    assert app.state.repo.get_story(story.id).memory_entities == {}


@pytest.mark.req('MEMORY-ENTITIES')
def test_existing_positional_stage_calls_still_work(tmp_path):
    app, http, server, story, scenes = setup(tmp_path)

    async def listing():
        async with Client(server) as client:
            return {tool.name: tool for tool in (await client.list_tools()).tools}
    tools = anyio.run(listing)
    get_task, save = tools['get_stage_task'].input_schema, tools['save_stage_result'].input_schema
    assert list(get_task['properties'])[:4] == ['scene_id', 'stage', 'offset', 'max_chars'] and not get_task.get('required')
    assert list(save['properties'])[:5] == ['scene_id', 'stage', 'task_fingerprint', 'result', 'model']
    assert 'story_id' in get_task['properties'] and 'after' in get_task['properties'] and not save.get('required')
    assert STAGES[:3] == ('brief', 'edit', 'memory') and 'memory_entities' in STAGES and 'memory_entities' in RUN_ACTIONS
    unknown = call(server, 'get_stage_task', {'scene_id': scenes[0].id, 'stage': 'draft'})
    assert unknown.is_error and 'brief, edit, memory' in text(unknown)
    scene = call(server, 'get_stage_task', {'scene_id': scenes[0].id, 'stage': 'memory'})
    assert 'Невідомий етап' not in text(scene) and 'потрібен' not in text(scene)


@pytest.mark.req('MEMORY-ENTITIES')
def test_get_run_has_the_summary_block(tmp_path):
    app, http, server, story, scenes = setup(tmp_path)
    summary = {'marked': 3, 'nothing_found': 1, 'skipped': [], 'partial': False, 'calls': 2, 'cost_usd': '0.0000'}
    run = Run(id=new_id(), story_id=story.id, request_id='done-run', state='completed', tasks=[],
              request=RunRequest(story_id=story.id, mode='memory_entities'), checkpoint={'phase': 'done', 'summary': summary})
    app.state.repo.enqueue_run(run)
    block = ok(call(server, 'get_run', {'run_id': run.id}))['memory_entities']
    assert set(block) == {'phase', 'calls_made', 'groups_pending', 'summary'}
    assert block['phase'] == 'done' and block['calls_made'] == 2 and block['groups_pending'] is None and block['summary'] == summary
    live = Run(id=new_id(), story_id=story.id, request_id='live-run', state='paused', tasks=[],
               request=RunRequest(story_id=story.id, mode='memory_entities'),
               checkpoint={'phase': 'marking', 'pending': [['a'], ['b']], 'calls': 1})
    app.state.repo.enqueue_run(live)
    block = ok(call(server, 'get_run', {'run_id': live.id}))['memory_entities']
    assert block == {'phase': 'marking', 'calls_made': 1, 'groups_pending': 2, 'summary': None}
