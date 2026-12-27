"""CAS for the memory-entities overlay (MEMORY-ENTITIES-S06): author edits and model batches; no journal, prose or scene writes."""
import json
from dataclasses import dataclass
from typing import Iterable, Literal, Mapping

from ..domain import MemoryEntityMark, RevisionConflict, Story
from ..memory.entity_marking import Catalogue, EntityRecord
from .context_view import ContextView

MAX_ENTITY_MARKS=20000
SKIP_GONE='запису вже немає в пам’яті твору'
SKIP_IDS_GONE='картки чи локації запису видалено під час розмітки'
SKIP_CONFLICT='твір змінювався під час застосування; запустіть розмітку знову'
CONFLICT='Твір уже змінено. Оновіть таблицю; розмітку сутностей не збережено.'


def book_claims(view,story_id: str) -> dict:
    """Candidate records (MEMORY-ENTITIES, Р9) of the memory heads of every active scene, newest scene first; the first seen wins."""
    from ..memory.kinds import _journal
    from ..memory.projection import candidate_events
    found={}
    for scene in sorted(view.peek_scenes(story_id),key=lambda s:s.position,reverse=True):
        if scene.trashed_at:continue
        memory_id=scene.heads.get('memory')
        journal=_journal(view,memory_id) if memory_id else None
        if journal is None:continue
        try:events=candidate_events(journal)
        except ValueError:continue
        for claim_id,event in events.items():found.setdefault(claim_id,event)
    return found


def _known_cards(view,story,peek=False) -> frozenset[str]:
    """Card IDs of the current characters version; peek=True reads the blob without evaluating freshness (selector reads)."""
    from ..characters.models import load_characters
    if not story.characters_version_id:return frozenset()
    if peek:
        ref=view.peek_version(story.characters_version_id)
        return frozenset(c.id for c in load_characters(view.read_blob(ref.relative_path,ref.sha256).decode('utf-8')))
    return frozenset(c.id for c in load_characters(view.read_text(story.characters_version_id)))


def entity_resolver(view,story,peek=False):
    """The resolver of the story's overlay: cards of the current characters version, merges of the location cards; a place
    of an inherited record (SERIES) is the place of this book it stands for."""
    from ..memory.entities import EntityResolver
    merged={**view.location_aliases,**{c.id:c.merged_into for c in view.locations.values()}}
    return EntityResolver(story.memory_entities,_known_cards(view,story,peek),merged)


def selector_text(participant_ids,location_ids) -> str:
    """Selector value of one record: a JSON pair of lists, so IDs containing separators stay unambiguous."""
    return json.dumps([list(participant_ids),list(location_ids)],ensure_ascii=False,separators=(',',':'))


def entities_value(view,scene_id) -> dict[str,str]:
    """Selector value scene/memory_entities (Р8): candidates of the memory before the scene whose effective entities differ
    from the ones without the overlay; peek only, an unreadable memory gives {}."""
    from ..memory.previous import previous_memory, read_previous_journal
    from ..memory.projection import candidate_events
    scene=view.peek_scene(scene_id)
    story=view.peek_story(scene.story_id)
    if not story.memory_entities:return {}
    before=previous_memory(view,scene,peek=True,require=False)
    try:journal=read_previous_journal(view,before,peek=True) if before.memory_id else None
    except (ValueError,KeyError,OSError):journal=None
    if journal is None:return {}
    try:events=candidate_events(journal)
    except ValueError:return {}
    resolver=entity_resolver(view,story,peek=True);bare=resolver.bare();found={}
    for claim_id in sorted(events):
        if claim_id not in story.memory_entities:continue
        e=events[claim_id];args=(claim_id,e.category,e.participant_ids,e.location_ids)
        now,plain=resolver.of(*args),bare.of(*args)
        if (now.participant_ids,now.location_ids)!=(plain.participant_ids,plain.location_ids):
            found[claim_id]=selector_text(now.participant_ids,now.location_ids)
    return found


def _check_ids(view,cards,participant_ids,location_ids):
    if any(i not in cards for i in participant_ids):raise ValueError('Невідомий персонаж у розмітці сутностей')
    if any(i not in view.locations for i in location_ids):raise ValueError('Невідома локація в розмітці сутностей')


def _transaction(repo,story_id,expected_revision,change):
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        story=repo._active_story(db,story_id)
        if story.revision!=expected_revision:raise RevisionConflict(CONFLICT)
        marks=dict(story.memory_entities)
        view=ContextView(repo,db,story_id)
        result=change(view,story,marks)
        if marks==story.memory_entities:return story,result
        story=story.model_copy(update={'memory_entities':marks,'revision':story.revision+1})
        repo._save_story(db,story)
        return story,result


def update_memory_entities(repo,story_id: str,claim_id: str,participant_ids: list[str],location_ids: list[str] | None,expected_revision: int) -> Story:
    """The author sets both fields of a record (Р16); location_ids=None removes the mark of any source (Р6)."""
    def change(view,story,marks):
        if location_ids is None:
            marks.pop(claim_id,None);return
        event=book_claims(view,story_id).get(claim_id)
        if event is None:raise ValueError('Запису немає в пам’яті твору')
        _check_ids(view,_known_cards(view,story),participant_ids,location_ids)
        if participant_ids and event.category=='character_states':
            raise ValueError('Учасники дозволені лише для ліній, фактів і хронології')
        mark=MemoryEntityMark(participant_ids=list(participant_ids),location_ids=list(location_ids),source='author')
        if marks.get(claim_id)==mark:return
        if claim_id not in marks and len(marks)>=MAX_ENTITY_MARKS:raise ValueError('Забагато записів розмітки сутностей')
        marks[claim_id]=mark
    return _transaction(repo,story_id,expected_revision,change)[0]


def apply_entity_marks(repo,story_id: str,marks: Mapping[str,tuple[list[str],list[str]]],expected_revision: int) -> tuple[Story,list[str]]:
    """A model batch (Р10: refused whole on an unknown record, card or location); never overwrites an author mark (І4)."""
    def change(view,story,stored):
        claims=book_claims(view,story_id);applied=[];cards=_known_cards(view,story)
        for claim_id,(people,places) in marks.items():
            if claim_id not in claims:raise ValueError('Запису немає в пам’яті твору')
            _check_ids(view,cards,people,places)
        for claim_id,(people,places) in marks.items():
            current=stored.get(claim_id)
            if current is not None and current.source=='author':continue
            people=[] if claims[claim_id].category=='character_states' else list(people)
            if not people and not places:
                if current is not None:del stored[claim_id];applied.append(claim_id)
                continue
            mark=MemoryEntityMark(participant_ids=people,location_ids=list(places),source='model')
            if current==mark:continue
            stored[claim_id]=mark;applied.append(claim_id)
        if len(stored)>MAX_ENTITY_MARKS:raise ValueError('Забагато записів розмітки сутностей')
        return applied
    return _transaction(repo,story_id,expected_revision,change)


def clear_entity_marks(repo,story_id: str,expected_revision: int,source: Literal['model']='model') -> Story:
    """Removes every model mark; author marks are removed one by one (Р15)."""
    if source!='model':raise ValueError('Скасувати можна лише розмітку моделі')
    def change(view,story,marks):
        for claim_id in [c for c,m in marks.items() if m.source==source]:del marks[claim_id]
    return _transaction(repo,story_id,expected_revision,change)[0]


def _heads_of(view,story_id: str) -> list:
    """(scene, memory_version_id) of the nearest scene with a memory head for every lineage leaf (Р17), leaves by position."""
    from ..book.lineage import lineage_map
    scenes=sorted(view.peek_scenes(story_id),key=lambda s:s.position)
    items=lineage_map(view.peek_story(story_id),scenes)
    covered={a for item in items.values() for a in item.ancestors}
    by_id={s.id:s for s in scenes}
    found,seen=[],set()
    for leaf in (s for s in scenes if s.id not in covered):
        for scene_id in (leaf.id,*reversed(items[leaf.id].ancestors)):
            scene=by_id[scene_id];memory_id=scene.heads.get('memory')
            if not memory_id:continue
            if memory_id not in seen:seen.add(memory_id);found.append((scene,memory_id))
            break
    return found


def lineage_memory_heads(view,story_id: str) -> list[tuple[str,str]]:
    """Р17: (scene_id of the head, memory_version_id) for the leaf of every lineage, without repeats, leaves by position."""
    return [(scene.id,memory_id) for scene,memory_id in _heads_of(view,story_id)]


@dataclass(frozen=True)
class TargetSet:
    records: list[EntityRecord]
    memory_ids: list[str]
    keys: dict[str,tuple[int,str]]


def entity_targets(view,story) -> TargetSet:
    """Records worth marking (Р17): candidates of the lineage heads without an author record that lack effective
    participants (facts, threads, timeline; only with character cards) or locations (only with location cards)."""
    from ..memory.projection import candidate_events,slot_of
    from .locations import catalogue_cards
    from .scene_cast import view_cards
    heads=_heads_of(view,story.id)
    numbers={s.id:s.position+1 for s in view.peek_scenes(story.id)}
    names={c.id:c.name for c in view_cards(view)}
    places=bool(catalogue_cards(view.locations))
    resolver=entity_resolver(view,story)
    chosen={}  # claim_id -> (event, head scene); the newer head wins
    for scene,memory_id in sorted(heads,key=lambda h:h[0].position,reverse=True):
        journal=_journal_of(view,memory_id)
        if journal is None:continue
        try:events=candidate_events(journal)
        except ValueError:continue
        for claim_id,event in events.items():chosen.setdefault(claim_id,(event,scene))
    keys,records={},[]
    for claim_id,(event,head) in chosen.items():
        number,scene_id=_origin(view,event,numbers,head)
        keys[claim_id]=(number,claim_id)
        mark=story.memory_entities.get(claim_id)
        if mark is not None and mark.source=='author':continue
        now=resolver.of(claim_id,event.category,event.participant_ids,event.location_ids)
        people=bool(names) and event.category!='character_states' and not now.participant_ids
        where=places and not now.location_ids
        if people or where:
            records.append(EntityRecord(claim_id,event.category,event.text,event.quote,scene_id,number,event.source_version_id,people,where,
                *slot_of(event,names)))
    records.sort(key=lambda r:(r.scene_number,r.claim_id))
    return TargetSet(records,[memory_id for _,memory_id in heads],keys)


def _journal_of(view,memory_id):
    from ..memory.kinds import _journal
    return _journal(view,memory_id)


def _origin(view,event,numbers,head) -> tuple[int,str]:
    """(scene number, scene id) of the source of a record; Р32: without an active source scene, 0 and the head scene."""
    ref=view.versions.get(event.source_version_id)
    scene_id=ref.scene_id if ref is not None and ref.kind!='series_start' else None
    if scene_id in numbers:return numbers[scene_id],scene_id
    return 0,head.id


def entity_catalogue(view,story) -> Catalogue:
    """Cards of the current characters version in its order (other names without the main one) and canonical locations."""
    from ..characters.names import card_names
    from .locations import catalogue_cards
    from .scene_cast import view_cards
    cards=tuple((c.id,c.name,tuple(card_names(c)[1:])) for c in view_cards(view))
    return Catalogue(cards,tuple((c.id,c.path) for c in catalogue_cards(view.locations)))


@dataclass
class PreparedMarks:
    marks: dict[str,tuple[list[str],list[str]]]
    skipped: list[tuple[str,str]]
    nothing_found: list[str]


def prepare_entity_marks(view,story,resolved: Mapping[str,tuple[list[str],list[str]]],asked: Iterable[str]) -> PreparedMarks:
    """A model batch ready for apply_entity_marks. Р18: an empty field of the answer keeps the field of an existing model mark;
    an author record is skipped silently (І4); a record the model gave nothing for and that has no mark is nothing_found.
    Р19: one book_claims pass, IDs outside the cards and locations are dropped."""
    claims=book_claims(view,story.id);cards=_known_cards(view,story)
    prepared=PreparedMarks({},[],[])
    for claim_id in dict.fromkeys(asked):
        if claim_id not in claims:
            prepared.skipped.append((claim_id,SKIP_GONE));continue
        current=story.memory_entities.get(claim_id)
        if current is not None and current.source=='author':continue
        state=claims[claim_id].category=='character_states'
        asked_people,asked_places=resolved.get(claim_id,([],[]))
        if state:asked_people=[]
        people=[i for i in dict.fromkeys(asked_people) if i in cards]
        places=[i for i in dict.fromkeys(asked_places) if i in view.locations]
        if (asked_people or asked_places) and not (people or places):
            prepared.skipped.append((claim_id,SKIP_IDS_GONE));continue
        if not (people or places):
            if current is None:prepared.nothing_found.append(claim_id)
            continue
        if current is not None:
            people=people or [i for i in current.participant_ids if i in cards]
            places=places or [i for i in current.location_ids if i in view.locations]
            if (people,places)==(current.participant_ids,current.location_ids):continue
        prepared.marks[claim_id]=(people,places)
    return prepared
