"""TYPICAL-COST: the latest paid calls of a stage and model, read from the ledger of every story."""
import pytest

from storygen.domain import StoryCreate
from storygen.storage import call_history
from storygen.storage.call_history import recent_usage
from storygen.storage.repository import Repository
from tests.billing.paid_calls import OPENROUTER, paid

MEMORY = ('memory', 'openrouter', 'cloud-model', OPENROUTER)


@pytest.fixture
def book(tmp_path):
    repo = Repository(tmp_path)
    return repo, repo.create_story(StoryCreate(title='Книга')).id


@pytest.mark.req('TYPICAL-COST')
def test_an_empty_ledger_has_no_history(book):
    assert recent_usage(book[0]) == {}


@pytest.mark.req('TYPICAL-COST')
def test_the_twenty_newest_calls_are_kept_the_newest_first(book):
    repo, story = book
    for number in range(1, 22):
        paid(repo, story, 'memory', (number, number * 10))
    assert recent_usage(repo) == {MEMORY: [(number, number * 10) for number in range(21, 1, -1)]}


@pytest.mark.req('TYPICAL-COST')
def test_calls_are_kept_apart_by_stage_model_and_address_and_shared_by_stories(book):
    repo, story = book
    other = repo.create_story(StoryCreate(title='Інша')).id
    paid(repo, story, 'memory', (1, 1))
    paid(repo, other, 'memory', (2, 2))
    paid(repo, story, 'draft', (3, 3))
    paid(repo, story, 'memory', (4, 4), model='other-model')
    paid(repo, story, 'memory', (5, 5), provider='venice', base_url='https://api.venice.ai/api/v1/')
    assert recent_usage(repo) == {
        MEMORY: [(2, 2), (1, 1)], ('draft', *MEMORY[1:]): [(3, 3)], ('memory', 'openrouter', 'other-model', OPENROUTER): [(4, 4)],
        ('memory', 'venice', 'cloud-model', 'https://api.venice.ai/api/v1'): [(5, 5)]}


@pytest.mark.req('TYPICAL-COST')
@pytest.mark.parametrize('fields', [
    {'state': 'unresolved'}, {'state': 'sent'}, {'cost_source': 'unpriced'}, {'usage': None}, {'usage': {}},
    {'usage': {'prompt_tokens': 0, 'completion_tokens': 5}}, {'usage': {'prompt_tokens': 5, 'completion_tokens': -1}},
    {'usage': {'prompt_tokens': 5.5, 'completion_tokens': 1}}, {'base_url': None}, {'attempt': False}],
    ids=['unresolved', 'sent', 'unpriced', 'no-usage', 'empty-usage', 'no-input', 'negative', 'fraction', 'no-address', 'no-attempt'])
def test_a_call_that_proves_no_size_is_left_out(book, fields):
    repo, story = book
    paid(repo, story, 'memory', (7, 7))
    paid(repo, story, 'memory', (9, 9), **fields)
    assert recent_usage(repo) == {MEMORY: [(7, 7)]}


@pytest.mark.req('TYPICAL-COST')
def test_a_broken_row_is_left_out(book):
    repo, story = book
    paid(repo, story, 'memory', (7, 7))
    with repo.db.connection() as db:
        db.execute("INSERT INTO app_settings VALUES('billing_call:broken','{')")
    assert recent_usage(repo) == {MEMORY: [(7, 7)]}


@pytest.mark.req('TYPICAL-COST')
def test_the_ledger_is_read_again_only_after_it_changed(book, monkeypatch):
    repo, story = book
    reads, read = [], call_history._read
    monkeypatch.setattr(call_history, '_read', lambda *args: reads.append(1) or read(*args))
    paid(repo, story, 'memory', (1, 1))
    assert (recent_usage(repo), recent_usage(repo), len(reads)) == ({MEMORY: [(1, 1)]}, {MEMORY: [(1, 1)]}, 1)
    with repo.db.connection() as db:  # settling a call replaces its row: the count of the rows stays
        db.execute("INSERT OR REPLACE INTO app_settings SELECT key,json_set(payload,'$.usage.prompt_tokens',8) FROM app_settings "
                   "WHERE key LIKE 'billing_call:%'")
    assert (recent_usage(repo), len(reads)) == ({MEMORY: [(8, 1)]}, 2)
