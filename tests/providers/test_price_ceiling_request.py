"""BUDGET-001/002: the ceiling a request carries, the reserve priced with it, and the refusal it may cause."""
import json
import threading
from contextlib import contextmanager
from datetime import timedelta
from uuid import uuid4

import httpx
import pytest

from storygen.billing.models import Tariff, utcnow
from storygen.billing.service import save_tariff, set_limit
from storygen.evaluation.gateway import GatewayFailure, OpenAICompatibleGateway
from storygen.evaluation.models import EvaluationRequest, EvaluatorConfig
from storygen.generation.context import ContextBundle
from storygen.providers.accounting import CallAccounting
from storygen.providers.models import ProviderSettings, RoleSettings
from storygen.providers.price_ceiling import refused_by_price
from storygen.providers.streaming import build_generation_gateway
from storygen.storage.repository import Repository
from storygen.token_budget.core import digest, measure

OPENROUTER, VENICE = 'https://openrouter.ai/api/v1', 'https://api.venice.ai/api/v1'
SENT = {'prompt': 3.0, 'completion': 8.0, 'request': 0.0}
MESSAGE = ('Для моделі m немає придатного постачальника в межі ціни: $3 за вхід і $8 за вихід на 1 млн токенів. Виклик не відбувся, '
           'гроші не списано. Спробуйте пізніше, виберіть іншу модель або задайте ручний тариф із вищою ціною.')


def refusal(failed, *steps):
    funnel = [{'step': 'Initial Endpoints', 'endpoint_count': 53}] + [{'step': name, 'endpoint_count': count} for name, count in steps]
    return {'error': {'message': 'No endpoints found', 'code': 404, 'metadata': {'routing_funnel': funnel, 'failed_routing_step': failed}}}


# Both answers were recorded from OpenRouter on 2026-12-23 (design, probe П2).
BY_PRICE = refusal('Filter by Max Price')
AFTER_PRICE = refusal('Filter by Parameters', ('Filter by Max Price', 1))
OTHER = [refusal('Filter by Parameters'), refusal('Filter by Parameters', ('Filter by Max Price', 53)), refusal(None, ('Filter by Max Price', 1)),
         refusal(['x']), {'error': {'message': 'No endpoints found', 'code': 404}}, {'error': {'metadata': 'text'}}, ['x']]


def accounting(tmp_path, provider='openrouter', ceiling='8'):
    repo = Repository(tmp_path)
    set_limit(repo, 'cli:t', '100', 0)
    values = dict(ceiling_input_per_million='3', ceiling_output_per_million=ceiling, ceiling_request_usd='0') if provider == 'openrouter' else {}
    save_tariff(repo, Tariff(provider=provider, model='m', base_url=OPENROUTER if provider == 'openrouter' else VENICE, input_per_million='1',
        output_per_million='2', source='catalog', kind='official', expires_at=(utcnow() + timedelta(days=1)).isoformat(), **values))
    return CallAccounting(repo, 'cli:t', 'run', uuid4().hex)


def body(stream, **extra):
    return {'model': 'm', 'messages': [{'role': 'user', 'content': 'text'}], 'max_tokens': 10, 'stream': stream, **extra}


def answer(stream, usage):
    if not stream:
        return httpx.Response(200, json={'id': 'r', 'object': 'chat.completion', 'created': 0, 'model': 'm', 'usage': usage,
            'choices': [{'index': 0, 'finish_reason': 'stop', 'message': {'role': 'assistant', 'content': 'prose'}}]})
    chunk = {'id': 'r', 'object': 'chat.completion.chunk', 'created': 0, 'model': 'm', 'usage': usage,
             'choices': [{'index': 0, 'delta': {'content': 'prose'}, 'finish_reason': 'stop'}]}
    return httpx.Response(200, text='data: ' + json.dumps(chunk) + '\n\ndata: [DONE]\n\n', headers={'content-type': 'text/event-stream'})


def generate(monkeypatch, account, request, reply, cancel=None):
    """(the JSON bodies sent, the events) of one generation call over a fake transport."""
    monkeypatch.setenv('OPENROUTER_API_KEY', 'test')
    settings, sent = ProviderSettings(provider='openrouter', model='m'), []

    def handler(message):
        if message.method == 'GET':
            return httpx.Response(200, json={'data': [{'id': 'm', 'object': 'model'}]})
        sent.append(json.loads(message.content))
        return reply()
    context = ContextBundle(story_id='s', scene_id='c', stage='draft', scene_revision=0, story_revision=0, settings=RoleSettings(provider=settings),
        system_text='s', user_text='u', input_refs=[], fingerprint='f', estimated_tokens=10, api_request=request)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        events = list(build_generation_gateway(settings, client, account).stream(context, cancel or threading.Event()))
    return sent, events


@contextmanager
def evaluator(monkeypatch, account, reply):
    """(the JSON bodies sent, a call that evaluates one text) over a fake transport."""
    monkeypatch.setenv('OPENROUTER_API_KEY', 'test')
    sent = []

    def handler(message):
        sent.append(json.loads(message.content))
        return reply()
    request = EvaluationRequest(messages=[{'role': 'user', 'content': 'text'}], response_schema={'type': 'object'}, response_mode='json_schema',
                                temperature=None, max_output_tokens=10)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        gateway = OpenAICompatibleGateway(EvaluatorConfig(provider='openrouter', model='m', max_input_chars=10000), client, account)
        yield sent, lambda: gateway.complete(request)


def ledger(account):
    [item] = account.repo.billing('calls', scope='cli:t')
    return item


@pytest.mark.req('BUDGET-001')
@pytest.mark.parametrize('stream', [True, False])
def test_a_generation_request_carries_the_ceiling_of_its_reserve(tmp_path, monkeypatch, stream):
    account, request = accounting(tmp_path), body(stream, provider={'require_parameters': True})
    sent, events = generate(monkeypatch, account, request, lambda: answer(stream, {'prompt_tokens': 4, 'completion_tokens': 5}))
    assert events[-1].type == 'terminal'
    assert sent == [{**body(stream), 'provider': {'require_parameters': True, 'max_price': SENT}}]
    assert request == body(stream, provider={'require_parameters': True})
    item = ledger(account)
    assert item['request_hash'] == digest(request)
    size = measure('openrouter', OPENROUTER, request)['body_bytes'] + 256
    assert item['reserved_nanos'] == size * 3000 + 10 * 8000


@pytest.mark.req('BUDGET-001')
def test_an_evaluation_request_carries_the_ceiling_too(tmp_path, monkeypatch):
    account = accounting(tmp_path)
    with evaluator(monkeypatch, account, lambda: answer(False, {'prompt_tokens': 4, 'completion_tokens': 5})) as (sent, evaluate):
        assert evaluate().text == 'prose'
    assert [item['provider'] for item in sent] == [{'require_parameters': True, 'max_price': SENT}]


@pytest.mark.req('BUDGET-001')
def test_the_ceiling_sent_is_the_one_reserved_when_the_tariff_changes_in_between(tmp_path, monkeypatch):
    account = accounting(tmp_path)

    def resolved_then_changed(repo, settings, client):
        accounting_tariff = Tariff.model_validate(repo.billing('tariff_get', provider='openrouter', model='m', base_url=OPENROUTER))
        save_tariff(repo, accounting_tariff.model_copy(update={'ceiling_output_per_million': accounting_tariff.ceiling_output_per_million * 2}))
        return accounting_tariff
    monkeypatch.setattr('storygen.providers.accounting.resolve', resolved_then_changed)
    sent, _ = generate(monkeypatch, account, body(True), lambda: answer(True, {}))
    assert [item['provider'] for item in sent] == [{'max_price': {**SENT, 'completion': 16.0}}]
    assert ledger(account)['tariff']['ceiling_output_per_million'] == '16'


def test_other_providers_have_no_ceiling(tmp_path):
    account = accounting(tmp_path, 'venice')
    account.before(ProviderSettings(provider='venice', model='m'), body(True))
    account.finish(ProviderSettings(provider='venice', model='m'), {})
    assert account.max_price is None


@pytest.mark.req('BUDGET-002')
def test_usage_without_a_reported_cost_is_counted_at_the_ceiling(tmp_path, monkeypatch):
    account = accounting(tmp_path)
    generate(monkeypatch, account, body(True), lambda: answer(True, {'prompt_tokens': 4, 'completion_tokens': 5}))
    item = ledger(account)
    assert (item['cost_source'], item['counted_nanos'], item['actual_nanos']) == ('priced_usage_estimate', 4 * 3000 + 5 * 8000, None)


@pytest.mark.req('BUDGET-002')
@pytest.mark.parametrize('stream', [True, False])
@pytest.mark.parametrize('error', [BY_PRICE, AFTER_PRICE])
def test_a_price_refusal_returns_the_reserve_and_names_the_ceiling(tmp_path, monkeypatch, stream, error):
    account = accounting(tmp_path)
    _, events = generate(monkeypatch, account, body(stream), lambda: httpx.Response(404, json=error))
    assert [(event.type, event.message, event.failure) for event in events] == [('error', MESSAGE, {'category': 'budget', 'message': MESSAGE})]
    item = ledger(account)
    assert (item['state'], item['counted_nanos'], item['events'][-1]['type']) == ('released', 0, 'refused_by_price')
    assert account.repo.billing('summary', scope='cli:t')['exposure_nanos'] == 0


@pytest.mark.req('BUDGET-002')
def test_a_price_refusal_of_an_evaluation_returns_the_reserve(tmp_path, monkeypatch):
    account = accounting(tmp_path)
    with evaluator(monkeypatch, account, lambda: httpx.Response(404, json=BY_PRICE)) as (_, evaluate), pytest.raises(GatewayFailure) as failure:
        evaluate()
    assert (failure.value.detail.category, failure.value.detail.message, ledger(account)['state']) == ('budget', MESSAGE, 'released')


@pytest.mark.req('BUDGET-002')
@pytest.mark.parametrize('error', OTHER)
def test_any_other_404_keeps_the_reserve_counted(tmp_path, monkeypatch, error):
    account = accounting(tmp_path)
    _, events = generate(monkeypatch, account, body(True), lambda: httpx.Response(404, json=error))
    item = ledger(account)
    assert (events[-1].failure['category'], item['state'], item['counted_nanos']) == ('provider_error', 'unresolved', item['reserved_nanos'])


def test_a_refusal_after_a_cancelled_call_returns_the_reserve(tmp_path, monkeypatch):
    account, cancel, settled = accounting(tmp_path), threading.Event(), threading.Event()
    finish = account.finish

    def finished(*args, **values):
        finish(*args, **values)
        settled.set()
    account.finish = finished
    answered = threading.Event()

    def reply():
        cancel.set()
        answered.wait(30)
        return httpx.Response(404, json=BY_PRICE)
    _, events = generate(monkeypatch, account, body(False), reply, cancel)
    assert [event.type for event in events] == ['cancelled']
    assert ledger(account)['state'] == 'sent'
    answered.set()
    assert settled.wait(30)
    assert ledger(account)['state'] == 'released'


class Error(Exception):
    def __init__(self, status, error):
        self.status_code, self.body = status, error


def test_only_openrouter_404_is_a_price_refusal():
    found = [refused_by_price(*case) for case in [('openrouter', Error(404, BY_PRICE)), ('venice', Error(404, BY_PRICE)),
                                                  ('openrouter', Error(400, BY_PRICE)), ('openrouter', RuntimeError('x'))]]
    assert found == [True, False, False, False]


def test_the_refusal_is_translated():
    from storygen.web.localization import diagnostic
    assert diagnostic(MESSAGE, 'en') == (
        'No suitable provider serves the model m within the price ceiling: $3 for input and $8 for output per 1M tokens. The call was not '
        'made and nothing was charged. Try later, choose another model or set a manual price that is higher.')
