"""The state of a hero at the start of a new book of a series (#707): CONTEXT-002-S09, MEMORY-002-S25, SERIES-S17."""
import json

import pytest

from storygen.application.writing_context import writing_context
from storygen.domain import SceneCreate, StoryCreate
from storygen.generation.context import build_context, writer_day_change
from storygen.generation.dependencies import save_manual_draft
from storygen.generation.facts_context import build_facts_context
from storygen.generation.memory_build import SECTION_CATEGORIES, request_sections
from storygen.memory.core_review import captured_wire, core_review
from storygen.memory.forwarding import memory_view, save_forwarding
from storygen.memory.journal import MemoryJournal, _add_event
from storygen.memory.series_calendar import SeriesGap, gap_text, series_gap
from storygen.memory.service import journal_before
from storygen.storage import series as store
from storygen.storage.repository import Repository
from storygen.storage.snapshots import compare_snapshot
from tests.memory.test_core_review import role
from tests.series.helpers import card, memory, prose, publish_cards
from tests.series.test_series_calendar import follow, moment, put, refresh, saga, third_book, without, written
from tests.series.test_series_memory import write_brief, write_scene_memory

WRITER = ('ЗМІНИВСЯ ДЕНЬ: від кінця книги 1 минуло ~1 р. 10 міс. (Герой A)\n'
          'Одяг, речі при собі, місце, тілесний стан і товариство у «ЯДРО СТАНУ» — з попередньої книги серії й можуть бути вже не чинні.')
WRITER_EN = ('DAY CHANGED: ~1 yr 10 mo have passed since the end of book 1 (Герой A)\n'
             'Clothing, items carried, location, bodily state and company in "CORE STATE" are from an earlier book of the series and may no longer hold.')
MEMORY = ('ЗМІНИВСЯ ДЕНЬ: від кінця книги 1 минуло ~1 р. 10 міс. (Герой A)\n'
          'Одяг, речі при собі, місце, тілесний стан і товариство могли застаріти: якщо проза їх не підтверджує, познач unknown із причиною.')
MEMORY_EN = ('DAY CHANGED: ~1 yr 10 mo have passed since the end of book 1 (Герой A)\n'
             'Clothing, items carried, location, bodily state and company may be out of date: if the prose does not confirm them, mark them unknown with a reason.')


def found(repo, scene, *, hero='A', hidden=()):
    view = repo.context_view(scene.story_id)
    current = view.get_scene(scene.id)
    return series_gap(view, view.story, view.list_scenes(scene.story_id), current, hero, journal_before(view, scene.id), hidden)


def slot_book(repo, title, marks, slot):
    """A finished book whose first scene sets one slot of hero A."""
    story = repo.create_story(StoryCreate(title=title))
    scenes = [repo.create_scene(story.id, SceneCreate(title=f'Сцена {n}', beats=f'Початок: {mark}', character_ids=[]))
              for n, mark in enumerate(marks, 1)]
    publish_cards(repo, story, [card('A', 'Герой A')])
    first, *rest = scenes
    p = prose(repo, first, f'{title}: стан.')
    past = memory(repo, first, MemoryJournal(schema_version=3),
                  [_add_event('character_states', f'{title}: стан', p.id, f'{title}: стан.', 0, ['A'], slot=slot)])
    for scene in rest:
        prose(repo, scene, f'{title}: далі.')
        past = memory(repo, scene, past, [])
    return repo.get_story(story.id)


def continuation(tmp_path, start):
    """Book 1 ends on day 182, the next book begins at `start` and takes only its memory."""
    repo = Repository(tmp_path)
    item = store.create_series(repo, 'Сага')
    a = put(repo, written(repo, 'А', ('день 1', 'місяць 6')), item, 1)
    _, scenes = third_book(repo, item, start, (a,), ('день 1',))
    return repo, scenes[0]


def clothing(repo, scene):
    view = repo.context_view(scene.story_id)
    [claim] = [e.claim_id for e in journal_before(view, scene.id).events if e.slot == 'clothing' and e.character_ids == ['A']]
    return claim


def two_states(tmp_path, start):
    """Book 1 (days 0–4) sets the clothing of the hero, book 2 (days 100–109) the location; book 3 begins at `start`."""
    repo = Repository(tmp_path)
    item = store.create_series(repo, 'Сага')
    a = put(repo, slot_book(repo, 'А', ('день 1', 'день 5'), 'clothing'), item, 1)
    b = put(repo, slot_book(repo, 'Б', ('день 1', 'день 10'), 'location'), item, 2, 'День 100', sources=[])
    _, scenes = third_book(repo, item, start, (a, b), ('день 1',))
    return repo, scenes[0]


# --- the distance

def test_the_distance_is_counted_from_the_end_of_the_book_of_the_state(tmp_path):
    repo, _, _, scenes = saga(tmp_path)
    assert found(repo, scenes[0]) == SeriesGap(1, 670, False)


@pytest.mark.parametrize('start,expected', [('День 183', SeriesGap(1, 1, False)), ('День 182', None), ('День 181', None)])
def test_one_day_is_enough_and_the_same_day_is_none(tmp_path, start, expected):
    repo, scene = continuation(tmp_path, start)
    assert clothing(repo, scene)
    assert found(repo, scene) == expected


@pytest.mark.parametrize('start,expected', [('День 129', SeriesGap(2, 20, False)), ('День 109', None)])
def test_the_nearest_book_decides_for_every_state(tmp_path, start, expected):
    repo, scene = two_states(tmp_path, start)
    assert found(repo, scene) == expected


@pytest.mark.parametrize('options', [
    {'first': ('день 1', None)}, {'starts': (None, 'Рік 2', None)}, {'starts': (None, 'Рік 2', 'Колись')}])
def test_an_unknown_time_gives_no_distance(tmp_path, options):
    repo, _, _, scenes = saga(tmp_path, **options)
    assert found(repo, scenes[0]) is None


def test_a_snapshot_without_the_calendar_gives_no_distance(tmp_path):
    repo, _, (_, _, c), scenes = saga(tmp_path)
    without(repo, c, 'times', 'calendar')
    assert found(repo, scenes[0]) is None


def test_a_book_without_a_number_gives_no_distance(tmp_path):
    repo, _, (a, _, c), scenes = saga(tmp_path)
    data = json.loads(repo.read_text(repo.get_story(c.id).series_start_version_id))
    data['calendar']['books'][a.id]['number'] = None
    store._save_start(repo, c.id, None, lambda db: json.dumps(data, ensure_ascii=False))
    assert found(repo, scenes[0]) is None


def test_an_undated_first_scene_is_the_start_of_the_book(tmp_path):
    repo, _, _, scenes = saga(tmp_path, third=(None,))
    assert found(repo, scenes[0]) == SeriesGap(1, 670, False)


def later_scene(repo, story, beats):
    """The hero comes first in the third scene of the book."""
    scene = repo.create_scene(story.id, SceneCreate(title='Сцена 3', beats=beats, character_ids=['A']))
    return repo.get_scene(scene.id)


@pytest.mark.parametrize('beats,expected', [
    ('Початок: день 21', SeriesGap(1, 690, False)), ('План.', SeriesGap(1, 670, True)), ('Початок: день 21 (спогад)', None)])
def test_a_hero_who_comes_first_in_a_later_scene(tmp_path, beats, expected):
    repo, _, (_, _, c), scenes = saga(tmp_path, cast=())
    for scene in scenes:
        follow(repo, scene)
    assert found(repo, later_scene(repo, c, beats)) == expected


def test_a_hero_already_in_the_book_gets_no_distance(tmp_path):
    repo, _, _, scenes = saga(tmp_path)
    follow(repo, scenes[0])
    assert found(repo, scenes[1]) is None


def test_a_hero_out_of_the_cast_or_without_states_gets_no_distance(tmp_path):
    repo, _, _, scenes = saga(tmp_path)
    assert found(repo, scenes[0], hero='B') is None
    repo, _, _, scenes = saga(tmp_path / 'stranger', cast=('A', 'C'))
    assert found(repo, scenes[0], hero='C') is None


def test_hidden_states_do_not_count(tmp_path):
    repo, _, _, scenes = saga(tmp_path)
    assert found(repo, scenes[0], hidden={clothing(repo, scenes[0])}) is None
    repo, scene = two_states(tmp_path / 'two', 'День 109')
    view = repo.context_view(scene.story_id)
    [place] = [e.claim_id for e in journal_before(view, scene.id).events if e.slot == 'location']
    assert found(repo, scene, hidden={place}) == SeriesGap(1, 105, False)


def test_a_state_from_the_older_snapshot_keeps_its_book(tmp_path):
    repo, _, (_, _, c), scenes = saga(tmp_path, cast=())
    follow(repo, scenes[0])
    # The current snapshot has the books but not this record: only the snapshot the memory was built on dates it.
    data = json.loads(repo.read_text(repo.get_story(c.id).series_start_version_id))
    store._save_start(repo, c.id, None, lambda db: json.dumps({**data, 'times': {}}, ensure_ascii=False))
    current = repo.get_scene(scenes[1].id)
    repo.update_scene_metadata(current.id, {'character_ids': ['A']}, current.revision)
    assert found(repo, scenes[1]) == SeriesGap(1, 680, False)


@pytest.mark.parametrize('gap,uk,en', [
    (SeriesGap(1, 1, False), '~1 дн.', '~1 d'), (SeriesGap(1, 670, True), 'щонайменше ~1 р. 10 міс.', 'at least ~1 yr 10 mo')])
def test_the_distance_in_words(gap, uk, en):
    assert (gap_text(gap, 'uk'), gap_text(gap, 'en')) == (uk, en)


# --- the writing stages

@pytest.mark.req('CONTEXT-002')
@pytest.mark.parametrize('stage', ['brief', 'draft', 'rewrite', 'edit'])
def test_the_writing_requests_have_the_section_after_the_memory(tmp_path, stage):
    repo, _, _, scenes = saga(tmp_path)
    write_brief(repo, scenes[0])
    draft = save_manual_draft(repo, scenes[0].id, 'В: чернетка.', repo.get_scene(scenes[0].id).revision)
    options = {'rewrite': {'editor_source_id': draft.id}}.get(stage, {})
    text = build_context(repo, scenes[0].id, stage, role().model_copy(update={'edit_mode': 'prose'}), **options).user_text
    assert text.count(WRITER) == 1 and text.count('ЗМІНИВСЯ ДЕНЬ') == 1
    assert text.index('ЯДРО СТАНУ — Герой A') < text.index(WRITER)


@pytest.mark.req('CONTEXT-002')
def test_the_writing_section_in_english(tmp_path):
    repo, _, _, scenes = saga(tmp_path, language='en')
    assert WRITER_EN in build_context(repo, scenes[0].id, 'brief', role()).user_text


@pytest.mark.req('MCP-BRIDGE')
def test_a_chat_reads_the_section(tmp_path):
    repo, _, (_, _, c), scenes = saga(tmp_path)
    content = writing_context(repo, scenes[0].id)
    assert content['day_change'] == WRITER
    without(repo, c, 'times', 'calendar')
    assert writing_context(repo, scenes[0].id)['day_change'] is None


@pytest.mark.req('CONTEXT-002')
def test_the_section_goes_with_the_hidden_states(tmp_path):
    repo, _, _, scenes = saga(tmp_path, cast=(), third=('день 1', 'день 1'))
    follow(repo, scenes[0])
    current = repo.get_scene(scenes[1].id)
    repo.update_scene_metadata(current.id, {'character_ids': ['A']}, current.revision)
    prose(repo, scenes[1], 'В: далі.')
    assert writing_context(repo, scenes[1].id)['day_change'] == WRITER
    rows = memory_view(repo, scenes[0].id)
    save_forwarding(repo, scenes[0].id, {clothing(repo, scenes[1]): False}, rows['expected_revision'], rows['fingerprint'])
    assert writing_context(repo, scenes[1].id)['day_change'] is None
    assert MEMORY in build_context(repo, scenes[1].id, 'memory', role()).user_text


@pytest.mark.req('CONTEXT-002')
def test_every_tracked_hero_has_a_section_of_their_own(tmp_path):
    repo, _, _, scenes = saga(tmp_path, cast=('A', 'B'))
    view = repo.context_view(scenes[0].story_id)
    text = writer_day_change(scenes[0], view.list_scenes(view.story.id), ['A', 'B'], {'A': 'Герой A', 'B': 'Герой B'}, 'uk', view.story,
                             reader=view, journal=journal_before(view, scenes[0].id))
    assert [part.splitlines()[0] for part in text.split('\n\n')] == [
        'ЗМІНИВСЯ ДЕНЬ: від кінця книги 1 минуло ~1 р. 10 міс. (Герой A)', 'ЗМІНИВСЯ ДЕНЬ: від кінця книги 2 минуло ~2 міс. (Герой B)']


# --- the memory stage

def bounds(context):
    return json.loads(context.fragments['memory_schema_bounds'])


@pytest.mark.req('MEMORY-002')
@pytest.mark.parametrize('language,expected', [('uk', MEMORY), ('en', MEMORY_EN)])
def test_the_memory_request_has_the_section_and_the_signal(tmp_path, language, expected):
    repo, _, _, scenes = saga(tmp_path, language=language)
    prose(repo, scenes[0], 'В: подія.')
    context = build_context(repo, scenes[0].id, 'memory', role())
    assert context.user_text.count(expected) == 1
    assert bounds(context)['day_change'] == {'A': True}


@pytest.mark.req('MANUSCRIPT-IMPORT')
def test_the_section_is_named_in_what_the_model_receives(tmp_path):
    repo, _, _, scenes = saga(tmp_path)
    prose(repo, scenes[0], 'В: подія.')
    sections = request_sections(build_context(repo, scenes[0].id, 'memory', role()))
    assert 'series_gap' in sections
    assert SECTION_CATEGORIES['series_gap'] == 'memory_catalog'


@pytest.mark.req('MEMORY-002')
def test_the_narrowed_catalog_keeps_the_section(tmp_path):
    repo, _, _, scenes = saga(tmp_path, first=tuple(f'день {n}' for n in range(1, 61)))
    prose(repo, scenes[0], 'В: подія.')
    full = build_context(repo, scenes[0].id, 'memory', role())
    limit = len(full.system_text) + len(full.user_text) - 200
    small = build_context(repo, scenes[0].id, 'memory', role().model_copy(update={'max_input_chars': limit}))
    assert small.memory_metrics['projection_version'] == 'memory-catalog-v4-narrow'
    assert small.user_text.count('ЗМІНИВСЯ ДЕНЬ: від кінця книги 1') == 1
    assert bounds(small)['day_change'] == {'A': True}


@pytest.mark.req('MEMORY-002')
def test_the_facts_pass_has_the_section(tmp_path):
    repo, _, _, scenes = saga(tmp_path)
    prose(repo, scenes[0], 'В: подія.')
    assert MEMORY in build_facts_context(repo, scenes[0].id, role()).user_text


@pytest.mark.req('MEMORY-003')
def test_the_memory_request_depends_on_the_moment_only_with_the_section(tmp_path):
    repo, _, (_, _, c), scenes = saga(tmp_path)
    prose(repo, scenes[0], 'В: подія.')
    context = build_context(repo, scenes[0].id, 'memory', role())
    assert moment(context) == [0]
    assert compare_snapshot(repo.context_view(c.id), context.dependency_snapshot) == []
    without(repo, c, 'times', 'calendar')
    old = build_context(repo, scenes[0].id, 'memory', role())
    assert moment(old) == []


@pytest.mark.req('MEMORY-003')
def test_a_memory_without_the_moment_stays_fresh_when_the_calendar_comes(tmp_path):
    repo, _, (_, _, c), scenes = saga(tmp_path)
    without(repo, c, 'times', 'calendar')
    prose(repo, scenes[0], 'В: подія.')
    written_memory = repo.get_version(write_scene_memory(repo, repo.get_scene(scenes[0].id)))
    refresh(repo, c)
    assert moment(written_memory) == []
    assert repo.get_version(written_memory.id).stale is False


@pytest.mark.req('MEMORY-003')
def test_a_moved_first_scene_refuses_the_answer_of_the_older_request(tmp_path):
    repo, _, (_, _, c), scenes = saga(tmp_path, cast=())
    follow(repo, scenes[0])
    current = repo.get_scene(scenes[1].id)
    repo.update_scene_metadata(current.id, {'character_ids': ['A']}, current.revision)
    prose(repo, scenes[1], 'В: далі.')
    context = build_context(repo, scenes[1].id, 'memory', role())
    assert moment(context) == [10]
    first = repo.get_scene(scenes[0].id)
    repo.update_scene_plan(first.id, 'Початок: день 3', first.revision)
    changed = [c.selector.field for c in compare_snapshot(repo.context_view(c.id), context.dependency_snapshot) if c.selector]
    assert changed == ['series_moment']


@pytest.mark.req('MEMORY-CONFIRM')
def test_the_core_review_tells_of_the_gap_with_and_without_the_captured_answer(tmp_path):
    repo, _, _, scenes = saga(tmp_path)
    prose(repo, scenes[0], 'В: подія.')
    head = write_scene_memory(repo, repo.get_scene(scenes[0].id))
    assert captured_wire(repo, head)[1]['day_change'] == {'A': True}
    assert core_review(repo, scenes[0].id)['day_change'] is True
    [attempt] = [a for a in repo.list_attempts(scenes[0].story_id, scene_id=scenes[0].id) if a.stage == 'memory']
    repo.files.resolve(attempt.partial_path).write_text('{не json', encoding='utf-8')
    assert captured_wire(repo, head) is None
    assert core_review(repo, scenes[0].id)['day_change'] is True


@pytest.mark.req('MEMORY-CONFIRM')
def test_the_core_review_of_a_direct_continuation_has_no_gap(tmp_path):
    repo, scene = continuation(tmp_path, 'День 182')
    prose(repo, scene, 'В: подія.')
    assert clothing(repo, scene)
    head = write_scene_memory(repo, repo.get_scene(scene.id))
    [attempt] = [a for a in repo.list_attempts(scene.story_id, scene_id=scene.id) if a.stage == 'memory']
    repo.files.resolve(attempt.partial_path).write_text('{не json', encoding='utf-8')
    assert captured_wire(repo, head) is None
    assert core_review(repo, scene.id)['day_change'] is False
