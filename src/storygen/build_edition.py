"""Build edition of the application: 'full' (default) or 'store' (Microsoft Store rules, rating limit).

The marker file is put into the package by the build script only; a source checkout has none and is the full edition.
"edition" alone already names a book edition in publication, hence build_edition everywhere.
"""
import json
import os
from functools import lru_cache
from importlib.resources import files
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import ValidationError

from .domain import ContentRating, DomainModel
from .rating.levels import higher_axes

MARKER = 'build_edition.json'
INVALID = 'Invalid edition file build_edition.json: {reason}'
LIMITS = {'full': ContentRating(sexual=2, violence=2, themes=2), 'store': ContentRating(sexual=1, violence=2, themes=2),
          'paid': ContentRating(sexual=2, violence=2, themes=2)}
URL_FIELDS = ('support_url', 'waitlist_url', 'report_url')


class BuildEdition(DomainModel):
    edition: Literal['full', 'store', 'paid'] = 'full'
    support_url: str = ''
    waitlist_url: str = ''
    report_url: str = ''

    @property
    def max_rating(self) -> ContentRating:
        return LIMITS[self.edition]

    @property
    def codex_onboarding(self) -> bool:
        # On in every edition (owner decision 09.12.2026); OBSCURA_CODEX_ONBOARDING=0 turns the way off, should a client break.
        return os.environ.get('OBSCURA_CODEX_ONBOARDING') != '0'

    @property
    def long_prose(self) -> bool:
        # Long prose (books, parts, arcs) is a product tier: the paid build and a source checkout have it, Store does not.
        return self.edition != 'store'

    @property
    def evaluator(self) -> bool:
        # The evaluator is calibrated for Ukrainian prose only: hidden in the Store build for now (owner decision 17.12.2026).
        # Settings, blocks and reports stay stored; flipping this rule brings the feature back.
        return self.edition != 'store'


def _clean_https(url: str) -> bool:
    # The interface renders these as links: lowercase https, a host, no whitespace or control characters.
    if not url.startswith('https://') or any(ch.isspace() or ord(ch) < 0x20 or ord(ch) == 0x7f for ch in url):
        return False
    try:
        return bool(urlsplit(url).hostname)
    except ValueError:
        return False


def waitlist_with_source(url: str, source: str) -> str:
    """WAITLIST-001-S20: the waitlist address with `utm_source=<source>`. An existing `utm_source` (every occurrence)
    is replaced in place of the first one, other parameters and the fragment are kept; an empty address stays empty."""
    if not url:
        return ''
    parts = urlsplit(url)
    pairs = parse_qsl(parts.query, keep_blank_values=True)
    kept, placed = [], False
    for key, value in pairs:
        if key != 'utm_source':
            kept.append((key, value))
        elif not placed:
            kept.append((key, source))
            placed = True
    if not placed:
        kept.append(('utm_source', source))
    return urlunsplit(parts._replace(query=urlencode(kept)))


def load_build_edition(path: Path | None = None) -> BuildEdition:
    """A missing marker is the full edition; anything unreadable is an error, never a silent fallback."""
    source = files(__package__).joinpath(MARKER) if path is None else Path(path)
    if not source.is_file():
        # Present but not a regular file is unreadable, not absent.
        if source.is_dir():
            raise ValueError(INVALID.format(reason='it is not a file'))
        return BuildEdition()
    try:
        text = source.read_text(encoding='utf-8')
    except (OSError, ValueError):
        raise ValueError(INVALID.format(reason='the file cannot be read as JSON')) from None
    return parse_build_edition(text)


def parse_build_edition(text: str) -> BuildEdition:
    """The marker's rules, applied to its text: the build script validates with exactly what the application reads."""
    # Reasons never quote the file: it is build configuration, not something to echo into logs or pages.
    try:
        data = json.loads(text)
    except ValueError:
        raise ValueError(INVALID.format(reason='the file cannot be read as JSON')) from None
    try:
        loaded = BuildEdition.model_validate(data)
    except ValidationError:
        raise ValueError(INVALID.format(reason='unknown edition or extra fields')) from None
    if any(url and not _clean_https(url) for url in (getattr(loaded, name) for name in URL_FIELDS)):
        raise ValueError(INVALID.format(reason='addresses must start with https:// and contain a host without spaces'))
    if loaded.edition == 'store' and not loaded.report_url:
        raise ValueError(INVALID.format(reason='the Store edition requires report_url'))
    return loaded


@lru_cache(maxsize=1)
def current() -> BuildEdition:
    return load_build_edition()


def over_limit(rating: ContentRating) -> list[str]:
    """Axes where the rating is above what this build edition allows, in AXES order."""
    return higher_axes(rating, current().max_rating)
