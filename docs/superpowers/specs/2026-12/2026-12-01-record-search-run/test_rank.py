"""Тести порядку файлу рангів. Запуск: <.venv>/Scripts/python -m pytest <ця тека>/test_rank.py -q"""
import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location('record_rank', Path(__file__).resolve().parent / 'rank.py')
rk = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rk)

LEXICAL = ['a', 'b', 'c', 'd', 'e']


def test_a_scene_without_own_records_keeps_the_lexical_order():
    assert rk.scene_order(LEXICAL, []) == LEXICAL
    assert rk.rank_scene(None, {'candidates': [{'claim': c, 'text': c} for c in LEXICAL], 'own': []}) == LEXICAL


def test_records_go_round_robin_then_the_lexical_tail():
    order = rk.scene_order(LEXICAL, [['d', 'e', 'a', 'b', 'c'], ['e', 'c', 'a', 'b', 'd']])
    assert order == ['d', 'e', 'c', 'a', 'b']


class FakeDense:
    """Vectors as given: fact and record texts are keys of VECS (unit vectors), no prefixes."""
    p = q = ''
    VECS = {'a': (1.0, 0.0), 'b': (0.0, 1.0), 'c': (0.6, 0.8), 'r1': (0.0, 1.0), 'r2': (1.0, 0.0)}

    def vectors(self, texts, prefix):
        import numpy as np
        return [np.array(self.VECS[t]) for t in texts]


def test_rank_scene_orders_each_record_by_similarity_then_round_robin():
    import pytest
    pytest.importorskip('numpy')
    scene = {'candidates': [{'claim': c, 'text': c} for c in ('a', 'b', 'c')], 'own': ['r1', 'r2']}
    # r1 ranks b, c, a; r2 ranks a, c, b -> round robin b, a, c
    assert rk.rank_scene(FakeDense(), scene) == ['b', 'a', 'c']
    assert rk.rank_scene(FakeDense(), {'candidates': [], 'own': ['r1']}) == []


def test_short_rankings_are_completed_by_the_lexical_order():
    assert rk.scene_order(LEXICAL, [['e']]) == ['e', 'a', 'b', 'c', 'd']
