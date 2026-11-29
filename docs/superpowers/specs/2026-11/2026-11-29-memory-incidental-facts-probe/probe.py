"""Точкова проба сталих побіжних фактів пам'яті (специфікація 2026-11-29-memory-incidental-facts-probe-design.md).

Відтворює запити пам'яті K2 зі збірок бекапу стенда без мережі, підміняє лише текст інструкцій вбудованого промпту v5
й робить платні виклики Haiku з межею бюджету. Бекап лише читається; нові відповіді, леджер і білінг — у теці --work.

Запуск із кореня репозиторію (.venv проєкту):
    python <цей файл> --check --work <тека>
"""
import argparse
import contextlib
import hashlib
import json
import pickle
import shutil
import sys
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

REPO = Path(__file__).resolve().parents[5]
sys.path[:0] = [str(REPO / 'scripts'), str(REPO / 'src')]
APP = Path(__file__).resolve().parent
# Джерело стенда, лише читання. Раунди 1–3 читали бекап C:\backup\tmp-2026-11-29\continuity-bench; власник
# переніс його назад у C:\tmp\continuity-bench, звідки читав контроль.
BACKUP = Path(r'C:\tmp\continuity-bench')
for _need in ('built', 'cache'):
    if not (BACKUP / _need).is_dir():
        raise SystemExit(f'у джерелі стенда {BACKUP} немає {_need}/')
for _book in ('anne1', 'anne2'):
    if not (BACKUP / 'texts' / f'{_book}.txt').is_file():
        raise SystemExit(f'у джерелі стенда {BACKUP} немає texts/{_book}.txt')
for _build in ('anne-K2-7919b7c1a6f0e371', 'anne-K2-89027e0d2c0b9fff'):
    if not (BACKUP / 'built' / f'{_build}.pkl').is_file():
        raise SystemExit(f'у джерелі стенда {BACKUP} немає built/{_build}.pkl')

import continuity_bench.corpus as corpus_mod  # noqa: E402

corpus_mod.ROOT = BACKUP


def _no_download(url, sha256=None):
    raise SystemExit(f'завантаження {url} заборонене: проба читає джерело стенда лише офлайн')


corpus_mod.download = _no_download  # fetch стенда ніколи не піде в мережу й не писатиме в джерело
from continuity_bench import inputs, mirror, run, transport as transport_mod  # noqa: E402
from continuity_bench.ledger import Ledger  # noqa: E402
from continuity_bench.patches import normalize  # noqa: E402

for _module in (inputs, run, transport_mod):
    _module.ROOT = BACKUP

HAIKU = 'claude-haiku-5-5'
PATCH_BUILD = 'anne-K2-7919b7c1a6f0e371'
CONTROL_BUILD = 'anne-K2-89027e0d2c0b9fff'
MEASURE = ('d01', 'd13', 'd23', 'd24', 'd27')
REGRESS = ('d05', 'd14', 'd19', 'd26')
VARIANTS = ('V0', 'V1', 'V2', 'V3')
V1_ANCHOR = 'Go through the four categories in turn (facts, timeline, character_states, open_threads)'
V2_ANCHOR = 'Up to 3 add per category and up to 12 add in total;'
FACTS_LIMIT_V2 = 5


@dataclass
class Rec:
    scene: str
    book: object
    item: object
    past: object
    sources: dict
    numbers: dict
    text: str


class Offline:
    def complete(self, *args, **kwargs):
        raise SystemExit('UNCACHED CALL: відтворення збірки потребує мережі')


class ReadOnlyLedger(Ledger):
    def record(self, *args, **kwargs):
        raise SystemExit('LEDGER WRITE під час відтворення')


def prepare_work(work: Path) -> None:
    """Робоча копія кешу, леджера й білінгу з бекапу; бекап не змінюється."""
    work.mkdir(parents=True, exist_ok=True)
    for name in ('cache', 'billing'):
        if not (work / name).exists():
            shutil.copytree(BACKUP / name, work / name)
    if not (work / 'spend.json').exists():
        shutil.copy2(BACKUP / 'spend.json', work / 'spend.json')


def load_build(name: str):
    with (BACKUP / 'built' / f'{name}.pkl').open('rb') as handle:
        return pickle.load(handle)


def offline_transport(work: Path):
    return transport_mod.Transport(HAIKU, ReadOnlyLedger(work / 'spend.json'), work / 'cache', Offline(),
                                   billing_dir=work / 'billing')


def corpus():
    return run.load_corpus('dev', 'head-55k-each')


def fact_scenes(corp) -> dict[str, str]:
    """Латка → сцена, де вперше стоїть її fact_quote (у тексті з латками)."""
    result = {}
    for patch in corp.patches:
        quote = normalize(patch.fact_quote)
        hits = [s.id for s in sorted(corp.patched, key=lambda s: (s.book, s.index)) if quote in normalize(s.text)]
        if not hits:
            raise SystemExit(f'fact_quote латки {patch.id} не знайдено')
        result[patch.id] = hits[0]
    return result


def capture(work: Path, build: str, scene_ids: set[str] | None, corp=None) -> dict[str, Rec]:
    """Відтворення збірки K2: пам'ять кожної сцени береться з pickle збірки, запити запам'ятовуються."""
    corp = corp or corpus()
    built = load_build(build)
    scenes = corp.patched if build == PATCH_BUILD else corp.control
    seen: dict[str, Rec] = {}
    original = inputs._memory

    def replay(transport, role, book, scene, past, sources, numbers, text, stats):
        if scene_ids is None or scene.id in scene_ids:
            seen[scene.id] = Rec(scene.id, book, scene, past, dict(sources), dict(numbers), text)
        return built.journals[scene.id]

    inputs._memory = replay
    try:
        haiku = offline_transport(work)
        role = mirror.memory_role(haiku.settings.provider)
        inputs._build(scenes, sorted(corp.books, key=lambda b: b.order), 'K2', haiku, role,
                      cast=corp.cast, bible=None, patches=[])
    finally:
        inputs._memory = original
    return seen


def variant_text(name: str) -> str:
    return (APP / 'variants' / f'{name}.txt').read_text(encoding='utf-8').strip()


def apply_variant(system: str, variant: str) -> str:
    if variant == 'V0':
        return system
    out = system
    if variant in ('V1', 'V3'):
        if out.count(V1_ANCHOR) != 1:
            raise SystemExit(f'якір V1 знайдено {out.count(V1_ANCHOR)} раз')
        start = out.index(V1_ANCHOR)
        end = out.index('\n', start)
        out = out[:end + 1] + variant_text('V1') + '\n' + out[end + 1:]
    if variant in ('V2', 'V3'):
        if out.count(V2_ANCHOR) != 1:
            raise SystemExit(f'якір V2 знайдено {out.count(V2_ANCHOR)} раз')
        out = out.replace(V2_ANCHOR, variant_text('V2'))
    return out


def role_for(transport):
    return mirror.memory_role(transport.settings.provider)


def request_for(rec: Rec, variant: str, role):
    request = mirror.memory_request(role, rec.book, rec.item, rec.past, rec.text, rec.numbers)
    return request, apply_variant(request.system, variant)


@contextlib.contextmanager
def limit_patch(active: bool):
    """V2/V3: порушення add_limit для facts.add відкидається, якщо додавань facts не більше FACTS_LIMIT_V2."""
    from storygen.memory import wire_v5
    original = wire_v5.check_v5

    def patched(data, previous, bounds):
        found, split = original(data, previous, bounds)
        facts = sum(1 for item in (data.get('add') or []) if isinstance(item, dict) and item.get('category') == 'facts')
        if facts <= FACTS_LIMIT_V2:
            found = [v for v in found if not (v.code == 'add_limit' and v.operation == 'facts.add')]
        return found, split

    if active:
        wire_v5.check_v5 = patched
    try:
        yield
    finally:
        wire_v5.check_v5 = original


def has_rule(text: str, rule: list[list[str]]) -> bool:
    low = (text or '').lower()
    return all(any(word.lower() in low for word in group) for group in rule)


def score(new_events, past_events, rule) -> dict:
    hit = any(has_rule(e.text, rule) for e in new_events)
    quote_only = not hit and any(
        has_rule(' '.join([e.quote or '', *e.supporting_quotes]), rule) for e in new_events)
    known = any(has_rule(e.text, rule) for e in past_events)
    return {'hit': hit, 'quote_only': quote_only, 'known': known}


def candidates(work: Path, corp, fact_scene_ids: set[str]) -> list[str]:
    recs = capture(work, CONTROL_BUILD, None, corp)
    haiku = offline_transport(work)
    role = role_for(haiku)
    good = []
    for scene_id, rec in sorted(recs.items()):
        if scene_id in fact_scene_ids or not scene_id.startswith(('anne1-', 'anne2-')):
            continue
        try:
            request, _ = request_for(rec, 'V0', role)
        except Exception:  # MemoryOverflow: сцена не відтворюється
            continue
        if not request.narrowed:
            good.append(scene_id)
    return good


def cmd_check(work: Path) -> None:
    prepare_work(work)
    corp = corpus()
    facts = fact_scenes(corp)
    haiku = offline_transport(work)
    role = role_for(haiku)
    for build in (PATCH_BUILD, CONTROL_BUILD):
        recs = capture(work, build, set(facts.values()), corp)
        assert set(recs) == set(facts.values()), (build, sorted(recs))
        for scene_id, rec in sorted(recs.items()):
            base = mirror.memory_request(role, rec.book, rec.item, rec.past, rec.text, rec.numbers)
            req0, sys0 = request_for(rec, 'V0', role)
            assert sys0 == base.system and req0.user == base.user and req0.fragments == base.fragments, scene_id
            for variant in ('V1', 'V2', 'V3'):
                req, system = request_for(rec, variant, role)
                assert req.user == base.user and req.fragments == base.fragments, (scene_id, variant)
                assert system != base.system, (scene_id, variant)
                # Зміна — рівно вставка V1 і/або заміна рядка ліміту: відкат її дає побайтово базовий текст.
                undone = system
                if variant in ('V1', 'V3'):
                    assert undone.count(variant_text('V1') + '\n') == 1, (scene_id, variant)
                    undone = undone.replace(variant_text('V1') + '\n', '', 1)
                if variant in ('V2', 'V3'):
                    assert V2_ANCHOR not in undone and undone.count(variant_text('V2')) == 1, (scene_id, variant)
                    undone = undone.replace(variant_text('V2'), V2_ANCHOR, 1)
                assert undone == base.system, (scene_id, variant, 'зміна не лише інструкцій')
    pool = candidates(work, corp, set(facts.values()))
    print(json.dumps({'check': 'ok', 'fact_scenes': facts, 'candidates': len(pool)}, ensure_ascii=False))


def _fresh_dir(out: Path) -> None:
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f'тека пакета {out} не порожня')
    out.mkdir(parents=True, exist_ok=True)


def cmd_pack_step1(work: Path, out: Path) -> None:
    prepare_work(work)
    _fresh_dir(out)
    corp = corpus()
    facts = fact_scenes(corp)
    patched = {s.id: s for s in corp.patched}
    items = [{'id': p.id, 'scene': facts[p.id], 'fact_quote': p.fact_quote, 'note': p.note, 'text': patched[facts[p.id]].text}
             for p in sorted(corp.patches, key=lambda p: p.id)]
    (out / 'patches.json').write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding='utf-8')
    control = {s.id: s for s in corp.control}
    pool = candidates(work, corp, set(facts.values()))
    (out / 'candidates').mkdir()
    for scene_id in pool:
        (out / 'candidates' / f'{scene_id}.txt').write_text(control[scene_id].text, encoding='utf-8')
    shutil.copy2(APP / 'codex' / 'step1-task.md', out / 'TASK.md')
    print(json.dumps({'pack': str(out), 'patches': len(items), 'candidates': len(pool)}, ensure_ascii=False))


def chosen_controls() -> list[str]:
    return json.loads((APP / 'codex' / 'step1-answer.json').read_text(encoding='utf-8'))['control_scenes']


def cmd_pack_step2(work: Path, out: Path) -> None:
    prepare_work(work)
    _fresh_dir(out)
    corp = corpus()
    chosen = chosen_controls()
    recs = capture(work, CONTROL_BUILD, set(chosen), corp)
    (out / 'scenes').mkdir()
    (out / 'memory').mkdir()
    for scene_id in chosen:
        rec = recs[scene_id]
        (out / 'scenes' / f'{scene_id}.txt').write_text(rec.text, encoding='utf-8')
        (out / 'memory' / f'{scene_id}.txt').write_text('\n'.join(e.text for e in rec.past.events), encoding='utf-8')
    shutil.copy2(APP / 'codex' / 'step2-task.md', out / 'TASK.md')
    print(json.dumps({'pack': str(out), 'scenes': chosen}, ensure_ascii=False))


def patch_rules() -> dict:
    return json.loads((APP / 'codex' / 'step1-answer.json').read_text(encoding='utf-8'))['patch_rules']


def cmd_calibrate(work: Path) -> None:
    """Правила латок по нових записах сцен фактів у всіх збірках anne-K* бекапу (без мережі)."""
    corp = corpus()
    facts = fact_scenes(corp)
    rules = patch_rules()
    rows = {}
    for path in sorted((BACKUP / 'built').glob('anne-K*.pkl')):
        built = load_build(path.stem)
        order = list(built.journals)
        row = {}
        for patch_id, scene_id in sorted(facts.items()):
            if scene_id not in built.journals:
                row[patch_id] = None
                continue
            index = order.index(scene_id)
            previous = order[index - 1] if index and order[index - 1].split('-')[0] == scene_id.split('-')[0] else None
            past = built.journals[previous].events if previous else []
            new = built.journals[scene_id].events[len(past):]
            result = score(new, past, rules[patch_id])
            row[patch_id] = 'T' if result['hit'] else 'q' if result['quote_only'] else 'k' if result['known'] else '.'
        rows[path.stem] = row
    (APP / 'calibration.json').write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding='utf-8')
    for name, row in rows.items():
        print(name, ' '.join(f'{k}:{v or "-"}' for k, v in row.items()))


LIMIT = Decimal('1.00')
REPEATS = 3
RESULTS = APP / 'results.jsonl'


def control_facts() -> list[dict]:
    return json.loads((APP / 'codex' / 'step2-answer.json').read_text(encoding='utf-8'))['facts']


def variant_id(variant: str) -> str:
    parts = [variant]
    if variant in ('V1', 'V3'):
        parts.append(variant_text('V1'))
    if variant in ('V2', 'V3'):
        parts.append(variant_text('V2'))
    return hashlib.sha256('\n'.join(parts).encode('utf-8')).hexdigest()[:12]


def targets(scope: str, corp) -> tuple[str, dict[str, list[tuple[str, list]]]]:
    """Збірка й для кожної сцени — список (ключ мірки, правило)."""
    if scope == 'patches':
        rules = patch_rules()
        by_scene: dict[str, list] = {}
        for patch_id, scene_id in sorted(fact_scenes(corp).items()):
            by_scene.setdefault(scene_id, []).append((patch_id, rules[patch_id]))
        return PATCH_BUILD, by_scene
    by_scene = {}
    for number, fact in enumerate(control_facts()):
        by_scene.setdefault(fact['scene'], []).append((f"c{number:02d}", fact['rule']))
    return CONTROL_BUILD, by_scene


def start_spent(work: Path, ledger: Ledger) -> Decimal:
    marker = work / 'probe-start.json'
    if not marker.exists():
        marker.write_text(json.dumps({'spent': str(ledger.spent())}), encoding='utf-8')
    return Decimal(json.loads(marker.read_text(encoding='utf-8'))['spent'])


def cmd_paid(work: Path, scope: str, variants: list[str], round_no: int, paid: bool) -> None:
    prepare_work(work)
    corp = corpus()
    build, by_scene = targets(scope, corp)
    recs = capture(work, build, set(by_scene), corp)
    if paid:
        transport_mod.load_env_key()
    ledger = Ledger(work / 'spend.json')
    real = transport_mod.Transport(HAIKU, ledger, work / 'cache', None if paid else Offline(), billing_dir=work / 'billing')
    role = role_for(real)
    plan = []
    for scene_id in sorted(by_scene):
        for variant in variants:
            request, system = request_for(recs[scene_id], variant, role)
            body = real._body('memory', system, request.user, None, request.fragments, role)
            plan.append((scene_id, variant, request, system, real._estimate(body)))
    calls = len(plan) * REPEATS
    upper = sum((p[4] for p in plan), Decimal('0')) * REPEATS
    print(json.dumps({'scope': scope, 'round': round_no, 'variants': variants, 'scenes': sorted(by_scene), 'calls': calls,
                      'estimate_upper_usd': str(upper.quantize(Decimal('0.0001')))}, ensure_ascii=False))
    if not paid:
        return
    start = start_spent(work, ledger)
    done = set()
    if RESULTS.exists():
        for line in RESULTS.read_text(encoding='utf-8').splitlines():
            if line.strip():
                r = json.loads(line)
                done.add((r['scope'], r['variant_id'], r['scene'], r['rep']))
    with RESULTS.open('a', encoding='utf-8') as out:
        for scene_id, variant, request, system, estimate in plan:
            rec = recs[scene_id]
            for rep in range(REPEATS):
                if (scope, variant_id(variant), scene_id, rep) in done:
                    continue  # уже виміряно (цей чи попередній раунд): той самий текст варіанта не міряється вдруге
                spent = ledger.spent() - start
                if spent + estimate > LIMIT:
                    raise SystemExit(f'BUDGET STOP: витрачено {spent}, оцінка виклику {estimate}, межа {LIMIT}')
                row = {'round': round_no, 'scope': scope, 'variant': variant, 'variant_id': variant_id(variant),
                       'scene': scene_id, 'rep': rep}
                real.last = None  # інакше відмова до виклику успадкує ціну й токени попереднього
                try:
                    reply = real.call('memory', system, request.user, None, f'probe-facts:{variant}:{scene_id}',
                                      fragments=request.fragments, salt=f'probe:{variant}:rep{rep}', settings=role)
                    with limit_patch(variant in ('V2', 'V3')):
                        journal = mirror.parse_answer(role, request, rec.past, rec.sources, reply, scene_id, rec.text,
                                                      rec.item.heads['prose'])
                    new = journal.events[len(rec.past.events):]
                    row['records'] = [{'category': e.category, 'operation': e.operation, 'text': e.text} for e in new]
                    row['new_facts'] = sum(1 for e in new if e.category == 'facts' and e.operation == 'add')
                    row['new_total'] = len(new)
                    row['scores'] = {key: score(new, rec.past.events, rule) for key, rule in by_scene[scene_id]}
                except Exception as exc:  # відмова провайдера чи перевірки: рахується як повтор без факту
                    row['error'] = f'{type(exc).__name__}: {str(exc)[:300]}'
                    row['scores'] = {key: {'hit': False, 'quote_only': False,
                                           'known': any(has_rule(e.text, rule) for e in rec.past.events)}
                                     for key, rule in by_scene[scene_id]}
                last = real.last
                if last is not None:
                    row.update(prompt_tokens=last.prompt_tokens, completion_tokens=last.completion_tokens,
                               usd=str(last.usd), cached=last.cached)
                row['spent_since_start'] = str(ledger.spent() - start)
                out.write(json.dumps(row, ensure_ascii=False) + '\n')
                out.flush()
                print(scene_id, variant, rep, row.get('error') or {k: v['hit'] for k, v in row['scores'].items()},
                      row['spent_since_start'])


def cmd_report(round_no: int | None) -> None:
    rows = [json.loads(line) for line in RESULTS.read_text(encoding='utf-8').splitlines() if line.strip()]
    if round_no is not None:
        rows = [r for r in rows if r['round'] == round_no or (r['variant'] == 'V0' and r['scope'] == 'patches')]
    groups: dict[tuple, list] = {}
    for r in rows:
        groups.setdefault((r['scope'], r['round'], r['variant'], r['variant_id']), []).append(r)
    summary = []
    for (scope, round_no_, variant, vid), items in sorted(groups.items()):
        hits: dict[str, list[bool]] = {}
        quote: dict[str, int] = {}
        known: dict[str, bool] = {}
        for r in items:
            for key, s in r['scores'].items():
                hits.setdefault(key, []).append(s['hit'])
                quote[key] = quote.get(key, 0) + int(s['quote_only'])
                known[key] = known.get(key, False) or s['known']
        entry = {'scope': scope, 'round': round_no_, 'variant': variant, 'variant_id': vid, 'calls': len(items),
                 'errors': sum(1 for r in items if 'error' in r),
                 'hits': {k: f'{sum(v)}/{len(v)}' for k, v in sorted(hits.items())},
                 'quote_only': {k: v for k, v in sorted(quote.items()) if v},
                 'known': sorted(k for k, v in known.items() if v),
                 'avg_new_facts': round(sum(r.get('new_facts', 0) for r in items) / len(items), 2),
                 'avg_new_total': round(sum(r.get('new_total', 0) for r in items) / len(items), 2),
                 'avg_completion_tokens': round(sum(r.get('completion_tokens', 0) for r in items) / len(items), 1),
                 'usd': str(sum((Decimal(r.get('usd', '0')) for r in items if not r.get('cached')), Decimal('0')))}
        if scope == 'patches':
            # Факт, уже записаний у попередній пам'яті, — «відомо»: ні пропуском, ні утриманням не рахується.
            entry['measure_passed'] = sorted(k for k in MEASURE if not known.get(k) and sum(hits.get(k, [])) >= 2)
            entry['regress_kept'] = sorted(k for k in REGRESS if not known.get(k) and sum(hits.get(k, [])) >= 2)
        else:
            # Факт, уже записаний у попередній пам'яті, — «відомо», не пропуск: поза знаменником (специфікація §5).
            flat = [h for k, v in hits.items() if not known.get(k) for h in v]
            entry['control_share'] = round(sum(flat) / len(flat), 3) if flat else None
            entry['control_facts_counted'] = sum(1 for k in hits if not known.get(k))
        summary.append(entry)
    print(json.dumps(summary, ensure_ascii=False, indent=1))


def main(argv=None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--pack', choices=('step1', 'step2'))
    parser.add_argument('--out', type=Path)
    parser.add_argument('--calibrate', action='store_true')
    parser.add_argument('--plan', action='store_true')
    parser.add_argument('--paid', action='store_true')
    parser.add_argument('--report', action='store_true')
    parser.add_argument('--scope', choices=('patches', 'control'), default='patches')
    parser.add_argument('--variants', default=','.join(VARIANTS))
    parser.add_argument('--round', type=int, default=1)
    args = parser.parse_args(argv)
    if args.plan or args.paid:
        cmd_paid(args.work, args.scope, args.variants.split(','), args.round, args.paid)
        return
    if args.report:
        cmd_report(None)
        return
    if args.check:
        cmd_check(args.work)
    elif args.pack == 'step1':
        cmd_pack_step1(args.work, args.out)
    elif args.pack == 'step2':
        cmd_pack_step2(args.work, args.out)
    elif args.calibrate:
        cmd_calibrate(args.work)


if __name__ == '__main__':
    main()
