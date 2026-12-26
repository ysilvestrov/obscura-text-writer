"""ONBOARDING-ROUTE (spec 2026-12-05 §2): «Застосувати до всіх творів» — only untouched stories, budget filled where missing."""
from storygen.domain import StoryCreate
from storygen.authoring.blueprints import save_role_settings
from storygen.onboarding.bundles import materialize
from storygen.onboarding.route import DefaultRoute, load_route, save_route
from storygen.providers.models import ProviderSettings, RoleSettings
from tests.onboarding.test_materialize import ALL_MODELS, catalog, row
from tests.onboarding.test_route_apply import budget, client, has_route  # noqa: F401 (fixture)


def route_to(client, bundle_id):
    repo = client.app.state.repo
    profile_id, version = materialize(repo, bundle_id, catalog([row(m) for m in ALL_MODELS]))
    current = load_route(repo)
    return save_route(repo, DefaultRoute(kind='openrouter', revision=0, profile_id=profile_id, profile_version=version,
                                         bundle_id=bundle_id, bundle_data_version=1), current.revision if current else None)


def bare(client, title, mode='chat'):
    return client.app.state.repo.create_story(StoryCreate(title=title, writing_mode=mode)).id


def manual(client, title):
    repo = client.app.state.repo
    story_id = bare(client, title)
    save_role_settings(repo, story_id, 'writer', RoleSettings(provider=ProviderSettings(model='my-local')), repo.get_story(story_id).revision)
    return story_id


def preview(client):
    response = client.post('/api/onboarding/route/apply-all/preview')
    assert response.status_code == 200, response.text
    return response.json()


def test_applies_to_unconfigured_and_previous_bundle(client):
    route_to(client, 'cheap')
    previous = client.post('/api/stories', json={'title': 'Стара дорога'}).json()['id']
    route_to(client, 'best')
    empty, hand = bare(client, 'Порожній'), manual(client, 'Вручну')
    shown = preview(client)
    assert sorted(shown['apply']) == sorted([previous, empty])
    assert shown['skipped'] == [{'story_id': hand, 'title': 'Вручну', 'reason': 'змінено вручну, пропущено'}]
    done = client.post('/api/onboarding/route/apply-all', json={'revision_token': shown['revision_token']})
    assert done.status_code == 200, done.text
    assert sorted(done.json()['applied']) == sorted([previous, empty])
    repo = client.app.state.repo
    assert repo.read_role_settings(previous)['writer']['provider']['model'] == 'anthropic/claude-sonnet-5.5'
    assert repo.read_role_settings(hand)['writer']['provider']['model'] == 'my-local'
    assert preview(client)['apply'] == []


def test_budget_only_filled(client):
    route_to(client, 'cheap')
    rich, poor = bare(client, 'Багатий'), bare(client, 'Без бюджету')
    client.put(f'/api/stories/{rich}/budget', json={'expected_revision': 0, 'limit_usd': '20', 'default_run_limit_usd': '2'})
    shown = preview(client)
    client.post('/api/onboarding/route/apply-all', json={'revision_token': shown['revision_token']})
    assert budget(client, rich)['policy']['limit_nanos'] == 20 * 10**9
    assert has_route(client, poor)


def test_mode_untouched(client):
    route_to(client, 'cheap')
    author = bare(client, 'Сам', mode='author')
    shown = preview(client)
    client.post('/api/onboarding/route/apply-all', json={'revision_token': shown['revision_token']})
    assert client.app.state.repo.get_story(author).writing_mode == 'author'
    assert has_route(client, author)


def test_stale_token_conflict(client):
    route_to(client, 'cheap')
    first, second = bare(client, 'Перший'), bare(client, 'Другий')
    shown = preview(client)
    repo = client.app.state.repo
    save_role_settings(repo, second, 'writer', RoleSettings(provider=ProviderSettings(model='my-local')), repo.get_story(second).revision)
    refused = client.post('/api/onboarding/route/apply-all', json={'revision_token': shown['revision_token']})
    assert refused.status_code == 409
    assert repo.read_role_settings(first) == {}


def test_read_only_book_skipped_in_store(client, store_edition):
    from storygen.book.guard import READ_ONLY
    from storygen.domain import SceneCreate
    from tests.web.test_long_prose_guard import PARTS, put_structure
    route_to(client, 'cheap')
    repo = client.app.state.repo
    book = bare(client, 'Книга з частинами')
    first = repo.create_scene(book, SceneCreate(title='Перша'))
    second = repo.create_scene(book, SceneCreate(title='Друга'))
    put_structure(repo, book, PARTS, {first.id: 'a1', second.id: 'b1'}, repo.get_story(book).revision)
    # Its settings are never read, so damaged ones do not stop the preview of the other books.
    with repo.db.connection() as db:
        db.execute("INSERT INTO role_settings(story_id,role,payload) VALUES(?,'writer','{')", (book,))
    flat = bare(client, 'Звичайний')
    shown = preview(client)
    assert shown['apply'] == [flat]
    assert shown['skipped'] == [{'story_id': book, 'title': 'Книга з частинами', 'reason': READ_ONLY}]


def opened_by_preview(client, monkeypatch):
    """How many database connections one preview opens."""
    database, opened = client.app.state.repo.db, []
    real = database.connection
    monkeypatch.setattr(database, 'connection', lambda: opened.append(1) or real())
    preview(client)
    monkeypatch.setattr(database, 'connection', real)
    return len(opened)


def test_the_preview_of_a_large_library_reads_it_once(client, monkeypatch):
    # #530: three connections and a check of the same preset per book took seconds in a library of a thousand books.
    route_to(client, 'cheap')
    client.post('/api/stories', json={'title': 'Стара дорога'})
    route_to(client, 'best')
    bare(client, 'Порожній'), manual(client, 'Вручну')
    few = opened_by_preview(client, monkeypatch)
    for n in range(10):
        bare(client, f'Порожній {n}'), manual(client, f'Вручну {n}')
    assert opened_by_preview(client, monkeypatch) == few


def test_the_preview_in_store_reads_only_guarded_books_one_by_one(client, store_edition, monkeypatch):
    route_to(client, 'cheap')
    bare(client, 'Перший')
    few = opened_by_preview(client, monkeypatch)
    for n in range(10):
        bare(client, f'Твір {n}')
    assert opened_by_preview(client, monkeypatch) == few


def test_a_refused_preset_skips_every_book_with_its_reason(client, monkeypatch):
    route_to(client, 'cheap')
    books = [bare(client, 'Перший'), bare(client, 'Другий')]

    def refuse(*_):
        raise ValueError('Комплект не підходить')
    monkeypatch.setattr('storygen.role_profiles.preview_profile', refuse)
    shown = preview(client)
    assert shown['apply'] == []
    assert sorted(item['story_id'] for item in shown['skipped']) == sorted(books)
    assert [item['reason'] for item in shown['skipped']] == ['Комплект не підходить', 'Комплект не підходить']
