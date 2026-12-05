"""ONBOARDING-KEY (spec 2026-12-05 §4): check an OpenRouter key for free — GET /api/v1/key, never a model call, never a cost.

A new key is checked in memory and stored only after OpenRouter accepts it, so a mistyped paste never replaces a working
key. A key from the environment or `.env` wins over the store (`providers/secrets.py`), so it cannot be replaced here.
"""
from typing import Literal

import httpx

from ..domain import DomainModel
from ..providers.secrets import key_source, resolve_key, store_key

KEY_ENV = 'OPENROUTER_API_KEY'
KEY_URL = 'https://openrouter.ai/api/v1/key'
TIMEOUT = 10
MAX_LENGTH = 512
NO_KEY = 'Вставте ключ OpenRouter'


class KeyCheck(DomainModel):
    ok: bool
    reason: Literal['invalid', 'network', 'key_limit', 'env_set'] | None = None
    key_label: str | None = None
    is_free_tier: bool | None = None
    source: Literal['env', 'store'] | None = None


def _well_formed(value: str) -> bool:
    return bool(value) and len(value) <= MAX_LENGTH and value.isascii() and not any(ch.isspace() for ch in value)


def check_key(value: str | None, client: httpx.Client | None = None) -> KeyCheck:
    """`value` None checks the key Obscura already has; a value is stored only after a 200 with limit left."""
    if value is not None:
        value = value.strip()  # a paste often brings a space or a newline along (final review I-3)
    if value is not None and key_source(KEY_ENV) == 'env':
        return KeyCheck(ok=False, reason='env_set', source='env')
    key = value if value is not None else resolve_key(KEY_ENV)
    if key is None:
        raise ValueError(NO_KEY)
    if not _well_formed(key):
        return KeyCheck(ok=False, reason='invalid')
    own = client is None
    client = client or httpx.Client(timeout=TIMEOUT)
    try:
        response = client.get(KEY_URL, headers={'Authorization': f'Bearer {key}'}, timeout=TIMEOUT)
    except httpx.HTTPError:
        return KeyCheck(ok=False, reason='network')
    finally:
        if own:
            client.close()
    if response.status_code in (401, 403):
        return KeyCheck(ok=False, reason='invalid')
    try:
        data = response.json()['data'] if response.status_code == 200 else None
    except (ValueError, KeyError, TypeError):
        data = None
    if not isinstance(data, dict):
        return KeyCheck(ok=False, reason='network')
    label = data.get('label') if isinstance(data.get('label'), str) else None
    free = data['is_free_tier'] if isinstance(data.get('is_free_tier'), bool) else None
    remaining = data.get('limit_remaining')
    if isinstance(remaining, (int, float)) and not isinstance(remaining, bool) and remaining <= 0:
        return KeyCheck(ok=False, reason='key_limit', key_label=label, is_free_tier=free)
    if value is not None:
        store_key(KEY_ENV, value)
    return KeyCheck(ok=True, key_label=label, is_free_tier=free, source=key_source(KEY_ENV))
