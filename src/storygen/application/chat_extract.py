"""CHARACTER-EXTRACT-S17–S18 (ONBOARDING-CLAUDE §3): the character search a chat client runs, group by group.

The session lives in `app_settings['chat_extract:<story>']` and keeps the same `reading` checkpoint a queue run keeps
(`extract_run.reading_checkpoint`), without the cost fields: no provider is called and nothing is billed. One session per
book. Opening the same range and scope again while an unfinished session's plan still matches continues it; `restart`,
another range or scope, a changed plan or a finished session start a new one. LOCATION-ENTRIES §5: a session of
`scope='places'` reads, pins, parses and publishes as the queue run of that scope does. A finished session stays with `done` and the `run_id` of the
completed `character_extract` run it published, until a new one replaces it."""
from typing import Literal

from pydantic import Field

from ..domain import DomainModel, ExternalOrigin, RevisionConflict, new_id
from ..storage.chat_work import read_payload, read_payload_in_transaction, write_payload_in_transaction

SESSION_PREFIX = 'chat_extract:'
NO_SESSION = 'Сесії пошуку персонажів у чаті ще не відкрито: відкрийте її (open_character_search)'
SESSION_CHANGED = 'Сесію пошуку змінено паралельно: візьміть завдання знову'


class NoChatSession(LookupError):
    """No chat search was ever opened for the book (the routes answer 404)."""


class ChatExtractSession(DomainModel):
    id: str
    story_id: str
    revision: int = 0
    from_scene_id: str | None = None
    until_scene_id: str | None = None
    group_words: int
    scope: Literal['all', 'places'] = 'all'  # LOCATION-ENTRIES §5; a session stored before it is of `all`
    plan_fingerprint: str
    checkpoint: dict
    groups_done: int = 0
    done: bool = False
    run_id: str | None = None
    last_fingerprint: str | None = None  # the task of the last accepted group: a repeated last answer is not lost
    last_origin: ExternalOrigin | None = None  # the chat that gave the last accepted answer: a run published on a task keeps it
    rejected_in_row: int = 0


def _key(story_id: str) -> str:
    return SESSION_PREFIX + story_id


def load_session(db, story_id: str) -> ChatExtractSession | None:
    payload = read_payload_in_transaction(db, _key(story_id))
    return ChatExtractSession.model_validate_json(payload) if payload else None


def read_session(repo, story_id: str) -> ChatExtractSession | None:
    payload = read_payload(repo, _key(story_id))
    return ChatExtractSession.model_validate_json(payload) if payload else None


def save_session(db, session: ChatExtractSession, expected_revision: int | None) -> ChatExtractSession:
    """Write the session on the caller's write transaction; CAS on the stored revision (None: none may be stored)."""
    stored = load_session(db, session.story_id)
    if (stored.revision if stored else None) != expected_revision:
        raise RevisionConflict(SESSION_CHANGED)
    saved = session.model_copy(update={'revision': (stored.revision if stored else 0) + 1})
    write_payload_in_transaction(db, _key(session.story_id), saved.model_dump_json())
    return saved


def _summary(session: ChatExtractSession, continued: bool) -> dict:
    left = len(session.checkpoint['pending'])
    return {'session_id': session.id, 'continued': continued, 'groups_total': session.groups_done + left,
            'groups_left': left, 'done': session.done, 'run_id': session.run_id}


def _range(from_scene_id, until_scene_id):
    return (from_scene_id, until_scene_id) if from_scene_id is not None and until_scene_id is not None else None


def open_session(repo, story_id: str, *, from_scene_id: str | None = None, until_scene_id: str | None = None,
                 group_words: int | None = None, plan_fingerprint: str, restart: bool = False,
                 scope: Literal['all', 'places'] = 'all') -> dict:
    """Open or continue the chat search over the range and scope by the chat plan the author saw (`plan_fingerprint`)."""
    from ..characters.extract_plan import DEFAULT_GROUP_WORDS, EXTRACT_PLAN_CHANGED, extract_plan
    from ..generation.extract_run import reading_checkpoint
    words = group_words or DEFAULT_GROUP_WORDS
    view = repo.context_view(story_id)
    plan = extract_plan(repo, story_id, words, view, _range(from_scene_id, until_scene_id), executor='chat', scope=scope)
    if not plan['ready']:
        raise ValueError(plan['reason'])
    if plan['plan_fingerprint'] != plan_fingerprint:
        raise RevisionConflict(EXTRACT_PLAN_CHANGED)
    existing = read_session(repo, story_id)
    same = (existing is not None and not restart and not existing.done and existing.plan_fingerprint == plan_fingerprint
            and (existing.from_scene_id, existing.until_scene_id, existing.group_words, existing.scope)
            == (from_scene_id, until_scene_id, words, scope))
    if same:
        return _summary(existing, True)
    session = ChatExtractSession(id=new_id(), story_id=story_id, from_scene_id=from_scene_id, until_scene_id=until_scene_id,
                                 group_words=words, scope=scope, plan_fingerprint=plan_fingerprint,
                                 checkpoint=reading_checkpoint(repo, story_id, view, plan, words, scope))
    with repo.write_transaction() as db:
        saved = save_session(db, session, existing.revision if existing else None)
    return _summary(saved, False)


STAGE = 'character_extract'


def _load(repo, story_id: str) -> ChatExtractSession:
    session = read_session(repo, story_id)
    if session is None:
        raise NoChatSession(NO_SESSION)
    return session


def _save(repo, session: ChatExtractSession, **update) -> ChatExtractSession:
    with repo.write_transaction() as db:
        return save_session(db, session.model_copy(update=update), session.revision)


def prose_moved(view, checkpoint: dict, scope: str = 'all') -> bool:
    """A scene still to read has another prose head than the one pinned when the session opened (as
    `extract_run.unread_prose_changed`): its groups would describe prose the book no longer has. For `scope='places'`
    also another plan head, or prose finished or gone since (LOCATION-ENTRIES §5)."""
    from ..generation.extract_run import _source
    pinned = checkpoint['source']
    if scope == 'places':
        return any(_source(view, scene_id, 'places') != pinned[scene_id]
                   for group in checkpoint['pending'] for scene_id in group)
    return any((_source(view, scene_id) or {}).get('sha256') != pinned[scene_id]['sha256']
               for group in checkpoint['pending'] for scene_id in group)


def _publish(repo, session: ChatExtractSession, partial: bool, exhausted: bool = False, origin=None,
             **update) -> ChatExtractSession:
    """The proposal of the groups read, as a completed `character_extract` run; the session is finished in the same
    transaction, CAS on the revision it was read with."""
    from ..generation.extract_run import publish
    from ..run_models import Run, RunRequest
    request = RunRequest(story_id=session.story_id, mode=STAGE, group_words=session.group_words,
                         extract_from_scene_id=session.from_scene_id, extract_until_scene_id=session.until_scene_id,
                         extract_scope=session.scope, external_origin=origin or session.last_origin)
    run = Run(id=new_id(), story_id=session.story_id, request_id='chat-extract-' + session.id, request=request,
              state='completed', tasks=[], checkpoint=update.get('checkpoint', session.checkpoint))
    run.checkpoint = publish(repo, run, partial, exhausted)
    with repo.write_transaction() as db:
        saved = save_session(db, session.model_copy(update={**update, 'done': True, 'run_id': run.id}), session.revision)
        repo.insert_run_in_transaction(db, run)
    return saved


def _ready(repo, session: ChatExtractSession):
    """(session, the prepared first group | None when the session is finished). A group that does not fit is halved, a
    single scene skipped, as the queue run does; a spent calls bound publishes the partial proposal."""
    import copy

    from ..characters.extract import ExtractState, short_ids
    from ..characters.extract_plan import EXTRACT_PROSE_CHANGED, chat_extractor
    from ..generation.extract_context import build_extract_context
    from ..generation.extract_run import _group, _halve, _skip
    while not session.done:
        checkpoint = copy.deepcopy(session.checkpoint)
        if prose_moved(repo.context_view(session.story_id), checkpoint, session.scope):
            raise RevisionConflict(EXTRACT_PROSE_CHANGED)
        state = ExtractState.model_validate(checkpoint['state'])
        if not checkpoint['pending']:
            session = _publish(repo, session, False)
            continue
        if state.calls >= checkpoint['calls_bound']:
            session = _publish(repo, session, True, exhausted=True)
            continue
        ids = checkpoint['pending'][0]
        group = _group(repo, checkpoint, ids)  # the pinned prose and, for `places`, the pinned plan
        card_numbers, scene_numbers = short_ids(state, ids)
        built = build_extract_context(repo, session.story_id, chat_extractor(repo, session.story_id, session.scope), state,
                                      group, scene_numbers, card_numbers, scope=session.scope)
        if isinstance(built, str):
            if len(ids) > 1:
                _halve(checkpoint, ids)
            else:
                _skip(checkpoint, state, ids, built)
            session = _save(repo, session, checkpoint=checkpoint)
            continue
        return session, (checkpoint, state, group, scene_numbers, card_numbers, built)
    return session, None


def _task_fingerprint(session: ChatExtractSession, checkpoint: dict, group, built) -> str:
    import hashlib
    import json
    payload = {'session': session.id, 'accepted': session.groups_done, 'scenes': [item.scene_id for item in group],
               'source': {item.scene_id: checkpoint['source'][item.scene_id] for item in group}, 'request': built.api_request}
    if session.scope == 'places':  # the `e<N>` map the answer is applied with, as the context fingerprint covers it
        payload['entries'] = built.fragments['extract_entries']
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(',', ':'),
                                     default=str).encode('utf-8')).hexdigest()


def _finished(session: ChatExtractSession) -> dict:
    return {'story_id': session.story_id, 'stage': STAGE, 'done': True, 'run_id': session.run_id}


def extract_task(repo, story_id: str, offset: int = 0, max_chars: int = 20000) -> dict:
    """The instructions and material of the first pending group, in parts like `chat_stages.stage_task`."""
    import hashlib
    session, prepared = _ready(repo, _load(repo, story_id))
    if prepared is None:
        return _finished(session)
    checkpoint, _, group, _, _, built = prepared
    material = built.user_text
    if offset < 0 or offset > len(material):
        raise ValueError(f'Зсув поза матеріалом: 0…{len(material)}')
    end = min(len(material), offset + max_chars)
    left = len(checkpoint['pending'])
    return {'story_id': story_id, 'stage': STAGE, 'session_id': session.id, 'done': False,
            'group': session.groups_done + 1, 'groups_total': session.groups_done + left,
            'scene_ids': [item.scene_id for item in group],
            'task_fingerprint': _task_fingerprint(session, checkpoint, group, built), 'instructions': built.system_text,
            'material': material[offset:end], 'offset': offset, 'next_offset': end if end < len(material) else None,
            'total_chars': len(material), 'content_sha256': hashlib.sha256(material.encode('utf-8')).hexdigest(),
            'result_format': 'json'}


def _violations(error: ValueError) -> list[str]:
    from pydantic import ValidationError
    cause = error.__cause__
    if isinstance(cause, ValidationError):
        return [f"{'.'.join(str(part) for part in item['loc']) or '—'}: {item['msg']}" for item in cause.errors()]
    return [str(error) + (f': {cause}' if cause else '')]


def extract_result(repo, story_id: str, expected_fingerprint: str, text: str, external_origin) -> dict:
    """The chat's answer for the task of `extract_task`. A stale task (the group was taken, the session changed) is a
    `RevisionConflict`; an answer that fails `parse_extract` (`parse_places` for `scope='places'`) is a
    `ChatStageRejected` that counts the rejection and the call and changes nothing else. The answer to the last group
    publishes the proposal."""
    import json

    from ..characters.extract import apply_group, parse_extract, parse_places
    from .chat_stages import STALE_TASK, ChatStageRejected
    session = _load(repo, story_id)
    if session.done:
        if expected_fingerprint == session.last_fingerprint:  # the answer of the last POST was lost
            return {'done': True, 'run_id': session.run_id}
        raise RevisionConflict(STALE_TASK)
    session, prepared = _ready(repo, session)
    if prepared is None:
        raise RevisionConflict(STALE_TASK)
    checkpoint, state, group, scene_numbers, card_numbers, built = prepared
    if _task_fingerprint(session, checkpoint, group, built) != expected_fingerprint:
        raise RevisionConflict(STALE_TASK)
    state.calls += 1
    try:
        response = parse_places(text) if session.scope == 'places' else parse_extract(text)
    except ValueError as error:
        checkpoint['state'] = state.model_dump(mode='json')
        _save(repo, session, checkpoint=checkpoint, rejected_in_row=session.rejected_in_row + 1)
        raise ChatStageRejected(str(error), {'violations': _violations(error)}) from None
    # LOCATION-ENTRIES §5: the `e<N>` map of the context the task was built from, as the queue run applies it.
    entries = {'entry_numbers': json.loads(built.fragments['extract_entries'])} if session.scope == 'places' else {}
    state = apply_group(state, response, group, scene_numbers=scene_numbers, card_numbers=card_numbers, **entries)
    checkpoint['state'] = state.model_dump(mode='json')
    checkpoint['pending'].pop(0)
    checkpoint['retried'] = False
    update = {'checkpoint': checkpoint, 'groups_done': session.groups_done + 1, 'rejected_in_row': 0,
              'last_fingerprint': expected_fingerprint, 'last_origin': external_origin}
    if not checkpoint['pending']:
        saved = _publish(repo, session, False, origin=external_origin, **update)
        return {'done': True, 'run_id': saved.run_id}
    saved = _save(repo, session, **update)
    left = len(checkpoint['pending'])
    return {'done': False, 'group': saved.groups_done + 1, 'groups_total': saved.groups_done + left, 'groups_left': left}


def session_summary(repo, story_id: str) -> dict | None:
    """The book's chat search session as the preview shows it, or None when none was opened."""
    session = read_session(repo, story_id)
    if session is None:
        return None
    summary = {key: value for key, value in _summary(session, False).items() if key != 'continued'}
    return {**summary, 'from_scene_id': session.from_scene_id, 'until_scene_id': session.until_scene_id,
            'scope': session.scope, 'rejected_in_row': session.rejected_in_row}
