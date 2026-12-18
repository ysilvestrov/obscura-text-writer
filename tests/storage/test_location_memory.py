"""MEMORY-LOCATIONS-S07: memory rows of the cards in `GET …/locations`; read-only. The block stays until the page drops it."""
import pytest

from storygen.memory.forwarding import memory_view
from storygen.memory.journal import MemoryJournal, _add_event
from storygen.memory.series_start import SERIES_MARKER, series_start_payload
from storygen.storage import locations as store
from storygen.storage.location_memory import LOCATION_MEMORY_LIMIT
from tests.generation.test_location_context import legacy_description, lid, setup, write


def prepared(tmp_path):
    """A story with the card «Дім / кухня» and scene 1 whose memory holds the records of the brief."""
    repo, story, first, second = setup(tmp_path)
    kitchen = lid(story, 'Дім', 'кухня')
    write(repo, lambda db: legacy_description(db, story.id, kitchen, 'Тісна.'))
    prose = repo.save_version(story.id, first.id, 'manual', 'Юлія чекала у кухні.', [])
    repo.set_head(first.id, 'prose', prose.id, repo.get_scene(first.id).revision)
    events = [
        _add_event('character_states', 'Один монітор', prose.id, 'Юлія чекала у кухні.', 0, location_ids=[kitchen]),
        _add_event('facts', 'Маяк видно', prose.id, 'Юлія чекала у кухні.', 1, location_ids=[kitchen]),
        _add_event('timeline', 'Настав вечір', prose.id, 'Юлія чекала у кухні.', 2, location_ids=[kitchen]),
        _add_event('character_states', 'Юлія в синьому', prose.id, 'Юлія чекала у кухні.', 3, ['j'], slot='clothing', location_ids=[kitchen]),
        _add_event('facts', 'Без місця', prose.id, 'Юлія чекала у кухні.', 4),
    ]
    memory = repo.save_version(story.id, first.id, 'memory',
                               MemoryJournal(schema_version=3, source_prose_ids=[prose.id], events=events).model_dump_json(), [prose.id])
    repo.set_head(first.id, 'memory', memory.id, repo.get_scene(first.id).revision)
    ids = {e.text: e.claim_id for e in events}
    return repo, story, first, kitchen, ids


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


@pytest.mark.req('MEMORY-LOCATIONS')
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


@pytest.mark.req('MEMORY-LOCATIONS')
def test_merged_card_records_stand_under_the_target(tmp_path):
    repo, story, _, kitchen, ids = prepared(tmp_path)
    house = lid(story, 'Дім')
    write(repo, lambda db: store.merge_location(db, story.id, kitchen, house))
    out = cards(repo, story)
    assert [r['text'] for r in out[house]['memory']] == ['Один монітор', 'Маяк видно']
    assert out[kitchen]['memory'] == [] and out[kitchen]['memory_more'] == 0


@pytest.mark.req('MEMORY-LOCATIONS')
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


@pytest.mark.req('MEMORY-LOCATIONS')
def test_series_start_record_has_scene_zero_and_no_link(tmp_path):
    repo, story, first, kitchen, ids = prepared(tmp_path)
    journal = MemoryJournal(schema_version=3, source_prose_ids=[SERIES_MARKER], events=[])
    start = repo.save_version(story.id, None, 'series_start', series_start_payload('Попередня книга', journal, {}), [])
    put_memory(repo, story, first, [*head_events(repo, first), state(start.id, 'Старий лист', 0, kitchen)])
    row = by_text(rows_of(repo, story, kitchen), 'Старий лист')
    assert row['source_scene'] == 0 and row['source_scene_id'] is None


@pytest.mark.req('MEMORY-LOCATIONS')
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


@pytest.mark.req('MEMORY-LOCATIONS')
def test_multiline_record_is_in_description_when_every_line_is(tmp_path):
    repo, story, first, kitchen, ids = prepared(tmp_path)
    prose = repo.get_scene(first.id).heads['prose']
    put_memory(repo, story, first, [*head_events(repo, first), state(prose, 'Вікно навпроти\n  Двері зліва  \n', 30, kitchen)])
    text = by_text(rows_of(repo, story, kitchen), 'Вікно навпроти\n  Двері зліва  \n')['text']
    write(repo, lambda db: legacy_description(db, story.id, kitchen, 'Тісна.\nДвері зліва\nВікно навпроти'))
    assert by_text(rows_of(repo, story, kitchen), text)['in_description'] is True
    write(repo, lambda db: legacy_description(db, story.id, kitchen, 'Тісна.\nВікно навпроти'))
    assert by_text(rows_of(repo, story, kitchen), text)['in_description'] is False
