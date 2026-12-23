"""Current catalog prices or explicitly confirmed manual snapshots."""
from datetime import timedelta
from decimal import Decimal
from statistics import median
from urllib.parse import quote
from .models import CEILINGS, Tariff, utcnow, BudgetError

from ..providers.cloud import MANUAL_TARIFF_ONLY
from ..providers.cloud import ENDPOINTS  # noqa: F401  (re-exported for catalog and routes)


def from_catalog(provider, model, row):
    if provider == 'venice':
        rates = row['model_spec']['pricing']
        input_rate, output_rate = rates['input']['usd'], rates['output']['usd']
        request_rate = '0'
    else:
        rates = row['pricing']
        input_rate, output_rate = Decimal(rates['prompt']) * 10**6, Decimal(rates['completion']) * 10**6
        request_rate = rates.get('request', '0')
    return Tariff(provider=provider, model=model, base_url=ENDPOINTS[provider], input_per_million=input_rate,
        output_per_million=output_rate, request_usd=request_rate, kind='official',
        source=ENDPOINTS[provider] + '/models', expires_at=(utcnow() + timedelta(hours=24)).isoformat())


PROVIDERS_TIMEOUT = 10
UNREAD_HOURS = 1


def _provider_rates(row):
    """(input per million, output per million, per request) of one serving provider, or None for unreadable prices."""
    try:
        prices = row['pricing']
        rates = (Decimal(prices['prompt']) * 10**6, Decimal(prices['completion']) * 10**6, Decimal(prices.get('request') or 0))
    except (KeyError, TypeError, ValueError, ArithmeticError, AttributeError):
        return None
    return rates if all(rate.is_finite() and rate >= 0 for rate in rates) else None


def with_ceiling(tariff, client, *, read=True):
    """(the official OpenRouter tariff with its price ceiling, whether the serving providers were read).

    The ceiling is the higher of the catalog price and the median of the providers' prices, each rate apart. Providers
    that were not read leave the catalog price as the ceiling, for an hour only; `read=False` does not ask for them."""
    base = (tariff.input_per_million, tariff.output_per_million, tariff.request_usd)
    try:
        if not read: raise LookupError('providers are not read')
        answer = client.get(f'/models/{quote(tariff.model, safe="/:~")}/endpoints', cast_to=object, options={'timeout': PROVIDERS_TIMEOUT})
        rows = answer['data']['endpoints']
        if not isinstance(rows, list): raise TypeError('endpoints')
        rates = [found for row in rows if (found := _provider_rates(row)) is not None]
        ceiling = tuple(max(rate, median(column)) for rate, column in zip(base, zip(*rates))) if rates else base
        return _ceiled(tariff, ceiling), True
    except Exception:
        expires = (utcnow() + timedelta(hours=UNREAD_HOURS)).isoformat()
        return _ceiled(tariff, base, expires_at=expires), False


def _ceiled(tariff, ceiling, **changes):
    return Tariff.model_validate({**tariff.model_dump(), **dict(zip(CEILINGS, ceiling)), **changes})


def refresh(repo, settings, client):
    if settings.provider in MANUAL_TARIFF_ONLY:
        raise BudgetError('Каталог провайдера не містить цін; задайте ручний тариф із джерелом і строком')
    try:
        query = {'extra_query': {'type': 'text'}} if settings.provider == 'venice' else {}
        row = next((m.model_dump() for m in client.models.list(**query) if m.id == settings.model), None)
        if row is None: raise ValueError('missing model')
        tariff = from_catalog(settings.provider, settings.model, row)
        if settings.provider == 'openrouter': tariff, _ = with_ceiling(tariff, client)
    except Exception:
        raise BudgetError('Не вдалося отримати чинний тариф із каталогу; задайте ручний тариф із джерелом і строком') from None
    repo.billing('tariff_set', tariff=tariff.model_dump(mode='json'))
    return tariff


def resolve(repo, settings, client):
    raw = repo.billing('tariff_get', provider=settings.provider, model=settings.model, base_url=settings.base_url)
    if raw:
        tariff = Tariff.model_validate(raw)
        if tariff.current():
            if not tariff.lacks_ceiling: return tariff
            try: return refresh(repo, settings, client)
            except BudgetError: return tariff  # the catalog is down: the saved, still current price is the ceiling
        if tariff.kind == 'manual': raise BudgetError('Ручний тариф прострочений; підтвердьте новий або оновіть каталог')
    return refresh(repo, settings, client)
