"""Проба: одна відповідь моделі на всі нові відомості сцени (вигадані випадки з cases.py першої проби).
python -I -X utf8 batch_probe.py <cases.py> <out.json> <cap $> <model>...   (по 3 прогони; сцени по 8 випадків, порядок перемішано)"""
import json, random, runpy, sys, time
from concurrent.futures import ThreadPoolExecutor
import httpx
from dotenv import dotenv_values
KEY = dotenv_values(r'C:\Projects\text-generator\.env')['OPENROUTER_API_KEY']
SYSTEM = '''Ти звіряєш відомості про сталу обстановку місць. Для кожної НОВОЇ відомості з прози сцени дано НАЯВНІ відомості того самого місця й аспекту.
Для кожної нової обери relation:
- same — нова нічого не додає: каже те саме іншими словами або загальніше;
- adds — нова додає ознаку чи предмет, і всі наявні відомості водночас лишаються правдою;
- contradicts — нова й хоча б одна з наявних не можуть бути правдою водночас про те саме місце;
- unsure — з тексту цього не видно.
Дві різні ознаки чи два предмети в одному місці сумісні. contradicts обирай лише тоді, коли можеш назвати, що саме не збігається.
targets — номери наявних, яких стосується same чи contradicts, інакше порожній список. Пари між собою не порівнюй.
Відповідай ЛИШЕ JSON: {"items":[{"n":1,"reason":"до 15 слів","relation":"same|adds|contradicts|unsure","targets":[1]}]}, рівно один запис на кожну нову.'''
ITEM = {'type': 'object', 'additionalProperties': False, 'required': ['n', 'reason', 'relation', 'targets'], 'properties': {
    'n': {'type': 'integer'}, 'reason': {'type': 'string'}, 'relation': {'enum': ['same', 'adds', 'contradicts', 'unsure']},
    'targets': {'type': 'array', 'items': {'type': 'integer'}}}}
SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['items'], 'properties': {'items': {'type': 'array', 'items': ITEM}}}
spent = 0.0
cases = runpy.run_path(sys.argv[1])['CASES']
cap = float(sys.argv[3])


def ask(job):
    global spent
    model, ids = job
    if spent > cap:
        return {'error': 'CAP'}
    user = '\n\n'.join(f'{n}. Аспект: {cases[i][0]}\nНАЯВНІ:\n' + '\n'.join(f'  {k}) {t}' for k, t in enumerate(cases[i][1], 1))
                       + f'\nНОВА: {cases[i][2]}\nЦитата: «{cases[i][3]}»' for n, i in enumerate(ids, 1))
    body = {'model': model, 'temperature': 0.2, 'max_tokens': 3000, 'usage': {'include': True}, 'reasoning': {'enabled': False},
            'messages': [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': user}],
            'response_format': {'type': 'json_schema', 'json_schema': {'name': 'relations', 'strict': True, 'schema': SCHEMA}}}
    error = ''
    for wait in (0, 3, 10):
        time.sleep(wait)
        try:
            d = httpx.post('https://openrouter.ai/api/v1/chat/completions', json=body, timeout=90, headers={'Authorization': f'Bearer {KEY}'}).json()
            spent += float((d.get('usage') or {}).get('cost') or 0)
            text = d['choices'][0]['message']['content']
            rows = json.loads(text[text.index('{'):text.rindex('}') + 1])['items']
            if sorted(r['n'] for r in rows) != list(range(1, len(ids) + 1)):
                error = 'неповна відповідь'
                continue
            return {ids[r['n'] - 1]: [r['relation'], r['targets']] for r in rows}
        except Exception as e:
            error = type(e).__name__
    return {'error': error}


result = {}
for model in sys.argv[4:]:
    jobs = []
    for run in range(3):
        order = list(range(len(cases)))
        random.Random(run).shuffle(order)
        jobs += [(model, order[k:k + 8]) for k in range(0, len(order), 8)]
    with ThreadPoolExecutor(6) as pool:
        got = list(pool.map(ask, jobs))
    flat = [(cases[i], v[0]) for g in got if 'error' not in g for i, v in g.items()]
    safe = [(c, a) for c, a in flat if 'contradicts' not in c[4]]
    real = [(c, a) for c, a in flat if 'contradicts' in c[4]]
    print(f'== {model}: запитів {len(jobs)}, збоїв {sum("error" in g for g in got)}; правильно {sum(a in c[4] for c, a in flat)}/{len(flat)}; '
          f'хибна суперечність {sum(a == "contradicts" for _, a in safe)}/{len(safe)}; знайдено {sum(a == "contradicts" for _, a in real)}/{len(real)}')
    for c, a in flat:
        if a not in c[4]:
            print('  ', c[0], c[1], '->', c[2], '| треба', sorted(c[4]), '| дано', a)
    result[model] = [{str(k): v for k, v in g.items()} for g in got]
print(f'витрачено {spent:.4f} $')
json.dump(result, open(sys.argv[2], 'w', encoding='utf8'), ensure_ascii=False)
