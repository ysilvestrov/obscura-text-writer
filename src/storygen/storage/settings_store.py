from ..domain import RevisionConflict, VersionRef
from ..providers.models import LITERARY_READING_ONLY, RoleSettings

from ..roles import ROLE_SET, ROLE_STAGE


def _role_settings(db, story_id):
    return {row[0]: RoleSettings.model_validate({'memory_mode':'snapshot',**json.loads(row[1])}).model_dump() for row in db.execute(
        'SELECT role,payload FROM role_settings WHERE story_id=?', (story_id,))}


def read_role_settings(repo, story_id):
    with repo.db.connection() as db:
        repo._active_story(db, story_id)
        return _role_settings(db, story_id)


def read_library_role_settings(repo, story_ids):
    """The role settings of many stories over one connection: opening one per story takes seconds in a large library."""
    with repo.db.connection() as db:
        return {story_id: _role_settings(db, story_id) for story_id in story_ids}


def write_role_settings(repo, story_id, updates, expected_revision):
    if set(updates) - ROLE_SET:
        raise ValueError('Невідома роль')
    settings = {role: RoleSettings.model_validate(raw) for role, raw in updates.items()}
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        story = repo._active_story(db, story_id)
        if story.revision != expected_revision:
            raise RevisionConflict('Налаштування вже змінено')
        write_roles_in_transaction(repo,db,story_id,settings)
        story.config_revision += 1
        repo._save_story(db, story)
        return repo._touch_story(db, story_id)


def write_roles_in_transaction(repo,db,story_id,settings):
    for role, item in settings.items():
        if item.stage_prompt_version_ids and role!='auditor':
            raise ValueError('Окремі промпти етапів належать лише Ревізору')
        if item.literary_reading!='scenes' and role!='literary':
            raise ValueError(LITERARY_READING_ONLY)
        for id in [item.prompt_version_id, item.prepare_prompt_version_id, *item.stage_prompt_version_ids.values()]:
            if id:
                ref = repo._get(db, 'versions', id, VersionRef)
                if ref.story_id != story_id or ref.kind != 'prompt':
                    raise ValueError('Промпт належить іншому твору або має інший тип')
        from ..prompt_contracts import validate_role_prompt
        from .context_view import ContextView
        view=ContextView(repo,db,story_id)
        validate_role_prompt(view,story_id,ROLE_STAGE[role],item)
        # A stage prompt of the auditor is checked against the contract of its own stage.
        for stage,id in item.stage_prompt_version_ids.items():
            validate_role_prompt(view,story_id,stage,item.model_copy(update={'prompt_version_id':id}))
        if role=='planner':validate_role_prompt(view,story_id,'prepare',item)
        db.execute('INSERT OR REPLACE INTO role_settings VALUES(?,?,?)', (story_id, role, item.model_dump_json()))


import json


def _read(repo, key):
    with repo.db.connection() as db:
        row = db.execute('SELECT payload FROM app_settings WHERE key=?', (key,)).fetchone()
        return json.loads(row[0]) if row else None


def read_evaluator_settings(repo, story_id):
    return _read(repo, 'evaluation:' + story_id)


def write_evaluator_settings(repo, story_id, payload):
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        story=repo._active_story(db, story_id)
        story.config_revision += 1
        repo._save_story(db, story)
        repo._touch_story(db, story_id)
        db.execute('INSERT OR REPLACE INTO app_settings VALUES(?,?)', ('evaluation:' + story_id, json.dumps(payload, ensure_ascii=False)))


def read_calibration(repo, id):
    return _read(repo, 'calibration:' + id)


def register_calibration(repo, id, payload):
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('INSERT OR REPLACE INTO app_settings VALUES(?,?)', ('calibration:' + id, json.dumps(payload, ensure_ascii=False)))


def read_refusal_block(repo, story_id, identity_hash):
    return _read(repo, 'evaluator_block:' + story_id + ':' + identity_hash)


def record_refusal_block(repo, story_id, identity_hash, payload):
    if payload.get('story_id') != story_id or not payload.get('failure', {}).get('category', '').startswith('refusal_'):
        raise ValueError('Лише відмова оцінювача створює блокування')
    key = 'evaluator_block:' + story_id + ':' + identity_hash
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('INSERT OR IGNORE INTO app_settings VALUES(?,?)', (key, json.dumps(payload, ensure_ascii=False)))
        return json.loads(db.execute('SELECT payload FROM app_settings WHERE key=?', (key,)).fetchone()[0])
