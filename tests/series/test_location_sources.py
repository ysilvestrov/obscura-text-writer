"""LOCATION-ENTRIES (source of an entry), MEMORY-LOCATIONS (places outside the plan): what the snapshot and the import
write in `given`, and what the page's view works out for older entries (neutral examples)."""

import pytest

from storygen.authoring.imports import SourceFile, import_sources
from storygen.domain import SceneCreate
from storygen.location_entries import EntryGiven, LocationConflict, LocationEntry
from storygen.locations import location_id
from storygen.storage import location_contradictions as contradictions
from storygen.storage import locations as places
from tests.series.test_series_memory import write_scene_memory
from tests.series.test_series_prequel_merge import enter, series_with_prequel
from tests.series.test_series_locations import add, cards_of, first_book, merge, next_book, refresh, write

BOOK = {'kind': 'book', 'title': 'Книга 1', 'likely': False}


def lid(story, path):
    return location_id(story.id, path.lower())


def view(repo, story):
    return {card['path']: card for card in places.locations_view(repo, story.id)['locations']}


def given(repo, story, path, part='entries'):
    """The sources without the date of a file (`test_a_file_is_dated…`)."""
    return [(item['text'], [{key: value for key, value in source.items() if key != 'at'} for source in item['given']])
            for item in view(repo, story)[path][part]]


def import_file(repo, story, text, name='місця.md'):
    return import_sources(repo, story.id, [SourceFile(name=name, raw=text.encode('utf-8'), kind='source_locations')])


def forget_given(repo, story):
    """The cards as they were written before `given`."""
    def action(db):
        for card in places.load_locations(db, story.id).values():
            places._write(db, card.model_copy(update={part: [item.model_copy(update={'given': None}) for item in getattr(card, part)]
                                                      for part in ('entries', 'conflicts')}))
    write(repo, action)


def with_scene(repo, story, line='Сад'):
    return repo.create_scene(story.id, SceneCreate(title='У саду', beats=f'Локація: {line}', character_ids=[]))


@pytest.mark.req('LOCATION-ENTRIES')
def test_given_is_a_book_or_a_file_and_stays_out_of_old_payloads():
    fields = dict(id='e1', aspect='floor', text='плитка', availability='timeless')
    assert 'given' not in LocationEntry(**fields, origin='imported').model_dump()
    assert LocationEntry(**fields, origin='author', given={'kind': 'file', 'name': 'а.md'}).model_dump()['given'] == {
        'kind': 'file', 'name': 'а.md'}
    for wrong in ({'kind': 'book'}, {'kind': 'file'}, {'kind': 'book', 'name': 'а.md'},
                  {'kind': 'file', 'name': 'а.md', 'story_id': 's1'}):
        with pytest.raises(ValueError):
            EntryGiven(**wrong)
    with pytest.raises(ValueError):
        LocationEntry(**fields, origin='memory', sources=[{'scene_id': 's1', 'quote': 'плитка'}], given={'kind': 'file', 'name': 'а.md'})


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_copied_entry_names_the_first_book_of_the_chain(tmp_path):
    repo, item, first, _ = first_book(tmp_path)
    add(repo, first, 'Дім', ('furniture', 'стіл'))
    second = next_book(repo, item)
    add(repo, second, 'Дім', ('furniture', 'шафа'))
    write_scene_memory(repo, repo.list_scenes(second.id)[0])
    third = next_book(repo, item, 3)
    assert [(e.text, e.given) for e in cards_of(repo, second)[lid(second, 'Дім')].entries] == [
        ('стіл', EntryGiven(kind='book', story_id=first.id)), ('шафа', None)]
    assert sorted((e.text, e.given.story_id) for e in cards_of(repo, third)[lid(third, 'Дім')].entries) == [
        ('стіл', first.id), ('шафа', second.id)]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_conflict_of_the_snapshot_names_its_book_and_an_accepted_text_keeps_it(tmp_path):
    repo, item, first, _ = first_book(tmp_path)
    add(repo, first, 'Дім', ('floor', 'дошки'))
    second = next_book(repo, item)
    write(repo, lambda db: places._write(db, cards_of(repo, second)[lid(second, 'Дім')].model_copy(update={
        'entries': [LocationEntry(id='own', aspect='floor', text='плитка', availability='timeless', origin='author')],
        'conflicts': [LocationConflict(id='lc', aspect='floor', entry_id='own', text='дошки', quote='дошки', origin='imported',
                                       given=EntryGiven(kind='book', story_id=first.id))]})))
    assert given(repo, second, 'Дім', 'conflicts') == [('дошки', [BOOK])]
    places.change_locations(repo, second.id, repo.get_story(second.id).revision,
                            lambda db: places.resolve_conflict(repo, db, second.id, lid(second, 'Дім'), 'lc', 'replace'))
    assert given(repo, second, 'Дім') == [('дошки', [BOOK]), ('плитка', [])]


@pytest.mark.req('LOCATION-ENTRIES')
def test_an_imported_file_is_named_on_entries_and_conflicts_and_a_repeat_keeps_the_first(tmp_path):
    repo, item, first, _ = first_book(tmp_path)
    import_file(repo, first, '## Дім\nпокриття: плитка\nмеблі: стіл\n')
    import_file(repo, first, '## Дім\nпокриття: дошки\nмеблі: стіл\n', 'нове.md')
    named = lambda name: [{'kind': 'file', 'name': name, 'likely': False}]
    assert given(repo, first, 'Дім') == [('плитка', named('місця.md')), ('стіл', named('місця.md'))]
    assert given(repo, first, 'Дім', 'conflicts') == [('дошки', named('нове.md'))]


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_source_of_an_older_entry_is_worked_out_as_likely_and_never_stored(tmp_path):
    repo, item, first, _ = first_book(tmp_path)
    add(repo, first, 'Дім', ('furniture', 'стіл'), ('furniture', 'шафа'))
    second = next_book(repo, item)
    import_file(repo, second, '## Дім\nмеблі: стіл\nвікна: два вікна\n')
    forget_given(repo, second)
    stored = {id: card.model_dump_json() for id, card in cards_of(repo, second).items()}
    book, file = {'kind': 'book', 'title': 'Книга 1', 'likely': True}, {'kind': 'file', 'name': 'місця.md', 'likely': True}
    assert sorted(given(repo, second, 'Дім'), key=lambda row: row[0]) == [('два вікна', [file]), ('стіл', [book, file]), ('шафа', [book])]
    assert {id: card.model_dump_json() for id, card in cards_of(repo, second).items()} == stored
    assert '"given"' not in ''.join(stored.values())


@pytest.mark.req('LOCATION-ENTRIES')
def test_an_older_entry_of_a_card_merged_in_the_source_still_finds_its_book(tmp_path):
    repo, item, first, _ = first_book(tmp_path)
    add(repo, first, 'Дім', ('general', 'старий'))
    add(repo, first, 'Хата', ('furniture', 'лава'))
    merge(repo, first, 'Хата', 'Дім')
    second = next_book(repo, item)
    forget_given(repo, second)
    likely = [{'kind': 'book', 'title': 'Книга 1', 'likely': True}]
    assert sorted(given(repo, second, 'Дім')) == [('лава', likely), ('старий', likely)]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_text_two_source_books_hold_names_neither_and_an_unknown_one_has_no_source(tmp_path):
    repo, item, first, prequel, third, _ = series_with_prequel(tmp_path)
    for source in (first, prequel):
        add(repo, source, 'Дім', ('furniture', 'стіл'))
    third = enter(repo, third, item, 3, ('Рік 2', 1))
    write(repo, lambda db: places._write(db, cards_of(repo, third)[lid(third, 'Дім')].model_copy(update={'entries': [
        LocationEntry(id=f'e{n}', aspect='furniture', text=text, availability='timeless', origin='imported')
        for n, text in enumerate(('стіл', 'скриня'))]})))
    assert given(repo, third, 'Дім') == [('стіл', [{'kind': 'book', 'title': None, 'likely': True}]), ('скриня', [])]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_book_that_is_gone_has_no_title(tmp_path):
    repo, item, first, _ = first_book(tmp_path)
    write(repo, lambda db: places.ensure_locations(db, first.id, [('Дім',)]))
    write(repo, lambda db: places._write(db, cards_of(repo, first)[lid(first, 'Дім')].model_copy(update={'entries': [
        LocationEntry(id='e1', aspect='furniture', text='стіл', availability='timeless', origin='imported',
                      given=EntryGiven(kind='book', story_id='gone'))]})))
    assert given(repo, first, 'Дім') == [('стіл', [{'kind': 'book', 'title': None, 'likely': False}])]


def outside(repo, story):
    return [path for path, card in view(repo, story).items() if card['outside_plan']]


@pytest.mark.req('MEMORY-LOCATIONS')
def test_inherited_places_no_scene_reaches_are_outside_the_plan(tmp_path):
    repo, item, first, _ = first_book(tmp_path)
    add(repo, first, 'Вокзал', ('ceiling', 'скляна'))
    add(repo, first, 'Дім', ('general', 'старий'))
    add(repo, first, 'Дім / Кухня', ('furniture', 'стіл'))
    second = next_book(repo, item)
    assert outside(repo, second) == []   # no scene of the book has a place yet
    with_scene(repo, second, 'Дім / Кухня')
    assert outside(repo, second) == ['Вокзал']   # «Дім» holds a place of a scene


@pytest.mark.req('MEMORY-LOCATIONS')
@pytest.mark.parametrize('change', [
    pytest.param(lambda repo, story: add(repo, story, 'Вокзал', ('furniture', 'лава')), id='an_entry_of_the_author'),
    pytest.param(lambda repo, story: import_file(repo, story, '## Вокзал\nмеблі: лава\n'), id='an_entry_of_a_file'),
    pytest.param(lambda repo, story: import_file(repo, story, '## Вокзал\nстеля: дерев’яна\n'), id='an_open_conflict'),
    pytest.param(lambda repo, story: with_scene(repo, story, 'Вокзал / Перон'), id='a_scene_inside'),
    pytest.param(lambda repo, story: with_scene(repo, story, 'Вокзал міський'), id='a_look_alike_the_scenes_use'),
])
def test_what_keeps_an_inherited_place_in_sight(tmp_path, change):
    repo, item, first, _ = first_book(tmp_path)
    add(repo, first, 'Вокзал', ('ceiling', 'скляна'))
    second = next_book(repo, item)
    with_scene(repo, second)
    assert outside(repo, second) == ['Вокзал']
    change(repo, second)
    assert outside(repo, second) == []


@pytest.mark.req('MEMORY-LOCATIONS')
def test_an_open_contradiction_keeps_an_inherited_place_in_sight(tmp_path):
    repo, item, first, _ = first_book(tmp_path)
    add(repo, first, 'Вокзал', ('furniture', 'лава'), ('furniture', 'крісла'))
    second = next_book(repo, item)
    with_scene(repo, second)
    place = lid(second, 'Вокзал')
    ids = [entry.id for entry in cards_of(repo, second)[place].entries]
    write(repo, lambda db: contradictions.mark(db, second.id, place, ids))
    assert outside(repo, second) == []
    [record] = view(repo, second)['Вокзал']['contradictions']
    write(repo, lambda db: contradictions.decide(db, second.id, place, record['id'], 'both'))
    assert outside(repo, second) == ['Вокзал']


@pytest.mark.req('MEMORY-LOCATIONS')
def test_a_place_only_this_book_has_is_never_outside_the_plan(tmp_path):
    repo, item, first, _ = first_book(tmp_path)
    second = next_book(repo, item)
    with_scene(repo, second)
    write(repo, lambda db: places.ensure_locations(db, second.id, [('Маяк',)]))
    assert outside(repo, second) == []


@pytest.mark.req('LOCATION-ENTRIES')
def test_given_changes_no_fingerprint(tmp_path):
    repo, item, first, _ = first_book(tmp_path)
    add(repo, first, 'Дім', ('furniture', 'стіл'))
    second = next_book(repo, item)
    scene = with_scene(repo, second, 'Дім')

    def prints():
        cards = cards_of(repo, second)
        return places.cards_digest(cards), places.entries_value(places.entry_rows(cards, repo.list_scenes(second.id), scene))
    before = prints()
    assert before[1] == {'Дім': [['furniture', 'стіл']]}
    forget_given(repo, second)
    assert prints() == before


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_next_book_gets_the_common_text_but_neither_the_decision_nor_the_refusals(tmp_path):
    repo, item, first, _ = first_book(tmp_path)
    add(repo, first, 'Дім', ('floor', 'плитка'))
    add(repo, first, 'Хата', ('floor', 'дошки'))
    merge(repo, first, 'Хата', 'Дім')
    write(repo, lambda db: places.settle_disagreement(db, first.id, lid(first, 'Дім'), 'floor', 'плитка; дошки'))
    write(repo, lambda db: places._write(db, cards_of(repo, first)[lid(first, 'Дім')].model_copy(update={'declined': [('walls', 'білі')]})))
    second = next_book(repo, item)
    target = cards_of(repo, second)[lid(second, 'Дім')]
    assert ([e.text for e in target.entries], target.settled, target.declined) == (['плитка; дошки'], {}, [])
    assert view(repo, second)['Дім']['disagreements'] == []


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_file_is_dated_by_its_import_and_an_older_entry_by_the_only_file_with_its_text(tmp_path):
    repo, item, first, _ = first_book(tmp_path)
    import_file(repo, first, '## Дім\nмеблі: стіл\n')
    dates = lambda: [source.get('at') for row in view(repo, first)['Дім']['entries'] for source in row['given']]
    [stored] = [entry.given.at for card in cards_of(repo, first).values() for entry in card.entries]
    assert dates() == [stored]
    forget_given(repo, first)
    context = repo.context_view(first.id)
    [file] = [version for version in context.versions.values() if version.kind == 'source_locations']
    assert dates() == [file.created_at]
