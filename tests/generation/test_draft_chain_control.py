"""DRAFT-CHAIN: the preview, the start, «Стоп» and «Продовжити вичитку»."""
import pytest

from storygen.billing.service import set_limit
from storygen.characters.extract_plan import NO_BUDGET_LIMIT
from storygen.domain import RevisionConflict, SceneCreate
from storygen.generation.audit_cost import NO_PRICE, agreed_cost
from storygen.generation.dependencies import save_manual_draft, save_manual_prose
from storygen.generation.draft_chain import (CANNOT_CONTINUE, CONTINUE_INSTEAD, INTERRUPTED, NOT_EDITED, OTHER_REQUEST, PLAN_CHANGED,
                                             TERMS_CHANGED, chain_state, continue_chain, start)
from storygen.generation.draft_chain_plan import CHAIN_BUSY, IMPORT_WAITS, NOT_FOR_BIBLE, REPLACES_CHAIN, SCENE_BUSY, chain_plan, continue_plan
from storygen.generation.literary_plan import RUNNING
from storygen.memory.carry import CARRY_BLOCKED
from storygen.generation.worker import RunCoordinator
from storygen.providers.models import ProviderSettings
from storygen.run_models import CHAIN_INTERNAL, RunRequest
from storygen.writing_mode import AUTHOR_WRITES
from tests.generation.draft_chain_fixtures import EDITED, FINAL, NOTE, UNUSABLE, Book, notes, role
from tests.generation.test_audit_cost import tariff
from tests.generation.test_audit_run import drive
from tests.generation.test_literary_context import proposal
from tests.memory.test_editor_during_carry import stopped_book

BROKEN = RuntimeError('збій')
CLOUD = ProviderSettings(provider='openrouter', model='cloud-model')


def plan_of(book):
    return chain_plan(book.worker, book.scene.id)


def go_on(book, run):
    return continue_chain(book.worker, run.id, continue_plan(book.worker, run.id)['plan_fingerprint'])


def queued(book, scene, **fields):
    return book.worker.enqueue(RunRequest(story_id=book.story.id, scene_id=scene.id, **fields), 'other')


# --- the preview and the start

@pytest.mark.req('DRAFT-CHAIN')
def test_the_preview_names_the_steps_and_writes_nothing(tmp_path):
    book = Book(tmp_path)
    before = book.repo.get_scene(book.scene.id)
    plan = plan_of(book)
    assert [(item['step'], item['role'], item['model'], item['calls']) for item in plan['steps']] == [
        ('draft', 'writer', 'writer', 2), ('edit', 'editor', 'editor', 3), ('literary', 'literary', 'literary', 2), ('rewrite', 'writer', 'writer', 1)]
    assert (plan['ready'], plan['reason'], plan['calls'], plan['cost'], plan['replaces_prose'], plan['warnings']) == (
        True, None, 8, {'per_call_usd': None, 'total_usd': None, 'typical_usd': None, 'reason': None}, False, [])
    assert (book.repo.get_scene(book.scene.id), book.repo.list_runs(book.story.id)) == (before, [])


@pytest.mark.req('DRAFT-CHAIN')
def test_the_bound_counts_every_call_at_its_limits(tmp_path):
    book = Book(tmp_path)
    for name in ('writer', 'editor', 'literary'):
        role(book.repo, book.story.id, name, provider=CLOUD)
    assert plan_of(book)['reason'] == NO_BUDGET_LIMIT
    set_limit(book.repo, 'story:' + book.story.id, '100', 0)
    assert (plan_of(book)['ready'], plan_of(book)['cost']['reason']) == (True, NO_PRICE)
    tariff(book.repo)
    # $1 a million in, $2 a million out: 500 000 characters × 4 + 256 tokens = $2.000256, 8000 tokens = $0.016; eight calls.
    assert agreed_cost(plan_of(book)['cost']) == {'per_call_usd': '2.0163', 'total_usd': '16.1301', 'reason': None}


@pytest.mark.req('DRAFT-CHAIN')
def test_the_preview_says_that_the_prose_is_replaced(tmp_path):
    book = Book(tmp_path)
    save_manual_prose(book.repo, book.scene.id, 'Стара проза.', book.repo.get_scene(book.scene.id).revision)
    assert plan_of(book)['replaces_prose'] is True


def story_with(**values):
    def change(book):
        with book.repo.db.connection() as db:
            book.repo._save_story(db, book.repo.get_story(book.story.id).model_copy(update=values))
    return change


def other_scene(book):
    return book.repo.create_scene(book.story.id, SceneCreate(title='Інша', beats='Студія'))


def busy_chain(book):
    scene = other_scene(book)
    save_manual_draft(book.repo, scene.id, 'Текст.', scene.revision)
    book.start()
    book.scene = scene


@pytest.mark.parametrize(('change', 'reason'), [
    (story_with(series_bible=True), NOT_FOR_BIBLE), (story_with(writing_mode='author'), AUTHOR_WRITES),
    (lambda book: role(book.repo, book.story.id, 'editor', provider=ProviderSettings(model=' ')), 'Роль не налаштовано: editor'),
    (lambda book: proposal(book.repo, book.story, book.scene, 'edit', {'editor_import': {'x': 1}}), IMPORT_WAITS),
    (busy_chain, CHAIN_BUSY)])
@pytest.mark.req('DRAFT-CHAIN')
def test_the_preview_refuses(tmp_path, change, reason):
    book = Book(tmp_path)
    change(book)
    assert (plan_of(book)['ready'], plan_of(book)['reason']) == (False, reason)


@pytest.mark.req('DRAFT-CHAIN')
def test_a_run_of_the_scene_refuses_a_chain(tmp_path):
    book = Book(tmp_path)
    role(book.repo, book.story.id, 'planner')
    queued(book, book.scene, mode='stage', stage='brief')
    assert plan_of(book)['reason'] == SCENE_BUSY


@pytest.mark.req('DRAFT-CHAIN')
def test_a_review_of_another_scene_refuses_a_chain(tmp_path):
    from storygen.generation.literary_plan import literary_plan
    book = Book(tmp_path)
    scene = other_scene(book)
    save_manual_draft(book.repo, scene.id, 'Текст іншої сцени.', scene.revision)
    queued(book, scene, mode='literary', literary_plan_fingerprint=literary_plan(book.repo, book.story.id, scene.id)['plan_fingerprint'])
    assert plan_of(book)['reason'] == RUNNING


@pytest.mark.req('DRAFT-CHAIN')
def test_a_scene_behind_a_stopped_memory_is_refused_before_any_call(tmp_path):
    repo, story, scenes = stopped_book(tmp_path)
    for name in ('writer', 'editor', 'literary'):
        role(repo, story.id, name)
    plan = chain_plan(RunCoordinator(repo), scenes[3].id)
    assert (plan['ready'], plan['reason']) == (False, CARRY_BLOCKED.replace('{p0}', scenes[1].title))


@pytest.mark.req('DRAFT-CHAIN')
def test_a_start_needs_the_plan_the_author_saw(tmp_path):
    book = Book(tmp_path)
    seen = plan_of(book)['plan_fingerprint']
    role(book.repo, book.story.id, 'editor', edit_pass_limit=9)
    with pytest.raises(RevisionConflict, match=PLAN_CHANGED):
        start(book.worker, book.scene.id, 'chain', seen)
    assert book.repo.list_runs(book.story.id) == []


@pytest.mark.req('DRAFT-CHAIN')
def test_a_repeated_start_returns_the_same_run(tmp_path):
    book = Book(tmp_path)
    seen = plan_of(book)['plan_fingerprint']
    first = start(book.worker, book.scene.id, 'chain', seen)
    assert start(book.worker, book.scene.id, 'chain', seen).id == first.id
    assert len(book.repo.list_runs(book.story.id)) == 1


@pytest.mark.req('DRAFT-CHAIN')
def test_a_start_takes_no_id_of_another_run(tmp_path):
    book = Book(tmp_path)
    role(book.repo, book.story.id, 'planner')
    run = queued(book, book.scene, mode='stage', stage='brief')
    book.worker.cancel(run.id)
    seen = plan_of(book)['plan_fingerprint']
    with pytest.raises(RevisionConflict, match=OTHER_REQUEST):
        start(book.worker, book.scene.id, 'other', seen)
    with pytest.raises(ValueError, match=CHAIN_INTERNAL):
        start(book.worker, book.scene.id, 'chain:after:x', seen)


# --- «Стоп»

@pytest.mark.req('DRAFT-CHAIN')
def test_a_stop_during_a_step_ends_the_chain(tmp_path):
    book = Book(tmp_path)
    run = book.until('literary')
    book.gateway.during['literary'] = lambda: book.worker.cancel(run.id)
    last = book.step(run)
    assert (last.id, last.state, 'rewrite' in book.gateway.calls) == (run.id, 'cancelled', False)
    assert chain_state(book.worker, last)['stopped'] == {'step': 'literary', 'reason': None, 'final': True}


@pytest.mark.req('DRAFT-CHAIN')
def test_a_stop_right_after_a_step_holds_the_next_one(tmp_path):
    book = Book(tmp_path)
    draft = drive(book.worker, book.start().id)
    assert book.worker.cancel(draft.id).state == 'completed'
    assert book.go_on(draft).id == draft.id
    assert chain_state(book.worker, draft)['stopped'] == {'step': 'draft', 'reason': 'Зупинено автором', 'final': True}
    with pytest.raises(ValueError, match=CANNOT_CONTINUE):
        continue_plan(book.worker, draft.id)


@pytest.mark.req('DRAFT-CHAIN')
def test_a_stop_from_an_earlier_run_reaches_the_current_one(tmp_path):
    book = Book(tmp_path)
    draft = book.start()
    edit = book.step(draft)
    assert (book.worker.cancel(draft.id).id, book.repo.get_run(edit.id).state) == (edit.id, 'cancelled')


@pytest.mark.req('DRAFT-CHAIN')
def test_a_finished_chain_is_not_stopped(tmp_path):
    book = Book(tmp_path)
    rewrite = book.step(book.until('rewrite'))
    book.worker.cancel(rewrite.id)
    state = chain_state(book.worker, rewrite)
    assert (state['done']['notes'], state['stopped'], state['can_continue']) == (1, None, False)


# --- «Продовжити вичитку»

@pytest.mark.req('DRAFT-CHAIN')
def test_a_failed_step_is_repeated_and_the_chain_ends(tmp_path):
    book = Book(tmp_path, literary=[BROKEN, notes(NOTE)])
    failed = book.step(book.until('literary'))
    plan = continue_plan(book.worker, failed.id)
    assert ([(item['step'], item['calls']) for item in plan['steps']], plan['retries_step'], plan['ready']) == (
        [('literary', 2), ('rewrite', 1)], 'literary', True)
    with pytest.raises(ValueError, match=CONTINUE_INSTEAD):
        book.worker.resume(failed.id, True)
    resumed = go_on(book, failed)
    assert (resumed.id, resumed.state) == (failed.id, 'queued')
    book.step(book.step(resumed))
    assert book.text('draft') == FINAL


@pytest.mark.req('DRAFT-CHAIN')
def test_passes_already_made_are_not_counted_again(tmp_path):
    book = Book(tmp_path, edit=[EDITED, BROKEN, EDITED])
    failed = book.step(book.until('edit'))
    steps = [(item['step'], item['calls']) for item in continue_plan(book.worker, failed.id)['steps']]
    assert steps == [('edit', 1), ('literary', 2), ('rewrite', 1)]


@pytest.mark.req('DRAFT-CHAIN')
def test_a_stylist_cut_short_every_time_ends_the_chain(tmp_path):
    book = Book(tmp_path, edit=[BROKEN])
    role(book.repo, book.story.id, 'editor', edit_pass_limit=1)
    failed = book.step(book.until('edit'))
    last = book.step(go_on(book, failed))
    assert (last.state, book.stop_of(last)) == ('completed', ('edit', NOT_EDITED, True))


@pytest.mark.req('DRAFT-CHAIN')
def test_a_skipped_review_gets_a_new_run(tmp_path):
    book = Book(tmp_path, literary=[UNUSABLE, UNUSABLE, notes(NOTE)])
    skipped = book.step(book.until('literary'))
    plan = continue_plan(book.worker, skipped.id)
    assert ([(item['step'], item['calls']) for item in plan['steps']], plan['retries_step']) == ([('literary', 2), ('rewrite', 1)], 'literary')
    again = go_on(book, skipped)
    assert (again.request_id, again.request.draft_chain.step) == (f'chain:after:{skipped.id}', 'literary')
    book.step(book.step(again))
    assert book.text('draft') == FINAL


@pytest.mark.req('DRAFT-CHAIN')
def test_new_terms_are_agreed_to_and_go_on(tmp_path):
    book = Book(tmp_path)
    draft = drive(book.worker, book.start().id)
    role(book.repo, book.story.id, 'editor', provider=ProviderSettings(model='дорожча'))
    book.go_on(draft)
    assert (book.stop_of(draft)[1], chain_state(book.worker, draft)['can_continue']) == (TERMS_CHANGED, True)
    edit = go_on(book, draft)
    assert (edit.request.draft_chain.step, edit.chain_executors['editor']['executor'][2]) == ('edit', 'дорожча')


@pytest.mark.req('DRAFT-CHAIN')
def test_a_continuation_needs_the_plan_the_author_saw(tmp_path):
    book = Book(tmp_path, literary=[BROKEN])
    failed = book.step(book.until('literary'))
    with pytest.raises(RevisionConflict, match=PLAN_CHANGED):
        continue_chain(book.worker, failed.id, '0' * 64)
    assert book.repo.get_run(failed.id).state == 'failed'


@pytest.mark.req('DRAFT-CHAIN')
def test_nothing_goes_on_by_itself_after_a_restart(tmp_path):
    book = Book(tmp_path)
    edit = book.until('edit')
    calls = list(book.gateway.calls)
    book.worker.recover_interrupted()
    state = chain_state(book.worker, book.repo.get_run(edit.id))
    assert (book.repo.get_run(edit.id).state, state['can_continue'], book.gateway.calls) == ('interrupted', True, calls)
    book.step(book.step(book.step(go_on(book, edit))))
    assert book.text('draft') == FINAL


@pytest.mark.req('DRAFT-CHAIN')
def test_a_process_lost_between_the_steps_can_go_on(tmp_path):
    book = Book(tmp_path)
    draft = drive(book.worker, book.start().id)
    assert chain_state(book.worker, draft)['stopped'] == {'step': 'draft', 'reason': INTERRUPTED, 'final': False}
    assert go_on(book, draft).request.draft_chain.step == 'edit'


@pytest.mark.req('DRAFT-CHAIN')
def test_a_new_chain_takes_the_place_of_a_stopped_one(tmp_path):
    book = Book(tmp_path, literary=[BROKEN])
    failed = book.step(book.until('literary'))
    assert plan_of(book)['warnings'] == [REPLACES_CHAIN]
    book.start('second')
    assert chain_state(book.worker, book.repo.get_run(failed.id))['can_continue'] is False


def test_the_state_leads_to_the_next_run(tmp_path):
    book = Book(tmp_path)
    draft = book.start()
    assert chain_state(book.worker, draft) == {'step': 1, 'total': 4, 'next_run_id': None, 'stopped': None, 'can_continue': False, 'done': None}
    edit = book.step(draft)
    assert chain_state(book.worker, book.repo.get_run(draft.id))['next_run_id'] == edit.id
