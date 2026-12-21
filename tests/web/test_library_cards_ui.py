"""LIBRARY-CARDS: the markup of the library cards; behaviour in tests/web/browser/library-cards.spec.mjs."""
import re

import pytest
from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.domain import StoryCreate
from storygen.storage import library_settings, publication_store
from storygen.web.app import create_app
from storygen.web.localization import catalogs
from tests.library.test_package import save_card, upload_cover


def card_of(tmp_path, language, prepare=lambda repo, story: None):
    app = create_app(AppSettings(data_dir=tmp_path))
    story = app.state.repo.create_story(StoryCreate(title='Маяк', target_words=15000))
    cover = prepare(app.state.repo, story)
    with TestClient(app, base_url='http://127.0.0.1:8765') as client:
        html = client.get('/', headers={'accept-language': language}).text
    return story, cover, re.search(r'<article class="card library-card".*?</article>', html, re.S)[0]


@pytest.mark.req('LIBRARY-CARDS')
def test_a_plain_card_waits_for_the_words_and_has_no_cover(tmp_path):
    story, _, card = card_of(tmp_path, 'uk')
    assert '… / 15000 слів' in card and '<img' not in card and 'has-cover' not in card and 'is-on' not in card
    assert re.findall(r' title="([^"]+)"', card) == ['Не опубліковано в бібліотеці', 'Рахуємо…', 'Рахуємо…', 'У кошик']
    assert re.findall(r' aria-label="([^"]+)"', card) == ['Не опубліковано в бібліотеці', 'Рахуємо…', 'Рахуємо…', 'У кошик']


@pytest.mark.req('LIBRARY-CARDS')
def test_the_trash_button_is_outside_the_link(tmp_path):
    story, _, card = card_of(tmp_path, 'en')
    link, rest = card.split('</a>')
    assert f'href="/stories/{story.id}"' in link and '<button' not in link
    assert f'data-trash-story="{story.id}" data-revision="{story.revision}" title="Move to trash"' in rest


@pytest.mark.req('LIBRARY-CARDS')
def test_a_published_book_with_a_cover(tmp_path):
    def prepare(repo, story):
        cover = upload_cover(repo, story)
        save_card(repo, story, cover)
        library_settings.write_payload(repo, f'library:{story.id}', '{"url":"https://books.example/1"}')
        return cover
    story, cover, card = card_of(tmp_path, 'uk', prepare)
    assert f'src="/api/stories/{story.id}/publication/covers/{cover}"' in card
    assert re.findall(r'class="card-mark ([^"]+)"', card) == ['card-mark-published is-on', 'card-mark-complete', 'card-mark-valid']
    assert 'title="Опубліковано в бібліотеці"' in card


@pytest.mark.req('LIBRARY-CARDS')
def test_every_text_of_the_card_has_both_languages():
    names = ['words', 'no_series', 'trash', 'mark.counting', 'mark.failed', *(f'mark.{prefix}{name}' for prefix in ('', 'not_')
                                                                            for name in ('published', 'complete', 'valid'))]
    assert [key for key in names for language in ('uk', 'en') if f'library.{key}' not in catalogs()[language]] == []


@pytest.mark.req('LIBRARY-CARDS')
def test_a_book_trashed_between_the_reads_of_one_page_does_not_break_it(tmp_path, monkeypatch):
    app = create_app(AppSettings(data_dir=tmp_path))
    repo = app.state.repo
    kept = repo.create_story(StoryCreate(title='Лишається'))
    gone = repo.create_story(StoryCreate(title='Зникає'))
    real = publication_store.cover_ids

    def trash_then_read(source):
        repo.set_story_trashed(gone.id, gone.revision, False)
        return real(source)
    monkeypatch.setattr(publication_store, 'cover_ids', trash_then_read)
    with TestClient(app, base_url='http://127.0.0.1:8765') as client:
        page = client.get('/')
    assert page.status_code == 200
    assert re.findall(r'data-story-card="([^"]+)"', page.text) == [gone.id, kept.id]
