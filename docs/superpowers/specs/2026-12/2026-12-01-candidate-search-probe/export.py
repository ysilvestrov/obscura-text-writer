"""Крок 1 офлайн-проби пошуку кандидатів: дані для ранжування (без викликів моделей).

Для кожної помилки прогону, яку судив суддя пам'яті: текст сцени помилки, записи пам'яті K1 перед нею, факти проходу
(записи K1f, яких немає в K1) і claim id фактів із деталлю (за суддею). Плюс імена й псевдоніми персонажів серії.

Запуск із кореня репозиторію інтерпретатором .venv основної теки:
    python <цей файл> [LABEL] OUT.json       # типово anne-full-sel40
OUT містить текст книжки, тож кладіть його в теку сесії, не в репозиторій.
"""
import importlib.util
import json
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent
JUDGE_APP = APP.parents[1] / '2026-11' / '2026-11-30-memory-pass-bench'
_spec = importlib.util.spec_from_file_location('fact_judge', JUDGE_APP / 'fact_judge.py')
fj = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fj)  # also puts scripts/ and src/ on sys.path

from continuity_bench import score  # noqa: E402


def records_before(built, scenes, scene_id) -> list[tuple[str, str]]:
    past = score._memory_before(built, scenes, scene_id)
    return [(claim, e.text or '') for claim, e in (score.candidate_events(past).items() if past is not None else ())]


def main(label: str, out: str) -> None:
    results = fj._results(label)
    corpus = fj._corpus(results)
    built = {c: fj._built(results, c) for c in ('K1', 'K1f')}
    mapping = json.loads((fj.JUDGE / f'{label}-map.json').read_text(encoding='utf-8'))
    verdicts = json.loads((fj.JUDGE / f'{label}-verdicts.json').read_text(encoding='utf-8'))
    scenes = {s.id: s for s in corpus.patched}
    patches = {p.id: p for p in corpus.patches}
    rows = []
    for pid, entry in sorted(mapping.items()):
        if entry == 'n/a':
            continue
        scene = scenes[entry['error_scene']]
        k1 = records_before(built['K1'], corpus.patched, scene.id)
        k1f = records_before(built['K1f'], corpus.patched, scene.id)
        k1_claims = {c for c, _ in k1}
        # The checked scene's own records: what K1f memory (K1 + pass) took from this scene's (patched) text — the
        # records of the memory after the scene that are new or whose text the scene changed.
        journal = built['K1f'].journals.get(scene.id)
        after_scene = [(c, e.text or '') for c, e in score.candidate_events(journal).items()] if journal else []
        before = set(k1f)
        own = [(c, t) for c, t in after_scene if (c, t) not in before]
        records = entry['records']
        needed = sorted({records[r]['claims']['K1f'] for r in verdicts[pid]['records'] if 'K1f' in records[r]['claims']})
        rows.append({'patch': pid, 'scope': patches[pid].scope, 'type': patches[pid].type,
                     'error_scene': scene.id, 'fact_scene': entry['fact_scene'], 'scene_text': scene.text,
                     'after': patches[pid].after, 'note': patches[pid].note,
                     'k1': [{'claim': c, 'text': t} for c, t in k1],
                     'pass': [{'claim': c, 'text': t} for c, t in k1f if c not in k1_claims],
                     'own': [{'claim': c, 'text': t} for c, t in own],
                     'needed': needed, 'needed_in_k1': bool(set(needed) & k1_claims)})
    cast = corpus.cast or {}
    names = [[ch['name'], *ch.get('aliases', [])] for ch in cast.get('characters', [])]
    Path(out).write_text(json.dumps({'label': label, 'characters': names, 'rows': rows}, ensure_ascii=False),
                         encoding='utf-8')
    print(json.dumps({'rows': len(rows), 'characters': len(names),
                      'pass_only': sum(1 for r in rows if r['needed'] and not r['needed_in_k1'])}))


if __name__ == '__main__':
    args = sys.argv[1:]
    main(*(args if len(args) == 2 else ['anne-full-sel40', *args]))
