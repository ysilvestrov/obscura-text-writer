"""LOCATION-ENTRIES (stage `place_setting`, design §4.1 «Де запускається», «Коли пропускається»): the stage follows
`memory` of every scene with places in the «obscura» runs and in `rebuild_memory`; a skipped scene asks no model, a failed
stage does not stop the run, and the preview counts and prices the stage."""
from datetime import timedelta

import pytest

from storygen.authoring.blueprints import save_role_settings
from storygen.billing.models import Tariff, utcnow
from storygen.billing.service import save_tariff, set_limit
from storygen.domain import SceneCreate
from storygen.generation.dependencies import save_manual_prose
from storygen.generation.readiness import pending_preview, preview
from storygen.generation.worker import RunCoordinator
from storygen.location_entries import LocationEntry
from storygen.location_setting import SETTING_SCHEMA
from storygen.providers.models import ProviderSettings, RoleSettings
from storygen.providers.streaming import GenerationEvent
from storygen.run_models import RunRequest
from storygen.storage.location_setting import setting_key
from storygen.generation.audit_cost import agreed_cost
from tests.generation.test_location_context import drop_places, lid, setup
from tests.memory.wire_helpers import memory_answer
from tests.storage.test_location_setting_store import PROSE, put, rows

PARQUET = '{"entries":[{"place":"l2","aspect":"floor","text":"світлий паркет","quote":"світлий паркет","same_as":null}]}'
OPENROUTER = 'https://openrouter.ai/api/v1'


def local_role():
    return RoleSettings(provider=ProviderSettings(model='memory'), memory_mode='evidence_delta', context_tokens=32768)


def cloud_role():
    return RoleSettings(provider=ProviderSettings(provider='openrouter', model='cloud-model'), memory_mode='evidence_delta',
                        context_tokens=32768, max_input_chars=80000, max_output_tokens=1000)


def three(tmp_path, role=None):
    """«Ранок» in Дім / Вітальня, «Ліс» in Дім / Кухня, «Ніде» without places; every scene has prose."""
    repo, story, living, kitchen = setup(tmp_path, beats='Хто бере участь: Юлія\nЛокація: Дім / Вітальня\nЮлія чекає.',
                                         other='Локація: Дім / Кухня')
    bare = repo.create_scene(story.id, SceneCreate(title='Ніде', beats='Хто бере участь: Юлія', character_ids=['j']))
    for scene, text in ((living, PROSE), (kitchen, 'На кухні білі стіни.'), (bare, 'Юлія йде.')):
        save_manual_prose(repo, scene.id, text, repo.get_scene(scene.id).revision)
    save_role_settings(repo, story.id, 'memory', role or local_role(), repo.get_story(story.id).revision)
    return repo, repo.get_story(story.id), [repo.get_scene(s.id) for s in (living, kitchen, bare)]


class Gateway:
    """Answers the memory stage from its captured bounds and `place_setting` with `setting` (ending with `finish`, or
    raising `broken` mid-stream); records (stage, scene)."""

    def __init__(self, setting=PARQUET, finish='stop', broken=None):
        self.setting, self.finish, self.broken = setting, finish, broken
        self.calls = []

    def stream(self, context, cancel):
        self.calls.append((context.stage, context.scene_id))
        if context.stage == 'memory':
            yield GenerationEvent(type='delta', text=memory_answer(context))
            yield GenerationEvent(type='terminal', finish_reason='stop')
            return
        yield GenerationEvent(type='delta', text=self.setting)
        if self.broken is not None:
            raise self.broken
        yield GenerationEvent(type='terminal', finish_reason=self.finish)


def rebuild(story, scene, **extra):
    return RunRequest(story_id=story.id, scene_id=scene.id, mode='rebuild_memory', **extra)


def pairs(tasks):
    return [(task['scene_id'], task['stage']) for task in tasks]


def setting_calls(gateway):
    return [call for call in gateway.calls if call[0] == 'place_setting']


@pytest.mark.req('LOCATION-ENTRIES')
def test_rebuild_memory_tasks_have_place_setting_after_memory_for_scenes_with_places(tmp_path):
    repo, story, (living, kitchen, bare) = three(tmp_path)
    run = RunCoordinator(repo, lambda _: Gateway()).enqueue(rebuild(story, living), 'tasks')
    assert pairs(run.tasks) == [
        (living.id, 'memory'), (living.id, 'place_setting'), (living.id, 'place_compare'),
        (kitchen.id, 'memory'), (kitchen.id, 'place_setting'), (kitchen.id, 'place_compare'), (bare.id, 'memory')]


@pytest.mark.req('LOCATION-ENTRIES')
def test_memory_stage_run_is_followed_by_place_setting(tmp_path):
    repo, story, (living, _, _) = three(tmp_path)
    run = RunCoordinator(repo, lambda _: Gateway()).enqueue(
        RunRequest(story_id=story.id, scene_id=living.id, mode='stage', stage='memory'), 'one')
    assert pairs(run.tasks) == [(living.id, 'memory'), (living.id, 'place_setting'), (living.id, 'place_compare')]


@pytest.mark.req('LOCATION-ENTRIES')
def test_other_stage_run_has_no_place_setting(tmp_path):
    repo, story, (living, _, _) = three(tmp_path)
    save_role_settings(repo, story.id, 'planner', RoleSettings(provider=ProviderSettings(model='planner')),
                       repo.get_story(story.id).revision)
    run = RunCoordinator(repo, lambda _: Gateway()).enqueue(
        RunRequest(story_id=story.id, scene_id=living.id, mode='stage', stage='brief'), 'brief')
    assert pairs(run.tasks) == [(living.id, 'brief')]


@pytest.mark.req('LOCATION-ENTRIES')
def test_remaining_run_puts_place_setting_between_memory_and_evaluation(tmp_path, monkeypatch):
    from storygen.evaluation.models import EvaluatorConfig
    from storygen.evaluation.story_adapter import EvaluationSettings
    repo, story, (living, kitchen, bare) = three(tmp_path)
    settings = EvaluationSettings(config=EvaluatorConfig(provider='codex_cli', max_input_chars=100000), policy='report')
    repo.write_evaluator_settings(story.id, settings.model_dump())
    # Readiness (roles, budget) is not what this test is about: only which tasks the run plans.
    monkeypatch.setattr('storygen.generation.readiness.preview', lambda repo, request: {'ready': True})
    run = RunCoordinator(repo, lambda _: None).enqueue(RunRequest(story_id=story.id, mode='remaining', scene_id=kitchen.id), 'rest')
    assert pairs(run.tasks) == [
        (kitchen.id, 'brief'), (kitchen.id, 'draft'), (kitchen.id, 'edit'), (kitchen.id, 'memory'),
        (kitchen.id, 'place_setting'), (kitchen.id, 'place_compare'), (kitchen.id, 'evaluate'),
        (bare.id, 'brief'), (bare.id, 'draft'), (bare.id, 'edit'), (bare.id, 'memory'), (bare.id, 'evaluate')]


@pytest.mark.req('LOCATION-ENTRIES')
def test_rebuild_memory_writes_the_setting_of_each_scene(tmp_path):
    repo, story, (living, kitchen, bare) = three(tmp_path)
    gateway = Gateway()
    worker = RunCoordinator(repo, lambda _: gateway)
    run = worker.enqueue(rebuild(story, living), 'build')
    worker._execute(run.id)
    assert (worker.get_run(run.id).state, worker.get_run(run.id).warning) == ('completed', None)
    assert gateway.calls == [('memory', living.id), ('place_setting', living.id), ('memory', kitchen.id),
                             ('place_setting', kitchen.id), ('memory', bare.id)]
    assert rows(repo, story, lid(story, 'Дім', 'Вітальня')) == [
        ('floor', 'світлий паркет', 'memory', 'from_scene', living.id, [(living.id, 'світлий паркет')])]
    assert [repo.get_scene(s.id).place_setting_key for s in (living, kitchen, bare)] == [
        setting_key(repo.get_scene(living.id)), setting_key(repo.get_scene(kitchen.id)), None]


@pytest.mark.req('LOCATION-ENTRIES')
def test_unchanged_scene_is_skipped_without_a_call(tmp_path):
    repo, story, (living, kitchen, _) = three(tmp_path)
    first = RunCoordinator(repo, lambda _: Gateway())
    first._execute(first.enqueue(rebuild(story, living, memory_until_scene_id=living.id), 'first').id)
    applied = repo.get_scene(living.id)
    revision = repo.get_story(story.id).revision
    gateway = Gateway()
    worker = RunCoordinator(repo, lambda _: gateway)
    run = worker.enqueue(rebuild(story, living, memory_until_scene_id=living.id), 'again')
    worker._execute(run.id)
    run = worker.get_run(run.id)
    assert (run.state, run.warning) == ('completed', None)
    assert setting_calls(gateway) == []
    assert repo.get_story(story.id).revision == revision
    assert (repo.get_scene(living.id).place_setting_key, repo.get_scene(living.id).revision) == (
        applied.place_setting_key, applied.revision)
    assert run.tasks[1] == {'scene_id': living.id, 'stage': 'place_setting', 'skipped': 'unchanged'}
    assert [e.data for e in worker.list_events(run.id) if e.type == 'reused' and e.data['stage'] == 'place_setting'] == [
        {'stage': 'place_setting', 'scene_id': living.id, 'skipped': 'unchanged'}]


@pytest.mark.req('LOCATION-ENTRIES')
def test_flashback_scene_gets_no_place_setting_task(tmp_path):
    """A flashback never runs the stage and had no traces: the run plans no task for it, so the preview and the
    progress count no call (design §4.1, the harness plan's «Запуск»)."""
    repo, story, (living, _, _) = three(tmp_path)
    repo.update_scene_metadata(living.id, {'flashback': True}, repo.get_scene(living.id).revision)
    gateway = Gateway()
    worker = RunCoordinator(repo, lambda _: gateway)
    run = worker.enqueue(RunRequest(story_id=story.id, scene_id=living.id, mode='stage', stage='memory'), 'flashback')
    worker._execute(run.id)
    run = worker.get_run(run.id)
    assert (run.state, run.tasks, setting_calls(gateway)) == ('completed', [{'scene_id': living.id, 'stage': 'memory'}], [])
    assert repo.get_scene(living.id).place_setting_key is None


def remove_places(repo, scene):
    repo.update_scene_plan(scene.id, 'Хто бере участь: Юлія\nЮлія чекає.', repo.get_scene(scene.id).revision)


def make_flashback(repo, scene):
    repo.update_scene_metadata(scene.id, {'flashback': True}, repo.get_scene(scene.id).revision)


def make_bible(repo, scene):
    with repo.db.connection() as db:
        story = repo._active_story(db, scene.story_id)
        repo._save_story(db, story.model_copy(update={'series_id': story.id, 'series_bible': True}))
    repo.db.bump_generation()


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('change,reason', [(drop_places, 'no_places'), (make_flashback, 'flashback'),
                                           (make_bible, 'bible')],
                         ids=['no_places', 'flashback', 'bible'])
def test_scene_without_places_clears_its_traces(tmp_path, change, reason):
    """The author removed the places of a scene (made it a flashback, the book a world bible) after its stage: the next run removes its
    traces and clears its key, with no model call."""
    repo, story, (living, _, _) = three(tmp_path)
    first = RunCoordinator(repo, lambda _: Gateway())
    first._execute(first.enqueue(rebuild(story, living, memory_until_scene_id=living.id), 'first').id)
    change(repo, living)
    gateway = Gateway()
    worker = RunCoordinator(repo, lambda _: gateway)
    run = worker.enqueue(rebuild(story, living, memory_until_scene_id=living.id, pause_after=['memory']), 'again')
    worker._execute(run.id)
    revision = repo.get_story(story.id).revision   # after the scene's memory: only the stage is measured
    worker.resume(run.id)
    worker._execute(run.id)
    run = worker.get_run(run.id)
    assert (run.state, run.warning, setting_calls(gateway)) == ('completed', None, [])
    assert run.tasks[1] == {'scene_id': living.id, 'stage': 'place_setting', 'skipped': reason}
    assert [e.data for e in worker.list_events(run.id) if e.type == 'reused' and e.data['stage'] == 'place_setting'] == [
        {'stage': 'place_setting', 'scene_id': living.id, 'skipped': reason}]
    assert rows(repo, story, lid(story, 'Дім', 'Вітальня')) == []
    assert repo.get_scene(living.id).place_setting_key is None
    assert repo.get_story(story.id).revision == revision + 1


@pytest.mark.req('LOCATION-ENTRIES')
def test_scene_without_places_and_key_is_skipped_without_change(tmp_path):
    """Places removed while the run waits after the memory, before the stage ever ran for the scene: a plain skip."""
    repo, story, (living, _, _) = three(tmp_path)
    gateway = Gateway()
    worker = RunCoordinator(repo, lambda _: gateway)
    run = worker.enqueue(rebuild(story, living, memory_until_scene_id=living.id, pause_after=['memory']), 'planned')
    worker._execute(run.id)
    remove_places(repo, living)
    # A trace of the scene without its key: only a scene with a key is cleared.
    put(repo, story, lid(story, 'Дім', 'Вітальня'), LocationEntry(
        id='le_lamp', aspect='lighting', text='лампа', availability='from_scene', available_from_scene_id=living.id,
        origin='memory', sources=[{'scene_id': living.id, 'quote': 'лампа'}]))
    revision = repo.get_story(story.id).revision
    worker.resume(run.id)
    worker._execute(run.id)
    run = worker.get_run(run.id)
    assert (run.state, run.warning, setting_calls(gateway)) == ('completed', None, [])
    assert run.tasks[1] == {'scene_id': living.id, 'stage': 'place_setting', 'skipped': 'no_places'}
    assert repo.get_scene(living.id).place_setting_key is None
    assert repo.get_story(story.id).revision == revision
    assert rows(repo, story, lid(story, 'Дім', 'Вітальня')) == [
        ('lighting', 'лампа', 'memory', 'from_scene', living.id, [(living.id, 'лампа')])]


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('gateway,error', [
    (Gateway('не JSON'), SETTING_SCHEMA),
    (Gateway(finish='length'), 'Вичерпано ліміт відповіді'),
    (Gateway(broken=ConnectionError('обрив')), 'Потік або збереження checkpoint перервано. Автоматичного повтору немає.'),
], ids=['schema', 'output_limit', 'provider'])
def test_failed_place_setting_keeps_memory_and_run_goes_on(tmp_path, gateway, error):
    repo, story, (living, kitchen, bare) = three(tmp_path)
    worker = RunCoordinator(repo, lambda _: gateway)
    run = worker.enqueue(rebuild(story, living), 'broken')
    worker._execute(run.id)
    run = worker.get_run(run.id)
    assert (run.state, run.error, run.warning, run.cursor) == (
        'completed', None, f'Сцена «Ранок»: {error}\nСцена «Ліс»: {error}', 7)
    assert gateway.calls == [('memory', living.id), ('place_setting', living.id), ('memory', kitchen.id),
                             ('place_setting', kitchen.id), ('memory', bare.id)]
    memory = [a for a in repo.list_attempts(story.id, run.id) if a.stage == 'memory']
    assert [(a.scene_id, a.state) for a in memory] == [(living.id, 'completed'), (kitchen.id, 'completed'), (bare.id, 'completed')]
    assert [repo.get_scene(s.id).heads['memory'] for s in (living, kitchen, bare)] == [a.result_version_id for a in memory]
    failed = [a for a in repo.list_attempts(story.id, run.id) if a.stage == 'place_setting']
    assert [(a.scene_id, a.state, a.error) for a in failed] == [(living.id, 'failed', error), (kitchen.id, 'failed', error)]
    assert [repo.get_scene(s.id).place_setting_key for s in (living, kitchen)] == [None, None]
    assert rows(repo, story, lid(story, 'Дім', 'Вітальня')) == []


@pytest.mark.req('LOCATION-ENTRIES')
def test_preview_counts_place_setting_calls(tmp_path):
    repo, story, (living, _, _) = three(tmp_path, cloud_role())
    save_tariff(repo, Tariff(provider='openrouter', model='cloud-model', base_url=OPENROUTER, input_per_million='1',
                             output_per_million='2', source='test tariff', kind='manual',
                             expires_at=(utcnow() + timedelta(days=1)).isoformat()))
    set_limit(repo, 'story:' + story.id, '10', 0)
    result = preview(repo, rebuild(story, living))
    # 3 memory calls, 2 place_setting calls, a place_compare after each and up to one automatic retry of each memory call (stage auto-retry §3).
    assert (result['ready'], result['reason'], result['calls']) == (True, None, 10)
    # Input of every call: 80000 * 4 + 256 tokens at $1/M. Memory: 1000 output tokens at $2/M → 0.322256;
    # place_setting: 4000 output tokens → 0.328256; place_compare: 3000 → 0.326256.
    # 6 · 0.322256 + 2 · 0.328256 + 2 · 0.326256 = 3.24256, rounded up.
    assert agreed_cost(result['cost']) == {'per_call_usd': '0.3283', 'total_usd': '3.2426', 'calls': 10, 'reason': None}
    assert result['roles'] == {'memory': {'provider': 'openrouter', 'model': 'cloud-model'}}


@pytest.mark.req('LOCATION-ENTRIES')
def test_preview_of_a_memory_stage_counts_its_place_setting(tmp_path):
    repo, story, (living, _, bare) = three(tmp_path)
    request = lambda scene: RunRequest(story_id=story.id, scene_id=scene.id, mode='stage', stage='memory')
    # the memory call, its possible automatic retry and, for a scene with places, its place_setting and place_compare calls
    assert (preview(repo, request(living))['calls'], preview(repo, request(bare))['calls']) == (4, 2)


@pytest.mark.req('LOCATION-ENTRIES')
def test_fingerprint_changes_with_place_setting_cost(tmp_path):
    repo, story, (living, _, bare) = three(tmp_path, cloud_role())
    save_tariff(repo, Tariff(provider='openrouter', model='cloud-model', base_url=OPENROUTER, input_per_million='1',
                             output_per_million='2', source='test tariff', kind='manual',
                             expires_at=(utcnow() + timedelta(days=1)).isoformat()))
    set_limit(repo, 'story:' + story.id, '10', 0)
    before = preview(repo, rebuild(story, living))
    repo.update_scene_plan(bare.id, 'Хто бере участь: Юлія\nЛокація: Ліс', repo.get_scene(bare.id).revision)
    after = preview(repo, rebuild(story, living))
    # 6 · 0.322256 + 2 · (0.328256 + 0.326256) = 3.24256 and 6 · 0.322256 + 3 · (0.328256 + 0.326256) = 3.897072, rounded up
    assert (before['cost']['total_usd'], after['cost']['total_usd']) == ('3.2426', '3.8971')
    assert after['plan_fingerprint'] != before['plan_fingerprint']


@pytest.mark.req('LOCATION-ENTRIES')
def test_fingerprint_changes_with_place_setting_scenes_without_a_price(tmp_path):
    repo, story, (living, _, bare) = three(tmp_path)
    before = preview(repo, rebuild(story, living))
    repo.update_scene_plan(bare.id, 'Хто бере участь: Юлія\nЛокація: Ліс', repo.get_scene(bare.id).revision)
    after = preview(repo, rebuild(story, living))
    assert (before['cost'], after['cost']) == ({'per_call_usd': None, 'total_usd': None, 'typical_usd': None, 'calls': 10, 'reason': None},
                                               {'per_call_usd': None, 'total_usd': None, 'typical_usd': None, 'calls': 12, 'reason': None})
    assert after['plan_fingerprint'] != before['plan_fingerprint']


@pytest.mark.req('LOCATION-ENTRIES')
def test_resume_at_place_setting_previews_the_memory_role(tmp_path):
    repo, story, (living, _, _) = three(tmp_path)
    worker = RunCoordinator(repo, lambda _: Gateway())
    run = worker.enqueue(rebuild(story, living, pause_after=['memory']), 'paused')
    worker._execute(run.id)
    run = worker.get_run(run.id)
    assert (run.state, run.tasks[run.cursor]) == ('paused', {'scene_id': living.id, 'stage': 'place_setting'})
    result = pending_preview(repo, run)
    # 6 tasks left (the place_setting and place_compare of scene 1, then the memory of scenes 2 and 3 with one more of
    # each) and a retry of each memory; the two have no retry, so scene 1 adds none.
    assert (result['ready'], result['reason'], result['calls'], result['auto_retries']) == (True, None, 8, 2)
    assert result['roles'] == {'memory': {'provider': 'local', 'model': 'memory'}}


@pytest.mark.req('LOCATION-ENTRIES')
def test_resumed_run_starts_at_place_setting(tmp_path):
    repo, story, (living, kitchen, bare) = three(tmp_path)
    gateway = Gateway()
    worker = RunCoordinator(repo, lambda _: gateway)
    run = worker.enqueue(rebuild(story, living, pause_after=['memory']), 'paused')
    worker._execute(run.id)
    assert (worker.get_run(run.id).state, gateway.calls) == ('paused', [('memory', living.id)])
    assert (worker.resume(run.id).state, worker.get_run(run.id).cursor) == ('queued', 1)
    worker._execute(run.id)
    assert (worker.get_run(run.id).state, gateway.calls) == ('paused', [('memory', living.id), ('place_setting', living.id),
                                                                        ('memory', kitchen.id)])
    assert repo.get_scene(living.id).place_setting_key == setting_key(repo.get_scene(living.id))


def boom():
    raise RuntimeError('зламано')


def exploding(repo, gateway):
    """A coordinator whose memory call goes to `gateway` and whose next gateway cannot even be created."""
    makers = iter([lambda: gateway, boom])
    return RunCoordinator(repo, lambda _: next(makers)())


@pytest.mark.req('LOCATION-ENTRIES')
def test_unexpected_error_before_the_attempt_is_logged_and_run_goes_on(tmp_path, caplog):
    repo, story, (living, _, _) = three(tmp_path)
    gateway = Gateway()
    worker = exploding(repo, gateway)
    run = worker.enqueue(rebuild(story, living, memory_until_scene_id=living.id), 'boom')
    worker._execute(run.id)
    run = worker.get_run(run.id)
    assert (run.state, run.error, run.warning, run.cursor) == ('completed', None, 'Сцена «Ранок»: Обстановку місць не записано', 3)
    assert gateway.calls == [('memory', living.id)]
    logged = [r for r in caplog.records if r.exc_info]
    assert [(r.name, r.levelname, r.exc_info[0], str(r.exc_info[1])) for r in logged] == [
        ('storygen.generation.worker', 'ERROR', RuntimeError, 'зламано')]


def unreadable(view, scene):
    raise OSError('диск недоступний')


@pytest.mark.req('LOCATION-ENTRIES')
def test_unexpected_error_while_building_the_context_is_logged_and_run_goes_on(tmp_path, caplog, monkeypatch):
    repo, story, (living, _, _) = three(tmp_path)
    monkeypatch.setattr('storygen.storage.location_setting.setting_material', unreadable)
    gateway = Gateway()
    worker = RunCoordinator(repo, lambda _: gateway)
    run = worker.enqueue(rebuild(story, living, memory_until_scene_id=living.id), 'unreadable')
    worker._execute(run.id)
    run = worker.get_run(run.id)
    assert (run.state, run.error, run.warning, run.cursor) == ('completed', None, 'Сцена «Ранок»: Обстановку місць не записано', 3)
    assert gateway.calls == [('memory', living.id)]
    assert repo.get_scene(living.id).place_setting_key is None
    logged = [r for r in caplog.records if r.exc_info]
    assert [(r.name, r.levelname, r.exc_info[0], str(r.exc_info[1])) for r in logged] == [
        ('storygen.generation.worker', 'ERROR', OSError, 'диск недоступний')]


@pytest.mark.req('LOCATION-ENTRIES')
def test_old_failed_attempt_of_the_scene_is_not_reported_for_a_new_failure(tmp_path):
    from storygen.domain import StageAttempt
    repo, story, (living, _, _) = three(tmp_path)
    gateway = Gateway()
    worker = exploding(repo, gateway)
    run = worker.enqueue(rebuild(story, living, memory_until_scene_id=living.id, pause_after=['memory']), 'old')
    worker._execute(run.id)
    repo.save_attempt(StageAttempt(id='old-attempt', run_id=run.id, story_id=story.id, scene_id=living.id,
                                   stage='place_setting', context={}, partial_path='old.txt', state='failed',
                                   error='Стара помилка'))
    worker.resume(run.id, repeat_interrupted=True)  # the author repeats the failed step
    worker._execute(run.id)
    run = worker.get_run(run.id)
    assert (run.state, run.warning, run.cursor) == ('completed', 'Сцена «Ранок»: Обстановку місць не записано', 3)


@pytest.mark.req('LOCATION-ENTRIES')
def test_preview_does_not_count_place_setting_of_a_flashback(tmp_path):
    repo, story, (living, _, _) = three(tmp_path)
    make_flashback(repo, living)
    result = preview(repo, rebuild(story, living))
    assert (result['ready'], result['calls']) == (True, 5 + 3)  # and up to one automatic retry of each memory call


@pytest.mark.req('LOCATION-ENTRIES')
def test_preview_does_not_count_place_setting_in_a_series_bible(tmp_path):
    repo, story, (living, _, _) = three(tmp_path)
    make_bible(repo, living)
    result = preview(repo, rebuild(story, living))
    assert (result['ready'], result['calls']) == (True, 3 + 3)  # and up to one automatic retry of each memory call


@pytest.mark.req('LOCATION-ENTRIES')
def test_fingerprint_changes_when_a_scene_becomes_a_flashback(tmp_path):
    repo, story, (living, _, _) = three(tmp_path)
    before = preview(repo, rebuild(story, living))
    make_flashback(repo, living)
    after = preview(repo, rebuild(story, living))
    assert after['plan_fingerprint'] != before['plan_fingerprint']


@pytest.mark.req('LOCATION-ENTRIES')
def test_resume_preview_does_not_count_the_clearing_task(tmp_path):
    """A scene that had the stage applied and lost its places keeps its task to clear the traces: no model call."""
    repo, story, (living, _, _) = three(tmp_path)
    first = RunCoordinator(repo, lambda _: Gateway())
    first._execute(first.enqueue(rebuild(story, living, memory_until_scene_id=living.id), 'first').id)
    drop_places(repo, living)
    worker = RunCoordinator(repo, lambda _: Gateway())
    run = worker.enqueue(rebuild(story, living, pause_after=['memory']), 'again')
    worker._execute(run.id)
    run = worker.get_run(run.id)
    assert (run.state, run.tasks[run.cursor]) == ('paused', {'scene_id': living.id, 'stage': 'place_setting'})
    assert pending_preview(repo, run)['calls'] == 4 + 2  # and a retry of each memory left


@pytest.mark.req('LOCATION-ENTRIES')
def test_resume_preview_does_not_count_a_flashback_made_after_the_plan(tmp_path):
    repo, story, (living, _, _) = three(tmp_path)
    worker = RunCoordinator(repo, lambda _: Gateway())
    run = worker.enqueue(rebuild(story, living, pause_after=['memory']), 'later')
    worker._execute(run.id)
    make_flashback(repo, living)
    run = worker.get_run(run.id)
    assert pending_preview(repo, run)['calls'] == 4 + 2  # and a retry of each memory left
