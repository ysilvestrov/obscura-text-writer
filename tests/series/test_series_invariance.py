"""SERIES-S05: a book outside a series is unchanged — no series selector, no new input, old snapshots stay fresh;
a series without prequels keeps the 4a snapshot and selectors (SERIES-S10)."""
from storygen.generation.context import build_context
from storygen.storage.snapshots import compare_snapshot
from tests.memory.merge_helpers import arc_book
from tests.memory.test_core_review import role, two_scenes
from tests.series.test_series_memory import write_brief, write_scene_memory


def assert_no_series_input(repo, story_id, scene, stages=('brief', 'memory')):
    for stage in stages:
        context = build_context(repo, scene.id, stage, role())
        assert not any(repo.get_version(id).kind == 'series_start' for id in context.input_refs)


def test_book_outside_series_is_unchanged(tmp_path):
    repo, story, s1, s2, journal, _ = two_scenes(tmp_path / 'chain')
    assert_no_series_input(repo, story.id, s2)
    brief, memory = write_brief(repo, s2), write_scene_memory(repo, s2)
    arcs, book, scenes = arc_book(tmp_path / 'arcs', 'A B A', [['A', 'B']])
    arc_brief = write_brief(arcs, scenes[1])
    for owner, id in ((repo, brief), (repo, memory), (arcs, arc_brief)):
        ref = owner.get_version(id)
        assert not any(s.field == 'series_start' for s in ref.dependency_snapshot.selectors)
        assert compare_snapshot(owner.context_view(ref.story_id), ref.dependency_snapshot) == []
        assert not ref.stale


def test_sequential_series_is_unchanged(tmp_path):
    import json
    from storygen.memory.series_start import read_series_start
    from tests.series.test_series_memory import second_book
    repo, item, second, scene, cloth = second_book(tmp_path)
    raw = json.loads(repo.read_text(second.series_start_version_id))
    data = read_series_start(json.dumps(raw), second.series_start_version_id)
    assert len(data.source['sources']) == 1 and data.source['resolved'] == []
    assert not {'decisions', 'future', 'start_memory', 'origins'} & set(raw)
    assert data.decisions is None and data.future == []
    fields = {s.field for s in repo.get_version(write_brief(repo, scene)).dependency_snapshot.selectors}
    assert 'series_start' in fields and 'series_future' not in fields


def test_an_old_snapshot_gives_the_selectors_and_the_request_of_the_book_without_places(tmp_path):
    """SERIES-S14: a snapshot without `places` adds nothing: the neighbourhood holds the book's own places only."""
    from storygen.locations import location_id
    from tests.series.test_series_locations import add, as_before, at, first_book, happened, next_book
    repo, item, first, _ = first_book(tmp_path)
    add(repo, first, 'Дім')
    happened(repo, first, 'Дім')
    second = next_book(repo, item)
    as_before(repo, second)
    scene = at(repo, second, 'Дім')
    view = repo.context_view(second.id)
    assert view.location_aliases == {}
    own = location_id(second.id, 'дім')
    context = build_context(repo, scene.id, 'memory', role())
    near = [s.expected for s in context.dependency_snapshot.selectors if s.field == 'location_neighbourhood']
    assert near == [[own]]
    assert location_id(first.id, 'дім') not in context.user_text


def test_a_book_outside_a_series_has_no_place_links(tmp_path):
    repo, story, s1, s2, journal, _ = two_scenes(tmp_path)
    assert repo.context_view(story.id).location_aliases == {}


def test_a_book_without_chosen_sources_keeps_its_story_and_snapshot(tmp_path):
    """SERIES-S15: no choice leaves no trace in the story or the snapshot, and the snapshot stays fresh."""
    import json
    from storygen.book.series import series_status
    from tests.series.test_series_memory import second_book
    repo, item, second, scene, cloth = second_book(tmp_path)
    assert 'series_sources' not in json.loads(second.model_dump_json())
    assert 'chosen' not in json.loads(repo.read_text(second.series_start_version_id))
    status = series_status(repo, second)
    assert (status.state, status.sources_differ) == ('fresh', False)
