"""FACT-CHECK: the judge's request for the findings below the threshold and the reading of its decisions."""
from dataclasses import dataclass

from .models import Pair, Record, read_answer

NO_TEXT = {'en': 'text not available: the fact comes from the book memory', 'uk': 'тексту немає: факт узято з пам’яті книжки'}
LABELS = {
    'en': {'scene': 'SCENE (id: {})', 'findings': 'FINDINGS', 'own': 'Scene fact: {} (quote: {})', 'book': 'Earlier fact [{}]: {} (quote: {})',
           'paragraph': 'Paragraph of the earlier fact: {}', 'checker': 'Checker: {}'},
    'uk': {'scene': 'СЦЕНА (id: {})', 'findings': 'ЗНАХІДКИ', 'own': 'Факт сцени: {} (цитата: {})', 'book': 'Раніший факт [{}]: {} (цитата: {})',
           'paragraph': 'Абзац ранішого факту: {}', 'checker': 'Перевірка: {}'},
}


@dataclass(frozen=True)
class JudgeRequest:
    user: str
    keys: list[tuple[str, str]]  # (own, book) of each finding, in the order of their numbers


def paragraph(prose: str, quote: str) -> str | None:
    """The paragraph that holds the quote verbatim; None when there is none."""
    return next((part for part in (p.strip() for p in prose.split('\n\n')) if quote and quote in part), None)


def judge_request(scene_label: str, prose: str, items: list[tuple[Pair, str | None]], records: dict[str, Record], language: str) -> JudgeRequest:
    """`items` are pairs with the paragraph of their book fact; the arbiter's confidence is not shown."""
    items = sorted(items, key=lambda item: (item[0].own, item[0].book))
    words = LABELS[language]
    lines = [words['scene'].format(scene_label), '', prose, '', words['findings']]
    for n, (pair, text) in enumerate(items, 1):
        own, book = records[pair.own], records[pair.book]
        lines += ['', f'{n}. ' + words['own'].format(own.text, own.quote or '-'),
                  '   ' + words['book'].format(book.origin, book.text, book.quote or '-'),
                  '   ' + words['paragraph'].format(text or NO_TEXT[language]),
                  '   ' + words['checker'].format(pair.explanation)]
    return JudgeRequest('\n'.join(lines), [(pair.own, pair.book) for pair, _ in items])


def parse_decisions(raw: str, n: int) -> dict[int, tuple[str, str]]:
    """The readable decisions; an unreadable answer has none."""
    try:
        data = read_answer(raw)
    except ValueError:
        return {}
    found = data.get('decisions')
    items = [item for item in found if isinstance(item, dict)] if isinstance(found, list) else []
    out = {}
    for item in items:
        number, decision, reason = item.get('n'), item.get('decision'), item.get('reason')
        if isinstance(number, int) and not isinstance(number, bool) and 1 <= number <= n and number not in out and decision in ('keep', 'drop'):
            out[number] = (decision, reason if isinstance(reason, str) else '')
    return out
