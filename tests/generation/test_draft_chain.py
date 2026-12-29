"""DRAFT-CHAIN: the steps of «Чернетка з вичиткою» and the transitions between them."""
import pytest

from storygen.authoring.comments import CommentPayload
from storygen.billing.service import set_limit
from storygen.domain import SceneCreate
from storygen.generation import draft_chain
from storygen.generation.copyedit_review import copyedit_preview, select_copyedits
from storygen.generation.dependencies import save_manual_draft, save_manual_prose
from storygen.generation.draft_chain import NOTES_ADDED, OUTSIDE, TERMS_CHANGED, TEXT_CHANGED, UNEXPECTED
from storygen.generation.rewrite_review import apply_selection, rewrite_preview
from storygen.providers.models import ProviderSettings
from storygen.run_models import CHAIN_INTERNAL, CHAIN_MISMATCH, Run, RunRequest
from storygen.storage.integrity import check_integrity
from tests.generation.draft_chain_fixtures import DRAFT, EDITED, FINAL, LOST, NOTE, UNUSABLE, Book, notes, role
from tests.generation.test_audit_cost import tariff
from tests.generation.test_audit_run import drive

MARK = {'id': 'c', 'step': 'draft'}


# --- the data

@pytest.mark.req('DRAFT-CHAIN')
def test_ordinary_requests_and_runs_keep_their_format():
    request = RunRequest(story_id='s', scene_id='c', mode='stage', stage='draft')
    run = Run(id='r', story_id='s', request_id='q', request=request, tasks=[])
    assert ('draft_chain' in request.model_dump(), 'chain_executors' in run.model_dump()) == (False, False)


@pytest.mark.parametrize('fields', [{'mode': 'stage', 'stage': 'brief'}, {'mode': 'scene'}, {'mode': 'edit_loop'}])
def test_a_step_belongs_to_its_kind_of_run(fields):
    with pytest.raises(ValueError, match=CHAIN_MISMATCH):
        RunRequest(story_id='s', scene_id='c', draft_chain=MARK, **fields)


@pytest.mark.parametrize('action', ['enqueue', 'cancel_request'])
@pytest.mark.parametrize(('mark', 'request_id'), [(MARK, 'mine'), (None, 'chain:after:x')])
@pytest.mark.req('DRAFT-CHAIN')
def test_only_the_chain_queues_its_steps(tmp_path, action, mark, request_id):
    book = Book(tmp_path)
    request = RunRequest(story_id=book.story.id, scene_id=book.scene.id, mode='stage', stage='draft', draft_chain=mark)
    with pytest.raises(ValueError, match=CHAIN_INTERNAL):
        getattr(book.worker, action)(request, request_id)
    assert book.repo.list_runs(book.story.id) == []


# --- all four steps

@pytest.mark.req('DRAFT-CHAIN')
def test_the_draft_ends_edited_and_rewritten(tmp_path):
    book = Book(tmp_path, literary=[notes(NOTE, LOST)])
    first = book.start()
    runs = [first]
    for _ in range(3):
        runs.append(book.step(runs[-1]))
    book.step(runs[-1])
    assert (book.text('draft'), book.text('prose')) == (FINAL, EDITED)
    assert book.gateway.calls == ['draft', 'edit', 'edit', 'literary', 'rewrite']
    assert [run.request_id for run in runs] == ['chain', *(f'chain:after:{run.id}' for run in runs[:3])]
    assert [run.request.draft_chain.step for run in runs] == ['draft', 'edit', 'literary', 'rewrite']
    [(kind, done)] = book.words(runs[-1])
    assert (kind, done['version_id'], done['notes'], [item['comment'] for item in done['unplaced']]) == (
        'draft_chain_done', book.repo.get_scene(book.scene.id).heads['draft'], 1, ['Перевірте.'])
    assert check_integrity(tmp_path).ok


@pytest.mark.req('DRAFT-CHAIN')
def test_the_decisions_say_that_nobody_looked(tmp_path):
    book = Book(tmp_path)
    edit = book.until('edit')
    literary = book.step(edit)
    rewrite = book.step(literary)
    book.step(rewrite)
    loop = book.repo.get_run(edit.id).editor_loop
    assert book.repo.get_attempt(loop['proposal_attempt_id']).context['copyedit_decisions'][-1]['mode'] == 'auto'
    [attempt] = book.repo.list_attempts(book.story.id, rewrite.id)
    assert [decision['mode'] for decision in attempt.context['rewrite_decisions']] == ['auto']


@pytest.mark.req('DRAFT-CHAIN')
def test_a_choice_of_the_author_is_not_marked(tmp_path):
    book = Book(tmp_path)
    rewrite = drive(book.worker, book.until('rewrite').id)
    [attempt] = book.repo.list_attempts(book.story.id, rewrite.id)
    offer = rewrite_preview(book.repo, book.scene.id, attempt.id)
    apply_selection(book.repo, book.scene.id, attempt.id, [0], offer['expected_revision'], offer['proposal_fingerprint'], offer['expected_comments_revision'])
    assert 'mode' not in book.repo.get_attempt(attempt.id).context['rewrite_decisions'][-1]


@pytest.mark.req('DRAFT-CHAIN')
def test_an_old_prose_is_not_edited_instead_of_the_new_draft(tmp_path):
    book = Book(tmp_path)
    later = book.repo.create_scene(book.story.id, SceneCreate(title='Далі', beats='Студія'))
    save_manual_prose(book.repo, book.scene.id, 'Стара проза.', book.repo.get_scene(book.scene.id).revision)
    save_manual_draft(book.repo, later.id, 'Наступна сцена.', later.revision)
    book.step(book.until('rewrite'))
    assert (book.text('draft'), book.text('prose')) == (FINAL, EDITED)


# --- one row of the table after another

@pytest.mark.req('DRAFT-CHAIN')
def test_edits_of_the_passes_before_a_failed_one_are_accepted(tmp_path):
    book = Book(tmp_path, edit=[EDITED, ''])
    edit = book.until('edit')
    literary = book.step(edit)
    assert (book.repo.get_run(edit.id).editor_loop['stop_reason'], literary.request.draft_chain.step, book.text('prose')) == ('pass_failed', 'literary', EDITED)


@pytest.mark.req('DRAFT-CHAIN')
def test_a_stylist_without_changes_passes_the_draft_on(tmp_path):
    book = Book(tmp_path, edit=[DRAFT])
    literary = book.step(book.until('edit'))
    assert (literary.request.draft_chain.step, literary.request.literary_source, book.text('prose')) == ('literary', 'prose', DRAFT)


def test_edits_the_author_accepted_first_are_kept(tmp_path):
    book = Book(tmp_path)
    edit = drive(book.worker, book.until('edit').id)
    offer = copyedit_preview(book.repo, book.scene.id, edit.editor_loop['proposal_attempt_id'])
    select_copyedits(book.repo, book.scene.id, offer['attempt_id'], [0], offer['expected_revision'], offer['proposal_fingerprint'])
    assert book.go_on(edit).request.draft_chain.step == 'literary'
    assert [item['mode'] for item in book.repo.get_attempt(offer['attempt_id']).context['copyedit_decisions']] == ['manual']


@pytest.mark.req('DRAFT-CHAIN')
def test_a_skipped_review_stops_with_its_reason(tmp_path):
    book = Book(tmp_path, literary=[UNUSABLE])
    literary = book.step(book.until('literary'))
    skipped = literary.checkpoint['results'][0]['skipped']
    assert (book.stop_of(literary), book.gateway.calls.count('literary')) == (('literary', skipped, False), 2)


@pytest.mark.req('DRAFT-CHAIN')
def test_without_notes_the_draft_takes_the_edited_text(tmp_path):
    book = Book(tmp_path, literary=[notes()])
    literary = book.step(book.until('literary'))
    scene = book.repo.get_scene(book.scene.id)
    copy = book.repo.get_version(scene.heads['draft'])
    assert (book.text('draft'), copy.literary_copy_of) == (EDITED, scene.heads['prose'])
    assert book.words(literary) == [('draft_chain_done', {'version_id': copy.id, 'notes': 0, 'unplaced': []})]
    assert check_integrity(tmp_path).ok


@pytest.mark.req('DRAFT-CHAIN')
def test_without_notes_and_edits_no_version_is_added(tmp_path):
    book = Book(tmp_path, edit=[DRAFT], literary=[notes()])
    literary = book.until('literary')
    before = book.repo.get_scene(book.scene.id).heads['draft']
    book.step(literary)
    assert book.words(literary) == [('draft_chain_done', {'version_id': before, 'notes': 0, 'unplaced': []})]
    assert book.repo.get_scene(book.scene.id).heads['draft'] == before


@pytest.mark.req('DRAFT-CHAIN')
def test_a_rewrite_without_changes_ends_with_the_notes_left(tmp_path):
    book = Book(tmp_path, rewrite=[EDITED])
    rewrite = book.step(book.until('rewrite'))
    assert [kind for kind, _ in book.words(rewrite)] == ['draft_chain_done']
    assert [note.instruction for note in book.repo.get_comment_set(book.scene.id).comments] == ['Літературний редактор: Пласко\nОживіть.']


@pytest.mark.parametrize('answer', [EDITED, FINAL])
@pytest.mark.req('DRAFT-CHAIN')
def test_a_draft_changed_during_the_rewrite_is_not_reported_as_done(tmp_path, answer):
    book = Book(tmp_path, rewrite=[answer])
    rewrite = book.until('rewrite')
    book.gateway.during['rewrite'] = lambda: save_manual_draft(book.repo, book.scene.id, 'Мій текст.', book.repo.get_scene(book.scene.id).revision)
    book.step(rewrite)
    reason = {EDITED: TEXT_CHANGED, FINAL: OUTSIDE}[answer]
    assert (book.stop_of(rewrite), book.text('draft')) == (('rewrite', reason, True), 'Мій текст.')


@pytest.mark.req('DRAFT-CHAIN')
def test_a_failed_step_goes_no_further(tmp_path):
    book = Book(tmp_path, literary=[RuntimeError('збій')])
    literary = book.step(book.until('literary'))
    assert (literary.request.draft_chain.step, literary.state, book.words(literary)) == ('literary', 'failed', [])
    assert 'rewrite' not in book.gateway.calls


# --- the scene, the models and the prices between the steps

@pytest.mark.parametrize('step', ['draft', 'edit', 'literary'])
@pytest.mark.req('DRAFT-CHAIN')
def test_a_draft_of_the_author_is_never_written_over(tmp_path, step):
    book = Book(tmp_path, literary=[notes()])
    run = drive(book.worker, book.until(step).id)
    save_manual_draft(book.repo, book.scene.id, 'Мій текст.', book.repo.get_scene(book.scene.id).revision)
    book.go_on(run)
    assert (book.stop_of(run), book.text('draft')) == ((step, TEXT_CHANGED, True), 'Мій текст.')


@pytest.mark.parametrize('step', ['edit', 'literary'])
@pytest.mark.req('DRAFT-CHAIN')
def test_notes_on_the_raw_draft_stop_the_chain(tmp_path, step):
    book = Book(tmp_path, literary=[notes()])
    run = drive(book.worker, book.until(step).id)
    scene, now = book.repo.get_scene(book.scene.id), book.repo.get_comment_set(book.scene.id)
    book.repo.save_draft_with_comments(scene.id, DRAFT, book.repo.get_version(scene.heads['draft']).content_format, scene.revision, now.revision if now else 0,
                                       CommentPayload(general='Моя вказівка', comments=[]), expected_source_version_id=scene.heads['draft'])
    book.go_on(run)
    assert (book.stop_of(run), book.repo.get_comment_set(book.scene.id).general) == ((step, NOTES_ADDED, False), 'Моя вказівка')


@pytest.mark.parametrize(('step', 'name', 'values'), [
    ('draft', 'editor', {'edit_pass_limit': 9}), ('edit', 'literary', {'max_output_tokens': 9_000}),
    ('literary', 'writer', {'provider': ProviderSettings(model='інша')})])
@pytest.mark.req('DRAFT-CHAIN')
def test_a_changed_role_stops_before_its_step(tmp_path, step, name, values):
    book = Book(tmp_path)
    run = drive(book.worker, book.until(step).id)
    role(book.repo, book.story.id, name, **values)
    assert book.go_on(run).id == run.id
    assert book.stop_of(run) == (step, TERMS_CHANGED, False)


def output_rate(book, output):
    raw = book.repo.billing('tariff_get', provider='openrouter', model='cloud-model', base_url='https://openrouter.ai/api/v1')
    book.repo.billing('tariff_set', tariff={**raw, 'output_per_million': output})


@pytest.mark.parametrize(('output', 'step'), [('3', 'edit'), ('1', 'literary'), ('2', 'literary')])
@pytest.mark.req('DRAFT-CHAIN')
def test_only_a_dearer_model_stops_the_chain(tmp_path, output, step):
    book = Book(tmp_path)
    role(book.repo, book.story.id, 'literary', provider=ProviderSettings(provider='openrouter', model='cloud-model'))
    set_limit(book.repo, 'story:' + book.story.id, '10', 0)
    tariff(book.repo)
    edit = drive(book.worker, book.until('edit').id)
    output_rate(book, output)
    assert book.go_on(edit).request.draft_chain.step == step


def test_a_refusal_of_the_queue_stops_with_its_words(tmp_path):
    book = Book(tmp_path)
    run = drive(book.worker, book.until('edit').id)
    book.worker.enqueue = lambda *args, **kwargs: (_ for _ in ()).throw(ValueError('Бюджет вичерпано'))
    book.go_on(run)
    assert (book.stop_of(run), book.text('prose')) == (('edit', 'Бюджет вичерпано', False), EDITED)


def test_an_unexpected_error_does_not_reach_the_queue(tmp_path, monkeypatch):
    book = Book(tmp_path)
    run = drive(book.worker, book.until('edit').id)
    monkeypatch.setattr(draft_chain, 'agreed', lambda *args: (_ for _ in ()).throw(RuntimeError('таємниця')))
    book.go_on(run)
    assert book.stop_of(run) == ('edit', UNEXPECTED, False)


# --- repeats

@pytest.mark.req('DRAFT-CHAIN')
def test_a_repeated_transition_queues_nothing_more(tmp_path):
    book = Book(tmp_path)
    draft = book.start()
    edit = book.step(draft)
    assert book.go_on(draft).id == edit.id
    assert len(book.repo.list_runs(book.story.id)) == 2


@pytest.mark.req('DRAFT-CHAIN')
def test_a_process_lost_after_the_acceptance_goes_on_from_it(tmp_path, monkeypatch):
    book = Book(tmp_path)
    edit = drive(book.worker, book.until('edit').id)
    with monkeypatch.context() as lost:
        lost.setattr(draft_chain, '_review', lambda *args: (_ for _ in ()).throw(SystemExit()))
        with pytest.raises(SystemExit):
            book.go_on(edit)
    literary = book.go_on(edit)
    assert (literary.request.draft_chain.step, book.words(edit)) == ('literary', [])
    assert len(book.repo.get_attempt(edit.editor_loop['proposal_attempt_id']).context['copyedit_decisions']) == 1


@pytest.mark.req('DRAFT-CHAIN')
def test_a_process_lost_after_the_copy_makes_no_second_one(tmp_path, monkeypatch):
    book = Book(tmp_path, literary=[notes()])
    literary = drive(book.worker, book.until('literary').id)
    with monkeypatch.context() as lost:
        lost.setattr(draft_chain, '_finish', lambda *args: (_ for _ in ()).throw(SystemExit()))
        with pytest.raises(SystemExit):
            book.go_on(literary)
    copy = book.repo.get_scene(book.scene.id).heads['draft']
    book.go_on(literary)
    assert book.words(literary) == [('draft_chain_done', {'version_id': copy, 'notes': 0, 'unplaced': []})]


@pytest.mark.req('DRAFT-CHAIN')
def test_the_worker_takes_the_whole_chain_itself(tmp_path):
    book = Book(tmp_path)
    first = book.start()
    ended = book.worker.shutdown
    append = book.worker.event

    def event(id, type, data):
        append(id, type, data)
        if type.startswith('draft_chain_'):
            ended.set()
    book.worker.event = event
    book.worker.lock.__enter__()
    book.worker._loop()
    last = book.current(first)
    assert (last.request.draft_chain.step, [kind for kind, _ in book.words(last)], book.text('draft')) == ('rewrite', ['draft_chain_done'], FINAL)
