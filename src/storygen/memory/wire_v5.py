"""Memory wire v5: v4 decisions and groups as fixed-shape arrays, so the strict schema never grows with the book (#365).

The server translates a v5 answer into the v4 form and reuses check_v4 and wire_v4_events, so the journal is the same."""
from .journal import CATEGORIES, MemoryJournal
from .violations import Violation
from .wire_v3 import _object, _other_wire, _scope
from .wire_v4 import (FLASHBACK_FACT_LIMIT, GROUP_ACTIONS, USED, MemoryWireV4, check_v4, fill_empty_slots, fill_open_threads,
    fill_retire_text, split_joined_evidence, trim_adds, wire_v4_events)

SECTIONS=('core','threads','add','change')
# v5 has no static schema and no reading without the captured bounds: request and parsing refuse instead of guessing.
V5_BOUNDS_REQUIRED='Для пам’яті v5 потрібні зафіксовані межі схеми'
CHANGE_ACTIONS=('update','retire')
# add[i] is a closed object: v4 tag keys (location_ids, participant_ids, character_ids) are not v5 keys and are refused, not overwritten.
ADD_KEYS={'category','text','evidence_ids','entity_ids'}


def _entities(bounds):
    return list(dict.fromkeys([*bounds['character_ids'],*bounds.get('participant_ids',()),*bounds.get('location_ids',())]))


def memory_wire_v5_schema(bounds) -> dict:
    # Same keyword set as v3/v4; the node structure is constant, only enum contents and item counts follow the book.
    fragments=list(bounds['fragment_ids']);tracked=bounds['tracked'];threads=list(bounds['threads'])
    states=list(bounds['mutable']['character_states']);flashback=bool(bounds.get('flashback'))
    text={'type':'string'}
    def pick(values):return {'type':'string','enum':list(values)} if values else {'type':'string'}
    # Decisions may carry no evidence (maxItems 0 without fragments); add/change always need 1–3, and without
    # fragments their lists are closed by maxItems 0 instead, as in v3/v4 groups.
    def evidence(low):return {'type':'array','minItems':low,'maxItems':3 if fragments or low else 0,'items':pick(fragments)}
    def status(names):
        # Without fragments evidence-bearing statuses cannot be satisfied, so they leave the enum.
        return pick([n for n in names if fragments or 'evidence_ids' not in USED[n]])
    def fixed(count,item):return {'type':'array','minItems':count,'maxItems':count,'items':item}
    pairs=sum(len(names) for names in tracked.values())
    slots=list(dict.fromkeys(name for names in tracked.values() for name in names))
    introduced=['introduced'] if any(bounds['unestablished'].values()) else []
    core=fixed(pairs,_object({'character_id':pick(tracked),'slot':pick(slots),
        'status':status(['unchanged','changed','unknown']+introduced),'text':text,'evidence_ids':evidence(0),'reason':text}))
    thread=fixed(len(threads),_object({'claim_id':pick(threads),'status':status(['open','closed']),'resolution':text,
        'evidence_ids':evidence(0)}))
    categories=['facts'] if flashback else list(CATEGORIES)
    limit=bounds.get('fact_limit',FLASHBACK_FACT_LIMIT) if flashback else 12
    add={'type':'array','maxItems':limit if fragments else 0,'items':_object({'category':pick(categories),'text':text,
        'evidence_ids':evidence(1),'entity_ids':_scope(_entities(bounds))})}
    change={'type':'array','items':_object({'action':pick(CHANGE_ACTIONS),'claim_id':pick(states),'text':text,
        'evidence_ids':evidence(1)})}
    if flashback or not states or not fragments:change['maxItems']=0
    if flashback:core['maxItems']=thread['maxItems']=0
    return _object({'schema_version':{'type':'integer','enum':[5]},'core':core,'threads':thread,'add':add,'change':change})


def _envelope(data):
    # Shape only: labels are fixed identifiers, never keys supplied by the model.
    if not isinstance(data,dict):return [Violation('$','schema')]
    if data.get('schema_version') in (2,3,4) or _other_wire(data):return [Violation('$','wire_version')]
    found=[]
    if type(data.get('schema_version')) is not int or data['schema_version']!=5 or set(data)!={'schema_version',*SECTIONS}:
        found.append(Violation('$','schema'))
    return found+[Violation(s,'schema') for s in SECTIONS if s in data and not isinstance(data[s],list)]


def _ids(value):
    return isinstance(value,list) and all(isinstance(i,str) for i in value)


def wire_v5_to_v4(data,bounds) -> tuple[dict,list[Violation],dict[str,str]]:
    """Translate a v5 answer into the v4 form: (v4 data, translation violations, v4 label -> v5 path).

    Never raises and never mutates the input. An element that cannot be placed (not an object, unknown or repeated
    character/slot/thread, unknown category or action, malformed entity_ids, any key of add[i] outside ADD_KEYS) is a `schema` violation at its v5 label;
    everything else goes on unchanged for check_v4. A broken envelope returns an empty dict."""
    found=_envelope(data)
    if found:return {},found,{}
    tracked=bounds['tracked'];threads=bounds['threads']
    v4={'schema_version':4,'core':{cid:{} for cid in tracked},'threads':{},
        **{category:{action:[] for action in GROUP_ACTIONS[category]} for category in CATEGORIES}}
    labels={}
    for index,raw in enumerate(data['core']):
        cid=raw.get('character_id') if isinstance(raw,dict) else None;slot=raw.get('slot') if isinstance(raw,dict) else None
        if not (isinstance(cid,str) and isinstance(slot,str) and slot in tracked.get(cid,()) and slot not in v4['core'][cid]):
            found.append(Violation(f'core[{index}]','schema'));continue
        v4['core'][cid][slot]={k:v for k,v in raw.items() if k not in ('character_id','slot')}
        labels[f'core.{cid}.{slot}']=f'core[{index}]'
    for index,raw in enumerate(data['threads']):
        claim_id=raw.get('claim_id') if isinstance(raw,dict) else None
        if not (isinstance(claim_id,str) and claim_id in threads and claim_id not in v4['threads']):
            found.append(Violation(f'threads[{index}]','schema'));continue
        v4['threads'][claim_id]={k:v for k,v in raw.items() if k!='claim_id'}
        labels[f'threads.{claim_id}']=f'threads[{index}]'
    characters=set(bounds['character_ids']);cast=set(bounds.get('participant_ids',()));places=set(bounds.get('location_ids',()))
    for index,raw in enumerate(data['add']):
        category=raw.get('category') if isinstance(raw,dict) else None;entities=raw.get('entity_ids') if isinstance(raw,dict) else None
        if not (isinstance(category,str) and category in CATEGORIES and _ids(entities) and set(raw)==ADD_KEYS):
            found.append(Violation(f'add[{index}]','schema'));continue
        # An ID both among characters and cast is a character of a state and a participant elsewhere; an ID in
        # neither set stays in the field where check_v4 reports it (scope_unknown / participant_unknown).
        people,field=(characters,'character_ids') if category=='character_states' else (cast,'participant_ids')
        item={k:v for k,v in raw.items() if k not in ('category','entity_ids')}
        # A scene character outside the cast (e.g. a story without cards) on a fact, thread or timeline record is
        # dropped silently: v4 could not express that tag, and rejecting the answer would regress card-less stories.
        if category!='character_states':entities=[i for i in entities if i in cast or i in places or i not in characters]
        # Symmetrically, a card outside the scene on a state is dropped: the v4 grammar offered only scene characters
        # there, while the shared v5 enum offers every card, and one such tag must not cost the whole answer.
        else:entities=[i for i in entities if i in characters or i in places or i not in cast]
        item[field]=[i for i in entities if i in people or i not in places]
        item['location_ids']=[i for i in entities if i not in people and i in places]
        group=v4[category]['add'];labels[f'{category}.add[{len(group)}]']=f'add[{index}]';group.append(item)
    for index,raw in enumerate(data['change']):
        action=raw.get('action') if isinstance(raw,dict) else None
        if not (isinstance(action,str) and action in CHANGE_ACTIONS):
            found.append(Violation(f'change[{index}]','schema'));continue
        group=v4['character_states'][action];labels[f'character_states.{action}[{len(group)}]']=f'change[{index}]'
        group.append({k:v for k,v in raw.items() if k!='action'})
    return v4,found,labels


def check_v5(data,previous,bounds,*,trimmed=None,language='uk',filled=None,undecided=None) -> tuple[list[Violation],bool]:
    """Translation, then split_joined_evidence and check_v4 on the v4 form; labels come back as v5 paths.

    The second value says whether joined evidence IDs were split (the caller warns, as for v4). With a `trimmed` list
    (the memory stage, MEMORY-002-S20) extra adds of a category are cut by trim_adds before the check and the cut is
    appended there, and a state retire with a blank text takes the state's text (MEMORY-002-S21); without it (the fact
    pass) the check stays strict. With an `undecided` list (the memory stage and the fact pass, MEMORY-002-S24) an active
    thread without a decision stays open and the number of such threads, if any, is appended there. Cutting a
    group's tail keeps the labels of the remaining elements."""
    v4,found,labels=wire_v5_to_v4(data,bounds)
    if not v4:return found,False
    v4,split=split_joined_evidence(v4,bounds)
    if trimmed is not None:
        v4,dropped=trim_adds(v4,bounds);trimmed.extend(dropped)
        v4=fill_retire_text(v4,previous,bounds)
        v4,slots=fill_empty_slots(v4,bounds,language)
        if filled is not None:filled.extend(slots)
    if undecided is not None:
        v4,count=fill_open_threads(v4,bounds)
        if count:undecided.append(count)
    return found+[Violation(labels.get(v.operation,v.operation),v.code) for v in check_v4(v4,previous,bounds)],split


def wire_v5_events(data,previous,prose_id,prose,bounds,*,scene_id=None,trim=False,language='uk',open_missing=False) -> MemoryJournal:
    # For an answer check_v5 accepted: the same translation, split and (with `trim`) cut, retire fill and empty slot
    # fill, with `open_missing` the open thread fill, then the v4 journal translation.
    v4=split_joined_evidence(wire_v5_to_v4(data,bounds)[0],bounds)[0]
    if trim:v4=fill_empty_slots(fill_retire_text(trim_adds(v4,bounds)[0],previous,bounds),bounds,language)[0]
    if open_missing:v4=fill_open_threads(v4,bounds)[0]
    return wire_v4_events(MemoryWireV4.model_validate(v4),previous,prose_id,prose,bounds,scene_id=scene_id)
