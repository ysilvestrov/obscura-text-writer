"""Spend ledger of the continuity stand: a $50 cap over every paid model call, kept in one JSON file."""
import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

CAP_USD = Decimal('50')


class BudgetExceeded(RuntimeError):
    pass


@dataclass(frozen=True)
class Price:
    input_per_m: Decimal
    output_per_m: Decimal

    def cost(self, prompt_tokens: int, completion_tokens: int) -> Decimal:
        return (Decimal(prompt_tokens) * self.input_per_m + Decimal(completion_tokens) * self.output_per_m) / Decimal(1_000_000)


# Source: Anthropic pricing page, 03.11.2026. The product catalog gives no Anthropic prices (MANUAL_TARIFF_ONLY, R-53),
# so this table is the stand's only price source; it also becomes the manual product tariff (transport.py).
PRICES_SOURCE = 'Anthropic pricing page, 03.11.2026 (continuity stand table)'
PRICES: dict[str, Price] = {
    'claude-sonnet-5-5': Price(Decimal('2'), Decimal('10')),
    'claude-haiku-5-5': Price(Decimal('0.10'), Decimal('0.50')),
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
