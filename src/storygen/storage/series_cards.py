"""SERIES-S19 storage: the cards a book of a series takes from the earlier ones. An entry copied from book N keeps that
book as its layer and follows the card of the source at every refresh; the entries of the author stay. Cards copied
before the layers are told apart by the first version of the book's cards that holds them."""
import json
from dataclasses import dataclass, field

from ..characters.layers import UNION, split_fields
from ..characters.models import CharacterEntry, CharacterRecord, EntryLayer, load_characters
from ..domain import new_id
from ..scene_description import name_key


@dataclass
class CardsResult:
    version_id: str | None
    clash: list = field(default_factory=list)  # same name under another ID: not added
    updated: list = field(default_factory=list)  # cards of the book that changed
    restored: list = field(default_factory=list)  # an inherited entry the author had deleted came back
    kept: list = field(default_factory=list)  # a copy that cannot be told into layers: left as it was


class _Books:
    """The place of the books of the series relative to the one that takes the cards."""

    def __init__(self, repo, story):
        from ..book.series import chronology_moments
        books = [b for b in repo.list_stories(include_trashed=True) if b.series_id and b.series_id == story.series_id]
        self.story = story
        self.numbers = {b.id: None if b.series_bible else b.series_number for b in books}
        self.moments = chronology_moments([b for b in books if b.series_number and not b.trashed_at])

    def layer(self, id: str, number: int | None, revealed: int | None) -> EntryLayer:
        own = self.moments.get(self.story.id)
        later = own is not None and id in self.moments and self.moments[id] > own
        return EntryLayer(story_id=id, number=self.numbers.get(id, number), revealed=revealed, later=later)

    def ordered(self, entries: list) -> list:
        """By the events, as the sources of a book (`start_sources`); the world first, then the revelations of a book."""
        layers = {e.inherited.story_id: e.inherited for e in entries}
        on_axis = all(id in self.moments for id, layer in layers.items() if layer.number is not None)

        def key(entry):
            layer = entry.inherited
            if layer.number is None:
                return (0, (), 0, layer.story_id, layer.revealed or 0)
            return (1, self.moments[layer.story_id] if on_axis else (), layer.number, layer.story_id, layer.revealed or 0)
        return sorted(entries, key=key)


def _cards(repo, version_id) -> list[CharacterRecord]:
    return load_characters(repo.read_text(version_id)) if version_id else []


def _first_copies(repo, story, ids: set, sources: list) -> dict[str, CharacterRecord]:
    """{card id: the card as it was copied}: from the first version of the book's cards that holds it, or, when an
    earlier version cannot be read, from the cards of the source the snapshot names."""
    found, unread = {}, False
    for ref in repo.list_versions(story.id, kind='character_cards'):
        if ids <= set(found) or unread:
            break
        try:
            for card in _cards(repo, ref.id):
                if card.id in ids:
                    found.setdefault(card.id, card)
        except (KeyError, ValueError, OSError):
            unread = True
    for source in sources if unread else []:
        try:
            for card in _cards(repo, source.get('characters_version_id')):
                if card.id in ids:
                    found.setdefault(card.id, card)
        except (KeyError, ValueError, OSError):
            continue
    return found


def _author_entry(text: str, **fields) -> CharacterEntry:
    return CharacterEntry(id=new_id(), text=text, availability='timeless', origin='author', **fields)


def _edited_fields(before: str, after: str) -> str:
    """The author's part of an edited copy: changed and added fields, «Назва: —» for the removed ones, new free text."""
    old, new = split_fields(before), split_fields(after)

    def values(blocks, key):
        return [block.text.strip() for block in blocks if block.key == key]
    changed = [block.text.strip('\n') for block in new if block.text.strip() and (
        block.text.strip() not in values(old, None) if block.key is None else values(new, block.key) != values(old, block.key))]
    present = {block.key for block in new}
    removed = dict.fromkeys(block.label for block in old if block.key and block.key not in present and block.key not in UNION)
    return '\n'.join(changed + [f'{name}: —' for name in removed])


def _hiding_text(entries: list) -> str | None:
    """«Назва: —» for every field of the entries; None when some of the text cannot be hidden this way."""
    blocks = [block for entry in entries for block in split_fields(entry.text) if block.text.strip()]
    if any(block.key is None or block.key in UNION and not block.empty for block in blocks):
        return None
    return '\n'.join(dict.fromkeys(f'{block.label}: —' for block in blocks if not block.empty))


def _author_part(card, base, inherited: list) -> tuple[list, bool] | None:
    """(the author's entries of a copy made before the layers, whether an entry the author deleted comes back), or None
    when a copy limited to a scene would show its old text earlier."""
    copied, source = {e.id: e for e in base.entries}, {e.id: e for e in inherited}
    own = []
    for entry in card.entries:
        before = copied.get(entry.id)
        if before is None:
            own.append(entry)
        elif entry.availability == 'from_scene' and before.availability != 'from_scene':
            hiding = _hiding_text([source[entry.id]] if entry.id in source else [])
            if hiding is None:
                return None
            own += [_author_entry(hiding)] if hiding else []
            own.append(entry.model_copy(update={'id': new_id(), 'origin': 'author'}))
        elif entry.text != before.text:
            text = _edited_fields(before.text, entry.text)
            own += [_author_entry(text)] if text else []
    return own, bool((set(copied) - {e.id for e in card.entries}) & set(source))


def _marked(card) -> bool:
    return any(entry.inherited for entry in card.entries)


def _source_cards(repo, source) -> list[CharacterRecord]:
    """The cards of a source book with the layers it would have after a refresh, without writing to it, so the order in
    which the books are refreshed does not matter."""
    from ..memory.series_start import read_series_start
    cards = _cards(repo, source.characters_version_id)
    if not source.series_start_version_id:
        return cards
    sources = read_series_start(repo.read_text(source.series_start_version_id), source.series_start_version_id).source['sources']
    owners = {id: item['story_id'] for item in sources for id in item['card_hashes']}
    old = {card.id for card in cards if card.id in owners and not _marked(card)}
    if not old:
        return cards
    books, copies, result = _Books(repo, source), _first_copies(repo, source, old, sources), []
    for card in cards:
        base = copies.get(card.id) if card.id in old else None
        inherited = [e.model_copy(update={'inherited': books.layer(owners[card.id], None, None)}) for e in base.entries] if base else []
        part = _author_part(card, base, inherited) if base else None
        result.append(card.model_copy(update={'entries': inherited + part[0]}) if part else card)
    return result


def _inherited(repo, books, source, card) -> list[CharacterEntry]:
    """The entries of a source card as another book holds them: its own ones take the source as their layer."""
    scenes = {s.id: s.position + 1 for s in repo.list_scenes(source.id)}
    entries = []
    for entry in card.entries:
        if entry.inherited:
            layer = books.layer(entry.inherited.story_id, entry.inherited.number, entry.inherited.revealed)
        else:
            revealed = scenes.get(entry.available_from_scene_id, len(scenes) + 1) if entry.availability == 'from_scene' else None
            layer = books.layer(source.id, None, revealed)
        entries.append(entry.model_copy(update={'availability': 'timeless', 'available_from_scene_id': None, 'inherited': layer}))
    return books.ordered(entries)


def _content(entry) -> tuple:
    return entry.text, entry.origin, entry.inherited, [s.quote for s in entry.sources]


def inherit_cards(repo, story, source_ids: list[str], snapshot_sources: list) -> CardsResult:
    """Bring the cards of the sources into the book: a missing card is added, the inherited part of a card with the same
    ID follows the source, the author's entries and the name stay. Of several sources with one card the first in
    `source_ids` gives it. Publishes a new cards version only when something changed."""
    from ..characters.service import PROSE_SOURCE_KINDS
    own = _cards(repo, story.characters_version_id)
    result, books = CardsResult(story.characters_version_id), _Books(repo, story)
    cards, names = {c.id: c for c in own}, {name_key(c.name) for c in own}
    offered = {}
    for source_id in source_ids:
        source = repo.get_story(source_id)
        for card in _source_cards(repo, source):
            offered.setdefault(card.id, (source, card))
    old = {key for key in offered if key in cards and not _marked(cards[key])}
    copies = _first_copies(repo, story, old, snapshot_sources) if old else {}
    fresh = []
    for key, (source, card) in offered.items():
        inherited = _inherited(repo, books, source, card)
        current = cards.get(key)
        if current is None:
            if name_key(card.name) in names:
                result.clash.append(card.name)
                continue
            names.add(name_key(card.name))
            authored = []
        elif _marked(current):
            authored = [e for e in current.entries if not e.inherited]
        else:
            part = _author_part(current, copies[key], inherited) if key in copies else None
            if part is None:
                result.kept.append(current.name)
                continue
            authored, restored = part
            if restored:
                result.restored.append(current.name)
        # An unchanged entry keeps its citation; the others are cited from the new version below.
        same = {e.id: e for e in current.entries} if current else {}
        inherited = [same[e.id] if e.id in same and _content(same[e.id]) == _content(e) else e for e in inherited]
        fresh += [e for e in inherited if e.sources and e is not same.get(e.id)]
        after = (current or card).model_copy(update={'entries': inherited + authored})
        if after != current:
            result.updated += [current.name] if current else []
            cards[key] = after
    if list(cards.values()) == own:
        return result
    quotes = list(dict.fromkeys(s.quote for e in fresh for s in e.sources))
    text_id = repo.save_version(story.id, None, 'source_characters', '\n'.join(quotes), []).id if quotes else None
    moved = {id(e) for e in fresh}

    def cited(entry):
        return entry.model_copy(update={'sources': [s.model_copy(update={'version_id': text_id}) for s in entry.sources]}) if id(entry) in moved else entry
    merged = [c.model_copy(update={'entries': [cited(e) for e in c.entries]}) for c in cards.values()]
    raw = json.dumps([c.model_dump() for c in merged], ensure_ascii=False)
    load_characters(raw)
    refs = dict.fromkeys(s.version_id for c in merged for e in c.entries for s in e.sources)
    refs = [ref for ref in refs if repo.get_version(ref).kind not in PROSE_SOURCE_KINDS]
    saved = repo.save_version(story.id, None, 'character_cards', raw, refs)
    repo.publish_story_material(story.id, 'characters_version_id', saved.id, repo.get_story(story.id).revision)
    result.version_id = saved.id
    return result
