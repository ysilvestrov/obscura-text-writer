"""LOCATION-DETAILS-S01: the pure place-detail rule, the marks in the domain and the guidance lines."""
import json

import pytest
from pydantic import ValidationError

from storygen.domain import LocationDetailMark as Mark, Story
from storygen.generation.context_labels import label
from storygen.memory.place_details import SceneDetails, is_candidate, location_lines, scene_details
from storygen.memory.projection import MemoryItem


def item(cid, section, text, chars=(), locs=(), scene=None):
    return MemoryItem(claim_id=cid, section=section, owner=None, line='— ' + text, text=text,
                      character_ids=tuple(chars), slot=None, source_scene=scene, location_ids=tuple(locs))


@pytest.mark.req('LOCATION-DETAILS')
def test_auto_rule_takes_only_states_without_characters():
    assert is_candidate(item('s', 'character_states', 'Один монітор', locs=('L',)), None)
    assert not is_candidate(item('p', 'character_states', 'Олег сидить', chars=('o',), locs=('L',)), None)
    assert not is_candidate(item('f', 'facts', 'Маяк видно', locs=('L',)), None)


@pytest.mark.req('LOCATION-DETAILS')
def test_shown_mark_admits_facts_and_hidden_or_timeline_or_core_never():
    assert is_candidate(item('f', 'facts', 'Маяк видно', locs=('L',)), Mark(mode='shown'))
    assert not is_candidate(item('s', 'character_states', 'Монітор', locs=('L',)), Mark(mode='hidden'))
    assert not is_candidate(item('t', 'timeline', 'Прийшли', locs=('L',)), Mark(mode='shown'))
    assert not is_candidate(item('c', 'core', 'Одяг', locs=('L',)), Mark(mode='shown'))


@pytest.mark.req('LOCATION-DETAILS')
def test_record_without_a_shown_location_is_not_a_detail():
    d = scene_details([item('s', 'character_states', 'Монітор', locs=('X',))], ['L'], {}, {})
    assert d == SceneDetails.EMPTY and d.metrics() is None and d.selector_value() == {}


@pytest.mark.req('LOCATION-DETAILS')
def test_multi_location_record_shows_once_under_the_most_specific():
    rec = item('s', 'character_states', 'Дим', locs=('A', 'AB'))
    assert [p.location_id for ps in scene_details([rec], ['A', 'AB'], {}, {}).shown.values() for p in ps] == ['AB']
    moved = scene_details([rec], ['A', 'AB'], {'s': Mark(hidden_at=['AB'])}, {})
    assert list(moved.shown) == ['A']


@pytest.mark.req('LOCATION-DETAILS')
def test_merged_card_detail_goes_under_the_target_and_old_hidden_at_still_hides():
    # items are already canonical (the resolver): location 'new'; hidden_at holds the old 'old', merged {'old': 'new'}
    rec = item('s', 'character_states', 'Дим', locs=('new',))
    assert list(scene_details([rec], ['new'], {}, {'old': 'new'}).shown) == ['new']
    assert scene_details([rec], ['new'], {'s': Mark(hidden_at=['old'])}, {'old': 'new'}).shown == {}


@pytest.mark.req('LOCATION-DETAILS')
def test_newest_first_twelve_per_location_and_more_count():
    recs = [item(f's{i}', 'character_states', f'Річ {i}', locs=('L',), scene=i) for i in range(14)]
    d = scene_details(recs, ['L'], {}, {})
    assert [p.claim_id for p in d.shown['L']] == [f's{i}' for i in range(13, 1, -1)]   # newest first: s13 … s2
    assert d.omitted == {'L': 2} and d.metrics() == {'shown': 12, 'omitted': 2}


@pytest.mark.req('LOCATION-DETAILS')
def test_char_budget_walks_from_the_most_specific_location():
    recs = [item('big', 'character_states', 'я' * 1500, locs=('AB',), scene=1),
            item('a1', 'character_states', 'б' * 400, locs=('A',), scene=3),
            item('a2', 'character_states', 'в' * 400, locs=('A',), scene=2)]
    d = scene_details(recs, ['A', 'AB'], {}, {})
    assert [p.claim_id for p in d.shown['AB']] == ['big']
    assert [p.claim_id for p in d.shown['A']] == ['a1']
    assert d.omitted == {'A': 1}


@pytest.mark.req('LOCATION-DETAILS')
def test_over_budget_first_detail_ends_its_location_and_walk_continues():
    recs = [item('huge', 'character_states', 'я' * 2001, locs=('AB',), scene=5),
            item('a1', 'character_states', 'б' * 10, locs=('A',), scene=1)]
    d = scene_details(recs, ['A', 'AB'], {}, {})
    assert list(d.shown) == ['A'] and d.omitted == {'AB': 1}


@pytest.mark.req('LOCATION-DETAILS')
def test_shown_mark_text_selector_and_none_scene_is_oldest():
    recs = [item('old', 'facts', 'Давній', locs=('L',), scene=None), item('new', 'facts', 'Новий', locs=('L',), scene=1)]
    d = scene_details(recs, ['L'], {'old': Mark(mode='shown'), 'new': Mark(mode='shown')}, {})
    assert [p.claim_id for p in d.shown['L']] == ['new', 'old'] and d.shown['L'][0].text == 'Новий'
    assert d.claim_ids == frozenset({'new', 'old'})
    assert d.selector_value() == {'new': json.dumps(['L', 'Новий'], ensure_ascii=False, separators=(',', ':')),
                                  'old': json.dumps(['L', 'Давній'], ensure_ascii=False, separators=(',', ':'))}


@pytest.mark.req('LOCATION-DETAILS')
def test_lines_render_under_the_path_in_both_languages():
    d = scene_details([item('s', 'character_states', 'Один монітор', locs=('L',))], ['L'], {}, {})
    assert location_lines([('L', 'Дім / кухня', 'Тісна.')], d, 'uk') == ['— Дім / кухня: Тісна.', '  · у пам’яті: Один монітор']
    assert location_lines([('L', 'Дім', '')], SceneDetails.EMPTY, 'uk') == ['— Дім']
    assert label('place_detail', 'en', text='x') == '  · in memory: x'
    recs = [item(f's{i}', 'character_states', f'T{i}', locs=('L',), scene=i) for i in range(14)]
    lines = location_lines([('L', 'Home', 'Small.')], scene_details(recs, ['L'], {}, {}), 'en')
    assert lines[0] == '— Home: Small.' and lines[1] == '  · in memory: T13' and lines[-1] == '  · …2 more (Locations page)'
    assert label('place_details_more', 'uk', count=2) == '  · …ще 2 (сторінка «Локації»)'


@pytest.mark.req('LOCATION-DETAILS')
def test_story_without_marks_keeps_its_payload_and_mark_rejects_duplicates():
    story = Story(id='x', title='T')
    assert 'location_detail_marks' not in story.model_dump_json()
    with pytest.raises(ValidationError):
        Mark(hidden_at=['a', 'a'])
    with pytest.raises(ValidationError):
        Mark(hidden_at=[' '])
    with pytest.raises(ValidationError):
        Mark(hidden_at=['x' * 65])
    assert 'location_detail_marks' in Story(id='x', title='T', location_detail_marks={'c': Mark(mode='shown')}).model_dump_json()


@pytest.mark.req('LOCATION-DETAILS')
def test_record_rule_table_and_is_candidate_delegates():
    from storygen.memory.place_details import record_rule
    marks = {None: None, 'empty': Mark(), 'auto': Mark(mode='auto'), 'shown': Mark(mode='shown'), 'hidden': Mark(mode='hidden')}
    for section in ('facts', 'character_states', 'open_threads', 'timeline', 'core'):
        for chars in ((), ('o',)):
            for name, mark in marks.items():
                if section in ('core', 'timeline') or name == 'hidden':
                    expected = False
                elif name == 'shown':
                    expected = True
                else:
                    expected = section == 'character_states' and not chars
                assert record_rule(section, chars, mark) is expected, (section, chars, name)
                assert is_candidate(item('x', section, 'Т', chars=chars, locs=('L',)), mark) is expected, (section, chars, name)


@pytest.mark.req('LOCATION-DETAILS')
def test_multiline_description_keeps_details_after_its_last_line():   # Р27
    d = scene_details([item('s', 'character_states', 'Монітор', locs=('L',))], ['L'], {}, {})
    assert location_lines([('L', 'Дім', 'Тісна.\nОдин монітор')], d, 'uk') == ['— Дім: Тісна.\nОдин монітор', '  · у пам’яті: Монітор']
