"""FACT-CHECK-S11: the confidence threshold in the story settings."""
import pytest
from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.domain import StoryCreate
from storygen.web.app import create_app
from tests.web.test_fact_run_ui import run_node


@pytest.mark.req('FACT-CHECK')
def test_slider_saves_with_cas_and_starts_nothing():
    run_node('fact_threshold.mjs')


@pytest.mark.req('FACT-CHECK')
def test_settings_page_has_the_slider(tmp_path):
    app = create_app(AppSettings(data_dir=tmp_path))
    story = app.state.repo.create_story(StoryCreate(title='Маяк'))
    with TestClient(app, base_url='http://127.0.0.1:8765') as client:
        html = client.get(f'/stories/{story.id}/settings').text
        english = client.get(f'/stories/{story.id}/settings', cookies={'obscura_locale': 'en'}).text
    assert '<input id="fact-threshold" type="range" min="1" max="99"' in html
    for word in ('менше — менше пропусків, більше — менше тривог', 'Зміна порога не викликає моделі.', 'installFactThreshold'):
        assert word in html, word
    assert 'lower — fewer misses, higher — fewer alarms' in english and 'Changing the threshold calls no model.' in english
