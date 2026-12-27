"""LITERARY-EDITOR: the runs over the book — by scenes, by one request, the overview after the last scene, only repeats."""
import json

import pytest

from storygen.authoring.blueprints import get_role_settings, save_role_settings
from storygen.billing.service import set_limit
from storygen.domain import RevisionConflict
from storygen.generation.context import ContextOverflow
from storygen.generation.literary_context import build_book_context
from storygen.generation.literary_material import NO_TEXT, PENDING
from storygen.generation.literary_output import REASONING_LIMIT, SCHEMA_MISMATCH
from storygen.generation.literary_plan import BOOK_ADVICE, NOTHING, PLAN_CHANGED, MODEL_CHANGED, SCENE_CHANGED, literary_plan
from storygen.generation.worker import RunCoordinator
from storygen.providers.models import LITERARY_READING_ONLY
from storygen.run_models import RunRequest
from tests.authoring.test_literary_notes import note
from tests.generation.test_audit_cost import tariff
from tests.generation.test_audit_run import drive
from tests.generation.test_extract_run import Crash
from tests.generation.test_literary_book import left, review
from tests.generation.test_literary_context import Gateway, book, draft, proposal, prose, role
from tests.generation.test_literary_run import NOTHING as NO_NOTES
from tests.generation.test_literary_run import CUT, Down, Runaway, Script, Thinking, cloud
from tests.generation.test_literary_review import mine, save

THREE = ('Кіт спав.', 'Дощ ішов.', 'Лампа горіла.')
REPEATED = ('Лампа тихо горіла. Кіт.', 'Дощ. Лампа тихо горіла.', 'Лампа тихо горіла. Ніч.')


def answer(*notes):
    """`(title, (scene, quote)…)` per note."""
    return json.dumps({'notes': [{'title': title, 'quotes': [{'scene': n, 'text': text} for n, text in quotes], 'comment': 'Навіщо?'}
                                 for title, *quotes in notes]}, ensure_ascii=False)


def library(tmp_path, *texts, settings=None, **story):
    repo, created, scenes = book(tmp_path, *texts, **story)
    save_role_settings(repo, created.id, 'literary', settings or role(), repo.get_story(created.id).revision)
    return repo, created, scenes


def plan_of(repo, story, scene=None, **options):
    return literary_plan(repo, story.id, scene.id if scene else None, **options)


def start(repo, story, gateway, scene=None, request_id='one', **options):
    worker = RunCoordinator(repo, gateway_factory=lambda _: gateway)
    fields = {f'literary_{name}': value for name, value in options.items()}
    request = RunRequest(story_id=story.id, scene_id=scene.id if scene else None, mode='literary',
                         literary_plan_fingerprint=plan_of(repo, story, scene, **options)['plan_fingerprint'], **fields)
    return worker, worker.enqueue(request, request_id)


def run_book(repo, story, *answers, scene=None, during=lambda: None, **options):
    gateway = Script(*(Gateway(text) if isinstance(text, str) else text for text in answers), during=during)
    worker, run = start(repo, story, gateway, scene, **options)
    return drive(worker, run.id), gateway, worker


# --- the preview

@pytest.mark.req('LITERARY-EDITOR')
def test_the_book_is_read_by_scenes_and_priced_as_the_sum_of_its_calls(tmp_path):
    repo, story, scenes = library(tmp_path, *THREE, settings=cloud())
    set_limit(repo, 'story:' + story.id, '10', 0)
    tariff(repo)
    single = [plan_of(repo, story, scene)['cost'] for scene in scenes]
    plan = plan_of(repo, story)
    assert (plan['ready'], plan['reading'], plan['calls'], [s['scene_id'] for s in plan['scenes']]) == (True, 'scenes', 6, [s.id for s in scenes])
    # Every call is priced below the sum of the rounded prices by less than two hundredths of a cent.
    total = sum(float(cost['total_usd']) for cost in single)
    assert total - 0.0006 < float(plan['cost']['total_usd']) <= total
    assert plan['cost']['per_call_usd'] == single[2]['per_call_usd']


@pytest.mark.req('LITERARY-EDITOR')
def test_scenes_that_are_not_reviewed_are_named_with_the_reason(tmp_path):
    repo, story, scenes = library(tmp_path, 'Кіт спав.', None, 'Лампа горіла.')
    proposal(repo, story, scenes[2], 'edit', {'editor_import': {'x': 1}})
    plan = plan_of(repo, story)
    assert (plan['ready'], plan['calls'], [s['scene_id'] for s in plan['scenes']]) == (True, 2, [scenes[0].id])
    assert plan['skipped'] == [{'scene_id': scenes[1].id, 'reason': NO_TEXT}, {'scene_id': scenes[2].id, 'reason': PENDING}]


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('options', [{}, {'reading': 'book'}, {'scope': 'repeats'}])
def test_a_book_without_texts_has_nothing_to_review(tmp_path, options):
    repo, story, _ = library(tmp_path, None, None)
    plan = plan_of(repo, story, **options)
    assert (plan['ready'], plan['reason'], plan['calls']) == (False, NOTHING, 0)


@pytest.mark.req('LITERARY-EDITOR')
def test_the_reading_of_the_role_is_used_until_the_author_chooses(tmp_path):
    repo, story, _ = library(tmp_path, *THREE, settings=role(literary_reading='book'))
    assert (plan_of(repo, story)['reading'], plan_of(repo, story)['calls']) == ('book', 2)
    assert (plan_of(repo, story, reading='scenes')['reading'], plan_of(repo, story, reading='scenes')['calls']) == ('scenes', 6)


@pytest.mark.req('LITERARY-EDITOR')
def test_a_scene_is_always_read_by_scenes(tmp_path):
    repo, story, scenes = library(tmp_path, *THREE, settings=role(literary_reading='book'))
    assert (plan_of(repo, story, scenes[1])['reading'], plan_of(repo, story, scenes[1])['calls']) == (None, 2)


@pytest.mark.req('LITERARY-EDITOR')
def test_a_book_too_large_for_one_request_is_refused_with_advice(tmp_path):
    repo, story, _ = library(tmp_path, 'Кіт спав. ' * 300, 'Дощ ішов. ' * 300, settings=role(max_input_chars=6000))
    plan = plan_of(repo, story, reading='book')
    assert (plan['ready'], plan['calls'], plan['reason'].endswith(' ' + BOOK_ADVICE)) == (False, 0, True)
    assert plan_of(repo, story, reading='scenes')['ready'] is True


OFFER = {'offered': True, 'included': False, 'reason': None, 'series': None}
NO_OFFER = {'offered': False, 'included': False, 'reason': None, 'series': None}


@pytest.mark.req('LITERARY-EDITOR')
def test_the_overview_is_offered_for_the_last_scene_or_the_whole_of_a_finished_book(tmp_path):
    repo, story, scenes = library(tmp_path, *THREE)
    assert [plan_of(repo, story, scene)['overview'] for scene in scenes] == [NO_OFFER, NO_OFFER, OFFER]
    assert plan_of(repo, story)['overview'] == OFFER
    assert plan_of(repo, story, reading='book')['overview'] == NO_OFFER
    assert plan_of(repo, story, scope='repeats')['overview'] == NO_OFFER
    asked = plan_of(repo, story, scenes[2], overview=True)
    assert (asked['overview'], asked['calls']) == ({**OFFER, 'included': True}, 4)
    assert plan_of(repo, story, scenes[1], overview=True)['calls'] == 2


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('texts', [('Кіт спав.', None, 'Лампа горіла.'), ('Кіт спав.',)], ids=['a scene without a text', 'one scene'])
def test_an_unfinished_or_one_scene_book_has_no_overview(tmp_path, texts):
    repo, story, scenes = library(tmp_path, *texts)
    assert (plan_of(repo, story, scenes[-1])['overview'], plan_of(repo, story)['overview']) == (NO_OFFER, NO_OFFER)


@pytest.mark.req('LITERARY-EDITOR')
def test_an_overview_that_does_not_fit_leaves_the_review_of_the_scene(tmp_path):
    repo, story, scenes = library(tmp_path, 'Кіт спав. ' * 300, 'Дощ ішов. ' * 300, settings=role(max_input_chars=6000))
    plan = plan_of(repo, story, scenes[1], overview=True)
    assert (plan['ready'], plan['calls'], plan['overview']['offered'], plan['overview']['included']) == (True, 2, True, False)
    assert plan['overview']['reason'].startswith('Перевищено операційний ліміт входу')


@pytest.mark.req('LITERARY-EDITOR')
def test_the_fingerprint_names_the_scope_the_reading_and_the_overview(tmp_path):
    repo, story, _ = library(tmp_path, *THREE)
    plans = [plan_of(repo, story), plan_of(repo, story, overview=True), plan_of(repo, story, reading='book'), plan_of(repo, story, scope='repeats')]
    assert len({plan['plan_fingerprint'] for plan in plans}) == 4


@pytest.mark.req('LITERARY-EDITOR')
def test_only_repeats_need_no_role_no_budget_and_no_call(tmp_path):
    repo, story, scenes = book(tmp_path, *REPEATED)
    plan = plan_of(repo, story, scope='repeats')
    assert (plan['ready'], plan['model'], plan['calls'], len(plan['scenes'])) == (True, None, 0, 3)
    assert plan['cost'] == {'per_call_usd': None, 'total_usd': None, 'typical_usd': None, 'reason': None}
    assert plan_of(repo, story, scenes[1], scope='repeats')['ready'] is True


# --- the request on the whole book

@pytest.mark.req('LITERARY-EDITOR')
def test_the_request_has_every_scene_the_dismissed_notes_and_no_scene_to_review(tmp_path):
    repo, story, scenes = library(tmp_path, *THREE)
    review(repo, story, scenes[0], [note((1, 'Кіт'), title='Зайве')])
    save(repo, scenes[0].id, drop=[repo.get_comment_set(scenes[0].id).comments[0].id])
    context = build_book_context(repo, story.id, role())
    assert context.user_text == ('ВІДХИЛЕНІ ЗАУВАГИ (автор лишив ці місця; не повторюй)\n- Зайве: «Кіт»\n\nКНИГА ДЛЯ ПЕРЕВІРКИ\n\n'
                                 '=== СЦЕНА 1. Перша ===\nКіт спав.\n\n=== СЦЕНА 2. Друга ===\nДощ ішов.\n\n=== СЦЕНА 3. Третя ===\nЛампа горіла.')
    assert context.system_text.startswith('Ти — літературний редактор. Тобі дають увесь рукопис')
    assert [row[:2] for row in json.loads(context.fragments['literary_texts'])] == [[s.id, n] for n, s in enumerate(scenes, 1)]
    assert (context.stage, context.scene_id) == ('literary', scenes[2].id)


@pytest.mark.req('LITERARY-EDITOR')
def test_the_overview_names_the_notes_that_stay_and_not_those_it_replaces(tmp_path):
    from tests.generation.test_literary_book import whole
    repo, story, scenes = library(tmp_path, *REPEATED)
    whole(repo, story, scenes, [note((1, 'Кіт'), title='Стара з книги')])
    review(repo, story, scenes[1], [note((2, 'Дощ'), title='Зі сцени')])
    known = 'ВЖЕ ЗНАЙДЕНІ ЗАУВАГИ (не повторюй)\n- сцена 2, Зі сцени: «Дощ»\n\nКНИГА ДЛЯ ПЕРЕВІРКИ'
    assert build_book_context(repo, story.id, role(), known=True).user_text.startswith(known)
    assert build_book_context(repo, story.id, role()).user_text.startswith('КНИГА ДЛЯ ПЕРЕВІРКИ')


@pytest.mark.req('LITERARY-EDITOR')
def test_an_english_book_has_an_english_request(tmp_path):
    repo, story, _ = library(tmp_path, 'The cat slept.', 'It rained.', language='en')
    context = build_book_context(repo, story.id, role())
    assert context.user_text.startswith('BOOK TO REVIEW\n\n=== SCENE 1. Перша ===\nThe cat slept.')
    assert context.system_text.startswith('You are a literary editor. You are given the whole manuscript')


@pytest.mark.req('LITERARY-EDITOR')
def test_a_custom_prompt_serves_the_book_too(tmp_path):
    from storygen.prompt_contracts import expected_contract
    repo, story, _ = library(tmp_path, *THREE)
    ref = repo.save_version(story.id, None, 'prompt', 'Моя вказівка.', [], prompt_contract=expected_contract('literary', role()))
    assert build_book_context(repo, story.id, role(prompt_version_id=ref.id)).system_text == 'Моя вказівка.'


@pytest.mark.req('LITERARY-EDITOR')
def test_a_book_over_the_limits_is_an_overflow(tmp_path):
    repo, story, _ = library(tmp_path, 'Кіт спав. ' * 900)
    with pytest.raises(ContextOverflow):
        build_book_context(repo, story.id, role(max_input_chars=5000))


# --- the run

@pytest.mark.req('LITERARY-EDITOR')
def test_a_book_by_scenes_puts_notes_in_the_scenes_they_quote(tmp_path):
    repo, story, scenes = library(tmp_path, *THREE)
    run, gateway, _ = run_book(repo, story, answer(('А', (1, 'Кіт'))), NO_NOTES, answer(('В', (3, 'Лампа'), (1, 'спав'))))
    assert (run.state, run.error, len(gateway.contexts)) == ('completed', None, 3)
    # The copy of the prose the first step made does not count as a change of the scene by the author.
    assert [(line['scene_id'], line['skipped'], line['placed']) for line in run.checkpoint['results']] == [
        (scenes[0].id, None, 1), (scenes[1].id, None, 0), (scenes[2].id, None, 1)]
    assert [left(repo, scene) for scene in scenes] == [[('Кіт', [('note', 'А')]), ('спав', [('note', 'В')])], None, [('Лампа', [('note', 'В')])]]


@pytest.mark.req('LITERARY-EDITOR')
def test_a_note_in_a_scene_still_to_be_read_does_not_change_it(tmp_path):
    repo, story, scenes = library(tmp_path, *THREE)
    review(repo, story, scenes[2], [note((3, 'Лампа'), (2, 'Дощ'), title='Стара')])
    run, gateway, _ = run_book(repo, story, NO_NOTES, NO_NOTES, NO_NOTES)
    assert ([line['skipped'] for line in run.checkpoint['results']], len(gateway.contexts)) == ([None, None, None], 3)
    assert [left(repo, scene) for scene in scenes] == [None, [], []]


@pytest.mark.req('LITERARY-EDITOR')
def test_a_scene_the_author_changes_is_skipped_and_the_rest_are_read(tmp_path):
    repo, story, scenes = library(tmp_path, *THREE)
    changes = iter([lambda: prose(repo, scenes[1].id, 'Сніг ішов.'), lambda: None])
    run, gateway, _ = run_book(repo, story, NO_NOTES, answer(('В', (3, 'Лампа'))), during=lambda: next(changes)())
    assert (run.state, [line['skipped'] for line in run.checkpoint['results']]) == ('completed', [None, SCENE_CHANGED, None])
    assert (len(gateway.contexts), 'Сніг ішов.' in gateway.contexts[1].user_text) == (2, True)


@pytest.mark.req('LITERARY-EDITOR')
def test_a_failure_in_the_middle_keeps_the_written_scenes_and_a_resume_reads_the_rest(tmp_path):
    repo, story, scenes = library(tmp_path, *THREE)
    failed, gateway, worker = run_book(repo, story, answer(('А', (1, 'Кіт'))), Down(), NO_NOTES, NO_NOTES)
    assert (failed.state, failed.checkpoint['pending'], left(repo, scenes[0])) == ('failed', [scenes[1].id, scenes[2].id], [('Кіт', [('note', 'А')])])
    assert worker.run_readiness(failed.id)['calls'] == 4
    worker.resume(failed.id)
    run = drive(worker, failed.id)
    assert (run.state, len(gateway.contexts), len(run.checkpoint['results'])) == ('completed', 4, 3)


@pytest.mark.req('LITERARY-EDITOR')
def test_a_bad_answer_about_one_scene_does_not_stop_the_book(tmp_path):
    repo, story, _ = library(tmp_path, *THREE)
    run, gateway, _ = run_book(repo, story, NO_NOTES, CUT, CUT, NO_NOTES)
    assert (run.state, len(gateway.contexts), [line['skipped'] for line in run.checkpoint['results']]) == ('completed', 4, [None, SCHEMA_MISMATCH, None])


@pytest.mark.req('LITERARY-EDITOR')
def test_every_step_of_the_book_and_the_overview_has_a_retry_of_its_own(tmp_path):
    repo, story, scenes = library(tmp_path, *THREE)
    run, gateway, _ = run_book(repo, story, CUT, NO_NOTES, CUT, CUT, Runaway(), NO_NOTES, CUT, answer(('З книги', (1, 'Кіт'))), overview=True)
    assert (run.state, len(gateway.contexts)) == ('completed', 8)
    assert [(line['step'], line['skipped'], line.get('retried')) for line in run.checkpoint['results']] == [
        ('scene', None, None), ('scene', SCHEMA_MISMATCH, True), ('scene', None, None), ('book', None, None)]
    assert left(repo, scenes[0]) == [('Кіт', [('note', 'З книги')])]


@pytest.mark.req('LITERARY-EDITOR')
def test_a_spent_retry_of_a_step_that_is_not_read_does_not_shorten_the_others(tmp_path):
    repo, story, scenes = library(tmp_path, 'Кіт спав.', None, 'Лампа горіла.')
    steps = [scene.id for scene in scenes]
    assert [plan_of(repo, story, pending=steps[first:], retried=True)['calls'] for first in (0, 1, 2)] == [3, 2, 1]


@pytest.mark.req('LITERARY-EDITOR')
def test_a_resume_prices_the_whole_book_even_when_every_scene_waits_for_a_decision(tmp_path):
    repo, story, scenes = library(tmp_path, *THREE[:2])
    failed, gateway, worker = run_book(repo, story, Down(), CUT, CUT, reading='book')
    for scene in scenes:
        proposal(repo, story, scene, 'edit', {'editor_import': {'x': 1}})
    plan = worker.run_readiness(failed.id)
    assert (plan['ready'], plan['calls'], [row['reason'] for row in plan['skipped']]) == (True, 2, [PENDING, PENDING])
    worker.resume(failed.id)
    assert (drive(worker, failed.id).state, len(gateway.contexts)) == ('completed', 3)


@pytest.mark.req('LITERARY-EDITOR')
def test_a_resume_of_the_whole_book_without_texts_makes_no_call(tmp_path):
    repo, story, scenes = library(tmp_path, *THREE[:2])
    failed, gateway, worker = run_book(repo, story, Down(), reading='book')
    for scene in scenes:
        repo.set_scene_trashed(story.id, scene.id, repo.get_scene(scene.id).revision, False)
    assert (worker.run_readiness(failed.id)['ready'], worker.run_readiness(failed.id)['calls']) == (True, 0)
    worker.resume(failed.id)
    assert (drive(worker, failed.id).state, len(gateway.contexts)) == ('completed', 1)


@pytest.mark.req('LITERARY-EDITOR')
def test_the_retry_of_the_whole_book_reads_the_texts_of_now(tmp_path):
    repo, story, scenes = library(tmp_path, *THREE)
    changes = iter([lambda: prose(repo, scenes[1].id, 'Сніг ішов.'), lambda: None])
    run, gateway, _ = run_book(repo, story, CUT, answer(('А', (2, 'Сніг'))), during=lambda: next(changes)(), reading='book')
    assert ['Сніг ішов.' in context.user_text for context in gateway.contexts] == [False, True]
    assert (run.state, run.checkpoint['results'][0]['placed'], left(repo, scenes[1])) == ('completed', 1, [('Сніг', [('note', 'А')])])


@pytest.mark.req('LITERARY-EDITOR')
def test_a_crash_after_writing_reads_the_scene_again_and_not_as_changed(tmp_path, monkeypatch):
    from storygen.generation import literary_run
    repo, story, scenes = library(tmp_path, *THREE[:2])
    keep = literary_run._save_checkpoint

    def crash(*_):
        monkeypatch.setattr(literary_run, '_save_checkpoint', keep)
        raise Crash()
    monkeypatch.setattr(literary_run, '_save_checkpoint', crash)
    gateway = Script(*(Gateway(answer(('А', (1, 'Кіт')))) for _ in range(2)), Gateway(NO_NOTES))
    worker, run = start(repo, story, gateway)
    with pytest.raises(Crash):
        drive(worker, run.id)
    worker.recover_interrupted()
    worker.resume(run.id)
    run = drive(worker, run.id)
    assert (run.state, [line['skipped'] for line in run.checkpoint['results']]) == ('completed', [None, None])
    assert left(repo, scenes[0]) == [('Кіт', [('note', 'А')])]


@pytest.mark.req('LITERARY-EDITOR')
def test_a_cancel_between_scenes_keeps_what_is_written(tmp_path):
    repo, story, scenes = library(tmp_path, *THREE)
    held = {}
    gateway = Script(Gateway(answer(('А', (1, 'Кіт')))), during=lambda: held['worker'].cancel(held['run']))
    worker, run = start(repo, story, gateway)
    held.update(worker=worker, run=run.id)
    run = drive(worker, run.id)
    assert (run.state, len(gateway.contexts), run.checkpoint['phase']) == ('cancelled', 1, 'done')


@pytest.mark.req('LITERARY-EDITOR')
def test_the_whole_book_by_one_request(tmp_path):
    repo, story, scenes = library(tmp_path, *REPEATED)
    run, gateway, _ = run_book(repo, story, answer(('А', (1, 'Кіт'), (3, 'Ніч')), ('Б', (2, 'Немає'))), reading='book')
    (line,) = run.checkpoint['results']
    assert (run.state, len(gateway.contexts), line['step'], line['skipped'], line['placed'], line['repeats']) == ('completed', 1, 'book', None, 1, 2)
    assert {id: (row['placed'], row['repeats']) for id, row in line['scenes'].items()} == {scenes[0].id: (1, 0), scenes[1].id: (0, 1), scenes[2].id: (1, 1)}
    assert [item['title'] for item in line['unplaced']] == ['Б']
    assert repo.get_comment_set(scenes[2].id).comments[1].marks[0].reading == 'book'


@pytest.mark.req('LITERARY-EDITOR')
def test_a_cut_answer_about_the_book_writes_nothing(tmp_path):
    repo, story, scenes = library(tmp_path, *REPEATED)
    run, _, _ = run_book(repo, story, CUT, CUT, reading='book')
    assert run.checkpoint['results'] == [{'step': 'book', 'scene_id': None, 'skipped': SCHEMA_MISMATCH, 'retried': True}]
    assert (run.state, [left(repo, s) for s in scenes]) == ('completed', [None] * 3)


@pytest.mark.req('LITERARY-EDITOR')
def test_the_overview_follows_the_scene_and_keeps_its_notes_and_repeats(tmp_path):
    repo, story, scenes = library(tmp_path, *REPEATED)
    run, gateway, _ = run_book(repo, story, answer(('Зі сцени', (3, 'Ніч'))), answer(('З книги', (1, 'Кіт'))), scene=scenes[2], overview=True)
    assert [line['step'] for line in run.checkpoint['results']] == ['scene', 'book']
    assert 'сцена 3, Зі сцени: «Ніч»' in gateway.contexts[1].user_text
    assert [left(repo, scene) for scene in scenes] == [
        [('Кіт', [('note', 'З книги')])], None,
        [('Лампа тихо горіла', [('repeat', 'Лампа тихо горіла')]), ('Ніч', [('note', 'Зі сцени')])]]


@pytest.mark.req('LITERARY-EDITOR')
def test_a_failed_overview_leaves_the_notes_and_a_resume_asks_only_for_it(tmp_path):
    repo, story, scenes = library(tmp_path, *THREE)
    failed, gateway, worker = run_book(repo, story, answer(('А', (3, 'Лампа'))), Down(), NO_NOTES, scene=scenes[2], overview=True)
    assert (failed.state, failed.checkpoint['pending'], left(repo, scenes[2])) == ('failed', ['book'], [('Лампа', [('note', 'А')])])
    assert worker.run_readiness(failed.id)['calls'] == 2
    worker.resume(failed.id)
    assert (drive(worker, failed.id).state, len(gateway.contexts)) == ('completed', 3)


@pytest.mark.req('LITERARY-EDITOR')
def test_only_repeats_run_without_a_role_and_without_attempts(tmp_path):
    repo, story, scenes = book(tmp_path, *REPEATED)
    run, gateway, _ = run_book(repo, story, scope='repeats')
    assert (run.state, gateway.contexts, repo.list_attempts(story.id)) == ('completed', [], [])
    assert [line['repeats'] for line in run.checkpoint['results']] == [0, 1, 1]
    assert left(repo, scenes[1]) == [('Лампа тихо горіла', [('repeat', 'Лампа тихо горіла')])]


@pytest.mark.req('LITERARY-EDITOR')
def test_only_repeats_can_be_paused_and_resumed_without_a_role(tmp_path):
    repo, story, _ = book(tmp_path, *REPEATED)
    worker, run = start(repo, story, Script(), scope='repeats')
    worker.pause(run.id)
    worker.resume(run.id)
    assert drive(worker, run.id).state == 'completed'


@pytest.mark.req('LITERARY-EDITOR')
def test_a_stale_plan_of_the_book_is_refused(tmp_path):
    repo, story, scenes = library(tmp_path, *THREE)
    seen = plan_of(repo, story)['plan_fingerprint']
    prose(repo, scenes[1].id, 'Сніг ішов.')
    worker = RunCoordinator(repo, gateway_factory=lambda _: Script())
    with pytest.raises(RevisionConflict, match=PLAN_CHANGED):
        worker.enqueue(RunRequest(story_id=story.id, mode='literary', literary_plan_fingerprint=seen), 'old')


# --- the request and the setting

@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('fields', [
    {'literary_source': 'draft'}, {'scene_id': 'x', 'literary_reading': 'book'}, {'literary_reading': 'book', 'literary_overview': True},
    {'literary_scope': 'repeats', 'literary_overview': True}, {'literary_scope': 'repeats', 'literary_reading': 'scenes'},
    {'mode': 'prepare', 'literary_plan_fingerprint': None, 'literary_scope': 'repeats'},
    {'mode': 'prepare', 'literary_plan_fingerprint': None, 'literary_overview': True},
    {'mode': 'prepare', 'literary_plan_fingerprint': None, 'literary_reading': 'book'}])
def test_options_that_do_not_go_together_are_refused(fields):
    with pytest.raises(ValueError):
        RunRequest(**{'story_id': 's', 'mode': 'literary', 'literary_plan_fingerprint': 'a' * 64, **fields})


@pytest.mark.req('LITERARY-EDITOR')
def test_default_options_are_not_written():
    dumped = RunRequest(story_id='s', mode='literary', literary_plan_fingerprint='a' * 64).model_dump()
    assert {key for key in dumped if key.startswith('literary')} == {'literary_plan_fingerprint'}


@pytest.mark.req('LITERARY-EDITOR')
def test_the_reading_belongs_to_the_literary_editor_and_is_not_written_by_default(tmp_path):
    repo, story, _ = book(tmp_path, *THREE)
    save_role_settings(repo, story.id, 'literary', role(literary_reading='book'), repo.get_story(story.id).revision)
    assert get_role_settings(repo, story.id)['literary'].literary_reading == 'book'
    assert 'literary_reading' not in role().model_dump()
    with pytest.raises(ValueError, match=LITERARY_READING_ONLY):
        save_role_settings(repo, story.id, 'editor', role(literary_reading='book'), repo.get_story(story.id).revision)


@pytest.mark.req('LITERARY-EDITOR')
def test_a_resume_shows_the_reading_the_run_was_started_with(tmp_path):
    repo, story, _ = library(tmp_path, *THREE)
    failed, _, worker = run_book(repo, story, Down())
    save_role_settings(repo, story.id, 'literary', role(literary_reading='book'), repo.get_story(story.id).revision)
    plan = worker.run_readiness(failed.id)
    assert (plan['reading'], plan['calls']) == ('scenes', 6)


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('limits', [{'max_input_chars': 400_000}, {'context_tokens': 200_000}])
def test_larger_input_limits_in_the_queue_wait_for_a_new_consent(tmp_path, limits):
    repo, story, _ = library(tmp_path, *THREE)
    gateway = Script(Gateway(NO_NOTES))
    worker, run = start(repo, story, gateway)
    save_role_settings(repo, story.id, 'literary', role(**limits), repo.get_story(story.id).revision)
    run = drive(worker, run.id)
    assert (run.state, run.error, gateway.contexts) == ('failed', MODEL_CHANGED, [])


@pytest.mark.req('LITERARY-EDITOR')
def test_a_scene_trashed_before_a_resume_is_a_line_and_the_rest_of_the_book_is_read(tmp_path):
    repo, story, scenes = library(tmp_path, *THREE)
    failed, gateway, worker = run_book(repo, story, Down(), *[NO_NOTES] * 3, overview=True)
    repo.set_scene_trashed(story.id, scenes[1].id, repo.get_scene(scenes[1].id).revision, False)
    assert worker.run_readiness(failed.id)['calls'] == 6
    worker.resume(failed.id)
    run = drive(worker, failed.id)
    assert (run.state, len(gateway.contexts)) == ('completed', 4)
    assert [(line['step'], line['skipped']) for line in run.checkpoint['results']] == [('scene', None), ('scene', SCENE_CHANGED), ('scene', None), ('book', None)]


@pytest.mark.req('LITERARY-EDITOR')
def test_a_review_of_a_trashed_scene_says_so_and_goes_on_after_it_is_restored(tmp_path):
    repo, story, scenes = library(tmp_path, *THREE)
    failed, _, worker = run_book(repo, story, Down(), NO_NOTES, NO_NOTES, scene=scenes[2], overview=True)
    revision = repo.get_scene(scenes[2].id).revision
    repo.set_scene_trashed(story.id, scenes[2].id, revision, False)
    with pytest.raises(KeyError, match='Сцена у кошику'):
        worker.run_readiness(failed.id)
    repo.set_scene_trashed(story.id, scenes[2].id, revision + 1, True)
    worker.resume(failed.id)
    run = drive(worker, failed.id)
    assert (run.state, [line['skipped'] for line in run.checkpoint['results']]) == ('completed', [None, None])


@pytest.mark.req('LITERARY-EDITOR')
def test_a_scene_line_names_the_other_scenes_its_notes_went_to(tmp_path):
    repo, story, scenes = library(tmp_path, *THREE)
    run, _, _ = run_book(repo, story, NO_NOTES, NO_NOTES, answer(('А', (1, 'Кіт')), ('Б', (3, 'Лампа'))))
    line = run.checkpoint['results'][2]
    assert (line['placed'], {id: row['placed'] for id, row in line['scenes'].items()}) == (2, {scenes[0].id: 1, scenes[2].id: 1})


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('options', [{}, {'reading': 'book'}, {'scope': 'repeats'}])
def test_a_plan_of_the_book_changes_with_the_comments_of_its_scenes(tmp_path, options):
    repo, story, scenes = library(tmp_path, *THREE)
    draft(repo, scenes[0].id, THREE[0])
    save(repo, scenes[0].id, extra=[mine(THREE[0], 'спав')])
    before = plan_of(repo, story, **options)
    save(repo, scenes[0].id, drop=[repo.get_comment_set(scenes[0].id).comments[0].id])
    after = plan_of(repo, story, **options)
    assert (after['versions'] == before['versions'], after['plan_fingerprint'] == before['plan_fingerprint']) == (True, False)


@pytest.mark.req('LITERARY-EDITOR')
def test_reasoning_that_spends_the_answer_stops_the_book_at_its_scene(tmp_path):
    repo, story, scenes = library(tmp_path, *THREE)
    first = answer(('Зайве', (1, 'Кіт спав')))
    run, gateway, worker = run_book(repo, story, first, Thinking(8000), *[NO_NOTES] * 2)
    assert (run.state, run.error, len(gateway.contexts)) == ('failed', REASONING_LIMIT, 2)
    assert run.checkpoint['pending'] == [scenes[1].id, scenes[2].id]
    assert [comment.anchor.source_quote for comment in repo.get_comment_set(scenes[0].id).comments] == ['Кіт спав']
    worker.resume(run.id)
    run = drive(worker, run.id)
    assert (run.state, [line['scene_id'] for line in run.checkpoint['results']]) == ('completed', [scene.id for scene in scenes])


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('answers, options, calls', [
    pytest.param([NO_NOTES] * 3, {'overview': True}, 4, id='the overview'),
    pytest.param([], {'reading': 'book'}, 1, id='the whole book')])
def test_reasoning_that_spends_the_answer_about_the_book_stops_the_run(tmp_path, answers, options, calls):
    repo, story, _ = library(tmp_path, *THREE)
    run, gateway, _ = run_book(repo, story, *answers, Thinking(8000), **options)
    assert (run.state, run.error, run.checkpoint['pending'], len(gateway.contexts)) == ('failed', REASONING_LIMIT, ['book'], calls)
