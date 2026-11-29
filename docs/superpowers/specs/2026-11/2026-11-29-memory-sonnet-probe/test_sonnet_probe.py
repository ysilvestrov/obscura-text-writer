"""Тести чистих функцій проби Sonnet. Запуск: .venv/Scripts/python -m pytest <ця тека>/test_sonnet_probe.py -q"""
import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location('sonnet_probe', Path(__file__).resolve().parent / 'sonnet_probe.py')
sp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sp)


def test_rep_major_orders_by_repeat():
    assert sp.rep_major(['a', 'b'], 3) == [('a', 0), ('b', 0), ('a', 1), ('b', 1), ('a', 2), ('b', 2)]


def test_pairs_cover_patches_v0_and_control_all_sources():
    pairs = sp.pairs()
    assert len(pairs) == 5 * 2 + 6 * 4
    assert {s for scope, _, s in pairs if scope == 'patches'} == {'haiku_v0', 'sonnet_v0'}
    assert {s for scope, _, s in pairs if scope == 'control_new'} == set(sp.SOURCES)
