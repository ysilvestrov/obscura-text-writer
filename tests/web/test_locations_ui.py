"""MEMORY-LOCATIONS-S07: panel rows (node), page wiring, both languages and translated server messages."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.web.app import create_app

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / 'src/storygen/web/static'


@pytest.mark.req('MEMORY-LOCATIONS')
def test_panel_rows():
    node = shutil.which('node')
    if not node:
        pytest.skip('Node потрібен для перевірки ES module')
    result = subprocess.run([node, str(ROOT / 'tests/web/js/locations.mjs'), str(ROOT)],
                            capture_output=True, encoding='utf-8', errors='replace', timeout=15)
    assert result.returncode == 0, result.stderr


@pytest.mark.req('MEMORY-LOCATIONS')
def test_locations_page_and_header_button(tmp_path):
    app = create_app(AppSettings(data_dir=tmp_path))
    with TestClient(app, base_url='http://127.0.0.1:8765') as client:
        story = client.post('/api/stories', json={'title': 'Пристань'}).json()
        page = client.get(f'/stories/{story["id"]}/locations').text
        assert 'id="locations-page"' in page and f'data-story-id="{story["id"]}"' in page
        assert 'id="locations-return"' in page and 'id="story-locations"' in page
        assert '/static/locations-panel.js' in page and '/static/editor.js' not in page
        workspace = client.get(f'/stories/{story["id"]}').text
        assert 'id="workspace-locations"' in workspace and f'/stories/{story["id"]}/locations' in workspace
        assert workspace.index('id="workspace-characters"') < workspace.index('id="workspace-locations"') < workspace.index('id="workspace-settings"')
        assert '/static/locations-panel.js' not in workspace
        assert 'data-section="locations"' not in workspace  # WORKSPACE-TOOLS: the side panel holds only scene sections
        assert client.get('/stories/missing/locations').status_code == 404


@pytest.mark.req('MEMORY-LOCATIONS')
def test_both_languages_have_the_texts():
    catalog = json.loads((STATIC / 'i18n.json').read_text(encoding='utf-8'))
    keys = {k for k in catalog['uk'] if k.startswith('locations.')} | {'memory.locations'}
    assert {'locations.nav', 'locations.memory_link', 'locations.page_empty'} <= keys
    assert keys <= set(catalog['en']) and len(keys) > 20


@pytest.mark.req('MEMORY-LOCATIONS')
def test_panel_lives_on_its_page():
    panel = (STATIC / 'locations-panel.js').read_text(encoding='utf-8')
    # LOCATION-ENTRIES: the description field and the place-detail block are gone; entries are saved through change().
    for gone in ("'./editor.js'", '#memory-view', 'scene-selected', 'story-refreshed', 'refresh(', 'memoryRows',
                 'memoryBlock', 'markDetail', 'location-details', '/details/', 'description'):
        assert gone not in panel, gone
    for here in ('#locations-page', 'dataset.storyId', 'beforeunload', 'returnLink', "'pageshow'", 'liveDrafts(',
                 'entriesBlock(', '/entries'):
        assert here in panel, here
    page = (ROOT / 'src/storygen/web/templates/story.html').read_text(encoding='utf-8')
    assert '/static/locations-link.js' in page


@pytest.mark.req('MEMORY-LOCATIONS')
def test_server_messages_match_the_catalog():
    from storygen.web.localization import translate
    source = (ROOT / 'src/storygen/storage/locations.py').read_text(encoding='utf-8')
    for key in ('locations.error.unknown', 'locations.error.self', 'locations.error.conflict', 'locations.error.unknown_scene',
                'locations.error.plan_place', 'locations.error.not_in_scene'):
        assert translate(key, 'uk') in source, key
    routes = (ROOT / 'src/storygen/web/routes_locations.py').read_text(encoding='utf-8')
    assert translate('locations.error.description_replaced', 'uk') in routes
    # MEMORY-LOCATIONS-S11: glue refusals.
    for key in ('locations.error.glue_slash', 'locations.error.glue_repeat', 'locations.error.glue_no_cut',
                'locations.error.glue_unknown'):
        assert translate(key, 'uk') in source, key
    assert translate('locations.error.glue_length', 'uk').replace('{p0}', '{GLUE_MIN}').replace('{p1}', '{GLUE_MAX}') in source
    assert translate('locations.error.glue_limit', 'uk').replace('{p0}', '{GLUE_LIMIT}') in source
    # LOCATION-ENTRIES: refusals of the entries API.
    for key in ('locations.error.entry_aspect', 'locations.error.entry_empty', 'locations.error.entry_line',
                'locations.error.entry_long', 'locations.error.entry_scene', 'locations.error.entry_missing',
                'locations.error.entry_merged'):
        assert translate(key, 'uk') in source, key
    for key in ('locations.error.conflict_missing', 'locations.error.conflict_no_file_scene',
                'locations.error.conflict_not_later', 'locations.error.conflict_no_scene'):
        assert translate(key, 'uk') in source, key
    assert translate('locations.error.entry_count', 'uk').replace('{p0}', '{ENTRIES_PER_CARD}') in source


@pytest.mark.req('LOCATION-ENTRIES')
def test_page_aspects_follow_the_core():
    # The page's aspect labels and order are copies of location_entries.ASPECTS / ASPECT_LABELS.
    from storygen.location_entries import ASPECTS, ASPECT_LABELS
    catalog = json.loads((STATIC / 'i18n.json').read_text(encoding='utf-8'))
    for language in ('uk', 'en'):
        assert {aspect: catalog[language]['locations.aspect.' + aspect] for aspect in ASPECTS} == ASPECT_LABELS[language]
    page = (STATIC / 'locations.js').read_text(encoding='utf-8')
    assert 'export const ASPECTS=[' + ','.join(f"'{aspect}'" for aspect in ASPECTS) + '];' in page


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_contradiction_block_has_its_texts_in_both_languages():
    catalog = json.loads((STATIC / 'i18n.json').read_text(encoding='utf-8'))
    acts = ('choose', 'merge', 'since', 'both', 'close', 'open', 'mark')
    keys = ['locations.clash.' + name for name in (*acts, *(name + '_done' for name in acts), 'title', 'choose_named', 'open_named',
                                                   'mark_named', 'mark_target', 'mark_do')]
    keys += ['locations.force.' + name for name in ('chosen', 'merged', 'held', 'none', 'until', 'between')]
    # Every kind of source the page names, with the forms of the author's and of a guessed one.
    keys += ['locations.source.' + name for name in ('prose', 'prose_book', 'plan', 'file', 'book', 'earlier_book', 'author_prose',
                                                    'author_plan', 'author_file', 'author_book', 'author_earlier_book', 'likely_file',
                                                    'likely_book', 'likely_earlier_book', 'author', 'import', 'gone', 'written', 'imported')]
    for language in ('uk', 'en'):
        assert [key for key in keys if not catalog[language].get(key)] == [], language
        assert [key for key in catalog[language] if key.startswith('locations.conflict.')] == ['locations.conflict.both_text']
    assert [catalog['uk']['locations.clash.' + name] for name in ('title', 'choose', 'merge', 'since', 'both', 'open', 'mark')] == [
        'Суперечність', 'Обрати', 'Злити відомості', 'Змінилося від сцени {p0}', 'Не суперечать', 'Змінити вибір', 'Суперечить іншій…']
    assert [catalog['uk']['locations.force.' + name] for name in ('chosen', 'merged')] == ['не діє: обрано іншу', 'не діє: злито']


@pytest.mark.req('LOCATION-ENTRIES')
def test_refusals_of_the_contradictions_api_match_the_catalog():
    from storygen.storage import location_contradictions
    from storygen.web.localization import translate
    source = Path(location_contradictions.__file__).read_text(encoding='utf-8')
    for key in ('not_now', 'two', 'aspect', 'trashed'):
        assert translate('locations.error.contradiction_' + key, 'uk') in source, key
    for key in ('entry_same_start', 'entry_repeat'):
        assert translate('locations.error.' + key, 'uk') in source, key
    assert translate('locations.error.contradiction_missing', 'uk') == location_contradictions.GONE
