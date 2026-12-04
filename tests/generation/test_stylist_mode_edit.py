"""STYLIST-MODE-S02/S04/S05: «Тільки помилки» on every edit path for a scene without an outline, and what the chat sees."""
import re
import threading

import pytest

from storygen.application.chat_stages import STALE_TASK, stage_result, stage_task
from storygen.application.writing_context import scene_text
from storygen.authoring.blueprints import save_role_settings
from storygen.domain import ExternalOrigin, RevisionConflict
from storygen.generation import editor_loop
from storygen.generation.context import build_context
from storygen.generation.outline_edit import OUTLINE_ERRORS_ONLY_WARNING, STYLIST_ERRORS_ONLY_WARNING, editor_settings_for
from storygen.generation.stages import execute_stage
from tests.generation.test_model_policy_stages import FakeGateway, noop, setup
from tests.generation.test_outline_edit import AUTHOR, custom_prompt, editor, written_from_outline

DRAFT = 'Ліна прокинулася на кухні. Підлога була холодна, а чайник ще теплий.'


def with_draft(repo, scene, mode='errors'):
    ref = repo.save_version(scene.story_id, scene.id, 'draft', DRAFT, [], source_run_id='run-1')
    repo.set_head(scene.id, 'draft', ref.id, repo.get_scene(scene.id).revision)
    if mode == 'errors':
        repo.update_scene_stylist_mode(scene.id, 'errors', repo.get_scene(scene.id).revision)
    return repo.get_scene(scene.id)


def test_editor_settings_follow_the_stylist_mode(tmp_path):
    repo, [scene] = setup(tmp_path)
    role = editor('patches', 'custom-prompt')
    scene = with_draft(repo, scene, 'style')
    assert editor_settings_for(scene, role) is role
    scene = with_draft(repo, scene, 'errors')
    errors_only = editor_settings_for(scene, role)
    assert errors_only.edit_mode == 'diff' and errors_only.prompt_version_id is None


@pytest.mark.parametrize('mode', ['patches', 'prose'])
def test_single_edit_is_errors_only(tmp_path, mode):
    repo, [scene] = setup(tmp_path)
    scene = with_draft(repo, scene)
    custom = custom_prompt(repo, scene)
    context = build_context(repo, scene.id, 'edit', editor(mode, custom.id if mode == 'prose' else None))
    assert context.settings.edit_mode == 'diff' and context.settings.prompt_version_id is None
    assert STYLIST_ERRORS_ONLY_WARNING in context.context_warnings and OUTLINE_ERRORS_ONLY_WARNING not in context.context_warnings
    assert custom.id not in context.input_refs and 'ВЛАСНИЙ ПРОМПТ РЕДАКТУРИ' not in context.system_text
    attempt = execute_stage(repo, scene.id, 'edit', context, FakeGateway(text=DRAFT.replace('теплий', 'теплий,')), threading.Event(), noop)
    assert attempt.state == 'needs_review', (attempt.state, attempt.error)
    assert repo.get_scene(scene.id).heads.get('prose') is None


def test_style_mode_keeps_the_role(tmp_path):
    repo, [scene] = setup(tmp_path)
    scene = with_draft(repo, scene, 'style')
    context = build_context(repo, scene.id, 'edit', editor('patches'))
    assert context.settings.edit_mode == 'patches'
    assert STYLIST_ERRORS_ONLY_WARNING not in context.context_warnings


def test_edit_loop_is_errors_only(tmp_path):
    repo, [scene] = setup(tmp_path)
    scene = with_draft(repo, scene)
    context = editor_loop.context(repo, scene.id, editor('patches'), scene.heads['draft'])
    assert context.settings.edit_mode == 'diff' and '[f000001]' not in context.user_text
    assert STYLIST_ERRORS_ONLY_WARNING in context.context_warnings


def test_outline_scene_is_locked_to_errors(tmp_path):
    repo, [scene] = setup(tmp_path)
    scene = written_from_outline(repo, scene)
    scene = repo.update_scene_stylist_mode(scene.id, 'style', scene.revision)
    context = build_context(repo, scene.id, 'edit', editor('patches'))
    assert context.settings.edit_mode == 'diff'
    assert OUTLINE_ERRORS_ONLY_WARNING in context.context_warnings and STYLIST_ERRORS_ONLY_WARNING not in context.context_warnings
    assert scene_text(repo, scene.id, 'draft')['stylist_mode'] == 'errors'


def test_chat_sees_the_mode_and_a_switch_stales_its_task(tmp_path):
    repo, [scene] = setup(tmp_path)
    scene = with_draft(repo, scene, 'style')
    save_role_settings(repo, scene.story_id, 'editor', editor('patches'), repo.get_story(scene.story_id).revision)
    assert scene_text(repo, scene.id, 'draft')['stylist_mode'] == 'style'
    task = stage_task(repo, scene.id, 'edit')
    assert task['result_format'] == 'patches'
    repo.update_scene_stylist_mode(scene.id, 'errors', repo.get_scene(scene.id).revision)
    assert scene_text(repo, scene.id, 'prose')['stylist_mode'] == 'errors'
    fresh = stage_task(repo, scene.id, 'edit')
    assert fresh['result_format'] == 'diff' and fresh['task_fingerprint'] != task['task_fingerprint']
    with pytest.raises(RevisionConflict, match=re.escape(STALE_TASK)):
        stage_result(repo, scene.id, 'edit', task['task_fingerprint'], DRAFT, ExternalOrigin(client='Claude'))
