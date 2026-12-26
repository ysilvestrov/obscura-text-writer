"""ONBOARDING-ROUTE (spec 2026-12-05 §2): the default route new stories receive; never holds a key, only the preset it names."""
import json
import logging
import re
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field, TypeAdapter, model_validator

from .. import build_edition
from ..domain import DomainModel, RevisionConflict
from ..storage.onboarding_store import ROUTE_CHANGED  # noqa: F401 (re-exported for the web layer)

logger = logging.getLogger(__name__)


def _usd(value: str) -> Decimal:
    """A plain ASCII amount the billing policy can store (final review I-2: never a route that fails every story)."""
    from ..billing.models import money
    if not isinstance(value, str) or not re.fullmatch(r'[0-9]{1,10}(\.[0-9]{1,9})?', value):
        raise ValueError('Ліміт має бути сумою в доларах, наприклад 5 або 0.5')
    money(value)
    amount = Decimal(value)
    if amount <= 0:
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


ChatKind = Literal['claude_chat', 'codex_chat']
RouteKind = Literal['openrouter', 'claude_chat', 'codex_chat']
CODEX_UNAVAILABLE = 'Дорога Codex недоступна в цьому виданні Obscura'


class ChatRoute(DomainModel):
    """The chat does the model work. A new story gets only the writing mode."""
    kind: ChatKind
    revision: int = Field(ge=0)
    writing_mode: Literal['chat', 'author'] = 'chat'


class ClaudeChatRoute(ChatRoute):
    kind: Literal['claude_chat']


class CodexChatRoute(ChatRoute):
    kind: Literal['codex_chat']


SavedRoute = DefaultRoute | ClaudeChatRoute | CodexChatRoute
RouteRecord = Annotated[SavedRoute, Field(discriminator='kind')]
_ROUTE = TypeAdapter(RouteRecord)
CLAUDE_NO_APPLY_ALL = 'На дорозі Claude моделі Obscura не застосовуються до творів'


def parse_route(raw: dict) -> SavedRoute:
    return _ROUTE.validate_python(raw)


def is_chat_route(route) -> bool:
    return isinstance(route, ChatRoute)


def require_codex_onboarding() -> None:
    if not build_edition.current().codex_onboarding:
        raise RevisionConflict(CODEX_UNAVAILABLE)


def load_route(repo) -> SavedRoute | None:
    raw = repo.onboarding('route_get')
    return parse_route(raw) if raw else None


def save_route(repo, route: SavedRoute, expected_revision: int | None) -> SavedRoute:
    """Write the route if the stored one is still `expected_revision` (None: there is none yet); the revision grows by one."""
    return parse_route(repo.onboarding('route_put', route=route.model_dump(), expected_revision=expected_revision))


# --- Applying the route (spec §2): after the story's own commit, in separate transactions; a failure never undoes it. ---

NOT_APPLIED = 'Типові моделі не застосовано: {reason}'
PRESET_MISSING = 'Пресет типової дороги не знайдено'
APPLY_FAILED = 'Не вдалося застосувати типові моделі'
PRESET_DAMAGED = 'Пресет комплекту пошкоджено'  # a stored preset that is not JSON: the parser's text is not for people


def readable_route(repo) -> SavedRoute | None:
    """The route for creating stories: a record this version cannot read (a newer kind, damage) counts as no route, so it
    never blocks or duplicates a new story (final review, re-graded)."""
    try:
        return load_route(repo)
    except ValueError:
        logger.warning('Типову дорогу не прочитано; нові твори створюються без неї')
        return None


def creation_mode(repo, requested: str | None) -> Literal['chat', 'obscura', 'author']:
    """An explicit mode wins; otherwise the route's mode; without a route the story is written in the chat, as before."""
    if requested is not None:
        return requested
    route = readable_route(repo)
    if isinstance(route, CodexChatRoute) and not build_edition.current().codex_onboarding:
        return 'chat'
    return route.writing_mode if route else 'chat'


def route_failure(repo, story_id: str) -> str | None:
    """The kept reason, unless the author has since given the story roles of their own (final review I-2)."""
    if is_chat_route(readable_route(repo)):  # the Claude route applies nothing, so an old marker has no «apply again» here
        return None
    reason = repo.onboarding('failure_get', story_id=story_id)
    if reason is not None and own_roles(repo, story_id):
        repo.onboarding('failure_set', story_id=story_id, reason=None)
        return None
    return reason


def _preset_roles(repo, route: DefaultRoute) -> dict:
    document = repo.role_profiles('read', profile_id=route.profile_id, version=route.profile_version)['document']
    return {name: role['settings'] for name, role in document['roles'].items() if name in BASE_ROLES}


def own_roles(repo, story_id: str) -> bool:
    """The story has base roles that are not the route's preset (set by the author, or the preset is gone)."""
    roles = _base(repo.read_role_settings(story_id))
    if not roles:
        return False
    route = readable_route(repo)
    if route is None or is_chat_route(route):  # no preset to compare with: any base role is the author's own
        return True
    try:
        return roles != _preset_roles(repo, route)
    except (KeyError, ValueError):  # a preset that is gone or not JSON: the story's roles are its own
        return True


def apply_route(repo, story_id: str) -> str | None:
    """Give the story the route's preset, then its budget where it has none. None: applied, or there is no route."""
    from ..billing.service import set_limit
    from ..role_profiles import apply_profile
    route = readable_route(repo)
    if route is None or is_chat_route(route):  # the Claude route sets only the mode, which `creation_mode` already gave
        return None
    try:
        # A story that already carries the preset (a retry after a failed budget write) keeps its roles as they are.
        if _base(repo.read_role_settings(story_id)) != _preset_roles(repo, route):
            apply_profile(repo, story_id, route.profile_id, route.profile_version, repo.get_story(story_id).revision)
        try:
            set_limit(repo, 'story:' + story_id, route.budget_limit_usd, 0, route.run_limit_usd)
        except RevisionConflict:
            pass  # the story already has a budget of its own: the route never lowers or raises it
    except KeyError:
        reason = PRESET_MISSING
    except json.JSONDecodeError:
        reason = PRESET_DAMAGED
    except ValueError as error:
        reason = str(error) or APPLY_FAILED
    except Exception:
        logger.exception('Не вдалося застосувати типову дорогу')
        reason = APPLY_FAILED
    else:
        reason = None
    repo.onboarding('failure_set', story_id=story_id, reason=reason)
    return reason


# --- «Застосувати до всіх творів» (spec §2): only stories with no roles or with an untouched built-in bundle. ---

BASE_ROLES = ('planner', 'writer', 'editor', 'memory')
MANUAL = 'змінено вручну, пропущено'
CURRENT = 'вже має моделі цього комплекту'
STALE_PREVIEW = 'Твори змінилися після перегляду; перегляньте ще раз'
BUILT_IN_MARK = '(вбудований, дані '


def _base(roles: dict) -> dict:
    return {name: roles[name] for name in BASE_ROLES if name in roles}


def _built_in_role_sets(repo) -> list[dict]:
    """The base roles of every version of every built-in bundle preset: what an untouched story still carries."""
    sets = []
    for item in repo.role_profiles('list'):
        if item['name'].startswith('OpenRouter — ') and BUILT_IN_MARK in item['name']:
            document = repo.role_profiles('read', profile_id=item['id'], version=item['version'])['document']
            sets.append({name: role['settings'] for name, role in document['roles'].items() if name in BASE_ROLES})
    return sets


def _read_only(repo, story) -> str | None:
    """The guard middleware's answer for this book (BUILD-EDITION-001-S08): an edition without long prose opens a book
    with parts or arcs, or a series book, for reading only, unless the trial covers it."""
    from .. import build_edition
    if build_edition.current().long_prose or (story.book_structure is None and story.series_id is None):
        return None
    from ..book import guard
    from ..book.structure import structure_kind
    from ..storage.book_structure import structured_story
    found = structured_story(repo, story_id=story.id)
    if not found or guard.long_prose_for(repo, found[0]):
        return None
    if found[0].series_id:
        return guard.READ_ONLY_SERIES
    return guard.READ_ONLY if structure_kind(*found) == 'structured' else None


def _token(route: DefaultRoute, stories: list) -> str:
    import hashlib
    pairs = ','.join(sorted(f'{story.id}:{story.revision}' for story in stories))
    return hashlib.sha256(f'{route.revision}|{pairs}'.encode()).hexdigest()


def _plan(repo):
    from ..role_profiles import preview_profile
    from ..storage.settings_store import read_library_role_settings
    route = load_route(repo)
    if route is None:
        raise ValueError('Типову дорогу ще не збережено')
    if is_chat_route(route):
        raise ValueError(CLAUDE_NO_APPLY_ALL if isinstance(route, ClaudeChatRoute) else
                         'На дорозі Codex моделі Obscura не застосовуються до творів')
    try:
        current = _preset_roles(repo, route)
        built_in = _built_in_role_sets(repo)
    except json.JSONDecodeError:
        raise ValueError(PRESET_DAMAGED) from None
    except KeyError:
        raise ValueError(PRESET_MISSING) from None
    apply, skipped, checked = [], [], False
    stories = repo.list_stories()
    locked = {story.id: _read_only(repo, story) for story in stories}
    settings = read_library_role_settings(repo, [story.id for story in stories if not locked[story.id]])
    for story in stories:
        if locked[story.id]:
            skipped.append({'story_id': story.id, 'title': story.title, 'reason': locked[story.id]})
            continue
        roles = _base(settings[story.id])
        if roles == current:
            skipped.append({'story_id': story.id, 'title': story.title, 'reason': CURRENT})
            continue
        if roles and roles not in built_in:
            skipped.append({'story_id': story.id, 'title': story.title, 'reason': MANUAL})
            continue
        try:
            if not checked:  # a refusal comes from the preset, not from the story: one passed check holds for the rest
                preview_profile(repo, story.id, route.profile_id, route.profile_version, story.revision)
                checked = True
        except (KeyError, ValueError) as error:
            skipped.append({'story_id': story.id, 'title': story.title,
                            'reason': PRESET_MISSING if isinstance(error, KeyError) else PRESET_DAMAGED
                            if isinstance(error, json.JSONDecodeError) else str(error)})
            continue
        apply.append(story)
    return route, apply, skipped


def apply_all_preview(repo) -> dict:
    route, apply, skipped = _plan(repo)
    return {'apply': [story.id for story in apply], 'skipped': skipped, 'revision_token': _token(route, apply)}


def apply_all(repo, revision_token: str) -> dict:
    """Apply the route to the previewed stories; a changed route or story since the preview refuses everything."""
    route, apply, skipped = _plan(repo)
    if _token(route, apply) != revision_token:
        raise RevisionConflict(STALE_PREVIEW)
    applied = []
    for story in apply:
        failed = apply_route(repo, story.id)
        if failed is None:
            applied.append(story.id)
        else:
            skipped.append({'story_id': story.id, 'title': story.title, 'reason': failed})
    return {'applied': applied, 'skipped': skipped}
