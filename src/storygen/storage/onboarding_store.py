"""ONBOARDING persistence in app_settings: the default route (CAS by revision), per-story «route not applied» markers and
the wizard record (ONBOARDING-WIZARD, CAS by revision)."""
import json

from ..domain import RevisionConflict, now

ROUTE_KEY = 'default_route'
FAILED_PREFIX = 'route_failed:'
ROUTE_CHANGED = 'Типову дорогу вже змінено'
STATE_KEY = 'onboarding'
STATE_CHANGED = 'Стан майстра вже змінено'


def _read(db, key):
    row = db.execute('SELECT payload FROM app_settings WHERE key=?', (key,)).fetchone()
    return json.loads(row[0]) if row else None


def _put(db, key, payload):
    db.execute('INSERT OR REPLACE INTO app_settings VALUES(?,?)', (key, json.dumps(payload, ensure_ascii=False)))


def operation(repo, action, **data):
    with repo.db.connection() as db:
        if action == 'route_get':
            return _read(db, ROUTE_KEY)
        if action == 'route_put':
            db.execute('BEGIN IMMEDIATE')
            current = _read(db, ROUTE_KEY)
            if (current['revision'] if current else None) != data['expected_revision']:
                raise RevisionConflict(ROUTE_CHANGED)
            payload = {**data['route'], 'revision': (current['revision'] if current else 0) + 1}
            _put(db, ROUTE_KEY, payload)
            return payload
        if action == 'failure_get':
            item = _read(db, FAILED_PREFIX + data['story_id'])
            return item['reason'] if item else None
        if action == 'failure_set':
            if data['reason'] is None:
                db.execute('DELETE FROM app_settings WHERE key=?', (FAILED_PREFIX + data['story_id'],))
            else:
                _put(db, FAILED_PREFIX + data['story_id'], {'reason': data['reason'], 'at': now()})
            return None
        if action == 'state_get':
            return _read(db, STATE_KEY)
        if action == 'state_put':
            db.execute('BEGIN IMMEDIATE')
            current = _read(db, STATE_KEY)
            if (current['revision'] if current else 0) != data['expected_revision']:
                raise RevisionConflict(STATE_CHANGED)
            payload = {**data['record'], 'revision': (current['revision'] if current else 0) + 1}
            _put(db, STATE_KEY, payload)
            return payload
    raise ValueError('Невідома операція типової дороги')
