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


def test_strip_gutenberg_requires_start_marker():
    with pytest.raises(ValueError, match='START'):
        strip_gutenberg('Chapter I\nText.\n*** END OF THE PROJECT GUTENBERG EBOOK X ***\nLicence')


def test_strip_gutenberg_requires_end_marker():
    with pytest.raises(ValueError, match='END'):
        strip_gutenberg('H\n*** START OF THE PROJECT GUTENBERG EBOOK X ***\nChapter I\nText.')


def test_fetch_downloads_via_part_file_and_renames(tmp_path, monkeypatch):
    import hashlib
    import io
    from continuity_bench import corpus
    raw = b'H\n*** START OF THE PROJECT GUTENBERG EBOOK X ***\nBody\n*** END OF THE PROJECT GUTENBERG EBOOK X ***\nL'
    seen = {}

    def fake_urlopen(url, timeout=0):
        seen['part_exists_during'] = None
        return io.BytesIO(raw)
    monkeypatch.setattr(corpus.urllib.request, 'urlopen', fake_urlopen)
    book = Book('s', 'b1', 'T', 'http://x', hashlib.sha256(raw).hexdigest(), 1)
    assert fetch(book, root=tmp_path).strip() == 'Body'
    assert (tmp_path / 'texts' / 'b1.txt').read_bytes() == raw
    assert not (tmp_path / 'texts' / 'b1.txt.part').exists()


def test_fetch_interrupted_download_leaves_no_cached_file(tmp_path, monkeypatch):
    from continuity_bench import corpus

    class Broken:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, *a):
            raise OSError('connection reset')
    monkeypatch.setattr(corpus.urllib.request, 'urlopen', lambda url, timeout=0: Broken())
    with pytest.raises(OSError):
        fetch(Book('s', 'b1', 'T', 'http://x', '0' * 64, 1), root=tmp_path)
    assert not (tmp_path / 'texts' / 'b1.txt').exists()


def test_gutenberg_wrapped_text_end_to_end_has_no_licence():
    raw = ('The Project Gutenberg eBook of Test\n\nThis eBook is for the use of anyone anywhere.\n\n'
           '*** START OF THE PROJECT GUTENBERG EBOOK TEST ***\n\n'
           'CHAPTER I\n\n' + 'Alpha ' * 300 + '\n\nCHAPTER II\n\n' + 'Beta ' * 300 +
           '\n\n*** END OF THE PROJECT GUTENBERG EBOOK TEST ***\n\nStart: full Project Gutenberg License terms.\n')
    scenes = split_scenes('b1', strip_gutenberg(raw))
    assert [s.id for s in scenes] == ['b1-001', 'b1-002']
    assert scenes[0].title == 'CHAPTER I'
    assert all('gutenberg' not in s.text.lower() and 'licen' not in s.text.lower() for s in scenes)


def test_download_falls_back_to_pglaf_mirrors(monkeypatch):
    import io
    import urllib.error
    from continuity_bench import corpus
    calls = []

    def fake(url, timeout=0):
        calls.append(url)
        if 'pglaf.org' not in url or 'aleph' in url:
            raise urllib.error.URLError('down')
        return io.BytesIO(b'data')
    monkeypatch.setattr(corpus.urllib.request, 'urlopen', fake)
    assert corpus.download('https://www.gutenberg.org/cache/epub/45/pg45.txt') == b'data'
    assert calls == ['https://www.gutenberg.org/cache/epub/45/pg45.txt',
                     'https://gutenberg.pglaf.org/cache/epub/45/pg45.txt']


def test_download_raises_when_all_hosts_fail_and_skips_mirrors_for_foreign_urls(monkeypatch):
    import urllib.error
    from continuity_bench import corpus
    calls = []

    def fake(url, timeout=0):
        calls.append(url)
        raise urllib.error.URLError('down')
    monkeypatch.setattr(corpus.urllib.request, 'urlopen', fake)
    with pytest.raises(urllib.error.URLError):
        corpus.download('https://www.gutenberg.org/cache/epub/45/pg45.txt')
    assert len(calls) == 3
    calls.clear()
    with pytest.raises(urllib.error.URLError):
        corpus.download('https://example.com/a.txt')
    assert calls == ['https://example.com/a.txt']
