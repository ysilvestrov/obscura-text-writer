"""MEMORY-ENTITIES-S08: the pure core of entity marking (no IO): short-ID texts of a group, the response contract and the
resolution of its short IDs, greedy groups."""
import json
from dataclasses import asdict, dataclass
from typing import Callable

from pydantic import BaseModel, Field, ValidationError

CATEGORY_LABELS = {
    'uk': {'facts': 'факт', 'open_threads': 'лінія', 'timeline': 'хронологія', 'character_states': 'стан'},
    'en': {'facts': 'fact', 'open_threads': 'thread', 'timeline': 'timeline', 'character_states': 'state'},
}
MAX_GROUP_RECORDS = 60
MARK_PROTOCOL = 'Відповідь розмітки не відповідає контракту'
_WORDS = {
    'uk': {'scene': 'сцена', 'needed': 'потрібно', 'participants': 'учасники', 'locations': 'локації', 'other': 'інші імена',
           'cards': 'Каталог персонажів:', 'places': 'Каталог локацій:', 'empty': '(порожньо)'},
    'en': {'scene': 'scene', 'needed': 'needed', 'participants': 'participants', 'locations': 'locations', 'other': 'other names',
           'cards': 'Character catalogue:', 'places': 'Location catalogue:', 'empty': '(empty)'},
}


@dataclass(frozen=True)
class EntityRecord:
    claim_id: str
    category: str
    text: str
    quote: str | None
    scene_id: str
    scene_number: int
    source_version_id: str
    needs_participants: bool
    needs_locations: bool
    slot: str | None = None  # the constant field of a state and the name of its hero's card
    owner: str | None = None

    def to_json(self) -> dict:
        return asdict(self)

    @classmethod
    def from_json(cls, data) -> 'EntityRecord':
        # A run stopped before the fields appeared has a checkpoint without them.
        return cls(**{name: data[name] for name in cls.__dataclass_fields__ if name in data})


@dataclass(frozen=True)
class Catalogue:
    cards: tuple[tuple[str, str, tuple[str, ...]], ...]  # (card_id, name, other_names)
    locations: tuple[tuple[str, str], ...]  # (location_id, path)

    def card_numbers(self) -> dict[str, str]:
        return {f'c{n}': card[0] for n, card in enumerate(self.cards, 1)}

    def location_numbers(self) -> dict[str, str]:
        return {f'l{n}': place[0] for n, place in enumerate(self.locations, 1)}

    def to_json(self) -> dict:
        return {'cards': [[i, name, list(others)] for i, name, others in self.cards],
                'locations': [[i, path] for i, path in self.locations]}

    @classmethod
    def from_json(cls, data) -> 'Catalogue':
        return cls(cards=tuple((i, name, tuple(others)) for i, name, others in data['cards']),
                   locations=tuple((i, path) for i, path in data['locations']))


def catalogue_text(catalogue: Catalogue, language: str) -> str:
    words = _WORDS[language]
    cards = [f'c{n}: {name}' + (f'; {words["other"]}: {", ".join(others)}' if others else '')
             for n, (_, name, others) in enumerate(catalogue.cards, 1)]
    places = [f'l{n}: {path}' for n, (_, path) in enumerate(catalogue.locations, 1)]
    return '\n\n'.join(f'{title}\n' + '\n'.join(lines or [words['empty']])
                       for title, lines in ((words['cards'], cards), (words['places'], places)))


def records_text(records: list[EntityRecord], language: str) -> str:
    from .projection import slot_label
    words = _WORDS[language]
    lines = []
    for n, record in enumerate(records, 1):
        needed = [words[name] for name, wanted in (('participants', record.needs_participants), ('locations', record.needs_locations)) if wanted]
        label = f'{CATEGORY_LABELS[language][record.category]}, {words["scene"]} {record.scene_number}'
        if needed:
            label += f'; {words["needed"]}: {", ".join(needed)}'
        quote = f' — «{record.quote}»' if record.quote else ''
        lines.append(f'r{n} [{label}]: {slot_label(record.slot, record.owner, language)}{record.text}{quote}')
    return '\n'.join(lines)


class EntityAnswer(BaseModel, extra='forbid'):
    record: str
    participants: list[str] = Field(default_factory=list, max_length=50)
    locations: list[str] = Field(default_factory=list, max_length=20)


class EntityResponse(BaseModel, extra='forbid'):
    records: list[EntityAnswer] = Field(max_length=500)


def _pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError('повторний ключ JSON')
        result[key] = value
    return result


def _invalid_constant(value):
    raise ValueError('нечислова константа JSON')


def parse_entity_response(text: str) -> EntityResponse:
    """The JSON object of the contract (one model-only code fence is unwrapped, duplicate keys and NaN/Infinity are
    refused, as in the sibling stages); anything else is a protocol failure with a short reason."""
    from ..model_json import unwrap_model_json
    try:
        return EntityResponse.model_validate(
            json.loads(unwrap_model_json(text), object_pairs_hook=_pairs, parse_constant=_invalid_constant))
    except ValidationError as error:
        first = error.errors()[0]
        place = '.'.join(str(part) for part in first['loc'])
        raise ValueError(f'{MARK_PROTOCOL}: {place or "корінь"} — {first["msg"]}') from None
    except json.JSONDecodeError as error:
        raise ValueError(f'{MARK_PROTOCOL}: не JSON ({error.msg})') from None
    except (ValueError, TypeError, RecursionError) as error:
        raise ValueError(f'{MARK_PROTOCOL}: {error}') from None


def resolve_answers(response: EntityResponse, records: list[EntityRecord], catalogue: Catalogue) -> dict[str, tuple[list[str], list[str]]]:
    """`r<N>` → claim_id, `c<N>`/`l<N>` → IDs. Unknown short IDs and records are dropped, repeats removed in order, a field
    that was not asked for (Р30) is empty; a record without an answer is not in the result."""
    claims = {f'r{n}': record for n, record in enumerate(records, 1)}
    cards, places = catalogue.card_numbers(), catalogue.location_numbers()
    found: dict[str, tuple[list[str], list[str]]] = {}
    for answer in response.records:
        record = claims.get(answer.record.strip().lower())
        if record is None:
            continue
        people, where = found.setdefault(record.claim_id, ([], []))
        if record.needs_participants and record.category != 'character_states':
            people.extend(i for short in answer.participants if (i := cards.get(short.strip().lower())) and i not in people)
        if record.needs_locations:
            where.extend(i for short in answer.locations if (i := places.get(short.strip().lower())) and i not in where)
    return found


def plan_entity_groups(records: list[EntityRecord], fits: Callable[[list[EntityRecord]], bool],
                       max_records: int = MAX_GROUP_RECORDS) -> tuple[list[list[EntityRecord]], list[EntityRecord]]:
    """Greedy groups in order; a record that does not fit even alone goes to the second list."""
    groups, unfit, group = [], [], []
    for record in records:
        if group and len(group) < max_records and fits(group + [record]):
            group.append(record)
            continue
        if group:
            groups.append(group)
            group = []
        if fits([record]):
            group = [record]
        else:
            unfit.append(record)
    if group:
        groups.append(group)
    return groups, unfit
