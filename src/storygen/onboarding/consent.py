"""ONBOARDING-WIZARD (spec 2026-12-05 §6, step 5): the MODEL-003 consent the wizard shows for all four models of the route
preset at once, so the first writing run does not stop on it."""
from ..providers.models import RoleSettings
from ..authoring.blueprints import get_role_settings
from ..providers.policy import endpoint, needs_consent, request_rating
from .route import BASE_ROLES, PRESET_MISSING, _preset_roles, is_claude, readable_route

NO_ROUTE = 'Типову дорогу ще не збережено'


def _preset(repo) -> dict | None:
    route = readable_route(repo)
    if route is None or is_claude(route):
        return None
    try:
        roles = _preset_roles(repo, route)
    except (KeyError, ValueError):  # a preset that is gone or not JSON asks no consent and never breaks /welcome
        return None
    return {name: RoleSettings.model_validate(roles[name]).provider for name in BASE_ROLES if name in roles}


def _story_roles(repo, story) -> dict:
    return {name: role.provider for name, role in get_role_settings(repo, story.id).items() if name in BASE_ROLES}


def _args(name, provider):
    return dict(role=name, provider=provider.provider, base_url=endpoint(provider), model=provider.model)


def consent_missing(repo, story, scene_ids=()) -> list[str]:
    """Roles that still need consent, as the run checks them (final review I-2): the story's own role, or the route
    preset's where the story has none, over `request_rating` of the story and `scene_ids`; [] for 0/0/0."""
    if is_claude(readable_route(repo)):  # ONBOARDING-ROUTE-S06: on the Claude route Obscura calls no model
        return []
    providers = {**(_preset(repo) or {}), **_story_roles(repo, story)}
    if not providers or story.content_rating is None:  # an unrated story is refused before any consent
        return []
    axes = request_rating(repo.context_view(story.id), story, scene_ids)
    return [name for name in BASE_ROLES if name in providers
            and needs_consent(providers[name], None, axes)
            and repo.model_policy('get_consent', **_args(name, providers[name])) is None]


def consent_models(repo, story, roles) -> list[dict]:
    """The model behind each of `roles` for the consent block: the story's own role, else the route preset's."""
    if is_claude(readable_route(repo)):
        return []
    providers = {**(_preset(repo) or {}), **_story_roles(repo, story)}
    return [{'role': name, 'model': providers[name].model} for name in roles if name in providers]


def grant_route_consent(repo, story=None) -> list[str]:
    """Record consent for every role of the route preset and, with `story`, for that story's own roles (final review
    I-2); returns the roles."""
    preset = _preset(repo)
    if preset is None:
        raise ValueError(PRESET_MISSING if readable_route(repo) is not None else NO_ROUTE)
    providers = list(preset.items()) + (list(_story_roles(repo, story).items()) if story is not None else [])
    for name, provider in providers:
        repo.model_policy('set_consent', **_args(name, provider))
    return [name for name in BASE_ROLES if name in dict(providers)]
