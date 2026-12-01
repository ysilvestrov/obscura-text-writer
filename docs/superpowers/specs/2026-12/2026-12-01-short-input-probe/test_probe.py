"""Тести офлайн-проби короткого входу (без моделей)."""
import importlib.util
from pathlib import Path

APP = Path(__file__).resolve().parent


def _load(name):
    spec = importlib.util.spec_from_file_location(f'si_{name}', APP / f'{name}.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


cov = _load('coverage')


def test_best_rank_takes_the_first_needed_claim():
    assert cov.best_rank(['a', 'b', 'c'], ['c', 'b']) == 2
    assert cov.best_rank(['a'], ['x']) is None


def test_choose_follows_the_rule():
    table = {k: {20: 5, 40: 16, 80: 18} for k in ('S', 'SL', 'SN')}
    assert cov.choose(table, ('S', 'SL', 'SN')) == {'method': 'S', 'M': None, 'paid_run': False}
    table['SL'] = {20: 12, 40: 20, 80: 22}
    assert cov.choose(table, ('S', 'SL', 'SN')) == {'method': 'SL', 'M': 40, 'paid_run': True}


def test_entity_and_hybrid_orders():
    import pytest
    pytest.importorskip('numpy')  # rank.py imports the RAG probe module lazily; only order helpers are used here
    r1 = _load('rank')
    assert r1.hybrid_order(['a', 'b', 'c'], ['b', 'd', 'a']) == ['a', 'b', 'd', 'c']
    assert r1.entity_order(['a', 'b', 'c'], {'a': set(), 'b': {'Gil'}, 'c': {'Gil'}}, {'Gil'}) == ['b', 'c', 'a']
