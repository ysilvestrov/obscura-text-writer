"""FACT-CHECK-S09, MEMORY-FACTS-S09: the dialog that previews and starts the memory supplement and the fact check."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.domain import StoryCreate
from storygen.web.app import create_app
from storygen.web.localization import catalogs

ROOT = Path(__file__).resolve().parents[2]


def run_node(name):
    node = shutil.which('node')
    if not node:
        pytest.skip('Node потрібен для перевірки ES module')
    result = subprocess.run([node, str(ROOT / 'tests/web/js' / name), str(ROOT)], capture_output=True, encoding='utf-8',
                            errors='replace', timeout=30)
    assert result.returncode == 0, result.stderr


@pytest.mark.req('FACT-CHECK')
@pytest.mark.req('MEMORY-FACTS')
def test_dialog_previews_and_starts_both_modes():
    run_node('fact_run.mjs')


@pytest.mark.req('FACT-CHECK')
def test_story_page_has_the_items_and_the_dialog(tmp_path):
    app = create_app(AppSettings(data_dir=tmp_path))
    story = app.state.repo.create_story(StoryCreate(title='Маяк'))
    with TestClient(app, base_url='http://127.0.0.1:8765') as client:
        html = client.get(f'/stories/{story.id}').text
    menu = re.search(r'<nav id="story-menu".*?</nav>', html, re.S).group(0)
    for id in ('story-menu-memory-facts', 'story-menu-fact-check'):
        item = re.search(rf'<button[^>]*\bid="{id}"[^>]*>', menu).group(0)
        assert 'hidden' in item and 'aria-controls="fact-run-dialog"' in item
    start = html.index('<dialog id="fact-run-dialog"')
    dialog = html[start:html.index('</dialog>', start)]
    for id in ('title', 'scope', 'book', 'scene', 'scene-label', 'lines', 'skipped', 'skipped-list', 'reason', 'status', 'submit', 'cancel'):
        assert f'id="fact-run-{id}"' in dialog, id
    assert 'import {installFactRun} from "/static/fact-run.js"' in html
    for key in re.findall(r'data-i18n="([^"]+)"', dialog + menu):
        assert key in catalogs()['uk'] and key in catalogs()['en'], key


@pytest.mark.req('FACT-CHECK')
def test_setup_refusals_lead_to_the_role_settings():
    text = (ROOT / 'src/storygen/web/static/role-settings-link.js').read_text(encoding='utf-8')
    assert "'fact_check.server.no_memory_role':'memory'" in text and "'memory_facts.server.no_auditor':STAGE_ROLE.audit_prose" in text
