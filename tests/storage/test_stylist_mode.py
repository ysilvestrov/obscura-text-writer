"""STYLIST-MODE-S03/S06: the scene's Stylist mode and its transition when a Ghost Mode rewrite becomes the draft head."""
import json
import re
from pathlib import Path

from storygen.authoring.ghost import save_ghost_rewrite
from storygen.domain import ExternalOrigin, GhostRewriteStats, SceneCreate, StoryCreate
from storygen.generation.dependencies import save_manual_draft
from storygen.storage.repository import Repository
from storygen.storage.stylist_mode import effective_stylist_mode, stylist_mode_after

DRAFT = 'Ліна прокинулася на кухні. Підлога була холодна, а чайник ще теплий після нічної розмови.'
GHOST = 'Ліна розплющила очі. Кухня, не спальня. Холод підлоги — ніби хтось відчинив вікно вночі.'
STATS = {'peeks': 0, 'peek_ms': 0, 'pastes_blocked': 0, 'blocks_skipped': 0}


def setup(tmp_path):
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Стиліст'))
    scene = repo.create_scene(story.id, SceneCreate(title='С1'))
    return repo, story, scene


def model_draft(repo, story, scene, text=DRAFT):
    ref = repo.save_version(story.id, scene.id, 'draft', text, [], source_run_id='run-1')
    repo.set_head(scene.id, 'draft', ref.id, repo.get_scene(scene.id).revision)
    return ref


def ghost(repo, scene, source, text=GHOST):
    return save_ghost_rewrite(repo, scene.id, source_draft_id=source.id, text=text, content_format='plain',
        expected_revision=repo.get_scene(scene.id).revision, client_stats=STATS)


def mode(repo, scene):
    return repo.get_scene(scene.id).stylist_mode


def test_transition_table(tmp_path):
    repo, story, scene = setup(tmp_path)
    plain = repo.save_version(story.id, scene.id, 'draft', DRAFT, [])
    stats = GhostRewriteStats(source_draft_id=plain.id, blocks=1, blocks_written=1, blocks_skipped=0, peeks=0, peek_ms=0,
        pastes_blocked=0, overlap_4gram=0.0, min_block_chars=160)
    rewrite = repo.save_version(story.id, scene.id, 'draft', GHOST, [], ghost_rewrite=stats)
    for before in ('style', 'errors'):
        current = scene.model_copy(update={'stylist_mode': before})
        assert stylist_mode_after(current, rewrite) == 'errors'
        assert stylist_mode_after(current, plain) == before
        assert stylist_mode_after(current, plain, rewrite) == 'errors'  # a Store-edition restore of the rewrite
        assert stylist_mode_after(current, plain, plain) == before


def test_effective_mode(tmp_path):
    _, _, scene = setup(tmp_path)
    assert effective_stylist_mode(scene) == 'style'
    assert effective_stylist_mode(scene.model_copy(update={'stylist_mode': 'errors'})) == 'errors'
    assert effective_stylist_mode(scene.model_copy(update={'outline_mode': True})) == 'errors'


def test_ghost_save_turns_errors_on(tmp_path):
    repo, story, scene = setup(tmp_path)
    source = model_draft(repo, story, scene)
    assert mode(repo, scene) == 'style'
    ghost(repo, scene, source)
    assert mode(repo, scene) == 'errors'


def test_other_saves_keep_the_mode(tmp_path):
    repo, story, scene = setup(tmp_path)
    source = model_draft(repo, story, scene)
    save_manual_draft(repo, scene.id, DRAFT + ' Ручна правка.', repo.get_scene(scene.id).revision)
    assert mode(repo, scene) == 'style'
    ghost(repo, scene, source)
    # the author's own save, a new model draft and a chat draft leave the errors-only mode on (owner decision)
    save_manual_draft(repo, scene.id, GHOST + ' Ще речення.', repo.get_scene(scene.id).revision)
    assert mode(repo, scene) == 'errors'
    model_draft(repo, story, scene, DRAFT + ' Нова модельна чернетка.')
    assert mode(repo, scene) == 'errors'
    from storygen.generation.dependencies import writing_fingerprint
    current = repo.get_scene(scene.id)
    save_manual_draft(repo, scene.id, 'Чернетка з чату про кухню.', current.revision,
        external_origin=ExternalOrigin(client='Claude'),
        expected_context_fingerprint=writing_fingerprint(repo, current), expected_draft_version_id=current.heads['draft'])
    assert mode(repo, scene) == 'errors'


def test_restoring_rewrite_from_history_turns_errors_on(tmp_path):
    repo, story, scene = setup(tmp_path)
    source = model_draft(repo, story, scene)
    rewrite = ghost(repo, scene, source)
    repo.update_scene_stylist_mode(scene.id, 'style', repo.get_scene(scene.id).revision)
    model_draft(repo, story, scene, DRAFT + ' Інша.')
    assert mode(repo, scene) == 'style'
    # the desktop history makes the old version the head again
    repo.set_head(scene.id, 'draft', rewrite.id, repo.get_scene(scene.id).revision)
    assert mode(repo, scene) == 'errors'


def test_store_restore_of_rewrite_turns_errors_on(tmp_path):
    repo, story, scene = setup(tmp_path)
    source = model_draft(repo, story, scene)
    rewrite = ghost(repo, scene, source)
    repo.update_scene_stylist_mode(scene.id, 'style', repo.get_scene(scene.id).revision)
    model_draft(repo, story, scene, DRAFT + ' Інша.')
    # the Store history saves the old text as a new manual draft that names the version it came from
    ref = save_manual_draft(repo, scene.id, GHOST, repo.get_scene(scene.id).revision, restored_from_version_id=rewrite.id)
    assert ref.ghost_rewrite is None and mode(repo, scene) == 'errors'


def test_default_mode_stays_out_of_the_payload(tmp_path):
    repo, story, scene = setup(tmp_path)
    assert 'stylist_mode' not in json.loads(repo.get_scene(scene.id).model_dump_json())
    source = model_draft(repo, story, scene)
    ghost(repo, scene, source)
    assert json.loads(repo.get_scene(scene.id).model_dump_json())['stylist_mode'] == 'errors'


SRC = Path(__file__).resolve().parents[2] / 'src' / 'storygen'


def test_every_outline_transition_has_a_stylist_transition():
    """Each `outline_mode_after` call is followed by its own `stylist_mode_after` call in the same block (cross-review 3)."""
    found = 0
    for path in SRC.rglob('*.py'):
        lines = path.read_text(encoding='utf-8').splitlines()
        for index, line in enumerate(lines):
            if re.search(r'\.outline_mode=outline_mode_after\(', line):
                found += 1
                indent = len(line) - len(line.lstrip())
                block = [l for l in lines[index + 1:index + 5] if len(l) - len(l.lstrip()) == indent]
                assert any(re.search(r'\.stylist_mode=stylist_mode_after\(', l) for l in block), (path.relative_to(SRC).as_posix(), index + 1)
    assert found >= 5


def test_http_switch(tmp_path):
    from fastapi.testclient import TestClient
    from storygen.application.settings import AppSettings
    from storygen.web.app import create_app
    repo, story, scene = setup(tmp_path)
    source = model_draft(repo, story, scene)
    revision = repo.get_scene(scene.id).revision
    url = f'/api/scenes/{scene.id}/stylist-mode'
    with TestClient(create_app(AppSettings(data_dir=tmp_path)), base_url='http://127.0.0.1:8765') as http:
        done = http.put(url, json={'stylist_mode': 'errors', 'expected_revision': revision})
        assert done.status_code == 200, done.text
        assert done.json()['stylist_mode'] == 'errors' and done.json()['revision'] == revision + 1
        # a switch invalidates nothing: the draft head stays current
        assert not repo.get_version(source.id).stale
        same = http.put(url, json={'stylist_mode': 'errors', 'expected_revision': revision + 1})
        assert same.status_code == 200 and same.json()['revision'] == revision + 1
        assert http.put(url, json={'stylist_mode': 'style', 'expected_revision': revision}).status_code == 409
        assert http.put(url, json={'stylist_mode': 'loud', 'expected_revision': revision + 1}).status_code == 422
        back = http.put(url, json={'stylist_mode': 'style', 'expected_revision': revision + 1})
        assert back.status_code == 200 and 'stylist_mode' not in back.json()


def test_accepting_rewrite_after_review_turns_errors_on(tmp_path):
    repo, story, scene = setup(tmp_path)
    source = model_draft(repo, story, scene)
    rewrite = ghost(repo, scene, source)
    repo.update_scene_stylist_mode(scene.id, 'style', repo.get_scene(scene.id).revision)
    model_draft(repo, story, scene, DRAFT + ' Інша.')
    preview = repo.preview_acceptance(scene.id, rewrite.id)
    repo.accept_version(scene.id, rewrite.id, preview.expected_revision, preview.preview_fingerprint)
    assert mode(repo, scene) == 'errors'
