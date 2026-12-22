"""CONSISTENCY-FIX: findings of the auditor as instructions for the rewrite of a draft that repeats the prose."""
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Literal

from pydantic import ValidationError

from ..domain import new_id
from ..markdown_document import source_range_text
from .comments import Comment, CommentAnchor, CommentPayload
from .literary_notes import SEPARATOR, find_quote, readable

Place = Literal['comment', 'general']
TEXTS = {'uk': ('Ревізор: {text}', ' (цитата: «{quote}»)'), 'en': ('Continuity Reader: {text}', ' (quote: “{quote}”)')}


@dataclass(frozen=True)
class FixNotes:
    comments: list[Comment]
    general: str
    places: list[Place]  # one per finding, in their order


def _anchor(parts, source: str, content_format: str, quote: str | None) -> CommentAnchor | None:
    """The only place of the quote; of several nobody knows which one the auditor meant."""
    spans = find_quote(parts, quote) if quote else []
    if len(spans) != 1:
        return None
    start, end = spans[0].start, spans[0].end
    try:
        shown = source_range_text(source, start, end, content_format)
    except ValueError:
        return None
    return CommentAnchor(start=start, end=end, source_quote=source[start:end], display_quote=shown)


def place_findings(source: str, content_format: str, findings, comments: list[Comment], general: str, language: str) -> FixNotes:
    """`findings` next to `comments` already on this text; a finding that is there already is not added again."""
    said, quoted = TEXTS[language]
    parts = readable(SimpleNamespace(source=source, content_format=content_format))
    result, places, added = list(comments), [], set()
    for finding in findings:
        line = said.format(text=' '.join(finding.text.split()))
        anchor = _anchor(parts, source, content_format, finding.quote)
        if anchor is not None:
            busy = [index for index, c in enumerate(result)
                    if c.anchor.state == 'valid' and c.anchor.start < anchor.end and c.anchor.end > anchor.start]
            same = [index for index in busy if (result[index].anchor.start, result[index].anchor.end) == (anchor.start, anchor.end)]
            if same and line in result[same[0]].instruction.split(SEPARATOR):
                places.append('comment')
                continue
            if same and result[same[0]].id in added:
                there = result[same[0]]
                result[same[0]] = there.model_copy(update={'instruction': there.instruction + SEPARATOR + line})
                places.append('comment')
                continue
            if not busy:
                result.append(Comment(id=new_id(), instruction=line, anchor=anchor))
                added.add(result[-1].id)
                places.append('comment')
                continue
        if finding.quote:
            line += quoted.format(quote=' '.join(finding.quote.split()))
        if line not in general.split('\n'):
            general = f'{general}\n{line}' if general.strip() else line
        places.append('general')
    return FixNotes(result, general, places)


def without_findings(comments: list[Comment], general: str, findings, language: str) -> tuple[list[Comment], str]:
    """The notes without what `place_findings` wrote for these findings before; the words of the author stay."""
    said, quoted = TEXTS[language]
    lines = {said.format(text=' '.join(finding.text.split())) for finding in findings}
    full = lines | {said.format(text=' '.join(finding.text.split())) + quoted.format(quote=' '.join(finding.quote.split()))
                    for finding in findings if finding.quote}
    result = []
    for comment in comments:
        parts = comment.instruction.split(SEPARATOR)
        left = [part for part in parts if part not in lines]
        if left:
            result.append(comment if left == parts else comment.model_copy(update={'instruction': SEPARATOR.join(left)}))
    if not full & set(general.split('\n')):
        return result, general
    return result, '\n'.join(line for line in general.split('\n') if line not in full)


def over_limits(notes: FixNotes) -> bool:
    """Whether a draft can hold these instructions; nothing is ever cut to fit."""
    try:
        CommentPayload.model_validate({'general': notes.general, 'comments': [c.model_dump(exclude={'marks'}) for c in notes.comments]})
    except ValidationError:
        return True
    return False
