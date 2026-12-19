"""MCP-BRIDGE package 3: chat stage tasks and results through the real app (S40-S45). Neutral texts, no provider."""
import hashlib
import json

import pytest
from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.domain import ContentRating, SceneCreate, StoryCreate
from storygen.generation.context import build_context
from storygen.providers.models import ProviderSettings, RoleSettings
from storygen.web.app import create_app
from tests.link_helpers import approve_links
from tests.memory.wire_helpers import v4_to_v5

ORIGIN = {'client': 'claude-ai', 'model': 'test-model'}
PROSE = ('Марта піднялася на маяк о шостій вечора, коли туман уже ліг на затоку. На ній був вовняний светр, у руці — ліхтар.\n\n'
         'Нагорі вона виявила, що лінза тріснула, а механізм обертання зупинився.\n\n'
         'Внизу чекав Остап. Він сказав, що його човен не повернувся з моря, і попросив запалити сигнальний вогонь.\n\n'
         'Марта пообіцяла полагодити механізм до ранку й лишилася на маяку сама.')
SLOT = lambda status, text='', ev=(), reason='': {'status': status, 'text': text, 'evidence_ids': list(ev), 'reason': reason}
MEMORY_V4 = {'schema_version': 4,
          'core': {'marta': {'clothing': SLOT('changed', 'вовняний светр', ['f000001']), 'carried': SLOT('changed', 'ліхтар', ['f000001']),
                             'location': SLOT('changed', 'на маяку', ['f000001', 'f000004']), 'body': SLOT('unchanged'),
                             'company': SLOT('changed', 'сама', ['f000004'])}},
          'threads': {}, 'facts': {'add': []},
          'timeline': {'add': [{'text': 'Марта виявила тріснуту лінзу й зупинений механізм маяка.', 'evidence_ids': ['f000002']}]},
          'character_states': {'add': [{'text': 'Маяк не світить.', 'character_ids': [], 'evidence_ids': ['f000002']}], 'update': [], 'retire': []},
          'open_threads': {'add': [{'text': 'Марта пообіцяла полагодити механізм до ранку.', 'evidence_ids': ['f000004']}]}}
# The chat answers in the wire of the built-in prompt (v5, #365).
MEMORY = json.loads(v4_to_v5(json.dumps(MEMORY_V4, ensure_ascii=False)))
BRIEF = {'objective': 'Марта лагодить маяк', 'beats': ['Марта шукає шестерню'], 'constraints': [], 'proposed_changes': [], 'introduced': []}


def app_with_scene(tmp_path, prose=True, draft=False):
    app = create_app(AppSettings(data_dir=tmp_path))
    repo = app.state.repo
    story = repo.create_story(StoryCreate(title='Маяк', content_rating=ContentRating(sexual=0, violence=0, themes=0)))
    scene = repo.create_scene(story.id, SceneCreate(title='Туман', beats='Марта виявляє зламаний маяк.', character_ids=['marta']))
    if draft:
        brief = repo.save_version(story.id, scene.id, 'brief', json.dumps(BRIEF, ensure_ascii=False), [])
        repo.set_head(scene.id, 'brief', brief.id, repo.get_scene(scene.id).revision)
        version = repo.save_version(story.id, scene.id, 'draft', PROSE, [brief.id])
        repo.set_head(scene.id, 'draft', version.id, repo.get_scene(scene.id).revision)
    if prose:
        version = repo.save_version(story.id, scene.id, 'manual', PROSE, [])
        repo.set_head(scene.id, 'prose', version.id, repo.get_scene(scene.id).revision)
    approve_links(repo, story.id)
    return app, repo, story, repo.get_scene(scene.id), TestClient(app, base_url='http://127.0.0.1:8765')


def task(client, scene_id, stage, **params):
    response = client.get(f'/api/scenes/{scene_id}/chat-task/{stage}', params=params)
    assert response.status_code == 200, response.text
    return response.json()


def save(client, scene_id, stage, fingerprint, text):
    return client.post(f'/api/scenes/{scene_id}/chat-result/{stage}', json={'task_fingerprint': fingerprint, 'text': text, 'external_origin': ORIGIN})


def dump(value):
    return json.dumps(value, ensure_ascii=False)


@pytest.mark.req('MCP-BRIDGE')
def test_memory_task_matches_pipeline_context(tmp_path):
    """MCP-BRIDGE-S40."""
    app, repo, story, scene, client = app_with_scene(tmp_path)
    first = task(client, scene.id, 'memory', max_chars=1000)
    from storygen.application.chat_stages import chat_role_settings
    bundle = build_context(repo, scene.id, 'memory', chat_role_settings(repo, story.id, 'memory'))
    parts, offset = [first['material']], first['next_offset']
    while offset is not None:
        part = task(client, scene.id, 'memory', offset=offset, max_chars=1000)
        assert part['content_sha256'] == first['content_sha256'] and part['task_fingerprint'] == first['task_fingerprint']
        parts.append(part['material']); offset = part['next_offset']
    assert len(parts) > 1 and ''.join(parts) == bundle.user_text and first['instructions'] == bundle.system_text
    assert first['content_sha256'] == hashlib.sha256(bundle.user_text.encode('utf-8')).hexdigest()
    assert first['result_format'] == 'json' and first['revision'] == scene.revision and '[f000004]' in bundle.user_text


@pytest.mark.req('MCP-BRIDGE')
def test_memory_result_becomes_head_with_origin(tmp_path):
    """MCP-BRIDGE-S41."""
    app, repo, story, scene, client = app_with_scene(tmp_path)
    data = task(client, scene.id, 'memory')
    response = save(client, scene.id, 'memory', data['task_fingerprint'], dump(MEMORY))
    assert response.status_code == 200, response.text
    result = response.json()
    assert result['state'] == 'completed' and repo.get_scene(scene.id).heads['memory'] == result['version_id']
    version = repo.get_version(result['version_id'])
    assert version.kind == 'memory' and version.external_origin.client == 'claude-ai' and version.external_origin.model == 'test-model'
    review = client.get(f'/api/scenes/{scene.id}/core-review').json()
    assert review['has_wire'] is True and review['memory_version_id'] == result['version_id']


@pytest.mark.req('MCP-BRIDGE')
def test_memory_result_with_violations_saves_nothing(tmp_path):
    """MCP-BRIDGE-S41: no partial memory; every violation comes back."""
    app, repo, story, scene, client = app_with_scene(tmp_path)
    data = task(client, scene.id, 'memory')
    broken = json.loads(dump(MEMORY))
    broken['core'] = [row for row in broken['core'] if row['slot'] != 'body']
    (thread,) = [index for index, item in enumerate(broken['add']) if item['category'] == 'open_threads']
    broken['add'][thread]['evidence_ids'] = ['f000009']
    before = [v.id for v in repo.list_versions(story.id) if v.kind == 'memory']
    response = save(client, scene.id, 'memory', data['task_fingerprint'], dump(broken))
    assert response.status_code == 422, response.text
    body = response.json()
    items = {(item['operation'], item['code']) for item in body['memory_violations']['items']}
    assert body['memory_violations']['total'] == 2 and items == {('core.marta.body', 'schema'), (f'add[{thread}]', 'evidence_unknown')}
    assert 'memory' not in repo.get_scene(scene.id).heads
    assert [v.id for v in repo.list_versions(story.id) if v.kind == 'memory'] == before


@pytest.mark.req('MCP-BRIDGE')
def test_fenced_json_is_unwrapped_with_warning(tmp_path):
    """MCP-BRIDGE-S41, review focus 3."""
    app, repo, story, scene, client = app_with_scene(tmp_path)
    data = task(client, scene.id, 'memory')
    response = save(client, scene.id, 'memory', data['task_fingerprint'], '```json\n' + dump(MEMORY) + '\n```')
    assert response.status_code == 200, response.text
    assert any('обгортку' in warning for warning in response.json()['warnings'])


@pytest.mark.req('MCP-BRIDGE')
def test_brief_without_proposed_changes_becomes_head(tmp_path):
    """MCP-BRIDGE-S42."""
    app, repo, story, scene, client = app_with_scene(tmp_path, prose=False)
    data = task(client, scene.id, 'brief')
    response = save(client, scene.id, 'brief', data['task_fingerprint'], dump(BRIEF))
    assert response.status_code == 200, response.text
    result = response.json()
    assert result['state'] == 'completed' and repo.get_scene(scene.id).heads['brief'] == result['version_id']
    assert repo.get_version(result['version_id']).external_origin.client == 'claude-ai'


@pytest.mark.req('MCP-BRIDGE')
def test_brief_with_proposed_changes_needs_review(tmp_path):
    """MCP-BRIDGE-S42."""
    app, repo, story, scene, client = app_with_scene(tmp_path, prose=False)
    data = task(client, scene.id, 'brief')
    response = save(client, scene.id, 'brief', data['task_fingerprint'], dump({**BRIEF, 'proposed_changes': ['Перенести сцену на ранок']}))
    assert response.status_code == 200, response.text
    result = response.json()
    assert result['state'] == 'needs_review' and result['message'] and 'brief' not in repo.get_scene(scene.id).heads


@pytest.mark.req('MCP-BRIDGE')
def test_edit_prose_mode_saves_edited_version(tmp_path):
    """MCP-BRIDGE-S43."""
    app, repo, story, scene, client = app_with_scene(tmp_path, prose=False, draft=True)
    data = task(client, scene.id, 'edit')
    assert data['result_format'] == 'prose'
    response = save(client, scene.id, 'edit', data['task_fingerprint'], PROSE.replace('вовняний светр', 'теплий вовняний светр'))
    assert response.status_code == 200, response.text
    version = repo.get_version(response.json()['version_id'])
    assert version.kind == 'edited' and version.external_origin.client == 'claude-ai'
    assert repo.get_scene(scene.id).heads['prose'] == version.id


@pytest.mark.req('MCP-BRIDGE')
def test_edit_patches_review_goes_to_editor_proposals(tmp_path):
    """MCP-BRIDGE-S43, review focus 2."""
    app, repo, story, scene, client = app_with_scene(tmp_path, prose=False, draft=True)
    editor = RoleSettings(provider=ProviderSettings(model='test'), edit_mode='patches', edit_review='review', context_tokens=131072, max_output_tokens=8192)
    repo.write_role_settings(story.id, {'editor': editor.model_dump()}, repo.get_story(story.id).revision)
    data = task(client, scene.id, 'edit')
    assert data['result_format'] == 'patches'
    edits = {'edits': [{'fragment_id': 'f000001', 'original': 'вовняний', 'replacement': 'теплий', 'category': 'wording'}]}
    response = save(client, scene.id, 'edit', data['task_fingerprint'], dump(edits))
    assert response.status_code == 200, response.text
    assert response.json()['state'] == 'needs_review' and 'prose' not in repo.get_scene(scene.id).heads
    proposals = client.get(f'/api/scenes/{scene.id}/copyedits').json()['attempts']
    assert len(proposals) == 1 and proposals[0]['state'] == 'needs_review'


@pytest.mark.req('MCP-BRIDGE')
def test_stale_task_is_rejected(tmp_path):
    """MCP-BRIDGE-S44: a role settings change after the task."""
    app, repo, story, scene, client = app_with_scene(tmp_path, prose=False)
    data = task(client, scene.id, 'brief')
    planner = RoleSettings(provider=ProviderSettings(model='test'), temperature=0.1, context_tokens=131072, max_output_tokens=8192)
    repo.write_role_settings(story.id, {'planner': planner.model_dump()}, repo.get_story(story.id).revision)
    response = save(client, scene.id, 'brief', data['task_fingerprint'], dump(BRIEF))
    assert response.status_code == 409 and 'Завдання застаріло' in response.text
    assert not [v for v in repo.list_versions(story.id) if v.kind == 'brief']


@pytest.mark.req('MCP-BRIDGE')
def test_same_fingerprint_twice_is_rejected(tmp_path):
    """MCP-BRIDGE-S44, review focus 4."""
    app, repo, story, scene, client = app_with_scene(tmp_path)
    data = task(client, scene.id, 'memory')
    assert save(client, scene.id, 'memory', data['task_fingerprint'], dump(MEMORY)).status_code == 200
    again = save(client, scene.id, 'memory', data['task_fingerprint'], dump(MEMORY))
    assert again.status_code == 409, again.text
    assert len([v for v in repo.list_versions(story.id) if v.kind == 'memory']) == 1


@pytest.mark.req('MCP-BRIDGE')
def test_memory_reuse_approval_is_required(tmp_path):
    """MCP-BRIDGE-S45: the previous scene's prose changed after its memory; the author confirms reuse in Obscura."""
    app, repo, story, first, client = app_with_scene(tmp_path)
    data = task(client, first.id, 'memory')
    assert save(client, first.id, 'memory', data['task_fingerprint'], dump(MEMORY)).status_code == 200
    second = repo.create_scene(story.id, SceneCreate(title='Ранок', beats='Світанок.', character_ids=['marta']))
    prose = repo.save_version(story.id, second.id, 'manual', 'До світанку Марта полагодила механізм.', [])
    repo.set_head(second.id, 'prose', prose.id, repo.get_scene(second.id).revision)
    edited = client.post(f'/api/scenes/{first.id}/prose', json={'text': PROSE + '\n\nВітер ущух.', 'expected_revision': repo.get_scene(first.id).revision})
    assert edited.status_code == 200, edited.text
    response = client.get(f'/api/scenes/{second.id}/chat-task/memory')
    assert response.status_code == 409, response.text
    assert 'потребує вашого підтвердження в Obscura' in response.json()['detail_original']


@pytest.mark.req('MCP-BRIDGE')
def test_missing_previous_stage_is_400(tmp_path):
    """Review focus 5."""
    app, repo, story, scene, client = app_with_scene(tmp_path, prose=False)
    for stage in ('memory', 'edit'):
        response = client.get(f'/api/scenes/{scene.id}/chat-task/{stage}')
        assert response.status_code == 400 and 'Спершу' in response.json()['detail_original'], response.text


@pytest.mark.req('MCP-BRIDGE')
def test_no_provider_call_and_no_token_observation(tmp_path, monkeypatch):
    from storygen.application.chat_stages import ExternalTextGateway
    import storygen.token_budget.service as budget
    calls = []
    monkeypatch.setattr(budget, 'record_usage', lambda *args, **kwargs: calls.append(args))
    monkeypatch.setattr('storygen.providers.client.ProviderClient', None, raising=False)
    app, repo, story, scene, client = app_with_scene(tmp_path)
    data = task(client, scene.id, 'memory')
    assert save(client, scene.id, 'memory', data['task_fingerprint'], dump(MEMORY)).status_code == 200
    assert calls == [] and not hasattr(ExternalTextGateway('x'), 'bind_accounting')
    attempt = [a for a in repo.list_attempts(story.id) if a.stage == 'memory'][-1]
    assert attempt.context['external_origin']['client'] == 'claude-ai' and 'accounting' not in attempt.context


# LOCATION-ENTRIES (design §4.1): the stage `place_setting` from the chat, in the modes «чат» and «Пишу сам».
PARQUET = '{"entries":[{"place":"l2","aspect":"floor","text":"світлий паркет","quote":"світлий паркет","same_as":null}]}'
BRIDGE = {'X-Obscura-Client': 'mcp'}


def place_app(tmp_path):
    """The location book of the stage tests («Ранок» in Дім / Вітальня with prose, «Ліс» in Дім / Кухня, «Сад» in Ліс),
    served by the app; only the app's repository is used after it starts."""
    from tests.storage.test_location_setting_store import book
    book(tmp_path / 'data')
    app = create_app(AppSettings(data_dir=tmp_path / 'data', env_file=tmp_path / 'absent.env'))
    repo = app.state.repo
    (story,) = repo.list_stories()
    living, kitchen, garden = sorted(repo.list_scenes(story.id), key=lambda s: s.position)
    return app, repo, story, living, kitchen, TestClient(app, base_url='http://127.0.0.1:8765')


def living_rows(repo, story):
    from tests.generation.test_location_context import lid
    from tests.storage.test_location_setting_store import rows
    return rows(repo, story, lid(story, 'Дім', 'Вітальня'))


def place_result(added=0, conflicts=0, dependent=(), revision=None):
    return {'state': 'completed', 'revision': revision, 'added': added, 'repeats': 0, 'conflicts': conflicts, 'dropped': 0,
            'over_cap': 0, 'stale': False, 'dependent_scene_ids': list(dependent), 'warnings': []}


@pytest.mark.req('LOCATION-ENTRIES')
def test_place_setting_task_matches_pipeline_context(tmp_path):
    app, repo, story, living, kitchen, client = place_app(tmp_path)
    from storygen.application.chat_stages import chat_role_settings
    data = task(client, living.id, 'place_setting', max_chars=1000)
    bundle = build_context(repo, living.id, 'place_setting', chat_role_settings(repo, story.id, 'place_setting'))
    assert data['material'] == bundle.user_text and data['instructions'] == bundle.system_text
    assert bundle.user_text.startswith('МІСЦЯ (місця сцени: Дім / Вітальня):\nl1: Дім\nl2: Дім / Вітальня\n')
    assert (data['stage'], data['result_format'], data['revision'], data['next_offset']) == ('place_setting', 'json', living.revision, None)
    assert data['content_sha256'] == hashlib.sha256(bundle.user_text.encode('utf-8')).hexdigest()


@pytest.mark.req('LOCATION-ENTRIES')
def test_place_setting_uses_the_memory_role(tmp_path):
    from storygen.application.chat_stages import chat_role_settings
    from storygen.authoring.blueprints import save_role_settings
    app, repo, story, living, kitchen, client = place_app(tmp_path)
    role = RoleSettings(provider=ProviderSettings(provider='openrouter', model='memory/model'), context_tokens=65536,
                        max_output_tokens=16000)
    save_role_settings(repo, story.id, 'memory', role, repo.get_story(story.id).revision)
    assert chat_role_settings(repo, story.id, 'place_setting').provider.model == 'memory/model'


@pytest.mark.req('LOCATION-ENTRIES')
def test_place_setting_result_applies_entries(tmp_path):
    app, repo, story, living, kitchen, client = place_app(tmp_path)
    from storygen.storage.location_setting import setting_key
    data = task(client, living.id, 'place_setting')
    versions = [v.id for v in repo.list_versions(story.id, living.id)]
    revision = repo.get_story(story.id).revision
    response = save(client, living.id, 'place_setting', data['task_fingerprint'], PARQUET)
    assert response.status_code == 200, response.text
    assert response.json() == place_result(added=1, revision=living.revision)
    assert living_rows(repo, story) == [('floor', 'світлий паркет', 'memory', 'from_scene', living.id, [(living.id, 'світлий паркет')])]
    assert repo.get_story(story.id).revision == revision + 1
    assert [v.id for v in repo.list_versions(story.id, living.id)] == versions
    assert repo.get_scene(living.id).place_setting_key == setting_key(living)


def bare_scene(repo, story):
    """A scene with prose and no places."""
    from tests.storage.test_location_setting_store import PROSE as ROOM
    scene = repo.create_scene(story.id, SceneCreate(title='Ніде', beats='Хто бере участь: Юлія', character_ids=['j']))
    prose = repo.save_version(story.id, scene.id, 'manual', ROOM, [])
    repo.set_head(scene.id, 'prose', prose.id, repo.get_scene(scene.id).revision)
    return scene.id


def applied_living(repo, story, client):
    """«Ранок» after the chat saved its setting: the key holds."""
    (living,) = [s for s in repo.list_scenes(story.id) if s.title == 'Ранок']
    data = task(client, living.id, 'place_setting')
    assert save(client, living.id, 'place_setting', data['task_fingerprint'], PARQUET).status_code == 200
    return living.id


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('prepare, reason, message', [
    (lambda repo, story, client: bare_scene(repo, story), 'no_places', 'Сцена не має місць: обстановку місць записувати нічого'),
    (lambda repo, story, client: [s for s in repo.list_scenes(story.id) if s.title == 'Ліс'][0].id, 'no_prose',
     'Спершу затвердіть прозу: обстановку місць пишуть із прози сцени'),
    (applied_living, 'unchanged', 'Обстановку місць уже записано для поточної прози й місць сцени')],
    ids=['no_places', 'no_prose', 'unchanged'])
def test_place_setting_skipped_scene_has_no_task(tmp_path, prepare, reason, message):
    app, repo, story, living, kitchen, client = place_app(tmp_path)
    scene_id = prepare(repo, story, client)
    before = living_rows(repo, story)
    revision = repo.get_story(story.id).revision
    assert task(client, scene_id, 'place_setting') == {'scene_id': scene_id, 'stage': 'place_setting', 'skipped': reason,
                                                        'message': message}
    response = save(client, scene_id, 'place_setting', 'a' * 64, PARQUET)
    assert response.status_code == 409 and response.json()['detail_original'] == STALE, response.text
    assert living_rows(repo, story) == before and repo.get_story(story.id).revision == revision


STALE = 'Завдання застаріло — візьміть його знову (get_stage_task)'


@pytest.mark.req('LOCATION-ENTRIES')
def test_place_setting_task_of_a_scene_that_lost_its_places_clears_its_traces(tmp_path):
    """Controller ruling 1: the GET clears a keyed scene that now skips with `no_places`, as the worker does."""
    app, repo, story, living, kitchen, client = place_app(tmp_path)
    applied_living(repo, story, client)
    repo.update_scene_plan(living.id, 'Хто бере участь: Юлія\nЮлія чекає.', repo.get_scene(living.id).revision)
    revision = repo.get_story(story.id).revision
    skipped = {'scene_id': living.id, 'stage': 'place_setting', 'skipped': 'no_places',
               'message': 'Сцена не має місць: обстановку місць записувати нічого'}
    assert task(client, living.id, 'place_setting') == skipped
    assert living_rows(repo, story) == [] and repo.get_scene(living.id).place_setting_key is None
    assert repo.get_story(story.id).revision == revision + 1
    assert task(client, living.id, 'place_setting') == skipped
    assert repo.get_story(story.id).revision == revision + 1


@pytest.mark.req('LOCATION-ENTRIES')
def test_place_setting_stale_result_is_409(tmp_path):
    """Review focus: the author edited the scene's prose while the chat was answering; the cards stay."""
    app, repo, story, living, kitchen, client = place_app(tmp_path)
    from tests.storage.test_location_setting_store import new_prose_head
    data = task(client, living.id, 'place_setting')
    new_prose_head(repo, living)
    revision = repo.get_story(story.id).revision
    response = save(client, living.id, 'place_setting', data['task_fingerprint'], PARQUET)
    assert response.status_code == 409 and response.json()['detail_original'] == STALE, response.text
    assert living_rows(repo, story) == [] and repo.get_story(story.id).revision == revision


@pytest.mark.req('LOCATION-ENTRIES')
def test_place_setting_prose_changed_during_the_answer_is_409(tmp_path, monkeypatch):
    """Controller ruling 2: the key moved between the fingerprint check and the apply; `stale` from apply is 409."""
    import storygen.application.chat_stages as chat_stages
    from tests.storage.test_location_setting_store import new_prose_head
    app, repo, story, living, kitchen, client = place_app(tmp_path)

    moved = []

    class Moving(chat_stages.ExternalTextGateway):
        def stream(self, context, cancel):
            new_prose_head(repo, living)
            moved.append(repo.get_story(story.id).revision)
            yield from super().stream(context, cancel)
    monkeypatch.setattr(chat_stages, 'ExternalTextGateway', Moving)
    data = task(client, living.id, 'place_setting')
    response = save(client, living.id, 'place_setting', data['task_fingerprint'], PARQUET)
    assert response.status_code == 409 and response.json()['detail_original'] == STALE, response.text
    assert living_rows(repo, story) == [] and moved == [repo.get_story(story.id).revision]
    assert repo.get_scene(living.id).place_setting_key is None


@pytest.mark.req('LOCATION-ENTRIES')
def test_place_setting_scene_turned_flashback_during_the_answer_is_409(tmp_path, monkeypatch):
    """Cross-review: the scene became a flashback between the skip check and the apply; `stale` from apply is 409."""
    import storygen.application.chat_stages as chat_stages
    from tests.storage.test_location_setting_store import turn_flashback
    app, repo, story, living, kitchen, client = place_app(tmp_path)

    class Turning(chat_stages.ExternalTextGateway):
        def stream(self, context, cancel):
            turn_flashback(repo, story, living)
            yield from super().stream(context, cancel)
    monkeypatch.setattr(chat_stages, 'ExternalTextGateway', Turning)
    data = task(client, living.id, 'place_setting')
    revision = repo.get_story(story.id).revision
    response = save(client, living.id, 'place_setting', data['task_fingerprint'], PARQUET)
    assert (response.status_code, response.json()['detail_original']) == (409, STALE), response.text
    assert (living_rows(repo, story), repo.get_story(story.id).revision, repo.get_scene(living.id).place_setting_key) == (
        [], revision, None)


@pytest.mark.req('LOCATION-ENTRIES')
def test_place_setting_schema_error_is_422_with_violations(tmp_path):
    app, repo, story, living, kitchen, client = place_app(tmp_path)
    data = task(client, living.id, 'place_setting')
    response = save(client, living.id, 'place_setting', data['task_fingerprint'], '{"entries": 5}')
    assert response.status_code == 422, response.text
    assert response.json() == {'detail': 'Відповідь етапу обстановки не відповідає схемі',
                               'violations': ['Відповідь етапу обстановки не відповідає схемі'], 'warnings': []}
    assert living_rows(repo, story) == [] and repo.get_scene(living.id).place_setting_key is None


def switch_mode(client, repo, story, mode):
    response = client.put(f'/api/stories/{story.id}/writing-mode',
                          json={'writing_mode': mode, 'expected_revision': repo.get_story(story.id).revision})
    assert response.status_code == 200, response.text


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('mode', ['chat', 'author'])
def test_place_setting_modes(tmp_path, mode):
    app, repo, story, living, kitchen, client = place_app(tmp_path)
    switch_mode(client, repo, story, mode)
    bridge = TestClient(app, base_url='http://127.0.0.1:8765', headers=BRIDGE)
    data = bridge.get(f'/api/scenes/{living.id}/chat-task/place_setting')
    assert data.status_code == 200, data.text
    response = bridge.post(f'/api/scenes/{living.id}/chat-result/place_setting',
                           json={'task_fingerprint': data.json()['task_fingerprint'], 'text': PARQUET, 'external_origin': ORIGIN})
    assert response.status_code == 200, response.text
    assert response.json() == place_result(added=1, revision=living.revision)


@pytest.mark.req('LOCATION-ENTRIES')
def test_place_setting_is_refused_in_obscura_mode(tmp_path):
    """The mode guard comes before the clear of ruling 1: a keyed scene that lost its places keeps its traces."""
    from storygen.storage.location_setting import setting_key
    app, repo, story, living, kitchen, client = place_app(tmp_path)
    applied_living(repo, story, client)
    switch_mode(client, repo, story, 'obscura')
    repo.update_scene_plan(living.id, 'Хто бере участь: Юлія\nЮлія чекає.', repo.get_scene(living.id).revision)
    rows, revision = living_rows(repo, story), repo.get_story(story.id).revision
    bridge = TestClient(app, base_url='http://127.0.0.1:8765', headers=BRIDGE)
    refused = bridge.get(f'/api/scenes/{living.id}/chat-task/place_setting')
    assert refused.status_code == 409 and refused.json()['detail_original'] == 'Твір у режимі «пише Obscura»: запустіть етап через start_run'
    refused = bridge.post(f'/api/scenes/{living.id}/chat-result/place_setting',
                          json={'task_fingerprint': 'a' * 64, 'text': PARQUET, 'external_origin': ORIGIN})
    assert refused.status_code == 409 and refused.json()['detail_original'] == 'Твір у режимі «пише Obscura»: запустіть етап через start_run'
    assert rows == [('floor', 'світлий паркет', 'memory', 'from_scene', living.id, [(living.id, 'світлий паркет')])]
    assert living_rows(repo, story) == rows and repo.get_story(story.id).revision == revision
    assert repo.get_scene(living.id).place_setting_key == setting_key(living)
