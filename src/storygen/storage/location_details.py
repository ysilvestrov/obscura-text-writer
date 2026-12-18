"""LOCATION-DETAILS-S01: CAS of the author's place-detail marks and «move to description»; no journal, prose or claim_id changes."""
from ..domain import LocationDetailMark, RevisionConflict, Story
from ..locations import DESCRIPTION_LIMIT, canonical
from .context_view import ContextView
from .locations import _write, change_locations, load_locations

MAX_MARKS = 10000
DETAIL_UNKNOWN = 'Запису немає серед активних записів пам’яті твору'
DETAIL_NO_PLACE = 'Запис не має локації'
DETAIL_TIMELINE = 'Подію хронології не можна зробити деталлю місця'
DETAIL_CORE = 'Слот ядра належить персонажу; деталлю місця він не буває'
DETAIL_OTHER_PLACE = 'Запис не стосується цієї локації'
BAD_MARK = 'Некоректна позначка деталі місця'


def _merged(view) -> dict:
    return {c.id: c.merged_into for c in view.locations.values()}


def _updated(mark: LocationDetailMark, **update) -> LocationDetailMark:
    """`mark` with the fields replaced, validated again: `model_copy` skips the 500 limit of `hidden_at`."""
    try:
        return LocationDetailMark.model_validate({**mark.model_dump(), **update})
    except ValueError:
        raise ValueError(BAD_MARK) from None


def _check_record(view, story, claim_id: str, location_id: str | None = None):
    """The active record the author may mark as a place detail (§3); ValueError with the reason otherwise."""
    from ..memory.kinds import is_core_slot, tracked_anywhere
    from .memory_entities import book_claims, entity_resolver
    event = book_claims(view, story.id).get(claim_id)
    if event is None:
        raise ValueError(DETAIL_UNKNOWN)
    if event.category == 'timeline':
        raise ValueError(DETAIL_TIMELINE)
    if is_core_slot(event, tracked_anywhere(view, story)):
        raise ValueError(DETAIL_CORE)
    effective = entity_resolver(view, story, peek=True).of(claim_id, event.category, event.participant_ids, event.location_ids)
    if not effective.location_ids:
        raise ValueError(DETAIL_NO_PLACE)
    if location_id is not None and canonical(_merged(view), location_id) not in effective.location_ids:
        raise ValueError(DETAIL_OTHER_PLACE)
    return event


def set_detail_mark(repo, story_id: str, claim_id: str, mode: str | None, expected_revision: int, *,
        location_id: str | None = None, hidden: bool | None = None) -> Story:
    """Without location_id the mode of the record (None is 'auto'); with it, that location in hidden_at (hidden required).
    Going back to 'auto' / un-hiding checks nothing (Р10), so the mark of a vanished record can be removed."""
    if location_id is not None and hidden is None:
        raise ValueError('Не вказано, ховати деталь чи показувати')
    if location_id is None and mode not in (None, 'auto', 'shown', 'hidden'):
        raise ValueError('Невідомий режим деталі місця')
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        story = repo._active_story(db, story_id)
        if story.revision != expected_revision:
            raise RevisionConflict('Твір уже змінено. Оновіть таблицю; позначку деталі місця не збережено.')
        marks = dict(story.location_detail_marks)
        current = marks.get(claim_id)
        mark = current or LocationDetailMark()
        view = ContextView(repo, db, story_id)
        if location_id is None:
            mode = mode or 'auto'
            if mode != 'auto':
                _check_record(view, story, claim_id)
            mark = _updated(mark, mode=mode)
        else:
            merged = _merged(view)
            target = canonical(merged, location_id)
            if hidden:
                _check_record(view, story, claim_id, location_id)
            present = any(canonical(merged, h) == target for h in mark.hidden_at)
            if hidden != present:   # already hidden (or not hidden) there: no reorder, no revision bump
                kept = [h for h in mark.hidden_at if canonical(merged, h) != target]
                mark = _updated(mark, hidden_at=[*kept, target] if hidden else kept)
        if mark.mode == 'auto' and not mark.hidden_at:
            marks.pop(claim_id, None)
        else:
            if claim_id not in marks and len(marks) >= MAX_MARKS:
                raise ValueError('Забагато позначок деталей місця')
            marks[claim_id] = mark
        if marks.get(claim_id) == current:
            return story
        story = story.model_copy(update={'location_detail_marks': marks, 'revision': story.revision + 1})
        repo._save_story(db, story)
        return story


def move_detail_action(repo, db, story_id: str, location_id: str, claim_id: str, text: str | None) -> None:
    """Action of `change_locations`: the text goes to the end of the location description and the record is hidden there."""
    view = ContextView(repo, db, story_id)
    story = repo._active_story(db, story_id)
    event = _check_record(view, story, claim_id, location_id)
    merged = _merged(view)
    target = canonical(merged, location_id)
    text = (event.text if text is None else text).strip()
    if not text:
        raise ValueError('Порожній текст деталі')
    old = load_locations(db, story_id)[target].description
    # Legacy until LOCATION-DETAILS is removed: appends to the read-only description (the old limit stays).
    joined = old + '\n' + text if old else text
    if len(joined) > DESCRIPTION_LIMIT:
        raise ValueError(f'Опис локації довший за {DESCRIPTION_LIMIT} знаків')
    _write(db, load_locations(db, story_id)[target].model_copy(update={'description': joined}))
    mark = story.location_detail_marks.get(claim_id) or LocationDetailMark()
    if all(canonical(merged, h) != target for h in mark.hidden_at):
        marks = {**story.location_detail_marks, claim_id: _updated(mark, hidden_at=[*mark.hidden_at, target])}
        if len(marks) > MAX_MARKS:
            raise ValueError('Забагато позначок деталей місця')
        repo._save_story(db, story.model_copy(update={'location_detail_marks': marks}))


def move_detail_to_description(repo, story_id: str, location_id: str, claim_id: str, text: str | None,
        expected_revision: int) -> dict:
    return change_locations(repo, story_id, expected_revision,
                            lambda db: move_detail_action(repo, db, story_id, location_id, claim_id, text))


def scene_place_details(view, story, scene, scenes, past, language: str | None = None):
    """The details shown under the places of the scene (§4): the records `memory_items` makes available to it, over the
    raw previous journal and with peek reads only. Without shown places, and for a simple flashback, nothing (Р16)."""
    from ..book.lineage import previous_scenes
    from ..book.protagonists import scene_tracked
    from ..characters.names import scene_names
    from ..memory.place_details import SceneDetails, scene_details
    from ..memory.projection import memory_items
    from ..memory.forwarding import forwarded_before, hidden_before
    from ..memory.series_start import source_number
    from ..memory.story_time import day_key, flashback_mode, is_flashback
    from .locations import scene_cards, scene_neighbourhood, view_locations
    from .memory_entities import entity_resolver
    from .snapshots import core_cards
    shown_ids = scene_cards(view_locations(view), scene.location_ids)
    if not shown_ids:
        return SceneDetails.EMPTY
    flashback = is_flashback(scene)
    if flashback:
        if flashback_mode(story, scenes) == 'simple':
            return SceneDetails.EMPTY
        from ..memory.flashbacks import present_only_journal
        past = present_only_journal(past)
    before = previous_scenes(story, scenes, scene)
    numbers = {s.id: s.position + 1 for s in before}
    source_numbers = {id: source_number(view.peek_version(id), numbers) for id in past.source_prose_ids}
    cards = core_cards(view, story)
    tracked = [] if flashback else scene_tracked(story, cards, scenes, scene)
    items, _ = memory_items(past, scene.character_ids, source_numbers, hidden_claim_ids=hidden_before(view, scene.id),
        forwarded_claim_ids=forwarded_before(view, scene.id), tracked=tracked, names=scene_names(cards, scenes, scene),
        language=language or story.language, scene_day=day_key(scene), source_days={s.position + 1: day_key(s) for s in before},
        place=frozenset(scene_neighbourhood(view_locations(view), scene.location_ids)))
    items = entity_resolver(view, story, peek=True).items(items)
    return scene_details(items, shown_ids, story.location_detail_marks, _merged(view))


def location_details_value(view, scene_id: str) -> dict[str, str]:
    """Selector value scene/location_details (§4, Р7): the details the request shows under the places of the scene, over the
    peek journal of the previous memory. No previous memory or an unreadable journal give {}, like entities_value (Р1).
    Computed once per view and handed out as a new dict (PERF-001-S05)."""
    from ..memory.previous import previous_memory, read_previous_journal
    from .context_view import memo

    def build():
        scene = view.peek_scene(scene_id)
        story = view.peek_story(scene.story_id)
        before = previous_memory(view, scene, peek=True, require=False)
        try:
            journal = read_previous_journal(view, before, peek=True) if before.memory_id else None
        except (ValueError, KeyError, OSError):
            journal = None
        if journal is None:
            return {}
        return scene_place_details(view, story, scene, view.peek_scenes(story.id), journal, story.language).selector_value()
    return dict(memo(view, ('location_details', scene_id), build))
