"""ONBOARDING-WIZARD-S15 (spec 2026-12-05 part 2 §4): «Open in Claude» prepares the work on the server and opens Claude
Desktop with a fixed request; without Claude the page gets the request to copy."""
from types import SimpleNamespace
from urllib.parse import unquote

import pytest

from storygen.application.chat_extract import read_session
from storygen.application.chat_memory import load_limit
from storygen.onboarding import claude_open
from storygen.web.bridge_marker import BRIDGE_HEADER
from tests.onboarding.helpers import imported_book
from tests.onboarding.test_route_apply import client  # noqa: F401 (fixture)
from tests.onboarding.test_wizard_claude import BOOK, claude_route

URL_LIMIT = 4000  # well under the ~14k characters Claude keeps; Cyrillic grows sixfold when percent-encoded


@pytest.fixture
def opened(monkeypatch):
    """The links the system was asked to open, with Claude Desktop registered."""
    links = []
    monkeypatch.setattr(claude_open, 'claude_registered', lambda: True)
    monkeypatch.setattr(claude_open, 'open_link', links.append)
    return links


def book(client, scenes=BOOK):
    claude_route(client)
    return imported_book(client.app.state.repo, scenes)


def post(client, story_id, action, **extra):
    return client.post('/api/onboarding/claude/open', json={'action': action, 'story_id': story_id, **extra})


@pytest.mark.req('ONBOARDING-WIZARD')
def test_open_extract_opens_or_continues(client, opened):
    story, scenes = book(client)
    first = post(client, story.id, 'extract')
    assert first.status_code == 200, first.text
    body = first.json()
    assert body['opened'] is True and body['session']['continued'] is False and opened == [body['url']]
    assert body['url'].startswith('claude://claude.ai/new?q=')
    text = unquote(body['url'].removeprefix('claude://claude.ai/new?q='))
    assert text == body['query'] and story.title in text and story.id in text and 'character_extract' in text
    session = read_session(client.app.state.repo, story.id)
    assert (session.from_scene_id, session.until_scene_id) == (scenes[0].id, scenes[1].id)
    again = post(client, story.id, 'extract').json()
    assert again['session']['continued'] is True and again['session']['session_id'] == body['session']['session_id']
    restarted = post(client, story.id, 'extract', restart=True).json()
    assert restarted['session']['continued'] is False and restarted['session']['session_id'] != body['session']['session_id']


@pytest.mark.req('ONBOARDING-WIZARD')
def test_open_memory_sets_limit_and_cast(client, opened):
    from tests.generation.test_memory_build import with_cards
    story, scenes = book(client)
    repo = client.app.state.repo
    with_cards(repo, story, 'Марко')
    body = post(client, story.id, 'memory').json()
    assert body['limit']['until_scene_id'] == scenes[1].id and 'memory' in body['query']
    assert repo.get_scene(scenes[0].id).character_ids == ['c0']
    rest = post(client, story.id, 'rest_memory').json()
    assert rest['limit']['until_scene_id'] is None and rest['limit']['revision'] == body['limit']['revision'] + 1


@pytest.mark.req('ONBOARDING-WIZARD')
def test_open_rest_extract_ranges(client, opened):
    story, scenes = book(client)
    assert post(client, story.id, 'rest_extract').status_code == 200
    session = read_session(client.app.state.repo, story.id)
    assert (session.from_scene_id, session.until_scene_id) == (scenes[2].id, scenes[2].id)
    single, _ = imported_book(client.app.state.repo, BOOK[:1], title='Одна сцена')
    for action in ('rest_extract', 'rest_memory'):
        refused = post(client, single.id, action)
        assert refused.status_code == 400 and claude_open.NO_REST in refused.text
    assert opened and all(single.id not in unquote(url) for url in opened)


@pytest.mark.req('ONBOARDING-WIZARD')
def test_claude_missing_is_409_with_query(client, monkeypatch):
    story, _ = book(client)
    links = []
    monkeypatch.setattr(claude_open, 'claude_registered', lambda: False)
    monkeypatch.setattr(claude_open, 'open_link', links.append)
    refused = post(client, story.id, 'extract')
    body = refused.json()
    assert refused.status_code == 409 and body['reason'] == 'claude_missing' and body['opened'] is False
    assert body['detail_original'] == claude_open.CLAUDE_MISSING and story.id in body['query'] and body['url']
    assert read_session(client.app.state.repo, story.id) is not None and links == []


@pytest.mark.req('ONBOARDING-WIZARD')
def test_failed_open_is_409_too(client, monkeypatch):
    story, _ = book(client)
    monkeypatch.setattr(claude_open, 'claude_registered', lambda: True)

    def broken(url):
        raise OSError('no association')
    monkeypatch.setattr(claude_open, 'open_link', broken)
    refused = post(client, story.id, 'memory')
    assert refused.status_code == 409 and refused.json()['reason'] == 'claude_missing'
    assert load_limit(client.app.state.repo, story.id).revision == 1


@pytest.mark.req('ONBOARDING-WIZARD')
def test_query_language_and_refusals(client, opened):
    story, _ = book(client)
    client.cookies.set('obscura_locale', 'en')
    english = post(client, story.id, 'extract').json()['query']
    client.cookies.clear()
    assert english == claude_open.query(story, 'extract', 'en') != claude_open.query(story, 'extract', 'uk')
    refused = client.post('/api/onboarding/claude/open', json={'action': 'memory', 'story_id': story.id},
                          headers={BRIDGE_HEADER: 'mcp'})
    assert refused.status_code == 403 and load_limit(client.app.state.repo, story.id).revision == 0
    assert post(client, story.id, 'everything').status_code == 422
    assert post(client, 'missing-story', 'extract').status_code == 404


@pytest.mark.req('ONBOARDING-WIZARD')
@pytest.mark.parametrize('locale', ['uk', 'en'])
@pytest.mark.parametrize('action', ['extract', 'memory', 'rest_extract', 'rest_memory'])
def test_query_template_contract(locale, action):
    story = SimpleNamespace(id='story-' + 'a' * 32, title='Довга назва книжки ' * 20)
    text = claude_open.query(story, action, locale)
    stage = 'character_extract' if action.endswith('extract') else 'memory'
    assert all(part in text for part in ('get_stage_task', 'save_stage_result', stage, story.id, 'accept_character_proposal'))
    assert story.title not in text and story.title[:claude_open.TITLE_LIMIT - 1] in text  # the title is capped
    assert len(claude_open.link(text)) <= URL_LIMIT


@pytest.mark.req('ONBOARDING-WIZARD')
def test_claude_registered_reads_the_protocol():
    assert claude_open.claude_registered(assoc=lambda scheme: 0, platform='linux') is False
    assert claude_open.claude_registered(assoc=lambda scheme: 0x80070483, platform='win32') is False
    assert claude_open.claude_registered(assoc=lambda scheme: 0 if scheme == 'claude' else 1, platform='win32') is True
