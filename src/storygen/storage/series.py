"""SERIES storage: the series table (CAS on its revision) and the series fields of a book (CAS on the story revision)."""
import json
from contextlib import contextmanager

from ..domain import RevisionConflict, SeriesStart, Story, new_id
from ..location_entries import ENTRIES_PER_CARD
from ..scene_description import name_key
from ..series_models import Series

SERIES_TITLE_TAKEN = 'Серія з такою назвою вже є'
SERIES_NUMBER_TAKEN = 'Номер {number} у серії вже зайнятий'
SERIES_NOT_EMPTY = 'Серію можна видалити лише без книг, зокрема в кошику'
SERIES_PAIR = 'Серія й номер задаються разом'
SERIES_BIBLE_TAKEN = 'У серії вже є біблія світу'
SERIES_BIBLE_FIELDS = 'Біблія світу має серію, але не має номера й «Початку»'
SERIES_MISSING = 'Серії не знайдено'
CONFLICT = 'Серію вже змінено. Відкрийте її заново.'
STORY_CONFLICT = 'Твір уже змінено. Відкрийте його заново.'


def _rows(db) -> list[Series]:
    return [Series.model_validate_json(r[0]) for r in db.execute('SELECT payload FROM series ORDER BY rowid')]


def _get(db, id) -> Series:
    row = db.execute('SELECT payload FROM series WHERE id=?', (id,)).fetchone()
    if not row:
        raise KeyError(SERIES_MISSING)
    return Series.model_validate_json(row[0])


def _require_title(db, title, own_id=None):
    key = name_key(' '.join(title.split()))
    if any(name_key(s.title) == key and s.id != own_id for s in _rows(db)):
        raise ValueError(SERIES_TITLE_TAKEN)


def _books(db, series_id) -> list[Story]:
    stories = [Story.model_validate_json(r[0]) for r in db.execute('SELECT payload FROM stories')]
    return sorted((s for s in stories if s.series_id == series_id), key=lambda s: s.series_number or 0)


def require_book_slot(db, series_id: str, number: int, story_id: str | None = None) -> None:
    """On an open transaction: the series exists and no other book of it has this number. A book entering the trial
    series takes a place of the trial there (LONG-PROSE-TRIAL), or the list being full refuses it."""
    _get(db, series_id)
    if any(b.series_number == number and b.id != story_id for b in _books(db, series_id)):
        raise ValueError(SERIES_NUMBER_TAKEN.format(number=number))
    if story_id is not None:
        from .long_prose_trial import admit
        admit(db, series_id, story_id)


def list_series(repo) -> list[Series]:
    with repo.db.connection() as db:
        return _rows(db)


def get_series(repo, id) -> Series:
    with repo.db.connection() as db:
        return _get(db, id)


def find_series(repo, title) -> Series | None:
    key = name_key(' '.join(title.split()))
    return next((s for s in list_series(repo) if name_key(s.title) == key), None)


def series_books(repo, id) -> list[Story]:
    """Books of the series in release order, including trashed ones."""
    with repo.db.connection() as db:
        return _books(db, id)


def create_series(repo, title: str, *, trial: bool = False) -> Series:
    """`trial=True` makes the new series the one trial of long prose in the same transaction (LONG-PROSE-TRIAL)."""
    item = Series(id=new_id(), title=title)
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        _require_title(db, item.title)
        db.execute('INSERT INTO series(id,revision,payload) VALUES(?,?,?)', (item.id, item.revision, item.model_dump_json()))
        if trial:
            from datetime import datetime, timezone
            from .long_prose_trial import claim
            claim(db, 'series', item.id, [], datetime.now(timezone.utc))
    return item


def rename_series(repo, id: str, title: str, expected_revision: int) -> Series:
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        item = _get(db, id)
        if item.revision != expected_revision:
            raise RevisionConflict(CONFLICT)
        item = Series(id=item.id, revision=item.revision + 1, title=title, created_at=item.created_at)
        _require_title(db, item.title, own_id=id)
        db.execute('UPDATE series SET revision=?,payload=? WHERE id=?', (item.revision, item.model_dump_json(), id))
    return item


def delete_series(repo, id: str, expected_revision: int) -> None:
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        item = _get(db, id)
        if item.revision != expected_revision:
            raise RevisionConflict(CONFLICT)
        if _books(db, id):
            raise ValueError(SERIES_NOT_EMPTY)
        db.execute('DELETE FROM series WHERE id=?', (id,))


SOURCES_OUTSIDE = 'Книги-джерела вибираються лише для книги серії'
SOURCES_WRONG = 'Книга-джерело має бути книгою цієї серії з меншим номером, не в кошику'
KEEP = object()  # `set_story_series(sources=KEEP)`: the author's choice stays as it is


def _checked_sources(sources, books, story, number, stored):
    """SERIES-S15: a choice to store. A book chosen before stays even when it cannot be taken now (its state says so);
    every other one must be an earlier book of the series, not in the trash."""
    if sources is None:
        return None
    earlier = {b.id for b in books if b.series_number and b.series_number < number and not b.trashed_at and b.id != story.id}
    if len(set(sources)) != len(sources) or not set(sources) <= earlier | set(stored or []):
        raise ValueError(SOURCES_WRONG)
    return list(sources)


def set_story_series(repo, story_id: str, series_id: str | None, number: int | None, start: SeriesStart | None,
                     expected_revision: int, *, bible: bool = False, sources=KEEP) -> Story:
    """Put the book into a series, change its number or `Початок`, or take it out (all three None). Entering a series
    takes the start snapshot when the book has sources with a summary (SERIES, Task 3). `bible=True` makes the story the
    series' world bible (SERIES-BIBLE): a series without number or start, one per series, never a snapshot. `sources` is the author's choice of
    the books it starts from (SERIES-S15): None is automatic, [] none; another series starts without a choice."""
    if bible:
        if series_id is None or number is not None or start is not None:
            raise ValueError(SERIES_BIBLE_FIELDS)
    elif (series_id is None) != (number is None) or (series_id is None and start is not None):
        raise ValueError(SERIES_PAIR)
    if sources is not KEEP and (bible or series_id is None):
        raise ValueError(SOURCES_OUTSIDE)
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        story = repo._active_story(db, story_id)
        if story.revision != expected_revision:
            raise RevisionConflict(STORY_CONFLICT)
        # A bible that becomes a book enters the series as a book: it takes its snapshot (SERIES-BIBLE).
        entering = series_id is not None and (story.series_id != series_id or story.series_bible != bible)
        if series_id is not None:
            _require_not_trial_book(db, story_id, series_id)
        if series_id is not None and bible:
            _get(db, series_id)
            if any(b.series_bible and b.id != story_id for b in _books(db, series_id)):
                raise ValueError(SERIES_BIBLE_TAKEN)
            from .long_prose_trial import admit_bible
            admit_bible(db, series_id, story_id)
        elif series_id is not None:
            require_book_slot(db, series_id, number, story_id)
        update = {'series_id': series_id, 'series_number': number, 'series_start': start, 'series_bible': bible,
                  'revision': story.revision + 1}
        if series_id is None or entering or bible:
            update['series_start_version_id'] = None
            update['series_sources'] = None
        if sources is not KEEP:
            update['series_sources'] = _checked_sources(sources, _books(db, series_id), story, number,
                                                        None if entering else story.series_sources)
        story = story.model_copy(update=update)
        repo._save_story(db, story)
    if entering and not bible:
        from ..book.series import snapshot_sources
        if snapshot_sources(repo.list_stories(include_trashed=True), story):
            return take_snapshot_if_ready(repo, story.id)
    return story


NO_SOURCE = 'Попередня книга ще не має підсумку'
SOURCES_LOST = 'Вибраних книг зараз немає серед попередніх: {names}'
CARD_NAME_CLASH = 'Картки з тими самими іменами вже є в книзі: {names}'
CARD_SKIPPED = 'Не додано картки, однойменні з картками книги: {names}'
CARD_CHANGED = 'Картки змінилися в попередній книзі й не перезаписані: {names}'
PLACES_FULL = f'У місцях уже по {ENTRIES_PER_CARD} відомостей, тож не всю обстановку додано: {{names}}'


def _copy_cards(repo, story, view, source, refuse=True):
    """Copy the source cards into the book: same card and entry IDs, «from scene» entries become timeless, citations move
    onto a new source_characters version of the book. Cards already in the book by ID stay as they are; a card with the
    name of a book card under another ID refuses the copy (`refuse`) or is skipped and named (a refresh). Returns
    (cards version id or None, names skipped)."""
    from ..characters.models import load_characters
    from ..scene_description import name_key
    if not source.characters_version_id:
        return story.characters_version_id, []
    cards = load_characters(view.read_text(source.characters_version_id))
    own = load_characters(repo.read_text(story.characters_version_id)) if story.characters_version_id else []
    own_ids = {c.id for c in own}
    by_name = {name_key(c.name): c for c in own}
    clash = [c.name for c in cards if c.id not in own_ids and name_key(c.name) in by_name]
    if clash and refuse:
        raise ValueError(CARD_NAME_CLASH.format(names=', '.join(clash)))
    added = [c for c in cards if c.id not in own_ids and name_key(c.name) not in by_name]
    if not added:
        return story.characters_version_id, clash
    quotes = list(dict.fromkeys(s.quote for c in added for e in c.entries for s in e.sources))
    text_id = repo.save_version(story.id, None, 'source_characters', '\n'.join(quotes), []).id if quotes else None
    copied = []
    for c in added:
        entries = []
        for e in c.entries:
            entry = json.loads(e.model_dump_json())
            if entry['availability'] == 'from_scene':
                entry['availability'], entry['available_from_scene_id'] = 'timeless', None
            entry['sources'] = [{**s, 'version_id': text_id} for s in entry['sources']]
            entries.append(entry)
        copied.append({**json.loads(c.model_dump_json()), 'entries': entries})
    merged = [json.loads(c.model_dump_json()) for c in own] + copied
    load_characters(json.dumps(merged, ensure_ascii=False))
    saved = repo.save_version(story.id, None, 'character_cards', json.dumps(merged, ensure_ascii=False), [text_id] if text_id else [])
    repo.publish_story_material(story.id, 'characters_version_id', saved.id, repo.get_story(story.id).revision)
    return saved.id, clash


def take_snapshot(repo, story_id: str, expected_revision: int) -> Story:
    """Take (or retake) the start snapshot: the start memory of the book (the summary journal of the main book merged
    with the prequels between, SERIES-S08) as scene 0 and a copy of the sources' cards."""
    return _snapshot(repo, story_id, expected_revision, refuse=True)[0]


def refresh_snapshot(repo, story_id: str, expected_revision: int) -> tuple[Story, list[str], dict[str, int]]:
    """«Оновити з попередньої книги»: a new snapshot from the current summary of the source. Cards: those missing by ID
    and by name are added; same-name cards under another ID and cards changed in the source since the last snapshot are
    named in the warnings, never overwritten. Places: missing cards and setting never given before are added. Without a
    snapshot it is the first snapshot; a book that became independent loses its snapshot (SERIES-S16). Returns the book, the warnings and the summary of the places {cards, entries,
    conflicts, scenes}."""
    from ..characters.models import load_characters
    from ..book.series import card_hash, series_status
    from ..memory.series_start import read_series_start
    story = repo.get_story(story_id)
    if not story.series_start_version_id:
        story, _, _, copied = _snapshot(repo, story_id, expected_revision, refuse=True)
        return story, _places_full(copied), copied.summary
    if series_status(repo, story).clears:
        return _drop_start(repo, story_id, expected_revision), [], {'cards': 0, 'entries': 0, 'conflicts': 0, 'scenes': 0}
    old = read_series_start(repo.read_text(story.series_start_version_id), story.series_start_version_id).source
    old_hashes = {item['story_id']: item['card_hashes'] for item in old['sources']}
    story, clash, sources, copied = _snapshot(repo, story_id, expected_revision, refuse=False)
    warnings = [CARD_SKIPPED.format(names=', '.join(clash))] if clash else []
    changed = []
    for item in sources:
        hashes = old_hashes.get(item['story_id'], {})
        if item['characters_version_id']:
            changed += [c.name for c in load_characters(repo.read_text(item['characters_version_id']))
                        if c.id in hashes and hashes[c.id] != card_hash(c) and c.name not in changed]
    if changed:
        warnings.append(CARD_CHANGED.format(names=', '.join(changed)))
    return story, warnings + _places_full(copied), copied.summary


def _drop_start(repo, story_id: str, expected_revision: int) -> Story:
    """SERIES-S16: the book points at no snapshot; the copied cards and places stay, some may hold the author's edits."""
    with repo.write_transaction() as db:
        story = repo.story_in_transaction(db, story_id)
        if story.revision != expected_revision:
            raise RevisionConflict(STORY_CONFLICT)
        story = story.model_copy(update={'series_start_version_id': None, 'revision': story.revision + 1})
        repo._save_story(db, story)
    return story


def _places_full(copied) -> list[str]:
    return [PLACES_FULL.format(names=', '.join(copied.full))] if copied.full else []


def _snapshot(repo, story_id, expected_revision, refuse):
    from ..book.series import _series_books, calendar_fields, is_prequel, start_memory, unavailable_sources
    from ..memory.series_start import inherit_journal, series_start_payload
    from .series_locations import copy_locations, correspondence, start_field
    story = repo.get_story(story_id)
    if story.revision != expected_revision:
        raise RevisionConflict(STORY_CONFLICT)
    lost = unavailable_sources(repo.list_stories(include_trashed=True), story)
    if lost:
        raise ValueError(SOURCES_LOST.format(names=', '.join(item['title'] or item['id'] for item in lost)))
    memory = start_memory(repo, story)
    if memory is None or memory.missing is not None:
        raise ValueError(NO_SOURCE)
    text, inherited = inherit_journal(memory.journal, memory.texts)
    carried = _current_decisions(repo, story)
    prequel = is_prequel(_series_books(repo.list_stories(include_trashed=True), story), story)
    clash = _card_clash(repo, story, memory.sources)
    if clash and refuse:  # before any copy: a refused first snapshot leaves the book's cards as they were
        raise ValueError(CARD_NAME_CLASH.format(names=', '.join(clash)))
    cards_id = story.characters_version_id
    # A card with an ID or a name already copied is skipped, and so is a setting: books the author chose are copied from
    # the later one back, as their memory is merged, the world bible still first (SERIES-S15).
    copy_ids = [item['story_id'] for item in memory.sources]
    if story.series_sources is not None:
        bibles = [id for id in copy_ids if repo.get_story(id).series_bible]
        copy_ids = bibles + [id for id in reversed(copy_ids) if id not in bibles]
    for id in copy_ids:
        source = repo.get_story(id)
        cards_id, _ = _copy_cards(repo, repo.get_story(story_id), repo.context_view(source.id), source, refuse=False)
    fields = {'sources': memory.sources, 'resolved': memory.resolved, 'characters_version_id': cards_id}
    if story.series_sources is not None:
        fields['chosen'] = True
    fields.update(calendar_fields(repo, story, memory.journal))  # SERIES-S17
    if memory.sources and repo.get_story(memory.sources[0]['story_id']).series_bible:
        fields['bible_keys'] = memory.bible_keys  # SERIES-BIBLE: the records the current bible gave this snapshot
    if prequel:
        current_keys = _keys(inherited)
        bible_keys = set(memory.bible_keys)
        # SERIES-BIBLE: the world precedes every book, so a bible record is always the past of a prequel.
        decisions = {key: 'past' if key in bible_keys else carried.get(key, 'future') for key in current_keys}
        fields['origins'] = {key: memory.origins.get(key) for key in current_keys}
    copied = None

    def build(db) -> str:
        nonlocal copied
        own = repo.story_in_transaction(db, story_id)
        copied = copy_locations(db, story_id, copy_ids, start_field(repo, own, 'given'))
        optional = {'places': correspondence(repo, db, own, copy_ids, inherited), 'given': copied.given}
        fields.update({name: value for name, value in optional.items() if value})
        return _prequel_payload(text, inherited, decisions, fields) if prequel else series_start_payload(text, inherited, fields)
    return _save_start(repo, story_id, None, build), clash, memory.sources, copied


def _card_clash(repo, story, sources) -> list[str]:
    """Names of source cards that clash with the book's own cards: the same name_key under another ID."""
    from ..characters.models import load_characters
    from ..scene_description import name_key
    own = load_characters(repo.read_text(story.characters_version_id)) if story.characters_version_id else []
    own_ids, own_names = {c.id for c in own}, {name_key(c.name) for c in own}
    clash = []
    for item in sources:
        if item['characters_version_id']:
            clash += [c.name for c in load_characters(repo.read_text(item['characters_version_id']))
                      if c.id not in own_ids and name_key(c.name) in own_names and c.name not in clash]
    return clash


def _keys(journal) -> list[str]:
    from ..memory.journal import replay_memory
    from ..memory.merge import _key
    return list(dict.fromkeys(_key(e) for e in replay_memory(journal).values()))


def _prequel_payload(text, journal, decisions, fields) -> str:
    """The payload of a prequel's snapshot: the journal and text of the past keys, the future records, the decisions
    and the whole start memory (to move a key between past and future without rebuilding from the sources)."""
    from ..memory.series_start import prequel_split, series_start_payload
    kept_text, kept, future = prequel_split(text, journal, decisions, fields.get('origins') or {}, fields.get('times'))
    return series_start_payload(kept_text, kept, {
        **fields, 'decisions': decisions, 'future': future,
        'start_memory': {'text': text, 'journal': json.loads(journal.model_dump_json())}})


def _save_start(repo, story_id, expected_revision, build) -> Story:
    """A new series_start version of the book and the book pointing at it (CAS on the story revision when given), in one
    transaction with what `build(db)`, which gives the payload, writes: the copied places and the snapshot that remembers
    them stand or fall together. The snapshot has no inputs: its memory does not depend on the cards of the book (#684)."""
    start = None
    try:
        with repo.write_transaction() as db:
            current = repo.story_in_transaction(db, story_id)
            if expected_revision is not None and current.revision != expected_revision:
                raise RevisionConflict(STORY_CONFLICT)
            start = repo.save_version_in_transaction(db, story_id, 'series_start', build(db), [])
            current = current.model_copy(update={'series_start_version_id': start.id, 'revision': current.revision + 1})
            repo._save_story(db, current)
    except BaseException:
        if start is not None:
            repo.discard_unregistered_version(start)
        raise
    return current


def _whole_start(repo, story):
    """(snapshot data, text and journal of the whole start memory with the marker as source): a prequel snapshot
    keeps it apart; any other snapshot is whole."""
    from ..memory.journal import MemoryJournal
    from ..memory.series_start import read_series_start
    raw = repo.read_text(story.series_start_version_id)
    data = read_series_start(raw, story.series_start_version_id)
    whole = data.source.get('start_memory') or json.loads(raw)
    return data, whole['text'], MemoryJournal.model_validate(whole['journal'])


def _current_decisions(repo, story) -> dict:
    """The decisions of the book's snapshot to carry into a new one: stored ones, every key past for a 4a snapshot
    (read as all past); {} without a snapshot or for a snapshot taken when the book was not a prequel."""
    if not story.series_start_version_id:
        return {}
    from ..book.series import is_legacy_start
    data, _, journal = _whole_start(repo, story)
    if data.decisions is not None:
        return data.decisions
    return {key: 'past' for key in _keys(journal)} if is_legacy_start(data) else {}


NO_SNAPSHOT = 'Книга ще не має знімка старту серії'
NOT_PREQUEL = 'Позначки «минуле» і «майбутнє» ставляться лише для приквела'
BIBLE_IS_PAST = 'Факти біблії світу завжди «минуле» приквела'
UNKNOWN_KEYS = 'Цих записів немає в стартовій пам’яті: {keys}'
BAD_DECISION = 'Позначка має бути «past» або «future»'
CATEGORY_ORDER = ('facts', 'character_states', 'open_threads', 'timeline')


def start_facts(repo, story_id: str) -> list[dict]:
    """The records of the book's start memory with their source book and decision (SERIES-S09), by category, then text."""
    from ..memory.journal import replay_memory
    from ..memory.merge import _key
    story = repo.get_story(story_id)
    if not story.series_start_version_id:
        raise ValueError(NO_SNAPSHOT)
    data, _, journal = _whole_start(repo, story)
    origins = data.source.get('origins') or {}
    first = (data.source['sources'] or [{}])[0].get('story_id')
    bible = set(data.source.get('bible_keys') or [])
    rows = [{'key': _key(e), 'category': e.category, 'text': e.text, 'character_ids': list(e.character_ids),
             'story_id': origins.get(_key(e), first), 'bible': _key(e) in bible,
             'decision': (data.decisions or {}).get(_key(e), 'future') if data.decisions is not None else 'past'}
            for e in replay_memory(journal).values()]
    order = {name: i for i, name in enumerate(CATEGORY_ORDER)}
    return sorted(rows, key=lambda row: (order.get(row['category'], len(order)), row['text']))


def save_decisions(repo, story_id: str, decisions: dict[str, str], expected_revision: int) -> Story:
    """New decisions of a prequel's snapshot: a new series_start version with the same sources and the journal of the
    past keys; the memory of the book's first scenes becomes stale through the snapshot dependency."""
    from ..book.series import _series_books, is_prequel
    story = repo.get_story(story_id)
    if story.revision != expected_revision:
        raise RevisionConflict(STORY_CONFLICT)
    if not story.series_start_version_id:
        raise ValueError(NO_SNAPSHOT)
    if not is_prequel(_series_books(repo.list_stories(include_trashed=True), story), story):
        raise ValueError(NOT_PREQUEL)
    if any(value not in ('past', 'future') for value in decisions.values()):
        raise ValueError(BAD_DECISION)
    data, text, journal = _whole_start(repo, story)
    keys = _keys(journal)
    unknown = [key for key in decisions if key not in keys]
    if unknown:
        raise ValueError(UNKNOWN_KEYS.format(keys=', '.join(unknown)))
    if any(decisions.get(key) == 'future' for key in data.source.get('bible_keys') or []):
        raise ValueError(BIBLE_IS_PAST)
    merged = {**_current_decisions(repo, story), **decisions}
    first = (data.source['sources'] or [{}])[0].get('story_id')
    fields = {'sources': data.source['sources'], 'resolved': data.source['resolved'],
              'characters_version_id': data.source.get('characters_version_id'),
              'origins': data.source.get('origins') or {key: first for key in keys}}
    if 'bible_keys' in data.source:
        fields['bible_keys'] = data.source['bible_keys']  # SERIES-BIBLE: kept, so a later «future» is still refused
    fields.update({name: data.source[name] for name in ('places', 'given', 'chosen', 'times', 'calendar') if name in data.source})
    return _save_start(repo, story_id, expected_revision, lambda db: _prequel_payload(text, journal, merged, fields))


def take_snapshot_if_ready(repo, story_id: str) -> Story:
    """On entering a series: take the snapshot when the source book has a summary and no card clashes; otherwise leave
    the book without one (its status explains why)."""
    story = repo.get_story(story_id)
    try:
        return take_snapshot(repo, story_id, story.revision)
    except ValueError:
        return repo.get_story(story_id)


SERIES_LINES_INVALID = 'Рядки «Серія:», «Номер:» і «Початок:» не розпізнано; книгу не додано до серії.'
SERIES_BIBLE_PLAN_TAKEN = SERIES_BIBLE_TAKEN + '; твір не додано до серії.'
SERIES_CREATED = 'Створено нову серію «{title}»'


def enter_series_from_plan(repo, story_id: str, lines, invalid: bool) -> list[str]:
    """The plan preamble: find the series by title (or create it) and put the book in with its number and start. A
    taken number or unparsed lines give a warning and leave the book's series fields as they are."""
    if invalid:
        return [SERIES_LINES_INVALID]
    if lines is None:
        return []
    item = find_series(repo, lines.title)
    if lines.bible and item and any(b.series_bible and b.id != story_id for b in series_books(repo, item.id)):
        return [SERIES_BIBLE_PLAN_TAKEN]
    if not lines.bible and item and any(b.series_number == lines.number and b.id != story_id
                                        for b in series_books(repo, item.id)):
        return [SERIES_NUMBER_TAKEN.format(number=lines.number) + '; книгу не додано до серії.']
    notes = []
    try:
        if item is None:
            item = create_series(repo, lines.title)
            notes.append(SERIES_CREATED.format(title=item.title))
        set_story_series(repo, story_id, item.id, lines.number, lines.start, repo.get_story(story_id).revision,
                         bible=lines.bible)
    except ValueError as error:
        return notes + [str(error)]
    return notes


def create_bible(repo, series_id: str, title: str, writing_mode: str | None = None) -> Story:
    """«Нова біблія світу»: a new story that is the series' world bible (SERIES-BIBLE). `writing_mode` is the caller's
    (the series routes pass the route's mode); none gives a story's default, as without a route."""
    from ..domain import StoryCreate
    if any(b.series_bible for b in series_books(repo, series_id)):
        raise ValueError(SERIES_BIBLE_TAKEN)
    story = repo.create_story(StoryCreate(title=title, writing_mode=writing_mode))
    with _no_orphan(repo, story.id):
        return set_story_series(repo, story.id, series_id, None, None, story.revision, bible=True)


def create_book(repo, series_id: str, title: str, writing_mode: str | None = None) -> Story:
    """«Нова книга серії»: a new story with the next free number; the snapshot follows when the source has a summary.
    `writing_mode` as in `create_bible`."""
    from ..domain import StoryCreate
    books = series_books(repo, series_id)
    _require_trial_place(repo, series_id)  # before the story exists: a refused book leaves no orphan
    number = max((b.series_number or 0 for b in books), default=0) + 1
    story = repo.create_story(StoryCreate(title=title, writing_mode=writing_mode))
    with _no_orphan(repo, story.id):
        return set_story_series(repo, story.id, series_id, number, None, story.revision)


@contextmanager
def _no_orphan(repo, story_id: str):
    """A new story the series refused in its transaction (a concurrent book took the place, the trial bible is taken)
    is removed again: it is an empty row no one has seen, and a refusal must leave no orphan (LONG-PROSE-TRIAL)."""
    try:
        yield
    except BaseException:
        with repo.db.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT payload FROM stories WHERE id=?', (story_id,)).fetchone()
            if row is not None and Story.model_validate_json(row[0]).series_id is None and                     db.execute('SELECT 1 FROM scenes WHERE story_id=? LIMIT 1', (story_id,)).fetchone() is None:
                db.execute('DELETE FROM stories WHERE id=?', (story_id,))
        raise


def _require_not_trial_book(db, story_id: str, series_id: str) -> None:
    """LONG-PROSE-TRIAL: a book the trial covers enters no other series (as a book or a bible), so one trial never
    carries long prose into a second series; the trial book of `kind=story` stays alone."""
    from .. import build_edition
    if build_edition.current().long_prose:
        return
    from ..book.guard import TRIAL_BOOK_ALONE
    from .long_prose_trial import covers, read_trial
    item = read_trial(db)
    if covers(item, story_id) and not (item.kind == 'series' and item.id == series_id):
        raise ValueError(TRIAL_BOOK_ALONE)


def _require_trial_place(repo, series_id: str) -> None:
    from .. import build_edition
    if build_edition.current().long_prose:
        return
    from ..book.guard import TRIAL_SERIES_FULL
    from .long_prose_trial import MAX_BOOKS, trial
    item = trial(repo)
    if item is not None and item.kind == 'series' and item.id == series_id and len(item.books) >= MAX_BOOKS:
        raise ValueError(TRIAL_SERIES_FULL)
