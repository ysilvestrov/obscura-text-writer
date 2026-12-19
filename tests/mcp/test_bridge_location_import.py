"""VALID-CARDS (import), spec 2026-12-19 §4: `import_plan_and_characters` with a locations file returns the dependent
scenes and marks them unchecked only on the author's answer given as `mark_unchecked`."""
import httpx
import pytest

pytest.importorskip('mcp')

from storygen.mcp.bridge import build_server  # noqa: E402

from tests.mcp.test_bridge import call, text  # noqa: E402
from tests.web.test_card_invalidation import material_status  # noqa: E402
from tests.web.test_location_entries_api import book  # noqa: E402

KITCHEN = '## Дім / Кухня\nПокриття підлоги: плитка\n'


def imported(tmp_path, **extra):
    client, repo, story, s1, _ = book(tmp_path)
    before = material_status(client, story.id, s1.id)['links']['brief']['status']
    result = call(build_server(client), 'import_plan_and_characters',
                  {'story_id': story.id, 'locations_markdown': KITCHEN, **extra})
    return client, story, s1, before, result


@pytest.mark.req('LOCATION-ENTRIES')
def test_yes_marks_the_dependent_scene_unchecked(tmp_path):
    client, story, s1, before, result = imported(tmp_path, mark_unchecked=True)
    data = result.structured_content
    assert (data['dependent_scenes'], data['marked'], 'message' in data) == ([{'id': s1.id, 'title': 'Ранок'}], 1, False)
    assert (before, material_status(client, story.id, s1.id)['links']['brief']['status']) == ('valid', 'unchecked')


@pytest.mark.req('LOCATION-ENTRIES')
def test_no_imports_and_marks_nothing(tmp_path):
    client, story, s1, before, result = imported(tmp_path, mark_unchecked=False)
    data = result.structured_content
    assert (data['dependent_scenes'], data['marked'], 'message' in data) == ([{'id': s1.id, 'title': 'Ранок'}], False, False)
    assert material_status(client, story.id, s1.id)['links']['brief']['status'] == 'valid'


@pytest.mark.req('LOCATION-ENTRIES')
def test_no_answer_imports_marks_nothing_and_says_so(tmp_path):
    client, story, s1, before, result = imported(tmp_path)
    data = result.structured_content
    assert (data['files'][0]['added_entries'], data['marked']) == (1, False)
    assert 'mark_unchecked' in data['message']
    assert material_status(client, story.id, s1.id)['links']['brief']['status'] == 'valid'


@pytest.mark.req('LOCATION-ENTRIES')
def test_an_import_without_dependents_has_no_dependent_scenes(tmp_path):
    client, repo, story, _, _ = book(tmp_path)
    data = call(build_server(client), 'import_plan_and_characters',
                {'story_id': story.id, 'locations_markdown': '## Сад\nМеблі: лавка\n', 'mark_unchecked': True}).structured_content
    assert sorted({'dependent_scenes', 'marked', 'message'} & set(data)) == []


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_non_bool_answer_is_refused_before_any_request():
    seen = []
    server = build_server(httpx.Client(base_url='http://127.0.0.1:8765', transport=httpx.MockTransport(
        lambda request: seen.append(request.url.path) or httpx.Response(200, json={}))))
    result = call(server, 'import_plan_and_characters', {'story_id': 'story1', 'locations_markdown': KITCHEN,
                                                         'mark_unchecked': 'так'})
    assert (result.is_error, seen) == (True, [])


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_failed_title_read_keeps_the_written_import():
    seen = []
    imported_file = {'status': 'imported', 'dependent_scene_ids': ['s1'], 'changed_locations': [{'id': 'l1', 'path': 'Дім'}]}

    def answer(request):
        seen.append((request.method, request.url.path))
        if request.method == 'GET':
            return httpx.Response(500, json={'detail': 'збій'})
        if request.url.path.endswith('/sources'):
            return httpx.Response(200, json={'files': [imported_file]})
        return httpx.Response(200, json={'scene_ids': ['s1']})
    server = build_server(httpx.Client(base_url='http://127.0.0.1:8765', transport=httpx.MockTransport(answer)))
    result = call(server, 'import_plan_and_characters', {'story_id': 'story1', 'locations_markdown': KITCHEN,
                                                         'mark_unchecked': True})
    data = result.structured_content
    assert not result.is_error, text(result)
    assert (data['files'], data['dependent_scenes'], data['titles_unavailable'], data['marked']) == (
        [imported_file], [{'id': 's1', 'title': ''}], True, 1)
    assert seen == [('POST', '/api/stories/story1/sources'), ('GET', '/api/stories/story1'),
                    ('POST', '/api/stories/story1/links/invalidate')]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_lost_connection_after_the_import_keeps_the_written_import():
    imported_file = {'status': 'imported', 'dependent_scene_ids': ['s1'], 'changed_locations': [{'id': 'l1', 'path': 'Дім'}]}

    def answer(request):
        if request.url.path.endswith('/sources'):
            return httpx.Response(200, json={'files': [imported_file]})
        raise httpx.ConnectError('з’єднання втрачено', request=request)
    server = build_server(httpx.Client(base_url='http://127.0.0.1:8765', transport=httpx.MockTransport(answer)))
    result = call(server, 'import_plan_and_characters', {'story_id': 'story1', 'locations_markdown': KITCHEN,
                                                         'mark_unchecked': True})
    data = result.structured_content
    assert not result.is_error, text(result)
    assert (data['files'], data['dependent_scenes'], data['titles_unavailable'], data['marked']) == (
        [imported_file], [{'id': 's1', 'title': ''}], True, False)
    assert data['message'].startswith('Файл імпортовано, але сцени не позначено')