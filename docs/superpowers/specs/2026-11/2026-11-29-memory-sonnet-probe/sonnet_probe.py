"""Проба Sonnet 5.5 для пам'яті (специфікація 2026-11-29-memory-sonnet-probe-design.md).

Записи Haiku (V0 і прохід) відтворюються з кешу робочої копії PR #370/#373 і звіряються з results.jsonl PR #373;
Sonnet — платні виклики з тим самим запитом і межею бюджету.

Запуск із кореня репозиторію (.venv проєкту):
    python <цей файл> --work <тека> --check | --plan | --paid | --pack-judge OUT --scope S | --ingest ANSWER --scope S
                      | --report
"""
import argparse
import contextlib
import importlib.util
import json
import math
import random
from decimal import Decimal
from pathlib import Path

APP = Path(__file__).resolve().parent
_PASS_FILE = APP.parent / '2026-11-29-memory-fact-pass-probe' / 'pass_probe.py'
_spec = importlib.util.spec_from_file_location('fact_pass_probe', _PASS_FILE)
pp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pp)  # тут же — перевірка джерела стенда й заборона завантаження (probe.py)

probe = pp.probe
mirror = pp.mirror
transport_mod = pp.transport_mod
Ledger = pp.Ledger

SONNET = 'claude-sonnet-5-5'
EFFORT = 'medium'
PASS_VID = '7e947b99ce99'
LIMIT = Decimal('4.5')
REPEATS = 3
RESULTS = APP / 'results.jsonl'
JUDGE = APP / 'judge'
SOURCES = ('haiku_v0', 'haiku_pass', 'sonnet_v0', 'sonnet_pass')
SCOPE_SOURCES = {'patches': ('haiku_v0', 'sonnet_v0'), 'control_new': SOURCES}
PATCH_SCENES = ('anne1-002', 'anne1-004', 'anne1-007', 'anne1-012', 'anne1-025')
CONTROL_SCENES = ('anne1-011', 'anne1-018', 'anne1-027', 'anne2-003', 'anne2-012', 'anne2-030')
SCOPE_SCENES = {'patches': PATCH_SCENES, 'control_new': CONTROL_SCENES}
DELTA = 0.10
HAIKU_PR373 = {'haiku_v0': {'patches': '1 з 5', 'control_new': 0.099}, 'haiku_pass': {'control_new': 0.469}}


def pairs() -> list[tuple[str, str, str]]:
    """(scope, scene, source) усіх вимірів проби."""
    return [(scope, scene, source) for scope in ('patches', 'control_new')
            for scene in SCOPE_SCENES[scope] for source in SCOPE_SOURCES[scope]]


def rep_major(items: list, repeats: int) -> list[tuple]:
    return [(item, rep) for rep in range(repeats) for item in items]


def salt_label(source: str, scene: str, rep: int) -> tuple[str, str]:
    return {
        'haiku_v0': (f'probe-facts:V0:{scene}', f'probe:V0:rep{rep}'),
        'haiku_pass': (f'pass-facts:{PASS_VID}:{scene}', f'pass:{PASS_VID}:rep{rep}'),
        'sonnet_v0': (f'sonnet-facts:V0:{scene}', f'sonnet:V0:rep{rep}'),
        'sonnet_pass': (f'sonnet-facts:{PASS_VID}:{scene}', f'sonnet:pass:{PASS_VID}:rep{rep}'),
    }[source]


class Setup:
    """Відтворення сцен, транспорти й ролі обох моделей."""

    def __init__(self, work: Path, paid: bool):
        probe.prepare_work(work)
        if pp.pass_id() != PASS_VID:
            raise SystemExit(f'pass_id {pp.pass_id()} ≠ {PASS_VID}: pass.txt PR #373 змінено')
        self.corp = probe.corpus()
        self.facts = {scope: pp.targets(scope, self.corp)[1] for scope in SCOPE_SCENES}
        for scope, scenes in SCOPE_SCENES.items():
            if not set(scenes) <= set(self.facts[scope]):
                raise SystemExit(f'{scope}: сцени {sorted(set(scenes) - set(self.facts[scope]))} без фактів')
        self.recs = {**probe.capture(work, probe.PATCH_BUILD, set(PATCH_SCENES), self.corp),
                     **probe.capture(work, probe.CONTROL_BUILD, set(CONTROL_SCENES), self.corp)}
        if paid:
            transport_mod.load_env_key()
        self.ledger = Ledger(work / 'spend.json')
        self.haiku = transport_mod.Transport(probe.HAIKU, self.ledger, work / 'cache', probe.Offline(),
                                             billing_dir=work / 'billing')
        self.sonnet = transport_mod.Transport(SONNET, self.ledger, work / 'cache', None if paid else probe.Offline(),
                                              effort=EFFORT, billing_dir=work / 'billing')
        self.roles = {'haiku': probe.role_for(self.haiku), 'sonnet': probe.role_for(self.sonnet)}

    def transport(self, source: str):
        return self.haiku if source.startswith('haiku') else self.sonnet

    def request(self, scene: str, source: str):
        role = self.roles[source.split('_')[0]]
        request, base = probe.request_for(self.recs[scene], 'V0', role)
        system = base if source.endswith('v0') else pp.pass_system(base)
        return role, request, system

    def body(self, scene: str, source: str) -> dict:
        role, request, system = self.request(scene, source)
        return self.transport(source)._body('memory', system, request.user, None, request.fragments, role)

    def call(self, scene: str, source: str, rep: int) -> str:
        role, request, system = self.request(scene, source)
        label, salt = salt_label(source, scene, rep)
        return self.transport(source).call('memory', system, request.user, None, label,
                                           fragments=request.fragments, salt=salt, settings=role)

    def parse(self, scene: str, source: str, reply: str) -> tuple[list[dict], int]:
        role, request, _ = self.request(scene, source)
        rec = self.recs[scene]
        kind = 'v0' if source.endswith('v0') else 'pass'
        with pp.pass_limit() if kind == 'pass' else contextlib.nullcontext():
            journal = mirror.parse_answer(role, request, rec.past, rec.sources, reply, scene, rec.text,
                                          rec.item.heads['prose'])
        return pp.split_records(journal.events[len(rec.past.events):], kind, reply)


def strip_model(body: dict) -> dict:
    return {k: v for k, v in body.items() if k != 'model'}


def pr373_rows() -> dict[tuple, dict]:
    """(scope, source, scene, rep) → рядок results.jsonl PR #373 для V0 і проходу PASS_VID."""
    rows = {}
    for line in pp.RESULTS.read_text(encoding='utf-8').splitlines():
        if line.strip():
            r = json.loads(line)
            if r['scope'] in SCOPE_SCENES and r['variant_id'] in ('V0', PASS_VID):
                rows.setdefault((r['scope'], f"haiku_{r['kind']}", r['scene'], r['rep']), r)
    return rows


def load_rows() -> dict[tuple, dict]:
    rows = {}
    if RESULTS.exists():
        for line in RESULTS.read_text(encoding='utf-8').splitlines():
            if line.strip():
                r = json.loads(line)
                rows[(r['scope'], r['source'], r['scene'], r['rep'])] = r
    return rows


def same_row(a: dict, b: dict) -> bool:
    """Записи, кількість відкинутих і наявність помилки збігаються."""
    return a['records'] == b['records'] and a.get('dropped', 0) == b.get('dropped', 0) and ('error' in a) == ('error' in b)


def cmd_check(work: Path) -> None:
    s = Setup(work, paid=False)
    for scope, scene, source in pairs():
        if source.startswith('sonnet'):
            twin = 'haiku_' + source.split('_')[1]
            if strip_model(s.body(scene, source)) != strip_model(s.body(scene, twin)):
                raise SystemExit(f'запит {source} ≠ {twin}: {scene}')
    old, done = pr373_rows(), load_rows()
    with RESULTS.open('a', encoding='utf-8') as out:
        for (scope, scene, source), rep in rep_major([p for p in pairs() if p[2].startswith('haiku')], REPEATS):
            where = f'{scope} {source} {scene} повтор {rep}'
            reply = s.call(scene, source, rep)  # Offline: некешований виклик — SystemExit
            ref = old.get((scope, source, scene, rep))
            if ref is None:
                raise SystemExit(f'немає рядка PR #373: {where}')
            row = {'scope': scope, 'source': source, 'scene': scene, 'rep': rep, 'cached': True, 'usd': '0'}
            try:
                row['records'], row['dropped'] = s.parse(scene, source, reply)
            except Exception as exc:
                row.update(records=[], dropped=0, error=f'{type(exc).__name__}: {str(exc)[:300]}')
            if row['records'] != ref['records'] or ('error' in row) != ('error' in ref):
                raise SystemExit(f'записи з кешу ≠ PR #373: {where}')
            stored = done.get((scope, source, scene, rep))
            if stored is not None and not same_row(stored, row):
                raise SystemExit(f'збережений рядок ≠ відтворений з кешу: {where}')
            if stored is None:
                out.write(json.dumps(row, ensure_ascii=False) + '\n')
    print(json.dumps({'check': 'ok', 'haiku_rows': sum(1 for p in pairs() if p[2].startswith('haiku')) * REPEATS}))


def start_spent(work: Path, ledger: Ledger) -> Decimal:
    marker = work / 'sonnet-start.json'
    if not marker.exists():
        marker.write_text(json.dumps({'spent': str(ledger.spent())}), encoding='utf-8')
    return Decimal(json.loads(marker.read_text(encoding='utf-8'))['spent'])


def cmd_paid(work: Path, paid: bool) -> None:
    s = Setup(work, paid)
    done = load_rows()
    paid_pairs = [p for p in pairs() if p[2].startswith('sonnet')]
    todo = [(p, rep) for p, rep in rep_major(paid_pairs, REPEATS) if (p[0], p[2], p[1], rep) not in done]
    estimates = {(scene, source): s.sonnet._estimate(s.body(scene, source)) for _, scene, source in paid_pairs}
    upper = sum((estimates[(p[1], p[2])] for p, _ in todo), Decimal('0'))
    print(json.dumps({'calls_todo': len(todo), 'estimate_upper_usd': str(upper.quantize(Decimal('0.0001'))),
                      'limit_usd': str(LIMIT)}, ensure_ascii=False))
    if not paid:
        return
    start = start_spent(work, s.ledger)
    with RESULTS.open('a', encoding='utf-8') as out:
        for (scope, scene, source), rep in todo:
            estimate = estimates[(scene, source)]
            spent = s.ledger.spent() - start
            if spent + estimate > LIMIT:
                raise SystemExit(f'BUDGET STOP: витрачено {spent}, оцінка виклику {estimate}, межа {LIMIT}')
            row = {'scope': scope, 'source': source, 'scene': scene, 'rep': rep}
            s.sonnet.last = None
            try:
                reply = s.call(scene, source, rep)
            except transport_mod.TransportError as exc:
                if exc.category != 'output_limit':
                    raise  # інші помилки транспорту зупиняють скрипт
                reply = None
                row.update(records=[], dropped=0, error=f'output_limit: {str(exc)[:200]}')
            if reply is not None:
                try:
                    row['records'], row['dropped'] = s.parse(scene, source, reply)
                except Exception as exc:  # відмова перевірки відповіді: повтор без записів
                    row.update(records=[], dropped=0, error=f'{type(exc).__name__}: {str(exc)[:300]}')
            last = s.sonnet.last
            if last is not None:
                row.update(prompt_tokens=last.prompt_tokens, completion_tokens=last.completion_tokens,
                           reasoning_tokens=last.reasoning_tokens, usd=str(last.usd), cached=last.cached)
            row['spent_since_start'] = str(s.ledger.spent() - start)
            out.write(json.dumps(row, ensure_ascii=False) + '\n')
            out.flush()
            print(scope, scene, source, rep, row.get('error') or len(row['records']), row['spent_since_start'])


def verdict_q1(delta: float, patches: int, control: float) -> str:
    if delta < DELTA:
        return 'ні'
    if patches >= 4 and control >= 2 / 3:
        return 'так'
    return 'частково'


def verdict_q2(delta: float, control: float, unsupported: int) -> str:
    if delta < DELTA:
        return 'ні'
    if control >= 2 / 3 and unsupported == 0:
        return 'так'
    return 'частково'


def complete_reps(rows: dict, pair_list) -> int:
    """Кількість повних повторів: повтор r повний, якщо всі пари мають рядок (зокрема з error)."""
    n = 0
    while n < REPEATS and all((scope, source, scene, n) in rows for scope, scene, source in pair_list):
        n += 1
    return n


def known_keys(verdicts, n: int = REPEATS) -> set[str]:
    return {k for v in verdicts if v['rep'] < n for k, f in v['facts'].items() if f['already_in_memory']}


def judge_reps(rows: dict) -> range:
    """Повтори для пакета судді: лише повні (після зупинки за бюджетом неповний повтор не судиться)."""
    n = complete_reps(rows, pairs())
    if not n:
        raise SystemExit('немає жодного повного повтору')
    return range(n)


def raw_facts_per_answer(rows: dict, n: int, fetch) -> list[int]:
    """facts.add на відповідь V0 Sonnet: для відхилених перевіркою (MemoryViolations) — з сирої відповіді (fetch),
    для решти — з прийнятих записів (обрізана чи інша відмова — 0)."""
    counts = []
    for (scope, source, scene, rep), r in rows.items():
        if source != 'sonnet_v0' or rep >= n:
            continue
        if r.get('error', '').startswith('MemoryViolations'):
            counts.append(len(fetch(scene, rep)))
        else:
            counts.append(sum(1 for e in r['records'] if e['category'] == 'facts' and e['operation'] == 'add'))
    return counts


def share(verdicts, source: str, n: int) -> float:
    """Частка фактоповторів (без фактів, уже наявних у пам'яті) із записом джерела, у повторах < n."""
    keys = {k for v in verdicts for k in v['facts']} - known_keys(verdicts, n)
    if not keys or not n:
        return 0.0
    hits = sum(1 for v in verdicts if v['rep'] < n for k, f in v['facts'].items()
               if k in keys and f['present'] and source in f['sources'])
    return round(hits / (len(keys) * n), 3)


def patches_passed(verdicts, source: str, n: int, keys=None) -> list[str]:
    """Латки мірки, записані джерелом у ≥ ⌈2n/3⌉ повторах < n."""
    keys = set(keys or probe.MEASURE) - known_keys(verdicts, n)
    need = math.ceil(2 * n / 3)
    count: dict[str, int] = {}
    for v in verdicts:
        if v['rep'] < n:
            for k, f in v['facts'].items():
                if k in keys and f['present'] and source in f['sources']:
                    count[k] = count.get(k, 0) + 1
    return sorted(k for k in keys if n and count.get(k, 0) >= need)


def raw_adds(s: 'Setup', scene: str, source: str, rep: int, category: str | None = None) -> list[str]:
    """Тексти add з кешованої відповіді, яку відхилила перевірка продукту (вторинна мірка «вибір без дисципліни
    формату», рішення в журналі виконання)."""
    reply = json.loads(s.call(scene, source, rep))
    return [a['text'] for a in reply.get('add') or []
            if isinstance(a, dict) and a.get('text') and (category is None or a.get('category') == category)]


def stem(scope: str) -> str:
    return f'{scope}-sonnet'


def cmd_pack_judge(work: Path, scope: str, out: Path) -> None:
    """Пакет судді: у повторі — записи всіх джерел набору, перемішані без позначки; мапа — у judge/<stem>-map.json."""
    probe._fresh_dir(out)
    s = Setup(work, paid=False)
    rows = load_rows()
    mapping = {'scenes': {}}
    reps_to_judge = judge_reps(rows)
    (out / 'scenes').mkdir()
    characters = [{'name': c['name'], 'aliases': c.get('aliases', [])} for c in s.corp.cast.get('characters', [])]
    for scene in SCOPE_SCENES[scope]:
        reps, rep_map = [], {}
        for rep in reps_to_judge:
            pool = []
            for source in SCOPE_SOURCES[scope]:
                row = rows.get((scope, source, scene, rep))
                if row is None:
                    raise SystemExit(f'немає рядка {source} {scene} повтор {rep}')
                pool += [(source, r['text']) for r in row['records']]
                if source == 'sonnet_v0' and row.get('error', '').startswith('MemoryViolations'):
                    pool += [('sonnet_v0_raw', t) for t in raw_adds(s, scene, source, rep)]
            random.Random(f'{scene}:{rep}').shuffle(pool)
            ids = [f'r{i + 1:02d}' for i in range(len(pool))]
            rep_map[str(rep)] = dict(zip(ids, (src for src, _ in pool)))
            reps.append({'rep': rep, 'records': [{'id': i, 'text': t} for i, (_, t) in zip(ids, pool)]})
        memory = [{'id': f'm{i + 1:03d}', 'text': e.text} for i, e in enumerate(s.recs[scene].past.events)]
        facts = [{'key': f['key'], 'fact': f['fact'], 'quote': f['quote']} for f in s.facts[scope][scene]]
        item = {'scene': scene, 'text': s.recs[scene].text, 'characters': characters, 'memory': memory,
                'facts': facts, 'reps': reps}
        (out / 'scenes' / f'{scene}.json').write_text(json.dumps(item, ensure_ascii=False, indent=1), encoding='utf-8')
        mapping['scenes'][scene] = {'facts': [f['key'] for f in facts], 'reps': rep_map}
    JUDGE.mkdir(exist_ok=True)
    (JUDGE / f'{stem(scope)}-map.json').write_text(json.dumps(mapping, indent=1), encoding='utf-8')
    (out / 'TASK.md').write_text((pp.APP / 'judge-task.md').read_text(encoding='utf-8'), encoding='utf-8')
    print(json.dumps({'pack': str(out), 'scenes': list(SCOPE_SCENES[scope])}, ensure_ascii=False))


def ingest_rows(scope: str, mapping: dict, answer: dict) -> list[dict]:
    """Відповідь судді → вердикти з джерелами; неповна чи чужа відповідь зупиняє скрипт (як pass_probe.ingest)."""
    given = {}
    for j in answer['judgements']:
        key = (j['scene'], int(j['rep']))
        if key in given:
            raise SystemExit(f'суддя дав два судження: сцена {key[0]} повтор {key[1]}')
        given[key] = j
    rows = []
    for scene, info in sorted(mapping.items()):
        for rep_key, sources in sorted(info['reps'].items()):
            where = f'сцена {scene} повтор {rep_key}'
            j = given.get((scene, int(rep_key)))
            if j is None:
                raise SystemExit(f'суддя пропустив: {where}')
            if set(j['facts']) != set(info['facts']) or set(j['records']) != set(sources):
                raise SystemExit(f'суддя дав не ті ключі фактів чи записів: {where}')
            for value in [f[k] for f in j['facts'].values() for k in ('present', 'already_in_memory')] + \
                    [r['supported'] for r in j['records'].values()]:
                if not isinstance(value, bool):
                    raise SystemExit(f'суддя дав не булеве значення {value!r}: {where}')
            facts = {}
            for key, f in j['facts'].items():
                unknown = [r for r in f['records'] if r not in sources]
                if unknown:
                    raise SystemExit(f'невідомі записи {unknown} у факті {key}: {where}')
                facts[key] = {'present': f['present'] and bool(f['records']),
                              'sources': sorted({sources[r] for r in f['records']}),
                              'already_in_memory': f['already_in_memory']}
            records = [{'id': rid, 'source': sources[rid], 'supported': j['records'][rid]['supported'],
                        'duplicate_of': j['records'][rid]['duplicate_of'] or None} for rid in sorted(sources)]
            rows.append({'scope': scope, 'scene': scene, 'rep': int(rep_key), 'facts': facts, 'records': records})
    return rows


def cmd_ingest(scope: str, answer_path: Path) -> None:
    mapping = json.loads((JUDGE / f'{stem(scope)}-map.json').read_text(encoding='utf-8'))['scenes']
    rows = ingest_rows(scope, mapping, pp.extract_json(answer_path.read_text(encoding='utf-8')))
    out = JUDGE / f'{stem(scope)}-verdicts.jsonl'
    out.write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows), encoding='utf-8')
    print(json.dumps({'verdicts': str(out), 'rows': len(rows)}, ensure_ascii=False))


def union_share(verdicts, a: str, b: str, n: int) -> float:
    merged = [{**v, 'facts': {k: {**f, 'sources': ['u'] if (a in f['sources'] or b in f['sources']) else []}
                              for k, f in v['facts'].items()}} for v in verdicts]
    return share(merged, 'u', n)


def check_verdict_coverage(verdicts: dict, n: int) -> None:
    """Кожна сцена кожного набору має вердикт для кожного повного повтору; без повних повторів звіту немає."""
    if n < 1:
        raise SystemExit('немає жодного повного повтору — звіту немає')
    for scope, scenes in SCOPE_SCENES.items():
        have = {(v['scene'], v['rep']) for v in verdicts[scope]}
        missing = [(sc, r) for sc in scenes for r in range(n) if (sc, r) not in have]
        if missing:
            raise SystemExit(f'{scope}: немає вердиктів судді для {missing}')


def paid_rows(rows: dict, source: str) -> list[dict]:
    """Усі оплачені рядки джерела, зокрема з неповного повтору (витрати — повний приріст обліку, §5)."""
    return [r for (_, so, _, _), r in rows.items() if so == source and not r.get('cached')]


def cmd_report(work: Path) -> None:
    s = Setup(work, paid=False)
    rows = load_rows()
    n = complete_reps(rows, pairs())
    verdicts = {scope: [json.loads(line) for line in
                        (JUDGE / f'{stem(scope)}-verdicts.jsonl').read_text(encoding='utf-8').splitlines() if line]
                for scope in SCOPE_SCENES}
    check_verdict_coverage(verdicts, n)
    control, patches = verdicts['control_new'], verdicts['patches']
    by_source = {}
    for source in SOURCES:
        src_rows = [r for (sc, so, _, rep), r in rows.items() if so == source and rep < n]
        recs = [rec for scope in SCOPE_SCENES for v in verdicts[scope] if v['rep'] < n
                for rec in v['records'] if rec['source'] == source]
        keyword = sum(1 for scene in CONTROL_SCENES for f in s.facts['control_new'][scene] for rep in range(n)
                      if any(probe.has_rule(t['text'], f['rule'])
                             for t in rows[('control_new', source, scene, rep)]['records']))
        paid = paid_rows(rows, source)
        by_source[source] = {
            'control_share': share(control, source, n),
            'control_keyword_share': round(keyword / (len(pp.new_control_facts()) * n), 3) if n else None,
            'patches_passed': patches_passed(patches, source, n) if source in SCOPE_SOURCES['patches'] else None,
            'd05': patches_passed(patches, source, n, keys={'d05'}) if source in SCOPE_SOURCES['patches'] else None,
            'facts_add_per_answer': round(sum(1 for r in src_rows for e in r['records']
                                              if e['category'] == 'facts' and e['operation'] == 'add')
                                          / max(len(src_rows), 1), 2),
            'records_per_answer': round(sum(len(r['records']) for r in src_rows) / max(len(src_rows), 1), 2),
            'unsupported': sum(1 for rec in recs if not rec['supported']),
            'memory_duplicates': sum(1 for rec in recs if (rec['duplicate_of'] or '').startswith('m')),
            'errors': sum(1 for r in src_rows if 'error' in r),
            'output_limit': sum(1 for r in src_rows if r.get('error', '').startswith('output_limit')),
            'calls_paid': len(paid),
            'usd': str(sum((Decimal(r.get('usd', '0')) for r in paid), Decimal('0'))),
            'prompt_tokens_avg': round(sum(r.get('prompt_tokens', 0) for r in paid) / max(len(paid), 1)),
            'completion_tokens_avg': round(sum(r.get('completion_tokens', 0) for r in paid) / max(len(paid), 1)),
            'reasoning_tokens_avg': round(sum(r.get('reasoning_tokens') or 0 for r in paid) / max(len(paid), 1)),
        }
    b = by_source
    d1 = round(b['sonnet_v0']['control_share'] - b['haiku_v0']['control_share'], 3)
    d2 = round(b['sonnet_pass']['control_share'] - b['haiku_pass']['control_share'], 3)
    incomplete = [k for k in rows if k[3] >= n and k[1].startswith('sonnet')]
    raw_facts = raw_facts_per_answer(rows, n, lambda scene, rep: raw_adds(s, scene, 'sonnet_v0', rep, 'facts'))
    violations: dict[str, int] = {}
    for (sc, so, _, rep), r in rows.items():
        if so == 'sonnet_v0' and rep < n and r.get('error', '').startswith('MemoryViolations'):
            for kind in ('timeline.add', 'facts.add', 'character_states.add', 'open_threads.add', 'Рішення ядра',
                         'Кількість доказів'):
                violations[kind] = violations.get(kind, 0) + (kind in r['error'])
    raw = {'control_share': union_share(control, 'sonnet_v0', 'sonnet_v0_raw', n),
           'patches_passed': patches_passed([{**v, 'facts': {k: {**f, 'sources': ['sonnet_v0'] if {'sonnet_v0', 'sonnet_v0_raw'} & set(f['sources']) else []}
                                                              for k, f in v['facts'].items()}} for v in patches], 'sonnet_v0', n),
           'facts_add_per_answer_raw': round(sum(raw_facts) / max(len(raw_facts), 1), 2),
           'unsupported': sum(1 for scope in SCOPE_SCENES for v in verdicts[scope] if v['rep'] < n
                              for rec in v['records'] if rec['source'] == 'sonnet_v0_raw' and not rec['supported']),
           'violations': violations}
    report = {
        'complete_reps': n, 'incomplete_rep_rows': len(incomplete),
        'q1': {'delta': d1, 'verdict': verdict_q1(d1, len(b['sonnet_v0']['patches_passed']),
                                                   b['sonnet_v0']['control_share'])},
        'q2': {'delta': d2, 'verdict': verdict_q2(d2, b['sonnet_pass']['control_share'],
                                                   b['sonnet_pass']['unsupported'])},
        'union_v0_pass': {'haiku': union_share(control, 'haiku_v0', 'haiku_pass', n),
                          'sonnet': union_share(control, 'sonnet_v0', 'sonnet_pass', n)},
        'sonnet_v0_raw_selection': raw,
        'haiku_pr373': HAIKU_PR373, 'sources': by_source,
    }
    (APP / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=1))


def main(argv=None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--plan', action='store_true')
    parser.add_argument('--paid', action='store_true')
    parser.add_argument('--scope', choices=tuple(SCOPE_SCENES), default='control_new')
    parser.add_argument('--pack-judge', type=Path, metavar='OUT')
    parser.add_argument('--ingest', type=Path, metavar='ANSWER')
    parser.add_argument('--report', action='store_true')
    args = parser.parse_args(argv)
    if args.pack_judge:
        cmd_pack_judge(args.work, args.scope, args.pack_judge)
    elif args.ingest:
        cmd_ingest(args.scope, args.ingest)
    elif args.report:
        cmd_report(args.work)
    elif args.plan or args.paid:
        cmd_paid(args.work, args.paid)
    elif args.check:
        cmd_check(args.work)


if __name__ == '__main__':
    main()
