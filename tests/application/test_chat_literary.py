"""LITERARY-EDITOR: a chat reviews a scene itself — the task it takes and the notes it sends back; no provider is called."""
import json

import pytest

from storygen.application.chat_literary import SKIPPED, literary_result, literary_task
from storygen.application.chat_stages import STALE_TASK, ChatStageRejected
from storygen.authoring.blueprints import save_role_settings
from storygen.domain import RevisionConflict, SceneCreate, StoryCreate
from storygen.generation.literary_material import NO_TEXT, OUTLINE, PENDING, UNREADABLE
from storygen.generation.literary_output import SCHEMA_MISMATCH
from storygen.generation.literary_plan import BIBLE, RUNNING
from storygen.generation.prompts import default_prompt
from storygen.storage import series
from tests.generation.test_literary_context import book, draft, outline, proposal, prose, role
from tests.generation.test_literary_review import mine, save
from tests.generation.test_literary_scene_time import planned, replan



def answer(*notes):
    """Each note: (title, (scene number, quote), …)."""
    return json.dumps({'notes': [{'title': title, 'quotes': [{'scene': n, 'text': text} for n, text in quotes], 'comment': 'Чому?'}
                                 for title, *quotes in notes]}, ensure_ascii=False)


def send(repo, scene, *notes, task=None):
    task = task or literary_task(repo, scene.id)
    return literary_result(repo, scene.id, task['task_fingerprint'], answer(*notes))


def comments(repo, scene):
    """(quote, titles of the notes in it) of every comment; the scene has a comment set."""
    return [(c.anchor.source_quote, [mark.title for mark in c.marks]) for c in repo.get_comment_set(scene.id).comments]


@pytest.mark.req('LITERARY-EDITOR')
def test_the_task_carries_only_the_text_of_its_scene(tmp_path):
    repo, story, scenes = book(tmp_path, 'Дощ ішов.', 'Кіт спав.', 'Лампа горіла.')
    draft(repo, scenes[0].id, 'Дощ ущух.')
    task = literary_task(repo, scenes[1].id)
    assert task['material'] == 'СЦЕНА ДЛЯ ПЕРЕВІРКИ\n\n=== СЦЕНА 2. Друга ===\nКіт спав.'
    assert task['earlier_scenes'] == [{'scene_id': scenes[0].id, 'number': 1, 'title': 'Перша', 'material': 'draft', 'time': ''}]
    assert (task['scene_id'], task['stage'], task['source'], task['result_format'], task['next_offset'], task['warnings']) == (
        scenes[1].id, 'literary', 'prose', 'json', None, [])
    assert task['revision'] == repo.get_scene(scenes[1].id).revision


@pytest.mark.req('LITERARY-EDITOR')
def test_the_task_has_the_time_of_its_scene_and_of_the_earlier_ones(tmp_path):
    repo, story, scenes = planned(tmp_path, 'Початок: день 1\nКінець: день 2', 'Початок: день 3')
    task = literary_task(repo, scenes[1].id)
    assert task['material'] == 'СЦЕНА ДЛЯ ПЕРЕВІРКИ\n\n=== СЦЕНА 2. С2 ===\nЧас за планом: від день 3\nТекст 2.'
    assert [row['time'] for row in task['earlier_scenes']] == ['день 1 — день 2']


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('changed', [0, 1])
def test_a_task_is_stale_after_the_time_of_its_scene_or_an_earlier_one_changed(tmp_path, changed):
    repo, story, scenes = planned(tmp_path, 'Початок: день 1', 'Початок: день 2', 'Початок: день 3')
    task = literary_task(repo, scenes[1].id)
    replan(repo, scenes[changed], 'Початок: день 9')
    with pytest.raises(RevisionConflict, match='Завдання застаріло'):
        send(repo, scenes[1], ('А', (2, 'Текст 2')), task=task)


@pytest.mark.req('LITERARY-EDITOR')
def test_a_task_stays_good_after_the_time_of_a_later_scene_changed(tmp_path):
    repo, story, scenes = planned(tmp_path, 'Початок: день 1', 'Початок: день 2', 'Початок: день 3')
    task = literary_task(repo, scenes[1].id)
    replan(repo, scenes[2], 'Початок: день 9')
    assert send(repo, scenes[1], ('А', (2, 'Текст 2')), task=task)['placed'] == 1


@pytest.mark.req('LITERARY-EDITOR')
def test_a_quote_of_the_time_line_is_not_a_place_in_the_scene(tmp_path):
    repo, story, (scene,) = planned(tmp_path, 'Початок: день 1')
    result = send(repo, scene, ('А', (1, 'Час за планом: від день 1')))
    assert (result['placed'], [item['reason'] for item in result['unplaced']]) == (0, ['not_found'])


@pytest.mark.req('LITERARY-EDITOR')
def test_the_instructions_are_the_prompt_of_the_role_and_the_order_for_a_chat(tmp_path):
    repo, story, (scene,) = book(tmp_path, 'Кіт спав.')
    built_in, for_chat = literary_task(repo, scene.id)['instructions'].split('\n\nРОБОТА З ЧАТУ\n')
    assert built_in == default_prompt('literary', 'uk')
    assert ('get_scene_text' in for_chat, 'повний список' in for_chat, '{"notes":' in for_chat) == (True, True, True)


@pytest.mark.req('LITERARY-EDITOR')
def test_an_english_story_gets_english_instructions(tmp_path):
    repo, story, (scene,) = book(tmp_path, 'The cat slept.', language='en')
    task = literary_task(repo, scene.id)
    assert task['instructions'].split('\n\nWORKING FROM A CHAT\n')[0] == default_prompt('literary', 'en')
    assert task['material'] == 'SCENE TO REVIEW\n\n=== SCENE 1. Перша ===\nThe cat slept.'


@pytest.mark.req('LITERARY-EDITOR')
def test_a_long_scene_comes_in_parts_of_one_task(tmp_path):
    repo, story, (scene,) = book(tmp_path, 'Кіт спав. ' * 20)
    first = literary_task(repo, scene.id, 0, 100)
    rest = literary_task(repo, scene.id, first['next_offset'], 1000)
    whole = literary_task(repo, scene.id)
    assert first['material'] + rest['material'] == whole['material']
    assert (len(first['material']), rest['next_offset'], first['total_chars']) == (100, None, len(whole['material']))
    assert {(part['task_fingerprint'], part['content_sha256']) for part in (first, rest)} == {(whole['task_fingerprint'], whole['content_sha256'])}
    with pytest.raises(ValueError, match='Зсув поза матеріалом'):
        literary_task(repo, scene.id, 10_000)


@pytest.mark.req('LITERARY-EDITOR')
def test_the_answer_becomes_comments_of_a_copy_of_the_prose(tmp_path):
    repo, story, scenes = book(tmp_path, 'Дощ ішов.', 'Кіт спав.')
    result = send(repo, scenes[1], ('Зайве', (2, 'Кіт спав')))
    scene = repo.get_scene(scenes[1].id)
    assert result == {'state': 'completed', 'version_id': scene.heads['draft'], 'created_draft': True, 'revision': scene.revision,
                      'placed': 1, 'dropped': 0, 'repeats': 0, 'repeats_dropped': 0, 'unplaced': []}
    assert (comments(repo, scene), repo.read_text(scene.heads['draft'])) == ([('Кіт спав', ['Зайве'])], 'Кіт спав.')
    assert repo.get_version(scene.heads['draft']).literary_copy_of == scene.heads['prose']


@pytest.mark.req('LITERARY-EDITOR')
def test_notes_without_a_place_come_back_whole_and_the_task_stays_good(tmp_path):
    repo, story, (scene,) = book(tmp_path, 'Кіт спав.')
    task = literary_task(repo, scene.id)
    result = send(repo, scene, ('Немає', (1, 'Пес гавкав')), task=task)
    assert (result['placed'], result['version_id'], result['unplaced']) == (0, None, [
        {'title': 'Немає', 'comment': 'Чому?', 'quotes': [{'scene': 1, 'text': 'Пес гавкав'}], 'reason': 'not_found', 'scene': None}])
    assert send(repo, scene, ('Є', (1, 'Кіт спав')), task=task)['placed'] == 1


@pytest.mark.req('LITERARY-EDITOR')
def test_a_second_save_takes_a_new_task_and_replaces_the_first(tmp_path):
    repo, story, (scene,) = book(tmp_path, 'Кіт спав. Лампа горіла.')
    task = literary_task(repo, scene.id)
    send(repo, scene, ('А', (1, 'Кіт спав')), task=task)
    with pytest.raises(RevisionConflict, match='Завдання застаріло'):
        send(repo, scene, ('Б', (1, 'Лампа горіла')), task=task)
    assert comments(repo, scene) == [('Кіт спав', ['А'])]
    send(repo, scene, ('Б', (1, 'Лампа горіла')))
    assert comments(repo, scene) == [('Лампа горіла', ['Б'])]


@pytest.mark.req('LITERARY-EDITOR')
def test_a_quote_of_another_scene_stays_in_the_text_of_the_comment(tmp_path):
    repo, story, scenes = book(tmp_path, 'Дощ ішов.', 'Кіт спав.', 'Лампа горіла.')
    result = send(repo, scenes[1], ('А', (2, 'Кіт спав'), (1, 'Дощ ішов'), (3, 'Лампа горіла')), ('Б', (1, 'Дощ ішов')))
    (comment,) = repo.get_comment_set(scenes[1].id).comments
    assert ('Дощ ішов' in comment.instruction, 'Лампа горіла' in comment.instruction) == (True, True)
    assert (result['placed'], [(u['title'], u['reason']) for u in result['unplaced']]) == (1, [('Б', 'not_found')])
    assert [repo.get_comment_set(scenes[n].id) for n in (0, 2)] == [None, None]


@pytest.mark.req('LITERARY-EDITOR')
def test_repeats_are_written_with_the_notes(tmp_path):
    phrase = 'Вона мовчки поправила срібну обручку.'
    repo, story, scenes = book(tmp_path, phrase, phrase)
    result = send(repo, scenes[1])
    assert (result['placed'], result['repeats'], len(repo.get_comment_set(scenes[1].id).comments)) == (0, 1, 1)


@pytest.mark.req('LITERARY-EDITOR')
def test_a_dismissed_note_is_named_in_the_next_task(tmp_path):
    repo, story, (scene,) = book(tmp_path, 'Кіт спав.')
    send(repo, scene, ('Зайве', (1, 'Кіт спав')))
    save(repo, scene.id, drop=[repo.get_comment_set(scene.id).comments[0].id])
    assert literary_task(repo, scene.id)['material'].split('\n\n')[0] == (
        'ВІДХИЛЕНІ ЗАУВАГИ (автор лишив ці місця; не повторюй)\n- Зайве: «Кіт спав»')


def edit_text(repo, scene):
    draft(repo, scene.id, 'Кіт прокинувся.')


def add_comment(repo, scene):
    save(repo, scene.id, extra=[mine('Кіт спав.', 'Кіт')])


def delete_note(repo, scene):
    save(repo, scene.id, drop=[repo.get_comment_set(scene.id).comments[0].id])


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('change', [edit_text, add_comment, delete_note])
def test_a_task_is_stale_after_the_author_changed_the_scene(tmp_path, change):
    repo, story, (scene,) = book(tmp_path, 'Проза.')
    draft(repo, scene.id, 'Кіт спав.')
    send(repo, scene, ('Зайве', (1, 'спав')))
    task = literary_task(repo, scene.id)
    change(repo, scene)
    before = comments(repo, scene)
    with pytest.raises(RevisionConflict) as refused:
        send(repo, scene, ('А', (1, 'Кіт')), task=task)
    assert (str(refused.value), comments(repo, scene)) == (STALE_TASK, before)


def no_text(repo, story, scene):
    pass


def an_outline(repo, story, scene):
    outline(repo, draft(repo, scene.id, 'Конспект.').id)


def unreadable(repo, story, scene):
    prose(repo, scene.id, '&#128;Абзац.', 'markdown')


def waiting(repo, story, scene):
    prose(repo, scene.id, 'Проза.')
    ref = draft(repo, scene.id, 'Кіт спав.')
    scene = repo.get_scene(scene.id)
    target = {'scene_id': scene.id, 'head': 'prose', 'version_id': scene.heads['prose'], 'head_revision': scene.head_revisions['prose']}
    proposal(repo, story, scene, 'edit', {'copyedit_proposal': {'draft_id': ref.id}, 'target_cas': target})


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('prepare, reason', [(no_text, NO_TEXT), (an_outline, OUTLINE), (unreadable, UNREADABLE), (waiting, PENDING)])
def test_a_scene_that_cannot_be_reviewed_has_no_task(tmp_path, prepare, reason):
    repo, story, (scene,) = book(tmp_path, None)
    prepare(repo, story, scene)
    assert literary_task(repo, scene.id) == {'scene_id': scene.id, 'stage': 'literary', 'skipped': SKIPPED[reason], 'message': reason}
    with pytest.raises(RevisionConflict, match='Завдання застаріло'):
        literary_result(repo, scene.id, 'a' * 64, answer())


@pytest.mark.req('LITERARY-EDITOR')
def test_the_world_book_has_no_task(tmp_path):
    repo, story, (scene,) = book(tmp_path, 'Кіт спав.')
    series.set_story_series(repo, story.id, series.create_series(repo, 'Сага').id, None, None, repo.get_story(story.id).revision, bible=True)
    assert literary_task(repo, scene.id)['message'] == BIBLE


@pytest.mark.req('LITERARY-EDITOR')
def test_every_reason_has_a_code():
    assert SKIPPED == {NO_TEXT: 'no_text', OUTLINE: 'outline', PENDING: 'pending', UNREADABLE: 'unreadable', BIBLE: 'bible'}


@pytest.mark.req('LITERARY-EDITOR')
def test_the_prompt_of_the_author_is_used(tmp_path):
    from storygen.prompt_contracts import expected_contract
    repo, story, (scene,) = book(tmp_path, 'Кіт спав.')
    prompt = repo.save_version(story.id, None, 'prompt', 'Лише русизми.', [], prompt_contract=expected_contract('literary', role()))
    save_role_settings(repo, story.id, 'literary', role(prompt_version_id=prompt.id), repo.get_story(story.id).revision)
    assert literary_task(repo, scene.id)['instructions'].split('\n\nРОБОТА З ЧАТУ\n')[0] == 'Лише русизми.'


@pytest.mark.req('LITERARY-EDITOR')
def test_an_answer_outside_the_schema_lists_every_violation(tmp_path):
    repo, story, (scene,) = book(tmp_path, 'Кіт спав.')
    task = literary_task(repo, scene.id)
    raw = json.dumps({'notes': [{'title': 'А', 'quotes': [], 'comment': 'Б'}, {'title': 'А', 'quotes': [{'scene': 1, 'text': 'Кіт'}]}]})
    with pytest.raises(ChatStageRejected) as rejected:
        literary_result(repo, scene.id, task['task_fingerprint'], raw)
    assert (str(rejected.value), [line.split(':')[0] for line in rejected.value.details['violations']]) == (
        SCHEMA_MISMATCH, ['notes.0.quotes', 'notes.1.comment'])
    with pytest.raises(ChatStageRejected) as broken:
        literary_result(repo, scene.id, task['task_fingerprint'], 'не json')
    assert (len(broken.value.details['violations']), repo.get_comment_set(scene.id)) == (1, None)


@pytest.mark.req('LITERARY-EDITOR')
def test_the_answer_waits_for_a_memory_carry_like_other_chat_stages(tmp_path):
    from storygen.memory.carry import carry_refusal
    from tests.memory.test_memory_carry import failed_book
    repo, story, scenes = failed_book(tmp_path, 4)
    task = literary_task(repo, scenes[2].id)
    with pytest.raises(RevisionConflict) as refused:
        send(repo, scenes[2], task=task)
    assert str(refused.value) == carry_refusal(repo.context_view(story.id), scenes[2].id)


@pytest.mark.req('LITERARY-EDITOR')
def test_the_chat_waits_while_the_model_reviews_the_story(tmp_path):
    """A save beside the call of the model would make the write of its paid answer a conflict."""
    from tests.generation.test_literary_run import Gateway, answer as model_answer, start as start_run
    repo, story, scenes = book(tmp_path, 'Дощ ішов.', 'Кіт спав.')
    save_role_settings(repo, story.id, 'literary', role(), repo.get_story(story.id).revision)
    task = literary_task(repo, scenes[1].id)
    worker, run = start_run(repo, story, scenes[1], Gateway(model_answer()))
    for attempt in (lambda: literary_task(repo, scenes[1].id), lambda: send(repo, scenes[1], ('А', (2, 'Кіт спав')), task=task)):
        with pytest.raises(RevisionConflict) as refused:
            attempt()
        assert str(refused.value) == RUNNING
    worker.cancel(run.id)
    assert send(repo, scenes[1], ('А', (2, 'Кіт спав')))['placed'] == 1


@pytest.mark.req('LITERARY-EDITOR')
def test_the_book_of_another_run_does_not_wait(tmp_path):
    from tests.generation.test_literary_run import Gateway, answer as model_answer, start as start_run
    repo, story, (scene,) = book(tmp_path, 'Кіт спав.')
    other = repo.create_story(StoryCreate(title='Інша'))
    there = repo.create_scene(other.id, SceneCreate(title='Сцена', beats='Студія'))
    prose(repo, there.id, 'Лампа горіла.')
    save_role_settings(repo, other.id, 'literary', role(), repo.get_story(other.id).revision)
    start_run(repo, other, there, Gateway(model_answer()))
    assert send(repo, scene, ('А', (1, 'Кіт спав')))['placed'] == 1


@pytest.mark.req('LITERARY-EDITOR')
def test_a_note_the_author_dismissed_or_took_the_place_of_comes_back(tmp_path):
    repo, story, (scene,) = book(tmp_path, 'Проза.')
    draft(repo, scene.id, 'Кіт спав. Лампа горіла.')
    send(repo, scene, ('А', (1, 'Кіт спав')))
    save(repo, scene.id, drop=[repo.get_comment_set(scene.id).comments[0].id], extra=[mine('Кіт спав. Лампа горіла.', 'Лампа горіла')])
    result = send(repo, scene, ('Знову', (1, 'Кіт спав')), ('Зайнято', (1, 'Лампа горіла')))
    assert [(u['title'], u['reason']) for u in result['unplaced']] == [('Знову', 'dismissed'), ('Зайнято', 'occupied')]
