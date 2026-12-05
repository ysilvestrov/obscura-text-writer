"""ONBOARDING-WIZARD (spec 2026-12-05 §6, step 5): MODEL-003 consent for all four bundle models in one step."""
from storygen.domain import ContentRating, StoryCreate
from storygen.onboarding.consent import consent_missing, grant_route_consent
from storygen.onboarding.route import _preset_roles, load_route
from storygen.providers.models import RoleSettings
from storygen.providers.policy import endpoint
from tests.onboarding.test_route_apply import client, with_route  # noqa: F401 (fixture)

ROLES = ['planner', 'writer', 'editor', 'memory']


def rated(repo, sexual=0, violence=0, themes=0):
    story = repo.create_story(StoryCreate(title='Маяк'))
    return repo.update_story_rating(story.id, ContentRating(sexual=sexual, violence=violence, themes=themes), story.revision)


def test_zero_rating_needs_none(client):
    with_route(client)
    assert consent_missing(client.app.state.repo, rated(client.app.state.repo)) == []


def test_any_axis_needs_all_four(client):
    with_route(client)
    assert consent_missing(client.app.state.repo, rated(client.app.state.repo, violence=1)) == ROLES


def test_no_route_needs_none(client):
    assert consent_missing(client.app.state.repo, rated(client.app.state.repo, sexual=1)) == []


def test_grant_then_none(client):
    with_route(client)
    repo = client.app.state.repo
    answer = client.post('/api/onboarding/consent')
    assert answer.status_code == 200 and answer.json() == {'roles': ROLES}
    assert consent_missing(repo, rated(repo, themes=2)) == []
    for name, settings in _preset_roles(repo, load_route(repo)).items():
        provider = RoleSettings.model_validate(settings).provider
        assert repo.model_policy('get_consent', role=name, provider=provider.provider, base_url=endpoint(provider),
                                 model=provider.model) is not None, name


def test_grant_function_returns_roles(client):
    with_route(client)
    assert grant_route_consent(client.app.state.repo) == ROLES


def test_no_route_400(client):
    answer = client.post('/api/onboarding/consent')
    assert answer.status_code == 400 and answer.json()['detail'].endswith('Типову дорогу ще не збережено')


def own_memory(repo, story, model='synthetic/other-memory'):
    from storygen.authoring.blueprints import save_role_settings
    from storygen.providers.models import ProviderSettings
    settings = RoleSettings(provider=ProviderSettings(provider='openrouter', model=model, key_env='OPENROUTER_API_KEY'))
    return save_role_settings(repo, story.id, 'memory', settings, repo.get_story(story.id).revision)


def test_story_roles_checked(client):
    """Final review I-2: the run checks the story's own roles, so the wizard does too (a role differing from the preset)."""
    with_route(client)
    repo = client.app.state.repo
    grant_route_consent(repo)
    story = own_memory(repo, rated(repo, violence=1))
    assert consent_missing(repo, story) == ['memory']


def test_scene_rating_counts(client):
    """Final review I-2: a scene rated above the story raises the rating the run checks (request_rating)."""
    from storygen.domain import SceneCreate
    with_route(client)
    repo = client.app.state.repo
    story = rated(repo)
    scene = repo.create_scene(story.id, SceneCreate(title='Шторм'))
    repo.update_scene_rating(scene.id, ContentRating(sexual=0, violence=2, themes=0), scene.revision)
    assert consent_missing(repo, story) == []
    assert consent_missing(repo, story, [scene.id]) == ROLES


def test_grant_covers_wizard_story(client):
    """Final review I-2: the consent step also records the wizard book's own models."""
    with_route(client)
    repo = client.app.state.repo
    story = own_memory(repo, rated(repo, violence=1))
    record = client.get('/api/onboarding/state').json()['record']
    assert client.put('/api/onboarding/state', json={'expected_revision': record['revision'], 'story_id': story.id}).status_code == 200
    assert client.post('/api/onboarding/consent').status_code == 200
    assert consent_missing(repo, repo.get_story(story.id)) == []


def test_consent_models_named(client):
    """ONBOARDING-WIZARD step 5: the consent block names each model, the story's own where it has one."""
    from storygen.onboarding.consent import consent_models
    with_route(client)
    repo = client.app.state.repo
    story = own_memory(repo, rated(repo, violence=1))
    models = consent_models(repo, story, ['writer', 'memory'])
    preset = RoleSettings.model_validate(_preset_roles(repo, load_route(repo))['writer']).provider.model
    assert models == [{'role': 'writer', 'model': preset}, {'role': 'memory', 'model': 'synthetic/other-memory'}]
