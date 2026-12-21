"""MEMORY-CARRY: the mechanical carry of a new scene memory into the journals of later scenes.

A carried journal is the new journal of the previous memory plus the scene's own source and own events, unchanged, so
its memory_digest (and every fingerprint after it) stays. The carry state of a scene is derived, never stored: its
inherited journal part against the journal of its current previous memory, read only relative to recorded carry runs
(Ruling of R-44 PR 2b Task 3: legacy journals that diverged before any carry are not marked)."""
from typing import Literal

from .journal import MemoryJournal, _extend, validate_memory_journal

CARRY_PENDING = 'Пам’ять переноситься: ця дія стане доступна, коли перенос пам’яті дійде до сцени'
CARRY_MISSING = 'Записи сцени посилаються на твердження, яких немає в новій пам’яті попередньої сцени'
CARRY_BLOCKED = 'Перенос пам’яті зупинився на сцені «{p0}»: ця дія чекає, доки ви створите нову пам’ять тієї сцени або перебудуєте пам’ять від неї'
STALE_DRAFT_BLOCKED = ('Чернетка застаріла, а нову не створити, поки перенос пам’яті стоїть на сцені «{p0}». Створіть нову пам’ять '
                       'тієї сцени. Надалі редагуйте від останньої сцени до першої.')
# A draft behind the stop that is stale only through an unchecked link: approving is the only action that keeps it.
APPROVE_FOR_DRAFT = {
    'brief': 'Сцена «{p0}»: завдання не перевірено, тому чернетка вважається застарілою — затвердьте завдання, не змінюючи його',
    'prose': ('Сцена «{p0}»: прозу не перевірено, тому чернетка вважається застарілою — затвердьте відповідність прози завданню, '
              'не змінюючи тексту'),
}
ACTIVE = frozenset({'queued', 'running', 'pause_requested', 'cancellation_requested'})
STALLED = frozenset({'paused', 'failed', 'interrupted'})
MAX_CHAIN = 200
CarryState = Literal['current', 'pending', 'failed']


class CarryFailed(ValueError):
    """The scene's own events do not apply to the new journal of its previous memory."""


def own_source(journal: MemoryJournal) -> str | None:
    return journal.source_prose_ids[-1] if journal.source_prose_ids else None


def same_inheritance(previous: MemoryJournal, journal: MemoryJournal) -> bool:
    """The journal extends exactly `previous`: its sources before its own and its events of earlier sources."""
    own = own_source(journal)
    return (journal.source_prose_ids[:-1] == previous.source_prose_ids
            and [event for event in journal.events if event.source_version_id != own] == previous.events)


def carry_journal(previous: MemoryJournal, journal: MemoryJournal, sources: dict | None = None) -> MemoryJournal:
    """`previous` + the scene's own source + its own events unchanged; CarryFailed when an own event names a claim the
    new previous journal does not have, or (with `sources`, id -> text) the carried journal does not validate."""
    own = own_source(journal)
    if own is None:
        raise CarryFailed('Пам’ять сцени не має власного джерела')
    events = [event for event in journal.events if event.source_version_id == own]
    known = {event.claim_id for event in previous.events}
    for event in events:
        if event.resolves_claim_id is not None and event.resolves_claim_id not in known:
            raise CarryFailed(CARRY_MISSING)
        if event.operation == 'add':
            known.add(event.claim_id)
        elif event.claim_id not in known:
            raise CarryFailed(CARRY_MISSING)
    try:
        carried = _extend(previous, own, [event.model_copy(deep=True) for event in events],
                          max(previous.schema_version, journal.schema_version))
        if sources is not None:
            validate_memory_journal(carried, sources)
    except (ValueError, KeyError) as exc:
        raise CarryFailed(str(exc)) from None
    return carried


def _predecessor(before):
    """The scene whose memory a scene extends directly; None for a merge, a series start or a first scene."""
    return before.ancestors[-1].id if before.ancestors and not before.merge_key else None


def _differs(view, reader, scene, before):
    """True/False: the scene's journal does/does not extend the journal of its current previous memory; None when
    there is nothing to compare (no previous memory) or a journal is unreadable."""
    from ..storage.context_view import memo
    from .journal import load_memory
    from .previous import read_previous_journal
    memory_id = scene.heads.get('memory')
    if not memory_id or before.memory_id is None:
        return None
    try:
        journal = memo(reader, ('memory', memory_id, 'scene'), lambda: load_memory(reader.read_text(memory_id)))
        previous = read_previous_journal(view, before, peek=True)
    except (ValueError, KeyError, OSError):
        return None
    return not same_inheritance(previous, journal)


def _compute(view) -> dict:
    from .previous import _peek_view, previous_memory
    runs = getattr(view, 'memory_carries', None) or []
    remaining, failures, after = set(), set(), {}
    for index, run in enumerate(runs):
        # A paused, failed or interrupted carry still covers its remaining scenes until a later carry run replaces it.
        if run.state in ACTIVE or (run.state in STALLED and index == len(runs) - 1):
            remaining.update(task.get('scene_id') for task in run.tasks[run.cursor:])
        checkpoint = run.checkpoint or {}
        if checkpoint.get('failed_scene_id'):
            key = (checkpoint['failed_scene_id'], checkpoint.get('memory_id'))
            failures.add(key)
            # The scenes the stopped run did not reach still inherit the old memory: they wait while the stop holds.
            ids = [task.get('scene_id') for task in run.tasks]
            start = ids.index(key[0]) + 1 if key[0] in ids else len(ids)
            after.setdefault(key, set()).update(ids[start:])
    failed_scenes = {scene_id for scene_id, _ in failures}
    waiting = set().union(*after.values()) if after else set()
    if not remaining and not failures:
        return {}
    reader = _peek_view(view)
    states, blockers = {}, {}
    for scene in sorted((s for s in view.scenes.values() if not s.trashed_at), key=lambda s: (s.position, s.id)):
        if scene.id not in remaining | failed_scenes | waiting or not scene.heads.get('memory'):
            continue
        blocker = next((key[0] for key, ids in after.items() if scene.id in ids and states.get(key[0]) == 'failed'
                        and view.scenes[key[0]].heads.get('memory') == key[1]), None)
        if blocker is not None:
            states[scene.id], blockers[scene.id] = 'pending', blocker
            continue
        before = previous_memory(view, scene, peek=True, require=False)
        differs = _differs(view, reader, scene, before)
        if scene.id in remaining and (differs or states.get(_predecessor(before)) == 'pending'):
            states[scene.id] = 'pending'
        elif differs is False:
            states[scene.id] = 'current'
        elif differs and (scene.id, scene.heads['memory']) in failures:
            states[scene.id] = 'failed'
    return {'states': states, 'blockers': blockers}


def stalled_carry(view):
    """The latest carry run of the story when it stopped before its end (paused, failed, interrupted): its remaining
    scenes stay pending until it is resumed or cancelled."""
    runs = getattr(view, 'memory_carries', None) or []
    return runs[-1] if runs and runs[-1].state in STALLED else None


def _computed(view) -> dict:
    from ..storage.context_view import memo
    return memo(view, ('carry_states',), lambda: _compute(view) or {'states': {}, 'blockers': {}})


def carry_states(view) -> dict:
    """{scene_id: state} for the scenes a carry run covers or stopped at; a scene outside carry runs is absent. A scene
    after a failed scene that the stopped run did not reach is `pending` while the failure holds."""
    return _computed(view)['states']


def carry_blocker(view, scene_id: str) -> str | None:
    """The failed scene a `pending` scene waits for (the stopped run did not reach it), else None."""
    return _computed(view)['blockers'].get(scene_id)


class CarryRefused(ValueError):
    """A model stage refused while the memory is carried; `code` tells a waiting carry from a stopped one."""

    def __init__(self, text: str, code: str):
        super().__init__(text)
        self.code = code


def carry_refused(view, scene_id: str) -> CarryRefused:
    """The refusal for a waiting scene: `carry_pending` clears by itself when the carry reaches it, `carry_blocked` waits
    for the author (stage auto-retry spec §5)."""
    text = carry_refusal(view, scene_id)
    return CarryRefused(text, 'carry_pending' if text == CARRY_PENDING else 'carry_blocked')


def blocked_scene_title(view, scene_id: str) -> str | None:
    """The title of the scene the carry stopped at, when the scene (or the one its memory extends) waits for it; None when
    nothing waits or the carry still moves."""
    states = carry_states(view)
    scene = view.scenes.get(scene_id)
    candidates = [scene_id]
    if scene is not None and not scene.trashed_at:
        from .previous import previous_memory
        candidates.append(_predecessor(previous_memory(view, scene, peek=True, require=False)))
    for candidate in candidates:
        blocker = carry_blocker(view, candidate) if states.get(candidate) == 'pending' else None
        if blocker:
            return view.scenes[blocker].title
    return None


def editor_stop_title(view, scene_id: str) -> str | None:
    """EDITOR-CARRY (amendment 1, points 3 and 4): the title of the stop scene a separate editor run waits for. Beyond
    `blocked_scene_title` it sees the stop right before a scene that has no memory of its own, and a stop that keeps the
    merge before the scene from being made; the other stages keep to `carry_blocks`."""
    title = blocked_scene_title(view, scene_id)
    states = carry_states(view)
    scene = view.scenes.get(scene_id)
    if title is not None or not states or scene is None or scene.trashed_at:
        return title
    from .previous import previous_memory
    before = previous_memory(view, scene, peek=True, require=False)
    if before.merge_key:
        from ..storage.memory_merges import merge_point
        story = view.peek_story(scene.story_id)
        sources = merge_point(story, view.peek_scenes(story.id), scene_id=scene_id).heads if before.memory_id is None else ()
    else:
        sources = () if scene.heads.get('memory') or not before.ancestors else (before.ancestors[-1].id,)
    stops = (source if states.get(source) == 'failed' else carry_blocker(view, source) for source in sources)
    return next((view.scenes[stop].title for stop in stops if stop), None)


def editor_stop(view, scene_id: str) -> str | None:
    """EDITOR-CARRY §2, for an editor that reads the memory: the title of the stop scene its consent names, None when nothing
    waits; CarryRefused while the carry still moves."""
    title = editor_stop_title(view, scene_id)
    if title is None and carry_blocks(view, scene_id):
        raise carry_refused(view, scene_id)
    return title


def refuse_blocked_merge(view, scene_id: str) -> None:
    """EDITOR-CARRY (amendment 1, point 3): the merge before the scene cannot be made while the carry is stopped, so an
    editor of any mode is refused with the stop scene instead of a call for the merge or a stale draft."""
    title = editor_stop_title(view, scene_id)
    if title is None:
        return
    from .previous import previous_memory
    before = previous_memory(view, view.scenes[scene_id], peek=True, require=False)
    if before.merge_key and before.memory_id is None:
        raise CarryRefused(CARRY_BLOCKED.replace('{p0}', title), 'carry_blocked')


def _source_to_approve(view, reason):
    """The source behind this reason of a stale version when approving its link is enough to cure it, else None."""
    from ..storage.snapshots import freshness
    source = view.versions.get(reason.version_id) if reason.reason == 'source_stale' else None
    causes = {cause.reason for cause in freshness(view, source.id).reasons} if source is not None else set()
    return source if causes and causes <= {'link_unchecked', 'link_discrepancy'} else None


def stale_draft_behind_stop(view, scene_id: str, refused, draft_id: str | None = None) -> ValueError:
    """EDITOR-CARRY (amendment 1, point 5): what a separate editor says instead of `refused` (a `StaleMaterial`) when it is
    the scene's stale draft and the carry is stopped before the scene. No new draft can be made there, but a draft stale only
    through links the author can approve needs none: the refusal then names the first such source in book order and only
    its approval. `draft_id` — the draft a single edit works on: its prose mode reads the brief first, so an unchecked brief
    is refused for that draft. Any other material keeps its own refusal."""
    from ..generation.context import stale_material_message
    from ..storage.link_records import LINKS
    from ..storage.snapshots import HEAD_LINK, freshness
    ref = refused.ref
    draft = ref if ref.kind == 'draft' and ref.stale and ref.complete else None
    if ref.kind == 'brief' and draft_id:
        draft = view.versions.get(draft_id)
    title = editor_stop_title(view, scene_id) if draft is not None else None
    if title is None:
        return refused
    sources = [_source_to_approve(view, reason) for reason in freshness(view, draft.id).reasons]
    if sources and None not in sources:
        first = min(sources, key=lambda source: (view.scenes[source.scene_id].position, LINKS.index(HEAD_LINK[source.kind])))
        discrepancy = any(cause.reason == 'link_discrepancy' for cause in freshness(view, first.id).reasons)
        text = None if discrepancy else APPROVE_FOR_DRAFT.get(HEAD_LINK[first.kind])
        return ValueError(text.replace('{p0}', view.scenes[first.scene_id].title) if text else stale_material_message(view, first))
    if draft is not ref:
        return refused
    return ValueError(STALE_DRAFT_BLOCKED.replace('{p0}', title))


def require_chat_editor(view, scene_id: str, edit_mode: str) -> None:
    """EDITOR-CARRY §2: the chat's editor that reads no memory (`diff`, `patches`) does not wait for the carry; `prose` waits,
    because the consent to the old memory is given only in the app. `edit_mode` is the effective mode of the scene."""
    from ..domain import RevisionConflict
    try:
        refuse_blocked_merge(view, scene_id)
    except CarryRefused as refused:
        raise RevisionConflict(str(refused)) from refused
    if edit_mode != 'prose':
        return
    title = editor_stop_title(view, scene_id)  # also the stop right before the scene, which `carry_blocks` does not see
    if title is not None:
        raise RevisionConflict(CARRY_BLOCKED.replace('{p0}', title))
    if carry_blocks(view, scene_id):
        raise RevisionConflict(carry_refusal(view, scene_id))


def carry_refusal(view, scene_id: str) -> str:
    """The refusal text for a scene that waits: the failed scene it waits for, or «Пам’ять переноситься»."""
    title = blocked_scene_title(view, scene_id)
    return CARRY_PENDING if title is None else CARRY_BLOCKED.replace('{p0}', title)


def carry_state(view, scene_id: str) -> CarryState | None:
    """`pending` while an active carry run has not passed the scene and there is something to carry (or its previous
    scene is pending), `failed` when a finished run could not carry the scene's current memory and it still differs,
    `current` when its journal extends the current previous journal; None when there is nothing to compare or the
    journal diverged without a carry run (legacy, not marked)."""
    states = carry_states(view)
    if scene_id in states:
        return states[scene_id]
    scene = view.scenes.get(scene_id)
    if scene is None or scene.trashed_at:
        return None
    from .previous import _peek_view, previous_memory
    differs = _differs(view, _peek_view(view), scene, previous_memory(view, scene, peek=True, require=False))
    return 'current' if differs is False else None


def carry_blocks(view, scene_id: str) -> bool:
    """Model stages of the scene wait: its memory, or the memory it extends, is still to be carried."""
    states = carry_states(view)
    if not states:
        return False
    if states.get(scene_id) == 'pending':
        return True
    scene = view.scenes.get(scene_id)
    if scene is None or scene.trashed_at:
        return False
    from .previous import previous_memory
    return states.get(_predecessor(previous_memory(view, scene, peek=True, require=False))) == 'pending'


def carry_waits_outside(view, target_ids: list[str]) -> str | None:
    """MEMORY-CARRY (design 2026-12-20 carry-rebuild §2): the first target of a memory rebuild whose model stages wait
    for a scene the run does not rebuild before it; None when every wait is on an earlier target of the run."""
    for index, scene_id in enumerate(target_ids):
        if not carry_blocks(view, scene_id):
            continue
        blocker = carry_blocker(view, scene_id)
        scene = view.scenes.get(scene_id)
        if blocker is None and scene is not None:
            from .previous import previous_memory
            predecessor = _predecessor(previous_memory(view, scene, peek=True, require=False))
            blocker = carry_blocker(view, predecessor) if predecessor else None
        if blocker is None or blocker not in target_ids[:index]:
            return scene_id
    return None


def require_not_carrying(repo, scene_id: str) -> None:
    """MCP-BRIDGE: a chat stage result or chat draft waits for the carry like a model stage (409)."""
    from ..domain import RevisionConflict
    scene = repo.get_scene(scene_id)
    view = repo.context_view(scene.story_id)
    if carry_blocks(view, scene_id):
        raise RevisionConflict(carry_refusal(view, scene_id))


def carried_to(view, old_id: str | None, new_id: str | None) -> bool:
    """`new_id` carries `old_id` (directly or through a chain of carries)."""
    if not old_id or not new_id or old_id == new_id:
        return False
    ref = view.versions.get(new_id)
    for _ in range(MAX_CHAIN):
        if ref is None or not ref.memory_carry_of:
            return False
        if ref.memory_carry_of == old_id:
            return True
        ref = view.versions.get(ref.memory_carry_of)
    return False


def carry_successor(view, memory_id: str) -> str | None:
    """The current memory head of the memory's scene when it carries this memory."""
    ref = view.versions.get(memory_id)
    scene = view.scenes.get(ref.scene_id) if ref is not None and ref.kind == 'memory' and ref.scene_id else None
    head = scene.heads.get('memory') if scene is not None and not scene.trashed_at else None
    return head if carried_to(view, memory_id, head) else None
