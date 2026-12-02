"""MEMORY-FACTS-S04: the `memory_facts` stage keeps its answer in the attempt and writes no version (neutral texts)."""
import json
import threading

import pytest

from storygen.generation.broken_text import failure_message
from storygen.generation.facts_context import FACTS_REFUSED, build_facts_context
from storygen.generation.stages import execute_stage
from storygen.memory.journal import MemoryEvent
from storygen.providers.streaming import GenerationEvent
from tests.memory.wire_helpers import v5_response
from tests.storage.test_memory_facts_store import book, role


def add(text, category='facts', fragment='f000001'):
    return {'category': category, 'text': text, 'evidence_ids': [fragment], 'entity_ids': []}


class Gateway:
    def __init__(self, text, **terminal):
        self.text, self.terminal = text, {'type': 'terminal', 'finish_reason': 'stop', **terminal}

    def stream(self, *_):
        if self.text:
            yield GenerationEvent(type='delta', text=self.text)
        yield GenerationEvent(**self.terminal)


def run(tmp_path, text, **terminal):
    repo, story, s1, s2 = book(tmp_path)
    before = versions(repo, story)
    bundle = build_facts_context(repo, s2.id, role())
    attempt = execute_stage(repo, s2.id, 'memory_facts', bundle, Gateway(text, **terminal), threading.Event(), lambda _: None)
    assert versions(repo, story) == before and attempt.result_version_id is None
    return repo, s2, attempt


def versions(repo, story):
    with repo.db.connection() as db:
        return [row[0] for row in db.execute('SELECT id FROM versions WHERE story_id=? ORDER BY id', (story,))]


def failure(attempt):
    assert attempt.state == 'failed' and 'memory_facts_events' not in attempt.context
    return attempt.context['memory_facts_failure']


@pytest.mark.req('MEMORY-FACTS')
def test_events_stay_in_the_attempt(tmp_path):
    repo, scene, attempt = run(tmp_path, v5_response(add=[add('Анна ходить пішки'), add('Анна пішла', 'timeline')]))
    assert attempt.state == 'completed', attempt.error
    event, = [MemoryEvent.model_validate(item) for item in attempt.context['memory_facts_events']]
    assert (event.text, event.source_version_id) == ('Анна ходить пішки', scene.heads['prose'])


@pytest.mark.req('MEMORY-FACTS')
def test_answer_without_facts_is_complete(tmp_path):
    _, _, attempt = run(tmp_path, v5_response())
    assert attempt.state == 'completed' and attempt.context['memory_facts_events'] == []


@pytest.mark.parametrize('raw', ['не JSON', '{"schema_version":5}', v5_response(add=[add('Х', fragment='f000099')]),
                                 v5_response(add=[add(f'Факт {n}') for n in range(9)])], ids=['text', 'schema', 'evidence', 'nine'])
@pytest.mark.req('MEMORY-FACTS')
def test_malformed_answer_is_protocol(tmp_path, raw):
    _, _, attempt = run(tmp_path, raw)
    assert failure(attempt)['category'] == 'protocol' and attempt.error


@pytest.mark.parametrize('text, terminal, category, message', [
    ('{"schema', {'finish_reason': 'length'}, 'output_limit', 'Вичерпано ліміт відповіді'),
    ('', {}, 'empty_output', 'Модель не дала відповіді'),
    (v5_response(add=[add('Анна ход�ть')]), {}, 'broken_output', failure_message(1)),
    ('{', {'finish_reason': 'content_filter'}, 'refusal_content', FACTS_REFUSED),
    ('Не можу допомогти.', {'refusal': True}, 'refusal_unknown', FACTS_REFUSED),
    ('', {'type': 'error', 'finish_reason': None, 'message': 'Немає зв’язку', 'failure': {'category': 'technical', 'message': 'x'}}, 'technical', 'Немає зв’язку'),
])
@pytest.mark.req('MEMORY-FACTS')
def test_failure_categories(tmp_path, text, terminal, category, message):
    _, _, attempt = run(tmp_path, text, **terminal)
    found = failure(attempt)
    assert (found['category'], found['message'], attempt.error) == (category, message, message)


@pytest.mark.req('MEMORY-FACTS')
def test_cancelled_call_is_cancelled(tmp_path):
    repo, story, s1, s2 = book(tmp_path)
    cancel = threading.Event()
    cancel.set()
    attempt = execute_stage(repo, s2.id, 'memory_facts', build_facts_context(repo, s2.id, role()), Gateway(json.dumps({})), cancel, lambda _: None)
    assert attempt.state == 'cancelled' and attempt.context['memory_facts_failure']['category'] == 'cancelled'
