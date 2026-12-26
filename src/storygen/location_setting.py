"""LOCATION-ENTRIES (stage `place_setting`): the model's answer about the stable setting of a scene's places and the
pure rule that applies it to location cards (design §4.2; no IO)."""
from collections.abc import Callable, Mapping, Sequence
from typing import TYPE_CHECKING, NamedTuple

from pydantic import Field, ValidationError

from .domain import DomainModel
from .location_entries import (ASPECTS, CONFLICT_SOURCES, ENTRIES_PER_CARD, ENTRY_TEXT_LIMIT, SINGLE_ASPECTS, SOURCES_PER_ENTRY,
                               EntrySource, LocationConflict, LocationEntry, anchor_position, covers, current_entries, decided_entries,
                               holds_from, is_part, merge_group, norm, pass_on, Standing, standing, without_records, words)
from .locations import canonical

if TYPE_CHECKING:
    from .storage.locations import StoryLocation

SETTING_ENTRIES_LIMIT = 30
SETTING_ASPECTS = tuple(aspect for aspect in ASPECTS if aspect!='general')
SETTING_SCHEMA = 'Відповідь етапу обстановки не відповідає схемі'


class SettingItem(DomainModel):
    # Plain strings: an unknown place or aspect, or a text over the limit, drops one item in `apply_setting` rather
    # than the whole answer.
    place: str
    aspect: str
    text: str
    quote: str
    same_as: str | None = None


class PlaceItem(SettingItem):
    """An item of the pass's answer (design §5): the scene it is about and where its quote is."""
    # Plain strings, as in SettingItem: a source other than 'prose'/'plan' drops the item, not the whole answer.
    scene: str
    source: str = 'prose'


class SettingResponse(DomainModel):
    entries: list[SettingItem] = Field(max_length=SETTING_ENTRIES_LIMIT)


def parse_setting(text: str) -> SettingResponse:
    """The answer as JSON (one model-only code fence is unwrapped, as in the sibling stages)."""
    from .model_json import unwrap_model_json
    try:return SettingResponse.model_validate_json(unwrap_model_json(text))
    except ValidationError as error:raise ValueError(SETTING_SCHEMA) from error


class SettingOutcome(NamedTuple):
    cards: list['StoryLocation']   # every card, in the order given; unchanged cards compare equal to the input
    added: int                     # items written to entries: new ones and those joined to a new one
    repeats: int
    conflicts: int
    dropped: int
    over_cap: int
    # Scenes (not this one) whose open conflicts went with an entry the rerun purged: their stage must run again.
    reopened_scene_ids: list[str] = []
    # New entry ids in item order; the conflicts the items raised (a conflict raised again keeps its id). Pass them
    # explicitly: the defaults are shared lists.
    added_ids: list[str] = []
    conflict_ids: list[str] = []


def _reanchor(entry: LocationEntry, positions: Mapping[str,int]):
    """The anchor of a from_scene entry with sources: the earliest active source scene; with none active, the first
    remaining source (the page shows it as a scene in the trash)."""
    if entry.availability!='from_scene' or not entry.sources:return
    active=[s.scene_id for s in entry.sources if s.scene_id in positions]
    entry.available_from_scene_id=min(active,key=positions.__getitem__) if active else entry.sources[0].scene_id


def _lead(conflict: LocationConflict, sources: Sequence[EntrySource], positions: Mapping[str,int]):
    """The scenes of the conflict (not empty) in book order: the earliest leads it, the others go to `also`."""
    first,*rest=sorted(sources,key=lambda s:positions.get(s.scene_id,len(positions)))
    conflict.scene_id=first.scene_id;conflict.quote=first.quote;conflict.origin=first.by;conflict.also=rest


def _told(conflict: LocationConflict) -> bool:
    """An open conflict scenes say: one from a file is said by the file, whatever scene it names."""
    return conflict.status=='open' and conflict.scene_id is not None and conflict.origin!='imported'


def _sources(conflict: LocationConflict) -> list[EntrySource]:
    return [EntrySource(scene_id=conflict.scene_id,quote=conflict.quote,by=conflict.origin),*(conflict.also or ())]


def conflict_sources(conflict: LocationConflict) -> list[EntrySource]:
    """The scenes that said the conflict's text, for the author's entry made of it; none for one from a file or book."""
    return [] if conflict.scene_id is None or conflict.origin=='imported' else _sources(conflict)[:SOURCES_PER_ENTRY]


def _confirm(conflict: LocationConflict, source: EntrySource, positions: Mapping[str,int]):
    """One more scene says the text of an open conflict; over CONFLICT_SOURCES its scenes are no longer known."""
    if not _told(conflict) or conflict.also is None:return
    known=_sources(conflict)
    if any(s.scene_id==source.scene_id for s in known):return
    if len(conflict.also)>=CONFLICT_SOURCES:conflict.also=None
    else:_lead(conflict,[*known,source],positions)


def _without(conflict: LocationConflict, gone: Callable[[EntrySource],bool], positions: Mapping[str,int]) -> bool:
    """Takes the scenes `gone` off an open conflict and puts the rest in book order; False when no scene is left
    (the conflict is as it was then)."""
    sources=_sources(conflict);left=[s for s in sources if not gone(s)]
    if left and conflict.also:_lead(conflict,left,positions)   # also when none went: the scenes may have been reordered
    return bool(left)


class _Retraction(NamedTuple):
    cards: list['StoryLocation']
    emptied: set[str]           # entries left without a full source: in place, hidden until the apply revives them
    withdrawn: set[str]         # this scene's open stage conflicts: in place, hidden until the apply raises them again
    slots: dict[str,int]        # entry id -> index of this scene's removed source on an entry that has others


def _chosen(cards: Sequence['StoryLocation']) -> set[str]:
    return {c.chosen_id for card in cards for c in card.contradictions if c.chosen_id}


def _dated(cards: Sequence['StoryLocation']) -> set[str]:
    """The entries of a `chosen` or `merged` contradiction: where the decision holds from rests on the start of each."""
    return {id for card in cards for c in card.contradictions if c.decision in ('chosen','merged') for id in c.entry_ids}


def _retract(cards: Sequence['StoryLocation'], scene_id: str, positions: Mapping[str,int],
             conflict_origins: Sequence[str] = ('memory',), decided: Sequence['StoryLocation'] | None = None) -> _Retraction:
    """Copies of the cards without this scene's sources given by the stage (`by='memory'`) on `model`/`memory` entries
    (the others re-anchored; a source accepted from the pass stays), with what
    `_purge` or the rerun's apply decides later: the entries left without a full source (`EntrySource.partial`) and this scene's open conflicts written
    by the stage (`origin='memory'`; an accepted pass conflict stays, unless `conflict_origins` names `model` too) stay in
    place, by id, and the index each removed source had. A conflict other scenes say too goes on with them. An entry the
    author chose in a contradiction (of the cards `decided`, `cards` by default) keeps its last full source, and both of a
    decided pair keep their start: the decision is the author's, whatever the scene says now."""
    decided=cards if decided is None else decided
    chosen,dated=_chosen(decided),_dated(decided)
    result=[];emptied=set();withdrawn=set();slots={}
    for card in cards:
        card=card.model_copy(deep=True)
        for entry in card.entries:
            index=next((n for n,s in enumerate(entry.sources) if s.scene_id==scene_id and s.by=='memory'),None)
            if entry.origin in ('model','memory') and index is not None and (entry.id not in chosen or any(
                    not s.partial for n,s in enumerate(entry.sources) if n!=index)):
                entry.sources=[s for s in entry.sources if s.scene_id!=scene_id or s.by!='memory']
                slots[entry.id]=index
                if all(s.partial for s in entry.sources):emptied.add(entry.id)
                elif entry.id not in dated:_reanchor(entry,positions)
        for c in card.conflicts:
            if _told(c) and not _without(
                    c,lambda s:s.scene_id==scene_id and s.by in conflict_origins,positions):withdrawn.add(c.id)
        result.append(card)
    return _Retraction(result,emptied,withdrawn,slots)


def _purge(cards: list['StoryLocation'], gone: set[str], withdrawn: set[str],
           positions: Mapping[str,int]) -> list['StoryLocation']:
    """Removes the entries `gone`, the conflicts `withdrawn` and every conflict or contradiction whose entry is gone
    (in place). A text the author chose over one of them holds as it did (`pass_on`)."""
    by_id={card.id:card for card in cards}
    for id in sorted(gone):pass_on(by_id,positions,id,gone)
    gone=without_records(cards,gone)
    for card in cards:
        card.entries=[e for e in card.entries if e.id not in gone]
        card.conflicts=[c for c in card.conflicts if c.entry_id not in gone and c.id not in withdrawn]
    return cards


def _reopened(cards: Sequence['StoryLocation'], gone: set[str], withdrawn: set[str], scene_id: str | None,
              watchers: Mapping[str,Sequence[str]]) -> list[str]:
    """The other scenes whose stage must run again: those that said a part of an entry that is `gone` and those whose open
    conflicts go with it (in card order), then the `watchers` (scene id -> its place ids) with a place in the merge group of a card holding a
    conflict that stays `withdrawn` and does not know its scenes (`also` is None) — such a scene may have repeated it."""
    lost=[s.scene_id for card in cards for sources in (
              *(e.sources for e in card.entries if e.id in gone),
              *(_sources(c) for c in card.conflicts if c.entry_id in gone and _told(c) and c.id not in withdrawn))
          for s in sources if s.scene_id!=scene_id]
    by_id={card.id:card for card in cards};merged={card.id:card.merged_into for card in cards}
    groups={gid for card in cards if any(c.id in withdrawn and c.also is None for c in card.conflicts)
            for gid in merge_group(by_id,canonical(merged,card.id))}
    watching=[id for id,places in watchers.items() if id!=scene_id and groups.intersection(places)]
    return list(dict.fromkeys([*lost,*watching]))


def retract_reopened(cards: Sequence['StoryLocation'], scene_id: str, positions: Mapping[str,int], *,
                     watchers: Mapping[str,Sequence[str]] | None = None) -> list[str]:
    """The scenes whose stage must run again after `retract_scene` (`_reopened`; not `scene_id` itself)."""
    retraction=_retract(cards,scene_id,positions)
    return _reopened(retraction.cards,retraction.emptied,retraction.withdrawn,scene_id,watchers or {})


def retract_scene(cards: Sequence['StoryLocation'], scene_id: str, positions: Mapping[str,int]) -> list['StoryLocation']:
    """Removes the traces of an earlier run of the stage for `scene_id`: its sources given by the stage (`by='memory'`)
    on `model`/`memory` entries (an entry left without sources goes, the others are re-anchored), its open conflicts
    written by the stage (`origin='memory'`), and every conflict whose entry went. Sources and conflicts accepted from
    the pass (`by='model'`, `origin='model'`), `author`/`imported` entries and kept conflicts of the scene stay. A card with nothing to retract comes back
    equal to the input. This is what the model is shown before a rerun (`rerun_setting` applies on the same view)."""
    retraction=_retract(cards,scene_id,positions)
    return _purge(retraction.cards,retraction.emptied,retraction.withdrawn,positions)


def leave_places(cards: Sequence['StoryLocation'], scene_id: str, positions: Mapping[str,int], kept: set[str], *,
                 watchers: Mapping[str,Sequence[str]]) -> tuple[list['StoryLocation'],list[str]]:
    """The scene no longer takes place on the cards whose canonical card is not in `kept`: there its sources given by the
    stage and its open conflicts, also those accepted from the pass, go as in `retract_scene`. Entries of the author and
    of a file, sources accepted from the pass and kept conflicts stay. Returns every card, in the order given, and the
    other scenes whose stage must run again (`_reopened`)."""
    merged={card.id:card.merged_into for card in cards}
    left=[card for card in cards if canonical(merged,card.id) not in kept]
    retraction=_retract(left,scene_id,positions,('memory','model'),cards)
    reopened=_reopened(retraction.cards,retraction.emptied,retraction.withdrawn,scene_id,watchers)
    changed={card.id:card for card in retraction.cards}   # a record of a split card may name an entry that goes
    return _purge([changed.get(card.id) or card.model_copy() for card in cards],retraction.emptied,retraction.withdrawn,positions),reopened


def live_conflicts(cards: Sequence['StoryLocation'], positions: Mapping[str,int], says: Callable[[str,str],bool], *,
                   watchers: Mapping[str,Sequence[str]]) -> tuple[list['StoryLocation'],list[str]]:
    """Copies of the cards whose open conflicts keep only the scenes that still say them (`says(scene id, quote)`); a
    conflict no scene says goes. A conflict from a file has no scene and stays, as does a kept one. Also the scenes
    whose stage must run again: those that may have repeated a gone conflict that does not know its scenes."""
    cards=[card.model_copy(deep=True) for card in cards]
    gone={c.id for card in cards for c in card.conflicts if _told(c)
          and not _without(c,lambda s:not says(s.scene_id,s.quote),positions)}
    silent={c.scene_id for card in cards for c in card.conflicts if c.id in gone}
    reopened=[id for id in _reopened(cards,set(),gone,None,watchers) if id not in silent]
    return _purge(cards,set(),gone,positions),reopened


def _kind(item: SettingItem) -> str:
    """Where the item's quote is: the pass's `source`; the stage's items quote the prose."""
    return getattr(item,'source','prose')


def _usable(item: SettingItem, places: Mapping[str,str], cards: Mapping[str,'StoryLocation'],
            texts: Mapping[str,str]) -> bool:
    text=item.text.strip();quote=norm(item.quote)
    return (places.get(item.place) in cards and item.aspect in SETTING_ASPECTS and bool(text)
            and len(text)<=ENTRY_TEXT_LIMIT and '\n' not in text and '\r' not in text and bool(quote)
            and _kind(item) in ('prose','plan') and quote in texts[_kind(item)])


def apply_setting(cards: Sequence['StoryLocation'], scene_id: str, positions: Mapping[str,int], prose: str,
                  places: Mapping[str,str], refs: Mapping[str,str], items: Sequence[SettingItem],
                  new_id: Callable[[str],str]) -> SettingOutcome:
    """Applies the model's items for the scene `scene_id` one by one (each sees what the earlier ones added).
    `places` maps `l<N>` to a card id (its canonical card takes new entries), `refs` maps `e<N>` to an entry id.
    Dropped: unknown place, aspect outside SETTING_ASPECTS, empty text, a text over ENTRY_TEXT_LIMIT or with a line
    break, a quote that is empty or not a substring of the prose after `norm`.
    Repeat, for any aspect: an entry of the place's merge group with the item's aspect and `norm(text)` that is current
    for the scene (`current_entries`) or is a `model`/`memory` entry anchored later than the scene — for a single
    aspect only the nearest later entry the scenes read (see below), for the other aspects any; for a non-single
    aspect also one `same_as` names in the group with the item's aspect. A same-text entry anchored earlier but
    superseded at the scene, or an `author`/`imported` one anchored later, is not a repeat. A repeat adds the scene as a
    source of a `model`/`memory` entry (at most SOURCES_PER_ENTRY, one per scene) and re-anchors it on the earliest
    source.
    Otherwise, a single-valued aspect looks at the entry current for the scene (`current_entries` over the merge group)
    and, with none, at the nearest later entry the scenes read (`current_entries` at the next anchor of the aspect):
    a current one, or a later `model`/`memory` one (no renovation is recorded; owner 2026-12-19), with another text gets
    an open conflict on the card holding it, whatever `same_as` says, unless the group has a conflict of the aspect and
    text already (open or kept; counted as a repeat); otherwise (none, or the nearest later one is `author`/`imported`,
    an explicit start) — add. Other aspects: add.
    Two more rules of a single aspect, for the stage only. A text that is a part of the entry it is compared with
    (`is_part`) is a repeat whose source is `partial` when it is shorter. A text compared with an entry this very answer
    has added is joined to it («A; B», up to ENTRY_TEXT_LIMIT; over it — a conflict): two areas of one place. A text the
    group already has a conflict on is neither: the author has decided or will. Items of the answer that together give the
    whole text of an entry (`_whole`) are one full source of it.
    A text of `decided_entries` (taken out by the author's decision or shown in an open contradiction) is a repeat, for
    any aspect.
    A text the author refused (`declined` of a card of the group) that no entry repeats is a repeat without a source.
    A canonical card with ENTRIES_PER_CARD entries takes no new one: the item counts in `over_cap`."""
    return _apply(_Retraction(list(cards),set(),set(),{}),scene_id,positions,{'prose':prose,'plan':''},places,refs,items,
                  new_id,{},'memory')


def propose_setting(cards: Sequence['StoryLocation'], scene_id: str, positions: Mapping[str,int],
                    texts: Mapping[str,str], places: Mapping[str,str], refs: Mapping[str,str],
                    items: Sequence[PlaceItem], new_id: Callable[[str],str]) -> SettingOutcome:
    """`apply_setting` for the pass's items of the scene `scene_id` (design §5), with the origin `model`: `texts` is
    `{'prose': …, 'plan': …}` (an empty string for a missing one) and an item's quote is looked for in the text of its
    `source` (any other `source` drops the item); a new entry and a repeat write the source `by='model'`,
    `kind=item.source`, and a repeat on an entry that already has a stage source of this scene (`by='memory'`) replaces
    it in place; a conflict has `origin='model'`."""
    return _apply(_Retraction(list(cards),set(),set(),{}),scene_id,positions,texts,places,refs,items,new_id,{},'model')


def rerun_setting(cards: Sequence['StoryLocation'], scene_id: str, positions: Mapping[str,int], prose: str,
                  places: Mapping[str,str], refs: Mapping[str,str], items: Sequence[SettingItem],
                  new_id: Callable[[str],str], *, watchers: Mapping[str,Sequence[str]] | None = None) -> SettingOutcome:
    """`apply_setting` after an earlier run of the stage for `scene_id` (design §4.2 «Повторний запуск»): this scene's
    sources and open conflicts written by the stage (`by='memory'`, `origin='memory'`; those accepted from the pass
    stay) are retracted first, the items are applied, and only then does an entry still without
    sources go, with every conflict on it, and an open conflict of this scene not raised again. While the items are
    applied, an entry the retraction left without sources and a withdrawn conflict are not seen by the rule (not current,
    not matched, not known), so the decisions equal those on `retract_scene`'s cards, except that such an entry still
    counts towards the cap until it is purged (a revival never takes a card over ENTRIES_PER_CARD); and
    an item with the aspect and `norm(text)` of such an entry of the group, and no visible repeat, is a repeat of that
    entry (before the current entry of a single aspect is looked at): it takes the source back and keeps its id, its
    place on the card and its conflicts; where the rule would raise a conflict with the aspect, `norm(text)` and entry
    of a withdrawn one, that conflict comes back with its id and place; and a source this scene had on an entry that
    kept others goes back to its index. An identical answer therefore leaves the cards equal to the input when they
    give the same decisions as when it was first applied (a superseded entry is not a repeat). Without an earlier run
    it equals `apply_setting`. `reopened_scene_ids`: the other scenes whose stage must run again — those whose open
    conflicts went with a purged entry (in card and conflict order), then the `watchers` (scene id -> place ids; the
    caller passes the active scenes with a key) with a place in the merge group of a withdrawn conflict of this scene
    that was not raised again (they may have repeated it). A conflict raised again reopens nothing."""
    return _apply(_retract(cards,scene_id,positions),scene_id,positions,{'prose':prose,'plan':''},places,refs,items,new_id,
                  watchers or {},'memory')


def _repeatable(entry: LocationEntry, now: set[str], stands: Standing, positions: Mapping[str,int], position: int,
                nearest: LocationEntry | None) -> bool:
    """A same-text entry the item repeats: one current for the scene, or a `model`/`memory` entry anchored later —
    for a single aspect only the nearest later one the scenes read (`nearest`)."""
    if entry.id in now:return True
    if entry.aspect in SINGLE_ASPECTS and (nearest is None or entry.id!=nearest.id):return False
    anchor=holds_from(entry,stands,positions)
    return entry.origin in ('model','memory') and anchor is not None and anchor>position


def _reading(view: Mapping[str,'StoryLocation'], card_id: str, aspect: str, positions: Mapping[str,int],
             position: int) -> tuple[LocationEntry | None, LocationEntry | None]:
    """(current, nearest) of a single aspect: the entry current for the scene, and the nearest later entry of any
    origin the scenes read after it (`current_entries` at the next anchor positions, the first other entry)."""
    def at(p):
        return next((e for e in current_entries(view,[card_id],positions,p)[card_id] if e.aspect==aspect),None)
    current=at(position);stands=standing(view,card_id,positions)
    later=sorted({a for gid in merge_group(view,card_id) for e in view[gid].entries if e.aspect==aspect
                  for a in [holds_from(e,stands,positions)] if a is not None and a>position})
    nearest=next((e for e in map(at,later) if e is not None and (current is None or e.id!=current.id)),None)
    return current,nearest


def _against(current: LocationEntry | None, nearest: LocationEntry | None) -> LocationEntry | None:
    """The entry a different text of the single aspect conflicts with: the current one; with none, the nearest later
    one when it is `model`/`memory` — no renovation is recorded; a later `author`/`imported` one is an explicit start."""
    if current is not None:return current
    return nearest if nearest is not None and nearest.origin in ('model','memory') else None


def _add_source(entry: LocationEntry, source: EntrySource, slots: dict[str,int], positions: Mapping[str,int]):
    """One more scene says the entry (or a part of it); a full source takes the place of the scene's partial one."""
    if entry.origin not in ('model','memory'):return
    half=next((n for n,s in enumerate(entry.sources) if s.scene_id==source.scene_id and s.partial),None)
    if half is not None:
        if not source.partial:entry.sources[half]=source
    elif len(entry.sources)<SOURCES_PER_ENTRY and all(s.scene_id!=source.scene_id for s in entry.sources):
        entry.sources.insert(slots.pop(entry.id,len(entry.sources)),source)
        start=anchor_position(entry,positions)   # earlier than every source: a decided pair kept it (`_retract`)
        if start is None or start>min((positions[s.scene_id] for s in entry.sources if s.scene_id in positions),default=start):
            _reanchor(entry,positions)


def _whole(entry: LocationEntry, texts: Sequence[str], decided: Callable[[str],bool]) -> set[int]:
    """The indices of the items of one answer that together give the whole text of the entry, empty when they do not: its
    parts that hold all its words, or the texts joined as they were when nothing was there before them (the ones over
    ENTRY_TEXT_LIMIT were left out: they are conflicts)."""
    if covers(texts,entry.text):return set(range(len(texts)))
    result=texts[0];over=set()
    for n,text in enumerate(texts[1:],1):
        if norm(text)==norm(result) or decided(text) or is_part(text,result):continue
        if len(result)+2+len(text)<=ENTRY_TEXT_LIMIT:result+='; '+text
        else:over.add(n)
    return set(range(len(texts)))-over if norm(result)==norm(entry.text) else set()


def _apply(retraction: _Retraction, scene_id, positions, texts, places, refs, items, new_id, watchers,
           origin) -> SettingOutcome:
    state={card.id:card.model_copy(deep=True) for card in retraction.cards}
    pending=set(retraction.emptied);withdrawn=set(retraction.withdrawn);slots=dict(retraction.slots)
    merged={card.id:card.merged_into for card in state.values()}
    texts={kind:norm(text) for kind,text in texts.items()};position=positions[scene_id]
    added=repeats=conflicts=dropped=over_cap=0;added_ids=[];conflict_ids=[]
    together={}   # (canonical card, single aspect) -> the usable items of the stage on it, until the first is applied
    if origin=='memory':
        for n,item in enumerate(items):
            if item.aspect in SINGLE_ASPECTS and _usable(item,places,state,texts):
                together.setdefault((canonical(merged,places[item.place]),item.aspect),[]).append(n)
    settled=set()   # items that are a part of a whole already counted as this scene's full source
    for number,item in enumerate(items):
        if not _usable(item,places,state,texts):dropped+=1;continue
        source=EntrySource(scene_id=scene_id,quote=item.quote,by=origin,kind=_kind(item))
        text=item.text.strip();card_id=canonical(merged,places[item.place])
        view=state if not pending else {id:card.model_copy(update={'entries':[e for e in card.entries if e.id not in pending]})
                                        for id,card in state.items()}
        group=[(entry,gid) for gid in merge_group(view,card_id) for entry in view[gid].entries]
        now={e.id for e in current_entries(view,[card_id],positions,position)[card_id]}
        refused={pair for gid in merge_group(state,card_id) for pair in state[gid].declined}
        stands=standing(view,card_id,positions);known_ids=decided_entries(stands)
        known_texts={norm(e.text) for e,_ in group if e.id in known_ids and e.aspect==item.aspect}
        parts=together.pop((card_id,item.aspect),[])
        if len(parts)>1:
            said=[items[n].text.strip() for n in parts]
            decided=lambda t:(item.aspect,norm(t)) in refused or norm(t) in known_texts or any(
                c.aspect==item.aspect and norm(c.text)==norm(t) and c.id not in withdrawn
                for gid in merge_group(state,card_id) for c in state[gid].conflicts)
            seen=_against(*_reading(view,card_id,item.aspect,positions,position))
            hidden=[e for gid in merge_group(state,card_id) for e in state[gid].entries
                    if e.id in pending and e.aspect==item.aspect]
            whole,taken=next(((e,taken) for e in ([] if seen is None else [seen])+hidden+[
                                  e for e,_ in group if e.id in known_ids and e.aspect==item.aspect and e is not seen]
                              for taken in [_whole(e,said,decided)] if taken),(None,()))
            if whole is not None:
                pending.discard(whole.id);settled.update(parts[n] for n in taken)
                _add_source(whole,source,slots,positions)
                view=state if not pending else {id:card.model_copy(update={'entries':[e for e in card.entries if e.id not in pending]})
                                                for id,card in state.items()}
                group=[(entry,gid) for gid in merge_group(view,card_id) for entry in view[gid].entries]
                now={e.id for e in current_entries(view,[card_id],positions,position)[card_id]}
        target=refs.get(item.same_as) if item.same_as is not None and item.aspect not in SINGLE_ASPECTS else None
        reading=_reading(view,card_id,item.aspect,positions,position) if item.aspect in SINGLE_ASPECTS else (None,None)
        same=next((e for e,_ in group if e.id==target and e.aspect==item.aspect),None) or next(
            (e for e,_ in group if e.aspect==item.aspect and norm(e.text)==norm(text)
             and _repeatable(e,now,stands,positions,position,reading[1])),None) or next(
            (e for e,_ in group if e.id in known_ids and e.aspect==item.aspect and norm(e.text)==norm(text)),None)
        revived=next((e for gid in merge_group(state,card_id) for e in state[gid].entries
                      if e.id in pending and e.aspect==item.aspect and norm(e.text)==norm(text)),None)
        # Its own entry comes back rather than one a later scene gave (the older text again after a change).
        if same is not None and (revived is None or same.id in now or same.id==target):
            repeats+=1
            stage=next((n for n,s in enumerate(same.sources) if s.scene_id==scene_id and s.by=='memory'),None)
            if origin=='model' and same.origin in ('model','memory') and stage is not None:
                same.sources[stage]=source   # the pass takes over the stage's source of this scene (design §4.2)
            else:_add_source(same,source,slots,positions)
            continue
        if revived is not None:
            pending.discard(revived.id);repeats+=1
            _add_source(revived,source,slots,positions)
            continue
        if (item.aspect,norm(text)) in refused:repeats+=1;continue   # the author did not want it in the card
        if item.aspect in SINGLE_ASPECTS:
            current=_against(*reading)
            if current is not None:
                raised=[c for gid in merge_group(state,card_id) for c in state[gid].conflicts if c.entry_id not in pending]
                known=[c for c in raised if c.id not in withdrawn and c.aspect==item.aspect and norm(c.text)==norm(text)]
                if known:
                    repeats+=1
                    if origin=='memory':   # a repeat of the pass is not proposed, so nothing of it is written
                        for c in known:_confirm(c,source,positions)
                    continue
                if number in settled:repeats+=1;continue
                if origin=='memory' and is_part(text,current.text):
                    repeats+=1
                    shorter=len(words(text))<len(words(current.text))
                    _add_source(current,source.model_copy(update={'partial':shorter}),slots,positions)
                    continue
                if current.id in added_ids and origin=='memory' and len(current.text)+2+len(text)<=ENTRY_TEXT_LIMIT:
                    current.text+='; '+text;added+=1
                    continue
                again=next((c for c in raised if c.id in withdrawn and c.aspect==item.aspect and c.entry_id==current.id
                            and norm(c.text)==norm(text)),None)
                if again is not None:
                    withdrawn.discard(again.id);again.text=text;again.quote=item.quote;conflict_ids.append(again.id)
                else:
                    holder=next(gid for entry,gid in group if entry.id==current.id)
                    state[holder].conflicts.append(LocationConflict(
                        id=new_id('lc_'),aspect=item.aspect,entry_id=current.id,text=text,quote=item.quote,scene_id=scene_id,
                        origin=origin,status='open',also=[]))
                    conflict_ids.append(state[holder].conflicts[-1].id)
                conflicts+=1;continue
        if len(state[card_id].entries)>=ENTRIES_PER_CARD:over_cap+=1;continue   # emptied entries count until purged
        state[card_id].entries.append(LocationEntry(
            id=new_id('le_'),aspect=item.aspect,text=text,availability='from_scene',available_from_scene_id=scene_id,
            origin=origin,sources=[source]))
        added+=1;added_ids.append(state[card_id].entries[-1].id)
    reopened=_reopened(list(state.values()),pending,withdrawn,scene_id,watchers)
    return SettingOutcome(_purge(list(state.values()),pending,withdrawn,positions),added,repeats,conflicts,dropped,over_cap,reopened,
                          added_ids,conflict_ids)


def propose_item(cards: Sequence['StoryLocation'], scene_id: str, positions: Mapping[str,int], texts: Mapping[str,str],
                 card_id: str, aspect: str, text: str, quote: str, source: str, same_as: str | None,
                 new_id: Callable[[str],str]) -> tuple[str, SettingOutcome]:
    """`propose_setting` for one item of the pass on the card `card_id` (`same_as` an entry id or None), with the kind of
    decision it gave: 'added', 'repeat', 'conflict', 'over_cap' or 'dropped' (design §5: the proposal and its acceptance
    feed the items one by one and keep the cards of a decision they take). Only the merge group of the card is given to
    the rule, and the cards with the other entry of its contradictions (after a split), so one call does not copy the whole book; `outcome.cards` is every card again,
    in the given order. A card not among `cards` drops the item."""
    item=PlaceItem(place='l',aspect=aspect,text=text,quote=quote,same_as=None if same_as is None else 'e',scene=scene_id,
                   source=source)
    by_id={card.id:card for card in cards}
    group=set(merge_group(by_id,canonical({card.id:card.merged_into for card in cards},card_id))) if card_id in by_id else set()
    named={id for gid in group for c in by_id[gid].contradictions for id in c.entry_ids}
    group|={card.id for card in cards for e in card.entries if e.id in named}
    outcome=propose_setting([card for card in cards if card.id in group],scene_id,positions,texts,{'l':card_id},
                            {} if same_as is None else {'e':same_as},[item],new_id)
    changed={card.id:card for card in outcome.cards}
    outcome=outcome._replace(cards=[changed.get(card.id,card) for card in cards])
    kind=('added' if outcome.added else 'conflict' if outcome.conflicts else 'repeat' if outcome.repeats
          else 'over_cap' if outcome.over_cap else 'dropped')
    return kind,outcome
