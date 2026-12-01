"""K1f with --fact-select N: all K1 records plus the N pass facts nearest to the scene text (spec 2026-11-30-fact-selection-run)."""
from types import SimpleNamespace

from tests.continuity_bench.test_cb_fact_pass import PassTransport  # noqa: F401
from tests.continuity_bench.test_cb_inputs import BOOKS, B1_TEXT, FakeTransport, build, scene


def three_scenes():
    return [scene('b1', 1, B1_TEXT), scene('b1', 2, B1_TEXT.replace('June', 'July')),
            scene('b1', 3, 'The amethyst brooch was found in August.')]


def built_pair(scenes):
    k1 = build(scenes, BOOKS[:1], 'K1', FakeTransport(), cast=None, bible=None, patches=[])
    k1f = build(scenes, BOOKS[:1], 'K1f', FakeTransport(), cast=None, bible=None, patches=[], pass_transport=PassTransport())
    return k1, k1f


def item(claim, text):
    return SimpleNamespace(claim_id=claim, text=text, source_scene=0)


def test_lexical_rank_by_shared_words_ties_by_claim_id():
    from continuity_bench.selection import lexical_rank
    items = [item('mc_b', 'Marilla knits shawls.'), item('mc_a', 'Marilla knits shawls.'),
             item('mc_c', 'The amethyst brooch belongs to Marilla.'), item('mc_d', 'Gilbert teases Anne.')]
    ranked = [i.claim_id for i in lexical_rank(items, 'Marilla could not find the amethyst brooch anywhere.')]
    assert ranked[0] == 'mc_c' and ranked[1:3] == ['mc_a', 'mc_b'] and ranked[-1] == 'mc_d'
    assert [i.claim_id for i in lexical_rank(list(reversed(items)), 'Marilla could not find the amethyst brooch anywhere.')] == ranked


def test_fact_select_keeps_every_k1_record_and_at_most_n_pass_facts():
    from continuity_bench.selection import check_input
    scenes = three_scenes()
    k1, k1f = built_pair(scenes)
    last = scenes[-1]
    _, k1_ids = check_input(last, k1, 'K1', None)
    _, full_ids = check_input(last, k1f, 'K1f', None)
    _, one = check_input(last, k1f, 'K1f', None, fact_select=(1, k1))
    _, many = check_input(last, k1f, 'K1f', None, fact_select=(1000, k1))
    assert set(k1_ids) <= set(one) and len(set(one) - set(k1_ids)) == 1
    assert len(set(full_ids) - set(k1_ids)) > 1
    assert many == full_ids
    assert [c for c in full_ids if c in set(one)] == one  # product order kept


def test_fact_select_picks_the_pass_fact_nearest_to_the_scene():
    from continuity_bench.selection import check_input
    scenes = three_scenes()
    k1, k1f = built_pair(scenes)
    text, _ = check_input(scenes[-1], k1f, 'K1f', None, fact_select=(1, k1))
    assert 'the brooch is amethyst' in text and 'Green Gables stands near Avonlea' not in text


def test_without_fact_select_the_input_is_unchanged():
    from continuity_bench.selection import check_input
    scenes = three_scenes()
    _, k1f = built_pair(scenes)
    assert check_input(scenes[-1], k1f, 'K1f', 80000) == check_input(scenes[-1], k1f, 'K1f', 80000, fact_select=None)


def test_run_check_passes_fact_select_to_the_input():
    from continuity_bench.check import run_check
    from tests.continuity_bench.test_cb_check import FakeTransport as CheckTransport
    scenes = three_scenes()
    k1, k1f = built_pair(scenes)
    full, sel = {}, {}
    run_check(scenes, k1f, 'K1f', CheckTransport(), repeat=1, inputs_log=full)
    run_check(scenes, k1f, 'K1f', CheckTransport(), repeat=1, inputs_log=sel, fact_select=(1, k1))
    assert len(sel[scenes[-1].id]['claim_ids']) < len(full[scenes[-1].id]['claim_ids'])


def test_fact_select_with_no_pass_facts_renders_exactly_the_k1_input_even_when_k1_is_trimmed():
    from continuity_bench.selection import check_input
    scenes = three_scenes()
    k1, k1f = built_pair(scenes)
    for budget in (None, 400, 200):
        assert check_input(scenes[-1], k1f, 'K1f', budget, fact_select=(0, k1)) == check_input(scenes[-1], k1, 'K1', budget)


# ---------------------------------------------------------------- ranking from a file (spec 2026-12-01-record-search-run)

def test_pass_candidates_are_the_k1f_items_outside_k1_in_lexical_order():
    from continuity_bench.selection import check_input, pass_candidates
    scenes = three_scenes()
    k1, k1f = built_pair(scenes)
    cands = pass_candidates(scenes[-1], k1f, k1)
    _, k1_ids = check_input(scenes[-1], k1, 'K1', None)
    _, full_ids = check_input(scenes[-1], k1f, 'K1f', None)
    assert {c for c, _ in cands} == set(full_ids) - set(k1_ids)
    assert 'amethyst' in cands[0][1]  # lexical order: the fact nearest to the scene first


def test_fact_select_takes_the_first_n_of_the_given_order_not_the_lexical_one():
    from continuity_bench.selection import check_input, pass_candidates
    scenes = three_scenes()
    k1, k1f = built_pair(scenes)
    order = [c for c, _ in reversed(pass_candidates(scenes[-1], k1f, k1))]
    _, k1_ids = check_input(scenes[-1], k1, 'K1', None)
    _, ids = check_input(scenes[-1], k1f, 'K1f', None, fact_select=(1, k1, order))
    assert set(ids) - set(k1_ids) == {order[0]}
    lexical = [c for c, _ in pass_candidates(scenes[-1], k1f, k1)]
    assert check_input(scenes[-1], k1f, 'K1f', None, fact_select=(1, k1, lexical)) == \
        check_input(scenes[-1], k1f, 'K1f', None, fact_select=(1, k1))


def test_an_order_that_is_not_a_permutation_of_the_pass_facts_is_refused():
    import pytest
    from continuity_bench.selection import check_input, pass_candidates
    scenes = three_scenes()
    k1, k1f = built_pair(scenes)
    order = [c for c, _ in pass_candidates(scenes[-1], k1f, k1)]
    for bad in (order[1:], order + [order[0]], order[:-1] + ['mc_unknown']):
        with pytest.raises(ValueError, match='permutation'):
            check_input(scenes[-1], k1f, 'K1f', None, fact_select=(1, k1, bad))
