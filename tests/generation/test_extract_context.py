"""CHARACTER-EXTRACT (R-51): executor settings, context bundle and the `character_extract` stage."""
import json
import threading
from importlib.resources import files

import pytest

from storygen.authoring.blueprints import get_role_settings, save_role_settings
from storygen.characters.extract import (
    EXTRACT_SCHEMA, CatalogueCard, CatalogueLocation, ExtractResponse, ExtractState, SKIP_CONTEXT_LIMIT, SKIP_INPUT_LIMIT,
    SceneProse, catalogue_text, short_ids)
from storygen.domain import SceneCreate, StoryCreate
from storygen.generation.extract_context import NO_MEMORY_ROLE, build_extract_context, resolve_extractor
from storygen.generation.stages import execute_stage
from storygen.language import load_prompt
from storygen.providers.models import ProviderSettings, RoleSettings
from storygen.providers.streaming import GenerationEvent
from storygen.providers.requests import strict_schema
from storygen.storage.repository import Repository
from tests.generation.test_location_context import lid, setup
from tests.storage.test_location_setting_store import author, put

PROSE = ['Іванка йшла лісом. Анничка сміялася: «Ходімо додому, мамо!»', 'Мирон приніс воду з колодязя.']


class Gateway:
    def __init__(self, text, finish_reason='stop'):
        self.text, self.finish_reason = text, finish_reason

    def stream(self, *_):
        if self.text:
            yield GenerationEvent(type='delta', text=self.text)
        yield GenerationEvent(type='terminal', finish_reason=self.finish_reason)


def memory_role(**limits):
    return RoleSettings(provider=ProviderSettings(provider='local', model='fake'), temperature=0.9,
                        context_tokens=limits.pop('context_tokens', 32768), **limits)


def case(tmp_path, role=None, language='uk'):
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Ліс', language=language))
    group = []
    for index, text in enumerate(PROSE, 1):
        scene = repo.create_scene(story.id, SceneCreate(title=str(index)))
        ref = repo.save_version(story.id, scene.id, 'manual', text, [])
        repo.set_head(scene.id, 'prose', ref.id, repo.get_scene(scene.id).revision)
        group.append(SceneProse(scene.id, ref.id, text))
    if role is not None:
        save_role_settings(repo, story.id, 'memory', role, repo.get_story(story.id).revision)
    state = ExtractState(catalogue=[CatalogueCard(ref='card-1', name='Анна', names=['Анна', 'Анничка'], existing=True)],
                         scene_order=[scene.scene_id for scene in group])
    cards, scenes = short_ids(state, [scene.scene_id for scene in group])
    return repo, story, group, state, scenes, cards


def build(case_, settings=None, **kwargs):
    repo, story, group, state, scenes, cards = case_
    settings = settings or resolve_extractor(get_role_settings(repo, story.id))
    return build_extract_context(repo, story.id, settings, state, group, scenes, cards, **kwargs)


@pytest.mark.req('CHARACTER-EXTRACT')
def test_extractor_borrows_memory_role():
    role = memory_role(max_output_tokens=2048, max_input_chars=50000)
    roles = {'memory': role, 'writer': memory_role()}
    extractor = resolve_extractor(roles)
    assert extractor.provider == role.provider
    assert (extractor.context_tokens, extractor.max_input_chars) == (32768, 50000)
    assert extractor.temperature == 0.2 and extractor.max_output_tokens == 24000
    assert roles['memory'].temperature == 0.9 and roles['memory'].max_output_tokens == 2048  # the role is not changed
    assert resolve_extractor({'memory': memory_role(max_output_tokens=30000, context_tokens=60000)}).max_output_tokens == 30000


@pytest.mark.req('CHARACTER-EXTRACT')
def test_no_memory_role_is_none():
    assert resolve_extractor({'writer': memory_role()}) is None
    assert resolve_extractor({'memory': RoleSettings(provider=ProviderSettings(model=' '))}) is None
    assert 'Архіваріуса' in NO_MEMORY_ROLE and 'читає прозу' in NO_MEMORY_ROLE


@pytest.mark.req('CHARACTER-EXTRACT')
def test_bundle_carries_prompt_catalogue_and_prose(tmp_path):
    c = case(tmp_path, memory_role())
    bundle = build(c)
    repo, story, group, state, scenes, cards = c
    assert bundle.stage == 'character_extract' and bundle.policy_role == 'memory'
    assert bundle.scene_id == group[0].scene_id and bundle.story_id == story.id
    assert bundle.input_refs == [scene.version_id for scene in group]
    assert catalogue_text(state, 'uk') in bundle.user_text and 'c1: Анна' in bundle.user_text
    for short, scene_id in scenes.items():
        text = next(scene.text for scene in group if scene.scene_id == scene_id)
        assert short in bundle.user_text and text in bundle.user_text
    assert 'ДОСЛІВН' in bundle.system_text and bundle.api_request['messages'][1]['content'] == bundle.user_text
    assert bundle.estimated_tokens > 0 and bundle.token_estimate['input_tokens'] == bundle.estimated_tokens


@pytest.mark.req('CHARACTER-EXTRACT')
def test_bundle_carries_the_location_catalogue_and_prompt_v2(tmp_path):
    from storygen.characters.extract import CatalogueLocation, location_text
    from storygen.language import load_prompt
    c = case(tmp_path, memory_role())
    c[3].locations = [CatalogueLocation(ref='loc_a', path='Полонина', existing=True),
                      CatalogueLocation(ref='newloc1', path='Полонина / Стая')]
    bundle = build(c)
    assert 'Каталог локацій:\nl1: Полонина\nl2: Полонина / Стая' in bundle.user_text
    assert location_text(c[3], 'uk') in bundle.user_text
    assert bundle.system_text == load_prompt('character_extract_v2', 'uk')
    assert '"locations"' in bundle.system_text and 'l8 / ' in bundle.system_text
    reserved = build(c, reserve_chars=500)  # the reserve is shared by both catalogues
    assert 'l1: Полонина' not in reserved.user_text
    english = build(case(tmp_path / 'en', memory_role(), language='en'))
    assert 'Location catalogue:\n(empty)' in english.user_text and '"locations"' in english.system_text


@pytest.mark.req('CHARACTER-EXTRACT')
def test_prompt_follows_story_language(tmp_path):
    bundle = build(case(tmp_path, memory_role(), language='en'))
    assert 'VERBATIM' in bundle.system_text and 'ДОСЛІВН' not in bundle.system_text
    assert 'other names: Анничка' in bundle.user_text and 'інші імена' not in bundle.user_text


@pytest.mark.req('CHARACTER-EXTRACT')
def test_output_limit_capped_by_context(tmp_path):
    bundle = build(case(tmp_path, memory_role(context_tokens=16500, max_output_tokens=2048)))
    expected = 16500 - bundle.token_estimate['input_tokens']
    assert 2048 <= expected < 24000
    assert bundle.settings.max_output_tokens == expected == bundle.api_request['max_tokens']
    assert build(case(tmp_path / 'roomy', memory_role())).settings.max_output_tokens == 24000


@pytest.mark.req('CHARACTER-EXTRACT')
def test_unfit_input_returns_reason(tmp_path):
    assert build(case(tmp_path, memory_role(max_input_chars=1000))) == SKIP_INPUT_LIMIT
    assert build(case(tmp_path / 'ctx', memory_role(context_tokens=2600, max_output_tokens=2048))) == SKIP_CONTEXT_LIMIT


@pytest.mark.req('CHARACTER-EXTRACT')
def test_reserve_chars_replaces_the_catalogue(tmp_path):
    c = case(tmp_path, memory_role())
    real, reserved = build(c), build(c, reserve_chars=500)
    assert catalogue_text(c[3], 'uk') not in reserved.user_text
    assert len(reserved.user_text) - len(real.user_text) == 500 - len(catalogue_text(c[3], 'uk'))
    assert build(case(tmp_path / 'over', memory_role(max_input_chars=3000)), reserve_chars=5000) == SKIP_INPUT_LIMIT


def run_stage(tmp_path, text, finish_reason='stop'):
    c = case(tmp_path, memory_role())
    bundle = build(c)
    return execute_stage(c[0], c[2][0].scene_id, 'character_extract', bundle, Gateway(text, finish_reason),
                         threading.Event(), lambda _: None)


@pytest.mark.req('CHARACTER-EXTRACT')
def test_stage_parses_response_into_attempt(tmp_path):
    answer = {'new_cards': [{'key': 'n1', 'name': 'Мирон', 'other_names': [], 'quotes': ['Мирон приніс воду']}],
              'card_updates': [], 'scenes': [{'scene': 's2', 'participants': ['n1']}], 'protagonist_candidates': []}
    attempt = run_stage(tmp_path, json.dumps(answer, ensure_ascii=False))
    assert attempt.state == 'completed', attempt.error
    assert attempt.result_version_id is None
    saved = attempt.context['extract_response']
    assert saved['new_cards'][0]['name'] == 'Мирон' and saved['scenes'][0]['participants'] == ['n1']


@pytest.mark.req('CHARACTER-EXTRACT')
def test_unparseable_response_fails_attempt(tmp_path):
    attempt = run_stage(tmp_path, 'Ось ваші персонажі: Іванка.')
    assert attempt.state == 'failed' and 'JSON' in attempt.error
    assert attempt.context['extract_failure']['category'] == 'protocol'
    assert 'extract_response' not in attempt.context


@pytest.mark.req('CHARACTER-EXTRACT')
def test_empty_stop_fails_attempt(tmp_path):
    attempt = run_stage(tmp_path, '')
    assert attempt.state == 'failed' and attempt.error
    assert attempt.context['extract_failure']['category'] == 'empty_output'


@pytest.mark.req('CHARACTER-EXTRACT')
def test_truncated_output_fails_attempt(tmp_path):
    attempt = run_stage(tmp_path, '{"new_cards": [', finish_reason='length')
    assert attempt.state == 'failed' and attempt.context['extract_failure']['category'] == 'output_limit'


# ---------------------------------------------------------------- LOCATION-ENTRIES §5: the pass over places

PLACES_PROSE = 'На кухні світла плитка.'
PLACES_PLAN = 'Кухня: дубовий стіл.'


def places_case(tmp_path, role=None, language='uk', prose=PLACES_PROSE, catalogue=()):
    """«Ранок» in Дім / Кухня with prose and plan; the kitchen card has one entry, a run proposed another."""
    repo, story, scene, _ = setup(tmp_path, beats='Локація: Дім / Кухня', language=language)
    kitchen = lid(story, 'Дім', 'Кухня')
    put(repo, story, kitchen, author('le_tile', 'floor', 'світла плитка'))
    save_role_settings(repo, story.id, 'memory', role or memory_role(), repo.get_story(story.id).revision)
    prose_id = repo.save_version(story.id, scene.id, 'manual', prose, []).id if prose else None
    plan = repo.save_version(story.id, scene.id, 'scene_plan', PLACES_PLAN, [])
    group = [SceneProse(scene.id, prose_id, prose, plan.id, PLACES_PLAN)]
    state = ExtractState(catalogue=list(catalogue), scene_order=[scene.id],
                         locations=[CatalogueLocation(ref=lid(story, 'Дім'), path='Дім', existing=True),
                                    CatalogueLocation(ref=kitchen, path='Дім / Кухня', existing=True)],
                         entries=[{'key': 'pr1', 'scene': scene.id, 'place': kitchen, 'aspect': 'furniture',
                                   'text': 'дубовий стіл', 'quote': 'дубовий стіл', 'source': 'plan', 'same_as': None}])
    cards, scenes = short_ids(state, [scene.id])
    return repo, story, group, state, scenes, cards


PLACES_USER = ('Каталог локацій:\nl1: Дім\nl2: Дім / Кухня\n  e1: floor: світла плитка\n  e2: furniture: дубовий стіл (з плану)\n\n'
               'Сцени:\n[s1]\nПроза:\nНа кухні світла плитка.\nПлан:\nКухня: дубовий стіл.')


@pytest.mark.req('LOCATION-ENTRIES')
def test_places_context_shows_plan_and_entries(tmp_path):
    c = places_case(tmp_path)
    bundle = build(c, resolve_extractor(get_role_settings(c[0], c[1].id), 'places'), scope='places')
    group = c[2]
    assert bundle.user_text == PLACES_USER
    assert bundle.system_text == load_prompt('character_places_v1', 'uk')
    assert bundle.fragments == {'extract_scene_ids': json.dumps([group[0].scene_id]), 'extract_scope': 'places',
                                'extract_entries': json.dumps({'e1': 'le_tile', 'e2': 'pr1'})}
    assert bundle.input_refs == [group[0].version_id, group[0].plan_version_id]
    assert (bundle.stage, bundle.policy_role, bundle.settings.max_output_tokens) == ('character_extract', 'memory', 16000)


@pytest.mark.req('LOCATION-ENTRIES')
def test_places_context_has_no_character_catalogue(tmp_path):
    bundle = build(places_case(tmp_path, catalogue=[CatalogueCard(ref='card-1', name='Анна', existing=True)]),
                   scope='places')
    assert bundle.user_text == PLACES_USER


@pytest.mark.req('LOCATION-ENTRIES')
def test_places_context_leaves_out_missing_prose_in_english(tmp_path):
    c = places_case(tmp_path, language='en', prose='')
    bundle = build(c, scope='places')
    assert bundle.user_text == ('Location catalogue:\nl1: Дім\nl2: Дім / Кухня\n  e1: floor: світла плитка\n'
                                '  e2: furniture: дубовий стіл (from plan)\n\nScenes:\n[s1]\nPlan:\nКухня: дубовий стіл.')
    assert bundle.system_text == load_prompt('character_places_v1', 'en')
    assert bundle.input_refs == [c[2][0].plan_version_id]  # a scene read by its plan only


@pytest.mark.req('LOCATION-ENTRIES')
def test_places_reserve_adds_to_the_book_catalogue(tmp_path):
    bundle = build(places_case(tmp_path), scope='places', reserve_chars=12)
    # the book's cards with their entries as the run starts them (no proposals yet), then the reserve for what it adds
    assert bundle.user_text == ('Каталог локацій:\nl1: Дім\nl2: Дім / Кухня\n  e1: floor: світла плитка\nl3: Ліс\n'
                                + 'а' * 12 + '\n\nСцени:\n[s1]\nПроза:\nНа кухні світла плитка.\n'
                                'План:\nКухня: дубовий стіл.')
    assert bundle.fragments['extract_entries'] == '{}'


@pytest.mark.req('LOCATION-ENTRIES')
def test_places_request_uses_the_places_schema(tmp_path):
    role = RoleSettings(provider=ProviderSettings(provider='local', model='fake', response_mode='json_schema'),
                        context_tokens=65536)
    c = places_case(tmp_path, role)
    schema = build(c, scope='places').api_request['response_format']['json_schema']
    assert (schema['name'], schema['strict']) == ('character_extract', True)
    assert schema['schema']['required'] == ['scenes', 'entries']
    assert schema['schema']['properties']['entries']['maxItems'] == 120
    assert schema['schema']['$defs']['PlaceItem']['required'] == [
        'place', 'aspect', 'text', 'quote', 'same_as', 'scene', 'source']
    assert schema['schema']['$defs']['PlaceScene']['required'] == ['scene', 'locations']
    every = build(c).api_request['response_format']['json_schema']['schema']
    assert every == strict_schema(ExtractResponse)


def run_places_stage(tmp_path, text):
    c = places_case(tmp_path)
    return execute_stage(c[0], c[2][0].scene_id, 'character_extract', build(c, scope='places'), Gateway(text),
                         threading.Event(), lambda _: None)


@pytest.mark.req('LOCATION-ENTRIES')
def test_places_stage_parses_places_response(tmp_path):
    answer = {'scenes': [{'scene': 's1', 'locations': ['l2']}],
              'entries': [{'place': 'l2', 'aspect': 'floor', 'text': 'світла плитка', 'quote': 'світла плитка',
                           'same_as': 'e1', 'scene': 's1', 'source': 'prose'}]}
    attempt = run_places_stage(tmp_path, json.dumps(answer, ensure_ascii=False))
    assert (attempt.state, attempt.error, attempt.result_version_id) == ('completed', None, None)
    assert attempt.context['extract_response'] == answer


@pytest.mark.req('LOCATION-ENTRIES')
def test_places_stage_rejects_an_answer_of_all(tmp_path):
    answer = {'new_cards': [], 'card_updates': [], 'scenes': [], 'protagonist_candidates': []}
    attempt = run_places_stage(tmp_path, json.dumps(answer))
    assert (attempt.state, attempt.error) == ('failed', EXTRACT_SCHEMA)
    assert attempt.context['extract_failure'] == {'category': 'protocol', 'message': EXTRACT_SCHEMA}


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('language, example', [('uk', '"Нове місце / Вужче"'), ('en', '"New place / Narrower"')])
def test_places_prompt_files_exist_uk_en(language, example):
    text = load_prompt('character_places_v1', language)
    assert text == files('storygen.generation').joinpath(
        'resources', f'character_places_{language}_v1.txt').read_text(encoding='utf-8')
    assert text.splitlines()[-2:] == [
        f'{{"scenes":[{{"scene":"s3","locations":["l2",{example}]}}],',
        ' "entries":[{"place":"l1","aspect":"floor","text":"...","quote":"...","same_as":null,"scene":"s3",'
        '"source":"prose"}]}']


@pytest.mark.req('LOCATION-ENTRIES')
def test_places_fingerprint_covers_the_entry_map(tmp_path):
    """The same request with `e2` standing for another proposed entry is another task: a chat answer's `same_as` would
    resolve differently."""
    c = places_case(tmp_path)
    first = build(c, scope='places')
    c[3].entries[0]['key'] = 'pr7'
    second = build(c, scope='places')
    assert second.api_request == first.api_request
    assert (first.fragments['extract_entries'], second.fragments['extract_entries']) == (
        json.dumps({'e1': 'le_tile', 'e2': 'pr1'}), json.dumps({'e1': 'le_tile', 'e2': 'pr7'}))
    assert second.fingerprint != first.fingerprint
