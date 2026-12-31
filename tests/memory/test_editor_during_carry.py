"""EDITOR-CARRY: the editor of a scene behind a moving or a stopped memory carry."""

import json

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from storygen.application.chat_stages import stage_result, stage_task
from storygen.application.settings import AppSettings
from storygen.application.statistics import scene_statistics
from storygen.authoring.blueprints import save_role_settings
from storygen.characters.extract_plan import NO_BUDGET_LIMIT
from storygen.dependency_models import DependencyChange, MemoryReuseApproval
from storygen.domain import ExternalOrigin, RevisionConflict, SceneCreate, StorageCorruption, new_id, now
from storygen.generation.context import STALE_LINK, build_context
from storygen.generation.copyedit_review import copyedit_preview, select_copyedits
from storygen.generation.dependencies import save_manual_draft, save_manual_prose
from storygen.generation.editor_loop import context as loop_context
from storygen.generation.readiness import pending_preview, preview
from storygen.generation.worker import RunCoordinator
from storygen.generation.editor_loop import model_attempts
from storygen.memory import reuse
from storygen.memory.carry import CARRY_BLOCKED, CARRY_PENDING, carry_blocks, carry_refused
from storygen.memory.journal import MemoryJournal, _add_event, _change_event
from storygen.memory.previous import MERGE_REQUIRED
from storygen.memory.service import save_scene_memory
from storygen.providers.models import ProviderSettings, RoleSettings
from storygen.providers.streaming import GenerationEvent
from storygen.run_models import Run, RunRequest
from storygen.storage.book_structure import put_structure
from storygen.storage.editor_loop_store import publish_unchanged_prose
from storygen.storage.link_decisions import decide_link, invalidate_links
from storygen.storage.link_records import InvalidationReason, LinkVerdict, write_verdict
from storygen.storage.links import link_state, scene_links
from storygen.storage.memory_merges import merge_point, merge_state, read_merge, save_merge
from storygen.storage.repository import Repository
from storygen.storage.snapshots import compare_snapshot, freshness
from storygen.web.app import create_app
from storygen.web.localization import diagnostic
from tests.memory.merge_helpers import QUOTE as ARC_QUOTE, arc_book, fact, save_scene_journal
from tests.memory.test_core_review import role as writing_role
from tests.memory.test_memory_carry import carry_runs, failed_book, journal_of, memory_on_previous, new_memory, run_carries
from tests.generation.test_clothing_same_day import HINT, role as clothing_role, three_scenes, with_brief
from tests.generation.test_readiness_resume_cost import stored_run, task
from tests.link_helpers import approve_links as approve_all, marker_of
from tests.storage.test_links import book


def approve_links(repo, story, scenes):
    """The author approves the brief and prose links of scenes 2 and 3."""
    for scene in scenes[1:3]:
        for link in ('brief', 'prose'):
            fingerprint = scene_links(repo.context_view(story.id), scene.id)[link].fingerprint
            decide_link(repo, scene.id, link, 'approve', fingerprint, marker_of(repo, scene.id, link))


def stopped_book(tmp_path):
    """Four scenes; the carry has stopped; the author approved the brief and prose links of scenes 2 and 3."""
    repo, story, scenes = failed_book(tmp_path, 4)
    run_carries(repo, story.id)
    approve_links(repo, story, scenes)
    return repo, story, scenes


def draft_reasons(repo, story, scene):
    view = repo.context_view(story.id)
    return freshness(view, view.get_scene(scene.id).heads['draft']).reasons


@pytest.mark.req('EDITOR-CARRY')
def test_draft_stays_fresh_while_its_memory_waits_for_the_carry(tmp_path):
    repo, story, scenes = stopped_book(tmp_path)
    assert link_state(repo.context_view(story.id), scenes[2].id, 'memory').reason == 'carry_pending'
    assert link_state(repo.context_view(story.id), scenes[1].id, 'memory').reason == 'carry_failed'
    assert draft_reasons(repo, story, scenes[3]) == []


@pytest.mark.req('EDITOR-CARRY')
def test_draft_with_a_changed_input_stays_stale_behind_the_carry(tmp_path):
    repo, story, scenes = stopped_book(tmp_path)
    reasons = draft_reasons(repo, story, scenes[2])
    assert [(r.reason, r.selector.kind, r.selector.field) for r in reasons] == [('selector_changed', 'head', 'memory')]


@pytest.mark.req('EDITOR-CARRY')
def test_draft_goes_stale_when_the_previous_memory_is_new(tmp_path):
    repo, story, scenes = book(tmp_path, 4)
    old_brief = repo.get_scene(scenes[3].id).heads['brief']
    new_memory(repo, scenes[2])
    reasons = draft_reasons(repo, story, scenes[3])
    assert [(r.reason, r.version_id) for r in reasons] == [('selector_changed', None), ('source_stale', old_brief)]


@pytest.mark.req('EDITOR-CARRY')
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


@pytest.mark.req('EDITOR-CARRY')
def test_accepted_stale_memory_is_valid_for_a_prose_edit(tmp_path):
    repo, story, scenes = stopped_book(tmp_path)
    memory_id = repo.context_view(story.id).get_scene(scenes[2].id).heads['memory']
    _, snapshot = stale_memory_snapshot(repo, story, scenes, [reuse_approval(scenes, memory_id)])
    assert compare_snapshot(repo.context_view(story.id), snapshot) == []


@pytest.mark.req('EDITOR-CARRY')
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


@pytest.mark.req('EDITOR-CARRY')
@pytest.mark.parametrize('stopped', [False, True])
@pytest.mark.parametrize('way', ['stage', 'edit_loop'])
@pytest.mark.parametrize('edit_mode', ['diff', 'patches'])
def test_errors_only_editors_ignore_the_carry(tmp_path, edit_mode, way, stopped):
    repo, story, scenes = carry_book(tmp_path, stopped, edit_mode)
    result = preview(repo, editor_request(story, scenes[3], way))
    assert (result['ready'], result['reason'], result.get('reason_code')) == (True, None, None)


@pytest.mark.req('EDITOR-CARRY')
@pytest.mark.parametrize('way', ['stage', 'edit_loop'])
def test_the_prose_editor_still_waits_for_a_moving_carry(tmp_path, way):
    repo, story, scenes = carry_book(tmp_path, False, 'prose')
    result = preview(repo, editor_request(story, scenes[3], way))
    assert (result['ready'], result['reason'], result['reason_code']) == (False, CARRY_PENDING, 'carry_pending')


@pytest.mark.req('EDITOR-CARRY')
@pytest.mark.parametrize('way', ['stage', 'edit_loop'])
def test_an_errors_only_scene_of_a_prose_story_ignores_the_carry(tmp_path, way):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    repo.update_scene_stylist_mode(scenes[3].id, 'errors', repo.get_scene(scenes[3].id).revision)
    result = preview(repo, editor_request(story, scenes[3], way))
    assert (result['ready'], result['reason'], result.get('reason_code')) == (True, None, None)


@pytest.mark.req('EDITOR-CARRY')
@pytest.mark.parametrize('edit_mode', ['diff', 'prose'])
@pytest.mark.parametrize('editor_loop', [False, True])
def test_resuming_a_scene_run_at_its_editor_still_waits(tmp_path, editor_loop, edit_mode):
    repo, story, scenes = carry_book(tmp_path, True, edit_mode)
    request = RunRequest(story_id=story.id, scene_id=scenes[3].id, mode='scene', edit_workflow='loop' if editor_loop else 'single')
    extra = {'editor_loop': True} if editor_loop else {}
    run = stored_run(repo, story, request, [task('edit', scenes[3], **extra)], 0, 'failed')
    result = pending_preview(repo, run)
    assert (result['ready'], result['reason'], result['reason_code']) == (
        False, CARRY_BLOCKED.replace('{p0}', scenes[1].title), 'carry_blocked')


@pytest.mark.req('EDITOR-CARRY')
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


@pytest.mark.req('EDITOR-CARRY')
def test_a_prose_loop_without_a_consent_is_not_resumed_behind_a_stopped_carry(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    run = loop_run(repo, story, scenes[3], loop_progress(repo, scenes[3]))
    result = pending_preview(repo, run)
    assert (result['ready'], result['reason'], result.get('reason_code'), 'can_confirm' in result) == (False, START_AGAIN, None, False)


@pytest.mark.req('EDITOR-CARRY')
def test_a_prose_loop_with_a_waiting_proposal_keeps_its_own_refusal(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    run = loop_run(repo, story, scenes[3], loop_progress(repo, scenes[3], proposal_attempt_id='attempt'))
    result = pending_preview(repo, run)
    assert (result['ready'], result['reason'], result.get('reason_code')) == (False, PROPOSAL_WAITS, None)


@pytest.mark.req('EDITOR-CARRY')
def test_a_finished_prose_loop_needs_no_carry(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    run = loop_run(repo, story, scenes[3], loop_progress(repo, scenes[3], stop_reason='no_changes'))
    result = pending_preview(repo, run)
    assert (result['ready'], result['calls'], result.get('reason_code')) == (True, 0, None)


@pytest.mark.req('EDITOR-CARRY')
def test_a_diff_loop_with_passes_left_ignores_a_stopped_carry(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'diff')
    run = loop_run(repo, story, scenes[3], loop_progress(repo, scenes[3]))
    result = pending_preview(repo, run)
    assert (result['ready'], result['reason'], result.get('reason_code')) == (True, None, None)


@pytest.mark.req('EDITOR-CARRY')
def test_a_scene_run_at_a_finished_editor_loop_needs_no_carry(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'diff')
    request = RunRequest(story_id=story.id, scene_id=scenes[3].id, mode='scene', edit_workflow='loop', edit_pass_limit=2)
    run = Run(id=new_id(), story_id=story.id, request_id='resume', request=request, state='failed',
              tasks=[task('edit', scenes[3], editor_loop=True)], editor_loops={'0': loop_progress(repo, scenes[3], stop_reason='no_changes')})
    repo.enqueue_run(run)
    result = pending_preview(repo, run)
    assert (result['ready'], result['reason'], result['calls'], result.get('reason_code')) == (True, None, 2, None)  # as before the carry rule: the tail is priced at the pass limit


# The consent of a separate prose edit (design §4, §5).
NEEDS_CONSENT = 'Попередня пам’ять потребує авторського підтвердження'
CHANGED = 'Дані змінилися після підтвердження пам’яті; перегляньте їх заново'
START_AGAIN = 'Пам’ять попередніх сцен змінилася; запустіть редактора заново'
BRIEF_UNCHECKED = ('Сцена «{p0}»: завдання не перевірено проти плану й пам’яті попередньої сцени — '
                   'затвердьте завдання або оновіть його')
EDITED = 'Олена тихо увійшла до нової бібліотеки.'


class Editor:
    """Answers the calls with `answers` in order; keeps the context of every call."""
    def __init__(self, *answers):
        self.answers = list(answers)
        self.contexts = []

    def stream(self, context, cancel):
        self.contexts.append(context)
        yield from self.answers.pop(0)()


def edited():
    yield GenerationEvent(type='delta', text=EDITED)
    yield GenerationEvent(type='terminal', finish_reason='stop')


def fix_the_stop(repo, story, scenes):
    """The author writes a new memory of scene 2, and the carry reaches the end."""
    memory_on_previous(repo, scenes[1], keep=lambda event: event.operation == 'add')
    run_carries(repo, story.id)


def fingerprint_of(repo, story, scene):
    return reuse.editor_memory_review(repo.context_view(story.id), scene.id)['fingerprint']


def approved_request(repo, story, scene):
    return RunRequest(story_id=story.id, scene_id=scene.id, mode='stage', stage='edit',
                      memory_approval=fingerprint_of(repo, story, scene))


def one_run(coordinator, monkeypatch):
    """The worker loop itself, for the one run in the queue."""
    execute = coordinator._execute

    def last(id):
        coordinator.shutdown.set()
        execute(id)
    monkeypatch.setattr(coordinator, '_execute', last)
    coordinator.lock.__enter__()
    coordinator._loop()


@pytest.mark.req('EDITOR-CARRY')
def test_the_prose_editor_offers_the_old_memory_behind_a_stopped_carry(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    result = preview(repo, editor_request(story, scenes[3], 'stage'))
    assert (result['ready'], result['can_confirm'], result['reason'], result['carry_blocked_scene']) == (
        False, True, NEEDS_CONSENT, scenes[1].title)
    assert result['memory_review']['memory_id'] == repo.get_scene(scenes[2].id).heads['memory']
    assert (result['calls'], result['auto_retries'], result.get('reason_code')) == (2, 1, None)
    assert result['cost'] == {'per_call_usd': None, 'total_usd': None, 'typical_usd': None, 'reason': None}  # a local model has no price


@pytest.mark.req('EDITOR-CARRY')
def test_the_right_consent_makes_the_prose_editor_ready(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    result = preview(repo, approved_request(repo, story, scenes[3]))
    assert (result['ready'], result['reason'], 'can_confirm' in result) == (True, None, False)


@pytest.mark.req('EDITOR-CARRY')
def test_a_wrong_consent_is_refused(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    request = editor_request(story, scenes[3], 'stage').model_copy(update={'memory_approval': '0' * 64})
    result = preview(repo, request)
    assert (result['ready'], result['reason'], 'can_confirm' in result) == (False, CHANGED, False)


@pytest.mark.req('EDITOR-CARRY')
def test_an_unneeded_consent_is_refused(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    request = approved_request(repo, story, scenes[3])
    fix_the_stop(repo, story, scenes)
    result = preview(repo, request)
    assert (result['ready'], result['reason'], 'can_confirm' in result) == (False, CHANGED, False)


@pytest.mark.req('EDITOR-CARRY')
def test_a_consent_outside_a_carry_is_refused_even_when_its_fingerprint_fits(tmp_path):
    repo, story, scenes = book(tmp_path, 2)
    save_role_settings(repo, story.id, 'editor', RoleSettings(provider=ProviderSettings(model='editor')), repo.get_story(story.id).revision)
    save_manual_prose(repo, scenes[0].id, 'Новий текст.', repo.get_scene(scenes[0].id).revision)
    result = preview(repo, approved_request(repo, story, scenes[1]))
    assert (result['ready'], result['reason'], 'can_confirm' in result) == (False, CHANGED, False)


@pytest.mark.req('EDITOR-CARRY')
@pytest.mark.parametrize('edit_mode', ['diff', 'patches'])
def test_a_consent_for_an_editor_without_memory_is_refused(tmp_path, edit_mode):
    repo, story, scenes = carry_book(tmp_path, True, edit_mode)
    request = approved_request(repo, story, scenes[3])
    assert preview(repo, request)['reason'] == CHANGED
    with pytest.raises(ValueError, match=f'^{CHANGED}$'):
        build_context(repo, scenes[3].id, 'edit', RoleSettings(provider=ProviderSettings(model='editor'), edit_mode=edit_mode),
                      memory_approval=request.memory_approval)


@pytest.mark.req('EDITOR-CARRY')
def test_a_moving_carry_refuses_a_fitting_consent(tmp_path):
    repo, story, scenes = carry_book(tmp_path, False, 'prose')
    result = preview(repo, approved_request(repo, story, scenes[3]))
    assert (result['ready'], result['reason'], result['reason_code']) == (False, CARRY_PENDING, 'carry_pending')


@pytest.mark.req('EDITOR-CARRY')
def test_other_refusals_come_before_the_consent(tmp_path):
    repo, story, scenes = failed_book(tmp_path, 4)
    run_carries(repo, story.id)
    save_role_settings(repo, story.id, 'editor', RoleSettings(provider=ProviderSettings(model='editor')), repo.get_story(story.id).revision)
    assert scene_links(repo.context_view(story.id), scenes[2].id)['brief'].status == 'unchecked'
    result = preview(repo, editor_request(story, scenes[2], 'stage'))
    assert (result['ready'], result['reason']) == (False, BRIEF_UNCHECKED.replace('{p0}', scenes[2].title))
    assert ('can_confirm' in result, 'memory_review' in result, 'carry_blocked_scene' in result) == (False, False, False)


@pytest.mark.req('EDITOR-CARRY')
def test_the_fingerprint_ignores_the_scene_itself_and_follows_earlier_prose(tmp_path):
    repo, story, scenes = stopped_book(tmp_path)
    before = fingerprint_of(repo, story, scenes[3])
    save_manual_draft(repo, scenes[3].id, 'Інша чернетка.', repo.get_scene(scenes[3].id).revision)
    assert fingerprint_of(repo, story, scenes[3]) == before
    save_manual_prose(repo, scenes[2].id, 'Новий текст.', repo.get_scene(scenes[2].id).revision)
    assert fingerprint_of(repo, story, scenes[3]) != before


@pytest.mark.req('EDITOR-CARRY')
def test_an_approved_edit_becomes_the_prose(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    old_memory = repo.get_scene(scenes[2].id).heads['memory']
    editor = Editor(edited)
    coordinator = RunCoordinator(repo, lambda _: editor)
    request = editor_request(story, scenes[3], 'stage')
    shown = preview(repo, request)['memory_review']['fingerprint']
    run = coordinator.enqueue(request.model_copy(update={'memory_approval': shown}), 'approved')
    coordinator._execute(run.id)
    [attempt] = repo.list_attempts(story.id, run.id)
    assert (coordinator.get_run(run.id).state, attempt.state) == ('completed', 'completed')
    prose = repo.get_version(repo.get_scene(scenes[3].id).heads['prose'])
    assert (prose.id, repo.read_text(prose.id)) == (attempt.result_version_id, EDITED)
    assert [p.memory_id for p in prose.dependency_snapshot.memory_provenance] == [old_memory]
    assert prose.dependency_snapshot.accepted_stale_memory_ids == [old_memory]


@pytest.mark.req('EDITOR-CARRY')
def test_a_consent_overtaken_by_the_carry_calls_nothing(tmp_path, monkeypatch):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    editor = Editor()
    coordinator = RunCoordinator(repo, lambda _: editor)
    run = coordinator.enqueue(approved_request(repo, story, scenes[3]), 'approved')
    fix_the_stop(repo, story, scenes)
    one_run(coordinator, monkeypatch)
    current = coordinator.get_run(run.id)
    assert (current.state, current.error, editor.contexts) == ('failed', CHANGED, [])


@pytest.mark.req('EDITOR-CARRY')
def test_a_newly_queued_carry_does_not_void_the_consent(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    editor = Editor(edited)
    coordinator = RunCoordinator(repo, lambda _: editor)
    run = coordinator.enqueue(approved_request(repo, story, scenes[3]), 'approved')
    memory_on_previous(repo, scenes[1], keep=lambda event: event.operation == 'add')
    assert carry_refused(repo.context_view(story.id), scenes[3].id).code == 'carry_pending'
    coordinator._execute(run.id)
    assert (coordinator.get_run(run.id).state, len(editor.contexts)) == ('completed', 1)


@pytest.mark.req('EDITOR-CARRY')
def test_the_automatic_retry_checks_the_consent_again(tmp_path, monkeypatch):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')

    def cut_after_the_fix():
        fix_the_stop(repo, story, scenes)
        yield GenerationEvent(type='error', message='Немає повної відповіді')
    editor = Editor(cut_after_the_fix)
    coordinator = RunCoordinator(repo, lambda _: editor, retry_wait_s=0.0)
    run = coordinator.enqueue(approved_request(repo, story, scenes[3]), 'approved')
    one_run(coordinator, monkeypatch)
    current = coordinator.get_run(run.id)
    assert (current.state, current.error, current.auto_retried, len(editor.contexts)) == ('failed', CHANGED, [scenes[3].id], 1)


@pytest.mark.req('EDITOR-CARRY')
def test_a_memory_changed_during_the_call_makes_an_alternative(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    old_prose = repo.get_scene(scenes[3].id).heads['prose']

    def author_rewrites_the_previous_memory():
        fix_the_stop(repo, story, scenes)
        new_memory(repo, scenes[2])
        yield from edited()
    coordinator = RunCoordinator(repo, lambda _: Editor(author_rewrites_the_previous_memory))
    run = coordinator.enqueue(approved_request(repo, story, scenes[3]), 'approved')
    coordinator._execute(run.id)
    [attempt] = repo.list_attempts(story.id, run.id)
    assert (attempt.state, repo.get_scene(scenes[3].id).heads['prose']) == ('alternative', old_prose)


@pytest.mark.req('EDITOR-CARRY')
def test_a_carry_that_reaches_the_scene_during_the_call_keeps_the_edit(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    old_memory = repo.get_scene(scenes[3].id).heads['memory']
    moved = []

    def the_carry_arrives():
        fix_the_stop(repo, story, scenes)
        moved.append(repo.get_scene(scenes[3].id).heads['memory'])
        yield from edited()
    coordinator = RunCoordinator(repo, lambda _: Editor(the_carry_arrives))
    run = coordinator.enqueue(approved_request(repo, story, scenes[3]), 'approved')
    coordinator._execute(run.id)
    [attempt] = repo.list_attempts(story.id, run.id)
    [carried] = moved
    assert carried != old_memory
    assert (attempt.state, repo.get_scene(scenes[3].id).heads['prose']) == ('completed', attempt.result_version_id)
    assert repo.read_text(attempt.result_version_id) == EDITED


def insert_scene_before(repo, story, scenes, target):
    """The author inserts an empty scene right before `target`, an index of `scenes`."""
    added = repo.create_scene(story.id, SceneCreate(title='Вставлена', beats='Коридор'))
    order = [scene.id for scene in scenes]
    order.insert(target, added.id)
    repo.reorder_scenes(story.id, order, repo.get_story(story.id).revision)


@pytest.mark.req('EDITOR-CARRY')
def test_a_scene_inserted_after_the_consent_calls_nothing(tmp_path, monkeypatch):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    editor = Editor()
    coordinator = RunCoordinator(repo, lambda _: editor)
    run = coordinator.enqueue(approved_request(repo, story, scenes[3]), 'approved')
    insert_scene_before(repo, story, scenes, 3)
    one_run(coordinator, monkeypatch)
    current = coordinator.get_run(run.id)
    assert (current.state, current.error, editor.contexts) == ('failed', CHANGED, [])
    result = pending_preview(repo, current)
    assert (result['ready'], result['reason'], 'can_confirm' in result) == (False, START_AGAIN, False)


@pytest.mark.req('EDITOR-CARRY')
def test_a_cloud_editor_without_a_limit_is_refused_before_the_consent(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    cloud = RoleSettings(provider=ProviderSettings(provider='openrouter', model='cloud-model'))
    save_role_settings(repo, story.id, 'editor', cloud, repo.get_story(story.id).revision)
    assert carry_refused(repo.context_view(story.id), scenes[3].id).code == 'carry_blocked'
    result = preview(repo, editor_request(story, scenes[3], 'stage'))
    assert (result['ready'], result['reason']) == (False, NO_BUDGET_LIMIT)
    assert ('can_confirm' in result, 'memory_review' in result, 'carry_blocked_scene' in result) == (False, False, False)


def arcs(repo, story, scenes, tokens, target):
    """The scenes get arcs after the stop; the links are approved and `target`, still behind the stop, gets an author draft."""
    structure = [{'id': 'p1', 'title': 'Частина', 'arcs': [{'id': arc, 'title': arc} for arc in ('A', 'B')]}]
    put_structure(repo, story.id, structure, dict(zip((s.id for s in scenes), tokens)), repo.get_story(story.id).revision)
    approve_all(repo, story.id)
    save_manual_draft(repo, target.id, 'Олена прийшла в парк.', repo.get_scene(target.id).revision)
    view = repo.context_view(story.id)
    assert (carry_blocks(view, target.id), carry_refused(view, target.id).code) == (True, 'carry_blocked')


@pytest.mark.req('EDITOR-CARRY')
def test_the_first_scene_of_an_arc_needs_no_consent(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    arcs(repo, story, scenes, ['A', 'A', 'B', 'A'], scenes[2])
    result = preview(repo, editor_request(story, scenes[2], 'stage'))
    assert (result['reason'], result['ready'], 'can_confirm' in result) == (None, True, False)


@pytest.mark.req('EDITOR-CARRY')
def test_a_missing_merge_behind_the_stop_names_the_stop_scene(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    arcs(repo, story, scenes, ['A', 'A', 'B', ['A', 'B']], scenes[3])
    result = preview(repo, editor_request(story, scenes[3], 'stage'))
    assert (result['ready'], result['reason'], result['reason_code'], 'can_confirm' in result) == (
        False, CARRY_BLOCKED.replace('{p0}', scenes[1].title), 'carry_blocked', False)


def stopped_edit(repo, story, scene, request):
    return stored_run(repo, story, request, [task('edit', scene)], 0, 'failed')


@pytest.mark.req('EDITOR-CARRY')
@pytest.mark.parametrize('approval', [None, '0' * 64])
def test_resume_without_a_matching_consent_refuses_plainly(tmp_path, approval):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    request = editor_request(story, scenes[3], 'stage').model_copy(update={'memory_approval': approval})
    result = pending_preview(repo, stopped_edit(repo, story, scenes[3], request))
    assert (result['ready'], result['reason'], 'can_confirm' in result) == (False, START_AGAIN, False)
    assert ('memory_review' in result, 'carry_blocked_scene' in result) == (False, False)


@pytest.mark.req('EDITOR-CARRY')
def test_resume_with_the_matching_consent_is_ready(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    result = pending_preview(repo, stopped_edit(repo, story, scenes[3], approved_request(repo, story, scenes[3])))
    assert (result['ready'], result['reason'], result['calls']) == (True, None, 2)


@pytest.mark.req('EDITOR-CARRY')
def test_resume_after_the_carry_refuses_plainly(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    run = stopped_edit(repo, story, scenes[3], approved_request(repo, story, scenes[3]))
    fix_the_stop(repo, story, scenes)
    result = pending_preview(repo, run)
    assert (result['ready'], result['reason'], 'can_confirm' in result) == (False, START_AGAIN, False)


@pytest.mark.req('EDITOR-CARRY')
@pytest.mark.parametrize('fields', [{'mode': 'stage', 'stage': 'edit'}, {'mode': 'edit_loop'}, {'mode': 'stage', 'stage': 'memory'}])
def test_memory_approval_is_accepted_for_the_editor_and_memory(fields):
    assert RunRequest(story_id='s', scene_id='c', memory_approval='a' * 64, **fields).memory_approval == 'a' * 64


@pytest.mark.req('EDITOR-CARRY')
@pytest.mark.parametrize('fields', [{'mode': 'stage', 'stage': 'brief'}, {'mode': 'stage', 'stage': 'draft'}, {'mode': 'scene'},
                                    {'mode': 'remaining'}])
def test_memory_approval_is_accepted_for_the_editor_only(fields):
    with pytest.raises(ValidationError, match='Підтвердження пам’яті дозволено лише'):
        RunRequest(story_id='s', scene_id='c', memory_approval='a' * 64, **fields)


@pytest.mark.req('EDITOR-CARRY')
def test_a_consented_edit_tracks_the_day_of_the_earlier_clothing(tmp_path):
    repo, story, (first, _, third) = three_scenes(tmp_path)
    save_manual_prose(repo, first.id, 'Анна в сукні й сандалях стоїть.', repo.get_scene(first.id).revision)
    with_brief(repo, story, third)
    save_manual_draft(repo, third.id, 'Анна повернулася.', repo.get_scene(third.id).revision)
    approve_all(repo, story.id)
    context = build_context(repo, third.id, 'edit', clothing_role(), memory_approval=fingerprint_of(repo, story, third))
    assert HINT in context.user_text
    assert [s.expected for s in context.dependency_snapshot.selectors
            if (s.field, s.owner_id) == ('memory_day_key', first.id)] == ['day:2']


# The consent of the edit loop (design §4, §5): real loops through the coordinator, from both sources.
BASE_CHANGED = 'Джерело або сцена змінилися під час редактури; збережені проходи не застосовано'
PASS_ONE = 'Олена тихо увійшла до бібліотеки.'
PASS_TWO = 'Олена тихо увійшла до старої бібліотеки.'
SOURCES = pytest.mark.parametrize('source', ['draft', 'prose'])


def says(text, before=lambda: None):
    """One call of the editor that answers with `text`; `before` happens while the model is thinking."""
    def stream():
        before()
        yield GenerationEvent(type='delta', text=text)
        yield GenerationEvent(type='terminal', finish_reason='stop')
    return stream


def loop_book(tmp_path, edit_mode='prose'):
    """The book behind the stopped carry; the author also approved the prose of scene 4, so both its sources can be edited."""
    repo, story, scenes = carry_book(tmp_path, True, edit_mode)
    approve_all(repo, story.id)
    return repo, story, scenes


def loop_request(repo, story, scene, source, **fields):
    head = repo.get_scene(scene.id).heads[source]
    return RunRequest(story_id=story.id, scene_id=scene.id, mode='edit_loop', edit_pass_limit=3, editor_source_head=source,
                      editor_source_version_id=head, **fields)


def approved_loop(repo, story, scene, source, **fields):
    """The request with the consent the author is shown."""
    request = loop_request(repo, story, scene, source, **fields)
    return request.model_copy(update={'memory_approval': preview(repo, request)['memory_review']['fingerprint']})


def source_text(repo, scene, source):
    return repo.read_text(repo.get_scene(scene.id).heads[source])


def run_loop(repo, request, editor):
    coordinator = RunCoordinator(repo, lambda _: editor)
    run = coordinator.enqueue(request, 'loop')
    coordinator._execute(run.id)
    return coordinator, coordinator.get_run(run.id)


def accept_all(repo, scene, run):
    """The author accepts every edit of the loop's proposal."""
    shown = copyedit_preview(repo, scene.id, run.editor_loop['proposal_attempt_id'])
    return select_copyedits(repo, scene.id, shown['attempt_id'], list(range(len(shown['edits']))), shown['expected_revision'],
                            shown['proposal_fingerprint'])


@pytest.mark.req('EDITOR-CARRY')
@SOURCES
def test_the_prose_loop_offers_the_old_memory(tmp_path, source):
    repo, story, scenes = loop_book(tmp_path)
    request = loop_request(repo, story, scenes[3], source)
    result = preview(repo, request)
    assert (result['ready'], result['can_confirm'], result['reason'], result['carry_blocked_scene']) == (
        False, True, NEEDS_CONSENT, scenes[1].title)
    assert result['memory_review']['memory_id'] == repo.get_scene(scenes[2].id).heads['memory']
    assert result['memory_review']['source_prose_ids'] == journal_of(repo, scenes[2]).source_prose_ids
    assert (result['calls'], result['auto_retries'], result.get('reason_code')) == (3, 0, None)
    assert result['cost'] == {'per_call_usd': None, 'total_usd': None, 'typical_usd': None, 'reason': None}
    shown = RunCoordinator(repo).readiness(story.id, scenes[3].id, source, request.editor_source_version_id)['operations']['edit_loop']
    assert (shown['ready'], shown['can_confirm'], shown['memory_review'], shown['carry_blocked_scene']) == (
        False, True, result['memory_review'], scenes[1].title)


@pytest.mark.req('EDITOR-CARRY')
def test_a_cloud_loop_without_a_limit_is_refused_before_the_consent(tmp_path):
    repo, story, scenes = loop_book(tmp_path)
    cloud = RoleSettings(provider=ProviderSettings(provider='openrouter', model='cloud-model'))
    save_role_settings(repo, story.id, 'editor', cloud, repo.get_story(story.id).revision)
    result = preview(repo, loop_request(repo, story, scenes[3], 'draft'))
    assert (result['ready'], result['reason'], 'can_confirm' in result) == (False, NO_BUDGET_LIMIT, False)


@pytest.mark.req('EDITOR-CARRY')
def test_an_unchecked_brief_comes_before_the_consent_of_the_loop(tmp_path):
    repo, story, scenes = failed_book(tmp_path, 4)
    run_carries(repo, story.id)
    save_role_settings(repo, story.id, 'editor', RoleSettings(provider=ProviderSettings(model='editor')), repo.get_story(story.id).revision)
    save_manual_draft(repo, scenes[2].id, 'Олена прийшла.', repo.get_scene(scenes[2].id).revision)
    result = preview(repo, loop_request(repo, story, scenes[2], 'draft'))
    assert (result['ready'], result['reason'], 'can_confirm' in result) == (
        False, BRIEF_UNCHECKED.replace('{p0}', scenes[2].title), False)


@pytest.mark.req('EDITOR-CARRY')
@SOURCES
def test_an_approved_loop_ends_as_the_prose_after_acceptance(tmp_path, source):
    repo, story, scenes = loop_book(tmp_path)
    old_memory = repo.get_scene(scenes[2].id).heads['memory']
    editor = Editor(says(PASS_ONE), says(PASS_TWO), says(PASS_TWO))
    coordinator, run = run_loop(repo, approved_loop(repo, story, scenes[3], source), editor)
    assert (run.state, run.error, run.editor_loop['stop_reason'], len(editor.contexts)) == ('needs_review', None, 'no_changes', 3)
    base = repo.get_version(run.editor_loop['base_version_id'])
    assert (base.stale, base.dependency_snapshot.accepted_stale_memory_ids) == (False, [old_memory])
    accept_all(repo, scenes[3], run)
    prose = repo.get_version(repo.get_scene(scenes[3].id).heads['prose'])
    assert (coordinator.get_run(run.id).state, prose.kind, repo.read_text(prose.id)) == ('completed', 'edited', PASS_TWO)
    assert [p.memory_id for p in prose.dependency_snapshot.memory_provenance] == [old_memory]
    assert prose.dependency_snapshot.accepted_stale_memory_ids == [old_memory]


@pytest.mark.req('EDITOR-CARRY')
def test_an_approved_loop_without_changes_publishes_the_prose(tmp_path):
    repo, story, scenes = loop_book(tmp_path)
    old_memory = repo.get_scene(scenes[2].id).heads['memory']
    save_manual_draft(repo, scenes[3].id, PASS_ONE, repo.get_scene(scenes[3].id).revision)
    _, run = run_loop(repo, approved_loop(repo, story, scenes[3], 'draft'), Editor(says(PASS_ONE)))
    prose = repo.get_version(repo.get_scene(scenes[3].id).heads['prose'])
    assert (run.state, run.error, run.editor_loop['no_change_prose_version_id']) == ('completed', None, prose.id)
    assert (prose.kind, repo.read_text(prose.id)) == ('edited', PASS_ONE)
    assert prose.dependency_snapshot.accepted_stale_memory_ids == [old_memory]


@pytest.mark.req('EDITOR-CARRY')
def test_an_approved_loop_over_the_prose_without_changes_keeps_the_prose(tmp_path):
    repo, story, scenes = loop_book(tmp_path)
    prose_id = repo.get_scene(scenes[3].id).heads['prose']
    editor = Editor(says(source_text(repo, scenes[3], 'prose')))
    _, run = run_loop(repo, approved_loop(repo, story, scenes[3], 'prose'), editor)
    assert (run.state, run.error, run.editor_loop['no_change_prose_version_id']) == ('completed', None, prose_id)
    assert repo.get_scene(scenes[3].id).heads['prose'] == prose_id


@pytest.mark.req('EDITOR-CARRY')
@SOURCES
def test_a_diff_loop_behind_the_stop_becomes_the_prose(tmp_path, source):
    repo, story, scenes = loop_book(tmp_path, 'diff')
    editor = Editor(says(PASS_ONE), says(PASS_ONE))
    _, run = run_loop(repo, loop_request(repo, story, scenes[3], source), editor)
    assert (run.state, run.error, len(editor.contexts)) == ('needs_review', None, 2)
    accept_all(repo, scenes[3], run)
    assert source_text(repo, scenes[3], 'prose') == PASS_ONE


@pytest.mark.req('EDITOR-CARRY')
def test_a_patches_loop_behind_the_stop_publishes_the_unchanged_draft(tmp_path):
    repo, story, scenes = loop_book(tmp_path, 'patches')
    save_manual_draft(repo, scenes[3].id, PASS_ONE, repo.get_scene(scenes[3].id).revision)
    _, run = run_loop(repo, loop_request(repo, story, scenes[3], 'draft'), Editor(says('{"edits":[]}')))
    assert (run.state, run.error, source_text(repo, scenes[3], 'prose')) == ('completed', None, PASS_ONE)


@pytest.mark.req('EDITOR-CARRY')
@SOURCES
def test_a_newly_queued_carry_does_not_stop_the_next_pass(tmp_path, source):
    repo, story, scenes = loop_book(tmp_path)

    def queue_a_carry():
        memory_on_previous(repo, scenes[1], keep=lambda event: event.operation == 'add')
        assert carry_refused(repo.context_view(story.id), scenes[3].id).code == 'carry_pending'
    editor = Editor(says(PASS_ONE, before=queue_a_carry), says(PASS_ONE))
    _, run = run_loop(repo, approved_loop(repo, story, scenes[3], source), editor)
    assert (run.state, run.error, len(editor.contexts)) == ('needs_review', None, 2)


@pytest.mark.req('EDITOR-CARRY')
@pytest.mark.parametrize('edit_mode', ['diff', 'prose'])
@SOURCES
def test_a_carried_scene_stops_the_loop(tmp_path, source, edit_mode):
    repo, story, scenes = loop_book(tmp_path, edit_mode)
    fields = {'diff': {}, 'prose': {'memory_approval': fingerprint_of(repo, story, scenes[3])}}[edit_mode]
    old_prose = repo.get_scene(scenes[3].id).heads['prose']
    editor = Editor(says(PASS_ONE, before=lambda: fix_the_stop(repo, story, scenes)))
    _, run = run_loop(repo, loop_request(repo, story, scenes[3], source, **fields), editor)
    assert (run.state, run.error, len(editor.contexts)) == ('failed', BASE_CHANGED, 1)
    assert repo.get_scene(scenes[3].id).heads['prose'] == old_prose


@pytest.mark.req('EDITOR-CARRY')
@SOURCES
def test_a_proposal_made_before_the_carry_can_still_be_accepted(tmp_path, source):
    repo, story, scenes = loop_book(tmp_path)
    _, run = run_loop(repo, approved_loop(repo, story, scenes[3], source), Editor(says(PASS_ONE), says(PASS_ONE)))
    fix_the_stop(repo, story, scenes)
    accept_all(repo, scenes[3], run)
    assert source_text(repo, scenes[3], 'prose') == PASS_ONE


@pytest.mark.req('EDITOR-CARRY')
@SOURCES
def test_a_loop_consent_overtaken_by_the_carry_calls_nothing(tmp_path, source):
    repo, story, scenes = loop_book(tmp_path)
    editor = Editor()
    coordinator = RunCoordinator(repo, lambda _: editor)
    run = coordinator.enqueue(approved_loop(repo, story, scenes[3], source), 'loop')
    fix_the_stop(repo, story, scenes)
    coordinator._execute(run.id)
    current = coordinator.get_run(run.id)
    assert (current.state, current.error, current.editor_loop, editor.contexts) == ('failed', CHANGED, None, [])
    result = pending_preview(repo, current)
    assert (result['ready'], result['reason'], 'can_confirm' in result) == (False, START_AGAIN, False)


@pytest.mark.req('EDITOR-CARRY')
@SOURCES
def test_a_loop_consent_does_not_cover_new_earlier_prose(tmp_path, source):
    repo, story, scenes = loop_book(tmp_path)
    editor = Editor()
    coordinator = RunCoordinator(repo, lambda _: editor)
    run = coordinator.enqueue(approved_loop(repo, story, scenes[3], source), 'loop')
    save_manual_prose(repo, scenes[2].id, 'Новий текст.', repo.get_scene(scenes[2].id).revision)
    coordinator._execute(run.id)
    current = coordinator.get_run(run.id)
    assert (current.state, current.error, current.editor_loop, editor.contexts) == ('failed', CHANGED, None, [])
    result = pending_preview(repo, current)
    assert (result['ready'], result['reason'], 'can_confirm' in result) == (False, START_AGAIN, False)


def paused_loop(repo, story, scene, source, editor):
    """An approved loop paused by the author after its first pass."""
    coordinator, run = run_loop(repo, approved_loop(repo, story, scene, source, pause_after=['edit']), editor)
    assert (run.state, run.error, len(editor.contexts)) == ('paused', None, 1)
    return coordinator, run


@pytest.mark.req('EDITOR-CARRY')
@SOURCES
def test_resuming_an_approved_loop(tmp_path, source):
    repo, story, scenes = loop_book(tmp_path)
    editor = Editor(says(PASS_ONE), says(PASS_ONE))
    coordinator, run = paused_loop(repo, story, scenes[3], source, editor)
    result = pending_preview(repo, run)
    assert (result['ready'], result['reason'], result['calls'], 'can_confirm' in result) == (True, None, 2, False)
    coordinator.resume(run.id)
    coordinator._execute(run.id)
    assert (coordinator.get_run(run.id).state, len(editor.contexts)) == ('needs_review', 2)


@pytest.mark.req('EDITOR-CARRY')
@SOURCES
def test_resuming_an_approved_loop_after_new_earlier_prose_is_refused(tmp_path, source):
    repo, story, scenes = loop_book(tmp_path)
    _, run = paused_loop(repo, story, scenes[3], source, Editor(says(PASS_ONE)))
    save_manual_prose(repo, scenes[2].id, 'Новий текст.', repo.get_scene(scenes[2].id).revision)
    result = pending_preview(repo, run)
    assert (result['ready'], result['reason'], 'can_confirm' in result) == (False, BASE_CHANGED, False)  # the saved base is checked first


@pytest.mark.req('EDITOR-CARRY')
@pytest.mark.parametrize('approval', [None, '0' * 64])
def test_resuming_a_started_loop_without_a_matching_consent_refuses_plainly(tmp_path, approval):
    repo, story, scenes = loop_book(tmp_path)
    _, run = paused_loop(repo, story, scenes[3], 'draft', Editor(says(PASS_ONE)))
    other = run.model_copy(update={'request': run.request.model_copy(update={'memory_approval': approval})})
    result = pending_preview(repo, other)
    assert (result['ready'], result['reason'], 'can_confirm' in result) == (False, START_AGAIN, False)
    assert ('memory_review' in result, 'carry_blocked_scene' in result) == (False, False)


@pytest.mark.req('EDITOR-CARRY')
def test_a_wrong_consent_of_the_loop_is_refused(tmp_path):
    repo, story, scenes = loop_book(tmp_path)
    result = preview(repo, loop_request(repo, story, scenes[3], 'draft', memory_approval='0' * 64))
    assert (result['ready'], result['reason'], 'can_confirm' in result) == (False, CHANGED, False)


@pytest.mark.req('EDITOR-CARRY')
@pytest.mark.parametrize('edit_mode', ['diff', 'patches'])
def test_a_consent_for_a_loop_without_memory_is_refused(tmp_path, edit_mode):
    repo, story, scenes = loop_book(tmp_path, edit_mode)
    approval = fingerprint_of(repo, story, scenes[3])
    assert preview(repo, loop_request(repo, story, scenes[3], 'draft', memory_approval=approval))['reason'] == CHANGED
    role = RoleSettings(provider=ProviderSettings(model='editor'), edit_mode=edit_mode)
    with pytest.raises(ValueError, match=f'^{CHANGED}$'):
        loop_context(repo, scenes[3].id, role, repo.get_scene(scenes[3].id).heads['draft'], memory_approval=approval)


@pytest.mark.req('EDITOR-CARRY')
def test_an_unneeded_consent_of_the_loop_is_refused(tmp_path):
    repo, story, scenes = loop_book(tmp_path)
    request = approved_loop(repo, story, scenes[3], 'draft')
    fix_the_stop(repo, story, scenes)
    result = preview(repo, request)
    assert (result['ready'], result['reason'], 'can_confirm' in result) == (False, CHANGED, False)


@pytest.mark.req('EDITOR-CARRY')
def test_a_moving_carry_refuses_a_fitting_consent_of_the_loop(tmp_path):
    repo, story, scenes = carry_book(tmp_path, False, 'prose')
    request = loop_request(repo, story, scenes[3], 'draft', memory_approval=fingerprint_of(repo, story, scenes[3]))
    result = preview(repo, request)
    assert (result['ready'], result['reason'], result['reason_code']) == (False, CARRY_PENDING, 'carry_pending')


@pytest.mark.req('EDITOR-CARRY')
def test_the_loop_of_the_first_scene_of_an_arc_needs_no_consent(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    arcs(repo, story, scenes, ['A', 'A', 'B', 'A'], scenes[2])
    result = preview(repo, loop_request(repo, story, scenes[2], 'draft'))
    assert (result['reason'], result['ready'], 'can_confirm' in result) == (None, True, False)


@pytest.mark.req('EDITOR-CARRY')
@pytest.mark.parametrize('way', ['stage', 'edit_loop'])
@pytest.mark.parametrize('approval', [None, '0' * 64])
def test_a_missing_merge_behind_the_stop_is_named_before_a_consent(tmp_path, approval, way):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    arcs(repo, story, scenes, ['A', 'A', 'B', ['A', 'B']], scenes[3])
    request = editor_request(story, scenes[3], way).model_copy(update={'memory_approval': approval})
    result = preview(repo, request)
    assert (result['ready'], result['reason'], result.get('reason_code'), 'can_confirm' in result) == (
        False, CARRY_BLOCKED.replace('{p0}', scenes[1].title), 'carry_blocked', False)


@pytest.mark.req('EDITOR-CARRY')
def test_a_loop_behind_the_stop_without_an_editor_role_names_the_role(tmp_path):
    repo, story, scenes = stopped_book(tmp_path)
    result = preview(repo, loop_request(repo, story, scenes[3], 'draft'))
    assert (result['ready'], result['reason'], result.get('reason_code'), 'can_confirm' in result) == (
        False, 'Роль не налаштовано: editor', None, False)


# Amendment 1 of the design (§9), points 1-4.
WAYS = pytest.mark.parametrize('way', ['stage', 'edit_loop'])
MODES = pytest.mark.parametrize('edit_mode', ['diff', 'patches', 'prose'])


def editor_role(repo, story, edit_mode):
    role = RoleSettings(provider=ProviderSettings(model='editor'), edit_mode=edit_mode)
    save_role_settings(repo, story.id, 'editor', role, repo.get_story(story.id).revision)


@pytest.mark.req('EDITOR-CARRY')
def test_a_rewritten_draft_stays_fresh_while_its_memory_waits_for_the_carry(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'diff')
    scene = repo.get_scene(scenes[3].id)
    old = repo.context_view(story.id).peek_version(scene.heads['draft'])
    snapshot = old.dependency_snapshot
    rewritten = snapshot.model_copy(update={
        'scope': 'author_rewrite', 'frozen_author_source_id': old.id, 'refs': {**snapshot.refs, old.id: old.sha256},
        'ref_baselines': {**snapshot.ref_baselines, old.id: None},
        'selectors': [s for s in snapshot.selectors if (s.kind, s.field) != ('head', 'brief')]})
    draft = repo.save_version(story.id, scene.id, 'draft', 'Переписана чернетка.', list(rewritten.refs), None, dependency_snapshot=rewritten)
    repo.set_head(scene.id, 'draft', draft.id, scene.revision)
    versions = repo.context_view(story.id).versions
    assert [versions[id].scene_id for id in rewritten.refs if versions[id].kind == 'memory'] == [scenes[2].id]
    assert draft_reasons(repo, story, scenes[3]) == []
    assert preview(repo, editor_request(story, scenes[3], 'stage'))['ready'] is True


def thread_book(tmp_path, tokens, beats=None):
    """Arcs A and B with memories saved as the author saves them: scene 1 opens a thread, scene 2 resolves it."""
    repo, story, scenes = arc_book(tmp_path, tokens, [['A', 'B']], beats=beats)
    approve_all(repo, story.id)
    first, second = scenes[0], scenes[1]
    thread = _add_event('open_threads', 'Хто йде?', first.heads['prose'], ARC_QUOTE, 0)
    journal = journal_of(repo, first)
    save_scene_memory(repo, first.id, journal.model_copy(update={'events': journal.events + [thread]}).model_dump_json(),
                      repo.get_scene(first.id).revision)
    run_carries(repo, story.id)
    memory_on_previous(repo, second, extra=[
        _change_event('update', thread.claim_id, 'Йде Анна', 'open_threads', [], second.heads['prose'], ARC_QUOTE)])
    run_carries(repo, story.id)
    approve_all(repo, story.id)
    return repo, story, scenes


def model_draft(repo, story, scene):
    """A brief of the scene and a draft with the snapshot of the draft stage."""
    brief = repo.save_version(story.id, scene.id, 'brief', '{"objective":"o","beats":["b"]}', [], None)
    repo.set_head(scene.id, 'brief', brief.id, repo.get_scene(scene.id).revision)
    context = build_context(repo, scene.id, 'draft', writing_role())
    draft = repo.save_version(story.id, scene.id, 'draft', 'Анна йде.', context.input_refs, None, dependency_snapshot=context.dependency_snapshot)
    repo.set_head(scene.id, 'draft', draft.id, repo.get_scene(scene.id).revision)


def stop_at_scene_two(repo, story, scenes):
    """The author renames the thread of scene 1, so the carry cannot apply the memory of scene 2 and stops there."""
    new_memory(repo, scenes[0], 'Хто біжить?')
    run_carries(repo, story.id)
    approve_all(repo, story.id)
    assert link_state(repo.context_view(story.id), scenes[1].id, 'memory').reason == 'carry_failed'


def flashback_book(tmp_path):
    """Arc A: scenes 1-3 and 5, scene 3 a flashback; scene 4 opens arc B with a draft that shows the flashback."""
    beats = ['Початок: Рік 1', 'Початок: Рік 1', 'Початок: Рік -5 (спогад)', 'Початок: Рік 2', 'Анна.']
    repo, story, scenes = thread_book(tmp_path, 'A A A B A', beats)
    model_draft(repo, story, scenes[3])
    approve_all(repo, story.id)
    return repo, story, scenes


def draft_snapshot(repo, scene):
    return repo.get_version(repo.get_scene(scene.id).heads['draft']).dependency_snapshot


def flashback_values(snapshot):
    return [s.expected for s in snapshot.selectors if s.field == 'flashback_facts']


def changed_fields(changes):
    return [(c.reason, c.selector and c.selector.field) for c in changes]


@pytest.mark.req('EDITOR-CARRY')
def test_a_waiting_flashback_stays_in_the_request_and_the_draft_fresh(tmp_path):
    repo, story, scenes = flashback_book(tmp_path)
    memory_id = repo.get_scene(scenes[2].id).heads['memory']
    value = [f'{scenes[2].id}|{memory_id}|рік -5']
    assert flashback_values(draft_snapshot(repo, scenes[3])) == [value]
    stop_at_scene_two(repo, story, scenes)
    assert link_state(repo.context_view(story.id), scenes[2].id, 'memory').reason == 'carry_pending'
    assert draft_reasons(repo, story, scenes[3]) == []
    context = build_context(repo, scenes[3].id, 'draft', writing_role())
    assert 'МИНУЛЕ ІНШИХ АРОК' in context.user_text and '- Подія сцени 3' in context.user_text
    assert flashback_values(context.dependency_snapshot) == [value]


@pytest.mark.req('EDITOR-CARRY')
@pytest.mark.parametrize('stage', ['brief', 'draft', 'edit'])
def test_a_request_with_a_waiting_flashback_has_no_changed_source(tmp_path, stage):
    repo, story, scenes = flashback_book(tmp_path)
    stop_at_scene_two(repo, story, scenes)
    context = build_context(repo, scenes[3].id, stage, writing_role())
    assert repo.get_scene(scenes[2].id).heads['memory'] in context.input_refs
    assert compare_snapshot(repo.context_view(story.id), context.dependency_snapshot) == []


@pytest.mark.req('EDITOR-CARRY')
def test_a_carried_flashback_keeps_the_draft_fresh(tmp_path):
    repo, story, scenes = flashback_book(tmp_path)
    old = repo.get_scene(scenes[2].id).heads['memory']
    stop_at_scene_two(repo, story, scenes)
    fix_the_stop(repo, story, scenes)
    carried = repo.get_scene(scenes[2].id).heads['memory']
    assert repo.get_version(carried).memory_carry_of == old
    assert draft_reasons(repo, story, scenes[3]) == []


@pytest.mark.req('EDITOR-CARRY')
def test_a_new_flashback_memory_makes_the_draft_stale(tmp_path):
    repo, story, scenes = flashback_book(tmp_path)
    stop_at_scene_two(repo, story, scenes)
    fix_the_stop(repo, story, scenes)
    new_memory(repo, scenes[2], 'Інша давня подія')
    assert ('selector_changed', 'flashback_facts') in changed_fields(draft_reasons(repo, story, scenes[3]))


@pytest.mark.req('EDITOR-CARRY')
def test_new_prose_of_a_waiting_flashback_makes_the_draft_stale(tmp_path):
    repo, story, scenes = flashback_book(tmp_path)
    stop_at_scene_two(repo, story, scenes)
    save_manual_prose(repo, scenes[2].id, 'Анна йде містом уночі.', repo.get_scene(scenes[2].id).revision)
    assert ('selector_changed', 'flashback_facts') in changed_fields(draft_reasons(repo, story, scenes[3]))


@pytest.mark.req('EDITOR-CARRY')
@pytest.mark.parametrize('empty', [False, True])
def test_a_snapshot_without_the_waiting_flashback_is_stale(tmp_path, empty):
    """A flashback the snapshot does not name is a new source of the request, waiting for the carry or not."""
    repo, story, scenes = flashback_book(tmp_path)
    memory_id = repo.get_scene(scenes[2].id).heads['memory']
    snapshot = draft_snapshot(repo, scenes[3])
    others = [s for s in snapshot.selectors if s.field != 'flashback_facts']
    [own] = [s for s in snapshot.selectors if s.field == 'flashback_facts']
    old = snapshot.model_copy(update={'selectors': others + [own.model_copy(update={'expected': []})] * empty,
                                      'refs': {id: sha for id, sha in snapshot.refs.items() if id != memory_id}})
    stop_at_scene_two(repo, story, scenes)
    assert changed_fields(compare_snapshot(repo.context_view(story.id), old)) == [('selector_changed', 'flashback_facts')]
    fix_the_stop(repo, story, scenes)
    assert changed_fields(compare_snapshot(repo.context_view(story.id), old)) == [('selector_changed', 'flashback_facts')]


@pytest.mark.req('EDITOR-CARRY')
def test_a_scene_marked_as_a_flashback_behind_the_stop_makes_the_draft_stale(tmp_path):
    beats = ['Початок: Рік 1', 'Початок: Рік 1', 'Початок: Рік -5', 'Початок: Рік 2', 'Анна.']
    repo, story, scenes = thread_book(tmp_path, 'A A A B A', beats)
    model_draft(repo, story, scenes[3])
    stop_at_scene_two(repo, story, scenes)
    assert flashback_values(draft_snapshot(repo, scenes[3])) == []
    assert draft_reasons(repo, story, scenes[3]) == []
    repo.update_scene_metadata(scenes[2].id, {'flashback': True}, repo.get_scene(scenes[2].id).revision)
    assert link_state(repo.context_view(story.id), scenes[2].id, 'memory').reason == 'carry_pending'
    assert '- Подія сцени 3' in build_context(repo, scenes[3].id, 'draft', writing_role()).user_text
    assert changed_fields(draft_reasons(repo, story, scenes[3])) == [('selector_changed', 'flashback_facts')]


@pytest.mark.req('EDITOR-CARRY')
def test_a_prose_edit_with_a_waiting_flashback_becomes_the_prose(tmp_path):
    repo, story, scenes = flashback_book(tmp_path)
    stop_at_scene_two(repo, story, scenes)
    editor_role(repo, story, 'prose')
    editor = Editor(edited)
    coordinator = RunCoordinator(repo, lambda _: editor)
    run = coordinator.enqueue(editor_request(story, scenes[3], 'stage'), 'flashback')
    coordinator._execute(run.id)
    [attempt] = repo.list_attempts(story.id, run.id)
    assert (attempt.state, source_text(repo, scenes[3], 'prose')) == ('completed', EDITED)
    assert '- Подія сцени 3' in editor.contexts[0].user_text


@pytest.mark.req('EDITOR-CARRY')
def test_a_prose_loop_with_a_waiting_flashback_becomes_the_prose(tmp_path):
    repo, story, scenes = flashback_book(tmp_path)
    stop_at_scene_two(repo, story, scenes)
    editor_role(repo, story, 'prose')
    _, run = run_loop(repo, loop_request(repo, story, scenes[3], 'draft'), Editor(says(PASS_ONE), says(PASS_ONE)))
    assert (run.state, run.error) == ('needs_review', None)
    accept_all(repo, scenes[3], run)
    assert source_text(repo, scenes[3], 'prose') == PASS_ONE


def author_draft(repo, story, scene):
    save_manual_draft(repo, scene.id, 'Анна прийшла.', repo.get_scene(scene.id).revision)


def merge_book(tmp_path, own_memory, write_draft=model_draft):
    """Scene 4 joins the arcs A (scenes 1, 2) and B (scene 3) through a confirmed merge; it has a draft and, with
    `own_memory`, a memory. Then the carry stops at scene 2, so the merge is stale."""
    repo, story, scenes = thread_book(tmp_path, 'A A B A+B')
    view = repo.context_view(story.id)
    current = view.get_story(story.id)
    point = merge_point(current, view.list_scenes(story.id), scene_id=scenes[3].id)
    heads = merge_state(view, current, view.list_scenes(story.id), point)['heads']
    _, merge_id = save_merge(repo, story.id, point.key, {}, current.revision, [head['memory_id'] for head in heads])
    journal = MemoryJournal.model_validate(read_merge(repo, merge_id)['journal'])
    for scene in [scenes[3]] * own_memory:
        save_scene_journal(repo, scene, journal, [fact('Подія сцени 4', scene.heads['prose'])], [merge_id])
    write_draft(repo, story, scenes[3])
    assert draft_reasons(repo, story, scenes[3]) == []
    stop_at_scene_two(repo, story, scenes)
    return repo, story, scenes, point


@pytest.mark.req('EDITOR-CARRY')
@pytest.mark.parametrize('own_memory', [False, True])
@WAYS
@MODES
def test_a_scene_after_a_merge_names_the_stop_scene(tmp_path, edit_mode, way, own_memory):
    repo, story, scenes, _ = merge_book(tmp_path, own_memory)
    [merge_id] = [v.id for v in repo.context_view(story.id).versions.values() if v.kind == 'memory_merge']
    # Refused by the stale draft as well: the merge it was written from is no longer usable.
    assert [(r.reason, r.version_id, r.selector) for r in draft_reasons(repo, story, scenes[3])] == [('source_stale', merge_id, None)]
    editor_role(repo, story, edit_mode)
    result = preview(repo, editor_request(story, scenes[3], way))
    assert (result['ready'], result['reason'], result['reason_code'], 'can_confirm' in result, 'merge_key' in result) == (
        False, CARRY_BLOCKED.replace('{p0}', scenes[1].title), 'carry_blocked', False, False)


@pytest.mark.req('EDITOR-CARRY')
@WAYS
@MODES
def test_an_author_draft_after_a_merge_names_the_stop_scene(tmp_path, edit_mode, way):
    repo, story, scenes, _ = merge_book(tmp_path, True, author_draft)
    assert draft_reasons(repo, story, scenes[3]) == []  # refused by the merge alone
    editor_role(repo, story, edit_mode)
    result = preview(repo, editor_request(story, scenes[3], way))
    assert (result['ready'], result['reason'], result['reason_code'], 'can_confirm' in result) == (
        False, CARRY_BLOCKED.replace('{p0}', scenes[1].title), 'carry_blocked', False)


@pytest.mark.req('EDITOR-CARRY')
@WAYS
@MODES
def test_resuming_an_editor_after_a_merge_names_the_stop_scene(tmp_path, edit_mode, way):
    repo, story, scenes, _ = merge_book(tmp_path, True)
    editor_role(repo, story, edit_mode)
    request = editor_request(story, scenes[3], way).model_copy(update={'edit_pass_limit': 2})
    result = pending_preview(repo, stopped_edit(repo, story, scenes[3], request))
    assert (result['ready'], result['reason'], result['reason_code'], 'can_confirm' in result) == (
        False, CARRY_BLOCKED.replace('{p0}', scenes[1].title), 'carry_blocked', False)


@pytest.mark.req('EDITOR-CARRY')
@pytest.mark.parametrize('stage', ['brief', 'draft'])
def test_other_stages_after_a_merge_without_a_memory_still_ask_for_the_merge(tmp_path, stage):
    repo, story, scenes, point = merge_book(tmp_path, False)
    role = RoleSettings(provider=ProviderSettings(model='m'))
    save_role_settings(repo, story.id, {'brief': 'planner', 'draft': 'writer'}[stage], role, repo.get_story(story.id).revision)
    result = preview(repo, RunRequest(story_id=story.id, scene_id=scenes[3].id, mode='stage', stage=stage))
    assert (result['ready'], result['reason'], result['reason_code'], result['merge_key']) == (
        False, MERGE_REQUIRED, 'memory_merge_required', point.key)


@pytest.mark.req('EDITOR-CARRY')
@WAYS
def test_a_missing_merge_without_a_carry_asks_for_the_merge(tmp_path, way):
    repo, story, scenes = thread_book(tmp_path, 'A A B A+B')
    editor_role(repo, story, 'prose')
    save_manual_draft(repo, scenes[3].id, 'Анна прийшла.', repo.get_scene(scenes[3].id).revision)
    result = preview(repo, editor_request(story, scenes[3], way))
    key = 'heads:' + ','.join(sorted([scenes[1].id, scenes[2].id]))
    assert (result['ready'], result['reason'], result['reason_code'], result['merge_key']) == (
        False, MERGE_REQUIRED, 'memory_merge_required', key)


def after_the_stop_book(tmp_path, edit_mode='prose'):
    """The book behind the stopped carry; scene 3, right after the stop, has an author draft and no memory of its own."""
    repo, story, scenes = loop_book(tmp_path, edit_mode)
    save_manual_draft(repo, scenes[2].id, 'Олена прийшла.', repo.get_scene(scenes[2].id).revision)
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        scene = repo._active_scene(db, scenes[2].id)
        scene.heads.pop('memory')
        repo._save_scene(db, scene)
    assert carry_blocks(repo.context_view(story.id), scenes[2].id) is False
    return repo, story, scenes


@pytest.mark.req('EDITOR-CARRY')
@WAYS
def test_the_scene_right_after_the_stop_offers_the_consent(tmp_path, way):
    repo, story, scenes = after_the_stop_book(tmp_path)
    result = preview(repo, editor_request(story, scenes[2], way))
    assert (result['ready'], result.get('can_confirm'), result['reason'], result.get('carry_blocked_scene')) == (
        False, True, NEEDS_CONSENT, scenes[1].title)
    assert result['memory_review']['memory_id'] == repo.get_scene(scenes[1].id).heads['memory']


@pytest.mark.req('EDITOR-CARRY')
@WAYS
@pytest.mark.parametrize('edit_mode', ['diff', 'patches'])
def test_errors_only_editors_of_the_scene_right_after_the_stop_are_ready(tmp_path, edit_mode, way):
    repo, story, scenes = after_the_stop_book(tmp_path, edit_mode)
    result = preview(repo, editor_request(story, scenes[2], way))
    assert (result['ready'], result['reason'], 'can_confirm' in result) == (True, None, False)


@pytest.mark.req('EDITOR-CARRY')
def test_an_approved_edit_right_after_the_stop_becomes_the_prose(tmp_path):
    repo, story, scenes = after_the_stop_book(tmp_path)
    coordinator = RunCoordinator(repo, lambda _: Editor(edited))
    run = coordinator.enqueue(approved_request(repo, story, scenes[2]), 'approved')
    coordinator._execute(run.id)
    [attempt] = repo.list_attempts(story.id, run.id)
    assert (attempt.state, source_text(repo, scenes[2], 'prose')) == ('completed', EDITED)


@pytest.mark.req('EDITOR-CARRY')
def test_an_approved_loop_right_after_the_stop_becomes_the_prose(tmp_path):
    repo, story, scenes = after_the_stop_book(tmp_path)
    _, run = run_loop(repo, approved_loop(repo, story, scenes[2], 'draft'), Editor(says(PASS_ONE), says(PASS_ONE)))
    assert (run.state, run.error) == ('needs_review', None)
    accept_all(repo, scenes[2], run)
    assert source_text(repo, scenes[2], 'prose') == PASS_ONE


@pytest.mark.req('EDITOR-CARRY')
@WAYS
def test_resuming_right_after_the_stop_without_a_consent_refuses_plainly(tmp_path, way):
    repo, story, scenes = after_the_stop_book(tmp_path)
    request = editor_request(story, scenes[2], way).model_copy(update={'edit_pass_limit': 2})
    result = pending_preview(repo, stopped_edit(repo, story, scenes[2], request))
    assert (result['ready'], result['reason'], 'can_confirm' in result, 'memory_review' in result, 'carry_blocked_scene' in result) == (
        False, START_AGAIN, False, False, False)


@pytest.mark.req('EDITOR-CARRY')
@pytest.mark.parametrize('fields', [{'mode': 'stage', 'stage': 'brief'}, {'mode': 'stage', 'stage': 'memory'}, {'mode': 'scene'}])
def test_other_runs_right_after_the_stop_keep_their_refusal(tmp_path, fields):
    repo, story, scenes = after_the_stop_book(tmp_path)
    for name in ('planner', 'writer', 'memory'):
        save_role_settings(repo, story.id, name, RoleSettings(provider=ProviderSettings(model='m')), repo.get_story(story.id).revision)
    result = preview(repo, RunRequest(story_id=story.id, scene_id=scenes[2].id, **fields))
    assert (result['ready'], result['reason'], result.get('reason_code'), 'can_confirm' in result) == (
        False, STALE_LINK[('memory', 'carry_failed')].replace('{p0}', scenes[1].title), None, False)


# Points of the task-4 review.
@pytest.mark.req('EDITOR-CARRY')
def test_a_damaged_memory_is_not_reported_as_a_changed_consent(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    request = approved_request(repo, story, scenes[3])
    memory = repo.get_version(repo.get_scene(scenes[2].id).heads['memory'])
    (repo.files.root / memory.relative_path).write_text('пошкоджено', encoding='utf-8')
    repo = Repository(repo.files.root)  # nothing read before the damage
    with pytest.raises(StorageCorruption, match='^Вміст версії не відповідає збереженому hash$'):
        reuse.memory_for_editor(repo.context_view(story.id), scenes[3].id, request.memory_approval)
    assert preview(repo, request)['reason'] == 'Вміст версії не відповідає збереженому hash'


def new_earlier_prose(repo, story, scenes):
    save_manual_prose(repo, scenes[2].id, 'Новий текст.', repo.get_scene(scenes[2].id).revision)


def new_previous_memory(repo, story, scenes):
    fix_the_stop(repo, story, scenes)  # behind the stop no memory of scene 3 can be saved
    new_memory(repo, scenes[2])


REAL_CHANGES = pytest.mark.parametrize('change', [new_earlier_prose, new_previous_memory])


@pytest.mark.req('EDITOR-CARRY')
@REAL_CHANGES
def test_accepting_an_approved_loop_after_a_real_change_is_refused(tmp_path, change):
    repo, story, scenes = loop_book(tmp_path)
    old_prose = repo.get_scene(scenes[3].id).heads['prose']
    _, run = run_loop(repo, approved_loop(repo, story, scenes[3], 'draft'), Editor(says(PASS_ONE), says(PASS_ONE)))
    shown = copyedit_preview(repo, scenes[3].id, run.editor_loop['proposal_attempt_id'])
    change(repo, story, scenes)
    revision = repo.get_scene(scenes[3].id).revision
    with pytest.raises(ValueError, match='^Джерела пропозиції змінилися; створіть нову пропозицію Стиліста$'):
        select_copyedits(repo, scenes[3].id, shown['attempt_id'], [0], revision, shown['proposal_fingerprint'])
    assert repo.get_scene(scenes[3].id).heads['prose'] == old_prose


@pytest.mark.req('EDITOR-CARRY')
@REAL_CHANGES
def test_a_real_change_right_before_the_unchanged_prose_is_published_is_refused(tmp_path, monkeypatch, change):
    repo, story, scenes = loop_book(tmp_path)
    save_manual_draft(repo, scenes[3].id, PASS_ONE, repo.get_scene(scenes[3].id).revision)
    old_prose = repo.get_scene(scenes[3].id).heads['prose']
    published = []

    def after_the_change(repo, run_id, key, attempt_id):
        change(repo, story, scenes)
        published.append(attempt_id)
        return publish_unchanged_prose(repo, run_id, key, attempt_id)
    monkeypatch.setattr('storygen.storage.editor_loop_store.publish_unchanged_prose', after_the_change)
    _, run = run_loop(repo, approved_loop(repo, story, scenes[3], 'draft'), Editor(says(PASS_ONE)))
    assert published == [model_attempts(repo, run)[0].id]
    assert (run.state, run.error) == ('failed', 'Редактура не має валідованої повної відповіді без змін')
    assert repo.get_scene(scenes[3].id).heads['prose'] == old_prose


# The surroundings of the editor (design §2 «Чат», §6, §9 point 5): the chat, the context panel and the refusal texts.
# Literal texts: the author reads them, so a change of a constant must be seen here.
CHAT = ExternalOrigin(client='Claude')
WAITS_FOR_THE_STOP = ('Перенос пам’яті зупинився на сцені «Сцена 1»: ця дія чекає, доки ви створите нову пам’ять тієї сцени '
                      'або перебудуєте пам’ять від неї')
STALE_DRAFT_AT_THE_STOP = ('Чернетка застаріла, а нову не створити, поки перенос пам’яті стоїть на сцені «Сцена 1». '
                           'Створіть нову пам’ять тієї сцени. Надалі редагуйте від останньої сцени до першої.')
STALE_MATERIAL = 'Контекст містить застарілий матеріал; потрібне оновлення'
STALE_SOURCE = 'Вибрана проза або чернетка потребує оновлення'


def chat_refusals(repo, scene, stage='edit'):
    """The refusals of the task and of the saving of an answer, both before any work of the chat."""
    with pytest.raises(RevisionConflict) as task_refused:
        stage_task(repo, scene.id, stage)
    with pytest.raises(RevisionConflict) as result_refused:
        stage_result(repo, scene.id, stage, '0' * 64, EDITED, CHAT)
    return str(task_refused.value), str(result_refused.value)


def chat_edit(repo, scene, answer):
    taken = stage_task(repo, scene.id, 'edit')
    return taken, stage_result(repo, scene.id, 'edit', taken['task_fingerprint'], answer, CHAT)


def accept_chat_edit(repo, story, scene):
    [attempt] = [a for a in repo.list_attempts(story.id) if a.context.get('copyedit_proposal')]
    shown = copyedit_preview(repo, scene.id, attempt.id)
    select_copyedits(repo, scene.id, shown['attempt_id'], list(range(len(shown['edits']))), shown['expected_revision'],
                     shown['proposal_fingerprint'])


@pytest.mark.req('EDITOR-CARRY')
@pytest.mark.parametrize('stopped', [False, True])
def test_the_chat_edits_errors_only_during_a_carry(tmp_path, stopped):
    repo, story, scenes = carry_book(tmp_path, stopped, 'diff')
    taken, saved = chat_edit(repo, scenes[3], PASS_ONE)
    assert (taken['result_format'], saved['state']) == ('diff', 'needs_review')
    accept_chat_edit(repo, story, scenes[3])
    assert source_text(repo, scenes[3], 'prose') == PASS_ONE


@pytest.mark.req('EDITOR-CARRY')
def test_the_chat_saves_patches_behind_the_stop(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'patches')
    save_manual_draft(repo, scenes[3].id, 'Олена тихо увійшла до парку.', repo.get_scene(scenes[3].id).revision)
    patch = {'fragment_id': 'f000001', 'original': 'парку', 'replacement': 'саду', 'category': 'wording'}
    taken, saved = chat_edit(repo, scenes[3], json.dumps({'edits': [patch]}, ensure_ascii=False))
    assert (taken['result_format'], saved['state']) == ('patches', 'completed')
    assert source_text(repo, scenes[3], 'prose') == 'Олена тихо увійшла до саду.'


@pytest.mark.req('EDITOR-CARRY')
def test_the_chat_edits_an_errors_only_scene_of_a_prose_story(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    repo.update_scene_stylist_mode(scenes[3].id, 'errors', repo.get_scene(scenes[3].id).revision)
    taken, saved = chat_edit(repo, scenes[3], PASS_ONE)
    assert (taken['result_format'], saved['state']) == ('diff', 'needs_review')


@pytest.mark.req('EDITOR-CARRY')
def test_the_chat_prose_editor_is_refused_with_the_stop_scene(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    assert chat_refusals(repo, scenes[3]) == (WAITS_FOR_THE_STOP, WAITS_FOR_THE_STOP)


@pytest.mark.req('EDITOR-CARRY')
def test_the_chat_prose_editor_right_after_the_stop_is_refused_with_the_stop_scene(tmp_path):
    repo, story, scenes = after_the_stop_book(tmp_path)
    assert chat_refusals(repo, scenes[2]) == (WAITS_FOR_THE_STOP, WAITS_FOR_THE_STOP)


@pytest.mark.req('EDITOR-CARRY')
def test_the_chat_prose_editor_waits_for_a_moving_carry(tmp_path):
    repo, story, scenes = carry_book(tmp_path, False, 'prose')
    assert chat_refusals(repo, scenes[3]) == (CARRY_PENDING, CARRY_PENDING)


@pytest.mark.req('EDITOR-CARRY')
@MODES
def test_the_chat_editor_after_a_merge_is_refused_with_the_stop_scene(tmp_path, edit_mode):
    repo, story, scenes, _ = merge_book(tmp_path, True, author_draft)
    editor_role(repo, story, edit_mode)
    expected = CARRY_BLOCKED.replace('{p0}', scenes[1].title)
    assert chat_refusals(repo, scenes[3]) == (expected, expected)


@pytest.mark.req('EDITOR-CARRY')
def test_the_chat_prose_editor_works_without_a_carry(tmp_path):
    repo, story, scenes = book(tmp_path, 2)
    editor_role(repo, story, 'prose')
    taken, saved = chat_edit(repo, scenes[1], EDITED)
    assert (taken['result_format'], saved['state'], source_text(repo, scenes[1], 'prose')) == ('prose', 'completed', EDITED)


@pytest.mark.req('EDITOR-CARRY')
def test_the_chat_brief_keeps_its_refusals_behind_the_stop(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'diff')
    with pytest.raises(ValueError) as task_refused:
        stage_task(repo, scenes[3].id, 'brief')
    assert str(task_refused.value) == STALE_LINK[('memory', 'carry_pending')].replace('{p0}', scenes[2].title)
    with pytest.raises(RevisionConflict) as result_refused:
        stage_result(repo, scenes[3].id, 'brief', '0' * 64, '{}', CHAT)
    assert str(result_refused.value) == WAITS_FOR_THE_STOP


@pytest.mark.req('EDITOR-CARRY')
def test_a_chat_draft_still_waits_for_the_carry(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'diff')
    client = TestClient(create_app(AppSettings(data_dir=tmp_path)), base_url='http://127.0.0.1:8765')
    response = client.post(f'/api/scenes/{scenes[3].id}/draft', json={
        'text': 'Нова чернетка.', 'expected_revision': repo.get_scene(scenes[3].id).revision, 'external_origin': {'client': 'Claude'}})
    assert (response.status_code, response.json()['detail_original']) == (409, WAITS_FOR_THE_STOP)


def panel(repo, scene, **source):
    return scene_statistics(repo, scene.id, 'edit', **source)['context']


@pytest.mark.req('EDITOR-CARRY')
def test_the_context_panel_measures_the_request_over_the_old_memory(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    approval = fingerprint_of(repo, story, scenes[3])
    expected = loop_context(repo, scenes[3].id, RoleSettings(provider=ProviderSettings(model='editor')),
                            repo.get_scene(scenes[3].id).heads['prose'], memory_approval=approval)
    shown = panel(repo, scenes[3])
    assert (shown['available'], shown['reason'], shown['within_limits']) == (True, None, True)
    assert {key: shown[key] for key in expected.context_breakdown} == expected.context_breakdown


@pytest.mark.req('EDITOR-CARRY')
def test_the_context_panel_measures_the_scene_right_after_the_stop(tmp_path):
    repo, story, scenes = after_the_stop_book(tmp_path)
    shown = panel(repo, scenes[2])
    assert (shown['available'], shown['reason']) == (True, None)


@pytest.mark.req('EDITOR-CARRY')
def test_the_context_panel_of_an_errors_only_editor_needs_no_memory(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'diff')
    shown = panel(repo, scenes[3])
    assert (shown['available'], shown['reason']) == (True, None)


@pytest.mark.req('EDITOR-CARRY')
def test_the_context_panel_keeps_the_other_refusals(tmp_path):
    repo, story, scenes = carry_book(tmp_path, False, 'prose')
    moving = STALE_LINK[('memory', 'carry_pending')].replace('{p0}', scenes[2].title)
    assert (panel(repo, scenes[3])['available'], panel(repo, scenes[3])['reason']) == (False, moving)
    run_carries(repo, story.id)
    source = {'editor_source_head': 'draft', 'editor_source_version_id': repo.get_scene(scenes[2].id).heads['draft']}
    shown = panel(repo, scenes[2], **source)
    assert (shown['available'], shown['reason']) == (False, STALE_DRAFT_AT_THE_STOP)


@pytest.mark.req('EDITOR-CARRY')
@MODES
def test_the_context_panel_at_a_blocked_merge_names_the_stop_scene(tmp_path, edit_mode):
    repo, story, scenes, _ = merge_book(tmp_path, True, author_draft)
    editor_role(repo, story, edit_mode)
    shown = panel(repo, scenes[3])
    assert (shown['available'], shown['reason']) == (False, CARRY_BLOCKED.replace('{p0}', scenes[1].title))


def draft_edit(repo, story, scene, way):
    """The request of a separate editor over the draft of the scene."""
    return {'stage': editor_request(story, scene, 'stage'), 'edit_loop': loop_request(repo, story, scene, 'draft')}[way]


@pytest.mark.req('EDITOR-CARRY')
@WAYS
@MODES
def test_a_stale_draft_behind_the_stop_names_the_stop_and_the_order(tmp_path, edit_mode, way):
    repo, story, scenes = loop_book(tmp_path, edit_mode)
    save_manual_prose(repo, scenes[2].id, 'Новий текст.', repo.get_scene(scenes[2].id).revision)
    result = preview(repo, draft_edit(repo, story, scenes[3], way))
    assert (result['ready'], result['reason'], 'can_confirm' in result) == (False, STALE_DRAFT_AT_THE_STOP, False)


@pytest.mark.req('EDITOR-CARRY')
@pytest.mark.parametrize('edit_mode', ['diff', 'patches'])
def test_the_chat_names_the_stop_for_a_stale_draft(tmp_path, edit_mode):
    repo, story, scenes = loop_book(tmp_path, edit_mode)
    save_manual_prose(repo, scenes[2].id, 'Новий текст.', repo.get_scene(scenes[2].id).revision)
    with pytest.raises(ValueError) as refused:
        stage_task(repo, scenes[3].id, 'edit')
    assert str(refused.value) == STALE_DRAFT_AT_THE_STOP


@pytest.mark.req('EDITOR-CARRY')
@pytest.mark.parametrize('way,expected', [('stage', STALE_MATERIAL), ('edit_loop', STALE_SOURCE)])
@pytest.mark.parametrize('edit_mode', ['diff', 'patches'])
def test_a_stale_draft_keeps_its_text_while_the_carry_moves(tmp_path, edit_mode, way, expected):
    repo, story, scenes = carry_book(tmp_path, False, edit_mode)
    save_manual_prose(repo, scenes[2].id, 'Новий текст.', repo.get_scene(scenes[2].id).revision)
    assert preview(repo, draft_edit(repo, story, scenes[3], way))['reason'] == expected


@pytest.mark.req('EDITOR-CARRY')
@pytest.mark.parametrize('way,expected', [('stage', STALE_MATERIAL), ('edit_loop', STALE_SOURCE)])
@MODES
def test_a_stale_draft_keeps_its_text_without_a_carry(tmp_path, edit_mode, way, expected):
    repo, story, scenes = book(tmp_path, 2)
    editor_role(repo, story, edit_mode)
    new_memory(repo, scenes[0])
    run_carries(repo, story.id)
    approve_all(repo, story.id)
    assert preview(repo, draft_edit(repo, story, scenes[1], way))['reason'] == expected


@pytest.mark.req('EDITOR-CARRY')
@MODES
def test_an_unchecked_prose_behind_the_stop_keeps_its_text(tmp_path, edit_mode):
    repo, story, scenes = failed_book(tmp_path, 4)
    run_carries(repo, story.id)
    editor_role(repo, story, edit_mode)
    assert scene_links(repo.context_view(story.id), scenes[2].id)['prose'].status == 'unchecked'
    assert preview(repo, loop_request(repo, story, scenes[2], 'prose'))['reason'] == STALE_SOURCE


@pytest.mark.req('EDITOR-CARRY')
@pytest.mark.parametrize('workflow,marks,expected', [('single', {}, STALE_MATERIAL), ('loop', {'editor_loop': True}, STALE_SOURCE)])
def test_a_resumed_scene_run_keeps_its_text_for_a_stale_draft(tmp_path, workflow, marks, expected):
    """Right after the stop, where the scene itself does not wait: the edit task gets as far as its stale draft."""
    repo, story, scenes = after_the_stop_book(tmp_path, 'diff')
    save_manual_prose(repo, scenes[1].id, 'Новий текст.', repo.get_scene(scenes[1].id).revision)
    assert preview(repo, draft_edit(repo, story, scenes[2], 'stage'))['reason'] == STALE_DRAFT_AT_THE_STOP
    request = RunRequest(story_id=story.id, scene_id=scenes[2].id, mode='scene', edit_pass_limit=2,
                         edit_workflow=workflow)
    run = stored_run(repo, story, request, [task('edit', scenes[2], **marks)], 0, 'failed')
    assert pending_preview(repo, run)['reason'] == expected


# Only the approval: accepting the prose as the author's own or updating the brief would make the draft really stale.
APPROVE_PROSE = ('Сцена «{}»: прозу не перевірено, тому чернетка вважається застарілою — затвердьте відповідність прози завданню, '
                 'не змінюючи тексту')
APPROVE_BRIEF = 'Сцена «{}»: завдання не перевірено, тому чернетка вважається застарілою — затвердьте завдання, не змінюючи його'


def unapproved_book(tmp_path, edit_mode):
    """The carry has just stopped and nothing is approved: the prose of scenes 2 and 3 is unchecked, and the draft of
    scene 4 is stale only because of it."""
    repo, story, scenes = failed_book(tmp_path, 4)
    run_carries(repo, story.id)
    editor_role(repo, story, edit_mode)
    old = [repo.get_scene(scene.id).heads['prose'] for scene in scenes[1:3]]
    assert sorted((r.reason, r.version_id) for r in draft_reasons(repo, story, scenes[3])) == sorted(('source_stale', id) for id in old)
    return repo, story, scenes


def approve_link(repo, story, scene, link):
    state = scene_links(repo.context_view(story.id), scene.id)[link]
    assert state.status == 'unchecked'
    decide_link(repo, scene.id, link, 'approve', state.fingerprint, marker_of(repo, scene.id, link))


@pytest.mark.req('EDITOR-CARRY')
@WAYS
@pytest.mark.parametrize('edit_mode,after', [('diff', (True, None)), ('patches', (True, None)), ('prose', (False, NEEDS_CONSENT))])
def test_a_draft_stale_through_unchecked_prose_names_each_scene_in_turn(tmp_path, edit_mode, after, way):
    repo, story, scenes = unapproved_book(tmp_path, edit_mode)
    request = draft_edit(repo, story, scenes[3], way)
    first = preview(repo, request)
    assert (first['ready'], first['reason'], 'can_confirm' in first) == (False, APPROVE_PROSE.format('Сцена 1'), False)
    approve_link(repo, story, scenes[1], 'prose')
    assert preview(repo, request)['reason'] == APPROVE_PROSE.format('Сцена 2')
    approve_link(repo, story, scenes[2], 'prose')
    last = preview(repo, request)
    assert (last['ready'], last['reason']) == after


@pytest.mark.req('EDITOR-CARRY')
def test_the_chat_names_the_unchecked_prose_of_a_stale_draft(tmp_path):
    repo, story, scenes = unapproved_book(tmp_path, 'diff')
    with pytest.raises(ValueError) as refused:
        stage_task(repo, scenes[3].id, 'edit')
    assert str(refused.value) == APPROVE_PROSE.format('Сцена 1')


@pytest.mark.req('EDITOR-CARRY')
def test_the_context_panel_names_the_unchecked_prose_of_a_stale_draft(tmp_path):
    repo, story, scenes = unapproved_book(tmp_path, 'diff')
    shown = panel(repo, scenes[3], editor_source_head='draft', editor_source_version_id=repo.get_scene(scenes[3].id).heads['draft'])
    assert (shown['available'], shown['reason']) == (False, APPROVE_PROSE.format('Сцена 1'))


@pytest.mark.req('EDITOR-CARRY')
@WAYS
@pytest.mark.parametrize('edit_mode', ['diff', 'prose'])
def test_a_draft_stale_through_its_own_unchecked_brief_names_the_brief(tmp_path, edit_mode, way):
    repo, story, scenes = loop_book(tmp_path, edit_mode)
    # The author confirmed a card change, so the links of the scene are to be checked again.
    invalidate_links(repo, story.id, [scenes[3].id], InvalidationReason(kind='character', ids=['olena']))
    assert [(r.reason, r.version_id) for r in draft_reasons(repo, story, scenes[3])] == [
        ('source_stale', repo.get_scene(scenes[3].id).heads['brief'])]
    request = draft_edit(repo, story, scenes[3], way)
    assert preview(repo, request)['reason'] == APPROVE_BRIEF.format('Сцена 3')
    approve_link(repo, story, scenes[3], 'brief')
    assert draft_reasons(repo, story, scenes[3]) == []


@pytest.mark.req('EDITOR-CARRY')
@WAYS
def test_a_draft_stale_through_a_discrepancy_names_its_scene(tmp_path, way):
    repo, story, scenes = unapproved_book(tmp_path, 'diff')
    state = scene_links(repo.context_view(story.id), scenes[1].id)['prose']
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        write_verdict(db, LinkVerdict(id=new_id(), story_id=story.id, scene_id=scenes[1].id, link='prose', inputs=state.inputs,
                                      fingerprint=state.fingerprint, source='auditor', outcome='discrepancy', created_at=now()))
    assert preview(repo, draft_edit(repo, story, scenes[3], way))['reason'] == (
        'Сцена «Сцена 1»: у зв’язках знайдено розбіжність — перегляньте її перед запуском')


@pytest.mark.req('EDITOR-CARRY')
@WAYS
@MODES
def test_an_unchecked_prose_beside_new_earlier_prose_names_the_stop(tmp_path, edit_mode, way):
    repo, story, scenes = unapproved_book(tmp_path, edit_mode)
    save_manual_prose(repo, scenes[2].id, 'Новий текст.', repo.get_scene(scenes[2].id).revision)
    assert scene_links(repo.context_view(story.id), scenes[1].id)['prose'].status == 'unchecked'
    assert preview(repo, draft_edit(repo, story, scenes[3], way))['reason'] == STALE_DRAFT_AT_THE_STOP


@pytest.mark.req('EDITOR-CARRY')
@pytest.mark.parametrize('way,expected', [('stage', STALE_MATERIAL), ('edit_loop', STALE_SOURCE)])
def test_a_draft_stale_through_unchecked_prose_keeps_its_text_while_the_carry_moves(tmp_path, way, expected):
    repo, story, scenes = failed_book(tmp_path, 4)
    editor_role(repo, story, 'diff')
    assert preview(repo, draft_edit(repo, story, scenes[3], way))['reason'] == expected


@pytest.mark.req('EDITOR-CARRY')
@pytest.mark.parametrize('text,expected', [
    (APPROVE_BRIEF.format('Ранок'), 'Scene “Ранок”: the brief has not been checked, so the draft counts as outdated — approve the brief '
                                    'without changing it'),
    (APPROVE_PROSE.format('Ранок'), 'Scene “Ранок”: the prose has not been checked, so the draft counts as outdated — approve that the '
                                    'prose matches the brief without changing the text'),
])
def test_the_approvals_of_a_stale_draft_have_both_texts(text, expected):
    assert (diagnostic(text, 'uk'), diagnostic(text, 'en')) == (text, expected)


@pytest.mark.req('EDITOR-CARRY')
def test_the_refusal_of_a_moving_carry_names_this_action():
    assert CARRY_PENDING == 'Пам’ять переноситься: ця дія стане доступна, коли перенос пам’яті дійде до сцени'
    assert diagnostic(CARRY_PENDING, 'en') == (
        'Memory is being carried: this action becomes available once the memory carry reaches the scene')


APPROVAL_SCOPE = 'Підтвердження пам’яті дозволено лише для окремого етапу пам’яті або редактора'


@pytest.mark.req('EDITOR-CARRY')
def test_the_refusal_of_a_misplaced_consent_names_the_editor(tmp_path):
    with pytest.raises(ValidationError, match=APPROVAL_SCOPE):
        RunRequest(story_id='s', scene_id='x', mode='stage', stage='draft', memory_approval='0' * 64)
    repo, story, scenes = book(tmp_path, 2)
    with pytest.raises(ValueError, match='^Підтвердження пам’яті дозволено лише для її оновлення або редактури$'):
        build_context(repo, scenes[1].id, 'brief', RoleSettings(provider=ProviderSettings(model='m')), memory_approval='0' * 64)


@pytest.mark.req('EDITOR-CARRY')
@pytest.mark.parametrize('text,expected', [
    (WAITS_FOR_THE_STOP, 'The memory carry stopped at scene “Сцена 1”: this action waits until you create a new memory for that '
                         'scene or rebuild memory from it'),
    (STALE_DRAFT_AT_THE_STOP, 'The draft is outdated, and a new one cannot be created while the memory carry is stopped at scene '
                              '“Сцена 1”. Create a new memory for that scene. From now on, edit from the last scene to the first.'),
    (START_AGAIN, 'The memory of previous scenes has changed; start the editor again'),
    (APPROVAL_SCOPE, 'Memory approval is allowed only for a standalone memory stage or the editor'),
    ('Підтвердження пам’яті дозволено лише для її оновлення або редактури', 'Memory approval is allowed only for updating memory or editing'),
])
def test_the_refusals_of_the_editor_have_an_english_text(text, expected):
    assert diagnostic(text, 'en') == expected


MEMORY_HEADER = 'ЗДІЙСНЕНІ ПОДІЇ — ПЕРЕВІРЕНА ПАМ’ЯТЬ'


def stalled_book(tmp_path, state):
    """Four scenes; the carry of the new memory of scene 1 is left in `state` before it reached scene 2."""
    repo, story, scenes = carry_book(tmp_path, False, 'prose')
    run = carry_runs(repo, story.id)[-1]
    run.state = state
    repo.save_run(run)
    return repo, story, scenes


@pytest.mark.req('EDITOR-CARRY')
@pytest.mark.parametrize('state', ['paused', 'failed', 'interrupted'])
@WAYS
def test_the_prose_editor_waits_for_a_carry_run_that_can_be_resumed(tmp_path, way, state):
    repo, story, scenes = stalled_book(tmp_path, state)
    result = preview(repo, editor_request(story, scenes[3], way))
    assert (result['ready'], result['reason'], result['reason_code'], 'can_confirm' in result) == (
        False, CARRY_PENDING, 'carry_pending', False)


@pytest.mark.req('EDITOR-CARRY')
@WAYS
def test_an_editor_without_a_role_waits_for_a_moving_carry(tmp_path, way):
    repo, story, scenes = failed_book(tmp_path, 4)
    result = preview(repo, editor_request(story, scenes[3], way))
    assert (result['ready'], result['reason'], result['reason_code']) == (False, CARRY_PENDING, 'carry_pending')


@pytest.mark.req('EDITOR-CARRY')
@pytest.mark.parametrize('mode', ['scene', 'remaining'])
@pytest.mark.parametrize('edit_mode', ['diff', 'patches', 'prose'])
def test_batch_runs_wait_whatever_the_editor_mode(tmp_path, edit_mode, mode):
    repo, story, scenes = carry_book(tmp_path, True, edit_mode)
    for role in ('planner', 'writer', 'memory'):
        save_role_settings(repo, story.id, role, RoleSettings(provider=ProviderSettings(model='m')), repo.get_story(story.id).revision)
    result = preview(repo, RunRequest(story_id=story.id, scene_id=scenes[3].id, mode=mode))
    assert (result['ready'], result['reason'], result['reason_code'], 'can_confirm' in result) == (
        False, CARRY_BLOCKED.replace('{p0}', scenes[1].title), 'carry_blocked', False)


@pytest.mark.req('EDITOR-CARRY')
@pytest.mark.parametrize('edit_mode', ['diff', 'patches'])
def test_a_scene_run_already_at_its_edit_makes_the_call_without_the_memory(tmp_path, edit_mode):
    repo, story, scenes = loop_book(tmp_path, edit_mode)
    request = RunRequest(story_id=story.id, scene_id=scenes[3].id, mode='scene', edit_workflow='loop', edit_pass_limit=1)
    run = stored_run(repo, story, request, [task('edit', scenes[3], editor_loop=True)], 0, 'running')
    draft = source_text(repo, scenes[3], 'draft')
    editor = Editor(says({'diff': draft, 'patches': '{"edits":[]}'}[edit_mode]))
    RunCoordinator(repo, lambda _: editor)._execute(run.id)
    finished = repo.get_run(run.id)
    assert (finished.state, finished.error, len(editor.contexts)) == ('completed', None, 1)
    assert repo.get_scene(scenes[2].id).heads['memory'] not in editor.contexts[0].input_refs


@pytest.mark.req('EDITOR-CARRY')
@WAYS
@pytest.mark.parametrize('edit_mode', ['diff', 'patches'])
def test_a_missing_merge_without_a_carry_does_not_stop_an_editor_without_memory(tmp_path, edit_mode, way):
    repo, story, scenes = thread_book(tmp_path, 'A A B A+B')
    editor_role(repo, story, edit_mode)
    author_draft(repo, story, scenes[3])
    result = preview(repo, editor_request(story, scenes[3], way))
    assert (result['ready'], result['reason'], result.get('reason_code')) == (True, None, None)


@pytest.mark.req('EDITOR-CARRY')
@pytest.mark.parametrize('stage', ['brief', 'draft'])
def test_other_stages_after_a_merge_with_a_memory_wait_for_the_stop(tmp_path, stage):
    repo, story, scenes, _ = merge_book(tmp_path, True)
    role = RoleSettings(provider=ProviderSettings(model='m'))
    save_role_settings(repo, story.id, {'brief': 'planner', 'draft': 'writer'}[stage], role, repo.get_story(story.id).revision)
    result = preview(repo, RunRequest(story_id=story.id, scene_id=scenes[3].id, mode='stage', stage=stage))
    assert (result['ready'], result['reason'], result['reason_code'], 'merge_key' in result) == (
        False, CARRY_BLOCKED.replace('{p0}', scenes[1].title), 'carry_blocked', False)


@pytest.mark.req('EDITOR-CARRY')
def test_a_short_prose_flashback_asks_for_the_consent_and_reads_no_memory(tmp_path):
    repo, story, scenes = loop_book(tmp_path)
    plain = loop_context(repo, scenes[3].id, RoleSettings(provider=ProviderSettings(model='editor'), edit_mode='prose'),
                         repo.get_scene(scenes[3].id).heads['draft'], memory_approval=fingerprint_of(repo, story, scenes[3]))
    assert MEMORY_HEADER in plain.user_text  # the same scene before it became a flashback
    repo.update_scene_metadata(scenes[3].id, {'flashback': True}, repo.get_scene(scenes[3].id).revision)
    approve_all(repo, story.id)
    author_draft(repo, story, scenes[3])
    asked = preview(repo, loop_request(repo, story, scenes[3], 'draft'))
    assert (asked['ready'], asked['reason'], asked['can_confirm']) == (False, NEEDS_CONSENT, True)
    editor = Editor(says('Анна тихо прийшла.'), says('Анна тихо прийшла.'))
    _, run = run_loop(repo, loop_request(repo, story, scenes[3], 'draft', memory_approval=asked['memory_review']['fingerprint']), editor)
    assert (run.state, run.error) == ('needs_review', None)
    assert MEMORY_HEADER not in editor.contexts[0].user_text


@pytest.mark.req('EDITOR-CARRY')
def test_the_chat_prose_editor_is_refused_in_the_first_scene_of_an_arc(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    arcs(repo, story, scenes, ['A', 'A', 'B', 'A'], scenes[2])
    assert chat_refusals(repo, scenes[2]) == (WAITS_FOR_THE_STOP, WAITS_FOR_THE_STOP)


@pytest.mark.req('EDITOR-CARRY')
@pytest.mark.parametrize('edit_mode,after', [('diff', (True, None, False)), ('prose', (False, NEEDS_CONSENT, True))])
def test_an_outdated_draft_accepted_by_the_author_can_be_edited(tmp_path, edit_mode, after):
    repo, story, scenes = loop_book(tmp_path, edit_mode)
    save_manual_prose(repo, scenes[2].id, 'Новий текст.', repo.get_scene(scenes[2].id).revision)
    request = loop_request(repo, story, scenes[3], 'draft')
    assert preview(repo, request)['reason'] == STALE_DRAFT_AT_THE_STOP
    shown = repo.preview_acceptance(scenes[3].id, request.editor_source_version_id)
    repo.accept_version(scenes[3].id, request.editor_source_version_id, shown.expected_revision, shown.preview_fingerprint)
    result = preview(repo, loop_request(repo, story, scenes[3], 'draft'))
    assert (result['ready'], result['reason'], result.get('can_confirm', False)) == after
    save_manual_prose(repo, scenes[2].id, 'Ще новіший текст.', repo.get_scene(scenes[2].id).revision)
    assert preview(repo, loop_request(repo, story, scenes[3], 'draft'))['reason'] == STALE_DRAFT_AT_THE_STOP


@pytest.mark.req('EDITOR-CARRY')
def test_a_draft_stale_through_an_unchecked_memory_keeps_the_text_of_that_memory(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'diff')
    arcs(repo, story, scenes, [['A', 'B'], 'A', 'A', 'B'], scenes[3])
    # In arc B scene 4 follows scene 1, before the stop: that memory waits for nothing. The snapshot names it as the only source.
    memory = repo.get_version(repo.get_scene(scenes[0].id).heads['memory'])
    snapshot = draft_snapshot(repo, scenes[3]).model_copy(update={'scope': 'draft', 'selectors': [], 'refs': {memory.id: memory.sha256}})
    draft = repo.save_version(story.id, scenes[3].id, 'draft', 'Олена прийшла в парк.', [memory.id], None, dependency_snapshot=snapshot)
    repo.set_head(scenes[3].id, 'draft', draft.id, repo.get_scene(scenes[3].id).revision)
    save_manual_prose(repo, scenes[0].id, 'Новий текст.', repo.get_scene(scenes[0].id).revision)
    assert [(r.reason, r.version_id) for r in draft_reasons(repo, story, scenes[3])] == [('source_stale', memory.id)]
    assert preview(repo, loop_request(repo, story, scenes[3], 'draft'))['reason'] == (
        STALE_LINK[('memory', 'unchecked')].replace('{p0}', scenes[0].title))
