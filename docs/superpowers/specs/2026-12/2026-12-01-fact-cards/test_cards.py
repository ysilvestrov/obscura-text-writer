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
    assert cls.hits == {'t01': 0} and cls.baskets[0] in ('planted', 'wrong_fact_place')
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
    monkeypatch.setattr(rp, 'transport', lambda model, label, client=None, effort=None: fake)
    assert rp.main(['arbiter', str(tmp_path / 'e.json'), '--label', 'x', '--model', rp.HAIKU, '--paid',
                    '--repeats', '1']) == 0
    out = json.loads((tmp_path / f'arbiter-{rp.HAIKU}.json').read_text(encoding='utf-8'))
    assert out['arms']['patched']['1']['s2'] == [{'own': 'o1', 'book': 'b1', 'explanation': 'eyes'}]
