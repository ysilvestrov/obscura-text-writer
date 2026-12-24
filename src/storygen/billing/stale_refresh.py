"""Best-effort refresh of stale or missing official tariffs before a preview route prices a run.

Pricing code (`generation/audit_cost.py`) never touches the network; the preview routes call this first, outside
`coordinator.condition` and outside any transaction. A failed refresh is remembered in memory for `MISS_SECONDS`
so a preview does not retry a dead catalog on every request. The catalog is listed once per provider endpoint, however
many of its models are stale; an OpenRouter model also reads its serving providers for the price ceiling. Nothing here ever raises.
"""
import logging
import time

from ..providers.client import build_openai_client
from ..providers.cloud import CLOUD_PROVIDERS, ENDPOINTS, MANUAL_TARIFF_ONLY

MISS_SECONDS = 600
CATALOG_TIMEOUT = 10
log = logging.getLogger(__name__)


def _role_endpoints(repo, story_id: str) -> list:
    """ProviderSettings of every endpoint a run of the story may call: writer (and its variant), classifier, auditor, evaluator.

    A derived literary editor runs on the writer's model, which is already here."""
    from ..authoring.blueprints import get_role_settings
    from ..generation.auditor_settings import resolve_auditor
    roles = get_role_settings(repo, story_id)
    found = [role.provider for role in roles.values()]
    writer = roles.get('writer')
    if writer is not None and writer.low_rating_variant is not None:
        found.append(writer.low_rating_variant.provider)
    editor = roles.get('editor')
    if editor is not None and editor.classification is not None:
        found.append(editor.classification.provider)
    auditor = resolve_auditor(roles)
    if auditor is not None:
        found.append(auditor.provider)
    try:
        from ..evaluation.story_adapter import runtime_evaluation_settings
        from ..providers.models import ProviderSettings
        evaluation = runtime_evaluation_settings(repo, story_id)
        config = evaluation.config
        if evaluation.policy != 'off' and config.model and config.provider in CLOUD_PROVIDERS:
            found.append(ProviderSettings(provider=config.provider, model=config.model,
                                          base_url=config.base_url or ENDPOINTS[config.provider], key_env=config.api_key_env))
    except Exception:  # no evaluator is no evaluator tariff
        pass
    return found


def _needs_refresh(repo, provider) -> bool:
    from .models import Tariff
    raw = repo.billing('tariff_get', provider=provider.provider, model=provider.model, base_url=provider.base_url)
    if not raw:
        return True
    tariff = Tariff.model_validate(raw)
    return tariff.kind != 'manual' and (not tariff.current() or tariff.lacks_ceiling)


def _key(provider) -> tuple:
    return provider.provider, provider.model, provider.base_url


def _refresh_provider(repo, group: list, client_factory, now, cache: dict) -> None:
    """One catalog listing for every stale model of one provider endpoint, saved as `pricing.refresh` saves a tariff.

    OpenRouter adds one request for the serving providers per model; after the first failure the rest are not asked."""
    from . import pricing
    from .service import save_tariff
    first = group[0]
    try:
        query = {'extra_query': {'type': 'text'}} if first.provider == 'venice' else {}
        client = client_factory(first.model_copy(update={'timeout': CATALOG_TIMEOUT}))
        rows = {row.id: row for row in client.models.list(**query)}
    except Exception as exc:  # the listing failed: every model of this provider is a miss
        for provider in group:
            cache[_key(provider)] = now() + MISS_SECONDS
            log.info('Не вдалося оновити тариф %s/%s: %s', provider.provider, provider.model, type(exc).__name__)
        return
    read = True
    for provider in group:
        try:
            row = rows.get(provider.model)
            if row is None:
                raise LookupError('missing model')
            tariff = pricing.from_catalog(provider.provider, provider.model, row.model_dump())
            if provider.provider == 'openrouter':
                tariff, read = pricing.with_ceiling(tariff, client, read=read)
        except Exception as exc:  # absent from the listing or an unreadable row: a miss of this model only
            cache[_key(provider)] = now() + MISS_SECONDS
            log.info('Не вдалося оновити тариф %s/%s: %s', provider.provider, provider.model, type(exc).__name__)
            continue
        cache.pop(_key(provider), None)
        try:
            save_tariff(repo, tariff, keep_manual=True)
        except Exception as exc:  # a database error is not a catalog miss: nothing is cached
            log.info('Не вдалося зберегти тариф %s/%s: %s', provider.provider, provider.model, type(exc).__name__)


def refresh_stale_tariffs(repo, story_id: str, *, client_factory=build_openai_client, now=time.monotonic, cache: dict) -> None:
    try:
        endpoints = _role_endpoints(repo, story_id)
    except Exception:
        return
    seen, stale = set(), {}
    for provider in endpoints:
        key = _key(provider)
        if key in seen or provider.provider not in CLOUD_PROVIDERS or provider.provider in MANUAL_TARIFF_ONLY:
            continue
        seen.add(key)
        if cache.get(key, 0) > now():
            continue
        try:
            needed = _needs_refresh(repo, provider)
        except Exception as exc:  # a database or validation error is not a catalog miss: nothing is cached
            log.info('Не вдалося перевірити тариф %s/%s: %s', provider.provider, provider.model, type(exc).__name__)
            continue
        if needed:
            stale.setdefault((provider.provider, provider.base_url), []).append(provider)
    for group in stale.values():
        _refresh_provider(repo, group, client_factory, now, cache)


def refresh_for_request(request, story_id: str) -> None:
    """The call every preview route makes: the app's repository, negative cache and catalog client factory."""
    state = request.app.state
    refresh_stale_tariffs(state.repo, story_id, cache=state.tariff_refresh_misses, client_factory=state.catalog_client_factory)
