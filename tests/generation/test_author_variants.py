"""EDIT-SENTENCE-GROUPS-S06: the author's own variant of a sentence group, spliced with the other selected edits."""
import pytest

from storygen.rewrite_diff import build_rewrite_diff
from storygen.sentence_groups import (VARIANT_ERROR, VARIANT_SAME_ERROR, apply_author_variants, sentence_groups)

ORIGINAL = "Було тихо. Микола Іванович відклав ручку, вклав її у прес-пап'є і підвівся. Двері рипнули - хтось зайшов."
CANDIDATE = "Було тихо. Микола Іванович відклав ручку, вклав її під прес-пап’є й підвівся. Двері рипнули — хтось зайшов."
VARIANT = 'Микола Іванович відклав ручку, поклав її під прес-пап’є й підвівся.'


def proposal():
    return build_rewrite_diff(ORIGINAL, CANDIDATE)


def test_groups_carry_their_span():
    groups = sentence_groups(ORIGINAL, proposal())
    assert [(g['indices'], g['left'], g['right']) for g in groups] == [([0], 11, 75), ([1], 76, 105)]
    assert ORIGINAL[11:75] == "Микола Іванович відклав ручку, вклав її у прес-пап'є і підвівся."


def test_variant_replaces_its_sentence_and_keeps_other_selected_edits():
    text = apply_author_variants(ORIGINAL, proposal(), [1], {0: VARIANT})
    assert text == 'Було тихо. Микола Іванович відклав ручку, поклав її під прес-пап’є й підвівся. Двері рипнули — хтось зайшов.'


def test_variant_alone_with_nothing_selected():
    text = apply_author_variants(ORIGINAL, proposal(), [], {0: VARIANT})
    assert text == 'Було тихо. Микола Іванович відклав ручку, поклав її під прес-пап’є й підвівся. Двері рипнули - хтось зайшов.'


def test_string_keys_from_json_are_accepted():
    assert apply_author_variants(ORIGINAL, proposal(), [], {'0': VARIANT}) == 'Було тихо. Микола Іванович відклав ручку, поклав її під прес-пап’є й підвівся. Двері рипнули - хтось зайшов.'


def test_no_variants_is_the_plain_selection():
    assert apply_author_variants(ORIGINAL, proposal(), [0, 1], {}) == CANDIDATE


def test_repeated_sentence_is_spliced_by_span_not_by_search():
    original = 'Він сів. Він сів. Він сів у крісло.'
    candidate = 'Він сів. Він сів. Він сів у фотель.'
    edits = build_rewrite_diff(original, candidate)
    (group,) = sentence_groups(original, edits)
    assert (group['left'], group['right']) == (18, 35)
    assert apply_author_variants(original, edits, [], {0: 'Він сів у м’яке крісло.'}) == 'Він сів. Він сів. Він сів у м’яке крісло.'


def test_multiline_group_keeps_its_line_breaks():
    original = 'Перша стрічка\nдруга стрічка.'
    candidate = 'Перший рядок\nдругий рядок.'
    edits = build_rewrite_diff(original, candidate)
    (group,) = sentence_groups(original, edits)
    assert original[group['left']:group['right']] == original
    assert apply_author_variants(original, edits, [], {0: 'Перший рядок\nще рядок.'}) == 'Перший рядок\nще рядок.'
    with pytest.raises(ValueError) as error:
        apply_author_variants(original, edits, [], {0: 'Перший рядок, ще рядок.'})
    assert str(error.value) == VARIANT_ERROR


def test_added_line_break_is_refused():
    with pytest.raises(ValueError) as error:
        apply_author_variants(ORIGINAL, proposal(), [], {0: 'Микола Іванович відклав ручку.\nПідвівся.'})
    assert str(error.value) == VARIANT_ERROR


@pytest.mark.parametrize('variant', ["Микола Іванович відклав ручку, вклав її у прес-пап'є і підвівся.",
                                     'Микола Іванович відклав ручку, вклав її під прес-пап’є й підвівся.'])
def test_variant_equal_to_original_or_proposal_is_refused(variant):
    with pytest.raises(ValueError) as error:
        apply_author_variants(ORIGINAL, proposal(), [], {0: variant})
    assert str(error.value) == VARIANT_SAME_ERROR


@pytest.mark.parametrize('indices,variants,split', [
    ([0], {0: VARIANT}, ()),      # the group is both selected and replaced
    ([], {0: VARIANT}, (0,)),     # a split group cannot take a variant
    ([], {2: VARIANT}, ()),       # no such group
])
def test_invalid_variant_target_is_refused(indices, variants, split):
    with pytest.raises(ValueError) as error:
        apply_author_variants(ORIGINAL, proposal(), indices, variants, split=split)
    assert str(error.value) == VARIANT_ERROR


def test_key_must_be_the_smallest_index_of_its_group():
    original = 'Boris скинув важкий робочий жилет на стілець та розстібнув комір комбінезона, що з тихим шелестом відійшов від шкіри.'
    candidate = 'Борис скинув важкий робочий жилет на стілець і розстебнув комір комбінезона; тканина з тихим шелестом відійшла від шкіри.'
    edits = build_rewrite_diff(original, candidate)
    (group,) = sentence_groups(original, edits)
    assert group['indices'] == [0, 1]
    with pytest.raises(ValueError) as error:
        apply_author_variants(original, edits, [], {group['indices'][1]: 'Борис скинув жилет.'})
    assert str(error.value) == VARIANT_ERROR
