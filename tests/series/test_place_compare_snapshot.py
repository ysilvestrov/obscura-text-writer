"""LOCATION-ENTRIES-S16: the marks of compared pairs stay in their book."""
import pytest

from storygen.storage import locations as places
from tests.series.test_location_contradictions_snapshot import table
from tests.series.test_series_locations import cards_of, entries, first_book, next_book, write


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_marks_of_compared_pairs_do_not_pass_to_the_next_book(tmp_path):
    repo, item, first, _ = first_book(tmp_path)

    def action(db):
        id = places.ensure_locations(db, first.id, [('Дім',)])[0]
        row = table('a', 'круглий стіл', 'imported').model_copy(update={'compared': ['f' * 64]})
        places._write(db, places.load_locations(db, first.id)[id].model_copy(update={'entries': [row]}))
    write(repo, action)
    second = next_book(repo, item)
    assert entries(repo, second, 'Дім') == [('furniture', 'круглий стіл')]
    assert [e.compared for c in cards_of(repo, second).values() for e in c.entries] == [[]]
