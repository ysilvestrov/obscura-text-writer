"""Exact API bodies shared by budgeting, persistence and transport."""
import json


def strict_schema(model):
    schema = model.model_json_schema()
    def normalize(node):
        if isinstance(node, dict):
            node.pop('default', None)
            if 'properties' in node:
                node['required'] = list(node['properties'])
                node['additionalProperties'] = False
            for value in node.values(): normalize(value)
        elif isinstance(node, list):
            for value in node: normalize(value)
    normalize(schema)
    return schema


def venice_options(settings):
    return {'include_venice_system_prompt': settings.venice_include_system_prompt,
        'disable_thinking': settings.venice_disable_thinking, 'enable_web_search': 'off',
        'enable_web_scraping': False, 'enable_x_search': False}


def venice_reasoning(settings):
    if settings.venice_disable_thinking:
        return {'reasoning':{'enabled':False}}
    effort=getattr(settings,'venice_reasoning_effort',None)
    return {'reasoning':{'effort':effort}} if effort else {}


def openrouter_reasoning(settings):
    """OPENROUTER-REASONING: the documented `reasoning.effort`; 'none' disables reasoning (probe П5)."""
    effort=getattr(settings,'openrouter_reasoning_effort',None)
    return {'reasoning':{'effort':effort}} if effort else {}


def streams(stage, settings, context=None):
    """Whether the stage's request streams: the captured body decides, else the same rule as `generation_request`."""
    body = getattr(context, 'api_request', None)
    if body:
        return body.get('stream', True) is not False
    from ..generation.broken_text import stage_category
    return not (settings.provider.provider == 'venice' and stage_category(stage, settings.edit_mode) in (1, 2))


def generation_request(stage, settings, system, user, fragments):
    from ..generation.models import StoryBlueprint, WritersBrief
    from ..memory.models import MemorySnapshot
    from ..memory.journal import MemoryOperations
    from ..generation.copyediting import CopyEdits
    if stage == 'memory_facts':
        stage = 'memory'  # MEMORY-FACTS: the pass was measured on the memory request, its schema and schema name included
    provider = settings.provider
    body = {'model': provider.model, 'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}],
        'max_tokens': settings.max_output_tokens, 'temperature': settings.temperature, 'stream': True}
    if provider.provider in ('anthropic', 'openai'):
        # DIRECT-PROVIDERS-S02/S06: Claude (API 2026-10-21) and OpenAI reasoning models reject a sampling temperature;
        # OpenAI takes the output cap as max_completion_tokens and streams usage only on request.
        del body['temperature']
        if provider.provider == 'openai':
            body['max_completion_tokens'] = body.pop('max_tokens')
            body['stream_options'] = {'include_usage': True}
            if provider.openai_reasoning_effort: body['reasoning_effort'] = provider.openai_reasoning_effort
    if settings.stop_sequences: body['stop'] = settings.stop_sequences
    from ..generation.broken_text import stage_category
    if provider.provider == 'venice' and stage_category(stage, settings.edit_mode) in (1, 2):
        # Spec 2026-11-17-broken-letters-guard: Venice's streaming detokenizer can split a Cyrillic letter into two
        # U+FFFD; stages whose reply the author cannot edit or accepts by units wait for the whole answer instead.
        body['stream'] = False
    elif provider.include_usage and provider.provider != 'anthropic': body['stream_options'] = {'include_usage': True}
    if provider.provider == 'local' and provider.local_disable_thinking:
        body['reasoning_effort'] = 'none'
    if provider.provider == 'venice':
        body['venice_parameters'] = venice_options(provider)
        body.update(venice_reasoning(provider))
    if provider.provider == 'openrouter':
        body.update(openrouter_reasoning(provider))
    structured = stage in {'prepare', 'brief', 'memory','classify','publication_suggest','audit_brief','audit_prose','audit_memory','character_extract','memory_entities',
        'place_setting','place_compare','fact_tags','fact_canon','fact_arbiter','fact_judge','literary'} or (stage == 'edit' and settings.edit_mode == 'patches')
    if provider.response_mode == 'json_schema' and stage.startswith('fact_'):  # FACT-CHECK: the schemas the bench measured
        from ..factcheck.prompts import SCHEMAS
        body['response_format'] = {'type': 'json_schema', 'json_schema': {'name': stage, 'strict': True, 'schema': SCHEMAS[stage]}}
    elif provider.response_mode == 'json_schema' and structured:
        wire3_bounds = wire4_bounds = None
        if stage.startswith('audit_'):
            from ..generation.audit_output import AuditResponse
            model=AuditResponse
        elif stage=='character_extract':
            from ..characters.extract import ExtractResponse, PlacesResponse
            model=PlacesResponse if fragments.get('extract_scope')=='places' else ExtractResponse  # LOCATION-ENTRIES §5
        elif stage=='memory_entities':
            from ..memory.entity_marking import EntityResponse
            model=EntityResponse
        elif stage=='place_setting':
            from ..location_setting import SettingResponse
            model=SettingResponse
        elif stage=='place_compare':
            from ..place_compare import CompareResponse
            model=CompareResponse
        elif stage=='literary':
            from ..generation.literary_output import LiteraryResponse
            model=LiteraryResponse
        elif stage=='publication_suggest':
            from ..publication_suggestions import PublicationSuggestions
            model=PublicationSuggestions
        elif stage=='classify':
            from ..generation.edit_classification import Classification
            model=Classification
        elif stage == 'memory' and settings.memory_mode == 'evidence_delta' and fragments.get('memory_wire_version') in ('4', '5'):
            from ..memory.wire_v4 import MemoryWireV4
            model = MemoryWireV4
            wire4_bounds = fragments.get('memory_schema_bounds')
            if fragments['memory_wire_version'] == '5' and not wire4_bounds:
                # v5 has no static schema: falling back to the v4 one would ask the model for an answer v5 parsing rejects.
                from ..memory.wire_v5 import V5_BOUNDS_REQUIRED
                raise ValueError(V5_BOUNDS_REQUIRED)
        elif stage == 'memory' and settings.memory_mode == 'evidence_delta' and fragments.get('memory_wire_version') == '3':
            from ..memory.wire_v3 import MemoryWireV3, memory_wire_v3_schema
            model = MemoryWireV3
            wire3_bounds = fragments.get('memory_schema_bounds')
        else:
            model = CopyEdits if stage == 'edit' else MemoryOperations if stage == 'memory' and settings.memory_mode == 'evidence_delta' else {'prepare': StoryBlueprint, 'brief': WritersBrief, 'memory': MemorySnapshot}[stage]
        schema = None
        if wire3_bounds:
            schema = memory_wire_v3_schema(json.loads(wire3_bounds))
        if wire4_bounds:
            from ..memory.wire_v4 import memory_wire_v4_schema
            from ..memory.wire_v5 import memory_wire_v5_schema
            schema = (memory_wire_v5_schema if fragments['memory_wire_version'] == '5' else memory_wire_v4_schema)(json.loads(wire4_bounds))
        schema = schema if schema is not None else strict_schema(model)
        if stage == 'memory' and settings.memory_mode == 'snapshot' and fragments.get('expected_source_prose_ids'):
            allowed = json.loads(fragments['expected_source_prose_ids'])
            schema['properties']['source_prose_ids'].update({'minItems': len(allowed), 'maxItems': len(allowed), 'items': {'type': 'string', 'enum': allowed}})
            schema['$defs']['MemoryEntry']['properties']['source_version_id']['enum'] = allowed
        body['response_format'] = {'type': 'json_schema', 'json_schema': {'name': stage, 'strict': True, 'schema': schema}}
    return body


def evaluation_request(config, request):
    body = {'model': config.model, 'messages': request.messages, 'max_tokens': request.max_output_tokens}
    if request.temperature is not None: body['temperature'] = request.temperature
    if request.response_mode == 'json_schema':
        body['response_format'] = {'type': 'json_schema', 'json_schema': {'name': 'story_evaluation', 'strict': True, 'schema': request.response_schema}}
        if config.provider == 'openrouter': body['provider'] = {'require_parameters': True}
    if config.provider == 'local' and config.local_disable_thinking:
        body['reasoning_effort'] = 'none'
    if config.provider == 'venice':
        body['venice_parameters'] = venice_options(config)
        body.update(venice_reasoning(config))
    return body


def sdk_arguments(body):
    """The SDK's extra_body becomes these same top-level JSON fields."""
    args = dict(body)
    extra = {key: args.pop(key) for key in ('venice_parameters', 'provider', 'reasoning') if key in args}
    if extra: args['extra_body'] = extra
    return args
