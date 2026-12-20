"""Best-effort refresh of stale or missing official tariffs before a preview route prices a run.

Pricing code (`generation/audit_cost.py`) never touches the network; the preview routes call this first, outside
`coordinator.condition` and outside any transaction. A failed refresh is remembered in memory for `MISS_SECONDS`
so a preview does not retry a dead catalog on every request. Nothing here ever raises.
"""
import logging
import time

from ..providers.client import build_openai_client
from ..providers.cloud import CLOUD_PROVIDERS, ENDPOINTS, MANUAL_TARIFF_ONLY

MISS_SECONDS = 600
CATALOG_TIMEOUT = 10
log = logging.getLogger(__name__)


def _role_endpoints(repo, story_id: str) -> list:
    """ProviderSettings of every endpoint a run of the story may call: writer (and its variant), auditor, evaluator."""
    from ..authoring.blueprints import get_role_settings
    from ..generation.auditor_settings import resolve_auditor
    roles = get_role_settings(repo, story_id)
    found = [role.provider for role in roles.values()]
    writer = roles.get('writer')
    if writer is not None and writer.low_rating_variant is not None:
        found.append(writer.low_rating_variant.provider)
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
    return tariff.kind != 'manual' and not tariff.current()


def refresh_stale_tariffs(repo, story_id: str, *, client_factory=build_openai_client, now=time.monotonic, cache: dict) -> None:
    try:
        endpoints = _role_endpoints(repo, story_id)
    except Exception:
        return
    seen = set()
    for provider in endpoints:
        key = (provider.provider, provider.model, provider.base_url)
        if key in seen or provider.provider not in CLOUD_PROVIDERS or provider.provider in MANUAL_TARIFF_ONLY:
            continue
        seen.add(key)
        try:
            if cache.get(key, 0) > now() or not _needs_refresh(repo, provider):
                continue
            from . import pricing
            pricing.refresh(repo, provider, client_factory(provider.model_copy(update={'timeout': CATALOG_TIMEOUT})))
            cache.pop(key, None)
        except Exception:
            cache[key] = now() + MISS_SECONDS
            log.info('Не вдалося оновити тариф %s/%s', provider.provider, provider.model)


def refresh_for_request(request, story_id: str) -> None:
    """The call every preview route makes: the app's repository, negative cache and catalog client factory."""
    state = request.app.state
    refresh_stale_tariffs(state.repo, story_id, cache=state.tariff_refresh_misses, client_factory=state.catalog_client_factory)
