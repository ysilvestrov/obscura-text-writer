"""The separate stable-facts memory pass of PR #373 (pass_id 7e947b99ce99), carried over unchanged for config K1f.

The pass reuses the product memory request: the head of `prompts/stable_facts_pass_en_v1.txt` goes on top, the line of
the four categories and the add limit line are replaced by the pass rules. Only `facts.add` records whose text is
among the `add` items with category facts of the model answer are kept (a closed thread turns into facts.add with the
resolution text too, so a category filter alone is not enough).
"""
import contextlib
import hashlib
import json
from pathlib import Path

PROMPT = Path(__file__).resolve().parent / 'prompts' / 'stable_facts_pass_en_v1.txt'
PASS_LINE = 'Add only category facts, as the separate pass at the top of these instructions says.'
PASS_LIMIT = 'Up to 8 add, all in category facts;'
PASS_FACTS_LIMIT = 8
V1_ANCHOR = 'Go through the four categories in turn (facts, timeline, character_states, open_threads)'
V2_ANCHOR = 'Up to 3 add per category and up to 12 add in total;'


def pass_head() -> str:
    return PROMPT.read_text(encoding='utf-8').strip()


def pass_id() -> str:
    return hashlib.sha256('\n'.join([pass_head(), PASS_LINE, PASS_LIMIT]).encode('utf-8')).hexdigest()[:12]


def _anchor_line(base: str) -> str:
    if base.count(V1_ANCHOR) != 1:
        raise ValueError(f'category line anchor found {base.count(V1_ANCHOR)} times')
    start = base.index(V1_ANCHOR)
    end = base.find('\n', start)
    return base[start:end if end >= 0 else len(base)]


def pass_system(base: str) -> str:
    """Pass head + the base memory system prompt with the category line and the add limit line replaced."""
    if base.count(V2_ANCHOR) != 1:
        raise ValueError(f'add limit anchor found {base.count(V2_ANCHOR)} times')
    body = base.replace(_anchor_line(base), PASS_LINE, 1).replace(V2_ANCHOR, PASS_LIMIT, 1)
    return pass_head() + '\n\n' + body


@contextlib.contextmanager
def pass_limit():
    """The product check drops its facts.add add_limit violation while the answer has at most PASS_FACTS_LIMIT facts.

    The memory stage trims extra adds to the category limit (MEMORY-002-S20); inside the pass the facts limit is
    PASS_FACTS_LIMIT, so the stage keeps up to that many facts and the check below decides as before."""
    from storygen.memory import wire_v4, wire_v5
    original = wire_v5.check_v5
    original_limit = wire_v4.add_limit_of

    def patched(data, previous, bounds, **options):
        found, split = original(data, previous, bounds, **options)
        facts = sum(1 for item in (data.get('add') or []) if isinstance(item, dict) and item.get('category') == 'facts')
        if facts <= PASS_FACTS_LIMIT:
            found = [v for v in found if not (v.code == 'add_limit' and v.operation == 'facts.add')]
        return found, split

    def limit(category, bounds):
        return PASS_FACTS_LIMIT if category == 'facts' else original_limit(category, bounds)

    wire_v5.check_v5 = patched
    wire_v4.add_limit_of = limit
    try:
        yield
    finally:
        wire_v5.check_v5 = original
        wire_v4.add_limit_of = original_limit


def kept_facts(new_events: list, reply: str) -> list:
    """The new facts.add events whose text is among the answer's add items with category facts (each text once)."""
    allowed = [a.get('text') for a in (json.loads(reply).get('add') or [])
               if isinstance(a, dict) and a.get('category') == 'facts']
    kept = []
    for event in new_events:
        if event.category == 'facts' and event.operation == 'add' and event.text in allowed:
            allowed.remove(event.text)
            kept.append(event)
    return kept
