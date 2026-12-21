"""ONBOARDING (spec 2026-12-05 §5): start_run(action='rebuild_memory', until_scene_id) through the real Obscura app."""
import pytest

pytest.importorskip('mcp')

from tests.mcp.test_bridge import call, text  # noqa: E402
from tests.mcp.test_bridge_manuscript import obscura_book  # noqa: E402
from tests.mcp.test_bridge_settings import ok  # noqa: E402


def test_start_run_passes_until(tmp_path):
    app, http, server, story, scenes = obscura_book(tmp_path, ['Перша.', 'Друга.', 'Третя.'])
    arguments = {'story_id': story.id, 'action': 'rebuild_memory', 'until_scene_id': scenes[1].id}
    shown = ok(call(server, 'start_run', arguments))['preview']
    assert shown['ready'] is True, shown['reason']
    assert shown['scene_id'] == scenes[0].id and shown['scenes_count'] == 2 and shown['calls'] == 4  # a retry each
    data = ok(call(server, 'start_run', {**arguments, 'confirm': True, 'plan_fingerprint': shown['plan_fingerprint']}))
    run = app.state.coordinator.get_run(data['run_id'])
    assert run.request.memory_until_scene_id == scenes[1].id
    assert [task['scene_id'] for task in run.tasks] == [scenes[0].id, scenes[1].id]


def test_until_only_for_rebuild_memory(tmp_path):
    app, http, server, story, scenes = obscura_book(tmp_path, ['Перша.'])
    refused = call(server, 'start_run', {'story_id': story.id, 'action': 'memory', 'scene_id': scenes[0].id,
                                         'until_scene_id': scenes[0].id})
    assert refused.is_error and 'until_scene_id' in text(refused)
