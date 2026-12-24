"""SERIES-S20, S22: the heroes' earlier meetings in requests; replaced fields and the records since then on the page
(neutral examples)."""
import pytest

from storygen.characters.acquaintance import acquaintance_material
from storygen.characters.service import read_character_material, save_character_material
from storygen.domain import SceneCreate, SeriesStart, StoryCreate
from storygen.memory.journal import MemoryJournal, _add_event
from storygen.storage import series as store
from storygen.storage.repository import Repository
from storygen.storage.snapshots import build_dependency_snapshot, compare_snapshot, selector_value
from storygen.dependency_models import DependencySelector
from tests.memory.test_core_review import role
from tests.series.helpers import card, memory, prose, publish_cards
from tests.series.test_series_calendar import put
from tests.series.test_series_card_layers import entry, pair, refresh

HERO = entry('e1', 'Роль у творі: Головний герой')


def saga(tmp_path, starts=(None, 'Рік 2'), known=(), beats='Початок: день 1'):
    """Book 1: A meets B on day 1 and C on day 20, with a record of each day; book 2 has a scene with all of them."""
    repo = Repository(tmp_path)
    item = store.create_series(repo, 'Сага')
    first = repo.create_story(StoryCreate(title='А'))
    publish_cards(repo, first, [card('A', 'Герой A', [HERO, *known]), card('B', 'Герой B'), card('C', 'Герой C'), card('D', 'Герой D')])
    past = MemoryJournal(schema_version=3)
    for n, cast in ((1, ['A', 'B']), (20, ['A', 'B', 'C'])):
        scene = repo.create_scene(first.id, SceneCreate(title=f'Сцена {n}', beats=f'Початок: день {n}', character_ids=cast))
        version = prose(repo, scene, f'Подія дня {n}.')
        past = memory(repo, scene, past, [_add_event('character_states', f'стан дня {n}', version.id, f'Подія дня {n}.', 0, ['A'])])
    first = put(repo, first, item, 1, starts[0])
    second = repo.create_story(StoryCreate(title='Б'))
    repo.create_scene(second.id, SceneCreate(title='Сцена 1', beats=beats, character_ids=['A', 'B', 'C', 'D']))
    return repo, first, put(repo, second, item, 2, starts[1])


def known_line(repo, story):
    view = repo.context_view(story.id)
    return acquaintance_material(view, view.story, view.list_scenes(story.id)[0], 'draft')[0].splitlines()[1]


def met_value(repo, story):
    view = repo.context_view(story.id)
    scene = view.list_scenes(story.id)[0]
    return selector_value(view, DependencySelector(kind='scene', owner_id=scene.id, field='series_met', expected=None))


def test_the_request_tells_the_book_of_a_meeting(tmp_path):
    repo, _, second = saga(tmp_path)
    assert known_line(repo, second) == 'Знайомі: Герой B (кн. 1, ~2 р. тому); Герой C (кн. 1, ~1 р. 11 міс. тому)'
    assert met_value(repo, second) == ['B|кн. 1, ~2 р. тому', 'C|кн. 1, ~1 р. 11 міс. тому']


def test_a_meeting_has_only_its_book_when_the_time_is_unknown(tmp_path):
    repo, _, second = saga(tmp_path, starts=(None, None))
    assert known_line(repo, second) == 'Знайомі: Герой B (кн. 1); Герой C (кн. 1)'


def test_an_acquaintance_from_the_card_of_a_book_is_before_that_book(tmp_path):
    repo, _, second = saga(tmp_path, known=[entry('e2', 'Знайомий з: Герой C, Герой D')])
    assert known_line(repo, second) == ('Знайомі: Герой B (кн. 1, ~2 р. тому); Герой C (до початку кн. 1, понад ~2 р. тому); '
                                        'Герой D (до початку кн. 1, понад ~2 р. тому)')


def test_the_authors_own_acquaintance_gives_way_to_a_known_book(tmp_path):
    repo, _, second = saga(tmp_path)
    cards = read_character_material(repo, second.id)['cards']
    cards[0]['entries'].append(entry(None, 'Знайомий з: Герой B, Герой D'))
    save_character_material(repo, second.id, cards, repo.get_story(second.id).revision)
    assert known_line(repo, second) == 'Знайомі: Герой B (кн. 1, ~2 р. тому); Герой C (кн. 1, ~1 р. 11 міс. тому); Герой D (до початку історії)'


def test_a_prequel_does_not_know_whom_its_hero_meets_later(tmp_path):
    repo, _, second = saga(tmp_path, starts=(None, 'Рік -3'))
    assert known_line(repo, second) == 'Ще не представлені: Герой B; Герой C; Герой D'
    assert met_value(repo, second) is None


def test_books_that_overlap_tell_only_the_meetings_before_the_scene(tmp_path):
    repo, _, second = saga(tmp_path, starts=(None, 'День 10'))
    assert known_line(repo, second) == 'Знайомі: Герой B (кн. 1, ~10 дн. тому)'


def test_a_changed_meeting_makes_the_task_stale(tmp_path):
    repo, first, second = saga(tmp_path)
    scene = repo.list_scenes(second.id)[0]
    taken = {scope: build_dependency_snapshot(repo.context_view(second.id), scene.id, scope, role(), []) for scope in ('brief', 'memory')}
    assert {scope: [s.expected for s in snapshot.selectors if s.field == 'series_met'] for scope, snapshot in taken.items()} == {
        'brief': [['B|кн. 1, ~2 р. тому', 'C|кн. 1, ~1 р. 11 міс. тому']], 'memory': []}
    meeting = repo.list_scenes(first.id)[0]
    repo.update_scene_metadata(meeting.id, {'character_ids': ['A']}, meeting.revision)
    refresh(repo, second)
    assert met_value(repo, second) == ['B|кн. 1, ~1 р. 11 міс. тому', 'C|кн. 1, ~1 р. 11 міс. тому']
    changed = compare_snapshot(repo.context_view(second.id), taken['brief'])
    assert 'series_met' in [change.selector.field for change in changed if change.selector]


def test_the_earliest_meeting_wins_by_its_own_day(tmp_path):
    # Book 1 begins first, but the hero meets C there only on day 20; the card of book 2 knows C before day 10.
    repo, first, second = saga(tmp_path, starts=(None, 'День 10'))
    cards = read_character_material(repo, second.id)['cards']
    cards[0]['entries'].append(entry(None, 'Знайомий з: Герой C'))
    save_character_material(repo, second.id, cards, repo.get_story(second.id).revision)
    scene = repo.list_scenes(second.id)[0]
    version = prose(repo, scene, 'Б: подія.')
    memory(repo, scene, MemoryJournal(schema_version=3), [_add_event('facts', 'Б: подія', version.id, 'Б: подія.', 0)])
    third = repo.create_story(StoryCreate(title='В'))
    repo.create_scene(third.id, SceneCreate(title='Сцена 1', beats='Початок: день 1', character_ids=['A', 'B', 'C']))
    third = store.set_story_series(repo, third.id, first.series_id, 3, SeriesStart(offset='День 50', anchor=1), repo.get_story(third.id).revision,
                                   sources=[first.id, second.id])
    assert known_line(repo, third) == 'Знайомі: Герой B (кн. 1, ~50 дн. тому); Герой C (до початку кн. 2, понад ~40 дн. тому)'


def test_a_book_out_of_the_series_tells_of_its_layers_as_before(tmp_path):
    repo, _, second = saga(tmp_path, known=[entry('e2', 'Знайомий з: Герой C')])
    store.set_story_series(repo, second.id, None, None, None, second.revision)
    assert known_line(repo, second) == 'Знайомі: Герой C (до початку історії)'


def test_a_book_without_a_snapshot_has_no_earlier_meetings(tmp_path):
    repo, first, _ = saga(tmp_path)
    assert met_value(repo, first) is None


def test_the_page_tells_the_replaced_fields(tmp_path):
    repo, _, _, second = pair(tmp_path, entry('e1', 'Вік: 30\nСтосунки: чужинець\nТло: село\n\nВільний текст'))
    later = repo.create_scene(second.id, SceneCreate(title='2', beats='Початок: день 2', character_ids=['A']))
    cards = read_character_material(repo, second.id)['cards']
    cards[0]['entries'] += [entry(None, 'Стосунки: друг'), entry(None, 'Тло: місто', later.id)]
    data = save_character_material(repo, second.id, cards, repo.get_story(second.id).revision)
    assert data['layers'] == {'A': {'e1': [
        {'key': 'age', 'label': 'Вік', 'text': 'Вік: 30', 'replaceable': True, 'replaced': False, 'replaced_from': None},
        {'key': 'стосунки', 'label': 'Стосунки', 'text': 'Стосунки: чужинець', 'replaceable': False, 'replaced': True, 'replaced_from': None},
        {'key': 'тло', 'label': 'Тло', 'text': 'Тло: село', 'replaceable': True, 'replaced': False, 'replaced_from': 2},
        {'key': None, 'label': None, 'text': '\nВільний текст', 'replaceable': False, 'replaced': False, 'replaced_from': None}]}}


@pytest.mark.parametrize('line', ["Інше ім'я: Б", 'Знайомий з: Б', 'Стосунки: —'])
def test_what_cannot_be_replaced_has_no_button(tmp_path, line):
    repo, _, _, second = pair(tmp_path, entry('e1', line))
    block, = read_character_material(repo, second.id)['layers']['A']['e1']
    assert (block['replaceable'], block['replaced']) == (False, False)


def test_the_future_of_a_prequel_has_no_button(tmp_path):
    repo, _, _, second = pair(tmp_path, lambda s: entry('e1', 'Вік: 30', s[1].id), starts=(None, 'Рік -3'))
    block, = read_character_material(repo, second.id)['layers']['A']['e1']
    assert (block['replaceable'], block['replaced']) == (False, False)


def test_the_page_tells_what_happened_since(tmp_path):
    repo, first, second = saga(tmp_path)
    assert read_character_material(repo, second.id)['since'] == {'A': [
        {'text': 'стан дня 20', 'mark': {'uk': '[кн. 1, ~1 р. 11 міс. тому]', 'en': '[book 1, ~1 yr 11 mo ago]'}},
        {'text': 'стан дня 1', 'mark': {'uk': '[кн. 1, ~2 р. тому]', 'en': '[book 1, ~2 yr ago]'}}]}
    alone = read_character_material(repo, first.id)
    assert (alone['since'], alone['layers']) == ({}, {})
