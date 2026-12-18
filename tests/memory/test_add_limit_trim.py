"""MEMORY-002-S20: extra adds of a category are trimmed to its limit, with a warning, instead of failing the answer."""
import copy
import json

import pytest

from storygen.memory.journal import parse_memory_result
from storygen.memory.violations import MemoryViolations
from storygen.memory.wire_v4 import add_limit_of, add_limit_warnings, check_v4, schema_bounds_v4, trim_adds
from storygen.memory.wire_v5 import check_v5
from tests.memory.test_wire_v4 import BOUNDS, PREV, PROSE, answer, new, padd
from tests.memory.test_wire_v5 import v5, vadd

TL_WARNING = 'Пам’ять: у timeline модель дала більше додавань, ніж дозволено; враховано 3 з 5.'
FACTS_WARNING = 'Пам’ять: у facts модель дала більше додавань, ніж дозволено; враховано 3 з 4.'


def events(prefix, n, ids=('f000001',)):
    return [padd(f'{prefix}{i}', list(ids)) for i in range(n)]


def parse(data, wire, warnings=None, bounds=BOUNDS):
    return parse_memory_result(json.dumps(data, ensure_ascii=False), PREV, 'p2', PROSE, 'evidence_delta', ['h'],
        warnings=warnings, wire_version=wire, bounds=bounds)


def violations(data, wire):
    with pytest.raises(MemoryViolations) as error:
        parse(data, wire)
    return [tuple(v) for v in error.value.violations]


def flashback(fact_limit=None):
    return schema_bounds_v4(PREV, PROSE, ['h'], ['h'], {}, flashback=True, fact_limit=fact_limit)


def test_trim_keeps_the_first_adds_of_each_category_and_reports_them():
    data = answer(facts_add=events('Ф', 4), timeline_add=events('Т', 5))
    original = copy.deepcopy(data)
    trimmed, dropped = trim_adds(data, BOUNDS)
    assert [x['text'] for x in trimmed['facts']['add']] == ['Ф0', 'Ф1', 'Ф2']
    assert [x['text'] for x in trimmed['timeline']['add']] == ['Т0', 'Т1', 'Т2']
    assert dropped == [('facts', 3, 4), ('timeline', 3, 5)]
    assert data == original


def test_trim_at_the_limit_changes_nothing():
    data = answer(facts_add=events('Ф', 3), timeline_add=events('Т', 3))
    assert trim_adds(data, BOUNDS) == (data, [])


def test_trim_leaves_malformed_groups_for_the_check():
    data = answer(timeline_add=events('Т', 5))
    data['timeline']['add'] = 'не список'
    data['facts'] = 'не об’єкт'
    assert trim_adds(data, BOUNDS) == (data, [])
    assert trim_adds('не об’єкт', BOUNDS) == ('не об’єкт', [])


def test_limit_follows_the_check_at_its_edges():
    assert [add_limit_of(c, BOUNDS) for c in ('facts', 'character_states', 'open_threads', 'timeline')] == [3, 3, 3, 3]
    assert (add_limit_of('facts', flashback(10)), add_limit_of('facts', flashback())) == (10, 6)
    assert check_v4(answer(timeline_add=events('Т', 3)), PREV, BOUNDS) == []
    assert [tuple(v) for v in check_v4(answer(timeline_add=events('Т', 4)), PREV, BOUNDS)] == [('timeline.add', 'add_limit')]
    assert check_v4(trim_adds(answer(timeline_add=events('Т', 4)), BOUNDS)[0], PREV, BOUNDS) == []


@pytest.mark.parametrize('limit,given,bounds', [(10, 11, flashback(10)), (6, 7, flashback())])
def test_flashback_trims_to_its_fact_limit(limit, given, bounds):
    data = answer({}, {}, facts_add=events('Ф', given))
    assert [tuple(v) for v in check_v4(data, PREV, bounds)] == [('facts.add', 'add_limit')]
    trimmed, dropped = trim_adds(data, bounds)
    assert (len(trimmed['facts']['add']), dropped) == (limit, [('facts', limit, given)])
    assert check_v4(trimmed, PREV, bounds) == []


def test_warning_text_per_category_in_category_order():
    assert add_limit_warnings([('facts', 3, 4), ('timeline', 3, 5)]) == [FACTS_WARNING, TL_WARNING]
    assert add_limit_warnings([]) == []


def test_english_warning_comes_from_the_catalog():
    from storygen.web.localization import diagnostic
    assert diagnostic(TL_WARNING, 'en') == 'Memory: the model gave more additions to timeline than allowed; kept 3 of 5.'


@pytest.mark.req('MEMORY-002')
def test_v4_answer_with_five_timeline_adds_publishes_the_first_three():
    warnings = []
    journal = parse(answer(timeline_add=events('Т', 5)), 4, warnings)
    assert [(e.category, e.text) for e in new(journal)] == [('timeline', 'Т0'), ('timeline', 'Т1'), ('timeline', 'Т2')]
    assert warnings == [TL_WARNING]


@pytest.mark.req('MEMORY-002')
def test_v5_answer_with_five_timeline_adds_publishes_the_first_three():
    warnings = []
    adds = [vadd('timeline', f'Т{i}', ['f000001']) for i in range(5)] + [vadd('facts', 'Ф', ['f000002'])]
    journal = parse(v5(add=adds), 5, warnings)
    assert [(e.category, e.text) for e in new(journal)] == [('facts', 'Ф'), ('timeline', 'Т0'), ('timeline', 'Т1'), ('timeline', 'Т2')]
    assert warnings == [TL_WARNING]


def test_two_trimmed_categories_give_two_warnings():
    warnings = []
    adds = [vadd('timeline', f'Т{i}', ['f000001']) for i in range(5)] + [vadd('facts', f'Ф{i}', ['f000002']) for i in range(4)]
    parse(v5(add=adds), 5, warnings)
    assert warnings == [FACTS_WARNING, TL_WARNING]


def test_dropped_record_is_not_checked():
    adds = [vadd('timeline', f'Т{i}', ['f000001']) for i in range(3)] + [vadd('timeline', '', ['f000099'])]
    journal = parse(v5(add=adds), 5)
    assert [e.text for e in new(journal)] == ['Т0', 'Т1', 'Т2']
    v4_adds = events('Т', 3) + [padd('', ['f000099'])]
    assert [e.text for e in new(parse(answer(timeline_add=v4_adds), 4))] == ['Т0', 'Т1', 'Т2']


def test_kept_record_is_still_checked_with_its_v5_label():
    adds = [vadd('facts', 'Ф', ['f000001']), vadd('timeline', 'Т0', ['f000001']), vadd('timeline', 'Т1', ['f000099'])]
    adds += [vadd('timeline', f'Т{i}', ['f000001']) for i in range(2, 5)]
    assert violations(v5(add=adds), 5) == [('add[2]', 'evidence_unknown')]


def test_unplaceable_v5_element_is_still_a_schema_violation():
    adds = [vadd('timeline', f'Т{i}', ['f000001']) for i in range(4)] + [vadd('погода', 'Х', ['f000001'])]
    assert violations(v5(add=adds), 5) == [('add[4]', 'schema')]


def test_check_v5_without_trimming_stays_strict():
    adds = [vadd('timeline', f'Т{i}', ['f000001']) for i in range(4)]
    assert check_v5(v5(add=adds), PREV, BOUNDS) == ([('timeline.add', 'add_limit')], False)
    trimmed = []
    assert check_v5(v5(add=adds), PREV, BOUNDS, trimmed=trimmed) == ([], False)
    assert trimmed == [('timeline', 3, 4)]
