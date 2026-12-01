"""Крок 1 файлу рангів (спека 2026-12-01-record-search-run): дані для пошуку фактів проходу за записами сцени.

Для кожної сцени, яку перевірить прогін (`--check-scenes errors --control-sample K`: сцени помилок плеча з латками і
вибірка контролю), обох плечей: факти проходу перед сценою в лексичному порядку стенда (`selection.pass_candidates` —
та сама множина, яку перевіряє `--fact-rank-file`) і власні записи сцени: записи пам'яті K1f після сцени, нові або
змінені нею порівняно з пам'яттю до неї. Плюс stem збірок K1f, які ранжуються.

Запуск із кореня репозиторію інтерпретатором .venv основної теки:
    python <цей файл> LABEL OUT.json [--control-sample 20]
LABEL — прогін, чиї збірки K1 і K1f (обидва плечі) беруться з кешу. OUT містить текст записів пам'яті книжки, тож
кладіть його в теку сесії, не в репозиторій.
"""
import argparse
import json
import pickle
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[5]
sys.path[:0] = [str(REPO / 'scripts'), str(REPO / 'src')]

from continuity_bench import run, score  # noqa: E402
from continuity_bench.corpus import ROOT  # noqa: E402
from continuity_bench.selection import pass_candidates  # noqa: E402


def own_records(built, scenes, scene) -> list[str]:
    """Texts of the K1f records the scene added or changed (the memory after it minus the memory before it)."""
    past = score._memory_before(built, scenes, scene.id)
    before = {(c, e.text or '') for c, e in (score.candidate_events(past).items() if past is not None else ())}
    journal = built.journals.get(scene.id)
    after = [(c, e.text or '') for c, e in score.candidate_events(journal).items()] if journal else []
    return [t for c, t in after if (c, t) not in before]


def export(label: str, control_sample: int) -> dict:
    results = json.loads((Path(ROOT) / 'runs' / label / 'results.json').read_text(encoding='utf-8'))
    stats = results['build_stats']
    corpus = run.load_corpus(results['meta']['set'], results['meta']['subset'])
    args = argparse.Namespace(check_scenes='errors', control_sample=control_sample)

    def load(key):
        with (Path(ROOT) / 'built' / f'{stats[key]["built"]}.pkl').open('rb') as handle:
            return pickle.load(handle)

    out = {'label': label, 'control_sample': control_sample, 'builds': {}, 'scenes': {}}
    for arm, scenes in (('patched', corpus.patched), ('control', corpus.control)):
        k1f, k1 = load(f'K1f:{arm}'), load(f'K1:{arm}')
        out['builds'][arm] = stats[f'K1f:{arm}']['built']
        only = run.checked_scenes(args, corpus, arm)
        out['scenes'][arm] = {
            s.id: {'candidates': [{'claim': c, 'text': t} for c, t in pass_candidates(s, k1f, k1)],
                   'own': own_records(k1f, scenes, s)}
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
    print(json.dumps({arm: {'scenes': len(v), 'no_own': sum(1 for x in v.values() if not x['own']),
                            'candidates_max': max((len(x['candidates']) for x in v.values()), default=0)}
                      for arm, v in data['scenes'].items()}))


if __name__ == '__main__':
    main()
