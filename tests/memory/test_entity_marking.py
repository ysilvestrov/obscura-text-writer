"""MEMORY-ENTITIES-S08: the pure core of entity marking: catalogue and record texts, the response contract, short IDs, groups."""
import pytest

from storygen.memory.entity_marking import (
    MARK_PROTOCOL, Catalogue, EntityRecord, catalogue_text, parse_entity_response, plan_entity_groups, records_text,
    resolve_answers,
)

CAT = Catalogue(cards=(('card-ola', 'Оля', ('Ольга',)), ('card-petro', 'Петро', ())), locations=(('loc-1', 'Маяк / ліхтарна'),))


def R(cid, cat='facts', p=True, l=True, quote='цитата'):
    return EntityRecord(cid, cat, 'текст', quote, 's1', 3, 'v1', p, l)


@pytest.mark.req('MEMORY-ENTITIES')
def test_catalogue_text_uses_short_ids_and_other_names():
    text = catalogue_text(CAT, 'uk')
    assert 'Каталог персонажів:' in text and 'Каталог локацій:' in text
    assert 'c1: Оля; інші імена: Ольга' in text and 'c2: Петро' in text and 'l1: Маяк / ліхтарна' in text
    assert 'c2: Петро;' not in text and 'card-ola' not in text
    english = catalogue_text(CAT, 'en')
    assert 'Character catalogue:' in english and 'Location catalogue:' in english and 'c1: Оля; other names: Ольга' in english
    empty = catalogue_text(Catalogue(cards=(), locations=()), 'uk')
    assert empty.count('(порожньо)') == 2
    assert catalogue_text(Catalogue(cards=(), locations=()), 'en').count('(empty)') == 2


@pytest.mark.req('MEMORY-ENTITIES')
def test_catalogue_numbers_follow_the_order():
    assert CAT.card_numbers() == {'c1': 'card-ola', 'c2': 'card-petro'} and CAT.location_numbers() == {'l1': 'loc-1'}
    assert Catalogue.from_json(CAT.to_json()) == CAT


@pytest.mark.req('MEMORY-ENTITIES')
def test_records_text_names_what_is_needed():
    text = records_text([R('a', p=False)], 'uk')
    assert text.startswith('r1 [факт, сцена 3; потрібно: локації]: текст — «цитата»')
    both = records_text([R('a'), R('b', 'timeline', l=False, quote=None)], 'en').splitlines()
    assert both[0] == 'r1 [fact, scene 3; needed: participants, locations]: текст — «цитата»'
    assert both[1] == 'r2 [timeline, scene 3; needed: participants]: текст'


@pytest.mark.req('MEMORY-ENTITIES')
def test_record_json_round_trip():
    record = R('a', 'open_threads', p=False)
    assert EntityRecord.from_json(record.to_json()) == record


@pytest.mark.req('MEMORY-ENTITIES')
def test_resolve_maps_short_ids_and_drops_unknown_and_unasked():
    response = parse_entity_response('{"records":[{"record":"R1","participants":["c2","c9","c2"],"locations":["l1"]},'
                                     '{"record":"r7","participants":["c1"]}]}')
    assert resolve_answers(response, [R('a', l=False)], CAT) == {'a': (['card-petro'], [])}


@pytest.mark.req('MEMORY-ENTITIES')
def test_resolve_keeps_order_and_leaves_unanswered_records_out():
    response = parse_entity_response('{"records":[{"record":"r2","participants":["C2","c1"],"locations":["L1","l1"]}]}')
    assert resolve_answers(response, [R('a'), R('b')], CAT) == {'b': (['card-petro', 'card-ola'], ['loc-1'])}


@pytest.mark.req('MEMORY-ENTITIES')
def test_state_never_gets_participants():
    response = parse_entity_response('{"records":[{"record":"r1","participants":["c1"],"locations":["l1"]}]}')
    assert resolve_answers(response, [R('s', 'character_states', p=False)], CAT) == {'s': ([], ['loc-1'])}
    assert resolve_answers(response, [R('s', 'character_states', p=True)], CAT) == {'s': ([], ['loc-1'])}


@pytest.mark.req('MEMORY-ENTITIES')
@pytest.mark.parametrize('text', ['[]', '{"records":[{"record":"r1","extra":1}]}', 'не json', '{"records":[{"participants":["c1"]}]}',
                                  '{"records":[{"record":"r1","participants":' + str(['c1'] * 51).replace("'", '"') + '}]}'])
def test_structural_error_is_a_protocol_failure(text):
    with pytest.raises(ValueError, match=MARK_PROTOCOL):
        parse_entity_response(text)


@pytest.mark.req('MEMORY-ENTITIES')
def test_fenced_reply_is_unwrapped_like_sibling_stages():
    body = '{"records":[{"record":"r1","participants":["c1"]}]}'
    response = parse_entity_response('```json\n' + body + '\n```')
    assert resolve_answers(response, [R('a')], CAT) == {'a': (['card-ola'], [])}


@pytest.mark.req('MEMORY-ENTITIES')
@pytest.mark.parametrize('text', [
    'Ось розмітка:\n```json\n{"records":[]}\n```', '```json\n{"records":[]}\n``` Готово.',
    '{"records":[],"records":[]}', '{"records":[{"record":"r1","record":"r2"}]}',
    '{"records":[{"record":"r1","participants":[NaN]}]}'])
def test_envelope_duplicates_and_constants_are_protocol_failures(text):
    with pytest.raises(ValueError, match=MARK_PROTOCOL):
        parse_entity_response(text)


@pytest.mark.req('MEMORY-ENTITIES')
def test_groups_are_greedy_capped_and_unfit_alone_is_reported():
    records = [R(str(i)) for i in range(5)]
    groups, unfit = plan_entity_groups(records, lambda g: len(g) <= 2 and g[0].claim_id != '4', max_records=60)
    assert [[r.claim_id for r in g] for g in groups] == [['0', '1'], ['2', '3']] and [r.claim_id for r in unfit] == ['4']
    assert len(plan_entity_groups([R(str(i)) for i in range(61)], lambda g: True)[0][0]) == 60


@pytest.mark.req('MEMORY-ENTITIES')
@pytest.mark.parametrize('language, owner, line', [
    ('uk', 'Оля', 'r1 [стан, сцена 3; потрібно: локації]: Оля · місце: Маяк — «цитата»'),
    ('en', 'Оля', 'r1 [state, scene 3; needed: locations]: Оля · location: Маяк — «цитата»'),
    ('uk', None, 'r1 [стан, сцена 3; потрібно: локації]: місце: Маяк — «цитата»'),
])
def test_records_text_labels_a_constant_field(language, owner, line):
    record = EntityRecord('a', 'character_states', 'Маяк', 'цитата', 's1', 3, 'v1', False, True, slot='location', owner=owner)
    assert records_text([record], language) == line
    assert EntityRecord.from_json(record.to_json()) == record


@pytest.mark.req('MEMORY-ENTITIES')
def test_record_saved_without_the_field_is_read():
    old = R('a').to_json()
    del old['slot'], old['owner']
    assert EntityRecord.from_json(old) == R('a')
