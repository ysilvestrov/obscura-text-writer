"""LITERARY-EDITOR: what the editor reads (working text), the by-scenes request, its answer and the stage."""
import json
import threading

import pytest

from storygen.authoring.blueprints import save_role_settings
from storygen.domain import ContentRating, SceneCreate, StoryCreate
from storygen.generation.context import ContextOverflow
from storygen.generation.dependencies import save_manual_draft, save_manual_prose
from storygen.generation.literary_context import build_literary_context
from storygen.generation.literary_material import NO_TEXT, OUTLINE, PENDING, UNREADABLE, skip_reason, working_text
from storygen.generation.literary_output import parse_literary
from storygen.generation.stages import execute_stage
from storygen.providers.models import ProviderSettings, RoleSettings
from storygen.providers.policy import ModelPolicyBlocked
from storygen.providers.streaming import GenerationEvent
from storygen.storage.repository import Repository

NOTE = {'title': 'Зайве пояснення', 'quotes': [{'scene': 3, 'text': 'Текст три'}], 'comment': 'Читач уже зрозумів.'}


def role(**extra):
    return RoleSettings(**{'provider': ProviderSettings(model='lit'), 'context_tokens': 100_000, 'max_output_tokens': 8_000,
                           'max_input_chars': 500_000, **extra})


def prose(repo, scene_id, text, content_format=None):
    return save_manual_prose(repo, scene_id, text, repo.get_scene(scene_id).revision, content_format)


def draft(repo, scene_id, text, content_format=None):
    return save_manual_draft(repo, scene_id, text, repo.get_scene(scene_id).revision, content_format)


def book(tmp_path, *texts, **story):
    """Scenes «Перша», «Друга»… with the given prose; None — a scene without a text."""
    repo = Repository(tmp_path)
    created = repo.create_story(StoryCreate(title='Книга', **story))
    names = ('Перша', 'Друга', 'Третя', 'Четверта')
    scenes = [repo.create_scene(created.id, SceneCreate(title=name, beats='Студія')) for name, _ in zip(names, texts)]
    for scene, text in zip(scenes, texts):
        text is None or prose(repo, scene.id, text)
    return repo, created, [repo.get_scene(s.id) for s in scenes]


def three(tmp_path, **story):
    return book(tmp_path, 'Текст один.', 'Текст два.', 'Текст три.', **story)


def stamp(repo, version_id, when):
    """The creation time of a version, which decides which head is later."""
    with repo.db.connection() as db:
        db.execute("UPDATE versions SET payload=json_set(payload,'$.created_at',?) WHERE id=?", (when, version_id))
    repo.db.bump_generation()


def outline(repo, version_id):
    with repo.db.connection() as db:
        db.execute("UPDATE versions SET payload=json_set(payload,'$.draft_form','outline') WHERE id=?", (version_id,))
    repo.db.bump_generation()


def read(repo, story, scene_id, source=None):
    view = repo.context_view(story.id)
    return working_text(view, view.get_scene(scene_id), source)


def reason(repo, story, scene_id, source=None):
    view = repo.context_view(story.id)
    return skip_reason(repo, view, view.get_scene(scene_id), source)


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('draft_time, prose_time, head', [('2026-02-02', '2026-01-01', 'draft'), ('2026-01-01', '2026-02-02', 'prose'),
                                                          ('2026-01-01', '2026-01-01', 'prose')])
def test_the_later_head_is_read_and_a_tie_is_the_prose(tmp_path, draft_time, prose_time, head):
    repo, story, (scene,) = book(tmp_path, 'Проза.')
    stamp(repo, draft(repo, scene.id, 'Чернетка.').id, draft_time)
    stamp(repo, scene.heads['prose'], prose_time)
    got = read(repo, story, scene.id)
    assert (got.head, got.number, got.title, got.source) == (head, 1, 'Перша', {'draft': 'Чернетка.', 'prose': 'Проза.'}[head])
    assert got.version_id == repo.get_scene(scene.id).heads[head]


@pytest.mark.req('LITERARY-EDITOR')
def test_the_author_can_choose_the_other_head(tmp_path):
    repo, story, (scene,) = book(tmp_path, 'Проза.')
    draft(repo, scene.id, 'Чернетка.')
    assert read(repo, story, scene.id, 'prose').source == 'Проза.'
    assert read(repo, story, scene.id, 'draft').source == 'Чернетка.'


@pytest.mark.req('LITERARY-EDITOR')
def test_a_newer_outline_is_not_reviewed_but_the_scene_still_gives_its_prose(tmp_path):
    repo, story, (scene,) = book(tmp_path, 'Проза.')
    outline(repo, draft(repo, scene.id, '1. Крок.').id)
    assert read(repo, story, scene.id).source == 'Проза.'
    assert reason(repo, story, scene.id) == OUTLINE
    assert reason(repo, story, scene.id, 'draft') == OUTLINE
    assert reason(repo, story, scene.id, 'prose') is None


@pytest.mark.req('LITERARY-EDITOR')
def test_an_outline_older_than_the_prose_gives_way_to_it(tmp_path):
    repo, story, (scene,) = book(tmp_path, 'Проза.')
    ref = draft(repo, scene.id, '1. Крок.')
    outline(repo, ref.id)
    stamp(repo, ref.id, '2020-01-01')
    assert (read(repo, story, scene.id).source, reason(repo, story, scene.id)) == ('Проза.', None)


@pytest.mark.req('LITERARY-EDITOR')
def test_an_outline_without_prose_and_an_empty_scene_have_no_text(tmp_path):
    repo, story, (first, second) = book(tmp_path, None, None)
    outline(repo, draft(repo, first.id, '1. Крок.').id)
    assert (read(repo, story, first.id), reason(repo, story, first.id)) == (None, OUTLINE)
    assert (read(repo, story, second.id), reason(repo, story, second.id)) == (None, NO_TEXT)
    assert reason(repo, story, second.id, 'prose') == NO_TEXT


@pytest.mark.req('LITERARY-EDITOR')
def test_a_text_that_cannot_hold_comments_is_refused_before_the_call(tmp_path):
    repo, story, (first, second) = book(tmp_path, None, 'Далі.')
    prose(repo, first.id, '&#128;— Привіт.', 'markdown')
    assert (reason(repo, story, first.id), reason(repo, story, second.id)) == (UNREADABLE, None)


def proposal(repo, story, scene, stage, context):
    from storygen.domain import StageAttempt, new_id
    repo.save_attempt(StageAttempt(id=new_id(), story_id=story.id, scene_id=scene.id, stage=stage, state='needs_review', context=context,
                                   partial_path='stories/x/partial.txt'))


@pytest.mark.req('LITERARY-EDITOR')
def test_a_live_proposal_blocks_the_scene_and_an_outdated_one_does_not(tmp_path):
    repo, story, (scene,) = book(tmp_path, 'Проза.')
    ref = draft(repo, scene.id, 'Чернетка.')
    scene = repo.get_scene(scene.id)
    target = {'scene_id': scene.id, 'head': 'prose', 'version_id': scene.heads['prose'], 'head_revision': scene.head_revisions['prose']}
    proposal(repo, story, scene, 'edit', {'copyedit_proposal': {'draft_id': ref.id}, 'target_cas': target})
    assert reason(repo, story, scene.id) == PENDING
    prose(repo, scene.id, 'Нова проза.')
    assert reason(repo, story, scene.id) is None


@pytest.mark.req('LITERARY-EDITOR')
def test_a_rewrite_and_an_editor_import_block_the_scene(tmp_path):
    repo, story, (first, second) = book(tmp_path, 'Проза.', 'Друга проза.')
    ref = draft(repo, first.id, 'Чернетка.')
    first = repo.get_scene(first.id)
    target = {'scene_id': first.id, 'head': 'draft', 'version_id': ref.id, 'head_revision': first.head_revisions['draft']}
    proposal(repo, story, first, 'rewrite', {'rewrite_proposal': {'source_id': ref.id}, 'target_cas': target})
    proposal(repo, story, second, 'edit', {'editor_import': {'x': 1}})
    assert [reason(repo, story, s.id) for s in (first, second)] == [PENDING, PENDING]
    draft(repo, first.id, 'Інша чернетка.')
    assert reason(repo, story, first.id) is None


@pytest.mark.req('LITERARY-EDITOR')
def test_request_puts_the_earlier_scenes_first_and_names_the_reviewed_one(tmp_path):
    repo, story, scenes = three(tmp_path)
    context = build_literary_context(repo, scenes[2].id, role())
    assert context.user_text == ('ПОПЕРЕДНІ СЦЕНИ\n\n=== СЦЕНА 1. Перша ===\nТекст один.\n\n=== СЦЕНА 2. Друга ===\nТекст два.\n\n'
                                 'СЦЕНА ДЛЯ ПЕРЕВІРКИ\n\n=== СЦЕНА 3. Третя ===\nТекст три.')
    assert context.input_refs == [s.heads['prose'] for s in scenes]
    assert json.loads(context.fragments['literary_texts']) == [[s.id, i + 1, s.heads['prose']] for i, s in enumerate(scenes)]
    assert (context.fragments['literary_target'], context.fragments['literary_dropped']) == (scenes[2].id, '0')
    assert (context.stage, context.policy_role, context.target_cas) == ('literary', 'literary', None)


@pytest.mark.req('LITERARY-EDITOR')
def test_the_next_scene_starts_with_the_same_text(tmp_path):
    repo, _, scenes = book(tmp_path, 'Один.', 'Два.', 'Три.', 'Чотири.')
    third, fourth = (build_literary_context(repo, s.id, role()).user_text for s in scenes[2:])
    shared = 'ПОПЕРЕДНІ СЦЕНИ\n\n=== СЦЕНА 1. Перша ===\nОдин.\n\n=== СЦЕНА 2. Друга ===\nДва.\n\n'
    assert third.startswith(shared) and fourth.startswith(shared)


@pytest.mark.req('LITERARY-EDITOR')
def test_first_scene_has_no_earlier_section_and_english_story_has_english_headings(tmp_path):
    repo, _, scenes = three(tmp_path, language='en')
    context = build_literary_context(repo, scenes[0].id, role())
    assert context.user_text == 'SCENE TO REVIEW\n\n=== SCENE 1. Перша ===\nТекст один.'
    assert context.system_text.startswith('You are a literary editor.')


@pytest.mark.req('LITERARY-EDITOR')
def test_a_trashed_scene_is_not_read(tmp_path):
    repo, story, scenes = three(tmp_path)
    from storygen.authoring.trash import trash_scene
    trash_scene(repo, story.id, scenes[0].id, repo.get_scene(scenes[0].id).revision)
    text = build_literary_context(repo, scenes[2].id, role()).user_text
    assert 'Текст один.' not in text and '=== СЦЕНА 1. Друга ===' in text


@pytest.mark.req('LITERARY-EDITOR')
def test_the_oldest_scenes_are_dropped_whole_when_the_request_does_not_fit(tmp_path):
    repo, _, scenes = book(tmp_path, 'Перший текст. ' * 400, 'Другий текст.', 'Третій текст.')
    context = build_literary_context(repo, scenes[2].id, role(max_input_chars=5_000))
    assert context.fragments['literary_dropped'] == '1'
    assert context.user_text.startswith('Пропущено попередніх сцен: 1.\n\nПОПЕРЕДНІ СЦЕНИ\n\n=== СЦЕНА 2. Друга ===\nДругий текст.')
    assert scenes[0].heads['prose'] not in context.input_refs


@pytest.mark.req('LITERARY-EDITOR')
def test_dropped_scenes_are_replaced_by_the_memory_after_them(tmp_path, monkeypatch):
    repo, _, scenes = book(tmp_path, 'Перший текст. ' * 400, 'Другий текст.', 'Третій текст.')
    from storygen.generation import literary_context
    seen = []

    def memory(view, story, scene, now):
        seen.append((scene.id, now.id))
        return 'Юлія пішла.', ['source']
    monkeypatch.setattr(literary_context, '_memory', memory)
    context = build_literary_context(repo, scenes[2].id, role(max_input_chars=5_000))
    assert context.user_text.startswith('Пропущено попередніх сцен: 1. Пам’ять про них:\nЮлія пішла.\n\nПОПЕРЕДНІ СЦЕНИ')
    assert set(seen) == {(scenes[1].id, scenes[2].id)} and context.input_refs[-1] == 'source'


@pytest.mark.req('LITERARY-EDITOR')
def test_a_memory_too_long_for_the_request_is_left_out(tmp_path, monkeypatch):
    repo, _, scenes = book(tmp_path, 'Перший текст. ' * 400, 'Другий текст.', 'Третій текст.')
    from storygen.generation import literary_context
    monkeypatch.setattr(literary_context, '_memory', lambda *_: ('Пам’ять. ' * 900, ['source']))
    context = build_literary_context(repo, scenes[2].id, role(max_input_chars=5_000))
    assert context.user_text.startswith('Пропущено попередніх сцен: 1.\n\nПОПЕРЕДНІ СЦЕНИ\n\n=== СЦЕНА 2. Друга ===')
    assert context.fragments['literary_dropped'] == '1' and 'source' not in context.input_refs


@pytest.mark.req('LITERARY-EDITOR')
def test_a_scene_larger_than_the_limit_is_an_overflow(tmp_path):
    repo, _, scenes = book(tmp_path, 'Один.', 'Дуже довгий текст. ' * 400)
    with pytest.raises(ContextOverflow):
        build_literary_context(repo, scenes[1].id, role(max_input_chars=5_000))


@pytest.mark.req('LITERARY-EDITOR')
def test_the_policy_rating_is_the_highest_of_the_read_scenes(tmp_path):
    repo, story, scenes = three(tmp_path)
    from storygen.providers.policy import context_rating
    with repo.db.connection() as db:
        db.execute("UPDATE scenes SET payload=json_set(payload,'$.content_rating',json(?)) WHERE id=?",
                   (ContentRating(sexual=0, violence=2, themes=0).model_dump_json(), scenes[0].id))
    repo.db.bump_generation()
    assert max(context_rating(repo, build_literary_context(repo, scenes[2].id, role()))) == 2


@pytest.mark.req('LITERARY-EDITOR')
def test_a_custom_prompt_replaces_the_instruction(tmp_path):
    repo, story, scenes = three(tmp_path)
    from storygen.prompt_contracts import expected_contract
    ref = repo.save_version(story.id, None, 'prompt', 'Моя вказівка.', [], prompt_contract=expected_contract('literary', role()))
    context = build_literary_context(repo, scenes[0].id, role(prompt_version_id=ref.id))
    assert context.system_text == 'Моя вказівка.' and ref.id in context.input_refs


@pytest.mark.req('LITERARY-EDITOR')
def test_strict_schema_is_sent_when_the_provider_takes_it(tmp_path):
    repo, _, scenes = three(tmp_path)
    settings = role(provider=ProviderSettings(provider='openrouter', model='x/y', response_mode='json_schema'))
    sent = build_literary_context(repo, scenes[0].id, settings).api_request['response_format']['json_schema']
    assert (sent['name'], sent['strict'], list(sent['schema']['properties'])) == ('literary', True, ['notes'])


@pytest.mark.req('LITERARY-EDITOR')
def test_answer_with_and_without_a_fence_and_an_empty_list():
    raw = json.dumps({'notes': [NOTE]}, ensure_ascii=False)
    assert parse_literary(raw).model_dump() == parse_literary(f'```json\n{raw}\n```').model_dump() == {'notes': [NOTE]}
    assert parse_literary('{"notes":[]}').notes == []


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('notes', [[NOTE] * 401, [{**NOTE, 'quotes': NOTE['quotes'] * 9}], [{**NOTE, 'quotes': []}],
                                   [{**NOTE, 'quotes': [{'scene': 1, 'text': ' '}]}], [{**NOTE, 'title': 'я' * 201}],
                                   [{**NOTE, 'comment': 'я' * 4001}], [{**NOTE, 'comment': ' '}]])
def test_an_answer_outside_the_contract_is_rejected(notes):
    with pytest.raises(ValueError, match='Відповідь Літературного редактора не відповідає схемі'):
        parse_literary(json.dumps({'notes': notes}, ensure_ascii=False))


@pytest.mark.req('LITERARY-EDITOR')
def test_a_broken_json_is_rejected():
    with pytest.raises(ValueError, match='не відповідає схемі'):
        parse_literary('{"notes":[{"title":"Обірв')


class Gateway:
    def __init__(self, text, finish_reason='stop', refusal=False):
        self.text, self.finish_reason, self.refusal = text, finish_reason, refusal
        self.calls = []

    def stream(self, context, cancel):
        self.calls.append(context)
        yield GenerationEvent(type='delta', text=self.text)
        yield GenerationEvent(type='terminal', finish_reason=self.finish_reason, refusal=self.refusal)


def execute(repo, scene, gateway, settings=None):
    return execute_stage(repo, scene.id, 'literary', build_literary_context(repo, scene.id, settings or role()), gateway,
                         threading.Event(), lambda _: None)


@pytest.mark.req('LITERARY-EDITOR')
def test_the_stage_keeps_the_answer_and_writes_no_version(tmp_path):
    repo, story, scenes = three(tmp_path)
    before = [ref.id for ref in repo.list_versions(story.id, scenes[2].id)]
    attempt = execute(repo, scenes[2], Gateway(json.dumps({'notes': [NOTE]}, ensure_ascii=False)))
    assert (attempt.state, attempt.context['literary_response'], attempt.result_version_id) == ('completed', {'notes': [NOTE]}, None)
    assert [ref.id for ref in repo.list_versions(story.id, scenes[2].id)] == before


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('text, finish, refusal, category', [
    ('{"notes":[', 'length', False, 'output_limit'), ('{"notes":[', 'stop', False, 'protocol'), (' ', 'stop', False, 'empty_output'),
    ('Не можу.', 'content_filter', False, 'refusal_content'), ('Не можу.', 'stop', True, 'refusal_unknown')])
def test_a_failed_answer_names_its_category(tmp_path, text, finish, refusal, category):
    repo, _, scenes = three(tmp_path)
    attempt = execute(repo, scenes[2], Gateway(text, finish, refusal))
    assert (attempt.state, attempt.context['literary_failure']['category']) == ('failed', category)
    assert attempt.context['literary_failure']['message'] == attempt.error
    assert 'literary_response' not in attempt.context


@pytest.mark.req('LITERARY-EDITOR')
def test_the_stage_runs_in_a_story_the_author_writes(tmp_path):
    repo, story, scenes = three(tmp_path)
    with repo.db.connection() as db:
        db.execute("UPDATE stories SET payload=json_set(payload,'$.writing_mode','author') WHERE id=?", (story.id,))
    repo.db.bump_generation()
    assert repo.get_story(story.id).writing_mode == 'author'
    assert execute(repo, scenes[2], Gateway('{"notes":[]}')).state == 'completed'


@pytest.mark.req('LITERARY-EDITOR')
def test_an_adult_scene_needs_consent_for_the_literary_role(tmp_path):
    repo, _, scenes = three(tmp_path, content_rating=ContentRating(sexual=0, violence=2, themes=0))
    settings = role(provider=ProviderSettings(provider='openrouter', model='x/y'))
    gateway = Gateway('{"notes":[]}')
    with pytest.raises(ModelPolicyBlocked, match='Літературний редактор'):
        execute(repo, scenes[2], gateway, settings)
    assert gateway.calls == []


@pytest.mark.req('LITERARY-EDITOR')
def test_own_row_is_not_needed_for_the_role(tmp_path):
    from storygen.generation.literary_settings import literary_role
    repo, story, scenes = three(tmp_path)
    save_role_settings(repo, story.id, 'writer', RoleSettings(provider=ProviderSettings(model='writer')), repo.get_story(story.id).revision)
    assert build_literary_context(repo, scenes[0].id, literary_role(repo, story.id)).settings.provider.model == 'writer'
