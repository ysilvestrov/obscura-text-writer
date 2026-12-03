"""FACT-CHECK: system texts and answer schemas of the four stages; the English ones are those of the bench."""
import hashlib
import json
from importlib.resources import files

from ..language import load_prompt

PROMPTS = {'fact_tags': 'fact_tags_v1', 'fact_canon': 'fact_canon_v1', 'fact_arbiter': 'fact_arbiter_v2', 'fact_judge': 'fact_judge_v1'}
# Categories are data with an id of their own, so a genre pack can bring another list.
CATEGORIES = json.loads(files('storygen.generation').joinpath('resources', 'fact_categories_v1.json').read_text(encoding='utf-8'))
CATEGORY_NAMES = tuple(item['name'] for item in CATEGORIES['categories'])
# A role without response_format gets the shape of the answer in words: not the measured path.
JSON_LINE = {'en': 'Answer with JSON only, matching this JSON Schema:', 'uk': 'Відповідай лише JSON за цією JSON Schema:'}
EXAMPLE = {'en': 'e.g.', 'uk': 'напр.'}


def _object(**properties):
    return {'type': 'object', 'additionalProperties': False, 'required': list(properties), 'properties': properties}


def _array(items):
    return {'type': 'array', 'items': items}


STRING = {'type': 'string'}
SCHEMAS: dict[str, dict] = {
    'fact_tags': _object(labels=_array(_object(id=STRING, entities=_array(STRING), category={**STRING, 'enum': list(CATEGORY_NAMES)}))),
    'fact_canon': _object(groups=_array(_object(canonical=STRING, names=_array(STRING)))),
    'fact_arbiter': _object(pairs=_array(_object(scene_fact=STRING, book_fact=STRING, explanation=STRING, confidence={'type': 'integer'}))),
    'fact_judge': _object(decisions=_array(_object(n={'type': 'integer'}, decision={**STRING, 'enum': ['keep', 'drop']}, reason=STRING))),
}


def _category_lines(language: str) -> str:
    lines = []
    for item in CATEGORIES['categories']:
        examples = '; '.join(item['examples'][language])
        lines.append(f"- {item['name']}: {item['description'][language]}" + (f' ({EXAMPLE[language]} {examples})' if examples else ''))
    return '\n'.join(lines)


def stage_system(stage: str, language: str, response_mode: str) -> str:
    text = load_prompt(PROMPTS[stage], language).strip()
    if stage == 'fact_tags':
        text += '\n' + _category_lines(language)
    if response_mode == 'json_schema':
        return text
    schema = json.dumps(SCHEMAS[stage], ensure_ascii=False, separators=(',', ':'))
    return f'{text}\n\n{JSON_LINE[language]}\n{schema}'


def prompt_id(stage: str, language: str) -> str:
    payload = stage_system(stage, language, 'prompt_json')  # the text and the schema
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()[:12]
