"""#445: an apostrophe fix (п'ять → п’ять) is typography, not a number or negation change."""
import pytest

from storygen.copyediting import CopyEdit, CopyEdits, apply_copyedits, protected_negations, protected_numbers
from storygen.rewrite_diff import rewrite_warnings

NUMBER_WARNING = 'Редактура змінює числові факти.'
NEGATION_WARNING = 'Редактура змінює заперечення.'


def edit(original, replacement):
    return CopyEdits(edits=[CopyEdit(fragment_id='f000001', original=original, replacement=replacement, category='punctuation')])


@pytest.mark.parametrize('apostrophe', ["'", 'ʼ', '’'])
def test_apostrophe_variants_give_the_same_numbers(apostrophe):
    text = f'сорок п{apostrophe}ять, дев{apostrophe}ять і п{apostrophe}ятдесят'
    assert protected_numbers(text) == ['сорок', 'п’ять', 'дев’ять', 'п’ятдесят']


@pytest.mark.parametrize('apostrophe', ["'", 'ʼ', '’'])
def test_apostrophe_variants_give_the_same_negations(apostrophe):
    assert protected_negations(f'she won{apostrophe}t tell, не знала') == ['won’t', 'не']


def test_apostrophe_fix_in_a_numeral_raises_no_warning():
    warnings = rewrite_warnings("залишалось ще сорок п'ять хвилин", 'залишалося ще сорок п’ять хвилин')
    assert NUMBER_WARNING not in warnings and NEGATION_WARNING not in warnings


def test_number_change_still_warns_after_an_apostrophe_fix():
    assert NUMBER_WARNING in rewrite_warnings("сорок п'ять хвилин", 'сорок дев’ять хвилин')


def test_patch_fixing_an_apostrophe_in_a_numeral_is_applied():
    text = "Лишалось п'ять хвилин. She won't wait."
    assert apply_copyedits(text, edit("п'ять", 'п’ять')) == 'Лишалось п’ять хвилин. She won\'t wait.'
    assert apply_copyedits(text, edit("won't", 'won’t')) == 'Лишалось п\'ять хвилин. She won’t wait.'


def test_patch_changing_the_number_is_still_rejected():
    with pytest.raises(ValueError, match='числовий факт'):
        apply_copyedits("Лишалось п'ять хвилин.", edit("п'ять", 'шість'))
