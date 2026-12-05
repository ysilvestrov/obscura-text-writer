"""ONBOARDING-BUNDLES (spec 2026-12-05 §3): the built-in OpenRouter bundles — three role sets with fallback candidates."""
import json
from importlib import resources
from typing import Literal

from pydantic import Field

from ..domain import DomainModel

BUNDLE_ROLES = ('planner', 'writer', 'editor', 'memory')


class Candidate(DomainModel):
    model: str = Field(min_length=1)
    reasoning: Literal['none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max'] | None = None
    max_output_tokens: int = Field(ge=1)
    context_tokens: int = Field(ge=512)


class Bundle(DomainModel):
    id: Literal['cheap', 'balanced', 'best']
    name: dict[Literal['uk', 'en'], str]
    description: dict[Literal['uk', 'en'], str]
    roles: dict[Literal['planner', 'writer', 'editor', 'memory'], list[Candidate]]


class BundleFile(DomainModel):
    data_version: int = Field(ge=1)
    checked: str = Field(pattern=r'^\d{4}-\d{2}-\d{2}$')  # ISO date of the last check against the live catalog
    bundles: list[Bundle]


def load_bundles() -> BundleFile:
    """The bundles shipped with the app (`resources/openrouter_bundles.json`, also inside the frozen Store build)."""
    text = resources.files(__package__).joinpath('resources/openrouter_bundles.json').read_text(encoding='utf-8')
    return BundleFile.model_validate(json.loads(text))
