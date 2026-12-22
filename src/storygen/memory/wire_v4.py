"""Memory wire v4: v3 groups plus mandatory per-slot core decisions and per-thread decisions; server translates to journal v3."""
import copy
import re
from collections import Counter
from typing import Literal

from pydantic import ValidationError
from ..domain import DomainModel
from ..evidence import fragment_text
from .core import SLOT_REGISTRY_VERSION, SLOTS, slot_def
from .journal import CATEGORIES, MemoryJournal, _add_event, _change_event, _extend, duplicate_key, replay_memory
from .violations import Violation, scope_unknown
from .wire_v3 import (ACTIONS, WireAdd, WireChange, WireStateAdd, _adds, _changes, _envelope, _object, _other_wire, _scope)
from pydantic import Field


class WireAddV4(WireAdd):
    # MEMORY-LOCATIONS: optional, so answers of the schema without locations stay valid.
    location_ids: list[str] = Field(default_factory=list)
    # MEMORY-ENTITIES: characters of a fact, thread or timeline record; optional, so older answers stay valid.
    participant_ids: list[str] = Field(default_factory=list)


class WireStateAddV4(WireStateAdd):
    location_ids: list[str] = Field(default_factory=list)


class AddOnlyGroup(DomainModel):
    add: list[WireAddV4]


class StateGroup(DomainModel):
    add: list[WireStateAddV4]
    update: list[WireChange]
    retire: list[WireChange]


def _element_model(category,action):
    if action!='add':return WireChange
    return WireStateAddV4 if category=='character_states' else WireAddV4


class CoreDecision(DomainModel):
    status: Literal['unchanged','changed','unknown','introduced']
    text: str
    evidence_ids: list[str]
    reason: str


class ThreadDecision(DomainModel):
    status: Literal['open','closed']
    resolution: str
    evidence_ids: list[str]


class MemoryWireV4(DomainModel):
    schema_version: Literal[4]
    core: dict[str,dict[str,CoreDecision]]
    threads: dict[str,ThreadDecision]
    facts: AddOnlyGroup
    character_states: StateGroup
    open_threads: AddOnlyGroup
    timeline: AddOnlyGroup


GROUP_ACTIONS={'facts':('add',),'character_states':ACTIONS,'open_threads':('add',),'timeline':('add',)}
SECTIONS=('core','threads')
# Fields each status needs; any other field of the decision is ignored (models fill every key).
USED={'unchanged':(),'changed':('text','evidence_ids'),'unknown':('reason',),'introduced':('evidence_ids',),
    'open':(),'closed':('resolution','evidence_ids')}


# STORY-TIME: facts are the only result of a flashback's memory stage, so it may add more of them.
FLASHBACK_FACT_LIMIT=6
# SERIES-BIBLE: a world bible's memory is facts only, with more of them per scene; bounds carry it as `fact_limit`.
BIBLE_FACT_LIMIT=10


def schema_bounds_v4(previous,prose,allowed_character_ids,tracked,day_change,*,keep=None,flashback=False,fact_limit=None,location_ids=(),participant_ids=()) -> dict:
    bounds=_bounds_v4(previous,prose,allowed_character_ids,tracked,day_change,keep=keep,flashback=flashback,fact_limit=fact_limit)
    # MEMORY-LOCATIONS: written only for a scene with locations, so other bounds and schemas stay byte for byte the same.
    if location_ids:bounds['location_ids']=list(location_ids)
    # MEMORY-ENTITIES: likewise only for a story with character cards.
    if participant_ids:bounds['participant_ids']=list(participant_ids)
    return bounds


def _bounds_v4(previous,prose,allowed_character_ids,tracked,day_change,*,keep=None,flashback=False,fact_limit=None) -> dict:
    # Captured inputs of check_v4 and the dynamic schema; day_change is computed per tracked character upstream.
    # tracked lists every tracked character of the story; only those in the cast get core decisions. Slot claims of a
    # character that is no longer tracked (former protagonist) are ordinary mutable states, never frozen.
    active=replay_memory(previous);allowed=list(allowed_character_ids)
    if flashback or fact_limit:
        # STORY-TIME: a flashback adds facts only; no core, thread or state decisions, no day change. A world bible
        # (SERIES-BIBLE) uses the same facts-only bounds with its own limit; bounds without `fact_limit` mean 6.
        bounds={'fragment_ids':[f.id for f in fragment_text(prose)],'mutable':{'character_states':[]},'threads':[],
            'character_ids':allowed,'tracked':{},'unestablished':{},'day_change':{},'slot_registry':SLOT_REGISTRY_VERSION,
            'flashback':True}
        if fact_limit:bounds['fact_limit']=fact_limit
        return bounds
    scene=[cid for cid in tracked if cid in allowed]
    unquoted={(c.character_ids[0],c.slot) for c in active.values() if c.slot and c.source_kind=='author' and c.quote is None}
    return {'fragment_ids':[f.id for f in fragment_text(prose)],
        # keep: the narrowed catalog's mutable states (MEMORY-SELECT-S07); bounds always equal what the model sees.
        'mutable':{'character_states':[c.claim_id for c in active.values() if c.category=='character_states'
            and (not c.slot or c.character_ids[0] not in tracked) and (keep is None or c.claim_id in keep)]},
        'threads':[c.claim_id for c in active.values() if c.category=='open_threads'],
        'character_ids':allowed,
        'tracked':{cid:[s.name for s in SLOTS] for cid in scene},
        'unestablished':{cid:[s.name for s in SLOTS if (cid,s.name) in unquoted] for cid in scene},
        'day_change':dict(day_change),
        'slot_registry':SLOT_REGISTRY_VERSION}


JOINED_EVIDENCE_WARNING='Пам’ять: склеєні ID доказів у рішеннях ядра й ліній розділено; враховано до трьох перших.'
# A full ID or its shortened form inside a joined string: 'f000013', 'f13', '13'.
_FRAGMENT_ID=re.compile(r'f?(\d+)')
_JOINERS=' \t\r\n,;._-–—/|+'


ADD_LIMIT_WARNING='Пам’ять: у {category} модель дала більше додавань, ніж дозволено; враховано {limit} з {given}.'


def add_limit_of(category,bounds):
    """The add limit of a category, as check_v4 applies it: the fact limit of a flashback catalog, otherwise 3."""
    return bounds.get('fact_limit',FLASHBACK_FACT_LIMIT) if bounds.get('flashback') and category=='facts' else 3


def trim_adds(data,bounds):
    """MEMORY-002-S20: keep the first `add_limit_of` adds of each category, in answer order.

    Returns (data, dropped) with dropped = [(category, limit, given)] in CATEGORIES order. Dropped records are not
    checked: they never reach the journal. A malformed answer or group stays as is for check_v4. The input is never
    mutated."""
    if not isinstance(data,dict):return data,[]
    trimmed=dict(data);dropped=[]
    for category in CATEGORIES:
        group=data.get(category)
        if not isinstance(group,dict) or not isinstance(group.get('add'),list):continue
        limit=add_limit_of(category,bounds);given=len(group['add'])
        if given>limit:
            trimmed[category]={**group,'add':group['add'][:limit]};dropped.append((category,limit,given))
    return (trimmed if dropped else data),dropped


def fill_retire_text(data,previous,bounds):
    """MEMORY-002-S21: a state retire with a blank text takes the text of the state it ends.

    Only for `character_states.retire` whose claim_id is an active state of the captured mutable list; any other element
    (update, unknown or foreign claim, missing or non-string text) stays as is for check_v4. Never raises, never mutates
    the input."""
    group=data.get('character_states') if isinstance(data,dict) else None
    retire=group.get('retire') if isinstance(group,dict) else None
    if not isinstance(retire,list):return data
    mutable=(bounds.get('mutable') or {}).get('character_states',()) if isinstance(bounds,dict) else ()
    active=replay_memory(previous)
    def blank(item):
        claim_id=item.get('claim_id') if isinstance(item,dict) else None
        return (isinstance(claim_id,str) and claim_id in mutable and isinstance(item.get('text'),str) and not item['text'].strip()
            and claim_id in active and active[claim_id].category=='character_states')
    if not any(blank(item) for item in retire):return data
    filled=[{**item,'text':active[item['claim_id']].text} if blank(item) else item for item in retire]
    return {**data,'character_states':{**group,'retire':filled}}


# MEMORY-002-S23: the word a blank `changed` value of these slots means, in the story language (the memory prompt's).
EMPTY_SLOT_TEXT={'uk':{'carried':'нічого','company':'нікого'},'en':{'carried':'nothing','company':'no one'}}
EMPTY_SLOT_WARNING='Пам’ять: модель не назвала нове значення слота «{label}»; записано «{word}».'


def fill_empty_slots(data,bounds,language):
    """MEMORY-002-S23: a `changed` decision of `carried` or `company` with a blank text takes the slot's fixed word.

    Only for a tracked character's decision whose text is a blank or whitespace string; any other decision, status,
    slot or malformed answer stays as is for check_v4. Returns (data, filled slot names in `tracked` and registry
    order); never raises, never mutates the input."""
    words=EMPTY_SLOT_TEXT[language];core=data.get('core') if isinstance(data,dict) else None
    if not isinstance(core,dict):return data,[]
    found=[]
    for cid,names in bounds['tracked'].items():
        person=core.get(cid)
        if not isinstance(person,dict):continue
        for name in names:
            decision=person.get(name)
            if (name in words and isinstance(decision,dict) and decision.get('status')=='changed'
                    and isinstance(decision.get('text'),str) and not decision['text'].strip()):found.append((cid,name))
    if not found:return data,[]
    filled=copy.deepcopy(data)
    for cid,name in found:filled['core'][cid][name]['text']=words[name]
    return filled,[name for _,name in found]


def empty_slot_warnings(filled,language):
    """One author warning per filled decision; the slot label and the written word, never model text."""
    return [EMPTY_SLOT_WARNING.format(label=slot_def(name).label_uk,word=EMPTY_SLOT_TEXT[language][name]) for name in filled]


def add_limit_warnings(dropped):
    """One author warning per trimmed category; counts only, never model text."""
    return [ADD_LIMIT_WARNING.format(category=c,limit=limit,given=given) for c,limit,given in dropped]


THREADS_LEFT_OPEN_WARNING=('Пам’ять: модель не дала рішення про відкриті лінії ({count}); їх лишено відкритими. '
    'Якщо якась уже розв’язана, закрийте її в панелі «Ядро протагоніста й лінії».')


def fill_open_threads(data,bounds):
    """MEMORY-002-S24: an active thread the answer has no decision for stays open.

    Only an absent key of the `threads` object is filled; a given decision, even a wrong one, and a malformed answer
    stay as is for check_v4. Returns (data, number of filled threads); never raises, never mutates the input."""
    threads=data.get('threads') if isinstance(data,dict) else None
    if not isinstance(threads,dict):return data,0
    missing=[claim_id for claim_id in bounds['threads'] if claim_id not in threads]
    if not missing:return data,0
    opened={claim_id:{'status':'open','resolution':'','evidence_ids':[]} for claim_id in missing}
    return {**data,'threads':{**threads,**opened}},len(missing)


def threads_left_open_warnings(count):
    """One author warning per answer, with the number of threads only."""
    return [THREADS_LEFT_OPEN_WARNING.format(count=count)] if count else []


def empty_sections(data):
    """MEMORY-002-S14: read an empty list in `core` or `threads` as an empty object ("no decisions").

    Some models answer `"threads": []` when there is nothing to decide; a non-empty list stays for check_v4 to reject.
    Returns a copy; the input is never mutated."""
    if not isinstance(data,dict) or not any(data.get(section)==[] for section in SECTIONS):return data
    return {key:({} if key in SECTIONS and value==[] else value) for key,value in data.items()}


def split_joined_evidence(data,bounds):
    """Read one string holding several known fragment IDs as separate IDs in core and thread decisions.

    Their schema has no fragment enum, so a model that wants more than three proofs packs the rest into one string
    ('f000014_f000019', 'f000019-f000026', 'f000024,f000044'). Such a string is split only when it is nothing but
    known IDs and separators; a range counts as its two ends. The list is then deduplicated in order and cut to the
    first three. Anything else is left for check_v4. Returns (data, changed); the input is never mutated."""
    known=set(bounds['fragment_ids']);found=[]
    def split(decision):
        ids=decision.get('evidence_ids') if isinstance(decision,dict) else None
        if not isinstance(ids,list) or not all(isinstance(i,str) for i in ids):return
        out=[];joined=False
        for item in ids:
            parts=['f'+digits.zfill(6) for digits in _FRAGMENT_ID.findall(item)]
            if item not in known and len(parts)>1 and all(p in known for p in parts) and not _FRAGMENT_ID.sub('',item).strip(_JOINERS):
                out+=parts;joined=True
            else:out.append(item)
        # The cut may drop only known IDs: a list that still holds anything else stays whole for check_v4.
        if joined and all(i in known for i in out):found.append((decision,list(dict.fromkeys(out))[:3]))
    if not isinstance(data,dict):return data,False
    data=copy.deepcopy(data);core=data.get('core');threads=data.get('threads')
    for person in core.values() if isinstance(core,dict) else ():
        for decision in person.values() if isinstance(person,dict) else ():split(decision)
    for decision in threads.values() if isinstance(threads,dict) else ():split(decision)
    for decision,ids in found:decision['evidence_ids']=ids
    return data,bool(found)


def _decision(model,raw,label,fragment_ids):
    try:item=model.model_validate(raw)
    except ValidationError:return None,[Violation(label,'schema')]
    found=[];used=USED[item.status]
    # A field the status does not use is ignored, not rejected: a strict schema makes models fill every key
    # (e.g. a reason for a change), and applying the decision never reads unused fields.
    for field in used:
        if field!='evidence_ids' and not getattr(item,field).strip():found.append(Violation(label,'schema'))
    found=found[:1]
    if 'evidence_ids' in used:
        ids=item.evidence_ids
        if not 1<=len(ids)<=3 or len(ids)!=len(set(ids)):found.append(Violation(label,'evidence_count'))
        if any(i not in fragment_ids for i in ids):found.append(Violation(label,'evidence_unknown'))
    return (None if found else item),found


def _check_decisions(data,active,bounds,fragment_ids):
    result=[];core=data['core'];tracked=bounds['tracked'];unestablished=bounds['unestablished']
    if set(core)-set(tracked):result.append(Violation('core','schema'))
    for cid,names in tracked.items():
        person=core.get(cid)
        if not isinstance(person,dict) or set(person)-set(names):result.append(Violation(f'core.{cid}','schema'))
        if not isinstance(person,dict):continue
        for name in names:
            label=f'core.{cid}.{name}'
            if name not in person:result.append(Violation(label,'schema'));continue
            item,found=_decision(CoreDecision,person[name],label,fragment_ids)
            result+=found
            if item and item.status=='introduced' and name not in unestablished.get(cid,()):
                result.append(Violation(label,'target_unknown'))
    threads=data['threads']
    if set(threads)-set(bounds['threads']):result.append(Violation('threads','schema'))
    for claim_id in bounds['threads']:
        label=f'threads.{claim_id}'
        if claim_id not in threads:result.append(Violation(label,'schema'));continue
        result+=_decision(ThreadDecision,threads[claim_id],label,fragment_ids)[1]
        claim=active.get(claim_id)
        if claim is None or claim.category!='open_threads':result.append(Violation(label,'target_unknown'))
    return result


def check_v4(data,previous,bounds) -> list[Violation]:
    if not isinstance(data,dict):return [Violation('$','schema')]
    if data.get('schema_version')==3 or _other_wire(data):return [Violation('$','wire_version')]
    envelope=_envelope(data,4,GROUP_ACTIONS,SECTIONS)
    if envelope:return envelope
    fragment_ids=set(bounds['fragment_ids']);active=replay_memory(previous);allowed=set(bounds['character_ids'])
    places=set(bounds.get('location_ids',()));cast=set(bounds.get('participant_ids',()))
    flashback=bool(bounds.get('flashback'))
    # A flashback catalog has no core or threads: any decision, like any action besides facts.add, is one refusal.
    result=[] if flashback else _check_decisions(data,active,bounds,fragment_ids);adds=0;targets=Counter()
    if flashback and (data['core'] or data['threads'] or any(data[c][a] for c in CATEGORIES for a in GROUP_ACTIONS[c] if (c,a)!=('facts','add'))):
        result.append(Violation('$','flashback_only_facts'))
    for category in CATEGORIES:
        for action in GROUP_ACTIONS[category]:
            elements=data[category][action]
            if action=='add':adds+=len(elements)
            for index,raw in enumerate(elements):
                label=f'{category}.{action}[{index}]'
                if action!='add' and isinstance(raw,dict) and isinstance(raw.get('claim_id'),str):targets[raw['claim_id']]+=1
                try:item=_element_model(category,action).model_validate(raw)
                except ValidationError:result.append(Violation(label,'schema'));continue
                ids=item.evidence_ids
                if not 1<=len(ids)<=3 or len(ids)!=len(set(ids)):result.append(Violation(label,'evidence_count'))
                if any(i not in fragment_ids for i in ids):result.append(Violation(label,'evidence_unknown'))
                if action=='add':
                    if category=='character_states' and scope_unknown(item.character_ids,allowed):
                        result.append(Violation(label,'scope_unknown'))
                    if scope_unknown(item.location_ids,places):result.append(Violation(label,'location_unknown'))
                    if category!='character_states' and scope_unknown(item.participant_ids,cast):
                        result.append(Violation(label,'participant_unknown'))
                    continue
                # Slotted claims of tracked characters change only through core decisions; the captured mutable list
                # admits former protagonist slots (old bounds never listed slot claims there). Every state must be in the
                # captured list: a narrowed catalog (MEMORY-SELECT-S07) leaves states out, and the model may not change
                # what it was not shown. Older bounds list every unslotted state, so they accept what they did before.
                claim=active.get(item.claim_id)
                if claim is None or claim.category!=category or category=='character_states' and claim.claim_id not in bounds['mutable']['character_states']:
                    result.append(Violation(label,'target_unknown'))
        limit=bounds.get('fact_limit',FLASHBACK_FACT_LIMIT) if flashback and category=='facts' else 3
        if len(data[category]['add'])>limit:result.append(Violation(f'{category}.add','add_limit'))
    # Core and thread decisions are fixed by the catalog and never count toward the limit.
    if adds>12:result.append(Violation('$','ops_limit'))
    if any(count>1 for count in targets.values()):result.append(Violation('$','target_twice'))
    return result


def wire_v4_events(wire: MemoryWireV4,previous,prose_id,prose,bounds,*,scene_id=None) -> MemoryJournal:
    frag={f.id:f.text for f in fragment_text(prose)}
    active=replay_memory(previous);events=[];duplicates={}
    slots={(c.character_ids[0],c.slot):c for c in active.values() if c.slot}
    def evidence(ids):return frag[ids[0]],[frag[i] for i in ids[1:]]
    def add(category,text,quote,supporting=(),chars=(),places=(),members=(),**extra):
        key=duplicate_key(category,text,quote,supporting,**extra)
        occurrence=duplicates.get(key,0);duplicates[key]=occurrence+1
        events.append(_add_event(category,text,prose_id,quote,occurrence,chars,supporting,location_ids=places,participant_ids=members,scene_id=scene_id,**extra))
    def change(action,claim,text,quote,supporting=(),**extra):
        events.append(_change_event(action,claim.claim_id,text,claim.category,claim.character_ids,prose_id,quote,supporting,slot=claim.slot,
            location_ids=claim.location_ids,participant_ids=claim.participant_ids,**extra))
    for cid,names in bounds['tracked'].items():
        for name in names:
            decision=wire.core[cid][name];claim=slots.get((cid,name))
            if decision.status=='changed':
                quote,supporting=evidence(decision.evidence_ids)
                if claim:change('update',claim,decision.text,quote,supporting)
                else:add('character_states',decision.text,quote,supporting,[cid],slot=name)
            elif decision.status=='introduced':
                change('update',claim,claim.text,*evidence(decision.evidence_ids))
            elif decision.status=='unknown' and claim:
                # The value leaves the slot as atmosphere, keeping the original proof (or the author's unquoted word);
                # resolves_claim_id links it to the retired slot claim so it inherits that claim's hidden mark (I5).
                if claim.quote is None:quote,supporting,extra=None,[],{'source_kind':'author'}
                else:quote,supporting,extra=claim.quote,claim.supporting_quotes,{'evidence_version_id':claim.evidence_version_id or claim.source_version_id}
                change('retire',claim,claim.text,quote,supporting,**extra)
                add('character_states',claim.text,quote,supporting,[cid],claim.location_ids,resolves_claim_id=claim.claim_id,**extra)
    for claim_id in bounds['threads']:
        decision=wire.threads[claim_id]
        if decision.status=='closed':
            quote,supporting=evidence(decision.evidence_ids)
            change('retire',active[claim_id],decision.resolution,quote,supporting)
            add('facts',decision.resolution,quote,supporting,places=active[claim_id].location_ids,members=active[claim_id].participant_ids,resolves_claim_id=claim_id)
    for category in CATEGORIES:
        group=getattr(wire,category)
        for action in GROUP_ACTIONS[category]:
            for item in getattr(group,action):
                quote,supporting=evidence(item.evidence_ids)
                if action=='add':add(category,item.text,quote,supporting,getattr(item,'character_ids',[]),item.location_ids,getattr(item,'participant_ids',[]))
                else:change(action,active[item.claim_id],item.text,quote,supporting)
    return _extend(previous,prose_id,events,3)


def memory_wire_v4_schema(bounds) -> dict:
    # Same keyword set as v3; required text (unused fields are ignored), evidence uniqueness and limits stay server-side.
    fragments=list(bounds['fragment_ids'])
    # Core and thread decisions repeat per slot and per thread, so their evidence items carry no fragment enum
    # (it would grow the schema with the catalog); unknown IDs are still rejected by check_v4 as evidence_unknown.
    evidence={'type':'array','minItems':0,'maxItems':3 if fragments else 0,'items':{'type':'string'}}
    text={'type':'string'}
    def status(names):
        # Without fragments evidence-bearing statuses cannot be satisfied, so they leave the enum.
        return {'type':'string','enum':[n for n in names if fragments or 'evidence_ids' not in USED[n]]}
    def slot(cid,name):
        names=['unchanged','changed','unknown']+(['introduced'] if name in bounds['unestablished'].get(cid,()) else [])
        return _object({'status':status(names),'text':text,'evidence_ids':evidence,'reason':text})
    core=_object({cid:_object({name:slot(cid,name) for name in names}) for cid,names in bounds['tracked'].items()})
    threads=_object({claim_id:_object({'status':status(['open','closed']),'resolution':text,'evidence_ids':evidence})
        for claim_id in bounds['threads']})
    states=bounds['mutable']['character_states']
    places={'location_ids':_scope(bounds['location_ids'])} if bounds.get('location_ids') else {}
    members={'participant_ids':_scope(bounds['participant_ids'])} if bounds.get('participant_ids') else {}
    schema=_object({'schema_version':{'type':'integer','enum':[4]},'core':core,'threads':threads,
        'facts':_object({'add':_adds(fragments,{**places,**members})}),
        'character_states':_object({'add':_adds(fragments,{'character_ids':_scope(bounds['character_ids']),**places}),
            'update':_changes(states,fragments),'retire':_changes(states,fragments)}),
        'open_threads':_object({'add':_adds(fragments,{**places,**members})}),
        'timeline':_object({'add':_adds(fragments,{**places,**members})})})
    if bounds.get('flashback'):
        properties=schema['properties']
        properties['facts']['properties']['add']['maxItems']=bounds.get('fact_limit',FLASHBACK_FACT_LIMIT) if fragments else 0
        for category in ('character_states','open_threads','timeline'):
            for group in properties[category]['properties'].values():group['maxItems']=0
    return schema
