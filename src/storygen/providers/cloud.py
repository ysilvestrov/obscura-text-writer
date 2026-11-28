"""Paid cloud providers: the ones that need an explicit budget, a tariff and a reserve before every call (BUDGET-001).

No imports on purpose: billing, providers and generation all read this table.
"""

# Official endpoints of the paid providers; a tariff is bound to exactly one of them.
ENDPOINTS = {'venice': 'https://api.venice.ai/api/v1', 'openrouter': 'https://openrouter.ai/api/v1'}

CLOUD_PROVIDERS = frozenset(ENDPOINTS)
