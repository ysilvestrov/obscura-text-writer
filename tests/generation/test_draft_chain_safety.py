"""DRAFT-CHAIN: what the author does while a step waits, runs or stands — a changed draft, a pause, a closed program."""
import threading

import pytest

from storygen.authoring.comments import CommentPayload
from storygen.generation import draft_chain
from storygen.generation.dependencies import save_manual_draft, save_manual_prose
from storygen.generation.draft_chain import CONTINUE_INSTEAD, NOTES_ADDED, PAUSED, TERMS_CHANGED, TEXT_CHANGED, advance, chain_state, continue_chain
from storygen.generation.draft_chain_plan import REPLACES_DRAFT, chain_plan, continue_plan
from storygen.generation.worker import RunCoordinator
from storygen.providers.models import ProviderSettings
from tests.generation.draft_chain_fixtures import DRAFT, FINAL, NOTE, Book, notes, role
from tests.generation.test_audit_run import drive

BROKEN = RuntimeError('збій')
OWN = 'Мій текст.'


def write_own(book):
    save_manual_draft(book.repo, book.scene.id, OWN, book.repo.get_scene(book.scene.id).revision)


def add_instruction(book):
    scene = book.repo.get_scene(book.scene.id)
    book.repo.save_draft_with_comments(scene.id, DRAFT, book.repo.get_version(scene.heads['draft']).content_format, scene.revision, 0,
                                       CommentPayload(general='Моя вказівка', comments=[]), expected_source_version_id=scene.heads['draft'])


def go_on(book, run):
    return continue_chain(book.worker, run.id, continue_plan(book.worker, run.id)['plan_fingerprint'])


def finish(book, run):
    for _ in range(4 - ('draft', 'edit', 'literary', 'rewrite').index(run.request.draft_chain.step)):
        run = book.step(run)
    return run


# --- the scene changed before the step began

@pytest.mark.parametrize(('change', 'reason', 'final', 'text'), [(write_own, TEXT_CHANGED, True, OWN), (add_instruction, NOTES_ADDED, False, DRAFT)])
@pytest.mark.req('DRAFT-CHAIN')
def test_a_change_before_the_review_begins_stops_it_without_a_call(tmp_path, change, reason, final, text):
    book = Book(tmp_path)
    run = book.until('literary')
    change(book)
    last = book.step(run)
    assert (last.id, book.stop_of(last), book.text('draft'), 'literary' in book.gateway.calls) == (run.id, ('literary', reason, final), text, False)


@pytest.mark.parametrize(('change', 'reason'), [(write_own, TEXT_CHANGED), (add_instruction, NOTES_ADDED)])
@pytest.mark.req('DRAFT-CHAIN')
def test_a_failed_review_is_not_continued_over_a_changed_scene(tmp_path, change, reason):
    book = Book(tmp_path, literary=[BROKEN, notes(NOTE)])
    failed = book.step(book.until('literary'))
    change(book)
    plan = continue_plan(book.worker, failed.id)
    assert (plan['ready'], plan['reason']) == (False, reason)


@pytest.mark.req('DRAFT-CHAIN')
def test_a_review_lost_after_its_notes_were_written_is_repeated(tmp_path, monkeypatch):
    book = Book(tmp_path)
    run = book.until('literary')
    with monkeypatch.context() as patch:
        patch.setattr('storygen.generation.literary_run._line', lambda done: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            drive(book.worker, run.id)
    book.worker.recover_interrupted()
    finish(book, go_on(book, book.repo.get_run(run.id)))
    assert book.text('draft') == FINAL


@pytest.mark.req('DRAFT-CHAIN')
def test_a_draft_written_while_the_first_step_waits_is_kept_until_the_author_agrees(tmp_path):
    book = Book(tmp_path)
    run = book.start()
    write_own(book)
    stopped = book.step(run)
    assert (stopped.state, stopped.error, book.text('draft'), book.gateway.calls) == ('failed', TEXT_CHANGED, OWN, [])
    assert continue_plan(book.worker, run.id)['warnings'] == [REPLACES_DRAFT]
    finish(book, go_on(book, stopped))
    assert book.text('draft') == FINAL


@pytest.mark.req('DRAFT-CHAIN')
def test_a_draft_older_than_the_chain_needs_no_warning(tmp_path):
    book = Book(tmp_path, draft=[BROKEN])
    write_own(book)
    assert continue_plan(book.worker, book.step(book.start()).id)['warnings'] == []


def write_own_prose(book):
    save_manual_prose(book.repo, book.scene.id, OWN, book.repo.get_scene(book.scene.id).revision)


@pytest.mark.req('DRAFT-CHAIN')
def test_a_prose_written_before_the_edits_began_is_kept_until_the_author_agrees(tmp_path):
    book = Book(tmp_path)
    edit = book.until('edit')
    write_own_prose(book)
    stopped = book.step(edit)
    assert (stopped.state, stopped.error, book.text('prose'), book.gateway.calls) == ('failed', TEXT_CHANGED, OWN, ['draft'])
    assert continue_plan(book.worker, edit.id)['replaces_prose'] is True
    finish(book, go_on(book, stopped))
    assert book.text('draft') == FINAL


@pytest.mark.req('DRAFT-CHAIN')
def test_a_prose_written_during_the_draft_is_kept(tmp_path):
    book = Book(tmp_path)
    book.gateway.during['draft'] = lambda: write_own_prose(book)
    book.step(book.step(book.start()))
    assert (book.text('prose'), 'edit' in book.gateway.calls) == (OWN, False)


@pytest.mark.req('DRAFT-CHAIN')
@pytest.mark.parametrize(('step', 'name'), [('draft', 'writer'), ('edit', 'editor'), ('literary', 'literary'), ('rewrite', 'writer')])
def test_a_role_changed_while_its_step_waits_is_not_called(tmp_path, step, name):
    book = Book(tmp_path)
    run = book.until(step)
    calls = list(book.gateway.calls)
    role(book.repo, book.story.id, name, provider=ProviderSettings(model='дорожча'))
    stopped = book.step(run)
    assert (stopped.id, stopped.state, stopped.error, book.gateway.calls) == (run.id, 'failed', TERMS_CHANGED, calls)
    finish(book, go_on(book, stopped))
    assert book.text('draft') == FINAL


@pytest.mark.req('DRAFT-CHAIN')
def test_an_editor_changed_between_its_passes_is_not_called(tmp_path):
    book = Book(tmp_path)
    run = book.until('edit')
    book.gateway.during['edit'] = lambda: role(book.repo, book.story.id, 'editor', provider=ProviderSettings(model='дорожча'))
    stopped = book.step(run)
    assert (stopped.state, stopped.error, book.gateway.calls) == ('failed', TERMS_CHANGED, ['draft', 'edit'])


@pytest.mark.req('DRAFT-CHAIN')
def test_the_end_names_the_accepted_rewrite_and_not_a_later_draft(tmp_path, monkeypatch):
    book = Book(tmp_path)
    rewrite = drive(book.worker, book.until('rewrite').id)
    with monkeypatch.context() as patch:
        patch.setattr(draft_chain, '_finish', lambda *args: None)
        advance(book.worker, rewrite.id)
    accepted = book.repo.get_scene(book.scene.id).heads['draft']
    write_own(book)
    go_on(book, rewrite)
    assert (chain_state(book.worker, rewrite)['done']['version_id'], book.text('draft')) == (accepted, OWN)


# --- «Пауза»

@pytest.mark.parametrize(('step', 'following'), [('draft', 'edit'), ('edit', 'literary'), ('literary', 'rewrite')])
@pytest.mark.req('DRAFT-CHAIN')
def test_a_pause_during_a_step_holds_the_next_one(tmp_path, step, following):
    book = Book(tmp_path)
    run = book.until(step)
    # The last call of the step, so nothing of it is left to pause before.
    book.gateway.during[step] = lambda: book.gateway.calls.count(step) == {'draft': 1, 'edit': 2, 'literary': 1}[step] and book.worker.pause(run.id)
    last = book.step(run)
    assert (last.id, last.state, book.stop_of(last)) == (run.id, 'completed', (step, PAUSED, False))
    book.gateway.during.clear()
    following_run = go_on(book, last)
    assert (following_run.request.draft_chain.step, following_run.state) == (following, 'queued')
    finish(book, following_run)
    assert book.text('draft') == FINAL


# --- the program closed

@pytest.mark.parametrize('step', ['draft', 'edit', 'literary', 'rewrite'])
@pytest.mark.req('DRAFT-CHAIN')
def test_a_program_closed_during_a_step_lets_the_chain_go_on(tmp_path, step):
    book = Book(tmp_path)
    entered = threading.Event()

    def hold():
        entered.set()
        book.worker.cancel_event.wait(20)

    book.gateway.during[step] = hold
    book.worker.start()
    first = book.start()
    assert entered.wait(20)
    book.worker.stop()
    book.gateway.during.clear()
    book.worker = RunCoordinator(book.repo, lambda _: book.gateway, retry_wait_s=0)
    book.worker.recover_interrupted()
    held = book.current(first)
    state = chain_state(book.worker, held)
    assert (held.request.draft_chain.step, state['can_continue'], state['stopped']['final']) == (step, True, False)
    resumed = go_on(book, held)
    assert (held.state, resumed.id, resumed.state) == ('interrupted', held.id, 'queued')
    run = finish(book, resumed)
    assert (book.text('draft'), chain_state(book.worker, run)['done']['notes']) == (FINAL, 1)


@pytest.mark.req('DRAFT-CHAIN')
def test_a_stop_before_the_program_closed_stays_final(tmp_path):
    book = Book(tmp_path)
    entered = threading.Event()

    def cancel_and_close():
        book.worker.cancel(book.repo.list_runs(book.story.id)[-1].id)
        book.worker.shutdown.set()
        entered.set()

    book.gateway.during['edit'] = cancel_and_close
    book.worker.start()
    first = book.start()
    assert entered.wait(20)
    book.worker.stop()
    last = book.current(first)
    assert (last.state, chain_state(book.worker, last)['stopped']['final']) == ('cancelled', True)


# --- a process lost before an acceptance, a transition under way, a result outside the chain

@pytest.mark.req('DRAFT-CHAIN')
def test_a_rewrite_lost_before_its_acceptance_goes_on_and_holds_no_new_chain(tmp_path):
    book = Book(tmp_path)
    rewrite = drive(book.worker, book.until('rewrite').id)
    assert (rewrite.state, chain_plan(book.worker, book.scene.id)['reason']) == ('needs_review', None)
    assert continue_plan(book.worker, rewrite.id)['calls'] == 0
    go_on(book, rewrite)
    assert (book.text('draft'), chain_state(book.worker, rewrite)['done']['notes']) == (FINAL, 1)


@pytest.mark.req('DRAFT-CHAIN')
def test_the_state_is_not_read_in_the_middle_of_a_transition(tmp_path, monkeypatch):
    book = Book(tmp_path)
    draft = drive(book.worker, book.start().id)
    book.worker.active_id = draft.id
    real, started, threads = draft_chain._successor, threading.Event(), []

    def transition():
        started.set()
        with book.worker.condition:
            advance(book.worker, draft.id)
            book.worker.active_id = None

    def successor(repo, run):
        found = real(repo, run)
        monkeypatch.setattr(draft_chain, '_successor', real)
        threads.append(threading.Thread(target=transition))
        threads[0].start()
        started.wait(5)
        threads[0].join(1)  # ends in time only when nothing holds it
        return found

    monkeypatch.setattr(draft_chain, '_successor', successor)
    state = chain_state(book.worker, draft)
    threads[0].join(20)
    assert (state['stopped'], chain_state(book.worker, draft)['next_run_id']) == (None, book.current(draft).id)


@pytest.mark.req('DRAFT-CHAIN')
def test_a_result_outside_the_chain_can_be_cancelled(tmp_path):
    book = Book(tmp_path)
    book.gateway.during['draft'] = lambda: write_own(book)
    outside = book.step(book.start())
    assert (outside.state, book.worker.cancel(outside.id).state, book.text('draft')) == ('alternative', 'cancelled', OWN)


@pytest.mark.req('DRAFT-CHAIN')
def test_the_ordinary_continuation_refuses_a_step_of_a_chain(tmp_path):
    book = Book(tmp_path)
    rewrite = drive(book.worker, book.until('rewrite').id)
    with pytest.raises(ValueError, match=CONTINUE_INSTEAD):
        book.worker.continue_after_acceptance(rewrite.id, book.repo.get_scene(book.scene.id).heads['draft'], rewrite.cursor,
                                              book.repo.get_scene(book.scene.id).revision)
