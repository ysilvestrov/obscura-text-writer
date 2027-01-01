"""Bounded editor passes on immutable working copies, with one final review."""
from ..providers.cloud import CLOUD_PROVIDERS
from ..providers.requests import streams
from ..authoring.blueprints import get_role_settings
from ..domain import StageAttempt,new_id
from ..dependency_models import TargetCAS
from ..storage.snapshots import compare_snapshot
from .context import make_context,ContextBundle,ContextOverflow,StaleMaterial


def pipeline(run):
    return run.request.mode in {'scene','remaining'} and run.cursor<len(run.tasks) and bool(run.tasks[run.cursor].get('editor_loop'))


def progress(run):
    return run.editor_loops.get(str(run.cursor)) if pipeline(run) else run.editor_loop


def scene_id(run):
    return run.tasks[run.cursor]['scene_id'] if pipeline(run) else run.request.scene_id


def pass_index(run):
    return progress(run).get('pass_cursor',0) if pipeline(run) else run.cursor


def task_key(run):
    return str(run.cursor) if pipeline(run) else ''


def completed_pass(attempt,run):
    return attempt.state=='completed' and (attempt.context.get('fragments',{}).get('edit_loop_pass_index')==str(pass_index(run)) if pipeline(run) else attempt.context.get('run_cursor')==run.cursor)


def recoverable_failed_pass(repo,run):
    data=progress(run)
    if not data or data['current_version_id']==data['base_version_id']:return None
    for attempt in reversed(model_attempts(repo,run)):
        matching=(attempt.context.get('fragments',{}).get('edit_loop_pass_index')==str(pass_index(run)) if pipeline(run) else attempt.context.get('run_cursor')==run.cursor)
        if matching:
            return attempt if attempt.state=='failed' and attempt.context.get('edit_loop_failure_origin')=='model_response' else None
    return None


def source(repo,scene_id,prefer_draft=False,*,source_head=None,version_id=None,stored=False):
    # stored=True: a shared ContextView reproduces Repository.get_version/read_text (edit_loop readiness) through
    # the stored-version accessors. Without it a view keeps its own reads (recomputed stale), as scene statistics expect.
    if stored:
        get_version,read_text,scene=repo.get_stored_version,repo.read_stored_text,repo.effective_scene(scene_id)
    else:
        get_version,read_text,scene=repo.get_version,repo.read_text,repo.get_scene(scene_id)
    if bool(source_head) != bool(version_id) or source_head not in {None,'draft','prose'}:
        raise ValueError('Невідповідне явне джерело редактури')
    if source_head and scene.heads.get(source_head) != version_id:
        raise ValueError('Вибрана голова джерела редактури змінилася; відкрийте актуальний текст')
    id=version_id if source_head else scene.heads.get('draft') if prefer_draft else scene.heads.get('prose') or scene.heads.get('draft')
    if not id:raise ValueError('Спершу створіть прозу або чернетку')
    ref=get_version(id)
    allowed={'draft':{'draft'},'prose':{'manual','edited'}}
    if ref.story_id!=scene.story_id or ref.scene_id!=scene.id or source_head and ref.kind not in allowed[source_head]:
        raise ValueError('Джерело редактури не належить вибраному матеріалу сцени')
    from ..storage.outline import OUTLINE_NOT_PROSE,is_outline
    if is_outline(ref):raise ValueError(OUTLINE_NOT_PROSE)  # SCENE-OUTLINE-S04: the editor never takes an outline
    if ref.stale or not ref.complete or not read_text(id).strip():
        raise StaleMaterial('Вибрана проза або чернетка потребує оновлення',ref)
    return scene,ref


def role(repo,story_id):
    settings=get_role_settings(repo,story_id).get('editor')
    if not settings:raise ValueError('Роль не налаштовано: editor')
    return settings


def context(repo,scene_id,settings,version_id,run_id=None,*,loop_task='',loop_pass=0,memory_approval=None):
    """`memory_approval`: the author's consent to the old memory (EDITOR-CARRY), checked again for every pass."""
    from .context_labels import label
    from ..characters.context import validate_scene_participants
    from ..evidence import render_fragments
    scene=repo.get_scene(scene_id);view=repo.context_view(scene.story_id) if hasattr(repo,'context_view') else repo
    scene=view.get_scene(scene_id);story=view.get_story(scene.story_id)
    validate_scene_participants(view,story,scene)
    from .outline_edit import editor_settings_for
    settings=editor_settings_for(scene,settings)  # SCENE-OUTLINE-S06: the material below depends on edit_mode
    ref=view.get_version(version_id)
    if ref.story_id!=story.id or ref.scene_id!=scene.id or ref.stale or not ref.complete:
        raise ValueError('Робоча копія редактури недоступна або застаріла')
    text=view.read_text(ref.id)
    if settings.edit_mode=='prose':
        from .context import build_context
        ctx=build_context(view,scene_id,'edit',settings,editor_source_id=version_id,memory_approval=memory_approval)
    else:
        if memory_approval is not None:
            from ..memory.reuse import EditorApprovalChanged
            raise EditorApprovalChanged()  # this editor reads no memory, so there is nothing to consent to
        sections=[text] if settings.edit_mode=='diff' else [label('draft_fragments',story.language,id=ref.id)+'\n'+render_fragments(text)]
        ctx=make_context(view,story,scene,'edit',settings,sections,[ref.id],{'copyedit_draft_id':ref.id})
    fragments={'copyedit_draft_id':ref.id}
    if run_id:fragments.update(edit_loop_run_id=run_id,edit_loop_task_cursor=loop_task,edit_loop_pass_index=str(loop_pass))
    ctx.fragments.update(fragments)
    return ctx


def check_base(repo,run):
    data=progress(run)
    scene=repo.get_scene(scene_id(run))
    base=repo.get_version(data['base_version_id'])
    target=TargetCAS.model_validate(data['target_cas'])
    if (scene.revision!=data['scene_revision'] or scene.heads.get('prose')!=target.version_id
            or scene.head_revisions.get('prose',0)!=target.head_revision
            or compare_snapshot(repo.context_view(run.story_id),base.dependency_snapshot)):
        raise ValueError('Джерело або сцена змінилися під час редактури; збережені проходи не застосовано')


def _blank_result(request):
    return dict(ready=False,reason=None,roles={},calls=request.edit_pass_limit,edit_pass_limit=request.edit_pass_limit,evaluator=None,warnings=[])


def settled_by_progress(repo,request,run):
    """The readiness of a resumed loop when its saved progress alone settles it (a refused base, a proposal waiting for the
    author, a loop that needs no further call); None when the loop would call the model again."""
    result=_blank_result(request)
    if not (run and progress(run)):return None
    try:
        check_base(repo,run)
        if progress(run).get('proposal_attempt_id'):raise ValueError('Спершу прийміть підсумкові правки; нових викликів не потрібно')
        attempts=model_attempts(repo,run)
        completed=next((a for a in reversed(attempts) if completed_pass(a,run)),None)
        local_stop=completed and (completed.context.get('edit_loop_stop') or repo.get_version(completed.result_version_id).sha256 in progress(run)['seen_hashes'])
        if progress(run).get('stop_reason') or len(attempts)>=request.edit_pass_limit or local_stop or recoverable_failed_pass(repo,run):
            from .audit_cost import plan_bound
            result.update(ready=True,calls=0,cost=plan_bound(repo,[]))  # BUDGET-001: no call left, nothing to price
            return result
    except (ValueError,KeyError) as exc:
        result['reason']=str(exc) if isinstance(exc,ValueError) else 'Оберіть доступну сцену'
        return result
    return None


def readiness(repo,request,run=None,view=None,blocked_scene=None):
    """`blocked_scene`: the title of the scene a memory carry stopped at when this loop reads the memory behind it: the
    loop then needs the author's consent (EDITOR-CARRY)."""
    # A shared view serves the scene and version reads; role settings and billing stay on the repository.
    reader=view if view is not None else repo
    # edit_pass_limit: the number the author confirms and the UI sends with the run (EDIT-LOOP-REVIEW).
    settled=settled_by_progress(repo,request,run)
    if settled is not None:return settled
    result=_blank_result(request)
    separate=not (run and pipeline(run))  # the edit task of a scene/remaining run keeps its own refusals
    try:
        settings=role(repo,request.story_id)
        result['roles']={'editor':settings.provider.model_dump(include={'provider','model'})}
        from ..memory.reuse import editor_consent,offer_editor_consent
        approval,review=request.memory_approval,None
        if separate:
            from ..memory.carry import refuse_blocked_merge
            refuse_blocked_merge(view if view is not None else repo.context_view(request.story_id),request.scene_id)
        if blocked_scene is not None or approval is not None:
            approval,review=editor_consent(view if view is not None else repo.context_view(request.story_id),request.scene_id,approval,blocked_scene)
        if run and progress(run):
            version_id=progress(run)['current_version_id']
            result['calls']=max(0,request.edit_pass_limit-len(model_attempts(repo,run)))
        else:
            scene,ref=source(reader,scene_id(run) if run else request.scene_id,prefer_draft=bool(run and pipeline(run)),
                source_head=request.editor_source_head,version_id=request.editor_source_version_id,stored=view is not None);version_id=ref.id
            if scene.story_id!=request.story_id:raise ValueError('Сцена належить іншому твору')
            result['editor_source_version_id']=ref.id
            result['warnings'].append('Джерело: чернетка.' if ref.id==scene.heads.get('draft') else 'Джерело: поточна проза.')
        context(reader,scene_id(run) if run else request.scene_id,settings,version_id,memory_approval=approval)
        from .audit_cost import plan_bound,role_calls
        from .typical_cost import expected_passes
        from ..characters.extract_plan import NO_BUDGET_LIMIT
        result['cost']=plan_bound(repo,[role_calls(settings,result['calls'],stage='edit',expected=expected_passes(request.edit_pass_limit,result['calls']))])  # BUDGET-001: priced before the budget refusal
        if settings.provider.provider in CLOUD_PROVIDERS and repo.billing('summary',scope='story:'+request.story_id)['limit_nanos'] is None:
            raise ValueError(NO_BUDGET_LIMIT)
        result['ready']=True
        if review is not None:offer_editor_consent(result,review,blocked_scene)
    except (ValueError,KeyError) as exc:
        from ..memory.carry import CarryRefused,stale_draft_behind_stop
        if separate and isinstance(exc,StaleMaterial):
            exc=stale_draft_behind_stop(view if view is not None else repo.context_view(request.story_id),request.scene_id,exc)
        result['reason']=str(exc) if isinstance(exc,ValueError) else 'Оберіть доступну сцену'
        from ..memory.previous import MergeRequired
        if isinstance(exc,CarryRefused):result['reason_code']=exc.code
        if isinstance(exc,MergeRequired) and separate:
            result.update(reason_code='memory_merge_required',merge_key=exc.merge_key)
    return result


def save_pass_result(repo,attempt,ctx,original,text):
    """Called only after the selected editor protocol and its guards succeeded."""
    run=repo.get_run(ctx.fragments['edit_loop_run_id'])
    if (run.request.mode!='edit_loop' and not pipeline(run)) or run.story_id!=ctx.story_id or scene_id(run)!=ctx.scene_id or ctx.fragments.get('edit_loop_task_cursor','')!=task_key(run):
        raise ValueError('Невідповідний запуск багатопрохідної редактури')
    if original!=text:
        from .editor_output import shrink_check
        shrink_check(text,original,repo.read_text(progress(run)['base_version_id']))
    if original==text:
        attempt.context['edit_loop_stop']='no_changes'
        attempt.result_version_id=ctx.fragments['copyedit_draft_id']
    else:
        ref=repo.save_version(ctx.story_id,ctx.scene_id,'draft',text,ctx.input_refs,run.id,dependency_snapshot=ctx.dependency_snapshot,content_format=ctx.fragments.get('output_content_format','plain'))
        attempt.result_version_id=ref.id
    attempt.state='completed'
    return repo.save_attempt(attempt)


def model_attempts(repo,run):
    return [a for a in repo.list_attempts(run.story_id,run.id)
            if a.context.get('fragments',{}).get('edit_loop_run_id')==run.id and a.context.get('fragments',{}).get('edit_loop_task_cursor','')==task_key(run) and not a.context.get('edit_loop_summary')]


def initialize(worker,run):
    repo=worker.repo;approval=run.request.memory_approval
    if approval is not None:
        from ..memory.reuse import memory_for_editor
        memory_for_editor(repo.context_view(run.story_id),scene_id(run),approval)  # an outdated consent is named before its source
    scene,ref=source(repo,scene_id(run),prefer_draft=pipeline(run),
        source_head=run.request.editor_source_head,version_id=run.request.editor_source_version_id)
    settings=role(repo,run.story_id)
    ctx=context(repo,scene.id,settings,ref.id,memory_approval=approval)
    base=repo.save_version(run.story_id,scene.id,'draft',repo.read_text(ref.id),ctx.input_refs,run.id,dependency_snapshot=ctx.dependency_snapshot,content_format=ref.content_format)
    with worker.condition:
        current=worker.get_run(run.id)
        data=dict(source_version_id=ref.id,base_version_id=base.id,current_version_id=base.id,
            scene_revision=scene.revision,target_cas=ctx.target_cas.model_dump(),candidate_version_ids=[],
            seen_hashes=[base.sha256],stop_reason=None,proposal_attempt_id=None,attempt_count=0,pass_cursor=0)
        if pipeline(current):current.editor_loops[task_key(current)]=data
        else:current.editor_loop=data
        worker._save(current)


from ..run_models import EDITOR_STOP_NAMES as STOP_NAMES,EDITS_OFFERED,NOTHING_TO_ACCEPT


def stop_after_failure(worker,run,attempt):
    """Persist the local-only stop before summary creation, retaining the failed attempt."""
    data=progress(run)
    data.update(stop_reason='pass_failed',failed_attempt_id=attempt.id,failure_message=attempt.error,
        attempt_count=len(model_attempts(worker.repo,run)))
    worker._save(run)
    finish(worker,run,'pass_failed')


def review_line(repo,run,summary,reason):
    """EDIT-LOOP-STOP-S06: what waits for the author, counted as the review screen shows it (one checkbox a group), and the
    completed passes; an interrupted or failed attempt spends the limit but is not a pass done."""
    from ..rewrite_diff import RewriteDiff
    from ..sentence_groups import sentence_groups
    raw=summary.context['copyedit_proposal'];draft=repo.get_version(raw['draft_id'])
    groups=sentence_groups(repo.read_text(draft.id),RewriteDiff.model_validate(raw['proposal']),draft.content_format)
    passes=sum(a.state=='completed' for a in model_attempts(repo,run))
    line=f"{EDITS_OFFERED}{len(groups)}. Зроблено проходів: {passes} із {run.request.edit_pass_limit}."
    if reason=='pass_failed':
        # An empty reply's error ends with «acceptance is unavailable», which is untrue here: earlier passes offer edits.
        failure=(progress(run).get('failure_message') or 'Невдалий прохід Стиліста').removesuffix(NOTHING_TO_ACCEPT).rstrip('.')
        line+=f' Наступний прохід не вдався: {failure}.'
    return line


def finish(worker,run,reason):
    from ..rewrite_diff import build_rewrite_diff,rewrite_warnings
    repo=worker.repo;check_base(repo,run);data=progress(run)
    before=repo.read_text(data['base_version_id']);after=repo.read_text(data['current_version_id'])
    broken=list(dict.fromkeys(w for a in model_attempts(repo,run) for w in a.context.get('broken_text_warnings',[])))
    summary=None
    if before!=after:
        proposal=build_rewrite_diff(before,after)
        first=next(a for a in model_attempts(repo,run) if a.state=='completed')
        ctx=ContextBundle.model_validate({k:v for k,v in first.context.items() if k in ContextBundle.model_fields})
        # First pass is anchored to the immutable initial copy, not an intermediate draft.
        summary=next((a for a in repo.list_attempts(run.story_id,run.id) if a.context.get('edit_loop_summary',{}).get('task_cursor','')==task_key(run) and a.context.get('edit_loop_summary')),None)
        if summary is None:
            id=new_id()
            summary=StageAttempt(id=id,run_id=run.id,story_id=run.story_id,scene_id=scene_id(run),stage='edit',state='needs_review',
                context=ctx.model_dump(),partial_path=f'stories/{run.story_id}/runs/{id}/partial.txt')
            summary.context.update(copyedit_proposal={'protocol_version':2,'draft_id':data['base_version_id'],'proposal':proposal.model_dump()},
                edit_loop_summary={'run_id':run.id,'attempt_ids':[a.id for a in model_attempts(repo,run)],'stop_reason':reason,'task_cursor':task_key(run)},
                editor_warnings=rewrite_warnings(before,after,proposal.edits)+broken,run_cursor=run.cursor)
            if reason=='pass_failed':
                summary.context['edit_loop_summary'].update(failed_attempt_id=data['failed_attempt_id'],
                    failure_message=data.get('failure_message'),
                    successful_attempt_ids=[a.id for a in model_attempts(repo,run) if a.state=='completed'])
            with repo.files.open_partial(summary.partial_path) as out:out.write(after.encode('utf-8'))
            repo.save_attempt(summary)
    if before==after and reason=='no_changes':
        with worker.condition:
            current=worker.get_run(run.id)
            if current.state not in {'cancelled','cancellation_requested'} and not worker.cancel_event.is_set():
                proof=next((a for a in reversed(model_attempts(repo,current)) if a.state=='completed' and a.context.get('edit_loop_stop')=='no_changes'),None)
                if not proof:raise ValueError('Немає успішної перевірки без змін')
                from ..storage.editor_loop_store import publish_unchanged_prose
                publish_unchanged_prose(repo,current.id,task_key(current),proof.id)
    with worker.condition:
        current=worker.get_run(run.id)
        data=progress(current)
        pause=current.state in {'pause_requested','paused'} or 'edit' in current.request.pause_after
        data.update(stop_reason=reason,proposal_attempt_id=summary.id if summary else None,attempt_count=len(model_attempts(repo,current)))
        advance=False
        # Respect cancellation arriving while a local summary was being built.
        if current.state in {'cancelled','cancellation_requested'} or worker.cancel_event.is_set():
            current.state='cancelled'
        else:
            current.state='needs_review' if summary else 'completed'
        current.error=None
        if pipeline(current) and not summary and current.state!='cancelled':
            scene=repo.get_scene(scene_id(current));selected=scene.heads.get('prose')
            usable=selected and repo.get_version(selected).complete and not repo.get_version(selected).stale and repo.read_text(selected)==before
            current.state='running' if usable else 'failed'
            if usable and pause:current.state='paused'
            advance=bool(usable)
            if not usable:current.error='Стиліст не запропонував змін. Немає актуальної прийнятої прози з цим текстом; пам’ять не запускалася.'
        stop=STOP_NAMES[reason]+f". Спроб: {data['attempt_count']} із {current.request.edit_pass_limit}. Сумарних змін немає; прийняття недоступне."
        if data.get('no_change_prose_version_id') and current.state!='cancelled':
            stop=STOP_NAMES['no_changes']+f". Спроб: {data['attempt_count']} із {current.request.edit_pass_limit}. Прозу збережено автоматично без змін."
        if summary:stop=review_line(repo,current,summary,reason)
        if broken and not summary:
            stop+=' '+' '.join(broken)
        # The stop line of this loop replaces the previous loop's (one scene of «remaining» at a time); warnings of other
        # stages and passes, such as a retiring model, stay.
        from .run_warnings import loop_status
        current.warning=loop_status(current.warning,stop)
        if advance:current.cursor+=1
        worker._save(current)
        worker.event(run.id,'state',{'state':current.state,'warning':current.warning,'error':current.error})


def execute(worker,id):
    from pydantic import ValidationError
    try:
        _execute(worker,id)
    except Exception as exc:
        with worker.condition:
            run=worker.get_run(id)
            if progress(run):progress(run)['attempt_count']=len(model_attempts(worker.repo,run))
            run.state='cancelled' if worker.cancel_event.is_set() else 'failed'
            run.error=str(exc) if isinstance(exc,(ValueError,ContextOverflow)) and not isinstance(exc,ValidationError) else 'Не вдалося завершити цикл редактури; збережені проходи доступні в історії. Автоматичного повтору немає.'
            worker._save(run);worker.event(id,'state',{'state':run.state,'error':run.error})


def _check_chain(repo,run,begun):
    """DRAFT-CHAIN: the author agreed to one editor and to replacing one prose; the run may have waited since."""
    if run.request.draft_chain is None:return
    from .draft_chain import step_refusal
    refusal=step_refusal(repo,run,begun)
    if refusal is not None:raise ValueError(refusal)


def _execute(worker,id):
    from .stages import execute_stage
    repo=worker.repo
    run=worker.get_run(id)
    from ..writing_mode import AUTHOR_WRITES, AuthorWritesBlocked, is_author
    # WRITING-MODE-S06 (R-49): before initialize() copies the source into a run-attributed draft.
    if is_author(repo,run.story_id):raise AuthorWritesBlocked(AUTHOR_WRITES)
    _check_chain(repo,run,begun=False)
    if not progress(run):initialize(worker,run)
    while True:
        with worker.condition:
            run=worker.get_run(id)
            if worker.cancel_event.is_set() or run.state in {'cancelled','cancellation_requested'}:
                run.state='cancelled';worker._save(run);worker.event(id,'state',{'state':run.state});return
            if run.state in {'pause_requested','paused'}:
                run.state='paused';worker._save(run);worker.event(id,'state',{'state':run.state});return
            if progress(run).get('proposal_attempt_id'):return
            run.state='running';worker._save(run)
        check_base(repo,run)
        if progress(run).get('stop_reason'):
            finish(worker,run,progress(run)['stop_reason']);return
        attempts=model_attempts(repo,run)
        completed=next((a for a in reversed(attempts) if completed_pass(a,run)),None)
        failed=recoverable_failed_pass(repo,run)
        if completed is None and failed:
            with worker.condition:stop_after_failure(worker,worker.get_run(id),failed)
            return
        if completed is None and len(attempts)>=run.request.edit_pass_limit:
            finish(worker,run,'limit');return
        if completed is None:
            _check_chain(repo,run,begun=True)
            settings=role(repo,run.story_id)
            ctx=context(repo,scene_id(run),settings,progress(run)['current_version_id'],run.id,loop_task=task_key(run),loop_pass=pass_index(run),
                memory_approval=run.request.memory_approval)
            worker.event(id,'stage_started',dict(stage='edit',scene_id=scene_id(run),model=settings.provider.model,
                provider=settings.provider.provider,estimated_tokens=ctx.estimated_tokens,edit_loop_pass=len(attempts)+1,edit_loop_limit=run.request.edit_pass_limit,
                streaming=streams('edit',settings,ctx)))
            completed=execute_stage(repo,scene_id(run),'edit',ctx,worker.gateway_factory(settings.provider),worker.cancel_event,
                lambda text:worker.event(id,'delta',{'stage':'edit','scene_id':scene_id(run),'text':text}),id,run.cursor)
        with worker.condition:
            current=worker.get_run(id)
            progress(current)['attempt_count']=len(model_attempts(repo,current))
            # MODEL-RETIREMENT-S02: each pass carries its model's retirement notice; every branch below saves the run.
            from ..run_models import merge_warnings
            from .run_warnings import retirement_warnings
            if retirement_warnings(completed):current.warning=merge_warnings(current.warning,retirement_warnings(completed))
            worker.event(id,'stage_finished',dict(attempt_id=completed.id,state=completed.state,usage=completed.usage,finish_reason=completed.finish_reason))
            if completed.state!='completed':
                if worker.cancel_event.is_set() or current.state in {'cancelled','cancellation_requested'}:
                    current.state='cancelled';worker._save(current)
                    worker.event(id,'state',{'state':current.state});return
                if completed.state=='failed' and completed.context.get('edit_loop_failure_origin')=='model_response' and progress(current)['current_version_id']!=progress(current)['base_version_id']:
                    stop_after_failure(worker,current,completed);return
                current.state=completed.state;current.error=completed.error;worker._save(current)
                worker.event(id,'state',{'state':current.state,'error':current.error});return
            result=repo.get_version(completed.result_version_id)
            stop=completed.context.get('edit_loop_stop')
            if not stop:
                progress(current)['candidate_version_ids'].append(result.id)
                if result.sha256 in progress(current)['seen_hashes']:stop='cycle'
                else:
                    progress(current)['current_version_id']=result.id
                    progress(current)['seen_hashes'].append(result.sha256)
            if pipeline(current):progress(current)['pass_cursor']+=1
            else:current.cursor+=1
            if stop:progress(current)['stop_reason']=stop
            worker._save(current)
        if stop:finish(worker,current,stop);return
        if len(model_attempts(repo,current))>=current.request.edit_pass_limit:finish(worker,current,'limit');return
        if 'edit' in current.request.pause_after:
            with worker.condition:
                current=worker.get_run(id);current.state='pause_requested';worker._save(current)
