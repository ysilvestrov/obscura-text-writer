import os
from pathlib import Path

import pytest

import importlib.util

_spec = importlib.util.spec_from_file_location('obscura_root_conftest', Path(__file__).with_name('conftest.py'))
_root_conftest = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_root_conftest)
_short_temproot = _root_conftest._short_temproot


@pytest.mark.req('DOCS-STATUS')
def test_basetemp_is_short_and_outside_checkout(tmp_path_factory):
    base = tmp_path_factory.getbasetemp().resolve()
    repo = Path(__file__).resolve().parents[1]
    assert not base.is_relative_to(repo)
    if os.name == 'nt' and os.environ.get('PYTEST_DEBUG_TEMPROOT') == r'C:\tmp\pt':
        assert base.is_relative_to(Path(r'C:\tmp\pt'))
        assert len(str(base)) <= 60   # тести додають до 173 символів; межа 259


@pytest.mark.req('PUB-001')
def test_pyproject_does_not_pin_basetemp():
    text = (Path(__file__).resolve().parents[1] / 'pyproject.toml').read_text(encoding='utf-8')
    assert '--basetemp' not in text


@pytest.mark.req('DOCS-STATUS')
def test_explicit_temproot_is_not_overridden():
    calls = []
    assert _short_temproot({'PYTEST_DEBUG_TEMPROOT': r'X:\a'}, True, calls.append) is None
    assert calls == []


@pytest.mark.req('DOCS-STATUS')
def test_unwritable_short_root_falls_back():
    def mkdir(path):
        raise OSError('read-only')
    assert _short_temproot({}, True, mkdir) is None


@pytest.mark.req('DOCS-STATUS')
def test_short_root_on_windows():
    calls = []
    assert _short_temproot({}, True, calls.append) == r'C:\tmp\pt'
    assert [str(c) for c in calls] == [r'C:\tmp\pt']
    assert _short_temproot({}, False, calls.append) is None
    assert len(calls) == 1
