"""Крок 2 офлайн-проби короткого входу: порядки всіх пунктів входу K1f для кожної сцени (правило — RULE.md).

- R — bge-m3 за власними записами сцени, по черзі (як `2026-12-01-record-search-run/rank.py`), далі лексичний хвіст;
- E — пункти, де є ім'я, яке згадує сцена, у порядку R, далі решта в порядку R;
- H — по черзі R і E без повторів;
- LEX — лексичний порядок стенда (довідково).

Імена — евристика без карток (у наборі dev їх немає): слова з великої літери не на початку речення, що трапляються в
книжці плеча ≥ 5 разів так і рідше ніж у 20% випадків з малої.

Запуск інтерпретатором середовища RAG-стенда:
    set HF_HOME=C:\\work\\bench\\rag-bench\\hf
    set HF_HUB_OFFLINE=1
    C:\\work\\bench\\rag-bench\\venv\\Scripts\\python.exe -I <цей файл> EXPORT.json OUT.json
OUT — лише claim id і списки імен, без тексту книжки.
"""
import importlib.util
import json
import re
import sys
from collections import Counter
from pathlib import Path

APP = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('rs_rank', APP.parent / '2026-12-01-record-search-run' / 'rank.py')
rs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rs)

WORD = re.compile(r"[A-Za-z][a-z']+")
MID = re.compile(r"(?<![.!?\"“”'‘’—:\n])\s+([A-Z][a-z']+)")
MIN_COUNT, MAX_LOWER_SHARE = 5, 0.2


def book_names(text: str) -> set[str]:
    capital = Counter(MID.findall(text))
    lower = Counter(w for w in WORD.findall(text) if w[0].islower())
    return {w for w, n in capital.items()
            if n >= MIN_COUNT and w != 'I' and lower[w.lower()] < MAX_LOWER_SHARE * (n + lower[w.lower()])}


def names_in(text: str, names: set[str]) -> set[str]:
    return {w for w in WORD.findall(text) if w in names}


def entity_order(r_order: list[str], item_names: dict[str, set[str]], scene_names: set[str]) -> list[str]:
    head = [c for c in r_order if item_names[c] & scene_names]
    taken = set(head)
    return head + [c for c in r_order if c not in taken]


def hybrid_order(a: list[str], b: list[str]) -> list[str]:
    out, seen = [], set()
    for pair in zip(a, b):
        for c in pair:
            if c not in seen:
                seen.add(c)
                out.append(c)
    return out


def main(path: str, out: str) -> None:
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    dense = rs.probe.Dense(rs.MODEL)
    result = {'label': data['label'], 'builds': data['builds'], 'names': {}, 'orders': {}}
    for arm, scenes in data['scenes'].items():
        names = book_names(data['book_text'][arm])
        result['names'][arm] = sorted(names)
        result['orders'][arm] = {}
        for sid, scene in scenes.items():
            lex = [i['claim'] for i in scene['items']]
            r = rs.rank_scene(dense, {'candidates': [{'claim': i['claim'], 'text': i['text']} for i in scene['items']],
                                      'own': scene['own']})
            item_names = {i['claim']: names_in(i['text'], names) for i in scene['items']}
            mentioned = names_in(scene['text'], names)
            e = entity_order(r, item_names, mentioned)
            result['orders'][arm][sid] = {'R': r, 'E': e, 'H': hybrid_order(r, e), 'LEX': lex,
                                          'scene_names': sorted(mentioned),
                                          'name_matched': sum(1 for c in lex if item_names[c] & mentioned)}
        print(arm, len(names), 'names', file=sys.stderr)
    Path(out).write_text(json.dumps(result), encoding='utf-8')


if __name__ == '__main__':
    main(*sys.argv[1:3])
