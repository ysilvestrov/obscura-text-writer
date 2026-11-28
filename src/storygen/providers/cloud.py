"""Paid cloud providers: the ones that need an explicit budget, a tariff and a reserve before every call (BUDGET-001).

No imports on purpose: billing, providers and generation all read this table.
"""

# Official endpoints of the paid providers; a tariff is bound to exactly one of them.
ENDPOINTS = {'venice': 'https://api.venice.ai/api/v1', 'openrouter': 'https://openrouter.ai/api/v1',
    'anthropic': 'https://api.anthropic.com', 'openai': 'https://api.openai.com/v1'}

CLOUD_PROVIDERS = frozenset(ENDPOINTS)

# Default environment / key-store names of the provider keys (SECURITY-002).
KEY_ENVS = {'venice': 'VENICE_API_KEY', 'openrouter': 'OPENROUTER_API_KEY', 'anthropic': 'ANTHROPIC_API_KEY', 'openai': 'OPENAI_API_KEY'}

# DIRECT-PROVIDERS: their catalogs carry no prices, so a tariff is only ever a manual snapshot.
MANUAL_TARIFF_ONLY = frozenset({'anthropic', 'openai'})
