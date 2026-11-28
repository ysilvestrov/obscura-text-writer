"""DIRECT-PROVIDERS: Anthropic and OpenAI called directly with the author's own key (R-53)."""
from datetime import timedelta

import pytest

from storygen.billing.models import BudgetError, Tariff, utcnow
from storygen.billing.pricing import refresh
from storygen.providers.accounting import require_accounting
from storygen.providers.models import ProviderSettings, RoleSettings
from storygen.providers.requests import generation_request


def role(provider, **fields):
    model = 'claude-sonnet-5-5' if provider == 'anthropic' else 'gpt-5-mini'
    return RoleSettings(provider=ProviderSettings(provider=provider, model=model, **fields), temperature=0.7, max_output_tokens=900)


@pytest.mark.req('DIRECT-PROVIDERS')
@pytest.mark.parametrize('provider,url,key', [('anthropic', 'https://api.anthropic.com', 'ANTHROPIC_API_KEY'),
                                              ('openai', 'https://api.openai.com/v1', 'OPENAI_API_KEY')])
def test_official_endpoint_and_key_name(provider, url, key):
    settings = role(provider).provider
    assert (settings.base_url, settings.key_env, settings.timeout) == (url, key, 180)
    with pytest.raises(ValueError):
        ProviderSettings(provider=provider, model='m', base_url='https://openrouter.ai/api/v1')


@pytest.mark.req('DIRECT-PROVIDERS')
def test_effort_fields_belong_to_their_provider_and_stay_out_of_empty_dumps():
    with pytest.raises(ValueError):
        ProviderSettings(provider='openai', model='m', anthropic_effort='low')
    with pytest.raises(ValueError):
        ProviderSettings(provider='anthropic', model='m', openai_reasoning_effort='low')
    dumped = role('anthropic').provider.model_dump()
    assert 'anthropic_effort' not in dumped and 'openai_reasoning_effort' not in dumped
    assert role('anthropic', anthropic_effort='low').provider.model_dump()['anthropic_effort'] == 'low'
    # A stored role of another provider dumps exactly as before the fields existed.
    assert set(ProviderSettings(provider='openrouter', model='m').model_dump()) & {'anthropic_effort', 'openai_reasoning_effort'} == set()


@pytest.mark.req('DIRECT-PROVIDERS')
def test_anthropic_body_has_no_temperature():
    body = generation_request('draft', role('anthropic'), 'Система', 'Текст', {})
    assert body['max_tokens'] == 900
    assert 'temperature' not in body and 'stream_options' not in body


@pytest.mark.req('DIRECT-PROVIDERS')
def test_openai_body_uses_completion_cap_usage_and_no_temperature():
    body = generation_request('draft', role('openai'), 'Система', 'Текст', {})
    assert body['max_completion_tokens'] == 900
    assert 'max_tokens' not in body and 'temperature' not in body and 'reasoning_effort' not in body
    assert body['stream_options'] == {'include_usage': True}
    effort = generation_request('draft', role('openai', openai_reasoning_effort='low'), 'Система', 'Текст', {})
    assert effort['reasoning_effort'] == 'low'


@pytest.mark.req('DIRECT-PROVIDERS')
@pytest.mark.parametrize('provider', ['anthropic', 'openai'])
def test_paid_provider_needs_budget_and_a_manual_tariff(provider):
    settings = role(provider).provider
    with pytest.raises(BudgetError):
        require_accounting(settings, None)
    with pytest.raises(BudgetError, match='ручний тариф'):
        refresh(None, settings, None)
    tariff = Tariff(provider=provider, model=settings.model, base_url=settings.base_url, input_per_million='2',
        output_per_million='10', source='https://example.test/pricing', kind='manual', expires_at=(utcnow() + timedelta(days=30)).isoformat())
    assert tariff.price(1_000_000, 100_000) == 3 * 10**9


@pytest.mark.req('DIRECT-PROVIDERS')
def test_openai_stage_reserves_for_the_completion_cap_and_settles(tmp_path, monkeypatch):
    import json
    import threading
    import httpx
    from storygen.generation.context import build_context
    from storygen.generation.stages import execute_stage
    from storygen.providers.streaming import build_generation_gateway
    from tests.providers.test_anthropic_gateway import budgeted
    from tests.generation.test_model_policy_stages import setup
    monkeypatch.setenv('OPENAI_API_KEY', 'sk-test-not-a-real-key')
    repo, [scene] = setup(tmp_path)
    budgeted(repo, scene.story_id, 'openai', 'gpt-5-mini', 'https://api.openai.com/v1')
    posts = []

    def handler(request):
        if request.method == 'GET':
            return httpx.Response(200, json={'object': 'list', 'data': [{'id': 'gpt-5-mini', 'object': 'model', 'created': 0, 'owned_by': 'openai'}]})
        posts.append(json.loads(request.content))
        chunks = [{'id': 'c1', 'object': 'chat.completion.chunk', 'created': 0, 'model': 'gpt-5-mini', 'choices': [{'index': 0, 'delta': {'content': 'Олена увійшла.'}, 'finish_reason': None}]},
                  {'id': 'c1', 'object': 'chat.completion.chunk', 'created': 0, 'model': 'gpt-5-mini', 'choices': [{'index': 0, 'delta': {}, 'finish_reason': 'stop'}]},
                  {'id': 'c1', 'object': 'chat.completion.chunk', 'created': 0, 'model': 'gpt-5-mini', 'choices': [], 'usage': {'prompt_tokens': 10, 'completion_tokens': 7, 'total_tokens': 17}}]
        body = ''.join(f'data: {json.dumps(c, ensure_ascii=False)}\n\n' for c in chunks) + 'data: [DONE]\n\n'
        return httpx.Response(200, headers={'content-type': 'text/event-stream'}, content=body.encode())

    settings = role('openai').provider
    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        attempt = execute_stage(repo, scene.id, 'draft', build_context(repo, scene.id, 'draft', role('openai')),
            build_generation_gateway(settings, http_client=http), threading.Event(), lambda _: None)
    assert attempt.state == 'completed', attempt.error
    assert posts[0]['max_completion_tokens'] == 900 and 'max_tokens' not in posts[0] and posts[0]['stream_options'] == {'include_usage': True}
    [call] = repo.billing('calls', scope='story:' + scene.story_id)
    # The reserve counts the whole completion cap (900 output tokens at $15/M at least), and the call settles by usage.
    assert call['reserved_nanos'] >= 900 * 15000
    assert call['cost_source'] == 'priced_usage_estimate' and call['counted_nanos'] == 10 * 3000 + 7 * 15000
