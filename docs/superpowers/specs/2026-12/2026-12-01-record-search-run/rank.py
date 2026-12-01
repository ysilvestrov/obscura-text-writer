"""Крок 2 файлу рангів (спека 2026-12-01-record-search-run): bge-m3 за власними записами сцени, кандидати по черзі.

Кожен власний запис сцени ранжує факти проходу за косинусною близькістю bge-m3; кандидати беруться по черзі (перші
місця всіх записів, потім другі…), далі решта фактів у лексичному порядку стенда. Сцена без власних записів отримує
лексичний порядок, тобто той самий відбір, що K1f@N. Список сцени — повна перестановка її фактів проходу.

Запуск інтерпретатором середовища RAG-стенда (sentence-transformers, модель у його кеші HF):
    set HF_HOME=C:\\work\\bench\\rag-bench\\hf
    set HF_HUB_OFFLINE=1
    C:\\work\\bench\\rag-bench\\venv\\Scripts\\python.exe -I <цей файл> EXPORT.json OUT.json
OUT — файл для `run.py --fact-rank-file`.
"""
import importlib.util
import json
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('probe_rank', APP.parent / '2026-12-01-candidate-search-probe' / 'rank.py')
probe = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(probe)

MODEL = 'bge-m3'


def scene_order(candidates: list[str], own_rankings: list[list[str]]) -> list[str]:
    """Round robin over the records' rankings, then the rest of `candidates` (lexical order) — a permutation of it."""
    head = probe.round_robin(own_rankings)
    taken = set(head)
    return head + [c for c in candidates if c not in taken]


def rank_scene(dense, scene: dict) -> list[str]:
    candidates = [c['claim'] for c in scene['candidates']]
    if not candidates or not scene['own']:
        return candidates
    import numpy as np
    facts = np.stack(dense.vectors([c['text'] for c in scene['candidates']], dense.p))
    queries = np.stack(dense.vectors(scene['own'], dense.q))
    sims = facts @ queries.T  # facts x records
    rankings = [[candidates[i] for i in sorted(range(len(candidates)), key=lambda i: (-sims[i, j], candidates[i]))]
                for j in range(len(scene['own']))]
    return scene_order(candidates, rankings)


def main(path: str, out: str) -> None:
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    dense = probe.Dense(MODEL)
    model_id, revision, _, _ = probe.DENSE[MODEL]
    rank = {arm: {sid: rank_scene(dense, s) for sid, s in scenes.items()} for arm, scenes in data['scenes'].items()}
    no_own = {arm: sorted(sid for sid, s in scenes.items() if not s['own']) for arm, scenes in data['scenes'].items()}
    Path(out).write_text(json.dumps({'method': 'bge-m3 over the scene own records, round robin, lexical tail',
                                     'model': model_id, 'revision': revision, 'label': data['label'],
                                     'builds': data['builds'], 'no_own_records': no_own, 'rank': rank}),
                         encoding='utf-8')
    print(json.dumps({arm: len(v) for arm, v in rank.items()}), json.dumps(no_own))


if __name__ == '__main__':
    main(*sys.argv[1:3])
