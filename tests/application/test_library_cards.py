"""LIBRARY-CARDS: the words and the marks of the library cards (neutral examples)."""
import pytest
from fastapi.testclient import TestClient

from storygen.application.library_cards import CardFacts, card_facts, library_cards
from storygen.application.settings import AppSettings
from storygen.domain import SceneCreate, StoryCreate
from storygen.generation.dependencies import save_manual_prose
from storygen.storage import library_settings
from storygen.storage.repository import Repository
from storygen.web.app import create_app
from tests.generation.test_audit_run import four_scenes
from tests.library.test_package import save_card, upload_cover
from tests.link_helpers import approve_links


def book(repo, title, *texts):
    """A story with one scene per text; None is a scene without prose."""
    story = repo.create_story(StoryCreate(title=title))
    scenes = [repo.create_scene(story.id, SceneCreate(title=f'Сцена {n}')) for n in range(1, len(texts) + 1)]
    for scene, text in [pair for pair in zip(scenes, texts) if pair[1] is not None]:
        save_manual_prose(repo, scene.id, text, repo.get_scene(scene.id).revision)
    return story, scenes


@pytest.mark.req('LIBRARY-CARDS')
def test_a_book_without_scenes_has_no_marks(tmp_path):
    repo = Repository(tmp_path)
    story, _ = book(repo, 'Порожня')
    assert library_cards(repo) == [{'story_id': story.id, 'words': 0, 'complete': False, 'valid': False}]


@pytest.mark.req('LIBRARY-CARDS')
def test_a_book_without_prose_has_no_marks(tmp_path):
    repo = Repository(tmp_path)
    story, _ = book(repo, 'Лише план', None, None)
    assert library_cards(repo) == [{'story_id': story.id, 'words': 0, 'complete': False, 'valid': False}]


@pytest.mark.req('LIBRARY-CARDS')
def test_a_partly_written_book_is_not_complete(tmp_path):
    repo = Repository(tmp_path)
    story, _ = book(repo, 'Почата', 'Три слова тут.', None)
    assert library_cards(repo) == [{'story_id': story.id, 'words': 3, 'complete': False, 'valid': False}]


@pytest.mark.req('LIBRARY-CARDS')
def test_prose_without_memory_is_not_valid(tmp_path):
    # The memory link of such a scene is `unavailable`, so the story menu still offers the validation.
    repo = Repository(tmp_path)
    book(repo, 'Без пам’яті', 'Два слова.')
    assert [card['valid'] for card in library_cards(repo)] == [False]


@pytest.mark.req('LIBRARY-CARDS')
def test_prose_in_every_active_scene_completes_the_book(tmp_path):
    repo = Repository(tmp_path)
    story, scenes = book(repo, 'Дописана', 'Три слова тут.', 'Два слова.', None)
    repo.set_scene_trashed(story.id, scenes[2].id, repo.get_scene(scenes[2].id).revision, restore=False)
    assert library_cards(repo) == [{'story_id': story.id, 'words': 5, 'complete': True, 'valid': False}]


@pytest.mark.req('LIBRARY-CARDS')
def test_an_unchecked_link_takes_the_valid_mark_until_it_is_approved(tmp_path):
    # The last of the four scenes has no prose: the valid mark does not wait for the whole book.
    repo, story, _, _ = four_scenes(tmp_path)
    assert [(card['complete'], card['valid']) for card in library_cards(repo)] == [(False, False)]
    approve_links(repo, story.id)
    assert [(card['complete'], card['valid']) for card in library_cards(repo)] == [(False, True)]


@pytest.mark.req('LIBRARY-CARDS')
def test_a_broken_book_does_not_stop_the_others(tmp_path):
    repo = Repository(tmp_path)
    whole, _ = book(repo, 'Ціла', 'Два слова.')
    broken, scenes = book(repo, 'Пошкоджена', 'Три слова тут.')
    ref = repo.get_version(repo.get_scene(scenes[0].id).heads['prose'])
    (tmp_path / ref.relative_path).write_text('інше', encoding='utf-8')
    repo.db.bump_generation()  # PERF-001-S06: a file changed outside the app is noticed in the next data generation
    assert library_cards(repo) == [{'story_id': broken.id, 'error': True},
                                   {'story_id': whole.id, 'words': 2, 'complete': True, 'valid': False}]


@pytest.mark.req('LIBRARY-CARDS')
def test_a_book_trashed_after_the_list_was_read_is_skipped(tmp_path, monkeypatch):
    repo = Repository(tmp_path)
    kept, _ = book(repo, 'Лишається', 'Два слова.')
    gone, _ = book(repo, 'Викинута', 'Два слова.')
    listed = repo.list_stories()
    repo.set_story_trashed(gone.id, repo.get_story(gone.id).revision, False)
    monkeypatch.setattr(repo, 'list_stories', lambda: listed)
    assert [card['story_id'] for card in library_cards(repo)] == [kept.id]


@pytest.mark.req('LIBRARY-CARDS')
def test_counting_keeps_the_snapshot_of_the_open_book(tmp_path):
    # PERF-001-S06 keeps four stories: counting six must not push out the one the author works on.
    repo = Repository(tmp_path)
    opened, _ = book(repo, 'Відкрита', 'Два слова.')
    for number in range(5):
        book(repo, f'Інша {number}', 'Два слова.')
    repo.db.bump_generation()
    repo.snapshots.items.clear()
    repo.context_view(opened.id)
    library_cards(repo)
    assert list(repo.snapshots.items) == [opened.id]


@pytest.mark.req('LIBRARY-CARDS')
def test_card_facts_name_the_cover_and_the_publication(tmp_path):
    repo = Repository(tmp_path)
    plain, _ = book(repo, 'Без обкладинки')
    full, _ = book(repo, 'З обкладинкою')
    broken, _ = book(repo, 'Нечитабельний запис')
    cover = upload_cover(repo, full)
    save_card(repo, full, cover)
    library_settings.write_payload(repo, f'library:{full.id}', '{"url":"https://books.example/1"}')
    library_settings.write_payload(repo, f'library:{broken.id}', '{не JSON')
    facts = card_facts(repo, repo.list_stories())
    assert facts[full.id] == CardFacts(cover_id=cover, published=True)
    assert facts[plain.id] == CardFacts(cover_id=None, published=False)
    assert facts[broken.id] == CardFacts(cover_id=None, published=False)


@pytest.mark.req('LIBRARY-CARDS')
def test_the_route_answers_the_cards_and_writes_nothing(tmp_path):
    calls = []
    app = create_app(AppSettings(data_dir=tmp_path), gateway_factory=lambda provider: calls.append(provider))
    repo = app.state.repo
    story, _ = book(repo, 'Маяк', 'Два слова.')
    generation = repo.db.generation()
    with TestClient(app, base_url='http://127.0.0.1:8765') as client:
        answer = client.get('/api/library/cards')
        assert (answer.status_code, answer.json()) == (
            200, {'cards': [{'story_id': story.id, 'words': 2, 'complete': True, 'valid': False}]})
        assert repo.db.generation() == generation
    assert calls == []
