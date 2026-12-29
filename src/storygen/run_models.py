"""Persistent workflow records independent of the executor and storage."""

from typing import Literal
from pydantic import Field, model_validator
from .domain import DomainModel, ExternalOrigin, now


def merge_warnings(existing: str | None,messages: list[str]) -> str | None:
    lines=(existing or '').splitlines()
    for message in messages:lines.extend(message.splitlines())
    return '\n'.join(dict.fromkeys(line for line in lines if line)) or None


# The editor loop's status lines: why it stopped, or that the final edits were accepted (storage writes the latter).
EDITOR_STOP_NAMES={'no_changes':'Стиліст не запропонував нових змін','limit':'Досягнуто ліміту проходів','cycle':'Виявлено повтор попереднього тексту',
    'pass_failed':'Цикл зупинено після невдалого проходу; показано результати успішних'}
EDITS_ACCEPTED='Підсумкові правки прийнято.'
EDITS_OFFERED='Запропоновано правок: '  # EDIT-LOOP-STOP-S06: the loop stopped with edits for the author
NOTHING_TO_ACCEPT=' Прийняття недоступне; поточний текст не змінено.'  # ends the error of an empty Copyeditor reply


def loop_status(warning: str | None,status: str) -> str | None:
    """MODEL-RETIREMENT-S02: the editor loop's status line replaces the previous one; other warnings stay."""
    # «Редактор не запропонував нових змін»: the status line before the role rename, still stored in older runs.
    statuses=tuple(EDITOR_STOP_NAMES.values())+('Редактор не запропонував нових змін',EDITS_ACCEPTED,EDITS_OFFERED)
    kept=[line for line in (warning or '').splitlines() if not line.startswith(statuses)]
    return merge_warnings('\n'.join(kept),[status])


# ONBOARDING (spec 2026-12-05 §5): a scene range of the memory build and of the character search.
UNTIL_ONLY_REBUILD = 'Кінець діапазону дозволений лише для побудови пам’яті'
RANGE_ORDER = 'Кінець діапазону стоїть раніше за його початок'
RANGE_STRANGER = 'Сцена діапазону не належить цьому твору'
RANGE_TRASHED = 'Кінець діапазону в кошику'
RANGE_ONLY_EXTRACT = 'Межі діапазону пошуку дозволені лише для пошуку персонажів'
RANGE_BOTH_ENDS = 'Задайте обидві межі діапазону пошуку'
PLACES_ONLY_EXTRACT = 'Прохід по місцях дозволений лише для пошуку персонажів'  # LOCATION-ENTRIES §5
# LOCATION-ENTRIES §4.1: the separate `place_setting` run.
COMPARE_FINGERPRINT_ONLY = 'Відбиток плану звірки дозволений лише для звірки обстановки'
SETTING_FINGERPRINT_ONLY = 'Відбиток плану обстановки дозволений лише для запису обстановки сцен'
LITERARY_ONLY = 'План і параметри літературного редагування дозволені лише для нього'
LITERARY_OPTIONS = 'Ці параметри літературного редагування не поєднуються'
LITERARY_PLAN_REQUIRED = 'Спершу перегляньте план літературного редагування'
FIX_ONLY = 'Параметри виправлення дозволені лише для завдання сцени з обраними зауваженнями або переписування чернетки'
IMPACT_REMOVED = 'Перевірку впливу вилучено; скористайтеся валідацією книги'


# DRAFT-CHAIN: the step of a chain and the run that makes it.
CHAIN_STEPS = ('draft', 'edit', 'literary', 'rewrite')
CHAIN_MISMATCH = 'Крок ланцюжка не відповідає запуску'
CHAIN_INTERNAL = 'Ланцюжок чернетки з вичиткою запускається лише власною дією'


class DraftChain(DomainModel):
    """DRAFT-CHAIN: this run is one step of «Чернетка з вичиткою»; `id` is shared by the runs of the chain. Only the server
    writes it (Worker.enqueue refuses it without the executors the author agreed to)."""
    id: str = Field(min_length=1, max_length=64)
    step: Literal['draft', 'edit', 'literary', 'rewrite']


class RunRequest(DomainModel):
    story_id: str
    scene_id: str | None = None
    mode: Literal['stage','scene','remaining','prepare','rebuild_memory','evaluate','classify','edit_loop','publication_suggest','rewrite','impact','timeline_summary','memory_carry','audit','character_extract','literary','memory_entities','memory_facts','fact_check','place_setting','place_compare'] = 'scene'
    # 'audit' (VALID-LINKS): the auditor checks the links of scene_id ('scene', R-44 PR 3) or of the whole book in
    # reading order ('story', R-44 PR 4, scene_id None). The plan fingerprint is that of the preview the author saw:
    # required for 'story', optional for 'scene' (the scene button of PR 3); Worker.enqueue compares a given one.
    audit_scope: Literal['scene','story'] | None = None
    audit_plan_fingerprint: str | None = Field(default=None,pattern=r'^[a-f0-9]{64}$')
    # 'rebuild_memory' (R-48 design §5): the memory-build plan the author saw; optional, Worker.enqueue compares a given one.
    memory_plan_fingerprint: str | None = Field(default=None,pattern=r'^[a-f0-9]{64}$')
    # ONBOARDING (spec 2026-12-05 §5): the last scene of the build, inclusive; None — to the end of the book. Not written while
    # empty, so ordinary runs stay readable for an older build.
    memory_until_scene_id: str | None = Field(default=None,min_length=1,exclude_if=lambda value: value is None)
    # 'character_extract' (R-51): the model reads the prose of the book for characters; scene_id None. `group_words` is the
    # reading group budget (None: 5000), `extract_plan_fingerprint` the plan the author saw (Worker.enqueue compares a given one).
    group_words: int | None = Field(default=None,ge=1000,le=20000,strict=True)
    extract_plan_fingerprint: str | None = Field(default=None,pattern=r'^[a-f0-9]{64}$')
    # ONBOARDING (spec 2026-12-05 §5): the scene range of the search, both ends inclusive, or neither (the whole book).
    extract_from_scene_id: str | None = Field(default=None,min_length=1,exclude_if=lambda value: value is None)
    extract_until_scene_id: str | None = Field(default=None,min_length=1,exclude_if=lambda value: value is None)
    # LOCATION-ENTRIES §5: 'places' reads prose and scene plans for setting entries only. Not written while 'all', so
    # ordinary runs stay readable for an older build.
    extract_scope: Literal['all','places'] = Field(default='all',exclude_if=lambda value: value=='all')
    # CHARACTER-EXTRACT-S18 (ONBOARDING-CLAUDE §3): the chat client that read the groups of a completed chat search; only the
    # chat session writes it (Worker.enqueue refuses it). Not written while empty, so ordinary runs stay readable.
    external_origin: ExternalOrigin | None = Field(default=None,exclude_if=lambda value: value is None)
    # 'memory_entities' (MEMORY-ENTITIES-S08): the model marks participants and locations of old memory records; scene_id None.
    # `entities_plan_fingerprint` is the plan the author saw (Worker.enqueue compares a given one).
    entities_plan_fingerprint: str | None = Field(default=None,pattern=r'^[a-f0-9]{64}$')
    # 'memory_facts' (MEMORY-FACTS): the stable-facts pass over scene_id, or over every scene without a fresh layer.
    # The plan the author saw; not written while empty, so ordinary runs stay readable for an older build.
    memory_facts_plan_fingerprint: str | None = Field(default=None,pattern=r'^[a-f0-9]{64}$',exclude_if=lambda value: value is None)
    # 'fact_check' (FACT-CHECK): the check of scene_id or of the whole book; `fact_check_again` also asks for scenes checked already.
    fact_check_plan_fingerprint: str | None = Field(default=None,pattern=r'^[a-f0-9]{64}$',exclude_if=lambda value: value is None)
    fact_check_again: bool = Field(default=False,strict=True,exclude_if=lambda value: not value)
    # 'place_setting' (LOCATION-ENTRIES §4.1, owner decision 2026-12-19): the stage of every scene waiting for its setting;
    # scene_id None. The plan the author saw; not written while empty, so ordinary runs stay readable for an older build.
    setting_plan_fingerprint: str | None = Field(default=None,pattern=r'^[a-f0-9]{64}$',exclude_if=lambda value: value is None)
    # 'place_compare' (LOCATION-ENTRIES-S16): the comparison of every scene waiting for it, or of `scene_id` only.
    compare_plan_fingerprint: str | None = Field(default=None,pattern=r'^[a-f0-9]{64}$',exclude_if=lambda value: value is None)
    # 'literary' (LITERARY-EDITOR): notes of the literary editor on scene_id, or on the book without it. The plan the author
    # saw is required (in a step of DRAFT-CHAIN the server's own: the author agreed to the bound of the chain); `literary_source` — the head of the scene to read, None for the later one; `literary_reading` — how to
    # read the book, None for the setting of the role; `literary_scope` 'repeats' — no model; `literary_overview` — the book
    # by one request after the scenes. Defaults are not written.
    literary_plan_fingerprint: str | None = Field(default=None,pattern=r'^[a-f0-9]{64}$',exclude_if=lambda value: value is None)
    literary_source: Literal['draft','prose'] | None = Field(default=None,exclude_if=lambda value: value is None)
    literary_scope: Literal['all','repeats'] = Field(default='all',exclude_if=lambda value: value=='all')
    literary_reading: Literal['scenes','book'] | None = Field(default=None,exclude_if=lambda value: value is None)
    literary_overview: bool = Field(default=False,exclude_if=lambda value: not value)
    # CONSISTENCY-FIX: the verdict of the auditor this `rewrite` or `stage`/`brief` run fixes; a brief also names the chosen
    # findings, a rewrite has them as comments of its draft. Not written while empty.
    fix_verdict_id: str | None = Field(default=None,min_length=1,max_length=64,exclude_if=lambda value: value is None)
    fix_items: list[int] = Field(default_factory=list,max_length=20,exclude_if=lambda value: not value)
    # 'memory_carry': the model-free carry of a new memory into later journals; scene_id is the first scene to carry.
    # 'impact' (R-28) stays readable for saved runs; Worker.enqueue refuses it (IMPACT_REMOVED, R-44 PR 1).
    impact_plan_fingerprint: str | None = Field(default=None,pattern=r'^[a-f0-9]{64}$')
    impact_protocol: Literal[3] | None = None
    review_contract_version: Literal[3,4] | None = None
    edit_pass_limit: int | None = Field(default=None,ge=1,le=10,strict=True)  # None: the editor settings decide
    edit_workflow: Literal['single','loop'] = 'single'
    editor_source_head: Literal['draft','prose'] | None = None
    editor_source_version_id: str | None = Field(default=None,min_length=1)
    proposal_attempt_id: str | None = None
    proposal_fingerprint: str | None = None
    source_version_id: str | None = None
    comment_set_id: str | None = None
    comment_fingerprint: str | None = Field(default=None,pattern=r'^[a-f0-9]{64}$')
    stage: Literal['brief','draft','edit','memory'] | None = None
    pause_after: list[Literal['brief','draft','edit','memory']] = Field(default_factory=list)
    # SCENE-OUTLINE: the writer writes a step outline instead of prose; a single draft stage only.
    draft_variant: Literal['prose','outline'] | None = Field(default=None,exclude_if=lambda value: value!='outline')  # SCENE-OUTLINE-S10: 'prose' is the default
    evaluation_mode: Literal['scene','edit_pair','story'] = 'scene'
    budget_limit_usd: str | None = None
    memory_approval: str | None = Field(default=None,pattern=r'^[a-f0-9]{64}$')
    summary_block_key: str | None = Field(default=None,min_length=1,max_length=80)  # MEMORY-SUMMARY
    # R16-SUGGEST-S07: the key of the scene selection the author saw; required when the book does not fit whole.
    expected_selection: str | None = Field(default=None,pattern=r'^[a-f0-9]{64}$')

    # DRAFT-CHAIN: not written while empty, so ordinary runs stay readable for an older build.
    draft_chain: DraftChain | None = Field(default=None,exclude_if=lambda value: value is None)

    @model_validator(mode='after')
    def valid(self):
        if self.draft_chain is not None:
            step={'edit_loop':'edit','literary':'literary','rewrite':'rewrite'}.get(self.mode,self.stage if self.mode=='stage' and self.stage=='draft' else None)
            if step!=self.draft_chain.step or self.scene_id is None:raise ValueError(CHAIN_MISMATCH)
        if self.review_contract_version is not None and (self.mode!='impact' or self.impact_protocol!=3):raise ValueError('Версія контракту дозволена лише для послідовної перевірки')
        if self.impact_protocol and self.mode!='impact':raise ValueError('Протокол перевірки дозволений лише для impact')
        if self.impact_plan_fingerprint and self.mode!='impact':raise ValueError('Знімок впливу дозволений лише для impact')
        if self.mode=='impact' and self.scene_id is not None:raise ValueError('Перевірка впливу належить твору')
        if self.mode=='rewrite':
            if not all([self.scene_id,self.source_version_id,self.comment_set_id,self.comment_fingerprint]):
                raise ValueError('Оберіть збережену чернетку та конкретний набір коментарів')
        elif any([self.source_version_id,self.comment_set_id,self.comment_fingerprint]):
            raise ValueError('Джерело й коментарі дозволені лише для переписування')
        brief_fix=self.mode=='stage' and self.stage=='brief' and self.fix_verdict_id is not None
        if (self.fix_verdict_id is not None and not brief_fix and self.mode!='rewrite') or brief_fix!=bool(self.fix_items):
            raise ValueError(FIX_ONLY)
        if self.draft_variant=='outline' and (self.mode!='stage' or self.stage!='draft'):
            raise ValueError('Конспект пишеться лише окремим етапом чернетки')
        if self.memory_approval is not None and self.mode!='edit_loop' and (self.mode!='stage' or self.stage not in {'memory','edit'}):
            raise ValueError('Підтвердження пам’яті дозволено лише для окремого етапу пам’яті або редактора')
        if bool(self.editor_source_head) != bool(self.editor_source_version_id):
            raise ValueError('Вкажіть вид і конкретну версію джерела редактури разом')
        if self.editor_source_head and self.mode != 'edit_loop':
            raise ValueError('Явне джерело дозволено лише для окремої редактури')
        if (self.mode=='timeline_summary')!=(self.summary_block_key is not None):
            raise ValueError('Блок підсумку задається лише для підсумку хронології, і там він обов’язковий')
        if self.mode=='timeline_summary' and self.scene_id is not None:
            raise ValueError('Підсумок хронології належить блоку твору, не окремій сцені')
        if self.expected_selection is not None and self.mode!='publication_suggest':
            raise ValueError('Відбір сцен дозволений лише для пропозиції публікації')
        if self.mode=='publication_suggest' and self.scene_id is not None:
            raise ValueError('Пропозиція публікації належить усьому твору, не окремій сцені')
        if (self.mode=='audit')!=(self.audit_scope is not None):
            raise ValueError('Обсяг перевірки задається лише для перевірки Ревізором, і там він обов’язковий')
        if self.audit_plan_fingerprint is not None and self.mode!='audit':
            raise ValueError('Відбиток плану перевірки дозволений лише для перевірки Ревізором')
        if self.memory_plan_fingerprint is not None and self.mode!='rebuild_memory':
            raise ValueError('Відбиток плану пам’яті дозволений лише для побудови пам’яті')
        if self.memory_until_scene_id is not None and self.mode!='rebuild_memory':
            raise ValueError(UNTIL_ONLY_REBUILD)
        if (self.group_words is not None or self.extract_plan_fingerprint is not None) and self.mode!='character_extract':
            raise ValueError('Бюджет групи й відбиток плану дозволені лише для пошуку персонажів')
        if (self.extract_from_scene_id is not None or self.extract_until_scene_id is not None) and self.mode!='character_extract':
            raise ValueError(RANGE_ONLY_EXTRACT)
        if (self.extract_from_scene_id is None)!=(self.extract_until_scene_id is None):
            raise ValueError(RANGE_BOTH_ENDS)
        if self.extract_scope!='all' and self.mode!='character_extract':
            raise ValueError(PLACES_ONLY_EXTRACT)
        if self.mode=='character_extract' and self.scene_id is not None:
            raise ValueError('Пошук персонажів належить усьому твору, не окремій сцені')
        if self.entities_plan_fingerprint is not None and self.mode!='memory_entities':
            raise ValueError('Відбиток плану розмітки дозволений лише для розмітки сутностей')
        if self.mode=='memory_entities' and self.scene_id is not None:
            raise ValueError('Розмітка сутностей належить усьому твору, не окремій сцені')
        if self.memory_facts_plan_fingerprint is not None and self.mode!='memory_facts':
            raise ValueError('Відбиток плану доповнення дозволений лише для доповнення пам’яті')
        if (self.fact_check_plan_fingerprint is not None or self.fact_check_again) and self.mode!='fact_check':
            raise ValueError('Відбиток плану й повторна перевірка дозволені лише для перевірки фактів')
        if self.setting_plan_fingerprint is not None and self.mode!='place_setting':
            raise ValueError(SETTING_FINGERPRINT_ONLY)
        if self.compare_plan_fingerprint is not None and self.mode!='place_compare':
            raise ValueError(COMPARE_FINGERPRINT_ONLY)
        if self.mode!='literary' and (self.literary_plan_fingerprint is not None or self.literary_source is not None
                or self.literary_scope!='all' or self.literary_reading is not None or self.literary_overview):
            raise ValueError(LITERARY_ONLY)
        if (self.literary_source is not None and self.scene_id is None
                or self.literary_reading is not None and (self.scene_id is not None or self.literary_scope=='repeats')
                or self.literary_overview and (self.literary_scope=='repeats' or self.literary_reading=='book')):
            raise ValueError(LITERARY_OPTIONS)
        if self.mode=='literary' and self.literary_plan_fingerprint is None:
            raise ValueError(LITERARY_PLAN_REQUIRED)
        if self.audit_scope=='story':
            if self.scene_id is not None:
                raise ValueError('Валідація книги належить усьому твору, не окремій сцені')
            if self.audit_plan_fingerprint is None:
                raise ValueError('Спершу перегляньте план валідації книги')
        if self.budget_limit_usd is not None:
            from .billing.models import money
            money(self.budget_limit_usd)
        if (self.mode in {'stage','scene','remaining','rebuild_memory','classify','edit_loop','memory_carry'}
                or self.audit_scope=='scene') and not self.scene_id:
            raise ValueError('Оберіть початкову сцену')
        if self.mode=='stage' and not self.stage:
            raise ValueError('Оберіть етап')
        if self.mode=='classify' and (not self.proposal_attempt_id or not self.proposal_fingerprint):
            raise ValueError('Оберіть точну пропозицію Стиліста')
        return self


class Run(DomainModel):
    id: str
    story_id: str
    request_id: str
    request: RunRequest
    state: str = 'queued'
    tasks: list[dict]
    cursor: int = 0
    error: str | None = None
    warning: str | None = None
    impact: dict | None = None
    editor_loop: dict | None = None
    editor_loops: dict[str,dict] = Field(default_factory=dict)
    planned_telemetry: dict | None = None
    cancelled_before_enqueue: bool = False
    # MCP-BRIDGE-S50: 'mcp' for a run the bridge started; the bridge may cancel only those.
    origin: Literal['mcp'] | None = None
    # VALID-LINKS: where an audit run stopped — scene_id, link, outcome, verdict_id, reason.
    # MEMORY-CARRY: where a carry run stopped — failed_scene_id + memory_id (the memory head it could not carry), or
    # stopped_scene_id for a merge that must be confirmed; reason and detail for the author.
    checkpoint: dict | None = None
    # DRAFT-CHAIN: by role, the model, limits and rates the author agreed to for the steps of the chain; never in an API answer.
    chain_executors: dict | None = Field(default=None,exclude_if=lambda value: value is None)
    # STAGE-AUTO-RETRY (spec 2026-12-20 §2): the targets (scene_id, or 'prepare') that spent their one automatic retry.
    auto_retried: list[str] = Field(default_factory=list)
    created_at: str = Field(default_factory=now)


def run_summary(run: Run) -> dict:
    """Коротка форма запуску для списку `/api/stories/{id}/runs`; повний запуск лише в `/api/runs/{id}`."""
    impact = {key: run.impact[key] for key in ('protocol', 'phase') if key in run.impact} if run.impact else None
    return {'id': run.id, 'story_id': run.story_id, 'request_id': run.request_id, 'state': run.state,
            'created_at': run.created_at, 'request': run.request.model_dump(mode='json'), 'impact': impact}


class RunEvent(DomainModel):
    run_id: str
    seq: int
    type: str
    data: dict
    created_at: str = Field(default_factory=now)
