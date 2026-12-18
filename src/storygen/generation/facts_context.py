"""Executor and context of the `memory_facts` stage (MEMORY-FACTS-S04).

The request is the memory-stage request of the scene with the facts overlay as its previous memory and the pass head on the
built-in memory prompt; the Auditor's model answers it with the Auditor's own effort (#486), `medium` only for an Anthropic
Auditor without one. Custom prompts are not read. A scene whose request
cannot be built gives the reason to skip it, never a truncated request."""
import hashlib
import json
from collections.abc import Mapping

from ..providers.models import RoleSettings
from .context import ContextBundle

# The pass was measured on Sonnet 5.5 at medium: an Anthropic Auditor without an effort keeps it. Others send none of their own.
PASS_EFFORT = 'medium'
PASS_OUTPUT_TOKENS = 4000
# Owner, 2026-12-02: a body of at most 96 000 bytes, priced as 40 000 tokens.
PASS_INPUT_TOKENS = 40_000
PASS_INPUT_BYTES = 96_000
NO_AUDITOR = 'Налаштуйте Ревізора або Стиліста: сталі факти читає модель Ревізора'
NO_PAST = 'спершу створіть пам’ять попередніх сцен'
NO_PROSE = 'сцена не має завершеної прози'
NOT_FOR_SCENE = 'сцени-спогади й книга світу не мають доповнення пам’яті'
BAD_OVERLAY = 'пам’ять перед сценою й доповнення попередніх сцен не складаються в один журнал'
TOO_LARGE = f'запит більший за {PASS_INPUT_BYTES} байтів навіть зі звуженим каталогом; збільшення лімітів ролі не допоможе'
ROLE_LIMIT_TOKENS = 'запит не вміщається у вікно моделі Ревізора: потрібно {need} токенів, у налаштуваннях ролі {have}'
ROLE_LIMIT_CHARS = 'запит не вміщається в ліміт входу Ревізора: потрібно {need} символів, у налаштуваннях ролі {have}'
FACTS_REFUSED = 'Модель Ревізора відмовилася відповідати через зміст. Виберіть іншу модель і продовжте доповнення пам’яті'
EFFORT_FIELDS = {'anthropic': 'anthropic_effort', 'openai': 'openai_reasoning_effort',
                 'openrouter': 'openrouter_reasoning_effort', 'venice': 'venice_reasoning_effort'}


def resolve_facts_model(roles: Mapping[str, RoleSettings]) -> RoleSettings | None:
    """The Auditor of the book with the pass output; None while the book has no usable one. The Auditor's own effort is
    kept; only an Anthropic Auditor without one gets the measured PASS_EFFORT."""
    from .auditor_settings import resolve_auditor
    role = resolve_auditor(dict(roles))
    if role is None or not role.provider.model.strip():
        return None
    provider = role.provider
    if provider.provider == 'anthropic' and provider.anthropic_effort is None:
        provider = provider.model_copy(update={'anthropic_effort': PASS_EFFORT})
    # model_copy skips the role's output/context check: a small context is reported per scene, not by an exception here.
    return role.model_copy(update={'provider': provider, 'max_output_tokens': min(role.max_output_tokens, PASS_OUTPUT_TOKENS),
                                   'prompt_version_id': None, 'prepare_prompt_version_id': None, 'stage_prompt_version_ids': {}})


def pass_effort(settings: RoleSettings) -> str | None:
    field = EFFORT_FIELDS.get(settings.provider.provider)
    return getattr(settings.provider, field) if field else None


def request_bytes(body: dict) -> int:
    return len(json.dumps(body, ensure_ascii=False, separators=(',', ':')).encode('utf-8'))


def build_facts_context(repo, scene_id: str, settings: RoleSettings, view=None) -> ContextBundle | str:
    """The request of one scene, or the reason to skip the scene."""
    from ..memory.facts_overlay import facts_overlay
    from ..memory.facts_pass import pass_system
    from ..memory.reuse import memory_for_update
    from ..memory.story_time import is_flashback
    from ..providers.requests import generation_request
    from ..rating.guard import enforce_rating
    from ..storage.memory_facts import lineage_facts
    from ..token_budget.service import token_estimate
    from .memory_build import finished_prose
    from .memory_request import memory_stage_parts
    from .prompts import role_prompt
    view = view or repo.context_view(repo.get_scene(scene_id).story_id)
    scene = view.get_scene(scene_id)
    story, scenes = view.get_story(scene.story_id), view.list_scenes(scene.story_id)
    if story.series_bible or is_flashback(scene):
        return NOT_FOR_SCENE
    if not finished_prose(view, scene):
        return NO_PROSE
    try:
        enforce_rating(view, story, scene, 'memory')  # the same material as the memory stage
    except ValueError as exc:
        return str(exc)
    try:
        past, _, _ = memory_for_update(view, scene_id)
    except ValueError:  # MemoryApprovalRequired and MergeRequired too: only the author's own memory run may settle them
        return NO_PAST
    try:
        past = facts_overlay(view, past, lineage_facts(view, story, scenes, scene))
    except ValueError:
        return BAD_OVERLAY
    prose_id = scene.heads['prose']
    system = pass_system(role_prompt('memory', settings, story.language), story.language)
    parts = memory_stage_parts(view, story, scene, scenes, past, wire=5)
    fragments = {**parts.fragments, 'facts_prose_id': prose_id}

    def measure(sections):
        user = '\n\n'.join(sections)
        body = generation_request('memory_facts', settings, system, user, fragments)
        prediction = token_estimate(repo, settings.provider.provider, settings.provider.base_url, body)
        return user, body, prediction

    def problem(user, body, prediction):
        need, chars = prediction['input_tokens'] + settings.max_output_tokens, len(system) + len(user)
        if request_bytes(body) > PASS_INPUT_BYTES:
            return TOO_LARGE
        if need > settings.context_tokens:
            return ROLE_LIMIT_TOKENS.format(need=need, have=settings.context_tokens)
        if chars > settings.max_input_chars:
            return ROLE_LIMIT_CHARS.format(need=chars, have=settings.max_input_chars)
        return None

    measured, metrics, warnings = measure(parts.sections), dict(parts.metrics), []
    if problem(*measured) and parts.narrower is not None:
        sections, updates, narrow_metrics, warning = parts.narrower()
        fragments.update(updates)
        metrics.update(narrow_metrics)
        warnings.append(warning)
        measured = measure(sections)
    reason = problem(*measured)
    if reason:
        return reason
    user, body, prediction = measured
    refs = [*past.source_prose_ids, prose_id]
    fingerprint = hashlib.sha256(json.dumps({'request': body, 'refs': refs}, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    return ContextBundle(story_id=story.id, scene_id=scene.id, stage='memory_facts', scene_revision=scene.revision,
                         story_revision=story.revision, settings=settings, system_text=system, user_text=user, input_refs=refs,
                         fingerprint=fingerprint, estimated_tokens=prediction['input_tokens'], estimate_method=prediction['method'],
                         api_request=body, token_estimate=prediction, policy_role='auditor', fragments=fragments,
                         memory_metrics=metrics, context_warnings=warnings)


def parse_facts_answer(repo, context: ContextBundle, raw: str):
    """The stable facts of a stage answer, read against exactly what the request showed."""
    from ..memory.facts_pass import parse_pass_answer
    from ..memory.journal import load_memory
    from ..memory.series_start import read_source
    past = load_memory(context.fragments['previous_memory'])
    prose_id = context.fragments['facts_prose_id']
    sources = {id: read_source(repo, id) for id in past.source_prose_ids}
    return parse_pass_answer(raw, past, prose_id, repo.read_text(prose_id), sources,
                             json.loads(context.fragments['memory_schema_bounds']), scene_id=context.scene_id)
