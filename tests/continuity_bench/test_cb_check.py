"""Task 6: the continuity check (`check.run_check`) and the honesty of its quotes (`check.quotes_ok`)."""
import json

import pytest

from continuity_bench import mirror
from continuity_bench.corpus import Scene
from continuity_bench.inputs import BuiltSeries
from continuity_bench.patches import TYPES

from storygen.memory.journal import MemoryEvent, MemoryJournal, stable_id
from storygen.providers.models import ProviderSettings, RoleSettings


def scene(book, index, text):
    return Scene(book, index, f'{book}-{index:03d}', f'Chapter {index}', text, len(text.split()))


def event(item, quote):
    claim = stable_id('mc_', ['facts', quote, item.id, ''])
    return MemoryEvent(event_id=stable_id('me_', ['add', claim]), claim_id=claim, operation='add', category='facts',
                       text=quote, source_version_id=mirror.prose_version_id(item), quote=quote)


def series(scenes, per_scene):
    journals, events, sources = {}, [], []
    for item in scenes:
        events = events + per_scene[item.id]
        sources = sources + [mirror.prose_version_id(item)]
        journals[item.id] = MemoryJournal(schema_version=4, source_prose_ids=list(sources), events=list(events))
    return journals


TEXTS = ['Tom had a long scar on his left cheek.', 'Tom walked to the mill in the rain.',
         'Tom touched his smooth, unmarked cheek.']


@pytest.fixture
def scenes():
    return [scene('b1', i + 1, text) for i, text in enumerate(TEXTS)]


@pytest.fixture
def built(scenes):
    return BuiltSeries(series(scenes, {s.id: [event(s, s.text)] for s in scenes}), None, None, None)


class FakeTransport:
    """Stands in for Transport (no cache): answers `continuity_check` with `findings` (a callable of the user text)."""

    def __init__(self, findings=lambda user: []):
        self.settings = RoleSettings(provider=ProviderSettings(provider='anthropic', model='claude-haiku-5-5',
                                                               response_mode='json_schema'))
        self.model = 'claude-haiku-5-5'
        self.effort = None
        self.calls = 0
        self.requests = []
        self.findings = findings

    def call(self, stage, system, user, schema, label, *, fragments=None, salt='', settings=None):
        assert stage == 'continuity_check'
        self.calls += 1
        self.requests.append({'system': system, 'user': user, 'schema': schema, 'label': label, 'salt': salt})
        return json.dumps({'findings': self.findings(user)})


@pytest.fixture
def fake_transport():
    return FakeTransport()


def Finding(*args):
    from continuity_bench.check import Finding as F
    return F(*args)


def quotes_ok(*args, **kwargs):
    from continuity_bench.check import quotes_ok as q
    return q(*args, **kwargs)


def run_check(*args, **kwargs):
    from continuity_bench.check import run_check as r
    return r(*args, **kwargs)


# ---------------------------------------------------------------- quotes_ok

def test_quote_from_neighbour_scene_is_not_ok():
    texts = {'b1-001': 'He had a scar.', 'b1-002': 'She smiled.'}
    f = Finding('b1-002', 'He had a scar.', 'b1-001', 'He had a scar.', 'traits', '', False)
    assert quotes_ok(f, texts) is False


def test_quote_with_straight_quotes_matches_curly():
    texts = {'b1-002': 'He said “never”.', 'b1-001': 'Yes.'}
    assert quotes_ok(Finding('b1-002', 'He said "never".', 'b1-001', 'Yes.', 'knowledge', '', False), texts)


def test_fact_quote_must_be_in_the_fact_scene():
    texts = {'b1-001': 'He had a scar.', 'b1-002': 'His cheek was smooth.'}
    assert quotes_ok(Finding('b1-002', 'His cheek was smooth.', 'b1-001', 'He had a scar.', 'traits', '', False), texts)
    assert not quotes_ok(Finding('b1-002', 'His cheek was smooth.', 'b1-002', 'He had a scar.', 'traits', '', False), texts)


@pytest.mark.parametrize('error, fact', [('', 'He had a scar.'), ('  ', 'He had a scar.'),
                                         ('His cheek was smooth.', ''), ('His cheek was smooth.', ' \n')])
def test_empty_quotes_are_not_ok(error, fact):
    texts = {'b1-001': 'He had a scar.', 'b1-002': 'His cheek was smooth.'}
    assert quotes_ok(Finding('b1-002', error, 'b1-001', fact, 'traits', '', False), texts,
                     frozenset({'He had a scar.'})) is False


def test_unknown_fact_scene_is_not_ok_without_error():
    texts = {'b1-002': 'His cheek was smooth.'}
    assert quotes_ok(Finding('b1-002', 'His cheek was smooth.', 'b1:start', 'He had a scar.', 'traits', '', False),
                     texts) is False
    assert quotes_ok(Finding('b9-001', 'His cheek was smooth.', 'b1-001', 'x', 'traits', '', False), texts) is False


def test_fact_quote_may_come_from_a_memory_record():
    texts = {'b1-002': 'His cheek was smooth.'}
    f = Finding('b1-002', 'His cheek was smooth.', 'b1:start', 'a  scar on the “cheek”', 'traits', '', False)
    assert quotes_ok(f, texts) is False
    assert quotes_ok(f, texts, frozenset({'He had a mole.'})) is False
    assert quotes_ok(f, texts, frozenset({'He had a scar on the "cheek".'}))


# ---------------------------------------------------------------- run_check

def test_repeats_are_not_served_from_cache(fake_transport, scenes, built):
    run_check(scenes, built, 'K1', fake_transport, repeat=1); n = fake_transport.calls
    run_check(scenes, built, 'K1', fake_transport, repeat=2)
    assert fake_transport.calls == 2 * n


def test_repeat_is_in_the_cache_key_of_the_real_transport(tmp_path, scenes, built):
    from continuity_bench.ledger import Ledger
    from continuity_bench.transport import Transport

    class Client:
        calls = 0

        def complete(self, settings, body, accounting, stage):
            Client.calls += 1
            return json.dumps({'findings': []}), 'stop', {'prompt_tokens': 10, 'completion_tokens': 5}, None

    transport = Transport('claude-haiku-5-5', Ledger(tmp_path / 'spend.json'), tmp_path / 'cache', client=Client(),
                          billing_dir=tmp_path / 'billing')
    run_check(scenes, built, 'K1', transport, repeat=1)
    n = Client.calls
    assert n > 0
    run_check(scenes, built, 'K1', transport, repeat=1)
    assert Client.calls == n  # the same repeat comes from the cache
    run_check(scenes, built, 'K1', transport, repeat=2)
    assert Client.calls == 2 * n


def test_each_scene_is_checked_against_the_memory_before_it(fake_transport, scenes, built):
    from continuity_bench.check import FINDING_SCHEMA, prompt_id
    run_check(scenes, built, 'K4', fake_transport, repeat=1)
    # the first scene has no memory before it: no call
    assert [r['label'] for r in fake_transport.requests] == [f'check:K4:{prompt_id()}:{s.id}:r1' for s in scenes[1:]]
    last = fake_transport.requests[-1]
    assert TEXTS[2] in last['user'] and TEXTS[0] in last['user'] and TEXTS[1] in last['user']
    assert 'scene=b1-001' in last['user']
    assert last['schema'] == FINDING_SCHEMA
    assert 'repeat1' in last['salt']


def test_findings_carry_the_scene_and_honest_quotes(scenes, built):
    def findings(user):
        if TEXTS[2] not in user:
            return []
        return [{'error_quote': 'his smooth, unmarked cheek', 'fact_scene': 'b1-001',
                 'fact_quote': 'a long scar on his left cheek', 'type': 'traits', 'explanation': 'The scar is gone.'},
                {'error_quote': 'his smooth cheek', 'fact_scene': 'b1-001',
                 'fact_quote': 'a long scar on his left cheek', 'type': 'traits', 'explanation': 'Invented quote.'}]

    out = run_check(scenes, built, 'K1', FakeTransport(findings), repeat=1, char_budget=None)
    assert [(f.scene, f.fact_scene, f.type, f.quotes_ok) for f in out] == [
        ('b1-003', 'b1-001', 'traits', True), ('b1-003', 'b1-001', 'traits', False)]


def test_schema_is_strict():
    from continuity_bench.check import FINDING_SCHEMA
    assert FINDING_SCHEMA['additionalProperties'] is False
    assert FINDING_SCHEMA['required'] == ['findings']
    item = FINDING_SCHEMA['properties']['findings']['items']
    assert item['additionalProperties'] is False
    assert sorted(item['required']) == sorted(item['properties'])
    assert item['properties']['type']['enum'] == list(TYPES)


def test_invalid_answer_is_retried_with_a_new_salt(scenes, built):
    answers = iter(['not json', json.dumps({'findings': []}), json.dumps({'findings': []})])

    class Flaky(FakeTransport):
        def call(self, stage, system, user, schema, label, *, fragments=None, salt='', settings=None):
            super().call(stage, system, user, schema, label, salt=salt)
            return next(answers)

    transport = Flaky()
    run_check(scenes, built, 'K1', transport, repeat=3)
    salts = [r['salt'] for r in transport.requests]
    assert len(salts) == 3 and salts[0] != salts[1] and all(s.startswith('repeat3') for s in salts)


@pytest.mark.parametrize('config, ok', [('K4', True), ('K1', False)])
def test_k4_accepts_a_fact_quote_of_a_memory_record_given_as_input(scenes, built, config, ok):
    def findings(user):
        if TEXTS[2] not in user:
            return []
        return [{'error_quote': 'his smooth, unmarked cheek', 'fact_scene': 'b1:start',
                 'fact_quote': 'a long scar on his left cheek', 'type': 'traits', 'explanation': ''}]

    out = run_check(scenes, built, config, FakeTransport(findings), repeat=1)
    assert [f.quotes_ok for f in out] == [ok]
