"""MEMORY-LOCATIONS-S01: the «Локація:» line of a plan gives location paths; identity is the normalized full path."""
import pytest

from storygen.locations import (canonical, duplicate_pairs, location_id, neighbourhood, normalize, parse_locations, prefixes,
    similar, Place)



@pytest.mark.req('MEMORY-LOCATIONS')
def test_commas_semicolons_arrows_and_sequence_words_separate_locations():
    assert parse_locations('Дім, двір; сад → озеро потім ліс далі поле згодом міст') == [
        ('Дім',),('двір',),('сад',),('озеро',),('ліс',),('поле',),('міст',)]
    assert parse_locations('House then yard later street') == [('House',),('yard',),('street',)]
    assert parse_locations('дім Потім двір') == [('дім',),('двір',)]


@pytest.mark.req('MEMORY-LOCATIONS')
def test_i_stays_inside_a_name_while_ta_and_and_separate():
    assert parse_locations('Сад і город, двір та хлів') == [('Сад і город',),('двір',),('хлів',)]
    assert parse_locations('Pier and lighthouse') == [('Pier',),('lighthouse',)]
    assert parse_locations('Квартира Бориса (темна кімната з монітором) та техвідсік космічної станції') == [
        ('Квартира Бориса (темна кімната з монітором)',),('техвідсік космічної станції',)]
    assert parse_locations('Дім ТА двір / комора') == [('Дім',),('двір','комора')]


@pytest.mark.req('MEMORY-LOCATIONS')
def test_ta_and_and_inside_quotes_or_brackets_stay_in_the_name():
    # Quotes at the edge of a part are trimmed as before (normalize), so the closing one goes.
    assert parse_locations('Бар «Ніч та день» та вулиця') == [('Бар «Ніч та день',),('вулиця',)]
    assert parse_locations('Готель "Bed and Breakfast" and pier') == [('Готель "Bed and Breakfast',),('pier',)]
    assert parse_locations('Кафе “Кава та книжки” біля моря') == [('Кафе “Кава та книжки” біля моря',)]
    assert parse_locations('Хата (кухня та комора) та двір') == [('Хата (кухня та комора)',),('двір',)]
    # Quotes are judged on the whole value: a comma inside still separates, as before, but does not reset them.
    assert parse_locations('Hotel "Rooms, Bed and Breakfast" and pier') == [
        ('Hotel "Rooms',),('Bed and Breakfast',),('pier',)]
    assert parse_locations('Хата (кухня, сіни та комора) та двір') == [('Хата (кухня',),('сіни та комора)',),('двір',)]
    # An unclosed quote or bracket protects the rest of the value instead of cutting a name in half.
    assert parse_locations('Бар «Ніч та день') == [('Бар «Ніч та день',)]
    assert parse_locations('Хата (кухня та комора') == [('Хата (кухня та комора',)]


@pytest.mark.req('MEMORY-LOCATIONS')
def test_ta_and_and_inside_a_word_are_not_separators():
    assert parse_locations('Таверна та станція') == [('Таверна',),('станція',)]
    assert parse_locations('Island and Sandbank') == [('Island',),('Sandbank',)]
    assert parse_locations('Стара хата, Мата') == [('Стара хата',),('Мата',)]


@pytest.mark.req('MEMORY-LOCATIONS')
def test_sequence_word_inside_a_word_is_not_a_separator():
    assert parse_locations('Подалі від дому') == [('Подалі від дому',)]


@pytest.mark.req('MEMORY-LOCATIONS')
def test_slash_nests_a_location():
    assert parse_locations('Квартира Джорджа / вітальня, двір') == [('Квартира Джорджа','вітальня'),('двір',)]
    assert parse_locations('Квартира Джорджа/вітальня') == [('Квартира Джорджа','вітальня')]
    assert prefixes(('А','Б','В')) == [('А',),('А','Б'),('А','Б','В')]


@pytest.mark.req('MEMORY-LOCATIONS')
def test_empty_values_give_no_locations():
    assert parse_locations('') == []
    assert parse_locations(' , ; → потім ') == []
    assert parse_locations('Дім / , двір') == [('Дім',),('двір',)]


@pytest.mark.req('MEMORY-LOCATIONS')
def test_repeats_by_key_are_dropped_in_order():
    assert parse_locations('Дім, двір, дім.') == [('Дім',),('двір',)]


@pytest.mark.req('MEMORY-LOCATIONS')
def test_normalize_ignores_case_spaces_quotes_and_final_punctuation():
    assert normalize(('  «Маєток  Джорджа»', 'Вітальня.')) == 'маєток джорджа / вітальня'
    assert normalize(('Маєток Джорджа',)) != normalize(('Маєток Джорджа біля озера',))


@pytest.mark.req('MEMORY-LOCATIONS')
def test_id_is_deterministic_per_story_and_key():
    key=normalize(('Дім',))
    assert location_id('s1',key) == location_id('s1',key)
    assert location_id('s1',key) != location_id('s2',key)
    assert location_id('s1',key).startswith('loc_') and len(location_id('s1',key)) == 20


@pytest.mark.req('MEMORY-LOCATIONS')
@pytest.mark.parametrize('a,b,expected',[
    ('Маєток / вітальня','Квартира / вітальня',True),     # the same leaf
    ('Маєток Джорджа','Маєток Джорджа біля озера',True),  # the words of one inside the other
    ('Квартира Джорджа','Квартира Джоржа',True),          # a small edit distance
    ('Дім','Ліс',False),
    ('Квартира Джорджа','Офіс Марти',False),
])
def test_similar(a,b,expected):
    assert similar(a,b) is expected


class Card:
    def __init__(self,path,merged_into=None):
        self.id=self.key=path.lower();self.merged_into=merged_into
        self.parent_id=self.key.rsplit(' / ',1)[0] if ' / ' in self.key else None


@pytest.mark.req('MEMORY-LOCATIONS')
@pytest.mark.parametrize('paths,expected',[
    pytest.param(['Дім','Дім / кухня','Дім / спальня'],[],id='places_of_one_house'),
    pytest.param(['Дім','Дім / кухня','Дім / кухня літня'],[('дім / кухня','дім / кухня літня')],id='alike_under_one_parent'),
    pytest.param(['Готель','Готель / номер 1','Готель / номер 2'],[],id='other_numbers'),
    pytest.param(['Готель','Готель / номер 1','Готель / номер 1 люкс'],[('готель / номер 1','готель / номер 1 люкс')],id='the_same_number'),
    pytest.param(['Дім','Дім / коридор','Школа','Школа / коридор'],[],id='corridors_of_two_houses'),
    pytest.param(['Дім','Дім / коридор','Дім на узвозі','Дім на узвозі / коридор'],
                 [('дім','дім на узвозі'),('дім / коридор','дім на узвозі / коридор')],id='corridors_of_look_alikes'),
    pytest.param(['Дім','Дім / кухня','Кухня'],[('дім / кухня','кухня')],id='a_bare_name_with_one_nested'),
    pytest.param(['Дім','Дім / кухня','Кухня літня'],[],id='a_bare_name_only_similar'),
    pytest.param(['Дім','Дім / кухня','Хата','Хата / кухня','Кухня'],[],id='a_bare_name_with_two_nested'),
    pytest.param(['Дім','Дім / дім'],[],id='a_place_inside'),
])
def test_duplicate_pairs(paths,expected):
    assert duplicate_pairs({c.id:c for c in map(Card,paths)})==expected


@pytest.mark.req('MEMORY-LOCATIONS')
def test_duplicate_pairs_read_parents_through_merges_and_skip_merged_cards():
    cards=[Card('Дім'),Card('Дім / кухня'),Card('Хата',merged_into='дім'),Card('Хата / кухня'),Card('Дім / кухонька',merged_into='дім / кухня')]
    assert duplicate_pairs({c.id:c for c in cards})==[('дім / кухня','хата / кухня')]


@pytest.mark.req('MEMORY-LOCATIONS')
def test_canonical_follows_merges_and_stops_on_a_cycle():
    assert canonical({'a':'b','b':'c','c':None},'a') == 'c'
    assert canonical({'a':'b','b':'a'},'a') in {'a','b'}
    assert canonical({},'x') == 'x'


@pytest.mark.req('MEMORY-LOCATIONS')
def test_neighbourhood_has_ancestors_descendants_and_merged_ids():
    places={'h':Place('h',None,None),'k':Place('k','h',None),'t':Place('t','k',None),'o':Place('o',None,None),
            'm':Place('m',None,'k'),'y':Place('y',None,None)}
    assert neighbourhood(places,['k']) == sorted(['h','k','t','m'])
    assert neighbourhood(places,['m']) == sorted(['h','k','t','m'])
    assert neighbourhood(places,[]) == []
