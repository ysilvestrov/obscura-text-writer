"""Аналіз проб A і B (spec 2026-11-30-selection-replication-design.md), без викликів моделей.

A: python analyze.py a LABEL            — K1 / K1f@40: повнота на 18 нових помилках (поза head-55k-each) і на всіх 27
B: python analyze.py b LABEL_B BASE     — Sonnet (LABEL_B) проти Haiku (BASE = k1f-sel40) на тих самих сценах:
                                          повнота на 9 помилках, хибні тривоги на вибірці контролю, точність у сценах помилок
Повнота — як у score.metrics: знахідка-влучання патча в кошику planted або wrong_fact_place; середня за повторами.
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path[:0] = [str(ROOT / 'scripts'), str(ROOT / 'src')]
from continuity_bench.score import CORRECT_BASKETS, FALSE_ALARM_BASKETS, HIT_BASKETS  # noqa: E402

BENCH = Path(os.environ.get('OBSCURA_BENCH_DIR', r'C:\work\bench')) / 'continuity-bench'
if not (BENCH / 'runs').exists():
    BENCH = Path(os.environ.get('OBSCURA_BENCH_DIR', r'C:\work\bench'))


def results(label: str) -> dict:
    return json.loads((BENCH / 'runs' / label / 'results.json').read_text(encoding='utf-8'))


def baskets(run: dict) -> dict[str, str]:
    return {**run['classified']['baskets'], **run['judged']}


def found(run: dict) -> set[str]:
    b = baskets(run)
    return {p for p, i in run['classified']['hits'].items() if b.get(str(i)) in HIT_BASKETS}


def recall(runs: list[dict], patches: set[str]) -> float | None:
    if not runs or not patches:
        return None
    return sum(len(found(r) & patches) / len(patches) for r in runs) / len(runs)


def per_patch(runs: list[dict], patches: set[str]) -> dict[str, int]:
    return {p: sum(p in found(r) for r in runs) for p in sorted(patches)}


def control_alarms(run: dict, scenes: set[str] | None = None) -> int:
    b = baskets(run)
    return sum(b.get(str(i)) in FALSE_ALARM_BASKETS for i, f in enumerate(run['findings'])
               if scenes is None or f['scene'] in scenes)


def precision(runs: list[dict], scenes: set[str] | None = None) -> float | None:
    """Mean over runs of the per-run precision (as score.metrics), optionally over the findings in `scenes` only."""
    shares = []
    for r in runs:
        b, good, total = baskets(r), 0, 0
        for i, f in enumerate(r['findings']):
            if scenes is not None and f['scene'] not in scenes:
                continue
            k = b.get(str(i))
            if k in ('duplicate', 'arguable'):
                continue
            total += 1
            good += k in CORRECT_BASKETS
        if total:
            shares.append(good / total)
    return sum(shares) / len(shares) if shares else None


def runs_of(res: dict, config: str, arm: str) -> list[dict]:
    return [r for r in res['runs'] if r['config'] == config and r['arm'] == arm]


def words(res: dict, arm: str, scenes: set[str] | None = None) -> int:
    return sum(w for sid, _book, _n, w in res['scenes'][arm] if scenes is None or sid in scenes)


def probe_a(label: str) -> dict:
    res = results(label)
    every = {p['id'] for p in res['patches']}
    base = {p['id'] for p in results('k1f-sel40')['patches']}
    new = every - base
    out = {'label': label, 'patches': {'all': len(every), 'new': len(new)}, 'configs': {}}
    for c in sorted({r['config'] for r in res['runs']}):
        patched, control = runs_of(res, c, 'patched'), runs_of(res, c, 'control')
        alarms = sum(control_alarms(r) for r in control) / max(1, len(control))
        out['configs'][c] = {
            'repeats': len(patched),
            'recall_new': recall(patched, new), 'recall_all': recall(patched, every), 'recall_old9': recall(patched, base),
            'per_patch_new': per_patch(patched, new),
            'precision': precision(patched),
            'control_false_alarms': alarms,
            'control_false_alarms_per_10k': alarms * 10_000 / words(res, 'control'),
            'metrics': res['metrics'].get(c),
        }
    k1, sel = out['configs'].get('K1'), out['configs'].get('K1f')
    if k1 and sel:
        r, fa = sel['recall_new'] - k1['recall_new'], sel['control_false_alarms_per_10k'] - k1['control_false_alarms_per_10k']
        out['verdict'] = 'так' if r >= 0.11 and fa <= 0.5 else ('ні' if sel['recall_new'] <= k1['recall_new'] else 'частково')
        out['delta'] = {'recall_new': r, 'fa_per_10k': fa}
    out['costs'] = {'cost_total_usd': res.get('cost_total_usd'), 'label_spent_usd': res.get('label_spent_usd')}
    out['memory_failed'] = {k: {f: v[f] for f in ('memory_failed', 'pass_failed') if v.get(f)}
                            for k, v in res.get('build_stats', {}).items()}
    return out


def probe_b(label: str, base_label: str) -> dict:
    res, base = results(label), results(base_label)
    patches = {p['id'] for p in res['patches']}
    error_scenes = {f['scene'] for r in runs_of(res, 'K1f', 'patched') for f in r['findings']}
    meta = res['meta']['identity']
    checked_patched = set(next(iter(runs_of(res, 'K1f', 'patched')))['inputs_log'])
    checked_control = set(next(iter(runs_of(res, 'K1f', 'control')))['inputs_log'])
    out = {'label': label, 'base': base_label, 'check_model': meta.get('check_model'),
           'error_scenes': sorted(checked_patched), 'control_sample': sorted(checked_control), 'arms': {}}
    del error_scenes
    for name, r in (('sonnet', res), ('haiku', base)):
        patched, control = runs_of(r, 'K1f', 'patched'), runs_of(r, 'K1f', 'control')
        alarms = sum(control_alarms(x, checked_control) for x in control) / max(1, len(control))
        out['arms'][name] = {
            'repeats': len(patched), 'recall': recall(patched, patches), 'per_patch': per_patch(patched, patches),
            'precision_error_scenes': precision(patched, checked_patched),
            'control_false_alarms': alarms,
            'control_false_alarms_per_10k': alarms * 10_000 / words(base, 'control', checked_control),
        }
    s, h = out['arms']['sonnet'], out['arms']['haiku']
    dr, dfa = s['recall'] - h['recall'], s['control_false_alarms_per_10k'] - h['control_false_alarms_per_10k']
    out['delta'] = {'recall': dr, 'fa_per_10k': dfa}
    out['verdict'] = 'так' if dr >= 0.11 and dfa <= 0.5 else ('ні' if s['recall'] <= h['recall'] else 'частково')
    out['costs'] = {'cost_total_usd': res.get('cost_total_usd'), 'label_spent_usd': res.get('label_spent_usd')}
    return out


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    kind, *labels = sys.argv[1:]
    report = probe_a(*labels) if kind == 'a' else probe_b(*labels)
    (Path(__file__).parent / f'report-{kind}.json').write_text(json.dumps(report, ensure_ascii=False, indent=1),
                                                                encoding='utf-8')
    print(json.dumps({k: v for k, v in report.items() if k not in ('error_scenes', 'control_sample')},
                     ensure_ascii=False, indent=1)[:4000])
