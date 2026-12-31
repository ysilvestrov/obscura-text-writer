"""BUDGET-001: the price of the calls behind two more consent dialogs — continuing after an accepted result and evaluation.

Tariff $1/M input, $2/M output (`test_run_preview_cost.price`)."""
import json

from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.authoring.blueprints import save_role_settings
from storygen.billing.service import set_limit
from storygen.domain import SceneCreate, StoryCreate
from storygen.evaluation.models import EvaluatorConfig, GatewayResult
from storygen.evaluation.story_adapter import EvaluationSettings, save_evaluation_settings
from storygen.generation.dependencies import save_manual_prose
from storygen.generation.readiness import pending_preview
from storygen.generation.worker import RunCoordinator
from storygen.run_models import RunRequest
from storygen.storage.repository import Repository
from storygen.web.app import create_app
from storygen.generation.audit_cost import agreed_cost
from tests.generation import test_accepted_resume as accepted
from tests.generation.test_readiness_resume_cost import stored_run
from tests.generation.test_run_preview_cost import cloud, price

HOST = 'http://127.0.0.1:8765'


def run_readiness(tmp_path, run):
    with TestClient(create_app(AppSettings(data_dir=tmp_path)), base_url=HOST) as client:
        return client.get(f'/api/runs/{run.id}/readiness').json()


def accepted_run(tmp_path):
    """A run stopped at its draft (cursor 0) whose draft the author accepted; the edit, on a cloud model, is left."""
    repo, run, scene, ref, _, result = accepted.setup(tmp_path)
    price(repo)
    save_role_settings(repo, run.story_id, 'editor', cloud().model_copy(update={'edit_mode': 'patches', 'max_input_chars': 20000}),
                       repo.get_story(run.story_id).revision)
    return repo, run


def test_continuation_prices_the_tasks_after_the_accepted_one(tmp_path):
    repo, run = accepted_run(tmp_path)
    set_limit(repo, 'story:' + run.story_id, '10', 0)
    brief = repo.save_version(run.story_id, run.request.scene_id, 'brief', '{"objective":"Ранок","beats":["Ранок"],"constraints":[],"proposed_changes":[]}', [])
    repo.set_head(run.request.scene_id, 'brief', brief.id, repo.get_scene(run.request.scene_id).revision)
    before = repo.get_run(run.id).model_dump()
    result = run_readiness(tmp_path, run)
    # the edit and its retry: (20000*4+256) * $1/M + 1000 * $2/M = 0.080256 + 0.002 = 0.082256 each, 0.164512, rounded up;
    # typically one edit of 4400 tokens in and the role's 1000 of the usual 2200 out, $0.0064
    assert result['after_acceptance'] == {
        'finished': False, 'ready': True, 'calls': 2, 'cost': {'per_call_usd': '0.0823', 'total_usd': '0.1646', 'typical_usd': '0.0064', 'reason': None}}
    assert repo.get_run(run.id).model_dump() == before  # reading the preview moves nothing


def test_continuation_after_the_last_task_is_finished(tmp_path):
    repo, run = accepted_run(tmp_path)
    run.tasks = run.tasks[:1]
    repo.save_run(run)
    assert run_readiness(tmp_path, run)['after_acceptance'] == {'finished': True}


def test_a_run_that_does_not_wait_for_a_decision_has_no_continuation(tmp_path):
    repo, run = accepted_run(tmp_path)
    run.state = 'failed'
    repo.save_run(run)
    assert 'after_acceptance' not in run_readiness(tmp_path, run)


def test_a_broken_continuation_preview_leaves_the_readiness_without_it(tmp_path, monkeypatch):
    repo, run = accepted_run(tmp_path)
    expected = run_readiness(tmp_path, run)
    del expected['after_acceptance']

    def broken(*_):
        raise RuntimeError('broken preview')
    monkeypatch.setattr('storygen.generation.readiness.after_acceptance_preview', broken)
    assert run_readiness(tmp_path, run) == expected


def evaluated_story(tmp_path, prose=('Олена увійшла до бібліотеки.', 'Олена вийшла.'), **config):
    """A story with prose in every scene and a cloud evaluator; 3000 output tokens cost $0.006."""
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Оцінка'))
    scenes = [repo.create_scene(story.id, SceneCreate(title=f'Сцена {index}')) for index, _ in enumerate(prose)]
    for scene, text in zip(scenes, prose):
        save_manual_prose(repo, scene.id, text, repo.get_scene(scene.id).revision)
    price(repo, 'judge-model')
    settings = {'provider': 'openrouter', 'model': 'judge-model', 'max_input_chars': 100000, 'max_output_tokens': 3000, **config}
    save_evaluation_settings(repo, story.id, EvaluationSettings(config=EvaluatorConfig(**settings), context_tokens=1000000, policy='report'))
    return repo, story, scenes


def evaluation_preview(tmp_path, story, **params):
    with TestClient(create_app(AppSettings(data_dir=tmp_path)), base_url=HOST) as client:
        return client.get(f'/api/stories/{story.id}/evaluate/readiness', params=params)


ONE_JUDGE_CALL = {'per_call_usd': '0.4063', 'total_usd': '0.4063', 'typical_usd': None, 'reason': None}
JUDGE = {'provider': 'openrouter', 'model': 'judge-model'}


def test_story_evaluation_that_fits_one_request_is_one_call(tmp_path):
    repo, story, _ = evaluated_story(tmp_path)
    response = evaluation_preview(tmp_path, story, mode='story')
    # (100000*4+256) * $1/M + 3000 * $2/M = 0.400256 + 0.006 = 0.406256, rounded up
    assert (response.status_code, response.json()) == (200, {'calls': 1, 'evaluator': JUDGE, 'cost': ONE_JUDGE_CALL})
    assert repo.list_runs(story.id) == []  # the preview queues nothing


def test_scene_evaluation_is_one_call(tmp_path):
    _, story, scenes = evaluated_story(tmp_path)
    assert evaluation_preview(tmp_path, story, mode='scene', scene_id=scenes[0].id).json() == {
        'calls': 1, 'evaluator': JUDGE, 'cost': ONE_JUDGE_CALL}


def test_edit_pair_evaluation_is_one_call(tmp_path):
    repo, story, scenes = evaluated_story(tmp_path)
    draft = repo.save_version(story.id, scenes[0].id, 'draft', 'Олена увійшла.', [])
    repo.set_head(scenes[0].id, 'draft', draft.id, repo.get_scene(scenes[0].id).revision)
    assert evaluation_preview(tmp_path, story, mode='edit_pair', scene_id=scenes[0].id).json() == {
        'calls': 1, 'evaluator': JUDGE, 'cost': ONE_JUDGE_CALL}


# A scene window also carries the prose of the scene before it. Over the 100000 characters of one request:
# the whole story (130000) and the third window (60000 + 60000), which is reported incomplete without a call.
WINDOWED = ('а' * 10000, 'б' * 60000, 'в' * 60000)


def test_long_story_is_priced_per_window_that_is_sent(tmp_path):
    _, story, _ = evaluated_story(tmp_path, WINDOWED)
    # two calls: 2 * 0.406256 = 0.812512, rounded up
    assert evaluation_preview(tmp_path, story, mode='story').json() == {
        'calls': 2, 'evaluator': JUDGE, 'cost': {'per_call_usd': '0.4063', 'total_usd': '0.8126', 'typical_usd': None, 'reason': None}}


def test_long_story_evaluation_really_makes_the_calls_of_its_preview(tmp_path):
    repo, story, _ = evaluated_story(tmp_path, WINDOWED)
    sent = []

    class Gateway:
        def complete(self, request):
            sent.append(request)
            data = json.loads(request.messages[1]['content'])
            report = {'assessments': [{'criterion_id': key, 'status': 'assessed', 'score': 4, 'explanation': 'Перевірено'}
                                      for key in data['required_criteria']],
                      'findings': [], 'checked_document_ids': [d['id'] for d in data['documents']], 'limitations': []}
            return GatewayResult(text=json.dumps(report), finish_reason='stop')
    worker = RunCoordinator(repo, evaluator_factory=lambda _: Gateway())
    run = worker.enqueue(RunRequest(story_id=story.id, mode='evaluate', evaluation_mode='story'), 'story')
    run.state = 'running'
    worker._save(run)
    worker._execute(run.id)
    assert (worker.get_run(run.id).state, len(sent)) == ('completed', 2)


def test_repeat_of_a_story_evaluation_prices_every_window(tmp_path):
    repo, story, _ = evaluated_story(tmp_path, WINDOWED)
    set_limit(repo, 'story:' + story.id, '10', 0)
    run = stored_run(repo, story, RunRequest(story_id=story.id, mode='evaluate', evaluation_mode='story'),
                     [{'scene_id': None, 'stage': 'evaluate'}], 0, 'failed')
    result = pending_preview(repo, run)
    assert (result['ready'], result['calls'], agreed_cost(result['cost'])) == (
        True, 2, {'per_call_usd': '0.4063', 'total_usd': '0.8126', 'reason': None})


def test_codex_evaluation_has_no_usd_and_no_reason(tmp_path):
    _, story, _ = evaluated_story(tmp_path, provider='codex_cli', model=None)
    assert evaluation_preview(tmp_path, story, mode='story').json() == {
        'calls': 1, 'evaluator': {'provider': 'codex_cli', 'model': None},
        'cost': {'per_call_usd': None, 'total_usd': None, 'typical_usd': None, 'reason': None}}


def test_evaluation_that_cannot_start_has_no_price(tmp_path):
    repo, story, scenes = evaluated_story(tmp_path)
    # no draft to compare the prose with
    refused = evaluation_preview(tmp_path, story, mode='edit_pair', scene_id=scenes[0].id)
    assert (refused.status_code, 'cost' in refused.json()) == (400, False)
    settings = EvaluationSettings(config=EvaluatorConfig(provider='openrouter', model='judge-model', max_input_chars=100000), policy='off')
    save_evaluation_settings(repo, story.id, settings)
    off = evaluation_preview(tmp_path, story, mode='story')
    assert (off.status_code, 'cost' in off.json()) == (400, False)
