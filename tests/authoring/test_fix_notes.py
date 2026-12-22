"""CONSISTENCY-FIX: where the findings of the auditor go in the draft."""
from types import SimpleNamespace

import pytest

from storygen.authoring.comments import Comment, CommentAnchor
from storygen.authoring.fix_notes import over_limits, place_findings
from storygen.authoring.literary_notes import SEPARATOR

TEXT = 'Кіт спав на лаві.\n\nЛампа горіла. Дощ ішов.\n\nДощ ішов.'


def finding(text, quote=None):
    return SimpleNamespace(text=text, quote=quote)


def mine(quote, instruction='Моє'):
    start = TEXT.index(quote)
    return Comment(id='mine', instruction=instruction, anchor=CommentAnchor(start=start, end=start + len(quote), source_quote=quote, display_quote=quote))


def placed(findings, comments=(), general='', language='uk'):
    notes = place_findings(TEXT, 'plain', findings, list(comments), general, language)
    return [(c.anchor.source_quote, c.instruction) for c in notes.comments], notes.general, notes.places


@pytest.mark.req('CONSISTENCY-FIX')
def test_a_quote_with_one_place_becomes_a_comment():
    assert placed([finding('Зайве', 'Лампа горіла')]) == ([('Лампа горіла', 'Ревізор: Зайве')], '', ['comment'])


@pytest.mark.req('CONSISTENCY-FIX')
def test_two_findings_of_one_place_share_a_comment():
    assert placed([finding('А', 'Кіт спав'), finding('Б', 'Кіт спав')]) == (
        [('Кіт спав', f'Ревізор: А{SEPARATOR}Ревізор: Б')], '', ['comment', 'comment'])


@pytest.mark.req('CONSISTENCY-FIX')
@pytest.mark.parametrize('quote, line', [
    (None, 'Ревізор: Бракує одягу'),
    ('Пес гавкав', 'Ревізор: Бракує одягу (цитата: «Пес гавкав»)'),
    ('Дощ ішов', 'Ревізор: Бракує одягу (цитата: «Дощ ішов»)')])
def test_a_finding_without_one_certain_place_joins_the_general_instruction(quote, line):
    assert placed([finding('Бракує\n одягу', quote)], general='Коротше') == ([], 'Коротше\n' + line, ['general'])


@pytest.mark.req('CONSISTENCY-FIX')
def test_a_place_under_the_comment_of_the_author_stays_the_authors():
    assert placed([finding('Зайве', 'спав на лаві')], [mine('Кіт спав')]) == (
        [('Кіт спав', 'Моє')], 'Ревізор: Зайве (цитата: «спав на лаві»)', ['general'])


@pytest.mark.req('CONSISTENCY-FIX')
def test_the_same_findings_again_add_nothing():
    findings = [finding('А', 'Кіт спав'), finding('Б', 'Кіт спав'), finding('В'), finding('Г', 'спав на лаві')]
    first = place_findings(TEXT, 'plain', findings, [], 'Коротше', 'uk')
    second = place_findings(TEXT, 'plain', findings, first.comments, first.general, 'uk')
    assert (second.comments, second.general, second.places) == (first.comments, first.general, ['comment', 'comment', 'general', 'general'])


@pytest.mark.req('CONSISTENCY-FIX')
def test_an_english_story_gets_english_words():
    assert placed([finding('Extra', 'Лампа горіла'), finding('Missing', 'Нема')], language='en') == (
        [('Лампа горіла', 'Continuity Reader: Extra')], 'Continuity Reader: Missing (quote: “Нема”)', ['comment', 'general'])


@pytest.mark.req('CONSISTENCY-FIX')
def test_a_text_the_parser_cannot_map_sends_everything_to_the_general_instruction():
    notes = place_findings('\u00a0Кіт спав.', 'markdown', [finding('А', 'Кіт спав')], [], '', 'uk')
    assert (notes.comments, notes.general) == ([], 'Ревізор: А (цитата: «Кіт спав»)')


@pytest.mark.req('CONSISTENCY-FIX')
@pytest.mark.parametrize('size, over', [(11991, False), (11992, True)])
def test_the_limits_are_those_of_the_comments(size, over):
    assert over_limits(place_findings(TEXT, 'plain', [finding('я' * size)], [], '', 'uk')) is over
