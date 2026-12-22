"""LITERARY-EDITOR: from the notes of a model to comments on a draft — finding quotes, texts, overlaps and limits."""
import hashlib

import pytest

from storygen.authoring.comments import Comment, DismissedNote, NoteMark, validate_comment_set
from storygen.authoring.literary_notes import SEPARATOR, place_notes, quote_key, without_scene_notes
from storygen.generation.literary_material import WorkingText
from storygen.generation.literary_output import LiteraryNote


def scene(source, number=1, content_format='markdown'):
    return WorkingText(f's{number}', number, f'Сцена {number}', 'prose', f'v{number}', content_format, source)


def note(*quotes, title='Назва', comment='Пояснення.'):
    """A quote is a text of scene 1 or a pair (scene number, text)."""
    pairs = [quote if isinstance(quote, tuple) else (1, quote) for quote in quotes]
    return LiteraryNote.model_validate({'title': title, 'comment': comment, 'quotes': [{'scene': n, 'text': t} for n, t in pairs]})


def place(target, notes, *others, author=(), dismissed=(), general='', changed=()):
    result = place_notes(target, [target, *others], notes, list(author), list(dismissed), general, changed=set(changed))
    validate_comment_set(target.source, target.content_format, result)
    return result


def quotes(result):
    return [comment.anchor.source_quote for comment in result.comments]


def author(target, quote, id='a', instruction='Моя правка.'):
    start = target.source.index(quote)
    return Comment.model_validate({'id': id, 'instruction': instruction, 'anchor': {
        'start': start, 'end': start + len(quote), 'source_quote': quote, 'display_quote': quote}})


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('source, quote, found', [
    ('Він сказав: «Так», — і пішов.', 'сказав: "Так", - і', 'сказав: «Так», — і'),
    ('Комп’ютер мовчав.', "Комп'ютер мовчав", 'Комп’ютер мовчав'),
    ('Це **дуже** дивно.', 'Це дуже дивно', 'Це **дуже** дивно'),
    ('Це **дуже** дивно.', 'Це **дуже** дивно', 'Це **дуже** дивно'),
    ('Ціна 5\\* за ніч.', 'Ціна 5* за', 'Ціна 5\\* за'),
    ('Він &amp; вона.', 'Він & вона', 'Він &amp; вона'),
    ('Десять&nbsp;років.', 'Десять років', 'Десять&nbsp;років'),
    ('Рядок один\r\nрядок два.', 'один рядок два', 'один\r\nрядок два'),
    ('Перший абзац.\n\nДругий абзац.', 'Перший абзац.\n\nДругий', 'Перший абзац.'),
])
def test_a_quote_is_found_in_the_visible_text(source, quote, found):
    assert quotes(place(scene(source), [note(quote)])) == [found]


@pytest.mark.req('LITERARY-EDITOR')
def test_a_quote_of_a_plain_text_with_windows_line_ends():
    target = scene('Перший рядок.\r\nДругий рядок.', content_format='plain')
    assert quotes(place(target, [note('Другий рядок')])) == ['Другий рядок']
    assert quotes(place(target, [note('Перший рядок.\nДругий')])) == ['Перший рядок.']


@pytest.mark.req('LITERARY-EDITOR')
def test_two_notes_on_a_repeated_phrase_take_its_two_places():
    result = place(scene('Він кивнув. Вона мовчала. Він кивнув.'), [note('Він кивнув', title='А'), note('Він кивнув', title='Б')])
    assert [(c.anchor.start, c.marks[0].title) for c in result.comments] == [(0, 'А'), (26, 'Б')]


@pytest.mark.req('LITERARY-EDITOR')
def test_a_paraphrase_is_not_found_and_goes_to_the_summary():
    result = place(scene('Він кивнув.'), [note('Він хитнув головою', title='А', comment='Чому?')])
    assert (result.comments, result.placed) == ([], 0)
    assert [item.model_dump() for item in result.unplaced] == [
        {'title': 'А', 'comment': 'Чому?', 'quotes': [{'scene': 1, 'text': 'Він хитнув головою'}], 'reason': 'not_found', 'scene': None}]


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('number', [0, 9, 2])
def test_a_wrong_scene_number_is_corrected_when_only_one_scene_has_the_quote(number):
    result = place(scene('Він кивнув.'), [note((number, 'Він кивнув'))], scene('Інше.', 2))
    assert quotes(result) == ['Він кивнув']


@pytest.mark.req('LITERARY-EDITOR')
def test_a_wrong_scene_number_is_not_guessed_between_two_scenes():
    result = place(scene('Він кивнув.'), [note((9, 'Він кивнув'))], scene('Він кивнув.', 2))
    assert [item.reason for item in result.unplaced] == ['not_found']


@pytest.mark.req('LITERARY-EDITOR')
def test_text_of_a_comment_with_quotes_of_other_places():
    target = scene('Лампа горіла. Лампа згасла.', 3)
    result = place(target, [note((3, 'Лампа горіла'), (1, 'Лампи не було'), (3, 'Лампа згасла'), title='Лампа', comment='Звідки вона?')],
                   scene('Лампи не було.', 1))
    assert [c.instruction for c in result.comments] == [
        'Літературний редактор: Лампа\nЗвідки вона?\nПорівняйте: сцена 1 — „Лампи не було“\nПорівняйте: сцена 3 — „Лампа згасла“',
        'Літературний редактор: Лампа\nЗвідки вона?\nПорівняйте: сцена 3 — „Лампа горіла“\nПорівняйте: сцена 1 — „Лампи не було“']
    assert (result.placed, result.dropped) == (1, 0)
    assert result.comments[0].marks == [NoteMark(kind='note', key=quote_key('Лампа горіла'), quote='Лампа горіла', title='Лампа',
                                                 origin_scene_id='s3', reading='scene')]


@pytest.mark.req('LITERARY-EDITOR')
def test_a_long_compared_quote_is_shortened():
    long = 'я' * 300
    result = place(scene('Лампа.'), [note('Лампа', (2, long))], scene(long, 2))
    assert result.comments[0].instruction.endswith('Порівняйте: сцена 2 — „' + 'я' * 199 + '…“')


@pytest.mark.req('LITERARY-EDITOR')
def test_an_english_story_gets_english_texts():
    target = scene('The lamp was lit.')
    result = place_notes(target, [target, scene('No lamp.', 2)], [note('The lamp', (2, 'No lamp'), title='Lamp', comment='Whence?')], [], [], '',
                         language='en')
    assert result.comments[0].instruction == 'Literary editor: Lamp\nWhence?\nCompare: scene 2 — “No lamp”'


@pytest.mark.req('LITERARY-EDITOR')
def test_overlapping_notes_become_one_comment_with_a_mark_each():
    result = place(scene('Стара лампа горіла тьмяно.'), [note('лампа горіла', title='А', comment='1'), note('горіла тьмяно', title='Б', comment='2')])
    assert quotes(result) == ['лампа горіла тьмяно']
    assert result.comments[0].instruction == 'Літературний редактор: А\n1' + SEPARATOR + 'Літературний редактор: Б\n2'
    assert [m.quote for m in result.comments[0].marks] == ['лампа горіла', 'горіла тьмяно']
    assert (SEPARATOR, result.placed) == ('\n———\n', 2)


@pytest.mark.req('LITERARY-EDITOR')
def test_a_separator_inside_a_note_does_not_split_it():
    result = place(scene('Лампа.'), [note('Лампа', comment='Раз.\n———\nДва.')])
    assert result.comments[0].instruction == 'Літературний редактор: Назва\nРаз.\n—\nДва.'


@pytest.mark.req('LITERARY-EDITOR')
def test_the_author_comment_stays_and_the_note_takes_the_longest_free_part():
    target = scene('Стара лампа горіла **дуже** тьмяно.')
    mine = author(target, 'лампа')
    result = place(target, [note('Стара лампа горіла дуже тьмяно')], author=[mine])
    assert result.comments == [result.comments[0], mine] or result.comments == [mine, result.comments[1]]
    assert quotes(result) == ['лампа', 'горіла **дуже** тьмяно']
    assert result.comments[1].marks[0].quote == 'Стара лампа горіла дуже тьмяно'


@pytest.mark.req('LITERARY-EDITOR')
def test_a_place_the_author_took_whole_is_reported():
    target = scene('Стара лампа.')
    result = place(target, [note('лампа')], author=[author(target, 'Стара лампа')])
    assert ([item.reason for item in result.unplaced], quotes(result)) == (['occupied'], ['Стара лампа'])


@pytest.mark.req('LITERARY-EDITOR')
def test_a_dismissed_quote_goes_to_the_summary_and_the_other_quote_stays():
    old = DismissedNote(kind='note', key=quote_key('Лампа горіла'), quote='Лампа горіла', title='А')
    target = scene('Лампа горіла. Лампа згасла.')
    assert [i.reason for i in place(target, [note('Лампа горіла')], dismissed=[old]).unplaced] == ['dismissed']
    assert quotes(place(target, [note('Лампа горіла', 'Лампа згасла')], dismissed=[old])) == ['Лампа згасла']


@pytest.mark.req('LITERARY-EDITOR')
def test_a_note_that_compares_with_a_changed_scene_is_not_published():
    result = place(scene('Лампа.'), [note('Лампа', (2, 'Свічка'))], scene('Свічка.', 2), changed={'s2'})
    assert (result.comments, [(i.reason, i.scene) for i in result.unplaced]) == ([], [('source_changed', 2)])


@pytest.mark.req('LITERARY-EDITOR')
def test_the_limit_of_a_hundred_comments_drops_the_last_notes():
    target = scene(' '.join(f'слово{i:03}' for i in range(120)))
    mine = [author(target, f'слово{i:03}', str(i)) for i in range(98)]
    result = place(target, [note(f'слово{i:03}', title=str(i)) for i in range(100, 105)], author=mine)
    assert (len(result.comments), result.placed, result.dropped) == (100, 2, 3)
    assert [c.marks[0].title for c in result.comments[98:]] == ['100', '101']


@pytest.mark.req('LITERARY-EDITOR')
def test_the_total_length_keeps_the_author_and_drops_notes():
    target = scene('один два три')
    result = place(target, [note('один', comment='я' * 1000), note('два', comment='б')], author=[author(target, 'три', instruction='а' * 7000)],
                   general='г' * 12_000)
    assert (result.placed, result.dropped) == (2, 0)
    many = scene(' '.join(f'слово{i:03}' for i in range(20)))
    mine = [author(many, f'слово{i:03}', str(i), 'а' * 8000) for i in range(6)]
    result = place(many, [note('слово010', comment='я' * 3000), note('слово011', comment='б')], author=mine)
    assert (result.placed, result.dropped, [c.marks[0].quote for c in result.comments if c.marks]) == (1, 1, ['слово011'])


@pytest.mark.req('LITERARY-EDITOR')
def test_a_merged_comment_over_its_own_limit_drops_the_later_note():
    result = place(scene('Лампа горіла.'), [note('Лампа горіла', title=t, comment='я' * 3900) for t in 'АБВ'])
    assert (result.placed, result.dropped, [m.title for m in result.comments[0].marks]) == (2, 1, ['А', 'Б'])


@pytest.mark.req('LITERARY-EDITOR')
def test_quote_key_is_the_digest_of_the_folded_quote():
    assert quote_key('«Так» — ’') == quote_key('"Так" - \'') == hashlib.sha256('"Так" - \''.encode()).hexdigest()


def marked(origin, *titles, reading='scene', instruction=None):
    marks = [NoteMark(kind='note', key=quote_key(t), quote=t, title=t, origin_scene_id=o, reading=reading) for t, o in zip(titles, origin)]
    text = instruction or SEPARATOR.join(f'Літературний редактор: {t}\n.' for t in titles)
    return Comment(id='-'.join(titles), instruction=text, marks=marks,
                   anchor={'start': 0, 'end': 1, 'source_quote': 'Л', 'display_quote': 'Л'})


@pytest.mark.req('LITERARY-EDITOR')
def test_a_new_review_removes_only_its_own_notes():
    mine = Comment(id='m', instruction='Моє', anchor={'start': 0, 'end': 1, 'source_quote': 'Л', 'display_quote': 'Л'})
    kept = without_scene_notes([mine, marked(['s1'], 'А'), marked(['s2'], 'Б'), marked(['s1'], 'В', reading='book'), marked(['s1', 's2'], 'Г', 'Д')], 's1')
    assert [c.id for c in kept] == ['m', 'Б', 'В', 'Г-Д']
    assert (kept[3].instruction, [m.title for m in kept[3].marks]) == ('Літературний редактор: Д\n.', ['Д'])


@pytest.mark.req('LITERARY-EDITOR')
def test_a_comment_whose_parts_do_not_match_its_marks_is_the_authors():
    odd = marked(['s1', 's1'], 'А', 'Б', instruction='Одна частина')
    assert without_scene_notes([odd], 's1') == [odd.model_copy(update={'marks': []})]


@pytest.mark.req('LITERARY-EDITOR')
def test_an_earlier_scene_the_parser_cannot_read_has_no_quotes():
    broken = scene('\u00a0— Привіт.', 1)
    target = scene('Кіт спав.', 2)
    result = place(target, [note((2, 'Кіт спав'), (1, 'Привіт'))], broken)
    assert (quotes(result), result.unplaced) == (['Кіт спав'], [])
