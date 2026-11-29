from storygen.publication.manuscript_read import ManuscriptParagraph
from storygen.publication.manuscript_structure import ParseSettings, detect, prose_indices, split_points, words


def doc(*specs):
    """Each spec: text, or (text, {heading_level, after_break, is_title})."""
    result = []
    for i, spec in enumerate(specs):
        text, opts = (spec, {}) if isinstance(spec, str) else spec
        result.append(ManuscriptParagraph(i, text, (), opts.get('h'), opts.get('brk', False), opts.get('title', False)))
    return result


def prose(n_words, prefix='слово'):
    return ' '.join(f'{prefix}{i}' for i in range(n_words)) + '.'


def titles(structure):
    return [s.title for s in structure.scenes]


def test_markers_win_over_styles():
    paras = doc(('Глава 1', {}), 'Текст один.', ('Глава 2', {'h': 1}), 'Текст два.', ('Підзаголовок', {'h': 1}), 'Ще.')
    structure = detect(paras, ParseSettings())
    assert structure.chapter_source == 'markers'
    assert titles(structure) == ['Глава 1', 'Глава 2']


def test_chapter_level_is_highest_repeated():
    paras = doc(('Один', {'h': 0}), ('Під', {'h': 1}), 'А.', ('Два', {'h': 0}), 'Б.')
    structure = detect(paras, ParseSettings())
    assert structure.chapter_source == 'level:1'
    assert titles(structure) == ['Один', 'Два']
    assert structure.scenes[0].start == 1  # deeper heading stays prose


def test_part_heading_excluded_from_level():
    paras = doc(('Part One', {'h': 0}), ('Перша', {'h': 1}), 'А.', ('Друга', {'h': 1}), 'Б.')
    structure = detect(paras, ParseSettings())
    assert structure.chapter_source == 'level:2'
    assert structure.parts == ((0, 'Part One'),)
    assert titles(structure) == ['Перша', 'Друга']
    assert [s.part_index for s in structure.scenes] == [0, 0]


def test_part_marker_needs_number():
    paras = doc(('Книга пам\'яті', {'h': 0}), ('Книга друга', {'h': 0}), ('Глава 1', {}), 'А.', ('Глава 2', {}), 'Б.')
    structure = detect(paras, ParseSettings())
    assert [name for _, name in structure.parts] == ['Книга друга']
    assert structure.title_suggestion == "Книга пам'яті"


def test_parts_skipped_when_not_allowed():
    paras = doc(('Частина 1', {'h': 0}), ('Глава 1', {}), 'А.', ('Глава 2', {}), 'Б.')
    structure = detect(paras, ParseSettings(parts_allowed=False))
    assert structure.parts == ()
    assert structure.dropped == ((0, 'Частина 1', 'part_heading'),)
    assert any('частини доступні у виданні з довгою прозою' in w for w in structure.warnings)
    assert all(s.part_index is None for s in structure.scenes)


def test_separator_splits_chapter():
    paras = doc('Глава 1', 'Раз.', '* * *', 'Два.', '⁂', 'Три.', 'Глава 2', 'Чотири.')
    structure = detect(paras, ParseSettings())
    assert titles(structure) == ['Глава 1 (1)', 'Глава 1 (2)', 'Глава 1 (3)', 'Глава 2']
    assert 2 not in structure.prose_indices and 4 not in structure.prose_indices
    assert [s.proposed for s in structure.scenes] == [False, False, False, False]


def test_blank_line_is_not_separator():
    paras = doc('Глава 1', 'Раз.', ('Два.', {'brk': True}), 'Глава 2', 'Три.')
    assert titles(detect(paras, ParseSettings())) == ['Глава 1', 'Глава 2']


def test_prologue_over_50_words():
    paras = doc(prose(60), 'Глава 1', 'А.', 'Глава 2', 'Б.')
    structure = detect(paras, ParseSettings())
    assert titles(structure)[0] == 'Пролог'
    assert structure.front_matter == ()


def test_short_front_matter_kept_aside():
    paras = doc('Присвята коханій.', 'Глава 1', 'А.', 'Глава 2', 'Б.')
    structure = detect(paras, ParseSettings())
    assert structure.front_matter == (0,)
    assert 0 not in structure.prose_indices
    assert titles(structure) == ['Глава 1', 'Глава 2']


def test_title_from_title_style():
    paras = doc(('Мій роман', {'title': True}), 'Глава 1', 'А.', 'Глава 2', 'Б.')
    structure = detect(paras, ParseSettings())
    assert structure.title_suggestion == 'Мій роман'
    assert structure.front_matter == ()


def test_title_from_first_heading_before_chapters():
    paras = doc(('Мій роман', {'h': 0}), ('Глава 1', {'h': 1}), 'А.', ('Глава 2', {'h': 1}), 'Б.')
    assert detect(paras, ParseSettings()).title_suggestion == 'Мій роман'


def test_no_headings_one_chapter_with_warning():
    structure = detect(doc('А.', 'Б.', 'В.'), ParseSettings())
    assert len(structure.scenes) == 1 and structure.chapter_source == 'none'
    assert structure.warnings


def test_long_scene_gets_proposed_split():
    paras = doc(*[prose(100, f'п{i}х') for i in range(60)])
    structure = detect(paras, ParseSettings())
    assert len(structure.scenes) == 3
    assert [s.proposed for s in structure.scenes] == [False, True, True]
    for scene in structure.scenes:
        assert 1800 <= scene.words <= 2200
    assert sum(s.words for s in structure.scenes) == 6000


def test_split_prefers_break_then_non_dialogue():
    paras = doc(*[(prose(100), {}) for _ in range(30)])
    # target for 2 parts is paragraph 15; break at 13 beats the exact boundary 15
    paras[13] = ManuscriptParagraph(13, paras[13].text, (), None, True, False)
    assert split_points(paras, 0, 29, 2) == [13]
    plain = doc(*[prose(100) for _ in range(30)])
    plain[15] = ManuscriptParagraph(15, '— ' + plain[15].text, (), None, False, False)
    assert split_points(plain, 0, 29, 2) == [14]


def test_single_long_paragraph_warns():
    structure = detect(doc(prose(3000)), ParseSettings())
    assert len(structure.scenes) == 1
    assert 'довгий абзац без меж' in structure.scenes[0].warnings


def test_fits_false_triggers_split():
    paras = doc(*[prose(100) for _ in range(20)])
    limit = 1200
    structure = detect(paras, ParseSettings(), fits=lambda text: words(text) <= limit)
    assert len(structure.scenes) == 2
    assert all(s.words <= limit for s in structure.scenes)
    assert structure.scenes[1].proposed


def test_fits_never_true_keeps_split_with_warning():
    structure = detect(doc(prose(10), prose(10)), ParseSettings(), fits=lambda text: False)
    assert len(structure.scenes) == 1  # the word-count baseline for 20 words: one scene, never a forced split
    assert any(s.warnings for s in structure.scenes)


def test_split_search_checks_smaller_k_after_bisection():
    # Fitting is not monotone in k (boundaries snap to paragraphs): the search also tries the three smaller k.
    sizes = [26, 14, 1, 12, 15, 9, 3, 14]
    paras = [ManuscriptParagraph(i, prose(n, f'п{i}х'), (), None, i in (0, 4, 6, 7), False)
             for i, n in enumerate(sizes)]
    assert [words(p.text) for p in paras] == sizes
    structure = detect(paras, ParseSettings(), fits=lambda text: words(text) <= 26)
    assert len(structure.scenes) == 5
    assert all(s.words <= 26 and not s.warnings for s in structure.scenes)


def test_parts_without_chapters_become_scenes():
    paras = doc('Part One', 'First text.', 'Part Two', 'Second text.')
    structure = detect(paras, ParseSettings())
    assert structure.parts == ((0, 'Part One'), (2, 'Part Two'))
    assert titles(structure) == ['Part One', 'Part Two']
    assert [(s.start, s.end, s.part_index) for s in structure.scenes] == [(1, 1, 0), (3, 3, 1)]
    assert structure.prose_indices == (1, 3)
    assert not any('без тексту' in w for w in structure.warnings)


def test_parts_without_chapters_dropped_in_free_edition():
    paras = doc('Part One', 'First text.', 'Part Two', 'Second text.')
    structure = detect(paras, ParseSettings(parts_allowed=False))
    assert structure.parts == ()
    assert structure.dropped == ((0, 'Part One', 'part_heading'), (2, 'Part Two', 'part_heading'))
    assert 'частини доступні у виданні з довгою прозою' in structure.warnings
    assert structure.prose_indices == (1, 3)  # no part heading text inside prose
    assert all(s.part_index is None for s in structure.scenes)


def test_chapter_source_override():
    paras = doc(('Один', {'h': 0}), ('А', {'h': 1}), 'т1.', ('Б', {'h': 1}), 'т2.', ('Два', {'h': 0}), 'т3.')
    structure = detect(paras, ParseSettings(chapter_source=2))
    assert titles(structure) == ['А', 'Б', 'Два']
    assert structure.chapter_source == 'level:2'
    assert structure.title_suggestion == 'Один'
    assert structure.prose_indices == (2, 4, 6)


def test_marker_titles_and_numbers():
    paras = doc('Глава I. Початок', 'А.', 'Розділ перша — Кінець', 'Б.', 'Chapter Three: Dawn', 'В.', 'Глава про щось', 'Г.')
    structure = detect(paras, ParseSettings())
    assert titles(structure) == ['Початок', 'Кінець', 'Dawn']


def test_prose_indices_helper():
    paras = doc('Глава 1', 'А.', '***', 'Б.', 'Глава 2', 'В.')
    assert prose_indices(paras, ParseSettings()) == [1, 3, 5]


def test_epigraph_under_part_goes_to_first_chapter():
    paras = doc('Частина 1', 'Епіграф частини.', ('Глава 1', {}), 'А.', ('Глава 2', {}), 'Б.')
    structure = detect(paras, ParseSettings())
    assert structure.parts == ((0, 'Частина 1'),)
    assert (structure.scenes[0].start, structure.scenes[0].end) == (1, 3)
    assert structure.front_matter == ()
    assert 1 in structure.prose_indices


def test_lone_higher_heading_is_scene_not_part():
    paras = doc(('Один', {'h': 1}), 'А.', ('Два', {'h': 1}), 'Б.', ('Епілог', {'h': 0}), 'Кінець.')
    structure = detect(paras, ParseSettings())
    assert structure.parts == ()
    assert titles(structure) == ['Один', 'Два', 'Епілог']
    assert structure.scenes[2].part_index is None


def test_part_without_chapters_becomes_scene():
    paras = doc('Глава 1', 'А.', 'Глава 2', 'Б.', 'Частина 2', 'Текст частини.')
    structure = detect(paras, ParseSettings())
    assert titles(structure) == ['Глава 1', 'Глава 2', 'Частина 2']
    assert structure.scenes[2].part_index == 0


def test_every_prose_paragraph_is_in_a_scene_or_front_matter():
    fixtures = [
        doc('Присвята.', 'Частина 1', 'Епіграф.', 'Глава 1', 'А.', '***', 'Б.', 'Частина 2', 'В.', 'Глава 2', 'Г.'),
        doc(('Назва', {'h': 0}), ('Один', {'h': 1}), 'А.', ('Два', {'h': 1}), 'Б.', ('Епілог', {'h': 0}), 'В.', 'Г.'),
        doc('Вступ.', 'Глава 1', 'А.', 'Частина 2', 'Епіграф.', 'Частина 3', 'Х.', 'Глава 2', 'Б.'),
        doc('А.', 'Б.', 'Частина 1', 'В.'),
        doc(('Назва', {'title': True}), ('Підназва', {'title': True}), 'Глава 1', 'А.', ('Ще назва', {'title': True}),
            'Глава 2', 'Б.'),
    ]
    for paras in fixtures:
        for settings in (ParseSettings(), ParseSettings(parts_allowed=False)):
            structure = detect(paras, settings)
            accounted = set(structure.prose_indices) | set(structure.front_matter)
            first_title = next((p.index for p in paras if p.is_title), None)
            plain = {p.index for p in paras if p.heading_level is None and p.index != first_title
                     and p.text[0] not in '*' and not p.text.startswith(('Частина', 'Глава'))}
            assert plain <= accounted, (settings, plain - accounted)
            assert not set(structure.prose_indices) & set(structure.front_matter)
            first = next((q.index for q in paras if q.heading_level is not None
                          or q.text.startswith(('Частина', 'Глава'))), len(paras))
            assert all(i < first for i in structure.front_matter), structure.front_matter


def test_fits_never_true_on_long_chapter_does_not_shred():
    paras = doc(*[prose(100, f'п{i}х') for i in range(100)])
    structure = detect(paras, ParseSettings(), fits=lambda text: False)
    assert len(structure.scenes) == 4  # base split for 10 000 words
    assert any('Архіваріуса' in w for w in structure.warnings)


def test_split_large_chapter_is_fast():
    import time
    paras = doc(*[prose(100, f'п{i}х') for i in range(3000)])
    calls = []

    def fits(text):
        calls.append(1)
        return words(text) <= 3000

    started = time.perf_counter()
    structure = detect(paras, ParseSettings(), fits=fits)
    assert time.perf_counter() - started < 5
    assert len(calls) < 200
    assert len(structure.scenes) == 120


def test_cyrillic_roman_numerals():
    paras = doc('Розділ ІІ', 'А.', 'Розділ ХІV. Назва', 'Б.', 'Частина ХІV', 'В.')
    structure = detect(paras, ParseSettings())
    assert titles(structure)[:2] == ['Розділ ІІ', 'Назва']
    assert structure.parts == ((4, 'Частина ХІV'),)


def test_word_table_of_contents_is_dropped():
    from storygen.publication.manuscript_read import read_manuscript
    from tests.publication.manuscript_fixtures import T, docx, para, style
    toc = ''.join(f'<w:p><w:pPr><w:pStyle w:val="TOC1"/></w:pPr><w:r>{T}{name}</w:t><w:tab/>{T}{page}</w:t></w:r></w:p>'
                  for name, page in (('Глава 1', 3), ('Глава 2', 9)))
    text = 'Звичайний текст абзацу, досить довгий для сцени. ' * 3
    body = para('Зміст', 'TOCHeading') + toc + para('Глава 1', 'H') + para(text) + para('Глава 2', 'H') + para(text)
    styles = [style('H', 'heading 1'), style('TOCHeading', 'TOC Heading', based_on='H'), style('TOC1', 'toc 1')]
    paragraphs = read_manuscript(docx(body, styles), 'b.docx').paragraphs
    structure = detect(paragraphs, ParseSettings())
    assert titles(structure) == ['Глава 1', 'Глава 2']
    assert [(index, reason) for index, _, reason in structure.dropped] == [(0, 'toc'), (1, 'toc'), (2, 'toc')]
    assert structure.front_matter == () and not any('без тексту' in w for w in structure.warnings)
    # without styles.xml the conventional style ids still mark the table of contents
    bare = read_manuscript(docx(body), 'b.docx').paragraphs
    assert [p.index for p in bare if p.skip == 'toc'] == [0, 1, 2]


def test_only_first_title_paragraph_is_the_title():
    paras = doc(('Назва', {'title': True}), ('Підзаголовок', {'title': True}), ('Автор', {'title': True}),
                'Глава 1', prose(60), 'Глава 2', ('Ще один титул', {'title': True}), 'Б.')
    structure = detect(paras, ParseSettings())
    assert structure.title_suggestion == 'Назва'
    assert structure.front_matter == (1, 2)
    assert structure.prose_indices == (4, 6, 7)


def test_long_titles_are_clamped():
    long = 'Дуже довгий заголовок ' * 17  # 374 chars
    paras = doc((long * 2, {'title': True}), (long, {'h': 0}), prose(1000, 'а'), prose(1000, 'б'), prose(1000, 'в'),
                ('Глава друга', {'h': 0}), 'Б.')
    structure = detect(paras, ParseSettings())
    assert len(structure.title_suggestion) <= 300 and structure.title_suggestion.endswith('…')
    first, second = structure.scenes[:2]
    assert first.title.endswith('… (1)') and second.title.endswith('… (2)')
    assert all(len(s.title) <= 200 for s in structure.scenes)
    single = detect(doc((long, {'h': 0}), 'А.', (long + 'x', {'h': 0}), 'Б.'), ParseSettings())
    assert all(190 < len(s.title) <= 200 and s.title.endswith('…') for s in single.scenes)


def test_standalone_chapters_in_marker_mode():
    expected = ['Пролог', 'Глава 1', 'Глава 2', 'Епілог']
    paras = doc(('Пролог', {'h': 0}), 'А.', ('Глава 1', {'h': 0}), 'Б.', ('Глава 2', {'h': 0}), 'В.', ('Епілог', {'h': 0}), 'Г.')
    structure = detect(paras, ParseSettings())
    assert structure.chapter_source == 'markers' and titles(structure) == expected
    assert structure.title_suggestion is None and structure.prose_indices == (1, 3, 5, 7)
    under_title = doc(('Назва книги', {'h': 0}), ('Пролог', {'h': 1}), 'А.', ('Глава 1', {'h': 1}), 'Б.',
                      ('Глава 2', {'h': 1}), 'В.', ('Епілог', {'h': 1}), 'Г.')
    structure = detect(under_title, ParseSettings())
    assert titles(structure) == expected and structure.title_suggestion == 'Назва книги'
    assert structure.prose_indices == (2, 4, 6, 8)
    plain = detect(doc('ПРОЛОГ.', 'А.', 'Глава 1', 'Б.', 'Глава 2', 'В.', 'Afterword', 'Г.', 'Пролог до всього цього', 'Д.'))
    assert titles(plain) == ['ПРОЛОГ', 'Глава 1', 'Глава 2', 'Afterword']
    assert plain.scenes[-1].end == 9  # a longer paragraph that starts with the word is prose


def test_standalone_word_is_never_the_title_suggestion():
    paras = doc(('Пролог', {'h': 0}), 'А.', ('Один', {'h': 1}), 'Б.', ('Два', {'h': 1}), 'В.')
    structure = detect(paras, ParseSettings())
    assert structure.title_suggestion is None and titles(structure) == ['Пролог', 'Один', 'Два']
    assert detect(doc('Пролог', 'А.', 'Глава 1', 'Б.')).chapter_source == 'none'  # the word does not count as a marker


def test_roles_cover_every_paragraph():
    paras = doc(('Назва', {'title': True}), 'Присвята.', 'Частина 1', 'Глава 1', 'А.', '***', 'Б.', 'Глава 2', 'В.')
    structure = detect(paras, ParseSettings())
    assert structure.roles == ('title', 'front_matter', 'part_heading', 'chapter_heading', 'prose', 'separator', 'prose',
                               'chapter_heading', 'prose')
    free = detect(paras, ParseSettings(parts_allowed=False))
    assert free.roles[2] == 'dropped'
