"""ONBOARDING-ROUTE: the reason a person reads in the route-status line is plain text, never a parser's message."""
import pytest

from tests.onboarding.test_route_apply import client, with_route  # noqa: F401  (fixture)


def test_damaged_preset_reason_is_plain(client):
    route = with_route(client)
    repo = client.app.state.repo
    with repo.db.connection() as db:
        db.execute('UPDATE app_settings SET payload=? WHERE key=?', ('{not json', f'role_profile:{route.profile_id}:{route.profile_version}'))
    story_id = client.post('/api/stories', json={'title': 'Пошкоджений пресет'}).json()['id']
    failed = client.get(f'/api/stories/{story_id}/route-status').json()['failed']
    assert failed == 'Пресет комплекту пошкоджено'
    preview = client.post('/api/onboarding/route/apply-all/preview', json={})
    assert preview.status_code == 400 and preview.json()['detail'].endswith('Пресет комплекту пошкоджено'), preview.text


def _break_preset(repo, route, payload):
    with repo.db.connection() as db:
        if payload is None:
            db.execute('DELETE FROM app_settings WHERE key=?', (f'role_profile:{route.profile_id}:{route.profile_version}',))
        else:
            db.execute('UPDATE app_settings SET payload=? WHERE key=?', (payload, f'role_profile:{route.profile_id}:{route.profile_version}'))


@pytest.mark.parametrize('payload', ['{not json', None])
def test_wizard_opens_with_damaged_or_missing_preset(client, payload):
    # Wizard polish #6: the wizard's own book and a preset that is gone or not JSON never keep /welcome from opening.
    from tests.onboarding.test_wizard_state import chapters, put
    route = with_route(client)
    repo = client.app.state.repo
    story, _ = chapters(repo, count=2, rating=1)
    put(client, story_id=story.id)
    _break_preset(repo, route, payload)
    assert client.get('/api/onboarding/state').status_code == 200
    assert client.get('/welcome').status_code == 200


def test_own_roles_with_damaged_preset_read_plainly(client):
    # Wizard polish #13: a story with roles of its own and a damaged route preset still answers route-status in plain words.
    route = with_route(client)
    repo = client.app.state.repo
    story_id = client.post('/api/stories', json={'title': 'Свої ролі'}).json()['id']
    settings = client.get(f'/api/stories/{story_id}/settings').json()
    memory = settings['roles']['memory']
    memory['provider']['model'] = 'local/own-model'
    memory['provider']['provider'] = 'local'
    memory['provider']['base_url'] = 'http://localhost:1235/v1'
    memory['provider']['key_env'] = None
    assert client.put(f'/api/stories/{story_id}/settings', json={'role': 'memory', 'settings': memory,
                      'expected_revision': settings['story']['revision']}).status_code == 200
    _break_preset(repo, route, '{not json')
    status = client.get(f'/api/stories/{story_id}/route-status')
    assert status.status_code == 200 and status.json()['failed'] is None, status.text
    again = client.post(f'/api/stories/{story_id}/route/apply')
    assert 'Expecting' not in again.text


def test_apply_all_preview_with_missing_preset(client):
    # Wizard polish #3: a deleted preset is named, not a generic «not found».
    route = with_route(client)
    _break_preset(client.app.state.repo, route, None)
    preview = client.post('/api/onboarding/route/apply-all/preview', json={})
    assert preview.status_code == 400 and preview.json()['detail'].endswith('Пресет типової дороги не знайдено'), preview.text
