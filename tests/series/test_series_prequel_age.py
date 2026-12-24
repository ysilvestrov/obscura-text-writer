"""RATING-002-S04: an age copied from an earlier book of the series is counted back to the time of the scene."""
import pytest

from storygen.characters.age import recounted_ages, scene_ages
from storygen.characters.models import CharacterEntry, CharacterRecord, EntryLayer
from storygen.domain import ContentRating, Scene, SceneCreate
from storygen.generation.context import build_context
from storygen.memory import series_calendar
from storygen.memory.series_calendar import age_distances, days_before
from storygen.onboarding.ages import range_ages, write_ages
from storygen.storage import series as store
from storygen.web.localization import diagnostic
from tests.memory.test_core_review import role
from tests.series.test_series_card_layers import entry, give, pair

NOW = Scene(id='1', story_id='s', title='x', position=0, character_ids=['A'])
MEMORY = Scene(id='1', story_id='s', title='x', position=0, character_ids=['A'], flashback=True)


def copied(text, *own, **layer):
    entries = [CharacterEntry(id='i', text=text, availability='timeless', origin='author',
                              inherited=EntryLayer(story_id='b1', number=1, **layer)),
               *(CharacterEntry(id=f'o{n}', text=line, availability='timeless', origin='author') for n, line in enumerate(own))]
    return [CharacterRecord(id='A', name='Анна', entries=entries)]


def verdict(cards, before=None, scene=NOW):
    return scene_ages(cards, [scene], '1', before)['A']


@pytest.mark.parametrize('text,days,expected', [
    ('Вік: 33', 0, 'adult'), ('Вік: дорослий', 0, 'adult'), ('Вік: 16', 0, 'minor'),
    ('Вік: 33', 7305, 'unknown'), ('Вік: 38', 7305, 'adult'), ('Вік: 37', 7305, 'unknown'),
    ('Вік: 19', 365, 'adult'), ('Вік: 19', 366, 'unknown'), ('Вік: 20', 366, 'adult'),
    ('Вік: 21', 1096, 'unknown'), ('Вік: 22', 1096, 'adult'), ('Вік: 18', 5, 'unknown'), ('Вік: 19', 5, 'adult'),
    ('Вік: дорослий', 5, 'unknown'), ('Вік: 16', 5, 'minor'), ('Вік: 20-40', 1100, 'unknown'),
    ('Вік: 33', None, 'unknown'), ('Вік: дорослий', None, 'unknown'), ('Вік: 16', None, 'minor')])
def test_an_age_of_a_later_book_is_counted_back(text, days, expected):
    assert verdict(copied(text, later=True), {'b1': (days, None)}) == expected


def test_an_unknown_distance_stops_only_a_prequel_and_a_flashback():
    ordinary = copied('Вік: 33')
    assert verdict(ordinary, {'b1': (None, None)}) == 'adult'
    assert verdict(ordinary, {'b1': (None, None)}, MEMORY) == 'unknown'
    # A caller without the distances errs on the safe side.
    assert verdict(ordinary) == 'adult'
    assert verdict(ordinary, scene=MEMORY) == 'unknown'
    assert verdict(copied('Вік: 33', later=True)) == 'unknown'


def test_an_age_revealed_inside_a_book_counts_from_its_end():
    cards = copied('Вік: 19', revealed=20)
    assert verdict(cards, {'b1': (0, 0)}) == 'adult'
    assert verdict(cards, {'b1': (0, 2191)}) == 'unknown'
    assert verdict(cards, {'b1': (5, 2196)}) == 'unknown'
    # The end is unknown: the start proves nothing about a revealed age.
    assert verdict(cards, {'b1': (0, None)}, MEMORY) == 'unknown'
    assert verdict(cards, {'b1': (0, None)}) == 'adult'


def test_the_world_bible_and_the_authors_own_age_are_not_counted_back():
    assert verdict(copied('Вік: 33', world=True), {'b1': (7305, 7305)}) == 'adult'
    assert verdict(copied('Вік: 33', world=True), scene=MEMORY) == 'adult'
    assert verdict(copied('Вік: 33', 'Вік: 18', later=True), {'b1': (7305, None)}) == 'adult'
    assert verdict(copied('Вік: 33', 'Вік: 13', later=True), {'b1': (7305, None)}) == 'minor'


def test_recounted_ages_name_the_book_only_when_nothing_else_is_wrong():
    before = {'b1': (7305, None)}
    cards = copied('Вік: 33', later=True)
    assert recounted_ages(cards, [NOW], '1', before) == {'A': cards[0].entries[0].inherited}
    assert recounted_ages(copied('Вік: 40', later=True), [NOW], '1', before) == {}
    assert recounted_ages(copied('Вік: 16', later=True), [NOW], '1', before) == {}
    assert recounted_ages(copied('Вік: ?', later=True), [NOW], '1', before) == {}
    broken = copied('Вік: 33', later=True)
    broken[0].entries.append(CharacterEntry(id='x', text='Вік: 30', availability='from_scene', available_from_scene_id='nope', origin='author'))
    assert recounted_ages(broken, [NOW], '1', before) == {}


def distances(tmp_path, start, *plans, end='день 20'):
    """Days from each scene of book 2 to the start and the end of book 1."""
    repo, _, first, second = pair(tmp_path, entry('e1', 'Вік: 33'), starts=(None, start))
    for beats, flashback in plans:
        repo.create_scene(second.id, SceneCreate(title='x', beats=beats, character_ids=['A'], flashback=flashback))
    view = repo.context_view(second.id)
    scenes = view.list_scenes(second.id)
    return [days_before(view, view.story, scenes, s, [first.id])[first.id] for s in scenes]


def test_the_distance_to_an_earlier_book(tmp_path):
    assert distances(tmp_path, 'Рік -20', ('Початок: рік 3, день 1', False), ('План.', False), ('План.', True),
                     ('Початок: рік -30 (спогад)', False)) == [
        (7305, 7324), (6209, 6228), (7305, 7324), (None, None), (18263, 18282)]


def test_a_scene_of_a_prequel_after_the_later_book_began_is_not_earlier(tmp_path):
    assert distances(tmp_path, 'Рік -1', ('Початок: рік 3, день 1', False)) == [(365, 384), (0, 0)]


def test_an_ordinary_book_is_later_and_its_far_flashback_is_not(tmp_path):
    assert distances(tmp_path, 'Рік 2', ('Початок: рік -30 (спогад)', False)) == [(0, 0), (10228, 10247)]


def test_a_book_off_the_axis_or_out_of_the_series_has_no_distance(tmp_path):
    repo, _, first, second = pair(tmp_path, entry('e1', 'Вік: 33'), starts=(None, 'Рік -20'))
    store.set_story_series(repo, second.id, None, None, None, repo.get_story(second.id).revision)
    view = repo.context_view(second.id)
    scenes = view.list_scenes(second.id)
    assert days_before(view, view.story, scenes, scenes[0], [first.id, 'other']) == {first.id: (None, None), 'other': (None, None)}


def test_a_book_without_an_inherited_age_does_not_read_the_calendar(tmp_path, monkeypatch):
    repo, _, _, second = pair(tmp_path, entry('e1', 'Тло: море'), starts=(None, 'Рік -20'))
    monkeypatch.setattr(series_calendar, 'read_calendar', None)
    view = repo.context_view(second.id)
    scenes = view.list_scenes(second.id)
    from storygen.characters.models import load_characters
    assert age_distances(view, view.story, scenes, scenes[0], load_characters(view.read_text(view.story.characters_version_id))) == {}


def rated(repo, story, sexual=1):
    repo.update_story_rating(story.id, ContentRating(sexual=sexual, violence=0, themes=0), repo.get_story(story.id).revision)


def refusal(repo, story):
    with pytest.raises(ValueError) as error:
        build_context(repo, repo.list_scenes(story.id)[0].id, 'brief', role())
    return str(error.value)


COUNTED = ('вік персонажа «Герой A» записано в книзі 1, і календар серії не підтверджує, що під час цієї сцени персонаж уже '
           'дорослий: допишіть вік на час сцени')


def test_a_prequel_stops_a_sexual_scene_and_names_the_book(tmp_path):
    repo, _, _, second = pair(tmp_path, entry('e1', 'Вік: 33'), starts=(None, 'Рік -20'))
    rated(repo, second)
    message = refusal(repo, second)
    assert f'а {COUNTED}. Допишіть у картку' in message
    english = diagnostic(message, 'en')
    assert ('the age of character “Герой A” is recorded in book 1, and the series calendar does not confirm that the character is '
            'already an adult in this scene: add the age at the time of the scene.') in english
    assert 'персонаж' not in english


def test_the_authors_own_age_lets_the_prequel_scene_through(tmp_path):
    repo, _, _, second = pair(tmp_path, entry('e1', 'Вік: 33'), starts=(None, 'Рік -20'))
    rated(repo, second)
    write_ages(repo, second.id, repo.get_story(second.id).revision, {'A': '18'})
    assert build_context(repo, repo.list_scenes(second.id)[0].id, 'brief', role()).stage == 'brief'


def test_a_near_prequel_and_a_scene_without_sexual_content_are_not_stopped(tmp_path):
    repo, _, _, second = pair(tmp_path / 'near', entry('e1', 'Вік: 33'), starts=(None, 'День -5'))
    rated(repo, second)
    assert build_context(repo, repo.list_scenes(second.id)[0].id, 'brief', role()).stage == 'brief'
    repo, _, _, second = pair(tmp_path / 'zero', entry('e1', 'Вік: 33'), starts=(None, 'Рік -20'))
    rated(repo, second, sexual=0)
    assert build_context(repo, repo.list_scenes(second.id)[0].id, 'brief', role()).stage == 'brief'


def test_the_list_keeps_each_characters_own_reason(tmp_path):
    repo, _, _, second = pair(tmp_path, entry('e1', 'Вік: 33'), starts=(None, 'Рік -20'))
    rated(repo, second)
    give(repo, second, entry('b1', 'Лікар.'), id='B', name='Герой B')
    scene = repo.list_scenes(second.id)[0]
    repo.update_scene_metadata(scene.id, {'character_ids': ['A', 'B']}, scene.revision)
    message = refusal(repo, second)
    assert f'{COUNTED}; персонаж «Герой B» не має вказаного віку.' in message
    english = diagnostic(message, 'en')
    assert 'at the time of the scene; character “Герой B” has no age specified.' in english
    assert 'персонаж' not in english


def test_a_layer_without_a_number_has_its_own_words(tmp_path):
    from storygen.rating.guard import SERIES_UNNUMBERED
    message = SERIES_UNNUMBERED.format(name='Анна')
    assert message == ('вік персонажа «Анна» записано в іншій книзі серії, і календар серії не підтверджує, що під час цієї сцени '
                       'персонаж уже дорослий: допишіть вік на час сцени')
    assert diagnostic(message, 'en') == (
        'the age of character “Анна” is recorded in another book of the series, and the series calendar does not confirm that the '
        'character is already an adult in this scene: add the age at the time of the scene')


def test_the_wizard_asks_for_the_age_and_takes_the_answer(tmp_path):
    repo, _, _, second = pair(tmp_path, entry('e1', 'Вік: 33'), starts=(None, 'Рік -20'))
    rated(repo, second)
    ids = [repo.list_scenes(second.id)[0].id]
    view = repo.context_view(second.id)
    assert range_ages(view, view.story, ids)['missing'] == [{'card_id': 'A', 'name': 'Герой A'}]
    write_ages(repo, second.id, repo.get_story(second.id).revision, {'A': '19'})
    view = repo.context_view(second.id)
    assert range_ages(view, view.story, ids)['missing'] == []
