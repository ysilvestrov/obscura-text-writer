"""SERIES-S19, S20, S21: cards copied from earlier books — their layers, headings, refresh and protection (neutral examples)."""
import json

import pytest

from storygen.book.series import card_hash
from storygen.characters.context import character_material
from storygen.characters.models import load_characters
from storygen.characters.service import (LAYER_FOREIGN, LAYER_LOCKED, preview_character_material, read_character_material,
                                         save_character_material)
from storygen.generation.audit_context import _reference
from storygen.mcp.character_changes import apply_changes
from storygen.onboarding.ages import write_ages
from storygen.storage import series as store
from storygen.storage.integrity import check_integrity
from storygen.storage.repository import Repository
from tests.series.helpers import card, prose, publish_cards
from tests.series.test_series_calendar import put, saga, third_book, written


def entry(id, text, scene=None, **fields):
    return {'id': id, 'text': text, 'availability': 'from_scene' if scene else 'timeless', 'available_from_scene_id': scene,
            'origin': 'author', 'sources': [], **fields}


def hero(repo, story, id='A'):
    return next(c for c in load_characters(repo.read_text(repo.get_story(story.id).characters_version_id)) if c.id == id)


def rows(card):
    return [(e.text, (e.inherited.number, e.inherited.revealed, e.inherited.later) if e.inherited else None) for e in card.entries]


def give(repo, story, *entries, id='A', name='Герой A'):
    others = [c.model_dump() for c in load_characters(repo.read_text(repo.get_story(story.id).characters_version_id)) if c.id != id]
    publish_cards(repo, story, [card(id, name, entries), *others])


def refresh(repo, story):
    return store.refresh_snapshot(repo, story.id, repo.get_story(story.id).revision)


def pair(tmp_path, *entries, starts=(None, 'Рік 2')):
    """Book 1 of two scenes whose hero has the entries, and book 2 that starts from it."""
    repo = Repository(tmp_path)
    item = store.create_series(repo, 'Сага')
    first = put(repo, written(repo, 'А', ('день 1', 'день 20')), item, 1, starts[0])
    scenes = repo.list_scenes(first.id)
    give(repo, first, *(e(scenes) if callable(e) else e for e in entries))
    from storygen.domain import SceneCreate, StoryCreate
    second = repo.create_story(StoryCreate(title='Б'))
    scene = repo.create_scene(second.id, SceneCreate(title='Сцена 1', beats='Початок: день 1', character_ids=['A']))
    prose(repo, scene, 'Б: подія 1.')
    second = put(repo, second, item, 2, starts[1])
    return repo, item, first, second


def old_copy(repo, story, *edits, id='A'):
    """The cards as they were before the layers, then with the author's edits of the hero."""
    cards = [c.model_dump() for c in load_characters(repo.read_text(repo.get_story(story.id).characters_version_id))]
    for c in cards:
        for e in c['entries']:
            e.pop('inherited', None)
    publish_cards(repo, story, cards)
    if edits:
        give(repo, story, *edits, id=id)


def text(repo, story, scene=0):
    view = repo.context_view(story.id)
    return character_material(view, view.story, view.list_scenes(story.id)[scene])[0]


def test_a_copy_has_the_layer_of_its_book(tmp_path):
    repo, _, first, second = pair(tmp_path, entry('e1', 'Вік: 30'), lambda s: entry('e2', 'Тло: таємниця', s[1].id))
    assert rows(hero(repo, second)) == [('Вік: 30', (1, None, False)), ('Тло: таємниця', (1, 2, False))]
    assert [(e.id, e.availability, e.inherited.story_id) for e in hero(repo, second).entries] == [
        ('e1', 'timeless', first.id), ('e2', 'timeless', first.id)]
    assert check_integrity(repo.root).ok


def test_the_request_tells_the_layers(tmp_path):
    repo, _, first, second = pair(tmp_path, entry('e1', 'Стосунки: чужинець\nВік: 30'), lambda s: entry('e2', 'Тло: таємниця', s[1].id))
    cards = read_character_material(repo, second.id)['cards']
    cards[0]['entries'].append(entry(None, 'Стосунки: друг'))
    save_character_material(repo, second.id, cards, repo.get_story(second.id).revision)
    expected = ('ПЕРСОНАЖ: Герой A\nСТАНОМ НА ПОЧАТОК КНИГИ 1 (~2 р. тому). Пізніші події та відомості нижче важливіші за цей опис:\n'
                '— Вік: 30\n\nСТАЛО ВІДОМО В КНИЗІ 1:\n— Тло: таємниця\n\nПОЗАЧАСОВІ ВІДОМОСТІ\n— Стосунки: друг')
    request = text(repo, second)
    assert request.endswith(expected)
    view = repo.context_view(second.id)
    scene = view.list_scenes(second.id)[0]
    assert request in _reference(view, view.story, scene, view.list_scenes(second.id), [])
    preview = preview_character_material(repo, second.id, read_character_material(repo, second.id)['cards'], scene.id)
    assert preview['text'] == expected


def test_the_heading_has_no_time_without_a_place_on_the_axis(tmp_path):
    repo, _, _, second = pair(tmp_path, entry('e1', 'Вік: 30'), starts=(None, None))
    assert 'СТАНОМ НА ПОЧАТОК КНИГИ 1. Пізніші події' in text(repo, second)


def test_the_headings_in_english():
    from storygen.characters.models import EntryLayer
    from storygen.characters.projection import layer_heading
    layer = {'story_id': 'x', 'number': 1}
    assert [layer_heading(EntryLayer(**{**layer, **more}), 'en') for more in ({}, {'later': True}, {'revealed': 2}, {'number': None}, {'number': None, 'world': True})] == [
        'AS OF THE BEGINNING OF BOOK 1. Later events and the details below outweigh this description:',
        'AS OF THE BEGINNING OF BOOK 1, WHICH HAPPENS LATER. The details below outweigh this description:',
        'REVEALED IN BOOK 1:', 'FROM AN EARLIER BOOK. Later events and the details below outweigh this description:',
        'FROM THE WORLD OF THE SERIES. The details below outweigh this description:']


def test_an_inherited_entry_of_the_old_state_is_a_layer_as_any_other(tmp_path):
    repo, _, _, second = pair(tmp_path, {**entry('e1', 'Вік: 30'), 'availability': 'unclassified'})
    assert rows(hero(repo, second)) == [('Вік: 30', (1, None, False))]
    assert read_character_material(repo, second.id)['warnings'] == []


def chain(tmp_path, starts):
    repo, item, first, second = pair(tmp_path, entry('e1', 'Тло: село'), lambda s: entry('e2', 'Тло: таємниця', s[1].id), starts=starts[:2])
    cards = read_character_material(repo, second.id)['cards']
    cards[0]['entries'].append(entry(None, 'Тло: місто'))
    save_character_material(repo, second.id, cards, repo.get_story(second.id).revision)
    from storygen.memory.journal import MemoryJournal
    from tests.series.helpers import memory
    from tests.series.test_series_memory import write_scene_memory
    write_scene_memory(repo, repo.list_scenes(second.id)[0])
    third, _ = third_book(repo, item, starts[2], (second,), ('день 1',))
    return repo, first, second, third


def test_the_third_book_has_both_layers(tmp_path):
    repo, _, _, third = chain(tmp_path, (None, 'Рік 2', 'Рік 4'))
    assert rows(hero(repo, third)) == [('Тло: село', (1, None, False)), ('Тло: таємниця', (1, 2, False)), ('Тло: місто', (2, None, False))]


def test_a_book_after_a_prequel_sees_what_the_prequel_hides(tmp_path):
    repo, _, second, third = chain(tmp_path, (None, 'Рік -2', 'Рік 4'))
    assert rows(hero(repo, second))[:2] == [('Тло: село', (1, None, True)), ('Тло: таємниця', (1, 2, True))]
    request = text(repo, second)
    assert 'таємниця' not in request and 'село' not in request and '— Тло: місто' in request
    assert rows(hero(repo, third)) == [('Тло: місто', (2, None, False)), ('Тло: село', (1, None, False)), ('Тло: таємниця', (1, 2, False))]
    assert '— Тло: таємниця' in text(repo, third) and 'місто' not in text(repo, third)


def test_a_refresh_follows_the_source_and_keeps_the_author(tmp_path):
    repo, _, first, second = pair(tmp_path, entry('e1', 'Вік: 30'), entry('e2', 'Тло: село'))
    cards = read_character_material(repo, second.id)['cards']
    cards[0]['name'] = 'Нове ім’я'
    cards[0]['entries'].append(entry(None, 'Стосунки: друг'))
    save_character_material(repo, second.id, cards, repo.get_story(second.id).revision)
    give(repo, first, entry('e1', 'Вік: 31'), entry('e3', 'Характер: тихий'))
    _, warnings, _ = refresh(repo, second)
    found = hero(repo, second)
    assert (found.name, warnings) == ('Нове ім’я', [])
    assert rows(found) == [('Вік: 31', (1, None, False)), ('Характер: тихий', (1, None, False)), ('Стосунки: друг', None)]


def test_a_refresh_without_changes_writes_no_cards(tmp_path):
    repo, _, first, second = pair(tmp_path, entry('e1', 'Вік: 30'))
    quoted = repo.save_version(first.id, None, 'source_characters', 'Вік: 30', []).id
    give(repo, first, entry('e1', 'Вік: 30', origin='imported', sources=[{'version_id': quoted, 'quote': 'Вік: 30'}]))
    refresh(repo, second)
    before = repo.get_story(second.id).characters_version_id
    refresh(repo, second)
    assert repo.get_story(second.id).characters_version_id == before
    assert hero(repo, second).entries[0].sources[0].version_id != quoted
    assert check_integrity(repo.root).ok


def test_a_card_renamed_in_the_source_keeps_its_name_here(tmp_path):
    repo, _, first, second = pair(tmp_path, entry('e1', 'Вік: 30'))
    give(repo, first, entry('e1', 'Вік: 30'), name='Інакше')
    _, warnings, _ = refresh(repo, second)
    assert warnings == [store.CARD_RENAMED.format(names='Інакше')]
    assert hero(repo, second).name == 'Герой A'
    assert refresh(repo, second)[1] == []


BASE = 'Вік: 30\nСтосунки: чужинець\nТло: село'


@pytest.mark.parametrize('edits,own,warned', [
    ([entry('e1', BASE)], [], []),
    ([entry('e1', 'Вік: 30\nСтосунки: друг\nНове: так')], ['Стосунки: друг\nНове: так\nТло: —'], []),
    ([entry('e1', BASE), entry('x', 'Борг сплачено')], ['Борг сплачено'], []),
    ([entry('e1', 'Тепер інакше')], ['Тепер інакше\nВік: —\nСтосунки: —\nТло: —'], []),
    ([], [], [store.CARD_RESTORED.format(names='Герой A')]),
])
def test_an_old_copy_is_told_into_layers(tmp_path, edits, own, warned):
    repo, _, _, second = pair(tmp_path, entry('e1', BASE))
    old_copy(repo, second)
    give(repo, second, *edits)
    _, warnings, _ = refresh(repo, second)
    assert rows(hero(repo, second)) == [(BASE, (1, None, False)), *((text, None) for text in own)]
    assert warnings == warned
    before = repo.get_story(second.id).characters_version_id
    refresh(repo, second)
    assert repo.get_story(second.id).characters_version_id == before


def test_an_old_copy_limited_to_a_scene_does_not_show_its_text_earlier(tmp_path):
    from storygen.domain import SceneCreate
    repo, _, _, second = pair(tmp_path, entry('e1', 'Тло: село\nВік: 30'))
    later = repo.create_scene(second.id, SceneCreate(title='Сцена 2', beats='Початок: день 2', character_ids=['A']))
    old_copy(repo, second, entry('e1', 'Тло: село\nВік: 30', later.id))
    assert refresh(repo, second)[1] == []
    assert rows(hero(repo, second)) == [('Тло: село\nВік: 30', (1, None, False)), ('Тло: —\nВік: —', None), ('Тло: село\nВік: 30', None)]
    assert 'село' not in text(repo, second, 0)
    assert text(repo, second, 1).count('село') == 1


@pytest.mark.parametrize('plain', ['Вільний опис', "Інше ім'я: Маска"])
def test_an_old_copy_that_cannot_be_hidden_stays_as_it_was(tmp_path, plain):
    repo, _, _, second = pair(tmp_path, entry('e1', plain))
    scene = repo.list_scenes(second.id)[0]
    old_copy(repo, second, entry('e1', plain, scene.id))
    before = hero(repo, second)
    assert refresh(repo, second)[1] == [store.CARD_KEPT.format(names='Герой A')]
    assert hero(repo, second) == before


def test_a_source_that_was_not_refreshed_still_gives_its_layers(tmp_path):
    repo, _, second, third = chain(tmp_path, (None, 'Рік 2', 'Рік 4'))
    old_copy(repo, second)
    cards = repo.get_story(second.id).characters_version_id
    refresh(repo, third)
    assert [(t, layer[0]) for t, layer in rows(hero(repo, third))] == [('Тло: село', 1), ('Тло: таємниця', 1), ('Тло: місто', 2)]
    assert repo.get_story(second.id).characters_version_id == cards


def test_the_hash_of_a_card_without_layers_is_the_same():
    plain = load_characters(json.dumps([card('A', 'Анна', [entry('e1', 'Лікарка')])]))[0]
    assert card_hash(plain) == '101154431f9f35fc1ca8797aa4df3831ecf7157fec6609ed29209473a0928ffd'


@pytest.mark.req('SERIES-001')
def test_the_hash_of_a_card_with_the_old_state_is_the_same():
    # Counted before `book_start` appeared; the text repeats the field literally and must not count as the field.
    old = card('A', 'Анна', [{**entry('e1', 'Опис: "availability":"book_start"'), 'availability': 'unclassified'}, entry('e2', 'Вік: 30')])
    assert card_hash(load_characters(json.dumps([old]))[0]) == '09c93a4b346e5fe22f9eabfe3eb66fdf2f4e0c123f654164d926b1b6cb6322eb'


@pytest.mark.req('SERIES-001')
def test_another_category_of_a_source_entry_is_a_change_of_the_source(tmp_path):
    from storygen.book.series import series_status
    repo, _, first, second = pair(tmp_path, {**entry('e1', 'Вік: 30'), 'availability': 'unclassified'})
    assert hero(repo, first).entries[0].availability == 'book_start'
    assert series_status(repo, repo.get_story(second.id)).state == 'fresh'
    edited(repo, first, lambda cards: cards[0]['entries'][0].update(availability='timeless'))
    assert series_status(repo, repo.get_story(second.id)).state == 'source_changed'


def edited(repo, story, change):
    cards = read_character_material(repo, story.id)['cards']
    change(cards)
    return save_character_material(repo, story.id, cards, repo.get_story(story.id).revision)


@pytest.mark.parametrize('change', [
    lambda cards: cards[0]['entries'][0].update(text='Вік: 40'),
    lambda cards: cards[0]['entries'][0].pop('inherited'),
    lambda cards: cards[0]['entries'][0]['inherited'].update(number=5),
    lambda cards: cards[0]['entries'].clear(),
])
def test_the_inherited_part_is_not_edited(tmp_path, change):
    repo, _, _, second = pair(tmp_path, entry('e1', 'Вік: 30'))
    with pytest.raises(ValueError) as refused:
        edited(repo, second, change)
    assert str(refused.value) == LAYER_LOCKED.format(name='Герой A')


def test_a_client_cannot_make_a_layer(tmp_path):
    repo, _, first, second = pair(tmp_path, entry('e1', 'Вік: 30'))
    layer = {'story_id': first.id, 'number': 1, 'revealed': None, 'later': False}
    with pytest.raises(ValueError) as refused:
        edited(repo, second, lambda cards: cards[0]['entries'].append(entry(None, 'Вік: 40', inherited=layer)))
    assert str(refused.value) == LAYER_FOREIGN.format(name='Герой A')


def test_the_whole_card_can_be_deleted_and_own_entries_come_last(tmp_path):
    repo, _, _, second = pair(tmp_path, entry('e1', 'Вік: 30'))
    edited(repo, second, lambda cards: cards[0]['entries'].insert(0, entry(None, 'Тло: місто')))
    assert [t for t, _ in rows(hero(repo, second))] == ['Вік: 30', 'Тло: місто']
    assert edited(repo, second, list.clear)['cards'] == []


def test_a_book_out_of_the_series_can_edit_and_a_return_brings_the_layer_back(tmp_path):
    repo, item, _, second = pair(tmp_path, entry('e1', 'Вік: 30\nТло: село'))
    store.set_story_series(repo, second.id, None, None, None, repo.get_story(second.id).revision)
    edited(repo, second, lambda cards: cards[0]['entries'][0].update(text='Вік: 40\nТло: село'))
    found = hero(repo, second)
    assert rows(found) == [('Вік: 40\nТло: село', None)] and found.entries[0].id != 'e1'
    put(repo, second, item, 2, 'Рік 2')
    assert rows(hero(repo, second)) == [('Вік: 30\nТло: село', (1, None, False)), ('Вік: 40\nТло: село', None)]


def test_an_age_answer_is_an_own_entry(tmp_path):
    repo, _, _, second = pair(tmp_path, entry('e1', 'Вік: невідомо'))
    write_ages(repo, second.id, repo.get_story(second.id).revision, {'A': '30'})
    assert rows(hero(repo, second)) == [('Вік: невідомо', (1, None, False)), ('Вік: 30', None)]


def test_a_rename_in_chat_leaves_the_inherited_names(tmp_path):
    repo, _, _, second = pair(tmp_path, entry('e1', "Інше ім'я: Маска"))
    edited(repo, second, lambda cards: cards.__setitem__(slice(None), apply_changes(cards, [{'op': 'rename', 'character_id': 'A', 'name': 'Герой Б'}], 'uk')))
    assert rows(hero(repo, second)) == [("Інше ім'я: Маска", (1, None, False)), ("Інше ім'я: Герой A", None)]


def test_the_state_names_old_copies_until_the_refresh(tmp_path):
    from storygen.book.series import series_status
    repo, _, _, second = pair(tmp_path, entry('e1', 'Вік: 30'))
    assert series_status(repo, repo.get_story(second.id)).unmarked_cards == []
    old_copy(repo, second)
    status = series_status(repo, repo.get_story(second.id))
    assert (status.state, status.unmarked_cards) == ('fresh', ['Герой A'])
    refresh(repo, second)
    assert series_status(repo, repo.get_story(second.id)).unmarked_cards == []


def test_the_refresh_names_the_scenes_of_the_changed_cards(tmp_path):
    from fastapi.testclient import TestClient
    from storygen.application.settings import AppSettings
    from storygen.web.app import create_app
    from tests.series.test_series_memory import write_brief
    repo, _, first, second = pair(tmp_path, entry('e1', 'Вік: 30'))
    scene = repo.list_scenes(second.id)[0]
    write_brief(repo, scene)
    give(repo, first, entry('e1', 'Вік: 31'))
    with TestClient(create_app(AppSettings(data_dir=tmp_path)), base_url='http://127.0.0.1:8765') as client:
        def send():
            return client.post(f'/api/stories/{second.id}/series/refresh',
                               json={'expected_revision': repo.get_story(second.id).revision, 'confirm': True}).json()['cards']
        assert send() == {'changed_ids': ['A'], 'names': ['Герой A'], 'dependent_scene_ids': [scene.id]}
        assert send() == {'changed_ids': [], 'names': [], 'dependent_scene_ids': []}


def test_the_snapshot_keeps_whom_the_heroes_met(tmp_path):
    from storygen.domain import SceneCreate, StoryCreate
    from storygen.memory.journal import MemoryJournal
    from storygen.memory.series_start import read_series_start
    from tests.series.helpers import memory
    repo = Repository(tmp_path)
    item = store.create_series(repo, 'Сага')
    first = repo.create_story(StoryCreate(title='А'))
    publish_cards(repo, first, [card('A', 'Герой A', [entry('e1', 'Роль у творі: Головний герой')]), card('B', 'Герой B'), card('C', 'Герой C')])
    past = MemoryJournal(schema_version=3)
    for n, cast in ((1, ['A', 'B']), (20, ['A', 'B', 'C'])):
        scene = repo.create_scene(first.id, SceneCreate(title=f'Сцена {n}', beats=f'Початок: день {n}', character_ids=cast))
        prose(repo, scene, 'Вони розмовляли.')
        past = memory(repo, scene, past, [])
    first = put(repo, first, item, 1)
    second = put(repo, repo.create_story(StoryCreate(title='Б')), item, 2)

    def met(story):
        id = repo.get_story(story.id).series_start_version_id
        return read_series_start(repo.read_text(id), id).source['acquaintances']
    rows = [{'a': 'A', 'b': b, 'story_id': first.id, 'number': 1, 'time': time} for b, time in (('B', 0), ('C', 19))]
    assert met(second) == rows


def swapped(repo, item, first, second):
    """Book 1 becomes the last one, so its cards come back to it from book 2."""
    from tests.series.test_series_memory import write_scene_memory
    write_scene_memory(repo, repo.list_scenes(second.id)[0])
    store.set_story_series(repo, first.id, item.id, 9, None, repo.get_story(first.id).revision)


def test_a_book_does_not_inherit_its_own_entries(tmp_path):
    repo, item, first, second = pair(tmp_path, entry('e1', 'Вік: 30'), starts=(None, None))
    scene = repo.list_scenes(first.id)[1].id
    others = [c.model_dump() for c in load_characters(repo.read_text(repo.get_story(first.id).characters_version_id))]
    publish_cards(repo, first, [*others, card('C', 'Герой C', [entry('c1', 'Тло: таємниця', scene)])])
    give(repo, first, entry('e1', 'Вік: 30'), entry('e3', 'Тло: нове'))
    refresh(repo, second)
    swapped(repo, item, first, second)
    refresh(repo, first)
    assert rows(hero(repo, first)) == [('Вік: 30', None), ('Тло: нове', None)]
    assert [(e.text, e.available_from_scene_id, e.inherited) for e in hero(repo, first, 'C').entries] == [('Тло: таємниця', scene, None)]


@pytest.mark.parametrize('prepare', [refresh, old_copy])
def test_the_layers_do_not_depend_on_which_book_is_refreshed_first(tmp_path, prepare):
    from tests.series.test_series_memory import write_scene_memory
    repo, item, _, second = pair(tmp_path, entry('e1', 'Вік: 30'), lambda s: entry('e2', 'Борг: сплачено', s[1].id))
    write_scene_memory(repo, repo.list_scenes(second.id)[0])
    old_copy(repo, second)
    prepare(repo, second)
    third, _ = third_book(repo, item, 'Рік -4', (second,), ('день 1',))
    assert rows(hero(repo, third)) == [('Вік: 30', (1, None, True)), ('Борг: сплачено', (1, 2, True))]
    assert 'Борг' not in text(repo, third)


def test_a_card_deleted_and_copied_again_is_the_copy(tmp_path):
    repo, _, first, second = pair(tmp_path, entry('e1', 'Вік: 30'))
    old_copy(repo, second)
    publish_cards(repo, second, [])
    again = [entry('e1', 'Вік: 31'), entry('e3', 'Тло: село')]
    give(repo, first, *again)
    publish_cards(repo, second, [card('A', 'Герой A', again)])
    refresh(repo, second)
    assert rows(hero(repo, second)) == [('Вік: 31', (1, None, False)), ('Тло: село', (1, None, False))]


def test_a_card_saved_during_the_refresh_is_not_lost(tmp_path, monkeypatch):
    from storygen.domain import RevisionConflict
    from storygen.storage import series_cards
    repo, _, first, second = pair(tmp_path, entry('e1', 'Вік: 30'))
    give(repo, first, entry('e1', 'Вік: 31'))
    load = series_cards._source_cards

    def meanwhile(*args):
        monkeypatch.setattr(series_cards, '_source_cards', load)
        cards = read_character_material(repo, second.id)['cards']
        cards[0]['entries'].append(entry(None, 'Стосунки: друг'))
        save_character_material(repo, second.id, cards, repo.get_story(second.id).revision)
        return load(*args)
    monkeypatch.setattr(series_cards, '_source_cards', meanwhile)
    with pytest.raises(RevisionConflict):
        refresh(repo, second)
    assert rows(hero(repo, second)) == [('Вік: 30', (1, None, False)), ('Стосунки: друг', None)]


@pytest.mark.parametrize('line, hidden', [('Протагоніст', 'Роль у творі: —'), ('Вік:16', 'Вік: —'), ('• Стосунки: друг', 'Стосунки: —')])
def test_a_field_removed_from_an_old_copy_stays_removed(tmp_path, line, hidden):
    repo, _, _, second = pair(tmp_path, entry('e1', f'{line}\nТло: село'))
    old_copy(repo, second, entry('e1', 'Тло: село'))
    refresh(repo, second)
    assert rows(hero(repo, second)) == [(f'{line}\nТло: село', (1, None, False)), (hidden, None)]
    assert text(repo, second).endswith('за цей опис:\n— Тло: село')


def test_an_edited_field_of_an_old_copy_keeps_its_untouched_namesake(tmp_path):
    repo, _, _, second = pair(tmp_path, entry('e1', 'Стосунки: друг Б'), entry('e2', 'Стосунки: сестра В'))
    old_copy(repo, second, entry('e1', 'Стосунки: ворог Б'), entry('e2', 'Стосунки: сестра В'))
    refresh(repo, second)
    assert text(repo, second).endswith('важливіші за цей опис:\n— Стосунки: ворог Б\nСтосунки: сестра В')


@pytest.mark.parametrize('lost', ['Боїться води', "Інше ім'я: Б", 'Знайомий з: В'])
def test_text_that_cannot_stay_removed_is_told(tmp_path, lost):
    repo, _, _, second = pair(tmp_path, entry('e1', f'Вік: 30\n\n{lost}'))
    old_copy(repo, second, entry('e1', 'Вік: 30'))
    assert refresh(repo, second)[1] == [store.CARD_RESTORED.format(names='Герой A')]


def test_a_book_goes_before_the_world_it_took_the_card_from(tmp_path):
    from storygen.domain import SceneCreate, StoryCreate
    from tests.series.test_series_memory import write_scene_memory
    repo = Repository(tmp_path)
    item = store.create_series(repo, 'Сага')
    world = store.create_bible(repo, item.id, 'Світ')
    prose(repo, repo.create_scene(world.id, SceneCreate(title='Світ', beats='План.')), 'Світ.')
    publish_cards(repo, world, [card('A', 'Герой A', [entry('e1', 'Стосунки: чужинець')])])
    write_scene_memory(repo, repo.list_scenes(world.id)[0])
    first = repo.create_story(StoryCreate(title='А'))
    scene = repo.create_scene(first.id, SceneCreate(title='1', beats='План.', character_ids=['A']))
    prose(repo, scene, 'Один.')
    first = put(repo, first, item, 1)
    cards = read_character_material(repo, first.id)['cards']
    cards[0]['entries'].append(entry(None, 'Стосунки: друг'))
    save_character_material(repo, first.id, cards, repo.get_story(first.id).revision)
    write_scene_memory(repo, repo.get_scene(scene.id))
    second = put(repo, repo.create_story(StoryCreate(title='Б')), item, 2)
    assert [(e.text, e.inherited.world, e.inherited.number) for e in hero(repo, second).entries] == [
        ('Стосунки: чужинець', True, None), ('Стосунки: друг', False, 1)]


def test_a_source_that_left_the_series_is_not_the_world(tmp_path):
    from tests.series.test_series_memory import write_scene_memory
    repo, item, first, second = pair(tmp_path, entry('e1', 'Вік: 30'))
    write_scene_memory(repo, repo.list_scenes(second.id)[0])
    old_copy(repo, second)
    store.set_story_series(repo, first.id, None, None, None, repo.get_story(first.id).revision)
    third, _ = third_book(repo, item, None, (second,), ('день 1',))
    assert 'СВІТУ СЕРІЇ' not in text(repo, third)


def test_the_search_of_characters_reads_the_role_in_force(tmp_path):
    from storygen.characters.extract_plan import _has_author_protagonist
    repo, _, _, second = pair(tmp_path, entry('e1', 'Роль у творі: Головний герой'))
    assert _has_author_protagonist([hero(repo, second)]) is True
    cards = read_character_material(repo, second.id)['cards']
    cards[0]['entries'].append(entry(None, 'Роль у творі: другорядний'))
    save_character_material(repo, second.id, cards, repo.get_story(second.id).revision)
    assert _has_author_protagonist([hero(repo, second)]) is False


def test_an_edit_the_source_repeats_stays_the_authors(tmp_path):
    repo, _, first, second = pair(tmp_path, entry('e1', 'Вік: 30'))
    old_copy(repo, second, entry('e1', 'Вік: 31'))
    give(repo, first, entry('e1', 'Вік: 31'))
    refresh(repo, second)
    give(repo, first, entry('e1', 'Вік: 32'))
    refresh(repo, second)
    assert rows(hero(repo, second)) == [('Вік: 32', (1, None, False)), ('Вік: 31', None)]
