"""EXPORT-001-S06: a readable Markdown file with the current plan and characters."""
import json

import pytest
from storygen.application.plan_export import plan_markdown
from storygen.authoring.imports import SourceFile, import_sources
from storygen.authoring.trash import trash_scene
from storygen.characters.models import load_characters
from storygen.characters.service import save_character_material
from storygen.domain import StoryCreate, SceneCreate
from storygen.storage.locations import add_entry, backfill_entries, load_locations, merge_location
from storygen.storage.repository import Repository


def upload(repo, story_id, text, kind):
    import_sources(repo, story_id, [SourceFile(name='file.md', raw=text.encode(), kind=kind)])


def story_with_plan(tmp_path, language='uk'):
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Маяк *на* пристані', language=language))
    upload(repo, story.id, 'Задум: світло в тумані.\n## Сцена 1: Ранок\nПерсонажі: Анна\nЩо відбувається: лист.\n## Сцена 2: Шторм\nПерсонажі: Анна\nЩо відбувається: хвилі.\n## Сцена 3: Кінець\nЩо відбувається: тиша.', 'source_plan')
    upload(repo, story.id, '## Анна\nДоглядачка маяка.', 'source_characters')
    return repo, repo.get_story(story.id)


@pytest.mark.req('EXPORT-001')
def test_plan_and_characters_in_reading_order(tmp_path):
    repo, story = story_with_plan(tmp_path)
    first, second, third = repo.list_scenes(story.id)
    # A saved plan version wins over the imported beats.
    plan = repo.save_version(story.id, second.id, 'scene_plan', 'Шторм переписано автором.', [])
    repo.set_head(second.id, 'plan', plan.id, repo.get_scene(second.id).revision)
    cards = [c.model_dump() for c in load_characters(repo.read_text(repo.get_story(story.id).characters_version_id))]
    cards[0]['entries'].append(dict(id=None, text='Знає про лист.', origin='author', sources=[], availability='from_scene', available_from_scene_id=second.id))
    cards[0]['entries'].append(dict(id=None, text='Бачила корабель.', origin='author', sources=[], availability='from_scene', available_from_scene_id=third.id))
    save_character_material(repo, story.id, cards, repo.get_story(story.id).revision)
    trash_scene(repo, story.id, third.id, repo.get_scene(third.id).revision)
    name, content = plan_markdown(repo, story.id)
    text = content.decode('utf-8')
    assert name == 'Маяк  на  пристані-план.md'
    assert text.startswith(r'# Маяк \*на\* пристані' + '\n')
    assert text.index('## План') < text.index('Задум: світло в тумані.') < text.index('### Сцена 1: Ранок') < text.index('### Сцена 2: Шторм') < text.index('## Персонажі')
    assert 'Що відбувається: лист.' in text  # imported beats, no plan version yet
    assert 'Шторм переписано автором.' in text and 'Що відбувається: хвилі.' not in text
    assert 'Кінець' not in text and 'тиша' not in text  # trashed scene
    assert '### Анна' in text and 'Доглядачка маяка.' in text
    assert '- Знає про лист. (від сцени 2: Шторм)' in text
    assert '- Бачила корабель. (від сцени в кошику)' in text
    assert 'version_id' not in text


@pytest.mark.req('EXPORT-001')
def test_empty_plan_and_no_characters_are_marked(tmp_path):
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Порожньо'))
    repo.create_scene(story.id, SceneCreate(title='Перша'))
    text = plan_markdown(repo, story.id)[1].decode('utf-8')
    assert '### Сцена 1: Перша\n\n_План не створено._' in text
    assert '## Персонажі\n\n_Персонажів не додано._' in text


@pytest.mark.req('EXPORT-001')
def test_imported_characters_text_without_cards(tmp_path):
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Нотатки'))
    upload(repo, story.id, 'Просто нотатки про героїв без заголовків.', 'source_characters')
    assert repo.get_story(story.id).characters_version_id is None
    text = plan_markdown(repo, story.id)[1].decode('utf-8')
    assert text.endswith('## Персонажі\n\nПросто нотатки про героїв без заголовків.\n\n## Локації\n\n_Локацій не додано._\n')


@pytest.mark.req('EXPORT-001')
def test_english_story_uses_english_labels(tmp_path):
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Pier', language='en'))
    repo.create_scene(story.id, SceneCreate(title='First'))
    name, content = plan_markdown(repo, story.id)
    text = content.decode('utf-8')
    assert name == 'Pier-plan.md'
    for label in ['## Plan', '### Scene 1: First', '_No plan yet._', '## Characters', '_No characters yet._']:
        assert label in text, label


@pytest.mark.req('EXPORT-001')
def test_english_availability_notes(tmp_path):
    repo, story = story_with_plan(tmp_path, language='en')
    first, second, third = repo.list_scenes(story.id)
    cards = [c.model_dump() for c in load_characters(repo.read_text(repo.get_story(story.id).characters_version_id))]
    cards[0]['entries'].append(dict(id=None, text='Knows.', origin='author', sources=[], availability='from_scene', available_from_scene_id=second.id))
    cards[0]['entries'].append(dict(id=None, text='Saw a ship.', origin='author', sources=[], availability='from_scene', available_from_scene_id=third.id))
    save_character_material(repo, story.id, cards, repo.get_story(story.id).revision)
    trash_scene(repo, story.id, third.id, repo.get_scene(third.id).revision)
    text = plan_markdown(repo, story.id)[1].decode('utf-8')
    assert '- Knows. (from scene 2: Шторм)' in text
    assert '- Saw a ship. (from a scene in the trash)' in text


@pytest.mark.req('EXPORT-001')
def test_route_serves_markdown_attachment(tmp_path):
    from fastapi.testclient import TestClient
    from storygen.application.settings import AppSettings
    from storygen.web.app import create_app
    with TestClient(create_app(AppSettings(data_dir=tmp_path)), base_url='http://127.0.0.1:8765') as client:
        story = client.post('/api/stories', json={'title': 'Маяк'}).json()
        response = client.get(f"/api/stories/{story['id']}/plan.md")
        assert response.status_code == 200
        assert response.headers['content-type'].startswith('text/markdown')
        assert response.headers['content-disposition'] == "attachment; filename=\"plan.md\"; filename*=UTF-8''%D0%9C%D0%B0%D1%8F%D0%BA-%D0%BF%D0%BB%D0%B0%D0%BD.md"
        assert response.text.startswith('# Маяк\n')
        assert client.get('/api/stories/missing/plan.md').status_code == 404
        assert not list((tmp_path).rglob('*.manifest.json'))  # nothing stored


@pytest.mark.req('EXPORT-001')
def test_scene_heading_inside_the_plan_is_not_repeated(tmp_path):
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='V-K'))
    upload(repo, story.id, '# План оповідання\n\nРобоча назва: V-K\nЗадум: борги.\n\n## Сцена 1: Вечір\nЛокація: Вітальня\nХто бере участь: Віка, Джордж\n\n## Сцена 2: Ранок\nЛокація: Кухня\n', 'source_plan')
    first, second = repo.list_scenes(story.id)
    # A saved plan version keeps its own «Сцена N:» heading, as the scene plan template writes it.
    plan = repo.save_version(story.id, second.id, 'scene_plan', '## Сцена 2: Ранок\nЛокація: Кухня, світанок\n', [])
    repo.set_head(second.id, 'plan', plan.id, repo.get_scene(second.id).revision)
    text = plan_markdown(repo, story.id)[1].decode('utf-8')
    assert text.count('Вечір') == 1 and text.count('Ранок') == 1
    assert '### Сцена 1: Вечір\n\nЛокація: Вітальня\nХто бере участь: Віка, Джордж' in text
    assert '### Сцена 2: Ранок\n\nЛокація: Кухня, світанок' in text
    # The plan title heading would repeat «## План» one level higher.
    assert '# План оповідання' not in text
    assert '## План\n\nРобоча назва: V-K\nЗадум: борги.' in text


@pytest.mark.req('EXPORT-001')
def test_dropped_scene_heading_keeps_the_indent_of_the_next_line(tmp_path):
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Код', language='en'))
    scene = repo.create_scene(story.id, SceneCreate(title='Meeting'))
    plan = repo.save_version(story.id, scene.id, 'scene_plan', '## Scene 1: Meeting\n\n    first()\n    second()\n', [])
    repo.set_head(scene.id, 'plan', plan.id, repo.get_scene(scene.id).revision)
    text = plan_markdown(repo, story.id)[1].decode('utf-8')
    assert '### Scene 1: Meeting\n\n    first()\n    second()\n' in text


def places_section(repo, story, heading='Локації'):
    return plan_markdown(repo, story.id)[1].decode('utf-8').split(f'\n## {heading}\n\n')[1]


def story_with_places(tmp_path, plan, language='uk'):
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Дім', language=language))
    upload(repo, story.id, plan, 'source_plan')
    return repo, story


def add_place_entries(repo, story, *entries):
    """(path, aspect, text, anchor scene id or None)"""
    with repo.db.connection() as db:
        ids = {card.path: card.id for card in load_locations(db, story.id).values()}
        for path, aspect, text, scene_id in entries:
            add_entry(db, story.id, ids[path], aspect, text, 'from_scene' if scene_id else 'timeless', scene_id)


def merge_places(repo, story, path, into):
    with repo.db.connection() as db:
        ids = {card.path: card.id for card in load_locations(db, story.id).values()}
        merge_location(db, story.id, ids[path], ids[into])


THREE_SCENES = '## Сцена 1: А\nЛокація: Дім / Кухня\n## Сцена 2: Б\nЛокація: Дім / Кухонька\n## Сцена 3: В\nЛокація: Сад'


@pytest.mark.req('EXPORT-001')
def test_locations_show_the_entries_in_force_once(tmp_path):
    repo, story = story_with_places(tmp_path, THREE_SCENES)
    upload(repo, story.id, '## Дім / Кухня\nстіни: білі\nмеблі: стіл\n## Дім / Кухонька\nстіни: сині\nмеблі: Стіл.\nвікна: одне', 'source_locations')
    upload(repo, story.id, '## Дім / Кухня\nстіни: зелені', 'source_locations')  # an open conflict, not an entry
    first, second, third = repo.list_scenes(story.id)
    add_place_entries(repo, story, ('Дім / Кухня', 'walls', 'жовті', second.id), ('Дім / Кухня', 'doors', 'дубові', third.id))
    merge_places(repo, story, 'Дім / Кухонька', 'Дім / Кухня')
    trash_scene(repo, story.id, third.id, repo.get_scene(third.id).revision)
    assert places_section(repo, story) == (
        '### Дім / Кухня\n\n- стіни: білі\n- стіни: жовті (від сцени 2: Б)\n- вікна: одне\n'
        '- двері: дубові (від сцени в кошику)\n- меблі: стіл\n')


@pytest.mark.req('EXPORT-001')
def test_trashed_walls_come_only_from_the_card_itself(tmp_path):
    repo, story = story_with_places(tmp_path, THREE_SCENES)
    third = repo.list_scenes(story.id)[2]
    add_place_entries(repo, story, ('Дім / Кухня', 'walls', 'білі', None), ('Дім / Кухня', 'walls', 'руді', third.id),
                      ('Дім / Кухонька', 'walls', 'сині', third.id))
    merge_places(repo, story, 'Дім / Кухонька', 'Дім / Кухня')
    trash_scene(repo, story.id, third.id, repo.get_scene(third.id).revision)
    assert places_section(repo, story) == '### Дім / Кухня\n\n- стіни: білі\n- стіни: руді (від сцени в кошику)\n'


@pytest.mark.req('EXPORT-001')
def test_nested_place_follows_its_parent(tmp_path):
    repo, story = story_with_places(tmp_path, '## Сцена 1: А\nЛокація: Дім\n## Сцена 2: Б\nЛокація: Сад\n## Сцена 3: В\nЛокація: Дім / Кухня')
    upload(repo, story.id, '## Сад\nпаркан\n## Дім\nцегла\n## Дім / Кухня\nплита', 'source_locations')
    assert places_section(repo, story) == (
        '### Дім\n\n- загальне: цегла\n\n### Дім / Кухня\n\n- загальне: плита\n\n### Сад\n\n- загальне: паркан\n')


@pytest.mark.req('EXPORT-001')
def test_places_without_entries_are_left_out(tmp_path):
    repo, story = story_with_places(tmp_path, THREE_SCENES)
    assert places_section(repo, story) == '_Локацій не додано._\n'


@pytest.mark.req('EXPORT-001')
def test_english_locations(tmp_path):
    repo, story = story_with_places(tmp_path, '## Scene 1: A\nLocation: Home', 'en')
    assert places_section(repo, story, 'Locations') == '_No locations yet._\n'
    scene = repo.list_scenes(story.id)[0]
    add_place_entries(repo, story, ('Home', 'floor', 'oak', scene.id))
    assert places_section(repo, story, 'Locations') == '### Home\n\n- floor or ground: oak (from scene 1: A)\n'


@pytest.mark.req('EXPORT-001')
def test_location_path_is_escaped_and_long_texts_stay_whole(tmp_path):
    repo, story = story_with_places(tmp_path, '## Сцена 1: А')
    upload(repo, story.id, '## Зал *Б*', 'source_locations')
    long = 'а' * 1999
    add_place_entries(repo, story, ('Зал *Б*', 'furniture', 'лава', None), ('Зал *Б*', 'general', long, None))
    # An old place description may hold several lines; migration 008 made it one entry.
    with repo.db.connection() as db:
        card = next(iter(load_locations(db, story.id).values()))
        db.execute('UPDATE story_locations SET payload=? WHERE id=?', (card.model_copy(update={'description': 'перший\nдругий'}).model_dump_json(), card.id))
        backfill_entries(db)
    assert places_section(repo, story) == (
        f'### Зал \\*Б\\*\n\n- меблі: лава\n- загальне: перший\n  другий\n- загальне: {long}\n')


@pytest.mark.req('EXPORT-001')
def test_repeated_walls_keep_the_spelling_of_the_card_itself(tmp_path):
    repo, story = story_with_places(tmp_path, THREE_SCENES)
    add_place_entries(repo, story, ('Дім / Кухня', 'walls', 'білі', None), ('Дім / Кухонька', 'walls', 'Білі.', None))
    merge_places(repo, story, 'Дім / Кухонька', 'Дім / Кухня')
    # Entry ids are random; these make the rule of a scene (the last id) pick the merged card's spelling.
    with repo.db.connection() as db:
        cards = {card.path: card for card in load_locations(db, story.id).values()}
        for path, entry_id in (('Дім / Кухня', 'le_a'), ('Дім / Кухонька', 'le_z')):
            entry = cards[path].entries[0].model_copy(update={'id': entry_id})
            db.execute('UPDATE story_locations SET payload=? WHERE id=?', (cards[path].model_copy(update={'entries': [entry]}).model_dump_json(), cards[path].id))
    assert places_section(repo, story) == '### Дім / Кухня\n\n- стіни: білі\n'


@pytest.mark.req('EXPORT-001')
@pytest.mark.parametrize('language,notes', [('uk', ('позачасово', 'від сцени 1: Перша')), ('en', ('timeless', 'from scene 1: Перша'))])
def test_the_category_of_a_character_detail_is_noted(tmp_path, language, notes):
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Категорії', language=language))
    scene = repo.create_scene(story.id, SceneCreate(title='Перша'))
    entry = lambda id, text, availability, **more: dict(id=id, text=text, origin='author', sources=[], availability=availability,
                                                        **{'available_from_scene_id': None, **more})
    cards = [dict(schema_version=2, id='A', name='Анна', entries=[
        entry('e1', 'Родом із порту.', 'timeless', inherited={'story_id': 'first', 'number': 1}),
        entry('e2', 'Мовчазна.', 'timeless'), entry('e3', 'Їй тридцять.', 'book_start'),
        entry('e4', 'Має шрам.', 'from_scene', available_from_scene_id=scene.id)])]
    version = repo.save_version(story.id, None, 'character_cards', json.dumps(cards), [])
    repo.publish_story_material(story.id, 'characters_version_id', version.id, repo.get_story(story.id).revision)
    text = plan_markdown(repo, story.id)[1].decode('utf-8')
    assert (f'### Анна\n\n- Родом із порту.\n- Мовчазна. ({notes[0]})\n- Їй тридцять.\n- Має шрам. ({notes[1]})\n') in text
