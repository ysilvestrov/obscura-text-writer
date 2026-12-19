"""Probe 3: the memory-path shape. One call per scene, after the scene, prose only; closed aspects; code finds conflicts.

Usage: python -I -X utf8 probe3.py <export.json> <model> <out.json>
The call sees the subtree of the scene's top place (all cards under it) with their entries so far, and returns new entries
with an aspect from a closed list. Code then: drops an exact duplicate (same place, aspect, normalized text) or one the model
tied to an existing entry (same_as); flags a conflict when a single-valued aspect of a place gets a second, different text.
"""
import json, re, sys, time, unicodedata
from pathlib import Path
import httpx
from dotenv import dotenv_values

KEY = dotenv_values(r'C:\Projects\text-generator\.env')['OPENROUTER_API_KEY']
URL = 'https://openrouter.ai/api/v1/chat/completions'
ASPECTS = ['планування', 'покриття підлоги', 'стіни', 'стеля', 'вікна', 'двері', 'меблі', 'техніка', 'освітлення', 'оздоблення', 'запах і звук']
SINGLE = {'покриття підлоги', 'стіни', 'стеля'}

SYSTEM = """Ти щойно прочитав сцену книги. Запиши СТАЛУ обстановку місць, яку описує ця сцена.
Стала обстановка лишається між сценами, доки хтось навмисно її не змінить. Аспекти (лише ці): """ + ', '.join(ASPECTS) + """.
«покриття підлоги», «стіни», «стеля» — лише матеріал, покриття чи колір (паркет, плитка, лінолеум; сірі стіни). Килим, доріжка, плінтус, пляма, слід від картини — «оздоблення».
НЕ записуй: речі, які можна взяти в руки й винести (посуд, пляшки, папери, рушники, одяг), де вони лежать, стан (горить, відчинено, чисто), дії, людей, погоду, час доби.
Правила:
- Лише те, що прямо сказано в тексті сцени; нічого не вигадуй і не узагальнюй. Порожній список — нормальна відповідь.
- Місце — ID з переліку МІСЦЯ (найвужче, де деталь справді є: плитка на кухні — кухня, а не весь будинок).
- text — коротко, без назви місця й аспекту: для «покриття підлоги» пиши «світла плитка», для «меблі» — «сірий диван».
- Якщо деталь уже є серед відомостей місця (той самий предмет, хай іншими словами), не додавай її; якщо сцена лише уточнює наявну відомість, вкажи same_as з її ID.
- Якщо сцена описує інакше те, що вже є у відомостях (інше покриття підлоги, інші стіни), однаково запиши, що каже сцена, БЕЗ same_as: розбіжність має побачити автор.
- quote — ДОСЛІВНИЙ підрядок прози сцени, 5–25 слів.
Відповідай ЛИШЕ JSON: {"entries":[{"place":"l1","aspect":"покриття підлоги","text":"...","quote":"...","same_as":null}]}"""


def norm(s):
    s = unicodedata.normalize('NFC', s or '')
    s = re.sub(r'[\u2010-\u2015\u2212-]', '-', s); s = re.sub(r"[’ʼ'`]", "'", s); s = re.sub(r'[«»„“”"*_#]', '', s)
    return re.sub(r'\s+', ' ', s).strip().strip(' .\u2026').lower()


def call(model, messages):
    err = None
    for _ in range(3):
        try:
            r = httpx.post(URL, headers={'Authorization': f'Bearer {KEY}'}, timeout=300, json={
                'model': model, 'messages': messages, 'temperature': 0.2, 'max_tokens': 6000,
                'response_format': {'type': 'json_object'}, 'usage': {'include': True}})
            r.raise_for_status(); d = r.json()
            c = re.sub(r'^```(?:json)?|```$', '', (d['choices'][0]['message']['content'] or '').strip(), flags=re.M).strip()
            return json.loads(c), d.get('usage', {})
        except Exception as e:  # noqa: BLE001
            err = f'{type(e).__name__}: {str(e)[:150]}'; time.sleep(2)
    return {'error': err}, {}


def main(path, model, out):
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    entries, conflicts, dropped, log, cost, errors = [], [], {'duplicate': 0, 'same_as': 0, 'place': 0, 'aspect': 0, 'quote': 0}, [], 0.0, 0
    for n, s in enumerate(data['scenes'], 1):
        if not s['prose'] or not s['locations']: continue
        tops = {p.split(' / ')[0] for p in s['locations']}
        allowed = [p for p in data['catalogue'] if p.split(' / ')[0] in tops]
        lid = {f'l{i+1}': p for i, p in enumerate(allowed)}
        known = {}
        lines = []
        for k, p in lid.items():
            lines.append(f'{k}: {p}')
            for j, e in enumerate(entries):
                if e['path'] == p: lines.append(f'  e{j+1} [{e["aspect"]}] {e["text"]}'); known[f'e{j+1}'] = j
        user = f'МІСЦЯ (місця сцени: {", ".join(s["locations"])}):\n' + '\n'.join(lines) + f'\n\nПРОЗА СЦЕНИ {n}:\n' + s['prose']
        res, usage = call(model, [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': user}])
        cost += float(usage.get('cost') or 0)
        if 'error' in res: errors += 1; log.append({'scene': n, 'error': res['error']}); continue
        added = 0
        log.append({'scene': n, 'raw': res.get('entries', [])})
        for e in res.get('entries', []):
            if e.get('place') not in lid: dropped['place'] += 1; continue
            if e.get('aspect') not in ASPECTS: dropped['aspect'] += 1; continue
            if not e.get('quote') or norm(e['quote']) not in norm(s['prose']): dropped['quote'] += 1; continue
            if e.get('same_as') in known: dropped['same_as'] += 1; continue
            p = lid[e['place']]
            same = [x for x in entries if x['path'] == p and x['aspect'] == e['aspect']]
            if any(norm(x['text']) == norm(e['text']) for x in same): dropped['duplicate'] += 1; continue
            item = {'scene': n, 'path': p, 'aspect': e['aspect'], 'text': e.get('text', ''), 'quote': e['quote']}
            if e['aspect'] in SINGLE and same:
                conflicts.append({'scene': n, 'path': p, 'aspect': e['aspect'], 'new': item['text'], 'quote': e['quote'],
                                  'existing': [(x['scene'], x['text']) for x in same]})
                continue
            entries.append(item); added += 1
        log.append({'scene': n, 'added': added})
        print('scene', n, 'added', added, 'total', len(entries), 'conflicts', len(conflicts), 'cost', round(cost, 4), flush=True)
    result = {'model': model, 'errors': errors, 'cost_usd': round(cost, 4), 'entries_total': len(entries), 'dropped': dropped,
              'conflicts_total': len(conflicts), 'log': log, 'entries': entries, 'conflicts': conflicts}
    Path(out).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({k: v for k, v in result.items() if k not in ('entries', 'conflicts', 'log')}, ensure_ascii=False))


if __name__ == '__main__':
    main(*sys.argv[1:4])
