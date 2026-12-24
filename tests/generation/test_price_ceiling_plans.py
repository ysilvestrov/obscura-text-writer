"""BUDGET-001: every upper bound is priced at OpenRouter's ceiling, every usual price at the catalog rate."""
from datetime import timedelta
from types import SimpleNamespace

import pytest

from storygen.billing.models import Tariff, utcnow
from storygen.billing.service import save_tariff, set_limit
from storygen.characters.extract_plan import extract_plan
from storygen.generation import fact_check_plan, facts_plan, literary_plan
from storygen.generation.audit_cost import plan_bound, role_calls, upper_bound
from storygen.generation.memory_build import memory_cost
from storygen.generation.readiness import preview
from storygen.onboarding.estimate import expected_usd
from storygen.storage.repository import Repository
from tests.characters.test_extract_plan import WORDS, cloud_role
from tests.generation.test_audit_cost import cloud
from tests.generation.test_memory_build import rebuild, written_book

OPENROUTER = 'https://openrouter.ai/api/v1'
REQUEST = SimpleNamespace(api_request={'model': 'm'}, estimated_tokens=100)  # 13 bytes of JSON


def save(repo, ceiling=('10', '20', '0')):
    """$1/$2 per million in the catalog; the ceiling is ten times that."""
    save_tariff(repo, Tariff(provider='openrouter', model='cloud-model', base_url=OPENROUTER, input_per_million='1', output_per_million='2',
        source='catalog', kind='official', expires_at=(utcnow() + timedelta(days=1)).isoformat(), ceiling_input_per_million=ceiling[0],
        ceiling_output_per_million=ceiling[1], ceiling_request_usd=ceiling[2]))


# A call of `cloud()`: 1000 * 4 + 256 input tokens and 1000 output tokens, $0.06256 at the ceiling.
@pytest.mark.req('BUDGET-001')
@pytest.mark.parametrize('bound, expected', [
    (lambda repo: upper_bound(repo, cloud(), 3)['total_usd'], '0.1877'),
    (lambda repo: plan_bound(repo, [role_calls(cloud(), 3)])['total_usd'], '0.1877'),
    (lambda repo: memory_cost(repo, cloud(), [10])['total_usd'], '0.1252'),
    (lambda repo: facts_plan.call_price(repo, cloud())[0], facts_plan.PASS_INPUT_TOKENS * 10_000 + 1000 * 20_000),
    (lambda repo: fact_check_plan.stage_prices(repo, {'fact_judge': cloud()})[0]['fact_judge'],
     fact_check_plan.LIMITS['fact_judge'].input_tokens * 10_000 + 1000 * 20_000),
    (lambda repo: literary_plan._cost(repo, cloud(), [REQUEST], [2])['total_usd'], '0.0454'),
])
def test_every_bound_uses_the_ceiling(tmp_path, bound, expected):
    repo = Repository(tmp_path)
    save(repo)
    assert bound(repo) == expected


@pytest.mark.req('BUDGET-001')
@pytest.mark.parametrize('typical, expected', [
    # ceil(40 000 bytes / 2.4) = 16 667 tokens in, 1000 out: $0.018667
    (lambda repo: facts_plan._cost(repo, cloud(), [40_000], 1)['typical_usd'], '0.0187'),
    # 0.6 of 5 scenes = 3 calls of 5600 in, 170 out: $0.01782
    (lambda repo: fact_check_plan._cost(repo, {'fact_judge': cloud()}, {'fact_judge': 1}, 0, 5)['typical_usd'], '0.0179'),
    # 100 in, 1000 out: $0.0021
    (lambda repo: literary_plan._cost(repo, cloud(), [REQUEST], [2])['typical_usd'], '0.0021'),
    # 10 000 words * 2.6 + 3 * 2000 = 32 000 in, 6500 out: $0.045
    (lambda repo: expected_usd(repo, cloud(), 10_000, 3), '0.05'),
])
def test_typical_prices_keep_the_catalog_rate(tmp_path, typical, expected):
    repo = Repository(tmp_path)
    save(repo)
    assert typical(repo) == expected


@pytest.mark.req('BUDGET-001')
@pytest.mark.parametrize('plan', [
    lambda repo, story, scene: preview(repo, rebuild(story, scene)),
    lambda repo, story, scene: extract_plan(repo, story.id),
])
def test_a_changed_ceiling_changes_the_plan_fingerprints(tmp_path, plan):
    repo, story, scenes = written_book(tmp_path, [WORDS], memory_role=cloud_role())
    set_limit(repo, 'story:' + story.id, '100', 0)
    save(repo)
    shown = plan(repo, story, scenes[0])
    save(repo, ('10', '20', '0.000000001'))  # too little to change the shown sum
    again = plan(repo, story, scenes[0])
    assert shown['ready'] is True, shown['reason']
    assert again['cost'] == shown['cost']
    assert again['plan_fingerprint'] != shown['plan_fingerprint']
