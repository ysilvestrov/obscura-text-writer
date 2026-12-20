"""CHARACTER-EXTRACT-S19 (ONBOARDING-CLAUDE §3а): the chat builds the memory of a range, the next scene each time.

The limit lives in `app_settings['chat_memory:<story>']` (`until_scene_id`, None — to the end of the book). The next scene is
computed from the facts (`memory_build_target`), so there is no progress state: «continue in Claude» after a subscription
limit asks the same task again. The record also counts rejected chat memory answers in a row (`rejected_in_row`)."""
from ..domain import DomainModel, RevisionConflict
from ..storage.chat_work import read_payload, read_payload_in_transaction, write_payload_in_transaction

LIMIT_PREFIX = 'chat_memory:'
CAST_FIRST = ("Склад сцен ще не заповнено: задайте межу пам'яті ще раз (set_memory_limit) "
              "або заповніть склад в Obscura")
LIMIT_CHANGED = "Межу пам'яті змінено паралельно: прочитайте її знову"
STAGE = 'memory'


class ChatMemoryLimit(DomainModel):
    until_scene_id: str | None = None
    revision: int = 0
    rejected_in_row: int = 0


def _key(story_id: str) -> str:
    return LIMIT_PREFIX + story_id


def _read(db, story_id: str) -> ChatMemoryLimit | None:
    payload = read_payload_in_transaction(db, _key(story_id))
    return ChatMemoryLimit.model_validate_json(payload) if payload else None


def _write(db, story_id: str, limit: ChatMemoryLimit) -> None:
    write_payload_in_transaction(db, _key(story_id), limit.model_dump_json())


def load_limit(repo, story_id: str) -> ChatMemoryLimit:
    """The limit of the book; revision 0 when none was set (to the end of the book)."""
    payload = read_payload(repo, _key(story_id))
    return ChatMemoryLimit.model_validate_json(payload) if payload else ChatMemoryLimit()


def _active_scenes(view):
    return sorted((s for s in view.list_scenes(view.story.id) if not s.trashed_at), key=lambda s: s.position)


def _range(repo, story_id: str, view, until_scene_id: str | None) -> list:
    """The active scenes from the first to the limit; ValueError for a scene in the trash or of another book."""
    from ..generation.memory_build import scene_range
    scenes = _active_scenes(view)
    trashed = {s.id for s in repo.list_scenes(story_id, include_trashed=True) if s.trashed_at}
    if not scenes:
        if until_scene_id is not None:  # an empty book holds no scene to stop at
            from ..run_models import RANGE_STRANGER, RANGE_TRASHED
            raise ValueError(RANGE_TRASHED if until_scene_id in trashed else RANGE_STRANGER)
        return []
    return scene_range(scenes, scenes[0], until_scene_id, trashed)


def set_limit(repo, story_id: str, until_scene_id: str | None, expected_revision: int) -> dict:
    """Write the limit (CAS on its revision, 0 — none yet) and fill the cast of scenes from the names in their prose, as
    `POST /scene-cast/infer` does before a memory build: without it a scene whose proposed cast differs from its cast
    would stay the target after its memory is saved."""
    from ..storage.scene_cast import apply_cast, propose_cast, view_cards
    view = repo.context_view(story_id)
    read_revision = view.get_story(story_id).revision  # the cast is inferred from this view: CAS on its revision
    _range(repo, story_id, view, until_scene_id)  # refuses a scene in the trash or of another book
    with repo.write_transaction() as db:
        stored = _read(db, story_id)
        if (stored.revision if stored else 0) != expected_revision:
            raise RevisionConflict(LIMIT_CHANGED)
        # The same limit again («open Claude again») keeps the rejections in a row, as the search session does.
        kept = stored.rejected_in_row if stored and stored.until_scene_id == until_scene_id else 0
        limit = ChatMemoryLimit(until_scene_id=until_scene_id, revision=expected_revision + 1, rejected_in_row=kept)
        _write(db, story_id, limit)
    try:
        cards = view_cards(view)
    except (ValueError, KeyError, OSError):  # unreadable cards propose nothing, as the memory build preview
        cards = []
    changed = apply_cast(repo, story_id, propose_cast(view, cards), read_revision)
    return {'until_scene_id': limit.until_scene_id, 'revision': limit.revision, 'cast_changed': changed}


def memory_task(repo, story_id: str, offset: int = 0, max_chars: int = 20000) -> dict:
    """The memory task of the first scene up to the limit without valid memory, with `remaining` (scenes from it to the
    limit) and `total` (scenes up to the limit); `done` when there is none, with `place_setting_scene_ids`."""
    from ..generation.memory_build import memory_build_target
    from .chat_stages import stage_task
    until = load_limit(repo, story_id).until_scene_id
    view = repo.context_view(story_id)
    scenes = _range(repo, story_id, view, until)
    total = len(scenes)
    from ..storage.scene_cast import propose_cast, view_cards
    try:
        proposal = propose_cast(view, view_cards(view))
    except (ValueError, KeyError, OSError):  # as memory_build_target: unreadable cards propose nothing
        proposal = {}
    target, remaining = memory_build_target(view, proposal, until_scene_id=until)
    if target is None:
        # LOCATION-ENTRIES (design §4.1): the setting of the places is a task of its own after the memory and never
        # holds `done`; the chat gets the scenes up to the limit whose `place_setting` would run, in book order.
        from ..storage.location_setting import setting_skip
        story = view.get_story(story_id)
        setting = [s.id for s in scenes if setting_skip(view, story, s) is None]
        return {'story_id': story_id, 'stage': STAGE, 'done': True, 'remaining': 0, 'total': total,
                'place_setting_scene_ids': setting}
    cast = view.scenes[target].character_ids
    if proposal.get(target, cast) != cast:  # a saved memory would not make it valid: the scene would stay the target
        raise RevisionConflict(CAST_FIRST)
    return {**stage_task(repo, target, STAGE, offset, max_chars), 'story_id': story_id, 'done': False,
            'remaining': remaining, 'total': total}


def note_memory_answer(repo, story_id: str, accepted: bool) -> None:
    """Count a rejected chat memory answer, reset on an accepted one; only while the book has a limit."""
    with repo.write_transaction() as db:
        limit = _read(db, story_id)
        if limit is None:
            return
        _write(db, story_id, limit.model_copy(update={'rejected_in_row': 0 if accepted else limit.rejected_in_row + 1}))
