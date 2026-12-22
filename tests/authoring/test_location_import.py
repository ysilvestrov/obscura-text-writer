"""LOCATION-ENTRIES (import): `locations.md` gives timeless imported entries on the cards of its paths; a repeat is not
duplicated, a single-valued aspect with another text becomes an imported conflict, and a file over the per-card cap or
the text limit writes nothing."""
import pytest
from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.authoring.imports import ImportBatchFailure, SourceFile, import_sources
from storygen.domain import StoryCreate
from storygen.generation.context import build_context
from storygen.location_entries import LocationConflict, LocationEntry
from storygen.locations import location_id, normalize
from storygen.locations_import import parse_locations
from storygen.storage import locations as store
from storygen.storage.repository import Repository
from storygen.web.app import create_app
from tests.generation.test_location_context import role, section, setup


def cards(repo, story_id):
    with repo.db.connection() as db:
        return store.load_locations(db, story_id)


def lid(story_id, path):
    return location_id(story_id, normalize(tuple(path.split(' / '))))


def rows(repo, story_id, path):
    return [(e.aspect, e.text, e.availability, e.origin, e.sources) for e in cards(repo, story_id)[lid(story_id, path)].entries]


def conflicts(repo, story_id, path):
    return [(c.aspect, c.text, c.quote, c.origin, c.scene_id, c.status) for c in cards(repo, story_id)[lid(story_id, path)].conflicts]


def card_paths(repo, story_id):
    return [card.path for card in cards(repo, story_id).values()]


def locations_file(text, name='locations.md'):
    return SourceFile(name=name, raw=text.encode('utf-8'), kind='source_locations')


def counts(item):
    return (item.status, item.added_entries, item.conflicts, item.skipped_repeats)


def new_story(tmp_path):
    repo = Repository(tmp_path)
    return repo, repo.create_story(StoryCreate(title='Пристань'))


@pytest.mark.req('LOCATION-ENTRIES')
def test_parse_locations():
    assert parse_locations('# Локації\n## Дім / Кухня\nпокриття підлоги: плитка\nFloor: tile\nстара шафа\n') == [
        ('Дім / Кухня', [('floor', 'плитка', 3), ('floor', 'tile', 4), ('general', 'стара шафа', 5)])]


@pytest.mark.req('LOCATION-ENTRIES')
def test_parse_skips_preamble_and_blank_lines_and_reads_keys_and_labels_without_case():
    text = ('Як користуватися: стіни — сірі\n\n## Дім\n  СТІНИ :  сірі  \n\nsmell_sound: кава\nSmell and sound: rain\n'
            'Час: вечір\n## Ліс\nзапах і звук: хвоя\n')
    assert parse_locations(text) == [
        ('Дім', [('walls', 'сірі', 4), ('smell_sound', 'кава', 6), ('smell_sound', 'rain', 7), ('general', 'Час: вечір', 8)]),
        ('Ліс', [('smell_sound', 'хвоя', 10)])]


@pytest.mark.req('LOCATION-ENTRIES')
def test_parse_reads_the_key_the_new_and_the_old_labels_of_the_floor():
    text = '## Озеро\nпокриття: гравій\nFloor or ground: gravel\nПокриття підлоги: дошки\nfloor covering: boards\nfloor: tile\n'
    assert parse_locations(text) == [('Озеро', [
        ('floor', 'гравій', 2), ('floor', 'gravel', 3), ('floor', 'дошки', 4), ('floor', 'boards', 5), ('floor', 'tile', 6)])]


@pytest.mark.req('LOCATION-ENTRIES')
def test_parse_of_empty_text_and_heading_only():
    assert parse_locations('') == []
    assert parse_locations('## Дім\n') == [('Дім', [])]


@pytest.mark.req('LOCATION-ENTRIES')
def test_text_over_the_aspect_limit_names_the_line():
    assert parse_locations('## Дім\nстіни: ' + 'с' * 300 + '\n' + 'ш' * 2000) == [('Дім', [('walls', 'с' * 300, 2), ('general', 'ш' * 2000, 3)])]
    with pytest.raises(ValueError) as error:
        parse_locations('## Дім\n\nстіни: ' + 'с' * 301)
    assert str(error.value) == 'Рядок 3: відомість довша за 300 знаків'
    with pytest.raises(ValueError) as error:
        parse_locations('## Дім\n' + 'ш' * 2001)
    assert str(error.value) == 'Рядок 2: відомість довша за 2000 знаків'


@pytest.mark.req('LOCATION-ENTRIES')
def test_import_adds_timeless_imported_entries_and_cards(tmp_path):
    repo, story = new_story(tmp_path)
    result = import_sources(repo, story.id, [locations_file('# Локації\n## Дім / Кухня\nстіни: сірі\n')])
    assert rows(repo, story.id, 'Дім / Кухня') == [('walls', 'сірі', 'timeless', 'imported', [])]
    assert card_paths(repo, story.id) == ['Дім', 'Дім / Кухня']
    assert counts(result.files[0]) == ('imported', 1, 0, 0)
    assert [(f['name'], f['kind'], f['added_entries'], f['conflicts'], f['skipped_repeats']) for f in repo.context_view(story.id).source_files] == [
        ('locations.md', 'source_locations', 1, 0, 0)]
    assert dict(repo.context_view(story.id).sources) == {}
    assert repo.get_story(story.id).revision == story.revision + 1


@pytest.mark.req('LOCATION-ENTRIES')
def test_repeat_in_the_file_is_not_duplicated_and_other_aspects_keep_both_texts(tmp_path):
    repo, story = new_story(tmp_path)
    result = import_sources(repo, story.id, [locations_file('## Дім\nстіни: Сірі.\nстіни: сірі\nмеблі: стіл\nмеблі: шафа\n')])
    assert [(aspect, text) for aspect, text, *_ in rows(repo, story.id, 'Дім')] == [('walls', 'Сірі.'), ('furniture', 'стіл'), ('furniture', 'шафа')]
    assert counts(result.files[0]) == ('imported', 3, 0, 1)


@pytest.mark.req('LOCATION-ENTRIES')
def test_reimport_changes_nothing(tmp_path):
    repo, story = new_story(tmp_path)
    text = '## Дім / Кухня\nпокриття підлоги: плитка\nпокриття підлоги: лінолеум\nмеблі: стіл\n'
    import_sources(repo, story.id, [locations_file(text)])
    revision_before, cards_before = repo.get_story(story.id).revision, cards(repo, story.id)
    result = import_sources(repo, story.id, [locations_file(text, 'again.md')])
    assert (repo.get_story(story.id).revision, cards(repo, story.id)) == (revision_before, cards_before)
    assert counts(result.files[0]) == ('imported', 0, 0, 3)
    assert [f['name'] for f in repo.context_view(story.id).source_files] == ['locations.md']


@pytest.mark.req('LOCATION-ENTRIES')
def test_single_aspect_with_other_text_becomes_an_imported_conflict(tmp_path):
    repo, story, s1, _ = setup(tmp_path)   # scene 1 is in «Дім / кухня»
    result = import_sources(repo, story.id, [locations_file('## Дім / Кухня\nпокриття підлоги: плитка\nмеблі: стіл\nпокриття підлоги: лінолеум\n')])
    assert counts(result.files[0]) == ('imported', 2, 1, 0)
    assert conflicts(repo, story.id, 'Дім / кухня') == [('floor', 'лінолеум', 'покриття підлоги: лінолеум', 'imported', None, 'open')]
    card = cards(repo, story.id)[lid(story.id, 'Дім / кухня')]
    assert card.conflicts[0].entry_id == card.entries[0].id and card.conflicts[0].id.startswith('lc_')
    assert section(build_context(repo, s1.id, 'brief', role()).user_text) == \
        '— Дім\n— Дім / кухня\n  · покриття: плитка\n  · меблі: стіл'


@pytest.mark.req('LOCATION-ENTRIES')
def test_file_against_an_existing_entry_gives_a_conflict_once(tmp_path):
    repo, story = new_story(tmp_path)
    import_sources(repo, story.id, [locations_file('## Дім\nстіни: сірі\n')])
    result = import_sources(repo, story.id, [locations_file('## Дім\nСтіни: білі\n', 'second.md')])
    assert counts(result.files[0]) == ('imported', 0, 1, 0)
    revision = repo.get_story(story.id).revision
    again = import_sources(repo, story.id, [locations_file('## Дім\nстіни: Білі\n', 'third.md')])
    assert counts(again.files[0]) == ('imported', 0, 0, 1)
    assert conflicts(repo, story.id, 'Дім') == [('walls', 'білі', 'Стіни: білі', 'imported', None, 'open')]
    assert repo.get_story(story.id).revision == revision


@pytest.mark.req('LOCATION-ENTRIES')
def test_file_text_equal_to_a_kept_conflict_is_a_repeat(tmp_path):
    repo, story = new_story(tmp_path)
    import_sources(repo, story.id, [locations_file('## Дім\nстіни: сірі\n')])
    card = cards(repo, story.id)[lid(story.id, 'Дім')]
    kept = LocationConflict(id='lc_kept', aspect='walls', entry_id=card.entries[0].id, text='білі', quote='стіни: білі',
                            origin='model', status='kept', scene_id=None)
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        store._write(db, card.model_copy(update={'conflicts': [kept]}))
    repo.db.bump_generation()
    result = import_sources(repo, story.id, [locations_file('## Дім\nСтіни:  Білі.\n', 'second.md')])
    assert counts(result.files[0]) == ('imported', 0, 0, 1)
    held = cards(repo, story.id)[lid(story.id, 'Дім')]
    assert ([(e.aspect, e.text) for e in held.entries], [(c.id, c.status) for c in held.conflicts]) == (
        [('walls', 'сірі')], [('lc_kept', 'kept')])


@pytest.mark.req('LOCATION-ENTRIES')
def test_entries_go_to_the_merge_target(tmp_path):
    repo, story = new_story(tmp_path)
    import_sources(repo, story.id, [locations_file('## Дім\n## Хата\n')])
    with repo.db.connection() as db:
        store.merge_location(db, story.id, lid(story.id, 'Хата'), lid(story.id, 'Дім'))
    repo.db.bump_generation()
    import_sources(repo, story.id, [locations_file('## Хата\nстіни: сірі\n', 'second.md')])
    assert (rows(repo, story.id, 'Хата'), [a for a, *_ in rows(repo, story.id, 'Дім')]) == ([], ['walls'])


@pytest.mark.req('LOCATION-ENTRIES')
def test_repeat_and_conflict_look_at_the_whole_merge_group(tmp_path):
    # «Хата» (merged into «Дім») holds «плитка»: the same text on «Дім» is a repeat, another text a conflict on that
    # entry (on the card that holds it), and a new aspect still goes to the target.
    repo, story = new_story(tmp_path)
    import_sources(repo, story.id, [locations_file('## Дім\n## Хата\nпокриття підлоги: плитка\n')])
    with repo.db.connection() as db:
        store.merge_location(db, story.id, lid(story.id, 'Хата'), lid(story.id, 'Дім'))
    repo.db.bump_generation()
    result = import_sources(repo, story.id, [locations_file(
        '## Дім\nпокриття підлоги: Плитка.\nпокриття підлоги: лінолеум\nмеблі: стіл\n', 'second.md')])
    assert counts(result.files[0]) == ('imported', 1, 1, 1)
    held = cards(repo, story.id)
    tile = held[lid(story.id, 'Хата')].entries[0]
    assert (rows(repo, story.id, 'Дім'), rows(repo, story.id, 'Хата')) == (
        [('furniture', 'стіл', 'timeless', 'imported', [])], [('floor', 'плитка', 'timeless', 'imported', [])])
    assert (conflicts(repo, story.id, 'Дім'), conflicts(repo, story.id, 'Хата')) == (
        [], [('floor', 'лінолеум', 'покриття підлоги: лінолеум', 'imported', None, 'open')])
    assert held[lid(story.id, 'Хата')].conflicts[0].entry_id == tile.id


@pytest.mark.req('LOCATION-ENTRIES')
def test_conflict_goes_to_the_target_own_entry_when_the_target_has_one(tmp_path):
    # During a merge disagreement the scene sees the target's own entry, so the conflict stands next to it.
    repo, story = new_story(tmp_path)
    import_sources(repo, story.id, [locations_file('## Дім\nпокриття підлоги: плитка\n## Хата\nпокриття підлоги: паркет\n')])
    with repo.db.connection() as db:
        store.merge_location(db, story.id, lid(story.id, 'Хата'), lid(story.id, 'Дім'))
    repo.db.bump_generation()
    result = import_sources(repo, story.id, [locations_file('## Дім\nпокриття підлоги: лінолеум\n', 'second.md')])
    assert counts(result.files[0]) == ('imported', 0, 1, 0)
    held = cards(repo, story.id)
    assert (conflicts(repo, story.id, 'Дім'), conflicts(repo, story.id, 'Хата')) == (
        [('floor', 'лінолеум', 'покриття підлоги: лінолеум', 'imported', None, 'open')], [])
    assert held[lid(story.id, 'Дім')].conflicts[0].entry_id == held[lid(story.id, 'Дім')].entries[0].id


@pytest.mark.req('LOCATION-ENTRIES')
def test_200_entries_on_a_card_are_imported(tmp_path):
    repo, story = new_story(tmp_path)
    result = import_sources(repo, story.id, [locations_file('## Дім / Кухня\n' + ''.join(f'річ {n}\n' for n in range(200)))])
    assert counts(result.files[0]) == ('imported', 200, 0, 0)


@pytest.mark.req('LOCATION-ENTRIES')
def test_over_200_entries_writes_nothing(tmp_path):
    app = create_app(AppSettings(data_dir=tmp_path / 'data'))
    http = TestClient(app, base_url='http://127.0.0.1:8765')
    repo = app.state.repo
    story = repo.create_story(StoryCreate(title='Пристань'))
    import_sources(repo, story.id, [locations_file('## Дім / Кухня\n' + ''.join(f'річ {n}\n' for n in range(150)))])
    rev, before = repo.get_story(story.id).revision, cards(repo, story.id)
    text = '## Сад\nстіни: зелені\n## Дім / Кухня\n' + ''.join(f'нова річ {n}\n' for n in range(51))
    response = http.post(f'/api/stories/{story.id}/sources', files=[('locations', ('locations.md', text.encode(), 'text/markdown'))])
    assert (response.status_code, response.json()['files'][0]['error'], repo.get_story(story.id).revision) == (
        400, 'Картка «Дім / Кухня»: понад 200 відомостей; файл не застосовано', rev)
    assert cards(repo, story.id) == before


@pytest.mark.req('LOCATION-ENTRIES')
def test_text_over_limit_fails_the_file_naming_the_line(tmp_path):
    repo, story = new_story(tmp_path)
    with pytest.raises(ImportBatchFailure) as error:
        import_sources(repo, story.id, [locations_file('## Дім\nстіни: ' + 'с' * 301 + '\n')])
    item = error.value.result.files[0]
    assert (item.status, item.error, item.added_entries, card_paths(repo, story.id)) == (
        'failed', 'Рядок 2: відомість довша за 300 знаків', 0, [])


@pytest.mark.req('LOCATION-ENTRIES')
def test_form_field_locations_is_a_locations_file(tmp_path):
    app = create_app(AppSettings(data_dir=tmp_path / 'data'))
    http = TestClient(app, base_url='http://127.0.0.1:8765')
    story = app.state.repo.create_story(StoryCreate(title='Пристань'))
    response = http.post(f'/api/stories/{story.id}/sources', files=[('locations', ('l.md', '## Дім\nстіни: сірі\n'.encode(), 'text/markdown'))])
    data = response.json()['files'][0]
    assert (response.status_code, data['kind'], data['added_entries'], data['conflicts'], data['skipped_repeats']) == (
        200, 'source_locations', 1, 0, 0)


@pytest.mark.req('LOCATION-ENTRIES')
def test_location_entry_id_is_unique_per_entry(tmp_path):
    repo, story = new_story(tmp_path)
    import_sources(repo, story.id, [locations_file('## Дім\nстіни: сірі\nмеблі: стіл\n')])
    entries: list[LocationEntry] = cards(repo, story.id)[lid(story.id, 'Дім')].entries
    assert [len(e.id) for e in entries] == [27, 27] and entries[0].id != entries[1].id and entries[0].id.startswith('le_')


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('heading', ['## ', '##', '## /', '## / /'])
def test_heading_without_a_path_names_the_line(tmp_path, heading):
    with pytest.raises(ValueError) as error:
        parse_locations('## Дім\nстіни: сірі\n\n' + heading + '\nмеблі: стіл\n')
    assert str(error.value) == 'Рядок 4: заголовок без шляху місця'
    repo, story = new_story(tmp_path)
    with pytest.raises(ImportBatchFailure) as failure:
        import_sources(repo, story.id, [locations_file('## Дім\nстіни: сірі\n\n' + heading + '\n')])
    item = failure.value.result.files[0]
    assert (item.status, item.error, card_paths(repo, story.id), repo.get_story(story.id).revision) == (
        'failed', 'Рядок 4: заголовок без шляху місця', [], story.revision)


@pytest.mark.req('LOCATION-ENTRIES')
def test_deeper_heading_is_an_entry_line():
    assert parse_locations('## Дім\n### кімнати\n') == [('Дім', [('general', '### кімнати', 2)])]
