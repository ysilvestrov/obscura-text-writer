"""LOCATION-ENTRIES-S15: the stage and its reruns next to contradictions the author has decided or not."""
import pytest

from storygen.location_entries import EntrySource, LocationEntry, SOURCES_PER_ENTRY
from storygen.location_setting import SettingItem, apply_setting, leave_places, rerun_setting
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
    assert [(e.id,e.available_from_scene_id,[s.scene_id for s in e.sources]) for e in after.entries]==[('a',None,[]),('n','s4',['s4'])]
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
