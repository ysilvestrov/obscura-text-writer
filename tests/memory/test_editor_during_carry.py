"""Freshness of a draft and of accepted memory while a memory carry is stopped (the spec sections come with the harness plan)."""

import pytest
from pydantic import ValidationError

from storygen.authoring.blueprints import save_role_settings
from storygen.characters.extract_plan import NO_BUDGET_LIMIT
from storygen.dependency_models import DependencyChange, MemoryReuseApproval
from storygen.domain import SceneCreate, new_id
from storygen.generation.context import build_context
from storygen.generation.dependencies import save_manual_draft, save_manual_prose
from storygen.generation.readiness import pending_preview, preview
from storygen.generation.worker import RunCoordinator
from storygen.memory import reuse
from storygen.memory.carry import CARRY_BLOCKED, CARRY_PENDING, carry_blocks, carry_refused
from storygen.memory.previous import MERGE_REQUIRED
from storygen.providers.models import ProviderSettings, RoleSettings
from storygen.providers.streaming import GenerationEvent
from storygen.run_models import Run, RunRequest
from storygen.storage.book_structure import put_structure
from storygen.storage.link_decisions import decide_link
from storygen.storage.links import link_state, scene_links
from storygen.storage.snapshots import compare_snapshot, freshness
from tests.memory.test_memory_carry import failed_book, memory_on_previous, new_memory, run_carries
from tests.generation.test_clothing_same_day import HINT, role as clothing_role, three_scenes, with_brief
from tests.generation.test_readiness_resume_cost import stored_run, task
from tests.link_helpers import approve_links as approve_all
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


def test_the_prose_editor_loop_still_waits_for_a_stopped_carry(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    result = preview(repo, editor_request(story, scenes[3], 'edit_loop'))
    assert (result['ready'], result['reason'], result['reason_code']) == (
        False, CARRY_BLOCKED.replace('{p0}', scenes[1].title), 'carry_blocked')


@pytest.mark.parametrize('way', ['stage', 'edit_loop'])
def test_an_errors_only_scene_of_a_prose_story_ignores_the_carry(tmp_path, way):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    repo.update_scene_stylist_mode(scenes[3].id, 'errors', repo.get_scene(scenes[3].id).revision)
    result = preview(repo, editor_request(story, scenes[3], way))
    assert (result['ready'], result['reason'], result.get('reason_code')) == (True, None, None)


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


def test_the_prose_editor_offers_the_old_memory_behind_a_stopped_carry(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    result = preview(repo, editor_request(story, scenes[3], 'stage'))
    assert (result['ready'], result['can_confirm'], result['reason'], result['carry_blocked_scene']) == (
        False, True, NEEDS_CONSENT, scenes[1].title)
    assert result['memory_review']['memory_id'] == repo.get_scene(scenes[2].id).heads['memory']
    assert (result['calls'], result['auto_retries'], result.get('reason_code')) == (2, 1, None)
    assert result['cost'] == {'per_call_usd': None, 'total_usd': None, 'reason': None}  # a local model has no price


def test_the_right_consent_makes_the_prose_editor_ready(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    result = preview(repo, approved_request(repo, story, scenes[3]))
    assert (result['ready'], result['reason'], 'can_confirm' in result) == (True, None, False)


def test_a_wrong_consent_is_refused(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    request = editor_request(story, scenes[3], 'stage').model_copy(update={'memory_approval': '0' * 64})
    result = preview(repo, request)
    assert (result['ready'], result['reason'], 'can_confirm' in result) == (False, CHANGED, False)


def test_an_unneeded_consent_is_refused(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    request = approved_request(repo, story, scenes[3])
    fix_the_stop(repo, story, scenes)
    result = preview(repo, request)
    assert (result['ready'], result['reason'], 'can_confirm' in result) == (False, CHANGED, False)


def test_a_consent_outside_a_carry_is_refused_even_when_its_fingerprint_fits(tmp_path):
    repo, story, scenes = book(tmp_path, 2)
    save_role_settings(repo, story.id, 'editor', RoleSettings(provider=ProviderSettings(model='editor')), repo.get_story(story.id).revision)
    save_manual_prose(repo, scenes[0].id, 'Новий текст.', repo.get_scene(scenes[0].id).revision)
    result = preview(repo, approved_request(repo, story, scenes[1]))
    assert (result['ready'], result['reason'], 'can_confirm' in result) == (False, CHANGED, False)


@pytest.mark.parametrize('edit_mode', ['diff', 'patches'])
def test_a_consent_for_an_editor_without_memory_is_refused(tmp_path, edit_mode):
    repo, story, scenes = carry_book(tmp_path, True, edit_mode)
    request = approved_request(repo, story, scenes[3])
    assert preview(repo, request)['reason'] == CHANGED
    with pytest.raises(ValueError, match=f'^{CHANGED}$'):
        build_context(repo, scenes[3].id, 'edit', RoleSettings(provider=ProviderSettings(model='editor'), edit_mode=edit_mode),
                      memory_approval=request.memory_approval)


def test_a_moving_carry_refuses_a_fitting_consent(tmp_path):
    repo, story, scenes = carry_book(tmp_path, False, 'prose')
    result = preview(repo, approved_request(repo, story, scenes[3]))
    assert (result['ready'], result['reason'], result['reason_code']) == (False, CARRY_PENDING, 'carry_pending')


def test_other_refusals_come_before_the_consent(tmp_path):
    repo, story, scenes = failed_book(tmp_path, 4)
    run_carries(repo, story.id)
    save_role_settings(repo, story.id, 'editor', RoleSettings(provider=ProviderSettings(model='editor')), repo.get_story(story.id).revision)
    assert scene_links(repo.context_view(story.id), scenes[2].id)['brief'].status == 'unchecked'
    result = preview(repo, editor_request(story, scenes[2], 'stage'))
    assert (result['ready'], result['reason']) == (False, BRIEF_UNCHECKED.replace('{p0}', scenes[2].title))
    assert ('can_confirm' in result, 'memory_review' in result, 'carry_blocked_scene' in result) == (False, False, False)


def test_the_fingerprint_ignores_the_scene_itself_and_follows_earlier_prose(tmp_path):
    repo, story, scenes = stopped_book(tmp_path)
    before = fingerprint_of(repo, story, scenes[3])
    save_manual_draft(repo, scenes[3].id, 'Інша чернетка.', repo.get_scene(scenes[3].id).revision)
    assert fingerprint_of(repo, story, scenes[3]) == before
    save_manual_prose(repo, scenes[2].id, 'Новий текст.', repo.get_scene(scenes[2].id).revision)
    assert fingerprint_of(repo, story, scenes[3]) != before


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


def test_a_consent_overtaken_by_the_carry_calls_nothing(tmp_path, monkeypatch):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    editor = Editor()
    coordinator = RunCoordinator(repo, lambda _: editor)
    run = coordinator.enqueue(approved_request(repo, story, scenes[3]), 'approved')
    fix_the_stop(repo, story, scenes)
    one_run(coordinator, monkeypatch)
    current = coordinator.get_run(run.id)
    assert (current.state, current.error, editor.contexts) == ('failed', CHANGED, [])


def test_a_newly_queued_carry_does_not_void_the_consent(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    editor = Editor(edited)
    coordinator = RunCoordinator(repo, lambda _: editor)
    run = coordinator.enqueue(approved_request(repo, story, scenes[3]), 'approved')
    memory_on_previous(repo, scenes[1], keep=lambda event: event.operation == 'add')
    assert carry_refused(repo.context_view(story.id), scenes[3].id).code == 'carry_pending'
    coordinator._execute(run.id)
    assert (coordinator.get_run(run.id).state, len(editor.contexts)) == ('completed', 1)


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
    assert moved != [old_memory]
    assert (attempt.state, repo.get_scene(scenes[3].id).heads['prose']) == ('completed', attempt.result_version_id)
    assert repo.read_text(attempt.result_version_id) == EDITED


def insert_scene_before(repo, story, scenes, target):
    """The author inserts an empty scene right before `target`, an index of `scenes`."""
    added = repo.create_scene(story.id, SceneCreate(title='Вставлена', beats='Коридор'))
    order = [scene.id for scene in scenes]
    order.insert(target, added.id)
    repo.reorder_scenes(story.id, order, repo.get_story(story.id).revision)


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


def test_the_first_scene_of_an_arc_needs_no_consent(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    arcs(repo, story, scenes, ['A', 'A', 'B', 'A'], scenes[2])
    result = preview(repo, editor_request(story, scenes[2], 'stage'))
    assert (result['reason'], result['ready'], 'can_confirm' in result) == (None, True, False)


def test_a_missing_merge_is_still_a_refusal(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    arcs(repo, story, scenes, ['A', 'A', 'B', ['A', 'B']], scenes[3])
    result = preview(repo, editor_request(story, scenes[3], 'stage'))
    assert (result['ready'], result['reason'], result['reason_code'], 'can_confirm' in result) == (
        False, MERGE_REQUIRED, 'memory_merge_required', False)


def stopped_edit(repo, story, scene, request):
    return stored_run(repo, story, request, [task('edit', scene)], 0, 'failed')


@pytest.mark.parametrize('approval', [None, '0' * 64])
def test_resume_without_a_matching_consent_refuses_plainly(tmp_path, approval):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    request = editor_request(story, scenes[3], 'stage').model_copy(update={'memory_approval': approval})
    result = pending_preview(repo, stopped_edit(repo, story, scenes[3], request))
    assert (result['ready'], result['reason'], 'can_confirm' in result) == (False, START_AGAIN, False)
    assert ('memory_review' in result, 'carry_blocked_scene' in result) == (False, False)


def test_resume_with_the_matching_consent_is_ready(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    result = pending_preview(repo, stopped_edit(repo, story, scenes[3], approved_request(repo, story, scenes[3])))
    assert (result['ready'], result['reason'], result['calls']) == (True, None, 2)


def test_resume_after_the_carry_refuses_plainly(tmp_path):
    repo, story, scenes = carry_book(tmp_path, True, 'prose')
    run = stopped_edit(repo, story, scenes[3], approved_request(repo, story, scenes[3]))
    fix_the_stop(repo, story, scenes)
    result = pending_preview(repo, run)
    assert (result['ready'], result['reason'], 'can_confirm' in result) == (False, START_AGAIN, False)


@pytest.mark.parametrize('fields', [{'mode': 'stage', 'stage': 'edit'}, {'mode': 'edit_loop'}, {'mode': 'stage', 'stage': 'memory'}])
def test_memory_approval_is_accepted_for_the_editor_and_memory(fields):
    assert RunRequest(story_id='s', scene_id='c', memory_approval='a' * 64, **fields).memory_approval == 'a' * 64


@pytest.mark.parametrize('fields', [{'mode': 'stage', 'stage': 'brief'}, {'mode': 'stage', 'stage': 'draft'}, {'mode': 'scene'},
                                    {'mode': 'remaining'}])
def test_memory_approval_is_accepted_for_the_editor_only(fields):
    with pytest.raises(ValidationError, match='Підтвердження пам’яті дозволено лише'):
        RunRequest(story_id='s', scene_id='c', memory_approval='a' * 64, **fields)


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
