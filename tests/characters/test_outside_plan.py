"""CHARACTER-TIME-S05: which inherited cards the plan of the book never names (neutral examples)."""
import pytest

from storygen.characters.models import CharacterRecord
from storygen.characters.outside_plan import outside_plan, unmarked_ids
from storygen.characters.service import read_character_material, save_character_material
from storygen.domain import Arc, BookStructure, Part, Scene, SceneNarrator, Story
from tests.series.test_series_card_layers import entry, give, pair, refresh

LAYER = {'story_id': 'book-1', 'number': 1}


def record(id, name, *texts, inherited=True, availability='timeless'):
    return CharacterRecord.model_validate({'schema_version': 2, 'id': id, 'name': name, 'entries': [
        {'id': f'{id}-{n}', 'text': text, 'availability': availability, 'origin': 'author',
         **({'inherited': LAYER} if inherited else {})} for n, text in enumerate(texts)]})


CARDS = [record('A', 'Анна', 'Вік: 30'), record('B', 'Богдан', 'Вік: 40'), record('C', 'Віра', 'Вік: 50'),
         record('own', 'Гнат', 'Вік: 60', inherited=False)]


def scene(position=0, **fields):
    return Scene(id=f's{position}', story_id='s', title='Сцена', position=position, **fields)


def story(**fields):
    return Story(id='s', title='Книга', **fields)


def test_only_inherited_cards_outside_every_cast_are_listed_in_card_order():
    assert outside_plan(story(), CARDS, [scene(character_ids=['B'])]) == ['A', 'C']


def test_a_book_without_a_cast_lists_nothing():
    assert outside_plan(story(), CARDS, [scene(), scene(1, narrator=SceneNarrator(person='first', character_id='A'))]) == []


def test_a_scene_in_the_trash_does_not_count():
    assert outside_plan(story(), CARDS, [scene(character_ids=['B']), scene(1, character_ids=['A'], trashed_at='2026-12-25')]) == ['A', 'C']


def test_the_narrator_of_the_field_is_in_the_plan():
    narrator = SceneNarrator(person='first', character_id='A')
    assert outside_plan(story(), CARDS, [scene(character_ids=['B'], narrator=narrator)]) == ['C']


def test_the_narrator_line_of_the_plan_wins_over_the_field():
    narrator = SceneNarrator(person='first', character_id='A')
    planned = scene(character_ids=['B'], narrator=narrator, beats='Оповідач: від першої особи, Віра')
    assert outside_plan(story(), CARDS, [planned]) == ['A']


def test_the_protagonist_of_an_arc_is_in_the_plan():
    structure = BookStructure(parts=[Part(id='p', title='Частина', arcs=[Arc(id='a', title='Арка', protagonist_id='C')])])
    assert outside_plan(story(book_structure=structure), CARDS, [scene(character_ids=['B'])]) == ['A']


@pytest.mark.parametrize('other, listed', [
    (record('D', 'анна', 'Вік: 20'), ['C']),  # two card names «Анна»: the plan may mean either
    (record('D', 'Дарина', "Інше ім'я: Анна"), ['A', 'C', 'D']),  # an other name gives way to the card name
])
def test_a_card_with_an_ambiguous_name_is_not_listed(other, listed):
    assert outside_plan(story(), [*CARDS, other], [scene(character_ids=['B'])]) == listed


def test_unmarked_cards_keep_their_order():
    cards = [record('A', 'Анна', 'Опис', availability='unclassified'), CARDS[1], record('Z', 'Яна', 'Опис', availability='unclassified')]
    assert unmarked_ids(cards) == ['A', 'Z']


def test_the_page_gets_the_lists_on_load_and_on_save(tmp_path):
    repo, _, first, second = pair(tmp_path, entry('e1', 'Вік: 30'))
    give(repo, first, entry('e2', 'Вік: 40'), id='X', name='Герой X')
    refresh(repo, second)
    loaded = read_character_material(repo, second.id)
    assert (loaded['outside_plan'], loaded['unmarked']) == (['X'], [])
    cards = loaded['cards']
    next(card for card in cards if card['id'] == 'A')['entries'].append(entry(None, 'Нове', availability='unclassified'))
    saved = save_character_material(repo, second.id, cards, loaded['revision'])
    assert (saved['outside_plan'], saved['unmarked']) == (['X'], ['A'])
