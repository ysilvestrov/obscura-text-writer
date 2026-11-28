"""LOCATION-DETAILS-S02: the details of `scene_place_details` are exactly records `memory_projection` makes available (І3, Р16)."""
import pytest

from storygen.generation import context as context_module
from storygen.generation.context import memory_projection
from storygen.memory.journal import _add_event
from storygen.memory.projection import memory_items
from storygen.storage.location_details import scene_place_details, set_detail_mark
from tests.generation.test_location_details_context import prepared, revision


def absent_state(prose_id, kitchen):
    return [_add_event('character_states', 'Олег чекає біля плити', prose_id, 'Юлія чекала у кухні.', 5, ['o'], location_ids=[kitchen])]


def mark(repo, story, claim_id, mode):
    set_detail_mark(repo, story.id, claim_id, mode, revision(repo, story))


def forwarding_off(repo, first, claim_id):
    with repo.db.connection() as db:
        scene = repo._active_scene(db, first.id)
        scene.memory_forwarding = {claim_id: False}
        repo._save_scene(db, scene)
    repo.db.bump_generation()


def both_paths(repo, story, scene, journal, monkeypatch):
    """(details of the request path, claim_ids of memory_items with the arguments memory_projection hands to project_memory,
    memory text without / with the details leaving it)."""
    view = repo.context_view(story.id)
    story, scene, scenes = view.get_story(story.id), view.get_scene(scene.id), view.list_scenes(story.id)
    seen = []
    real = context_module.project_memory
    monkeypatch.setattr(context_module, 'project_memory', lambda *a, **kw: seen.append((a, kw)) or real(*a, **kw))
    plain = memory_projection(view, story, scene, scenes, 'uk', past=journal, place_details=False)[-1]
    with_details = memory_projection(view, story, scene, scenes, 'uk', past=journal, place_details=True)[-1]
    args, kwargs = seen[0]
    items, _ = memory_items(*args[:3], **{k: v for k, v in kwargs.items() if k != 'exclude_claim_ids'})
    details = scene_place_details(view, story, scene, scenes, journal, 'uk')
    return details, {i.claim_id for i in items}, plain.text, with_details.text


def check(details, available, plain_text, details_text, ids, shown, absent):
    texts = {text for text, cid in ids.items() if cid in details.claim_ids}
    assert texts == set(shown)
    assert details.claim_ids <= available                       # parity of the arguments of memory_items
    for text in shown:
        assert text in plain_text and text not in details_text   # І3: leaves the memory section
    for text in absent:
        assert ids[text] not in details.claim_ids


@pytest.mark.req('LOCATION-DETAILS')
def test_parity_plain_state_and_shown_fact(tmp_path, monkeypatch):
    repo, story, second, journal, ids, _ = prepared(tmp_path)
    mark(repo, story, ids['Маяк видно'], 'shown')
    check(*both_paths(repo, story, second, journal, monkeypatch), ids, ['Один монітор', 'Маяк видно'], ['Юлія в синьому'])


@pytest.mark.req('LOCATION-DETAILS')
def test_parity_record_with_forwarding_off_is_no_detail(tmp_path, monkeypatch):
    repo, story, second, journal, ids, _ = prepared(tmp_path)
    first = repo.list_scenes(story.id)[0]
    forwarding_off(repo, first, ids['Один монітор'])
    details, available, plain, with_details = both_paths(repo, story, second, journal, monkeypatch)
    assert ids['Один монітор'] not in available and 'Один монітор' not in plain
    check(details, available, plain, with_details, ids, [], ['Один монітор'])


@pytest.mark.req('LOCATION-DETAILS')
def test_parity_state_of_an_absent_character_stays_only_with_a_shown_mark(tmp_path, monkeypatch):
    repo, story, second, journal, ids, _ = prepared(tmp_path, extra=absent_state)
    check(*both_paths(repo, story, second, journal, monkeypatch), ids, ['Один монітор'], ['Олег чекає біля плити'])
    mark(repo, story, ids['Олег чекає біля плити'], 'shown')
    check(*both_paths(repo, story, second, journal, monkeypatch), ids, ['Один монітор', 'Олег чекає біля плити'], [])


@pytest.mark.req('LOCATION-DETAILS')
def test_parity_full_flashback_uses_the_present_only_journal(tmp_path, monkeypatch):   # Р16
    monkeypatch.setattr('storygen.memory.story_time.flashback_mode', lambda story, scenes: 'full')
    repo, story, second, journal, ids, _ = prepared(tmp_path)
    mark(repo, story, ids['Маяк видно'], 'shown')
    repo.update_scene_metadata(second.id, {'flashback': True}, repo.get_scene(second.id).revision)
    # states are gone from a full flashback (present_only_journal), a shown fact stays and leaves the memory section
    check(*both_paths(repo, story, second, journal, monkeypatch), ids, ['Маяк видно'], ['Один монітор'])
