"""Раунд 2 офлайн-проби короткого входу (RULE.md, «Раунд 2»): запит — речення тексту сцени.

- S — оцінка пункту: найбільша косинусна близькість bge-m3 до будь-якого речення сцени (≥ 4 слів);
- SL — по черзі S і LEX без повторів;
- SN — пункти зі спільним із текстом сцени рідкісним ім'ям (частота в книжці ≤ медіанної серед імен), у порядку S,
  далі решта в порядку S.

Запуск — як `rank.py` (середовище RAG, HF_HOME, HF_HUB_OFFLINE=1, `-I`):
    python -I rank2.py EXPORT.json OUT.json
OUT — лише claim id, без тексту; `coverage.py EXPORT OUT` рахує покриття методів S, SL, SN, LEX.
"""
import importlib.util
import json
import re
import statistics
import sys
from collections import Counter
from pathlib import Path

APP = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('si_rank', APP / 'rank.py')
r1 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(r1)

SPLIT = re.compile(r'[.!?\n]+')
MIN_WORDS = 4


def sentences(text: str) -> list[str]:
    return [s.strip() for s in SPLIT.split(text) if len(s.split()) >= MIN_WORDS]


def rare_names(text: str, names: set[str]) -> set[str]:
    counts = Counter(w for w in r1.MID.findall(text) if w in names)
    if not counts:
        return set()
    median = statistics.median(counts.values())
    return {w for w, n in counts.items() if n <= median}


def max_sim_order(dense, items: list[dict], queries: list[str]) -> list[str]:
    claims = [i['claim'] for i in items]
    if not claims or not queries:
        return claims
    import numpy as np
    vecs = np.stack(dense.vectors([i['text'] for i in items], dense.p))
    qs = np.stack(dense.vectors(queries, dense.q))
    best = (vecs @ qs.T).max(axis=1)
    return [claims[i] for i in sorted(range(len(claims)), key=lambda i: (-best[i], claims[i]))]


def main(path: str, out: str) -> None:
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    dense = r1.rs.probe.Dense(r1.rs.MODEL)
    result = {'label': data['label'], 'builds': data['builds'], 'rare_names': {}, 'orders': {}}
    for arm, scenes in data['scenes'].items():
        book = data['book_text'][arm]
        names = r1.book_names(book)
        rare = rare_names(book, names)
        result['rare_names'][arm] = sorted(rare)
        result['orders'][arm] = {}
        for sid, scene in scenes.items():
            lex = [i['claim'] for i in scene['items']]
            s = max_sim_order(dense, scene['items'], sentences(scene['text']))
            item_rare = {i['claim']: r1.names_in(i['text'], rare) for i in scene['items']}
            scene_rare = r1.names_in(scene['text'], rare)
            result['orders'][arm][sid] = {'S': s, 'SL': r1.hybrid_order(s, lex), 'LEX': lex,
                                          'SN': r1.entity_order(s, item_rare, scene_rare),
                                          'name_matched': sum(1 for c in lex if item_rare[c] & scene_rare)}
        print(arm, len(names), 'names', len(rare), 'rare', file=sys.stderr)
    Path(out).write_text(json.dumps(result), encoding='utf-8')


if __name__ == '__main__':
    main(*sys.argv[1:3])
