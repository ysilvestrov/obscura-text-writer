"""SERIES-S20, S22: what the start snapshot of a book tells about its heroes — whom they met in the earlier books (for
the acquaintance block of the requests) and what happened to them since (for the characters page). Reads a view only."""
from dataclasses import replace

from .models import load_characters


def _snapshot(view, story) -> dict:
    from ..memory.series_start import start_data
    return start_data(view, story.series_start_version_id).source if story.series_start_version_id else {}


def earlier_meetings(view, story, scenes, scene, hero, known: dict) -> dict[str, str]:
    """{card id: when the hero met it, in the language of the story} for the meetings in earlier books. `known`: the
    entries «Знайомий з» that name the card (`known_entries`); one inherited from book N tells of a time before it.
    The earliest event of a pair wins. Meetings of a book later than this one are its hero's future: left out."""
    if not story.series_start_version_id:  # a book out of the series keeps its layers, not the calendar or the meetings
        return {}
    from ..generation.context_labels import label
    from ..memory.series_calendar import distance_text, elapsed_text, read_calendar, series_moment
    language, calendar = story.language, read_calendar(view, story, scenes, scene)
    dated = calendar is not None and series_moment(view, story, scenes, scene)[0]
    own = calendar.calendar['own'] if calendar else None
    books = calendar.calendar['books'] if calendar else {}
    found = {}

    def begins(book_id):
        return books.get(book_id, {}).get('start')

    def add(card_id, book_id, number, moment, text):
        start = begins(book_id)
        found.setdefault(card_id, []).append((None if start is None else start + moment, number, moment, text))
    for card_id, entries in known.items():
        for layer in (entry.inherited for entry in entries):
            if layer is None or layer.number is None or layer.later:
                continue
            elapsed = calendar.book_elapsed(layer.story_id) if dated else None
            add(card_id, layer.story_id, layer.number, -0.5,
                label('acquaintance_before_book_time', language, number=layer.number, distance=distance_text(elapsed, language))
                if elapsed else label('acquaintance_before_book', language, number=layer.number))
    for item in _snapshot(view, story).get('acquaintances') or []:
        if hero not in (item['a'], item['b']) or item['number'] is None:
            continue
        start = begins(item['story_id'])
        if own is not None and start is not None and start > own:
            continue
        elapsed = calendar.elapsed(item['story_id'], item['time']) if calendar else None
        if elapsed is not None and elapsed < 0:  # books that overlap: they meet after this scene
            continue
        add(item['b'] if item['a'] == hero else item['a'], item['story_id'], item['number'], item['time'] or 0,
            label('acquaintance_met_time', language, number=item['number'], time=elapsed_text(elapsed, language))
            if dated and elapsed is not None else label('acquaintance_met', language, number=item['number']))
    result = {}
    for card_id, rows in found.items():
        on_axis = all(row[0] is not None for row in rows)  # else the numbers of the books tell the order
        result[card_id] = min(rows, key=lambda row: (row[0] if on_axis else 0, *row[1:]))[3]
    return result


def met_value(view, story, scenes, scene) -> list[str] | None:
    """The dependency of a writing request on the earlier meetings of its cast: «id|text» of every one shown."""
    from ..book.protagonists import scene_hero
    from .acquaintance import known_entries
    if not story.series_start_version_id or not story.characters_version_id:
        return None
    cards = load_characters(view.read_text(story.characters_version_id))
    hero = scene_hero(story, cards, scenes, scene)
    if hero is None or hero not in scene.character_ids:
        return None
    met = earlier_meetings(view, story, scenes, scene, hero, known_entries(cards, scenes, scene.id, hero)[0])
    return [f'{id}|{met[id]}' for id in scene.character_ids if id in met] or None


def since_records(view, story) -> dict[str, list[dict]]:
    """{card id: [{text, mark: {language: mark}}]}: the records of the earlier books about each hero, the latest first,
    with the time from the start of this book. The future of a prequel is not in the journal of its snapshot."""
    from ..memory.journal import replay_memory
    from ..memory.series_calendar import read_calendar
    from ..memory.series_start import start_data
    if not story.series_start_version_id:
        return {}
    calendar = read_calendar(view, story, [], None)
    calendar = replace(calendar, offset=0) if calendar else None
    rows = []
    for index, event in enumerate(replay_memory(start_data(view, story.series_start_version_id).journal).values()):
        time = calendar.times.get(event.event_id) if calendar else None
        elapsed = calendar.elapsed(*time) if time else None
        rows.append((elapsed is None, elapsed or 0, -index, event))
    result = {}
    for *_, event in sorted(rows, key=lambda row: row[:3]):
        mark = {language: calendar.mark(event, language).strip() if calendar else '' for language in ('uk', 'en')}
        for id in dict.fromkeys([*event.character_ids, *event.participant_ids]):
            result.setdefault(id, []).append({'text': event.text, 'mark': mark})
    return result
