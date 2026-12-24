"""LIBRARY-STATS: the library's daily counters of openings, for one story or the whole library.

Nothing is stored here: every call asks the library and hands its checked answer on. A story is asked from the library
its publication record names, like unpublishing; the whole library from the configured address.
"""
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Annotated, Literal
from uuid import uuid5

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError

from ..publication.book import EDITION_NAMESPACE
from . import connection
from .client import UNEXPECTED, LibraryClient, LibraryError
from .package import TOKEN_MISSING
from .service import PreflightFailed, _record, _token

logger = logging.getLogger(__name__)

Period = Literal['7', '30', '90', 'all']

Count = Annotated[int, Field(ge=0)]


def _calendar_day(value: str) -> str:
    date.fromisoformat(value)
    return value


Day = Annotated[str, Field(pattern=r'^\d{4}-\d{2}-\d{2}$'), AfterValidator(_calendar_day)]


class _Shape(BaseModel):
    """A part of the answer; fields this version does not know are dropped."""
    model_config = ConfigDict(strict=True, extra='ignore')


class _Counts(_Shape):
    book: Count
    chapter: Count
    epub: Count
    pdf: Count


class _DayCounts(_Counts):
    day: Day


class _Source(_Counts):
    via: Literal['utm', 'ref', 'site', 'direct', 'other']
    source: str
    campaign: str


class _Chapter(_Shape):
    n: Count
    title: str | None
    count: Count


class _Book(_Counts):
    edition_id: str
    title: str | None


class _Answer(_Shape):
    version: Literal[1] = Field(alias='schema')
    since: Day
    start: Day = Field(alias='from')
    to: Day
    totals: _Counts
    days: list[_DayCounts]
    sources: list[_Source]
    sources_omitted: Count


class _StoryAnswer(_Answer):
    edition_id: str
    title: str | None
    chapters: list[_Chapter]


class _LibraryAnswer(_Answer):
    books: list[_Book]


def _edition_id(story_id: str) -> str:
    return str(uuid5(EDITION_NAMESPACE, story_id))


def _today() -> date:
    return datetime.now(timezone.utc).date()


def _ask(shape: type[_Answer], url: str, edition_id: str | None, days: Period, client_factory, today: date | None) -> dict:
    token = _token()
    if token is None:
        raise PreflightFailed([TOKEN_MISSING])
    last = today or _today()
    first = None if days == 'all' else (last - timedelta(days=int(days) - 1)).isoformat()
    try:
        answer = client_factory(url, token).stats(edition_id, first, last.isoformat())
        try:
            return shape.model_validate(answer).model_dump(by_alias=True)
        except ValidationError:
            # The chain is cut: the error would quote the answer.
            raise LibraryError(UNEXPECTED) from None
    except LibraryError as error:
        logger.warning('library_stats edition_id=%s status=%s', edition_id, error.status)
        raise


def story_stats(repo, story_id: str, days: Period, *, client_factory=LibraryClient, today: date | None = None) -> dict:
    """An unknown story is a KeyError and no token a PreflightFailed, both before any request."""
    repo.get_story(story_id)
    url = (_record(repo, story_id) or {}).get('library_url') or connection.get_url(repo)
    return _ask(_StoryAnswer, url, _edition_id(story_id), days, client_factory, today)


def library_stats(repo, days: Period, *, client_factory=LibraryClient, today: date | None = None) -> dict:
    """A book the library no longer has comes without a title: `local_title` is the title of the story here, if any."""
    answer = _ask(_LibraryAnswer, connection.get_url(repo), None, days, client_factory, today)
    if any(book['title'] is None for book in answer['books']):
        titles = {_edition_id(story.id): story.title for story in repo.list_stories(include_trashed=True)}
        answer['books'] = [book if book['title'] is not None else {**book, 'local_title': titles.get(book['edition_id'])}
                           for book in answer['books']]
    return answer
