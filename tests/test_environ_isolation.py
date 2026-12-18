"""A test that writes os.environ directly must not leak into the next one (parallel-tests spec, key decision 4)."""
import shutil
from pathlib import Path

import pytest

pytest_plugins=['pytester']

INNER='''
import os


def test_a():
    os.environ['DETENT_ENV_PROBE']='leak'
    del os.environ['DETENT_ENV_KEEP']


def test_b():
    assert 'DETENT_ENV_PROBE' not in os.environ and os.environ['DETENT_ENV_KEEP']=='kept'
'''


@pytest.mark.req('DOCS-STATUS')
def test_environment_written_by_a_test_is_restored(pytester,monkeypatch):
    shutil.copy(Path(__file__).with_name('conftest.py'),pytester.path/'conftest.py')
    pytester.makepyfile(test_inner=INNER)
    monkeypatch.setenv('DETENT_ENV_KEEP','kept')
    result=pytester.runpytest_inprocess('-p','no:cacheprovider')
    result.assert_outcomes(passed=2)
