"""Порівняння пам’яті двох прогонів стенду узгодженості (wire v4 проти wire v5, #365).

Запуск із кореня репозиторію (без мережі й витрат):
    python docs/superpowers/specs/2026-11/2026-11-28-memory-wire-v5-quality/compare_memory.py \
        --base-run pilot-haiku-pj-diag2 --base-built anne-K2-5d556002ae4fb538 anne-K2-00c368e5620d9c71 \
        --new-run v5-haiku-k2 --config K2

Збірки нового прогону беруться з його `build_stats[*]['built']`; базовий прогін старший за цей запис, тому його
збірки називаються явно (README пояснює вибір). Події сцени — записи журналу, чиє джерело — проза самої сцени
(останній `source_prose_ids` журналу після неї).
"""
import argparse
import json
import pickle
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(r'C:\tmp\continuity-bench')
REPO = Path(__file__).resolve().parents[5]
sys.path[:0] = [str(REPO / 'src'), str(REPO / 'scripts')]


def scene_events(journal):
    if not journal.source_prose_ids:
        return []
    own = journal.source_prose_ids[-1]
    return [e for e in journal.events if e.source_version_id == own]


def count(built_names):
    kinds = Counter()
    scenes = 0
    for name in built_names:
        with (ROOT / 'built' / f'{name}.pkl').open('rb') as handle:
            built = pickle.load(handle)
        for journal in built.journals.values():
            scenes += 1
            for e in scene_events(journal):
                kinds[f'{e.operation} {e.category}'] += 1
                if e.slot and e.operation in ('add', 'update'):
                    kinds['змінені слоти'] += 1
                if e.operation == 'retire' and e.category == 'open_threads':
                    kinds['закриті лінії'] += 1
                if e.resolves_claim_id:
                    kinds['записи-розв’язки ліній'] += 1
                if e.location_ids:
                    kinds['з локаціями'] += 1
                if e.participant_ids:
                    kinds['з учасниками'] += 1
            kinds['усього подій'] += len(scene_events(journal))
    return scenes, kinds


def run_results(label):
    return json.loads((ROOT / 'runs' / label / 'results.json').read_text(encoding='utf-8'))


def validity(results, config):
    calls = retries = 0
    for key, stats in results['build_stats'].items():
        if key.split(':')[0] == config:
            calls += stats.get('memory_calls', 0)
            retries += stats.get('memory_retries', 0)
    return calls, retries


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--base-run', required=True)
    p.add_argument('--base-built', nargs='+', required=True)
    p.add_argument('--new-run', required=True)
    p.add_argument('--config', default='K2')
    args = p.parse_args()
    base, new = run_results(args.base_run), run_results(args.new_run)
    new_built = [s['built'] for k, s in new['build_stats'].items() if k.split(':')[0] == args.config]
    rows = {}
    for name, results, built in (('v4 (база)', base, args.base_built), ('v5', new, new_built)):
        scenes, kinds = count(built)
        calls, retries = validity(results, args.config)
        metric = results['metrics'][args.config][0]
        rows[name] = (scenes, kinds, calls, retries, metric, built)
    print(f'Конфігурація {args.config}; збірки: ' + '; '.join(f'{n}: {", ".join(r[5])}' for n, r in rows.items()))
    print()
    print('| показник | v4 (база) | v5 |')
    print('|---|---|---|')
    b, n = rows['v4 (база)'], rows['v5']
    print(f'| сцен у збірках | {b[0]} | {n[0]} |')
    print(f'| викликів пам’яті / повторів | {b[2]} / {b[3]} | {n[2]} / {n[3]} |')
    for name in ('частка валідних першої відповіді',):
        rate = lambda r: f'{(r[2] - r[3]) / r[2]:.1%}' if r[2] else '—'
        print(f'| {name} | {rate(b)} | {rate(n)} |')
    for key in sorted(set(b[1]) | set(n[1])):
        print(f'| {key} | {b[1].get(key, 0)} | {n[1].get(key, 0)} |')
    for key in ('found', 'patches', 'recall', 'precision', 'control_findings', 'control_false_alarms', 'arguable',
                'fabricated', 'usd'):
        fmt = lambda v: f'{v:.3f}' if isinstance(v, float) else str(v)
        print(f'| check: {key} | {fmt(b[4].get(key))} | {fmt(n[4].get(key))} |')


if __name__ == '__main__':
    main()
