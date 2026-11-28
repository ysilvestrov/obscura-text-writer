"""LOCATION-DETAILS-S02: the scene/location_details selector stales non-current versions when the shown details change."""
import json

import pytest

from storygen.dependency_models import DependencySelector
from storygen.generation.context import build_context
from storygen.generation.dependencies import _manual_snapshot
from storygen.storage.location_details import location_details_value, set_detail_mark
from storygen.storage.snapshots import resolve_freshness
from tests.generation.test_location_context import role, saved, setup, stale_fields, with_brief
from tests.generation.test_location_details_context import prepared, revision, with_stages
from tests.link_helpers import approve_links


def expected_value(kitchen, *texts):
    return json.dumps([kitchen, *texts], ensure_ascii=False, separators=(',', ':'))


def selectors(bundle):
    return {s.field: s for s in bundle.dependency_snapshot.selectors}


@pytest.mark.req('LOCATION-DETAILS')
def test_selector_equals_what_the_request_showed(tmp_path):
    repo, story, second, journal, ids, kitchen = prepared(tmp_path)
    bundle = build_context(repo, second.id, 'brief', role())
    sel = selectors(bundle)['location_details']
    assert sel.expected == {ids['Один монітор']: expected_value(kitchen, 'Один монітор')}
    assert DependencySelector.model_validate(sel.model_dump(mode='json')) == sel
    assert location_details_value(repo.context_view(story.id), second.id) == sel.expected


@pytest.mark.req('LOCATION-DETAILS')
def test_first_scene_and_unreadable_memory_give_empty_details(tmp_path):
    repo, story, first, second = setup(tmp_path)
    assert selectors(build_context(repo, first.id, 'brief', role()))['location_details'].expected == {}
    repo, story, second, *_ = prepared(tmp_path / 'broken')
    ref = next(v for v in repo.context_view(story.id).versions.values() if v.kind == 'memory')
    repo.files.resolve(ref.relative_path).write_text('{не json', encoding='utf-8')
    assert location_details_value(repo.context_view(story.id), second.id) == {}


@pytest.mark.req('LOCATION-DETAILS')
def test_scene_without_locations_has_no_details_selector(tmp_path):   # І1
    repo, story, scene, _ = setup(tmp_path, beats='Хто бере участь: Юлія\nЮлія чекає.', other='Юлія чекає.')
    assert 'location_details' not in selectors(build_context(repo, scene.id, 'brief', role()))


@pytest.mark.req('LOCATION-DETAILS')
def test_mark_change_stales_a_non_current_brief_but_not_the_current_head(tmp_path):   # VALID-LINKS
    repo, story, second, journal, ids, kitchen = prepared(tmp_path)
    old = saved(repo, story, second, 'brief', build_context(repo, second.id, 'brief', role()))
    head = with_brief(repo, story, second).heads['brief']
    assert head != old.id
    assert 'location_details' not in stale_fields(repo, story, old)
    set_detail_mark(repo, story.id, ids['Один монітор'], 'hidden', revision(repo, story))
    assert 'location_details' in stale_fields(repo, story, old)
    assert resolve_freshness(repo.context_view(story.id), head).stale is False


@pytest.mark.req('LOCATION-DETAILS')
def test_current_draft_follows_location_context(tmp_path):   # Р15
    repo, story, second, journal, ids, kitchen = prepared(tmp_path)
    scene = with_stages(repo, story, second)
    draft = saved(repo, story, scene, 'draft', build_context(repo, scene.id, 'draft', role()))
    repo.set_head(scene.id, 'draft', draft.id, repo.get_scene(scene.id).revision)
    approve_links(repo, story.id)
    assert 'location_details' not in stale_fields(repo, story, draft)
    set_detail_mark(repo, story.id, ids['Один монітор'], 'hidden', revision(repo, story))
    assert 'location_details' in stale_fields(repo, story, draft)


@pytest.mark.req('LOCATION-DETAILS')
def test_old_snapshot_without_the_selector_is_not_compared(tmp_path):
    repo, story, second, journal, ids, kitchen = prepared(tmp_path)
    bundle = build_context(repo, second.id, 'brief', role())
    bundle.dependency_snapshot.selectors = [s for s in bundle.dependency_snapshot.selectors if s.field != 'location_details']
    old = saved(repo, story, second, 'brief', bundle)
    with_brief(repo, story, second)
    set_detail_mark(repo, story.id, ids['Один монітор'], 'hidden', revision(repo, story))
    assert 'location_details' not in stale_fields(repo, story, old)


@pytest.mark.req('LOCATION-DETAILS')
def test_mcp_fingerprint_changes_once_for_a_scene_with_locations_and_follows_details(tmp_path):   # Р1
    from storygen.application.writing_context import writing_context
    repo, story, first, _ = setup(tmp_path / 'none')
    snapshot = _manual_snapshot(repo, repo.get_scene(first.id), 'draft', day_selectors=True)
    assert next(s for s in snapshot.selectors if s.field == 'location_details').expected == {}
    repo, story, second, journal, ids, kitchen = prepared(tmp_path)
    snapshot = _manual_snapshot(repo, repo.get_scene(second.id), 'draft', day_selectors=True)
    assert next(s for s in snapshot.selectors if s.field == 'location_details').expected == {
        ids['Один монітор']: expected_value(kitchen, 'Один монітор')}
    before = writing_context(repo, second.id)['context_fingerprint']
    set_detail_mark(repo, story.id, ids['Один монітор'], 'hidden', revision(repo, story))
    assert writing_context(repo, second.id)['context_fingerprint'] != before


@pytest.mark.req('LOCATION-DETAILS')
def test_hidden_mark_gives_empty_value_and_the_selector_stays_in_the_snapshot(tmp_path):   # Р1
    repo, story, second, journal, ids, kitchen = prepared(tmp_path)
    set_detail_mark(repo, story.id, ids['Один монітор'], 'hidden', revision(repo, story))
    assert location_details_value(repo.context_view(story.id), second.id) == {}
    snapshot = _manual_snapshot(repo, repo.get_scene(second.id), 'draft', day_selectors=True)
    assert next(s for s in snapshot.selectors if s.field == 'location_details').expected == {}
    assert selectors(build_context(repo, second.id, 'brief', role()))['location_details'].expected == {}
