"""SERIES (locations): the places of the source books in a start snapshot. The snapshot copies the cards that are missing
and offers the setting in force at the end of each source; what was offered once is remembered in the snapshot's `given`,
so an entry the author deleted or changed never comes back. The records of the start memory keep the ids of the places
they were written with; the snapshot's `places` says which place of this book each of them is. Everything here runs on the caller's write transaction."""
from dataclasses import dataclass

from ..domain import Scene, Story, now
from ..location_entries import LocationEntry, current_entries, merge_group, norm
from ..locations import canonical, location_id
from ..locations_import import merge_items
from .locations import StoryLocation, _shown_by_scene, _write, load_locations


@dataclass(frozen=True)
class SourcePlaces:
    cards: dict[str, StoryLocation]
    entries: dict[str, list[LocationEntry]]  # by canonical card: the setting at the last active scene


@dataclass(frozen=True)
class Copied:
    given: dict[str, list[list[str]]]  # place of this book -> [aspect, norm(text)] offered by this or an earlier snapshot
    summary: dict[str, int]
    full: list[str]  # paths of the cards at the entry limit: the rest of their setting waits for the next refresh


def _positions(db, story_id: str) -> dict[str, int]:
    scenes = [Scene.model_validate_json(r[0]) for r in db.execute('SELECT payload FROM scenes WHERE story_id=?', (story_id,))]
    return {s.id: s.position for s in scenes if not s.trashed_at}


def source_places(db, story_id: str) -> SourcePlaces:
    cards, positions = load_locations(db, story_id), _positions(db, story_id)
    heads = [card.id for card in cards.values() if not card.merged_into]
    return SourcePlaces(cards, current_entries(cards, heads, positions, max(positions.values(), default=-1)))


def correspondence(db, story, source_ids: list[str], journal) -> dict[str, str]:
    """{card id of another book: card id of this book}: every card of the sources and every other place a record of the
    start memory names, when its card is in some book of the series (the trash too). A merged card leads where its
    canonical card does; the card of this book may not exist yet."""
    books = {}
    result = {}

    def link(book_id, id):
        if book_id not in books:
            books[book_id] = load_locations(db, book_id)
        cards = books[book_id]
        head = cards.get(canonical({card.id: card.merged_into for card in cards.values()}, id))
        if head is not None:
            result[id] = location_id(story.id, head.key)
    for source_id in source_ids:
        for id in load_locations(db, source_id):
            link(source_id, id)
    for id in dict.fromkeys(id for event in journal.events for id in event.location_ids):
        row = db.execute('SELECT stories.payload FROM story_locations JOIN stories ON stories.id=story_locations.story_id '
                         'WHERE story_locations.id=?', (id,)).fetchone()
        owner = Story.model_validate_json(row[0]) if row else None
        if id not in result and owner and owner.id != story.id and owner.series_id == story.series_id:
            link(owner.id, id)
    return result


def _copy_missing(db, story_id: str, source: SourcePlaces, own: dict[str, StoryLocation]) -> int:
    """Cards of the source this book has no card of the same key for, in the source's order (parents come first there);
    a card the book has is never changed."""
    def here(id):
        return location_id(story_id, source.cards[id].key) if id else None
    missing = [card for card in source.cards.values() if here(card.id) not in own]
    for card in missing:
        _write(db, StoryLocation(id=here(card.id), story_id=story_id, path=card.path, key=card.key,
                                 parent_id=here(card.parent_id), merged_into=here(card.merged_into), created_at=now()))
    return len(missing)


def copy_locations(db, story_id: str, source_ids: list[str], given: dict[str, list[list[str]]]) -> Copied:
    """The cards and the setting of the sources, in their order, over the book's own; `given` is the previous
    snapshot's. An offered entry is an entry added, a repeat skipped or a text that became a conflict."""
    before, positions = _shown_by_scene(db, story_id), _positions(db, story_id)
    given = {id: [list(pair) for pair in pairs] for id, pairs in given.items()}
    counts = {'cards': 0, 'entries': 0, 'conflicts': 0}
    full = []
    for source_id in source_ids:
        source = source_places(db, source_id)
        counts['cards'] += _copy_missing(db, story_id, source, load_locations(db, story_id))
        cards = load_locations(db, story_id)
        items = []
        for id, entries in source.entries.items():
            # Also under the cards merged into this one: a merge made in the source later must not offer them again.
            known = [pair for member in merge_group(source.cards, id)
                     for pair in given.get(location_id(story_id, source.cards[member].key), ())]
            offered = [(e.aspect, e.text, e.text) for e in entries if [e.aspect, norm(e.text)] not in known]
            if offered:
                items.append((location_id(story_id, source.cards[id].key), source.cards[id].path, offered))
        merge = merge_items(cards, items, positions)
        for id in sorted(merge.entries.keys() | merge.conflicts.keys()):
            card = cards[id]
            _write(db, card.model_copy(update={'entries': [*card.entries, *merge.entries.get(id, [])],
                                               'conflicts': [*card.conflicts, *merge.conflicts.get(id, [])]}))
        counts['entries'] += sum(map(len, merge.entries.values()))
        counts['conflicts'] += sum(map(len, merge.conflicts.values()))
        merged = {card.id: card.merged_into for card in cards.values()}
        full += [cards[canonical(merged, id)].path for id, _, _ in merge.dropped]
        for id, _, offered in items:
            pairs = [[aspect, norm(text)] for aspect, text, _ in offered if (id, aspect, text) not in merge.dropped]
            if pairs:
                given.setdefault(id, []).extend(pairs)
    after = _shown_by_scene(db, story_id)
    counts['scenes'] = sum(after[id][0] != before[id][0] for id in after)
    return Copied(given, counts, list(dict.fromkeys(full)))
