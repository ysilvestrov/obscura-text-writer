"""LOCATION-ENTRIES (design §4.1 «Окремий запуск `place_setting`»): the read-only preview route of the separate run, and
the queue's refusals of the run translated by their exact Ukrainian text."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.authoring.blueprints import save_role_settings
from storygen.domain import SceneCreate, StoryCreate
from storygen.generation import setting_plan
from storygen.generation.dependencies import save_manual_prose
from storygen import run_models
from storygen.web.app import create_app
from tests.generation.test_place_setting_run import local_role

CATALOG = json.loads((Path(__file__).parents[2] / 'src/storygen/web/static/i18n.json').read_text(encoding='utf-8'))


def book(tmp_path):
    """«Ранок» in Дім / Вітальня and «Ліс» in Ліс, both with prose; «Порожня» in Сад without prose."""
    app = create_app(AppSettings(data_dir=tmp_path / 'data', env_file=tmp_path / 'absent.env'))
    repo = app.state.repo
    story = repo.create_story(StoryCreate(title='Пристань'))
    scenes = [repo.create_scene(story.id, SceneCreate(title=title, beats=f'Локація: {place}'))
              for title, place in (('Ранок', 'Дім / Вітальня'), ('Ліс', 'Ліс'), ('Порожня', 'Сад'))]
    for scene, text in zip(scenes, ('У вітальні сірі стіни.', 'У лісі тихо.')):
        save_manual_prose(repo, scene.id, text, repo.get_scene(scene.id).revision)
    save_role_settings(repo, story.id, 'memory', local_role(), repo.get_story(story.id).revision)
    return TestClient(app, base_url='http://127.0.0.1'), repo, story, scenes


@pytest.mark.req('LOCATION-ENTRIES')
def test_place_setting_preview_route(tmp_path):
    client, repo, story, (morning, forest, _) = book(tmp_path)
    revision = repo.get_story(story.id).revision
    response = client.post(f'/api/stories/{story.id}/place-setting/preview')
    assert response.status_code == 200
    body = response.json()
    assert (body['ready'], body['reason'], body['scene_ids'], body['calls']) == (True, None, [morning.id, forest.id], 4)
    assert body['cost'] == {'per_call_usd': None, 'total_usd': None, 'typical_usd': None, 'calls': 4, 'reason': None}
    assert body['plan_fingerprint'] == setting_plan.setting_plan(repo, story.id)['plan_fingerprint']
    assert repo.get_story(story.id).revision == revision  # read-only


@pytest.mark.req('LOCATION-ENTRIES')
def test_place_setting_preview_route_of_one_scene(tmp_path):
    client, _, story, (_, forest, _) = book(tmp_path)
    body = client.post(f'/api/stories/{story.id}/place-setting/preview', json={'scene_id': forest.id}).json()
    assert (body['ready'], body['scene_ids'], body['calls']) == (True, [forest.id], 2)


@pytest.mark.req('LOCATION-ENTRIES')
def test_place_setting_preview_route_of_a_missing_story_is_404(tmp_path):
    client, _, _, _ = book(tmp_path)
    assert client.post('/api/stories/absent/place-setting/preview').status_code == 404


@pytest.mark.req('LOCATION-ENTRIES')
def test_refusals_of_the_run_are_translated():
    uk, en = CATALOG['uk'], CATALOG['en']
    messages = [setting_plan.NO_WAITING, setting_plan.SETTING_PLAN_CHANGED, setting_plan.SETTING_RUNNING,
                run_models.SETTING_FINGERPRINT_ONLY]
    keys = [next(key for key, value in uk.items() if value == message) for message in messages]
    assert keys == ['place_setting.server.no_waiting', 'place_setting.server.plan_changed', 'place_setting.server.running',
                    'place_setting.server.fingerprint_only']
    assert [en[key] for key in keys] == [
        'No scenes are waiting for their place setting', 'The place setting plan changed; preview it again',
        'The place setting of scenes is already running',
        'A place setting plan fingerprint is allowed only for the place setting of scenes']


@pytest.mark.req('LOCATION-ENTRIES')
def test_places_scope_refusal_is_translated():
    uk, en = CATALOG['uk'], CATALOG['en']
    assert [key for key, value in uk.items() if value == run_models.PLACES_ONLY_EXTRACT] == [
        'character_extract.server.places_only']
    assert en['character_extract.server.places_only'] == 'The pass over places is allowed only for the character search'
