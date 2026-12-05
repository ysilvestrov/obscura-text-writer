"""ONBOARDING-ROUTE (spec 2026-12-05 §2): the default route new stories receive; never holds a key, only the preset it names."""
import logging
from decimal import Decimal, InvalidOperation
from typing import Literal

from pydantic import Field, model_validator

from ..domain import DomainModel, RevisionConflict
from ..storage.onboarding_store import ROUTE_CHANGED  # noqa: F401 (re-exported for the web layer)

logger = logging.getLogger(__name__)


def _usd(value: str) -> Decimal:
    try:
        amount = Decimal(value)
    except InvalidOperation:
        raise ValueError('Ліміт має бути сумою в доларах') from None
    if not amount.is_finite() or amount <= 0:
        raise ValueError('Ліміт має бути додатною сумою')
    return amount


class DefaultRoute(DomainModel):
    kind: Literal['openrouter']
    revision: int = Field(ge=0)
    profile_id: str = Field(min_length=1)
    profile_version: int = Field(ge=1)
    budget_limit_usd: str = '5'
    run_limit_usd: str = '1'
    writing_mode: Literal['author', 'obscura'] = 'obscura'
    bundle_id: Literal['cheap', 'balanced', 'best']
    bundle_data_version: int = Field(ge=1)

    @model_validator(mode='after')
    def limits(self):
        if _usd(self.run_limit_usd) > _usd(self.budget_limit_usd):
            raise ValueError('Ліміт запуску не може перевищувати ліміт твору')
        return self


def load_route(repo) -> DefaultRoute | None:
    raw = repo.onboarding('route_get')
    return DefaultRoute.model_validate(raw) if raw else None


def save_route(repo, route: DefaultRoute, expected_revision: int | None) -> DefaultRoute:
    """Write the route if the stored one is still `expected_revision` (None: there is none yet); the revision grows by one."""
    return DefaultRoute.model_validate(repo.onboarding('route_put', route=route.model_dump(), expected_revision=expected_revision))


# --- Applying the route (spec §2): after the story's own commit, in separate transactions; a failure never undoes it. ---

NOT_APPLIED = 'Типові моделі не застосовано: {reason}'
PRESET_MISSING = 'Пресет типової дороги не знайдено'
APPLY_FAILED = 'Не вдалося застосувати типові моделі'


def creation_mode(repo, requested: str | None) -> Literal['chat', 'obscura', 'author']:
    """An explicit mode wins; otherwise the route's mode; without a route the story is written in the chat, as before."""
    if requested is not None:
        return requested
    route = load_route(repo)
    return route.writing_mode if route else 'chat'


def route_failure(repo, story_id: str) -> str | None:
    return repo.onboarding('failure_get', story_id=story_id)


def apply_route(repo, story_id: str) -> str | None:
    """Give the story the route's preset, then its budget where it has none. None: applied, or there is no route."""
    from ..billing.service import set_limit
    from ..role_profiles import apply_profile
    route = load_route(repo)
    if route is None:
        return None
    try:
        apply_profile(repo, story_id, route.profile_id, route.profile_version, repo.get_story(story_id).revision)
        try:
            set_limit(repo, 'story:' + story_id, route.budget_limit_usd, 0, route.run_limit_usd)
        except RevisionConflict:
            pass  # the story already has a budget of its own: the route never lowers or raises it
    except KeyError:
        reason = PRESET_MISSING
    except ValueError as error:
        reason = str(error) or APPLY_FAILED
    except Exception:
        logger.exception('Не вдалося застосувати типову дорогу')
        reason = APPLY_FAILED
    else:
        reason = None
    repo.onboarding('failure_set', story_id=story_id, reason=reason)
    return reason
