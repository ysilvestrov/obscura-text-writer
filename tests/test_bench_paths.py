"""Тести scripts/bench_paths.py: корінь стендів поза зоною прибирання C:/tmp."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import bench_paths  # noqa: E402
from tests.realpath_replay import transient_once  # noqa: E402

WINDOWS_ONLY = pytest.mark.skipif(sys.platform != 'win32', reason='значення з диском C: лише для Windows')


@pytest.mark.req('DEV-TMP')
def test_default_root_is_absolute():
    assert bench_paths.DEFAULT_ROOT.is_absolute()


@pytest.mark.req('DEV-TMP')
@WINDOWS_ONLY
def test_default_root_is_work_bench(monkeypatch):
    monkeypatch.delenv(bench_paths.ENV, raising=False)
    assert bench_paths.bench_root() == Path(r'C:\work\bench')
    assert bench_paths.bench_dir('editor-bench') == Path(r'C:\work\bench\editor-bench')


@pytest.mark.req('DEV-TMP')
@WINDOWS_ONLY
def test_env_overrides_root(monkeypatch):
    target = Path('C:/work/bench-test-not-created')
    monkeypatch.setenv(bench_paths.ENV, str(target))
    assert bench_paths.bench_root() == target
    assert not target.exists()


@pytest.mark.req('DEV-TMP')
@WINDOWS_ONLY
@pytest.mark.parametrize('value', [r'C:\tmp', r'C:\tmp\bench', r'C:\TMP\Bench'])
def test_root_inside_tmp_is_refused(monkeypatch, value):
    monkeypatch.setenv(bench_paths.ENV, value)
    with pytest.raises(ValueError):
        bench_paths.bench_root()


@pytest.mark.req('DEV-TMP')
@WINDOWS_ONLY
@pytest.mark.parametrize('failed_check', [1, 2], ids=['root', 'tmp'])
def test_root_inside_tmp_is_refused_after_a_transient_realpath_error(tmp_path, monkeypatch, failed_check):
    """#510: realpath leaves the \\\\?\\ prefix when its second check fails once; the root then looked like it lay outside TMP."""
    tmp = Path(bench_paths.os.path.realpath(tmp_path))
    root = tmp / 'bench'
    root.mkdir()
    monkeypatch.setattr(bench_paths, 'TMP', tmp)
    monkeypatch.setenv(bench_paths.ENV, str(root))
    transient_once(monkeypatch, at=failed_check)
    with pytest.raises(ValueError, match='Корінь стендів не може лежати'):
        bench_paths.bench_root()


@pytest.mark.req('DEV-TMP')
def test_stands_use_bench_root():
    from continuity_bench import corpus
    from editor_bench import stand
    assert corpus.ROOT == bench_paths.bench_dir('continuity-bench')
    assert stand.ROOT == bench_paths.bench_dir('editor-bench')


@pytest.fixture
def legacy_env(tmp_path, monkeypatch):
    """Старий корінь tmp_path/old, новий tmp_path/bench; захист увімкнено незалежно від платформи."""
    monkeypatch.setattr(bench_paths, 'IS_WINDOWS', True)
    monkeypatch.setattr(bench_paths, 'TMP', tmp_path / 'old')
    monkeypatch.setenv(bench_paths.ENV, str(tmp_path / 'bench'))
    return tmp_path


@pytest.mark.req('DEV-TMP')
def test_legacy_guard_refuses_when_old_exists_and_new_missing(legacy_env):
    (legacy_env / 'old' / 'editor-bench').mkdir(parents=True)
    with pytest.raises(ValueError, match='Move-Item'):
        bench_paths.legacy_guard('editor-bench')


@pytest.mark.req('DEV-TMP')
def test_legacy_guard_passes_when_new_exists_or_no_legacy(legacy_env):
    bench_paths.legacy_guard('editor-bench')  # немає старої теки
    (legacy_env / 'old' / 'editor-bench').mkdir(parents=True)
    (legacy_env / 'bench' / 'editor-bench').mkdir(parents=True)
    bench_paths.legacy_guard('editor-bench')  # нова тека вже є


@pytest.mark.req('DEV-TMP')
def test_legacy_guard_ignores_patched_root(legacy_env):
    (legacy_env / 'old' / 'editor-bench').mkdir(parents=True)
    bench_paths.legacy_guard('editor-bench', legacy_env / 'elsewhere')


@pytest.mark.req('DEV-TMP')
def test_stand_entry_points_call_the_guard(legacy_env, monkeypatch):
    from continuity_bench import run as cb_run
    from editor_bench import run as eb_run
    from editor_bench import stand
    (legacy_env / 'old' / 'continuity-bench').mkdir(parents=True)
    (legacy_env / 'old' / 'editor-bench').mkdir(parents=True)
    monkeypatch.setattr(cb_run, 'ROOT', bench_paths.bench_dir('continuity-bench'))
    monkeypatch.setattr(stand, 'ROOT', bench_paths.bench_dir('editor-bench'))
    with pytest.raises(ValueError, match='Move-Item'):
        cb_run.main(['--plan'])
    with pytest.raises(ValueError, match='Move-Item'):
        eb_run.main(['--plan'])
