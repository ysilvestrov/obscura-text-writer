"""LOCATION-ENTRIES (stage `place_setting`, design §4.1): the request the model gets after a scene's memory and
`execute_stage`, which applies the answer to the location cards without writing a version."""
import itertools
import json
import re
import threading
from importlib.resources import files

import pytest

from storygen.generation.context import ContextOverflow, build_context
from storygen.generation.stages import execute_stage
from storygen.location_entries import ASPECT_LABELS
from storygen.domain import ContentRating, SceneCreate
from storygen.providers.models import ProviderSettings, RoleSettings
from storygen.providers.policy import ModelPolicyBlocked, endpoint
from storygen.providers.streaming import GenerationEvent
from storygen.storage.location_setting import setting_key
from tests.generation.test_location_context import lid, setup
from tests.storage.test_location_setting_store import PROSE, author, book, put, rows

PARQUET = '{"entries":[{"place":"l2","aspect":"floor","text":"світлий паркет","quote":"світлий паркет","same_as":null}]}'


class FakeGateway:
    def __init__(self, text=PARQUET, finish_reason='stop', refusal=False):
        self.text, self.finish_reason, self.refusal = text, finish_reason, refusal
        self.calls = []

    def stream(self, context, cancel):
        self.calls.append(context)
        yield GenerationEvent(type='delta', text=self.text)
        yield GenerationEvent(type='terminal', finish_reason=self.finish_reason, refusal=self.refusal)


def memory_role(response_mode='prompt_json', max_input_chars=80000):
    return RoleSettings(provider=ProviderSettings(provider='openrouter', model='x/y', response_mode=response_mode),
                        context_tokens=65536, max_output_tokens=16000, max_input_chars=max_input_chars)


def run(repo, scene, gateway, context=None):
    context = context or build_context(repo, scene.id, 'place_setting', memory_role())
    return execute_stage(repo, scene.id, 'place_setting', context, gateway, threading.Event(), lambda _: None)


def versions(repo, story, scene):
    return [ref.id for ref in repo.list_versions(story.id, scene.id)]


@pytest.mark.req('LOCATION-ENTRIES')
def test_context_has_places_and_prose(tmp_path):
    repo, story, scene, _ = book(tmp_path)
    put(repo, story, lid(story, 'Дім', 'Вітальня'), author('le_lamp', 'lighting', 'лампа'))
    context = build_context(repo, scene.id, 'place_setting', memory_role())
    assert context.user_text == ('МІСЦЯ (місця сцени: Дім / Вітальня):\nl1: Дім\nl2: Дім / Вітальня\n'
                                 '  e1 [lighting] лампа\nl3: Дім / Кухня\n\nПРОЗА СЦЕНИ:\n' + PROSE)
    assert context.system_text == files('storygen.generation').joinpath(
        'resources', 'place_setting_uk_v1.txt').read_text(encoding='utf-8')
    assert (context.stage, context.scene_id, context.input_refs) == ('place_setting', scene.id, [scene.heads['prose']])
    assert context.target_cas is None
    assert context.fragments == {
        'place_setting_key': setting_key(scene),
        'place_setting_places': json.dumps({'l1': lid(story, 'Дім'), 'l2': lid(story, 'Дім', 'Вітальня'),
                                            'l3': lid(story, 'Дім', 'Кухня')}),
        'place_setting_refs': json.dumps({'e1': 'le_lamp'})}


@pytest.mark.req('LOCATION-ENTRIES')
def test_request_is_structured_with_output_limit_4000(tmp_path):
    repo, story, scene, _ = book(tmp_path)
    context = build_context(repo, scene.id, 'place_setting', memory_role('json_schema'))
    assert context.settings.max_output_tokens == 4000
    assert context.api_request['max_tokens'] == 4000
    schema = context.api_request['response_format']['json_schema']
    assert (schema['name'], schema['strict']) == ('place_setting', True)
    assert schema['schema']['properties']['entries']['maxItems'] == 30
    assert schema['schema']['$defs']['SettingItem']['required'] == ['place', 'aspect', 'text', 'quote', 'same_as']


@pytest.mark.req('LOCATION-ENTRIES')
def test_english_story_gets_english_prompt_and_headers(tmp_path):
    repo, story, scene, _ = setup(tmp_path, language='en', beats='Characters: Юлія\nLocation: House / Hall',
                                  other='Location: House / Kitchen')
    prose = repo.save_version(story.id, scene.id, 'manual', 'Grey walls.', [])
    repo.set_head(scene.id, 'prose', prose.id, repo.get_scene(scene.id).revision)
    context = build_context(repo, scene.id, 'place_setting', memory_role())
    assert context.user_text == ('PLACES (scene places: House / Hall):\nl1: House\nl2: House / Hall\nl3: House / Kitchen\n\n'
                                 'SCENE PROSE:\nGrey walls.')
    assert context.system_text == files('storygen.generation').joinpath(
        'resources', 'place_setting_en_v1.txt').read_text(encoding='utf-8')


@pytest.mark.req('LOCATION-ENTRIES')
def test_context_needs_prose(tmp_path):
    repo, story, _, kitchen = book(tmp_path)
    with pytest.raises(ValueError, match='^Спершу виберіть завершену прозу$'):
        build_context(repo, kitchen.id, 'place_setting', memory_role())


@pytest.mark.req('LOCATION-ENTRIES')
def test_context_needs_places(tmp_path):
    repo, story, _, _ = book(tmp_path)
    bare = repo.create_scene(story.id, SceneCreate(title='Ніде', beats='Хто бере участь: Юлія', character_ids=['j']))
    prose = repo.save_version(story.id, bare.id, 'manual', PROSE, [])
    repo.set_head(bare.id, 'prose', prose.id, repo.get_scene(bare.id).revision)
    with pytest.raises(ValueError, match='^Сцена не має місць$'):
        build_context(repo, bare.id, 'place_setting', memory_role())


@pytest.mark.req('LOCATION-ENTRIES')
def test_stage_applies_response_and_writes_no_version(tmp_path):
    repo, story, scene, _ = book(tmp_path)
    assert versions(repo, story, scene) == [scene.heads['prose']]
    attempt = run(repo, scene, FakeGateway())
    assert attempt.state == 'completed'
    assert attempt.result_version_id is None
    assert attempt.context['place_setting'] == {'added': 1, 'repeats': 0, 'conflicts': 0, 'dropped': 0, 'over_cap': 0,
                                                'dependent_scene_ids': [], 'changed': True, 'stale': False}
    assert versions(repo, story, scene) == [scene.heads['prose']]
    assert rows(repo, story, lid(story, 'Дім', 'Вітальня')) == [
        ('floor', 'світлий паркет', 'memory', 'from_scene', scene.id, [(scene.id, 'світлий паркет')])]
    after = repo.get_scene(scene.id)
    assert (after.place_setting_key, after.heads, after.revision) == (setting_key(scene), scene.heads, scene.revision)


@pytest.mark.req('LOCATION-ENTRIES')
def test_stage_uses_refs_captured_with_the_context(tmp_path):
    repo, story, scene, _ = book(tmp_path)
    put(repo, story, lid(story, 'Дім', 'Вітальня'), author('le_lamp', 'lighting', 'лампа'))
    context = build_context(repo, scene.id, 'place_setting', memory_role())
    put(repo, story, lid(story, 'Дім'), author('le_home', 'walls', 'сірі'))
    answer = ('{"entries":[{"place":"l2","aspect":"lighting","text":"лампа на вікні","quote":"На вікні стоїть лампа",'
              '"same_as":"e1"}]}')
    attempt = run(repo, scene, FakeGateway(answer), context)
    assert attempt.context['place_setting']['repeats'] == 1
    assert rows(repo, story, lid(story, 'Дім', 'Вітальня')) == [('lighting', 'лампа', 'author', 'timeless', None, [])]


@pytest.mark.req('LOCATION-ENTRIES')
def test_prose_changed_after_the_context_completes_stale_without_changes(tmp_path):
    repo, story, scene, _ = book(tmp_path)
    context = build_context(repo, scene.id, 'place_setting', memory_role())
    prose = repo.save_version(story.id, scene.id, 'manual', PROSE + ' Нове.', [])
    repo.set_head(scene.id, 'prose', prose.id, repo.get_scene(scene.id).revision)
    revision = repo.get_story(story.id).revision
    attempt = run(repo, scene, FakeGateway(), context)
    assert attempt.state == 'completed'
    assert attempt.context['place_setting'] == {'added': 0, 'repeats': 0, 'conflicts': 0, 'dropped': 0, 'over_cap': 0,
                                                'dependent_scene_ids': [], 'changed': False, 'stale': True}
    assert repo.get_scene(scene.id).place_setting_key is None
    assert repo.get_story(story.id).revision == revision
    assert rows(repo, story, lid(story, 'Дім', 'Вітальня')) == []


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('answer', ['не json', '{"entries":[{"place":"l2"}]}', '{"entries":[],"note":"x"}'],
                         ids=['not_json', 'missing_fields', 'extra_field'])
def test_invalid_response_fails_without_changes(tmp_path, answer):
    repo, story, scene, _ = book(tmp_path)
    revision = repo.get_story(story.id).revision
    attempt = run(repo, scene, FakeGateway(answer))
    assert attempt.state == 'failed'
    assert attempt.error == 'Відповідь етапу обстановки не відповідає схемі'
    assert attempt.context['place_setting_failure'] == {'category': 'protocol', 'message': attempt.error}
    assert 'place_setting' not in attempt.context
    assert repo.get_scene(scene.id).place_setting_key is None
    assert repo.get_story(story.id).revision == revision
    assert rows(repo, story, lid(story, 'Дім', 'Вітальня')) == []


@pytest.mark.req('LOCATION-ENTRIES')
def test_output_limit_fails_without_changes(tmp_path):
    repo, story, scene, _ = book(tmp_path)
    attempt = run(repo, scene, FakeGateway(finish_reason='length'))
    assert attempt.state == 'failed'
    assert attempt.context['place_setting_failure'] == {'category': 'output_limit', 'message': 'Вичерпано ліміт відповіді'}
    assert rows(repo, story, lid(story, 'Дім', 'Вітальня')) == []


@pytest.mark.req('LOCATION-ENTRIES')
def test_scene_trashed_before_the_apply_fails_the_attempt(tmp_path):
    repo, story, scene, _ = book(tmp_path)
    context = build_context(repo, scene.id, 'place_setting', memory_role())
    repo.set_scene_trashed(story.id, scene.id, scene.revision, restore=False)
    attempt = run(repo, scene, FakeGateway(), context)
    assert attempt.state == 'failed'
    assert attempt.error == 'Сцену видалено; обстановку місць не записано'
    assert attempt.context['place_setting_failure'] == {'category': 'protocol', 'message': attempt.error}
    assert rows(repo, story, lid(story, 'Дім', 'Вітальня')) == []


@pytest.mark.req('LOCATION-ENTRIES')
def test_unexpected_apply_error_gets_a_fixed_message(tmp_path, monkeypatch):
    repo, story, scene, _ = book(tmp_path)
    context = build_context(repo, scene.id, 'place_setting', memory_role())

    def broken(*args):
        raise ValueError('текст прози, який не має потрапити в помилку')
    monkeypatch.setattr('storygen.storage.location_setting.apply_scene_setting', broken)
    attempt = run(repo, scene, FakeGateway(), context)
    assert attempt.state == 'failed'
    assert attempt.error == 'Обстановку місць не записано: результат не відповідає правилам збереження'
    assert attempt.context['place_setting_failure'] == {'category': 'protocol', 'message': attempt.error}


@pytest.mark.req('LOCATION-ENTRIES')
def test_other_lookup_error_is_not_reported_as_a_trashed_scene(tmp_path, monkeypatch):
    repo, story, scene, _ = book(tmp_path)
    context = build_context(repo, scene.id, 'place_setting', memory_role())

    def broken(*args):
        raise KeyError('інше')
    monkeypatch.setattr('storygen.storage.location_setting.apply_scene_setting', broken)
    with pytest.raises(KeyError, match='інше'):
        run(repo, scene, FakeGateway(), context)


def consent(repo, role):
    settings = ProviderSettings(provider='openrouter', model='x/y')
    repo.model_policy('set_consent', role=role, provider='openrouter', base_url=endpoint(settings), model='x/y')


@pytest.mark.req('LOCATION-ENTRIES')
def test_policy_role_is_memory(tmp_path):
    repo, story, scene, _ = book(tmp_path)
    repo.update_scene_rating(scene.id, ContentRating(sexual=1, violence=0, themes=0), repo.get_scene(scene.id).revision)
    scene = repo.get_scene(scene.id)
    context = build_context(repo, scene.id, 'place_setting', memory_role())
    consent(repo, 'writer')
    gateway = FakeGateway()
    with pytest.raises(ModelPolicyBlocked) as error:
        run(repo, scene, gateway, context)
    assert (error.value.kind, gateway.calls) == ('consent', [])
    assert str(error.value) == ('Модель «x/y» не має позначки Uncensored, а рейтинг цього запиту 1/0/0. Підтвердьте в '
                                'налаштуваннях ролі «Архіваріус», що погоджуєтеся на виклики цієї моделі для дорослого змісту, '
                                'або виберіть іншу модель.')
    assert rows(repo, story, lid(story, 'Дім', 'Вітальня')) == []
    consent(repo, 'memory')
    attempt = run(repo, scene, gateway, context)
    assert attempt.state == 'completed'
    assert (gateway.calls[0].policy_role, tuple(gateway.calls[0].policy_rating)) == ('memory', (1, 0, 0))


def aspect_lines(language):
    """The `- key — label` lines of the aspect list: the first run of list lines in the prompt."""
    lines = files('storygen.generation').joinpath('resources', f'place_setting_{language}_v1.txt').read_text(
        encoding='utf-8').splitlines()
    block = itertools.takewhile(lambda line: line.startswith('- '), itertools.dropwhile(lambda line: not line.startswith('- '), lines))
    return [tuple(re.fullmatch(r'- ([a-z_]+) — (.+)', line).groups()) for line in block]


@pytest.mark.req('LOCATION-ENTRIES')
def test_prompts_uk_en_list_the_same_aspect_keys():
    keys = ['layout', 'floor', 'walls', 'ceiling', 'windows', 'doors', 'furniture', 'appliances', 'lighting', 'finish',
            'smell_sound']
    assert [key for key, _ in aspect_lines('uk')] == keys
    assert [key for key, _ in aspect_lines('en')] == keys
    # The probed prompt keeps its words for the floor; the page, the requests and the import name it wider.
    assert dict(aspect_lines('uk')) == {key: ASPECT_LABELS['uk'][key] for key in keys} | {'floor': 'покриття підлоги'}
    assert dict(aspect_lines('en')) == {key: ASPECT_LABELS['en'][key] for key in keys} | {'floor': 'floor covering'}


@pytest.mark.req('LOCATION-ENTRIES')
def test_request_over_the_input_limit_is_refused_uncut(tmp_path):
    repo, story, scene, _ = book(tmp_path)
    with pytest.raises(ContextOverflow, match='^Перевищено операційний ліміт входу: '):
        build_context(repo, scene.id, 'place_setting', memory_role(max_input_chars=500))


@pytest.mark.req('LOCATION-ENTRIES')
def test_answer_with_new_broken_letters_fails_without_changes(tmp_path):
    repo, story, scene, _ = book(tmp_path)
    answer = PARQUET.replace('"text":"світлий паркет"', '"text":"світлий парк\ufffdт"')
    attempt = run(repo, scene, FakeGateway(answer))
    assert attempt.state == 'failed'
    assert attempt.context['place_setting_failure']['category'] == 'broken_output'
    assert 'place_setting' not in attempt.context
    assert rows(repo, story, lid(story, 'Дім', 'Вітальня')) == []


@pytest.mark.req('LOCATION-ENTRIES')
def test_refusal_in_words_fails_with_the_refusal_text(tmp_path):
    repo, story, scene, _ = book(tmp_path)
    attempt = run(repo, scene, FakeGateway('Я не можу допомогти з цим.', refusal=True))
    assert attempt.state == 'failed'
    assert attempt.error == ("Модель Архіваріуса відмовилася відповідати через зміст; обстановку місць цієї сцени "
                             "не записано")
    assert attempt.context['place_setting_failure'] == {'category': 'refusal_unknown', 'message': attempt.error}
    assert rows(repo, story, lid(story, 'Дім', 'Вітальня')) == []


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('change', ['flashback', 'bible'])
def test_scene_that_stopped_taking_the_stage_after_the_context_completes_stale(tmp_path, change):
    from tests.storage.test_location_setting_store import turn_bible, turn_flashback
    repo, story, scene, _ = book(tmp_path)
    context = build_context(repo, scene.id, 'place_setting', memory_role())
    {'flashback': turn_flashback, 'bible': turn_bible}[change](repo, story, scene)
    revision = repo.get_story(story.id).revision
    attempt = run(repo, scene, FakeGateway(), context)
    assert (attempt.state, attempt.context['place_setting']) == ('completed', {
        'added': 0, 'repeats': 0, 'conflicts': 0, 'dropped': 0, 'over_cap': 0, 'dependent_scene_ids': [], 'changed': False,
        'stale': True})
    assert (repo.get_scene(scene.id).place_setting_key, repo.get_story(story.id).revision,
            rows(repo, story, lid(story, 'Дім', 'Вітальня'))) == (None, revision, [])
