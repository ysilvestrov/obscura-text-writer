"""DIRECT-PROVIDERS: Claude through the official `anthropic` SDK, behind the same GenerationGateway protocol.

The request is still built by `generation_request` (an OpenAI-shaped body: it is the budget identity, the token
measurement and the frozen `api_request` of the attempt); `messages_arguments` translates it for the Messages API.
No sampling temperature (API 2026-10-21 rejects it), no SDK retries, no server-side refusal fallbacks (MODEL-002).
"""
import threading
from types import SimpleNamespace
from typing import Iterator

from ..billing.models import BudgetError
from .accounting import require_accounting
from .catalog import ModelLimitsError, validate_limits
from .client import ProviderConfigurationError
from .models import ProviderSettings
from .policy import ModelPolicyBlocked
from .retirement import retirement_from
from .secrets import resolve_key
from .streaming import (GenerationEvent, WHITESPACE_RUNAWAY_LIMIT, empty_output_message, output_limit_message,
    provider_failure_event, whitespace_runaway_message)

# stop_reason → the finish_reason vocabulary the rest of the pipeline already speaks.
FINISH = {'end_turn': 'stop', 'stop_sequence': 'stop', 'max_tokens': 'length', 'refusal': 'refusal'}
USAGE_FIELDS = ('input_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens', 'output_tokens')


def build_anthropic_client(settings: ProviderSettings, http_client=None):
    """`http_client` must be an `httpx2.Client`: SDK 2.x rejects `httpx` clients."""
    import anthropic
    key = resolve_key(settings.key_env)
    if not key:
        raise ProviderConfigurationError('Ключ провайдера не знайдено: збережіть його в налаштуваннях підключення (сховище ключів) або задайте змінною середовища.')
    return anthropic.Anthropic(api_key=key, base_url=settings.base_url, timeout=settings.timeout, max_retries=0, http_client=http_client)


def messages_arguments(body: dict, settings: ProviderSettings) -> dict:
    """Translate one `generation_request` body (system + user) into `messages.stream(...)` arguments."""
    import anthropic
    messages = body.get('messages') or []
    if [m.get('role') for m in messages] != ['system', 'user'] or not all(isinstance(m.get('content'), str) for m in messages):
        raise ProviderConfigurationError('Запит до Anthropic має містити одну системну інструкцію й одне повідомлення користувача.')
    args = {'model': body['model'], 'system': messages[0]['content'], 'messages': [{'role': 'user', 'content': messages[1]['content']}],
        'max_tokens': body['max_tokens']}
    if body.get('stop'):
        args['stop_sequences'] = list(body['stop'])
    output = {}
    schema = (body.get('response_format') or {}).get('json_schema', {}).get('schema')
    if schema is not None:
        # Claude rejects length/number/array-size keywords; the SDK moves them into descriptions and the local
        # decoders still enforce them (MODEL-JSON).
        output['format'] = {'type': 'json_schema', 'schema': anthropic.transform_schema(schema)}
    if settings.anthropic_effort:
        output['effort'] = settings.anthropic_effort
    if output:
        args['output_config'] = output
    return args


def _plain(value) -> dict:
    if value is None:
        return {}
    if isinstance(value, dict):
        return value
    try:
        return value.model_dump(exclude_none=True)
    except Exception:
        return {}


def anthropic_usage(*reports) -> dict:
    """Usage in the shape the ledger reads. Later reports win per field (message_delta repeats running totals)."""
    merged = {}
    for report in reports:
        raw = _plain(report)
        for key in USAGE_FIELDS:
            if type(raw.get(key)) is int and raw[key] >= 0:
                merged[key] = raw[key]
        details = raw.get('output_tokens_details')
        if isinstance(details, dict) and type(details.get('thinking_tokens')) is int:
            merged['thinking_tokens'] = details['thinking_tokens']
    if 'input_tokens' not in merged and 'output_tokens' not in merged:
        return {}
    cache_write, cache_read = merged.get('cache_creation_input_tokens', 0), merged.get('cache_read_input_tokens', 0)
    usage = {}
    if 'input_tokens' in merged:
        usage['prompt_tokens'] = merged['input_tokens'] + cache_write + cache_read
        usage['prompt_tokens_details'] = {'cached_tokens': cache_read}
    if 'output_tokens' in merged:
        usage['completion_tokens'] = merged['output_tokens']
        if 'thinking_tokens' in merged:
            usage['completion_tokens_details'] = {'reasoning_tokens': merged['thinking_tokens']}
    if 'prompt_tokens' in usage and 'completion_tokens' in usage:
        usage['total_tokens'] = usage['prompt_tokens'] + usage['completion_tokens']
    return usage


class AnthropicGenerationGateway:
    def __init__(self, settings: ProviderSettings, http_client=None, accounting=None):
        self.settings = settings
        self.http_client = http_client
        self.accounting = accounting
        # MODEL-RETIREMENT-S02: the removal notice the catalog gave for the called model.
        self.retirement = None

    def bind_accounting(self, accounting):
        self.accounting = accounting

    def stream(self, context, cancel: threading.Event) -> Iterator[GenerationEvent]:
        from .requests import generation_request
        body = context.api_request or generation_request(context.stage, context.settings, context.system_text, context.user_text, context.fragments)
        output_limit = body.get('max_tokens')
        request_context = context.estimated_tokens + (output_limit if type(output_limit) is int and output_limit > 0 else context.settings.max_output_tokens)
        yield from self.events(body, cancel, context, request_context)

    def events(self, body, cancel, context, request_context=None) -> Iterator[GenerationEvent]:
        if cancel.is_set():
            yield GenerationEvent(type='cancelled')
            return
        finish = stop_details = response_id = used_key = None
        usage, reports = {}, []
        has_text = complete = False
        blank_run = 0
        client = None
        try:
            require_accounting(self.settings, self.accounting)
            client = build_anthropic_client(self.settings, self.http_client)
            used_key = client.api_key
            args = messages_arguments(body, self.settings)
            structured = 'output_config' in args and 'format' in args['output_config']
            info = client.models.retrieve(self.settings.model).model_dump()
            self.retirement = retirement_from('anthropic', info)
            validate_limits(info.get('max_input_tokens'), info.get('max_tokens'), request_context, args['max_tokens'])
            if cancel.is_set():
                yield GenerationEvent(type='cancelled')
                return
            if self.accounting and not self.accounting.before(self.settings, body, client, cancelled=cancel.is_set):
                yield GenerationEvent(type='cancelled')
                return
            with client.messages.stream(**args) as stream:
                for event in stream:
                    if cancel.is_set():
                        usage = anthropic_usage(*reports)
                        yield GenerationEvent(type='cancelled', usage=usage)
                        return
                    if event.type == 'message_start':
                        response_id = event.message.id
                        reports.append(event.message.usage)
                    elif event.type == 'message_delta':
                        reports.append(event.usage)
                        finish = event.delta.stop_reason or finish
                        stop_details = getattr(event.delta, 'stop_details', None) or stop_details
                    elif event.type == 'content_block_delta' and getattr(event.delta, 'type', None) == 'text_delta' and event.delta.text:
                        text = event.delta.text
                        has_text = True
                        yield GenerationEvent(type='delta', text=text)
                        if structured:
                            stripped = text.rstrip()
                            blank_run = blank_run + len(text) if not stripped else len(text) - len(stripped)
                            if blank_run > WHITESPACE_RUNAWAY_LIMIT:
                                usage = anthropic_usage(*reports)
                                yield GenerationEvent(type='error', usage=usage, message=whitespace_runaway_message(), failure={'category': 'degenerate_output'})
                                return
            usage = anthropic_usage(*reports)
            complete = finish is not None
            reason = FINISH.get(finish, finish)
            if cancel.is_set():
                yield GenerationEvent(type='cancelled', usage=usage)
            elif reason == 'stop' and has_text:
                yield GenerationEvent(type='terminal', finish_reason='stop', usage=usage)
            elif reason == 'length':
                yield GenerationEvent(type='error', finish_reason='length', usage=usage, message=output_limit_message(context, usage, has_text))
            elif reason == 'stop':
                yield GenerationEvent(type='error', finish_reason='stop', usage=usage, message=empty_output_message(context, usage), failure={'category': 'empty_output'})
            elif reason == 'refusal':
                category = getattr(stop_details, 'category', None)
                yield GenerationEvent(type='error', finish_reason='refusal', usage=usage, refusal=True, message='Відповідь відхилено моделлю. Автоматичного повтору немає.',
                    failure={'category': 'refusal_unknown', 'message': 'Відповідь відхилено моделлю.', 'provider_category': category if isinstance(category, str) else None})
            else:
                yield GenerationEvent(type='error', finish_reason=reason, usage=usage, message='Немає повної відповіді з finish_reason=stop')
        except BudgetError as exc:
            yield GenerationEvent(type='error', usage=usage, message=str(exc), failure={'category': 'budget', 'message': str(exc)})
        except ModelPolicyBlocked as exc:
            yield GenerationEvent(type='error', usage=usage, message=str(exc), failure={'category': 'model_policy', 'message': str(exc)})
        except (ModelLimitsError, ProviderConfigurationError) as exc:
            yield GenerationEvent(type='error', usage=usage, message=str(exc), failure={'category': 'configuration', 'message': str(exc)})
        except Exception as exc:
            usage = usage or anthropic_usage(*reports)
            yield provider_failure_event(exc, context, self.settings, used_key, cancel, finish, usage)
        finally:
            # A caller-supplied http client stays open: the caller owns it (tests, the stand).
            if client is not None and self.http_client is None:
                client.close()
            if self.accounting:
                self.accounting.finish(self.settings, usage or anthropic_usage(*reports), complete=complete, response_id=response_id)


def anthropic_complete(settings: ProviderSettings, body: dict, accounting, cancel: threading.Event | None = None, *, stage='draft', http_client=None):
    """One budgeted Claude call without a scene context: (text, finish_reason, usage, error_event_or_None).

    Same guard as the product path: no POST without a scope limit, a current tariff and a reserve."""
    cancel = cancel or threading.Event()
    shim = SimpleNamespace(stage=stage, settings=SimpleNamespace(max_output_tokens=body.get('max_tokens')))
    gateway = AnthropicGenerationGateway(settings, http_client, accounting)
    text, last = [], None
    for event in gateway.events(body, cancel, shim, None):
        if event.type == 'delta':
            text.append(event.text)
        else:
            last = event
    finish = last.finish_reason if last else None
    usage = last.usage if last else {}
    return ''.join(text), finish, usage, (None if last and last.type == 'terminal' else last)
