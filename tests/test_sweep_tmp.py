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


@pytest.mark.req('DEV-TMP')
def test_old_unit_is_planned_and_fresh_is_skipped(root):
    make(root / 'old' / 'f.txt')
    make(root / 'new' / 'f.txt')
    age(root / 'old', 10)
    age(root / 'new', 1)
    p = plan(root)
    assert p.delete == [root / 'old']
    assert p.skipped == [(root / 'new', 'fresh')]


@pytest.mark.req('DEV-TMP')
def test_deep_fresh_file_keeps_unit(root):
    make(root / 'old' / 'a' / 'b' / 'c.txt')
    age(root / 'old', 10)
    os.utime(root / 'old' / 'a' / 'b' / 'c.txt', (NOW, NOW))
    p = plan(root)
    assert p.delete == []
    assert p.skipped == [(root / 'old', 'fresh')]


@pytest.mark.req('DEV-TMP')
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


@pytest.mark.req('DEV-TMP')
def test_service_dir_is_never_planned(root):
    make(root / '_sweep' / 'log.txt')
    age(root / '_sweep', 30)
    p = plan(root)
    assert p.delete == []
    assert p.skipped == []


@pytest.mark.req('DEV-TMP')
def test_worktree_is_skipped(root):
    make(root / 'wt' / '.git')
    make(root / 'reg' / 'f.txt')
    age(root / 'wt', 10)
    age(root / 'reg', 10)
    p = plan(root, registered={(root / 'reg').resolve()})
    assert p.delete == []
    assert dict(p.skipped) == {root / 'wt': 'worktree', root / 'reg': 'worktree'}


@pytest.mark.req('DEV-TMP')
def test_bench_names_and_spend_json_block(root):
    (root / 'continuity-bench').mkdir()
    make(root / 'x' / 'y' / 'spend.json')
    make(root / 'z' / 'spend.json')
    make(root / 'q' / 'a' / 'b' / 'spend.json')  # 3-й рівень — не враховується
    b = sweep.bench_blockers(root)
    assert set(b) == {root / 'continuity-bench', root / 'x' / 'y' / 'spend.json',
                      root / 'z' / 'spend.json'}


@pytest.mark.req('DEV-TMP')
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


@pytest.mark.req('DEV-TMP')
@windows_only
def test_junction_unit_itself_is_unlinked(root, tmp_path):
    outside = tmp_path / 'outside'
    make(outside / 'keep.txt')
    junction(root / 'lnk', outside)
    assert sweep.delete_unit(root / 'lnk', root) == []
    assert not (root / 'lnk').exists()
    assert (outside / 'keep.txt').exists()


@pytest.mark.req('DEV-TMP')
def test_readonly_file_is_removed(root):
    f = make(root / 'ro' / 'f.txt')
    os.chmod(f, stat.S_IREAD)
    assert sweep.delete_unit(root / 'ro', root) == []
    assert not (root / 'ro').exists()


@pytest.mark.req('DEV-TMP')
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


@pytest.mark.req('DEV-TMP')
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


@pytest.mark.req('DEV-TMP')
def test_path_outside_root_is_refused(root, tmp_path):
    other = tmp_path / 'elsewhere'
    make(other / 'f.txt')
    errors = sweep.delete_unit(other, root)
    assert errors
    assert (other / 'f.txt').exists()


@pytest.mark.req('DEV-TMP')
@windows_only
def test_readonly_directory_is_removed(root):
    make(root / 'rod' / 'sub' / 'f.txt')
    subprocess.run(['attrib', '+r', str(root / 'rod' / 'sub')], check=True)
    assert sweep.delete_unit(root / 'rod', root) == []
    assert not (root / 'rod').exists()


@pytest.mark.req('DEV-TMP')
def test_delete_unit_does_not_chmod_writable_files(root, monkeypatch):
    f = make(root / 'w' / 'f.txt')
    calls = []
    real = os.chmod

    def spy(p, m, *a, **k):
        calls.append(str(p))
        return real(p, m, *a, **k)

    monkeypatch.setattr(os, 'chmod', spy)
    assert sweep.delete_unit(root / 'w', root) == []
    assert str(f) not in calls


@pytest.mark.req('DEV-TMP')
def test_unreadable_directory_is_skipped_not_deleted(root, monkeypatch):
    make(root / 'old' / 'bad' / 'f.txt')
    make(root / 'old2' / 'f.txt')
    age(root / 'old', 10)
    age(root / 'old2', 10)
    real = sweep._children

    def children(path):
        if Path(path).name == 'bad':
            raise PermissionError('denied')
        return real(path)

    monkeypatch.setattr(sweep, '_children', children)
    p = plan(root)
    assert p.delete == [root / 'old2']
    assert [(u, r.split(':')[0]) for u, r in p.skipped] == [(root / 'old', 'error')]


@pytest.mark.req('DEV-TMP')
def test_nested_registered_worktree_marks_unit(root):
    make(root / 'old' / 'sub' / 'wt' / 'f.txt')
    age(root / 'old', 10)
    p = plan(root, registered={(root / 'old' / 'sub' / 'wt').resolve()})
    assert p.delete == []
    assert p.skipped == [(root / 'old', 'worktree')]


LATER = NOW + 10 * DAY  # «зараз» для плану: сама junction (створена близько NOW) уже стара


def plan_later(root):
    return sweep.plan_sweep(root, now=LATER, days=7, registered=set())


@pytest.mark.req('DEV-TMP')
@windows_only
def test_fresh_junction_target_does_not_keep_old_unit(root, tmp_path):
    outside = tmp_path / 'outside'
    make(outside / 'fresh.txt')
    os.utime(outside / 'fresh.txt', (LATER - DAY, LATER - DAY))
    make(root / 'old' / 'f.txt')
    junction(root / 'old' / 'link', outside)
    age(root / 'old' / 'f.txt', 10)
    os.utime(root / 'old', (NOW - 10 * DAY,) * 2)
    assert plan_later(root).delete == [root / 'old']


@pytest.mark.req('DEV-TMP')
@windows_only
def test_junction_to_git_dir_is_not_a_worktree(root, tmp_path):
    outside = tmp_path / 'outside'
    make(outside / '.git')
    make(root / 'old' / 'f.txt')
    junction(root / 'old' / 'link', outside)
    age(root / 'old' / 'f.txt', 10)
    os.utime(root / 'old', (NOW - 10 * DAY,) * 2)
    assert plan_later(root).delete == [root / 'old']


def read_log(log_dir):
    lines = []
    for f in sorted(log_dir.glob('sweep-*.log')):
        lines += [ln.split('\t') for ln in f.read_text(encoding='utf-8').splitlines()]
    return lines


def run_sweep(root, tmp_path, *, apply, registered=()):
    log_dir = tmp_path / 'logs'
    code = sweep.run(root, apply=apply, days=7, now=NOW, registered=set(registered),
                     log_dir=log_dir, report=[])
    return code, read_log(log_dir)


@pytest.mark.req('DEV-TMP')
def test_dry_run_changes_nothing_and_logs_would_delete(root, tmp_path):
    make(root / 'old' / 'f.txt')
    age(root / 'old', 10)
    code, log = run_sweep(root, tmp_path, apply=False)
    assert code == 0
    assert (root / 'old').exists()
    rows = [r for r in log if r[2] == 'would-delete']
    assert len(rows) == 1 and rows[0][1] == 'dry-run' and rows[0][3] == str(root / 'old')
    assert rows[0][4] == '10.0' and rows[0][5] == '1'


@pytest.mark.req('DEV-TMP')
def test_apply_deletes_and_log_matches_filesystem(root, tmp_path):
    make(root / 'a' / 'f.txt')
    make(root / 'b' / 'f.txt')
    make(root / 'c' / 'f.txt')
    age(root / 'a', 10)
    age(root / 'b', 10)
    age(root / 'c', 1)
    code, log = run_sweep(root, tmp_path, apply=True)
    assert code == 0
    assert not (root / 'a').exists() and not (root / 'b').exists()
    assert (root / 'c').exists()
    deleted = [r for r in log if r[2] == 'delete']
    assert {r[3] for r in deleted} == {str(root / 'a'), str(root / 'b')}
    assert all(r[1] == 'apply' and r[6] == 'ok' and not Path(r[3]).exists() for r in deleted)


@pytest.mark.req('DEV-TMP')
def test_blocker_stops_apply(root, tmp_path):
    make(root / 'old' / 'f.txt')
    age(root / 'old', 10)
    (root / 'editor-bench').mkdir()
    code, log = run_sweep(root, tmp_path, apply=True)
    assert code == 2
    assert (root / 'old').exists()
    assert any(r[2] == 'blocked' and r[3] == str(root / 'editor-bench') for r in log)
    assert not any(r[2] == 'delete' for r in log)


@pytest.mark.req('DEV-TMP')
def test_blocker_dry_run_still_reports(root, tmp_path):
    make(root / 'old' / 'f.txt')
    age(root / 'old', 10)
    (root / 'editor-bench').mkdir()
    code, log = run_sweep(root, tmp_path, apply=False)
    assert code == 2
    assert any(r[2] == 'blocked' for r in log) and any(r[2] == 'would-delete' for r in log)


@pytest.mark.req('DEV-TMP')
@windows_only
def test_failed_delete_returns_1_and_logs_error(root, tmp_path):
    f = make(root / 'lk' / 'f.txt')
    age(root / 'lk', 10)
    handle = open(f, 'rb')
    try:
        code, log = run_sweep(root, tmp_path, apply=True)
    finally:
        handle.close()
    assert code == 1
    assert any(r[2] == 'delete' and r[6].startswith('error') for r in log)


@pytest.mark.req('DEV-TMP')
def test_skip_worktree_is_logged(root, tmp_path):
    make(root / 'wt' / '.git')
    age(root / 'wt', 10)
    code, log = run_sweep(root, tmp_path, apply=True)
    assert code == 0
    assert (root / 'wt').exists()
    assert any(r[2] == 'skip-worktree' and r[3] == str(root / 'wt') for r in log)


@pytest.mark.req('DEV-TMP')
def test_worktree_report_lists_orphans_and_missing(tmp_path):
    repo = tmp_path / 'repo'
    base = repo / '.claude' / 'worktrees'
    (base / 'a').mkdir(parents=True)
    (base / 'b').mkdir()
    out = sweep.worktree_report(repo, {base / 'a', base / 'c'})
    assert out == [f'orphan dir: {base / "b"}', f'missing dir: {base / "c"}']


@pytest.mark.req('DEV-TMP')
def test_install_task_prints_command_only(monkeypatch, capsys):
    def boom(*a, **k):
        raise AssertionError('subprocess must not be called')

    monkeypatch.setattr(subprocess, 'run', boom)
    assert sweep.main(['--install-task']) == 0
    out = capsys.readouterr().out
    assert 'schtasks /Create /SC DAILY /TN ObscuraSweepTmp' in out
    assert '/ST 12:00' in out and '--apply' in out
    assert 'cmd.exe' in out


@pytest.mark.req('DEV-TMP')
def test_main_refuses_drive_root(tmp_path):
    victim = make(tmp_path / 'v.txt')
    code = sweep.main(['--root', tmp_path.anchor])
    assert code != 0
    assert victim.exists()


@pytest.mark.req('DEV-TMP')
def test_main_rejects_bad_days(root):
    with pytest.raises(SystemExit):
        sweep.main(['--root', str(root), '--days', '0'])


@pytest.mark.req('DEV-TMP')
def test_unwritable_log_deletes_nothing(root, tmp_path):
    make(root / 'old' / 'f.txt')
    age(root / 'old', 10)
    log_dir = tmp_path / 'logs'
    log_dir.mkdir()
    stamp = time.strftime('%Y-%m', time.gmtime(NOW))
    log_file = log_dir / f'sweep-{stamp}.log'
    log_file.write_text('')
    os.chmod(log_file, stat.S_IREAD)
    try:
        code = sweep.run(root, apply=True, days=7, now=NOW, registered=set(),
                         log_dir=log_dir, report=[])
    finally:
        os.chmod(log_file, stat.S_IWRITE)
    assert code == 1
    assert (root / 'old').exists()


@pytest.mark.req('DEV-TMP')
def test_apply_refuses_foreign_root(tmp_path):
    make(tmp_path / 'old' / 'f.txt')
    age(tmp_path / 'old', 10)
    assert sweep.main(['--apply', '--root', str(tmp_path)]) == 3
    assert (tmp_path / 'old').exists()


@pytest.mark.req('DEV-TMP')
def test_log_write_failure_after_init_does_not_crash(root, tmp_path, monkeypatch, capsys):
    make(root / 'a' / 'f.txt')
    make(root / 'b' / 'f.txt')
    age(root / 'a', 10)
    age(root / 'b', 10)
    real_open = open
    log_dir = tmp_path / 'logs'

    def fake_open(file, mode='r', *args, **kwargs):
        if str(file).startswith(str(log_dir)) and 'a' in mode and fake_open.armed:
            raise OSError('disk full')
        return real_open(file, mode, *args, **kwargs)

    fake_open.armed = False
    monkeypatch.setattr('builtins.open', fake_open)
    orig_init = sweep._Log.__init__

    def init(self, *a, **k):
        orig_init(self, *a, **k)
        fake_open.armed = True

    monkeypatch.setattr(sweep._Log, '__init__', init)
    code = sweep.run(root, apply=True, days=7, now=NOW, registered=set(), log_dir=log_dir, report=[])
    assert code == 1
    assert not (root / 'a').exists() and not (root / 'b').exists()
    assert capsys.readouterr().err.count('disk full') == 1


@pytest.mark.req('DEV-TMP')
def test_registered_worktree_named_like_container_is_not_split(root):
    make(root / 'scratch' / 'src' / 'a.py')
    age(root / 'scratch', 10)
    p = plan(root, registered={(root / 'scratch').resolve()})
    assert p.delete == []
    assert p.skipped == [(root / 'scratch', 'worktree')]


@pytest.mark.req('DEV-TMP')
def test_container_with_git_file_is_not_split(root):
    make(root / 'shots' / '.git')
    make(root / 'shots' / 'src' / 'a.py')
    age(root / 'shots', 10)
    p = plan(root)
    assert p.delete == []
    assert p.skipped == [(root / 'shots', 'worktree')]


@pytest.mark.req('DEV-TMP')
def test_delete_unit_refuses_root_container_and_service(root):
    for name in ('scratch', 'pt', '_sweep'):
        make(root / name / 'f.txt')
    assert sweep.delete_unit(root, root)
    assert sweep.delete_unit(root / 'scratch', root)
    assert sweep.delete_unit(root / 'pt', root)
    assert sweep.delete_unit(root / '_sweep', root)
    assert (root / 'scratch' / 'f.txt').exists() and (root / '_sweep' / 'f.txt').exists()


@pytest.mark.req('DEV-TMP')
def test_unit_that_became_fresh_is_not_deleted(root, tmp_path, monkeypatch):
    make(root / 'old' / 'f.txt')
    age(root / 'old', 10)
    real = sweep.newest_mtime
    calls = []

    def fake(path):
        if path != root / 'old':
            return real(path)  # рекурсія по вмісту
        calls.append(path)
        return real(path) if len(calls) == 1 else NOW

    monkeypatch.setattr(sweep, 'newest_mtime', fake)
    code, log = run_sweep(root, tmp_path, apply=True)
    assert code == 0
    assert (root / 'old').exists()
    assert any(r[2] == 'skip-fresh' for r in log) and not any(r[2] == 'delete' for r in log)


@pytest.mark.req('DEV-TMP')
def test_pytest_of_dir_with_git_is_one_unit(root):
    base = root / 'pt' / 'pytest-of-x'
    make(base / '.git')
    make(base / 'src' / 'a.py')
    age(root / 'pt', 10)
    p = plan(root)
    assert p.delete == []
    assert p.skipped == [(base, 'worktree')]


@pytest.mark.req('DEV-TMP')
def test_failed_git_discovery_gives_no_orphan_rows(tmp_path):
    repo = tmp_path / 'repo'
    (repo / '.claude' / 'worktrees' / 'a').mkdir(parents=True)
    out = sweep.worktree_report(repo, None)
    assert len(out) == 1 and 'orphan dir' not in out[0]
    assert 'git' in out[0]


@pytest.mark.req('DEV-TMP')
def test_registered_worktrees_returns_none_on_git_failure(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise OSError('no git')
    monkeypatch.setattr(sweep.subprocess, 'run', boom)
    report = []
    assert sweep.registered_worktrees(tmp_path, report) is None
    assert report and 'git worktree list' in report[0]


@pytest.mark.req('DEV-TMP')
def test_failed_git_discovery_blocks_apply(root, tmp_path):
    make(root / 'old' / 'f.txt')
    age(root / 'old', 10)
    log_dir = tmp_path / 'log'
    code = sweep.run(root, apply=True, days=7, now=NOW, registered=None, log_dir=log_dir, report=[])
    assert code == 2
    assert (root / 'old').exists()
    assert any(r[2] == 'blocked' for r in read_log(log_dir))


@pytest.mark.req('DEV-TMP')
def test_unreadable_container_is_skipped_with_error(root, monkeypatch):
    make(root / 'scratch' / 'f.txt')
    age(root / 'scratch', 10)
    real = sweep._children

    def picky(path):
        if Path(path).name == 'scratch':
            raise PermissionError('denied')
        return real(path)
    monkeypatch.setattr(sweep, '_children', picky)
    p = plan(root)
    assert p.delete == []
    assert len(p.skipped) == 1 and p.skipped[0][0] == root / 'scratch'
    assert p.skipped[0][1].startswith('error')
