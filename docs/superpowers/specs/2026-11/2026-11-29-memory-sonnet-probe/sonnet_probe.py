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
            if (scope, source, scene, rep) not in done:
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


def main(argv=None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--plan', action='store_true')
    parser.add_argument('--paid', action='store_true')
    args = parser.parse_args(argv)
    if args.plan or args.paid:
        cmd_paid(args.work, args.paid)
    elif args.check:
        cmd_check(args.work)


if __name__ == '__main__':
    main()
