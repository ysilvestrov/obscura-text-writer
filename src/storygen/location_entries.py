"""LOCATION-ENTRIES: the stable setting of a place (aspect + text + availability + origin) on a location card."""
import re
import unicodedata
from typing import Literal

from pydantic import Field, model_validator

from .domain import DomainModel

ASPECTS = ('layout','floor','walls','ceiling','windows','doors','furniture','appliances','lighting','finish',
           'smell_sound','general')
SINGLE_ASPECTS = frozenset({'floor','walls','ceiling'})
ASPECT_LABELS = {
    'uk':dict(zip(ASPECTS,('планування','покриття підлоги','стіни','стеля','вікна','двері','меблі','техніка',
                           'освітлення','оздоблення','запах і звук','загальне'))),
    'en':dict(zip(ASPECTS,('layout','floor covering','walls','ceiling','windows','doors','furniture','appliances',
                           'lighting','finish','smell and sound','general'))),
}
ENTRY_TEXT_LIMIT = 300
GENERAL_TEXT_LIMIT = 2000
ENTRIES_PER_CARD = 200
SOURCES_PER_ENTRY = 20


class EntrySource(DomainModel):
    scene_id: str
    quote: str


class LocationEntry(DomainModel):
    id: str = Field(min_length=1)
    aspect: Literal[*ASPECTS]
    text: str = Field(min_length=1)
    availability: Literal['timeless','from_scene']
    available_from_scene_id: str | None = None
    origin: Literal['imported','author','model','memory']
    sources: list[EntrySource] = Field(default_factory=list,max_length=SOURCES_PER_ENTRY,exclude_if=lambda value: not value)

    @model_validator(mode='after')
    def valid_entry(self):
        if not self.id.strip() or not self.text.strip():raise ValueError('Порожня відомість місця')
        limit=GENERAL_TEXT_LIMIT if self.aspect=='general' else ENTRY_TEXT_LIMIT
        if len(self.text)>limit:raise ValueError(f'Відомість місця довша за {limit} знаків')
        if (self.availability=='from_scene')!=bool(self.available_from_scene_id):
            raise ValueError('Оберіть першу сцену лише для from_scene')
        if self.origin in ('model','memory') and not self.sources:
            raise ValueError('Відомість моделі чи пам’яті потребує джерела')
        return self


class LocationConflict(DomainModel):
    id: str = Field(min_length=1)
    aspect: Literal['floor','walls','ceiling']
    entry_id: str = Field(min_length=1)
    text: str
    quote: str
    scene_id: str | None = None
    origin: Literal['imported','model','memory']
    status: Literal['open','kept'] = 'open'


def norm(text: str) -> str:
    text=unicodedata.normalize('NFC',text or '')
    text=re.sub(r'[‐-―−-]','-',text);text=re.sub(r"[’ʼ'`]","'",text);text=re.sub(r'[«»„“”"*_#]','',text)
    return re.sub(r'\s+',' ',text).strip().strip(' .…').lower()
