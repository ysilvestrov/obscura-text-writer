"""CHARACTER-EXTRACT-S16: the plan of a character search the chat runs — no Memory role, budget limit or model policy."""
import pytest

from storygen.authoring.blueprints import save_role_settings
from storygen.characters.extract_plan import NO_BUDGET_LIMIT, NO_PROSE, chat_extractor, extract_plan
from storygen.domain import SceneCreate, StoryCreate
from storygen.generation.dependencies import save_manual_prose
from storygen.generation.extract_context import EXTRACT_TEMPERATURE
from storygen.providers.models import ProviderSettings, RoleSettings
from storygen.run_models import RANGE_TRASHED
from storygen.storage.repository import Repository

WORDS = ' '.join(['слово'] * 600) + '.'
NO_COST = {'per_call_usd': None, 'total_usd': None, 'typical_usd': None, 'reason': None}


def book(tmp_path, texts, role=None):
    """A book with prose and, when given, a Memory role."""
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Книга чату'))
    scenes = [repo.create_scene(story.id, SceneCreate(title=f'Сцена {i + 1}')) for i in range(len(texts))]
    for scene, text in zip(scenes, texts):
        if text:
            save_manual_prose(repo, scene.id, text, repo.get_scene(scene.id).revision)
    if role is not None:
        save_role_settings(repo, story.id, 'memory', role, repo.get_story(story.id).revision)
    return repo, repo.get_story(story.id), [repo.get_scene(s.id) for s in scenes]


def cloud(model='cloud-model'):
    return RoleSettings(provider=ProviderSettings(provider='openrouter', model=model), context_tokens=32768,
                        max_input_chars=20000, max_output_tokens=1000)


@pytest.mark.req('CHARACTER-EXTRACT')
def test_chat_plan_ready_without_memory_role(tmp_path):
    repo, story, scenes = book(tmp_path, [WORDS, WORDS])
    plan = extract_plan(repo, story.id, 1000, executor='chat')
    assert plan['ready'] is True and plan['reason'] is None
    assert plan['groups'] == [[s.id] for s in scenes] and plan['calls_bound'] == 6
    assert plan['cost'] == NO_COST and len(plan['plan_fingerprint']) == 64
    assert extract_plan(repo, story.id)['ready'] is False  # the model plan still needs the role


@pytest.mark.req('CHARACTER-EXTRACT')
def test_chat_plan_ignores_budget_limit(tmp_path):
    repo, story, _ = book(tmp_path, [WORDS], cloud())
    assert extract_plan(repo, story.id)['reason'] == NO_BUDGET_LIMIT
    plan = extract_plan(repo, story.id, executor='chat')
    assert plan['ready'] is True and plan['cost'] == NO_COST


@pytest.mark.req('CHARACTER-EXTRACT')
def test_chat_fingerprint_ignores_the_model(tmp_path):
    repo, story, _ = book(tmp_path, [WORDS], cloud())
    before = extract_plan(repo, story.id, executor='chat')['plan_fingerprint']
    save_role_settings(repo, story.id, 'memory', cloud('other/model'), repo.get_story(story.id).revision)
    assert extract_plan(repo, story.id, executor='chat')['plan_fingerprint'] == before
    assert extract_plan(repo, story.id)['plan_fingerprint'] != before


@pytest.mark.req('CHARACTER-EXTRACT')
def test_chat_fingerprint_follows_prose(tmp_path):
    repo, story, scenes = book(tmp_path, [WORDS])
    before = extract_plan(repo, story.id, executor='chat')['plan_fingerprint']
    save_manual_prose(repo, scenes[0].id, 'Інший текст сцени.', repo.get_scene(scenes[0].id).revision)
    assert extract_plan(repo, story.id, executor='chat')['plan_fingerprint'] != before


@pytest.mark.req('CHARACTER-EXTRACT')
def test_chat_plan_keeps_prose_and_range_reasons(tmp_path):
    repo, story, scenes = book(tmp_path, ['', ''])
    assert extract_plan(repo, story.id, executor='chat')['reason'] == NO_PROSE
    repo, story, scenes = book(tmp_path / 'range', [WORDS, WORDS])
    from storygen.authoring.trash import trash_scene
    trash_scene(repo, story.id, scenes[1].id, repo.get_scene(scenes[1].id).revision)
    plan = extract_plan(repo, story.id, scene_range=(scenes[0].id, scenes[1].id), executor='chat')
    assert plan['ready'] is False and plan['reason'] == RANGE_TRASHED


@pytest.mark.req('CHARACTER-EXTRACT')
def test_chat_extractor_uses_role_or_chat_defaults(tmp_path):
    repo, story, _ = book(tmp_path, [WORDS])
    default = chat_extractor(repo, story.id)
    assert default.provider.model == 'external-chat' and default.temperature == EXTRACT_TEMPERATURE
    repo, story, _ = book(tmp_path / 'role', [WORDS], cloud())
    assert chat_extractor(repo, story.id).provider.model == 'cloud-model'
