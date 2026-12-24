"""LITERARY-EDITOR through the bridge: a run of the Obscura model with the consent of the author, or the chat reviewing itself."""
import json

import pytest

pytest.importorskip('mcp')

from fastapi.testclient import TestClient  # noqa: E402

from storygen.application.settings import AppSettings  # noqa: E402
from storygen.authoring.blueprints import save_role_settings  # noqa: E402
from storygen.generation.literary_plan import PLAN_CHANGED  # noqa: E402
from storygen.generation.literary_settings import NO_ROLE  # noqa: E402
from storygen.mcp.bridge import (  # noqa: E402
    AUTHOR_RUNS, BRIDGE_HEADERS, INSTRUCTIONS, LITERARY_FINGERPRINT, LITERARY_ONLY, LITERARY_PLAN_CHANGED, LITERARY_PLAN_STALE, LITERARY_SCOPES, RUN_ACTIONS,
    SCOPE_EXTRACT_ONLY, STAGES, build_server)
from storygen.web.app import create_app  # noqa: E402

from tests.generation.test_audit_run import drive  # noqa: E402
from tests.generation.test_literary_context import Gateway, book, draft, role  # noqa: E402
from tests.mcp.test_bridge import call, text  # noqa: E402
from tests.mcp.test_bridge_manuscript import author_mode  # noqa: E402
from tests.mcp.test_bridge_settings import ok, spy_writes  # noqa: E402

NOTES = {'notes': [{'title': 'Зайве', 'quotes': [{'scene': 2, 'text': 'Кіт спав'}], 'comment': 'Навіщо?'},
                   {'title': 'Немає', 'quotes': [{'scene': 2, 'text': 'Пес гавкав'}], 'comment': 'Де?'}]}
MISSING = {'title': 'Немає', 'comment': 'Де?', 'quotes': [{'scene': 2, 'text': 'Пес гавкав'}], 'reason': 'not_found', 'scene': None}


def setup(tmp_path, mode='chat', with_role=True, texts=('Дощ ішов.', 'Кіт спав.')):
    repo, story, scenes = book(tmp_path / 'data', *texts)
    app = create_app(AppSettings(data_dir=tmp_path / 'data', env_file=tmp_path / 'absent.env'),
                     gateway_factory=lambda _: Gateway(json.dumps(NOTES, ensure_ascii=False)))
    if with_role:
        save_role_settings(app.state.repo, story.id, 'literary', role(), app.state.repo.get_story(story.id).revision)
    author_mode(app, app.state.repo.get_story(story.id), mode)
    http = TestClient(app, base_url='http://127.0.0.1:8765')
    http.headers.update(BRIDGE_HEADERS)
    return app, http, build_server(http), story, scenes


def runs(app):
    return app.state.coordinator.list_runs()


def start(server, story, **arguments):
    return call(server, 'start_run', {'story_id': story.id, 'action': 'literary', **arguments})


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('mode', ['chat', 'obscura', 'author'])
def test_a_run_needs_the_preview_the_author_saw_in_every_mode(tmp_path, mode):
    app, http, server, story, scenes = setup(tmp_path, mode)
    data = ok(start(server, story, scene_id=scenes[0].id))
    shown = data['preview']
    assert (data['started'], runs(app), shown['ready'], shown['calls'], shown['reading']) == (False, [], True, 2, None)
    assert set(shown) == {'ready', 'reason', 'scope', 'reading', 'scenes', 'skipped', 'model', 'calls', 'series', 'overview', 'cost', 'plan_fingerprint', 'budget'}
    started = ok(start(server, story, scene_id=scenes[0].id, confirm=True, budget_limit_usd='0.50', plan_fingerprint=shown['plan_fingerprint']))
    run = app.state.coordinator.get_run(started['run_id'])
    assert (run.origin, run.request.mode, run.request.scene_id, run.request.budget_limit_usd, run.request.literary_plan_fingerprint) == (
        'mcp', 'literary', scenes[0].id, '0.50', shown['plan_fingerprint'])


@pytest.mark.req('LITERARY-EDITOR')
def test_the_review_of_the_last_scene_includes_the_overview_unless_refused(tmp_path):
    app, http, server, story, scenes = setup(tmp_path)
    assert [ok(start(server, story, scene_id=scenes[1].id, **extra))['preview']['overview']['included'] for extra in ({}, {'overview': False})] == [True, False]
    shown = ok(start(server, story, scene_id=scenes[1].id))['preview']
    started = ok(start(server, story, scene_id=scenes[1].id, confirm=True, plan_fingerprint=shown['plan_fingerprint']))
    assert app.state.coordinator.get_run(started['run_id']).request.literary_overview is True


@pytest.mark.req('LITERARY-EDITOR')
def test_the_whole_book_is_read_the_chosen_way(tmp_path):
    app, http, server, story, scenes = setup(tmp_path)
    by_scenes, whole = (ok(start(server, story, **extra))['preview'] for extra in ({}, {'reading': 'book'}))
    assert [(p['reading'], p['calls'], p['overview']['included']) for p in (by_scenes, whole)] == [('scenes', 6, True), ('book', 2, False)]
    started = ok(start(server, story, reading='book', confirm=True, plan_fingerprint=whole['plan_fingerprint']))
    request = app.state.coordinator.get_run(started['run_id']).request
    assert (request.scene_id, request.literary_reading, request.literary_overview) == (None, 'book', False)


@pytest.mark.req('LITERARY-EDITOR')
def test_repeats_need_no_role_and_cost_nothing(tmp_path):
    app, http, server, story, scenes = setup(tmp_path, with_role=False)
    assert ok(start(server, story))['preview']['reason'] == NO_ROLE
    shown = ok(start(server, story, scope='repeats'))['preview']
    assert (shown['ready'], shown['calls'], shown['model'], shown['cost']['total_usd']) == (True, 0, None, None)
    started = ok(start(server, story, scope='repeats', confirm=True, plan_fingerprint=shown['plan_fingerprint']))
    assert app.state.coordinator.get_run(started['run_id']).request.literary_scope == 'repeats'


@pytest.mark.req('LITERARY-EDITOR')
def test_no_run_without_the_fingerprint_or_with_an_old_one(tmp_path):
    app, http, server, story, scenes = setup(tmp_path)
    shown = ok(start(server, story, scene_id=scenes[1].id))['preview']
    missing = start(server, story, scene_id=scenes[1].id, confirm=True)
    draft(app.state.repo, scenes[1].id, 'Кіт прокинувся.')
    old = start(server, story, scene_id=scenes[1].id, confirm=True, plan_fingerprint=shown['plan_fingerprint'])
    assert (LITERARY_FINGERPRINT in text(missing), LITERARY_PLAN_STALE in text(old), runs(app)) == (True, True, [])


@pytest.mark.req('LITERARY-EDITOR')
def test_a_direct_request_of_the_bridge_needs_the_fingerprint_too(tmp_path):
    app, http, server, story, scenes = setup(tmp_path)
    asked = http.post('/api/runs', json={'request_id': 'mcp-x', 'request': {'story_id': story.id, 'mode': 'literary'}})
    assert (asked.status_code, runs(app)) == (422, [])


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('arguments, refusal', [
    ({'action': 'literary', 'scope': 'places'}, LITERARY_SCOPES),
    ({'action': 'character_extract', 'scope': 'repeats'}, LITERARY_ONLY),
    ({'action': 'place_setting', 'scope': 'repeats'}, SCOPE_EXTRACT_ONLY),
    ({'action': 'audit', 'reading': 'book'}, LITERARY_ONLY),
    ({'action': 'audit', 'overview': True}, LITERARY_ONLY)])
def test_choices_of_another_action_are_refused_before_any_request(tmp_path, arguments, refusal):
    app, http, server, story, scenes = setup(tmp_path)
    writes = spy_writes(http)
    result = call(server, 'start_run', {'story_id': story.id, **arguments})
    assert (result.is_error, refusal in text(result), writes) == (True, True, [])


@pytest.mark.req('LITERARY-EDITOR')
def test_the_run_gives_its_summary(tmp_path):
    app, http, server, story, scenes = setup(tmp_path)
    shown = ok(start(server, story, scene_id=scenes[1].id, overview=False))['preview']
    id = ok(start(server, story, scene_id=scenes[1].id, overview=False, confirm=True, plan_fingerprint=shown['plan_fingerprint']))['run_id']
    waiting = ok(call(server, 'get_run', {'run_id': id}))
    assert (waiting['action'], waiting['literary']) == ('literary', {'phase': 'reading', 'reading': None, 'steps_pending': 1, 'results': []})
    drive(app.state.coordinator, id)
    done = ok(call(server, 'get_run', {'run_id': id}))
    (line,) = done['literary']['results']
    assert (done['state'], done['literary']['phase'], done['literary']['steps_pending']) == ('completed', 'done', 0)
    assert (line['scene_id'], line['placed'], line['unplaced']) == (scenes[1].id, 1, [MISSING])


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('mode', ['chat', 'obscura', 'author'])
def test_the_chat_reviews_a_scene_itself(tmp_path, mode):
    app, http, server, story, scenes = setup(tmp_path, mode, with_role=False)
    task = ok(call(server, 'get_stage_task', {'scene_id': scenes[1].id, 'stage': 'literary'}))
    assert ('Кіт спав.' in task['material'], 'Дощ ішов.' in task['material']) == (True, False)
    saved = ok(call(server, 'save_stage_result', {'scene_id': scenes[1].id, 'stage': 'literary', 'task_fingerprint': task['task_fingerprint'], 'result': NOTES}))
    assert (saved['placed'], saved['unplaced'], runs(app)) == (1, [MISSING], [])


@pytest.mark.req('LITERARY-EDITOR')
def test_a_story_obscura_writes_still_refuses_the_edit_stage(tmp_path):
    app, http, server, story, scenes = setup(tmp_path, 'obscura')
    assert call(server, 'get_stage_task', {'scene_id': scenes[1].id, 'stage': 'edit'}).is_error


@pytest.mark.req('LITERARY-EDITOR')
def test_violations_reach_the_chat(tmp_path):
    app, http, server, story, scenes = setup(tmp_path)
    task = ok(call(server, 'get_stage_task', {'scene_id': scenes[1].id, 'stage': 'literary'}))
    refused = call(server, 'save_stage_result', {'scene_id': scenes[1].id, 'stage': 'literary', 'task_fingerprint': task['task_fingerprint'],
                                                 'result': {'notes': [{'title': 'А', 'quotes': [], 'comment': 'Б'}]}})
    assert (refused.is_error, 'notes.0.quotes' in text(refused)) == (True, True)


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('mode, number', [('chat', 3), ('obscura', 3), ('author', 1)])
def test_next_steps_offer_the_review_of_ready_prose_as_optional(tmp_path, mode, number):
    app, http, server, story, scenes = setup(tmp_path, mode, texts=('Дощ ішов.', None))
    steps = [text(call(server, 'next_steps', {'scene_id': scene.id})) for scene in scenes]
    (line,) = [line for line in steps[0].splitlines() if 'літературн' in line.lower()]
    assert (line.split('.')[0], line.endswith(
        " За бажанням перед пам’яттю — літературна перевірка: зауваги й повтори фраз стануть коментарями чернетки, проза не зміниться. "
        f"Її робить сам чат — get_stage_task(stage='literary', scene_id='{scenes[0].id}') і save_stage_result — або модель Obscura: "
        "start_run(action='literary'), спершу перегляд без confirm, запуск лише після згоди автора (коштує грошей).")) == (str(number), True)
    assert 'літературн' not in steps[1].lower()


@pytest.mark.req('LITERARY-EDITOR')
def test_the_guides_name_the_review():
    assert LITERARY_PLAN_CHANGED == PLAN_CHANGED
    assert ('literary' in RUN_ACTIONS, 'literary' in STAGES) == (True, True)
    assert ("get_stage_task(stage=literary, scene_id)" in INSTRUCTIONS, 'start_run(action=literary)' in INSTRUCTIONS) == (True, True)
    assert 'літературну перевірку' in AUTHOR_RUNS


@pytest.mark.req('LITERARY-EDITOR')
def test_the_chat_is_told_to_show_the_notes_without_a_place_to_the_author(tmp_path):
    """The answer of the tool is the only place where they are kept."""
    app, http, server, story, scenes = setup(tmp_path)
    task = ok(call(server, 'get_stage_task', {'scene_id': scenes[1].id, 'stage': 'literary'}))
    assert ('покажи авторові' in task['instructions'], 'покажіть авторові повністю' in INSTRUCTIONS) == (True, True)
