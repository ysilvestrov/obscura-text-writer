"""Проба: чи відрізняє модель доповнення від суперечності.
python -I -X utf8 probe.py <cases.py> <out.json> <cap $> <model>...   (по 3 прогони на випадок)"""
import json, runpy, sys, time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import httpx
from dotenv import dotenv_values
KEY = dotenv_values(r'C:\Projects\text-generator\.env')['OPENROUTER_API_KEY']
SYSTEM = '''Ти звіряєш відомості про сталу обстановку місця. Є НАЯВНІ відомості одного аспекту й НОВА відомість із прози тієї самої сцени книги.
Обери relation:
- same — нова нічого не додає: каже те саме іншими словами або загальніше;
- adds — нова додає ознаку чи предмет, і всі наявні відомості водночас лишаються правдою;
- contradicts — нова й одна з наявних не можуть бути правдою водночас про те саме місце;
- unsure — з тексту цього не видно.
Дві різні ознаки чи два предмети в одному місці сумісні. contradicts обирай лише тоді, коли можеш назвати, що саме не збігається.
target — номер наявної відомості, якої стосується same чи contradicts, інакше null.
Відповідай ЛИШЕ JSON: {"reason":"до 15 слів","relation":"same|adds|contradicts|unsure","target":1}'''
SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['reason', 'relation', 'target'], 'properties': {
    'reason': {'type': 'string'}, 'relation': {'enum': ['same', 'adds', 'contradicts', 'unsure']}, 'target': {'type': ['integer', 'null']}}}
spent = 0.0


def ask(model, case):
    global spent
    aspect, old, new, quote, _ = case
    if spent > cap:
        return 'CAP'
    user = f'Аспект: {aspect}\nНАЯВНІ:\n' + '\n'.join(f'{i}. {t}' for i, t in enumerate(old, 1)) + f'\nНОВА: {new}\nЦитата: «{quote}»'
    body = {'model': model, 'temperature': 0.2, 'max_tokens': 1500, 'usage': {'include': True}, 'reasoning': {'enabled': False},
            'messages': [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': user}],
            'response_format': {'type': 'json_schema', 'json_schema': {'name': 'relation', 'strict': True, 'schema': SCHEMA}}}
    error = ''
    for wait in (0, 3, 10):
        time.sleep(wait)
        try:
            r = httpx.post('https://openrouter.ai/api/v1/chat/completions', json=body, timeout=120,
                           headers={'Authorization': f'Bearer {KEY}'})
            d = r.json()
            spent += float((d.get('usage') or {}).get('cost') or 0)
            text = d['choices'][0]['message']['content']
            return json.loads(text[text.index('{'):text.rindex('}') + 1])['relation']
        except Exception as e:
            error = f'{type(e).__name__} {r.status_code if "r" in locals() else ""}'
    return 'ERROR ' + error


cases = runpy.run_path(sys.argv[1])['CASES']
cap = float(sys.argv[3])
result = {}
for model in sys.argv[4:]:
    with ThreadPoolExecutor(6) as pool:
        got = list(pool.map(lambda c: ask(model, c), [c for c in cases for _ in range(3)]))
    rows = [got[i * 3:i * 3 + 3] for i in range(len(cases))]
    result[model] = rows
    flat = [(c, a) for c, row in zip(cases, rows) for a in row]
    safe = [(c, a) for c, a in flat if 'contradicts' not in c[4]]
    real = [(c, a) for c, a in flat if 'contradicts' in c[4]]
    print(f'== {model}: правильно {sum(a in c[4] for c, a in flat)}/{len(flat)}; хибна суперечність {sum(a == "contradicts" for _, a in safe)}/{len(safe)}; '
          f'суперечність знайдено {sum(a == "contradicts" for _, a in real)}/{len(real)}; unsure {sum(a == "unsure" for _, a in flat)}; збої {sum(a.startswith(("ERROR", "CAP")) for _, a in flat)}')
    for c, row in zip(cases, rows):
        if any(a not in c[4] for a in row):
            print('  ', c[0], c[1], '->', c[2], '| треба', sorted(c[4]), '| дано', dict(Counter(row)))
print(f'витрачено {spent:.4f} $')
json.dump(result, open(sys.argv[2], 'w', encoding='utf8'), ensure_ascii=False, indent=1)
