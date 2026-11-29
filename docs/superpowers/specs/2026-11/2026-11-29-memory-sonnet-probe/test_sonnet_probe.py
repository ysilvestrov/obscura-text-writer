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


def test_verdict_q1_order():
    assert sp.verdict_q1(0.05, 5, 0.9) == 'ні'
    assert sp.verdict_q1(0.6, 4, 0.7) == 'так'
    assert sp.verdict_q1(0.2, 2, 0.3) == 'частково'
    assert sp.verdict_q1(0.6, 3, 0.8) == 'частково'


def test_verdict_q2_order():
    assert sp.verdict_q2(0.09, 0.8, 0) == 'ні'
    assert sp.verdict_q2(0.3, 0.7, 1) == 'частково'
    assert sp.verdict_q2(0.3, 0.7, 0) == 'так'


def test_complete_reps_stops_at_first_incomplete_repeat():
    ps = [('control_new', 'x', 'sonnet_v0'), ('control_new', 'y', 'sonnet_v0')]
    rows = {(sc, so, sn, r): {} for sc, sn, so in ps for r in range(3)}
    del rows[('control_new', 'sonnet_v0', 'y', 2)]
    assert sp.complete_reps(rows, ps) == 2


def _v(scene, rep, facts):
    return {'scene': scene, 'rep': rep, 'facts': facts, 'records': []}


def test_share_counts_only_reps_below_n_and_skips_known():
    vs = [_v('x', 0, {'a': {'present': True, 'sources': ['sonnet_v0'], 'already_in_memory': False},
                      'k': {'present': True, 'sources': ['sonnet_v0'], 'already_in_memory': True}}),
          _v('x', 1, {'a': {'present': False, 'sources': [], 'already_in_memory': False},
                      'k': {'present': False, 'sources': [], 'already_in_memory': False}}),
          _v('x', 2, {'a': {'present': True, 'sources': ['sonnet_v0'], 'already_in_memory': False},
                      'k': {'present': False, 'sources': [], 'already_in_memory': False}})]
    assert sp.share(vs, 'sonnet_v0', 2) == 0.5
    assert sp.share(vs, 'haiku_v0', 3) == 0.0


def test_patches_passed_needs_two_thirds_of_n():
    vs = [_v('s', r, {'d13': {'present': r < 2, 'sources': ['sonnet_v0'] if r < 2 else [], 'already_in_memory': False}})
          for r in range(3)]
    assert sp.patches_passed(vs, 'sonnet_v0', 3) == ['d13']
    assert sp.patches_passed(vs, 'sonnet_v0', 1) == ['d13']
    vs[0]['facts']['d13'] = {'present': False, 'sources': [], 'already_in_memory': False}
    assert sp.patches_passed(vs, 'sonnet_v0', 3) == []


def test_ingest_missing_repeat_names_scene():
    import pytest
    mapping = {'x': {'facts': ['a'], 'reps': {'0': {'r01': 'sonnet_v0'}, '1': {'r01': 'haiku_v0'}}}}
    answer = {'judgements': [{'scene': 'x', 'rep': 0, 'facts': {'a': {'present': True, 'records': ['r01'],
                                                                    'already_in_memory': False}},
                              'records': {'r01': {'supported': True, 'duplicate_of': None}}}]}
    with pytest.raises(SystemExit, match='x повтор 1'):
        sp.ingest_rows('control_new', mapping, answer)


def test_raw_facts_fetches_only_rejected_answers():
    rows = {('control_new', 'sonnet_v0', 'x', 0): {'records': [{'category': 'facts', 'operation': 'add', 'text': 'a'}]},
            ('control_new', 'sonnet_v0', 'y', 0): {'records': [], 'error': 'output_limit: cut'},
            ('control_new', 'sonnet_v0', 'z', 0): {'records': [], 'error': 'MemoryViolations: timeline.add'}}
    asked = []

    def fetch(scene, rep):
        asked.append(scene)
        return ['f1', 'f2', 'f3']
    assert sp.raw_facts_per_answer(rows, 1, fetch) == [1, 0, 3]
    assert asked == ['z']


def test_judge_reps_only_complete_repeats():
    rows = {(sc, so, sn, r): {} for sc, sn, so in sp.pairs() for r in range(3)}
    del rows[('control_new', 'sonnet_pass', 'anne2-030', 2)]
    assert list(sp.judge_reps(rows)) == [0, 1]


def test_known_keys_ignores_dropped_repeats():
    vs = [_v('x', 0, {'a': {'present': False, 'sources': [], 'already_in_memory': False}}),
          _v('x', 2, {'a': {'present': False, 'sources': [], 'already_in_memory': True}})]
    assert sp.known_keys(vs, 2) == set()
    assert sp.known_keys(vs, 3) == {'a'}


# --- правки за крос-рев'ю PR ---
import pytest


def test_pairs_exact_scene_source_combinations():
    expected = {('patches', sc, so) for sc in sp.PATCH_SCENES for so in ('haiku_v0', 'sonnet_v0')} | \
               {('control_new', sc, so) for sc in sp.CONTROL_SCENES for so in sp.SOURCES}
    assert len(sp.pairs()) == len(set(sp.pairs())) == len(expected)
    assert set(sp.pairs()) == expected
    assert set(sp.PATCH_SCENES) == {'anne1-002', 'anne1-004', 'anne1-007', 'anne1-012', 'anne1-025'}


def test_ingest_rejects_duplicate_judgements():
    mapping = {'s1': {'facts': {'f1': {}}, 'reps': {'0': {'r1': 'sonnet_pass'}}}}
    j = {'scene': 's1', 'rep': 0, 'facts': {'f1': {'present': True, 'already_in_memory': False, 'records': ['r1']}},
         'records': {'r1': {'supported': True, 'duplicate_of': None}}}
    j2 = {**j, 'facts': {'f1': {'present': False, 'already_in_memory': False, 'records': []}}}
    with pytest.raises(SystemExit, match='s1'):
        sp.ingest_rows('control_new', mapping, {'judgements': [j, j2]})


def test_verdict_coverage_rejects_missing_repeat_and_zero_reps():
    verdicts = {'patches': [{'scene': sc, 'rep': r} for sc in sp.PATCH_SCENES for r in range(3)],
                'control_new': [{'scene': sc, 'rep': r} for sc in sp.CONTROL_SCENES for r in range(2)]}
    sp.check_verdict_coverage(verdicts, 2)
    with pytest.raises(SystemExit, match='control_new'):
        sp.check_verdict_coverage(verdicts, 3)
    with pytest.raises(SystemExit):
        sp.check_verdict_coverage(verdicts, 0)


def test_persisted_row_must_match_reconstruction():
    a = {'records': [{'category': 'facts', 'operation': 'add', 'text': 'x'}], 'dropped': 0}
    assert sp.same_row(a, dict(a))
    assert not sp.same_row(a, {**a, 'records': []})
    assert not sp.same_row(a, {**a, 'error': 'E'})
    assert not sp.same_row(a, {**a, 'dropped': 1})


def test_paid_rows_include_incomplete_repeats():
    rows = {('control_new', 'sonnet_v0', 'x', 0): {'usd': '1', 'cached': False},
            ('control_new', 'sonnet_v0', 'x', 2): {'usd': '0.5', 'cached': False},
            ('control_new', 'haiku_v0', 'x', 0): {'usd': '0', 'cached': True}}
    assert [r['usd'] for r in sp.paid_rows(rows, 'sonnet_v0')] == ['1', '0.5']
    assert sp.paid_rows(rows, 'haiku_v0') == []
