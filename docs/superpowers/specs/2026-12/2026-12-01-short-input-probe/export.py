"""Крок 1 офлайн-проби короткого входу: усі пункти входу K1f перед кожною перевірюваною сценою.

Для кожної сцени, яку перевіряє `--check-scenes errors --control-sample K`, обох плечей: усі пункти пам'яті K1f перед
сценою (записи K1 і факти проходу) у лексичному порядку стенда, власні записи сцени (запит пошуку) і текст сцени
(для імен). Плюс еталон: потрібні claim id кожної помилки за суддею пам'яті проби A і сцена помилки.

Запуск інтерпретатором .venv основної теки:
    python <цей файл> LABEL OUT.json [--control-sample 20]
OUT містить текст книжки й пам'яті — кладіть його в теку сесії, не в репозиторій.
"""
import argparse
import importlib.util
import json
import pickle
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent
REPO = APP.parents[4]
sys.path[:0] = [str(REPO / 'scripts'), str(REPO / 'src')]

from continuity_bench import run  # noqa: E402
from continuity_bench.corpus import ROOT  # noqa: E402
from continuity_bench.selection import _inputs, lexical_rank  # noqa: E402


def _module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


RS = APP.parent / '2026-12-01-record-search-run'
rs_export = _module('rs_export', RS / 'export.py')
rs_analyze = _module('rs_analyze', RS / 'analyze.py')


def items_of(scene, built) -> list[dict]:
    """All K1f check items before `scene` (K1 records and pass facts) in the stand's lexical order."""
    _, inp, _ = _inputs(scene, built, 'K1f')
    return [{'claim': i.claim_id, 'text': i.text} for i in lexical_rank(list(inp.items), scene.text)]


def export(label: str, control_sample: int) -> dict:
    results = json.loads((Path(ROOT) / 'runs' / label / 'results.json').read_text(encoding='utf-8'))
    stats = results['build_stats']
    corpus = run.load_corpus(results['meta']['set'], results['meta']['subset'])
    args = argparse.Namespace(check_scenes='errors', control_sample=control_sample)

    def load(key):
        with (Path(ROOT) / 'built' / f'{stats[key]["built"]}.pkl').open('rb') as handle:
            return pickle.load(handle)

    needed = rs_analyze.needed_claims(label)
    out = {'label': label, 'control_sample': control_sample, 'builds': {}, 'scenes': {}, 'book_text': {},
           'errors': {p.id: {'scene': run.error_scene(corpus, p), 'needed': sorted(needed.get(p.id, ())),
                             'old': p.id in rs_analyze.OLD9}
                      for p in corpus.patches}}
    for arm, scenes in (('patched', corpus.patched), ('control', corpus.control)):
        k1f = load(f'K1f:{arm}')
        out['builds'][arm] = stats[f'K1f:{arm}']['built']
        out['book_text'][arm] = '\n\n'.join(s.text for s in scenes)
        only = run.checked_scenes(args, corpus, arm)
        out['scenes'][arm] = {s.id: {'items': items_of(s, k1f), 'own': rs_export.own_records(k1f, scenes, s),
                                     'text': s.text}
                              for s in scenes if s.id in only}
    return out


def main(argv=None) -> None:
    p = argparse.ArgumentParser()
    p.add_argument('label')
    p.add_argument('out')
    p.add_argument('--control-sample', type=int, default=20)
    a = p.parse_args(argv)
    data = export(a.label, a.control_sample)
    Path(a.out).write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    print(json.dumps({arm: {'scenes': len(v), 'items_max': max(len(x['items']) for x in v.values())}
                      for arm, v in data['scenes'].items()}),
          'judged', sum(1 for e in data['errors'].values() if e['needed']))


if __name__ == '__main__':
    main()
