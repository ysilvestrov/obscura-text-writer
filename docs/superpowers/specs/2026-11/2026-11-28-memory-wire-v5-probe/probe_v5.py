"""Probe: does an array-shaped memory wire (v5 sketch) stay under Anthropic's compiled-grammar limit?

core/threads become arrays of {id, ...} items (Anthropic's advice for dynamic keys); everything else is the product
memory_wire_v4_schema. usage: probe_v5.py MODEL VARIANT:N,S,F,T,C,L ... [--paid]   VARIANT: v4 | v5
Appends one JSON line per point to v5_results.jsonl.
"""
import hashlib
import json
import os
import sys
import time
from decimal import Decimal
from pathlib import Path

WT = Path(os.environ.get('GP_WT', r'C:\tmp\cbp'))
sys.path[:0] = [str(WT / 'scripts'), str(WT / 'src')]

import anthropic  # noqa: E402
from continuity_bench.corpus import ROOT  # noqa: E402
from continuity_bench.ledger import Ledger  # noqa: E402
from continuity_bench.transport import Transport, TransportError  # noqa: E402
from storygen.memory.core import SLOTS, SLOT_REGISTRY_VERSION  # noqa: E402
from storygen.memory.wire_v3 import _object  # noqa: E402
from storygen.memory.wire_v4 import memory_wire_v4_schema  # noqa: E402
sys.path.insert(0, str(Path(__file__).parent))
from metrics import metrics  # noqa: E402

HERE = Path(__file__).parent
START = Decimal(os.environ['GP_START'])
LIMIT = Decimal('0.10')
args = sys.argv[1:]
MODEL, PAID = args[0], '--paid' in args
points = [a for a in args[1:] if not a.startswith('--')]


def hexid(prefix, i, salt):
    return prefix + hashlib.sha256(f'{salt}:{i}'.encode()).hexdigest()[:24]


def bounds(n, s, f, t, c=0, l=0):
    chars = [hexid('ch_', i, 'char') for i in range(max(t, 1))]
    b = {'fragment_ids': [f'f{i:06d}' for i in range(1, f + 1)],
         'mutable': {'character_states': [hexid('mc_', i, 'state') for i in range(s)]},
         'threads': [hexid('mc_', i, 'thread') for i in range(n)],
         'character_ids': chars,
         'tracked': {cid: [x.name for x in SLOTS] for cid in chars[:t]},
         'unestablished': {}, 'day_change': {}, 'slot_registry': SLOT_REGISTRY_VERSION}
    if l:
        b['location_ids'] = [hexid('loc_', i, 'loc') for i in range(l)]
    if c:
        b['participant_ids'] = [hexid('ch_', i, 'part') for i in range(c)]
    return b


def v5_schema(b):
    schema = memory_wire_v4_schema(b)
    props = schema['properties']
    evidence = {'type': 'array', 'minItems': 0, 'maxItems': 3, 'items': {'type': 'string'}}
    text = {'type': 'string'}
    threads = b['threads']
    props['threads'] = {'type': 'array', 'minItems': len(threads), 'maxItems': len(threads), 'items': _object({
        'claim_id': {'type': 'string', 'enum': list(threads)} if threads else text,
        'status': {'type': 'string', 'enum': ['open', 'closed']}, 'resolution': text, 'evidence_ids': evidence})}
    tracked = b['tracked']
    count = sum(len(v) for v in tracked.values())
    slots = sorted({name for names in tracked.values() for name in names})
    props['core'] = {'type': 'array', 'minItems': count, 'maxItems': count, 'items': _object({
        'character_id': {'type': 'string', 'enum': list(tracked)} if tracked else text,
        'slot': {'type': 'string', 'enum': slots} if slots else text,
        'status': {'type': 'string', 'enum': ['unchanged', 'changed', 'unknown', 'introduced']},
        'text': text, 'evidence_ids': evidence, 'reason': text})}
    return schema


ledger = Ledger(ROOT / 'spend.json')
tr = Transport(MODEL, ledger, HERE / 'v5_cache', None if PAID else type('N', (), {'complete': lambda *a, **k: (_ for _ in ()).throw(SystemExit('dry'))})(),
               max_output_tokens=64, billing_dir=ROOT / 'billing')
for p in points:
    variant, spec = p.split(':')
    pad = 0
    if '+' in variant:
        variant, pad = variant.split('+'); pad = int(pad)
    n, s, f, t, c, l = [int(x) for x in spec.split(',')]
    b = bounds(n, s, f, t, c, l)
    schema = memory_wire_v4_schema(b) if variant == 'v4' else v5_schema(b)
    if variant in ('v5m', 'v5mn', 'v5c'):
        # v5m: participant_ids + location_ids of fact/thread/timeline adds become one entity_ids enum;
        # v5mn additionally drops location_ids from character_states.add.
        entities = list(b.get('participant_ids', ())) + list(b.get('location_ids', ()))
        props = schema['properties']
        for group in ('facts', 'open_threads', 'timeline'):
            item = props[group]['properties']['add']['items']
            had = [k for k in ('participant_ids', 'location_ids') if k in item['properties']]
            for k in had:
                del item['properties'][k]
            if had:
                item['properties']['entity_ids'] = {'type': 'array', 'items': {'type': 'string', 'enum': entities}}
            item['required'] = list(item['properties'])
        if variant in ('v5mn', 'v5c'):
            item = props['character_states']['properties']['add']['items']
            item['properties'].pop('location_ids', None)
            item['required'] = list(item['properties'])
    enum_decisions = variant == 'v6e'
    if variant == 'v6e': variant = 'v6'
    if variant in ('v5c', 'v6'):
        # v5c: v5mn + character_states update/retire merged into one `change` list with an action enum.
        # v6: one `add` list for every category (category enum, entity_ids = characters + cast + places) and one
        # `change` list; the per-category limits move server-side.
        props = schema['properties']
        states = b['mutable']['character_states']
        frag = {'type': 'array', 'items': {'type': 'string', 'enum': b['fragment_ids']}}
        change = {'type': 'array', 'items': _object({'action': {'type': 'string', 'enum': ['update', 'retire']},
            'claim_id': {'type': 'string', 'enum': states} if states else {'type': 'string'},
            'text': {'type': 'string'}, 'evidence_ids': frag})}
        if variant == 'v5c':
            st = props['character_states']['properties']
            del st['update'], st['retire']
            st['change'] = change
            props['character_states']['required'] = list(st)
        else:
            entities = list(b['character_ids']) + list(b.get('participant_ids', ())) + list(b.get('location_ids', ()))
            add = {'type': 'array', 'items': _object({
                'category': {'type': 'string', 'enum': ['facts', 'character_states', 'open_threads', 'timeline']},
                'text': {'type': 'string'}, 'evidence_ids': frag,
                'entity_ids': {'type': 'array', 'items': {'type': 'string', 'enum': entities}}})}
            if enum_decisions:
                for k in ('core', 'threads'):
                    props[k]['items']['properties']['evidence_ids'] = frag
                variant = 'v6e'
            schema = _object({'schema_version': props['schema_version'], 'core': props['core'],
                'threads': props['threads'], 'add': add, 'change': change})
    if pad and variant in ('v6', 'v6e'):
        item = schema['properties']['add']['items']
        for i in range(pad):
            item['properties'][f'pad{i}'] = {'type': 'array', 'items': {'type': 'string', 'enum': ['a', 'b']}}
        item['required'] = list(item['properties'])
        variant = f'{variant}+{pad}'; pad = 0
    if pad:
        # Headroom probe: extra enum arrays, one per add group in turn (the same shape as entity_ids).
        groups = ['facts', 'open_threads', 'timeline']
        for i in range(pad):
            item = schema['properties'][groups[i % 3]]['properties']['add']['items']
            item['properties'][f'pad{i}'] = {'type': 'array', 'items': {'type': 'string', 'enum': ['a', 'b']}}
            item['required'] = list(item['properties'])
        variant = f'{variant}+{pad}'
    sent = anthropic.transform_schema(schema)
    rec = {'model': MODEL, 'variant': variant, 'N': n, 'S': s, 'F': f, 'T': t, 'C': c, 'L': l,
           'schema_bytes': len(json.dumps(sent)), **metrics(sent)}
    if not PAID:
        print(json.dumps(rec))
        continue
    body = tr._body('scene_plan', 'Return JSON.', 'Fill the schema minimally.', schema, None)
    est = tr._estimate(body)
    spent = ledger.spent()
    if spent - START + est > LIMIT:
        print('BUDGET STOP', spent - START, est)
        break
    n_before = len(ledger.entries())
    t0 = time.time()
    try:
        tr.call('scene_plan', 'Return JSON.', 'Fill the schema minimally.', schema, f'grammar-probe-v5:{MODEL}:{p}',
                salt=str(time.time()))
        rec['result'] = 'ok'
    except TransportError as exc:
        msg = str(exc)
        rec['result'] = 'grammar_400' if 'grammar' in msg or 'too complex' in msg else 'other_error'
        rec['error'] = msg.encode('ascii', 'replace').decode()
    rec['secs'] = round(time.time() - t0, 2)
    new = ledger.entries()[n_before:]
    rec['usd'] = str(sum((Decimal(e['usd']) for e in new), Decimal(0)))
    rec['prompt_tokens'] = sum(e['prompt_tokens'] for e in new)
    if rec['result'] != 'grammar_400' and rec['prompt_tokens'] > 0:
        rec['result'] = 'accepted'
    rec['spent_since_start'] = str(ledger.spent() - START)
    print(json.dumps(rec))
    with (HERE / 'v5_results.jsonl').open('a', encoding='utf-8') as fh:
        fh.write(json.dumps(rec) + '\n')
