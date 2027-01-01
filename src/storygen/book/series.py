"""SERIES: the source book of a snapshot and the summary of a book. Read-only."""
import hashlib
from dataclasses import dataclass, field, replace
import json

SUMMARY_NEEDS_MERGE = 'потрібне злиття кінця книги'
SUMMARY_NO_MEMORY = 'остання сцена без актуальної пам’яті'


def source_book(stories, story):
    """The book of the same series, not in the trash, with the greatest number below the book's number; None for the
    first book or a book outside a series."""
    if not story.series_id or not story.series_number:
        return None
    earlier = [s for s in stories if s.series_id == story.series_id and not s.trashed_at and s.id != story.id
               and s.series_number and s.series_number < story.series_number]
    return max(earlier, key=lambda s: s.series_number, default=None)


def book_summary(view, story) -> tuple[str | None, str | None]:
    """(version id, reason): the usable book-end merge when the book ends in two or more heads, else the fresh memory of
    the last active scene. Scenes without prose are active too, so a book not written to its end has no summary."""
    from ..book.lineage import book_end_heads
    from ..storage.memory_merges import merge_point, usable_merge
    scenes = view.list_scenes(story.id)
    active = [s for s in scenes if not s.trashed_at]
    if not active:
        return None, SUMMARY_NO_MEMORY
    heads = book_end_heads(story, active)
    if len(heads) >= 2:
        merged = usable_merge(view, story, active, merge_point(story, active, book_end=True))
        return (merged, None) if merged else (None, SUMMARY_NEEDS_MERGE)
    end = next(s for s in active if s.id == heads[0])  # the scene the book ends in: its own memory, not a predecessor's
    memory_id = end.heads.get('memory')
    if not memory_id:
        return None, SUMMARY_NO_MEMORY
    ref = view.get_version(memory_id)
    if not ref.complete or view.is_stale(memory_id):
        return None, SUMMARY_NO_MEMORY
    return memory_id, None


def _journal(view, version_id):
    """The journal of a summary: a scene memory or the journal inside a book-end merge."""
    from ..memory.journal import MemoryJournal, load_memory
    raw = view.read_text(version_id)
    return MemoryJournal.model_validate(json.loads(raw)['journal']) if view.get_version(version_id).kind == 'memory_merge' else load_memory(raw)


def summary_journal(view, version_id):
    """The journal of a summary (a scene memory or the journal inside a book-end merge) and the texts of its sources;
    a series start source (book 3 from book 2) gives its quote text."""
    from ..memory.series_start import SERIES_START_KIND, read_series_start
    journal = _journal(view, version_id)
    texts = {}
    for id in journal.source_prose_ids:
        source = view.get_version(id)
        text = view.read_text(id)
        texts[id] = read_series_start(text, id).text if source.kind == SERIES_START_KIND else text
    return journal, texts


def card_hash(card) -> str:
    # The start snapshots keep hashes made when `book_start` was stored as «unclassified»: the same card keeps its hash.
    # A quote inside a text is escaped in JSON, so only the field itself matches.
    raw = card.model_dump_json().replace('"availability":"book_start"', '"availability":"unclassified"')
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


@dataclass(frozen=True)
class SeriesStatus:
    """The start snapshot of a series book against its source, computed on read and never stored. `state`: 'first'
    (no source book), 'no_summary' (no snapshot, the source has no summary), 'source_finished' (no snapshot, the
    source has a summary now), 'source_changed' (the summary, the cards or the source book differ from the
    snapshot), 'fresh', 'independent' (SERIES-S16: the author chose no books, nothing is taken), 'sources_unavailable'
    (SERIES-S15: a chosen book is not among the earlier ones now), 'bible' (the series' world bible: no snapshot; `summary` is why it has no summary yet, None
    once it has one)."""
    state: str
    source_story_id: str | None = None
    source_number: int | None = None
    changed_cards: list = field(default_factory=list)
    prequel: bool = False  # earlier on the axis than a book with a smaller number (SERIES-001, 4b)
    resolved: list = field(default_factory=list)  # conflicts the automatic merge of the start memory settled
    sources: list = field(default_factory=list)  # story IDs of the snapshot's sources, in their order
    summary: str | None = None  # SERIES-BIBLE: the reason the bible has no summary
    sources_differ: bool = False  # SERIES-S15: the snapshot was taken from other books, in another order or by the other rule
    unavailable: list = field(default_factory=list)  # chosen books that cannot be taken now: {id, title, number, reason}
    taken_numbers: list = field(default_factory=list)  # with sources_differ: the books of the snapshot, the bible aside
    current_numbers: list = field(default_factory=list)  # with sources_differ: the books a refresh would take
    calendar_differs: bool = False  # SERIES-S18: the numbers or the places of the books on the axis changed since the snapshot
    calendar_missing: bool = False  # SERIES-S18: the snapshot was taken before the calendar and a new one would date its records
    unmarked_cards: list = field(default_factory=list)  # SERIES-S19: names of the copies made before the layers
    clears: bool = False  # SERIES-S16: a refresh removes the snapshot, the book has become independent


@dataclass
class StartMemory:
    """The start memory of a series book (SERIES-S08): the merged summary journal of its sources and the texts of the
    journal's sources. `sources[i] = {story_id, summary_version_id, summary_sha256, characters_version_id,
    characters_sha256, card_hashes}`; `resolved[i] = {key, kept_story_id, dropped: [{story_id, text}]}`; `missing` is
    the first source without a summary (then the journal is None)."""
    journal: object
    texts: dict
    sources: list
    resolved: list
    missing: object = None
    origins: dict = field(default_factory=dict)  # merge key -> the source book whose events the record came from
    bible_keys: list = field(default_factory=list)  # SERIES-BIBLE: merge keys of the current world bible's records


def _source_rows(repo, story):
    """(sources with their views and summaries, the first source without a summary or None)."""
    from ..characters.models import load_characters
    rows = []
    for book in snapshot_sources(repo.list_stories(include_trashed=True), story):
        view = repo.context_view(book.id)
        summary, _ = book_summary(view, view.story)
        if summary is None:
            return rows, book
        cards = load_characters(view.read_text(book.characters_version_id)) if book.characters_version_id else []
        cards_ref = view.get_version(book.characters_version_id) if book.characters_version_id else None
        rows.append((book, view, {
            'story_id': book.id, 'summary_version_id': summary, 'summary_sha256': view.get_version(summary).sha256,
            'characters_version_id': book.characters_version_id, 'characters_sha256': cards_ref.sha256 if cards_ref else None,
            'card_hashes': {c.id: card_hash(c) for c in cards}}))
    return rows, None


def start_memory(repo, story) -> StartMemory | None:
    """The sources of the book's start (`start_sources`) and their merged summary journals: one source is taken as is
    (4a); several merge automatically, a conflict keeps the events of the main book when it is involved, otherwise of the
    source latest in the chronology (no moment or a tie: the greater number). Books the author chose have no main book: the last
    of them in their order wins (SERIES-S15). None when the book has no sources."""
    from ..memory.merge import plan_merge, build_merged_journal
    rows, missing = _source_rows(repo, story)
    from ..memory.merge import _key
    from ..memory.journal import replay_memory
    if missing is not None:
        return StartMemory(None, {}, [row for _, _, row in rows], [], missing)
    if not rows:
        return None
    bible = rows[0][0] if rows[0][0].series_bible else None
    journals, texts, owners = {}, {}, {}
    for book, view, row in rows:
        journals[book.id], own = summary_journal(view, row['summary_version_id'])
        if bible and book is not bible:
            journals[book.id] = _without_bible_keys(view, book, journals[book.id])
        texts.update(own)
        for id in journals[book.id].source_prose_ids:
            owners.setdefault(id, book.id)
    sources = [row for _, _, row in rows]
    bible_keys = list(dict.fromkeys(_key(e) for e in replay_memory(journals[bible.id]).values())) if bible else []

    def origins(journal):
        return {_key(e): owners[e.source_version_id] for e in journal.events}
    if len(rows) == 1:
        return StartMemory(journals[rows[0][0].id], texts, sources, [], origins=origins(journals[rows[0][0].id]),
                           bible_keys=bible_keys)
    order = [book.id for book, _, _ in rows]
    books = [book for book, _, _ in rows if book is not bible]
    # The main book and the tie-break are decided among the books only: the bible has no number and no moment.
    chosen = story.series_sources is not None
    main = books[0] if books and not chosen and not is_prequel(_series_books(repo.list_stories(include_trashed=True), story), books[0]) else None
    moments = chronology_moments([b for b in repo.list_stories(include_trashed=True)
                                  if b.series_id == story.series_id and b.series_number and not b.trashed_at])
    numbers = {book.id: book.series_number for book in books}
    plan = plan_merge(journals, order)
    decisions, resolved = {}, []
    for conflict in plan.conflicts:
        heads = list(conflict.values)
        # SERIES-BIBLE: a record of the world bible is always taken from the current bible.
        if bible and bible.id in heads:
            winner = bible.id
        elif chosen:
            winner = heads[-1]  # `heads` keep the order of the sources, the later book last
        elif main and main.id in heads:
            winner = main.id
        else:
            winner = max(heads, key=lambda id: (id in moments, moments.get(id, (0, 0, 0)), numbers[id]))
        decisions[conflict.key] = {'choice': winner}
        resolved.append({'key': conflict.key, 'kept_story_id': winner,
                         'dropped': [{'story_id': id, 'text': conflict.values[id]} for id in heads if id != winner]})
    prose_ids = list(dict.fromkeys(id for head in order for id in journals[head].source_prose_ids))
    merged = build_merged_journal(plan, decisions, prose_ids, prose_ids[-1])
    return StartMemory(merged, texts, sources, resolved, origins=origins(merged), bible_keys=bible_keys)


def _without_bible_keys(view, book, journal):
    """A source book's summary journal without the records its own snapshot took from the world bible (SERIES-BIBLE):
    the current bible gives them, so a changed or removed bible record leaves no stale copy."""
    from ..memory.journal import MemoryJournal
    from ..memory.merge import _key
    from ..memory.series_start import read_series_start
    if not book.series_start_version_id:
        return journal
    keys = set(read_series_start(view.read_text(book.series_start_version_id), book.series_start_version_id)
               .source.get('bible_keys') or [])
    if not keys:
        return journal
    return MemoryJournal(schema_version=journal.schema_version, source_prose_ids=list(journal.source_prose_ids),
                         events=[e for e in journal.events if _key(e) not in keys])


def event_times(repo, journal) -> tuple[dict, dict]:
    """SERIES-S17: ({event id: [book id, days from the start of that book]}, {book id: number} the walked snapshots name)
    of a start memory. An event the source book inherited itself is found in the `times` of the snapshot it came from or,
    when that one was taken before the calendar, in the summaries the snapshot names, by its event ID. None for what is
    not known; a record of the world bible has no time and no entry."""
    from ..memory.series_calendar import first_scene, scene_offset
    from ..memory.series_start import SERIES_START_KIND, read_series_start
    numbers, scenes, snapshots, sources = {}, {}, {}, {}

    def happened(ref):
        if ref.story_id not in scenes:
            book = repo.get_story(ref.story_id, include_trashed=True)
            # The scenes of a book in the trash are not read: the book has no place on the axis either.
            scenes[ref.story_id] = None if book.series_bible else {} if book.trashed_at else {s.id: s for s in repo.list_scenes(ref.story_id)}
        own = scenes[ref.story_id]
        return None if own is None else [ref.story_id, scene_offset(first_scene(own.values()), own.get(ref.scene_id))]

    def of_snapshot(id):
        if id not in snapshots:
            snapshots[id] = found = {}
            data = read_series_start(repo.read_text(id), id)
            for book, item in (data.source.get('calendar') or {}).get('books', {}).items():
                numbers.setdefault(book, item['number'])
            if 'times' in data.source:
                found.update({e.event_id: data.source['times'].get(e.event_id) for e in data.journal.events})
            else:
                for source in data.source['sources']:
                    try:
                        found.update(of_journal(_journal(repo, source['summary_version_id'])))
                    except (KeyError, ValueError, OSError):  # the summary cannot be read any more: its events stay unknown
                        continue
        return snapshots[id]

    def of_event(event):
        id = event.source_version_id
        if id not in sources:
            try:
                ref = repo.get_version(id)
                sources[id] = of_snapshot(id) if ref.kind == SERIES_START_KIND else happened(ref)
            except KeyError:  # a version of a scene in the trash: the other events keep their time
                sources[id] = [None, None]
        found = sources[id]
        return found.get(event.event_id, [None, None]) if isinstance(found, dict) else found

    def of_journal(item):
        return {event.event_id: of_event(event) for event in item.events}
    return {id: time for id, time in of_journal(journal).items() if time is not None}, numbers


def axis_days(stories, story, numbers: dict) -> tuple[int | None, dict]:
    """(place of the book on the series axis in days or None, {book id: {number, start}}) of the books in `numbers`
    {id: the number it was known by}, as they are now; a book in the trash, out of the series or off the axis has no
    start."""
    from ..memory.series_calendar import days
    by_id = {b.id: b for b in _series_books(stories, story)}
    moments = {id: round(days(key)) for id, key in chronology_moments([b for b in by_id.values() if not b.trashed_at]).items()}
    return moments.get(story.id), {id: {'number': by_id[id].series_number if id in by_id else number, 'start': moments.get(id)}
                                   for id, number in numbers.items()}


def calendar_fields(repo, story, journal) -> dict:
    """SERIES-S17: the `times` and `calendar` of a new start snapshot over the start memory `journal`."""
    from ..memory.series_calendar import first_scene, scene_offset
    from ..memory.story_time import is_flashback
    times, known = event_times(repo, journal)
    ids = dict.fromkeys(id for id, _ in times.values() if id)
    own, books = axis_days(repo.list_stories(include_trashed=True), story, {id: known.get(id) for id in ids})
    for id, item in books.items():
        scenes = repo.list_scenes(id) if item['start'] is not None else []  # off the axis the end tells nothing
        offsets = [scene_offset(first_scene(scenes), s) for s in sorted(scenes, key=lambda s: s.position) if not is_flashback(s)]
        # Without the time of the last scene the latest known moment is not the end of the book.
        item['end'] = max(n for n in offsets if n is not None) if offsets and offsets[-1] is not None else None
    return {'times': times, 'calendar': {'own': own, 'books': books}}


def is_legacy_start(data) -> bool:
    """A snapshot taken before 4b: its single source is stored in the single `source_*` fields."""
    return 'source_story_id' in data.source


def _series_books(stories, story):
    return [s for s in stories if s.series_id == story.series_id and s.series_number]


def prequel_ids(books) -> set[str]:
    """Books not in the trash on the chronology axis whose moment is earlier than the moment of some book not in the
    trash with a smaller number. A book off the axis is not a prequel."""
    live = [b for b in books if not b.trashed_at and b.series_number]
    moments = chronology_moments(live)
    by_id = {b.id: b for b in live}
    return {id for id, moment in moments.items()
            if any(other != id and by_id[other].series_number < by_id[id].series_number and moments[other] > moment
                   for other in moments)}


def is_prequel(books, story) -> bool:
    return story.id in prequel_ids(books)


def automatic_sources(stories, story) -> list:
    """The sources of a book's start memory without the author's choice: the main book (the nearest earlier book not in the trash that is not a
    prequel) and the prequels not in the trash between it and the book, by number; [] outside a series or for the first
    book. Without a main book, every earlier prequel."""
    if not story.series_id or not story.series_number:
        return []
    books = _series_books(stories, story)
    prequels = prequel_ids(books)
    earlier = sorted((b for b in books if not b.trashed_at and b.id != story.id and b.series_number < story.series_number),
                     key=lambda b: b.series_number)
    main = next((b for b in reversed(earlier) if b.id not in prequels), None)
    floor = main.series_number if main else 0
    return ([main] if main else []) + [b for b in earlier if b.id in prequels and b.series_number > floor]


def unavailable_sources(stories, story) -> list[dict]:
    """SERIES-S15: the chosen books that cannot be taken now, in the order of the choice: {id, title, number, reason};
    `reason` is 'deleted', 'outside' (left the series or became its bible), 'trashed' or 'later' (its number is no longer
    smaller)."""
    by_id, result = {s.id: s for s in stories}, []
    for id in story.series_sources or []:
        book = by_id.get(id)
        reason = ('deleted' if book is None else
                  'outside' if book.series_id != story.series_id or not book.series_number else
                  'trashed' if book.trashed_at else
                  'later' if book.series_number >= story.series_number else None)
        if reason:
            result.append({'id': id, 'title': book.title if book else None, 'number': book.series_number if book else None,
                           'reason': reason})
    return result


def start_sources(stories, story) -> list:
    """The books a book starts from: those the author chose that can be taken, the earlier ones first (SERIES-S15), else
    `automatic_sources`. The order is the axis when every one of them is on it, otherwise the numbers."""
    if story.series_sources is None:
        return automatic_sources(stories, story)
    lost = {item['id'] for item in unavailable_sources(stories, story)}
    books = _series_books(stories, story)
    chosen = [b for b in books if b.id in story.series_sources and b.id not in lost]
    moments = chronology_moments([b for b in books if not b.trashed_at])
    on_axis = all(b.id in moments for b in chosen)
    return sorted(chosen, key=lambda b: (moments[b.id] if on_axis else (), b.series_number))


def series_bible_source(stories, story):
    """SERIES-BIBLE: the world bible of the book's series, not in the trash; None for the bible itself or outside a series."""
    if not story.series_id or story.series_bible:
        return None
    return next((s for s in stories if s.series_id == story.series_id and s.series_bible and not s.trashed_at), None)


def snapshot_sources(stories, story) -> list:
    """The sources of the book's start snapshot: the world bible first (SERIES-BIBLE), then `start_sources`."""
    bible = series_bible_source(stories, story)
    return ([bible] if bible else []) + start_sources(stories, story)


def series_status(repo, story) -> SeriesStatus | None:
    if story.series_id and story.series_bible:
        if story.trashed_at:  # not a source in the trash, and a trashed story has no context view
            return SeriesStatus('bible')
        view = repo.context_view(story.id)
        return SeriesStatus('bible', summary=book_summary(view, view.story)[1])
    status = _snapshot_status(repo, story)
    if status is not None:
        from ..memory.series_start import read_series_start
        stories = repo.list_stories(include_trashed=True)
        prequel = is_prequel(_series_books(stories, story), story)
        status = replace(status, prequel=prequel)
        if status.state == 'fresh':
            data = read_series_start(repo.read_text(story.series_start_version_id), story.series_start_version_id)
            if prequel and data.decisions is None:
                # A 4a snapshot is read as all past until reviewed; a 4b snapshot taken when the book was not a prequel
                # has the wrong shape and needs a refresh, as does a prequel snapshot of a book that is no prequel now.
                status = replace(status, state='prequel_review' if is_legacy_start(data) else 'source_changed')
            elif not prequel and data.decisions is not None:
                status = replace(status, state='source_changed')
    return status


def start_readiness(repo, series_id: str, number: int) -> SeriesStatus:
    """MANUSCRIPT-IMPORT §4.2: the snapshot status a new book with this number in the series would start with, read only
    (no book exists yet): 'first', 'no_summary' (the source has no memory summary) or 'source_finished'."""
    from types import SimpleNamespace
    candidate = SimpleNamespace(id='', series_id=series_id, series_number=number, series_bible=False,
                                series_start_version_id=None, series_sources=None, trashed_at=None)
    return _snapshot_status(repo, candidate)


def _snapshot_status(repo, story) -> SeriesStatus | None:
    """The snapshot against the current sources: their set, summaries and cards (SERIES-S08)."""
    from ..memory.series_start import read_series_start
    if not story.series_id:
        return None
    snapshot = None
    if story.series_start_version_id:
        snapshot = read_series_start(repo.read_text(story.series_start_version_id), story.series_start_version_id).source
    stories = repo.list_stories(include_trashed=True)
    taken = [item['story_id'] for item in snapshot['sources']] if snapshot else []
    lost = unavailable_sources(stories, story)
    if lost:
        return SeriesStatus('sources_unavailable', unavailable=lost, sources=taken, resolved=snapshot['resolved'] if snapshot else [])
    books = snapshot_sources(stories, story)
    independent = story.series_sources == [] and not books
    if snapshot is None and not books:
        return SeriesStatus('independent' if independent else 'first')
    differ = {}
    if snapshot and (taken != [b.id for b in books] or
                     bool(snapshot['resolved']) and bool(snapshot.get('chosen')) != (story.series_sources is not None)):
        by_id = {s.id: s for s in stories}
        differ = {'sources_differ': True, 'clears': independent, 'current_numbers': [b.series_number for b in books if not b.series_bible],
                  'taken_numbers': [by_id[id].series_number for id in taken if id in by_id and by_id[id].series_number]}
    if not books:
        return SeriesStatus('source_changed', sources=taken, **differ)
    rows, missing = _source_rows(repo, story)
    lead = missing or books[0]
    if snapshot is None:
        return SeriesStatus('no_summary' if missing else 'source_finished', lead.id, lead.series_number)
    if missing:
        return SeriesStatus('source_changed', lead.id, lead.series_number, **differ)
    old = {item['story_id']: item for item in snapshot['sources']}
    changed = [id for _, _, row in rows for id, value in row['card_hashes'].items()
               if row['story_id'] in old and id in old[row['story_id']]['card_hashes']
               and old[row['story_id']]['card_hashes'][id] != value]
    key = ('story_id', 'summary_version_id', 'characters_version_id')
    same = [[item.get(k) for k in key] for item in snapshot['sources']] == [[row[k] for k in key] for _, _, row in rows]
    dated = _calendar_state(stories, story, snapshot, books)
    return SeriesStatus('fresh' if same and not changed and not differ and not dated.get('calendar_differs') else 'source_changed',
                        lead.id, lead.series_number, list(dict.fromkeys(changed)), resolved=snapshot['resolved'],
                        sources=taken, unmarked_cards=_unmarked_cards(repo, story, rows), **differ, **dated)


def _unmarked_cards(repo, story, rows) -> list[str]:
    """SERIES-S19: cards of the book copied from a source before the layers; a refresh tells them into layers."""
    from ..characters.models import load_characters
    if not story.characters_version_id:
        return []
    given = {c.id for book, view, _ in rows if book.characters_version_id
             for c in load_characters(view.read_text(book.characters_version_id)) if c.entries}
    return [c.name for c in load_characters(repo.read_text(story.characters_version_id))
            if c.id in given and c.entries and not any(e.inherited for e in c.entries)]


def met_before(repo, sources: list[str]) -> list[dict]:
    """SERIES-S20: whom the heroes of the source books met there, for the start snapshot: `{a, b, story_id, number, time}`
    with `time` in days from the start of that book. What a source took from its own sources comes along; of a pair
    met in several books the first book in the order of the sources stays."""
    from ..characters.acquaintance import first_meetings
    from ..characters.models import load_characters
    from ..memory.series_calendar import first_scene, scene_offset
    from ..memory.series_start import read_series_start
    from .protagonists import scene_hero
    found, seen = {}, set()

    def walk(id):
        if id in seen:
            return
        seen.add(id)
        try:
            view = repo.context_view(id)
        except KeyError:  # deleted or in the trash: nothing to read there
            return
        book = view.story
        if book.series_start_version_id:
            start = read_series_start(view.read_text(book.series_start_version_id), book.series_start_version_id).source
            for item in start.get('acquaintances') or []:
                found.setdefault(frozenset((item['a'], item['b'])), item)
            if 'acquaintances' not in start:  # a snapshot taken before them
                for source in start['sources']:
                    walk(source['story_id'])
        cards = load_characters(view.read_text(book.characters_version_id)) if book.characters_version_id else []
        scenes = view.list_scenes(id)
        for hero in dict.fromkeys(filter(None, (scene_hero(book, cards, scenes, scene) for scene in scenes))):
            for other, scene in first_meetings(view, scenes, hero).items():
                found.setdefault(frozenset((hero, other)), {'a': hero, 'b': other, 'story_id': id, 'number': book.series_number,
                                                            'time': scene_offset(first_scene(scenes), scene)})
    for id in sources:
        walk(id)
    return list(found.values())


def _calendar_state(stories, story, snapshot: dict, books) -> dict:
    """SERIES-S18: the calendar of the snapshot against the axis now. The marks of the source scenes are not compared."""
    saved = snapshot.get('calendar')
    if saved is None:
        own, places = axis_days(stories, story, {b.id: None for b in books if not b.series_bible})
        return {'calendar_missing': own is not None and any(item['start'] is not None for item in places.values())}
    own, places = axis_days(stories, story, {id: item['number'] for id, item in saved['books'].items()})
    was = {id: {'number': item['number'], 'start': item['start']} for id, item in saved['books'].items()}
    return {'calendar_differs': bool(saved['books']) and (own, places) != (saved['own'], was)}


def chronology(books) -> tuple[list[str], list[str]]:
    """The series axis by `Початок` (SERIES-001): (placed ids by moment and number, outside ids in release order)."""
    books = [b for b in books if b.series_number]  # SERIES-BIBLE: the bible has no number and is off the axis
    ordered = sorted(books, key=lambda item: item.series_number or 0)
    moments = chronology_moments(books)
    placed = sorted(moments, key=lambda id: (moments[id], next(b.series_number for b in ordered if b.id == id)))
    return placed, [item.id for item in ordered if item.id not in placed]


def chronology_moments(books) -> dict[str, tuple[int, int, int]]:
    """Moments of the books on the axis: the first book without a start (by number) is the origin; a start is a time mark
    counted from its anchor, which must be an earlier book of the series already on the axis, so there are no cycles.
    Every other book (a second book without start, a later, missing or off-axis anchor, an offset that is not a time
    mark) is off the axis."""
    from ..memory.story_time import _relative
    ordered = sorted((b for b in books if b.series_number), key=lambda item: item.series_number)
    origin = next((item for item in ordered if not item.series_start), None)
    moments = {}
    if origin is not None:
        moments[origin.series_number] = (0, 0, 0)
        for item in ordered:
            if item is origin or not item.series_start:
                continue
            moment = _relative(item.series_start.offset)
            base = moments.get(item.series_start.anchor)
            if moment is None or base is None or item.series_start.anchor >= (item.series_number or 0):
                continue
            moments[item.series_number] = tuple(a + b for a, b in zip(base, moment.key))
    return {item.id: moments[item.series_number] for item in ordered if item.series_number in moments}
