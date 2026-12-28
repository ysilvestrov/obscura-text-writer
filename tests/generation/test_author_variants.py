"""EDIT-SENTENCE-GROUPS-S06: the author's own variant of a sentence group, spliced with the other selected edits."""
import pytest

from storygen.rewrite_diff import build_rewrite_diff
from storygen.sentence_groups import (VARIANT_ERROR, VARIANT_SAME_ERROR, apply_author_variants, author_variant_text,
                                      sentence_groups)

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


@pytest.mark.parametrize('variant,expected', [
    ('Він стояв там. Вона пішла.', 'Він стояв там. Вона пішла. Далі тиша.'),          # joined, as the proposal
    ('Він стояв там.\n\nВона пішла.', 'Він стояв там.\n\nВона пішла. Далі тиша.'),    # apart, as the original
    ('Він стояв там.\nВона пішла.', 'Він стояв там.\nВона пішла. Далі тиша.'),        # a break of neither text
    ('Він стояв тут, біля вікна. Вона мовчки пішла.', 'Він стояв тут, біля вікна. Вона мовчки пішла. Далі тиша.'),
    ('Він стояв.\n\nВона пішла.', 'Він стояв.\n\nВона пішла. Далі тиша.'),            # the proposal with another break
    ('', ' Далі тиша.'),
])
def test_a_variant_of_joined_paragraphs_takes_any_line_breaks(variant, expected):
    original = 'Він стояв тут, біля вікна.\n\nВона мовчки пішла. Далі тиша.'
    edits = build_rewrite_diff(original, 'Він стояв. Вона пішла. Далі тиша.')
    (group,) = sentence_groups(original, edits)
    assert original[group['left']:group['right']] == 'Він стояв тут, біля вікна.\n\nВона мовчки пішла.'
    assert apply_author_variants(original, edits, [], {0: variant}) == expected


def test_a_variant_may_split_a_paragraph_next_to_a_selected_edit():
    text = apply_author_variants(ORIGINAL, proposal(), [1], {0: 'Микола Іванович відклав ручку.\n\nВін підвівся.'})
    assert text == 'Було тихо. Микола Іванович відклав ручку.\n\nВін підвівся. Двері рипнули — хтось зайшов.'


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


# REWRITE variants (EDIT-SENTENCE-GROUPS-S07): which words of the spliced text are the author's own.

def author_words(original, candidate, variant):
    edits = build_rewrite_diff(original, candidate)
    text, spans = author_variant_text(original, edits, [], {0: variant})
    return [text[start:end] for start, end in spans]


@pytest.mark.parametrize('original,candidate,variant,expected', [
    ('Він повільно причинив старі двері.', 'Він повільно зачинив старі двері.', 'Він тихо зачинив важкі двері.', ['тихо', 'важкі']),
    ('Він дивився у вікно на мокрий двір.', 'Він дивився у вікно на темний двір.', 'Він дивився крізь шибку на темний двір.', ['крізь', 'шибку']),
    ('Він повільно причинив старі двері.', 'Він повільно зачинив старі двері.', 'Він тихо причинив старі двері.', ['тихо']),
    ('Він повільно причинив старі двері.', 'Він повільно зачинив старі двері.', 'Він зачинив двері.', []),
    ('Кіт спав на килимі.', 'Рудий кіт тихо спав на килимі.', 'тихо спав на килимі Рудий кіт.', ['Рудий', 'кіт']),
])
def test_only_words_absent_from_both_sentences_are_the_authors(original, candidate, variant, expected):
    assert author_words(original, candidate, variant) == expected


def test_a_frequent_kept_word_of_a_long_variant_stays_the_models():
    candidate = ' '.join(f'а{i} і б{i}' for i in range(70)) + '.'
    variant = ' '.join(f'в{i} і г{i}' for i in range(70)) + '.'
    expected = [word for i in range(70) for word in (f'в{i}', f'г{i}')]
    assert author_words('Коротко.', candidate, variant) == expected


def test_spans_count_code_points_and_follow_earlier_changes():
    original = '😀 Було тихо. Він пішов. Дощ лив.'
    candidate = '😀 Стало зовсім тихо. Він побіг. Дощ лив.'
    edits = build_rewrite_diff(original, candidate)
    first, second = sentence_groups(original, edits)
    text, spans = author_variant_text(original, edits, first['indices'], {second['indices'][0]: 'Він раптом побіг.'})
    assert text == '😀 Стало зовсім тихо. Він раптом побіг. Дощ лив.'
    assert spans == [(25, 31)]


def test_without_variants_no_word_is_marked():
    assert author_variant_text(ORIGINAL, proposal(), [0, 1], {}) == (CANDIDATE, [])
