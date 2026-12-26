"""WRITING-MODE: requests from the MCP bridge carry a header; the story mode decides what the chat may write."""
import re

from ..domain import RevisionConflict

# Launches and run controls only the author takes: whole-scene and story runs, preparation, evaluation, impact and book review,
# copyedit classification, memory rebuild, pause/resume and the cancel-before-enqueue path.
_AUTHOR_ONLY=re.compile(r'^/api/(stories/[^/]+/(prepare|evaluate|impact|review)(/.*)?|scenes/[^/]+/(rebuild-memory|copyedits/[^/]+/classify)'
                        r'|runs/(cancel-request|[^/]+/(pause|resume|continue-after-acceptance)))$')

BRIDGE_HEADER='X-Obscura-Client'
OBSCURA_WRITES='Твір у режимі «пише Obscura»: запустіть етап через start_run'
CHAT_WRITES='Твір у режимі «пише чат»: напишіть текст самі (get_stage_task, save_draft)'
RUN_OWNER_ONLY='Цю дію із запуском виконує лише автор в Obscura'
BRIDGE_RUN_MODES=frozenset({'stage','publication_suggest','audit','rebuild_memory','character_extract','memory_entities','memory_facts','fact_check','place_setting','place_compare','literary'})
MEMORY_PLAN_REQUIRED='Побудову пам’яті з чату запускають із відбитком плану, який бачив автор: спершу покажіть перегляд'
EXTRACT_PLAN_REQUIRED='Пошук персонажів з чату запускають із відбитком плану, який бачив автор: спершу покажіть перегляд'
ENTITIES_PLAN_REQUIRED='Розмітку сутностей з чату запускають із відбитком плану, який бачив автор: спершу покажіть перегляд'
FACTS_PLAN_REQUIRED='Доповнення пам’яті з чату запускають із відбитком плану, який бачив автор: спершу покажіть перегляд'
CHECK_PLAN_REQUIRED='Перевірку фактів із чату запускають із відбитком плану, який бачив автор: спершу покажіть перегляд'
SETTING_PLAN_REQUIRED='Запис обстановки сцен з чату запускають із відбитком плану, який бачив автор: спершу покажіть перегляд'
COMPARE_PLAN_REQUIRED='Звірку обстановки з чату запускають із відбитком плану, який бачив автор: спершу покажіть перегляд'
FIX_OWNER_ONLY='Автоматичне виправлення запускає лише автор в Obscura; виправте завдання або чернетку власними інструментами'
PROSE_OWNER_ONLY='Відповідність прози завданню підтверджує лише автор в Obscura'
MODE_OWNER_ONLY='Режим твору змінює лише автор в Obscura'


class BridgeForbidden(Exception):
    """An action the bridge may never take; the app answers 403 with a localized detail."""


def from_bridge(request) -> bool:
    return request.headers.get(BRIDGE_HEADER)=='mcp'


def author_only_path(method: str,path: str) -> bool:
    return method=='POST' and bool(_AUTHOR_ONLY.match(path))


def guard_bridge_run(request,run_request) -> None:
    """MCP-BRIDGE-S49/S51: the bridge starts one stage or a card suggestion, only in a story Obscura writes, and (R-44 PR 4)
    an audit of links in either mode: the auditor writes no story text, and a character search in either mode with the plan fingerprint. R-48 PR 2: a memory build (its cost grows with the
    book) also needs the plan fingerprint the author saw, so the consent rule is backed on the server."""
    if not from_bridge(request):return
    if run_request.mode not in BRIDGE_RUN_MODES:raise BridgeForbidden(RUN_OWNER_ONLY)
    if run_request.fix_verdict_id is not None:raise BridgeForbidden(FIX_OWNER_ONLY)  # CONSISTENCY-FIX §3
    if run_request.mode in {'audit','literary'}:return  # LITERARY-EDITOR: comments only; the request itself requires the plan fingerprint
    if run_request.mode=='character_extract':
        # R-51: the search writes no text of the book (a proposal the author accepts later), so either mode; the plan is the consent.
        if run_request.extract_plan_fingerprint is None:raise RevisionConflict(EXTRACT_PLAN_REQUIRED)
        return
    if run_request.mode=='memory_entities':
        # MEMORY-ENTITIES-S08 (Р26): marking writes no text of the book, so either mode; the plan is the consent.
        if run_request.entities_plan_fingerprint is None:raise RevisionConflict(ENTITIES_PLAN_REQUIRED)
        return
    if run_request.mode=='place_setting':
        # LOCATION-ENTRIES §4.1 «Окремий запуск»: the stage writes no text of the book, so any mode; the plan is the consent.
        if run_request.setting_plan_fingerprint is None:raise RevisionConflict(SETTING_PLAN_REQUIRED)
        return
    if run_request.mode=='place_compare':  # LOCATION-ENTRIES-S16: the same
        if run_request.compare_plan_fingerprint is None:raise RevisionConflict(COMPARE_PLAN_REQUIRED)
        return
    if run_request.mode=='memory_facts':
        # MCP-BRIDGE-S58: neither writes a text of the book, so any mode; the plan is the consent.
        if run_request.memory_facts_plan_fingerprint is None:raise RevisionConflict(FACTS_PLAN_REQUIRED)
        return
    if run_request.mode=='fact_check':
        if run_request.fact_check_again:raise BridgeForbidden(RUN_OWNER_ONLY)  # buying an unchanged scene again is the author's choice
        if run_request.fact_check_plan_fingerprint is None:raise RevisionConflict(CHECK_PLAN_REQUIRED)
        return
    if request.app.state.repo.get_story(run_request.story_id).writing_mode!='obscura':raise RevisionConflict(_not_obscura(request,run_request.story_id))
    if run_request.mode=='rebuild_memory' and run_request.memory_plan_fingerprint is None:raise RevisionConflict(MEMORY_PLAN_REQUIRED)


def guard_bridge_cast(request,story_id: str) -> None:
    """R-48 review M-9: the scene casts from the names in the prose are written only as the first step of a memory build,
    so the bridge may write them in the same stories it may start that build in (`guard_bridge_run`)."""
    if from_bridge(request) and request.app.state.repo.get_story(story_id).writing_mode!='obscura':raise RevisionConflict(_not_obscura(request,story_id))


def _not_obscura(request,story_id: str) -> str:
    """The refusal for a bridge run outside «пише Obscura»: the chat writes in «пише чат», nobody but the author in «Пишу сам»."""
    from ..writing_mode import AUTHOR_CHAT
    return AUTHOR_CHAT if request.app.state.repo.get_story(story_id).writing_mode=='author' else CHAT_WRITES


def guard_bridge_cancel(request,run) -> None:
    if from_bridge(request) and run.origin!='mcp':raise BridgeForbidden(RUN_OWNER_ONLY)


def require_writable_by_chat(repo,story_id: str) -> None:
    if repo.get_story(story_id).writing_mode=='obscura':
        raise RevisionConflict(OBSCURA_WRITES)


def guard_scene_write(request,scene_id: str,stage: str) -> None:
    """Chat text for `stage` (a chat task or result, or a draft with `external_origin`). The «пише Obscura» check reads the
    bridge header; the «Пишу сам» check (R-49, WRITING-MODE-S07) does not: the request itself says the text is external."""
    from ..writing_mode import AUTHOR_CHAT
    repo=request.app.state.repo
    story_id=repo.active_scene_story_id(scene_id)
    if stage=='literary':return  # LITERARY-EDITOR: comments only, so any mode; the prose and the text of the draft stay
    if from_bridge(request):
        require_writable_by_chat(repo,story_id)
    if stage in {'draft','edit'} and repo.get_story(story_id).writing_mode=='author':
        raise RevisionConflict(AUTHOR_CHAT)


def refuse_model_proposal(repo,attempt_id: str) -> None:
    """R-49 (WRITING-MODE-S08): a model's copyedit or rewrite proposal is not applied in a «Пишу сам» story; a human
    editor's imported proposal (`editor_import`) is."""
    from ..writing_mode import AUTHOR_WRITES
    attempt=repo.get_attempt(attempt_id)
    if not attempt.context.get('editor_import') and repo.get_story(attempt.story_id).writing_mode=='author':
        raise RevisionConflict(AUTHOR_WRITES)
