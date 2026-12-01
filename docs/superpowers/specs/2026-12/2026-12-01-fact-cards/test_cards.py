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
