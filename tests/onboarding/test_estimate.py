"""ONBOARDING-WIZARD (spec 2026-12-05 §6, step 6): the expected price beside the formula's upper bound."""
from datetime import timedelta

from storygen.billing.models import ENDPOINTS, Tariff, utcnow

from storygen.onboarding.estimate import expected_usd, extract_calls
from storygen.providers.models import ProviderSettings, RoleSettings
from storygen.storage.repository import Repository

ROLE = RoleSettings(provider=ProviderSettings(provider='openrouter', model='synthetic/memory', base_url=ENDPOINTS['openrouter'],
                                              key_env='OPENROUTER_API_KEY'), context_tokens=262144)


def priced(tmp_path, input='1', output='2'):
    repo = Repository(tmp_path)
    now = utcnow()
    repo.billing('tariff_set', tariff=Tariff(provider='openrouter', model='synthetic/memory', base_url=ENDPOINTS['openrouter'],
                                             input_per_million=input, output_per_million=output, source='https://openrouter.ai/api/v1/models',
                                             kind='official', fetched_at=now.isoformat(),
                                             expires_at=(now + timedelta(days=1)).isoformat()).model_dump(mode='json'))
    return repo


def test_formula(tmp_path):
    # input 10000 × 1.4 + 2000 × 4 = 22 000 tokens → 0.022; output 10000 × 1.4 × 0.25 = 3 500 → 0.007; 0.029 → 0.03
    assert expected_usd(priced(tmp_path), ROLE, 10000, 4) == '0.03'


def test_rounds_up_to_a_cent(tmp_path):
    assert expected_usd(priced(tmp_path, '0.01', '0.01'), ROLE, 100, 1) == '0.01'


def test_no_tariff_none(tmp_path):
    assert expected_usd(Repository(tmp_path), ROLE, 10000, 4) is None


def test_extract_calls():
    assert extract_calls(8000) == 6 and extract_calls(12000) == 8 and extract_calls(0) == 2
