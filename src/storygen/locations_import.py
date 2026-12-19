"""LOCATION-ENTRIES (import): the `locations.md` file and the merge of its entries into location cards (no IO)."""
import secrets
from collections.abc import Mapping
from typing import TYPE_CHECKING, NamedTuple

from .location_entries import (ASPECT_LABELS, ASPECTS, ENTRIES_PER_CARD, ENTRY_TEXT_LIMIT, GENERAL_TEXT_LIMIT,
                               SINGLE_ASPECTS, LocationConflict, LocationEntry, norm)
from .locations import canonical, location_id, normalize

if TYPE_CHECKING:
    from .storage.locations import StoryLocation


class LocationImportError(ValueError):
    """A refusal whose text names the line or the card; it reaches the author as the error of the file."""


class ImportedPlace(NamedTuple):
    path: str
    items: list[tuple[str,str,int]]   # (aspect, text, line number from 1)


_NAMES={name.lower():aspect for aspect in ASPECTS for name in (aspect,ASPECT_LABELS['uk'][aspect],ASPECT_LABELS['en'][aspect])}


def parse_locations(markdown: str) -> list[ImportedPlace]:
    """«## path» starts a place; under it each non-empty line is one entry. «Aspect: text» with a known aspect (its key or
    its uk/en label, case ignored) gives that aspect; a known aspect without text is skipped; any other line goes to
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


def merge_places(cards: Mapping[str,'StoryLocation'], story_id: str, markdown: str) -> ImportMerge:
    """The import rules of `markdown` (parsed by `parse_locations`; a conflict quotes its file line) over the cards as
    they are: entries go to the canonical card of each path (a card not created yet is its own canonical card). A repeat (same aspect and `norm(text)` among the card's entries, also ones added from this
    file) is skipped. A single-valued aspect the card already has with another text gives an imported conflict on the
    last entry of that aspect, unless the card has a conflict of that aspect and text already (open or kept). A card
    that would hold more than ENTRIES_PER_CARD entries refuses the whole file."""
    lines=(markdown or '').splitlines()
    merged={card.id:card.merged_into for card in cards.values()}
    entries={};conflicts={};new_cards=False;repeats=0
    for place in parse_locations(markdown):
        parts=place_parts(place.path)
        if not parts:continue
        keys=[normalize(parts[:n]) for n in range(1,len(parts)+1)]
        new_cards=new_cards or any(location_id(story_id,key) not in cards for key in keys)
        card_id=canonical(merged,location_id(story_id,keys[-1]))
        card=cards.get(card_id)
        existing=list(card.entries) if card else []
        added=entries.setdefault(card_id,[]);opened=conflicts.setdefault(card_id,[])
        for aspect,text,number in place.items:
            same=[e for e in existing+added if e.aspect==aspect]
            if any(norm(e.text)==norm(text) for e in same):repeats+=1;continue
            if aspect in SINGLE_ASPECTS and same:
                known=(list(card.conflicts) if card else [])+opened
                if any(c.aspect==aspect and norm(c.text)==norm(text) for c in known):repeats+=1;continue
                opened.append(LocationConflict(id='lc_'+secrets.token_hex(12),aspect=aspect,entry_id=same[-1].id,text=text,
                                               quote=lines[number-1].strip(),origin='imported'))
                continue
            added.append(LocationEntry(id='le_'+secrets.token_hex(12),aspect=aspect,text=text,availability='timeless',
                                       origin='imported'))
        if len(existing)+len(added)>ENTRIES_PER_CARD:
            raise LocationImportError(f'Картка «{card.path if card else place.path}»: понад {ENTRIES_PER_CARD} відомостей; '
                                      'файл не застосовано')
    entries={k:v for k,v in entries.items() if v};conflicts={k:v for k,v in conflicts.items() if v}
    return ImportMerge(entries,conflicts,new_cards,sum(map(len,entries.values())),sum(map(len,conflicts.values())),repeats)
