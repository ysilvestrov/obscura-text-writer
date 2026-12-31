"""Upper bound on the cost of an audit run (R-44 PR 4, design §9), priced from the stored tariff only.

Pricing here never fetches a catalog; the preview routes refresh a stale official tariff first (`billing/stale_refresh.py`). A cloud model without a current stored tariff shows its calls without USD.
Local models have no USD at all. Any failure here leaves the price unknown and never refuses the run.
"""
from ..providers.cloud import CLOUD_PROVIDERS
from dataclasses import dataclass
from decimal import ROUND_CEILING, Decimal

from .typical_cost import typical_usd

CLOUD = CLOUD_PROVIDERS
STALE_PRICE = 'Ціна моделі застаріла; оновіть ціни в налаштуваннях'
NO_PRICE = 'Ціни моделі немає; оновіть ціни в налаштуваннях'
# Tokens of the request around the input: the formula the plan fixes for the bound.
INPUT_OVERHEAD = 256
CHARS_TO_TOKENS = 4


def empty() -> dict:
    return {'per_call_usd': None, 'total_usd': None, 'typical_usd': None, 'reason': None}


def agreed_cost(cost: dict) -> dict:
    """The part of `cost` a plan fingerprint holds. The typical sum moves with every settled call of the same model, in any
    book, so it is no part of the plan the author agreed to (TYPICAL-COST)."""
    return {key: value for key, value in cost.items() if key != 'typical_usd'}


def usd(nanos: int) -> str:
    """Dollars with four decimals, rounded up: an upper bound never prints below the priced amount."""
    return str((Decimal(nanos) / 10**9).quantize(Decimal('0.0001'), rounding=ROUND_CEILING))


def current_tariff(repo, settings):
    """(tariff, None) for the role's current stored tariff, else (None, NO_PRICE | STALE_PRICE); never raises."""
    provider = settings.provider
    return _stored_tariff(repo, provider.provider, provider.model, provider.base_url)


def _stored_tariff(repo, provider: str, model: str, base_url: str | None):
    from ..billing.models import Tariff
    try:
        raw = repo.billing('tariff_get', provider=provider, model=model, base_url=base_url)
        if not raw:
            return None, NO_PRICE
        tariff = Tariff.model_validate(raw)
        if not tariff.current():
            return None, STALE_PRICE
        return tariff, None
    except Exception:  # a broken stored row is an unknown price, not a refused preview
        return None, NO_PRICE


def _per_call_nanos(repo, settings) -> tuple[int | None, str | None]:
    tariff, reason = current_tariff(repo, settings)
    if tariff is None:
        return None, reason
    try:
        return tariff.bound(settings.max_input_chars * CHARS_TO_TOKENS + INPUT_OVERHEAD, settings.max_output_tokens), None
    except Exception:
        return None, NO_PRICE


def upper_bound(repo, settings, calls: int, expected: dict[str, int] | None = None) -> dict:
    """`tariff.bound(max_input_chars*4+256, max_output_tokens) × calls` for a cloud auditor; no USD for a local one.
    `expected` — the calls to expect of each stage, for the typical sum; without it there is none."""
    result = empty()
    if settings is None or settings.provider.provider not in CLOUD:
        return result
    per_call, reason = _per_call_nanos(repo, settings)
    if per_call is not None:
        result['per_call_usd'] = usd(per_call)
    if calls == 0:
        result['total_usd'] = usd(0)  # nothing is called, so nothing is paid whatever the tariff
        return result
    if per_call is None:
        result['reason'] = reason
        return result
    result['total_usd'] = usd(per_call * calls)
    result['typical_usd'] = typical_usd(repo, [role_calls(settings, count, stage=stage) for stage, count in (expected or {}).items()],
                                        result['total_usd'])
    return result


@dataclass(frozen=True)
class PlannedCall:
    """One kind of model call a run may make: the endpoint priced, the input limit and the output cap of the request."""
    provider: str
    model: str
    base_url: str | None
    max_input_chars: int
    output_tokens: int
    count: int
    stage: str | None = None  # whose usual size prices the typical sum
    expected: int = 0  # how many of `count` a usual run makes


def role_calls(settings, count: int, output_tokens: int | None = None, *, stage: str | None = None, expected: int | None = None) -> PlannedCall:
    """`count` calls of a role (`RoleSettings`, `RoleVariant`, `ClassificationSettings`); `output_tokens` replaces the
    role's own output cap for a stage that sends another one (`place_setting`). `expected` — how many of them a usual run
    makes, all by default; without a `stage` the typical sum is unknown."""
    provider = settings.provider
    return PlannedCall(provider.provider, provider.model, provider.base_url, settings.max_input_chars,
                       settings.max_output_tokens if output_tokens is None else output_tokens, count, stage,
                       count if expected is None else expected)


def evaluator_calls(config, count: int) -> PlannedCall:
    from ..providers.cloud import ENDPOINTS
    return PlannedCall(config.provider, config.model or '', config.base_url or ENDPOINTS.get(config.provider),
                       config.max_input_chars, config.max_output_tokens, count, 'evaluate', count)


def _call_price(repo, call: PlannedCall) -> tuple[int | None, str | None]:
    """(nanos of one call, None); a local call is 0; a cloud call without a current price is (None, reason)."""
    if call.provider not in CLOUD:
        return 0, None
    tariff, reason = _stored_tariff(repo, call.provider, call.model, call.base_url)
    if tariff is None:
        return None, reason
    try:
        return tariff.bound(call.max_input_chars * CHARS_TO_TOKENS + INPUT_OVERHEAD, call.output_tokens), None
    except Exception:  # a broken stored row is an unknown price
        return None, NO_PRICE


def plan_bound(repo, calls: list[PlannedCall], retries=()) -> dict:
    """BUDGET-001 (design 2026-12-20 resume-cost, amendment 1): the upper bound of the calls a run plans, each priced at
    `tariff.bound(max_input_chars·4 + 256, output_tokens)` of its own endpoint. Local calls cost nothing; with no cloud
    call there is no USD and no reason; one cloud call without a current price leaves the total None with its reason.
    `retries` (stage auto-retry, amendment 1): per target with an unspent automatic retry, the stages it may be spent on;
    a group adds one call at its dearest candidate (a candidate's `count` is ignored), an empty group nothing.
    `typical_usd` counts the expected calls only, without retries (TYPICAL-COST)."""
    result = empty()
    calls = [call for call in calls if call.count > 0]
    groups = [group for group in retries if group]
    planned = calls + [call for group in groups for call in group]
    if not planned:
        result['total_usd'] = usd(0)
        return result
    prices = {}
    for call in planned:
        if call in prices:
            continue
        prices[call], reason = _call_price(repo, call)
        if reason is not None:
            result['reason'] = reason
            return result
    if not any(call.provider in CLOUD for call in planned):
        return result
    total = sum(prices[call] * call.count for call in calls) + sum(max(prices[call] for call in group) for group in groups)
    result.update(per_call_usd=usd(max(prices.values())), total_usd=usd(total))
    result['typical_usd'] = typical_usd(repo, calls, result['total_usd'])
    return result
