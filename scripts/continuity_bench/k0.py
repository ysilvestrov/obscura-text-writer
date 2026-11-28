"""K0 of the stand: the baseline "put the whole book into Claude and ask for inconsistencies", no Obscura memory.

The same Claude model and context as K1-K4. The whole series goes in one request when `1.3 x words + prompt` fits
`context_tokens`; otherwise book by book, each later book preceded by a summary of the previous ones (at most
SUMMARY_WORDS words, same transport). Scene boundaries are marked with the stand scene ids so the model can cite places.
Findings have the format of check.py; the scene and fact scene are derived from the quotes with `patches.locate`, not
from the model's ids; no match gives '' and `quotes_ok=False`. `repeat` goes into label and salt (real repeats).
"""
from dataclasses import replace
from pathlib import Path

from .check import FINDING_SCHEMA, Finding, _parse, quotes_ok
from .corpus import Book, Scene
from .patches import locate

STAGE = 'k0_check'
SUMMARY_STAGE = 'k0_summary'
PROMPT_VERSION = 'k0_en_v1'
PROMPT_PATH = Path(__file__).with_name('prompts') / f'{PROMPT_VERSION}.txt'
TOKENS_PER_WORD = 1.3
CHARS_PER_TOKEN = 3
SUMMARY_WORDS = 2000
MAX_OUTPUT_TOKENS = 32000
RETRIES = 2
SUMMARY_SYSTEM = (f'Summarize the story so far for an editor who will check the next book for continuity errors: '
                  f'who the characters are, their traits and conditions, what each knows, the order of events, '
                  f'where people and objects are, the rules of the world. At most {SUMMARY_WORDS} words, plain text.')


def _manuscript(scenes: list[Scene]) -> str:
    return '\n\n'.join(f'=== {s.id} ===\n{s.text}' for s in scenes)


def _locate(scenes: list[Scene], books: list[Book], quote: str) -> str:
    for book in books:
        try:
            return locate(scenes, book.key, quote)
        except ValueError:
            continue
    return ''


def _cap(text: str, words: int) -> str:
    parts = text.split()
    return text if len(parts) <= words else ' '.join(parts[:words])


def _settings(transport):
    base = getattr(transport, 'settings', None)
    return base.model_copy(update={'max_output_tokens': MAX_OUTPUT_TOKENS}) if base is not None else None


def run_k0(scenes: list[Scene], books: list[Book], transport, *, context_tokens: int, repeat: int,
           info: dict | None = None) -> list[Finding]:
    """Findings of K0. `info`, when given, gets `mode` ('series' or 'books'), `calls` and the token estimate."""
    system = PROMPT_PATH.read_text(encoding='utf-8')
    texts = {s.id: s.text for s in scenes}
    order = {s.id: i for i, s in enumerate(scenes)}
    settings = _settings(transport)
    estimate = int(TOKENS_PER_WORD * sum(s.words for s in scenes)) + len(system) // CHARS_PER_TOKEN
    single = estimate <= context_tokens
    if info is not None:
        info.update(mode='series' if single else 'books', estimate_tokens=estimate, context_tokens=context_tokens,
                    prompt=PROMPT_VERSION, calls=0)
    salt = f'repeat{repeat}'

    def ask(user: str, label: str) -> list[dict]:
        for attempt in range(RETRIES + 1):
            reply = transport.call(STAGE, system, user, FINDING_SCHEMA, label,
                                   salt=salt + (f':retry{attempt}' if attempt else ''), settings=settings)
            if info is not None:
                info['calls'] += 1
            items = _parse(reply)
            if items is not None:
                return items
        raise RuntimeError(f'no valid K0 answer for {label} after {RETRIES + 1} answers')

    if single:
        batches = [ask(_manuscript(scenes), f'k0:{PROMPT_VERSION}:series:r{repeat}')]
    else:
        for book in books:
            need = (int(TOKENS_PER_WORD * (sum(s.words for s in scenes if s.book == book.key) + SUMMARY_WORDS))
                    + len(system) // CHARS_PER_TOKEN)
            if need > context_tokens:
                raise ValueError(f'book {book.key} (~{need} tokens with summary and prompt) exceeds context_tokens={context_tokens}')
        batches, summary = [], ''
        for n, book in enumerate(books):
            part = [s for s in scenes if s.book == book.key]
            user = _manuscript(part)
            if summary:
                user = f'SUMMARY OF THE PREVIOUS BOOKS\n\n{summary}\n\nTHE BOOK TO CHECK\n\n{user}'
            batches.append(ask(user, f'k0:{PROMPT_VERSION}:{book.key}:r{repeat}'))
            if n < len(books) - 1:
                summary_user = f'{summary}\n\n{_manuscript(part)}'.strip()
                for attempt in range(2):
                    reply = transport.call(SUMMARY_STAGE, SUMMARY_SYSTEM, summary_user, None,
                                           f'k0:summary:{book.key}:r{repeat}',
                                           salt=salt + (f':retry{attempt}' if attempt else ''), settings=settings)
                    if info is not None:
                        info['calls'] += 1
                    if reply.strip():
                        break
                else:
                    raise RuntimeError(f'empty K0 summary after {book.key}')
                summary = _cap(reply, SUMMARY_WORDS)
    findings: list[Finding] = []
    for items in batches:
        for item in items:
            f = Finding(_locate(scenes, books, item['error_quote']), item['error_quote'],
                        _locate(scenes, books, item['fact_quote']), item['fact_quote'], item['type'],
                        item['explanation'], False)
            findings.append(replace(f, quotes_ok=quotes_ok(f, texts, order=order)))
    return findings
