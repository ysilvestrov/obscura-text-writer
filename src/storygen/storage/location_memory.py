"""LOCATION-DETAILS-S04: memory rows of the cards for the «Локації» page; peek reads only, nothing is written."""
from ..locations import canonical

LOCATION_MEMORY_LIMIT = 100


def record_rule(category, character_ids, mark) -> bool:
    """Whether a record counts as a place detail by the record alone (the marks are read only and never written any more);
    kept for the memory block of the locations page until it is removed."""
    if category in {'core', 'timeline'}:
        return False
    mode = mark.mode if mark else 'auto'
    if mode == 'hidden':
        return False
    return mode == 'shown' or (category == 'character_states' and not character_ids)


def _scene_number(view, numbers: dict[str, int], version_id: str | None) -> tuple[int | None, str | None]:
    """(scene number, scene id) of the source of a record: the start snapshot of a series book is scene 0 without a link."""
    from ..memory.series_start import SERIES_START_KIND
    if not version_id:
        return None, None
    try:
        ref = view.peek_version(version_id)
    except (KeyError, ValueError):
        return None, None
    if ref.kind == SERIES_START_KIND:
        return 0, None
    number = numbers.get(ref.scene_id)
    return (number, ref.scene_id) if number is not None else (None, None)


def location_memory(view, story, cards: dict) -> dict[str, tuple[list[dict], int]]:
    """{card id: (rows, memory_more)}: the active records of the book (Р18: the set `_check_record` accepts) standing under
    each unmerged card, newest scene first, capped at LOCATION_MEMORY_LIMIT. `cards` are the cards of the story."""
    from ..memory.kinds import is_core_slot, tracked_anywhere
    from .memory_entities import book_claims, entity_resolver
    merged = {c.id: c.merged_into for c in cards.values()}
    numbers = {s.id: s.position + 1 for s in view.peek_scenes(story.id) if not s.trashed_at}
    tracked = tracked_anywhere(view, story)
    resolver = entity_resolver(view, story, peek=True)
    marks = story.location_detail_marks
    lines = {id: {line.strip() for line in c.description.split('\n')} for id, c in cards.items()}
    found: dict[str, list[tuple[int | None, dict]]] = {id: [] for id in cards if not merged[id]}
    for claim_id, event in book_claims(view, story.id).items():
        if event.category == 'timeline' or is_core_slot(event, tracked):
            continue
        places = [lid for lid in resolver.of(claim_id, event.category, event.participant_ids, event.location_ids).location_ids
                  if lid in found]
        if not places:
            continue
        number, scene_id = _scene_number(view, numbers, event.evidence_version_id or event.source_version_id)
        mark = marks.get(claim_id)
        hidden = {canonical(merged, h) for h in mark.hidden_at} if mark else set()
        rule = record_rule(event.category, event.character_ids, None)
        text_lines = [line.strip() for line in event.text.split('\n') if line.strip()]
        for lid in dict.fromkeys(canonical(merged, p) for p in places):
            hidden_here = lid in hidden
            found[lid].append((number, {
                'claim_id': claim_id, 'text': event.text, 'category': event.category,
                'source_scene': number, 'source_scene_id': scene_id,
                'detail': record_rule(event.category, event.character_ids, mark) and not hidden_here,
                'rule': rule,
                'mark': {'mode': mark.mode, 'hidden_at': list(mark.hidden_at)} if mark else None,
                'hidden_here': hidden_here,
                'in_description': bool(text_lines) and all(line in lines[lid] for line in text_lines)}))
    out = {id: ([], 0) for id in cards}
    for lid, rows in found.items():
        rows.sort(key=lambda r: -1 if r[0] is None else r[0], reverse=True)
        out[lid] = ([row for _, row in rows[:LOCATION_MEMORY_LIMIT]], max(0, len(rows) - LOCATION_MEMORY_LIMIT))
    return out
