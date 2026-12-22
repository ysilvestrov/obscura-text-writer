"""LITERARY-EDITOR: notes of the literary editor as comments of a draft — finding quotes, texts, overlaps, limits. Pure."""
import hashlib
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Literal, NamedTuple

from ..domain import DomainModel, new_id
from ..markdown_document import parse_markdown, source_range_text, to_plain_text
from .comments import Comment, CommentAnchor, DismissedNote, NoteMark

SEPARATOR = '\n———\n'
MAX_COMMENTS, MAX_INSTRUCTION, MAX_TOTAL = 100, 8000, 50000
COMPARED_CHARS = 200
TEXTS = {'uk': ('Літературний редактор: {title}\n{comment}', '\nПорівняйте: сцена {number} — „{quote}“'),
         'en': ('Literary editor: {title}\n{comment}', '\nCompare: scene {number} — “{quote}”')}
REPEAT_TEXTS = {'uk': ('Повтор: „{phrase}“ — ще в сцені {scenes}', 'Повтор: „{phrase}“ — ще в сценах {scenes}'),
                'en': ('Repeat: “{phrase}” — also in scene {scenes}', 'Repeat: “{phrase}” — also in scenes {scenes}')}
# One sign for one sign, so a position in the folded text is a position in the visible one.
_FOLD = str.maketrans({**dict.fromkeys('«»„“”‟', '"'), **dict.fromkeys('’ʼ‘‚‛`', "'"), **dict.fromkeys('–—−‑‐', '-'),
                       **dict.fromkeys('\t\n\r\xa0\u202f\u205f\u3000' + ''.join(map(chr, range(0x2000, 0x200b))), ' ')})


def fold(text: str) -> str:
    return text.translate(_FOLD)


def quote_key(quote: str) -> str:
    return hashlib.sha256(fold(quote).encode('utf-8')).hexdigest()


class Paragraph(NamedTuple):
    text: str  # visible
    starts: list[int]  # source bounds of the unit behind every visible sign
    ends: list[int]


class Span(NamedTuple):
    """Visible signs [first, last) of one paragraph."""
    paragraph: Paragraph
    first: int
    last: int

    @property
    def start(self):
        return self.paragraph.starts[self.first]

    @property
    def end(self):
        return self.paragraph.ends[self.last - 1]

    @property
    def text(self):
        return self.paragraph.text[self.first:self.last]


@lru_cache(maxsize=128)  # a review of a book asks for every scene once per scene
def paragraphs(source: str, content_format: str) -> list[Paragraph]:
    """The visible text by paragraph with source positions; opaque Markdown blocks cannot be commented and are left out.
    The result is shared: do not change it.

    ValueError for a text the parser cannot map, such as a paragraph that starts with a no-break space."""
    if content_format == 'plain':
        return [Paragraph(m[0], list(range(m.start(), m.end())), list(range(m.start() + 1, m.end() + 1)))
                for m in re.finditer(r'[^\r\n]+', source)]
    result = []
    for item in parse_markdown(source).paragraphs:
        units = [(sign, unit.source_start, unit.source_end) for unit in item.source_units for sign in unit.text]
        if units:
            text, starts, ends = zip(*units)
            result.append(Paragraph(''.join(text), list(starts), list(ends)))
    return result


def _variants(quote: str) -> list[str]:
    """The quote as given and without Markdown marks; then only its first paragraph, then its first line."""
    whole = [quote.strip()]
    try:
        whole.append(to_plain_text(quote.strip(), 'markdown').strip())
    except ValueError:
        pass
    cuts = [re.split(pattern, text)[0] for pattern in (r'\s*\n\s*\n\s*', r'\s*[\r\n]\s*') for text in whole]
    return [text for text in dict.fromkeys(fold(text) for text in [*whole, *cuts]) if text.strip()]


def _places(parts: list[Paragraph], wanted: str) -> list[Span]:
    found = []
    for part in parts:
        text = fold(part.text)
        at = text.find(wanted)
        while at >= 0:
            found.append(Span(part, at, at + len(wanted)))
            at = text.find(wanted, at + len(wanted))
    return found


def find_whole(parts: list[Paragraph], quote: str) -> list[Span]:
    """Every place of the whole visible quote, verbatim but for the kind of quotation marks, apostrophes, dashes and spaces."""
    return _places(parts, fold(quote))


def find_quote(parts: list[Paragraph], quote: str) -> list[Span]:
    """Places of a model's quote: like `find_whole`, but a quote of several paragraphs or lines may be found by its first one."""
    return next((found for wanted in _variants(quote) if (found := _places(parts, wanted))), [])


def readable(text) -> list[Paragraph]:
    """A scene the parser cannot map only has no quotes to find: the answer about the other scenes is already paid."""
    try:
        return paragraphs(text.source, text.content_format)
    except ValueError:
        return []


class Unplaced(DomainModel):
    """A note without a place in the draft: it is shown whole in the summary of the run."""
    title: str
    comment: str
    quotes: list[dict]
    reason: Literal['not_found', 'occupied', 'dismissed', 'source_changed', 'blocked']
    scene: int | None = None  # number of the scene that changed or is not reviewed now


def _unplaced(note, reason: str, scene: int | None = None) -> Unplaced:
    return Unplaced(title=note.title, comment=note.comment, quotes=[q.model_dump() for q in note.quotes], reason=reason, scene=scene)


PLACED, DROPPED = 'placed', 'dropped'  # DROPPED: left out by the limits of the comments
_FATES = (PLACED, DROPPED, 'blocked', 'source_changed', 'dismissed', 'occupied', 'not_found')  # the best first


@dataclass
class Fates:
    """What became of every note, in the order of the answer."""
    fates: list[str | Unplaced] = field(default_factory=list)

    @property
    def placed(self) -> int:
        return self.fates.count(PLACED)

    @property
    def dropped(self) -> int:
        return self.fates.count(DROPPED)

    @property
    def unplaced(self) -> list[Unplaced]:
        return [fate for fate in self.fates if isinstance(fate, Unplaced)]


@dataclass
class Placement(Fates):
    comments: list[Comment] = field(default_factory=list)
    repeats: int = 0
    repeats_dropped: int = 0  # by the same limits


def unwritten(fates: Fates, notes, reason: str, scene: int) -> None:
    """The places of the notes in this scene are not written after all."""
    fates.fates = [_unplaced(note, reason, scene) if fate in (PLACED, DROPPED) else fate for note, fate in zip(notes, fates.fates)]


def combine(placements: list[Fates]) -> Fates:
    """The fate of the same notes over several scenes: a note with a place in one of them has its place."""
    def rank(fate):
        return _FATES.index(fate.reason if isinstance(fate, Unplaced) else fate)
    return Fates([min(fates, key=rank) for fates in zip(*(placement.fates for placement in placements))])


@dataclass
class _Part:
    """One place of one note; `id` keeps a comment that stays from an earlier review of another scene."""
    start: int
    end: int
    texts: list[str]
    marks: list[NoteMark]
    id: str | None = None


def split_parts(comment: Comment) -> list[str] | None:
    """The text of every mark; None when the texts and the marks do not match, so the comment is the author's."""
    parts = comment.instruction.split(SEPARATOR)
    return parts if comment.marks and len(parts) == len(comment.marks) else None


def without_marks(comments: list[Comment], drop: Callable[[NoteMark], bool]) -> list[Comment]:
    """Comments left after the parts with a mark to `drop` are taken out; a merged one loses only those parts."""
    result = []
    for comment in comments:
        parts = split_parts(comment)
        if parts is None:
            result.append(comment.model_copy(update={'marks': []}))
            continue
        kept = [(text, mark) for text, mark in zip(parts, comment.marks) if not drop(mark)]
        if len(kept) == len(parts):
            result.append(comment)
        elif kept:
            result.append(comment.model_copy(update={'instruction': SEPARATOR.join(text for text, _ in kept), 'marks': [mark for _, mark in kept]}))
    return result


def _free(span: Span, taken: list[tuple[int, int]]) -> Span | None:
    """The longest stretch of the span outside the author's comments that has a word in it."""
    part, best, start = span.paragraph, None, None
    for at in range(span.first, span.last + 1):
        free = at < span.last and not any(part.starts[at] < end and part.ends[at] > begin for begin, end in taken)
        if free and start is None:
            start = at
        elif not free and start is not None:
            first, last = start, at
            while first < last and part.text[first].isspace():
                first += 1
            while last > first and part.text[last - 1].isspace():
                last -= 1
            if any(sign.isalnum() for sign in part.text[first:last]) and (best is None or last - first > best.last - best.first):
                best = Span(part, first, last)
            start = None
    return best


def _merge(parts: list[_Part]) -> list[_Part]:
    """Overlapping places as one, texts in the order the notes came."""
    result = []
    for part in parts:
        joined = _Part(part.start, part.end, list(part.texts), list(part.marks), part.id)
        while overlapping := [item for item in result if item.start < joined.end and item.end > joined.start]:
            result = [item for item in result if item not in overlapping]
            joined = _Part(min(joined.start, *(i.start for i in overlapping)), max(joined.end, *(i.end for i in overlapping)),
                           [text for i in overlapping for text in i.texts] + joined.texts,
                           [mark for i in overlapping for mark in i.marks] + joined.marks,
                           next((i.id for i in overlapping if i.id), joined.id))
        result.append(joined)
    return sorted(result, key=lambda item: item.start)


def _clean(text: str) -> str:
    return re.sub(r'(?m)^[ \t]*———[ \t]*$', '—', text.strip().replace('\r\n', '\n'))


def _shorten(quote: str) -> str:
    quote = ' '.join(quote.split())
    return quote if len(quote) <= COMPARED_CHARS else quote[:COMPARED_CHARS - 1] + '…'


def place_notes(target, texts, notes, comments: list[Comment], dismissed: list[DismissedNote], general: str, *, changed=frozenset(),
                language: str = 'uk', repeats=None, reading: str = 'scene', origin: str | None = None,
                found_quotes: dict | None = None) -> Placement:
    """Comments of the draft of `target` with `notes` among `comments` (the author's and notes kept from other reviews).

    `texts` are the working texts of the request, `target` included; `changed` — ids of scenes that changed since.
    `origin` — the scene whose review gave the notes, by default `target`; a note on the whole book (`reading='book'`)
    belongs to the scene of its first quote. `repeats` (`repeats.Repeats`) come last, so the limits drop them first.
    `found_quotes` keeps the places of the quotes between calls with the same `texts`."""
    header, compared = TEXTS[language]
    places = {} if found_quotes is None else found_quotes
    by_number = {text.number: text for text in texts}
    fixed = [comment for comment in comments if not (comment.marks and comment.anchor.state == 'valid')]
    # Notes and repeats kept from other reviews, apart: the repeats wait until the new notes have their places.
    seeds, kept_repeats = ([_Part(c.anchor.start, c.anchor.end, [text for text, _ in rows], [mark for _, mark in rows], c.id)
                            for c in comments if c not in fixed
                            and (rows := [(text, mark) for text, mark in zip(split_parts(c), c.marks) if (mark.kind == 'repeat') is repeated])]
                           for repeated in (False, True))
    taken = [(c.anchor.start, c.anchor.end) for c in fixed if c.anchor.state == 'valid']
    rejected = {item.key for item in dismissed if item.kind == 'note'}
    accepted, used = seeds, []
    result = Placement()

    def spans_in(text, quote):
        key = text.scene_id, quote.text
        if key not in places:
            places[key] = find_quote(readable(text), quote.text)
        return places[key]

    def locate(quote):
        """The scene of the quote with its places: the named one, else the only other scene that has it."""
        named = by_number.get(quote.scene)
        if named and (spans := spans_in(named, quote)):
            return named, spans
        hits = [(text, spans) for text in texts if text is not named and (spans := spans_in(text, quote))]
        return hits[0] if len(hits) == 1 else None

    def fits(parts):
        added = [SEPARATOR.join(part.texts) for part in parts]
        total = len(general) + sum(len(c.instruction) for c in fixed) + sum(map(len, added))
        return len(fixed) + len(parts) <= MAX_COMMENTS and total <= MAX_TOTAL and all(len(text) <= MAX_INSTRUCTION for text in added)

    for note in notes:
        def refuse(reason, scene=None):
            result.fates.append(_unplaced(note, reason, scene))
        found = [place for quote in note.quotes if (place := locate(quote))]
        if stale := [text.number for text, _ in found if text.scene_id in changed]:
            refuse('source_changed', stale[0])
            continue
        chosen, busy = [], [*taken, *used]
        for text, spans in found:
            free = [span for span in spans if not any(span.start < end and span.end > begin for begin, end in busy)]
            span = (free or spans)[0]
            chosen.append((text, span))
            if text.scene_id == target.scene_id:
                busy.append((span.start, span.end))
        here = [(index, span) for index, (text, span) in enumerate(chosen) if text.scene_id == target.scene_id]
        if not here:
            refuse('not_found')
            continue
        here = [(index, span) for index, span in here if quote_key(span.text) not in rejected]
        if not here:
            refuse('dismissed')
            continue
        parts = []
        title = ' '.join(note.title.split())
        source = found[0][0].scene_id if reading == 'book' else origin or target.scene_id
        for index, span in here:
            free = _free(span, taken)
            if free is None or any(free.start < part.end and free.end > part.start for part in parts):
                continue
            text = header.format(title=title, comment=_clean(note.comment)) + ''.join(
                compared.format(number=other.number, quote=_shorten(place.text)) for at, (other, place) in enumerate(chosen) if at != index)
            mark = NoteMark(kind='note', key=quote_key(span.text), quote=span.text, title=title, origin_scene_id=source, reading=reading)
            parts.append(_Part(free.start, free.end, [text], [mark]))
        if not parts:
            refuse('occupied')
            continue
        if not fits(_merge([*accepted, *parts])):
            result.fates.append(DROPPED)
            continue
        accepted = [*accepted, *parts]
        used += [(part.start, part.end) for part in parts]
        result.fates.append(PLACED)

    for part in kept_repeats:
        if fits(_merge([*accepted, part])):
            accepted = [*accepted, part]
        else:
            result.repeats_dropped += 1
    for item in repeats.items if repeats else ():
        free = _free(item.span, taken)
        if free is None:  # the author's own comment is there
            continue
        phrase = ' '.join(item.span.text.split())
        text = REPEAT_TEXTS[language][len(item.scenes) > 1].format(phrase=_shorten(phrase), scenes=', '.join(map(str, item.scenes)))
        mark = NoteMark(kind='repeat', key=item.key, quote=item.span.text, title=phrase[:200], origin_scene_id=target.scene_id, reading=reading)
        part = _Part(free.start, free.end, [text], [mark])
        if fits(_merge([*accepted, part])):
            accepted = [*accepted, part]
            result.repeats += 1
        else:
            result.repeats_dropped += 1

    added = [Comment(id=part.id or new_id(), instruction=SEPARATOR.join(part.texts), marks=part.marks,
                     anchor=CommentAnchor(start=part.start, end=part.end, source_quote=target.source[part.start:part.end],
                                          display_quote=source_range_text(target.source, part.start, part.end, target.content_format)))
             for part in _merge(accepted)]
    result.comments = sorted([*fixed, *added], key=lambda c: (c.anchor.start, c.id))
    return result
