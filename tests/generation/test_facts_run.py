"""MEMORY-FACTS-S06: the queue run `memory_facts` saves the stable facts of scenes in reading order (neutral texts)."""
import json

import pytest
from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.billing.models import BudgetError
from storygen.characters.extract import SKIP_NO_ANSWER
from storygen.domain import RevisionConflict, now
from storygen.generation import facts_context as fc
from storygen.generation import facts_run as fr
from storygen.generation.entities_run import SKIP_BOUND
from storygen.generation.facts_plan import FACTS_DONE, FACTS_PLAN_CHANGED, FACTS_RUNNING, facts_plan
from storygen.generation.memory_build import MEMORY_BUILD_RUNNING
from storygen.generation.worker import RunCoordinator
from storygen.memory.journal import MemoryJournal
from storygen.providers.policy import ModelPolicyBlocked
from storygen.providers.streaming import GenerationEvent
from storygen.run_models import Run, RunRequest
from storygen.storage.integrity import check_integrity
from storygen.storage.memory_facts import scene_facts
from storygen.web.app import create_app
from tests.characters.test_extract_plan import cloud_role
from tests.generation.test_audit_run import drive
from tests.generation.test_extract_run import BAD, FILTERED, PROVIDER_DOWN, REFUSED, Crash
from tests.generation.test_facts_plan import book, cloud_book, set_role
from tests.memory.wire_helpers import v5_response
from tests.storage.test_memory_facts_store import set_memory, set_prose

UNSENT = ('unsent', 'Ліміт бюджету вичерпано')
CUT = ('cut',)
RUNAWAY = ('runaway', 'Модель зациклилася на пробілах')  # the gateway stopped an answer of endless whitespace
AUTO = object()  # the default reply: one fact that names its scene
EMPTY = v5_response()


def add(text, fragment='f000001'):
    return {'category': 'facts', 'text': text, 'evidence_ids': [fragment], 'entity_ids': []}


class Reader:
    """One reply per call: AUTO, a text, PROVIDER_DOWN, FILTERED, REFUSED, UNSENT, CUT, RUNAWAY or an exception to raise;
    `during[i]` runs inside call i before the reply."""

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
        yield GenerationEvent(type='delta', text=v5_response(add=[add(f'Факт сцени {context.scene_id}')]) if reply is AUTO else reply)
        yield GenerationEvent(type='terminal', finish_reason='stop')


def start(repo, story, gateway, request_id='facts', scene_id=None, fingerprint=True):
    worker = RunCoordinator(repo, gateway_factory=lambda _: gateway)
    seen = facts_plan(repo, story, scene_id)['plan_fingerprint'] if fingerprint else None
    run = worker.enqueue(RunRequest(story_id=story, mode='memory_facts', scene_id=scene_id, memory_facts_plan_fingerprint=seen), request_id)
    return worker, run


def asked(gateway):
    return [context.scene_id for context in gateway.contexts]


def summary(run):
    assert run.checkpoint['phase'] == 'done', run.checkpoint
    return run.checkpoint['summary']


def skipped(run):
    return [(item['scene_id'], item['reason']) for item in summary(run)['skipped']]


def layers(repo, story):
    view = repo.context_view(story)
    return {s.id: [e.text for e in scene_facts(view, s).events] for s in view.peek_scenes(story) if scene_facts(view, s).fresh}


def versions(repo, story):
    return [v for v in repo.context_view(story).versions.values() if v.kind == 'memory_facts']


def text(scene):
    return f'Факт сцени {scene}'


@pytest.mark.req('MEMORY-FACTS')
def test_run_saves_layer_in_reading_order_and_second_request_sees_first_facts(tmp_path):
    repo, story, scenes = book(tmp_path)
    worker, run = start(repo, story, gateway := Reader())
    assert run.tasks == [] and run.checkpoint is None
    run = drive(worker, run.id)
    assert run.state == 'completed', run.error
    assert asked(gateway) == scenes and layers(repo, story) == {s: [text(s)] for s in scenes}
    assert text(scenes[0]) not in gateway.contexts[0].user_text and text(scenes[0]) in gateway.contexts[1].user_text
    assert text(scenes[0]) in gateway.contexts[2].user_text and text(scenes[1]) in gateway.contexts[2].user_text
    assert summary(run) == {'scenes': 3, 'facts': 3, 'skipped': [], 'partial': False, 'calls': 3, 'cost_usd': '0.0000'}
    assert all(v.source_run_id == run.id and v.input_refs == [] for v in versions(repo, story))
    assert check_integrity(repo.root).issues == []


@pytest.mark.req('MEMORY-FACTS')
def test_explicit_scene_reads_only_it_again(tmp_path):
    repo, story, scenes = book(tmp_path)
    worker, run = start(repo, story, Reader())
    drive(worker, run.id)
    worker, run = start(repo, story, gateway := Reader(v5_response(add=[add('Новий факт')])), 'again', scene_id=scenes[1])
    run = drive(worker, run.id)
    assert asked(gateway) == [scenes[1]] and layers(repo, story)[scenes[1]] == ['Новий факт']
    assert run.state == 'completed' and layers(repo, story)[scenes[0]] == [text(scenes[0])]


@pytest.mark.req('MEMORY-FACTS')
def test_empty_answer_list_is_saved_and_not_asked_again(tmp_path):
    repo, story, scenes = book(tmp_path)
    worker, run = start(repo, story, Reader(EMPTY, EMPTY, EMPTY))
    run = drive(worker, run.id)
    assert (summary(run)['scenes'], summary(run)['facts']) == (3, 0) and layers(repo, story) == {s: [] for s in scenes}
    assert facts_plan(repo, story)['scenes'] == []


@pytest.mark.parametrize('reply, reason', [(BAD, fr.SKIP_PROTOCOL), ('', SKIP_NO_ANSWER), (CUT, fr.SKIP_OUTPUT_LIMIT),
                                           (v5_response(add=[add('Бл�к')]), SKIP_NO_ANSWER), (RUNAWAY, SKIP_NO_ANSWER)],
                         ids=['protocol', 'empty', 'cut', 'broken', 'runaway'])
@pytest.mark.req('MEMORY-FACTS')
def test_rejected_answer_retried_once_then_skipped(tmp_path, reply, reason):
    repo, story, scenes = book(tmp_path)
    worker, run = start(repo, story, gateway := Reader(reply, reply, reply))
    run = drive(worker, run.id)
    assert run.state == 'completed', run.error
    assert asked(gateway) == [scenes[0], scenes[0], scenes[1], scenes[1], scenes[2]]
    assert skipped(run) == [(scenes[0], reason)] and set(layers(repo, story)) == set(scenes[1:])
    assert (summary(run)['calls'], summary(run)['partial']) == (5, False)
    assert run.warning == f'Доповнення пам’яті: сцен пропущено під час запуску — 1 із 3\n{reason} — сцен: 1'


@pytest.mark.req('MEMORY-FACTS')
def test_skip_reason_is_the_category_of_the_last_answer(tmp_path):
    repo, story, scenes = book(tmp_path, 1)
    worker, run = start(repo, story, Reader(CUT, BAD))
    run = drive(worker, run.id)
    assert skipped(run) == [(scenes[0], fr.SKIP_PROTOCOL)]


@pytest.mark.req('MEMORY-FACTS')
def test_warning_counts_each_reason_in_order_of_first_appearance(tmp_path):
    repo, story, scenes = book(tmp_path)
    worker, run = start(repo, story, Reader(CUT, CUT, BAD, BAD, CUT, CUT))
    run = drive(worker, run.id)
    assert run.state == 'completed' and versions(repo, story) == []
    assert run.warning == ('Доповнення пам’яті: сцен пропущено під час запуску — 3 із 3\n'
                           f'{fr.SKIP_OUTPUT_LIMIT} — сцен: 2\n{fr.SKIP_PROTOCOL} — сцен: 1')


@pytest.mark.req('MEMORY-FACTS')
def test_run_without_skips_has_no_warning(tmp_path):
    repo, story, scenes = book(tmp_path)
    worker, run = start(repo, story, Reader())
    assert drive(worker, run.id).warning is None


@pytest.mark.req('MEMORY-FACTS')
def test_skips_of_the_plan_and_an_old_checkpoint_give_no_warning():
    planned = {'skipped': [['a', 'x'], ['b', SKIP_NO_ANSWER]], 'planned_skips': 1, 'scenes': 3}
    assert fr.skipped_warning(planned) == ['Доповнення пам’яті: сцен пропущено під час запуску — 1 із 3',
                                            f'{SKIP_NO_ANSWER} — сцен: 1']
    assert fr.skipped_warning({'skipped': [['a', 'x']], 'planned_skips': 1, 'scenes': 2}) == []
    assert fr.skipped_warning({'skipped': [['a', SKIP_NO_ANSWER]]}) == []


@pytest.mark.req('MEMORY-FACTS')
def test_skip_reasons_and_warning_are_translated():
    from storygen.web.localization import diagnostic
    lines = fr.skipped_warning({'skipped': [['a', fr.SKIP_OUTPUT_LIMIT]], 'planned_skips': 0, 'scenes': 4})
    assert [diagnostic(line, 'en') for line in lines] == [
        'Memory supplement: scenes skipped during the run — 1 of 4',
        "the answer limit ran out (the model's reasoning spends it too) — scenes: 1"]


@pytest.mark.req('MEMORY-FACTS')
def test_calls_never_exceed_bound(tmp_path):
    repo, story, scenes = book(tmp_path)
    worker, run = start(repo, story, gateway := Reader(*[BAD] * 20))
    run = drive(worker, run.id)
    assert len(gateway.contexts) == 6 == summary(run)['calls'] == 2 * len(scenes)
    assert skipped(run) == [(s, fr.SKIP_PROTOCOL) for s in scenes] and versions(repo, story) == []


@pytest.mark.req('MEMORY-FACTS')
def test_provider_failure_stops_and_resume_continues(tmp_path):
    repo, story, scenes = book(tmp_path)
    worker, run = start(repo, story, gateway := Reader(AUTO, PROVIDER_DOWN))
    run = drive(worker, run.id)
    assert (run.state, run.error) == ('failed', 'Провайдер недоступний')
    assert run.checkpoint['pending'] == scenes[1:] and run.checkpoint['skipped'] == []
    worker.resume(run.id)
    run = drive(worker, run.id)
    assert run.state == 'completed' and asked(gateway) == [scenes[0], scenes[1], scenes[1], scenes[2]]
    assert (summary(run)['scenes'], summary(run)['calls']) == (3, 4)


@pytest.mark.req('MEMORY-FACTS')
def test_spent_bound_is_a_partial_summary(tmp_path):
    repo, story, scenes = book(tmp_path, 1)
    worker, run = start(repo, story, gateway := Reader(*[PROVIDER_DOWN] * 5))
    for _ in range(2):
        assert drive(worker, run.id).state == 'failed'
        worker.resume(run.id)
    run = drive(worker, run.id)
    assert run.state == 'completed' and len(gateway.contexts) == 2
    assert summary(run)['partial'] is True and skipped(run) == [(scenes[0], SKIP_BOUND)]
    assert run.warning == f'Доповнення пам’яті: сцен пропущено під час запуску — 1 із 1\n{SKIP_BOUND} — сцен: 1'


@pytest.mark.req('MEMORY-FACTS')
def test_unsent_call_is_given_back(tmp_path):
    repo, story, scenes = book(tmp_path)
    worker, run = start(repo, story, Reader(UNSENT))
    run = drive(worker, run.id)
    assert (run.state, run.checkpoint['calls'], run.checkpoint['pending']) == ('failed', 0, scenes)


@pytest.mark.req('MEMORY-FACTS')
def test_crash_inside_call_spends_it_and_finished_scenes_are_not_repeated(tmp_path):
    repo, story, scenes = book(tmp_path)
    worker, run = start(repo, story, gateway := Reader(AUTO, Crash()))
    with pytest.raises(Crash):
        drive(worker, run.id)
    assert worker.get_run(run.id).checkpoint['calls'] == 2
    worker.recover_interrupted()
    worker.resume(run.id)
    run = drive(worker, run.id)
    assert run.state == 'completed' and asked(gateway) == [scenes[0], scenes[1], scenes[1], scenes[2]]
    assert (summary(run)['calls'], summary(run)['scenes']) == (4, 3)


@pytest.mark.req('MEMORY-FACTS')
@pytest.mark.parametrize('at', [0, 2])
def test_crash_between_the_layer_and_the_checkpoint_does_not_pay_again(tmp_path, monkeypatch, at):
    repo, story, scenes = book(tmp_path)
    worker, run = start(repo, story, gateway := Reader())
    save, saved = fr.save_layer, []

    def dies(*args):
        result = save(*args)
        saved.append(result)
        if len(saved) == at + 1:
            raise Crash()
        return result
    monkeypatch.setattr(fr, 'save_layer', dies)
    with pytest.raises(Crash):
        drive(worker, run.id)
    worker.recover_interrupted()
    worker.resume(run.id)
    run = drive(worker, run.id)
    assert run.state == 'completed' and asked(gateway) == scenes
    assert (summary(run)['calls'], summary(run)['scenes'], summary(run)['facts']) == (3, 3, 3)


@pytest.mark.req('MEMORY-FACTS')
def test_scene_read_by_another_run_is_not_paid_again(tmp_path):
    repo, story, scenes = book(tmp_path)
    worker, run = start(repo, story, gateway := Reader(AUTO, PROVIDER_DOWN))
    assert drive(worker, run.id).state == 'failed'
    other, one = start(repo, story, Reader(), request_id='one', scene_id=scenes[1])
    assert drive(other, one.id).state == 'completed'
    head = repo.get_story(story).memory_facts_heads[scenes[1]]
    worker.resume(run.id)
    run = drive(worker, run.id)
    assert run.state == 'completed' and asked(gateway) == [scenes[0], scenes[1], scenes[2]]
    assert summary(run)['scenes'] == 2 and repo.get_story(story).memory_facts_heads[scenes[1]] == head


@pytest.mark.req('MEMORY-FACTS')
def test_resume_finishes_when_no_scene_can_be_asked(tmp_path):
    repo, story, scenes = book(tmp_path)
    worker, run = start(repo, story, Reader(PROVIDER_DOWN))
    assert drive(worker, run.id).state == 'failed'
    for scene_id in scenes:
        with repo.db.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            scene = repo.get_scene(scene_id)
            repo._save_scene(db, scene.model_copy(update={'trashed_at': now()}))
    worker.resume(run.id)
    run = drive(worker, run.id)
    assert run.state == 'completed' and skipped(run) == [(s, fr.SCENE_GONE) for s in scenes]


@pytest.mark.req('MEMORY-FACTS')
@pytest.mark.parametrize('cancel', [False, True])
def test_single_scene_run_of_a_trashed_scene_ends_with_its_summary(tmp_path, cancel):
    repo, story, scenes = book(tmp_path)
    worker, run = start(repo, story, gateway := Reader(PROVIDER_DOWN), scene_id=scenes[1])
    assert drive(worker, run.id).state == 'failed'
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        repo._save_scene(db, repo.get_scene(scenes[1]).model_copy(update={'trashed_at': now()}))
    assert worker.run_readiness(run.id)['scenes'] == []
    if not cancel:
        asked_before = len(asked(gateway))
        worker.resume(run.id)
        run = drive(worker, run.id)
        assert run.state == 'completed' and skipped(run) == [(scenes[1], fr.SCENE_GONE)] and len(asked(gateway)) == asked_before
        return
    assert worker.cancel(run.id).state == 'cancelled' and summary(worker.get_run(run.id))['partial']


@pytest.mark.req('MEMORY-FACTS')
def test_resume_preview_reads_only_the_pending_scenes(tmp_path):
    repo, story, scenes = book(tmp_path)
    worker, run = start(repo, story, Reader(AUTO, PROVIDER_DOWN))
    assert drive(worker, run.id).state == 'failed'
    set_prose(repo, repo.get_scene(scenes[0]), 'Нова проза. Том удома.')
    seen = worker.run_readiness(run.id)
    assert {*seen['scenes'], *(item['scene_id'] for item in seen['skipped'])} == set(scenes[1:])


@pytest.mark.req('MEMORY-FACTS')
def test_resume_with_a_spent_bound_needs_no_budget(tmp_path):
    repo, story, scenes = book(tmp_path)
    worker, run = start(repo, story, Reader(PROVIDER_DOWN))
    run = drive(worker, run.id)
    run.checkpoint['calls'] = run.checkpoint['calls_bound']
    worker._save(run)
    set_role(repo, story, cloud_role())
    assert worker.run_readiness(run.id)['ready'] is True
    worker.resume(run.id)
    run = drive(worker, run.id)
    assert run.state == 'completed' and skipped(run) == [(s, SKIP_BOUND) for s in scenes]


@pytest.mark.req('MEMORY-FACTS')
def test_cost_of_a_call_survives_a_crash_after_its_layer(tmp_path, monkeypatch):
    repo, story, scenes = cloud_book(tmp_path, count=1)
    worker, run = start(repo, story, Reader())
    save = fr.save_layer

    def dies(*args):
        save(*args)
        raise Crash()
    monkeypatch.setattr(fr, 'save_layer', dies)
    monkeypatch.setattr(fr, '_cost_nanos', lambda *_: 42_000_000)
    with pytest.raises(Crash):
        drive(worker, run.id)
    worker.recover_interrupted()
    worker.resume(run.id)
    assert summary(drive(worker, run.id))['cost_usd'] == '0.0420'


@pytest.mark.req('MEMORY-FACTS')
def test_cancel_right_after_an_unsent_call_gives_it_back(tmp_path, monkeypatch):
    from storygen.generation import stages
    repo, story, scenes = book(tmp_path)
    worker, run = start(repo, story, Reader(UNSENT))
    stage = stages.execute_stage

    def then_cancel(*args, **kwargs):
        attempt = stage(*args, **kwargs)
        worker.cancel(run.id)
        return attempt
    monkeypatch.setattr(stages, 'execute_stage', then_cancel)
    run = drive(worker, run.id)
    assert run.state == 'cancelled' and summary(run)['calls'] == 0


@pytest.mark.req('MEMORY-FACTS')
def test_server_messages_have_both_languages():
    import storygen.generation.facts_plan as fp
    from storygen.storage import memory_facts as store
    from storygen.web.localization import diagnostic
    for module, names in ((fc, ('NO_AUDITOR', 'NO_PAST', 'NO_PROSE', 'NOT_FOR_SCENE', 'BAD_OVERLAY', 'TOO_LARGE', 'ROLE_LIMIT_TOKENS',
                                'ROLE_LIMIT_CHARS', 'FACTS_REFUSED')),
                          (fp, ('FACTS_PLAN_CHANGED', 'FACTS_RUNNING', 'FACTS_DONE', 'NOTHING_TO_DO')),
                          (fr, ('PROSE_CHANGED', 'SCENE_GONE', 'LAYER_CONFLICT', 'SKIP_OUTPUT_LIMIT', 'SKIP_PROTOCOL')), (store, ('CONFLICT', 'UNKNOWN', 'WRONG_VERSION', 'WRONG_PROSE', 'TOO_MANY'))):
        for name in names:
            text = getattr(module, name).format(need=5, have=3)
            assert not any('а' <= c <= 'я' for c in diagnostic(text, 'en').lower()), name
            assert diagnostic(text, 'uk') == text, name


@pytest.mark.req('MEMORY-FACTS')
def test_prose_changed_during_call_keeps_answer_in_attempt(tmp_path):
    repo, story, scenes = book(tmp_path)
    worker, run = start(repo, story, Reader(during={2: lambda: set_prose(repo, repo.get_scene(scenes[2]), 'Інша проза.')}))
    run = drive(worker, run.id)
    assert run.state == 'completed' and skipped(run) == [(scenes[2], fr.PROSE_CHANGED)]
    assert scenes[2] not in repo.get_story(story).memory_facts_heads and len(versions(repo, story)) == 2
    assert repo.list_attempts(story, run.id)[-1].context['memory_facts_events']


@pytest.mark.req('MEMORY-FACTS')
def test_scene_trashed_before_its_turn_is_skipped(tmp_path):
    repo, story, scenes = book(tmp_path)

    def trash():  # the app refuses it while a run is active; a restored copy or a stopped run can still meet it
        with repo.db.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            repo._save_scene(db, repo.get_scene(scenes[2]).model_copy(update={'trashed_at': now()}))
    worker, run = start(repo, story, gateway := Reader(during={0: trash}))
    run = drive(worker, run.id)
    assert run.state == 'completed', run.error
    assert asked(gateway) == scenes[:2] and skipped(run) == [(scenes[2], fr.SCENE_GONE)]


@pytest.mark.req('MEMORY-FACTS')
def test_memory_lost_before_the_turn_is_skipped_without_a_call(tmp_path):
    repo, story, scenes = book(tmp_path)

    def lose():
        with repo.db.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            scene = repo.get_scene(scenes[1])
            repo._save_scene(db, scene.model_copy(update={'heads': {'prose': scene.heads['prose']}}))
    worker, run = start(repo, story, gateway := Reader(during={1: lose}))
    run = drive(worker, run.id)
    assert asked(gateway) == scenes[:2] and skipped(run) == [(scenes[2], fc.NO_PAST)]


@pytest.mark.req('MEMORY-FACTS')
def test_claims_of_own_journal_are_not_saved(tmp_path):
    repo, story, scenes = book(tmp_path, 1)
    worker, run = start(repo, story, Reader())
    drive(worker, run.id)
    prose = repo.get_scene(scenes[0]).heads['prose']
    event, = scene_facts(repo.context_view(story), repo.get_scene(scenes[0])).events
    set_memory(repo, repo.get_scene(scenes[0]), MemoryJournal(schema_version=3, source_prose_ids=[prose], events=[event]), [prose])
    worker, run = start(repo, story, Reader(), 'again', scene_id=scenes[0])
    run = drive(worker, run.id)
    assert run.state == 'completed' and summary(run)['facts'] == 0 and layers(repo, story) == {scenes[0]: []}


@pytest.mark.req('MEMORY-FACTS')
def test_revision_conflict_is_reread_once_then_skipped(tmp_path, monkeypatch):
    from storygen.storage import memory_facts as store
    real, errors = store.publish_memory_facts, [RevisionConflict('конфлікт')] * 3

    def publish(*args):
        if errors:
            raise errors.pop()
        return real(*args)
    monkeypatch.setattr(store, 'publish_memory_facts', publish)
    repo, story, scenes = book(tmp_path)
    worker, run = start(repo, story, gateway := Reader())
    run = drive(worker, run.id)
    assert skipped(run) == [(scenes[0], fr.LAYER_CONFLICT)] and asked(gateway) == scenes
    assert set(layers(repo, story)) == set(scenes[1:])


@pytest.mark.req('MEMORY-FACTS')
def test_old_fingerprint_is_409_and_changed_plan_fails_at_start(tmp_path):
    repo, story, scenes = book(tmp_path)
    old = facts_plan(repo, story)['plan_fingerprint']
    worker, queued = start(repo, story, gateway := Reader())
    set_prose(repo, repo.get_scene(scenes[2]), 'Інша проза.')
    run = drive(worker, queued.id)
    assert (run.state, run.error, run.checkpoint) == ('failed', FACTS_PLAN_CHANGED, None) and gateway.contexts == []
    with pytest.raises(RevisionConflict, match=FACTS_PLAN_CHANGED):
        worker.enqueue(RunRequest(story_id=story, mode='memory_facts', memory_facts_plan_fingerprint=old), 'r2')


@pytest.mark.req('MEMORY-FACTS')
def test_second_run_and_active_rebuild_memory_are_409(tmp_path):
    repo, story, scenes = book(tmp_path)
    worker, first = start(repo, story, Reader())
    with pytest.raises(RevisionConflict, match=FACTS_RUNNING):
        worker.enqueue(RunRequest(story_id=story, mode='memory_facts', scene_id=scenes[0]), 'r2')
    worker.cancel(first.id)
    repo.enqueue_run(Run(id='build', story_id=story, request_id='build', tasks=[],
                         request=RunRequest(story_id=story, scene_id=scenes[0], mode='rebuild_memory')))
    with pytest.raises(RevisionConflict, match=MEMORY_BUILD_RUNNING):
        worker.enqueue(RunRequest(story_id=story, mode='memory_facts'), 'r3')


@pytest.mark.req('MEMORY-FACTS')
def test_rebuild_memory_is_not_blocked_by_this_run(tmp_path):
    repo, story, scenes = book(tmp_path)
    set_role(repo, story, repo_role(), 'memory')
    worker, _ = start(repo, story, Reader())
    run = worker.enqueue(RunRequest(story_id=story, scene_id=scenes[0], mode='rebuild_memory'), 'build')
    assert run.state == 'queued'


def repo_role():
    from tests.characters.test_extract_plan import local_role
    return local_role()


@pytest.mark.req('MEMORY-FACTS')
def test_paused_run_does_not_block_but_resume_checks(tmp_path):
    repo, story, _ = book(tmp_path)
    worker, first = start(repo, story, Reader())
    worker.pause(first.id)
    worker.enqueue(RunRequest(story_id=story, mode='memory_facts'), 'r2')
    with pytest.raises(RevisionConflict, match=FACTS_RUNNING):
        worker.resume(first.id)


@pytest.mark.req('MEMORY-FACTS')
def test_cancel_publishes_partial_summary(tmp_path):
    repo, story, scenes = book(tmp_path)
    holder = {}
    worker, run = start(repo, story, Reader(during={1: lambda: holder['worker'].cancel(holder['run'])}))
    holder.update(worker=worker, run=run.id)
    run = drive(worker, run.id)
    assert run.state == 'cancelled' and set(layers(repo, story)) == {scenes[0]}
    assert (summary(run)['scenes'], summary(run)['partial'], summary(run)['skipped']) == (1, True, [])
    assert run.warning is None
    with pytest.raises(ValueError, match=FACTS_DONE):
        worker.resume(run.id)


@pytest.mark.req('MEMORY-FACTS')
def test_pause_and_resume(tmp_path):
    repo, story, scenes = cloud_book(tmp_path)
    holder = {}
    worker, run = start(repo, story, gateway := Reader(during={0: lambda: holder['worker'].pause(holder['run'])}))
    holder.update(worker=worker, run=run.id)
    run = drive(worker, run.id)
    assert run.state == 'paused' and run.checkpoint['phase'] == 'reading' and run.checkpoint['pending'] == scenes[1:]
    left = worker.run_readiness(run.id)
    assert left['calls'] == 5 and left['cost']['total_usd'] == '0.2100'  # what is left of the bound priced at start
    worker.resume(run.id)
    run = drive(worker, run.id)
    assert run.state == 'completed' and asked(gateway) == scenes


@pytest.mark.req('MEMORY-FACTS')
def test_cancel_of_a_paused_or_failed_run_publishes_the_summary(tmp_path):
    repo, story, scenes = book(tmp_path)
    worker, run = start(repo, story, Reader(AUTO, PROVIDER_DOWN))
    drive(worker, run.id)
    run = worker.cancel(run.id)
    assert run.state == 'cancelled' and (summary(run)['scenes'], summary(run)['partial'], summary(run)['calls']) == (1, True, 2)


@pytest.mark.req('MEMORY-FACTS')
def test_done_run_cannot_resume(tmp_path):
    repo, story, _ = book(tmp_path, 1)
    worker, run = start(repo, story, Reader())
    drive(worker, run.id)
    with pytest.raises(ValueError):
        worker.resume(run.id)


@pytest.mark.parametrize('mode', ['chat', 'obscura', 'author'])
@pytest.mark.req('MEMORY-FACTS')
def test_all_writing_modes(tmp_path, mode):
    repo, story, scenes = book(tmp_path, 1)
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        repo._save_story(db, repo._active_story(db, story).model_copy(update={'writing_mode': mode}))
    worker, run = start(repo, story, Reader())
    assert drive(worker, run.id).state == 'completed' and set(layers(repo, story)) == set(scenes)


@pytest.mark.parametrize('error', [BudgetError('Ліміт бюджету вичерпано'), ModelPolicyBlocked('Немає згоди', 'consent')], ids=['budget', 'policy'])
@pytest.mark.req('MEMORY-FACTS')
def test_budget_refusal_and_policy_block_are_failed_and_resumable(tmp_path, error):
    repo, story, scenes = book(tmp_path)
    worker, run = start(repo, story, Reader(error))
    run = drive(worker, run.id)
    assert (run.state, run.error, run.checkpoint['calls']) == ('failed', str(error), 0)
    worker.resume(run.id)
    assert drive(worker, run.id).state == 'completed'


@pytest.mark.parametrize('reply', [FILTERED, REFUSED], ids=['content_filter', 'words'])
@pytest.mark.req('MEMORY-FACTS')
def test_a_refusal_fails_the_run_resumable(tmp_path, reply):
    repo, story, scenes = book(tmp_path)
    worker, run = start(repo, story, Reader(reply))
    run = drive(worker, run.id)
    assert (run.state, run.error) == ('failed', fc.FACTS_REFUSED)
    assert run.checkpoint['pending'] == scenes and run.checkpoint['calls'] == 1


@pytest.mark.req('MEMORY-FACTS')
def test_bridge_starts_it_only_with_the_shown_plan(tmp_path):
    from storygen.web.bridge_marker import BRIDGE_HEADER
    app = create_app(AppSettings(data_dir=tmp_path / 'data', env_file=tmp_path / 'absent.env'))
    repo, story, _ = book(tmp_path, repo=app.state.repo)
    client = TestClient(app, base_url='http://127.0.0.1')
    body = {'story_id': story, 'mode': 'memory_facts', 'memory_facts_plan_fingerprint': facts_plan(repo, story)['plan_fingerprint']}
    send = lambda request: client.post('/api/runs', json={'request_id': 'r', 'request': request}, headers={BRIDGE_HEADER: 'mcp'})
    assert send({k: v for k, v in body.items() if 'fingerprint' not in k}).status_code == 409 and repo.list_runs(story) == []
    assert send(body).status_code == 200 and len(repo.list_runs(story)) == 1


def untouched(repo, story):
    """Everything of Ф2: scenes with their heads and revisions, journal texts and the verdict rows."""
    with repo.db.connection() as db:
        tables = [row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        verdicts = [line for line in db.iterdump() if 'link_verdict:' in line]
    assert tables
    scenes = repo.list_scenes(story)
    return [(s.model_dump(), repo.read_text(s.heads['memory'])) for s in scenes], verdicts


@pytest.mark.parametrize('one', [False, True], ids=['book', 'scene'])
@pytest.mark.req('MEMORY-FACTS')
def test_run_writes_only_the_layer(tmp_path, one):
    repo, story, scenes = book(tmp_path)
    before, kinds = untouched(repo, story), {v.id for v in repo.context_view(story).versions.values()}
    item = repo.get_story(story)
    assert before[1]
    worker, run = start(repo, story, Reader(), scene_id=scenes[1] if one else None)
    assert drive(worker, run.id).state == 'completed'
    assert untouched(repo, story) == before
    new = [v for v in repo.context_view(story).versions.values() if v.id not in kinds]
    assert {v.kind for v in new} == {'memory_facts'}
    after = repo.get_story(story)
    changed = {k for k in type(after).model_fields if getattr(after, k) != getattr(item, k)}
    assert changed == {'memory_facts_heads', 'revision'}
    assert json.dumps(sorted(after.memory_facts_heads)) == json.dumps(sorted([scenes[1]] if one else scenes))
