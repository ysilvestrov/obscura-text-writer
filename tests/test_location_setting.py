import itertools

import pytest

from storygen.location_entries import EntrySource, LocationConflict, LocationEntry
from storygen.location_setting import (PlaceItem, SettingItem, apply_setting, leave_places, live_conflicts, parse_setting, propose_setting,
                                       rerun_setting, retract_reopened, retract_scene)
from storygen.storage.locations import StoryLocation

POS={'s1':0,'s2':1,'s3':2,'s4':3,'s5':4}
PROSE='Кухня мала. На підлозі «світла» плитка, стеля низька. На стінах — зелені шпалери. Біля вікна стоїть диван.'


def ids():
    n=itertools.count(1)
    return lambda prefix:f'{prefix}{next(n)}'


def entry(id,aspect,text,origin='memory',scene='s1',sources=None):
    if sources is None:sources=[(scene,'q')] if origin in ('model','memory') else []
    return LocationEntry(id=id,aspect=aspect,text=text,origin=origin,availability='from_scene' if scene else 'timeless',
                         available_from_scene_id=scene,sources=[EntrySource(scene_id=s,quote=q) for s,q in sources])


def conflict(id,entry_id,text,status='open',scene='s2',aspect='floor'):
    return LocationConflict(id=id,aspect=aspect,entry_id=entry_id,text=text,quote='q',scene_id=scene,origin='memory',
                            status=status)


def card(id,entries=(),conflicts=(),merged_into=None):
    return StoryLocation(id=id,story_id='s',path=id,key=id,merged_into=merged_into,created_at='t',entries=list(entries),
                         conflicts=list(conflicts))


def item(text,aspect='floor',quote='світла плитка',place='l1',same_as=None):
    return SettingItem(place=place,aspect=aspect,text=text,quote=quote,same_as=same_as)


def rows(cards):
    return [(c.id,e.id,e.aspect,e.text,e.origin,e.available_from_scene_id,[(s.scene_id,s.quote) for s in e.sources])
            for c in cards for e in c.entries]


def conflict_rows(cards):
    return [(c.id,x.id,x.aspect,x.entry_id,x.text,x.quote,x.scene_id,x.origin,x.status) for c in cards for x in c.conflicts]


def counts(outcome):
    return (outcome.added,outcome.repeats,outcome.conflicts,outcome.dropped,outcome.over_cap)


def run(cards,items,scene='s3',places=None,refs=None):
    return apply_setting(cards,scene,POS,PROSE,places or {'l1':'kitchen'},refs or {},items,ids())


def test_single_aspect_without_current_entry_is_added():
    outcome=run([card('kitchen')],[item('світла плитка')])
    assert rows(outcome.cards)==[('kitchen','le_1','floor','світла плитка','memory','s3',[('s3','світла плитка')])]
    assert conflict_rows(outcome.cards)==[]
    assert counts(outcome)==(1,0,0,0,0)


def test_single_aspect_before_a_later_memory_entry_writes_a_conflict_against_it():
    """Owner 2026-12-19: no renovation is recorded, so «плитка» in s3 before «лінолеум» from s5 contradicts it (this
    replaces the old pin that added the tile and let the linoleum read as a silent renovation)."""
    later=entry('e1','floor','лінолеум',scene='s5')
    outcome=run([card('kitchen',[later])],[item('світла плитка')])
    assert rows(outcome.cards)==[('kitchen','e1','floor','лінолеум','memory','s5',[('s5','q')])]
    assert conflict_rows(outcome.cards)==[('kitchen','lc_1','floor','e1','світла плитка','світла плитка','s3','memory','open')]
    assert counts(outcome)==(0,0,1,0,0)


@pytest.mark.parametrize('origin',['author','imported'])
def test_single_aspect_before_a_later_author_or_imported_entry_is_added(origin):
    """A later author/imported entry is an explicit record of where it starts: the earlier text is added."""
    later=entry('e1','floor','лінолеум',origin=origin,scene='s5')
    outcome=run([card('kitchen',[later])],[item('світла плитка')])
    assert rows(outcome.cards)==[('kitchen','e1','floor','лінолеум',origin,'s5',[]),
                                 ('kitchen','le_1','floor','світла плитка','memory','s3',[('s3','світла плитка')])]
    assert conflict_rows(outcome.cards)==[]
    assert counts(outcome)==(1,0,0,0,0)


def test_earlier_text_conflicts_with_the_nearest_later_entry_only():
    """Memory «лінолеум» from s4, then the author's «паркет» from s5: s3 «плитка» conflicts with the linoleum."""
    lino=entry('e1','floor','лінолеум',scene='s4');parquet=entry('e2','floor','паркет',origin='author',scene='s5')
    outcome=run([card('kitchen',[lino,parquet])],[item('світла плитка')])
    assert conflict_rows(outcome.cards)==[('kitchen','lc_1','floor','e1','світла плитка','світла плитка','s3','memory','open')]
    assert counts(outcome)==(0,0,1,0,0)


def test_a_nearer_author_entry_ends_the_search_for_a_later_one():
    """The author's «паркет» from s4, then memory «лінолеум» from s5: the author's start record comes first, s3 adds."""
    parquet=entry('e1','floor','паркет',origin='author',scene='s4');lino=entry('e2','floor','лінолеум',scene='s5')
    outcome=run([card('kitchen',[parquet,lino])],[item('світла плитка')])
    assert rows(outcome.cards)==[('kitchen','e1','floor','паркет','author','s4',[]),
                                 ('kitchen','e2','floor','лінолеум','memory','s5',[('s5','q')]),
                                 ('kitchen','le_1','floor','світла плитка','memory','s3',[('s3','світла плитка')])]
    assert counts(outcome)==(1,0,0,0,0)


def test_earlier_conflict_goes_to_the_merged_card_holding_the_later_entry():
    merged=card('cuisine',[entry('e1','floor','лінолеум',scene='s5')],merged_into='kitchen')
    outcome=run([card('kitchen'),merged],[item('світла плитка')])
    assert conflict_rows(outcome.cards)==[('cuisine','lc_1','floor','e1','світла плитка','світла плитка','s3','memory','open')]
    assert counts(outcome)==(0,0,1,0,0)


def test_earlier_text_in_a_split_group_looks_at_the_entries_the_scenes_read():
    """Split group: the target's own «паркет» (author, s5) is what later scenes read, not the merged card's «лінолеум»
    from s4, so s3 «плитка» is added."""
    target=card('kitchen',[entry('e1','floor','паркет',origin='author',scene='s5')])
    merged=card('cuisine',[entry('e2','floor','лінолеум',scene='s4')],merged_into='kitchen')
    outcome=run([target,merged],[item('світла плитка')])
    assert rows(outcome.cards)==[('kitchen','e1','floor','паркет','author','s5',[]),
                                 ('kitchen','le_1','floor','світла плитка','memory','s3',[('s3','світла плитка')]),
                                 ('cuisine','e2','floor','лінолеум','memory','s4',[('s4','q')])]
    assert conflict_rows(outcome.cards)==[]
    assert counts(outcome)==(1,0,0,0,0)


@pytest.mark.parametrize('status',['open','kept'])
def test_earlier_conflict_with_same_text_is_not_written_again(status):
    lino=entry('e1','floor','лінолеум',scene='s5')
    known=conflict('c1','e1','Світла плитка',status=status,scene='s2')
    outcome=run([card('kitchen',[lino],[known])],[item('світла плитка')])
    assert rows(outcome.cards)==[('kitchen','e1','floor','лінолеум','memory','s5',[('s5','q')])]
    assert conflict_rows(outcome.cards)==[('kitchen','c1','floor','e1','Світла плитка','q','s2','memory',status)]
    assert counts(outcome)==(0,1,0,0,0)


def early_conflict_cards():
    """Memory «лінолеум» from s5; s3 raised «світла плитка» against it."""
    own=LocationConflict(id='lc_own',aspect='floor',entry_id='e1',text='світла плитка',quote='світла плитка',
                         scene_id='s3',origin='memory',status='open')
    return [card('kitchen',[entry('e1','floor','лінолеум',scene='s5')],[own])]


def test_rerun_that_purges_an_entry_reports_the_other_scenes_whose_open_conflicts_went():
    """Memory «лінолеум» only from s4 with open conflicts of s1 and s4 and a kept one of s2; s4 now says «паркет»: the
    linoleum goes with its conflicts, and s1 (open, not the rerun scene) must run its stage again."""
    lino=entry('e1','floor','лінолеум',scene='s4')
    known=[conflict('c1','e1','світла плитка',scene='s1'),conflict('c2','e1','бетон',status='kept',scene='s2'),
           conflict('c3','e1','дошки',scene='s4')]
    outcome=rerun_setting([card('kitchen',[lino],known)],'s4',POS,PROSE,{'l1':'kitchen'},{},[item('паркет')],ids())
    assert rows(outcome.cards)==[('kitchen','le_1','floor','паркет','memory','s4',[('s4','світла плитка')])]
    assert conflict_rows(outcome.cards)==[]
    assert outcome.reopened_scene_ids==['s1']


def test_apply_without_a_purge_reopens_no_scene():
    lino=entry('e1','floor','лінолеум',scene='s4')
    outcome=run([card('kitchen',[lino],[conflict('c1','e1','бетон',scene='s1')])],[item('паркет')],scene='s5')
    assert outcome.reopened_scene_ids==[]


def test_later_memory_entry_behind_the_nearest_one_is_not_a_repeat():
    """Memory «лінолеум» from s3, memory «світла плитка» from s5: s1 «світла плитка» conflicts with the linoleum the
    scenes read first, it does not repeat the tile."""
    lino=entry('e1','floor','лінолеум',scene='s3');tile=entry('e2','floor','світла плитка',scene='s5')
    outcome=run([card('kitchen',[lino,tile])],[item('світла плитка')],scene='s1')
    assert rows(outcome.cards)==[('kitchen','e1','floor','лінолеум','memory','s3',[('s3','q')]),
                                 ('kitchen','e2','floor','світла плитка','memory','s5',[('s5','q')])]
    assert conflict_rows(outcome.cards)==[('kitchen','lc_1','floor','e1','світла плитка','світла плитка','s1','memory','open')]
    assert counts(outcome)==(0,0,1,0,0)


def test_nearest_later_memory_entry_with_same_text_is_a_repeat():
    """Memory «світла плитка» from s3, then memory «лінолеум» from s5: s1 «світла плитка» repeats the tile, which now
    starts at s1."""
    tile=entry('e1','floor','світла плитка',scene='s3');lino=entry('e2','floor','лінолеум',scene='s5')
    outcome=run([card('kitchen',[tile,lino])],[item('світла плитка')],scene='s1')
    assert rows(outcome.cards)==[('kitchen','e1','floor','світла плитка','memory','s1',[('s3','q'),('s1','світла плитка')]),
                                 ('kitchen','e2','floor','лінолеум','memory','s5',[('s5','q')])]
    assert counts(outcome)==(0,1,0,0,0)


def test_later_memory_entry_of_a_non_single_aspect_is_a_repeat_behind_another():
    """Non-single aspects keep the Task 1 rule: any later model/memory entry with the text is a repeat."""
    stool=entry('e1','furniture','табурет',scene='s3');sofa=entry('e2','furniture','диван',scene='s5')
    outcome=run([card('kitchen',[stool,sofa])],[item('диван',aspect='furniture',quote='диван')],scene='s1')
    assert rows(outcome.cards)==[('kitchen','e1','furniture','табурет','memory','s3',[('s3','q')]),
                                 ('kitchen','e2','furniture','диван','memory','s1',[('s5','q'),('s1','диван')])]
    assert counts(outcome)==(0,1,0,0,0)


def test_identical_rerun_keeps_own_earlier_conflict_id():
    outcome=rerun_setting(early_conflict_cards(),'s3',POS,PROSE,{'l1':'kitchen'},{},[item('світла плитка')],ids())
    assert outcome.cards==early_conflict_cards()
    assert counts(outcome)==(0,0,1,0,0)


def test_same_text_of_single_aspect_adds_this_scene_as_source():
    memory=entry('e1','floor','Світла плитка.',scene='s1')
    outcome=run([card('kitchen',[memory])],[item('світла  плитка')])
    assert rows(outcome.cards)==[('kitchen','e1','floor','Світла плитка.','memory','s1',[('s1','q'),('s3','світла плитка')])]
    assert counts(outcome)==(0,1,0,0,0)


def test_same_text_of_single_aspect_leaves_an_imported_entry_unchanged():
    imported=entry('e1','floor','світла плитка',origin='imported',scene=None)
    cards=[card('kitchen',[imported])]
    outcome=run(cards,[item('Світла плитка')])
    assert outcome.cards==[card('kitchen',[entry('e1','floor','світла плитка',origin='imported',scene=None)])]
    assert counts(outcome)==(0,1,0,0,0)


def test_same_as_with_other_text_of_single_aspect_writes_a_conflict():
    old=entry('e1','floor','лінолеум',scene='s1')
    outcome=run([card('kitchen',[old])],[item('світла плитка',same_as='e1')],refs={'e1':'e1'})
    assert rows(outcome.cards)==[('kitchen','e1','floor','лінолеум','memory','s1',[('s1','q')])]
    assert conflict_rows(outcome.cards)==[('kitchen','lc_1','floor','e1','світла плитка','світла плитка','s3','memory','open')]
    assert counts(outcome)==(0,0,1,0,0)


def test_conflict_names_the_current_entry_after_a_renovation():
    old=entry('e1','floor','лінолеум',origin='author',scene=None)
    renovated=entry('e2','floor','паркет',scene='s2')
    outcome=run([card('kitchen',[old,renovated])],[item('світла плитка')])
    assert conflict_rows(outcome.cards)==[('kitchen','lc_1','floor','e2','світла плитка','світла плитка','s3','memory','open')]
    assert counts(outcome)==(0,0,1,0,0)


@pytest.mark.parametrize('status',['open','kept'])
def test_open_or_kept_conflict_with_same_text_is_not_written_again(status):
    old=entry('e1','floor','лінолеум',scene='s1')
    known=conflict('c1','e1','Світла плитка',status=status,scene='s2')
    outcome=run([card('kitchen',[old],[known])],[item('світла плитка')])
    assert conflict_rows(outcome.cards)==[('kitchen','c1','floor','e1','Світла плитка','q','s2','memory',status)]
    assert rows(outcome.cards)==[('kitchen','e1','floor','лінолеум','memory','s1',[('s1','q')])]
    assert counts(outcome)==(0,1,0,0,0)


def test_other_aspect_same_as_is_a_repeat_and_moves_the_anchor_earlier():
    sofa=entry('e1','furniture','шкіряний диван',scene='s5')
    outcome=run([card('kitchen',[sofa])],[item('диван',aspect='furniture',quote='стоїть диван',same_as='e7')],
                refs={'e7':'e1'})
    assert rows(outcome.cards)==[('kitchen','e1','furniture','шкіряний диван','memory','s3',[('s5','q'),('s3','стоїть диван')])]
    assert counts(outcome)==(0,1,0,0,0)


def test_other_aspect_same_text_is_a_repeat():
    walls=entry('e1','furniture','Диван.',scene='s1')
    outcome=run([card('kitchen',[walls])],[item('диван',aspect='furniture',quote='стоїть диван')])
    assert rows(outcome.cards)==[('kitchen','e1','furniture','Диван.','memory','s1',[('s1','q'),('s3','стоїть диван')])]
    assert counts(outcome)==(0,1,0,0,0)


def test_other_aspect_new_text_is_added():
    sofa=entry('e1','furniture','шкіряний диван',scene='s1')
    outcome=run([card('kitchen',[sofa])],[item('зелені шпалери',aspect='finish',quote='зелені шпалери',same_as='e9')],
                refs={'e9':'missing'})
    assert rows(outcome.cards)==[('kitchen','e1','furniture','шкіряний диван','memory','s1',[('s1','q')]),
                                 ('kitchen','le_1','finish','зелені шпалери','memory','s3',[('s3','зелені шпалери')])]
    assert counts(outcome)==(1,0,0,0,0)


def test_other_aspect_same_as_naming_an_entry_of_another_aspect_is_not_a_repeat():
    floor=entry('e1','floor','лінолеум',scene='s1')
    outcome=run([card('kitchen',[floor])],[item('зелені шпалери',aspect='finish',quote='зелені шпалери',same_as='e7')],
                refs={'e7':'e1'})
    assert rows(outcome.cards)==[('kitchen','e1','floor','лінолеум','memory','s1',[('s1','q')]),
                                 ('kitchen','le_1','finish','зелені шпалери','memory','s3',[('s3','зелені шпалери')])]
    assert counts(outcome)==(1,0,0,0,0)


def test_other_aspect_same_as_naming_a_general_entry_falls_through_to_the_text_match():
    general=entry('e1','general','кухня мала',origin='author',scene=None)
    finish=entry('e2','finish','Зелені шпалери.',scene='s1')
    outcome=run([card('kitchen',[general,finish])],
                [item('зелені шпалери',aspect='finish',quote='зелені шпалери',same_as='e7')],refs={'e7':'e1'})
    assert rows(outcome.cards)==[('kitchen','e1','general','кухня мала','author',None,[]),
                                 ('kitchen','e2','finish','Зелені шпалери.','memory','s1',
                                  [('s1','q'),('s3','зелені шпалери')])]
    assert counts(outcome)==(0,1,0,0,0)


def test_later_items_see_entries_added_by_earlier_ones():
    outcome=run([card('kitchen')],[item('світла плитка'),item('Світла плитка.',quote='плитка'),item('лінолеум')])
    assert rows(outcome.cards)==[('kitchen','le_1','floor','світла плитка; лінолеум','memory','s3',[('s3','світла плитка')])]
    assert conflict_rows(outcome.cards)==[]
    assert (counts(outcome),outcome.added_ids)==((2,1,0,0,0),['le_1'])


@pytest.mark.parametrize('dropped',[
    item('світла плитка',place='l9'),
    item('світла плитка',aspect='general'),
    item('світла плитка',aspect='carpet'),
    item('світла плитка',quote='темна плитка'),
    item('світла плитка',quote=' … '),
    item('   '),
    item('п'*301),
    item('світла\nплитка'),
],ids=['unknown_place','general','unknown_aspect','quote_not_in_prose','empty_quote','empty_text','text_301','line_break'])
def test_dropped_items(dropped):
    cards=[card('kitchen',[entry('e1','floor','лінолеум')])]
    outcome=run(cards,[dropped])
    assert outcome.cards==[card('kitchen',[entry('e1','floor','лінолеум')])]
    assert counts(outcome)==(0,0,0,1,0)


def test_text_of_300_characters_is_added():
    outcome=run([card('kitchen')],[item('п'*300,aspect='finish')])
    assert rows(outcome.cards)==[('kitchen','le_1','finish','п'*300,'memory','s3',[('s3','світла плитка')])]
    assert counts(outcome)==(1,0,0,0,0)


def test_full_card_counts_over_cap():
    full=[entry(f'e{n}','furniture',f'річ {n}') for n in range(200)]
    outcome=run([card('kitchen',full)],[item('світла плитка'),item('річ 7',aspect='furniture',quote='диван')])
    expected=[entry(f'e{n}','furniture',f'річ {n}') for n in range(200)]
    expected[7]=entry('e7','furniture','річ 7',sources=[('s1','q'),('s3','диван')])
    assert outcome.cards==[card('kitchen',expected)]
    assert counts(outcome)==(0,1,0,0,1)


def test_sources_stop_at_twenty():
    many=[(f'x{n}','q') for n in range(19)]
    sofa=entry('e1','furniture','диван',scene='s1',sources=[('s1','q')]+many)
    outcome=apply_setting([card('kitchen',[sofa])],'s3',POS,PROSE,{'l1':'kitchen'},{},
                          [item('диван',aspect='furniture',quote='диван')],ids())
    assert [s.scene_id for s in outcome.cards[0].entries[0].sources]==['s1']+[f'x{n}' for n in range(19)]
    assert counts(outcome)==(0,1,0,0,0)


def test_source_of_the_same_scene_is_not_added_twice():
    sofa=entry('e1','furniture','диван',scene='s3',sources=[('s3','стоїть диван')])
    outcome=run([card('kitchen',[sofa])],[item('диван',aspect='furniture',quote='диван')])
    assert rows(outcome.cards)==[('kitchen','e1','furniture','диван','memory','s3',[('s3','стоїть диван')])]
    assert counts(outcome)==(0,1,0,0,0)


def test_entry_goes_to_canonical_card_and_repeat_sees_merge_group():
    target=card('kitchen')
    merged=card('cuisine',[entry('e1','furniture','диван',scene='s1')],merged_into='kitchen')
    outcome=run([target,merged],[item('світла плитка',place='l2'),item('Диван',aspect='furniture',quote='диван',place='l2')],
                places={'l2':'cuisine'})
    assert rows(outcome.cards)==[('kitchen','le_1','floor','світла плитка','memory','s3',[('s3','світла плитка')]),
                                 ('cuisine','e1','furniture','диван','memory','s1',[('s1','q'),('s3','диван')])]
    assert counts(outcome)==(1,1,0,0,0)


def test_conflict_goes_to_the_card_holding_the_current_entry():
    target=card('kitchen')
    merged=card('cuisine',[entry('e1','floor','лінолеум',scene='s1')],merged_into='kitchen')
    outcome=run([target,merged],[item('світла плитка')])
    assert conflict_rows(outcome.cards)==[('cuisine','lc_1','floor','e1','світла плитка','світла плитка','s3','memory','open')]
    assert counts(outcome)==(0,0,1,0,0)


def test_apply_leaves_the_input_cards_unchanged():
    cards=[card('kitchen',[entry('e1','furniture','диван')])]
    run(cards,[item('диван',aspect='furniture',quote='диван'),item('світла плитка')])
    assert cards==[card('kitchen',[entry('e1','furniture','диван')])]


def test_retract_keeps_entry_confirmed_by_another_scene():
    tile=entry('e1','floor','плитка',scene='s1',sources=[('s1','a'),('s5','b')])
    result=retract_scene([card('kitchen',[tile])],'s1',POS)
    assert rows(result)==[('kitchen','e1','floor','плитка','memory','s5',[('s5','b')])]


def test_retract_anchors_on_the_earliest_active_source():
    tile=entry('e1','floor','плитка',scene='s1',sources=[('s1','a'),('s5','b'),('s9','c'),('s2','d')])
    result=retract_scene([card('kitchen',[tile])],'s1',POS)
    assert rows(result)==[('kitchen','e1','floor','плитка','memory','s2',[('s5','b'),('s9','c'),('s2','d')])]


def test_retract_without_an_active_source_anchors_on_the_first_remaining_one():
    tile=entry('e1','floor','плитка',scene='s1',sources=[('s1','a'),('s9','b'),('s8','c')])
    result=retract_scene([card('kitchen',[tile])],'s1',POS)
    assert rows(result)==[('kitchen','e1','floor','плитка','memory','s9',[('s9','b'),('s8','c')])]


def test_retract_drops_entry_without_sources_and_its_conflicts():
    tile=entry('e1','floor','плитка',scene='s1')
    other=entry('e2','walls','шпалери',scene='s2')
    result=retract_scene([card('kitchen',[tile,other],[conflict('c1','e1','лінолеум',scene='s4'),
                                                       conflict('c2','e1','паркет',status='kept',scene='s4'),
                                                       conflict('c3','e2','фарба',aspect='walls',scene='s4'),
                                                       conflict('c4','e2','цегла',aspect='walls',scene='s1')])],'s1',POS)
    assert rows(result)==[('kitchen','e2','walls','шпалери','memory','s2',[('s2','q')])]
    assert conflict_rows(result)==[('kitchen','c3','walls','e2','фарба','q','s4','memory','open')]


def test_retract_keeps_author_imported_and_kept():
    author=entry('e1','floor','плитка',origin='author',scene='s1')
    imported=entry('e2','walls','шпалери',origin='imported',scene=None)
    kept=conflict('c1','e1','лінолеум',status='kept',scene='s1')
    cards=[card('kitchen',[author,imported],[kept])]
    assert retract_scene(cards,'s1',POS)==[card('kitchen',[entry('e1','floor','плитка',origin='author',scene='s1'),
                                                           entry('e2','walls','шпалери',origin='imported',scene=None)],
                                                [conflict('c1','e1','лінолеум',status='kept',scene='s1')])]


def test_retract_leaves_cards_of_other_scenes_unchanged():
    tile=entry('e1','floor','плитка',scene='s2',sources=[('s2','a'),('s9','b')])
    result=retract_scene([card('kitchen',[tile])],'s1',POS)
    assert result==[card('kitchen',[entry('e1','floor','плитка',scene='s2',sources=[('s2','a'),('s9','b')])])]


def rerun_cards():
    """Scene s1 recorded the tile (its only source); s4 raised «лінолеум», which the author kept; s5's «паркет» is open."""
    tile=entry('le_tile','floor','світла плитка',scene='s1',sources=[('s1','світла плитка')])
    return [card('kitchen',[tile],[conflict('lc_k','le_tile','лінолеум',status='kept',scene='s4'),
                                   conflict('lc_o','le_tile','паркет',scene='s5')])]


def test_rerun_with_the_same_answer_keeps_the_entry_and_the_conflicts_of_other_scenes():
    outcome=rerun_setting(rerun_cards(),'s1',POS,PROSE,{'l1':'kitchen'},{},[item('світла плитка')],ids())
    assert outcome.cards==rerun_cards()
    assert counts(outcome)==(0,1,0,0,0)


def test_rerun_with_another_text_drops_the_entry_without_other_sources_and_its_conflicts():
    outcome=rerun_setting(rerun_cards(),'s1',POS,PROSE,{'l1':'kitchen'},{},[item('темна плитка',quote='плитка')],ids())
    assert rows(outcome.cards)==[('kitchen','le_1','floor','темна плитка','memory','s1',[('s1','плитка')])]
    assert conflict_rows(outcome.cards)==[]
    assert counts(outcome)==(1,0,0,0,0)


def test_rerun_does_not_write_a_conflict_on_the_retracted_entry():
    """The retracted tile is not current for the scene: the author's earlier «лінолеум» is, as without the earlier run."""
    lino=entry('le_lino','floor','лінолеум',origin='author',scene=None)
    tile=entry('le_tile','floor','світла плитка',scene='s1',sources=[('s1','світла плитка')])
    outcome=rerun_setting([card('kitchen',[lino,tile])],'s1',POS,PROSE,{'l1':'kitchen'},{},[item('темна плитка',quote='плитка')],
                          ids())
    assert rows(outcome.cards)==[('kitchen','le_lino','floor','лінолеум','author',None,[])]
    assert conflict_rows(outcome.cards)==[('kitchen','lc_1','floor','le_lino','темна плитка','плитка','s1','memory','open')]
    assert counts(outcome)==(0,0,1,0,0)


def test_rerun_same_text_with_a_later_source_keeps_one_entry():
    """Scene 1 rewritten, scene 5 still confirms the tile, the model says «плитка» again: one entry, anchored at s1."""
    sofa=entry('e0','furniture','диван',scene='s2')
    tile=entry('e1','floor','світла плитка',scene='s1',sources=[('s1','a'),('s5','b')])
    outcome=rerun_setting([card('kitchen',[sofa,tile])],'s1',POS,PROSE,{'l1':'kitchen'},{},[item('світла плитка')],ids())
    assert rows(outcome.cards)==[('kitchen','e0','furniture','диван','memory','s2',[('s2','q')]),
                                 ('kitchen','e1','floor','світла плитка','memory','s1',[('s1','світла плитка'),('s5','b')])]
    assert counts(outcome)==(0,1,0,0,0)


@pytest.mark.parametrize('aspect',['floor','furniture'])
def test_same_text_anchored_later_is_a_repeat_for_any_aspect(aspect):
    later=entry('e1',aspect,'світла плитка',scene='s5')
    outcome=run([card('kitchen',[later])],[item('Світла плитка.',aspect=aspect)])
    assert rows(outcome.cards)==[('kitchen','e1',aspect,'світла плитка','memory','s3',[('s5','q'),('s3','світла плитка')])]
    assert conflict_rows(outcome.cards)==[]
    assert counts(outcome)==(0,1,0,0,0)


def own_conflict_cards():
    """The author's «лінолеум»; s3 raised «світла плитка» against it, s5 raised «паркет» after that."""
    lino=entry('le_lino','floor','лінолеум',origin='author',scene=None)
    own=LocationConflict(id='lc_own',aspect='floor',entry_id='le_lino',text='світла плитка',quote='світла плитка',
                         scene_id='s3',origin='memory',status='open')
    return [card('kitchen',[lino],[own,conflict('lc_other','le_lino','паркет',scene='s5')])]


def watched_cards():
    """`own_conflict_cards` plus «cuisine» merged into the kitchen and an unrelated «hall»."""
    return [*own_conflict_cards(),card('cuisine',merged_into='kitchen'),card('hall')]


WATCHERS={'s1':['kitchen'],'s2':['hall','cuisine'],'s3':['kitchen'],'s4':['hall']}


def test_rerun_that_withdraws_own_conflict_reopens_the_scenes_of_its_merge_group():
    """s3 no longer says «світла плитка»: its conflict goes, and another scene may have repeated it, so the scenes of
    the kitchen's group (not s3 itself, not the hall's) run again."""
    outcome=rerun_setting(watched_cards(),'s3',POS,PROSE,{'l1':'kitchen'},{},[],ids(),watchers=WATCHERS)
    assert conflict_rows(outcome.cards)==[('kitchen','lc_other','floor','le_lino','паркет','q','s5','memory','open')]
    assert outcome.reopened_scene_ids==['s1','s2']


def test_identical_rerun_that_raises_own_conflict_again_reopens_nothing():
    outcome=rerun_setting(watched_cards(),'s3',POS,PROSE,{'l1':'kitchen'},{},[item('світла плитка')],ids(),watchers=WATCHERS)
    assert (outcome.cards,outcome.reopened_scene_ids)==(watched_cards(),[])


def test_retract_that_withdraws_own_conflict_reopens_the_scenes_of_its_merge_group():
    assert retract_reopened(watched_cards(),'s3',POS,watchers=WATCHERS)==['s1','s2']


def test_identical_rerun_keeps_own_open_conflict_id():
    outcome=rerun_setting(own_conflict_cards(),'s3',POS,PROSE,{'l1':'kitchen'},{},[item('світла плитка')],ids())
    assert outcome.cards==own_conflict_cards()
    assert counts(outcome)==(0,0,1,0,0)


def test_rerun_with_another_text_drops_own_open_conflict():
    outcome=rerun_setting(own_conflict_cards(),'s3',POS,PROSE,{'l1':'kitchen'},{},[item('плитка',quote='плитка')],ids())
    assert conflict_rows(outcome.cards)==[('kitchen','lc_other','floor','le_lino','паркет','q','s5','memory','open'),
                                          ('kitchen','lc_1','floor','le_lino','плитка','плитка','s3','memory','open')]
    assert counts(outcome)==(0,0,1,0,0)


def test_identical_rerun_revives_own_entry_before_the_current_one():
    """The scene's own tile, alone in its sources, comes back as a repeat: the author's «лінолеум», current for the
    scene once the tile is retracted, gets no conflict."""
    def cards():
        lino=entry('le_lino','floor','лінолеум',origin='author',scene=None)
        tile=entry('le_tile','floor','світла плитка',scene='s1',sources=[('s1','світла плитка')])
        return [card('kitchen',[lino,tile])]
    outcome=rerun_setting(cards(),'s1',POS,PROSE,{'l1':'kitchen'},{},[item('світла плитка')],ids())
    assert outcome.cards==cards()
    assert counts(outcome)==(0,1,0,0,0)


def test_revival_on_a_full_card():
    def full():
        entries=[entry(f'e{n}','furniture',f'річ {n}') for n in range(200)]
        entries[7]=entry('e7','furniture','диван',scene='s3',sources=[('s3','диван')])
        return [card('kitchen',entries)]
    outcome=rerun_setting(full(),'s3',POS,PROSE,{'l1':'kitchen'},{},[item('диван',aspect='furniture',quote='диван')],ids())
    assert outcome.cards==full()
    assert counts(outcome)==(0,1,0,0,0)


def test_new_item_on_a_full_card_with_an_emptied_entry_is_over_cap():
    """The emptied «диван» still counts towards the cap until it is purged: the new «стіл» does not fit, the revived
    «диван» keeps the card at 200."""
    def full():
        entries=[entry(f'e{n}','furniture',f'річ {n}') for n in range(200)]
        entries[7]=entry('e7','furniture','диван',scene='s3',sources=[('s3','диван')])
        return [card('kitchen',entries)]
    outcome=rerun_setting(full(),'s3',POS,PROSE,{'l1':'kitchen'},{},
                          [item('стіл',aspect='furniture',quote='диван'),item('диван',aspect='furniture',quote='диван')],ids())
    assert outcome.cards==full()
    assert counts(outcome)==(0,1,0,0,1)


def test_superseded_text_of_single_aspect_is_compared_with_the_current_entry():
    """Tile from s1, linoleum from s4 (a renovation); scene 6 says tile: a conflict against the linoleum."""
    tile=entry('e1','floor','світла плитка',scene='s1')
    lino=entry('e2','floor','лінолеум',scene='s4')
    outcome=apply_setting([card('kitchen',[tile,lino])],'s6',{**POS,'s6':5},PROSE,{'l1':'kitchen'},{},
                          [item('світла плитка')],ids())
    assert rows(outcome.cards)==[('kitchen','e1','floor','світла плитка','memory','s1',[('s1','q')]),
                                 ('kitchen','e2','floor','лінолеум','memory','s4',[('s4','q')])]
    assert conflict_rows(outcome.cards)==[('kitchen','lc_1','floor','e2','світла плитка','світла плитка','s6','memory','open')]
    assert counts(outcome)==(0,0,1,0,0)


@pytest.mark.parametrize('aspect',['floor','furniture'])
def test_later_author_entry_with_same_text_is_not_a_repeat(aspect):
    """The author's tile from s5; scene 1 says tile: a new entry from s1, the author's stays as it is."""
    later=entry('e1',aspect,'світла плитка',origin='author',scene='s5')
    outcome=apply_setting([card('kitchen',[later])],'s1',POS,PROSE,{'l1':'kitchen'},{},[item('світла плитка',aspect=aspect)],
                          ids())
    assert rows(outcome.cards)==[('kitchen','e1',aspect,'світла плитка','author','s5',[]),
                                 ('kitchen','le_1',aspect,'світла плитка','memory','s1',[('s1','світла плитка')])]
    assert counts(outcome)==(1,0,0,0,0)


def test_revival_across_merge_group():
    def cards():
        return [card('kitchen'),card('cuisine',[entry('e1','furniture','диван',scene='s3',sources=[('s3','диван')])],
                                     merged_into='kitchen')]
    outcome=rerun_setting(cards(),'s3',POS,PROSE,{'l1':'kitchen'},{},[item('диван',aspect='furniture',quote='диван')],ids())
    assert outcome.cards==cards()
    assert counts(outcome)==(0,1,0,0,0)


def test_rerun_without_an_earlier_run_equals_apply():
    cards=[card('kitchen',[entry('e1','furniture','диван',scene='s2')])]
    items=[item('диван',aspect='furniture',quote='диван'),item('світла плитка')]
    assert rerun_setting(cards,'s3',POS,PROSE,{'l1':'kitchen'},{},items,ids())==run(cards,items)


@pytest.mark.parametrize('text',[
    'не json',
    '{"entries":['+','.join(['{"place":"l1","aspect":"floor","text":"т","quote":"ц","same_as":null}']*31)+']}',
    '{"entries":[{"place":"l1","aspect":"floor","text":"т","quote":"ц","same_as":null,"why":"x"}]}',
    '{"entries":[],"note":"x"}',
    '{"entries":[{"place":"l1","aspect":"floor","text":"т","quote":"ц","same_as":7}]}',
],ids=['not_json','31_entries','extra_item_field','extra_top_field','same_as_number'])
def test_parse_setting_rejects(text):
    with pytest.raises(ValueError,match='^Відповідь етапу обстановки не відповідає схемі$'):parse_setting(text)


def test_parse_setting_accepts_thirty_entries_and_null_same_as():
    one='{"place":"l1","aspect":"general","text":"'+'т'*301+'","quote":"ц","same_as":null}'
    response=parse_setting('{"entries":['+','.join([one]*29+['{"place":"l2","aspect":"floor","text":"т","quote":"ц","same_as":"e1"}'])+']}')
    assert len(response.entries)==30
    assert response.entries[0]==SettingItem(place='l1',aspect='general',text='т'*301,quote='ц',same_as=None)
    assert response.entries[29]==SettingItem(place='l2',aspect='floor',text='т',quote='ц',same_as='e1')


def test_parse_setting_unwraps_one_model_fence():
    response=parse_setting('```json\n{"entries":[{"place":"l1","aspect":"floor","text":"т","quote":"ц","same_as":null}]}\n```')
    assert response.entries==[SettingItem(place='l1',aspect='floor',text='т',quote='ц',same_as=None)]


# PR 3: a source remembers who gave it (`by`) and where its quote is (`kind`); the pass applies the rule as `model`.

def accepted(sources):
    """A `model` floor entry «плитка» accepted from the pass, anchored at its earliest source."""
    return LocationEntry(id='e1',aspect='floor',text='плитка',origin='model',availability='from_scene',
                         available_from_scene_id=sources[0].scene_id,sources=sources)


MODEL_PLAN=EntrySource(scene_id='s1',quote='плитка на підлозі',by='model',kind='plan')
TEXTS={'prose':'','plan':'Кухня: плитка на підлозі'}


def place(text,quote,source,aspect='floor'):
    return PlaceItem(place='l1',aspect=aspect,text=text,quote=quote,scene='s1',source=source)


def propose(cards,items,scene='s1',texts=TEXTS):
    return propose_setting(cards,scene,POS,texts,{'l1':'kitchen'},{},items,ids())


@pytest.mark.req('LOCATION-ENTRIES')
def test_rerun_keeps_model_sources():
    cards=[card('kitchen',[accepted([MODEL_PLAN])])]
    outcome=rerun_setting(cards,'s1',POS,PROSE,{'l1':'kitchen'},{},[],ids())
    assert outcome.cards==[card('kitchen',[accepted([MODEL_PLAN])])]
    assert outcome.reopened_scene_ids==[]


@pytest.mark.req('LOCATION-ENTRIES')
def test_rerun_drops_memory_source_on_model_entry():
    memory=EntrySource(scene_id='s2',quote='плитка')
    outcome=rerun_setting([card('kitchen',[accepted([MODEL_PLAN,memory])])],'s2',POS,PROSE,{'l1':'kitchen'},{},[],ids())
    assert outcome.cards==[card('kitchen',[accepted([MODEL_PLAN])])]


@pytest.mark.req('LOCATION-ENTRIES')
def test_retract_scene_keeps_a_model_source_of_the_scene():
    assert retract_scene([card('kitchen',[accepted([MODEL_PLAN])])],'s1',POS)==[card('kitchen',[accepted([MODEL_PLAN])])]


@pytest.mark.req('LOCATION-ENTRIES')
def test_rerun_repeat_of_an_accepted_entry_adds_no_second_source_of_the_scene():
    outcome=rerun_setting([card('kitchen',[accepted([MODEL_PLAN])])],'s1',POS,'На підлозі плитка.',{'l1':'kitchen'},{},
                          [item('плитка',quote='плитка')],ids())
    assert outcome.cards==[card('kitchen',[accepted([MODEL_PLAN])])]
    assert counts(outcome)==(0,1,0,0,0)


@pytest.mark.req('LOCATION-ENTRIES')
def test_propose_plan_quote_adds_model_entry():
    outcome=propose([card('kitchen')],[place('плитка','плитка на підлозі','plan')])
    assert counts(outcome)==(1,0,0,0,0)
    assert outcome.added_ids==['le_1']
    assert outcome.cards==[card('kitchen',[LocationEntry(
        id='le_1',aspect='floor',text='плитка',origin='model',availability='from_scene',available_from_scene_id='s1',
        sources=[MODEL_PLAN])])]


@pytest.mark.req('LOCATION-ENTRIES')
def test_propose_plan_quote_not_in_prose_is_dropped_for_prose_source():
    outcome=propose([card('kitchen')],[place('плитка','плитка на підлозі','prose')])
    assert counts(outcome)==(0,0,0,1,0)
    assert outcome.cards==[card('kitchen')]


@pytest.mark.req('LOCATION-ENTRIES')
def test_propose_prose_quote_not_in_plan_is_dropped_for_plan_source():
    outcome=propose([card('kitchen')],[place('плитка','світла плитка','plan')],
                    texts={'prose':PROSE,'plan':''})
    assert counts(outcome)==(0,0,0,1,0)


@pytest.mark.req('LOCATION-ENTRIES')
def test_propose_repeat_writes_a_model_source():
    memory=entry('e1','floor','плитка',scene='s1')
    outcome=propose([card('kitchen',[memory])],[place('плитка','світла плитка','prose')],scene='s2',
                    texts={'prose':PROSE,'plan':''})
    assert rows(outcome.cards)==[('kitchen','e1','floor','плитка','memory','s1',[('s1','q'),('s2','світла плитка')])]
    assert [(s.by,s.kind) for s in outcome.cards[0].entries[0].sources]==[('memory','prose'),('model','prose')]
    assert (outcome.added_ids,outcome.conflict_ids)==([],[])


@pytest.mark.req('LOCATION-ENTRIES')
def test_propose_conflict_has_model_origin():
    memory=entry('e1','floor','плитка',scene='s1')
    outcome=propose([card('kitchen',[memory])],[place('лінолеум','лінолеум','prose')],scene='s2',
                    texts={'prose':'На підлозі лінолеум.','plan':''})
    assert counts(outcome)==(0,0,1,0,0)
    assert conflict_rows(outcome.cards)==[('kitchen','lc_1','floor','e1','лінолеум','лінолеум','s2','model','open')]
    assert outcome.conflict_ids==['lc_1']


@pytest.mark.req('LOCATION-ENTRIES')
def test_apply_reports_the_ids_of_added_entries_in_item_order():
    outcome=run([card('kitchen')],[item('диван',aspect='furniture',quote='диван'),item('світла плитка')])
    assert outcome.added_ids==['le_1','le_2']
    assert outcome.conflict_ids==[]


@pytest.mark.req('LOCATION-ENTRIES')
def test_rerun_reports_a_conflict_raised_again_by_its_id():
    outcome=rerun_setting(early_conflict_cards(),'s3',POS,PROSE,{'l1':'kitchen'},{},[item('світла плитка')],ids())
    assert outcome.conflict_ids==['lc_own']
    assert outcome.added_ids==[]


@pytest.mark.req('LOCATION-ENTRIES')
def test_apply_writes_memory_sources_with_default_by_and_kind():
    outcome=run([card('kitchen')],[item('світла плитка')])
    assert outcome.cards[0].entries[0].sources==[EntrySource(scene_id='s3',quote='світла плитка',by='memory',kind='prose')]


# Round 1: the stage keeps what was accepted from the pass; the pass takes over the stage's source of its scene.

def pass_conflict():
    return LocationConflict(id='lc_pass',aspect='floor',entry_id='e1',text='лінолеум',quote='лінолеум',scene_id='s1',
                            origin='model',status='open')


@pytest.mark.req('LOCATION-ENTRIES')
def test_rerun_keeps_an_open_pass_conflict_of_the_scene():
    cards=[card('kitchen',[entry('e1','floor','плитка',scene='s1',sources=[('s2','q')])],[pass_conflict()])]
    outcome=rerun_setting(cards,'s1',POS,PROSE,{'l1':'kitchen'},{},[],ids())
    assert conflict_rows(outcome.cards)==[('kitchen','lc_pass','floor','e1','лінолеум','лінолеум','s1','model','open')]
    assert outcome.reopened_scene_ids==[]


@pytest.mark.req('LOCATION-ENTRIES')
def test_retract_scene_withdraws_an_open_stage_conflict_but_keeps_a_pass_one():
    stage=conflict('lc_stage','e1','бетон',scene='s1')
    cards=[card('kitchen',[entry('e1','floor','плитка',scene='s1',sources=[('s2','q')])],[stage,pass_conflict()])]
    assert [c.id for c in retract_scene(cards,'s1',POS)[0].conflicts]==['lc_pass']


@pytest.mark.req('LOCATION-ENTRIES')
def test_propose_repeat_replaces_the_stage_source_of_the_scene_in_place():
    memory=entry('e1','floor','плитка',scene='s1',sources=[('s1','q'),('s2','q2')])
    outcome=propose([card('kitchen',[memory])],[place('плитка','плитка на підлозі','plan')])
    assert outcome.cards[0].entries[0].sources==[MODEL_PLAN,EntrySource(scene_id='s2',quote='q2')]
    assert counts(outcome)==(0,1,0,0,0)


@pytest.mark.req('LOCATION-ENTRIES')
def test_rerun_after_the_pass_took_over_the_source_keeps_the_entry():
    memory=entry('e1','floor','плитка',scene='s1')
    taken=propose([card('kitchen',[memory])],[place('плитка','плитка на підлозі','plan')]).cards
    outcome=rerun_setting(taken,'s1',POS,PROSE,{'l1':'kitchen'},{},[],ids())
    assert rows(outcome.cards)==[('kitchen','e1','floor','плитка','memory','s1',[('s1','плитка на підлозі')])]
    assert outcome.cards[0].entries[0].sources==[MODEL_PLAN]


@pytest.mark.req('LOCATION-ENTRIES')
def test_place_item_accepts_an_unknown_source():
    assert PlaceItem(place='l1',aspect='floor',text='плитка',quote='q',scene='s1',source='note').source=='note'


@pytest.mark.req('LOCATION-ENTRIES')
def test_propose_drops_an_item_with_an_unknown_source():
    outcome=propose([card('kitchen')],[place('плитка','плитка на підлозі','note'),place('плитка','плитка на підлозі','plan')])
    assert counts(outcome)==(1,0,0,1,0)
    assert outcome.added_ids==['le_1']


# ---------------------------------------------------------------- a conflict remembers its scenes (stale setting, §4)

def src(scene,by='memory',quote='q'):
    return EntrySource(scene_id=scene,quote=quote,by=by)


def told(scene='s3',also=(),status='open',origin='memory',text='світла плитка',id='lc_t',entry_id='le_lino'):
    """A conflict of the floor written since conflicts remember their scenes."""
    return LocationConflict(id=id,aspect='floor',entry_id=entry_id,text=text,quote='світла плитка',scene_id=scene,origin=origin,
                            status=status,also=None if also is None else list(also))


def lino_card(*conflicts,entries=()):
    return card('kitchen',[entry('le_lino','floor','лінолеум',origin='author',scene=None),*entries],conflicts)


def says(cards):
    """(id, first scene, the other scenes) of every conflict."""
    return [(x.id,x.scene_id,None if x.also is None else [s.scene_id for s in x.also]) for c in cards for x in c.conflicts]


def rerun(cards,scene,items,watchers=None):
    return rerun_setting(cards,scene,POS,PROSE,{'l1':'kitchen'},{},items,ids(),watchers=watchers or {})


def test_a_new_conflict_of_the_stage_and_of_the_pass_knows_it_has_no_other_scene():
    assert says(run([lino_card()],[item('світла плитка')]).cards)==[('lc_1','s3',[])]
    passed=propose_setting([lino_card()],'s3',POS,{'prose':PROSE,'plan':''},{'l1':'kitchen'},{},
                           [PlaceItem(place='l1',aspect='floor',text='світла плитка',quote='світла плитка',scene='s3')],ids())
    assert says(passed.cards)==[('lc_1','s3',[])]


@pytest.mark.parametrize('scene, before, after',[
    ('s5',told('s3'),('lc_t','s3',['s5'])),
    ('s2',told('s3'),('lc_t','s2',['s3'])),
    ('s4',told('s2',[src('s5')]),('lc_t','s2',['s4','s5'])),
    ('s5',told('s3',status='kept'),('lc_t','s3',[])),
    ('s5',told('s3',also=None),('lc_t','s3',None))],
    ids=['later','earlier leads','between','kept','unknown stays unknown'])
def test_a_repeat_of_the_stage_adds_its_scene_in_scene_order(scene,before,after):
    outcome=run([lino_card(before)],[item('світла плитка')],scene=scene)
    assert (says(outcome.cards),counts(outcome))==([after],(0,1,0,0,0))


def test_one_answer_that_says_the_conflict_twice_adds_its_scene_once():
    outcome=run([lino_card(told('s3'))],[item('світла плитка'),item('Світла плитка.')],scene='s5')
    assert says(outcome.cards)==[('lc_t','s3',['s5'])]


def test_a_repeat_of_the_pass_adds_no_scene():
    outcome=propose_setting([lino_card(told('s3'))],'s5',POS,{'prose':PROSE,'plan':''},{'l1':'kitchen'},{},
                            [PlaceItem(place='l1',aspect='floor',text='світла плитка',quote='світла плитка',scene='s5')],ids())
    assert says(outcome.cards)==[('lc_t','s3',[])]


def test_a_scene_over_the_limit_makes_the_scenes_of_the_conflict_unknown():
    positions={f'x{n}':n for n in range(22)}
    full=told('x0',[src(f'x{n}') for n in range(1,21)])
    outcome=apply_setting([lino_card(full)],'x21',positions,PROSE,{'l1':'kitchen'},{},[item('світла плитка')],ids())
    assert says(outcome.cards)==[('lc_t','x0',None)]


def test_a_conflict_its_first_scene_leaves_goes_on_with_the_next_one_and_reopens_nothing():
    outcome=rerun([lino_card(told('s3',[src('s4',by='model',quote='друга'),src('s5')]))],'s3',[],WATCHERS)
    left=outcome.cards[0].conflicts
    assert [(x.id,x.scene_id,x.quote,x.origin,[s.scene_id for s in x.also]) for x in left]==[('lc_t','s4','друга','model',['s5'])]
    assert outcome.reopened_scene_ids==[]


def test_a_conflict_with_no_other_scene_goes_and_reopens_nothing():
    outcome=rerun([lino_card(told('s3'))],'s3',[],WATCHERS)
    assert (says(outcome.cards),outcome.reopened_scene_ids)==([],[])


def test_a_scene_that_no_longer_repeats_a_conflict_leaves_it():
    outcome=rerun([lino_card(told('s2',[src('s3'),src('s5')]))],'s3',[],WATCHERS)
    assert (says(outcome.cards),outcome.reopened_scene_ids)==([('lc_t','s2',['s5'])],[])


@pytest.mark.parametrize('scene',['s3','s5'])
def test_identical_rerun_keeps_the_scenes_of_a_conflict(scene):
    cards=[lino_card(told('s3',[src('s5',quote='світла плитка')]))]
    assert rerun(cards,scene,[item('світла плитка')]).cards==cards


def test_a_purged_entry_reopens_every_scene_of_its_conflicts():
    gone=card('kitchen',[entry('e1','floor','лінолеум',scene='s1')],[told('s3',[src('s5')],entry_id='e1')])
    outcome=rerun([gone],'s1',[])
    assert (rows(outcome.cards),says(outcome.cards),outcome.reopened_scene_ids)==([],[],['s3','s5'])


# ---------------------------------------------------------------- a scene that left its places (stale setting, §2)

def leave(cards,scene,kept,watchers=None):
    return leave_places(cards,scene,POS,set(kept),watchers=watchers or {})


def test_a_scene_that_left_takes_its_entries_and_conflicts_along():
    kitchen=lino_card(told('s3'),told('s3',origin='model',text='паркет',id='lc_p'),entries=[
        entry('e1','furniture','диван',scene='s3'),
        entry('e2','furniture','стіл',scene='s3',sources=[('s3','a'),('s5','b')])])
    cards,reopened=leave([kitchen,card('hall',[entry('e9','furniture','шафа',scene='s3')])],'s3',['hall'])
    assert rows(cards)==[('kitchen','le_lino','floor','лінолеум','author',None,[]),
                         ('kitchen','e2','furniture','стіл','memory','s5',[('s5','b')]),
                         ('hall','e9','furniture','шафа','memory','s3',[('s3','q')])]
    assert (says(cards),reopened)==([],[])


def test_what_the_author_settled_or_accepted_stays_when_the_scene_leaves():
    accepted=entry('e1','furniture','диван',origin='model',scene='s3')
    accepted.sources=[src('s3',by='model')]
    edited=entry('e2','furniture','стіл',origin='author',scene='s3',sources=[('s3','q')])
    cards=[lino_card(told('s3',status='kept'),entries=[accepted,edited,entry('e3','walls','сірі',origin='imported',scene=None)])]
    assert leave(cards,'s3',[])==(cards,[])


def test_a_card_merged_into_a_place_of_the_scene_is_not_left():
    cards=[card('kitchen'),card('cuisine',[entry('e1','furniture','диван',scene='s3')],merged_into='kitchen')]
    assert leave(cards,'s3',['kitchen'])==(cards,[])


def test_leaving_reopens_the_scenes_of_conflicts_with_a_purged_entry_and_of_an_old_conflict():
    purged=card('hall',[entry('e1','floor','лінолеум',scene='s3')],[told('s4',[src('s5')],entry_id='e1')])
    old=card('kitchen',[entry('le_lino','floor','лінолеум',origin='author',scene=None)],[told('s3',also=None,id='lc_old')])
    cards,reopened=leave([purged,old],'s3',[],{'s1':['kitchen'],'s2':['garden']})
    assert (rows(cards),says(cards),reopened)==([('kitchen','le_lino','floor','лінолеум','author',None,[])],[],['s4','s5','s1'])


# ---------------------------------------------------------------- a conflict no scene says any more (stale setting, §3)

def live(cards,silent,watchers=None):
    return live_conflicts(cards,POS,lambda scene_id,quote:scene_id not in silent,watchers=watchers or {})


def test_a_conflict_whose_scenes_are_silent_goes():
    assert [says(live([lino_card(told('s3',[src('s5')]))],silent)[0]) for silent in ({'s3','s5'},{'s3'},{'s5'},set())]==[
        [],[('lc_t','s5',[])],[('lc_t','s3',[])],[('lc_t','s3',['s5'])]]


def test_a_kept_and_an_imported_conflict_need_no_scene():
    filed=LocationConflict(id='lc_f',aspect='floor',entry_id='le_lino',text='паркет',quote='підлога: паркет',origin='imported')
    cards=[lino_card(told('s3',status='kept'),filed)]
    assert live(cards,set(POS))==(cards,[])


def test_a_silent_old_conflict_reopens_the_scenes_of_its_place():
    cards,reopened=live([lino_card(told('s3',also=None))],{'s3'},{'s1':['kitchen'],'s2':['hall'],'s3':['kitchen']})
    assert (says(cards),reopened)==([],['s1'])


def test_after_a_reorder_the_scene_that_is_now_earliest_leads_the_conflict():
    cards,_=live_conflicts([lino_card(told('s3',[src('s5')]))],{**POS,'s5':-1},lambda scene_id,quote:True,watchers={})
    assert says(cards)==[('lc_t','s5',['s3'])]


# ---------------------------------------------------------------- two areas and a part of a text (stale setting, §5)

def part(scene):
    return EntrySource(scene_id=scene,quote='світла плитка',partial=True)


def full(scene):
    return EntrySource(scene_id=scene,quote='світла плитка')


def ground(text,*sources,id='le_g',origin='memory',scene=None):
    return LocationEntry(id=id,aspect='floor',text=text,origin=origin,sources=list(sources),
                         availability='from_scene' if sources else 'timeless',
                         available_from_scene_id=sources[0].scene_id if sources else None)


def held(cards):
    """(id, text, [(scene, whether it says only a part)]) of every entry."""
    return [(e.id,e.text,[(s.scene_id,s.partial) for s in e.sources]) for c in cards for e in c.entries]


def floors(*texts):
    return [item(text) for text in texts]


def test_a_text_against_an_entry_that_was_there_is_still_a_conflict():
    outcome=rerun([card('kitchen',[ground('гравій',full('s1'))])],'s3',floors('трава'))
    assert (held(outcome.cards),says(outcome.cards))==([('le_g','гравій',[('s1',False)])],[('lc_1','s3',[])])


def test_a_joined_text_of_300_characters_is_kept_and_one_more_is_a_conflict():
    fits=rerun([card('kitchen')],'s3',floors('а'*100,'б'*198))
    over=rerun([card('kitchen')],'s3',floors('а'*100,'б'*199))
    assert held(fits.cards)==[('le_1','а'*100+'; '+'б'*198,[('s3',False)])]
    assert (held(over.cards),[c.text for c in over.cards[0].conflicts])==([('le_1','а'*100,[('s3',False)])],['б'*199])


def test_a_text_the_author_decided_on_is_not_joined():
    kept=told('s1',status='kept',text='трава',entry_id='gone')
    outcome=rerun([card('kitchen',(),[kept])],'s3',floors('гравій','трава'))
    assert (held(outcome.cards),outcome.cards[0].conflicts)==([('le_1','гравій',[('s3',False)])],[kept])


def test_the_pass_neither_joins_nor_takes_a_part_for_a_repeat():
    items=[PlaceItem(place='l1',aspect='floor',text=text,quote='світла плитка',scene='s3') for text in ('гравій; трава','трава','мох')]
    outcome=propose_setting([card('kitchen')],'s3',POS,{'prose':PROSE,'plan':''},{'l1':'kitchen'},{},items,ids())
    assert (held(outcome.cards),[c.text for c in outcome.cards[0].conflicts])==([('le_1','гравій; трава',[('s3',False)])],['трава','мох'])


@pytest.mark.parametrize('text,sources',[
    ('трава',[('s1',False),('s3',True)]),                   # a part
    ('Гравій — трава на березі',[('s1',False),('s3',False)]),   # the same words, another punctuation
],ids=['part','same_words'])
def test_a_part_of_the_entry_is_a_repeat(text,sources):
    outcome=rerun([card('kitchen',[ground('гравій; трава на березі',full('s1'))])],'s3',floors(text))
    assert (held(outcome.cards),counts(outcome))==([('le_g','гравій; трава на березі',sources)],(0,1,0,0,0))


@pytest.mark.parametrize('old,new',[
    ('трава','трава на березі'),            # more detailed
    ('гравій; трава на березі','гравій на березі'),   # not in a row
    ('білі, не чорні','чорні, не білі'),
    ('плитка без візерунка','плитка'),
    ('tile, not wood','wood'),
    ('гравій','—'),                         # no words
])
def test_what_is_not_a_part_is_a_conflict(old,new):
    outcome=rerun([card('kitchen',[ground(old,full('s1'))])],'s3',floors(new))
    assert (held(outcome.cards),counts(outcome))==([('le_g',old,[('s1',False)])],(0,0,1,0,0))


def test_an_earlier_scene_that_says_a_part_starts_the_entry_as_any_repeat_does():
    outcome=rerun([card('kitchen',[ground('гравій; трава',full('s5'))])],'s1',floors('трава'))
    assert rows(outcome.cards)==[('kitchen','le_g','floor','гравій; трава','memory','s1',
                                  [('s5','світла плитка'),('s1','світла плитка')])]


def test_a_part_changes_no_entry_of_the_author():
    cards=[card('kitchen',[ground('гравій; трава',origin='author')])]
    outcome=rerun(cards,'s3',floors('трава'))
    assert (outcome.cards,counts(outcome))==(cards,(0,1,0,0,0))


def test_an_entry_without_a_full_source_goes_and_the_scenes_of_its_parts_run_again():
    outcome=rerun([card('kitchen',[ground('гравій; трава',full('s1'),part('s4'),part('s3'))])],'s1',[])
    assert (held(outcome.cards),outcome.reopened_scene_ids)==([],['s4','s3'])


def test_a_scene_that_leaves_takes_the_entry_only_parts_are_left_of():
    cards,reopened=leave([card('kitchen',[ground('гравій; трава',full('s1'),part('s4'))])],'s1',[])
    assert (held(cards),reopened)==([],['s4'])


def test_the_full_text_later_makes_the_part_of_the_scene_full():
    outcome=rerun([card('kitchen',[ground('гравій; трава',full('s1'))])],'s3',floors('трава','мох','гравій; трава'))
    assert held(outcome.cards)==[('le_g','гравій; трава',[('s1',False),('s3',False)])]


# The same answer again changes nothing, whoever else says the entry.
@pytest.mark.parametrize('texts',[
    ('гравій','трава на березі'),
    ('гравій','трава на березі','трава','гравій'),
    ('плитка без візерунка','дошки'),       # a negation: known by the joining, not by its parts
    ('а'*100,'б'*199,'в'),                  # the second is over the limit and is a conflict
],ids=['two','repeated','negation','over_limit'])
@pytest.mark.parametrize('others',[(),('full',),('part',)],ids=['alone','full','part'])
def test_the_same_answer_changes_no_joined_entry(texts,others):
    first=rerun([card('kitchen')],'s1',floors(*texts)).cards
    kinds={'full':full('s4'),'part':part('s4')}
    first[0].entries[0].sources.extend(kinds[kind] for kind in others)
    first[0].conflicts.append(told('s5',text='мармур',entry_id='le_1',id='lc_other'))
    again=rerun(first,'s1',floors(*texts))
    assert (again.cards,again.reopened_scene_ids)==(first,[])


def test_the_same_part_again_keeps_its_place_among_the_sources():
    cards=[card('kitchen',[ground('гравій; трава',full('s1'),part('s3'),part('s4'))])]
    assert rerun(cards,'s3',floors('трава')).cards==cards


def test_parts_in_another_order_revive_the_entry():
    outcome=rerun([card('kitchen',[ground('гравій; трава',full('s1'))])],'s1',floors('трава','гравій'))
    assert held(outcome.cards)==[('le_g','гравій; трава',[('s1',False)])]


def test_one_part_does_not_revive_the_whole_entry():
    outcome=rerun([card('kitchen',[ground('гравій; трава',full('s1'),part('s4'))])],'s1',floors('гравій'))
    assert (held(outcome.cards),outcome.reopened_scene_ids)==([('le_1','гравій',[('s1',False)])],['s4'])


def test_a_new_area_makes_a_new_joined_entry():
    outcome=rerun([card('kitchen',[ground('гравій; трава',full('s1'))])],'s1',floors('гравій','трава','мох'))
    assert held(outcome.cards)==[('le_1','гравій; трава; мох',[('s1',False)])]
