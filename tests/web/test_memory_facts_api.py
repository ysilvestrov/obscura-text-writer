"""MEMORY-FACTS: the routes of the stable-facts layer (neutral texts)."""
import pytest
from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.web.app import create_app
from tests.generation.test_facts_plan import book


@pytest.fixture
def api(tmp_path):
    app = create_app(AppSettings(data_dir=tmp_path / 'data', env_file=tmp_path / 'absent.env'))
    return TestClient(app, base_url='http://127.0.0.1'), app.state.repo


@pytest.mark.req('MEMORY-FACTS')
def test_preview_route(api, tmp_path):
    client, repo = api
    repo, story, scenes = book(tmp_path, repo=repo)
    body = client.post(f'/api/stories/{story}/memory-facts/preview', json={}).json()
    assert body['ready'] is True and body['scenes'] == scenes and body['plan_fingerprint']
    one = client.post(f'/api/stories/{story}/memory-facts/preview', json={'scene_id': scenes[1]})
    assert one.status_code == 200 and one.json()['scenes'] == [scenes[1]]


@pytest.mark.req('MEMORY-FACTS')
def test_preview_of_a_foreign_scene_is_404(api, tmp_path):
    client, repo = api
    _, first, _ = book(tmp_path, repo=repo)
    _, second, foreign = book(tmp_path, repo=repo)
    for story, scene in ((first, foreign[0]), (first, 'none'), ('none', None)):
        assert client.post(f'/api/stories/{story}/memory-facts/preview', json={'scene_id': scene}).status_code == 404
