"""Executors, limits and requests of the fact check stages (FACT-CHECK-S03).

Tags, merged names and contradictions are read by the Archivist's model, the judge is the Auditor's. Merging names and
judging run at low effort, as measured; the arbiter's retry after a cut answer runs without reasoning where the provider
has such a level (`quiet_settings`, FACT-CHECK-S12). Custom prompts are not read. A request over a limit is never
truncated: the run splits it or leaves the scene partial with the reason given here."""
import hashlib
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from ..providers.models import RoleSettings
from .context import ContextBundle
from .facts_context import EFFORT_FIELDS, request_bytes

FACT_CHECK_STAGES = ('fact_tags', 'fact_canon', 'fact_arbiter', 'fact_judge')
LOW_EFFORT = frozenset({'fact_canon', 'fact_judge'})
FACT_CHECK_REFUSED = 'Модель відмовилася відповідати через зміст. Виберіть іншу модель і продовжте перевірку фактів'
TOO_LARGE = 'запит перевірки фактів більший за {p0} байтів; збільшення лімітів ролі не допоможе'
ROLE_LIMIT_TOKENS = 'запит не вміщається у вікно ролі «{p0}»: потрібно {p1} токенів, у налаштуваннях {p2}'
ROLE_LIMIT_CHARS = 'запит не вміщається в ліміт входу ролі «{p0}»: потрібно {p1} символів, у налаштуваннях {p2}'


@dataclass(frozen=True)
class StageLimit:
    input_bytes: int  # of the request body
    input_tokens: int  # of the price bound
    output_tokens: int


# Owner, 2026-12-03: bodies in bytes, priced as tokens.
LIMITS = {'fact_tags': StageLimit(28_800, 12_000, 20_000), 'fact_canon': StageLimit(28_800, 16_000, 16_000),
          'fact_arbiter': StageLimit(38_400, 16_000, 8_000), 'fact_judge': StageLimit(57_600, 24_000, 4_000)}


@dataclass(frozen=True)
class TooLarge:
    reason: str


def stage_role(stage: str) -> str:
    return 'auditor' if stage == 'fact_judge' else 'memory'


def resolve_executor(roles: Mapping[str, RoleSettings], stage: str) -> RoleSettings | None:
    """The role's settings with the effort and output of the stage; None while the book has no usable role."""
    from .auditor_settings import resolve_auditor
    role = resolve_auditor(dict(roles)) if stage == 'fact_judge' else roles.get('memory')
    if role is None or not role.provider.model.strip():
        return None
    provider, field = role.provider, EFFORT_FIELDS.get(role.provider.provider)
    if stage in LOW_EFFORT and field and not (field == 'venice_reasoning_effort' and provider.venice_disable_thinking):
        provider = provider.model_copy(update={field: 'low'})
    # model_copy skips the role's output/context check: a small context is reported per request, not by an exception here.
    return role.model_copy(update={'provider': provider, 'max_output_tokens': min(role.max_output_tokens, LIMITS[stage].output_tokens),
                                   'prompt_version_id': None, 'prepare_prompt_version_id': None, 'stage_prompt_version_ids': {}})


def quiet_settings(settings: RoleSettings) -> RoleSettings | None:
    """The stage's settings without reasoning, for the arbiter's retry after a cut answer; None where the provider has no
    such level (Anthropic). The output limit and everything else stay."""
    provider = settings.provider
    update = {'openrouter': {'openrouter_reasoning_effort': 'none'}, 'openai': {'openai_reasoning_effort': 'none'},
              'venice': {'venice_disable_thinking': True, 'venice_reasoning_effort': None},
              'local': {'local_disable_thinking': True}}.get(provider.provider)
    if update is None:
        return None
    return settings.model_copy(update={'provider': provider.model_copy(update=update)})


def _scenes(repo, scene_id: str | None, refs: list[str]) -> list:
    """Active scenes of the request, as `providers.policy.context_rating` counts them."""
    scenes = {scene_id: repo.get_scene(scene_id)} if scene_id else {}
    for ref in refs:
        try:
            id = repo.get_version(ref).scene_id
            if id and id not in scenes:
                scenes[id] = repo.get_scene(id)
        except KeyError:  # in the trash
            continue
    return list(scenes.values())


def build_fact_context(repo, story_id: str, scene_id: str | None, stage: str, settings: RoleSettings, user: str,
                       refs: Iterable[str]) -> ContextBundle | TooLarge:
    """`refs` are the prose versions of every scene whose facts or text the request carries, and a series snapshot."""
    from ..factcheck.prompts import stage_system
    from ..providers.requests import generation_request
    from ..rating.guard import enforce_edition_limit
    from ..roles import ROLE_LABELS
    from ..token_budget.service import token_estimate
    story, refs, limit = repo.get_story(story_id), list(dict.fromkeys(refs)), LIMITS[stage]
    enforce_edition_limit(story)
    for scene in _scenes(repo, scene_id, refs):
        enforce_edition_limit(story, scene)
    system = stage_system(stage, story.language, settings.provider.response_mode)
    body = generation_request(stage, settings, system, user, {})
    if request_bytes(body) > limit.input_bytes:
        return TooLarge(TOO_LARGE.format(p0=limit.input_bytes))
    prediction, label = token_estimate(repo, settings.provider.provider, settings.provider.base_url, body), ROLE_LABELS[stage_role(stage)]
    need, chars = prediction['input_tokens'] + settings.max_output_tokens, len(system) + len(user)
    if need > settings.context_tokens:
        return TooLarge(ROLE_LIMIT_TOKENS.format(p0=label, p1=need, p2=settings.context_tokens))
    if chars > settings.max_input_chars:
        return TooLarge(ROLE_LIMIT_CHARS.format(p0=label, p1=chars, p2=settings.max_input_chars))
    fingerprint = hashlib.sha256(json.dumps({'request': body, 'refs': refs}, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    return ContextBundle(story_id=story.id, scene_id=scene_id, stage=stage, scene_revision=None, story_revision=story.revision,
                         settings=settings, system_text=system, user_text=user, input_refs=refs, fingerprint=fingerprint,
                         estimated_tokens=prediction['input_tokens'], estimate_method=prediction['method'], api_request=body,
                         token_estimate=prediction, policy_role=stage_role(stage))
