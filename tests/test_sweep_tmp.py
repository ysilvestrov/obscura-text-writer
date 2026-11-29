"""Тести scripts/sweep_tmp.py: план прибирання й безпечне видалення."""
from __future__ import annotations

import importlib.util
import os
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location('sweep_tmp', ROOT_DIR / 'scripts' / 'sweep_tmp.py')
sweep = importlib.util.module_from_spec(_spec)
sys.modules['sweep_tmp'] = sweep
_spec.loader.exec_module(sweep)

NOW = time.time()
DAY = 86400
windows_only = pytest.mark.skipif(sys.platform != 'win32', reason='junction лише на Windows')


def age(path: Path, days: float) -> None:
    ts = NOW - days * DAY
    items = [path]
    if path.is_dir() and not path.is_symlink():
        items += list(path.rglob('*'))
    for item in items:
        os.utime(item, (ts, ts))


def make(path: Path, text: str = 'x') -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def junction(link: Path, target: Path) -> None:
    subprocess.run(['cmd', '/c', 'mklink', '/J', str(link), str(target)], check=True,
                   stdout=subprocess.DEVNULL)


@pytest.fixture
def root(tmp_path):
    r = tmp_path / 'r'
    r.mkdir()
    return r


def plan(root, registered=()):
    return sweep.plan_sweep(root, now=NOW, days=7, registered=set(registered))


def test_old_unit_is_planned_and_fresh_is_skipped(root):
    make(root / 'old' / 'f.txt')
    make(root / 'new' / 'f.txt')
    age(root / 'old', 10)
    age(root / 'new', 1)
    p = plan(root)
    assert p.delete == [root / 'old']
    assert p.skipped == [(root / 'new', 'fresh')]


def test_deep_fresh_file_keeps_unit(root):
    make(root / 'old' / 'a' / 'b' / 'c.txt')
    age(root / 'old', 10)
    os.utime(root / 'old' / 'a' / 'b' / 'c.txt', (NOW, NOW))
    p = plan(root)
    assert p.delete == []
    assert p.skipped == [(root / 'old', 'fresh')]


def test_containers_are_swept_one_level_down(root):
    make(root / 'pt' / 'pytest-of-u' / 'pytest-1' / 'f')
    make(root / 'pt' / 'pytest-of-u' / 'pytest-2' / 'f')
    make(root / 'pt' / 'stray.txt')
    make(root / 'browser' / 'x' / 'f')
    for d in (root / 'pt' / 'pytest-of-u' / 'pytest-1', root / 'browser' / 'x', root / 'pt' / 'stray.txt'):
        age(d, 10)
    age(root / 'pt' / 'pytest-of-u' / 'pytest-2', 1)
    p = plan(root)
    assert set(p.delete) == {root / 'pt' / 'pytest-of-u' / 'pytest-1', root / 'browser' / 'x',
                             root / 'pt' / 'stray.txt'}
    assert root / 'pt' not in p.delete and root / 'browser' not in p.delete
    assert all(path not in (root / 'pt', root / 'browser') for path, _ in p.skipped)


def test_service_dir_is_never_planned(root):
    make(root / '_sweep' / 'log.txt')
    age(root / '_sweep', 30)
    p = plan(root)
    assert p.delete == []
    assert p.skipped == []


def test_worktree_is_skipped(root):
    make(root / 'wt' / '.git')
    make(root / 'reg' / 'f.txt')
    age(root / 'wt', 10)
    age(root / 'reg', 10)
    p = plan(root, registered={(root / 'reg').resolve()})
    assert p.delete == []
    assert dict(p.skipped) == {root / 'wt': 'worktree', root / 'reg': 'worktree'}


def test_bench_names_and_spend_json_block(root):
    (root / 'continuity-bench').mkdir()
    make(root / 'x' / 'y' / 'spend.json')
    make(root / 'z' / 'spend.json')
    make(root / 'q' / 'a' / 'b' / 'spend.json')  # 3-й рівень — не враховується
    b = sweep.bench_blockers(root)
    assert set(b) == {root / 'continuity-bench', root / 'x' / 'y' / 'spend.json',
                      root / 'z' / 'spend.json'}


@windows_only
def test_junction_is_unlinked_not_followed(root, tmp_path):
    outside = tmp_path / 'outside'
    make(outside / 'keep.txt')
    make(root / 'old' / 'f.txt')
    junction(root / 'old' / 'link', outside)
    age(root / 'old' / 'f.txt', 10)
    assert sweep.delete_unit(root / 'old', root) == []
    assert not (root / 'old').exists()
    assert (outside / 'keep.txt').exists()


@windows_only
def test_junction_unit_itself_is_unlinked(root, tmp_path):
    outside = tmp_path / 'outside'
    make(outside / 'keep.txt')
    junction(root / 'lnk', outside)
    assert sweep.delete_unit(root / 'lnk', root) == []
    assert not (root / 'lnk').exists()
    assert (outside / 'keep.txt').exists()


def test_readonly_file_is_removed(root):
    f = make(root / 'ro' / 'f.txt')
    os.chmod(f, stat.S_IREAD)
    assert sweep.delete_unit(root / 'ro', root) == []
    assert not (root / 'ro').exists()


@windows_only
def test_locked_file_reports_error_and_keeps_unit(root):
    f = make(root / 'lk' / 'f.txt')
    handle = open(f, 'rb')
    try:
        errors = sweep.delete_unit(root / 'lk', root)
    finally:
        handle.close()
    assert errors
    assert (root / 'lk').exists()


def test_check_root_refuses_drive_root_and_reparse(tmp_path):
    with pytest.raises(sweep.SweepRefused):
        sweep.check_root(Path(tmp_path.anchor))
    with pytest.raises(sweep.SweepRefused):
        sweep.check_root(tmp_path / 'missing')
    ok = tmp_path / 'ok'
    ok.mkdir()
    assert sweep.check_root(ok) == ok.resolve()
    if sys.platform == 'win32':
        junction(tmp_path / 'jn', ok)
        with pytest.raises(sweep.SweepRefused):
            sweep.check_root(tmp_path / 'jn')


def test_path_outside_root_is_refused(root, tmp_path):
    other = tmp_path / 'elsewhere'
    make(other / 'f.txt')
    errors = sweep.delete_unit(other, root)
    assert errors
    assert (other / 'f.txt').exists()
