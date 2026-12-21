"""SERIES-LIBRARY: the library groups the books of a series and labels their cards (neutral examples)."""
import re

from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.book.library import library_entries
from storygen.domain import StoryCreate
from storygen.storage import series as store
from storygen.web.app import create_app
from tests.onboarding.helpers import dismiss_wizard


def client_for(tmp_path):
    app = create_app(AppSettings(data_dir=tmp_path / 'data', env_file=tmp_path / 'absent.env'))
    dismiss_wizard(app.state.repo)  # the empty library shows the library, not the first-run wizard
    return TestClient(app, base_url='http://127.0.0.1'), app.state.repo


def story(repo, title):
    return repo.create_story(StoryCreate(title=title))


def join(repo, item, created, number=None, bible=False):
    return store.set_story_series(repo, created.id, item.id, number, None, created.revision, bible=bible)


def shape(entries):
    return [(e.series.title if e.series else None, [b.title for b in e.books]) for e in entries]


def test_series_go_newest_first_and_standalone_books_close_the_list(tmp_path):
    # A series is as new as its newest active book; inside it the bible comes first, then the books by number. A trashed
    # book leaves the group, a series without active books is not shown. The books of no series are the last group.
    client, repo = client_for(tmp_path)
    item = store.create_series(repo, 'Сага')
    empty = store.create_series(repo, 'Порожня')
    second = story(repo, 'Друга')
    other = store.create_series(repo, 'Інша')
    join(repo, other, story(repo, 'Книга іншої'), 1)
    alone = story(repo, 'Окрема')
    first = story(repo, 'Перша')
    bible = story(repo, 'Світ')
    story(repo, 'Середня окрема')
    gone = story(repo, 'Викинута')
    newest = story(repo, 'Найновіша окрема')
    join(repo, item, second, 2)
    join(repo, item, first, 1)
    join(repo, item, bible, bible=True)
    gone = join(repo, item, gone, 3)
    repo.set_story_trashed(gone.id, gone.revision, False)
    lonely = join(repo, empty, story(repo, 'Сама'), 1)
    repo.set_story_trashed(lonely.id, lonely.revision, False)
    entries = library_entries(repo.list_stories(), store.list_series(repo))
    assert shape(entries) == [('Сага', ['Світ', 'Перша', 'Друга']), ('Інша', ['Книга іншої']),
                              (None, ['Найновіша окрема', 'Середня окрема', 'Окрема'])]


def test_a_trashed_book_does_not_lift_its_series(tmp_path):
    client, repo = client_for(tmp_path)
    older, newer = store.create_series(repo, 'Давня'), store.create_series(repo, 'Свіжа')
    join(repo, older, story(repo, 'Перша давньої'), 1)
    join(repo, newer, story(repo, 'Перша свіжої'), 1)
    gone = join(repo, older, story(repo, 'Викинута'), 2)
    repo.set_story_trashed(gone.id, gone.revision, False)
    assert shape(library_entries(repo.list_stories(), store.list_series(repo))) == [
        ('Свіжа', ['Перша свіжої']), ('Давня', ['Перша давньої'])]


def test_an_empty_library_shows_the_empty_state(tmp_path):
    client, repo = client_for(tmp_path)
    assert library_entries([], store.list_series(repo)) == []
    item = store.create_series(repo, 'Сага')
    only = join(repo, item, story(repo, 'Перша'), 1)
    repo.set_story_trashed(only.id, only.revision, False)
    page = client.get('/').text
    assert '<div class="empty">' in page and '<section class="library-series"' not in page


def heading(page):
    found = re.search(r'<section class="library-series"[^>]*><h2>(.*?)</h2>', page, re.S)
    return found and found[1]


def cards(page):
    return re.findall(r'<p class="card-series">(.*?)</p>', page)


def test_library_page_groups_and_labels_the_series_books(tmp_path):
    client, repo = client_for(tmp_path)
    item = store.create_series(repo, 'Сага')
    join(repo, item, story(repo, 'Перша'), 1)
    join(repo, item, story(repo, 'Світ'), bible=True)
    story(repo, 'Окрема')
    page = client.get('/', headers={'accept-language': 'uk'}).text
    group = re.search(r'<section class="library-series"[^>]*>(.*?)</section>', page, re.S)
    assert re.sub(r'<[^>]+>', '', heading(page)) == 'Серія «Сага»'
    assert f'<a href="/series/{item.id}">«Сага»</a>' in heading(page)
    assert 'Перша' in group[1] and 'Світ' in group[1] and 'Окрема' not in group[1]
    labels = [re.sub(r'<[^>]+>', '', c) for c in cards(page)]
    assert labels == ['Серія «Сага», біблія світу', 'Серія «Сага», книга 1']
    english = client.get('/', headers={'accept-language': 'en'}).text
    assert [re.sub(r'<[^>]+>', '', c) for c in cards(english)] == ['Series «Сага», world bible', 'Series «Сага», book 1']
    assert re.sub(r'<[^>]+>', '', heading(english)) == 'Series «Сага»'


def test_books_of_no_series_have_a_heading_only_next_to_a_series(tmp_path):
    client, repo = client_for(tmp_path)
    story(repo, 'Окрема')
    assert '<section class="library-series' not in client.get('/').text
    join(repo, store.create_series(repo, 'Сага'), story(repo, 'Перша'), 1)
    page = client.get('/', headers={'accept-language': 'uk'}).text
    last = page[page.index('<section class="library-series library-no-series">'):]
    assert re.sub(r'<[^>]+>', '', re.search(r'<h2>(.*?)</h2>', last, re.S)[1]) == 'Без серії'
    assert 'Окрема' in last and 'Перша' not in last


def test_store_library_groups_without_a_series_link(tmp_path, store_edition):
    client, repo = client_for(tmp_path)
    item = store.create_series(repo, 'Сага')
    join(repo, item, story(repo, 'Перша'), 1)
    page = client.get('/').text
    assert heading(page) == '<span data-i18n="library.series">Серія</span> «Сага»'
    assert '/series/' not in page
    assert [re.sub(r'<[^>]+>', '', c) for c in cards(page)] == ['Серія «Сага», книга 1']
