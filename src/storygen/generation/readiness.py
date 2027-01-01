"""Read-only run preflight shared by the queue and workspace controls."""

from ..providers.cloud import CLOUD_PROVIDERS
import re

from ..authoring.blueprints import get_role_settings
from .audit_cost import PlannedCall, evaluator_calls, plan_bound, role_calls
from .typical_cost import expected_passes
from ..memory.journal import load_memory
from .context import StaleMaterial, build_context, make_context
from .pipeline import STAGES, STAGE_ROLES
from .prompts import validate_role_prompt
from .role_routing import WRITER_STAGES, settings_for, uses_low_rating_variant
from ..providers.policy import STAGE_POLICY_ROLE, check_consent, check_refusal, request_rating


_SLOT_EVENT=re.compile(r'"slot"\s*:\s*"')
ROLE_NOT_CONFIGURED='Роль не налаштовано'
EDITOR_MEMORY_CHANGED='Пам’ять попередніх сцен змінилася; запустіть редактора заново'


def missing_role(reason):
    """WRITING-MODE-S11: the role a refusal names when its model is not configured, `''` for a bare refusal, else None."""
    if not isinstance(reason,str) or not reason.startswith(ROLE_NOT_CONFIGURED):return None
    rest=reason[len(ROLE_NOT_CONFIGURED):]
    if rest and not rest.startswith(': '):return None
    return rest[2:].strip()


def planned_call(settings,stage,story,scene,count=1,expected=None) -> PlannedCall:
    """BUDGET-001: `count` calls of one planned task (`expected` of them in a usual run, all by default), as the worker makes them: the
    settings of the model the task is sent to.
    `settings` is the story's role settings by role name; `story` and `scene` pick the writer's model for scenes rated 0–1
    (None for the scene of `prepare`). `brief`, `draft`, `memory`, `prepare` run their stage role (`STAGE_ROLES`); `edit`
    the editor's settings of the scene (errors-only changes prompt and mode, not the priced limits); `place_setting` and
    `place_compare` the memory role with their own output limits. Raises KeyError for a role that is not configured: the caller checks roles first."""
    if stage=='place_setting':
        from .setting_context import PLACE_SETTING_OUTPUT_TOKENS
        return role_calls(settings['memory'],count,output_tokens=PLACE_SETTING_OUTPUT_TOKENS,stage=stage,expected=expected)
    if stage=='place_compare':
        from .compare_context import PLACE_COMPARE_OUTPUT_TOKENS
        return role_calls(settings['memory'],count,output_tokens=PLACE_COMPARE_OUTPUT_TOKENS,stage=stage,expected=expected)
    role=STAGE_ROLES[stage]
    if stage=='edit':
        from .outline_edit import editor_settings_for
        return role_calls(editor_settings_for(scene,settings[role]),count,stage=stage,expected=expected)
    return role_calls(settings_for(settings[role],role,story,scene),count,stage=stage,expected=expected)


def _check_model_policy(repo,role,provider,rating):
    """MODEL-003/MODEL-004 offline: the same refusal and consent check `execute_stage` makes, before the run starts."""
    check_refusal(repo,role,provider,rating)
    if provider.provider!='venice':  # Venice consent depends on its live catalog; the gateway checks it.
        check_consent(repo,role,provider,rating,None)


def unconfirmed_core_scenes(view, scenes) -> int:
    """Active scenes whose memory head has a core (a slot event) the author has not confirmed (MEMORY-CONFIRM).

    Counted once per captured view; a head is parsed only when its raw text can contain a set slot."""
    cached=getattr(view,'_unconfirmed_core_scenes',None)
    if cached is not None:return cached
    count=0
    for scene in scenes:
        memory_id=scene.heads.get('memory')
        if not memory_id:continue
        try:
            if view.peek_version(memory_id).memory_confirmation is not None:continue
            raw=view.read_text(memory_id)
            if not _SLOT_EVENT.search(raw):continue
            journal=load_memory(raw)
        except (ValueError,KeyError,OSError):continue
        if any(event.slot for event in journal.events):count+=1
    view._unconfirmed_core_scenes=count
    return count


# Stage auto-retry spec §3: the main loop retries these stages once per target (`scene_id or 'prepare'`).
RETRIED_STAGES=frozenset({'prepare','brief','draft','edit','memory'})
RETRIED_MODES=frozenset({'stage','scene','remaining','rebuild_memory','prepare'})  # the modes whose tasks are those stages


def _editor_waits(view, request, settings) -> bool:
    """Editor-during-carry design §2: whether this editor run (`stage=edit` or `edit_loop`) waits for a memory carry, that is
    reads the memory: only the effective mode `prose` does (errors-only and outline scenes go through `diff`). Every other
    run waits; so does one whose editor role or scene is missing, for the checks that name that."""
    if not (request.mode=='edit_loop' or (request.mode=='stage' and request.stage=='edit')):return True
    scene=view.scenes.get(request.scene_id) if request.scene_id else None
    if scene is None or 'editor' not in settings:return True
    from .outline_edit import editor_settings_for
    return editor_settings_for(scene,settings['editor']).edit_mode=='prose'


def _carry_refusal(repo, story_id, scene_id, view=None):
    """The refusal of a scene that waits for the memory carry (`reason_code` `carry_pending` or `carry_blocked`), else None."""
    from ..memory.carry import carry_blocks, carry_refused
    view=view if view is not None else repo.context_view(story_id)
    return _refused(carry_refused(view,scene_id)) if carry_blocks(view,scene_id) else None


def _refused(refused):
    return dict(ready=False,reason=str(refused),reason_code=refused.code,roles={},calls=0,evaluator=None)


def _edit_loop_preview(repo, request, run=None, view=None):
    """EDITOR-CARRY §2: a separate edit loop that reads the memory waits for a moving carry; behind a stopped one it needs
    the author's consent, which its own readiness checks or offers."""
    from ..memory.carry import CarryRefused, editor_stop
    from .editor_loop import readiness
    blocked_scene=None
    if request.scene_id:
        carry_view=view if view is not None else repo.context_view(request.story_id)
        if _editor_waits(carry_view,request,get_role_settings(repo,request.story_id)):
            try:blocked_scene=editor_stop(carry_view,request.scene_id)
            except CarryRefused as refused:return _refused(refused)
    return readiness(repo,request,run,view=view,blocked_scene=blocked_scene)


def preview(repo, request, view=None, spent=(), editor_waits=None):
    """The run preflight; `auto_retries` — the automatic retries its `calls` bound includes (0 outside the main loop).
    `spent` — the targets whose retry is gone (`Run.auto_retried`), for the first task of a resume. `editor_waits` — True
    for a resume of a `scene`/`remaining` run whose edit task is previewed as a stage: it keeps the carry wait whatever
    the editor mode (the rule follows the original request mode)."""
    result=_preview(repo,request,view,spent,editor_waits)
    result.setdefault('auto_retries',0)
    return result


def _preview(repo, request, view=None, spent=(), editor_waits=None):
    if getattr(request,'edit_pass_limit',None) is None:
        from .edit_pass import resolve_edit_pass_limit
        request=resolve_edit_pass_limit(repo,request)
    if request.mode=='impact':
        from ..run_models import IMPACT_REMOVED
        return dict(ready=False,reason=IMPACT_REMOVED,roles={},calls=0,evaluator=None)
    if request.mode=='memory_carry':
        return dict(ready=True,reason=None,roles={},calls=0,evaluator=None,warnings=[])
    if request.mode=='character_extract':  # R-51: a book-wide model reading, no scene
        from ..characters.extract_plan import readiness
        return readiness(repo,request,view=view)
    if request.mode=='memory_entities':  # MEMORY-ENTITIES-S08: a book-wide model marking, no scene
        from .entities_plan import readiness
        return readiness(repo,request,view=view)
    if request.mode=='memory_facts':  # MEMORY-FACTS-S05: the stable-facts pass over one scene or the book
        from .facts_plan import readiness
        return readiness(repo,request,view=view)
    if request.mode=='fact_check':  # FACT-CHECK-S05: the fact check of one scene or the book
        from .fact_check_plan import readiness
        return readiness(repo,request,view=view)
    if request.mode=='literary':  # LITERARY-EDITOR: a review of a scene or the book
        from .literary_plan import readiness
        return readiness(repo,request,view=view)
    if request.mode=='place_setting':  # LOCATION-ENTRIES §4.1: the stage of every scene waiting for its setting
        from .setting_plan import readiness
        return readiness(repo,request,view=view)
    if request.mode=='place_compare':  # LOCATION-ENTRIES-S16: the comparison of every scene waiting for it
        from .setting_plan import compare_readiness
        return compare_readiness(repo,request,view=view)
    if request.mode=='audit':  # VALID-LINKS: carry-pending links count (no call), never refuse the run
        from .audit_run import readiness
        return readiness(repo,request,view=view)
    if request.mode=='rewrite':
        refused=_carry_refusal(repo,request.story_id,request.scene_id,view) if request.scene_id else None
        if refused is not None:return refused
        from .assisted_writing import readiness
        return readiness(repo,request)
    if request.mode=='publication_suggest':
        from .publication_metadata import readiness
        return readiness(repo,request)
    if request.mode=='timeline_summary':
        from .timeline_summary import readiness
        return readiness(repo,request)
    if request.mode=='edit_loop':return _edit_loop_preview(repo,request,view=view)
    if request.mode=='classify':
        from .edit_classification import readiness
        return readiness(repo,request)
    story=repo.get_story(request.story_id)
    # One captured view serves the whole check; preview never reads needs_review.
    # A caller-supplied view (all operations of one request) replaces the per-operation capture.
    if view is None and request.mode!='prepare':view=repo.context_view(story.id)
    scenes=view.list_scenes(story.id) if view is not None else repo.list_scenes(story.id)
    scene=next((s for s in scenes if s.id==request.scene_id),None)
    stages=[request.stage] if request.mode=='stage' else ['prepare'] if request.mode=='prepare' else ['memory'] if request.mode=='rebuild_memory' else list(STAGES)
    settings=get_role_settings(repo,story.id)
    roles={name:settings[name].provider.model_dump(include={'provider','model'}) for stage in stages if (name:=STAGE_ROLES[stage]) in settings}
    result={'ready':False,'reason':None,'roles':roles,'calls':len(stages),'evaluator':None,'warnings':[]}
    # Information only: auto mode never waits for confirmation, so the count changes neither ready nor reason.
    if request.mode in {'scene','remaining'}:result['unconfirmed_core_scenes']=unconfirmed_core_scenes(view,scenes)
    if request.mode=='rebuild_memory':
        # R-48 design §5: the build preview — cost, unfit scenes, the plan fingerprint (only when ready), the series hint.
        from . import memory_build
        result.update(cost=None,unfit_scenes=[],plan_fingerprint=None,cast=None,
                      series_refresh=memory_build.series_refresh(repo,story))
        # Design §5.1: the scene casts from the names in the prose, applied right before the run; information only.
        from ..storage.scene_cast import cast_preview
        try:
            result['cast'],proposal=cast_preview(view)
        except (ValueError,KeyError,OSError):  # unreadable cards: no cast preview, the checks below name the problem
            proposal=None
    try:
        if request.mode!='prepare' and scene is None:
            raise ValueError('Оберіть сцену')
        if request.mode=='rebuild_memory':
            from .memory_build import scene_range
            until=getattr(request,'memory_until_scene_id',None)
            if until and until not in {s.id for s in scenes} and any(s.id==until for s in repo.list_scenes(story.id,include_trashed=True)):
                from ..run_models import RANGE_TRASHED
                raise ValueError(RANGE_TRASHED)  # wizard polish #12: the list here has no trashed scenes
            targets=scene_range(scenes,scene,until)
        else:
            targets=[s for s in scenes if s.position>=scene.position] if request.mode=='remaining' else [scene]
        outline_notes=[]
        skipped=set()  # SCENE-OUTLINE-S07: scenes whose brief and draft the run skips
        def scene_stages(target):return [stage for stage in stages if target is None or target.id not in skipped or stage not in {'brief','draft'}]
        if request.mode in {'scene','remaining'}:
            # SCENE-OUTLINE-S07: the stops and skips the worker will make (outline_batch), shown before the run.
            from .outline_batch import STOP_MESSAGES,batch_plan
            for index,(target,decision) in enumerate(batch_plan(view if view is not None else repo,targets)):
                if decision in STOP_MESSAGES:
                    if index==0:raise ValueError(STOP_MESSAGES[decision])
                    outline_notes.append(f'Запуск зупиниться перед сценою {target.position+1}: {STOP_MESSAGES[decision]}')
                    targets=targets[:index]  # the run never reaches the scenes behind the stop: not checked, not counted
                    break
                if decision=='skip':
                    skipped.add(target.id)
                    outline_notes.append(f'Сцена {target.position+1}: текст автора — завдання й чернетку пропущено')
        # EDITOR-CARRY §4: only a separate prose edit may go over the old memory; the edit task of a scene/remaining run
        # comes here as a stage too, with `editor_waits` forced by the caller.
        separate_edit=editor_waits is None and request.mode=='stage' and request.stage=='edit'
        blocked_scene=None
        if editor_waits is None:editor_waits=view is None or _editor_waits(view,request,settings)
        if separate_edit:
            from ..memory.carry import editor_stop
            if editor_waits:blocked_scene=editor_stop(view,scene.id)
        elif view is not None and editor_waits:
            # MEMORY-CARRY: model stages wait while the memory of the scene, or the one it extends, is still to be carried.
            from ..memory.carry import carry_blocks, carry_refused, carry_waits_outside
            if request.mode=='rebuild_memory':  # design 2026-12-20 carry-rebuild: a wait on an earlier target is no wait
                waiting=carry_waits_outside(view,[target.id for target in targets if target is not None])
            else:
                waiting=next((target.id for target in targets if target is not None and carry_blocks(view,target.id)),None)
            if waiting is not None:raise carry_refused(view,waiting)
        # SCENE-OUTLINE-S07: a skipped scene sends neither its brief nor its draft
        result['calls']=sum(len(scene_stages(target)) for target in targets)
        # LOCATION-ENTRIES (design §4.1): a `place_setting` call (role «Пам'ять») after the memory of every target scene with
        # places, an upper bound: an unchanged scene is skipped when the task runs. Its rating and model checks are those of
        # the memory stage of the same scene (same role; `place_setting` is not a scene stage of the rating guard).
        from .memory_build import setting_scene_ids
        setting_calls=len(setting_scene_ids([t for t in targets if t is not None],story)) if 'memory' in stages else 0
        result['calls']+=2*setting_calls  # LOCATION-ENTRIES-S16: each is followed by one `place_compare` at most
        if skipped:  # roles that no scene of the run calls are neither checked nor listed
            stages=[stage for stage in stages if any(stage in scene_stages(target) for target in targets)]
            result['roles']={name:role for name,role in result['roles'].items() if name in {STAGE_ROLES[stage] for stage in stages}}
        # Stage auto-retry spec §3: up to one retry for each target with a main-loop stage (the edit loop has none of its
        # own, but the brief, draft and memory of its scene do); prepare is one target.
        edit_loop=request.mode in {'scene','remaining'} and request.edit_workflow=='loop'  # as `enqueue` marks `editor_loop`
        def retried_stages(target):
            if request.mode not in RETRIED_MODES or (target.id if target is not None else 'prepare') in spent:return []
            return [stage for stage in scene_stages(target) if not (edit_loop and stage=='edit')]
        result['auto_retries']=sum(1 for target in targets if retried_stages(target))
        result['calls']+=result['auto_retries']
        if edit_loop:
            result.update(edit_loop_scenes=len(targets),edit_pass_limit=request.edit_pass_limit)
            result['calls']+=(request.edit_pass_limit-1)*len(targets)
        for stage in stages:
            name=STAGE_ROLES[stage]
            if name not in settings or not settings[name].provider.model.strip():
                raise ValueError('Роль не налаштовано: '+name)
            role=settings[name]
            if name=='writer' and role.low_rating_variant is not None and stage in WRITER_STAGES and not role.low_rating_variant.provider.model.strip():
                raise ValueError('Не задано модель Белетриста для сцен 0–1')
            outline=stage=='draft' and getattr(request,'draft_variant',None)=='outline'
            if not outline:validate_role_prompt(repo,story.id,stage,role)  # SCENE-OUTLINE: the outline uses only the built-in prompt
            prompt_id=role.prepare_prompt_version_id if stage=='prepare' else role.prompt_version_id
            if prompt_id and not outline:
                prompt=repo.get_version(prompt_id)
                if prompt.story_id!=story.id or prompt.kind!='prompt' or prompt.stale or not prompt.complete:
                    raise ValueError('Промпт ролі потребує оновлення: '+name)
        if request.mode in {'scene','remaining'}:
            from ..evaluation.story_adapter import runtime_evaluation_settings
            try:
                evaluation=runtime_evaluation_settings(repo,story.id)
            except ValueError:
                evaluation=None
            if evaluation and evaluation.policy!='off':
                from ..evaluation.story_adapter import evaluated_scenes
                evaluated=[t for t in targets if evaluated_scenes(repo,story,scenes,t.id)]
            if evaluation and evaluation.policy!='off' and evaluated:
                from ..evaluation.blocks import get_block, blocked_message
                block = get_block(repo, story.id, evaluation.config)
                if block and evaluation.policy == 'pause_on_failure':
                    raise ValueError(blocked_message(block))
                if block:
                    result['warning'] = blocked_message(block)
                else:
                    result['evaluator']=evaluation.config.model_dump(include={'provider','model'})
                    result['calls']+=len(evaluated)
        if request.mode!='rebuild_memory':
            # BUDGET-001: the bound of the calls counted above, priced before the checks below, so a refused run shows it too.
            priced_story=view.get_story(story.id) if view is not None else story
            def stage_call(target,stage):
                return planned_call(settings,stage,priced_story,view.get_scene(target.id) if target is not None and view is not None else None)
            planned=[stage_call(target,stage) for target in targets for stage in scene_stages(target)]
            retries=[[stage_call(target,stage) for stage in retried_stages(target)] for target in targets]  # one more call a target, at its dearest
            if setting_calls:planned.extend(planned_call(settings,stage,priced_story,None,setting_calls) for stage in ('place_setting','place_compare'))
            if request.mode in {'scene','remaining'}:
                if edit_loop:  # the further passes of the editor loop
                    planned.extend(planned_call(settings,'edit',priced_story,view.get_scene(target.id),request.edit_pass_limit-1,
                        expected_passes(request.edit_pass_limit,request.edit_pass_limit)-1) for target in targets)
                if result['evaluator']:planned.append(evaluator_calls(evaluation.config,len(evaluated)))
            result['cost']=plan_bound(repo,planned,retries)
        if request.mode=='prepare':
            if view is None:view=repo.context_view(story.id)
            story=view.get_story(story.id)
            from .prepare_sources import prepare_sources
            sources=prepare_sources(view,story)
            if not sources or not any(repo.read_text(s.id).strip() for s in sources):
                raise ValueError('Спершу імпортуйте авторський план або описи персонажів')
            if any(s.stale or not s.complete for s in sources):
                raise ValueError('Авторські джерела потребують оновлення')
            make_context(view,story,None,'prepare',settings['planner'],[view.read_text(s.id) for s in sources],[s.id for s in sources])
            _check_model_policy(repo,'planner',settings['planner'].provider,request_rating(view,story,[]))
        else:
            if stages[0]=='brief':
                for target in targets:
                    if target.id in skipped:continue  # the brief of author text is skipped, so no plan is needed
                    plan_id=target.heads.get('plan')
                    plan=view.read_text(plan_id) if plan_id else target.beats
                    if not plan.strip():
                        raise ValueError(f'Спершу додайте план сцени {target.position+1}')
            if request.mode=='rebuild_memory':
                for target in targets:
                    if not memory_build.finished_prose(view,target):
                        raise ValueError(f'Спершу виберіть завершену прозу сцени {target.position+1}')
                # Priced before the refusals below, so a run refused for its budget still shows what it may cost.
                result['cost']=memory_build.memory_cost(repo,settings['memory'],[len(view.read_text(t.heads['prose'])) for t in targets],
                                                        setting_calls,setting_calls)
                result['unfit_scenes']=memory_build.unfit_scenes(repo,view,settings['memory'],[t.id for t in targets])
            # Every target scene passes the rating guard before the run starts, not only the first.
            from ..rating.guard import enforce_rating
            rated_story=view.get_story(story.id)
            writer=settings.get('writer')
            if writer is not None and any(any(stage in WRITER_STAGES for stage in scene_stages(t)) and uses_low_rating_variant(writer,rated_story,view.get_scene(t.id)) for t in targets):
                result['roles']['writer_low_rating']=writer.low_rating_variant.provider.model_dump(include={'provider','model'})
            for target in targets:
                for stage in scene_stages(target):
                    enforce_rating(view,rated_story,target,stage)
                    policy_role=STAGE_POLICY_ROLE[stage]
                    _check_model_policy(repo,policy_role,settings_for(settings[policy_role],policy_role,rated_story,view.get_scene(target.id)).provider,request_rating(view,rated_story,[target.id]))
            # Later tasks may consume outputs that this run has not generated yet.
            from ..memory.reuse import APPROVAL_NEEDED, MemoryApprovalRequired, editor_consent, offer_editor_consent
            editor_review=None
            memory_approval=request.memory_approval
            if separate_edit:
                from ..memory.carry import refuse_blocked_merge
                refuse_blocked_merge(view,scene.id)
                memory_approval,editor_review=editor_consent(view,scene.id,memory_approval,blocked_scene)
            first=scene_stages(scene)[0]  # the first context the run builds: the edit when the brief and draft are skipped
            try:
                context=build_context(repo,scene.id,first,settings[STAGE_ROLES[first]],fix_request=request if getattr(request,'fix_verdict_id',None) and first=='brief' else None,memory_approval=memory_approval,view=view,draft_variant=getattr(request,'draft_variant',None) if first=='draft' else None)
            except MemoryApprovalRequired as approval:
                if request.mode!='stage' or request.stage!='memory':raise
                # Probe all remaining limits before offering consent; never enqueue this probe.
                context=build_context(repo,scene.id,'memory',settings['memory'],memory_approval=approval.review['fingerprint'],view=view)
                result['memory_review']=approval.review
            except StaleMaterial as stale:
                if not separate_edit:raise
                from ..memory.carry import stale_draft_behind_stop
                raise stale_draft_behind_stop(view,scene.id,stale,scene.heads.get('draft'))
            result['warnings']=context.context_warnings.copy()
            if stages[0]=='memory':
                # R-49 (MANUSCRIPT-IMPORT-S16): what the memory model receives, from the sections of the first request.
                from .memory_build import memory_sends
                result['sends']=memory_sends(view,settings['memory'].provider,targets,context)
            from .outline_edit import editor_settings_for
            def reads_cards(target):
                # SCENE-OUTLINE: a skipped brief and draft read no cards, nor does the errors-only edit of an outline-mode scene.
                if any(stage in {'brief','draft'} for stage in scene_stages(target)):return True
                return 'edit' in stages and editor_settings_for(view.get_scene(target.id),settings['editor']).edit_mode=='prose'
            literary=[target for target in targets if reads_cards(target)]
            if literary:
                from ..characters.context import character_material
                for target in literary:
                    _,warnings,_=character_material(view,view.get_story(story.id),view.get_scene(target.id))
                    result['warnings'].extend(warnings)
                result['warnings']=list(dict.fromkeys(result['warnings']))
        providers=[item.get('provider') for item in result.get('roles',{}).values()]
        if result.get('evaluator'):providers.append(result['evaluator'].get('provider'))
        if any(provider in CLOUD_PROVIDERS for provider in providers):
            if repo.billing('summary',scope='story:'+story.id)['limit_nanos'] is None:
                from ..characters.extract_plan import NO_BUDGET_LIMIT
                raise ValueError(NO_BUDGET_LIMIT)
        result['warnings']=list(dict.fromkeys([*result.get('warnings',[]),*outline_notes]))
        result['ready']=True
        if result.get('memory_review'):
            result.update(ready=False,can_confirm=True,reason=APPROVAL_NEEDED)
        if separate_edit and editor_review is not None:offer_editor_consent(result,editor_review,blocked_scene)
        if request.mode=='rebuild_memory' and result['ready']:
            cast=None if proposal is None else {'cards':view.get_story(story.id).characters_version_id,
                                                'scenes':sorted([s.id,proposal.get(s.id,s.character_ids)] for s in scenes if not s.trashed_at)}
            result['plan_fingerprint']=memory_build.plan_fingerprint(scene.id,targets,settings['memory'],cast,result.get('cost'),repo,story=story)
    except (ValueError,KeyError) as exc:
        result['reason']=str(exc) if isinstance(exc,ValueError) else 'Матеріал не знайдено; оновіть сторінку'
        from ..memory.carry import CarryRefused
        from ..memory.previous import MergeRequired
        if isinstance(exc,MergeRequired):
            result.update(reason_code='memory_merge_required',merge_key=exc.merge_key)
        if isinstance(exc,CarryRefused):
            result['reason_code']=exc.code
    return result


def pending_preview(repo,run):
    """The preflight of a repeat or resume: the tasks left from the cursor; `auto_retries` as in `preview`."""
    result=_pending_preview(repo,run)
    result.setdefault('auto_retries',0)
    return result


def _without_editor_consent(result):
    """EDITOR-CARRY §2: a resumed edit never asks for the consent; a missing or outdated one is a plain refusal."""
    from ..memory.reuse import APPROVAL_CHANGED
    if not result.get('can_confirm') and result['reason']!=APPROVAL_CHANGED:return result
    kept={key:value for key,value in result.items() if key not in {'can_confirm','memory_review','carry_blocked_scene'}}
    return {**kept,'ready':False,'reason':EDITOR_MEMORY_CHANGED}


def _pending_preview(repo,run):
    if run.request.mode=='impact':
        from ..run_models import IMPACT_REMOVED
        return dict(ready=False,reason=IMPACT_REMOVED,roles={},calls=0,evaluator=None)
    if run.request.mode=='memory_carry':
        return dict(ready=True,reason=None,roles={},calls=0,evaluator=None)
    if run.request.mode=='character_extract':
        from ..characters.extract_plan import readiness
        result=readiness(repo,run.request)
        checkpoint=run.checkpoint or {}
        if checkpoint.get('phase')=='reading':  # a resume calls at most what is left of the bound priced at start
            from .audit_cost import usd
            from ..billing.models import money
            left=max(checkpoint['calls_bound']-checkpoint['state']['calls'],0)
            per_call=checkpoint.get('per_call_usd')
            # The price the run counts unsettled calls at, not today's fresh plan; local or no price at start: no USD,
            # and the price reason of the fresh plan stays.
            total=usd(money(per_call)*left) if per_call is not None else None
            result.update(calls=left,cost={'per_call_usd':per_call,'total_usd':total,'typical_usd':None,
                                           'reason':None if total is not None else result['cost']['reason']})
        return result
    if run.request.mode=='memory_entities':
        from .entities_plan import readiness
        result=readiness(repo,run.request)
        checkpoint=run.checkpoint or {}
        if checkpoint.get('phase')=='marking':  # a resume calls at most what is left of the bound priced at start
            from .audit_cost import usd
            from ..billing.models import money
            left=max(checkpoint['calls_bound']-checkpoint['calls'],0) if checkpoint['pending'] else 0
            per_call=checkpoint.get('per_call_usd')
            total=usd(money(per_call)*left) if per_call is not None else None if left else usd(0)  # no calls, no price
            result.update(calls=left,cost={'per_call_usd':per_call,'total_usd':total,'typical_usd':None,
                                           'reason':None if total is not None else result['cost']['reason']})
            if not left:  # nothing is left to ask: the run ends with its summary, whatever the fresh plan says
                result.update(ready=True,reason=None)
        return result
    if run.request.mode=='memory_facts':
        from .facts_plan import readiness
        checkpoint=run.checkpoint or {}
        result=readiness(repo,run.request,pending=checkpoint['pending'] if checkpoint.get('phase')=='reading' else None)
        if checkpoint.get('phase')=='reading':  # a resume calls at most what is left of the bound priced at start
            from .audit_cost import usd
            from ..billing.models import money
            left=max(checkpoint['calls_bound']-checkpoint['calls'],0)
            per_call=checkpoint.get('per_call_usd')
            total=usd(money(per_call)*left) if per_call is not None else None
            result.update(calls=left,cost={'per_call_usd':per_call,'total_usd':total,'typical_usd':None,
                                           'reason':None if total is not None else result['cost']['reason']})
            if result['model'] and not (result['scenes'] and left):  # nothing is left to ask: the run ends with its summary
                result.update(ready=True,reason=None)
        return result
    if run.request.mode=='fact_check':
        from .fact_check_plan import readiness
        return readiness(repo,run.request,checkpoint=run.checkpoint)
    if run.request.mode=='literary':
        from .literary_plan import readiness
        return readiness(repo,run.request,checkpoint=run.checkpoint)
    if run.request.mode=='place_setting':
        # LOCATION-ENTRIES §4.1: a resume calls only the scenes pinned when the run was queued and not handled yet, those
        # that still wait for their setting; no new plan is counted, and nothing left ends the run.
        from .setting_plan import readiness
        return readiness(repo,run.request,pending=(run.checkpoint or {}).get('pending',[]))
    if run.request.mode=='place_compare':  # LOCATION-ENTRIES-S16: the same, in groups: a scene is pinned once for each call
        from .setting_plan import compare_readiness
        return compare_readiness(repo,run.request,pending=(run.checkpoint or {}).get('pending',[]))
    if run.request.mode=='audit':
        from .audit_run import readiness
        return readiness(repo,run.request,resume=True)
    if run.request.mode=='rewrite':
        if any(a.stage=='rewrite' and a.context.get('rewrite_proposal') for a in repo.list_attempts(run.story_id,run.id)):
            return dict(ready=False,reason='Спершу перегляньте пропозицію Белетриста; новий виклик запускається окремо',roles={},calls=0,evaluator=None)
        from .assisted_writing import readiness
        return readiness(repo,run.request)
    if run.request.mode=='publication_suggest':
        from .publication_metadata import readiness
        return readiness(repo,run.request)
    if run.request.mode=='timeline_summary':
        from .timeline_summary import readiness
        return readiness(repo,run.request)
    if run.request.mode=='edit_loop':
        from .editor_loop import settled_by_progress
        settled=settled_by_progress(repo,run.request,run)  # a refused base, a proposal or a finished loop come before the carry
        if settled is not None:return settled
        return _without_editor_consent(_edit_loop_preview(repo,run.request,run))
    if run.request.mode=='classify':
        from .edit_classification import readiness
        return readiness(repo,run.request)
    tasks=run.tasks[run.cursor:]
    result={'ready':False,'reason':None,'roles':{},'calls':0,'evaluator':None}
    try:
        outline_notes=[]
        if run.request.mode in {'scene','remaining'} and tasks:
            tasks=_outline_resume_tasks(repo,tasks,outline_notes)
            if tasks and tasks[0] is not run.tasks[run.cursor]:
                # the edit loop's readiness reads the task at the cursor: preview from the first task the worker will run
                offset=next(i for i,task in enumerate(run.tasks[run.cursor:]) if task is tasks[0])
                run=run.model_copy(update={'cursor':run.cursor+offset})
        if not tasks:raise ValueError('Усі етапи запуску завершено')
        first=tasks[0]
        if run.state=='needs_review' and first['stage']=='edit' and any(
                a.stage=='edit' and a.scene_id==first.get('scene_id') and a.context.get('run_cursor')==run.cursor and a.context.get('copyedit_proposal')
                for a in repo.list_attempts(run.story_id,run.id)):
            raise ValueError('Спершу прийміть вибрані правки; далі використайте «Продовжити після прийнятого етапу», без повтору Стиліста')
        from ..characters.extract_plan import NO_BUDGET_LIMIT
        if first.get('editor_loop'):
            from .editor_loop import readiness, settled_by_progress
            # The edit task of a scene/remaining run waits for the carry whatever the editor mode, unless the loop's saved
            # progress settles it without a model call.
            result=settled_by_progress(repo,run.request,run)
            if result is None:
                refused=_carry_refusal(repo,run.story_id,first['scene_id']) if first.get('scene_id') else None
                if refused is not None:return refused
                result=readiness(repo,run.request,run)
            if not result['ready'] and result['reason']!=NO_BUDGET_LIMIT:return result  # a missing limit is raised below, over the whole tail's price
        elif first['stage'] not in {'evaluate','place_setting','place_compare'}:  # LOCATION-ENTRIES: the last two are checked in the loop
            request=run.request.model_copy(update={'mode':'prepare' if first['stage']=='prepare' else 'stage','stage':None if first['stage']=='prepare' else first['stage'],'scene_id':first.get('scene_id')})
            # The carry rule follows the original request: the edit task of a scene/remaining run waits for the carry.
            result=preview(repo,request,spent=run.auto_retried,editor_waits=True if run.request.mode in {'scene','remaining'} else None)
            if request.stage=='edit':result=_without_editor_consent(result)
            if not result['ready'] and result['reason']!=NO_BUDGET_LIMIT:return result
        settings=get_role_settings(repo,run.story_id)
        result.update(roles={},calls=0,auto_retries=0,evaluator=None)
        planned=[];evaluated_calls=0;priced_story=repo.get_story(run.story_id)  # BUDGET-001: priced from the same tasks as `calls`
        # Stage auto-retry spec §3: one retry for each target left with a main-loop stage, unless the run spent it already;
        # `retries` — the stages of each such target, priced at the dearest (amendment 1).
        retries={}
        for task in tasks:
            if task['stage']=='evaluate':
                from ..evaluation.story_adapter import runtime_evaluation_settings, evaluation_calls
                evaluation=runtime_evaluation_settings(repo,run.story_id)
                if evaluation.policy=='off':continue
                from ..evaluation.blocks import get_block, blocked_message
                block = get_block(repo, run.story_id, evaluation.config)
                if block:
                    if evaluation.policy == 'pause_on_failure' or run.request.mode == 'evaluate':
                        raise ValueError(blocked_message(block))
                    result['warning'] = blocked_message(block)
                    continue
                # the first task is checked and counted as it will run (a story takes a call per window); a later one reads text that is not written yet
                added=evaluation_calls(repo,run.story_id,task.get('scene_id'),task.get('evaluation_mode',run.request.evaluation_mode),evaluation.config) if task is first else 1
                result['evaluator']=evaluation.config.model_dump(include={'provider','model'})
                evaluated_calls+=added;evaluator_config=evaluation.config
            elif task['stage'] in {'place_setting','place_compare'}:  # LOCATION-ENTRIES: the memory role with the built-in prompt
                if 'memory' not in settings or not settings['memory'].provider.model.strip():raise ValueError('Роль не налаштовано: memory')
                result['roles']['memory']=settings['memory'].provider.model_dump(include={'provider','model'})
                # The task of a scene that lost its places, became a flashback or sits in a series bible only clears its traces: no call.
                from .memory_build import setting_scene_ids
                try:scene=repo.get_scene(task['scene_id'])
                except KeyError:continue  # a scene that is gone: the task ends with a warning, no call
                if scene.id not in setting_scene_ids([scene],repo.get_story(run.story_id)):continue
                planned.append(planned_call(settings,task['stage'],priced_story,None))
            else:
                name=STAGE_ROLES[task['stage']]
                if name not in settings or not settings[name].provider.model.strip():raise ValueError('Роль не налаштовано: '+name)
                role=settings[name]
                if name=='writer' and task['stage'] in WRITER_STAGES and role.low_rating_variant is not None and not role.low_rating_variant.provider.model.strip():
                    raise ValueError('Не задано модель Белетриста для сцен 0–1')
                outline=task['stage']=='draft' and run.request.draft_variant=='outline'
                if not outline:validate_role_prompt(repo,run.story_id,task['stage'],role)  # SCENE-OUTLINE: built-in prompt only
                prompt_id=role.prepare_prompt_version_id if task['stage']=='prepare' else role.prompt_version_id
                if prompt_id and not outline:
                    prompt=repo.get_version(prompt_id)
                    if prompt.story_id!=run.story_id or prompt.kind!='prompt' or prompt.stale or not prompt.complete:raise ValueError('Промпт ролі потребує оновлення: '+name)
                result['roles'][name]=role.provider.model_dump(include={'provider','model'})
                if name=='writer' and task['stage'] in WRITER_STAGES and role.low_rating_variant is not None and task.get('scene_id') and uses_low_rating_variant(role,repo.get_story(run.story_id),repo.get_scene(task['scene_id'])):
                    result['roles']['writer_low_rating']=role.low_rating_variant.provider.model_dump(include={'provider','model'})
            if task.get('editor_loop'):
                from .editor_loop import model_attempts
                added=max(0,run.request.edit_pass_limit-len(model_attempts(repo,run))) if task is first else run.request.edit_pass_limit
            elif task['stage']!='evaluate':added=1
            expected=expected_passes(run.request.edit_pass_limit,added) if task.get('editor_loop') else None
            result['calls']+=added
            if task['stage'] not in {'evaluate','place_setting','place_compare'}:
                try:scene=repo.get_scene(task['scene_id']) if task.get('scene_id') else None
                except KeyError:scene=None  # a gone scene: priced at the role's own settings
                call=planned_call(settings,task['stage'],priced_story,scene,added,expected)
                planned.append(call)
                target=task.get('scene_id') or 'prepare'
                if task['stage'] in RETRIED_STAGES and not task.get('editor_loop') and target not in run.auto_retried:
                    retries.setdefault(target,[]).append(call)
        if evaluated_calls:planned.append(evaluator_calls(evaluator_config,evaluated_calls))
        result['auto_retries']=len(retries)
        result['calls']+=len(retries)
        result['cost']=plan_bound(repo,planned,retries.values())
        providers=[role.get('provider') for role in result['roles'].values()]
        if result.get('evaluator'):providers.append(result['evaluator'].get('provider'))
        if any(p in CLOUD_PROVIDERS for p in providers) and repo.billing('summary',scope='story:'+run.story_id)['limit_nanos'] is None:
            raise ValueError(NO_BUDGET_LIMIT)
        if outline_notes:result['warnings']=list(dict.fromkeys([*result.get('warnings',[]),*outline_notes]))
        result['ready']=True
    except (ValueError,KeyError) as exc:
        result.update(ready=False,reason=str(exc) if isinstance(exc,ValueError) else 'Матеріал не знайдено; оновіть сторінку')
    return result


def after_acceptance_preview(repo,run):
    """The preview of what a run does once the author continues it after the accepted result of its current task
    (`continue_after_acceptance`): the tasks behind the cursor, or None when there are none."""
    following=run.model_copy(deep=True)
    following.cursor+=1
    return pending_preview(repo,following) if following.cursor<len(following.tasks) else None


def _outline_resume_tasks(repo,tasks,notes):
    """SCENE-OUTLINE-S07 on resume: the remaining tasks as the worker will meet them. A scene entered at its brief or draft
    is asked batch_decision (batch_plan); a stop at the first such scene refuses, a skip drops its brief and draft, and a
    later stop ends the counted tasks with a warning."""
    from .outline_batch import STOP_MESSAGES,batch_plan
    order=[]
    for task in tasks:
        if task.get('scene_id') and task['stage'] in {'brief','draft'} and task['scene_id'] not in order:order.append(task['scene_id'])
    if not order:return tasks
    # an edit or memory still to run before the next scene's entry changes heads that its author text depends on
    entry=next(i for i,task in enumerate(tasks) if task.get('scene_id')==order[0] and task['stage'] in {'brief','draft'})
    changed=any(task['stage'] in {'edit','memory'} for task in tasks[:entry])
    plan=dict((scene.id,decision) for scene,decision in batch_plan(repo,[repo.get_scene(id) for id in order],changed))
    kept=[]
    for task in tasks:
        decision=plan.get(task.get('scene_id'))
        if decision in STOP_MESSAGES and task['stage'] in {'brief','draft'}:
            scene=repo.get_scene(task['scene_id'])
            if not kept:raise ValueError(STOP_MESSAGES[decision])
            notes.append(f'Запуск зупиниться перед сценою {scene.position+1}: {STOP_MESSAGES[decision]}')
            break
        if decision=='skip' and task['stage'] in {'brief','draft'}:
            note=f'Сцена {repo.get_scene(task["scene_id"]).position+1}: текст автора — завдання й чернетку пропущено'
            if note not in notes:notes.append(note)
            continue
        kept.append(task)
    return kept
