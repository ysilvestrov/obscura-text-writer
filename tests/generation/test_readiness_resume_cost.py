"""BUDGET-001 (design 2026-12-20 resume-cost, §2): the preview of a repeat or resume of a run carries the upper bound
`cost` of the calls left in `run.tasks[run.cursor:]`, each at the limits of the model it is sent to, and of one automatic
retry at the dearest stage left of each target that has not spent its own (RUN-AUTO-RETRY).

Tariff $1/M input, $2/M output; every role takes 20000 chars, so a call costs
(20000*4+256) * $1/M + N * $2/M = $0.080256 + N * $0.000002 for N output tokens."""
import pytest

from storygen.authoring.blueprints import save_role_settings
from storygen.billing.service import set_limit
from storygen.domain import new_id
from storygen.evaluation.models import EvaluatorConfig
from storygen.generation.dependencies import save_manual_prose
from storygen.evaluation.story_adapter import EvaluationSettings, save_evaluation_settings
from storygen.generation.audit_cost import NO_PRICE, agreed_cost
from storygen.generation.memory_build import memory_cost
from storygen.generation.readiness import pending_preview, preview
from storygen.generation.worker import RunCoordinator
from storygen.providers.models import ProviderSettings, RoleSettings
from storygen.run_models import Run, RunRequest
from tests.characters import test_extract_plan as extract
from tests.generation import test_outline_batch as outline
from tests.generation.test_location_context import setup as places_book
from tests.generation.test_memory_build import valid_first_memory, written_book
from tests.generation.test_run_preview_cost import price

LIMIT_REFUSAL = 'Спершу задайте явний ліміт бюджету в налаштуваннях'


def big(output=1000):
    return RoleSettings(provider=ProviderSettings(provider='openrouter', model='cloud-model'), max_input_chars=20000,
                        max_output_tokens=output)


def roles(repo, story, **by_name):
    for name in ['planner', 'writer', 'editor', 'memory']:
        save_role_settings(repo, story.id, name, by_name.get(name, big()), repo.get_story(story.id).revision)


def stored_run(repo, story, request, tasks, cursor, state='paused'):
    run = Run(id=new_id(), story_id=story.id, request_id='resume', request=request, state=state, tasks=tasks, cursor=cursor)
    repo.enqueue_run(run)
    return run


def task(stage, scene, **extra):
    return {'stage': stage, 'scene_id': scene.id, **extra}


def prosed(repo, scene):
    save_manual_prose(repo, scene.id, 'Олена відчинила двері.', repo.get_scene(scene.id).revision)


def briefed(repo, scene):
    brief = repo.save_version(scene.story_id, scene.id, 'brief', '{"objective":"Двері","beats":["Двері"],"constraints":[],"proposed_changes":[]}', [])
    repo.set_head(scene.id, 'brief', brief.id, repo.get_scene(scene.id).revision)


def drafted(repo, scene):
    draft = repo.save_version(scene.story_id, scene.id, 'draft', 'Олена відчинила двері.', [])
    repo.set_head(scene.id, 'draft', draft.id, repo.get_scene(scene.id).revision)


def test_rebuild_memory_repeat_prices_the_memory_calls_left(tmp_path):
    repo, story, scenes = written_book(tmp_path, ['Тиша.', 'Шум.', 'Спокій.'])
    price(repo)
    roles(repo, story)
    set_limit(repo, 'story:' + story.id, '10', 0)
    valid_first_memory(repo, story, scenes[0])
    request = RunRequest(story_id=story.id, scene_id=scenes[0].id, mode='rebuild_memory')
    run = stored_run(repo, story, request, [task('memory', scene) for scene in scenes], 1, 'failed')
    result = pending_preview(repo, run)
    # two scenes left, a memory call and a retry each, 0.080256 + 1000 * 0.000002 = 0.082256: 4 * 0.082256 = 0.329024, rounded up
    assert (result['ready'], result['calls'], agreed_cost(result['cost'])) == (
        True, 4, {'per_call_usd': '0.0823', 'total_usd': '0.3291', 'reason': None})


def test_rebuild_memory_repeat_costs_the_memory_cost_of_its_scenes_less_the_spent_retry(tmp_path):
    repo, story, scenes = written_book(tmp_path, ['Тиша.', 'Шум.', 'Спокій.'])
    price(repo)
    roles(repo, story)
    set_limit(repo, 'story:' + story.id, '10', 0)
    valid_first_memory(repo, story, scenes[0])
    request = RunRequest(story_id=story.id, scene_id=scenes[0].id, mode='rebuild_memory')
    run = stored_run(repo, story, request, [task('memory', scene) for scene in scenes], 1, 'failed')
    # the two scenes left, a memory call and a retry each: 4 * 0.082256 = 0.329024, the same from both
    assert memory_cost(repo, big(), [len('Шум.'), len('Спокій.')])['total_usd'] == '0.3291'
    assert pending_preview(repo, run)['cost']['total_usd'] == '0.3291'
    run.auto_retried = [scenes[1].id]
    spent = pending_preview(repo, run)
    # scene 2 has spent its retry, one memory call less: 3 * 0.082256 = 0.246768
    assert (spent['calls'], spent['auto_retries'], agreed_cost(spent['cost'])) == (
        3, 1, {'per_call_usd': '0.0823', 'total_usd': '0.2468', 'reason': None})


# roles at 0.082256 a call, the editor at 0.080256 + 3000 * 0.000002 = 0.086256
@pytest.mark.parametrize('fields, calls, total', [
    # brief, draft, memory 3 * 0.082256 and the edit 0.086256: 0.333024; a retry of the edit: 0.41928
    ({'mode': 'scene'}, 5, '0.4193'),
    # a second pass 0.086256: 0.41928; the edit of the loop has no retry, another stage does: + 0.082256 = 0.501536
    ({'mode': 'scene', 'edit_workflow': 'loop', 'edit_pass_limit': 2}, 6, '0.5016'),
    # a single edit stage never runs the loop, so it has its retry: 2 * 0.086256 = 0.172512
    ({'mode': 'stage', 'stage': 'edit', 'edit_workflow': 'loop', 'edit_pass_limit': 2}, 2, '0.1726'),
], ids=['single', 'loop', 'edit-stage'])
def test_first_preview_and_the_queued_run_agree_on_the_price_of_a_retry(tmp_path, fields, calls, total):
    repo, story, scenes, _, _ = outline.book(tmp_path, 1)
    price(repo)
    roles(repo, story, editor=big(3000))
    set_limit(repo, 'story:' + story.id, '10', 0)
    briefed(repo, scenes[0])
    drafted(repo, scenes[0])
    request = RunRequest(story_id=story.id, scene_id=scenes[0].id, **fields)
    expected = (calls, 1, {'per_call_usd': '0.0863', 'total_usd': total, 'reason': None})
    first = preview(repo, request)
    assert (first['calls'], first['auto_retries'], agreed_cost(first['cost'])) == expected
    queued = pending_preview(repo, RunCoordinator(repo).enqueue(request, 'agree'))
    assert (queued['calls'], queued['auto_retries'], agreed_cost(queued['cost'])) == expected


def test_rebuild_memory_repeat_adds_the_place_setting_of_a_scene_with_places(tmp_path):
    repo, story, living, forest = places_book(tmp_path)
    price(repo)
    roles(repo, story)
    set_limit(repo, 'story:' + story.id, '10', 0)
    request = RunRequest(story_id=story.id, scene_id=living.id, mode='rebuild_memory')
    run = stored_run(repo, story, request, [task('memory', living), task('place_setting', living)], 1, 'failed')
    result = pending_preview(repo, run)
    # place_setting only, which has no retry: 0.080256 + 4000 * 0.000002 = 0.088256
    assert (result['ready'], result['calls'], agreed_cost(result['cost'])) == (
        True, 1, {'per_call_usd': '0.0883', 'total_usd': '0.0883', 'reason': None})


def test_place_setting_of_a_scene_without_places_costs_nothing(tmp_path):
    repo, story, living, forest = places_book(tmp_path, other='Хто бере участь: Юлія')
    price(repo)
    roles(repo, story)
    set_limit(repo, 'story:' + story.id, '10', 0)
    request = RunRequest(story_id=story.id, scene_id=forest.id, mode='rebuild_memory')
    run = stored_run(repo, story, request, [task('memory', forest), task('place_setting', forest)], 1, 'failed')
    result = pending_preview(repo, run)
    assert (result['ready'], result['calls'], result['cost']) == (
        True, 0, {'per_call_usd': None, 'total_usd': '0.0000', 'typical_usd': None, 'reason': None})


def test_scene_resume_at_the_edit_prices_edit_and_memory(tmp_path):
    repo, story, scenes, _, _ = outline.book(tmp_path, 1)
    prosed(repo, scenes[0])
    price(repo)
    roles(repo, story, editor=big(3000))
    set_limit(repo, 'story:' + story.id, '10', 0)
    briefed(repo, scenes[0])
    drafted(repo, scenes[0])
    request = RunRequest(story_id=story.id, scene_id=scenes[0].id, mode='scene')
    tasks = [task('brief', scenes[0]), task('draft', scenes[0]), task('edit', scenes[0]), task('memory', scenes[0])]
    result = pending_preview(repo, stored_run(repo, story, request, tasks, 2))
    # edit 0.080256 + 3000 * 0.000002 = 0.086256; memory 0.082256; a retry of the edit 0.086256: 0.254768, rounded up
    assert (result['ready'], result['calls'], agreed_cost(result['cost'])) == (
        True, 3, {'per_call_usd': '0.0863', 'total_usd': '0.2548', 'reason': None})


def test_scene_resume_with_an_editor_loop_task_prices_its_passes(tmp_path):
    repo, story, scenes, _, _ = outline.book(tmp_path, 1)
    prosed(repo, scenes[0])
    price(repo)
    roles(repo, story, editor=big(3000))
    set_limit(repo, 'story:' + story.id, '10', 0)
    briefed(repo, scenes[0])
    drafted(repo, scenes[0])
    request = RunRequest(story_id=story.id, scene_id=scenes[0].id, mode='scene', edit_workflow='loop', edit_pass_limit=3)
    tasks = [task('edit', scenes[0], editor_loop=True), task('memory', scenes[0])]
    result = pending_preview(repo, stored_run(repo, story, request, tasks, 0))
    # three passes 3 * 0.086256 = 0.258768 and memory 0.082256: 0.341024; the loop has no retry, the memory has one:
    # 0.341024 + 0.082256 = 0.42328, rounded up
    assert (result['ready'], result['calls'], agreed_cost(result['cost'])) == (
        True, 5, {'per_call_usd': '0.0863', 'total_usd': '0.4233', 'reason': None})


def test_evaluation_task_is_priced_at_the_evaluator_limits(tmp_path):
    repo, story, scenes, _, _ = outline.book(tmp_path, 1)
    prosed(repo, scenes[0])
    price(repo)
    price(repo, 'judge-model')
    roles(repo, story)
    set_limit(repo, 'story:' + story.id, '10', 0)
    config = EvaluatorConfig(provider='openrouter', model='judge-model', max_input_chars=1000, max_output_tokens=3000)
    save_evaluation_settings(repo, story.id, EvaluationSettings(config=config, policy='report'))
    request = RunRequest(story_id=story.id, scene_id=scenes[0].id, mode='scene')
    tasks = [task('memory', scenes[0]), task('evaluate', scenes[0])]
    result = pending_preview(repo, stored_run(repo, story, request, tasks, 0))
    # memory 0.082256 and one evaluation 0.004256 + 3000 * 0.000002 = 0.010256: 0.092512;
    # a retry of the memory, none of the evaluation: 0.092512 + 0.082256 = 0.174768, rounded up
    assert (result['calls'], result['evaluator'], agreed_cost(result['cost'])) == (
        3, {'provider': 'openrouter', 'model': 'judge-model'}, {'per_call_usd': '0.0823', 'total_usd': '0.1748', 'reason': None})


def test_resume_refused_for_the_missing_story_limit_still_shows_the_price(tmp_path):
    repo, story, scenes, _, _ = outline.book(tmp_path, 1)
    prosed(repo, scenes[0])
    price(repo)
    roles(repo, story)
    request = RunRequest(story_id=story.id, scene_id=scenes[0].id, mode='scene')
    tasks = [task('memory', scenes[0])]
    result = pending_preview(repo, stored_run(repo, story, request, tasks, 0))
    # the memory call and its retry: 2 * 0.082256 = 0.164512, rounded up
    assert (result['ready'], result['reason'], agreed_cost(result['cost'])) == (
        False, LIMIT_REFUSAL, {'per_call_usd': '0.0823', 'total_usd': '0.1646', 'reason': None})


def test_resume_without_a_tariff_names_the_price_reason(tmp_path):
    repo, story, scenes, _, _ = outline.book(tmp_path, 1)
    prosed(repo, scenes[0])
    roles(repo, story)
    set_limit(repo, 'story:' + story.id, '10', 0)
    request = RunRequest(story_id=story.id, scene_id=scenes[0].id, mode='scene')
    result = pending_preview(repo, stored_run(repo, story, request, [task('memory', scenes[0])], 0))
    assert (result['ready'], result['cost']) == (True, {'per_call_usd': None, 'total_usd': None, 'typical_usd': None, 'reason': NO_PRICE})


def test_finished_run_is_refused_without_a_cost(tmp_path):
    repo, story, scenes, _, _ = outline.book(tmp_path, 1)
    prosed(repo, scenes[0])
    request = RunRequest(story_id=story.id, scene_id=scenes[0].id, mode='scene')
    result = pending_preview(repo, stored_run(repo, story, request, [task('memory', scenes[0])], 1))
    assert (result['ready'], result['reason'], result['auto_retries'], 'cost' in result) == (False, 'Усі етапи запуску завершено', 0, False)


def test_resume_preview_of_a_run_outside_the_main_loop_has_no_automatic_retry(tmp_path):
    repo, story, scenes, _, _ = outline.book(tmp_path, 1)
    run = stored_run(repo, story, RunRequest(story_id=story.id, scene_id=scenes[0].id, mode='memory_carry'), [task('memory_carry', scenes[0])], 0)
    assert pending_preview(repo, run) == {'ready': True, 'reason': None, 'roles': {}, 'calls': 0, 'evaluator': None, 'auto_retries': 0}


def test_character_extract_resume_keeps_the_price_of_the_checkpoint(tmp_path):
    repo, story, _ = extract.written_book(tmp_path, [extract.WORDS] * 3, memory_role=extract.cloud_role())
    extract.tariff(repo)
    set_limit(repo, 'story:' + story.id, '10', 0)
    result = pending_preview(repo, extract.reading_run(repo, story, calls=1, bound=3, per_call_usd='0.5000'))
    # two calls left at the price the run counts: 2 * 0.5000
    assert (result['calls'], agreed_cost(result['cost'])) == (2, {'per_call_usd': '0.5000', 'total_usd': '1.0000', 'reason': None})


def test_memory_entities_resume_keeps_the_price_of_the_checkpoint(tmp_path):
    from tests.generation.test_entities_plan import book
    repo, story, _, _ = book(tmp_path, extract.cloud_role())
    extract.tariff(repo)
    set_limit(repo, 'story:' + story.id, '10', 0)
    run = stored_run(repo, story, RunRequest(story_id=story.id, mode='memory_entities'), [], 0)
    run.checkpoint = {'phase': 'marking', 'calls': 1, 'calls_bound': 3, 'pending': [['claim']], 'per_call_usd': '0.5000'}
    result = pending_preview(repo, run)
    # two calls left at the price the run counts: 2 * 0.5000
    assert (result['calls'], agreed_cost(result['cost'])) == (2, {'per_call_usd': '0.5000', 'total_usd': '1.0000', 'reason': None})


def cloud_editor(repo, story):
    price(repo)
    save_role_settings(repo, story.id, 'editor', big().model_copy(update={'edit_mode': 'patches'}), repo.get_story(story.id).revision)
    set_limit(repo, 'story:' + story.id, '10', 0)


def test_edit_loop_resume_with_passes_left_prices_what_is_left(tmp_path):
    from tests.generation.test_editor_loop import patch, seeded
    repo, scene, _, worker, run, calls = seeded(tmp_path, [patch('йшов', 'йшла')], limit=3)
    run.request.pause_after = ['edit']
    worker._save(run)
    worker._execute(run.id)
    cloud_editor(repo, repo.get_story(run.story_id))
    result = pending_preview(repo, worker.get_run(run.id))
    # one of three passes is made; two left at 0.080256 + 1000 * 0.000002 = 0.082256 each: 0.164512, rounded up
    assert (len(calls), result['ready'], result['calls'], agreed_cost(result['cost'])) == (
        1, True, 2, {'per_call_usd': '0.0823', 'total_usd': '0.1646', 'reason': None})


def test_edit_loop_recovering_a_failed_pass_plans_no_calls_and_costs_nothing(tmp_path, monkeypatch):
    from storygen.generation import editor_loop
    from storygen.providers.streaming import GenerationEvent
    from tests.generation.test_editor_loop import patch, seeded
    repo, scene, _, worker, run, calls = seeded(tmp_path, [patch('йшов', 'йшла'), GenerationEvent(type='error', message='timeout')])
    # the second pass fails and the save of the stop crashes: the resume only records the recoverable failure, no call
    monkeypatch.setattr(editor_loop, 'stop_after_failure', lambda *args: (_ for _ in ()).throw(RuntimeError('crash before stop save')))
    worker._execute(run.id)
    cloud_editor(repo, repo.get_story(run.story_id))
    result = pending_preview(repo, worker.get_run(run.id))
    assert (result['ready'], result['calls'], result['cost']) == (
        True, 0, {'per_call_usd': None, 'total_usd': '0.0000', 'typical_usd': None, 'reason': None})


def test_refused_resume_for_the_missing_limit_prices_the_whole_tail(tmp_path):
    repo, story, scenes, _, _ = outline.book(tmp_path, 1)
    prosed(repo, scenes[0])
    price(repo)
    roles(repo, story, editor=big(3000))
    briefed(repo, scenes[0])
    drafted(repo, scenes[0])
    request = RunRequest(story_id=story.id, scene_id=scenes[0].id, mode='scene')
    tasks = [task('edit', scenes[0]), task('memory', scenes[0])]
    result = pending_preview(repo, stored_run(repo, story, request, tasks, 0))
    # edit 0.080256 + 3000 * 0.000002 = 0.086256; memory 0.082256; a retry of the edit 0.086256: 0.254768, rounded up
    assert (result['ready'], result['reason'], result['calls'], agreed_cost(result['cost'])) == (
        False, LIMIT_REFUSAL, 3, {'per_call_usd': '0.0863', 'total_usd': '0.2548', 'reason': None})


def test_refused_editor_loop_resume_for_the_missing_limit_prices_the_whole_tail(tmp_path):
    repo, story, scenes, _, _ = outline.book(tmp_path, 1)
    prosed(repo, scenes[0])
    price(repo)
    roles(repo, story, editor=big(3000))
    briefed(repo, scenes[0])
    drafted(repo, scenes[0])
    request = RunRequest(story_id=story.id, scene_id=scenes[0].id, mode='scene', edit_workflow='loop', edit_pass_limit=2)
    tasks = [task('edit', scenes[0], editor_loop=True), task('memory', scenes[0])]
    result = pending_preview(repo, stored_run(repo, story, request, tasks, 0))
    # two passes 2 * 0.086256 = 0.172512 and memory 0.082256: 0.254768; the loop has no retry, the memory has one:
    # 0.254768 + 0.082256 = 0.337024, rounded up
    assert (result['ready'], result['reason'], result['calls'], agreed_cost(result['cost'])) == (
        False, LIMIT_REFUSAL, 4, {'per_call_usd': '0.0863', 'total_usd': '0.3371', 'reason': None})


def test_another_first_task_refusal_still_returns_early(tmp_path):
    repo, story, scenes, _, _ = outline.book(tmp_path, 1)
    prosed(repo, scenes[0])
    price(repo)
    roles(repo, story)
    set_limit(repo, 'story:' + story.id, '10', 0)
    request = RunRequest(story_id=story.id, scene_id=scenes[0].id, mode='scene')
    tasks = [task('edit', scenes[0]), task('memory', scenes[0])]
    result = pending_preview(repo, stored_run(repo, story, request, tasks, 0))
    # no brief yet: the edit's own refusal, priced as the edit call and its retry (2 * 0.082256 = 0.164512), not the tail
    assert (result['ready'], result['reason'], result['calls'], agreed_cost(result['cost'])) == (
        False, 'Спершу завершіть попередній етап: brief', 2, {'per_call_usd': '0.0823', 'total_usd': '0.1646', 'reason': None})


def test_first_task_refusal_leaves_out_the_retry_its_scene_has_spent(tmp_path):
    repo, story, scenes, _, _ = outline.book(tmp_path, 1)
    prosed(repo, scenes[0])
    price(repo)
    roles(repo, story)
    set_limit(repo, 'story:' + story.id, '10', 0)
    request = RunRequest(story_id=story.id, scene_id=scenes[0].id, mode='scene')
    run = stored_run(repo, story, request, [task('edit', scenes[0]), task('memory', scenes[0])], 0)
    run.auto_retried = [scenes[0].id]
    result = pending_preview(repo, run)
    # the edit call alone: 0.082256, rounded up
    assert (result['reason'], result['calls'], result['auto_retries'], agreed_cost(result['cost'])) == (
        'Спершу завершіть попередній етап: brief', 1, 0, {'per_call_usd': '0.0823', 'total_usd': '0.0823', 'reason': None})
