"""LITERARY-EDITOR: the sixth role — derived settings, stored catalog limits, presets and policy keys."""
import json
from types import SimpleNamespace

import pytest

from storygen.authoring.blueprints import get_role_settings, save_role_settings, save_shared_provider
from storygen.domain import StoryCreate
from storygen.generation.literary_settings import ModelLimits, literary_role, refresh_model_limits, resolve_literary
from storygen.providers.models import ProviderSettings, RoleSettings, RoleVariant
from storygen.storage.repository import Repository


def writer(**extra):
    return RoleSettings(provider=ProviderSettings(provider='openrouter', model='z/glm'), temperature=0.6, **extra)


def save(repo, story, role, settings):
    return save_role_settings(repo, story.id, role, settings, repo.get_story(story.id).revision)


@pytest.mark.req('LITERARY-EDITOR')
def test_derived_role_takes_the_writer_with_its_own_limits():
    got = resolve_literary({'writer': writer()}, ModelLimits(200_000, 131_072))
    assert (got.provider.model, got.temperature) == ('z/glm', 0.6)
    assert (got.context_tokens, got.max_output_tokens, got.max_input_chars) == (200_000, 32_768, 500_000)


@pytest.mark.req('LITERARY-EDITOR')
def test_unknown_window_falls_back_to_the_writer():
    got = resolve_literary({'writer': writer()}, None)
    assert (got.context_tokens, got.max_output_tokens) == (16_384, 8_192)


@pytest.mark.req('LITERARY-EDITOR')
def test_small_output_cap_and_larger_writer_input_win():
    got = resolve_literary({'writer': writer(max_input_chars=900_000)}, ModelLimits(128_000, 16_000))
    assert (got.max_output_tokens, got.max_input_chars) == (16_000, 900_000)


@pytest.mark.req('LITERARY-EDITOR')
def test_small_local_model_keeps_half_of_its_window_for_input():
    small = RoleSettings(provider=ProviderSettings(model='tiny'), context_tokens=512, max_output_tokens=100)
    assert resolve_literary({'writer': small}).max_output_tokens == 256


@pytest.mark.req('LITERARY-EDITOR')
def test_low_rating_variant_and_custom_prompt_are_not_borrowed():
    source = writer(low_rating_variant=RoleVariant(provider=ProviderSettings(model='low')), prompt_version_id='p')
    got = resolve_literary({'writer': source})
    assert (got.low_rating_variant, got.prompt_version_id) == (None, None)


@pytest.mark.req('LITERARY-EDITOR')
def test_own_row_wins_and_no_writer_means_no_role():
    own = RoleSettings(provider=ProviderSettings(model='own'))
    assert resolve_literary({'writer': writer(), 'literary': own}, ModelLimits(200_000, None)) == own
    assert resolve_literary({'editor': writer()}) is None


def catalog(*rows):
    models = [SimpleNamespace(id=row['id'], model_dump=lambda row=row, **_: row) for row in rows]
    return lambda _settings: SimpleNamespace(models=SimpleNamespace(list=lambda **_: models))


def broken(_settings):
    raise OSError('offline')


@pytest.mark.req('LITERARY-EDITOR')
def test_catalog_limits_are_stored_and_survive_a_failed_read(tmp_path):
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Книга'))
    save(repo, story, 'writer', writer())
    provider = writer().provider
    refresh_model_limits(repo, provider, catalog({'id': 'z/glm', 'context_length': 200_000, 'top_provider': {'max_completion_tokens': 40_000}}))
    assert literary_role(repo, story.id).context_tokens == 200_000
    refresh_model_limits(repo, provider, broken)
    assert literary_role(repo, story.id).context_tokens == 200_000


@pytest.mark.req('LITERARY-EDITOR')
def test_model_absent_from_the_catalog_stores_nothing(tmp_path):
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Книга'))
    save(repo, story, 'writer', writer())
    refresh_model_limits(repo, writer().provider, catalog({'id': 'other', 'context_length': 9_000}))
    assert literary_role(repo, story.id).context_tokens == 16_384


@pytest.mark.req('LITERARY-EDITOR')
def test_shared_provider_writes_the_literary_editor_only_when_it_has_a_row(tmp_path):
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Книга'))
    for role in ('planner', 'writer', 'editor', 'memory'):
        save(repo, story, role, RoleSettings(provider=ProviderSettings(model='old')))
    shared = ProviderSettings(model='shared')
    save_shared_provider(repo, story.id, shared, repo.get_story(story.id).revision)
    assert set(get_role_settings(repo, story.id)) == {'planner', 'writer', 'editor', 'memory'}
    save(repo, story, 'literary', RoleSettings(provider=ProviderSettings(model='own')))
    save_shared_provider(repo, story.id, shared, repo.get_story(story.id).revision)
    assert get_role_settings(repo, story.id)['literary'].provider.model == 'shared'


@pytest.mark.req('ROLE-PROFILES')
@pytest.mark.parametrize('extra', [(), ('auditor',)])
def test_preset_with_the_literary_editor_is_version_4(tmp_path, extra):
    from storygen.role_profiles import apply_profile, capture_profile, export_profile
    from tests.authoring.test_role_profiles import seeded
    repo, source, _ = seeded(tmp_path)
    for role in ('literary', *extra):
        source = save(repo, source, role, RoleSettings(provider=ProviderSettings(model=f'{role}-model')))
    saved = capture_profile(repo, source.id, 'З редактором', source.revision)
    data = json.loads(export_profile(repo, saved['id'], 1))
    assert data['schema_version'] == 4
    assert set(data['roles']) == {'planner', 'writer', 'editor', 'memory', 'literary', *extra}
    target = repo.create_story(StoryCreate(title='Ціль'))
    apply_profile(repo, target.id, saved['id'], 1, target.revision)
    assert get_role_settings(repo, target.id)['literary'].provider.model == 'literary-model'


@pytest.mark.req('ROLE-PROFILES')
def test_older_preset_leaves_the_literary_row_alone(tmp_path):
    from storygen.role_profiles import apply_profile, capture_profile, export_profile
    from tests.authoring.test_role_profiles import seeded
    repo, source, _ = seeded(tmp_path)
    saved = capture_profile(repo, source.id, 'Старий', source.revision)
    assert json.loads(export_profile(repo, saved['id'], 1))['schema_version'] == 1
    target = repo.create_story(StoryCreate(title='Ціль'))
    target = save(repo, target, 'literary', RoleSettings(provider=ProviderSettings(model='kept')))
    apply_profile(repo, target.id, saved['id'], 1, target.revision)
    assert get_role_settings(repo, target.id)['literary'].provider.model == 'kept'


@pytest.mark.req('ROLE-PROFILES')
def test_version_3_preset_with_the_literary_editor_is_rejected(tmp_path):
    from storygen.role_profiles import capture_profile, export_profile, parse_profile
    from tests.authoring.test_role_profiles import seeded
    repo, source, _ = seeded(tmp_path)
    source = save(repo, source, 'literary', RoleSettings(provider=ProviderSettings(model='m')))
    saved = capture_profile(repo, source.id, 'Комплект', source.revision)
    data = json.loads(export_profile(repo, saved['id'], 1))
    with pytest.raises(ValueError):
        parse_profile(json.dumps({**data, 'schema_version': 3}, ensure_ascii=False))


@pytest.mark.req('LITERARY-EDITOR')
def test_settings_api_marks_the_derived_role_and_stores_a_custom_prompt(tmp_path):
    from fastapi.testclient import TestClient
    from storygen.application.settings import AppSettings
    from storygen.web.app import create_app
    with TestClient(create_app(AppSettings(data_dir=tmp_path)), base_url='http://127.0.0.1:8765') as client:
        story = client.post('/api/stories', json={'title': 'Книга'}).json()
        url = f"/api/stories/{story['id']}/settings"
        put = lambda role, **extra: client.put(url, json={'expected_revision': client.get(url).json()['story']['revision'], 'role': role,
                                                          'settings': {'provider': {'provider': 'local', 'model': role}}, **extra})
        assert put('writer').status_code == 200
        shown = client.get(url).json()
        assert (shown['roles']['literary']['derived'], shown['roles']['literary']['provider']['model']) == (True, 'writer')
        assert shown['prompt_contracts']['literary'] == {'stage': 'literary', 'mode': 'json', 'schema_version': 1}
        assert put('literary', prompt_text='Власна вказівка.').status_code == 200
        saved = client.get(url).json()
        assert saved['prompts']['literary'] == 'Власна вказівка.'
        assert 'derived' not in saved['roles']['literary']


@pytest.mark.req('LITERARY-EDITOR')
def test_policy_texts_are_in_both_catalogs():
    from storygen.providers.policy import CONSENT_REQUIRED
    from storygen.web.localization import translate
    assert translate('policy.block.consent.literary', 'uk', p0='m', p1='2/0/0') == CONSENT_REQUIRED.format(
        model='m', rating='2/0/0', role='Літературний редактор')
    for kind in ('consent', 'refusal'):
        assert '“Literary editor”' in translate(f'policy.block.{kind}.literary', 'en', p0='m', p1='1', p2='2')
