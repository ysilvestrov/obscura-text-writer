"""Answer of the literary editor (LITERARY-EDITOR): notes on a scene, each with verbatim quotes and an explanation."""
from typing import Annotated

from pydantic import AfterValidator, Field, ValidationError

from ..domain import DomainModel
from ..model_json import unwrap_model_json

SCHEMA_MISMATCH = 'Відповідь Літературного редактора не відповідає схемі'
REFUSED = 'Модель Літературного редактора відмовилася відповідати через зміст'
REASONING_LIMIT = ('Модель Літературного редактора витратила ліміт відповіді на міркування (reasoning) і не закінчила зауваг. '
                   'Вимкніть або зменште reasoning, підвищіть ліміт відповіді чи виберіть іншу модель у налаштуваннях ролі, '
                   'а потім повторіть перерваний етап.')
FAILURE_MESSAGES = {'protocol': SCHEMA_MISMATCH, 'refusal_content': REFUSED, 'refusal_unknown': REFUSED,
                    'output_limit': 'Відповідь Літературного редактора обірвано: вичерпано ліміт виводу',
                    'empty_output': 'Модель не дала відповіді'}


def _not_blank(value: str) -> str:
    if not value.strip():
        raise ValueError('Порожній текст')
    return value


Text = Annotated[str, AfterValidator(_not_blank)]


class LiteraryQuote(DomainModel):
    scene: int
    text: Text = Field(max_length=2000)


class LiteraryNote(DomainModel):
    title: Text = Field(max_length=200)
    quotes: list[LiteraryQuote] = Field(min_length=1, max_length=8)
    comment: Text = Field(max_length=4000)


class LiteraryResponse(DomainModel):
    notes: list[LiteraryNote] = Field(max_length=400)


def parse_literary(raw: str) -> LiteraryResponse:
    """The notes of the model; anything outside the contract is a failed attempt and writes nothing."""
    try:
        return LiteraryResponse.model_validate_json(unwrap_model_json(raw.strip()))
    except (ValidationError, ValueError) as exc:
        raise ValueError(SCHEMA_MISMATCH) from exc


def literary_violations(raw: str) -> list[str]:
    """Every breach of the contract with its place, for a chat that can correct its answer; empty for a valid one."""
    try:
        LiteraryResponse.model_validate_json(unwrap_model_json(raw.strip()))
    except ValidationError as error:
        return [f"{'.'.join(map(str, item['loc'])) or 'json'}: {item['msg']}" for item in error.errors(include_url=False, include_input=False)]
    except ValueError as error:
        return [f'json: {error}']
    return []
