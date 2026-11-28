"""Executor and context of the `memory_entities` stage (MEMORY-ENTITIES-S08).

The stage marks participants and locations of old memory records with the role «Пам'ять» of the book: its provider, input
limit and context size, a fixed temperature. A group that does not fit gives the reason to skip it, never a truncated request."""
import hashlib
import json
from collections.abc import Mapping

from ..characters.extract import SKIP_CONTEXT_LIMIT, SKIP_INPUT_LIMIT
from ..memory.entity_marking import Catalogue, EntityRecord, catalogue_text, records_text
from ..providers.models import RoleSettings
from .context import ContextBundle

MARK_TEMPERATURE = 0.2
NO_MEMORY_ROLE = "Налаштуйте роль «Пам'ять»: розмітка сутностей пам'яті йде її моделлю"
ENTITIES_REFUSED = ("Модель ролі «Пам'ять» відмовилася відповідати через зміст. Виберіть іншу модель і продовжте "
                    'розмітку сутностей')
RECORDS_LABEL = {'uk': 'Записи:', 'en': 'Records:'}


def resolve_marker(roles: Mapping[str, RoleSettings]) -> RoleSettings | None:
    """The memory role as a marker; None while the book has no usable memory role."""
    role = roles.get('memory')
    if role is None or not role.provider.model.strip():
        return None
    # model_copy skips the role's output/context check: a small context is reported per group, not by an exception here.
    return role.model_copy(update={'temperature': MARK_TEMPERATURE})


def build_entities_context(repo, story_id: str, settings: RoleSettings, catalogue: Catalogue, group: list[EntityRecord],
                           memory_ids: list[str]) -> ContextBundle | str:
    """The request for one group of records, or the reason it does not fit the role's input limit or context.

    Р32: a record whose source does not lead to the prose of an active scene (`scene_number == 0`) adds no source version
    to `input_refs`; the stage and the rating then take the scene of the memory head (`EntityRecord.scene_id`)."""
    from ..language import load_prompt
    from ..providers.requests import generation_request
    from ..token_budget.service import token_estimate
    story = repo.get_story(story_id)
    system = load_prompt('memory_entities_v1', story.language)
    user = f'{catalogue_text(catalogue, story.language)}\n\n{RECORDS_LABEL[story.language]}\n{records_text(group, story.language)}'
    body = generation_request('memory_entities', settings, system, user, {})
    if len(json.dumps(body, ensure_ascii=False, separators=(',', ':'))) > settings.max_input_chars:
        return SKIP_INPUT_LIMIT
    prediction = token_estimate(repo, settings.provider.provider, settings.provider.base_url, body)
    room = settings.context_tokens - prediction['input_tokens']
    if room < settings.max_output_tokens:
        return SKIP_CONTEXT_LIMIT
    refs = list(dict.fromkeys([*memory_ids, *(r.source_version_id for r in group if r.scene_number)]))
    claim_ids = [r.claim_id for r in group]
    fingerprint = hashlib.sha256(json.dumps({'request': body, 'refs': refs}, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    return ContextBundle(story_id=story.id, scene_id=group[0].scene_id, stage='memory_entities', scene_revision=None,
                         story_revision=story.revision, settings=settings, system_text=system, user_text=user, input_refs=refs,
                         fingerprint=fingerprint, estimated_tokens=prediction['input_tokens'], estimate_method=prediction['method'],
                         api_request=body, token_estimate=prediction, policy_role='memory',
                         fragments={'entity_claim_ids': json.dumps(claim_ids)})
