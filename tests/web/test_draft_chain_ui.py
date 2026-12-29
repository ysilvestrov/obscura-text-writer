"""DRAFT-CHAIN: the menu item, the dialog and the run row of «Чернетка з вичиткою», and its texts in both languages."""
import re

import pytest
from fastapi.testclient import TestClient

from storygen import run_models
from storygen.application.settings import AppSettings
from storygen.domain import StoryCreate
from storygen.generation import draft_chain, draft_chain_plan
from storygen.web.app import create_app
from storygen.web.localization import catalogs, diagnostic
from tests.web.test_fact_run_ui import run_node

SERVER_TEXTS = sorted({
    run_models.CHAIN_MISMATCH, run_models.CHAIN_INTERNAL, draft_chain_plan.SCENE_BUSY, draft_chain_plan.CHAIN_BUSY, draft_chain_plan.NOT_FOR_BIBLE,
    draft_chain_plan.IMPORT_WAITS, draft_chain_plan.REPLACES_CHAIN, draft_chain.TERMS_CHANGED, draft_chain.TEXT_CHANGED, draft_chain.NOTES_ADDED,
    draft_chain.OUTSIDE, draft_chain.NOT_EDITED, draft_chain.UNEXPECTED, draft_chain.INTERRUPTED, draft_chain.CANNOT_CONTINUE, draft_chain.CONTINUE_INSTEAD,
    draft_chain.PLAN_CHANGED, draft_chain.PAUSED, draft_chain.CLOSED, draft_chain_plan.REPLACES_DRAFT, draft_chain.OTHER_REQUEST, 'Зупинено автором', 'Роль не налаштовано: editor'})


@pytest.mark.parametrize('script', ['draft_chain.mjs', 'runs_draft_chain.mjs'])
@pytest.mark.req('DRAFT-CHAIN')
def test_the_page(script):
    run_node(script)


@pytest.mark.req('DRAFT-CHAIN')
def test_story_page_has_the_item_and_the_dialog(tmp_path):
    app = create_app(AppSettings(data_dir=tmp_path))
    story = app.state.repo.create_story(StoryCreate(title='Маяк'))
    with TestClient(app, base_url='http://127.0.0.1:8765') as client:
        html = client.get(f'/stories/{story.id}').text
    menu = re.search(r'<ul id="workspace-draft-variant-menu".*?</ul>', html, re.S).group(0)
    assert re.findall(r'role="(menuitem\w*|separator)"', menu) == ['menuitemradio', 'menuitemradio', 'separator', 'menuitem']
    start = html.index('<dialog id="draft-chain-dialog"')
    dialog = html[start:html.index('</dialog>', start)]
    assert re.findall(r'id="draft-chain-([a-z]+)"', dialog) == ['dialog', 'title', 'intro', 'scene', 'lines', 'reason', 'status', 'submit', 'cancel']
    assert 'import {installDraftChain} from "/static/draft-chain.js"' in html
    keys = re.findall(r'data-i18n="([^"]+)"', dialog + menu)
    assert [key for key in keys if key not in catalogs()['uk'] or key not in catalogs()['en']] == []


@pytest.mark.parametrize('text', SERVER_TEXTS)
def test_every_server_text_has_an_english_translation(text):
    assert not re.search('[А-Яа-яІіЇїЄєҐґ]', diagnostic(text, 'en'))
