"""CHARACTER-EXTRACT (R-51): pure logic of finding characters and places of scenes in prose by a model; no IO, no
provider calls.

The runner reads scenes in groups, shows the model short ids (`s<N>` scenes, `c<N>` catalogue cards, `l<N>` catalogue
locations) and feeds every answer through `parse_extract` and `apply_group`; `finalize` turns the running state into the
proposal."""
import json
import re
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from ..location_setting import PlaceItem
from ..locations import normalize, parse_locations
from ..memory.selection import _WORD, _norm, MentionIndex, name_stems
from ..model_json import unwrap_model_json
from ..scene_description import name_key

if TYPE_CHECKING:
    from ..storage.locations import StoryLocation

SKIP_INPUT_LIMIT = 'не вміщується в ліміт входу Архіваріуса'
SKIP_CONTEXT_LIMIT = 'не вміщується в контекст Архіваріуса'
SKIP_NO_ANSWER = 'модель не дала відповіді'
SKIP_CALLS_EXHAUSTED = 'вичерпано запас викликів'
EXTRACT_REFUSED = ('Модель Архіваріуса відмовилася відповідати через зміст. Виберіть іншу модель і продовжте '
                   'пошук персонажів')
PROTAGONIST_THRESHOLD = 1.0
PROTAGONIST_CANDIDATES = 3
SCENE_PLACES = 3  # spec 2, 3.2: at most three places a scene, in the order of the action
PLACE_CHARS = 120

_DASHES = frozenset('‐‑‒–—―−')
_APOSTROPHES = frozenset("’ʼ'`")
_QUOTES = frozenset('«»„“”"')
_EDGE = ' ."…'


# ---------------------------------------------------------------- quotes

def _spans(text: str) -> tuple[str, list[int], list[int]]:
    """Normalised text with, for each of its characters, the start and end of the original characters it came from."""
    out, starts, ends = [], [], []
    i, size = 0, len(text)
    while i < size:
        j = i + 1
        while j < size and unicodedata.combining(text[j]):
            j += 1
        for char in unicodedata.normalize('NFC', text[i:j]):
            if char == '*':
                continue  # Markdown emphasis is not prose
            if char.isspace():
                if out and out[-1] == ' ':
                    ends[-1] = j
                else:
                    out.append(' '); starts.append(i); ends.append(j)
                continue
            if char in _DASHES:
                char = '-'
            elif char in _APOSTROPHES:
                char = "'"
            elif char in _QUOTES:
                char = '"'
            for lowered in char.lower():
                out.append(lowered); starts.append(i); ends.append(j)
        i = j
    return ''.join(out), starts, ends


def normalize_with_map(text: str) -> tuple[str, list[int]]:
    """Normalised text (CHARACTER-EXTRACT rules) and, for each of its characters, its position in the original."""
    normalized, starts, _ = _spans(text)
    return normalized, starts


@dataclass(frozen=True)
class SceneProse:
    scene_id: str
    version_id: str | None  # LOCATION-ENTRIES §5: None for a scene `places` reads by its plan only
    text: str
    plan_version_id: str | None = None  # the head `plan` a `places` pass reads; `all` reads no plan
    plan: str = ''


@dataclass(frozen=True)
class QuoteHit:
    scene_id: str
    version_id: str
    quote: str  # the exact fragment of the original prose


def _prepare(scenes):
    return [(scene, *_spans(scene.text)) for scene in scenes]


def _find(prepared, quote: str) -> QuoteHit | None:
    needle = _spans(quote)[0].strip(_EDGE)
    if not needle:
        return None
    for scene, normalized, starts, ends in prepared:  # per scene: a quote never crosses a scene boundary
        at = normalized.find(needle)
        if at >= 0:
            return QuoteHit(scene.scene_id, scene.version_id, scene.text[starts[at]:ends[at + len(needle) - 1]])
    return None


def find_quote(scenes: list[SceneProse], quote: str) -> QuoteHit | None:
    return _find(_prepare(scenes), quote)


# ---------------------------------------------------------------- groups

def plan_groups(scenes: list[tuple[str, int, int]], group_words: int,
                fits: Callable[[list[str]], bool]) -> tuple[list[list[str]], list[tuple[str, str]]]:
    """Whole scenes, greedily, up to `group_words`; a scene over the budget is its own group. `scenes` are
    (scene_id, words, chars); a group that does not `fits` is halved, a single scene that does not fit is skipped."""
    raw, current, words = [], [], 0
    for scene_id, scene_words, _chars in scenes:
        if current and words + scene_words > group_words:
            raw.append(current); current, words = [], 0
        current.append(scene_id); words += scene_words
    if current:
        raw.append(current)
    groups, skipped = [], []

    def place(ids):
        if fits(ids):
            groups.append(ids)
        elif len(ids) == 1:
            skipped.append((ids[0], SKIP_INPUT_LIMIT))
        else:
            half = len(ids) // 2
            place(ids[:half]); place(ids[half:])
    for ids in raw:
        place(ids)
    return groups, skipped


# ---------------------------------------------------------------- response

_Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
_Quote = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]  # trimmed as `_fitting` measures


class _Part(BaseModel):
    model_config = ConfigDict(extra='ignore', strict=True, allow_inf_nan=False)


class NewCard(_Part):
    key: str = Field(min_length=1)
    name: _Name
    other_names: list[_Name] = Field(default_factory=list, max_length=10)
    quotes: list[_Quote] = Field(default_factory=list, max_length=2)  # a card left without quotes is dropped later


class CardUpdate(_Part):
    id: str
    other_names: list[_Name] = Field(default_factory=list, max_length=10)


class SceneCast(_Part):
    scene: str
    participants: list[str] = Field(default_factory=list)
    locations: list[str] = Field(default_factory=list)  # `l<N>` or a new path; optional, so older answers stay valid

    @field_validator('locations', mode='before')
    @classmethod
    def _trim_locations(cls, value):
        return _fitting(value, 1, PLACE_CHARS, SCENE_PLACES)


class Candidate(_Part):
    id: str
    score: float = Field(ge=0, le=1)


class ExtractResponse(_Part):
    new_cards: list[NewCard] = Field(default_factory=list)
    card_updates: list[CardUpdate] = Field(default_factory=list)
    scenes: list[SceneCast] = Field(default_factory=list)
    protagonist_candidates: list[Candidate] = Field(default_factory=list, max_length=PROTAGONIST_CANDIDATES)

    # Over-limit values are trimmed, never a reason to lose the whole answer; only structural errors reject it.
    @field_validator('new_cards', mode='before')
    @classmethod
    def _trim_cards(cls, value):
        if not isinstance(value, list):
            return value
        result = []
        for item in value:
            if isinstance(item, dict):
                name = item.get('name')
                if isinstance(name, str) and not 1 <= len(name.strip()) <= 80:
                    continue
                item = {**item, 'other_names': _fitting(item.get('other_names', []), 1, 80, 10),
                        'quotes': _fitting(item.get('quotes', []), 1, 300, 2)}
            result.append(item)
        return result

    @field_validator('card_updates', mode='before')
    @classmethod
    def _trim_updates(cls, value):
        if not isinstance(value, list):
            return value
        return [{**item, 'other_names': _fitting(item.get('other_names', []), 1, 80, 10)} if isinstance(item, dict) else item
                for item in value]

    @field_validator('protagonist_candidates', mode='before')
    @classmethod
    def _trim_candidates(cls, value):
        if not isinstance(value, list):
            return value

        def out_of_range(item):
            score = item.get('score') if isinstance(item, dict) else None
            return isinstance(score, (int, float)) and not isinstance(score, bool) and not 0 <= score <= 1
        return [item for item in value if not out_of_range(item)][:PROTAGONIST_CANDIDATES]


def _fitting(items, low, high, limit):
    """The strings of a list within their length limits, the first `limit` of them; other types stay for validation."""
    if not isinstance(items, list):
        return items
    kept = [item for item in items if not isinstance(item, str) or low <= len(item.strip()) <= high]
    return kept[:limit]


PLACES_ENTRIES_LIMIT = 120  # LOCATION-ENTRIES §5: entries of one answer of the pass over places
EXTRACT_SCHEMA = 'Відповідь пошуку персонажів не відповідає JSON чи схемі'


class PlaceScene(_Part):
    """A scene of the pass over places: its places only (`SceneCast` without participants)."""
    scene: str
    locations: list[str] = Field(default_factory=list)

    @field_validator('locations', mode='before')
    @classmethod
    def _trim_locations(cls, value):
        return _fitting(value, 1, PLACE_CHARS, SCENE_PLACES)


class PlacesResponse(_Part):
    """The answer of the pass over places (LOCATION-ENTRIES §5): the places of each scene and the stable setting of
    places. An unknown top-level key rejects it (an answer of the other schema); an item's values are checked later."""
    model_config = ConfigDict(extra='forbid', strict=True, allow_inf_nan=False)
    scenes: list[PlaceScene] = Field(default_factory=list)
    entries: list[PlaceItem] = Field(default_factory=list, max_length=PLACES_ENTRIES_LIMIT)


def _load(model, text: str):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError('Повторний ключ JSON')
            result[key] = value
        return result

    def invalid_constant(value):
        raise ValueError('Нечислова константа JSON')
    try:
        return model.model_validate(
            json.loads(unwrap_model_json(text), object_pairs_hook=pairs, parse_constant=invalid_constant))
    except (ValueError, TypeError, RecursionError) as exc:
        raise ValueError(EXTRACT_SCHEMA) from exc


def parse_extract(text: str) -> ExtractResponse:
    return _load(ExtractResponse, text)


def parse_places(text: str) -> PlacesResponse:
    """The answer of `scope='places'`, with the same JSON rules and error text as `parse_extract`."""
    return _load(PlacesResponse, text)


# ---------------------------------------------------------------- state

class NameChoice(BaseModel):
    name: str
    suggested: bool = True


class QuoteRef(BaseModel):
    version_id: str
    scene_id: str
    quote: str


class CatalogueCard(BaseModel):
    ref: str  # the id of an author card, or `new<N>` of a card found in this run
    name: str
    names: list[str] = Field(default_factory=list)  # every known name; may or may not repeat `name`
    existing: bool = False
    added_names: list[NameChoice] = Field(default_factory=list)  # names this run added to the card
    quotes: list[QuoteRef] = Field(default_factory=list)
    first_scene_id: str | None = None


class CatalogueLocation(BaseModel):
    ref: str  # the id of a location card, or `newloc<N>` of a place found in this run
    path: str
    existing: bool = False


class SceneLocation(BaseModel):
    ref: str
    suggested: bool = True  # the last part of the path is named in the prose of this scene


class ExtractState(BaseModel):
    catalogue: list[CatalogueCard] = Field(default_factory=list)
    locations: list[CatalogueLocation] = Field(default_factory=list)
    scene_locations: dict[str, list[SceneLocation]] = Field(default_factory=dict)  # the last places of every scene read
    casts: dict[str, list[str]] = Field(default_factory=dict)
    scores: dict[str, float] = Field(default_factory=dict)
    skipped: list[tuple[str, str]] = Field(default_factory=list)
    groups_done: int = 0
    calls: int = 0
    scene_order: list[str] = Field(default_factory=list)  # every scene to read, in reading order: `s<N>` numbers
    glued: list[str] = Field(default_factory=list)  # Story.location_glues at the start: glued names stay one place
    # LOCATION-ENTRIES §5 (`scope='places'`): the answers' entries in order of arrival, ids already resolved
    # (`apply_group`), and the count of those dropped for an unknown short id. Empty values are not written, so a
    # checkpoint of `scope='all'` stays as it was.
    entries: list[dict] = Field(default_factory=list, exclude_if=lambda value: not value)
    dropped: int = Field(default=0, exclude_if=lambda value: value == 0)


@dataclass(frozen=True)
class SceneMeta:
    scene_id: str
    cast_eligible: bool  # manual prose and no participants line in the plan
    cast: list[str]  # card ids in the scene cast now
    # Spec 2, 4.1: manual prose, no place in the plan, and places from the model or none at all.
    location_eligible: bool = False
    locations: tuple[str, ...] | list[str] = ()  # canonical location card ids of the scene now


def _others(card: CatalogueCard) -> list[str]:
    seen, result = {name_key(card.name)}, []
    for name in card.names:
        if name_key(name) not in seen:
            seen.add(name_key(name)); result.append(name)
    return result


CATALOGUE_LABELS = {'uk': ('інші імена', '(порожньо)'), 'en': ('other names', '(empty)')}
PLAN_MARKS = {'uk': '(з плану)', 'en': '(from plan)'}  # LOCATION-ENTRIES §5: a proposal quoted only from a plan


def location_text(state: ExtractState, language: str) -> str:
    """The location catalogue the model sees: `l<N>: path` in catalogue order."""
    empty = CATALOGUE_LABELS.get(language, CATALOGUE_LABELS['uk'])[1]
    return '\n'.join(f'l{number}: {location.path}' for number, location in enumerate(state.locations, 1)) or empty


def places_catalogue(state: ExtractState, cards: Mapping[str, 'StoryLocation'], positions: Mapping[str, int],
                     language: str) -> tuple[str, dict[str, str]]:
    """The location catalogue of the pass over places (LOCATION-ENTRIES §5) and its `e<N>` map. `l<N>: path` per
    catalogue location, as `location_text`; under a card of the book every entry of its merge group whose anchor is an
    active scene or none (all of them, not only those current for one scene, but none the author's decision took out), then the entries earlier groups of this
    run proposed for the location (`state.entries`), each as `  e<N>: aspect: text`; a proposed entry quoted from a
    plan ends with PLAN_MARKS, so the model can confirm it from prose (`same_as`). `e<N>` runs through the whole
    catalogue and maps to an entry id or to a proposed entry's `key`."""
    from ..location_entries import NOTHING_STANDS, holds_from, merge_group, standing
    mark = ' ' + PLAN_MARKS.get(language, PLAN_MARKS['uk'])
    lines, numbers = [], {}
    for number, location in enumerate(state.locations, 1):
        lines.append(f'l{number}: {location.path}')
        stands = standing(cards, location.ref, positions) if location.ref in cards else NOTHING_STANDS
        known = ([(entry.id, entry.aspect, entry.text, '') for gid in merge_group(cards, location.ref)
                  for entry in cards[gid].entries if holds_from(entry, stands, positions) is not None and entry.id not in stands.gone]
                 if location.existing and location.ref in cards else [])
        proposed = [(item['key'], item['aspect'], item['text'], mark if item['source'] == 'plan' else '')
                    for item in state.entries if item['place'] == location.ref]
        for ref, aspect, text, suffix in known + proposed:
            short = f'e{len(numbers) + 1}'
            numbers[short] = ref
            lines.append(f"  {short}: {aspect}: {' '.join(text.split())}{suffix}")
    return '\n'.join(lines) or CATALOGUE_LABELS.get(language, CATALOGUE_LABELS['uk'])[1], numbers


def catalogue_text(state: ExtractState, language: str) -> str:
    """The catalogue the model sees, its labels in the language of the book (Ukrainian for an unknown one)."""
    others_label, empty = CATALOGUE_LABELS.get(language, CATALOGUE_LABELS['uk'])
    lines = []
    for number, card in enumerate(state.catalogue, 1):
        others = _others(card)
        lines.append(f'c{number}: {card.name}' + (f" ({others_label}: {', '.join(others)})" if others else ''))
    return '\n'.join(lines) or empty


def short_ids(state: ExtractState, group_scene_ids: list[str]) -> tuple[dict[str, str], dict[str, str]]:
    """(`c<N>` -> card ref, `s<N>` -> scene id). Scene numbers count the scenes read in the book (`scene_order`)."""
    cards = {f'c{number}': card.ref for number, card in enumerate(state.catalogue, 1)}
    numbers = {scene_id: number for number, scene_id in enumerate(state.scene_order, 1)}
    for scene_id in group_scene_ids:  # a scene missing from the order still gets a number of its own
        numbers.setdefault(scene_id, len(numbers) + 1)
    return cards, {f's{numbers[scene_id]}': scene_id for scene_id in group_scene_ids}


# ---------------------------------------------------------------- applying one group

def _owner(state: ExtractState, name: str) -> CatalogueCard | None:
    key = name_key(name)
    for card in state.catalogue:
        if name_key(card.name) == key or any(name_key(known) == key for known in card.names):
            return card
    return None


def _add_names(state: ExtractState, card: CatalogueCard, names, index: MentionIndex) -> None:
    for name in names:
        stems = name_stems(name)
        if _owner(state, name) is not None or not stems or index.first(stems) is None:
            continue  # known to a card (this one included) or absent from the prose of the group
        card.names.append(name)
        card.added_names.append(NameChoice(name=name, suggested=not name[:1].islower()))


_CATALOGUE_ID = re.compile(r'l(\d+)', re.IGNORECASE)


def _key(path: str) -> str:
    return normalize(path.split('/'))


def _paths(item: str, numbers: Mapping[str, CatalogueLocation], glued=()) -> list[tuple[str, ...]]:
    """The places one answer element names (spec 2, 3.3, amendment 1): a part that is a catalogue id becomes that card's
    path, a part repeating any part before it is dropped («l8 / Полонина» with l8 «Полонина / Стая» is l8), and a path
    with an unknown id is dropped whole."""
    found = []
    for parts in parse_locations(item, glued):
        expanded: list[str] = []
        for part in parts:
            match = _CATALOGUE_ID.fullmatch(part)
            if match:
                location = numbers.get(f'l{int(match.group(1))}')
                if location is None:
                    expanded = []
                    break
                pieces = [piece.strip() for piece in location.path.split('/') if piece.strip()]
                if normalize(expanded) == normalize(pieces[:len(expanded)]):  # «Полонина / l8»: the card's own path
                    expanded = pieces
                else:  # «Карпати / l8»: the card's whole path nests under the parts before it (a known limitation)
                    expanded += pieces
            elif all(normalize([part]) != normalize([known]) for known in expanded):
                expanded.append(part)
        if expanded:
            found.append(tuple(expanded))
    return found


def _named(path: str, words: set[str]) -> bool:
    """Spec 2, 3.3 (amendment 1, as probe 3 measured): a word of the last part of the path is in the prose by the mention
    rule; a four-letter stem (a word of four or five letters) also without its last letter, only against words at most
    two letters longer than that shorter stem («Річка» finds «річці», «Стая» does not find «стариня»)."""
    last = path.split('/')[-1]
    stems = name_stems(last)
    if any(word.startswith(stem) for stem in stems for word in words):
        return True
    for stem in stems:
        if len(stem) == 4:
            short = stem[:-1]
            if any(known.startswith(short) and len(known) <= len(short) + 2 for known in words):
                return True
    return False


def _apply_locations(state: ExtractState, response: 'ExtractResponse | PlacesResponse', group: list[SceneProse],
                     scene_numbers: Mapping[str, str]) -> None:
    numbers = {f'l{number}': location for number, location in enumerate(state.locations, 1)}  # as the model saw them
    by_key = {_key(location.path): location for location in state.locations}
    words = {scene.scene_id: set(_WORD.findall(_norm(scene.text))) for scene in group}
    seen: set[str] = set()
    for item in response.scenes:
        scene_id = scene_numbers.get(item.scene)
        if scene_id not in words:
            continue
        if scene_id not in seen:  # the answer's places replace what an earlier reading left
            seen.add(scene_id)
            state.scene_locations[scene_id] = []
        chosen = state.scene_locations[scene_id]
        for element in item.locations:
            for parts in _paths(element, numbers, state.glued):
                if len(chosen) >= SCENE_PLACES:
                    break
                key = normalize(parts)
                location = by_key.get(key)
                if location is None:
                    location = CatalogueLocation(ref=f'newloc{1 + sum(not known.existing for known in state.locations)}',
                                                 path=' / '.join(parts))
                    state.locations.append(location)
                    by_key[key] = location
                if all(known.ref != location.ref for known in chosen):
                    chosen.append(SceneLocation(ref=location.ref, suggested=_named(location.path, words[scene_id])))


def _apply_entries(state: ExtractState, response: 'PlacesResponse', group: list[SceneProse],
                   scene_numbers: Mapping[str, str], places: Mapping[str, str], entry_numbers: Mapping[str, str]) -> None:
    """LOCATION-ENTRIES §5: the answer's entries with their short ids resolved, appended to `state.entries` in order.
    Counted in `dropped` and never shown to later groups: an entry with an unknown `s<N>` (or one outside the group),
    `l<N>` or `e<N>` in `same_as`, and one the rule of §4.2 drops without looking at cards — an aspect outside
    SETTING_ASPECTS, a text empty, over ENTRY_TEXT_LIMIT or with a line break, a `source` other than prose/plan, a quote
    empty or not a substring of that text of its scene after `norm`. Repeats and conflicts need the cards: the proposal
    decides them (`location_setting.propose_setting`)."""
    from ..location_entries import ENTRY_TEXT_LIMIT, norm
    from ..location_setting import SETTING_ASPECTS
    texts = {scene.scene_id: {'prose': norm(scene.text), 'plan': norm(scene.plan)} for scene in group}
    for item in response.entries:
        scene_id, place = scene_numbers.get(item.scene), places.get(item.place)
        same_as = None if item.same_as is None else entry_numbers.get(item.same_as)
        text, quote = item.text.strip(), norm(item.quote)
        usable = (scene_id in texts and item.aspect in SETTING_ASPECTS and 0 < len(text) <= ENTRY_TEXT_LIMIT
                  and '\n' not in text and '\r' not in text and item.source in ('prose', 'plan') and bool(quote)
                  and quote in texts[scene_id][item.source])
        if not usable or place is None or (item.same_as is not None and same_as is None):
            state.dropped += 1
            continue
        state.entries.append({'key': f'pr{len(state.entries) + 1}', 'scene': scene_id, 'place': place,
                              'aspect': item.aspect, 'text': item.text, 'quote': item.quote, 'source': item.source,
                              'same_as': same_as})


def apply_group(state: ExtractState, response: 'ExtractResponse | PlacesResponse', group: list[SceneProse], *,
                scene_numbers: Mapping[str, str], card_numbers: Mapping[str, str],
                entry_numbers: Mapping[str, str] | None = None) -> ExtractState:
    """The state after one group's response (CHARACTER-EXTRACT validation); `state` itself is not changed.
    `scene_numbers` maps `s<N>` to scene ids and `card_numbers` maps `c<N>` to card refs (see `short_ids`).
    A `PlacesResponse` (LOCATION-ENTRIES §5) changes no cards or casts: it gives the scenes' places, as an answer of
    `all` does, and its entries (`_apply_entries`) with `l<N>` as the model saw the catalogue (before this answer's new
    places) and `entry_numbers` mapping `e<N>` as the context showed them (`places_catalogue`); never renumbered here.
    A place maps to its catalogue ref: a card id, or `newloc<N>` for a place this run found."""
    result = state.model_copy(deep=True)
    if isinstance(response, PlacesResponse):
        places = {f'l{number}': location.ref for number, location in enumerate(result.locations, 1)}
        _apply_locations(result, response, group, scene_numbers)
        _apply_entries(result, response, group, scene_numbers, places, entry_numbers or {})
        result.groups_done += 1
        return result
    prepared = _prepare(group)
    index = MentionIndex('\n\n'.join(scene.text for scene in group))
    by_ref = {card.ref: card for card in result.catalogue}
    refs = {short: ref for short, ref in card_numbers.items() if ref in by_ref}
    group_ids = {scene.scene_id for scene in group}
    keys: dict[str, str] = {}
    seen_keys: set[str] = set()
    for new in response.new_cards:
        if new.key in refs or new.key in seen_keys:
            continue  # a key that names a known card or an earlier new card is ambiguous: the card is not taken
        seen_keys.add(new.key)
        target = _owner(result, new.name)
        if target is not None:  # a duplicate: only its names count, its quotes are dropped
            _add_names(result, target, new.other_names, index)
            keys[new.key] = target.ref
            continue
        quotes: list[QuoteRef] = []
        for quote in new.quotes:
            hit = _find(prepared, quote)
            if hit and all(hit.quote != known.quote for known in quotes):
                quotes.append(QuoteRef(version_id=hit.version_id, scene_id=hit.scene_id, quote=hit.quote))
        if not quotes:
            continue  # a card without a verbatim quote is not proposed
        card = CatalogueCard(ref=f'new{1 + sum(not item.existing for item in result.catalogue)}', name=new.name,
                             names=[new.name], quotes=quotes, first_scene_id=quotes[0].scene_id)
        result.catalogue.append(card)
        _add_names(result, card, new.other_names, index)
        keys[new.key] = card.ref
        by_ref[card.ref] = card

    def resolve(short):
        return keys.get(short) or refs.get(short)
    for update in response.card_updates:
        card = by_ref.get(refs.get(update.id, ''))
        if card is not None:
            _add_names(result, card, update.other_names, index)
    for item in response.scenes:
        scene_id = scene_numbers.get(item.scene)
        if scene_id not in group_ids:
            continue
        cast = result.casts.setdefault(scene_id, [])
        for short in item.participants:
            ref = resolve(short)
            if ref and ref not in cast:
                cast.append(ref)
    best: dict[str, float] = {}
    for candidate in response.protagonist_candidates:
        ref = resolve(candidate.id)
        if ref:
            best[ref] = max(best.get(ref, 0.0), candidate.score)
    for ref, score in best.items():
        result.scores[ref] = result.scores.get(ref, 0.0) + score
    _apply_locations(result, response, group, scene_numbers)
    result.groups_done += 1
    return result


# ---------------------------------------------------------------- proposal

def _locations(state: ExtractState, scenes_meta: Mapping[str, SceneMeta], place_ids: Mapping[str, str]) -> list[dict]:
    """Spec 2, 4.1: the places of every eligible scene that it does not hold yet, compared by canonical card."""
    by_ref = {location.ref: location for location in state.locations}
    result = []
    for scene_id in state.scene_order:
        meta = scenes_meta.get(scene_id)
        if meta is None or not meta.location_eligible:
            continue
        held, places = set(meta.locations), []
        for item in state.scene_locations.get(scene_id, []):
            location = by_ref.get(item.ref)
            card = place_ids.get(item.ref, item.ref)
            if location is None or card in held:
                continue
            held.add(card)
            places.append({'ref': location.ref, 'path': location.path, 'new': not location.existing,
                           'suggested': item.suggested})
        if places:
            result.append({'scene_id': scene_id, 'mode': 'add' if meta.locations else 'set', 'places': places})
    return result


def finalize(state: ExtractState, scenes_meta: Mapping[str, SceneMeta], has_author_protagonist: bool,
             place_ids: Mapping[str, str] | None = None, scope: str = 'all') -> dict:
    """The proposal of CHARACTER-EXTRACT (spec 4.1) without `source`, `fingerprint`, `partial` and `cost_usd`.
    `place_ids` maps a catalogue location ref to the canonical card it stands for (the ref itself by default).
    `scope='places'` (LOCATION-ENTRIES §5) proposes no cards, names, protagonist or casts: only the places of scenes
    (its entries and conflicts are `propose_entries`, added by the caller)."""
    if scope == 'places':
        return {'cards': [], 'name_updates': [], 'protagonist': None, 'casts': [],
                'locations': _locations(state, scenes_meta, place_ids or {}),
                'skipped_scenes': [{'scene_id': scene_id, 'reason': reason} for scene_id, reason in state.skipped],
                'calls': state.calls}
    names = lambda card: [item.model_dump() for item in card.added_names]
    cards = [{'key': card.ref, 'name': card.name, 'other_names': names(card),
              'quotes': [quote.model_dump() for quote in card.quotes], 'first_scene_id': card.first_scene_id}
             for card in state.catalogue if not card.existing]
    name_updates = [{'card_id': card.ref, 'names': names(card)}
                    for card in state.catalogue if card.existing and card.added_names]
    protagonist = None
    if not has_author_protagonist:
        order = {card.ref: number for number, card in enumerate(state.catalogue)}
        sums = {ref: round(score, 6) for ref, score in state.scores.items() if ref in order}  # 0.7+0.2+0.1 is 0.9999999999999999
        top = sorted(sums, key=lambda ref: (-sums[ref], order[ref]))[:PROTAGONIST_CANDIDATES]
        if top and sums[top[0]] >= PROTAGONIST_THRESHOLD:
            protagonist = {'ref': top[0], 'scores': [{'ref': ref, 'score': sums[ref]} for ref in top]}
    casts = []
    for scene_id, participants in state.casts.items():
        meta = scenes_meta.get(scene_id)
        if meta is None or not meta.cast_eligible:
            continue
        missing = [ref for ref in participants if ref not in meta.cast]
        if missing:
            casts.append({'scene_id': scene_id, 'mode': 'add' if meta.cast else 'set', 'participants': missing})
    return {'cards': cards, 'name_updates': name_updates, 'protagonist': protagonist, 'casts': casts,
            'locations': _locations(state, scenes_meta, place_ids or {}),
            'skipped_scenes': [{'scene_id': scene_id, 'reason': reason} for scene_id, reason in state.skipped],
            'calls': state.calls}


# ---------------------------------------------------------------- entries of the pass over places

def _proposal_ids():
    """Scratch ids of the proposal: `pe<N>` for a new entry, `pc<N>` for a new conflict (deterministic, so the
    proposal's fingerprint does not move between two publications of one state)."""
    counts = {'le_': 0, 'lc_': 0}

    def new_id(prefix: str) -> str:
        counts[prefix] += 1
        return f"{'pe' if prefix == 'le_' else 'pc'}{counts[prefix]}"
    return new_id


def _holder(cards, entry_or_conflict_id: str, conflicts: bool = False):
    for card in cards:
        for item in (card.conflicts if conflicts else card.entries):
            if item.id == entry_or_conflict_id:
                return card, item
    raise KeyError(entry_or_conflict_id)


NOT_OFFERED_SHOWN = 100


def propose_entries(state: ExtractState, cards: list['StoryLocation'], positions: Mapping[str, int],
                    texts: Mapping[str, Mapping[str, str]], allowed: Mapping[str, set[str] | None] | None = None) -> dict:
    """LOCATION-ENTRIES §5: the entries and conflicts of a proposal of `scope='places'`.

    `state.entries` quoted from prose, in scene order (`positions`: the active scenes), then those quoted from a plan, in
    scene order (so a fact of the prose becomes the entry and another text of a plan a conflict with it, not the other
    way round; a plan item the prose confirms is a repeat of the prose one), go through the rule of §4.2 with the origin
    `model` (`propose_item`) one by one on a copy of `cards`: each sees what the earlier ones added. `texts` maps a scene
    id to `{'prose': …, 'plan': …}` as the run read them. `same_as` `pr<N>` is the entry the earlier proposal `pr<N>`
    gave or repeated (none: no `same_as`). A plan item comes after the prose items that confirm it: an item with no
    such `same_as` takes the entry of the first item, in the order processed, that named it in its own `same_as` and
    gave or repeated an entry, or that named the same `pr<N>` as it does (another prose item confirming the same plan
    item); a namer that was dropped names nothing.
    - A new entry is a row `{id: 'pe<N>', scene_id, card_id, path, aspect, text, quote, source, sources, selected}`;
      a later item that repeats it adds `{scene_id, quote, kind}` to its `sources` (one per scene and kind), and it is
      `selected` when any of them is prose (a plan quote mixes the stable with the passing).
    - A new conflict is a row `{id: 'pc<N>', scene_id, card_id (the card holding it), path, aspect, text, quote, source,
      against, selected: source == 'prose'}`; `against` is `{proposal_entry: 'pe<N>'}` on an entry of this proposal,
      else `{entry_id, text}`.
    - A text that says nothing (`says_nothing`) or is a part of an entry current for its scene (`is_part`) goes to
      `not_offered` ({path, aspect, text, reason: 'empty' | 'part', existing}, at most NOT_OFFERED_SHOWN) and changes no card.
    - `actions` of a conflict: what the author may decide at once (`conflict_actions`); `existing_start_scene_id`: the
      scene the text it is raised against starts at (None: the beginning).
    - Repeats are not proposed (a text the author refused is one too): `entries_repeats` counts them. `entries_dropped` counts the items dropped in the run
      (`state.dropped`), for a place that is not a card of the book (`newloc<N>`, or gone), for a scene no longer active,
      by the rule, over the card's limit, or on a card outside `allowed` of its scene (the canonical cards under the top
      places the scene has or is offered; None or no key: not checked)."""
    from ..location_entries import available_from, current_entries, is_part, merge_group, norm, says_nothing, standing
    from ..location_setting import propose_item
    from ..locations import canonical
    from ..storage.locations import conflict_actions
    new_id = _proposal_ids()
    not_offered: dict[tuple, dict] = {}

    def told(place, aspect, text, scene_id) -> dict | None:
        """Why a new text is not worth asking about: it only names its aspect, or is a part of what the scene already has."""
        if says_nothing(aspect, text):
            return {'reason': 'empty', 'existing': None}
        view = {card.id: card for card in current}
        card_id = canonical({card.id: card.merged_into for card in current}, place)
        whole = next((entry for entry in current_entries(view, [card_id], positions, positions[scene_id])[card_id]
                      if entry.aspect == aspect and is_part(text, entry.text)), None)
        return None if whole is None else {'reason': 'part', 'existing': whole.text, 'entry_id': whole.id}
    current = list(cards)
    keys = {item['key'] for item in state.entries}
    given: dict[str, str] = {}  # `pr<N>` -> the entry it gave or repeated
    rows: dict[str, dict] = {}
    conflicts: list[dict] = []
    repeats, dropped = 0, state.dropped
    dropped += sum(item['scene'] not in positions for item in state.entries)
    items = sorted((item for item in state.entries if item['scene'] in positions),
                   key=lambda item: (item['source'] != 'prose', positions[item['scene']]))
    named: dict[str, str] = {}  # `pr<N>` -> the entry of the first processed item that named it and gave or repeated one
    for item in items:
        scene_id = item['scene']
        by_id = {card.id: card for card in current}
        if item['place'] not in by_id:
            dropped += 1
            continue
        places = (allowed or {}).get(scene_id)
        if places is not None and canonical({card.id: card.merged_into for card in current}, item['place']) not in places:
            dropped += 1
            continue
        same_as = item['same_as']
        if same_as in keys:
            same_as = given.get(same_as)
        if same_as is None and item['key'] in named:
            same_as = named[item['key']]
        if same_as is None and item['same_as'] in named:  # another prose item confirming the same plan item
            same_as = named[item['same_as']]
        evidence = {'scene_id': scene_id, 'quote': item['quote'], 'kind': item['source']}
        kind, outcome = propose_item(current, scene_id, positions, texts[scene_id], item['place'], item['aspect'],
                                     item['text'], item['quote'], item['source'], same_as, new_id)
        if kind in ('dropped', 'over_cap'):
            dropped += 1
            continue
        known = told(item['place'], item['aspect'], item['text'], scene_id) if kind in ('added', 'conflict') else None
        if known is not None:
            path = by_id[canonical({card.id: card.merged_into for card in current}, item['place'])].path
            whole = known.pop('entry_id', None)
            if whole is not None:  # a later item that names this one means the entry that has its words
                given[item['key']] = whole
                if item['same_as'] in keys:
                    named.setdefault(item['same_as'], whole)
            not_offered.setdefault((path, item['aspect'], norm(item['text'])), {
                'path': path, 'aspect': item['aspect'], 'text': item['text'], **known})
            continue
        before = {entry.id: entry.sources for card in current for entry in card.entries}
        current = outcome.cards
        if kind == 'added':
            card, entry = _holder(current, outcome.added_ids[0])
            given[item['key']] = entry.id
            rows[entry.id] = {'id': entry.id, 'scene_id': scene_id, 'card_id': card.id, 'path': card.path,
                              'aspect': entry.aspect, 'text': entry.text, 'quote': item['quote'],
                              'source': item['source'], 'sources': [evidence]}
        elif kind == 'conflict':
            card, conflict = _holder(current, outcome.conflict_ids[0], conflicts=True)
            _, against = _holder(current, conflict.entry_id)
            conflicts.append({'id': conflict.id, 'scene_id': scene_id, 'card_id': card.id, 'path': card.path,
                              'aspect': conflict.aspect, 'text': conflict.text, 'quote': item['quote'],
                              'source': item['source'],
                              'against': ({'proposal_entry': against.id} if against.id in rows
                                          else {'entry_id': against.id, 'text': against.text}),
                              'selected': item['source'] == 'prose'})
        else:
            repeats += 1
            merged = {card.id: card.merged_into for card in current}
            group = set(merge_group({card.id: card for card in current}, canonical(merged, item['place'])))
            moved = [entry.id for card in current for entry in card.entries
                     if entry.id in before and entry.sources != before[entry.id]]
            target = next(iter(moved), None) or (same_as if same_as in rows else None) or next(
                (row['id'] for row in rows.values() if row['card_id'] in group and row['aspect'] == item['aspect']
                 and norm(row['text']) == norm(item['text'])), None)
            if target is not None:
                given[item['key']] = target
            if target in rows and all((known['scene_id'], known['kind']) != (scene_id, item['source'])
                                      for known in rows[target]['sources']):
                rows[target]['sources'].append(evidence)
        if item['same_as'] in keys and item['key'] in given:
            named.setdefault(item['same_as'], given[item['key']])
    entries = [{**row, 'selected': any(source['kind'] == 'prose' for source in row['sources'])} for row in rows.values()]
    held = {entry.id: entry for card in current for entry in card.entries}
    raised = {conflict.id: conflict for card in current for conflict in card.conflicts}
    for row in conflicts:  # on the cards as they would be with every entry taken: the anchor may have moved
        entry = held[raised[row['id']].entry_id]
        by_id = {card.id: card for card in current}
        stands = standing(by_id, canonical({card.id: card.merged_into for card in current}, row['card_id']), positions)
        row['actions'] = conflict_actions(raised[row['id']], entry, positions, stands)
        row['existing_start_scene_id'] = available_from(entry, stands, positions)[1]
    return {'entries': entries, 'conflicts': conflicts, 'not_offered': list(not_offered.values())[:NOT_OFFERED_SHOWN],
            'entries_repeats': repeats, 'entries_dropped': dropped}
