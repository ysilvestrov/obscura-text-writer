"""ONBOARDING-WIZARD (spec 2026-12-05 §6, step 5): the MODEL-003 consent the wizard shows for all four models of the route
preset at once, so the first writing run does not stop on it."""
from ..providers.models import RoleSettings
from ..providers.policy import endpoint, needs_consent
from .route import BASE_ROLES, _preset_roles, readable_route

NO_ROUTE = 'Типову дорогу ще не збережено'


def _providers(repo):
    route = readable_route(repo)
    if route is None:
        return None
    roles = _preset_roles(repo, route)
    return [(name, RoleSettings.model_validate(roles[name]).provider) for name in BASE_ROLES if name in roles]


def _args(name, provider):
    return dict(role=name, provider=provider.provider, base_url=endpoint(provider), model=provider.model)


def consent_missing(repo, story) -> list[str]:
    """Roles of the route preset that still need consent for the story's rating; [] without a route or for 0/0/0."""
    providers = _providers(repo)
    rating = story.content_rating
    if not providers or rating is None:
        return []
    axes = (rating.sexual, rating.violence, rating.themes)
    return [name for name, provider in providers
            if needs_consent(provider, None, axes) and repo.model_policy('get_consent', **_args(name, provider)) is None]


def grant_route_consent(repo) -> list[str]:
    """Record consent for every role of the route preset; returns the roles."""
    providers = _providers(repo)
    if providers is None:
        raise ValueError(NO_ROUTE)
    for name, provider in providers:
        repo.model_policy('set_consent', **_args(name, provider))
    return [name for name, _ in providers]
