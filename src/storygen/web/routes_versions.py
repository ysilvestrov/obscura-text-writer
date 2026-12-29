import difflib
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request

from ..domain import DomainModel, ExternalOrigin
from ..generation.dependencies import save_manual_draft, save_manual_prose, select_prose
from ..generation.worker import RunRequest
from ..memory.models import MemorySnapshot
from ..memory.service import memory_before, validate_memory
from ..memory.service import save_scene_memory
from ..generation.models import WritersBrief
from ..domain import RevisionConflict
from ..authoring.comments import CloseReason,CommentPayload
from pydantic import Field,model_validator

router=APIRouter()


class ProseChange(DomainModel):
    expected_revision: int
    text: str


class BriefChange(ProseChange):
    source_brief_id: str | None = None


class AuthorTextChange(ProseChange):
    content_format: Literal['plain','markdown'] | None = None


class ProseTextChange(AuthorTextChange):
    # SCENE-OUTLINE-S04: «take as prose» names the draft it took; an outline is refused. Old clients omit it.
    source_version_id: str | None = Field(default=None,max_length=64)


class DraftChange(AuthorTextChange):
    comment_set: CommentPayload | None = None
    closed_comments: dict[str,CloseReason] = Field(default_factory=dict,max_length=100)  # why the author removed a comment
    external_origin: ExternalOrigin | None = None
    expected_context_fingerprint: str | None = Field(default=None,pattern=r'^[0-9a-f]{64}$')
    expected_comments_revision: int | None = Field(default=None,ge=0)
    expected_source_version_id: str | None = None
    # MCP-BRIDGE (#108): the draft head the external client read with get_scene_text; null — there was no draft.
    expected_draft_version_id: str | None = Field(default=None,max_length=64)
    # SCENE-OUTLINE: a restore from history takes the outline marker of the restored version.
    restored_from_version_id: str | None = Field(default=None,max_length=64)

    @model_validator(mode='after')
    def notes_cas(self):
        if self.comment_set is not None and (self.expected_comments_revision is None or 'expected_source_version_id' not in self.model_fields_set):
            raise ValueError('Коментарі потребують ревізії та джерела')
        if self.comment_set is None and (self.expected_comments_revision is not None or self.expected_source_version_id is not None or self.closed_comments):
            raise ValueError('Немає набору коментарів')
        if self.comment_set is not None and (self.external_origin is not None or self.expected_context_fingerprint is not None):
            raise ValueError('Чернетка із зовнішнього клієнта не зберігається разом із коментарями')
        if 'expected_draft_version_id' in self.model_fields_set and self.external_origin is None:
            raise ValueError('Ідентифікатор прочитаної чернетки передає лише зовнішній клієнт')
        return self


class Selection(DomainModel):
    expected_revision: int
    version_id: str


class CopyeditSelection(DomainModel):
    expected_revision: int
    proposal_fingerprint: str
    selected_indices: list[int]
    # EDIT-SENTENCE-GROUPS-S05: smallest edit indices of the groups the author split; [] keeps whole groups only.
    split_groups: list[int] = []
    # EDIT-SENTENCE-GROUPS-S06: the author's own sentence for a group, keyed by its smallest edit index.
    author_variants: dict[str, str] = {}


class ClassifyProposal(DomainModel):
    request_id: str
    proposal_fingerprint: str
    budget_limit_usd: str | None = None


@router.post('/api/scenes/{scene_id}/copyedits/{attempt_id}/classify')
def classify_copyedits(scene_id: str,attempt_id: str,body: ClassifyProposal,request: Request):
    scene=request.app.state.repo.get_scene(scene_id)
    return request.app.state.coordinator.enqueue(RunRequest(story_id=scene.story_id,scene_id=scene_id,mode='classify',proposal_attempt_id=attempt_id,proposal_fingerprint=body.proposal_fingerprint,budget_limit_usd=body.budget_limit_usd),body.request_id)


@router.post('/api/scenes/{scene_id}/copyedits/{attempt_id}/selection-preview')
def preview_copyedit_selection(scene_id: str,attempt_id: str,body: CopyeditSelection,request: Request):
    from ..generation.copyedit_review import selection_preview
    return selection_preview(request.app.state.repo,scene_id,attempt_id,body.selected_indices,body.expected_revision,body.proposal_fingerprint,body.split_groups,body.author_variants)


@router.get('/api/scenes/{scene_id}/copyedits/{attempt_id}')
def preview_copyedits(scene_id: str,attempt_id: str,request: Request):
    from ..generation.copyedit_review import copyedit_preview
    return copyedit_preview(request.app.state.repo,scene_id,attempt_id)


@router.post('/api/scenes/{scene_id}/copyedits/{attempt_id}')
def apply_copyedit_selection(scene_id: str,attempt_id: str,body: CopyeditSelection,request: Request):
    from ..generation.copyedit_review import select_copyedits
    from .bridge_marker import refuse_model_proposal
    refuse_model_proposal(request.app.state.repo,attempt_id)
    from .routes_runs import public_run
    result=select_copyedits(request.app.state.repo,scene_id,attempt_id,body.selected_indices,body.expected_revision,body.proposal_fingerprint,body.split_groups,body.author_variants)
    return {**result,'run':public_run(result['run'])} if 'run' in result else result


@router.get('/api/scenes/{scene_id}/copyedits')
def list_copyedit_proposals(scene_id: str,request: Request):
    repo=request.app.state.repo
    # Only the scene's story and its active state are needed: no context view for an attempt list.
    story_id=repo.active_scene_story_id(scene_id)
    return {'attempts':[{'id':a.id,'created_at':a.created_at,'state':a.state,'source':'editor_import' if a.context.get('editor_import') else None} for a in repo.list_attempts(story_id,scene_id=scene_id,context_key='copyedit_proposal')
                        if a.context.get('copyedit_proposal') and a.state in {'completed','needs_review','alternative'}]}


class Rebuild(DomainModel):
    request_id: str


@router.get('/api/scenes/{scene_id}/versions')
def versions(scene_id: str,request: Request):
    repo=request.app.state.repo
    # One SQL snapshot per request: the scene, its versions and the acceptance journal come from one view.
    view=repo.scene_view(scene_id)
    scene=repo.get_scene(scene_id,view=view)
    from ..generation.draft_chain import auto_accepted
    from ..storage.brief_fix import pending_brief_fix
    return {'scene':scene,'versions':repo.list_versions(scene.story_id,scene_id,view=view),'acceptances':view.list_acceptances(scene.story_id),
            'pending_brief_fix':pending_brief_fix(repo,scene_id),'auto_accepted':auto_accepted(repo,scene.story_id,scene_id)}


@router.get('/api/versions/compare')
def compare(left: str,right: str,request: Request):
    repo=request.app.state.repo
    if repo.get_version(left).story_id!=repo.get_version(right).story_id:
        raise ValueError('Оберіть версії одного твору')
    a,b=repo.read_text(left),repo.read_text(right)
    return {'left':a,'right':b,'diff':'\n'.join(difflib.unified_diff(a.splitlines(),b.splitlines(),fromfile=left,tofile=right,lineterm=''))}


@router.get('/api/versions/{id}')
def version(id: str,request: Request):
    repo=request.app.state.repo
    return {'version':repo.get_version(id),'text':repo.read_text(id)}


@router.get('/api/versions/{id}/language-warnings')
def check_language(id: str,request: Request):
    from ..generation.language import language_warnings, language_suite_hash, scene_prose_language
    repo=request.app.state.repo
    ref=repo.get_version(id)
    if ref.kind not in {'draft','edited','manual'} or not ref.scene_id:
        raise ValueError('Мовна перевірка доступна лише для збереженої чернетки або прози')
    return {'version_id':ref.id,'sha256':ref.sha256,'stale':ref.stale,'suite_hash':language_suite_hash(),'warnings':language_warnings(repo.read_text(id),scene_prose_language(repo,ref.scene_id))}


@router.post('/api/scenes/{scene_id}/prose')
def prose(scene_id: str,body: ProseTextChange,request: Request):
    if body.source_version_id:
        from ..storage.outline import OUTLINE_NOT_PROSE,is_outline
        if is_outline(request.app.state.repo.get_version(body.source_version_id)):
            raise HTTPException(status_code=422,detail=OUTLINE_NOT_PROSE)
    ref=save_manual_prose(request.app.state.repo,scene_id,body.text,body.expected_revision,body.content_format)
    return {'version':ref,'scene':request.app.state.repo.get_scene(scene_id)}


@router.get('/api/scenes/{scene_id}/writing-context')
def scene_writing_context(scene_id: str,request: Request):
    """MCP-BRIDGE: plan, brief, participant cards and preceding memory as the draft stage sees them, plus the context fingerprint."""
    from ..application.writing_context import writing_context
    return writing_context(request.app.state.repo,scene_id)


@router.get('/api/scenes/{scene_id}/text/{material}')
def scene_material_text(scene_id: str,material: Literal['plan','brief','draft','prose','memory'],request: Request,
                        offset: int=Query(default=0),max_chars: int=Query(default=20000,ge=1000,le=50000)):
    """MCP-BRIDGE (#108): one material of a scene with its head version, in parts."""
    from ..application.writing_context import scene_text
    return scene_text(request.app.state.repo,scene_id,material,offset,max_chars)


class ChatStageResult(DomainModel):
    task_fingerprint: str = Field(pattern=r'^[0-9a-f]{64}$')
    text: str = Field(min_length=1)
    external_origin: ExternalOrigin


@router.get('/api/scenes/{scene_id}/chat-task/{stage}')
def chat_stage_task(scene_id: str,stage: Literal['brief','edit','memory','place_setting','place_compare','literary'],request: Request,
                    offset: int=Query(default=0,ge=0),max_chars: int=Query(default=20000,ge=1000,le=50000)):
    """MCP-BRIDGE-S40: a stage's instructions and material as the model sees them, for a chat client. For `place_setting`
    this GET may clear the traces of a scene that lost its places (`chat_stages.stage_task`), after the guard."""
    from ..application.chat_stages import stage_task
    from .bridge_marker import guard_scene_write
    guard_scene_write(request,scene_id,stage)
    if stage=='literary':  # LITERARY-EDITOR: the scene alone, not the request of the model
        from ..application.chat_literary import literary_task
        return literary_task(request.app.state.repo,scene_id,offset,max_chars)
    return stage_task(request.app.state.repo,scene_id,stage,offset,max_chars)


@router.post('/api/scenes/{scene_id}/chat-result/{stage}')
def chat_stage_result(scene_id: str,stage: Literal['brief','edit','memory','place_setting','place_compare','literary'],body: ChatStageResult,request: Request):
    """MCP-BRIDGE-S41–S44: the chat's answer through the pipeline's own parsing and commit; 422 lists every violation."""
    from fastapi.responses import JSONResponse
    from ..application.chat_stages import ChatStageRejected, stage_result
    from .bridge_marker import guard_scene_write
    guard_scene_write(request,scene_id,stage)
    repo=request.app.state.repo
    try:
        if stage=='literary':
            from ..application.chat_literary import literary_result
            return literary_result(repo,scene_id,body.task_fingerprint,body.text)
        result=stage_result(repo,scene_id,stage,body.task_fingerprint,body.text,body.external_origin)
    except ChatStageRejected as exc:
        _note_memory(repo,scene_id,stage,False)
        return JSONResponse({'detail':str(exc),**exc.details},status_code=422)
    _note_memory(repo,scene_id,stage,True)
    return result


def _note_memory(repo,scene_id: str,stage: str,accepted: bool) -> None:
    """CHARACTER-EXTRACT-S19: the chat memory limit counts rejected memory answers in a row."""
    if stage=='memory':
        from ..application.chat_memory import note_memory_answer
        note_memory_answer(repo,repo.get_scene(scene_id).story_id,accepted)


@router.post('/api/scenes/{scene_id}/draft')
def manual_draft(scene_id: str,body: DraftChange,request: Request):
    if body.external_origin is not None:
        from .bridge_marker import guard_scene_write
        guard_scene_write(request,scene_id,'draft')
        from ..memory.carry import require_not_carrying
        require_not_carrying(request.app.state.repo,scene_id)  # MEMORY-CARRY: a chat draft waits like a model stage
    if body.comment_set is not None:
        from .bridge_marker import from_bridge
        repo=request.app.state.repo
        format=body.content_format or (repo.get_version(body.expected_source_version_id).content_format if body.expected_source_version_id else 'plain')
        return repo.save_draft_with_comments(scene_id,body.text,format,body.expected_revision,body.expected_comments_revision,body.comment_set,expected_source_version_id=body.expected_source_version_id,
            closed=body.closed_comments,author_save=not from_bridge(request))  # LITERARY-EDITOR: only the author dismisses a note
    read={'expected_draft_version_id':body.expected_draft_version_id} if 'expected_draft_version_id' in body.model_fields_set else {}
    ref=save_manual_draft(request.app.state.repo,scene_id,body.text,body.expected_revision,body.content_format,external_origin=body.external_origin,expected_context_fingerprint=body.expected_context_fingerprint,restored_from_version_id=body.restored_from_version_id,**read)
    return {'version':ref,'scene':request.app.state.repo.get_scene(scene_id)}


@router.post('/api/scenes/{scene_id}/draft/unmark-outline')
def unmark_outline_draft(scene_id: str,body: Selection,request: Request):
    """SCENE-OUTLINE «Це вже мій текст»."""
    from ..generation.dependencies import unmark_outline
    ref=unmark_outline(request.app.state.repo,scene_id,body.version_id,body.expected_revision)
    return {'version':ref,'scene':request.app.state.repo.get_scene(scene_id)}


class GhostClientStats(DomainModel):
    peeks: int = Field(default=0,ge=0,le=1_000_000)
    peek_ms: int = Field(default=0,ge=0,le=10**10)
    pastes_blocked: int = Field(default=0,ge=0,le=1_000_000)
    blocks_skipped: int = Field(default=0,ge=0,le=1_000_000)


class GhostRewriteBody(AuthorTextChange):
    source_draft_id: str = Field(min_length=1)
    client_stats: GhostClientStats = Field(default_factory=GhostClientStats)


@router.post('/api/scenes/{scene_id}/ghost-rewrite')
def ghost_rewrite(scene_id: str,body: GhostRewriteBody,request: Request):
    from ..authoring.ghost import save_ghost_rewrite
    repo=request.app.state.repo
    ref=save_ghost_rewrite(repo,scene_id,source_draft_id=body.source_draft_id,text=body.text,content_format=body.content_format,
        expected_revision=body.expected_revision,client_stats=body.client_stats.model_dump())
    return {'version':ref,'scene':repo.get_scene(scene_id)}


@router.post('/api/scenes/{scene_id}/brief')
def manual_brief(scene_id: str,body: BriefChange,request: Request):
    repo=request.app.state.repo
    unchanged=repo.unchanged_scene_text(scene_id,'brief',body.text,body.expected_revision)
    if unchanged:
        return {'version':unchanged[1],'scene':unchanged[0],'needs_review':False}
    owner=repo.get_scene(scene_id)
    view=repo.context_view(owner.story_id)
    scene=view.effective_scene(scene_id)
    brief=WritersBrief.model_validate_json(body.text)
    story=view.get_story(scene.story_id)
    inputs=[id for id in [story.style_version_id,story.canon_version_id,story.characters_version_id] if id]
    for item in view.list_scenes(story.id):
        if item.heads.get('plan'):inputs.append(item.heads['plan'])
        if item.position<scene.position:
            inputs.extend(item.heads[key] for key in ['prose','memory'] if key in item.heads)
    for kind in ['source_plan','source_characters']:
        source=view.active_source(story.id,kind)
        if source:inputs.append(source.id)
    from ..memory.forwarding import projection_policy
    policy=projection_policy(view,scene_id)
    ref=repo.save_version(scene.story_id,scene_id,'brief',brief.model_dump_json(),list(dict.fromkeys(inputs)),manual_projection_policy=policy)
    if scene.revision!=body.expected_revision:
        raise RevisionConflict('Сцену вже змінено; ваша версія завдання збережена в історії')
    accepted_source=body.source_brief_id is not None and body.source_brief_id==scene.heads.get('brief')
    needs_review=bool(brief.proposed_changes) and not accepted_source
    if not needs_review:
        scene=repo.set_head(scene_id,'brief',ref.id,body.expected_revision)
    return {'version':ref,'scene':scene,'needs_review':needs_review}


@router.post('/api/scenes/{scene_id}/select-version')
def select(scene_id: str,body: Selection,request: Request):
    return select_prose(request.app.state.repo,scene_id,body.version_id,body.expected_revision)


@router.post('/api/scenes/{scene_id}/accept-brief')
def accept_brief(scene_id: str,body: Selection,request: Request):
    repo=request.app.state.repo
    scene=repo.set_head(scene_id,'brief',body.version_id,body.expected_revision)
    for attempt in repo.list_attempts(scene.story_id):
        if attempt.result_version_id==body.version_id and attempt.state=='needs_review':
            attempt.state='completed';attempt.error=None;repo.save_attempt(attempt)
            repo.close_run_after_acceptance(attempt.id)  # RUN-ACCEPT-CLOSE: the decision the run waited for is made
    return scene


@router.post('/api/scenes/{scene_id}/reject-brief')
def reject_brief(scene_id: str,body: Selection,request: Request):
    """CONSISTENCY-FIX: the current brief stays; only a brief fixed by the auditor's findings can be rejected."""
    from ..storage.brief_fix import reject_brief_fix
    return reject_brief_fix(request.app.state.repo,scene_id,body.version_id,body.expected_revision)


@router.post('/api/scenes/{scene_id}/accept-draft')
def accept_draft(scene_id: str,body: Selection,request: Request):
    return request.app.state.repo.set_head(scene_id,'draft',body.version_id,body.expected_revision)


class StylistModeChange(DomainModel):
    stylist_mode: Literal['style','errors']
    expected_revision: int


@router.put('/api/scenes/{scene_id}/stylist-mode')
def put_stylist_mode(scene_id: str,body: StylistModeChange,request: Request):
    # STYLIST-MODE-S01: «Стиль і помилки» / «Тільки помилки»; CAS on the scene revision.
    return request.app.state.repo.update_scene_stylist_mode(scene_id,body.stylist_mode,body.expected_revision)


@router.post('/api/scenes/{scene_id}/memory')
def manual_memory(scene_id: str,body: ProseChange,request: Request):
    repo=request.app.state.repo
    save_scene_memory(repo,scene_id,body.text,body.expected_revision)
    return repo.get_scene(scene_id)


from ..memory.forwarding import ForwardingChange


@router.get('/api/scenes/{scene_id}/memory-view')
def memory_table(scene_id: str,request: Request):
    from ..memory.forwarding import memory_view
    return memory_view(request.app.state.repo,scene_id)


@router.put('/api/scenes/{scene_id}/memory-view')
def memory_forwarding(scene_id: str,body: ForwardingChange,request: Request):
    from ..memory.forwarding import save_forwarding
    return save_forwarding(request.app.state.repo,scene_id,body.choices,body.expected_revision,body.fingerprint)


@router.post('/api/scenes/{scene_id}/rebuild-memory')
def rebuild(scene_id: str,body: Rebuild,request: Request):
    scene=request.app.state.repo.get_scene(scene_id)
    return request.app.state.coordinator.enqueue(RunRequest(story_id=scene.story_id,scene_id=scene.id,mode='rebuild_memory'),body.request_id)


class AcceptanceSelection(Selection):
    preview_fingerprint: str
    note: str | None = None


@router.get('/api/scenes/{scene_id}/acceptance-preview')
def acceptance_preview(scene_id: str,version_id: str,request: Request):
    return request.app.state.repo.preview_acceptance(scene_id,version_id)


@router.post('/api/scenes/{scene_id}/accept-version')
def accept_version(scene_id: str,body: AcceptanceSelection,request: Request):
    result=request.app.state.repo.accept_version(scene_id,body.version_id,body.expected_revision,body.preview_fingerprint,body.note)
    return {'scene':result.scene,'version':result.version,'acceptance':result.acceptance}


class ProseAcceptance(DomainModel):
    fingerprint: str = Field(pattern=r'^[a-f0-9]{64}$')


@router.get('/api/stories/{story_id}/prose-acceptance')
def prose_acceptance_preview(story_id: str,request: Request):
    return request.app.state.repo.preview_prose_acceptance(story_id)


@router.post('/api/stories/{story_id}/prose-acceptance')
def accept_all_prose(story_id: str,body: ProseAcceptance,request: Request):
    return request.app.state.repo.accept_all_prose(story_id,body.fingerprint)


@router.get('/api/scenes/{scene_id}/core-review')
def core_review_view(scene_id: str,request: Request):
    from ..memory.core_review import core_review
    from .localization import request_locale
    return core_review(request.app.state.repo,scene_id,request_locale(request))


from ..memory.core_review import CoreReviewBody


@router.post('/api/scenes/{scene_id}/core-review')
def core_review_apply(scene_id: str,body: CoreReviewBody,request: Request):
    from fastapi.responses import JSONResponse
    from ..memory.core_review import apply_core_review
    from .localization import diagnostic, request_locale
    locale=request_locale(request)
    try:
        return apply_core_review(request.app.state.repo,scene_id,body,locale)
    except RevisionConflict:
        raise
    except ValueError as error:
        # An edit the author must change (keep without a model answer, quote outside the prefix), not malformed data.
        return JSONResponse({'detail':diagnostic(str(error),locale),'detail_original':str(error)},status_code=422)


@router.get('/api/scenes/{scene_id}/core-review/scenes')
def core_review_scenes(scene_id: str,request: Request):
    from ..memory.core_review import prefix_scenes
    return prefix_scenes(request.app.state.repo,scene_id)


@router.get('/api/scenes/{scene_id}/core-review/fragments')
def core_review_fragments(scene_id: str,request: Request,q: str='',source_scene_id: str | None = Query(default=None,alias='scene_id')):
    from fastapi.responses import JSONResponse
    from ..memory.core_review import prefix_fragments
    from .localization import diagnostic, request_locale
    try:
        return prefix_fragments(request.app.state.repo,scene_id,q,source_scene_id)
    except ValueError as error:
        # A query outside the scene prefix is a request the author must change, not malformed data.
        return JSONResponse({'detail':diagnostic(str(error),request_locale(request)),'detail_original':str(error)},status_code=422)


from ..storage.link_records import InvalidationReason, ProseApproval


class LinkDecision(DomainModel):
    action: Literal['approve']
    fingerprint: str = Field(pattern=r'^[a-f0-9]{64}$')
    decision_marker: str | None = Field(default=None,max_length=64)  # absent from an older page: a conflict, not a 422
    prose_approval: ProseApproval | None = None  # VALID-LINKS-S17: only with the kept memory


@router.post('/api/scenes/{scene_id}/links/{link}/decision')
def link_decision(scene_id: str,link: Literal['brief','prose','memory'],body: LinkDecision,request: Request):
    """VALID-LINKS-S08: the author approves a link of the scene for its current fingerprint."""
    from fastapi import HTTPException
    from ..storage.link_decisions import LinkDecisionRefused, decide_link
    from .bridge_marker import PROSE_OWNER_ONLY, BridgeForbidden, from_bridge
    if body.prose_approval is not None and from_bridge(request):
        raise BridgeForbidden(PROSE_OWNER_ONLY)
    try:
        return decide_link(request.app.state.repo,scene_id,link,body.action,body.fingerprint,body.decision_marker,body.prose_approval)
    except LinkDecisionRefused as error:
        raise HTTPException(422,str(error)) from error



class LinkInvalidationBody(DomainModel):
    scene_ids: list[str] = Field(min_length=1,max_length=5000)
    reason: InvalidationReason


@router.post('/api/stories/{story_id}/links/invalidate')
def link_invalidation(story_id: str,body: LinkInvalidationBody,request: Request):
    """VALID-LINKS rule (г): the author's «Так» after a card or location change unchecks Z1 and Z2 of these scenes."""
    from ..storage.link_decisions import invalidate_links
    return {'scene_ids':invalidate_links(request.app.state.repo,story_id,body.scene_ids,body.reason.model_dump())}
