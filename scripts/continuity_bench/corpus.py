"""Corpus of the continuity research stand: Project Gutenberg books, fetched once, split into scenes by the product."""
import hashlib
import json
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from storygen.publication.manuscript_read import read_manuscript
from storygen.publication.manuscript_structure import ParseSettings, detect, words

ROOT = Path(r'C:\tmp\continuity-bench')
MIRRORS = ('https://gutenberg.pglaf.org', 'https://aleph.pglaf.org')
_START = '*** START OF'
_END = '*** END OF'


@dataclass(frozen=True)
class Book:
    series: str
    key: str
    title: str
    url: str
    sha256: str
    order: int


@dataclass(frozen=True)
class Scene:
    book: str
    index: int
    id: str
    title: str
    text: str
    words: int


def load_manifest(path: Path) -> dict[str, list[Book]]:
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    return {series: sorted((Book(series, **item) for item in items), key=lambda b: b.order)
            for series, items in data['series'].items()}


def strip_gutenberg(text: str) -> str:
    """Drops the Gutenberg header (through the START line) and the licence (from the END line).

    Both markers are mandatory: without them licence text could reach the first or last scene.
    """
    start = text.find(_START)
    if start == -1:
        raise ValueError(f'Gutenberg marker {_START!r} not found')
    newline = text.find('\n', start)
    text = text[newline + 1:] if newline != -1 else ''
    end = text.find(_END)
    if end == -1:
        raise ValueError(f'Gutenberg marker {_END!r} not found')
    return text[:end]


def download(url: str, sha256: str | None = None) -> bytes:
    """Manifest URL first; on an error or wrong bytes the same path on each PGLAF mirror.

    With `sha256`, bytes that do not match (captive portal, HTML error page) count as a failed candidate.
    """
    parsed = urllib.parse.urlsplit(url)
    candidates = [url]
    if parsed.hostname in ('gutenberg.org', 'www.gutenberg.org'):
        candidates += [mirror + parsed.path for mirror in MIRRORS]
    errors: list[Exception] = []
    for candidate in candidates:
        try:
            with urllib.request.urlopen(candidate, timeout=60) as response:  # noqa: S310 - fixed manifest/mirror URLs
                data = response.read()
            if sha256 is not None and hashlib.sha256(data).hexdigest() != sha256:
                raise ValueError(f'sha256 mismatch ({len(data)} bytes)')
            return data
        except (OSError, ValueError) as error:  # URLError/HTTPError/timeouts, wrong bytes
            errors.append(error)
    summary = '; '.join(f'{c}: {e}' for c, e in zip(candidates, errors))
    errors[0].add_note(f'all {len(candidates)} candidates failed: {summary}')
    raise errors[0]


def fetch(book: Book, root: Path = ROOT) -> str:
    path = Path(root) / 'texts' / f'{book.key}.txt'
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(path.name + '.part')
        try:
            part.write_bytes(download(book.url, book.sha256))  # verified before the rename
            part.replace(path)
        finally:
            part.unlink(missing_ok=True)
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != book.sha256:
        raise ValueError(f'sha256 mismatch for {book.key}: expected {book.sha256}')
    return strip_gutenberg(raw.decode('utf-8-sig'))


def split_scenes(book_key: str, text: str) -> list[Scene]:
    """Scenes by the product's manuscript split (chapters); front matter is not included."""
    paragraphs = read_manuscript(text.encode('utf-8'), 'book.txt').paragraphs
    structure = detect(paragraphs, ParseSettings())
    prose = set(structure.prose_indices)
    scenes = []
    for number, proposed in enumerate(structure.scenes, start=1):
        body = '\n\n'.join(p.text for p in paragraphs[proposed.start:proposed.end + 1] if p.index in prose)
        scenes.append(Scene(book_key, number, f'{book_key}-{number:03d}', proposed.title, body, words(body)))
    return scenes
