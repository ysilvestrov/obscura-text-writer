"""LOCATION-DETAILS-S01: CAS of the author's place-detail marks and «move to description»; no journal, prose or claim_id changes."""
from ..domain import LocationDetailMark, RevisionConflict, Story
from ..locations import canonical
from .context_view import ContextView
from .locations import change_locations, load_locations, set_description

MAX_MARKS = 10000
DETAIL_UNKNOWN = 'Запису немає серед активних записів пам’яті твору'
DETAIL_NO_PLACE = 'Запис не має локації'
DETAIL_TIMELINE = 'Подію хронології не можна зробити деталлю місця'
DETAIL_CORE = 'Слот ядра належить персонажу; деталлю місця він не буває'
DETAIL_OTHER_PLACE = 'Запис не стосується цієї локації'


def _merged(view) -> dict:
    return {c.id: c.merged_into for c in view.locations.values()}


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
            mark = mark.model_copy(update={'mode': mode})
        else:
            merged = _merged(view)
            target = canonical(merged, location_id)
            if hidden:
                _check_record(view, story, claim_id, location_id)
            kept = [h for h in mark.hidden_at if canonical(merged, h) != target]
            mark = mark.model_copy(update={'hidden_at': [*kept, target] if hidden else kept})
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
    set_description(db, story_id, target, old + '\n' + text if old else text)
    mark = story.location_detail_marks.get(claim_id) or LocationDetailMark()
    if all(canonical(merged, h) != target for h in mark.hidden_at):
        marks = {**story.location_detail_marks, claim_id: mark.model_copy(update={'hidden_at': [*mark.hidden_at, target]})}
        if len(marks) > MAX_MARKS:
            raise ValueError('Забагато позначок деталей місця')
        repo._save_story(db, story.model_copy(update={'location_detail_marks': marks}))


def move_detail_to_description(repo, story_id: str, location_id: str, claim_id: str, text: str | None,
        expected_revision: int) -> dict:
    return change_locations(repo, story_id, expected_revision,
                            lambda db: move_detail_action(repo, db, story_id, location_id, claim_id, text))
