"""SCENE-OUTLINE-S01: the writer writes a step outline for `draft_variant='outline'` (spec §2)."""
import threading

import pytest
from pydantic import ValidationError

from storygen.authoring.blueprints import save_role_settings
from storygen.generation.models import StyleProfile
from storygen.generation.context import build_context
from storygen.generation.outline_beats import beat_range
from storygen.generation.stages import execute_stage
from storygen.prompt_contracts import markdown_preservation
from storygen.run_models import RunRequest
from tests.generation.test_model_policy_stages import FakeGateway, noop, setup, writer_role


def test_variant_only_for_stage_draft():
    RunRequest(story_id='s', scene_id='c', mode='stage', stage='draft', draft_variant='outline')
    with pytest.raises(ValidationError):
        RunRequest(story_id='s', scene_id='c', mode='scene', draft_variant='outline')
    with pytest.raises(ValidationError):
        RunRequest(story_id='s', scene_id='c', mode='stage', stage='edit', draft_variant='outline')


def test_beat_range_scales_with_words():
    assert beat_range(1250) == (20, 25, 30)
    assert beat_range(1000) == (16, 20, 24)
    assert beat_range(100) == (3, 3, 4), 'the floor of 3 applies to the target and the minimum'


def scene_with_words(repo, scene, words):
    repo.update_scene_metadata(scene.id, {'target_words': words}, repo.get_scene(scene.id).revision)
    return repo.get_scene(scene.id)


def test_outline_system_text(tmp_path):
    repo, [scene] = setup(tmp_path)
    profile = StyleProfile(tone_sample='Зразок голосу автора для перевірки.')
    style = repo.save_version(scene.story_id, None, 'style', profile.model_dump_json(), [])
    repo.publish_story_material(scene.story_id, 'style_version_id', style.id, repo.get_story(scene.story_id).revision)
    scene = scene_with_words(repo, scene, 1250)
    context = build_context(repo, scene.id, 'draft', writer_role(), draft_variant='outline')
    assert 'конспект' in context.system_text.lower()
    assert '25' in context.system_text and '20' in context.system_text and '30' in context.system_text
    assert markdown_preservation('uk') not in context.system_text
    assert 'Зразок голосу автора' not in context.user_text
    assert context.fragments['output_content_format'] == 'markdown'
    assert context.fragments['draft_variant'] == 'outline'
    prose = build_context(repo, scene.id, 'draft', writer_role())
    assert 'Зразок голосу автора' in prose.user_text, 'the prose draft still hears the voice'


def test_outline_and_prose_fingerprints_differ(tmp_path):
    repo, [scene] = setup(tmp_path)
    outline = build_context(repo, scene.id, 'draft', writer_role(), draft_variant='outline')
    prose = build_context(repo, scene.id, 'draft', writer_role())
    assert outline.fingerprint != prose.fingerprint


def test_custom_writer_prompt_ignored_for_outline(tmp_path):
    repo, [scene] = setup(tmp_path)
    custom = repo.save_version(scene.story_id, None, 'prompt', 'ВЛАСНИЙ ПРОМПТ ПРОЗИ', [],
        prompt_contract={'stage': 'draft', 'mode': 'prose', 'schema_version': 1})
    role = writer_role().model_copy(update={'prompt_version_id': custom.id})
    save_role_settings(repo, scene.story_id, 'writer', role, repo.get_story(scene.story_id).revision)
    context = build_context(repo, scene.id, 'draft', role, draft_variant='outline')
    assert 'ВЛАСНИЙ ПРОМПТ ПРОЗИ' not in context.system_text
    assert custom.id not in context.input_refs
    assert any('конспект' in w.lower() for w in context.context_warnings)


def test_outline_refused_outside_draft(tmp_path):
    repo, [scene] = setup(tmp_path)
    with pytest.raises(ValueError):
        build_context(repo, scene.id, 'brief', writer_role(), draft_variant='outline')


def run_draft(repo, scene, variant=None):
    context = build_context(repo, scene.id, 'draft', writer_role(), draft_variant=variant)
    return execute_stage(repo, scene.id, 'draft', context, FakeGateway(text='Пункт один.\n\nПункт два.'), threading.Event(), noop)


def test_stage_saves_outline_and_sets_mode(tmp_path):
    repo, [scene] = setup(tmp_path)
    assert run_draft(repo, scene, 'outline').state == 'completed'
    scene = repo.get_scene(scene.id)
    assert repo.get_version(scene.heads['draft']).draft_form == 'outline'
    assert scene.outline_mode is True
    assert run_draft(repo, scene).state == 'completed'
    scene = repo.get_scene(scene.id)
    assert repo.get_version(scene.heads['draft']).draft_form is None
    assert scene.outline_mode is False


def test_readiness_previews_outline(tmp_path):
    from storygen.generation.readiness import preview
    repo, [scene] = setup(tmp_path)
    custom = repo.save_version(scene.story_id, None, 'prompt', 'ВЛАСНИЙ ПРОМПТ ПРОЗИ', [],
        prompt_contract={'stage': 'draft', 'mode': 'prose', 'schema_version': 1})
    role = writer_role().model_copy(update={'prompt_version_id': custom.id})
    save_role_settings(repo, scene.story_id, 'writer', role, repo.get_story(scene.story_id).revision)
    request = RunRequest(story_id=scene.story_id, scene_id=scene.id, mode='stage', stage='draft', draft_variant='outline')
    outline = preview(repo, request, None)
    prose = preview(repo, RunRequest(story_id=scene.story_id, scene_id=scene.id, mode='stage', stage='draft'), None)
    assert any('конспект' in w.lower() for w in outline.get('warnings', [])), outline
    assert not any('конспект' in w.lower() for w in prose.get('warnings', []))


def test_prose_run_payload_has_no_draft_variant():
    # SCENE-OUTLINE-S10: only an outline run carries the new key, so an older build still loads ordinary runs
    assert 'draft_variant' not in RunRequest(story_id='s', scene_id='c', mode='stage', stage='draft').model_dump_json()
    assert '"draft_variant":"outline"' in RunRequest(story_id='s', scene_id='c', mode='stage', stage='draft', draft_variant='outline').model_dump_json()


def test_explicit_prose_run_payload_has_no_draft_variant():
    assert 'draft_variant' not in RunRequest(story_id='s', scene_id='c', mode='stage', stage='draft', draft_variant='prose').model_dump_json()


def test_readiness_outline_ignores_broken_custom_prompt(tmp_path):
    # a custom prose prompt the outline never uses must not block the outline run
    from storygen.generation.readiness import preview
    repo, [scene] = setup(tmp_path)
    broken = repo.save_version(scene.story_id, None, 'prompt', 'ПРОМПТ ІНШОГО ЕТАПУ', [],
        prompt_contract={'stage': 'brief', 'mode': 'prose', 'schema_version': 1})
    save_role_settings(repo, scene.story_id, 'writer', writer_role(), repo.get_story(scene.story_id).revision)
    role = writer_role().model_copy(update={'prompt_version_id': broken.id})
    with repo.db.connection() as db:  # a row saved before its prompt went bad, past save_role_settings
        db.execute('INSERT OR REPLACE INTO role_settings VALUES(?,?,?)', (scene.story_id, 'writer', role.model_dump_json()))
    prose = preview(repo, RunRequest(story_id=scene.story_id, scene_id=scene.id, mode='stage', stage='draft'), None)
    assert not prose['ready'] and 'Несумісний промпт' in prose['reason'], prose
    outline = preview(repo, RunRequest(story_id=scene.story_id, scene_id=scene.id, mode='stage', stage='draft', draft_variant='outline'), None)
    assert 'промпт' not in (outline['reason'] or '').lower(), outline  # later gates (budget) are not this test's concern
