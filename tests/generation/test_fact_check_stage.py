"""FACT-CHECK-S03: requests and answers of the four stages (neutral texts)."""
import json
import threading

import pytest

from storygen.domain import ContentRating, SceneCreate, StoryCreate
from storygen.factcheck import prompts
from storygen.generation.broken_text import failure_message, stage_category
from storygen.generation.fact_check_context import (
    FACT_CHECK_REFUSED, FACT_CHECK_STAGES, LIMITS, StageLimit, TooLarge, build_fact_context, quiet_settings, resolve_executor)
from storygen.generation.stages import execute_stage
from storygen.providers.models import ProviderSettings, RoleSettings
from storygen.providers.policy import MULTI_SCENE_STAGES, STAGE_POLICY_ROLE, context_rating
from storygen.providers.streaming import GenerationEvent
from storygen.rating import guard
from storygen.storage.repository import Repository
from tests.factcheck.test_bench_parity import cards

EFFORT = {'anthropic': 'anthropic_effort', 'openai': 'openai_reasoning_effort', 'openrouter': 'openrouter_reasoning_effort',
          'venice': 'venice_reasoning_effort'}
REPLY = '{"pairs": []}'


def role(provider='local', mode='json_schema', effort=None, **update):
    data = dict(model='fake', provider=provider, response_mode=mode)
    if effort:
        data[EFFORT[provider]] = effort
    if provider == 'venice':
        data['venice_disable_thinking'] = update.pop('venice_disable_thinking', False)
    return RoleSettings(provider=ProviderSettings(**data), **{'context_tokens': 262144, 'max_output_tokens': 32000, **update})


def book(tmp_path, ratings=(None, None)):
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Книга', content_rating=ContentRating(sexual=0, violence=0, themes=0)))
    scenes, refs = [], []
    for n, rating in enumerate(ratings):
        scene = repo.create_scene(story.id, SceneCreate(title=str(n)))
        if rating:
            scene = repo.update_scene_rating(scene.id, rating, scene.revision)
        refs.append(repo.save_version(story.id, scene.id, 'manual', f'Проза {n}.', []).id)
        scenes.append(scene)
    return repo, story, scenes, refs


def build(tmp_path, stage='fact_arbiter', settings=None, user='Питання'):
    repo, story, scenes, refs = book(tmp_path)
    return repo, build_fact_context(repo, story.id, scenes[1].id, stage, settings or role(), user, refs)


class Gateway:
    def __init__(self, text, **terminal):
        self.text, self.terminal = text, {'type': 'terminal', 'finish_reason': 'stop', **terminal}

    def stream(self, *_):
        if self.text:
            yield GenerationEvent(type='delta', text=self.text)
        yield GenerationEvent(**self.terminal)


def run(tmp_path, text, stage='fact_arbiter', cancel=False, **terminal):
    repo, bundle = build(tmp_path, stage)
    event = threading.Event()
    if cancel:
        event.set()
    with repo.db.connection() as db:
        before = db.execute('SELECT COUNT(*) FROM versions').fetchone()[0]
    attempt = execute_stage(repo, bundle.scene_id, stage, bundle, Gateway(text, **terminal), event, lambda _: None)
    with repo.db.connection() as db:
        assert db.execute('SELECT COUNT(*) FROM versions').fetchone()[0] == before
    return attempt


@pytest.mark.parametrize('stage', FACT_CHECK_STAGES)
@pytest.mark.req('FACT-CHECK')
def test_request_body_schema_equals_the_bench(tmp_path, stage):
    expected = {'fact_tags': cards.tag_schema(cards.load_categories()), 'fact_canon': cards.CANON_SCHEMA,
                'fact_arbiter': cards.ARBITER_V2_SCHEMA, 'fact_judge': cards.FILTER_SCHEMA}
    _, bundle = build(tmp_path, stage)
    assert bundle.api_request['response_format'] == {
        'type': 'json_schema', 'json_schema': {'name': stage, 'strict': True, 'schema': expected[stage]}}
    assert [m['content'] for m in bundle.api_request['messages']] == [prompts.stage_system(stage, 'uk', 'json_schema'), 'Питання']


@pytest.mark.req('FACT-CHECK')
def test_prompt_json_role_gets_schema_in_system_and_no_response_format(tmp_path):
    _, bundle = build(tmp_path, settings=role(mode='prompt_json'))
    assert 'response_format' not in bundle.api_request and bundle.system_text == prompts.stage_system('fact_arbiter', 'uk', 'prompt_json')


@pytest.mark.parametrize('provider', [*EFFORT, 'local'])
@pytest.mark.req('FACT-CHECK')
def test_effort_low_for_canon_and_judge_role_effort_for_the_rest(provider):
    settings = role(provider, effort='high' if provider in EFFORT else None)
    roles = {'memory': settings, 'auditor': settings}
    found = {stage: resolve_executor(roles, stage).provider for stage in FACT_CHECK_STAGES}
    if provider == 'local':
        assert all(p == settings.provider for p in found.values())
        return
    assert {s: getattr(p, EFFORT[provider]) for s, p in found.items()} == {
        'fact_tags': 'high', 'fact_arbiter': 'high', 'fact_canon': 'low', 'fact_judge': 'low'}


@pytest.mark.req('FACT-CHECK')
def test_venice_without_thinking_keeps_no_effort():
    roles = {'memory': role('venice', venice_disable_thinking=True)}
    assert resolve_executor(roles, 'fact_canon').provider.venice_reasoning_effort is None


def reasoning(settings):
    """The reasoning fields of the arbiter's request body."""
    from storygen.providers.requests import generation_request
    body = generation_request('fact_arbiter', settings, 'system', 'user', {})
    return {key: body[key] for key in ('reasoning', 'reasoning_effort') if key in body}


@pytest.mark.parametrize('settings, sent, quiet', [
    (role('openrouter'), {}, {'reasoning': {'effort': 'none'}}),
    (role('openrouter', effort='high'), {'reasoning': {'effort': 'high'}}, {'reasoning': {'effort': 'none'}}),
    (role('openrouter', effort='none'), {'reasoning': {'effort': 'none'}}, {'reasoning': {'effort': 'none'}}),
    (role('openai', effort='high'), {'reasoning_effort': 'high'}, {'reasoning_effort': 'none'}),
    (role('venice', effort='high'), {'reasoning': {'effort': 'high'}}, {'reasoning': {'enabled': False}}),
    (role('venice', venice_disable_thinking=True), {'reasoning': {'enabled': False}}, {'reasoning': {'enabled': False}}),
    (role('local'), {}, {'reasoning_effort': 'none'})],
    ids=['openrouter', 'openrouter-high', 'openrouter-none', 'openai', 'venice', 'venice-off', 'local'])
@pytest.mark.req('FACT-CHECK')
def test_quiet_settings_send_no_reasoning(settings, sent, quiet):
    found = quiet_settings(settings)
    assert (reasoning(settings), reasoning(found)) == (sent, quiet)
    assert found.max_output_tokens == settings.max_output_tokens == 32000 and found.provider.model == 'fake'


@pytest.mark.req('FACT-CHECK')
def test_anthropic_has_no_quiet_settings():
    assert quiet_settings(role('anthropic', effort='high')) is None


@pytest.mark.req('FACT-CHECK')
def test_executors_are_the_archivist_and_the_auditor():
    memory, auditor, editor = role(), role('anthropic'), role('openai')
    assert resolve_executor({'memory': memory, 'auditor': auditor}, 'fact_arbiter').provider.provider == 'local'
    assert resolve_executor({'memory': memory, 'auditor': auditor}, 'fact_judge').provider.provider == 'anthropic'
    assert resolve_executor({'editor': editor}, 'fact_judge').provider.provider == 'openai'
    assert resolve_executor({'editor': editor}, 'fact_tags') is None and resolve_executor({'memory': memory}, 'fact_judge') is None


@pytest.mark.req('FACT-CHECK')
def test_output_is_min_of_stage_and_role():
    roles = {'memory': role(), 'auditor': role(max_output_tokens=3000)}
    assert {s: resolve_executor(roles, s).max_output_tokens for s in FACT_CHECK_STAGES} == {
        'fact_tags': 20000, 'fact_canon': 16000, 'fact_arbiter': 8000, 'fact_judge': 3000}


@pytest.mark.req('FACT-CHECK')
def test_limits():
    assert LIMITS == {'fact_tags': StageLimit(28800, 12000, 20000), 'fact_canon': StageLimit(28800, 16000, 16000),
                      'fact_arbiter': StageLimit(38400, 16000, 8000), 'fact_judge': StageLimit(57600, 24000, 4000)}


@pytest.mark.parametrize('settings, user, words', [
    (role(), 'я' * 20000, ['38400', 'збільшення лімітів ролі не допоможе']),
    (role(context_tokens=8192, max_output_tokens=4096), 'я' * 9000, ['вікно', '«Архіваріус»', '8192']),
    (role(max_input_chars=2000), 'я' * 3000, ['символів', '«Архіваріус»', '2000']),
], ids=['bytes', 'context', 'chars'])
@pytest.mark.req('FACT-CHECK')
def test_too_large_names_the_limit(tmp_path, settings, user, words):
    _, found = build(tmp_path, settings=resolve_executor({'memory': settings}, 'fact_arbiter'), user=user)
    assert isinstance(found, TooLarge) and all(w in found.reason for w in words)


@pytest.mark.parametrize('stage', FACT_CHECK_STAGES)
@pytest.mark.req('FACT-CHECK')
def test_answer_stays_in_the_attempt_and_no_version_is_written(tmp_path, stage):
    text = '```json\n' + REPLY + '\n```'
    attempt = run(tmp_path, text, stage)
    assert (attempt.state, attempt.context['fact_check_answer'], attempt.result_version_id) == ('completed', text, None)


PROTOCOL = 'Відповідь перевірки фактів не є об’єктом JSON; автоматичного збереження немає.'


@pytest.mark.parametrize('stage', FACT_CHECK_STAGES)
@pytest.mark.parametrize('text, terminal, category, message', [
    ('{"pairs', {'finish_reason': 'length'}, 'output_limit', 'Вичерпано ліміт відповіді'),
    ('', {}, 'empty_output', 'Модель не дала відповіді'),
    ('{"pairs": ["ход�ть"]}', {}, 'broken_output', failure_message(1)),
    ('{', {'finish_reason': 'content_filter'}, 'refusal_content', FACT_CHECK_REFUSED),
    ('Не можу допомогти.', {'refusal': True}, 'refusal_unknown', FACT_CHECK_REFUSED),
    ('не JSON', {}, 'protocol', PROTOCOL), ('[]', {}, 'protocol', PROTOCOL),
    ('', {'type': 'error', 'finish_reason': None, 'message': 'Немає зв’язку', 'failure': {'category': 'technical', 'message': 'x'}}, 'technical', 'Немає зв’язку'),
])
@pytest.mark.req('FACT-CHECK')
def test_failure_categories(tmp_path, stage, text, terminal, category, message):
    attempt = run(tmp_path, text, stage, **terminal)
    failure = attempt.context['fact_check_failure']
    assert attempt.state == 'failed' and 'fact_check_answer' not in attempt.context
    assert failure['category'] == category and failure['message'] == attempt.error == message


@pytest.mark.req('FACT-CHECK')
def test_cancelled_call_is_cancelled(tmp_path):
    attempt = run(tmp_path, REPLY, cancel=True)
    assert attempt.state == 'cancelled' and attempt.context['fact_check_failure']['category'] == 'cancelled'


@pytest.mark.req('FACT-CHECK')
def test_broken_letters_reject_the_answer():
    assert {stage_category(s, 'patches') for s in FACT_CHECK_STAGES} == {1}


@pytest.mark.req('FACT-CHECK')
def test_rating_covers_source_scenes_and_both_roles_need_consent(tmp_path):
    repo, story, scenes, refs = book(tmp_path, (ContentRating(sexual=0, violence=2, themes=1), None))
    for stage in FACT_CHECK_STAGES:
        bundle = build_fact_context(repo, story.id, scenes[1].id, stage, role(), 'Питання', refs)
        assert context_rating(repo, bundle) == (0, 2, 1) and bundle.input_refs == refs
    assert {s: STAGE_POLICY_ROLE[s] for s in FACT_CHECK_STAGES} == {
        'fact_tags': 'memory', 'fact_canon': 'memory', 'fact_arbiter': 'memory', 'fact_judge': 'auditor'}
    assert set(FACT_CHECK_STAGES) <= MULTI_SCENE_STAGES


@pytest.mark.req('FACT-CHECK')
def test_edition_limit_counts_source_scenes(tmp_path, monkeypatch):
    repo, story, scenes, refs = book(tmp_path, (ContentRating(sexual=0, violence=2, themes=0), None))
    seen = []
    monkeypatch.setattr(guard, 'enforce_rating_limit', lambda rating: seen.append(rating.violence))
    build_fact_context(repo, story.id, scenes[1].id, 'fact_arbiter', role(), 'Питання', refs)
    assert set(seen) == {0, 2}


@pytest.mark.req('FACT-CHECK')
def test_custom_prompts_are_not_read(tmp_path):
    repo, story, scenes, refs = book(tmp_path)
    prompt = repo.save_version(story.id, None, 'prompt', 'Власний промпт', [])
    settings = role().model_copy(update={'prompt_version_id': prompt.id, 'stage_prompt_version_ids': {'audit_brief': prompt.id}})
    found = resolve_executor({'memory': settings, 'auditor': settings}, 'fact_judge')
    assert found.prompt_version_id is None and found.stage_prompt_version_ids == {}
    bundle = build_fact_context(repo, story.id, scenes[1].id, 'fact_judge', found, 'Питання', refs)
    assert 'Власний' not in json.dumps(bundle.api_request, ensure_ascii=False)
