"""MEMORY-002-S23: a blank `changed` value of `carried` or `company` becomes a fixed word of the story language."""
import copy
import json

import pytest

from storygen.memory.journal import parse_memory_result, replay_memory
from storygen.memory.violations import MemoryViolations
from storygen.memory.wire_v4 import check_v4, empty_slot_warnings, fill_empty_slots
from storygen.memory.wire_v5 import check_v5
from storygen.web.localization import diagnostic
from tests.memory.test_wire_v4 import BOUNDS, CARRIED, PREV, PROSE, answer, core, dec, new
from tests.memory.test_wire_v5 import v5, vcore

CARRIED_WARNING = 'Пам’ять: модель не назвала нове значення слота «при собі»; записано «нічого».'
COMPANY_WARNING = 'Пам’ять: модель не назвала нове значення слота «з ким»; записано «нікого».'


def parse(data, wire, warnings=None, language='uk'):
    return parse_memory_result(json.dumps(data, ensure_ascii=False), PREV, 'p2', PROSE, 'evidence_delta', ['h'],
        warnings=warnings, wire_version=wire, bounds=BOUNDS, language=language)


def violations(data, wire):
    with pytest.raises(MemoryViolations) as error:
        parse(data, wire)
    return [tuple(v) for v in error.value.violations]


def emptied():
    return core(carried=dec('changed', '', ['f000002']), company=dec('changed', ' \n', ['f000003']))


def test_fill_writes_the_word_of_each_slot():
    data = answer(emptied())
    original = copy.deepcopy(data)
    filled, slots = fill_empty_slots(data, BOUNDS, 'uk')
    assert (filled['core']['h']['carried']['text'], filled['core']['h']['company']['text']) == ('нічого', 'нікого')
    assert slots == ['carried', 'company']
    assert data == original


def test_fill_uses_english_words_for_an_english_story():
    filled, slots = fill_empty_slots(answer(emptied()), BOUNDS, 'en')
    assert (filled['core']['h']['carried']['text'], filled['core']['h']['company']['text']) == ('nothing', 'no one')
    assert slots == ['carried', 'company']


@pytest.mark.parametrize('slots', [
    {'carried': dec('changed', 'Ключ', ['f000002'])},
    {'clothing': dec('changed', '', ['f000001'])},
    {'location': dec('changed', '', ['f000001'])},
    {'body': dec('changed', '', ['f000001'])},
    {'carried': dec('unknown', '', [])},
    {'company': dec('unchanged', '', [])},
    {'carried': {'status': 'changed', 'text': None, 'evidence_ids': ['f000002'], 'reason': ''}},
    {'company': {'status': 'changed', 'evidence_ids': ['f000002'], 'reason': ''}},
    {'carried': 'не об’єкт'},
])
def test_fill_leaves_other_decisions_for_the_check(slots):
    data = answer(core(**slots))
    assert fill_empty_slots(data, BOUNDS, 'uk') == (data, [])


def test_fill_leaves_malformed_answers():
    broken = answer()
    broken['core'] = 'не об’єкт'
    assert fill_empty_slots(broken, BOUNDS, 'uk') == (broken, [])
    stranger = answer(core_={'x': {'carried': dec('changed', '', ['f000002'])}})
    assert fill_empty_slots(stranger, BOUNDS, 'uk') == (stranger, [])
    assert fill_empty_slots('не об’єкт', BOUNDS, 'uk') == ('не об’єкт', [])


def test_warnings_name_the_slot_and_the_word():
    assert empty_slot_warnings(['carried', 'company'], 'uk') == [CARRIED_WARNING, COMPANY_WARNING]
    assert empty_slot_warnings([], 'uk') == []


@pytest.mark.req('MEMORY-002')
def test_v4_blank_carried_and_company_are_written_as_words():
    warnings = []
    journal = parse(answer(emptied()), 4, warnings)
    assert [(e.operation, e.slot, e.text, e.quote) for e in new(journal)] == [
        ('update', 'carried', 'нічого', 'У кишені ключ.'), ('add', 'company', 'нікого', 'Стукав сусід.')]
    assert replay_memory(journal)[CARRIED.claim_id].text == 'нічого'
    assert warnings == [CARRIED_WARNING, COMPANY_WARNING]


@pytest.mark.req('MEMORY-002')
def test_v5_blank_carried_and_company_are_written_as_words():
    warnings = []
    data = v5(vcore(carried=dec('changed', '', ['f000002']), company=dec('changed', '', ['f000003'])))
    journal = parse(data, 5, warnings)
    assert [(e.operation, e.slot, e.text) for e in new(journal)] == [('update', 'carried', 'нічого'), ('add', 'company', 'нікого')]
    assert warnings == [CARRIED_WARNING, COMPANY_WARNING]


@pytest.mark.req('MEMORY-002')
def test_v5_english_story_gets_english_words():
    warnings = []
    data = v5(vcore(carried=dec('changed', '', ['f000002']), company=dec('changed', '', ['f000003'])))
    journal = parse(data, 5, warnings, language='en')
    assert [(e.slot, e.text) for e in new(journal)] == [('carried', 'nothing'), ('company', 'no one')]
    assert warnings == ['Пам’ять: модель не назвала нове значення слота «при собі»; записано «nothing».',
        'Пам’ять: модель не назвала нове значення слота «з ким»; записано «no one».']


def test_blank_clothing_stays_a_schema_violation():
    assert violations(v5(vcore(clothing=dec('changed', '', ['f000001']))), 5) == [('core[0]', 'schema')]


def test_filled_slot_is_still_checked_for_evidence():
    assert violations(v5(vcore(carried=dec('changed', '', []))), 5) == [('core[1]', 'evidence_count')]
    assert violations(v5(vcore(company=dec('changed', '', ['f000099']))), 5) == [('core[4]', 'evidence_unknown')]


def test_strict_checks_still_refuse_a_blank_value():
    data = v5(vcore(carried=dec('changed', '', ['f000002'])))
    assert check_v5(data, PREV, BOUNDS) == ([('core[1]', 'schema')], False)
    assert check_v5(data, PREV, BOUNDS, trimmed=[]) == ([], False)
    v4 = answer(core(carried=dec('changed', '', ['f000002'])))
    assert [tuple(v) for v in check_v4(v4, PREV, BOUNDS)] == [('core.h.carried', 'schema')]


def test_check_v5_reports_the_filled_slots():
    filled = []
    data = v5(vcore(company=dec('changed', '', ['f000003'])))
    assert check_v5(data, PREV, BOUNDS, trimmed=[], filled=filled) == ([], False)
    assert filled == ['company']


def test_warning_is_translated_for_an_english_locale():
    assert diagnostic(CARRIED_WARNING, 'en') == 'Memory: the model gave no new value for the slot «при собі»; wrote «нічого».'
