"""R24-MESSAGES-S03 (#723): messages built from several reasons or from a nested one reach the English interface whole."""
import json
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict, ValidationError

from storygen.application.settings import AppSettings
from storygen.domain import SceneCreate, StoryCreate
from storygen.generation import editor_output, planner_output
from storygen.memory import diagnostics, violations
from storygen.memory.violations import MemoryViolations, Violation
from storygen.web.app import create_app
from storygen.web.localization import catalogs, diagnostic

JS = Path(__file__).parent / 'js'
SAMPLES = json.loads((JS / 'composed_texts.json').read_text(encoding='utf8'))
TEN_TITLES = '; '.join(f'Сцена {n} «{"а; " * 11}к» не має арки зі структури книги' for n in range(1, 11))
TEN_TITLES_EN = '; '.join(f'Scene {n} “{"а; " * 11}к” has no arc from the book structure' for n in range(1, 11))
MOON = '🌙' * 199  # one character here, two units of a JavaScript string
MOONS = (f'Сцена 2 «{MOON}» з частини «{MOON}» стоїть після сцена 1 «{MOON}» з частини «{MOON}; x»: частини мають іти по черзі; '
         'Сцена 3 «Бал» не має арки зі структури книги')
MOONS_EN = (f'Scene 2 “{MOON}” of part “{MOON}” comes after scene 1 “{MOON}” of part “{MOON}; x”: parts must go in order; '
            'Scene 3 “Бал” has no arc from the book structure')


@pytest.mark.req('R24-MESSAGES')
@pytest.mark.parametrize('text,english', [*SAMPLES, (TEN_TITLES, TEN_TITLES_EN), (MOONS, MOONS_EN)])
def test_composed_text_is_translated_whole(text, english):
    assert diagnostic(text, 'en') == english
    assert diagnostic(text, 'uk') == text


@pytest.mark.req('R24-MESSAGES')
def test_browser_translates_the_same_samples():
    result = subprocess.run(['node', str(JS / 'composed_texts.mjs')], capture_output=True, encoding='utf8', timeout=20)
    assert result.returncode == 0, result.stderr


@pytest.mark.req('R24-MESSAGES')
@pytest.mark.parametrize('start,english', [
    ('Оцінювання не підтверджене: ', 'The evaluation is not confirmed: '), ('Помилка пам’яті: ', 'Memory error: '),
    ('3 порушення: ', '3 порушення: '), ('Сцена 1 «', 'Сцена 1 «')])
def test_a_long_text_of_separators_stays_as_it_is(start, english):
    assert diagnostic(start + 'x; ' * 1950, 'en') == english + 'x; ' * 1950


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Item(Strict):
    category: int


class Operations(Strict):
    operations: list[Item]


class Edits(Strict):
    edits: list[Item]


class Brief(Strict):
    beats: list[str]
    objective: str


def invalid(model, data):
    with pytest.raises(ValidationError) as caught:
        model.model_validate(data)
    return caught.value


@pytest.mark.req('R24-MESSAGES')
def test_texts_of_the_real_builders_are_translated():
    memory = diagnostics.memory_error(invalid(Operations, {'operations': [{}], 'x': 1}))
    editor = editor_output.editor_failure(invalid(Edits, {'edits': [{}, {}]}))['message']
    planner = planner_output.planner_failure(invalid(Brief, {'beats': [1]}))['message']
    found = MemoryViolations([Violation('operations[0]', 'evidence_unknown'), Violation('$', 'ops_limit')])
    assert [diagnostic(text, 'en') for text in (f'Помилка пам’яті: {memory}', f'Помилка Стиліста: {editor}',
                                                f'Помилка Драматурга: {planner}', str(found))] == [
        'Memory error: Operation 1: category: Required field missing; Unexpected JSON field',
        'Copyeditor error: Edit 1: category: required field missing; Edit 2: category: required field missing',
        'Plotter error: beats[1]: Text is required; objective: Required field missing',
        '2 violations: Operation 1: Unknown memory evidence fragment (evidence_id); '
        'Response: Limit exceeded: up to 12 operations per response']


@pytest.mark.req('R24-MESSAGES')
def test_scene_cast_refusal_is_translated(tmp_path):
    from storygen.characters.context import validate_scene_participants
    from storygen.storage.repository import Repository
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Книга'))
    scene = repo.create_scene(story.id, SceneCreate(title='Сцена', beats='Персонажі: Анна, Борис'))
    with pytest.raises(ValueError) as caught:
        validate_scene_participants(repo.context_view(story.id), repo.get_story(story.id), repo.get_scene(scene.id))
    assert diagnostic(str(caught.value), 'en') == (
        'Check the scene cast in the plan or the cards: Unknown character: Анна; Unknown character: Борис')


@pytest.mark.req('R24-MESSAGES')
def test_structure_refusal_keeps_the_original(tmp_path):
    parts = [{'id': 'p1', 'title': 'Початок', 'arcs': [{'id': 'a1', 'title': 'А'}]},
             {'id': 'p2', 'title': 'Кінець', 'arcs': [{'id': 'b1', 'title': 'Б'}]}]
    with TestClient(create_app(AppSettings(data_dir=tmp_path)), base_url='http://127.0.0.1:8765') as client:
        repo = client.app.state.repo
        story = repo.create_story(StoryCreate(title='Книга'))
        scenes = [repo.create_scene(story.id, SceneCreate(title=title)) for title in ('Ніч; день', 'Ранок', 'Бал')]
        response = client.put(f'/api/stories/{story.id}/structure', headers={'accept-language': 'en'}, json={
            'parts': parts, 'scene_arcs': {scenes[0].id: 'b1', scenes[1].id: 'a1'},
            'expected_revision': repo.get_story(story.id).revision})
    assert response.json() == {
        'detail': 'Invalid data: Scene 2 “Ранок” of part “Початок” comes after scene 1 “Ніч; день” of part “Кінець”: '
                  'parts must go in order; Scene 3 “Бал” has no arc from the book structure',
        'detail_original': 'Некоректні дані: Сцена 2 «Ранок» з частини «Початок» стоїть після сцена 1 «Ніч; день» з частини «Кінець»: '
                           'частини мають іти по черзі; Сцена 3 «Бал» не має арки зі структури книги'}


@pytest.mark.req('R24-MESSAGES')
def test_every_reason_of_a_composed_text_has_a_translation():
    reasons = {*violations.CODES.values(), *diagnostics.RULES.values(), *diagnostics.TYPES.values(),
               *editor_output.TYPES.values(), *planner_output.TYPES.values(),
               'Порушено правила схеми пам’яті', 'порушено схему правок', 'Порушено схему Драматурга'}
    assert reasons - set(catalogs()['uk'].values()) == set()
