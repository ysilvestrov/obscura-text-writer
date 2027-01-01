"""MEMORY-ENTITIES-S08: the queue run `memory_entities` marks participants and locations of old memory records in groups."""
import json
import re

import pytest
from pydantic import ValidationError

from storygen.billing.models import BudgetError, money
from storygen.billing.service import set_limit
from storygen.characters.extract import SKIP_INPUT_LIMIT, SKIP_NO_ANSWER
from storygen.domain import RevisionConflict
from storygen.generation import entities_run
from storygen.generation.audit_cost import usd
from storygen.generation.entities_plan import ENTITIES_PLAN_CHANGED, ENTITIES_RUNNING, entities_plan
from storygen.generation.entities_context import ENTITIES_REFUSED
from storygen.generation.entities_run import SKIP_BOUND
from storygen.generation.worker import RunCoordinator
from storygen.providers.streaming import GenerationEvent
from storygen.run_models import RunRequest
from storygen.storage.memory_entities import SKIP_CONFLICT, SKIP_GONE, SKIP_IDS_GONE, entity_targets
from tests.characters.test_extract_plan import cloud_role, local_role
from tests.generation.test_audit_run import drive, remove_memory
from tests.generation.test_entities_plan import add_location, book, set_role
from tests.generation.test_extract_run import BAD, FILTERED, PROVIDER_DOWN, REFUSED, Crash
from tests.generation.test_memory_build import tariff
from tests.series.helpers import card, publish_cards

UNSENT = ('unsent', 'Ліміт бюджету вичерпано')  # the gateway reports a budget failure before sending the completion
AUTO = object()  # the default reply: every record gets what it asks for
PAIRS = local_role(max_input_chars=1500)  # four records fit as two groups of two


def auto_reply(context, people_only=False):
    """Participant c1 for a record that needs participants, location l1 for one that needs locations."""
    answers = []
    for name, label in re.findall(r'^(r\d+) \[([^\]]*)\]', context.user_text, re.M):
        needed = label.split('потрібно:')[-1] if 'потрібно:' in label else ''
        answers.append({'record': name, 'participants': ['c1'] if 'учасники' in needed else [],
                        'locations': ['l1'] if 'локації' in needed and not people_only else []})
    return json.dumps({'records': answers}, ensure_ascii=False)


class Marker:
    """One reply per call: AUTO, a text, PROVIDER_DOWN, FILTERED, REFUSED, or an exception to raise; `during[i]` runs
    inside call i before the reply."""

    def __init__(self, *replies, during=None):
        self.replies, self.during, self.contexts = list(replies), during or {}, []

    def stream(self, context, cancel):
        index = len(self.contexts)
        self.contexts.append(context)
        if index in self.during:
            self.during[index]()
        reply = self.replies[index] if index < len(self.replies) else AUTO
        if isinstance(reply, BaseException):
            raise reply
        if reply == PROVIDER_DOWN:
            yield GenerationEvent(type='error', message=reply[1], failure={'category': 'technical', 'message': reply[1]})
            return
        if reply == UNSENT:
            yield GenerationEvent(type='error', message=reply[1], failure={'category': 'budget', 'message': reply[1]})
            return
        if reply == FILTERED:
            yield GenerationEvent(type='delta', text='{')
            yield GenerationEvent(type='terminal', finish_reason='content_filter')
            return
        if reply == REFUSED:
            yield GenerationEvent(type='delta', text='Не можу допомогти з цим.')
            yield GenerationEvent(type='terminal', finish_reason='stop', refusal=True)
            return
        yield GenerationEvent(type='delta', text=auto_reply(context) if reply is AUTO else reply)
        yield GenerationEvent(type='terminal', finish_reason='stop')


def start(repo, story, gateway, request_id='mark', fingerprint=True):
    worker = RunCoordinator(repo, gateway_factory=lambda _: gateway)
    seen = entities_plan(repo, story.id)['plan_fingerprint'] if fingerprint else None
    run = worker.enqueue(RunRequest(story_id=story.id, mode='memory_entities', entities_plan_fingerprint=seen), request_id)
    return worker, run


def asked(gateway):
    return [json.loads(context.fragments['entity_claim_ids']) for context in gateway.contexts]


def summary(run):
    assert run.checkpoint['phase'] == 'done', run.checkpoint
    return run.checkpoint['summary']


def skipped_pairs(run):
    return [(item['claim_id'], item['reason']) for item in summary(run)['skipped']]


def targets(repo, story):
    return entity_targets(repo.context_view(story.id), repo.get_story(story.id)).records


def marks(repo, story):
    return {claim: (m.participant_ids, m.location_ids, m.source) for claim, m in repo.get_story(story.id).memory_entities.items()}


def journals(repo, story):
    """Everything the run must not touch: scene heads and revisions, the texts of the memory journals."""
    scenes = repo.list_scenes(story.id)
    return [(s.id, s.revision, s.heads, repo.read_text(s.heads['memory'])) for s in scenes]


@pytest.mark.req('MEMORY-ENTITIES')
def test_run_marks_groups_and_reports_summary(tmp_path):
    repo, story, scenes, _ = book(tmp_path, local_role())
    claims = {r.claim_id for r in targets(repo, story)}
    worker, run = start(repo, story, gateway := Marker())
    assert run.tasks == [] and run.checkpoint is None
    run = drive(worker, run.id)
    assert run.state == 'completed', run.error
    result = summary(run)
    assert (result['marked'], result['nothing_found'], result['skipped'], result['partial'], result['calls']) == (4, 0, [], False, 1)
    assert result['cost_usd'] == '0.0000' and len(gateway.contexts) == 1
    current = repo.get_story(story.id).memory_entities
    assert set(current) == claims and all(m.source == 'model' and m.participant_ids and m.location_ids for m in current.values())


@pytest.mark.req('MEMORY-ENTITIES')
def test_groups_are_asked_in_order_from_the_checkpoint(tmp_path):
    repo, story, _, _ = book(tmp_path, PAIRS)
    plan = entities_plan(repo, story.id)
    assert len(plan['groups']) == 2 and plan['calls_bound'] == 6
    worker, run = start(repo, story, gateway := Marker())
    run = drive(worker, run.id)
    assert run.state == 'completed', run.error
    assert asked(gateway) == plan['groups'] and (summary(run)['marked'], summary(run)['calls']) == (4, 2)
    assert 'c1: Оля' in gateway.contexts[0].user_text and 'Каталог локацій:' in gateway.contexts[1].user_text


@pytest.mark.req('MEMORY-ENTITIES')
def test_journals_and_claim_ids_are_untouched(tmp_path):  # І3
    repo, story, _, _ = book(tmp_path, PAIRS)
    before, claims = journals(repo, story), {r.claim_id for r in targets(repo, story)}
    worker, run = start(repo, story, Marker())
    assert drive(worker, run.id).state == 'completed'
    assert journals(repo, story) == before  # heads, scene revisions and journal texts, so claim IDs and evidence too
    assert set(repo.get_story(story.id).memory_entities) == claims


@pytest.mark.req('MEMORY-ENTITIES')
def test_author_mark_survives_the_run(tmp_path):  # І4, Review Focus 3
    repo, story, _, _ = book(tmp_path, local_role())
    first = targets(repo, story)[0].claim_id

    def author_edits():  # the author marks a record while the model call is out: the revision moves
        repo.update_memory_entities(story.id, first, ['c-petro'], [], repo.get_story(story.id).revision)
    worker, run = start(repo, story, Marker(during={0: author_edits}))
    run = drive(worker, run.id)
    assert run.state == 'completed', run.error
    assert marks(repo, story)[first] == (['c-petro'], [], 'author')
    assert summary(run)['marked'] == 3 and skipped_pairs(run) == []


@pytest.mark.req('MEMORY-ENTITIES')
def test_rerun_with_empty_answers_keeps_model_marks(tmp_path):  # Review Focus 1, Р18
    repo, story, _, _ = book(tmp_path, local_role())
    r1 = targets(repo, story)[0].claim_id
    only_first = json.dumps({'records': [{'record': 'r1', 'participants': ['c1'], 'locations': []}]})
    worker, run = start(repo, story, Marker(only_first))
    first = drive(worker, run.id)
    assert (summary(first)['marked'], summary(first)['nothing_found']) == (1, 3)
    after_first = marks(repo, story)
    assert after_first == {r1: (['c-ola'], [], 'model')}
    worker, run = start(repo, story, Marker('{"records": []}'), request_id='again')  # every record is still a target
    second = drive(worker, run.id)
    assert second.state == 'completed', second.error
    assert marks(repo, story) == after_first
    assert (summary(second)['marked'], summary(second)['nothing_found']) == (0, 3) and summary(second)['skipped'] == []


@pytest.mark.req('MEMORY-ENTITIES')
def test_retry_then_split_then_skip(tmp_path):
    repo, story, _, _ = book(tmp_path, PAIRS)
    (x, y), (z, w) = entities_plan(repo, story.id)['groups']
    worker, run = start(repo, story, gateway := Marker(BAD, '', BAD, BAD))
    run = drive(worker, run.id)
    assert run.state == 'completed', run.error
    assert asked(gateway) == [[x, y], [x, y], [x], [x], [y], [z, w]]
    assert skipped_pairs(run) == [(x, SKIP_NO_ANSWER)]
    assert (summary(run)['marked'], summary(run)['calls'], summary(run)['partial']) == (3, 6, False)
    assert x not in marks(repo, story) and {y, z, w} <= set(marks(repo, story))


@pytest.mark.req('MEMORY-ENTITIES')
def test_calls_never_exceed_the_bound_and_exhaustion_is_partial(tmp_path):  # І5
    repo, story, _, _ = book(tmp_path, PAIRS)
    (x, y), (z, w) = entities_plan(repo, story.id)['groups']
    bound = entities_plan(repo, story.id)['calls_bound']
    worker, run = start(repo, story, gateway := Marker(*[BAD] * 10))
    run = drive(worker, run.id)
    assert run.state == 'completed', run.error
    assert asked(gateway) == [[x, y], [x, y], [x], [x], [y], [y]]
    assert len(gateway.contexts) <= summary(run)['calls'] <= bound == 6
    assert skipped_pairs(run) == [(x, SKIP_NO_ANSWER), (y, SKIP_NO_ANSWER), (z, SKIP_BOUND), (w, SKIP_BOUND)]
    assert summary(run)['partial'] is True and summary(run)['marked'] == 0 and marks(repo, story) == {}


@pytest.mark.req('MEMORY-ENTITIES')
def test_provider_errors_resume_within_the_bound(tmp_path):  # І5 after a resume
    repo, story, _, _ = book(tmp_path, local_role())  # one group: calls bound 4
    claims = [r.claim_id for r in targets(repo, story)]
    worker, run = start(repo, story, gateway := Marker(PROVIDER_DOWN))
    gateway.replies = [PROVIDER_DOWN] * 8
    for _ in range(4):
        run = drive(worker, run.id)
        assert (run.state, run.error) == ('failed', 'Провайдер недоступний')
        assert run.checkpoint['pending'] == [claims] and run.checkpoint['skipped'] == []  # not a retry: nothing is skipped
        worker.resume(run.id)
    run = drive(worker, run.id)  # the fifth resume finds the bound spent and makes no call
    assert len(gateway.contexts) == 4 == entities_plan(repo, story.id)['calls_bound']
    assert run.state == 'completed' and summary(run)['partial'] is True and summary(run)['calls'] == 4
    assert skipped_pairs(run) == [(claim, SKIP_BOUND) for claim in claims]


@pytest.mark.req('MEMORY-ENTITIES')
def test_interrupted_call_counts_and_resume_stays_within_the_bound(tmp_path):
    repo, story, _, _ = book(tmp_path, PAIRS)
    first, second = entities_plan(repo, story.id)['groups']
    worker, run = start(repo, story, gateway := Marker(AUTO, Crash(), AUTO))
    with pytest.raises(Crash):
        drive(worker, run.id)
    assert worker.get_run(run.id).checkpoint['calls'] == 2  # reserved before the call was sent
    worker.recover_interrupted()
    assert worker.get_run(run.id).state == 'interrupted'
    worker.resume(run.id)  # no explicit repeat decision: the group is asked again within the bound
    run = drive(worker, run.id)
    assert run.state == 'completed', run.error
    assert asked(gateway) == [first, second, second]
    assert (summary(run)['calls'], summary(run)['marked']) == (3, 4)


@pytest.mark.req('MEMORY-ENTITIES')
def test_record_gone_mid_run_is_skipped_rest_applied(tmp_path):  # Review Focus 2
    repo, story, scenes, _ = book(tmp_path, local_role())
    gone = next(r.claim_id for r in targets(repo, story) if r.scene_number == 4)
    worker, run = start(repo, story, Marker(during={0: lambda: remove_memory(repo, scenes[3])}))  # the memory is rebuilt away
    run = drive(worker, run.id)
    assert run.state == 'completed', run.error
    assert skipped_pairs(run) == [(gone, SKIP_GONE)] and summary(run)['marked'] == 3
    assert gone not in marks(repo, story) and len(marks(repo, story)) == 3


@pytest.mark.req('MEMORY-ENTITIES')
def test_deleted_card_mid_run_drops_the_id(tmp_path):
    repo, story, _, _ = book(tmp_path, local_role())
    r1 = targets(repo, story)[0].claim_id
    reply = json.dumps({'records': [{'record': 'r1', 'participants': ['c2'], 'locations': []}]})

    def card_deleted():
        publish_cards(repo, repo.get_story(story.id), [card('c-ola', 'Оля')])  # c-petro is gone
    worker, run = start(repo, story, Marker(reply, during={0: card_deleted}))
    run = drive(worker, run.id)
    assert run.state == 'completed', run.error
    assert skipped_pairs(run) == [(r1, SKIP_IDS_GONE)] and summary(run)['marked'] == 0
    assert marks(repo, story) == {}


class Conflicting:
    """`apply_entity_marks` that raises first: `RevisionConflict` or `ValueError`, then (or never) the real one."""

    def __init__(self, repo, errors, then_real=True):
        self.real, self.errors, self.then_real, self.calls = repo.apply_entity_marks, list(errors), then_real, []

    def __call__(self, story_id, batch, expected_revision):
        self.calls.append((dict(batch), expected_revision))
        if self.errors:
            raise self.errors.pop(0)
        if not self.then_real:
            raise AssertionError('no further call is expected')
        return self.real(story_id, batch, expected_revision)


@pytest.mark.req('MEMORY-ENTITIES')
def test_revision_conflict_is_reread_once_then_skipped(tmp_path, monkeypatch):  # Review Focus 3
    repo, story, _, _ = book(tmp_path / 'once', local_role())
    fake = Conflicting(repo, [RevisionConflict('конфлікт')])
    monkeypatch.setattr(repo, 'apply_entity_marks', fake)
    worker, run = start(repo, story, gateway := Marker())
    run = drive(worker, run.id)
    assert run.state == 'completed' and len(fake.calls) == 2 and len(gateway.contexts) == 1  # no extra model call
    assert (summary(run)['marked'], summary(run)['skipped']) == (4, [])
    repo, story, _, _ = book(tmp_path / 'twice', local_role())
    fake = Conflicting(repo, [RevisionConflict('конфлікт')] * 2, then_real=False)
    monkeypatch.setattr(repo, 'apply_entity_marks', fake)
    worker, run = start(repo, story, gateway := Marker())
    run = drive(worker, run.id)
    claims = [r.claim_id for r in targets(repo, story)]
    assert run.state == 'completed' and len(fake.calls) == 2 and len(gateway.contexts) == 1
    assert skipped_pairs(run) == [(claim, SKIP_CONFLICT) for claim in sorted(claims, key=list(fake.calls[0][0]).index)]
    assert summary(run)['marked'] == 0 and marks(repo, story) == {}


@pytest.mark.req('MEMORY-ENTITIES')
def test_a_rejected_batch_is_skipped_with_the_error_text(tmp_path, monkeypatch):  # Р19
    repo, story, _, _ = book(tmp_path, local_role())
    fake = Conflicting(repo, [ValueError('Невідома картка')], then_real=False)
    monkeypatch.setattr(repo, 'apply_entity_marks', fake)
    worker, run = start(repo, story, Marker())
    run = drive(worker, run.id)
    assert run.state == 'completed' and len(fake.calls) == 1
    assert {reason for _, reason in skipped_pairs(run)} == {'Невідома картка'} and len(skipped_pairs(run)) == 4
    assert summary(run)['marked'] == 0


@pytest.mark.req('MEMORY-ENTITIES')
def test_stale_fingerprint_is_refused_on_enqueue_and_start(tmp_path):
    repo, story, _, _ = book(tmp_path / 'enqueue', local_role())
    old = entities_plan(repo, story.id)['plan_fingerprint']
    add_location(repo, story.id, 'Порт')  # the plan the author saw is gone
    worker = RunCoordinator(repo, gateway_factory=lambda _: Marker())
    with pytest.raises(RevisionConflict, match=ENTITIES_PLAN_CHANGED):
        worker.enqueue(RunRequest(story_id=story.id, mode='memory_entities', entities_plan_fingerprint=old), 'r1')
    assert repo.list_runs(story.id) == []
    repo, story, _, _ = book(tmp_path / 'start', local_role())
    worker, queued = start(repo, story, gateway := Marker())
    add_location(repo, story.id, 'Порт')  # the queued run was priced on the old plan: it fails before any call
    run = drive(worker, queued.id)
    assert (run.state, run.error) == ('failed', ENTITIES_PLAN_CHANGED) and gateway.contexts == []
    assert run.checkpoint is None and marks(repo, story) == {}


@pytest.mark.req('MEMORY-ENTITIES')
def test_one_active_run_per_book(tmp_path):
    repo, story, _, _ = book(tmp_path, local_role())
    worker, first = start(repo, story, Marker())
    with pytest.raises(RevisionConflict, match=ENTITIES_RUNNING):
        worker.enqueue(RunRequest(story_id=story.id, mode='memory_entities'), 'r2')
    worker.pause(first.id)
    assert worker.get_run(first.id).state == 'paused'
    other = worker.enqueue(RunRequest(story_id=story.id, mode='memory_entities'), 'r3')  # a paused run does not block
    assert other.state == 'queued'
    with pytest.raises(RevisionConflict, match=ENTITIES_RUNNING):
        worker.resume(first.id)


@pytest.mark.req('MEMORY-ENTITIES')
def test_cancel_keeps_applied_groups_and_publishes_partial(tmp_path):
    repo, story, _, _ = book(tmp_path, PAIRS)
    holder = {}
    first, second = entities_plan(repo, story.id)['groups']
    worker, run = start(repo, story, gateway := Marker(during={1: lambda: holder['worker'].cancel(holder['run'])}))
    holder.update(worker=worker, run=run.id)
    run = drive(worker, run.id)
    assert run.state == 'cancelled'
    assert (summary(run)['marked'], summary(run)['calls'], summary(run)['partial']) == (2, 2, True)
    assert set(marks(repo, story)) == set(first) and summary(run)['skipped'] == []  # the group in flight was not applied
    with pytest.raises(ValueError, match='завершено'):
        worker.resume(run.id)  # a published summary ends the run


@pytest.mark.req('MEMORY-ENTITIES')
def test_cancel_of_a_paused_run_publishes_partial(tmp_path):
    repo, story, _, _ = book(tmp_path, PAIRS)
    holder = {}
    worker, run = start(repo, story, Marker(during={0: lambda: holder['worker'].pause(holder['run'])}))
    holder.update(worker=worker, run=run.id)
    run = drive(worker, run.id)
    assert run.state == 'paused' and run.checkpoint['phase'] == 'marking' and len(run.checkpoint['pending']) == 1
    assert worker.run_readiness(run.id)['calls'] == 5  # what is left of the bound, not a fresh one
    run = worker.cancel(run.id)
    assert run.state == 'cancelled' and (summary(run)['marked'], summary(run)['partial']) == (2, True)
    assert len(marks(repo, story)) == 2


@pytest.mark.req('MEMORY-ENTITIES')
@pytest.mark.parametrize('unanswered', [False, True], ids=['all_marked', 'records_still_targets'])
def test_run_paused_after_its_last_group_resumes_to_its_summary(tmp_path, unanswered):
    """Nothing is left to ask: the resume needs no call, whatever a fresh plan would say."""
    repo, story, _, _ = book(tmp_path, local_role())
    holder = {}
    reply = json.dumps({'records': []}) if unanswered else AUTO
    worker, run = start(repo, story, gateway := Marker(reply, during={
        0: lambda: holder['worker'].pause(holder['run'])}))
    holder.update(worker=worker, run=run.id)
    run = drive(worker, run.id)
    assert (run.state, run.checkpoint['phase'], run.checkpoint['pending']) == ('paused', 'marking', [])
    assert bool(entities_plan(repo, story.id)['groups']) is unanswered
    seen = worker.run_readiness(run.id)
    assert (seen['ready'], seen['reason'], seen['calls']) == (True, None, 0)
    assert seen['cost'] == {'per_call_usd': None, 'total_usd': usd(0), 'typical_usd': None, 'reason': None}
    worker.resume(run.id)
    run = drive(worker, run.id)
    assert run.state == 'completed' and len(gateway.contexts) == 1 and summary(run)['partial'] is False


@pytest.mark.req('MEMORY-ENTITIES')
def test_run_with_a_spent_bound_resumes_without_a_budget(tmp_path):
    repo, story, _, _ = book(tmp_path, local_role())
    worker, run = start(repo, story, gateway := Marker(PROVIDER_DOWN))
    run = drive(worker, run.id)
    assert run.state == 'failed'
    run.checkpoint['calls'] = run.checkpoint['calls_bound']
    worker._save(run)
    set_role(repo, story, cloud_role())  # a cloud role without a budget limit: a fresh plan is not ready
    assert entities_plan(repo, story.id)['ready'] is False
    seen = worker.run_readiness(run.id)
    assert (seen['ready'], seen['reason'], seen['calls']) == (True, None, 0)
    worker.resume(run.id)
    run = drive(worker, run.id)
    assert run.state == 'completed' and summary(run)['partial'] is True and len(gateway.contexts) == 1


@pytest.mark.req('MEMORY-ENTITIES')
def test_failed_run_resumes_and_done_run_refuses_resume(tmp_path):
    repo, story, _, _ = book(tmp_path, local_role())
    worker, run = start(repo, story, gateway := Marker(BudgetError('Ліміт бюджету вичерпано'), PROVIDER_DOWN))
    run = drive(worker, run.id)
    assert (run.state, run.error) == ('failed', 'Ліміт бюджету вичерпано')
    assert run.checkpoint['phase'] == 'marking' and run.checkpoint['calls'] == 0  # refused before sending: given back
    worker.resume(run.id)
    run = drive(worker, run.id)
    assert (run.state, run.error) == ('failed', 'Провайдер недоступний') and run.checkpoint['calls'] == 1
    worker.resume(run.id)
    run = drive(worker, run.id)
    assert run.state == 'completed' and (summary(run)['marked'], summary(run)['calls']) == (4, 2)
    with pytest.raises(ValueError):
        worker.resume(run.id)  # a completed run is not resumable


@pytest.mark.req('MEMORY-ENTITIES')
def test_cancel_of_a_failed_run_publishes_the_summary(tmp_path):
    repo, story, _, _ = book(tmp_path, local_role())
    worker, run = start(repo, story, Marker(PROVIDER_DOWN))
    run = drive(worker, run.id)
    assert run.state == 'failed'
    run = worker.cancel(run.id)
    assert run.state == 'cancelled' and (summary(run)['marked'], summary(run)['partial'], summary(run)['calls']) == (0, True, 1)


@pytest.mark.req('MEMORY-ENTITIES')
@pytest.mark.parametrize('reply', [FILTERED, REFUSED], ids=['content_filter', 'terminal_refusal'])
def test_a_refusal_fails_the_run_resumable(tmp_path, reply):
    repo, story, _, _ = book(tmp_path, local_role())
    claims = [r.claim_id for r in targets(repo, story)]
    worker, run = start(repo, story, Marker(reply))
    run = drive(worker, run.id)
    assert (run.state, run.error) == ('failed', ENTITIES_REFUSED)
    assert run.checkpoint['phase'] == 'marking' and run.checkpoint['calls'] == 1 and run.checkpoint['pending'] == [claims]
    assert run.checkpoint['skipped'] == [] and marks(repo, story) == {}


@pytest.mark.req('MEMORY-ENTITIES')
def test_fenced_answer_is_applied_and_protocol_error_is_retried(tmp_path):
    repo, story, _, _ = book(tmp_path, local_role())
    worker, run = start(repo, story, gateway := Marker('{"records": 5}', '```json\n{"records": [{"record": "r1", "locations": ["l1"]}]}\n```'))
    run = drive(worker, run.id)
    assert run.state == 'completed', run.error
    assert len(gateway.contexts) == 2 and summary(run)['marked'] == 1 and summary(run)['nothing_found'] == 3
    attempts = repo.list_attempts(story.id, run.id)
    assert [a.state for a in attempts] == ['failed', 'completed']
    assert attempts[0].context['entities_failure']['category'] == 'protocol' and 'entities_response' in attempts[1].context


@pytest.mark.req('MEMORY-ENTITIES')
def test_unfit_group_splits_then_skips_without_a_call(tmp_path, monkeypatch):
    repo, story, _, _ = book(tmp_path, local_role())  # one group of four, calls bound 4
    victim = targets(repo, story)[1].claim_id
    real = entities_run.build_entities_context

    def narrow(repo_, story_id, settings, catalogue, group, memory_ids):  # only the run loop is narrowed; the plan keeps its own
        if len(group) > 1 or group[0].claim_id == victim:
            return SKIP_INPUT_LIMIT
        return real(repo_, story_id, settings, catalogue, group, memory_ids)
    worker, run = start(repo, story, gateway := Marker())
    monkeypatch.setattr(entities_run, 'build_entities_context', narrow)
    run = drive(worker, run.id)
    assert run.state == 'completed', run.error
    assert len(gateway.contexts) == 3 and all(len(group) == 1 for group in asked(gateway)) and [victim] not in asked(gateway)
    assert skipped_pairs(run) == [(victim, SKIP_INPUT_LIMIT)] and (summary(run)['marked'], summary(run)['calls']) == (3, 3)


@pytest.mark.req('MEMORY-ENTITIES')
def test_cloud_run_counts_its_cost_at_the_per_call_bound(tmp_path):
    repo, story, _, _ = book(tmp_path, cloud_role())
    tariff(repo)
    set_limit(repo, 'story:' + story.id, '10', 0)
    per_call = entities_plan(repo, story.id)['cost']['per_call_usd']
    worker, run = start(repo, story, Marker())
    run = drive(worker, run.id)
    assert run.state == 'completed', run.error
    assert per_call is not None and summary(run)['calls'] == 1
    assert summary(run)['cost_usd'] == usd(money(per_call)) != '0.0000'  # no settled record: the per-call upper bound counts


@pytest.mark.req('MEMORY-ENTITIES')
@pytest.mark.parametrize('mode', ['chat', 'obscura', 'author'])
def test_allowed_in_every_writing_mode(tmp_path, mode):
    repo, story, _, _ = book(tmp_path, local_role())
    repo.update_writing_mode(story.id, mode, repo.get_story(story.id).revision)
    worker, run = start(repo, repo.get_story(story.id), Marker())
    run = drive(worker, run.id)
    assert run.state == 'completed', run.error
    assert summary(run)['marked'] == 4


@pytest.mark.req('MEMORY-ENTITIES')
def test_run_request_validation():
    assert RunRequest(story_id='s', mode='memory_entities', entities_plan_fingerprint='a' * 64).scene_id is None
    with pytest.raises(ValidationError, match='усьому твору'):
        RunRequest(story_id='s', mode='memory_entities', scene_id='x')
    with pytest.raises(ValidationError, match='лише для розмітки сутностей'):
        RunRequest(story_id='s', mode='stage', stage='memory', scene_id='x', entities_plan_fingerprint='a' * 64)
    with pytest.raises(ValidationError):
        RunRequest(story_id='s', mode='memory_entities', entities_plan_fingerprint='short')


@pytest.mark.req('MEMORY-ENTITIES')
def test_run_label_exists_in_both_languages():
    from pathlib import Path
    root = Path(__file__).resolve().parents[2] / 'src/storygen/web/static'
    catalogs = json.loads((root / 'i18n.json').read_text(encoding='utf-8'))
    assert catalogs['uk']['run_progress.stage_memory_entities'] == 'розмітка сутностей пам’яті'
    assert catalogs['en']['run_progress.stage_memory_entities'] == 'memory entity marking'
    assert "'memory_entities'" in (root / 'run-progress.js').read_text(encoding='utf-8').split('const STAGES=')[1].split('\n')[0]


@pytest.mark.req('MEMORY-ENTITIES')
def test_author_edit_during_the_apply_is_a_real_conflict_reread_once(tmp_path, monkeypatch):  # Review Focus 3
    repo, story, _, _ = book(tmp_path, local_role())
    first = targets(repo, story)[0].claim_id
    real, revisions = repo.apply_entity_marks, []

    def author_edits_then_apply(story_id, batch, expected_revision):
        revisions.append(expected_revision)
        if len(revisions) == 1:  # the author saves a mark after the batch was prepared: the revision is now stale
            repo.update_memory_entities(story.id, first, ['c-petro'], [], repo.get_story(story.id).revision)
        return real(story_id, batch, expected_revision)
    monkeypatch.setattr(repo, 'apply_entity_marks', author_edits_then_apply)
    worker, run = start(repo, story, gateway := Marker())
    run = drive(worker, run.id)
    assert run.state == 'completed', run.error
    assert len(revisions) == 2 and revisions[1] > revisions[0] and len(gateway.contexts) == 1  # re-read once, no new call
    assert marks(repo, story)[first] == (['c-petro'], [], 'author')
    assert (summary(run)['marked'], skipped_pairs(run)) == (3, []) and len(marks(repo, story)) == 4


@pytest.mark.req('MEMORY-ENTITIES')
def test_unsent_attempt_category_gives_the_call_back_and_fails_resumable(tmp_path):
    repo, story, _, _ = book(tmp_path, local_role())
    claims = [r.claim_id for r in targets(repo, story)]
    worker, run = start(repo, story, gateway := Marker(UNSENT, UNSENT, UNSENT))
    for _ in range(3):  # never spends the bound, however often it is resumed
        run = drive(worker, run.id)
        assert (run.state, run.error) == ('failed', 'Ліміт бюджету вичерпано')
        assert run.checkpoint['calls'] == 0 and run.checkpoint['pending'] == [claims] and run.checkpoint['skipped'] == []
        worker.resume(run.id)
    gateway.replies = [AUTO]
    gateway.contexts.clear()
    run = drive(worker, run.id)
    assert run.state == 'completed' and (summary(run)['calls'], summary(run)['marked']) == (1, 4)
