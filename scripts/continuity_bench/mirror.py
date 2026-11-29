"""The product's memory stage and character extraction, without a repository (task 4 of the continuity stand).

Each function mirrors one product function line by line and names it; where the product reads the repository, the
stand passes the same values in memory (domain `Story`/`Scene`, `CharacterRecord`, `StoryLocation`). The memory request
is proven byte-identical to `generation.context.build_context` by tests/continuity_bench/test_cb_inputs.py (parity tests).

Known simplifications (no repository): a scene's prose version id is a stable hash of its text (`prose_version_id`);
book-level ids (card, entry, series start) are stable hashes too, where the product uses `new_id()`; the story has no
custom memory prompt, no book structure, no flashbacks, no world bible and no memory-entities overlay.
"""
import hashlib
import json
from dataclasses import dataclass, field
from types import SimpleNamespace

from storygen.book.lineage import lineage_numbers
from storygen.book.protagonists import scene_tracked
from storygen.characters.extract import (
    SKIP_CALLS_EXHAUSTED, SKIP_CONTEXT_LIMIT, SKIP_INPUT_LIMIT, SKIP_NO_ANSWER, CatalogueCard, CatalogueLocation,
    ExtractState, SceneMeta, SceneProse, apply_group, catalogue_text, finalize, location_text, parse_extract, plan_groups,
    short_ids)
from storygen.characters.extract_accept import MARKERS, _card_payload, _Outcome
from storygen.characters.extract_plan import CATALOGUE_RESERVE_CAP, DEFAULT_GROUP_WORDS, _has_author_protagonist
from storygen.characters.models import CharacterRecord, load_characters
from storygen.characters.names import card_names, scene_match_names, scene_names
from storygen.domain import Scene as ProductScene
from storygen.domain import Story as ProductStory
from storygen.generation.context_labels import label
from storygen.generation.evidence import render_fragments
from storygen.generation.extract_context import _user_text, resolve_extractor
from storygen.generation.extract_run import CALL_FAILURES
from storygen.generation.prompts import role_prompt
from storygen.language import load_prompt
from storygen.locations import canonical, location_id, normalize, prefixes
from storygen.memory.entities import EntityResolver
from storygen.memory.journal import MemoryJournal, parse_memory_result, validate_memory_journal
from storygen.memory.projection import memory_catalog_v4
from storygen.memory.selection import narrow_catalog
from storygen.memory.series_start import inherit_journal, read_series_start, series_start_payload
from storygen.memory.story_time import comparison_scene, day_change, day_key, day_label, flashback_mode, is_flashback
from storygen.memory.wire_v4 import BIBLE_FACT_LIMIT, schema_bounds_v4
from storygen.prompt_contracts import memory_wire_version
from storygen.providers.requests import generation_request
from storygen.scene_description import name_key
from storygen.storage.locations import StoryLocation, catalogue_cards, scene_cards, scene_neighbourhood
from storygen.token_budget.service import token_estimate

from .transport import TransportError

LANGUAGE = 'en'
MEMORY_RETRIES = 2  # a reply the product parser rejects is asked again with salt 'retry1', 'retry2' (transport cache)


class MemoryOverflow(RuntimeError):
    """The memory request does not fit the memory role even with the narrowed catalog: the product refuses the scene
    (`ContextOverflow`, «Текст не обрізано») and so does the stand."""


def _hash(*parts: str, size: int = 32) -> str:
    return hashlib.sha256('\n'.join(parts).encode('utf-8')).hexdigest()[:size]


def prose_version_id(scene) -> str:
    """The prose version id of a stand scene (the product's is a random `new_id()` of 32 hex characters)."""
    return _hash('prose', scene.id, scene.text)


def start_version_id(book_key: str) -> str:
    return _hash('series_start', book_key)


# The memory role answers with the strict wire v5 schema, as the product does by default. Wire v4 used keys per thread
# and character, and Anthropic refused that schema ("compiled grammar is too large", issue #365); the stand then ran
# the memory role in «JSON за промптом». Wire v5 keeps the schema shape fixed, so the stand is back on `json_schema`.
MEMORY_RESPONSE_MODE = 'json_schema'


def memory_role(provider):
    """The product's default memory role (`manuscript_import.default_memory_role`) with the stand's provider in
    MEMORY_RESPONSE_MODE (a mode the author can pick for the memory role in the product)."""
    from storygen.application.manuscript_import import default_memory_role
    return default_memory_role().model_copy(
        update={'provider': provider.model_copy(update={'response_mode': MEMORY_RESPONSE_MODE})})


def same_endpoint(a, b) -> bool:
    """Two provider settings that differ at most in `response_mode`: the same model, key and endpoint."""
    return a.model_copy(update={'response_mode': b.response_mode}) == b


@dataclass
class BookState:
    """What `build_context` reads from the repository for one book (one product story)."""
    story: ProductStory
    scenes: list[ProductScene]
    cards: list[CharacterRecord] = field(default_factory=list)
    locations: dict[str, StoryLocation] = field(default_factory=dict)


def product_book(book, scenes) -> BookState:
    story = ProductStory(id=book.key, title=(book.title or book.key)[:300], language=LANGUAGE)
    items = [ProductScene(id=s.id, story_id=book.key, position=i, title=(s.title or f'Scene {i + 1}')[:300],
                          heads={'prose': prose_version_id(s)}) for i, s in enumerate(scenes)]
    return BookState(story, items)


# ---------------------------------------------------------------- memory request (build_context, stage 'memory')

@dataclass(frozen=True)
class MemoryRequest:
    system: str
    user: str
    fragments: dict
    narrowed: bool


def memory_request(role, book: BookState, scene: ProductScene, past: MemoryJournal, prose_text: str,
                   source_numbers: dict[str, int]) -> MemoryRequest:
    """`generation.context.build_context(repo, scene_id, 'memory', role)` → (system_text, user_text, fragments), with the
    overflow step of `_finish_context` (MEMORY-SELECT-S07 narrowing; still too big → MemoryOverflow). `source_numbers`:
    scene number of each source of `past` (`series_start.source_number`: 0 for the start snapshot)."""
    story, scenes, cards = book.story, book.scenes, book.cards
    language = story.language
    prose_id = scene.heads['prose']
    expected = past.source_prose_ids + [prose_id]
    wire = memory_wire_version(None)  # the built-in prompt (`validate_role_prompt` is None without a custom prompt)
    everyone = scene_tracked(story, cards, scenes, scene)
    bible = bool(story.series_bible)
    flashback = is_flashback(scene) or bible
    simple = flashback and not bible and flashback_mode(story, scenes) == 'simple'
    tracked = [] if flashback else [cid for cid in everyone if cid in scene.character_ids]
    changed = {cid: day_change(scenes, scene, cid, story) for cid in tracked}
    names = scene_names(cards, scenes, scene)
    match_names = scene_match_names(cards, scenes, scene)
    dump = lambda value: json.dumps(value, ensure_ascii=False, separators=(',', ':'))  # noqa: E731
    location_cards = book.locations
    places = scene_cards(location_cards, scene.location_ids)
    # LOCATION-DETAILS: the setting instruction rides on the header line, not for flashbacks and bible scenes.
    v5 = '_v5' if wire == 5 else ''  # as build_context: wire v5 instructions name entity_ids
    place_head = label('allowed_location_ids' + v5, language) + ('' if flashback else ' ' + label('place_setting_rule' + v5, language))
    place_section = [place_head + '\n' + dump({id: location_cards[id].path for id in places})] if places else []
    participants = {card.id: names.get(card.id, card.name) for card in cards}
    participant_section = [label('allowed_participant_ids' + v5, language) + '\n' + dump(participants)] if participants else []

    def catalog_sections(keep=None):
        catalog = memory_catalog_v4(past, tracked, names, all_tracked=everyone, keep=keep)
        parts = json.loads(catalog)
        bounds = schema_bounds_v4(past, prose_text, scene.character_ids, everyone, changed, keep=keep, flashback=flashback,
                                  fact_limit=BIBLE_FACT_LIMIT if bible else None, location_ids=places,
                                  participant_ids=list(participants))
        return catalog, parts, bounds, stage_sections(parts)

    def stage_sections(parts):
        if bible:
            raise NotImplementedError('world bible stories are not built by the stand')
        sections = [] if simple else [
            label('memory_core', language) + '\n' + dump({'names': parts['names'], 'core': parts['core']}),
            label('memory_threads', language) + '\n' + dump(parts['threads']),
            label('memory_claims', language) + '\n' + dump({'mutable': parts['mutable'], 'immutable': parts['immutable']})]
        for cid in tracked:
            if changed[cid]:
                sections.append(label('day_changed', language, before=day_label(day_key(comparison_scene(scenes, scene, cid, story)), language),
                                      after=day_label(day_key(scene), language), name=parts['names'][cid]))
        sections += [label('allowed_ids', language) + '\n' + json.dumps(scene.character_ids, ensure_ascii=False),
                     *place_section, *participant_section,
                     label('prose_fragments', language, id=prose_id) + '\n' + render_fragments(prose_text)]
        return sections

    _, _, bounds, sections = catalog_sections()
    fragments = {'previous_memory': past.model_dump_json(), 'expected_source_prose_ids': json.dumps(expected),
                 'memory_allowed_character_ids': json.dumps(scene.character_ids), 'memory_wire_version': str(wire),
                 'memory_schema_bounds': json.dumps(bounds, ensure_ascii=False),
                 'memory_tracked': json.dumps(tracked, ensure_ascii=False)}
    system = role_prompt('memory', role, language)  # `stage_system_text`: no rating text for the memory stage

    def fits(parts) -> bool:  # `_finish_context.fits`, tokens by the same estimator (no stored token profiles)
        user = '\n\n'.join(parts)
        body = generation_request('memory', role, system, user, fragments)
        tokens = token_estimate(None, role.provider.provider, role.provider.base_url, body)['input_tokens']
        return tokens <= role.context_tokens - role.max_output_tokens and len(system) + len(user) <= role.max_input_chars

    narrowed = False
    if not fits(sections) and not simple:
        place = frozenset(scene_neighbourhood(location_cards, scene.location_ids)) if scene.location_ids else frozenset()
        entities = EntityResolver(story.memory_entities, frozenset(card.id for card in cards),
                                  {c.id: c.merged_into for c in location_cards.values()})
        narrow = narrow_catalog(past, scene.character_ids, everyone, match_names, prose_text, scene.position + 1,
                                {id: source_numbers[id] for id in past.source_prose_ids}, lineage_numbers(story, scenes, scene),
                                place=place, entities=entities)
        _, _, small_bounds, sections = catalog_sections(set(narrow.keep))
        fragments['memory_schema_bounds'] = json.dumps(small_bounds, ensure_ascii=False)
        narrowed = True
    if not fits(sections):
        raise MemoryOverflow(f'memory request of scene {scene.id} does not fit the memory role '
                             f'(max_input_chars={role.max_input_chars}, context_tokens={role.context_tokens})')
    return MemoryRequest(system, '\n\n'.join(sections), fragments, narrowed)


def parse_answer(role, request: MemoryRequest, past: MemoryJournal, sources: dict[str, str], text: str, scene_id: str,
                 prose_text: str, prose_id: str) -> MemoryJournal:
    """`generation.stages` (stage 'memory'): parse the reply against the captured bounds, then validate the journal."""
    fragments = request.fragments
    journal = parse_memory_result(text, past, prose_id, prose_text, role.memory_mode,
                                  json.loads(fragments.get('memory_allowed_character_ids', '[]')), warnings=[],
                                  wire_version=int(fragments.get('memory_wire_version', '2')),
                                  bounds=json.loads(fragments['memory_schema_bounds']) if fragments.get('memory_wire_version') in ('4', '5') else None,
                                  scene_id=scene_id)
    validate_memory_journal(journal, {**sources, prose_id: prose_text}, past)
    return journal


def series_start(journal: MemoryJournal, texts: dict[str, str], start_id: str) -> tuple[MemoryJournal, str]:
    """SERIES-001: the start snapshot of the next book from the last memory of the previous one (`storage.series._snapshot`
    with one source book: `inherit_journal` → payload → `read_series_start`). Returns (journal, source text)."""
    text, inherited = inherit_journal(journal, texts)
    data = read_series_start(series_start_payload(text, inherited, {}), start_id)
    return data.journal, data.text


# ---------------------------------------------------------------- character extraction (R-51)

def _extract_request(role, extractor, language, state, group, scene_numbers, reserve_chars=None):
    """`generation.extract_context.build_extract_context`: (system, user, narrowed settings) or the skip reason."""
    short_by_scene = {scene_id: short for short, scene_id in scene_numbers.items()}
    if reserve_chars is not None:
        catalogue = {'uk': 'а', 'en': 'a'}.get(language, 'a') * reserve_chars
        locations = location_text(ExtractState(), language)
    else:
        catalogue, locations = catalogue_text(state, language), location_text(state, language)
    system = load_prompt('character_extract_v2', language)
    user = _user_text(language, catalogue, locations, group, short_by_scene)
    body = generation_request('character_extract', extractor, system, user, {})
    if len(json.dumps(body, ensure_ascii=False, separators=(',', ':'))) > extractor.max_input_chars:
        return SKIP_INPUT_LIMIT
    prediction = token_estimate(None, extractor.provider.provider, extractor.provider.base_url, body)
    room = extractor.context_tokens - prediction['input_tokens']
    if room < role.max_output_tokens:
        return SKIP_CONTEXT_LIMIT
    narrowed = extractor.model_copy(update={'max_output_tokens': min(extractor.max_output_tokens, room)})
    return system, user, narrowed


def extract_book(transport, role, book: BookState, prose: dict[str, str], stats: dict,
                 group_words: int = DEFAULT_GROUP_WORDS) -> dict:
    """One `character_extract` run over a book (`characters.extract_plan.extract_plan` + `generation.extract_run._start`,
    `execute`, `publish`): the proposal of `characters.extract.finalize`. The catalogue starts with the book's cards and
    locations (`existing`), as after the series snapshot copied the previous book's cards."""
    language = book.story.language
    extractor = resolve_extractor({'memory': role})
    items = [SceneProse(s.id, s.heads['prose'], prose[s.id]) for s in book.scenes]
    by_id = {item.scene_id: item for item in items}
    plan_state = ExtractState(scene_order=[item.scene_id for item in items])
    reserve = min(int(0.05 * extractor.max_input_chars), CATALOGUE_RESERVE_CAP)
    why = {}

    def fits(ids):
        group = [by_id[scene_id] for scene_id in ids]
        _, scene_numbers = short_ids(plan_state, ids)
        built = _extract_request(role, extractor, language, plan_state, group, scene_numbers, reserve_chars=reserve)
        if isinstance(built, str) and len(ids) == 1:
            why[ids[0]] = built
        return not isinstance(built, str)

    groups, unfit = plan_groups([(item.scene_id, len(item.text.split()), len(item.text)) for item in items], group_words, fits)
    unfit = [(scene_id, why.get(scene_id, reason)) for scene_id, reason in unfit]
    order = [scene_id for group in groups for scene_id in group]
    state = ExtractState(
        catalogue=[CatalogueCard(ref=card.id, name=card.name, names=card_names(card), existing=True) for card in book.cards],
        locations=[CatalogueLocation(ref=card.id, path=card.path, existing=True) for card in catalogue_cards(book.locations)],
        glued=list(book.story.location_glues), skipped=list(unfit), scene_order=order)
    calls_bound = 2 * len(groups) + 2
    pending = [list(group) for group in groups]
    retried = False
    while pending:
        if state.calls >= calls_bound:
            state.skipped += [(scene_id, SKIP_CALLS_EXHAUSTED) for group in pending for scene_id in group]
            break
        ids = pending[0]
        group = [by_id[scene_id] for scene_id in ids]
        card_numbers, scene_numbers = short_ids(state, ids)
        built = _extract_request(role, extractor, language, state, group, scene_numbers)
        if isinstance(built, str):  # the catalogue grew: halve before the call, skip a single scene
            if len(ids) > 1:
                pending[0:1] = [ids[:len(ids) // 2], ids[len(ids) // 2:]]
            else:
                state.skipped.append((ids[0], built))
                pending.pop(0)
            retried = False
            continue
        system, user, narrowed = built
        state.calls += 1
        failure = None
        try:
            text = transport.call('character_extract', system, user, None, f'extract:{book.story.id}:{ids[0]}',
                                  fragments={}, salt='retry1' if retried else '', settings=narrowed)
        except TransportError as exc:
            if exc.category not in CALL_FAILURES:
                raise
            failure = exc.category
        else:
            try:
                response = parse_extract(text)
            except ValueError:  # `stages.py`: a malformed answer is a 'protocol' failure
                failure = 'protocol'
        if failure is None:
            state = apply_group(state, response, group, scene_numbers=scene_numbers, card_numbers=card_numbers)
            pending.pop(0)
            retried = False
            continue
        stats['extract_failures'] = stats.get('extract_failures', 0) + 1
        if not retried:
            retried = True
        elif len(ids) > 1:
            pending[0:1] = [ids[:len(ids) // 2], ids[len(ids) // 2:]]
            retried = False
        else:
            state.skipped.append((ids[0], SKIP_NO_ANSWER))
            pending.pop(0)
            retried = False
    unread = {scene_id for scene_id, _ in state.skipped}
    read = [scene_id for scene_id in state.scene_order if scene_id not in unread]
    scenes = {s.id: s for s in book.scenes}
    merged = {card.id: card.merged_into for card in book.locations.values()}
    # Author prose, no plan: every read scene may take a cast and model places (`extract_run.publish`).
    meta = {scene_id: SceneMeta(scene_id, True, list(scenes[scene_id].character_ids),
                                scenes[scene_id].location_source == 'model' or not scenes[scene_id].location_ids,
                                list(dict.fromkeys(canonical(merged, id) for id in scenes[scene_id].location_ids)))
            for scene_id in read}
    place_ids = {item.ref: canonical(merged, item.ref if item.existing else
                                     location_id(book.story.id, normalize(item.path.split('/')))) for item in state.locations}
    proposal = finalize(state, meta, _has_author_protagonist(book.cards), place_ids)
    proposal['source'] = {'scenes': {item.scene_id: {'version_id': item.version_id} for item in items if item.scene_id in read}}
    stats['extract_calls'] = stats.get('extract_calls', 0) + state.calls
    stats['extract_skipped'] = stats.get('extract_skipped', 0) + len(state.skipped)
    return proposal


def accept_all(book: BookState, proposal: dict) -> None:
    """`characters.extract_accept._accept` with the dialog's default choice: every card, the suggested names, the
    protagonist when offered, every cast, the suggested places. Ids are stable hashes instead of `new_id()`."""
    language = book.story.language
    view = SimpleNamespace(scenes={s.id: s for s in book.scenes})
    chosen_cards = {card['key']: [n['name'] for n in card['other_names'] if n['suggested']] for card in proposal['cards']}
    chosen_updates = {item['card_id']: [n['name'] for n in item['names'] if n['suggested']] for item in proposal['name_updates']}
    payload, new = _card_payload(view, proposal, chosen_cards, chosen_updates, proposal['protagonist'] is not None,
                                 MARKERS[language], book.cards, _Outcome())
    refs = {card.id: card.id for card in book.cards}
    if payload is not None:
        for card in payload:
            card.setdefault('schema_version', 2)  # `characters.service._normalize`
            if card.get('id') is None:
                card['id'] = 'card_' + _hash(book.story.id, card['name'], size=16)
            for index, entry in enumerate(card['entries']):
                if entry.get('id') is None:
                    entry['id'] = 'entry_' + _hash(card['id'], str(index), entry['text'], size=16)
        by_key = {key: next(card['id'] for card in payload if card is value) for key, value in new.items()}
        book.cards = load_characters(json.dumps(payload, ensure_ascii=False))
        refs.update({card.id: card.id for card in book.cards} | by_key)
    scenes = {s.id: s for s in book.scenes}
    for item in proposal['casts']:  # `_cast_plan` + `apply_cast_in_transaction(..., 'add')`
        scene = scenes[item['scene_id']]
        ids = [refs[ref] for ref in item['participants'] if ref in refs]
        missing = [id for id in dict.fromkeys(ids) if id not in scene.character_ids]
        scene.character_ids = scene.character_ids + missing
    for item in proposal['locations']:  # `_apply_places` + `storage.locations.apply_places_in_transaction`
        scene = scenes[item['scene_id']]
        paths = [place['path'] for place in item['places'] if place['suggested']]
        merged = {card.id: card.merged_into for card in book.locations.values()}
        held = {canonical(merged, id) for id in scene.location_ids}
        new_paths = []
        for path in paths:
            parts = tuple(part.strip() for part in path.split('/') if part.strip())
            card = canonical(merged, location_id(book.story.id, normalize(parts)))
            if card not in held:
                held.add(card)
                new_paths.append(parts)
        if new_paths:
            scene.location_ids = list(dict.fromkeys([*scene.location_ids, *_ensure_locations(book, new_paths)]))
            scene.location_source = 'model'


def _ensure_locations(book: BookState, paths) -> list[str]:
    """`storage.locations.ensure_locations` over the in-memory cards of the book."""
    leaves = []
    for parts in paths:
        parent = None
        for prefix in prefixes(parts):
            key = normalize(prefix)
            id = location_id(book.story.id, key)
            if id not in book.locations:
                book.locations[id] = StoryLocation(id=id, story_id=book.story.id, path=' / '.join(prefix), key=key,
                                                   parent_id=parent, created_at='1970-01-01T00:00:00+00:00')
            parent = id
        leaves.append(parent)
    return leaves


def carry_cards(cards: list[CharacterRecord]) -> list[CharacterRecord]:
    """The next book's copy of the cards (`storage.series._copy_cards`): same ids, «from scene» entries become timeless."""
    copied = []
    for card in cards:
        data = json.loads(card.model_dump_json())
        for entry in data['entries']:
            if entry['availability'] == 'from_scene':
                entry['availability'], entry['available_from_scene_id'] = 'timeless', None
        copied.append(data)
    return load_characters(json.dumps(copied, ensure_ascii=False))


# ---------------------------------------------------------------- K2: the author's corrections by the cast file

def correct_cards(book: BookState, cast: dict) -> int:
    """Corrections of the accepted cards by `cast-<series>.json` ({"characters": [{"name", "aliases": [...]}]}): cards
    sharing any name of one entry are merged into the first (its names and entries kept, casts remapped), the card takes
    the canonical name (the old one stays an other name), missing aliases are added. Returns the number of corrections:
    one per merged card, per rename and per added alias."""
    marker = MARKERS[book.story.language]['other_names']
    cards = [json.loads(card.model_dump_json()) for card in book.cards]
    records = {card.id: card for card in book.cards}
    corrections = 0
    for item in cast.get('characters', []):
        wanted = [item['name'], *item.get('aliases', [])]
        keys = {name_key(name) for name in wanted}
        matches = [card for card in cards if any(name_key(n) in keys for n in card_names(records[card['id']]))]
        if not matches:
            continue
        target = matches[0]
        known = list(card_names(records[target['id']]))
        for other in matches[1:]:
            known += [n for n in card_names(records[other['id']]) if name_key(n) not in {name_key(k) for k in known}]
            marked = any(_protagonist_entry(e) for e in target['entries'])  # one protagonist marker per card
            target['entries'] += [e for e in other['entries'] if not (marked and _protagonist_entry(e))]
            cards.remove(other)
            for scene in book.scenes:
                scene.character_ids = list(dict.fromkeys(target['id'] if id == other['id'] else id for id in scene.character_ids))
            corrections += 1
        if target['name'] != item['name']:
            target['name'] = item['name']
            corrections += 1
        names = {name_key(item['name'])}
        extra = []
        for name in known + wanted:
            if name_key(name) not in names:
                names.add(name_key(name))
                extra.append(name)
        added = [name for name in item.get('aliases', []) if name_key(name) not in {name_key(k) for k in known}]
        corrections += len(added)
        target['entries'] = [e for e in target['entries'] if not _names_entry(e)]
        if extra:
            text = marker.format(', '.join(extra))
            target['entries'].append({'id': 'entry_' + _hash(target['id'], 'names', text, size=16), 'text': text,
                                      'availability': 'timeless', 'available_from_scene_id': None, 'origin': 'author',
                                      'sources': []})
        records = {card['id']: record for card in cards for record in load_characters(json.dumps([card], ensure_ascii=False))}
    book.cards = load_characters(json.dumps(cards, ensure_ascii=False))
    return corrections


def _names_entry(entry: dict) -> bool:
    from storygen.characters.names import OTHER_NAMES, plain_line
    return any(OTHER_NAMES.match(plain_line(line)) for line in entry['text'].splitlines())


def _protagonist_entry(entry: dict) -> bool:
    from storygen.characters.acquaintance import is_protagonist_line
    return any(is_protagonist_line(line) for line in entry['text'].splitlines())
