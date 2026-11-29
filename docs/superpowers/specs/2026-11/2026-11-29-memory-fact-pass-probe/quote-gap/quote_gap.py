"""Запуск: python quote_gap.py <робоча копія> <вихідний .jsonl>. Скільки очікуваних фактів процитовано в доказах нових записів, але не сказано в тексті запису (без мережі, з кешу)."""
import importlib.util, json, sys
sys.stdout.reconfigure(encoding='utf-8')
from pathlib import Path
HERE = Path(__file__).resolve().parent
p = HERE.parent / 'pass_probe.py'
s = importlib.util.spec_from_file_location('pp', p); m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
w = m.Path(sys.argv[1]); VID = '7e947b99ce99'
pr = m.probe; norm = pr.normalize; corp = pr.corpus()
off = pr.transport_mod.Transport(pr.HAIKU, m.Ledger(w / 'spend.json'), w / 'cache', pr.Offline(), billing_dir=w / 'billing')
role = pr.role_for(off)
assert m.pass_id() == VID

def cited(fact_quote, events):
    nq = norm(fact_quote)
    for e in events:
        for q in [e.quote or '', *e.supporting_quotes]:
            nqq = norm(q)
            if nqq and (nq in nqq or nqq in nq or nq[:50] in nqq):
                return True
    return False

out = []
for scope in m.SCOPES:
    build, by_scene = m.targets(scope, corp)
    recs = pr.capture(w, build, set(by_scene), corp)
    verdicts = {(v['scene'], v['rep']): v for v in map(json.loads, (m.JUDGE / f'{scope}-{VID}-verdicts.jsonl').read_text(encoding='utf-8').splitlines())}
    for scene_id, facts in sorted(by_scene.items()):
        rec = recs[scene_id]
        request, base = pr.request_for(rec, 'V0', role)
        for rep in range(m.REPEATS):
            events = {}
            for kind, system, label, salt in (('v0', base, f'probe-facts:V0:{scene_id}', f'probe:V0:rep{rep}'),
                                              ('pass', m.pass_system(base), f'pass-facts:{VID}:{scene_id}', f'pass:{VID}:rep{rep}')):
                reply = off.call('memory', system, request.user, None, label, fragments=request.fragments, salt=salt, settings=role)
                try:
                    with m.pass_limit() if kind == 'pass' else m.contextlib.nullcontext():
                        j = m.mirror.parse_answer(role, request, rec.past, rec.sources, reply, scene_id, rec.text, rec.item.heads['prose'])
                    new = j.events[len(rec.past.events):]
                    if kind == 'pass':
                        keep = {r['text'] for r in m.split_records(new, 'pass', reply)[0]}
                        new = [e for e in new if e.text in keep]
                    events[kind] = new
                except Exception:
                    events[kind] = []
            v = verdicts[(scene_id, rep)]
            for f in facts:
                fv = v['facts'][f['key']]
                if fv['already_in_memory']:
                    continue
                allev = events['v0'] + events['pass']
                kw_text = any(pr.has_rule(e.text, f['rule']) for e in allev)
                kw_quote = any(pr.has_rule(' '.join([e.quote or '', *e.supporting_quotes]), f['rule']) for e in allev)
                out.append({'scope': scope, 'scene': scene_id, 'rep': rep, 'key': f['key'],
                            'present': fv['present'], 'cited_v0': cited(f['quote'], events['v0']),
                            'cited_pass': cited(f['quote'], events['pass']), 'cited_any': cited(f['quote'], allev),
                            'v0_present': fv['present'] and 'v0' in fv['sources'],
                            'kw_text': kw_text, 'kw_quote_only': kw_quote and not kw_text,
                            'kw_text_v0': any(pr.has_rule(e.text, f['rule']) for e in events['v0']),
                            'kw_quote_only_v0': any(pr.has_rule(' '.join([e.quote or '', *e.supporting_quotes]), f['rule']) for e in events['v0']) and not any(pr.has_rule(e.text, f['rule']) for e in events['v0'])})
(m.Path(sys.argv[2])).write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in out), encoding='utf-8')
print('rows', len(out))


def table(rows, classes):
    """Підсумок за наборами; classes — ручна класифікація процитованих пропусків (classification.json)."""
    for scope in m.SCOPES:
        r = [x for x in rows if x['scope'] == scope]
        gap = [x for x in r if not x['present'] and x['cited_any']]
        same = [x for x in gap if classes.get(f"{scope}|{x['key']}") == 'same-fact']
        print(scope, 'absent', sum(not x['present'] for x in r), 'cited', len(gap), 'same-fact', len(same),
              'other', len(gap) - len(same), 'not-cited', sum(not x['present'] and not x['cited_any'] for x in r))


table(out, json.loads((HERE / 'classification.json').read_text(encoding='utf-8'))['classes'])
