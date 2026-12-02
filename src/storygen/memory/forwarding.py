"""Author selection of literary memory; the evidence journal is never rewritten."""
import hashlib
import json
from ..domain import DomainModel
from pydantic import Field
from .journal import load_memory,replay_memory


class ForwardingChange(DomainModel):
    expected_revision: int = Field(ge=0)
    fingerprint: str
    choices: dict[str,bool] = Field(max_length=10000)


def choices_at(view,scene_id,*,inclusive=False):
    from ..book.lineage import earlier_scenes
    scene=view.peek_scene(scene_id);choices={}
    for item in earlier_scenes(view,scene,peek=True)+([scene] if inclusive else []):
        choices.update(item.memory_forwarding)
    return choices


def hidden_before(view,scene_id):
    return {id for id,enabled in choices_at(view,scene_id).items() if not enabled}


def forwarded_before(view,scene_id):
    return {id for id,enabled in choices_at(view,scene_id).items() if enabled}


def effective_hidden(journal,hidden_claim_ids,*,forwarded=()):
    # I5: a claim that continues a retired one (resolves_claim_id: a thread's resolution fact, or the atmosphere state
    # of a slot value marked unknown) inherits its hidden mark unless the author chose for the new claim itself.
    # Links point back in journal order, so one ordered pass also follows chains.
    hidden=set(hidden_claim_ids)
    for e in journal.events:
        if e.resolves_claim_id in hidden and e.claim_id not in forwarded:hidden.add(e.claim_id)
    return hidden


def projection_policy(view,scene_id):
    """Selector value scene/memory_projection_policy: the effective hidden set (I5) at the scene's boundary.
    Once per scene on a ContextView (PERF-001-S05); a new list."""
    from ..storage.context_view import memo
    return list(memo(view,('policy',scene_id),lambda:_projection_policy(view,scene_id)))


def _projection_policy(view,scene_id):
    choices=choices_at(view,scene_id)
    hidden={id for id,enabled in choices.items() if not enabled}
    if not hidden:return []
    scene=view.peek_scene(scene_id)
    from .previous import previous_memory, read_previous_journal
    before=previous_memory(view,scene,peek=True,require=False)
    if before.memory_id:
        # Resolution links only; quotes and prefix are validated where the journal is used for content.
        try:journal=read_previous_journal(view,before,peek=True)  # peek: no freshness recomputation in a selector
        except (ValueError,KeyError,OSError):journal=None
        if journal is not None:
            hidden=effective_hidden(journal,hidden,forwarded={id for id,enabled in choices.items() if enabled})
    return sorted(hidden)


def fact_rows(view,lineage):
    """MEMORY-FACTS-S07: the stable facts of the scenes of `lineage` in reading order, with those the author removed."""
    from ..storage.memory_facts import read_facts, scene_facts
    rows=[]
    for scene in lineage:
        layer=scene_facts(view,scene);removed={e.claim_id for e in layer.removed};shown=removed|{e.claim_id for e in layer.events}
        if not shown:continue
        for event in read_facts(view,view.peek_story(scene.story_id).memory_facts_heads[scene.id]).events:
            if event.claim_id in shown:
                rows.append({'claim_id':event.claim_id,'scene_id':scene.id,'text':event.text,'quote':event.quote,
                    'supporting_quotes':list(event.supporting_quotes),'source_scene':scene.position+1,'source_title':scene.title,
                    'removed':event.claim_id in removed})
    return rows


def memory_view_from_view(view,scene_id,place_details=True):
    # `place_details=False` (LOCATION-DETAILS-S04): the caller does not use the place_detail* fields, so the walk over the book is skipped.
    scene=view.get_scene(scene_id);memory_id=scene.heads.get('memory')
    scenes=view.list_scenes(scene.story_id)
    choices=choices_at(view,scene_id,inclusive=True)
    from ..book.lineage import previous_scenes
    prefix=previous_scenes(view.get_story(scene.story_id),scenes,scene)+[scene]
    stamp={'memory_id':memory_id,'prefix':[(s.id,s.heads.get('prose'),s.memory_forwarding) for s in prefix]}
    digest=hashlib.sha256(json.dumps(stamp,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    result={'scene':scene,'expected_revision':scene.revision,'fingerprint':digest,'rows':[],
        'can_save':False,'reason':'Спершу створіть пам’ять сцени','memory_id':memory_id,
        'story_revision':view.get_story(scene.story_id).revision}
    if place_details:result['fact_rows']=fact_rows(view,prefix)  # MEMORY-FACTS-S07: of the table only, like the place details
    if not memory_id:return result
    journal=load_memory(view.read_text(memory_id))
    from .reuse import provenance_warnings
    ref=view.get_version(memory_id)
    result['warnings']=provenance_warnings(ref.dependency_snapshot.memory_provenance if ref.dependency_snapshot else [])
    active=replay_memory(journal)
    entries=dict(active)
    for event in journal.events:
        if event.category=='open_threads' and event.operation=='retire':entries[event.claim_id]=event
    sources={s.heads.get('prose'):s for s in scenes}
    labels={'facts':'Факт','character_states':'Стан персонажа','open_threads':'Сюжетна лінія','timeline':'Хронологія'}
    hidden=effective_hidden(journal,{id for id,enabled in choices.items() if not enabled},forwarded={id for id in choices if choices[id]})
    from .kinds import is_core_slot, tracked_ids
    story=view.get_story(scene.story_id);marks=story.memory_kind_overrides;tracked=tracked_ids(view,story,scene)
    from ..locations import canonical
    from ..storage.locations import view_locations
    cards=view_locations(view);merged={c.id:c.merged_into for c in cards.values()}
    def places(ids):  # MEMORY-LOCATIONS-S07: paths of the record's cards, merged cards as their target
        return [cards[id].path for id in dict.fromkeys(canonical(merged,id) for id in ids) if id in cards]
    # MEMORY-ENTITIES-S04: participants by the name current in the scene; a card that is gone is skipped.
    from ..characters.models import load_characters
    from ..characters.names import scene_names
    cards_text=view.read_text(story.characters_version_id) if story.characters_version_id else None
    names=scene_names(load_characters(cards_text),scenes,scene) if cards_text else {}
    # MEMORY-ENTITIES-S05: the row shows the effective entities (event, else the overlay) and their source.
    from ..storage.memory_entities import entity_resolver
    resolver=entity_resolver(view,story)
    # LOCATION-DETAILS-S04 (Р24): the same sets as `_check_record`: the claims of the book and the core slots of any scene.
    from .place_details import record_rule
    from ..storage.memory_entities import book_claims
    from .kinds import tracked_anywhere
    claims=book_claims(view,story.id) if place_details else {};tracked_book=tracked_anywhere(view,story) if place_details else set();detail_marks=story.location_detail_marks
    for event in entries.values():
        e=resolver.of(event.claim_id,event.category,event.participant_ids,event.location_ids)
        # The title and scene follow the version the quote was taken from.
        quoted=event.evidence_version_id or event.source_version_id
        source=sources.get(quoted);previous_book=False
        if source is None:
            historical=view.get_version(quoted)
            # SERIES: a record inherited from the previous book comes from scene 0, the start snapshot.
            previous_book=historical.kind=='series_start' and historical.story_id==scene.story_id
            source=next((s for s in prefix if s.id==historical.scene_id and historical.story_id==scene.story_id),None)
        mark=detail_marks.get(event.claim_id)
        # The button must pass `_check_record`, which judges the event of `book_claims` (a later `update` may have dropped the locations).
        booked=claims.get(event.claim_id,event)
        be=e if booked is event else resolver.of(booked.claim_id,booked.category,booked.participant_ids,booked.location_ids)
        has_detail=place_details and booked.category!='timeline' and not is_core_slot(booked,tracked_book) and bool(be.location_ids)
        result['rows'].append({'claim_id':event.claim_id,'text':event.text,'category':event.category,
            'category_label':labels[event.category],'source_scene':0 if previous_book else source.position+1 if source else None,
            'source_title':'Попередня книга серії' if previous_book else source.title if source else 'Попереднє джерело','quote':event.quote,'supporting_quotes':list(event.supporting_quotes),
            'forward':event.claim_id not in hidden,'closed':event.operation=='retire',
            # MEMORY-SELECT-S08: the author's selection mark; a core slot is always shown and takes none.
            'kind':marks.get(event.claim_id),'slot':is_core_slot(event,tracked),'locations':places(e.location_ids),
            'participants':[names[id] for id in e.participant_ids if id in names],
            'participant_ids':list(e.participant_ids),'location_ids':list(e.location_ids),'entities_source':e.source,
            'place_detail':(mark.mode if mark else 'auto') if has_detail else None,
            'place_detail_rule':record_rule(booked.category,booked.character_ids,None),
            'place_detail_markable':place_details and event.claim_id in claims,
            'place_detail_hidden_at':places(mark.hidden_at) if mark and place_details else []})
    stale=view.get_version(memory_id).stale
    result.update(can_save=not stale,reason='Пам’ять застаріла: спершу оновіть її' if stale else None)
    return result


def memory_view(repo,scene_id,place_details=True):
    scene=repo.get_scene(scene_id)
    return memory_view_from_view(repo.context_view(scene.story_id),scene_id,place_details)


def save_forwarding(repo,scene_id,choices,expected_revision,fingerprint):
    from ..storage.memory_forwarding import save_forwarding as save
    body=ForwardingChange(choices=choices,expected_revision=expected_revision,fingerprint=fingerprint)
    return save(repo,scene_id,body)
