"""FACT-CHECK-S05: the preview of the fact check — scenes, calls bound, prices, warnings and the plan fingerprint.

Read-only: nothing is written, no request is built and no model is called. The same plan is the readiness of a `fact_check`
run. The fingerprint needs no tags: it names the material, the executors and the money, not the requests of the run."""
import hashlib
import json
from decimal import Decimal
from math import ceil

from ..authoring.blueprints import get_role_settings
from .fact_check_context import FACT_CHECK_STAGES, LIMITS, resolve_executor, stage_role
from .facts_context import NO_AUDITOR, pass_effort

PLAN_CHANGED = 'План перевірки фактів змінився; перегляньте знову'
RUNNING = 'Перевірка фактів уже виконується'
DONE = 'Перевірку фактів завершено; запустіть нову'
NO_MEMORY_ROLE = 'Налаштуйте Архіваріуса: розмітку й пошук суперечностей робить його модель'
NO_SCENES = 'Немає сцен із завершеною прозою для перевірки фактів'
NOT_FOR_SCENE = 'сцени-спогади й книга світу не перевіряються на факти'
NO_PROSE = 'сцена не має завершеної прози'
CANON_CALLS, ARBITER_CALLS, JUDGE_CALLS = 2, 12, 2  # of a run, of a scene, of a scene
# Medians of the bench (input, output); usually 3 arbiter requests and 0.6 of a judge call per scene.
TYPICAL = {'fact_tags': (6_750, 11_000), 'fact_canon': (2_600, 3_300), 'fact_arbiter': (9_000, 1_100), 'fact_judge': (5_600, 170)}
ARBITER_TYPICAL, JUDGE_TYPICAL = 3, Decimal('0.6')
MEASURED = {'memory': {'provider': 'anthropic', 'model': 'claude-haiku-5-5'},
            'auditor': {'provider': 'anthropic', 'model': 'claude-sonnet-5-5', 'effort': 'low'}}


def executors(repo, story_id: str) -> dict:
    roles = get_role_settings(repo, story_id)
    return {stage: resolve_executor(roles, stage) for stage in FACT_CHECK_STAGES}


def no_role(found: dict) -> str | None:
    """Why the check has no executor, or None."""
    return NO_MEMORY_ROLE if found['fact_tags'] is None else NO_AUDITOR if found['fact_judge'] is None else None


def tag_bound(untagged: int) -> int:
    from ..factcheck.tagging import TAG_BATCH
    return 4 * ceil(untagged / TAG_BATCH) + 2 if untagged else 0


def tag_batch_size(settings) -> int:
    """Records whose usual labels fit the output of the role."""
    from ..factcheck.tagging import TAG_BATCH
    return max(1, min(TAG_BATCH, settings.max_output_tokens * TAG_BATCH // TYPICAL['fact_tags'][1]))


def stage_calls(untagged: int, scenes: int) -> dict[str, int]:
    return {'fact_tags': tag_bound(untagged), 'fact_canon': CANON_CALLS,
            'fact_arbiter': ARBITER_CALLS * scenes, 'fact_judge': JUDGE_CALLS * scenes}


def story_records(inputs) -> dict:
    """key -> record: every fact of the book any scene has or sees."""
    out = {}
    for item in inputs.values():
        for side in (item.past, item.own):
            out.update((record.key, record) for record in side)
    return out


def untagged_keys(repo, story_id: str, language: str, records, model: str) -> list[str]:
    from ..factcheck.prompts import prompt_id
    from ..storage.fact_check import load_tags
    known = load_tags(repo, story_id, records, model, prompt_id('fact_tags', language))
    return [key for key in records if key not in known]


def stage_prices(repo, found: dict) -> tuple[dict[str, int | None], str | None]:
    """Nanos of one call of each stage at its bound (None for a local model), and why a cloud model has no price."""
    from .audit_cost import CLOUD, current_tariff
    prices, reason = {}, None
    for stage, settings in found.items():
        prices[stage] = None
        if settings.provider.provider in CLOUD:
            tariff, why = current_tariff(repo, settings)
            if tariff is None:
                reason = reason or why
            else:
                prices[stage] = tariff.price(LIMITS[stage].input_tokens, settings.max_output_tokens)
    return prices, reason


def _cost(repo, found: dict, calls: dict[str, int], untagged: int, scenes: int) -> dict:
    from ..factcheck.tagging import TAG_BATCH
    from .audit_cost import CLOUD, current_tariff, usd
    prices, reason = stage_prices(repo, found)
    if reason or not any(s.provider.provider in CLOUD for s in found.values()):
        return {'total_usd': None, 'typical_usd': None, 'reason': reason}
    usual = {'fact_tags': ceil(untagged / TAG_BATCH), 'fact_canon': 1,
             'fact_arbiter': ARBITER_TYPICAL * scenes, 'fact_judge': JUDGE_TYPICAL * scenes}
    typical = Decimal(0)
    for stage, price in prices.items():
        if price is not None:
            tariff, _ = current_tariff(repo, found[stage])
            size, output = TYPICAL[stage]
            typical += usual[stage] * tariff.price(size, min(output, found[stage].max_output_tokens))
    total = sum((price or 0) * calls[stage] for stage, price in prices.items())
    return {'total_usd': usd(total), 'typical_usd': usd(ceil(typical)), 'reason': None}


def _limits_hint(found: dict) -> list[dict]:
    """Role limits too small for some request the stages may build: without a token profile a byte counts as a token."""
    rows = {}
    for stage, settings in found.items():
        for kind, need, have in (('context', LIMITS[stage].input_bytes + settings.max_output_tokens, settings.context_tokens),
                                 ('chars', LIMITS[stage].input_bytes, settings.max_input_chars),
                                 ('output', TYPICAL[stage][1], settings.max_output_tokens)):  # a usual answer would be cut
            key = (stage_role(stage), kind)
            if have < need and need > rows.get(key, {'need': 0})['need']:
                rows[key] = {'role': key[0], 'kind': kind, 'need': need, 'have': have}
    return list(rows.values())


def _scope(view, story, scene_id, pending):
    """(scenes the run checks in book order, skipped with reasons)."""
    from ..memory.story_time import is_flashback
    from .fact_check_input import has_input
    scenes = view.peek_scenes(story.id)
    if pending is not None:  # a resume checks what its checkpoint still has, whatever else changed in the book
        return [s for s in scenes if s.id in pending], []
    if scene_id is None:
        return [s for s in scenes if has_input(view, s)], []
    scene = view.peek_scene(scene_id)
    if has_input(view, scene):
        return [scene], []
    return [], [{'scene_id': scene_id, 'reason': NOT_FOR_SCENE if story.series_bible or is_flashback(scene) else NO_PROSE}]


def _policy_problem(repo, view, story, found, inputs, scenes) -> str | None:
    """MODEL-003/004 and the edition limit over every scene whose text or facts a request of the role carries."""
    from ..providers.policy import request_rating
    from ..rating.guard import enforce_edition_limit
    from .readiness import _check_model_policy
    checked = [scene.id for scene in scenes]
    judged = [*checked, *{r.source for id in checked if id in inputs for r in inputs[id].past}]
    read = [*judged, *{r.source for r in story_records(inputs).values()}]
    active = {scene.id: scene for scene in view.peek_scenes(story.id)}
    try:
        enforce_edition_limit(story)
        for stage, ids in (('fact_tags', read), ('fact_judge', judged)):
            ids = [id for id in dict.fromkeys(ids) if id in active]
            for id in ids:
                enforce_edition_limit(story, active[id])
            _check_model_policy(repo, stage_role(stage), found[stage].provider, request_rating(view, story, ids))
    except ValueError as blocked:  # ModelPolicyBlocked is one
        return str(blocked)
    return None


def pending_scenes(checkpoint: dict | None) -> list[str] | None:
    """Scenes a resume still has to check; None for a run that has not started."""
    if not checkpoint or checkpoint.get('phase') == 'done':
        return None
    return list(checkpoint['pending'])


def fact_check_plan(repo, story_id: str, scene_id: str | None = None, again: bool = False, view=None,
                    checkpoint: dict | None = None) -> dict:
    from ..characters.extract_plan import NO_BUDGET_LIMIT, _tariff
    from .audit_cost import CLOUD
    from .fact_check_input import coverage_warning, has_input, story_inputs
    view = view if view is not None else repo.context_view(story_id)
    story = view.peek_story(story_id)
    scenes, skipped = _scope(view, story, scene_id, pending_scenes(checkpoint))
    result = {'ready': False, 'reason': None, 'scenes': [s.id for s in scenes], 'skipped': skipped, 'untagged': 0, 'calls_bound': 0,
              'cost': {'total_usd': None, 'typical_usd': None, 'reason': None}, 'models': None, 'measured': MEASURED,
              'experimental': story.language != 'en', 'prompt_json': False, 'warning': None, 'limits_hint': [], 'plan_fingerprint': None}
    found = executors(repo, story_id)
    if reason := no_role(found):
        result['reason'] = reason
        return result
    result['models'] = {stage.removeprefix('fact_'): {'provider': s.provider.provider, 'model': s.provider.model, 'effort': pass_effort(s)}
                        for stage, s in found.items()}
    result['prompt_json'] = any(s.provider.response_mode != 'json_schema' for s in found.values())
    result['limits_hint'] = _limits_hint(found)
    inputs = story_inputs(view)
    result['untagged'] = len(untagged_keys(repo, story_id, story.language, story_records(inputs), found['fact_tags'].provider.model))
    result['warning'] = coverage_warning(view, {s.id: inputs[s.id] for s in scenes if s.id in inputs})
    if scenes:
        calls = stage_calls(result['untagged'], len(scenes))
        result['calls_bound'] = sum(calls.values())
        result['cost'] = _cost(repo, found, calls, result['untagged'], len(scenes))
    limit = repo.billing('summary', scope='story:' + story.id)['limit_nanos']
    if not scenes:
        result['reason'] = skipped[0]['reason'] if skipped else NO_SCENES
    elif limit is None and any(s.provider.provider in CLOUD for s in found.values()):
        result['reason'] = NO_BUDGET_LIMIT
    else:
        result['reason'] = _policy_problem(repo, view, story, found, inputs, scenes)
    result['ready'] = result['reason'] is None
    payload = {
        'scenes': result['scenes'], 'skipped': skipped, 'again': again, 'untagged': result['untagged'],
        'heads': [[s.id, s.heads.get('prose'), s.heads.get('memory')] for s in view.peek_scenes(story.id) if has_input(view, s)],
        'series_start': story.series_start_version_id, 'layers': story.memory_facts_heads,
        'removed': [item.model_dump() for item in story.memory_facts_removed],
        'executors': {stage: {'provider': s.provider.provider, 'model': s.provider.model, 'base_url': s.provider.base_url,
                              'effort': pass_effort(s), 'mode': s.provider.response_mode, 'context': s.context_tokens,
                              'chars': s.max_input_chars, 'output': s.max_output_tokens, 'tariff': _tariff(repo, s)}
                      for stage, s in found.items()},
        'limits': [[stage, item.input_bytes, item.input_tokens, item.output_tokens] for stage, item in LIMITS.items()],
        'budget_limit_nanos': limit}
    result['plan_fingerprint'] = hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(',', ':'), default=str).encode('utf-8')).hexdigest()
    return result


def readiness(repo, request, view=None, checkpoint: dict | None = None) -> dict:
    """The readiness shape of the queue (`generation.readiness.preview`) over the check plan."""
    plan = fact_check_plan(repo, request.story_id, request.scene_id, request.fact_check_again, view, checkpoint)
    roles = {role: {key: plan['models'][name][key] for key in ('provider', 'model')}
             for role, name in (('memory', 'arbiter'), ('auditor', 'judge'))} if plan['models'] else {}
    result = {**plan, 'roles': roles, 'calls': plan['calls_bound'], 'evaluator': None, 'warnings': []}
    if pending_scenes(checkpoint) is None:
        return result
    from .audit_cost import usd  # a resume calls at most what is left of the bound priced at start
    left = max(checkpoint['calls_bound'] - checkpoint['calls'], 0)
    stages = FACT_CHECK_STAGES if checkpoint['phase'] in {'tagging', 'canon'} else ('fact_arbiter', 'fact_judge')
    # A refusal advises another model: the dearer of the model at start and the one set now.
    current, reason = stage_prices(repo, executors(repo, request.story_id)) if plan['models'] else ({}, None)
    prices = [price for found in (checkpoint['per_call_nanos'], current) for stage in stages if (price := found.get(stage)) is not None]
    result.update(calls=left, cost={'total_usd': usd(max(prices) * left) if prices and reason is None else None, 'typical_usd': None,
                                    'reason': reason})
    if plan['models'] and not (plan['scenes'] and left):  # nothing is left to ask: the run ends with its summary
        result.update(ready=True, reason=None)
    return result
