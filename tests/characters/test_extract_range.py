"""ONBOARDING (spec 2026-12-05 §5): the character search over a scene range — the first chapters of an imported book."""
import pytest

from storygen.characters.extract_plan import extract_plan
from storygen.domain import SceneCreate, StoryCreate
from storygen.generation.readiness import preview
from storygen.generation.worker import RunCoordinator
from storygen.run_models import RANGE_ORDER, RANGE_STRANGER, RunRequest
from tests.characters.test_extract_plan import WORDS, local_role
from tests.generation.test_memory_build import with_cards, written_book


def six(tmp_path):
    return written_book(tmp_path, [WORDS] * 6, memory_role=local_role())


def ids(scenes):
    return [s.id for s in scenes]


def test_range_groups_only_range_scenes(tmp_path):
    repo, story, scenes = six(tmp_path)
    plan = extract_plan(repo, story.id, 1000, scene_range=(scenes[1].id, scenes[3].id))
    assert plan['ready'] is True, plan['reason']
    assert [scene_id for group in plan['groups'] for scene_id in group] == ids(scenes[1:4])
    assert plan['scenes_count'] == 3


def test_range_in_fingerprint(tmp_path):
    repo, story, scenes = six(tmp_path)
    whole = extract_plan(repo, story.id, 1000)
    part = extract_plan(repo, story.id, 1000, scene_range=(scenes[0].id, scenes[2].id))
    assert part['plan_fingerprint'] != whole['plan_fingerprint']
    assert extract_plan(repo, story.id, 1000, scene_range=(scenes[0].id, scenes[5].id))['plan_fingerprint'] == whole['plan_fingerprint']


def test_range_requires_both_ends():
    with pytest.raises(ValueError, match='Задайте обидві межі діапазону пошуку'):
        RunRequest(story_id='s', mode='character_extract', extract_from_scene_id='a')
    with pytest.raises(ValueError, match='Межі діапазону пошуку дозволені лише для пошуку персонажів'):
        RunRequest(story_id='s', scene_id='x', mode='rebuild_memory', extract_from_scene_id='a', extract_until_scene_id='b')
    dumped = RunRequest(story_id='s', mode='character_extract').model_dump()
    assert 'extract_from_scene_id' not in dumped and 'extract_until_scene_id' not in dumped


def test_range_order_and_story(tmp_path):
    repo, story, scenes = six(tmp_path)
    backwards = extract_plan(repo, story.id, 1000, scene_range=(scenes[3].id, scenes[1].id))
    assert backwards['ready'] is False and backwards['reason'] == RANGE_ORDER and backwards['plan_fingerprint'] is None
    other = repo.create_story(StoryCreate(title='Інша'))
    stranger = repo.create_scene(other.id, SceneCreate(title='Чужа'))
    refused = extract_plan(repo, story.id, 1000, scene_range=(scenes[0].id, stranger.id))
    assert refused['ready'] is False and refused['reason'] == RANGE_STRANGER


def test_run_reads_only_the_range(tmp_path):
    repo, story, scenes = six(tmp_path)
    request = RunRequest(story_id=story.id, mode='character_extract', group_words=1000,
                         extract_from_scene_id=scenes[0].id, extract_until_scene_id=scenes[1].id)
    shown = preview(repo, request)
    assert shown['ready'] is True and shown['scenes_count'] == 2
    run = RunCoordinator(repo).enqueue(request.model_copy(update={'extract_plan_fingerprint': shown['plan_fingerprint']}), 'range')
    assert run.request.extract_until_scene_id == scenes[1].id


def test_range_plan_counts_existing_cards(tmp_path):
    repo, story, scenes = six(tmp_path)
    with_cards(repo, story, 'Оля', 'Марко')
    plan = extract_plan(repo, story.id, 1000, scene_range=(scenes[2].id, scenes[5].id))
    assert plan['cards_count'] == 2


def test_trashed_range_end_is_named(tmp_path):
    # Wizard polish #12: an end chapter moved to the trash is named so, not «does not belong to this book».
    from storygen.authoring.trash import trash_scene
    from storygen.run_models import RANGE_TRASHED
    repo, story, scenes = six(tmp_path)
    trash_scene(repo, story.id, scenes[2].id, repo.get_scene(scenes[2].id).revision)
    plan = extract_plan(repo, story.id, 1000, scene_range=(scenes[0].id, scenes[2].id))
    assert plan['ready'] is False and plan['reason'] == RANGE_TRASHED
    built = preview(repo, RunRequest(story_id=story.id, scene_id=scenes[0].id, mode='rebuild_memory',
                                     memory_until_scene_id=scenes[2].id))
    assert built['ready'] is False and built['reason'] == RANGE_TRASHED
