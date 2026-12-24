"""SERIES-S13, SERIES-S14: the start snapshot copies the places of its source books and links the inherited memory to
them (neutral examples)."""
import pytest

from storygen.location_entries import LocationEntry
from storygen.locations import location_id
from storygen.locations_import import merge_items
from storygen.storage.locations import StoryLocation


def place_card(story_id, key, entries=(), **fields):
    return StoryLocation(id=location_id(story_id, key), story_id=story_id, path=key, key=key, created_at='2026-01-01',
                         entries=[LocationEntry(id=f'le_{key}_{n}', aspect=aspect, text=text, origin='author',
                                                availability='from_scene' if scene else 'timeless',
                                                available_from_scene_id=scene)
                                  for n, (aspect, text, scene) in enumerate(entries)], **fields)


def offer(entries, text='білі'):
    """The walls `text` offered to a card with `entries` under the snapshot rules; scene s2 is active, `gone` is not."""
    card = place_card('b', 'дім', entries)
    merge = merge_items({card.id: card}, [(card.id, 'дім', [('walls', text, text)])], positions={'s1': 0, 's2': 1})
    return ([e.text for e in merge.entries.get(card.id, [])], [(c.entry_id, c.text, c.quote, c.origin)
            for c in merge.conflicts.get(card.id, [])], merge.skipped_repeats)


@pytest.mark.parametrize('entries,expected', [
    ([], (['білі'], [], 0)),
    ([('walls', 'Білі.', None)], ([], [], 1)),
    # The source's setting holds from the start of the book, so only the book's earliest walls are compared with it.
    ([('walls', 'чорні', None), ('walls', 'білі', 's2')], ([], [('le_дім_0', 'білі', 'білі', 'imported')], 0)),
    ([('walls', 'білі', None), ('walls', 'чорні', 's2')], ([], [], 1)),
    ([('walls', 'чорні', 's2')], ([], [('le_дім_0', 'білі', 'білі', 'imported')], 0)),
    ([('walls', 'чорні', 'gone')], (['білі'], [], 0)),
])
def test_offered_walls_are_compared_with_the_earliest_walls_of_the_book(entries, expected):
    assert offer(entries) == expected


def test_a_full_card_drops_the_offered_entry_under_the_snapshot_rules():
    card = place_card('b', 'дім', [('furniture', f'стіл {n}', None) for n in range(200)])
    merge = merge_items({card.id: card}, [(card.id, 'дім', [('furniture', 'стіл 7', 'стіл 7'), ('furniture', 'шафа', 'шафа')])],
                        positions={})
    assert (merge.entries, merge.conflicts, merge.skipped_repeats) == ({}, {}, 1)
    assert merge.dropped == [(card.id, 'furniture', 'шафа')]
