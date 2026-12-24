"""SERIES-S15, SERIES-S16: the author chooses the books a book starts from, or none (neutral examples)."""
import json

import pytest

from storygen.book.series import SeriesStatus, series_status, start_memory, start_sources
from storygen.characters.models import load_characters
from storygen.domain import RevisionConflict, SceneCreate, StoryCreate
from storygen.memory.journal import MemoryJournal, _add_event, _change_event
from storygen.memory.series_start import read_series_start
from storygen.series_models import SeriesStart
from storygen.storage import series as store
from storygen.storage.integrity import check_integrity
from storygen.storage.repository import Repository
from tests.series.helpers import book, card, finished_book, memory, prose, publish_cards
from tests.series.test_series_prequel_merge import active_texts, snapshot

NEW = 'Книга-джерело має бути книгою цієї серії з меншим номером, не в кошику'


def put(repo, story, item, number, start=None, **choice):
    mark = SeriesStart(offset=start, anchor=1) if start else None
    return store.set_story_series(repo, story.id, item.id, number, mark, repo.get_story(story.id).revision, **choice)


def lone_book(repo, title, *, hero, clothes, fact):
    """A finished book of its own: one scene, one hero with a card and clothing, one fact."""
    story = repo.create_story(StoryCreate(title=title))
    scene = repo.create_scene(story.id, SceneCreate(title='Сцена 1', beats=hero, character_ids=[]))
    publish_cards(repo, story, [card(hero, f'Герой {hero}')])
    p = prose(repo, scene, f'{clothes} на герої. {fact}.')
    memory(repo, scene, MemoryJournal(schema_version=3), [
        _add_event('character_states', clothes, p.id, f'{clothes} на герої.', 0, [hero], slot='clothing'),
        _add_event('facts', fact, p.id, f'{fact}.', 0)])
    return repo.get_story(story.id)


def crossover(tmp_path, *, starts=(None, 'Рік 1', 'Рік 2'), heroes=('A', 'B'), **choice):
    """Two books of their own and an empty third; `choice` is the third book's."""
    repo = Repository(tmp_path)
    item = store.create_series(repo, 'Сага')
    first = put(repo, lone_book(repo, 'Книга 1', hero=heroes[0], clothes='Халат', fact='Йде дощ'), item, 1, starts[0])
    second = put(repo, lone_book(repo, 'Книга 2', hero=heroes[1], clothes='Плащ', fact='Маяк згас'), item, 2, starts[1], sources=[])
    third, scene = book(repo, 'Книга 3', written=False)
    sources = [{1: first, 2: second}[n].id for n in choice.pop('pick')] if 'pick' in choice else None
    third = put(repo, third, item, 3, starts[2], **({'sources': sources} if sources is not None else {}))
    return repo, item, first, second, third, scene


def state(repo, story):
    return series_status(repo, repo.get_story(story.id))


def refresh(repo, story):
    return store.refresh_snapshot(repo, story.id, repo.get_story(story.id).revision)


def trash(repo, story):
    repo.set_story_trashed(story.id, repo.get_story(story.id).revision, False)


def names(repo, story):
    return [c.name for c in load_characters(repo.read_text(repo.get_story(story.id).characters_version_id))]


# --- the choice itself

def test_the_choice_is_stored_and_kept_until_the_book_leaves_the_series(tmp_path):
    repo, item, first, second, third, _ = crossover(tmp_path, pick=(1, 2))
    assert third.series_sources == [first.id, second.id]
    assert put(repo, third, item, 4).series_sources == [first.id, second.id]
    assert put(repo, third, item, 4, sources=None).series_sources is None
    put(repo, third, item, 4, sources=[first.id])
    other = store.create_series(repo, 'Інша')
    assert put(repo, third, other, 3).series_sources is None
    put(repo, third, item, 4, sources=[first.id])
    revision = repo.get_story(third.id).revision
    assert store.set_story_series(repo, third.id, None, None, None, revision).series_sources is None


def test_a_book_without_a_choice_does_not_store_the_field(tmp_path):
    repo, _, first, second, third, _ = crossover(tmp_path)
    assert 'series_sources' not in json.loads(third.model_dump_json())
    assert json.loads(second.model_dump_json())['series_sources'] == []


@pytest.mark.parametrize('case', ['repeat', 'itself', 'later', 'outside', 'bible', 'trashed', 'unknown'])
def test_a_new_choice_must_be_an_earlier_book_of_the_series(tmp_path, case):
    repo, item, first, second, third, _ = crossover(tmp_path)
    later = put(repo, book(repo, 'Книга 9')[0], item, 9)
    outside = book(repo, 'Окрема')[0]
    bible = store.create_bible(repo, item.id, 'Світ')
    gone = put(repo, book(repo, 'Книга 0')[0], item, 6)
    trash(repo, gone)
    ids = {'repeat': [first.id, first.id], 'itself': [third.id], 'later': [later.id], 'outside': [outside.id],
           'bible': [bible.id], 'trashed': [gone.id], 'unknown': ['nope']}[case]
    before = repo.get_story(third.id)
    with pytest.raises(ValueError, match=NEW):
        put(repo, third, item, 7, sources=ids)
    assert repo.get_story(third.id) == before


def test_a_bible_and_a_book_outside_a_series_take_no_choice(tmp_path):
    repo, item, first, _, third, _ = crossover(tmp_path)
    for series_id, bible in ((None, False), (item.id, True)):
        with pytest.raises(ValueError, match='Книги-джерела вибираються лише для книги серії'):
            store.set_story_series(repo, third.id, series_id, None, None, repo.get_story(third.id).revision, bible=bible,
                                   sources=None)


def test_a_stored_choice_that_became_unavailable_can_be_saved_again(tmp_path):
    repo, item, first, second, third, _ = crossover(tmp_path, pick=(1, 2))
    trash(repo, first)
    saved = put(repo, third, item, 4, sources=[first.id, second.id])
    assert (saved.series_number, saved.series_sources) == (4, [first.id, second.id])


def test_integrity_names_a_choice_that_cannot_be(tmp_path):
    repo, item, first, second, third, _ = crossover(tmp_path, pick=(1, 2))
    trash(repo, first)
    assert check_integrity(tmp_path).issues == []
    lone = book(repo, 'Окрема')[0]
    with repo.write_transaction() as db:
        repo._save_story(db, lone.model_copy(update={'series_sources': []}))
        repo._save_story(db, repo.get_story(third.id).model_copy(update={'series_sources': [third.id]}))
    assert sorted((i.code, i.path) for i in check_integrity(tmp_path).issues) == sorted(
        [('invalid_series', lone.id), ('invalid_series', third.id)])


# --- the sources

def test_the_chosen_books_give_their_memory_and_cards(tmp_path):
    repo, _, first, second, third, _ = crossover(tmp_path, pick=(1, 2))
    data = snapshot(repo, third)
    assert [s['story_id'] for s in data.source['sources']] == [first.id, second.id]
    assert active_texts(data.journal) == ['Йде дощ', 'Маяк згас', 'Плащ', 'Халат']
    assert sorted(names(repo, third)) == ['Герой A', 'Герой B']
    assert (state(repo, third).state, state(repo, third).sources_differ) == ('fresh', False)


def test_without_a_choice_only_the_previous_book_is_the_source(tmp_path):
    repo, _, _, second, third, _ = crossover(tmp_path)
    assert [s['story_id'] for s in snapshot(repo, third).source['sources']] == [second.id]
    assert 'chosen' not in snapshot(repo, third).source


@pytest.mark.parametrize(('starts', 'order'), [
    ((None, 'Рік 1', 'Рік 2'), [1, 2]),
    ((None, 'Рік -1', 'Рік 2'), [2, 1]),
    ((None, None, 'Рік 2'), [1, 2]),
    (('Рік 1', 'Рік -1', 'Рік 2'), [1, 2]),
])
def test_the_order_is_the_axis_or_the_numbers_when_a_book_is_off_it(tmp_path, starts, order):
    repo, _, first, second, third, _ = crossover(tmp_path, starts=starts, pick=(1, 2))
    assert [b.series_number for b in start_sources(repo.list_stories(), third)] == order


@pytest.mark.parametrize(('starts', 'kept'), [
    ((None, 'Рік 1', 'Рік 2'), 'Плащ'),
    ((None, 'Рік -1', 'Рік 2'), 'Халат'),
    ((None, 'Рік 0', 'Рік 2'), 'Плащ'),
    ((None, None, None), 'Плащ'),
])
def test_a_conflict_keeps_the_later_book(tmp_path, starts, kept):
    repo, _, _, _, third, _ = crossover(tmp_path, starts=starts, heroes=('A', 'A'), pick=(1, 2))
    data = snapshot(repo, third)
    assert active_texts(data.journal) == sorted(['Йде дощ', 'Маяк згас', kept])
    assert len(data.source['resolved']) == 1


@pytest.mark.parametrize('starts', [('Рік 1', 'Рік 2'), (None, None)])
def test_what_the_second_book_closed_does_not_return_from_the_first(tmp_path, starts):
    repo = Repository(tmp_path)
    item = store.create_series(repo, 'Сага')
    first, _, cloth = finished_book(repo)
    first = put(repo, first, item, 1)
    second, scene = book(repo, 'Книга 2', written=False, cast=['A'])
    second = put(repo, second, item, 2, starts[0])
    p = prose(repo, scene, 'Анна зняла халат.')
    memory(repo, scene, snapshot(repo, second).journal, [
        _change_event('retire', cloth.claim_id, cloth.text, 'character_states', ['A'], p.id, 'Анна зняла халат.', slot='clothing')])
    third = put(repo, book(repo, 'Книга 3')[0], item, 3, starts[1], sources=[first.id, second.id])
    data = snapshot(repo, third)
    assert active_texts(data.journal) == ['Сусід пішов']
    assert [(r['kept_story_id'], r['dropped']) for r in data.source['resolved']] == [
        (second.id, [{'story_id': first.id, 'text': 'Халат'}])]


def two_versions_of_a_hero(tmp_path):
    repo = Repository(tmp_path)
    item = store.create_series(repo, 'Сага')
    books = []
    for n, text in ((1, 'Учениця'), (2, 'Лікарка')):
        story, scene = book(repo, f'Книга {n}', written=False)
        entry = {'id': 'e1', 'text': text, 'availability': 'timeless', 'available_from_scene_id': None, 'origin': 'author', 'sources': []}
        publish_cards(repo, story, [card('A', 'Анна', [entry])])
        p = prose(repo, scene, f'Подія {n}.')
        memory(repo, scene, MemoryJournal(schema_version=3), [_add_event('facts', f'Подія {n}', p.id, f'Подія {n}.', 0)])
        books.append(put(repo, story, item, n, sources=[]) if n == 2 else put(repo, story, item, n))
    return repo, item, books


def hero_text(repo, story):
    [anna] = load_characters(repo.read_text(repo.get_story(story.id).characters_version_id))
    return anna.entries[0].text


def test_a_shared_card_comes_from_the_later_book(tmp_path):
    repo, item, (first, second) = two_versions_of_a_hero(tmp_path)
    third = put(repo, book(repo, 'Книга 3')[0], item, 3, sources=[first.id, second.id])
    assert hero_text(repo, third) == 'Лікарка'


def test_a_card_the_book_already_has_follows_the_later_book(tmp_path):
    repo, item, (first, second) = two_versions_of_a_hero(tmp_path)
    third = put(repo, book(repo, 'Книга 3')[0], item, 3, sources=[first.id])
    put(repo, third, item, 3, sources=[first.id, second.id])
    assert hero_text(repo, third) == 'Учениця'
    refresh(repo, third)
    assert hero_text(repo, third) == 'Лікарка'
    assert active_texts(snapshot(repo, third).journal) == ['Подія 1', 'Подія 2']


def test_the_setting_of_a_shared_place_comes_from_the_later_book(tmp_path):
    from tests.series.test_series_locations import add, first_book
    from storygen.storage.locations import load_locations
    repo, item, first, _ = first_book(tmp_path)
    second = put(repo, lone_book(repo, 'Книга 2', hero='B', clothes='Плащ', fact='Маяк згас'), item, 2, sources=[])
    add(repo, first, 'Дім', ('walls', 'Чорні стіни'))
    add(repo, second, 'Дім', ('walls', 'Білі стіни'))
    third = put(repo, book(repo, 'Книга 3')[0], item, 3, sources=[first.id, second.id])
    with repo.db.connection() as db:
        [home] = load_locations(db, third.id).values()
    assert [e.text for e in home.entries] == ['Білі стіни']
    assert len(home.conflicts) == 1


# --- the state and the refresh

def test_a_changed_choice_only_warns_until_the_refresh(tmp_path):
    repo, item, first, second, third, _ = crossover(tmp_path, pick=(1, 2))
    taken = third.series_start_version_id
    third = put(repo, third, item, 3, 'Рік 2', sources=[first.id])
    status = state(repo, third)
    assert third.series_start_version_id == taken
    assert (status.state, status.sources_differ, status.taken_numbers, status.current_numbers) == ('source_changed', True, [1, 2], [1])
    refresh(repo, third)
    assert state(repo, third).state == 'fresh'
    assert active_texts(snapshot(repo, third).journal) == ['Йде дощ', 'Халат']


def test_a_changed_source_is_not_a_changed_choice(tmp_path):
    repo, _, first, _, third, _ = crossover(tmp_path, pick=(1, 2))
    publish_cards(repo, first, [card('A', 'Герой A'), card('C', 'Новий')])
    status = state(repo, third)
    assert (status.state, status.sources_differ) == ('source_changed', False)


@pytest.mark.parametrize(('heroes', 'expected'), [(('A', 'B'), (False, True)), (('A', 'A'), (True, True))])
def test_an_automatic_snapshot_of_the_same_books_differs_only_by_its_conflicts(tmp_path, heroes, expected):
    """The prequel way round: automatic sources are book 1 and the prequel 2, whose main book wins the conflicts."""
    repo, item, first, second, third, _ = crossover(tmp_path, starts=(None, 'Рік -1', 'Рік 2'), heroes=heroes)
    assert [s['story_id'] for s in snapshot(repo, third).source['sources']] == [first.id, second.id]
    put(repo, second, item, 2, 'Рік 1')
    put(repo, third, item, 3, 'Рік 2', sources=[first.id, second.id])
    status = state(repo, third)
    # Book 2 moved on the axis, so the calendar differs in both cases (SERIES-S18).
    assert (status.sources_differ, status.calendar_differs) == expected


def test_the_same_books_in_another_order_ask_for_a_refresh(tmp_path):
    repo, item, first, second, third, _ = crossover(tmp_path, starts=(None, 'Рік -1', 'Рік 2'))
    put(repo, third, item, 3, 'Рік 2', sources=[first.id, second.id])
    status = state(repo, third)
    assert (status.state, status.sources_differ, status.taken_numbers, status.current_numbers) == ('source_changed', True, [1, 2], [2, 1])


# --- an independent book

def test_an_independent_book_enters_the_series_with_nothing(tmp_path):
    repo, _, _, second, _, _ = crossover(tmp_path)
    assert second.series_start_version_id is None
    assert names(repo, second) == ['Герой B']
    assert state(repo, second) == SeriesStatus('independent')
    with pytest.raises(ValueError, match=store.NO_SOURCE):
        refresh(repo, second)


def test_a_book_that_became_independent_drops_the_snapshot_and_keeps_the_cards(tmp_path):
    from tests.series.test_series_memory import write_brief
    repo, item, first, second, third, scene = crossover(tmp_path, pick=(1, 2))
    brief = write_brief(repo, scene)
    assert repo.get_version(brief).stale is False
    third = put(repo, third, item, 3, 'Рік 2', sources=[])
    status = state(repo, third)
    assert (status.state, status.sources_differ, status.clears, status.current_numbers) == ('source_changed', True, True, [])
    cards = third.characters_version_id
    with pytest.raises(RevisionConflict):
        store.refresh_snapshot(repo, third.id, third.revision - 1)
    story, warnings, summary = refresh(repo, third)
    assert (story.series_start_version_id, story.characters_version_id, warnings) == (None, cards, [])
    assert summary == {'cards': 0, 'entries': 0, 'conflicts': 0, 'scenes': 0}
    assert state(repo, third) == SeriesStatus('independent')
    assert repo.get_version(brief).stale is True
    assert check_integrity(tmp_path).issues == []


def test_the_world_bible_is_a_source_of_an_independent_book(tmp_path):
    repo, item, _, _, third, _ = crossover(tmp_path)
    bible = store.create_bible(repo, item.id, 'Світ')
    scene = repo.create_scene(bible.id, SceneCreate(title='Світ', beats='Світ', character_ids=[]))
    p = prose(repo, scene, 'Магія є.')
    memory(repo, scene, MemoryJournal(schema_version=3), [_add_event('facts', 'Магія є', p.id, 'Магія є.', 0)])
    third = put(repo, third, item, 3, 'Рік 2', sources=[])
    assert (state(repo, third).state, state(repo, third).clears) == ('source_changed', False)
    refresh(repo, third)
    assert active_texts(snapshot(repo, third).journal) == ['Магія є']
    assert state(repo, third).state == 'fresh'


# --- a chosen book that is not there

def make_trashed(repo, item, first):
    trash(repo, first)
    return lambda: repo.set_story_trashed(first.id, repo.get_story(first.id, include_trashed=True).revision, True)


def make_outside(repo, item, first):
    store.set_story_series(repo, first.id, None, None, None, repo.get_story(first.id).revision)
    return lambda: put(repo, first, item, 1)


def make_later(repo, item, first):
    put(repo, first, item, 9)
    return lambda: put(repo, first, item, 1)


@pytest.mark.parametrize(('lose', 'reason', 'number'), [(make_trashed, 'trashed', 1), (make_outside, 'outside', None), (make_later, 'later', 9)])
def test_a_missing_chosen_book_stops_the_refresh_until_it_returns(tmp_path, lose, reason, number):
    repo, item, first, second, third, _ = crossover(tmp_path, pick=(1, 2))
    back = lose(repo, item, first)
    status = state(repo, third)
    assert (status.state, status.unavailable) == ('sources_unavailable', [
        {'id': first.id, 'title': 'Книга 1', 'number': number, 'reason': reason}])
    before = repo.get_story(third.id)
    with pytest.raises(ValueError, match='Вибраних книг зараз немає серед попередніх: Книга 1'):
        refresh(repo, third)
    assert repo.get_story(third.id) == before
    back()
    assert state(repo, third).state == 'fresh'


def test_a_missing_chosen_book_is_named_without_a_snapshot_and_beside_the_bible(tmp_path):
    repo, item, first, _, third, _ = crossover(tmp_path)
    store.create_bible(repo, item.id, 'Світ')
    with repo.write_transaction() as db:
        repo._save_story(db, repo.get_story(third.id).model_copy(update={'series_sources': ['gone'], 'series_start_version_id': None}))
    assert (state(repo, third).state, state(repo, third).unavailable) == ('sources_unavailable', [
        {'id': 'gone', 'title': None, 'number': None, 'reason': 'deleted'}])


# --- a prequel with a choice

def test_the_chosen_books_of_a_prequel_are_its_future(tmp_path):
    repo, item, first, second, third, _ = crossover(tmp_path, starts=(None, 'Рік 1', 'Рік -5'), pick=(1, 2))
    data = snapshot(repo, third)
    assert active_texts(data.journal) == []
    assert sorted(f['text'] for f in data.future) == ['Йде дощ', 'Маяк згас', 'Плащ', 'Халат']
    key = next(f['key'] for f in data.future if f['text'] == 'Йде дощ')
    store.save_decisions(repo, third.id, {key: 'past'}, repo.get_story(third.id).revision)
    assert snapshot(repo, third).source['chosen'] is True
    assert state(repo, third).state == 'fresh'


# --- HTTP and MCP

def test_the_api_saves_and_shows_the_choice(tmp_path):
    from fastapi.testclient import TestClient
    from storygen.application.settings import AppSettings
    from storygen.mcp.bridge import story_series
    from storygen.web.app import create_app
    repo, item, first, second, third, _ = crossover(tmp_path)
    url = f'/api/stories/{third.id}'
    with TestClient(create_app(AppSettings(data_dir=tmp_path)), base_url='http://127.0.0.1:8765') as client:
        def patch(**fields):
            return client.patch(f'{url}/series', json={'series_id': item.id, 'number': 3, 'start_text': 'Рік 2, опора 1',
                                                       'expected_revision': repo.get_story(third.id).revision, **fields})
        block = client.get(url).json()['series']
        assert (block['sources'], block['source_numbers'], block['automatic']) == (None, None, [second.id])
        assert patch(sources=[first.id, second.id]).status_code == 200
        assert patch().status_code == 200
        body = client.get(url).json()
        assert (body['series']['sources'], body['series']['automatic']) == ([first.id, second.id], [second.id])
        assert story_series(body)['sources'] == [1, 2]
        rows = client.get(f'/api/series/{item.id}').json()['books']
        assert [(r['sources'], r['automatic']) for r in rows] == [
            (None, []), ([], [first.id]), ([first.id, second.id], [second.id])]
        refused = patch(sources=[third.id])
        assert (refused.status_code, refused.json()['detail_original']) == (400, f'Некоректні дані: {NEW}')
        assert patch(sources=None).status_code == 200
        assert repo.get_story(third.id).series_sources is None
