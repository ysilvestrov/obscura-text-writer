"""BUDGET-HISTORY: the call ledger by scene."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.billing.models import Tariff, money
from storygen.billing.service import mark_sent, reserve, save_tariff, set_limit, settle, summary
from storygen.domain import SceneCreate, StageAttempt, StoryCreate
from storygen.run_models import Run, RunRequest
from storygen.storage.repository import Repository
from storygen.web.app import create_app

ENDPOINT = 'https://openrouter.ai/api/v1'
FULL = {'prompt_tokens': 1000, 'completion_tokens': 100}  # $0.0012 at the catalog price, $0.0024 at the ceiling


class Book:
    def __init__(self, root):
        self.repo = Repository(root)
        self.story = self.repo.create_story(StoryCreate(title='Книга'))
        self.scenes = [self.repo.create_scene(self.story.id, SceneCreate(title=title, beats='')) for title in ('Перша', 'Друга')]
        self.scope = 'story:' + self.story.id
        self.count = 0
        set_limit(self.repo, self.scope, '10', expected_revision=0)
        now = datetime.now(timezone.utc)
        save_tariff(self.repo, Tariff(provider='openrouter', model='m', base_url=ENDPOINT, input_per_million='1',
            output_per_million='2', ceiling_input_per_million='2', ceiling_output_per_million='4', ceiling_request_usd='0',
            source='catalog', kind='official', expires_at=(now + timedelta(days=1)).isoformat()))

    def run(self, id, state='completed'):
        run = Run(id=id, story_id=self.story.id, request_id=id, state=state, tasks=[],
                  request=RunRequest(story_id=self.story.id, mode='stage', stage='draft', scene_id=self.scenes[0].id))
        with self.repo.db.connection() as db:
            db.execute('INSERT INTO runs VALUES(?,?,?,?,?)', (id, run.story_id, id, state, run.model_dump_json()))

    def attempt(self, run, stage='draft', scene=0, state='completed'):
        self.count += 1
        id = f'attempt-{self.count}'
        scene_id = None if scene is None else self.scenes[scene].id
        attempt = StageAttempt(id=id, run_id=run, story_id=self.story.id, scene_id=scene_id, stage=stage, state=state,
                               context={}, partial_path='')
        with self.repo.db.connection() as db:
            db.execute('INSERT INTO stage_attempts VALUES(?,?,?,?,?,?)',
                       (id, run, self.story.id, scene_id, state, attempt.model_dump_json()))
        return id

    def reserve(self, call, run, attempt, request='body'):
        reserve(self.repo, scope=self.scope, run_id=run, call_id=call, attempt_id=attempt, provider='openrouter', model='m',
                base_url=ENDPOINT, request_hash=request, input_tokens=1000, output_tokens=1000)

    def sent(self, call, run, attempt, request='body'):
        self.reserve(call, run, attempt, request)
        mark_sent(self.repo, call)

    def paid(self, call, run, attempt, request='body', usd='0.002', usage=FULL):
        self.sent(call, run, attempt, request)
        settle(self.repo, call, usage=usage, reported_usd=usd, complete=True)

    def calls(self):
        return {call['call_id']: call for call in self.repo.billing_history(self.story.id)['calls']}

    def rows(self):
        return self.repo.billing_history(self.story.id)['scenes']


@pytest.fixture
def book(tmp_path):
    return Book(tmp_path)


def test_a_confirmed_call_has_both_costs_and_the_estimate_uses_the_catalog_price(book):
    book.run('r')
    book.paid('a', 'r', book.attempt('r'))
    call = book.calls()['a']
    sent_at = call.pop('sent_at')
    assert datetime.fromisoformat(sent_at).tzinfo is not None
    assert call == {
        'call_id': 'a', 'scene_id': book.scenes[0].id, 'stage': 'draft', 'role': 'writer', 'provider': 'openrouter',
        'model': 'm', 'state': 'settled', 'cost_source': 'provider', 'manual': False, 'attempt_state': 'completed',
        'active': False, 'needs_check': False, 'reconcilable': False, 'estimated_nanos': money('0.0012'),
        'actual_nanos': money('0.002'), 'unconfirmed_nanos': 0, 'input_tokens': 1000, 'output_tokens': 100,
        'reported_diem': None, 'repeated': False}


def test_a_call_without_an_invoice_keeps_the_ledger_amount_apart_from_the_estimate(book):
    book.run('r')
    book.sent('a', 'r', book.attempt('r'))
    settle(book.repo, 'a', usage=FULL, complete=True)
    call = book.calls()['a']
    assert (call['cost_source'], call['actual_nanos']) == ('priced_usage_estimate', None)
    assert (call['estimated_nanos'], call['unconfirmed_nanos']) == (money('0.0012'), money('0.0024'))


def test_a_reconciled_call_is_confirmed_by_the_author(book):
    book.run('r')
    book.sent('a', 'r', book.attempt('r', state='failed'))
    settle(book.repo, 'a', usage={}, complete=False)
    book.repo.billing('manual', scope=book.scope, call_id='a', amount_nanos=money('0.005'), source='рахунок')
    call = book.calls()['a']
    assert (call['manual'], call['actual_nanos'], call['unconfirmed_nanos']) == (True, money('0.005'), 0)
    assert (call['needs_check'], call['estimated_nanos']) == (False, None)


@pytest.mark.parametrize('attempt_state,run_state,active,needs_check,reconcilable', [
    ('running', 'running', True, False, False),
    ('interrupted', 'interrupted', False, True, True),
    ('failed', 'running', False, True, False),
    ('failed', 'queued', False, True, False),
])
def test_an_open_call_is_reconcilable_only_after_its_run(book, attempt_state, run_state, active, needs_check, reconcilable):
    book.run('r', run_state)
    book.sent('a', 'r', book.attempt('r', state=attempt_state))
    call = book.calls()['a']
    assert (call['active'], call['needs_check'], call['reconcilable']) == (active, needs_check, reconcilable)
    assert (call['actual_nanos'], call['unconfirmed_nanos']) == (None, money('0.006'))


def test_an_unpriced_and_a_released_call_have_no_cost(book):
    book.run('r')
    book.repo.billing('unpriced', scope=book.scope, run_id='r', call_id='local', attempt_id=book.attempt('r'),
                      provider='local', model='l', request_hash='x')
    mark_sent(book.repo, 'local')
    settle(book.repo, 'local', usage=FULL, complete=True)
    book.reserve('released', 'r', book.attempt('r', state='cancelled'))
    book.repo.billing('release', call_id='released')
    calls = book.calls()
    assert [(calls[id]['estimated_nanos'], calls[id]['actual_nanos'], calls[id]['unconfirmed_nanos'], calls[id]['needs_check'])
            for id in ('local', 'released')] == [(None, None, 0, False), (None, None, 0, False)]
    assert book.rows()[0]['estimated_missing'] == 0


def test_editor_passes_of_one_run_are_not_repeats_but_a_later_run_is(book):
    for run in ('first', 'second', 'other'):
        book.run(run)
    book.paid('pass-1', 'first', book.attempt('first', 'edit'), 'one')
    book.paid('pass-2', 'first', book.attempt('first', 'edit'), 'two')
    book.paid('again', 'second', book.attempt('second', 'edit'), 'three')
    book.paid('next-scene', 'other', book.attempt('other', 'edit', scene=1), 'four')
    calls = book.calls()
    assert {id: call['repeated'] for id, call in calls.items()} == {
        'pass-1': False, 'pass-2': False, 'again': True, 'next-scene': False}


@pytest.mark.parametrize('state', ['failed', 'interrupted', 'cancelled'])
def test_the_same_request_after_a_lost_one_is_a_repeat_but_the_next_group_is_not(book, state):
    book.run('r')
    book.paid('lost', 'r', book.attempt('r', 'memory_entities', state=state), 'group-1')
    book.paid('retry', 'r', book.attempt('r', 'memory_entities'), 'group-1')
    book.paid('next', 'r', book.attempt('r', 'memory_entities', scene=1), 'group-2')
    assert {id: call['repeated'] for id, call in book.calls().items()} == {'lost': False, 'retry': True, 'next': False}


def test_calls_that_read_several_scenes_belong_to_the_whole_book(book):
    book.run('r')
    for stage in ('character_extract', 'memory_entities'):
        book.paid(stage, 'r', book.attempt('r', stage), stage)
    book.paid('publication', 'r', book.attempt('r', 'publication_suggest', scene=None), 'p')
    book.paid('unknown', 'r', 'no-such-attempt', 'u')
    assert [(row['scene_id'], row['number'], row['title'], row['calls']) for row in book.rows()] == [(None, None, None, 4)]
    unknown = book.calls()['unknown']
    assert (unknown['stage'], unknown['role'], unknown['attempt_state']) == (None, None, None)


def test_roles_of_the_evaluator_and_of_a_removed_stage(book):
    book.run('r')
    book.paid('e', 'r', book.attempt('r', 'evaluate'))
    book.paid('i', 'r', book.attempt('r', 'impact_part'))
    calls = book.calls()
    assert (calls['e']['role'], calls['i']['role']) == ('evaluator', None)


def test_scene_rows_follow_the_book_and_name_repeats_and_lost_calls(book):
    book.run('one')
    book.run('two')
    book.paid('second-scene', 'one', book.attempt('one', scene=1))
    book.paid('first', 'one', book.attempt('one'))
    book.sent('lost', 'two', book.attempt('two', state='failed'), 'other')
    settle(book.repo, 'lost', usage={}, complete=False)
    assert book.rows() == [
        {'scene_id': book.scenes[0].id, 'number': 1, 'title': 'Перша', 'trashed': False, 'calls': 2, 'repeated': 1,
         'repeated_nanos': money('0.006'), 'failed': 1, 'failed_nanos': money('0.006'), 'estimated_nanos': money('0.0012'),
         'estimated_missing': 1, 'actual_nanos': money('0.002'), 'unconfirmed_nanos': money('0.006')},
        {'scene_id': book.scenes[1].id, 'number': 2, 'title': 'Друга', 'trashed': False, 'calls': 1, 'repeated': 0,
         'repeated_nanos': 0, 'failed': 0, 'failed_nanos': 0, 'estimated_nanos': money('0.0012'),
         'estimated_missing': 0, 'actual_nanos': money('0.002'), 'unconfirmed_nanos': 0}]
    assert [call['call_id'] for call in book.repo.billing_history(book.story.id)['calls']] == ['lost', 'first', 'second-scene']


def test_a_trashed_scene_keeps_its_costs_without_a_number(book):
    book.run('r')
    book.paid('a', 'r', book.attempt('r'))
    book.paid('b', 'r', book.attempt('r', scene=1))
    book.repo.set_scene_trashed(book.story.id, book.scenes[0].id, book.repo.get_scene(book.scenes[0].id).revision, False)
    assert [(row['title'], row['number'], row['trashed']) for row in book.rows()] == [('Друга', 1, False), ('Перша', None, True)]


def test_rows_add_up_to_the_budget_the_story_has_used(book):
    book.run('r')
    book.paid('paid', 'r', book.attempt('r'))
    book.sent('tokens', 'r', book.attempt('r', 'edit', scene=1), 't')
    settle(book.repo, 'tokens', usage=FULL, complete=True)
    book.sent('unresolved', 'r', book.attempt('r', 'memory', state='failed'), 'u')
    settle(book.repo, 'unresolved', usage={}, complete=False)
    book.sent('sent', 'r', book.attempt('r', 'publication_suggest', scene=None, state='running'), 's')
    book.reserve('reserved', 'r', book.attempt('r', 'brief', state='running'), 'r')
    rows = book.rows()
    # 0.002 confirmed + 0.0024 by tokens + three reserves of 0.006
    assert sum(row['actual_nanos'] + row['unconfirmed_nanos'] for row in rows) == money('0.0224')
    assert summary(book.repo, book.scope)['exposure_nanos'] == money('0.0224')


def test_history_route_of_a_new_and_of_a_missing_story(tmp_path):
    app = create_app(AppSettings(data_dir=tmp_path))
    story = app.state.repo.create_story(StoryCreate(title='Облік'))
    with TestClient(app, base_url='http://127.0.0.1') as client:
        assert client.get(f'/api/stories/{story.id}/budget/history').json() == {'scenes': [], 'calls': []}
        assert client.get('/api/stories/missing/budget/history').status_code == 404
