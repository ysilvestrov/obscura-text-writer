"""Тести чистих функцій судді пам'яті K1f. Запуск: <.venv>/Scripts/python -m pytest <ця тека>/test_fact_judge.py -q"""
import importlib.util
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location('fact_judge', Path(__file__).resolve().parent / 'fact_judge.py')
fj = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fj)

BY_CONFIG = {
    'K1': [('mc_a', 'Anne lives at Green Gables.'), ('mc_b', 'Marilla knits.')],
    'K1f': [('mc_a', 'Anne lives at Green Gables.'), ('mc_b', 'Marilla knits.'),
            ('mc_c', 'Anne looked after three pairs of Hammond twins.'), ('mc_d', 'The asylum is in Hopeton.')],
    'K4': [('mc_a', 'Anne lives at Green Gables.'), ('mc_e', 'I used to get so tired carrying them about.')],
}


def test_pool_has_only_id_and_text_and_merges_duplicates():
    records, mapping = fj.pool('d01', BY_CONFIG)
    assert all(set(r) == {'id', 'text'} for r in records)
    assert len(records) == 5  # mc_a and mc_b are shared
    shared = next(i for i, m in mapping.items() if m['claims'].get('K4') == 'mc_a')
    assert sorted(mapping[shared]['configs']) == ['K1', 'K1f', 'K4']


def test_pool_order_does_not_group_by_source_and_is_stable():
    records, mapping = fj.pool('d01', BY_CONFIG)
    order = [tuple(sorted(mapping[r['id']]['configs'])) for r in records]
    assert order != sorted(order) and order != sorted(order, reverse=True)
    assert fj.pool('d01', BY_CONFIG) == (records, mapping)


def mapping_for(patch='d01'):
    _, records = fj.pool(patch, BY_CONFIG)
    return {patch: {'error_scene': 'anne2-005', 'records': records}, 'd02': 'n/a'}


def rid(mapping, claim, patch='d01'):
    return next(i for i, m in mapping[patch]['records'].items() if claim in m['claims'].values())


def test_ingest_missing_patch_stops():
    m = mapping_for()
    with pytest.raises(SystemExit, match='d01'):
        fj.ingest({'judgements': []}, m)


def test_ingest_rejects_unknown_record_and_non_bool():
    m = mapping_for()
    with pytest.raises(SystemExit):
        fj.ingest({'judgements': [{'patch': 'd01', 'present': True, 'records': ['r999']}]}, m)
    with pytest.raises(SystemExit):
        fj.ingest({'judgements': [{'patch': 'd01', 'present': 'yes', 'records': []}]}, m)


def test_extraction_loss_counts_detail_only_in_k1f_as_k1_loss():
    m = mapping_for()
    v = fj.ingest({'judgements': [{'patch': 'd01', 'present': True, 'records': [rid(m, 'mc_c')]}]}, m)
    assert fj.extraction_loss(v, m, 'K1') == 1
    assert fj.extraction_loss(v, m, 'K1f') == 0
    assert fj.extraction_loss(v, m, 'K4') == 1


def test_in_input_follows_claim_ids_of_the_error_scene():
    m = mapping_for()
    v = fj.ingest({'judgements': [{'patch': 'd01', 'present': True, 'records': [rid(m, 'mc_c')]}]}, m)
    assert fj.in_input(v, m, 'K1f', {'anne2-005': {'claim_ids': ['mc_c']}}) == {'d01': True}
    assert fj.in_input(v, m, 'K1f', {'anne2-005': {'claim_ids': ['mc_a']}}) == {'d01': False}
    assert fj.in_input(v, m, 'K1', {'anne2-005': {'claim_ids': ['mc_c']}}) == {'d01': None}  # not in K1 memory


def test_verdict_order():
    assert fj.verdict(2, 0, 0.44, 0.67, 0.1, 0.1, inconclusive=True) == 'непереконливо'
    assert fj.verdict(0, 0, 0.44, 0.67, 0.1, 0.1, inconclusive=False) == 'не перевірювана'
    assert fj.verdict(2, 2, 0.44, 0.67, 0.1, 0.1, inconclusive=False) == 'ні'
    assert fj.verdict(2, 0, 0.44, 0.556, 0.1, 0.5, inconclusive=False) == 'так'
    assert fj.verdict(2, 0, 0.44, 0.50, 0.1, 0.1, inconclusive=False) == 'частково'
    assert fj.verdict(2, 0, 0.44, 0.67, 0.1, 0.7, inconclusive=False) == 'частково'
    assert fj.verdict(2, 1, 0.44, 0.67, 0.1, 0.1, inconclusive=False) == 'частково'


def test_inconclusive_on_fact_scene_failure_or_share():
    assert fj.inconclusive({'patched': ['anne1-025'], 'control': []}, {'anne1-025'}, {'patched': 100, 'control': 100})
    assert fj.inconclusive({'patched': [f's{i}' for i in range(11)], 'control': []}, {'x'}, {'patched': 100, 'control': 100})
    assert not fj.inconclusive({'patched': ['s1'], 'control': ['s1']}, {'x'}, {'patched': 100, 'control': 100})


def test_inconclusive_share_counts_each_arm_against_its_own_scenes():
    """8 of 61 scenes fail in both arms (same scene ids): 13% of an arm, not 8 of 122."""
    failed = [f's{i}' for i in range(8)]
    assert fj.inconclusive({'patched': failed, 'control': failed}, {'x'}, {'patched': 61, 'control': 61})


def test_pass_costs_count_only_the_pass_calls():
    rows = [{'model': 'claude-sonnet-5-5', 'label': 'pass:a', 'cached': False, 'usd': '0.05', 'prompt': 100, 'completion': 10},
            {'model': 'claude-sonnet-5-5', 'label': 'pass:b', 'cached': True, 'usd': '0', 'prompt': 0, 'completion': 0,
             'orig_usd': '0.04'},
            {'model': 'claude-haiku-5-5', 'label': 'memory:a', 'cached': False, 'usd': '0.01', 'prompt': 50, 'completion': 5}]
    got = fj.pass_costs(rows)
    assert got == {'calls': 2, 'paid_calls': 1, 'usd_paid': '0.05', 'usd_incl_cached': '0.09',
                   'prompt_avg': 100, 'completion_avg': 10}


def test_stopped_before_ignores_a_partial_older_than_the_results(tmp_path):
    import os
    (tmp_path / 'partial.json').write_text('{"complete": false}', encoding='utf-8')
    (tmp_path / 'results.json').write_text('{}', encoding='utf-8')
    os.utime(tmp_path / 'partial.json', (1000, 1000))
    assert fj.stopped_before(tmp_path) is None
    os.utime(tmp_path / 'partial.json', (9_999_999_999, 9_999_999_999))
    assert fj.stopped_before(tmp_path) == {'complete': False}
    (tmp_path / 'partial.json').unlink()
    assert fj.stopped_before(tmp_path) is None


def test_inconclusive_on_memory_failure_at_a_fact_scene_or_a_budget_stop():
    none = {'patched': [], 'control': []}
    scenes = {'patched': 100, 'control': 100}
    assert fj.inconclusive(none, {'anne1-025'}, scenes, memory_failed=['anne1-025'])
    assert not fj.inconclusive(none, {'anne1-025'}, scenes, memory_failed=['anne2-022'])
    assert fj.inconclusive(none, {'x'}, scenes, stopped=True)


def test_pass_costs_count_a_cached_key_already_paid_once():
    rows = [{'model': 'm', 'label': 'pass:a', 'key': 'k1', 'cached': False, 'usd': '0.05', 'prompt': 100, 'completion': 10},
            {'model': 'm', 'label': 'pass:a', 'key': 'k1', 'cached': True, 'usd': '0', 'orig_usd': '0.05',
             'prompt': 0, 'completion': 0}]
    assert fj.pass_costs(rows)['usd_incl_cached'] == '0.05'


def test_run_configs_judges_only_the_configs_the_run_built():
    assert fj.run_configs({'build_stats': {'K1:patched': {}, 'K1:control': {}, 'K1f:patched': {}}}) == ('K1', 'K1f')
    assert fj.run_configs({'build_stats': {'K1:patched': {}, 'K1f:patched': {}, 'K4:patched': {}}}) == ('K1', 'K1f', 'K4')
