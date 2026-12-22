"""CONSISTENCY-FIX: the routes of «Виправити автоматично»."""
import pytest
from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.generation.link_fix import BAD_CHOICE, LINK_CHANGED, PLAN_CHANGED
from storygen.storage.links import link_state
from storygen.web.app import create_app
from storygen.web.bridge_marker import BRIDGE_HEADER, FIX_OWNER_ONLY
from tests.application.test_link_fix_brief import fixed
from tests.application.test_link_fix_brief import story_of as brief_story
from tests.application.test_link_fix_prose import story_of

EN = {'Accept-Language': 'en'}


@pytest.fixture
def api(tmp_path):
    repo, story, scene, _ = story_of(tmp_path)
    app = create_app(AppSettings(data_dir=tmp_path, env_file=tmp_path / 'absent.env'))
    # Without `with`: the worker of the queue does not run, so a run stays as it was queued.
    return TestClient(app, base_url='http://127.0.0.1'), app.state.repo, scene


def preview(client, scene, fingerprint, link='prose', **options):
    return client.post(f'/api/scenes/{scene.id}/links/{link}/fix/preview', json={'fingerprint': fingerprint}, **options)


def start(client, scene, plan, link='prose', headers=None, **extra):
    body = {'request_id': 'one', 'plan_fingerprint': plan['plan_fingerprint'], 'selected': [0, 1], **extra}
    return client.post(f'/api/scenes/{scene.id}/links/{link}/fix', json=body, headers=headers)


def link_of(repo, scene, link='prose'):
    return link_state(repo.context_view(scene.story_id), scene.id, link).fingerprint


@pytest.mark.req('CONSISTENCY-FIX')
def test_the_author_sees_the_plan_and_starts_the_fix(api):
    client, repo, scene = api
    plan = preview(client, scene, link_of(repo, scene)).json()
    assert (plan['ready'], [item['place'] for item in plan['items']]) == (True, ['comment', 'general'])
    answer = start(client, scene, plan)
    assert (answer.status_code, answer.json()['request']['mode']) == (200, 'rewrite')
    assert start(client, scene, plan).json()['id'] == answer.json()['id']


@pytest.mark.req('CONSISTENCY-FIX')
def test_the_plan_of_another_link_state_says_so(api):
    client, repo, scene = api
    assert preview(client, scene, '0' * 64).json()['reason'] == LINK_CHANGED


@pytest.mark.req('CONSISTENCY-FIX')
def test_refusals_of_the_start(api):
    client, repo, scene = api
    plan = preview(client, scene, link_of(repo, scene)).json()
    changed, chosen = start(client, scene, {'plan_fingerprint': '0' * 64}), start(client, scene, plan, selected=[7])
    assert (changed.status_code, changed.json()['detail']) == (409, PLAN_CHANGED)
    assert (chosen.status_code, chosen.json()['detail']) == (422, BAD_CHOICE)
    assert [run.request.mode for run in repo.list_runs(scene.story_id) if run.request.mode == 'rewrite'] == []


@pytest.mark.req('CONSISTENCY-FIX')
def test_a_refusal_speaks_the_language_of_the_page(api):
    client, repo, scene = api
    answer = start(client, scene, {'plan_fingerprint': '0' * 64}, headers=EN)
    assert answer.json()['detail'] == 'The fix plan has changed; review it again'


@pytest.mark.req('CONSISTENCY-FIX')
def test_the_memory_link_has_no_fix(api):
    client, repo, scene = api
    assert preview(client, scene, link_of(repo, scene, 'memory'), 'memory').status_code == 422


@pytest.mark.req('CONSISTENCY-FIX')
def test_the_chat_cannot_start_a_fix(api):
    client, repo, scene = api
    chat = {BRIDGE_HEADER: 'mcp'}
    plan = preview(client, scene, link_of(repo, scene)).json()
    request = {'story_id': scene.story_id, 'scene_id': scene.id, 'mode': 'stage', 'stage': 'brief', 'fix_verdict_id': 'v', 'fix_items': [0]}
    answers = [preview(client, scene, link_of(repo, scene), headers=chat), start(client, scene, plan, headers=chat),
               client.post('/api/runs', json={'request_id': 'r', 'request': request}, headers=chat)]
    assert [(a.status_code, a.json()['detail']) for a in answers] == [(403, FIX_OWNER_ONLY)] * 3


@pytest.fixture
def waiting(tmp_path):
    """A scene whose fixed brief waits for the author."""
    repo, story, scene, _ = brief_story(tmp_path)
    fixed(repo, scene)
    app = create_app(AppSettings(data_dir=tmp_path, env_file=tmp_path / 'absent.env'))
    return TestClient(app, base_url='http://127.0.0.1'), scene


def decide(client, scene, action):
    page = client.get(f'/api/scenes/{scene.id}/versions').json()
    body = {'version_id': page['pending_brief_fix'], 'expected_revision': page['scene']['revision']}
    return body['version_id'], [client.post(f'/api/scenes/{scene.id}/{action}-brief', json=body) for _ in range(2)]


def after(client, scene):
    page = client.get(f'/api/scenes/{scene.id}/versions').json()
    runs = client.get(f'/api/stories/{scene.story_id}/runs').json()['runs']
    return page['pending_brief_fix'], page['scene']['heads']['brief'], [run['state'] for run in runs if run['request']['mode'] == 'stage']


@pytest.mark.req('CONSISTENCY-FIX')
def test_the_author_accepts_the_fixed_brief(waiting):
    client, scene = waiting
    version, answers = decide(client, scene, 'accept')
    assert answers[0].status_code == 200
    assert after(client, scene) == (None, version, ['completed'])


@pytest.mark.req('CONSISTENCY-FIX')
def test_the_author_rejects_the_fixed_brief_once(waiting):
    client, scene = waiting
    _, answers = decide(client, scene, 'reject')
    assert [answer.status_code for answer in answers] == [200, 409]
    assert after(client, scene) == (None, scene.heads['brief'], ['completed'])
