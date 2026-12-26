"""LOCATION-ENTRIES (import): the `locations.md` file and the merge of its entries into location cards (no IO)."""
import secrets
from collections.abc import Mapping
from typing import TYPE_CHECKING, NamedTuple

from .location_entries import (ASPECT_LABELS, ASPECTS, ENTRIES_PER_CARD, ENTRY_TEXT_LIMIT, GENERAL_TEXT_LIMIT,
                               OLD_ASPECT_LABELS, SINGLE_ASPECTS, EntryGiven, LocationConflict, LocationEntry, Standing, holds_from,
                               merge_group, norm, standing)
from .locations import canonical, location_id, normalize

if TYPE_CHECKING:
    from .storage.locations import StoryLocation


class LocationImportError(ValueError):
    """A refusal whose text names the line or the card; it reaches the author as the error of the file."""


class ImportedPlace(NamedTuple):
    path: str
    items: list[tuple[str,str,int]]   # (aspect, text, line number from 1)


_NAMES={name.lower():aspect for aspect in ASPECTS for name in (aspect,ASPECT_LABELS['uk'][aspect],ASPECT_LABELS['en'][aspect])}|OLD_ASPECT_LABELS


def parse_locations(markdown: str) -> list[ImportedPlace]:
    """«## path» starts a place; under it each non-empty line is one entry. «Aspect: text» with a known aspect (its key or
    its uk/en label, also an old one, case ignored) gives that aspect; a known aspect without text is skipped; any other line goes to
    `general` whole. Lines before the first heading are skipped. A heading without a path («##», «## /») raises with
    its line, as does a text over the aspect limit."""
    places=[]
    for number,raw in enumerate((markdown or '').splitlines(),1):
        line=raw.strip()
        if line=='##' or line.startswith('## '):
            path=line[2:].strip()
            if not place_parts(path):raise LocationImportError(f'Рядок {number}: заголовок без шляху місця')
            places.append(ImportedPlace(path,[]));continue
        if not line or not places:continue
        name,colon,rest=line.partition(':')
        aspect=_NAMES.get(name.strip().lower()) if colon else None
        if aspect is None:aspect,text='general',line
        else:text=rest.strip()
        if not text:continue
        limit=GENERAL_TEXT_LIMIT if aspect=='general' else ENTRY_TEXT_LIMIT
        if len(text)>limit:raise LocationImportError(f'Рядок {number}: відомість довша за {limit} знаків')
        places[-1].items.append((aspect,text,number))
    return places


def place_parts(path: str) -> tuple[str,...]:
    return tuple(part.strip() for part in path.split('/') if part.strip())


class ImportMerge(NamedTuple):
    entries: dict[str,list[LocationEntry]]          # canonical card id -> new entries
    conflicts: dict[str,list[LocationConflict]]     # canonical card id -> new conflicts
    new_cards: bool                                 # some path needs a card that does not exist yet
    added_entries: int
    added_conflicts: int
    skipped_repeats: int


class ItemsMerge(NamedTuple):
    entries: dict[str,list[LocationEntry]]          # canonical card id -> new entries
    conflicts: dict[str,list[LocationConflict]]     # id of the card that holds the disputed entry -> new conflicts
    skipped_repeats: int
    dropped: list[tuple[str,str,str]]               # (card id of the item, aspect, text) over ENTRIES_PER_CARD


def _earliest(pool, card_id: str, stands: Standing, positions: Mapping[str,int]):
    """The (entry, holder) of `pool` that holds from the earliest active scene; the target's own entry first, then by id."""
    placed=[(holds_from(e,stands,positions),holder!=card_id,e.id,e,holder) for e,holder in pool]
    placed=sorted((x for x in placed if x[0] is not None),key=lambda x:x[:3])
    return placed[0][3:] if placed else None


def merge_items(cards: Mapping[str,'StoryLocation'], items, positions: Mapping[str,int] | None = None,
                active: Mapping[str,int] | None = None) -> ItemsMerge:
    """The rules that add offered entries to the cards as they are. `items` are (card id, path, [(aspect, text, quote, given)]);
    `given` (`EntryGiven`, may be left out) names the book or the file of a new entry or conflict;
    entries go to the canonical card of the id (a card not created yet is its own canonical card). The checks below look
    at the whole merge group (`merge_group`: the canonical card and the cards merged into it). A repeat (same aspect and
    `norm(text)` among the group's entries, also ones added by this call) is skipped. A single-valued aspect the group
    already has with another text gives an imported conflict on the last entry of that aspect of the canonical card
    (when it has none, the last one in group order), kept on the card that holds it, unless a card of the group has a
    conflict of that aspect and text already (open or kept). An entry the author's decision took out (`standing`) is
    compared with nothing, and its text offered again is a repeat. A card that would hold more than ENTRIES_PER_CARD entries
    of its own refuses everything.

    `positions` (the active scenes of the book) turns on the rules of a series snapshot: its setting holds from the
    start of the book, so a single-valued aspect is compared with the group's earliest entry only (one anchored in the
    trash does not count), and an entry over the cap is dropped and named instead of a refusal. Without it `active` are
    the active scenes, for `standing` only."""
    merged={card.id:card.merged_into for card in cards.values()}
    entries={};conflicts={};repeats=0;dropped=[]
    for item_id,path,offered in items:
        card_id=canonical(merged,item_id)
        card=cards.get(card_id)
        ids=merge_group(cards,card_id);group=[cards[gid] for gid in ids if gid in cards]
        existing=[(e,c.id) for c in group for e in c.entries]   # (entry, id of the card that holds it)
        stands=standing(cards,card_id,positions or active or {})
        added=entries.setdefault(card_id,[])
        for aspect,text,quote,*source in offered:
            given=source[0] if source else None
            same=[(e,holder) for e,holder in existing+[(e,card_id) for e in added] if e.aspect==aspect]
            if any(e.id in stands.gone and norm(e.text)==norm(text) for e,_ in same):repeats+=1;continue
            same=[(e,holder) for e,holder in same if e.id not in stands.gone and (e.id not in stands.held or norm(e.text)==norm(text))]
            against=None
            if positions is not None and aspect in SINGLE_ASPECTS:
                against=_earliest(same,card_id,stands,positions)
                if against and norm(against[0].text)==norm(text):repeats+=1;continue
            else:
                if any(norm(e.text)==norm(text) for e,_ in same):repeats+=1;continue
                if aspect in SINGLE_ASPECTS and same:
                    own=[x for x in same if x[1]==card_id]   # the target's own entry is the one a scene sees
                    against=(own or same)[-1]
            if against:
                known=[c for g in group for c in g.conflicts]+[c for gid in ids for c in conflicts.get(gid,())]
                if any(c.aspect==aspect and norm(c.text)==norm(text) for c in known):repeats+=1;continue
                last,holder=against
                conflicts.setdefault(holder,[]).append(LocationConflict(
                    id='lc_'+secrets.token_hex(12),aspect=aspect,entry_id=last.id,text=text,quote=quote,origin='imported',
                    given=given))
                continue
            if positions is not None and len(card.entries if card else ())+len(added)>=ENTRIES_PER_CARD:
                dropped.append((item_id,aspect,text));continue
            added.append(LocationEntry(id='le_'+secrets.token_hex(12),aspect=aspect,text=text,availability='timeless',
                                       origin='imported',given=given))
        if len(card.entries if card else ())+len(added)>ENTRIES_PER_CARD:
            raise LocationImportError(f'Картка «{card.path if card else path}»: понад {ENTRIES_PER_CARD} відомостей; '
                                      'файл не застосовано')
    return ItemsMerge({k:v for k,v in entries.items() if v},{k:v for k,v in conflicts.items() if v},repeats,dropped)


def merge_places(cards: Mapping[str,'StoryLocation'], story_id: str, markdown: str, name: str | None = None,
                 active: Mapping[str,int] | None = None, at: str | None = None) -> ImportMerge:
    """The import of `markdown` (parsed by `parse_locations`; a conflict quotes its file line) over the cards as they
    are, by the rules of `merge_items`; `name` is the file the new entries say they came from, `at` when, `active` the active scenes of the
    story; a card over the cap refuses the whole file."""
    lines=(markdown or '').splitlines()
    given=EntryGiven(kind='file',name=name,at=at) if name else None
    items=[];new_cards=False
    for place in parse_locations(markdown):
        parts=place_parts(place.path)
        if not parts:continue
        keys=[normalize(parts[:n]) for n in range(1,len(parts)+1)]
        new_cards=new_cards or any(location_id(story_id,key) not in cards for key in keys)
        items.append((location_id(story_id,keys[-1]),place.path,
                      [(aspect,text,lines[number-1].strip(),given) for aspect,text,number in place.items]))
    merge=merge_items(cards,items,active=active)
    return ImportMerge(merge.entries,merge.conflicts,new_cards,sum(map(len,merge.entries.values())),
                       sum(map(len,merge.conflicts.values())),merge.skipped_repeats)
