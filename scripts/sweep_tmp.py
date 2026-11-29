"""Прибирання застарілих одноразових одиниць у C:\tmp (лише stdlib).

Цей модуль містить план прибирання й безпечне видалення. Видалення ніколи не
йде за junction/symlink, не виходить за межі кореня і не використовує
shutil.rmtree.
"""
from __future__ import annotations

import os
import stat
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(r'C:\tmp')
CONTAINERS = ('pt', 'browser', 'shots', 'scratch')
SERVICE = '_sweep'
BENCH_NAMES = ('continuity-bench', 'editor-bench', 'rag-bench')
DEFAULT_DAYS = 7


class SweepRefused(Exception):
    """Корінь прибирання небезпечний або недійсний."""


def is_reparse(path: Path) -> bool:
    """Чи є шлях reparse point (junction/symlink), не переходячи за ним."""
    if os.name == 'nt':
        attrs = os.lstat(path).st_file_attributes
        return bool(attrs & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    return path.is_symlink()


def check_root(root: Path) -> Path:
    root = Path(root)
    if not root.is_absolute():
        raise SweepRefused(f'корінь не абсолютний: {root}')
    if not root.exists():
        raise SweepRefused(f'корінь не існує: {root}')
    resolved = root.resolve()
    if resolved.parent == resolved:
        raise SweepRefused(f'корінь диска відхилено: {root}')
    if is_reparse(root):
        raise SweepRefused(f'корінь є reparse point: {root}')
    return resolved


def _children(path: Path) -> list[Path]:
    try:
        return sorted(Path(e.path) for e in os.scandir(path))
    except OSError:
        return []


def _is_real_dir(path: Path) -> bool:
    return not is_reparse(path) and path.is_dir()


def units(root: Path) -> list[Path]:
    result: list[Path] = []
    for entry in _children(root):
        name = entry.name
        if name == SERVICE:
            continue
        if name not in CONTAINERS:
            result.append(entry)
            continue
        if not _is_real_dir(entry):
            continue
        for child in _children(entry):
            if name == 'pt' and child.name.startswith('pytest-of-') and _is_real_dir(child):
                result.extend(_children(child))
            else:
                result.append(child)
    return result


def newest_mtime(path: Path) -> float:
    newest = os.lstat(path).st_mtime
    if not _is_real_dir(path):
        return newest
    for child in _children(path):
        try:
            newest = max(newest, newest_mtime(child))
        except OSError:
            continue
    return newest


def has_git(path: Path) -> bool:
    if not _is_real_dir(path):
        return False
    for child in _children(path):
        if child.name == '.git' or has_git(child):
            return True
    return False


def bench_blockers(root: Path) -> list[Path]:
    found: list[Path] = []
    for entry in _children(root):
        if entry.name in BENCH_NAMES:
            found.append(entry)
        if not _is_real_dir(entry):
            continue
        for child in _children(entry):
            if child.name == 'spend.json':
                found.append(child)
            elif _is_real_dir(child):
                found.extend(g for g in _children(child) if g.name == 'spend.json')
    return found


@dataclass
class Plan:
    delete: list[Path] = field(default_factory=list)
    skipped: list[tuple[Path, str]] = field(default_factory=list)
    blockers: list[Path] = field(default_factory=list)


def plan_sweep(root: Path, *, now: float, days: int, registered: set[Path]) -> Plan:
    plan = Plan(blockers=bench_blockers(root))
    limit = days * 86400
    for unit in units(root):
        try:
            if has_git(unit) or unit.resolve() in registered:
                plan.skipped.append((unit, 'worktree'))
            elif now - newest_mtime(unit) > limit:
                plan.delete.append(unit)
            else:
                plan.skipped.append((unit, 'fresh'))
        except OSError as exc:
            plan.skipped.append((unit, f'error: {exc}'))
    return plan


def _under(path: Path, root: Path) -> bool:
    """Чи лежить path під root; для reparse point перевіряється його батьківська тека."""
    try:
        base = root.resolve()
        if is_reparse(path):
            real = path.parent.resolve() / path.name
        else:
            real = path.resolve(strict=False)
        return real != base and base in real.parents
    except OSError:
        return False


def delete_unit(path: Path, root: Path) -> list[str]:
    """Видаляє одиницю; повертає помилки (порожній список = успіх)."""
    errors: list[str] = []

    def remove(p: Path) -> None:
        if not _under(p, root):
            errors.append(f'{p}: поза коренем {root}, пропущено')
            return
        try:
            if is_reparse(p):
                (os.rmdir if p.is_dir() else os.unlink)(p)  # лише посилання
            elif p.is_dir():
                for child in list(os.scandir(p)):
                    remove(Path(child.path))
                os.rmdir(p)
            else:
                os.chmod(p, stat.S_IWRITE)
                os.unlink(p)
        except OSError as exc:
            errors.append(f'{p}: {exc}')

    remove(Path(path))
    return errors
