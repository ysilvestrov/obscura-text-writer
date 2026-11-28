"""Task 5: memory selection for the continuity check (`selection.check_input`), as the product selects scene memory."""
import json
import logging
import re

import pytest

from continuity_bench import mirror
from continuity_bench.corpus import Scene
from continuity_bench.inputs import BuiltSeries

from storygen.generation.context_labels import label
from storygen.memory.journal import MemoryEvent, MemoryJournal, stable_id
from storygen.memory.projection import candidate_claim_ids

ANNE = 'card_anne'
CARDS = [{'schema_version': 2, 'id': ANNE, 'name': 'Anne Shirley',
          'entries': [{'id': 'entry_role', 'text': 'Protagonist', 'availability': 'timeless', 'origin': 'author'}]}]


def scene(book, index, text):
    return Scene(book, index, f'{book}-{index:03d}', f'Chapter {index}', text, len(text.split()))


def fact_text(book, index, n):
    return f'In scene {index} of {book} the reader learns detail {n}: ' + 'a long remembered circumstance. ' * 3


def scene_text(book, index, facts):
    return '\n\n'.join(fact_text(book, index, n) for n in range(facts))


def event(scene_obj, quote, text=None, *, category='facts', slot=None, character_ids=(), participant_ids=()):
    claim = stable_id('mc_', [category, text or quote, scene_obj.id, slot or ''])
    return MemoryEvent(event_id=stable_id('me_', ['add', claim]), claim_id=claim, operation='add', category=category,
                       text=text or quote, character_ids=list(character_ids), source_version_id=mirror.prose_version_id(scene_obj),
                       quote=quote, slot=slot, participant_ids=list(participant_ids))


def series(scenes, per_scene_events, *, cards=None, plans=None, bible=None, starts=None, start_events=None):
    """Journals after each scene of one book: the previous journal plus the scene's own events."""
    journals, events, sources = {}, list(start_events or []), list(starts or [])
    for item in scenes:
        events = events + per_scene_events[item.id]
        sources = sources + [mirror.prose_version_id(item)]
        journals[item.id] = MemoryJournal(schema_version=4, source_prose_ids=list(sources), events=list(events))
    return journals


def facts_of(item, count):
    return [event(item, fact_text(item.book, item.index, n)) for n in range(count)]


def mixed_of(item, count):
    """Facts, timeline entries and general states (no characters) in turn."""
    kinds = ('facts', 'timeline', 'character_states')
    return [event(item, fact_text(item.book, item.index, n), category=kinds[n % 3]) for n in range(count)]


@pytest.fixture
def k1_book():
    scenes = [scene('b1', i, scene_text('b1', i, 6)) for i in range(1, 5)]
    journals = series(scenes, {s.id: mixed_of(s, 6) for s in scenes})
    return scenes, BuiltSeries(journals, None, None, None)


def k2u_book(core_text=None):
    """One book with the protagonist card: core slots of Anne in scene 1, hero-only facts (atmosphere), many facts."""
    scenes = [scene('b1', i, scene_text('b1', i, 6) + '\n\nAnne wore a grey dress.\n\nAnne stood in the orchard.'
                    + ('\n\n' + core_text if core_text else '')) for i in range(1, 5)]
    per_scene = {}
    for item in scenes:
        own = facts_of(item, 6)
        if item.index == 1:
            dress = core_text or 'Anne wore a grey dress.'
            own += [event(item, dress, category='character_states', slot='clothing', character_ids=[ANNE]),
                    event(item, 'Anne stood in the orchard.', category='character_states', slot='location',
                          character_ids=[ANNE]),
                    event(item, 'Anne wore a grey dress.', 'Anne Shirley likes grey.', participant_ids=[ANNE])]
        per_scene[item.id] = own
    cards = {'cards': CARDS, 'by_book': {'b1': CARDS}, 'casts': {s.id: [ANNE] for s in scenes},
             'locations': {s.id: ['Green Gables'] for s in scenes}, 'corrections': 0}
    return scenes, BuiltSeries(series(scenes, per_scene), cards, None, None)


ANNOTATION = re.compile(r' \[claim=[^\n]*\]$', re.M)


def product_section(text):
    """The memory section as the product renders it: the record lines without the stand's annotations."""
    return ANNOTATION.sub('', text)


def check(*args, **kwargs):
    from continuity_bench.selection import check_input
    return check_input(*args, **kwargs)


def claims_before(built, item):
    keys = list(built.journals)
    at = keys.index(item.id)
    return candidate_claim_ids(built.journals[keys[at - 1]]) if at else set()


# ---------------------------------------------------------------- (а) K4: all memory

def test_k4_includes_every_claim_of_the_memory_before_the_scene(k1_book):
    scenes, built = k1_book
    text, ids = check(scenes[3], built, 'K4', 500)  # the budget is ignored
    assert set(ids) == claims_before(built, scenes[3]) and len(ids) == 18
    assert len(text) > 500


def test_k4_first_scene_has_no_memory(k1_book):
    scenes, built = k1_book
    text, ids = check(scenes[0], built, 'K4', None)
    assert ids == []


def test_k4_book_start_memory_cites_the_scene_of_the_previous_book():
    b1 = [scene('b1', i, scene_text('b1', i, 2)) for i in (1, 2)]
    b2 = [scene('b2', 1, scene_text('b2', 1, 2))]
    j1 = series(b1, {s.id: facts_of(s, 2) for s in b1})
    start_id = mirror.start_version_id('b2')
    last = j1[b1[-1].id]
    inherited = [e.model_copy(update={'source_version_id': start_id}) for e in last.events]
    start = MemoryJournal(schema_version=4, source_prose_ids=[start_id], events=inherited)
    j2 = series(b2, {b2[0].id: facts_of(b2[0], 1)}, starts=[start_id], start_events=inherited)
    built = BuiltSeries({**j1, **j2}, None, None, None, starts={'b2': (start, '\n'.join(e.quote for e in inherited), start_id)})
    text, ids = check(b2[0], built, 'K4', None)
    assert set(ids) == {e.claim_id for e in inherited}
    first = inherited[0]
    line = next(line for line in text.splitlines() if first.claim_id in line)
    assert 'scene=b1-001' in line and json.dumps(first.quote, ensure_ascii=False) in line


# ---------------------------------------------------------------- record lines

def test_record_line_carries_claim_scene_and_quote(k1_book):
    scenes, built = k1_book
    text, ids = check(scenes[2], built, 'K4', None)
    record = built.journals[scenes[0].id].events[0]
    line = next(line for line in text.splitlines() if record.claim_id in line)
    assert 'scene=b1-001' in line
    assert json.dumps(record.quote, ensure_ascii=False) in line


# ---------------------------------------------------------------- (б) budget as in the product

def test_k1_budget_2000(k1_book):
    scenes, built = k1_book
    full_text, full_ids = check(scenes[3], built, 'K1', None)
    assert len(full_text) > 2000
    assert len(product_section(full_text)) > 2000
    text, ids = check(scenes[3], built, 'K1', 2000)
    assert len(product_section(text)) <= 2000  # the budget is in product-section units (strategies.product)
    assert ids and set(ids) < set(full_ids)
    assert all(claim in text for claim in ids)


def test_budget_measured_on_product_section_not_annotations(k1_book):
    """The annotated text may exceed the budget; the records kept are those of the product section that fits."""
    scenes, built = k1_book
    full_text, full_ids = check(scenes[3], built, 'K1', None)
    budget = len(product_section(full_text))
    text, ids = check(scenes[3], built, 'K1', budget)
    assert len(text) > budget
    assert ids == full_ids and text == full_text
    flags = []
    _, ids = check(scenes[3], built, 'K1', budget - 1, flags=flags)
    assert ids and set(ids) < set(full_ids) and flags == []


def test_k1_budget_drops_facts_without_cast_or_plan(k1_book):
    """Product behaviour, not a stand defect: without cards no fact matches the cast, so facts fall to the FTS layer,
    and an imported scene has no plan or beats to query it (MEMORY-SELECT)."""
    scenes, built = k1_book
    _, ids = check(scenes[3], built, 'K1', 2000)
    events = {e.claim_id: e for e in built.journals[scenes[2].id].events}
    assert {events[claim].category for claim in ids} <= {'timeline', 'character_states'}


def test_budget_keeps_the_scene_core_smaller_than_budget():
    scenes, built = k2u_book()
    first = built.journals[scenes[0].id]
    core = {e.claim_id for e in first.events if e.slot}
    assert len(core) == 2
    full_text, full_ids = check(scenes[3], built, 'K2u', None)
    assert len(full_text) > 2000
    text, ids = check(scenes[3], built, 'K2u', 2000)
    cards_header = '\n\n' + label('characters', 'en') + '\n'
    assert cards_header in text  # the card text is appended outside the budget
    memory = text.split(cards_header)[0]
    assert core <= set(ids) and set(ids) < set(full_ids)
    assert len(memory) <= 2000


def test_core_overflow_gives_core_without_atmosphere_and_flag(caplog):
    huge = 'Anne wore ' + 'a dress with many ribbons and lace, ' * 70 + 'and a hat.'
    scenes, built = k2u_book(core_text=huge)
    first = built.journals[scenes[0].id]
    core = {e.claim_id for e in first.events if e.slot}
    atmosphere = {e.claim_id for e in first.events if e.participant_ids}
    flags = []
    with caplog.at_level(logging.WARNING, logger='continuity_bench.selection'):
        text, ids = check(scenes[3], built, 'K2u', 2000, flags=flags)
    assert set(ids) == core
    assert not atmosphere & set(ids)
    assert huge in text
    assert flags == ['core_overflow']
    assert any('core' in record.message.lower() and scenes[3].id in record.message for record in caplog.records)


# ---------------------------------------------------------------- (в) K2/K3 additions

def test_k3_holds_scene_plan_and_bible_and_cards():
    scenes, built = k2u_book()
    built.plans = {s.id: f'Plan of {s.id}: Anne walks to the orchard.' for s in scenes}
    built.bible = 'World: Avonlea, 1880s.'
    text, _ = check(scenes[2], built, 'K3', None)
    assert 'Scene plan: Plan of b1-003: Anne walks to the orchard.' in text.splitlines()
    assert 'World: Avonlea, 1880s.' in text
    assert 'Anne Shirley' in text.split('Plan of b1-003')[0]  # card text


def test_k2_appends_cards_but_no_plan():
    scenes, built = k2u_book()
    built.plans = {s.id: 'SHOULD NOT APPEAR' for s in scenes}
    k1_text, _ = check(scenes[2], BuiltSeries(built.journals, None, None, None), 'K1', None)
    text, _ = check(scenes[2], built, 'K2', None)
    assert 'SHOULD NOT APPEAR' not in text
    assert 'Protagonist' in text and 'Protagonist' not in k1_text


def test_unknown_config(k1_book):
    scenes, built = k1_book
    with pytest.raises(ValueError):
        check(scenes[1], built, 'K9', None)
