"""FileStore paths: checked after resolution against the data dir (A2), whatever realpath's own checks meet (#504)."""
from pathlib import Path

import pytest

from storygen.domain import StorageCorruption
from storygen.storage.files import FileStore
from tests.realpath_replay import transient_once, windows_only


@windows_only
@pytest.mark.parametrize('winerror', [5, 32, 1450])
def test_transient_error_in_realpath_keeps_a_stored_file_inside(tmp_path, monkeypatch, winerror):
    store = FileStore(tmp_path)
    store.write('stories/s/versions/v.txt', b'x')
    transient_once(monkeypatch, winerror)
    assert str(store.resolve('stories/s/versions/v.txt')) == str(tmp_path.resolve() / 'stories' / 's' / 'versions' / 'v.txt')


@windows_only
def test_transient_error_in_realpath_leaves_the_root_plain(tmp_path, monkeypatch):
    transient_once(monkeypatch)
    assert str(FileStore(tmp_path).root) == str(tmp_path)


@windows_only
def test_root_given_with_the_extended_prefix_keeps_it(tmp_path):
    """A prefix the caller gave stays: without it \\\\?\\C:\\data. would become another directory, C:\\data."""
    given = '\\\\?\\' + str(tmp_path)
    store = FileStore(Path(given))
    assert (str(store.root), str(store.resolve('v.txt'))) == (given, given + '\\v.txt')


def test_path_outside_the_store_is_still_rejected(tmp_path):
    store = FileStore(tmp_path / 'store')
    with pytest.raises(StorageCorruption, match='Шлях поза сховищем'):
        store.resolve('../outside.txt')
