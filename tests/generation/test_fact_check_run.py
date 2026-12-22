"""FACT-CHECK-S06/S07: the queue run `fact_check` — what it asks, saves, reuses and survives (neutral texts)."""
import json
import re

import pytest

from storygen.billing.models import BudgetError
from storygen.billing.service import set_limit
from storygen.domain import RevisionConflict, now
from storygen.factcheck.prompts import prompt_id
from storygen.generation import fact_check_context as fcc
from storygen.generation import fact_check_input as fci
from storygen.generation import fact_check_plan as fp
from storygen.generation import fact_check_run as fr
from storygen.generation import stages
from storygen.generation.fact_check_plan import fact_check_plan
from storygen.generation.fact_check_view import scene_state
from storygen.generation.worker import RunCoordinator
from storygen.providers.policy import ModelPolicyBlocked
from storygen.providers.streaming import GenerationEvent
from storygen.run_models import RunRequest
from storygen.storage import fact_check as rows
from tests.generation.test_audit_run import drive
from tests.generation.test_extract_run import BAD, FILTERED, PROVIDER_DOWN, REFUSED, Crash
from tests.generation.test_fact_check_plan import book, cloud_book, role, set_roles
from tests.generation.test_facts_run import CUT, RUNAWAY, UNSENT, untouched
from tests.storage.test_memory_facts_store import layer, set_prose, world

TAGS, CANON, ARBITER, JUDGE = fcc.FACT_CHECK_STAGES
AUTO = object()
FULL = [TAGS, CANON, ARBITER, JUDGE, ARBITER, JUDGE]  # three scenes: the first has nothing before it
REJECTED = ('rejected', 'HTTP 400: reasoning is mandatory for this model')  # the provider refuses the request itself


def labels(user, entities=('Том',)):
    return json.dumps({'labels': [{'id': id, 'entities': list(entities), 'category': 'other'} for id in re.findall(r'^(v_\w+):', user, re.M)]})


def pairs(*items):
    return json.dumps({'pairs': [{'scene_fact': s, 'book_fact': b, 'explanation': 'чому', 'confidence': c} for s, b, c in items]})


def decisions(*items):
    return json.dumps({'decisions': [{'n': n, 'decision': d, 'reason': 'бо'} for n, d in items]})


def auto(context):
    if context.stage == TAGS:
        return labels(context.user_text)
    if context.stage == CANON:
        return json.dumps({'groups': []})
    if context.stage == ARBITER:
        return pairs(('S1', 'B1', 60))
    return decisions(*((int(n), 'keep') for n in re.findall(r'^(\d+)\. ', context.user_text, re.M)))


class Checker:
    """Answers by stage: `stage=[replies]` in turn, then `auto`; `during[i]` runs inside call i before the reply."""

    def __init__(self, during=None, **replies):
        self.replies, self.during, self.contexts = {k: list(v) for k, v in replies.items()}, during or {}, []

    def stream(self, context, cancel):
        index = len(self.contexts)
        self.contexts.append(context)
        if index in self.during:
            self.during[index]()
        queue = self.replies.get(context.stage)
        reply = queue.pop(0) if queue else AUTO
        if isinstance(reply, BaseException):
            raise reply
        if reply == REJECTED:
            yield GenerationEvent(type='error', message=reply[1],
                                  failure={'category': 'provider_error', 'http_status': 400, 'message': reply[1]})
            return
        if reply in (PROVIDER_DOWN, UNSENT):
            category = 'budget' if reply == UNSENT else 'technical'
            yield GenerationEvent(type='error', message=reply[1], failure={'category': category, 'message': reply[1]})
            return
        if reply == RUNAWAY:
            yield GenerationEvent(type='delta', text='{')
            yield GenerationEvent(type='error', message=reply[1], failure={'category': 'degenerate_output'})
            return
        if reply in (FILTERED, CUT):
            yield GenerationEvent(type='delta', text='{')
            yield GenerationEvent(type='terminal', finish_reason='content_filter' if reply == FILTERED else 'length')
            return
        if reply == REFUSED:
            yield GenerationEvent(type='delta', text='Не можу допомогти з цим.')
            yield GenerationEvent(type='terminal', finish_reason='stop', refusal=True)
            return
        yield GenerationEvent(type='delta', text=auto(context) if reply is AUTO else reply)
        yield GenerationEvent(type='terminal', finish_reason='stop')


class Always:
    def __init__(self, reply):
        self.reply, self.contexts = reply, []

    def stream(self, context, cancel):
        self.contexts.append(context)
        yield GenerationEvent(type='delta', text=self.reply)
        yield GenerationEvent(type='terminal', finish_reason='stop')


def start(repo, story, gateway, request_id='check', scene_id=None, again=False):
    worker = RunCoordinator(repo, gateway_factory=lambda _: gateway)
    seen = fact_check_plan(repo, story, scene_id, again)['plan_fingerprint']
    run = worker.enqueue(RunRequest(story_id=story, mode='fact_check', scene_id=scene_id, fact_check_again=again,
                                    fact_check_plan_fingerprint=seen), request_id)
    return worker, run


def check(repo, story, gateway=None, **kwargs):
    gateway = gateway or Checker()
    worker, run = start(repo, story, gateway, kwargs.pop('request_id', 'check'), **kwargs)
    return drive(worker, run.id), gateway


def asked(gateway):
    return [context.stage for context in gateway.contexts]


def summary(run):
    assert run.checkpoint['phase'] == 'done', (run.error, run.checkpoint)
    return run.checkpoint['summary']


def coverage(repo, story, scene):
    return rows.load_coverage(repo, story, scene)[scene]


def outcome(repo, story, scene):
    found = coverage(repo, story, scene)
    return found.state, found.reasons


def shown(repo, story, scene):
    return scene_state(repo, repo.context_view(story), scene)


@pytest.mark.req('FACT-CHECK')
def test_full_run_tags_merges_finds_judges_and_saves(tmp_path):
    repo, story, scenes = book(tmp_path)
    run, gateway = check(repo, story)
    assert run.state == 'completed' and run.tasks == [] and asked(gateway) == FULL
    assert summary(run) == {'scenes': 3, 'findings': 2, 'partial_scenes': 0, 'skipped': [], 'partial': False, 'calls': 6, 'cost_usd': '0.0000'}
    assert {id: c.state for id, c in rows.load_coverage(repo, story).items()} == dict.fromkeys(scenes, 'complete')
    row, = shown(repo, story, scenes[1])['findings']
    assert (row['own']['text'], row['book']['text'], row['source'], row['confidence'], row['explanation'], row['judge']) == (
        'Факт 1', 'Факт 0', scenes[0], 60, 'чому', {'decision': 'keep', 'reason': 'бо'})
    saved = coverage(repo, story, scenes[1])
    assert saved.run_id == run.id and saved.prompts[ARBITER] == prompt_id(ARBITER, 'uk') and saved.models[JUDGE] == 'memory'
    attempt = repo.get_attempt(rows.load_findings(repo, story, saved.finding_keys)[saved.finding_keys[0]].attempt_id)
    assert (attempt.stage, attempt.scene_id) == (ARBITER, scenes[1])
    assert 'сцена 1' in gateway.contexts[2].user_text and rows.load_canon(repo, story).map == {'Том': 'Том'}


@pytest.mark.req('FACT-CHECK')
def test_no_candidates_is_complete_without_calls(tmp_path):
    repo, story, scenes = book(tmp_path, facts=False)
    run, gateway = check(repo, story)
    assert asked(gateway) == [] and [outcome(repo, story, s) for s in scenes] == [('complete', [])] * 3
    assert summary(run)['calls'] == 0


@pytest.mark.req('FACT-CHECK')
def test_scene_without_memory_is_partial_without_calls(tmp_path):
    from tests.generation.test_fact_check_plan import change_memory
    repo, story, scenes = book(tmp_path)
    change_memory(repo, story, scenes)
    run, gateway = check(repo, story)
    assert outcome(repo, story, scenes[2]) == ('partial', ['no_memory'])
    assert asked(gateway) == FULL[:4] and summary(run)['partial_scenes'] == 1


@pytest.mark.req('FACT-CHECK')
def test_judge_gets_only_below_threshold_and_never_sees_confidence(tmp_path):
    repo, story, scenes = book(tmp_path)
    gateway = Checker(fact_arbiter=[pairs(('S1', 'B1', 80)), pairs(('S1', 'B1', 79), ('S1', 'B2', 97))])
    check(repo, story, gateway)
    assert asked(gateway) == [TAGS, CANON, ARBITER, ARBITER, JUDGE]
    text = gateway.contexts[-1].user_text
    assert 'Факт 0' in text and 'Факт 1' not in text and '79' not in text
    assert [(r['confidence'], r['pending']) for r in shown(repo, story, scenes[2])['findings']] == [(79, False), (97, False)]


@pytest.mark.req('FACT-CHECK')
def test_duplicate_pair_keeps_the_highest_confidence(tmp_path):
    repo, story, scenes = book(tmp_path, 2)
    check(repo, story, Checker(fact_arbiter=[pairs(('S1', 'B1', 85), ('S1', 'B1', 95), ('S1', 'B9', 99))]))
    assert [r['confidence'] for r in shown(repo, story, scenes[1])['findings']] == [95]


@pytest.mark.req('FACT-CHECK')
def test_tag_batch_retried_then_halved(tmp_path):
    repo, story, _ = book(tmp_path)
    run, gateway = check(repo, story, Checker(fact_tags=[BAD, CUT]))
    sizes = [len(re.findall(r'^v_', c.user_text, re.M)) for c in gateway.contexts if c.stage == TAGS]
    assert sizes == [3, 3, 1, 2] and run.state == 'completed' and summary(run)['partial_scenes'] == 0


@pytest.mark.req('FACT-CHECK')
def test_single_bad_record_stays_untagged_and_scenes_partial(tmp_path):
    repo, story, scenes = book(tmp_path)
    run, gateway = check(repo, story, Checker(fact_tags=[BAD, BAD, BAD, BAD]))  # the batch, then its first half of one record
    assert [outcome(repo, story, s)[1] for s in scenes] == [['untagged']] * 3 and summary(run)['partial_scenes'] == 3
    assert asked(gateway).count(TAGS) == 5


@pytest.mark.req('FACT-CHECK')
def test_tag_bound_leaves_records_untagged_and_scene_partial(tmp_path):
    repo, story, scenes = book(tmp_path)
    run, gateway = check(repo, story, Checker(fact_tags=[BAD] * 9))
    assert asked(gateway) == [TAGS] * 6 and run.state == 'completed'
    assert [outcome(repo, story, s) for s in scenes] == [('partial', ['untagged'])] * 3


@pytest.mark.req('FACT-CHECK')
def test_canon_failure_uses_previous_then_names_alone(tmp_path):
    repo, story, scenes = book(tmp_path)
    run, gateway = check(repo, story, Checker(fact_canon=[BAD, json.dumps({'groups': [{'canonical': 'Х', 'names': ['Ніхто']}]})]))
    assert asked(gateway).count(CANON) == 2 and rows.load_canon(repo, story) is None
    assert [outcome(repo, story, s) for s in scenes] == [('partial', ['names_not_merged'])] * 3
    merged = json.dumps({'groups': [{'canonical': 'Томас', 'names': ['Том']}]})
    check(repo, story, Checker(fact_canon=[merged]), request_id='r2')
    assert outcome(repo, story, scenes[1])[0] == 'complete'
    layer(repo, repo.get_scene(scenes[2]), rows=[('Новий', 'Том — брат Анни.')])
    run, gateway = check(repo, story, Checker(fact_tags=[AUTO], fact_canon=[BAD, BAD]), request_id='r3')
    assert CANON not in asked(gateway)  # the names are the same
    rows.save_canon(repo, story, rows.load_canon(repo, story).model_copy(update={'names_sha': '0' * 64}))
    run, gateway = check(repo, story, Checker(fact_canon=[BAD, BAD]), request_id='r4', again=True)
    assert outcome(repo, story, scenes[1]) == ('partial', ['names_not_merged'])
    assert any('Томас' in c.user_text for c in gateway.contexts if c.stage == ARBITER)


@pytest.mark.req('FACT-CHECK')
def test_canon_not_called_when_names_same(tmp_path):
    repo, story, _ = book(tmp_path)
    check(repo, story)
    _, gateway = check(repo, story, request_id='r2', again=True)
    assert asked(gateway) == [ARBITER, ARBITER]  # the judge's decisions still hold


def trash(repo, scene):  # the app refuses it while a run is active; a restored copy or a stopped run can still meet it
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        repo._save_scene(db, repo.get_scene(scene).model_copy(update={'trashed_at': now()}))


def limited(repo, story, scenes, limit):
    set_roles(repo, story, memory=role(max_input_chars=limit))


@pytest.mark.req('FACT-CHECK')
def test_arbiter_split_by_role_limit_and_single_fact_too_large(tmp_path):
    repo, story, scenes = book(tmp_path, 5)
    _, first = check(repo, story)
    big = [c for c in first.contexts if c.stage == ARBITER][-1]
    size = len(big.system_text) + len(big.user_text)
    limited(repo, story, scenes, size - 1)
    run, gateway = check(repo, story, request_id='r2', scene_id=scenes[4], again=True)
    sent = [c.user_text for c in gateway.contexts if c.stage == ARBITER]
    assert len(sent) == 2 and sorted(n for t in sent for n in re.findall(r'\] (Факт \d)', t)) == ['Факт 0', 'Факт 1', 'Факт 2', 'Факт 3']
    assert outcome(repo, story, scenes[4]) == ('complete', [])
    limited(repo, story, scenes, len(big.system_text) + 5)
    run, gateway = check(repo, story, request_id='r3', scene_id=scenes[4], again=True)
    state, reasons = outcome(repo, story, scenes[4])
    assert gateway.contexts == [] and state == 'partial' and len(reasons) == 1
    assert reasons[0].startswith('arbiter_too_large: ') and 'Архіваріус' in reasons[0] and str(len(big.system_text) + 5) in reasons[0]


@pytest.mark.req('FACT-CHECK')
def test_more_than_ten_requests_is_partial(tmp_path, monkeypatch):
    repo, story, scenes = book(tmp_path, 13)
    monkeypatch.setattr(fr, 'MAX_BOOK_FACTS', 1)
    run, gateway = check(repo, story)
    assert sum(c.stage == ARBITER and c.scene_id == scenes[12] for c in gateway.contexts) == 10
    assert outcome(repo, story, scenes[12]) == ('partial', ['too_many_facts'])
    assert outcome(repo, story, scenes[10]) == ('complete', [])


@pytest.mark.parametrize('bad, reason', [(BAD, 'arbiter_failed'), (CUT, 'arbiter_output_limit'), ('', 'arbiter_failed'), (RUNAWAY, 'arbiter_failed'),
                                         ('{"pairs": [{"scene_fact": 1}]}', 'arbiter_failed')], ids=['json', 'cut', 'empty', 'runaway', 'schema'])
@pytest.mark.req('FACT-CHECK')
def test_bad_answer_retried_once_then_partial(tmp_path, bad, reason):
    repo, story, scenes = book(tmp_path)
    run, gateway = check(repo, story, Checker(fact_arbiter=[bad, AUTO, bad, bad]))
    assert asked(gateway) == [TAGS, CANON, ARBITER, ARBITER, JUDGE, ARBITER, ARBITER]
    assert [outcome(repo, story, s) for s in scenes[1:]] == [('complete', []), ('partial', [reason])]


def arbiter_bodies(gateway):
    return [{k: c.api_request[k] for k in ('reasoning', 'reasoning_effort') if k in c.api_request}
            for c in gateway.contexts if c.stage == ARBITER]


@pytest.mark.parametrize('first, quiet', [(CUT, {'reasoning': {'effort': 'none'}}), (BAD, {})], ids=['cut', 'unreadable'])
@pytest.mark.req('FACT-CHECK')
def test_arbiter_retry_after_a_cut_answer_goes_without_reasoning(tmp_path, first, quiet):
    repo, story, scenes = cloud_book(tmp_path)
    run, gateway = check(repo, story, Checker(fact_arbiter=[first]))
    assert asked(gateway) == [TAGS, CANON, ARBITER, ARBITER, JUDGE, ARBITER, JUDGE]
    assert arbiter_bodies(gateway) == [{}, quiet, {}]
    assert run.state == 'completed' and [outcome(repo, story, s) for s in scenes[1:]] == [('complete', [])] * 2


@pytest.mark.req('FACT-CHECK')
def test_anthropic_retry_is_the_same_request(tmp_path):
    claude = role('anthropic', 'claude')
    repo, story, scenes = book(tmp_path, memory=claude.model_copy(update={'provider': claude.provider.model_copy(update={'anthropic_effort': 'high'})}))
    set_limit(repo, 'story:' + story, '10', 0)
    run, gateway = check(repo, story, Checker(fact_arbiter=[CUT]))
    first, second = [c for c in gateway.contexts if c.stage == ARBITER][:2]
    assert first.api_request == second.api_request and first.fingerprint == second.fingerprint
    assert outcome(repo, story, scenes[1]) == ('complete', [])


@pytest.mark.parametrize('second, reason', [(CUT, 'arbiter_output_limit'), (REJECTED, 'arbiter_output_limit'), (BAD, 'arbiter_failed')],
                         ids=['cut', 'refused', 'unreadable'])
@pytest.mark.req('FACT-CHECK')
def test_quiet_retry_without_an_answer_is_partial_with_its_reason(tmp_path, second, reason):
    repo, story, scenes = cloud_book(tmp_path)
    run, gateway = check(repo, story, Checker(fact_arbiter=[CUT, second]))
    assert run.state == 'completed' and asked(gateway) == [TAGS, CANON, ARBITER, ARBITER, ARBITER, JUDGE]
    assert [outcome(repo, story, s) for s in scenes[1:]] == [('partial', [reason]), ('complete', [])]
    assert (summary(run)['calls'], summary(run)['partial_scenes']) == (6, 1)


@pytest.mark.parametrize('replies', [[REJECTED], [CUT, PROVIDER_DOWN]], ids=['first-refused', 'quiet-down'])
@pytest.mark.req('FACT-CHECK')
def test_other_arbiter_failures_still_stop_the_run(tmp_path, replies):
    repo, story, _ = cloud_book(tmp_path)
    run, gateway = check(repo, story, Checker(fact_arbiter=replies))
    assert (run.state, run.error, len(gateway.contexts)) == ('failed', replies[-1][1], 2 + len(replies))


@pytest.mark.req('FACT-CHECK')
def test_resume_after_a_refused_quiet_retry_buys_nothing_twice(tmp_path, monkeypatch):
    repo, story, scenes = cloud_book(tmp_path)
    worker, run = start(repo, story, gateway := Checker(fact_arbiter=[CUT, REJECTED]))
    real, done = stages.execute_stage, []

    def dies(*args, **kwargs):
        attempt = real(*args, **kwargs)
        done.append(attempt)
        if len(done) == 4:  # tags, canon, the cut try and the refused quiet one
            raise Crash()
        return attempt
    monkeypatch.setattr(stages, 'execute_stage', dies)
    with pytest.raises(Crash):
        drive(worker, run.id)
    worker.recover_interrupted()
    worker.resume(run.id)
    run = drive(worker, run.id)
    assert run.state == 'completed' and asked(gateway) == [TAGS, CANON, ARBITER, ARBITER, ARBITER, JUDGE]
    assert summary(run)['calls'] == 6 and outcome(repo, story, scenes[1]) == ('partial', ['arbiter_output_limit'])


@pytest.mark.parametrize('replies', [[BAD, decisions((7, 'drop'))], [RUNAWAY, RUNAWAY]], ids=['unreadable', 'runaway'])
@pytest.mark.req('FACT-CHECK')
def test_undecided_after_retry_stays_pending_and_complete(tmp_path, replies):
    repo, story, scenes = book(tmp_path, 2)
    run, gateway = check(repo, story, Checker(fact_judge=replies))
    assert run.state == 'completed', run.error
    assert asked(gateway).count(JUDGE) == 2 and outcome(repo, story, scenes[1]) == ('complete', [])
    assert [r['pending'] for r in shown(repo, story, scenes[1])['findings']] == [True]


@pytest.mark.req('FACT-CHECK')
def test_judge_decides_on_the_retry_after_a_runaway_answer(tmp_path):
    repo, story, scenes = book(tmp_path, 2)
    run, gateway = check(repo, story, Checker(fact_judge=[RUNAWAY]))
    assert run.state == 'completed', run.error
    assert asked(gateway) == [TAGS, CANON, ARBITER, JUDGE, JUDGE]
    assert [r['judge'] for r in shown(repo, story, scenes[1])['findings']] == [{'decision': 'keep', 'reason': 'бо'}]


@pytest.mark.req('FACT-CHECK')
def test_judge_decisions_of_both_answers_are_kept(tmp_path):
    repo, story, scenes = book(tmp_path)
    both = pairs(('S1', 'B1', 10), ('S1', 'B2', 20))
    check(repo, story, Checker(fact_arbiter=[pairs(), both], fact_judge=[decisions((1, 'drop')), decisions((1, 'keep'), (2, 'drop'))]))
    found = rows.load_findings(repo, story)
    assert [f.judge.decision for f in found.values()] == ['drop', 'drop'] and shown(repo, story, scenes[2])['findings'] == []


@pytest.mark.req('FACT-CHECK')
def test_judge_too_large_is_partial(tmp_path):
    repo, story, scenes = book(tmp_path, 2, auditor=role(max_input_chars=300))
    run, gateway = check(repo, story)
    state, reasons = outcome(repo, story, scenes[1])
    assert JUDGE not in asked(gateway) and state == 'partial' and reasons[0].startswith('judge_too_large: ')
    assert [r['pending'] for r in shown(repo, story, scenes[1])['findings']] == [True]


@pytest.mark.req('FACT-CHECK')
def test_second_run_reuses_complete_scene_and_again_does_not(tmp_path):
    repo, story, scenes = book(tmp_path)
    check(repo, story)
    before = rows.load_findings(repo, story)
    run, gateway = check(repo, story, request_id='r2')
    assert asked(gateway) == [] and summary(run)['scenes'] == 3 and summary(run)['findings'] == 2
    assert rows.load_findings(repo, story) == before
    _, gateway = check(repo, story, Checker(fact_arbiter=[pairs(), pairs()]), request_id='r3', again=True)
    assert asked(gateway) == [ARBITER, ARBITER] and shown(repo, story, scenes[1])['findings'] == []


@pytest.mark.req('FACT-CHECK')
def test_new_name_elsewhere_does_not_reset_a_scene(tmp_path):
    repo, story, scenes = book(tmp_path)
    check(repo, story)
    layer(repo, repo.get_scene(scenes[0]), rows=[('Факт 0', 'Том — брат Анни.'), ('Млин старий', 'Том — брат Анни.')])
    run, gateway = check(repo, story, Checker(fact_tags=[AUTO]), request_id='r2')
    # the new fact is about Tom here, so the scenes after it are asked again ...
    assert asked(gateway) == [TAGS, ARBITER, ARBITER]
    layer(repo, repo.get_scene(scenes[0]), rows=[('Факт 0', 'Том — брат Анни.'), ('Млин старий', 'Том — брат Анни.'), ('Кіт рудий', 'Том — брат Анни.')])
    gateway = Checker()
    gateway.replies[TAGS] = [None]
    mill = gateway.stream

    def stream(context, cancel):
        if context.stage == TAGS:
            gateway.replies[TAGS] = [labels(context.user_text, ['Кіт'])]
        return mill(context, cancel)
    gateway.stream = stream
    check(repo, story, gateway, request_id='r3')
    assert asked(gateway) == [TAGS, CANON]  # ... and a fact about somebody else asks none


@pytest.mark.req('FACT-CHECK')
def test_higher_threshold_then_run_only_judges(tmp_path):
    repo, story, scenes = book(tmp_path)
    repo.update_fact_threshold(story, 50, repo.get_story(story).revision)
    _, gateway = check(repo, story)
    assert JUDGE not in asked(gateway)
    repo.update_fact_threshold(story, 80, repo.get_story(story).revision)
    _, gateway = check(repo, story, request_id='r2')
    assert asked(gateway) == [JUDGE, JUDGE]


@pytest.mark.req('FACT-CHECK')
def test_dismissed_finding_is_not_judged(tmp_path):
    repo, story, scenes = book(tmp_path, 2)
    repo.update_fact_threshold(story, 50, repo.get_story(story).revision)
    check(repo, story)
    key, = rows.load_findings(repo, story)
    rows.set_dismissed(repo, story, key, True)
    repo.update_fact_threshold(story, 80, repo.get_story(story).revision)
    run, gateway = check(repo, story, request_id='r2')
    assert asked(gateway) == [] and shown(repo, story, scenes[1])['dismissed'][0]['key'] == key and summary(run)['findings'] == 0


@pytest.mark.req('FACT-CHECK')
def test_quote_moved_in_place_asks_again(tmp_path):
    repo, story, scenes = book(tmp_path, 2)
    check(repo, story)
    layer(repo, repo.get_scene(scenes[0]), rows=[('Факт 0', 'Том')])
    _, gateway = check(repo, story, request_id='r2')
    assert ARBITER in asked(gateway) and len(shown(repo, story, scenes[1])['findings']) == 1


@pytest.mark.parametrize('reply', [BAD, '{}'])
@pytest.mark.req('FACT-CHECK')
def test_calls_never_exceed_bound(tmp_path, reply):
    repo, story, _ = book(tmp_path)
    bound = fact_check_plan(repo, story)['calls_bound']
    run, gateway = check(repo, story, Always(reply))
    assert run.state == 'completed' and len(gateway.contexts) <= bound and summary(run)['calls'] == len(gateway.contexts)


@pytest.mark.req('FACT-CHECK')
def test_spent_bound_completes_with_a_partial_summary(tmp_path, monkeypatch):
    repo, story, scenes = book(tmp_path)
    monkeypatch.setattr(fp, 'stage_calls', lambda untagged, count: dict(zip(fcc.FACT_CHECK_STAGES, (3, 0, 1, 0))))
    run, gateway = check(repo, story, Checker(fact_arbiter=[pairs()]))
    assert run.state == 'completed' and len(gateway.contexts) == 4
    assert summary(run)['partial'] is True and [i['scene_id'] for i in summary(run)['skipped']] == scenes[2:]
    monkeypatch.setattr(fp, 'stage_calls', lambda untagged, count: dict(zip(fcc.FACT_CHECK_STAGES, (0, 0, 1, 0))))
    run, gateway = check(repo, story, request_id='r2', again=True)
    assert run.state == 'completed' and len(gateway.contexts) == 1
    assert (summary(run)['scenes'], summary(run)['partial']) == (1, True)
    assert [item['scene_id'] for item in summary(run)['skipped']] == scenes[1:]


@pytest.mark.parametrize('at', range(6))
@pytest.mark.req('FACT-CHECK')
def test_restart_mid_scene_buys_nothing_twice(tmp_path, monkeypatch, at):
    repo, story, scenes = cloud_book(tmp_path)
    worker, run = start(repo, story, gateway := Checker(fact_judge=[BAD]))
    real, done = stages.execute_stage, []

    def dies(*args, **kwargs):
        attempt = real(*args, **kwargs)
        done.append(attempt)
        if len(done) == at + 1:
            raise Crash()
        return attempt
    monkeypatch.setattr(stages, 'execute_stage', dies)
    with pytest.raises(Crash):
        drive(worker, run.id)
    worker.recover_interrupted()
    worker.resume(run.id)
    run = drive(worker, run.id)
    assert run.state == 'completed' and asked(gateway) == [TAGS, CANON, ARBITER, JUDGE, JUDGE, ARBITER, JUDGE]
    assert (summary(run)['calls'], summary(run)['scenes'], summary(run)['findings']) == (7, 3, 2)
    assert len(rows.load_findings(repo, story)) == 2 and summary(run)['partial_scenes'] == 0


@pytest.mark.req('FACT-CHECK')
def test_crash_after_the_scene_was_saved_repeats_nothing(tmp_path, monkeypatch):
    repo, story, _ = book(tmp_path)
    worker, run = start(repo, story, gateway := Checker(), again=True)
    real, seen = rows.publish_scene, []

    def dies(*args, **kwargs):
        result = real(*args, **kwargs)
        seen.append(result)
        if len(seen) == 2:
            raise Crash()
        return result
    monkeypatch.setattr(rows, 'publish_scene', dies)
    with pytest.raises(Crash):
        drive(worker, run.id)
    worker.recover_interrupted()
    worker.resume(run.id)
    run = drive(worker, run.id)
    assert asked(gateway) == FULL and (summary(run)['scenes'], summary(run)['calls']) == (3, 6)


@pytest.mark.req('FACT-CHECK')
def test_crash_inside_a_call_spends_it(tmp_path):
    repo, story, _ = book(tmp_path)
    worker, run = start(repo, story, gateway := Checker(fact_arbiter=[Crash()]))
    with pytest.raises(Crash):
        drive(worker, run.id)
    worker.recover_interrupted()
    worker.resume(run.id)
    run = drive(worker, run.id)
    assert run.state == 'completed' and summary(run)['calls'] == len(gateway.contexts) == 7


@pytest.mark.req('FACT-CHECK')
def test_dismiss_during_call_survives(tmp_path):
    repo, story, scenes = book(tmp_path, 2)
    check(repo, story)
    key, = rows.load_findings(repo, story)
    check(repo, story, Checker(during={0: lambda: rows.set_dismissed(repo, story, key, True)}), request_id='r2', again=True)
    assert [r['key'] for r in shown(repo, story, scenes[1])['dismissed']] == [key]


@pytest.mark.req('FACT-CHECK')
def test_material_changed_during_scene_saves_nothing(tmp_path):
    repo, story, scenes = book(tmp_path)
    change = {2: lambda: set_prose(repo, repo.get_scene(scenes[1]), 'Інша проза.')}
    run, gateway = check(repo, story, Checker(during=change))
    assert [(i['scene_id'], i['reason']) for i in summary(run)['skipped']] == [(scenes[1], fr.MATERIAL_CHANGED)]
    assert scenes[1] not in rows.load_coverage(repo, story) and summary(run)['partial'] is False
    assert any(a.context.get('fact_check_answer') for a in repo.list_attempts(story, run.id) if a.stage == ARBITER)


@pytest.mark.req('FACT-CHECK')
def test_single_scene_run_of_a_trashed_scene_ends_with_its_summary(tmp_path):
    repo, story, scenes = book(tmp_path)
    worker, run = start(repo, story, gateway := Checker(fact_canon=[PROVIDER_DOWN]), scene_id=scenes[1])
    assert drive(worker, run.id).state == 'failed'
    trash(repo, scenes[1])
    sent = asked(gateway)
    worker.resume(run.id)
    run = drive(worker, run.id)
    assert run.state == 'completed' and [(i['scene_id'], i['reason']) for i in summary(run)['skipped']] == [(scenes[1], fr.SCENE_GONE)]
    assert asked(gateway) == sent


@pytest.mark.req('FACT-CHECK')
def test_scene_restored_before_its_turn_is_still_merged(tmp_path, monkeypatch):
    repo, story, scenes = book(tmp_path)
    worker, run = start(repo, story, gateway := Checker(fact_canon=[PROVIDER_DOWN]), scene_id=scenes[1])
    drive(worker, run.id)
    trash(repo, scenes[1])
    worker.resume(run.id)
    real, paused = fr._Check.check_scene, []

    def pause_first(self, scene_id):
        if not paused:
            paused.append(worker.pause(run.id))
        return real(self, scene_id)
    monkeypatch.setattr(fr._Check, 'check_scene', pause_first)
    assert drive(worker, run.id).state == 'paused'
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        repo._save_scene(db, repo.get_scene(scenes[1], include_trashed=True).model_copy(update={'trashed_at': None}))
    sent = asked(gateway).count(CANON)
    worker.resume(run.id)
    assert drive(worker, run.id).state == 'completed' and asked(gateway).count(CANON) == sent + 1


@pytest.mark.req('FACT-CHECK')
def test_queue_still_refuses_a_trashed_scene_in_other_modes(tmp_path):
    repo, story, scenes = book(tmp_path)
    worker, run = start(repo, story, Checker(fact_canon=[PROVIDER_DOWN]), scene_id=scenes[1])
    drive(worker, run.id)
    trash(repo, scenes[1])
    other = run.model_copy(update={'request': run.request.model_copy(update={'mode': 'audit'})})
    with pytest.raises(KeyError, match='Сцена у кошику'):
        repo.requeue_run(other)


@pytest.mark.req('FACT-CHECK')
def test_scene_trashed_before_its_turn_is_skipped(tmp_path):
    repo, story, scenes = book(tmp_path)

    run, _ = check(repo, story, Checker(during={2: lambda: trash(repo, scenes[2])}))
    assert [(i['scene_id'], i['reason']) for i in summary(run)['skipped']] == [(scenes[2], fr.SCENE_GONE)]


@pytest.mark.parametrize('stage', [TAGS, CANON, ARBITER, JUDGE])
@pytest.mark.parametrize('reply, error, calls', [
    (PROVIDER_DOWN, PROVIDER_DOWN[1], 1), (UNSENT, UNSENT[1], 0), (FILTERED, fcc.FACT_CHECK_REFUSED, 1), (REFUSED, fcc.FACT_CHECK_REFUSED, 1),
    (BudgetError('Ліміт бюджету вичерпано'), 'Ліміт бюджету вичерпано', 0), (ModelPolicyBlocked('Немає згоди', 'consent'), 'Немає згоди', 0)],
    ids=['provider', 'unsent', 'filter', 'words', 'budget', 'policy'])
@pytest.mark.req('FACT-CHECK')
def test_provider_failure_budget_policy_are_failed_and_resumable(tmp_path, stage, reply, error, calls):
    repo, story, _ = book(tmp_path)
    worker, run = start(repo, story, gateway := Checker(**{stage: [reply]}))
    run = drive(worker, run.id)
    before = FULL.index(stage)
    assert (run.state, run.error, run.checkpoint['calls']) == ('failed', error, before + calls)
    if reply in (FILTERED, REFUSED):  # the recorded refusal blocks the model until the author takes another one
        with pytest.raises(ValueError):
            worker.resume(run.id)
        set_roles(repo, story, memory=role(model='other'), auditor=role(model='other'))
    worker.resume(run.id)
    run = drive(worker, run.id)
    assert run.state == 'completed' and summary(run)['calls'] == len(gateway.contexts) - (1 - calls)
    assert (summary(run)['scenes'], summary(run)['partial_scenes'], summary(run)['findings']) == (3, 0, 2)


@pytest.mark.req('FACT-CHECK')
def test_pause_resume_and_preview_of_what_is_left(tmp_path):
    repo, story, scenes = cloud_book(tmp_path)
    holder = {}
    worker, run = start(repo, story, gateway := Checker(during={2: lambda: holder['worker'].pause(holder['run'])}))
    holder.update(worker=worker, run=run.id)
    run = drive(worker, run.id)
    assert run.state == 'paused' and run.checkpoint['pending'] == scenes[1:] and asked(gateway) == FULL[:3]
    left = worker.run_readiness(run.id)
    assert left['ready'] and left['scenes'] == scenes[1:] and left['calls'] == run.checkpoint['calls_bound'] - 3 and left['cost']['total_usd']
    worker.resume(run.id)
    run = drive(worker, run.id)
    assert run.state == 'completed' and asked(gateway) == FULL


@pytest.mark.parametrize('call', range(6))
@pytest.mark.req('FACT-CHECK')
def test_cancel_publishes_a_partial_summary_and_done_cannot_resume(tmp_path, call):
    repo, story, _ = book(tmp_path)
    holder = {}
    worker, run = start(repo, story, gateway := Checker(during={call: lambda: holder['worker'].cancel(holder['run'])}))
    holder.update(worker=worker, run=run.id)
    run = drive(worker, run.id)
    assert run.state == 'cancelled' and summary(run)['partial'] is True and summary(run)['calls'] == len(gateway.contexts) == call + 1
    with pytest.raises(ValueError, match=fp.DONE):
        worker.resume(run.id)


@pytest.mark.req('FACT-CHECK')
def test_cancel_of_a_failed_run_publishes_the_summary(tmp_path):
    repo, story, _ = book(tmp_path)
    worker, run = start(repo, story, Checker(fact_canon=[PROVIDER_DOWN]))
    drive(worker, run.id)
    run = worker.cancel(run.id)
    assert run.state == 'cancelled' and (summary(run)['scenes'], summary(run)['calls']) == (0, 2)


@pytest.mark.req('FACT-CHECK')
def test_old_fingerprint_409_and_changed_plan_fails(tmp_path):
    repo, story, scenes = book(tmp_path)
    old = fact_check_plan(repo, story)['plan_fingerprint']
    worker, run = start(repo, story, gateway := Checker())
    set_prose(repo, repo.get_scene(scenes[2]), 'Інша проза.')
    run = drive(worker, run.id)
    assert (run.state, run.error, run.checkpoint, gateway.contexts) == ('failed', fp.PLAN_CHANGED, None, [])
    with pytest.raises(RevisionConflict, match=fp.PLAN_CHANGED):
        worker.enqueue(RunRequest(story_id=story, mode='fact_check', fact_check_plan_fingerprint=old), 'r2')


@pytest.mark.req('FACT-CHECK')
def test_second_run_409(tmp_path):
    repo, story, scenes = book(tmp_path)
    worker, first = start(repo, story, Checker())
    with pytest.raises(RevisionConflict, match=fp.RUNNING):
        worker.enqueue(RunRequest(story_id=story, mode='fact_check', scene_id=scenes[0]), 'r2')
    worker.pause(first.id)
    worker.enqueue(RunRequest(story_id=story, mode='fact_check'), 'r3')
    with pytest.raises(RevisionConflict, match=fp.RUNNING):
        worker.resume(first.id)
    change = set_prose(repo, repo.get_scene(scenes[0]), 'Том — брат Анни. Далі.')
    assert change and worker.enqueue(RunRequest(story_id=story, mode='memory_facts'), 'r4')  # no conflict with the supplement


@pytest.mark.parametrize('mode', ['chat', 'obscura', 'author'])
@pytest.mark.req('FACT-CHECK')
def test_all_writing_modes(tmp_path, mode):
    repo, story, _ = book(tmp_path)
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        repo._save_story(db, repo._active_story(db, story).model_copy(update={'writing_mode': mode}))
    run, _ = check(repo, story)
    assert run.state == 'completed' and summary(run)['findings'] == 2


@pytest.mark.req('FACT-CHECK')
def test_run_writes_only_fact_rows(tmp_path):
    repo, story, _ = book(tmp_path)
    before, item = untouched(repo, story), repo.get_story(story).model_dump_json()
    versions = set(repo.context_view(story).versions)

    def settings():
        with repo.db.connection() as db:
            return dict(db.execute('SELECT key,payload FROM app_settings').fetchall())
    had = settings()
    check(repo, story)
    assert untouched(repo, story) == before and repo.get_story(story).model_dump_json() == item
    assert set(repo.context_view(story).versions) == versions
    new = {k: v for k, v in settings().items() if had.get(k) != v}
    assert new and all(k.startswith(('fact_tags:', 'fact_canon:', 'fact_finding:', 'fact_check:')) for k in new), sorted(new)
    assert set(had) <= set(settings())


@pytest.mark.req('FACT-CHECK')
def test_requests_and_staleness_same_with_findings(tmp_path):
    from tests.generation.test_audit_context import auditor
    from tests.storage.test_memory_facts_store import book as world_book
    repo, story, s1, s2 = world_book(tmp_path)
    layer(repo, s1)
    layer(repo, s2, rows=[('Анна йде', 'Анна йде до млина.')])
    auditor(repo, repo.get_story(story))
    set_roles(repo, story, memory=role(), auditor=role())
    before = world(repo, story)
    run, _ = check(repo, story)
    assert summary(run)['findings'] == 1 and world(repo, story) == before


@pytest.mark.req('FACT-CHECK')
def test_short_ids_never_meet_in_a_batch(monkeypatch):
    records = {f'k{n}': fci.CheckRecord(f'k{n}', f'c{n}', 'т', '', 's', 'author') for n in range(4)}
    monkeypatch.setattr(fr, 'short_id', lambda r: {'c0': 'a', 'c1': 'a', 'c2': 'b', 'c3': 'a'}[r.claim_id])
    assert fr.tag_batches(list(records), records) == [['k0', 'k2'], ['k1'], ['k3']]
    monkeypatch.undo()
    many = {f'k{n}': fci.CheckRecord(f'k{n}', f'c{n}', 'т', '', 's', 'author') for n in range(201)}
    assert [len(b) for b in fr.tag_batches(list(many), many)] == [100, 100, 1]


@pytest.mark.req('FACT-CHECK')
def test_server_messages_have_both_languages():
    from storygen.web import routes_fact_check
    from storygen.web.localization import diagnostic
    for module, names in ((fp, ('PLAN_CHANGED', 'RUNNING', 'DONE', 'NO_MEMORY_ROLE', 'NO_SCENES', 'NOT_FOR_SCENE', 'NO_PROSE')),
                          (fcc, ('TOO_LARGE', 'ROLE_LIMIT_TOKENS', 'ROLE_LIMIT_CHARS', 'FACT_CHECK_REFUSED')),
                          (fr, ('MATERIAL_CHANGED', 'SCENE_GONE', 'SKIP_BOUND')), (rows, ('NO_FINDING', 'BAD_THRESHOLD')),
                          (routes_fact_check, ('OWNER_ONLY',))):
        for name in names:
            text = getattr(module, name).format(p0='7', p1='8', p2='9')
            assert not any('а' <= c <= 'я' for c in diagnostic(text, 'en').lower()), (name, diagnostic(text, 'en'))
            assert diagnostic(text, 'uk') == text, name
    for text in ('Перевірку фактів не завершено', 'Відповідь перевірки фактів не є об’єктом JSON; автоматичного збереження немає.',
                 'Відбиток плану й повторна перевірка дозволені лише для перевірки фактів'):
        assert not any('а' <= c <= 'я' for c in diagnostic(text, 'en').lower()), text


@pytest.mark.req('FACT-CHECK')
def test_tag_batches_fit_the_role_output_and_a_cut_batch_is_not_resent(tmp_path):
    repo, story, _ = book(tmp_path, 5, memory=role(max_output_tokens=440))
    run, gateway = check(repo, story)
    assert [len(re.findall(r'^v_', c.user_text, re.M)) for c in gateway.contexts if c.stage == TAGS] == [4, 1]
    repo, story, _ = book(tmp_path / 'b', 4)
    run, gateway = check(repo, story, Checker(fact_tags=[CUT]))
    assert [len(re.findall(r'^v_', c.user_text, re.M)) for c in gateway.contexts if c.stage == TAGS] == [4, 2, 2]


@pytest.mark.req('FACT-CHECK')
def test_arbiter_requests_are_not_built_past_the_limit(tmp_path, monkeypatch):
    repo, story, scenes = book(tmp_path, 30)
    monkeypatch.setattr(fr, 'MAX_BOOK_FACTS', 1)
    built, real = [], fr.build_fact_context
    monkeypatch.setattr(fr, 'build_fact_context', lambda *a: built.append((a[2], a[3])) or real(*a))
    check(repo, story, Checker(fact_arbiter=[pairs()] * 400), scene_id=scenes[29])
    assert built.count((scenes[29], ARBITER)) == 11


@pytest.mark.req('FACT-CHECK')
def test_partial_scene_with_all_arbiter_answers_is_not_asked_again(tmp_path):
    repo, story, scenes = book(tmp_path, 2, auditor=role(max_input_chars=300))
    check(repo, story)
    assert outcome(repo, story, scenes[1])[0] == 'partial'
    set_roles(repo, story, auditor=role())
    run, gateway = check(repo, story, request_id='r2')
    assert asked(gateway) == [JUDGE] and outcome(repo, story, scenes[1]) == ('complete', [])


@pytest.mark.req('FACT-CHECK')
def test_resume_after_a_stopped_then_refused_quiet_retry_buys_nothing_twice(tmp_path, monkeypatch):
    repo, story, scenes = cloud_book(tmp_path)
    worker, run = start(repo, story, gateway := Checker(fact_arbiter=[CUT, PROVIDER_DOWN, REJECTED]))
    assert drive(worker, run.id).state == 'failed'  # the quiet retry met a provider outage
    real, done = stages.execute_stage, []

    def dies(*args, **kwargs):
        attempt = real(*args, **kwargs)
        done.append(attempt)
        if len(done) == 1:  # the resumed quiet retry is refused, then the process dies
            raise Crash()
        return attempt
    monkeypatch.setattr(stages, 'execute_stage', dies)
    worker.resume(run.id)
    with pytest.raises(Crash):
        drive(worker, run.id)
    worker.recover_interrupted()
    worker.resume(run.id)
    run = drive(worker, run.id)
    assert run.state == 'completed' and asked(gateway) == [TAGS, CANON, ARBITER, ARBITER, ARBITER, ARBITER, JUDGE]
    assert outcome(repo, story, scenes[1]) == ('partial', ['arbiter_output_limit'])


@pytest.mark.req('FACT-CHECK')
@pytest.mark.parametrize('bad, reason', [(BAD, 'arbiter_failed'), (CUT, 'arbiter_output_limit')], ids=['unreadable', 'cut'])
def test_scene_without_an_arbiter_answer_is_asked_again(tmp_path, bad, reason):
    repo, story, scenes = book(tmp_path, 2)
    check(repo, story, Checker(fact_arbiter=[bad, bad]))
    assert outcome(repo, story, scenes[1]) == ('partial', [reason])
    run, gateway = check(repo, story, request_id='r2')
    assert asked(gateway) == [ARBITER, JUDGE] and outcome(repo, story, scenes[1]) == ('complete', [])


@pytest.mark.req('FACT-CHECK')
def test_role_cleared_before_a_resumed_run_starts_is_named(tmp_path):
    repo, story, _ = book(tmp_path)
    worker, run = start(repo, story, Checker(fact_canon=[PROVIDER_DOWN]))
    drive(worker, run.id)
    worker.resume(run.id)
    set_roles(repo, story, memory=role(model=' '))
    run = drive(worker, run.id)
    assert (run.state, run.error) == ('failed', fp.NO_MEMORY_ROLE)


@pytest.mark.req('FACT-CHECK')
def test_split_request_keeps_only_its_own_buckets(tmp_path):
    from storygen.factcheck.buckets import Bucket, arbiter_requests
    from storygen.factcheck.models import Record
    records = {k: Record(k, k, '', 'сцена 1') for k in ['o', *(f'b{n}' for n in range(4))]}
    buckets = {'Анна': Bucket(['o'], ['b0', 'b1', 'b2']), 'Боб': Bucket(['o'], ['b0', 'b3'])}
    first, second = arbiter_requests(buckets, records, 'uk', 3)
    assert first.buckets == {'Анна': buckets['Анна']} and second.buckets == {'Боб': buckets['Боб']}


@pytest.mark.req('FACT-CHECK')
def test_split_does_not_pull_in_the_buckets_of_another_request(tmp_path, monkeypatch):
    repo, story, scenes = book(tmp_path, 5)
    run, gateway = check(repo, story)
    names = {'Факт 4': ['Анна', 'Боб'], 'Факт 0': ['Анна', 'Боб'], 'Факт 1': ['Анна'], 'Факт 2': ['Анна'], 'Факт 3': ['Боб']}
    from storygen.factcheck.models import Tag
    view = repo.context_view(story)
    keys = {r.text: k for k, r in fp.story_records(fci.story_inputs(view)).items()}
    rows.save_tags(repo, story, {keys[t]: Tag(tuple(n), 'other') for t, n in names.items()}, 'memory', prompt_id(TAGS, 'uk'))
    monkeypatch.setattr(fr, 'MAX_BOOK_FACTS', 3)
    real = fr.build_fact_context

    def build(*args):
        return fcc.TooLarge('x') if args[3] == ARBITER and args[5].count('] Факт') > 2 else real(*args)
    monkeypatch.setattr(fr, 'build_fact_context', build)
    run, gateway = check(repo, story, request_id='r2', scene_id=scenes[4], again=True)
    sent = [c.user_text for c in gateway.contexts if c.stage == ARBITER]
    assert sum('Боб' in text for text in sent) == 1 and len(sent) == 4
