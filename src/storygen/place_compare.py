"""LOCATION-ENTRIES-S16 (stage `place_compare`; design «Суперечності у відомостях місця», §5): which new texts of a
scene's prose the model compares with what is already in force there, and its answer. Pure rules, no IO."""
import hashlib
from collections.abc import Callable, Container, Mapping, Sequence
from typing import TYPE_CHECKING, Literal, NamedTuple

from pydantic import Field, ValidationError

from .domain import DomainModel
from .location_entries import (SINGLE_ASPECTS, EntrySource, LocationConflict, LocationEntry, Standing, current_entries,
                               merge_group, norm, standing)

if TYPE_CHECKING:
    from .storage.locations import StoryLocation

COMPARE_GROUP = 8   # new texts in one request: the size the probe measured (design §1, П2)
REASON_LIMIT = 300
COMPARE_SCHEMA = 'Відповідь звірки обстановки не відповідає схемі'


class Newer(NamedTuple):
    """A new text of the scene (an entry or an open conflict, by id) and the older texts it is compared with."""
    id: str
    aspect: str
    text: str
    quote: str
    older: list[tuple[str,str,str]]   # (entry id, text, mark of the pair)


class CompareItem(DomainModel):
    n: int
    reason: str
    relation: Literal['same','adds','contradicts','unsure']
    targets: list[int]


class CompareResponse(DomainModel):
    items: list[CompareItem] = Field(max_length=COMPARE_GROUP)


def pair_mark(older_id: str, older_text: str, newer_text: str) -> str:
    """What `compared` keeps of a compared pair: another text on either side is another mark, so the pair waits again."""
    return hashlib.sha256('\n'.join((older_id,norm(older_text),norm(newer_text))).encode('utf-8')).hexdigest()


def compare_groups(items: Sequence) -> list[list]:
    """The requests a scene takes: up to COMPARE_GROUP new texts each."""
    return [list(items[n:n+COMPARE_GROUP]) for n in range(0,len(items),COMPARE_GROUP)]


def _first_said(sources: Sequence[EntrySource], positions: Mapping[str,int]) -> EntrySource | None:
    """The source in the prose of the earliest active scene."""
    said=[s for s in sources if s.kind=='prose' and s.scene_id in positions]
    return min(said,key=lambda s:positions[s.scene_id],default=None)


def _new_texts(card: 'StoryLocation', positions: Mapping[str,int], told: Callable[[LocationConflict],Sequence[EntrySource]]):
    """(scene id, the entry or conflict, quote) of the texts of the card that are compared. The floor, walls and ceiling
    are asked about only as an open conflict on an entry of a file: there a plain rule finds the other cases, and the
    answer would change nothing."""
    for entry in card.entries:
        if entry.origin in ('memory','model') and entry.aspect not in SINGLE_ASPECTS and entry.aspect!='general':
            first=_first_said(entry.sources,positions)
            if first is not None:yield first.scene_id,entry,first.quote
    for conflict in card.conflicts:
        if conflict.status=='open':
            first=_first_said(told(conflict),positions)
            if first is not None:yield first.scene_id,conflict,first.quote


def _pair(aspect: str, a: str, b: str) -> tuple[str,frozenset[str]]:
    return aspect,frozenset((norm(a),norm(b)))


def _asked_about(entries: Sequence[LocationEntry], stands: Standing) -> set[tuple[str,frozenset[str]]]:
    """The pairs of texts that have a contradiction, whatever was decided: the same two texts on other cards of the
    group are not asked about either."""
    texts={entry.id:entry.text for entry in entries}
    return {_pair(record.aspect,*(texts[id] for id in record.entry_ids)) for record in stands.records.values()
            if all(id in texts for id in record.entry_ids)}


def _older(new: LocationEntry | LocationConflict, scene_id: str, present: Sequence[LocationEntry], asked: set) -> list[tuple[str,str,str]]:
    """The texts of `present` the new one is asked about: not said by the same scene, not the same text, not asked about,
    also the other way round (another scene may have been the first to say one of them then)."""
    result=[]
    for entry in present:
        mark=pair_mark(entry.id,entry.text,new.text)
        if isinstance(new,LocationConflict):
            other=entry.id==new.entry_id and entry.origin=='imported'
        else:
            other=(entry.id!=new.id and entry.aspect==new.aspect and all(s.scene_id!=scene_id for s in entry.sources)
                   and _pair(new.aspect,entry.text,new.text) not in asked
                   and pair_mark(new.id,new.text,entry.text) not in entry.compared)
        if other and norm(entry.text)!=norm(new.text) and mark not in new.compared:result.append((entry.id,entry.text,mark))
    return result


def book_pairs(cards: Sequence['StoryLocation'], positions: Mapping[str,int],
               told: Callable[[LocationConflict],Sequence[EntrySource]], scene_id: str | None = None,
               asking: Container[str] | None = None) -> dict[str,list[Newer]]:
    """Scene id -> its new texts that wait for the model, in the order of the cards; with `scene_id`, of that scene
    only. `asking` are the scenes that can take the stage (None: all): a text is asked about in the first of them whose
    prose says it. `told` gives the scenes that still say the text of a conflict, with where each quote is."""
    by_id={card.id:card for card in cards};result={}
    speaks={id:at for id,at in positions.items() if asking is None or id in asking}
    for card in cards:
        if card.merged_into:continue
        group=[by_id[id] for id in merge_group(by_id,card.id)];stands=None
        every=[entry for held in group for entry in held.entries]
        if len(every)+sum(len(held.conflicts) for held in group)<2:continue
        for held in group:
            for scene,new,quote in _new_texts(held,speaks,told):
                if scene_id is not None and scene!=scene_id:continue
                if stands is None:stands=standing(by_id,card.id,positions);asked=_asked_about(every,stands)
                # Most texts are compared already or have nothing beside them: what is in force is worked out for the rest.
                if new.id in stands.gone or not _older(new,scene,every,asked):continue
                present=current_entries(by_id,[card.id],positions,positions[scene])[card.id]
                older=_older(new,scene,present,asked)
                if older:result.setdefault(scene,[]).append(Newer(new.id,new.aspect,new.text,quote,older))
    return result


def scene_pairs(cards: Sequence['StoryLocation'], scene_id: str, positions: Mapping[str,int],
                told: Callable[[LocationConflict],Sequence[EntrySource]], asking: Container[str] | None = None) -> list[Newer]:
    return book_pairs(cards,positions,told,scene_id,asking).get(scene_id,[])


def parse_compare(text: str, sizes: Sequence[int]) -> list[CompareItem]:
    """The answer to a request with `sizes[n-1]` older texts for the new text `n`, in the order of the request. It is
    refused whole unless every new text has exactly one item and every `contradicts` names an older text of its own;
    numbers of no text beside a real one are left out."""
    from .model_json import unwrap_model_json
    try:items=sorted(CompareResponse.model_validate_json(unwrap_model_json(text)).items,key=lambda item:item.n)
    except ValidationError as error:raise ValueError(COMPARE_SCHEMA) from error
    if [item.n for item in items]!=list(range(1,len(sizes)+1)):raise ValueError(COMPARE_SCHEMA)
    items=[item.model_copy(update={'targets':[t for t in dict.fromkeys(item.targets) if 1<=t<=sizes[item.n-1]]}) for item in items]
    if any(item.relation=='contradicts' and not item.targets for item in items):raise ValueError(COMPARE_SCHEMA)
    return items
