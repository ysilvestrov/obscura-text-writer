"""SCENE-OUTLINE-S04: an outline never becomes prose — no edit, no «take as prose», no rewrite, no evaluation pair,
no prose link by construction (spec §3)."""
import pytest
from fastapi.testclient import TestClient

from storygen.application.chat_stages import stage_task
from storygen.application.settings import AppSettings
from storygen.authoring.blueprints import save_role_settings
from storygen.authoring.comments import CommentPayload, comment_fingerprint
from storygen.evaluation.story_adapter import build_evaluation_case
from storygen.generation import editor_loop
from storygen.generation.assisted_writing import saved_inputs
from storygen.generation.context import build_context
from storygen.generation.dependencies import save_manual_prose
from storygen.providers.models import ProviderSettings, RoleSettings
from storygen.run_models import RunRequest
from storygen.storage.links import scene_links
from storygen.storage.outline import OUTLINE_NOT_PROSE
from storygen.web.app import create_app
from storygen.domain import SceneCreate, StoryCreate
from storygen.storage.repository import Repository
from tests.generation.test_model_policy_stages import setup

OUTLINE = 'Ліна прокидається на кухні.\n\nОписати холод підлоги.'


def with_outline(repo, scene):
    ref = repo.save_version(scene.story_id, scene.id, 'draft', OUTLINE, [], source_run_id='run-1', draft_form='outline')
    repo.set_head(scene.id, 'draft', ref.id, repo.get_scene(scene.id).revision)
    return ref


def plain(tmp_path):
    # a scene without a stage brief, so manual prose is not stale
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Конспект'))
    return repo, [repo.create_scene(story.id, SceneCreate(title='С1'))]


def editor(mode):
    return RoleSettings(provider=ProviderSettings(provider='openrouter', model='x/y'), edit_mode=mode)


def test_editor_loop_refuses_outline(tmp_path):
    repo, [scene] = setup(tmp_path)
    ref = with_outline(repo, scene)
    with pytest.raises(ValueError, match=OUTLINE_NOT_PROSE):
        editor_loop.source(repo, scene.id, prefer_draft=True)
    with pytest.raises(ValueError, match=OUTLINE_NOT_PROSE):
        editor_loop.source(repo, scene.id, source_head='draft', version_id=ref.id)
    with pytest.raises(ValueError, match=OUTLINE_NOT_PROSE):
        editor_loop.source(repo, scene.id), 'without prose the outline is the only source'


def test_editor_loop_uses_prose_when_outline_is_draft_head(tmp_path):
    repo, [scene] = plain(tmp_path)
    with_outline(repo, scene)
    prose = save_manual_prose(repo, scene.id, 'Ліна розплющила очі. Кухня.', repo.get_scene(scene.id).revision)
    _, ref = editor_loop.source(repo, scene.id)
    assert ref.id == prose.id


@pytest.mark.parametrize('mode', ['patches', 'diff', 'prose'])
def test_edit_context_refuses_outline(tmp_path, mode):
    repo, [scene] = setup(tmp_path)
    with_outline(repo, scene)
    with pytest.raises(ValueError, match=OUTLINE_NOT_PROSE):
        build_context(repo, scene.id, 'edit', editor(mode))
    save_role_settings(repo, scene.story_id, 'editor', editor(mode), repo.get_story(scene.story_id).revision)
    with pytest.raises(ValueError, match=OUTLINE_NOT_PROSE):
        stage_task(repo, scene.id, 'edit')


def test_take_as_prose_refuses_outline(tmp_path):
    repo, [scene] = setup(tmp_path)
    ref = with_outline(repo, scene)
    with TestClient(create_app(AppSettings(data_dir=tmp_path)), base_url='http://127.0.0.1:8765') as http:
        refused = http.post(f'/api/scenes/{scene.id}/prose', json={'text': OUTLINE, 'source_version_id': ref.id,
                                                                    'expected_revision': repo.get_scene(scene.id).revision})
        assert refused.status_code == 422, refused.text
        assert OUTLINE_NOT_PROSE in refused.text
        assert repo.get_scene(scene.id).heads.get('prose') is None
        old_client = http.post(f'/api/scenes/{scene.id}/prose', json={'text': 'Власна проза.',
                                                                       'expected_revision': repo.get_scene(scene.id).revision})
        assert old_client.status_code == 200, old_client.text


def test_evaluation_skips_outline(tmp_path):
    repo, [scene] = plain(tmp_path)
    with_outline(repo, scene)
    save_manual_prose(repo, scene.id, 'Ліна розплющила очі. Кухня.', repo.get_scene(scene.id).revision)
    with pytest.raises(ValueError, match='онспект'):
        build_evaluation_case(repo, scene.story_id, scene.id, 'edit_pair')
    assert build_evaluation_case(repo, scene.story_id, scene.id, 'scene').target_ids, 'the scene itself is still evaluated'


def test_rewrite_refuses_outline(tmp_path):
    repo, [scene] = setup(tmp_path)
    source = with_outline(repo, scene)
    saved = repo.save_draft_with_comments(scene.id, OUTLINE, 'plain', repo.get_scene(scene.id).revision, 0,
        CommentPayload(general='Більше холоду.', comments=[]), expected_source_version_id=source.id)
    head = repo.get_version(repo.get_scene(scene.id).heads['draft'])
    assert head.draft_form == 'outline'
    notes = saved['comment_set']
    request = RunRequest(story_id=scene.story_id, scene_id=scene.id, mode='rewrite', source_version_id=head.id,
                         comment_set_id=notes.id, comment_fingerprint=comment_fingerprint(notes, head))
    with pytest.raises(ValueError, match='Конспект переписують у Ghost Mode або правлять вручну'):
        saved_inputs(repo, request)


def test_outline_never_prose_by_construction(tmp_path):
    from tests.storage.test_links import book
    repo, story, (scene,) = book(tmp_path)
    assert scene_links(repo.context_view(story.id), scene.id)['prose'].source == 'construction'
    view = repo.context_view(story.id)
    draft = view.versions[scene.heads['draft']]
    view.versions[draft.id] = draft.model_copy(update={'draft_form': 'outline'})
    view.memo_cache.clear()  # link states are memoised per view
    assert scene_links(view, scene.id)['prose'].source != 'construction'
