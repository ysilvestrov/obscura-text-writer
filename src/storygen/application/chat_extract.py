"""CHARACTER-EXTRACT-S17–S18 (ONBOARDING-CLAUDE §3): the character search a chat client runs, group by group.

The session lives in `app_settings['chat_extract:<story>']` and keeps the same `reading` checkpoint a queue run keeps
(`extract_run.reading_checkpoint`), without the cost fields: no provider is called and nothing is billed. One session per
book. Opening the same range again while an unfinished session's plan still matches continues it; `restart`, another
range, a changed plan or a finished session start a new one. A finished session stays with `done` and the `run_id` of the
completed `character_extract` run it published, until a new one replaces it."""
from pydantic import Field

from ..domain import DomainModel, RevisionConflict, new_id

SESSION_PREFIX = 'chat_extract:'
NO_SESSION = 'Сесії пошуку персонажів у чаті ще не відкрито: відкрийте її (open_character_search)'
SESSION_CHANGED = 'Сесію пошуку змінено паралельно: візьміть завдання знову'


class ChatExtractSession(DomainModel):
    id: str
    story_id: str
    revision: int = 0
    from_scene_id: str | None = None
    until_scene_id: str | None = None
    group_words: int
    plan_fingerprint: str
    checkpoint: dict
    groups_done: int = 0
    done: bool = False
    run_id: str | None = None
    last_fingerprint: str | None = None  # the task of the last accepted group: a repeated last answer is not lost
    rejected_in_row: int = 0


def _key(story_id: str) -> str:
    return SESSION_PREFIX + story_id


def load_session(db, story_id: str) -> ChatExtractSession | None:
    row = db.execute('SELECT payload FROM app_settings WHERE key=?', (_key(story_id),)).fetchone()
    return ChatExtractSession.model_validate_json(row[0]) if row else None


def save_session(db, session: ChatExtractSession, expected_revision: int | None) -> ChatExtractSession:
    """Write the session on the caller's write transaction; CAS on the stored revision (None: none may be stored)."""
    stored = load_session(db, session.story_id)
    if (stored.revision if stored else None) != expected_revision:
        raise RevisionConflict(SESSION_CHANGED)
    saved = session.model_copy(update={'revision': (stored.revision if stored else 0) + 1})
    db.execute('INSERT OR REPLACE INTO app_settings VALUES(?,?)', (_key(session.story_id), saved.model_dump_json()))
    return saved


def _summary(session: ChatExtractSession, continued: bool) -> dict:
    left = len(session.checkpoint['pending'])
    return {'session_id': session.id, 'continued': continued, 'groups_total': session.groups_done + left,
            'groups_left': left, 'done': session.done, 'run_id': session.run_id}


def _range(from_scene_id, until_scene_id):
    return (from_scene_id, until_scene_id) if from_scene_id is not None and until_scene_id is not None else None


def open_session(repo, story_id: str, *, from_scene_id: str | None = None, until_scene_id: str | None = None,
                 group_words: int | None = None, plan_fingerprint: str, restart: bool = False) -> dict:
    """Open or continue the chat search over the range by the chat plan the author saw (`plan_fingerprint`)."""
    from ..characters.extract_plan import DEFAULT_GROUP_WORDS, EXTRACT_PLAN_CHANGED, extract_plan
    from ..generation.extract_run import reading_checkpoint
    words = group_words or DEFAULT_GROUP_WORDS
    view = repo.context_view(story_id)
    plan = extract_plan(repo, story_id, words, view, _range(from_scene_id, until_scene_id), executor='chat')
    if not plan['ready']:
        raise ValueError(plan['reason'])
    if plan['plan_fingerprint'] != plan_fingerprint:
        raise RevisionConflict(EXTRACT_PLAN_CHANGED)
    with repo.db.connection() as db:
        existing = load_session(db, story_id)
    same = (existing is not None and not restart and not existing.done and existing.plan_fingerprint == plan_fingerprint
            and (existing.from_scene_id, existing.until_scene_id, existing.group_words) == (from_scene_id, until_scene_id, words))
    if same:
        return _summary(existing, True)
    session = ChatExtractSession(id=new_id(), story_id=story_id, from_scene_id=from_scene_id, until_scene_id=until_scene_id,
                                 group_words=words, plan_fingerprint=plan_fingerprint,
                                 checkpoint=reading_checkpoint(repo, story_id, view, plan, words))
    with repo.write_transaction() as db:
        saved = save_session(db, session, existing.revision if existing else None)
    return _summary(saved, False)
