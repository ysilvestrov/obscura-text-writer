"""LOCATION-ENTRIES-S16: `place_compare` after the setting of a scene, in the memory pipeline and in the separate
`place_setting` run, and the separate run of its own: the plan, the pinned calls, failures, pause and resume."""
import json

import pytest
from pydantic import ValidationError

from storygen.billing.service import set_limit
from storygen.characters.extract_plan import NO_BUDGET_LIMIT
from storygen.domain import RevisionConflict
from storygen.generation.readiness import pending_preview, preview
from storygen.generation.run_progress import run_progress
from storygen.generation.setting_plan import (COMPARE_PLAN_CHANGED, COMPARE_RUNNING, NO_COMPARE, NO_COMPARE_ROLE, SETTING_RUNNING,
                                              compare_plan, setting_plan)
from storygen.generation.worker import RunCoordinator
from storygen.place_compare import COMPARE_SCHEMA
from storygen.providers.streaming import GenerationEvent
from storygen.run_models import COMPARE_FINGERPRINT_ONLY, RunRequest
from storygen.generation.audit_cost import agreed_cost
from tests.generation.test_audit_run import drive
from tests.generation.test_memory_build import tariff
from tests.generation.test_place_setting_batch import keyed
from tests.generation.test_place_setting_batch import request as setting_request
from tests.generation.test_place_setting_run import Gateway, cloud_role, rebuild, three
from tests.storage.test_place_compare_store import card_of, file_text, fill, prose_text, records

SOFA = '{"entries":[{"place":"l2","aspect":"furniture","text":"вузький стіл","quote":"світлий паркет","same_as":null}]}'
SCHEMA_LINE = f'Сцена «Ранок»: {COMPARE_SCHEMA}'


def verdicts(context, relation):
    asked = json.loads(context.fragments['place_compare_asked'])
    return json.dumps({'items': [{'n': n, 'reason': 'різна форма', 'relation': relation, 'targets': [1]} for n, _ in enumerate(asked, 1)]})


class Comparing(Gateway):
    """A `Gateway` that answers `place_compare` with `relation` for every new text, or with `compare` when it is given;
    `during` runs inside each such call before its answer."""

    def __init__(self, relation='contradicts', compare=None, broken_compare=None, during=lambda: None, **kwargs):
        super().__init__(**kwargs)
        self.relation, self.compare, self.broken_compare, self.during = relation, compare, broken_compare, during

    def stream(self, context, cancel):
        if context.stage != 'place_compare':
            yield from super().stream(context, cancel)
            return
        self.calls.append((context.stage, context.scene_id))
        self.during()
        yield GenerationEvent(type='delta', text=self.compare or verdicts(context, self.relation))
        if self.broken_compare is not None:
            raise self.broken_compare
        yield GenerationEvent(type='terminal', finish_reason='stop')


def request(story, fingerprint=None, scene=None):
    return RunRequest(story_id=story.id, mode='place_compare', scene_id=scene and scene.id, compare_plan_fingerprint=fingerprint)


def waiting(tmp_path, living_texts=1, role=None):
    """`three` with the setting of both scenes written: `living_texts` new texts wait in «Ранок», one in «Ліс»."""
    repo, story, scenes = three(tmp_path, role)
    living, kitchen, _ = scenes
    fill(repo, story, [file_text('old', 'круглий стіл'), *[prose_text(f'n{n}', f'річ {n}', living) for n in range(living_texts)]])
    fill(repo, story, [file_text('stove', 'піч'), prose_text('k', 'плита', kitchen, quote='білі стіни')], card=('Дім', 'Кухня'))
    keyed(repo, living)
    keyed(repo, kitchen)
    return repo, story, scenes


def started(repo, story, gateway, asked=None):
    worker = RunCoordinator(repo, lambda _: gateway)
    return worker, worker.enqueue(asked or request(story, compare_plan(repo, story.id)['plan_fingerprint']), 'compare')


# After the setting of the same scene.

@pytest.mark.req('LOCATION-ENTRIES')
def test_the_memory_run_compares_what_the_setting_wrote(tmp_path):
    repo, story, (living, _, _) = three(tmp_path)
    fill(repo, story, [file_text('old', 'круглий стіл')])
    gateway = Comparing(setting=SOFA)
    worker = RunCoordinator(repo, lambda _: gateway)
    run = worker.enqueue(rebuild(story, living, memory_until_scene_id=living.id), 'build')
    worker._execute(run.id)
    run = worker.get_run(run.id)
    assert (run.state, run.warning, gateway.calls) == (
        'completed', None, [('memory', living.id), ('place_setting', living.id), ('place_compare', living.id)])
    card = card_of(repo, story)
    assert records(card) == [('furniture', ['old', card.entries[1].id], 'model', 'різна форма', 'open')]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_failed_comparison_keeps_the_setting_and_the_memory_run_goes_on(tmp_path):
    repo, story, (living, kitchen, _) = three(tmp_path)
    fill(repo, story, [file_text('old', 'круглий стіл')])
    gateway = Comparing(setting=SOFA, compare='ні')
    worker = RunCoordinator(repo, lambda _: gateway)
    run = worker.enqueue(rebuild(story, living, memory_until_scene_id=kitchen.id), 'build')
    worker._execute(run.id)
    run = worker.get_run(run.id)
    assert (run.state, run.error, run.warning) == ('completed', None, SCHEMA_LINE)
    assert [entry.text for entry in card_of(repo, story).entries] == ['круглий стіл', 'вузький стіл']
    assert list(compare_plan(repo, story.id)['scene_ids']) == [living.id]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_second_memory_run_without_changes_compares_nothing(tmp_path):
    repo, story, (living, _, _) = three(tmp_path)
    fill(repo, story, [file_text('old', 'круглий стіл')])
    first = RunCoordinator(repo, lambda _: Comparing('adds', setting=SOFA))
    first._execute(first.enqueue(rebuild(story, living, memory_until_scene_id=living.id), 'first').id)
    gateway = Comparing(setting=SOFA)
    worker = RunCoordinator(repo, lambda _: gateway)
    run = worker.enqueue(rebuild(story, living, memory_until_scene_id=living.id), 'again')
    worker._execute(run.id)
    assert [call for call in gateway.calls if call[0] != 'memory'] == []
    assert worker.get_run(run.id).tasks[2] == {'scene_id': living.id, 'stage': 'place_compare', 'skipped': 'unchanged'}


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_memory_run_that_wrote_no_setting_leaves_the_old_entries_to_the_separate_run(tmp_path):
    repo, story, (living, _, _) = waiting(tmp_path)
    gateway = Comparing()
    worker = RunCoordinator(repo, lambda _: gateway)
    run = worker.enqueue(rebuild(story, living, memory_until_scene_id=living.id), 'build')
    worker._execute(run.id)
    assert (worker.get_run(run.id).state, gateway.calls) == ('completed', [('memory', living.id)])
    assert living.id in compare_plan(repo, story.id)['scene_ids']


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_separate_setting_run_compares_each_scene_it_wrote(tmp_path):
    repo, story, (living, kitchen, _) = three(tmp_path)
    fill(repo, story, [file_text('old', 'круглий стіл')])
    gateway = Comparing(setting=SOFA)
    worker = RunCoordinator(repo, lambda _: gateway)
    run = drive(worker, worker.enqueue(setting_request(story), 'setting').id)
    assert (run.state, run.warning, run.checkpoint) == ('completed', None, {'pending': []})
    assert gateway.calls == [('place_setting', living.id), ('place_compare', living.id), ('place_setting', kitchen.id)]
    assert len(card_of(repo, story).contradictions) == 1


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_setting_run_stopped_in_the_comparison_leaves_it_to_the_separate_run(tmp_path):
    repo, story, (living, kitchen, _) = three(tmp_path)
    fill(repo, story, [file_text('old', 'круглий стіл')])
    worker = RunCoordinator(repo, lambda _: Comparing(setting=SOFA, broken_compare=ConnectionError('обрив')))
    run = drive(worker, worker.enqueue(setting_request(story), 'setting').id)
    assert (run.state, run.error, run.checkpoint) == (
        'failed', 'Сцена «Ранок»: Потік або збереження checkpoint перервано. Автоматичного повтору немає.', {'pending': [kitchen.id]})
    assert (setting_plan(repo, story.id)['scene_ids'], compare_plan(repo, story.id)['scene_ids']) == ([kitchen.id], [living.id])


# The plan of the separate run.

@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('count,calls', [(1, 1), (8, 1), (9, 2)])
def test_the_plan_counts_a_call_for_every_eight_new_texts(tmp_path, count, calls):
    repo, story, (living, kitchen, _) = waiting(tmp_path, count)
    plan = compare_plan(repo, story.id)
    assert (plan['scene_ids'], plan['calls'], plan['pending'], plan['ready'], plan['reason']) == (
        [living.id, kitchen.id], calls + 1, [living.id] * calls + [kitchen.id], True, None)
    assert compare_plan(repo, story.id, scene_id=kitchen.id)['pending'] == [kitchen.id]


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_plan_of_a_cloud_role_is_priced_and_needs_a_limit(tmp_path):
    repo, story, _ = waiting(tmp_path, 1, cloud_role())
    tariff(repo)
    assert compare_plan(repo, story.id)['reason'] == NO_BUDGET_LIMIT
    set_limit(repo, 'story:' + story.id, '10', 0)
    # Two calls: 80000 * 4 + 256 input tokens at $1/M and 3000 output tokens at $2/M → 0.326256 each, 0.652512, up.
    assert agreed_cost(compare_plan(repo, story.id)['cost']) == {'per_call_usd': '0.3263', 'total_usd': '0.6526', 'calls': 2, 'reason': None}


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_fingerprint_is_of_the_pairs(tmp_path):
    repo, story, (living, _, _) = waiting(tmp_path)
    before = compare_plan(repo, story.id)
    fill(repo, story, [file_text('old', 'овальний стіл'), prose_text('n0', 'річ 0', living)])
    after = compare_plan(repo, story.id)
    assert (before['scene_ids'], before['calls']) == (after['scene_ids'], after['calls'])
    assert before['plan_fingerprint'] != after['plan_fingerprint']


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_plan_with_nothing_to_compare_or_no_role(tmp_path):
    repo, story, _ = three(tmp_path)
    plan = compare_plan(repo, story.id)
    assert (plan['scene_ids'], plan['calls'], plan['ready'], plan['reason']) == ([], 0, False, NO_COMPARE)
    role = cloud_role()
    from storygen.authoring.blueprints import save_role_settings
    save_role_settings(repo, story.id, 'memory', role.model_copy(update={'provider': role.provider.model_copy(update={'model': ' '})}),
                       repo.get_story(story.id).revision)
    assert compare_plan(repo, story.id)['reason'] == NO_COMPARE_ROLE


@pytest.mark.req('LOCATION-ENTRIES')
def test_request_fields_of_the_mode():
    with pytest.raises(ValidationError, match=COMPARE_FINGERPRINT_ONLY):
        RunRequest(story_id='s', mode='place_setting', compare_plan_fingerprint='a' * 64)
    assert 'compare_plan_fingerprint' not in RunRequest(story_id='s', mode='place_setting').model_dump(mode='json')


# The separate run.

@pytest.mark.req('LOCATION-ENTRIES')
def test_the_run_asks_every_group_of_every_scene(tmp_path):
    repo, story, (living, kitchen, _) = waiting(tmp_path, 9)
    gateway = Comparing('adds')
    worker, run = started(repo, story, gateway)
    assert (run.tasks, run.checkpoint, run.planned_telemetry['calls']) == ([], {'pending': [living.id, living.id, kitchen.id]}, 3)
    run = drive(worker, run.id)
    assert (run.state, run.error, run.warning, run.checkpoint) == ('completed', None, None, {'pending': []})
    assert gateway.calls == [('place_compare', living.id), ('place_compare', living.id), ('place_compare', kitchen.id)]
    assert compare_plan(repo, story.id)['scene_ids'] == []
    progress = run_progress(repo, run)
    assert (progress['step'], progress['calls']) == ({'stage': 'place_compare'}, {'done': 3, 'planned': 3})


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_text_that_lost_its_place_to_the_first_group_is_not_asked_about_in_the_second(tmp_path):
    repo, story, (living, kitchen, _) = waiting(tmp_path, 9)
    gateway = Comparing()
    worker, run = started(repo, story, gateway)
    run = drive(worker, run.id)
    assert (run.state, gateway.calls) == ('completed', [('place_compare', living.id), ('place_compare', kitchen.id)])
    assert len(card_of(repo, story).contradictions) == 8


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_failed_scene_is_not_asked_for_its_other_groups(tmp_path):
    repo, story, (living, kitchen, _) = waiting(tmp_path, 9)
    gateway = Comparing(compare='ні')
    worker, run = started(repo, story, gateway)
    run = drive(worker, run.id)
    assert (run.state, run.warning) == ('completed', f'{SCHEMA_LINE}\nСцена «Ліс»: {COMPARE_SCHEMA}')
    assert gateway.calls == [('place_compare', living.id), ('place_compare', kitchen.id)]


@pytest.mark.req('LOCATION-ENTRIES')
def test_stale_answers_never_take_more_calls_than_were_shown(tmp_path):
    repo, story, (living, kitchen, _) = waiting(tmp_path)
    texts = iter(['овальний стіл', 'довгий стіл', 'низький стіл'])
    gateway = Comparing(during=lambda: fill(repo, story, [file_text('old', next(texts)), prose_text('n0', 'річ 0', living)]))
    worker, run = started(repo, story, gateway)
    run = drive(worker, run.id)
    assert (run.state, gateway.calls) == ('completed', [('place_compare', living.id), ('place_compare', kitchen.id)])
    assert compare_plan(repo, story.id)['scene_ids'] == [living.id]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_run_stopped_by_the_provider_asks_the_scene_again_after_a_resume(tmp_path):
    repo, story, (living, kitchen, _) = waiting(tmp_path)
    gateways = [Comparing(broken_compare=ConnectionError('обрив'))]
    worker = RunCoordinator(repo, lambda _: gateways[-1])
    run = drive(worker, worker.enqueue(request(story, compare_plan(repo, story.id)['plan_fingerprint']), 'compare').id)
    assert (run.state, run.checkpoint) == ('failed', {'pending': [living.id, kitchen.id]})
    gateways.append(Comparing())
    worker.resume(run.id)
    run = drive(worker, run.id)
    assert (run.state, run.checkpoint) == ('completed', {'pending': []})
    assert gateways[-1].calls == [('place_compare', living.id), ('place_compare', kitchen.id)]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_paused_run_goes_on_with_the_calls_left(tmp_path):
    repo, story, (living, kitchen, _) = waiting(tmp_path, 9)
    holder = {}
    gateway = Comparing('adds', during=lambda: holder['worker'].pause(holder['run']))
    worker, run = started(repo, story, gateway)
    holder.update(worker=worker, run=run.id)
    run = drive(worker, run.id)
    assert (run.state, run.checkpoint) == ('paused', {'pending': [living.id, kitchen.id]})
    resume = pending_preview(repo, run)
    assert (resume['ready'], resume['reason'], resume['calls'], resume['pending']) == (True, None, 2, [living.id, kitchen.id])
    paid, gateway.during = len(gateway.calls), lambda: None
    worker.resume(run.id)
    assert (drive(worker, run.id).state, paid, len(gateway.calls)) == ('completed', 1, 3)


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_cancelled_call_writes_nothing_and_leaves_the_scene_pending(tmp_path):
    repo, story, (living, kitchen, _) = waiting(tmp_path)
    holder = {}
    gateway = Comparing(during=lambda: holder['worker'].cancel(holder['run']))
    worker, run = started(repo, story, gateway)
    holder.update(worker=worker, run=run.id)
    run = drive(worker, run.id)
    assert (run.state, run.checkpoint, card_of(repo, story).contradictions) == ('cancelled', {'pending': [living.id, kitchen.id]}, [])


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_scene_with_nothing_left_is_skipped_without_a_call(tmp_path):
    repo, story, (living, kitchen, _) = waiting(tmp_path)
    gateway = Comparing()
    worker, run = started(repo, story, gateway)
    fill(repo, story, [])
    run = drive(worker, run.id)
    assert (run.state, gateway.calls) == ('completed', [('place_compare', kitchen.id)])
    assert [e.data for e in worker.list_events(run.id) if e.type == 'reused'] == [
        {'stage': 'place_compare', 'scene_id': living.id, 'skipped': 'nothing'}]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_changed_plan_is_refused(tmp_path):
    repo, story, (living, _, _) = waiting(tmp_path)
    fingerprint = compare_plan(repo, story.id)['plan_fingerprint']
    fill(repo, story, [file_text('old', 'овальний стіл'), prose_text('n0', 'річ 0', living)])
    worker = RunCoordinator(repo, lambda _: Comparing())
    with pytest.raises(RevisionConflict, match=COMPARE_PLAN_CHANGED):
        worker.enqueue(request(story, fingerprint), 'compare')
    assert worker.list_runs(story.id) == []


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_run_with_nothing_to_compare_is_refused(tmp_path):
    repo, story, _ = three(tmp_path)
    with pytest.raises(ValueError, match=NO_COMPARE):
        RunCoordinator(repo, lambda _: Comparing()).enqueue(request(story), 'compare')


@pytest.mark.req('LOCATION-ENTRIES')
def test_one_active_run_over_the_cards_of_a_book(tmp_path):
    repo, story, (living, _, _) = waiting(tmp_path)
    worker, _ = started(repo, story, Comparing())
    with pytest.raises(RevisionConflict, match=COMPARE_RUNNING):
        worker.enqueue(request(story), 'second')
    with pytest.raises(RevisionConflict, match=COMPARE_RUNNING):
        worker.enqueue(setting_request(story), 'setting')


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_comparison_next_to_a_setting_run_is_refused(tmp_path):
    repo, story, _ = three(tmp_path)
    worker = RunCoordinator(repo, lambda _: Comparing())
    worker.enqueue(setting_request(story), 'setting')
    with pytest.raises(RevisionConflict, match=SETTING_RUNNING):
        worker.enqueue(request(story), 'compare')


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('mode', ['obscura', 'chat', 'author'])
def test_the_run_is_allowed_in_every_writing_mode(tmp_path, mode):
    repo, story, _ = waiting(tmp_path)
    repo.update_writing_mode(story.id, mode, repo.get_story(story.id).revision)
    worker, run = started(repo, story, Comparing())
    assert drive(worker, run.id).state == 'completed'


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_run_without_the_fingerprint_of_a_preview_is_refused(tmp_path):
    repo, story, _ = waiting(tmp_path)
    gateway = Comparing()
    worker = RunCoordinator(repo, lambda _: gateway)
    with pytest.raises(RevisionConflict) as refused:
        worker.enqueue(request(story), 'compare')
    assert (str(refused.value), repo.list_runs(story.id), gateway.calls) == (COMPARE_PLAN_CHANGED, [], [])


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_preview_of_the_mode_has_the_readiness_shape(tmp_path):
    repo, story, (living, kitchen, _) = waiting(tmp_path)
    result = preview(repo, request(story))
    assert (result['ready'], result['scene_ids'], result['calls'], result['evaluator'], result['warnings'], result['roles']) == (
        True, [living.id, kitchen.id], 2, None, [], {'memory': {'provider': 'local', 'model': 'memory'}})
