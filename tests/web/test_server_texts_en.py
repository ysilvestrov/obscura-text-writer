"""R24-MESSAGES-S01 (#723): refusals and warnings built by the server code reach the English interface in English."""
import pytest

from storygen.characters.acquaintance import AMBIGUOUS_NAME_WARNING
from storygen.evaluation.blocks import blocked_message
from storygen.evaluation.failures import refusal_detail
from storygen.generation.context import CATALOG_NARROWED_WARNING, MEMORY_SELECTED_WARNING, ContextOverflow
from storygen.generation.outline_batch import AUTHOR_TEXT_STALE_STOP, OUTLINE_BATCH_STOP
from storygen.memory.selection import CoreOverflow
from storygen.memory.thread_guard import WARNING as THREAD_CLOSED
from storygen.publication_suggestions import parse_suggestions
from storygen.storage.book_structure import PROTAGONIST_TAKEN
from storygen.storage.series import SERIES_BIBLE_PLAN_TAKEN, UNKNOWN_KEYS
from storygen.web.localization import diagnostic


@pytest.mark.req('R24-MESSAGES')
@pytest.mark.parametrize('text,english', [
    (CATALOG_NARROWED_WARNING.format(hidden=12),
     'The memory catalog was narrowed: 12 entries were not shown to the model; they cannot be updated in this run, '
     'and an already known fact may be repeated.'),
    (MEMORY_SELECTED_WARNING.format(shown=3, total=40),
     'The full memory does not fit: 3 of 40 entries were selected for the request; the core is shown in full, '
     'and what was left out is counted in the statistics.'),
    (str(CoreOverflow(900, 500)), 'The memory core does not fit: 900 characters needed, 500 available.'),
    (str(ContextOverflow(70, 80, 60, 9, max_input_chars=50, minimal_memory=True)),
     'Operational input character limit exceeded: 60 characters, limit 50; approximately 70 tokens, available 80. '
     'Text was not truncated. Memory projection: 9 characters. '
     'Even the minimal memory does not fit: the core and the timeline note; the core is never cut.'),
    (THREAD_CLOSED.format(text='Хто вкрав лампу', names='Ія, Bo'),
     'The thread “Хто вкрав лампу” was closed in a scene without its participants (Ія, Bo). '
     'Check the resolution in the “Changes” panel.'),
    (AMBIGUOUS_NAME_WARNING.format(card='Ія', name='Bo'),
     'In the card “Ія”, the mark «Знайомий з:» names “Bo”, but several cards have that name; '
     'rename one of them so that the name is unambiguous.'),
    (PROTAGONIST_TAKEN.format(name='Ія'),
     'The arc already has a protagonist; the line «Протагоніст: Ія» was skipped.'),
    (UNKNOWN_KEYS.format(keys='a, b'), 'These entries are not in the starting memory: a, b'),
    (SERIES_BIBLE_PLAN_TAKEN, 'The series already has a world bible; the story was not added to the series.'),
])
def test_server_texts_are_translated_with_their_parameters(text, english):
    assert diagnostic(text, 'en') == english


@pytest.mark.req('R24-MESSAGES')
@pytest.mark.parametrize('text,english', [
    ('Запит перервано або провайдер недоступний. Автоматичного повтору немає.',
     'The request was interrupted or the provider is unavailable. No automatic retry.'),
    ('Стиліст повернув порожню відповідь. Автоматичного повтору немає.',
     'The Copyeditor returned an empty response. No automatic retry.'),
    ('Класифікатор відмовився через контент; автоматичного повтору немає.',
     'The classifier refused because of the content; there is no automatic retry.'),
    ('Відповідь Ревізора не відповідає схемі: кожна розбіжність потребує непорожнього тексту. Висновку немає; '
     'автоматичного повтору немає.',
     'The Continuity Reader’s answer does not match the schema: every discrepancy needs non-empty text. '
     'There is no verdict; there is no automatic retry.'),
    ('Помилка оцінювача — ValueError: boom. Автоматичного повтору немає.',
     'Evaluator error — ValueError: boom. No automatic retry.'),
])
def test_a_failure_is_translated_together_with_its_retry_tail(text, english):
    assert diagnostic(text, 'en') == english


@pytest.mark.req('R24-MESSAGES')
@pytest.mark.parametrize('text,english', [
    ('Спершу завершіть попередній етап: brief', 'Finish the previous stage first: brief'),
    (OUTLINE_BATCH_STOP, 'Write the scene in Ghost Mode from the outline'),
    ('Пам’ять застаріла: спершу оновіть її', 'The memory is outdated: update it first'),
    (f'Запуск зупиниться перед сценою 4: {OUTLINE_BATCH_STOP}',
     'The run will stop before scene 4: Write the scene in Ghost Mode from the outline'),
    (f'Запуск зупиниться перед сценою 4: {AUTHOR_TEXT_STALE_STOP}',
     'The run will stop before scene 4: The author’s text became outdated after changes to earlier scenes — save the '
     'draft with changes or choose “Review and accept text” in the scene history'),
])
def test_texts_seen_in_the_browser_are_translated(text, english):
    assert diagnostic(text, 'en') == english
    assert diagnostic('Некоректні дані: ' + text, 'en') == 'Invalid data: ' + english


@pytest.mark.req('R24-MESSAGES')
def test_suggestion_warnings_name_the_field_in_english():
    warnings = []
    parse_suggestions('{"title":"A","keywords":["k"]}', ['title', 'annotation', 'genres'], warnings)
    assert [diagnostic(text, 'en') for text in warnings] == [
        'The model did not propose a non-empty field “Synopsis” (annotation); it was skipped. Fill it in by hand if needed.',
        'The model did not propose a non-empty field “Genres” (genres); it was skipped. Fill it in by hand if needed. '
        'FB2 requires a genre.',
        'The model filled the unrequested field “Keywords” (keywords); it was skipped and the saved value was not changed.',
    ]


@pytest.mark.req('R24-MESSAGES')
@pytest.mark.parametrize('answer,english', [
    ('content policy', 'Evaluator refused because of content.'),
    ('no', 'Evaluator refused; the reason is unknown.'),
])
def test_an_evaluator_block_is_translated_with_its_reason(answer, english):
    failure = refusal_detail(answer)
    assert diagnostic(blocked_message({'failure': failure.model_dump()}), 'en') == (
        'The evaluator is blocked for this story after a refusal. ' + english)
    assert diagnostic('Оцінювання не підтверджене: ' + failure.message, 'en') == 'The evaluation is not confirmed: ' + english
