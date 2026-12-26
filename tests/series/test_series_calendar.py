"""SERIES-S17, SERIES-S18: how long before the scene the events of earlier books happened (neutral examples)."""
import json

import pytest

from storygen.application.writing_context import writing_context
from storygen.book.series import series_status
from storygen.domain import SceneCreate, StoryCreate
from storygen.generation.audit_context import build_audit_context
from storygen.generation.context import build_context, memory_projection
from storygen.generation.dependencies import save_manual_draft
from storygen.generation.literary_context import _memory
from storygen.memory.journal import MemoryJournal, _add_event
from storygen.memory.series_calendar import elapsed_text, first_scene, scene_offset
from storygen.memory.series_start import read_series_start
from storygen.series_models import SeriesStart
from storygen.storage import series as store
from storygen.storage.links import link_state
from storygen.storage.repository import Repository
from storygen.storage.snapshots import compare_snapshot
from tests.generation.test_audit_context import auditor
from tests.memory.test_core_review import role
from tests.series.helpers import card, memory, prose, publish_cards
from tests.series.test_series_memory import write_brief, write_scene_memory

HEADER = 'КАЛЕНДАР СЕРІЇ — ВІДНОСНО ЦІЄЇ СЦЕНИ'
NOTE = 'Проміжки наближені. Називай строк, лише коли він потрібен сцені, і не вигадуй іншого. Де час невідомий, строку не називай.'


def written(repo, title, marks, *, hero='A', language='uk', flashbacks=()):
    """A finished book: a scene per «Початок:» mark (None is no mark), each with a fact «{title}: подія N»; the first
    scene also has a state, clothing, a thread and a timeline event of the hero."""
    story = repo.create_story(StoryCreate(title=title, language=language))
    scenes = [repo.create_scene(story.id, SceneCreate(title=f'Сцена {n}', character_ids=[], flashback=n in flashbacks,
                                                      beats=f'Початок: {mark}' if mark else 'План.'))
              for n, mark in enumerate(marks, 1)]
    publish_cards(repo, story, [card(hero, f'Герой {hero}')])
    past = MemoryJournal(schema_version=3)
    for n, scene in enumerate(scenes, 1):
        p = prose(repo, scene, f'{title}: подія {n}. {title}: стан. {title}: плащ. {title}: лінія. {title}: час.')
        events = [_add_event('facts', f'{title}: подія {n}', p.id, f'{title}: подія {n}.', 0)]
        if n == 1:
            events += [_add_event('character_states', f'{title}: стан', p.id, f'{title}: стан.', 1, [hero]),
                       _add_event('character_states', f'{title}: плащ', p.id, f'{title}: плащ.', 2, [hero], slot='clothing'),
                       _add_event('open_threads', f'{title}: лінія', p.id, f'{title}: лінія.', 3),
                       _add_event('timeline', f'{title}: час', p.id, f'{title}: час.', 4)]
        past = memory(repo, scene, past, events)
    return repo.get_story(story.id)


def put(repo, story, item, number, start=None, **choice):
    mark = SeriesStart(offset=start, anchor=1) if start else None
    return store.set_story_series(repo, story.id, item.id, number, mark, repo.get_story(story.id).revision, **choice)


def third_book(repo, item, start, sources, marks, *, cast=('A',), language='uk'):
    story = repo.create_story(StoryCreate(title='В', language=language))
    scenes = [repo.create_scene(story.id, SceneCreate(title=f'Сцена {n}', beats=f'Початок: {mark}' if mark else 'План.',
                                                      character_ids=list(cast))) for n, mark in enumerate(marks, 1)]
    story = put(repo, story, item, 3, start, sources=[s.id for s in sources])
    return story, [repo.get_scene(s.id) for s in scenes]


def saga(tmp_path, *, starts=(None, 'Рік 2', 'Рік 2, Місяць 4'), first=('день 1', 'місяць 6'), second=('день 1', 'день 60'),
         third=('день 1', 'день 11'), language='uk', cast=('A',)):
    """Book 1, book 2 two years later, and book 3 three months after its start, taking the memory of both."""
    repo = Repository(tmp_path)
    item = store.create_series(repo, 'Сага')
    a = put(repo, written(repo, 'А', first, language=language), item, 1, starts[0])
    b = put(repo, written(repo, 'Б', second, hero='B', language=language), item, 2, starts[1], sources=[])
    c, scenes = third_book(repo, item, starts[2], (a, b), third, cast=cast, language=language)
    return repo, item, (a, b, c), scenes


def source(repo, story):
    id = repo.get_story(story.id).series_start_version_id
    return read_series_start(repo.read_text(id), id).source


def by_text(repo, story):
    """{event text: its time} of the book's snapshot."""
    id = repo.get_story(story.id).series_start_version_id
    data = read_series_start(repo.read_text(id), id)
    return {e.text: data.source['times'].get(e.event_id) for e in data.journal.events}


def projection(repo, scene, **options):
    scene = repo.get_scene(scene.id)
    view = repo.context_view(scene.story_id)
    story = view.get_story(scene.story_id)
    return memory_projection(view, story, view.get_scene(scene.id), view.list_scenes(story.id), story.language, **options)[-1]


def line(text, part):
    [found] = [row for row in text.splitlines() if part in row]
    return found


def without(repo, story, *names):
    """The book's snapshot as taken before the calendar: the same version of the journal without the fields."""
    story = repo.get_story(story.id)
    data = json.loads(repo.read_text(story.series_start_version_id))
    payload = json.dumps({k: v for k, v in data.items() if k not in names}, ensure_ascii=False)
    return store._save_start(repo, story.id, None, lambda db: payload)


def refresh(repo, story):
    return store.refresh_snapshot(repo, story.id, repo.get_story(story.id).revision)


# --- the distance in words

@pytest.mark.parametrize('days,uk,en', [
    (0, 'того ж дня', 'the same day'), (1, '~1 дн. тому', '~1 d ago'), (59, '~59 дн. тому', '~59 d ago'),
    (60, '~2 міс. тому', '~2 mo ago'), (335, '~11 міс. тому', '~11 mo ago'), (365, '~1 р. тому', '~1 yr ago'),
    (396, '~1 р. 1 міс. тому', '~1 yr 1 mo ago'), (731, '~2 р. тому', '~2 yr ago'), (-1, 'через ~1 дн.', 'in ~1 d'),
    (-1826, 'через ~5 р.', 'in ~5 yr')])
def test_the_distance_in_words(days, uk, en):
    assert (elapsed_text(days, 'uk'), elapsed_text(days, 'en')) == (uk, en)


@pytest.mark.parametrize('first,scene,expected', [
    ('день 1', 'день 11', 10), ('день 1, 20:00', 'день 2, 01:00', 1), ('Рік 5, День 1', 'Рік 6, День 1', 365),
    ('місяць 3', 'місяць 4, день 1', 31), ('день 1', 'день -19', -20), ('28.02.2024, 10:00', '1.3.2024, 09:00', 2),
    ('день 1', '1.3.2024, 10:00', None), ('31.02.2024, 10:00', '1.3.2024, 10:00', None), ('день 1', 'тиждень 2', None),
    ('Рік 5, День 1', 'день 2', None), ('Рік 5', 'місяць 3', None), ('місяць 3, день 1', 'день 5', None),
    ('невідомо', 'день 2', None), ('день 1', 'невідомо', None), (None, 'день 2', None)])
def test_the_days_from_the_first_scene(tmp_path, first, scene, expected):
    repo = Repository(tmp_path)
    story = written(repo, 'А', (first, scene))
    scenes = repo.list_scenes(story.id)
    assert scene_offset(first_scene(scenes), scenes[1]) == expected


def test_a_flashback_is_not_the_start_of_the_book(tmp_path):
    repo = Repository(tmp_path)
    story = written(repo, 'А', ('день -30', 'день 1', 'день 3'), flashbacks=(1,))
    scenes = repo.list_scenes(story.id)
    assert [scene_offset(first_scene(scenes), s) for s in scenes] == [-31, 0, 2]


# --- the snapshot

def test_the_snapshot_keeps_the_time_of_every_record_and_the_places_of_the_books(tmp_path):
    repo, _, (a, b, c), _ = saga(tmp_path)
    times = by_text(repo, c)
    assert (times['А: подія 1'], times['А: подія 2']) == ([a.id, 0], [a.id, 182])
    assert (times['Б: подія 1'], times['Б: подія 2']) == ([b.id, 0], [b.id, 59])
    assert source(repo, c)['calendar'] == {'own': 852, 'books': {a.id: {'number': 1, 'start': 0, 'end': 182},
                                                                 b.id: {'number': 2, 'start': 730, 'end': 59}}}


def chain(tmp_path):
    """Book 2 continues book 1, book 3 takes only book 2: the records of book 1 reach it through book 2's snapshot."""
    repo = Repository(tmp_path)
    item = store.create_series(repo, 'Сага')
    a = put(repo, written(repo, 'А', ('день 1', 'день 5')), item, 1)
    b = repo.create_story(StoryCreate(title='Б'))
    scene = repo.create_scene(b.id, SceneCreate(title='Сцена 1', beats='Початок: день 1', character_ids=[]))
    b = put(repo, b, item, 2, 'Рік 1')
    return repo, item, a, b, scene


def close(repo, story, scene):
    id = repo.get_story(story.id).series_start_version_id
    past = read_series_start(repo.read_text(id), id).journal
    p = prose(repo, scene, 'Б: подія.')
    memory(repo, scene, past, [_add_event('facts', 'Б: подія', p.id, 'Б: подія.', 0)])


@pytest.mark.parametrize('old', [False, True])
def test_a_record_keeps_its_own_book_through_the_snapshot_of_the_next(tmp_path, old):
    repo, item, a, b, scene = chain(tmp_path)
    b = {False: lambda: b, True: lambda: without(repo, b, 'times', 'calendar')}[old]()
    close(repo, b, scene)
    c, scenes = third_book(repo, item, 'Рік 3', (b,), ('день 1',))
    times = by_text(repo, c)
    assert (times['А: подія 2'], times['Б: подія']) == ([a.id, 4], [b.id, 0])
    text = projection(repo, scenes[0]).text
    assert line(text, 'А: подія 2') == '— [кн. 1, ~3 р. тому] А: подія 2'
    assert line(text, 'Б: подія') == '— [кн. 2, ~2 р. тому] Б: подія'


def test_a_record_whose_summary_cannot_be_read_is_of_an_earlier_book(tmp_path):
    repo, item, a, b, scene = chain(tmp_path)
    b = without(repo, b, 'times', 'calendar')
    data = json.loads(repo.read_text(b.series_start_version_id))
    data['sources'][0]['summary_version_id'] = 'gone'
    b = store._save_start(repo, b.id, None, lambda db: json.dumps(data, ensure_ascii=False))
    close(repo, b, scene)
    c, scenes = third_book(repo, item, 'Рік 3', (b,), ('день 1',))
    assert by_text(repo, c)['А: подія 1'] == [None, None]
    assert line(projection(repo, scenes[0]).text, 'А: подія 1') == '— [раніша книга, час невідомий] А: подія 1'


def test_a_source_book_in_the_trash_has_no_time(tmp_path):
    repo, item, a, b, scene = chain(tmp_path)
    close(repo, b, scene)
    repo.set_story_trashed(a.id, repo.get_story(a.id).revision, False)
    c, scenes = third_book(repo, item, 'Рік 3', (b,), ('день 1',))
    assert source(repo, c)['calendar']['books'][a.id] == {'number': 1, 'start': None, 'end': None}
    assert line(projection(repo, scenes[0]).text, 'А: подія 1') == '— [кн. 1, час невідомий] А: подія 1'


# --- the marks of the records

def test_every_record_of_an_earlier_book_has_its_time(tmp_path):
    repo, _, _, scenes = saga(tmp_path)
    text = projection(repo, scenes[0]).text
    assert line(text, 'А: подія 1') == '— [кн. 1, ~2 р. 4 міс. тому] А: подія 1'
    assert line(text, 'А: подія 2') == '— [кн. 1, ~1 р. 10 міс. тому] А: подія 2'
    assert line(text, 'А: стан') == '— [кн. 1, ~2 р. 4 міс. тому] А: стан'
    assert line(text, 'А: лінія') == '— [кн. 1, ~2 р. 4 міс. тому] А: лінія'
    assert line(text, 'А: час') == '— [кн. 1, ~2 р. 4 міс. тому] А: час'
    assert line(text, 'Б: подія 1') == '— [кн. 2, ~4 міс. тому] Б: подія 1'
    assert 'Сцена 0' not in text


def test_the_core_line_ends_with_the_time(tmp_path):
    repo, _, _, scenes = saga(tmp_path)
    assert line(projection(repo, scenes[0]).text, 'А: плащ').endswith('А: плащ [кн. 1, ~2 р. 4 міс. тому]')


def test_the_marks_in_english(tmp_path):
    repo, _, _, scenes = saga(tmp_path, language='en')
    assert line(projection(repo, scenes[0]).text, 'А: подія 1') == '— [book 1, ~2 yr 4 mo ago] А: подія 1'


def test_a_later_scene_is_further_from_the_same_event(tmp_path):
    repo, _, _, scenes = saga(tmp_path, starts=(None, 'Рік 2', 'Рік 2, День 70'))
    write_brief(repo, scenes[0])
    prose(repo, scenes[0], 'В: подія.')
    write_scene_memory(repo, repo.get_scene(scenes[0].id))
    assert line(projection(repo, scenes[0]).text, 'Б: подія 2') == '— [кн. 2, ~11 дн. тому] Б: подія 2'
    assert line(projection(repo, scenes[1]).text, 'Б: подія 2') == '— [кн. 2, ~21 дн. тому] Б: подія 2'


@pytest.mark.parametrize('options', [
    {'first': ('день 1', 'тиждень 2')}, {'first': ('день 1', None)}, {'first': ('день 1', '1.3.2024, 10:00')},
    {'third': (None,)}, {'third': ('невідомо',)}, {'starts': (None, 'Рік 2', None)}, {'starts': (None, 'Рік 2', 'Колись')}])
def test_an_unknown_time_is_told(tmp_path, options):
    repo, _, _, scenes = saga(tmp_path, **options)
    assert line(projection(repo, scenes[0]).text, 'А: подія 2') == '— [кн. 1, час невідомий] А: подія 2'


def test_a_record_later_than_the_scene_shows_only_its_book(tmp_path):
    repo, _, _, scenes = saga(tmp_path, starts=(None, 'Рік 2', 'Рік 2, День 10'))
    text = projection(repo, scenes[0]).text
    assert line(text, 'Б: подія 1') == '— [кн. 2, ~10 дн. тому] Б: подія 1'
    assert line(text, 'Б: подія 2') == '— [кн. 2] Б: подія 2'


def test_dates_inside_a_source_book(tmp_path):
    repo, _, _, scenes = saga(tmp_path, first=('1.1.2024, 10:00', '11.1.2024, 10:00'), starts=(None, 'День 20', 'День 40'))
    assert line(projection(repo, scenes[0]).text, 'А: подія 2') == '— [кн. 1, ~30 дн. тому] А: подія 2'


def test_a_record_of_the_world_bible_has_no_mark(tmp_path):
    repo, item, _, scenes = saga(tmp_path)
    bible = store.create_bible(repo, item.id, 'Світ')
    scene = repo.create_scene(bible.id, SceneCreate(title='Світ', beats='План.', character_ids=[]))
    p = prose(repo, scene, 'Магія є.')
    memory(repo, scene, MemoryJournal(schema_version=3), [_add_event('facts', 'Магія є', p.id, 'Магія є.', 0)])
    refresh(repo, repo.get_story(scenes[0].story_id))
    text = projection(repo, scenes[0]).text
    assert line(text, 'Магія є') == '— Магія є'
    assert line(text, 'А: подія 1') == '— [кн. 1, ~2 р. 4 міс. тому] А: подія 1'


def test_a_refresh_dates_the_scenes_written_over_the_older_snapshot(tmp_path):
    repo, item, (a, b, c), scenes = saga(tmp_path)
    without(repo, c, 'times', 'calendar')
    prose(repo, scenes[0], 'В: подія.')
    write_scene_memory(repo, repo.get_scene(scenes[0].id))
    before = projection(repo, scenes[1])
    assert line(before.text, 'А: час') == '— Сцена 0: А: час' and before.calendar == ''
    refresh(repo, c)
    after = projection(repo, scenes[1])
    assert line(after.text, 'А: час') == '— [кн. 1, ~2 р. 4 міс. тому] А: час'
    put(repo, c, item, 3, 'Рік 3', sources=[a.id, b.id])
    refresh(repo, c)
    moved = projection(repo, scenes[1])
    assert line(moved.text, 'А: час') == '— [кн. 1, ~3 р. тому] А: час'
    assert line(moved.calendar, 'Книга 1') == '- Книга 1: почалася ~3 р. тому, закінчилася ~2 р. 6 міс. тому'


# --- the calendar section

def test_the_calendar_of_the_series(tmp_path):
    repo, _, _, scenes = saga(tmp_path)
    assert projection(repo, scenes[0]).calendar.splitlines() == [
        HEADER, '- Книга 1: почалася ~2 р. 4 міс. тому, закінчилася ~1 р. 10 міс. тому',
        '- Книга 2: почалася ~4 міс. тому, закінчилася ~2 міс. тому', '- Ця книга: почалася того ж дня', NOTE]


def test_the_calendar_in_english(tmp_path):
    repo, _, _, scenes = saga(tmp_path, language='en')
    assert projection(repo, scenes[0]).calendar.splitlines()[:4] == [
        'SERIES CALENDAR — RELATIVE TO THIS SCENE', '- Book 1: began ~2 yr 4 mo ago, ended ~1 yr 10 mo ago',
        '- Book 2: began ~4 mo ago, ended ~2 mo ago', '- This book: began the same day']


@pytest.mark.parametrize('starts,books', [
    ((None, 'Рік 2', 'Рік 2, День 10'), ['- Книга 1: почалася ~2 р. тому, закінчилася ~1 р. 6 міс. тому',
                                         '- Книга 2: почалася ~10 дн. тому, закінчиться через ~49 дн.']),
    ((None, 'Колись', 'Рік 2'), ['- Книга 1: почалася ~2 р. тому, закінчилася ~1 р. 6 міс. тому',
                                 '- Книга 2: час початку невідомий, час кінця невідомий'])])
def test_the_calendar_of_an_overlapping_and_of_an_unknown_book(tmp_path, starts, books):
    repo, _, _, scenes = saga(tmp_path, starts=starts)
    assert projection(repo, scenes[0]).calendar.splitlines()[1:4] == [*books, '- Ця книга: почалася того ж дня']


@pytest.mark.parametrize('stage', ['brief', 'draft', 'rewrite', 'edit'])
def test_the_writing_requests_have_the_calendar_before_the_memory(tmp_path, stage):
    repo, _, _, scenes = saga(tmp_path)
    write_brief(repo, scenes[0])
    draft = save_manual_draft(repo, scenes[0].id, 'В: чернетка.', repo.get_scene(scenes[0].id).revision)
    options = {'rewrite': {'editor_source_id': draft.id}}.get(stage, {})
    text = build_context(repo, scenes[0].id, stage, role().model_copy(update={'edit_mode': 'prose'}), **options).user_text
    assert text.count(HEADER) == 1
    assert f'{NOTE}\n\nЗДІЙСНЕНІ ПОДІЇ — ПЕРЕВІРЕНА ПАМ’ЯТЬ' in text


def test_the_calendar_gives_the_memory_stage_only_the_section_of_the_new_book(tmp_path):
    repo, _, (_, _, c), scenes = saga(tmp_path)
    prose(repo, scenes[0], 'В: подія.')
    dated = build_context(repo, scenes[0].id, 'memory', role()).user_text
    without(repo, c, 'times', 'calendar')
    plain = build_context(repo, scenes[0].id, 'memory', role()).user_text
    [section] = [part for part in dated.split('\n\n') if part.startswith('ЗМІНИВСЯ ДЕНЬ')]
    assert dated.replace(section + '\n\n', '') == plain
    assert HEADER not in dated and 'кн. 1' not in dated


def test_the_memory_stage_of_a_scene_without_the_hero_is_the_same_with_the_calendar(tmp_path):
    repo, _, (_, _, c), scenes = saga(tmp_path, cast=())
    prose(repo, scenes[0], 'В: подія.')
    dated = build_context(repo, scenes[0].id, 'memory', role()).user_text
    without(repo, c, 'times', 'calendar')
    assert build_context(repo, scenes[0].id, 'memory', role()).user_text == dated


def test_a_chat_reads_the_calendar(tmp_path):
    repo, _, (_, _, c), scenes = saga(tmp_path)
    content = writing_context(repo, scenes[0].id)
    assert content['calendar'].splitlines()[0] == HEADER
    without(repo, c, 'times', 'calendar')
    old = writing_context(repo, scenes[0].id)
    assert 'calendar' not in old and old['context_fingerprint'] != content['context_fingerprint']


def test_an_independent_book_has_no_calendar(tmp_path):
    repo = Repository(tmp_path)
    item = store.create_series(repo, 'Сага')
    alone, scenes = third_book(repo, item, None, (), ('день 1',))
    assert repo.get_story(alone.id).series_start_version_id is None
    assert projection(repo, scenes[0]).calendar == ''


def follow(repo, scene):
    """The scene with a model brief, prose and memory, so the next scene can be asked for."""
    write_brief(repo, repo.get_scene(scene.id))
    prose(repo, scene, 'В: подія.')
    write_scene_memory(repo, repo.get_scene(scene.id))


def test_a_short_prose_flashback_gets_no_calendar(tmp_path):
    repo, _, (_, _, c), scenes = saga(tmp_path, third=('день 1', 'день -5 (спогад)'))
    follow(repo, scenes[0])
    found = projection(repo, scenes[1])
    assert (found.text, found.calendar) == ('', '')


def test_memory_selection_keeps_the_calendar_and_the_marks(tmp_path):
    repo, _, _, scenes = saga(tmp_path, first=tuple(f'день {n}' for n in range(1, 41)))
    full = build_context(repo, scenes[0].id, 'brief', role())
    small = build_context(repo, scenes[0].id, 'brief', role().model_copy(update={'max_input_chars': len(full.system_text) + len(full.user_text) - 200}))
    memory_part = small.user_text[small.user_text.index('ЗДІЙСНЕНІ ПОДІЇ'):]
    assert len(small.user_text) < len(full.user_text)
    assert small.user_text.count(HEADER) == 1 and NOTE in small.user_text
    assert line(memory_part, 'А: плащ').endswith('[кн. 1, ~2 р. 4 міс. тому]')


def test_the_auditor_reads_the_calendar_with_the_memory(tmp_path):
    repo, _, (_, _, c), scenes = saga(tmp_path)
    auditor(repo, c)
    write_brief(repo, scenes[0])
    before = json.loads(build_audit_context(repo, scenes[0].id, 'brief').user_text)['previous_memory']
    assert before.startswith(HEADER) and '— [кн. 1, ~2 р. 4 міс. тому] А: подія 1' in before


def test_the_literary_editor_counts_from_the_scene_under_review(tmp_path):
    repo, _, _, scenes = saga(tmp_path, starts=(None, 'Рік 2', 'Рік 2, День 70'), third=('день 1', 'день 2', 'день 21'))
    follow(repo, scenes[0])
    prose(repo, scenes[1], 'В: далі.')
    write_brief(repo, repo.get_scene(scenes[1].id))
    prose(repo, scenes[2], 'В: кінець.')
    view = repo.context_view(scenes[0].story_id)
    text, _ = _memory(view, view.story, view.get_scene(scenes[1].id), view.get_scene(scenes[2].id))
    assert line(text, 'Книга 2') == '- Книга 2: почалася ~3 міс. тому, закінчилася ~31 дн. тому'
    assert line(text, 'Б: подія 2') == '— [кн. 2, ~31 дн. тому] Б: подія 2'


# --- the dependency on the first scene of the book

def moment(version):
    return [s.expected for s in version.dependency_snapshot.selectors if s.field == 'series_moment']


def remark(repo, scene, beats):
    current = repo.get_scene(scene.id)
    repo.update_scene_plan(scene.id, beats, current.revision)


def test_a_changed_first_scene_stales_only_a_draft_that_is_not_the_prose(tmp_path):
    repo, _, (_, _, c), scenes = saga(tmp_path)
    follow(repo, scenes[0])
    brief = repo.get_version(write_brief(repo, repo.get_scene(scenes[1].id)))
    assert moment(brief) == [10]
    context = build_context(repo, scenes[1].id, 'draft', role())
    draft = repo.save_version(c.id, scenes[1].id, 'draft', 'В: чернетка.', context.input_refs, dependency_snapshot=context.dependency_snapshot)
    repo.set_head(scenes[1].id, 'draft', draft.id, repo.get_scene(scenes[1].id).revision)
    view = repo.context_view(c.id)
    assert compare_snapshot(view, draft.dependency_snapshot) == []
    # Only the days move: the memory of the first scene is of its prose and stays.
    remark(repo, scenes[0], 'Початок: день 3')
    view = repo.context_view(c.id)
    changed = [change.selector.field for change in compare_snapshot(view, draft.dependency_snapshot) if change.selector]
    assert 'series_moment' in changed
    assert link_state(view, scenes[1].id, 'brief').status == 'valid'
    assert not view.is_stale(brief.id)


def test_a_version_without_the_moment_stays_fresh_when_the_calendar_comes(tmp_path):
    repo, _, (_, _, c), scenes = saga(tmp_path)
    without(repo, c, 'times', 'calendar')
    follow(repo, scenes[0])
    brief = repo.get_version(write_brief(repo, repo.get_scene(scenes[1].id)))
    assert moment(brief) == []
    refresh(repo, c)
    assert compare_snapshot(repo.context_view(c.id), brief.dependency_snapshot) == []


def bible_book(tmp_path):
    """Book 1 whose only source is the world bible: its calendar has no books."""
    repo = Repository(tmp_path)
    item = store.create_series(repo, 'Сага')
    bible = store.create_bible(repo, item.id, 'Світ')
    scene = repo.create_scene(bible.id, SceneCreate(title='Світ', beats='План.', character_ids=[]))
    p = prose(repo, scene, 'Магія є.')
    memory(repo, scene, MemoryJournal(schema_version=3), [_add_event('facts', 'Магія є', p.id, 'Магія є.', 0)])
    story = repo.create_story(StoryCreate(title='А'))
    first = repo.create_scene(story.id, SceneCreate(title='Сцена 1', beats='Початок: день 1', character_ids=[]))
    return repo, put(repo, story, item, 1), first


def test_a_book_with_only_the_world_bible_has_neither_the_section_nor_the_dependency(tmp_path):
    repo, story, scene = bible_book(tmp_path)
    assert source(repo, story)['calendar'] == {'own': 0, 'books': {}}
    found = projection(repo, scene)
    assert found.calendar == '' and line(found.text, 'Магія є') == '— Магія є'
    assert moment(repo.get_version(write_brief(repo, scene))) == []
    without(repo, story, 'times', 'calendar')
    assert series_status(repo, repo.get_story(story.id)).calendar_missing is False


def test_the_end_of_a_book_is_not_a_flashback(tmp_path):
    repo = Repository(tmp_path)
    item = store.create_series(repo, 'Сага')
    a = put(repo, written(repo, 'А', ('день 1', 'день 5', 'день 90'), flashbacks=(3,)), item, 1)
    c, _ = third_book(repo, item, 'Рік 1', (a,), ('день 1',))
    assert source(repo, c)['calendar']['books'][a.id]['end'] == 4


@pytest.mark.parametrize(('marks', 'end', 'ended'), [
    (('день 1', 'день 5', 'невідомо'), None, 'час кінця невідомий'), (('день 1', 'невідомо', 'день 5'), 4, 'закінчилася ~1 р. тому')])
def test_a_book_whose_last_scene_has_no_time_has_no_known_end(tmp_path, marks, end, ended):
    repo = Repository(tmp_path)
    item = store.create_series(repo, 'Сага')
    a = put(repo, written(repo, 'А', marks), item, 1)
    c, scenes = third_book(repo, item, 'Рік 1', (a,), ('день 1',))
    assert source(repo, c)['calendar']['books'][a.id]['end'] == end
    assert projection(repo, scenes[0]).calendar.splitlines()[1] == f'- Книга 1: почалася ~1 р. тому, {ended}'


def test_a_record_only_the_older_snapshot_has_keeps_its_time(tmp_path):
    repo, item, (a, b, c), scenes = saga(tmp_path)
    prose(repo, scenes[0], 'В: подія.')
    write_scene_memory(repo, repo.get_scene(scenes[0].id))
    put(repo, c, item, 3, 'Рік 2, Місяць 4', sources=[b.id])
    refresh(repo, c)
    # Book 1 is not in the calendar now, so its records are known to be earlier only; those of book 2 keep their time.
    text = projection(repo, scenes[1]).text
    assert line(text, 'А: подія 1') == '— [раніша книга, час невідомий] А: подія 1'
    assert line(text, 'Б: подія 1') == '— [кн. 2, ~4 міс. тому] Б: подія 1'


def test_an_unreadable_scene_of_a_source_hides_only_its_own_time(tmp_path):
    repo, item, a, b, scene = chain(tmp_path)
    b = without(repo, b, 'times', 'calendar')
    close(repo, b, scene)
    gone = repo.list_scenes(a.id)[0]
    repo.set_scene_trashed(a.id, gone.id, gone.revision, False)
    c, _ = third_book(repo, item, 'Рік 3', (b,), ('день 1',))
    times = by_text(repo, c)
    assert (times['А: подія 1'], times['А: подія 2']) == ([None, None], [a.id, 0])


# --- the future of a prequel

def prequel(tmp_path):
    repo = Repository(tmp_path)
    item = store.create_series(repo, 'Сага')
    a = put(repo, written(repo, 'А', ('день 1', 'день 70')), item, 1)
    story = repo.create_story(StoryCreate(title='Приквел'))
    scene = repo.create_scene(story.id, SceneCreate(title='Сцена 1', beats='Початок: день 1', character_ids=['A']))
    return repo, item, a, put(repo, story, item, 2, 'Рік -5'), repo.get_scene(scene.id)


def test_the_future_of_a_prequel_says_how_long_until_it_happens(tmp_path):
    repo, _, _, story, scene = prequel(tmp_path)
    future = writing_context(repo, scene.id)['future']
    assert '- [кн. 1, через ~5 р.] А: подія 1' in future
    assert '- [кн. 1, через ~5 р. 2 міс.] А: подія 2' in future
    assert '- Герой A: [кн. 1, через ~5 р.] А: стан' in future
    assert projection(repo, scene).calendar.splitlines()[1:3] == [
        '- Книга 1: почнеться через ~5 р., закінчиться через ~5 р. 2 міс.', '- Ця книга: почалася того ж дня']


def test_the_marks_of_the_past_keep_the_calendar_of_a_prequel(tmp_path):
    repo, _, a, story, scene = prequel(tmp_path)
    before = source(repo, story)
    key = {fact['text']: fact['key'] for fact in store.start_facts(repo, story.id)}['А: подія 1']
    store.save_decisions(repo, story.id, {key: 'past'}, repo.get_story(story.id).revision)
    after = source(repo, story)
    assert (after['times'], after['calendar']) == (before['times'], before['calendar'])
    assert line(projection(repo, scene).text, 'А: подія 1') == '— [кн. 1] А: подія 1'
    assert '- [кн. 1, через ~5 р. 2 міс.] А: подія 2' in writing_context(repo, scene.id)['future']


# --- the state of the snapshot

def state(repo, story):
    found = series_status(repo, repo.get_story(story.id))
    return found.state, found.calendar_differs, found.calendar_missing


def test_a_moved_book_asks_for_a_refresh(tmp_path):
    repo, item, (a, b, c), _ = saga(tmp_path)
    assert state(repo, c) == ('fresh', False, False)
    put(repo, c, item, 3, 'Рік 3', sources=[a.id, b.id])
    assert state(repo, c) == ('source_changed', True, False)
    refresh(repo, c)
    assert state(repo, c) == ('fresh', False, False)
    put(repo, b, item, 2, 'Рік 1', sources=[])
    assert state(repo, c) == ('source_changed', True, False)
    put(repo, b, item, 2, 'Рік 2', sources=[])
    assert state(repo, c) == ('fresh', False, False)


def test_a_new_number_of_a_source_asks_for_a_refresh(tmp_path):
    repo = Repository(tmp_path)
    item = store.create_series(repo, 'Сага')
    a = put(repo, written(repo, 'А', ('день 1',)), item, 2)
    story = repo.create_story(StoryCreate(title='В'))
    c = store.set_story_series(repo, story.id, item.id, 5, SeriesStart(offset='Рік 1', anchor=2), story.revision, sources=[a.id])
    assert state(repo, c) == ('fresh', False, False)
    put(repo, a, item, 1)
    assert state(repo, c) == ('source_changed', True, False)


def test_a_snapshot_without_a_calendar_says_so_only_on_the_axis(tmp_path):
    repo, item, (a, b, c), _ = saga(tmp_path)
    without(repo, c, 'times', 'calendar')
    assert state(repo, c) == ('fresh', False, True)
    put(repo, c, item, 3, None, sources=[a.id, b.id])
    assert state(repo, c) == ('fresh', False, False)
    put(repo, c, item, 3, 'Рік 2, Місяць 4', sources=[a.id, b.id])
    refresh(repo, c)
    assert state(repo, c) == ('fresh', False, False)


def test_the_field_of_an_earlier_books_hero_is_labelled_after_the_mark(tmp_path):
    """MEMORY-SELECT-S10: the hero of book 2 is not the hero of book 3."""
    repo, item, stories, scenes = saga(tmp_path, cast=('A', 'B'))
    text = projection(repo, scenes[0]).text
    assert line(text, 'Б: плащ') == '— [кн. 2, ~4 міс. тому] Герой B · одяг: Б: плащ'
    assert line(text, 'А: плащ') == 'одяг: А: плащ [кн. 1, ~2 р. 4 міс. тому]'
