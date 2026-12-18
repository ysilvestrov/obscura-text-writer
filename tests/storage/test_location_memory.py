"""LOCATION-DETAILS-S04: memory rows of the cards in `GET …/locations` (Р18–Р22); read-only."""
import pytest

from storygen.memory.forwarding import memory_view
from storygen.memory.journal import MemoryJournal, _add_event, _change_event
from storygen.memory.series_start import SERIES_MARKER, series_start_payload
from storygen.storage import locations as store
from storygen.storage.location_details import DETAIL_CORE, DETAIL_UNKNOWN, _check_record, move_detail_to_description, set_detail_mark
from storygen.storage.location_memory import LOCATION_MEMORY_LIMIT
from storygen.storage.memory_entities import book_claims
from tests.generation.test_location_context import legacy_description, lid, write
from tests.storage.test_location_details_store import prepared, revision


def cards(repo, story):
    return {c['id']: c for c in store.locations_view(repo, story.id)['locations']}


def rows_of(repo, story, card_id):
    return cards(repo, story)[card_id]['memory']


def by_text(rows, text):
    return next(r for r in rows if r['text'] == text)


def head_events(repo, scene):
    head = repo.get_version(repo.get_scene(scene.id).heads['memory'])
    return MemoryJournal.model_validate_json(repo.read_text(head.id)).events


def put_memory(repo, story, scene, events):
    """A new memory head of the scene whose sources are those of its events."""
    sources = list(dict.fromkeys(e.source_version_id for e in events))
    memory = repo.save_version(story.id, scene.id, 'memory',
                               MemoryJournal(schema_version=3, source_prose_ids=sources, events=events).model_dump_json(), sources)
    repo.set_head(scene.id, 'memory', memory.id, repo.get_scene(scene.id).revision)


def state(prose_id, text, n, *places):
    return _add_event('character_states', text, prose_id, 'Текст', n, location_ids=list(places))


def claim_of(repo, story, text):
    return next(c for c, e in book_claims(repo.context_view(story.id), story.id).items() if e.text == text)


@pytest.mark.req('LOCATION-DETAILS')
def test_card_lists_book_records_with_its_place_newest_first_without_timeline_and_core(tmp_path):
    repo, story, first, kitchen, ids = prepared(tmp_path)
    out = cards(repo, story)
    rows = out[kitchen]['memory']
    assert [r['text'] for r in rows] == ['Один монітор', 'Маяк видно']   # same scene: the order of book_claims (Р19)
    assert {r['category'] for r in rows} == {'facts', 'character_states'}
    assert rows[0].keys() == {'claim_id', 'text', 'category', 'source_scene', 'source_scene_id', 'detail', 'rule', 'mark',
                              'hidden_here', 'in_description'}
    assert rows[0]['source_scene'] == 1 and rows[0]['source_scene_id'] == first.id
    assert (rows[0]['rule'], rows[1]['rule']) == (True, False)
    assert out[kitchen]['memory_more'] == 0
    assert all(c['memory'] == [] and c['memory_more'] == 0 for i, c in out.items() if i != kitchen)


@pytest.mark.req('LOCATION-DETAILS')
def test_detail_flag_follows_rule_marks_and_hidden_here(tmp_path):
    repo, story, _, kitchen, ids = prepared(tmp_path)
    rows = rows_of(repo, story, kitchen)
    assert by_text(rows, 'Один монітор')['detail'] and not by_text(rows, 'Маяк видно')['detail']
    rev = revision(repo, story)
    set_detail_mark(repo, story.id, ids['Маяк видно'], 'shown', rev)
    set_detail_mark(repo, story.id, ids['Один монітор'], None, rev + 1, location_id=kitchen, hidden=True)
    rows = rows_of(repo, story, kitchen)
    assert by_text(rows, 'Маяк видно')['detail'] and by_text(rows, 'Маяк видно')['mark'] == {'mode': 'shown', 'hidden_at': []}
    assert not by_text(rows, 'Один монітор')['detail'] and by_text(rows, 'Один монітор')['hidden_here']


@pytest.mark.req('LOCATION-DETAILS')
def test_hidden_here_is_per_card(tmp_path):
    repo, story, first, kitchen, ids = prepared(tmp_path)
    yard = lid(story, 'Двір')
    write(repo, lambda db: store.ensure_locations(db, story.id, [('Двір',)]))
    prose = repo.get_scene(first.id).heads['prose']
    put_memory(repo, story, first, [*head_events(repo, first), state(prose, 'Хвіртка скрипить', 7, kitchen, yard)])
    set_detail_mark(repo, story.id, claim_of(repo, story, 'Хвіртка скрипить'), None, revision(repo, story), location_id=kitchen, hidden=True)
    assert not by_text(rows_of(repo, story, kitchen), 'Хвіртка скрипить')['detail']
    assert by_text(rows_of(repo, story, yard), 'Хвіртка скрипить')['detail']


@pytest.mark.req('LOCATION-DETAILS')
def test_merged_card_records_stand_under_the_target(tmp_path):
    repo, story, _, kitchen, ids = prepared(tmp_path)
    house = lid(story, 'Дім')
    write(repo, lambda db: store.merge_location(db, story.id, kitchen, house))
    out = cards(repo, story)
    assert [r['text'] for r in out[house]['memory']] == ['Один монітор', 'Маяк видно']
    assert out[kitchen]['memory'] == [] and out[kitchen]['memory_more'] == 0


@pytest.mark.req('LOCATION-DETAILS')
def test_every_listed_row_accepts_its_action(tmp_path):   # Р18: the set equals the set of _check_record
    repo, story, _, kitchen, ids = prepared(tmp_path)
    rows = rows_of(repo, story, kitchen)
    assert rows
    for row in rows:
        rev = revision(repo, story)
        if row['detail']:
            set_detail_mark(repo, story.id, row['claim_id'], None, rev, location_id=kitchen, hidden=True)
        else:
            set_detail_mark(repo, story.id, row['claim_id'], 'shown', rev)
    assert {r['text'] for r in rows}.isdisjoint({'Настав вечір', 'Юлія в синьому', 'Без місця'})


@pytest.mark.req('LOCATION-DETAILS')
def test_listed_rows_are_exactly_the_records_check_record_accepts(tmp_path):   # Р18: the converse of the test above
    repo, story, _, kitchen, ids = prepared(tmp_path)
    view = repo.context_view(story.id)
    accepted = set()
    for cid in book_claims(view, story.id):
        try:
            _check_record(view, story, cid, kitchen)
        except ValueError:
            continue
        accepted.add(cid)
    rows = rows_of(repo, story, kitchen)
    assert {r['claim_id'] for r in rows} == accepted and accepted
    for text in ('Настав вечір', 'Юлія в синьому', 'Без місця'):   # timeline, core slot, no place
        cid = claim_of(repo, story, text)
        with pytest.raises(ValueError):
            _check_record(view, story, cid, kitchen)


@pytest.mark.req('LOCATION-DETAILS')
def test_moved_record_is_in_description_and_updated_text_is_not(tmp_path):   # Р22
    repo, story, first, kitchen, ids = prepared(tmp_path)
    move_detail_to_description(repo, story.id, kitchen, ids['Один монітор'], None, revision(repo, story))
    row = by_text(rows_of(repo, story, kitchen), 'Один монітор')
    assert row['hidden_here'] and row['in_description'] and not row['detail']
    prose = repo.get_scene(first.id).heads['prose']
    update = _change_event('update', ids['Один монітор'], 'Два монітори', 'character_states', [], prose, 'Текст', location_ids=[kitchen])
    put_memory(repo, story, first, [*head_events(repo, first), update])
    row = by_text(rows_of(repo, story, kitchen), 'Два монітори')
    assert row['hidden_here'] and not row['in_description'] and not row['detail']


@pytest.mark.req('LOCATION-DETAILS')
def test_memory_capped_at_100_with_more_count(tmp_path):
    repo, story, first, kitchen, ids = prepared(tmp_path)
    prose = repo.get_scene(first.id).heads['prose']
    put_memory(repo, story, first, [*head_events(repo, first), *[state(prose, f'Річ {n}', 10 + n, kitchen) for n in range(100)]])
    second = repo.list_scenes(story.id)[1]
    second_prose = repo.save_version(story.id, second.id, 'manual', 'Інша сцена', [])
    repo.set_head(second.id, 'prose', second_prose.id, repo.get_scene(second.id).revision)
    put_memory(repo, story, second, [state(second_prose.id, 'Нова річ', 0, kitchen)])
    card = cards(repo, story)[kitchen]
    assert len(card['memory']) == LOCATION_MEMORY_LIMIT == 100 and card['memory_more'] == 3
    assert card['memory'][0]['text'] == 'Нова річ' and card['memory'][0]['source_scene'] == 2


@pytest.mark.req('LOCATION-DETAILS')
def test_series_start_record_has_scene_zero_and_no_link(tmp_path):
    repo, story, first, kitchen, ids = prepared(tmp_path)
    journal = MemoryJournal(schema_version=3, source_prose_ids=[SERIES_MARKER], events=[])
    start = repo.save_version(story.id, None, 'series_start', series_start_payload('Попередня книга', journal, {}), [])
    put_memory(repo, story, first, [*head_events(repo, first), state(start.id, 'Старий лист', 0, kitchen)])
    row = by_text(rows_of(repo, story, kitchen), 'Старий лист')
    assert row['source_scene'] == 0 and row['source_scene_id'] is None


def view_rows(repo, scene):
    return {r['text']: r for r in memory_view(repo, scene.id)['rows']}


@pytest.mark.req('LOCATION-DETAILS')
def test_memory_view_rows_carry_place_detail(tmp_path):
    repo, story, first, kitchen, ids = prepared(tmp_path)
    rows = view_rows(repo, first)
    assert (rows['Один монітор']['place_detail'], rows['Один монітор']['place_detail_rule']) == ('auto', True)
    assert (rows['Маяк видно']['place_detail'], rows['Маяк видно']['place_detail_rule']) == ('auto', False)
    assert rows['Настав вечір']['place_detail'] is None and rows['Юлія в синьому']['place_detail'] is None
    assert rows['Без місця']['place_detail'] is None and rows['Один монітор']['place_detail_markable'] is True
    assert rows['Один монітор']['place_detail_hidden_at'] == []
    set_detail_mark(repo, story.id, ids['Один монітор'], None, revision(repo, story), location_id=kitchen, hidden=True)
    assert view_rows(repo, first)['Один монітор']['place_detail_hidden_at'] == ['Дім / кухня']
    set_detail_mark(repo, story.id, ids['Маяк видно'], 'hidden', revision(repo, story))
    assert view_rows(repo, first)['Маяк видно']['place_detail'] == 'hidden'


@pytest.mark.req('LOCATION-DETAILS')
def test_slot_of_a_character_tracked_in_another_scene_has_no_place_detail(tmp_path, monkeypatch):
    # The slot flag of the row uses the tracked characters of this scene; place_detail uses those of any scene (as _check_record).
    repo, story, first, kitchen, ids = prepared(tmp_path)
    monkeypatch.setattr('storygen.memory.kinds.tracked_ids', lambda *a, **k: set())
    row = view_rows(repo, first)['Юлія в синьому']
    assert row['slot'] is False and row['place_detail'] is None
    with pytest.raises(ValueError, match=DETAIL_CORE):
        set_detail_mark(repo, story.id, ids['Юлія в синьому'], 'shown', revision(repo, story))


@pytest.mark.req('LOCATION-DETAILS')
def test_thread_opened_and_closed_in_the_same_scene_is_not_markable(tmp_path):
    repo, story, first, kitchen, ids = prepared(tmp_path)
    second = repo.list_scenes(story.id)[1]
    prose = repo.get_scene(first.id).heads['prose']
    add = _add_event('open_threads', 'Лампа гасне', prose, 'Текст', 20, location_ids=[kitchen])
    fact = _add_event('facts', 'Лампу вимкнено', prose, 'Текст', 21, resolves_claim_id=add.claim_id)
    close = _change_event('retire', add.claim_id, 'Лампа гасне', 'open_threads', [], prose, 'Текст', location_ids=[kitchen])
    put_memory(repo, story, second, [add, fact, close])   # a v4 closure: shown only through its fact, so out of book_claims
    row = view_rows(repo, second)['Лампа гасне']
    assert row['closed'] and row['place_detail'] == 'auto' and row['place_detail_markable'] is False
    with pytest.raises(ValueError, match=DETAIL_UNKNOWN):
        set_detail_mark(repo, story.id, add.claim_id, 'hidden', revision(repo, story))
    assert set_detail_mark(repo, story.id, add.claim_id, None, revision(repo, story)).revision == revision(repo, story)


@pytest.mark.req('LOCATION-DETAILS')
def test_thread_closed_in_a_later_scene_stays_listed_and_markable(tmp_path):
    # Known limitation (SPEC): book_claims takes the newest active scene whose memory still holds the record active,
    # so a thread opened in scene 1 and closed in scene 2 is still the record of scene 1.
    repo, story, first, kitchen, ids = prepared(tmp_path)
    second = repo.list_scenes(story.id)[1]
    prose = repo.get_scene(first.id).heads['prose']
    add = _add_event('open_threads', 'Лампа гасне', prose, 'Текст', 20, location_ids=[kitchen])
    put_memory(repo, story, first, [*head_events(repo, first), add])
    fact = _add_event('facts', 'Лампу вимкнено', prose, 'Текст', 21, resolves_claim_id=add.claim_id)
    close = _change_event('retire', add.claim_id, 'Лампа гасне', 'open_threads', [], prose, 'Текст', location_ids=[kitchen])
    put_memory(repo, story, second, [add, fact, close])
    row = view_rows(repo, second)['Лампа гасне']
    assert row['closed'] and row['place_detail'] == 'auto' and row['place_detail_markable'] is True
    assert 'Лампа гасне' in {r['text'] for r in rows_of(repo, story, kitchen)}
    assert set_detail_mark(repo, story.id, add.claim_id, 'shown', revision(repo, story)).location_detail_marks[add.claim_id].mode == 'shown'


@pytest.mark.req('LOCATION-DETAILS')
def test_state_retired_later_stays_listed_and_markable(tmp_path):
    # Known limitation (SPEC): `book_claims` is a setdefault over active scenes, so the earlier journal keeps a retired state.
    repo, story, first, kitchen, ids = prepared(tmp_path)
    second = repo.list_scenes(story.id)[1]
    prose = repo.get_scene(first.id).heads['prose']
    monitor = next(e for e in head_events(repo, first) if e.text == 'Один монітор')
    retire = _change_event('retire', monitor.claim_id, 'Один монітор', 'character_states', [], prose, 'Текст', location_ids=[kitchen])
    put_memory(repo, story, second, [monitor, retire])
    assert 'Один монітор' in {r['text'] for r in rows_of(repo, story, kitchen)}
    row = view_rows(repo, first)['Один монітор']
    assert row['place_detail_markable'] is True
    assert set_detail_mark(repo, story.id, monitor.claim_id, 'shown', revision(repo, story)).location_detail_marks[monitor.claim_id].mode == 'shown'


@pytest.mark.req('LOCATION-DETAILS')
def test_every_enabled_table_button_passes_the_core_check(tmp_path):
    repo, story, first, kitchen, ids = prepared(tmp_path)
    second = repo.list_scenes(story.id)[1]
    prose = repo.get_scene(first.id).heads['prose']
    monitor = next(e for e in head_events(repo, first) if e.text == 'Один монітор')
    update = _change_event('update', monitor.claim_id, 'Два монітори', 'character_states', [], prose, 'Текст', location_ids=[kitchen])
    put_memory(repo, story, second, [monitor, update])
    # the fixture's exact eligibility: text -> (place_detail, place_detail_markable); a change here is a decision, not noise
    expected = {first.id: {'Один монітор': ('auto', True), 'Маяк видно': ('auto', True), 'Настав вечір': (None, True),
                           'Юлія в синьому': (None, True), 'Без місця': (None, True)},
                second.id: {'Два монітори': ('auto', True)}}
    seen = {scene.id: memory_view(repo, scene.id)['rows'] for scene in (first, second)}   # before any mark below changes them
    for scene in (first, second):
        assert {r['text']: (r['place_detail'], r['place_detail_markable']) for r in seen[scene.id]} == expected[scene.id]
    for scene in (first, second):
        for row in seen[scene.id]:
            if row['place_detail'] is not None:
                set_detail_mark(repo, story.id, row['claim_id'], 'shown', revision(repo, story))
            elif row['place_detail'] is None:
                with pytest.raises(ValueError):   # no button: timeline, no place or a core slot, as _check_record
                    _check_record(repo.context_view(story.id), story, row['claim_id'])


@pytest.mark.req('LOCATION-DETAILS')
def test_memory_view_without_place_details_skips_the_book_walk(tmp_path, monkeypatch):
    repo, story, first, kitchen, ids = prepared(tmp_path)
    full = memory_view(repo, first.id)['rows']

    def boom(*a, **k):
        raise AssertionError('the book walk must be skipped')
    monkeypatch.setattr('storygen.storage.memory_entities.book_claims', boom)
    monkeypatch.setattr('storygen.memory.kinds.tracked_anywhere', boom)
    rows = memory_view(repo, first.id, place_details=False)['rows']
    assert len(rows) == len(full)
    for row, base in zip(rows, full):
        assert row['place_detail'] is None and row['place_detail_markable'] is False and row['place_detail_hidden_at'] == []
        assert {k: v for k, v in row.items() if not k.startswith('place_detail')} == {k: v for k, v in base.items() if not k.startswith('place_detail')}


@pytest.mark.req('LOCATION-DETAILS')
def test_scene_text_memory_is_unchanged_and_skips_the_book_walk(tmp_path, monkeypatch):
    import json
    from storygen.application.writing_context import MEMORY_FIELDS, scene_text
    repo, story, first, kitchen, ids = prepared(tmp_path)
    expected = json.dumps([{k: r[k] for k in MEMORY_FIELDS} for r in memory_view(repo, first.id)['rows']], ensure_ascii=False, sort_keys=True)

    def boom(*a, **k):
        raise AssertionError('the book walk must be skipped')
    monkeypatch.setattr('storygen.storage.memory_entities.book_claims', boom)
    monkeypatch.setattr('storygen.memory.kinds.tracked_anywhere', boom)
    assert scene_text(repo, first.id, 'memory')['text'] == expected


@pytest.mark.req('LOCATION-DETAILS')
def test_multiline_record_is_in_description_when_every_line_is(tmp_path):
    repo, story, first, kitchen, ids = prepared(tmp_path)
    prose = repo.get_scene(first.id).heads['prose']
    put_memory(repo, story, first, [*head_events(repo, first), state(prose, 'Вікно навпроти\n  Двері зліва  \n', 30, kitchen)])
    text = by_text(rows_of(repo, story, kitchen), 'Вікно навпроти\n  Двері зліва  \n')['text']
    write(repo, lambda db: legacy_description(db, story.id, kitchen, 'Тісна.\nДвері зліва\nВікно навпроти'))
    assert by_text(rows_of(repo, story, kitchen), text)['in_description'] is True
    write(repo, lambda db: legacy_description(db, story.id, kitchen, 'Тісна.\nВікно навпроти'))
    assert by_text(rows_of(repo, story, kitchen), text)['in_description'] is False
