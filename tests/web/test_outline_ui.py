"""SCENE-OUTLINE-S01/S08/S11: the outline controls of the workspace — texts, markup and the scene-list flag.

The behaviour itself is in tests/web/browser/scene-outline.spec.mjs."""
import json
from pathlib import Path

import pytest

from storygen.domain import SceneCreate, StoryCreate
from storygen.storage.material_status import material_status
from storygen.storage.repository import Repository

STATIC = Path(__file__).resolve().parents[2] / 'src/storygen/web/static'
TEMPLATE = Path(__file__).resolve().parents[2] / 'src/storygen/web/templates/story.html'
KEYS = ('outline.variant_draft', 'outline.variant_outline', 'outline.save_and_write', 'outline.badge', 'outline.open_ghost',
        'outline.unmark', 'outline.unmark_confirm', 'outline.status', 'outline.variant_aria', 'outline.name')


@pytest.mark.req('SCENE-OUTLINE')
def test_outline_texts_in_both_languages():
    texts = json.loads((STATIC / 'i18n.json').read_text(encoding='utf-8'))
    for locale in ('uk', 'en'):
        missing = [key for key in KEYS if not texts[locale].get(key)]
        assert not missing, (locale, missing)
    assert texts['uk']['outline.variant_outline'] == 'Конспект'
    assert texts['uk']['outline.open_ghost'] == 'Відкрити Ghost Mode'
    assert texts['en']['outline.unmark'] == 'This is already my text'


@pytest.mark.req('SCENE-OUTLINE')
def test_workspace_has_the_variant_menu_button():
    page = TEMPLATE.read_text(encoding='utf-8')
    assert 'id="workspace-draft-variant"' in page and 'aria-haspopup="menu"' in page
    assert 'id="workspace-draft-variant-menu"' in page and 'role="menu"' in page
    assert page.count('role="menuitemradio" aria-checked="true" data-variant') + page.count('role="menuitemradio" aria-checked="false" data-variant') == 2  # the Stylist mode menu has its own
    assert 'id="workspace-outline-badge"' in page
    source = (STATIC / 'draft-variant.js').read_text(encoding='utf-8')
    assert "'obscura.draftVariant.'" in source and 'try{' in source
    state = (STATIC / 'workspace-state.js').read_text(encoding='utf-8')
    assert "result.draft_variant='outline'" in state and "action:'ghost'" in state
    assert 'unmark-outline' in (STATIC / 'versions.js').read_text(encoding='utf-8')


@pytest.mark.req('SCENE-OUTLINE')
def test_material_status_flags_an_outline_draft_head(tmp_path):
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Конспект'))
    plain = repo.create_scene(story.id, SceneCreate(title='С1'))
    outlined = repo.create_scene(story.id, SceneCreate(title='С2'))
    draft = repo.save_version(story.id, plain.id, 'draft', 'Проза.', [])
    repo.set_head(plain.id, 'draft', draft.id, repo.get_scene(plain.id).revision)
    outline = repo.save_version(story.id, outlined.id, 'draft', 'Пункт.', [], source_run_id='run-1', draft_form='outline')
    repo.set_head(outlined.id, 'draft', outline.id, repo.get_scene(outlined.id).revision)
    rows = material_status(repo.context_view(story.id))
    assert rows[outlined.id]['draft_form'] == 'outline'
    assert 'draft_form' not in rows[plain.id]
