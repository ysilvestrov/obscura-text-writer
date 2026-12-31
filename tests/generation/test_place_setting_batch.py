"""LOCATION-ENTRIES (design §4.1 «Окремий запуск `place_setting`», owner decision 2026-12-19 «Окрема дія»): the run of
the stage for every scene waiting for its setting — the plan and its fingerprint, the queue, the pinned scenes, the skip
checked again before each scene, the scene failure as a warning, the stop on a provider or budget failure, and resume."""
import pytest
from pydantic import ValidationError

from storygen.billing.models import BudgetError
from storygen.billing.service import set_limit
from storygen.characters.extract_plan import NO_BUDGET_LIMIT
from storygen.domain import RevisionConflict, SceneCreate
from storygen.generation.dependencies import save_manual_prose
from storygen.generation.readiness import pending_preview, preview
from storygen.generation.run_progress import run_progress
from storygen.generation.setting_context import SETTING_REFUSED
from storygen.generation.setting_plan import NO_WAITING, SETTING_PLAN_CHANGED, SETTING_RUNNING, setting_plan
from storygen.generation.worker import RunCoordinator
from storygen.location_setting import SETTING_SCHEMA
from storygen.providers.policy import ModelPolicyBlocked
from storygen.providers.streaming import GenerationEvent
from storygen.run_models import SETTING_FINGERPRINT_ONLY, RunRequest
from storygen.storage.location_setting import setting_key
from storygen.storage.locations import locations_view
from storygen.generation.audit_cost import agreed_cost
from tests.generation.test_audit_run import drive
from tests.generation.test_location_context import lid, setup
from tests.generation.test_memory_build import tariff
from tests.generation.test_place_setting_run import PARQUET, Gateway, cloud_role, make_flashback, three
from tests.storage.test_location_setting_store import PROSE, rows

PROVIDER_STOP = 'Потік або збереження checkpoint перервано. Автоматичного повтору немає.'


def write_key(repo, scene, key):
    """Writes `key` as the scene's stage key."""
    current = repo.get_scene(scene.id)
    with repo.db.connection() as db:
        repo._save_scene(db, current.model_copy(update={'place_setting_key': key}))
    repo.db.bump_generation()


def keyed(repo, scene):
    """Writes the scene's own current `setting_key` as its stage key: the stage is done for it."""
    write_key(repo, scene, setting_key(repo.get_scene(scene.id)))


def request(story, fingerprint=None):
    return RunRequest(story_id=story.id, mode='place_setting', setting_plan_fingerprint=fingerprint)


def setting_calls(gateway):
    return [scene_id for stage, scene_id in gateway.calls if stage == 'place_setting']


class Hooked(Gateway):
    """A `Gateway` that runs `during[i]` inside call `i` before its answer."""

    def __init__(self, during, **kwargs):
        super().__init__(**kwargs)
        self.during = during

    def stream(self, context, cancel):
        self.during.get(len(self.calls), lambda: None)()
        yield from super().stream(context, cancel)


class Refusing(Gateway):
    """The model refuses in words: not JSON, flagged as a refusal."""

    def stream(self, context, cancel):
        self.calls.append((context.stage, context.scene_id))
        yield GenerationEvent(type='delta', text='Не можу допомогти з цим.')
        yield GenerationEvent(type='terminal', finish_reason='stop', refusal=True)


class Failing(Gateway):
    """Ends every call with an error event of the given failure category."""

    def __init__(self, category, message):
        super().__init__()
        self.category, self.message = category, message

    def stream(self, context, cancel):
        self.calls.append((context.stage, context.scene_id))
        yield GenerationEvent(type='error', message=self.message, failure={'category': self.category, 'message': self.message})


@pytest.mark.req('LOCATION-ENTRIES')
def test_setting_plan_lists_waiting_scenes(tmp_path):
    """Waiting: places and prose, no key or another key than `setting_key`. Not waiting: the same key, a flashback, no
    prose, no places. The order is the book's order, not the order of creation."""
    repo, story, (living, kitchen, bare) = three(tmp_path)
    garden = repo.create_scene(story.id, SceneCreate(title='Сад', beats='Хто бере участь: Юлія\nЛокація: Сад', character_ids=['j']))
    memory = repo.create_scene(story.id, SceneCreate(title='Спогад', beats='Хто бере участь: Юлія\nЛокація: Сад', character_ids=['j']))
    save_manual_prose(repo, memory.id, 'У саду цвіте яблуня.', repo.get_scene(memory.id).revision)
    make_flashback(repo, memory)
    porch = repo.create_scene(story.id, SceneCreate(title='Ґанок', beats='Хто бере участь: Юлія\nЛокація: Дім / Ґанок', character_ids=['j']))
    save_manual_prose(repo, porch.id, 'На ґанку стоїть лава.', repo.get_scene(porch.id).revision)
    keyed(repo, living)
    write_key(repo, kitchen, 'a' * 64)  # an older key: the scene waits again
    order = [porch.id, living.id, kitchen.id, bare.id, garden.id, memory.id]
    repo.reorder_scenes(story.id, order, repo.get_story(story.id).revision)
    plan = setting_plan(repo, story.id)
    assert (plan['scene_ids'], plan['calls'], plan['ready'], plan['reason']) == ([porch.id, kitchen.id], 4, True, None)  # and a place_compare after each
    assert plan['cost'] == {'per_call_usd': None, 'total_usd': None, 'typical_usd': None, 'calls': 4, 'reason': None}


@pytest.mark.req('LOCATION-ENTRIES')
def test_setting_plan_without_waiting_scenes_is_not_ready(tmp_path):
    repo, story, (living, kitchen, _) = three(tmp_path)
    keyed(repo, living)
    keyed(repo, kitchen)
    plan = setting_plan(repo, story.id)
    assert (plan['scene_ids'], plan['calls'], plan['ready'], plan['reason']) == ([], 0, False, NO_WAITING)


@pytest.mark.req('LOCATION-ENTRIES')
def test_setting_plan_fingerprint_changes_with_key(tmp_path):
    """A new prose head moves the scene's key: the same waiting scenes, another plan."""
    repo, story, (living, kitchen, _) = three(tmp_path)
    before = setting_plan(repo, story.id)
    save_manual_prose(repo, living.id, 'У вітальні темні стіни.', repo.get_scene(living.id).revision)
    after = setting_plan(repo, story.id)
    assert (before['scene_ids'], after['scene_ids']) == ([living.id, kitchen.id], [living.id, kitchen.id])
    assert len(after['plan_fingerprint']) == 64
    assert after['plan_fingerprint'] != before['plan_fingerprint']


@pytest.mark.req('LOCATION-ENTRIES')
def test_setting_plan_of_a_cloud_role_needs_a_budget_limit_and_prices_the_calls(tmp_path):
    repo, story, _ = three(tmp_path, cloud_role())
    tariff(repo)
    unlimited = setting_plan(repo, story.id)
    assert (unlimited['ready'], unlimited['reason']) == (False, NO_BUDGET_LIMIT)
    set_limit(repo, 'story:' + story.id, '10', 0)
    plan = setting_plan(repo, story.id)
    assert (plan['ready'], plan['reason']) == (True, None)
    # Input of each call: 80000 * 4 + 256 tokens at $1/M, 4000 output tokens at $2/M → 0.328256, and 3000 of the
    # place_compare after it → 0.326256; two scenes → 1.309024, up.
    assert agreed_cost(plan['cost']) == {'per_call_usd': '0.3283', 'total_usd': '1.3091', 'calls': 4, 'reason': None}
    assert plan['plan_fingerprint'] != unlimited['plan_fingerprint']


@pytest.mark.req('LOCATION-ENTRIES')
def test_preview_of_the_mode_has_the_readiness_shape(tmp_path):
    repo, story, (living, kitchen, _) = three(tmp_path)
    result = preview(repo, request(story))
    assert (result['ready'], result['reason'], result['scene_ids'], result['calls'], result['evaluator'], result['warnings']) == (
        True, None, [living.id, kitchen.id], 4, None, [])
    assert result['roles'] == {'memory': {'provider': 'local', 'model': 'memory'}}


@pytest.mark.req('LOCATION-ENTRIES')
def test_request_fields_of_the_mode():
    with pytest.raises(ValidationError, match=SETTING_FINGERPRINT_ONLY):
        RunRequest(story_id='s', mode='memory_entities', setting_plan_fingerprint='a' * 64)
    with pytest.raises(ValidationError, match='String should match pattern'):
        RunRequest(story_id='s', mode='place_setting', setting_plan_fingerprint='A' * 64)
    # Not written while empty, so the runs of other modes stay readable for an older build.
    assert 'setting_plan_fingerprint' not in RunRequest(story_id='s', mode='memory_entities').model_dump(mode='json')


@pytest.mark.req('LOCATION-ENTRIES')
def test_place_setting_run_calls_each_scene_in_order(tmp_path):
    repo, story, (living, kitchen, bare) = three(tmp_path)
    gateway = Gateway()
    worker = RunCoordinator(repo, lambda _: gateway)
    run = worker.enqueue(request(story, setting_plan(repo, story.id)['plan_fingerprint']), 'setting')
    assert (run.tasks, run.checkpoint, run.planned_telemetry) == (
        [], {'pending': [living.id, kitchen.id]}, {'roles': {'memory': {'provider': 'local', 'model': 'memory'}}, 'calls': 4})
    run = drive(worker, run.id)
    assert (run.state, run.error, run.warning, run.checkpoint) == ('completed', None, None, {'pending': []})
    assert gateway.calls == [('place_setting', living.id), ('place_setting', kitchen.id)]
    assert rows(repo, story, lid(story, 'Дім', 'Вітальня')) == [
        ('floor', 'світлий паркет', 'memory', 'from_scene', living.id, [(living.id, 'світлий паркет')])]
    assert [repo.get_scene(s.id).place_setting_key for s in (living, kitchen, bare)] == [
        setting_key(repo.get_scene(living.id)), setting_key(repo.get_scene(kitchen.id)), None]
    assert [e.data['stage'] for e in worker.list_events(run.id) if e.type == 'stage_started'] == ['place_setting', 'place_setting']


@pytest.mark.req('LOCATION-ENTRIES')
def test_locations_view_counts_the_waiting_scenes_and_none_after_a_run_that_wrote_them_all(tmp_path):
    """The «Локації» page's «Записати обстановку сцен (N)» (design §4.1): N is the plan's scene count; after a run that
    wrote every waiting scene N is 0 and the page offers no button."""
    repo, story, _ = three(tmp_path)
    assert locations_view(repo, story.id)['waiting_scenes'] == 2
    worker = RunCoordinator(repo, lambda _: Gateway())
    run = drive(worker, worker.enqueue(request(story, setting_plan(repo, story.id)['plan_fingerprint']), 'setting').id)
    assert (run.state, locations_view(repo, story.id)['waiting_scenes']) == ('completed', 0)


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('mode', ['obscura', 'chat', 'author'])
def test_place_setting_run_is_allowed_in_every_writing_mode(tmp_path, mode):
    repo, story, (living, kitchen, _) = three(tmp_path)
    repo.update_writing_mode(story.id, mode, repo.get_story(story.id).revision)
    gateway = Gateway()
    worker = RunCoordinator(repo, lambda _: gateway)
    run = drive(worker, worker.enqueue(request(story), 'setting').id)
    assert (run.state, setting_calls(gateway)) == ('completed', [living.id, kitchen.id])


@pytest.mark.req('LOCATION-ENTRIES')
def test_place_setting_run_skips_scene_that_became_flashback(tmp_path):
    repo, story, (living, kitchen, _) = three(tmp_path)
    gateway = Gateway()
    worker = RunCoordinator(repo, lambda _: gateway)
    run = worker.enqueue(request(story), 'setting')
    make_flashback(repo, living)
    run = drive(worker, run.id)
    assert (run.state, run.warning, run.checkpoint) == ('completed', None, {'pending': []})
    assert setting_calls(gateway) == [kitchen.id]
    assert [e.data for e in worker.list_events(run.id) if e.type == 'reused'] == [
        {'stage': 'place_setting', 'scene_id': living.id, 'skipped': 'flashback'}]
    assert repo.get_scene(living.id).place_setting_key is None


@pytest.mark.req('LOCATION-ENTRIES')
def test_place_setting_run_failure_warns_and_continues(tmp_path):
    repo, story, (living, kitchen, _) = three(tmp_path)
    gateway = Gateway('не JSON')
    worker = RunCoordinator(repo, lambda _: gateway)
    run = drive(worker, worker.enqueue(request(story), 'setting').id)
    assert (run.state, run.error, run.checkpoint) == ('completed', None, {'pending': []})
    assert run.warning == f'Сцена «Ранок»: {SETTING_SCHEMA}\nСцена «Ліс»: {SETTING_SCHEMA}'
    assert setting_calls(gateway) == [living.id, kitchen.id]
    assert [repo.get_scene(s.id).place_setting_key for s in (living, kitchen)] == [None, None]


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('gateway,error', [
    (Gateway(broken=ConnectionError('обрив')), PROVIDER_STOP),
    (Failing('technical', 'Провайдер недоступний'), 'Провайдер недоступний'),
    (Failing('budget', 'Ліміт бюджету вичерпано'), 'Ліміт бюджету вичерпано'),
    (Gateway(broken=BudgetError('Ліміт бюджету вичерпано')), 'Ліміт бюджету вичерпано'),
], ids=['broken_stream', 'provider', 'budget', 'budget_raised'])
def test_place_setting_run_stops_on_provider_or_budget_failure_and_resume_asks_the_scene_again(tmp_path, gateway, error):
    repo, story, (living, kitchen, _) = three(tmp_path)
    gateways = [gateway]
    worker = RunCoordinator(repo, lambda _: gateways[-1])
    run = drive(worker, worker.enqueue(request(story), 'setting').id)
    assert (run.state, run.error, run.warning, run.checkpoint) == (
        'failed', f'Сцена «Ранок»: {error}', None, {'pending': [living.id, kitchen.id]})
    assert setting_calls(gateway) == [living.id]
    assert repo.get_scene(living.id).place_setting_key is None
    gateways.append(Gateway())
    assert worker.resume(run.id).state == 'queued'
    run = drive(worker, run.id)
    assert (run.state, run.error, run.checkpoint) == ('completed', None, {'pending': []})
    assert setting_calls(gateways[-1]) == [living.id, kitchen.id]


@pytest.mark.req('LOCATION-ENTRIES')
def test_place_setting_run_resume_uses_pinned_list(tmp_path):
    """Paused after its first scene; a scene that starts waiting afterwards is not in the run, and the resume asks
    only the pinned scene left, with no plan conflict."""
    repo, story, (living, kitchen, bare) = three(tmp_path)
    holder = {}
    gateway = Hooked({0: lambda: holder['worker'].pause(holder['run'])})
    worker = RunCoordinator(repo, lambda _: gateway)
    run = worker.enqueue(request(story, setting_plan(repo, story.id)['plan_fingerprint']), 'setting')
    holder.update(worker=worker, run=run.id)
    run = drive(worker, run.id)
    assert (run.state, run.checkpoint, setting_calls(gateway)) == ('paused', {'pending': [kitchen.id]}, [living.id])
    repo.update_scene_plan(bare.id, 'Хто бере участь: Юлія\nЛокація: Ліс', repo.get_scene(bare.id).revision)
    assert setting_plan(repo, story.id)['scene_ids'] == [kitchen.id, bare.id]
    resume = pending_preview(repo, run)
    assert (resume['ready'], resume['reason'], resume['scene_ids'], resume['calls']) == (True, None, [kitchen.id], 2)
    assert worker.resume(run.id).state == 'queued'
    run = drive(worker, run.id)
    assert (run.state, run.checkpoint, setting_calls(gateway)) == ('completed', {'pending': []}, [living.id, kitchen.id])
    assert repo.get_scene(bare.id).place_setting_key is None


@pytest.mark.req('LOCATION-ENTRIES')
def test_resume_with_no_pinned_scene_left_waiting_completes_without_a_call(tmp_path):
    repo, story, (living, kitchen, _) = three(tmp_path)
    holder = {}
    gateway = Hooked({0: lambda: holder['worker'].pause(holder['run'])})
    worker = RunCoordinator(repo, lambda _: gateway)
    run = worker.enqueue(request(story), 'setting')
    holder.update(worker=worker, run=run.id)
    run = drive(worker, run.id)
    keyed(repo, kitchen)
    resume = pending_preview(repo, run)
    assert (resume['ready'], resume['reason'], resume['scene_ids'], resume['calls']) == (True, None, [], 0)
    worker.resume(run.id)
    run = drive(worker, run.id)
    assert (run.state, run.checkpoint, setting_calls(gateway)) == ('completed', {'pending': []}, [living.id])
    assert [e.data for e in worker.list_events(run.id) if e.type == 'reused'] == [
        {'stage': 'place_setting', 'scene_id': kitchen.id, 'skipped': 'unchanged'}]


@pytest.mark.req('LOCATION-ENTRIES')
def test_cancel_during_a_call_leaves_the_scene_pending(tmp_path):
    repo, story, (living, kitchen, _) = three(tmp_path)
    holder = {}
    gateway = Hooked({0: lambda: holder['worker'].cancel(holder['run'])})
    worker = RunCoordinator(repo, lambda _: gateway)
    run = worker.enqueue(request(story), 'setting')
    holder.update(worker=worker, run=run.id)
    run = drive(worker, run.id)
    assert (run.state, run.checkpoint, setting_calls(gateway)) == ('cancelled', {'pending': [living.id, kitchen.id]}, [living.id])
    assert repo.get_scene(living.id).place_setting_key is None


@pytest.mark.req('LOCATION-ENTRIES')
def test_place_setting_run_stale_fingerprint_409(tmp_path):
    repo, story, (living, _, _) = three(tmp_path)
    seen = setting_plan(repo, story.id)['plan_fingerprint']
    save_manual_prose(repo, living.id, 'У вітальні темні стіни.', repo.get_scene(living.id).revision)
    worker = RunCoordinator(repo, lambda _: Gateway())
    with pytest.raises(RevisionConflict, match=SETTING_PLAN_CHANGED):
        worker.enqueue(request(story, seen), 'stale')
    assert worker.list_runs(story.id) == []


@pytest.mark.req('LOCATION-ENTRIES')
def test_place_setting_run_without_waiting_scenes_is_refused(tmp_path):
    repo, story, (living, kitchen, _) = three(tmp_path)
    keyed(repo, living)
    keyed(repo, kitchen)
    worker = RunCoordinator(repo, lambda _: Gateway())
    with pytest.raises(ValueError, match=NO_WAITING):
        worker.enqueue(request(story), 'empty')
    assert worker.list_runs(story.id) == []


@pytest.mark.req('LOCATION-ENTRIES')
def test_one_active_place_setting_run_per_book(tmp_path):
    repo, story, _ = three(tmp_path)
    worker = RunCoordinator(repo, lambda _: Gateway())
    first = worker.enqueue(request(story), 'first')
    with pytest.raises(RevisionConflict, match=SETTING_RUNNING):
        worker.enqueue(request(story), 'second')
    assert [r.id for r in worker.list_runs(story.id)] == [first.id]


@pytest.mark.req('LOCATION-ENTRIES')
def test_failed_place_setting_run_can_be_cancelled(tmp_path):
    repo, story, (living, kitchen, _) = three(tmp_path)
    worker = RunCoordinator(repo, lambda _: Failing('technical', 'Провайдер недоступний'))
    run = drive(worker, worker.enqueue(request(story), 'setting').id)
    assert run.state == 'failed'
    assert worker.cancel(run.id).state == 'cancelled'



@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('gateway,error', [
    (Failing('model_policy', 'Модель не приймає сцени з таким рейтингом'), 'Модель не приймає сцени з таким рейтингом'),
    (Gateway(broken=ModelPolicyBlocked('Модель не приймає сцени з таким рейтингом', 'refusal')),
     'Модель не приймає сцени з таким рейтингом'),
], ids=['model_policy', 'model_policy_raised'])
def test_place_setting_run_scene_failures_warn_and_continue(tmp_path, gateway, error):
    """The failures that belong to the scene (its rating, a refusal through its content) do not stop the run."""
    repo, story, (living, kitchen, _) = three(tmp_path)
    worker = RunCoordinator(repo, lambda _: gateway)
    run = drive(worker, worker.enqueue(request(story), 'setting').id)
    assert (run.state, run.error, run.checkpoint) == ('completed', None, {'pending': []})
    assert run.warning == f'Сцена «Ранок»: {error}\nСцена «Ліс»: {error}'
    assert setting_calls(gateway) == [living.id, kitchen.id]


@pytest.mark.req('LOCATION-ENTRIES')
def test_setting_plan_leaves_out_a_trashed_scene(tmp_path):
    repo, story, (living, kitchen, _) = three(tmp_path)
    repo.set_scene_trashed(story.id, living.id, repo.get_scene(living.id).revision, False)
    plan = setting_plan(repo, story.id)
    assert (plan['scene_ids'], plan['calls']) == ([kitchen.id], 2)


@pytest.mark.req('LOCATION-ENTRIES')
def test_setting_plan_without_the_memory_role_names_it(tmp_path):
    repo, story, living, _ = setup(tmp_path, beats='Хто бере участь: Юлія\nЛокація: Дім / Вітальня')
    save_manual_prose(repo, living.id, PROSE, repo.get_scene(living.id).revision)
    plan = setting_plan(repo, story.id)
    assert (plan['scene_ids'], plan['ready'], plan['reason']) == (
        [living.id], False, 'Налаштуйте Архіваріуса: обстановку сцен записує його модель')


@pytest.mark.req('LOCATION-ENTRIES')
def test_resume_next_to_an_active_run_is_refused(tmp_path):
    repo, story, _ = three(tmp_path)
    holder = {}
    gateway = Hooked({0: lambda: holder['worker'].pause(holder['run'])})
    worker = RunCoordinator(repo, lambda _: gateway)
    first = worker.enqueue(request(story), 'first')
    holder.update(worker=worker, run=first.id)
    assert drive(worker, first.id).state == 'paused'
    second = worker.enqueue(request(story), 'second')  # a paused run is not active
    with pytest.raises(RevisionConflict, match=SETTING_RUNNING):
        worker.resume(first.id)
    assert (worker.get_run(first.id).state, worker.get_run(second.id).state) == ('paused', 'queued')


@pytest.mark.req('LOCATION-ENTRIES')
def test_progress_of_the_run_names_the_stage_and_counts_the_calls(tmp_path):
    repo, story, _ = three(tmp_path)
    worker = RunCoordinator(repo, lambda _: Gateway())
    run = drive(worker, worker.enqueue(request(story), 'setting').id)
    progress = run_progress(repo, run)
    assert (progress['step'], progress['calls'], progress['scene']) == (
        {'stage': 'place_setting'}, {'done': 2, 'planned': 4}, None)


@pytest.mark.req('LOCATION-ENTRIES')
def test_place_setting_run_refusal_warns_and_the_next_scene_is_blocked_without_a_call(tmp_path):
    """A refusal through the content is the scene's: the run goes on. The refusal is remembered for the role's model
    (MODEL-003), so the next scene at the same rating is blocked before its call, again only with a warning."""
    repo, story, (living, kitchen, _) = three(tmp_path)
    gateway = Refusing()
    worker = RunCoordinator(repo, lambda _: gateway)
    run = drive(worker, worker.enqueue(request(story), 'setting').id)
    assert (run.state, run.error, run.checkpoint) == ('completed', None, {'pending': []})
    assert run.warning == (
        f'Сцена «Ранок»: {SETTING_REFUSED}\n'
        'Сцена «Ліс»: Модель «memory» уже відмовила ролі «Архіваріус» через зміст на запиті з рейтингом 0/0/0. '
        'Виклики з рейтингом 0/0/0 заблоковано: зніміть позначку в налаштуваннях ролі або виберіть іншу модель.')
    assert setting_calls(gateway) == [living.id]


@pytest.mark.req('LOCATION-ENTRIES')
def test_resume_of_a_cancelled_run_goes_on_from_the_first_unhandled_pinned_scene(tmp_path):
    repo, story, (living, kitchen, _) = three(tmp_path)
    holder = {}
    gateway = Hooked({1: lambda: holder['worker'].cancel(holder['run'])})
    worker = RunCoordinator(repo, lambda _: gateway)
    run = worker.enqueue(request(story), 'setting')
    holder.update(worker=worker, run=run.id)
    run = drive(worker, run.id)
    assert (run.state, run.checkpoint, setting_calls(gateway)) == ('cancelled', {'pending': [kitchen.id]}, [living.id, kitchen.id])
    assert worker.resume(run.id).state == 'queued'
    worker.cancel_event.clear()  # the worker loop clears it before it runs the next queued run
    run = drive(worker, run.id)
    assert (run.state, run.checkpoint, setting_calls(gateway)) == (
        'completed', {'pending': []}, [living.id, kitchen.id, kitchen.id])
    assert [repo.get_scene(s.id).place_setting_key for s in (living, kitchen)] == [
        setting_key(repo.get_scene(living.id)), setting_key(repo.get_scene(kitchen.id))]


class Recording(RunCoordinator):
    """Remembers, for every event, its type and stage with the run as it is stored when the event is emitted."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.events = []

    def event(self, id, type, data):
        stored = self.repo.get_run(id)
        self.events.append((type, data.get('stage'), (stored.cursor, stored.tasks, stored.checkpoint)))
        return super().event(id, type, data)


@pytest.mark.req('LOCATION-ENTRIES')
def test_reused_event_of_a_skipped_scene_follows_the_saved_progress(tmp_path):
    """The memory pipeline saves the skip onto its task and moves its cursor before the `reused` event; the separate
    run saves its pending list first too."""
    repo, story, (living, kitchen, _) = three(tmp_path)
    first = RunCoordinator(repo, lambda _: Gateway())
    first._execute(first.enqueue(RunRequest(story_id=story.id, scene_id=living.id, mode='rebuild_memory',
                                            memory_until_scene_id=living.id), 'first').id)
    pipeline = Recording(repo, lambda _: Gateway())
    run = pipeline.enqueue(RunRequest(story_id=story.id, scene_id=living.id, mode='rebuild_memory',
                                      memory_until_scene_id=living.id), 'again')
    pipeline._execute(run.id)
    reused = [stored for kind, stage, stored in pipeline.events if (kind, stage) == ('reused', 'place_setting')]
    assert reused == [(2, [{'scene_id': living.id, 'stage': 'memory'},
                           {'scene_id': living.id, 'stage': 'place_setting', 'skipped': 'unchanged'},
                           {'scene_id': living.id, 'stage': 'place_compare'}], None)]
    batch = Recording(repo, lambda _: Gateway())
    run = batch.enqueue(request(story), 'setting')
    keyed(repo, kitchen)
    drive(batch, run.id)
    reused = [stored for kind, stage, stored in batch.events if (kind, stage) == ('reused', 'place_setting')]
    assert reused == [(0, [], {'pending': []})]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_run_of_one_scene_writes_only_it_and_the_other_goes_on_waiting(tmp_path):
    repo, story, (living, kitchen, _) = three(tmp_path)
    plan = setting_plan(repo, story.id, scene_id=kitchen.id)
    assert (plan['scene_ids'], plan['calls'], plan['ready']) == ([kitchen.id], 2, True)
    gateway = Gateway()
    worker = RunCoordinator(repo, lambda _: gateway)
    asked = RunRequest(story_id=story.id, mode='place_setting', scene_id=kitchen.id, setting_plan_fingerprint=plan['plan_fingerprint'])
    run = drive(worker, worker.enqueue(asked, 'one').id)
    assert (run.state, gateway.calls) == ('completed', [('place_setting', kitchen.id)])
    assert setting_plan(repo, story.id)['scene_ids'] == [living.id]


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_plans_of_one_scene_and_of_the_book_are_not_interchangeable(tmp_path):
    repo, story, (_, kitchen, _) = three(tmp_path)
    worker = RunCoordinator(repo, lambda _: Gateway())
    asked = RunRequest(story_id=story.id, mode='place_setting', scene_id=kitchen.id,
                       setting_plan_fingerprint=setting_plan(repo, story.id)['plan_fingerprint'])
    with pytest.raises(RevisionConflict, match=SETTING_PLAN_CHANGED):
        worker.enqueue(asked, 'one')
    assert worker.list_runs(story.id) == []


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_scene_that_does_not_wait_or_is_not_of_the_book_has_no_plan(tmp_path):
    repo, story, (living, _, bare) = three(tmp_path)
    keyed(repo, living)
    plans = [setting_plan(repo, story.id, scene_id=id) for id in (living.id, bare.id, 'absent')]
    assert [(plan['scene_ids'], plan['ready'], plan['reason']) for plan in plans] == [([], False, NO_WAITING)] * 3
