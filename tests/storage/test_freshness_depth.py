"""Freshness on a cold cache must not follow the book by recursion (#670)."""
import sys

import pytest

from storygen.dependency_models import DependencySnapshot
from storygen.domain import SceneCreate, StoryCreate, new_id
from storygen.storage.repository import Repository
from storygen.storage.snapshots import freshness
from tests.storage.test_links import book

LONG_CHAIN = 400


def stack_depth(call):
    """(deepest Python stack met during the call, its result)."""
    deepest = 0

    def profile(frame, event, _):
        nonlocal deepest
        depth = 0
        while frame:
            depth += 1
            frame = frame.f_back
        deepest = max(deepest, depth)
    previous = sys.getprofile()
    sys.setprofile(profile)
    try:
        result = call()
    finally:
        sys.setprofile(previous)
    return deepest, result


def cold_stale(root, story, version_id):
    """A new Repository, as after a restart: nothing parsed or computed is carried over."""
    view = Repository(root).context_view(story.id)
    return lambda: freshness(view, version_id).stale


@pytest.mark.req('PERF-001')
@pytest.mark.parametrize('head', ['brief', 'draft', 'prose', 'memory'])
def test_cold_freshness_of_a_head_takes_the_same_stack_for_any_scene(tmp_path, head):
    repo, story, scenes = book(tmp_path, 7)
    third, seventh = (repo.get_scene(scenes[i].id).heads[head] for i in (2, 6))
    near = stack_depth(cold_stale(tmp_path, story, third))
    far = stack_depth(cold_stale(tmp_path, story, seventh))
    assert near[1] is False
    assert far == near


@pytest.mark.req('PERF-001')
def test_cold_freshness_follows_a_long_chain_of_superseded_versions(tmp_path):
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Твір'))
    first = repo.save_version(story.id, None, 'memory', 'Перша', [])
    last = first
    with repo.db.connection() as db:  # rows only: hundreds of save_version calls would take most of a minute
        for _ in range(LONG_CHAIN):
            snapshot = DependencySnapshot(scope='memory', selectors=[], refs={last.id: last.sha256},
                                          ref_baselines={last.id: None}, scene_order=[])
            last = last.model_copy(update={'id': new_id(), 'dependency_snapshot': snapshot})
            db.execute('INSERT INTO versions VALUES(?,?,?,?,?)', (last.id, story.id, None, last.kind, last.model_dump_json()))
    assert cold_stale(tmp_path, story, last.id)() is False
    (tmp_path / first.relative_path).write_text('Змінено поза застосунком', encoding='utf-8')
    assert cold_stale(tmp_path, story, last.id)() is True


@pytest.mark.req('PERF-001')
def test_a_source_in_a_trashed_scene_is_unavailable_not_an_error(tmp_path):
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Твір'))
    scene = repo.create_scene(story.id, SceneCreate(title='Перша', beats='Студія'))
    source = repo.save_version(story.id, scene.id, 'draft', 'Чернетка без знімка', [])
    snapshot = DependencySnapshot(scope='memory', selectors=[], refs={source.id: source.sha256},
                                  ref_baselines={source.id: None}, scene_order=[])
    version = repo.save_version(story.id, None, 'memory', 'Пам’ять', [source.id], dependency_snapshot=snapshot)
    repo.set_scene_trashed(story.id, scene.id, repo.get_scene(scene.id).revision, restore=False)
    result = freshness(Repository(tmp_path).context_view(story.id), version.id)
    assert [(change.version_id, change.reason) for change in result.reasons] == [(source.id, 'source_unavailable')]
