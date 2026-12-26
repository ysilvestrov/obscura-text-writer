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
    'uk':dict(zip(ASPECTS,('планування','покриття','стіни','стеля','вікна','двері','меблі','техніка',
                           'освітлення','оздоблення','запах і звук','загальне'))),
    'en':dict(zip(ASPECTS,('layout','floor or ground','walls','ceiling','windows','doors','furniture','appliances',
                           'lighting','finish','smell and sound','general'))),
}
# Labels files may still hold: the import reads them, nothing writes them.
OLD_ASPECT_LABELS = {'покриття підлоги':'floor','floor covering':'floor'}
ENTRY_TEXT_LIMIT = 300
GENERAL_TEXT_LIMIT = 2000
ENTRIES_PER_CARD = 200
SOURCES_PER_ENTRY = 20
CONFLICT_SOURCES = 20


class EntrySource(DomainModel):
    scene_id: str
    quote: str
    # Who gave the source (the stage `place_setting` — `memory`; accepted from the pass — `model`) and where its quote
    # is (the scene's prose or plan); the defaults are not written, so old payloads stay as they were.
    by: Literal['memory','model'] = Field(default='memory',exclude_if=lambda value: value=='memory')
    kind: Literal['prose','plan'] = Field(default='prose',exclude_if=lambda value: value=='prose')
    # The scene says only a part of the entry's text (`is_part`): such a source alone does not keep an entry.
    partial: bool = Field(default=False,exclude_if=lambda value: not value)


class EntryGiven(DomainModel):
    """Where a text that no scene of the book said came from: an earlier book of the series (the first one that had it)
    or an imported file."""
    kind: Literal['book','file']
    story_id: str | None = Field(default=None,exclude_if=lambda value: value is None)
    name: str | None = Field(default=None,exclude_if=lambda value: value is None)

    @model_validator(mode='after')
    def valid_given(self):
        if bool(self.story_id)!=(self.kind=='book') or bool(self.name)!=(self.kind=='file'):
            raise ValueError('Джерело відомості — книга або файл')
        return self


class LocationEntry(DomainModel):
    id: str = Field(min_length=1)
    aspect: Literal[*ASPECTS]
    text: str = Field(min_length=1)
    availability: Literal['timeless','from_scene']
    available_from_scene_id: str | None = None
    origin: Literal['imported','author','model','memory']
    sources: list[EntrySource] = Field(default_factory=list,max_length=SOURCES_PER_ENTRY,exclude_if=lambda value: not value)
    # None: written by the author, found in a scene, or copied before this field existed.
    given: EntryGiven | None = Field(default=None,exclude_if=lambda value: value is None)
    # The other books and files of a text joined from several («Accept both»), after `given`.
    given_also: list[EntryGiven] = Field(default_factory=list,max_length=SOURCES_PER_ENTRY,exclude_if=lambda value: not value)

    @model_validator(mode='after')
    def valid_entry(self):
        if not self.id.strip() or not self.text.strip():raise ValueError('Порожня відомість місця')
        limit=GENERAL_TEXT_LIMIT if self.aspect=='general' else ENTRY_TEXT_LIMIT
        if len(self.text)>limit:raise ValueError(f'Відомість місця довша за {limit} знаків')
        if (self.availability=='from_scene')!=bool(self.available_from_scene_id):
            raise ValueError('Оберіть першу сцену лише для from_scene')
        if self.origin in ('model','memory') and not self.sources:
            raise ValueError('Відомість моделі чи пам’яті потребує джерела')
        if self.given and self.origin in ('model','memory'):raise ValueError('Книга чи файл — джерело лише імпорту й автора')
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
    # The other scenes that said the same text, after `scene_id` in book order. None: not known (a conflict written before
    # this field, from a file, or one more than CONFLICT_SOURCES scenes repeated).
    also: list[EntrySource] | None = Field(default=None,max_length=CONFLICT_SOURCES,exclude_if=lambda value: value is None)
    given: EntryGiven | None = Field(default=None,exclude_if=lambda value: value is None)   # as of an entry


def norm(text: str) -> str:
    text=unicodedata.normalize('NFC',text or '')
    text=re.sub(r'[‐-―−-]','-',text);text=re.sub(r"[’ʼ'`]","'",text);text=re.sub(r'[«»„“”"*_#]','',text)
    return re.sub(r'\s+',' ',text).strip().strip(' .…').lower()


# A text with one of these is never a part of another, nor has parts: «білі» does not repeat «не білі».
_NEGATIONS = frozenset({'не','ні','без','крім','окрім','not','no','without','except'})


def words(text: str) -> list[str]:
    return re.findall(r'\w+',norm(text))


# Words that only name an aspect: «вікна» as the setting of the windows tells nothing. The labels and their other forms;
# `general` names nothing in particular.
_ASPECT_WORDS = {
    'layout':'плани планувань plan','floor':'підлога підлоги покриття floors flooring','walls':'стіна wall',
    'ceiling':'стелі ceilings','windows':'вікно window','doors':'двері дверка door','furniture':'мебля меблювання furnishings',
    'appliances':'прилади appliance equipment','lighting':'світло лампи light lights','finish':'опорядження finishes finishing',
    'smell_sound':'запахи звуки та й smells sounds',
}


def says_nothing(aspect: str, text: str) -> bool:
    """Every word of the text only names the aspect itself («вікна» of the windows)."""
    if aspect not in _ASPECT_WORDS:return False
    names={w for text in (_ASPECT_WORDS[aspect],*(labels[aspect] for labels in ASPECT_LABELS.values())) for w in words(text)}
    return bool(words(text)) and names.issuperset(words(text))


def _spans(part: str, whole: str) -> list[range]:
    """Where the words of `part` stand in a row in `whole`; nothing for a text without words or with a negation."""
    a,b=words(part),words(whole)
    if not a or _NEGATIONS.intersection(a) or _NEGATIONS.intersection(b):return []
    return [range(n,n+len(a)) for n in range(len(b)-len(a)+1) if b[n:n+len(a)]==a]


def is_part(part: str, whole: str) -> bool:
    """The words of `part` stand in `whole` in a row and in the same order, and neither text has a negation."""
    return bool(_spans(part,whole))


def covers(parts: Sequence[str], whole: str) -> bool:
    """Every text is a part of `whole`, and together they hold all of its words."""
    spans=[_spans(part,whole) for part in parts]
    return bool(spans) and all(spans) and {n for found in spans for span in found for n in span}==set(range(len(words(whole))))


def anchor_position(entry: LocationEntry, positions: Mapping[str,int]) -> int | None:
    """-1 for a timeless entry; the position of the anchor scene; None when it is not among the active scenes."""
    if entry.availability=='timeless':return -1
    return positions.get(entry.available_from_scene_id)


def merge_group(cards: Mapping[str,'StoryLocation'], card_id: str) -> list[str]:
    """The canonical card first, then the cards merged into it (also through other merged cards), by id."""
    merged={c.id:c.merged_into for c in cards.values()}
    return [card_id]+sorted(i for i in cards if i!=card_id and canonical(merged,i)==card_id)


def merge_disagreements(cards: Mapping[str,'StoryLocation'], card_id: str, positions: Mapping[str,int]) -> set[str]:
    """Single-valued aspects with a merge disagreement under the canonical card `card_id`: two cards of the merge group
    have entries of the aspect and the sets of their normalized texts are not all equal (identical histories do not
    disagree). An entry of another card of the group counts whatever its anchor (also one in the trash); an entry of
    the target itself counts only with an active anchor (`positions` are the active scenes; design §2, PR 3 amendment),
    so a target entry left in the trash does not hide a later entry of another card."""
    texts={}   # aspect -> card id -> normalized texts
    for gid in merge_group(cards,card_id):
        for entry in (cards[gid].entries if gid in cards else ()):
            if gid==card_id and anchor_position(entry,positions) is None:continue
            if entry.aspect in SINGLE_ASPECTS:texts.setdefault(entry.aspect,{}).setdefault(gid,set()).add(norm(entry.text))
    return {aspect for aspect,per_card in texts.items() if len(per_card)>1 and len({frozenset(v) for v in per_card.values()})>1}


def current_entries(cards: Mapping[str,'StoryLocation'], card_ids: Sequence[str], positions: Mapping[str,int],
                    position: int) -> dict[str,list[LocationEntry]]:
    """Entries available to a scene at `position` for each canonical card (its own and those of cards merged into it).
    A single-valued aspect keeps one entry: the available one with the latest anchor. While the aspect has a merge
    disagreement (`merge_disagreements`): when the target has its own entries of the aspect with an active anchor, only they count (the latest
    available one; none available yet means nothing); otherwise the group entry with the earliest anchor among all of
    them, shown only once it is available. Ties on an anchor go by entry id (arbitrary but stable); an entry whose anchor
    is in the trash is never picked."""
    result={}
    for cid in card_ids:
        group=merge_group(cards,cid);split=merge_disagreements(cards,cid,positions)
        every=[]   # (aspect index, anchor, entry id, entry, card id); anchors of trashed scenes are left out
        for gid in group:
            for entry in (cards[gid].entries if gid in cards else ()):
                anchor=anchor_position(entry,positions)
                if anchor is not None:every.append((ASPECTS.index(entry.aspect),anchor,entry.id,entry,gid))
        every.sort(key=lambda f:f[:3])
        found=[f for f in every if f[1]<=position]
        kept=[f for f in found if ASPECTS[f[0]] not in SINGLE_ASPECTS]
        for aspect in SINGLE_ASPECTS:
            items=[f for f in found if ASPECTS[f[0]]==aspect]
            if aspect not in split:
                if items:kept.append(items[-1])
                continue
            own_card=any(e.aspect==aspect and anchor_position(e,positions) is not None
                         for e in (cards[cid].entries if cid in cards else ()))
            if own_card:
                own=[f for f in items if f[4]==cid]
                if own:kept.append(own[-1])
                continue
            earliest=next((f for f in every if ASPECTS[f[0]]==aspect),None)
            if earliest is not None and earliest[1]<=position:kept.append(earliest)
        kept.sort(key=lambda f:f[:3])
        result[cid]=[f[3] for f in kept]
    return result


def kept_rows(rows: Sequence[tuple[str,list[LocationEntry]]], limit: int = 2000) -> list[tuple[str,list[LocationEntry]]]:
    """The entries shown under `limit`, as the same (path, entries) rows (a row whose entries were all removed keeps
    its path with an empty list). Only the entry texts count towards `limit` (not the headers, labels or prefixes).
    Over the limit entries are removed one by one until the rest fits, in the order: `general` of ancestor rows,
    `general` of own rows, other entries of ancestor rows, non-single-valued entries of own rows, single-valued
    entries of own rows; within a tier from the end of the display order. A row is an ancestor when the path of
    another shown row starts with its path and " / ". The prompt, the snapshot selector, the dependent scenes and MCP
    all read this one set."""
    paths=[path for path,_ in rows]
    ancestor=[any(other.startswith(path+' / ') for other in paths) for path in paths]
    def tier(r,entry):
        if ancestor[r]:return 1 if entry.aspect=='general' else 3
        if entry.aspect=='general':return 2
        return 5 if entry.aspect in SINGLE_ASPECTS else 4
    shown=[(r,k) for r,(_,entries) in enumerate(rows) for k in range(len(entries))]   # display order
    used=sum(len(rows[r][1][k].text) for r,k in shown)
    removed=set()
    while used>limit:
        _,(r,k)=max(((i,x) for i,x in enumerate(shown) if x not in removed),
                    key=lambda p:(-tier(p[1][0],rows[p[1][0]][1][p[1][1]]),p[0]))
        removed.add((r,k));used-=len(rows[r][1][k].text)
    return [(path,[entry for k,entry in enumerate(entries) if (r,k) not in removed]) for r,(path,entries) in enumerate(rows)]


def location_lines(rows: Sequence[tuple[str,list[LocationEntry]]], language: str, limit: int = 2000) -> list[str]:
    """"— path" lines with "  · label: text" entry lines of `kept_rows` under them, in the usual order; the entries
    removed by the limit are summed up in one closing line."""
    labels=ASPECT_LABELS['en' if language=='en' else 'uk']
    kept=kept_rows(rows,limit)
    lines=[]
    for path,entries in kept:
        lines.append(f'— {path}')
        lines+=[f'  · {labels[entry.aspect]}: {entry.text}' for entry in entries]
    removed=sum(len(entries) for _,entries in rows)-sum(len(entries) for _,entries in kept)
    if removed:
        from .generation.context_labels import label
        lines.append(label('location_entries_more','en' if language=='en' else 'uk',count=removed))
    return lines
