"""What the literary editor knows of the earlier books of a series (LITERARY-EDITOR, SERIES-S19): the records of the start
snapshot with the rules of reading them.

Taken from the snapshot, not from the memory of the scenes: that one may be out of date, and it repeats what the prose of
this book says, mistakes included."""
from typing import NamedTuple

from .context_labels import label

FUTURE_SHARE = 8  # the part of the request the future of a prequel may take, as in the writing requests


class SeriesBlock(NamedTuple):
    text: str
    future: str  # the future of a prequel alone, for a request whose memory already has the past; '' without one
    version_id: str


def _future(view, story, scene, limit: int, now=None) -> str:
    from ..memory.future import future_section
    section = future_section(view, story, scene, story.language, limit // FUTURE_SHARE, now)
    if section is None:
        return ''
    header, _, lines = section.partition('\n')
    return '\n'.join([header, label('literary_series_future', story.language), lines])


def _build(story, past: str, future: str, head: str) -> SeriesBlock | None:
    parts = [f"{label('literary_series', story.language)}\n{label(head, story.language)}", past] if past else []
    text = '\n\n'.join(filter(None, [*parts, future]))
    return SeriesBlock(text, future, story.series_start_version_id) if text else None


def series_block(view, story, scene, *, limit: int) -> SeriesBlock | None:
    """The block of a review of one scene; None without a snapshot, without records to show and for a flashback of short
    prose, which gets no memory in the writing requests either. An unreadable snapshot raises, as there."""
    from ..memory.series_start import start_data
    from ..memory.story_time import flashback_mode, is_flashback
    from .context import memory_projection
    if not story.series_start_version_id:
        return None
    scenes = view.list_scenes(story.id)
    if is_flashback(scene) and flashback_mode(story, scenes) == 'simple':
        return None
    found = memory_projection(view, story, scene, scenes, story.language, past=start_data(view, story.series_start_version_id).journal)[-1]
    past = '\n\n'.join(filter(None, [found.calendar, found.text])) if found.records else ''
    return _build(story, past, _future(view, story, scene, limit), 'literary_series_scene')


def book_block(view, story, read, *, limit: int) -> SeriesBlock | None:
    """The block of a reading of the whole book: `read` are its scenes with a text. The choices of the author are those before
    the last scene, the heroes and places those of every scene, and the time is counted from the start of the book."""
    from ..memory.series_calendar import first_scene, read_calendar
    from ..memory.series_start import start_data
    from ..memory.story_time import is_flashback
    from .context import memory_projection
    if not story.series_start_version_id:
        return None
    scenes = view.list_scenes(story.id)
    present, now = [scene for scene in read if not is_flashback(scene)], first_scene(scenes)
    if not present or now is None:
        return None
    last = max(present, key=lambda scene: scene.position)
    union = lambda name: list(dict.fromkeys(id for scene in read for id in getattr(scene, name)))
    whole = last.model_copy(update={name: union(name) for name in ('character_ids', 'location_ids')})
    journal = start_data(view, story.series_start_version_id).journal
    found = memory_projection(view, story, whole, scenes, story.language, past=journal, now=now)[-1]
    calendar = read_calendar(view, story, scenes, now)
    past = '\n\n'.join(filter(None, [calendar and calendar.block(story.language, whole_book=True), found.text])) if found.records else ''
    return _build(story, past, _future(view, story, whole, limit, now), 'literary_series_book')
