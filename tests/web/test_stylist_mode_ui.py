"""STYLIST-MODE-S01/S04: the Stylist mode menu of the workspace — texts and markup.

The behaviour in a real browser is in tests/web/browser/stylist-mode.spec.mjs (separate Playwright runner)."""
import json
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[2] / 'src/storygen/web/static'
TEMPLATE = Path(__file__).resolve().parents[2] / 'src/storygen/web/templates/story.html'
KEYS = ('stylist.mode_style', 'stylist.mode_errors', 'stylist.mode_aria', 'stylist.mode_hint', 'stylist.locked_outline')


@pytest.mark.req('STYLIST-MODE')
def test_stylist_texts_in_both_languages():
    texts = json.loads((STATIC / 'i18n.json').read_text(encoding='utf-8'))
    for locale in ('uk', 'en'):
        missing = [key for key in KEYS if not texts[locale].get(key)]
        assert not missing, (locale, missing)
    assert texts['uk']['stylist.mode_errors'] == 'Тільки помилки'
    assert texts['uk']['stylist.mode_style'] == 'Стиль і помилки'
    assert texts['en']['stylist.mode_errors'] == 'Errors only'


@pytest.mark.req('STYLIST-MODE')
def test_workspace_has_the_stylist_menu_button():
    page = TEMPLATE.read_text(encoding='utf-8')
    assert 'id="workspace-stylist-mode"' in page and 'id="workspace-stylist-mode-menu"' in page
    assert 'data-mode="style"' in page and 'data-mode="errors"' in page
    source = (STATIC / 'stylist-mode.js').read_text(encoding='utf-8')
    assert '/stylist-mode`' in source and "json('PUT'" in source and 'expected_revision:target.revision' in source
    assert 'scene.outline_mode' in source and "aria-disabled" in source
    route = (STATIC / 'workspace-route.js').read_text(encoding='utf-8')
    assert 'syncStylistMode(' in route and '!author' in route.split('syncStylistMode(', 1)[1].split('\n', 1)[0]
