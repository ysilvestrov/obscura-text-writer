"""SCENE-OUTLINE-S06: in a scene written from an outline the editor only fixes errors on every edit path (spec §4.1)."""
import threading

import pytest

from storygen.application.chat_stages import stage_task
from storygen.authoring.blueprints import save_role_settings
from storygen.authoring.ghost import save_ghost_rewrite
from storygen.generation import editor_loop
from storygen.generation.context import build_context
from storygen.generation.outline_edit import OUTLINE_ERRORS_ONLY_WARNING, editor_settings_for
from storygen.generation.stages import execute_stage
from storygen.providers.models import ProviderSettings, RoleSettings
from tests.generation.test_model_policy_stages import FakeGateway, noop, setup

OUTLINE = 'Ліна прокидається на кухні.\n\nОписати холод підлоги.'
AUTHOR = 'Ліна розплющила очі. Кухня, не спальня. Підлога холодна.'


def editor(mode='patches', prompt=None):
    return RoleSettings(provider=ProviderSettings(provider='openrouter', model='x/y'), edit_mode=mode, prompt_version_id=prompt)


def written_from_outline(repo, scene):
    """An outline head, then the author's Ghost Mode text over it: outline mode stays on, the head is prose."""
    source = repo.save_version(scene.story_id, scene.id, 'draft', OUTLINE, [], source_run_id='run-1', draft_form='outline')
    repo.set_head(scene.id, 'draft', source.id, repo.get_scene(scene.id).revision)
    save_ghost_rewrite(repo, scene.id, source_draft_id=source.id, text=AUTHOR, content_format='plain',
        expected_revision=repo.get_scene(scene.id).revision,
        client_stats={'peeks': 0, 'peek_ms': 0, 'pastes_blocked': 0, 'blocks_skipped': 0})
    current = repo.get_scene(scene.id)
    assert current.outline_mode is True
    return current


def test_editor_settings_for_outline_mode(tmp_path):
    repo, [scene] = setup(tmp_path)
    role = editor('patches', 'custom-prompt')
    assert editor_settings_for(scene, role) is role
    scene = written_from_outline(repo, scene)
    errors_only = editor_settings_for(scene, role)
    assert errors_only.edit_mode == 'diff' and errors_only.prompt_version_id is None
    assert editor_settings_for(scene, errors_only) == errors_only, 'idempotent'


@pytest.mark.parametrize('mode', ['patches', 'prose'])
def test_single_edit_in_outline_mode_is_errors_only(tmp_path, mode):
    repo, [scene] = setup(tmp_path)
    scene = written_from_outline(repo, scene)
    context = build_context(repo, scene.id, 'edit', editor(mode))
    assert context.settings.edit_mode == 'diff' and context.settings.prompt_version_id is None
    assert OUTLINE_ERRORS_ONLY_WARNING in context.context_warnings
    attempt = execute_stage(repo, scene.id, 'edit', context, FakeGateway(text=AUTHOR.replace('холодна', 'холодна.')), threading.Event(), noop)
    assert attempt.state == 'needs_review', (attempt.state, attempt.error)
    assert repo.get_scene(scene.id).heads.get('prose') is None


def test_custom_editor_prompt_dropped_in_outline_mode(tmp_path):
    repo, [scene] = setup(tmp_path)
    custom = repo.save_version(scene.story_id, None, 'prompt', 'ВЛАСНИЙ ПРОМПТ РЕДАКТУРИ', [],
        prompt_contract={'stage': 'edit', 'mode': 'prose', 'schema_version': 1})
    scene = written_from_outline(repo, scene)
    context = build_context(repo, scene.id, 'edit', editor('prose', custom.id))
    assert custom.id not in context.input_refs
    assert 'ВЛАСНИЙ ПРОМПТ РЕДАКТУРИ' not in context.system_text


@pytest.mark.parametrize('mode', ['patches', 'prose'])
def test_edit_loop_in_outline_mode_uses_diff(tmp_path, mode):
    repo, [scene] = setup(tmp_path)
    scene = written_from_outline(repo, scene)
    context = editor_loop.context(repo, scene.id, editor(mode), scene.heads['draft'])
    assert context.settings.edit_mode == 'diff'
    assert '[f000001]' not in context.user_text, 'final review I1: the diff prompt gets the whole text, not numbered fragments'
    assert OUTLINE_ERRORS_ONLY_WARNING in context.context_warnings


def test_chat_stage_task_in_outline_mode(tmp_path):
    repo, [scene] = setup(tmp_path)
    scene = written_from_outline(repo, scene)
    save_role_settings(repo, scene.story_id, 'editor', editor('patches'), repo.get_story(scene.story_id).revision)
    assert stage_task(repo, scene.id, 'edit')['result_format'] == 'diff'


def custom_prompt(repo, scene):
    return repo.save_version(scene.story_id, None, 'prompt', 'ВЛАСНИЙ ПРОМПТ РЕДАКТУРИ', [],
        prompt_contract={'stage': 'edit', 'mode': 'prose', 'schema_version': 1})


def test_custom_editor_prompt_dropped_in_edit_loop(tmp_path):
    repo, [scene] = setup(tmp_path)
    custom = custom_prompt(repo, scene)
    draft = repo.save_version(scene.story_id, scene.id, 'draft', AUTHOR, [])
    repo.set_head(scene.id, 'draft', draft.id, repo.get_scene(scene.id).revision)
    plain = editor_loop.context(repo, scene.id, editor('prose', custom.id), draft.id)
    assert 'ВЛАСНИЙ ПРОМПТ РЕДАКТУРИ' in plain.system_text, 'the role really uses the custom prompt'
    scene = written_from_outline(repo, scene)
    context = editor_loop.context(repo, scene.id, editor('prose', custom.id), scene.heads['draft'])
    assert context.settings.prompt_version_id is None and custom.id not in context.input_refs
    assert 'ВЛАСНИЙ ПРОМПТ РЕДАКТУРИ' not in context.system_text


def test_custom_editor_prompt_dropped_in_chat_stage_task(tmp_path):
    repo, [scene] = setup(tmp_path)
    custom = custom_prompt(repo, scene)
    draft = repo.save_version(scene.story_id, scene.id, 'draft', AUTHOR, [])
    repo.set_head(scene.id, 'draft', draft.id, repo.get_scene(scene.id).revision)
    save_role_settings(repo, scene.story_id, 'editor', editor('prose', custom.id), repo.get_story(scene.story_id).revision)
    assert 'ВЛАСНИЙ ПРОМПТ РЕДАКТУРИ' in stage_task(repo, scene.id, 'edit')['instructions'], 'the role really uses the custom prompt'
    written_from_outline(repo, scene)
    task = stage_task(repo, scene.id, 'edit')
    assert task['result_format'] == 'diff' and 'ВЛАСНИЙ ПРОМПТ РЕДАКТУРИ' not in task['instructions']


def test_errors_only_edit_readiness_reads_no_cards(tmp_path, monkeypatch):
    """Cross-review 2: the errors-only edit reads no character cards, so stale cards do not refuse its readiness."""
    from storygen.characters import context as characters
    from storygen.generation.readiness import preview
    from storygen.run_models import RunRequest
    repo, [scene] = setup(tmp_path)
    save_role_settings(repo, scene.story_id, 'editor', editor('prose'), repo.get_story(scene.story_id).revision)
    plain = repo.save_version(scene.story_id, scene.id, 'draft', AUTHOR, [])
    repo.set_head(scene.id, 'draft', plain.id, repo.get_scene(scene.id).revision)
    def stale(*_a, **_k):
        raise ValueError('Картки персонажів застаріли')
    monkeypatch.setattr(characters, 'character_material', stale)
    request = RunRequest(story_id=scene.story_id, scene_id=scene.id, mode='stage', stage='edit')
    assert preview(repo, request, None)['reason'] == 'Картки персонажів застаріли', 'a prose edit reads the cards'
    written_from_outline(repo, repo.get_scene(scene.id))
    assert preview(repo, request, None)['reason'] != 'Картки персонажів застаріли'


def test_plain_scene_edit_unchanged(tmp_path):
    repo, [scene] = setup(tmp_path)
    draft = repo.save_version(scene.story_id, scene.id, 'draft', AUTHOR, [])
    repo.set_head(scene.id, 'draft', draft.id, repo.get_scene(scene.id).revision)
    role = editor('patches')
    context = build_context(repo, scene.id, 'edit', role)
    assert context.settings.edit_mode == 'patches'
    assert OUTLINE_ERRORS_ONLY_WARNING not in context.context_warnings
