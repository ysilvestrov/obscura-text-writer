"""LOCATION-ENTRIES-S16: the request of the stage `place_compare` and `execute_stage`, which writes its answer into the
location cards."""
import json
import re
import threading
from importlib.resources import files
from pathlib import Path

import pytest

from storygen.generation.compare_context import compare_text
from storygen.generation.context import ContextOverflow, build_context
from storygen.generation.stages import execute_stage
from storygen.place_compare import Newer, pair_mark
from storygen.providers.policy import STAGE_POLICY_ROLE
from tests.generation.test_place_setting_stage import FakeGateway, memory_role, versions
from tests.storage.test_place_compare_store import NEW, OLD, SHELF, card_of, file_text, home, prose_text, records, unwritten

DESIGN = Path('docs/superpowers/specs/2026-12/2026-12-26-locations-contradictions-probe/batch_probe.py')


def answer(*items):
    return json.dumps({'items': [{'n': n, 'reason': 'різна форма', 'relation': relation, 'targets': targets}
                                 for n, relation, targets in items]}, ensure_ascii=False)


def run(repo, scene, gateway, context=None):
    context = context or build_context(repo, scene.id, 'place_compare', memory_role())
    return execute_stage(repo, scene.id, 'place_compare', context, gateway, threading.Event(), lambda _: None)


def resource(name):
    return files('storygen.generation').joinpath('resources', name).read_text(encoding='utf-8')


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_request_has_the_form_of_the_probe(tmp_path):
    repo, story, scene = home(tmp_path, OLD, SHELF, NEW, lambda scene: file_text('lamp', 'люстра', 'lighting'),
                              lambda scene: prose_text('bulb', 'гола\nлампочка', scene, 'lighting', quote='На вікні стоїть лампа'))
    context = build_context(repo, scene.id, 'place_compare', memory_role('json_schema'))
    assert context.user_text == ('1. Аспект: меблі\nНАЯВНІ:\n  1) круглий стіл\n  2) полиця\nНОВА: вузький стіл\n'
                                 'Цитата: «світлий паркет»\n\n'
                                 '2. Аспект: освітлення\nНАЯВНІ:\n  1) люстра\nНОВА: гола лампочка\nЦитата: «На вікні стоїть лампа»')
    assert context.system_text == resource('place_compare_uk_v1.txt')
    assert (context.stage, context.policy_role, context.target_cas, context.api_request['max_tokens']) == ('place_compare', 'memory', None, 3000)
    assert json.loads(context.fragments['place_compare_asked']) == [
        {'id': 'new', 'marks': [pair_mark('old', 'круглий стіл', 'вузький стіл'), pair_mark('shelf', 'полиця', 'вузький стіл')]},
        {'id': 'bulb', 'marks': [pair_mark('lamp', 'люстра', 'гола лампочка')]}]
    schema = context.api_request['response_format']['json_schema']
    assert (schema['name'], schema['strict'], schema['schema']['properties']['items']['maxItems']) == ('place_compare', True, 8)
    assert schema['schema']['$defs']['CompareItem']['required'] == ['n', 'reason', 'relation', 'targets']


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_ukrainian_prompt_is_the_one_the_probe_measured():
    probed = re.search(r"SYSTEM = '''(.*?)'''", DESIGN.read_text(encoding='utf-8'), re.S).group(1)
    assert resource('place_compare_uk_v1.txt') == probed + '\n'


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_english_request():
    group = [Newer('n', 'furniture', 'narrow table', 'a narrow table', [('a', 'round table', 'm')])]
    assert compare_text(group, 'en') == ('1. Aspect: furniture\nEXISTING:\n  1) round table\nNEW: narrow table\nQuote: «a narrow table»')
    assert [re.findall(r'^- (\w+) — ', resource(f'place_compare_{language}_v1.txt'), re.M) for language in ('uk', 'en')] == [
        ['same', 'adds', 'contradicts', 'unsure']] * 2


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_request_takes_the_first_eight_and_the_rest_wait(tmp_path):
    things = [lambda scene, n=n: prose_text(f'n{n}', f'річ {n}', scene) for n in range(9)]
    repo, story, scene = home(tmp_path, OLD, *things)
    first = build_context(repo, scene.id, 'place_compare', memory_role())
    assert [new['id'] for new in json.loads(first.fragments['place_compare_asked'])] == [f'n{n}' for n in range(8)]
    run(repo, scene, FakeGateway(answer(*[(n, 'adds', []) for n in range(1, 9)])), first)
    rest = build_context(repo, scene.id, 'place_compare', memory_role())
    assert [new['id'] for new in json.loads(rest.fragments['place_compare_asked'])] == ['n8']


@pytest.mark.req('LOCATION-ENTRIES')
def test_an_accepted_answer_is_written_without_a_version(tmp_path):
    repo, story, scene = home(tmp_path, OLD, NEW)
    before = versions(repo, story, scene)
    attempt = run(repo, scene, FakeGateway(answer((1, 'contradicts', [1]))))
    assert (attempt.state, attempt.result_version_id, attempt.context['place_compare']) == (
        'completed', None, {'contradictions': 1, 'compared': 1, 'stale': False, 'dependent_scene_ids': []})
    assert records(card_of(repo, story)) == [('furniture', ['old', 'new'], 'model', 'різна форма', 'open')]
    assert versions(repo, story, scene) == before


FAILURES = {
    'an item missing': (FakeGateway(answer()), 'protocol', 'Відповідь звірки обстановки не відповідає схемі'),
    'not json': (FakeGateway('ні'), 'protocol', 'Відповідь звірки обстановки не відповідає схемі'),
    'cut': (FakeGateway(answer((1, 'adds', [])), finish_reason='length'), 'output_limit', 'Вичерпано ліміт відповіді'),
    'refused in words': (FakeGateway('Не можу.', refusal=True), 'refusal_unknown',
                         'Модель Архіваріуса відмовилася відповідати через зміст; відомості місць цієї сцени не звірено'),
    'empty': (FakeGateway(''), 'empty_output', 'Модель не дала відповіді')}


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('gateway,category,message', FAILURES.values(), ids=FAILURES)
def test_a_failed_answer_writes_nothing_and_the_pair_still_waits(tmp_path, gateway, category, message):
    repo, story, scene = home(tmp_path, OLD, NEW)
    attempt = run(repo, scene, gateway)
    assert (attempt.state, attempt.error, attempt.context['place_compare_failure']['category']) == ('failed', message, category)
    assert (card_of(repo, story).entries, card_of(repo, story).contradictions) == ([OLD(scene), NEW(scene)], [])


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_scene_trashed_before_the_answer_fails_the_attempt(tmp_path):
    repo, story, scene = home(tmp_path, OLD, NEW)
    context = build_context(repo, scene.id, 'place_compare', memory_role())
    repo.set_scene_trashed(story.id, scene.id, repo.get_scene(scene.id).revision, restore=False)
    attempt = run(repo, scene, FakeGateway(answer((1, 'contradicts', [1]))), context)
    assert (attempt.state, attempt.error) == ('failed', 'Сцену видалено; відомості місць не звірено')


@pytest.mark.req('LOCATION-ENTRIES')
def test_an_unexpected_error_gets_a_fixed_message(tmp_path, monkeypatch):
    repo, story, scene = home(tmp_path, OLD, NEW)

    def broken(*args):
        raise ValueError('текст прози, який не має потрапити в помилку')
    monkeypatch.setattr('storygen.storage.place_compare.apply_comparison', broken)
    attempt = run(repo, scene, FakeGateway(answer((1, 'adds', []))))
    assert (attempt.state, attempt.error) == ('failed', 'Відомості місць не звірено: результат не відповідає правилам збереження')


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_scene_with_nothing_to_compare_has_no_request(tmp_path):
    repo, story, scene = home(tmp_path, OLD)
    with pytest.raises(ValueError, match='^Немає відомостей, що чекають на звірку$'):
        build_context(repo, scene.id, 'place_compare', memory_role())


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_scene_whose_setting_waits_has_no_request(tmp_path):
    repo, story, scene = home(tmp_path, OLD, NEW)
    unwritten(repo, story, scene)
    with pytest.raises(ValueError, match='^Немає відомостей, що чекають на звірку$'):
        build_context(repo, scene.id, 'place_compare', memory_role())


@pytest.mark.req('LOCATION-ENTRIES')
def test_a_request_over_the_input_limit_is_refused_uncut(tmp_path):
    repo, story, scene = home(tmp_path, OLD, NEW)
    with pytest.raises(ContextOverflow, match='^Перевищено операційний ліміт входу: '):
        build_context(repo, scene.id, 'place_compare', memory_role(max_input_chars=500))


@pytest.mark.req('LOCATION-ENTRIES')
def test_the_stage_runs_under_the_policy_of_the_archivist():
    assert STAGE_POLICY_ROLE['place_compare'] == 'memory'
