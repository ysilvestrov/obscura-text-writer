"""FACT-CHECK-S01: the requests of the four stages equal the ones the bench measured (entity variant, prompt v2)."""
import importlib.util
import sys
from pathlib import Path

import pytest

from storygen.factcheck import buckets, judging, prompts, tagging
from storygen.factcheck.models import Pair, Record, Tag

BENCH = Path(__file__).resolve().parents[2] / 'docs/superpowers/specs/2026-12/2026-12-01-fact-cards'
SCRIPTS = str(BENCH.parents[4] / 'scripts')  # cards.py imports the stand
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)
spec = importlib.util.spec_from_file_location('fact_cards_bench', BENCH / 'cards.py')
cards = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cards)

VERSIONS = {f'v_{i:03}': {'text': f'Fact number {i} about Anna', 'quote': f'quote {i}', 'origin': f'scene {i % 7 + 1}'} for i in range(170)}
VERSIONS |= {
    'v_own1': {'text': 'Anna is ten', 'quote': 'ten years old', 'origin': 'scene 9'},
    'v_own2': {'text': 'The mill burned', 'quote': 'the mill burned', 'origin': 'scene 9'},
    'v_old1': {'text': 'Anna is nine', 'quote': None, 'origin': 'earlier book'},
    'v_mill': {'text': 'The mill stands by the river', 'quote': 'by the river', 'origin': 'scene 2'}}
NAMES = {'v_own2': ['the mill', 'Anna'], 'v_mill': ['Mill']}
TAGS = {v: {'entities': NAMES.get(v, ['Anna']), 'category': 'other'} for v in VERSIONS}
CANON = {'the mill': 'Mill', 'Mill': 'Mill', 'Anna': 'Anna'}
SCENE = {'own': ['v_own1', 'v_own2'], 'past': [f'v_{i:03}' for i in range(170)] + ['v_old1', 'v_mill'], 'prior': {'v_own1': 'v_old1'}}
RECORDS = {k: Record(k, v['text'], v['quote'] or '', v['origin']) for k, v in VERSIONS.items()}
P_TAGS = {k: Tag(tuple(v['entities']), v['category']) for k, v in TAGS.items()}


def bench_requests():
    entity = cards.load_variants()['entity']
    return cards.arbiter_requests(cards.scene_buckets(SCENE, TAGS, CANON, entity), VERSIONS)


def product_requests():
    found = buckets.scene_buckets(SCENE['own'], SCENE['past'], SCENE['prior'], P_TAGS, CANON)
    return buckets.arbiter_requests(found, RECORDS, 'en')


@pytest.mark.req('FACT-CHECK')
def test_systems_and_schemas_equal_the_bench():
    cats = cards.load_categories()
    expected = {'fact_tags': (cards.tag_system(cats), cards.tag_schema(cats)), 'fact_canon': (cards.CANON_SYSTEM, cards.CANON_SCHEMA),
                'fact_arbiter': (cards.ARBITER_V2_SYSTEM, cards.ARBITER_V2_SCHEMA), 'fact_judge': (cards.FILTER_SYSTEM, cards.FILTER_SCHEMA)}
    assert {s: (prompts.stage_system(s, 'en', 'json_schema'), prompts.SCHEMAS[s]) for s in expected} == expected


@pytest.mark.req('FACT-CHECK')
def test_tag_and_canon_user_texts_equal_the_bench():
    sent = []

    class Transport:
        def call(self, stage, system, user, schema, label, salt=''):
            sent.append(user)
            return '{"groups": []}' if stage == 'card_canon' else '{"labels": [{"id": "v_own1", "entities": [], "category": "other"}]}'
    cards.tag_versions({'v_own1': VERSIONS['v_own1']}, cards.load_categories(), Transport())
    cards.canonicalize(['b', 'a', 'a'], Transport())
    assert sent == [tagging.tag_user([RECORDS['v_own1']], 'en'), tagging.canon_user(['b', 'a', 'a'], 'en')]


@pytest.mark.req('FACT-CHECK')
def test_arbiter_requests_equal_the_bench_entity_variant():
    expected = bench_requests()
    found = product_requests()
    assert [r.user for r in found] == [r['user'] for r in expected] and len(found) > 1
    assert [(r.s, r.b) for r in found] == [(r['s'], r['b']) for r in expected]
    assert any('Anna / * (part 2)' in r.user for r in found) and any('Mill / *' in r.user for r in found)


@pytest.mark.req('FACT-CHECK')
def test_judge_request_equals_the_bench():
    texts = {'scene 9': 'Anna was ten years old.\n\nthe mill burned', 'scene 2': 'First.\n\nIt stood by the river.\n\nLast.'}
    pairs = [{'own': 'v_own2', 'book': 'v_mill', 'explanation': 'burned', 'confidence': 40},
             {'own': 'v_own1', 'book': 'v_old1', 'explanation': 'age', 'confidence': 30}]
    expected = cards.filter_request('scene 9', pairs, VERSIONS, texts)
    items = [(Pair(p['own'], p['book'], p['explanation'], p['confidence']),
              judging.paragraph(texts.get(VERSIONS[p['book']]['origin'], ''), VERSIONS[p['book']]['quote'] or '')) for p in pairs]
    found = judging.judge_request('scene 9', texts['scene 9'], items, RECORDS, 'en')
    assert found.user == expected['user'] and judging.NO_TEXT['en'] == cards.NO_TEXT and cards.NO_TEXT in found.user
    assert [f'{own}|{book}' for own, book in found.keys] == expected['keys']
