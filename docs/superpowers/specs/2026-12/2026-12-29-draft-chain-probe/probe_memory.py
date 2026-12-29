"""Probe П6: which steps of the chain are refused behind a stopped memory carry. Run from the root: python -m pytest -s -q -p no:cacheprovider -p tests.conftest <this file>"""
import pytest

from storygen.authoring.blueprints import save_role_settings
from storygen.authoring.comments import CommentPayload, comment_fingerprint
from storygen.generation.readiness import preview
from storygen.providers.models import ProviderSettings, RoleSettings
from storygen.run_models import RunRequest
from tests.memory.test_editor_during_carry import after_the_stop_book, stopped_book



@pytest.mark.parametrize("make", [stopped_book, after_the_stop_book])
def test_steps_behind_the_stop(tmp_path, make):
    repo, story, scenes = make(tmp_path)
    for name in ('writer', 'editor'):
        settings = RoleSettings(provider=ProviderSettings(model=name), **({'edit_mode': 'prose'} if name == 'editor' else {}))
        save_role_settings(repo, story.id, name, settings, repo.get_story(story.id).revision)
    print()
    for index, scene in enumerate(scenes):
        def ask(name, **request):
            result = preview(repo, RunRequest(story_id=story.id, scene_id=scene.id, **request))
            print('scene', index + 1, name, '| ready', result['ready'], '| can_confirm', result.get('can_confirm', False), '|', result['reason'])
        ask('draft', mode='stage', stage='draft')
        ask('edit_loop', mode='edit_loop')
    for index, scene in enumerate(scenes):
        now = repo.get_scene(scene.id)
        if not now.heads.get('draft'):
            continue
        ref = repo.get_version(now.heads['draft'])
        repo.save_draft_with_comments(scene.id, repo.read_text(ref.id), ref.content_format, now.revision, 0, CommentPayload(general='Г', comments=[]),
                                      expected_source_version_id=ref.id)
        notes, head = repo.get_comment_set(scene.id), repo.get_scene(scene.id).heads['draft']
        result = preview(repo, RunRequest(story_id=story.id, scene_id=scene.id, mode='rewrite', source_version_id=head, comment_set_id=notes.id,
                                          comment_fingerprint=comment_fingerprint(notes, repo.get_version(head))))
        print('scene', index + 1, 'rewrite | ready', result['ready'], '|', result['reason'])
