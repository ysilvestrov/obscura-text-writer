"""Суддя пам'яті проби K1f (специфікація 2026-11-30-memory-pass-bench-design.md, §4).

Для кожної підкладеної помилки — чи є в пам'яті K1, K1f, K4 перед сценою помилки деталь, з якою вона суперечить.
Пакет судді містить лише факт і записи (перемішані, без позначки конфігурації), без знахідок Ревізора.

Запуск із кореня репозиторію (.venv основної теки):
    python <цей файл> --pack LABEL <тека пакета>       # далі agy (run_agy.py PR #373) → відповідь
    python <цей файл> --ingest LABEL <відповідь.txt>
    python <цей файл> --report LABEL
"""
import argparse
import json
import pickle
import random
import shutil
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent
REPO = APP.parents[4]
for extra in (REPO / 'scripts', REPO / 'src'):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

CONFIGS = ('K1', 'K1f', 'K4')
JUDGE = APP / 'judge'
RECALL_STEP = 0.11
FALSE_ALARM_SLACK = 0.5
FAILED_SHARE = 0.10


def pool(patch_id: str, by_config: dict[str, list[tuple[str, str]]]) -> tuple[list[dict], dict[str, dict]]:
    """Записи всіх конфігурацій, злиті за текстом, у сталому перемішаному порядку; мапа id → конфігурації й claim id."""
    merged: dict[str, dict] = {}
    for config, items in by_config.items():
        for claim, text in items:
            entry = merged.setdefault(text, {'configs': [], 'claims': {}})
            if config not in entry['configs']:
                entry['configs'].append(config)
                entry['claims'][config] = claim
    texts = sorted(merged)
    random.Random(patch_id).shuffle(texts)
    records, mapping = [], {}
    for n, text in enumerate(texts, start=1):
        rid = f'r{n:03d}'
        records.append({'id': rid, 'text': text})
        mapping[rid] = {'configs': sorted(merged[text]['configs']), 'claims': merged[text]['claims']}
    return records, mapping


def ingest(answer: dict, mapping: dict) -> dict[str, dict]:
    """Відповідь судді → {помилка: {present, records}}; неповна чи чужа відповідь зупиняє скрипт."""
    given: dict[str, dict] = {}
    for j in answer.get('judgements') or []:
        if j.get('patch') in given:
            raise SystemExit(f'суддя дав два судження: {j.get("patch")}')
        given[j.get('patch')] = j
    out = {}
    for patch, entry in sorted(mapping.items()):
        if entry == 'n/a':
            continue
        j = given.get(patch)
        if j is None:
            raise SystemExit(f'суддя пропустив помилку {patch}')
        if not isinstance(j.get('present'), bool):
            raise SystemExit(f'суддя дав не булеве present: {patch}')
        records = list(j.get('records') or [])
        unknown = [r for r in records if r not in entry['records']]
        if unknown:
            raise SystemExit(f'невідомі записи {unknown}: {patch}')
        if j['present'] and not records:
            raise SystemExit(f'present без записів: {patch}')
        out[patch] = {'present': j['present'], 'records': records if j['present'] else []}
    extra = sorted(set(given) - set(out))
    if extra:
        raise SystemExit(f'суддя дав чужі помилки: {extra}')
    return out


def _configs_of(verdict: dict, entry: dict) -> set[str]:
    return {c for r in verdict['records'] for c in entry['records'][r]['configs']}


def extraction_loss(verdicts: dict, mapping: dict, config: str) -> int:
    """Скільки помилок не мають своєї деталі в пам'яті конфігурації."""
    return sum(1 for patch, v in verdicts.items() if config not in _configs_of(v, mapping[patch]))


def in_input(verdicts: dict, mapping: dict, config: str, inputs_log: dict) -> dict[str, bool | None]:
    """Чи дійшов запис із деталлю до входу Ревізора сцени помилки; None — деталі в пам'яті конфігурації немає."""
    out = {}
    for patch, v in verdicts.items():
        entry = mapping[patch]
        claims = {entry['records'][r]['claims'][config] for r in v['records'] if config in entry['records'][r]['claims']}
        if not claims:
            out[patch] = None
            continue
        out[patch] = bool(claims & set((inputs_log.get(entry['error_scene']) or {}).get('claim_ids', ())))
    return out


def inconclusive(failed: dict[str, list[str]], fact_scenes: set[str], scenes: dict[str, int], *,
                 memory_failed: list[str] = (), stopped: bool = False) -> bool:
    """Відмова проходу на сцені факту однієї з помилок (плече з латками) або на понад 10% сцен хоч одного плеча
    (частка кожного плеча — від його власних сцен: id сцен у плечах однакові); відмова пам'яті (keep-past) на сцені
    факту; зупинка за межею бюджету."""
    return stopped or bool(set(memory_failed) & fact_scenes) or bool(set(failed.get('patched', [])) & fact_scenes) or         any(len(set(ids)) > FAILED_SHARE * scenes[arm] for arm, ids in failed.items())


def verdict(l_k1: int, l_k1f: int, recall_k1: float, recall_k1f: float, fa_k1: float, fa_k1f: float, *,
            inconclusive: bool) -> str:
    if inconclusive:
        return 'непереконливо'
    if l_k1 == 0:
        return 'не перевірювана'
    if l_k1f >= l_k1:
        return 'ні'
    if l_k1f == 0 and recall_k1f >= recall_k1 + RECALL_STEP and fa_k1f <= fa_k1 + FALSE_ALARM_SLACK:
        return 'так'
    return 'частково'


def pass_costs(rows: list[dict]) -> dict:
    """Виклики проходу (мітка `pass:`) з журналу прогону: кількість, оплачені, USD (і з кешованими за orig_usd), токени."""
    from decimal import Decimal
    calls = [r for r in rows if str(r.get('label', '')).startswith('pass:')]
    paid = [r for r in calls if not r.get('cached')]
    usd = sum((Decimal(r.get('usd') or '0') for r in paid), Decimal('0'))
    total, seen = usd, {r.get('key') for r in paid if r.get('key')}
    for r in calls:  # a cached key counts once, and not at all when this run paid it (as run._phase_cost)
        if not r.get('cached') or (r.get('key') and r['key'] in seen):
            continue
        if r.get('key'):
            seen.add(r['key'])
        total += Decimal(r.get('orig_usd') or '0')
    return {'calls': len(calls), 'paid_calls': len(paid), 'usd_paid': str(usd), 'usd_incl_cached': str(total),
            'prompt_avg': round(sum(r.get('prompt', 0) for r in paid) / max(len(paid), 1)),
            'completion_avg': round(sum(r.get('completion', 0) for r in paid) / max(len(paid), 1))}


# ---------------------------------------------------------------- IO

def _results(label: str) -> dict:
    from continuity_bench.corpus import ROOT
    return json.loads((Path(ROOT) / 'runs' / label / 'results.json').read_text(encoding='utf-8'))


def _built(results: dict, config: str):
    from continuity_bench.corpus import ROOT
    stem = results['build_stats'][f'{config}:patched']['built']
    with (Path(ROOT) / 'built' / f'{stem}.pkl').open('rb') as handle:
        return pickle.load(handle)


def _corpus(results: dict):
    from continuity_bench import run
    return run.load_corpus(results['meta']['set'], results['meta']['subset'])


def stopped_before(run_dir: Path) -> dict | None:
    """partial.json of a budget stop, unless a later resume finished the run (results.json newer than it)."""
    partial, results = run_dir / 'partial.json', run_dir / 'results.json'
    if not partial.exists():
        return None
    if results.exists() and results.stat().st_mtime >= partial.stat().st_mtime:
        return None
    return json.loads(partial.read_text(encoding='utf-8'))


def run_configs(results: dict) -> tuple[str, ...]:
    """The judged configurations the run actually built (a run without K4 judges K1 and K1f)."""
    return tuple(c for c in CONFIGS if f'{c}:patched' in results['build_stats'])


def cmd_pack(label: str, out: Path) -> None:
    from continuity_bench import score
    results = _results(label)
    CONFIGS = run_configs(results)  # noqa: N806
    corpus = _corpus(results)
    built = {c: _built(results, c) for c in CONFIGS}
    index = score._Index(corpus.patched, corpus.patches)
    mapping = {}
    (out / 'patches').mkdir(parents=True, exist_ok=True)
    for p in corpus.patches:
        error_scene, fact_scene = index.place_of(p)
        if error_scene is None or fact_scene is None or error_scene == fact_scene:
            mapping[p.id] = 'n/a'
            continue
        by_config = {}
        for c in CONFIGS:
            past = score._memory_before(built[c], corpus.patched, error_scene)
            by_config[c] = [(claim, e.text or '') for claim, e in
                            (score.candidate_events(past).items() if past is not None else ())]
        records, ids = pool(p.id, by_config)
        mapping[p.id] = {'error_scene': error_scene, 'fact_scene': fact_scene, 'records': ids}
        (out / 'patches' / f'{p.id}.json').write_text(json.dumps(
            {'id': p.id, 'fact_quote': p.fact_quote, 'note': p.note, 'records': records}, ensure_ascii=False, indent=1),
            encoding='utf-8')
    shutil.copyfile(APP / 'judge-task.md', out / 'TASK.md')
    JUDGE.mkdir(exist_ok=True)
    (JUDGE / f'{label}-map.json').write_text(json.dumps(mapping, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({'pack': str(out), 'patches': sum(1 for v in mapping.values() if v != 'n/a')}))


def _extract_json(text: str) -> dict:
    start, end = text.find('{'), text.rfind('}')
    return json.loads(text[start:end + 1])


def cmd_ingest(label: str, answer: Path) -> None:
    mapping = json.loads((JUDGE / f'{label}-map.json').read_text(encoding='utf-8'))
    verdicts = ingest(_extract_json(answer.read_text(encoding='utf-8')), mapping)
    (JUDGE / f'{label}-verdicts.json').write_text(json.dumps(verdicts, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({'verdicts': len(verdicts)}))


def _mean(values) -> float | None:
    values = [v for v in values if v is not None]
    return round(sum(values) / len(values), 3) if values else None


def cmd_report(label: str) -> None:
    results = _results(label)
    CONFIGS = run_configs(results)  # noqa: N806
    mapping = json.loads((JUDGE / f'{label}-map.json').read_text(encoding='utf-8'))
    verdicts = json.loads((JUDGE / f'{label}-verdicts.json').read_text(encoding='utf-8'))
    metrics = {c: {'recall': _mean(m.get('recall') for m in results['metrics'][c]),
                   'precision': _mean(m.get('precision') for m in results['metrics'][c]),
                   'false_per_10k': _mean(m.get('control_false_alarms_per_10k') for m in results['metrics'][c])}
               for c in CONFIGS}
    loss = {c: extraction_loss(verdicts, mapping, c) for c in CONFIGS}
    patched_runs = [r for r in results['runs'] if r['arm'] == 'patched' and r['config'] in CONFIGS]
    inputs = {c: [in_input(verdicts, mapping, c, r['inputs_log']) for r in patched_runs if r['config'] == c]
              for c in CONFIGS}
    diags = {c: [r.get('diagnostics', {}) for r in patched_runs if r['config'] == c] for c in CONFIGS}
    failed = {arm: results['build_stats'].get(f'K1f:{arm}', {}).get('pass_failed', []) for arm in ('patched', 'control')}
    scenes = {arm: len(results['scenes'].get(arm, [])) for arm in ('patched', 'control')}
    fact_scenes = {v['fact_scene'] for v in mapping.values() if v != 'n/a'}
    memory_failed = sorted({s for c in CONFIGS for s in results['build_stats'].get(f'{c}:patched', {}).get('memory_failed', [])})
    from continuity_bench.corpus import ROOT
    run_dir = Path(ROOT) / 'runs' / label
    stopped = stopped_before(run_dir)
    stuck = inconclusive(failed, fact_scenes, scenes, memory_failed=memory_failed, stopped=stopped is not None)
    answer = verdict(loss['K1'], loss['K1f'], metrics['K1']['recall'] or 0, metrics['K1f']['recall'] or 0,
                     metrics['K1']['false_per_10k'] or 0, metrics['K1f']['false_per_10k'] or 0, inconclusive=stuck)
    table = {}
    for patch in sorted(mapping):
        row = {}
        for c in CONFIGS:
            if mapping[patch] == 'n/a':
                row[c] = {'memory': 'н/з'}
                continue
            row[c] = {'memory': c in _configs_of(verdicts[patch], mapping[patch]),
                      'input': [x[patch] for x in inputs[c]],
                      'diagnosis': [d.get(patch) for d in diags[c]]}
        table[patch] = row
    calls = [json.loads(line) for line in (run_dir / 'calls.jsonl').read_text(encoding='utf-8').splitlines() if line]
    missed = {patch: row['K1f'] for patch, row in table.items()
              if row['K1f'].get('diagnosis') and any(d != 0 for d in row['K1f']['diagnosis'])}
    report = {'label': label, 'verdict': answer, 'extraction_loss': loss, 'metrics': metrics,
              'pass_costs': pass_costs(calls), 'k1f_missed': missed,
              'stopped_before': stopped, 'memory_failed': memory_failed,
              'pass_failed': failed, 'inconclusive': stuck,
              'pass_stats': {arm: {k: v for k, v in results['build_stats'].get(f'K1f:{arm}', {}).items()
                                   if k in ('pass_calls', 'pass_failed')} for arm in ('patched', 'control')},
              'cost_total_usd': results.get('cost_total_usd'), 'label_spent_usd': results.get('label_spent_usd'),
              'patches': table}
    (APP / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=1))


def main(argv=None) -> None:
    sys.stdout.reconfigure(encoding='utf-8')
    p = argparse.ArgumentParser()
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument('--pack', nargs=2, metavar=('LABEL', 'OUT'))
    g.add_argument('--ingest', nargs=2, metavar=('LABEL', 'ANSWER'))
    g.add_argument('--report', metavar='LABEL')
    a = p.parse_args(argv)
    if a.pack:
        cmd_pack(a.pack[0], Path(a.pack[1]))
    elif a.ingest:
        cmd_ingest(a.ingest[0], Path(a.ingest[1]))
    else:
        cmd_report(a.report)


if __name__ == '__main__':
    main()
