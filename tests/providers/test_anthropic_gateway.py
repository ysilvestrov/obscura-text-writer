"""DIRECT-PROVIDERS: the Claude gateway on the official SDK (stream, usage, refusal, budget, failures)."""
import json
import threading

import pytest

httpx2 = pytest.importorskip('httpx2')
pytest.importorskip('anthropic')

from storygen.generation.context import ContextBundle
from storygen.providers import secrets
from storygen.providers.anthropic_gateway import (AnthropicGenerationGateway, anthropic_complete, anthropic_usage,
    build_anthropic_client, messages_arguments)
from storygen.providers.models import ProviderSettings, RoleSettings
from storygen.providers.requests import generation_request
from storygen.providers.streaming import build_generation_gateway

KEY = 'sk-ant-test-secret-value'
MODEL = {'id': 'claude-sonnet-5-5', 'type': 'model', 'display_name': 'Claude Sonnet 5.5', 'created_at': '2026-01-01T00:00:00Z',
    'lifecycle': 'active', 'max_input_tokens': 1000000, 'max_tokens': 128000}


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setenv('ANTHROPIC_API_KEY', KEY)
    secrets.set_backend(None)
    yield
    secrets.set_backend(secrets._UNSET)


def settings(**fields):
    return ProviderSettings(provider='anthropic', model='claude-sonnet-5-5', **fields)


def context(stage='draft', **role):
    return ContextBundle(story_id='s', scene_id='c', stage=stage, scene_revision=0, story_revision=0,
        settings=RoleSettings(provider=settings(), max_output_tokens=900, **role), system_text='Система', user_text='Пиши', input_refs=[], fingerprint='f', estimated_tokens=10)


def sse(events):
    return ''.join(f"event: {e['type']}\ndata: {json.dumps(e, ensure_ascii=False)}\n\n" for e in events).encode()


def message(text_parts, stop='end_turn', usage_start=None, usage_delta=None, stop_details=None):
    events = [{'type': 'message_start', 'message': {'id': 'msg_1', 'type': 'message', 'role': 'assistant', 'model': 'claude-sonnet-5-5', 'content': [],
        'stop_reason': None, 'usage': usage_start or {'input_tokens': 10, 'cache_creation_input_tokens': 0, 'cache_read_input_tokens': 0, 'output_tokens': 1}}},
        {'type': 'content_block_start', 'index': 0, 'content_block': {'type': 'text', 'text': ''}}]
    events += [{'type': 'content_block_delta', 'index': 0, 'delta': {'type': 'text_delta', 'text': part}} for part in text_parts]
    events += [{'type': 'content_block_stop', 'index': 0},
        {'type': 'message_delta', 'delta': {'stop_reason': stop, 'stop_details': stop_details}, 'usage': usage_delta or {'output_tokens': 7}},
        {'type': 'message_stop'}]
    return sse(events)


class Recorder:
    def __init__(self, stream_body, model=MODEL, status=200):
        self.stream_body, self.model, self.status, self.posts = stream_body, model, status, []

    def __call__(self, request):
        if request.method == 'GET':
            return httpx2.Response(200, json=self.model)
        self.posts.append(json.loads(request.content))
        if self.status != 200:
            return httpx2.Response(self.status, json={'type': 'error', 'error': {'type': 'authentication_error', 'message': f'bad key {KEY}'}})
        return httpx2.Response(200, headers={'content-type': 'text/event-stream'}, content=self.stream_body)


class Accounting:
    def __init__(self, allow=True):
        self.allow, self.before_calls, self.finished = allow, 0, []

    def before(self, settings, body, client=None, cancelled=None):
        self.before_calls += 1
        if not self.allow:
            from storygen.billing.models import BudgetError
            raise BudgetError('Спершу задайте явний ліміт бюджету')
        return True

    def finish(self, settings, usage, *, complete=False, cost=None, response_id=None):
        self.finished.append((usage, complete, response_id))


def run(recorder, ctx=None, accounting=None, cancel=None):
    accounting = accounting or Accounting()
    with httpx2.Client(transport=httpx2.MockTransport(recorder)) as http:
        gateway = build_generation_gateway(settings(), http_client=http, accounting=accounting)
        events = list(gateway.stream(ctx or context(), cancel or threading.Event()))
    return events, accounting


@pytest.mark.req('DIRECT-PROVIDERS')
def test_translation_and_no_sdk_retries():
    body = generation_request('draft', context(stop_sequences=['###']).settings, 'Система', 'Текст', {})
    args = messages_arguments(body, settings(anthropic_effort='low'))
    assert args == {'model': 'claude-sonnet-5-5', 'system': 'Система', 'messages': [{'role': 'user', 'content': 'Текст'}],
        'max_tokens': 900, 'stop_sequences': ['###'], 'output_config': {'effort': 'low'}}
    assert build_anthropic_client(settings()).max_retries == 0
    with pytest.raises(ValueError):
        messages_arguments({**body, 'messages': body['messages'] + [{'role': 'user', 'content': 'ще'}]}, settings())


@pytest.mark.req('DIRECT-PROVIDERS')
def test_schema_goes_through_transform_without_unsupported_keywords():
    body = generation_request('edit', RoleSettings(provider=settings(response_mode='json_schema'), edit_mode='patches'), 'С', 'Т', {})
    schema = messages_arguments(body, settings())['output_config']['format']['schema']
    text = json.dumps(schema)
    assert '"maxItems"' not in text and '"maxLength"' not in text and '"minLength"' not in text


@pytest.mark.req('DIRECT-PROVIDERS')
def test_stream_terminal_usage_and_settled_budget():
    recorder = Recorder(message(['Олена ', 'увійшла.'], usage_start={'input_tokens': 10, 'cache_creation_input_tokens': 5, 'cache_read_input_tokens': 100, 'output_tokens': 1},
        usage_delta={'input_tokens': 10, 'cache_creation_input_tokens': 5, 'cache_read_input_tokens': 100, 'output_tokens': 7, 'output_tokens_details': {'thinking_tokens': 3}}))
    events, accounting = run(recorder)
    assert ''.join(e.text for e in events if e.type == 'delta') == 'Олена увійшла.'
    assert events[-1].type == 'terminal' and events[-1].finish_reason == 'stop'
    assert events[-1].usage == {'prompt_tokens': 115, 'prompt_tokens_details': {'cached_tokens': 100}, 'completion_tokens': 7,
        'completion_tokens_details': {'reasoning_tokens': 3}, 'total_tokens': 122}
    assert accounting.finished == [(events[-1].usage, True, 'msg_1')] and accounting.before_calls == 1
    post = recorder.posts[0]
    assert 'temperature' not in post and post['stream'] is True and post['max_tokens'] == 900


@pytest.mark.req('DIRECT-PROVIDERS')
def test_refusal_is_a_marked_refusal_without_another_call():
    recorder = Recorder(message(['Не'], stop='refusal', stop_details={'type': 'refusal', 'category': 'cyber', 'explanation': 'x'}))
    events, _ = run(recorder)
    result = events[-1]
    assert result.type == 'error' and result.refusal and result.failure['category'] == 'refusal_unknown'
    assert result.failure['provider_category'] == 'cyber' and len(recorder.posts) == 1
    assert 'fallbacks' not in recorder.posts[0]


@pytest.mark.req('DIRECT-PROVIDERS')
def test_length_and_empty_answers_use_the_existing_messages():
    events, _ = run(Recorder(message([], stop='max_tokens', usage_delta={'output_tokens': 900, 'output_tokens_details': {'thinking_tokens': 900}})))
    assert events[-1].type == 'error' and events[-1].finish_reason == 'length' and 'reasoning' in events[-1].message
    events, _ = run(Recorder(message([], stop='end_turn')))
    assert events[-1].failure['category'] == 'empty_output'


@pytest.mark.req('DIRECT-PROVIDERS')
def test_cancel_mid_stream_closes_budget_as_incomplete():
    cancel = threading.Event()
    recorder = Recorder(message(['a', 'b', 'c']))
    accounting = Accounting()
    with httpx2.Client(transport=httpx2.MockTransport(recorder)) as http:
        events = []
        for event in AnthropicGenerationGateway(settings(), http, accounting).stream(context(), cancel):
            events.append(event)
            if event.type == 'delta':
                cancel.set()
    assert events[-1].type == 'cancelled'
    assert accounting.finished and accounting.finished[0][1] is False


@pytest.mark.req('DIRECT-PROVIDERS')
def test_http_error_is_safe_and_single():
    recorder = Recorder(b'', status=401)
    events, accounting = run(recorder)
    result = events[-1]
    assert result.type == 'error' and result.failure['category'] == 'authentication'
    assert KEY not in result.message and KEY not in json.dumps(result.failure) and len(recorder.posts) == 1


@pytest.mark.req('DIRECT-PROVIDERS')
def test_timeout_is_classified_as_timeout():
    def handler(request):
        if request.method == 'GET':
            return httpx2.Response(200, json=MODEL)
        raise httpx2.ReadTimeout('slow')
    events, _ = run(handler)
    assert events[-1].failure['category'] == 'timeout'


@pytest.mark.req('DIRECT-PROVIDERS')
def test_known_output_cap_blocks_before_post_and_budget():
    recorder = Recorder(message(['x']), model={**MODEL, 'max_tokens': 500})
    events, accounting = run(recorder)
    assert events[-1].failure['category'] == 'configuration' and recorder.posts == [] and accounting.before_calls == 0


@pytest.mark.req('DIRECT-PROVIDERS')
def test_no_budget_means_no_post_on_both_paths():
    recorder = Recorder(message(['x']))
    events, _ = run(recorder, accounting=Accounting(allow=False))
    assert events[-1].failure['category'] == 'budget' and recorder.posts == []
    with httpx2.Client(transport=httpx2.MockTransport(recorder)) as http:
        body = generation_request('draft', context().settings, 'С', 'Т', {})
        text, finish, usage, error = anthropic_complete(settings(), body, Accounting(allow=False), http_client=http)
        assert error.failure['category'] == 'budget' and recorder.posts == []
        text, finish, usage, error = anthropic_complete(settings(), body, None, http_client=http)
        assert error.failure['category'] == 'budget' and recorder.posts == []
        text, finish, usage, error = anthropic_complete(settings(), body, Accounting(), http_client=http)
        assert (text, finish, error) == ('x', 'stop', None) and usage['completion_tokens'] == 7


@pytest.mark.req('DIRECT-PROVIDERS')
def test_usage_merge_keeps_latest_values():
    assert anthropic_usage({'input_tokens': 4, 'output_tokens': 1}, {'output_tokens': 6}) == {
        'prompt_tokens': 4, 'prompt_tokens_details': {'cached_tokens': 0}, 'completion_tokens': 6, 'total_tokens': 10}
    assert anthropic_usage(None, {}) == {}



def budgeted(repo, story_id, provider, model, base_url):
    from datetime import datetime, timedelta, timezone
    from storygen.billing.models import Tariff
    from storygen.billing.service import save_tariff, set_limit
    set_limit(repo, 'story:' + story_id, '1', 0)
    save_tariff(repo, Tariff(provider=provider, model=model, base_url=base_url, input_per_million='3', output_per_million='15',
        source='https://example.test/pricing', kind='manual', expires_at=(datetime.now(timezone.utc) + timedelta(days=1)).isoformat()))


def stage(repo, scene, role, gateway):
    from storygen.generation.context import build_context
    from storygen.generation.stages import execute_stage
    return execute_stage(repo, scene.id, 'draft', build_context(repo, scene.id, 'draft', role), gateway, threading.Event(), lambda _: None)


@pytest.mark.req('DIRECT-PROVIDERS')
def test_refusal_through_execute_stage_records_the_model_004_mark(tmp_path):
    from storygen.providers.policy import endpoint
    from tests.generation.test_model_policy_stages import R, setup
    repo, [scene] = setup(tmp_path, R(1, 0, 0))
    budgeted(repo, scene.story_id, 'anthropic', 'claude-sonnet-5-5', 'https://api.anthropic.com')
    repo.model_policy('set_consent', role='writer', provider='anthropic', base_url=endpoint(settings()), model='claude-sonnet-5-5')
    recorder = Recorder(message(['Не'], stop='refusal', stop_details={'type': 'refusal', 'category': 'cyber'}))
    with httpx2.Client(transport=httpx2.MockTransport(recorder)) as http:
        attempt = stage(repo, scene, RoleSettings(provider=settings(), max_output_tokens=900), build_generation_gateway(settings(), http_client=http))
    assert attempt.state == 'failed' and len(recorder.posts) == 1, attempt.error
    [entry] = repo.model_policy('get_refusal', role='writer', provider='anthropic', base_url=endpoint(settings()), model='claude-sonnet-5-5')['refusals']
    assert entry['category'] == 'refusal_unknown' and entry['rating'] == [1, 0, 0]


@pytest.mark.req('DIRECT-PROVIDERS')
def test_claude_stage_reserves_and_settles_with_a_real_ledger(tmp_path):
    from tests.generation.test_model_policy_stages import setup
    repo, [scene] = setup(tmp_path)
    budgeted(repo, scene.story_id, 'anthropic', 'claude-sonnet-5-5', 'https://api.anthropic.com')
    recorder = Recorder(message(['Олена увійшла.'], usage_delta={'input_tokens': 10, 'cache_creation_input_tokens': 0, 'cache_read_input_tokens': 0, 'output_tokens': 7}))
    with httpx2.Client(transport=httpx2.MockTransport(recorder)) as http:
        attempt = stage(repo, scene, RoleSettings(provider=settings(), max_output_tokens=900), build_generation_gateway(settings(), http_client=http))
    assert attempt.state == 'completed', attempt.error
    [call] = repo.billing('calls', scope='story:' + scene.story_id)
    assert call['reserved_nanos'] > 0 and call['state'] != 'unresolved' and call['cost_source'] == 'priced_usage_estimate'
    # 10 input tokens at $3/M + 7 output tokens at $15/M.
    assert call['counted_nanos'] == 10 * 3000 + 7 * 15000


@pytest.mark.req('DIRECT-PROVIDERS')
def test_config_error_before_reserve_closes_nothing(tmp_path, monkeypatch):
    from tests.generation.test_model_policy_stages import setup
    repo, [scene] = setup(tmp_path)
    budgeted(repo, scene.story_id, 'anthropic', 'claude-sonnet-5-5', 'https://api.anthropic.com')
    monkeypatch.delenv('ANTHROPIC_API_KEY')
    recorder = Recorder(message(['x']))
    with httpx2.Client(transport=httpx2.MockTransport(recorder)) as http:
        attempt = stage(repo, scene, RoleSettings(provider=settings(), max_output_tokens=900), build_generation_gateway(settings(), http_client=http))
    assert attempt.state == 'failed' and recorder.posts == [] and repo.billing('calls', scope='story:' + scene.story_id) == []
