"""LOCATION-ENTRIES-S15: the stage and its reruns next to contradictions the author has decided or not."""
import pytest

from storygen.location_entries import EntrySource, LocationEntry, SOURCES_PER_ENTRY, current_entries
from storygen.location_setting import SettingItem, apply_setting, leave_places, propose_item, rerun_setting
from tests.test_location_contradictions import FLOOR, POSITIONS, card, given, pair, said

A,N=given('a','круглий стіл'),said('n','вузький стіл','s3')
TILE,WOOD=given('a','плитка',**FLOOR),said('n','дошки','s3',**FLOOR)
PROSE='вузький стіл; круглий стіл; дошки; плитка; камінь; широка лава'


def item(text,aspect='furniture'):
    return SettingItem(place='l1',aspect=aspect,text=text,quote=text)


def rerun(cards,scene,*items):
    return rerun_setting(cards,scene,POSITIONS,PROSE,{'l1':'c'},{},items,lambda prefix:prefix+'new')


def apply(cards,scene,*items):
    return apply_setting(cards,scene,POSITIONS,PROSE,{'l1':'c'},{},items,lambda prefix:prefix+'new')


DECISIONS=[('open',{}),('chosen',{'chosen_id':'a'}),('chosen',{'chosen_id':'n'}),('since',{}),('both',{})]


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('decision,more',DECISIONS)
def test_the_same_answer_again_changes_nothing(decision,more):
    cards=[card([A,N],[pair('a','n',decision,**more)])]
    outcome=rerun(cards,'s3',item('вузький стіл'))
    assert outcome.cards==cards
    assert (outcome.added,outcome.repeats)==(0,1)


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('decision,more',DECISIONS[:4])
def test_the_same_floor_again_changes_nothing(decision,more):
    cards=[card([TILE,WOOD],[pair('a','n',decision,**FLOOR,**more)])]
    outcome=rerun(cards,'s3',item('дошки','floor'))
    assert outcome.cards==cards
    assert (outcome.added,outcome.repeats,outcome.conflicts)==(0,1,0)


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_chosen_text_outlives_the_scene_that_gave_it():
    cards=[card([A,N],[pair('a','n','chosen',chosen_id='n')])]
    assert rerun(cards,'s3').cards==cards
    assert leave_places(cards,'s3',POSITIONS,set(),watchers={})==(cards,[])


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_chosen_text_loses_a_source_while_another_scene_says_it():
    twice=N.model_copy(update={'sources':[*N.sources,EntrySource(scene_id='s4',quote='вузький стіл')]})
    [after]=rerun([card([A,twice],[pair('a','n','chosen',chosen_id='n')])],'s3').cards
    assert [(e.id,e.available_from_scene_id,[s.scene_id for s in e.sources]) for e in after.entries]==[('a',None,[]),('n','s3',['s4'])]
    assert after.contradictions==[pair('a','n','chosen',chosen_id='n')]


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('decision,more',[DECISIONS[0],DECISIONS[1],DECISIONS[3],DECISIONS[4]])
def test_a_text_no_scene_says_any_more_takes_its_record_away(decision,more):
    [after]=rerun([card([A,N],[pair('a','n',decision,**more)])],'s3').cards
    assert (after.entries,after.contradictions)==([A],[])


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_merged_text_stays_without_one_of_the_two_and_a_hidden_one_goes_with_its_record():
    both=LocationEntry(id='m',aspect='furniture',text='два столи',availability='timeless',origin='author')
    merged=pair('a','n','merged',merged_id='m')
    [after]=rerun([card([A,N,both],[merged])],'s3').cards
    assert (after.entries,after.contradictions)==([A,both],[merged])
    [undone]=rerun([card([A,N,both],[pair('a','n',merged_id='m')])],'s3').cards
    assert (undone.entries,undone.contradictions)==([A],[])


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_later_scene_that_says_a_text_not_chosen_is_a_repeat():
    outcome=apply([card([A,N],[pair('a','n','chosen',chosen_id='a')])],'s4',item('вузький стіл'))
    [after]=outcome.cards
    assert (outcome.added,outcome.repeats)==(0,1)
    assert [[s.scene_id for s in e.sources] for e in after.entries]==[[],['s3','s4']]


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('text',['плитка','дошки'])
def test_a_later_scene_that_says_either_text_of_an_open_floor_asks_nothing_more(text):
    outcome=apply([card([TILE,WOOD],[pair('a','n',**FLOOR)])],'s4',item(text,'floor'))
    assert (outcome.added,outcome.repeats,outcome.conflicts)==(0,1,0)


@pytest.mark.req('LOCATION-ENTRIES')
def test_going_back_to_the_older_text_after_a_change_is_news():
    outcome=apply([card([A,N],[pair('a','n','since')])],'s4',item('круглий стіл'))
    assert (outcome.added,outcome.repeats)==(1,0)
    floor=apply([card([TILE,WOOD],[pair('a','n','since',**FLOOR)])],'s4',item('плитка','floor'))
    assert [(c.entry_id,c.text,c.scene_id) for c in floor.cards[0].conflicts]==[('n','плитка','s4')]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_decided_floor_is_not_joined_with_a_new_area_of_the_same_answer():
    outcome=apply([card([TILE,WOOD],[pair('a','n','chosen',chosen_id='a',**FLOOR)])],'s4',item('дошки','floor'),item('камінь','floor'))
    [after]=outcome.cards
    assert [e.text for e in after.entries]==['плитка','дошки']
    assert [(c.entry_id,c.text) for c in after.conflicts]==[('a','камінь')]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_repeat_over_the_source_limit_writes_nothing():
    full=N.model_copy(update={'sources':[EntrySource(scene_id=f'x{n}',quote='q') for n in range(SOURCES_PER_ENTRY)]})
    cards=[card([A,full],[pair('a','n','chosen',chosen_id='a')])]
    assert apply(cards,'s4',item('вузький стіл')).cards==cards


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_older_text_said_again_later_does_not_take_the_rerun_of_its_first_scene():
    first=said('a','круглий стіл','s1')
    cards=apply([card([first,N],[pair('a','n','since')])],'s4',item('круглий стіл')).cards
    assert [(e.id,e.available_from_scene_id) for e in cards[0].entries]==[('a','s1'),('n','s3'),('le_new','s4')]
    assert rerun(cards,'s1',item('круглий стіл')).cards==cards


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('decision,more',DECISIONS[:2])
def test_a_floor_said_in_parts_is_a_repeat_after_the_decision(decision,more):
    whole=LocationEntry(id='n',aspect='floor',text='дошки; камінь',availability='from_scene',available_from_scene_id='s3',
                        origin='memory',sources=[EntrySource(scene_id='s3',quote='дошки'),EntrySource(scene_id='s4',quote='дошки; камінь')])
    cards=[card([given('a','плитка',origin='author',**FLOOR),whole],[pair('a','n',decision,**FLOOR,**more)])]
    outcome=rerun(cards,'s3',item('дошки','floor'),item('камінь','floor'))
    assert (outcome.cards,outcome.added,outcome.conflicts)==(cards,0,0)


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_pass_reads_a_split_merge_as_the_scenes_do():
    joined=given('m','плитка; дошки',origin='author',**FLOOR)
    cards=[card([TILE,joined],[pair('a','n','merged',merged_id='m',**FLOOR)]),card([WOOD],id='d')]
    kind,outcome=propose_item(cards,'s4',POSITIONS,{'prose':'камінь','plan':''},'c','floor','камінь','камінь','prose',None,
                              lambda prefix:prefix+'new')
    assert (kind,[(c.entry_id,c.text) for c in outcome.cards[0].conflicts])==('conflict',[('a','камінь')])
    assert [c.id for c in outcome.cards]==['c','d']


@pytest.mark.req('LOCATION-ENTRIES')
def test_an_entry_that_leaves_takes_its_record_from_a_card_it_was_split_from():
    cards=[card([A],[pair('a','n')]),card([N],id='d')]
    assert leave_places(cards,'s3',POSITIONS,{'c'},watchers={})==([card([A]),card([],id='d')],[])
    assert cards[0].contradictions==[pair('a','n')]


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_chosen_text_outlives_the_one_it_was_chosen_against():
    tile=said('a','плитка','s1',**FLOOR)
    cards=[card([tile,WOOD],[pair('a','n','chosen',chosen_id='n',**FLOOR)])]
    [after]=rerun(cards,'s1').cards
    # It keeps the start it had and is the author's: neither its own scene nor another takes it away.
    assert [(e.id,e.origin,e.available_from_scene_id) for e in after.entries]==[('n','author','s1')]
    assert after.contradictions==[]
    assert rerun([after],'s3').cards==[after]
    [left],_=leave_places(cards,'s1',POSITIONS,set(),watchers={})
    assert left==after


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_chosen_text_is_the_authors_once_a_later_text_is_gone():
    first=said('a','плитка','s1',**FLOOR)
    [after]=rerun([card([first,WOOD],[pair('a','n','chosen',chosen_id='a',**FLOOR)])],'s3').cards
    assert [(e.id,e.origin,e.available_from_scene_id) for e in after.entries]==[('a','author','s1')]


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_same_text_of_a_merged_card_stays_out_when_the_stage_takes_the_one_not_chosen():
    twin=given('t','вузький стіл')
    cards=[card([A,N],[pair('a','n','chosen',chosen_id='a')]),card([twin],id='b',merged_into='c')]
    after=rerun(cards,'s3').cards
    assert [r.entry_ids for r in after[0].contradictions]==[['a','t']]


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('chosen',['a','n'])
def test_a_decided_pair_keeps_its_start_when_the_earlier_scene_no_longer_says_it(chosen):
    tile=said('a','плитка','s1',**FLOOR)
    tile=tile.model_copy(update={'sources':[*tile.sources,EntrySource(scene_id='s4',quote='плитка')]})
    cards=[card([tile,WOOD],[pair('a','n','chosen',chosen_id=chosen,**FLOOR)])]
    after=rerun(cards,'s1').cards
    shown=[[e.id for e in current_entries({'c':after[0]},['c'],POSITIONS,POSITIONS[scene])['c']] for scene in ('s1','s2','s3','s4')]
    assert (shown,[s.scene_id for s in after[0].entries[0].sources])==([[chosen]]*4,['s4'])
    # Said again by a scene between the two, it still starts where the author saw it start; the same answer brings all back.
    assert rerun(after,'s2',item('плитка','floor')).cards[0].entries[0].available_from_scene_id=='s1'
    assert rerun(cards,'s1',item('плитка','floor')).cards==cards
