"""Read-only, scene-scoped author consent for using historical memory evidence."""
import hashlib
import json
from .journal import MemoryJournal, load_memory, validate_memory_journal


APPROVAL_NEEDED='Попередня пам’ять потребує авторського підтвердження'


class MemoryApprovalRequired(ValueError):
    def __init__(self,review):
        super().__init__(APPROVAL_NEEDED)
        self.review=review


APPROVAL_CHANGED='Дані змінилися після підтвердження пам’яті; перегляньте їх заново'


class EditorApprovalChanged(ValueError):
    """EDITOR-CARRY: the consent of a prose edit is not for the memory and prose it would read now; no call is made."""
    def __init__(self):
        super().__init__(APPROVAL_CHANGED)


def _candidate(view,scene_id,editor=False):
    """`editor`: a memory that waits for the carry is returned for the author's consent instead of refused; the caller
    decides whether the consent may be offered (the link reason is the same for a moving and a stopped carry)."""
    scene=view.get_scene(scene_id)
    from .previous import previous_memory, read_previous_journal
    before=previous_memory(view,scene)  # MergeRequired (a ValueError) when a merge point has no usable merge
    previous=before.ancestors
    if not previous and not before.series_start:return MemoryJournal(),None,[],False
    if before.series_start:
        # SERIES: a first scene extends the book's start snapshot; its records are quoted from the snapshot text.
        ref=view.get_version(before.memory_id)
        if ref.kind!='series_start' or ref.story_id!=scene.story_id or not ref.complete:
            raise ValueError('Знімок початку серії належить іншому твору')
        from .series_start import read_source
        journal=read_previous_journal(view,before)
        validate_memory_journal(journal,{ref.id:read_source(view,ref.id,ref)})
        return journal,None,[],False
    memory_id=before.memory_id
    if not memory_id:raise ValueError('Спершу оновіть пам’ять попередньої сцени')
    ref=view.get_version(memory_id)
    owner_ok=ref.kind=='memory_merge' and ref.scene_id is None if before.merge_key else ref.kind=='memory' and ref.scene_id==previous[-1].id
    if not owner_ok or ref.story_id!=scene.story_id or not ref.complete:
        raise ValueError('Попередня пам’ять незавершена або належить іншій сцені')
    if not editor and ref.stale and not before.merge_key and hasattr(view,'freshness_cache'):
        # MEMORY-CARRY: a previous memory still to be carried, or one the carry could not apply, is not extended; the
        # refusal names the scene and what the author can do.
        from ..storage.links import link_state
        if link_state(view,previous[-1].id,'memory').reason in {'carry_pending','carry_failed'}:
            from ..generation.context import stale_material_message
            raise ValueError(stale_material_message(view,ref))
    journal=read_previous_journal(view,before)
    # Only kind/scene_id/story_id/complete/sha256 are read below; a Repository (execute_stage) has no peek_version.
    peek=getattr(view,'peek_version',view.get_version)
    sources={};current=[];changed_text=changed_versions=0
    ids=journal.source_prose_ids
    if len(ids)==len(previous)+1:
        # SERIES: scene 0 — the book's start snapshot heads the journal of a series book.
        from .series_start import read_source
        try:start=peek(ids[0])
        except KeyError:raise ValueError('Попередня пам’ять містить невідоме або стороннє джерело') from None
        if start.kind!='series_start' or start.story_id!=scene.story_id or not start.complete:
            raise ValueError('Попередня пам’ять не відповідає порядку попередніх сцен')
        sources[ids[0]]=read_source(view,ids[0],start)
        ids=ids[1:]
    if len(ids)!=len(previous):
        raise ValueError('Попередня пам’ять не відповідає порядку попередніх сцен')
    for item,old_id in zip(previous,ids):
        try:old=peek(old_id)
        except KeyError:raise ValueError('Попередня пам’ять містить невідоме або стороннє джерело') from None
        current_id=item.heads.get('prose')
        if not current_id:raise ValueError('Потрібні актуальна проза й пам’ять попередніх сцен')
        selected=peek(current_id)
        for source in [old,selected]:
            if source.story_id!=scene.story_id or source.scene_id!=item.id or source.kind not in {'manual','edited'} or not source.complete:
                raise ValueError('Попередня пам’ять містить джерело іншої або майбутньої сцени')
        sources[old_id]=view.read_text(old_id)
        view.read_text(current_id)
        current.append(current_id)
        changed_versions+=old_id!=current_id
        changed_text+=old.sha256!=selected.sha256
    validate_memory_journal(journal,sources)
    provenance=list(ref.dependency_snapshot.memory_provenance) if ref.dependency_snapshot else []
    pairs=approved_source_pairs(provenance)
    from ..storage.link_records import equivalent_pairs
    # VALID-LINKS: a prose change the auditor or the author kept for the ancestor's memory needs no confirmation here.
    needs_confirmation=ref.stale or any(old!=selected and (old,selected) not in pairs|equivalent_pairs(view,item.id)
                                        for item,old,selected in zip(previous,ids,current))
    baseline={'scene_id':scene.id,'revision':scene.revision,'heads':scene.heads,'characters':scene.character_ids,
              'prefix':[(s.id,s.heads.get('prose')) for s in previous],
              'memory_id':ref.id,'memory_sha256':ref.sha256,'stale':ref.stale,
              'source_hashes':[(id,peek(id).sha256) for id in sources]}
    fingerprint=hashlib.sha256(json.dumps(baseline,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    review={'fingerprint':fingerprint,'scene_id':scene.id,'memory_id':ref.id,'memory_scene_number':previous[-1].position+1,
            'source_prose_ids':ids,'current_source_prose_ids':current,
            'changed_version_count':changed_versions,'changed_text_count':changed_text,'risk':bool(changed_text)}
    return journal,review,provenance,needs_confirmation


def memory_for_update(view,scene_id,approval=None):
    journal,review,provenance,needs_confirmation=_candidate(view,scene_id)
    if approval is not None and (not needs_confirmation or review['fingerprint']!=approval):
        raise ValueError(APPROVAL_CHANGED)
    if needs_confirmation:
        if approval is None:raise MemoryApprovalRequired(review)
        provenance=[*provenance,review]
        return journal,review,provenance
    return journal,None,provenance


def _editor_candidate(view,scene_id):
    """(journal, review or None, provenance) for the prose editor. The fingerprint covers what the consent is about: the old
    memory and the earlier prose, not the edited scene itself."""
    journal,review,provenance,needs_confirmation=_candidate(view,scene_id,editor=True)
    if not needs_confirmation:return journal,None,provenance
    peek=getattr(view,'peek_version',view.get_version)
    baseline={'scene_id':review['scene_id'],'memory_id':review['memory_id'],'memory_sha256':peek(review['memory_id']).sha256,
              'sources':[[old,peek(old).sha256,current,peek(current).sha256]
                         for old,current in zip(review['source_prose_ids'],review['current_source_prose_ids'])]}
    fingerprint=hashlib.sha256(json.dumps(baseline,sort_keys=True).encode()).hexdigest()
    return journal,{**review,'fingerprint':fingerprint},provenance


def editor_memory_review(view,scene_id):
    """EDITOR-CARRY: what the author confirms before a prose edit over the old memory; None when nothing needs a consent."""
    return _editor_candidate(view,scene_id)[1]


def memory_for_editor(view,scene_id,approval):
    """(journal, review, provenance with the review) for a prose edit the author consented to; only the fingerprint is
    compared, so a new carry in the queue does not void the consent. Earlier scenes rebuilt since (one inserted or moved, a
    prose or memory head gone) no longer match the consent either; a missing merge and a damaged file keep their refusal."""
    from ..domain import StorageCorruption
    from .previous import MergeRequired
    try:journal,review,provenance=_editor_candidate(view,scene_id)
    except (MergeRequired,StorageCorruption):raise
    except ValueError as exc:raise EditorApprovalChanged() from exc
    if review is None or review['fingerprint']!=approval:raise EditorApprovalChanged()
    return journal,review,[*provenance,review]


def editor_consent(view,scene_id,approval,blocked_scene):
    """EDITOR-CARRY §4, shared by the edit stage and the edit loop: (the consent to build the context with, the review to
    offer). `blocked_scene` is the scene the carry stopped at, None when this editor does not wait for a stopped carry; a
    consent is then left over and refused. Without a consent the context is built on the review's own fingerprint, so that
    every other check runs before it is offered; no review means there is nothing to confirm (the first scene of an arc)."""
    if approval is not None:
        if blocked_scene is None:raise EditorApprovalChanged()
        memory_for_editor(view,scene_id,approval)  # an outdated consent is named before the material it made stale
        return approval,None
    review=editor_memory_review(view,scene_id) if blocked_scene is not None else None
    return (review['fingerprint'],review) if review else (None,None)


def offer_editor_consent(result,review,blocked_scene):
    """Turns the readiness of an editor that passed every other check into the question to the author."""
    result.update(ready=False,can_confirm=True,reason=APPROVAL_NEEDED,memory_review=review,carry_blocked_scene=blocked_scene)


def journal_for_read(view,scene_id):
    journal,review,provenance,needs_confirmation=_candidate(view,scene_id)
    if needs_confirmation:
        raise ValueError('Спершу оновіть пам’ять попередньої сцени')
    return journal


def provenance_warnings(provenance):
    if not provenance:return []
    if any(p.risk if hasattr(p,'risk') else p['risk'] for p in provenance):
        return ['Пам’ять використовує історичні факти після авторського підтвердження; попередню прозу змінено, факти можуть потребувати перегляду.']
    return ['Автор підтвердив використання попередньої пам’яті; історичні джерела й цитати збережено.']


def approved_source_pairs(provenance):
    return {(old,current) for approval in provenance
            for old,current in zip(approval.source_prose_ids,approval.current_source_prose_ids)}


def provenance_before(view,scene_id):
    scene=view.get_scene(scene_id)
    from .previous import previous_memory
    before=previous_memory(view,scene,require=False)
    if not before.memory_id:return []
    ref=view.get_version(before.memory_id)
    return list(ref.dependency_snapshot.memory_provenance) if ref.dependency_snapshot else []


def memory_for_manual_edit(view,scene_id):
    """A current output's consent may support its manual edits, never a new model call."""
    journal,review,provenance,needs_confirmation=_candidate(view,scene_id)
    if not needs_confirmation:return journal,provenance,[]
    scene=view.get_scene(scene_id)
    current_id=scene.heads.get('memory')
    ref=view.get_version(current_id) if current_id else None
    snapshot=ref.dependency_snapshot if ref else None
    if ref and ref.kind=='memory' and ref.scene_id==scene_id and ref.complete and not ref.stale and snapshot:
        for approval in snapshot.memory_provenance:
            if (approval.scene_id==scene_id and approval.memory_id==review['memory_id']
                    and approval.memory_id in snapshot.accepted_stale_memory_ids
                    and approval.source_prose_ids==review['source_prose_ids']
                    and approval.current_source_prose_ids==review['current_source_prose_ids']):
                view.read_text(current_id)
                return journal,list(snapshot.memory_provenance),[approval.memory_id]
    raise ValueError('Спершу оновіть пам’ять попередньої сцени')
