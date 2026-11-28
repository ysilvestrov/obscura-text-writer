"""Planted inconsistencies ("patches") of the continuity research stand.

A patch is addressed by book + verbatim fragment, never by scene number: the scene is located after the patch is
applied and the book is re-split. Matching runs on normalized text, the replacement on the original text.
"""
import json
from dataclasses import dataclass
from pathlib import Path

from .corpus import Scene

TYPES = ('knowledge', 'state', 'traits', 'chronology', 'place_object', 'world_rule')
SCOPES = ('within', 'between')

_CHAR_MAP = {
    **dict.fromkeys('\u201c\u201d\u201e\u00ab\u00bb', '"'),
    **dict.fromkeys('\u2018\u2019', "'"),
    **dict.fromkeys('\u2014\u2013', '-'),
}


@dataclass(frozen=True)
class Patch:
    id: str
    book: str
    before: str
    after: str
    type: str
    scope: str  # 'within' | 'between'
    fact_book: str
    fact_quote: str
    note: str


def _normalize_map(text: str) -> tuple[str, list[int]]:
    """Normalized text and, per normalized char, the [start, end) span it covers in the original."""
    out: list[str] = []
    spans: list[tuple[int, int]] = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch.isspace():
            j = i
            while j < len(text) and text[j].isspace():
                j += 1
            out.append(' ')
            spans.append((i, j))
            i = j
        else:
            out.append(_CHAR_MAP.get(ch, ch))
            spans.append((i, i + 1))
            i += 1
    return ''.join(out), spans


def normalize(text: str) -> str:
    return _normalize_map(text)[0]


def _find_all(haystack: str, needle: str) -> list[int]:
    if not needle:
        return []
    found, start = [], 0
    while (pos := haystack.find(needle, start)) != -1:
        found.append(pos)
        start = pos + 1
    return found


def load_patches(path: Path) -> list[Patch]:
    patches = []
    for number, line in enumerate(Path(path).read_text(encoding='utf-8').splitlines(), start=1):
        if not line.strip():
            continue
        row = json.loads(line)
        row.setdefault('note', '')
        patch = Patch(**row)
        if patch.type not in TYPES:
            raise ValueError(f'line {number}: unknown type {patch.type!r} of patch {patch.id}')
        if patch.scope not in SCOPES:
            raise ValueError(f'line {number}: unknown scope {patch.scope!r} of patch {patch.id}')
        patches.append(patch)
    return patches


def apply_patches(texts: dict[str, str], patches: list[Patch]) -> dict[str, str]:
    result = dict(texts)
    maps = {key: _normalize_map(text) for key, text in texts.items()}
    edits: dict[str, list[tuple[int, int, str, str]]] = {}
    for patch in patches:
        if patch.book not in maps:
            raise ValueError(f'patch {patch.id}: unknown book {patch.book}')
        if patch.fact_book not in maps:
            raise ValueError(f'patch {patch.id}: unknown fact_book {patch.fact_book}')
        norm, spans = maps[patch.book]
        needle = normalize(patch.before)
        hits = _find_all(norm, needle)
        if len(hits) != 1:
            raise ValueError(f'patch {patch.id}: before must occur exactly once in {patch.book}, found {len(hits)}')
        if normalize(patch.fact_quote) not in maps[patch.fact_book][0] or not patch.fact_quote:
            raise ValueError(f'patch {patch.id}: fact_quote not found in {patch.fact_book}')
        start = spans[hits[0]][0]
        end = spans[hits[0] + len(needle) - 1][1]
        edits.setdefault(patch.book, []).append((start, end, patch.after, patch.id))
    for book, items in edits.items():
        items.sort()
        for (_, prev_end, _, prev_id), (start, _, _, cur_id) in zip(items, items[1:]):
            if start < prev_end:
                raise ValueError(f'patches {prev_id} and {cur_id} overlap in {book}')
        text = result[book]
        for start, end, after, _ in reversed(items):
            text = text[:start] + after + text[end:]
        result[book] = text
    return result


def locate(scenes: list[Scene], book: str, fragment: str) -> str:
    needle = normalize(fragment)
    for scene in scenes:
        if scene.book == book and needle and needle in normalize(scene.text):
            return scene.id
    raise ValueError(f'fragment not found in {book}')


def _occurrences(scenes: list[Scene], book: str, needle: str) -> list[tuple[int, int]]:
    """(scene index, position in normalized scene text) for every occurrence in the book."""
    found = []
    for scene in scenes:
        if scene.book == book:
            found.extend((scene.index, pos) for pos in _find_all(normalize(scene.text), needle))
    return found


def _span(text: str, needle: str) -> tuple[int, int] | None:
    hits = _find_all(normalize(text), needle)
    return (hits[0], hits[0] + len(needle)) if len(hits) == 1 else None


def _overlaps(fact: str, before: str, original: str | None) -> bool:
    """Span intersection on the pre-patch normalized book text; without it, only whole containment is detected."""
    if original is None:
        return fact in before or before in fact
    f, b = _span(original, fact), _span(original, before)
    return f is not None and b is not None and f[0] < b[1] and b[0] < f[1]


def validate_patches(scenes_after: list[Scene], books_order: dict[str, int], patches: list[Patch],
                     originals: dict[str, str] | None = None) -> None:
    for patch in patches:
        fact = normalize(patch.fact_quote)
        facts = _occurrences(scenes_after, patch.fact_book, fact) if fact else []
        if len(facts) != 1:
            raise ValueError(f'patch {patch.id}: fact_quote must occur exactly once in {patch.fact_book}, found {len(facts)}')
        original = (originals or {}).get(patch.fact_book)
        for other in patches:
            if other is not patch and other.book == patch.fact_book                     and _overlaps(fact, normalize(other.before), original):
                raise ValueError(f'patch {patch.id}: fact_quote overlaps before of patch {other.id}')
        after = normalize(patch.after)
        errors = _occurrences(scenes_after, patch.book, after) if after else []
        if len(errors) != 1:
            raise ValueError(f'patch {patch.id}: after must occur exactly once in {patch.book}, found {len(errors)}')
        fact_place = (books_order[patch.fact_book], facts[0][0])
        error_place = (books_order[patch.book], errors[0][0])
        if fact_place > error_place:
            raise ValueError(f'patch {patch.id}: fact is not earlier than the error in reading order')
        if fact_place == error_place and not (patch.scope == 'within' and facts[0][1] < errors[0][1]):
            raise ValueError(f'patch {patch.id}: fact is not earlier than the error in reading order')
