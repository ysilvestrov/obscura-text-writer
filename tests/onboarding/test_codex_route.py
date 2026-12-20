"""Codex route persistence, edition fallback and wizard work."""
import pytest

from storygen.application.chat_extract import extract_result, extract_task
from storygen.billing.service import set_limit
from storygen.domain import ExternalOrigin
from storygen.generation.dependencies import save_manual_prose
from storygen.onboarding.bundles import materialize
from storygen.onboarding.route import CODEX_UNAVAILABLE, load_route
from storygen.web import routes_onboarding
from tests.application.test_chat_extract_task import answer
from tests.onboarding.helpers import current_memory, imported_book
from tests.onboarding.test_consent import own_memory
from tests.onboarding.test_materialize import ALL_MODELS, catalog, row
from tests.onboarding.test_route_apply import client  # noqa: F401
from tests.onboarding.test_wizard_claude import BOOK, open_search


@pytest.fixture(autouse=True)
def codex_on(monkeypatch):
    monkeypatch.delenv('OBSCURA_CODEX_ONBOARDING', raising=False)


def select(client, revision=0, **fields):
    return client.put('/api/onboarding/state', json={
        'expected_revision': revision, 'route_kind': 'codex_chat', 'step': 'codex', **fields})


def save(client, revision=None):
    return client.put('/api/onboarding/route', json={
        'kind': 'codex_chat', 'writing_mode': 'author', 'expected_revision': revision})


@pytest.mark.req('ONBOARDING-ROUTE')
def test_codex_route_writes_only_mode_and_uses_cas(client):
    assert save(client).json() == {'kind': 'codex_chat', 'revision': 1, 'writing_mode': 'author'}
    assert save(client).status_code == 409
    story_id = client.post('/api/stories', json={'title': 'Зразок'}).json()['id']
    repo = client.app.state.repo
    assert repo.get_story(story_id).writing_mode == 'author'
    assert repo.read_role_settings(story_id) == {}
    assert client.get(f'/api/stories/{story_id}/budget').json()['policy'] is None
    assert client.post('/api/onboarding/route/apply-all/preview', json={}).status_code == 400


@pytest.mark.req('ONBOARDING-WIZARD')
def test_codex_wizard_recovers_route_and_book(client, monkeypatch):
    assert select(client).status_code == 200
    assert client.get('/api/onboarding/state').json()['step'] == 'codex'
    assert save(client).status_code == 200
    story, scenes = imported_book(client.app.state.repo, BOOK)
    assert select(client, 1, story_id=story.id).status_code == 200
    state = client.get('/api/onboarding/state').json()
    assert state['step'] == 'first'
    assert state['story']['id'] == story.id
    assert state['first']['executor'] == 'chat'
    assert state['first']['consent_missing'] == []
    switched = client.put('/api/onboarding/state', json={'expected_revision': 2, 'route_kind': 'openrouter', 'step': 'key'})
    assert switched.status_code == 200
    assert switched.json()['story_id'] == story.id
    monkeypatch.setattr(routes_onboarding, 'materialize',
                        lambda repo, bundle_id, _http: materialize(repo, bundle_id, catalog([row(m) for m in ALL_MODELS])))
    saved = client.put('/api/onboarding/route', json={
        'kind': 'openrouter', 'bundle_id': 'balanced', 'writing_mode': 'obscura',
        'budget_limit_usd': '5', 'run_limit_usd': '1', 'expected_revision': 1})
    assert saved.status_code == 200, saved.text
    state = client.get('/api/onboarding/state').json()
    assert (state['step'], state['route']['kind'], state['first']['executor']) == ('first', 'openrouter', 'model')
    assert state['story']['id'] == story.id
    assert state['model_setup_required'] is True

    refused = client.post('/api/runs', json={'request_id': 'wizard-memory', 'request': {
        'mode': 'rebuild_memory', 'story_id': story.id, 'scene_id': scenes[0].id}})
    assert refused.status_code == 400
    assert refused.json()['detail_original'] == 'Некоректні дані: Роль не налаштовано: memory'
    assert client.get(f'/api/stories/{story.id}/runs').json() == {'runs': []}

    repo = client.app.state.repo
    own_memory(repo, story)
    assert client.get('/api/onboarding/state').json()['model_setup_required'] is True
    policy = set_limit(repo, f'story:{story.id}', '5', 0)
    assert client.get('/api/onboarding/state').json()['model_setup_required'] is True
    set_limit(repo, f'story:{story.id}', '5', policy['revision'], default_run_limit_usd='1')
    assert client.get('/api/onboarding/state').json()['model_setup_required'] is False


@pytest.mark.req('ONBOARDING-ROUTE')
def test_unavailable_build_preserves_existing_codex_route(client, monkeypatch):
    assert save(client).status_code == 200
    repo = client.app.state.repo
    monkeypatch.setenv('OBSCURA_CODEX_ONBOARDING', '0')
    selected = select(client)
    assert selected.status_code == 409
    assert selected.json()['detail_original'] == CODEX_UNAVAILABLE
    saved = save(client, 1)
    assert saved.status_code == 409
    assert saved.json()['detail_original'] == CODEX_UNAVAILABLE
    assert load_route(repo).model_dump() == {'kind': 'codex_chat', 'revision': 1, 'writing_mode': 'author'}
    state = client.get('/api/onboarding/state').json()
    assert (state['step'], state['codex_available']) == ('way', False)
    automatic = client.post('/api/stories', json={'title': 'Запасний режим'})
    assert automatic.status_code == 200
    assert automatic.json()['writing_mode'] == 'chat'
    explicit = client.post('/api/stories', json={'title': 'Вибраний режим', 'writing_mode': 'obscura'})
    assert explicit.status_code == 200
    assert explicit.json()['writing_mode'] == 'obscura'


@pytest.mark.req('ONBOARDING-WIZARD')
def test_codex_result_requires_current_first_memory(client):
    assert save(client).status_code == 200
    repo = client.app.state.repo
    story, scenes = imported_book(repo, [(*BOOK[0][:2], 8000), BOOK[1]])
    current_memory(repo, scenes[0])
    assert select(client, story_id=story.id, step='result').status_code == 200
    assert client.get('/api/onboarding/state').json()['step'] == 'result'
    open_search(repo, story, scenes[1].id, scenes[1].id)
    scene = repo.get_scene(scenes[0].id)
    save_manual_prose(repo, scene.id, 'Олена чекала на Марка в гавані.', scene.revision, content_format='markdown')

    state = client.get('/api/onboarding/state').json()
    assert state['record']['step'] == 'result'
    assert state['rest']['chat']['extract']['total'] == 1
    assert state['first']['memory_current'] is False
    assert state['step'] == 'first'


@pytest.mark.req('ONBOARDING-WIZARD')
def test_codex_accepted_remainder_can_rebuild_memory_to_end(client):
    assert save(client).status_code == 200
    repo = client.app.state.repo
    story, scenes = imported_book(repo, [(*BOOK[0][:2], 8000), BOOK[1]])
    current_memory(repo, scenes[0])
    assert select(client, story_id=story.id, step='first').status_code == 200
    assert client.get('/api/onboarding/state').json()['step'] == 'result'
    open_search(repo, story, scenes[1].id, scenes[1].id)
    task = extract_task(repo, story.id)
    out = extract_result(repo, story.id, task['task_fingerprint'],
                         answer(task, quote='Марко запалив маяк'), ExternalOrigin(client='Codex'))
    proposal = repo.get_run(out['run_id']).checkpoint['proposal']
    accepted = client.post(f'/api/stories/{story.id}/character-proposal/accept', json={
        'run_id': out['run_id'], 'fingerprint': proposal['fingerprint'],
        'cards': [{'key': proposal['cards'][0]['key']}], 'casts': [scenes[1].id]})
    assert accepted.status_code == 200, accepted.text

    state = client.get('/api/onboarding/state').json()
    assert state['record']['step'] == 'first'
    assert state['first']['memory_current'] is False
    assert state['rest']['chat']['memory'] == {'done': 0, 'total': 1}
    assert state['step'] == 'result'

    prepared = client.post('/api/onboarding/codex/open',
                           json={'story_id': story.id, 'action': 'rest_memory', 'launch': False})
    assert prepared.status_code == 200, prepared.text
    assert prepared.json()['limit']['until_scene_id'] is None


@pytest.mark.req('LOCATION-ENTRIES')
def test_an_active_places_run_waits_and_keeps_the_accepted_rest_search(client):
    """LOCATION-ENTRIES §5: on a chat route an active pass over places makes step 6 wait (the queue refuses a second
    `character_extract`), and the accepted search of the rest still opens its memory on step 7."""
    from tests.onboarding.test_wizard_state import places_run
    assert save(client).status_code == 200
    repo = client.app.state.repo
    story, scenes = imported_book(repo, [(*BOOK[0][:2], 8000), BOOK[1]])
    assert select(client, story_id=story.id, step='first').status_code == 200
    open_search(repo, story, scenes[1].id, scenes[1].id)
    task = extract_task(repo, story.id)
    out = extract_result(repo, story.id, task['task_fingerprint'],
                         answer(task, quote='Марко запалив маяк'), ExternalOrigin(client='Codex'))
    proposal = repo.get_run(out['run_id']).checkpoint['proposal']
    accepted = client.post(f'/api/stories/{story.id}/character-proposal/accept', json={
        'run_id': out['run_id'], 'fingerprint': proposal['fingerprint'],
        'cards': [{'key': proposal['cards'][0]['key']}], 'casts': [scenes[1].id]})
    assert accepted.status_code == 200, accepted.text
    run = places_run(repo, story, 'running')

    state = client.get('/api/onboarding/state').json()
    assert (state['first']['extract'], state['first']['next']) == ({'run_id': run.id, 'state': 'running', 'quota': False}, 'wait')
    assert (state['step'], state['rest']['chat']['memory']) == ('result', {'done': 0, 'total': 1})
