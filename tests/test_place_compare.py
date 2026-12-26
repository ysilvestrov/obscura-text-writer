"""LOCATION-ENTRIES-S16: which entries of a scene's prose are compared with what is already in force there, and the
answer of the model (pure rules)."""
import json

import pytest

from storygen.location_entries import EntrySource, LocationConflict
from storygen.place_compare import COMPARE_SCHEMA, compare_groups, pair_mark, parse_compare, scene_pairs
from storygen.storage.locations import StoryLocation
from tests.test_location_contradictions import FLOOR, POSITIONS, card, given, pair, said

OLD=given('a','круглий стіл')
NEW=said('n','вузький стіл','s3')
TILE=given('t','плитка',**FLOOR)


def told(conflict):
    return [EntrySource(scene_id=conflict.scene_id,quote=conflict.quote)]


def floor_conflict(entry_id='t',scene='s3',id='c1',text='дошки',**more):
    return LocationConflict(id=id,aspect='floor',entry_id=entry_id,text=text,quote=text,scene_id=scene,origin='memory',**more)


def asked(*cards,scene='s3',positions=POSITIONS,told=told):
    return [(new.id,[id for id,_,_ in new.older]) for new in scene_pairs(cards,scene,positions,told)]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_new_text_of_the_prose_is_compared_with_what_is_in_force():
    lamp=given('l','лампа','lighting')
    assert scene_pairs([card([OLD,lamp,NEW])],'s3',POSITIONS,told)==[
        ('n','furniture','вузький стіл','вузький стіл',[('a','круглий стіл',pair_mark('a','круглий стіл','вузький стіл'))])]


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('older',[
    said('a','круглий стіл','s2'),given('a','круглий стіл',origin='author')],ids=['prose','author'])
def test_an_older_text_of_any_origin_is_compared(older):
    assert asked(card([older,NEW]))==[('n',['a'])]


NOT_ASKED={
    'another scene gave it':[OLD,said('n','вузький стіл','s2')],
    'the older one starts later':[said('a','круглий стіл','s4'),NEW],
    'the same scene said both':[said('a','круглий стіл','s3'),NEW],
    'another aspect':[given('a','круглий стіл','finish'),NEW],
    'the same text':[given('a','Вузький стіл.'),NEW],
    'a file gave both':[OLD,given('n','вузький стіл')],
    'only the plan says it':[OLD,NEW.model_copy(update={'sources':[EntrySource(scene_id='s3',quote='вузький стіл',kind='plan')]})],
    'compared already':[OLD,NEW.model_copy(update={'compared':[pair_mark('a','Круглий стіл.','вузький  стіл')]})],
    'the floor of an entry':[TILE,said('n','дошки','s3',**FLOOR)],
    'the general text':[given('a','тісно','general'),said('n','просторо','s3','general')],
}


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('entries',NOT_ASKED.values(),ids=NOT_ASKED)
def test_a_pair_with_nothing_to_ask(entries):
    assert asked(card(entries))==[]


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('record',[
    pair('a','n'),pair('a','n','chosen',chosen_id='a'),pair('a','n','chosen',chosen_id='n'),pair('a','n','since'),pair('n','a','both')],
    ids=['open','older','newer','since','both'])
def test_a_pair_the_author_was_asked_about_is_not_compared(record):
    assert asked(card([OLD,NEW],[record]))==[]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_text_taken_out_is_on_neither_side():
    shelf=given('b','полиця')
    assert asked(card([OLD,shelf,NEW],[pair('a','b','chosen',chosen_id='b')]))==[('n',['b'])]
    assert asked(card([OLD,shelf,NEW],[pair('a','n','chosen',chosen_id='a')]))==[]


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('older,newer',[('овальний стіл','вузький стіл'),('круглий стіл','довгий стіл')])
def test_a_changed_text_waits_again(older,newer):
    mark=pair_mark('a','круглий стіл','вузький стіл')
    changed=NEW.model_copy(update={'text':newer,'compared':[mark]})
    assert asked(card([given('a',older),changed]))==[('n',['a'])]


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_first_scene_whose_prose_says_the_text_asks():
    sources=[EntrySource(scene_id='s4',quote='вузький стіл'),EntrySource(scene_id='s2',quote='план',kind='plan'),
             EntrySource(scene_id='s3',quote='вузький')]
    text=NEW.model_copy(update={'sources':sources,'available_from_scene_id':'s2'})
    assert [asked(card([OLD,text]),scene=scene) for scene in ('s2','s3','s4')]==[[],[('n',['a'])],[]]
    assert scene_pairs([card([OLD,text])],'s3',POSITIONS,told)[0].quote=='вузький'
    trashed={'s1':0,'s2':1,'s4':3}
    assert [asked(card([OLD,text]),scene=scene,positions=trashed) for scene in ('s3','s4')]==[[],[('n',['a'])]]


@pytest.mark.req('LOCATION-ENTRIES')
def test_merged_cards_are_compared_as_one_place():
    cards=[card([OLD]),card([NEW],id='d',merged_into='c'),card([given('x','шафа')],id='e')]
    assert asked(*cards)==[('n',['a'])]
    assert asked(*[cards[0],cards[1].model_copy(update={'merged_into':None}),cards[2]])==[]


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('decision',['open','both'])
def test_a_decided_pair_is_not_asked_about_through_the_same_text_on_a_merged_card(decision):
    twin=card([given('b','Круглий стіл.')],id='d',merged_into='c')
    assert asked(card([OLD,NEW],[pair('a','n',decision)]),twin)==[]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_pair_compared_the_other_way_round_is_not_asked_again():
    older=OLD.model_copy(update={'compared':[pair_mark('n','вузький стіл','круглий стіл')]})
    assert asked(card([older,NEW]))==[]


@pytest.mark.req('LOCATION-ENTRIES')
def test_only_a_scene_that_takes_the_stage_asks():
    text=NEW.model_copy(update={'sources':[EntrySource(scene_id=id,quote='вузький стіл') for id in ('s2','s3')],'available_from_scene_id':'s2'})
    assert [new.id for new in scene_pairs([card([OLD,text])],'s3',POSITIONS,told,{'s3'})]==['n']
    assert scene_pairs([card([OLD,text])],'s2',POSITIONS,told,{'s3'})==[]


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_conflict_of_the_prose_is_compared_with_the_text_of_a_file():
    conflicts=[floor_conflict()]
    assert scene_pairs([card([TILE],conflicts=conflicts)],'s3',POSITIONS,told)==[
        ('c1','floor','дошки','дошки',[('t','плитка',pair_mark('t','плитка','дошки'))])]


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('entries,conflict',[
    ([given('t','плитка',origin='author',**FLOOR)],floor_conflict()),
    ([said('t','плитка','s1',**FLOOR)],floor_conflict()),
    ([TILE],floor_conflict(status='kept')),
    ([TILE],floor_conflict(scene='s2')),
    ([TILE],floor_conflict(compared=[pair_mark('t','плитка','дошки')])),
    ([TILE,said('p','паркет','s2',**FLOOR)],floor_conflict())],
    ids=['author','prose','kept','another scene','compared','not in force'])
def test_a_conflict_with_nothing_to_ask(entries,conflict):
    assert asked(card(entries,conflicts=[conflict]))==[]


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('sources',[[],[EntrySource(scene_id='s3',quote='дошки',kind='plan')]],ids=['silent','plan'])
def test_a_conflict_the_prose_does_not_say_is_not_compared(sources):
    assert asked(card([TILE],conflicts=[floor_conflict()]),told=lambda conflict:sources)==[]


@pytest.mark.req('LOCATION-ENTRIES')
def test_marks_are_written_only_when_there_are_any():
    assert 'compared' not in NEW.model_dump(mode='json')
    assert 'compared' not in floor_conflict().model_dump(mode='json')
    kept=StoryLocation.model_validate_json(card([NEW.model_copy(update={'compared':['m']})]).model_dump_json())
    assert kept.entries[0].compared==['m']


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('count,groups',[(0,[]),(1,[1]),(8,[8]),(9,[8,1]),(17,[8,8,1])])
def test_a_request_holds_up_to_eight_new_texts(count,groups):
    assert [len(group) for group in compare_groups(list(range(count)))]==groups


def answer(*items):
    return json.dumps({'items':[{'n':n,'reason':'бо так','relation':relation,'targets':targets} for n,relation,targets in items]})


@pytest.mark.req('LOCATION-ENTRIES')
def test_an_answer_is_read_in_the_order_of_the_request():
    items=parse_compare('```json\n'+answer((2,'contradicts',[1,7]),(1,'adds',[]))+'\n```',[1,2])
    assert [(item.n,item.relation,item.targets) for item in items]==[(1,'adds',[]),(2,'contradicts',[1])]


BAD_ANSWERS={
    'not json':'ні','one is missing':answer((1,'adds',[])),'one twice':answer((1,'adds',[]),(1,'adds',[])),
    'one too many':answer((1,'adds',[]),(2,'adds',[]),(3,'adds',[])),
    'nothing contradicted':answer((1,'contradicts',[]),(2,'adds',[])),
    'an unknown number only':answer((1,'contradicts',[2]),(2,'adds',[])),
    'an unknown relation':answer((1,'maybe',[1]),(2,'adds',[]))}


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('text',BAD_ANSWERS.values(),ids=BAD_ANSWERS)
def test_an_answer_that_misses_the_request_is_refused_whole(text):
    with pytest.raises(ValueError,match=f'^{COMPARE_SCHEMA}$'):
        parse_compare(text,[1,2])
