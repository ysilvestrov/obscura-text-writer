"""Spend ledger of the continuity stand: a $50 cap over every paid model call, kept in one JSON file."""
import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

CAP_USD = Decimal('58')


class BudgetExceeded(RuntimeError):
    pass


@dataclass(frozen=True)
class Price:
    """Per-million rates. An optional long-context tier: a request whose prompt exceeds `long_threshold` tokens is
    priced whole (input and output) at the long rates, as the pricing note reads ("up to 100K ... beyond")."""
    input_per_m: Decimal
    output_per_m: Decimal
    long_threshold: int | None = None
    long_input_per_m: Decimal | None = None
    long_output_per_m: Decimal | None = None

    def is_long(self, prompt_tokens: int) -> bool:
        return self.long_threshold is not None and prompt_tokens > self.long_threshold

    def rates(self, prompt_tokens: int) -> tuple[Decimal, Decimal]:
        """(input, output) per million for a request with this many prompt tokens."""
        if self.is_long(prompt_tokens):
            return self.long_input_per_m, self.long_output_per_m
        return self.input_per_m, self.output_per_m

    def cost(self, prompt_tokens: int, completion_tokens: int) -> Decimal:
        rate_in, rate_out = self.rates(prompt_tokens)
        return (Decimal(prompt_tokens) * rate_in + Decimal(completion_tokens) * rate_out) / Decimal(1_000_000)


# Source: Anthropic pricing page, 03.11.2026 (claude-api pricing reference: Haiku 5.5 "Prices above are for prompts up
# to 100K tokens ($0.50 / $2.50 beyond)"; Sonnet and Opus 5.5 are flat). The product catalog gives no Anthropic prices
# (MANUAL_TARIFF_ONLY, R-53), so this table is the stand's only price source; it also becomes the manual product tariff
# (transport.py, per call: the long rate when the estimated prompt exceeds the threshold).
PRICES_SOURCE = 'Anthropic pricing page, 03.11.2026 (continuity stand table)'
HAIKU_LONG_THRESHOLD = 100_000
PRICES: dict[str, Price] = {
    'claude-sonnet-5-5': Price(Decimal('2'), Decimal('10')),
    'claude-haiku-5-5': Price(Decimal('0.10'), Decimal('0.50'), HAIKU_LONG_THRESHOLD, Decimal('0.50'), Decimal('2.50')),
    'claude-opus-5-5': Price(Decimal('4'), Decimal('20')),
}


def prices(models: list[str]) -> dict[str, Price]:
    return {model: PRICES[model] for model in models}


class Ledger:
    def __init__(self, path: Path, cap: Decimal = CAP_USD):
        self.path = Path(path)
        self.cap = Decimal(cap)

    def entries(self) -> list[dict]:
        if not self.path.exists():
            return []
        return json.loads(self.path.read_text(encoding='utf-8'))['entries']

    def spent(self) -> Decimal:
        return sum((Decimal(e['usd']) for e in self.entries()), Decimal('0'))

    def ensure(self, estimate: Decimal) -> None:
        spent = self.spent()
        if spent + Decimal(estimate) > self.cap:
            raise BudgetExceeded(f'Stand budget: spent {spent} + estimate {estimate} > cap {self.cap} USD')

    def record(self, label: str, model: str, prompt_tokens: int, completion_tokens: int, usd: Decimal) -> None:
        entries = self.entries()
        entries.append({'label': label, 'model': model, 'prompt_tokens': int(prompt_tokens),
                        'completion_tokens': int(completion_tokens), 'usd': str(usd),
                        'at': datetime.now(timezone.utc).isoformat()})
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + '.tmp')
        tmp.write_text(json.dumps({'cap': str(self.cap), 'entries': entries}, ensure_ascii=False, indent=1), encoding='utf-8')
        os.replace(tmp, self.path)
