"""EDIT-LOOP-STOP-S06: the status line of a loop stopped with edits counts the checkboxes and the completed passes."""
import pytest

from storygen.generation.editor_output import EditorShrinkError
from storygen.providers.streaming import GenerationEvent
from storygen.run_models import loop_status
from storygen.web.localization import diagnostic
from tests.generation import test_editor_loop as loop_tests

SOURCE = 'Вона швидко йшов через старий великий темний та дуже холодний зимовий ліс до дома. На вулиці тихо.'
FIRST = SOURCE.replace('йшов', 'йшла')
# Three separate edits, two of them in one sentence: two checkboxes on the review screen.
FINAL = 'Вона швидко йшла через старий великий темний та дуже холодний зимовий ліс додому. На вулиці було тихо.'
FAILED = GenerationEvent(type='error', message='Провайдер недоступний.')


def stopped(tmp_path, monkeypatch, responses, limit=5):
    monkeypatch.setattr(loop_tests, 'SOURCE', SOURCE)
    repo, scene, _, worker, run, _ = loop_tests.seeded(tmp_path, responses, 'diff', limit)
    worker._execute(run.id)
    return repo, scene, worker, worker.get_run(run.id)


@pytest.mark.req('EDIT-LOOP-STOP')
@pytest.mark.parametrize('responses,limit,reason,line', [
    ([FIRST, FINAL, FINAL], 5, 'no_changes', 'Запропоновано правок: 2. Зроблено проходів: 3 із 5.'),
    ([FIRST, FINAL], 2, 'limit', 'Запропоновано правок: 2. Зроблено проходів: 2 із 2.'),
    ([FIRST, FINAL, FIRST], 5, 'cycle', 'Запропоновано правок: 2. Зроблено проходів: 3 із 5.'),
    ([FINAL, FAILED], 5, 'pass_failed',
     'Запропоновано правок: 2. Зроблено проходів: 1 із 5. Наступний прохід не вдався: Провайдер недоступний.'),
    ([FINAL, ''], 5, 'pass_failed',
     'Запропоновано правок: 2. Зроблено проходів: 1 із 5. Наступний прохід не вдався: '
     'Стиліст повернув порожню відповідь. Автоматичного повтору немає.'),
])
def test_stop_line_counts_checkboxes_and_completed_passes(tmp_path, monkeypatch, responses, limit, reason, line):
    repo, scene, _, current = stopped(tmp_path, monkeypatch, responses, limit)
    preview = loop_tests.copyedit_preview(repo, scene.id, current.editor_loop['proposal_attempt_id'])
    assert (current.state, current.editor_loop['stop_reason']) == ('needs_review', reason)
    assert (len(preview['edits']), len(preview['groups'])) == (3, 2)
    assert current.warning == line


@pytest.mark.req('EDIT-LOOP-STOP')
def test_repeated_interrupted_pass_is_not_a_pass_done(tmp_path, monkeypatch):
    def interrupt(ctx, cancel):
        raise KeyboardInterrupt
    monkeypatch.setattr(loop_tests, 'SOURCE', SOURCE)
    repo, scene, _, worker, run, calls = loop_tests.seeded(tmp_path, [FINAL, interrupt, FINAL], 'diff')
    with pytest.raises(KeyboardInterrupt):
        worker._execute(run.id)
    attempt = repo.list_attempts(scene.story_id, run.id)[-1]
    attempt.state = 'interrupted'
    repo.save_attempt(attempt)
    broken = worker.get_run(run.id)
    broken.state = 'interrupted'
    repo.save_run(broken)
    worker.resume(run.id, True)
    worker._execute(run.id)
    current = worker.get_run(run.id)
    assert (len(calls), current.editor_loop['attempt_count']) == (3, 3)
    assert current.warning == 'Запропоновано правок: 2. Зроблено проходів: 2 із 5.'


@pytest.mark.req('EDIT-LOOP-STOP')
@pytest.mark.parametrize('old', [
    'Запропоновано правок: 7. Зроблено проходів: 1 із 5.',
    'Стиліст не запропонував нових змін. Спроб: 3 із 5. Перегляньте спільні правки.',
])
def test_new_stop_line_replaces_the_previous_one(old):
    assert loop_status('Інше попередження.\n' + old, 'Запропоновано правок: 2. Зроблено проходів: 3 із 5.') == \
        'Інше попередження.\nЗапропоновано правок: 2. Зроблено проходів: 3 із 5.'


@pytest.mark.req('EDIT-LOOP-STOP')
@pytest.mark.parametrize('line,english', [
    ('Запропоновано правок: 2. Зроблено проходів: 3 із 5.', 'Edits proposed: 2. Passes done: 3 of 5.'),
    ('Запропоновано правок: 2. Зроблено проходів: 1 із 5. Наступний прохід не вдався: Стиліст повернув порожню відповідь.',
     'Edits proposed: 2. Passes done: 1 of 5. The next pass failed: The Copyeditor returned an empty response.'),
])
def test_stop_line_is_translated(line, english):
    assert diagnostic(line, 'en') == english


@pytest.mark.req('EDIT-LOOP-STOP')
@pytest.mark.parametrize('reference,origin', [
    ('pass', 'the text the pass started from'), ('initial', 'the text the loop started from')])
def test_excerpt_reason_is_translated_inside_the_stop_line(reference, origin):
    line = f'Запропоновано правок: 2. Зроблено проходів: 1 із 5. Наступний прохід не вдався: {EditorShrinkError(20, 50, reference)}.'
    assert diagnostic(line, 'en') == (
        "Edits proposed: 2. Passes done: 1 of 5. The next pass failed: Words in the Copyeditor's response: 20 of 50 (40%), "
        f'while the limit is 60% of {origin}; it looks like an excerpt instead of the whole scene, so the pass was rejected. '
        'You can shorten the scene by hand or by rewriting it.')
