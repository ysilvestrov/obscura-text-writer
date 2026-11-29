"""Тести scripts/bench_paths.py: корінь стендів поза зоною прибирання C:/tmp."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import bench_paths  # noqa: E402


@pytest.mark.req('DEV-TMP')
def test_default_root_is_work_bench(monkeypatch):
    monkeypatch.delenv(bench_paths.ENV, raising=False)
    assert bench_paths.bench_root() == Path(r'C:\work\bench')
    assert bench_paths.bench_dir('editor-bench') == Path(r'C:\work\bench\editor-bench')


@pytest.mark.req('DEV-TMP')
def test_env_overrides_root(monkeypatch):
    target = Path('C:/work/bench-test-not-created')
    monkeypatch.setenv(bench_paths.ENV, str(target))
    assert bench_paths.bench_root() == target
    assert not target.exists()


@pytest.mark.req('DEV-TMP')
@pytest.mark.parametrize('value', [r'C:\tmp', r'C:\tmp\bench', r'C:\TMP\Bench'])
def test_root_inside_tmp_is_refused(monkeypatch, value):
    monkeypatch.setenv(bench_paths.ENV, value)
    with pytest.raises(ValueError):
        bench_paths.bench_root()


@pytest.mark.req('DEV-TMP')
def test_stands_use_bench_root(monkeypatch):
    monkeypatch.delenv(bench_paths.ENV, raising=False)
    from continuity_bench import corpus
    from editor_bench import stand
    assert corpus.ROOT == bench_paths.bench_dir('continuity-bench')
    assert stand.ROOT == bench_paths.bench_dir('editor-bench')
