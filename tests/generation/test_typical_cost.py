"""TYPICAL-COST: the expected price of planned calls. The tariff is $1/M in and $2/M out; `cloud()` caps the output at 1000."""
from decimal import Decimal

import pytest

from storygen.domain import StoryCreate
from storygen.generation import typical_cost
from storygen.generation.audit_cost import plan_bound, role_calls, upper_bound
from storygen.generation.typical_cost import TYPICAL_TOKENS, expected_passes, rounded_usd, typical_usd
from storygen.providers.models import ProviderSettings, RoleSettings
from storygen.storage.repository import Repository
from tests.billing.paid_calls import paid
from tests.generation.test_audit_cost import cloud, tariff


@pytest.fixture
def book(tmp_path):
    repo = Repository(tmp_path)
    tariff(repo)
    return repo, repo.create_story(StoryCreate(title='Книга')).id


def usual(repo, *calls, total='10.0000'):
    return typical_usd(repo, list(calls), total)


@pytest.mark.req('TYPICAL-COST')
def test_three_calls_make_a_history_and_its_median_prices_the_run(book):
    repo, story = book
    for tokens in [(10_000, 100), (30_000, 900), (900_000, 200)]:
        paid(repo, story, 'memory', tokens)
    # medians 30 000 in and 200 out: $0.0304 a call, two calls $0.0608
    assert usual(repo, role_calls(cloud(), 2, stage='memory')) == '0.07'


@pytest.mark.req('TYPICAL-COST')
def test_two_calls_leave_the_table(book):
    repo, story = book
    for _ in range(2):
        paid(repo, story, 'memory', (900_000, 900))
    # the table: 8500 in and 1000 out, $0.0105 a call, three calls $0.0315
    assert usual(repo, role_calls(cloud(), 3, stage='memory')) == '0.04'


@pytest.mark.req('TYPICAL-COST')
def test_half_a_token_is_rounded_up(book):
    repo, story = book
    for size in (1, 1, 2, 2):
        paid(repo, story, 'memory', (size, 0))
    # the median of the input is 1.5, so 2 tokens a call: a hundred calls are 200 tokens, $0.0002
    assert usual(repo, role_calls(cloud(), 100, stage='memory')) == '0.0002'


@pytest.mark.req('TYPICAL-COST')
def test_the_output_is_no_longer_than_the_role_allows(book):
    # the table says 9400 out for a rewrite, the role 1000: 29 000 + 2 * 1000 = $0.031
    assert usual(book[0], role_calls(cloud(), 1, stage='rewrite')) == '0.04'


@pytest.mark.req('TYPICAL-COST')
def test_only_the_expected_calls_are_counted(book):
    # edit: 4400 in and 1000 out, $0.0064 a call; three of five
    assert usual(book[0], role_calls(cloud(), 5, stage='edit', expected=3)) == '0.02'
    assert usual(book[0], role_calls(cloud(), 5, stage='edit', expected=0)) is None


@pytest.mark.req('TYPICAL-COST')
@pytest.mark.parametrize('total, shown', [('0.0140', '0.0105'), ('0.0200', '0.02'), ('0.0050', '0.0050')])
def test_the_shown_sum_never_passes_the_bound(book, total, shown):
    assert usual(book[0], role_calls(cloud(), 1, stage='memory'), total=total) == shown


@pytest.mark.req('TYPICAL-COST')
def test_a_stage_without_any_data_leaves_the_whole_run_without_a_typical_sum(book):
    repo, story = book
    calls = [role_calls(cloud(), 1, stage='memory'), role_calls(cloud(), 1, stage='memory_entities')]
    assert usual(repo, *calls) is None
    for _ in range(3):
        paid(repo, story, 'memory_entities', (1_500, 0))
    assert usual(repo, *calls) == '0.02'  # $0.0105 + $0.0015 = $0.012


@pytest.mark.req('TYPICAL-COST')
def test_local_calls_have_no_price_and_do_not_hide_the_cloud_ones(book):
    local = role_calls(RoleSettings(provider=ProviderSettings(model='local-model')), 4, stage='memory_entities')
    assert usual(book[0], local) is None
    assert usual(book[0], local, role_calls(cloud(), 1, stage='memory')) == '0.02'


@pytest.mark.req('TYPICAL-COST')
def test_no_tariff_no_bound_and_no_calls_give_no_sum(book, tmp_path):
    repo, _ = book
    assert usual(repo, role_calls(cloud(model='unpriced'), 1, stage='memory')) is None
    assert usual(repo, role_calls(cloud(), 1, stage='memory'), total=None) is None
    assert usual(repo) is None


@pytest.mark.req('TYPICAL-COST')
def test_an_unreadable_ledger_leaves_the_table(book, monkeypatch):
    def broken(_repo):
        raise OSError('ledger')
    monkeypatch.setattr(typical_cost, 'recent_usage', broken)
    assert usual(book[0], role_calls(cloud(), 1, stage='memory')) == '0.02'


@pytest.mark.req('TYPICAL-COST')
def test_the_bound_carries_the_typical_sum_without_the_retries(book):
    call = role_calls(cloud(max_input_chars=80_000), 1, stage='memory')
    # a call is bounded by 80 000 * 4 + 256 in and 1000 out, $0.322256; the retry doubles the bound only
    assert plan_bound(book[0], [call], [[call]]) == {
        'per_call_usd': '0.3223', 'total_usd': '0.6446', 'typical_usd': '0.02', 'reason': None}
    assert upper_bound(book[0], cloud(max_input_chars=80_000), 4, {'audit_prose': 1, 'audit_brief': 2}) == {
        'per_call_usd': '0.3223', 'total_usd': '1.2891', 'typical_usd': '0.02', 'reason': None}  # 7460 + 2 * 5620 = $0.0187


@pytest.mark.req('TYPICAL-COST')
@pytest.mark.parametrize('limit, left, expected', [(5, 5, 3), (2, 2, 2), (1, 1, 1), (5, 4, 2), (5, 2, 1), (5, 1, 1), (5, 0, 0), (2, 1, 1), (3, 5, 3)])
def test_an_editor_loop_expects_three_passes_and_at_least_one_more(limit, left, expected):
    assert expected_passes(limit, left) == expected


@pytest.mark.req('TYPICAL-COST')
@pytest.mark.parametrize('amount, shown', [('0.0100001', '0.02'), ('0.01', '0.01'), ('0.00991', '0.0100'), ('0.00001', '0.0001'), ('2.5', '2.50')])
def test_sums_are_rounded_up_to_a_cent_or_to_a_hundredth_of_it(amount, shown):
    assert rounded_usd(Decimal(amount)) == shown


@pytest.mark.req('TYPICAL-COST')
def test_the_table_is_the_one_of_the_design():
    assert TYPICAL_TOKENS == {
        'edit': (4400, 2200), 'memory': (8500, 1000), 'brief': (16900, 750), 'draft': (17600, 2500), 'place_setting': (3200, 180),
        'audit_prose': (7300, 80), 'audit_brief': (5500, 60), 'audit_memory': (6700, 130), 'literary': (23300, 14400),
        'rewrite': (29000, 9400), 'character_extract': (12000, 490), 'publication_suggest': (28400, 1600), 'prepare': (9200, 5800),
        'timeline_summary': (1500, 1100), 'place_compare': (3200, 180)}
