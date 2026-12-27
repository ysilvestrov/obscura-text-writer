"""LOCATION-ENTRIES-S15: what two entries that contradict each other make of the setting a scene gets (pure rules)."""
import pytest
from pydantic import ValidationError

from storygen.location_entries import (Contradiction, EntrySource, LocationEntry, current_entries, decided_entries,
                                      merge_disagreements, standing)
from storygen.storage.locations import StoryLocation

POSITIONS={'s1':0,'s2':1,'s3':2,'s4':3}


def said(id,text,scene,aspect='furniture',**more):
    """An entry the prose of a scene gave."""
    return LocationEntry(id=id,aspect=aspect,text=text,availability='from_scene',available_from_scene_id=scene,
                         origin='memory',sources=[EntrySource(scene_id=scene,quote=text)],**more)


def given(id,text,aspect='furniture',origin='imported'):
    return LocationEntry(id=id,aspect=aspect,text=text,availability='timeless',origin=origin)


def pair(a,b,decision='open',aspect='furniture',id='k1',**more):
    return Contradiction(id=id,aspect=aspect,entry_ids=[a,b],by='model',decision=decision,**more)


def card(entries,records=(),id='c',**more):
    return StoryLocation(id=id,story_id='s',path=id,key=id,created_at='t',entries=list(entries),contradictions=list(records),**more)


def shown(*cards,positions=POSITIONS):
    """The ids a scene at each position gets on the first card, from before the book to its last scene."""
    by_id={c.id:c for c in cards}
    return [[e.id for e in current_entries(by_id,[cards[0].id],positions,at)[cards[0].id]] for at in range(-1,4)]


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('change',[
    dict(entry_ids=['a','a']),dict(aspect='general'),dict(decision='chosen'),dict(decision='chosen',chosen_id='x'),
    dict(chosen_id='a'),dict(decision='merged'),dict(merged_id='a'),dict(aspect='floor',decision='both')])
def test_an_impossible_record_is_refused(change):
    with pytest.raises(ValidationError):
        Contradiction(**{'id':'k','aspect':'furniture','entry_ids':['a','b'],'by':'author',**change})


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_card_without_records_and_a_plain_record_keep_a_short_payload():
    assert card([given('a','стіл')]).model_dump(mode='json')=={
        'id':'c','story_id':'s','path':'c','key':'c','parent_id':None,'merged_into':None,'description':'','created_at':'t',
        'entries':[{'id':'a','aspect':'furniture','text':'стіл','availability':'timeless','available_from_scene_id':None,
                    'origin':'imported'}]}
    assert pair('a','b').model_dump(mode='json')=={
        'id':'k1','aspect':'furniture','entry_ids':['a','b'],'by':'model','decision':'open'}


A,N=given('a','круглий стіл'),said('n','вузький стіл','s3')
BEFORE_AND_AFTER=[  # the older entry, the decision -> what scenes get before the first one and at s1, s2, s3, s4
    (A,'open',[['a'],['a'],['a'],['n'],['n']]),
    (given('a','круглий стіл',origin='author'),'open',[['a'],['a'],['a'],['a','n'],['a','n']]),
    (said('a','круглий стіл','s2'),'open',[[],[],['a'],['a','n'],['a','n']]),
    (A,'since',[['a'],['a'],['a'],['n'],['n']]),
    (said('a','круглий стіл','s2'),'since',[[],[],['a'],['n'],['n']]),
    (A,'both',[['a'],['a'],['a'],['a','n'],['a','n']]),
]


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('older,decision,expected',BEFORE_AND_AFTER)
@pytest.mark.parametrize('order',[('a','n'),('n','a')])
def test_the_scenes_before_and_after_the_newer_entry(older,decision,expected,order):
    assert shown(card([older,N],[pair(*order,decision)]))==expected


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('chosen,expected',[('a',[['a']]*5),('n',[['n']]*5)])
def test_the_chosen_entry_holds_in_the_whole_book(chosen,expected):
    assert shown(card([A,N],[pair('a','n','chosen',chosen_id=chosen)]))==expected


FLOOR=dict(aspect='floor')
TILE,WOOD=given('a','плитка',**FLOOR),said('n','дошки','s3',**FLOOR)


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('older,decision,expected',[
    (TILE,'open',[['a'],['a'],['a'],['n'],['n']]),
    (given('a','плитка',origin='author',**FLOOR),'open',[['a']]*5),
    (said('a','плитка','s2',**FLOOR),'open',[[],[],['a'],['a'],['a']]),
    (TILE,'since',[['a'],['a'],['a'],['n'],['n']]),
])
def test_a_single_aspect_keeps_the_older_one_until_the_author_decides(older,decision,expected):
    assert shown(card([older,WOOD],[pair('a','n',decision,**FLOOR)]))==expected


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_chosen_floor_gives_way_to_a_later_renovation():
    later=said('r','камінь','s4',**FLOOR)
    assert shown(card([TILE,WOOD,later],[pair('a','n','chosen',chosen_id='n',**FLOOR)]))==[['n'],['n'],['n'],['n'],['r']]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_merged_text_stands_for_the_two_and_is_hidden_when_undone():
    both=LocationEntry(id='m',aspect='furniture',text='круглий стіл, поруч вузький',availability='from_scene',
                       available_from_scene_id='s3',origin='author')
    assert shown(card([A,N,both],[pair('a','n','merged',merged_id='m')]))==[['m']]*5
    assert shown(card([A,N,both],[pair('a','n','both',merged_id='m')]))==[['a'],['a'],['a'],['a','n'],['a','n']]


@pytest.mark.req('LOCATION-ENTRIES')
def test_an_entry_in_two_pairs():
    other=given('b','комод')
    records=[pair('a','n','chosen',chosen_id='a'),pair('b','n',id='k2')]
    assert shown(card([A,other,N],records))==[['a','b']]*5
    assert standing({'c':card([A,other,N],records)},'c',POSITIONS).pairs=={}


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_last_of_a_chain_holds_from_the_start_of_the_first():
    last=said('m','дубовий стіл','s4')
    records=[pair('a','n','chosen',chosen_id='n'),pair('n','m','chosen',id='k2',chosen_id='m')]
    assert shown(card([A,N,last],records))==[['m']]*5


@pytest.mark.req('LOCATION-ENTRIES')
def test_two_prose_entries_of_one_scene_and_the_order_of_equal_starts():
    first,second=said('n1','стіл','s3'),said('n2','без стола','s3')
    stands=standing({'c':card([second,first],[pair('n2','n1')])},'c',POSITIONS)
    assert stands.pairs=={'k1':('n1','n2')}
    # chosen over `a`, `n` holds from the start, as `z` does: the one from the prose is the newer
    assert standing({'c':card([A,N,given('z','лава')],[pair('a','n','chosen',chosen_id='n'),pair('n','z',id='k2')])},'c',POSITIONS).pairs['k2']==('z','n')


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_record_with_a_scene_in_the_trash_says_nothing_until_it_is_back():
    cards=card([A,N],[pair('a','n')])
    away={'s1':0,'s2':1,'s4':2}
    assert shown(cards,positions=away)==[['a']]*5
    assert standing({'c':cards},'c',away).pairs=={}
    assert shown(cards)==[['a'],['a'],['a'],['n'],['n']]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_source_only_in_the_plan_does_not_end_an_imported_entry():
    planned=LocationEntry(id='n',aspect='furniture',text='вузький стіл',availability='from_scene',available_from_scene_id='s3',
                          origin='model',sources=[EntrySource(scene_id='s3',quote='стіл',by='model',kind='plan')])
    assert shown(card([A,planned],[pair('a','n')]))==[['a'],['a'],['a'],['a','n'],['a','n']]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_record_works_across_merged_cards_and_is_silent_after_a_split():
    record=[pair('a','n','chosen',chosen_id='n')]
    assert shown(card([A],record),card([N],id='d',merged_into='c'))==[['n']]*5
    assert shown(card([A],record),card([N],id='d'))==[['a']]*5


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_chosen_entry_whose_scene_is_in_the_trash_gives_the_book_back():
    away={'s1':0,'s2':1,'s4':2}
    place=card([A,N],[pair('a','n','chosen',chosen_id='n')])
    assert shown(place,positions=away)==[['a']]*5
    assert standing({'c':place},'c',away)[:2]==({},{})
    assert shown(card([A,N],[pair('a','n','chosen',chosen_id='a')]),positions=away)==[['a']]*5


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_link_of_a_chain_in_the_trash_does_not_bring_the_first_back():
    later=said('m','довга лава','s4')
    place=card([A,N,later],[pair('a','n','chosen',chosen_id='n'),pair('n','m','chosen',id='k2',chosen_id='m')])
    assert shown(place,positions={'s1':0,'s2':1,'s4':2})==[['m']]*5


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_split_undoes_a_merged_text():
    both=given('m','два столи')
    record=[pair('a','n','merged',merged_id='m')]
    assert shown(card([A,both],record),card([N],id='d',merged_into='c'))==[['m']]*5
    assert shown(card([A,both],record),card([N],id='d'))==[['a']]*5
    assert shown(card([A,both],record))==[['m']]*5


@pytest.mark.req('LOCATION-ENTRIES')
def test_another_aspect_leaves_the_record_silent():
    assert shown(card([A,N.model_copy(update={'aspect':'windows'})],[pair('a','n','chosen',chosen_id='n')]))==[
        ['a'],['a'],['a'],['n','a'],['n','a']]


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('decision,chosen',[('open',{}),('since',{}),('chosen',{'chosen_id':'n'})])
def test_a_decided_floor_is_no_merge_disagreement(decision,chosen):
    cards={'c':card([TILE],[pair('a','n',decision,**FLOOR,**chosen)]),'d':card([WOOD],id='d',merged_into='c')}
    assert merge_disagreements(cards,'c',POSITIONS)==set()
    assert merge_disagreements({**cards,'c':card([TILE])},'c',POSITIONS)=={'floor'}


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('decision,chosen,known',[
    ('open',{},{'a','n'}),('since',{},set()),('both',{},set()),('chosen',{'chosen_id':'n'},{'a'})])
def test_texts_already_decided(decision,chosen,known):
    assert decided_entries(standing({'c':card([A,N],[pair('a','n',decision,**chosen)])},'c',POSITIONS))==known


def floor(id,text,scene=None):
    return said(id,text,scene,**FLOOR) if scene else given(id,text,**FLOOR)


def over(winner,loser,id):
    return pair(winner,loser,'chosen',id=id,chosen_id=winner,**FLOOR)


@pytest.mark.req('LOCATION-ENTRIES')
def test_choices_in_a_circle_leave_one_text_in_force():
    """Each choice was made while only two of the cards were merged."""
    cards=[card([floor('a','плитка')],[over('a','b','k1')]),card([floor('b','дошки')],[over('b','x','k2')],id='d',merged_into='c'),
           card([floor('x','килим')],[over('x','a','k3')],id='e',merged_into='c')]
    assert shown(*cards)==[['a']]*5
    assert standing({c.id:c for c in cards},'c',POSITIONS).gone=={}


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('decision',['open','since'])
def test_the_newer_one_takes_the_place_of_the_older_on_merged_cards_that_disagree(decision):
    record=[pair('a','n',decision,**FLOOR)]
    others=[card([WOOD],id='d',merged_into='c'),card([floor('x','килим')],id='e',merged_into='c')]
    assert shown(card([TILE],record),*others)==[['a'],['a'],['a'],['n'],['n']]
    assert shown(card([]),card([TILE],record,id='b',merged_into='c'),*others)==[['a'],['a'],['a'],['n'],['n']]


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_text_not_chosen_is_out_on_every_merged_card():
    twin=card([given('a2','Круглий стіл.')],id='d',merged_into='c')
    assert shown(card([A,N],[pair('a','n','chosen',chosen_id='n')]),twin)==[['n']]*5
    assert shown(card([A,N],[pair('a','n','since')]),twin)==[['a','a2'],['a','a2'],['a','a2'],['n'],['n']]


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_older_text_said_again_later_is_not_ended_by_the_change():
    back=card([said('z','круглий стіл','s4')],id='d',merged_into='c')
    assert shown(card([A,N],[pair('a','n','since')]),back)==[['a'],['a'],['a'],['n'],['n','z']]


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('decision,chosen,first',[('open',{},['a']),('since',{},['a']),('chosen',{'chosen_id':'n'},['n'])])
def test_a_record_does_not_make_equal_histories_disagree(decision,chosen,first):
    twin=card([floor('a2','плитка'),floor('n2','дошки','s3')],id='d',merged_into='c')
    cards=[card([TILE,WOOD],[pair('a','n',decision,**FLOOR,**chosen)]),twin]
    assert merge_disagreements({c.id:c for c in cards},'c',POSITIONS)==set()


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_floor_waits_only_for_one_still_in_force():
    first=given('a','плитка',origin='author',**FLOOR)
    records=[pair('a','x','since',**FLOOR),pair('x','n','since',id='k2',**FLOOR),pair('a','n',id='k3',**FLOOR)]
    assert shown(card([first,floor('x','килим','s2'),WOOD],records))==[['a'],['a'],['x'],['n'],['n']]


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('origin,single,held',[
    ('imported',{},['m']),('imported',FLOOR,['m']),('author',{},['a','m']),('author',FLOOR,['a'])])
def test_later_prose_takes_the_place_of_a_chosen_file_text_but_not_of_the_authors_own(origin,single,held):
    first,later=said('n','вузький стіл','s2',**single),said('m','довгий стіл','s4',**single)
    chosen=pair('a','n','chosen',chosen_id='a',**single)
    assert shown(card([given('a','круглий стіл',origin=origin,**single),first,later],[chosen,pair('a','m',id='k2',**single)]))==[['a']]*4+[held]


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_same_text_of_the_author_on_a_merged_card_stays_until_the_author_decides():
    mine=lambda **more:card([given('w','круглий стіл',origin='author',**more)],id='d',merged_into='c')
    assert [sorted(ids) for ids in shown(card([A,N],[pair('a','n')]),mine())]==[['a','w']]*3+[['n','w']]*2
    assert [ids[-1:] for ids in shown(card([A,N],[pair('a','n','since')]),mine())]==[['w']]*3+[['n']]*2


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('decision',['open','since'])
def test_the_older_floor_said_again_later_on_another_card_leaves_no_scene_without_one(decision):
    later=card([said('c','плитка','s3',**FLOOR)])
    merged=card([TILE,said('n','дошки','s1',**FLOOR)],[pair('a','n',decision,**FLOOR)],id='d',merged_into='c')
    assert merge_disagreements({'c':later,'d':merged},'c',POSITIONS)==set()
    assert shown(later,merged)==[['a'],['n'],['n'],['c'],['c']]
