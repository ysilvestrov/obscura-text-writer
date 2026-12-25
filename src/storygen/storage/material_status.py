"""Per-scene state of brief, prose and memory heads, from freshness alone (R-44 PR 1 replaces R-28 scene_status)."""


from .link_records import latest_invalidation
from .links import scene_links, scene_validity, decision_marker
from .outline import is_outline


def material_status(view):
    """{scene_id: {brief, prose: pending|current|missing, memory: needs_update|current|missing, links, validity}}.

    links: {brief|prose|memory: {status, source, reason, fingerprint}} and validity of the scene (VALID-LINKS); a link
    whose current fingerprint has an auditor verdict also carries its confidence, discrepancies and summary (the panel).
    draft_form: 'outline' only when the draft head is an outline (SCENE-OUTLINE); absent otherwise.
    previous_scene_id: only when brief or prose is unavailable for want of a previous memory and the scene continues a
    plain earlier scene (no merge, no series start) — the panel offers to create that scene's memory.
    carry_run: {id, state} of the stalled latest carry run while the scene's memory waits for it — the panel offers to
    resume or cancel it (MEMORY-CARRY).
    carry_failed_scene_id: the failed scene a waiting scene's memory depends on, when the carry stopped there before
    reaching it — the panel offers a new memory or a rebuild of that scene.

    Read-only: shared view models (peek_*) and the recomputed stale flag; get_version would deep-copy each head."""
    def stale(id):
        view.peek_version(id)
        return view.is_stale(id)
    from ..memory.carry import carry_blocker, stalled_carry
    stalled=stalled_carry(view)
    rows={}
    for scene in view.peek_scenes(view.story.id):
        values={}
        for material in ('brief','prose'):
            id=scene.heads.get(material)
            waiting=id and (stale(id) or material=='prose' and view.effective_scene(scene.id).needs_review)
            values[material]='missing' if not id else 'pending' if waiting else 'current'
        id=scene.heads.get('memory')
        values['memory']='missing' if not id else 'needs_update' if stale(id) else 'current'
        states=scene_links(view,scene.id)
        values['links']={link:_with_verdict(view,scene.id,state) for link,state in states.items()}
        if states['prose'].status=='unchecked':  # the page sends it back with the author's agreement on the prose (VALID-LINKS-S17)
            values['links']['prose']['invalidation_marker']=latest_invalidation(view)
        values['validity']=scene_validity(view,scene.id)
        draft=scene.heads.get('draft')
        if draft and is_outline(view.peek_version(draft)):
            values['draft_form']='outline'  # SCENE-OUTLINE: the scene list says «конспект»; absent for prose
        if any(state.reason=='no_previous_memory' for state in states.values()):
            previous=_plain_previous(view,scene)
            if previous:values['previous_scene_id']=previous
        blocker=carry_blocker(view,scene.id) if states['memory'].reason=='carry_pending' else None
        if blocker:
            values['carry_failed_scene_id']=blocker
        elif stalled and states['memory'].reason=='carry_pending':
            values['carry_run']={'id':stalled.id,'state':stalled.state}
        rows[scene.id]=values
    return rows


def _plain_previous(view,scene):
    from ..memory.previous import previous_memory
    before=previous_memory(view,scene,peek=True,require=False)
    if before.merge_key or before.series_start or not before.ancestors:
        return None
    return before.ancestors[-1].id


def _with_verdict(view,scene_id,state):
    """The link state, plus the auditor's confidence, discrepancies and summary (stored as the verdict's reason) when the
    verdict for the current fingerprint is the auditor's."""
    values=state.as_dict()
    if state.status in {'unchecked','discrepancy'}:
        values['decision_marker']=decision_marker(view,scene_id,state.link)  # the page sends it back with the author's decision (VALID-LINKS-S08)
    verdict=view.link_verdicts.get((scene_id,state.link,state.fingerprint)) if state.fingerprint else None
    if verdict is not None and verdict.source=='auditor' and state.source=='auditor':
        values['confidence']=verdict.confidence
        values['discrepancies']=[item.model_dump() for item in verdict.discrepancies]
        values['summary']=verdict.reason
    return values
