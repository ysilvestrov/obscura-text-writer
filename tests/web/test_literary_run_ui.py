"""LITERARY-EDITOR: the dialog that previews and starts the review of the open scene, and its summary in the run row."""
import re

import pytest
from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.authoring.literary_notes import Unplaced
from storygen.domain import StoryCreate
from storygen.generation.context import ContextOverflow
from storygen.generation import literary_material, literary_output, literary_plan, literary_review, literary_settings
from storygen.providers.models import LITERARY_READING_ONLY
from storygen.run_models import LITERARY_ONLY, LITERARY_OPTIONS, LITERARY_PLAN_REQUIRED
from storygen.web.app import create_app
from storygen.web.localization import catalogs, diagnostic
from tests.web.test_fact_run_ui import run_node

TOO_LARGE = f'{ContextOverflow(9000, 8000, 700, max_input_chars=600)} {literary_plan.BOOK_ADVICE}'
SERVER_TEXTS = sorted({
    literary_plan.PLAN_CHANGED, literary_plan.RUNNING, literary_plan.DONE, literary_plan.SCENE_CHANGED, literary_plan.BIBLE, literary_plan.MODEL_CHANGED, literary_plan.SERIES_CHANGED, literary_plan.NOTHING,
    literary_review.CHANGED, literary_material.OUTLINE, literary_material.NO_TEXT, literary_material.PENDING, literary_material.UNREADABLE, literary_settings.NO_ROLE,
    LITERARY_ONLY, LITERARY_OPTIONS, LITERARY_PLAN_REQUIRED, LITERARY_READING_ONLY, TOO_LARGE, 'Літературне редагування не завершено', literary_output.REASONING_LIMIT, *literary_output.FAILURE_MESSAGES.values()})


@pytest.mark.req('LITERARY-EDITOR')
def test_the_dialog_and_the_summary():
    run_node('literary_run.mjs')


@pytest.mark.req('LITERARY-EDITOR')
def test_story_page_has_the_item_and_the_dialog(tmp_path):
    app = create_app(AppSettings(data_dir=tmp_path))
    story = app.state.repo.create_story(StoryCreate(title='Маяк'))
    with TestClient(app, base_url='http://127.0.0.1:8765') as client:
        html = client.get(f'/stories/{story.id}').text
    menu = re.search(r'<nav id="story-menu".*?</nav>', html, re.S).group(0)
    item = re.search(r'<button[^>]*\bid="story-menu-literary"[^>]*>', menu).group(0)
    assert ' hidden ' in item and 'aria-controls="literary-run-dialog"' in item
    book = re.search(r'<button[^>]*\bid="story-menu-literary-book"[^>]*>', menu).group(0)
    assert ' hidden ' in book and 'aria-controls="literary-run-dialog"' in book
    start = html.index('<dialog id="literary-run-dialog"')
    dialog = html[start:html.index('</dialog>', start)]
    ids = re.findall(r'id="literary-run-([a-z-]+)"', dialog)
    assert sorted(ids) == sorted(['dialog', 'title', 'intro', 'scene', 'scope', 'model', 'repeats', 'reading', 'scenes', 'book', 'overview-label', 'overview', 'source', 'draft', 'prose', 'lines', 'reason', 'status', 'submit', 'cancel'])
    assert 'import {installLiteraryRun} from "/static/literary-run.js"' in html
    missing = [key for key in re.findall(r'data-i18n="([^"]+)"', dialog + menu) if key not in catalogs()['uk'] or key not in catalogs()['en']]
    assert missing == []


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('text', SERVER_TEXTS)
def test_every_server_text_has_an_english_translation(text):
    assert not re.search('[А-Яа-яІіЇїЄєҐґ]', diagnostic(text, 'en'))


@pytest.mark.req('LITERARY-EDITOR')
def test_every_reason_of_a_note_without_a_place_has_a_text():
    reasons = Unplaced.model_json_schema()['properties']['reason']['enum']
    keys = {key.removeprefix('literary.ui.unplaced_') for key in catalogs()['uk'] if key.startswith('literary.ui.unplaced_')}
    assert keys == set(reasons)
