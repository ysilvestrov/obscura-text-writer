"""MCP-BRIDGE package 6: start_run and get_run through the real Obscura app (S47–S50). No provider calls: the worker is not
started (the test client is not a context manager), and readiness is stubbed where a ready run is needed."""
import pytest

pytest.importorskip('mcp')

from storygen.domain import ContentRating, SceneCreate, StoryCreate  # noqa: E402
from storygen.generation import readiness  # noqa: E402
from storygen.mcp.bridge import BRIDGE_HEADERS, build_server  # noqa: E402
from storygen.web.bridge_marker import CHAT_WRITES, RUN_OWNER_ONLY  # noqa: E402

from tests.mcp.test_bridge import call, obscura, text  # noqa: E402
from tests.mcp.test_bridge_settings import ok  # noqa: E402
from tests.memory.test_editor_during_carry import carry_book  # noqa: E402

READY = {'ready': True, 'reason': None, 'roles': {'planner': {'provider': 'local', 'model': 'm'}}, 'calls': 1, 'warnings': []}


def setup(tmp_path, mode='obscura'):
    app, http = obscura(tmp_path)
    http.headers.update(BRIDGE_HEADERS)
    repo = app.state.repo
    story = repo.create_story(StoryCreate(title='Маяк', writing_mode=mode, content_rating=ContentRating(sexual=0, violence=0, themes=0)))
    scene = repo.create_scene(story.id, SceneCreate(title='Туман', beats='Марта виявляє зламаний маяк.'))
    return app, repo, story, scene, build_server(http)


@pytest.fixture
def ready(monkeypatch):
    monkeypatch.setattr(readiness, 'preview', lambda *_args, **_kw: dict(READY))


@pytest.mark.req('MCP-BRIDGE')
def test_start_run_without_confirm_only_previews(tmp_path, ready):
    app, repo, story, scene, server = setup(tmp_path)
    data = ok(call(server, 'start_run', {'story_id': story.id, 'action': 'brief', 'scene_id': scene.id}))
    assert data['started'] is False
    assert data['preview']['ready'] is True and data['preview']['calls'] == 1 and data['preview']['roles']
    assert set(data['preview']['budget']) == {'limit_usd', 'spent_usd', 'available_usd', 'default_run_limit_usd'}
    assert app.state.coordinator.list_runs() == []


@pytest.mark.req('MCP-BRIDGE')
def test_stage_preview_carries_the_servers_cost_as_is(tmp_path, monkeypatch):
    """MCP-BRIDGE-S47: a stage preview passes the server's `cost` unchanged; one refused early has none, so `cost` is null."""
    cost = {'per_call_usd': '0.0403', 'total_usd': '0.0806', 'typical_usd': '0.02', 'reason': None}
    app, repo, story, scene, server = setup(tmp_path)
    monkeypatch.setattr(readiness, 'preview', lambda *_a, **_k: dict(READY, cost=cost))
    priced = ok(call(server, 'start_run', {'story_id': story.id, 'action': 'brief', 'scene_id': scene.id}))['preview']
    assert priced['cost'] == cost
    monkeypatch.setattr(readiness, 'preview', lambda *_a, **_k: {'ready': False, 'reason': 'Немає викликів', 'roles': {}})
    refused = ok(call(server, 'start_run', {'story_id': story.id, 'action': 'brief', 'scene_id': scene.id}))['preview']
    assert refused['cost'] is None



@pytest.mark.req('MCP-BRIDGE')
def test_stage_preview_carries_the_automatic_retries_and_a_missing_count_is_zero(tmp_path, monkeypatch):
    """RUN-AUTO-RETRY: the preview names how many of its calls are automatic retries; a preview without the count has none."""
    app, repo, story, scene, server = setup(tmp_path)
    monkeypatch.setattr(readiness, 'preview', lambda *_a, **_k: dict(READY, calls=2, auto_retries=1))
    counted = ok(call(server, 'start_run', {'story_id': story.id, 'action': 'brief', 'scene_id': scene.id}))['preview']
    assert (counted['calls'], counted['auto_retries']) == (2, 1)
    monkeypatch.setattr(readiness, 'preview', lambda *_a, **_k: {'ready': False, 'reason': 'Немає викликів', 'roles': {}})
    refused = ok(call(server, 'start_run', {'story_id': story.id, 'action': 'brief', 'scene_id': scene.id}))['preview']
    assert (refused['calls'], refused['auto_retries']) == (None, 0)

@pytest.mark.req('MCP-BRIDGE')
def test_publication_suggestion_preview_carries_the_servers_cost(tmp_path, monkeypatch):
    """MCP-BRIDGE-S47: the card-suggestion preview passes `cost` as is, including a reason with no sum."""
    from storygen.generation import publication_metadata
    cost = {'per_call_usd': None, 'total_usd': None, 'typical_usd': None, 'reason': 'Ціна моделі застаріла; оновіть ціни в налаштуваннях'}
    monkeypatch.setattr(publication_metadata, 'readiness', lambda *_a, **_k: dict(READY, cost=cost))
    app, repo, story, scene, server = setup(tmp_path)
    preview = ok(call(server, 'start_run', {'story_id': story.id, 'action': 'publication_suggest'}))['preview']
    assert preview['cost'] == cost


@pytest.mark.req('MCP-BRIDGE')
def test_start_run_with_confirm_queues_a_marked_run(tmp_path, ready):
    app, repo, story, scene, server = setup(tmp_path)
    data = ok(call(server, 'start_run', {'story_id': story.id, 'action': 'brief', 'scene_id': scene.id, 'confirm': True, 'budget_limit_usd': '0.50'}))
    assert data['started'] is True and data['state'] == 'queued'
    run = app.state.coordinator.get_run(data['run_id'])
    assert run.origin == 'mcp' and run.request.stage == 'brief' and run.request.budget_limit_usd == '0.50'
    state = ok(call(server, 'get_run', {'run_id': run.id}))
    assert state['state'] == 'queued' and state['action'] == 'brief' and state['attempts'] == []
    cancelled = ok(call(server, 'get_run', {'run_id': run.id, 'cancel': True}))
    assert cancelled['state'] == 'cancelled'


@pytest.mark.req('MCP-BRIDGE')
def test_unready_run_is_refused_with_reason(tmp_path):
    app, repo, story, scene, server = setup(tmp_path)
    preview = ok(call(server, 'start_run', {'story_id': story.id, 'action': 'draft', 'scene_id': scene.id}))
    assert preview['preview']['ready'] is False and preview['preview']['reason']
    refused = call(server, 'start_run', {'story_id': story.id, 'action': 'draft', 'scene_id': scene.id, 'confirm': True})
    assert refused.is_error and preview['preview']['reason'] in text(refused)
    assert app.state.coordinator.list_runs() == []


@pytest.mark.req('MCP-BRIDGE')
def test_memory_needing_author_approval_is_refused_with_advice(tmp_path, monkeypatch):
    monkeypatch.setattr(readiness, 'preview', lambda *_a, **_k: {**READY, 'ready': False, 'can_confirm': True,
                                                                 'reason': 'Попередня пам’ять потребує авторського підтвердження'})
    app, repo, story, scene, server = setup(tmp_path)
    refused = call(server, 'start_run', {'story_id': story.id, 'action': 'memory', 'scene_id': scene.id, 'confirm': True})
    assert refused.is_error and 'Obscura' in text(refused) and 'підтверд' in text(refused)
    assert app.state.coordinator.list_runs() == []


EDITOR_APPROVAL = ('Перенос пам’яті зупинився на сцені «Сцена 1», і редактор потребує згоди автора на стару пам’ять: '
                   'запустіть редактора цієї сцени в Obscura')


def stopped_server(tmp_path, edit_mode):
    """A real story behind a stopped memory carry, in the mode where Obscura writes, with the real readiness."""
    repo, story, scenes = carry_book(tmp_path / 'data', True, edit_mode)
    repo.update_writing_mode(story.id, 'obscura', repo.get_story(story.id).revision)
    app, http = obscura(tmp_path)
    http.headers.update(BRIDGE_HEADERS)
    return app, story, scenes, build_server(http)


@pytest.mark.req('EDITOR-CARRY')
def test_the_prose_editor_behind_a_stopped_carry_is_sent_to_the_app(tmp_path):
    app, story, scenes, server = stopped_server(tmp_path, 'prose')
    before = len(app.state.coordinator.list_runs())
    request = {'story_id': story.id, 'action': 'edit', 'scene_id': scenes[3].id}
    shown = ok(call(server, 'start_run', request))
    preview = shown['preview']
    assert (shown['started'], shown['message']) == (False, EDITOR_APPROVAL)
    assert (preview['ready'], preview['reason'], preview['carry_blocked_scene'], preview['calls']) == (False, EDITOR_APPROVAL, 'Сцена 1', 2)
    refused = call(server, 'start_run', {**request, 'confirm': True})
    assert (refused.is_error, text(refused).endswith(EDITOR_APPROVAL)) == (True, True)
    assert len(app.state.coordinator.list_runs()) == before


@pytest.mark.req('EDITOR-CARRY')
def test_an_errors_only_editor_behind_a_stopped_carry_is_started(tmp_path):
    app, story, scenes, server = stopped_server(tmp_path, 'diff')
    request = {'story_id': story.id, 'action': 'edit', 'scene_id': scenes[3].id}
    shown = ok(call(server, 'start_run', request))
    assert (shown['preview']['ready'], shown['preview']['reason'], shown['preview']['carry_blocked_scene']) == (True, None, None)
    assert ok(call(server, 'start_run', {**request, 'confirm': True}))['started'] is True


@pytest.mark.req('EDITOR-CARRY')
def test_the_memory_stage_keeps_its_own_approval_text(tmp_path, monkeypatch):
    needs = 'Попередня пам’ять потребує авторського підтвердження'
    monkeypatch.setattr(readiness, 'preview', lambda *_a, **_k: {**READY, 'ready': False, 'can_confirm': True, 'reason': needs})
    app, repo, story, scene, server = setup(tmp_path)
    request = {'story_id': story.id, 'action': 'memory', 'scene_id': scene.id}
    shown = ok(call(server, 'start_run', request))['preview']
    assert (shown['reason'], shown['carry_blocked_scene']) == (needs, None)
    refused = call(server, 'start_run', {**request, 'confirm': True})
    assert text(refused).endswith('Попередня пам’ять потребує вашого підтвердження в Obscura: відкрийте сцену й підтвердьте використання пам’яті')


@pytest.mark.req('MCP-BRIDGE')
def test_publication_suggestion_run_and_result(tmp_path, monkeypatch):
    from storygen.generation import publication_metadata
    monkeypatch.setattr(publication_metadata, 'readiness', lambda *_a, **_k: dict(READY))
    app, repo, story, scene, server = setup(tmp_path)
    refused = call(server, 'start_run', {'story_id': story.id, 'action': 'publication_suggest', 'scene_id': scene.id})
    assert refused.is_error and 'publication_suggest стосується твору' in text(refused)
    data = ok(call(server, 'start_run', {'story_id': story.id, 'action': 'publication_suggest', 'confirm': True}))
    run = app.state.coordinator.get_run(data['run_id'])
    assert run.request.mode == 'publication_suggest' and run.origin == 'mcp'
    state = ok(call(server, 'get_run', {'run_id': run.id}))
    assert state['action'] == 'publication_suggest' and state['suggestions'] == {'proposals': [], 'history': []}


@pytest.mark.req('R16-SUGGEST')
def test_publication_suggestion_carries_the_selection_of_a_long_book(tmp_path, monkeypatch):
    """R16-SUGGEST-S07: the preview names the selection; confirm passes the shown key (or the fresh one)."""
    from storygen.generation import publication_metadata
    selection = {'included': 3, 'total': 9, 'last_scene_id': 's3', 'last_scene_title': 'Три', 'idea': True,
                 'bound_by': 'chars', 'key': 'b' * 64}
    monkeypatch.setattr(publication_metadata, 'readiness',
                        lambda *_a, **_k: dict(READY, selection=selection, warnings=['Книжка не вміщається']))
    app, repo, story, scene, server = setup(tmp_path)
    preview = ok(call(server, 'start_run', {'story_id': story.id, 'action': 'publication_suggest'}))['preview']
    assert preview['selection'] == selection and preview['warnings'] == ['Книжка не вміщається']
    data = ok(call(server, 'start_run', {'story_id': story.id, 'action': 'publication_suggest', 'confirm': True}))
    assert app.state.coordinator.get_run(data['run_id']).request.expected_selection == 'b' * 64
    app.state.coordinator.cancel(data['run_id'])
    shown = ok(call(server, 'start_run', {'story_id': story.id, 'action': 'publication_suggest', 'confirm': True,
                                          'selection_key': 'c' * 64}))
    assert app.state.coordinator.get_run(shown['run_id']).request.expected_selection == 'c' * 64


@pytest.mark.req('MCP-BRIDGE')
def test_chat_mode_and_unknown_action_are_refused(tmp_path, ready):
    app, repo, story, scene, server = setup(tmp_path, mode='chat')
    refused = call(server, 'start_run', {'story_id': story.id, 'action': 'brief', 'scene_id': scene.id})
    assert refused.is_error and CHAT_WRITES in text(refused)
    unknown = call(server, 'start_run', {'story_id': story.id, 'action': 'scene', 'scene_id': scene.id})
    assert unknown.is_error and 'brief, draft, edit, memory, publication_suggest, audit' in text(unknown)
    assert app.state.coordinator.list_runs() == []


@pytest.mark.req('MCP-BRIDGE')
def test_get_run_cannot_cancel_authors_run(tmp_path, ready):
    from storygen.run_models import RunRequest
    app, repo, story, scene, server = setup(tmp_path)
    run = app.state.coordinator.enqueue(RunRequest(story_id=story.id, scene_id=scene.id, mode='stage', stage='brief'), 'ui')
    refused = call(server, 'get_run', {'run_id': run.id, 'cancel': True})
    assert refused.is_error and '403' in text(refused) and RUN_OWNER_ONLY in text(refused)
    assert app.state.coordinator.get_run(run.id).state == 'queued'
    assert ok(call(server, 'get_run', {'run_id': run.id}))['state'] == 'queued'


@pytest.mark.req('MCP-BRIDGE')
def test_next_steps_follow_the_story_mode(tmp_path):
    app, repo, story, scene, server = setup(tmp_path)
    assert 'start_run' in text(call(server, 'next_steps', {'scene_id': scene.id}))
    chat = setup(tmp_path / 'chat', mode='chat')
    steps = text(call(chat[4], 'next_steps', {'scene_id': chat[3].id}))
    assert 'get_stage_task' in steps and 'start_run' not in steps


@pytest.mark.req('MCP-BRIDGE')
def test_get_run_passes_the_wait_for_an_automatic_retry(tmp_path, ready):
    """RUN-AUTO-RETRY: while the run waits for its retry, get_run says so next to the failed attempt; a queued run has none."""
    from storygen.run_models import RunRequest
    app, repo, story, scene, server = setup(tmp_path)
    coordinator = app.state.coordinator
    run = coordinator.enqueue(RunRequest(story_id=story.id, scene_id=scene.id, mode='stage', stage='brief'), 'ui')
    assert ok(call(server, 'get_run', {'run_id': run.id}))['auto_retry_pending'] is None
    run.state = 'running'
    repo.save_run(run)
    coordinator.event(run.id, 'stage_started', {'stage': 'brief', 'scene_id': scene.id})
    coordinator.event(run.id, 'auto_retry_wait', {'scene_id': scene.id, 'stage': 'brief', 'attempt_id': 'a1', 'wait_s': 15})
    data = ok(call(server, 'get_run', {'run_id': run.id}))
    assert (data['state'], data['auto_retry_pending']) == ('running', {'scene_id': scene.id, 'stage': 'brief'})
