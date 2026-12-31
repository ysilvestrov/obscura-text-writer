"""TYPICAL-COST: what a run is likely to cost, shown beside its upper bound. Nothing is reserved or refused by it."""
from decimal import ROUND_CEILING, Decimal
from math import ceil
from statistics import median

from ..storage.call_history import recent_usage

ENOUGH = 3  # calls of a stage and model that make a history
EXPECTED_PASSES = 3  # an editor loop allowed 5 passes makes 2.85 calls on average (design, probe 3)

# (input, output) tokens of a usual call, for a model without a history: medians of the author's own calls (design, probe 2).
# A stage without a row has no measurements; then the run shows its bound only.
TYPICAL_TOKENS = {
    'edit': (4_400, 2_200), 'memory': (8_500, 1_000), 'brief': (16_900, 750), 'draft': (17_600, 2_500),
    'place_setting': (3_200, 180), 'audit_prose': (7_300, 80), 'audit_brief': (5_500, 60), 'audit_memory': (6_700, 130),
    'literary': (23_300, 14_400), 'rewrite': (29_000, 9_400), 'character_extract': (12_000, 490),
    'publication_suggest': (28_400, 1_600), 'prepare': (9_200, 5_800), 'timeline_summary': (1_500, 1_100),
    'place_compare': (3_200, 180),
}
CENT, SMALL = Decimal('0.01'), Decimal('0.0001')


def rounded_usd(amount: Decimal) -> str:
    """Rounded up to a cent, or to a hundredth of a cent below one cent."""
    return str(amount.quantize(CENT if amount >= CENT else SMALL, rounding=ROUND_CEILING))


def expected_passes(limit: int, left: int) -> int:
    """The passes to expect of an editor loop with `left` of its `limit` passes to go: up to EXPECTED_PASSES in all, and
    one more when those are made already."""
    if left <= 0:
        return 0
    return min(left, max(1, min(limit, EXPECTED_PASSES) - max(0, limit - left)))


def typical_usd(repo, calls, total_usd: str | None) -> str | None:
    """The expected dollars of `calls` (`PlannedCall`), never above the bound `total_usd`; None without a bound, without a
    cloud call to expect, or when one of their stages has neither a history nor a row in TYPICAL_TOKENS."""
    from .audit_cost import CLOUD, _stored_tariff
    calls = [call for call in calls if call.provider in CLOUD and call.expected > 0]
    if total_usd is None or not calls:
        return None
    try:
        history = recent_usage(repo)
    except Exception:  # an unreadable ledger leaves the table; it never refuses a preview
        history = {}
    total = 0
    try:
        for call in calls:
            tokens = _tokens(history, call)
            tariff, _ = _stored_tariff(repo, call.provider, call.model, call.base_url)
            if tokens is None or tariff is None:
                return None
            total += tariff.price(tokens[0], min(tokens[1], call.output_tokens)) * call.expected
    except Exception:  # as in the bound: a broken stored row is an unknown price
        return None
    bound = Decimal(total_usd)
    amount = min(Decimal(total) / 10**9, bound)
    shown = rounded_usd(amount)
    # The bound has four decimals: rounding up to a cent may pass it, rounding to its own precision never does.
    return shown if Decimal(shown) <= bound else str(amount.quantize(SMALL, rounding=ROUND_CEILING))


def _tokens(history, call) -> tuple[int, int] | None:
    recent = history.get((call.stage, call.provider, call.model, (call.base_url or '').rstrip('/')), [])
    if len(recent) < ENOUGH:
        return TYPICAL_TOKENS.get(call.stage)
    return ceil(median(row[0] for row in recent)), ceil(median(row[1] for row in recent))
