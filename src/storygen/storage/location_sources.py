"""Where an entry or a conflict of a location card came from (LOCATION-ENTRIES, «Джерело відомості»); read only.

New ones hold it themselves (`EntryGiven`). For those written before that field the answer is worked out while the page
is read and never stored: the text is among what the start snapshot offered to the place, or in an imported file. An
equal text does not prove where it came from, so such an answer says `likely`."""
import functools
import json

from ..location_entries import merge_group, norm
from ..locations import canonical, normalize
from ..locations_import import LocationImportError, parse_locations, place_parts
from .locations import load_locations


@functools.lru_cache(maxsize=32)
def _file_pairs(text: str) -> frozenset[tuple[str, str, str]]:
    """(card key, aspect, norm(text)) of every entry of a locations file; nothing for one today's rules refuse."""
    try:
        places = parse_locations(text)
    except LocationImportError:
        return frozenset()
    return frozenset((normalize(parts), aspect, norm(value)) for place in places for parts in [place_parts(place.path)]
                     if parts for aspect, value, _ in place.items)


def _book_pairs(cards) -> dict[str, set[tuple[str, str]]]:
    """Card key -> (aspect, norm(text)) of the entries of its merge group: a snapshot offers those of the whole group."""
    merged = {card.id: card.merged_into for card in cards.values()}
    held = {}
    for card in cards.values():
        held.setdefault(canonical(merged, card.id), set()).update((e.aspect, norm(e.text)) for e in card.entries)
    return {card.key: held[canonical(merged, card.id)] for card in cards.values()}


class GivenReader:
    """The books and files behind the cards of one story. The files and the entries of the books are read only when an
    imported text without `given` asks for them."""

    def __init__(self, view, db, story, cards):
        from ..memory.series_start import start_data
        self.view, self.db, self.story, self.cards = view, db, story, cards
        self.merged = {card.id: card.merged_into for card in cards.values()}
        start = start_data(view, story.series_start_version_id).source if story.series_start_version_id else {}
        self.offered = {id: {tuple(pair) for pair in pairs} for id, pairs in (start.get('given') or {}).items()}
        self.source_ids = [item['story_id'] for item in start.get('sources', ())]

    @functools.cached_property
    def books(self) -> list[tuple[str, dict[str, set[tuple[str, str]]]]]:
        return [(id, _book_pairs(load_locations(self.db, id))) for id in self.source_ids]

    @functools.cached_property
    def files(self) -> list[tuple[str, frozenset]]:
        """(name, entries, when imported) of the story's locations files, the newest first."""
        rows = self.db.execute("SELECT payload FROM source_files WHERE story_id=? AND "
                               "json_extract(payload,'$.kind')='source_locations' ORDER BY rowid DESC", (self.story.id,))
        items = [json.loads(row[0]) for row in rows.fetchall()]
        return [(item['name'], _file_pairs(self.view.read_text(item['version_id'])), self.view.versions[item['version_id']].created_at)
                for item in items]

    def _file(self, name: str, held, likely: bool, at: str | None = None) -> dict:
        """A file as a source; `at` of an old text only when one imported file of that name holds it."""
        dates = [at] if at else [date for other, pairs, date in self.files if other == name and held(pairs)]
        return {'kind': 'file', 'name': name, 'likely': likely, **({'at': dates[0]} if len(dates) == 1 else {})}

    def _title(self, story_id: str) -> str | None:
        row = self.db.execute("SELECT json_extract(payload,'$.title') FROM stories WHERE id=?", (story_id,)).fetchone()
        return row[0] if row else None

    def in_books(self, card) -> bool:
        """A source book of the snapshot has the place too."""
        return any(card.key in pairs for _, pairs in self.books)

    def of(self, card_id: str, item) -> list[dict]:
        """The sources of an entry or a conflict of the card: none for a text of the author or of a scene, both when
        an old text is in a book and in a file."""
        group = merge_group(self.cards, canonical(self.merged, card_id))
        keys, pair = [self.cards[id].key for id in group], (item.aspect, norm(item.text))
        held = lambda pairs: any((key, *pair) in pairs for key in keys)
        if item.given:
            return [{'kind': 'book', 'title': self._title(given.story_id), 'likely': False} if given.kind == 'book'
                    else self._file(given.name, held, False, given.at)
                    for given in (item.given, *getattr(item, 'given_also', ()))]
        if item.origin != 'imported':
            return []
        found = []
        if any(pair in self.offered.get(id, ()) for id in group):
            holders = [id for id, pairs in self.books if any(pair in pairs.get(key, ()) for key in keys)]
            found.append({'kind': 'book', 'title': self._title(holders[0]) if len(holders) == 1 else None, 'likely': True})
        name = next((name for name, pairs, _ in self.files if held(pairs)), None)
        return found + ([self._file(name, held, True)] if name else [])
