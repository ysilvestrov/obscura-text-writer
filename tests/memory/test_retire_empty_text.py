"""MEMORY-002-S21: a state retire with a blank text closes the state with its own text instead of failing the answer."""
import copy
import json

import pytest

from storygen.memory.journal import parse_memory_result, replay_memory
from storygen.memory.violations import MemoryViolations
from storygen.memory.wire_v4 import check_v4, fill_retire_text
from storygen.memory.wire_v5 import check_v5
from tests.memory.test_wire_v4 import BOUNDS, CLOTH, MOOD, PREV, PROSE, answer, chg, new
from tests.memory.test_wire_v5 import v5, vchg


def parse(data, wire, warnings=None):
    return parse_memory_result(json.dumps(data, ensure_ascii=False), PREV, 'p2', PROSE, 'evidence_delta', ['h'],
        warnings=warnings, wire_version=wire, bounds=BOUNDS)


def violations(data, wire):
    with pytest.raises(MemoryViolations) as error:
        parse(data, wire)
    return [tuple(v) for v in error.value.violations]


def test_fill_takes_the_text_of_the_retired_state():
    data = answer(character_states_retire=[chg(MOOD.claim_id, '', ['f000004'])])
    original = copy.deepcopy(data)
    filled = fill_retire_text(data, PREV, BOUNDS)
    assert filled['character_states']['retire'] == [chg(MOOD.claim_id, 'Сутінки', ['f000004'])]
    assert data == original


def test_fill_treats_whitespace_as_blank():
    data = answer(character_states_retire=[chg(MOOD.claim_id, ' \n\t', ['f000004'])])
    assert fill_retire_text(data, PREV, BOUNDS)['character_states']['retire'][0]['text'] == 'Сутінки'


def test_fill_keeps_a_written_text():
    data = answer(character_states_retire=[chg(MOOD.claim_id, 'Ранок', ['f000004'])])
    assert fill_retire_text(data, PREV, BOUNDS) is data


@pytest.mark.parametrize('element', [
    {'claim_id': MOOD.claim_id, 'evidence_ids': ['f000004']},
    {'claim_id': MOOD.claim_id, 'text': None, 'evidence_ids': ['f000004']},
    {'claim_id': 'mc_невідомий', 'text': '', 'evidence_ids': ['f000004']},
    {'claim_id': CLOTH.claim_id, 'text': '', 'evidence_ids': ['f000004']},
    'не об’єкт',
])
def test_fill_leaves_other_elements_for_the_check(element):
    data = answer(character_states_retire=[element])
    assert fill_retire_text(data, PREV, BOUNDS) is data


def test_fill_leaves_update_and_malformed_answers():
    data = answer(character_states_update=[chg(MOOD.claim_id, '', ['f000004'])])
    assert fill_retire_text(data, PREV, BOUNDS) is data
    broken = answer()
    broken['character_states'] = 'не об’єкт'
    assert fill_retire_text(broken, PREV, BOUNDS) is broken
    assert fill_retire_text('не об’єкт', PREV, BOUNDS) == 'не об’єкт'


@pytest.mark.req('MEMORY-002')
def test_v4_retire_without_text_closes_the_state_with_its_text():
    warnings = []
    journal = parse(answer(character_states_retire=[chg(MOOD.claim_id, '', ['f000004'])]), 4, warnings)
    assert [(e.operation, e.claim_id, e.text, e.quote) for e in new(journal)] == [('retire', MOOD.claim_id, 'Сутінки', 'Надворі ніч.')]
    assert MOOD.claim_id not in replay_memory(journal)
    assert warnings == []


@pytest.mark.req('MEMORY-002')
def test_v5_retire_without_text_closes_the_state_with_its_text():
    warnings = []
    journal = parse(v5(change=[vchg('retire', MOOD.claim_id, '', ['f000004'])]), 5, warnings)
    assert [(e.operation, e.claim_id, e.text, e.quote) for e in new(journal)] == [('retire', MOOD.claim_id, 'Сутінки', 'Надворі ніч.')]
    assert warnings == []


def test_v5_update_without_text_stays_a_schema_violation():
    assert violations(v5(change=[vchg('update', MOOD.claim_id, '', ['f000004'])]), 5) == [('change[0]', 'schema')]


def test_v5_retire_of_an_unknown_state_without_text_stays_a_schema_violation():
    assert violations(v5(change=[vchg('retire', CLOTH.claim_id, '', ['f000004'])]), 5) == [('change[0]', 'schema')]


def test_v4_retire_of_an_unknown_state_without_text_stays_a_schema_violation():
    data = answer(character_states_retire=[chg('mc_невідомий', '', ['f000004'])])
    assert violations(data, 4) == [('character_states.retire[0]', 'schema')]


def test_strict_checks_still_refuse_a_blank_retire():
    data = v5(change=[vchg('retire', MOOD.claim_id, '', ['f000004'])])
    assert check_v5(data, PREV, BOUNDS) == ([('change[0]', 'schema')], False)
    assert check_v5(data, PREV, BOUNDS, trimmed=[]) == ([], False)
    v4 = answer(character_states_retire=[chg(MOOD.claim_id, '', ['f000004'])])
    assert [tuple(v) for v in check_v4(v4, PREV, BOUNDS)] == [('character_states.retire[0]', 'schema')]


def test_filled_retire_is_still_checked_for_evidence_and_twice():
    data = v5(change=[vchg('retire', MOOD.claim_id, '', ['f000099'])])
    assert violations(data, 5) == [('change[0]', 'evidence_unknown')]
    twice = v5(change=[vchg('update', MOOD.claim_id, 'Ніч', ['f000004']), vchg('retire', MOOD.claim_id, '', ['f000004'])])
    assert violations(twice, 5) == [('$', 'target_twice')]
