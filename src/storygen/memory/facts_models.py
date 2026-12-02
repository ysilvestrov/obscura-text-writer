"""MEMORY-FACTS: the stable facts of one scene, a layer of its own next to the memory journal."""
from typing import Literal

from pydantic import Field, model_validator

from ..domain import DomainModel
from .journal import MemoryEvent


class FactsSettings(DomainModel):
    provider: str
    model: str
    effort: str | None = None


class MemoryFacts(DomainModel):
    schema_version: Literal[1] = 1
    prose_version_id: str = Field(min_length=1)
    pass_id: str = Field(min_length=1)
    settings: FactsSettings
    events: list[MemoryEvent] = Field(default_factory=list)

    @model_validator(mode='after')
    def stable_facts(self):
        for event in self.events:
            if event.operation != 'add' or event.category != 'facts' or event.quote is None:
                raise ValueError('Доповнення пам’яті містить лише нові факти з цитатами')
            if event.source_version_id != self.prose_version_id:
                raise ValueError('Факт доповнення має спиратися на прозу своєї сцени')
        if len({event.claim_id for event in self.events}) != len(self.events):
            raise ValueError('Повтор claim ID')
        return self
