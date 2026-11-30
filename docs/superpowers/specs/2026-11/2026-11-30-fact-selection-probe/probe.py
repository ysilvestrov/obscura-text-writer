"""Офлайн-проба відбору фактів K1f (без викликів моделей).

Гіпотеза: факти проходу Sonnet можна відібрати під сцену так, що вхід Ревізора лишається розміру K1, а запис із
деталлю кожної з 9 підкладених помилок (за суддею пам'яті прогону k1f-haiku-2) лишається у вході сцени помилки.

Відбирачі (записи K1 лишаються всі, як у K1; відбираються лише факти проходу, яких немає в K1):
- product@K1 / product@2xK1 — вбудований відбір продукту (`select_memory`) під бюджет, за якого анотований вхід K1f
  не довший за вхід K1 тієї сцени (або вдвічі довший);
- lexical@N — перші N фактів проходу за зваженим (idf) перетином слів запису з текстом сцени помилки.

Запуск із кореня репозиторію інтерпретатором .venv основної теки:
    python <цей файл> [LABEL]          # типово k1f-haiku-2; результат — results.json поруч і таблиця в stdout
"""
import importlib.util
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

APP = Path(__file__).resolve().parent
JUDGE_APP = APP.parent / '2026-11-30-memory-pass-bench'
_spec = importlib.util.spec_from_file_location('fact_judge', JUDGE_APP / 'fact_judge.py')
fj = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fj)  # also puts scripts/ and src/ on sys.path

from continuity_bench import selection  # noqa: E402

BUDGET = 80000  # the run's char budget
LEXICAL_N = (5, 10, 20, 40, 80)
STOP = set('''the and that with this from have had has was were been being they them their there then than what when
which while into onto upon your yours about after again before because could would should shall will just also very
said says only some such more most other over under same each much many like even ever never once here where whose
whom she her hers his him himself herself itself our ours out off for not but are its who how all any can did does
done one two three may might must well still yet too own made make makes'''.split())
WORD = re.compile(r"[A-Za-z][A-Za-z'’-]+")


def words(text: str) -> list[str]:
    return [w.lower().strip("'’-") for w in WORD.findall(text or '') if len(w) > 3 and w.lower() not in STOP]


def capture(scene, built, config):
    """check_input with `_select` intercepted: the selection input, the annotated items and the K1-style result."""
    seen = {}
    original = selection._select

    def spy(inp, annotated, char_budget, scene_id, flags):
        seen['inp'], seen['annotated'] = inp, annotated
        return original(inp, annotated, char_budget, scene_id, flags)

    selection._select = spy
    try:
        text, ids = selection.check_input(scene, built, config, BUDGET)
    finally:
        selection._select = original
    return text, ids, seen['inp'], seen['annotated']


def product_at(inp, annotated, scene_id, limit):
    """The largest product char budget whose annotated rendering is at most `limit` characters."""
    every = [i.claim_id for i in inp.items]
    full, ids = selection._select(inp, annotated, None, scene_id, None)
    if len(full) <= limit:
        return full, ids
    low, high, best = selection.minimal_chars(inp), len(full) - 1, None
    while low <= high:
        middle = (low + high) // 2
        try:
            text, chosen = selection._select(inp, annotated, middle, scene_id, [])
        except selection.CoreOverflow:
            low = middle + 1
            continue
        if len(text) <= limit:
            best, low = (text, chosen), middle + 1
        else:
            high = middle - 1
    if best is None:  # even the core is longer than the limit
        text, chosen = selection._select(inp, annotated, selection.minimal_chars(inp), scene_id, [])
        best = (text, chosen)
    assert set(best[1]) <= set(every)
    return best


def lexical_rank(pass_items, scene_text):
    """Pass items by idf-weighted overlap of their words with the scene text (ties: earlier source scene later)."""
    docs = {i.claim_id: set(words(i.text)) for i in pass_items}
    df = Counter(w for ws in docs.values() for w in ws)
    n = max(len(docs), 1)
    scene = Counter(words(scene_text))

    def score(item):
        return sum(math.log(1 + n / df[w]) for w in docs[item.claim_id] if w in scene)

    return sorted(pass_items, key=lambda i: (-score(i), -(i.source_scene or 0), i.claim_id))


def main(label: str = 'k1f-haiku-2') -> None:
    sys.stdout.reconfigure(encoding='utf-8')
    results = fj._results(label)
    corpus = fj._corpus(results)
    built = {c: fj._built(results, c) for c in ('K1', 'K1f')}
    mapping = json.loads((fj.JUDGE / f'{label}-map.json').read_text(encoding='utf-8'))
    verdicts = json.loads((fj.JUDGE / f'{label}-verdicts.json').read_text(encoding='utf-8'))
    scenes = {s.id: s for s in corpus.patched}
    rows = {}
    for patch, entry in sorted(mapping.items()):
        if entry == 'n/a':
            continue
        scene = scenes[entry['error_scene']]
        k1_text, k1_ids, _, _ = capture(scene, built['K1'], 'K1')
        f_text, f_ids, inp, annotated = capture(scene, built['K1f'], 'K1f')
        records = entry['records']
        needed = {records[r]['claims']['K1f'] for r in verdicts[patch]['records'] if 'K1f' in records[r]['claims']}
        k1_claims = set(k1_ids)
        pass_items = [i for i in inp.items if i.claim_id not in k1_claims]
        ranked = lexical_rank(pass_items, scene.text)
        ranks = [n for n, i in enumerate(ranked, start=1) if i.claim_id in needed]
        row = {'error_scene': scene.id, 'needed': len(needed), 'needed_in_k1': bool(needed & k1_claims),
               'pass_facts': len(pass_items), 'best_lexical_rank': min(ranks) if ranks else None,
               'chars': {'K1': len(k1_text), 'K1f_full': len(f_text)}, 'hit': {'K1f_full': bool(needed & set(f_ids))}}
        for name, limit in (('product@K1', len(k1_text)), ('product@2xK1', 2 * len(k1_text))):
            text, chosen = product_at(inp, annotated, scene.id, limit)
            row['chars'][name], row['hit'][name] = len(text), bool(needed & set(chosen))
        for top in LEXICAL_N:
            keep = k1_claims | {i.claim_id for i in ranked[:top]}
            chosen = [i.claim_id for i in inp.items if i.claim_id in keep]
            text = selection._render(annotated, set(chosen), inp)
            row['chars'][f'lexical@{top}'], row['hit'][f'lexical@{top}'] = len(text), bool(needed & set(chosen))
        rows[patch] = row
    names = list(next(iter(rows.values()))['hit'])
    summary = {n: {'hits': sum(r['hit'][n] for r in rows.values()),
                   'chars_vs_K1': round(sum(r['chars'][n] for r in rows.values()) / sum(r['chars']['K1'] for r in rows.values()), 2)}
               for n in names}
    out = {'label': label, 'patches': rows, 'summary': summary}
    (APP / 'results.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f'{"selector":14} {"hits/9":>6} {"chars/K1":>9}')
    for n, s in summary.items():
        print(f'{n:14} {s["hits"]:>6} {s["chars_vs_K1"]:>9}')
    print()
    for patch, r in rows.items():
        print(patch, r['error_scene'], 'needed', r['needed'], 'in K1' if r['needed_in_k1'] else '', 'pass', r['pass_facts'],
              'best lexical rank', r['best_lexical_rank'])


if __name__ == '__main__':
    main(*sys.argv[1:])
