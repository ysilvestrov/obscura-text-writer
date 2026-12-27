"""LITERARY-EDITOR: the preview of a review of one scene and the queue run that makes it."""
import json
import re

import pytest

from storygen.authoring.blueprints import save_role_settings
from storygen.billing.service import set_limit
from storygen.characters.extract_plan import NO_BUDGET_LIMIT
from storygen.domain import RevisionConflict
from storygen.generation.audit_cost import NO_PRICE
from storygen.generation.literary_material import NO_TEXT, PENDING
from storygen.generation.literary_output import REASONING_LIMIT, SCHEMA_MISMATCH
from storygen.generation.literary_plan import DONE, MODEL_CHANGED, PLAN_CHANGED, RUNNING, SCENE_CHANGED, literary_plan
from storygen.generation.literary_review import CHANGED
from storygen.generation.literary_settings import NO_ROLE
from storygen.generation.worker import RunCoordinator
from storygen.providers.models import ProviderSettings
from storygen.providers.streaming import GenerationEvent, whitespace_runaway_message
from storygen.run_models import RunRequest
from tests.generation.test_audit_cost import tariff
from tests.generation.test_audit_run import drive
from tests.generation.test_extract_run import Crash
from tests.generation.test_literary_context import Gateway, book, draft, proposal, prose, role
from tests.generation.test_literary_review import mine, save

NOTE = {'title': 'Зайве', 'quotes': [{'scene': 2, 'text': 'Кіт спав'}], 'comment': 'Навіщо?'}
NOTHING = '{"notes":[]}'


def answer(*notes):
    return json.dumps({'notes': notes or [NOTE]}, ensure_ascii=False)


def story_of(tmp_path, settings=None):
    repo, story, scenes = book(tmp_path, 'Дощ ішов.', 'Кіт спав. Лампа горіла.', 'Далі.')
    save_role_settings(repo, story.id, 'literary', settings or role(), repo.get_story(story.id).revision)
    return repo, story, scenes


def cloud():
    return role(provider=ProviderSettings(provider='openrouter', model='cloud-model'))


class Script:
    """One gateway per call, in order; `during` runs inside every call before its answer."""

    def __init__(self, *gateways, during=lambda: None):
        self.gateways, self.during, self.contexts = list(gateways), during, []

    def stream(self, context, cancel):
        self.contexts.append(context)
        self.during()
        gateway = self.gateways[len(self.contexts) - 1]
        if isinstance(gateway, BaseException):
            raise gateway
        yield from gateway.stream(context, cancel)


class Down:
    def stream(self, context, cancel):
        yield GenerationEvent(type='error', message='Провайдер недоступний', failure={'category': 'technical', 'message': 'Провайдер недоступний'})


class Runaway:
    """The model got stuck on whitespace: what `providers/streaming.py` sends for it."""

    def stream(self, context, cancel):
        yield GenerationEvent(type='error', message=whitespace_runaway_message(), failure={'category': 'degenerate_output', 'message': ''})


class Silent:
    """A cut answer of a provider that reports no split of the output."""

    def stream(self, context, cancel):
        yield GenerationEvent(type='delta', text=CUT)
        yield GenerationEvent(type='terminal', finish_reason='length', usage={'completion_tokens': 8000})


class Thinking:
    """An answer cut at the output limit, with what the provider reported about it."""

    def __init__(self, reasoning, text=''):
        self.text = text
        self.usage = {'completion_tokens': 8000, 'completion_tokens_details': {'reasoning_tokens': reasoning}}

    def stream(self, context, cancel):
        yield GenerationEvent(type='delta', text=self.text)
        yield GenerationEvent(type='terminal', finish_reason='length', usage=self.usage)


CUT = '{"notes":['
DAMAGED = answer({**NOTE, 'comment': 'Нав\ufffd\ufffd\ufffd\ufffdіщо?'})
# A model answer that cannot be used -> the reason in the summary after the second one.
UNUSABLE = [
    pytest.param(lambda: Gateway(CUT), SCHEMA_MISMATCH, id='protocol'),
    pytest.param(lambda: Gateway(''), 'Модель не дала відповіді', id='empty'),
    pytest.param(lambda: Gateway(CUT, 'length'), 'Відповідь Літературного редактора обірвано: вичерпано ліміт виводу', id='limit'),
    pytest.param(Runaway, 'Модель зациклилася на пробілах у структурованій відповіді (понад 1024 поспіль); потік зупинено, частковий текст збережено. '
                          'Імовірно, промпт не описує обов’язкове поле JSON-схеми.', id='whitespace'),
    pytest.param(lambda: Gateway(DAMAGED), 'Відповідь моделі пошкоджена: слів із символом «\ufffd» — 1. Нічого не збережено; повторіть запуск.', id='damaged')]


def request(repo, story, scene, **extra):
    fingerprint = literary_plan(repo, story.id, scene.id, extra.get('literary_source'))['plan_fingerprint']
    return RunRequest(**{'story_id': story.id, 'scene_id': scene.id, 'mode': 'literary', 'literary_plan_fingerprint': fingerprint, **extra})


def start(repo, story, scene, gateway, request_id='one', **extra):
    worker = RunCoordinator(repo, gateway_factory=lambda _: gateway)
    return worker, worker.enqueue(request(repo, story, scene, **extra), request_id)


def quotes(repo, scene):
    notes = repo.get_comment_set(scene.id)
    return [c.anchor.source_quote for c in notes.comments] if notes else None


@pytest.mark.req('LITERARY-EDITOR')
def test_the_preview_names_the_scene_the_model_and_no_price_of_a_local_model(tmp_path):
    repo, story, scenes = story_of(tmp_path)
    plan = literary_plan(repo, story.id, scenes[1].id)
    assert re.fullmatch('[0-9a-f]{64}', plan.pop('plan_fingerprint'))
    assert plan == {
        'ready': True, 'reason': None, 'skipped': [], 'calls': 2, 'model': {'provider': 'local', 'model': 'lit'}, 'scope': 'all', 'reading': None,
        'series': None, 'overview': {'offered': False, 'included': False, 'reason': None, 'series': None},
        'scenes': [{'scene_id': scenes[1].id, 'source': 'prose', 'dropped': 0, 'series': None}],
        'versions': {scenes[0].id: scenes[0].heads['prose'], scenes[1].id: scenes[1].heads['prose']},
        'cost': {'per_call_usd': None, 'total_usd': None, 'typical_usd': None, 'reason': None}}


@pytest.mark.req('LITERARY-EDITOR')
def test_a_cloud_model_is_priced_as_its_reserve(tmp_path):
    repo, story, scenes = story_of(tmp_path, cloud())
    assert literary_plan(repo, story.id, scenes[1].id)['reason'] == NO_BUDGET_LIMIT
    set_limit(repo, 'story:' + story.id, '10', 0)
    assert literary_plan(repo, story.id, scenes[1].id)['cost']['reason'] == NO_PRICE
    tariff(repo)
    plan = literary_plan(repo, story.id, scenes[1].id)
    # $1 per million input tokens, $2 per million output tokens; the output cap of the role is 8000: $0.0160,
    # and about 4400 bytes of the request: $0.0044. An unusable answer is asked once more, so the bound is doubled.
    assert (plan['ready'], plan['cost']) == (True, {'per_call_usd': '0.0204', 'total_usd': '0.0408', 'typical_usd': '0.0204', 'reason': None})


@pytest.mark.req('LITERARY-EDITOR')
def test_the_preview_says_why_a_scene_is_not_reviewed(tmp_path):
    repo, story, (scene,) = book(tmp_path, None)
    assert literary_plan(repo, story.id, scene.id)['reason'] == NO_ROLE
    save_role_settings(repo, story.id, 'literary', role(), repo.get_story(story.id).revision)
    plan = literary_plan(repo, story.id, scene.id)
    assert (plan['ready'], plan['reason'], plan['scenes'], plan['calls']) == (False, NO_TEXT, [], 0)
    assert plan['skipped'] == [{'scene_id': scene.id, 'reason': NO_TEXT}]
    draft(repo, scene.id, 'Текст.')
    proposal(repo, story, scene, 'edit', {'editor_import': {'x': 1}})
    assert literary_plan(repo, story.id, scene.id)['reason'] == PENDING


@pytest.mark.req('LITERARY-EDITOR')
def test_a_scene_larger_than_the_limits_is_refused_with_the_numbers(tmp_path):
    repo, story, scenes = story_of(tmp_path, role(max_input_chars=1000))
    prose(repo, scenes[1].id, 'я' * 1200)
    plan = literary_plan(repo, story.id, scenes[1].id)
    assert (plan['ready'], plan['calls']) == (False, 0)
    assert re.fullmatch(r'Перевищено операційний ліміт входу: \d+ символів, дозволено 1000; приблизно \d+ токенів, доступно 92000\. Текст не обрізано\.', plan['reason'])


@pytest.mark.req('LITERARY-EDITOR')
def test_the_fingerprint_follows_what_the_review_reads(tmp_path):
    repo, story, scenes = story_of(tmp_path)

    def fingerprint():
        return literary_plan(repo, story.id, scenes[1].id)['plan_fingerprint']
    first = fingerprint()
    prose(repo, scenes[2].id, 'Пізніша сцена змінилася.')
    assert fingerprint() == first
    prose(repo, scenes[0].id, 'Сніг ішов.')
    second = fingerprint()
    text = 'Кіт спав удень.'
    draft(repo, scenes[1].id, text)
    third = fingerprint()
    save(repo, scenes[1].id, extra=[mine(text, 'Кіт')])
    assert len({first, second, third, fingerprint()}) == 4


@pytest.mark.req('LITERARY-EDITOR')
def test_a_run_writes_the_notes_and_its_summary(tmp_path):
    repo, story, scenes = story_of(tmp_path)
    lost = {**NOTE, 'title': 'Немає', 'quotes': [{'scene': 2, 'text': 'Собака гавкав'}]}
    worker, run = start(repo, story, scenes[1], gateway := Script(Gateway(answer(NOTE, lost))))
    assert (run.tasks, run.checkpoint['phase'], run.checkpoint['pending']) == ([], 'reading', [scenes[1].id])
    run = drive(worker, run.id)
    assert (run.state, run.error, len(gateway.contexts), quotes(repo, scenes[1])) == ('completed', None, 1, ['Кіт спав'])
    version = repo.get_scene(scenes[1].id).heads['draft']
    assert run.checkpoint == {'phase': 'done', 'pending': [], 'results': [{
        'step': 'scene', 'scene_id': scenes[1].id, 'skipped': None, 'placed': 1, 'dropped': 0, 'repeats': 0, 'repeats_dropped': 0, 'earlier_dropped': 0, 'series': None, 'created_draft': True,
        'version_id': version, 'scenes': {scenes[1].id: {'placed': 1, 'repeats': 0, 'version_id': version, 'created_draft': True}},
        'unplaced': [{'title': 'Немає', 'comment': 'Навіщо?', 'quotes': lost['quotes'], 'reason': 'not_found', 'scene': None}]}]}


@pytest.mark.req('LITERARY-EDITOR')
def test_a_review_without_notes_completes_and_writes_nothing(tmp_path):
    repo, story, scenes = story_of(tmp_path)
    worker, run = start(repo, story, scenes[1], Script(Gateway(NOTHING)))
    run = drive(worker, run.id)
    assert (run.state, run.checkpoint['results'][0]['placed'], run.checkpoint['results'][0]['version_id']) == ('completed', 0, None)
    assert 'draft' not in repo.get_scene(scenes[1].id).heads


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('bad, reason', UNUSABLE)
def test_an_unusable_answer_is_asked_once_more(tmp_path, bad, reason):
    repo, story, scenes = story_of(tmp_path)
    worker, run = start(repo, story, scenes[1], gateway := Script(bad(), Gateway(answer())))
    run = drive(worker, run.id)
    assert (run.state, len(gateway.contexts), quotes(repo, scenes[1])) == ('completed', 2, ['Кіт спав'])
    assert [(line['skipped'], 'retried' in line) for line in run.checkpoint['results']] == [(None, False)]


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('bad, reason', UNUSABLE)
def test_a_second_unusable_answer_is_a_line_of_the_summary(tmp_path, bad, reason):
    repo, story, scenes = story_of(tmp_path)
    worker, run = start(repo, story, scenes[1], gateway := Script(bad(), bad()))
    run = drive(worker, run.id)
    assert (run.state, len(gateway.contexts), quotes(repo, scenes[1])) == ('completed', 2, None)
    assert run.checkpoint['results'] == [{'step': 'scene', 'scene_id': scenes[1].id, 'skipped': reason, 'retried': True}]


@pytest.mark.req('LITERARY-EDITOR')
def test_a_scene_changed_during_an_unusable_answer_is_not_asked_again(tmp_path):
    repo, story, scenes = story_of(tmp_path)
    worker, run = start(repo, story, scenes[1], gateway := Script(Gateway(CUT), during=lambda: draft(repo, scenes[1].id, 'Моя чернетка.')))
    run = drive(worker, run.id)
    assert (run.state, len(gateway.contexts)) == ('completed', 1)
    assert run.checkpoint['results'] == [{'step': 'scene', 'scene_id': scenes[1].id, 'skipped': SCENE_CHANGED}]


@pytest.mark.req('LITERARY-EDITOR')
def test_a_cancel_after_an_unusable_answer_stops_the_retry(tmp_path):
    repo, story, scenes = story_of(tmp_path)
    worker, run = start(repo, story, scenes[1], gateway := Script(Runaway()))
    record = worker.event
    # The answer is saved as failed first; the cancel comes before the second call.
    actions = {'stage_finished': lambda: worker.cancel(run.id)}

    def event(run_id, kind, data):
        record(run_id, kind, data)
        actions.get(kind, lambda: None)()
    worker.event = event
    run = drive(worker, run.id)
    assert repo.list_attempts(story.id)[-1].state == 'failed'
    assert (run.state, len(gateway.contexts), run.checkpoint['results']) == ('cancelled', 1, [])


@pytest.mark.req('LITERARY-EDITOR')
def test_a_pause_during_an_unusable_answer_leaves_one_call_to_the_resume(tmp_path):
    repo, story, scenes = story_of(tmp_path)
    actions = iter([lambda: held['worker'].pause(held['run']), lambda: None])
    held = {}
    worker, run = start(repo, story, scenes[1], gateway := Script(Runaway(), Gateway(CUT), during=lambda: next(actions)()))
    held.update(worker=worker, run=run.id)
    paused = drive(worker, run.id)
    assert (paused.state, len(gateway.contexts), paused.checkpoint['retried'], worker.run_readiness(run.id)['calls']) == ('paused', 1, True, 1)
    worker.resume(run.id)
    run = drive(worker, run.id)
    assert (run.state, len(gateway.contexts)) == ('completed', 2)
    assert run.checkpoint['results'] == [{'step': 'scene', 'scene_id': scenes[1].id, 'skipped': SCHEMA_MISMATCH, 'retried': True}]


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('gateways, retried, calls', [
    pytest.param([Down(), Runaway(), Gateway(answer())], False, 2, id='the first call'),
    pytest.param([Runaway(), Down(), Gateway(answer())], True, 1, id='the retry')])
def test_a_provider_failure_does_not_spend_the_retry(tmp_path, gateways, retried, calls):
    repo, story, scenes = story_of(tmp_path)
    worker, run = start(repo, story, scenes[1], gateway := Script(*gateways))
    failed = drive(worker, run.id)
    assert (failed.state, failed.checkpoint['retried'], worker.run_readiness(run.id)['calls']) == ('failed', retried, calls)
    worker.resume(run.id)
    assert (drive(worker, run.id).state, len(gateway.contexts), quotes(repo, scenes[1])) == ('completed', 3, ['Кіт спав'])


def before_the_update(worker, run):
    """The run as an older version queued it: its author agreed to one call per step."""
    del run.checkpoint['retried']
    worker._save(run)


@pytest.mark.req('LITERARY-EDITOR')
def test_a_run_queued_before_the_update_does_not_retry(tmp_path):
    repo, story, scenes = story_of(tmp_path)
    worker, run = start(repo, story, scenes[1], gateway := Script(Runaway()))
    before_the_update(worker, run)
    run = drive(worker, run.id)
    assert (run.state, len(gateway.contexts)) == ('completed', 1)
    assert run.checkpoint['results'] == [{'step': 'scene', 'scene_id': scenes[1].id, 'skipped': whitespace_runaway_message()}]


@pytest.mark.req('LITERARY-EDITOR')
def test_a_resume_agrees_to_the_retry_of_an_older_run(tmp_path):
    repo, story, scenes = story_of(tmp_path)
    worker, run = start(repo, story, scenes[1], gateway := Script(Down(), Runaway(), Gateway(answer())))
    before_the_update(worker, run)
    drive(worker, run.id)
    assert worker.run_readiness(run.id)['calls'] == 2
    worker.resume(run.id)
    assert (drive(worker, run.id).state, len(gateway.contexts), quotes(repo, scenes[1])) == ('completed', 3, ['Кіт спав'])


@pytest.mark.req('LITERARY-EDITOR')
def test_a_resume_after_a_spent_retry_is_priced_as_one_call(tmp_path):
    repo, story, scenes = story_of(tmp_path, cloud())
    set_limit(repo, 'story:' + story.id, '10', 0)
    tariff(repo)
    fresh, spent = (literary_plan(repo, story.id, scenes[1].id, pending=[scenes[1].id], retried=retried) for retried in (False, True))
    assert [(plan['calls'], plan['cost']['total_usd'], plan['cost']['typical_usd']) for plan in (fresh, spent)] == [
        (2, '0.0408', '0.0204'), (1, '0.0204', '0.0204')]
    assert fresh['plan_fingerprint'] != spent['plan_fingerprint']


@pytest.mark.req('LITERARY-EDITOR')
def test_the_author_saved_the_scene_while_the_model_read_it(tmp_path):
    repo, story, scenes = story_of(tmp_path)
    worker, run = start(repo, story, scenes[1], Script(Gateway(answer()), during=lambda: draft(repo, scenes[1].id, 'Моя чернетка.')))
    run = drive(worker, run.id)
    assert (run.state, run.checkpoint['results']) == ('completed', [{'step': 'scene', 'scene_id': scenes[1].id, 'skipped': CHANGED}])
    assert quotes(repo, scenes[1]) is None
    assert repo.read_text(repo.get_scene(scenes[1].id).heads['draft']) == 'Моя чернетка.'
    (attempt,) = repo.list_attempts(story.id, run.id)
    assert attempt.context['literary_response'] == {'notes': [NOTE]}


@pytest.mark.req('LITERARY-EDITOR')
def test_a_scene_changed_in_the_queue_is_not_asked_about(tmp_path):
    repo, story, scenes = story_of(tmp_path)
    worker, run = start(repo, story, scenes[1], gateway := Script())
    prose(repo, scenes[0].id, 'Сніг ішов.')
    run = drive(worker, run.id)
    assert (run.state, gateway.contexts) == ('completed', [])
    assert run.checkpoint['results'] == [{'step': 'scene', 'scene_id': scenes[1].id, 'skipped': SCENE_CHANGED}]


@pytest.mark.req('LITERARY-EDITOR')
def test_a_provider_failure_stops_the_run_and_a_resume_asks_again(tmp_path):
    repo, story, scenes = story_of(tmp_path)
    worker, run = start(repo, story, scenes[1], gateway := Script(Down(), Gateway(answer())))
    failed = drive(worker, run.id)
    assert (failed.state, failed.error, failed.checkpoint['pending']) == ('failed', 'Провайдер недоступний', [scenes[1].id])
    assert worker.run_readiness(run.id)['calls'] == 2
    worker.resume(run.id)
    assert (drive(worker, run.id).state, len(gateway.contexts), quotes(repo, scenes[1])) == ('completed', 2, ['Кіт спав'])


@pytest.mark.req('LITERARY-EDITOR')
def test_a_failed_run_can_be_cancelled_for_good(tmp_path):
    repo, story, scenes = story_of(tmp_path)
    worker, run = start(repo, story, scenes[1], Script(Down()))
    drive(worker, run.id)
    cancelled = worker.cancel(run.id)
    assert (cancelled.state, cancelled.checkpoint['phase']) == ('cancelled', 'done')
    with pytest.raises(ValueError, match=DONE):
        worker.resume(run.id)


@pytest.mark.req('LITERARY-EDITOR')
def test_cancelling_during_the_call_writes_nothing(tmp_path):
    repo, story, scenes = story_of(tmp_path)
    held = {}
    worker, run = start(repo, story, scenes[1], Script(Down(), during=lambda: held['cancel']()))
    held['cancel'] = lambda: worker.cancel(run.id)
    run = drive(worker, run.id)
    assert (run.state, run.checkpoint['results'], quotes(repo, scenes[1])) == ('cancelled', [], None)


@pytest.mark.req('LITERARY-EDITOR')
def test_a_restart_inside_the_call_asks_the_scene_again(tmp_path):
    repo, story, scenes = story_of(tmp_path)
    worker, run = start(repo, story, scenes[1], Script(Crash(), Gateway(answer())))
    with pytest.raises(Crash):
        drive(worker, run.id)
    worker.recover_interrupted()
    worker.resume(run.id)
    assert (drive(worker, run.id).state, quotes(repo, scenes[1])) == ('completed', ['Кіт спав'])


@pytest.mark.req('LITERARY-EDITOR')
def test_a_stale_plan_and_a_second_run_are_refused(tmp_path):
    repo, story, scenes = story_of(tmp_path)
    worker = RunCoordinator(repo, gateway_factory=lambda _: Script())
    seen = request(repo, story, scenes[1])
    prose(repo, scenes[0].id, 'Сніг ішов.')
    with pytest.raises(RevisionConflict, match=PLAN_CHANGED):
        worker.enqueue(seen, 'old')
    assert worker.list_runs(story.id) == []
    worker.enqueue(request(repo, story, scenes[1]), 'one')
    with pytest.raises(RevisionConflict, match=RUNNING):
        worker.enqueue(request(repo, story, scenes[2]), 'two')


@pytest.mark.req('LITERARY-EDITOR')
def test_the_author_mode_allows_a_review(tmp_path):
    repo, story, scenes = story_of(tmp_path)
    with repo.db.connection() as db:
        db.execute("UPDATE stories SET payload=json_set(payload,'$.writing_mode','author') WHERE id=?", (story.id,))
    repo.db.bump_generation()
    worker, run = start(repo, story, scenes[1], Script(Gateway(answer())))
    assert (drive(worker, run.id).state, quotes(repo, scenes[1])) == ('completed', ['Кіт спав'])


@pytest.mark.req('LITERARY-EDITOR')
def test_the_author_can_send_the_other_head(tmp_path):
    repo, story, scenes = story_of(tmp_path)
    draft(repo, scenes[1].id, 'Кіт спав у чернетці.')
    worker, run = start(repo, story, scenes[1], gateway := Script(Gateway(NOTHING)), literary_source='prose')
    drive(worker, run.id)
    assert 'Лампа горіла.' in gateway.contexts[0].user_text and 'у чернетці' not in gateway.contexts[0].user_text


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('fields', [{'literary_plan_fingerprint': None}, {'mode': 'fact_check'},
                                    {'mode': 'fact_check', 'literary_plan_fingerprint': None, 'literary_source': 'draft'}])
def test_a_request_needs_its_plan_and_other_modes_have_none(fields):
    with pytest.raises(ValueError):
        RunRequest(**{'story_id': 's', 'scene_id': 'x', 'mode': 'literary', 'literary_plan_fingerprint': 'a' * 64, **fields})


@pytest.mark.req('LITERARY-EDITOR')
def test_an_earlier_scene_the_parser_cannot_read_does_not_break_the_run(tmp_path):
    repo, story, scenes = story_of(tmp_path)
    prose(repo, scenes[0].id, '&#128;— Привіт.', 'markdown')
    worker, run = start(repo, story, scenes[1], Script(Gateway(answer())))
    run = drive(worker, run.id)
    assert (run.state, quotes(repo, scenes[1])) == ('completed', ['Кіт спав'])


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('changed', [
    {'provider': ProviderSettings(provider='local', model='other')},
    {'max_output_tokens': 9000},
], ids=['model', 'output limit'])
def test_a_model_changed_in_the_queue_waits_for_a_new_consent(tmp_path, changed):
    repo, story, scenes = story_of(tmp_path)
    worker, run = start(repo, story, scenes[1], gateway := Script(Gateway(answer())))
    save_role_settings(repo, story.id, 'literary', role(**changed), repo.get_story(story.id).revision)
    stopped = drive(worker, run.id)
    assert (stopped.state, stopped.error, gateway.contexts) == ('failed', MODEL_CHANGED, [])
    worker.resume(run.id)  # the resume shows the model of now and asks for the consent
    assert (drive(worker, run.id).state, len(gateway.contexts), quotes(repo, scenes[1])) == ('completed', 1, ['Кіт спав'])


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('gateway', [
    pytest.param(Thinking(8000), id='all of it'),
    pytest.param(Thinking(4000, text=CUT), id='exactly half')])
def test_an_answer_cut_by_reasoning_stops_the_run_without_a_retry(tmp_path, gateway):
    repo, story, scenes = story_of(tmp_path)
    worker, run = start(repo, story, scenes[1], script := Script(gateway))
    run = drive(worker, run.id)
    assert (run.state, run.error, len(script.contexts), quotes(repo, scenes[1])) == ('failed', REASONING_LIMIT, 1, None)
    assert (run.checkpoint['pending'], run.checkpoint['results'], run.checkpoint['retried']) == ([scenes[1].id], [], False)


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('gateway', [
    pytest.param(Thinking(3999, text='{"notes":['), id='less than half'),
    pytest.param(Thinking(0, text='{"notes":['), id='none'),
    pytest.param(Thinking(None, text='{"notes":['), id='null'),
    pytest.param(Silent(), id='not reported')])
def test_an_answer_cut_by_its_own_length_is_asked_once_more(tmp_path, gateway):
    repo, story, scenes = story_of(tmp_path)
    worker, run = start(repo, story, scenes[1], script := Script(gateway, Gateway(answer())))
    assert (drive(worker, run.id).state, len(script.contexts), quotes(repo, scenes[1])) == ('completed', 2, ['Кіт спав'])


@pytest.mark.req('LITERARY-EDITOR')
def test_a_resume_after_reasoning_asks_the_scene_with_the_role_of_now(tmp_path):
    repo, story, scenes = story_of(tmp_path)
    worker, run = start(repo, story, scenes[1], script := Script(Thinking(8000), Gateway(answer())))
    drive(worker, run.id)
    save_role_settings(repo, story.id, 'literary', role(max_output_tokens=9000), repo.get_story(story.id).revision)
    assert worker.run_readiness(run.id)['calls'] == 2
    worker.resume(run.id)
    assert (drive(worker, run.id).state, quotes(repo, scenes[1])) == ('completed', ['Кіт спав'])
    assert [context.settings.max_output_tokens for context in script.contexts] == [8000, 9000]


@pytest.mark.req('LITERARY-EDITOR')
def test_reasoning_that_spends_the_retry_stops_the_run_too(tmp_path):
    repo, story, scenes = story_of(tmp_path)
    worker, run = start(repo, story, scenes[1], script := Script(Gateway(CUT), Thinking(8000)))
    run = drive(worker, run.id)
    assert (run.state, run.error, len(script.contexts), worker.run_readiness(run.id)['calls']) == ('failed', REASONING_LIMIT, 2, 1)


@pytest.mark.req('LITERARY-EDITOR')
def test_a_cancel_during_an_answer_cut_by_reasoning_closes_the_run(tmp_path):
    repo, story, scenes = story_of(tmp_path)
    held = {}
    worker, run = start(repo, story, scenes[1], Script(Thinking(8000), during=lambda: held['cancel']()))
    held['cancel'] = lambda: worker.cancel(run.id)
    run = drive(worker, run.id)
    assert (run.state, run.error, run.checkpoint['results']) == ('cancelled', None, [])


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('provider, before, after', [
    ('openrouter', {'openrouter_reasoning_effort': 'high'}, {'openrouter_reasoning_effort': 'none'}),
    ('venice', {'venice_reasoning_effort': 'high'}, {'venice_disable_thinking': True})])
def test_reasoning_changed_in_the_queue_waits_for_a_new_consent(tmp_path, provider, before, after):
    def settings(reasoning):
        return role(provider=ProviderSettings(provider=provider, model='cloud-model', **reasoning))
    repo, story, scenes = story_of(tmp_path, settings(before))
    set_limit(repo, 'story:' + story.id, '10', 0)
    worker, run = start(repo, story, scenes[1], script := Script(Gateway(answer())))
    save_role_settings(repo, story.id, 'literary', settings(after), repo.get_story(story.id).revision)
    run = drive(worker, run.id)
    assert (run.state, run.error, script.contexts) == ('failed', MODEL_CHANGED, [])


@pytest.mark.req('LITERARY-EDITOR')
def test_a_pause_during_an_answer_cut_by_reasoning_shows_why_the_run_stopped(tmp_path):
    repo, story, scenes = story_of(tmp_path)
    held = {}
    worker, run = start(repo, story, scenes[1], script := Script(Thinking(8000), during=lambda: held['pause']()))
    held['pause'] = lambda: worker.pause(run.id)
    run = drive(worker, run.id)
    assert (run.state, run.error, len(script.contexts)) == ('failed', REASONING_LIMIT, 1)
