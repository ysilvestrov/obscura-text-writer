"""Location-entries probe: can a cheap model pull the PERMANENT setting of places from prose and plan, and flag conflicts?

Usage: python -I probe.py <export.json> <model> <group_words> <max_tokens> <out.json>
Reads OPENROUTER_API_KEY from C:/Projects/text-generator/.env; never prints it.
Scenes go in order, in word-budget groups; the catalogue of places carries the entries found so far (e<N>), so the model can
skip duplicates and report a conflict between a new scene and an earlier entry. Each entry and conflict must quote the scene
verbatim; the quote is checked as a normalized substring of that scene's prose or plan.
"""
import json, re, sys, time, unicodedata
from pathlib import Path
import httpx
from dotenv import dotenv_values

KEY = dotenv_values(r'C:\Projects\text-generator\.env')['OPENROUTER_API_KEY']
URL = 'https://openrouter.ai/api/v1/chat/completions'

SYSTEM = """Ти читаєш книгу групами сцен і складаєш картки МІСЦЬ: сталу обстановку кожного місця.
Стала обстановка — те, що лишається між сценами, доки хтось навмисно не змінить: планування, розмір, підлога, стіни, стеля, вікна й вид з них, двері, вбудовані й великі меблі, техніка, освітлення як устаткування, характерний запах чи звук місця.
НЕ записуй: речі, які можна взяти в руки й винести (склянки, пляшки, посуд, папери, рушники, одяг, бирки), де вони лежать, стан (горить, відчинено, чисто), що хтось зробив, хто де стоїть, погоду, час доби, стан людей.
Правила:
- Лише те, що є в тексті сцени (проза або план); нічого не вигадуй і не узагальнюй.
- Одна відомість — одна деталь, коротко, теперішнім часом, з назвою місця не треба («Підлога — світла плитка»).
- Місце вказуй ID з каталогу (l1). Дивись на ВСІ місця, де відбувається дія сцени, зокрема ті, куди персонажі переходять, навіть якщо їх немає серед «Місць сцени». Якщо місця немає в каталозі, пропусти деталь.
- До кожної відомості — ДОСЛІВНА цитата з тексту сцени (точний підрядок, 5–25 слів) і source: "prose" або "plan".
- Якщо така відомість уже є в каталозі (e3) — не повторюй її.
- Якщо текст сцени СУПЕРЕЧИТЬ відомості каталогу ТОГО САМОГО місця (інша підлога, інші стіни, інші меблі на тому самому місці) — додай conflict з дослівною цитатою; різні місця не суперечать одне одному.
- Текст відомості починай з предмета: «Підлога — плитка», «Вікно — з видом на місто».
Відповідай ЛИШЕ JSON:
{"entries":[{"place":"l1","scene":"s3","text":"...","source":"prose","quote":"..."}],
 "conflicts":[{"entry":"e2","scene":"s5","quote":"...","note":"..."}]}"""


def norm(s):
    s = unicodedata.normalize('NFC', s)
    s = re.sub(r'[\u2010-\u2015\u2212-]', '-', s)
    s = re.sub(r"[’ʼ'`]", "'", s)
    s = re.sub(r'[«»„“”"]', '"', s)
    s = re.sub(r'[*_#]', '', s)
    s = re.sub(r'\s+', ' ', s).strip()
    return s.strip(' ."\u2026').lower()


def call(model, messages, max_tokens):
    err = None
    for attempt in range(2):
        try:
            r = httpx.post(URL, headers={'Authorization': f'Bearer {KEY}'}, timeout=300, json={
                'model': model, 'messages': messages, 'temperature': 0.2, 'max_tokens': int(max_tokens),
                'response_format': {'type': 'json_object'}, 'usage': {'include': True}})
            r.raise_for_status(); d = r.json()
            content = re.sub(r'^```(?:json)?|```$', '', (d['choices'][0]['message']['content'] or '').strip(), flags=re.M).strip()
            return json.loads(content), d.get('usage', {})
        except Exception as e:  # noqa: BLE001
            err = f'{type(e).__name__}: {str(e)[:200]} raw={str(locals().get("d", ""))[:300]}'
            time.sleep(2)
    return {'error': err}, {}


def main(path, model, budget, max_tokens, out):
    budget = int(budget)
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    cat = data['catalogue']; lid = {f'l{i+1}': p for i, p in enumerate(cat)}
    scenes = data['scenes']
    groups, cur, words = [], [], 0
    for i, s in enumerate(scenes):
        w = len((s['prose'] + s['plan']).split())
        if cur and words + w > budget:
            groups.append(cur); cur, words = [], 0
        cur.append(i); words += w
    if cur: groups.append(cur)
    entries, conflicts, cost, errors, bad = [], [], 0.0, 0, {'place': 0, 'scene': 0, 'quote': 0}
    for g in groups:
        lines = []
        for k, p in lid.items():
            lines.append(f'{k}: {p}')
            for j, e in enumerate(entries):
                if e['place'] == k: lines.append(f'  e{j+1}: {e["text"]}')
        body = []
        for i in g:
            s = scenes[i]
            body.append(f'### s{i+1}: {s["title"]}\nМісця сцени: {", ".join(s["locations"]) or "—"}\n#### План\n{s["plan"]}\n#### Проза\n{s["prose"] or "(прози ще немає)"}')
        user = 'КАТАЛОГ МІСЦЬ:\n' + '\n'.join(lines) + '\n\nСЦЕНИ:\n\n' + '\n\n'.join(body)
        res, usage = call(model, [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': user}], max_tokens)
        cost += float(usage.get('cost') or 0)
        if 'error' in res: errors += 1; print('group error', g, res['error']); continue
        for e in res.get('entries', []):
            sc = e.get('scene', '')
            idx = int(sc[1:]) - 1 if re.fullmatch(r's\d+', sc or '') else -1
            if e.get('place') not in lid: bad['place'] += 1; continue
            if idx not in g: bad['scene'] += 1; continue
            src = scenes[idx]['plan'] if e.get('source') == 'plan' else scenes[idx]['prose']
            ok = bool(e.get('quote')) and norm(e['quote']) in norm(src)
            ok = ok or (bool(e.get('quote')) and norm(e['quote']) in norm(scenes[idx]['plan'] + ' ' + scenes[idx]['prose']))
            if not ok: bad['quote'] += 1
            entries.append({'place': e['place'], 'path': lid[e['place']], 'scene': idx + 1, 'text': e.get('text', ''),
                            'source': e.get('source'), 'quote': e.get('quote', ''), 'grounded': ok})
        for c_ in res.get('conflicts', []):
            m = re.fullmatch(r'e(\d+)', c_.get('entry', '') or '')
            ref = entries[int(m.group(1)) - 1] if m and int(m.group(1)) <= len(entries) else None
            conflicts.append({**c_, 'entry_text': ref['text'] if ref else None, 'entry_path': ref['path'] if ref else None})
        print('group', [i + 1 for i in g], 'entries', len(entries), 'conflicts', len(conflicts), 'cost', round(cost, 4), flush=True)
    result = {'model': model, 'group_words': int(budget), 'groups': len(groups), 'errors': errors, 'cost_usd': round(cost, 4),
              'entries_total': len(entries), 'ungrounded': sum(1 for e in entries if not e['grounded']), 'rejected': bad,
              'by_source': {s: sum(1 for e in entries if e['source'] == s) for s in ('prose', 'plan')},
              'entries': entries, 'conflicts': conflicts}
    Path(out).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({k: v for k, v in result.items() if k not in ('entries', 'conflicts')}, ensure_ascii=False))


if __name__ == '__main__':
    main(*sys.argv[1:6])
