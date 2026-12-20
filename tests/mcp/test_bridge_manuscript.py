"""R-48 PR 2 (design §6): `import_manuscript` and `start_run(action='rebuild_memory')` through the real Obscura app.
No provider calls: the worker is not started (the test client is not a context manager)."""
import base64
import os

import anyio
import pytest

pytest.importorskip('mcp')

from fastapi.testclient import TestClient  # noqa: E402
from mcp import Client  # noqa: E402

from storygen.application.settings import AppSettings  # noqa: E402
from storygen.mcp import bridge as bridge_module  # noqa: E402
from storygen.mcp.bridge import BRIDGE_HEADERS, MEMORY_CHAT_PATH, MEMORY_FINGERPRINT, MEMORY_PLAN_STALE, TOOLS, build_server  # noqa: E402
from storygen.web.app import create_app  # noqa: E402

from tests.generation.test_memory_build import give_memory, with_cards, written_book  # noqa: E402
from tests.mcp.test_bridge import call, text  # noqa: E402
from tests.mcp.test_bridge_settings import ok  # noqa: E402

BOOK = '\n\n'.join(['# Книга', '## Глава перша', 'Текст першої глави. ' * 5, '## Глава друга', 'Текст другої глави. ' * 5])


def bridge(tmp_path):
    app = create_app(AppSettings(data_dir=tmp_path))
    http = TestClient(app, base_url='http://127.0.0.1:8765')
    http.headers.update(BRIDGE_HEADERS)
    return app, http, build_server(http)


def author_mode(app, story, mode):
    """The writing mode is the author's: the bridge client may not change it, so a client without the bridge header does."""
    revision = app.state.repo.get_story(story.id).revision
    response = TestClient(app, base_url='http://127.0.0.1:8765').put(
        f'/api/stories/{story.id}/writing-mode', json={'writing_mode': mode, 'expected_revision': revision})
    assert response.status_code == 200, response.text


def manuscript(tmp_path, name='book.md', content=BOOK):
    path = tmp_path / 'files' / name
    path.parent.mkdir(exist_ok=True)
    path.write_text(content, encoding='utf-8')
    return str(path)


def preview(server, **arguments):
    return ok(call(server, 'import_manuscript', arguments))


def test_import_manuscript_preview_from_path(tmp_path):
    app, http, server = bridge(tmp_path / 'data')
    data = preview(server, file_path=manuscript(tmp_path))
    assert set(data) == {'import_id', 'fingerprint', 'file_name', 'title_suggestion', 'chapter_source', 'scenes', 'parts', 'front_matter',
                         'warnings', 'tracked_changes', 'edition'}
    assert data['file_name'] == 'book.md' and {k: data['edition'][k] for k in ('parts_allowed', 'series_allowed')} == {'parts_allowed': True, 'series_allowed': True}
    assert [scene['title'] for scene in data['scenes']] == ['Глава перша', 'Глава друга']
    assert set(data['scenes'][0]) == {'start', 'end', 'title', 'words', 'part_index', 'proposed', 'warnings'}
    assert app.state.repo.list_stories() == []


def test_import_manuscript_preview_from_base64(tmp_path):
    app, http, server = bridge(tmp_path / 'data')
    content = base64.b64encode(BOOK.encode('utf-8')).decode()
    data = preview(server, file_name='rukopys.md', content_base64=content, language='en')
    assert data['file_name'] == 'rukopys.md' and len(data['scenes']) == 2
    again = preview(server, import_id=data['import_id'], chapter_markers=['Розділ'])
    assert again['import_id'] == data['import_id'] and again['fingerprint'] != data['fingerprint']


def test_import_manuscript_confirm_creates_book_with_proposed_scenes(tmp_path):
    app, http, server = bridge(tmp_path / 'data')
    data = preview(server, file_path=manuscript(tmp_path))
    created = ok(call(server, 'import_manuscript', {'confirm': True, 'import_id': data['import_id'], 'fingerprint': data['fingerprint'],
                                                     'title': 'Моя книга',
                                                     'content_rating': {'sexual': 0, 'violence': 1, 'themes': 0}}))
    assert len(created['scene_ids']) == 2 and 'rebuild_memory' in created['next_steps']
    assert created['next_steps'].count(created['story_id']) == 1
    repo = app.state.repo
    assert repo.get_story(created['story_id']).title == 'Моя книга'
    assert [scene.title for scene in repo.list_scenes(created['story_id'])] == ['Глава перша', 'Глава друга']
    # The import is spent: a second confirm of the same preview is refused with the hint to preview again.
    again = call(server, 'import_manuscript', {'confirm': True, 'import_id': data['import_id'], 'fingerprint': data['fingerprint'], 'title': 'Ще'})
    assert again.is_error and 'ще раз' in text(again)


def test_import_manuscript_custom_boundaries(tmp_path):
    app, http, server = bridge(tmp_path / 'data')
    data = preview(server, file_path=manuscript(tmp_path))
    first = data['scenes'][0]['start']
    created = ok(call(server, 'import_manuscript', {
        'confirm': True, 'import_id': data['import_id'], 'fingerprint': data['fingerprint'], 'title': 'Одна сцена',
        'scenes': [{'start': first, 'title': 'Усе разом'}]}))
    assert len(created['scene_ids']) == 1
    assert [scene.title for scene in app.state.repo.list_scenes(created['story_id'])] == ['Усе разом']


def test_import_manuscript_confirm_needs_the_previewed_values(tmp_path):
    app, http, server = bridge(tmp_path / 'data')
    result = call(server, 'import_manuscript', {'confirm': True, 'import_id': 'a' * 32})
    assert result.is_error and 'fingerprint' in text(result)
    stale = call(server, 'import_manuscript', {'confirm': True, 'import_id': 'a' * 32, 'fingerprint': 'x', 'title': 'T'})
    assert stale.is_error and 'без confirm' in text(stale)
    assert app.state.repo.list_stories() == []


def _directory(tmp_path):
    folder = tmp_path / 'files' / 'folder.md'
    folder.mkdir(parents=True)
    return {'file_path': str(folder)}


def _symlink(tmp_path):
    target = manuscript(tmp_path)
    link = tmp_path / 'files' / 'link.md'
    try:
        os.symlink(target, link)
    except (OSError, NotImplementedError):
        pytest.skip('symbolic links are not available')
    return {'file_path': str(link)}


def _extension(tmp_path):
    return {'file_path': manuscript(tmp_path, 'book.pdf')}


def _huge(tmp_path):
    path = tmp_path / 'files' / 'huge.txt'
    path.parent.mkdir(exist_ok=True)
    with open(path, 'wb') as handle:
        handle.truncate(20 * 1024 * 1024 + 1)  # a sparse file: nothing near 20 MiB is held in memory
    return {'file_path': str(path)}


def _missing(tmp_path):
    return {'file_path': str(tmp_path / 'files' / 'none.md')}


def _both(tmp_path):
    return {'file_path': manuscript(tmp_path), 'content_base64': base64.b64encode(b'x').decode(), 'file_name': 'a.md'}


def _base64_extension(tmp_path):
    return {'file_name': 'a.exe', 'content_base64': base64.b64encode(b'x').decode()}


@pytest.mark.parametrize('make, expected', [(_directory, 'звичайним файлом'), (_symlink, 'посиланням'), (_extension, '.docx, .md або .txt'),
                                            (_huge, '20 MiB'), (_missing, 'не знайдено'), (_both, 'не обидва'),
                                            (_base64_extension, '.docx, .md або .txt')])
def test_import_manuscript_rejects_directory_symlink_extension_and_size(tmp_path, monkeypatch, make, expected):
    opened = []
    real_open = open
    monkeypatch.setattr(bridge_module, 'open', lambda *a, **k: opened.append(a) or real_open(*a, **k), raising=False)
    app, http, server = bridge(tmp_path / 'data')
    result = call(server, 'import_manuscript', make(tmp_path))
    assert result.is_error and expected in text(result)
    assert opened == []  # refused before the file was read
    assert not (tmp_path / 'data' / 'manuscript-import').exists() or not list((tmp_path / 'data' / 'manuscript-import').iterdir())


def test_import_manuscript_rejects_base64_over_2_mib(tmp_path):
    app, http, server = bridge(tmp_path / 'data')
    content = base64.b64encode(b'a' * (2 * 1024 * 1024)).decode()  # about 2.67 MiB of base64
    result = call(server, 'import_manuscript', {'file_name': 'big.txt', 'content_base64': content})
    assert result.is_error and '2 MiB' in text(result)


def obscura_book(tmp_path, texts, mode='obscura', names=()):
    repo, story, scenes = written_book(tmp_path, texts)
    if names:
        story = with_cards(repo, story, *names)
    app, http, server = bridge(tmp_path)
    if mode != story.writing_mode:
        author_mode(app, story, mode)
    return app, http, server, story, scenes


def test_rebuild_memory_preview_has_cost_and_fingerprint(tmp_path):
    repo, story, scenes = written_book(tmp_path, ['Перша.', 'Друга.', 'Третя.'])
    app, http, server = bridge(tmp_path)
    author_mode(app, story, 'obscura')
    data = ok(call(server, 'start_run', {'story_id': story.id, 'action': 'rebuild_memory'}))
    assert data['started'] is False
    shown = data['preview']
    assert shown['ready'] is True, shown['reason']
    # three memory calls and up to one automatic retry of each, in the plan and in its price
    assert shown['scene_id'] == scenes[0].id and shown['scenes_count'] == 3 and shown['calls'] == 6
    assert shown['cost']['calls'] == 6 and isinstance(shown['unfit_scenes'], list) and len(shown['plan_fingerprint']) == 64
    assert {'series_refresh', 'cast', 'budget'} <= set(shown)
    assert app.state.coordinator.list_runs() == []


def test_rebuild_memory_confirm_requires_fingerprint(tmp_path):
    app, http, server, story, scenes = obscura_book(tmp_path, ['Перша.', 'Друга.'])
    refused = call(server, 'start_run', {'story_id': story.id, 'action': 'rebuild_memory', 'confirm': True})
    assert refused.is_error and MEMORY_FINGERPRINT in text(refused)
    stale = call(server, 'start_run', {'story_id': story.id, 'action': 'rebuild_memory', 'confirm': True, 'plan_fingerprint': 'a' * 64})
    assert stale.is_error and MEMORY_PLAN_STALE in text(stale)
    assert app.state.coordinator.list_runs() == []


def test_rebuild_memory_confirm_starts_run(tmp_path):
    app, http, server, story, scenes = obscura_book(tmp_path, ['Оля побачила Марка.', 'Тиша.'], names=('Марко', 'Оля'))
    assert app.state.repo.get_scene(scenes[0].id).character_ids == []
    shown = ok(call(server, 'start_run', {'story_id': story.id, 'action': 'rebuild_memory'}))['preview']
    assert shown['cast']['scenes_to_fill'] == 1
    data = ok(call(server, 'start_run', {'story_id': story.id, 'action': 'rebuild_memory', 'confirm': True,
                                         'plan_fingerprint': shown['plan_fingerprint'], 'budget_limit_usd': '0.50'}))
    assert data['started'] is True and data['state'] == 'queued'
    run = app.state.coordinator.get_run(data['run_id'])
    assert run.origin == 'mcp' and run.request.mode == 'rebuild_memory' and run.request.scene_id == scenes[0].id
    assert run.request.memory_plan_fingerprint == shown['plan_fingerprint'] and run.request.budget_limit_usd == '0.50'
    assert app.state.repo.get_scene(scenes[0].id).character_ids  # the cast was filled in before the run
    assert ok(call(server, 'get_run', {'run_id': run.id}))['action'] == 'rebuild_memory'


def test_rebuild_memory_stale_fingerprint_changes_nothing(tmp_path):
    app, http, server, story, scenes = obscura_book(tmp_path, ['Оля побачила Марка.', 'Тиша.'], names=('Марко', 'Оля'))
    shown = ok(call(server, 'start_run', {'story_id': story.id, 'action': 'rebuild_memory'}))['preview']
    stale = 'b' * 64 if shown['plan_fingerprint'][0] != 'b' else 'c' * 64
    refused = call(server, 'start_run', {'story_id': story.id, 'action': 'rebuild_memory', 'confirm': True, 'plan_fingerprint': stale})
    assert refused.is_error and MEMORY_PLAN_STALE in text(refused)
    assert app.state.repo.get_scene(scenes[0].id).character_ids == [] and app.state.coordinator.list_runs() == []


def test_rebuild_memory_in_a_chat_story_names_the_chat_path(tmp_path):
    app, http, server, story, scenes = obscura_book(tmp_path, ['Перша.'], mode='chat')
    refused = call(server, 'start_run', {'story_id': story.id, 'action': 'rebuild_memory'})
    assert refused.is_error and MEMORY_CHAT_PATH in text(refused) and 'get_stage_task' in text(refused)


def test_rebuild_memory_with_nothing_to_build(tmp_path):
    repo, story, scenes = written_book(tmp_path, ['Перша.'])
    give_memory(repo, story, scenes[0])
    app, http, server = bridge(tmp_path)
    author_mode(app, story, 'obscura')
    refused = call(server, 'start_run', {'story_id': story.id, 'action': 'rebuild_memory'})
    assert refused.is_error and 'будувати нічого' in text(refused)


def test_tools_list_includes_import_manuscript(tmp_path):
    app, http, server = bridge(tmp_path)

    async def run():
        async with Client(server) as client:
            return {tool.name: tool for tool in (await client.list_tools()).tools}
    tools = anyio.run(run)
    assert 'import_manuscript' in TOOLS and 'import_manuscript' in tools
    assert {'file_path', 'content_base64', 'confirm', 'fingerprint', 'scenes'} <= set(tools['import_manuscript'].input_schema['properties'])


# --- fix round 1: language, file-check branches, restart, stale mapping ---

def test_confirm_uses_the_language_of_the_preview(tmp_path):
    app, http, server = bridge(tmp_path / 'data')
    data = preview(server, file_path=manuscript(tmp_path), language='en')
    created = ok(call(server, 'import_manuscript', {'confirm': True, 'import_id': data['import_id'], 'fingerprint': data['fingerprint'],
                                                     'title': 'English book'}))
    assert app.state.repo.get_story(created['story_id']).language == 'en'


def test_confirm_refuses_another_language_than_the_preview(tmp_path):
    app, http, server = bridge(tmp_path / 'data')
    data = preview(server, file_path=manuscript(tmp_path), language='en')
    refused = call(server, 'import_manuscript', {'confirm': True, 'import_id': data['import_id'], 'fingerprint': data['fingerprint'],
                                                  'title': 'T', 'language': 'uk'})
    assert refused.is_error and 'мови перегляду' in text(refused) and app.state.repo.list_stories() == []


def fake_lstat(monkeypatch, target, mode, tag=0):
    real = os.lstat

    def lstat(path, *a, **k):
        info = real(path, *a, **k)
        if str(path) != target:
            return info
        return type('Info', (), {'st_mode': mode, 'st_size': info.st_size, 'st_ino': info.st_ino, 'st_dev': info.st_dev,
                                 'st_file_attributes': 0x400 if tag else 0, 'st_reparse_tag': tag})()
    monkeypatch.setattr(bridge_module.os, 'lstat', lstat)


def test_symlink_and_mount_point_are_refused_without_privileges(tmp_path, monkeypatch):
    import stat as st
    app, http, server = bridge(tmp_path / 'data')
    path = manuscript(tmp_path)
    for mode, tag in ((st.S_IFLNK | 0o777, 0), (st.S_IFREG | 0o644, 0xA000000C), (st.S_IFREG | 0o644, 0xA0000003)):
        fake_lstat(monkeypatch, path, mode, tag)
        result = call(server, 'import_manuscript', {'file_path': path})
        assert result.is_error and 'посиланням' in text(result), (mode, tag)


def test_cloud_placeholder_reparse_tag_is_accepted(tmp_path, monkeypatch):
    import stat as st
    app, http, server = bridge(tmp_path / 'data')
    path = manuscript(tmp_path)
    fake_lstat(monkeypatch, path, st.S_IFREG | 0o644, 0x9000001A)  # OneDrive Files On-Demand
    assert len(preview(server, file_path=path)['scenes']) == 2


def test_short_and_long_paths_are_both_accepted(tmp_path):
    import ctypes
    if os.name != 'nt':
        pytest.skip('8.3 names exist on Windows only')
    folder = tmp_path / 'Long Folder Name For Short Path'
    folder.mkdir()
    long_path = folder / 'book.md'
    long_path.write_text(BOOK, encoding='utf-8')
    buffer = ctypes.create_unicode_buffer(1024)
    if not ctypes.windll.kernel32.GetShortPathNameW(str(long_path), buffer, 1024) or buffer.value.lower() == str(long_path).lower():
        pytest.skip('8.3 names are disabled on this volume')
    app, http, server = bridge(tmp_path / 'data')
    assert len(preview(server, file_path=str(long_path))['scenes']) == 2
    assert len(preview(server, file_path=buffer.value)['scenes']) == 2


def test_network_paths_are_refused(tmp_path):
    app, http, server = bridge(tmp_path / 'data')
    for path in ('\\\\server\\share\\book.md', '//server/share/book.md'):
        result = call(server, 'import_manuscript', {'file_path': path})
        assert result.is_error and 'локальному диску' in text(result)


def test_file_swapped_between_check_and_read_is_refused(tmp_path, monkeypatch):
    app, http, server = bridge(tmp_path / 'data')
    path = manuscript(tmp_path)
    real = os.fstat

    def fstat(fd):
        info = real(fd)
        return type('Info', (), {'st_mode': info.st_mode, 'st_ino': info.st_ino + 1, 'st_dev': info.st_dev})()
    monkeypatch.setattr(bridge_module.os, 'fstat', fstat)
    result = call(server, 'import_manuscript', {'file_path': path})
    assert result.is_error and 'змінився' in text(result)


def test_confirm_without_scenes_after_a_re_preview_refuses_the_old_fingerprint(tmp_path):
    app, http, server = bridge(tmp_path / 'data')
    first = preview(server, file_path=manuscript(tmp_path))
    second = preview(server, import_id=first['import_id'], chapter_markers=['Розділ'])
    assert second['fingerprint'] != first['fingerprint']
    refused = call(server, 'import_manuscript', {'confirm': True, 'import_id': first['import_id'], 'fingerprint': first['fingerprint'],
                                                  'title': 'T'})
    assert refused.is_error and 'без confirm' in text(refused) and app.state.repo.list_stories() == []


def test_confirm_without_scenes_after_a_bridge_restart_is_refused(tmp_path):
    app, http, server = bridge(tmp_path / 'data')
    data = preview(server, file_path=manuscript(tmp_path))
    restarted = build_server(http)
    refused = call(restarted, 'import_manuscript', {'confirm': True, 'import_id': data['import_id'], 'fingerprint': data['fingerprint'],
                                                    'title': 'T'})
    assert refused.is_error and 'без confirm' in text(refused) and app.state.repo.list_stories() == []


def test_rebuild_memory_with_an_explicit_scene_id(tmp_path):
    app, http, server, story, scenes = obscura_book(tmp_path, ['Перша.', 'Друга.', 'Третя.'])
    shown = ok(call(server, 'start_run', {'story_id': story.id, 'action': 'rebuild_memory', 'scene_id': scenes[0].id}))['preview']
    assert shown['scene_id'] == scenes[0].id and shown['calls'] == 6  # three memory calls and a retry of each
    other = ok(call(server, 'start_run', {'story_id': story.id, 'action': 'rebuild_memory', 'scene_id': scenes[2].id}))['preview']
    assert other['scene_id'] == scenes[2].id and other['calls'] == 2 and other['scenes_count'] is None


def test_enqueue_conflict_asks_for_a_new_preview(tmp_path, monkeypatch):
    from storygen.domain import RevisionConflict
    from storygen.generation.memory_build import MEMORY_PLAN_CHANGED
    app, http, server, story, scenes = obscura_book(tmp_path, ['Перша.', 'Друга.'])
    shown = ok(call(server, 'start_run', {'story_id': story.id, 'action': 'rebuild_memory'}))['preview']

    def refuse(*args, **kwargs):
        raise RevisionConflict(MEMORY_PLAN_CHANGED)
    monkeypatch.setattr(app.state.coordinator, 'enqueue', refuse)
    result = call(server, 'start_run', {'story_id': story.id, 'action': 'rebuild_memory', 'confirm': True,
                                        'plan_fingerprint': shown['plan_fingerprint']})
    assert result.is_error and MEMORY_PLAN_STALE in text(result)


# --- final fix wave: duplicate build, front matter, series hint, re-preview language, previews lock ---

def test_two_confirms_of_one_preview_start_one_build(tmp_path):
    # Review I-1: a chat that retries start_run(confirm=True) does not pay twice; the refusal reaches the chat as is.
    from storygen.generation.memory_build import MEMORY_BUILD_RUNNING
    app, http, server, story, scenes = obscura_book(tmp_path, ['Перша.', 'Друга.'])
    shown = ok(call(server, 'start_run', {'story_id': story.id, 'action': 'rebuild_memory'}))['preview']
    confirm = {'story_id': story.id, 'action': 'rebuild_memory', 'confirm': True, 'plan_fingerprint': shown['plan_fingerprint']}
    assert ok(call(server, 'start_run', confirm))['started'] is True
    again = call(server, 'start_run', confirm)
    assert again.is_error and MEMORY_BUILD_RUNNING in text(again) and '409' in text(again)
    assert MEMORY_PLAN_STALE not in text(again)
    assert len(app.state.coordinator.list_runs()) == 1


def test_preview_returns_front_matter(tmp_path):
    # Review M-6: confirm accepts include_front_matter, so the preview says which paragraphs are front matter.
    content = '\n\n'.join(['# Книга', 'Присвята мамі.', '## Глава перша', 'Текст першої глави. ' * 5, '## Глава друга',
                            'Текст другої глави. ' * 5])
    app, http, server = bridge(tmp_path / 'data')
    data = preview(server, file_path=manuscript(tmp_path, content=content))
    assert data['front_matter'] and all(isinstance(index, int) for index in data['front_matter'])
    plain = preview(server, file_path=manuscript(tmp_path, name='plain.md'))
    assert plain['front_matter'] == []


def test_confirm_with_front_matter_and_the_proposed_boundaries(tmp_path):
    # Cross-review P2: confirm without `scenes` and include_front_matter=true moves the first proposed boundary to the start
    # of the front matter, as the browser does, so the dedication opens the first scene instead of a FIRST_SCENE refusal.
    content = '\n\n'.join(['# Книга', 'Присвята мамі.', '## Глава перша', 'Текст першої глави. ' * 5, '## Глава друга',
                            'Текст другої глави. ' * 5])
    app, http, server = bridge(tmp_path / 'data')
    data = preview(server, file_path=manuscript(tmp_path, content=content))
    assert data['front_matter'] and data['front_matter'][0] < data['scenes'][0]['start']
    created = ok(call(server, 'import_manuscript', {'confirm': True, 'import_id': data['import_id'],
                                                     'fingerprint': data['fingerprint'], 'title': 'Книга',
                                                     'include_front_matter': True}))
    repo = app.state.repo
    first = repo.get_scene(created['scene_ids'][0])
    assert repo.get_version(first.heads['prose']) and 'Присвята мамі.' in repo.read_text(first.heads['prose'])
    assert len(created['scene_ids']) == len(data['scenes'])


def test_series_refresh_carries_the_author_hint(tmp_path, monkeypatch):
    # Review M-6: the refresh from the previous book is the author's action in Obscura; the preview says so.
    from storygen.generation import memory_build
    from storygen.mcp.bridge import MEMORY_SERIES_HINT
    app, http, server, story, scenes = obscura_book(tmp_path, ['Перша.'])
    assert 'series_refresh_hint' not in ok(call(server, 'start_run', {'story_id': story.id, 'action': 'rebuild_memory'}))['preview']
    monkeypatch.setattr(memory_build, 'series_refresh', lambda *_: True)
    shown = ok(call(server, 'start_run', {'story_id': story.id, 'action': 'rebuild_memory'}))['preview']
    assert shown['series_refresh'] is True and shown['series_refresh_hint'] == MEMORY_SERIES_HINT
    assert 'Оновити з попередньої книги' in MEMORY_SERIES_HINT


def test_re_preview_by_import_id_keeps_the_language(tmp_path):
    # Review M-7: a re-preview by import_id without language keeps the language of the preview the author was shown.
    app, http, server = bridge(tmp_path / 'data')
    sent = []
    real = http.request

    def spy(method, url, *args, **kwargs):
        if url.endswith('/api/manuscript-import/preview'):
            sent.append(dict((name, value[1]) for name, value in kwargs.get('files') or [] if name == 'language'))
        return real(method, url, *args, **kwargs)
    http.request = spy
    data = preview(server, file_path=manuscript(tmp_path), language='en')
    again = preview(server, import_id=data['import_id'], chapter_markers=['Розділ'])
    assert [entry['language'] for entry in sent] == ['en', 'en']
    created = ok(call(server, 'import_manuscript', {'confirm': True, 'import_id': again['import_id'],
                                                     'fingerprint': again['fingerprint'], 'title': 'English book'}))
    assert app.state.repo.get_story(created['story_id']).language == 'en'


def test_previews_are_changed_under_a_lock(tmp_path, monkeypatch):
    # Review M-11, cross-review P3: tools may run concurrently; every read and change of the kept previews happens while the
    # bridge's lock is held — the store itself checks it on each access, not a count of lock blocks.
    import threading
    real_lock = threading.Lock
    locks = []

    class Recording:
        def __init__(self):
            self.lock, self.held = real_lock(), False
            locks.append(self)

        def __enter__(self):
            self.lock.acquire()
            self.held = True
            return self

        def __exit__(self, *exc):
            self.held = False
            self.lock.release()

    accesses = []

    class Guarded(dict):
        def _check(self, name):
            assert locks and all(lock.held for lock in locks), f'previews.{name} outside the lock'
            accesses.append(name)

        def __setitem__(self, key, value):
            self._check('__setitem__')
            super().__setitem__(key, value)

        def __delitem__(self, key):
            self._check('__delitem__')
            super().__delitem__(key)

        def pop(self, *args):
            self._check('pop')
            return super().pop(*args)

        def get(self, *args):
            self._check('get')
            return super().get(*args)

        def __getitem__(self, key):
            self._check('__getitem__')
            return super().__getitem__(key)

        def __iter__(self):
            self._check('__iter__')
            return super().__iter__()

        def __len__(self):
            self._check('__len__')
            return super().__len__()
    from types import SimpleNamespace
    monkeypatch.setattr(bridge_module, 'threading', SimpleNamespace(Lock=Recording))
    monkeypatch.setattr(bridge_module, 'PREVIEW_STORE', Guarded)
    monkeypatch.setattr(bridge_module, 'MANUSCRIPT_CACHE', 1)
    app, http, server = bridge(tmp_path / 'data')
    first = preview(server, file_path=manuscript(tmp_path))
    data = preview(server, file_path=manuscript(tmp_path, name='second.md'))  # evicts the first preview from the cache
    again = preview(server, import_id=data['import_id'], chapter_markers=['Розділ'])
    ok(call(server, 'import_manuscript', {'confirm': True, 'import_id': again['import_id'],
                                          'fingerprint': again['fingerprint'], 'title': 'Книга'}))
    assert first['import_id'] != data['import_id']
    assert {'__setitem__', 'pop', 'get', '__len__', '__iter__'} <= set(accesses)
