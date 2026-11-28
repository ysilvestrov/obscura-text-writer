"""Shared fake model responses for the memory wires (v3, v4 and v5)."""
import json

GROUPS={'facts':('add',),'timeline':('add',),
    'character_states':('add','update','retire'),'open_threads':('add','update','retire')}


def v3_response(**groups) -> str:
    """Build a v3 answer; keyword `<category>_<action>` takes a list of wire items, absent groups stay empty."""
    data={'schema_version':3}
    for category,actions in GROUPS.items():
        data[category]={action:list(groups.pop(f'{category}_{action}',())) for action in actions}
    if groups:raise TypeError(f'Невідомі групи: {sorted(groups)}')
    return json.dumps(data,ensure_ascii=False)


V4_GROUPS={'facts':('add',),'timeline':('add',),'character_states':('add','update','retire'),'open_threads':('add',)}


def v4_response(core=None,threads=None,**groups) -> str:
    """Build a v4 answer: `core`/`threads` decisions as given (default empty), groups as in v3_response."""
    data={'schema_version':4,'core':dict(core or {}),'threads':dict(threads or {})}
    for category,actions in V4_GROUPS.items():
        data[category]={action:list(groups.pop(f'{category}_{action}',())) for action in actions}
    if groups:raise TypeError(f'Невідомі групи: {sorted(groups)}')
    return json.dumps(data,ensure_ascii=False)


def v5_response(core=(),threads=(),add=(),change=()) -> str:
    """Build a v5 answer: decision arrays, one mixed `add` list and one `change` list, all default empty."""
    return json.dumps({'schema_version':5,'core':list(core),'threads':list(threads),'add':list(add),'change':list(change)},
        ensure_ascii=False)


def core_unchanged(*character_ids) -> dict:
    """Core decisions answering `unchanged` for every registry slot of each tracked character."""
    from storygen.memory.core import SLOTS
    return {cid:{s.name:{'status':'unchanged','text':'','evidence_ids':[],'reason':''} for s in SLOTS} for cid in character_ids}


def threads_open(*claim_ids) -> dict:
    """Thread decisions keeping every listed active thread open."""
    return {claim_id:{'status':'open','resolution':'','evidence_ids':[]} for claim_id in claim_ids}


def custom_v4(repo, story_id, settings):
    """`settings` with a custom memory prompt /4: after #365 the only producer of v4 answers next to the built-in v5."""
    from storygen.domain import PromptContract
    prompt=repo.save_version(story_id,None,'prompt','Власний промпт пам’яті.',[],
        prompt_contract=PromptContract(stage='memory',mode='evidence_delta',schema_version=4))
    return settings.model_copy(update={'prompt_version_id':prompt.id})


def v4_to_v5(raw: str) -> str:
    """The v5 answer equivalent to a v4 one: decisions as rows, groups as one `add` list with `entity_ids` and one `change`."""
    data=json.loads(raw)
    core=[{'character_id':cid,'slot':slot,**decision} for cid,slots in data['core'].items() for slot,decision in slots.items()]
    threads=[{'claim_id':claim_id,**decision} for claim_id,decision in data['threads'].items()]
    add=[{'category':category,'text':item['text'],'evidence_ids':item['evidence_ids'],
          'entity_ids':[*item.get('character_ids',()),*item.get('participant_ids',()),*item.get('location_ids',())]}
         for category in V4_GROUPS for item in data[category]['add']]
    change=[{'action':action,**item} for action in ('update','retire') for item in data['character_states'][action]]
    return v5_response(core,threads,add,change)


def memory_answer(context, threads=None, **groups) -> str:
    """Answer in the wire of a captured memory context (v5 for the built-in prompt, v4 for a custom /4 one):
    `unchanged` core and `open` threads from its bounds (`threads` overrides decisions by claim_id), groups given in the
    v4 keyword form of v4_response."""
    bounds=json.loads(context.fragments['memory_schema_bounds'])
    raw=v4_response(core_unchanged(*bounds['tracked']),{**threads_open(*bounds['threads']),**(threads or {})},**groups)
    return v4_to_v5(raw) if context.fragments.get('memory_wire_version')=='5' else raw
