"""Корінь платних стендів: тека з обліком витрат і кешами, що живе поза зоною прибирання C:/tmp."""
import os
from pathlib import Path

DEFAULT_ROOT = Path(r'C:\work\bench')
ENV = 'OBSCURA_BENCH_DIR'
TMP = Path(r'C:\tmp')


def bench_root() -> Path:
    """Корінь стендів: OBSCURA_BENCH_DIR або C:/work/bench; відмовляє, якщо він у C:/tmp. Теку не створює."""
    value = os.environ.get(ENV, '').strip()
    root = Path(value) if value else DEFAULT_ROOT
    if not root.is_absolute():
        raise ValueError(f'{ENV} має бути абсолютним шляхом: {root}')
    resolved, tmp = root.resolve(), TMP.resolve()
    if resolved == tmp or tmp in resolved.parents:
        raise ValueError(
            f'Корінь стендів не може лежати в {TMP}: ця тека щодня прибирається, а стенди зберігають там облік витрат. '
            f'Вкажіть інший шлях у {ENV} (типово {DEFAULT_ROOT}).')
    return root


def bench_dir(name: str) -> Path:
    return bench_root() / name
