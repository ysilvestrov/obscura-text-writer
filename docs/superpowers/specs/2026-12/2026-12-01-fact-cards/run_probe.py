"""CLI проби карток фактів (спека 2026-12-01-fact-cards-design.md). Запуск із кореня репозиторію інтерпретатором .venv:

    python run_probe.py tag EXPORT --label L [--paid]                    # етап 1: розмітка й зведення (Haiku)
    python run_probe.py coverage EXPORT --label L                        # етап 2: покриття й пороги (без викликів)
    python run_probe.py arbiter EXPORT --label L --model M [--paid]      # етап 3: арбітр, 3 повтори
    python run_probe.py analyze EXPORT --label L [--paid]                # повнота, суддя контролю, вердикт

Без --paid виклики не робляться: друкується оцінка. Усі виклики — транспорт і облік стенда, межа $6 на label
(`run.run_ledger`). Тексти пам'яті, розмітка, відповіді й review.csv лежать у ROOT/runs/L/ поза репозиторієм; у теку
проби пишуться лише числа й claim id (`results.json`).
"""
import argparse
import csv
import importlib.util
import json
import sys
from decimal import Decimal
from pathlib import Path

APP = Path(__file__).resolve().parent
REPO = APP.parents[4]
sys.path[:0] = [str(REPO / 'scripts'), str(REPO / 'src')]

from continuity_bench import judge as judge_mod  # noqa: E402
from continuity_bench import run, score  # noqa: E402
from continuity_bench.corpus import ROOT  # noqa: E402
from continuity_bench.ledger import prices  # noqa: E402
from continuity_bench.transport import CHARS_PER_TOKEN, TransportError  # noqa: E402

_spec = importlib.util.spec_from_file_location('fact_cards', APP / 'cards.py')
cards = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cards)

HAIKU, SONNET = 'claude-haiku-5-5', 'claude-sonnet-5-5'
RUN_CAP = Decimal('6')
REPEATS = 3
COVERAGE_GATE = 14
SCENE_COST_GATE = Decimal('0.03')
COMPLETION_TOKENS = 1000
BASE = 'anne-full-sel40'
CANON_EFFORT = 'low'


def out_dir(label: str) -> Path:
    return Path(ROOT) / 'runs' / label


def transport(model: str, label: str, client=None, effort: str | None = None):
    d = out_dir(label)
    ledger = run.run_ledger(Path(ROOT) / 'spend.json', d, RUN_CAP)
    return run.Metered(model, ledger, Path(ROOT) / 'cache', client, effort=effort, billing_dir=Path(ROOT) / 'billing',
                       log_path=d / 'calls.jsonl')


def _load(path) -> dict:
    return json.loads(Path(path).read_text(encoding='utf-8'))


def _save(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')


def estimate(model: str, system: str, user: str, completion: int = COMPLETION_TOKENS) -> Decimal:
    return prices([model])[model].cost((len(system) + len(user)) // CHARS_PER_TOKEN, completion)


# ---------- stage 1 ----------

def cmd_tag(a, client=None) -> int:
    data, cats = _load(a.export), cards.load_categories()
    if not a.paid:
        total = sum(estimate(HAIKU, cards.tag_system(cats), '\n'.join(v['text'] for v in arm['versions'].values()),
                             60 * len(arm['versions'])) for arm in data['arms'].values())
        print(f'tag: {sum(len(x["versions"]) for x in data["arms"].values())} versions, estimate ${total:.3f}')
        return 0
    t = transport(HAIKU, a.label, client)
    # the canon call lists every name at once; with default reasoning Haiku spent the whole output budget thinking
    canon_t = transport(HAIKU, a.label, client, effort=CANON_EFFORT)
    result = {'categories': cats['id'], 'arms': {}}
    for arm, x in data['arms'].items():
        tags = cards.tag_versions(x['versions'], cats, t, tag=arm)
        names = sorted({e for v in tags.values() for e in v['entities']})
        canon = cards.canonicalize(names, canon_t, tag=arm)
        result['arms'][arm] = {'tags': tags, 'canon': canon}
        print(arm, len(tags), 'versions', len(names), 'names', len(set(canon.values())), 'entities')
    _save(out_dir(a.label) / 'tags.json', result)
    return 0


# ---------- stage 2 ----------

def coverage_report(data: dict, tagged: dict) -> dict:
    cats_id = tagged['categories']
    arms = {arm: (data['arms'][arm], tagged['arms'][arm]) for arm in data['arms']}
    x, t = arms['patched']
    errors = {p: e for p, e in data['errors'].items() if e['needed']}
    covered, reasons = {}, {}
    for p, e in errors.items():
        scene = x['scenes'][e['scene']]
        cand = cards.candidates(scene, t['tags'], t['canon'])
        needed_versions = [v for v in scene['past'] if x['versions'][v]['claim'] in set(e['needed'])]
        covered[p] = bool(set(needed_versions) & cand)
        if not covered[p]:
            reasons[p] = _reason(scene, needed_versions, t)
    sizes, costs = {}, {}
    for arm, (xa, ta) in arms.items():
        sizes[arm], costs[arm] = {}, {}
        for sid, scene in xa['scenes'].items():
            buckets = cards.scene_buckets(scene, ta['tags'], ta['canon'])
            reqs = cards.arbiter_requests(buckets, xa['versions'])
            sizes[arm][sid] = len({v for b in buckets.values() for v in b['book']})
            costs[arm][sid] = float(sum(estimate(SONNET, cards.ARBITER_SYSTEM, r['user']) for r in reqs))
    groups = {'all': sorted(errors), 'old9': sorted(p for p in errors if errors[p]['old']),
              'new': sorted(p for p in errors if not errors[p]['old'])}
    n_cov = sum(covered.values())
    control_cost = sum(costs['control'].values()) / max(1, len(costs['control']))
    stage3 = REPEATS * sum(sum(c.values()) for c in costs.values()) * 1.06  # + Haiku arbiter (~1/20)
    allsizes = sorted(s for arm in sizes.values() for s in arm.values())
    return {'categories': cats_id, 'judged': len(errors), 'covered': {g: sum(covered[p] for p in ids)
                                                                       for g, ids in groups.items()},
            'per_error': covered, 'uncovered_reason': reasons,
            'candidates_median': allsizes[len(allsizes) // 2], 'candidates_max': allsizes[-1],
            'sonnet_cost_per_control_scene': round(control_cost, 4), 'stage3_estimate_usd': round(stage3, 2),
            'gate': {'coverage_ok': n_cov >= COVERAGE_GATE,
                     'cost_ok': Decimal(str(control_cost)) <= SCENE_COST_GATE}}


def _reason(scene, needed_versions, t) -> str:
    if not needed_versions:
        return 'needed fact not before the scene'
    own_pairs = {pr for v in scene['own'] for pr in cards.pairs_of(v, t['tags'], t['canon'])}
    need_pairs = {pr for v in needed_versions for pr in cards.pairs_of(v, t['tags'], t['canon'])}
    if not need_pairs:
        return 'needed fact has no entity'
    own_entities, need_entities = {e for e, _ in own_pairs}, {e for e, _ in need_pairs}
    if not own_entities & need_entities:
        return 'no own fact with that entity'
    return 'other category'


def cmd_coverage(a) -> int:
    report = coverage_report(_load(a.export), _load(out_dir(a.label) / 'tags.json'))
    _save(APP / 'coverage.json', report)
    print(json.dumps({k: v for k, v in report.items() if k not in ('per_error',)}, ensure_ascii=False, indent=1))
    return 0


# ---------- stage 3 ----------

def cmd_arbiter(a, client=None) -> int:
    data, tagged = _load(a.export), _load(out_dir(a.label) / 'tags.json')
    plan = {arm: {sid: cards.arbiter_requests(cards.scene_buckets(s, tagged['arms'][arm]['tags'],
                                                                   tagged['arms'][arm]['canon']),
                                              data['arms'][arm]['versions'])
                  for sid, s in data['arms'][arm]['scenes'].items()} for arm in data['arms']}
    if not a.paid:
        total = sum(estimate(a.model, cards.ARBITER_SYSTEM, r['user']) for arm in plan.values()
                    for reqs in arm.values() for r in reqs) * a.repeats
        print(f'arbiter {a.model}: {sum(len(r) for arm in plan.values() for r in arm.values())} requests x '
              f'{a.repeats}, estimate ${total:.2f}')
        return 0
    t = transport(a.model, a.label, client)
    out = {'model': a.model, 'categories': tagged['categories'], 'repeats': a.repeats, 'arms': {}, 'dropped': 0,
           'failed': []}
    for arm, scenes in plan.items():
        out['arms'][arm] = {}
        for r in range(1, a.repeats + 1):
            found = {}
            for sid, reqs in scenes.items():
                found[sid] = []
                for k, req in enumerate(reqs):
                    reply = None
                    for attempt in range(2):  # a runaway reasoning answer (output limit) is retried once
                        salt = (f'r{r}' if r > 1 else '') + (f':retry{attempt}' if attempt else '')
                        try:
                            reply = t.call('card_arbiter', cards.ARBITER_SYSTEM, req['user'], cards.ARBITER_SCHEMA,
                                           f'cards:arb:{a.model}:{arm}:{sid}:r{r}:{k}', salt=salt)
                            break
                        except TransportError as exc:
                            if exc.category != 'output_limit' and 'length' not in str(exc.category):
                                raise
                    if reply is None:
                        out['failed'].append(f'{arm}:{sid}:r{r}:{k}')
                        continue
                    pairs = cards.parse_pairs(reply, req)
                    out['dropped'] += len(json.loads(reply)['pairs']) - len(pairs)
                    found[sid] += pairs
            out['arms'][arm][str(r)] = found
    _save(out_dir(a.label) / f'arbiter-{a.model}.json', out)
    print(a.model, {arm: sum(len(p) for p in v['1'].values()) for arm, v in out['arms'].items()}, 'pairs in r1')
    return 0


# ---------- analysis ----------

def _base_hits(corpus, checked: set[str]) -> dict[str, list[set[str]]]:
    base = _load(out_dir(BASE) / 'results.json')
    from continuity_bench.check import Finding
    out = {}
    for config in ('K1', 'K1f'):
        runs = [r for r in base['runs'] if r['config'] == config and r['arm'] == 'patched']
        out[config] = [set(score.classify([Finding(**f) for f in r['findings'] if f['scene'] in checked],
                                          corpus.patches, corpus.patched).hits) for r in runs]
    return out


def _costs(label: str) -> dict[str, dict[str, list[float]]]:
    """model -> arm -> per (scene, repeat) cost of arbiter calls (cached calls at their original cost)."""
    path = out_dir(label) / 'calls.jsonl'
    acc: dict[tuple, float] = {}
    for line in (path.read_text(encoding='utf-8').splitlines() if path.exists() else ()):
        c = json.loads(line)
        if not c['label'].startswith('cards:arb:'):
            continue
        _, _, model, arm, sid, rep, _ = c['label'].split(':')
        usd = float(c['orig_usd'] if c.get('cached') and c.get('orig_usd') else c['usd'])
        acc[(model, arm, sid, rep)] = acc.get((model, arm, sid, rep), 0.0) + usd
    out: dict[str, dict[str, list[float]]] = {}
    for (model, arm, _, _), usd in acc.items():
        out.setdefault(model, {}).setdefault(arm, []).append(usd)
    return out


def cmd_analyze(a, client=None) -> int:
    data = _load(a.export)
    corpus = run.load_corpus('dev', None)
    texts = {s.id: s.text for s in corpus.patched}
    ctexts = {s.id: s.text for s in corpus.control}
    errors = {p.id for p in corpus.patches}
    old = {p for p, e in data['errors'].items() if e['old']}
    groups = {'all27': errors, 'new18': errors - old, 'old9': old}
    checked = set(data['arms']['patched']['scenes'])
    words = sum(s['words'] for s in data['arms']['control']['scenes'].values())
    base = _base_hits(corpus, checked)
    costs = _costs(a.label)
    judge_t = transport(HAIKU, a.label, client) if a.paid else None
    report = {'label': a.label, 'control_words': words, 'models': {}, 'base': {
        c: {g: sum(len(h & ids) for h in hs) / (len(ids) * len(hs)) for g, ids in groups.items()}
        for c, hs in base.items()}}
    review = []
    for path in sorted(out_dir(a.label).glob('arbiter-*.json')):
        res = _load(path)
        model, versions = res['model'], {arm: data['arms'][arm]['versions'] for arm in data['arms']}
        hits, fa, per_patch = [], [], {p: 0 for p in sorted(errors)}
        for r in sorted(res['arms']['patched'], key=int):
            pairs = [(sid, p) for sid, ps in res['arms']['patched'][r].items() for p in ps]
            fs = [cards.finding(sid, p, versions['patched'], texts) for sid, p in pairs]
            h = set(score.classify(fs, corpus.patches, corpus.patched).hits)
            hits.append(h)
            for p in h:
                per_patch[p] += 1
            cpairs = [(sid, p) for sid, ps in res['arms']['control'][r].items() for p in ps]
            cfs = [cards.finding(sid, p, versions['control'], ctexts) for sid, p in cpairs]
            cls = score.classify(cfs, [], corpus.control)
            judged = (judge_mod.judge({i: cfs[i] for i in cls.pending}, ctexts, judge_t, tag=f'cards:{model}:r{r}')
                      if judge_t else {})
            baskets = {**cls.baskets, **judged}
            fa.append(cards.alarms(cfs, baskets, [p['own'] for _, p in cpairs], score.FALSE_ALARM_BASKETS))
            review += [{'model': model, 'repeat': r, 'scene': f.scene, 'basket': baskets.get(i, ''),
                        'scene_fact': versions['control'][cpairs[i][1]['own']]['text'],
                        'book_fact': versions['control'][cpairs[i][1]['book']]['text'],
                        'explanation': f.explanation} for i, f in enumerate(cfs)]
        recall = {g: sum(len(h & ids) for h in hits) / (len(ids) * len(hits)) for g, ids in groups.items()}
        union = {c: {g: sum(len((h | b) & ids) for h, b in zip(hits, bh)) / (len(ids) * len(hits))
                     for g, ids in groups.items()} for c, bh in base.items()}
        mc = costs.get(model, {})
        per_scene = {arm: (sum(v) / len(v) if v else None) for arm, v in mc.items()}
        fa_mean = sum(fa) / len(fa)
        fa10k = fa_mean * 10_000 / words
        verdict = ('так' if recall['all27'] >= 0.45 and fa10k <= 1.0 and (per_scene.get('control') or 0) <= 0.03
                   else 'ні' if recall['all27'] <= 0.37 else 'частково')
        report['models'][model] = {'recall': recall, 'union_with_base': union, 'per_patch_found': per_patch,
                                   'control_alarms_per_repeat': fa, 'control_alarms_per_10k': fa10k,
                                   'judged': bool(judge_t), 'cost_per_scene': per_scene,
                                   'dropped_pairs': res.get('dropped', 0), 'failed_requests': res.get('failed', []),
                                   'verdict': verdict}
    _save(APP / 'results.json', report)
    if review:
        with (out_dir(a.label) / 'review.csv').open('w', encoding='utf-8-sig', newline='') as handle:
            w = csv.DictWriter(handle, fieldnames=list(review[0]))
            w.writeheader()
            w.writerows(review)
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


def main(argv=None, client=None) -> int:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest='cmd', required=True)
    for name in ('tag', 'coverage', 'arbiter', 'analyze'):
        s = sub.add_parser(name)
        s.add_argument('export')
        s.add_argument('--label', required=True)
        if name != 'coverage':
            s.add_argument('--paid', action='store_true')
        if name == 'arbiter':
            s.add_argument('--model', required=True, choices=[HAIKU, SONNET])
            s.add_argument('--repeats', type=int, default=REPEATS)
    a = p.parse_args(argv)
    if a.cmd == 'tag':
        return cmd_tag(a, client)
    if a.cmd == 'coverage':
        return cmd_coverage(a)
    if a.cmd == 'arbiter':
        return cmd_arbiter(a, client)
    return cmd_analyze(a, client)


if __name__ == '__main__':
    sys.exit(main())
