"""VALID-LINKS-S08: the author's decision on a link of a scene, CAS on the link fingerprint and its last event."""
from ..domain import RevisionConflict, now
from .context_view import ContextView
from .link_records import (LinkVerdict, ProseApproval, ProseEquivalence, invalidated_after, new_verdict_id,
                           write_equivalence, write_verdict, PROSE_KINDS)
from .links import decision_marker, link_state, scene_links, scene_validity

# Z3 «keep the previous memory» also records a prose equivalence. An unavailable link (carry_failed, no memory) is a
# conflict: only a new memory of the scene clears it.
DECIDABLE = {'brief', 'prose', 'memory'}
CARRY_FAILED = 'Пам’ять сцени не перенесено на нову пам’ять попередньої сцени, і рішення автора її не залишить — створіть нову пам’ять цієї сцени'

LINK_CHANGED = 'Зв’язок сцени змінився; оновіть сторінку'
PROSE_WITH_MEMORY = 'Прозу підтверджують лише разом із пам’яттю тієї самої сцени'


class LinkDecisionRefused(ValueError):
    """The link cannot take this decision (422)."""


def _approve(db, scene, state) -> LinkVerdict:
    """The author's valid verdict for the current fingerprint of a link, inside the caller's transaction."""
    verdict = LinkVerdict(id=new_verdict_id(), story_id=scene.story_id, scene_id=scene.id, link=state.link, inputs=state.inputs,
                          fingerprint=state.fingerprint, source='author', outcome='valid', created_at=now())
    write_verdict(db, verdict)
    return verdict


def prose_approval(view, scene_id: str | None) -> dict | None:
    """What the page needs to ask for the author's agreement on an unchecked prose; None for any other state of Z2."""
    scene = view.scenes.get(scene_id)
    if scene is None or scene.trashed_at:
        return None
    state = link_state(view, scene_id, 'prose')
    if state.status != 'unchecked':
        return None
    return {'fingerprint': state.fingerprint, 'prose_version_id': scene.heads['prose']}


def approve_prose(db, view, scene_id: str, approval: ProseApproval) -> bool:
    """VALID-LINKS-S16/S17: the author's agreement given together with a memory run or a kept memory, inside the caller's
    write transaction. True when a verdict was written; a prose already valid for this fingerprint needs none. Anything the
    author did not see (other material, a discrepancy, a later card change) is a conflict."""
    state = link_state(view, scene_id, 'prose')
    if state.fingerprint != approval.fingerprint or state.status not in {'valid', 'unchecked'}:
        raise RevisionConflict(LINK_CHANGED)
    if state.status == 'valid':
        return False
    if invalidated_after(view, scene_id, 'prose', approval.invalidation_marker):
        raise RevisionConflict(LINK_CHANGED)
    _approve(db, view.scenes[scene_id], state)
    return True


def decide_link(repo, scene_id: str, link: str, action: str, fingerprint: str, marker: str | None,
                prose: ProseApproval | None = None) -> dict:
    """`marker`: `decision_marker` of the state the author saw; a card change or an auditor verdict keeps the fingerprint, so
    another marker (or none, from an older page) is a conflict unless the link is valid by now. `prose`: keeping the previous memory also confirms the prose the author saw (VALID-LINKS-S17), both or neither."""
    if link not in DECIDABLE or action != 'approve':
        raise LinkDecisionRefused('Для цього зв’язку немає такого рішення')
    if prose is not None and link != 'memory':
        raise LinkDecisionRefused(PROSE_WITH_MEMORY)
    scene = repo.get_scene(scene_id)
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        view = ContextView(repo, db, scene.story_id)
        state = link_state(view, scene_id, link)
        if state.reason == 'carry_failed':
            raise RevisionConflict(CARRY_FAILED)
        if state.reason == 'carry_pending':
            from ..memory.carry import carry_refusal
            raise RevisionConflict(carry_refusal(view, scene_id))
        if state.status in {'missing', 'unavailable'} or state.fingerprint != fingerprint:
            raise RevisionConflict(LINK_CHANGED)
        if state.status != 'valid' and marker != decision_marker(view, scene_id, link):
            raise RevisionConflict(LINK_CHANGED)
        written = prose is not None and approve_prose(db, view, scene_id, prose)
        if state.status != 'valid':
            verdict = _approve(db, scene, state)
            if link == 'memory':
                _record_equivalence(db, view, scene_id, verdict)
            written = True
        if written:
            view = ContextView(repo, db, scene.story_id)
            state = link_state(view, scene_id, link)
        return {'link': state.as_dict(), 'validity': scene_validity(view, scene_id)}


def _record_equivalence(db, view, scene_id, verdict) -> None:
    """The prose the kept memory was made from (the last source of its journal) is equivalent to the current prose."""
    from ..memory.journal import load_memory
    heads = view.scenes[scene_id].heads
    sources = load_memory(view.read_text(heads['memory'])).source_prose_ids
    old = sources[-1] if sources else None
    ref = view.versions.get(old) if old else None
    if ref is not None and ref.scene_id == scene_id and ref.kind in PROSE_KINDS and old != heads['prose']:
        write_equivalence(db, ProseEquivalence(id=new_verdict_id(), story_id=verdict.story_id, scene_id=scene_id,
                                               old_prose_id=old, new_prose_id=heads['prose'], verdict_id=verdict.id,
                                               created_at=verdict.created_at))


class InvalidationTargetMissing(KeyError):
    """A scene of the request is unknown, trashed or belongs to another story (404)."""


def invalidate_links(repo, story_id: str, scene_ids: list[str], reason: dict) -> list[str]:
    """VALID-LINKS rule (г): the author's «Так» after a card or location change. One transaction; for every scene one
    LinkInvalidation of Z1 and Z2 with their current fingerprints (a missing link and link_state's own unavailable are
    skipped, an auditor's unavailable verdict is covered; a scene with neither writes nothing). Returns the scenes that
    got a record."""
    from .link_records import InvalidationReason, LinkInvalidation, write_invalidation, CARD_LINKS
    cause = InvalidationReason.model_validate(reason)
    written = []
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        view = ContextView(repo, db, story_id)  # an unknown or trashed story raises KeyError
        for scene_id in scene_ids:
            scene = view.scenes.get(scene_id)
            if scene is None or scene.trashed_at:
                raise InvalidationTargetMissing(scene_id)
        stamp = now()
        for scene_id in dict.fromkeys(scene_ids):
            states = scene_links(view, scene_id)
            links = [link for link in CARD_LINKS if states[link].status != 'missing'
                     and not (states[link].status == 'unavailable' and states[link].source is None)]
            if not links:
                continue
            write_invalidation(db, LinkInvalidation(id=new_verdict_id(), story_id=story_id, scene_id=scene_id, links=links,
                                                    fingerprints={link: states[link].fingerprint for link in links},
                                                    reason=cause, created_at=stamp))
            written.append(scene_id)
    return written


def write_auditor_verdict(repo, story_id: str, scene_id: str, link: str, *, fingerprint: str | None, marker: int | None,
                          outcome: str, confidence: int | None = None, discrepancies=(), reason: str | None = None,
                          attempt_id: str | None = None, run_id: str | None = None) -> tuple[str, str | None]:
    """VALID-LINKS: the auditor's verdict in one transaction with CAS. ('written', id); ('stale', None) when the link
    fingerprint differs from `fingerprint` or, with a `marker`, an invalidation of this link of the scene has a rowid
    above it (design §7: a card invalidation covers only CARD_LINKS, so it never makes a Z3 verdict stale);
    ('structural', None) when link_state itself reports the link unavailable (no previous memory, carry, no memory):
    such a state clears with its cause, while a record would outlive it under the same fingerprint."""
    from .link_records import load_latest_invalidation_rowid
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        view = ContextView(repo, db, story_id)
        state = link_state(view, scene_id, link)
        if state.status == 'unavailable' and state.source is None:
            return 'structural', None
        if fingerprint is None or state.status == 'missing' or state.fingerprint != fingerprint:
            return 'stale', None
        if marker is not None and load_latest_invalidation_rowid(db, story_id) > marker and \
                invalidated_after(view, scene_id, link, marker):
            return 'stale', None
        verdict = LinkVerdict(id=new_verdict_id(), story_id=story_id, scene_id=scene_id, link=link, inputs=state.inputs,
                              fingerprint=fingerprint, source='auditor', outcome=outcome, confidence=confidence,
                              discrepancies=list(discrepancies), reason=reason, attempt_id=attempt_id, run_id=run_id,
                              created_at=now())
        write_verdict(db, verdict)
        if link == 'memory' and outcome == 'valid':
            _record_equivalence(db, view, scene_id, verdict)  # Z3 kept after a prose change (design §4)
    return 'written', verdict.id
