"""ONBOARDING-WIZARD (spec 2026-12-05 §6 «Хто бачить»): the /welcome page, the library's way in and the menu link."""
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.domain import StoryCreate
from storygen.web.app import create_app
from tests.onboarding.helpers import dismiss_wizard
from tests.onboarding.test_route_apply import with_route

ROOT = Path(__file__).resolve().parents[2]
CATALOG = json.loads((ROOT / 'src/storygen/web/static/i18n.json').read_text(encoding='utf-8'))
SECTIONS = ('way', 'key', 'bundle', 'mode', 'manuscript', 'first', 'result')


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('OPENROUTER_API_KEY', 'sk-or-v1-synthetic')
    app = create_app(AppSettings(data_dir=tmp_path / 'data', env_file=tmp_path / 'absent.env'))
    return TestClient(app, base_url='http://127.0.0.1:8765')


def test_empty_library_redirects(client):
    answer = client.get('/', follow_redirects=False)
    assert answer.status_code == 303 and answer.headers['location'] == '/welcome'


def test_dismissed_no_redirect(client):
    dismiss_wizard(client.app.state.repo)
    page = client.get('/', follow_redirects=False)
    assert page.status_code == 200 and 'id="new-story"' in page.text and 'id="welcome-invite"' not in page.text


def test_invite_with_stories(client):
    client.app.state.repo.create_story(StoryCreate(title='Маяк'))
    page = client.get('/', follow_redirects=False)
    assert page.status_code == 200 and 'id="welcome-invite"' in page.text and 'href="/welcome"' in page.text
    record = client.get('/api/onboarding/state').json()['record']
    assert client.put('/api/onboarding/state', json={'expected_revision': record['revision'], 'dismissed': True}).status_code == 200
    assert 'id="welcome-invite"' not in client.get('/').text


def selected_mode(page):
    form = page[page.index('name="writing_mode"'):]
    return re.search(r'<option value="(\w+)" selected', form[:form.index('</select>')]).group(1)


def test_form_preselects_route_mode(client):
    repo = client.app.state.repo
    repo.create_story(StoryCreate(title='Маяк'))
    assert selected_mode(client.get('/').text) == 'obscura'
    with_route(client, mode='author')
    assert selected_mode(client.get('/').text) == 'author'


def test_menu_link(client):
    story = client.app.state.repo.create_story(StoryCreate(title='Маяк'))
    for path in ('/', f'/stories/{story.id}', f'/stories/{story.id}/settings'):
        page = client.get(path).text
        assert re.search(r'<a [^>]*class="[^"]*welcome-link[^"]*"[^>]*href="/welcome"|<a [^>]*href="/welcome"[^>]*class="[^"]*welcome-link', page), path


def test_welcome_markup(client):
    page = client.get('/welcome').text
    assert re.search(r'<main id="welcome" data-step="way"', page)
    for name in SECTIONS:
        assert f'id="welcome-{name}"' in page, name
    assert 'id="manuscript-import-dialog"' in page and 'id="manuscript-import-open"' in page
    keys = set(re.findall(r'data-i18n="([^"]+)"', page))
    assert keys, 'the page carries its strings as i18n keys'
    for language in ('uk', 'en'):
        assert keys <= set(CATALOG[language]), (language, sorted(keys - set(CATALOG[language])))


def test_welcome_reopens_at_facts(client):
    with_route(client)
    assert re.search(r'<main id="welcome" data-step="manuscript"', client.get('/welcome').text)


def test_wizard_dialog_is_flat(client):
    """ONBOARDING-WIZARD step 5: the wizard's import dialog has no series, trial or part markers, and explains the rating."""
    dialog = client.get('/welcome').text
    dialog = dialog[dialog.index('<dialog id="manuscript-import-dialog"'):]
    assert re.match(r'<dialog id="manuscript-import-dialog"[^>]*data-wizard="1"', dialog)
    for absent in ('manuscript-import-series-row', 'manuscript-import-trial-row', 'manuscript-import-part-markers-row'):
        assert f'id="{absent}"' not in dialog, absent
    for present in ('manuscript-import-rating-required', 'manuscript-import-parts-flat', 'welcome.manuscript.rating_intro'):
        assert present in dialog, present
    dismiss_wizard(client.app.state.repo)
    library = client.get('/').text
    assert 'data-wizard' not in library and 'manuscript-import-rating-required' not in library


def test_result_markup(client):
    """ONBOARDING-WIZARD-S10: step 7 has the lists, «Відкрити книгу» and the hidden rest button, with catalog keys."""
    page = client.get('/welcome').text
    section = re.search(r'<section id="welcome-result".*?</section>', page, re.S).group(0)
    for marker in ('id="welcome-result-cards"', 'id="welcome-result-memory"', 'id="welcome-result-open"', 'id="welcome-result-rest"'):
        assert marker in section, marker
    assert re.search(r'id="welcome-result-rest"[^>]*hidden', section)
    for key in ('welcome.result.characters', 'welcome.result.memory', 'welcome.result.open', 'welcome.result.rest', 'welcome.result.rest_note'):
        assert CATALOG['uk'].get(key) and CATALOG['en'].get(key), key


def test_polish_markup(client):
    """ONBOARDING-WIZARD-S13: numbered step buttons, the reason lines of steps 5 and 7, and their catalog keys."""
    page = client.get('/welcome').text
    for n, step in enumerate(('way', 'key', 'bundle', 'mode', 'manuscript', 'first', 'result'), start=1):
        assert re.search(rf'data-goto="{step}"><span class="welcome-step-number" aria-hidden="true">{n}\.</span>', page), step
    for marker in ('id="welcome-manuscript-blocked"', 'id="welcome-result-rest-reason"', 'id="welcome-result-rest-asks"'):
        assert re.search(marker + r'[^>]*hidden', page), marker
    for key in ('welcome.first.restart_about', 'welcome.first.restart', 'welcome.first.dangling', 'welcome.first.recheck', 'welcome.review.names',
                'welcome.review.name_update', 'welcome.result.rest_consent', 'welcome.result.rest_ages', 'welcome.cost.expected_small'):
        assert CATALOG['uk'].get(key) and CATALOG['en'].get(key), key
    assert '{p0}' in CATALOG['uk']['welcome.first.dangling'] and '${p0}' not in CATALOG['uk']['welcome.first.dangling']
