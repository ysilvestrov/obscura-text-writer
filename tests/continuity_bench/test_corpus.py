import json

import pytest

from continuity_bench.corpus import Book, fetch, load_manifest, split_scenes, strip_gutenberg


def test_strip_gutenberg_removes_licence():
    raw = 'Header\n*** START OF THE PROJECT GUTENBERG EBOOK X ***\nChapter I\nText.\n*** END OF THE PROJECT GUTENBERG EBOOK X ***\nLicence'
    assert strip_gutenberg(raw).strip() == 'Chapter I\nText.'


def test_fetch_rejects_hash_mismatch(tmp_path):
    (tmp_path / 'texts').mkdir()
    (tmp_path / 'texts' / 'b1.txt').write_bytes(b'abc')
    with pytest.raises(ValueError, match='sha256'):
        fetch(Book('s', 'b1', 'T', 'http://x', '0' * 64, 1), root=tmp_path)


def test_fetch_uses_cache_and_strips(tmp_path):
    import hashlib
    raw = b'H\n*** START OF THE PROJECT GUTENBERG EBOOK X ***\nBody\n*** END OF THE PROJECT GUTENBERG EBOOK X ***\nL'
    (tmp_path / 'texts').mkdir()
    (tmp_path / 'texts' / 'b1.txt').write_bytes(raw)
    book = Book('s', 'b1', 'T', 'http://invalid.invalid', hashlib.sha256(raw).hexdigest(), 1)
    assert fetch(book, root=tmp_path).strip() == 'Body'


def test_split_scenes_ids_and_no_licence():
    text = 'CHAPTER I\n\n' + 'Word ' * 300 + '\n\nCHAPTER II\n\n' + 'Word ' * 300
    scenes = split_scenes('b1', text)
    assert [s.id for s in scenes] == ['b1-001', 'b1-002']
    assert [s.title for s in scenes] == ['CHAPTER I', 'CHAPTER II']
    assert all('GUTENBERG' not in s.text for s in scenes)
    assert scenes[0].words == 300


def test_load_manifest_orders_books(tmp_path):
    path = tmp_path / 'm.json'
    path.write_text(json.dumps({'series': {'S': [
        {'key': 'b2', 'title': 'Two', 'url': 'u2', 'sha256': 'h2', 'order': 2},
        {'key': 'b1', 'title': 'One', 'url': 'u1', 'sha256': 'h1', 'order': 1}]}}), encoding='utf-8')
    assert [b.key for b in load_manifest(path)['S']] == ['b1', 'b2']
    assert load_manifest(path)['S'][0].series == 'S'
