import json

import pytest

from continuity_bench.corpus import Scene
from continuity_bench.patches import (
    Patch, apply_patches, load_patches, locate, normalize, validate_patches,
)


def P(id='p1', book='b1', before='x', after='y', type='state', scope='within', fact_book='b1', fact_quote='f', note=''):
    return Patch(id, book, before, after, type, scope, fact_book, fact_quote, note)


def S(book, index, text):
    return Scene(book, index, f'{book}-{index:03d}', '', text, len(text.split()))


def test_normalize():
    assert normalize('“a” „b“ «c» ‘d’ — – x\n\n  y') == '"a" "b" "c" \'d\' - - x y'


def test_apply_with_typographic_quotes():
    texts = {'b1': 'She said, “I never saw him.” Then left.'}
    p = Patch('p1', 'b1', 'She said, "I never saw him."', 'She said, "I saw him at the ball."', 'knowledge', 'within', 'b1', 'Then left', '')
    out = apply_patches(texts, [p])['b1']
    assert 'at the ball' in out and out.endswith(' Then left.')


def test_apply_keeps_original_whitespace_outside_match():
    texts = {'b1': 'A  b\n\nC d—e  f. Tail  stays.'}
    out = apply_patches(texts, [P(before='C d-e f.', after='Z.', fact_quote='A b')])['b1']
    assert out == 'A  b\n\nZ. Tail  stays.'


def test_apply_two_patches_same_book():
    texts = {'b1': 'one two three four'}
    out = apply_patches(texts, [P('p1', before='one', after='1', fact_quote='four'),
                                P('p2', before='three', after='3', fact_quote='two')])
    assert out['b1'] == '1 two 3 four'


def test_apply_rejects_ambiguous_before():
    texts = {'b1': 'He left. He left.'}
    with pytest.raises(ValueError, match='exactly once'):
        apply_patches(texts, [Patch('p1', 'b1', 'He left.', 'He stayed.', 'state', 'within', 'b1', 'He', '')])


def test_apply_rejects_missing_before_and_fact():
    with pytest.raises(ValueError, match='exactly once'):
        apply_patches({'b1': 'abc'}, [P(before='zzz', fact_quote='abc')])
    with pytest.raises(ValueError, match='fact_quote'):
        apply_patches({'b1': 'abc'}, [P(before='abc', fact_quote='nope')])


def test_apply_rejects_overlapping_patches():
    with pytest.raises(ValueError, match='overlap'):
        apply_patches({'b1': 'abcdef xyz'}, [P('p1', before='abcdef', fact_quote='xyz'),
                                             P('p2', before='abcdef xyz', fact_quote='xyz')])


def test_locate_after_resplit():
    scenes = [Scene('b1', 1, 'b1-001', '', 'Alpha beta.', 2), Scene('b1', 2, 'b1-002', '', 'Gamma “delta”.', 2)]
    assert locate(scenes, 'b1', 'Gamma "delta"') == 'b1-002'
    with pytest.raises(ValueError):
        locate(scenes, 'b1', 'missing')


def test_load_patches(tmp_path):
    path = tmp_path / 'p.jsonl'
    row = dict(id='p1', book='b1', before='a', after='b', type='state', scope='within', fact_book='b1', fact_quote='c')
    path.write_text(json.dumps(row) + '\n\n', encoding='utf-8')
    assert load_patches(path)[0].note == ''
    path.write_text(json.dumps({**row, 'type': 'bogus'}) + '\n', encoding='utf-8')
    with pytest.raises(ValueError, match='type'):
        load_patches(path)
    path.write_text(json.dumps({**row, 'scope': 'x'}) + '\n', encoding='utf-8')
    with pytest.raises(ValueError, match='scope'):
        load_patches(path)


ORDER = {'b1': 1, 'b2': 2}


def V(scenes, patches):
    """validate_patches with originals derived from the scenes plus each patch's before text."""
    originals = {}
    for scene in scenes:
        originals[scene.book] = originals.get(scene.book, '') + scene.text + '\n\n'
    for p in patches:
        if p.before not in originals.get(p.book, ''):
            originals[p.book] = originals.get(p.book, '') + p.before + '\n\n'
    validate_patches(scenes, ORDER, patches, originals)


def test_validate_ok_between_books_and_within_scene():
    scenes = [S('b1', 1, 'The fact is here.'), S('b2', 1, 'Later the error appears.')]
    V(scenes, [P(book='b2', before='old', after='the error appears', scope='between',
                 fact_book='b1', fact_quote='The fact')])
    V([S('b1', 1, 'The fact. Then the error.')], [P(after='the error', fact_quote='The fact')])


def test_validate_fact_not_earlier():
    with pytest.raises(ValueError, match='earlier'):
        V([S('b1', 1, 'The error. Then the fact.')], [P(after='The error', fact_quote='the fact')])
    with pytest.raises(ValueError, match='scope'):  # M1: 'between' needs another book, checked first
        V([S('b1', 1, 'the fact and the error')], [P(after='the error', fact_quote='the fact', scope='between')])
    with pytest.raises(ValueError, match='earlier'):
        V([S('b1', 1, 'err'), S('b1', 2, 'fact')], [P(after='err', fact_quote='fact')])
    with pytest.raises(ValueError, match='earlier'):
        V([S('b2', 1, 'fact'), S('b1', 1, 'err')], [P(after='err', fact_quote='fact', fact_book='b2', scope='between')])


def test_validate_counts():
    with pytest.raises(ValueError, match='fact_quote'):
        V([S('b1', 1, 'fact fact'), S('b1', 2, 'err')], [P(after='err', fact_quote='fact')])
    with pytest.raises(ValueError, match='after'):
        V([S('b1', 1, 'fact'), S('b1', 2, 'err'), S('b1', 3, 'err')], [P(after='err', fact_quote='fact')])


def test_validate_fact_overlaps_other_before():
    scenes = [S('b1', 1, 'fact here'), S('b1', 2, 'err one'), S('b1', 3, 'err two')]
    patches = [P('p1', before='fact here', after='err one', fact_quote='fact'),
               P('p2', before='fact', after='err two', fact_quote='fact here')]
    with pytest.raises(ValueError, match='overlap'):
        validate_patches(scenes, ORDER, patches, {'b1': 'fact here'})


def test_validate_shared_edge_char_is_not_overlap():
    # fact_quote ends with "t" and the other before starts with "t": adjacent, not intersecting
    original = {'b1': 'the fact. text here. new'}
    scenes = [S('b1', 1, 'the fact. new here. new'), S('b1', 2, 'err one'), S('b1', 3, 'err two')]
    patches = [P('p1', before='text here.', after='err two', fact_quote='the fact'),
               P('p2', before='. new', after='err one', fact_quote='the fact')]
    validate_patches(scenes, ORDER, patches, original)


def test_validate_partial_span_overlap_rejected():
    original = {'b1': 'aaa the fact bbb ccc'}
    scenes = [S('b1', 1, 'aaa the fact bbb'), S('b1', 2, 'err one')]
    patches = [P('p1', before='fact bbb', after='err one', fact_quote='the fact'),
               P('p0', before='fact bbb', after='q', fact_quote='aaa')]
    with pytest.raises(ValueError, match='overlap'):
        validate_patches(scenes, ORDER, patches, original)


def test_validate_requires_original_of_fact_book():
    scenes = [S('b1', 1, 'fact'), S('b1', 2, 'err')]
    with pytest.raises(ValueError, match='missing'):
        validate_patches(scenes, ORDER, [P(after='err', fact_quote='fact')], {})


def test_validate_fact_twice_in_original_rejected():
    scenes = [S('b1', 1, 'fact'), S('b1', 2, 'err')]
    with pytest.raises(ValueError, match='original book'):
        validate_patches(scenes, ORDER, [P(before='fact', after='err', fact_quote='fact')],
                         {'b1': 'fact and fact'})


def test_validate_typographic_variants():
    scenes = [S('b1', 1, 'She said, “I never saw him.”'), S('b2', 1, 'He said — “I saw him.”')]
    V(scenes, [P(book='b2', after='He said - "I saw him."', scope='between',
                 fact_book='b1', fact_quote='She said, "I never saw him."')])


def test_validate_scope_matches_the_books():
    """Final review M1: scope == 'between' if and only if fact_book != book."""
    scenes = [S('b1', 1, 'The fact is here.'), S('b2', 1, 'Later the error appears.')]
    with pytest.raises(ValueError, match="scope 'within'"):
        V(scenes, [P(book='b2', before='old', after='the error appears', fact_book='b1', fact_quote='The fact')])
    with pytest.raises(ValueError, match="scope 'between'"):
        V([S('b1', 1, 'The fact. Then the error.')], [P(after='the error', fact_quote='The fact', scope='between')])
