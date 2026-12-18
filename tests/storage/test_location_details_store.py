"""LOCATION-DETAILS-S01: CAS of the place-detail marks and «move to description»; no journal text or claim_id changes."""
import hashlib
import json

import pytest

from storygen.domain import RevisionConflict
from storygen.memory.journal import MemoryJournal, _add_event
from storygen.storage import locations as store
from storygen.storage.location_details import (
    DETAIL_CORE, DETAIL_NO_PLACE, DETAIL_OTHER_PLACE, DETAIL_TIMELINE, DETAIL_UNKNOWN,
    move_detail_to_description, set_detail_mark)
from tests.generation.test_location_context import legacy_description, lid, setup, write


def prepared(tmp_path):
    """A story with the card «Дім / кухня» and scene 1 whose memory holds the records of the brief."""
    repo, story, first, second = setup(tmp_path)
    kitchen = lid(story, 'Дім', 'кухня')
    write(repo, lambda db: legacy_description(db, story.id, kitchen, 'Тісна.'))
    prose = repo.save_version(story.id, first.id, 'manual', 'Юлія чекала у кухні.', [])
    repo.set_head(first.id, 'prose', prose.id, repo.get_scene(first.id).revision)
    events = [
        _add_event('character_states', 'Один монітор', prose.id, 'Юлія чекала у кухні.', 0, location_ids=[kitchen]),
        _add_event('facts', 'Маяк видно', prose.id, 'Юлія чекала у кухні.', 1, location_ids=[kitchen]),
        _add_event('timeline', 'Настав вечір', prose.id, 'Юлія чекала у кухні.', 2, location_ids=[kitchen]),
        _add_event('character_states', 'Юлія в синьому', prose.id, 'Юлія чекала у кухні.', 3, ['j'], slot='clothing', location_ids=[kitchen]),
        _add_event('facts', 'Без місця', prose.id, 'Юлія чекала у кухні.', 4),
    ]
    memory = repo.save_version(story.id, first.id, 'memory',
                               MemoryJournal(schema_version=3, source_prose_ids=[prose.id], events=events).model_dump_json(), [prose.id])
    repo.set_head(first.id, 'memory', memory.id, repo.get_scene(first.id).revision)
    ids = {e.text: e.claim_id for e in events}
    return repo, story, first, kitchen, ids


def revision(repo, story):
    return repo.get_story(story.id).revision


def head_digest(repo, scene_id):
    ref = repo.get_version(repo.get_scene(scene_id).heads['memory'])
    return ref.id, ref.sha256


@pytest.mark.req('LOCATION-DETAILS')
def test_shown_mark_on_a_fact_bumps_the_revision_and_same_state_does_not(tmp_path):
    repo, story, _, _, ids = prepared(tmp_path)
    fact, rev = ids['Маяк видно'], revision(repo, story)
    s = set_detail_mark(repo, story.id, fact, 'shown', rev)
    assert s.location_detail_marks[fact].mode == 'shown' and s.revision == rev + 1
    assert set_detail_mark(repo, story.id, fact, 'shown', rev + 1).revision == rev + 1
    assert revision(repo, story) == rev + 1


@pytest.mark.req('LOCATION-DETAILS')
def test_back_to_auto_with_empty_hidden_at_removes_the_mark_from_the_payload(tmp_path):
    repo, story, _, _, ids = prepared(tmp_path)
    fact, rev = ids['Маяк видно'], revision(repo, story)
    set_detail_mark(repo, story.id, fact, 'shown', rev)
    s = set_detail_mark(repo, story.id, fact, None, rev + 1)
    assert fact not in s.location_detail_marks and s.revision == rev + 2
    with repo.db.connection() as db:
        payload = db.execute('SELECT payload FROM stories WHERE id=?', (story.id,)).fetchone()[0]
    assert 'location_detail_marks' not in json.loads(payload)


@pytest.mark.req('LOCATION-DETAILS')
def test_hidden_at_is_per_location_and_canonical(tmp_path):
    repo, story, _, kitchen, ids = prepared(tmp_path)
    fact, rev = ids['Маяк видно'], revision(repo, story)
    s = set_detail_mark(repo, story.id, fact, None, rev, location_id=kitchen, hidden=True)
    assert s.location_detail_marks[fact].hidden_at == [kitchen] and s.location_detail_marks[fact].mode == 'auto'
    other = lid(story, 'Дім', 'вітальня')
    write(repo, lambda db: store.ensure_locations(db, story.id, [('Дім', 'вітальня')]))
    write(repo, lambda db: store.merge_location(db, story.id, kitchen, other))
    rev = revision(repo, story)
    s = set_detail_mark(repo, story.id, fact, None, rev, location_id=other, hidden=False)
    assert fact not in s.location_detail_marks


@pytest.mark.req('LOCATION-DETAILS')
def test_refusals_are_400_without_changes(tmp_path):
    repo, story, _, kitchen, ids = prepared(tmp_path)
    rev = revision(repo, story)
    cases = [('nope', DETAIL_UNKNOWN), (ids['Без місця'], DETAIL_NO_PLACE),
             (ids['Настав вечір'], DETAIL_TIMELINE), (ids['Юлія в синьому'], DETAIL_CORE)]
    for cid, message in cases:
        with pytest.raises(ValueError, match=message):
            set_detail_mark(repo, story.id, cid, 'shown', rev)
    other = lid(story, 'Ліс')
    with pytest.raises(ValueError, match=DETAIL_OTHER_PLACE):
        set_detail_mark(repo, story.id, ids['Маяк видно'], None, rev, location_id=other, hidden=True)
    assert revision(repo, story) == rev and not repo.get_story(story.id).location_detail_marks


@pytest.mark.req('LOCATION-DETAILS')
def test_stale_revision_is_a_conflict(tmp_path):
    repo, story, _, _, ids = prepared(tmp_path)
    with pytest.raises(RevisionConflict):
        set_detail_mark(repo, story.id, ids['Маяк видно'], 'shown', revision(repo, story) - 1)


@pytest.mark.req('LOCATION-DETAILS')
def test_mark_of_a_vanished_record_is_inert_and_can_be_removed(tmp_path):
    repo, story, first, _, ids = prepared(tmp_path)
    fact = ids['Маяк видно']
    set_detail_mark(repo, story.id, fact, 'shown', revision(repo, story))
    repo.set_scene_trashed(story.id, first.id, repo.get_scene(first.id).revision, False)
    assert repo.get_story(story.id).location_detail_marks[fact].mode == 'shown'
    with pytest.raises(ValueError, match=DETAIL_UNKNOWN):
        set_detail_mark(repo, story.id, fact, 'hidden', revision(repo, story))
    s = set_detail_mark(repo, story.id, fact, 'auto', revision(repo, story))
    assert fact not in s.location_detail_marks


@pytest.mark.req('LOCATION-DETAILS')
def test_move_to_description_appends_and_hides_in_one_transaction(tmp_path):
    repo, story, _, kitchen, ids = prepared(tmp_path)
    state, rev = ids['Один монітор'], revision(repo, story)
    out = move_detail_to_description(repo, story.id, kitchen, state, None, rev)
    card = next(c for c in out['locations'] if c['id'] == kitchen)
    assert card['description'] == 'Тісна.\nОдин монітор'
    assert repo.get_story(story.id).location_detail_marks[state].hidden_at == [kitchen]
    assert out['story_revision'] == rev + 1 and 'dependent_scene_ids' in out
    out = move_detail_to_description(repo, story.id, kitchen, ids['Маяк видно'], 'Власний текст', rev + 1)
    assert next(c for c in out['locations'] if c['id'] == kitchen)['description'] == 'Тісна.\nОдин монітор\nВласний текст'


@pytest.mark.req('LOCATION-DETAILS')
def test_move_over_the_description_limit_changes_nothing(tmp_path):
    repo, story, _, kitchen, ids = prepared(tmp_path)
    write(repo, lambda db: legacy_description(db, story.id, kitchen, 'х' * 1995))
    rev, before = revision(repo, story), repo.get_story(story.id)
    with pytest.raises(ValueError):
        move_detail_to_description(repo, story.id, kitchen, ids['Один монітор'], 'ДесятьЗнаків', rev)
    assert revision(repo, story) == rev and not repo.get_story(story.id).location_detail_marks
    with repo.db.connection() as db:
        assert store.load_locations(db, story.id)[kitchen].description == 'х' * 1995
    assert before.location_detail_marks == {}


@pytest.mark.req('LOCATION-DETAILS')
def test_marks_change_no_journal_text_or_claim_id(tmp_path):
    repo, story, first, kitchen, ids = prepared(tmp_path)
    head = head_digest(repo, first.id)
    set_detail_mark(repo, story.id, ids['Маяк видно'], 'shown', revision(repo, story))
    move_detail_to_description(repo, story.id, kitchen, ids['Один монітор'], None, revision(repo, story))
    assert head_digest(repo, first.id) == head
    ref = repo.get_version(head[0])
    blob = repo.context_view(story.id).read_blob(ref.relative_path, ref.sha256)
    assert hashlib.sha256(blob).hexdigest() == head[1]
    claims = {e.claim_id for e in MemoryJournal.model_validate_json(blob.decode('utf-8')).events}
    assert claims == set(ids.values())


@pytest.mark.req('LOCATION-DETAILS')
def test_hiding_where_already_hidden_is_a_no_op(tmp_path):
    repo, story, _, kitchen, ids = prepared(tmp_path)
    fact = ids['Маяк видно']
    from storygen.domain import LocationDetailMark
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        current = repo._active_story(db, story.id)
        marks = {fact: LocationDetailMark(hidden_at=[kitchen, 'gone'])}
        repo._save_story(db, current.model_copy(update={'location_detail_marks': marks, 'revision': current.revision + 1}))
    s = repo.get_story(story.id)
    hidden_at = list(s.location_detail_marks[fact].hidden_at)
    again = set_detail_mark(repo, story.id, fact, None, s.revision, location_id=kitchen, hidden=True)
    assert again.revision == s.revision and revision(repo, story) == s.revision
    assert repo.get_story(story.id).location_detail_marks[fact].hidden_at == hidden_at   # no reorder


@pytest.mark.req('LOCATION-DETAILS')
def test_hidden_at_over_500_is_refused_with_the_mark_message(tmp_path):
    from storygen.domain import LocationDetailMark
    from storygen.storage.location_details import BAD_MARK
    repo, story, _, kitchen, ids = prepared(tmp_path)
    fact = ids['Маяк видно']
    full = LocationDetailMark(hidden_at=[f'x{n}' for n in range(500)])
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        current = repo._active_story(db, story.id)
        repo._save_story(db, current.model_copy(update={'location_detail_marks': {fact: full}, 'revision': current.revision + 1}))
    rev = revision(repo, story)
    with pytest.raises(ValueError, match=BAD_MARK):
        set_detail_mark(repo, story.id, fact, None, rev, location_id=kitchen, hidden=True)
    with pytest.raises(ValueError, match=BAD_MARK):
        move_detail_to_description(repo, story.id, kitchen, fact, None, rev)
    assert revision(repo, story) == rev and len(repo.get_story(story.id).location_detail_marks[fact].hidden_at) == 500
    with repo.db.connection() as db:
        assert store.load_locations(db, story.id)[kitchen].description == 'Тісна.'   # the move rolled back as a whole
