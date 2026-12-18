"""storygen.paths: a path resolved by realpath has one form, whatever realpath's own prefix check meets (#504)."""
import os
from pathlib import Path

import pytest

from storygen import paths
from tests.realpath_replay import differs_always, transient_always, transient_once, windows_only


@pytest.fixture
def no_pause(monkeypatch):
    pauses = []
    monkeypatch.setattr(paths.time, 'sleep', pauses.append)
    return pauses


@windows_only
@pytest.mark.parametrize('winerror', [5, 32, 1450, 8])
def test_a_transient_error_leaves_an_existing_path_plain(tmp_path, monkeypatch, no_pause, winerror):
    (tmp_path / 'a.txt').write_text('x')
    checked = transient_once(monkeypatch, winerror)
    assert (str(paths.resolved(tmp_path / 'a.txt')), len(checked), no_pause) == (str(tmp_path / 'a.txt'), 2, [0.01])


@windows_only
def test_a_transient_error_leaves_a_missing_path_plain(tmp_path, monkeypatch, no_pause):
    transient_once(monkeypatch)
    assert str(paths.resolved(tmp_path / 'missing' / 'b.txt')) == str(tmp_path / 'missing' / 'b.txt')


@windows_only
def test_real_retries_like_resolved(tmp_path, monkeypatch, no_pause):
    transient_once(monkeypatch)
    assert paths.real(str(tmp_path)) == str(tmp_path)


@windows_only
def test_an_error_that_outlasts_the_retries_keeps_realpaths_prefix(tmp_path, monkeypatch, no_pause):
    checked = transient_always(monkeypatch)
    assert (str(paths.resolved(tmp_path)), len(checked), no_pause) == ('\\\\?\\' + str(tmp_path), 3, [0.01, 0.05])


@windows_only
def test_a_true_difference_keeps_realpaths_prefix(tmp_path, monkeypatch, no_pause):
    """\\\\?\\C:\\data. and C:\\data are different directories: dropping the prefix would redirect the path."""
    checked = differs_always(monkeypatch)
    assert (str(paths.resolved(tmp_path)), len(checked)) == ('\\\\?\\' + str(tmp_path), 3)


@windows_only
def test_a_prefix_the_caller_gave_stays_without_retry(tmp_path, monkeypatch, no_pause):
    given = '\\\\?\\' + str(tmp_path)
    checked = transient_always(monkeypatch)
    assert (str(paths.resolved(Path(given))), paths.real(given), checked, no_pause) == (given, given, [], [])


def test_a_unc_result_is_retried_until_realpath_gives_the_plain_unc_form(monkeypatch, no_pause):
    results = iter(['\\\\?\\UNC\\srv\\share\\x', '\\\\srv\\share\\x'])
    monkeypatch.setattr(paths.os.path, 'realpath', lambda path: next(results))
    assert (paths.real('\\\\srv\\share\\x'), no_pause) == ('\\\\srv\\share\\x', [0.01])


def test_a_plain_result_needs_no_retry(tmp_path, monkeypatch, no_pause):
    calls = []
    real = os.path.realpath
    monkeypatch.setattr(paths.os.path, 'realpath', lambda path, **kw: calls.append(path) or real(path, **kw))
    assert (paths.real(str(tmp_path)), len(calls), no_pause) == (os.path.realpath(str(tmp_path)), 1, [])


def test_a_relative_path_resolves_against_the_working_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert paths.resolved(Path('x') / '..' / 'y') == tmp_path.resolve() / 'y'
