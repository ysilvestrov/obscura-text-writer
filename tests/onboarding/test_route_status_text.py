"""ONBOARDING-ROUTE: the reason a person reads in the route-status line is plain text, never a parser's message."""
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
