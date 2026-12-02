"""MEMORY-FACTS-S03: the prompt of the stable-facts pass equals the measured one; reading of its answer (neutral texts)."""
import json

import pytest

from storygen.language import load_prompt
from storygen.memory.facts_pass import ANCHORS, RULES, kept_facts, parse_pass_answer, pass_id, pass_system
from storygen.memory.journal import MemoryJournal, _add_event
from storygen.memory.violations import MemoryViolations
from storygen.memory.wire_v4 import schema_bounds_v4
from storygen.memory.wire_v5 import check_v5
from tests.memory.wire_helpers import v5_response

OLD = 'Анна шукає ключ.'
PROSE = 'Том — брат Анни. Млин стоїть у Фордгемі.\n\nКлюч знайшовся.'
PAST = MemoryJournal(schema_version=3, source_prose_ids=['p1'],
                     events=[_add_event('open_threads', 'Де ключ', 'p1', OLD, 0)])
BOUNDS = schema_bounds_v4(PAST, PROSE, [], [], {})
THREAD = PAST.events[0].claim_id


def add(text, category='facts', fragment='f000001'):
    return {'category': category, 'text': text, 'evidence_ids': [fragment], 'entity_ids': []}


def thread(status='open', resolution='', evidence=()):
    return {'claim_id': THREAD, 'status': status, 'resolution': resolution, 'evidence_ids': list(evidence)}


def answer(*adds, threads=None):
    return v5_response(threads=threads or [thread()], add=adds)


def parse(raw):
    return parse_pass_answer(raw, PAST, 'p2', PROSE, {'p1': OLD}, BOUNDS, scene_id='s2')


@pytest.mark.req('MEMORY-FACTS')
def test_english_pass_is_the_bench_pass():
    from continuity_bench import fact_pass as bench
    assert pass_id('en') == bench.pass_id() == '7e947b99ce99'
    base = load_prompt('memory_delta_v5', 'en')
    assert pass_system(base, 'en') == bench.pass_system(base)


@pytest.mark.parametrize('language', ['uk', 'en'])
@pytest.mark.req('MEMORY-FACTS')
def test_anchors_occur_once_and_are_replaced(language):
    base = load_prompt('memory_delta_v5', language)
    system = pass_system(base, language)
    for anchor in ANCHORS[language]:
        assert base.count(anchor) == 1 and anchor not in system
    for rule in RULES[language]:
        assert system.count(rule) == 1
    with pytest.raises(ValueError, match='не має рядка'):
        pass_system('Власний промпт', language)


@pytest.mark.req('MEMORY-FACTS')
def test_eight_facts_pass_nine_rejected():
    assert len(parse(answer(*(add(f'Факт {n}') for n in range(8))))) == 8
    with pytest.raises(MemoryViolations) as error:
        parse(answer(*(add(f'Факт {n}') for n in range(9))))
    assert 'add_limit' in json.dumps(error.value.payload())


@pytest.mark.req('MEMORY-FACTS')
def test_other_violations_still_reject():
    for raw in (answer(add('Факт', fragment='f000099')), answer(*(add(f'Подія {n}', 'timeline') for n in range(4))),
                answer(*(add(f'Факт {n}') for n in range(5)), add('Подія', fragment='f000099'))):
        with pytest.raises(MemoryViolations):
            parse(raw)
    for raw in ('не JSON', '[]', '{"schema_version":5}'):
        with pytest.raises(ValueError):
            parse(raw)


@pytest.mark.req('MEMORY-FACTS')
def test_timeline_and_thread_resolution_are_dropped():
    events = parse(answer(add('Том — брат Анни'), add('Ключ знайшли', 'timeline'),
                          threads=[thread('closed', 'Ключ знайшовся', ['f000001'])]))
    assert [(e.category, e.text) for e in events] == [('facts', 'Том — брат Анни')]


@pytest.mark.req('MEMORY-FACTS')
def test_fenced_json_is_read():
    assert [e.text for e in parse('```json\n' + answer(add('Том — брат')) + '\n```')] == ['Том — брат']


@pytest.mark.req('MEMORY-FACTS')
def test_quotes_are_fragments_of_prose():
    event, = parse(answer(add('Том — брат')))
    assert event.quote in PROSE and event.source_version_id == 'p2'


@pytest.mark.req('MEMORY-FACTS')
def test_repeated_text_kept_once_per_answer_item():
    events = [_add_event('facts', 'Факт', 'p2', 'Том', n) for n in range(2)]
    assert kept_facts(events, {'add': [add('Факт')]}) == events[:1]


@pytest.mark.req('MEMORY-FACTS')
def test_kept_facts_equals_the_bench():
    from continuity_bench.fact_pass import kept_facts as bench
    data = {'add': [add('A'), add('B', 'timeline'), add('C'), add('C')]}
    events = [_add_event(c, t, 'p2', 'Том', n) for n, (c, t) in enumerate(
        [('facts', 'A'), ('timeline', 'B'), ('facts', 'B'), ('facts', 'C'), ('facts', 'C'), ('facts', 'C')])]
    assert kept_facts(events, data) == bench(events, json.dumps(data))


@pytest.mark.req('MEMORY-FACTS')
def test_shared_check_v5_is_untouched():
    parse(answer(*(add(f'Факт {n}') for n in range(8))))
    found, _ = check_v5(json.loads(answer(*(add(f'Факт {n}') for n in range(4)))), PAST, BOUNDS)
    assert [v.code for v in found] == ['add_limit']
