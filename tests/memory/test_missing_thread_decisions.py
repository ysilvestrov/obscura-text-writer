"""MEMORY-002-S24: an active thread the memory answer says nothing about stays open, with one author warning (#382)."""
import copy
import json

import pytest

from storygen.application.chat_stages import stage_result, stage_task
from storygen.memory.core import SLOTS
from storygen.memory.core_review import apply_core_review, captured_wire, core_review
from storygen.memory.journal import load_memory, parse_memory_result, replay_memory
from storygen.memory.violations import MemoryViolations
from storygen.memory.wire_v4 import check_v4, fill_open_threads, threads_left_open_warnings
from storygen.memory.wire_v5 import check_v5
from storygen.web.localization import diagnostic
from tests.memory.test_core_review import run_memory, two_scenes
from tests.memory.test_core_review_apply import body, slot_edit, thread_edit
from tests.memory.test_editor_during_carry import CHAT
from tests.memory.test_wire_v4 import BOUNDS, PREV, PROSE, T1, T2, answer, new, padd, tdec
from tests.memory.test_wire_v5 import v5, vadd, vthreads
from tests.memory.wire_helpers import core_unchanged, v4_response, v5_response

ONE = ('Пам’ять: модель не дала рішення про відкриті лінії (1); їх лишено відкритими. '
       'Якщо якась уже розв’язана, закрийте її в панелі «Ядро протагоніста й лінії».')
TWO = ONE.replace('(1)', '(2)')
OPEN = {'status': 'open', 'resolution': '', 'evidence_ids': []}
CLOSED = tdec('closed', 'Стукав сусід', ['f000003'])


def parse(data, wire, warnings=None, bounds=BOUNDS):
    return parse_memory_result(json.dumps(data, ensure_ascii=False), PREV, 'p2', PROSE, 'evidence_delta', ['h'],
        warnings=warnings, wire_version=wire, bounds=bounds)


def violations(data, wire):
    with pytest.raises(MemoryViolations) as error:
        parse(data, wire)
    return [tuple(v) for v in error.value.violations]


@pytest.mark.parametrize('given,filled,count', [
    ({}, {T1.claim_id: OPEN, T2.claim_id: OPEN}, 2),
    ({T1.claim_id: CLOSED}, {T1.claim_id: CLOSED, T2.claim_id: OPEN}, 1),
    ({T1.claim_id: 'не об’єкт'}, {T1.claim_id: 'не об’єкт', T2.claim_id: OPEN}, 1),
    ({T1.claim_id: OPEN, T2.claim_id: CLOSED}, {T1.claim_id: OPEN, T2.claim_id: CLOSED}, 0),
])
def test_fill_adds_only_absent_decisions(given, filled, count):
    data = {**answer(), 'threads': given}
    original = copy.deepcopy(data)
    assert fill_open_threads(data, BOUNDS) == ({**original, 'threads': filled}, count)
    assert data == original


@pytest.mark.parametrize('data', ['не об’єкт', {}, {'threads': None}, {'threads': ['x']}])
def test_fill_leaves_malformed_answers_for_the_check(data):
    assert fill_open_threads(data, BOUNDS) == (data, 0)


def test_fill_does_nothing_without_active_threads():
    assert fill_open_threads({'threads': {}}, {**BOUNDS, 'threads': []}) == ({'threads': {}}, 0)


def test_warning_has_the_count():
    assert (threads_left_open_warnings(0), threads_left_open_warnings(1), threads_left_open_warnings(2)) == ([], [ONE], [TWO])


@pytest.mark.req('MEMORY-002')
@pytest.mark.parametrize('wire,data', [
    (4, answer(threads_={}, facts_add=[padd('Двір порожній.', ['f000004'])])),
    (4, {**answer(facts_add=[padd('Двір порожній.', ['f000004'])]), 'threads': []}),
    (5, v5(threads_=[], add=[vadd('facts', 'Двір порожній.', ['f000004'])])),
])
def test_silence_about_every_thread_keeps_them_open(wire, data):
    warnings = []
    journal = parse(data, wire, warnings)
    assert [(e.category, e.operation, e.text) for e in new(journal)] == [('facts', 'add', 'Двір порожній.')]
    active = replay_memory(journal)
    assert (active[T1.claim_id].text, active[T2.claim_id].text) == (T1.text, T2.text)
    assert warnings == [TWO]


@pytest.mark.req('MEMORY-002')
@pytest.mark.parametrize('wire,data', [
    (4, answer(threads_={T1.claim_id: CLOSED})),
    (5, v5(threads_=[{'claim_id': T1.claim_id, **CLOSED}])),
])
def test_a_given_closure_is_applied_next_to_a_missing_decision(wire, data):
    warnings = []
    active = replay_memory(parse(data, wire, warnings))
    assert T1.claim_id not in active and active[T2.claim_id].text == T2.text
    assert warnings == [ONE]


def test_wrong_decisions_are_still_refused():
    first = vthreads()[0]
    assert violations(v5(threads_=[first, first]), 5) == [('threads[1]', 'schema')]
    assert violations(v5(threads_=[{**first, 'claim_id': 'mc_zzz'}]), 5) == [('threads[0]', 'schema')]
    assert violations(v5(threads_=[{**first, **tdec('closed', 'Стукав сусід')}]), 5) == [('threads[0]', 'evidence_count')]
    assert violations(answer(threads_={'mc_zzz': tdec()}), 4) == [('threads', 'schema')]


def test_no_warning_when_the_scene_has_no_active_threads():
    warnings = []
    parse(v5(threads_=[]), 5, warnings, {**BOUNDS, 'threads': []})
    assert warnings == []


def test_strict_checks_still_refuse_a_missing_decision():
    missing = [(f'threads.{T1.claim_id}', 'schema'), (f'threads.{T2.claim_id}', 'schema')]
    assert [tuple(v) for v in check_v4(answer(threads_={}), PREV, BOUNDS)] == missing
    assert [tuple(v) for v in check_v5(v5(threads_=[]), PREV, BOUNDS)[0]] == missing
    assert [tuple(v) for v in check_v5(v5(threads_=[]), PREV, BOUNDS, trimmed=[])[0]] == missing


def test_check_v5_reports_how_many_threads_it_left_open():
    undecided = []
    assert check_v5(v5(threads_=[]), PREV, BOUNDS, undecided=undecided) == ([], False)
    assert check_v5(v5(), PREV, BOUNDS, undecided=undecided) == ([], False)
    assert undecided == [2]


def test_warning_is_translated_for_an_english_locale():
    assert diagnostic(TWO, 'en') == ('Memory: the model gave no decision on open threads (2); they stay open. '
        'If one is already resolved, close it in the “Protagonist core and threads” panel.')


UNCHANGED = [{'character_id': 'A', 'slot': s.name, 'status': 'unchanged', 'text': '', 'evidence_ids': [], 'reason': ''} for s in SLOTS]


@pytest.mark.req('MEMORY-002')
@pytest.mark.parametrize('raw', [v4_response(core_unchanged('A')), v5_response(UNCHANGED)])
def test_the_author_closes_a_thread_left_open_by_the_memory_stage(tmp_path, raw):
    repo, _, _, scene, _, claims = two_scenes(tmp_path)
    attempt = run_memory(repo, scene, raw)
    assert attempt.context['memory_warnings'] == [ONE]
    wire, _ = captured_wire(repo, repo.get_scene(scene.id).heads['memory'])
    assert wire['threads'] == {claims['thread'].claim_id: OPEN}
    review = core_review(repo, scene.id)
    assert (review['has_wire'], [(t['status'], t['text']) for t in review['threads']]) == (True, [('open', 'Хто стукав?')])
    apply_core_review(repo, scene.id, body(repo.get_scene(scene.id),
        thread_edit(claims['thread'].claim_id, 'close', 'Стукав сусід', 'Стукав сусід.')))
    head = replay_memory(load_memory(repo.read_text(repo.get_scene(scene.id).heads['memory'])))
    assert claims['thread'].claim_id not in head
    assert [c.text for c in head.values() if c.category == 'facts'] == ['Стукав сусід']


@pytest.mark.req('MEMORY-002')
def test_another_author_edit_keeps_the_silent_thread_open(tmp_path):
    repo, _, _, scene, _, claims = two_scenes(tmp_path)
    run_memory(repo, scene, v5_response(UNCHANGED))
    apply_core_review(repo, scene.id, body(repo.get_scene(scene.id),
        slot_edit('clothing', 'set', 'Пальто', 'Анна вдягла пальто.')))
    head = replay_memory(load_memory(repo.read_text(repo.get_scene(scene.id).heads['memory'])))
    assert (head[claims['cloth'].claim_id].text, head[claims['thread'].claim_id].text) == ('Пальто', 'Хто стукав?')


@pytest.mark.req('MEMORY-002')
def test_a_chat_answer_silent_about_threads_is_accepted_with_the_warning(tmp_path):
    repo, _, _, scene, _, claims = two_scenes(tmp_path)
    task = stage_task(repo, scene.id, 'memory')
    result = stage_result(repo, scene.id, 'memory', task['task_fingerprint'], v5_response(UNCHANGED), CHAT)
    assert result['warnings'] == [ONE]
    head = replay_memory(load_memory(repo.read_text(repo.get_scene(scene.id).heads['memory'])))
    assert head[claims['thread'].claim_id].text == 'Хто стукав?'
