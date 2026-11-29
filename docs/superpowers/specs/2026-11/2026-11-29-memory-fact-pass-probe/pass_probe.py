"""Проба окремого проходу пам'яті «сталі факти» (специфікація 2026-11-29-memory-fact-pass-probe-design.md).

Відтворення, захист джерела й книга витрат — з probe.py точкової проби (PR #370). Основний виклик V0 для латок і
старого контролю читається лише з кешу робочої копії; прохід — платні виклики Haiku з межею бюджету.

Запуск із кореня репозиторію (.venv проєкту):
    python <цей файл> --check --work <тека>
"""
import argparse
import contextlib
import hashlib
import importlib.util
import json
import random
from decimal import Decimal
from pathlib import Path

APP = Path(__file__).resolve().parent
_PROBE_FILE = APP.parent / '2026-11-29-memory-incidental-facts-probe' / 'probe.py'
_spec = importlib.util.spec_from_file_location('incidental_probe', _PROBE_FILE)
probe = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(probe)  # тут же — перевірка джерела стенда й заборона завантаження

mirror = probe.mirror
transport_mod = probe.transport_mod
Ledger = probe.Ledger

PASS_LINE = 'Add only category facts, as the separate pass at the top of these instructions says.'
PASS_LIMIT = 'Up to 8 add, all in category facts;'
PASS_FACTS_LIMIT = 8
LIMIT = Decimal('0.75')
REPEATS = 3
RESULTS = APP / 'results.jsonl'
SCOPES = ('patches', 'control_old', 'control_new')


def pass_head() -> str:
    return (APP / 'pass.txt').read_text(encoding='utf-8').strip()


def anchor_line(base: str) -> str:
    if base.count(probe.V1_ANCHOR) != 1:
        raise SystemExit(f'якір рядка категорій знайдено {base.count(probe.V1_ANCHOR)} раз')
    start = base.index(probe.V1_ANCHOR)
    end = base.find('\n', start)
    return base[start:end if end >= 0 else len(base)]


def pass_system(base: str) -> str:
    """Голова pass.txt + базовий текст, де рядок категорій і рядок ліміту замінено на правила проходу."""
    if base.count(probe.V2_ANCHOR) != 1:
        raise SystemExit(f'якір рядка ліміту знайдено {base.count(probe.V2_ANCHOR)} раз')
    body = base.replace(anchor_line(base), PASS_LINE, 1).replace(probe.V2_ANCHOR, PASS_LIMIT, 1)
    return pass_head() + '\n\n' + body


def pass_id() -> str:
    return hashlib.sha256('\n'.join([pass_head(), PASS_LINE, PASS_LIMIT]).encode('utf-8')).hexdigest()[:12]


def cmd_check(work: Path) -> None:
    probe.prepare_work(work)
    corp = probe.corpus()
    facts = probe.fact_scenes(corp)
    role = probe.role_for(probe.offline_transport(work))
    recs = probe.capture(work, probe.PATCH_BUILD, set(facts.values()), corp)
    assert set(recs) == set(facts.values()), sorted(recs)
    head = pass_head()
    for scene_id, rec in sorted(recs.items()):
        base = mirror.memory_request(role, rec.book, rec.item, rec.past, rec.text, rec.numbers)
        system = pass_system(base.system)
        assert system != base.system, scene_id
        # Зміна — рівно голова pass.txt і два замінені рядки: відкат дає побайтово базовий текст.
        assert system.startswith(head + '\n\n'), scene_id
        body = system[len(head) + 2:]
        assert body.count(PASS_LINE) == 1 and body.count(PASS_LIMIT) == 1, scene_id
        assert probe.V1_ANCHOR not in body and probe.V2_ANCHOR not in body, scene_id
        undone = body.replace(PASS_LINE, anchor_line(base.system), 1).replace(PASS_LIMIT, probe.V2_ANCHOR, 1)
        assert undone == base.system, (scene_id, 'зміна не лише інструкцій')
    print(json.dumps({'check': 'ok', 'pass_id': pass_id(), 'scenes': sorted(recs)}, ensure_ascii=False))


def new_control_facts() -> list[dict]:
    return json.loads((APP / 'agy' / 'step2-answer.json').read_text(encoding='utf-8'))['facts']


def targets(scope: str, corp) -> tuple[str, dict[str, list[dict]]]:
    """Збірка й для кожної сцени — факти {key, fact, quote, rule}."""
    by_scene: dict[str, list[dict]] = {}
    if scope == 'patches':
        rules = probe.patch_rules()
        patches = {p.id: p for p in corp.patches}
        for key, scene_id in sorted(probe.fact_scenes(corp).items()):
            by_scene.setdefault(scene_id, []).append(
                {'key': key, 'fact': patches[key].note, 'quote': patches[key].fact_quote, 'rule': rules[key]})
        return probe.PATCH_BUILD, by_scene
    facts = probe.control_facts() if scope == 'control_old' else new_control_facts()
    prefix = 'c' if scope == 'control_old' else 'n'
    for number, fact in enumerate(facts):
        by_scene.setdefault(fact['scene'], []).append(
            {'key': f'{prefix}{number:02d}', 'fact': fact['fact'], 'quote': fact['quote'], 'rule': fact['rule']})
    return probe.CONTROL_BUILD, by_scene


@contextlib.contextmanager
def pass_limit():
    """Прохід: add_limit для facts.add відкидається, якщо додавань facts не більше PASS_FACTS_LIMIT."""
    from storygen.memory import wire_v5
    original = wire_v5.check_v5

    def patched(data, previous, bounds):
        found, split = original(data, previous, bounds)
        facts = sum(1 for item in (data.get('add') or []) if isinstance(item, dict) and item.get('category') == 'facts')
        if facts <= PASS_FACTS_LIMIT:
            found = [v for v in found if not (v.code == 'add_limit' and v.operation == 'facts.add')]
        return found, split

    wire_v5.check_v5 = patched
    try:
        yield
    finally:
        wire_v5.check_v5 = original


def split_records(new_events, kind: str, reply: str) -> tuple[list[dict], int]:
    """Нові записи сцени; для проходу лишаються тільки facts.add із самого add відповіді, решта — порушення.

    Закриття лінії wire перекладає ще й у facts.add з текстом розв'язки, тож фільтр за категорією недостатній:
    факт зараховується, лише якщо його текст є серед add з category facts у відповіді моделі."""
    records = [{'category': e.category, 'operation': e.operation, 'text': e.text} for e in new_events]
    if kind == 'v0':
        return records, 0
    allowed = [a.get('text') for a in (json.loads(reply).get('add') or [])
               if isinstance(a, dict) and a.get('category') == 'facts']
    kept = []
    for r in records:
        if r['category'] == 'facts' and r['operation'] == 'add' and r['text'] in allowed:
            allowed.remove(r['text'])
            kept.append(r)
    return kept, len(records) - len(kept)


def start_spent(work: Path, ledger: Ledger) -> Decimal:
    marker = work / 'pass-start.json'
    if not marker.exists():
        marker.write_text(json.dumps({'spent': str(ledger.spent())}), encoding='utf-8')
    return Decimal(json.loads(marker.read_text(encoding='utf-8'))['spent'])


def done_keys() -> set[tuple]:
    done = set()
    if RESULTS.exists():
        for line in RESULTS.read_text(encoding='utf-8').splitlines():
            if line.strip():
                r = json.loads(line)
                done.add((r['scope'], r['kind'], r['variant_id'], r['scene'], r['rep']))
    return done


def cmd_paid(work: Path, scope: str, round_no: int, paid: bool) -> None:
    probe.prepare_work(work)
    corp = probe.corpus()
    build, by_scene = targets(scope, corp)
    recs = probe.capture(work, build, set(by_scene), corp)
    if paid:
        transport_mod.load_env_key()
    ledger = Ledger(work / 'spend.json')
    real = transport_mod.Transport(probe.HAIKU, ledger, work / 'cache', None if paid else probe.Offline(),
                                   billing_dir=work / 'billing')
    # V0 латок і старого контролю — лише кеш PR #370: некешований виклик зупиняє скрипт, а не платить.
    v0_fresh = scope == 'control_new'  # V0 нового контролю — платні виклики; решта V0 лише з кешу
    v0_paid = paid and v0_fresh
    v0 = real if v0_paid else transport_mod.Transport(probe.HAIKU, ledger, work / 'cache', probe.Offline(),
                                                        billing_dir=work / 'billing')
    role = probe.role_for(real)
    plan = []
    for scene_id in sorted(by_scene):
        request, base = probe.request_for(recs[scene_id], 'V0', role)
        for kind, system, transport in (('v0', base, v0), ('pass', pass_system(base), real)):
            body = transport._body('memory', system, request.user, None, request.fragments, role)
            plan.append((scene_id, kind, request, system, transport, transport._estimate(body)))
    done = done_keys()
    todo = [(p, rep) for p in plan for rep in range(REPEATS)
            if (scope, p[1], 'V0' if p[1] == 'v0' else pass_id(), p[0], rep) not in done]
    upper = sum((p[5] for p, _ in todo if p[1] == 'pass' or v0_fresh), Decimal('0'))
    print(json.dumps({'scope': scope, 'round': round_no, 'pass_id': pass_id(), 'scenes': sorted(by_scene),
                      'calls_todo': len(todo), 'paid_calls': sum(1 for p, _ in todo if p[1] == 'pass' or v0_fresh),
                      'estimate_upper_usd': str(upper.quantize(Decimal('0.0001')))}, ensure_ascii=False))
    if not paid:
        for (scene_id, kind, request, system, transport, _), rep in todo:
            if kind == 'v0' and not v0_fresh:  # перевірка без мережі: усі V0 латок і старого контролю є в кеші
                transport.call('memory', system, request.user, None, f'probe-facts:V0:{scene_id}',
                               fragments=request.fragments, salt=f'probe:V0:rep{rep}', settings=role)
        print(json.dumps({'v0_cache': 'ok'}))
        return
    start = start_spent(work, ledger)
    with RESULTS.open('a', encoding='utf-8') as out:
        for (scene_id, kind, request, system, transport, estimate), rep in todo:
            rec = recs[scene_id]
            spent = ledger.spent() - start
            if spent + estimate > LIMIT:
                raise SystemExit(f'BUDGET STOP: витрачено {spent}, оцінка виклику {estimate}, межа {LIMIT}')
            vid = 'V0' if kind == 'v0' else pass_id()
            row = {'round': round_no, 'scope': scope, 'kind': kind, 'variant_id': vid, 'scene': scene_id, 'rep': rep}
            transport.last = None  # інакше відмова до виклику успадкує ціну й токени попереднього
            if kind == 'v0':
                label, salt = f'probe-facts:V0:{scene_id}', f'probe:V0:rep{rep}'
            else:
                label, salt = f'pass-facts:{vid}:{scene_id}', f'pass:{vid}:rep{rep}'
            reply = transport.call('memory', system, request.user, None, label, fragments=request.fragments,
                                   salt=salt, settings=role)  # помилка транспорту зупиняє скрипт, а не стає рядком
            try:
                with pass_limit() if kind == 'pass' else contextlib.nullcontext():
                    journal = mirror.parse_answer(role, request, rec.past, rec.sources, reply, scene_id, rec.text,
                                                  rec.item.heads['prose'])
                row['records'], row['dropped'] = split_records(journal.events[len(rec.past.events):], kind, reply)
            except Exception as exc:  # відмова перевірки відповіді: повтор без записів
                row.update(records=[], dropped=0, error=f'{type(exc).__name__}: {str(exc)[:300]}')
            last = transport.last
            if last is not None:
                row.update(prompt_tokens=last.prompt_tokens, completion_tokens=last.completion_tokens,
                           usd=str(last.usd), cached=last.cached)
            row['spent_since_start'] = str(ledger.spent() - start)
            out.write(json.dumps(row, ensure_ascii=False) + '\n')
            out.flush()
            print(scene_id, kind, rep, row.get('error') or len(row['records']), row['spent_since_start'])


JUDGE = APP / 'judge'


def judge_stem(scope: str, vid: str) -> str:
    return f'{scope}-{vid}'


def result_rows(scope: str, vid: str) -> dict[tuple, dict]:
    """(kind, scene, rep) → рядок results.jsonl для V0 і проходу vid."""
    rows = {}
    for line in RESULTS.read_text(encoding='utf-8').splitlines():
        if line.strip():
            r = json.loads(line)
            if r['scope'] == scope and r['variant_id'] in ('V0', vid):
                rows[(r['kind'], r['scene'], r['rep'])] = r
    return rows


def cmd_pack_judge(work: Path, scope: str, vid: str, out: Path) -> None:
    """Пакет судді: записи V0 і проходу перемішані без позначки джерела; мапа джерел — у judge/<stem>-map.json."""
    probe._fresh_dir(out)
    corp = probe.corpus()
    build, by_scene = targets(scope, corp)
    recs = probe.capture(work, build, set(by_scene), corp)
    rows = result_rows(scope, vid)
    mapping = {'scenes': {}}
    (out / 'scenes').mkdir()
    for scene_id in sorted(by_scene):
        reps, rep_map = [], {}
        for rep in range(REPEATS):
            pool = []
            for kind in ('v0', 'pass'):
                row = rows.get((kind, scene_id, rep))
                if row is None:
                    raise SystemExit(f'немає рядка {kind} {scene_id} повтор {rep} для {vid}')
                pool += [(kind, r['text']) for r in row['records']]
            random.Random(f'{scene_id}:{rep}').shuffle(pool)
            ids = [f'r{i + 1:02d}' for i in range(len(pool))]
            rep_map[str(rep)] = dict(zip(ids, (kind for kind, _ in pool)))
            reps.append({'rep': rep, 'records': [{'id': i, 'text': t} for i, (_, t) in zip(ids, pool)]})
        memory = [{'id': f'm{i + 1:03d}', 'text': e.text} for i, e in enumerate(recs[scene_id].past.events)]
        facts = [{'key': f['key'], 'fact': f['fact'], 'quote': f['quote']} for f in by_scene[scene_id]]
        # Модель бачить у запиті картки персонажів з іменами; без них суддя вважав би ім'я «Anne Shirley» вигадкою,
        # коли сцена каже лише «the girl».
        characters = [{'name': c['name'], 'aliases': c.get('aliases', [])} for c in corp.cast.get('characters', [])]
        item = {'scene': scene_id, 'text': recs[scene_id].text, 'characters': characters, 'memory': memory,
                'facts': facts, 'reps': reps}
        (out / 'scenes' / f'{scene_id}.json').write_text(json.dumps(item, ensure_ascii=False, indent=1), encoding='utf-8')
        mapping['scenes'][scene_id] = {'facts': [f['key'] for f in facts], 'reps': rep_map}
    JUDGE.mkdir(exist_ok=True)
    (JUDGE / f'{judge_stem(scope, vid)}-map.json').write_text(json.dumps(mapping, indent=1), encoding='utf-8')
    (out / 'TASK.md').write_text((APP / 'judge-task.md').read_text(encoding='utf-8'), encoding='utf-8')
    print(json.dumps({'pack': str(out), 'scenes': sorted(by_scene)}, ensure_ascii=False))


def ingest(scope: str, vid: str, answer: dict) -> list[dict]:
    """Відповідь судді → рядки з джерелами записів; неповна чи чужа відповідь зупиняє скрипт."""
    mapping = json.loads((JUDGE / f'{judge_stem(scope, vid)}-map.json').read_text(encoding='utf-8'))['scenes']
    given = {(j['scene'], int(j['rep'])): j for j in answer['judgements']}
    rows = []
    for scene_id, info in sorted(mapping.items()):
        for rep_key, sources in sorted(info['reps'].items()):
            where = f'сцена {scene_id} повтор {rep_key}'
            j = given.get((scene_id, int(rep_key)))
            if j is None:
                raise SystemExit(f'суддя пропустив: {where}')
            if set(j['facts']) != set(info['facts']) or set(j['records']) != set(sources):
                raise SystemExit(f'суддя дав не ті ключі фактів чи записів: {where}')
            for value in [f[k] for f in j['facts'].values() for k in ('present', 'already_in_memory')] +                     [r['supported'] for r in j['records'].values()]:
                if not isinstance(value, bool):
                    raise SystemExit(f'суддя дав не булеве значення {value!r}: {where}')
            facts = {}
            for key, f in j['facts'].items():
                unknown = [r for r in f['records'] if r not in sources]
                if unknown:
                    raise SystemExit(f'невідомі записи {unknown} у факті {key}: {where}')
                facts[key] = {'present': bool(f['present']) and bool(f['records']),
                              'sources': [sources[r] for r in f['records']],
                              'already_in_memory': bool(f['already_in_memory'])}
            records = []
            for rid in sorted(sources):
                d = j['records'][rid]['duplicate_of']
                kind = None if not d else 'memory' if d.startswith('m') else f'record-{sources.get(d, "?")}'
                records.append({'id': rid, 'source': sources[rid], 'supported': j['records'][rid]['supported'],
                                'duplicate': kind, 'duplicate_of': d or None})
            rows.append({'scope': scope, 'variant_id': vid, 'scene': scene_id, 'rep': int(rep_key),
                         'facts': facts, 'records': records})
    return rows


def cross_duplicates(verdicts: list[dict]) -> int:
    """Пари «запис V0 — запис проходу», які суддя назвав дублікатами, незалежно від напряму посилання."""
    pairs = set()
    for v in verdicts:
        source = {r['id']: r['source'] for r in v['records']}
        for r in v['records']:
            other = r.get('duplicate_of')
            if other in source and {r['source'], source[other]} == {'v0', 'pass'}:
                pairs.add((v['scene'], v['rep'], frozenset((r['id'], other))))
    return len(pairs)


def extract_json(text: str) -> dict:
    return json.loads(text[text.index('{'):text.rindex('}') + 1])


def cmd_ingest(scope: str, vid: str, answer_path: Path) -> None:
    rows = ingest(scope, vid, extract_json(answer_path.read_text(encoding='utf-8')))
    out = JUDGE / f'{judge_stem(scope, vid)}-verdicts.jsonl'
    out.write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows), encoding='utf-8')
    print(json.dumps({'verdicts': str(out), 'rows': len(rows)}, ensure_ascii=False))


def cmd_report(work: Path, scope: str, vid: str) -> None:
    corp = probe.corpus()
    _, by_scene = targets(scope, corp)
    rows = result_rows(scope, vid)
    verdicts = [json.loads(line) for line in
                (JUDGE / f'{judge_stem(scope, vid)}-verdicts.jsonl').read_text(encoding='utf-8').splitlines() if line]
    union: dict[str, int] = {}
    pass_only: dict[str, int] = {}
    known: dict[str, bool] = {}
    for v in verdicts:
        for key, f in v['facts'].items():
            union[key] = union.get(key, 0) + int(f['present'])
            pass_only[key] = pass_only.get(key, 0) + int(f['present'] and 'v0' not in f['sources'])
            known[key] = known.get(key, False) or f['already_in_memory']
    keyword: dict[str, list[int]] = {}
    for scene_id, facts in by_scene.items():
        for f in facts:
            hits = [0, 0]
            for rep in range(REPEATS):
                v0 = [r['text'] for r in rows[('v0', scene_id, rep)]['records']]
                ps = [r['text'] for r in rows[('pass', scene_id, rep)]['records']]
                hits[0] += any(probe.has_rule(t, f['rule']) for t in v0)
                hits[1] += any(probe.has_rule(t, f['rule']) for t in v0 + ps)
            keyword[f['key']] = hits
    pass_rows = [r for (kind, _, _), r in rows.items() if kind == 'pass']
    pass_recs = [rec for v in verdicts for rec in v['records'] if rec['source'] == 'pass']
    unsupported = [(v['scene'], v['rep'], rec['id']) for v in verdicts for rec in v['records']
                   if rec['source'] == 'pass' and not rec['supported']]
    entry = {'scope': scope, 'variant_id': vid,
             'judge_union': {k: f'{union[k]}/{REPEATS}' for k in sorted(union)},
             'judge_pass_only': {k: f'{pass_only[k]}/{REPEATS}' for k in sorted(pass_only) if pass_only[k]},
             'keyword_v0_union': {k: f'{h[0]}/{REPEATS} → {h[1]}/{REPEATS}' for k, h in sorted(keyword.items())},
             'known': sorted(k for k, v in known.items() if v),
             'pass_calls': len(pass_rows), 'pass_errors': sum(1 for r in pass_rows if 'error' in r),
             'pass_records_per_call': round(len(pass_recs) / max(len(pass_rows), 1), 2),
             'pass_dropped': sum(r.get('dropped', 0) for r in pass_rows),
             'pass_duplicates': {'memory': sum(1 for rec in pass_recs if rec['duplicate'] == 'memory'),
                                 'v0_pass_pairs': cross_duplicates(verdicts)},
             'pass_unsupported': unsupported,
             'v0_unsupported': sum(1 for v in verdicts for rec in v['records'] if rec['source'] == 'v0' and not rec['supported']),
             'pass_prompt_tokens_avg': round(sum(r.get('prompt_tokens', 0) for r in pass_rows) / max(len(pass_rows), 1)),
             'pass_completion_tokens_avg': round(sum(r.get('completion_tokens', 0) for r in pass_rows) / max(len(pass_rows), 1)),
             'pass_usd': str(sum((Decimal(r.get('usd', '0')) for r in pass_rows if not r.get('cached')), Decimal('0')))}
    if scope == 'patches':
        entry['measure_passed'] = sorted(k for k in probe.MEASURE if not known.get(k) and union.get(k, 0) >= 2)
        entry['measure_passed_pass_only'] = sorted(k for k in probe.MEASURE if not known.get(k) and pass_only.get(k, 0) >= 2)
    else:
        counted = [k for k in union if not known.get(k)]
        entry['control_share'] = round(sum(union[k] for k in counted) / (len(counted) * REPEATS), 3) if counted else None
        entry['control_facts_counted'] = len(counted)
    print(json.dumps(entry, ensure_ascii=False, indent=1))


def cmd_pack_control(work: Path, step: str, out: Path) -> None:
    """Пакети agy для нового контролю: крок 1 — кандидати без сцен латок і старого контролю; крок 2 — обрані сцени."""
    probe.prepare_work(work)
    probe._fresh_dir(out)
    corp = probe.corpus()
    control = {s.id: s for s in corp.control}
    if step == 'step1':
        excluded = set(probe.fact_scenes(corp).values()) | set(probe.chosen_controls())
        pool = [s for s in probe.candidates(work, corp, set(probe.fact_scenes(corp).values())) if s not in excluded]
        (out / 'candidates').mkdir()
        for scene_id in pool:
            (out / 'candidates' / f'{scene_id}.txt').write_text(control[scene_id].text, encoding='utf-8')
        print(json.dumps({'pack': str(out), 'candidates': len(pool), 'excluded': sorted(excluded)}, ensure_ascii=False))
    else:
        chosen = json.loads((APP / 'agy' / 'step1-answer.json').read_text(encoding='utf-8'))['control_scenes']
        clash = set(chosen) & (set(probe.fact_scenes(corp).values()) | set(probe.chosen_controls()))
        if clash:
            raise SystemExit(f'agy обрав виключені сцени: {sorted(clash)}')
        recs = probe.capture(work, probe.CONTROL_BUILD, set(chosen), corp)
        (out / 'scenes').mkdir()
        (out / 'memory').mkdir()
        for scene_id in chosen:
            (out / 'scenes' / f'{scene_id}.txt').write_text(recs[scene_id].text, encoding='utf-8')
            (out / 'memory' / f'{scene_id}.txt').write_text('\n'.join(e.text for e in recs[scene_id].past.events),
                                                            encoding='utf-8')
        print(json.dumps({'pack': str(out), 'scenes': chosen}, ensure_ascii=False))
    (out / 'TASK.md').write_text((APP / 'agy' / f'{step}-task.md').read_text(encoding='utf-8'), encoding='utf-8')


def main(argv=None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--plan', action='store_true')
    parser.add_argument('--paid', action='store_true')
    parser.add_argument('--scope', choices=SCOPES, default='patches')
    parser.add_argument('--round', type=int, default=1)
    parser.add_argument('--vid', help='variant_id проходу; типово — поточний pass.txt')
    parser.add_argument('--pack-judge', type=Path, metavar='OUT')
    parser.add_argument('--ingest', type=Path, metavar='ANSWER')
    parser.add_argument('--report', action='store_true')
    parser.add_argument('--pack-control', choices=('step1', 'step2'))
    parser.add_argument('--out', type=Path)
    args = parser.parse_args(argv)
    vid = args.vid or pass_id()
    if args.pack_control:
        cmd_pack_control(args.work, args.pack_control, args.out)
    elif args.pack_judge:
        cmd_pack_judge(args.work, args.scope, vid, args.pack_judge)
    elif args.ingest:
        cmd_ingest(args.scope, vid, args.ingest)
    elif args.report:
        cmd_report(args.work, args.scope, vid)
    elif args.plan or args.paid:
        cmd_paid(args.work, args.scope, args.round, args.paid)
    elif args.check:
        cmd_check(args.work)


if __name__ == '__main__':
    main()
