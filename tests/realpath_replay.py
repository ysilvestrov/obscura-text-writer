"""Replays of Windows realpath's prefix check (#504): the _getfinalpathname call right after a successful one.

ntpath.realpath gets the final path (always \\\\?\\-prefixed), then checks with a second _getfinalpathname whether
the path without the prefix names the same file. Only that second call is replaced here; every other call is real.
"""
import ntpath
import sys

import pytest

windows_only = pytest.mark.skipif(sys.platform != 'win32', reason='ntpath.realpath і префікс \\\\?\\ є лише на Windows')

ELSEWHERE = '\\\\?\\Z:\\elsewhere'


def _replace_check(monkeypatch, check):
    """Route realpath's prefix check through check(path, real, number); returns the list of checked paths."""
    real = ntpath._getfinalpathname
    checked = []
    state = {'after_success': False}

    def replay(path):
        if state['after_success']:
            state['after_success'] = False
            checked.append(path)
            return check(path, real, len(checked))
        result = real(path)
        # realpath checks only a prefix it added itself, never one the caller gave.
        state['after_success'] = not path.startswith('\\\\?\\')
        return result

    monkeypatch.setattr(ntpath, '_getfinalpathname', replay)
    return checked


def transient_once(monkeypatch, winerror=1450, at=1):
    """Prefix check number `at` meets a transient OS error; every other check is real."""
    def check(path, real, number):
        if number == at:
            raise OSError(0, 'тимчасова помилка', None, winerror)
        return real(path)
    return _replace_check(monkeypatch, check)


def transient_always(monkeypatch, winerror=1450):
    """Every prefix check meets the OS error: the error outlasts the retries."""
    def check(path, real, number):
        raise OSError(0, 'тимчасова помилка', None, winerror)
    return _replace_check(monkeypatch, check)


def differs_always(monkeypatch):
    """Every prefix check finds another file: the plain spelling truly names a different path."""
    def check(path, real, number):
        return ELSEWHERE
    return _replace_check(monkeypatch, check)
