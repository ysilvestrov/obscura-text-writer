"""MEMORY-LOCATIONS-S02, S03, S06: the «ЛОКАЦІЇ СЦЕНИ» section of the writing context and the location selectors."""
import json
import re
from pathlib import Path

import pytest

from storygen.dependency_models import DependencySelector
from storygen.domain import SceneCreate, StoryCreate
from storygen.generation.context import build_context
from storygen.generation.models import StyleProfile
from storygen.location_entries import LocationEntry
from storygen.locations import location_id, normalize
from storygen.memory.journal import MemoryJournal, _add_event
from storygen.providers.models import ProviderSettings, RoleSettings
from storygen.storage import locations as store
from storygen.storage.repository import Repository
from storygen.storage.snapshots import build_dependency_snapshot, resolve_freshness
from tests.link_helpers import approve_links


BRIEF = '{"objective":"Юлія чекає","beats":["Юлія чекає"],"constraints":[],"proposed_changes":[],"introduced":[]}'
HEAD = 'ЛОКАЦІЇ СЦЕНИ'


def role(edit_mode='prose', memory_mode='evidence_delta'):
    return RoleSettings(provider=ProviderSettings(model='fake'), context_tokens=262144, edit_mode=edit_mode, memory_mode=memory_mode)


def setup(tmp_path, beats='Хто бере участь: Юлія\nЛокація: Дім / кухня\nЮлія чекає.', language='uk', other='Локація: Ліс'):
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Пристань', language=language))
    cards = [{'schema_version': 2, 'id': 'j', 'name': 'Юлія', 'entries': []}]
    ref = repo.save_version(story.id, None, 'character_cards', json.dumps(cards, ensure_ascii=False), [])
    repo.publish_story_material(story.id, 'characters_version_id', ref.id, repo.get_story(story.id).revision)
    style = repo.save_version(story.id, None, 'style', StyleProfile().model_dump_json(), [])
    repo.publish_story_material(story.id, 'style_version_id', style.id, repo.get_story(story.id).revision)
    scene = repo.create_scene(story.id, SceneCreate(title='Ранок', beats=beats, character_ids=['j']))
    second = repo.create_scene(story.id, SceneCreate(title='Ліс', beats='Хто бере участь: Юлія\n' + other, character_ids=['j']))
    return repo, repo.get_story(story.id), scene, second


def lid(story, *parts):
    return location_id(story.id, normalize(parts))


def drop_places(repo, scene):
    """The scene lost its places before the change of places took its traces off the cards: an older book."""
    write(repo, lambda db: repo._save_scene(db, repo.get_scene(scene.id).model_copy(update={
        'location_ids': [], 'beats': 'Хто бере участь: Юлія\nЮлія чекає.'})))


def write(repo, action):
    with repo.db.connection() as db:
        action(db)
    repo.db.bump_generation()


def legacy_description(db, story_id, id, text):
    """Seeds an old-style description on a card (read-only legacy field until the shown places read entries)."""
    card = store.load_locations(db, story_id)[id]
    store._write(db, card.model_copy(update={'description': text.strip()}))


def put_entries(db, story_id, id, *entries):
    """Writes setting entries (aspect, text, anchor scene id or None for timeless) onto a card."""
    card = store.load_locations(db, story_id)[id]
    made = [LocationEntry(id=f'e{n}', aspect=aspect, text=text, availability='from_scene' if anchor else 'timeless',
                          available_from_scene_id=anchor, origin='author')
            for n, (aspect, text, anchor) in enumerate(entries)]
    store._write(db, card.model_copy(update={'entries': made}))


def with_memory(repo, story, first, events):
    """The memory head of the first scene with the given events (the second scene's request reads it)."""
    prose = repo.save_version(story.id, first.id, 'manual', 'Юлія чекала у кухні.', [])
    repo.set_head(first.id, 'prose', prose.id, repo.get_scene(first.id).revision)
    journal = MemoryJournal(schema_version=3, source_prose_ids=[prose.id], events=events(prose.id))
    memory = repo.save_version(story.id, first.id, 'memory', journal.model_dump_json(), [prose.id])
    repo.set_head(first.id, 'memory', memory.id, repo.get_scene(first.id).revision)
    approve_links(repo, story.id)


def kitchen_book(tmp_path, with_state=False):
    """Scene 1 «Ранок» and scene 2 «Ліс», both in «Дім / кухня»; memory of scene 1 holds a fact and a state of the kitchen."""
    repo, story, first, second = setup(tmp_path, other='Локація: Дім / кухня')
    kitchen = lid(story, 'Дім', 'кухня')
    quote = 'Юлія чекала у кухні.'
    with_memory(repo, story, first, lambda prose: [
        _add_event('character_states', 'Юлія в синьому', prose, quote, 3, ['j']),
        _add_event('facts', 'Маяк видно', prose, quote, 1, location_ids=[kitchen]),
        *([_add_event('character_states', 'тарілка в сушці', prose, quote, 2, location_ids=[kitchen])] if with_state else [])])
    return repo, story, first, second, kitchen


def section(text, head=HEAD):
    return text.split(head + '\n')[1].split('\n\n')[0] if head + '\n' in text else None


def with_brief(repo, story, scene):
    brief = repo.save_version(story.id, scene.id, 'brief', BRIEF, [])
    repo.set_head(scene.id, 'brief', brief.id, repo.get_scene(scene.id).revision)
    approve_links(repo, story.id)
    return repo.get_scene(scene.id)


@pytest.mark.req('MEMORY-LOCATIONS')
def test_section_lists_scene_locations_with_ancestors_and_entries(tmp_path):
    repo, story, scene, _ = setup(tmp_path)
    assert section(build_context(repo, scene.id, 'brief', role()).user_text) == '— Дім\n— Дім / кухня'
    write(repo, lambda db: put_entries(db, story.id, lid(story, 'Дім', 'кухня'), ('furniture', 'стіл', None)))
    brief = build_context(repo, scene.id, 'brief', role()).user_text
    assert section(brief) == '— Дім\n— Дім / кухня\n  · меблі: стіл'
    scene = with_brief(repo, story, scene)
    assert section(build_context(repo, scene.id, 'draft', role()).user_text) == section(brief)


@pytest.mark.req('MEMORY-LOCATIONS')
def test_rewrite_shows_the_entries_section(tmp_path):
    repo, story, scene, _ = setup(tmp_path)
    write(repo, lambda db: put_entries(db, story.id, lid(story, 'Дім'), ('walls', 'сірі', None)))
    write(repo, lambda db: put_entries(db, story.id, lid(story, 'Дім', 'кухня'), ('furniture', 'стіл', None)))
    scene = with_brief(repo, story, scene)
    draft = repo.save_version(story.id, scene.id, 'draft', 'Юлія чекала.', [])
    repo.set_head(scene.id, 'draft', draft.id, repo.get_scene(scene.id).revision)
    text = build_context(repo, scene.id, 'rewrite', role(), editor_source_id=draft.id).user_text
    assert section(text) == '— Дім\n  · стіни: сірі\n— Дім / кухня\n  · меблі: стіл'


@pytest.mark.req('MEMORY-LOCATIONS')
def test_brief_shows_entries_under_places(tmp_path):
    repo, story, first, second, kitchen = kitchen_book(tmp_path)
    write(repo, lambda db: put_entries(db, story.id, lid(story, 'Дім'), ('walls', 'сірі', None)))
    write(repo, lambda db: put_entries(db, story.id, kitchen, ('floor', 'плитка', first.id)))
    assert section(build_context(repo, second.id, 'brief', role()).user_text) == \
        '— Дім\n  · стіни: сірі\n— Дім / кухня\n  · покриття підлоги: плитка'


@pytest.mark.req('MEMORY-LOCATIONS')
def test_entry_from_a_later_scene_is_not_shown_to_an_earlier_one(tmp_path):
    repo, story, first, second, kitchen = kitchen_book(tmp_path)
    write(repo, lambda db: put_entries(db, story.id, kitchen, ('floor', 'плитка', second.id), ('walls', 'сірі', None)))
    assert section(build_context(repo, first.id, 'brief', role()).user_text) == '— Дім\n— Дім / кухня\n  · стіни: сірі'
    assert section(build_context(repo, second.id, 'brief', role()).user_text) == \
        '— Дім\n— Дім / кухня\n  · покриття підлоги: плитка\n  · стіни: сірі'


@pytest.mark.req('MEMORY-LOCATIONS')
def test_english_request_labels_entries_and_the_closing_line(tmp_path):
    repo, story, scene, _ = setup(tmp_path, language='en', beats='Characters: Юлія\nLocation: House')
    write(repo, lambda db: put_entries(db, story.id, lid(story, 'House'), ('walls', 'grey', None), ('general', 'x' * 2000, None)))
    assert section(build_context(repo, scene.id, 'brief', role()).user_text, 'SCENE LOCATIONS') == \
        '— House\n  · walls: grey\n…1 more (Locations page)'


@pytest.mark.req('MEMORY-LOCATIONS')
def test_scene_without_entries_has_the_old_request(tmp_path):
    repo, story, first, second, kitchen = kitchen_book(tmp_path)
    text = re.sub(r'\[version_id=[0-9a-f]+\]', '[version_id=ID]', build_context(repo, second.id, 'brief', role()).user_text)
    assert text == (Path(__file__).parent / 'golden' / 'location_request_without_entries.txt').read_text(encoding='utf-8')


@pytest.mark.req('MEMORY-LOCATIONS')
def test_memory_records_with_a_place_stay_in_memory(tmp_path):
    repo, story, first, second, kitchen = kitchen_book(tmp_path, with_state=True)
    text = build_context(repo, second.id, 'brief', role()).user_text
    assert section(text) == '— Дім\n— Дім / кухня'
    assert text.split('ПОТОЧНІ СТАНИ\n')[1].split('\n\n')[0] == '— Юлія в синьому\n— тарілка в сушці'


@pytest.mark.req('MEMORY-LOCATIONS')
def test_memory_and_patches_get_no_section_and_english_label(tmp_path):
    repo, story, scene, _ = setup(tmp_path)
    scene = with_brief(repo, story, scene)
    draft = repo.save_version(story.id, scene.id, 'draft', 'Юлія чекала.', [])
    repo.set_head(scene.id, 'draft', draft.id, repo.get_scene(scene.id).revision)
    assert HEAD not in build_context(repo, scene.id, 'edit', role('patches')).user_text
    assert section(build_context(repo, scene.id, 'edit', role('prose')).user_text) == '— Дім\n— Дім / кухня'
    repo, story, scene, _ = setup(tmp_path / 'en', language='en', beats='Characters: Юлія\nLocation: House')
    assert 'SCENE LOCATIONS\n— House' in build_context(repo, scene.id, 'brief', role()).user_text


@pytest.mark.req('MEMORY-LOCATIONS')
def test_scene_without_locations_has_no_section_and_no_new_selectors(tmp_path):
    repo, story, scene, _ = setup(tmp_path, beats='Хто бере участь: Юлія\nЮлія чекає.')
    bundle = build_context(repo, scene.id, 'brief', role())
    assert HEAD not in bundle.user_text
    fields = {s.field for s in bundle.dependency_snapshot.selectors}
    assert not fields & {'location_neighbourhood', 'location_entries', 'location_ids'}


def saved(repo, story, scene, kind, bundle):
    return repo.save_version(story.id, scene.id, kind, 'Текст.', bundle.input_refs, dependency_snapshot=bundle.dependency_snapshot)


def stale_fields(repo, story, ref):
    return {r.selector.field for r in resolve_freshness(repo.context_view(story.id), ref.id).reasons if r.selector}


def memory_version(repo, story, scene):
    snap = build_dependency_snapshot(repo.context_view(story.id), scene.id, 'memory', role(), [])
    return repo.save_version(story.id, scene.id, 'memory', '{}', [], dependency_snapshot=snap)


@pytest.mark.req('MEMORY-LOCATIONS')
def test_entry_change_stales_brief_of_scenes_that_show_it_only(tmp_path):
    repo, story, scene, second = setup(tmp_path)
    brief = saved(repo, story, scene, 'brief', build_context(repo, scene.id, 'brief', role()))
    write(repo, lambda db: put_entries(db, story.id, lid(story, 'Ліс'), ('walls', 'мох', None)))
    assert stale_fields(repo, story, brief) == set()
    write(repo, lambda db: put_entries(db, story.id, lid(story, 'Дім'), ('walls', 'сірі', None)))
    assert stale_fields(repo, story, brief) == {'location_entries'}


@pytest.mark.req('MEMORY-LOCATIONS')
def test_version_saved_with_the_retired_location_details_selector_stays_fresh(tmp_path):
    repo, story, scene, _ = setup(tmp_path)
    bundle = build_context(repo, scene.id, 'brief', role())
    retired = DependencySelector(kind='scene', owner_id=scene.id, field='location_details', expected={'loc_x': '["loc_x","у пам’яті"]'})
    snapshot = bundle.dependency_snapshot.model_copy(update={'selectors': [*bundle.dependency_snapshot.selectors, retired]})
    ref = repo.save_version(story.id, scene.id, 'brief', 'Текст.', bundle.input_refs, dependency_snapshot=snapshot)
    assert stale_fields(repo, story, ref) == set()


@pytest.mark.req('MEMORY-LOCATIONS')
def test_location_line_change_stales_memory(tmp_path):
    repo, story, scene, _ = setup(tmp_path)
    ref = memory_version(repo, story, scene)
    assert stale_fields(repo, story, ref) == set()
    repo.update_scene_plan(scene.id, 'Хто бере участь: Юлія\nЛокація: Ліс\nЮлія чекає.', repo.get_scene(scene.id).revision)
    assert 'location_ids' in stale_fields(repo, story, ref)


@pytest.mark.req('MEMORY-LOCATIONS')
def test_merge_in_the_neighbourhood_stales_and_outside_does_not(tmp_path):
    repo, story, scene, second = setup(tmp_path, other='Локація: Ліс, Ліс біля озера, Хата')
    mem = memory_version(repo, story, scene)
    brief = saved(repo, story, scene, 'brief', build_context(repo, scene.id, 'brief', role()))
    write(repo, lambda db: store.merge_location(db, story.id, lid(story, 'Ліс біля озера'), lid(story, 'Ліс')))
    assert stale_fields(repo, story, mem) == set() and stale_fields(repo, story, brief) == set()
    write(repo, lambda db: store.merge_location(db, story.id, lid(story, 'Хата'), lid(story, 'Дім', 'кухня')))
    assert 'location_neighbourhood' in stale_fields(repo, story, mem)
    assert 'location_neighbourhood' in stale_fields(repo, story, brief)


def memory_scene(tmp_path, beats):
    repo = Repository(tmp_path)
    item = repo.create_story(StoryCreate(title='Каталог'))
    scene = repo.create_scene(item.id, SceneCreate(title='1', beats=beats, character_ids=[]))
    prose = repo.save_version(item.id, scene.id, 'manual', 'Анна вдома.', [])
    repo.set_head(scene.id, 'prose', prose.id, repo.get_scene(scene.id).revision)
    return repo, repo.get_story(item.id), repo.get_scene(scene.id)


@pytest.mark.req('MEMORY-LOCATIONS')
def test_memory_stage_allows_the_scene_places_and_their_ancestors(tmp_path):
    repo, story, scene = memory_scene(tmp_path, 'Локація: Дім / кухня')
    context = build_context(repo, scene.id, 'memory', role())
    places = [lid(story, 'Дім'), lid(story, 'Дім', 'кухня')]
    assert json.loads(context.fragments['memory_schema_bounds'])['location_ids'] == places
    head = 'ДОЗВОЛЕНІ LOCATION_IDS'
    line = next(part for part in context.user_text.split('\n\n') if part.startswith(head))
    assert json.loads(line.split('\n', 1)[1]) == {places[0]: 'Дім', places[1]: 'Дім / кухня'}
    assert HEAD + '\n' not in context.user_text


@pytest.mark.req('MEMORY-LOCATIONS')
def test_memory_stage_of_a_scene_without_places_is_unchanged(tmp_path):
    repo, story, scene = memory_scene(tmp_path, 'Вдома')
    context = build_context(repo, scene.id, 'memory', role())
    assert 'location_ids' not in context.fragments['memory_schema_bounds']
    assert 'LOCATION_IDS' not in context.user_text


@pytest.mark.req('MEMORY-LOCATIONS')
def test_writing_memory_keeps_a_state_of_an_absent_character_in_the_same_place(tmp_path):
    from storygen.memory.journal import MemoryJournal, _add_event
    repo, story, first, second = setup(tmp_path, other='Локація: Дім / кухня')
    prose = repo.save_version(story.id, first.id, 'manual', 'Олег чекав у кухні.', [])
    repo.set_head(first.id, 'prose', prose.id, repo.get_scene(first.id).revision)
    events = [_add_event('character_states', 'Олег чекає біля плити', prose.id, 'Олег чекав у кухні.', 0, ['o'],
                         location_ids=[lid(story, 'Дім', 'кухня')])]
    memory = repo.save_version(story.id, first.id, 'memory',
                               MemoryJournal(schema_version=3, source_prose_ids=[prose.id], events=events).model_dump_json(), [prose.id])
    repo.set_head(first.id, 'memory', memory.id, repo.get_scene(first.id).revision)
    approve_links(repo, story.id)
    assert 'Олег чекає біля плити' in build_context(repo, second.id, 'brief', role()).user_text
    repo.update_scene_plan(second.id, 'Хто бере участь: Юлія\nЛокація: Ліс', repo.get_scene(second.id).revision)
    assert 'Олег чекає біля плити' not in build_context(repo, second.id, 'brief', role()).user_text


@pytest.mark.req('MEMORY-LOCATIONS')
def test_writing_context_lists_locations_and_an_entry_changes_the_fingerprint(tmp_path):
    from storygen.application.writing_context import writing_context
    repo, story, scene, _ = setup(tmp_path)
    before = writing_context(repo, scene.id)
    assert before['locations'] == [{'path': 'Дім'}, {'path': 'Дім / кухня'}]
    write(repo, lambda db: put_entries(db, story.id, lid(story, 'Дім', 'кухня'), ('floor', 'плитка', None)))
    after = writing_context(repo, scene.id)
    assert after['locations'] == [{'path': 'Дім'}, {'path': 'Дім / кухня', 'entries': [{'aspect': 'floor', 'text': 'плитка'}]}]
    assert after['context_fingerprint'] != before['context_fingerprint']
    repo, story, scene, _ = setup(tmp_path / 'plain', beats='Хто бере участь: Юлія\nЮлія чекає.')
    assert 'locations' not in writing_context(repo, scene.id)


@pytest.mark.req('MEMORY-LOCATIONS')
def test_mcp_locations_entries(tmp_path):
    from storygen.application.writing_context import writing_context
    repo, story, first, second, kitchen = kitchen_book(tmp_path)
    write(repo, lambda db: put_entries(db, story.id, lid(story, 'Дім'), ('walls', 'сірі', None)))
    write(repo, lambda db: put_entries(db, story.id, kitchen, ('floor', 'плитка', first.id)))
    assert writing_context(repo, second.id)['locations'] == [
        {'path': 'Дім', 'entries': [{'aspect': 'walls', 'text': 'сірі'}]},
        {'path': 'Дім / кухня', 'entries': [{'aspect': 'floor', 'text': 'плитка'}]}]


@pytest.mark.req('MEMORY-LOCATIONS')
def test_manual_snapshot_has_the_location_selectors(tmp_path):
    from storygen.generation.dependencies import _manual_snapshot
    repo, story, scene, _ = setup(tmp_path)
    write(repo, lambda db: put_entries(db, story.id, lid(story, 'Дім'), ('walls', 'сірі', None)))
    scene = repo.get_scene(scene.id)
    author = {s.field for s in _manual_snapshot(repo, scene, 'prose').selectors}
    mcp = {s.field for s in _manual_snapshot(repo, scene, 'draft', day_selectors=True).selectors}
    assert 'location_neighbourhood' in author and 'location_entries' not in author
    assert {'location_neighbourhood', 'location_entries'} <= mcp


@pytest.mark.req('MEMORY-LOCATIONS')
def test_memory_view_rows_name_their_locations_as_the_merge_target(tmp_path):
    from storygen.memory.forwarding import memory_view
    from storygen.memory.journal import MemoryJournal, _add_event
    repo, story, first, _ = setup(tmp_path, other='Локація: Хата')
    prose = repo.save_version(story.id, first.id, 'manual', 'Олег чекав у кухні.', [])
    repo.set_head(first.id, 'prose', prose.id, repo.get_scene(first.id).revision)
    events = [_add_event('facts', 'Плита гаряча', prose.id, 'Олег чекав у кухні.', 0, location_ids=[lid(story, 'Хата')]),
              _add_event('facts', 'Надворі ніч', prose.id, 'Олег чекав у кухні.', 0)]
    memory = repo.save_version(story.id, first.id, 'memory',
                               MemoryJournal(schema_version=3, source_prose_ids=[prose.id], events=events).model_dump_json(), [prose.id])
    repo.set_head(first.id, 'memory', memory.id, repo.get_scene(first.id).revision)
    rows = {r['text']: r['locations'] for r in memory_view(repo, first.id)['rows']}
    assert rows == {'Плита гаряча': ['Хата'], 'Надворі ніч': []}
    write(repo, lambda db: store.merge_location(db, story.id, lid(story, 'Хата'), lid(story, 'Дім', 'кухня')))
    assert {r['text']: r['locations'] for r in memory_view(repo, first.id)['rows']}['Плита гаряча'] == ['Дім / кухня']


@pytest.mark.req('LOCATION-ENTRIES')
def test_mcp_locations_hold_only_the_entries_kept_under_the_limit(tmp_path):
    from storygen.application.writing_context import writing_context
    repo, story, scene, _ = setup(tmp_path)
    write(repo, lambda db: put_entries(db, story.id, lid(story, 'Дім'), ('general', 'x' * 2000, None)))
    write(repo, lambda db: put_entries(db, story.id, lid(story, 'Дім', 'кухня'),
                                       ('floor', 'плитка', None), ('general', 'y' * 1995, None)))
    assert section(build_context(repo, scene.id, 'brief', role()).user_text) == \
        '— Дім\n— Дім / кухня\n  · покриття підлоги: плитка\n…ще 2 (сторінка «Локації»)'
    assert writing_context(repo, scene.id)['locations'] == [
        {'path': 'Дім'}, {'path': 'Дім / кухня', 'entries': [{'aspect': 'floor', 'text': 'плитка'}]}]
