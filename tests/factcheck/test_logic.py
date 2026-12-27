"""FACT-CHECK-S01: reading of the answers and the buckets (cases of the probe's test_cards.py)."""
import json

import pytest

from storygen.factcheck import buckets, judging, prompts, tagging
from storygen.factcheck.models import Pair, Record, Tag

TAG = Tag(('Anna',), 'other')


def label(id, entities=(), category='other'):
    return {'id': id, 'entities': list(entities), 'category': category}


def tags(*labels):
    return json.dumps({'labels': list(labels)})


@pytest.mark.req('FACT-CHECK')
def test_tags_need_every_id_once_and_known_categories():
    assert tagging.parse_tags(tags(label('a', [' Anna ', '', 'Anna']), label('b')), ['b', 'a']) == {'a': TAG, 'b': Tag((), 'other')}
    for bad in (tags(label('a')), tags(label('a'), label('a'), label('b')), tags(label('a'), label('c')),
                tags(label('a'), label('b', category='x')), 'not json', '[]', '{"labels": [1, 2]}', tags({'id': 'a'}, label('b')),
                tags(label('a', [1]), label('b')), '{"labels": null}'):
        with pytest.raises(ValueError):
            tagging.parse_tags(bad, ['a', 'b'])


@pytest.mark.req('FACT-CHECK')
def test_answer_in_a_code_fence_is_read():
    assert tagging.parse_tags('```json\n' + tags(label('a', ['Anna'])) + '\n```', ['a']) == {'a': TAG}


@pytest.mark.req('FACT-CHECK')
def test_canon_maps_names_and_left_out_names_to_themselves():
    reply = json.dumps({'groups': [{'canonical': 'Anna Vale', 'names': ['Anna', 'Miss Vale']}]})
    assert tagging.parse_canon(reply, ['Anna', 'Miss Vale', 'Tom']) == {'Anna': 'Anna Vale', 'Miss Vale': 'Anna Vale', 'Tom': 'Tom'}
    group = {'canonical': 'A', 'names': ['Anna']}
    for bad in (json.dumps({'groups': [group, group]}), json.dumps({'groups': [{'canonical': 'A', 'names': ['Else']}]}),
                '{}', '{"groups": [{"canonical": 1, "names": ["Anna"]}]}', '{"groups": [{"canonical": " ", "names": ["Anna"]}]}'):
        with pytest.raises(ValueError):
            tagging.parse_canon(bad, ['Anna'])


@pytest.mark.req('FACT-CHECK')
def test_prior_is_a_candidate_for_others_but_never_paired_with_its_own_fact():
    t = {k: TAG for k in ('o1', 'o2', 'p')}
    assert buckets.scene_buckets(['o1'], ['p'], {'o1': 'p'}, t, {}) == {}
    found = buckets.scene_buckets(['o1', 'o2'], ['p'], {'o1': 'p'}, t, {})
    assert (found['Anna'].own, found['Anna'].book) == (['o1', 'o2'], ['p'])
    pairs = [Pair('o1', 'p', '', 1), Pair('o2', 'p', '', 2)]
    assert buckets.drop_transitions(pairs, {'o1': 'p'}) == pairs[1:]


@pytest.mark.req('FACT-CHECK')
def test_untagged_records_are_in_no_bucket():
    assert buckets.scene_buckets(['o1'], ['p'], {}, {'o1': TAG}, {}) == {}


def request():
    records = {'o': Record('o', 'Anna is ten', 'q', 's'), 'b1': Record('b1', 'Anna is nine', 'q', 's'), 'b2': Record('b2', 'Tom is old', 'q', 's')}
    found = buckets.scene_buckets(['o'], ['b1', 'b2'], {}, {k: TAG for k in records}, {})
    return buckets.arbiter_requests(found, records, 'en')[0]


def pairs(*items):
    return json.dumps({'pairs': [{'scene_fact': s, 'book_fact': b, 'explanation': 'e', 'confidence': c} for s, b, c in items]})


@pytest.mark.req('FACT-CHECK')
def test_pairs_map_ids_lines_and_texts_and_drop_unknown():
    found = buckets.parse_pairs(pairs(('S1', 'B1', 90), ('S1. Anna is ten', '[B2]', 10), ('Anna is ten', 'Tom is old', 20),
                                      ('S1', 'B9', 99), ('S11', 'B1', 99)), request())
    assert [(p.own, p.book, p.confidence) for p in found] == [('o', 'b1', 90), ('o', 'b2', 10), ('o', 'b2', 20)]


@pytest.mark.parametrize('raw, expected', [(0, 0), (100, 100), (True, 50), (101, 50), (-1, 50), ('90', 50), (None, 50), (9.5, 50)])
@pytest.mark.req('FACT-CHECK')
def test_confidence(raw, expected):
    assert buckets.parse_pairs(pairs(('S1', 'B1', raw)), request())[0].confidence == expected


@pytest.mark.req('FACT-CHECK')
def test_broken_pairs_are_rejected():
    for bad in ('x', '{}', '{"pairs": [1]}', '{"pairs": [{"scene_fact": 1, "book_fact": "B1", "explanation": "e"}]}'):
        with pytest.raises(ValueError):
            buckets.parse_pairs(bad, request())


@pytest.mark.req('FACT-CHECK')
def test_dedupe_keeps_the_highest_confidence_with_its_explanation():
    a, b, c = Pair('o', 'b1', 'low', 10), Pair('o', 'b2', 'x', 5), Pair('o', 'b1', 'high', 70)
    assert buckets.dedupe_pairs([a, b, c]) == [c, b]


@pytest.mark.req('FACT-CHECK')
def test_decisions_ignore_bad_and_repeated_numbers():
    def item(n, d='keep', r='r'):
        return {'n': n, 'decision': d, 'reason': r}
    raw = json.dumps({'decisions': [item(True), item(1), item(1, 'drop'), item(2, 'maybe'), item(9), 'x', item(3, 'drop', None)]})
    assert judging.parse_decisions(raw, 3) == {1: ('keep', 'r'), 3: ('drop', '')}
    assert judging.parse_decisions('not json', 3) == {} == judging.parse_decisions('[]', 3)


@pytest.mark.req('FACT-CHECK')
def test_paragraph_matches_verbatim_quote_only():
    text = 'One two.\n\n  Three “four” five.  \n\nSix'
    assert judging.paragraph(text, '“four”') == 'Three “four” five.'
    assert judging.paragraph(text, '"four"') is None and judging.paragraph(text, '') is None
    assert judging.paragraph('a\n\nb', 'a\n\nb') is None


@pytest.mark.req('FACT-CHECK')
def test_prompt_json_system_carries_the_schema():
    for language, line in (('en', 'Answer with JSON only, matching this JSON Schema:'), ('uk', 'Відповідай лише JSON за цією JSON Schema:')):
        for stage in prompts.SCHEMAS:
            plain, full = (prompts.stage_system(stage, language, mode) for mode in ('json_schema', 'prompt_json'))
            head, schema = full.rsplit('\n', 1)
            assert head == plain + '\n\n' + line and json.loads(schema) == prompts.SCHEMAS[stage]


@pytest.mark.req('FACT-CHECK')
def test_uk_prompts_name_every_id_and_rule():
    need = {'fact_tags': [f'- {c}:' for c in prompts.CATEGORY_NAMES], 'fact_canon': ['canonical'],
            'fact_arbiter': ['S…', 'B…', 'confidence', '0', '100'], 'fact_judge': ['keep', 'drop']}
    for stage, words in need.items():
        text = prompts.stage_system(stage, 'uk', 'json_schema')
        assert [w for w in words if w not in text] == [] and '{' not in text


@pytest.mark.req('FACT-CHECK')
def test_prompt_ids_differ_by_stage_and_language():
    assert len({prompts.prompt_id(s, language) for s in prompts.SCHEMAS for language in ('uk', 'en')}) == 8


@pytest.mark.req('FACT-CHECK')
def test_uk_requests_use_uk_labels():
    records = {'o': Record('o', 'Анні десять', 'q', 'сцена 2'), 'b': Record('b', 'Анні дев’ять', 'q', 'сцена 1')}
    found = buckets.scene_buckets(['o'], ['b'], {}, {k: TAG for k in records}, {})
    user = buckets.arbiter_requests(found, records, 'uk')[0].user
    assert user.startswith('Факти нової сцени:\nS1. Анні десять\n\nФакти попередніх сцен:\nB1. [сцена 1]')
    judged = judging.judge_request('сцена 2', 'Проза', [(Pair('o', 'b', 'вік', 5), None)], records, 'uk').user
    assert judging.NO_TEXT['uk'] in judged and 'scene' not in judged.lower()


def field_records():
    return {'o': Record('o', 'robe', 'q', 'scene 2', 'Anna · clothing: '), 'b': Record('b', 'fever', 'q', 'scene 1', 'body: '),
            'c': Record('c', 'Anna has no robe', 'q', 'scene 1')}


@pytest.mark.req('FACT-CHECK')
def test_label_of_a_field_is_in_every_request():
    records = field_records()
    assert tagging.tag_user([records['o'], records['c']], 'en') == 'Records:\no: Anna · clothing: robe\nc: Anna has no robe'
    asked = buckets.arbiter_requests({'Anna': buckets.Bucket(['o'], ['b', 'c'])}, records, 'en')[0]
    assert asked.user.splitlines()[1:6] == ['S1. Anna · clothing: robe', '', 'Facts of earlier scenes:', 'B1. [scene 1] body: fever', 'B2. [scene 1] Anna has no robe']
    lines = judging.judge_request('scene 2', 'Prose', [(Pair('o', 'b', 'why', 50), None)], records, 'en').user.splitlines()
    assert lines[6:8] == ['1. Scene fact: Anna · clothing: robe (quote: q)', '   Earlier fact [scene 1]: body: fever (quote: q)']


@pytest.mark.req('FACT-CHECK')
def test_a_fact_is_recognised_with_its_label_and_without_it():
    asked = buckets.arbiter_requests({'Anna': buckets.Bucket(['o'], ['b', 'c'])}, field_records(), 'en')[0]
    found = buckets.parse_pairs(pairs(('robe', 'fever', 10), ('Anna · clothing: robe', 'body: fever', 20)), asked)
    assert [(p.own, p.book, p.confidence) for p in found] == [('o', 'b', 10), ('o', 'b', 20)]


@pytest.mark.req('FACT-CHECK')
def test_hero_joins_the_entities_of_a_tagged_record():
    found = tagging.with_owners({'empty': Tag((), 'state'), 'other': Tag(('Mill',), 'place'), 'known': Tag(('Anna', 'Mill'), 'x'), 'plain': Tag(('Tom',), 'x')},
                                {'empty': 'Anna', 'other': 'Anna', 'known': 'Anna', 'untagged': 'Anna'})
    assert found == {'empty': Tag(('Anna',), 'state'), 'other': Tag(('Anna', 'Mill'), 'place'), 'known': Tag(('Anna', 'Mill'), 'x'), 'plain': Tag(('Tom',), 'x')}
