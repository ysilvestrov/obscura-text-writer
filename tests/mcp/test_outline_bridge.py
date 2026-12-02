"""SCENE-OUTLINE-S09: the outline through the MCP bridge — start_run(draft_variant='outline'), and get_scene_text tells an
outline head and outline mode apart (spec §5). No provider calls: readiness is stubbed where a ready run is needed."""
import json

import pytest

pytest.importorskip('mcp')

from storygen.domain import SceneCreate, StoryCreate  # noqa: E402
from storygen.generation import readiness  # noqa: E402
from storygen.mcp.bridge import AUTHOR_RUNS, build_server  # noqa: E402
from storygen.web.bridge_marker import CHAT_WRITES  # noqa: E402

from tests.mcp.test_bridge import call, obscura, text  # noqa: E402
from tests.mcp.test_bridge_manuscript import author_mode  # noqa: E402
from tests.mcp.test_bridge_runs import READY, setup  # noqa: E402
from tests.mcp.test_bridge_settings import ok  # noqa: E402

OUTLINE_NOTE = 'Конспект пише вбудований промпт'


@pytest.fixture
def ready(monkeypatch):
    def preview(_repo, request, *_args, **_kw):
        outline = getattr(request, 'draft_variant', None) == 'outline'
        return {**READY, 'warnings': [OUTLINE_NOTE] if outline else []}
    monkeypatch.setattr(readiness, 'preview', preview)


def outline_head(repo, scene):
    ref = repo.save_version(scene.story_id, scene.id, 'draft', 'Пункт один.\n\nПункт два.', [], source_run_id='run-x', draft_form='outline')
    repo.set_head(scene.id, 'draft', ref.id, repo.get_scene(scene.id).revision)
    return ref


@pytest.mark.req('SCENE-OUTLINE')
def test_start_run_outline_preview_and_run(tmp_path, ready):
    app, repo, story, scene, server = setup(tmp_path)
    args = {'story_id': story.id, 'action': 'draft', 'scene_id': scene.id}
    shown = ok(call(server, 'start_run', {**args, 'draft_variant': 'outline'}))
    assert shown['started'] is False and OUTLINE_NOTE in shown['preview']['warnings']
    assert OUTLINE_NOTE not in ok(call(server, 'start_run', args))['preview']['warnings']
    started = ok(call(server, 'start_run', {**args, 'draft_variant': 'outline', 'confirm': True}))
    run = app.state.coordinator.get_run(started['run_id'])
    assert run.request.stage == 'draft' and run.request.draft_variant == 'outline'
    prose = ok(call(server, 'start_run', {**args, 'confirm': True}))
    assert app.state.coordinator.get_run(prose['run_id']).request.draft_variant is None


@pytest.mark.req('SCENE-OUTLINE')
def test_start_run_variant_only_for_draft(tmp_path, ready):
    app, repo, story, scene, server = setup(tmp_path)
    refused = call(server, 'start_run', {'story_id': story.id, 'action': 'edit', 'scene_id': scene.id, 'draft_variant': 'outline'})
    assert refused.is_error and 'Варіант конспекту — лише для етапу чернетки' in text(refused)
    prose = call(server, 'start_run', {'story_id': story.id, 'action': 'brief', 'scene_id': scene.id, 'draft_variant': 'prose'})
    assert prose.is_error and 'Варіант конспекту — лише для етапу чернетки' in text(prose)
    unknown = call(server, 'start_run', {'story_id': story.id, 'action': 'draft', 'scene_id': scene.id, 'draft_variant': 'poem'})
    assert unknown.is_error
    assert app.state.coordinator.list_runs() == []


@pytest.mark.req('SCENE-OUTLINE')
def test_get_scene_text_shows_outline(tmp_path):
    app, repo, story, scene, server = setup(tmp_path)
    before = json.loads(text(call(server, 'get_scene_text', {'scene_id': scene.id, 'material': 'draft'})))
    assert before['draft_form'] is None and before['outline_mode'] is False
    outline_head(repo, scene)
    draft = json.loads(text(call(server, 'get_scene_text', {'scene_id': scene.id, 'material': 'draft'})))
    assert draft['draft_form'] == 'outline' and draft['outline_mode'] is True
    plan = json.loads(text(call(server, 'get_scene_text', {'scene_id': scene.id, 'material': 'plan'})))
    assert 'draft_form' not in plan and plan['outline_mode'] is True


@pytest.mark.req('SCENE-OUTLINE')
def test_chat_save_over_outline_resets_mode(tmp_path):
    app, http = obscura(tmp_path)
    repo = app.state.repo
    story = repo.create_story(StoryCreate(title='Маяк'))
    scene = repo.create_scene(story.id, SceneCreate(title='Лист', beats='Анна знаходить лист.'))
    outline_head(repo, scene)
    server = build_server(http, client_name='Claude Code')
    context = http.get(f'/api/scenes/{scene.id}/writing-context').json()
    draft = json.loads(text(call(server, 'get_scene_text', {'scene_id': scene.id, 'material': 'draft'})))
    assert draft['draft_form'] == 'outline'
    saved = call(server, 'save_draft', {'scene_id': scene.id, 'text': 'Анна відчинила скриньку.', 'expected_revision': context['revision'],
                                        'context_fingerprint': context['context_fingerprint'], 'draft_version_id': draft['version_id']})
    assert not saved.is_error, text(saved)
    after = json.loads(text(call(server, 'get_scene_text', {'scene_id': scene.id, 'material': 'draft'})))
    assert after['draft_form'] is None and after['outline_mode'] is False


@pytest.mark.req('SCENE-OUTLINE')
@pytest.mark.parametrize('mode, refusal', [('chat', CHAT_WRITES), ('author', AUTHOR_RUNS)])
def test_outline_refused_in_chat_and_author_modes(tmp_path, ready, mode, refusal):
    app, repo, story, scene, server = setup(tmp_path)
    author_mode(app, story, mode)
    args = {'story_id': story.id, 'action': 'draft', 'scene_id': scene.id}
    plain = call(server, 'start_run', args)
    outline = call(server, 'start_run', {**args, 'draft_variant': 'outline'})
    assert plain.is_error and outline.is_error
    assert refusal in text(outline) and text(outline) == text(plain)
    assert app.state.coordinator.list_runs() == []


@pytest.mark.req('SCENE-OUTLINE')
@pytest.mark.parametrize('heads,status,expected', [
    ({'brief': 'b', 'draft': 'd'}, {'draft_form': 'outline'}, 'outline'),
    ({'brief': 'b', 'draft': 'd', 'prose': 'p'}, {'draft_form': 'outline', 'prose': 'current'}, 'prose'),
    ({'brief': 'b', 'draft': 'd'}, {}, 'draft'),
    ({'brief': 'b', 'draft': 'd'}, None, 'draft'),
    ({'brief': 'b', 'draft': 'd', 'prose': 'p'}, {'draft_form': 'outline', 'validity': 'unchecked'}, 'needs_review'),
])
def test_scene_state_names_an_outline_like_the_web(heads, status, expected):
    """SCENE-OUTLINE-S11: get_story says «outline» for an outline draft head without prose, as the scene list does."""
    from storygen.mcp.bridge import scene_state
    assert scene_state({'heads': heads}, status) == expected


@pytest.mark.req('SCENE-OUTLINE')
def test_get_story_reports_outline_state(tmp_path):
    app, repo, story, scene, server = setup(tmp_path)
    outline_head(repo, scene)
    data = ok(call(server, 'get_story', {'story_id': story.id}))
    assert {s['id']: s['state'] for s in data['scenes']} == {scene.id: 'outline'}
