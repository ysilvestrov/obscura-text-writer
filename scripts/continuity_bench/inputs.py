"""Inputs K1–K4 of the continuity stand (brief 5.2): per-scene memory built by the product memory stage, cards by the
product character extraction, scene plans and the series bible, reference facts of the patches.

- K1: memory scene by scene (`mirror.memory_request` = `build_context` stage 'memory'); between books the start snapshot
  (`series_start.inherit_journal`, SERIES-001).
- K2u: cards first (`character_extract` run per book, accepted with the dialog defaults), then memory as K1 with the
  cast, protagonist and places the cards give.
- K2: as K2u with the cards corrected by `cast-<series>.json` before the memory of each book.
- K3: K2 + a plan of every scene (stand prompt `prompts/scene_plan_en_v1.txt`) + the series bible.
- K4: K1 + one `facts` record per patch (text and quote = `fact_quote`) in the memory of the scene holding it and every
  later one. K4 sends exactly the K1 requests: the records are an overlay kept in step with the K1 journal.
- K1f: K1 + the `facts.add` records of the stable-facts pass of PR #373 (`fact_pass`) on a second transport (its own
  model), one pass per scene over the overlay memory, so the pass sees its own earlier facts. The K1 requests are
  sent unchanged; a pass answer rejected after the retries or cut leaves the scene without pass records
  (`stats['pass_failed']`).

The result is pickled to ROOT/built/<series>-<config>-<hash>.pkl; a repeat with the same inputs calls no model.
"""
import hashlib
import json
import os
import pickle
from dataclasses import asdict, dataclass, field
from pathlib import Path

from storygen.generation.prompts import role_prompt
from storygen.language import load_prompt
from storygen.memory.journal import MemoryEvent, MemoryJournal, stable_id, validate_memory_journal

from . import fact_pass, mirror
from .transport import TransportError
from .corpus import ROOT, Book, Scene
from .patches import Patch, _normalize_map, locate, normalize

CONFIGS = ('K1', 'K2', 'K2u', 'K3', 'K4', 'K1f')
OVERLAY_CONFIGS = ('K4', 'K1f')
MEMORY_FAILURE = ('stop', 'keep-past')  # a memory answer rejected after the retries: stop the build, or keep the past
CARD_CONFIGS = ('K2', 'K2u', 'K3')
CAST_CONFIGS = ('K2', 'K3')
CACHE_VERSION = 1
PLAN_PROMPT_PATH = Path(__file__).with_name('prompts') / 'scene_plan_en_v1.txt'
PLAN_SCHEMA = {'type': 'object', 'properties': {'plan': {'type': 'string'}}, 'required': ['plan'], 'additionalProperties': False}
PLAN_RETRIES = 2


@dataclass
class BuiltSeries:
    journals: dict[str, MemoryJournal]  # scene id -> memory after that scene (the product's memory head of the scene)
    cards: dict | None
    plans: dict[str, str] | None
    bible: str | None
    stats: dict = field(default_factory=dict)
    # book key -> (memory before its first scene, snapshot text, start version id), from book 2 on (K4: the overlay one)
    starts: dict[str, tuple[MemoryJournal, str, str]] = field(default_factory=dict)


# Product modules the stand mirrors or calls while building inputs; their source is part of the cache key, so a product
# change cannot return a stale «K1 = product» build.
PRODUCT_MODULES = (
    'application/manuscript_import.py', 'book/lineage.py', 'book/protagonists.py', 'characters/acquaintance.py',
    'characters/extract.py', 'characters/extract_accept.py', 'characters/extract_plan.py', 'characters/models.py',
    'characters/names.py', 'domain.py', 'evidence.py', 'generation/context.py', 'generation/context_labels.py',
    'generation/evidence.py', 'generation/extract_context.py', 'generation/extract_run.py',
    'generation/memory_build.py', 'generation/memory_request.py', 'generation/prompts.py', 'generation/stages.py', 'language.py', 'locations.py',
    'memory/core.py', 'memory/entities.py', 'memory/journal.py', 'memory/projection.py', 'memory/selection.py',
    'memory/series_start.py', 'memory/story_time.py', 'memory/violations.py', 'memory/wire_v3.py', 'memory/wire_v4.py', 'memory/wire_v5.py',
    'prompt_contracts.py', 'providers/models.py', 'providers/requests.py', 'scene_description.py',
    'storage/locations.py', 'storage/series.py', 'token_budget/service.py')
STAND_MODULES = ('inputs.py', 'mirror.py', 'patches.py', 'transport.py', 'fact_pass.py')


def code_hash() -> str:
    """SHA-256 over the source of the mirrored product modules and of the stand modules that build the inputs (text
    with LF line ends, so a checkout's line-ending change keeps the caches)."""
    import storygen
    product = Path(storygen.__file__).parent
    digest = hashlib.sha256()
    for root, names in ((product, PRODUCT_MODULES), (Path(__file__).parent, STAND_MODULES)):
        for name in names:
            source = (root / name).read_bytes().replace(b'\r\n', b'\n')
            digest.update(name.encode('utf-8') + b'\0' + source + b'\0')
    return digest.hexdigest()


def plan_prompt() -> str:
    return PLAN_PROMPT_PATH.read_text(encoding='utf-8')


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def prompt_hash(scenes: list[Scene], books: list[Book], config: str, transport, role, *, cast, bible, patches,
                pass_transport=None, memory_failure: str = 'stop') -> str:
    """Everything the built series depends on: config, model and effort, the memory role, every prompt used, the books
    and the exact scene texts, and the cast / bible / patches where the config reads them."""
    payload = {
        'version': CACHE_VERSION, 'code': code_hash(), 'config': config, 'model': getattr(transport, 'model', None),
        'effort': getattr(transport, 'effort', None), 'role': role.model_dump(mode='json'),
        'memory_prompt': role_prompt('memory', role, mirror.LANGUAGE),
        'extract_prompt': load_prompt('character_extract_v2', mirror.LANGUAGE) if config in CARD_CONFIGS else None,
        'plan_prompt': plan_prompt() if config == 'K3' else None,
        'books': [[book.key, book.order] for book in books],
        'scenes': [[s.book, s.index, s.id, s.title, _sha(s.text)] for s in scenes],
        'cast': cast if config in CAST_CONFIGS else None,
        'bible': bible if config == 'K3' else None,
        'patches': [asdict(p) for p in patches] if config == 'K4' else None,
    }
    if memory_failure != 'stop':
        payload['memory_failure'] = memory_failure
    if config == 'K1f':
        payload['pass'] = {'model': getattr(pass_transport, 'model', None), 'effort': getattr(pass_transport, 'effort', None),
                           'pass_id': fact_pass.pass_id()}
    return _sha(json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str))[:16]


def build_series(scenes: list[Scene], books: list[Book], config: str, transport, *, cast: dict | None,
                 bible: str | None, patches: list[Patch], pass_transport=None,
                 memory_failure: str = 'stop') -> BuiltSeries:
    """`memory_failure='keep-past'`: a scene whose memory answer is rejected after the retries keeps the memory before
    it (the product's state after a failed memory stage), its id in stats['memory_failed']; 'stop' raises."""
    if config not in CONFIGS:
        raise ValueError(f'unknown config {config}')
    if memory_failure not in MEMORY_FAILURE:
        raise ValueError(f'unknown memory failure policy {memory_failure}')
    if config == 'K1f' and pass_transport is None:
        raise ValueError('K1f needs the transport of the stable-facts pass')
    if config in CAST_CONFIGS and cast is None:
        raise ValueError(f'{config} needs the cast file of the series')
    books = sorted(books, key=lambda b: b.order)
    role = mirror.memory_role(transport.settings.provider)
    if not mirror.same_endpoint(role.provider, transport.settings.provider):  # checked once, never in a retried call
        raise ValueError('the memory role must use the transport provider')
    digest = prompt_hash(scenes, books, config, transport, role, cast=cast, bible=bible, patches=patches,
                         pass_transport=pass_transport, memory_failure=memory_failure)
    path = Path(ROOT) / 'built' / f'{books[0].series}-{config}-{digest}.pkl'
    if path.exists():
        with path.open('rb') as handle:
            built = pickle.load(handle)
        built.stats['built'] = path.stem  # the run names the build it read (older pickles lack the key)
        return built
    built = _build(scenes, books, config, transport, role, cast=cast, bible=bible, patches=patches,
                   pass_transport=pass_transport, memory_failure=memory_failure)
    built.stats['built'] = path.stem
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    with tmp.open('wb') as handle:
        pickle.dump(built, handle)
    os.replace(tmp, path)
    return built


def _fact_events(scenes: list[Scene], patches: list[Patch]) -> dict[str, list[tuple[str, str, str]]]:
    """scene id -> [(patch id, fact_quote, verbatim quote)] for K4: the scene holding each `fact_quote` (`patches.locate`) and the
    exact span of the scene text it matches (a normalized match may differ in quotes or spacing)."""
    by_id = {s.id: s for s in scenes}
    found: dict[str, list[tuple[str, str, str]]] = {}
    for patch in patches:
        scene_id = locate(scenes, patch.fact_book, patch.fact_quote)
        text = by_id[scene_id].text
        norm, spans = _normalize_map(text)
        needle = normalize(patch.fact_quote)
        at = norm.find(needle)
        quote = text[spans[at][0]:spans[at + len(needle) - 1][1]]
        found.setdefault(scene_id, []).append((patch.id, patch.fact_quote, quote))
    return found


def _fact_event(patch_id: str, text: str, quote: str, prose_id: str) -> MemoryEvent:
    claim = stable_id('mc_', ['facts', text, f'k4:{patch_id}'])
    return MemoryEvent(event_id=stable_id('me_', ['add', claim]), claim_id=claim, operation='add', category='facts',
                       text=text, source_version_id=prose_id, quote=quote)


def _memory(transport, role, book, scene, past, sources, numbers, text, stats) -> MemoryJournal:
    request = mirror.memory_request(role, book, scene, past, text, numbers)
    stats['narrowed'] += int(request.narrowed)
    prose_id = scene.heads['prose']
    for attempt in range(mirror.MEMORY_RETRIES + 1):
        reply = transport.call('memory', request.system, request.user, None, f'memory:{scene.id}',
                               fragments=request.fragments, salt=f'retry{attempt}' if attempt else '', settings=role)
        stats['memory_calls'] += 1
        last = getattr(transport, 'last', None)
        if last is not None and last.finish == 'length':  # cached entries keep their finish too
            # A cut answer: the same body would be cut again, so no salted retry (a provider 'length' error already
            # raises TransportError from the transport itself).
            raise RuntimeError(f'memory of scene {scene.id}: the answer hit max_output_tokens ({role.max_output_tokens})')
        try:
            return mirror.parse_answer(role, request, past, sources, reply, scene.id, text, prose_id)
        except ValueError as exc:  # MemoryViolations, a broken JSON or a journal the product refuses
            if attempt == mirror.MEMORY_RETRIES:
                raise RuntimeError(f'memory of scene {scene.id} rejected after {attempt + 1} answers: {exc}') from exc
            stats['memory_retries'] += 1
    raise AssertionError('unreachable')


def _pass(transport, role, book, scene, past, sources, numbers, text, stats) -> list[MemoryEvent]:
    """The kept facts.add events of the stable-facts pass over `past` (the overlay memory); [] after a rejected or cut
    answer (scene id in stats['pass_failed'])."""
    request = mirror.memory_request(role, book, scene, past, text, numbers)
    system = fact_pass.pass_system(request.system)
    prose_id = scene.heads['prose']
    for attempt in range(mirror.MEMORY_RETRIES + 1):
        stats['pass_calls'] += 1
        try:
            reply = transport.call('memory', system, request.user, None, f'pass:{scene.id}', fragments=request.fragments,
                                   salt=f'retry{attempt}' if attempt else '', settings=role)
        except TransportError as exc:  # a cut answer is not cached: no retry, the same body would be cut again
            if exc.category == 'output_limit':
                break
            raise
        last = getattr(transport, 'last', None)
        if last is not None and last.finish == 'length':
            break
        try:
            with fact_pass.pass_limit():
                journal = mirror.parse_answer(role, request, past, sources, reply, scene.id, text, prose_id)
            return fact_pass.kept_facts(journal.events[len(past.events):], reply)
        except ValueError:
            continue
    stats['pass_failed'].append(scene.id)
    return []


def _plan(transport, scene: Scene) -> str:
    user = f'Scene: {scene.title}\n\n{scene.text}'
    for attempt in range(PLAN_RETRIES + 1):
        reply = transport.call('scene_plan', plan_prompt(), user, PLAN_SCHEMA, f'plan:{scene.id}',
                               salt=f'retry{attempt}' if attempt else '')
        try:
            plan = json.loads(reply)['plan']
            if isinstance(plan, str) and plan.strip():
                return plan.strip()
        except (ValueError, KeyError, TypeError):
            pass
    raise RuntimeError(f'no scene plan for {scene.id}')


def _build(scenes, books, config, transport, role, *, cast, bible, patches, pass_transport=None,
           memory_failure: str = 'stop') -> BuiltSeries:
    stats = {'memory_calls': 0, 'memory_retries': 0, 'narrowed': 0}
    if memory_failure != 'stop':
        stats['memory_failed'] = []
    if config == 'K1f':
        stats.update(pass_calls=0, pass_failed=[])
        pass_role = mirror.memory_role(pass_transport.settings.provider)
    facts = _fact_events(scenes, patches) if config == 'K4' else {}
    with_cards = config in CARD_CONFIGS
    journals: dict[str, MemoryJournal] = {}
    starts: dict[str, tuple[MemoryJournal, str, str]] = {}
    carried, corrections, casts, places, by_book = [], 0, {}, {}, {}
    previous = overlay_previous = None  # (journal, source texts) of the previous book's last scene
    for book in books:
        book_scenes = sorted((s for s in scenes if s.book == book.key), key=lambda s: s.index)
        if not book_scenes:
            continue
        state = mirror.product_book(book, book_scenes)
        prose = {s.id: s.text for s in book_scenes}
        if with_cards:
            state.cards = mirror.carry_cards(carried)
            proposal = mirror.extract_book(transport, role, state, prose, stats)
            mirror.accept_all(state, proposal)
            if config in CAST_CONFIGS:
                corrections += mirror.correct_cards(state, cast)
            carried = state.cards
            by_book[book.key] = [json.loads(card.model_dump_json()) for card in state.cards]
            for item in state.scenes:
                casts[item.id] = list(item.character_ids)
                places[item.id] = [state.locations[id].path for id in item.location_ids]
        past, sources, numbers = MemoryJournal(), {}, {}
        overlay, overlay_sources = MemoryJournal(), {}
        if previous is not None:
            start_id = mirror.start_version_id(book.key)
            past, start_text = mirror.series_start(*previous, start_id)
            sources, numbers = {start_id: start_text}, {start_id: 0}
            starts[book.key] = (past, start_text, start_id)
            if config in OVERLAY_CONFIGS:
                overlay, overlay_text = mirror.series_start(*overlay_previous, start_id)
                overlay_sources = {start_id: overlay_text}
                starts[book.key] = (overlay, overlay_text, start_id)
        for item in state.scenes:
            text = prose[item.id]
            try:
                journal = _memory(transport, role, state, item, past, sources, numbers, text, stats)
            except RuntimeError as exc:
                if memory_failure == 'stop' or 'rejected after' not in str(exc):
                    raise
                # The memory before the scene, citing the scene too: the product needs every current prose source in
                # scene order, so the next scene's memory is accepted.
                journal = MemoryJournal(schema_version=past.schema_version,
                                        source_prose_ids=list(past.source_prose_ids) + [item.heads['prose']],
                                        events=list(past.events))
                stats['memory_failed'].append(item.id)
            prose_id = item.heads['prose']
            if config in OVERLAY_CONFIGS:
                new = journal.events[len(past.events):]
                if config == 'K4':
                    added = [_fact_event(patch_id, fact, quote, prose_id) for patch_id, fact, quote in facts.get(item.id, [])]
                else:
                    seen = {e.claim_id for e in overlay.events + new}
                    added = [e for e in _pass(pass_transport, pass_role, state, item, overlay, overlay_sources, numbers,
                                              text, stats) if e.claim_id not in seen]
                before = overlay
                # The overlay cites every source of the K1 journal and of the earlier overlay (after a keep-past scene
                # the K1 journal lacks a scene the pass records still cite), plus this scene when it adds records.
                cited = set(journal.source_prose_ids) | set(before.source_prose_ids) | ({prose_id} if added else set())
                ids = sorted(cited, key=lambda x: numbers.get(x, item.position + 1))
                overlay = MemoryJournal(schema_version=max(journal.schema_version, overlay.schema_version),
                                        source_prose_ids=ids, events=before.events + new + added)
                overlay_sources[prose_id] = text
                validate_memory_journal(overlay, overlay_sources, before)  # quotes verbatim, earlier records unchanged
            sources[prose_id] = text
            numbers[prose_id] = item.position + 1
            past = journal
            journals[item.id] = overlay if config in OVERLAY_CONFIGS else journal
        previous = (past, dict(sources))
        if config in OVERLAY_CONFIGS:
            overlay_previous = (overlay, dict(overlay_sources))
    cards = None
    if with_cards:
        cards = {'cards': [json.loads(card.model_dump_json()) for card in carried], 'by_book': by_book,
                 'casts': casts, 'locations': places, 'corrections': corrections}
    plans = {s.id: _plan(transport, s) for s in scenes} if config == 'K3' else None
    return BuiltSeries(journals, cards, plans, bible if config == 'K3' else None, stats, starts)
