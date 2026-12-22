"""MEMORY-FACTS: the prompt of the stable-facts pass and the reading of its answer.

Carried over from the bench (`scripts/continuity_bench/fact_pass.py`, pass_id 7e947b99ce99 for English): the pass reuses the
memory request, its head goes on top of the built-in memory prompt, the line of the four categories and the add limit are
replaced. The shared wire checks stay as they are; only this reader allows up to PASS_FACTS_LIMIT facts.add."""
import hashlib

from ..language import load_prompt
from .journal import MemoryEvent, MemoryJournal, decode_memory, unwrap_model_memory, validate_memory_journal

PASS_PROMPT = 'stable_facts_pass_v1'
PASS_FACTS_LIMIT = 8
# The start of the replaced line and the replaced phrase of the built-in memory prompt; each occurs there exactly once.
ANCHORS = {
    'en': ('Go through the four categories in turn (facts, timeline, character_states, open_threads)',
           'Up to 3 add per category and up to 12 add in total;'),
    'uk': ('Пройди чотири категорії по черзі (facts, timeline, character_states, open_threads)',
           'До 3 add у кожній category й до 12 add загалом;'),
}
RULES = {
    'en': ('Add only category facts, as the separate pass at the top of these instructions says.',
           'Up to 8 add, all in category facts;'),
    'uk': ('Додавай лише category facts, як сказано в окремому проході на початку цих інструкцій.',
           'До 8 add, усі з category facts;'),
}


def pass_head(language: str) -> str:
    return load_prompt(PASS_PROMPT, language).strip()


def pass_id(language: str) -> str:
    return hashlib.sha256('\n'.join([pass_head(language), *RULES[language]]).encode('utf-8')).hexdigest()[:12]


def pass_system(base: str, language: str) -> str:
    """The pass head and the base memory system prompt with the category line and the add limit replaced."""
    category, limit = ANCHORS[language]
    for anchor in (category, limit):
        if base.count(anchor) != 1:
            raise ValueError(f'Промпт пам’яті не має рядка для проходу сталих фактів: {anchor}')
    start = base.index(category)
    end = base.find('\n', start)
    line = base[start:end if end >= 0 else len(base)]
    rule, rule_limit = RULES[language]
    return pass_head(language) + '\n\n' + base.replace(line, rule, 1).replace(limit, rule_limit, 1)


def _is_fact(item) -> bool:
    return isinstance(item, dict) and item.get('category') == 'facts'


def kept_facts(new_events: list[MemoryEvent], data: dict) -> list[MemoryEvent]:
    """The new facts.add events whose text is among the answer's add items with category facts, each text once: a closed
    thread turns into facts.add with the resolution text too, so a category filter alone is not enough."""
    allowed = [item.get('text') for item in data.get('add') or [] if _is_fact(item)]
    kept = []
    for event in new_events:
        if event.category == 'facts' and event.operation == 'add' and event.text in allowed:
            allowed.remove(event.text)
            kept.append(event)
    return kept


def parse_pass_answer(raw: str, past: MemoryJournal, prose_id: str, prose: str, sources: dict[str, str], bounds: dict, *,
                      scene_id: str) -> list[MemoryEvent]:
    """The stable facts of a pass answer. `sources` are the texts of `past.source_prose_ids` in order."""
    from .violations import MemoryViolations
    from .wire_v5 import check_v5, wire_v5_events
    data = decode_memory(unwrap_model_memory(raw))
    # MEMORY-002-S24: the pass keeps no thread decision, so a missing one is read as `open`, without a warning.
    found, _ = check_v5(data, past, bounds, undecided=[])
    if isinstance(data, dict) and isinstance(data.get('add'), list) and sum(map(_is_fact, data['add'])) <= PASS_FACTS_LIMIT:
        found = [v for v in found if (v.operation, v.code) != ('facts.add', 'add_limit')]
    if found:
        raise MemoryViolations(found)
    journal = wire_v5_events(data, past, prose_id, prose, bounds, scene_id=scene_id, open_missing=True)
    validate_memory_journal(journal, {**sources, prose_id: prose}, past)
    return kept_facts(journal.events[len(past.events):], data)
