"""LIBRARY-PUBLISH: the «Бібліотека» block of the publication page; behaviour in tests/web/js/library.mjs."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.domain import StoryCreate
from storygen.library import client, connection, package, service
from storygen.web import routes_library
from storygen.web.localization import diagnostic
from storygen.web.app import create_app

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / 'src/storygen/web/static'


def run_scenario(name):
    node = shutil.which('node')
    if not node:
        pytest.skip('Node потрібен для перевірки ES module')
    result = subprocess.run([node, str(ROOT / 'tests/web/js/library.mjs'), str(ROOT), name], capture_output=True,
                            encoding='utf-8', errors='replace', timeout=30)
    assert result.returncode == 0, result.stderr


@pytest.mark.req('LIBRARY-PUBLISH')
def test_adult_book_needs_both_confirmations_before_publishing():
    run_scenario('adult_needs_both_confirmations')


@pytest.mark.req('LIBRARY-PUBLISH')
def test_book_for_everyone_has_no_confirmations():
    run_scenario('everyone_rating_has_no_confirmations')


@pytest.mark.req('LIBRARY-PUBLISH')
def test_sixteen_plus_book_needs_only_the_cover_confirmation():
    run_scenario('sixteen_needs_only_the_cover_confirmation')


@pytest.mark.req('LIBRARY-PUBLISH')
def test_library_error_is_shown_in_the_status_line_and_the_state_is_kept():
    run_scenario('library_error_is_shown_and_state_kept')


@pytest.mark.req('LIBRARY-PUBLISH')
def test_buttons_are_disabled_while_a_request_runs():
    run_scenario('buttons_are_disabled_while_a_request_runs')


@pytest.mark.req('LIBRARY-PUBLISH')
def test_issues_are_listed_and_block_publishing():
    run_scenario('issues_are_listed_and_block_publishing')


@pytest.mark.req('LIBRARY-PUBLISH')
def test_refusal_lists_the_server_issues():
    run_scenario('refusal_lists_the_server_issues')


@pytest.mark.req('LIBRARY-PUBLISH')
def test_refusal_reads_the_state_again_and_shows_checkboxes_for_a_raised_rating():
    run_scenario('rating_raised_elsewhere_shows_the_checkboxes')


@pytest.mark.req('LIBRARY-PUBLISH')
def test_reopened_block_shows_the_remembered_confirmations():
    run_scenario('reopened_block_shows_the_remembered_confirmations')


@pytest.mark.req('LIBRARY-PUBLISH')
def test_changed_card_clears_only_the_cover_confirmation():
    run_scenario('changed_card_clears_only_the_cover_confirmation')


@pytest.mark.req('LIBRARY-PUBLISH')
def test_reading_the_same_state_keeps_the_ticks_of_the_author():
    run_scenario('same_state_keeps_the_ticks_of_the_author')


@pytest.mark.req('LIBRARY-PUBLISH')
def test_unpublishing_keeps_the_ticks_of_the_open_page():
    run_scenario('unpublishing_keeps_the_ticks_of_the_open_page')


def test_provider_key_block_without_the_new_options_keeps_its_behaviour():
    run_scenario('provider_key_block_without_new_options')


@pytest.mark.req('LIBRARY-PUBLISH')
def test_unpublish_asks_first():
    run_scenario('unpublish_asks_first')


@pytest.mark.req('LIBRARY-PUBLISH')
def test_unpublish_without_a_token_names_the_reason_in_the_status_line():
    run_scenario('unpublish_without_a_token_names_the_reason')


@pytest.mark.req('LIBRARY-PUBLISH')
def test_book_the_export_cannot_capture_can_still_be_unpublished():
    run_scenario('book_the_export_cannot_capture_can_still_be_unpublished')


@pytest.mark.req('LIBRARY-PUBLISH')
def test_connection_address_and_token_block():
    run_scenario('connection_address_and_token')


SERVER_TEXTS = {
    'library_publish.server.rating_missing': (package.RATING_MISSING, 'Set the story’s age rating'),
    'library_publish.server.title_missing': (package.TITLE_MISSING, 'Set the title of the story'),
    'library_publish.server.title_too_long': (package.TITLE_TOO_LONG, 'The title is longer than 300 characters'),
    'library_publish.server.author_missing': (package.AUTHOR_MISSING, 'Add at least one author signature'),
    'library_publish.server.annotation_missing': (package.ANNOTATION_MISSING, 'Add a synopsis'),
    'library_publish.server.cover_missing': (package.COVER_MISSING, 'Add a cover'),
    'library_publish.server.annotation_too_long': (package.ANNOTATION_TOO_LONG, 'The synopsis is longer than 5000 characters'),
    'library_publish.server.language_invalid': (package.LANGUAGE_INVALID, 'The card language must be a tag such as uk or en-US'),
    'library_publish.server.ai_missing': (package.AI_MISSING, 'Set the AI involvement and save the card'),
    'library_publish.server.no_scenes': (package.NO_SCENES, 'The story has no scenes'),
    'library_publish.server.cover_confirmation': (package.COVER_CONFIRMATION, 'Confirm that the title, cover and synopsis have no age restrictions'),
    'library_publish.server.erotica_confirmation': (package.EROTICA_CONFIRMATION, 'Confirm that the story is not devoted to erotica'),
    'library_publish.server.token_missing': (package.TOKEN_MISSING, 'Set the publishing token'),
    'library_publish.server.no_prose': (package.no_prose('{p0}'), 'The scene «{p0}» has no prose yet'),
    'library_publish.server.unexpected': (client.UNEXPECTED, 'The library returned an unexpected answer'),
    'library_publish.server.unavailable': (client.UNAVAILABLE, 'The library is unreachable. Check your connection.'),
    'library_publish.server.bad_token': (client.BAD_TOKEN, 'The publishing token contains characters it may not hold. Copy it again.'),
    'library_publish.server.sha_mismatch': (service.SHA_MISMATCH, 'The library returned a different package fingerprint'),
    'library_publish.server.url_invalid': (connection._MESSAGE, 'The library address must be https://… without a path'),
    'library_publish.server.rejected': ('Бібліотека відхилила пакет: {p0}', 'The library refused the package: {p0}'),
    'library_publish.server.rejected_unknown': ('Бібліотека відхилила пакет: невідома помилка', 'The library refused the package: unknown error'),
    'library_publish.server.token_refused': ('Бібліотека не прийняла токен. Перевірте токен публікації.', 'The library did not accept the token. Check the publishing token.'),
    'library_publish.server.too_large': ('Твір завеликий для бібліотеки (понад 32 МБ).', 'The story is too large for the library (over 32 MB).'),
    'library_publish.server.mismatch': ('Файл пакета не збігся з маніфестом. Спробуйте ще раз.', 'A package file did not match the manifest. Try again.'),
    'library_publish.server.mismatch_field': ('Файл пакета не збігся з маніфестом ({p0}). Спробуйте ще раз.', 'A package file did not match the manifest ({p0}). Try again.'),
    'library_publish.server.rate_limited': ('Забагато запитів до бібліотеки. Спробуйте через {p0} с.', 'Too many requests to the library. Try again in {p0} s.'),
    'library_publish.server.rate_limited_later': ('Забагато запитів до бібліотеки. Спробуйте пізніше.', 'Too many requests to the library. Try again later.'),
    'library_publish.server.owner_only': (routes_library.LIBRARY_OWNER_ONLY, 'Only the author publishes to the library, in Obscura'),
    'library_publish.server.failed': ('Бібліотека відповіла помилкою ({p0}). Спробуйте пізніше.', 'The library answered with an error ({p0}). Try again later.'),
}


def catalog():
    return json.loads((STATIC / 'i18n.json').read_text(encoding='utf-8'))


@pytest.mark.req('LIBRARY-PUBLISH')
@pytest.mark.parametrize('key', sorted(SERVER_TEXTS))
def test_server_messages_are_translated_by_their_exact_ukrainian_text(key):
    texts = catalog()
    assert (texts['uk'][key], texts['en'][key]) == SERVER_TEXTS[key]


@pytest.mark.req('LIBRARY-PUBLISH')
def test_missing_rating_reads_the_same_in_english_for_the_library_and_the_welcome_wizard():
    # Both keys hold the same Ukrainian text, so the catalog translates it by one of them: their English must agree.
    texts = catalog()
    assert (texts['en']['onboarding.server.unrated'], texts['en']['library_publish.server.rating_missing'],
            diagnostic('Задайте віковий рейтинг твору', 'en')) == ('Set the story’s age rating',) * 3


@pytest.mark.req('LIBRARY-PUBLISH')
def test_block_keys_exist_in_both_languages():
    texts = catalog()
    script = (STATIC / 'library.js').read_text(encoding='utf-8')
    used = set(re.findall(r"'(library_publish\.[a-z_.]+)'", script)) | {'library_publish.title', 'library_publish.intro'}
    # Every block text the catalog has is used by the block or its template, and every used one is in both languages.
    for locale in ('uk', 'en'):
        assert {key for key in texts[locale] if key.startswith('library_publish.') and '.server.' not in key} == used
    assert 'innerHTML' not in script


@pytest.mark.req('LIBRARY-PUBLISH')
def test_publication_page_has_the_block_in_both_languages(tmp_path):
    app = create_app(AppSettings(data_dir=tmp_path))
    story = app.state.repo.create_story(StoryCreate(title='Маяк'))
    with TestClient(app, base_url='http://127.0.0.1:8765') as http:
        html = http.get(f'/stories/{story.id}/publication').text
        http.cookies.set('obscura_locale', 'en')
        english = http.get(f'/stories/{story.id}/publication').text
    assert '<section class="panel" id="publication-library" aria-labelledby="publication-library-title">' in html
    assert '<div id="publication-library-block"></div>' in html
    assert '<span data-i18n="library_publish.title">Бібліотека Obscura</span>' in html
    assert '<span data-i18n="library_publish.title">Obscura library</span>' in english
    assert "import {mountLibrary} from './library.js';" in (STATIC / 'publication.js').read_text(encoding='utf-8')
