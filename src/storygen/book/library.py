"""SERIES-LIBRARY: the library list as groups: the books of each series, then the books of no series."""
from dataclasses import dataclass

from ..domain import Story
from ..series_models import Series


@dataclass(frozen=True)
class LibraryEntry:
    """A series with its active books (bible first, then by number), or the books of no series (`series` is None)."""
    series: Series | None
    books: list[Story]


def library_entries(stories: list[Story], series: list[Series]) -> list[LibraryEntry]:
    """`stories` are the active stories newest first; a series is as new as its newest active book. The books of no
    series (or of an unknown one) are the last entry, newest first."""
    by_id = {item.id: item for item in series}
    groups: dict[str, LibraryEntry] = {}
    alone: list[Story] = []
    for story in stories:
        item = by_id.get(story.series_id) if story.series_id else None
        if item is None:
            alone.append(story)
        else:
            groups.setdefault(item.id, LibraryEntry(series=item, books=[])).books.append(story)
    for entry in groups.values():
        entry.books.sort(key=lambda book: (not book.series_bible, book.series_number or 0))
    return [*groups.values(), *([LibraryEntry(series=None, books=alone)] if alone else [])]
