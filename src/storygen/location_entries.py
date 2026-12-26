"""LOCATION-ENTRIES: the stable setting of a place (aspect + text + availability + origin) on a location card."""
import re
import secrets
import unicodedata
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Literal, NamedTuple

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
    at: str | None = Field(default=None,exclude_if=lambda value: value is None)   # when the file was imported; None: not known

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
    # Marks (`place_compare.pair_mark`) of the older texts the model has compared this one with.
    compared: list[str] = Field(default_factory=list,exclude_if=lambda value: not value)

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
    # Marks (`place_compare.pair_mark`) of the older texts the model has compared this one with.
    compared: list[str] = Field(default_factory=list,exclude_if=lambda value: not value)


class Contradiction(DomainModel):
    """Two entries of one aspect that cannot both be true of the place, and what the author decided about them. It lies
    on the card of one of the two; which one is older is worked out on reading (`standing`), so moving a scene does not
    spoil it. `open`: nobody decided yet; `chosen`: only `chosen_id` is true, in the whole book; `since`: the older one
    until the newer one starts; `both`: no contradiction; `merged`: the author's text `merged_id` stands for the two."""
    id: str = Field(min_length=1)
    aspect: Literal[*(aspect for aspect in ASPECTS if aspect!='general')]
    entry_ids: list[str] = Field(min_length=2,max_length=2)
    by: Literal['model','author']
    reason: str = Field(default='',exclude_if=lambda value: not value)
    decision: Literal['open','chosen','since','both','merged'] = 'open'
    chosen_id: str | None = Field(default=None,exclude_if=lambda value: value is None)
    # Stays after the choice is opened again, so the author's text is offered once more; hidden unless `merged`.
    merged_id: str | None = Field(default=None,exclude_if=lambda value: value is None)

    @model_validator(mode='after')
    def valid_contradiction(self):
        if len(set(self.entry_ids))!=2 or self.merged_id in self.entry_ids:raise ValueError('Суперечність — це дві різні відомості')
        if (self.decision=='chosen')!=bool(self.chosen_id) or (self.chosen_id and self.chosen_id not in self.entry_ids):
            raise ValueError('Обрана відомість — одна з двох')
        if self.decision=='merged' and not self.merged_id:raise ValueError('Злита відомість потрібна')
        if self.decision=='both' and self.aspect in SINGLE_ASPECTS:raise ValueError('Цей аспект має один чинний текст')
        return self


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


def from_prose(entry: LocationEntry, positions: Mapping[str,int]) -> bool:
    """A scene's prose says the entry: the stage or the pass gave it, and one of those scenes is active."""
    return entry.origin in ('memory','model') and any(s.kind=='prose' and s.scene_id in positions for s in entry.sources)


class Standing(NamedTuple):
    """What the contradictions of a merge group make of its entries. Empty for a group without them, and then an entry
    holds from its own anchor."""
    start: dict[str,int]                 # entry id -> the position it holds from, when a decision moved it
    gone: dict[str,str]                  # entries out of the whole book: why ('chosen', 'merged', 'undone')
    until: dict[str,int]                 # entry id -> the position from which another one took its place
    after: dict[str,str]                 # the same entry -> the one that took it
    held: set[str]                       # newer entries of a single aspect that wait for the author
    pairs: dict[str,tuple[str,str]]      # contradiction id -> (older, newer), when both entries are here and may hold
    records: dict[str,Contradiction]     # every contradiction of the group that has an entry here
    older: set[str]                      # the older ones of the shown `open` and `since` contradictions


NOTHING_STANDS = Standing({},{},{},{},set(),{},{},set())


def standing(cards: Mapping[str,'StoryLocation'], card_id: str, positions: Mapping[str,int]) -> Standing:
    """The contradictions on the cards of the group of the canonical `card_id` (design «Суперечності», §3). One whose
    entries are on cards of different groups (after a split), or are of another aspect now, says nothing.
    Step 1, for the whole book: the entry not chosen, both of a merged text and a merged text that was undone are gone.
    A chosen or merged entry holds from the earliest start among itself and everything it took out, also through others
    (an anchor in the trash does not count). A chosen entry that is in force nowhere, its own scene in the trash, takes
    nothing out until the scene is back, and a merged text is undone while one of its two is in another group. Step 2: `since` and an `open` one of an imported entry the
    author has not chosen with a newer one of the prose end the older entry where the newer one starts; any other `open` one leaves both, and of a single aspect
    only the older while it is in force. Choices that form a circle (each made on cards merged at another time) take
    nothing out. The same text on another card of the group shares what a decision does to an entry (`twins`)."""
    group=[cards[gid] for gid in merge_group(cards,card_id) if gid in cards]
    records=[c for card in group for c in card.contradictions]
    if not records:return NOTHING_STANDS
    entries={e.id:e for card in group for e in card.entries}
    here=lambda id,record:id in entries and entries[id].aspect==record.aspect
    elsewhere={e.id for card in cards.values() for e in card.entries}-entries.keys()
    start={id:anchor_position(e,positions) for id,e in entries.items()}
    live=[];undone={};taken=[]   # taken: (winner, loser, why)
    for record in records:
        members=[id for id in record.entry_ids if here(id,record)]
        if record.merged_id is not None and here(record.merged_id,record):
            if record.decision!='merged' or elsewhere.intersection(record.entry_ids):undone[record.merged_id]='undone'
            else:taken+=[(record.merged_id,id,'merged') for id in members]
        if len(members)<2:continue
        live.append(record)
        if record.decision=='chosen':
            taken.append((record.chosen_id,next(id for id in members if id!=record.chosen_id),'chosen'))
    taken=_effective(taken,undone,start)
    winners={winner for winner,_,_ in taken}
    holder={e.id:card.id for card in group for e in card.entries}
    def twins(id):
        entry=entries[id]
        return [e.id for e in entries.values() if holder[e.id]!=holder[id] and e.aspect==entry.aspect
                and norm(e.text)==norm(entry.text) and e.id not in winners]
    gone=dict(undone);took={}   # took: entry id -> the entries it took out
    for winner,loser,why in taken:
        for id in (loser,*twins(loser)):
            took.setdefault(winner,[]).append(id);gone.setdefault(id,why)
    held_from=dict(start)
    for id in took:
        reached=[];queue=[id]
        for at in queue:
            if at in reached:continue
            reached.append(at);queue+=took.get(at,())
        held_from[id]=min((start[at] for at in reached if start[at] is not None),default=None)
    until={};after={};waits=[];pairs={};first=set()
    for record in live:
        if any(id in gone or held_from[id] is None for id in record.entry_ids):continue
        older,newer=sorted(record.entry_ids,key=lambda id:(held_from[id],from_prose(entries[id],positions),id))
        pairs[record.id]=(older,newer);at=held_from[newer]
        before=[id for id in (older,*twins(older)) if id==older or (held_from[id] is not None and held_from[id]<at)]
        if record.decision in ('open','since'):first.update(before)
        yields=record.decision=='open' and from_prose(entries[newer],positions)
        # Until the author decides, only a text of a file or of an earlier book gives way: not one the author chose, and
        # not the same text the author wrote, or another scene says, on a merged card.
        given_way=[id for id in before if entries[id].origin=='imported'] if yields and older not in winners else []
        if record.aspect in SINGLE_ASPECTS and len(given_way)<len(before):given_way=[]
        ended=before if record.decision=='since' else given_way if older in given_way else []
        if ended:
            for id in ended:
                if at<until.get(id,at+1):until[id]=at;after[id]=newer
        elif record.decision=='open' and record.aspect in SINGLE_ASPECTS:waits.append((older,newer))
    held={id for older,newer in waits if until.get(older,held_from[newer]+1)>held_from[newer] for id in (newer,*twins(newer))}
    return Standing({id:at for id,at in held_from.items() if at is not None and at!=start[id]},gone,until,after,held,pairs,
                    {record.id:record for record in records},first)


def _effective(taken: list[tuple[str,str,str]], undone: Mapping[str,str], start: Mapping[str,int | None]) -> list[tuple[str,str,str]]:
    """The (winner, loser, why) that hold: without a chosen winner in force nowhere (its scene in the trash, and nothing
    took it out), then without those of a circle, where no loser has an entry above it that stays."""
    while True:
        lost={loser for _,loser,_ in taken}
        silent=[t for t in taken if t[2]=='chosen' and start[t[0]] is None and t[0] not in undone and t[0] not in lost]
        if not silent:break
        taken=[t for t in taken if t not in silent]
    settled=set();reach={winner for winner,_,_ in taken if winner not in lost}
    while reach:
        reach={loser for winner,loser,_ in taken if winner in reach}-settled;settled|=reach
    return [t for t in taken if t[1] in settled]


def holds_from(entry: LocationEntry, stands: Standing, positions: Mapping[str,int]) -> int | None:
    """`anchor_position`, or the earlier position a decision of the author gave the entry."""
    return stands.start.get(entry.id,anchor_position(entry,positions))


def available_from(entry: LocationEntry, stands: Standing, positions: Mapping[str,int]) -> tuple[str,str | None]:
    """(availability, scene id) the entry holds from: its own, or those a decision of the author gave it."""
    at=stands.start.get(entry.id)
    if at is None:return entry.availability,entry.available_from_scene_id
    return ('timeless',None) if at<0 else ('from_scene',next(id for id,position in positions.items() if position==at))


def decided_entries(stands: Standing) -> set[str]:
    """Entries whose text is not news when a scene says it: taken out by a decision, or already shown to the author in
    an open contradiction. After `since` the older text is news again: the place changed back."""
    return set(stands.gone)|{id for key,pair in stands.pairs.items() if stands.records[key].decision=='open' for id in pair}


def without_records(cards: Sequence['StoryLocation'], gone: set[str]) -> set[str]:
    """Takes off (in place) the contradictions that cannot do without an entry of `gone`: a merged one stands while its
    text and one of the two are there, any other needs both. The hidden text of a merge that was undone goes with its
    contradiction. Returns `gone` with those texts; the caller removes the entries."""
    held={e.id for card in cards for e in card.entries}
    gone=set(gone);queue=list(gone)
    for id in queue:
        for card in cards:
            kept=[]
            for record in card.contradictions:
                if id not in (*record.entry_ids,record.merged_id):kept.append(record);continue
                merged=record.decision=='merged'
                if merged and id!=record.merged_id and any(i in held and i not in gone for i in record.entry_ids):
                    kept.append(record);continue
                if not merged and id==record.merged_id:
                    kept.append(record.model_copy(update={'merged_id':None}));continue
                if not merged and record.merged_id is not None and record.merged_id not in gone:
                    gone.add(record.merged_id);queue.append(record.merged_id)
            card.contradictions=kept
    return gone


def put_record(cards: Mapping[str,'StoryLocation'], record: Contradiction, **update) -> Contradiction:
    """Writes a changed record over the old one, on the card that holds it."""
    changed=Contradiction.model_validate({**record.model_dump(),**update})
    for card in cards.values():
        card.contradictions=[changed if held.id==record.id else held for held in card.contradictions]
    return changed


def pass_on(cards: Mapping[str,'StoryLocation'], positions: Mapping[str,int], id: str, going: set[str]):
    """Before the entry `id`, which a decision took out, leaves with the others of `going`: what is in force stays as it
    was (in place). The winner keeps the start it had and is the author's then, so no scene takes it away; what `id` had won
    over is the winner's; the same text on another card, out for the same reason, takes its place in the records instead."""
    if not any(id in record.entry_ids for card in cards.values() for record in card.contradictions):return
    holder=next(card.id for card in cards.values() if any(e.id==id for e in card.entries))
    target=canonical({card.id:card.merged_into for card in cards.values()},holder)
    stands=standing(cards,target,positions)
    if stands.gone.get(id) not in ('chosen','merged'):return
    entries={e.id:e for gid in merge_group(cards,target) for e in cards[gid].entries}
    records=list(stands.records.values())
    winners=[record.merged_id if record.decision=='merged' else record.chosen_id for record in records
             if id in record.entry_ids and record.decision in ('chosen','merged') and record.chosen_id!=id]
    winners=sorted((winner for winner in winners if winner in entries and winner not in going),
                   key=lambda winner:(winner in stands.gone,holds_from(entries[winner],stands,positions) is None))
    if not winners:return
    for winner in winners:_keep_start(cards,entries[winner],stands,positions)
    named={held for record in records for held in record.entry_ids}
    twin=next((e.id for e in entries.values() if e.id!=id and e.id not in going and e.id in stands.gone and e.id not in named
               and e.aspect==entries[id].aspect and norm(e.text)==norm(entries[id].text)),None)
    for record in records:
        if twin is not None and id in record.entry_ids:
            put_record(cards,record,entry_ids=[twin if held==id else held for held in record.entry_ids],
                       chosen_id=twin if record.chosen_id==id else record.chosen_id)
        elif twin is None and id in (record.chosen_id,record.merged_id) and record.decision!='open':
            _hand_over(cards,record,id,winners[0])


def _keep_start(cards: Mapping[str,'StoryLocation'], winner: LocationEntry, stands: Standing, positions: Mapping[str,int]):
    availability,scene_id=available_from(winner,stands,positions)
    if (availability,scene_id)==(winner.availability,winner.available_from_scene_id) and winner.origin not in ('model','memory'):return
    changed=winner.model_copy(update={'availability':availability,'available_from_scene_id':scene_id,'origin':'author'})
    for card in cards.values():card.entries=[changed if e.id==winner.id else e for e in card.entries]


def _hand_over(cards: Mapping[str,'StoryLocation'], record: Contradiction, id: str, winner: str):
    """What the leaving `id` had won over in `record` is lost to `winner` from now on, also in a pair asked about before."""
    for loser in record.entry_ids:
        if loser in (id,winner):continue
        known=next((held for card in cards.values() for held in card.contradictions if set(held.entry_ids)=={loser,winner}),None)
        if known is None:
            holder=next(card for card in cards.values() if any(held.id==record.id for held in card.contradictions))
            holder.contradictions=[*holder.contradictions,Contradiction(
                id='ct_'+secrets.token_hex(12),aspect=record.aspect,entry_ids=[winner,loser],by=record.by,
                decision='chosen',chosen_id=winner)]
        elif known.decision in ('open','since','both'):
            put_record(cards,known,decision='chosen',chosen_id=winner)


def counted_entries(cards: Mapping[str,'StoryLocation'], card_id: str, stands: Standing) -> dict[str,list[LocationEntry]]:
    """The entries of each card of the group that merged cards may disagree on: without those taken out, and without the
    older one of an open or `since` contradiction, which the author is asked about or has dated already; nor does the same
    text on another card count, also when a later scene says it: it is no second opinion about the place."""
    settled=set(stands.gone)|stands.older
    asked={(gid,e.aspect,norm(e.text)) for gid in merge_group(cards,card_id) if gid in cards for e in cards[gid].entries
           if e.id in stands.older}
    again=lambda gid,e:any(other!=gid and (aspect,text)==(e.aspect,norm(e.text)) for other,aspect,text in asked)
    return {gid:[e for e in cards[gid].entries if e.id not in settled and not again(gid,e)] for gid in merge_group(cards,card_id) if gid in cards}


def merge_disagreements(cards: Mapping[str,'StoryLocation'], card_id: str, positions: Mapping[str,int]) -> set[str]:
    """Single-valued aspects with a merge disagreement under the canonical card `card_id`: two cards of the merge group
    have entries of the aspect and the sets of their normalized texts are not all equal (identical histories do not
    disagree). An entry of another card of the group counts whatever its anchor (also one in the trash); an entry of
    the target itself counts only with an active anchor (`positions` are the active scenes; design §2, PR 3 amendment),
    so a target entry left in the trash does not hide a later entry of another card. Only `counted_entries` count."""
    texts={}   # aspect -> card id -> normalized texts
    stands=standing(cards,card_id,positions)
    for gid,entries in counted_entries(cards,card_id,stands).items():
        for entry in entries:
            if gid==card_id and holds_from(entry,stands,positions) is None:continue
            if entry.aspect in SINGLE_ASPECTS:texts.setdefault(entry.aspect,{}).setdefault(gid,set()).add(norm(entry.text))
    return {aspect for aspect,per_card in texts.items() if len(per_card)>1 and len({frozenset(v) for v in per_card.values()})>1}


def current_entries(cards: Mapping[str,'StoryLocation'], card_ids: Sequence[str], positions: Mapping[str,int],
                    position: int) -> dict[str,list[LocationEntry]]:
    """Entries available to a scene at `position` for each canonical card (its own and those of cards merged into it).
    A single-valued aspect keeps one entry: the available one with the latest anchor. While the aspect has a merge
    disagreement (`merge_disagreements`): when the target has its own entries of the aspect with an active anchor, only they count (the latest
    available one; none available yet means nothing); otherwise the group entry with the earliest anchor among all of
    them, shown only once it is available. Ties on an anchor go by entry id (arbitrary but stable); an entry whose anchor
    is in the trash is never picked. The contradictions of the group come first (`standing`): an entry they took out, ended
    or keep waiting is not looked at, and a chosen one holds from the start they gave it."""
    result={}
    for cid in card_ids:
        group=merge_group(cards,cid);split=merge_disagreements(cards,cid,positions);stands=standing(cards,cid,positions)
        every=[]   # (aspect index, anchor, entry id, entry, card id); anchors of trashed scenes are left out
        ended=lambda f:stands.until.get(f[2],position+1)<=position
        for gid in group:
            for entry in (cards[gid].entries if gid in cards else ()):
                if entry.id in stands.gone or entry.id in stands.held:continue
                anchor=holds_from(entry,stands,positions)
                if anchor is not None:every.append((ASPECTS.index(entry.aspect),anchor,entry.id,entry,gid))
        every.sort(key=lambda f:f[:3])
        found=[f for f in every if f[1]<=position]
        kept=[f for f in found if ASPECTS[f[0]] not in SINGLE_ASPECTS and not ended(f)]
        def now(f):   # the entry in force in place of `f`: what the author's decision or the prose put after it
            while f is not None and ended(f):f=next((x for x in every if x[2]==stands.after[f[2]]),None)
            return [] if f is None else [f]
        for aspect in SINGLE_ASPECTS:
            items=[f for f in found if ASPECTS[f[0]]==aspect]
            if aspect not in split:
                kept+=[f for f in items if not ended(f)][-1:]
                continue
            own_card=any(f[4]==cid and ASPECTS[f[0]]==aspect for f in every)
            if own_card:
                own=[f for f in items if f[4]==cid]
                if own:kept+=now(([f for f in own if not ended(f)] or own)[-1])
                continue
            earliest=next((f for f in every if ASPECTS[f[0]]==aspect),None)
            if earliest is not None and earliest[1]<=position:kept+=now(earliest)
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
