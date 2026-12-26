"""LOCATION-ENTRIES-S15: every reader of the setting — the import, the places pass, a settled merge disagreement — takes
what is in force, not what a decision of the author took out."""
import pytest

from storygen.location_entries import available_from, standing
from storygen.locations import location_id, normalize
from storygen.locations_import import merge_places
from storygen.storage.locations import _common_text, _others
from tests.test_location_contradictions import FLOOR, POSITIONS, card, given, pair, said

HERE=location_id('s',normalize(('Читальня',)))
TILE,WOOD=given('a','плитка',**FLOOR),said('n','дошки','s3',**FLOOR)


def room(entries,records):
    return {HERE:card(entries,records,id=HERE)}


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('order',[(TILE,WOOD),(WOOD,TILE)])
def test_a_file_differs_from_the_chosen_floor_and_repeats_the_other_one(order):
    cards=room(order,[pair('a','n','chosen',chosen_id='n',**FLOOR)])
    merge=merge_places(cards,'s','## Читальня\nпокриття: камінь\nпокриття: плитка\n',active=POSITIONS)
    assert [(c.entry_id,c.text) for c in merge.conflicts[HERE]]==[('n','камінь')]
    assert (merge.entries,merge.skipped_repeats)==({},1)


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('first,expected',[(TILE,('timeless',None)),(said('a','плитка','s2',**FLOOR),('from_scene','s2'))])
def test_the_chosen_entry_starts_where_the_other_one_did(first,expected):
    stands=standing(room([first,WOOD],[pair('a','n','chosen',chosen_id='n',**FLOOR)]),HERE,POSITIONS)
    assert available_from(WOOD,stands,POSITIONS)==expected
    assert available_from(first,stands,POSITIONS)==(first.availability,first.available_from_scene_id)


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_common_text_rests_on_what_is_in_force():
    other=card([given('b','килим',**FLOOR)],id='d',merged_into=HERE)
    cards={**room([TILE,WOOD],[pair('a','n','chosen',chosen_id='n',**FLOOR)]),'d':other}
    common=_common_text(cards,HERE,'floor','дошки; килим',POSITIONS)
    assert (common.own.id,[e.id for e in common.used],common.availability)==('n',['n','b'],'timeless')


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_fingerprint_of_the_other_cards_leaves_out_what_a_decision_took_out():
    plain={HERE:card([],id=HERE),'d':card([WOOD],id='d',merged_into=HERE)}
    decided={HERE:card([],id=HERE),'d':card([TILE,WOOD],[pair('a','n','chosen',chosen_id='n',**FLOOR)],id='d',merged_into=HERE)}
    assert _others(decided,HERE,'floor',POSITIONS)==_others(plain,HERE,'floor',POSITIONS)
