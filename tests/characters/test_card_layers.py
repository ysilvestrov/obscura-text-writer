"""SERIES-S19: the layers of a card copied from an earlier book — which fields stand in a scene (neutral examples)."""
import json
from types import SimpleNamespace

import pytest

from storygen.characters.acquaintance import pre_story_known, protagonist
from storygen.characters.age import scene_ages
from storygen.characters.layers import effective_card, split_fields
from storygen.characters.models import CharacterEntry, load_characters
from storygen.characters.names import card_names, scene_name
from storygen.characters.projection import project_characters

SCENES = [SimpleNamespace(id=f's{n}', story_id='own', position=n - 1, trashed_at=None, character_ids=['A', 'B'], beats='') for n in (1, 2, 3)]


def layer(book='one', number=1, revealed=None, later=False):
    return {'story_id': book, 'number': number, 'revealed': revealed, 'later': later, 'world': False}


def entry(id, text, inherited=None, scene=None):
    item = {'id': id, 'text': text, 'origin': 'author', 'sources': [], 'availability': 'from_scene' if scene else 'timeless',
            'available_from_scene_id': scene}
    return {**item, 'inherited': inherited} if inherited else item


def cards(*entries, **others):
    rows = {'A': list(entries), **others}
    return load_characters(json.dumps([{'schema_version': 2, 'id': id, 'name': f'Герой {id}', 'entries': rows[id]} for id in rows]))


def texts(card, scene=None):
    return [e.text for e in effective_card(card, {s.id: s for s in SCENES}, SCENES[scene - 1] if scene else None).entries]


def test_fields_end_at_a_field_a_blank_line_or_the_end():
    blocks = split_fields('Вступ\n**Вік:** 30\n- Стосунки: друг\n  і сусід\n\nВільний текст о 10:30\nТло: —')
    assert [(b.key, b.text, b.empty) for b in blocks] == [
        (None, 'Вступ', False), ('age', '**Вік:** 30', False), ('стосунки', '- Стосунки: друг\n  і сусід', False),
        (None, '\nВільний текст о 10:30', False), ('тло', 'Тло: —', True)]


@pytest.mark.parametrize('line,key', [('Role: Protagonist', 'role'), ('Протагоніст', 'role'), ('Знайома з: Б', 'known'),
                                      ('Other name: Bo', 'names'), ('Age: 30', 'age'), ('ІМ’Я  батька: В', "ім'я батька")])
def test_fields_of_other_rules_have_one_key_in_both_languages(line, key):
    assert [b.key for b in split_fields(line)] == [key]


def test_own_field_replaces_the_inherited_one_and_nothing_else():
    card, = cards(entry('e1', 'Вік: 30\nСтосунки: чужинець\nХарактер: тихий', layer()), entry('e2', 'стосунки: друг\nНове: так'))
    assert texts(card, 1) == ['Вік: 30\nХарактер: тихий', 'стосунки: друг\nНове: так']


def test_an_entry_with_every_field_replaced_is_gone():
    card, = cards(entry('e1', 'Стосунки: чужинець', layer()), entry('e2', 'Стосунки: друг'))
    assert texts(card, 1) == ['Стосунки: друг']


def test_text_without_fields_replaces_nothing():
    card, = cards(entry('e1', 'Стосунки: чужинець', layer()), entry('e2', 'Тепер вони друзі'))
    assert texts(card, 1) == ['Стосунки: чужинець', 'Тепер вони друзі']


def test_from_scene_entry_replaces_only_from_its_scene():
    card, = cards(entry('e1', 'Стосунки: чужинець', layer()), entry('e2', 'Стосунки: друг', scene='s2'))
    assert texts(card, 1) == ['Стосунки: чужинець', 'Стосунки: друг']  # the reader leaves out the unavailable entry itself
    assert texts(card, 2) == ['Стосунки: друг']
    assert texts(card) == ['Стосунки: чужинець', 'Стосунки: друг']
    assert project_characters([card], SCENES, 's1').excluded_count == 1


def test_empty_value_removes_the_inherited_field_and_itself():
    card, = cards(entry('e1', 'Стосунки: чужинець\nВік: 30', layer()), entry('e2', 'Стосунки: —\nТло: —'))
    assert texts(card, 1) == ['Вік: 30', 'Тло: —']


def test_a_card_without_layers_is_returned_as_it_is():
    card, = cards(entry('e1', 'Стосунки: —'), entry('e2', 'Стосунки: друг'))
    assert effective_card(card, {}, None) is card


def test_own_entries_do_not_replace_each_other():
    card, = cards(entry('e1', 'Вік: 30', layer()), entry('e2', 'Стосунки: друг'), entry('e3', 'Стосунки: сусід'))
    assert texts(card, 1) == ['Вік: 30', 'Стосунки: друг', 'Стосунки: сусід']


def test_a_later_layer_and_a_later_revelation_replace():
    card, = cards(entry('e1', 'Вік: 15\nТло: село', layer()), entry('e2', 'Вік: 16', layer(revealed=2)),
                  entry('e3', 'Вік: 18', layer(revealed=10)), entry('e4', 'Тло: місто', layer('two', 2)))
    assert texts(card, 1) == ['Вік: 18', 'Тло: місто']
    assert scene_ages([card], SCENES, 's1')['A'] == 'adult'


def test_the_future_of_a_prequel_is_hidden_and_replaces_nothing():
    card, = cards(entry('e1', 'Вік: 30', layer(later=True)), entry('e2', "Вік: 40\nІнше ім'я: Маска", layer(revealed=3, later=True)))
    assert texts(card, 1) == ['Вік: 30']
    assert scene_name(card, {s.id: s for s in SCENES}, SCENES[0]) == ('Герой A', [])
    assert card_names(card) == ['Герой A', 'Маска']  # a plan still resolves the name


def test_names_and_acquaintances_add_up():
    found = cards(entry('e1', "Інше ім'я: Перший\nЗнайомий з: Герой B", layer()), entry('e2', "Інше ім'я: Другий\nЗнайомий з: Герой C"),
                  B=[], C=[])
    assert card_names(found[0]) == ['Герой A', 'Перший', 'Другий']
    assert pre_story_known(found, SCENES, 's1', 'A') == ({'B', 'C'}, [])


@pytest.mark.parametrize('before,own,verdict', [('Вік: 30', 'Вік: 17', 'minor'), ('Вік: 16', 'Вік: 20', 'adult'), ('Вік: 30', 'Вік: —', 'unknown')])
def test_own_age_replaces_the_inherited_one(before, own, verdict):
    card, = cards(entry('e1', before, layer()), entry('e2', own))
    assert scene_ages([card], SCENES, 's1')['A'] == verdict


def test_own_role_decides_the_protagonist():
    found = cards(entry('e1', 'Роль у творі: Головний герой', layer()), entry('e2', 'Роль у творі: Сусід'),
                  B=[entry('e3', 'Роль у творі: Головна героїня', layer('two', 2))])
    assert protagonist(found, SCENES) == ('B', [])


def test_an_entry_without_a_layer_is_stored_as_before():
    plain = CharacterEntry.model_validate(entry('e1', 'Лікарка'))
    assert 'inherited' not in plain.model_dump()
    assert plain.model_dump_json() == ('{"id":"e1","text":"Лікарка","availability":"timeless","available_from_scene_id":null,'
                                       '"origin":"author","sources":[]}')
    marked = CharacterEntry.model_validate(entry('e1', 'Лікарка', layer(revealed=2)))
    assert marked.model_dump()['inherited'] == layer(revealed=2)
