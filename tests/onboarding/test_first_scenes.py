"""ONBOARDING (spec 2026-12-05 §5): the «first chapters» of an imported book — 8 000 words, 1 to 10 scenes."""
from storygen.domain import SceneCreate, StoryCreate
from storygen.onboarding.first_scenes import FIRST_MAX, FIRST_MIN, FIRST_WORDS, first_scenes
from storygen.storage.repository import Repository


def book(tmp_path, words):
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Книга'))
    scenes = [repo.create_scene(story.id, SceneCreate(title=f'Розділ {i + 1}', target_words=max(1, n)))
              for i, n in enumerate(words)]
    return repo, story, scenes


def test_constants():
    assert (FIRST_WORDS, FIRST_MIN, FIRST_MAX) == (8000, 1, 10)


def test_until_eight_thousand_words(tmp_path):
    repo, story, scenes = book(tmp_path, [3000] * 6)
    assert first_scenes(repo.context_view(story.id)) == [s.id for s in scenes[:3]]


def test_one_long_scene(tmp_path):
    repo, story, scenes = book(tmp_path, [20000, 3000])
    assert first_scenes(repo.context_view(story.id)) == [scenes[0].id]


def test_at_most_ten(tmp_path):
    repo, story, scenes = book(tmp_path, [100] * 30)
    assert first_scenes(repo.context_view(story.id)) == [s.id for s in scenes[:10]]


def test_reading_order_and_active_only(tmp_path):
    repo, story, scenes = book(tmp_path, [3000] * 4)
    repo.set_scene_trashed(story.id, scenes[0].id, repo.get_scene(scenes[0].id).revision, False)
    assert first_scenes(repo.context_view(story.id)) == [s.id for s in scenes[1:4]]


def test_empty_book(tmp_path):
    repo, story, _ = book(tmp_path, [])
    assert first_scenes(repo.context_view(story.id)) == []
