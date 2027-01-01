"""Settled calls in the ledger for the tests of the call history (TYPICAL-COST): the rows alone, without a run."""
import itertools
import json

from storygen.domain import StageAttempt

OPENROUTER = 'https://openrouter.ai/api/v1'
_number = itertools.count(1)


def paid(repo, story_id, stage, tokens, provider='openrouter', model='cloud-model', base_url=OPENROUTER, attempt=True, **fields):
    """One ledger row of a finished call and, with `attempt`, the attempt that made it; `fields` replace those of the row."""
    id = f'paid-{next(_number)}'
    row = {'call_id': id, 'attempt_id': id, 'provider': provider, 'model': model, 'base_url': base_url, 'state': 'settled',
           'cost_source': 'provider', 'scope': 'cli:history', 'run_id': 'history', 'counted_nanos': 0, 'events': [],
           'usage': {'prompt_tokens': tokens[0], 'completion_tokens': tokens[1]}, **fields}
    with repo.db.connection() as db:
        if attempt:
            item = StageAttempt(id=id, run_id=None, story_id=story_id, scene_id=None, stage=stage, state='completed', context={}, partial_path='')
            db.execute('INSERT INTO stage_attempts VALUES(?,?,?,?,?,?)', (id, None, story_id, None, 'completed', item.model_dump_json()))
        db.execute('INSERT INTO app_settings VALUES(?,?)', ('billing_call:' + id, json.dumps(row)))


def cent_calls(repo, story_id, *stages, model='cloud-model'):
    """Three calls of each stage of 10 000 tokens in and none out: at $1 a million the usual call costs one cent."""
    for stage in stages:
        for _ in range(3):
            paid(repo, story_id, stage, (10_000, 0), model=model)
