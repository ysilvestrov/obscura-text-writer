import copy
import hashlib
import json

from storygen.memory.core import SLOTS, SLOT_REGISTRY_VERSION
from storygen.memory.journal import validate_memory_journal
from storygen.memory.violations import _label
from storygen.memory.wire_v4 import MemoryWireV4, schema_bounds_v4, wire_v4_events
from storygen.memory.wire_v5 import check_v5, memory_wire_v5_schema, wire_v5_events, wire_v5_to_v4
from tests.memory.test_wire_v4 import BOUNDS, MOOD, PREV, PROSE, SOURCES, T1, T2, answer, chg, dec, padd, sadd, tdec
from tests.memory.wire_helpers import v5_response

KEYWORDS={'type','properties','required','additionalProperties','items','enum','minItems','maxItems'}
CATS=['facts','character_states','open_threads','timeline']


def metrics(node,m=None):
    # Copied from the v5 probe (docs/.../2026-11-28-memory-wire-v5-probe/metrics.py): schema structure counters.
    m=m if m is not None else {'objects':0,'props':0,'arrays':0,'free_strings':0,'enums':0,'enum_values':0}
    if isinstance(node,dict):
        t=node.get('type')
        if t=='object':m['objects']+=1;m['props']+=len(node.get('properties',{}))
        elif t=='array':m['arrays']+=1
        elif t=='string' and 'enum' not in node:m['free_strings']+=1
        if 'enum' in node:m['enums']+=1;m['enum_values']+=len(node['enum'])
        for k,v in node.items():
            if k=='properties':
                for vv in v.values():metrics(vv,m)
            elif isinstance(v,(dict,list)) and k!='enum':metrics(v,m)
    elif isinstance(node,list):
        for v in node:metrics(v,m)
    return m


def hexid(prefix,i,salt):return prefix+hashlib.sha256(f'{salt}:{i}'.encode()).hexdigest()[:24]


def pbounds(n,s,f,t,c=0,l=0):
    # Synthetic bounds of the v5 probe: n threads, s states, f fragments, t tracked characters, c cast, l places.
    chars=[hexid('ch_',i,'char') for i in range(max(t,1))]
    b={'fragment_ids':[f'f{i:06d}' for i in range(1,f+1)],
       'mutable':{'character_states':[hexid('mc_',i,'state') for i in range(s)]},
       'threads':[hexid('mc_',i,'thread') for i in range(n)],'character_ids':chars,
       'tracked':{cid:[x.name for x in SLOTS] for cid in chars[:t]},'unestablished':{},'day_change':{},
       'slot_registry':SLOT_REGISTRY_VERSION}
    if l:b['location_ids']=[hexid('loc_',i,'loc') for i in range(l)]
    if c:b['participant_ids']=[hexid('ch_',i,'part') for i in range(c)]
    return b


def props(schema,key):return schema['properties'][key]
def item(schema,key,field):return props(schema,key)['items']['properties'][field]


def test_schema_structure_constant():
    small,big=(metrics(memory_wire_v5_schema(pbounds(*a))) for a in ((0,0,10,0,0,0),(20,11,41,5,30,10)))
    assert {k:small[k] for k in ('objects','arrays','props')}=={k:big[k] for k in ('objects','arrays','props')}


def test_schema_shape():
    b=pbounds(20,11,41,5,30,10);schema=memory_wire_v5_schema(b)
    assert list(schema['properties'])==['schema_version','core','threads','add','change']
    assert props(schema,'schema_version')['enum']==[5]
    assert item(schema,'add','category')['enum']==CATS
    assert item(schema,'add','entity_ids')['items']['enum']==b['character_ids']+b['participant_ids']+b['location_ids']
    assert props(schema,'core')['minItems']==props(schema,'core')['maxItems']==25
    assert item(schema,'core','character_id')['enum']==list(b['tracked'])
    assert item(schema,'core','slot')['enum']==[s.name for s in SLOTS]
    assert props(schema,'threads')['minItems']==props(schema,'threads')['maxItems']==20
    assert item(schema,'threads','claim_id')['enum']==b['threads']
    assert props(schema,'add')['maxItems']==12
    assert item(schema,'change','claim_id')['enum']==b['mutable']['character_states']
    assert item(schema,'change','action')['enum']==['update','retire']
    for key in ('core','threads','add','change'):assert item(schema,key,'evidence_ids')['items']['enum']==b['fragment_ids']
    # One ID among characters and cast appears once, in first-seen order.
    shared=schema_bounds_v4(PREV,PROSE,['h'],['h'],{'h':False},location_ids=['loc1'],participant_ids=['h','x'])
    assert item(memory_wire_v5_schema(shared),'add','entity_ids')['items']['enum']==['h','x','loc1']


def test_schema_introduced_only_with_unestablished():
    assert 'introduced' in item(memory_wire_v5_schema(BOUNDS),'core','status')['enum']
    assert 'introduced' not in item(memory_wire_v5_schema(pbounds(2,1,5,1)),'core','status')['enum']


def test_schema_without_candidates():
    schema=memory_wire_v5_schema(pbounds(2,1,0,1))
    assert item(schema,'core','status')['enum']==['unchanged','unknown']
    assert item(schema,'threads','status')['enum']==['open']
    assert props(schema,'add')['maxItems']==props(schema,'change')['maxItems']==0
    assert item(schema,'add','evidence_ids')['items']=={'type':'string'}
    schema=memory_wire_v5_schema(pbounds(0,0,5,0))
    assert props(schema,'threads')['maxItems']==0 and item(schema,'threads','claim_id')=={'type':'string'}
    assert props(schema,'core')['maxItems']==0 and item(schema,'core','character_id')=={'type':'string'}
    assert item(schema,'core','slot')=={'type':'string'}
    assert props(schema,'change')['maxItems']==0 and item(schema,'change','claim_id')=={'type':'string'}
    assert props(schema,'add')['maxItems']==12


def test_schema_flashback():
    for limit,expected in ((None,6),(10,10)):
        schema=memory_wire_v5_schema(schema_bounds_v4(PREV,PROSE,['h'],['h'],{},flashback=True,fact_limit=limit))
        assert item(schema,'add','category')['enum']==['facts'] and props(schema,'add')['maxItems']==expected
        assert all(props(schema,key)['maxItems']==0 for key in ('core','threads','change'))


def test_schema_keywords():
    def walk(node):
        assert set(node)<=KEYWORDS,set(node)-KEYWORDS
        assert node.get('enum',[0])!=[]
        for child in node.get('properties',{}).values():walk(child)
        if 'items' in node:walk(node['items'])
    for b in (BOUNDS,pbounds(20,11,41,5,30,10),pbounds(0,0,0,0),schema_bounds_v4(PREV,PROSE,['h'],['h'],{},flashback=True)):
        walk(memory_wire_v5_schema(b))


# --- translation -------------------------------------------------------------------------------------------------

def vcore(cid='h',**slots):
    base={s.name:dec() for s in SLOTS};base.update(slots)
    return [{'character_id':cid,'slot':name,**decision} for name,decision in base.items()]


def vthreads(**over):
    base={T1.claim_id:tdec(),T2.claim_id:tdec()};base.update(over)
    return [{'claim_id':claim_id,**decision} for claim_id,decision in base.items()]


def vadd(category,text,ids,entities=()):return {'category':category,'text':text,'evidence_ids':ids,'entity_ids':list(entities)}
def vchg(action,claim,text,ids):return {'action':action,'claim_id':claim,'text':text,'evidence_ids':ids}


def v5(core_=None,threads_=None,add=(),change=()):
    return json.loads(v5_response(vcore() if core_ is None else core_,vthreads() if threads_ is None else threads_,add,change))


def bad5(data,bounds=BOUNDS):return [tuple(v) for v in check_v5(data,PREV,bounds)[0]]


def same_journal(v5data,v4data,bounds=BOUNDS):
    assert check_v5(v5data,PREV,bounds)==([],False)
    original=copy.deepcopy(v5data)
    got=wire_v5_events(v5data,PREV,'p2',PROSE,bounds)
    assert v5data==original
    want=wire_v4_events(MemoryWireV4.model_validate(v4data),PREV,'p2',PROSE,bounds)
    assert got==want and got.model_dump_json()==want.model_dump_json()
    return got


ENTITY_BOUNDS=schema_bounds_v4(PREV,PROSE,['h'],['h'],{'h':False},location_ids=['loc1'],participant_ids=['h','x'])


def test_v5_journal_equals_v4():
    closed={T1.claim_id:tdec('closed','Стукав сусід',['f000003','f000004'])}
    cases=[
        (v5(vcore(clothing=dec('changed','Пальто',['f000001','f000002']),location=dec('changed','Двір',['f000004'])),vthreads(**closed)),
         answer(core_={'h':{**{s.name:dec() for s in SLOTS},'clothing':dec('changed','Пальто',['f000001','f000002']),
             'location':dec('changed','Двір',['f000004'])}},threads_={T1.claim_id:closed[T1.claim_id],T2.claim_id:tdec()})),
        (v5(vcore(clothing=dec('unknown',reason='Новий день'),carried=dec('introduced',ev=['f000002']))),
         answer({'h':{**{s.name:dec() for s in SLOTS},'clothing':dec('unknown',reason='Новий день'),
             'carried':dec('introduced',ev=['f000002'])}})),
        # Adds shuffled across categories: the journal follows category order, then answer order inside a category.
        (v5(add=[vadd('timeline','Т',['f000003']),vadd('facts','Ф1',['f000005']),vadd('character_states','С',['f000004'],['h']),
                vadd('open_threads','Л',['f000005']),vadd('facts','Ф2',['f000001','f000002'])],
            change=[vchg('update',MOOD.claim_id,'Ніч',['f000004'])]),
         answer(facts_add=[padd('Ф1',['f000005']),padd('Ф2',['f000001','f000002'])],character_states_add=[sadd('С',['f000004'],['h'])],
             character_states_update=[chg(MOOD.claim_id,'Ніч',['f000004'])],open_threads_add=[padd('Л',['f000005'])],
             timeline_add=[padd('Т',['f000003'])])),
        (v5(change=[vchg('retire',MOOD.claim_id,'Ранок',['f000004'])]),answer(character_states_retire=[chg(MOOD.claim_id,'Ранок',['f000004'])])),
    ]
    for v5data,v4data in cases:validate_memory_journal(same_journal(v5data,v4data),SOURCES)
    # Entity IDs land in the fields v4 keeps them in.
    data=v5(add=[vadd('facts','Ф',['f000005'],['loc1','h']),vadd('character_states','С',['f000004'],['h','loc1'])])
    v4=answer(facts_add=[{**padd('Ф',['f000005']),'participant_ids':['h'],'location_ids':['loc1']}],
        character_states_add=[{**sadd('С',['f000004'],['h']),'location_ids':['loc1']}])
    same_journal(data,v4,ENTITY_BOUNDS)


def test_v5_duplicate_decision():
    assert bad5(v5(vcore()+vcore()[:1]))==[('core[5]','schema')]
    lines=vthreads();assert bad5(v5(threads_=[lines[0],lines[0],lines[1]]))==[('threads[1]','schema')]


def test_v5_missing_decision():
    assert bad5(v5([d for d in vcore() if d['slot']!='clothing']))==[('core.h.clothing','schema')]
    assert bad5(v5(threads_=vthreads()[1:]))==[(f'threads.{T1.claim_id}','schema')]
    assert bad5(v5([]))==[(f'core.h.{s.name}','schema') for s in SLOTS]


def test_v5_unknown_ids():
    one=vcore()[0]
    assert bad5(v5(vcore()+[{**one,'character_id':'zz'}]))==[('core[5]','schema')]
    assert bad5(v5(vcore()+[{**one,'slot':'hat'}]))==[('core[5]','schema')]
    assert bad5(v5(threads_=vthreads()+[{**vthreads()[0],'claim_id':'mc_zzz'}]))==[('threads[2]','schema')]
    assert bad5(v5(add=[vadd('misc','Х',['f000001'])]))==[('add[0]','schema')]
    assert bad5(v5(change=[vchg('delete',MOOD.claim_id,'Х',['f000001'])]))==[('change[0]','schema')]
    # JSON by prompt has no enums: junk values become labelled violations, never exceptions.
    assert bad5(v5(vcore()+[{**one,'character_id':['h']}]))==[('core[5]','schema')]
    assert bad5(v5(vcore()+[{**one,'slot':{'x':1}}]))==[('core[5]','schema')]
    assert bad5(v5(vcore()+[None]))==[('core[5]','schema')]
    assert bad5(v5(threads_=vthreads()+[{**vthreads()[0],'claim_id':None}]))==[('threads[2]','schema')]
    assert bad5(v5(add=['факт',vadd(['facts'],'Х',['f000001'])]))==[('add[0]','schema'),('add[1]','schema')]
    assert bad5(v5(add=[{**vadd('facts','Х',['f000001']),'entity_ids':'h'}]))==[('add[0]','schema')]
    assert bad5(v5(add=[vadd('facts','Х',['f000001'],[['h']])]))==[('add[0]','schema')]
    assert bad5(v5(change=[{'claim_id':MOOD.claim_id,'text':'Х','evidence_ids':['f000001']},7]))==[('change[0]','schema'),('change[1]','schema')]
    # An unknown key in add[i] is refused by the closed-key check (see test_v5_v4_keys_rejected).
    assert bad5(v5(add=[{**vadd('facts','Х',['f000001']),'extra':1}]))==[('add[0]','schema')]
    assert bad5(v5(vcore()[:4]+[{**vcore()[4],'status':'mystery'}]))==[('core[4]','schema')]


def test_v5_entity_split():
    data=v5(add=[vadd('character_states','С',['f000004'],['h','loc1']),vadd('facts','Ф',['f000005'],['h','loc1'])])
    v4,found,_=wire_v5_to_v4(data,ENTITY_BOUNDS)
    assert found==[]
    assert v4['character_states']['add']==[{'text':'С','evidence_ids':['f000004'],'character_ids':['h'],'location_ids':['loc1']}]
    assert v4['facts']['add']==[{'text':'Ф','evidence_ids':['f000005'],'participant_ids':['h'],'location_ids':['loc1']}]
    assert bad5(v5(add=[vadd('facts','Ф',['f000005'],['y'])]),ENTITY_BOUNDS)==[('add[0]','participant_unknown')]
    # A card outside the scene on a state is dropped silently (the v4 grammar could not express it; the quality run
    # of 29.11.2026 lost a scene to scope_unknown on it); an ID in no set is still scope_unknown.
    v4,found,_=wire_v5_to_v4(v5(add=[vadd('character_states','С',['f000004'],['x','h'])]),ENTITY_BOUNDS)
    assert found==[] and v4['character_states']['add'][0]['character_ids']==['h']
    assert bad5(v5(add=[vadd('character_states','С',['f000004'],['x'])]),ENTITY_BOUNDS)==[]
    assert bad5(v5(add=[vadd('character_states','С',['f000004'],['y'])]),ENTITY_BOUNDS)==[('add[0]','scope_unknown')]


def test_v5_labels_mapped():
    adds=[vadd('facts','Ф',['f000001']),vadd('timeline','Т',['f000002']),vadd('facts','Ф2',['f000009'])]
    changes=[vchg('update',MOOD.claim_id,'Ніч',['f000004']),vchg('retire',MOOD.claim_id,'Ранок',['f000099'])]
    assert bad5(v5(add=adds,change=changes))==[('add[2]','evidence_unknown'),('change[1]','evidence_unknown'),('$','target_twice')]
    four=[vadd('timeline','Т',['f000001'])]+[vadd('facts',f'Ф{i}',['f000001']) for i in range(4)]
    assert bad5(v5(add=four))==[('facts.add','add_limit')]


def test_v5_label_text():
    assert [_label(x) for x in ('add[0]','change[2]','core[4]','threads[9]','add')]==[
        'Додавання 1','Зміна 3','Рішення ядра 5','Рішення лінії 10','add']


def test_v5_flashback_only_facts():
    bounds=schema_bounds_v4(PREV,PROSE,['h'],['h'],{},flashback=True)
    assert bad5(v5([],[],add=[vadd('timeline','Т',['f000001'])]),bounds)==[('$','flashback_only_facts')]
    assert bad5(v5([],[],add=[vadd('facts',f'Ф{i}',['f000001']) for i in range(6)]),bounds)==[]


def test_v5_wrong_version():
    assert bad5({**v5(),'schema_version':4})==[('$','wire_version')]
    assert bad5(answer())==[('$','wire_version')]
    assert bad5({**v5(),'schema_version':6})==[('$','schema')]
    assert bad5({**v5(),'schema_version':True})==[('$','schema')]
    assert bad5({**v5(),'extra':[]})==[('$','schema')]
    assert bad5({**v5(),'core':{}})==[('core','schema')]
    assert bad5([])==[('$','schema')]
    assert wire_v5_to_v4(None,BOUNDS)[1]==[('$','schema')]


def test_v5_joined_evidence_split_flag():
    data=v5(vcore(clothing=dec('changed','Пальто',['f000001_f000002'])))
    assert check_v5(data,PREV,BOUNDS)==([],True)
    (event,)=wire_v5_events(data,PREV,'p2',PROSE,BOUNDS).events[len(PREV.events):]
    assert event.supporting_quotes==[PROSE.split('\n')[1]]


def test_v5_scene_character_outside_cast_is_dropped_from_records():
    # Card-less story: no participant_ids in bounds, yet entity_ids offers scene characters.
    assert 'participant_ids' not in BOUNDS
    data=v5(add=[vadd('facts','Ф',['f000005'],['h'])])
    assert wire_v5_to_v4(data,BOUNDS)[0]['facts']['add']==[{'text':'Ф','evidence_ids':['f000005'],'participant_ids':[],'location_ids':[]}]
    (event,)=same_journal(data,answer(facts_add=[padd('Ф',['f000005'])])).events[len(PREV.events):]
    assert event.participant_ids==[]
    assert bad5(v5(add=[vadd('facts','Ф',['f000005'],['y'])]))==[('add[0]','participant_unknown')]
    # With a cast, a scene character outside it is dropped too; a state keeps its character.
    assert wire_v5_to_v4(v5(add=[vadd('timeline','Т',['f000003'],['h','x'])]),{**ENTITY_BOUNDS,'participant_ids':['x']})[0]['timeline']['add'][0]['participant_ids']==['x']
    assert bad5(v5(add=[vadd('character_states','С',['f000004'],['h'])]))==[]


def test_v5_v4_keys_rejected():
    # Closed objects: a v4 tag key beside entity_ids is a schema violation, never silently overwritten.
    for key,value in (('location_ids',['loc1']),('participant_ids',['x']),('character_ids',['h']),('location_ids',['zzz'])):
        for category in ('facts','character_states'):
            data=v5(add=[{**vadd(category,'Х',['f000004']),key:value}])
            assert bad5(data,ENTITY_BOUNDS)==[('add[0]','schema')],(category,key)
    one=vcore()[0]
    assert bad5(v5(vcore()[1:]+[{**one,'location_ids':['loc1']}]))==[('core[4]','schema')]
    assert bad5(v5(threads_=[{**vthreads()[0],'location_ids':[]},vthreads()[1]]))==[('threads[0]','schema')]
    assert bad5(v5(change=[{**vchg('update',MOOD.claim_id,'Ніч',['f000004']),'character_ids':['h']}]))==[('change[0]','schema')]
