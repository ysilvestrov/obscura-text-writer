import logging
import asyncio
import json
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import model_validator
from fastapi.responses import StreamingResponse

from ..domain import DomainModel
from ..run_models import run_summary
from ..storage.link_records import ProseApproval
from ..generation.worker import RunRequest, TERMINAL

router=APIRouter()


class Enqueue(DomainModel):
    request_id: str
    request: RunRequest


class EnqueueRun(Enqueue):
    prose_approval: ProseApproval | None = None  # VALID-LINKS-S16: beside the request, so the stored run keeps its format


class Resume(DomainModel):
    repeat_interrupted: bool = False


class Prepare(DomainModel):
    request_id: str


def public_run(run) -> dict:
    """The run without the terms the author agreed to for a chain (DRAFT-CHAIN): they are the server's own record."""
    return run.model_dump(mode='json',exclude={'chain_executors'})


CARRY_INTERNAL='Перенос пам’яті запускається сам після нової пам’яті сцени; його не можна поставити в чергу вручну'


def _refuse_carry(run_request: RunRequest):
    # MEMORY-CARRY: only storage/carry_queue.py creates carry runs; a forged one (even cancelled) would change which
    # scenes count as pending, so the public API refuses it before the request_id replay.
    if run_request.mode=='memory_carry':
        raise HTTPException(422,CARRY_INTERNAL)


@router.post('/api/runs')
def enqueue(body: EnqueueRun,request: Request):
    _refuse_carry(body.request)
    from .bridge_marker import PROSE_OWNER_ONLY, BridgeForbidden, from_bridge, guard_bridge_run
    if body.prose_approval is not None and from_bridge(request):
        raise BridgeForbidden(PROSE_OWNER_ONLY)
    guard_bridge_run(request,body.request)
    if body.prose_approval is not None:
        if body.request.mode!='stage' or body.request.stage!='memory':
            from ..storage.link_decisions import PROSE_WITH_MEMORY
            raise HTTPException(422,PROSE_WITH_MEMORY)
    return request.app.state.coordinator.enqueue(body.request,body.request_id,origin='mcp' if from_bridge(request) else None,
                                                 prose_approval=body.prose_approval)


@router.post('/api/runs/cancel-request')
def cancel_request(body: Enqueue,request: Request):
    _refuse_carry(body.request)
    return request.app.state.coordinator.cancel_request(body.request,body.request_id)


@router.get('/api/stories/{story_id}/runs')
def story_runs(story_id: str,request: Request):
    return {'runs':[run_summary(run) for run in request.app.state.coordinator.list_runs(story_id)]}


@router.get('/api/stories/{story_id}/readiness')
def readiness(story_id: str,request: Request,scene_id: str | None = None,
              editor_source_head: Literal['draft','prose'] | None = None,editor_source_version_id: str | None = None,
              operation: Literal['prepare','brief','draft','edit','memory','scene','remaining','rebuild_memory','edit_loop','audit','audit_story'] | None = None,
              draft_variant: Literal['prose','outline'] | None = None,memory_until_scene_id: str | None = None,
              memory_written_range: bool = False):
    # SCENE-OUTLINE-S09: the variant applies to the draft operation only; ONBOARDING §5: the range to rebuild_memory only.
    if memory_written_range and memory_until_scene_id is not None:
        raise HTTPException(422,'Кінець діапазону задають або сценою, або готовою прозою, а не обома способами')
    from ..billing.stale_refresh import refresh_for_request
    refresh_for_request(request,story_id)
    return request.app.state.coordinator.readiness(story_id,scene_id,editor_source_head,editor_source_version_id,operation,draft_variant,
                                                   memory_until_scene_id,memory_written_range)


class AuditPreview(DomainModel):
    scope: Literal['scene','story']
    scene_id: str | None = None

    @model_validator(mode='after')
    def scene_matches_scope(self):
        if (self.scope=='scene')!=(self.scene_id is not None):
            raise ValueError('Перевірка сцени потребує scene_id, валідація книги — без нього')
        return self


@router.post('/api/stories/{story_id}/audit/preview')
def audit_preview(story_id: str,body: AuditPreview,request: Request):
    # Design §9: read-only; the readiness of the audit run with its plan fingerprint and upper bound on cost.
    from ..billing.stale_refresh import refresh_for_request
    refresh_for_request(request,story_id)
    operation='audit' if body.scope=='scene' else 'audit_story'
    return request.app.state.coordinator.readiness(story_id,body.scene_id,operation=operation)['operations'][operation]


@router.get('/api/stories/{story_id}/memory-build')
def memory_build(story_id: str,request: Request,until: str | None = None):
    # R-48 design §5: read-only; the scene «Побудувати пам'ять» starts from, how many scenes the run covers and whether
    # each of them has finished prose (`buildable`: the menu item is shown only then; owner, 25.11.2026).
    from ..generation.memory_build import memory_build_buildable, memory_build_target
    repo=request.app.state.coordinator.repo
    repo.get_story(story_id)
    view=repo.context_view(story_id)
    try:
        scene_id,count=memory_build_target(view,until_scene_id=until)  # ONBOARDING §5: the first chapters only
    except ValueError as error:
        raise HTTPException(400,str(error)) from error
    return {'scene_id':scene_id,'count':count,'buildable':memory_build_buildable(view,count,until)}


class CastInfer(DomainModel):
    expected_revision: int


@router.post('/api/stories/{story_id}/scene-cast/infer')
def infer_scene_cast(story_id: str,body: CastInfer,request: Request):
    # R-48 design §5.1: fills the cast of scenes without a participants line from the names in their prose, right before
    # «Побудувати пам'ять»; no model is called. 409 when the story changed since the author's preview.
    from ..domain import RevisionConflict
    from ..storage.scene_cast import CAST_CONFLICT, apply_cast, propose_cast, view_cards
    from .bridge_marker import guard_bridge_cast
    guard_bridge_cast(request,story_id)
    repo=request.app.state.coordinator.repo
    view=repo.context_view(story_id)
    if view.get_story(story_id).revision!=body.expected_revision:
        raise RevisionConflict(CAST_CONFLICT)
    changed=apply_cast(repo,story_id,propose_cast(view,view_cards(view)),body.expected_revision)
    return {'story':repo.get_story(story_id),'changed_scene_ids':changed}


@router.post('/api/stories/{story_id}/prepare')
def prepare(story_id: str,body: Prepare,request: Request):
    return request.app.state.coordinator.enqueue(RunRequest(story_id=story_id,mode='prepare'),body.request_id)


def _public_attempt(attempt):
    data=attempt.model_dump(exclude={'context'})
    # Only the app-written memory diagnostics leave the context: labels and codes, never model values.
    violations=attempt.context.get('memory_violations')
    if isinstance(violations,dict):data['memory_violations']=violations
    warnings=attempt.context.get('memory_warnings')
    if isinstance(warnings,list):data['memory_warnings']=warnings
    return data


@router.get('/api/runs/{id}')
def get_run(id: str,request: Request):
    worker=request.app.state.coordinator
    run=worker.get_run(id)
    attempts=worker.repo.list_attempts(run.story_id,run.id)
    # Exact manifests are server-side; only public metadata and output appear in the UI.
    public=[_public_attempt(a) for a in attempts]
    partial=worker.repo.files.read_partial(attempts[-1].partial_path) if attempts else ''
    from ..generation import run_progress as progress_module
    try:progress=progress_module.run_progress(worker.repo,run)
    except Exception:  # progress is advisory: a broken computation never fails the run's GET
        logging.getLogger(__name__).exception('Не вдалося обчислити прогрес запуску %s',run.id);progress=None
    from ..generation.draft_chain import chain_state
    chain=chain_state(worker,run)
    return {'run':public_run(run),'attempts':public,'partial':partial,'progress':progress,'auto_retry_pending':_auto_retry_pending(worker,run),
            **({'chain':chain} if chain is not None else {})}


# RUN-AUTO-RETRY: the events that start or end the wait before an automatic retry.
RETRY_WAIT_EVENTS=('auto_retry_wait','auto_retry','stage_started','state')


def _auto_retry_pending(worker,run) -> dict | None:
    """RUN-AUTO-RETRY: `{scene_id, stage}` while a running run waits for its automatic retry (its last event of
    RETRY_WAIT_EVENTS is `auto_retry_wait`), so a reloaded page or the chat does not read the failed attempt as a stop."""
    if run.state!='running':return None
    events=worker.repo.list_run_events(run.id,types=RETRY_WAIT_EVENTS)
    if not events or events[-1].type!='auto_retry_wait':return None
    return {'scene_id':events[-1].data.get('scene_id'),'stage':events[-1].data.get('stage')}


@router.get('/api/runs/{id}/readiness')
def run_readiness(id: str,request: Request):
    from ..billing.stale_refresh import refresh_for_request
    try:
        story_id=request.app.state.coordinator.get_run(id).story_id
    except Exception:  # the readiness below reports an unknown run itself
        story_id=None
    if story_id is not None:
        refresh_for_request(request,story_id)
    result=request.app.state.coordinator.run_readiness(id)
    following=_after_acceptance(request.app.state.coordinator,id)
    return result if following is None else {**result,'after_acceptance':following}


def _after_acceptance(worker,id: str) -> dict | None:
    """BUDGET-001: what «continue after the accepted stage» would run, for its consent dialog; None when the run does not
    wait for such a decision. Information only: a broken preview leaves the readiness without it."""
    from ..generation import readiness as previews
    try:
        run=worker.get_run(id)
        if run.state not in {'alternative','needs_review'} or run.cursor>=len(run.tasks):return None
        following=previews.after_acceptance_preview(worker.repo,run)
    except Exception:
        logging.getLogger(__name__).exception('Не вдалося переглянути продовження запуску %s',id)
        return None
    if following is None:return {'finished':True}
    return {'finished':False,**{key:following[key] for key in ('ready','calls','cost') if key in following}}


@router.post('/api/runs/{id}/pause')
def pause(id: str,request: Request):
    return public_run(request.app.state.coordinator.pause(id))


@router.post('/api/runs/{id}/cancel')
def cancel(id: str,request: Request):
    from .bridge_marker import guard_bridge_cancel
    guard_bridge_cancel(request,request.app.state.coordinator.get_run(id))
    return public_run(request.app.state.coordinator.cancel(id))


@router.post('/api/runs/{id}/resume')
def resume(id: str,body: Resume,request: Request):
    return request.app.state.coordinator.resume(id,body.repeat_interrupted)


@router.get('/api/runs/{id}/events')
async def events(id: str,request: Request,after: int = 0,once: bool = False):
    worker=request.app.state.coordinator
    worker.get_run(id)
    last=request.headers.get('last-event-id')
    try:
        cursor=max(after,int(last or 0))
    except ValueError:
        raise ValueError('Некоректний event ID') from None
    async def stream():
        nonlocal cursor
        while not await request.is_disconnected():
            for event in worker.list_events(id,cursor):
                cursor=event.seq
                yield f'id: {event.seq}\ndata: {event.model_dump_json()}\n\n'
            run=worker.get_run(id)
            # DRAFT-CHAIN: a finished step is still the active run while the next one is being queued
            if once or run.state in TERMINAL and not (run.request.draft_chain is not None and worker.active_id==id):
                return
            yield ': keepalive\n\n'
            await asyncio.sleep(.3)
    return StreamingResponse(stream(),media_type='text/event-stream',headers={'Cache-Control':'no-cache','X-Accel-Buffering':'no'})


class ContinueAccepted(DomainModel):
    version_id: str
    expected_cursor: int
    expected_scene_revision: int
    acceptance_id: str | None = None


@router.post('/api/runs/{id}/continue-after-acceptance')
def continue_after_acceptance(id: str,body: ContinueAccepted,request: Request):
    return request.app.state.coordinator.continue_after_acceptance(id,body.version_id,body.expected_cursor,body.expected_scene_revision,body.acceptance_id)
