"""Аналіз прогону K1f з пошуком за записами сцени (spec 2026-12-01-record-search-run-design.md), без викликів моделей.

    python analyze.py LABEL [BASE]       # BASE типово anne-full-sel40 (K1 і K1f@40 лексичний)

Повнота рахується на тих самих сценах: знахідки обох прогонів обмежуються сценами помилок, які перевірив LABEL
(`inputs_log` плеча з латками), і класифікуються наново (`score.classify`): влучання в сцені факту чи іншій
неперевіреній сцені, яке база мала б, відкидається. Хибні тривоги — на вибірці контролю LABEL (кошики судді, як у
пробі B). Для 12 помилок із фактом лише в проході — чи потрібний факт (за суддею пам'яті A) у вході Ревізора.
"""
import json
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent
REPO = APP.parents[4]
sys.path[:0] = [str(REPO / 'scripts'), str(REPO / 'src')]
_A = APP.parents[1] / '2026-11' / '2026-11-30-selection-replication' / 'analyze.py'
import importlib.util  # noqa: E402

_spec = importlib.util.spec_from_file_location('replication_analyze', _A)
ra = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ra)

from continuity_bench.check import Finding  # noqa: E402
from continuity_bench.score import classify  # noqa: E402

OLD9 = {'d01', 'd05', 'd13', 'd14', 'd19', 'd23', 'd24', 'd26', 'd27'}
PASS_ONLY = {'d01', 'd13', 'd14', 'd23', 'd24', 'd26', 'd03', 'd08', 'd11', 'd12', 'd18', 'd20'}
JUDGE = APP.parents[1] / '2026-11' / '2026-11-30-memory-pass-bench' / 'judge'


def hits_in(run: dict, corpus, scenes: set[str]) -> set[str]:
    """Patches hit (planted / wrong_fact_place) by the run's findings inside `scenes`, classified anew."""
    kept = [Finding(**f) for f in run['findings'] if f['scene'] in scenes]
    return set(classify(kept, corpus.patches, corpus.patched).hits)


def recall(runs, corpus, scenes, patches) -> float | None:
    if not runs or not patches:
        return None
    return sum(len(hits_in(r, corpus, scenes) & patches) / len(patches) for r in runs) / len(runs)


def needed_claims(base_label: str) -> dict[str, set[str]]:
    mapping = json.loads((JUDGE / f'{base_label}-map.json').read_text(encoding='utf-8'))
    verdicts = json.loads((JUDGE / f'{base_label}-verdicts.json').read_text(encoding='utf-8'))
    out = {}
    for pid, entry in mapping.items():
        if entry == 'n/a' or pid not in verdicts:
            continue
        records = entry['records']
        out[pid] = {records[r]['claims']['K1f'] for r in verdicts[pid]['records'] if 'K1f' in records[r]['claims']}
    return out


def in_input(runs, scene: str, claims: set[str]) -> bool | None:
    logs = [r['inputs_log'].get(scene) for r in runs if scene in r['inputs_log']]
    return bool(claims & set(logs[0]['claim_ids'])) if logs and claims else None


def main(label: str, base_label: str = 'anne-full-sel40') -> dict:
    from continuity_bench import run as bench
    res, base = ra.results(label), ra.results(base_label)
    corpus = bench.load_corpus(res['meta']['set'], res['meta']['subset'])
    every = {p.id for p in corpus.patches}
    sets = {'new18': every - OLD9, 'old9': OLD9 & every, 'all27': every}
    new_patched = ra.runs_of(res, 'K1f', 'patched')
    checked = set(new_patched[0]['inputs_log'])
    control_checked = set(ra.runs_of(res, 'K1f', 'control')[0]['inputs_log'])
    words = ra.words(base, 'control', control_checked)
    error_scene = {p.id: bench.error_scene(corpus, p) for p in corpus.patches}
    needed = needed_claims(base_label)
    arms = {'K1': (base, 'K1'), 'K1f@40 lexical': (base, 'K1f'), 'K1f@40 records': (res, 'K1f')}
    out = {'label': label, 'base': base_label, 'checked_error_scenes': len(checked),
           'control_sample': sorted(control_checked), 'control_words': words, 'arms': {}}
    for name, (r, config) in arms.items():
        patched, control = ra.runs_of(r, config, 'patched'), ra.runs_of(r, config, 'control')
        alarms = sum(ra.control_alarms(x, control_checked) for x in control) / max(1, len(control))
        out['arms'][name] = {
            'repeats': len(patched),
            **{f'recall_{k}': recall(patched, corpus, checked, v) for k, v in sets.items()},
            'per_patch_new18': {p: sum(p in hits_in(x, corpus, checked) for x in patched) for p in sorted(sets['new18'])},
            'control_false_alarms': alarms, 'control_false_alarms_per_10k': alarms * 10_000 / words,
            'pass_only_fact_in_input': {p: in_input(patched, error_scene[p], needed.get(p, set()))
                                        for p in sorted(PASS_ONLY)},
            'pass_only_found': {p: sum(p in hits_in(x, corpus, checked) for x in patched) for p in sorted(PASS_ONLY)},
        }
    lex, rec = out['arms']['K1f@40 lexical'], out['arms']['K1f@40 records']
    d_r = rec['recall_new18'] - lex['recall_new18']
    d_fa = rec['control_false_alarms_per_10k'] - lex['control_false_alarms_per_10k']
    out['delta'] = {'recall_new18': d_r, 'fa_per_10k': d_fa}
    out['verdict'] = ('так' if d_r >= 0.11 and d_fa <= 0.5 else
                      'ні' if rec['recall_new18'] <= lex['recall_new18'] else 'частково')
    out['costs'] = {'cost_total_usd': res.get('cost_total_usd'), 'label_spent_usd': res.get('label_spent_usd')}
    return out


if __name__ == '__main__':
    report = main(*sys.argv[1:3])
    (APP / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({k: v for k, v in report.items() if k != 'control_sample'}, ensure_ascii=False, indent=1))
