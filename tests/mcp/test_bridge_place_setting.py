"""LOCATION-ENTRIES §4.1 «Окремий запуск `place_setting`»: the separate run of the place setting from the chat (preview,
consent by the plan fingerprint, any writing mode) and the `next_steps` hints for the waiting scenes and for a keyed scene
that now skips the stage, through the real Obscura app."""
import json
from pathlib import Path

import pytest

pytest.importorskip('mcp')

from storygen.domain import SceneCreate  # noqa: E402
from storygen.generation.dependencies import save_manual_prose  # noqa: E402
from storygen.generation.setting_plan import NO_WAITING, SETTING_PLAN_CHANGED, setting_plan  # noqa: E402
from storygen.mcp.bridge import (  # noqa: E402
    BRIDGE_HEADERS, SCOPE_EXTRACT_ONLY, SETTING_FINGERPRINT, SETTING_PLAN_STALE, build_server)
from storygen.storage import series  # noqa: E402
from storygen.web.bridge_marker import SETTING_PLAN_REQUIRED  # noqa: E402

from tests.generation.test_place_setting_batch import keyed  # noqa: E402
from tests.generation.test_place_setting_run import make_flashback, remove_places, three  # noqa: E402
from tests.mcp.test_bridge import call, obscura, text  # noqa: E402
from tests.mcp.test_bridge_settings import ok, spy_writes  # noqa: E402

CATALOG = json.loads((Path(__file__).parents[2] / 'src/storygen/web/static/i18n.json').read_text(encoding='utf-8'))


def setup(tmp_path, mode='chat'):
    """`three`: «Ранок» (Дім / Вітальня) and «Ліс» (Дім / Кухня) wait for their setting, «Ніде» has no places."""
    repo, story, scenes = three(tmp_path / 'data')
    app, http = obscura(tmp_path)
    http.headers.update(BRIDGE_HEADERS)
    repo = app.state.repo
    repo.update_writing_mode(story.id, mode, repo.get_story(story.id).revision)
    return app, http, build_server(http), repo, story, scenes


def runs(app):
    return app.state.coordinator.list_runs()


def refusal(result):
    assert result.is_error
    return text(result).removeprefix('Error executing tool start_run: ')


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('mode', ['chat', 'obscura', 'author'])
def test_preview_then_run_in_every_mode(tmp_path, mode):
    app, http, server, repo, story, (living, kitchen, _) = setup(tmp_path, mode)
    shown = ok(call(server, 'start_run', {'story_id': story.id, 'action': 'place_setting'}))
    assert shown['started'] is False and runs(app) == []
    preview = shown['preview']
    assert (preview['ready'], preview['reason'], preview['scene_ids'], preview['scenes_count'], preview['calls']) == (
        True, None, [living.id, kitchen.id], 2, 4)
    assert preview['cost'] == {'per_call_usd': None, 'total_usd': None, 'typical_usd': None, 'calls': 4, 'reason': None}
    assert preview['plan_fingerprint'] == setting_plan(repo, story.id)['plan_fingerprint']
    assert preview['roles'] == {'memory': {'provider': 'local', 'model': 'memory'}}
    started = ok(call(server, 'start_run', {'story_id': story.id, 'action': 'place_setting', 'confirm': True,
                                            'plan_fingerprint': preview['plan_fingerprint'], 'budget_limit_usd': '0.50'}))
    run = app.state.coordinator.get_run(started['run_id'])
    assert (run.origin, run.request.mode, run.request.scene_id, run.request.budget_limit_usd) == ('mcp', 'place_setting', None, '0.50')
    assert run.request.setting_plan_fingerprint == preview['plan_fingerprint']
    assert ok(call(server, 'get_run', {'run_id': run.id}))['action'] == 'place_setting'


@pytest.mark.req('LOCATION-ENTRIES')
def test_confirm_without_the_fingerprint_starts_nothing(tmp_path):
    """Review focus 4: `confirm=true` without `plan_fingerprint` is refused by the bridge and, past it, by the server."""
    app, http, server, repo, story, _ = setup(tmp_path)
    args = {'story_id': story.id, 'action': 'place_setting', 'confirm': True}
    assert refusal(call(server, 'start_run', args)) == SETTING_FINGERPRINT
    assert refusal(call(server, 'start_run', {**args, 'plan_fingerprint': 'a' * 64})) == SETTING_PLAN_STALE
    direct = http.post('/api/runs', json={'request_id': 'mcp-x', 'request': {'story_id': story.id, 'mode': 'place_setting'}})
    assert direct.status_code == 409 and direct.json()['detail_original'] == SETTING_PLAN_REQUIRED
    old = http.post('/api/runs', json={'request_id': 'mcp-y', 'request': {
        'story_id': story.id, 'mode': 'place_setting', 'setting_plan_fingerprint': 'a' * 64}})
    assert (old.status_code, old.json()['detail_original'], runs(app)) == (409, SETTING_PLAN_CHANGED, [])


@pytest.mark.req('LOCATION-ENTRIES')
def test_run_without_waiting_scenes_is_refused(tmp_path):
    app, http, server, repo, story, (living, kitchen, _) = setup(tmp_path)
    for scene in (living, kitchen):
        keyed(repo, scene)
    preview = ok(call(server, 'start_run', {'story_id': story.id, 'action': 'place_setting'}))['preview']
    assert (preview['ready'], preview['reason'], preview['scene_ids'], preview['scenes_count']) == (False, NO_WAITING, [], 0)
    refused = call(server, 'start_run', {'story_id': story.id, 'action': 'place_setting', 'confirm': True,
                                         'plan_fingerprint': preview['plan_fingerprint']})
    assert refusal(refused) == f'Запуск не готовий: {NO_WAITING}' and runs(app) == []


@pytest.mark.req('LOCATION-ENTRIES')
def test_scope_is_refused_before_any_request(tmp_path):
    app, http, server, repo, story, (living, _, _) = setup(tmp_path)
    writes = spy_writes(http)
    scoped = call(server, 'start_run', {'story_id': story.id, 'action': 'place_setting', 'scope': 'places'})
    assert refusal(scoped) == SCOPE_EXTRACT_ONLY == 'scope задається лише для character_extract'
    assert writes == [] and runs(app) == []


@pytest.mark.req('LOCATION-ENTRIES')
def test_preview_then_run_of_one_scene(tmp_path):
    app, http, server, repo, story, (_, kitchen, _) = setup(tmp_path)
    args = {'story_id': story.id, 'action': 'place_setting', 'scene_id': kitchen.id}
    preview = ok(call(server, 'start_run', args))['preview']
    assert (preview['scene_ids'], preview['calls']) == ([kitchen.id], 2)
    started = ok(call(server, 'start_run', {**args, 'confirm': True, 'plan_fingerprint': preview['plan_fingerprint']}))
    run = app.state.coordinator.get_run(started['run_id'])
    assert (run.request.scene_id, run.checkpoint) == (kitchen.id, {'pending': [kitchen.id]})


@pytest.mark.req('LOCATION-ENTRIES')
def test_bridge_refusal_is_translated():
    uk, en = CATALOG['uk'], CATALOG['en']
    assert [key for key, value in uk.items() if value == SETTING_PLAN_REQUIRED] == ['place_setting.server.bridge_plan_required']
    assert en['place_setting.server.bridge_plan_required'] == (
        'The place setting of scenes from the chat is started with the plan fingerprint the author saw: show the preview first')


def waiting_line(number, scene_ids):
    return (f"{number}. Сцени, що чекають на обстановку місць ({len(scene_ids)}): для кожної get_stage_task(stage="
            f"'place_setting', scene_id) і save_stage_result; scene_id: {', '.join(scene_ids)}.")


def own_line(number, scene_id):
    return (f"{number}. Після пам’яті сцени запишіть сталу обстановку її місць у картки локацій: "
            f"get_stage_task(stage='place_setting', scene_id='{scene_id}') і save_stage_result.")


STAGES = {  # the line of `next_steps` before the place setting lines, by the writing mode
    'chat': ("4. Етапи можна пройти й з чату: get_stage_task(stage='brief') — завдання, get_stage_task(stage='edit') — "
             "редактура чернетки, get_stage_task(stage='memory') — пам’ять затвердженої прози; відповідь зберігає "
             "save_stage_result."),
    'author': ("2. Коли проза готова, пам’ять сцени можна пройти з чату: get_stage_task(stage='memory') і save_stage_result; "
               "або автор будує її в Obscura.")}


def steps(server, scene):
    return text(call(server, 'next_steps', {'scene_id': scene.id})).splitlines()


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('mode, first', [('chat', 5), ('author', 3)])
def test_next_steps_names_the_other_waiting_scenes_to_the_chat(tmp_path, mode, first):
    app, http, server, repo, story, (living, kitchen, _) = setup(tmp_path, mode)
    writes = spy_writes(http)
    assert steps(server, living)[-2:] == [own_line(first, living.id), waiting_line(first + 1, [kitchen.id])]
    keyed(repo, living)  # its own stage is done: no own line, the other scene still waits
    assert steps(server, living)[-2:] == [STAGES[mode], waiting_line(first, [kitchen.id])]
    keyed(repo, kitchen)
    assert 'place_setting' not in '\n'.join(steps(server, living))
    assert writes == []


@pytest.mark.req('LOCATION-ENTRIES')
def test_next_steps_names_at_most_ten_waiting_scenes(tmp_path):
    """Twelve other scenes wait: the first ten are named in book order, the last two are counted."""
    app, http, server, repo, story, (living, kitchen, _) = setup(tmp_path)
    more = [repo.create_scene(story.id, SceneCreate(title=f'Кухня {n}', beats='Хто бере участь: Юлія\nЛокація: Дім / Кухня',
                                                    character_ids=['j'])) for n in range(11)]
    for scene in more:
        save_manual_prose(repo, scene.id, 'На кухні білі стіни.', repo.get_scene(scene.id).revision)
    shown = [kitchen.id, *(scene.id for scene in more[:9])]
    assert steps(server, living)[-1] == (
        "6. Сцени, що чекають на обстановку місць (12): для кожної get_stage_task(stage='place_setting', scene_id) і "
        f"save_stage_result; scene_id: {', '.join(shown)} і ще 2.")


def make_bible(repo, scene):
    """The book becomes the world bible of a new series, as the app makes one."""
    story = repo.get_story(scene.story_id)
    series.set_story_series(repo, story.id, series.create_series(repo, 'Серія').id, None, None, story.revision, bible=True)


def traces_line(line, scene_id):
    return (f"5. {line}, а обстановка, записана з неї раніше, лишилася в картках локацій: "
            f"get_stage_task(stage='place_setting', scene_id='{scene_id}') зніме її.")


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('change, line', [(remove_places, 'Сцена тепер без місць'), (make_flashback, 'Сцена тепер флешбек')],
                         ids=['no_places', 'flashback'])
def test_next_steps_offers_the_task_that_removes_the_traces_of_a_keyed_scene(tmp_path, change, line):
    app, http, server, repo, story, (living, kitchen, _) = setup(tmp_path)
    keyed(repo, living)
    change(repo, living)
    assert steps(server, living)[-2:] == [traces_line(line, living.id), waiting_line(6, [kitchen.id])]
    ok(call(server, 'get_stage_task', {'scene_id': living.id, 'stage': 'place_setting'}))  # removes the traces
    assert repo.get_scene(living.id).place_setting_key is None
    assert 'зніме її' not in '\n'.join(steps(server, living))


@pytest.mark.req('LOCATION-ENTRIES')
def test_next_steps_offers_the_task_that_removes_the_traces_in_a_series_bible(tmp_path):
    """A bible skips the stage for every scene: only the keyed one has a line, and nothing waits."""
    app, http, server, repo, story, (living, kitchen, _) = setup(tmp_path)
    keyed(repo, living)
    make_bible(repo, living)
    assert steps(server, living)[-2:] == [STAGES['chat'], traces_line('Твір тепер біблія серії', living.id)]
    ok(call(server, 'get_stage_task', {'scene_id': living.id, 'stage': 'place_setting'}))
    assert repo.get_scene(living.id).place_setting_key is None
    assert 'place_setting' not in '\n'.join(steps(server, living))


@pytest.mark.req('LOCATION-ENTRIES')
def test_next_steps_in_obscura_offers_the_separate_run(tmp_path):
    app, http, server, repo, story, (living, kitchen, _) = setup(tmp_path, 'obscura')
    run_line = ("Сцени, що чекають на обстановку місць ({count}): start_run(action='place_setting') — спершу перегляд без "
                "confirm, запуск із plan_fingerprint лише після згоди автора (коштує грошей).")
    lines = steps(server, living)
    assert lines[-1] == '5. ' + run_line.format(count=2) and "get_stage_task(stage='place_setting'" not in '\n'.join(lines)
    keyed(repo, kitchen)
    assert steps(server, living)[-1] == '5. ' + run_line.format(count=1)
    keyed(repo, living)
    assert 'place_setting' not in '\n'.join(steps(server, living))


@pytest.mark.req('LOCATION-ENTRIES')
def test_next_steps_in_obscura_offers_the_memory_that_removes_the_traces(tmp_path):
    """The bridge refuses the chat's stage task in «obscura»: a keyed scene that now skips the stage is named with the
    memory stage of the scene, which is followed by its `place_setting` and so removes the traces."""
    app, http, server, repo, story, (living, kitchen, _) = setup(tmp_path, 'obscura')
    keyed(repo, living)
    remove_places(repo, living)
    assert steps(server, living)[-2:] == [
        f"5. Сцена тепер без місць, а обстановка, записана з неї раніше, лишилася в картках локацій: її зніме пам’ять сцени, "
        f"побудована знову, — start_run(action='memory', scene_id='{living.id}'): спершу перегляд без confirm, запуск лише "
        "після згоди автора (коштує грошей).",
        "6. Сцени, що чекають на обстановку місць (1): start_run(action='place_setting') — спершу перегляд без confirm, "
        "запуск із plan_fingerprint лише після згоди автора (коштує грошей)."]
    args = {'story_id': story.id, 'scene_id': living.id, 'action': 'memory'}
    assert ok(call(server, 'start_run', args))['preview']['ready'] is True
    started = ok(call(server, 'start_run', {**args, 'confirm': True}))
    assert app.state.coordinator.get_run(started['run_id']).tasks == [
        {'scene_id': living.id, 'stage': 'memory'}, {'scene_id': living.id, 'stage': 'place_setting'}]