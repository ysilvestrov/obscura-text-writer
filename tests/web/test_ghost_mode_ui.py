"""#55: the Ghost Mode session model (node ES module test)."""
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.domain import SceneCreate, StoryCreate
from storygen.web.app import create_app


def test_ghost_session_states_storage_and_stats():
    node = shutil.which('node')
    if not node:
        pytest.skip('Node потрібен для перевірки ES module')
    root = Path(__file__).resolve().parents[2]
    result = subprocess.run([node, str(root / 'tests/web/js/ghost_session.mjs')], capture_output=True, encoding='utf-8', errors='replace', timeout=15)
    assert result.returncode == 0, result.stderr


@pytest.mark.req('MCP-BRIDGE')
def test_ghost_link_parsing_and_refusals():
    node = shutil.which('node')
    if not node:
        pytest.skip('Node потрібен для перевірки ES module')
    root = Path(__file__).resolve().parents[2]
    result = subprocess.run([node, str(root / 'tests/web/js/ghost_link.mjs')], capture_output=True, encoding='utf-8', errors='replace', timeout=15)
    assert result.returncode == 0, result.stderr


@pytest.mark.req('GHOST-REWRITE')
def test_toolbar_entry_markup(tmp_path):
    """GHOST-REWRITE-S10: an icon right before «Взяти як прозу», off until the page knows the draft; no text on it."""
    client = TestClient(create_app(AppSettings(data_dir=tmp_path / 'data', env_file=tmp_path / 'absent.env')), base_url='http://127.0.0.1',
                        headers={'accept-language': 'uk'})
    repo = client.app.state.repo
    story = repo.create_story(StoryCreate(title='Маяк'))
    repo.create_scene(story.id, SceneCreate(title='Сцена', beats='План'))
    page = client.get(f'/stories/{story.id}').text
    assert ('<button id="workspace-ghost" type="button" class="secondary icon-button" hidden disabled '
            'aria-label="Ghost Mode: переписати по пам’яті" title="Ghost Mode: переписати по пам’яті">'
            '<span class="icon icon-ghost" aria-hidden="true"></span></button><button id="workspace-use-draft"') in page
