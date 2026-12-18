"""MEMORY-FACTS-S04: the request of the stable-facts pass (neutral texts)."""
import json

import pytest

from storygen.domain import ContentRating, SceneCreate, StoryCreate
from storygen.generation import facts_context as fc
from storygen.generation.facts_context import build_facts_context, resolve_facts_model
from storygen.memory.facts_pass import pass_head
from storygen.memory.journal import load_memory
from storygen.providers.models import ProviderSettings, RoleSettings
from storygen.providers.policy import context_rating
from storygen.storage.repository import Repository
from tests.generation import test_memory_stage_narrow as narrow
from tests.storage.test_memory_facts_store import AGE, P2, TOM, book, layer, role, set_prose


def chars(bundle):
    return len(bundle.system_text) + len(bundle.user_text)


def cards(*, provider='anthropic', model='m', **extra):
    return RoleSettings(provider=ProviderSettings(provider=provider, model=model), context_tokens=64000, **extra)


@pytest.mark.req('MEMORY-FACTS')
def test_pass_sees_earlier_facts_not_own(tmp_path):
    repo, story, s1, s2 = book(tmp_path)
    layer(repo, s1)
    layer(repo, s2, rows=(('Анна ходить до млина', 'Анна йде до млина.'),))
    bundle = build_facts_context(repo, s2.id, role())
    assert [e.text for e in load_memory(bundle.fragments['previous_memory']).events] == [TOM[0], 'Млин у Фордгемі']
    assert TOM[0] in bundle.user_text and 'Анна ходить до млина' not in bundle.user_text
    assert bundle.input_refs == [s1.heads['prose'], s2.heads['prose']] and bundle.fragments['facts_prose_id'] == s2.heads['prose']
    assert (bundle.stage, bundle.policy_role, bundle.dependency_snapshot, bundle.target_cas) == ('memory_facts', 'auditor', None, None)
    assert bundle.system_text.startswith(pass_head('uk'))


@pytest.mark.req('MEMORY-FACTS')
def test_removed_fact_is_not_shown(tmp_path):
    from tests.storage.test_memory_facts_store import remove
    repo, story, s1, s2 = book(tmp_path)
    facts, _ = layer(repo, s1)
    remove(repo, s1, facts.events[0].claim_id)
    assert TOM[0] not in build_facts_context(repo, s2.id, role()).user_text


@pytest.mark.req('MEMORY-FACTS')
def test_own_memory_not_required(tmp_path):
    repo, story, s1, s2 = book(tmp_path)
    set_prose(repo, s2, P2 + ' Далі.')
    assert not isinstance(build_facts_context(repo, s2.id, role()), str)
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        scene = repo.get_scene(s2.id)
        repo._save_scene(db, scene.model_copy(update={'heads': {'prose': scene.heads['prose']}}))
    assert not isinstance(build_facts_context(repo, s2.id, role()), str)


@pytest.mark.req('MEMORY-FACTS')
def test_series_start_is_the_first_source_of_the_overlay(tmp_path):
    from storygen.storage import series as store
    from tests.memory.merge_helpers import arc_book, fact, save_scene_journal
    from storygen.memory.series_start import read_series_start
    from tests.series.helpers import into_series
    repo = Repository(tmp_path / 'series')
    item = store.create_series(repo, 'Серія')
    _, first, _ = arc_book(tmp_path, 'A', [['A']], repo=repo)
    into_series(repo, first, item.id, 1)
    _, story, scenes = arc_book(tmp_path, 'A A', [['A']], repo=repo, only={99})
    story = into_series(repo, story, item.id, 2)
    start = read_series_start(repo.read_text(story.series_start_version_id), story.series_start_version_id).journal
    scene = repo.get_scene(scenes[0].id)
    save_scene_journal(repo, scene, start, [fact('Подія 1', scene.heads['prose'])])
    quote = repo.read_text(scene.heads['prose'])
    layer(repo, repo.get_scene(scene.id), rows=(('Сталий факт', quote),))
    bundle = build_facts_context(repo, scenes[1].id, role())
    past = load_memory(bundle.fragments['previous_memory'])
    assert past.source_prose_ids[0] == story.series_start_version_id and start.events
    assert [e.text for e in past.events] == [*(e.text for e in start.events), 'Подія 1', 'Сталий факт']


@pytest.mark.req('MEMORY-FACTS')
def test_first_scene_needs_no_memory(tmp_path):
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Книга'))
    scene = repo.create_scene(story.id, SceneCreate(title='1'))
    assert build_facts_context(repo, scene.id, role()) == fc.NO_PROSE
    set_prose(repo, scene, 'Том — брат Анни.')
    bundle = build_facts_context(repo, scene.id, role())
    assert bundle.input_refs == [bundle.fragments['facts_prose_id']]


@pytest.mark.req('MEMORY-FACTS')
def test_draft_head_is_not_finished_prose(tmp_path):
    repo, story, s1, s2 = book(tmp_path)
    set_prose(repo, s1, '')  # an empty manual version is complete; the kind decides
    draft = repo.save_version(story, s1.id, 'draft', 'Чернетка.', [])
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        scene = repo.get_scene(s1.id)
        repo._save_scene(db, scene.model_copy(update={'heads': {**scene.heads, 'prose': draft.id}}))
    assert build_facts_context(repo, s1.id, role()) == fc.NO_PROSE


@pytest.mark.req('MEMORY-FACTS')
def test_no_past_memory(tmp_path):
    repo, story, s1, s2 = book(tmp_path)
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        scene = repo.get_scene(s1.id)
        repo._save_scene(db, scene.model_copy(update={'heads': {k: v for k, v in scene.heads.items() if k != 'memory'}}))
    assert build_facts_context(repo, s2.id, role()) == fc.NO_PAST


@pytest.mark.req('MEMORY-FACTS')
def test_memory_awaiting_the_author_is_no_past(tmp_path):
    from storygen.memory.reuse import MemoryApprovalRequired, memory_for_update
    repo, story, s1, s2 = book(tmp_path, own=(TOM,))
    set_prose(repo, s1, 'Том — брат Анни. Інше.')
    with pytest.raises(ValueError) as error:
        memory_for_update(repo.context_view(story), s2.id)
    assert isinstance(error.value, MemoryApprovalRequired)
    assert build_facts_context(repo, s2.id, role()) == fc.NO_PAST


@pytest.mark.req('MEMORY-FACTS')
def test_merge_required_is_no_past(tmp_path, monkeypatch):
    from storygen.memory import reuse
    from storygen.memory.previous import MergeRequired
    repo, story, s1, s2 = book(tmp_path)

    def refuse(view, scene_id):
        raise MergeRequired('k')
    monkeypatch.setattr(reuse, 'memory_for_update', refuse)
    assert build_facts_context(repo, s2.id, role()) == fc.NO_PAST


@pytest.mark.req('MEMORY-FACTS')
def test_flashback_and_bible_have_no_layer(tmp_path):
    repo, story, s1, s2 = book(tmp_path)
    repo.update_scene_metadata(s2.id, {'flashback': True}, s2.revision)
    assert build_facts_context(repo, s2.id, role()) == fc.NOT_FOR_SCENE
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        repo._save_story(db, repo._active_story(db, story).model_copy(update={'series_id': story, 'series_bible': True}))
    assert build_facts_context(repo, s1.id, role()) == fc.NOT_FOR_SCENE


@pytest.mark.req('MEMORY-FACTS')
def test_bad_overlay(tmp_path, monkeypatch):
    from storygen.memory import facts_overlay

    def refuse(*_):
        raise ValueError('ні')
    repo, story, s1, s2 = book(tmp_path)
    monkeypatch.setattr(facts_overlay, 'facts_overlay', refuse)
    assert build_facts_context(repo, s2.id, role()) == fc.BAD_OVERLAY


@pytest.mark.req('MEMORY-FACTS')
def test_rating_limit_is_the_reason(tmp_path):
    from storygen.rating.guard import EMPTY_CAST
    repo, story, s1, s2 = book(tmp_path)
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        repo._save_scene(db, s2.model_copy(update={'content_rating': ContentRating(sexual=1, violence=0, themes=0)}))
    assert build_facts_context(repo, s2.id, role()) == EMPTY_CAST.format(n=1)


@pytest.mark.req('MEMORY-FACTS')
def test_size_limit_is_in_bytes(tmp_path, monkeypatch):
    repo, scene = narrow.story(tmp_path)
    full = build_facts_context(repo, scene.id, narrow.role())
    size = fc.request_bytes(full.api_request)
    assert size > len(json.dumps(full.api_request, ensure_ascii=False, separators=(',', ':')))
    monkeypatch.setattr(fc, 'PASS_INPUT_BYTES', size)
    assert 'narrow' not in build_facts_context(repo, scene.id, narrow.role()).memory_metrics
    monkeypatch.setattr(fc, 'PASS_INPUT_BYTES', size - 1)
    small = build_facts_context(repo, scene.id, narrow.role())
    assert small.memory_metrics['narrow']['hidden'] == 40 and small.context_warnings
    assert fc.request_bytes(small.api_request) < size
    monkeypatch.setattr(fc, 'PASS_INPUT_BYTES', 10)
    assert build_facts_context(repo, scene.id, narrow.role()) == fc.TOO_LARGE
    assert fc.TOO_LARGE == 'запит більший за 96000 байтів навіть зі звуженим каталогом; збільшення лімітів ролі не допоможе'


@pytest.mark.req('MEMORY-FACTS')
def test_narrowed_bounds_go_with_the_narrowed_request(tmp_path):
    repo, scene = narrow.story(tmp_path)
    full = build_facts_context(repo, scene.id, narrow.role())
    small = build_facts_context(repo, scene.id, narrow.role(max_input_chars=chars(full) - 500))
    assert chars(small) <= chars(full) - 500
    assert len(json.loads(small.fragments['memory_schema_bounds'])['mutable']['character_states']) == 2


@pytest.mark.req('MEMORY-FACTS')
def test_role_limit_reason_names_window_and_need(tmp_path):
    repo, story, s1, s2 = book(tmp_path)
    need = build_facts_context(repo, s2.id, role()).estimated_tokens
    reason = build_facts_context(repo, s2.id, role().model_copy(update={'context_tokens': 2048, 'max_output_tokens': 1000}))
    assert reason == fc.ROLE_LIMIT_TOKENS.format(need=need + 1000, have=2048)
    total = chars(build_facts_context(repo, s2.id, role()))
    assert build_facts_context(repo, s2.id, role().model_copy(update={'max_input_chars': 100})) == fc.ROLE_LIMIT_CHARS.format(need=total, have=100)


@pytest.mark.req('MEMORY-FACTS')
def test_custom_prompts_are_not_read(tmp_path):
    repo, story, s1, s2 = book(tmp_path)
    auditor = cards(prompt_version_id='x', stage_prompt_version_ids={'audit_brief': 'y'})
    plain = resolve_facts_model({'auditor': cards()})
    assert resolve_facts_model({'auditor': auditor, 'memory': cards(prompt_version_id='z')}) == plain
    assert build_facts_context(repo, s2.id, auditor).api_request == build_facts_context(repo, s2.id, cards()).api_request


@pytest.mark.parametrize('provider, field, sent', [('anthropic', 'anthropic_effort', 'medium'),
                                                   ('openai', 'openai_reasoning_effort', None),
                                                   ('openrouter', 'openrouter_reasoning_effort', None),
                                                   ('venice', 'venice_reasoning_effort', None)])
@pytest.mark.req('MEMORY-FACTS')
def test_effort_of_an_auditor_without_one(provider, field, sent):
    settings = resolve_facts_model({'auditor': cards(provider=provider, max_output_tokens=8000)})
    assert getattr(settings.provider, field) == sent == fc.pass_effort(settings)
    assert ProviderSettings.model_validate(settings.provider.model_dump()) == settings.provider
    assert settings.max_output_tokens == 4000


@pytest.mark.parametrize('provider, field', fc.EFFORT_FIELDS.items())
@pytest.mark.req('MEMORY-FACTS')
def test_effort_of_the_auditor_is_kept(provider, field):
    own = RoleSettings(provider=ProviderSettings(provider=provider, model='m', **{field: 'low'}), context_tokens=64000)
    assert fc.pass_effort(resolve_facts_model({'auditor': own})) == 'low'


@pytest.mark.req('MEMORY-FACTS')
def test_none_is_sent_as_none_and_no_effort_sends_no_reasoning(tmp_path):
    repo, story, s1, s2 = book(tmp_path)
    off = RoleSettings(provider=ProviderSettings(provider='openrouter', model='m', openrouter_reasoning_effort='none'),
                       context_tokens=64000)
    assert build_facts_context(repo, s2.id, resolve_facts_model({'auditor': off})).api_request['reasoning'] == {'effort': 'none'}
    plain = build_facts_context(repo, s2.id, resolve_facts_model({'auditor': cards(provider='openrouter')})).api_request
    assert 'reasoning' not in plain


@pytest.mark.req('MEMORY-FACTS')
def test_derived_auditor_takes_the_editor_effort():
    editor = RoleSettings(provider=ProviderSettings(provider='openrouter', model='e', openrouter_reasoning_effort='high'))
    assert fc.pass_effort(resolve_facts_model({'editor': editor})) == 'high'


@pytest.mark.req('MEMORY-FACTS')
def test_no_effort_for_local_and_venice_without_thinking():
    local = resolve_facts_model({'auditor': cards(provider='local', max_output_tokens=1000)})
    assert fc.pass_effort(local) is None and local.max_output_tokens == 1000
    quiet = RoleSettings(provider=ProviderSettings(provider='venice', model='m', venice_disable_thinking=True))
    settings = resolve_facts_model({'auditor': quiet})
    assert fc.pass_effort(settings) is None and ProviderSettings.model_validate(settings.provider.model_dump())


@pytest.mark.req('MEMORY-FACTS')
def test_model_is_the_auditor_then_the_editor():
    assert resolve_facts_model({}) is None
    assert resolve_facts_model({'editor': cards(model='e')}).provider.model == 'e'
    assert resolve_facts_model({'editor': cards(model='e'), 'auditor': cards(model='a')}).provider.model == 'a'


@pytest.mark.req('MEMORY-FACTS')
def test_request_rating_counts_earlier_scenes(tmp_path):
    repo, story, s1, s2 = book(tmp_path)
    bundle = build_facts_context(repo, s2.id, role())
    low = context_rating(repo, bundle)
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        repo._save_scene(db, repo.get_scene(s1.id).model_copy(update={'content_rating': ContentRating(sexual=0, violence=2, themes=0)}))
    assert low[1] < 2 and context_rating(repo, bundle)[1] == 2


@pytest.mark.req('MEMORY-FACTS')
def test_schema_is_the_memory_one(tmp_path):
    repo, story, s1, s2 = book(tmp_path)
    layer(repo, s1, rows=(AGE,))
    settings = RoleSettings(provider=ProviderSettings(provider='anthropic', model='m', response_mode='json_schema'), context_tokens=64000)
    body = build_facts_context(repo, s2.id, settings).api_request
    assert body['response_format']['json_schema']['name'] == 'memory'
    assert set(body['response_format']['json_schema']['schema']['properties']) == {'schema_version', 'core', 'threads', 'add', 'change'}
