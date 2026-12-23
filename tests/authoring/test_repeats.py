"""LITERARY-EDITOR: phrases that come back in other scenes of the book — thresholds, names, first use, order, dismissals."""
import pytest

from storygen.authoring.repeats import find_repeats
from storygen.generation.literary_material import WorkingText


def book(*sources, content_format='plain'):
    return [WorkingText(f's{n}', n, f'Сцена {n}', 'prose', f'v{n}', content_format, source) for n, source in enumerate(sources, 1)]


def found(texts, *, names=(), language='uk', dismissed=None):
    """{scene number: [(phrase, other scenes)]}"""
    result = find_repeats(texts, names, language, dismissed or {})
    return {text.number: [(item.span.text, item.scenes) for item in result[text.scene_id].items]
            for text in texts if text.scene_id in result and result[text.scene_id].items}


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('sources, expected', [
    (['Сів на край.'] * 3, {}),
    (['Сів на край.'] * 4, {2: [('Сів на край', (1, 3, 4))], 3: [('Сів на край', (1, 2, 4))], 4: [('Сів на край', (1, 2, 3))]}),
    (['Лампа тихо горіла.'] * 2, {2: [('Лампа тихо горіла', (1,))]}),
    (['Лампа горіла.'] * 6, {}),
    (['Лампа тихо горіла.'], {}),
    ([], {}),
], ids=['two words in three scenes', 'two words in four', 'three words in two', 'a phrase of two words', 'one scene', 'no scenes'])
def test_a_phrase_counts_by_its_content_words_and_scenes(sources, expected):
    assert found(book(*sources)) == expected


@pytest.mark.req('LITERARY-EDITOR')
def test_a_phrase_does_not_cross_a_sentence_or_a_paragraph():
    assert found(book('Лампа тихо. Горіла свічка.', 'Лампа тихо. Горіла свічка.')) == {}
    assert found(book('Лампа тихо\nгоріла.', 'Лампа тихо\nгоріла.')) == {}
    assert found(book('Лампа тихо\nгоріла.', 'Лампа тихо\nгоріла.', content_format='markdown')) == {2: [('Лампа тихо\nгоріла', (1,))]}


@pytest.mark.req('LITERARY-EDITOR')
def test_forms_of_a_word_are_one_word():
    assert found(book('Сіла на краєчок ліжка поруч.', 'Сіла на краєчку ліжком поруч.')) == {2: [('Сіла на краєчку ліжком поруч', (1,))]}


@pytest.mark.req('LITERARY-EDITOR')
def test_a_phrase_has_at_most_twelve_words():
    words = 'дощ вікно лампа стіл книга чашка двері сходи ріка міст поле ліс гора'.split()
    assert len(words) == 13
    assert found(book(' '.join(words[:12]), ' '.join(words[:12]))) == {2: [(' '.join(words[:12]), (1,))]}
    assert found(book(' '.join(words), ' '.join(words))) == {2: [(' '.join(words[:12]), (1,))]}


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('phrase', ['Ірі дала Андрієві чашку', 'Іра дала Андрієм чашку'])
def test_names_are_not_content_words(phrase):
    assert found(book(phrase, phrase), names=['Іра', 'Андрій Коваль']) == {}
    assert found(book(phrase, phrase)) == {2: [(phrase, (1,))]}


@pytest.mark.req('LITERARY-EDITOR')
def test_the_longer_phrase_takes_the_place_of_the_shorter():
    long, short = 'Вона сіла на край старого ліжка.', 'Він сів на край старого ліжка.'
    assert found(book(short, long, long)) == {2: [('на край старого ліжка', (1, 3))], 3: [('Вона сіла на край старого ліжка', (2,))]}


@pytest.mark.req('LITERARY-EDITOR')
def test_the_first_use_in_the_book_is_not_marked_and_a_scene_marks_a_phrase_once():
    assert found(book('Дощ.', 'Лампа тихо горіла. Лампа тихо горіла.', 'Лампа тихо горіла. Кіт. Лампа тихо горіла.')) == {3: [('Лампа тихо горіла', (2,))]}


@pytest.mark.req('LITERARY-EDITOR')
def test_a_scene_keeps_the_ten_strongest():
    nouns = 'лампа чашка книга вікно двері сходи човен ялина хмара камінь'.split()
    phrases = [f'{noun} повільно падала' for noun in nouns]
    text = '. '.join(phrases) + '. Місяць світив над старою вежею. Дорога вела далеко.'
    texts = book(text, text, 'Дорога вела далеко.')
    result = find_repeats(texts, (), 'uk', {})['s2']
    # In two other scenes; then four content words; then three, in the order of the text: the last two are left out.
    assert [item.span.text for item in result.items] == ['Дорога вела далеко', 'Місяць світив над старою вежею', *phrases[:8]]
    assert result.dropped == 2


@pytest.mark.req('LITERARY-EDITOR')
def test_a_dismissed_phrase_stays_out_of_its_scene_only_and_is_still_counted():
    texts = book(*['Лампа тихо горіла.'] * 3)
    key = find_repeats(texts, (), 'uk', {})['s2'].items[0].key
    assert found(texts, dismissed={'s2': {key}}) == {3: [('Лампа тихо горіла', (1, 2))]}


@pytest.mark.req('LITERARY-EDITOR')
def test_a_dismissed_long_phrase_does_not_come_back_as_its_part():
    texts = book('Стара лампа тихо горіла.', 'Стара лампа тихо горіла.', 'Лампа тихо горіла.')
    key = find_repeats(texts, (), 'uk', {})['s2'].items[0].key
    assert found(texts, dismissed={'s2': {key}}) == {3: [('Лампа тихо горіла', (1, 2))]}


@pytest.mark.req('LITERARY-EDITOR')
def test_only_ukrainian_and_english_are_searched():
    texts = book(*['She sat down on the old wooden bed.'] * 2)
    assert found(texts, language='en') == {2: [('She sat down on the old wooden bed', (1,))]}
    assert find_repeats(texts, (), 'de', {}) == {}


@pytest.mark.req('LITERARY-EDITOR')
def test_a_scene_the_parser_cannot_read_is_left_out():
    texts = book('&#128;— Лампа тихо горіла.', 'Лампа тихо горіла.', 'Лампа тихо горіла.', content_format='markdown')
    assert found(texts) == {3: [('Лампа тихо горіла', (2,))]}


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('name, form', [
    ('Ольга', 'Ользі'), ('Марійка', 'Марійці'), ('Мілоша', 'Мілоші'), ('Солоха', 'Солосі'), ('Федір', 'Федора'), ('Сидір', 'Сидорові'),
    ('Антін', 'Антона'), ('Кравець', 'Кравця'), ('Анна-Марія', 'Анною-Марією'), ('Анна-Марія', 'Анні-Марії'), ('Анна-Марія', 'Анна'),
    ('Сергій', 'Сергієві'), ('Ілля', 'Іллею'), ('Любов', 'Любов’ю'), ('Іван Залізняцький', 'Залізняцького'), ('Olena', 'Olena’s'),
])
def test_a_name_is_known_in_its_other_forms(name, form):
    phrase = f'{form} дала чашку'
    assert found(book(phrase, phrase), names=[name]) == {}


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('name, word', [('Іра', 'іржа'), ('Іра', 'ирис'), ('Оля', 'олія'), ('Оля', 'олень'), ('Ада', 'адреса'), ('Віра', 'вірші')])
def test_a_short_name_does_not_hide_other_words(name, word):
    phrase = f'{word} тихо чекала'
    assert found(book(phrase, phrase), names=[name]) == {2: [(phrase, (1,))]}
