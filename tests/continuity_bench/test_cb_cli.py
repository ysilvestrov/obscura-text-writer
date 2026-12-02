"""Task 9: the CLI of the continuity stand (plan, paid run, report, held-out gate). Fake client only, tmp ROOT."""
import hashlib
import json
import re
from types import SimpleNamespace
from decimal import Decimal

import pytest

from continuity_bench import mirror, run
from continuity_bench.inputs import BuiltSeries
from continuity_bench.ledger import Ledger

from storygen.memory.journal import MemoryEvent, MemoryJournal, stable_id

FILLER = ' '.join(f'The {w} day went on as quietly as the one before it.' for w in
                  ('first', 'second', 'third', 'fourth', 'fifth', 'sixth', 'seventh', 'eighth'))
SCAR = 'Tom Brown had a long white scar across his left cheek, from the war.'
HOME = 'He lived at the mill by the river with his sister Mary.'
BOOKS = {
    'b1': [('Arrival', f'{SCAR} {HOME}'),
           ('The Mill', 'Mary baked bread every morning in the old stone oven.'),
           ('Rain', 'Tom touched his cheek, thinking about the long road ahead of him.')],
    'b2': [('Return', 'Tom came back to the valley after a whole year away.'),
           ('Visit', 'Mary waved from the doorway of the mill.'),
           ('Night', 'The stars came out over the quiet water of the river.')],
}
PATCHES = [
    {'id': 't01', 'book': 'b1', 'before': 'Tom touched his cheek, thinking about the long road ahead of him.',
     'after': 'Tom touched his smooth, unmarked cheek, thinking about the long road ahead.', 'type': 'traits',
     'scope': 'within', 'fact_book': 'b1', 'fact_quote': SCAR, 'note': 'scar'},
    {'id': 't02', 'book': 'b2', 'before': 'Mary waved from the doorway of the mill.',
     'after': 'Mary, who had never once seen the mill, waved from its doorway.', 'type': 'knowledge',
     'scope': 'between', 'fact_book': 'b1', 'fact_quote': HOME, 'note': 'mill'},
]
BUILDS = []
PLAN_SCHEMA = {'type': 'object', 'properties': {'plan': {'type': 'string'}}, 'required': ['plan'],
               'additionalProperties': False}
HIT = 'Tom touched his smooth, unmarked cheek'


def book_text(key):
    chapters = '\n\n'.join(f'Chapter {i}. {title}\n\n{line} {FILLER}\n\n{FILLER} Closing words of {key} chapter {i}.'
                           for i, (title, line) in enumerate(BOOKS[key], start=1))
    return f'Header\n*** START OF THE PROJECT GUTENBERG EBOOK {key} ***\n\n{chapters}\n\n*** END OF THE PROJECT GUTENBERG EBOOK {key} ***\n'


def write_set(base, manifest_name, patches_name, root):
    base.mkdir(parents=True, exist_ok=True)
    (root / 'texts').mkdir(parents=True, exist_ok=True)
    items = []
    for order, key in enumerate(BOOKS, start=1):
        raw = book_text(key).encode('utf-8')
        (root / 'texts' / f'{key}.txt').write_bytes(raw)
        items.append({'key': key, 'title': key, 'url': 'http://invalid.invalid', 'sha256': hashlib.sha256(raw).hexdigest(),
                      'order': order})
    (base / manifest_name).write_text(json.dumps({'series': {'s': items}}), encoding='utf-8')
    (base / 'cast-s.json').write_text(json.dumps({'characters': [{'name': 'Tom Brown', 'aliases': ['Tom']}]}),
                                     encoding='utf-8')
    (base / 'bible-s.md').write_text('Tom Brown lives at the mill.', encoding='utf-8')
    (base / patches_name).write_text('\n'.join(json.dumps(p) for p in PATCHES), encoding='utf-8')


@pytest.fixture
def root(tmp_path, monkeypatch):
    root = tmp_path / 'root'  # the same folder conftest gives transport.ROOT and inputs.ROOT
    monkeypatch.setattr(run, 'ROOT', root)
    dev = tmp_path / 'dev'
    monkeypatch.setattr(run, 'DEV_DIR', dev)
    write_set(dev, 'manifest.json', 'patches-dev.jsonl', root)
    write_set(root / 'heldout', 'manifest-heldout.json', 'patches-heldout.jsonl', root)
    BUILDS.clear()
    builds = BUILDS

    def fake_build(scenes, books, config, transport, *, cast, bible, patches):
        builds.append(config)
        for s in scenes:  # one paid call per scene, so build costs (and their cache hits) are exercised
            transport.call('scene_plan', 'S', s.text, PLAN_SCHEMA, f'fakebuild:{s.id}')
        journals = {}
        for book in books:
            events, sources = [], []
            for s in (x for x in scenes if x.book == book.key):
                quote = s.text.split('.')[0] + '.'
                claim = stable_id('mc_', ['facts', quote, s.id, ''])
                events = events + [MemoryEvent(event_id=stable_id('me_', ['add', claim]), claim_id=claim,
                                               operation='add', category='facts', text=quote,
                                               source_version_id=mirror.prose_version_id(s), quote=quote)]
                sources = sources + [mirror.prose_version_id(s)]
                journals[s.id] = MemoryJournal(schema_version=4, source_prose_ids=list(sources), events=list(events))
        return BuiltSeries(journals, None, None, None, {'memory_calls': 0})

    monkeypatch.setattr(run, 'build_series', fake_build)

    return root


class FakeClient:
    """The product client of Transport: answers the check, K0 and judge stages; costs 1000/200 tokens per call."""

    def __init__(self, dup=False):
        self.dup = dup
        self.calls = 0
        self.stages = []

    def complete(self, settings, body, accounting, stage):
        self.calls += 1
        self.stages.append(stage)
        dumped = json.dumps(body, ensure_ascii=False)
        usage = {'prompt_tokens': 1000, 'completion_tokens': 200}
        if stage == 'scene_plan':
            return json.dumps({'plan': 'p'}), 'stop', usage, None
        if stage == 'continuity_judge':
            return json.dumps({'basket': 'no_conflict', 'reason': 'r'}), 'stop', usage, None
        findings = []
        if HIT in dumped:
            findings.append({'error_quote': HIT, 'fact_scene': 'b1-001', 'fact_quote': SCAR, 'type': 'traits',
                             'explanation': 'the scar vanished'})
        found = re.search(r'SCENE TO CHECK \(id: ([\w-]+)\)', dumped)
        if found:  # one honest unmatched finding per scene (for the judge) and one fabricated
            scene = found.group(1)
            honest = {'error_quote': f'Closing words of {scene[:2]} chapter {int(scene[-3:])}',
                      'fact_scene': scene, 'fact_quote': 'The first day went on as quietly',
                      'type': 'chronology', 'explanation': 'days'}
            findings += [honest, dict(honest)] if self.dup else [honest]
            findings.append({'error_quote': 'A sentence that is nowhere in the book at all', 'fact_scene': scene,
                             'fact_quote': 'Another sentence that is nowhere either', 'type': 'state',
                             'explanation': 'made up'})
        return json.dumps({'findings': findings}), 'stop', usage, None


def _paid(args, client):
    return run.main(args + ['--model', 'claude-haiku-5-5'], client=client)


def test_plan_does_not_call_the_model(root, monkeypatch, capsys):
    def boom(*a, **k):
        raise AssertionError('no transport in --plan')
    monkeypatch.setattr(run, 'Transport', boom)
    monkeypatch.setattr(run, 'Metered', boom)
    assert run.main(['--plan', '--set', 'dev', '--configs', 'K0,K1,K2,K3,K4', '--repeats', '3']) == 0
    out = capsys.readouterr().out
    assert 'assumption' in out and 'remaining' in out and 'Patches in scope: 2' in out
    for part in ('build K1 control', 'check K1 control r1', 'check K4 patched r3', 'k0 K0 patched r3', 'judge',
                 'shares K1 requests', 'shares K2 requests', 'scene_plan', 'character_extract', 'thinking'):
        assert part in out
    assert BUILDS == []


def test_subset_drops_unreachable_patches(root, monkeypatch):
    monkeypatch.setitem(run.SUBSETS, 'first-40k', 1)  # the first scene only
    corpus = run.load_corpus('dev', 'first-40k')
    assert len(corpus.patched) == 1 and corpus.patches == [] and corpus.dropped_patches == 2


def test_paid_refuses_over_remaining_before_any_call(root, capsys):
    Ledger(root / 'spend.json').record('earlier', 'claude-haiku-5-5', 0, 0, run.CAP_USD - Decimal('0.00001'))
    client = FakeClient()
    assert _paid(['--paid', '--set', 'dev', '--configs', 'K0,K1', '--label', 'x'], client) == 3
    assert client.calls == 0 and BUILDS == []
    assert 'refused before any model call' in capsys.readouterr().err
    assert not (root / 'runs' / 'x' / 'results.json').exists()


def test_heldout_needs_the_gate(root):
    client = FakeClient()
    assert _paid(['--paid', '--set', 'heldout', '--configs', 'K1'], client) == 2
    assert _paid(['--gate', '--set', 'heldout', '--configs', 'K1', '--repeats', '1', '--label', 'g'], client) == 2
    assert client.calls == 0 and not run.gate_marker().exists()


def test_paid_run_writes_results_review_and_a_report_without_scene_text(root, capsys):
    client = FakeClient()
    assert _paid(['--paid', '--set', 'dev', '--configs', 'K0,K1', '--repeats', '2', '--label', 'dev1'], client) == 0
    out_dir = root / 'runs' / 'dev1'
    results = json.loads((out_dir / 'results.json').read_text(encoding='utf-8'))
    assert results['meta']['complete'] and {r['key'] for r in results['runs']} == {
        'K1/r1/patched', 'K1/r2/patched', 'K1/r1/control', 'K0/r1/patched', 'K0/r2/patched'}
    k1 = next(r for r in results['runs'] if r['key'] == 'K1/r1/patched')
    assert k1['diagnostics']['t01'] == 0 and k1['diagnostics']['t02'] in (1, 2, 3)
    assert set(results['metrics']) == {'K1', 'K0'} and results['metrics']['K1'][0]['recall'] == 0.5
    assert results['metrics']['K1'][0]['usd'] > 0 and results['costs']['judge:all:all:r0']['usd'] != '0'
    assert (out_dir / 'review.csv').exists()
    capsys.readouterr()
    assert run.main(['--report', 'dev1']) == 0
    report = capsys.readouterr().out
    assert 'recall' in report and 'PASS' in report and 'FAIL' in report and 'K0 gain within' in report
    assert 'GATE RESULT NOT VALID' in report
    assert 'patch echoes 0' in report and _row(report, 'patch_echo')
    assert 'patch_id' in (out_dir / 'review.csv').read_text(encoding='utf-8').splitlines()[0]
    lines = [line for key in BOOKS for line in re.split(r'(?<=\.)\s+|\n', book_text(key)) if len(line) > 15]
    lines += [HIT, SCAR, 'the scar vanished', 'Closing words', 'nowhere']
    lines += [p[k] for p in PATCHES for k in ('before', 'after', 'note')]
    leaked = [line for line in lines if line in report]
    assert not leaked


def test_report_applies_human_baskets(root, capsys):
    client = FakeClient()
    assert _paid(['--paid', '--set', 'dev', '--configs', 'K1', '--label', 'dev2'], client) == 0
    review = root / 'runs' / 'dev2' / 'review.csv'
    import csv
    with review.open(encoding='utf-8', newline='') as handle:
        rows = list(csv.DictReader(handle))
    assert rows
    for row in rows:
        row['human_basket'] = 'original'
    with review.open('w', encoding='utf-8', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    capsys.readouterr()
    assert run.main(['--report', 'dev2']) == 0
    out = capsys.readouterr().out
    assert f'human rows {len(rows)}' in out and 'FULL REVIEW NEEDED' in out
    # a rerun of the same label resumes from the caches and keeps the human review
    calls = client.calls
    assert _paid(['--paid', '--set', 'dev', '--configs', 'K1', '--label', 'dev2'], client) == 0
    assert client.calls == calls and 'original' in review.read_text(encoding='utf-8')


def test_gate_marker_refuses_another_hash_and_resumes_the_same(root, capsys):
    client = FakeClient()
    assert _paid(['--paid', '--set', 'dev', '--configs', 'K1', '--label', 'dev3'], client) == 0
    gate = ['--gate', '--set', 'heldout', '--configs', 'K1', '--repeats', '3', '--label', 'g1']
    before = client.calls
    assert _paid(gate, client) == 0
    marker = json.loads(run.gate_marker().read_text(encoding='utf-8'))
    assert marker['label'] == 'g1' and len(marker['hash']) == 64
    assert {'configs', 'check_prompt', 'judge_prompt', 'k0_prompt', 'model', 'effort', 'patches_sha256', 'code'} <= set(marker['identity'])
    paid = client.calls
    spent = Ledger(root / 'spend.json').spent()
    assert paid > before
    assert _paid(gate, client) == 0  # identical hash: resumed from the caches, nothing re-spent
    assert client.calls == paid and Ledger(root / 'spend.json').spent() == spent
    results = json.loads((root / 'runs' / 'g1' / 'results.json').read_text(encoding='utf-8'))
    assert results['metrics']['K1'][0]['usd'] > 0  # memoized cost, not the $0 of cache hits
    capsys.readouterr()
    assert run.main(gate + ['--effort', 'high'], client=client) == 2
    err = capsys.readouterr().err
    assert "already used by run 'g1'" in err
    assert client.calls == paid


def test_gate_needs_a_dev_run_with_the_same_code(root, capsys):
    client = FakeClient()
    gate = ['--gate', '--set', 'heldout', '--configs', 'K1', '--repeats', '3', '--label', 'g2']
    assert _paid(gate, client) == 2
    assert 'on dev with the same code and prompts first' in capsys.readouterr().err
    assert client.calls == 0 and not run.gate_marker().exists()


def _rows(review):
    import csv
    with review.open(encoding='utf-8', newline='') as handle:
        return list(csv.DictReader(handle))


def _write_rows(review, rows):
    import csv
    with review.open('w', encoding='utf-8', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _row(report, key):
    return next(line for line in report.splitlines() if line.startswith(key + ' '))


def test_partly_filled_review_is_imported_and_not_valid_for_the_gate(root, capsys):
    assert _paid(['--paid', '--set', 'dev', '--configs', 'K1', '--label', 'part'], FakeClient()) == 0
    review = root / 'runs' / 'part' / 'review.csv'
    rows = _rows(review)
    assert len(rows) >= 2
    for row in rows[:-1]:
        row['human_basket'] = row['judge_basket']
    _write_rows(review, rows)
    capsys.readouterr()
    assert run.main(['--report', 'part']) == 0
    out = capsys.readouterr().out
    assert 'unreviewed 1' in out and 'GATE RESULT NOT VALID' in out
    assert _row(out, 'review_complete').endswith('FAIL')
    rows[-1]['human_basket'] = rows[-1]['judge_basket']
    _write_rows(review, rows)
    assert run.main(['--report', 'part']) == 0
    out = capsys.readouterr().out
    assert 'unreviewed 0' in out and _row(out, 'review_complete').endswith('PASS')


def test_human_undoes_a_rule_duplicate(root, capsys):
    assert _paid(['--paid', '--set', 'dev', '--configs', 'K1', '--label', 'dup'], FakeClient(dup=True)) == 0
    results = json.loads((root / 'runs' / 'dup' / 'results.json').read_text(encoding='utf-8'))
    run1 = next(r for r in results['runs'] if r['key'] == 'K1/r1/patched')
    assert run1['classified']['duplicates'] and run1['classified']['duplicate_of']
    review = root / 'runs' / 'dup' / 'review.csv'
    rows = _rows(review)
    dups = [row for row in rows if row['judge_basket'] == 'duplicate']
    assert dups  # every rule duplicate goes to the human
    capsys.readouterr()
    assert run.main(['--report', 'dup']) == 0
    before = float(_row(capsys.readouterr().out, 'rule_duplicates').split()[1])
    for row in rows:
        row['human_basket'] = 'no_conflict'  # the duplicates become separate findings
    _write_rows(review, rows)
    assert run.main(['--report', 'dup']) == 0
    out = capsys.readouterr().out
    assert before > 0 and float(_row(out, 'rule_duplicates').split()[1]) == 0
    assert _row(out, 'review_complete').endswith('PASS')


def test_k4_build_reusing_k1_requests_costs_the_same(root):
    assert _paid(['--paid', '--set', 'dev', '--configs', 'K1,K4', '--label', 'k14'], FakeClient()) == 0
    results = json.loads((root / 'runs' / 'k14' / 'results.json').read_text(encoding='utf-8'))
    k1, k4 = (Decimal(results['costs'][f'build:{c}:patched:r0']['usd']) for c in ('K1', 'K4'))
    assert k1 > 0 and k4 == k1  # cache hits at their original cost, the partner not added on top
    usd = {r['config']: r['usd'] for r in results['runs'] if r['key'].endswith('/r1/patched')}
    assert usd['K4'] == usd['K1']


def test_head_each_subset_keeps_both_books(root):
    corpus = run.load_corpus('dev', 'head-1k-each')
    assert {s.book for s in corpus.patched} == {'b1', 'b2'}
    assert {p.scope for p in corpus.patches} == {'within', 'between'}
    import argparse
    with pytest.raises(argparse.ArgumentTypeError):
        run.subset_arg('head-k-each')


def test_char_budget_defaults_to_the_product_auditor_limit(root, capsys):
    from storygen.generation.auditor_settings import resolve_auditor  # noqa: F401 - the product source of the figure
    product = run.product_char_budget('claude-haiku-5-5', None)
    assert product == run.product_auditor_role('claude-haiku-5-5', None).max_input_chars > 0
    assert run.main(['--plan', '--set', 'dev', '--configs', 'K1', '--model', 'claude-haiku-5-5']) == 0
    out = capsys.readouterr().out
    assert f'Char budget {product}: product auditor max_input_chars' in out
    assert 'Patches in scope: 2 (within 1, between 1; knowledge 1, traits 1)' in out
    assert _paid(['--paid', '--set', 'dev', '--configs', 'K0,K1', '--label', 'cb'], FakeClient()) == 0
    results = json.loads((root / 'runs' / 'cb' / 'results.json').read_text(encoding='utf-8'))
    assert results['meta']['char_budget'] == product and results['meta']['identity']['char_budget'] == product
    capsys.readouterr()
    assert run.main(['--report', 'cb']) == 0
    assert 'K0: no control' in capsys.readouterr().out
    assert _paid(['--paid', '--set', 'dev', '--configs', 'K1', '--char-budget', '5000', '--label', 'cb2'],
                 FakeClient()) == 0
    results = json.loads((root / 'runs' / 'cb2' / 'results.json').read_text(encoding='utf-8'))
    assert results['meta']['char_budget'] == 5000


def _args(**kw):
    from types import SimpleNamespace
    base = dict(model='claude-haiku-5-5', effort=None, char_budget=80000, configs=['K1'], repeats=3)
    return SimpleNamespace(**{**base, **kw})


def test_build_prompt_text_is_in_the_gate_hash(root, monkeypatch):
    corpus = run.load_corpus('heldout', None)
    before = run.identity(_args(), corpus)
    original = run.role_prompt
    monkeypatch.setattr(run, 'role_prompt', lambda *a, **k: original(*a, **k) + ' edited in place')
    after = run.identity(_args(), corpus)
    assert after['hash'] != before['hash'] and after['build_hash'] != before['build_hash']
    assert after['items']['build_prompts'] != before['items']['build_prompts']


def test_marker_exists_at_the_first_paid_call(root):
    # the dev run on another model: the gate's calls then miss the cache and are paid
    assert run.main(['--paid', '--set', 'dev', '--configs', 'K1', '--label', 'devm'], client=FakeClient()) == 0

    class Watch(FakeClient):
        def complete(self, settings, body, accounting, stage):
            assert run.gate_marker().exists(), 'paid call before the gate marker'
            return super().complete(settings, body, accounting, stage)

    client = Watch()
    assert _paid(['--gate', '--set', 'heldout', '--configs', 'K1', '--repeats', '3', '--label', 'gm'], client) == 0
    assert client.calls > 0
    assert json.loads(run.gate_marker().read_text(encoding='utf-8'))['label'] == 'gm'
    assert not run.gate_marker().with_name('GATE_USED.tmp').exists()


def test_corrupt_marker_refuses(root, capsys):
    run.gate_marker().write_text('{broken', encoding='utf-8')
    client = FakeClient()
    assert _paid(['--gate', '--set', 'heldout', '--configs', 'K1', '--repeats', '3', '--label', 'gc'], client) == 2
    assert 'corrupt' in capsys.readouterr().err and client.calls == 0


def test_budget_stop_mid_run_is_a_clean_refusal(root, capsys):
    class Expensive(FakeClient):
        def complete(self, settings, body, accounting, stage):
            text, finish, usage, error = super().complete(settings, body, accounting, stage)
            if self.calls == 3:
                usage = {'prompt_tokens': 10**9, 'completion_tokens': 0}  # $100 at the Haiku input price
            return text, finish, usage, error

    client = Expensive()
    assert _paid(['--paid', '--set', 'dev', '--configs', 'K1', '--label', 'stop'], client) == 3
    err = capsys.readouterr().err
    assert 'partial run stopped by the budget guard' in err and 'resume with --label stop' in err
    assert 'Traceback' not in err and client.calls == 3
    partial = json.loads((root / 'runs' / 'stop' / 'partial.json').read_text(encoding='utf-8'))
    assert partial['complete'] is False and partial['stopped_in']
    assert not (root / 'runs' / 'stop' / 'results.json').exists()


def test_cache_hit_without_recorded_cost_is_unknown_not_free(root, capsys):
    assert _paid(['--paid', '--set', 'dev', '--configs', 'K0,K1', '--label', 'first'], FakeClient()) == 0
    (root / 'call-costs.jsonl').unlink()  # answers cached before costs were recorded
    (root / 'phase-costs.json').unlink(missing_ok=True)
    client = FakeClient()
    assert _paid(['--paid', '--set', 'dev', '--configs', 'K0,K1', '--label', 'second'], client) == 0
    assert client.calls == 0
    results = json.loads((root / 'runs' / 'second' / 'results.json').read_text(encoding='utf-8'))
    patched = [r for r in results['runs'] if r['arm'] == 'patched']
    assert patched and all(r['usd'] is None for r in patched)
    assert results['costs']['check:K1:patched:r1']['source'] == 'unknown'
    capsys.readouterr()
    assert run.main(['--report', 'second']) == 0
    out = capsys.readouterr().out
    assert 'Cost unknown' in out and _row(out, 'usd_per_10k').split()[1] == '-'


def test_heldout_plan_prints_only_the_patch_count(root, capsys):
    assert run.main(['--plan', '--set', 'heldout', '--configs', 'K1', '--repeats', '3']) == 0
    out = capsys.readouterr().out
    line = next(x for x in out.splitlines() if x.startswith('Patches in scope'))
    assert line == 'Patches in scope: 2'


def test_measured_means_from_a_subset_run_are_labelled(root, capsys):
    assert _paid(['--paid', '--set', 'dev', '--configs', 'K1', '--subset', 'head-1k-each', '--label', 'sub'],
                 FakeClient()) == 0
    capsys.readouterr()
    assert run.main(['--plan', '--set', 'dev', '--configs', 'K1', '--model', 'claude-haiku-5-5']) == 0
    out = capsys.readouterr().out
    assert 'from subset head-1k-each: may underestimate' in out and 'upper bound only with assumptions' in out


def test_plan_prices_each_call_at_its_own_tier(root, monkeypatch):
    """Final review I3: a single K0 request above 100K prompt tokens is priced at the Haiku long rate; a check line
    whose calls are each below 100K stays at the short rate even when their total is above it."""
    from continuity_bench.ledger import PRICES
    monkeypatch.setattr(run, 'TOKENS_PER_WORD', 200)  # a tiny corpus with book-sized prompts
    corpus = run.load_corpus('dev', None)
    lines = run.plan(_args(configs=['K0', 'K1'], repeats=1, char_budget=None), corpus)
    haiku = PRICES['claude-haiku-5-5']
    k0 = next(line for line in lines if line.stage == 'k0_check')
    assert k0.calls == 1 and k0.prompt > 100_000
    assert k0.usd == haiku.cost(int(k0.prompt), int(k0.out)) > PRICES['claude-haiku-5-5'].cost(100_000, int(k0.out)) * 4
    check = next(line for line in lines if line.stage == 'continuity_check')
    assert check.prompt > 100_000 and check.prompt / check.calls < 100_000
    flat = (Decimal(int(check.prompt)) * haiku.input_per_m + Decimal(int(check.out)) * haiku.output_per_m) / 10**6
    assert abs(check.usd - flat) < Decimal('0.0001')  # short rate per call, not the long rate on the line total
    assert check.usd < haiku.cost(int(check.prompt), int(check.out))


class EchoClient(FakeClient):
    """Adds a patch echo: in the patched chapter, later unchanged words contradicted by the planted text of t01."""

    def complete(self, settings, body, accounting, stage):
        text, finish, usage, error = super().complete(settings, body, accounting, stage)
        dumped = json.dumps(body, ensure_ascii=False)
        if stage == 'continuity_check' and HIT in dumped and 'SCENE TO CHECK (id: b1-003)' in dumped:
            data = json.loads(text)
            data['findings'].append({'error_quote': 'Closing words of b1 chapter 3', 'fact_scene': 'b1-003',
                                     'fact_quote': HIT, 'type': 'traits', 'explanation': 'echo of the planted text'})
            text = json.dumps(data)
        return text, finish, usage, error


def test_patch_echo_goes_through_results_review_and_report(root, capsys):
    """Final review I2 end to end: the echo is stored, sampled for the human with its patch id, confirmed by the
    human, counted in the report; a human `original` for it, or `patch_echo` for another row, is a clean refusal."""
    assert _paid(['--paid', '--set', 'dev', '--configs', 'K1', '--label', 'echo'], EchoClient()) == 0
    results = json.loads((root / 'runs' / 'echo' / 'results.json').read_text(encoding='utf-8'))
    run1 = next(r for r in results['runs'] if r['key'] == 'K1/r1/patched')
    assert list(run1['classified']['echo'].values()) == ['t01']
    review = root / 'runs' / 'echo' / 'review.csv'
    rows = _rows(review)
    echo = [row for row in rows if row['judge_basket'] == 'patch_echo']
    assert len(echo) == 1 and echo[0]['patch_id'] == 't01'
    assert all(row['patch_id'] == '' for row in rows if row is not echo[0])
    for row in rows:
        row['human_basket'] = row['judge_basket']
    _write_rows(review, rows)
    capsys.readouterr()
    assert run.main(['--report', 'echo']) == 0
    out = capsys.readouterr().out
    assert 'patch echoes 1' in out and 'unreviewed 0' in out and _row(out, 'review_complete').endswith('PASS')
    assert float(_row(out, 'patch_echo').split()[1]) == 1.0
    echo[0]['human_basket'] = 'original'
    _write_rows(review, rows)
    assert run.main(['--report', 'echo']) == 2
    assert 'never an original' in capsys.readouterr().err
    echo[0]['human_basket'] = 'patch_echo'
    other = next(row for row in rows if row is not echo[0])
    other['human_basket'] = 'patch_echo'
    _write_rows(review, rows)
    assert run.main(['--report', 'echo']) == 2
    err = capsys.readouterr().err
    assert 'rule basket' in err and 'Traceback' not in err


# ---------------------------------------------------------------- K1f: pass model, experiment cap (spec 2026-11-30)

PASS_SEEN = []


@pytest.fixture
def k1f_build(root, monkeypatch):
    """The fake build plus one call of the pass transport per scene for K1f."""
    PASS_SEEN.clear()
    inner = run.build_series

    def fake(scenes, books, config, transport, *, cast, bible, patches, pass_transport=None):
        if config == 'K1f':
            PASS_SEEN.append((pass_transport.model, pass_transport.effort, pass_transport.ledger is transport.ledger))
            for s in scenes:
                pass_transport.call('scene_plan', 'P', s.text, PLAN_SCHEMA, f'fakepass:{s.id}')
        return inner(scenes, books, config, transport, cast=cast, bible=bible, patches=patches)

    monkeypatch.setattr(run, 'build_series', fake)
    return root


K1F = ['--configs', 'K1,K1f', '--pass-model', 'claude-sonnet-5-5', '--pass-effort', 'medium']


def test_k1f_refused_without_pass_model(root, capsys):
    assert run.main(['--plan', '--set', 'dev', '--configs', 'K1,K1f']) == 2
    assert '--pass-model' in capsys.readouterr().err


def test_plan_has_pass_line(root, capsys):
    assert run.main(['--plan', '--set', 'dev', '--model', 'claude-haiku-5-5'] + K1F) == 0
    out = capsys.readouterr().out
    assert 'memory_pass' in out and 'claude-sonnet-5-5' in out


def test_k1f_paid_run_uses_pass_transport_on_the_shared_ledger(k1f_build, capsys):
    client = FakeClient()
    assert _paid(['--paid', '--set', 'dev', '--label', 'k1f', '--run-cap', '15'] + K1F, client) == 0
    assert PASS_SEEN and all(seen == ('claude-sonnet-5-5', 'medium', True) for seen in PASS_SEEN)
    models = {e['model'] for e in Ledger(k1f_build / 'spend.json').entries()}
    assert 'claude-sonnet-5-5' in models
    ident = json.loads((k1f_build / 'runs' / 'k1f' / 'run.json').read_text(encoding='utf-8'))['identity']
    assert ident['pass_model'] == 'claude-sonnet-5-5' and ident['pass_id'] == '7e947b99ce99'


def test_run_ledger_marker_written_once_and_caps(tmp_path):
    spend = tmp_path / 'spend.json'
    Ledger(spend).record('earlier', 'claude-haiku-5-5', 0, 0, Decimal('10'))
    out = tmp_path / 'runs' / 'x'
    ledger = run.run_ledger(spend, out, Decimal('15'))
    assert ledger.cap == Decimal('25')
    Ledger(spend).record('more', 'claude-haiku-5-5', 0, 0, Decimal('3'))
    assert run.run_ledger(spend, out, Decimal('15')).cap == Decimal('25')  # the marker is not rewritten
    assert run.run_ledger(spend, out, Decimal('100')).cap == run.CAP_USD
    assert run.run_ledger(spend, tmp_path / 'other', None).cap == run.CAP_USD


def test_run_cap_stops_the_pass_call_before_the_client(tmp_path):
    spend = tmp_path / 'spend.json'
    Ledger(spend).record('earlier', 'claude-haiku-5-5', 0, 0, Decimal('10'))
    ledger = run.run_ledger(spend, tmp_path / 'runs' / 'x', Decimal('0'))
    client = FakeClient()
    passer = run.Metered('claude-sonnet-5-5', ledger, tmp_path / 'cache', client, effort='medium',
                         log_path=tmp_path / 'calls.jsonl')
    with pytest.raises(run.BudgetExceeded):
        passer.call('scene_plan', 'P', 'text', PLAN_SCHEMA, 'fakepass:x')
    assert client.calls == 0


def test_paid_refuses_estimate_over_run_cap(k1f_build, capsys):
    client = FakeClient()
    assert _paid(['--paid', '--set', 'dev', '--label', 'tiny', '--run-cap', '0.0000001'] + K1F, client) == 3
    assert client.calls == 0 and 'refused before any model call' in capsys.readouterr().err


def test_k1f_check_uses_char_budget(k1f_build, monkeypatch):
    seen = {}
    inner = run.run_check

    def spy(scenes, built, config, transport, *, repeat, char_budget=None, inputs_log=None):
        seen.setdefault(config, set()).add(char_budget)
        return inner(scenes, built, config, transport, repeat=repeat, char_budget=char_budget, inputs_log=inputs_log)

    monkeypatch.setattr(run, 'run_check', spy)
    assert _paid(['--paid', '--set', 'dev', '--label', 'budget', '--char-budget', '5000'] + K1F, FakeClient()) == 0
    assert seen['K1f'] == {5000} and seen['K1'] == {5000}


def test_results_keep_the_inputs_log_of_each_check_run(root, capsys):
    assert _paid(['--paid', '--set', 'dev', '--configs', 'K1', '--label', 'log'], FakeClient()) == 0
    results = json.loads((root / 'runs' / 'log' / 'results.json').read_text(encoding='utf-8'))
    checks = [r for r in results['runs'] if r['config'] == 'K1']
    assert checks and all(r['inputs_log'] and all('claim_ids' in v for v in r['inputs_log'].values()) for r in checks)


def test_memory_failure_keep_past_reaches_every_build_and_the_identity(root, monkeypatch):
    seen = []
    inner = run.build_series

    def spy(scenes, books, config, transport, *, cast, bible, patches, memory_failure='stop', **kw):
        seen.append((config, memory_failure))
        return inner(scenes, books, config, transport, cast=cast, bible=bible, patches=patches)

    monkeypatch.setattr(run, 'build_series', spy)
    args = ['--paid', '--set', 'dev', '--configs', 'K1,K4', '--label', 'kp', '--memory-failure', 'keep-past']
    assert _paid(args, FakeClient()) == 0
    assert seen and all(policy == 'keep-past' for _, policy in seen)
    ident = json.loads((root / 'runs' / 'kp' / 'run.json').read_text(encoding='utf-8'))['identity']
    assert ident['memory_failure'] == 'keep-past'


def test_memory_failure_default_keeps_the_identity_unchanged(root, capsys):
    assert _paid(['--paid', '--set', 'dev', '--configs', 'K1', '--label', 'st'], FakeClient()) == 0
    ident = json.loads((root / 'runs' / 'st' / 'run.json').read_text(encoding='utf-8'))['identity']
    assert 'memory_failure' not in ident


def test_fact_select_needs_k1f(root, capsys):
    assert run.main(['--plan', '--set', 'dev', '--configs', 'K1', '--fact-select', '40']) == 2
    assert '--fact-select' in capsys.readouterr().err


def test_fact_select_gives_the_k1f_check_the_k1_build_and_enters_the_identity(k1f_build, monkeypatch):
    seen = []
    inner = run.run_check

    def spy(scenes, built, config, transport, *, repeat, char_budget=None, inputs_log=None, fact_select=None):
        seen.append((config, fact_select))
        return inner(scenes, built, config, transport, repeat=repeat, char_budget=char_budget, inputs_log=inputs_log,
                     fact_select=fact_select)

    monkeypatch.setattr(run, 'run_check', spy)
    args = ['--paid', '--set', 'dev', '--label', 'sel', '--configs', 'K1f', '--pass-model', 'claude-sonnet-5-5',
            '--pass-effort', 'medium', '--fact-select', '40']
    assert _paid(args, FakeClient()) == 0
    k1f = [fs for c, fs in seen if c == 'K1f']
    assert k1f and all(fs is not None and fs[0] == 40 and fs[1].journals for fs in k1f)
    ident = json.loads((k1f_build / 'runs' / 'sel' / 'run.json').read_text(encoding='utf-8'))['identity']
    assert ident['fact_select'] == 40
    results = json.loads((k1f_build / 'runs' / 'sel' / 'results.json').read_text(encoding='utf-8'))
    assert not any(key.startswith('K1:') for key in results['build_stats'])  # K1 only lends its records


def test_plan_notes_the_fact_select_check_estimate(root, capsys):
    assert run.main(['--plan', '--set', 'dev', '--model', 'claude-haiku-5-5', '--fact-select', '40'] + K1F) == 0
    assert '--fact-select 40' in capsys.readouterr().out


# ---------------------------------------------------------------- Reviewer model and error-scene mode (spec 2026-11-30-selection-replication)

def test_check_model_prices_only_the_check_calls_on_it(root):
    assert _paid(['--paid', '--set', 'dev', '--configs', 'K1', '--label', 'cm', '--check-model', 'claude-sonnet-5-5'],
                 FakeClient()) == 0
    entries = Ledger(root / 'spend.json').entries()
    checks = {e['model'] for e in entries if e['label'].startswith('check:')}
    others = {e['model'] for e in entries if not e['label'].startswith('check:')}
    assert checks == {'claude-sonnet-5-5'} and others == {'claude-haiku-5-5'}
    ident = json.loads((root / 'runs' / 'cm' / 'run.json').read_text(encoding='utf-8'))['identity']
    assert ident['check_model'] == 'claude-sonnet-5-5'


def test_without_new_flags_the_identity_has_no_check_keys(root):
    assert _paid(['--paid', '--set', 'dev', '--configs', 'K1', '--label', 'plain'], FakeClient()) == 0
    ident = json.loads((root / 'runs' / 'plain' / 'run.json').read_text(encoding='utf-8'))['identity']
    assert not {'check_model', 'check_effort', 'check_scenes', 'control_sample'} & set(ident)


def test_control_sample_takes_every_kth_scene_from_the_first():
    scenes = [SimpleNamespace(id=f's{i}') for i in range(10)]
    assert [s.id for s in run.control_sample(scenes, 4)] == ['s0', 's3', 's6', 's9']
    assert [s.id for s in run.control_sample(scenes, 20)] == [f's{i}' for i in range(10)]
    assert run.control_sample([], 5) == []


def test_check_scenes_errors_checks_error_scenes_and_a_control_sample(root):
    args = ['--paid', '--set', 'dev', '--configs', 'K1', '--label', 'err', '--check-scenes', 'errors', '--control-sample', '1']
    assert _paid(args, FakeClient()) == 0
    results = json.loads((root / 'runs' / 'err' / 'results.json').read_text(encoding='utf-8'))
    corpus = run.load_corpus('dev', None)
    patched = [r for r in results['runs'] if r['arm'] == 'patched']
    control = [r for r in results['runs'] if r['arm'] == 'control']
    assert patched and control
    assert all(set(r['inputs_log']) == {'b1-003', 'b2-002'} for r in patched)  # the scenes t01 and t02 change
    assert all(list(r['inputs_log']) == ['b1-001'] for r in control)
    assert results['words']['control'] == corpus.control[0].words
    m = results['metrics']['K1'][0]
    assert m['control_false_alarms'] > 0
    assert m['control_false_alarms_per_10k'] == m['control_false_alarms'] * 10_000 / corpus.control[0].words
    assert results['meta']['identity']['check_scenes'] == 'errors'


def sonnet_cost(line):
    from continuity_bench.ledger import PRICES
    return sum((PRICES['claude-sonnet-5-5'].cost(int(line.prompt / line.calls), int(line.out / line.calls))
                for _ in range(line.calls)), Decimal('0'))


def haiku_cost(line, haiku):
    return sum((haiku.cost(int(line.prompt / line.calls), int(line.out / line.calls)) for _ in range(line.calls)),
               Decimal('0'))


def test_plan_prices_the_check_on_the_check_model_and_counts_only_checked_scenes(root):
    """Spec 2026-11-30-selection-replication: the plan prices the checks with --check-model, and with
    --check-scenes errors counts only the error scenes (patched) and the control sample."""
    from continuity_bench.ledger import PRICES
    corpus = run.load_corpus('dev', None)
    args = _args(configs=['K1'], repeats=1, check_model='claude-sonnet-5-5', check_effort=None,
                 check_scenes='errors', control_sample=1)
    lines = run.plan(args, corpus)
    checks = {line.component: line for line in lines if line.stage == 'continuity_check'}
    patched = next(v for k, v in checks.items() if 'patched' in k)
    control = next(v for k, v in checks.items() if 'control' in k)
    assert patched.calls == 2 and control.calls == 1  # error scenes b1-003, b2-002; one control scene
    haiku = PRICES['claude-haiku-5-5']
    assert control.usd == sonnet_cost(control) and control.usd > haiku_cost(control, haiku)
    memory = next(line for line in lines if line.stage == 'memory')
    assert abs(memory.usd - haiku_cost(memory, haiku)) < Decimal('0.001') < sonnet_cost(memory) / 2  # memory stays on --model
    sonnet = PRICES['claude-sonnet-5-5']
    assert abs(patched.usd - sum(sonnet.cost(int(patched.prompt / patched.calls), int(patched.out / patched.calls))
                                 for _ in range(patched.calls))) < Decimal('0.001')


def test_check_only_flags_keep_the_build_hash(root):
    """Cross-review 1: the check model, check scenes and fact selection never change the builds."""
    corpus = run.load_corpus('dev', None)
    plain = run.identity(_args(), corpus)
    checked = run.identity(_args(check_model='claude-sonnet-5-5', check_effort=None, check_scenes='errors',
                                 control_sample=20, fact_select=40), corpus)
    assert checked['build_hash'] == plain['build_hash'] and checked['hash'] != plain['hash']


def test_gate_refuses_error_scene_mode(root, capsys):
    """Cross-review 3: a gate grades the whole book; it never runs on error scenes only."""
    assert _paid(['--gate', '--set', 'heldout', '--configs', 'K1', '--repeats', '3', '--check-scenes', 'errors'],
                 FakeClient()) == 2
    assert '--check-scenes' in capsys.readouterr().err
    assert not run.gate_marker().exists()


def test_check_effort_needs_check_model(root, capsys):
    """Cross-review 5: --check-effort alone would be silently ignored."""
    assert _paid(['--paid', '--set', 'dev', '--configs', 'K1', '--check-effort', 'high'], FakeClient()) == 2
    assert '--check-effort' in capsys.readouterr().err


def test_check_effort_with_check_model_enters_the_identity(root):
    assert _paid(['--paid', '--set', 'dev', '--configs', 'K1', '--label', 'ce', '--check-model', 'claude-sonnet-5-5',
                  '--check-effort', 'high'], FakeClient()) == 0
    ident = json.loads((root / 'runs' / 'ce' / 'run.json').read_text(encoding='utf-8'))['identity']
    assert ident['check_model'] == 'claude-sonnet-5-5' and ident['check_effort'] == 'high'


def test_control_sample_below_one_is_refused(root, capsys):
    assert _paid(['--paid', '--set', 'dev', '--configs', 'K1', '--check-scenes', 'errors', '--control-sample', '0'],
                 FakeClient()) == 2
    assert '--control-sample' in capsys.readouterr().err


def test_check_flags_are_refused_with_k0(root, capsys):
    """Cross-review 4 (second round): K0 checks the whole book on --model and would ignore the check flags."""
    assert _paid(['--paid', '--set', 'dev', '--configs', 'K0', '--check-scenes', 'errors'], FakeClient()) == 2
    assert 'K0' in capsys.readouterr().err


def test_report_names_the_control_scenes_actually_checked(root):
    """Cross-review 4 (second round): the report gives the checked count, not the requested --control-sample."""
    assert _paid(['--paid', '--set', 'dev', '--configs', 'K1', '--label', 'cnt', '--check-scenes', 'errors',
                  '--control-sample', '20'], FakeClient()) == 0
    corpus = run.load_corpus('dev', None)
    assert f'and {len(corpus.control)} control scenes' in run.report('cnt')


def test_report_labels_error_scene_precision(root):
    """Cross-review 4: the stand report says the precision covers the error scenes only."""
    assert _paid(['--paid', '--set', 'dev', '--configs', 'K1', '--label', 'errlbl', '--check-scenes', 'errors',
                  '--control-sample', '1'], FakeClient()) == 0
    assert 'error scenes only' in run.report('errlbl')


# ---------------------------------------------------------------- ranking file of the pass facts (spec 2026-12-01-record-search-run)

@pytest.fixture
def ranked_build(k1f_build, monkeypatch):
    """K1f adds a pass fact per scene (its last sentence) to the fake K1 memory; every build names itself like a pickle
    stem, distinct per arm. BUILT keeps the last build of each (config, arm)."""
    inner = run.build_series
    BUILT.clear()

    def fake(scenes, books, config, transport, **kw):
        built = inner(scenes, books, config, transport, **kw)
        if config == 'K1f':
            journals = {}
            extra = []
            for s in scenes:
                fact = [x for x in s.text.split('.') if x.strip()][-1].strip() + ' (pass).'
                claim = stable_id('mc_', ['facts', fact, s.id, 'pass'])
                extra.append(MemoryEvent(event_id=stable_id('me_', ['add', claim]), claim_id=claim, operation='add',
                                         category='facts', text=fact, source_version_id=mirror.prose_version_id(s),
                                         quote=fact))
                j = built.journals[s.id]
                book_extra = [e for e, x in zip(extra, scenes) if x.book == s.book]
                journals[s.id] = MemoryJournal(schema_version=4, source_prose_ids=j.source_prose_ids,
                                               events=[e for pair in zip(j.events, book_extra) for e in pair])
            built = BuiltSeries(journals, None, None, None, dict(built.stats))
        digest = hashlib.sha256('|'.join(s.text for s in scenes).encode('utf-8')).hexdigest()[:8]
        built.stats['built'] = f's-{config}-{digest}'
        BUILT[(config, 'control' if _is_control(scenes) else 'patched')] = built
        return built

    monkeypatch.setattr(run, 'build_series', fake)
    monkeypatch.setattr(run, '_load_built', lambda args, corpus, config, arm: BUILT.get((config, arm)))
    return k1f_build


BUILT: dict = {}


def _is_control(scenes) -> bool:
    return not any(HIT in s.text for s in scenes)


def _rank_file(root, tmp_path, *, mutate=None):
    """A first run builds K1 and K1f (both arms); the file ranks every scene's pass facts in reversed lexical order."""
    from continuity_bench.selection import pass_candidates
    assert _paid(['--paid', '--set', 'dev', '--label', 'base', '--fact-select', '1'] + K1F, FakeClient()) == 0
    corpus = run.load_corpus('dev', None)
    data = {'method': 'test', 'builds': {}, 'rank': {}}
    for arm, scenes in (('patched', corpus.patched), ('control', corpus.control)):
        k1f, k1 = BUILT[('K1f', arm)], BUILT[('K1', arm)]
        data['builds'][arm] = k1f.stats['built']
        data['rank'][arm] = {s.id: [c for c, _ in reversed(pass_candidates(s, k1f, k1))] for s in scenes}
    if mutate:
        mutate(data)
    path = tmp_path / 'ranks.json'
    path.write_text(json.dumps(data), encoding='utf-8')
    return path, data


RANKED = ['--paid', '--set', 'dev', '--configs', 'K1f', '--pass-model', 'claude-sonnet-5-5', '--pass-effort', 'medium',
          '--fact-select', '1']


def test_fact_rank_file_needs_fact_select(root, tmp_path, capsys):
    path = tmp_path / 'r.json'
    path.write_text('{}', encoding='utf-8')
    assert run.main(['--plan', '--set', 'dev'] + K1F + ['--fact-rank-file', str(path)]) == 2
    assert '--fact-rank-file' in capsys.readouterr().err


def test_fact_rank_file_order_reaches_the_k1f_check(ranked_build, tmp_path, monkeypatch):
    path, data = _rank_file(ranked_build, tmp_path)
    assert any(len(v) > 1 for v in data['rank']['patched'].values())  # the order matters somewhere
    seen = []
    inner = run.run_check

    def spy(scenes, built, config, transport, *, fact_select=None, **kw):
        seen.append(fact_select)
        return inner(scenes, built, config, transport, fact_select=fact_select, **kw)

    monkeypatch.setattr(run, 'run_check', spy)
    assert _paid(RANKED + ['--label', 'rk', '--fact-rank-file', str(path)], FakeClient()) == 0
    assert seen and all(len(fs) == 3 for fs in seen)
    results = json.loads((ranked_build / 'runs' / 'rk' / 'results.json').read_text(encoding='utf-8'))
    for arm in ('patched', 'control'):
        for r in (x for x in results['runs'] if x['config'] == 'K1f' and x['arm'] == arm):
            for scene, log in r['inputs_log'].items():
                order = data['rank'][arm][scene]
                if order:  # the arm's own order: its first pass fact is the one added to the K1 records
                    assert order[0] in log['claim_ids'] and not set(order[1:]) & set(log['claim_ids'])
    ident = json.loads((ranked_build / 'runs' / 'rk' / 'run.json').read_text(encoding='utf-8'))['identity']
    assert ident['fact_rank_sha256'] == hashlib.sha256(path.read_bytes()).hexdigest()


def test_fact_rank_file_enters_the_identity_not_the_build_hash(root, tmp_path):
    path = tmp_path / 'r.json'
    path.write_text('{"rank": {}}', encoding='utf-8')
    corpus = run.load_corpus('dev', None)
    plain = run.identity(_args(fact_select=40), corpus)
    ranked = run.identity(_args(fact_select=40, fact_rank_file=str(path)), corpus)
    assert ranked['build_hash'] == plain['build_hash'] and ranked['hash'] != plain['hash']
    assert 'fact_rank_sha256' not in plain['basis'] and 'fact_rank_sha256' in ranked['basis']


@pytest.mark.parametrize('mutate, message', [
    (lambda d: d['builds'].update(patched='other-build'), 'build'),
    (lambda d: d['rank']['control'].pop(next(iter(d['rank']['control']))), 'missing'),
    (lambda d: [v.append(v[0]) for v in d['rank']['patched'].values() if v], 'permutation'),
    (lambda d: [v.__setitem__(0, 'mc_unknown') for v in d['rank']['control'].values() if v], 'permutation'),
    (lambda d: [v.pop() for v in d['rank']['patched'].values() if v], 'permutation'),
    (lambda d: d['rank']['patched'].update({k: None for k in d['rank']['patched']}), 'permutation'),
    (lambda d: d['rank']['patched'].update({k: [{'claim': c} for c in v] for k, v in d['rank']['patched'].items()}),
     'permutation'),
    (lambda d: d.update(rank=['x']), 'expected an object'),
], ids=['foreign-build', 'missing-scene', 'repeat', 'unknown-id', 'missing-fact', 'null-order', 'dict-items',
        'rank-not-object'])
def test_a_foreign_or_incomplete_rank_file_is_refused_before_any_check(ranked_build, tmp_path, capsys, mutate, message):
    path, _ = _rank_file(ranked_build, tmp_path, mutate=mutate)
    client = FakeClient()
    assert _paid(RANKED + ['--label', 'bad', '--fact-rank-file', str(path)], client) == 2
    assert message in capsys.readouterr().err
    assert client.calls == 0
    assert not (ranked_build / 'runs' / 'bad' / 'run.json').exists()  # refused before the run is recorded


def test_a_rank_file_with_error_scenes_needs_only_the_checked_scenes(ranked_build, tmp_path):
    keep = {'b1-003', 'b2-002', 'b1-001'}  # error scenes of t01, t02 and the --control-sample 1 control scene
    path, _ = _rank_file(ranked_build, tmp_path, mutate=lambda d: [
        d['rank'][arm].pop(s) for arm in ('patched', 'control') for s in list(d['rank'][arm]) if s not in keep])
    args = RANKED + ['--label', 'err', '--fact-rank-file', str(path), '--check-scenes', 'errors', '--control-sample', '1']
    assert _paid(args, FakeClient()) == 0


@pytest.mark.parametrize('mode', ['two-configs', 'gate'])
def test_fact_rank_file_runs_k1f_alone(ranked_build, tmp_path, capsys, mode):
    path, _ = _rank_file(ranked_build, tmp_path)
    flags = ['--pass-model', 'claude-sonnet-5-5', '--pass-effort', 'medium', '--fact-select', '1',
             '--fact-rank-file', str(path), '--model', 'claude-haiku-5-5']
    args = (['--paid', '--set', 'dev', '--configs', 'K1,K1f', '--label', 'mix'] if mode == 'two-configs' else
            ['--gate', '--set', 'heldout', '--configs', 'K1f', '--repeats', '3'])
    assert run.main(args + flags, client=FakeClient()) == 2
    assert '--fact-rank-file' in capsys.readouterr().err
    assert not run.gate_marker().exists()


def test_fact_rank_file_refuses_builds_that_are_not_cached(ranked_build, tmp_path, monkeypatch, capsys):
    path, _ = _rank_file(ranked_build, tmp_path)
    monkeypatch.setattr(run, '_load_built', lambda args, corpus, config, arm: None)
    client = FakeClient()
    assert _paid(RANKED + ['--label', 'cold', '--fact-rank-file', str(path)], client) == 2
    assert 'not cached' in capsys.readouterr().err and client.calls == 0


BUILD_ONLY = ['--configs', 'K1', '--build-only']


def test_build_only_builds_without_checks_and_its_plan_has_only_builds(root, capsys):
    client = FakeClient()
    assert run.main(['--plan', '--set', 'dev'] + BUILD_ONLY) == 0
    out = capsys.readouterr().out
    assert 'build K1 patched' in out and 'continuity_check' not in out and 'continuity_judge' not in out
    assert _paid(['--paid', '--set', 'dev', '--label', 'bo'] + BUILD_ONLY, client) == 0
    results = json.loads((root / 'runs' / 'bo' / 'results.json').read_text(encoding='utf-8'))
    assert results['meta']['complete'] and results['meta']['build_only']
    assert set(results['build_stats']) == {'K1:patched', 'K1:control'} and results['runs'] == []
    assert set(client.stages) == {'scene_plan'}


def test_build_only_refuses_k0(root):
    client = FakeClient()
    assert _paid(['--paid', '--set', 'dev', '--configs', 'K0,K1', '--build-only', '--label', 'b0'], client) == 2
    assert client.calls == 0


def test_build_only_on_heldout_needs_the_gate(root):
    client = FakeClient()
    assert _paid(['--paid', '--set', 'heldout'] + BUILD_ONLY, client) == 2
    assert client.calls == 0 and not run.gate_marker().exists()


def test_gate_build_only_needs_its_own_dev_run_and_spends_the_held_out_set(root, capsys):
    client = FakeClient()
    gate = ['--gate', '--set', 'heldout', '--label', 'oz'] + BUILD_ONLY
    assert _paid(['--paid', '--set', 'dev', '--configs', 'K1', '--label', 'full'], client) == 0
    calls = client.calls
    assert _paid(gate, client) == 2  # a full dev run is not a --build-only dev run
    assert client.calls == calls and not run.gate_marker().exists()
    assert _paid(['--paid', '--set', 'dev', '--label', 'bo'] + BUILD_ONLY, client) == 0
    assert _paid(gate, client) == 0  # no --repeats 3
    assert json.loads(run.gate_marker().read_text(encoding='utf-8'))['mode'] == 'build-only'
    paid = client.calls
    assert _paid(gate, client) == 0 and client.calls == paid  # the same run resumes
    for extra in (['--label', 'oz'], ['--label', 'other']):
        assert _paid(['--gate', '--set', 'heldout', '--configs', 'K1', '--repeats', '3'] + extra, client) == 2
    assert _paid(['--gate', '--set', 'heldout', '--label', 'other'] + BUILD_ONLY, client) == 2
    assert client.calls == paid


def test_check_gate_reads_the_mode_even_with_an_equal_hash(root):
    args = SimpleNamespace(set='heldout', repeats=3, subset=None, label='oz', build_only=False)
    marker = run.gate_marker()
    marker.write_text(json.dumps({'label': 'oz', 'hash': 'h', 'mode': 'build-only'}), encoding='utf-8')
    with pytest.raises(run.Refused):
        run.check_gate(args, {'hash': 'h', 'items': {}})


def test_a_build_only_dev_run_does_not_open_the_full_gate(root, capsys):
    client = FakeClient()
    assert _paid(['--paid', '--set', 'dev', '--label', 'bo'] + BUILD_ONLY, client) == 0
    assert _paid(['--gate', '--set', 'heldout', '--configs', 'K1', '--repeats', '3', '--label', 'g'], client) == 2
    assert 'on dev with the same code and prompts first' in capsys.readouterr().err
    assert not run.gate_marker().exists()
