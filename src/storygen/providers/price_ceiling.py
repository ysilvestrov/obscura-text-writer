"""OpenRouter's price ceiling on one request, and the refusal it may cause (BUDGET-001, BUDGET-002)."""
from decimal import Decimal

PRICE_STEP = 'Filter by Max Price'


def with_max_price(body, accounting):
    """The body to send: a copy with the ceiling its reserve was priced with. The saved body and its hash stay without
    it, so a changed price does not void the token profiles; `api_request` and the call's tariff restore what was sent."""
    max_price = getattr(accounting, 'max_price', None)
    if max_price is None:
        return body
    return {**body, 'provider': {**body.get('provider', {}), 'max_price': max_price}}


def refused_by_price(provider, exc) -> bool:
    """The router found no provider and the ceiling had removed some of them: no provider was asked, nothing is billed."""
    if provider != 'openrouter' or getattr(exc, 'status_code', None) != 404:
        return False
    body = getattr(exc, 'body', None)
    error = body.get('error', body) if isinstance(body, dict) else None
    metadata = error.get('metadata') if isinstance(error, dict) else None
    if not isinstance(metadata, dict):
        return False
    failed, funnel = metadata.get('failed_routing_step'), metadata.get('routing_funnel')
    if not isinstance(failed, str) or not failed:
        return False
    return failed == PRICE_STEP or _price_removed(funnel)


def _price_removed(funnel) -> bool:
    steps = funnel if isinstance(funnel, list) else []
    for before, step in zip(steps, steps[1:]):
        if isinstance(before, dict) and isinstance(step, dict) and step.get('step') == PRICE_STEP:
            counts = before.get('endpoint_count'), step.get('endpoint_count')
            return all(type(count) is int for count in counts) and counts[1] < counts[0]
    return False


def _usd(value) -> str:
    return format(Decimal(str(value)).normalize(), 'f')


def price_refusal_message(model, max_price) -> str:
    return (f'Для моделі {model} немає придатного постачальника в межі ціни: ${_usd(max_price["prompt"])} за вхід і '
            f'${_usd(max_price["completion"])} за вихід на 1 млн токенів. Виклик не відбувся, гроші не списано. '
            'Спробуйте пізніше, виберіть іншу модель або задайте ручний тариф із вищою ціною.')
