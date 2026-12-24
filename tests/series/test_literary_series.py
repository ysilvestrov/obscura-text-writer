"""LITERARY-EDITOR-S16: the literary editor reads the records of the earlier books of a series (neutral examples)."""
import json
import re

import pytest

from storygen.application.chat_literary import literary_result, literary_task
from storygen.application.chat_stages import STALE_TASK
from storygen.authoring.blueprints import save_role_settings
from storygen.domain import RevisionConflict, SceneCreate
from storygen.generation import literary_context
from storygen.generation.context import ContextOverflow, memory_projection
from storygen.generation.literary_context import build_book_context, build_literary_context
from storygen.generation.literary_plan import SERIES_CHANGED, literary_plan
from storygen.generation.literary_series import book_block, series_block
from storygen.generation.worker import RunCoordinator
from storygen.memory.future import future_section
from storygen.memory.journal import MemoryJournal, _add_event
from storygen.memory.series_calendar import read_calendar
from storygen.memory.series_start import start_data
from storygen.run_models import RunRequest
from storygen.storage import series as store
from tests.generation.test_audit_run import drive
from tests.generation.test_literary_context import Gateway
from tests.generation.test_literary_context import book as plain_book
from tests.generation.test_literary_context import role
from tests.generation.test_literary_run import NOTHING, Script
from tests.series.helpers import memory, prose
from tests.series.test_series_calendar import NOTE, line, prequel, projection, saga, without
from tests.series.test_series_memory import write_brief, write_scene_memory

RULES = ('Записи нижче правдиві на кінець попередніх книг. Сцени цієї книги могли змінити стан героїв (одяг, місце, речі, самопочуття, '
         'хто поруч) — це не суперечність. Зауважуй, коли {} суперечить події, факту чи строку з попередніх книг, і в коментарі '
         'назви книгу. Не вимагай згадувати ці події й не пиши зауваг про самі записи. Цитуй лише сцени. Решту зауваг пиши так само докладно, як без цих записів.')
FUTURE_RULE = 'Зауважуй, коли сцена суперечить цим записам; те, що ці події ще не сталися, — не суперечність. Цитуй лише сцени.'
HEAD = 'ПОПЕРЕДНІ КНИГИ СЕРІЇ\n' + RULES.format('сцена для перевірки')
BOOK_HEAD = 'ПОПЕРЕДНІ КНИГИ СЕРІЇ\n' + RULES.format('сцена')
TARGET = 'СЦЕНА ДЛЯ ПЕРЕВІРКИ'
LONG = 'Довга сцена. ' * 900


def claim(repo, story, text):
    data = start_data(repo, repo.get_story(story.id).series_start_version_id)
    [found] = [e.claim_id for e in data.journal.events if e.text == text]
    return found


def hide(repo, scene, *claims):
    """The author does not pass the records on from this scene."""
    with repo.db.connection() as db:
        db.execute("UPDATE scenes SET payload=json_set(payload,'$.memory_forwarding',json(?)) WHERE id=?",
                   (json.dumps({id: False for id in claims}), scene.id))
    repo.db.bump_generation()


def told(repo, scene, text):
    """The scene with a model brief, the prose and its memory, so the next scene has a memory to read."""
    write_brief(repo, repo.get_scene(scene.id))
    prose(repo, scene, 'В: подія. ' + text)
    write_scene_memory(repo, repo.get_scene(scene.id))


def three_scenes(tmp_path, *texts, **options):
    repo, _, books, scenes = saga(tmp_path, **{'third': ('день 1', 'день 11', 'день 21'), **options})
    for scene, text in zip(scenes, texts):
        prose(repo, scene, text)
    return repo, books, [repo.get_scene(s.id) for s in scenes]


def block_of(context):
    """The text between the earlier scenes and the scene under review."""
    text = context.user_text
    return text[text.index('ПОПЕРЕДНІ КНИГИ СЕРІЇ'):text.index('\n\n' + TARGET)]


# --- the parameters of the projection

@pytest.mark.req('LITERARY-EDITOR')
def test_the_projection_counts_its_records(tmp_path):
    repo, (_, _, c), scenes = three_scenes(tmp_path)
    found = projection(repo, scenes[0])
    assert (found.records, projection(repo, scenes[0], past=MemoryJournal(schema_version=3)).records) == (10, 0)


@pytest.mark.req('LITERARY-EDITOR')
def test_the_choices_of_a_later_scene_rule_only_the_records_of_the_series(tmp_path):
    repo, (_, _, c), scenes = three_scenes(tmp_path)
    write_brief(repo, repo.get_scene(scenes[0].id))
    text = prose(repo, scenes[0], 'В: своя подія.')
    own = _add_event('facts', 'В: своя подія', text.id, 'В: своя подія.', 0)
    memory(repo, scenes[0], start_data(repo, c.series_start_version_id).journal, [own])
    hide(repo, scenes[1], claim(repo, c, 'Б: подія 2'), own.claim_id)
    kept, late = projection(repo, scenes[1]).text, projection(repo, scenes[1], choices=repo.get_scene(scenes[2].id)).text
    assert ('Б: подія 2' in kept, 'Б: подія 2' in late) == (True, False)
    assert (own.text in kept, own.text in late) == (True, True)


@pytest.mark.req('LITERARY-EDITOR')
def test_the_calendar_of_the_whole_book(tmp_path):
    repo, (_, _, c), scenes = three_scenes(tmp_path)
    view = repo.context_view(c.id)
    calendar = read_calendar(view, view.story, view.list_scenes(c.id), scenes[0])
    assert calendar.block('uk', whole_book=True) == ('КАЛЕНДАР СЕРІЇ — ВІДНОСНО ПОЧАТКУ ЦІЄЇ КНИГИ\n'
        '- Книга 1: почалася ~2 р. 4 міс. тому, закінчилася ~1 р. 10 міс. тому\n- Книга 2: почалася ~4 міс. тому, закінчилася ~2 міс. тому\n' + NOTE)
    assert calendar.block('en', whole_book=True).startswith('SERIES CALENDAR — RELATIVE TO THE START OF THIS BOOK\n- Book 1: began ~2 yr 4 mo ago')


@pytest.mark.req('LITERARY-EDITOR')
def test_the_future_is_counted_from_the_named_scene(tmp_path):
    repo, _, _, story, scene = prequel(tmp_path)
    later = repo.create_scene(story.id, SceneCreate(title='Сцена 2', beats='Початок: Рік 2, День 1', character_ids=['A']))
    view = repo.context_view(story.id)
    assert '[кн. 1, через ~3 р.] А: подія 1' in future_section(view, view.story, later, 'uk', 10_000)
    assert '[кн. 1, через ~5 р.] А: подія 1' in future_section(view, view.story, later, 'uk', 10_000, scene)


# --- a review of one scene

@pytest.mark.req('LITERARY-EDITOR')
def test_the_first_scene_reads_the_earlier_books(tmp_path):
    repo, (_, _, c), scenes = three_scenes(tmp_path, 'Текст один.')
    context = build_literary_context(repo, scenes[0].id, role())
    found = projection(repo, scenes[0])
    assert context.user_text == (f'{HEAD}\n\n{found.calendar}\n\n{found.text}\n\n{TARGET}\n\n=== СЦЕНА 1. Сцена 1 ===\n'
                                 'Час за планом: від день 1\nТекст один.')
    assert '— [кн. 1, ~2 р. 4 міс. тому] А: подія 1' in context.user_text
    assert context.input_refs == [scenes[0].heads['prose'], c.series_start_version_id]
    assert context.fragments['literary_series'] == 'block'


@pytest.mark.req('LITERARY-EDITOR')
def test_the_block_in_english(tmp_path):
    repo, _, scenes = three_scenes(tmp_path, 'Text.', language='en')
    text = build_literary_context(repo, scenes[0].id, role()).user_text
    assert text.startswith('EARLIER BOOKS OF THE SERIES\nThe records below are true at the end of the earlier books. The scenes of this '
                           'book may have changed the state of the heroes (clothing, place, things, health, who is near), which is no '
                           'contradiction. Note when the scene to review contradicts an event, a fact or a time from the earlier books, and '
                           'name the book in the comment. Do not ask for these events to be mentioned and write no notes about the records '
                           'themselves. Quote only the scenes. Write the other notes in as much detail as without these records.\n\nSERIES CALENDAR — RELATIVE TO THIS SCENE\n')


@pytest.mark.req('LITERARY-EDITOR')
def test_the_block_stands_after_the_beginning_two_scenes_share(tmp_path):
    repo, _, scenes = three_scenes(tmp_path, 'Один.', 'Два.', 'Три.')
    second, third = (build_literary_context(repo, s.id, role()) for s in scenes[1:])
    shared = 'ПОПЕРЕДНІ СЦЕНИ\n\n=== СЦЕНА 1. Сцена 1 ===\nЧас за планом: від день 1\nОдин.\n\n'
    assert second.user_text.startswith(shared + HEAD) and third.user_text.startswith(shared + '=== СЦЕНА 2.')
    assert line(block_of(second), 'Б: подія 2') == '— [кн. 2, ~2 міс. тому] Б: подія 2'
    assert line(block_of(third), 'Книга 1: ') == '- Книга 1: почалася ~2 р. 5 міс. тому, закінчилася ~1 р. 11 міс. тому'


@pytest.mark.req('LITERARY-EDITOR')
def test_the_block_does_not_need_the_memory_of_the_scenes(tmp_path):
    repo, _, scenes = three_scenes(tmp_path, 'Один.', 'Два.')
    view = repo.context_view(scenes[0].story_id)
    with pytest.raises(ValueError):  # scene 1 has no memory
        memory_projection(view, view.story, scenes[1], view.list_scenes(view.story.id), 'uk')
    assert build_literary_context(repo, scenes[1].id, role()).fragments['literary_series'] == 'block'


@pytest.mark.req('LITERARY-EDITOR')
def test_a_book_without_a_snapshot_has_no_block(tmp_path):
    repo, story, scenes = plain_book(tmp_path, 'Один.', 'Два.')
    view = repo.context_view(story.id)
    assert (series_block(view, view.story, scenes[1], limit=1000), book_block(view, view.story, scenes, limit=1000)) == (None, None)
    for context in (build_literary_context(repo, scenes[1].id, role()), build_book_context(repo, story.id, role())):
        assert 'literary_series' not in context.fragments


@pytest.mark.req('LITERARY-EDITOR')
def test_a_snapshot_whose_records_are_all_hidden_has_no_block(tmp_path):
    repo, (_, _, c), scenes = three_scenes(tmp_path, 'Один.', 'Два.')
    data = start_data(repo, c.series_start_version_id)
    hide(repo, scenes[0], *{e.claim_id for e in data.journal.events})
    context = build_literary_context(repo, scenes[1].id, role())
    assert 'ПОПЕРЕДНІ КНИГИ' not in context.user_text and 'literary_series' not in context.fragments


@pytest.mark.req('LITERARY-EDITOR')
def test_a_snapshot_without_a_calendar_gives_records_without_a_time(tmp_path):
    repo, (_, _, c), scenes = three_scenes(tmp_path, 'Один.')
    without(repo, c, 'times', 'calendar')
    block = block_of(build_literary_context(repo, scenes[0].id, role()))
    assert 'КАЛЕНДАР' not in block and line(block, 'А: подія 1') == '— А: подія 1'


@pytest.mark.req('LITERARY-EDITOR')
def test_a_short_prose_flashback_has_no_block(tmp_path):
    repo, _, scenes = three_scenes(tmp_path, 'Один.', 'Два.', third=('день 1', 'день -5 (спогад)'))
    assert 'literary_series' not in build_literary_context(repo, scenes[1].id, role()).fragments


@pytest.mark.req('LITERARY-EDITOR')
def test_a_prequel_reads_its_future_without_the_rules_of_the_past(tmp_path):
    repo, _, _, story, scene = prequel(tmp_path)
    prose(repo, scene, 'Текст.')
    text = build_literary_context(repo, scene.id, role()).user_text
    assert text.startswith('МАЙБУТНЄ, ЯКОМУ НЕ МОЖНА СУПЕРЕЧИТИ — ПОДІЇ ПІЗНІШИХ КНИГ СЕРІЇ, ЩЕ НЕ ЗДІЙСНЕНІ В ЦІЙ КНИЗІ\n'
                           + FUTURE_RULE + '\n- Герой A: [кн. 1, через ~5 р.] А: ')
    assert 'ПОПЕРЕДНІ КНИГИ' not in text


# --- a request over the limits

@pytest.mark.req('LITERARY-EDITOR')
def test_the_memory_of_dropped_scenes_has_the_records_of_the_series_once(tmp_path):
    repo, (_, _, c), scenes = three_scenes(tmp_path)
    told(repo, scenes[0], LONG)
    prose(repo, scenes[1], 'Два.')
    context = build_literary_context(repo, scenes[1].id, role(max_input_chars=9_000))
    assert context.user_text.startswith('Пропущено попередніх сцен: 1. Пам’ять про них:\nКАЛЕНДАР СЕРІЇ')
    assert context.user_text.count('А: подія 1') == 1 and 'ПОПЕРЕДНІ КНИГИ' not in context.user_text
    assert (context.fragments['literary_series'], context.fragments['literary_dropped']) == ('memory', '1')


@pytest.mark.req('LITERARY-EDITOR')
def test_a_record_hidden_after_the_first_kept_scene_does_not_come_back_with_the_memory(tmp_path):
    repo, (_, _, c), scenes = three_scenes(tmp_path)
    told(repo, scenes[0], LONG)
    prose(repo, scenes[1], 'Два.')
    prose(repo, scenes[2], 'Три.')
    write_brief(repo, repo.get_scene(scenes[1].id))
    hide(repo, scenes[1], claim(repo, c, 'А: подія 1'))
    context = build_literary_context(repo, scenes[2].id, role(max_input_chars=9_000))
    assert (context.fragments['literary_series'], context.fragments['literary_dropped']) == ('memory', '1')
    assert 'А: подія 1' not in context.user_text and 'А: подія 2' in context.user_text


@pytest.mark.req('LITERARY-EDITOR')
def test_without_a_memory_of_the_dropped_scenes_the_block_stays(tmp_path):
    repo, (_, _, c), scenes = three_scenes(tmp_path, LONG, 'Два.')
    context = build_literary_context(repo, scenes[1].id, role(max_input_chars=9_000))
    assert context.user_text.startswith('Пропущено попередніх сцен: 1.\n\n' + HEAD)
    assert (context.fragments['literary_series'], context.fragments['literary_dropped']) == ('block', '1')
    assert context.input_refs == [scenes[1].heads['prose'], c.series_start_version_id]


@pytest.mark.req('LITERARY-EDITOR')
def test_the_block_is_left_out_last_and_the_request_says_so(tmp_path):
    repo, _, scenes = three_scenes(tmp_path, 'Один.')
    full = build_literary_context(repo, scenes[0].id, role())
    size = len(full.system_text) + len(full.user_text)
    short = build_literary_context(repo, scenes[0].id, role(max_input_chars=size - 1))
    assert short.user_text == f'{TARGET}\n\n=== СЦЕНА 1. Сцена 1 ===\nЧас за планом: від день 1\nОдин.'
    assert (short.fragments['literary_series'], short.input_refs) == ('left_out', [scenes[0].heads['prose']])
    with pytest.raises(ContextOverflow):
        build_literary_context(repo, scenes[0].id, role(max_input_chars=1_000))


# --- the whole book

@pytest.mark.req('LITERARY-EDITOR')
def test_the_whole_book_reads_the_earlier_books_first(tmp_path):
    repo, (_, _, c), scenes = three_scenes(tmp_path, 'Один.', 'Два.', 'Три.')
    for known in (False, True):
        context = build_book_context(repo, c.id, role(), known=known)
        assert context.user_text.startswith(BOOK_HEAD + '\n\nКАЛЕНДАР СЕРІЇ — ВІДНОСНО ПОЧАТКУ ЦІЄЇ КНИГИ\n- Книга 1: почалася ~2 р. 4 міс. тому')
        assert line(context.user_text, 'Б: подія 2') == '— [кн. 2, ~2 міс. тому] Б: подія 2'
        assert context.input_refs == [*(s.heads['prose'] for s in scenes), c.series_start_version_id]
        assert context.fragments['literary_series'] == 'block'


@pytest.mark.req('LITERARY-EDITOR')
def test_the_whole_book_has_the_heroes_of_every_scene_and_no_hidden_record(tmp_path):
    repo, (_, _, c), scenes = three_scenes(tmp_path, 'Один.', 'Два.', 'Три.', cast=('A',))
    current = repo.get_scene(scenes[1].id)
    with repo.db.connection() as db:
        db.execute("UPDATE scenes SET payload=json_set(payload,'$.character_ids',json('[\"B\"]')) WHERE id=?", (current.id,))
    repo.db.bump_generation()
    hide(repo, scenes[1], claim(repo, c, 'А: подія 1'))
    text = build_book_context(repo, c.id, role()).user_text
    assert 'А: стан' in text and 'Б: стан' in text
    assert 'А: подія 1' not in text and 'А: подія 2' in text


@pytest.mark.req('LITERARY-EDITOR')
def test_a_flashback_at_the_end_does_not_take_the_block_from_the_book(tmp_path):
    repo, (_, _, c), scenes = three_scenes(tmp_path, 'Один.', 'Два.', third=('день 1', 'день -5 (спогад)'))
    context = build_book_context(repo, c.id, role())
    assert context.fragments['literary_series'] == 'block'
    assert line(context.user_text, 'А: подія 1') == '— [кн. 1, ~2 р. 4 міс. тому] А: подія 1'


@pytest.mark.req('LITERARY-EDITOR')
def test_a_book_that_fits_only_without_the_block_is_read_without_it(tmp_path):
    repo, (_, _, c), scenes = three_scenes(tmp_path, 'Один.', 'Два.', third=('день 1', 'день 11'))
    full = build_book_context(repo, c.id, role())
    size = len(full.system_text) + len(full.user_text)
    short = build_book_context(repo, c.id, role(max_input_chars=size - 1))
    assert short.user_text.startswith('КНИГА ДЛЯ ПЕРЕВІРКИ\n\n=== СЦЕНА 1.')
    assert (short.fragments['literary_series'], short.input_refs) == ('left_out', [s.heads['prose'] for s in scenes])
    with pytest.raises(ContextOverflow):
        build_book_context(repo, c.id, role(max_input_chars=1_000))


# --- a chat

CHAT_LINE = '- На початку матеріалу — записи попередніх книг серії; самі книги читати не треба.'


@pytest.mark.req('LITERARY-EDITOR')
def test_the_task_of_a_chat_begins_with_the_block(tmp_path):
    repo, _, scenes = three_scenes(tmp_path, 'Один.', 'Два.')
    task = literary_task(repo, scenes[1].id)
    block = block_of(build_literary_context(repo, scenes[1].id, role()))
    assert task['material'] == f'{block}\n\n{TARGET}\n\n=== СЦЕНА 2. Сцена 2 ===\nЧас за планом: від день 11\nДва.'
    assert task['instructions'].endswith('\n' + CHAT_LINE)
    first = literary_task(repo, scenes[1].id, 0, 1000)
    rest = literary_task(repo, scenes[1].id, first['next_offset'], 100_000)
    assert (first['material'] + rest['material'], rest['next_offset']) == (task['material'], None)


@pytest.mark.req('LITERARY-EDITOR')
def test_the_task_of_a_book_without_a_snapshot_has_no_line_about_the_series(tmp_path):
    repo, _, scenes = plain_book(tmp_path, 'Один.')
    task = literary_task(repo, scenes[0].id)
    assert task['material'].startswith(TARGET) and CHAT_LINE not in task['instructions']


@pytest.mark.req('LITERARY-EDITOR')
def test_a_changed_snapshot_makes_the_task_of_a_chat_stale(tmp_path):
    repo, (_, _, c), scenes = three_scenes(tmp_path, 'Один.')
    task = literary_task(repo, scenes[0].id)
    without(repo, c, 'times', 'calendar')
    with pytest.raises(RevisionConflict, match=re.escape(STALE_TASK)):
        literary_result(repo, scenes[0].id, task['task_fingerprint'], NOTHING)


# --- the preview, the queue and the summary

def queued(tmp_path, *texts, settings=None, **request):
    """(repo, book, scenes, worker, run, gateway): a run agreed to in its preview and not started."""
    repo, (_, _, c), scenes = three_scenes(tmp_path, *texts)
    save_role_settings(repo, c.id, 'literary', settings or role(), repo.get_story(c.id).revision)
    plan = literary_plan(repo, c.id, request.get('scene_id') and scenes[0].id, scope=request.get('literary_scope', 'all'),
                         reading=request.get('literary_reading'))
    body = {**request, **({'scene_id': scenes[0].id} if 'scene_id' in request else {})}
    gateway = Script(*[Gateway(NOTHING) for _ in range(4)])
    worker = RunCoordinator(repo, gateway_factory=lambda _: gateway)
    run = worker.enqueue(RunRequest(story_id=c.id, mode='literary', literary_plan_fingerprint=plan['plan_fingerprint'], **body), 'one')
    return repo, c, scenes, worker, run, gateway


@pytest.mark.req('LITERARY-EDITOR')
def test_the_preview_says_what_is_read_of_the_earlier_books(tmp_path):
    repo, (_, _, c), scenes = three_scenes(tmp_path, 'Один.', 'Два.', 'Три.')
    save_role_settings(repo, c.id, 'literary', role(), repo.get_story(c.id).revision)
    by_scenes, whole, repeats = (literary_plan(repo, c.id, **options) for options in (
        {'reading': 'scenes', 'overview': True}, {'reading': 'book'}, {'scope': 'repeats'}))
    assert ([row['series'] for row in by_scenes['scenes']], by_scenes['overview']['series'], by_scenes['series']) == (['block'] * 3, 'block', None)
    assert ([row['series'] for row in whole['scenes']], whole['series']) == ([None] * 3, 'block')
    assert ([row['series'] for row in repeats['scenes']], repeats['series']) == ([None] * 3, None)


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize(('request_body', 'steps'), [({'scene_id': 'first'}, 1), ({'literary_reading': 'book'}, 1), ({'literary_reading': 'scenes'}, 2)],
                         ids=['scene', 'book', 'scenes'])
def test_the_summary_says_what_was_read_of_the_earlier_books(tmp_path, request_body, steps):
    repo, _, _, worker, run, gateway = queued(tmp_path, 'Один.', 'Два.', **request_body)
    done = drive(worker, run.id)
    assert (done.state, [row['series'] for row in done.checkpoint['results']]) == ('completed', ['block'] * steps)


@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('request_body', [{'scene_id': 'first'}, {'literary_reading': 'book'}], ids=['scene', 'book'])
def test_a_snapshot_changed_in_the_queue_waits_for_a_new_consent(tmp_path, request_body):
    repo, c, _, worker, run, gateway = queued(tmp_path, 'Один.', **request_body)
    without(repo, c, 'times', 'calendar')
    stopped = drive(worker, run.id)
    assert (stopped.state, stopped.error, gateway.contexts) == ('failed', SERIES_CHANGED, [])
    worker.resume(run.id)
    assert (drive(worker, run.id).state, len(gateway.contexts)) == ('completed', 1)


@pytest.mark.req('LITERARY-EDITOR')
def test_a_run_queued_before_the_snapshot_was_pinned_goes_on(tmp_path):
    repo, c, _, worker, run, gateway = queued(tmp_path, 'Один.', scene_id='first')
    with repo.db.connection() as db:
        db.execute("UPDATE runs SET payload=json_remove(payload,'$.checkpoint.series_start') WHERE id=?", (run.id,))
    without(repo, c, 'times', 'calendar')
    assert (drive(worker, run.id).state, len(gateway.contexts)) == ('completed', 1)


@pytest.mark.req('LITERARY-EDITOR')
def test_repeats_do_not_depend_on_the_snapshot(tmp_path):
    repo, c, _, worker, run, gateway = queued(tmp_path, 'Один.', scene_id='first', literary_scope='repeats')
    without(repo, c, 'times', 'calendar')
    done = drive(worker, run.id)
    assert (done.state, done.checkpoint['results'][0]['series'], gateway.contexts) == ('completed', None, [])


def leave(repo, story):
    store.set_story_series(repo, story.id, None, None, None, repo.get_story(story.id).revision)


@pytest.mark.req('LITERARY-EDITOR')
def test_a_book_that_left_the_series_in_the_queue_waits_for_a_new_consent(tmp_path):
    repo, c, _, worker, run, gateway = queued(tmp_path, 'Один.', scene_id='first')
    leave(repo, c)
    stopped = drive(worker, run.id)
    assert (stopped.state, stopped.error, gateway.contexts) == ('failed', SERIES_CHANGED, [])
    worker.resume(run.id)
    done = drive(worker, run.id)
    assert (done.state, [row['series'] for row in done.checkpoint['results']]) == ('completed', [None])


@pytest.mark.req('LITERARY-EDITOR')
def test_a_changed_snapshot_changes_the_fingerprint_of_the_preview(tmp_path):
    repo, (_, _, c), scenes = three_scenes(tmp_path, 'Один.')
    save_role_settings(repo, c.id, 'literary', role(), repo.get_story(c.id).revision)
    before = literary_plan(repo, c.id, scenes[0].id)['plan_fingerprint']
    assert literary_plan(repo, c.id, scenes[0].id)['plan_fingerprint'] == before
    without(repo, c, 'times', 'calendar')
    assert literary_plan(repo, c.id, scenes[0].id)['plan_fingerprint'] != before


@pytest.mark.req('LITERARY-EDITOR')
def test_a_snapshot_with_no_room_in_the_request_still_belongs_to_the_consent(tmp_path):
    repo, (_, _, c), scenes = three_scenes(tmp_path, 'Один.')
    full = build_literary_context(repo, scenes[0].id, role())
    tight = role(max_input_chars=len(full.system_text) + 200)
    save_role_settings(repo, c.id, 'literary', tight, repo.get_story(c.id).revision)
    before, request = literary_plan(repo, c.id, scenes[0].id), build_literary_context(repo, scenes[0].id, tight).fingerprint
    without(repo, c, 'times', 'calendar')
    after = literary_plan(repo, c.id, scenes[0].id)
    assert (before['scenes'][0]['series'], after['scenes'][0]['series']) == ('left_out', 'left_out')
    assert build_literary_context(repo, scenes[0].id, tight).fingerprint == request
    assert before['plan_fingerprint'] != after['plan_fingerprint']


# --- the memory of the dropped scenes that cannot take the place of the block

@pytest.mark.req('LITERARY-EDITOR')
@pytest.mark.parametrize('with_snapshot', [False, True], ids=['no records of the series', 'too long'])
def test_a_memory_that_cannot_stand_for_the_block_gives_way_to_it(tmp_path, monkeypatch, with_snapshot):
    repo, (_, _, c), scenes = three_scenes(tmp_path, LONG, 'Два.')
    memory_of = {False: ('Своя пам’ять.', [scenes[0].heads['prose']]), True: ('Пам’ять. ' * 2000, [c.series_start_version_id])}[with_snapshot]
    monkeypatch.setattr(literary_context, '_memory', lambda *_: memory_of)
    context = build_literary_context(repo, scenes[1].id, role(max_input_chars=9_000))
    assert context.user_text.startswith('Пропущено попередніх сцен: 1.\n\n' + HEAD)
    assert (context.fragments['literary_series'], context.input_refs) == ('block', [scenes[1].heads['prose'], c.series_start_version_id])


# --- the whole book: a flashback at the start, a prequel

@pytest.mark.req('LITERARY-EDITOR')
def test_a_flashback_at_the_start_does_not_move_the_start_of_the_book(tmp_path):
    repo, (_, _, c), _ = three_scenes(tmp_path, 'Один.', 'Два.', third=('день -5 (спогад)', 'день 1'))
    context = build_book_context(repo, c.id, role())
    assert context.fragments['literary_series'] == 'block'
    assert line(context.user_text, 'А: подія 1') == '— [кн. 1, ~2 р. 4 міс. тому] А: подія 1'


@pytest.mark.req('LITERARY-EDITOR')
def test_the_whole_prequel_counts_the_future_from_its_start(tmp_path):
    repo, _, _, story, scene = prequel(tmp_path)
    later = repo.create_scene(story.id, SceneCreate(title='Сцена 2', beats='Початок: Рік 2, День 1', character_ids=['A']))
    prose(repo, scene, 'Один.')
    prose(repo, later, 'Два.')
    text = build_book_context(repo, story.id, role()).user_text
    assert FUTURE_RULE in text and '[кн. 1, через ~5 р.] А: подія 1' in text
