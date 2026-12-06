"""WRITING-MODE-S11: a workspace operation refused for an unset role names the role in `missing_role`; the audit does not."""
from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.authoring.blueprints import save_role_settings
from storygen.domain import SceneCreate, StoryCreate
from storygen.generation.readiness import missing_role
from storygen.providers.models import ProviderSettings, RoleSettings
from storygen.web.app import create_app


def test_missing_role_reads_the_refusal():
    assert missing_role('Роль не налаштовано: planner') == 'planner'
    assert missing_role('Роль не налаштовано: Ревізор') == 'Ревізор'
    assert missing_role('Роль не налаштовано') == ''
    assert missing_role('Роль не налаштованоX') is None
    assert missing_role('Спершу задайте явний ліміт бюджету в налаштуваннях') is None
    assert missing_role(None) is None


def test_readiness_names_the_unset_role_and_not_the_audit(tmp_path):
    app = create_app(AppSettings(data_dir=tmp_path, env_file=tmp_path / 'absent.env'))
    repo = app.state.repo
    story = repo.create_story(StoryCreate(title='Чат пише', writing_mode='chat'))
    scene = repo.create_scene(story.id, SceneCreate(title='Перша', beats='Лєра йде парком.'))
    with TestClient(app, base_url='http://127.0.0.1:8765') as client:
        ops = client.get(f'/api/stories/{story.id}/readiness', params={'scene_id': scene.id}).json()['operations']
        assert ops['brief']['ready'] is False and ops['brief']['missing_role'] == 'planner'
        assert ops['edit_loop']['missing_role'] == 'editor'
        assert ops['memory']['missing_role'] == 'memory'
        audit = client.get(f'/api/stories/{story.id}/readiness',
                           params={'scene_id': scene.id, 'operation': 'audit'}).json()['operations']['audit']
        assert 'missing_role' not in audit
        save_role_settings(repo, story.id, 'planner', RoleSettings(provider=ProviderSettings(model='synthetic-plan')),
                           repo.get_story(story.id).revision)
        brief = client.get(f'/api/stories/{story.id}/readiness',
                           params={'scene_id': scene.id, 'operation': 'brief'}).json()['operations']['brief']
        assert 'missing_role' not in brief and brief['roles']['planner']['model'] == 'synthetic-plan'
