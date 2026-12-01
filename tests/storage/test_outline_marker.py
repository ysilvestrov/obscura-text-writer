"""SCENE-OUTLINE: the outline marker on a draft version and the outline mode of a scene (spec §1)."""
import json

import pytest
from pydantic import ValidationError

from storygen.domain import AuthorLineage, ExternalOrigin, SceneCreate, StoryCreate, VersionRef
from storygen.storage.outline import is_outline, outline_mode_after
from storygen.storage.repository import Repository


def setup(tmp_path):
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Конспект'))
    scene = repo.create_scene(story.id, SceneCreate(title='С1'))
    return repo, story, scene


def stored(repo, table, id):
    with repo.db.connection() as db:
        return json.loads(db.execute(f'SELECT payload FROM {table} WHERE id=?', (id,)).fetchone()[0])


def test_plain_versions_serialize_without_new_fields(tmp_path):
    repo, story, scene = setup(tmp_path)
    ref = repo.save_version(story.id, scene.id, 'draft', 'Текст.', [])
    repo.set_head(scene.id, 'draft', ref.id, repo.get_scene(scene.id).revision)
    assert 'draft_form' not in stored(repo, 'versions', ref.id)
    assert 'outline_mode' not in stored(repo, 'scenes', scene.id)


def test_outline_draft_round_trips(tmp_path):
    repo, story, scene = setup(tmp_path)
    ref = repo.save_version(story.id, scene.id, 'draft', 'Пункт.', [], draft_form='outline')
    loaded = repo.get_version(ref.id)
    assert loaded.draft_form == 'outline'
    assert is_outline(loaded)
    assert stored(repo, 'versions', ref.id)['draft_form'] == 'outline'


def test_draft_form_only_on_drafts(tmp_path):
    repo, story, scene = setup(tmp_path)
    with pytest.raises(ValidationError):
        VersionRef(id='x', story_id=story.id, scene_id=scene.id, kind='edited', sha256='0' * 64, relative_path='x.txt', draft_form='outline')
    with pytest.raises(ValueError):
        repo.save_version(story.id, scene.id, 'manual', 'Т.', [], draft_form='outline')


def ref(**fields):
    base = dict(id='v', story_id='s', scene_id='c', kind='draft', sha256='0' * 64, relative_path='v.txt')
    return VersionRef(**(base | fields))


OUTLINE = ref(draft_form='outline', source_run_id='run')
MODEL_PROSE = ref(source_run_id='run')
AUTHOR = ref(author_lineage=AuthorLineage(parent_version_id='p'))
CHAT = ref(external_origin=ExternalOrigin(client='Claude'))


@pytest.mark.parametrize('path', ['stage', 'manual', 'comments', 'docx', 'accept', 'rewrite', 'unmark'])
@pytest.mark.parametrize('before', [False, True])
def test_outline_head_turns_mode_on(tmp_path, path, before):
    _, _, scene = setup(tmp_path)
    assert outline_mode_after(scene.model_copy(update={'outline_mode': before}), OUTLINE, path) is True


@pytest.mark.parametrize('path,head', [('stage', MODEL_PROSE), ('manual', CHAT), ('rewrite', AUTHOR), ('accept', MODEL_PROSE)])
def test_model_prose_turns_mode_off(tmp_path, path, head):
    _, _, scene = setup(tmp_path)
    assert outline_mode_after(scene.model_copy(update={'outline_mode': True}), head, path) is False


@pytest.mark.parametrize('path', ['manual', 'comments', 'docx', 'unmark', 'accept'])
@pytest.mark.parametrize('before', [False, True])
def test_author_text_keeps_mode(tmp_path, path, before):
    _, _, scene = setup(tmp_path)
    assert outline_mode_after(scene.model_copy(update={'outline_mode': before}), AUTHOR, path) is before
