"""BUILD-EDITION-001-S11: the Store build edition hides the evaluator; stored settings stay as they are."""
import pytest
from fastapi.testclient import TestClient

from storygen import build_edition
from storygen.application.settings import AppSettings
from storygen.domain import SceneCreate, StoryCreate
from storygen.evaluation.models import EvaluatorConfig
from storygen.evaluation.story_adapter import EvaluationSettings
from storygen.generation.worker import RunCoordinator
from storygen.run_models import RunRequest
from storygen.storage.repository import Repository
from storygen.web.app import create_app

REFUSAL = 'Некоректні дані: Оцінювач недоступний у цій збірці'
ROUTES = [
    ('PUT', '/evaluator/policy', {'policy': 'off'}),
    ('POST', '/evaluator/calibration', {'outcomes': []}),
    ('GET', '/evaluator', None),
    ('PUT', '/evaluator', {'config': {'provider': 'codex_cli', 'max_input_chars': 100000}, 'context_tokens': 128000}),
    ('POST', '/evaluate', {'scene_id': None, 'mode': 'scene', 'request_id': 'store'}),
    ('GET', '/evaluate/readiness?mode=story', None),
    ('GET', '/evaluations', None),
]


def configured(repo, policy='report'):
    story = repo.create_story(StoryCreate(title='Проба'))
    scene = repo.create_scene(story.id, SceneCreate(title='Ранок'))
    settings = EvaluationSettings(config=EvaluatorConfig(provider='codex_cli', max_input_chars=100000), policy=policy)
    repo.write_evaluator_settings(story.id, settings.model_dump())
    return story, scene


def ready_story(repo):
    from storygen.authoring.blueprints import save_role_settings
    from storygen.providers.models import ProviderSettings, RoleSettings
    story = repo.create_story(StoryCreate(title='Проба'))
    scene = repo.create_scene(story.id, SceneCreate(title='Ранок', beats='Олена чекає.'))
    for name in ['planner', 'writer', 'editor', 'memory']:
        save_role_settings(repo, story.id, name, RoleSettings(provider=ProviderSettings(model='fake'), context_tokens=262144),
                           repo.get_story(story.id).revision)
    settings = EvaluationSettings(config=EvaluatorConfig(provider='codex_cli', max_input_chars=100000), policy='report')
    repo.write_evaluator_settings(story.id, settings.model_dump())
    return story, scene


def raw_settings(repo, story_id):
    with repo.db.connection() as db:
        return db.execute('SELECT payload FROM app_settings WHERE key=?', ('evaluation:' + story_id,)).fetchone()[0]


def test_edition_rule_per_edition():
    assert build_edition.BuildEdition(edition='full').evaluator is True
    assert build_edition.BuildEdition(edition='paid').evaluator is True
    assert build_edition.BuildEdition(edition='store', report_url='https://example.test/report').evaluator is False


@pytest.mark.req('BUILD-EDITION-001')
def test_store_refuses_every_evaluator_route_and_keeps_settings(tmp_path, store_edition):
    app = create_app(AppSettings(data_dir=tmp_path))
    story, _ = configured(app.state.repo)
    before = raw_settings(app.state.repo, story.id)
    with TestClient(app, base_url='http://127.0.0.1:8765') as client:
        answers = [client.request(method, f'/api/stories/{story.id}{path}', json=body) for method, path, body in ROUTES]
        english = client.get(f'/api/stories/{story.id}/evaluator', headers={'Accept-Language': 'en'})
    assert [(r.status_code, r.json()['detail_original']) for r in answers] == [(400, REFUSAL)] * 7
    assert english.json()['detail'] == 'Invalid data: The evaluator is not available in this build'
    assert raw_settings(app.state.repo, story.id) == before


@pytest.mark.req('BUILD-EDITION-001')
def test_full_edition_still_serves_the_evaluator(tmp_path):
    app = create_app(AppSettings(data_dir=tmp_path))
    story, _ = configured(app.state.repo)
    with TestClient(app, base_url='http://127.0.0.1:8765') as client:
        answer = client.get(f'/api/stories/{story.id}/evaluator')
    assert (answer.status_code, answer.json()['policy']) == (200, 'report')


@pytest.mark.req('BUILD-EDITION-001')
def test_store_run_plans_no_evaluation(tmp_path, monkeypatch, store_edition):
    repo = Repository(tmp_path)
    story, scene = configured(repo)
    monkeypatch.setattr('storygen.generation.readiness.preview', lambda repo, request: {'ready': True})
    worker = RunCoordinator(repo, gateway_factory=lambda _: None)
    run = worker.enqueue(RunRequest(story_id=story.id, mode='remaining', scene_id=scene.id), 'store-run')
    assert [task['stage'] for task in run.tasks] == ['brief', 'draft', 'edit', 'memory']


@pytest.mark.req('BUILD-EDITION-001')
def test_store_refuses_evaluate_mode_run(tmp_path, store_edition):
    repo = Repository(tmp_path)
    story, scene = configured(repo)
    worker = RunCoordinator(repo, gateway_factory=lambda _: None)
    with pytest.raises(ValueError) as refusal:
        worker.enqueue(RunRequest(story_id=story.id, mode='evaluate', scene_id=scene.id), 'store-evaluate')
    assert str(refusal.value) == 'Оцінювач недоступний у цій збірці'


@pytest.mark.req('BUILD-EDITION-001')
def test_store_skips_evaluate_step_of_saved_run(tmp_path, monkeypatch):
    repo = Repository(tmp_path)
    story, scene = configured(repo)
    monkeypatch.setattr('storygen.generation.readiness.preview', lambda repo, request: {'ready': True})
    calls = []
    worker = RunCoordinator(repo, gateway_factory=lambda _: None, evaluator_factory=lambda _: calls.append(1))
    run = worker.enqueue(RunRequest(story_id=story.id, mode='remaining', scene_id=scene.id), 'saved-run')
    run.cursor = [task['stage'] for task in run.tasks].index('evaluate')
    worker._save(run)
    edition = build_edition.BuildEdition(edition='store', report_url='https://example.test/report')
    monkeypatch.setattr(build_edition, 'current', lambda: edition)
    worker._evaluate(worker.get_run(run.id))
    skipped = [e.data for e in worker.list_events(run.id) if e.type == 'evaluation_skipped']
    assert (skipped, worker.get_run(run.id).cursor, calls) == ([{'reason': 'Оцінювач вимкнено'}], run.cursor + 1, [])


@pytest.mark.req('BUILD-EDITION-001')
def test_full_readiness_names_the_evaluator(tmp_path):
    from storygen.generation.readiness import preview
    repo = Repository(tmp_path)
    story, scene = ready_story(repo)
    result = preview(repo, RunRequest(story_id=story.id, mode='scene', scene_id=scene.id))
    assert (result['ready'], result['evaluator'], result['calls']) == (True, {'provider': 'codex_cli', 'model': None}, 6)  # 4 stages, the retry, the evaluator


@pytest.mark.req('BUILD-EDITION-001')
def test_store_readiness_names_no_evaluator(tmp_path, store_edition):
    from storygen.generation.readiness import preview
    repo = Repository(tmp_path)
    story, scene = ready_story(repo)
    result = preview(repo, RunRequest(story_id=story.id, mode='scene', scene_id=scene.id))
    assert (result['ready'], result['evaluator'], result['calls']) == (True, None, 5)  # 4 stages and the retry


SETTINGS_MARKERS = ('data-settings-nav="evaluator"', '<option value="evaluator"', 'data-settings-section="evaluator"',
                    'name="include_evaluator"', 'data-evaluator="on"')


@pytest.mark.req('BUILD-EDITION-001')
def test_store_settings_page_renders_no_evaluator(tmp_path, store_edition):
    app = create_app(AppSettings(data_dir=tmp_path))
    story, _ = configured(app.state.repo)
    with TestClient(app, base_url='http://127.0.0.1:8765') as client:
        page = client.get(f'/stories/{story.id}/settings').text
    assert [marker in page for marker in SETTINGS_MARKERS] == [False] * 5
    assert 'data-evaluator="off"' in page


@pytest.mark.req('BUILD-EDITION-001')
def test_full_settings_page_renders_the_evaluator(tmp_path):
    app = create_app(AppSettings(data_dir=tmp_path))
    story, _ = configured(app.state.repo)
    with TestClient(app, base_url='http://127.0.0.1:8765') as client:
        page = client.get(f'/stories/{story.id}/settings').text
    assert [marker in page for marker in SETTINGS_MARKERS] == [True] * 5
