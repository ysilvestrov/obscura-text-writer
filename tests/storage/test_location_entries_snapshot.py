"""LOCATION-ENTRIES: the `scene/location_entries` selector of the snapshot and the scenes that depend on an entry change."""
import pytest

from storygen.dependency_models import DependencySelector
from storygen.domain import SceneCreate
from storygen.generation.context import build_context
from storygen.storage import locations as store
from tests.generation.test_location_context import lid, put_entries, role, saved, setup, stale_fields, with_brief, write


def brief_version(repo, story, scene):
    return saved(repo, story, scene, 'brief', build_context(repo, scene.id, 'brief', role()))


def change(repo, story, action):
    revision = repo.get_story(story.id).revision
    return store.change_locations(repo, story.id, revision, action)['dependent_scene_ids']


def three_scenes(tmp_path):
    """«Ранок» in Дім / кухня and «Двір» in Дім / двір (both with a brief), «Сад» in Сад (no brief)."""
    repo, story, kitchen, yard = setup(tmp_path, other='Локація: Дім / двір')
    garden = repo.create_scene(story.id, SceneCreate(title='Сад', beats='Локація: Сад', character_ids=['j']))
    return repo, story, with_brief(repo, story, kitchen), with_brief(repo, story, yard), garden


@pytest.mark.req('MEMORY-LOCATIONS')
def test_snapshot_records_sorted_aspect_text_pairs_per_shown_path(tmp_path):
    repo, story, scene, _ = setup(tmp_path)
    write(repo, lambda db: put_entries(db, story.id, lid(story, 'Дім'), ('walls', 'сірі', None)))
    write(repo, lambda db: put_entries(db, story.id, lid(story, 'Дім', 'кухня'),
                                       ('furniture', 'стіл', None), ('floor', 'плитка', None), ('furniture', 'стілець', None)))
    bundle = build_context(repo, scene.id, 'brief', role())
    recorded = {s.field: s.expected for s in bundle.dependency_snapshot.selectors if s.field.startswith('location_')}
    assert recorded['location_entries'] == {
        'Дім': [['walls', 'сірі']],
        'Дім / кухня': [['floor', 'плитка'], ['furniture', 'стіл'], ['furniture', 'стілець']]}
    assert sorted(recorded) == ['location_entries', 'location_neighbourhood']


@pytest.mark.req('MEMORY-LOCATIONS')
def test_snapshot_records_an_empty_list_for_a_shown_card_without_entries(tmp_path):
    repo, story, scene, _ = setup(tmp_path)
    bundle = build_context(repo, scene.id, 'brief', role())
    recorded = {s.field: s.expected for s in bundle.dependency_snapshot.selectors if s.field == 'location_entries'}
    assert recorded == {'location_entries': {'Дім': [], 'Дім / кухня': []}}


@pytest.mark.req('MEMORY-LOCATIONS')
def test_new_entry_stales_a_non_current_brief_but_not_the_head(tmp_path):
    repo, story, scene, _ = setup(tmp_path)
    old = brief_version(repo, story, scene)
    head = brief_version(repo, story, scene)
    repo.set_head(scene.id, 'brief', head.id, repo.get_scene(scene.id).revision)
    write(repo, lambda db: put_entries(db, story.id, lid(story, 'Дім', 'кухня'), ('furniture', 'стіл', None)))
    assert stale_fields(repo, story, old) == {'location_entries'}
    assert stale_fields(repo, story, head) == set()


@pytest.mark.req('MEMORY-LOCATIONS')
def test_entry_of_a_place_the_scene_does_not_show_stales_nothing(tmp_path):
    repo, story, scene, _ = setup(tmp_path)
    brief = brief_version(repo, story, scene)
    write(repo, lambda db: put_entries(db, story.id, lid(story, 'Ліс'), ('walls', 'мох', None)))
    assert stale_fields(repo, story, brief) == set()


@pytest.mark.req('MEMORY-LOCATIONS')
def test_old_location_context_selector_is_not_compared(tmp_path):
    repo, story, scene, _ = setup(tmp_path)
    bundle = build_context(repo, scene.id, 'brief', role())
    legacy = DependencySelector(kind='scene', owner_id=scene.id, field='location_context',
                                expected={'Дім': 'Старий дім.', 'Дім / кухня': ''})
    snapshot = bundle.dependency_snapshot.model_copy(update={'selectors': [*bundle.dependency_snapshot.selectors, legacy]})
    ref = repo.save_version(story.id, scene.id, 'brief', 'Текст.', bundle.input_refs, dependency_snapshot=snapshot)
    assert stale_fields(repo, story, ref) == set()


@pytest.mark.req('VALID-CARDS')
def test_entry_change_lists_dependent_scenes(tmp_path):
    repo, story, kitchen, yard, _ = three_scenes(tmp_path)
    put = lambda *path: lambda db: put_entries(db, story.id, lid(story, *path), ('furniture', 'стіл', None))
    assert change(repo, story, put('Дім', 'двір')) == [yard.id]
    assert change(repo, story, put('Дім', 'кухня')) == [kitchen.id]


@pytest.mark.req('VALID-CARDS')
def test_entry_change_on_a_parent_card_reaches_the_scenes_of_places_inside_it(tmp_path):
    repo, story, kitchen, yard, _ = three_scenes(tmp_path)
    assert change(repo, story, lambda db: put_entries(db, story.id, lid(story, 'Дім'), ('walls', 'сірі', None))) == [kitchen.id, yard.id]


@pytest.mark.req('VALID-CARDS')
def test_entry_change_on_a_card_whose_scene_has_no_brief_lists_nothing(tmp_path):
    repo, story, *_ = three_scenes(tmp_path)
    assert change(repo, story, lambda db: put_entries(db, story.id, lid(story, 'Сад'), ('general', 'Яблуні', None))) == []


@pytest.mark.req('VALID-CARDS')
def test_rewriting_an_entry_with_the_same_aspect_and_text_lists_nothing(tmp_path):
    repo, story, *_ = three_scenes(tmp_path)
    write(repo, lambda db: put_entries(db, story.id, lid(story, 'Дім'), ('walls', 'сірі', None)))
    assert change(repo, story, lambda db: put_entries(db, story.id, lid(story, 'Дім'), ('walls', 'сірі', None))) == []
