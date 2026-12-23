"""LITERARY-EDITOR-S15: the time of a scene from its plan under its heading, and the reader's view in the built-in prompts."""
import pytest

from storygen.domain import SceneCreate, StoryCreate
from storygen.generation.literary_context import build_book_context, build_literary_context
from storygen.generation.prompts import default_prompt
from storygen.language import load_prompt
from storygen.scene_plan_template import scene_time
from storygen.storage.repository import Repository
from tests.generation.test_literary_context import prose, role


def planned(tmp_path, *plans, language='uk', **fields):
    """Scenes with the given plans and the prose «Текст 1.», «Текст 2.»…; `fields` go to every scene."""
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Книга', language=language))
    scenes = [repo.create_scene(story.id, SceneCreate(title=f'С{n}', beats=plan, **fields)) for n, plan in enumerate(plans, 1)]
    for number, scene in enumerate(scenes, 1):
        prose(repo, scene.id, f'Текст {number}.')
    return repo, story, [repo.get_scene(scene.id) for scene in scenes]


def replan(repo, scene, plan):
    repo.update_scene_plan(scene.id, plan, repo.get_scene(scene.id).revision)


LONG = 'день 2, ' + 'після довгої дороги ' * 10 + '19:00'


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('beats, expected', [
    ('Початок: день 2, 15:00\nКінець: день 2, 19:00', ('день 2, 15:00', 'день 2, 19:00')),
    ('Початок: день 2', ('день 2', '')),
    ('Кінець: день 3', ('', 'день 3')),
    ('Студія', None),
    ('', None),
    ('Початок:\nКінець:   ', None),
    ('Початок:\nПочаток: день 4', ('день 4', '')),
    ('Start: day 2, 15:00\nEnd: day 2, 19:00', ('day 2, 15:00', 'day 2, 19:00')),
    ('- **Початок:** 2025-11-14, 16:00\n- **Кінець:** день −3', ('2025-11-14, 16:00', 'день −3')),
    ('Початок: тиждень 2\nКінець: місяць 2', ('тиждень 2', 'місяць 2')),
    (f'Початок: {LONG}', (LONG, '')),
])
def test_the_time_is_what_the_author_wrote(beats, expected):
    assert scene_time(beats) == expected


@pytest.mark.req('LITERARY-EDITOR')
def test_the_time_stands_under_the_heading_of_every_scene_that_has_one(tmp_path):
    repo, _, scenes = planned(tmp_path, 'Початок: день 1\nКінець: день 2', 'Студія', 'Початок: тиждень 2')
    assert build_literary_context(repo, scenes[2].id, role()).user_text == (
        'ПОПЕРЕДНІ СЦЕНИ\n\n=== СЦЕНА 1. С1 ===\nЧас за планом: день 1 — день 2\nТекст 1.\n\n=== СЦЕНА 2. С2 ===\nТекст 2.\n\n'
        'СЦЕНА ДЛЯ ПЕРЕВІРКИ\n\n=== СЦЕНА 3. С3 ===\nЧас за планом: від тиждень 2\nТекст 3.')


@pytest.mark.req('LITERARY-EDITOR')
def test_the_whole_book_has_the_times_too(tmp_path):
    repo, story, _ = planned(tmp_path, 'Кінець: день 1', 'Початок: день 2\nКінець: день 3')
    assert build_book_context(repo, story.id, role()).user_text == (
        'КНИГА ДЛЯ ПЕРЕВІРКИ\n\n=== СЦЕНА 1. С1 ===\nЧас за планом: до день 1\nТекст 1.\n\n'
        '=== СЦЕНА 2. С2 ===\nЧас за планом: день 2 — день 3\nТекст 2.')


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('plan, line', [
    ('Start: day 1\nEnd: day 2', 'Time by the plan: day 1 — day 2 (flashback)\n'),
    ('Start: day 1', 'Time by the plan: from day 1 (flashback)\n'),
    ('End: day 2', 'Time by the plan: until day 2 (flashback)\n'),
    ('Start: day 1 (flashback)\nEnd: day 2', 'Time by the plan: day 1 (flashback) — day 2\n'),
    ('Studio', ''),
])
def test_a_flashback_is_named_once_and_only_beside_a_time(tmp_path, plan, line):
    repo, _, (scene,) = planned(tmp_path, plan, language='en', flashback=True)
    assert build_literary_context(repo, scene.id, role()).user_text == f'SCENE TO REVIEW\n\n=== SCENE 1. С1 ===\n{line}Текст 1.'


@pytest.mark.req('LITERARY-EDITOR')
def test_a_ukrainian_flashback_is_named_in_ukrainian(tmp_path):
    repo, _, (scene,) = planned(tmp_path, 'Початок: день 1', flashback=True)
    assert build_literary_context(repo, scene.id, role()).user_text == (
        'СЦЕНА ДЛЯ ПЕРЕВІРКИ\n\n=== СЦЕНА 1. С1 ===\nЧас за планом: від день 1 (спогад)\nТекст 1.')


@pytest.mark.req('LITERARY-EDITOR')
def test_a_changed_time_of_an_earlier_scene_makes_the_preview_stale(tmp_path):
    repo, story, scenes = planned(tmp_path, 'Початок: день 1\nКінець: день 1, 14:00', 'Студія')

    def fingerprint():
        return build_literary_context(repo, scenes[1].id, role()).fingerprint
    before = fingerprint()
    assert fingerprint() == before
    replan(repo, scenes[0], 'Початок: день 1\nКінець: день 1, 15:00')
    assert fingerprint() != before


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('name, language, marks', [
    ('literary', 'uk', ('Час за планом', 'Читач цього рядка не бачить.', 'ту сцену перевіряють окремо')),
    ('literary', 'en', ('Time by the plan', 'The reader does not see this line.', 'that scene is reviewed separately')),
    ('literary_book', 'uk', ('Час за планом', 'Читач цього рядка не бачить.', 'на кожну сцену очима читача')),
    ('literary_book', 'en', ('Time by the plan', 'The reader does not see this line.', 'at every scene with the eyes of a reader')),
])
def test_the_built_in_prompt_adds_two_paragraphs_to_the_first_version(name, language, marks):
    first, now = load_prompt(f'{name}_v1', language).split('\n\n'), default_prompt(name, language).split('\n\n')
    added = [paragraph for paragraph in now if paragraph not in first]
    assert [paragraph for paragraph in now if paragraph in first] == first
    assert now.index(added[1]) + 1 == now.index(next(p for p in first if p.startswith(('Прозу не переписуй.', 'Do not rewrite the prose.'))))
    assert len(added) == 2
    assert [mark in '\n\n'.join(added) for mark in marks] == [True, True, True]
