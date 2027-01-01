"""The memory-build preview (R-48 PR 2, design §5): where `rebuild_memory` starts in a book whose scenes have prose and
no memory, an upper bound on its cost in USD, the scenes whose memory request will not fit, the plan fingerprint the run
compares, and whether a series book should first refresh its start memory from the previous book.

Read-only: priced from the stored tariff only (as `audit_cost`), never refusing the run on an unknown price."""
import hashlib
import json
import threading

from .audit_cost import CHARS_TO_TOKENS, CLOUD, INPUT_OVERHEAD, NO_PRICE, current_tariff, role_calls, usd
from .typical_cost import typical_usd

# The previous memory is bounded by the same share of the role's input that `memory_fits` reserves for it.
MEMORY_PLAN_CHANGED = 'План побудови пам’яті змінився. Перегляньте його ще раз'
MEMORY_BUILD_RUNNING = 'Побудова пам’яті цього твору вже в черзі або виконується: дочекайтеся її чи скасуйте в панелі запусків'
MEMORY_BUILD_RESUME_BLOCKED = 'Інша побудова пам’яті цього твору вже в черзі або виконується: дочекайтеся її чи скасуйте, перш ніж продовжувати цю'


def scene_range(scenes, start, until_id: str | None, trashed_ids=()) -> list:
    """ONBOARDING (spec 2026-12-05 §5): the scenes from `start` to the scene `until_id` inclusive, by position; to the end of
    the book without `until_id`. ValueError when that scene is not an active scene of this list or stands before `start`."""
    if until_id is None:
        return [s for s in scenes if s.position >= start.position]
    from ..run_models import RANGE_ORDER, RANGE_STRANGER, RANGE_TRASHED
    until = next((s for s in scenes if s.id == until_id), None)
    if until is None:
        raise ValueError(RANGE_TRASHED if until_id in trashed_ids else RANGE_STRANGER)
    if until.trashed_at:  # wizard polish #12: the chapter is this book's, only in the trash
        raise ValueError(RANGE_TRASHED)
    if until.position < start.position:  # reading order: the range is the chapters as the author reads them
        raise ValueError(RANGE_ORDER)
    return [s for s in scenes if start.position <= s.position <= until.position]  # reading order


def memory_build_target(view, proposal=None, until_scene_id: str | None = None) -> tuple[str | None, int]:
    """The first active scene, by position, without valid memory (design §5, §5.1), and the number of scenes from it to the
    end of the book — the scenes `rebuild_memory` from it covers. Memory is not valid when there is no memory head, when
    the head is stale (the stored flag), when the cast recorded in its dependency snapshot differs from the scene's cast
    (the stage's memory: `stale_scene_material` leaves snapshot versions to their selectors) or when the proposed cast
    (`scene_cast.propose_cast`, computed when not given; an unreadable cards file proposes nothing) changes the scene's
    cast. (None, 0) when every scene has valid memory. A scene without finished prose is still the target: the readiness
    of the run then names what is missing."""
    if proposal is None:
        from ..storage.scene_cast import propose_cast, view_cards
        try:
            proposal = propose_cast(view, view_cards(view))
        except (ValueError, KeyError, OSError):  # as readiness: unreadable cards give no proposal, not a failed preview
            proposal = {}
    scenes = sorted((s for s in view.list_scenes(view.story.id) if not s.trashed_at), key=lambda s: s.position)
    if until_scene_id is not None and scenes:  # ONBOARDING §5: count only up to the end of the range
        scenes = scene_range(scenes, scenes[0], until_scene_id,
                             {s.id for s in view.list_scenes(view.story.id) if s.trashed_at})
    for index, scene in enumerate(scenes):
        memory_id = scene.heads.get('memory')
        if not memory_id or not _memory_valid(view, memory_id, scene) \
                or proposal.get(scene.id, scene.character_ids) != scene.character_ids:
            return scene.id, len(scenes) - index
    return None, 0


def finished_prose(view, scene) -> bool:
    """The scene has the prose a memory call reads: a complete prose head of kind `edited` or `manual` (as readiness of
    `rebuild_memory` requires for every target scene)."""
    prose_id = scene.heads.get('prose')
    prose = view.peek_version(prose_id) if prose_id else None
    return bool(prose and prose.complete and prose.kind in {'edited', 'manual'})


def written_range(view, scenes, start) -> dict | None:
    """VALID-MEMORY-S10 (design 2026-12-26 rebuild-written-range): the active scenes from `start` in reading order while each
    has finished prose — what a rebuild from the scene page covers in a book still being written. None when `start` itself
    has no finished prose: the preview without a range then names that scene."""
    rest = sorted((s for s in scenes if not s.trashed_at and s.position >= start.position), key=lambda s: s.position)
    gap = next((index for index, scene in enumerate(rest) if not finished_prose(view, scene)), len(rest))
    if not gap:
        return None
    last = rest[gap - 1]
    after = rest[gap] if gap < len(rest) else None
    return {'until_scene_id': last.id, 'first': rest[0].position + 1, 'last': last.position + 1,
            'stops_before': None if after is None else {'number': after.position + 1, 'title': after.title},
            'later_written': sum(finished_prose(view, scene) for scene in rest[gap + 1:])}


def memory_build_buildable(view, count: int, until_scene_id: str | None = None) -> bool:
    """Whether the build of the last `count` active scenes (of the range up to `until_scene_id`, when given) can start as
    far as prose goes: every one of them has finished prose (owner, 25.11.2026: the menu item stays hidden until then).
    False when there is nothing to build."""
    scenes = sorted((s for s in view.list_scenes(view.story.id) if not s.trashed_at), key=lambda s: s.position)
    if until_scene_id is not None and scenes:  # ONBOARDING §5, final review I-1: the targets end at the range end
        scenes = scene_range(scenes, scenes[0], until_scene_id,
                             {s.id for s in view.list_scenes(view.story.id) if s.trashed_at})
    return count > 0 and all(finished_prose(view, scene) for scene in scenes[len(scenes) - count:])


def current_memory_count(view, scene_ids, proposal=None) -> int:
    """How many of `scene_ids` have valid memory by the rule of `memory_build_target` (head present and valid, cast as
    proposed): the wizard's progress over a range (ONBOARDING-WIZARD-S14), whatever the scenes before it hold."""
    if proposal is None:
        from ..storage.scene_cast import propose_cast, view_cards
        try:
            proposal = propose_cast(view, view_cards(view))
        except (ValueError, KeyError, OSError):
            proposal = {}
    count = 0
    for scene_id in scene_ids:
        scene = view.scenes[scene_id]
        memory_id = scene.heads.get('memory')
        if memory_id and _memory_valid(view, memory_id, scene) and proposal.get(scene.id, scene.character_ids) == scene.character_ids:
            count += 1
    return count


def _memory_valid(view, memory_id, scene) -> bool:
    """The memory head was built for the scene as it is: not flagged stale and, with a snapshot, over the same cast.
    Freshness (inputs changed, link verdicts) is not consulted (coordinator, 25.11.2026: review M-3 reverted); such
    memory is rebuilt per scene."""
    ref = view.peek_version(memory_id)
    if ref.stale:
        return False
    snapshot = ref.dependency_snapshot
    return snapshot is None or all(
        selector.expected == scene.character_ids for selector in snapshot.selectors
        if selector.kind == 'scene' and selector.owner_id == scene.id and selector.field == 'character_ids')


# A placeholder of a version ID's length: the request names the prose version in its fragments label.
PROSE_ID_PLACEHOLDER = '0' * 32


def prose_memory_request(settings, prose: str, *, language: str = 'uk', system: str | None = None, wire: int = 5):
    """(system, user, fragments) of the memory request of a first scene with this prose and no tracked characters or places,
    composed from the pieces `context.build_context` uses for the memory stage (a test compares the two). `system`: the
    book's memory prompt (`stage_system_text`); the default prompt of the role otherwise. `wire`: the answer wire of that
    prompt (`memory_wire_version`: 5 for the built-in prompt, 4 for a custom `/4` one)."""
    from ..evidence import render_fragments
    from ..memory.journal import MemoryJournal
    from ..memory.projection import memory_catalog_v4
    from ..memory.wire_v4 import schema_bounds_v4
    from .context_labels import label
    from .prompts import role_prompt
    if system is None:
        system = role_prompt('memory', settings, language)
    past = MemoryJournal()
    parts = json.loads(memory_catalog_v4(past, [], {}, all_tracked=[]))
    dump = lambda value: json.dumps(value, ensure_ascii=False, separators=(',', ':'))
    sections = [label('memory_core', language) + '\n' + dump({'names': parts['names'], 'core': parts['core']}),
                label('memory_threads', language) + '\n' + dump(parts['threads']),
                label('memory_claims', language) + '\n' + dump({'mutable': parts['mutable'], 'immutable': parts['immutable']}),
                label('allowed_ids', language) + '\n' + json.dumps([], ensure_ascii=False),
                label('prose_fragments', language, id=PROSE_ID_PLACEHOLDER) + '\n' + render_fragments(prose)]
    bounds = schema_bounds_v4(past, prose, [], [], {}, flashback=False)
    fragments = {'previous_memory': past.model_dump_json(), 'expected_source_prose_ids': json.dumps([PROSE_ID_PLACEHOLDER]),
                 'memory_allowed_character_ids': json.dumps([]), 'memory_wire_version': str(wire),
                 'memory_schema_bounds': json.dumps(bounds, ensure_ascii=False), 'memory_tracked': json.dumps([], ensure_ascii=False)}
    return system, '\n\n'.join(sections), fragments


def input_tokens(settings) -> int:
    """Input tokens priced for one memory request: the role's input limit (`max_input_chars · 4 + 256`, as the audit bound).
    The request carries the memory prompt (the book's own one included), the catalog of the previous memory and the prose;
    the prompt and the catalog have no smaller bound, and a request above `max_input_chars` is refused before any call
    (`ContextOverflow`), so this is the honest upper bound (cross-review P2: prose plus a reserve could price less)."""
    return settings.max_input_chars * CHARS_TO_TOKENS + INPUT_OVERHEAD


def setting_scene_ids(scenes, story) -> set[str]:
    """LOCATION-ENTRIES (design §4.1): the scenes whose memory a `place_setting` call follows — those with places, but no
    flashback and no scene of a series bible, which never run the stage (`setting_skip`). The run's tasks and the
    preview's count both come from here; the other skips (no prose, unchanged) are decided when the task runs."""
    from ..memory.story_time import is_flashback
    if story.series_bible:
        return set()
    return {scene.id for scene in scenes if scene.location_ids and not is_flashback(scene)}


MEMORY_CALLS_PER_SCENE = 2  # stage auto-retry spec §3: the memory stage and its one possible automatic retry


def memory_cost(repo, settings, prose_chars: list[int], setting_calls: int = 0,
                compare_calls: int = 0) -> dict:
    """Upper bound in USD of two memory calls per scene, the stage and its possible automatic retry (`prose_chars` — the
    prose length of each; only their number decides the bound, see `input_tokens`) and of `setting_calls` `place_setting`
    calls (LOCATION-ENTRIES, no retry), rounded up. A
    `place_setting` call is priced at the same input bound (its request, the prose and the places, is refused above the
    role's `max_input_chars` too) and its own output limit, `PLACE_SETTING_OUTPUT_TOKENS`; a `place_compare` call
    (`compare_calls`, LOCATION-ENTRIES-S16) likewise with `PLACE_COMPARE_OUTPUT_TOKENS`.
    No USD for a local model; an unknown or stale cloud price leaves the totals None with the reason."""
    from .compare_context import PLACE_COMPARE_OUTPUT_TOKENS
    from .setting_context import PLACE_SETTING_OUTPUT_TOKENS
    memory_calls = len(prose_chars) * MEMORY_CALLS_PER_SCENE
    result = {'per_call_usd': None, 'total_usd': None, 'typical_usd': None,
              'calls': memory_calls + setting_calls + compare_calls, 'reason': None}
    if settings is None or settings.provider.provider not in CLOUD:
        return result
    if not result['calls']:
        result['total_usd'] = usd(0)
        return result
    tariff, reason = current_tariff(repo, settings)
    if tariff is None:
        result['reason'] = reason
        return result
    try:
        prices = [tariff.bound(input_tokens(settings), settings.max_output_tokens) for _ in range(memory_calls)] + \
                 [tariff.bound(input_tokens(settings), PLACE_SETTING_OUTPUT_TOKENS) for _ in range(setting_calls)] + \
                 [tariff.bound(input_tokens(settings), PLACE_COMPARE_OUTPUT_TOKENS) for _ in range(compare_calls)]
    except Exception:  # a broken stored row is an unknown price, not a refused preview
        result['reason'] = NO_PRICE
        return result
    result.update(per_call_usd=usd(max(prices)), total_usd=usd(sum(prices)))
    # TYPICAL-COST: a usual build makes no automatic retry.
    result['typical_usd'] = typical_usd(repo, [
        role_calls(settings, len(prose_chars), stage='memory'),
        role_calls(settings, setting_calls, PLACE_SETTING_OUTPUT_TOKENS, stage='place_setting'),
        role_calls(settings, compare_calls, PLACE_COMPARE_OUTPUT_TOKENS, stage='place_compare')], result['total_usd'])
    return result


# `memory_fits` measures the request of every scene, and the workspace asks readiness of every operation on each refresh:
# an answer is kept per (prose text, role, prompt, token profiles), so only changed scenes are measured again.
_FITS_CACHE: dict = {}
_FITS_CACHE_SIZE = 4096
_FITS_LOCK = threading.Lock()


def _remember(key, fit) -> None:
    with _FITS_LOCK:
        while len(_FITS_CACHE) >= _FITS_CACHE_SIZE:
            _FITS_CACHE.pop(next(iter(_FITS_CACHE)))
        _FITS_CACHE[key] = fit


def unfit_scenes(repo, view, settings, scene_ids) -> list[str]:
    """The scenes whose memory request would exceed the memory role's limits (`memory_fits`: characters and tokens, the
    book's own memory prompt); the run stops on them with the existing «Текст не обрізається» refusal. Scenes without
    prose are not listed."""
    from ..application import manuscript_import
    from .. import prompt_contracts
    from .context import stage_system_text
    story = view.get_story(view.story.id)
    system = stage_system_text(repo, story, None, 'memory', settings, {}, [])
    # A custom /4 prompt answers in wire v4: the fit check measures that request, as the memory stage sends it.
    wire = prompt_contracts.memory_wire_version(prompt_contracts.validate_role_prompt(repo, story.id, 'memory', settings))
    try:
        profiles = json.dumps(repo.token_records('profile'), sort_keys=True, default=str)
    except Exception:  # no stored profiles to key on: measure without the cache
        profiles = None
    common = None if profiles is None else hashlib.sha256(
        json.dumps([settings.model_dump_json(), system, story.language, profiles, wire]).encode('utf-8')).hexdigest()
    fits = None
    unfit = []
    for scene_id in scene_ids:
        prose_id = view.peek_scene(scene_id).heads.get('prose')
        if not prose_id:
            continue
        key = None if common is None else (view.peek_version(prose_id).sha256, common)
        fit = _FITS_CACHE.get(key) if key is not None else None
        if fit is None:
            fits = fits or manuscript_import.memory_fits(repo, settings, language=story.language, system=system, wire=wire)
            fit = fits(view.read_text(prose_id))
            if key is not None:
                _remember(key, fit)
        if not fit:
            unfit.append(scene_id)
    return unfit


def plan_fingerprint(scene_id, targets, settings, cast=None, cost=None, repo=None, *, story) -> str:
    """sha256 of the plan the author saw: the start scene, each target scene with its prose head, the memory role fields
    that decide what the run costs and which scenes fit (model, endpoint, input, output and context limits), `cast` —
    every scene's cast with the proposal applied, and the cards it comes from (design §5.1) —, the target scenes with places
    (their `place_setting` calls, LOCATION-ENTRIES), the shown `cost` (total, per
    call, reason) and the prices of the role's current tariff (cross-review P1: a price changed after the preview refuses
    the old fingerprint). That cast stays the same once `apply_cast` writes it, so the fingerprint the author saw still
    matches; new cards in between change it."""
    provider = settings.provider
    tariff = None
    if repo is not None and provider.provider in CLOUD:
        current, reason = current_tariff(repo, settings)
        tariff = reason if current is None else {
            'input_per_million': str(current.input_per_million), 'output_per_million': str(current.output_per_million),
            'request_usd': str(current.request_usd), 'ceiling': [str(rate) for rate in current.ceiling], 'kind': current.kind, 'source': current.source}
    shown = None if cost is None else {key: cost.get(key) for key in ('per_call_usd', 'total_usd', 'reason')}
    # LOCATION-ENTRIES: the scenes a `place_setting` call follows, so new places change the plan without a price too.
    payload = {'scene_id': scene_id, 'scenes': [[scene.id, scene.heads.get('prose')] for scene in targets],
               'place_setting': sorted(setting_scene_ids(targets, story)),
               'memory': {'provider': provider.provider, 'model': provider.model, 'base_url': provider.base_url,
                          'max_input_chars': settings.max_input_chars, 'max_output_tokens': settings.max_output_tokens,
                          'context_tokens': settings.context_tokens},
               'cast': cast, 'cost': shown, 'tariff': tariff}
    text = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(',', ':'), default=str)
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def series_refresh(repo, story) -> bool:
    """A series book without a start snapshot whose previous book is finished: offer «Оновити з попередньої книги» first."""
    if not story.series_id or story.series_start_version_id:
        return False
    from ..book.series import series_status
    try:
        status = series_status(repo, story)
    except (ValueError, KeyError, OSError):  # an unreadable source is no hint, not a refused preview
        return False
    return status is not None and status.state == 'source_finished'


# R-49 (MANUSCRIPT-IMPORT-S16): what the memory model receives, named by the sections of its request. A new labelled section of
# the memory request without a category here fails test_sends_cover_every_section_of_the_memory_request.
SECTION_CATEGORIES = {
    'current_prose': 'prose', 'prose_fragments': 'prose',
    'memory_core': 'memory_catalog', 'memory_threads': 'memory_catalog', 'memory_claims': 'memory_catalog',
    'day_changed': 'memory_catalog', 'series_gap': 'memory_catalog', 'allowed_ids': 'memory_catalog', 'allowed_participant_ids': 'memory_catalog',
    'allowed_location_ids': 'places', 'bible_facts': 'series_facts',
    'allowed_participant_ids_v5': 'memory_catalog', 'allowed_location_ids_v5': 'places',
}
_SEND_ORDER = ('memory_catalog', 'places', 'series_facts')


def request_sections(context) -> set[str]:
    """The label keys whose heading starts a paragraph of the request text (headings are in either language)."""
    from .context_labels import LABELS
    paragraphs = [part.lstrip() for part in (context.user_text or '').split('\n\n')]
    found = set()
    for key, texts in LABELS.items():
        for text in texts.values():
            head = text.split('{')[0].strip()
            if head and any(part.startswith(head) for part in paragraphs):
                found.add(key)
    # «ПОТОЧНА ПРОЗА» is also the start of the fragments heading: one prose section, not two.
    if 'prose_fragments' in found:
        found.discard('current_prose')
    return found


def is_local_provider(provider) -> bool:
    """Obscura sends the text only to an address on this computer; where that server sends it next is not Obscura's claim."""
    from urllib.parse import urlsplit
    return urlsplit(provider.base_url or '').hostname in {'localhost', '127.0.0.1', '::1'}


def memory_sends(repo, provider, targets, context) -> dict:
    found = {SECTION_CATEGORIES[key] for key in request_sections(context) if key in SECTION_CATEGORIES}
    # The sections come from the first request; a later target with places sends its place paths too (as `build_context`).
    from ..storage.locations import scene_cards, view_locations
    if 'places' not in found and any(target.location_ids for target in targets):
        cards = view_locations(repo)
        if any(scene_cards(cards, target.location_ids) for target in targets):
            found.add('places')
    words = sum(len(repo.read_text(target.heads['prose']).split()) for target in targets if target.heads.get('prose'))
    items = [{'key': 'prose', 'scenes': len(targets), 'words': words}] + [{'key': key} for key in _SEND_ORDER if key in found]
    return {'items': items, 'local': is_local_provider(provider)}
