"""SERIES-S17: the calendar of a series in requests — how long before the current scene the events of earlier books
happened. The start snapshot keeps `times` {event id: [book id, days from the start of that book]} and `calendar`
{own, books: {id: {number, start, end}}} in days of the series axis; this module reads them against one scene."""
from dataclasses import dataclass, field, replace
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


def _incomplete(first, now) -> bool:
    """Whether a relative mark leaves out the year (or the month) the first scene counts from: «День 2» after «Рік 5,
    День 1» may be a day of any year, so the distance is not known."""
    return bool(first[0]) and not now[0] or not first[0] and bool(first[1]) and not (now[0] or now[1])


def scene_offset(first, scene) -> int | None:
    """Days from the start of the book to the scene by the days of their marks; None when either has no known day,
    one is a date and the other is not, or the later mark is incomplete."""
    start, now = (scene_moment(s.beats) if s else None for s in (first, scene))
    if start is None or now is None or 'unknown' in (start.kind, now.kind) or start.kind != now.kind:
        return None
    if now.kind == 'rel':
        return None if _incomplete(start.key, now.key) else round(days(now.key) - days(start.key))
    try:
        return (date(*now.key) - date(*start.key)).days
    except ValueError:  # a mark like 31.02.2024
        return None


def distance_text(value: int, language: str) -> str:
    """A number of days as the requests tell it: in days, or in years and months."""
    from ..generation.context_labels import label
    if value < DAYS_SHOWN:
        return label('series_days', language, count=value)
    years, months = divmod(round(value / MONTH_DAYS), 12)
    return ' '.join(label(name, language, count=count) for name, count in (('series_years', years), ('series_months', months)) if count)


def elapsed_text(value: int, language: str) -> str:
    """The distance to a moment `value` days before the scene; a negative one is after it."""
    from ..generation.context_labels import label
    if value == 0:
        return label('series_same_day', language)
    return label('series_ago' if value > 0 else 'series_ahead', language, distance=distance_text(abs(value), language))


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

    def elapsed(self, story_id: str, offset: int | None) -> int | None:
        """Days from day `offset` of an earlier book to the scene; None when unknown, negative when it is later."""
        book = self.calendar['books'].get(story_id)
        return self._elapsed(book, offset) if book else None

    def book_elapsed(self, story_id: str) -> int | None:
        """Days from the start of an earlier book to the scene; None when unknown or later than the scene."""
        elapsed = self.elapsed(story_id, 0)
        return elapsed if elapsed is not None and elapsed >= 0 else None

    def book_end_elapsed(self, book: dict) -> int | None:
        """Days from the last known moment of an earlier book to the scene; None when unknown, negative when it is later."""
        return self._elapsed(book, book['end'])

    def time_of(self, event):
        """[book id, days from its start] of an inherited record, None for a record without a time (the world bible)."""
        return self.times.get(event.event_id) or self.older.get(event.source_version_id, {}).get(event.event_id)

    def mark(self, event, language: str) -> str:
        """The mark of an inherited record with a trailing space; '' for a record without a time (the world bible)."""
        return self.time_mark(self.time_of(event), language)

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

    def block(self, language: str, *, whole_book: bool = False) -> str:
        """The calendar section: when each book began and ended relative to the scene; '' without books.
        `whole_book`: relative to the start of this book, for a request that reads all of it."""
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
        own = [] if whole_book else [label('series_calendar_own', language, began=moment('began', self.offset))]
        header = label('series_calendar_whole_book' if whole_book else 'series_calendar', language)
        return '\n'.join([header, *lines, *own, label('series_calendar_note', language)])


def read_calendar(reader, story, scenes, now, snapshot_ids=()) -> SeriesCalendar | None:
    """The calendar of the book's current start snapshot relative to the scene `now`; None without one, so the requests
    of a book with an older snapshot stay as they were. `snapshot_ids`: the snapshots a scene memory extends."""
    from .series_start import start_data
    current = story.series_start_version_id
    if not current:
        return None
    data = start_data(reader, current).source
    if 'calendar' not in data:
        return None
    older = {id: start_data(reader, id).source.get('times') or {} for id in snapshot_ids if id != current}
    return SeriesCalendar(data['calendar'], data.get('times') or {}, scene_offset(first_scene(scenes), now), older)


def card_calendar(reader, story, scenes, scene, cards) -> SeriesCalendar | None:
    """The calendar for the headings of the inherited entries (SERIES-S20): only for cards with layers, and only when
    the request already depends on the time of its scene (`series_moment`)."""
    if scene is None or not any(entry.inherited for card in cards for entry in card.entries):
        return None
    return read_calendar(reader, story, scenes, scene) if series_moment(reader, story, scenes, scene)[0] else None


def series_moment(reader, story, scenes, scene) -> tuple[bool, int | None]:
    """(whether the writing request of the scene has the calendar, days from the start of the book to the scene): the
    dependency of the request on the first scene of the book."""
    from .story_time import flashback_mode
    calendar = read_calendar(reader, story, scenes, scene)
    dated = bool(calendar and calendar.calendar['books']) and not (is_flashback(scene) and flashback_mode(story, scenes) == 'simple')
    return dated, calendar.offset if dated else None


def days_before(reader, story, scenes, scene, story_ids) -> dict[str, tuple[int | None, int | None]]:
    """{book id: (days from the scene to the start of that book, to its end)}: 0 when the scene is not earlier, None when
    unknown. A scene of the present without a known day counts from the start of its book: it is not earlier than that."""
    calendar = read_calendar(reader, story, scenes, scene)
    if calendar is None:
        return dict.fromkeys(story_ids, (None, None))
    if calendar.offset is None and not is_flashback(scene):
        calendar = replace(calendar, offset=0)

    def ahead(elapsed):
        return None if elapsed is None else max(0, -elapsed)
    ends = {id: book['end'] for id, book in calendar.calendar['books'].items()}
    return {id: (ahead(calendar.elapsed(id, 0)), ahead(calendar.elapsed(id, ends.get(id)))) for id in story_ids}


@dataclass(frozen=True)
class SeriesGap:
    """How long before a hero's first scene in this book their inherited states were last true (#707)."""
    number: int
    days: int
    at_least: bool  # the scene has no known day and is not the first one, so `days` counts to the start of the book


def series_gap(reader, story, scenes, scene, character_id, journal, hidden=()) -> SeriesGap | None:
    """The days from the end of the earlier book the core states of the character come from to the scene, for their
    first scene in this book; the nearest book decides. None without such states, when any of their books has no known
    time, or when less than a day passed. `journal`: the memory the scene extends; `hidden`: claims the request omits."""
    from ..storage.context_view import version_and_stale
    from .journal import replay_memory
    from .series_start import SERIES_START_KIND
    from .story_time import comparison_scene
    if is_flashback(scene) or character_id not in scene.character_ids or comparison_scene(scenes, scene, character_id, story):
        return None
    snapshots = [id for id in journal.source_prose_ids if version_and_stale(reader, id)[0].kind == SERIES_START_KIND]
    states = [e for e in replay_memory(journal).values()
              if e.slot and e.character_ids == [character_id] and e.source_version_id in snapshots and e.claim_id not in hidden]
    calendar = read_calendar(reader, story, scenes, scene, snapshots) if states else None
    if calendar is None:
        return None
    at_least = False
    if calendar.offset is None:
        at_least = first_scene(scenes).id != scene.id
        calendar = replace(calendar, offset=0)
    found = []
    for id in {(calendar.time_of(e) or [None])[0] for e in states}:
        book = calendar.calendar['books'].get(id)
        elapsed = calendar.book_end_elapsed(book) if book and book['number'] is not None else None
        if elapsed is None:
            return None
        found.append((elapsed, -book['number']))
    days_passed, number = min(found)
    return SeriesGap(-number, days_passed, at_least) if days_passed >= 1 else None


def gap_text(gap: SeriesGap, language: str) -> str:
    from ..generation.context_labels import label
    text = '~' + distance_text(gap.days, language)
    return label('series_at_least', language, distance=text) if gap.at_least else text


def age_distances(reader, story, scenes, scene, cards) -> dict[str, tuple[int | None, int | None]]:
    """RATING-002-S04: the distances for the ages copied from earlier books; {} without them (the calendar is not read)."""
    from ..characters.age import aged_books
    books = aged_books(cards)
    return days_before(reader, story, scenes, scene, books) if books else {}
