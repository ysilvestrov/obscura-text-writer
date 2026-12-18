import pytest
from pydantic import ValidationError

from storygen.location_entries import LocationConflict, LocationEntry, norm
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


def test_norm():
    assert norm(' «Світла»  плитка… ')=='світла плитка'
    assert norm('Двері — з табличкою.')=='двері - з табличкою'
