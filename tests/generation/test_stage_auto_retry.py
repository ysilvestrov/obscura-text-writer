"""Spec 2026-12-20-stage-auto-retry §2, §7: one automatic retry per scene (or 'prepare') in the main run loop."""
import json
import threading

import pytest

from storygen.authoring.blueprints import save_role_settings
from storygen.authoring.imports import SourceFile, import_sources
from storygen.domain import SceneCreate, StoryCreate
from storygen.generation import worker as worker_module
from storygen.generation.context import ContextOverflow
from storygen.generation.worker import RunCoordinator, retry_failed_text
from storygen.providers.models import ProviderSettings, RoleSettings
from storygen.providers.streaming import GenerationEvent
from storygen.run_models import RunRequest
from storygen.storage.repository import Repository
from tests.memory.wire_helpers import memory_answer

INVALID = 'не json'
CUT = 'Немає повної відповіді з finish_reason=stop. Автоматичного повтору немає.'
CUT_AFTER_RETRY = 'Немає повної відповіді з finish_reason=stop. Повтор після паузи теж не вдався.'
BUDGET = 'Ліміт бюджету запуску вичерпано'


def ok(context):
    raw = {
        'brief': json.dumps({'objective': 'Сцена', 'beats': ['Подія']}),
        'draft': 'Олена відчинив двері номер один і довго дивилася в темний коридор.',
        'edit': json.dumps({'edits': [dict(fragment_id='f000001', original='відчинив', replacement='відчинила', category='grammar')]}),
        'memory': memory_answer(context, facts_add=[{'text': 'Подія.', 'evidence_ids': ['f000001']}]) if context.stage == 'memory' else None,
    }[context.stage]
    yield GenerationEvent(type='delta', text=raw)
    yield GenerationEvent(type='terminal', finish_reason='stop')


def invalid(context):
    yield GenerationEvent(type='delta', text=INVALID)
    yield GenerationEvent(type='terminal', finish_reason='stop')


def cut(context):
    yield GenerationEvent(type='error', message=CUT)


def refused(category, finish_reason=None, message='Відмова провайдера'):
    def answer(context):
        yield GenerationEvent(type='error', finish_reason=finish_reason, message=message, failure={'category': category, 'message': message})
    return answer


def flagged_refusal(context):
    """A refusal the OpenAI-compatible gateway marks only by its flag: no failure category, no content_filter."""
    yield GenerationEvent(type='error', finish_reason='stop', refusal=True, message='Відповідь відхилено моделлю')


def content_filter(context):
    yield GenerationEvent(type='error', finish_reason='content_filter', message='Відповідь відхилено фільтром')


def cancelled(context):
    yield GenerationEvent(type='cancelled', message='Запит перервано')


class Script:
    """Answers the calls in order; records the stage and scene of every call."""
    def __init__(self, answers):
        self.answers = list(answers)
        self.calls = []

    def stream(self, context, _cancel):
        self.calls.append((context.stage, context.scene_id))
        yield from self.answers.pop(0)(context)


def book(tmp_path, scenes=1, edit_review='auto'):
    repo = Repository(tmp_path)
    story = repo.create_story(StoryCreate(title='Повтор'))
    made = [repo.create_scene(story.id, SceneCreate(title=f'Сцена {i}', beats=f'Подія {i}')) for i in range(scenes)]
    for role in ('planner', 'writer', 'editor', 'memory'):
        settings = RoleSettings(provider=ProviderSettings(model=role), edit_mode='patches', edit_review=edit_review,
                                memory_mode='evidence_delta', context_tokens=32768)
        save_role_settings(repo, story.id, role, settings, repo.get_story(story.id).revision)
    return repo, story, [s.id for s in made]


def started(repo, request, answers, wait=0.0):
    """A run started as `_loop` starts it: running and active, so pause and cancel behave as in the app."""
    script = Script(answers)
    coordinator = RunCoordinator(repo, gateway_factory=lambda _: script, retry_wait_s=wait)
    run = coordinator.enqueue(request, 'auto-retry')
    run.state = 'running'
    repo.save_run(run)
    coordinator.active_id = run.id
    return coordinator, run.id, script


def events(coordinator, id, type):
    return [e.data for e in coordinator.list_events(id) if e.type == type]


def brief_request(story, scene):
    return RunRequest(story_id=story.id, scene_id=scene, mode='stage', stage='brief')


def test_invalid_answer_is_retried_once_and_the_run_completes(tmp_path):
    repo, story, [scene] = book(tmp_path)
    coordinator, id, script = started(repo, brief_request(story, scene), [invalid, ok])
    coordinator._execute(id)
    run = coordinator.get_run(id)
    attempts = repo.list_attempts(story.id, id)
    assert (run.state, run.error, run.auto_retried) == ('completed', None, [scene])
    assert [a.state for a in attempts] == ['failed', 'completed']
    assert events(coordinator, id, 'auto_retry_wait') == [{'scene_id': scene, 'stage': 'brief', 'attempt_id': attempts[0].id, 'wait_s': 0.0}]
    assert events(coordinator, id, 'auto_retry') == [{'scene_id': scene, 'stage': 'brief'}]


def test_the_failed_attempt_and_its_retry_count_as_two_calls(tmp_path):
    from storygen.generation.run_progress import run_progress
    repo, story, [scene] = book(tmp_path)
    coordinator, id, script = started(repo, brief_request(story, scene), [invalid, ok])
    coordinator._execute(id)
    assert run_progress(repo, coordinator.get_run(id))['calls']['done'] == 2


def test_a_flagged_refusal_is_recorded_as_a_refusal(tmp_path):
    repo, story, [scene] = book(tmp_path)
    coordinator, id, script = started(repo, brief_request(story, scene), [flagged_refusal])
    coordinator._execute(id)
    [attempt] = repo.list_attempts(story.id, id)
    assert attempt.context['generation_failure'] == {'category': 'refusal_unknown', 'message': 'Відповідь відхилено моделлю'}


def test_a_failed_retry_stops_the_run_with_the_retry_text(tmp_path):
    repo, story, [scene] = book(tmp_path)
    coordinator, id, script = started(repo, brief_request(story, scene), [cut, cut])
    coordinator._execute(id)
    run = coordinator.get_run(id)
    assert (run.state, run.error, run.auto_retried) == ('failed', CUT_AFTER_RETRY, [scene])
    assert [a.error for a in repo.list_attempts(story.id, id)] == [CUT, CUT]
    assert len(events(coordinator, id, 'auto_retry')) == 1


def test_every_scene_has_its_own_retry(tmp_path):
    repo, story, scenes = book(tmp_path, 2)
    request = RunRequest(story_id=story.id, scene_id=scenes[0], mode='remaining')
    coordinator, id, script = started(repo, request, [invalid, ok, ok, ok, ok, invalid, ok, ok, ok, ok])
    coordinator._execute(id)
    run = coordinator.get_run(id)
    assert (run.state, run.auto_retried) == ('completed', scenes)
    assert events(coordinator, id, 'auto_retry') == [{'scene_id': scenes[0], 'stage': 'brief'}, {'scene_id': scenes[1], 'stage': 'brief'}]
    assert len(script.calls) == 10


def test_a_scene_that_spent_its_retry_stops_on_a_later_stage_with_the_text_as_before(tmp_path):
    repo, story, [scene] = book(tmp_path)
    request = RunRequest(story_id=story.id, scene_id=scene, mode='scene')
    coordinator, id, script = started(repo, request, [invalid, ok, cut])
    coordinator._execute(id)
    run = coordinator.get_run(id)
    assert (run.state, run.error, run.auto_retried) == ('failed', CUT, [scene])
    assert script.calls == [('brief', scene), ('brief', scene), ('draft', scene)]
    assert len(events(coordinator, id, 'auto_retry')) == 1


@pytest.mark.parametrize('answer, error', [
    (refused('budget', message=BUDGET), BUDGET),
    (refused('model_policy', message='Модель заблоковано політикою'), 'Модель заблоковано політикою'),
    (refused('configuration', message='Ліміт моделі перевищено'), 'Ліміт моделі перевищено'),
    (refused('refusal_content', message='Відповідь відхилено моделлю'), 'Відповідь відхилено моделлю'),
    (content_filter, 'Відповідь відхилено фільтром'),
    (flagged_refusal, 'Відповідь відхилено моделлю'),
])
def test_a_refusal_is_not_retried(tmp_path, answer, error):
    repo, story, [scene] = book(tmp_path)
    coordinator, id, script = started(repo, brief_request(story, scene), [answer, ok])
    coordinator._execute(id)
    run = coordinator.get_run(id)
    assert (run.state, run.error, run.auto_retried) == ('failed', error, [])
    assert len(script.calls) == 1
    assert events(coordinator, id, 'auto_retry_wait') == []


@pytest.mark.parametrize('state', ['cancelled', 'needs_review', 'alternative'])
def test_a_stop_that_is_not_a_failure_is_not_retried(tmp_path, monkeypatch, state):
    real = worker_module.execute_stage
    def stopped(*args, **kwargs):
        attempt = real(*args, **kwargs)
        attempt.state = state
        return attempt
    monkeypatch.setattr(worker_module, 'execute_stage', stopped)
    repo, story, [scene] = book(tmp_path)
    coordinator, id, script = started(repo, brief_request(story, scene), [cut, ok])
    coordinator._execute(id)
    run = coordinator.get_run(id)
    assert (run.state, run.auto_retried) == (state, [])
    assert len(script.calls) == 1


def test_a_gateway_cancel_is_not_retried(tmp_path):
    repo, story, [scene] = book(tmp_path)
    coordinator, id, script = started(repo, brief_request(story, scene), [cancelled, ok])
    coordinator._execute(id)
    run = coordinator.get_run(id)
    assert (run.state, run.auto_retried) == ('cancelled', [])
    assert len(script.calls) == 1


def test_prepare_retries_under_its_own_key(tmp_path):
    repo, story, _ = book(tmp_path)
    import_sources(repo, story.id, [SourceFile(name='plan.md', raw='Іва чекає на пристані.'.encode(), kind='source_plan')])
    request = RunRequest(story_id=story.id, mode='prepare')
    coordinator, id, script = started(repo, request, [cut, cut])
    coordinator._execute(id)
    run = coordinator.get_run(id)
    assert (run.state, run.error, run.auto_retried) == ('failed', CUT_AFTER_RETRY, ['prepare'])
    assert script.calls == [('prepare', None), ('prepare', None)]
    assert events(coordinator, id, 'auto_retry') == [{'scene_id': None, 'stage': 'prepare'}]


def acting_on(coordinator, act):
    """Calls `act(id)` as the retry wait begins, before its first check, as the author's click would from the app."""
    original = coordinator._retry_wait
    def retry_wait(id):
        act(id)
        return original(id)
    coordinator._retry_wait = retry_wait


def test_cancel_during_the_wait_stops_without_a_second_call(tmp_path):
    repo, story, [scene] = book(tmp_path)
    coordinator, id, script = started(repo, brief_request(story, scene), [cut, ok], wait=30.0)
    acting_on(coordinator, coordinator.cancel)
    coordinator._execute(id)
    run = coordinator.get_run(id)
    assert (run.state, run.auto_retried) == ('cancelled', [])
    assert len(script.calls) == 1
    assert events(coordinator, id, 'auto_retry') == []


def test_pause_during_the_wait_keeps_the_retry_for_the_repeat_the_author_asks(tmp_path):
    repo, story, [scene] = book(tmp_path)
    coordinator, id, script = started(repo, brief_request(story, scene), [cut, cut, ok], wait=30.0)
    acting_on(coordinator, coordinator.pause)
    coordinator._execute(id)
    paused = coordinator.get_run(id)
    assert (paused.state, paused.error, paused.auto_retried) == ('paused', None, [])
    del coordinator._retry_wait
    coordinator.retry_wait_s = 0.0
    coordinator.resume(id, repeat_interrupted=True)
    run = coordinator.get_run(id)
    run.state = 'running'
    repo.save_run(run)
    coordinator._execute(id)
    run = coordinator.get_run(id)
    assert (run.state, run.auto_retried) == ('completed', [scene])
    assert len(script.calls) == 3
    assert events(coordinator, id, 'auto_retry') == [{'scene_id': scene, 'stage': 'brief'}]


class SliceWatch(threading.Event):
    """The coordinator's cancel event: records every timed wait and calls `act(id)` inside it, as the author's click
    during the retry pause would."""
    def __init__(self, act, id):
        super().__init__()
        self.act, self.id, self.timeouts = act, id, []

    def wait(self, timeout=None):
        self.timeouts.append(timeout)
        self.act(self.id)
        return super().wait(timeout)


def test_pause_inside_a_slice_of_the_wait_ends_the_wait_after_that_slice(tmp_path):
    repo, story, [scene] = book(tmp_path)
    coordinator, id, script = started(repo, brief_request(story, scene), [cut, ok], wait=30.0)
    coordinator.cancel_event = watch = SliceWatch(coordinator.pause, id)
    coordinator._execute(id)
    run = coordinator.get_run(id)
    assert (run.state, run.error, run.auto_retried) == ('paused', None, [])
    assert watch.timeouts == [0.5]
    assert len(script.calls) == 1


def test_cancel_inside_a_slice_of_the_wait_stops_without_a_second_call(tmp_path):
    repo, story, [scene] = book(tmp_path)
    coordinator, id, script = started(repo, brief_request(story, scene), [cut, ok], wait=30.0)
    coordinator.cancel_event = watch = SliceWatch(coordinator.cancel, id)
    coordinator._execute(id)
    run = coordinator.get_run(id)
    assert (run.state, run.auto_retried) == ('cancelled', [])
    assert watch.timeouts == [0.5]
    assert [a.state for a in repo.list_attempts(story.id, id)] == ['failed']


def test_a_retry_refused_by_the_budget_stops_with_the_budget_text(tmp_path):
    repo, story, [scene] = book(tmp_path)
    coordinator, id, script = started(repo, brief_request(story, scene), [invalid, refused('budget', message=BUDGET)])
    coordinator._execute(id)
    run = coordinator.get_run(id)
    assert (run.state, run.error, run.auto_retried) == ('failed', BUDGET + '. Повтор після паузи теж не вдався.', [scene])
    assert len(script.calls) == 2


@pytest.mark.parametrize('error, text', [
    ('Обрив потоку. Автоматичного повтору немає.', 'Обрив потоку. Повтор після паузи теж не вдався.'),
    ('Помилка пам’яті: поле. Оригінальну відповідь збережено; автоматичного повтору немає.',
     'Помилка пам’яті: поле. Оригінальну відповідь збережено; повтор після паузи теж не вдався.'),
    ('Немає повної відповіді з finish_reason=stop', 'Немає повної відповіді з finish_reason=stop. Повтор після паузи теж не вдався.'),
    ('Модель недоступна!', 'Модель недоступна! Повтор після паузи теж не вдався.'),
    ('Стиліст повернув порожню відповідь. Автоматичного повтору немає. Прийняття недоступне; поточний текст не змінено.',
     'Стиліст повернув порожню відповідь. Повтор після паузи теж не вдався. Прийняття недоступне; поточний текст не змінено.'),
    ('Чому модель мовчить?', 'Чому модель мовчить? Повтор після паузи теж не вдався.'),
    ('Текст. ', 'Текст. Повтор після паузи теж не вдався.'),
    ('Текст.\n', 'Текст. Повтор після паузи теж не вдався.'),
    ('Текст\n', 'Текст. Повтор після паузи теж не вдався.'),
    ('Обрив потоку. Автоматичного повтору немає.\n', 'Обрив потоку. Повтор після паузи теж не вдався.'),
    (' \n', 'Повтор після паузи теж не вдався.'),
    ('', 'Повтор після паузи теж не вдався.'),
    (None, 'Повтор після паузи теж не вдався.'),
])
def test_retry_failed_text(error, text):
    assert retry_failed_text(error) == text


REVIEW = 'Оберіть точкові правки в панелі «Правки Стиліста» та застосуйте вибір. Поточну прозу не змінено.'
STOPPED = 'Етап зупинено. Перевірте контекст, конфігурацію й збережені спроби; автоматичного повтору немає.'
STOPPED_AFTER_RETRY = 'Етап зупинено. Перевірте контекст, конфігурацію й збережені спроби; повтор після паузи теж не вдався.'


def test_a_retry_cancelled_by_the_gateway_keeps_the_cancel_text(tmp_path):
    repo, story, [scene] = book(tmp_path)
    coordinator, id, script = started(repo, brief_request(story, scene), [cut, cancelled])
    coordinator._execute(id)
    run = coordinator.get_run(id)
    assert (run.state, run.error, run.auto_retried) == ('cancelled', None, [scene])
    assert [a.state for a in repo.list_attempts(story.id, id)] == ['failed', 'cancelled']


def test_a_retry_that_returns_edits_for_review_keeps_the_review_text(tmp_path):
    repo, story, [scene] = book(tmp_path, edit_review='review')
    request = RunRequest(story_id=story.id, scene_id=scene, mode='scene')
    coordinator, id, script = started(repo, request, [ok, ok, invalid, ok])
    coordinator._execute(id)
    run = coordinator.get_run(id)
    assert (run.state, run.error, run.auto_retried) == ('needs_review', REVIEW, [scene])
    assert script.calls == [('brief', scene), ('draft', scene), ('edit', scene), ('edit', scene)]
    assert [a.state for a in repo.list_attempts(story.id, id)] == ['completed', 'completed', 'failed', 'needs_review']


def raising_on_call(monkeypatch, call):
    """`execute_stage` as in the app, except that call number `call` (from 1) raises, as a broken checkpoint write would."""
    real = worker_module.execute_stage
    def boom(*_args, **_kwargs):
        raise OSError('Диск недоступний')
    behaviours = iter([real] * (call - 1) + [boom])
    monkeypatch.setattr(worker_module, 'execute_stage', lambda *args, **kwargs: next(behaviours)(*args, **kwargs))


def test_a_retry_that_raises_says_the_retry_failed_too(tmp_path, monkeypatch):
    raising_on_call(monkeypatch, 2)
    repo, story, [scene] = book(tmp_path)
    coordinator, id, script = started(repo, brief_request(story, scene), [cut])
    with pytest.raises(OSError, match='Диск недоступний'):
        coordinator._execute(id)
    run = coordinator.get_run(id)
    run.state = 'failed'  # as `_loop` sets it before it asks for the message
    assert (coordinator._failure_message(run, OSError()), run.auto_retried) == (STOPPED_AFTER_RETRY, [scene])


def test_a_retry_blocked_by_an_overflowing_context_says_the_retry_failed_too(tmp_path, monkeypatch):
    raising_on_call(monkeypatch, 2)
    repo, story, [scene] = book(tmp_path)
    coordinator, id, script = started(repo, brief_request(story, scene), [cut])
    with pytest.raises(OSError):
        coordinator._execute(id)
    run = coordinator.get_run(id)
    run.state = 'failed'
    overflow = ContextOverflow(9000, 8000, 30000)
    assert coordinator._failure_message(run, overflow) == (
        'Контекст завеликий: приблизно 9000 токенів, доступно 8000; 30000 символів. Текст не обрізано. '
        'Повтор після паузи теж не вдався.')


def test_an_overflowing_context_without_a_granted_retry_keeps_its_own_text(tmp_path):
    repo, story, [scene] = book(tmp_path)
    coordinator, id, script = started(repo, brief_request(story, scene), [])
    run = coordinator.get_run(id)
    run.state = 'failed'
    assert coordinator._failure_message(run, ContextOverflow(9000, 8000, 30000)) == (
        'Контекст завеликий: приблизно 9000 токенів, доступно 8000; 30000 символів. Текст не обрізано.')


def test_a_save_that_raises_after_a_completed_retry_keeps_the_plain_text(tmp_path, monkeypatch):
    repo, story, [scene] = book(tmp_path)
    coordinator, id, script = started(repo, brief_request(story, scene), [cut, ok])
    real = coordinator._save
    def boom(_run):
        raise OSError('Диск недоступний')
    saves = iter([real, boom])  # the spent retry, then the cursor behind the completed retry
    monkeypatch.setattr(coordinator, '_save', lambda run: next(saves)(run))
    with pytest.raises(OSError, match='Диск недоступний'):
        coordinator._execute(id)
    run = coordinator.get_run(id)
    run.state = 'failed'  # as `_loop` sets it before it asks for the message
    assert [a.state for a in repo.list_attempts(story.id, id)] == ['failed', 'completed']
    assert (coordinator._failure_message(run, OSError()), run.cursor, run.auto_retried) == (STOPPED, 0, [scene])


def test_a_later_stage_that_raises_after_a_spent_retry_keeps_the_plain_text(tmp_path, monkeypatch):
    raising_on_call(monkeypatch, 3)
    repo, story, [scene] = book(tmp_path)
    request = RunRequest(story_id=story.id, scene_id=scene, mode='scene')
    coordinator, id, script = started(repo, request, [invalid, ok])
    with pytest.raises(OSError, match='Диск недоступний'):
        coordinator._execute(id)
    run = coordinator.get_run(id)
    run.state = 'failed'
    assert (coordinator._failure_message(run, OSError()), run.cursor, run.auto_retried) == (STOPPED, 1, [scene])


def saves_until(coordinator, monkeypatch, real_saves):
    """`_save` as in the app for the first `real_saves` calls; the next one raises, as a broken disk would."""
    real = coordinator._save
    def boom(_run):
        raise OSError('Диск недоступний')
    saves = iter([real] * real_saves + [boom])
    monkeypatch.setattr(coordinator, '_save', lambda run: next(saves)(run))


def test_a_save_that_raises_after_a_cancelled_retry_keeps_the_plain_text(tmp_path, monkeypatch):
    """Review of task 1, Minor 2: the granted retry ended `cancelled`, so the stop is no failed retry."""
    repo, story, [scene] = book(tmp_path)
    coordinator, id, script = started(repo, brief_request(story, scene), [cut, cancelled])
    saves_until(coordinator, monkeypatch, 1)  # the spent retry, then the stop behind the cancelled retry
    with pytest.raises(OSError, match='Диск недоступний'):
        coordinator._execute(id)
    run = coordinator.get_run(id)
    run.state = 'failed'  # as `_loop` sets it before it asks for the message
    assert [a.state for a in repo.list_attempts(story.id, id)] == ['failed', 'cancelled']
    assert (coordinator._failure_message(run, OSError()), run.auto_retried) == (STOPPED, [scene])


def test_a_save_that_raises_after_a_retry_for_review_keeps_the_plain_text(tmp_path, monkeypatch):
    """Review of task 1, Minor 2: the granted retry ended `needs_review`, so the stop is no failed retry."""
    repo, story, [scene] = book(tmp_path, edit_review='review')
    request = RunRequest(story_id=story.id, scene_id=scene, mode='scene')
    coordinator, id, script = started(repo, request, [ok, ok, invalid, ok])
    saves_until(coordinator, monkeypatch, 3)  # brief and draft move the cursor, the edit spends its retry; then the review stop
    with pytest.raises(OSError, match='Диск недоступний'):
        coordinator._execute(id)
    run = coordinator.get_run(id)
    run.state = 'failed'
    assert [a.state for a in repo.list_attempts(story.id, id)] == ['completed', 'completed', 'failed', 'needs_review']
    assert (coordinator._failure_message(run, OSError()), run.cursor, run.auto_retried) == (STOPPED, 2, [scene])
