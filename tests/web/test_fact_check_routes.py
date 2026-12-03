"""FACT-CHECK-S08: the routes of the fact check (neutral texts)."""
import pytest
from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.generation.fact_check_plan import fact_check_plan
from storygen.storage import fact_check as rows
from storygen.web.app import create_app
from storygen.web.bridge_marker import BRIDGE_HEADER, CHECK_PLAN_REQUIRED
from storygen.web.routes_fact_check import OWNER_ONLY
from tests.generation.test_fact_check_plan import book
from tests.generation.test_fact_check_run import check, trash

MCP = {BRIDGE_HEADER: 'mcp'}


@pytest.fixture
def api(tmp_path):
    app = create_app(AppSettings(data_dir=tmp_path / 'data', env_file=tmp_path / 'absent.env'))
    repo, story, scenes = book(tmp_path, 2, repo=app.state.repo)
    return TestClient(app, base_url='http://127.0.0.1'), repo, story, scenes


@pytest.mark.req('FACT-CHECK')
def test_preview_route(api):
    client, repo, story, scenes = api
    body = client.post(f'/api/stories/{story}/fact-check/preview', json={}).json()
    assert body['ready'] and body['scenes'] == scenes and body['plan_fingerprint'] == fact_check_plan(repo, story)['plan_fingerprint']
    again = client.post(f'/api/stories/{story}/fact-check/preview', json={'scene_id': scenes[1], 'again': True}).json()
    assert again['scenes'] == [scenes[1]] and again['plan_fingerprint'] == fact_check_plan(repo, story, scenes[1], True)['plan_fingerprint']
    for url, scene in ((story, 'none'), ('none', None)):
        assert client.post(f'/api/stories/{url}/fact-check/preview', json={'scene_id': scene}).status_code == 404


@pytest.mark.req('FACT-CHECK')
def test_state_routes(api):
    client, repo, story, scenes = api
    assert [s['state'] for s in client.get(f'/api/stories/{story}/fact-check').json()['scenes']] == ['unchecked', 'unchecked']
    check(repo, story)
    body = client.get(f'/api/stories/{story}/fact-check').json()
    assert body['scenes'] == [{'scene_id': scenes[0], 'state': 'complete', 'findings': 0}, {'scene_id': scenes[1], 'state': 'complete', 'findings': 1}]
    assert body['threshold'] == 80
    one = client.get(f'/api/scenes/{scenes[1]}/fact-check').json()
    assert one['state'] == 'complete' and one['findings'][0]['source'] == scenes[0]
    for url in ('/api/stories/none/fact-check', '/api/scenes/none/fact-check'):
        assert client.get(url).status_code == 404
    trash(repo, scenes[1])
    assert client.get(f'/api/scenes/{scenes[1]}/fact-check').status_code == 404


@pytest.mark.req('FACT-CHECK')
def test_dismiss_and_return(api):
    client, repo, story, scenes = api
    check(repo, story)
    key, = rows.load_findings(repo, story)
    url = f'/api/stories/{story}/fact-findings/{key}'
    assert client.put(url, json={'dismissed': True}).json()['dismissed_at']
    assert client.get(f'/api/scenes/{scenes[1]}/fact-check').json()['findings'] == []
    assert client.put(url, json={'dismissed': False}).json()['dismissed_at'] is None
    assert client.put(f'/api/stories/{story}/fact-findings/none', json={'dismissed': True}).status_code == 404
    assert client.put(f'/api/stories/none/fact-findings/{key}', json={'dismissed': True}).status_code == 404


@pytest.mark.req('FACT-CHECK')
def test_threshold_is_cas_and_bounded(api):
    client, repo, story, _ = api
    url, revision = f'/api/stories/{story}/fact-threshold', repo.get_story(story).revision
    for value in (0, 100, True, 'x', 1.5):
        assert client.put(url, json={'value': value, 'expected_revision': revision}).status_code == 422
    answer = client.put(url, json={'value': 50, 'expected_revision': revision}).json()
    assert answer == {'threshold': 50, 'revision': revision + 1}
    assert client.put(url, json={'value': 60, 'expected_revision': revision}).status_code == 409
    assert repo.get_story(story).fact_threshold == 50


@pytest.mark.req('FACT-CHECK')
def test_bridge_may_not_check_again_or_remove_facts(api):
    client, repo, story, _ = api
    body = {'story_id': story, 'mode': 'fact_check', 'fact_check_again': True, 'fact_check_plan_fingerprint': '0' * 64}
    assert client.post('/api/runs', json={'request_id': 'again', 'request': body}, headers=MCP).status_code == 403
    assert client.put(f'/api/stories/{story}/memory-facts/x', json={'scene_id': 's', 'removed': True, 'expected_revision': 1}, headers=MCP).status_code == 403


@pytest.mark.req('FACT-CHECK')
def test_bridge_changes_nothing_and_starts_nothing(api):
    client, repo, story, _ = api
    check(repo, story)
    key, = rows.load_findings(repo, story)
    revision = repo.get_story(story).revision
    for url, body in ((f'fact-findings/{key}', {'dismissed': True}), ('fact-threshold', {'value': 50, 'expected_revision': revision})):
        answer = client.put(f'/api/stories/{story}/{url}', json=body, headers=MCP)
        assert answer.status_code == 403 and OWNER_ONLY in answer.text
    run = client.post('/api/runs', json={'request_id': 'r', 'request': {'story_id': story, 'mode': 'fact_check'}}, headers=MCP)
    assert run.status_code == 409 and CHECK_PLAN_REQUIRED in run.text
    assert repo.get_story(story).revision == revision and rows.load_findings(repo, story)[key].dismissed_at is None
    assert client.get(f'/api/stories/{story}/fact-check', headers=MCP).status_code == 200


@pytest.mark.req('FACT-CHECK')
def test_story_route_has_no_fact_rows(api):
    client, repo, story, _ = api
    check(repo, story)
    key, = rows.load_findings(repo, story)
    after = client.get(f'/api/stories/{story}').text
    assert not [word for word in ('fact_finding', 'finding_keys', 'fact_check:', 'fact_tags:', 'fact_canon:', 'чому', key) if word in after]


@pytest.mark.req('FACT-CHECK')
def test_author_starts_the_run(api):
    client, repo, story, _ = api
    body = {'story_id': story, 'mode': 'fact_check', 'fact_check_plan_fingerprint': '0' * 64}
    assert client.post('/api/runs', json={'request_id': 'r', 'request': body}).status_code == 409
