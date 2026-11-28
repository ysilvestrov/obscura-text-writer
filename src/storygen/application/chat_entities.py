"""MEMORY-ENTITIES-S08: the chat (MCP) marking stage `memory_entities`. The chat gets the request of one group of records
exactly as the model of the role «Пам'ять» would, answers in the same JSON, and the answer goes through the same sieve and
`apply_entity_marks` as a run's answer. No provider is called and nothing is billed.

The chat walks the book with a cursor (Р21): `after` is a claim ID; the group is the first targets whose key
`(scene_number, claim_id)` is greater than the key of `after`, and `next_after` is the last claim of the group (None for the
last group). Numbers of groups would shift after every applied group; a record where nothing was found stays a target, so the
cursor is what moves on. The cursor is searched among the keys of all head candidates (Р33), because a fully marked group
is no longer a target."""
import hashlib
import json

from ..domain import RevisionConflict
from ..memory.entity_marking import MAX_GROUP_RECORDS, EntityRecord, parse_entity_response, plan_entity_groups, resolve_answers
from ..generation.entities_plan import NO_CATALOGUE
from .chat_stages import STALE_TASK, ChatStageRejected, chat_role_settings

STALE_CURSOR = 'Курсор розмітки застарів: почніть з початку (без after)'
DONE = 'Усі записи розмічено або вже пройдено'
STAGE = 'memory_entities'


def _skips(records: list[EntityRecord], why: dict[str, str]) -> list[dict]:
    return [{'claim_id': r.claim_id, 'reason': why[r.claim_id]} for r in records]


def _first_group(repo, story_id: str, settings, catalogue, memory_ids, records: list[EntityRecord]):
    """(the first group `plan_entity_groups` would build over `records`, the records skipped on the way to it and after it,
    next_after). `fits` is asked only for a window of records: the window doubles until the first group is certain (a later
    group exists, the records ended, or the group reached its maximum). A record that does not fit the role alone is skipped
    with its reason; when only such records remain after the group, `next_after` is None."""
    from ..generation.entities_context import build_entities_context
    why: dict[str, str] = {}

    def built(group: list[EntityRecord]):
        found = build_entities_context(repo, story_id, settings, catalogue, group, memory_ids)
        if isinstance(found, str) and len(group) == 1:
            why[group[0].claim_id] = found
        return found

    def fits(group: list[EntityRecord]) -> bool:
        return not isinstance(built(group), str)

    size = MAX_GROUP_RECORDS + 1
    while True:
        groups, unfit = plan_entity_groups(records[:size], fits, MAX_GROUP_RECORDS)
        if size >= len(records) or len(groups) > 1 or (groups and len(groups[0]) >= MAX_GROUP_RECORDS):
            break
        size *= 2
    if not groups:  # nothing of the rest fits the role alone
        return [], _skips(unfit, why), None
    group = groups[0]
    start = records.index(group[0])
    skipped = _skips([r for r in unfit if records.index(r) < start], why)
    tail = records[start + len(group):]
    if not tail:
        return group, skipped, None
    # a skipped record may sit right after the group; the cursor moves on only if something later can still be asked
    for record in tail:
        if fits([record]):
            return group, skipped, group[-1].claim_id
    return group, skipped + _skips(tail, why), None


def _prepare(repo, story_id: str, after: str | None):
    """(story, view, (catalogue, context, memory ids), group, next_after, warnings) of the first group after the cursor; the
    group is empty when nothing is left to ask after it. `warnings` are the records skipped because they do not fit the role."""
    from ..generation.entities_context import MARK_TEMPERATURE, build_entities_context
    from ..storage.memory_entities import entity_catalogue, entity_targets
    view = repo.context_view(story_id)
    story = view.get_story(story_id)
    targets = entity_targets(view, story)
    records = targets.records
    if after is not None:
        if after not in targets.keys:
            raise RevisionConflict(STALE_CURSOR)
        key = targets.keys[after]
        records = [r for r in records if (r.scene_number, r.claim_id) > key]
    if not records:
        return story, view, None, [], None, []
    catalogue = entity_catalogue(view, story)
    settings = chat_role_settings(repo, story_id, 'memory').model_copy(update={'temperature': MARK_TEMPERATURE})
    group, warnings, next_after = _first_group(repo, story_id, settings, catalogue, targets.memory_ids, records)
    if not group:
        return story, view, None, [], None, warnings
    built = build_entities_context(repo, story_id, settings, catalogue, group, targets.memory_ids)
    return story, view, (catalogue, built, targets.memory_ids), group, next_after, warnings


def _fingerprint(story, view, built, group, memory_ids, after) -> str:
    from ..storage.locations import cards_digest
    payload = {'request': built.api_request, 'claim_ids': [r.claim_id for r in group], 'memory_ids': memory_ids,
               'cards': story.characters_version_id, 'locations': cards_digest(view.locations), 'after': after}
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(',', ':'), default=str).encode('utf-8')).hexdigest()


def entities_task(repo, story_id: str, after: str | None = None, offset: int = 0, max_chars: int = 20000) -> dict:
    """The instructions and material of the first group after the cursor, in parts like `stage_task`."""
    story, view, bundle, group, next_after, warnings = _prepare(repo, story_id, after)
    base = {'story_id': story_id, 'stage': STAGE, 'after': after, 'next_after': None, 'records_count': 0,
            'result_format': 'json', 'warnings': warnings}
    if not group:
        from ..storage.memory_entities import entity_catalogue
        catalogue = entity_catalogue(view, story)
        empty = not (catalogue.cards or catalogue.locations)
        return {**base, 'message': NO_CATALOGUE if empty else DONE}
    catalogue, built, memory_ids = bundle
    material = built.user_text
    if offset < 0 or offset > len(material):
        raise ValueError(f'Зсув поза матеріалом: 0…{len(material)}')
    end = min(len(material), offset + max_chars)
    return {**base, 'next_after': next_after, 'records_count': len(group),
            'task_fingerprint': _fingerprint(story, view, built, group, memory_ids, after), 'instructions': built.system_text,
            'material': material[offset:end], 'offset': offset, 'next_offset': end if end < len(material) else None,
            'total_chars': len(material), 'content_sha256': hashlib.sha256(material.encode('utf-8')).hexdigest()}


def entities_result(repo, story_id: str, after: str | None, expected_fingerprint: str, text: str, external_origin) -> dict:
    """The chat's answer for the group of `entities_task`: another task fingerprint (the book changed after the chat took
    the task) is refused with nothing applied; a contract violation is a `ChatStageRejected`. `external_origin` is accepted
    like `save_stage_result` does, but not stored: the overlay keeps only `source='model'` (Р26)."""
    from ..generation.entities_run import apply_group
    story, view, bundle, group, next_after, _ = _prepare(repo, story_id, after)
    if not group:
        raise RevisionConflict(STALE_TASK)
    catalogue, built, memory_ids = bundle
    if _fingerprint(story, view, built, group, memory_ids, after) != expected_fingerprint:
        raise RevisionConflict(STALE_TASK)
    try:
        response = parse_entity_response(text)
    except ValueError as error:
        raise ChatStageRejected(str(error), {'violations': [str(error)]}) from None
    marked, nothing_found, skipped = apply_group(repo, story_id, resolve_answers(response, group, catalogue), [r.claim_id for r in group])
    return {'marked': marked, 'nothing_found': nothing_found,
            'skipped': [{'claim_id': claim_id, 'reason': reason} for claim_id, reason in skipped],
            'revision': repo.get_story(story_id).revision, 'next_after': next_after}
