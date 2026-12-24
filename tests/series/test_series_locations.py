"""SERIES-S13, SERIES-S14: the start snapshot copies the places of its source books and links the inherited memory to
them (neutral examples)."""
import pytest

from storygen.book.series import series_status
from storygen.domain import SceneCreate
from storygen.location_entries import EntrySource, LocationEntry
from storygen.locations import location_id
from storygen.locations_import import merge_items
from storygen.memory.series_start import read_series_start
from storygen.storage import locations as places
from storygen.storage import series as store
from storygen.storage.integrity import check_integrity
from storygen.storage.locations import StoryLocation
from storygen.storage.repository import Repository
from tests.series.helpers import book, card, finished_book, into_series, publish_cards
from tests.series.test_series_bible_snapshot import write_bible
from tests.series.test_series_decisions import setup as prequel_book
from tests.series.test_series_memory import write_brief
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


def test_a_failed_write_leaves_no_card_no_version_and_no_file(tmp_path, monkeypatch):
    repo, item, first, scenes = first_book(tmp_path)
    second = next_book(repo, item)
    add(repo, first, 'Дім', ('furniture', 'стіл'))

    def state():
        files = sorted(p.name for p in (tmp_path / 'stories' / second.id / 'versions').iterdir())
        with repo.db.connection() as db:
            versions = [r[0] for r in db.execute('SELECT id FROM versions WHERE story_id=? ORDER BY rowid', (second.id,))]
        return files, versions, cards_of(repo, second), repo.get_story(second.id)
    before = state()

    def refuse(db, story):
        raise RuntimeError('диск')
    with monkeypatch.context() as patch:
        patch.setattr(repo, '_save_story', refuse)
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
