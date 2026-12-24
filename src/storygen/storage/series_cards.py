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
        self.numbers = {b.id: b.series_number for b in books if not b.series_bible}
        self.worlds = {b.id for b in books if b.series_bible}
        self.moments = chronology_moments([b for b in books if b.series_number and not b.trashed_at])

    def layer(self, id: str, number: int | None, revealed: int | None, world: bool = False) -> EntryLayer:
        own = self.moments.get(self.story.id)
        later = own is not None and id in self.moments and self.moments[id] > own
        world = id in self.worlds or world and id not in self.numbers
        return EntryLayer(story_id=id, number=None if world else self.numbers.get(id, number), revealed=revealed, later=later, world=world)

    def ordered(self, entries: list) -> list:
        """By the events, as the sources of a book (`start_sources`); the world first, then the revelations of a book."""
        layers = {e.inherited.story_id: e.inherited for e in entries}
        on_axis = all(id in self.moments for id, layer in layers.items() if not layer.world)

        def key(entry):
            layer = entry.inherited
            if layer.world:
                return (0, (), 0, layer.story_id, layer.revealed or 0)
            return (1, self.moments[layer.story_id] if on_axis else (), layer.number or 0, layer.story_id, layer.revealed or 0)
        return sorted(entries, key=key)


def _cards(repo, version_id) -> list[CharacterRecord]:
    return load_characters(repo.read_text(version_id)) if version_id else []


@dataclass
class _History:
    """What the versions of a book's cards tell about one card."""
    since: str  # when the book got the card
    copied: dict  # {entry id: the entry as it was in the first version with the card}
    first: dict  # {entry id: the entry as it was first stored}


def _histories(repo, story, ids: set, sources: list) -> dict[str, _History]:
    """{card id: its history}. A card first seen after a version that cannot be read is taken from the cards of the
    source the snapshot names; one that is not there either has no history."""
    found, unread = {}, False
    for ref in repo.list_versions(story.id, kind='character_cards'):
        try:
            cards = [card for card in _cards(repo, ref.id) if card.id in ids]
        except (KeyError, ValueError, OSError):
            unread = True
            continue
        for card in cards:
            if card.id not in found:
                entries = {e.id: e for e in card.entries}
                named = _named_card(repo, sources, card.id) if unread else None
                found[card.id] = None if unread and named is None else _History(
                    ref.created_at, {e.id: e for e in named.entries} if named else entries, {})
            if found[card.id]:
                for entry in card.entries:
                    found[card.id].first.setdefault(entry.id, found[card.id].copied.get(entry.id, entry))
    return {id: history for id, history in found.items() if history}


def _named_card(repo, sources: list, card_id: str):
    """The card in the source version a start snapshot names; None when it cannot be read."""
    for source in sources:
        try:
            for card in _cards(repo, source.get('characters_version_id')):
                if card.id == card_id:
                    return card
        except (KeyError, ValueError, OSError):
            continue
    return None


def _author_entry(text: str, **fields) -> CharacterEntry:
    return CharacterEntry(id=new_id(), text=text, availability='timeless', origin='author', **fields)


def _edited_fields(before: str, after: str) -> tuple[str, bool]:
    """(the author's part of an edited copy: changed and added fields, «Назва: —» for the removed ones, new free text;
    whether removed text cannot be told this way and comes back)."""
    old, new = split_fields(before), split_fields(after)

    def values(blocks, key):
        return [block.text.strip() for block in blocks if block.key == key]
    changed = [block.text.strip('\n') for block in new if block.text.strip() and (
        block.text.strip() not in values(old, None) if block.key is None else values(new, block.key) != values(old, block.key))]
    present = {block.key for block in new}
    removed = dict.fromkeys(block.label for block in old if block.key and block.key not in present and block.key not in UNION)
    back = any(block.text.strip() and not block.empty and block.text.strip() not in values(new, block.key)
               for block in old if block.key is None or block.key in UNION)
    return '\n'.join(changed + [f'{name}: —' for name in removed]), back


def _hiding_text(entry) -> str | None:
    """«Назва: —» for every field of the entry; None when some of the text cannot be hidden this way."""
    blocks = [block for block in split_fields(entry.text) if block.text.strip()]
    if any(block.key is None or block.key in UNION and not block.empty for block in blocks):
        return None
    return '\n'.join(dict.fromkeys(f'{block.label}: —' for block in blocks if not block.empty))


def _author_part(card, history: _History, inherited: list, named) -> tuple[list, bool] | None:
    """(the author's entries of a copy made before the layers, whether text the author deleted comes back), or None when
    a copy limited to a scene would show its old text earlier. `named`: the card in the source the snapshot names."""
    source, then = {e.id: e for e in inherited}, {e.id: e for e in named.entries} if named else {}
    own, made, untouched, back = [], [], [], False
    for entry in card.entries:
        before = history.first.get(entry.id)
        if entry.id not in history.copied and entry.id not in source or before is None:
            own.append(entry)
        elif entry.availability == 'from_scene' and before.availability != 'from_scene':
            hiding = _hiding_text(source[entry.id]) if entry.id in source else ''
            if hiding is None:
                return None
            if hiding:
                made.append(_author_entry(hiding))
                own.append(made[-1])
            own.append(entry.model_copy(update={'id': new_id(), 'origin': 'author'}))
        elif entry.text in {item[entry.id].text for item in (history.first, then, source) if entry.id in item}:
            untouched.append(entry)
        else:
            text, lost = _edited_fields(before.text, entry.text)
            back = back or lost and entry.id in source
            if text:
                made.append(_author_entry(text))
                own.append(made[-1])
    # The author's new field replaces every inherited one of its name, so the same fields of the untouched entries come along.
    for index, item in enumerate(own):
        if item in made:
            keys = {block.key for block in split_fields(item.text)} - UNION - {None}
            beside = [block.text.strip('\n') for entry in untouched if entry.id in source
                      for block in split_fields(source[entry.id].text) if block.key in keys and not block.empty]
            if beside:
                own[index] = item.model_copy(update={'text': '\n'.join([item.text, *beside])})
    deleted = set(history.copied) - {e.id for e in card.entries}
    return own, back or bool(deleted & set(source))


def _marked(card) -> bool:
    return any(entry.inherited for entry in card.entries)


def _source_cards(repo, source, version_id=None) -> list[CharacterRecord]:
    """The cards of a source book (the current ones or a version) with the layers it would have after a refresh, without
    writing to it, so the order in which the books are refreshed does not matter."""
    from ..memory.series_start import read_series_start
    cards = _cards(repo, version_id or source.characters_version_id)
    if not source.series_start_version_id:
        return cards
    snapshot = read_series_start(repo.read_text(source.series_start_version_id), source.series_start_version_id).source
    owners = {id: item for item in snapshot['sources'] for id in item['card_hashes']}
    old = {card.id for card in cards if card.id in owners and not _marked(card)}
    if not old:
        return cards
    books, histories, result = _Books(repo, source), _histories(repo, source, old, snapshot['sources']), []
    given = {}
    for item in snapshot['sources']:
        if old & set(item['card_hashes']):
            given[item['story_id']] = _given(repo, books, item)
    known = (snapshot.get('calendar') or {}).get('books', {})
    for card in cards:
        history = histories.get(card.id) if card.id in old else None
        if history is None:
            result.append(card)
            continue
        owner = owners[card.id]['story_id']
        layers = {e.id: e.inherited for e in given[owner].get(card.id, [])}
        unknown = books.layer(owner, known.get(owner, {}).get('number'), None)
        inherited = books.ordered([e.model_copy(update={'inherited': layers.get(id, unknown)}) for id, e in history.first.items()
                                   if id in history.copied or id in layers])
        part = _author_part(card, history, inherited, _named_card(repo, [owners[card.id]], card.id))
        result.append(card.model_copy(update={'entries': inherited + part[0]}) if part else card)
    return result


def _given(repo, books, item: dict) -> dict[str, list]:
    """{card id: entries with their layers} of the source version a snapshot names; {} when it cannot be read."""
    try:
        source = repo.get_story(item['story_id'])
        return {card.id: _inherited(repo, books, source, card) for card in _source_cards(repo, source, item['characters_version_id'])}
    except (KeyError, ValueError, OSError):  # deleted, in the trash or damaged: the layers are not known any more
        return {}


def _inherited(repo, books, source, card) -> list[CharacterEntry]:
    """The entries of a source card as another book holds them: its own ones take the source as their layer."""
    scenes = {s.id: s.position + 1 for s in repo.list_scenes(source.id)}
    entries = []
    for entry in card.entries:
        if entry.inherited:
            layer = books.layer(entry.inherited.story_id, entry.inherited.number, entry.inherited.revealed, entry.inherited.world)
        else:
            revealed = scenes.get(entry.available_from_scene_id, len(scenes) + 1) if entry.availability == 'from_scene' else None
            layer = books.layer(source.id, None, revealed)
        entries.append(entry.model_copy(update={'availability': 'timeless', 'available_from_scene_id': None, 'inherited': layer}))
    return books.ordered(entries)


def _older(repo, history: _History, source_ids: list[str], card_id: str) -> bool:
    """Whether the book had the card before any of the sources: then it was copied from here, not into here."""
    since = [found[card_id].since for id in source_ids if card_id in (found := _histories(repo, repo.get_story(id), {card_id}, []))]
    return bool(since) and history.since < min(since)


def _content(entry) -> tuple:
    return entry.text, entry.origin, entry.inherited, [s.quote for s in entry.sources]


def inherit_cards(repo, story, source_ids: list[str], snapshot_sources: list) -> CardsResult:
    """Bring the cards of the sources into the book: a missing card is added, the inherited part of a card with the same
    ID follows the source, the author's entries and the name stay. Of several sources with one card the first in
    `source_ids` gives it, a book before the world
    bible. Publishes a new cards version only when something changed; a save made meanwhile is a revision conflict."""
    from ..characters.service import PROSE_SOURCE_KINDS
    own = _cards(repo, story.characters_version_id)
    result, books = CardsResult(story.characters_version_id), _Books(repo, story)
    cards, names = {c.id: c for c in own}, {name_key(c.name) for c in own}
    offered = {}
    bibles = [id for id in source_ids if repo.get_story(id).series_bible]
    for source_id in [id for id in source_ids if id not in bibles] + bibles:
        source = repo.get_story(source_id)
        for card in _source_cards(repo, source):
            entries = _inherited(repo, books, source, card)
            if card.id not in offered:
                offered[card.id] = (card, entries)
            elif source.series_bible:  # the card of a book goes on from the world: only the world's part is taken anew
                kept, now = offered[card.id]
                offered[card.id] = (kept, books.ordered(entries + [e for e in now if e.inherited.story_id != source.id]))
    old = {key for key in offered if key in cards and not _marked(cards[key])}
    histories = _histories(repo, story, old, snapshot_sources) if old else {}
    fresh = []
    for key, (card, inherited) in offered.items():
        current = cards.get(key)
        # What came from this very book is its own already (the books changed places in the series).
        inherited = [e for e in inherited if e.inherited.story_id != story.id]
        if current is None:
            if name_key(card.name) in names:
                result.clash.append(card.name)
                continue
            names.add(name_key(card.name))
            authored = []
        elif _marked(current) or key in histories and _older(repo, histories[key], source_ids, key):
            authored = [e for e in current.entries if not e.inherited]
        else:
            part = _author_part(current, histories[key], inherited, _named_card(repo, snapshot_sources, key)) if key in histories else None
            if part is None:
                result.kept.append(current.name)
                continue
            authored, restored = part
            if restored:
                result.restored.append(current.name)
        present = {e.id for e in authored}
        inherited = [e for e in inherited if e.id not in present]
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
    repo.publish_story_material(story.id, 'characters_version_id', saved.id, story.revision)
    result.version_id = saved.id
    return result
