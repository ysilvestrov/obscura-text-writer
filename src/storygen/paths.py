"""Resolve a path to its real form, the same whatever transient OS errors realpath meets (#504, RUNTIME-001).

On Windows, realpath gets the final path with the extended-length prefix (\\\\?\\, \\\\?\\UNC\\) and drops it only
after a second check: does the plain spelling name the same file? When that check meets a transient OS error, the
prefix stays, and the path no longer compares equal to, or lies under, the same path in plain form. The prefix is
never dropped by hand: realpath also keeps it when the plain spelling truly names another path (\\\\?\\C:\\data. is
not C:\\data). Resolution is repeated instead: a transient error passes, a true difference stays.

Every .resolve() and os.path.realpath in storygen goes through this module (tests/test_paths_scanner.py).
"""
import os
import time
from pathlib import Path

_EXTENDED = '\\\\?\\'
_PAUSES = (0.01, 0.05)


def _extended(path: str) -> bool:
    return path.replace('/', '\\').startswith(_EXTENDED)


def _retried(resolve, given: str):
    result = resolve()
    if _extended(given):
        return result
    for pause in _PAUSES:
        if not _extended(str(result)):
            return result
        time.sleep(pause)
        result = resolve()
    return result


def real(path: str) -> str:
    """os.path.realpath; a \\\\?\\ prefix that realpath added is retried away, one the caller gave stays."""
    return _retried(lambda: os.path.realpath(path), os.fspath(path))


def resolved(path) -> Path:
    """Path.resolve; a \\\\?\\ prefix that realpath added is retried away, one the caller gave stays."""
    path = Path(path)
    return _retried(path.resolve, str(path))
