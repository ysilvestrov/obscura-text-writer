"""Крок 3 офлайн-проби короткого входу: покриття@M за правилом RULE.md, без моделей.

    python coverage.py EXPORT.json ORDERS.json [BASE_LABEL]   # пише results.json поруч

Покриття@M — частка помилок, для яких хоч один потрібний (за суддею) claim id стоїть серед перших M пунктів списку
сцени помилки. Довідково — чи потрібний запис був у поточному вході K1 і K1f@40 прогону BASE_LABEL (`inputs_log`).
"""
import json
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent
ROUNDS = {1: (('R', 'E', 'H', 'LEX'), ('R', 'E', 'H')), 2: (('S', 'SL', 'SN', 'LEX'), ('S', 'SL', 'SN'))}
SIZES = (20, 40, 80)
THRESHOLD = 20  # of 25 judged errors


def best_rank(order: list[str], needed: list[str]) -> int | None:
    pos = {c: n for n, c in enumerate(order, 1)}
    found = [pos[c] for c in needed if c in pos]
    return min(found) if found else None


def coverage(ranks: dict[str, int | None], m: int, ids) -> int:
    return sum(1 for p in ids if ranks[p] is not None and ranks[p] <= m)


def choose(table: dict, preference: tuple) -> dict:
    """The rule of RULE.md over table[method][size] = covered count (of 25); a tie goes to the earlier method."""
    method = max(preference, key=lambda k: (table[k][40], -preference.index(k)))
    size = next((m for m in SIZES if table[method][m] >= THRESHOLD), None)
    return {'method': method, 'M': size, 'paid_run': size is not None}


def current_input(base: dict, errors: dict) -> dict:
    out = {}
    for config in ('K1', 'K1f'):
        run = next(r for r in base['runs'] if r['config'] == config and r['arm'] == 'patched')
        out[config] = {p: bool(set(e['needed']) & set(run['inputs_log'].get(e['scene'], {}).get('claim_ids', ())))
                       for p, e in errors.items()}
    return out


def main(export_path: str, orders_path: str, base_label: str = 'anne-full-sel40') -> dict:
    export = json.loads(Path(export_path).read_text(encoding='utf-8'))
    orders = json.loads(Path(orders_path).read_text(encoding='utf-8'))['orders']['patched']
    methods, preference = ROUNDS[2 if 'S' in next(iter(orders.values())) else 1]
    errors = {p: e for p, e in export['errors'].items() if e['needed']}
    ranks = {k: {p: best_rank(orders[e['scene']][k], e['needed']) for p, e in errors.items()} for k in methods}
    groups = {'all': sorted(errors), 'old9': sorted(p for p, e in errors.items() if e['old']),
              'new': sorted(p for p, e in errors.items() if not e['old'])}
    table = {g: {k: {m: coverage(ranks[k], m, ids) for m in SIZES} for k in methods} for g, ids in groups.items()}
    out = {'judged': len(errors), 'groups': {g: len(v) for g, v in groups.items()}, 'coverage': table,
           'round': 2 if 'S' in methods else 1, 'choice': choose(table['all'], preference), 'ranks': ranks,
           'items_in_error_scenes': {p: len(orders[e['scene']]['LEX']) for p, e in errors.items()},
           'name_matched_share': {p: orders[e['scene']]['name_matched'] / max(1, len(orders[e['scene']]['LEX']))
                                  for p, e in errors.items()}}
    root = Path(r'C:\work\bench\continuity-bench\runs') / base_label / 'results.json'
    if root.exists():
        base = json.loads(root.read_text(encoding='utf-8'))
        cur = current_input(base, errors)
        out['current_input'] = {c: {g: sum(cur[c][p] for p in ids) for g, ids in groups.items()} for c in cur}
    return out


if __name__ == '__main__':
    report = main(*sys.argv[1:4])
    (APP / ('results.json' if report['round'] == 1 else f'results-{report["round"]}.json')).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({k: report[k] for k in ('judged', 'groups', 'coverage', 'choice', 'current_input') if k in report},
                     ensure_ascii=False, indent=1))
