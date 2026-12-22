"""LOCATION-ENTRIES (import): the `locations.md` file and the merge of its entries into location cards (no IO)."""
import secrets
from collections.abc import Mapping
from typing import TYPE_CHECKING, NamedTuple

from .location_entries import (ASPECT_LABELS, ASPECTS, ENTRIES_PER_CARD, ENTRY_TEXT_LIMIT, GENERAL_TEXT_LIMIT,
                               OLD_ASPECT_LABELS, SINGLE_ASPECTS, LocationConflict, LocationEntry, merge_group, norm)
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


def merge_places(cards: Mapping[str,'StoryLocation'], story_id: str, markdown: str) -> ImportMerge:
    """The import rules of `markdown` (parsed by `parse_locations`; a conflict quotes its file line) over the cards as
    they are: entries go to the canonical card of each path (a card not created yet is its own canonical card). The
    checks below look at the whole merge group (`merge_group`: the canonical card and the cards merged into it). A
    repeat (same aspect and `norm(text)` among the group's entries, also ones added from this file) is skipped. A
    single-valued aspect the group already has with another text gives an imported conflict on the last entry of that
    aspect of the canonical card (when it has none, the last one in group order), kept on the card that holds it, unless a card of the group has a conflict of that
    aspect and text already (open or kept). A card that would hold more than ENTRIES_PER_CARD entries of its own
    refuses the whole file."""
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
        ids=merge_group(cards,card_id);group=[cards[gid] for gid in ids if gid in cards]
        existing=[(e,c.id) for c in group for e in c.entries]   # (entry, id of the card that holds it)
        added=entries.setdefault(card_id,[])
        for aspect,text,number in place.items:
            same=[(e,holder) for e,holder in existing+[(e,card_id) for e in added] if e.aspect==aspect]
            if any(norm(e.text)==norm(text) for e,_ in same):repeats+=1;continue
            if aspect in SINGLE_ASPECTS and same:
                known=[c for g in group for c in g.conflicts]+[c for gid in ids for c in conflicts.get(gid,())]
                if any(c.aspect==aspect and norm(c.text)==norm(text) for c in known):repeats+=1;continue
                own=[x for x in same if x[1]==card_id]   # the target's own entry is the one a scene sees
                last,holder=(own or same)[-1]
                conflicts.setdefault(holder,[]).append(LocationConflict(
                    id='lc_'+secrets.token_hex(12),aspect=aspect,entry_id=last.id,text=text,
                    quote=lines[number-1].strip(),origin='imported'))
                continue
            added.append(LocationEntry(id='le_'+secrets.token_hex(12),aspect=aspect,text=text,availability='timeless',
                                       origin='imported'))
        if len(card.entries if card else ())+len(added)>ENTRIES_PER_CARD:
            raise LocationImportError(f'Картка «{card.path if card else place.path}»: понад {ENTRIES_PER_CARD} відомостей; '
                                      'файл не застосовано')
    entries={k:v for k,v in entries.items() if v};conflicts={k:v for k,v in conflicts.items() if v}
    return ImportMerge(entries,conflicts,new_cards,sum(map(len,entries.values())),sum(map(len,conflicts.values())),repeats)
