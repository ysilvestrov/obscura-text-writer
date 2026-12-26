import json

import pytest
from pydantic import ValidationError

from storygen.location_entries import (EntrySource, LocationConflict, LocationEntry, anchor_position, current_entries,
                                      location_lines, merge_disagreements, norm, says_nothing)
from storygen.storage.locations import StoryLocation


def test_entry_text_limit_by_aspect():
    LocationEntry(id='e1',aspect='general',text='а'*2000,availability='timeless',origin='author')
    with pytest.raises(ValidationError):LocationEntry(id='e2',aspect='floor',text='а'*301,availability='timeless',origin='author')
    with pytest.raises(ValidationError):LocationEntry(id='e3',aspect='general',text='а'*2001,availability='timeless',origin='author')


def test_from_scene_needs_scene_and_timeless_has_none():
    with pytest.raises(ValidationError):LocationEntry(id='e1',aspect='floor',text='плитка',availability='from_scene',origin='author')
    with pytest.raises(ValidationError):LocationEntry(id='e1',aspect='floor',text='плитка',availability='timeless',available_from_scene_id='s1',origin='author')


def test_model_and_memory_entries_need_a_source():
    with pytest.raises(ValidationError):LocationEntry(id='e1',aspect='floor',text='плитка',availability='from_scene',available_from_scene_id='s1',origin='memory')
    with pytest.raises(ValidationError):LocationEntry(id='e1',aspect='floor',text='плитка',availability='timeless',origin='model')


def test_conflict_only_for_single_aspects():
    with pytest.raises(ValidationError):LocationConflict(id='c1',aspect='furniture',entry_id='e1',text='диван',quote='q',origin='memory')


def test_empty_entries_keep_the_old_payload():
    card=StoryLocation(id='loc_1',story_id='s',path='Кухня',key='кухня',created_at='2026-12-18T00:00:00+00:00')
    assert 'entries' not in card.model_dump_json() and 'conflicts' not in card.model_dump_json()


def test_entries_round_trip_and_empty_sources_are_not_written():
    entry=LocationEntry(id='e1',aspect='floor',text='плитка',availability='timeless',origin='author')
    card=StoryLocation(id='loc_1',story_id='s',path='Кухня',key='кухня',created_at='t',entries=[entry])
    raw=card.model_dump_json()
    assert '"sources"' not in raw
    assert StoryLocation.model_validate_json(raw).entries==[entry]


@pytest.mark.req('LOCATION-ENTRIES')
def test_entry_source_defaults_are_not_written():
    assert EntrySource(scene_id='s1',quote='q').model_dump(mode='json')=={'scene_id':'s1','quote':'q'}


@pytest.mark.req('LOCATION-ENTRIES')
def test_entry_source_by_model_and_plan_kind_are_written():
    source=EntrySource(scene_id='s1',quote='q',by='model',kind='plan')
    assert source.model_dump(mode='json')=={'scene_id':'s1','quote':'q','by':'model','kind':'plan'}


@pytest.mark.req('LOCATION-ENTRIES')
def test_old_source_payload_loads_with_defaults():
    source=EntrySource.model_validate_json('{"scene_id":"s1","quote":"q"}')
    assert (source.by,source.kind)==('memory','prose')


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('field',[{'by':'author'},{'kind':'note'}])
def test_entry_source_rejects_an_unknown_by_or_kind(field):
    with pytest.raises(ValidationError):EntrySource(scene_id='s1',quote='q',**field)


def test_norm():
    assert norm(' «Світла»  плитка… ')=='світла плитка'
    assert norm('Двері — з табличкою.')=='двері - з табличкою'


POS={'s1':0,'s2':1,'s3':2,'s4':3,'s5':4}
POS_WITHOUT_S3={k:v for k,v in POS.items() if k!='s3'}


def e(aspect,text,scene=None,id=None):
    return LocationEntry(id=id or f'e_{aspect}_{text}',aspect=aspect,text=text,origin='author',
                         availability='from_scene' if scene else 'timeless',available_from_scene_id=scene)


def card(id,entries,merged_into=None):
    return StoryLocation(id=id,story_id='s',path=id,key=id,merged_into=merged_into,created_at='t',entries=entries)


def texts(result):
    return {cid:[(x.aspect,x.text) for x in items] for cid,items in result.items()}


cards={'loc_k':card('loc_k',[e('floor','плитка'),e('floor','мармур','s3'),e('furniture','стіл','s4')])}
merged_cards={
    'loc_target':card('loc_target',[e('floor','плитка','s4')]),
    'loc_old':card('loc_old',[e('floor','лінолеум')],merged_into='loc_target'),
}


def test_renovation_latest_anchor_wins():
    assert texts(current_entries(cards,['loc_k'],POS,1))=={'loc_k':[('floor','плитка')]}
    assert texts(current_entries(cards,['loc_k'],POS,2))=={'loc_k':[('floor','мармур')]}


def test_entry_of_a_later_scene_is_not_shown_earlier():
    assert texts(current_entries(cards,['loc_k'],POS,1))=={'loc_k':[('floor','плитка')]}


def test_trashed_anchor_hides_the_entry():
    assert texts(current_entries(cards,['loc_k'],POS_WITHOUT_S3,4))=={'loc_k':[('floor','плитка'),('furniture','стіл')]}


def test_merge_disagreement_keeps_the_target_entry():
    assert texts(current_entries(merged_cards,['loc_target'],POS,4))=={'loc_target':[('floor','плитка')]}


def test_merge_disagreement_without_target_entry_takes_the_earliest_anchor():
    cs={'t':card('t',[]),'a':card('a',[e('floor','лінолеум','s2')],'t'),'b':card('b',[e('floor','паркет','s1')],'t')}
    assert texts(current_entries(cs,['t'],POS,4))=={'t':[('floor','паркет')]}


def test_merge_agreement_takes_the_latest_anchor():
    cs={'t':card('t',[e('floor','Плитка.','s1')]),'a':card('a',[e('floor','плитка','s3')],'t')}
    assert [(x.id,x.text) for x in current_entries(cs,['t'],POS,4)['t']]==[('e_floor_плитка','плитка')]


def test_multi_aspect_entries_all_stay_in_aspect_order():
    cs={'t':card('t',[e('furniture','стіл',id='b'),e('layout','відкрите',id='z'),e('furniture','шафа','s2',id='a')])}
    assert texts(current_entries(cs,['t'],POS,4))=={'t':[('layout','відкрите'),('furniture','стіл'),('furniture','шафа')]}


def test_card_without_entries_is_present_and_empty():
    assert current_entries({'t':card('t',[])},['t'],POS,0)=={'t':[]}


def test_anchor_position():
    assert anchor_position(e('floor','а'),POS)==-1
    assert anchor_position(e('floor','а','s3'),POS)==2
    assert anchor_position(e('floor','а','s3'),POS_WITHOUT_S3) is None


def test_lines_and_limit():
    assert location_lines([('Пентхаус / Кухня',[e('floor','плитка'),e('furniture','довга стільниця')])],'uk')==[
        '— Пентхаус / Кухня','  · покриття: плитка','  · меблі: довга стільниця']
    lines=location_lines([('Кухня',[e('furniture','х'*290) for _ in range(8)])],'uk')
    assert lines[-1]=='…ще 2 (сторінка «Локації»)' and len(lines)==8


def test_lines_english_and_path_without_entries():
    assert location_lines([('Hall',[]),('Kitchen',[e('floor','tile')])],'en',limit=3)==[
        '— Hall','— Kitchen','…1 more (Locations page)']
    assert location_lines([('Hall',[]),('Kitchen',[e('floor','tile')])],'en')==[
        '— Hall','— Kitchen','  · floor or ground: tile']


def test_merge_disagreement_keeps_the_target_entry_even_when_a_merged_anchor_is_later():
    cs={'t':card('t',[e('floor','плитка')]),'a':card('a',[e('floor','лінолеум','s4')],'t')}
    assert texts(current_entries(cs,['t'],POS,4))=={'t':[('floor','плитка')]}


def test_merge_disagreement_keeps_the_latest_own_entry_of_the_target():
    cs={'t':card('t',[e('floor','плитка'),e('floor','мармур','s2')]),'a':card('a',[e('floor','лінолеум','s5')],'t')}
    assert texts(current_entries(cs,['t'],{**POS,'s5':5},5))=={'t':[('floor','мармур')]}


def test_limit_counts_only_the_entry_text():
    assert location_lines([('Кухня',[e('general','х'*2000)])],'uk')==['— Кухня','  · загальне: '+'х'*2000]


def test_general_over_the_limit_is_removed_wherever_it_stands_and_the_other_entries_stay():
    assert location_lines([('Кухня',[e('floor','п'),e('general','х'*2000)])],'uk')==[
        '— Кухня','  · покриття: п','…ще 1 (сторінка «Локації»)']
    assert location_lines([('Кухня',[e('general','х'*2000),e('floor','п')])],'uk')==[
        '— Кухня','  · покриття: п','…ще 1 (сторінка «Локації»)']


def test_long_ancestor_entry_does_not_hide_the_scene_place():
    rows=[('Дім',[e('walls','сірі'),e('general','х'*2000)]),('Дім / кухня',[e('floor','плитка')])]
    assert location_lines(rows,'uk')==[
        '— Дім','  · стіни: сірі','— Дім / кухня','  · покриття: плитка','…ще 1 (сторінка «Локації»)']


def test_merge_disagreement_does_not_depend_on_the_scene_position():
    shown=[texts(current_entries(merged_cards,['loc_target'],POS,position))['loc_target'] for position in range(5)]
    assert shown==[[],[],[],[('floor','плитка')],[('floor','плитка')]]


def test_target_own_entry_anchored_later_than_the_scene_hides_the_aspect():
    cs={'t':card('t',[e('floor','плитка','s4'),e('walls','сірі')]),'a':card('a',[e('floor','лінолеум')],'t')}
    assert texts(current_entries(cs,['t'],POS,1))=={'t':[('walls','сірі')]}


def test_merge_disagreement_without_target_entry_takes_the_earliest_anchor_of_the_group_even_when_a_later_one_is_available():
    cs={'t':card('t',[]),'a':card('a',[e('floor','паркет'),e('floor','лінолеум','s2')],'t'),'b':card('b',[e('floor','лінолеум','s4')],'t')}
    assert texts(current_entries(cs,['t'],POS,1))=={'t':[('floor','паркет')]}


def test_merge_disagreements_are_the_single_aspects_with_different_texts_across_cards():
    cs={'t':card('t',[e('floor','плитка','s4'),e('walls','сірі'),e('furniture','стіл')]),
        'a':card('a',[e('floor','лінолеум'),e('walls','Сірі.'),e('furniture','шафа')],'t'),
        'b':card('b',[e('ceiling','біла')],'t')}
    assert merge_disagreements(cs,'t',POS)=={'floor'}
    assert merge_disagreements({'t':card('t',[e('floor','плитка'),e('floor','мармур','s3')])},'t',POS)==set()


def test_transitive_merge_shows_entries_of_all_cards_under_the_target():
    cs={'z':card('z',[e('furniture','стіл')]),'y':card('y',[e('furniture','шафа')],'z'),'x':card('x',[e('furniture','ліжко')],'y')}
    assert texts(current_entries(cs,['z'],POS,0))=={'z':[('furniture','ліжко'),('furniture','стіл'),('furniture','шафа')]}


def test_identical_histories_are_not_a_disagreement():
    cs={'t':card('t',[]),
        'a':card('a',[e('floor','лінолеум',id='a1'),e('floor','паркет','s3',id='a2')],'t'),
        'b':card('b',[e('floor','лінолеум',id='b1'),e('floor','паркет','s3',id='b2')],'t')}
    assert merge_disagreements(cs,'t',POS)==set()
    assert [texts(current_entries(cs,['t'],POS,p))['t'] for p in range(5)]==[
        [('floor','лінолеум')],[('floor','лінолеум')],[('floor','паркет')],[('floor','паркет')],[('floor','паркет')]]


def test_target_entry_anchored_in_trash_does_not_hide_the_aspect():
    cs={'t':card('t',[e('floor','плитка','s3',id='t1')]),'a':card('a',[e('floor','лінолеум',id='a1')],'t')}
    assert texts(current_entries(cs,['t'],POS_WITHOUT_S3,4))=={'t':[('floor','лінолеум')]}


@pytest.mark.req('LOCATION-ENTRIES')
def test_target_entry_anchored_in_trash_does_not_make_a_disagreement_that_hides_a_later_entry():
    # The PR 1 corner (design §2, PR 3 amendment): the target's only floor entry is anchored in the trash; card b has a
    # timeless floor and a later renovation. Only b counts, so there is no disagreement and the renovation shows from s4.
    cs={'t':card('t',[e('floor','плитка','s3',id='t1')]),
        'b':card('b',[e('floor','лінолеум',id='b1'),e('floor','паркет','s4',id='b2')],'t')}
    assert merge_disagreements(cs,'t',POS_WITHOUT_S3)==set()
    assert [texts(current_entries(cs,['t'],POS_WITHOUT_S3,p))['t'] for p in (0,3,4)]==[
        [('floor','лінолеум')],[('floor','паркет')],[('floor','паркет')]]


@pytest.mark.req('LOCATION-ENTRIES')
def test_target_entry_with_an_active_anchor_still_disagrees():
    cs={'t':card('t',[e('floor','плитка','s3',id='t1')]),'b':card('b',[e('floor','лінолеум',id='b1')],'t')}
    assert merge_disagreements(cs,'t',POS)=={'floor'}


@pytest.mark.req('LOCATION-ENTRIES')
def test_entry_of_another_card_anchored_in_trash_still_disagrees():
    cs={'t':card('t',[]),'a':card('a',[e('floor','плитка',id='a1')],'t'),'b':card('b',[e('floor','лінолеум','s3',id='b1')],'t')}
    assert merge_disagreements(cs,'t',POS_WITHOUT_S3)=={'floor'}


@pytest.mark.req('LOCATION-ENTRIES')
def test_target_with_an_active_and_a_trashed_entry_counts_only_the_active_text():
    # The target's active «лінолеум» equals card b's only text; its «плитка» in the trash is left out.
    cs={'t':card('t',[e('floor','лінолеум',id='t1'),e('floor','плитка','s3',id='t2')]),
        'b':card('b',[e('floor','лінолеум',id='b1')],'t')}
    assert merge_disagreements(cs,'t',POS_WITHOUT_S3)==set()
    assert merge_disagreements(cs,'t',POS)=={'floor'}


MORE_1='…ще 1 (сторінка «Локації»)'


def test_ancestor_general_is_removed_first_and_own_lines_stay():
    rows=[('Дім',[e('general','х'*1991)]),('Дім / кухня',[e('floor','плитка'),e('furniture','стіл')])]
    assert location_lines(rows,'uk')==['— Дім','— Дім / кухня','  · покриття: плитка','  · меблі: стіл',MORE_1]


def test_own_general_is_removed_before_ancestor_other_entries():
    rows=[('Дім',[e('walls','сірі')]),('Дім / кухня',[e('general','х'*1995),e('floor','плитка')])]
    assert location_lines(rows,'uk')==['— Дім','  · стіни: сірі','— Дім / кухня','  · покриття: плитка',MORE_1]


def test_ancestor_entries_go_before_own_furniture_and_own_floor_goes_last():
    rows=[('Дім',[e('walls','а'*100)]),('Дім / кухня',[e('furniture','м'*300),e('floor','п'*300)])]
    assert location_lines(rows,'uk',limit=550)==['— Дім','— Дім / кухня','  · покриття: '+'п'*300,
                                       '…ще 2 (сторінка «Локації»)']


def test_ancestor_entries_are_removed_from_the_end_of_the_display_order():
    rows=[('Дім',[e('walls','а'*200),e('furniture','м'*200)]),('Дім / кухня',[e('floor','п'*200)])]
    assert location_lines(rows,'uk',limit=500)==['— Дім','  · стіни: '+'а'*200,'— Дім / кухня','  · покриття: '+'п'*200,MORE_1]


def test_exactly_the_limit_removes_nothing():
    rows=[('Дім',[e('general','х'*1990)]),('Дім / кухня',[e('floor','плитка'),e('furniture','стіл')])]
    assert location_lines(rows,'uk')==['— Дім','  · загальне: '+'х'*1990,'— Дім / кухня','  · покриття: плитка','  · меблі: стіл']


def test_ancestor_general_goes_before_own_general_that_comes_later():
    rows=[('Дім',[e('general','а'*1000)]),('Дім / кухня',[e('general','б'*1000),e('floor','плитка')])]
    assert location_lines(rows,'uk')==['— Дім','— Дім / кухня','  · загальне: '+'б'*1000,'  · покриття: плитка',MORE_1]


def test_ancestor_general_goes_before_ancestor_other_entry_that_comes_later():
    rows=[('Дім',[e('general','а'*1995),e('walls','сірі')]),('Дім / кухня',[e('floor','плитка')])]
    assert location_lines(rows,'uk')==['— Дім','  · стіни: сірі','— Дім / кухня','  · покриття: плитка',MORE_1]


def test_scenes_of_a_conflict_are_written_only_when_known():
    fields=dict(id='lc',aspect='floor',entry_id='e',text='плитка',quote='q',scene_id='s1',origin='memory')
    assert 'also' not in json.loads(LocationConflict(**fields).model_dump_json())
    assert json.loads(LocationConflict(**fields,also=[]).model_dump_json())['also']==[]


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('aspect, text, expected', [
    ('windows', 'Вікна.', True), ('windows', 'window', True), ('windows', 'вузькі вікна', False), ('windows', 'немає вікон', False),
    ('smell_sound', 'запах і звук', True), ('floor', 'покриття', True), ('floor', 'floor or ground', True), ('floor', 'стіни', False),
    ('walls', 'стіни', True), ('ceiling', 'ceiling', True), ('doors', 'двері', True), ('furniture', 'меблі', True),
    ('appliances', 'техніка', True), ('lighting', 'світло', True), ('finish', 'оздоблення', True), ('layout', 'планування', True),
    ('general', 'загальне', False), ('windows', '…', False)])
def test_a_text_that_only_names_its_aspect_says_nothing(aspect, text, expected):
    assert says_nothing(aspect, text) is expected
