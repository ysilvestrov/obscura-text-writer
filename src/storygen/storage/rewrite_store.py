"""One transaction publishes the draft, the decision and the working notes of a rewrite review."""
import hashlib
from ..domain import StageAttempt,VersionRef,RevisionConflict,new_id,now
from ..authoring.comments import CommentSet
from ..dependency_models import DependencySnapshot
from ..copyediting import validate_indices
from ..sentence_groups import author_variant_keys,author_variant_text,validate_group_selection
from .context_view import ContextView
from .comment_store import _latest,_insert_comment_set
from .invalidation import invalidate_in_transaction


def selection_effect(view,attempt,source,original,text,indices,split,variants):
    """What a decision changes: 'same' — nothing, it repeats the last one; 'keep' — the draft already has this text;
    'return' — back to the source version (R23-APPLY-S04); 'new' — a new draft version."""
    from ..rewriting import last_result
    decisions=attempt.context.get('rewrite_decisions',[]);head=last_result(attempt,source.id)
    if decisions and (decisions[-1]['selected_indices'],decisions[-1].get('split_groups',[]),decisions[-1].get('author_variants',{}))==(indices,split,variants):return 'same'
    if text==(original if head==source.id else view.read_text(head)):return 'keep'
    return 'return' if text==original else 'new'


def _outline_mode_on_return(scene,source,decisions):
    """The outline mode the scene had when the last decision left the source; older decisions did not record it."""
    from .outline import outline_mode_after
    on_source=True;before=None
    for item in decisions:
        if on_source and item['result_version_id']:before=item.get('outline_mode_before')
        on_source=not item['result_version_id']
    return outline_mode_after(scene,source,'accept') if before is None else before


def publish_rewrite_selection(repo,scene_id,attempt_id,indices,expected_revision,fingerprint,expected_comments_revision,split_groups=(),author_variants=None,auto=False):
    split=sorted(set(split_groups))  # EDIT-SENTENCE-GROUPS-S05
    variants={str(key):text for key,text in author_variant_keys(author_variants).items()}  # S07; as the decision keeps them
    from ..rewriting import proposal_data,ensure_current,last_result
    attempt=repo.get_attempt(attempt_id)
    view=repo.context_view(attempt.story_id)
    _,source,original,proposal,_,_,_=proposal_data(view,attempt)
    indices=validate_indices(indices,len(proposal.edits));validate_group_selection(original,proposal,indices,source.content_format,split)
    text,author_words=author_variant_text(original,proposal,indices,variants,source.content_format,split)
    if not text.strip():raise ValueError('Чернетка не може бути порожньою')
    effect=selection_effect(view,attempt,source,original,text,indices,split,variants)
    ref=None
    if effect=='new':
        id=new_id();raw=text.encode('utf-8')
        ref=VersionRef(id=id,story_id=attempt.story_id,scene_id=scene_id,kind='draft',sha256=hashlib.sha256(raw).hexdigest(),
            relative_path=f'stories/{attempt.story_id}/versions/{id}.txt',input_refs=attempt.context['input_refs'],source_run_id=attempt.run_id,
            content_format=source.content_format,author_words=author_words or None,dependency_snapshot=DependencySnapshot.model_validate(attempt.context['dependency_snapshot']))
        repo.files.write(ref.relative_path,raw)
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        attempt=repo._get(db,'stage_attempts',attempt_id,StageAttempt)
        if attempt.scene_id!=scene_id:raise ValueError('Пропозиція належить іншій сцені')
        view=ContextView(repo,db,attempt.story_id)
        scene,source,original,proposal,_,actual,notes=proposal_data(view,attempt)
        latest=_latest(db,scene.id);decisions=attempt.context.get('rewrite_decisions',[])
        current=latest.revision if decisions and latest else notes.revision
        if scene.revision!=expected_revision or actual!=fingerprint or current!=expected_comments_revision:
            raise RevisionConflict('Сцену, коментарі або пропозицію змінено')
        ensure_current(view,attempt,scene,source,notes,latest)
        indices=validate_indices(indices,len(proposal.edits));validate_group_selection(original,proposal,indices,source.content_format,split)
        if selection_effect(view,attempt,source,original,text,indices,split,variants)!=effect:
            raise RevisionConflict('Сцену, коментарі або пропозицію змінено')
        previous=last_result(attempt,source.id)
        decision=dict(id=new_id(),created_at=now(),source_version_id=source.id,comment_set_id=notes.id,
            selected_indices=indices,split_groups=split,result_version_id=None if previous==source.id else previous,proposal_fingerprint=fingerprint)
        if variants:decision['author_variants']=variants
        if auto:decision['mode']='auto'  # DRAFT-CHAIN: accepted without the author
        if effect=='new':
            if (ref.input_refs!=attempt.context['input_refs'] or ref.dependency_snapshot!=DependencySnapshot.model_validate(attempt.context['dependency_snapshot']) or
                ref.content_format!=source.content_format or (repo.files.read(ref.relative_path,ref.sha256).decode('utf-8'),ref.author_words or [])!=
                    author_variant_text(original,proposal,indices,variants,source.content_format,split)):
                raise ValueError('Результат не відповідає вибраним змінам')
            db.execute('INSERT INTO versions VALUES(?,?,?,?,?)',(ref.id,ref.story_id,ref.scene_id,ref.kind,ref.model_dump_json()))
            db.executemany('INSERT INTO dependency_edges VALUES(?,?)',[(id,ref.id) for id in set(ref.input_refs)])
            decision['result_version_id']=ref.id
            if previous==source.id:decision['outline_mode_before']=scene.outline_mode
            from .outline import outline_mode_after
            source_mode=scene.outline_mode if previous==source.id else _outline_mode_on_return(scene,source,decisions)
            scene.outline_mode=outline_mode_after(scene,ref,'rewrite')  # SCENE-OUTLINE: the writer's rewrite is model prose
            from .stylist_mode import stylist_mode_after
            scene.stylist_mode=stylist_mode_after(scene,ref)  # STYLIST-MODE-S03
            if variants and not indices:scene.outline_mode=source_mode  # the author's own sentences alone are not
            _move_draft(repo,db,scene,previous,ref,latest,'',[],latest.dismissed,text)  # LITERARY-EDITOR: dismissed notes stay
        elif effect=='return':
            if source.stale:raise RevisionConflict('Початкова чернетка застаріла; поверніть її з історії версій або запустіть переписування знову')
            decision['result_version_id']=None
            scene.outline_mode=_outline_mode_on_return(scene,source,decisions)
            recorded=_latest(db,scene.id,notes.id)
            _move_draft(repo,db,scene,previous,source,latest,recorded.general,recorded.comments,[*recorded.dismissed,*latest.dismissed],original)
        if effect!='same':_record_decision(repo,db,attempt,decision)
    return dict(scene=repo.get_scene(scene_id),version=ref,attempt=attempt,comment_set=repo.get_comment_set(scene_id))


def _move_draft(repo,db,scene,previous,ref,latest,general,comments,dismissed,text):
    from .literary_store import kept_dismissals
    scene.heads['draft']=ref.id;scene.head_revisions['draft']=scene.head_revisions.get('draft',0)+1;scene.revision+=1
    repo._save_scene(db,scene)
    invalidate_in_transaction(repo,db,[previous],exclude=[ref.id])
    repo._touch_story(db,scene.story_id)
    _insert_comment_set(db,CommentSet(story_id=scene.story_id,scene_id=scene.id,revision=latest.revision+1,source_version_id=ref.id,source_sha256=ref.sha256,
        content_format=ref.content_format,general=general,comments=comments,dismissed=kept_dismissals(dismissed,text,ref.content_format)))


def _record_decision(repo,db,attempt,decision):
    attempt.context.setdefault('rewrite_decisions',[]).append(decision)
    attempt.state='completed';attempt.error=None;attempt.result_version_id=decision['result_version_id']
    db.execute('UPDATE stage_attempts SET state=?,payload=? WHERE id=?',(attempt.state,attempt.model_dump_json(),attempt.id))
    if not attempt.run_id:return
    from ..run_models import Run,RunEvent
    run=repo._get(db,'runs',attempt.run_id,Run)
    if run.state in {'needs_review','alternative'}:  # only the first decision finds the run open
        run.state='completed';run.cursor=len(run.tasks);run.error=None
        db.execute('UPDATE runs SET state=?,payload=? WHERE id=?',(run.state,run.model_dump_json(),run.id))
        seq=db.execute('SELECT COALESCE(MAX(seq),0)+1 FROM run_events WHERE run_id=?',(run.id,)).fetchone()[0]
        event=RunEvent(run_id=run.id,seq=seq,type='state',data={'state':run.state})
        db.execute('INSERT INTO run_events VALUES(?,?,?,?)',(run.id,seq,event.type,event.model_dump_json()))
