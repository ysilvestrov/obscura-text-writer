"""STORY-TIME-S01: calendar dates of the «Початок:» line (ISO, without an hour, without a comma) and the unread line (#649)."""
import pytest

from storygen.generation.context import build_context
from storygen.memory.story_time import Moment, day_change, flashback_marked, scene_moment, scene_start, unrecognized_start
from storygen.storage.snapshots import compare_snapshot
from tests.generation import test_memory_v4_pipeline as pipeline
from tests.memory.test_core_review import role
from tests.memory.test_foreign_flashbacks import two_arcs
from tests.memory.test_story_time import sc
from tests.series.test_series_calendar import follow, saga
from tests.series.test_series_memory import write_brief

DAY = (2025, 11, 14)


@pytest.mark.req('STORY-TIME')
@pytest.mark.parametrize('text,minutes,time', [
    ('2025-11-14', None, None), ('14.11.2025', None, None), ('14.11.25', None, None),
    ('2025-11-14, 16:00', 960, '16:00'), ('2025-11-14 16:00', 960, '16:00'), ('2025-11-14T16:00', 960, '16:00'),
    ('2025-11-14,16:00', 960, '16:00'), ('14.11.2025 16:00', 960, '16:00'), ('2025-11-14 8:05', 485, '08:05'),
    ('2025-11-14, 00:00', 0, '00:00'), ('2025-11-14, 23:59', 1439, '23:59'), ('2025-11-14, 16:00, вечір', 960, '16:00'),
    ('2025-11-14 (спогад)', None, None),
])
def test_calendar_dates_are_read(text, minutes, time):
    assert scene_moment(f'Початок: {text}') == Moment('date', DAY, minutes, False)
    assert scene_start(f'**Start:** {text}') == ('date:14.11.2025', time)


@pytest.mark.req('STORY-TIME')
def test_every_form_of_one_moment_is_the_legacy_one():
    legacy = 'Початок: 14.11.2025, 16:00'
    for line in ('Початок: 2025-11-14, 16:00', 'Початок: 2025-11-14T16:00', 'Початок: 14.11.2025 16:00'):
        assert scene_moment(line) == scene_moment(legacy)
        assert scene_start(line) == scene_start(legacy) == ('date:14.11.2025', '16:00')


@pytest.mark.req('STORY-TIME')
@pytest.mark.parametrize('text', [
    '2025-02-30', '31.02.2025', '0000-01-01', '2025-13-01', '2025-1-4', '2025-11-14, 24:00', '2025-11-14, 16:60',
    '2025-11-14, 17;30', '2025-11-14 вечір', '14.11.2025 16:000', '14.11.2025T16:00', '14.11.2025,', 'тиждень 2',
])
def test_what_is_not_a_date_stays_unread_and_is_shown(text):
    assert scene_moment(f'Початок: {text}') is None
    assert unrecognized_start(f'Початок: {text}') == text


@pytest.mark.req('STORY-TIME')
def test_legacy_dates_keep_their_prefix_match():
    assert scene_start('Початок: 14.11.2025, 25:99') == ('date:14.11.2025', '25:99')
    assert scene_start('Початок: 14.11.2025, 16:000') == ('date:14.11.2025', '16:00')


@pytest.mark.req('STORY-TIME')
def test_the_day_changes_between_the_forms_of_a_date():
    before = sc('a', 0, ['h'], 'Початок: 14.11.2025, 22:00')
    assert day_change([before], sc('b', 1, ['h'], 'Початок: 2025-11-14'), 'h') is False
    assert day_change([before], sc('b', 1, ['h'], 'Початок: 2025-11-15 08:00'), 'h') is True


@pytest.mark.req('STORY-TIME')
@pytest.mark.parametrize('beats,shown', [
    ('Початок: день 2, 17;30\nДії: далі.', 'день 2, 17;30'), ('**Start:** day 2, evening (flashback)', 'day 2, evening'),
    ('Початок:\nПочаток: ранок', 'ранок'), ('Початок: ' + 'р' * 80, 'р' * 80), ('Початок: ' + 'р' * 81, 'р' * 80 + '…'),
    ('Початок:', None), ('Початок: (спогад)', None), ('Початок: невідомо', None), ('Дії: далі.', None), ('', None),
    ('Початок: ранок\nПочаток: день 2', None),
])
def test_the_first_unread_value(beats, shown):
    assert unrecognized_start(beats) == shown


@pytest.mark.req('STORY-TIME')
def test_a_flashback_mark_counts_in_an_unread_line():
    assert flashback_marked('Початок: ранок (спогад)') is True
    assert unrecognized_start('Початок: ранок (спогад)') == 'ранок'


# A line that starts to be read changes the requests made before it: their snapshots hold the value of no mark.

def values(snapshot, field):
    return [item.expected for item in snapshot.selectors if item.field == field]


def with_value(snapshot, field, value):
    """The snapshot the same request had while the line was not read."""
    others = [item for item in snapshot.selectors if item.field != field]
    own = [item for item in snapshot.selectors if item.field == field]
    return snapshot.model_copy(update={'selectors': others + [item.model_copy(update={'expected': value}) for item in own]})


def changed(repo, story_id, snapshot):
    return [item.selector.field for item in compare_snapshot(repo.context_view(story_id), snapshot)]


@pytest.mark.req('STORY-TIME')
def test_a_memory_request_changes_only_by_the_day_read_now(tmp_path):
    repo, story, scene = pipeline.two_scenes(tmp_path, 'Анна йде.', 'Початок: 2025-11-14')
    snapshot = build_context(repo, scene.id, 'memory', pipeline.role()).dependency_snapshot
    assert [item.expected for item in snapshot.selectors if (item.field, item.owner_id) == ('memory_day_key', scene.id)] == ['date:14.11.2025']
    assert changed(repo, scene.story_id, snapshot) == []
    assert changed(repo, scene.story_id, with_value(snapshot, 'memory_day_key', None)) == ['memory_day_key']


@pytest.mark.req('STORY-TIME')
def test_the_memory_head_written_before_the_line_was_read_stays_fresh(tmp_path):
    repo, story, scenes = two_arcs(tmp_path, flashback='Анна вдома.', present='Початок: ранок')
    scene = repo.get_scene(scenes[1].id)
    memory = repo.get_version(scene.heads['memory'])
    assert values(memory.dependency_snapshot, 'memory_day_key') == [None]
    repo.update_scene_plan(scene.id, 'Початок: 2025-11-14', scene.revision)
    assert changed(repo, story.id, memory.dependency_snapshot) == ['memory_day_key']
    assert repo.get_version(memory.id).stale is False


@pytest.mark.req('STORY-TIME')
def test_a_draft_request_changes_when_the_series_calendar_reads_the_date(tmp_path):
    repo, _, (_, _, third), scenes = saga(tmp_path, third=('2025-11-04', '2025-11-14'))
    follow(repo, scenes[0])
    write_brief(repo, repo.get_scene(scenes[1].id))
    snapshot = build_context(repo, scenes[1].id, 'draft', role()).dependency_snapshot
    assert values(snapshot, 'series_moment') == [10]
    assert changed(repo, third.id, with_value(snapshot, 'series_moment', None)) == ['series_moment']


@pytest.mark.req('STORY-TIME')
def test_a_brief_request_changes_when_a_foreign_flashback_becomes_comparable(tmp_path):
    repo, story, scenes = two_arcs(tmp_path, flashback='Початок: 2020-05-01 (спогад)', present='Початок: 2025-11-14')
    snapshot = build_context(repo, scenes[1].id, 'brief', role()).dependency_snapshot
    assert values(snapshot, 'flashback_facts') == [[f"{scenes[0].id}|{scenes[0].heads['memory']}|1.5.2020"]]
    assert changed(repo, story.id, with_value(snapshot, 'flashback_facts', [])) == ['flashback_facts']
