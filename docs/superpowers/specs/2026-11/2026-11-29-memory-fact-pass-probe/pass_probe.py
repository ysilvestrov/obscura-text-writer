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


def split_records(new_events, kind: str) -> tuple[list[dict], int]:
    """Нові записи сцени; для проходу лишаються тільки facts.add, решта — порушення дисципліни."""
    records = [{'category': e.category, 'operation': e.operation, 'text': e.text} for e in new_events]
    if kind == 'v0':
        return records, 0
    kept = [r for r in records if r['category'] == 'facts' and r['operation'] == 'add']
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
    v0_paid = paid and scope == 'control_new'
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
    upper = sum((p[5] for p, _ in todo if p[1] == 'pass' or v0_paid), Decimal('0'))
    print(json.dumps({'scope': scope, 'round': round_no, 'pass_id': pass_id(), 'scenes': sorted(by_scene),
                      'calls_todo': len(todo), 'paid_calls': sum(1 for p, _ in todo if p[1] == 'pass' or v0_paid),
                      'estimate_upper_usd': str(upper.quantize(Decimal('0.0001')))}, ensure_ascii=False))
    if not paid:
        for (scene_id, kind, request, system, transport, _), rep in todo:
            if kind == 'v0':  # перевірка без мережі: усі V0 латок і старого контролю є в кеші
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
                row['records'], row['dropped'] = split_records(journal.events[len(rec.past.events):], kind)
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


def main(argv=None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--plan', action='store_true')
    parser.add_argument('--paid', action='store_true')
    parser.add_argument('--scope', choices=SCOPES, default='patches')
    parser.add_argument('--round', type=int, default=1)
    args = parser.parse_args(argv)
    if args.plan or args.paid:
        cmd_paid(args.work, args.scope, args.round, args.paid)
    elif args.check:
        cmd_check(args.work)


if __name__ == '__main__':
    main()
