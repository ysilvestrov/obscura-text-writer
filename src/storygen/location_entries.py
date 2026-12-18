"""LOCATION-ENTRIES: the stable setting of a place (aspect + text + availability + origin) on a location card."""
import re
import unicodedata
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Literal

from pydantic import Field, model_validator

from .domain import DomainModel
from .locations import canonical

if TYPE_CHECKING:
    from .storage.locations import StoryLocation

ASPECTS = ('layout','floor','walls','ceiling','windows','doors','furniture','appliances','lighting','finish',
           'smell_sound','general')
SINGLE_ASPECTS = frozenset({'floor','walls','ceiling'})
ASPECT_LABELS = {
    'uk':dict(zip(ASPECTS,('планування','покриття підлоги','стіни','стеля','вікна','двері','меблі','техніка',
                           'освітлення','оздоблення','запах і звук','загальне'))),
    'en':dict(zip(ASPECTS,('layout','floor covering','walls','ceiling','windows','doors','furniture','appliances',
                           'lighting','finish','smell and sound','general'))),
}
ENTRY_TEXT_LIMIT = 300
GENERAL_TEXT_LIMIT = 2000
ENTRIES_PER_CARD = 200
SOURCES_PER_ENTRY = 20


class EntrySource(DomainModel):
    scene_id: str
    quote: str


class LocationEntry(DomainModel):
    id: str = Field(min_length=1)
    aspect: Literal[*ASPECTS]
    text: str = Field(min_length=1)
    availability: Literal['timeless','from_scene']
    available_from_scene_id: str | None = None
    origin: Literal['imported','author','model','memory']
    sources: list[EntrySource] = Field(default_factory=list,max_length=SOURCES_PER_ENTRY,exclude_if=lambda value: not value)

    @model_validator(mode='after')
    def valid_entry(self):
        if not self.id.strip() or not self.text.strip():raise ValueError('Порожня відомість місця')
        limit=GENERAL_TEXT_LIMIT if self.aspect=='general' else ENTRY_TEXT_LIMIT
        if len(self.text)>limit:raise ValueError(f'Відомість місця довша за {limit} знаків')
        if (self.availability=='from_scene')!=bool(self.available_from_scene_id):
            raise ValueError('Оберіть першу сцену лише для from_scene')
        if self.origin in ('model','memory') and not self.sources:
            raise ValueError('Відомість моделі чи пам’яті потребує джерела')
        return self


class LocationConflict(DomainModel):
    id: str = Field(min_length=1)
    aspect: Literal['floor','walls','ceiling']
    entry_id: str = Field(min_length=1)
    text: str
    quote: str
    scene_id: str | None = None
    origin: Literal['imported','model','memory']
    status: Literal['open','kept'] = 'open'


def norm(text: str) -> str:
    text=unicodedata.normalize('NFC',text or '')
    text=re.sub(r'[‐-―−-]','-',text);text=re.sub(r"[’ʼ'`]","'",text);text=re.sub(r'[«»„“”"*_#]','',text)
    return re.sub(r'\s+',' ',text).strip().strip(' .…').lower()


def anchor_position(entry: LocationEntry, positions: Mapping[str,int]) -> int | None:
    """-1 for a timeless entry; the position of the anchor scene; None when it is not among the active scenes."""
    if entry.availability=='timeless':return -1
    return positions.get(entry.available_from_scene_id)


def current_entries(cards: Mapping[str,'StoryLocation'], card_ids: Sequence[str], positions: Mapping[str,int],
                    position: int) -> dict[str,list[LocationEntry]]:
    """Entries available to a scene at `position` for each canonical card (its own and those of cards merged into it).
    A single-valued aspect keeps one entry: the latest anchor; on a merge disagreement the target's own, else the earliest."""
    merged={c.id:c.merged_into for c in cards.values()}
    result={}
    for cid in card_ids:
        group=[cid]+sorted(i for i in cards if i!=cid and canonical(merged,i)==cid)
        found=[]   # (aspect index, anchor, entry id, entry, card id)
        for gid in group:
            card=cards.get(gid)
            for entry in (card.entries if card else ()):
                anchor=anchor_position(entry,positions)
                if anchor is not None and anchor<=position:
                    found.append((ASPECTS.index(entry.aspect),anchor,entry.id,entry,gid))
        found.sort(key=lambda f:f[:3])
        kept=[f for f in found if ASPECTS[f[0]] not in SINGLE_ASPECTS]
        for aspect in SINGLE_ASPECTS:
            items=[f for f in found if ASPECTS[f[0]]==aspect]
            if not items:continue
            latest_per_card=[[f for f in items if f[4]==gid][-1] for gid in group if any(f[4]==gid for f in items)]
            if len({norm(f[3].text) for f in latest_per_card})<=1:kept.append(items[-1])
            else:
                own=[f for f in items if f[4]==cid]
                kept.append(own[-1] if own else items[0])
        kept.sort(key=lambda f:f[:3])
        result[cid]=[f[3] for f in kept]
    return result


def location_lines(rows: Sequence[tuple[str,list[LocationEntry]]], language: str, limit: int = 2000) -> list[str]:
    """"— path" lines with "  · label: text" entry lines under them. Only the entry texts count towards `limit`
    (not the headers, labels or prefixes); an entry whose text does not fit in what is left is skipped, later entries
    that fit are still shown, and all skipped ones are summed up in one closing line."""
    labels=ASPECT_LABELS['en' if language=='en' else 'uk']
    lines=[];used=0;omitted=0
    for path,entries in rows:
        lines.append(f'— {path}')
        for entry in entries:
            if used+len(entry.text)>limit:omitted+=1;continue
            used+=len(entry.text);lines.append(f'  · {labels[entry.aspect]}: {entry.text}')
    if omitted:
        from .generation.context_labels import label
        lines.append(label('location_entries_more','en' if language=='en' else 'uk',count=omitted))
    return lines
