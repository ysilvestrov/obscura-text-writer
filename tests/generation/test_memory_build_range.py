"""ONBOARDING (spec 2026-12-05 §5): `rebuild_memory` up to an end scene — the first chapters of an imported book."""
import pytest
from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.domain import StoryCreate
from storygen.generation.readiness import preview
from storygen.generation.worker import RunCoordinator
from storygen.run_models import RunRequest
from storygen.web.app import create_app

from tests.generation.test_memory_build import give_memory, rebuild, written_book

TEXTS = ['Перша.', 'Друга.', 'Третя.', 'Четверта.', "П'ята."]


def test_range_limits_targets(tmp_path):
    repo, story, scenes = written_book(tmp_path, TEXTS)
    worker = RunCoordinator(repo)
    run = worker.enqueue(rebuild(story, scenes[0], memory_until_scene_id=scenes[2].id), 'range')
    assert [task['scene_id'] for task in run.tasks] == [s.id for s in scenes[:3]]
    other_repo, other_story, other_scenes = written_book(tmp_path / 'whole', TEXTS)
    whole = RunCoordinator(other_repo).enqueue(rebuild(other_story, other_scenes[0]), 'whole')
    assert [task['scene_id'] for task in whole.tasks] == [s.id for s in other_scenes]


def test_range_in_plan_fingerprint(tmp_path):
    repo, story, scenes = written_book(tmp_path, TEXTS)
    three = preview(repo, rebuild(story, scenes[0], memory_until_scene_id=scenes[2].id))
    four = preview(repo, rebuild(story, scenes[0], memory_until_scene_id=scenes[3].id))
    whole = preview(repo, rebuild(story, scenes[0]))
    assert three['ready'] is True, three['reason']
    assert len({three['plan_fingerprint'], four['plan_fingerprint'], whole['plan_fingerprint']}) == 3
    last = preview(repo, rebuild(story, scenes[0], memory_until_scene_id=scenes[4].id))
    assert last['plan_fingerprint'] == whole['plan_fingerprint']  # the range to the last scene is the whole book


def test_range_refuses_until_before_start(tmp_path):
    repo, story, scenes = written_book(tmp_path, TEXTS)
    result = preview(repo, rebuild(story, scenes[2], memory_until_scene_id=scenes[1].id))
    assert result['ready'] is False and result['reason'] == 'Кінець діапазону стоїть раніше за його початок'
    other = repo.create_story(StoryCreate(title='Інша'))
    from storygen.domain import SceneCreate
    stranger = repo.create_scene(other.id, SceneCreate(title='Чужа'))
    result = preview(repo, rebuild(story, scenes[0], memory_until_scene_id=stranger.id))
    assert result['ready'] is False and result['reason'] == 'Сцена діапазону не належить цьому твору'


def test_range_field_only_for_rebuild():
    with pytest.raises(ValueError, match='Кінець діапазону дозволений лише для побудови пам’яті'):
        RunRequest(story_id='s', scene_id='x', mode='stage', stage='memory', memory_until_scene_id='y')
    assert 'memory_until_scene_id' not in RunRequest(story_id='s', scene_id='x', mode='rebuild_memory').model_dump()


def test_memory_build_endpoint_until(tmp_path):
    repo, story, scenes = written_book(tmp_path, TEXTS)
    give_memory(repo, story, scenes[0])
    http = TestClient(create_app(AppSettings(data_dir=tmp_path)), base_url='http://127.0.0.1:8765')
    data = http.get(f'/api/stories/{story.id}/memory-build', params={'until': scenes[2].id}).json()
    assert data == {'scene_id': scenes[1].id, 'count': 2, 'buildable': True}
    assert http.get(f'/api/stories/{story.id}/memory-build').json()['count'] == 4
    done = http.get(f'/api/stories/{story.id}/memory-build', params={'until': scenes[0].id}).json()
    assert done == {'scene_id': None, 'count': 0, 'buildable': False}


def test_readiness_route_passes_until(tmp_path):
    repo, story, scenes = written_book(tmp_path, TEXTS)
    http = TestClient(create_app(AppSettings(data_dir=tmp_path)), base_url='http://127.0.0.1:8765')
    params = {'scene_id': scenes[0].id, 'operation': 'rebuild_memory'}
    whole = http.get(f'/api/stories/{story.id}/readiness', params=params).json()['operations']['rebuild_memory']
    part = http.get(f'/api/stories/{story.id}/readiness',
                    params={**params, 'memory_until_scene_id': scenes[1].id}).json()['operations']['rebuild_memory']
    assert part['plan_fingerprint'] != whole['plan_fingerprint']
    assert part['plan_fingerprint'] == preview(repo, rebuild(story, scenes[0], memory_until_scene_id=scenes[1].id))['plan_fingerprint']


def test_buildable_looks_only_at_the_range(tmp_path):
    """Final review I-1: `buildable` judges the targets inside the range, not the last scenes of the whole book."""
    repo, story, scenes = written_book(tmp_path, [TEXTS[0], TEXTS[0], TEXTS[0], '', ''])
    http = TestClient(create_app(AppSettings(data_dir=tmp_path)), base_url='http://127.0.0.1:8765')
    data = http.get(f'/api/stories/{story.id}/memory-build', params={'until': scenes[2].id}).json()
    assert data == {'scene_id': scenes[0].id, 'count': 3, 'buildable': True}
    repo2, story2, scenes2 = written_book(tmp_path / 'other', ['', TEXTS[0], TEXTS[0]])
    http2 = TestClient(create_app(AppSettings(data_dir=tmp_path / 'other')), base_url='http://127.0.0.1:8765')
    data = http2.get(f'/api/stories/{story2.id}/memory-build', params={'until': scenes2[1].id}).json()
    assert data == {'scene_id': scenes2[0].id, 'count': 2, 'buildable': False}
