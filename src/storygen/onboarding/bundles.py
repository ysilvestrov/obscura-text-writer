"""ONBOARDING-BUNDLES (spec 2026-12-05 §3): the built-in OpenRouter bundles — three role sets with fallback candidates."""
import json
from decimal import ROUND_UP, Decimal
from importlib import resources
from typing import Literal

from pydantic import Field

from ..domain import DomainModel
from ..generation.extract_context import EXTRACT_MIN_OUTPUT_TOKENS
from ..providers.secrets import resolve_key
from ..role_profiles import checked_document

BUNDLE_ROLES = ('planner', 'writer', 'editor', 'memory')


class Candidate(DomainModel):
    model: str = Field(min_length=1)
    reasoning: Literal['none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max'] | None = None
    max_output_tokens: int = Field(ge=1)
    context_tokens: int = Field(ge=512)


class Bundle(DomainModel):
    id: Literal['cheap', 'balanced', 'best']
    name: dict[Literal['uk', 'en'], str]
    description: dict[Literal['uk', 'en'], str]
    roles: dict[Literal['planner', 'writer', 'editor', 'memory'], list[Candidate]]


class BundleFile(DomainModel):
    data_version: int = Field(ge=1)
    checked: str = Field(pattern=r'^\d{4}-\d{2}-\d{2}$')  # ISO date of the last check against the live catalog
    bundles: list[Bundle]


def load_bundles() -> BundleFile:
    """The bundles shipped with the app (`resources/openrouter_bundles.json`, also inside the frozen Store build)."""
    text = resources.files(__package__).joinpath('resources/openrouter_bundles.json').read_text(encoding='utf-8')
    return BundleFile.model_validate(json.loads(text))


# --- Materialization (spec §3): the first candidate the live catalog offers, saved as an ordinary preset. ---

KEY_ENV = 'OPENROUTER_API_KEY'
NO_KEY = 'Спершу збережіть ключ OpenRouter'
# Genitive role names for the «no model» reason, after ROLE_LABELS (the UI calls the editor «Стиліст»).
ROLE_GENITIVE = {'planner': 'Драматурга', 'writer': 'Белетриста', 'editor': 'Стиліста', 'memory': 'Архіваріуса'}
# Rough tokens (input, output) each role spends on 10 000 words of Ukrainian prose (~2.6 tokens a word):
# a price label for the choice, never a budget figure.
ESTIMATE_TOKENS = {'planner': (20000, 6000), 'writer': (30000, 26000), 'editor': (30000, 26000), 'memory': (30000, 8000)}


class BundleOption(DomainModel):
    id: str
    name: dict[str, str] = Field(default_factory=dict)  # {uk, en} from the bundles file, for the wizard's cards
    description: dict[str, str] = Field(default_factory=dict)
    available: bool
    reason: str | None = None
    models: dict[str, str] = Field(default_factory=dict)
    price_10k_words_usd: str | None = None


def _settings(model: str = 'catalog'):
    from ..providers.models import ProviderSettings
    return ProviderSettings(provider='openrouter', model=model, key_env=KEY_ENV)


DISCOVERY_FAILED = 'Не вдалося отримати список моделей. Перевірте endpoint і серверний ключ.'
CATALOG_OFFLINE = 'Немає з’єднання з OpenRouter; спробуйте ще раз'


def _catalog(client) -> dict:
    from ..providers.discovery import discover_models
    if not resolve_key(KEY_ENV):
        raise ValueError(NO_KEY)
    # No repo: the tariffs come fresh from the catalog rows, not from a saved snapshot.
    try:
        options = discover_models(_settings(), client)
    except ValueError as error:
        # Wizard polish #5: the OpenRouter catalog is public, so a failed read is a connection problem, not the key.
        if str(error) == DISCOVERY_FAILED:
            raise ValueError(CATALOG_OFFLINE) from None
        raise
    return {option.id: option for option in options}


def _fit(candidate: Candidate, option, role: str) -> Candidate | None:
    """The candidate's limits, lowered to the catalog's; None when the model cannot serve the role."""
    if option is None or option.retirement is not None:
        return None
    output = min(candidate.max_output_tokens, option.max_output_tokens or candidate.max_output_tokens)
    context = min(candidate.context_tokens, option.context_tokens or candidate.context_tokens)
    if role == 'memory' and output < EXTRACT_MIN_OUTPUT_TOKENS:
        return None
    if output >= context:
        return None
    return candidate.model_copy(update={'max_output_tokens': output, 'context_tokens': context})


def _choose(bundle: Bundle, catalog: dict) -> tuple[dict[str, Candidate], str | None]:
    chosen = {}
    for role in BUNDLE_ROLES:
        for candidate in bundle.roles[role]:
            if role == 'editor' and candidate.model == chosen['writer'].model:
                continue
            fitted = _fit(candidate, catalog.get(candidate.model), role)
            if fitted is not None:
                chosen[role] = fitted
                break
        else:
            if role == 'editor' and any(_fit(c, catalog.get(c.model), role) for c in bundle.roles[role]):
                return chosen, 'Немає доступної моделі Стиліста, відмінної від Белетриста'
            return chosen, f'Немає доступної моделі {ROLE_GENITIVE[role]}'
    return chosen, None


def _price(chosen: dict[str, Candidate], catalog: dict) -> str | None:
    total = Decimal(0)
    for role, candidate in chosen.items():
        tariff = catalog[candidate.model].tariff
        if tariff is None:
            return None
        tokens_in, tokens_out = ESTIMATE_TOKENS[role]
        total += (Decimal(tokens_in) * tariff.input_per_million + Decimal(tokens_out) * tariff.output_per_million) / 10**6
    return str(total.quantize(Decimal('0.01'), rounding=ROUND_UP))


def bundle_options(repo, client) -> list[BundleOption]:
    catalog = _catalog(client)
    options = []
    for bundle in load_bundles().bundles:
        chosen, reason = _choose(bundle, catalog)
        options.append(BundleOption(id=bundle.id, name=bundle.name, description=bundle.description, available=reason is None, reason=reason,
                                    models={role: c.model for role, c in chosen.items()} if reason is None else {},
                                    price_10k_words_usd=_price(chosen, catalog) if reason is None else None))
    return options


def _document(name: str, chosen: dict[str, Candidate], catalog: dict) -> dict:
    from ..prompt_contracts import expected_contract
    from ..providers.models import ProviderSettings, RoleSettings
    from ..roles import ROLE_STAGE
    roles = {}
    for role, candidate in chosen.items():
        # MODEL-005-S04 for the bundle: JSON Schema only where the catalog confirms it; unknown support stays prompt_json.
        mode = 'json_schema' if catalog[candidate.model].supports_schema is True else 'prompt_json'
        provider = ProviderSettings(provider='openrouter', model=candidate.model, key_env=KEY_ENV,
                                    openrouter_reasoning_effort=candidate.reasoning, response_mode=mode)
        settings = RoleSettings(provider=provider, context_tokens=candidate.context_tokens,
                                max_output_tokens=candidate.max_output_tokens)
        roles[role] = {'settings': settings.model_dump(),
                       'prompt': {'text': None, 'contract': expected_contract(ROLE_STAGE[role], settings).model_dump()},
                       'prepare_prompt': {'text': None, 'contract': expected_contract('prepare', settings).model_dump()}
                       if role == 'planner' else None}
    return checked_document({'schema_version': 1, 'name': name, 'language': None, 'roles': roles}).model_dump()


def materialize(repo, bundle_id: str, client) -> tuple[str, int]:
    """Save the bundle as a preset (a new version only when its models or limits changed) and refresh its tariffs."""
    from ..billing.service import save_tariff
    data = load_bundles()
    bundle = next((b for b in data.bundles if b.id == bundle_id), None)
    if bundle is None:
        raise ValueError('Невідомий комплект')
    catalog = _catalog(client)
    chosen, reason = _choose(bundle, catalog)
    if reason is not None:
        raise ValueError(reason)
    name = f'OpenRouter — {bundle.name["uk"]} (вбудований, дані {data.data_version})'
    document = _document(name, chosen, catalog)
    head = next((p for p in repo.role_profiles('list') if p['name'] == name), None)
    if head is not None:
        latest = max(p['version'] for p in repo.role_profiles('list') if p['id'] == head['id'])
        if repo.role_profiles('read', profile_id=head['id'], version=latest)['document'] == document:
            saved = {'id': head['id'], 'version': latest}
        else:
            saved = repo.role_profiles('save', document=document, profile_id=head['id'], expected_version=latest)
    else:
        saved = repo.role_profiles('save', document=document)
    for candidate in chosen.values():
        if catalog[candidate.model].tariff is not None:
            save_tariff(repo, catalog[candidate.model].tariff)
    return saved['id'], saved['version']
