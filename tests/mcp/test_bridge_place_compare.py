"""LOCATION-ENTRIES-S16 from the chat: the separate `place_compare` run (preview, consent by the plan fingerprint, any
writing mode), the stage task and the `next_steps` line, through the real Obscura app."""
import json

import pytest

pytest.importorskip('mcp')

from storygen.generation.setting_plan import COMPARE_PLAN_CHANGED, NO_COMPARE, compare_plan  # noqa: E402
from storygen.mcp.bridge import COMPARE_FINGERPRINT, COMPARE_PLAN_STALE  # noqa: E402
from storygen.web.bridge_marker import COMPARE_PLAN_REQUIRED  # noqa: E402

from tests.generation.test_place_setting_batch import keyed  # noqa: E402
from tests.mcp.test_bridge import call  # noqa: E402
from tests.mcp.test_bridge_place_setting import refusal, runs, setup, steps  # noqa: E402
from tests.mcp.test_bridge_settings import ok  # noqa: E402
from tests.storage.test_place_compare_store import card_of, file_text, fill, prose_text  # noqa: E402


def waiting(tmp_path, mode='chat'):
    """`setup` with the setting of both scenes written and a pair waiting in «Ранок»."""
    app, http, server, repo, story, scenes = setup(tmp_path, mode)
    fill(repo, story, [file_text('old', 'круглий стіл'), prose_text('new', 'вузький стіл', scenes[0])])
    keyed(repo, scenes[0])
    keyed(repo, scenes[1])
    return app, http, server, repo, story, scenes


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('mode', ['chat', 'obscura', 'author'])
def test_preview_then_run_in_every_mode(tmp_path, mode):
    app, _, server, repo, story, (living, _, _) = waiting(tmp_path, mode)
    args = {'story_id': story.id, 'action': 'place_compare'}
    shown = ok(call(server, 'start_run', args))
    preview = shown['preview']
    assert (shown['started'], runs(app), preview['scene_ids'], preview['calls'], preview['plan_fingerprint']) == (
        False, [], [living.id], 1, compare_plan(repo, story.id)['plan_fingerprint'])
    started = ok(call(server, 'start_run', {**args, 'confirm': True, 'plan_fingerprint': preview['plan_fingerprint']}))
    run = app.state.coordinator.get_run(started['run_id'])
    assert (run.origin, run.request.mode, run.request.compare_plan_fingerprint, run.checkpoint) == (
        'mcp', 'place_compare', preview['plan_fingerprint'], {'pending': [living.id]})


@pytest.mark.req('LOCATION-ENTRIES')
def test_no_run_without_the_plan_the_author_saw(tmp_path):
    app, http, server, _, story, _ = waiting(tmp_path)
    args = {'story_id': story.id, 'action': 'place_compare', 'confirm': True}
    assert refusal(call(server, 'start_run', args)) == COMPARE_FINGERPRINT
    assert refusal(call(server, 'start_run', {**args, 'plan_fingerprint': 'a' * 64})) == COMPARE_PLAN_STALE
    direct = [http.post('/api/runs', json={'request_id': f'mcp-{n}', 'request': {'story_id': story.id, 'mode': 'place_compare', **more}})
              for n, more in enumerate(({}, {'compare_plan_fingerprint': 'a' * 64}))]
    assert [(r.status_code, r.json()['detail_original']) for r in direct] == [(409, COMPARE_PLAN_REQUIRED), (409, COMPARE_PLAN_CHANGED)]
    assert runs(app) == []


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_run_with_nothing_to_compare_is_refused(tmp_path):
    app, _, server, _, story, _ = setup(tmp_path)
    preview = ok(call(server, 'start_run', {'story_id': story.id, 'action': 'place_compare'}))['preview']
    assert (preview['ready'], preview['reason']) == (False, NO_COMPARE)
    refused = call(server, 'start_run', {'story_id': story.id, 'action': 'place_compare', 'confirm': True,
                                         'plan_fingerprint': preview['plan_fingerprint']})
    assert (refusal(refused), runs(app)) == (f'Запуск не готовий: {NO_COMPARE}', [])


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('mode,number', [('chat', 5), ('author', 3)])
def test_the_chat_takes_the_task_next_steps_names(tmp_path, mode, number):
    _, _, server, repo, story, (living, _, _) = waiting(tmp_path, mode)
    assert steps(server, living)[-1] == (
        f"{number}. Сцени, що чекають на звірку обстановки (1): для кожної get_stage_task(stage='place_compare', scene_id) і "
        f"save_stage_result, доки left не стане 0; scene_id: {living.id}.")
    task = ok(call(server, 'get_stage_task', {'scene_id': living.id, 'stage': 'place_compare'}))
    result = {'items': [{'n': 1, 'reason': 'різна форма', 'relation': 'contradicts', 'targets': [1]}]}
    saved = ok(call(server, 'save_stage_result', {'scene_id': living.id, 'stage': 'place_compare', 'result': json.dumps(result),
                                                  'task_fingerprint': task['task_fingerprint']}))
    assert (saved['contradictions'], saved['left'], len(card_of(repo, story).contradictions)) == (1, 0, 1)
    assert 'place_compare' not in '\n'.join(steps(server, living))


@pytest.mark.req('LOCATION-ENTRIES')
def test_next_steps_in_obscura_offers_the_separate_run(tmp_path):
    _, _, server, _, _, (living, _, _) = waiting(tmp_path, 'obscura')
    assert steps(server, living)[-1] == (
        "5. Сцени, що чекають на звірку обстановки (1): start_run(action='place_compare') — спершу перегляд без confirm, "
        "запуск із plan_fingerprint лише після згоди автора (коштує грошей).")
