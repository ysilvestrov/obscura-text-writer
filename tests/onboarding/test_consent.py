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
