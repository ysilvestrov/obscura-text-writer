"""LITERARY-EDITOR: the preview route of the review of one scene and its start from the page and from the bridge."""
import json

import pytest
from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.authoring.blueprints import save_role_settings
from storygen.generation.literary_material import NO_TEXT
from storygen.application.chat_stages import STALE_TASK
from storygen.generation.literary_output import SCHEMA_MISMATCH
from storygen.generation.literary_plan import BIBLE, PLAN_CHANGED, literary_plan
from storygen.generation.literary_settings import literary_role, stored_limits
from storygen.providers.models import ProviderSettings, RoleSettings
from storygen.storage import series
from storygen.web.app import create_app
from storygen.web.bridge_marker import BRIDGE_HEADER
from tests.generation.test_literary_context import Gateway, book, draft, role

ANSWER = json.dumps({'notes': [{'title': 'Зайве', 'quotes': [{'scene': 2, 'text': 'Кіт спав'}], 'comment': 'Навіщо?'}]}, ensure_ascii=False)


class Row:
    def __init__(self, **values):
        self.id, self.values = values['id'], values

    def model_dump(self):
        return self.values


class Listing:
    """The provider catalog with one model."""
    def __init__(self, **values):
        self.models, self.row = self, Row(**values)

    def list(self, **_query):
        return [self.row]


@pytest.fixture
def api(tmp_path):
    repo, story, scenes = book(tmp_path, 'Дощ ішов.', 'Кіт спав.', None)
    app = create_app(AppSettings(data_dir=tmp_path, env_file=tmp_path / 'absent.env'), gateway_factory=lambda _: Gateway(ANSWER))
    return TestClient(app, base_url='http://127.0.0.1'), app, story, scenes


def configure(app, story, name, settings):
    repo = app.state.repo
    save_role_settings(repo, story.id, name, settings, repo.get_story(story.id).revision)


def preview(client, story, scene, **params):
    return client.get(f'/api/stories/{story.id}/literary-review/preview', params={'scene_id': scene.id, **params})


def body_of(story, scene, fingerprint):
    return {'request_id': 'r', 'request': {'story_id': story.id, 'mode': 'literary', 'scene_id': scene.id,
                                         'literary_plan_fingerprint': fingerprint}}


@pytest.mark.req('LITERARY-EDITOR')
def test_the_preview_is_the_plan_of_the_scene(api):
    client, app, story, scenes = api
    configure(app, story, 'literary', role())
    shown = preview(client, story, scenes[1]).json()
    assert shown == literary_plan(app.state.repo, story.id, scenes[1].id)
    assert (shown['ready'], shown['scenes'][0]['source']) == (True, 'prose')
    assert preview(client, story, scenes[2]).json()['reason'] == NO_TEXT


@pytest.mark.req('LITERARY-EDITOR')
def test_the_preview_reads_the_head_the_author_chose(api):
    client, app, story, scenes = api
    configure(app, story, 'literary', role())
    draft(app.state.repo, scenes[1].id, 'Кіт утік.')
    assert preview(client, story, scenes[1]).json()['scenes'][0]['source'] == 'draft'
    assert preview(client, story, scenes[1], source='prose').json()['scenes'][0]['source'] == 'prose'
    assert preview(client, story, scenes[1], source='plan').status_code == 422


@pytest.mark.req('LITERARY-EDITOR')
def test_an_unknown_scene_or_story_is_not_found(api):
    client, app, story, scenes = api
    configure(app, story, 'literary', role())
    assert client.get(f'/api/stories/{story.id}/literary-review/preview', params={'scene_id': 'none'}).status_code == 404
    assert client.get('/api/stories/none/literary-review/preview', params={'scene_id': scenes[0].id}).status_code == 404


@pytest.mark.req('LITERARY-EDITOR')
def test_a_derived_role_learns_the_window_of_the_writers_model_first(api):
    client, app, story, scenes = api
    catalog = Listing(id='w', context_length=90_000, top_provider={'max_completion_tokens': 20_000})
    app.state.catalog_client_factory = lambda _settings: catalog
    configure(app, story, 'writer', RoleSettings(provider=ProviderSettings(provider='openrouter', model='w')))
    preview(client, story, scenes[1])
    settings = literary_role(app.state.repo, story.id)
    assert (settings.context_tokens, settings.max_output_tokens) == (90_000, 20_000)


@pytest.mark.req('LITERARY-EDITOR')
def test_a_role_of_its_own_does_not_remember_the_writers_window(api):
    client, app, story, scenes = api
    catalog = Listing(id='w', context_length=90_000)
    app.state.catalog_client_factory = lambda _settings: catalog
    configure(app, story, 'writer', RoleSettings(provider=ProviderSettings(provider='openrouter', model='w')))
    configure(app, story, 'literary', role())
    preview(client, story, scenes[1])
    assert stored_limits(app.state.repo, ProviderSettings(provider='openrouter', model='w')) is None


@pytest.mark.req('LITERARY-EDITOR')
def test_the_world_book_is_not_reviewed(api):
    client, app, story, scenes = api
    configure(app, story, 'literary', role())
    repo = app.state.repo
    series.set_story_series(repo, story.id, series.create_series(repo, 'Сага').id, None, None, repo.get_story(story.id).revision, bible=True)
    shown = preview(client, story, scenes[1]).json()
    assert (shown['ready'], shown['reason'], shown['calls']) == (False, BIBLE, 0)


@pytest.mark.req('LITERARY-EDITOR')
def test_the_run_starts_with_the_fingerprint_of_the_preview_only(api):
    client, app, story, scenes = api
    configure(app, story, 'literary', role())
    stale = client.post('/api/runs', json=body_of(story, scenes[1], '0' * 64))
    assert (stale.status_code, stale.json()['detail']) == (409, PLAN_CHANGED)
    shown = preview(client, story, scenes[1]).json()
    assert client.post('/api/runs', json=body_of(story, scenes[1], shown['plan_fingerprint'])).status_code == 200


@pytest.mark.req('LITERARY-EDITOR')
def test_the_bridge_starts_the_review_with_the_plan_of_the_preview(api):
    client, app, story, scenes = api
    configure(app, story, 'literary', role())
    shown = preview(client, story, scenes[1]).json()
    old, now = (client.post('/api/runs', json=body_of(story, scenes[1], fingerprint), headers={BRIDGE_HEADER: 'mcp'})
                for fingerprint in ('a' * 64, shown['plan_fingerprint']))
    assert (old.status_code, old.json()['detail'], now.status_code) == (409, PLAN_CHANGED, 200)
    assert [run['id'] for run in client.get(f'/api/stories/{story.id}/runs').json()['runs']] == [now.json()['id']]


@pytest.mark.req('LITERARY-EDITOR')
def test_the_preview_of_the_book_takes_the_choices_of_the_dialog(api):
    client, app, story, scenes = api
    configure(app, story, 'literary', role())
    url = f'/api/stories/{story.id}/literary-review/preview'
    shown = {name: client.get(url, params=params).json() for name, params in {
        'default': {}, 'book': {'reading': 'book'}, 'repeats': {'scope': 'repeats'}, 'last': {'scene_id': scenes[1].id, 'overview': 'true'}}.items()}
    assert {name: (plan['reading'], plan['calls'], plan['scope']) for name, plan in shown.items()} == {
        'default': ('scenes', 2, 'all'), 'book': ('book', 1, 'all'), 'repeats': (None, 0, 'repeats'), 'last': (None, 1, 'all')}
    assert [client.get(url, params=params).status_code for params in ({'reading': 'all'}, {'scope': 'notes'})] == [422, 422]


@pytest.mark.req('LITERARY-EDITOR')
def test_only_repeats_ask_neither_the_catalog_nor_the_price(api):
    client, app, story, scenes = api

    def fail(_settings):
        raise AssertionError('the catalog was asked')
    app.state.catalog_client_factory = fail
    configure(app, story, 'writer', RoleSettings(provider=ProviderSettings(provider='openrouter', model='w')))
    shown = preview(client, story, scenes[1], scope='repeats').json()
    assert (shown['ready'], shown['calls'], stored_limits(app.state.repo, ProviderSettings(provider='openrouter', model='w'))) == (True, 0, None)
    body = body_of(story, scenes[1], shown['plan_fingerprint'])
    body['request']['literary_scope'] = 'repeats'
    assert client.post('/api/runs', json=body).status_code == 200


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('mode', ['chat', 'obscura', 'author'])
def test_a_chat_reviews_a_scene_in_every_writing_mode(api, mode):
    client, app, story, scenes = api
    revision = app.state.repo.get_story(story.id).revision
    client.put(f'/api/stories/{story.id}/writing-mode', json={'writing_mode': mode, 'expected_revision': revision})
    client.headers[BRIDGE_HEADER] = 'mcp'
    assert app.state.repo.get_story(story.id).writing_mode == mode
    url = f'/api/scenes/{scenes[1].id}'
    task = client.get(f'{url}/chat-task/literary', params={'max_chars': 1000}).json()
    body = {'task_fingerprint': task['task_fingerprint'], 'text': ANSWER, 'external_origin': {'client': 'chat'}}
    saved = client.post(f'{url}/chat-result/literary', json=body)
    assert (saved.status_code, saved.json()['placed'], saved.json()['created_draft']) == (200, 1, True)
    again = client.post(f'{url}/chat-result/literary', json=body)
    assert (again.status_code, again.json()['detail']) == (409, STALE_TASK)
    assert client.get(f'/api/stories/{story.id}/runs').json()['runs'] == []


@pytest.mark.req('LITERARY-EDITOR')
def test_a_broken_answer_of_a_chat_is_422_with_its_violations(api):
    client, app, story, scenes = api
    url = f'/api/scenes/{scenes[1].id}'
    task = client.get(f'{url}/chat-task/literary').json()
    refused = client.post(f'{url}/chat-result/literary', json={'task_fingerprint': task['task_fingerprint'], 'text': '{"notes":[{}]}',
                                                              'external_origin': {'client': 'chat'}})
    assert (refused.status_code, refused.json()['detail'], len(refused.json()['violations'])) == (422, SCHEMA_MISMATCH, 3)


@pytest.mark.req('LITERARY-EDITOR')
def test_a_trashed_scene_has_no_chat_task(api):
    client, app, story, scenes = api
    app.state.repo.set_scene_trashed(story.id, scenes[1].id, app.state.repo.get_scene(scenes[1].id).revision, False)
    assert client.get(f'/api/scenes/{scenes[1].id}/chat-task/literary').status_code == 404
