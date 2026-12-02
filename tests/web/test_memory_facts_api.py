"""MEMORY-FACTS: the routes of the stable-facts layer (neutral texts)."""
import pytest
from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.web.app import create_app
from tests.generation.test_facts_plan import book
from tests.storage.test_memory_facts_store import layer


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


@pytest.mark.req('MEMORY-FACTS')
def test_remove_and_restore_a_record(api, tmp_path):
    client, repo = api
    repo, story, scenes = book(tmp_path, repo=repo)
    facts, _ = layer(repo, repo.get_scene(scenes[0]), rows=(('Том — брат', 'Том — брат Анни.'),))
    claim = facts.events[0].claim_id
    url = f'/api/stories/{story}/memory-facts/{claim}'

    def shown():
        table = client.get(f'/api/scenes/{scenes[1]}/memory-view').json()
        return [(r['claim_id'], r['removed']) for r in table['fact_rows']], table['story_revision']
    rows, revision = shown()
    assert rows == [(claim, False)]
    body = {'scene_id': scenes[0], 'removed': True, 'expected_revision': revision}
    answer = client.put(url, json=body)
    assert answer.status_code == 200 and answer.json()['revision'] == revision + 1 and shown() == ([(claim, True)], revision + 1)
    assert client.put(url, json=body).status_code == 409
    body.update(removed=False, expected_revision=revision + 1)
    assert client.put(url, json=body).status_code == 200 and shown()[0] == [(claim, False)]


@pytest.mark.req('MEMORY-FACTS')
def test_unknown_record_is_422(api, tmp_path):
    client, repo = api
    repo, story, scenes = book(tmp_path, repo=repo)
    revision = repo.get_story(story).revision
    for scene in (scenes[0], 'none'):
        answer = client.put(f'/api/stories/{story}/memory-facts/none', json={'scene_id': scene, 'removed': True, 'expected_revision': revision})
        assert answer.status_code == 422
    assert repo.get_story(story).revision == revision
