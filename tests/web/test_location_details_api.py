"""LOCATION-DETAILS-S01: the routes of the place-detail marks and «move to description»."""
import pytest
from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.storage.location_details import DETAIL_UNKNOWN
from storygen.web.app import create_app
from tests.storage.test_location_details_store import prepared


@pytest.mark.req('LOCATION-DETAILS')
def test_routes_answer_with_the_shapes_of_r11(tmp_path):
    repo, story, _, kitchen, ids = prepared(tmp_path)
    client = TestClient(create_app(AppSettings(data_dir=tmp_path, env_file=tmp_path / 'absent.env')), base_url='http://127.0.0.1')
    base, fact, rev = f'/api/stories/{story.id}', ids['Маяк видно'], repo.get_story(story.id).revision
    data = client.put(f'{base}/location-details/{fact}', json={'mode': 'shown', 'expected_revision': rev}).json()
    assert data == {'story_revision': rev + 1, 'claim_id': fact, 'mark': {'mode': 'shown', 'hidden_at': []}}
    data = client.put(f'{base}/locations/{kitchen}/details/{fact}', json={'hidden': True, 'expected_revision': rev + 1}).json()
    assert data == {'story_revision': rev + 2, 'claim_id': fact, 'mark': {'mode': 'shown', 'hidden_at': [kitchen]}}
    assert 'dependent_scene_ids' not in data
    client.put(f'{base}/locations/{kitchen}/details/{fact}', json={'hidden': False, 'expected_revision': rev + 2})
    data = client.put(f'{base}/location-details/{fact}', json={'mode': 'auto', 'expected_revision': rev + 3}).json()
    assert data == {'story_revision': rev + 4, 'claim_id': fact, 'mark': None}
    data = client.post(f'{base}/locations/{kitchen}/details/{ids["Один монітор"]}/to-description',
                       json={'expected_revision': rev + 4}).json()
    assert next(c for c in data['locations'] if c['id'] == kitchen)['description'] == 'Тісна.\nОдин монітор'
    assert data['story_revision'] == rev + 5 and 'dependent_scene_ids' in data


@pytest.mark.req('LOCATION-DETAILS')
def test_refusal_conflict_and_validation_codes(tmp_path):
    repo, story, _, kitchen, ids = prepared(tmp_path)
    client = TestClient(create_app(AppSettings(data_dir=tmp_path, env_file=tmp_path / 'absent.env')), base_url='http://127.0.0.1')
    base, fact, rev = f'/api/stories/{story.id}', ids['Маяк видно'], repo.get_story(story.id).revision
    response = client.put(f'{base}/location-details/nope', json={'mode': 'shown', 'expected_revision': rev})
    assert response.status_code == 400 and DETAIL_UNKNOWN in response.text
    assert client.put(f'{base}/location-details/{fact}', json={'mode': 'shown', 'expected_revision': rev - 1}).status_code == 409
    assert client.put(f'{base}/location-details/{fact}', json={'mode': 'other', 'expected_revision': rev}).status_code == 422
    assert client.post(f'{base}/locations/{kitchen}/details/{fact}/to-description',
                       json={'text': 'х' * 2001, 'expected_revision': rev}).status_code == 422
    assert client.post(f'{base}/locations/{kitchen}/details/nope/to-description',
                       json={'expected_revision': rev}).status_code == 400
    assert client.post(f'{base}/locations/{kitchen}/details/{fact}/to-description',
                       json={'expected_revision': rev - 1}).status_code == 409
