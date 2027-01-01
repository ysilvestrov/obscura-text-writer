"""TYPICAL-COST: the tokens of the latest paid calls of every stage and model, read from the call ledger of all stories.

Read-only and without `repo.billing()`, which opens BEGIN IMMEDIATE and would hold a run back. The ledger row has no
stage: it is the attempt's, and never changes once the attempt exists. Previews are asked on every refresh of the
workspace, so the answer is kept per database file until the ledger changes: every ledger write is an INSERT OR REPLACE,
which gives its row a new rowid."""
import json
import threading

from ..paths import resolved

RECENT = 20  # the newest calls kept for one stage and model
_LEDGER = "key>='billing_call:' AND key<'billing_call;'"

Key = tuple[str, str, str, str]  # stage, provider, model, base_url


class _History:
    def __init__(self):
        self.lock = threading.Lock()
        self.marker = None
        self.usage: dict[Key, list[tuple[int, int]]] = {}
        self.stages: dict[str, str] = {}


_HISTORIES: dict = {}
_HISTORIES_LOCK = threading.Lock()


def recent_usage(repo) -> dict[Key, list[tuple[int, int]]]:
    """(input tokens, output tokens) of up to RECENT settled calls of each key, the newest first."""
    with _HISTORIES_LOCK:
        history = _HISTORIES.setdefault(resolved(repo.db.path), _History())
    with history.lock, repo.db.connection() as db:
        db.execute('BEGIN')
        marker = tuple(db.execute(f'SELECT count(*),max(rowid) FROM app_settings WHERE {_LEDGER}').fetchone())
        if marker != history.marker:
            history.usage = _read(db, history.stages)
            history.marker = marker
        return history.usage


def _read(db, stages: dict[str, str]) -> dict[Key, list[tuple[int, int]]]:
    result: dict[Key, list[tuple[int, int]]] = {}
    for (raw,) in db.execute(f'SELECT payload FROM app_settings WHERE {_LEDGER} ORDER BY rowid DESC'):
        try:
            item = json.loads(raw)
            if item['state'] != 'settled' or item['cost_source'] == 'unpriced':
                continue
            tokens = item['usage']['prompt_tokens'], item['usage']['completion_tokens']
            attempt_id, model = item['attempt_id'], (item['provider'], item['model'], item['base_url'].rstrip('/'))
        except (ValueError, KeyError, TypeError, AttributeError):  # a broken row, or a call without usage
            continue
        if any(type(value) is not int for value in tokens) or tokens[0] <= 0 or tokens[1] < 0:
            continue
        stage = _stage(db, stages, attempt_id)
        if stage is None:
            continue
        kept = result.setdefault((stage, *model), [])
        if len(kept) < RECENT:
            kept.append(tokens)
    return result


def _stage(db, stages: dict[str, str], attempt_id) -> str | None:
    if attempt_id not in stages:
        row = db.execute("SELECT json_extract(payload,'$.stage') FROM stage_attempts WHERE id=?", (attempt_id,)).fetchone()
        if row is None or row[0] is None:
            return None
        stages[attempt_id] = row[0]
    return stages[attempt_id]
