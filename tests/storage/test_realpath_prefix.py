"""Storage checks give the same verdict when realpath's prefix check meets a transient OS error (#504, RUNTIME-001-S03).

Two-sided sites are replayed with the error on each side: `at` is the number of the realpath prefix check that fails.
"""
import sqlite3
from contextlib import closing

import pytest

from storygen import paths
from storygen.storage import database
from storygen.storage.backup import new_destination
from storygen.storage.integrity import contained_path, readonly_database
from storygen.storage.repository import Repository
from tests.realpath_replay import transient_once, windows_only


@windows_only
@pytest.mark.parametrize('at', [1, 2], ids=['file', 'root'])
def test_a_stored_file_stays_inside_the_directory(tmp_path, monkeypatch, at):
    (tmp_path / 'a.txt').write_text('x')
    transient_once(monkeypatch, at=at)
    assert str(contained_path(tmp_path, 'a.txt')) == str(tmp_path / 'a.txt')


@windows_only
@pytest.mark.parametrize('at', [1, 2], ids=['source', 'destination'])
def test_a_backup_nested_in_its_source_is_still_refused(tmp_path, monkeypatch, at):
    (tmp_path / 'data').mkdir()
    transient_once(monkeypatch, at=at)
    with pytest.raises(ValueError, match='Source and destination must not be nested'):
        new_destination(paths.resolved(tmp_path / 'data'), tmp_path / 'data' / 'backup')


@windows_only
def test_one_database_file_keeps_one_generation(tmp_path, monkeypatch):
    plain = database._generation_of(tmp_path / 'storygen.sqlite3')
    transient_once(monkeypatch)
    assert database._generation_of(tmp_path / 'storygen.sqlite3') is plain


@windows_only
def test_a_read_only_database_opens(tmp_path, monkeypatch):
    with closing(sqlite3.connect(tmp_path / 'x.sqlite3')) as db:
        db.execute('create table t(a)')
        db.execute('insert into t values (7)')
        db.commit()
    transient_once(monkeypatch)
    with closing(readonly_database(tmp_path / 'x.sqlite3')) as db:
        assert db.execute('select a from t').fetchall() == [(7,)]


@windows_only
def test_the_repository_root_and_its_file_store_stay_plain(tmp_path, monkeypatch):
    transient_once(monkeypatch)
    repository = Repository(tmp_path)
    assert (str(repository.root), str(repository.files.root)) == (str(tmp_path), str(tmp_path))
