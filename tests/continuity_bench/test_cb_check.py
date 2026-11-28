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

SCAR = 'He had a scar on his cheek.'
SMOOTH = 'His cheek was smooth and clean.'


def test_quote_from_neighbour_scene_is_not_ok():
    # brief test, quotes lengthened past MIN_QUOTE_CHARS so it fails for the neighbour scene, not for length
    texts = {'b1-001': SCAR, 'b1-002': 'She smiled at the window.'}
    f = Finding('b1-002', SCAR, 'b1-001', SCAR, 'traits', '', False)
    assert quotes_ok(f, texts) is False


def test_quote_with_straight_quotes_matches_curly():
    # brief test; the fact quote 'Yes.' of the brief is shorter than MIN_QUOTE_CHARS (controller ruling 2)
    texts = {'b1-002': 'He said “never”.', 'b1-001': 'Yes, he answered at once.'}
    assert quotes_ok(Finding('b1-002', 'He said "never".', 'b1-001', 'Yes, he answered at once.', 'knowledge', '',
                             False), texts)


def test_fact_quote_must_be_in_the_fact_scene():
    texts = {'b1-001': SCAR, 'b1-002': SMOOTH}
    assert quotes_ok(Finding('b1-002', SMOOTH, 'b1-001', SCAR, 'traits', '', False), texts)
    assert not quotes_ok(Finding('b1-002', SMOOTH, 'b1-002', SCAR, 'traits', '', False), texts)


def test_fact_place_may_be_earlier_in_the_same_scene():
    texts = {'b1-002': SCAR + ' Later: ' + SMOOTH}
    assert quotes_ok(Finding('b1-002', SMOOTH, 'b1-002', SCAR, 'traits', '', False), texts)


@pytest.mark.parametrize('error, fact', [('', SCAR), ('  ', SCAR), (SMOOTH, ''), (SMOOTH, ' \t ')])
def test_empty_quotes_are_not_ok(error, fact):
    texts = {'b1-001': SCAR, 'b1-002': SMOOTH}
    assert quotes_ok(Finding('b1-002', error, 'b1-001', fact, 'traits', '', False), texts, frozenset({('b1-001', SCAR)})) is False


@pytest.mark.parametrize('error, fact, ok', [
    ('smooth and clea', SCAR, True),           # 15 characters: enough
    ('smooth and cle', SCAR, False),           # 14: trivial substring
    (SMOOTH, 'a scar on his c', True),
    (SMOOTH, 'scar on   his c', False),         # 14 after whitespace normalization
])
def test_short_quotes_are_not_ok(error, fact, ok):
    texts = {'b1-001': SCAR, 'b1-002': SMOOTH}
    assert quotes_ok(Finding('b1-002', error, 'b1-001', fact, 'traits', '', False), texts, frozenset({('b1-001', SCAR)})) is ok


def test_unknown_fact_scene_is_not_ok_without_error():
    texts = {'b1-002': SMOOTH}
    assert quotes_ok(Finding('b1-002', SMOOTH, 'b1:start', SCAR, 'traits', '', False), texts) is False
    assert quotes_ok(Finding('b9-001', SMOOTH, 'b1-001', SCAR, 'traits', '', False), texts,
                     frozenset({('b1-001', SCAR)})) is False


def test_fact_quote_may_come_from_a_memory_record():
    texts = {'b1-002': SMOOTH}
    f = Finding('b1-002', SMOOTH, 'b1:start', 'a  scar on the “cheek”', 'traits', '', False)
    assert quotes_ok(f, texts) is False
    assert quotes_ok(f, texts, frozenset({('b1:start', 'He had a mole.')})) is False
    assert quotes_ok(f, texts, frozenset({('b1:start', 'He had a scar on the "cheek".')}))


def test_memory_fact_with_a_wrong_fact_scene_is_not_ok():
    texts = {'b1-002': SMOOTH}
    record = frozenset({('b1-001', SCAR)})
    assert quotes_ok(Finding('b1-002', SMOOTH, 'b9-999', SCAR, 'traits', '', False), texts, record) is False
    assert quotes_ok(Finding('b1-002', SMOOTH, 'b1:start', SCAR, 'traits', '', False), texts, record) is False
    assert quotes_ok(Finding('b1-002', SMOOTH, 'b1-001', SCAR, 'traits', '', False), texts, record) is True


def test_fact_from_a_later_scene_is_not_ok():
    texts = {'b1-001': SMOOTH, 'b1-002': SCAR}
    order = {'b1-001': 0, 'b1-002': 1}
    f = Finding('b1-001', SMOOTH, 'b1-002', SCAR, 'traits', '', False)
    assert quotes_ok(f, texts, order=order) is False
    assert quotes_ok(f, texts) is True  # no order given (K0): the order rule is skipped
    assert quotes_ok(Finding('b1-002', SCAR, 'b1-001', SMOOTH, 'traits', '', False), texts, order=order) is True
    # a scene missing from the order map is not an allowed fact place
    assert quotes_ok(Finding('b1-002', SCAR, 'b1-001', SMOOTH, 'traits', '', False), texts,
                     order={'b1-002': 1}) is False


def test_same_scene_self_citation_is_not_ok():
    texts = {'b1-002': SCAR + ' Later: ' + SMOOTH}
    assert quotes_ok(Finding('b1-002', SMOOTH, 'b1-002', SMOOTH, 'traits', '', False), texts) is False
    assert quotes_ok(Finding('b1-002', SMOOTH, 'b1-002', ' His  cheek was smooth and clean. ', 'traits', '', False),
                     texts) is False


def test_same_scene_fact_after_the_error_is_not_ok():
    texts = {'b1-002': SCAR + ' Later: ' + SMOOTH}
    assert quotes_ok(Finding('b1-002', SCAR, 'b1-002', SMOOTH, 'traits', '', False), texts) is False
    # overlapping quotes are not a fact place before the error either
    assert quotes_ok(Finding('b1-002', 'his cheek. Later: His', 'b1-002', 'a scar on his cheek', 'traits', '', False),
                     texts) is False


def test_memory_quotes_are_scene_quote_pairs():
    from continuity_bench.check import memory_quotes
    memory = ('- Tom has a scar. [claim=mc_1; scene=b1-001; quote=' + json.dumps('He said "no"; then left.') + ']\n'
              '- Tom is tall. [claim=mc_2; scene=b1:start; quote="Tom was tall."]\n'
              '- Author note. [claim=mc_3; scene=b1-002; quote=none (author record)]')
    assert memory_quotes(memory) == frozenset({('b1-001', 'He said "no"; then left.'), ('b1:start', 'Tom was tall.')})


def test_error_quote_is_never_taken_from_memory():
    texts = {'b1-002': SMOOTH}
    f = Finding('b1-002', SCAR, 'b1-001', SCAR, 'traits', '', False)
    assert quotes_ok(f, texts, frozenset({SCAR})) is False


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
    # the first scene has no memory before it, but may contradict itself: it is checked too
    assert [r['label'] for r in fake_transport.requests] == [f'check:K4:{prompt_id()}:{s.id}:r1' for s in scenes]
    assert TEXTS[0] in fake_transport.requests[0]['user']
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
    answers = iter(['not json'] + [json.dumps({'findings': []})] * 3)

    class Flaky(FakeTransport):
        def call(self, stage, system, user, schema, label, *, fragments=None, salt='', settings=None):
            super().call(stage, system, user, schema, label, salt=salt)
            return next(answers)

    transport = Flaky()
    run_check(scenes, built, 'K1', transport, repeat=3)
    salts = [r['salt'] for r in transport.requests]
    assert len(salts) == 4 and salts[0] != salts[1] and all(s.startswith('repeat3') for s in salts)


@pytest.mark.parametrize('config', ['K1', 'K4'])
def test_a_fact_quote_of_a_memory_record_given_as_input_is_accepted(scenes, built, config, monkeypatch):
    def findings(user):
        if TEXTS[2] not in user:
            return []
        return [{'error_quote': 'his smooth, unmarked cheek', 'fact_scene': 'b1:start',
                 'fact_quote': 'a long scar on his left cheek', 'type': 'traits', 'explanation': ''},
                {'error_quote': 'his smooth, unmarked cheek', 'fact_scene': 'b9-999',
                 'fact_quote': 'a long scar on his left cheek', 'type': 'traits', 'explanation': ''}]

    import continuity_bench.check as check
    real = check.check_input

    def inherited(scene, built, config, char_budget, *, flags=None):
        text, ids = real(scene, built, config, char_budget, flags=flags)
        return text.replace('scene=b1-001;', 'scene=b1:start;'), ids  # a record inherited at the book start

    monkeypatch.setattr(check, 'check_input', inherited)
    out = run_check(scenes, built, config, FakeTransport(findings), repeat=1)
    assert [f.quotes_ok for f in out] == [True, False]


def test_run_check_rejects_a_fact_from_a_later_scene(scenes, built):
    def findings(user):
        if 'id: b1-001' not in user:
            return []
        return [{'error_quote': 'a long scar on his left cheek', 'fact_scene': 'b1-003',
                 'fact_quote': 'his smooth, unmarked cheek', 'type': 'traits', 'explanation': ''}]

    out = run_check(scenes, built, 'K1', FakeTransport(findings), repeat=1)
    assert [f.quotes_ok for f in out] == [False]


def test_a_scene_with_empty_memory_is_still_checked(fake_transport, scenes, built):
    run_check(scenes[:1], built, 'K1', fake_transport, repeat=1)
    assert fake_transport.calls == 1


def test_inputs_log_records_claim_ids_flags_and_lengths(fake_transport, scenes, built):
    from continuity_bench.selection import check_input
    log = {}
    run_check(scenes, built, 'K4', fake_transport, repeat=1, inputs_log=log)
    assert list(log) == [s.id for s in scenes]
    for item in scenes:
        text, ids = check_input(item, built, 'K4', None)
        assert log[item.id] == {'claim_ids': ids, 'flags': [], 'memory_chars': len(text), 'char_budget': None}
    assert log['b1-001']['claim_ids'] == [] and len(log['b1-003']['claim_ids']) == 2


def test_inputs_log_carries_core_overflow(fake_transport, scenes, built, monkeypatch):
    import continuity_bench.check as check

    def overflowing(scene, built, config, char_budget, *, flags=None):
        flags.append('core_overflow')
        return 'memory', ['mc_x']

    monkeypatch.setattr(check, 'check_input', overflowing)
    log = {}
    run_check(scenes[1:2], built, 'K1', fake_transport, repeat=1, char_budget=10, inputs_log=log)
    assert log == {'b1-002': {'claim_ids': ['mc_x'], 'flags': ['core_overflow'], 'memory_chars': 6, 'char_budget': 10}}
