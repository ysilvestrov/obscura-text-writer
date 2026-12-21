"""Freshness of a draft and of accepted memory while a memory carry is stopped (the spec sections come with the harness plan)."""

from storygen.generation.dependencies import save_manual_prose
import pytest

from storygen.authoring.blueprints import save_role_settings
from storygen.dependency_models import DependencyChange, MemoryReuseApproval
from storygen.domain import new_id
from storygen.generation.dependencies import save_manual_prose
from storygen.generation.readiness import pending_preview, preview
from storygen.memory.carry import CARRY_BLOCKED, CARRY_PENDING
from storygen.providers.models import ProviderSettings, RoleSettings
from storygen.run_models import Run, RunRequest
from storygen.storage.link_decisions import decide_link
from storygen.storage.links import link_state, scene_links
from storygen.storage.snapshots import compare_snapshot, freshness
from tests.memory.test_memory_carry import failed_book, new_memory, run_carries
from tests.generation.test_readiness_resume_cost import stored_run, task
from tests.storage.test_links import book


def approve_links(repo, story, scenes):
    """The author approves the brief and prose links of scenes 2 and 3."""
    for scene in scenes[1:3]:
        for link in ('brief', 'prose'):
            fingerprint = scene_links(repo.context_view(story.id), scene.id)[link].fingerprint
            decide_link(repo, scene.id, link, 'approve', fingerprint)


def stopped_book(tmp_path):
    """Four scenes; the carry has stopped; the author approved the brief and prose links of scenes 2 and 3."""
    repo, story, scenes = failed_book(tmp_path, 4)
    run_carries(repo, story.id)
    approve_links(repo, story, scenes)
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
    old_brief = repo.get_scene(scenes[3].id).heads['brief']
    new_memory(repo, scenes[2])
    reasons = draft_reasons(repo, story, scenes[3])
    assert [(r.reason, r.version_id) for r in reasons] == [('selector_changed', None), ('source_stale', old_brief)]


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


def carry_book(tmp_path, stopped, edit_mode):
    """Four scenes with the carry queued (new memory of scene 1) or stopped; the editor role works in `edit_mode`."""
    if stopped:
        repo, story, scenes = stopped_book(tmp_path)
    else:
        repo, story, scenes = failed_book(tmp_path, 4)
        approve_links(repo, story, scenes)
    role = RoleSettings(provider=ProviderSettings(model='editor'), edit_mode=edit_mode)
    save_role_settings(repo, story.id, 'editor', role, repo.get_story(story.id).revision)
    return repo, story, scenes


def editor_request(story, scene, way):
    if way == 'edit_loop':
        return RunRequest(story_id=story.id, scene_id=scene.id, mode='edit_loop')
    return RunRequest(story_id=story.id, scene_id=scene.id, mode='stage', stage='edit')


@pytest.mark.parametrize('stopped', [False, True])
@pytest.mark.parametrize('way', ['stage', 'edit_loop'])
@pytest.mark.parametrize('edit_mode', ['diff', 'patches'])
def test_errors_only_editors_ignore_the_carry(tmp_path, edit_mode, way, stopped):
    repo, story, scenes = carry_book(tmp_path, stopped, edit_mode)
    result = preview(repo, editor_request(story, scenes[3], way))
    assert (result['ready'], result['reason'], result.get('reason_code')) == (True, None, None)


@pytest.mark.parametrize('way', ['stage', 'edit_loop'])
def test_the_prose_editor_still_waits_for_a_moving_carry(tmp_path, way):
    repo, story, scenes = carry_book(tmp_path, False, 'prose')
    result = preview(repo, editor_request(story, scenes[3], way))
    assert (result['ready'], result['reason'], result['reason_code']) == (False, CARRY_PENDING, 'carry_pending')


@pytest.mark.parametrize('way', ['stage', 'edit_loop'])
def test_the_prose_editor_still_waits_for_a_stopped_carry(tmp_path, way):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    result = preview(repo, editor_request(story, scenes[3], way))
    assert (result['ready'], result['reason'], result['reason_code']) == (
        False, CARRY_BLOCKED.replace('{p0}', scenes[1].title), 'carry_blocked')


@pytest.mark.parametrize('way', ['stage', 'edit_loop'])
def test_an_errors_only_scene_of_a_prose_story_ignores_the_carry(tmp_path, way):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    repo.update_scene_stylist_mode(scenes[3].id, 'errors', repo.get_scene(scenes[3].id).revision)
    result = preview(repo, editor_request(story, scenes[3], way))
    assert (result['ready'], result['reason'], result.get('reason_code')) == (True, None, None)


@pytest.mark.parametrize('editor_loop', [False, True])
def test_resuming_a_scene_run_at_its_editor_still_waits(tmp_path, editor_loop):
    repo, story, scenes = carry_book(tmp_path, True, 'diff')
    request = RunRequest(story_id=story.id, scene_id=scenes[3].id, mode='scene', edit_workflow='loop' if editor_loop else 'single')
    extra = {'editor_loop': True} if editor_loop else {}
    run = stored_run(repo, story, request, [task('edit', scenes[3], **extra)], 0, 'failed')
    result = pending_preview(repo, run)
    assert (result['ready'], result['reason'], result['reason_code']) == (
        False, CARRY_BLOCKED.replace('{p0}', scenes[1].title), 'carry_blocked')


def test_resuming_a_diff_loop_ignores_the_carry(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'diff')
    request = editor_request(story, scenes[3], 'edit_loop').model_copy(update={'edit_pass_limit': 2})
    run = stored_run(repo, story, request, [], 0, 'failed')
    result = pending_preview(repo, run)
    assert (result['ready'], result['reason'], result.get('reason_code')) == (True, None, None)


def loop_progress(repo, scene, **extra):
    """The saved progress of an edit loop over the draft of the scene (a fresh base), no pass done yet."""
    scene = repo.get_scene(scene.id)
    draft, prose = scene.heads['draft'], scene.heads['prose']
    return {'base_version_id': draft, 'current_version_id': draft, 'scene_revision': scene.revision, 'seen_hashes': [],
            'candidate_version_ids': [], 'target_cas': {'scene_id': scene.id, 'head': 'prose', 'version_id': prose,
                                                        'head_revision': scene.head_revisions.get('prose', 0)}, **extra}


def loop_run(repo, story, scene, progress):
    request = RunRequest(story_id=story.id, scene_id=scene.id, mode='edit_loop', edit_pass_limit=2)
    run = Run(id=new_id(), story_id=story.id, request_id='resume', request=request, state='failed', tasks=[], editor_loop=progress)
    repo.enqueue_run(run)
    return run


PROPOSAL_WAITS = 'Спершу прийміть підсумкові правки; нових викликів не потрібно'


def test_a_prose_loop_with_passes_left_waits_for_a_stopped_carry(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    run = loop_run(repo, story, scenes[3], loop_progress(repo, scenes[3]))
    result = pending_preview(repo, run)
    assert (result['ready'], result['reason'], result['reason_code']) == (
        False, CARRY_BLOCKED.replace('{p0}', scenes[1].title), 'carry_blocked')


def test_a_prose_loop_with_a_waiting_proposal_keeps_its_own_refusal(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    run = loop_run(repo, story, scenes[3], loop_progress(repo, scenes[3], proposal_attempt_id='attempt'))
    result = pending_preview(repo, run)
    assert (result['ready'], result['reason'], result.get('reason_code')) == (False, PROPOSAL_WAITS, None)


def test_a_finished_prose_loop_needs_no_carry(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    run = loop_run(repo, story, scenes[3], loop_progress(repo, scenes[3], stop_reason='no_changes'))
    result = pending_preview(repo, run)
    assert (result['ready'], result['calls'], result.get('reason_code')) == (True, 0, None)


def test_a_diff_loop_with_passes_left_ignores_a_stopped_carry(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'diff')
    run = loop_run(repo, story, scenes[3], loop_progress(repo, scenes[3]))
    result = pending_preview(repo, run)
    assert (result['ready'], result['reason'], result.get('reason_code')) == (True, None, None)


def test_a_scene_run_at_a_finished_editor_loop_needs_no_carry(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'diff')
    request = RunRequest(story_id=story.id, scene_id=scenes[3].id, mode='scene', edit_workflow='loop', edit_pass_limit=2)
    run = Run(id=new_id(), story_id=story.id, request_id='resume', request=request, state='failed',
              tasks=[task('edit', scenes[3], editor_loop=True)], editor_loops={'0': loop_progress(repo, scenes[3], stop_reason='no_changes')})
    repo.enqueue_run(run)
    result = pending_preview(repo, run)
    assert (result['ready'], result['reason'], result['calls'], result.get('reason_code')) == (True, None, 2, None)  # as before the carry rule: the tail is priced at the pass limit
