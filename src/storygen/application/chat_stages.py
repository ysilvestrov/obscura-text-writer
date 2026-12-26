"""MCP-BRIDGE package 3: a chat client writes the brief, edit, memory, place_setting and place_compare stages with the pipeline's own instructions,
and its answer goes through the same `execute_stage` as a model answer. No provider is called and nothing is billed."""
from ..generation.pipeline import STAGE_ROLES
from ..providers.models import ProviderSettings, RoleSettings

CHAT_STAGES=('brief','edit','memory','place_setting','place_compare')
# A typical chat window: the standard role default (8192 tokens) would not hold the edit of a long scene.
CHAT_CONTEXT_TOKENS=131072
CHAT_MAX_OUTPUT_TOKENS=8192


def chat_role_settings(repo,story_id: str,stage: str) -> RoleSettings:
    """The role settings the pipeline would use for this scene stage, or chat defaults for a role nobody configured.
    LOCATION-ENTRIES: `place_setting` and `place_compare` run with the role «Пам'ять», as in a model run (`worker._place_setting`)."""
    if stage not in {'brief','draft','edit','memory','place_setting','place_compare'}:
        raise ValueError(f'Невідомий етап сцени: {stage}')
    from ..authoring.blueprints import get_role_settings
    role=get_role_settings(repo,story_id).get('memory' if stage in {'place_setting','place_compare'} else STAGE_ROLES[stage])
    if role is not None:
        return role
    return RoleSettings(provider=ProviderSettings(model='external-chat'),memory_mode='evidence_delta',
                        context_tokens=CHAT_CONTEXT_TOKENS,max_output_tokens=CHAT_MAX_OUTPUT_TOKENS)

STALE_TASK='Завдання застаріло — візьміть його знову (get_stage_task)'
ALTERNATIVE='Сцену змінено під час запису; версія збережена в історії непоточною'
APPROVAL_REQUIRED='Попередня пам’ять потребує вашого підтвердження в Obscura: відкрийте сцену й підтвердьте використання пам’яті'
# LOCATION-ENTRIES (design §4.1): why a scene has no `place_setting` task (`setting_skip`), for the chat.
SETTING_SKIPPED={'no_places':'Сцена не має місць: обстановку місць записувати нічого',
                 'no_prose':'Спершу затвердіть прозу: обстановку місць пишуть із прози сцени',
                 'flashback':'Сцена — флешбек: обстановку місць із неї не записують',
                 'bible':'Твір — біблія світу: обстановку місць із його сцен не записують',
                 'unchanged':'Обстановку місць уже записано для поточної прози й місць сцени'}
# LOCATION-ENTRIES-S16: the same for `place_compare` (`compare_skip`).
COMPARE_SKIPPED={'no_places':'Сцена не має місць: звіряти нічого',
                 'no_prose':'Спершу затвердіть прозу: звіряють відомості з прози сцени',
                 'flashback':'Сцена — флешбек: її обстановку не звіряють',
                 'bible':'Твір — біблія світу: обстановку його сцен не звіряють',
                 'setting':"Спершу запишіть обстановку місць цієї сцени (stage='place_setting'), тоді звіряйте",
                 'nothing':'Усі відомості місць цієї сцени вже звірено'}
COMPARE_COUNTS=('contradictions','compared','dependent_scene_ids')
SETTING_COUNTS=('added','repeats','conflicts','dropped','over_cap','stale','dependent_scene_ids')
WARNING_KEYS=('memory_warnings','planner_warnings','editor_warnings','language_warnings','broken_text_warnings')


class ExternalTextGateway:
    """Stands in for a provider: streams the chat's answer as one delta and stops. No `bind_accounting`, so nothing
    is billed; no usage, so no token observation."""

    def __init__(self,text: str):
        self.text=text

    def stream(self,context,cancel):
        from ..providers.streaming import GenerationEvent
        yield GenerationEvent(type='delta',text=self.text)
        yield GenerationEvent(type='terminal',finish_reason='stop')


class ChatStageRejected(ValueError):
    """The answer failed the stage's own parsing or checks; nothing became a version."""

    def __init__(self,message: str,details: dict):
        super().__init__(message)
        self.details=details


def _context(repo,scene_id: str,stage: str):
    if stage not in CHAT_STAGES:
        raise ValueError(f'Невідомий етап для чату: {stage}; оберіть один із {", ".join(CHAT_STAGES)}')
    from ..generation.context import StaleMaterial, build_context
    from ..memory.reuse import MemoryApprovalRequired
    from ..domain import RevisionConflict
    scene=repo.get_scene(scene_id)
    try:
        return build_context(repo,scene_id,stage,chat_role_settings(repo,scene.story_id,stage))
    except MemoryApprovalRequired as exc:
        raise RevisionConflict(APPROVAL_REQUIRED) from exc
    except StaleMaterial as stale:
        if stage!='edit':raise
        from ..memory.carry import stale_draft_behind_stop
        raise stale_draft_behind_stop(repo.context_view(scene.story_id),scene_id,stale)


def _require_editor(repo,scene_id: str) -> None:
    """EDITOR-CARRY §2: the chat's edit stage during a memory carry, the same for its task and its result (409)."""
    from ..generation.outline_edit import editor_settings_for
    from ..memory.carry import require_chat_editor
    scene=repo.get_scene(scene_id)
    settings=editor_settings_for(scene,chat_role_settings(repo,scene.story_id,'edit'))
    require_chat_editor(repo.context_view(scene.story_id),scene_id,settings.edit_mode)


def _setting_skip(repo,scene_id: str,clear: bool) -> str | None:
    """`setting_skip` of the scene on a fresh context view; with `clear`, a keyed scene that skips with `no_places`,
    `flashback` or `bible` loses its traces first (design §4.2), as `worker._place_setting` does."""
    from ..storage.location_setting import SKIP_BIBLE, SKIP_FLASHBACK, SKIP_NO_PLACES, clear_scene_setting, setting_skip
    story_id=repo.get_scene(scene_id).story_id
    view=repo.context_view(story_id)
    scene=view.get_scene(scene_id)
    reason=setting_skip(view,view.get_story(story_id),scene)
    if clear and reason in (SKIP_NO_PLACES,SKIP_FLASHBACK,SKIP_BIBLE) and scene.place_setting_key is not None:
        clear_scene_setting(repo,story_id,scene_id)
    return reason


def _compare_skip(repo,scene_id: str) -> str | None:
    """`compare_skip` of the scene on a fresh context view (LOCATION-ENTRIES-S16)."""
    from ..storage.place_compare import compare_skip
    story_id=repo.get_scene(scene_id).story_id
    view=repo.context_view(story_id)
    return compare_skip(view,view.get_story(story_id),view.get_scene(scene_id))


def task_fingerprint(context) -> str:
    """The context fingerprint plus the target head (CAS): a second answer to the same task after the head moved is stale."""
    import hashlib
    target=context.target_cas.model_dump_json() if context.target_cas else ''
    return hashlib.sha256((context.fingerprint+'|'+target).encode('utf-8')).hexdigest()


def stage_task(repo,scene_id: str,stage: str,offset: int=0,max_chars: int=20000) -> dict:
    """MCP-BRIDGE-S40: the instructions and material of a stage exactly as the model would get them, in parts.
    LOCATION-ENTRIES: a scene `setting_skip` names has no `place_setting` task: the answer is `skipped` with the reason.
    This GET may write: a scene with a `place_setting_key` that now skips with `no_places`, `flashback` or `bible` first
    loses its traces (`clear_scene_setting`), as in a model run. It is idempotent: the key is None afterwards."""
    import hashlib
    if stage=='place_setting':
        reason=_setting_skip(repo,scene_id,clear=True)
        if reason is not None:
            return {'scene_id':scene_id,'stage':stage,'skipped':reason,'message':SETTING_SKIPPED[reason]}
    if stage=='place_compare':
        reason=_compare_skip(repo,scene_id)
        if reason is not None:
            return {'scene_id':scene_id,'stage':stage,'skipped':reason,'message':COMPARE_SKIPPED[reason]}
    if stage=='edit':_require_editor(repo,scene_id)
    context=_context(repo,scene_id,stage)
    material=context.user_text
    if offset<0 or offset>len(material):
        raise ValueError(f'Зсув поза матеріалом: 0…{len(material)}')
    end=min(len(material),offset+max_chars)
    return {'scene_id':scene_id,'stage':stage,'revision':context.scene_revision,'task_fingerprint':task_fingerprint(context),
            'instructions':context.system_text,'material':material[offset:end],'offset':offset,
            'next_offset':end if end<len(material) else None,'total_chars':len(material),
            'content_sha256':hashlib.sha256(material.encode('utf-8')).hexdigest(),
            'result_format':context.settings.edit_mode if stage=='edit' else 'json','warnings':list(context.context_warnings)}


def stage_result(repo,scene_id: str,stage: str,expected_fingerprint: str,text: str,external_origin) -> dict:
    """MCP-BRIDGE-S41–S44: the chat's answer through the same `execute_stage` as a model answer."""
    import threading
    from ..domain import RevisionConflict
    from ..generation.stages import execute_stage
    from ..memory.carry import require_not_carrying
    if stage=='edit':_require_editor(repo,scene_id)
    else:require_not_carrying(repo,scene_id)  # MEMORY-CARRY: a chat stage result waits like a model stage
    if stage=='place_setting' and _setting_skip(repo,scene_id,clear=False) is not None:
        raise RevisionConflict(STALE_TASK)  # the scene skips the stage now: its task is gone (get_stage_task says why)
    if stage=='place_compare' and _compare_skip(repo,scene_id) is not None:
        raise RevisionConflict(STALE_TASK)
    context=_context(repo,scene_id,stage)
    if task_fingerprint(context)!=expected_fingerprint:
        raise RevisionConflict(STALE_TASK)
    context=context.model_copy(update={'api_request':{}})
    attempt=execute_stage(repo,scene_id,stage,context,ExternalTextGateway(text),threading.Event(),lambda _:None,
                          external_origin=external_origin)
    warnings=[item for key in WARNING_KEYS for item in attempt.context.get(key) or []]
    if attempt.state=='failed':
        details={'warnings':warnings}
        for key in ('memory_violations','editor_failure','planner_failure'):
            if attempt.context.get(key):details[key]=attempt.context[key]
        if stage in {'place_setting','place_compare'}:details['violations']=[attempt.error]  # one trusted text (`execute_stage`)
        raise ChatStageRejected(attempt.error or 'Відповідь не прийнято',details)
    if attempt.state=='alternative':
        raise RevisionConflict(ALTERNATIVE)
    scene=repo.get_scene(scene_id)
    if stage=='place_setting':
        # LOCATION-ENTRIES: no version; the counts of the apply. A key that moved since the context (new prose head or
        # places) wrote nothing: the chat takes the task again. `revision` is the scene's, as for the other stages.
        counts=attempt.context['place_setting']
        if counts['stale']:raise RevisionConflict(STALE_TASK)
        return {'state':attempt.state,'revision':scene.revision,**{key:counts[key] for key in SETTING_COUNTS},'warnings':warnings}
    if stage=='place_compare':  # LOCATION-ENTRIES-S16: no version either; `left` — the texts of the scene still to compare
        from ..storage.place_compare import view_pairs
        counts=attempt.context['place_compare']
        if counts['stale']:raise RevisionConflict(STALE_TASK)
        left=len(view_pairs(repo.context_view(scene.story_id),scene_id).get(scene_id,[]))
        return {'state':attempt.state,'revision':scene.revision,**{key:counts[key] for key in COMPARE_COUNTS},'left':left,'warnings':warnings}
    result={'state':attempt.state,'version_id':attempt.result_version_id,'revision':scene.revision,'warnings':warnings}
    if attempt.state=='needs_review':
        result['message']=attempt.error
    return result
