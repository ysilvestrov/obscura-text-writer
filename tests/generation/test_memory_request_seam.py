"""Fact check, PR 0: the memory-stage bundle of `build_context` is pinned whole (refs, fragments, metrics, dependency snapshot,
CAS and fingerprint), so that moving the request's assembly to its own module shows any change. The system text (the prompt) is
stubbed: prompt edits are not this test's subject. `PIN_MEMORY_BUNDLES=1` writes the golden files again."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

import pytest

from storygen.generation import context as context_module
from storygen.generation.context import build_context
from storygen.memory.journal import MemoryJournal
from storygen.memory.reuse import MemoryApprovalRequired
from tests.generation import test_location_details_context as places
from tests.generation import test_memory_stage_narrow as narrow
from tests.generation import test_memory_v4_pipeline as pipeline
from tests.memory.merge_helpers import arc_book
from tests.memory.test_author_reuse import workspace as reuse_workspace
from tests.memory.test_core_review import role as review_role
from tests.memory.test_flashback_memory import flashback_scene
from tests.series.helpers import card, publish_cards
from tests.series.test_series_memory import second_book

GOLDEN = Path(__file__).parent / 'golden'


def first(root):
    repo, _, scene = pipeline.prepared(root)
    return build_context(repo, scene.id, 'memory', pipeline.role())


def later(root):
    repo, scene = narrow.story(root)
    return build_context(repo, scene.id, 'memory', narrow.role())


def narrowed(root):
    repo, scene = narrow.story(root)
    full = build_context(repo, scene.id, 'memory', narrow.role())
    return build_context(repo, scene.id, 'memory', narrow.role(max_input_chars=narrow.chars(full) - 500))


def day_changed(root):
    repo, _, scene = pipeline.two_scenes(root, 'Початок: день 1, 20:00', 'Початок: день 2, 08:00')
    return build_context(repo, scene.id, 'memory', pipeline.role())


def flashback_simple(root):
    repo, _, _, scene, *_ = flashback_scene(root)
    return build_context(repo, scene.id, 'memory', review_role())


def flashback_book(root):
    repo, _, scenes = arc_book(root, 'A B A', [['A', 'B']])
    repo.update_scene_metadata(scenes[2].id, {'flashback': True}, scenes[2].revision)
    return build_context(repo, scenes[2].id, 'memory', review_role())


def series_start(root):
    repo, _, _, scene, _ = second_book(root)
    return build_context(repo, scene.id, 'memory', narrow.role())


def bible(root):
    repo, story, scene = places.memory_ready(root)
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        repo._save_story(db, repo._active_story(db, story.id).model_copy(update={'series_id': story.id, 'series_bible': True}))
    return build_context(repo, scene.id, 'memory', places.role())


def places_and_cards(root):
    repo, _, scene = places.memory_ready(root)
    return build_context(repo, scene.id, 'memory', places.role())


def narrowed_places(root):
    repo, _, scene = places.memory_ready(root, filler=40)
    full = build_context(repo, scene.id, 'memory', narrow.role())
    return build_context(repo, scene.id, 'memory', narrow.role(max_input_chars=narrow.chars(full) - 500))


def approval(root):
    repo, _, scene, *_, role = reuse_workspace(root, True)
    with pytest.raises(MemoryApprovalRequired) as caught:
        build_context(repo, scene.id, 'memory', role)
    return build_context(repo, scene.id, 'memory', role, memory_approval=caught.value.review['fingerprint'])


def custom_v4_prompt(root):
    repo, story, scene = pipeline.prepared(root)
    publish_cards(repo, story, [card('A', 'Анна')])
    return build_context(repo, scene.id, 'memory', pipeline.v4_role(repo, story))


def custom_v4_places(root):
    repo, story, scene = places.memory_ready(root)
    return build_context(repo, scene.id, 'memory', pipeline.v4_role(repo, story))


CASES = (first, later, narrowed, day_changed, flashback_simple, flashback_book, series_start, bible, places_and_cards,
         narrowed_places, approval, custom_v4_prompt, custom_v4_places)


@pytest.fixture
def fixed(monkeypatch):
    """Ids and time are a counter, so that the fingerprint and the dependency snapshot are the same in every run."""
    count = [0]

    def uuid4():
        count[0] += 1
        return UUID(int=count[0] << 64 | 0xABCDEF)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 2, tzinfo=tz or timezone.utc)

    real = context_module.stage_system_text
    monkeypatch.setattr('storygen.domain.uuid4', uuid4)
    monkeypatch.setattr('storygen.domain.datetime', Clock)

    def stub(*args):
        real(*args)  # it adds the custom prompt to refs
        return 'SYSTEM'
    monkeypatch.setattr(context_module, 'stage_system_text', stub)
    return lambda: count.__setitem__(0, 0)


def dump(bundle):
    return json.dumps(bundle.model_dump(mode='json'), ensure_ascii=False, indent=1) + '\n'


@pytest.mark.parametrize('case', CASES, ids=lambda case: case.__name__)
def test_memory_bundle_is_pinned(case, tmp_path, fixed):
    got = dump(case(tmp_path / 'one'))
    fixed()
    assert dump(case(tmp_path / 'two')) == got, 'the pinned bundle must not depend on the run'
    path = GOLDEN / f'memory_bundle_{case.__name__}.json'
    if os.environ.get('PIN_MEMORY_BUNDLES'):
        path.write_text(got, encoding='utf-8', newline='\n')
        pytest.skip('golden file written')
    assert got == path.read_text(encoding='utf-8')


def parts_of(repo, scene_id, past, wire=5):
    from storygen.generation.memory_request import memory_stage_parts
    view = repo.context_view(repo.get_scene(scene_id).story_id)
    scene = view.get_scene(scene_id)
    story = view.get_story(scene.story_id)
    return memory_stage_parts(view, story, scene, view.list_scenes(story.id), past, wire=wire)


def test_parts_are_built_from_the_given_past(tmp_path):
    repo, scene = narrow.story(tmp_path)
    parts = parts_of(repo, scene.id, MemoryJournal())
    assert json.loads(parts.fragments['expected_source_prose_ids']) == [scene.heads['prose']]
    assert MemoryJournal.model_validate_json(parts.fragments['previous_memory']) == MemoryJournal()
    assert parts.metrics['event_count'] == 0 and 'Борис тримає річ' not in '\n'.join(parts.sections)


def test_only_a_flashback_of_short_prose_has_no_narrower(tmp_path):
    repo, _, _, scene, journal, _ = flashback_scene(tmp_path / 'simple')
    assert parts_of(repo, scene.id, journal).narrower is None
    repo, scene = narrow.story(tmp_path / 'plain')
    assert parts_of(repo, scene.id, MemoryJournal()).narrower is not None
