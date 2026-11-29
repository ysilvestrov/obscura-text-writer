"""Корінь платних стендів: тека з обліком витрат і кешами, що живе поза зоною прибирання C:/tmp (Windows)."""
import os
import sys
from pathlib import Path

IS_WINDOWS = sys.platform == 'win32' or os.name == 'nt'
DEFAULT_ROOT = Path(r'C:\work\bench') if IS_WINDOWS else Path.home() / 'obscura-bench'
ENV = 'OBSCURA_BENCH_DIR'
TMP = Path(r'C:\tmp')


def bench_root() -> Path:
    """Корінь стенда: OBSCURA_BENCH_DIR або типовий; у Windows відмовляє, якщо він у C:/tmp. Теку не створює."""
    value = os.environ.get(ENV, '').strip()
    root = Path(value) if value else DEFAULT_ROOT
    if not root.is_absolute():
        raise ValueError(f'{ENV} має бути абсолютним шляхом: {root}')
    if IS_WINDOWS:
        resolved, tmp = root.resolve(), TMP.resolve()
        if resolved == tmp or tmp in resolved.parents:
            raise ValueError(
                f'Корінь стендів не може лежати в {TMP}: ця тека щодня прибирається, а стенди зберігають там облік витрат. '
                f'Вкажіть інший шлях у {ENV} (типово {DEFAULT_ROOT}).')
    return root


def bench_dir(name: str) -> Path:
    return bench_root() / name


def legacy_guard(name: str, root: Path | None = None) -> None:
    """Відмовляє (Windows), якщо стенд ще лежить у C:/tmp/<name>, а нової теки немає: інакше запуск створив би
    порожній spend.json і обнулив облік ліміту. `root` — фактичний ROOT стенда; для нетипового (підміненого) кореня
    захист не діє. Викликати перед будь-яким записом, не під час імпорту."""
    if not IS_WINDOWS:
        return
    new = bench_dir(name)
    if root is not None and Path(root) != new:
        return
    old = TMP / name
    if old.exists() and not new.exists():
        raise ValueError(
            f'Стенд «{name}» ще лежить у {old}, а в корені стендів {new} теки немає: запуск почав би новий облік витрат. '
            f'Спершу перенесіть стару теку в корінь стендів (Move-Item "{old}" "{new}"), потім запускайте.')
