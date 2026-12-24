"""SERIES-S13, SERIES-S14: the start snapshot copies the places of its source books and links the inherited memory to
them (neutral examples)."""
import json

import pytest
from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.book.series import series_status
from storygen.domain import SceneCreate
from storygen.location_entries import EntrySource, LocationEntry
from storygen.locations import location_id
from storygen.locations_import import merge_items
from storygen.memory.forwarding import memory_view
from storygen.memory.journal import MemoryJournal, _add_event, _change_event, load_memory, replay_memory
from storygen.memory.projection import memory_items
from storygen.memory.selection import SelectionInput, classify
from storygen.memory.series_start import read_series_start
from storygen.generation.context import memory_projection, scene_place
from storygen.generation.dependencies import save_manual_draft, save_manual_prose
from storygen.generation.memory_carry import carry_step
from storygen.storage import locations as places
from storygen.storage import series as store
from storygen.storage.integrity import check_integrity
from storygen.storage.locations import StoryLocation
from storygen.storage.memory_entities import entity_resolver
from storygen.storage.repository import Repository
from storygen.web.app import create_app
from storygen.web.localization import diagnostic
from tests.link_helpers import approve_links
from tests.series.helpers import book, card, finished_book, into_series, memory, publish_cards
from tests.series.test_series_bible_snapshot import write_bible
from tests.series.test_series_decisions import setup as prequel_book
from tests.series.test_series_memory import write_brief, write_scene_memory
from tests.series.test_series_prequel_merge import enter, series_with_prequel


def place_card(story_id, key, entries=(), **fields):
    return StoryLocation(id=location_id(story_id, key), story_id=story_id, path=key, key=key, created_at='2026-01-01',
                         entries=[LocationEntry(id=f'le_{key}_{n}', aspect=aspect, text=text, origin='author',
                                                availability='from_scene' if scene else 'timeless',
                                                available_from_scene_id=scene)
                                  for n, (aspect, text, scene) in enumerate(entries)], **fields)


def offer(entries, text='білі'):
    """The walls `text` offered to a card with `entries` under the snapshot rules; scene s2 is active, `gone` is not."""
    card = place_card('b', 'дім', entries)
    merge = merge_items({card.id: card}, [(card.id, 'дім', [('walls', text, text)])], positions={'s1': 0, 's2': 1})
    return ([e.text for e in merge.entries.get(card.id, [])], [(c.entry_id, c.text, c.quote, c.origin)
            for c in merge.conflicts.get(card.id, [])], merge.skipped_repeats)


@pytest.mark.parametrize('entries,expected', [
    ([], (['білі'], [], 0)),
    ([('walls', 'Білі.', None)], ([], [], 1)),
    # The source's setting holds from the start of the book, so only the book's earliest walls are compared with it.
    ([('walls', 'чорні', None), ('walls', 'білі', 's2')], ([], [('le_дім_0', 'білі', 'білі', 'imported')], 0)),
    ([('walls', 'білі', None), ('walls', 'чорні', 's2')], ([], [], 1)),
    ([('walls', 'чорні', 's2')], ([], [('le_дім_0', 'білі', 'білі', 'imported')], 0)),
    ([('walls', 'чорні', 'gone')], (['білі'], [], 0)),
])
def test_offered_walls_are_compared_with_the_earliest_walls_of_the_book(entries, expected):
    assert offer(entries) == expected


def test_a_full_card_drops_the_offered_entry_under_the_snapshot_rules():
    card = place_card('b', 'дім', [('furniture', f'стіл {n}', None) for n in range(200)])
    merge = merge_items({card.id: card}, [(card.id, 'дім', [('furniture', 'стіл 7', 'стіл 7'), ('furniture', 'шафа', 'шафа')])],
                        positions={})
    assert (merge.entries, merge.conflicts, merge.skipped_repeats) == ({}, {}, 1)
    assert merge.dropped == [(card.id, 'furniture', 'шафа')]


def write(repo, action):
    with repo.db.connection() as db:
        result = action(db)
    repo.db.bump_generation()
    return result


def add(repo, story, path, *entries, scene=None):
    """The card of `path` (with its parents) and its entries [(aspect, text)], anchored to `scene` when given."""
    def action(db):
        id = places.ensure_locations(db, story.id, [tuple(path.split(' / '))])[0]
        own = places.load_locations(db, story.id)[id]
        new = [LocationEntry(id=f'le_{story.id}_{path}_{len(own.entries) + n}', aspect=aspect, text=text,
                             availability='from_scene' if scene else 'timeless',
                             available_from_scene_id=scene.id if scene else None, origin='memory' if scene else 'author',
                             sources=[EntrySource(scene_id=scene.id, quote=text)] if scene else [])
               for n, (aspect, text) in enumerate(entries)]
        places._write(db, own.model_copy(update={'entries': [*own.entries, *new]}))
        return id
    return write(repo, action)


def merge(repo, story, path, into):
    write(repo, lambda db: places.merge_location(db, story.id, location_id(story.id, path.lower()), location_id(story.id, into.lower())))


def cards_of(repo, story):
    with repo.db.connection() as db:
        return places.load_locations(db, story.id)


def tree(repo, story):
    cards = cards_of(repo, story)
    name = lambda id: cards[id].path if id else None
    return [(c.path, name(c.parent_id), name(c.merged_into)) for c in cards.values()]


def entries(repo, story, path):
    return [(e.aspect, e.text) for e in cards_of(repo, story)[location_id(story.id, path.lower())].entries]


def conflicts(repo, story, path):
    return [(c.aspect, c.text, c.quote, c.origin) for c in cards_of(repo, story)[location_id(story.id, path.lower())].conflicts]


def forget(repo, story, path, text):
    """The author deletes the entry with `text`."""
    own = cards_of(repo, story)[location_id(story.id, path.lower())]
    ids = {e.text: e.id for e in own.entries}
    write(repo, lambda db: places.delete_entry(db, story.id, own.id, ids[text]))


def refresh(repo, story):
    return store.refresh_snapshot(repo, story.id, repo.get_story(story.id).revision)


def summary(cards=0, entries=0, conflicts=0, scenes=0):
    return {'cards': cards, 'entries': entries, 'conflicts': conflicts, 'scenes': scenes}


def snapshot(repo, story):
    id = repo.get_story(story.id).series_start_version_id
    return read_series_start(repo.read_text(id), id)


def first_book(tmp_path):
    repo = Repository(tmp_path)
    item = store.create_series(repo, 'Серія')
    first, scenes, _ = finished_book(repo)
    return repo, item, into_series(repo, first, item.id, 1), scenes


def next_book(repo, item, number=2):
    story, _ = book(repo, f'Книга {number}', cast=['A'])
    return into_series(repo, story, item.id, number)


def test_the_first_snapshot_copies_the_tree_and_the_setting(tmp_path):
    repo, item, first, scenes = first_book(tmp_path)
    add(repo, first, 'Дім', ('general', 'старий'), scene=scenes[0])
    add(repo, first, 'Дім / Кухня', ('furniture', 'стіл'), scene=scenes[1])
    add(repo, first, 'Дім / Кухонька', ('furniture', 'лава'), scene=scenes[1])
    merge(repo, first, 'Дім / Кухонька', 'Дім / Кухня')
    second = next_book(repo, item)
    assert tree(repo, second) == [('Дім', None, None), ('Дім / Кухня', 'Дім', None),
                                  ('Дім / Кухонька', 'Дім', 'Дім / Кухня')]
    copied = cards_of(repo, second)
    assert [(e.aspect, e.text, e.availability, e.available_from_scene_id, e.origin, e.sources)
            for c in copied.values() for e in c.entries] == [
        ('general', 'старий', 'timeless', None, 'imported', []), ('furniture', 'стіл', 'timeless', None, 'imported', []),
        ('furniture', 'лава', 'timeless', None, 'imported', [])]
    assert entries(repo, second, 'Дім / Кухонька') == []
    assert {e.id for c in copied.values() for e in c.entries} & {e.id for c in cards_of(repo, first).values() for e in c.entries} == set()
    assert check_integrity(repo.root).ok


def test_only_the_setting_at_the_end_of_the_source_is_copied(tmp_path):
    repo, item, first, scenes = first_book(tmp_path)
    trashed = repo.create_scene(first.id, SceneCreate(title='Сцена 3', beats='Пізніше.'))
    add(repo, first, 'Дім', ('walls', 'білі'), ('furniture', 'стіл'), scene=scenes[0])
    add(repo, first, 'Дім', ('walls', 'чорні'), scene=scenes[1])
    add(repo, first, 'Дім', ('walls', 'сині'), ('furniture', 'шафа'), scene=trashed)
    repo.set_scene_trashed(first.id, trashed.id, repo.get_scene(trashed.id).revision, False)
    second = next_book(repo, item)
    assert entries(repo, second, 'Дім') == [('walls', 'чорні'), ('furniture', 'стіл')]


def test_a_place_of_the_same_name_keeps_its_own_setting(tmp_path):
    repo, item, first, scenes = first_book(tmp_path)
    add(repo, first, 'Дім', ('walls', 'білі'), ('furniture', 'Стіл.'), ('furniture', 'шафа'))
    second, _ = book(repo, 'Книга 2', cast=['A'])
    add(repo, second, 'Дім', ('walls', 'чорні'), ('furniture', 'стіл'))
    second = into_series(repo, second, item.id, 2)
    assert entries(repo, second, 'Дім') == [('walls', 'чорні'), ('furniture', 'стіл'), ('furniture', 'шафа')]
    assert conflicts(repo, second, 'Дім') == [('walls', 'білі', 'білі', 'imported')]
    assert snapshot(repo, second).source['given'] == {
        location_id(second.id, 'дім'): [['walls', 'білі'], ['furniture', 'стіл'], ['furniture', 'шафа']]}


def test_a_card_merged_in_the_book_stays_merged_and_passes_the_setting_on(tmp_path):
    repo, item, first, scenes = first_book(tmp_path)
    add(repo, first, 'Дім', ('furniture', 'шафа'))
    second, _ = book(repo, 'Книга 2', cast=['A'])
    add(repo, second, 'Дім')
    add(repo, second, 'Хата')
    merge(repo, second, 'Дім', 'Хата')
    second = into_series(repo, second, item.id, 2)
    assert tree(repo, second) == [('Дім', None, 'Хата'), ('Хата', None, None)]
    assert (entries(repo, second, 'Дім'), entries(repo, second, 'Хата')) == ([], [('furniture', 'шафа')])


def nothing(repo, first, second):
    pass


def merged_in_the_book(repo, first, second):
    add(repo, second, 'Хата')
    merge(repo, second, 'Дім', 'Хата')


def merged_in_the_source(repo, first, second):
    add(repo, first, 'Хата')
    merge(repo, first, 'Дім', 'Хата')


@pytest.mark.parametrize('change', [nothing, merged_in_the_book, merged_in_the_source])
def test_what_the_author_deleted_never_returns(tmp_path, change):
    """A copied entry, the book's own entry that repeated the source and the book's own walls with a conflict."""
    repo, item, first, scenes = first_book(tmp_path)
    add(repo, first, 'Дім', ('walls', 'білі'), ('furniture', 'стіл'), ('furniture', 'шафа'))
    second, _ = book(repo, 'Книга 2', cast=['A'])
    add(repo, second, 'Дім', ('walls', 'чорні'), ('furniture', 'стіл'))
    second = into_series(repo, second, item.id, 2)
    for text in ('чорні', 'стіл', 'шафа'):
        forget(repo, second, 'Дім', text)
    change(repo, first, second)
    _, warnings, locations = refresh(repo, second)
    assert (warnings, locations['entries'], locations['conflicts']) == ([], 0, 0)
    assert [e for c in cards_of(repo, second).values() for e in c.entries] == []


def test_what_the_author_deleted_does_not_return_after_a_split_in_the_source(tmp_path):
    repo, item, first, scenes = first_book(tmp_path)
    add(repo, first, 'Дім', ('furniture', 'стіл'))
    merged_in_the_source(repo, first, None)
    second = next_book(repo, item)
    forget(repo, second, 'Хата', 'стіл')
    write(repo, lambda db: places.split_location(db, first.id, location_id(first.id, 'дім')))
    assert refresh(repo, second)[2] == summary()


def test_a_new_entry_of_the_source_comes_with_the_next_refresh(tmp_path):
    repo, item, first, scenes = first_book(tmp_path)
    add(repo, first, 'Дім', ('furniture', 'стіл'))
    second = next_book(repo, item)
    forget(repo, second, 'Дім', 'стіл')
    add(repo, first, 'Дім', ('furniture', 'шафа'))
    add(repo, first, 'Дім / Комора')
    assert refresh(repo, second)[2] == summary(cards=1, entries=1)
    assert entries(repo, second, 'Дім') == [('furniture', 'шафа')]
    assert refresh(repo, second)[2] == summary()


def test_a_snapshot_without_places_stays_fresh_and_its_refresh_adds_them(tmp_path):
    repo, item, first, scenes = first_book(tmp_path)
    second = next_book(repo, item)
    assert 'given' not in snapshot(repo, second).source
    add(repo, first, 'Дім', ('furniture', 'стіл'))
    assert series_status(repo, repo.get_story(second.id)).state == 'fresh'
    assert refresh(repo, second)[1:] == ([], summary(cards=1, entries=1))
    assert entries(repo, second, 'Дім') == [('furniture', 'стіл')]


def test_the_first_snapshot_by_the_button_gives_the_summary_too(tmp_path):
    repo = Repository(tmp_path)
    item = store.create_series(repo, 'Серія')
    first, _, _ = finished_book(repo)
    into_series(repo, first, item.id, 1)
    extra = repo.create_scene(first.id, SceneCreate(title='Сцена 3', beats='Пізніше.'))
    add(repo, first, 'Дім', ('furniture', 'стіл'))
    second = next_book(repo, item)
    assert cards_of(repo, second) == {}
    repo.set_scene_trashed(first.id, extra.id, repo.get_scene(extra.id).revision, False)
    assert refresh(repo, second)[1:] == ([], summary(cards=1, entries=1))


def test_a_full_place_is_named_and_filled_by_a_later_refresh(tmp_path):
    repo, item, first, scenes = first_book(tmp_path)
    second = next_book(repo, item)
    add(repo, second, 'Дім', *[('furniture', f'стіл {n}') for n in range(200)])
    add(repo, first, 'Дім', ('furniture', 'шафа'))
    story, warnings, locations = refresh(repo, second)
    assert (warnings, locations) == (['У місцях уже по 200 відомостей, тож не всю обстановку додано: Дім'], summary())
    assert 'given' not in snapshot(repo, second).source
    assert series_status(repo, story).state == 'fresh'
    forget(repo, second, 'Дім', 'стіл 7')
    assert refresh(repo, second)[1:] == ([], summary(entries=1))
    assert entries(repo, second, 'Дім')[-1] == ('furniture', 'шафа')


def test_the_summary_counts_the_scenes_whose_shown_setting_changed(tmp_path):
    repo, item, first, scenes = first_book(tmp_path)
    second = next_book(repo, item)
    scene = repo.list_scenes(second.id)[0]
    home = add(repo, second, 'Дім')
    write(repo, lambda db: repo._save_scene(db, repo.get_scene(scene.id).model_copy(update={'location_ids': [home]})))
    write_brief(repo, repo.get_scene(scene.id))
    assert repo.get_scene(scene.id).heads['brief']
    add(repo, first, 'Дім / Комора')
    assert refresh(repo, second)[2] == summary(cards=1)
    add(repo, first, 'Дім', ('furniture', 'стіл'))
    assert refresh(repo, second)[2] == summary(entries=1, scenes=1)


def test_a_refused_first_snapshot_copies_no_place(tmp_path):
    repo, item, first, scenes = first_book(tmp_path)
    add(repo, first, 'Дім', ('furniture', 'стіл'))
    second, _ = book(repo, 'Книга 2')
    publish_cards(repo, second, [card('Z', 'Анна')])
    second = into_series(repo, second, item.id, 2)
    with pytest.raises(ValueError) as error:
        store.take_snapshot(repo, second.id, second.revision)
    assert str(error.value) == 'Картки з тими самими іменами вже є в книзі: Анна'
    assert (cards_of(repo, second), second.series_start_version_id) == ({}, None)


@pytest.mark.parametrize('step', ['_save_story', '_insert_version_row'])
def test_a_failed_write_leaves_no_card_no_version_and_no_file(tmp_path, monkeypatch, step):
    repo, item, first, scenes = first_book(tmp_path)
    second = next_book(repo, item)
    add(repo, first, 'Дім', ('furniture', 'стіл'))

    def state():
        files = sorted(p.name for p in (tmp_path / 'stories' / second.id / 'versions').iterdir())
        with repo.db.connection() as db:
            versions = [r[0] for r in db.execute('SELECT id FROM versions WHERE story_id=? ORDER BY rowid', (second.id,))]
        return files, versions, cards_of(repo, second), repo.get_story(second.id)
    before = state()

    def refuse(db, row):
        raise RuntimeError('диск')
    with monkeypatch.context() as patch:
        patch.setattr(repo, step, refuse)
        with pytest.raises(RuntimeError):
            refresh(repo, second)
    assert state() == before
    assert refresh(repo, second)[2] == summary(cards=1, entries=1)
    ref = repo.get_version(repo.get_story(second.id).series_start_version_id)
    assert (ref.format, ref.relative_path) == ('json', f'stories/{second.id}/versions/{ref.id}.json')


def test_new_decisions_of_a_prequel_keep_what_was_given(tmp_path):
    repo, item, first, scenes, prequel, scene = prequel_book(tmp_path)
    add(repo, first, 'Дім', ('furniture', 'стіл'))
    refresh(repo, prequel)
    key = store.start_facts(repo, prequel.id)[0]['key']
    store.save_decisions(repo, prequel.id, {key: 'past'}, repo.get_story(prequel.id).revision)
    assert snapshot(repo, prequel).source['given'] == {location_id(prequel.id, 'дім'): [['furniture', 'стіл']]}
    assert snapshot(repo, prequel).source['places'] == {location_id(first.id, 'дім'): location_id(prequel.id, 'дім')}
    forget(repo, prequel, 'Дім', 'стіл')
    assert refresh(repo, prequel)[2] == summary()


def test_the_bible_then_the_main_book_then_the_prequel(tmp_path):
    repo, item, first, prequel, third, _ = series_with_prequel(tmp_path)
    bible, _ = write_bible(repo, item)
    add(repo, prequel, 'Дім', ('walls', 'чорні'), ('furniture', 'лава'))
    add(repo, first, 'Дім', ('walls', 'білі'), ('furniture', 'стіл'))
    add(repo, bible, 'Дім', ('walls', 'сині'))
    third = enter(repo, third, item, 3, ('Рік 2', 1))
    assert [s['story_id'] for s in snapshot(repo, third).source['sources']] == [bible.id, first.id, prequel.id]
    assert entries(repo, third, 'Дім') == [('walls', 'сині'), ('furniture', 'стіл'), ('furniture', 'лава')]
    assert [c[1] for c in conflicts(repo, third, 'Дім')] == ['білі', 'чорні']


# SERIES-S14: the inherited memory is found by its place.

def happened(repo, story, path, category='facts'):
    """The last scene of a finished book remembers «Сусід пішов» at `path`; returns the record."""
    last = repo.get_scene(repo.list_scenes(story.id)[-1].id)
    journal = load_memory(repo.read_text(last.heads['memory']))
    event = _add_event(category, 'Сусід пішов', last.heads['prose'], 'Сусід пішов додому.', 0,
                       location_ids=[location_id(story.id, path.lower())])
    memory(repo, last, MemoryJournal(schema_version=3, source_prose_ids=journal.source_prose_ids[:-1],
                                     events=[e for e in journal.events if e.source_version_id != last.heads['prose']]), [event])
    return event


def at(repo, story, path):
    """The first scene of the book, set at `path`."""
    scene = repo.list_scenes(story.id)[0]
    id = add(repo, story, path)
    write(repo, lambda db: repo._save_scene(db, repo.get_scene(scene.id).model_copy(update={'location_ids': [id]})))
    return repo.get_scene(scene.id)


def by_place(repo, story, scene):
    """Texts of the `place` layer of the scene's memory: with the records' own places (the projection) and with the
    effective ones (the selection)."""
    view = repo.context_view(story.id)
    story = repo.get_story(story.id)
    past, numbers = memory_projection(view, story, scene, repo.list_scenes(story.id), 'uk')[:2]
    place = scene_place(view, scene)
    items = tuple(memory_items(past, [], numbers, place=place)[0])

    def texts(items):
        return [i.text for i in classify(SelectionInput(items, scene.id, 1, (), (), {}, place=place))['place']]
    return texts(items), texts(entity_resolver(view, story).items(items))


FOUND, NOT_FOUND = (['Сусід пішов'], ['Сусід пішов']), ([], [])


@pytest.mark.parametrize('path,expected', [('Дім', FOUND), ('Дім / Кухня', FOUND), ('Дім / Кухня / Комора', FOUND),
                                           ('Дім / Спальня', NOT_FOUND), ('Ліс', NOT_FOUND)])
def test_inherited_memory_is_found_in_the_copied_place(tmp_path, path, expected):
    repo, item, first, scenes = first_book(tmp_path)
    add(repo, first, 'Дім / Кухня')
    happened(repo, first, 'Дім / Кухня')
    second = next_book(repo, item)
    assert by_place(repo, second, at(repo, second, path)) == expected


def test_a_merge_made_in_the_book_later_takes_the_inherited_memory_along(tmp_path):
    repo, item, first, scenes = first_book(tmp_path)
    add(repo, first, 'Дім')
    happened(repo, first, 'Дім')
    second = next_book(repo, item)
    scene = at(repo, second, 'Хата')
    assert by_place(repo, second, scene) == NOT_FOUND
    merge(repo, second, 'Дім', 'Хата')
    assert by_place(repo, second, scene) == FOUND


def test_a_place_merged_in_the_source_leads_to_the_merge_target(tmp_path):
    """The book has a card of its own named as the merged one: the memory and the setting both go to the target."""
    repo, item, first, scenes = first_book(tmp_path)
    add(repo, first, 'Дім', ('furniture', 'стіл'))
    add(repo, first, 'Хата')
    merge(repo, first, 'Дім', 'Хата')
    happened(repo, first, 'Дім')
    second, _ = book(repo, 'Книга 2', cast=['A'])
    add(repo, second, 'Дім')
    second = into_series(repo, second, item.id, 2)
    assert (entries(repo, second, 'Дім'), entries(repo, second, 'Хата')) == ([], [('furniture', 'стіл')])
    assert by_place(repo, second, at(repo, second, 'Дім')) == NOT_FOUND
    assert by_place(repo, second, at(repo, second, 'Хата')) == FOUND


def chain(tmp_path):
    """Book 1 with a record and an entry at «Дім», and book 2 written over its snapshot."""
    repo, item, first, scenes = first_book(tmp_path)
    add(repo, first, 'Дім', ('furniture', 'стіл'))
    happened(repo, first, 'Дім')
    second = next_book(repo, item)
    write_scene_memory(repo, repo.list_scenes(second.id)[0])
    return repo, item, first, second


def test_a_later_merge_in_the_first_book_does_not_reach_the_third(tmp_path):
    repo, item, first, second = chain(tmp_path)
    add(repo, first, 'Хата')
    merge(repo, first, 'Дім', 'Хата')
    third = next_book(repo, item, 3)
    assert by_place(repo, third, at(repo, third, 'Дім')) == FOUND


@pytest.mark.parametrize('prepare', [lambda repo, story: None, lambda repo, story: as_before(repo, story)])
def test_a_merge_in_the_second_book_holds_for_the_records_of_the_first(tmp_path, prepare):
    """The third book has its own card named as the merged one; with a new and an old snapshot of the second book."""
    repo, item, first, scenes = first_book(tmp_path)
    add(repo, first, 'Дім')
    happened(repo, first, 'Дім')
    second = next_book(repo, item)
    prepare(repo, second)
    write_scene_memory(repo, repo.list_scenes(second.id)[0])
    add(repo, second, 'Дім', ('furniture', 'стіл'))
    add(repo, second, 'Хата')
    merge(repo, second, 'Дім', 'Хата')
    third, _ = book(repo, 'Книга 3', cast=['A'])
    add(repo, third, 'Дім')
    third = into_series(repo, third, item.id, 3)
    assert entries(repo, third, 'Хата') == [('furniture', 'стіл')]
    assert by_place(repo, third, at(repo, third, 'Дім')) == NOT_FOUND
    assert by_place(repo, third, at(repo, third, 'Хата')) == FOUND


def test_a_merge_in_the_source_leaves_the_inherited_memory_where_it_was(tmp_path):
    repo, item, first, scenes = first_book(tmp_path)
    add(repo, first, 'Дім', ('furniture', 'стіл'))
    add(repo, first, 'Хата')
    happened(repo, first, 'Дім')
    second = next_book(repo, item)
    scene = at(repo, second, 'Дім')
    merge(repo, first, 'Дім', 'Хата')
    refresh(repo, second)
    assert entries(repo, second, 'Дім') == [('furniture', 'стіл')]
    assert by_place(repo, second, scene) == FOUND


def as_before(repo, story):
    """The book as an older version left it: a snapshot without the fields of the places and no copied card."""
    raw = json.loads(repo.read_text(repo.get_story(story.id).series_start_version_id))
    raw.pop('places')
    saved = repo.save_version(story.id, None, 'series_start', json.dumps(raw, ensure_ascii=False), [raw['characters_version_id']])

    def action(db):
        db.execute('DELETE FROM story_locations WHERE story_id=?', (story.id,))
        repo._save_story(db, repo._active_story(db, story.id).model_copy(update={'series_start_version_id': saved.id}))
    write(repo, action)


def test_places_reach_the_third_book_through_an_old_snapshot_of_the_second(tmp_path):
    repo, item, first, scenes = first_book(tmp_path)
    add(repo, first, 'Дім')
    happened(repo, first, 'Дім')
    second = next_book(repo, item)
    as_before(repo, second)
    write_scene_memory(repo, repo.list_scenes(second.id)[0])
    repo.set_story_trashed(first.id, repo.get_story(first.id).revision, False)
    third = next_book(repo, item, 3)
    assert snapshot(repo, third).source['places'] == {location_id(first.id, 'дім'): location_id(third.id, 'дім')}
    assert cards_of(repo, third) == {}
    assert by_place(repo, third, at(repo, third, 'Ліс')) == NOT_FOUND
    assert by_place(repo, third, at(repo, third, 'Дім')) == FOUND


def test_an_unknown_place_of_a_record_is_skipped(tmp_path):
    repo, item, first, scenes = first_book(tmp_path)
    happened(repo, first, 'Дім')
    second = next_book(repo, item)
    assert 'places' not in snapshot(repo, second).source


def test_a_prequel_keeps_the_places_of_its_future_records(tmp_path):
    repo, item, first, scenes, prequel, scene = prequel_book(tmp_path)
    add(repo, first, 'Дім')
    happened(repo, first, 'Дім')
    refresh(repo, prequel)
    key = {fact['text']: fact['key'] for fact in store.start_facts(repo, prequel.id)}['Сусід пішов']
    place = at(repo, prequel, 'Дім')
    assert by_place(repo, prequel, place) == NOT_FOUND
    store.save_decisions(repo, prequel.id, {key: 'past'}, repo.get_story(prequel.id).revision)
    assert by_place(repo, prequel, place) == FOUND


def test_the_memory_tab_names_the_place_of_an_inherited_record(tmp_path):
    repo, item, first, scenes = first_book(tmp_path)
    add(repo, first, 'Дім')
    happened(repo, first, 'Дім')
    second = next_book(repo, item)
    scene = repo.list_scenes(second.id)[0]
    write_scene_memory(repo, scene)
    rows = {row['text']: row for row in memory_view(repo, scene.id)['rows']}
    assert (rows['Сусід пішов']['locations'], rows['Сусід пішов']['location_ids']) == (['Дім'], [location_id(second.id, 'дім')])


def test_leaving_the_series_cuts_the_link_and_returning_restores_it(tmp_path):
    repo, item, first, scenes = first_book(tmp_path)
    add(repo, first, 'Дім')
    happened(repo, first, 'Дім')
    second = next_book(repo, item)
    scene = at(repo, second, 'Дім')
    write_scene_memory(repo, scene)
    near = {location_id(first.id, 'дім'), location_id(second.id, 'дім')}
    assert scene_place(repo.context_view(second.id), scene) == near
    store.set_story_series(repo, second.id, None, None, None, repo.get_story(second.id).revision)
    assert list(cards_of(repo, second)) == [location_id(second.id, 'дім')]
    assert scene_place(repo.context_view(second.id), scene) == {location_id(second.id, 'дім')}
    into_series(repo, second, item.id, 2)
    assert scene_place(repo.context_view(second.id), scene) == near


def test_a_written_book_carries_a_changed_inherited_record_over_the_refresh(tmp_path):
    repo, item, first, scenes = first_book(tmp_path)
    add(repo, first, 'Дім')
    thread = happened(repo, first, 'Дім', 'open_threads')
    second = next_book(repo, item)
    scene = repo.list_scenes(second.id)[0]
    written = memory(repo, scene, snapshot(repo, second).journal, [
        _change_event('update', thread.claim_id, 'Сусід повернувся', 'open_threads', [], scene.heads['prose'], 'Анна вийшла.',
                      location_ids=thread.location_ids)])
    refresh(repo, second)
    start = snapshot(repo, second).journal
    assert start.source_prose_ids != written.source_prose_ids[:1]
    old = repo.get_scene(scene.id).heads['memory']
    outcome = carry_step(repo, second.id, scene.id, 'carry')
    head = repo.get_scene(scene.id).heads['memory']
    assert outcome == {'result': 'carried', 'version_id': head}
    assert head != old
    journal = load_memory(repo.read_text(head))
    assert journal.source_prose_ids == [*start.source_prose_ids, scene.heads['prose']]
    carried = replay_memory(journal)[thread.claim_id]
    assert (carried.text, carried.location_ids) == ('Сусід повернувся', [location_id(first.id, 'дім')])


def test_the_first_refresh_with_places_stales_only_the_draft_of_a_later_scene(tmp_path):
    repo, item, first, scenes = first_book(tmp_path)
    second = next_book(repo, item)
    one = repo.list_scenes(second.id)[0]
    write_scene_memory(repo, one)
    later = repo.create_scene(second.id, SceneCreate(title='Сцена 2', beats='Локація: Дім', character_ids=['A']))
    brief = write_brief(repo, repo.get_scene(later.id))
    draft = save_manual_draft(repo, later.id, 'Анна вдома.', repo.get_scene(later.id).revision)
    text = save_manual_prose(repo, later.id, 'Анна спить удома.', repo.get_scene(later.id).revision)
    remembered = write_scene_memory(repo, repo.get_scene(later.id))
    approve_links(repo, second.id)  # the author accepted the prose
    ids = (draft.id, text.id, remembered, brief)
    assert [repo.get_version(id).stale for id in ids] == [False, False, False, False]
    add(repo, first, 'Дім')
    refresh(repo, second)
    assert [repo.get_version(id).stale for id in ids] == [True, False, False, False]


def test_the_refresh_endpoint_gives_the_summary_of_the_places(tmp_path):
    repo, item, first, scenes = first_book(tmp_path)
    second = next_book(repo, item)
    add(repo, first, 'Дім / Кухня', ('furniture', 'стіл'))
    with TestClient(create_app(AppSettings(data_dir=tmp_path)), base_url='http://127.0.0.1:8765') as client:
        answer = client.post(f'/api/stories/{second.id}/series/refresh',
                             json={'expected_revision': repo.get_story(second.id).revision, 'confirm': True}).json()
    assert (answer['warnings'], answer['locations']) == ([], {'cards': 2, 'entries': 1, 'conflicts': 0, 'scenes': 0})


def test_the_warning_about_a_full_place_is_translated():
    text = store.PLACES_FULL.format(names='Дім, Дім / Кухня')
    assert diagnostic(text, 'en') == ('Some places already have 200 details each, so not all of the setting was added: '
                                      'Дім, Дім / Кухня')
