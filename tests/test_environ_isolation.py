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


def test_environment_written_by_a_test_is_restored(pytester,monkeypatch):
    shutil.copy(Path(__file__).with_name('conftest.py'),pytester.path/'conftest.py')
    pytester.makepyfile(test_inner=INNER)
    monkeypatch.setenv('DETENT_ENV_KEEP','kept')
    result=pytester.runpytest_inprocess('-p','no:cacheprovider')
    result.assert_outcomes(passed=2)


GC_INNER='''
import gc

import pytest


@pytest.mark.serial
def test_serial_sees_frozen_heap():
    assert gc.get_freeze_count() > 0


def test_other_tests_see_no_frozen_heap():
    assert gc.get_freeze_count() == 0
'''


def test_serial_tests_run_with_the_collected_heap_frozen(pytester):
    """Wall-clock budgets measure the code, not GC scans over every object pytest collected (spec, probe 6)."""
    shutil.copy(Path(__file__).with_name('conftest.py'),pytester.path/'conftest.py')
    pytester.makepyfile(test_inner=GC_INNER)
    result=pytester.runpytest_inprocess('-p','no:cacheprovider')
    result.assert_outcomes(passed=2)
