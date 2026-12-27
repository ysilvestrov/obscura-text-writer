"""FACT-CHECK: the values the stages exchange."""
import json
from dataclasses import dataclass
from typing import Literal

from pydantic import Field

from ..domain import DomainModel
from ..model_json import unwrap_model_json


@dataclass(frozen=True)
class Record:
    id: str  # the short id the request shows
    text: str
    quote: str
    origin: str  # the label of the scene the record comes from
    label: str = ''  # FACT-CHECK-S13: whose constant field it is and which one, «Анна · одяг: »

    @property
    def line(self) -> str:
        """The record as a request shows it."""
        return self.label + self.text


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


class FactTagRow(DomainModel):
    entities: list[str]
    category: str = Field(min_length=1)
    model: str
    prompt_id: str


class FactCanon(DomainModel):
    """The merged names of a story, over every tagged record of it."""
    names_sha: str
    model: str
    prompt_id: str
    map: dict[str, str]


class FactSide(DomainModel):
    claim_id: str
    text: str = Field(min_length=1)
    quote: str  # empty: a record of the author


class FindingJudge(DomainModel):
    """Valid while the prose of the scene and the paragraph of the source are the ones it read."""
    decision: Literal['keep', 'drop']
    reason: str
    model: str
    prompt_id: str
    scene_prose_sha: str
    source_paragraph_sha: str
    at: str


class FactFinding(DomainModel):
    story_id: str
    scene_id: str
    own: FactSide
    source: str  # a scene id or 'series_start'
    book: FactSide
    confidence: int = Field(ge=0, le=100)
    explanation: str
    dismissed_at: str | None
    judge: FindingJudge | None
    run_id: str
    attempt_id: str


class FactCoverage(DomainModel):
    """The last check of a scene."""
    story_id: str
    scene_id: str
    input_fingerprint: str
    records_sha: str
    models: dict[str, str]
    prompts: dict[str, str]
    finding_keys: list[str]
    scenes_without_facts: int = Field(ge=0)
    state: Literal['complete', 'partial']
    reasons: list[str]
    run_id: str
    at: str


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
