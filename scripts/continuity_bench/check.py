"""The new continuity check of the stand (task 6) and the honesty of its quotes.

Scene by scene in book order, the prose of the current scene is checked against the memory accumulated BEFORE it
(`selection.check_input`) and against its own earlier text. Each finding cites two verbatim quotes: the error place in
the current scene and the fact place (scene id + quote, taken from a memory record's `scene=`/`quote=` annotation, or an
earlier sentence of the current scene). `quotes_ok` verifies both on normalized text (`patches.normalize`); the model's
own word is not trusted.

Every scene is sent, the first one too: a scene with empty memory can still contradict itself.
`repeat` goes into the label and the cache salt, so repeats are fresh answers, not cached copies.
"""
import hashlib
import json
import re
from dataclasses import dataclass, replace
from pathlib import Path

from .corpus import Scene
from .inputs import BuiltSeries
from .patches import TYPES, normalize
from .selection import check_input

STAGE = 'continuity_check'
PROMPT_VERSION = 'continuity_check_en_v1'
PROMPT_PATH = Path(__file__).with_name('prompts') / f'{PROMPT_VERSION}.txt'
CHECK_RETRIES = 2
MIN_QUOTE_CHARS = 15  # a shorter normalized quote is a trivial substring, not evidence
SCENE_LABEL = 'SCENE TO CHECK'
MEMORY_LABEL = 'STORY MEMORY BEFORE THIS SCENE'
_FIELDS = ('error_quote', 'fact_scene', 'fact_quote', 'type', 'explanation')
_QUOTE = re.compile(r'; scene=([^;\]\n]*); quote=("(?:[^"\\]|\\.)*")\]$', re.M)

FINDING_SCHEMA = {
    'type': 'object',
    'properties': {
        'findings': {
            'type': 'array',
            'items': {
                'type': 'object',
                'properties': {
                    'error_quote': {'type': 'string'},
                    'fact_scene': {'type': 'string'},
                    'fact_quote': {'type': 'string'},
                    'type': {'type': 'string', 'enum': list(TYPES)},
                    'explanation': {'type': 'string'},
                },
                'required': list(_FIELDS),
                'additionalProperties': False,
            },
        },
    },
    'required': ['findings'],
    'additionalProperties': False,
}


@dataclass(frozen=True)
class Finding:
    scene: str
    error_quote: str
    fact_scene: str
    fact_quote: str
    type: str
    explanation: str
    quotes_ok: bool


def check_prompt() -> str:
    return PROMPT_PATH.read_text(encoding='utf-8')


def prompt_id() -> str:
    """Prompt version plus a short hash of its text (LF line ends), for labels and reports."""
    digest = hashlib.sha256(check_prompt().replace('\r\n', '\n').encode('utf-8')).hexdigest()[:12]
    return f'{PROMPT_VERSION}@{digest}'


def _needle(quote: str) -> str:
    return normalize(quote).strip()


def _found(quote: str, text: str) -> bool:
    needle = _needle(quote)
    return len(needle) >= MIN_QUOTE_CHARS and needle in normalize(text)


def _earlier_in_scene(f: Finding, text: str) -> bool:
    """Same-scene fact place: a different quote that ends before the error quote starts (first occurrence of the fact,
    last occurrence of the error, on normalized text); a self-citation or an overlapping or later quote is not ok."""
    fact, error, norm = _needle(f.fact_quote), _needle(f.error_quote), normalize(text)
    if fact == error:
        return False
    return norm.find(fact) + len(fact) <= norm.rfind(error)


def quotes_ok(f: Finding, scene_text: dict[str, str], memory_quotes: frozenset[tuple[str, str]] = frozenset(),
              order: dict[str, int] | None = None) -> bool:
    """Both quotes are honest evidence (normalized, at least MIN_QUOTE_CHARS):

    - the `error_quote` is in the text of `f.scene` (never looked up anywhere else);
    - the `fact_quote` is in the text of `f.fact_scene`, which is at or before `f.scene` in `order` (reading order; when
      `order` is None the order rule is skipped, e.g. K0); in the same scene it must differ from the error quote and end
      before it;
    - or the `fact_quote` is inside the quote of a memory record the checker received whose scene is `f.fact_scene`
      (`memory_quotes`: (scene, quote) pairs from `memory_quotes()`, e.g. `<book>:start` for a record inherited at a book
      start). Unknown scenes are not ok."""
    if not _found(f.error_quote, scene_text.get(f.scene, '')):
        return False
    text = scene_text.get(f.fact_scene)
    allowed = order is None or (f.fact_scene in order and f.scene in order and order[f.fact_scene] <= order[f.scene])
    if text is not None and allowed and _found(f.fact_quote, text):
        if f.fact_scene != f.scene or _earlier_in_scene(f, text):
            return True
    return any(scene == f.fact_scene and _found(f.fact_quote, quote) for scene, quote in memory_quotes)


def memory_quotes(memory: str) -> frozenset[tuple[str, str]]:
    """(scene, verbatim quote) of each annotated memory record (`scene=…; quote="…"`, the quote JSON-escaped by
    `selection._annotate`); records with `quote=none` are skipped."""
    return frozenset((scene, json.loads(quote)) for scene, quote in _QUOTE.findall(memory))


def _user(scene: Scene, memory: str) -> str:
    return f'{SCENE_LABEL} (id: {scene.id})\n\n{scene.text}\n\n{MEMORY_LABEL}\n\n{memory}'


def _parse(reply: str) -> list[dict] | None:
    try:
        data = json.loads(reply)
    except ValueError:
        return None
    items = data.get('findings') if isinstance(data, dict) else None
    if not isinstance(items, list):
        return None
    for item in items:
        if not isinstance(item, dict) or any(not isinstance(item.get(k), str) for k in _FIELDS) or item['type'] not in TYPES:
            return None
    return items


def run_check(scenes: list[Scene], built: BuiltSeries, config: str, transport, *, repeat: int,
              char_budget: int | None = None, inputs_log: dict | None = None,
              fact_select: tuple | None = None, only: set[str] | None = None) -> list[Finding]:
    """Findings of every scene in `scenes` order. `char_budget` is the memory budget of K1–K3 (K4 ignores it).
    `inputs_log`, when given, gets per scene id: the claim ids of the checker's memory input, the selection flags
    (`core_overflow`), the input memory length in characters and the budget."""
    system, pid = check_prompt(), prompt_id()
    texts = {s.id: s.text for s in scenes}
    order = {s.id: i for i, s in enumerate(scenes)}
    findings: list[Finding] = []
    for scene in scenes:
        if only is not None and scene.id not in only:  # error-scene mode: quotes still resolve against every scene
            continue
        flags: list[str] = []
        extra = {'fact_select': fact_select} if fact_select is not None else {}
        memory, ids = check_input(scene, built, config, char_budget, flags=flags, **extra)
        if inputs_log is not None:
            inputs_log[scene.id] = {'claim_ids': list(ids), 'flags': flags, 'memory_chars': len(memory),
                                    'char_budget': char_budget}
        own_quotes = memory_quotes(memory)
        label = f'check:{config}:{pid}:{scene.id}:r{repeat}'
        for attempt in range(CHECK_RETRIES + 1):
            salt = f'repeat{repeat}' + (f':retry{attempt}' if attempt else '')
            items = _parse(transport.call(STAGE, system, _user(scene, memory), FINDING_SCHEMA, label, salt=salt))
            if items is not None:
                break
        else:
            raise RuntimeError(f'no valid continuity check answer for {scene.id} after {CHECK_RETRIES + 1} answers')
        for item in items:
            f = Finding(scene.id, *(item[k] for k in _FIELDS), False)
            findings.append(replace(f, quotes_ok=quotes_ok(f, texts, own_quotes, order)))
    return findings
