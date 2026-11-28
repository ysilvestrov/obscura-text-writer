"""Public catalog metadata and known limits; never infer missing prices/caps."""
from .models import ModelOption, REASONING_EFFORTS, ReasoningCapability
from ..billing.models import Tariff
from ..billing.pricing import from_catalog, ENDPOINTS
from .cloud import MANUAL_TARIFF_ONLY


class ModelLimitsError(ValueError):
    pass


def known_limit(value):
    if isinstance(value,str) and value.isascii() and value.isdecimal() and len(value)<=20:value=int(value)
    return value if type(value) is int and value > 0 else None


def _anthropic_efforts(row):
    """DIRECT-PROVIDERS: `capabilities.effort` lists the levels the model accepts."""
    caps = row.get('capabilities')
    effort = caps.get('effort') if isinstance(caps, dict) else None
    if not isinstance(effort, dict) or effort.get('supported') is not True:
        return None
    levels = [level for level in ('max','xhigh','high','medium','low') if isinstance(effort.get(level), dict) and effort[level].get('supported') is True]
    return ReasoningCapability(mandatory=False, efforts=levels)


def reasoning_capability(provider, row):
    """OPENROUTER-REASONING: the catalog's `reasoning` object; omitted `supported_efforts` means no level choice."""
    if provider == 'anthropic':
        return _anthropic_efforts(row)
    data = row.get('reasoning') if provider == 'openrouter' else None
    if not isinstance(data, dict):
        return None
    efforts = data.get('supported_efforts', [])
    if efforts is not None:
        efforts = [value for value in efforts if value in REASONING_EFFORTS] if isinstance(efforts, list) else []
    default_effort = data.get('default_effort')
    return ReasoningCapability(mandatory=data.get('mandatory') is True,
        default_enabled=data['default_enabled'] if isinstance(data.get('default_enabled'), bool) else None,
        efforts=efforts, default_effort=default_effort if isinstance(default_effort, str) else None)


def model_option(provider, row, repo=None):
    spec = row.get('model_spec')
    spec = spec if isinstance(spec,dict) else {}
    top = row.get('top_provider')
    top = top if isinstance(top,dict) else {}
    context = spec.get('availableContextTokens') if provider == 'venice' else row.get('context_length')
    output = spec.get('maxCompletionTokens') if provider == 'venice' else top.get('max_completion_tokens')
    if provider == 'anthropic':
        context, output = row.get('max_input_tokens'), row.get('max_tokens')
    tariff = None
    if provider in ENDPOINTS:
        if provider not in MANUAL_TARIFF_ONLY:
            try:
                tariff = from_catalog(provider, row['id'], row)
            except (KeyError, TypeError, ValueError, ArithmeticError):
                pass
        if repo is not None:
            raw = repo.billing('tariff_get', provider=provider, model=row['id'], base_url=ENDPOINTS[provider])
            if raw:
                try:saved = Tariff.model_validate(raw)
                except ValueError:raise ValueError('Некоректний збережений тариф; перевірте бюджет') from None
                if (saved.provider,saved.model,saved.base_url)!=(provider,row['id'],ENDPOINTS[provider]):
                    raise ValueError('Збережений тариф належить іншій моделі або endpoint')
                if saved.kind == 'manual' or saved.current(): tariff = saved
    name = spec.get('name') if provider == 'venice' else row.get('display_name') if provider == 'anthropic' else row.get('name')
    privacy, tee, schema, uncensored = 'unknown', False, None, None
    if provider == 'venice':
        caps = spec.get('capabilities')
        caps = caps if isinstance(caps,dict) else {}
        privacy = spec.get('privacy') if spec.get('privacy') in ('anonymized','private') else 'unknown'
        tee = caps.get('supportsTeeAttestation') is True or caps.get('supportsE2EE') is True
        schema = caps.get('supportsResponseSchema') is True if 'supportsResponseSchema' in caps else None
        uncensored = spec.get('uncensored') is True
    elif provider == 'openrouter' and isinstance(row.get('supported_parameters'),list):
        schema = 'structured_outputs' in row['supported_parameters']
    elif provider == 'anthropic':
        caps = row.get('capabilities')
        support = caps.get('structured_outputs') if isinstance(caps, dict) else None
        schema = support.get('supported') if isinstance(support, dict) and isinstance(support.get('supported'), bool) else None
    from .retirement import retirement_from
    return ModelOption(reasoning=reasoning_capability(provider,row),id=row['id'], name=name if isinstance(name,str) and name else None, context_tokens=known_limit(context),
        max_output_tokens=known_limit(output), uncensored=uncensored, tariff=tariff, privacy=privacy, tee=tee, supports_schema=schema,
        retirement=retirement_from(provider,row))


def validate_limits(context_cap, output_cap, context_tokens=None, max_output_tokens=None):
    for value, cap, label in [(context_tokens, known_limit(context_cap), 'Контекст'), (max_output_tokens, known_limit(output_cap), 'Вихідний ліміт')]:
        if cap is not None and value is not None and value > cap:
            raise ModelLimitsError(f'{label} {value} перевищує ліміт вибраної моделі {cap} токенів. Змініть налаштування; автоматичного повтору немає.')
