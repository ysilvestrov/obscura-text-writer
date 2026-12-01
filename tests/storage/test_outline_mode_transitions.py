"""SCENE-OUTLINE-S02/S05/S08: the outline marker and the scene's outline mode along every path that changes the draft head."""
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.authoring.ghost import save_ghost_rewrite
from storygen.authoring.comments import CommentPayload
from storygen.domain import ExternalOrigin, RevisionConflict, SceneCreate, StoryCreate
from storygen.generation.dependencies import save_manual_draft, unmark_outline, writing_fingerprint
from storygen.storage.repository import Repository
from storygen.web.app import create_app

OUTLINE = 'Ліна прокидається на кухні.\n\nОписати холод підлоги.'


def setup(tmp_path):
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Конспект'))
    scene = repo.create_scene(story.id, SceneCreate(title='С1'))
    return repo, story, scene


def outline(repo, story, scene, text=OUTLINE):
    ref = repo.save_version(story.id, scene.id, 'draft', text, [], source_run_id='run-1', draft_form='outline')
    repo.set_head(scene.id, 'draft', ref.id, repo.get_scene(scene.id).revision)
    return ref


def head(repo, scene):
    current = repo.get_scene(scene.id)
    return repo.get_version(current.heads['draft']), current


def comments(repo, scene, text, source):
    return repo.save_draft_with_comments(scene.id, text, 'plain', repo.get_scene(scene.id).revision,
        repo.get_comment_state(scene.id)['expected_comments_revision'], CommentPayload(general='', comments=[]),
        expected_source_version_id=source)


def test_accepting_outline_turns_mode_on(tmp_path):
    repo, story, scene = setup(tmp_path)
    outline(repo, story, scene)
    _, current = head(repo, scene)
    assert current.outline_mode is True


def test_manual_save_over_outline_keeps_outline(tmp_path):
    repo, story, scene = setup(tmp_path)
    outline(repo, story, scene)
    save_manual_draft(repo, scene.id, OUTLINE + '\n\nДодати репліку про каву.', repo.get_scene(scene.id).revision)
    ref, current = head(repo, scene)
    assert ref.draft_form == 'outline' and current.outline_mode is True


def test_comment_save_over_outline_keeps_outline(tmp_path):
    repo, story, scene = setup(tmp_path)
    source = outline(repo, story, scene)
    comments(repo, scene, OUTLINE + '\n\nЩе пункт.', source.id)
    ref, current = head(repo, scene)
    assert ref.id != source.id and ref.draft_form == 'outline' and current.outline_mode is True


def test_ghost_rewrite_from_outline_is_prose_and_keeps_mode(tmp_path):
    repo, story, scene = setup(tmp_path)
    source = outline(repo, story, scene)
    save_ghost_rewrite(repo, scene.id, source_draft_id=source.id, text='Ліна розплющила очі. Кухня, не спальня.',
        content_format='plain', expected_revision=repo.get_scene(scene.id).revision,
        client_stats={'peeks': 0, 'peek_ms': 0, 'pastes_blocked': 0, 'blocks_skipped': 0})
    ref, current = head(repo, scene)
    assert ref.draft_form is None and current.outline_mode is True
    # the author's own edits of that text stay prose and keep the mode
    comments(repo, scene, 'Ліна розплющила очі. Це кухня.', ref.id)
    ref, current = head(repo, scene)
    assert ref.draft_form is None and current.outline_mode is True


def test_chat_draft_turns_mode_off(tmp_path):
    repo, story, scene = setup(tmp_path)
    source = outline(repo, story, scene)
    current = repo.get_scene(scene.id)
    save_manual_draft(repo, scene.id, 'Проза з чату.', current.revision, external_origin=ExternalOrigin(client='Claude'),
        expected_context_fingerprint=writing_fingerprint(repo, current), expected_draft_version_id=source.id)
    ref, current = head(repo, scene)
    assert ref.draft_form is None and current.outline_mode is False


def test_restore_takes_form_of_restored_version(tmp_path):
    repo, story, scene = setup(tmp_path)
    old = outline(repo, story, scene)
    prose = save_manual_draft(repo, scene.id, 'Проза автора.', repo.get_scene(scene.id).revision, draft_form=None)
    assert head(repo, scene)[0].draft_form is None
    save_manual_draft(repo, scene.id, OUTLINE, repo.get_scene(scene.id).revision, restored_from_version_id=old.id)
    assert head(repo, scene)[0].draft_form == 'outline'
    save_manual_draft(repo, scene.id, 'Проза автора.', repo.get_scene(scene.id).revision, restored_from_version_id=prose.id)
    assert head(repo, scene)[0].draft_form is None


def test_restore_identical_text_restores_the_marker(tmp_path):
    repo, story, scene = setup(tmp_path)
    old = outline(repo, story, scene)
    unmark_outline(repo, scene.id, old.id, repo.get_scene(scene.id).revision)
    assert head(repo, scene)[0].draft_form is None
    save_manual_draft(repo, scene.id, OUTLINE, repo.get_scene(scene.id).revision, restored_from_version_id=old.id)
    assert head(repo, scene)[0].draft_form == 'outline'


def test_unmark_outline(tmp_path):
    repo, story, scene = setup(tmp_path)
    source = outline(repo, story, scene, 'Власна проза автора, вставлена поверх конспекту.')
    ref = unmark_outline(repo, scene.id, source.id, repo.get_scene(scene.id).revision)
    current_ref, current = head(repo, scene)
    assert current_ref.id == ref.id != source.id
    assert ref.draft_form is None and ref.author_lineage.parent_version_id == source.id
    assert repo.read_text(ref.id) == repo.read_text(source.id)
    assert current.outline_mode is True
    with pytest.raises(ValueError):
        unmark_outline(repo, scene.id, ref.id, repo.get_scene(scene.id).revision)


def test_revision_conflict_leaves_mode(tmp_path):
    repo, story, scene = setup(tmp_path)
    source = outline(repo, story, scene)
    before = repo.get_scene(scene.id)
    with pytest.raises(RevisionConflict):
        save_manual_draft(repo, scene.id, 'Проза з чату.', before.revision - 1)
    after = repo.get_scene(scene.id)
    assert after.outline_mode is True and after.heads['draft'] == source.id and after.revision == before.revision


def test_http_unmark_and_restore(tmp_path):
    repo, story, scene = setup(tmp_path)
    source = outline(repo, story, scene)
    with TestClient(create_app(AppSettings(data_dir=tmp_path)), base_url='http://127.0.0.1:8765') as http:
        done = http.post(f'/api/scenes/{scene.id}/draft/unmark-outline', json={'version_id': source.id, 'expected_revision': repo.get_scene(scene.id).revision})
        assert done.status_code == 200, done.text
        assert done.json()['version']['author_lineage']['parent_version_id'] == source.id
        bad = http.post(f'/api/scenes/{scene.id}/draft/unmark-outline', json={'version_id': done.json()['version']['id'], 'expected_revision': repo.get_scene(scene.id).revision})
        assert bad.status_code == 400
        restored = http.post(f'/api/scenes/{scene.id}/draft', json={'text': OUTLINE + '\n\nІнший', 'expected_revision': repo.get_scene(scene.id).revision, 'restored_from_version_id': source.id})
        assert restored.status_code == 200, restored.text
        assert restored.json()['version']['draft_form'] == 'outline'


def accept_reviewed(repo, scene, ref):
    preview = repo.preview_acceptance(scene.id, ref.id)
    repo.accept_version(scene.id, ref.id, preview.expected_revision, preview.preview_fingerprint)


def test_acceptance_review_recomputes_mode(tmp_path):
    # «Переглянути прийняття» (POST /accept-version) moves the draft head too, e.g. for an outline that lost its CAS.
    repo, story, scene = setup(tmp_path)
    model = repo.save_version(story.id, scene.id, 'draft', 'Проза моделі.', [], source_run_id='run-0')
    repo.set_head(scene.id, 'draft', model.id, repo.get_scene(scene.id).revision)
    old = repo.save_version(story.id, scene.id, 'draft', OUTLINE, [], source_run_id='run-1', draft_form='outline')
    assert repo.get_scene(scene.id).outline_mode is False
    accept_reviewed(repo, scene, old)
    ref, current = head(repo, scene)
    assert ref.id == old.id and current.outline_mode is True
    accept_reviewed(repo, scene, model)
    ref, current = head(repo, scene)
    assert ref.id == model.id and current.outline_mode is False


SRC = Path(__file__).resolve().parents[2] / 'src' / 'storygen'
DIRECT = re.compile(r"""heads\[(['"]draft['"]|head)\]\s*=""")


def test_every_draft_head_writer_calls_outline_mode_after():
    writers = {p.relative_to(SRC).as_posix() for p in SRC.rglob('*.py') if DIRECT.search(p.read_text(encoding='utf-8'))}
    # set_head writes heads[head] generically and is checked by the count below
    assert writers - {'storage/repository.py'} == {'storage/comment_store.py', 'storage/rewrite_store.py', 'storage/acceptance.py'}, writers
    for name in writers - {'storage/repository.py'}:
        assert 'outline_mode_after(' in (SRC / name).read_text(encoding='utf-8'), name  # a call, not just the import
    # set_head and commit_stage_result change any head generically; both must call it for the draft head
    assert (SRC / 'storage/repository.py').read_text(encoding='utf-8').count('outline_mode_after(') >= 2
