"""The author's decisions on contradictions of a place (LOCATION-ENTRIES-S15; design «Суперечності у відомостях місця»,
§3, §4 and §6). What is in force is only `standing`'s business: a decision here writes a record and never rewrites the
text of an entry. The functions on `cards` change them in place; the ones on `db` write the cards that changed, on the
transaction of `change_locations`, and a refusal writes nothing."""
import secrets
from collections.abc import Mapping, Sequence

from ..location_entries import (ENTRIES_PER_CARD, SINGLE_ASPECTS, SOURCES_PER_ENTRY, Contradiction, LocationConflict,
                                LocationEntry, Standing, available_from, current_entries, decided_entries, holds_from, is_part, merge_group,
                                norm, standing, without_records)
from ..locations import canonical
from .locations import EntryRefused, StoryLocation, _active_positions, _all_given, _write, entry_text, load_locations

Cards = dict[str, StoryLocation]
GONE = "Суперечність уже розв'язано або видалено"
NOT_NOW = 'Ця дія із суперечністю вже недоступна; оновіть локації'
FULL = f'У картці вже {ENTRIES_PER_CARD} відомостей'


def target_of(cards: Cards, card_id: str) -> str:
    if card_id not in cards:
        raise EntryRefused('Невідома локація', 404)
    return canonical({card.id: card.merged_into for card in cards.values()}, card_id)


def entries_of(cards: Cards, target: str) -> dict[str, LocationEntry]:
    return {entry.id: entry for id in merge_group(cards, target) for entry in cards[id].entries}


def save(db, story_id: str, cards: Cards):
    stored = load_locations(db, story_id)
    for card in cards.values():
        if card != stored[card.id]:
            _write(db, StoryLocation.model_validate(card.model_dump()))


def _put(cards: Cards, record: Contradiction, **update) -> Contradiction:
    """Writes a changed record over the old one, on the card that holds it."""
    changed = Contradiction.model_validate({**record.model_dump(), **update})
    for card in cards.values():
        card.contradictions = [changed if held.id == record.id else held for held in card.contradictions]
    return changed


def carrier(record: Contradiction, stands: Standing) -> str | None:
    """The entry that carries «Змінити вибір» of a decided record: the chosen one, the merged text, the newer one of a
    change, the older one of two that both hold. None while the decision does nothing (a chain, the trash, a split)."""
    if record.decision == 'chosen':
        [other] = [id for id in record.entry_ids if id != record.chosen_id]
        return record.chosen_id if record.chosen_id not in stands.gone and other in stands.gone else None
    if record.decision == 'merged':
        shown = record.merged_id not in stands.gone and any(id in stands.gone for id in record.entry_ids)
        return record.merged_id if shown else None
    pair = stands.pairs.get(record.id)
    return None if pair is None or record.decision == 'open' else pair[record.decision == 'since']


def record_actions(record: Contradiction, stands: Standing, entries: Mapping[str, LocationEntry],
                   positions: Mapping[str, int]) -> list[str]:
    """What the author can do with the record now; the page shows only these and `decide` takes only these. Nothing for a
    record that is silent. A refusal that depends on the rest of the card (a repeat, a full card) is given on the act."""
    if record.decision != 'open':
        return [] if carrier(record, stands) is None else ['open']
    if record.id not in stands.pairs:
        return []
    older, newer = (holds_from(entries[id], stands, positions) for id in stands.pairs[record.id])
    return ['choose', 'merge', *(['since'] if older != newer else []), *(['both'] if record.aspect not in SINGLE_ASPECTS else [])]


def records_view(card: StoryLocation, stands: Standing, entries: Mapping[str, LocationEntry],
                 positions: Mapping[str, int]) -> list[dict]:
    """The records of the card the author can do something with. `carrier_id` holds «Змінити вибір» of a decided one;
    `since_scene_id` is where the newer entry of an open or dated one starts (None: the beginning of the book)."""
    result = []
    for record in card.contradictions:
        actions = record_actions(record, stands, entries, positions)
        if not actions:
            continue
        older, newer = stands.pairs.get(record.id, record.entry_ids)
        merged = entries.get(record.merged_id)
        result.append({'id': record.id, 'aspect': record.aspect, 'older_id': older, 'newer_id': newer, 'by': record.by,
                       'reason': record.reason, 'decision': record.decision, 'carrier_id': carrier(record, stands),
                       'merged_text': merged.text if merged else None,
                       'since_scene_id': available_from(entries[newer], stands, positions)[1], 'actions': actions})
    return result


def entry_state(id: str, entry: LocationEntry, stands: Standing, positions: Mapping[str, int]) -> dict | None:
    """What the decisions change for one entry, or None: `gone` why it is out ('chosen' | 'merged'), `held` that it waits
    for the author, and the scenes it holds from and until (None: the beginning, the end; until the first scene: nowhere)."""
    if id not in stands.gone and id not in stands.held and id not in stands.until and id not in stands.start:
        return None
    until = stands.until.get(id)
    after = [] if until is None else [scene for scene in positions if positions[scene] >= until]
    return {'gone': stands.gone.get(id), 'held': id in stands.held,
            'from_scene_id': available_from(entry, stands, positions)[1],
            'until_scene_id': min(after, key=lambda scene: positions[scene], default=None)}


def mark(db, story_id: str, card_id: str, entry_ids: Sequence[str]) -> str:
    """The author says that two entries of a place contradict each other. A pair already dated or let be is asked about
    again; returns the id of the record."""
    cards, positions = load_locations(db, story_id), _active_positions(db, story_id)
    target = target_of(cards, card_id)
    entries, stands = entries_of(cards, target), standing(cards, target, positions)
    if len(entry_ids) != 2 or len(set(entry_ids)) != 2:
        raise EntryRefused('Оберіть дві різні відомості')
    if any(id not in entries or id in stands.gone for id in entry_ids):
        raise EntryRefused('Відомість не знайдено', 404)
    first, second = (entries[id] for id in entry_ids)
    if first.aspect != second.aspect or first.aspect == 'general' or first.aspect in SINGLE_ASPECTS:
        raise EntryRefused('Суперечити можуть дві відомості одного аспекту, крім підлоги, стін, стелі й загального')
    if any(holds_from(entry, stands, positions) is None for entry in (first, second)):
        raise EntryRefused('Відомість починається зі сцени в кошику')
    known = next((record for record in stands.records.values() if set(record.entry_ids) == set(entry_ids)), None)
    if known is not None:
        if known.decision not in ('since', 'both'):
            raise EntryRefused(NOT_NOW, 409)
        _put(cards, known, decision='open', by='author', reason='')
    else:
        known = Contradiction(id='ct_' + secrets.token_hex(12), aspect=first.aspect, entry_ids=list(entry_ids), by='author')
        holder = next(id for id in merge_group(cards, target) if first in cards[id].entries)
        cards[holder].contradictions = [*cards[holder].contradictions, known]
    save(db, story_id, cards)
    return known.id


def decide(db, story_id: str, card_id: str, record_id: str, action: str, entry_id: str | None = None,
           text: str | None = None):
    """One action of the author on a record of the place, also one held by another card merged with `card_id`."""
    cards, positions = load_locations(db, story_id), _active_positions(db, story_id)
    target = target_of(cards, card_id)
    stands = standing(cards, target, positions)
    record = stands.records.get(record_id)
    allowed = [] if record is None else record_actions(record, stands, entries_of(cards, target), positions)
    if not allowed:
        raise EntryRefused(GONE, 404)
    if action not in allowed:
        raise EntryRefused(NOT_NOW, 409)
    if action == 'choose' and entry_id not in record.entry_ids:
        raise EntryRefused('Відомість не знайдено', 404)
    settle(cards, target, positions, record, action, entry_id, text)
    save(db, story_id, cards)


def settle(cards: Cards, target: str, positions: Mapping[str, int], record: Contradiction, action: str,
           entry_id: str | None = None, text: str | None = None):
    """Writes the decision; every record in which the winner lost before is open again, on any card of the book, so what
    the author chose last always holds. Then the other open conflicts of the floor, walls or ceiling follow."""
    if action == 'choose':
        _win(cards, entry_id)
        _put(cards, record, decision='chosen', chosen_id=entry_id)
        _only_one(cards, target, positions, entry_id)
    elif action == 'merge':
        merged_id = _merged_text(cards, target, positions, record, entry_text(record.aspect, text))
        _win(cards, merged_id)
        _put(cards, record, decision='merged', merged_id=merged_id, chosen_id=None)
        _only_one(cards, target, positions, merged_id)
    else:
        _put(cards, record, decision=action, chosen_id=None)
    settle_conflicts(cards, target, positions)


def _win(cards: Cards, id: str):
    for card in cards.values():
        for record in card.contradictions:
            if id in record.entry_ids and (record.decision == 'merged' or record.decision == 'chosen' and record.chosen_id != id):
                _put(cards, record, decision='open', chosen_id=None)


def _merged_text(cards: Cards, target: str, positions: Mapping[str, int], record: Contradiction, text: str) -> str:
    """The author's text of the two, on the card of the record: it rests on the sources of both and starts at the earlier
    one. A text joined before and undone since is written over."""
    entries, stands = entries_of(cards, target), standing(cards, target, positions)
    pair = [entries[id] for id in record.entry_ids]
    start = {entry.id: holds_from(entry, stands, positions) for entry in pair}
    first = min((entry for entry in pair if start[entry.id] is not None), key=lambda entry: start[entry.id], default=pair[0])
    availability, scene_id = available_from(first, stands, positions)
    said = {}
    for source in (source for entry in pair for source in entry.sources):
        said.setdefault(source.scene_id, source)
    given, *others = _all_given(*pair) or [None]
    id = record.merged_id if record.merged_id in entries else 'le_' + secrets.token_hex(12)
    entry = LocationEntry(id=id, aspect=record.aspect, text=text, availability=availability, available_from_scene_id=scene_id,
                          origin='author', sources=list(said.values())[:SOURCES_PER_ENTRY], given=given,
                          given_also=others[:SOURCES_PER_ENTRY])
    if id in entries:
        for card in cards.values():
            card.entries = [entry if held.id == id else held for held in card.entries]
        return id
    holder = next(card for card in cards.values() if any(held.id == record.id for held in card.contradictions))
    if len(holder.entries) >= ENTRIES_PER_CARD:
        raise EntryRefused(FULL)
    holder.entries = [*holder.entries, entry]
    return id


def _only_one(cards: Cards, target: str, positions: Mapping[str, int], id: str):
    """Refuses a decision after which the card of `id` has another entry in force from the same start: the same text, or
    any text of an aspect that holds one."""
    stands = standing(cards, target, positions)
    card = next(card for card in cards.values() if any(entry.id == id for entry in card.entries))
    entry = next(entry for entry in card.entries if entry.id == id)
    at = holds_from(entry, stands, positions)
    same = [other for other in card.entries if other.id != id and other.id not in stands.gone and other.id not in stands.held
            and other.aspect == entry.aspect and at is not None and holds_from(other, stands, positions) == at]
    if any(norm(other.text) == norm(entry.text) for other in same):
        raise EntryRefused('Така відомість уже є')
    if same and entry.aspect in SINGLE_ASPECTS:
        raise EntryRefused('Для цього аспекту вже є відомість із тим самим початком; змініть її')


def settle_conflicts(cards: Cards, target: str, positions: Mapping[str, int]):
    """Every open conflict on an entry of a record of the group stands against what is in force at its scene (one of a
    file, at the start of its entry). With the text in force, or one the author decided on or is asked about already, it goes and
    gives that entry its sources; a part of a merged text goes too."""
    from ..location_setting import _add_source, conflict_sources
    stands, entries = standing(cards, target, positions), entries_of(cards, target)
    named = {id for record in stands.records.values() for id in (*record.entry_ids, record.merged_id)}
    merged = {record.merged_id for record in stands.records.values() if record.decision == 'merged'}
    decided = decided_entries(stands)
    for card in (cards[id] for id in merge_group(cards, target)):
        kept = []
        for conflict in card.conflicts:
            entry = entries.get(conflict.entry_id)
            against = (_in_force(cards, target, positions, conflict, entry, stands)
                       if conflict.status == 'open' and conflict.entry_id in named and entry is not None else None)
            if against is None:
                kept.append(conflict)
                continue
            known = next((entry for entry in [against, *(entries[id] for id in entries if id in decided)]
                          if entry.aspect == conflict.aspect and norm(entry.text) == norm(conflict.text)), None)
            if known is not None:
                for source in conflict_sources(conflict):
                    _add_source(known, source, {}, positions)
            elif not (against.id in merged and is_part(conflict.text, against.text)):
                kept.append(conflict.model_copy(update={'entry_id': against.id}))
        card.conflicts = kept


def _in_force(cards: Cards, target: str, positions: Mapping[str, int], conflict: LocationConflict, entry: LocationEntry,
              stands: Standing) -> LocationEntry | None:
    """The entry of the conflict's aspect a scene gets at its place, or the nearest one after it."""
    at = positions.get(conflict.scene_id, holds_from(entry, stands, positions))
    if at is None:
        return None
    for position in [at, *sorted(position for position in positions.values() if position > at)]:
        for found in current_entries(cards, [target], positions, position)[target]:
            if found.aspect == conflict.aspect:
                return found
    return None


def convert_conflict(cards: Cards, card_id: str, conflict: LocationConflict, sources, action: str, text: str | None,
                     positions: Mapping[str, int], owner_id: str, holder_id: str):
    """§4: the text of a conflict becomes an entry on the card `holder_id` next to the existing one (on `owner_id`), and
    the action becomes a decision on the two. A text no active scene says, and no file, starts where the existing one
    does and is the author's."""
    target = target_of(cards, card_id)
    old = next(entry for entry in cards[owner_id].entries if entry.id == conflict.entry_id)
    fields = dict(id='le_' + secrets.token_hex(12), aspect=conflict.aspect, text=conflict.text)
    if conflict.origin == 'imported' and conflict.scene_id is None:
        new = LocationEntry(**fields, availability='timeless', origin='imported', given=conflict.given)
    elif conflict.origin != 'imported' and conflict.scene_id in positions:
        new = LocationEntry(**fields, availability='from_scene', available_from_scene_id=conflict.scene_id,
                            origin=conflict.origin, sources=sources)
    else:
        new = LocationEntry(**fields, availability=old.availability, available_from_scene_id=old.available_from_scene_id,
                            origin='author', sources=sources)
    holder = cards[holder_id]
    if len(holder.entries) >= ENTRIES_PER_CARD:
        raise EntryRefused(FULL)
    holder.entries = [*holder.entries, new]
    record = Contradiction(id='ct_' + secrets.token_hex(12), aspect=conflict.aspect, entry_ids=[old.id, new.id], by='author')
    cards[owner_id].contradictions = [*cards[owner_id].contradictions, record]
    cards[card_id].conflicts = [held for held in cards[card_id].conflicts if held.id != conflict.id]
    act, chosen = {'keep': ('choose', old.id), 'replace': ('choose', new.id), 'both': ('merge', None),
                   'from_scene': ('since', None)}[action]
    settle(cards, target, positions, record, act, chosen, text)
    if act == 'since':
        _only_one(cards, target, positions, new.id)


def drop_entries(cards: Cards, gone: set[str]):
    """The entries go, with their records, the hidden texts of those records and the conflicts on them."""
    gone = without_records(list(cards.values()), gone)
    for card in cards.values():
        card.entries = [entry for entry in card.entries if entry.id not in gone]
        card.conflicts = [conflict for conflict in card.conflicts if conflict.entry_id not in gone]


def remove_entry(cards: Cards, positions: Mapping[str, int], card_id: str, id: str):
    """The author deletes an entry. One a decision took out leaves what is in force as it was: the winner keeps the start
    it had (and is the author's then: a rerun would move it), and what the deleted one had won over is the winner's; the
    same text on another card, out for the same reason, takes its place in the records instead."""
    target = target_of(cards, card_id)
    stands, entries = standing(cards, target, positions), entries_of(cards, target)
    if stands.gone.get(id) in ('chosen', 'merged'):
        records = list(stands.records.values())
        winners = [record.merged_id if record.decision == 'merged' else record.chosen_id for record in records
                   if id in record.entry_ids and record.decision in ('chosen', 'merged') and record.chosen_id != id]
        for winner in winners:
            _bake(cards, entries[winner], stands, positions)
        named = {held for record in records for held in record.entry_ids}
        twin = next((entry.id for entry in entries.values() if entry.id != id and entry.id in stands.gone and entry.id not in named
                     and entry.aspect == entries[id].aspect and norm(entry.text) == norm(entries[id].text)), None)
        for record in records if winners else ():
            if twin is not None and id in record.entry_ids:
                _put(cards, record, entry_ids=[twin if held == id else held for held in record.entry_ids],
                     chosen_id=twin if record.chosen_id == id else record.chosen_id)
            elif twin is None and id in (record.chosen_id, record.merged_id) and record.decision != 'open':
                _hand_over(cards, record, id, winners[0])
    drop_entries(cards, {id})


def _bake(cards: Cards, winner: LocationEntry, stands: Standing, positions: Mapping[str, int]):
    availability, scene_id = available_from(winner, stands, positions)
    if (availability, scene_id) == (winner.availability, winner.available_from_scene_id):
        return
    for card in cards.values():
        card.entries = [entry.model_copy(update={'availability': availability, 'available_from_scene_id': scene_id,
                                                 'origin': 'author'}) if entry.id == winner.id else entry for entry in card.entries]


def _hand_over(cards: Cards, record: Contradiction, id: str, winner: str):
    """What the deleted `id` had won over in `record` is lost to `winner` from now on."""
    holder = next(card for card in cards.values() if any(held.id == record.id for held in card.contradictions))
    known = {frozenset(held.entry_ids) for card in cards.values() for held in card.contradictions}
    for loser in record.entry_ids:
        if loser not in (id, winner) and frozenset((loser, winner)) not in known:
            holder.contradictions = [*holder.contradictions, Contradiction(
                id='ct_' + secrets.token_hex(12), aspect=record.aspect, entry_ids=[winner, loser], by=record.by,
                decision='chosen', chosen_id=winner)]


def forget_records(cards: Cards, entry: LocationEntry, aspect: str, text: str):
    """The author rewrites an entry: with another aspect it leaves its records, with another text the open ones (a
    decision made stays: the author only corrects what is decided)."""
    if aspect != entry.aspect:
        gone = without_records(list(cards.values()), {entry.id}) - {entry.id}
    elif norm(text) != norm(entry.text):
        open_ones = [record for card in cards.values() for record in card.contradictions
                     if record.decision == 'open' and entry.id in record.entry_ids]
        gone = {record.merged_id for record in open_ones if record.merged_id is not None}
        for card in cards.values():
            card.contradictions = [record for record in card.contradictions if record not in open_ones]
    else:
        return
    drop_entries(cards, gone)


def free_starts(cards: Cards, card_id: str, positions: Mapping[str, int], id: str | None = None) -> set[str]:
    """The entries whose start another one of the card may take: those out of the book or waiting for the author, and the
    other one of a contradiction with `id`."""
    stands = standing(cards, target_of(cards, card_id), positions)
    return set(stands.gone) | stands.held | {held for record in stands.records.values() if id in record.entry_ids
                                             for held in record.entry_ids}
