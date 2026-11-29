"""Прибирання застарілих одноразових одиниць у C:\tmp (лише stdlib).

Цей модуль містить план прибирання й безпечне видалення. Видалення ніколи не
йде за junction/symlink, не виходить за межі кореня і не використовує
shutil.rmtree.
"""
from __future__ import annotations

import argparse
import os
import stat
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(r'C:\tmp')
REPO = Path(r'C:\Projects\text-generator')
PYTHON = r'C:\Users\yuriy\AppData\Local\Programs\Python\Python312\python.exe'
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
    """Вміст теки; нечитабельна тека — помилка (OSError), а не порожній список."""
    with os.scandir(path) as it:
        return sorted(Path(e.path) for e in it)


def _children_or_empty(path: Path) -> list[Path]:
    try:
        return _children(path)
    except OSError:
        return []


def _is_real_dir(path: Path) -> bool:
    return not is_reparse(path) and path.is_dir()


def units(root: Path, registered: set[Path] | frozenset[Path] = frozenset()) -> list[Path]:
    result: list[Path] = []
    for entry in _children_or_empty(root):
        name = entry.name
        if name == SERVICE:
            continue
        if name not in CONTAINERS:
            result.append(entry)
            continue
        if not _is_real_dir(entry):
            continue
        try:
            children = _children(entry)
        except OSError:
            result.append(entry)  # нечитабельний контейнер: пропуск з error, а не мовчазне зникнення
            continue
        if _is_registered(entry, registered) or any(c.name == '.git' for c in children):
            result.append(entry)  # контейнер сам є worktree: не розбирати на частини
            continue
        for child in children:
            if name == 'pt' and child.name.startswith('pytest-of-') and _is_real_dir(child):
                try:
                    grand = _children(child)
                except OSError:
                    result.append(child)
                    continue
                if _is_registered(child, registered) or any(g.name == '.git' for g in grand):
                    result.append(child)  # pytest-of-* сам є worktree: ціла одиниця
                else:
                    result.extend(grand)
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
        except FileNotFoundError:
            continue  # зник під час обходу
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
    for entry in _children_or_empty(root):
        if entry.name in BENCH_NAMES:
            found.append(entry)
        if not _is_real_dir(entry):
            continue
        for child in _children_or_empty(entry):
            if child.name == 'spend.json':
                found.append(child)
            elif _is_real_dir(child):
                found.extend(g for g in _children_or_empty(child) if g.name == 'spend.json')
    return found


@dataclass
class Plan:
    delete: list[Path] = field(default_factory=list)
    skipped: list[tuple[Path, str]] = field(default_factory=list)
    blockers: list[Path] = field(default_factory=list)


def _is_registered(unit: Path, registered: set[Path]) -> bool:
    u = unit.resolve()
    return any(r == u or u in r.parents or r in u.parents for r in registered)


def plan_sweep(root: Path, *, now: float, days: int, registered: set[Path]) -> Plan:
    plan = Plan(blockers=bench_blockers(root))
    limit = days * 86400
    for unit in units(root, registered):
        try:
            if has_git(unit) or _is_registered(unit, registered):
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


def _retry_writable(op, p: Path) -> None:
    """Виконує op(p); при PermissionError знімає read-only і повторює один раз."""
    try:
        op(p)
    except PermissionError:
        os.chmod(p, stat.S_IWRITE)
        op(p)


def delete_unit(path: Path, root: Path) -> list[str]:
    """Видаляє одиницю; повертає помилки (порожній список = успіх)."""
    errors: list[str] = []
    try:
        base = root.resolve()
        real = Path(path).parent.resolve() / Path(path).name
        if real == base or (real.parent == base and real.name in CONTAINERS + (SERVICE,)):
            return [f'{path}: корінь, контейнер чи службова тека не видаляються']
    except OSError as exc:
        return [f'{path}: {exc}']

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
                _retry_writable(os.rmdir, p)
            else:
                _retry_writable(os.unlink, p)
        except OSError as exc:
            errors.append(f'{p}: {exc}')

    remove(Path(path))
    return errors


def registered_worktrees(repo: Path, report: list[str] | None = None) -> set[Path] | None:
    """Шляхи worktree, зареєстровані в git; помилка git → None і рядок звіту."""
    try:
        proc = subprocess.run(['git', '-C', str(repo), 'worktree', 'list', '--porcelain'],
                              capture_output=True, text=True, encoding='utf-8')
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.strip() or f'git exit {proc.returncode}')
    except (OSError, RuntimeError) as exc:
        if report is not None:
            report.append(f'git worktree list не вдався: {exc}')
        return None
    found: set[Path] = set()
    for line in proc.stdout.splitlines():
        if line.startswith('worktree '):
            found.add(Path(line[len('worktree '):]).resolve())
    return found


def worktree_report(repo: Path, registered: set[Path] | None) -> list[str]:
    """Теки worktree без реєстрації в git і зареєстровані шляхи, яких немає на диску."""
    if registered is None:
        return ['перевірку orphan-тек пропущено: git worktree list не вдався']
    base = repo / '.claude' / 'worktrees'
    known = {r.resolve() for r in registered}
    rows: list[tuple[str, str]] = []
    if base.is_dir():
        for d in _children_or_empty(base):
            if d.is_dir() and d.resolve() not in known:
                rows.append((str(d), f'orphan dir: {d}'))
    for r in registered:
        if not r.exists():
            rows.append((str(r), f'missing dir: {r}'))
    return [text for _, text in sorted(rows)]


def tree_size(path: Path) -> int:
    """Сума lstat-розмірів дерева без переходу за reparse point; 0 якщо нечитабельне."""
    try:
        total = os.lstat(path).st_size
        if _is_real_dir(path):
            for child in _children(path):
                total += tree_size(child)
        return total
    except OSError:
        return 0


def _age_days(path: Path, now: float) -> str:
    try:
        return f'{(now - newest_mtime(path)) / 86400:.1f}'
    except OSError:
        return '-'


class _Log:
    def __init__(self, log_dir: Path, mode: str, now: float, echo: bool = False) -> None:
        self.mode = mode
        self.echo = echo
        stamp = datetime.fromtimestamp(now, timezone.utc)
        self.stamp = stamp.strftime('%Y-%m-%dT%H:%M:%SZ')
        log_dir.mkdir(parents=True, exist_ok=True)
        self.path = log_dir / f'sweep-{stamp:%Y-%m}.log'
        self.failed = False
        with open(self.path, 'a', encoding='utf-8'):
            pass  # журнал має бути придатним до запису до будь-якого видалення

    def write(self, action: str, subject, age: str, size, result: str) -> None:
        row = '\t'.join([self.stamp, self.mode, action, str(subject), age, str(size),
                         result.replace('\t', ' ').replace('\n', ' ')])
        try:
            with open(self.path, 'a', encoding='utf-8') as fh:
                fh.write(row + '\n')
        except OSError as exc:
            if not self.failed:
                print(f'Помилка запису журналу {self.path}: {exc}', file=sys.stderr)
            self.failed = True
        if self.echo:
            print('  '.join([action, str(subject), age, str(size), result]))


def run(root: Path, *, apply: bool, days: int, now: float, registered: set[Path] | None,
        log_dir: Path, report: list[str], echo: bool = False) -> int:
    try:
        log = _Log(log_dir, 'apply' if apply else 'dry-run', now, echo)
    except OSError as exc:
        print(f'Журнал недоступний, нічого не зроблено: {exc}', file=sys.stderr)
        return 1
    discovery_failed = registered is None
    registered = set() if registered is None else registered
    plan = plan_sweep(root, now=now, days=days, registered=registered)
    for line in report:
        log.write('report', line, '-', '-', 'ok')
    for blocker in plan.blockers:
        log.write('blocked', blocker, '-', '-', 'ok')
    for unit, reason in plan.skipped:
        if reason == 'worktree':
            log.write('skip-worktree', unit, _age_days(unit, now), tree_size(unit), 'ok')
        elif reason.startswith('error'):
            log.write('report', unit, '-', '-', reason)
    if discovery_failed:
        log.write('blocked', 'git worktree list не вдався: зареєстровані worktree невідомі', '-', '-', 'ok')
        return 2
    if plan.blockers and apply:
        return 2
    failed = False
    for unit in plan.delete:
        if apply:
            try:
                if has_git(unit) or _is_registered(unit, registered):
                    log.write('skip-worktree', unit, '-', '-', 'ok')
                    continue
                if now - newest_mtime(unit) <= days * 86400:
                    log.write('skip-fresh', unit, '-', '-', 'ok')
                    continue
            except OSError as exc:
                failed = True
                log.write('report', unit, '-', '-', f'error: {exc}')
                continue
        age, size = _age_days(unit, now), tree_size(unit)
        if not apply:
            log.write('would-delete', unit, age, size, 'ok')
            continue
        errors = delete_unit(unit, root)
        if errors:
            failed = True
        log.write('delete', unit, age, size, 'ok' if not errors else 'error: ' + '; '.join(errors))
    if plan.blockers:
        return 2
    return 1 if failed or log.failed else 0


def install_task_command() -> str:
    script = REPO / 'scripts' / 'sweep_tmp.py'
    return (f'schtasks /Create /SC DAILY /TN ObscuraSweepTmp /ST 12:00 '
            f'/TR "\\"{PYTHON}\\" \\"{script}\\" --apply"')


def _positive_int(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError('має бути цілим числом ≥ 1')
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Прибирання застарілих одиниць у C:\\tmp')
    parser.add_argument('--apply', action='store_true', help='справді видаляти (інакше сухий прогін)')
    parser.add_argument('--days', type=_positive_int, default=DEFAULT_DAYS)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--install-task', action='store_true',
                        help='надрукувати команду реєстрації щоденного завдання й вийти')
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='replace')
    if args.install_task:
        print(install_task_command())
        print('Команда для cmd.exe (не для PowerShell); реєстрацію виконує власник.')
        return 0
    try:
        root = check_root(args.root)
    except SweepRefused as exc:
        print(f'Відмова: {exc}', file=sys.stderr)
        return 3
    if args.apply and root != ROOT.resolve():
        print(f'Відмова: --apply лише для {ROOT}, не для {root}', file=sys.stderr)
        return 3
    report: list[str] = []
    registered: set[Path] | None = set()
    if REPO.exists():
        registered = registered_worktrees(REPO, report)
        report += worktree_report(REPO, registered)
    now = time.time()
    log_dir = root / SERVICE
    code = run(root, apply=args.apply, days=args.days, now=now, registered=registered,
               log_dir=log_dir, report=report, echo=True)
    print(f"sweep {'apply' if args.apply else 'dry-run'}: код {code}, журнал {log_dir}")
    return code


if __name__ == '__main__':
    sys.exit(main())
