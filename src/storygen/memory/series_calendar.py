"""SERIES-S17: the calendar of a series in requests — how long before the current scene the events of earlier books
happened. The start snapshot keeps `times` {event id: [book id, days from the start of that book]} and `calendar`
{own, books: {id: {number, start, end}}} in days of the series axis; this module reads them against one scene."""
from dataclasses import dataclass, field
from datetime import date

from .story_time import is_flashback, scene_moment

MONTH_DAYS = 30.4375
DAYS_SHOWN = 60  # below it the distance is told in days


def days(key) -> float:
    """A relative (year, month, day) in days; a month has the average length, so every text about it says «~»."""
    return (key[0] * 12 + key[1]) * MONTH_DAYS + key[2]


def first_scene(scenes):
    """The scene a book is counted from: the first active one in the reading order that is not a flashback."""
    return next((s for s in sorted(scenes, key=lambda s: s.position) if not s.trashed_at and not is_flashback(s)), None)


def scene_offset(first, scene) -> int | None:
    """Days from the start of the book to the scene by the days of their marks; None when either has no known day or
    one is a date and the other is not."""
    start, now = (scene_moment(s.beats) if s else None for s in (first, scene))
    if start is None or now is None or 'unknown' in (start.kind, now.kind) or start.kind != now.kind:
        return None
    if now.kind == 'rel':
        return round(days(now.key) - days(start.key))
    try:
        return (date(*now.key) - date(*start.key)).days
    except ValueError:  # a mark like 31.02.2024
        return None


def elapsed_text(value: int, language: str) -> str:
    """The distance to a moment `value` days before the scene; a negative one is after it."""
    from ..generation.context_labels import label
    if value == 0:
        return label('series_same_day', language)
    distance = abs(value)
    if distance < DAYS_SHOWN:
        text = label('series_days', language, count=distance)
    else:
        years, months = divmod(round(distance / MONTH_DAYS), 12)
        text = ' '.join(label(name, language, count=count) for name, count in (('series_years', years), ('series_months', months)) if count)
    return label('series_ago' if value > 0 else 'series_ahead', language, distance=text)


@dataclass(frozen=True)
class SeriesCalendar:
    """The calendar of a book's current start snapshot as one scene sees it."""
    calendar: dict
    times: dict
    offset: int | None  # days from the start of this book to the scene
    older: dict = field(default_factory=dict)  # {snapshot id: its times}: a scene memory may extend a snapshot taken before

    @property
    def now(self) -> int | None:
        own = self.calendar['own']
        return None if own is None or self.offset is None else own + self.offset

    def _elapsed(self, book: dict, offset: int | None) -> int | None:
        """Days from a moment of the book to the scene; negative when the moment is later."""
        if self.now is None or offset is None or book['start'] is None:
            return None
        return self.now - book['start'] - offset

    def mark(self, event, language: str) -> str:
        """The mark of an inherited record with a trailing space; '' for a record without a time (the world bible)."""
        time = self.times.get(event.event_id) or self.older.get(event.source_version_id, {}).get(event.event_id)
        return self.time_mark(time, language)

    def time_mark(self, time, language: str, *, ahead: bool = False) -> str:
        """`ahead`: a record of the future of a prequel; any other record later than the scene shows only its book."""
        from ..generation.context_labels import label
        if not time:
            return ''
        book = self.calendar['books'].get(time[0])
        if book is None or book['number'] is None:
            return label('series_mark_unknown', language) + ' '
        elapsed = self._elapsed(book, time[1])
        if elapsed is None:
            return label('series_mark', language, number=book['number'], time=label('series_time_unknown', language)) + ' '
        if elapsed < 0 and not ahead or elapsed > 0 and ahead:
            return label('series_mark_book', language, number=book['number']) + ' '
        return label('series_mark', language, number=book['number'], time=elapsed_text(elapsed, language)) + ' '

    def block(self, language: str) -> str:
        """The calendar section: when each book began and ended relative to the scene; '' without books."""
        from ..generation.context_labels import label

        def moment(name, elapsed):
            if elapsed is None:
                return label(f'series_{name}_unknown', language)
            return label(f'series_{name}' if elapsed >= 0 else f'series_{name}_ahead', language, time=elapsed_text(elapsed, language))
        books = sorted((b for b in self.calendar['books'].values() if b['number'] is not None), key=lambda b: b['number'])
        if not books:
            return ''
        lines = [label('series_calendar_book', language, number=b['number'],
                       began=moment('began', self._elapsed(b, 0)), ended=moment('ended', self._elapsed(b, b['end']))) for b in books]
        own = label('series_calendar_own', language, began=moment('began', self.offset))
        return '\n'.join([label('series_calendar', language), *lines, own, label('series_calendar_note', language)])


def read_calendar(reader, story, scenes, now, snapshot_ids=()) -> SeriesCalendar | None:
    """The calendar of the book's current start snapshot relative to the scene `now`; None without one, so the requests
    of a book with an older snapshot stay as they were. `snapshot_ids`: the snapshots a scene memory extends."""
    from .series_start import read_series_start
    current = story.series_start_version_id
    if not current:
        return None

    def source(id):
        return read_series_start(reader.read_text(id), id).source
    data = source(current)
    if 'calendar' not in data:
        return None
    older = {id: source(id).get('times') or {} for id in snapshot_ids if id != current}
    return SeriesCalendar(data['calendar'], data.get('times') or {}, scene_offset(first_scene(scenes), now), older)


def series_moment(reader, story, scenes, scene) -> tuple[bool, int | None]:
    """(whether the book's start snapshot has a calendar, days from the start of the book to the scene): the dependency
    of a writing request on the first scene of the book."""
    calendar = read_calendar(reader, story, scenes, scene)
    return calendar is not None, calendar.offset if calendar else None
