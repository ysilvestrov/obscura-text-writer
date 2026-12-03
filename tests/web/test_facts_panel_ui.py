"""FACT-CHECK-S10: the «Факти» panel, the overview of the book and «Показати в тексті»."""
import re

import pytest
from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.domain import StoryCreate
from storygen.web.app import create_app
from storygen.web.localization import catalogs
from tests.web.test_fact_run_ui import run_node


@pytest.mark.req('FACT-CHECK')
def test_panel_states_findings_and_decisions():
    run_node('facts_panel.mjs')


@pytest.mark.req('FACT-CHECK')
def test_quote_is_found_across_marks_and_paragraphs():
    run_node('text_editor_quote.mjs')


@pytest.mark.req('FACT-CHECK')
def test_story_page_has_the_panel(tmp_path):
    app = create_app(AppSettings(data_dir=tmp_path))
    story = app.state.repo.create_story(StoryCreate(title='Маяк'))
    with TestClient(app, base_url='http://127.0.0.1:8765') as client:
        html = client.get(f'/stories/{story.id}').text
    start = html.index('id="facts-section"')
    part = html[start:html.index('</aside>', start)]
    assert 'data-section="facts"' in html[start - 80:start + 60]
    for id in ('facts-panel', 'facts-overview', 'facts-overview-list'):
        assert f'id="{id}"' in part
    assert 'installFactsPanel' in html
    for key in re.findall(r'data-i18n="([^"]+)"', part):
        assert key in catalogs()['uk'] and key in catalogs()['en'], key
