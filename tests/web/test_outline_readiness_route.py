"""SCENE-OUTLINE-S01/S09: the readiness route previews the outline variant of the draft when asked (spec §2, §5)."""
import pytest
from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.authoring.blueprints import save_role_settings
from storygen.providers.models import ProviderSettings
from storygen.web.app import create_app
from tests.generation.test_model_policy_stages import setup, writer_role


def outline_notes(data):
    return [w for w in data['warnings'] if 'конспект' in w.lower()]


@pytest.mark.req('SCENE-OUTLINE')
def test_readiness_route_passes_draft_variant(tmp_path):
    repo, [scene] = setup(tmp_path)
    custom = repo.save_version(scene.story_id, None, 'prompt', 'Власний промпт прози.', [],
        prompt_contract={'stage': 'draft', 'mode': 'prose', 'schema_version': 1})
    role = writer_role().model_copy(update={'provider': ProviderSettings(provider='local', model='m'), 'prompt_version_id': custom.id})
    save_role_settings(repo, scene.story_id, 'writer', role, repo.get_story(scene.story_id).revision)
    client = TestClient(create_app(AppSettings(data_dir=tmp_path)), base_url='http://127.0.0.1:8765')
    url = f'/api/stories/{scene.story_id}/readiness'
    outline = client.get(url, params={'scene_id': scene.id, 'operation': 'draft', 'draft_variant': 'outline'})
    assert outline.status_code == 200, outline.text
    assert outline_notes(outline.json()['operations']['draft'])
    prose = client.get(url, params={'scene_id': scene.id, 'operation': 'draft'})
    assert not outline_notes(prose.json()['operations']['draft'])
    every = client.get(url, params={'scene_id': scene.id, 'draft_variant': 'outline'}).json()['operations']
    assert outline_notes(every['draft']) and not outline_notes(every['edit']), 'the variant applies to the draft only'
    assert client.get(url, params={'scene_id': scene.id, 'draft_variant': 'poem'}).status_code == 422
