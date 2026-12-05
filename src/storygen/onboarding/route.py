"""ONBOARDING-ROUTE (spec 2026-12-05 §2): the default route new stories receive; never holds a key, only the preset it names."""
import json
from decimal import Decimal, InvalidOperation
from typing import Literal

from pydantic import Field, model_validator

from ..domain import DomainModel, RevisionConflict

KEY = 'default_route'
ROUTE_CHANGED = 'Типову дорогу вже змінено'


def _usd(value: str) -> Decimal:
    try:
        amount = Decimal(value)
    except InvalidOperation:
        raise ValueError('Ліміт має бути сумою в доларах') from None
    if not amount.is_finite() or amount <= 0:
        raise ValueError('Ліміт має бути додатною сумою')
    return amount


class DefaultRoute(DomainModel):
    kind: Literal['openrouter']
    revision: int = Field(ge=0)
    profile_id: str = Field(min_length=1)
    profile_version: int = Field(ge=1)
    budget_limit_usd: str = '5'
    run_limit_usd: str = '1'
    writing_mode: Literal['author', 'obscura'] = 'obscura'
    bundle_id: Literal['cheap', 'balanced', 'best']
    bundle_data_version: int = Field(ge=1)

    @model_validator(mode='after')
    def limits(self):
        if _usd(self.run_limit_usd) > _usd(self.budget_limit_usd):
            raise ValueError('Ліміт запуску не може перевищувати ліміт твору')
        return self


def _read(db) -> DefaultRoute | None:
    row = db.execute('SELECT payload FROM app_settings WHERE key=?', (KEY,)).fetchone()
    return DefaultRoute.model_validate(json.loads(row[0])) if row else None


def load_route(repo) -> DefaultRoute | None:
    with repo.db.connection() as db:
        return _read(db)


def save_route(repo, route: DefaultRoute, expected_revision: int | None) -> DefaultRoute:
    """Write the route if the stored one is still `expected_revision` (None: there is none yet); the revision grows by one."""
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        current = _read(db)
        if (current.revision if current else None) != expected_revision:
            raise RevisionConflict(ROUTE_CHANGED)
        saved = route.model_copy(update={'revision': (current.revision if current else 0) + 1})
        db.execute('INSERT OR REPLACE INTO app_settings VALUES(?,?)', (KEY, saved.model_dump_json()))
        return saved
