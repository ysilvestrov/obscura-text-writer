"""BUDGET-HISTORY: the call ledger of a story by scene, joined with the attempts that made the calls.

Read-only, on one deferred snapshot: `repo.billing()` opens BEGIN IMMEDIATE and would hold a run back.
"""
import json
from ..billing.models import Tariff
from ..providers.policy import STAGE_POLICY_ROLE
from .billing_store import calls as ledger_calls

# One call of these stages reads several scenes; its attempt only carries the first of them.
MULTI_SCENE_CALLS = frozenset({'character_extract', 'memory_entities'})
STAGE_ROLES = {**STAGE_POLICY_ROLE, 'evaluate': 'evaluator'}
WITHOUT_RESULT = frozenset({'failed', 'interrupted', 'cancelled'})
OPEN_STATES = frozenset({'reserved', 'sent', 'unresolved'})
# `billing_store` refuses a manual reconcile while the run is in one of these states.
ACTIVE_RUNS = frozenset({'queued', 'running', 'pause_requested', 'cancellation_requested'})


def _tokens(item, key):
    value = (item.get('usage') or {}).get(key)
    return value if type(value) is int and value >= 0 else None


def _estimate(item, input_tokens, output_tokens):
    if item['cost_source'] == 'unpriced' or not item.get('tariff') or input_tokens is None or output_tokens is None:
        return None
    return Tariff.model_validate(item['tariff']).price(input_tokens, output_tokens)


def _call(item, attempt, run_state):
    stage, scene_id, attempt_state = attempt or (None, None, None)
    input_tokens, output_tokens = _tokens(item, 'prompt_tokens'), _tokens(item, 'completion_tokens')
    confirmed = item['cost_source'] == 'provider'
    active = item['state'] in {'reserved', 'sent'} and attempt_state == 'running'
    needs_check = item['state'] in OPEN_STATES and item['cost_source'] != 'unpriced' and not active
    return {
        'call_id': item['call_id'],
        'sent_at': next((e['at'] for e in item['events'] if e['type'] == 'sent'), item['events'][0]['at']),
        'scene_id': None if stage in MULTI_SCENE_CALLS else scene_id,
        'stage': stage, 'role': STAGE_ROLES.get(stage),
        'provider': item['provider'], 'model': item['model'],
        'state': item['state'], 'cost_source': item['cost_source'],
        'manual': any(e['type'] == 'manual_reconcile' for e in item['events']),
        'attempt_state': attempt_state, 'active': active,
        'needs_check': needs_check, 'reconcilable': needs_check and run_state not in ACTIVE_RUNS,
        'estimated_nanos': _estimate(item, input_tokens, output_tokens),
        'actual_nanos': item['counted_nanos'] if confirmed else None,
        'unconfirmed_nanos': 0 if confirmed else item['counted_nanos'],
        'input_tokens': input_tokens, 'output_tokens': output_tokens,
        'reported_diem': item.get('reported_diem'),
    }


def _mark_repeated(pairs):
    """A call is a repeat when a later run asks for the same stage of the same scene, or when its own run sends the very
    request that ended without a result again. Other calls of one run (editor passes, groups of a book) are planned."""
    first_run, lost = {}, set()
    for item, call in pairs:
        key = (call['scene_id'], call['stage'])
        request = (key, item['run_id'], item.get('request_hash'))
        call['repeated'] = first_run.setdefault(key, item['run_id']) != item['run_id'] or request in lost
        if call['attempt_state'] in WITHOUT_RESULT:
            lost.add(request)


def _row(scene, calls):
    def counted(chosen):
        return sum((c['actual_nanos'] or 0) + c['unconfirmed_nanos'] for c in chosen)
    repeated = [c for c in calls if c['repeated']]
    failed = [c for c in calls if c['attempt_state'] in WITHOUT_RESULT]
    trashed = bool(scene and scene.get('trashed_at'))
    return {
        'scene_id': scene and scene['id'],
        'number': scene['position'] + 1 if scene and not trashed else None,
        'title': scene and scene['title'], 'trashed': trashed,
        'calls': len(calls),
        'repeated': len(repeated), 'repeated_nanos': counted(repeated),
        'failed': len(failed), 'failed_nanos': counted(failed),
        'estimated_nanos': sum(c['estimated_nanos'] or 0 for c in calls),
        'estimated_missing': sum(c['estimated_nanos'] is None and c['cost_source'] != 'unpriced' and c['state'] != 'released'
                                 for c in calls),
        'actual_nanos': sum(c['actual_nanos'] or 0 for c in calls),
        'unconfirmed_nanos': sum(c['unconfirmed_nanos'] for c in calls),
    }


def history(repo, story_id):
    """{'scenes': rows in book order, the whole book last; 'calls': every call, the newest first}."""
    with repo.db.connection() as db:
        db.execute('BEGIN')
        repo._active_story(db, story_id)
        items = ledger_calls(db, 'story:' + story_id)
        attempts = {row[0]: tuple(row)[1:] for row in db.execute(
            "SELECT id,json_extract(payload,'$.stage'),scene_id,state FROM stage_attempts WHERE story_id=?", (story_id,))}
        runs = {row[0]: row[1] for row in db.execute('SELECT id,state FROM runs WHERE story_id=?', (story_id,))}
        scenes = [json.loads(row[0]) for row in db.execute(
            'SELECT payload FROM scenes WHERE story_id=? ORDER BY position,id', (story_id,))]
    pairs = [(item, _call(item, attempts.get(item.get('attempt_id')), runs.get(item['run_id']))) for item in items]
    pairs.sort(key=lambda pair: (pair[1]['sent_at'], pair[1]['call_id']))
    _mark_repeated(pairs)
    calls = [call for _, call in reversed(pairs)]
    by_scene = {}
    for call in calls:
        by_scene.setdefault(call['scene_id'], []).append(call)
    # Trashed scenes keep technical positions, so they follow the scenes of the book.
    ordered = sorted(scenes, key=lambda scene: bool(scene.get('trashed_at')))
    rows = [_row(scene, by_scene[scene['id']]) for scene in ordered if scene['id'] in by_scene]
    if None in by_scene:
        rows.append(_row(None, by_scene[None]))
    return {'scenes': rows, 'calls': calls}
