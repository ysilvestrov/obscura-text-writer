"""Model calls of the continuity stand: the product `anthropic` provider (R-53), a response cache, two spend guards.

Guards: the product's own budget (CallAccounting over an isolated billing repo with a $50 scope limit and a manual
tariff from the stand's PRICES table) and the stand's Ledger (the $50 cap of the stage, checked before each call).

Long-context tier (final review I3): the product Tariff takes one rate pair, the stand Price may have two (Haiku 5.5:
$0.10/$0.50 up to 100K prompt tokens, $0.50/$2.50 above). Before each paid call the transport saves the manual tariff
of the tier the ESTIMATED prompt falls in (chars / 3, which over-estimates English prose at ~4 chars per token), so the
product's reserve and settlement for that call use the long rate whenever the estimate is above the threshold; a call
whose estimate is above the threshold while the saved tariff is not the long rate is refused (TransportError
'configuration') before any spend. Because the estimate over-counts, a real prompt above the threshold with an
estimate below it is not expected; if it happens the stand ledger (priced on the real prompt) stays right and a
warning names the product's undercount.
"""
import argparse
import hashlib
import json
import os
import sys
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from storygen.billing.models import Tariff, money, utcnow
from storygen.billing.service import save_tariff, set_limit, summary
from storygen.providers.accounting import CallAccounting
from storygen.providers.models import ProviderSettings, RoleSettings
from storygen.providers.requests import generation_request
from storygen.providers.secrets import resolve_key
from storygen.storage.repository import Repository

from bench_paths import legacy_guard

from .corpus import ROOT
from .ledger import CAP_USD, PRICES_SOURCE, Ledger, Price, prices

SCOPE = 'cli:continuity-bench'  # billing_store accepts only story:/cli: scopes
ENV_FILE = Path(r'C:\Projects\text-generator\.env')
CHARS_PER_TOKEN = 3  # conservative input estimate for the stand's pre-call budget check


class TransportError(RuntimeError):
    def __init__(self, category: str, message: str = ''):
        super().__init__(f'{category}: {message}' if message else category)
        self.category = category


def load_env_key(name: str = 'ANTHROPIC_API_KEY', path: Path = ENV_FILE) -> bool:
    """Put one variable from a .env file into the environment if it is not set yet. Never prints the value."""
    if (os.environ.get(name) or '').strip():
        return True
    path = Path(path)
    if not path.exists():
        return False
    for line in path.read_text(encoding='utf-8-sig').splitlines():
        line = line.strip()
        if line.startswith('export '):
            line = line[7:].lstrip()
        key, sep, value = line.partition('=')
        if not sep or key.strip() != name:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in '"\'':
            value = value[1:-1]
        if value:
            os.environ[name] = value
            return True
    return False


class _ProductClient:
    def complete(self, settings, body, accounting, stage):
        from storygen.providers.anthropic_gateway import anthropic_complete
        return anthropic_complete(settings, body, accounting, stage=stage, http_client=None)


@dataclass(frozen=True)
class CallResult:
    label: str
    model: str
    finish: str | None
    prompt_tokens: int
    completion_tokens: int
    reasoning_tokens: int
    usd: Decimal
    cached: bool


def _tokens(usage: dict) -> tuple[int, int, int]:
    usage = usage or {}
    details = usage.get('completion_tokens_details') or {}
    return (int(usage.get('prompt_tokens') or 0), int(usage.get('completion_tokens') or 0),
            int(details.get('reasoning_tokens') or 0))


class Transport:
    def __init__(self, model: str, ledger: Ledger, cache_dir: Path, client=None, price: Price | None = None, *,
                 effort: str | None = None, max_output_tokens: int = 16000, billing_dir: Path | None = None):
        self.model = model
        self.ledger = ledger
        self.cache_dir = Path(cache_dir)
        self.price = price or prices([model])[model]
        self.effort = effort
        self.calls = 0
        self.last: CallResult | None = None
        self.run_id = uuid4().hex
        self.settings = RoleSettings(
            provider=ProviderSettings(provider='anthropic', model=model, response_mode='json_schema', anthropic_effort=effort),
            context_tokens=1_000_000, max_output_tokens=max_output_tokens, max_input_chars=4_000_000)
        if client is None:
            if not resolve_key(self.settings.provider.key_env):
                load_env_key(self.settings.provider.key_env)
            client = _ProductClient()
        self.client = client
        self.repo = Repository(Path(billing_dir) if billing_dir else ROOT / 'billing')
        self.tariff_rates: tuple[Decimal, Decimal] | None = None  # the rates of the manual tariff saved last
        self._prepare_billing()

    def _prepare_billing(self) -> None:
        policy = summary(self.repo, SCOPE)['policy']
        if policy is None or policy['limit_nanos'] != money(CAP_USD):
            set_limit(self.repo, SCOPE, str(CAP_USD), policy['revision'] if policy else 0)
        self._save_tariff((self.price.input_per_m, self.price.output_per_m))

    def _save_tariff(self, rates: tuple[Decimal, Decimal]) -> None:
        save_tariff(self.repo, Tariff(
            provider='anthropic', model=self.model, base_url=self.settings.provider.base_url,
            input_per_million=rates[0], output_per_million=rates[1],
            source=PRICES_SOURCE, kind='manual', expires_at=(utcnow() + timedelta(days=1)).isoformat()))
        self.tariff_rates = rates

    def _tariff_for(self, prompt_estimate: int) -> None:
        """Save the manual tariff of the tier the estimated prompt falls in (only when it changes); refuse the call if
        the estimate is in the long tier and the saved tariff is still not the long rate."""
        rates = self.price.rates(prompt_estimate)
        if rates != self.tariff_rates:
            self._save_tariff(rates)
        if self.price.is_long(prompt_estimate) and self.tariff_rates != rates:
            raise TransportError('configuration', f'estimated prompt {prompt_estimate} tokens is above the '
                                                  f'{self.price.long_threshold}-token tier and the product tariff is '
                                                  f'not the long rate')

    def _body(self, stage, system, user, schema, fragments, settings=None):
        body = generation_request(stage, settings or self.settings, system, user, fragments or {})
        if schema is not None:
            body['response_format'] = {'type': 'json_schema', 'json_schema': {'name': stage, 'strict': True, 'schema': schema}}
        return body

    def _key(self, body, salt) -> str:
        identity = {'body': body, 'salt': salt}
        if self.effort is not None:
            # Effort travels in settings, not in the body (messages_arguments): without it two efforts would share answers.
            identity['effort'] = self.effort
        return hashlib.sha256(json.dumps(identity, sort_keys=True).encode('utf-8')).hexdigest()

    @staticmethod
    def _prompt_estimate(body) -> int:
        return len(json.dumps(body, ensure_ascii=False)) // CHARS_PER_TOKEN

    def _estimate(self, body) -> Decimal:
        """The cost of the call at its estimated prompt and the full output allowance, at the tier of that prompt."""
        return self.price.cost(self._prompt_estimate(body), body.get('max_tokens') or self.settings.max_output_tokens)

    def call(self, stage: str, system: str, user: str, schema: dict | None, label: str, *,
             fragments: dict | None = None, salt: str = '', settings: RoleSettings | None = None) -> str:
        """`settings`: the role the body is built from (a product role, e.g. the memory role of inputs.py); its provider
        must be this transport's except for `response_mode` (the body carries the mode), the call itself always goes
        through `self.settings.provider`."""
        if settings is not None and settings.provider.model_copy(
                update={'response_mode': self.settings.provider.response_mode}) != self.settings.provider:
            raise ValueError('settings.provider must be the transport provider')
        body = self._body(stage, system, user, schema, fragments, settings)
        path = self.cache_dir / f'{self._key(body, salt)}.json'
        if path.exists():
            cached = json.loads(path.read_text(encoding='utf-8'))
            self.last = CallResult(label, self.model, cached.get('finish', 'stop'), 0, 0, 0, Decimal('0'), True)
            return cached['text']
        self.ledger.ensure(self._estimate(body))
        self._tariff_for(self._prompt_estimate(body))
        accounting = CallAccounting(self.repo, SCOPE, self.run_id, uuid4().hex)
        self.calls += 1
        text, finish, usage, error = self.client.complete(self.settings.provider, body, accounting, stage)
        if error is not None:
            usage = usage or getattr(error, 'usage', None) or {}
        prompt, completion, reasoning = _tokens(usage)
        usd = self.price.cost(prompt, completion)
        if self.price.is_long(prompt) and self.tariff_rates != self.price.rates(prompt):
            print(f'warning: {label}: real prompt {prompt} tokens is in the long tier but the product tariff of this '
                  f'call was the short rate; the product budget undercounts it, the stand ledger does not',
                  file=sys.stderr)
        self.last = CallResult(label, self.model, finish, prompt, completion, reasoning, usd, False)
        if prompt or completion:
            self.ledger.record(label, self.model, prompt, completion, usd)
        if error is not None:
            failure = getattr(error, 'failure', None) or {}
            category = failure.get('category') or getattr(error, 'finish_reason', None) or finish or 'technical'
            raise TransportError(category, getattr(error, 'message', '') or '')
        if finish != 'stop':
            # Only a complete answer is cached: a cut one ('length') would come back on every rerun, never evicted.
            raise TransportError('output_limit' if finish == 'length' else (finish or 'incomplete'),
                                 f'finish {finish!r}; the answer is not cached')
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + '.tmp')
        tmp.write_text(json.dumps({'label': label, 'model': self.model, 'stage': stage, 'finish': finish, 'text': text},
                                  ensure_ascii=False), encoding='utf-8')
        os.replace(tmp, path)
        return text


def probe(model: str, max_output_tokens: int = 2000) -> CallResult:
    """One minimal live request through the same Transport path; recorded in ROOT/'spend.json'."""
    legacy_guard('continuity-bench', ROOT)
    transport = Transport(model, Ledger(ROOT / 'spend.json'), ROOT / 'cache', max_output_tokens=max_output_tokens)
    try:
        transport.call('probe', 'Answer with one word.', 'Say OK.', None, f'probe:{model}', salt=uuid4().hex)
    finally:
        last = transport.last
        if last is not None:
            print(f'model={last.model} finish={last.finish} prompt_tokens={last.prompt_tokens} '
                  f'completion_tokens={last.completion_tokens} reasoning_tokens={last.reasoning_tokens} usd={last.usd}')
    return last


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='Continuity stand transport')
    parser.add_argument('--probe', metavar='MODEL', required=True, help='send one minimal paid request to MODEL')
    parser.add_argument('--max-output-tokens', type=int, default=2000)
    args = parser.parse_args(argv)
    try:
        probe(args.probe, args.max_output_tokens)
    except TransportError as exc:
        print(f'error category={exc.category}')
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
