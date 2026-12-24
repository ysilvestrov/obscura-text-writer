from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_CEILING
from typing import Literal
from pydantic import Field, field_validator, model_serializer, model_validator
from ..domain import DomainModel
from ..providers.cloud import ENDPOINTS


class BudgetError(ValueError):
    """Safe public accounting failure; never includes request text or keys."""


def utcnow():
    return datetime.now(timezone.utc)


def money(value):
    if isinstance(value, bool): raise ValueError('Некоректна сума')
    try: number = Decimal(str(value))
    except (InvalidOperation, ValueError): raise ValueError('Некоректна сума') from None
    if not number.is_finite() or number < 0 or number > Decimal('1000000000'):
        raise ValueError('Сума має бути скінченною в межах 0…1000000000')
    return int((number * 10**9).to_integral_value(rounding=ROUND_CEILING))


CEILINGS = {'ceiling_input_per_million': 'input_per_million', 'ceiling_output_per_million': 'output_per_million',
            'ceiling_request_usd': 'request_usd'}


class Tariff(DomainModel):
    provider: Literal['venice', 'openrouter', 'anthropic', 'openai']
    model: str = Field(min_length=1, max_length=300)
    base_url: str
    input_per_million: Decimal = Field(ge=0, allow_inf_nan=False)
    output_per_million: Decimal = Field(ge=0, allow_inf_nan=False)
    request_usd: Decimal = Field(default=Decimal('0'), ge=0, allow_inf_nan=False)
    # BUDGET-001: OpenRouter's price ceiling, sent as `provider.max_price` and used for every bound. Absent for other
    # providers and for manual tariffs, whose own rates are the ceiling.
    ceiling_input_per_million: Decimal | None = Field(default=None, ge=0, allow_inf_nan=False)
    ceiling_output_per_million: Decimal | None = Field(default=None, ge=0, allow_inf_nan=False)
    ceiling_request_usd: Decimal | None = Field(default=None, ge=0, allow_inf_nan=False)
    source: str = Field(min_length=1, max_length=1000)
    kind: Literal['official', 'manual']
    fetched_at: str = Field(default_factory=lambda: utcnow().isoformat())
    expires_at: str

    @field_validator('input_per_million', 'output_per_million', 'request_usd', mode='before')
    @classmethod
    def decimal_amount(cls, value):
        money(value)
        return Decimal(str(value))

    @field_validator(*CEILINGS, mode='before')
    @classmethod
    def ceiling_amount(cls, value):
        return value if value is None else cls.decimal_amount(value)

    @model_validator(mode='after')
    def whole_ceiling(self):
        ceilings = [getattr(self, name) for name in CEILINGS]
        if all(value is None for value in ceilings): return self
        if any(value is None for value in ceilings): raise ValueError('Межа ціни потребує всіх трьох значень')
        if any(getattr(self, name) < getattr(self, rate) for name, rate in CEILINGS.items()):
            raise ValueError('Межа ціни не може бути нижчою за ціну тарифу')
        return self

    @model_serializer(mode='wrap')
    def without_empty_ceiling(self, handler):
        # A tariff without a ceiling keeps the format older builds read.
        data = handler(self)
        return {key: value for key, value in data.items() if key not in CEILINGS or value is not None}

    @model_validator(mode='after')
    def provider_endpoint(self):
        if self.base_url != ENDPOINTS[self.provider]: raise ValueError('Endpoint не відповідає провайдеру')
        if datetime.fromisoformat(self.expires_at.replace('Z', '+00:00')) <= datetime.fromisoformat(self.fetched_at.replace('Z', '+00:00')):
            raise ValueError('Строк тарифу має завершуватися після його отримання')
        return self

    @field_validator('source')
    @classmethod
    def nonempty(cls, value):
        if not value.strip(): raise ValueError('Потрібне джерело тарифу')
        return value

    @field_validator('base_url')
    @classmethod
    def endpoint(cls, value):
        if value.rstrip('/') not in ENDPOINTS.values():
            raise ValueError('Потрібен офіційний endpoint')
        return value.rstrip('/')

    @field_validator('fetched_at', 'expires_at')
    @classmethod
    def aware_date(cls, value):
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.tzinfo is None: raise ValueError('Потрібен часовий пояс')
        return value

    def current(self):
        return datetime.fromisoformat(self.fetched_at.replace('Z', '+00:00')) <= utcnow() < datetime.fromisoformat(self.expires_at.replace('Z', '+00:00'))

    @property
    def ceiling(self):
        """(input per million, output per million, per request): the ceiling, or the tariff's own rates without one."""
        if self.ceiling_input_per_million is None:
            return self.input_per_million, self.output_per_million, self.request_usd
        return self.ceiling_input_per_million, self.ceiling_output_per_million, self.ceiling_request_usd

    @property
    def lacks_ceiling(self):
        """An official OpenRouter tariff saved without the providers' prices: to be refreshed like a stale one."""
        return self.provider == 'openrouter' and self.kind == 'official' and self.ceiling_input_per_million is None

    @property
    def max_price(self):
        """OpenRouter's `provider.max_price`: USD per million tokens and per request; None for other providers."""
        if self.provider != 'openrouter': return None
        return dict(zip(('prompt', 'completion', 'request'), map(float, self.ceiling)))

    def price(self, input_tokens, output_tokens):
        """The usual price, at the tariff's own rates."""
        return self._amount(input_tokens, output_tokens, self.input_per_million, self.output_per_million, self.request_usd)

    def bound(self, input_tokens, output_tokens):
        """The most these tokens may cost, at the ceiling."""
        return self._amount(input_tokens, output_tokens, *self.ceiling)

    @staticmethod
    def _amount(input_tokens, output_tokens, input_rate, output_rate, request_usd):
        if any(type(value) is not int or value < 0 for value in (input_tokens, output_tokens)):
            raise ValueError('Некоректна usage')
        return money(request_usd + (input_tokens * input_rate + output_tokens * output_rate) / 10**6)
