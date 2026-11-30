"""Corpus of the continuity research stand: Project Gutenberg books, fetched once, split into scenes by the product."""
import difflib
import hashlib
import json
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from bench_paths import bench_dir
from storygen.publication.manuscript_read import read_manuscript
from storygen.publication.manuscript_structure import ParseSettings, detect, words

ROOT = bench_dir('continuity-bench')
MIRRORS = ('https://gutenberg.pglaf.org', 'https://aleph.pglaf.org')
_HEADING = re.compile(r'^(CHAPTER|Chapter)\s+[IVXLC\d]+\.?(\s.*)?$')
_TRAILERS = ('End of Project Gutenberg', 'End of the Project Gutenberg', 'Produced by')
_NUMBERED = re.compile(r'^\d+\.\s+\S.*$')
_ROMAN = re.compile(r'^[IVXLC]+\.?$')
_MIN_HEADINGS = 3
_TOC_LINES = 8
_MAX_FRONT_MATTER_WORDS = 1500
_EDGE_PARAGRAPHS = 30
_HEADING_MAX_WORDS = 12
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


def _plain_heading(paragraph: str) -> str | None:
    """Heading without the word 'Chapter': '1.  Title' on one line, or a lone Roman numeral over a title line."""
    lines = [line.strip() for line in paragraph.split('\n') if line.strip()]
    if not lines or len(lines) > 2 or len(' '.join(lines).split()) > _HEADING_MAX_WORDS:
        return None
    if len(lines) == 1 and _NUMBERED.match(lines[0]):
        return lines[0]
    if len(lines) == 2 and _ROMAN.match(lines[0]) and not lines[1].endswith(('.', ',')):
        return f'{lines[0].rstrip(".")}. {lines[1]}'
    return None


def prepare_gutenberg(text: str) -> str:
    """Cleans plain-text artifacts that an author's manuscript would not have; the product split stays untouched.

    Drops old-style trailers/credits at the edges, turns the book's chapter headings into 'Chapter N. Title' lines
    that the product detects, and drops the front matter before the first heading that is followed by prose (a table
    of contents entry is a heading followed by another heading, so it is skipped). Without any recognised heading
    the text is only normalised (CRLF, trailers, dedented 'Chapter' lines) and the front matter stays.
    Raises ValueError when more than 1500 words would be dropped as front matter.
    """
    text = text.replace('\r\n', '\n')
    paragraphs = re.split(r'\n[ \t]*\n', text)
    last = len(paragraphs) - 1
    cleaned = [p for i, p in enumerate(paragraphs)
               if not ((i < _EDGE_PARAGRAPHS or i > last - _EDGE_PARAGRAPHS) and p.strip().startswith(_TRAILERS))]
    for i, paragraph in enumerate(cleaned):
        cleaned[i] = '\n'.join(line.strip() if _HEADING.match(line.strip()) else line for line in paragraph.split('\n'))
    toc_lines = [line.strip() for p in cleaned if len([x for x in p.split('\n') if x.strip()]) >= _TOC_LINES
                 for line in p.split('\n') if line.strip()]

    def titled(i: int, paragraph: str) -> str | None:
        """Title-only heading after a gap of blank lines, confirmed by a close match in the table of contents."""
        title = paragraph.strip()
        gap = i >= 1 and not cleaned[i - 1].strip()  # 4+ newlines in a row
        if not (gap and title and '\n' not in title and len(title.split()) <= _HEADING_MAX_WORDS
                and not title.endswith(('.', ',', ';', ':'))):
            return None
        return title if difflib.get_close_matches(title, toc_lines, n=1, cutoff=0.8) else None

    strategies = (
        lambda i, p: p.strip() if _HEADING.match(p.strip()) and len(p.split()) <= _HEADING_MAX_WORDS else None,
        lambda i, p: _plain_heading(p),
        titled,
    )
    for strategy in strategies:
        headings = {i: h for i, p in enumerate(cleaned) if (h := strategy(i, p))}
        if len(headings) >= _MIN_HEADINGS:
            break
    else:
        return '\n\n'.join(cleaned)
    def opens_chapter(i: int) -> bool:
        """A heading followed by another heading is a table-of-contents entry, not the first chapter."""
        following = next((q for q in cleaned[i + 1:] if q.strip()), None)
        return following is not None and (i + 1 + cleaned[i + 1:].index(following)) not in headings

    first = next((i for i in sorted(headings) if opens_chapter(i)), None)
    if first is None:
        return '\n\n'.join(cleaned)
    dropped = sum(len(p.split()) for p in cleaned[:first])
    if dropped > _MAX_FRONT_MATTER_WORDS:
        raise ValueError(f'front matter of {dropped} words before the first chapter heading looks like lost prose')
    out, number = [], 0
    for i in range(first, len(cleaned)):
        if i in headings:
            number += 1
            heading = headings[i]
            out.append(heading if _HEADING.match(heading) else f'Chapter {number}. {heading}')
        else:
            out.append(cleaned[i])
    return '\n\n'.join(out)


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
    return prepare_gutenberg(strip_gutenberg(raw.decode('utf-8-sig')))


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
