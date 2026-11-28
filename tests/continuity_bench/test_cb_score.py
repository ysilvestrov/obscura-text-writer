"""Task 8: matching findings to patches, the judge, the metrics and the diagnosis of misses."""
import csv
import json

import pytest

from continuity_bench import mirror
from continuity_bench.check import Finding
from continuity_bench.corpus import Scene
from continuity_bench.inputs import BuiltSeries
from continuity_bench.patches import Patch

from storygen.memory.journal import MemoryEvent, MemoryJournal, stable_id
from storygen.providers.models import ProviderSettings, RoleSettings


def scene(book, index, text):
    return Scene(book, index, f'{book}-{index:03d}', f'Chapter {index}', text, len(text.split()))


TEXTS = {
    ('b1', 1): 'Tom had a long scar on his left cheek since the war. He liked strong tea in the morning.',
    ('b1', 2): 'Tom walked to the old mill in the rain. Mary waited by the door of her blue house on the hill.',
    ('b1', 3): 'Tom touched his smooth and unmarked cheek, smiling at Mary. SECRET-PROSE-LINE never leaves the stand.',
    ('b2', 1): 'Years later the village had a new bakery and a new priest who sang badly on Sundays.',
    ('b2', 2): 'Mary unlocked the door of her red house near the river and called her old cat inside.',
}
P1 = Patch('p1', 'b1', 'his scarred cheek', 'his smooth and unmarked cheek', 'traits', 'within', 'b1',
           'a long scar on his left cheek', '')
P2 = Patch('p2', 'b2', 'her blue house', 'her red house near the river', 'place_object', 'between', 'b1',
           'her blue house on the hill', '')
ERR1 = 'Tom touched his smooth and unmarked cheek'
FACT1 = 'Tom had a long scar on his left cheek'
ERR2 = 'the door of her red house near the river'
FACT2 = 'Mary waited by the door of her blue house on the hill'


@pytest.fixture
def scenes():
    return [scene(book, index, text) for (book, index), text in TEXTS.items()]


def F(scene_id, error, fact_scene, fact, type_='traits', ok=True, explanation='contradiction'):
    return Finding(scene_id, error, fact_scene, fact, type_, explanation, ok)


def score():
    from continuity_bench import score as s
    return s


def judge_mod():
    from continuity_bench import judge as j
    return j


# ---------------------------------------------------------------- match / localized

def test_hit_and_duplicate(scenes):
    hit = F('b1-003', ERR1, 'b1-001', FACT1)
    dup = F('b1-003', 'his smooth and unmarked cheek, smiling at Mary', 'b1-002', 'Tom walked to the old mill in the rain')
    other = F('b2-001', 'a new priest who sang badly', 'b1-002', 'Tom walked to the old mill', 'state')
    duplicates = []
    hits, unmatched = score().match([dup, hit, other], [P1, P2], scenes, duplicates=duplicates)
    assert hits == {'p1': hit}  # the localized hit represents the patch, whatever the order
    assert duplicates == [dup]
    assert unmatched == [other]


def test_error_quote_must_overlap_after_in_the_same_scene(scenes):
    near = F('b1-003', 'smiling at Mary. SECRET-PROSE', 'b1-001', FACT1)  # same scene, outside `after`
    wrong_scene = F('b1-001', 'He liked strong tea in the morning', 'b1-001', FACT1)
    hits, unmatched = score().match([near, wrong_scene], [P1], scenes)
    assert hits == {} and unmatched == [near, wrong_scene]


def test_overlap_threshold_is_min_20_and_after_length(scenes):
    # 19 characters of `after` (40 chars long) are not enough
    short = F('b1-003', 'touched his smooth and unma', 'b1-001', FACT1)  # overlap "his smooth and unma" = 19
    hits, _ = score().match([short], [P1], scenes)
    assert hits == {}
    tiny = Patch('p3', 'b2', 'her blue', 'red house', 'place_object', 'between', 'b1', 'her blue house on the hill', '')
    whole = F('b2-002', 'the door of her red house', 'b1-002', FACT2, 'place_object')  # covers all 9 chars
    hits, _ = score().match([whole], [tiny], scenes)
    assert hits == {'p3': whole}


def test_wrong_fact_place_is_a_hit_with_failed_localization(scenes):
    s = score()
    f = F('b2-002', ERR2, 'b1-001', FACT1, 'place_object')
    hits, unmatched = s.match([f], [P2], scenes)
    assert hits == {'p2': f} and unmatched == []
    assert s.localized(f, P2, scenes) is False
    assert s.localized(F('b2-002', ERR2, 'b1-002', FACT2, 'place_object'), P2, scenes) is True
    # the fact quote of a record inherited at the book start (scene=<book>:start) is localized by its words
    assert s.localized(F('b2-002', ERR2, 'b2:start', FACT2, 'place_object'), P2, scenes) is True
    # brief: the right scene OR overlapping quotes
    assert s.localized(F('b2-002', ERR2, 'b1-002', 'Tom walked to the old mill in the rain', 'place_object'),
                       P2, scenes) is True
    assert s.localized(F('b2-002', ERR2, 'b9-001', FACT2, 'place_object'), P2, scenes) is True
    assert s.localized(F('b2-002', ERR2, 'b9-001', 'Tom walked to the old mill in the rain', 'place_object'),
                       P2, scenes) is False


def test_within_scene_localization_needs_the_quotes(scenes):
    s = score()
    within = Patch('p4', 'b1', 'x', 'smiling at Mary. SECRET-PROSE-LINE', 'traits', 'within', 'b1',
                   'Tom touched his smooth and unmarked cheek', '')
    err = 'smiling at Mary. SECRET-PROSE-LINE'
    assert s.localized(F('b1-003', err, 'b1-003', 'Tom touched his smooth and unmarked cheek'), within, scenes) is True
    assert s.localized(F('b1-003', err, 'b1-003', 'never leaves the stand'), within, scenes) is False


def test_reversed_roles_are_a_hit_not_a_false_alarm(scenes):
    s = score()
    reversed_ = F('b1-001', FACT1, 'b1-003', ERR1, ok=False)  # quotes_ok fails on reading order, words are verbatim
    c = s.classify([reversed_], [P1], scenes)
    assert c.hits == {'p1': 0}
    assert c.baskets == {0: 'wrong_fact_place'}
    assert c.pending == []


def test_fabricated_at_the_error_place_is_not_a_hit(scenes):
    s = score()
    fake = F('b1-003', ERR1, 'b1-001', 'Tom never had any scar at all', ok=False)
    c = s.classify([fake], [P1], scenes)
    assert c.hits == {} and c.baskets == {0: 'fabricated'} and c.pending == []


def test_classify_baskets_and_pending(scenes):
    s = score()
    findings = [
        F('b1-003', ERR1, 'b1-001', FACT1),                                            # planted
        F('b1-003', 'his smooth and unmarked cheek, smiling', 'b1-001', FACT1),        # duplicate of p1
        F('b2-002', ERR2, 'b1-001', FACT1, 'place_object'),                            # wrong_fact_place
        F('b2-001', 'a new priest who sang badly', 'b1-002', 'Tom walked to the old mill', 'state'),  # pending
        F('b2-001', 'new priest who sang badly on Sundays', 'b1-002', 'Tom walked to the old mill', 'state'),  # dup
        F('b2-001', 'a bishop with a golden voice', 'b1-001', FACT1, ok=False),       # fabricated
    ]
    c = s.classify(findings, [P1, P2], scenes)
    assert c.baskets == {0: 'planted', 1: 'duplicate', 2: 'wrong_fact_place', 4: 'duplicate', 5: 'fabricated'}
    assert c.hits == {'p1': 0, 'p2': 2}
    assert c.pending == [3]
    other_fact = findings[:4] + [F('b2-001', 'new priest who sang badly on Sundays', 'b1-001', FACT1, 'state')]
    assert s.classify(other_fact, [P1, P2], scenes).pending == [3, 4]  # another fact place: not a duplicate
    final = s.final_baskets(c, {3: 'arguable'}, {3: 'original'})
    assert final[3] == 'original' and set(final) == set(range(6))
    with pytest.raises(ValueError):
        s.final_baskets(c, {3: 'arguable'}, {0: 'original'})  # a hit is not the reviewer's to rebin
    with pytest.raises(ValueError):
        s.final_baskets(c, {}, {})  # every pending finding needs a basket


# ---------------------------------------------------------------- metrics and thresholds

def test_precision_excludes_arguable_and_duplicate(scenes):
    s = score()
    findings = [F('b1-003', ERR1, 'b1-001', FACT1)] * 7
    baskets = dict(enumerate(['planted', 'duplicate', 'arguable', 'wrong_fact_place', 'no_conflict', 'original',
                              'fabricated']))
    m = s.metrics(findings, [P1, P2], scenes, baskets, hits={'p1': 0, 'p2': 3})
    assert m['precision'] == pytest.approx(3 / 5)
    assert m['recall'] == 1.0
    assert m['localization'] == 0.5
    assert m['quote_honesty'] == pytest.approx(6 / 7)
    assert m['baskets']['duplicate'] == 1 and m['baskets']['fabricated'] == 1


def test_metrics_by_type_scope_control_and_cost(scenes):
    s = score()
    findings = [F('b1-003', ERR1, 'b1-001', FACT1), F('b2-001', 'a new priest who sang badly', 'b1-002',
                                                      'Tom walked to the old mill', 'state')]
    words = sum(x.words for x in scenes)
    control = {'findings': [F('c1-001', 'x' * 20, 'c1-001', 'y' * 20)] * 3, 'baskets': {0: 'vague', 1: 'arguable',
               2: 'original'}, 'words': 20_000}
    m = s.metrics(findings, [P1, P2], scenes, {0: 'planted', 1: 'arguable'}, hits={'p1': 0}, control=control,
                  usd=2.0, seconds=60.0)
    assert m['recall'] == 0.5
    assert m['recall_within'] == 1.0 and m['recall_between'] == 0.0
    assert m['recall_type'] == {'traits': 1.0, 'place_object': 0.0}  # types without patches are not measured
    assert m['precision'] == 1.0
    assert m['control_false_alarms'] == 1 and m['control_findings'] == 3
    assert m['control_false_alarms_per_10k'] == pytest.approx(0.5)
    assert m['arguable_per_10k'] == pytest.approx(2 * 10_000 / (words + 20_000))
    assert m['usd_per_10k'] == pytest.approx(2.0 * 10_000 / words)
    assert m['usd_per_book'] == pytest.approx(1.0) and m['seconds_per_book'] == pytest.approx(30.0)
    assert m['words'] == words and m['books'] == 2


def test_metrics_with_empty_denominators_are_none(scenes):
    m = score().metrics([], [], scenes, {}, hits={})
    assert m['recall'] is None and m['precision'] is None and m['localization'] is None
    assert m['quote_honesty'] == 1.0  # no quote, nothing dishonest
    assert m['usd_per_10k'] is None


def test_thresholds_are_the_approved_values():
    s = score()
    assert s.THRESHOLDS == {
        'recall': ('>=', 0.80), 'recall_between': ('>=', 0.70), 'recall_type': ('>=', 0.60),
        'precision': ('>=', 0.70), 'control_false_alarms_per_10k': ('<=', 1.0), 'arguable_per_10k': ('<=', 1.0),
        'quote_honesty': ('>=', 1.00), 'k0_recall_gain': ('>=', 0.15)}
    assert s.BASKETS == ('planted', 'original', 'explained', 'no_conflict', 'vague', 'fabricated', 'duplicate',
                         'wrong_fact_place', 'arguable', 'patch_echo')


def test_passes_marks_each_metric_and_the_k0_advantage():
    s = score()
    run = {'recall': 0.8000000000000002 - 4e-16, 'recall_between': 0.69, 'recall_within': 0.9,
           'recall_type': {'traits': 0.6, 'state': 0.5}, 'precision': 0.7, 'control_false_alarms_per_10k': 1.0,
           'arguable_per_10k': 1.2, 'quote_honesty': 1.0, 'usd_per_10k': 1.0}
    k0 = {'recall_within': 0.7, 'recall_between': 0.69, 'usd_per_10k': 2.0}
    p = s.passes(run, k0)
    assert p['recall'] is True and p['recall_between'] is False
    assert p['recall_type:traits'] is True and p['recall_type:state'] is False
    assert p['precision'] is True and p['control_false_alarms_per_10k'] is True
    assert p['arguable_per_10k'] is False and p['quote_honesty'] is True
    assert p['k0_advantage_within'] is True       # +0.20
    assert p['k0_advantage_between'] is True      # same recall at lower cost
    expensive = s.passes(run, {'recall_within': 0.8, 'recall_between': 0.69, 'usd_per_10k': 0.5})
    assert expensive['k0_advantage_within'] is False and expensive['k0_advantage_between'] is False
    assert s.passes({'recall': None}, None)['recall'] is None
    assert 'k0_advantage_within' not in s.passes(run, None)


def test_aggregate_reports_mean_and_spread():
    agg = score().aggregate([{'recall': 0.7, 'recall_type': {'traits': 0.5}}, {'recall': 0.9, 'recall_type': {
        'traits': None}}, {'recall': 0.8, 'recall_type': {'traits': 1.0}}])
    assert agg['recall']['mean'] == pytest.approx(0.8)
    assert agg['recall']['min'] == 0.7 and agg['recall']['max'] == 0.9 and agg['recall']['n'] == 3
    assert agg['recall_type']['traits']['mean'] == pytest.approx(0.75)
    assert agg['recall_type']['traits']['n'] == 2
    means = score().means(agg)
    assert means['recall'] == pytest.approx(0.8) and means['recall_type'] == {'traits': pytest.approx(0.75)}


# ---------------------------------------------------------------- diagnose

def event(item, quote):
    claim = stable_id('mc_', ['facts', quote, item.id, ''])
    return MemoryEvent(event_id=stable_id('me_', ['add', claim]), claim_id=claim, operation='add', category='facts',
                       text=quote, source_version_id=mirror.prose_version_id(item), quote=quote)


def built_series(scenes, per_scene):
    journals, events, sources = {}, [], []
    for item in scenes:
        events = events + per_scene.get(item.id, [])
        sources = sources + [mirror.prose_version_id(item)]
        journals[item.id] = MemoryJournal(schema_version=4, source_prose_ids=list(sources), events=list(events))
    return BuiltSeries(journals, None, None, None)


def test_diagnose_steps(scenes):
    s = score()
    by_id = {x.id: x for x in scenes}
    fact = event(by_id['b1-002'], 'Mary waited by the door of her blue house on the hill.')
    noise = event(by_id['b1-001'], 'He liked strong tea in the morning.')
    without = built_series(scenes, {'b1-001': [noise]})
    with_fact = built_series(scenes, {'b1-001': [noise], 'b1-002': [fact]})
    assert s.diagnose(P2, without, {'b2-002': {'claim_ids': [noise.claim_id]}}, [], scenes) == 1
    assert s.diagnose(P2, with_fact, {'b2-002': {'claim_ids': [noise.claim_id]}}, [], scenes) == 2
    assert s.diagnose(P2, with_fact, {'b2-002': {'claim_ids': [fact.claim_id]}}, [], scenes) == 3
    bad = F('b2-002', ERR2, 'b1-001', FACT1, 'place_object')
    assert s.diagnose(P2, with_fact, {'b2-002': {'claim_ids': [fact.claim_id]}}, [bad], scenes) == 4
    fake = F('b2-002', ERR2, 'b1-002', 'her blue house high on the hill', 'place_object', ok=False)
    assert s.diagnose(P2, with_fact, {}, [fake], scenes) == 4
    good = F('b2-002', ERR2, 'b1-002', FACT2, 'place_object')
    assert s.diagnose(P2, with_fact, {}, [good], scenes) == s.FOUND


def test_diagnose_fact_only_inside_a_record_quote_is_memory_not_checker(scenes):
    """Pilot 29.11.2026: a record about something else whose quote holds the fact is not the fact in memory (BURIED),
    even when the record reached the checker; a short name in the claim text is enough for 'text'."""
    s = score()
    item = next(x for x in scenes if x.id == 'b1-002')
    buried = event(item, 'Mary waited by the door of her blue house on the hill.').model_copy(
        update={'text': 'Mary waited for Tom in the evening.'})
    built = built_series(scenes, {'b1-002': [buried]})
    assert s.diagnose(P2, built, {'b2-002': {'claim_ids': [buried.claim_id]}}, [], scenes) == s.BURIED == '1q'
    stated = buried.model_copy(update={'text': 'Mary still lives in her blue house on the hill.'})
    built = built_series(scenes, {'b1-002': [stated]})
    assert s.diagnose(P2, built, {'b2-002': {'claim_ids': [stated.claim_id]}}, [], scenes) == 3
    assert s.matched_records(P2, built, scenes) == [['text', 'Mary still lives in her blue house on the hill.']]


def test_record_text_must_keep_every_name_of_the_fact():
    """d23 of the pilot: «a Nova Scotia orphan asylum» shares a phrase with «the asylum over in Hopeton» but lost the
    name, so the fact is only in the quote."""
    s = score()
    assert s._names('get a little girl from the asylum over in Hopeton in the spring') == {'hopeton'}
    assert s._names('My mother’s name was Bertha Shirley. Then Barry’s pond') == {'bertha', 'shirley', 'barry'}
    fact = 'get a little girl from the asylum over in Hopeton in the spring'
    record = MemoryEvent(event_id='me_1', claim_id='mc_1', operation='add', category='facts', source_version_id='v',
                         text='Mrs. Spencer will get a little girl from the asylum in the spring.', quote=fact)
    assert s._in_record(record, fact) == 'quote'
    assert s._in_record(record.model_copy(update={'text': record.text + ' It is in Hopeton.'}), fact) == 'text'


def test_diagnose_same_scene_fact_skips_memory(scenes):
    s = score()
    within = Patch('p4', 'b1', 'x', 'smiling at Mary. SECRET-PROSE-LINE', 'traits', 'within', 'b1',
                   'Tom touched his smooth and unmarked cheek', '')
    assert s.diagnose(within, built_series(scenes, {}), {'b1-003': {'claim_ids': []}}, [], scenes) == 3


def test_diagnose_first_scene_of_a_book_reads_the_start_snapshot(scenes):
    s = score()
    by_id = {x.id: x for x in scenes}
    fact = event(by_id['b1-001'], 'Tom had a long scar on his left cheek since the war.')
    first = Patch('p5', 'b2', 'x', 'a new priest who sang badly', 'traits', 'between', 'b1',
                  'a long scar on his left cheek', '')
    built = built_series(scenes, {})
    assert s.diagnose(first, built, {}, [], scenes) == 1
    start_id = mirror.start_version_id('b2')
    built.starts['b2'] = (MemoryJournal(schema_version=4, source_prose_ids=[mirror.prose_version_id(by_id['b1-001'])],
                                        events=[fact]), 'snapshot', start_id)
    assert s.diagnose(first, built, {'b2-001': {'claim_ids': []}}, [], scenes) == 2


def test_diagnose_k0_without_memory(scenes):
    s = score()
    assert s.diagnose(P2, None, {}, [], scenes) is None
    assert s.diagnose(P2, None, {}, [F('b2-002', ERR2, 'b1-001', FACT1, 'place_object')], scenes) == 4


# ---------------------------------------------------------------- judge

class JudgeTransport:
    def __init__(self, answers):
        self.answers = list(answers)
        self.requests = []
        self.settings = RoleSettings(provider=ProviderSettings(provider='anthropic', model='claude-haiku-5-5',
                                                               response_mode='json_schema'))

    def call(self, stage, system, user, schema, label, *, fragments=None, salt='', settings=None):
        self.requests.append({'stage': stage, 'system': system, 'user': user, 'schema': schema, 'label': label,
                              'salt': salt})
        return self.answers.pop(0)


def _keywords(node):
    if isinstance(node, dict):
        yield from node
        for value in node.values():
            yield from _keywords(value)
    elif isinstance(node, list):
        for value in node:
            yield from _keywords(value)


def test_judge_bins_unmatched_findings(scenes):
    j = judge_mod()
    texts = {x.id: x.text for x in scenes}
    findings = {3: F('b2-001', 'a new priest who sang badly', 'b1-002', 'Tom walked to the old mill', 'state'),
                7: F('b2-002', ERR2, 'b2:start', FACT2, 'place_object')}
    transport = JudgeTransport(['not json', json.dumps({'basket': 'planted', 'reason': 'x'}),
                                json.dumps({'basket': 'vague', 'reason': 'no concrete clash'}),
                                json.dumps({'basket': 'arguable', 'reason': 'could be offstage'})])
    assert j.judge(findings, texts, transport) == {3: 'vague', 7: 'arguable'}
    first = transport.requests[0]
    assert first['stage'] == j.STAGE and first['label'].startswith('judge:')
    assert [r['salt'] for r in transport.requests] == ['', 'retry1', 'retry2', '']
    assert texts['b2-001'] in first['user'] and texts['b1-002'] in first['user']
    assert texts['b2-002'] in transport.requests[3]['user']  # unknown fact scene: only its quote
    schema = first['schema']
    assert schema['properties']['basket']['enum'] == list(j.JUDGE_BASKETS)
    banned = {'minLength', 'maxLength', 'minItems', 'maxItems'}
    assert not banned & set(_keywords(schema))
    assert 'arguable' in first['system'] and 'explained' in first['system']


def test_judge_fails_after_bounded_retries(scenes):
    j = judge_mod()
    transport = JudgeTransport(['{}'] * (j.RETRIES + 1))
    with pytest.raises(RuntimeError):
        j.judge([F('b2-001', 'a new priest who sang badly', 'b1-002', 'Tom walked to the old mill')],
                {x.id: x.text for x in scenes}, transport)
    assert len(transport.requests) == j.RETRIES + 1


def test_judge_never_gets_fabricated_findings(scenes):
    j = judge_mod()
    transport = JudgeTransport([])
    assert j.judge([F('b2-001', 'invented words here', 'b1-001', FACT1, ok=False)], {}, transport) == {}
    assert transport.requests == []


# ---------------------------------------------------------------- human review

def test_review_sample_all_arguable_original_and_a_fifth_of_the_rest():
    j = judge_mod()
    judged = {0: 'arguable', 1: 'original'} | {i: 'no_conflict' for i in range(2, 13)}
    sample = j.review_sample(judged)
    assert {0, 1} <= set(sample)
    assert len(sample) == 2 + 3  # ceil(0.2 * 11)
    assert sample == j.review_sample(judged)  # seed 288


def test_review_csv_round_trip_without_scene_text(scenes, tmp_path):
    j = judge_mod()
    findings = [F('b1-003', ERR1, 'b1-001', FACT1), F('b2-001', 'a new priest who sang badly', 'b1-002',
                                                      'Tom walked to the old mill', 'state')]
    items = j.review_items(findings, {1: 'arguable'}, [1])
    path = tmp_path / 'review.csv'
    j.export_review(path, items)
    raw = path.read_text(encoding='utf-8')
    assert 'SECRET-PROSE-LINE' not in raw and 'Years later the village' not in raw
    with path.open(encoding='utf-8', newline='') as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]['id'] == '1' and rows[0]['judge_basket'] == 'arguable' and rows[0]['human_basket'] == ''
    assert rows[0]['error_quote'] == 'a new priest who sang badly' and rows[0]['fact_scene'] == 'b1-002'
    with pytest.raises(ValueError, match=r'\[1\]'):
        j.import_review(path)  # a sampled id with an empty cell is never skipped silently
    assert j.import_review(path, allow_missing=True) == {}
    rows[0]['human_basket'] = 'original'
    with path.open('w', encoding='utf-8', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    assert j.import_review(path) == {1: 'original'}
    for wrong in ('maybe', 'planted', 'fabricated', 'wrong_fact_place'):
        rows[0]['human_basket'] = wrong
        with path.open('w', encoding='utf-8', newline='') as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        with pytest.raises(ValueError):
            j.import_review(path)


def test_disagreement_and_full_review():
    j = judge_mod()
    judged = {1: 'vague', 2: 'arguable', 3: 'original', 4: 'no_conflict'}
    assert j.disagreement(judged, {1: 'vague', 2: 'original'}) == 0.5
    assert j.disagreement(judged, {}) == 0.0
    assert j.needs_full_review(0.11) is True and j.needs_full_review(0.10) is False


def test_diagnose_finds_a_fact_inherited_through_the_product_series_start(scenes):
    s = score()
    b1 = [x for x in scenes if x.book == 'b1']
    fact = event(b1[1], 'Mary waited by the door of her blue house on the hill.')
    journal = MemoryJournal(schema_version=4, source_prose_ids=[mirror.prose_version_id(x) for x in b1], events=[fact])
    sources = {mirror.prose_version_id(x): x.text for x in b1}
    start_id = mirror.start_version_id('b2')
    inherited, text = mirror.series_start(journal, sources, start_id)
    built = built_series(scenes, {})
    built.starts['b2'] = (inherited, text, start_id)
    first = Patch('p6', 'b2', 'x', 'a new priest who sang badly', 'place_object', 'between', 'b1',
                  'her blue house on the hill', '')
    assert s.diagnose(first, built, {'b2-001': {'claim_ids': []}}, [], scenes) == 2


# ---------------------------------------------------------------- fix round 1: honesty through the real quotes_ok

def real(scenes, scene_id, error, fact_scene, fact, type_='traits', memory=frozenset()):
    """A finding with quotes_ok from the real `check.quotes_ok` in reading order, as `run_check` sets it."""
    from dataclasses import replace

    from continuity_bench.check import quotes_ok
    texts = {x.id: x.text for x in scenes}
    order = {x.id: i for i, x in enumerate(scenes)}
    f = F(scene_id, error, fact_scene, fact, type_, ok=False)
    return replace(f, quotes_ok=quotes_ok(f, texts, memory, order))


def test_verbatim_but_misattributed_fact_is_wrong_fact_place_not_fabricated(scenes):
    s = score()
    # reviewer's probe: the fact quote is verbatim in b1-002, the finding names b1-001
    f = real(scenes, 'b2-002', ERR2, 'b1-001', FACT2, 'place_object')
    assert f.quotes_ok is False
    c = s.classify([f], [P2], scenes)
    assert c.baskets == {0: 'wrong_fact_place'} and c.hits == {'p2': 0}
    m = s.metrics([f], [P2], scenes, s.final_baskets(c, {}), hits=c.hits)
    assert m['recall'] == 1.0 and m['localization'] == 0.0 and m['quote_honesty'] == 1.0 and m['fabricated'] == 0
    assert s.diagnose(P2, None, {}, [f], scenes) == 4


def test_localized_quote_branch_is_reachable_through_a_memory_record(scenes):
    s = score()
    memory = frozenset({('b2:start', 'Mary waited by the door of her blue house on the hill.')})
    f = real(scenes, 'b2-002', ERR2, 'b2:start', FACT2, 'place_object', memory)
    assert f.quotes_ok is True
    assert s.classify([f], [P2], scenes).baskets == {0: 'planted'}
    assert s.diagnose(P2, None, {}, [f], scenes) == s.FOUND


def test_fact_from_a_later_scene_with_honest_words_goes_to_the_judge(scenes):
    s = score()
    f = real(scenes, 'b1-002', 'Tom walked to the old mill in the rain', 'b2-001', 'a new priest who sang badly',
             'state')
    assert f.quotes_ok is False
    c = s.classify([f], [P1, P2], scenes)
    assert c.pending == [0] and c.baskets == {}
    j = judge_mod()
    transport = JudgeTransport([json.dumps({'basket': 'no_conflict', 'reason': 'later scene'})])
    assert j.judge({0: f}, {x.id: x.text for x in scenes}, transport, tag='K1:r0') == {0: 'no_conflict'}
    assert transport.requests[0]['label'].startswith('judge:K1:r0:')


def test_words_not_in_the_prose_are_fabricated(scenes):
    s = score()
    invented_fact = real(scenes, 'b2-002', ERR2, 'b1-002', 'her green house in the valley', 'place_object')
    invented_error = real(scenes, 'b2-001', 'a new priest who danced well', 'b1-002', FACT2, 'state')
    c = s.classify([invented_fact, invented_error], [P2], scenes)
    assert c.baskets == {0: 'fabricated', 1: 'fabricated'} and c.hits == {}
    assert s.diagnose(P2, None, {}, [invented_fact], scenes) == 4


# ---------------------------------------------------------------- fix round 1: duplicates, review completeness

def test_rule_duplicate_needs_overlapping_fact_quotes_and_is_reviewable(scenes):
    s = score()
    findings = [
        F('b2-001', 'a new priest who sang badly', 'b1-002', 'Tom walked to the old mill', 'state'),
        F('b2-001', 'new priest who sang badly on Sundays', 'b1-002', 'Tom walked to the old mill in the rain', 'state'),
        F('b2-001', 'new priest who sang badly on Sundays', 'b1-002', 'Mary waited by the door of her blue house',
          'state'),
        F('b1-003', ERR1, 'b1-001', FACT1),
        F('b1-003', 'his smooth and unmarked cheek, smiling', 'b1-001', FACT1),
    ]
    c = s.classify(findings, [P1], scenes)
    assert c.pending == [0, 2]                 # another fact in the same scene is not the same error
    assert c.duplicates == [1] and c.duplicate_of == {1: 0}
    assert c.patch_duplicates == [4] and c.reviewable == [0, 1, 2]
    final = s.final_baskets(c, {0: 'vague', 2: 'vague'}, {1: 'no_conflict'})  # the human undoes the merge
    assert final[1] == 'no_conflict'
    with pytest.raises(ValueError):
        s.final_baskets(c, {0: 'vague', 2: 'vague'}, {4: 'original'})  # a further hit of a patch is not reviewable
    with pytest.raises(ValueError):
        s.final_baskets(c, {0: 'vague', 2: 'vague'}, {0: 'planted'})   # a human never plants
    j = judge_mod()
    sample = j.review_sample({0: 'vague', 2: 'arguable'}, duplicates=c.duplicates)
    assert 1 in sample and 2 in sample


def test_unreviewed_sample_makes_the_run_invalid_for_the_gate(scenes):
    s, j = score(), judge_mod()
    assert j.unreviewed([1, 4, 7], {1: 'vague', 4: 'original'}) == [7]
    m = s.metrics([], [], scenes, {}, hits={}, unreviewed=[7])
    assert m['unreviewed'] == 1 and m['review_complete'] is False
    assert s.passes(m)['review_complete'] is False
    done = s.metrics([], [], scenes, {}, hits={}, unreviewed=[])
    assert done['review_complete'] is True and s.passes(done)['review_complete'] is True
    assert s.passes(s.metrics([], [], scenes, {}, hits={}))['review_complete'] is None
    assert s.passes(s.means(s.aggregate([done, m])))['review_complete'] is False


def test_random_disagreement_leaves_out_the_always_reviewed():
    j = judge_mod()
    judged = {1: 'vague', 2: 'arguable', 3: 'original', 4: 'no_conflict'}
    human = {1: 'vague', 2: 'original', 3: 'arguable', 4: 'no_conflict'}
    assert j.disagreement(judged, human) == 0.5
    assert j.random_disagreement(judged, human) == 0.0


def test_k0_cost_is_compared_in_one_unit():
    s = score()
    run = {'recall_within': 0.7, 'recall_between': 0.7, 'usd': 1.0}
    k0 = {'recall_within': 0.7, 'recall_between': 0.7, 'usd_per_10k': 2.0, 'usd': 0.5}
    assert s.passes(run, k0)['k0_advantage_within'] is False  # total vs total: 1.0 > 0.5
    no_cost = {'recall_within': 0.7, 'recall_between': 0.7}
    assert s.passes(no_cost, {**no_cost, 'usd': 3.0})['k0_advantage_within'] is False


# ---------------------------------------------------------------- fix round 1: scoring cost

def test_scene_texts_are_normalized_once_per_scoring(scenes, monkeypatch):
    s = score()
    calls = []
    real_normalize = s.normalize
    monkeypatch.setattr(s, 'normalize', lambda text: calls.append(text) or real_normalize(text))
    s._norm.cache_clear()
    findings = [F('b2-001', 'a new priest who sang badly', 'b1-002', 'Tom walked to the old mill', 'state')] * 40
    patches = [P1, P2] * 10
    s.classify(findings, patches, scenes)
    for p in patches:
        s.diagnose(p, None, {}, findings, scenes)
    assert all(calls.count(x.text) == 1 for x in scenes)
    assert len(calls) <= len(scenes) + 6 + 2  # scene texts, patch fragments (after, fact_quote, before), two quotes
    s._norm.cache_clear()


# ---------------------------------------------------------------- final review: I1(b), I2, I4

def test_short_verbatim_fact_quote_is_honest_and_a_hit_not_fabricated(scenes):
    """I1(b): honesty is presence in the prose at any length; the 15-character rule stays in quotes_ok."""
    s, j = score(), judge_mod()
    f = real(scenes, 'b1-003', ERR1, 'b1-001', 'long scar')  # 9 characters, verbatim in b1-001
    assert f.quotes_ok is False  # too short to be attribution evidence
    c = s.classify([f], [P1], scenes)
    assert c.baskets == {0: 'wrong_fact_place'} and c.hits == {'p1': 0}
    m = s.metrics([f], [P1], scenes, s.final_baskets(c, {}), hits=c.hits)
    assert m['recall'] == 1.0 and m['quote_honesty'] == 1.0 and m['fabricated'] == 0
    # elsewhere the short honest quote goes to the judge instead of being skipped as fabricated
    other = F('b2-001', 'new priest', 'b1-002', 'old mill', 'state', ok=False)
    assert s.classify([other], [P1], scenes).pending == [0]
    transport = JudgeTransport([json.dumps({'basket': 'vague', 'reason': 'short'})])
    assert j.judge([other], {x.id: x.text for x in scenes}, transport) == {0: 'vague'}
    assert j.judge([F('b2-001', '', 'b1-002', 'old mill')], {x.id: x.text for x in scenes},
                   JudgeTransport([])) == {}  # an empty quote is not in the prose


EYES = {
    ('b3', 1): 'Ann had green eyes like her mother. She sang every day by the well.',
    ('b3', 2): 'In the morning Ann looked into the old mirror and saw her bright blue eyes shining back at her. '
               'Later she went out to feed the geese.',
    ('b3', 3): 'Everyone in the village said Ann had grey eyes, and nobody ever argued about it.',
}
EYES_PATCH = Patch('e1', 'b3', 'In the morning Ann looked into the old mirror and saw her bright green eyes',
                   'In the morning Ann looked into the old mirror and saw her bright blue eyes', 'traits', 'within',
                   'b3', 'Ann had green eyes like her mother', '')


@pytest.fixture
def eyes():
    return [scene(book, index, text) for (book, index), text in EYES.items()]


def test_changed_span_is_the_changed_words():
    s = score()
    after = s._needle(EYES_PATCH.after)
    assert [after[a:b] for a, b in s.changed_spans(EYES_PATCH.before, EYES_PATCH.after)] == ['blue']
    assert [s._needle(P1.after)[a:b] for a, b in s.changed_spans(P1.before, P1.after)] == ['smooth and unmarked']
    # a pure deletion marks the neighbouring words
    assert [x[a:b] for x in ['she was happy'] for a, b in s.changed_spans('she was not happy', x)] == ['was happy']


def test_quote_of_the_unchanged_context_of_after_is_not_planted(eyes):
    """I4, the reviewer's probe: the error quote overlaps only the unchanged prefix of `after`, with an honest but
    unrelated fact quote from the patch's fact scene; it is not a hit and takes the normal unmatched path."""
    s = score()
    prefix = F('b3-002', 'In the morning Ann looked into the old mirror', 'b3-001', 'She sang every day by the well')
    hit = F('b3-002', 'saw her bright blue eyes shining', 'b3-001', 'Ann had green eyes like her mother')
    c = s.classify([prefix, hit], [EYES_PATCH], eyes)
    assert c.hits == {'e1': 1} and c.baskets == {1: 'planted'}
    assert c.pending == [0] and c.patch_of == {0: 'e1', 1: 'e1'}  # linked for the review CSV
    assert s.diagnose(EYES_PATCH, None, {}, [prefix], eyes) is None  # no finding at the place for K0
    # reversed roles need the changed span too
    rev_ok = F('b3-001', 'Ann had green eyes like her mother', 'b3-002', 'saw her bright blue eyes shining', ok=False)
    rev_prefix = F('b3-001', 'Ann had green eyes like her mother', 'b3-002', 'Ann looked into the old mirror', ok=False)
    assert s.classify([rev_ok], [EYES_PATCH], eyes).baskets == {0: 'wrong_fact_place'}
    assert s.classify([rev_prefix], [EYES_PATCH], eyes).hits == {}


def test_planted_text_cited_as_the_fact_is_a_patch_echo(eyes, tmp_path):
    """I2: the fact quote is the planted text, the error is later unchanged text: deterministic `patch_echo`, correct
    for precision, never recall, never judged, reviewable like a rule duplicate, linked in the review CSV."""
    s, j = score(), judge_mod()
    planted_fact = 'saw her bright blue eyes shining back at her'
    findings = [
        F('b3-003', 'Ann had grey eyes', 'b3-002', planted_fact),                      # later scene: echo
        F('b3-002', 'Later she went out to feed the geese', 'b3-002', planted_fact),   # same scene, after: echo
        F('b3-001', 'She sang every day by the well', 'b3-002', planted_fact, ok=False),  # earlier: judge
        F('b3-003', 'said Ann had grey eyes', 'b3-002', planted_fact),                 # repeat of 0: rule duplicate
        F('b3-003', 'Ann had grey eyes', 'b3-002', 'Ann looked into the old mirror'),  # unchanged context: judge
    ]
    c = s.classify(findings, [EYES_PATCH], eyes)
    assert c.echo == {0: 'e1', 1: 'e1'} and c.hits == {}
    assert c.baskets == {0: 'patch_echo', 1: 'patch_echo', 3: 'duplicate'}
    assert c.pending == [2, 4] and c.duplicate_of == {3: 0}
    assert c.reviewable == [0, 1, 2, 3, 4]
    assert c.patch_of == {0: 'e1', 1: 'e1', 2: 'e1', 3: 'e1', 4: 'e1'}
    judged = {2: 'no_conflict', 4: 'original'}
    m = s.metrics(findings, [EYES_PATCH], eyes, s.final_baskets(c, judged), hits=c.hits)
    assert m['recall'] == 0.0 and m['patch_echo'] == 2
    assert m['precision'] == pytest.approx(3 / 4)  # 2 echoes + 1 original over 5 - 1 duplicate
    assert s.final_baskets(c, judged, {0: 'no_conflict'})[0] == 'no_conflict'  # the human may undo an echo
    assert s.final_baskets(c, judged, {0: 'patch_echo'})[0] == 'patch_echo'    # or confirm it
    with pytest.raises(ValueError):
        s.final_baskets(c, judged, {2: 'patch_echo'})  # only a rule echo can be confirmed
    with pytest.raises(ValueError, match='never an original'):
        s.final_baskets(c, judged, {0: 'original'})  # planted text never enters the demo list
    sample = j.review_sample(judged, duplicates=c.duplicates, echoes=list(c.echo))
    assert {0, 1, 3, 4} <= set(sample)
    path = tmp_path / 'review.csv'
    baskets = {**judged, 3: 'duplicate', 0: 'patch_echo', 1: 'patch_echo'}
    j.export_review(path, j.review_items(findings, baskets, sample, c.patch_of))
    with path.open(encoding='utf-8', newline='') as handle:
        rows = {row['id']: row for row in csv.DictReader(handle)}
    assert rows['0']['judge_basket'] == 'patch_echo' and rows['0']['patch_id'] == 'e1'
    assert rows['4']['patch_id'] == 'e1'
