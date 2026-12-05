"""ONBOARDING-ROUTE (spec 2026-12-05 §2): new, imported and series stories receive the default route; bench and restore do not."""
import pytest
from fastapi.testclient import TestClient

from storygen.application import manuscript_import as importer
from storygen.application.settings import AppSettings
from storygen.application.workspace_bench import build_story
from storygen.domain import SceneCreate
from storygen.generation.dependencies import save_manual_prose
from storygen.generation.readiness import preview
from storygen.onboarding.bundles import materialize
from storygen.onboarding.route import DefaultRoute, save_route
from storygen.publication.manuscript_structure import ParseSettings
from storygen.run_models import RunRequest
from storygen.web.app import create_app
from tests.application.test_manuscript_import_apply import BOOK, body
from tests.onboarding.test_materialize import ALL_MODELS, catalog, row

ZERO = {'sexual': 0, 'violence': 0, 'themes': 0}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('OPENROUTER_API_KEY', 'sk-or-v1-synthetic')
    return TestClient(create_app(AppSettings(data_dir=tmp_path / 'data', env_file=tmp_path / 'absent.env')), base_url='http://127.0.0.1')


def with_route(client, mode='obscura'):
    repo = client.app.state.repo
    profile_id, version = materialize(repo, 'balanced', catalog([row(m) for m in ALL_MODELS]))
    return save_route(repo, DefaultRoute(kind='openrouter', revision=0, profile_id=profile_id, profile_version=version,
                                         writing_mode=mode, bundle_id='balanced', bundle_data_version=1), None)


def budget(client, story_id):
    return client.get(f'/api/stories/{story_id}/budget').json()


def has_route(client, story_id):
    roles = client.app.state.repo.read_role_settings(story_id)
    policy = budget(client, story_id)['policy']
    return (set(roles) >= {'planner', 'writer', 'editor', 'memory'}
            and roles['writer']['provider']['provider'] == 'openrouter'
            and policy is not None and policy['limit_nanos'] == 5 * 10**9 and policy['default_run_limit_nanos'] == 10**9)


def test_new_story_gets_route(client):
    with_route(client)
    created = client.post('/api/stories', json={'title': 'Нова', 'content_rating': ZERO})
    assert created.status_code == 200, created.text
    story_id = created.json()['id']
    repo = client.app.state.repo
    assert has_route(client, story_id) and repo.get_story(story_id).writing_mode == 'obscura'
    scene = repo.create_scene(story_id, SceneCreate(title='Перша'))
    save_manual_prose(repo, scene.id, 'Текст першої сцени. ' * 40, repo.get_scene(scene.id).revision)
    shown = preview(repo, RunRequest(story_id=story_id, scene_id=scene.id, mode='rebuild_memory'))
    assert 'Роль не налаштовано' not in (shown['reason'] or '') and 'ліміт' not in (shown['reason'] or '').casefold()
    assert shown['ready'] is True, shown['reason']
    assert client.get(f'/api/stories/{story_id}/route-status').json() == {'failed': None}


def test_explicit_mode_wins(client):
    with_route(client, mode='author')
    story_id = client.post('/api/stories', json={'title': 'Чат', 'writing_mode': 'chat'}).json()['id']
    assert client.app.state.repo.get_story(story_id).writing_mode == 'chat' and has_route(client, story_id)
    story_id = client.post('/api/stories', json={'title': 'Сам'}).json()['id']
    assert client.app.state.repo.get_story(story_id).writing_mode == 'author'


def test_no_route_unchanged(client):
    story_id = client.post('/api/stories', json={'title': 'Без дороги'}).json()['id']
    repo = client.app.state.repo
    assert repo.get_story(story_id).writing_mode == 'chat' and repo.read_role_settings(story_id) == {}
    assert budget(client, story_id)['policy'] is None
    assert client.get(f'/api/stories/{story_id}/route-status').json() == {'failed': None}


def test_import_gets_route_and_mode(client):
    with_route(client, mode='author')
    repo = client.app.state.repo
    shown = importer.preview(repo, BOOK, 'book.md', ParseSettings())
    result = importer.apply_import(repo, shown.import_id, body(shown))
    assert result['warnings'] == []
    assert repo.get_story(result['story_id']).writing_mode == 'author' and has_route(client, result['story_id'])


def test_series_book_and_bible_get_route(client):
    with_route(client)
    series_id = client.post('/api/series', json={'title': 'Серія'}).json()['id']
    book = client.post(f'/api/series/{series_id}/books', json={'title': 'Книга'})
    bible = client.post(f'/api/series/{series_id}/bible', json={'title': 'Біблія'})
    assert book.status_code == 200 and bible.status_code == 200, (book.text, bible.text)
    for story_id in (book.json()['id'], bible.json()['id']):
        assert has_route(client, story_id)
        assert client.app.state.repo.get_story(story_id).writing_mode == 'obscura'


def test_bench_and_restore_skip_route(client, tmp_path):
    with_route(client)
    repo = client.app.state.repo
    story_id = build_story(repo, 1)
    roles = repo.read_role_settings(story_id)
    assert all(role['provider']['provider'] != 'openrouter' for role in roles.values())
    assert budget(client, story_id)['policy'] is None
    # Wizard polish #20: a restored copy keeps the story as it was saved; the route in the copy is not applied to it.
    from storygen.storage.backup import create_backup, restore_backup
    from storygen.storage.repository import Repository
    restored = Repository(restore_backup(create_backup(repo.root, tmp_path / 'backup'), tmp_path / 'restored'))
    assert roles and restored.read_role_settings(story_id) == roles
    assert restored.onboarding('failure_get', story_id=story_id) is None
    assert restored.get_story(story_id).revision == repo.get_story(story_id).revision
    assert restored.onboarding('route_get') is not None  # the copy has the route, and still left the story alone


def test_broken_profile_still_creates_story(client):
    route = with_route(client)
    repo = client.app.state.repo
    with repo.db.connection() as db:
        db.execute('DELETE FROM app_settings WHERE key=?', (f'role_profile:{route.profile_id}:{route.profile_version}',))
    created = client.post('/api/stories', json={'title': 'Без моделей'})
    assert created.status_code == 200, created.text
    story_id = created.json()['id']
    assert repo.read_role_settings(story_id) == {}
    failed = client.get(f'/api/stories/{story_id}/route-status').json()['failed']
    assert failed == 'Пресет типової дороги не знайдено'
    shown = importer.preview(repo, BOOK, 'book.md', ParseSettings())
    result = importer.apply_import(repo, shown.import_id, body(shown))
    assert result['warnings'] == ['Типові моделі не застосовано: Пресет типової дороги не знайдено']


def test_retry_apply(client):
    route = with_route(client)
    repo = client.app.state.repo
    key = f'role_profile:{route.profile_id}:{route.profile_version}'
    with repo.db.connection() as db:
        saved = db.execute('SELECT payload FROM app_settings WHERE key=?', (key,)).fetchone()[0]
        db.execute('DELETE FROM app_settings WHERE key=?', (key,))
    story_id = client.post('/api/stories', json={'title': 'Пізніше'}).json()['id']
    with repo.db.connection() as db:
        db.execute('INSERT INTO app_settings VALUES(?,?)', (key, saved))
    retried = client.post(f'/api/stories/{story_id}/route/apply')
    assert retried.status_code == 200 and retried.json() == {'failed': None}
    assert has_route(client, story_id)
    assert client.get(f'/api/stories/{story_id}/route-status').json() == {'failed': None}
    again = client.post(f'/api/stories/{story_id}/route/apply')
    assert again.status_code == 200 and again.json() == {'failed': None} and has_route(client, story_id)


def test_retry_fills_missing_budget(client, monkeypatch):
    """Final review I-2: roles applied but the budget write failed — retry fills the budget instead of answering 409."""
    import storygen.billing.service as service
    with_route(client)
    original = service.set_limit
    monkeypatch.setattr(service, 'set_limit', lambda *a, **k: (_ for _ in ()).throw(ValueError('Бюджет не записано')))
    story_id = client.post('/api/stories', json={'title': 'Без бюджету'}).json()['id']
    assert client.get(f'/api/stories/{story_id}/route-status').json() == {'failed': 'Бюджет не записано'}
    monkeypatch.setattr(service, 'set_limit', original)
    retried = client.post(f'/api/stories/{story_id}/route/apply')
    assert retried.status_code == 200 and retried.json() == {'failed': None}, retried.text
    assert has_route(client, story_id)


def test_own_roles_clear_the_banner(client):
    """Final review I-2: once the author configures roles of their own, the old «not applied» line is gone."""
    from storygen.authoring.blueprints import save_role_settings
    from storygen.providers.models import ProviderSettings, RoleSettings
    route = with_route(client)
    repo = client.app.state.repo
    with repo.db.connection() as db:
        db.execute('DELETE FROM app_settings WHERE key=?', (f'role_profile:{route.profile_id}:{route.profile_version}',))
    story_id = client.post('/api/stories', json={'title': 'Сам налаштую'}).json()['id']
    assert client.get(f'/api/stories/{story_id}/route-status').json()['failed']
    save_role_settings(repo, story_id, 'writer', RoleSettings(provider=ProviderSettings(model='my-local')), repo.get_story(story_id).revision)
    assert client.get(f'/api/stories/{story_id}/route-status').json() == {'failed': None}
    assert client.post(f'/api/stories/{story_id}/route/apply').status_code == 409


def test_unreadable_route_never_blocks_creation(client):
    """Final review (re-graded): a route record this version cannot read (a newer kind, damage) is no route for new stories."""
    repo = client.app.state.repo
    with repo.db.connection() as db:
        db.execute('INSERT OR REPLACE INTO app_settings VALUES(?,?)', ('default_route', '{"kind": "claude_chat", "revision": 1}'))
    explicit = client.post('/api/stories', json={'title': 'Явний', 'writing_mode': 'obscura'})
    implicit = client.post('/api/stories', json={'title': 'Неявний'})
    assert explicit.status_code == 200 and implicit.status_code == 200, (explicit.text, implicit.text)
    assert [s.title for s in repo.list_stories()].count('Явний') == 1
    assert repo.get_story(implicit.json()['id']).writing_mode == 'chat'
    assert client.get(f"/api/stories/{implicit.json()['id']}/route-status").json() == {'failed': None}


def test_storage_series_does_not_reach_into_onboarding():
    """Wizard polish #19: the series store writes the mode it is given; the route's mode is read by the series routes."""
    import ast
    from pathlib import Path

    import storygen.storage.series as series
    tree = ast.parse(Path(series.__file__).read_text(encoding='utf-8'))
    imported = {node.module or '' for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    imported |= {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    assert not any('onboarding' in name for name in imported), imported


def test_series_store_writes_the_mode_given(tmp_path):
    from storygen.storage import series as store
    from storygen.storage.repository import Repository
    repo = Repository(tmp_path / 'data')
    item = store.create_series(repo, 'Серія')
    assert store.create_book(repo, item.id, 'Перша', writing_mode='author').writing_mode == 'author'
    assert store.create_bible(repo, item.id, 'Біблія', writing_mode='author').writing_mode == 'author'
    assert store.create_book(repo, item.id, 'Друга').writing_mode == 'chat'  # nothing given: as a story without a route
