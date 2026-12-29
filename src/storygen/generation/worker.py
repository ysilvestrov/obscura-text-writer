from ..providers.cloud import CLOUD_PROVIDERS
import logging
import threading
import time
from typing import NamedTuple


from ..authoring.blueprints import get_role_settings
from ..providers.requests import streams
from ..domain import RevisionConflict, new_id
from ..storage.locking import AppInstanceLock
from ..providers.streaming import build_generation_gateway
from .context import build_context, make_context, ContextOverflow
from ..run_models import CHAIN_INTERNAL, IMPACT_REMOVED, Run, RunRequest, RunEvent, merge_warnings
from .pipeline import STAGES, STAGE_ROLES
from .run_progress import PROGRESS_EVENTS, emit_progress
from .stages import execute_stage
from ..book.lineage import lineage_scope


# A memory build in these states still covers its scenes: a second one would pay for them twice (R-48 review I-1).
# R-48 re-review N-0: a paused build does not block (it may be hidden behind a newer run); resuming it is guarded (N-1).
MEMORY_BUILD_ACTIVE=frozenset({'queued','running','pause_requested','cancellation_requested'})
TERMINAL={'completed','failed','cancelled','interrupted','needs_review','alternative','paused'}
CANCEL_TRANSITIONS = {
    'queued': 'cancelled',
    'running': 'cancellation_requested',
    'pause_requested': 'cancellation_requested',
    'paused': 'cancelled',
    'interrupted': 'cancelled',
    'needs_review': 'cancelled',
    'alternative': 'cancelled',
}


# STAGE-AUTO-RETRY (spec 2026-12-20 §2): refusals a second call would only repeat; they stop the run at once.
NO_RETRY=frozenset({'budget','model_policy','configuration','quota','authentication','permission'})
RETRY_FAILED='Повтор після паузи теж не вдався.'


def _retryable(attempt) -> bool:
    """A failed attempt of the main loop that one more call may fix: not a refusal of the provider, the policy or the content."""
    category=attempt.context.get('generation_failure',{}).get('category')
    return (attempt.state=='failed' and category not in NO_RETRY and not (category or '').startswith('refusal_')
            and attempt.finish_reason!='content_filter')


def retry_failed_text(error: str | None) -> str:
    """The run error after the automatic retry of a target failed too: the 'no retry' sentence says so instead."""
    error=(error or '').rstrip()
    if 'Автоматичного повтору немає.' in error:
        return error.replace('Автоматичного повтору немає.',RETRY_FAILED,1)
    if '; автоматичного повтору немає' in error:
        return error.replace('; автоматичного повтору немає','; повтор після паузи теж не вдався')
    if not error:
        return RETRY_FAILED
    return f'{error} {RETRY_FAILED}' if error.endswith(('.','!','?')) else f'{error}. {RETRY_FAILED}'


def _refuse_chain(request: RunRequest,request_id: str) -> None:
    """DRAFT-CHAIN: only the chain itself writes its mark and the `chain:` ids, else a request could take a successor's place."""
    if request.draft_chain is not None or request_id.startswith('chain:'):raise ValueError(CHAIN_INTERNAL)


class RunCoordinator:
    def __init__(self,repo,gateway_factory=None,evaluator_factory=None,retry_wait_s: float = 15.0):
        self.repo=repo
        self.retry_wait_s=retry_wait_s  # STAGE-AUTO-RETRY: the pause before the automatic retry; tests pass 0
        self.retrying=None  # STAGE-AUTO-RETRY: the cursor whose automatic retry the current `_execute` call granted
        self.gateway_factory=gateway_factory or build_generation_gateway
        from ..evaluation.gateway import build_gateway
        self.evaluator_factory=evaluator_factory or build_gateway
        self.condition=threading.Condition(threading.RLock())
        self.shutdown=threading.Event()
        self.cancel_event=threading.Event()
        self.active_id=None
        self.thread=None
        self.lock=AppInstanceLock(repo.root)

    def get_run(self,id: str) -> Run:
        return self.repo.get_run(id)

    def list_runs(self, story_id: str | None = None) -> list[Run]:
        return self.repo.list_runs(story_id)

    def _save(self,run):
        return self.repo.save_run(run)

    def event(self,id,type,data):
        event=self.repo.append_run_event(id,type,data)
        if type in PROGRESS_EVENTS:
            try:emit_progress(self,id)
            except Exception:logging.getLogger(__name__).exception('Не вдалося обчислити прогрес запуску %s',id)  # progress is advisory: it never fails a run
        return event

    def list_events(self,id,after_seq=0):
        return self.repo.list_run_events(id,after_seq)

    def enqueue(self,request: RunRequest,request_id: str,origin: str | None = None,prose_approval=None,chain_executors: dict | None = None) -> Run:
        skipped_language=[]  # scenes whose automatic evaluation is skipped for their language (STORY-LANGUAGE-S06)
        if not request_id or len(request_id)>200:
            raise ValueError('Потрібен request_id до 200 символів')
        if chain_executors is None:_refuse_chain(request,request_id)
        if request.external_origin is not None:  # CHARACTER-EXTRACT-S18: only a chat session records a chat client
            raise ValueError('external_origin записує лише сесія чату, не запуск моделі')
        from .edit_pass import resolve_edit_pass_limit
        existing=self.repo.find_run_by_request_id(request_id)
        request=resolve_edit_pass_limit(self.repo,request,existing)
        if existing:
            if existing.request!=request:
                raise RevisionConflict('request_id уже використано для іншого запиту')
            return existing
        from ..writing_mode import AUTHOR_WRITES, writes_prose
        # WRITING-MODE-S05 (R-49): after the idempotent branch, so a run created before the switch is still returned.
        if self.repo.get_story(request.story_id).writing_mode=='author' and writes_prose(request):
            raise RevisionConflict(AUTHOR_WRITES)
        scenes=self.repo.list_scenes(request.story_id)
        if request.scene_id and request.scene_id not in {s.id for s in scenes}:
            raise ValueError('Сцена не належить цьому твору')
        if request.mode=='impact':
            raise ValueError(IMPACT_REMOVED)
        if request.mode=='rewrite':
            tasks=[{'scene_id':request.scene_id,'stage':'rewrite'}]
        elif request.mode=='publication_suggest':
            tasks=[{'scene_id':None,'stage':'publication_suggest'}]
        elif request.mode=='timeline_summary':
            from .timeline_summary import build_summary_context
            build_summary_context(self.repo,request.story_id,request.summary_block_key)  # refuse before the queue
            tasks=[{'scene_id':None,'stage':'timeline_summary'}]
        elif request.mode=='prepare':
            tasks=[{'scene_id':None,'stage':'prepare'}]
        elif request.mode=='evaluate':
            tasks=[{'scene_id':request.scene_id,'stage':'evaluate'}]
        elif request.mode=='edit_loop':
            tasks=[{'scene_id':request.scene_id,'stage':'edit'} for _ in range(request.edit_pass_limit)]
        elif request.mode=='classify':
            tasks=[{'scene_id':request.scene_id,'stage':'classify'}]
        elif request.mode=='audit':
            tasks=[{'scene_id':request.scene_id,'stage':'audit'}]  # audit_run picks the link (and the scene) on every step
        elif request.mode=='character_extract':
            tasks=[]  # the run is a loop of its own over groups of scenes (extract_run), not a list of scene stages
        elif request.mode=='memory_entities':
            tasks=[]  # the run is a loop of its own over groups of records (entities_run), not a list of scene stages
        elif request.mode=='memory_facts':
            tasks=[]  # the run is a loop of its own over scenes (facts_run), not a list of scene stages
        elif request.mode=='fact_check':
            tasks=[]  # the run is a loop of its own over scenes (fact_check_run), not a list of scene stages
        elif request.mode=='literary':
            tasks=[]  # the run is a loop of its own over the pinned scenes (literary_run), not a list of scene stages
        elif request.mode in {'place_setting','place_compare'}:
            tasks=[]  # the run is a loop of its own over the pinned scenes (execute_setting_run), not a list of scene stages
        elif request.mode=='memory_carry':
            start=next(s for s in scenes if s.id==request.scene_id)
            tasks=[{'scene_id':s.id,'stage':'memory_carry'} for s in scenes if s.position>=start.position]
        else:
            start=next(s for s in scenes if s.id==request.scene_id)
            if request.mode=='rebuild_memory':
                from .memory_build import scene_range
                targets=scene_range(scenes,start,request.memory_until_scene_id)
            else:
                targets=[start] if request.mode in {'stage','scene'} else [s for s in scenes if s.position>=start.position]
            stages=[request.stage] if request.mode=='stage' else ['memory'] if request.mode=='rebuild_memory' else STAGES
            tasks=[{'scene_id':s.id,'stage':stage} for s in targets for stage in stages]
            if request.mode in {'scene','remaining'} and request.edit_workflow=='loop':
                for task in tasks:
                    if task['stage']=='edit':
                        task['editor_loop']=True
            if request.mode in {'scene','remaining'}:
                from ..evaluation.story_adapter import runtime_evaluation_settings
                try:
                    evaluation=runtime_evaluation_settings(self.repo,request.story_id)
                except ValueError:
                    evaluation=None
                if evaluation and evaluation.policy!='off':
                    from ..evaluation.story_adapter import evaluated_scenes
                    story=self.repo.get_story(request.story_id)
                    # STORY-LANGUAGE-S06: English prose is not evaluated until the rubric is calibrated for it.
                    english={t['scene_id'] for t in tasks if t['stage']=='memory' and not evaluated_scenes(self.repo,story,scenes,t['scene_id'])}
                    skipped_language=[t['scene_id'] for t in tasks if t['stage']=='memory' and t['scene_id'] in english]
                    expanded=[]
                    for task in tasks:
                        expanded.append(task)
                        if task['stage']=='memory' and task['scene_id'] not in english:
                            expanded.append({'scene_id':task['scene_id'],'stage':'evaluate','evaluation_mode':'edit_pair'})
                    tasks=expanded
            # LOCATION-ENTRIES (design §4.1): the memory of a scene with places is followed by its `place_setting`, before
            # the scene's evaluation; the other skips (unchanged key, no prose, flashback, bible) are decided when it runs.
            # A scene with the stage applied (a key) and no places now gets the task too: it clears its traces, no call.
            from .memory_build import setting_scene_ids
            places=setting_scene_ids(targets,self.repo.get_story(request.story_id))|{s.id for s in targets if s.place_setting_key is not None}
            # LOCATION-ENTRIES-S16: and by the comparison of what the setting wrote with what is in force there already.
            compared=setting_scene_ids(targets,self.repo.get_story(request.story_id))
            tasks=[item for task in tasks for item in ([task,{'scene_id':task['scene_id'],'stage':'place_setting'},
                       *([{'scene_id':task['scene_id'],'stage':'place_compare'}] if task['scene_id'] in compared else [])]
                   if task['stage']=='memory' and task['scene_id'] in places else [task])]
        with self.condition:
            existing=self.repo.find_run_by_request_id(request_id)
            if existing:
                if existing.request!=request:
                    raise RevisionConflict('request_id уже використано для іншого запиту')
                return existing
            if request.mode=='publication_suggest' and any(
                r.request.mode=='publication_suggest' and r.state in {'queued','running','pause_requested','cancellation_requested'}
                for r in self.list_runs(request.story_id)
            ):
                raise ValueError('Пропозиція картки публікації вже виконується')
            if request.mode=='timeline_summary' and any(
                r.request.mode=='timeline_summary' and r.request.summary_block_key==request.summary_block_key
                and r.state in {'queued','running','pause_requested','cancellation_requested'}
                for r in self.list_runs(request.story_id)
            ):
                raise ValueError('Підсумок цього блоку вже створюється')
            if request.mode == 'classify' and any(
                r.request.mode == 'classify'
                and r.request.proposal_attempt_id == request.proposal_attempt_id
                and r.state in {'queued', 'running', 'pause_requested', 'cancellation_requested'}
                for r in self.list_runs(request.story_id)
            ):
                raise ValueError('Класифікація цієї пропозиції вже виконується')
            if request.mode == 'edit_loop' and any(
                r.request.mode == 'edit_loop'
                and r.request.scene_id == request.scene_id
                and r.state in {'queued', 'running', 'pause_requested', 'cancellation_requested'}
                for r in self.list_runs(request.story_id)
            ):
                raise ValueError('Багатопрохідна редактура цієї сцени вже виконується')
            if request.mode == 'rebuild_memory' and any(
                r.request.mode == 'rebuild_memory' and r.state in MEMORY_BUILD_ACTIVE for r in self.list_runs(request.story_id)
            ):
                # R-48 review I-1: a retried confirm (MCP) or a second tab would queue the paid build twice; the active run
                # is awaited or cancelled in the run panel.
                from .memory_build import MEMORY_BUILD_RUNNING
                raise RevisionConflict(MEMORY_BUILD_RUNNING)
            if request.mode == 'character_extract' and any(
                r.request.mode == 'character_extract' and r.state in MEMORY_BUILD_ACTIVE for r in self.list_runs(request.story_id)
            ):
                from ..characters.extract_plan import EXTRACT_RUNNING
                raise RevisionConflict(EXTRACT_RUNNING)  # a paused run is not active: it does not block a new one
            if request.mode == 'memory_entities' and any(
                r.request.mode == 'memory_entities' and r.state in MEMORY_BUILD_ACTIVE for r in self.list_runs(request.story_id)
            ):
                from .entities_plan import ENTITIES_RUNNING
                raise RevisionConflict(ENTITIES_RUNNING)  # a paused run is not active: it does not block a new one
            if request.mode in SETTING_MODES:
                self._refuse_parallel_setting(request.story_id)
            if request.mode == 'memory_facts':
                self._refuse_parallel_facts(request.story_id)
            if request.mode == 'fact_check':
                self._refuse_parallel_check(request.story_id)
            if request.mode == 'literary':
                self._refuse_parallel_literary(request.story_id)
            if request.fix_verdict_id is not None:
                from .link_fix import FIX_RUNNING, fix_runs
                if fix_runs(self.repo,request.story_id,request.fix_verdict_id):raise RevisionConflict(FIX_RUNNING)
            readiness=None
            if request.mode == 'evaluate':
                from ..evaluation.story_adapter import require_evaluator, runtime_evaluation_settings
                from ..evaluation.blocks import require_available
                require_evaluator()
                evaluation = runtime_evaluation_settings(self.repo, request.story_id)
                if evaluation.policy == 'off':
                    raise ValueError('Оцінювання вимкнено')
                require_available(self.repo, request.story_id, evaluation.config)
            else:
                from .readiness import preview
                readiness=preview(self.repo,request)
                if not readiness['ready']:
                    raise ValueError(readiness['reason'])
                if request.mode=='audit' and request.audit_plan_fingerprint is not None and \
                        request.audit_plan_fingerprint!=readiness.get('plan_fingerprint'):
                    from .audit_run import PLAN_CHANGED
                    raise RevisionConflict(PLAN_CHANGED)  # the author saw another plan: nothing is queued or paid
                if request.mode=='rebuild_memory' and request.memory_plan_fingerprint is not None and \
                        request.memory_plan_fingerprint!=readiness.get('plan_fingerprint'):
                    from .memory_build import MEMORY_PLAN_CHANGED
                    raise RevisionConflict(MEMORY_PLAN_CHANGED)
                if request.mode=='character_extract' and request.extract_plan_fingerprint is not None and \
                        request.extract_plan_fingerprint!=readiness.get('plan_fingerprint'):
                    from ..characters.extract_plan import EXTRACT_PLAN_CHANGED
                    raise RevisionConflict(EXTRACT_PLAN_CHANGED)
                if request.mode=='memory_entities' and request.entities_plan_fingerprint is not None and \
                        request.entities_plan_fingerprint!=readiness.get('plan_fingerprint'):
                    from .entities_plan import ENTITIES_PLAN_CHANGED
                    raise RevisionConflict(ENTITIES_PLAN_CHANGED)
                if request.mode=='memory_facts' and request.memory_facts_plan_fingerprint is not None and \
                        request.memory_facts_plan_fingerprint!=readiness.get('plan_fingerprint'):
                    from .facts_plan import FACTS_PLAN_CHANGED
                    raise RevisionConflict(FACTS_PLAN_CHANGED)
                if request.mode=='fact_check' and request.fact_check_plan_fingerprint is not None and \
                        request.fact_check_plan_fingerprint!=readiness.get('plan_fingerprint'):
                    from .fact_check_plan import PLAN_CHANGED as CHECK_PLAN_CHANGED
                    raise RevisionConflict(CHECK_PLAN_CHANGED)
                if request.mode=='literary' and request.literary_plan_fingerprint!=readiness.get('plan_fingerprint'):
                    from .literary_plan import PLAN_CHANGED as LITERARY_PLAN_CHANGED
                    raise RevisionConflict(LITERARY_PLAN_CHANGED)
                if request.mode=='place_setting' and request.setting_plan_fingerprint is not None and \
                        request.setting_plan_fingerprint!=readiness.get('plan_fingerprint'):
                    from .setting_plan import SETTING_PLAN_CHANGED
                    raise RevisionConflict(SETTING_PLAN_CHANGED)
                if request.mode=='place_compare' and request.compare_plan_fingerprint!=readiness.get('plan_fingerprint'):
                    from .setting_plan import COMPARE_PLAN_CHANGED
                    raise RevisionConflict(COMPARE_PLAN_CHANGED)
            telemetry={'roles':readiness.get('roles',{}),'calls':readiness.get('calls')} if readiness is not None else None
            if telemetry is not None and readiness.get('evaluator'):
                telemetry['evaluator']=readiness['evaluator']
            if telemetry is not None and request.mode=='audit':
                telemetry['cost_bound_usd']=(readiness.get('cost') or {}).get('total_usd')
                if request.audit_scope=='story':
                    telemetry['scenes']=readiness.get('invalid_scenes')
            # LOCATION-ENTRIES §4.1: the scenes of the plan the author saw are pinned; a resume goes on with those left.
            # LOCATION-ENTRIES-S16: a scene of a `place_compare` run is pinned once for each call shown.
            pinned={'pending':readiness['pending' if request.mode=='place_compare' else 'scene_ids']} if request.mode in SETTING_MODES else None
            if request.mode=='literary':
                from .literary_plan import first_checkpoint
                pinned=first_checkpoint(self.repo,request,readiness)
            candidate=Run(id=new_id(),story_id=request.story_id,request_id=request_id,request=request,tasks=tasks,planned_telemetry=telemetry,origin=origin,checkpoint=pinned,chain_executors=chain_executors)
            run,created=self.repo.enqueue_run(candidate,prose_approval)
            if created:
                self.event(run.id,'state',{'state':'queued'})
                self._supersede(run)
                from ..evaluation.story_adapter import ENGLISH_NOT_EVALUATED
                for scene_id in skipped_language:
                    self.event(run.id,'evaluation_skipped',{'scene_id':scene_id,'reason':ENGLISH_NOT_EVALUATED})
            self.condition.notify_all()
        return run

    def _supersede(self,new: Run) -> None:
        """RUN-SUPERSEDE: a new run of one stage of a scene cancels stopped runs waiting at that same stage of that scene;
        a new book validation cancels every resumable audit run of that story, so no older plan is paid on resume
        (VALID-RUN). A book validation the MCP bridge started cancels only resumable audits the bridge started: the chat may
        not cancel the author's runs (guard_bridge_cancel), so it does not drop the author's stopped check either."""
        if new.request.mode=='audit' and new.request.audit_scope=='story':
            for run in self.list_runs(new.story_id):
                if run.id==new.id or run.request.mode!='audit' or run.state not in {'needs_review','paused','failed','interrupted'}:
                    continue
                if new.origin=='mcp' and run.origin!='mcp':
                    continue
                self.event(run.id,'superseded',{'run_id':new.id})
                if run.state=='failed':  # cancel() keeps a failed run as is; a superseded one is closed all the same
                    run.state='cancelled'
                    self._save(run)
                    self.event(run.id,'state',{'state':run.state})
                else:
                    self.cancel(run.id)
            return
        if new.request.mode not in {'stage','edit_loop'} or not new.request.scene_id:
            return
        scene_id=new.request.scene_id
        stage=new.request.stage if new.request.mode=='stage' else 'edit'
        for run in self.list_runs(new.story_id):
            if run.id==new.id or run.state not in {'needs_review','alternative','paused','interrupted'}:
                continue
            # An editor loop waits for its summary with the cursor past its last pass: that pass is its current task.
            remaining=run.tasks[run.cursor:] or run.tasks[-1:]
            # A run that still has other scenes ahead keeps waiting: one manual stage must not drop the automation.
            if not remaining or remaining[0].get('stage')!=stage or any(task.get('scene_id')!=scene_id for task in remaining):
                continue
            self.event(run.id,'superseded',{'run_id':new.id})
            self.cancel(run.id)

    def _outline_batch(self,id,scene_id) -> str:
        """SCENE-OUTLINE-S07: before a scene's brief or draft, stop at an unwritten outline or stale author text, or skip the brief
        and the draft of author text written from an outline. Returns the decision (outline_batch.batch_decision), or
        'requested' instead of a stop when a cancel or pause is already waiting."""
        from .outline_batch import STOP_MESSAGES,batch_decision
        decision=batch_decision(self.repo,self.repo.get_scene(scene_id))
        if decision=='run':return decision
        with self.condition:
            current=self.get_run(id)
            if decision in STOP_MESSAGES:
                if self.cancel_event.is_set() or current.state=='pause_requested':
                    return 'requested'  # the author asked first: the caller's loop turns it into cancelled or paused
                current.state='needs_review'
                current.error=STOP_MESSAGES[decision]
                self._save(current)
                self.event(id,'state',{'state':current.state,'error':current.error,'scene_id':scene_id})
                return decision
            while current.cursor<len(current.tasks) and current.tasks[current.cursor]['scene_id']==scene_id and current.tasks[current.cursor]['stage'] in {'brief','draft'}:
                self.event(id,'reused',{'stage':current.tasks[current.cursor]['stage'],'scene_id':scene_id,'outline_mode':True})
                current.cursor+=1
            self._save(current)
        return decision

    def readiness(self,story_id,scene_id=None,editor_source_head=None,editor_source_version_id=None,operation=None,draft_variant=None,
                  memory_until_scene_id=None,memory_written_range=False):
        from .readiness import missing_role, preview
        self.repo.get_story(story_id)
        operations={}
        view=None
        limit=None
        from .edit_pass import resolve_edit_pass_limit
        for name in ([operation] if operation else ['prepare',*STAGES,'scene','remaining','rebuild_memory','edit_loop']):
            # model_construct permits the unselected-scene state in a read-only preview.
            request=RunRequest.model_construct(
                story_id=story_id,
                scene_id=None if name=='audit_story' else scene_id,
                mode='stage' if name in STAGES else 'audit' if name=='audit_story' else name,
                stage=name if name in STAGES else None,
                edit_workflow='loop' if name in {'scene','remaining'} else 'single',
                editor_source_head=editor_source_head if name=='edit_loop' else None,
                editor_source_version_id=editor_source_version_id if name=='edit_loop' else None,
                audit_scope={'audit':'scene','audit_story':'story'}.get(name),
                draft_variant='outline' if name=='draft' and draft_variant=='outline' else None,
                memory_until_scene_id=memory_until_scene_id if name=='rebuild_memory' else None
            )
            # One captured view serves every operation of this request.
            if view is None:view=self.repo.context_view(story_id)
            if limit is None:limit=resolve_edit_pass_limit(self.repo,request).edit_pass_limit
            request=request.model_copy(update={'edit_pass_limit':limit})
            ranged=name=='rebuild_memory' and memory_written_range and scene_id is not None
            if ranged:  # VALID-MEMORY-S10: the page rebuilds up to the first scene without finished prose
                from .memory_build import written_range
                scenes=view.list_scenes(story_id)
                start=next((s for s in scenes if s.id==scene_id),None)
                span=written_range(view,scenes,start) if start is not None else None
                if span:request=request.model_copy(update={'memory_until_scene_id':span['until_scene_id']})
            operations[name]=preview(self.repo,request,view)
            if ranged:operations[name]['memory_range']=span
            # WRITING-MODE-S11: a model operation refused for an unset role says which, so a book the chat writes
            # can show the chat path instead; the Inspector (audit) keeps its refusal in every mode.
            if name not in {'audit','audit_story'} and (role:=missing_role(operations[name].get('reason'))) is not None:
                operations[name]['missing_role']=role
            # VALID-LINKS-S16: only a new memory run asks for the agreement on the prose; a resume (pending_preview) does not.
            if name=='memory':
                from ..storage.link_decisions import prose_approval
                if (approval:=prose_approval(view,scene_id)) is not None:operations[name]['prose_approval']=approval
        return {'operations':operations}

    def run_readiness(self,id):
        from .readiness import pending_preview
        return pending_preview(self.repo,self.get_run(id))

    def pause(self, id: str) -> Run:
        with self.condition:
            run=self.get_run(id)
            if run.state not in {'queued','running'}:
                return run
            run.state='pause_requested' if id==self.active_id else 'paused'
            self._save(run)
            self.event(id,'state',{'state':run.state})
            return run

    def _refuse_parallel_facts(self, story_id: str, own_id: str | None = None):
        """MEMORY-FACTS-S06: one active pass per book, and none next to a build of the memory it reads; a paused run is not active."""
        active = {r.request.mode for r in self.list_runs(story_id) if r.id != own_id and r.state in MEMORY_BUILD_ACTIVE}
        if 'memory_facts' in active:
            from .facts_plan import FACTS_RUNNING
            raise RevisionConflict(FACTS_RUNNING)
        if 'rebuild_memory' in active:
            from .memory_build import MEMORY_BUILD_RUNNING
            raise RevisionConflict(MEMORY_BUILD_RUNNING)

    def _refuse_parallel_setting(self, story_id: str, own_id: str | None = None):
        """LOCATION-ENTRIES §4.1, S16: one active `place_setting` or `place_compare` run per book, since both ask about the
        same cards; a paused run is not active."""
        active={r.request.mode for r in self.list_runs(story_id) if r.id != own_id and r.state in MEMORY_BUILD_ACTIVE}
        if 'place_setting' in active:
            from .setting_plan import SETTING_RUNNING
            raise RevisionConflict(SETTING_RUNNING)
        if 'place_compare' in active:
            from .setting_plan import COMPARE_RUNNING
            raise RevisionConflict(COMPARE_RUNNING)

    def _refuse_parallel_check(self, story_id: str, own_id: str | None = None):
        """FACT-CHECK-S07: one active check per book; a paused run is not active."""
        if any(r.request.mode == 'fact_check' and r.id != own_id and r.state in MEMORY_BUILD_ACTIVE for r in self.list_runs(story_id)):
            from .fact_check_plan import RUNNING
            raise RevisionConflict(RUNNING)

    def _refuse_parallel_literary(self, story_id: str, own_id: str | None = None):
        """LITERARY-EDITOR: one active review per book; a paused run is not active."""
        if any(r.request.mode == 'literary' and r.id != own_id and r.state in MEMORY_BUILD_ACTIVE for r in self.list_runs(story_id)):
            from .literary_plan import RUNNING
            raise RevisionConflict(RUNNING)

    def cancel(self, id: str) -> Run:
        with self.condition:
            run=self.get_run(id)
            if run.request.draft_chain is not None:  # DRAFT-CHAIN: a page may still show an earlier run of the chain
                from .draft_chain import chain_runs,stop_between_steps
                run=chain_runs(self.repo,run)[-1]
                id=run.id
                if run.state in {'completed','failed'}:
                    stop_between_steps(self,run)
                    return run
            target = CANCEL_TRANSITIONS.get(run.state)
            if run.request.mode == 'memory_carry' and run.state == 'failed':
                target = 'cancelled'  # MEMORY-CARRY: a failed carry keeps later scenes waiting until it is cancelled
            extracting = run.request.mode == 'character_extract' and (run.checkpoint or {}).get('phase') == 'reading'
            if extracting and run.state == 'failed':
                target = 'cancelled'  # CHARACTER-EXTRACT: a failed run is resumable; cancelling it publishes what was read
            marking = run.request.mode == 'memory_entities' and (run.checkpoint or {}).get('phase') == 'marking'
            if marking and run.state == 'failed':
                target = 'cancelled'  # MEMORY-ENTITIES: a failed run is resumable; cancelling it publishes the summary
            reading_facts = run.request.mode == 'memory_facts' and (run.checkpoint or {}).get('phase') == 'reading'
            if reading_facts and run.state == 'failed':
                target = 'cancelled'  # MEMORY-FACTS: the same
            checking = run.request.mode == 'fact_check' and (run.checkpoint or {}).get('phase') not in {None, 'done'}
            if checking and run.state == 'failed':
                target = 'cancelled'  # FACT-CHECK: the same
            reviewing = run.request.mode == 'literary' and (run.checkpoint or {}).get('phase') == 'reading'
            if reviewing and run.state == 'failed':
                target = 'cancelled'  # LITERARY-EDITOR: the same
            if run.request.mode in SETTING_MODES and run.state == 'failed':
                target = 'cancelled'  # LOCATION-ENTRIES §4.1: a failed run keeps its pending scenes; cancelled, it leaves the panel (still resumable)
            if target is None:
                return run
            if extracting and target == 'cancelled':
                # CHARACTER-EXTRACT spec 3.7: a cancelled run publishes the partial proposal of the groups read so far.
                from .extract_run import publish
                run.checkpoint = publish(self.repo, run, partial=True)
            if marking and target == 'cancelled':
                from .entities_run import publish
                run.checkpoint = publish(run, partial=True)
            if reading_facts and target == 'cancelled':
                from .facts_run import publish
                run.checkpoint = publish(run, partial=True)
            if checking and target == 'cancelled':
                from .fact_check_run import publish
                run.checkpoint = publish(run, partial=True)
            if reviewing and target == 'cancelled':
                from .literary_run import publish
                run.checkpoint = publish(run)
            run.state = target
            if target == 'cancellation_requested':
                self.cancel_event.set()
            self._save(run)
            self.event(id,'state',{'state':run.state})
            return run

    def cancel_request(self, request: RunRequest, request_id: str) -> Run:
        if not request_id or len(request_id)>200 or request.mode not in {'stage','edit_loop'}:
            raise ValueError('Некоректний запит скасування')
        _refuse_chain(request,request_id)
        from .edit_pass import resolve_edit_pass_limit
        with self.condition:
            existing=self.repo.find_run_by_request_id(request_id)
            request=resolve_edit_pass_limit(self.repo,request,existing)  # the same stored request as a later enqueue of this id
            if existing:
                if existing.request!=request:raise RevisionConflict('request_id уже використано для іншого запиту')
                return self.cancel(existing.id)
            candidate=Run(id=new_id(),story_id=request.story_id,request_id=request_id,request=request,tasks=[],state='cancelled',cancelled_before_enqueue=True)
            run,created=self.repo.enqueue_run(candidate)
            if created:self.event(run.id,'state',{'state':'cancelled'})
            return run

    def resume(self, id: str, repeat_interrupted: bool = False, chain: bool = False) -> Run:
        with self.condition:
            run=self.get_run(id)
            if run.request.draft_chain is not None and not chain:  # DRAFT-CHAIN: the consent must cover every step left
                from .draft_chain import CONTINUE_INSTEAD
                raise ValueError(CONTINUE_INSTEAD)
            if run.cancelled_before_enqueue:raise ValueError('Скасований до запуску запит не можна відновити')
            if run.request.mode=='impact':raise ValueError(IMPACT_REMOVED)
            if run.state not in TERMINAL-{'completed'}:
                raise ValueError('Запуск ще виконується')
            if run.request.mode == 'rebuild_memory' and any(
                r.id != run.id and r.request.mode == 'rebuild_memory' and r.state in MEMORY_BUILD_ACTIVE
                for r in self.list_runs(run.story_id)
            ):
                # R-48 re-review N-1: a stopped build (paused, interrupted, needs_review) resumed next to an active one
                # would run over the same scenes; the duplicate guard of enqueue applies here too.
                from .memory_build import MEMORY_BUILD_RESUME_BLOCKED
                raise RevisionConflict(MEMORY_BUILD_RESUME_BLOCKED)
            if run.request.mode == 'character_extract':
                # CHARACTER-EXTRACT spec 3.7: one active run per book; a published proposal ends the run; the prose of a
                # scene still to read must be the prose the plan priced. The interrupted group is simply read again
                # within the calls bound, so no explicit repeat decision is asked (tasks are empty).
                from ..characters.extract_plan import EXTRACT_PROSE_CHANGED, EXTRACT_RUNNING
                from .extract_run import unread_prose_changed
                if (run.checkpoint or {}).get('phase') == 'done':
                    raise ValueError('Пошук персонажів завершено; запустіть новий')
                if any(r.id != run.id and r.request.mode == 'character_extract' and r.state in MEMORY_BUILD_ACTIVE
                       for r in self.list_runs(run.story_id)):
                    raise RevisionConflict(EXTRACT_RUNNING)
                if unread_prose_changed(self.repo, run):
                    raise RevisionConflict(EXTRACT_PROSE_CHANGED)
            if run.request.mode == 'memory_entities':
                # MEMORY-ENTITIES-S08: one active run per book; a published summary ends the run. The groups come from the
                # checkpoint, so neither the prose nor the memory is checked; the interrupted group is read again within the bound.
                from .entities_plan import ENTITIES_RUNNING
                if (run.checkpoint or {}).get('phase') == 'done':
                    raise ValueError('Розмітку сутностей завершено; запустіть нову')
                if any(r.id != run.id and r.request.mode == 'memory_entities' and r.state in MEMORY_BUILD_ACTIVE
                       for r in self.list_runs(run.story_id)):
                    raise RevisionConflict(ENTITIES_RUNNING)
            if run.request.mode == 'memory_facts':
                # MEMORY-FACTS-S06: a published summary ends the run; the interrupted scene is asked again within the bound.
                from .facts_plan import FACTS_DONE
                if (run.checkpoint or {}).get('phase') == 'done':
                    raise ValueError(FACTS_DONE)
                self._refuse_parallel_facts(run.story_id, run.id)
            if run.request.mode in SETTING_MODES:
                self._refuse_parallel_setting(run.story_id, run.id)  # LOCATION-ENTRIES §4.1: the pinned scenes go on
            if run.request.mode == 'fact_check':
                # FACT-CHECK-S07: a published summary ends the run; an interrupted step is done again from the saved answers.
                from .fact_check_plan import DONE
                if (run.checkpoint or {}).get('phase') == 'done':
                    raise ValueError(DONE)
                self._refuse_parallel_check(run.story_id, run.id)
            if run.request.mode == 'literary':
                from .literary_plan import DONE as LITERARY_DONE
                if (run.checkpoint or {}).get('phase') == 'done':
                    raise ValueError(LITERARY_DONE)
                self._refuse_parallel_literary(run.story_id, run.id)
            attempts=self.repo.list_attempts(run.story_id,run.id)
            task=run.tasks[run.cursor] if run.cursor<len(run.tasks) else None
            latest={}
            from .audit_output import AUDIT_STAGES
            for attempt in attempts:
                if (
                    task
                    and (attempt.stage == task['stage'] or task['stage'] == 'audit' and attempt.stage in AUDIT_STAGES)
                    # A book audit task has no scene: its attempts belong to the scenes it checked, one at a time.
                    and (attempt.scene_id == task.get('scene_id') or task['stage'] == 'audit' and task.get('scene_id') is None)
                    and attempt.context.get('run_cursor', run.cursor) == run.cursor
                ):
                    latest[attempt.context.get('checkpoint_key','stage')]=attempt
            uncertain=[a for a in latest.values() if a.state in {'running','interrupted','failed','cancelled'}]
            if run.state in {'failed','interrupted','paused'}:
                from .editor_loop import progress,pipeline,recoverable_failed_pass
                checkpoint=progress(run) if run.request.mode=='edit_loop' or pipeline(run) else None
                if checkpoint and recoverable_failed_pass(self.repo,run):
                    uncertain=[]  # A recorded failure stop authorizes local summary only, never another call.
            if run.state=='cancelled' and any(a.context.get('copyedit_proposal') for a in latest.values()):
                uncertain.append(True)  # Cancellation never authorizes another paid editor call.
            if (
                task
                and task['stage'] == 'evaluate'
                and not latest
                and any(
                    e.type == 'stage_started'
                    and e.data.get('stage') == 'evaluate'
                    and e.data.get('run_cursor', run.cursor) == run.cursor
                    and e.data.get('scene_id', task.get('scene_id')) == task.get('scene_id')
                    for e in self.list_events(id)
                )
            ):
                uncertain.append(True)  # Legacy evaluator runs before persisted attempts also need explicit repeat.
            if uncertain and not repeat_interrupted:
                raise ValueError('Потрібне явне рішення повторити перерваний або невдалий етап')
            result=self.run_readiness(id)
            if not result['ready']:
                raise ValueError(result['reason'])
            if run.request.mode=='literary':  # the consent of the resume names the model and the snapshot of now
                from .literary_plan import executor_now,series_start_now
                run.checkpoint['executor']=executor_now(self.repo,run.request)
                run.checkpoint['series_start']=series_start_now(self.repo,run.request)
                run.checkpoint.setdefault('retried',False)  # a run of an older version: the bound shown now includes the retry
            from .run_progress import extend_plan,progress_from_events,visited_scene_ids
            try:
                events=self.repo.list_run_events(id,types=PROGRESS_EVENTS)
                progress=progress_from_events(run,events)
                if progress is not None:
                    run.planned_telemetry=extend_plan(run.planned_telemetry,progress,result,visited_scene_ids(events))
            except Exception:  # progress is advisory: a broken computation keeps the plan and never strands the resume
                logging.getLogger(__name__).exception('Не вдалося доповнити план запуску %s',id)
            run.state='queued'
            run.error=None
            self.repo.requeue_run(run)
            self.event(id,'state',{'state':run.state})
            self.condition.notify_all()
            return run

    def continue_after_acceptance(
        self,
        id: str,
        version_id: str,
        expected_cursor: int,
        expected_scene_revision: int,
        acceptance_id: str | None = None,
    ) -> Run:
        from .readiness import after_acceptance_preview
        with self.condition:
            run=self.get_run(id)
            if run.request.draft_chain is not None:
                from .draft_chain import CONTINUE_INSTEAD
                raise ValueError(CONTINUE_INSTEAD)
            if run.state not in {'alternative','needs_review'} or run.cursor!=expected_cursor:
                raise RevisionConflict('Стан або етап запуску змінено')
            result=after_acceptance_preview(self.repo,run)
            if result is not None and not result['ready']:
                raise ValueError(result['reason'])
            current=self.repo.continue_after_acceptance(
                id,
                version_id,
                expected_cursor,
                expected_scene_revision,
                acceptance_id
            )
            self.condition.notify_all()
            return current

    def recover_interrupted(self) -> list[Run]:
        recovered=[]
        with self.condition:
            for run in self.list_runs():
                if run.request.mode=='impact' and run.state not in {'completed','failed','cancelled'}:
                    # R28-REMOVED: nothing can continue an old impact run, and the workspace no longer shows it.
                    run.state='cancelled'
                    run.error=IMPACT_REMOVED
                    self._save(run)
                    self.event(run.id,'state',{'state':run.state})
                    recovered.append(run)
                elif run.request.mode=='memory_carry' and run.state=='cancellation_requested':
                    # MEMORY-CARRY: the author asked to stop it; an interrupted carry would keep its scenes pending.
                    run.state='cancelled'
                    self._save(run)
                    self.event(run.id,'state',{'state':run.state})
                    recovered.append(run)
                elif run.request.mode=='memory_carry' and run.state in {'running','pause_requested','queued'}:
                    # MEMORY-CARRY: a model-free carry has nothing to repeat at a cost; it continues after a restart, so
                    # its scenes stay pending instead of silently diverging (Ruling, R-44 PR 2b Task 3).
                    if run.state!='queued':
                        run.state='queued'
                        self._save(run)
                        self.event(run.id,'state',{'state':run.state})
                    recovered.append(run)
                elif run.state in {'running','cancellation_requested','pause_requested','queued'}:
                    run.state='interrupted'
                    run.error='Попередню сесію перервано. Автоматичного повтору запитів немає.'
                    self._save(run)
                    self.event(run.id,'state',{'state':run.state})
                    recovered.append(run)
            self.repo.recover_running_attempts()
            self.repo.close_accepted_runs()  # RUN-ACCEPT-CLOSE: results accepted before the fix no longer hold runs open
        return recovered

    def start(self) -> None:
        self.lock.__enter__()  # Lock before recovery can touch another process's runs.
        try:
            self.recover_interrupted()
            self.shutdown.clear()
            self.thread=threading.Thread(target=self._loop,name='storygen-worker',daemon=True)
            self.thread.start()
        except BaseException:
            self.lock.__exit__()
            raise

    def stop(self) -> None:
        self.shutdown.set()
        self.cancel_event.set()
        with self.condition:
            self.condition.notify_all()
        if self.thread:
            self.thread.join(timeout=5)

    def _loop(self) -> None:
        try:
            while not self.shutdown.is_set():
                with self.condition:
                    queued=next((r for r in self.list_runs() if r.state=='queued'),None)
                    if queued is None:
                        self.condition.wait(timeout=.5)
                        continue
                    self.active_id=queued.id
                    self.cancel_event.clear()
                    queued.state='running'
                    self._save(queued)
                    self.event(queued.id,'state',{'state':'running'})
                try:
                    # PERF-001: lineage memo for this run only (content-keyed, bounded); never shared with requests.
                    with lineage_scope():
                        self._execute(queued.id)
                except Exception as exc:
                    with self.condition:
                        run=self.get_run(queued.id)
                        run.state='cancelled' if self.cancel_event.is_set() else 'failed'
                        run.error=self._failure_message(run,exc)
                        self._save(run)
                        self.event(run.id,'state',{'state':run.state,'error':run.error})
                finally:
                    try:
                        if queued.request.draft_chain is not None:  # DRAFT-CHAIN: before the run stops being the active one
                            from .draft_chain import advance
                            self._keep_closed_step(queued.id)
                            advance(self,queued.id)
                    finally:
                        with self.condition:
                            self.active_id=None
        finally:
            self.lock.__exit__()

    def _keep_closed_step(self,id):
        """DRAFT-CHAIN: a step stopped by closing the program can go on after the next start."""
        from .draft_chain import CLOSED,state_after_close
        with self.condition:
            run=self.get_run(id)
            if run.state not in {'cancelled','interrupted'}:return
            state=state_after_close(self,run) if run.state=='cancelled' else run.state
            if state=='cancelled':return
            run.state=state
            run.error=CLOSED if state=='interrupted' else None
            self._save(run)
            self.event(id,'state',{'state':run.state,'error':run.error})

    def _failure_message(self,run,exc):
        from ..providers.policy import ModelPolicyBlocked
        from ..writing_mode import AuthorWritesBlocked
        from ..memory.reuse import EditorApprovalChanged
        if isinstance(exc,EditorApprovalChanged):return str(exc)  # EDITOR-CARRY: no call was made, a granted retry neither
        task=run.tasks[run.cursor] if run.cursor<len(run.tasks) else None
        # Spec §2: the retry this call granted raised; a target that spent its retry earlier keeps the plain text.
        failed_retry=(run.state=='failed' and self.retrying==run.cursor and task is not None
                      and (task.get('scene_id') or 'prepare') in run.auto_retried)
        if isinstance(exc,(ContextOverflow,ModelPolicyBlocked,AuthorWritesBlocked)):  # MODEL-003/MODEL-004: the author sees why the call is blocked.
            return retry_failed_text(str(exc)) if failed_retry else str(exc)
        if task and task.get('stage') in {'publication_suggest','timeline_summary'}:
            attempts=self.repo.list_attempts(run.story_id,run.id)
            if attempts:return attempts[-1].error
            return str(exc) if isinstance(exc,ValueError) else 'Технічна помилка пропозиції; автоматичного повтору немає.'
        if not task or task.get('stage')!='evaluate':
            message='Етап зупинено. Перевірте контекст, конфігурацію й збережені спроби; автоматичного повтору немає.'
            return retry_failed_text(message) if failed_retry else message

        # The evaluator normally converts provider failures into a structured outcome.
        # This path is for unexpected exceptions that escaped that boundary.
        from ..evaluation.failures import safe_message
        from ..providers.secrets import resolve_key

        attempt=None
        try:
            attempts=self.repo.list_attempts(run.story_id,run.id)
            matching=[a for a in attempts if a.stage=='evaluate'
                and a.scene_id==task.get('scene_id')
                and a.context.get('run_cursor',run.cursor)==run.cursor]
            attempt=matching[-1] if matching else None
        except Exception:
            pass
        secret=None
        documents=[]
        try:
            from ..evaluation.story_adapter import get_evaluation_settings
            config=get_evaluation_settings(self.repo,run.story_id).config
            if config.provider in CLOUD_PROVIDERS:
                secret=resolve_key(config.api_key_env)
        except Exception:
            pass
        if attempt:
            documents=[d['text'] for d in attempt.context.get('case',{}).get('documents',[])
                if isinstance(d,dict) and isinstance(d.get('text'),str)]
        frozen_secret=None
        if attempt:
            frozen_config=attempt.context.get('config',{})
            key_env=frozen_config.get('api_key_env') if isinstance(frozen_config,dict) else None
            if isinstance(key_env,str):
                frozen_secret=resolve_key(key_env)
        diagnostic=safe_message(str(exc),secret,documents,secrets=(frozen_secret,))
        detail=f'{type(exc).__name__}: {diagnostic}' if diagnostic else type(exc).__name__
        message=f'Помилка оцінювача — {detail}. Автоматичного повтору немає.'
        if attempt and attempt.state=='running':
            attempt.state='failed'
            attempt.error=message
            try:
                self.repo.save_attempt(attempt)
            except Exception:
                pass
        return message

    def _execute(self, id: str) -> None:
        self.retrying=None  # every run, resumed ones too, starts without a granted retry (spec §2)
        if self.get_run(id).request.mode=='impact':
            raise ValueError(IMPACT_REMOVED)
        if self.get_run(id).request.mode=='edit_loop':
            from .editor_loop import execute
            return execute(self,id)
        if self.get_run(id).request.mode=='memory_carry':
            from .memory_carry import execute
            return execute(self,id)
        if self.get_run(id).request.mode=='audit':
            from .audit_run import execute
            return execute(self,id)
        if self.get_run(id).request.mode=='character_extract':
            from .extract_run import execute
            return execute(self,id)
        if self.get_run(id).request.mode=='memory_entities':
            from .entities_run import execute
            return execute(self,id)
        if self.get_run(id).request.mode=='memory_facts':
            from .facts_run import execute
            return execute(self,id)
        if self.get_run(id).request.mode=='fact_check':
            from .fact_check_run import execute
            return execute(self,id)
        if self.get_run(id).request.mode=='literary':
            from .literary_run import execute
            return execute(self,id)
        if self.get_run(id).request.mode in SETTING_MODES:
            return execute_setting_run(self,id)
        while True:
            with self.condition:
                run=self.get_run(id)
                if self.cancel_event.is_set():
                    run.state='cancelled'
                    self._save(run)
                    self.event(id,'state',{'state':run.state})
                    return
                # DRAFT-CHAIN: a finished step has nothing to pause; the chain stops before the next one.
                if run.state=='pause_requested' and (run.request.draft_chain is None or run.cursor<len(run.tasks)):
                    run.state='paused'
                    self._save(run)
                    self.event(id,'state',{'state':run.state})
                    return
                if run.request.draft_chain is not None and run.cursor<len(run.tasks):
                    from .draft_chain import step_refusal
                    refusal=step_refusal(self.repo,run,begun=bool(run.auto_retried))
                    if refusal is not None:
                        run.state,run.error='failed',refusal
                        self._save(run)
                        self.event(id,'state',{'state':run.state,'error':run.error})
                        return
                if run.cursor>=len(run.tasks):
                    run.state='completed'
                    self._save(run)
                    self.event(id,'state',{'state':run.state})
                    return
                task=run.tasks[run.cursor]
            scene_id,stage=task['scene_id'],task['stage']
            if stage in {'brief','draft'} and run.request.mode in {'scene','remaining'}:  # a resume may start at the draft
                decision=self._outline_batch(id,scene_id)
                if decision in {'skip','requested'}:continue
                if decision!='run':return
            if task.get('editor_loop'):
                from .editor_loop import execute
                execute(self,id)
                if self.get_run(id).state=='running':
                    continue
                return
            if stage=='evaluate':
                self._evaluate(run)
                if self.get_run(id).state=='running':
                    continue
                return
            if stage in {'place_setting','place_compare'}:
                self._place_setting(run,scene_id,stage)
                continue  # never stops the run: a cancel or pause is taken at the top of the loop
            if stage in {'classify','publication_suggest','rewrite','timeline_summary'}:
                if stage=='rewrite':
                    from .assisted_writing import build_rewrite_context
                    context=build_rewrite_context(self.repo,run.request)
                elif stage=='publication_suggest':
                    from .publication_metadata import build_publication_context
                    context=build_publication_context(self.repo,run.story_id,run.request.expected_selection,True)
                elif stage=='timeline_summary':
                    from .timeline_summary import build_summary_context
                    context=build_summary_context(self.repo,run.story_id,run.request.summary_block_key)
                else:
                    from .edit_classification import build_classification_context
                    context=build_classification_context(self.repo,run.request)
                role=context.settings
                self.event(
                    id,
                    'stage_started',
                    {'stage':stage,'scene_id':scene_id,'model':role.provider.model,'provider':role.provider.provider,'estimated_tokens':context.estimated_tokens,'streaming':streams(stage,role,context)}
                )
                attempt=execute_stage(
                    self.repo,
                    scene_id,
                    stage,
                    context,
                    self.gateway_factory(role.provider),
                    self.cancel_event,
                    lambda text:self.event(id,'delta',{'text':text,'stage':stage,'scene_id':scene_id}),
                    id,
                    task_cursor=run.cursor
                )
                with self.condition:
                    current=self.get_run(id)
                    current.state='cancelled' if stage in {'publication_suggest','rewrite','timeline_summary'} and (self.cancel_event.is_set() or current.state in {'cancellation_requested','cancelled'}) else attempt.state
                    current.error=attempt.error
                    warnings=attempt.context.get('publication_warnings',[])+attempt.context.get('broken_text_warnings',[])+attempt.context.get('model_retirement_warnings',[])
                    if warnings:
                        current.warning=merge_warnings(current.warning,warnings)
                        self.event(id,'context_warning',{'warnings':warnings,'stage':stage,'scene_id':None})
                    if attempt.state=='completed':
                        current.cursor+=1
                    self._save(current)
                    self.event(
                        id,
                        'stage_finished',
                        {'attempt_id':attempt.id,'state':attempt.state,'usage':attempt.usage,'finish_reason':attempt.finish_reason}
                    )
                    self.event(id,'state',{'state':current.state,'error':current.error})
                return
            roles=get_role_settings(self.repo,run.story_id)
            if STAGE_ROLES[stage] not in roles:
                raise ValueError('Роль не налаштовано')
            role=roles[STAGE_ROLES[stage]]
            if stage=='prepare':
                view=self.repo.context_view(run.story_id)
                story=view.get_story(run.story_id)
                from .prepare_sources import prepare_sources
                sources=prepare_sources(view,story)
                context=make_context(
                    view,
                    story,
                    None,
                    stage,
                    role,
                    [f'ДЖЕРЕЛО [version_id={v.id}]\n'+view.read_text(v.id) for v in sources],
                    [v.id for v in sources]
                )
            else:
                from ..memory.previous import MergeRequired
                try:
                    context=build_context(self.repo,scene_id,stage,role,fix_request=run.request if stage=='brief' and run.request.fix_verdict_id is not None else None,memory_approval=run.request.memory_approval if stage in {'memory','edit'} else None,draft_variant=run.request.draft_variant if stage=='draft' else None)
                except MergeRequired as exc:
                    # MEMORY-MERGE-S02: stop before the scene, like a core review stop; the author confirms the merge.
                    with self.condition:
                        current=self.get_run(id)
                        current.state='needs_review'
                        current.error=str(exc)
                        self._save(current)
                        self.event(id,'state',{'state':current.state,'error':current.error,'merge_key':exc.merge_key,'scene_id':scene_id})
                    return
                # Reuse only the selected completed stage with exactly matching source/config input.
                scene=self.repo.get_scene(scene_id)
                head={'brief':'brief','draft':'draft','edit':'prose','memory':'memory'}[stage]
                selected=scene.heads.get(head)
                reuse=None
                if run.request.mode!='stage' and selected and not self.repo.get_version(selected).stale:
                    reuse=next(
                        (
                            a for a in reversed(self.repo.list_attempts(run.story_id))
                            if a.result_version_id == selected
                            and a.state == 'completed'
                            and a.context['fingerprint'] == context.fingerprint
                        ),
                        None
                    )
                    if stage=='brief' and not any(a.result_version_id==selected for a in self.repo.list_attempts(run.story_id)):
                        # An explicitly saved/accepted author brief is authoritative until a dependency changes.
                        with self.condition:
                            current=self.get_run(id)
                            current.cursor+=1
                            self._save(current)
                            self.event(
                                id,
                                'reused',
                                {'version_id':selected,'stage':stage,'scene_id':scene_id,'author_version':True}
                            )
                        continue
                if reuse:
                    with self.condition:
                        current=self.get_run(id)
                        current.cursor+=1
                        self._save(current)
                        self.event(id,'reused',{'attempt_id':reuse.id,'stage':stage,'scene_id':scene_id})
                    continue
            if context.context_warnings:
                with self.condition:
                    current=self.get_run(id)
                    current.warning=merge_warnings(current.warning,context.context_warnings)
                    self._save(current)
                    self.event(
                        id,
                        'context_warning',
                        {'warnings':context.context_warnings,'stage':stage,'scene_id':scene_id}
                    )
            self.event(
                id,
                'stage_started',
                {'stage':stage,'scene_id':scene_id,'model':context.settings.provider.model,'provider':context.settings.provider.provider,'estimated_tokens':context.estimated_tokens,'streaming':streams(stage,context.settings,context)}
            )
            attempt=execute_stage(
                self.repo,
                scene_id,
                stage,
                context,
                self.gateway_factory(context.settings.provider),
                self.cancel_event,
                lambda text:self.event(id,'delta',{'text':text,'stage':stage,'scene_id':scene_id}),
                id,
                task_cursor=run.cursor
            )
            if attempt.state!='failed':
                self.retrying=None  # the granted retry did not fail: a save or event that raises before the next cursor is no failed retry
            with self.condition:
                current=self.get_run(id)
                warnings=attempt.context.get('memory_warnings',[])+attempt.context.get('editor_warnings',[])+attempt.context.get('planner_warnings',[])+attempt.context.get('broken_text_warnings',[])+attempt.context.get('model_retirement_warnings',[])
                if warnings:
                    current.warning=merge_warnings(current.warning,warnings)
                    self._save(current)
                    self.event(id,'context_warning',{'warnings':warnings,'stage':stage,'scene_id':scene_id})
                self.event(
                    id,
                    'stage_finished',
                    {'attempt_id':attempt.id,'state':attempt.state,'usage':attempt.usage,'finish_reason':attempt.finish_reason}
                )
                key=scene_id or 'prepare'
                wait=(attempt.state!='completed' and _retryable(attempt) and key not in current.auto_retried
                      and current.state not in {'pause_requested','cancellation_requested'} and not self.cancel_event.is_set())
                if wait:
                    self.event(id,'auto_retry_wait',{'scene_id':scene_id,'stage':stage,'attempt_id':attempt.id,'wait_s':self.retry_wait_s})
                elif attempt.state!='completed':
                    current.state=attempt.state
                    # Spec §2: only a retry that ends `failed` says so; a cancelled, review or alternative stop keeps its
                    # own text, and a target that spent its retry earlier stops as before.
                    failed_retry=attempt.state=='failed' and self.retrying==current.cursor and key in current.auto_retried
                    current.error=retry_failed_text(attempt.error) if failed_retry else attempt.error
                    self._save(current)
                    self.event(id,'state',{'state':current.state,'error':current.error})
                    return
            if wait:
                if self._retry_wait(id):
                    continue  # a pause or cancel came first: the top of the loop takes it; the retry is not spent
                with self.condition:
                    current=self.get_run(id)
                    if self.cancel_event.is_set() or current.state in {'pause_requested','cancellation_requested'}:
                        continue
                    current.auto_retried.append(key)
                    self._save(current)
                    self.event(id,'auto_retry',{'scene_id':scene_id,'stage':stage})
                    self.retrying=current.cursor
                continue  # the same task again, with a fresh context and a new attempt
            with self.condition:
                current=self.get_run(id)
                current.cursor+=1
                if self.cancel_event.is_set():
                    current.state='cancellation_requested'
                elif current.state=='pause_requested' or stage in current.request.pause_after:
                    current.state='pause_requested'
                self._save(current)

    def _retry_wait(self, id: str) -> bool:
        """Waits `retry_wait_s` outside the lock in slices of 0.5 s; True when a cancel or a pause came first (spec §2:
        `pause()` only writes the state, so every slice reads it)."""
        deadline=time.monotonic()+self.retry_wait_s
        while True:
            if self.cancel_event.is_set() or self.get_run(id).state in {'pause_requested','cancellation_requested'}:
                return True
            left=deadline-time.monotonic()
            if left<=0:
                return False
            self.cancel_event.wait(min(.5,left))

    def _place_setting(self, run: Run, scene_id: str, stage: str) -> None:
        """LOCATION-ENTRIES (design §4.1): the stable setting of the scene's places after its memory (`run_place_setting`),
        and its comparison with what is in force there (`stage` `place_compare`, S16).
        A skipped scene's reason is written onto the task. Every failure (context, provider, schema, budget) keeps the
        scene's memory, leaves the attempt failed and the run goes on with the error as its warning, as for the evaluation
        after memory; a stale answer is a completed attempt. A cancel during the call leaves the cursor for the loop."""
        # LOCATION-ENTRIES-S16: a scene whose setting was not written now gave nothing new; what waits there from before is
        # compared only by the separate run, with its own consent.
        before=run.tasks[run.cursor-1] if stage=='place_compare' and run.cursor else {}
        unwritten=before.get('skipped') if before.get('stage')=='place_setting' else None
        outcome=SettingOutcome(skipped=unwritten) if unwritten else run_place_setting(self,run,scene_id,stage)
        if outcome.cancelled:
            return  # the cursor stays: the loop cancels the run
        if outcome.skipped is not None:
            with self.condition:
                current=self.get_run(run.id)
                current.tasks[current.cursor]['skipped']=outcome.skipped
                current.cursor+=1
                self._save(current)
                self.event(run.id,'reused',{'stage':stage,'scene_id':scene_id,'skipped':outcome.skipped})
            return
        with self.condition:
            current=self.get_run(run.id)
            self._setting_warnings(current,scene_id,[*outcome.warnings,*([outcome.error] if outcome.error else [])],stage)
            current.cursor+=1
            if self.cancel_event.is_set():
                current.state='cancellation_requested'
            self._save(current)

    def _setting_warnings(self, current: Run, scene_id: str, lines: list[str], stage: str) -> None:
        """The scene's `place_setting` or `place_compare` warnings go into the run's warning and a `context_warning` event (not saved here)."""
        lines=[line for text in lines for line in text.splitlines() if line]
        if lines:
            current.warning=merge_warnings(current.warning,lines)
            self.event(current.id,'context_warning',{'warnings':lines,'stage':stage,'scene_id':scene_id})

    def _evaluate(self, run: Run) -> None:
        from ..evaluation.story_adapter import execute_evaluation, runtime_evaluation_settings
        if runtime_evaluation_settings(self.repo,run.story_id).policy=='off':
            with self.condition:
                current=self.get_run(run.id)
                current.cursor+=1
                self._save(current)
                self.event(run.id,'evaluation_skipped',{'reason':'Оцінювач вимкнено'})
            return
        task=run.tasks[run.cursor]
        if task.get('evaluation_mode')=='edit_pair':
            from ..evaluation.story_adapter import ENGLISH_NOT_EVALUATED, evaluated_scenes
            view=self.repo.context_view(run.story_id)
            if not evaluated_scenes(view,view.get_story(run.story_id),view.list_scenes(run.story_id),task['scene_id']):
                # STORY-LANGUAGE-S06: automatic evaluation is skipped, not failed, when the scene became English after queueing.
                with self.condition:
                    current=self.get_run(run.id)
                    current.cursor+=1
                    self._save(current)
                    self.event(run.id,'evaluation_skipped',{'scene_id':task['scene_id'],'reason':ENGLISH_NOT_EVALUATED})
                return
        execute_evaluation(self,run)


# LOCATION-ENTRIES (design §4.1): the failures of a `place_setting` call that belong to its scene — the answer (schema,
# empty, cut, degenerate), a refusal through the content and a model policy block over the scene's rating. Any other
# failure of the call (the provider, the network, the budget, the configuration) is not the scene's: the separate run stops on it.
SCENE_SETTING_FAILURES=frozenset({'protocol','empty_output','output_limit','degenerate_output','refusal_content',
                                  'refusal_unknown','model_policy'})
SETTING_NOT_RECORDED='Обстановку місць не записано'
SETTING_MODES=frozenset({'place_setting','place_compare'})  # the separate runs over the location cards (`execute_setting_run`)


class SettingOutcome(NamedTuple):
    """What one `place_setting` of a scene did. `skipped`: the `setting_skip` reason, no call was made. `warnings` and
    `error`: lines «Сцена «<назва>»: <текст>» (the stage's warnings, and the failure). `stop`: the failure is not the
    scene's (provider, network, budget). `cancelled`: a cancel interrupted the call, the scene is not handled."""
    skipped: str | None = None
    warnings: tuple[str, ...] = ()
    error: str | None = None
    stop: bool = False
    cancelled: bool = False


def _scene_lines(repo, scene_id: str, texts: list[str]) -> list[str]:
    """The stage's warnings name their scene, as the other scene warnings do («Сцена «<назва>»: <текст>»); the UI
    translates the text after the title through the catalog (`place_setting.server.scene_warning`)."""
    try:title=repo.get_scene(scene_id).title
    except KeyError:title=None
    if title is None:return [line for text in texts for line in text.splitlines() if line]
    return [f'Сцена «{title}»: {line}' for text in texts for line in text.splitlines() if line]


def run_place_setting(coordinator, run: Run, scene_id: str, stage: str = 'place_setting') -> SettingOutcome:
    """LOCATION-ENTRIES (design §4.1): the `place_setting` of one scene — the one implementation for the memory pipeline
    and the separate `place_setting` run. A scene `setting_skip` names is skipped with no model call (the caller saves its
    progress, then emits the `reused` event with the reason); a scene with a key skipped for `no_places`, `flashback` or `bible` first loses its traces
    (`clear_scene_setting`). Nothing of the run is saved here: the caller moves its cursor or its pending list.
    `stage` `place_compare` (S16) is one request of the scene's comparison, with the skips of `compare_skip`; it clears
    nothing."""
    from ..billing.models import BudgetError
    from ..storage.location_setting import (SKIP_BIBLE, SKIP_FLASHBACK, SKIP_NO_PLACES, SceneGone, clear_scene_setting,
                                            setting_skip)
    from ..storage.place_compare import compare_skip
    from .compare_context import COMPARE_GONE, COMPARE_NOT_RECORDED
    from .setting_context import SCENE_GONE
    comparing=stage=='place_compare'
    gone,not_recorded=(COMPARE_GONE,COMPARE_NOT_RECORDED) if comparing else (SCENE_GONE,SETTING_NOT_RECORDED)
    repo=coordinator.repo
    id=run.id
    error=None
    attempt=None
    reason=None
    stop=False
    try:
        view=repo.context_view(run.story_id)
        try:
            scene=view.get_scene(scene_id)
        except KeyError:
            raise ValueError(gone) from None
        reason=(compare_skip if comparing else setting_skip)(view,view.get_story(run.story_id),scene)
        if not comparing and reason in (SKIP_NO_PLACES,SKIP_FLASHBACK,SKIP_BIBLE) and scene.place_setting_key is not None:
            try:
                clear_scene_setting(repo,run.story_id,scene_id)
            except SceneGone:
                raise ValueError(gone) from None
        if reason is None:
            roles=get_role_settings(repo,run.story_id)
            if 'memory' not in roles:
                raise ValueError('Роль не налаштовано')
            context=build_context(repo,scene_id,stage,roles['memory'],view=view)
    except ValueError as exc:  # a trashed scene, ContextOverflow, the rating guard, an unset role
        error=str(exc)
    except Exception:  # an unreadable prose file or card: the scene's memory stays and the run goes on
        logging.getLogger(__name__).exception('Контекст %s сцени %s запуску %s не зібрано',stage,scene_id,id)
        error=not_recorded
    if reason is not None and error is None:
        return SettingOutcome(skipped=reason)  # the caller saves its progress, then emits the `reused` event
    if error is None:
        coordinator.event(
            id,
            'stage_started',
            {'stage':stage,'scene_id':scene_id,'model':context.settings.provider.model,'provider':context.settings.provider.provider,'estimated_tokens':context.estimated_tokens,'streaming':streams(stage,context.settings,context)}
        )
        def own_attempts():
            return [a.id for a in repo.list_attempts(run.story_id,id) if a.stage==stage and a.scene_id==scene_id]
        earlier=set(own_attempts())  # a resume may follow a failed attempt of this scene: its error is not this call's
        try:
            attempt=execute_stage(
                repo,
                scene_id,
                stage,
                context,
                coordinator.gateway_factory(context.settings.provider),
                coordinator.cancel_event,
                lambda text:coordinator.event(id,'delta',{'text':text,'stage':stage,'scene_id':scene_id}),
                id,
                task_cursor=run.cursor
            )
        except Exception as exc:
            if coordinator.cancel_event.is_set():
                return SettingOutcome(cancelled=True)
            if isinstance(exc,ValueError):  # ModelPolicyBlocked, a budget refusal and other refusals before the call
                error=str(exc)
                stop=isinstance(exc,BudgetError)
            else:  # a broken stream or provider saves its attempt failed with its error before the raise
                logging.getLogger(__name__).exception('Етап %s сцени %s запуску %s перервано',stage,scene_id,id)
                saved=[repo.get_attempt(a) for a in own_attempts() if a not in earlier]
                error=(saved[-1].error if saved else None) or not_recorded
                stop=True
    warnings=[]
    if attempt is not None:
        warnings=attempt.context.get('broken_text_warnings',[])+attempt.context.get('model_retirement_warnings',[])
        coordinator.event(
            id,
            'stage_finished',
            {'attempt_id':attempt.id,'state':attempt.state,'usage':attempt.usage,'finish_reason':attempt.finish_reason}
        )
        if attempt.state=='cancelled' and coordinator.cancel_event.is_set():
            return SettingOutcome(cancelled=True)
        if attempt.state!='completed':
            error=attempt.error or not_recorded
            stop=(attempt.context.get(f'{stage}_failure') or {}).get('category') not in SCENE_SETTING_FAILURES
    return SettingOutcome(warnings=tuple(_scene_lines(repo,scene_id,warnings)),
                          error='\n'.join(_scene_lines(repo,scene_id,[error])) if error is not None else None,stop=stop)


def execute_setting_run(coordinator, run_id: str) -> None:
    """LOCATION-ENTRIES (design §4.1 «Окремий запуск `place_setting`»): the `place_setting` of every scene pinned in the
    checkpoint when the run was queued (`pending`), in book order. Before each scene `setting_skip` is checked again: a
    scene that no longer takes the stage is skipped with no call. A scene's failure is a warning «Сцена «<назва>»: …» and
    the run goes on; a failure that is not the scene's (provider, network, budget) stops the run `failed` with the scene
    still pending, so a resume asks it again. A cancel or a pause is taken between scenes; a cancelled call leaves its
    scene pending. A scene whose setting was written is compared at once (`place_compare`, S16) with the scene pending no
    more: what stops the comparison leaves it to the separate `place_compare` run.
    That run (S16) goes the same way over its own pinned list, where a scene stands once for each call shown; a scene that
    failed is not asked for its other groups."""
    from .extract_run import _cancelling, _finish
    while True:
        with coordinator.condition:
            run=coordinator.get_run(run_id)
            if _cancelling(coordinator,run):
                return _finish(coordinator,run,'cancelled')
            if run.state in {'pause_requested','paused'}:
                return _finish(coordinator,run,'paused')
            pending=(run.checkpoint or {}).get('pending',[])
            if not pending:
                return _finish(coordinator,run,'completed')
        scene_id=pending[0]
        stage=run.request.mode
        outcome=run_place_setting(coordinator,run,scene_id,stage)
        with coordinator.condition:
            current=coordinator.get_run(run_id)
            if outcome.cancelled:
                return _finish(coordinator,current,'cancelled')
            if outcome.stop:
                coordinator._setting_warnings(current,scene_id,list(outcome.warnings),stage)
                return _finish(coordinator,current,'failed',outcome.error)
            coordinator._setting_warnings(current,scene_id,[*outcome.warnings,*([outcome.error] if outcome.error else [])],stage)
            left=current.checkpoint['pending'][1:]
            if outcome.error is not None:left=[id for id in left if id!=scene_id]
            current.checkpoint={**current.checkpoint,'pending':left}
            coordinator._save(current)
            if outcome.skipped is not None:
                coordinator.event(run_id,'reused',{'stage':stage,'scene_id':scene_id,'skipped':outcome.skipped})
        if stage=='place_compare' or outcome.skipped is not None or outcome.error is not None:continue
        compared=run_place_setting(coordinator,run,scene_id,'place_compare')
        with coordinator.condition:
            current=coordinator.get_run(run_id)
            if compared.cancelled:
                return _finish(coordinator,current,'cancelled')
            if compared.stop:
                coordinator._setting_warnings(current,scene_id,list(compared.warnings),'place_compare')
                return _finish(coordinator,current,'failed',compared.error)
            coordinator._setting_warnings(current,scene_id,[*compared.warnings,*([compared.error] if compared.error else [])],'place_compare')
            coordinator._save(current)
