"""Тести проби карток фактів (без моделей)."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parent
REPO = APP.parents[4]
sys.path[:0] = [str(REPO / 'scripts'), str(REPO / 'src')]
_spec = importlib.util.spec_from_file_location('fact_cards', APP / 'cards.py')
cards = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cards)

CATS = cards.load_categories()


class Fake:
    def __init__(self, replies):
        self.replies, self.calls = list(replies), []

    def call(self, stage, system, user, schema, label, salt=''):
        self.calls.append((stage, user, salt))
        return self.replies.pop(0)


def test_categories_are_data_with_an_id():
    assert CATS['id'] == 'base-v1' and 'appearance' in [c['name'] for c in CATS['categories']]
    assert set(cards.tag_schema(CATS)['properties']['labels']['items']['properties']['category']['enum']) == \
        {c['name'] for c in CATS['categories']}


def test_parse_tags_needs_every_id_once_and_known_categories():
    ok = json.dumps({'labels': [{'id': 'a', 'entities': [' Tom ', ''], 'category': 'appearance'},
                                {'id': 'b', 'entities': [], 'category': 'other'}]})
    assert cards.parse_tags(ok, ['a', 'b'], CATS) == {'a': {'entities': ['Tom'], 'category': 'appearance'},
                                                       'b': {'entities': [], 'category': 'other'}}
    with pytest.raises(ValueError):
        cards.parse_tags(json.dumps({'labels': [{'id': 'a', 'entities': [], 'category': 'other'}]}), ['a', 'b'], CATS)
    with pytest.raises(ValueError):
        cards.parse_tags(json.dumps({'labels': [{'id': 'a', 'entities': [], 'category': 'gossip'}]}), ['a'], CATS)


def test_tag_versions_retries_a_bad_batch():
    bad = json.dumps({'labels': []})
    good = json.dumps({'labels': [{'id': 'v1', 'entities': ['Tom'], 'category': 'appearance'}]})
    fake = Fake([bad, good])
    assert cards.tag_versions({'v1': {'text': 'Tom is tall.'}}, CATS, fake)['v1']['category'] == 'appearance'
    assert [c[2] for c in fake.calls] == ['', 'retry1']


def test_parse_canon_maps_every_name_once_and_left_out_names_to_themselves():
    names = ['Tom', 'Tom Vale', 'Lena']
    ok = json.dumps({'groups': [{'canonical': 'Tom Vale', 'names': ['Tom', 'Tom Vale']}]})
    assert cards.parse_canon(ok, names) == {'Tom': 'Tom Vale', 'Tom Vale': 'Tom Vale', 'Lena': 'Lena'}
    with pytest.raises(ValueError):  # unknown name
        cards.parse_canon(json.dumps({'groups': [{'canonical': 'X', 'names': ['Tom', 'Xavier']}]}), names)
    with pytest.raises(ValueError):  # repeated name
        cards.parse_canon(json.dumps({'groups': [{'canonical': 'Tom', 'names': ['Tom', 'Tom Vale']},
                                                 {'canonical': 'L', 'names': ['Lena', 'Tom']}]}), names)


TAGS = {
    'own': {'entities': ['Tom'], 'category': 'appearance'},
    'same': {'entities': ['Tom Vale'], 'category': 'appearance'},      # same entity after canon, same category
    'other_cat': {'entities': ['Tom'], 'category': 'occupation'},
    'other_ent': {'entities': ['Lena'], 'category': 'appearance'},
    'prior': {'entities': ['Tom'], 'category': 'appearance'},          # previous version of the own claim
    'future': {'entities': ['Tom'], 'category': 'appearance'},         # not in `past`
    'none': {'entities': [], 'category': 'appearance'},
}
CANON = {'Tom': 'Tom Vale', 'Tom Vale': 'Tom Vale', 'Lena': 'Lena'}


def test_candidates_share_a_pair_exclude_prior_version_and_later_facts():
    scene = {'past': ['same', 'other_cat', 'other_ent', 'prior', 'none'], 'own': ['own'], 'prior': {'own': 'prior'}}
    assert cards.candidates(scene, TAGS, CANON) == {'same'}
    assert set(cards.scene_buckets(scene, TAGS, CANON)) == {('Tom Vale', 'appearance')}


def test_arbiter_requests_number_book_facts_once_and_split_large_scenes():
    versions = {v: {'text': v, 'origin': 's1'} for v in ('o1', 'o2', 'b1', 'b2', 'b3')}
    buckets = {('A', 'appearance'): {'own': ['o1'], 'book': ['b1', 'b2']},
               ('B', 'location'): {'own': ['o1', 'o2'], 'book': ['b2', 'b3']}}
    [one] = cards.arbiter_requests(buckets, versions)
    assert sorted(one['b'].values()) == ['b1', 'b2', 'b3'] and sorted(one['s'].values()) == ['o1', 'o2']
    split = cards.arbiter_requests(buckets, versions, limit=2)
    assert len(split) == 2 and all(len(r['b']) <= 2 for r in split)


def test_parse_pairs_maps_numbers_and_drops_unknown_ids():
    request = {'s': {'S1': 'o1'}, 'b': {'B1': 'b1'}, 'texts': {'S1': 'Tom is tall.', 'B1': 'Tom is short.'}}
    reply = json.dumps({'pairs': [{'scene_fact': 'S1', 'book_fact': 'B1', 'explanation': 'x'},
                                  {'scene_fact': 'S9', 'book_fact': 'B1', 'explanation': 'y'},
                                  {'scene_fact': 'S1. Tom is tall.', 'book_fact': 'B1. [s1] Tom is short.',
                                   'explanation': 'whole line copied'},
                                  {'scene_fact': 'Tom is tall', 'book_fact': 'Tom is short.', 'explanation': 'text'}]})
    assert cards.parse_pairs(reply, request) == [{'own': 'o1', 'book': 'b1', 'explanation': 'x'},
                                                 {'own': 'o1', 'book': 'b1', 'explanation': 'whole line copied'},
                                                 {'own': 'o1', 'book': 'b1', 'explanation': 'text'}]


def test_a_pair_becomes_a_stand_finding_that_classify_counts():
    from continuity_bench import score
    from continuity_bench.corpus import Scene
    from continuity_bench.patches import Patch
    s1 = Scene(book='b1', index=0, id='b1-001', title='', text='Tom has grey eyes and a scar.', words=6)
    s2 = Scene(book='b1', index=1, id='b1-002', title='', text='They looked at Tom. His blue eyes shone.', words=8)
    patch = Patch(id='t01', book='b1', before='His grey eyes shone.', after='His blue eyes shone.', type='attribute',
                  scope='within', fact_book='b1', fact_quote='Tom has grey eyes', note='')
    versions = {'o': {'text': 'Tom has blue eyes.', 'quote': 'His blue eyes shone.', 'origin': 'b1-002'},
                'b': {'text': 'Tom has grey eyes.', 'quote': 'Tom has grey eyes', 'origin': 'b1-001'},
                'q': {'text': 'Tom is kind.', 'quote': None, 'origin': 'b1-002'}}
    texts = {s.id: s.text for s in (s1, s2)}
    hit = cards.finding('b1-002', {'own': 'o', 'book': 'b', 'explanation': 'eyes'}, versions, texts)
    assert hit.quotes_ok
    unquoted = cards.finding('b1-002', {'own': 'q', 'book': 'b', 'explanation': '?'}, versions, texts)
    assert not unquoted.quotes_ok
    cls = score.classify([hit, unquoted], [patch], [s1, s2])
    assert cls.hits == {'t01': 0} and cls.baskets[0] == 'planted'
    assert cls.baskets[1] == 'fabricated'


def test_alarms_count_one_per_scene_fact():
    from types import SimpleNamespace as N
    findings = [N(scene='c1'), N(scene='c1'), N(scene='c1'), N(scene='c1'), N(scene='c2')]
    own_of = ['s', 's', 's', 's', 't']
    baskets = {0: 'no_conflict', 1: 'no_conflict', 2: 'fabricated', 3: 'no_conflict', 4: 'original'}
    assert cards.alarms(findings, baskets, own_of, ('no_conflict', 'fabricated')) == 1


def _probe():
    spec = importlib.util.spec_from_file_location('fact_cards_cli', APP / 'run_probe.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _synthetic():
    versions = {'o1': {'claim': 'c1', 'text': 'Tom has blue eyes.', 'quote': 'q1', 'origin': 's2'},
                'b1': {'claim': 'c0', 'text': 'Tom has grey eyes.', 'quote': 'q0', 'origin': 's1'}}
    scene = {'past': ['b1'], 'own': ['o1'], 'prior': {}, 'words': 100}
    arm = {'versions': versions, 'scenes': {'s2': scene}}
    data = {'arms': {'patched': arm, 'control': arm},
            'errors': {'t01': {'scene': 's2', 'needed': ['c0'], 'old': False}}}
    tags = {'tags': {'o1': {'entities': ['Tom'], 'category': 'appearance'},
                     'b1': {'entities': ['Tom'], 'category': 'appearance'}}, 'canon': {'Tom': 'Tom'}}
    return data, {'categories': 'base-v1', 'arms': {'patched': tags, 'control': tags}}


def test_coverage_report_counts_needed_fact_in_a_shared_bucket():
    data, tagged = _synthetic()
    rep = _probe().coverage_report(data, tagged)
    assert rep['covered']['all'] == 1 and rep['candidates_max'] == 1 and rep['gate']['cost_ok']
    tagged['arms']['patched']['tags']['b1']['category'] = 'occupation'
    rep = _probe().coverage_report(data, tagged)
    assert rep['covered']['all'] == 0 and rep['uncovered_reason']['t01'] == 'other category'


def test_arbiter_maps_numbered_pairs_back_to_versions(tmp_path, monkeypatch):
    rp = _probe()
    data, tagged = _synthetic()
    (tmp_path / 'e.json').write_text(json.dumps(data), encoding='utf-8')
    monkeypatch.setattr(rp, 'out_dir', lambda label: tmp_path)
    (tmp_path / 'tags.json').write_text(json.dumps(tagged), encoding='utf-8')
    fake = Fake([json.dumps({'pairs': [{'scene_fact': 'S1', 'book_fact': 'B1', 'explanation': 'eyes'}]})] * 2)
    monkeypatch.setattr(rp, 'transport', lambda model, label, client=None, effort=None, cap=None: fake)
    assert rp.main(['arbiter', str(tmp_path / 'e.json'), '--label', 'x', '--model', rp.HAIKU, '--paid',
                    '--repeats', '1']) == 0
    out = json.loads((tmp_path / f'arbiter-{rp.HAIKU}.json').read_text(encoding='utf-8'))
    assert out['arms']['patched']['1']['s2'] == [{'own': 'o1', 'book': 'b1', 'explanation': 'eyes'}]


# ---------- iteration 2: wider buckets (2026-12-01-fact-cards-buckets-design.md) ----------

VARIANTS = cards.load_variants()


def test_variants_are_data_and_coarse_maps_every_category():
    assert set(VARIANTS) == {'base', 'base+life', 'coarse+life', 'entity'}
    assert set(VARIANTS['coarse+life']['map']) == {c['name'] for c in CATS['categories']}


LIFE_TAGS = {
    'o_life': {'entities': ['Tom'], 'category': 'life_status'},
    'o_app': {'entities': ['Tom'], 'category': 'appearance'},
    'b_fam': {'entities': ['Tom'], 'category': 'family_relations'},
    'b_life': {'entities': ['Tom'], 'category': 'life_status'},
    'b_app': {'entities': ['Tom'], 'category': 'appearance'},
    'b_lena': {'entities': ['Lena'], 'category': 'life_status'},
}
LIFE_SCENE = {'past': ['b_fam', 'b_life', 'b_app', 'b_lena'], 'own': ['o_life', 'o_app'], 'prior': {}}


def _books(buckets):
    return {k: set(b['book']) for k, b in buckets.items()}


def test_base_variant_keeps_iteration_one_buckets():
    assert _books(cards.scene_buckets(LIFE_SCENE, LIFE_TAGS, {}, VARIANTS['base'])) == \
        {('Tom', 'life_status'): {'b_life'}, ('Tom', 'appearance'): {'b_app'}}


def test_everywhere_meets_all_facts_of_the_entity_both_ways():
    got = _books(cards.scene_buckets(LIFE_SCENE, LIFE_TAGS, {}, VARIANTS['base+life']))
    assert got == {('Tom', 'life_status'): {'b_fam', 'b_life', 'b_app'},   # own life fact sees every Tom fact
                   ('Tom', 'appearance'): {'b_app', 'b_life'}}              # book life fact joins every Tom bucket


def test_coarse_groups_and_entity_variant():
    coarse = _books(cards.scene_buckets(LIFE_SCENE, LIFE_TAGS, {}, VARIANTS['coarse+life']))
    assert coarse == {('Tom', 'person'): {'b_fam', 'b_life', 'b_app'}}
    entity = _books(cards.scene_buckets(LIFE_SCENE, LIFE_TAGS, {}, VARIANTS['entity']))
    assert entity == {('Tom', '*'): {'b_fam', 'b_life', 'b_app'}}


@pytest.mark.parametrize('order', [['o1', 'o2'], ['o2', 'o1']])
def test_prior_version_is_a_candidate_for_others_but_never_paired_with_its_own_fact(order):
    tags = {v: {'entities': ['Tom'], 'category': 'appearance'} for v in ('o1', 'o2', 'p1', 'b1')}
    scene = {'past': ['p1', 'b1'], 'own': order, 'prior': {'o1': 'p1'}}
    buckets = cards.scene_buckets(scene, tags, {}, VARIANTS['entity'])
    assert _books(buckets) == {('Tom', '*'): {'p1', 'b1'}}
    pairs = [{'own': 'o1', 'book': 'p1', 'explanation': ''}, {'own': 'o2', 'book': 'p1', 'explanation': ''},
             {'own': 'o1', 'book': 'b1', 'explanation': ''}]
    assert [(p['own'], p['book']) for p in cards.drop_transitions(pairs, scene['prior'])] == \
        [('o2', 'p1'), ('o1', 'b1')]
    alone = {'past': ['p1', 'b1'], 'own': ['o1'], 'prior': {'o1': 'p1'}}
    assert _books(cards.scene_buckets(alone, tags, {}, VARIANTS['entity'])) == {('Tom', '*'): {'b1'}}


def test_a_bucket_larger_than_the_limit_is_split_with_the_same_scene_facts():
    versions = {v: {'text': v, 'origin': 's1'} for v in ('o1', 'b1', 'b2', 'b3', 'b4', 'b5')}
    buckets = {('Tom', '*'): {'own': ['o1'], 'book': ['b1', 'b2', 'b3', 'b4', 'b5']}}
    reqs = cards.arbiter_requests(buckets, versions, limit=2)
    assert len(reqs) == 3 and all(list(r['s'].values()) == ['o1'] and len(r['b']) <= 2 for r in reqs)
    assert sorted(v for r in reqs for v in r['b'].values()) == ['b1', 'b2', 'b3', 'b4', 'b5']


def test_dedupe_pairs_keeps_the_first_of_each_scene_fact_book_fact():
    pairs = [{'own': 'o', 'book': 'b', 'explanation': 'x'}, {'own': 'o', 'book': 'b', 'explanation': 'y'},
             {'own': 'o', 'book': 'c', 'explanation': 'z'}]
    assert [p['explanation'] for p in cards.dedupe_pairs(pairs)] == ['x', 'z']


def test_costs_count_each_cache_key_once_and_keep_variants_apart(tmp_path, monkeypatch):
    rp = _probe()
    monkeypatch.setattr(rp, 'out_dir', lambda label: tmp_path)
    rows = [
        {'label': 'cards:arb:claude-haiku-5-5:control:s1:r1:0', 'key': 'k1', 'cached': False, 'usd': '0.002',
         'orig_usd': None},
        {'label': 'cards:arb:claude-haiku-5-5:control:s1:r1:0', 'key': 'k1', 'cached': True, 'usd': '0',
         'orig_usd': '0.002'},                                                            # a replay: not a new cost
        {'label': 'cards:arb:entity:claude-haiku-5-5:control:s1:r1:0', 'key': 'k2', 'cached': False, 'usd': '0.006',
         'orig_usd': None},
        {'label': 'cards:arb:entity:claude-haiku-5-5:control:s1:r1:1', 'key': 'k3', 'cached': True, 'usd': '0',
         'orig_usd': '0.001'},                                                            # cached from an earlier run
    ]
    (tmp_path / 'calls.jsonl').write_text('\n'.join(json.dumps(r) for r in rows), encoding='utf-8')
    assert rp._costs('x', 'base') == {'claude-haiku-5-5': {'control': [pytest.approx(0.002)]}}
    assert rp._costs('x', 'entity') == {'claude-haiku-5-5': {'control': [pytest.approx(0.007)]}}


def test_arbiter_variant_writes_its_own_file_with_labels_and_run_cap(tmp_path, monkeypatch):
    rp = _probe()
    data, tagged = _synthetic()
    (tmp_path / 'e.json').write_text(json.dumps(data), encoding='utf-8')
    tags_dir = tmp_path / 'tags'
    tags_dir.mkdir()
    (tags_dir / 'tags.json').write_text(json.dumps(tagged), encoding='utf-8')
    monkeypatch.setattr(rp, 'out_dir', lambda label: tags_dir if label == 'cards1' else tmp_path)
    seen = {'labels': []}
    fake = Fake([json.dumps({'pairs': [{'scene_fact': 'S1', 'book_fact': 'B1', 'explanation': 'eyes'}]})] * 2)
    real_call = fake.call

    def call(stage, system, user, schema, label, salt=''):
        seen['labels'].append(label)
        return real_call(stage, system, user, schema, label, salt)
    fake.call = call

    def transport(model, label, client=None, effort=None, cap=None):
        seen['cap'] = cap
        return fake
    monkeypatch.setattr(rp, 'transport', transport)
    assert rp.main(['arbiter', str(tmp_path / 'e.json'), '--label', 'x', '--model', rp.HAIKU, '--paid',
                    '--repeats', '1', '--variant', 'entity', '--tags-from', 'cards1', '--run-cap', '3.5']) == 0
    assert seen['cap'] == rp.Decimal('3.5')
    assert seen['labels'] and all(lab.startswith(f'cards:arb:entity:{rp.HAIKU}:') for lab in seen['labels'])
    out = json.loads((tmp_path / f'arbiter-{rp.HAIKU}-entity.json').read_text(encoding='utf-8'))
    assert out['variant'] == 'entity' and out['arms']['patched']['1']['s2'][0]['book'] == 'b1'


def test_pair_coverage_needs_the_wrong_fact_and_the_needed_fact_in_one_bucket():
    rp = _probe()
    data, tagged = _synthetic()
    data['arms']['patched']['versions']['o2'] = {'claim': 'c2', 'text': 'Tom is kind.', 'quote': 'q', 'origin': 's2'}
    data['arms']['patched']['scenes']['s2']['own'].append('o2')
    for arm in tagged['arms'].values():
        arm['tags']['o2'] = {'entities': ['Tom'], 'category': 'traits_preferences'}
    rep = rp.coverage_report(data, tagged, 'base', {'t01': ['o2']})
    assert rep['covered']['all'] == 1 and rep['pair_in_bucket']['all'] == 0
    assert rp.coverage_report(data, tagged, 'entity', {'t01': ['o2']})['pair_in_bucket']['all'] == 1


def test_transport_keeps_an_explicit_cap_and_analyze_takes_run_cap(monkeypatch):
    rp = _probe()
    seen = []
    monkeypatch.setattr(rp.run, 'run_ledger', lambda spend, d, cap: seen.append(cap) or None)
    monkeypatch.setattr(rp.run, 'Metered', lambda *a, **k: None)
    rp.transport(rp.HAIKU, 'x', cap=rp.Decimal('0'))
    rp.transport(rp.HAIKU, 'x')
    assert seen == [rp.Decimal('0'), rp.RUN_CAP]
    a = rp.build_parser().parse_args(['analyze', 'e.json', '--label', 'x', '--run-cap', '3.5'])
    assert a.run_cap == rp.Decimal('3.5')


def test_costs_keep_a_cache_hit_of_another_arm(tmp_path, monkeypatch):
    rp = _probe()
    monkeypatch.setattr(rp, 'out_dir', lambda label: tmp_path)
    rows = [{'label': 'cards:arb:claude-haiku-5-5:patched:s1:r1:0', 'key': 'k', 'cached': False, 'usd': '0.002',
             'orig_usd': None},
            {'label': 'cards:arb:claude-haiku-5-5:control:s1:r1:0', 'key': 'k', 'cached': True, 'usd': '0',
             'orig_usd': '0.002'}]
    (tmp_path / 'calls.jsonl').write_text('\n'.join(json.dumps(r) for r in rows), encoding='utf-8')
    assert rp._costs('x') == {'claude-haiku-5-5': {'patched': [pytest.approx(0.002)],
                                                   'control': [pytest.approx(0.002)]}}


def test_verdict_never_passes_unmeasured_alarms_or_cost():
    rp = _probe()
    assert rp._verdict(0.6, 0.5, 0.01, 'entity') == 'проходить'
    assert rp._verdict(0.6, 0.5, None, 'entity') == 'не проходить'
    assert rp._verdict(0.6, None, 0.01, 'entity') == 'не проходить'
    assert rp._verdict(0.6, 0.5, 0.01, None) == 'так'
    assert rp._verdict(0.6, None, 0.01, None) == 'частково'
    assert rp._verdict(0.6, 0.5, None, None) == 'частково'
    assert rp._verdict(0.3, None, None, None) == 'ні'


def test_review_file_and_words_follow_the_variant_and_the_stand():
    from types import SimpleNamespace as N
    rp = _probe()
    assert rp._review_name('entity') == 'review-entity.csv' and rp._review_name(None) == 'review.csv'
    control = [N(id='c1', words=10), N(id='c2', words=7), N(id='c3', words=100)]
    assert rp._control_words(control, {'c1', 'c2'}) == 17


def test_pair_coverage_ignores_a_pair_dropped_as_a_state_transition():
    rp = _probe()
    data, tagged = _synthetic()
    data['arms']['patched']['scenes']['s2']['prior'] = {'o1': 'b1'}
    data['arms']['patched']['versions']['o2'] = {'claim': 'c2', 'text': 'Tom is kind.', 'quote': 'q', 'origin': 's2'}
    data['arms']['patched']['scenes']['s2']['own'].append('o2')
    for arm in tagged['arms'].values():
        arm['tags']['o2'] = {'entities': ['Tom'], 'category': 'traits_preferences'}
    rep = rp.coverage_report(data, tagged, 'entity', {'t01': ['o1']})
    assert rep['covered']['all'] == 1 and rep['pair_in_bucket']['all'] == 0


# ---------- iteration 3: confidence, routing A-D, filter judge ----------

def _req():
    return {'s': {'S1': 'o1', 'S2': 'o2'}, 'b': {'B1': 'b1'}, 'texts': {}}


def test_scored_pairs_take_a_valid_confidence_or_50():
    reply = json.dumps({'pairs': [
        {'scene_fact': 'S1', 'book_fact': 'B1', 'explanation': 'a', 'confidence': 80},
        {'scene_fact': 'S2', 'book_fact': 'B1', 'explanation': 'b', 'confidence': 150},
        {'scene_fact': 'S1', 'book_fact': 'B1', 'explanation': 'c', 'confidence': 'high'},
        {'scene_fact': 'S2', 'book_fact': 'B1', 'explanation': 'd'}]})
    pairs = cards.parse_pairs(reply, _req(), scored=True)
    assert [p['confidence'] for p in pairs] == [80, 50, 50, 50]
    assert [p.get('bad_confidence', False) for p in pairs] == [False, True, True, True]
    assert 'confidence' not in cards.parse_pairs(reply, _req())[0]


def test_dedupe_keeps_the_highest_confidence_and_its_explanation():
    pairs = [{'own': 'o', 'book': 'b', 'explanation': 'low', 'confidence': 5},
             {'own': 'x', 'book': 'b', 'explanation': 'other', 'confidence': 40},
             {'own': 'o', 'book': 'b', 'explanation': 'high', 'confidence': 92}]
    out = cards.dedupe_pairs(pairs)
    assert [(p['own'], p['explanation'], p['confidence']) for p in out] == [('o', 'high', 92), ('x', 'other', 40)]


def _scored(*confs):
    return [{'own': f'o{i}', 'book': 'b', 'explanation': '', 'confidence': c} for i, c in enumerate(confs)]


def test_route_configurations_a_to_d():
    one_mid = _scored(5, 50, 95)
    assert cards.route(one_mid, 'A') == ([0, 1, 2], [])
    assert cards.route(one_mid, 'B') == ([1, 2], [])
    assert cards.route(one_mid, 'C') == ([1, 2], [])
    assert cards.route(one_mid, 'D') == ([2], [1])
    three_mid = _scored(20, 30, 40, 95, 3)
    assert cards.route(three_mid, 'C') == ([3], [0, 1, 2])
    assert cards.route(three_mid, 'D') == ([3], [0, 1, 2])
    assert cards.route(_scored(10, 89, 90), 'D') == ([2], [0, 1])  # 10 and 89 are the middle band


def test_filter_request_is_the_same_for_c_and_d_whatever_the_order():
    versions = {'o1': {'text': 'A is tall.', 'quote': 'A was tall', 'origin': 's2'},
                'o2': {'text': 'A is kind.', 'quote': 'A was kind', 'origin': 's2'},
                'b': {'text': 'A is short.', 'quote': 'A was short', 'origin': 's1'}}
    texts = {'s1': 'Intro.\n\nA was short and quiet.\n\nEnd.', 's2': 'A was tall. A was kind.'}
    p1 = {'own': 'o1', 'book': 'b', 'explanation': 'x', 'confidence': 57}
    p2 = {'own': 'o2', 'book': 'b', 'explanation': 'y', 'confidence': 63}
    r1 = cards.filter_request('s2', [p1, p2], versions, texts)
    r2 = cards.filter_request('s2', [p2, p1], versions, texts)
    assert r1['user'] == r2['user'] and r1['keys'] == ['o1|b', 'o2|b']
    assert 'A was short and quiet.' in r1['user'] and 'Intro.' not in r1['user']
    assert '57' not in r1['user'] and '63' not in r1['user']


def test_paragraph_of_the_book_fact_falls_back_to_a_marker():
    texts = {'s1': 'First part.\n\nThe  Quick fox ran.\n\nLast.'}
    assert cards.paragraph(texts, 's1', 'The Quick fox') == 'The  Quick fox ran.'
    for origin, quote in (('b1:start', 'x'), ('s1', ''), ('s1', None), ('s1', 'absent words')):
        assert cards.paragraph(texts, origin, quote) == cards.NO_TEXT


class _Seq:
    def __init__(self, replies):
        self.replies, self.calls = list(replies), []

    def call(self, stage, system, user, schema, label, salt=''):
        self.calls.append((label, salt))
        return self.replies.pop(0)


def _dec(*items):
    return json.dumps({'decisions': [{'n': n, 'decision': d, 'reason': ''} for n, d in items]})


def test_filter_retries_a_partial_answer_once_and_keeps_what_stays_undecided():
    req = {'user': 'u', 'keys': ['a|b', 'c|b', 'e|b']}
    t = _Seq([_dec((1, 'drop'), (2, 'keep')), _dec((1, 'keep'), (3, 'drop'))])
    out, undecided, _ = cards.run_filter(t, req, 'cards:filter:m:control:s:r2', 'r2')
    assert out == {'a|b': 'drop', 'c|b': 'keep', 'e|b': 'drop'} and undecided == 0
    assert t.calls == [('cards:filter:m:control:s:r2', 'r2'), ('cards:filter:m:control:s:r2', 'r2:retry1')]
    t = _Seq([_dec((1, 'drop')), _dec((1, 'drop'))])
    out, undecided, _ = cards.run_filter(t, req, 'L', 'r1')
    assert out == {'a|b': 'drop', 'c|b': 'keep', 'e|b': 'keep'} and undecided == 2
    t = _Seq(['not json', _dec((1, 'keep'), (2, 'drop'), (3, 'keep'))])
    assert cards.run_filter(t, req, 'L', 'r1')[:2] == ({'a|b': 'keep', 'c|b': 'drop', 'e|b': 'keep'}, 0)


def test_kept_pairs_drop_what_the_judge_dropped():
    pairs = _scored(5, 50, 95, 30)
    decisions = {'o1|b': 'drop', 'o3|b': 'keep'}
    assert [p['own'] for p in cards.kept(pairs, 'D', decisions)] == ['o2', 'o3']
    assert [p['own'] for p in cards.kept(pairs, 'C', decisions)] == ['o1', 'o2', 'o3']  # 2 mid: shown unjudged
    assert [p['own'] for p in cards.kept(pairs, 'A', decisions)] == ['o0', 'o1', 'o2', 'o3']


def test_config_cost_counts_only_the_judge_calls_of_that_config():
    rp = _probe()
    arb = {('control', 's1', '1'): 0.004, ('control', 's2', '1'): 0.002, ('patched', 's3', '1'): 0.01}
    filt = {('control', 's1', '1'): 0.02, ('control', 's2', '1'): 0.01}
    judged = {('control', 's1', '1')}  # C sent only s1
    assert rp._config_cost(arb, filt, set()) == {'control': pytest.approx(0.003), 'patched': pytest.approx(0.01)}
    assert rp._config_cost(arb, filt, judged) == {'control': pytest.approx(0.013), 'patched': pytest.approx(0.01)}


def test_costs_split_arbiter_v2_and_filter_labels(tmp_path, monkeypatch):
    rp = _probe()
    monkeypatch.setattr(rp, 'out_dir', lambda label: tmp_path)
    rows = [{'label': 'cards:arb:entity@v2:claude-haiku-5-5:control:s1:r1:0', 'key': 'k1', 'cached': False,
             'usd': '0.003', 'orig_usd': None},
            {'label': 'cards:arb:entity@v2:claude-haiku-5-5:control:s1:r1:1', 'key': 'k2', 'cached': False,
             'usd': '0.001', 'orig_usd': None},
            {'label': 'cards:filter:claude-sonnet-5-5:control:s1:r1', 'key': 'k3', 'cached': False, 'usd': '0.02',
             'orig_usd': None},
            {'label': 'cards:filter:claude-sonnet-5-5:control:s1:r1', 'key': 'k4', 'cached': False, 'usd': '0.01',
             'orig_usd': None}]  # the retry
    (tmp_path / 'calls.jsonl').write_text('\n'.join(json.dumps(r) for r in rows), encoding='utf-8')
    assert rp._costs('x', 'entity@v2') == {'claude-haiku-5-5': {'control': [pytest.approx(0.004)]}}
    assert rp._scene_costs('x', 'cards:arb:entity@v2:', rp.HAIKU) == {('control', 's1', '1'): pytest.approx(0.004)}
    assert rp._scene_costs('x', 'cards:filter:', rp.SONNET) == {('control', 's1', '1'): pytest.approx(0.03)}


def test_filter_jobs_put_the_c_scenes_first_and_only_the_middle_band():
    rp = _probe()
    res = {'arms': {'patched': {'1': {'s1': _scored(50, 95), 's2': _scored(20, 30, 40, 5), 's3': _scored(3, 99)}},
                    'control': {'1': {'c1': _scored(60, 70, 80)}}}}
    first, rest = rp._filter_jobs(res)
    assert [(j[0], j[2], [p['confidence'] for p in j[3]]) for j in first] == [
        ('patched', 's2', [20, 30, 40]), ('control', 'c1', [60, 70, 80])]
    assert [(j[0], j[2], [p['confidence'] for p in j[3]]) for j in rest] == [('patched', 's1', [50])]


def test_select_follows_the_spec_rule():
    rp = _probe()

    def r(rec, fa, cost, ok=True):
        return {'recall': {'all27': rec}, 'alarms_per_10k': fa, 'cost_per_scene': {'control': cost},
                'verdict': 'проходить' if ok else 'не проходить'}
    assert rp._select({'A': r(0.7, 3.0, 0.005, ok=False), 'B': r(0.5, 0.9, 0.006)}) == 'B'
    assert rp._select({'C': r(0.60, 0.9, 0.01), 'D': r(0.62, 0.5, 0.02)}) == 'D'   # tie on recall, fewer alarms
    assert rp._select({'C': r(0.60, 0.6, 0.01), 'D': r(0.62, 0.5, 0.02)}) == 'C'   # ties on both: cheaper
    assert rp._select({'C': r(0.50, 0.6, 0.01), 'D': r(0.62, 0.9, 0.02)}) == 'D'   # higher recall beyond 1/27
    assert rp._select({'A': r(0.7, 3.0, 0.005, ok=False)}) is None


def test_arbiter_v2_labels_files_and_confidence(tmp_path, monkeypatch):
    rp = _probe()
    data, tagged = _synthetic()
    (tmp_path / 'e.json').write_text(json.dumps(data), encoding='utf-8')
    (tmp_path / 'tags.json').write_text(json.dumps(tagged), encoding='utf-8')
    monkeypatch.setattr(rp, 'out_dir', lambda label: tmp_path)
    seen = []
    reply = json.dumps({'pairs': [{'scene_fact': 'S1', 'book_fact': 'B1', 'explanation': 'eyes', 'confidence': 77}]})

    class T:
        def call(self, stage, system, user, schema, label, salt=''):
            seen.append((system, schema, label))
            return reply
    monkeypatch.setattr(rp, 'transport', lambda model, label, client=None, effort=None, cap=None: T())
    assert rp.main(['arbiter', str(tmp_path / 'e.json'), '--label', 'x', '--model', rp.HAIKU, '--paid',
                    '--repeats', '1', '--variant', 'entity', '--prompt', 'v2']) == 0
    assert all(s == cards.ARBITER_V2_SYSTEM and sc == cards.ARBITER_V2_SCHEMA for s, sc, _ in seen)
    assert all(lab.startswith(f'cards:arb:entity@v2:{rp.HAIKU}:') for _, _, lab in seen)
    out = json.loads((tmp_path / f'arbiter-{rp.HAIKU}-entity@v2.json').read_text(encoding='utf-8'))
    assert out['prompt'] == 'v2' and out['arms']['control']['1']['s2'][0]['confidence'] == 77


def test_scene_costs_keep_models_apart(tmp_path, monkeypatch):
    rp = _probe()
    monkeypatch.setattr(rp, 'out_dir', lambda label: tmp_path)
    rows = [{'label': 'cards:filter:claude-sonnet-5-5:control:s1:r1', 'key': 'k1', 'cached': False, 'usd': '0.02',
             'orig_usd': None},
            {'label': 'cards:filter:claude-haiku-5-5:control:s1:r1', 'key': 'k2', 'cached': False, 'usd': '0.002',
             'orig_usd': None}]
    (tmp_path / 'calls.jsonl').write_text('\n'.join(json.dumps(r) for r in rows), encoding='utf-8')
    assert rp._scene_costs('x', 'cards:filter:', rp.SONNET) == {('control', 's1', '1'): pytest.approx(0.02)}
    assert rp._scene_costs('x', 'cards:filter:', rp.HAIKU) == {('control', 's1', '1'): pytest.approx(0.002)}


def test_filter_command_defaults_to_the_v2_prompt():
    rp = _probe()
    a = rp.build_parser().parse_args(['filter', 'e.json', '--label', 'x', '--variant', 'entity'])
    assert rp._tag(a) == 'entity@v2'


def test_repeat_hits_lost_count_every_repeat():
    rp = _probe()
    a_hits = [{'d05', 'd18'}, {'d05', 'd18'}, {'d05'}]
    hits = [{'d05'}, {'d05', 'd18'}, set()]
    assert rp._lost_vs(a_hits, hits) == {'d05': 1, 'd18': 1}


def test_filter_decisions_ignore_a_boolean_number_and_keep_reasons():
    req = {'user': 'u', 'keys': ['a|b', 'c|b']}
    bad = json.dumps({'decisions': [{'n': True, 'decision': 'drop', 'reason': 'x'},
                                    {'n': 2, 'decision': 'drop', 'reason': 'same person'}]})
    good = json.dumps({'decisions': [{'n': 1, 'decision': 'keep', 'reason': 'real'}]})
    out, undecided, reasons = cards.run_filter(_Seq([bad, good]), req, 'L', 'r1')
    assert out == {'a|b': 'keep', 'c|b': 'drop'} and undecided == 0
    assert reasons == {'a|b': 'real', 'c|b': 'same person'}


def test_confidence_bounds_and_types():
    req = {'s': {'S1': 'o1'}, 'b': {'B1': 'b1'}, 'texts': {}}
    confs = [0, 100, -1, True, 7.5]
    reply = json.dumps({'pairs': [{'scene_fact': 'S1', 'book_fact': 'B1', 'explanation': '', 'confidence': c}
                                  for c in confs]})
    assert [p['confidence'] for p in cards.parse_pairs(reply, req, scored=True)] == [0, 100, 50, 50, 50]


def test_config_cost_of_d_and_a_filter_only_scene():
    rp = _probe()
    arb = {('control', 's1', '1'): 0.004, ('control', 's2', '1'): 0.002}
    filt = {('control', 's1', '1'): 0.02, ('control', 's2', '1'): 0.01, ('control', 's9', '1'): 1.0}
    judged = {('control', 's1', '1'), ('control', 's2', '1'), ('control', 's9', '1')}
    assert rp._config_cost(arb, filt, judged) == {'control': pytest.approx(0.018)}


def test_kept_t_shows_at_or_above_t_and_judges_below():
    pairs = _scored(5, 40, 60, 95)
    dec = {cards.key(pairs[0]): 'drop', cards.key(pairs[1]): 'drop', cards.key(pairs[2]): 'keep'}
    assert [p['confidence'] for p in cards.kept_t(pairs, 50, dec)] == [60, 95]
    assert [p['confidence'] for p in cards.kept_t(pairs, 30, dec)] == [40, 60, 95]   # >= t shown without the judge
    assert [p['confidence'] for p in cards.kept_t(pairs, 100, {})] == [5, 40, 60, 95]  # no decision -> kept
    assert [p['confidence'] for p in cards.kept_t(pairs, 40, dec)] == [40, 60, 95]   # == t is shown
    assert [p['confidence'] for p in cards.kept_t(pairs, 70, dec)] == [60, 95]   # an explicit keep below t
    assert cards.kept_t([], 50, {}) == []


# ---------- iteration 4: the held-out set (2026-12-02-fact-cards-oz-design.md) ----------

def _oz_corpus():
    from types import SimpleNamespace
    from continuity_bench.corpus import Scene
    from continuity_bench.patches import Patch
    text = 'Tom has green eyes now, people said.'
    scenes = [Scene('oz1', 0, 's1', '', 'Tom has grey eyes, people said.', 6), Scene('oz1', 1, 's2', '', text, 6)]
    patch = Patch('h01', 'oz1', 'Tom has grey eyes now, people said.', text, 'traits', 'within', 'oz1',
                  'Tom has grey eyes, people said.', '')
    return SimpleNamespace(patched=scenes, control=scenes, patches=[patch])


def _oz_export(**extra):
    versions = {f'o{i}': {'claim': f'o{i}', 'text': f'fact {i}', 'quote': 'Tom has green eyes now', 'origin': 's2'}
                for i in range(4)}
    versions['b'] = {'claim': 'b', 'text': 'grey', 'quote': 'Tom has grey eyes', 'origin': 's1'}
    arm = {'versions': versions, 'scenes': {'s2': {'past': ['b'], 'own': ['o0', 'o1', 'o2', 'o3'], 'prior': {},
                                                   'words': 6}}}
    return {'set': 'heldout', 'arms': {'patched': arm, 'control': arm},
            'errors': {'h01': {'scene': 's2', 'needed': [], 'old': False}}, **extra}


def _oz_run(tmp_path, monkeypatch, confs=(5, 40, 60, 95)):
    rp = _probe()
    pairs = [{'own': f'o{i}', 'book': 'b', 'explanation': 'x', 'confidence': c} for i, c in enumerate(confs)]
    (tmp_path / 'e.json').write_text(json.dumps(_oz_export()), encoding='utf-8')
    res = {'arms': {'patched': {'1': {'s2': pairs}}, 'control': {'1': {'s2': pairs}}}, 'bad_confidence': 0}
    (tmp_path / f'arbiter-{rp.HAIKU}-entity@v2.json').write_text(json.dumps(res), encoding='utf-8')
    monkeypatch.setattr(rp, 'out_dir', lambda label: tmp_path)
    loaded = []
    monkeypatch.setattr(rp.run, 'load_corpus', lambda name, subset: loaded.append(name) or _oz_corpus())
    return rp, loaded


class _Filter:
    """Gives every finding the same decision; writes calls.jsonl like the metered transport."""

    def __init__(self, d, decision='drop'):
        self.d, self.decision, self.seen = d, decision, []

    def call(self, stage, system, user, schema, label, salt=''):
        self.seen.append((label, salt, user))
        n = user.count('Earlier fact [')
        with (self.d / 'calls.jsonl').open('a', encoding='utf-8') as h:
            h.write(json.dumps({'label': label, 'key': label, 'cached': False,
                                'usd': '0.5' if label.endswith(':low') else '0.02', 'orig_usd': None}) + '\n')
        return json.dumps({'decisions': [{'n': i, 'decision': self.decision, 'reason': 'r'} for i in range(1, n + 1)]})


def _oz_filter(tmp_path, monkeypatch, confs=(5, 40, 60, 95), decision='drop'):
    rp, loaded = _oz_run(tmp_path, monkeypatch, confs)
    t = _Filter(tmp_path, decision)
    monkeypatch.setattr(rp, 'transport', lambda *a, **k: t)
    assert rp.main(['filter', str(tmp_path / 'e.json'), '--label', 'x', '--variant', 'entity', '--paid']) == 0
    return rp, loaded, t


def test_filter_reads_the_exports_corpus_and_judges_low_findings_apart(tmp_path, monkeypatch):
    rp, loaded, t = _oz_filter(tmp_path, monkeypatch)
    assert set(loaded) == {'heldout'}
    main = [x for x in t.seen if not x[0].endswith(':low')]
    low = [x for x in t.seen if x[0].endswith(':low')]
    assert len(main) == len(low) == 2 and all(salt == 'r1:low' for _, salt, _ in low)
    assert all('fact 1' in u and 'fact 2' in u and 'fact 0' not in u and 'fact 3' not in u for _, _, u in main)
    assert all('fact 0' in u and 'fact 1' not in u for _, _, u in low)
    assert all('people said' in u and cards.NO_TEXT not in u for _, _, u in t.seen)
    out = json.loads((tmp_path / f'filter-{rp.SONNET}-entity@v2.json').read_text(encoding='utf-8'))
    assert set(out['arms']['patched']['1']['s2']) == {'o1|b', 'o2|b'}
    assert set(out['low']['patched']['1']['s2']) == {'o0|b'} and out['no_text'] == 0


def test_a_scene_outside_the_corpus_is_an_error(tmp_path, monkeypatch):
    rp, _ = _oz_run(tmp_path, monkeypatch)
    data = _oz_export()
    data['arms']['patched']['scenes']['anne1-001'] = data['arms']['patched']['scenes'].pop('s2')
    (tmp_path / 'e.json').write_text(json.dumps(data), encoding='utf-8')
    with pytest.raises(ValueError, match='anne1-001'):
        rp.main(['filter', str(tmp_path / 'e.json'), '--label', 'x', '--variant', 'entity'])


def test_the_corpus_defaults_to_dev(monkeypatch):
    rp = _probe()
    seen = []
    monkeypatch.setattr(rp.run, 'load_corpus', lambda name, subset: seen.append(name) or _oz_corpus())
    data = _oz_export()
    del data['set']
    rp.export_corpus(data)
    assert seen == ['dev']


def test_analyze_on_heldout_has_one_group_and_the_fixed_configurations(tmp_path, monkeypatch):
    rp, _, _ = _oz_filter(tmp_path, monkeypatch)
    with (tmp_path / 'calls.jsonl').open('a', encoding='utf-8') as h:
        for arm in ('patched', 'control'):
            h.write(json.dumps({'label': f'cards:arb:entity@v2:{rp.HAIKU}:{arm}:s2:r1:0', 'key': arm, 'cached': False,
                                'usd': '0.001', 'orig_usd': None}) + '\n')
    assert rp.main(['analyze', str(tmp_path / 'e.json'), '--label', 'x', '--variant', 'entity', '--prompt', 'v2',
                    '--report-dir', str(tmp_path / 'rep')]) == 0
    load = lambda c: json.loads((tmp_path / 'rep' / f'results-{c}.json').read_text(encoding='utf-8'))  # noqa: E731
    assert {p.name for p in (tmp_path / 'rep').glob('results-*.json')} == {
        'results-A.json', 'results-D.json', 'results-t50.json', 'results-t80.json', 'results-t90.json',
        'results-summary.json'}
    d, t50, a = load('D'), load('t50'), load('A')
    assert d['recall'] == {'all': 1.0} and d['union_with_base'] == {} and d['alarms_per_10k'] is None
    assert d['cost_per_scene']['control'] == pytest.approx(0.021)  # the low call is not D's
    assert d['findings_dropped_by_filter'] == {'patched': 2, 'control': 2}
    assert t50['cost_per_scene']['control'] == pytest.approx(0.521)
    assert t50['findings_dropped_by_filter'] == {'patched': 2, 'control': 2}  # 5 and 40; 60 >= t is shown
    assert load('t80')['findings_dropped_by_filter']['control'] == 3 and a['cost_per_scene']['control'] == 0.001
    curve = load('summary')['t_rule_curve']
    assert set(curve) == {str(t) for t in range(10, 100, 10)}
    assert all(v['below_t_without_decision'] == 0 for v in curve.values())


@pytest.mark.parametrize('conf, d_recall, d_cost, t_cost', [(5, 0.0, 0.001, 0.501), (40, 1.0, 0.021, 0.021)])
def test_a_kept_finding_below_ten_is_the_t_rules_only(tmp_path, monkeypatch, conf, d_recall, d_cost, t_cost):
    rp, _, _ = _oz_filter(tmp_path, monkeypatch, (conf,), 'keep')
    with (tmp_path / 'calls.jsonl').open('a', encoding='utf-8') as h:
        for arm in ('patched', 'control'):
            h.write(json.dumps({'label': f'cards:arb:entity@v2:{rp.HAIKU}:{arm}:s2:r1:0', 'key': arm, 'cached': False,
                                'usd': '0.001', 'orig_usd': None}) + '\n')
    assert rp.main(['analyze', str(tmp_path / 'e.json'), '--label', 'x', '--variant', 'entity', '--prompt', 'v2',
                    '--report-dir', str(tmp_path / 'rep')]) == 0
    load = lambda c: json.loads((tmp_path / 'rep' / f'results-{c}.json').read_text(encoding='utf-8'))  # noqa: E731
    assert load('D')['recall'] == {'all': d_recall} and load('t50')['recall'] == {'all': 1.0}
    assert load('D')['cost_per_scene']['control'] == pytest.approx(d_cost)
    assert load('t50')['cost_per_scene']['control'] == pytest.approx(t_cost)


def test_analyze_v1_refuses_a_heldout_export(tmp_path, monkeypatch):
    rp, loaded = _oz_run(tmp_path, monkeypatch)
    with pytest.raises(SystemExit, match='v2'):
        rp.main(['analyze', str(tmp_path / 'e.json'), '--label', 'x'])
    assert loaded == []


def test_a_stop_in_the_low_calls_skips_no_configuration():
    rp = _probe()
    skipped = {s: [c for c in cards.CONFIGS if rp._skipped(c, s)] for s in (None, 'C', 'D', 'low')}
    assert skipped == {None: [], 'C': ['C', 'D'], 'D': ['D'], 'low': []}


def test_analyze_on_heldout_refuses_a_stopped_filter(tmp_path, monkeypatch):
    rp, _, _ = _oz_filter(tmp_path, monkeypatch)
    path = tmp_path / f'filter-{rp.SONNET}-entity@v2.json'
    out = json.loads(path.read_text(encoding='utf-8'))
    out['stopped'] = 'D'
    path.write_text(json.dumps(out), encoding='utf-8')
    with pytest.raises(SystemExit):
        rp.main(['analyze', str(tmp_path / 'e.json'), '--label', 'x', '--variant', 'entity', '--prompt', 'v2',
                 '--report-dir', str(tmp_path / 'rep')])


def test_low_calls_are_costed_apart():
    rp = _probe()
    rows = [{'label': f'cards:filter:{rp.SONNET}:control:s1:r1', 'key': 'k1', 'usd': '0.02'},
            {'label': f'cards:filter:{rp.SONNET}:control:s1:r1:low', 'key': 'k2', 'usd': '0.5'}]
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / 'calls.jsonl').write_text('\n'.join(json.dumps({**r, 'cached': False, 'orig_usd': None})
                                                       for r in rows), encoding='utf-8')
        rp.out_dir = lambda label: Path(d)
        k = ('control', 's1', '1')
        assert rp._scene_costs('x', 'cards:filter:', rp.SONNET) == {k: pytest.approx(0.02)}
        assert rp._scene_costs('x', 'cards:filter:', rp.SONNET, low=True) == {k: pytest.approx(0.5)}


def test_tag_takes_a_run_cap(tmp_path, monkeypatch):
    rp = _probe()
    data, _ = _synthetic()
    (tmp_path / 'e.json').write_text(json.dumps(data), encoding='utf-8')
    monkeypatch.setattr(rp, 'out_dir', lambda label: tmp_path)
    caps = []

    def transport(model, label, client=None, effort=None, cap=None):
        caps.append(cap)
        if effort == rp.CANON_EFFORT:
            raise RuntimeError('stop')
    monkeypatch.setattr(rp, 'transport', transport)
    with pytest.raises(RuntimeError):
        rp.main(['tag', str(tmp_path / 'e.json'), '--label', 'x', '--paid', '--run-cap', '4'])
    assert [str(c) for c in caps] == ['4', '4']


def _export_module():
    spec = importlib.util.spec_from_file_location('fact_export', APP / 'export.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_export_on_heldout_has_no_needed_claims_nor_old_errors(monkeypatch):
    ex = _export_module()
    monkeypatch.setattr(ex.rs_analyze, 'needed_claims', lambda label: {'h01': {'c1'}})
    monkeypatch.setattr(ex.run, 'error_scene', lambda corpus, p: 's2')
    monkeypatch.setattr(ex.rs_analyze, 'OLD9', {'h01'})
    corpus = _oz_corpus()
    assert ex.errors_of(corpus, 'heldout', 'x') == {'h01': {'scene': 's2', 'needed': [], 'old': False}}
    assert ex.errors_of(corpus, 'dev', 'x') == {'h01': {'scene': 's2', 'needed': ['c1'], 'old': True}}
