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
    assert order[:3] == ['d', 'e', 'c'] and sorted(order) == LEXICAL and len(order) == len(LEXICAL)


def test_short_rankings_are_completed_by_the_lexical_order():
    assert rk.scene_order(LEXICAL, [['e']]) == ['e', 'a', 'b', 'c', 'd']
