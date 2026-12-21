"""Freshness of a draft and of accepted memory while a memory carry is stopped (the spec sections come with the harness plan)."""

from storygen.generation.dependencies import save_manual_prose
from storygen.dependency_models import DependencyChange, MemoryReuseApproval
from storygen.storage.link_decisions import decide_link
from storygen.storage.links import link_state, scene_links
from storygen.storage.snapshots import compare_snapshot, freshness
from tests.memory.test_memory_carry import failed_book, new_memory, run_carries
from tests.storage.test_links import book


def stopped_book(tmp_path):
    """Four scenes; the carry has stopped; the author approved the brief and prose links of scenes 2 and 3."""
    repo, story, scenes = failed_book(tmp_path, 4)
    run_carries(repo, story.id)
    for scene in scenes[1:3]:
        for link in ('brief', 'prose'):
            fingerprint = scene_links(repo.context_view(story.id), scene.id)[link].fingerprint
            decide_link(repo, scene.id, link, 'approve', fingerprint)
    return repo, story, scenes


def draft_reasons(repo, story, scene):
    view = repo.context_view(story.id)
    return freshness(view, view.get_scene(scene.id).heads['draft']).reasons


def test_draft_stays_fresh_while_its_memory_waits_for_the_carry(tmp_path):
    repo, story, scenes = stopped_book(tmp_path)
    assert link_state(repo.context_view(story.id), scenes[2].id, 'memory').reason == 'carry_pending'
    assert link_state(repo.context_view(story.id), scenes[1].id, 'memory').reason == 'carry_failed'
    assert draft_reasons(repo, story, scenes[3]) == []


def test_draft_with_a_changed_input_stays_stale_behind_the_carry(tmp_path):
    repo, story, scenes = stopped_book(tmp_path)
    reasons = draft_reasons(repo, story, scenes[2])
    assert [(r.reason, r.selector.kind, r.selector.field) for r in reasons] == [('selector_changed', 'head', 'memory')]


def test_draft_goes_stale_when_the_previous_memory_is_new(tmp_path):
    repo, story, scenes = book(tmp_path, 4)
    new_memory(repo, scenes[2])
    reasons = draft_reasons(repo, story, scenes[3])
    assert [(r.reason, getattr(r.selector, 'field', None)) for r in reasons] == [
        ('selector_changed', 'memory'), ('source_stale', None)]


def test_new_prose_behind_the_stop_still_makes_the_next_draft_stale(tmp_path):
    repo, story, scenes = stopped_book(tmp_path)
    old_prose = repo.get_scene(scenes[2].id).heads['prose']
    save_manual_prose(repo, scenes[2].id, 'Новий текст.', repo.get_scene(scenes[2].id).revision)
    reasons = draft_reasons(repo, story, scenes[3])
    assert [(r.reason, r.version_id) for r in reasons] == [('selector_changed', None), ('source_stale', old_prose)]


def stale_memory_snapshot(repo, story, scenes, provenance):
    """A prose-edit snapshot of scene 4 that relies on the stale memory of scene 3, with the given reuse provenance."""
    view = repo.context_view(story.id)
    snapshot = view.peek_version(view.get_scene(scenes[3].id).heads['draft']).dependency_snapshot
    memory_id = view.get_scene(scenes[2].id).heads['memory']
    return memory_id, snapshot.model_copy(update={
        'scope': 'prose_edit', 'selectors': [], 'refs': {memory_id: view.peek_version(memory_id).sha256},
        'ref_baselines': {memory_id: snapshot.ref_baselines.get(memory_id)},
        'accepted_stale_prose_ids': [], 'accepted_stale_memory_ids': [memory_id], 'memory_provenance': provenance})


def reuse_approval(scenes, memory_id):
    return MemoryReuseApproval(fingerprint='a' * 64, scene_id=scenes[3].id, memory_id=memory_id, memory_scene_number=3,
                               source_prose_ids=[], current_source_prose_ids=[], changed_version_count=0,
                               changed_text_count=0, risk=False)


def test_accepted_stale_memory_is_valid_for_a_prose_edit(tmp_path):
    repo, story, scenes = stopped_book(tmp_path)
    memory_id = repo.context_view(story.id).get_scene(scenes[2].id).heads['memory']
    _, snapshot = stale_memory_snapshot(repo, story, scenes, [reuse_approval(scenes, memory_id)])
    assert compare_snapshot(repo.context_view(story.id), snapshot) == []


def test_stale_memory_without_provenance_is_refused_for_a_prose_edit(tmp_path):
    repo, story, scenes = stopped_book(tmp_path)
    memory_id, snapshot = stale_memory_snapshot(repo, story, scenes, [])
    assert compare_snapshot(repo.context_view(story.id), snapshot) == [
        DependencyChange(version_id=memory_id, reason='source_stale')]
