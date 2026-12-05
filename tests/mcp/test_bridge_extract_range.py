"""ONBOARDING (spec 2026-12-05 §5): start_run(action='character_extract', from_scene_id, until_scene_id) and the preview route."""
import pytest

pytest.importorskip('mcp')

from tests.mcp.test_bridge import call, text  # noqa: E402
from tests.mcp.test_bridge_character_extract import setup  # noqa: E402
from tests.mcp.test_bridge_settings import ok  # noqa: E402


def test_start_run_passes_range(tmp_path):
    app, http, server, story, scenes = setup(tmp_path, 'obscura')
    arguments = {'story_id': story.id, 'action': 'character_extract', 'group_words': 1000,
                 'from_scene_id': scenes[0].id, 'until_scene_id': scenes[1].id}
    shown = ok(call(server, 'start_run', arguments))['preview']
    assert shown['ready'] is True, shown['reason']
    assert shown['scenes_count'] == 2
    started = ok(call(server, 'start_run', {**arguments, 'confirm': True, 'plan_fingerprint': shown['plan_fingerprint']}))
    run = app.state.coordinator.get_run(started['run_id'])
    assert (run.request.extract_from_scene_id, run.request.extract_until_scene_id) == (scenes[0].id, scenes[1].id)


def test_range_needs_both_ends(tmp_path):
    app, http, server, story, scenes = setup(tmp_path, 'obscura')
    refused = call(server, 'start_run', {'story_id': story.id, 'action': 'character_extract', 'from_scene_id': scenes[0].id})
    assert refused.is_error and 'from_scene_id і until_scene_id' in text(refused)
    preview = http.post(f'/api/stories/{story.id}/character-extract/preview', json={'until_scene_id': scenes[0].id})
    assert preview.status_code == 422


def test_preview_route_range(tmp_path):
    app, http, server, story, scenes = setup(tmp_path, 'obscura')
    data = http.post(f'/api/stories/{story.id}/character-extract/preview',
                     json={'group_words': 1000, 'from_scene_id': scenes[1].id, 'until_scene_id': scenes[2].id}).json()
    assert data['scenes_count'] == 2
