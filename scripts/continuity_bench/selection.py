"""Memory text the continuity check receives for one scene (task 5 of the continuity stand).

The check reads the prose of a scene against the memory accumulated BEFORE it, selected as the product selects memory
for the writing stages of that scene (MEMORY-SELECT): `generation.context.build_context` → `selection_input()` →
`memory_items` + MEMORY-ENTITIES overlay → `SelectionInput` → `select_memory` under the largest char budget found by the
product's binary search (`_select_memory_section`, as `scripts/memory_bench/strategies.py::product` mirrors it).

The budget is in product-section characters (not the token estimate of a whole request): the full projection when it
fits, otherwise the selection whose product rendering fits `char_budget`. Only then is every chosen record line
annotated as the product line plus `[claim=…; scene=…; quote="…"]`, so the checker can cite the fact place (scene id +
verbatim quote); the annotated text is longer than the budget, the records kept are the product's. `CoreOverflow` (the core alone does not fit) returns the core without
the atmosphere, a warning in the log and `'core_overflow'` in `flags`.

- K1, K2, K2u, K3: selection under `char_budget` (None = the full projection).
- K4: all memory, no budget.
- K2/K2u/K3 append the scene's card text (`characters.projection.project_characters`); K3 also the scene plan and the
  series bible. These additions are outside the budget.

Known simplifications (no repository): no hidden/forwarded claims, no memory summaries, no author kind overrides, no
memory-entities marks; the FTS query is the stand's scene plan for K3 and empty otherwise (the stand scenes have no beats).
"""
import json
import logging
import math
import re
from collections import Counter
from dataclasses import replace

from storygen.book.lineage import lineage_numbers, previous_scenes
from storygen.book.protagonists import scene_tracked
from storygen.characters.models import load_characters
from storygen.characters.names import scene_match_names, scene_names
from storygen.characters.projection import project_characters
from storygen.domain import Scene as ProductScene
from storygen.domain import Story as ProductStory
from storygen.generation.context import SELECTION_STEPS
from storygen.generation.context_labels import label
from storygen.memory.entities import EntityResolver
from storygen.memory.journal import MemoryJournal
from storygen.memory.projection import candidate_events, memory_items, render_memory
from storygen.memory.selection import CoreOverflow, SelectionInput, classify, minimal_chars, select_memory, timeline_note
from storygen.memory.story_time import day_key
from storygen.storage.locations import scene_neighbourhood

from . import mirror
from .corpus import Scene
from .inputs import CARD_CONFIGS, CONFIGS, BuiltSeries

log = logging.getLogger(__name__)
CORE_OVERFLOW = 'core_overflow'
PLAN_LABEL = 'Scene plan: '
BIBLE_LABEL = 'Series bible:'


class _Book:
    """One book of the built series as `build_context` reads it for a scene: product story, scenes with casts and
    places, cards, location cards; plus the stand's maps from prose versions back to stand scene ids."""

    def __init__(self, built: BuiltSeries, scene: Scene):
        self.start_ids = {start[2] for start in built.starts.values()}
        keys = list(built.journals)
        if scene.id not in built.journals:
            raise KeyError(f'scene {scene.id} is not in the built series')
        number = lambda key: sum(1 for id in built.journals[key].source_prose_ids if id not in self.start_ids)  # noqa: E731
        at = keys.index(scene.id)
        first = at - number(scene.id) + 1
        last = at + 1
        while last < len(keys) and number(keys[last]) == number(keys[last - 1]) + 1:
            last += 1
        self.keys = keys[first:last]
        self.story = ProductStory(id=scene.book, title=scene.book[:300], language=mirror.LANGUAGE)
        cards = built.cards or {}
        self.cards = load_characters(json.dumps(cards['by_book'][scene.book], ensure_ascii=False)) if cards else []
        self.scenes = [ProductScene(id=key, story_id=scene.book, position=i, title=f'Scene {i + 1}',
                                    heads={'prose': built.journals[key].source_prose_ids[-1]},
                                    character_ids=list(cards.get('casts', {}).get(key, [])))
                       for i, key in enumerate(self.keys)]
        state = mirror.BookState(self.story, self.scenes, self.cards)
        for item in self.scenes:
            paths = cards.get('locations', {}).get(item.id, [])
            if paths:
                item.location_ids = mirror._ensure_locations(state, [path.split(' / ') for path in paths])
        self.locations = state.locations
        self.scene = self.scenes[self.keys.index(scene.id)]


def _past(built: BuiltSeries, scene: Scene, book: _Book) -> MemoryJournal:
    """Memory before the scene: the journal of the previous scene of the book, the book start snapshot for the first
    scene of book 2+, empty for the very first scene."""
    before = built.journals[scene.id].source_prose_ids[:-1]
    if not before:
        return MemoryJournal()
    start = built.starts.get(scene.book)
    if start is not None and before == [start[2]]:
        return start[0]
    previous = built.journals[book.keys[book.keys.index(scene.id) - 1]]
    if previous.source_prose_ids != before:
        raise ValueError(f'memory before scene {scene.id} does not match the previous journal')
    return previous


def _origins(built: BuiltSeries) -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    """prose version id -> stand scene id; event id -> stand scene whose prose holds its quote; quote -> first such scene.
    Inherited records keep their event ids across the series start snapshot, so they map back to the original scene."""
    prose, by_event, by_quote = {}, {}, {}
    for key, journal in built.journals.items():
        own = journal.source_prose_ids[-1]
        prose[own] = key
        for event in journal.events:
            if (event.evidence_version_id or event.source_version_id) == own:
                by_event.setdefault(event.event_id, key)
                if event.quote is not None:
                    by_quote.setdefault(event.quote, key)
    return prose, by_event, by_quote


def _annotate(items, past: MemoryJournal, built: BuiltSeries, scene: Scene) -> list:
    events = candidate_events(past)
    prose, by_event, by_quote = _origins(built)
    annotated = []
    for item in items:
        event = events[item.claim_id]
        source = event.evidence_version_id or event.source_version_id
        where = prose.get(source) or by_event.get(event.event_id) or by_quote.get(event.quote) or f'{scene.book}:start'
        quote = json.dumps(event.quote, ensure_ascii=False) if event.quote is not None else 'none (author record)'
        annotated.append(replace(item, line=f'{item.line} [claim={item.claim_id}; scene={where}; quote={quote}]'))
    return annotated


def _render(annotated, chosen, inp: SelectionInput, note=None) -> str:
    return render_memory([item for item in annotated if item.claim_id in chosen], list(inp.tracked), dict(inp.names),
                         timeline_note=note, language=inp.language)


def _select(inp: SelectionInput, annotated, char_budget: int | None, scene_id: str, flags: list | None) -> tuple[str, list[str]]:
    text, ids, _ = _select_noted(inp, annotated, char_budget, scene_id, flags)
    return text, ids


def _select_noted(inp: SelectionInput, annotated, char_budget: int | None, scene_id: str,
                  flags: list | None) -> tuple[str, list[str], str | None]:
    """`strategies.product` / `_select_memory_section` with a char measure: the full product section while it fits,
    otherwise the largest product char budget (binary search, at most SELECTION_STEPS steps) whose product section
    (`select_memory(...).text`) fits `char_budget`. Only the chosen records are then rendered with annotations, so the
    returned text may be longer than `char_budget`; the records kept are exactly the product's."""
    every = [item.claim_id for item in inp.items]
    full = render_memory(list(inp.items), list(inp.tracked), dict(inp.names), language=inp.language)
    if char_budget is None or len(full) <= char_budget:
        return _render(annotated, set(every), inp), every, None
    low, high = minimal_chars(inp), len(full) - 1
    try:
        best = select_memory(inp, low) if low <= high else None
    except CoreOverflow:
        best = None
    if best is None or len(best.text) > char_budget:
        layers = classify(inp)
        core = {item.claim_id for item in layers['core']}
        note = timeline_note(layers['timeline'] + layers['past'], inp.language)
        needed = len(render_memory(layers['core'], list(inp.tracked), dict(inp.names), timeline_note=note, language=inp.language))
        log.warning('memory core overflow in scene %s: the core needs %d characters, budget %d; core only, no atmosphere',
                    scene_id, needed, char_budget)
        if flags is not None:
            flags.append(CORE_OVERFLOW)
        return _render(annotated, core, inp, note), [claim for claim in every if claim in core], note
    steps = 0
    while low < high and steps < SELECTION_STEPS:
        middle, steps = (low + high + 1) // 2, steps + 1
        sel = select_memory(inp, middle)
        if len(sel.text) <= char_budget:
            low, best = middle, sel
        else:
            high = middle - 1
    text = _render(annotated, set(best.selected_claim_ids), inp, best.timeline_note)
    log.debug('scene %s: product section %d characters, annotated %d (budget %d)', scene_id, len(best.text), len(text), char_budget)
    return text, list(best.selected_claim_ids), best.timeline_note


_STOP = frozenset('''the and that with this from have had has was were been being they them their there then than what
when which while into onto upon your yours about after again before because could would should shall will just also
very said says only some such more most other over under same each much many like even ever never once here where whose
whom she her hers his him himself herself itself our ours out off for not but are its who how all any can did does done
one two three may might must well still yet too own made make makes'''.split())
_WORD = re.compile(r"[A-Za-z][A-Za-z'’-]+")


def _words(text: str) -> list[str]:
    return [w.lower().strip("'’-") for w in _WORD.findall(text or '') if len(w) > 3 and w.lower() not in _STOP]


def lexical_rank(items, scene_text: str) -> list:
    """Memory items by idf-weighted overlap of their words with the scene text (words over 3 letters, no stop words;
    idf over `items`); ties by claim id (spec 2026-11-30-fact-selection-run)."""
    docs = {i.claim_id: set(_words(i.text)) for i in items}
    df = Counter(w for ws in docs.values() for w in ws)
    n = max(len(docs), 1)
    scene = set(_words(scene_text))

    def score(item) -> float:
        return sum(math.log(1 + n / df[w]) for w in docs[item.claim_id] if w in scene)

    return sorted(items, key=lambda i: (-score(i), i.claim_id))


def _base_claims(base: BuiltSeries, scene: Scene) -> set[str]:
    """Claim ids of the K1 memory before `scene` (the records K1f shares with K1)."""
    return set(candidate_events(_past(base, scene, _Book(base, scene))))


def _inputs(scene: Scene, built: BuiltSeries, config: str):
    """The selection input of checking `scene` on `built`: (book, SelectionInput, annotated items)."""
    book = _Book(built, scene)
    past = _past(built, scene, book)
    item, story, scenes = book.scene, book.story, book.scenes
    language = mirror.LANGUAGE
    previous = previous_scenes(story, scenes, item)
    numbers, n = {}, 0
    for id in past.source_prose_ids:  # `series_start.source_number`: 0 for the start snapshot, else scene number
        if id in book.start_ids:
            numbers[id] = 0
        else:
            n += 1
            numbers[id] = n
    tracked = scene_tracked(story, book.cards, scenes, item)
    names = scene_names(book.cards, scenes, item)
    place = frozenset(scene_neighbourhood(book.locations, item.location_ids)) if item.location_ids else frozenset()
    items, _ = memory_items(past, item.character_ids, numbers, tracked=tracked, names=names, language=language,
                            scene_day=day_key(item), source_days={s.position + 1: day_key(s) for s in previous}, place=place)
    items = EntityResolver(story.memory_entities, frozenset(card.id for card in book.cards),
                           {c.id: c.merged_into for c in book.locations.values()}).items(items)
    plan = (built.plans or {}).get(scene.id) if config == 'K3' else None
    inp = SelectionInput(tuple(items), item.id, item.position + 1, tuple(item.character_ids), tuple(tracked), names,
                         plan or '', {}, day_key(item), {s.position + 1: day_key(s) for s in previous}, language, (), (),
                         # product `story_match_names` = `scene_match_names` over the story cards: same result without a repo
                         lineage_numbers(story, scenes, item), scene_match_names(book.cards, scenes, item), place)
    return book, inp, _annotate(items, past, built, scene)


def pass_candidates(scene: Scene, built: BuiltSeries, base: BuiltSeries) -> list[tuple[str, str]]:
    """(claim id, text) of the K1f pass facts before `scene` — the K1f check items outside the K1 memory of `base` —
    in the stand's lexical order (spec 2026-12-01-record-search-run: the domain of a --fact-rank-file list)."""
    _, inp, _ = _inputs(scene, built, 'K1f')
    shared = _base_claims(base, scene)
    return [(i.claim_id, i.text) for i in lexical_rank([i for i in inp.items if i.claim_id not in shared], scene.text)]


def check_input(scene: Scene, built: BuiltSeries, config: str, char_budget: int | None, *,
                flags: list | None = None, fact_select: tuple | None = None) -> tuple[str, list[str]]:
    """Memory text for checking `scene` and the claim ids it includes (see the module docstring). `fact_select`
    (K1f only): (N, the K1 built series of the same arm[, order]) — the K1 records go through the K1 selection, and
    only N pass facts are added: the nearest to the scene text, or the first N of `order`, which must be a
    permutation of the pass facts' claim ids (`pass_candidates`)."""
    if config not in CONFIGS:
        raise ValueError(f'unknown config {config}')
    book, inp, annotated = _inputs(scene, built, config)
    if fact_select is not None and config == 'K1f':
        top, base, *rest = fact_select
        order = rest[0] if rest else None
        if isinstance(order, dict):  # a --fact-rank-file arm: scene id -> order
            if scene.id not in order:
                raise ValueError(f'the fact order of {scene.id} is missing')
            order = order[scene.id]
            if not isinstance(order, list) or not all(isinstance(c, str) for c in order):
                raise ValueError(f'the fact order of {scene.id} is not a list of claim ids (not a permutation)')
        shared = _base_claims(base, scene)
        k1_inp = replace(inp, items=tuple(i for i in inp.items if i.claim_id in shared))
        _, k1_ids, note = _select_noted(k1_inp, [a for a in annotated if a.claim_id in shared], char_budget, scene.id,
                                        flags)
        rest_items = [i for i in inp.items if i.claim_id not in shared]
        if order is None:
            picked = {i.claim_id for i in lexical_rank(rest_items, scene.text)[:top]}
        else:
            if len(order) != len(set(order)) or set(order) != {i.claim_id for i in rest_items}:
                raise ValueError(f'the fact order of {scene.id} is not a permutation of its {len(rest_items)} pass facts')
            picked = set(order[:top])
        keep = set(k1_ids) | picked
        ids = [i.claim_id for i in inp.items if i.claim_id in keep]
        text = _render(annotated, keep, inp, note)  # the K1 selection's omitted-timeline note stays
    else:
        text, ids = _select(inp, annotated, None if config == 'K4' else char_budget, scene.id, flags)
    parts = [text]
    if config in CARD_CONFIGS and book.cards:
        projection = project_characters(book.cards, book.scenes, book.scene.id, mirror.LANGUAGE)
        if projection.text:
            parts.append(label('characters', mirror.LANGUAGE) + '\n' + projection.text)
    if config == 'K3':
        plan = (built.plans or {}).get(scene.id)
        if plan:
            parts.append(PLAN_LABEL + plan)
        if built.bible:
            parts.append(BIBLE_LABEL + '\n' + built.bible)
    return '\n\n'.join(parts), ids
