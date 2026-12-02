"""FACT-CHECK: the values the stages exchange."""
import json
from dataclasses import dataclass

from ..model_json import unwrap_model_json


@dataclass(frozen=True)
class Record:
    id: str  # the short id the request shows
    text: str
    quote: str
    origin: str  # the label of the scene the record comes from


@dataclass(frozen=True)
class Tag:
    entities: tuple[str, ...]
    category: str


@dataclass(frozen=True)
class Pair:
    own: str
    book: str
    explanation: str
    confidence: int


def read_answer(raw: str) -> dict:
    """The JSON object of an answer; ValueError when it is anything else."""
    data = json.loads(unwrap_model_json(raw))
    if not isinstance(data, dict):
        raise ValueError('Відповідь не є об’єктом JSON')
    return data


def answer_list(raw: str, key: str) -> list[dict]:
    """The list of objects under `key` of an answer; ValueError when there is none."""
    items = read_answer(raw).get(key)
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        raise ValueError(f'Відповідь не має списку {key}')
    return items
