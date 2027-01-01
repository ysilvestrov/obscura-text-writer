"""MCP-BRIDGE stdio server: twenty-seven tools mapped onto the loopback HTTP API of a running Obscura.

The bridge holds no data, keys or prompts of its own. Every tool but get_guide is one HTTP request; get_guide reads
the Obscura skills shipped next to the bridge (CLAUDE-SKILLS); Obscura's own checks
(revision, context fingerprint, language lock, import limits) decide, and their messages reach the chat as tool errors.
"""
import argparse
import base64
import copy
import hashlib
import json
import os
import re
import stat
import sys
import threading
import uuid
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

import httpx
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from .. import skill_bundles
from .. import paths
from ..characters.extract_plan import EXTRACT_PLAN_CHANGED, EXTRACT_PROSE_CHANGED
from ..generation.entities_plan import ENTITIES_PLAN_CHANGED
from ..generation.memory_build import MEMORY_PLAN_CHANGED
from ..generation.setting_plan import COMPARE_PLAN_CHANGED, SETTING_PLAN_CHANGED
from ..publication_models import PublicationData
from . import character_changes
from .edition import edition_refusal
from .launch import DEFAULT_URL, Connection, ObscuraUnavailable
from ..roles import ROLES

LOOPBACK = {'127.0.0.1', 'localhost', '::1'}
FALLBACK_CLIENT = 'MCP client'
TOOLS = ('list_stories', 'get_story', 'get_scene_context', 'get_scene_text', 'import_plan_and_characters', 'save_draft', 'next_steps',
         'create_story', 'get_templates', 'update_story', 'update_plan_preamble', 'add_scene', 'update_scene', 'open_ghost_mode',
         'get_publication', 'update_publication', 'add_signature', 'upload_cover', 'generate_cover', 'export_book',
         'get_settings', 'update_settings', 'apply_role_preset', 'get_stage_task', 'save_stage_result', 'start_run', 'get_run', 'get_guide',
         'import_manuscript', 'keep_scene_memory', 'get_characters', 'update_characters', 'accept_character_proposal',
         'get_fact_findings', 'open_character_search', 'set_memory_limit')
# VALID-MEMORY: a memory link without a fingerprint has nothing to keep; the reason names the author's next step.
KEEP_REFUSALS = {
    'carry_pending': 'Пам’ять сцени переноситься на нову пам’ять попередньої сцени — дочекайтеся завершення переносу (get_story)',
    'carry_failed': 'Пам’ять сцени не перенесено на нову пам’ять попередньої сцени, і рішення її не залишить — створіть нову пам’ять цієї сцени',
    'discrepancy': 'Ревізор знайшов можливу розбіжність пам’яті з прозою: рішення ухвалює автор в Obscura (панель «Узгодженість сцени»)',
    None: 'У сцени немає пам’яті й прози, яку можна залишити: спершу створіть пам’ять сцени',
}
MATERIALS = ('plan', 'brief', 'draft', 'prose', 'memory')
STAGES = ('brief', 'edit', 'memory', 'place_setting', 'place_compare', 'literary', 'memory_entities', 'character_extract')
STORY_STAGES = ('memory_entities', 'character_extract')  # walk a story: story_id, never scene_id
RUN_ACTIONS = ('brief', 'draft', 'edit', 'memory', 'publication_suggest', 'audit', 'rebuild_memory', 'character_extract',
               'memory_entities', 'memory_facts', 'fact_check', 'place_setting', 'place_compare', 'literary')
CHAT_WRITES = 'Твір у режимі «пише чат»: напишіть текст самі (get_stage_task, save_draft)'
AUDIT_FINGERPRINT = 'Для запуску audit передайте plan_fingerprint із показаного авторові перегляду (start_run без confirm)'
UNTIL_REBUILD_ONLY = 'until_scene_id задається лише для rebuild_memory і character_extract'
FROM_EXTRACT_ONLY = 'from_scene_id задається лише для character_extract'
EXTRACT_BOTH_ENDS = 'Для character_extract передайте обидві межі діапазону: from_scene_id і until_scene_id'
MEMORY_FINGERPRINT = 'Для запуску rebuild_memory передайте plan_fingerprint із показаного авторові перегляду (start_run без confirm)'
MEMORY_PLAN_STALE = 'План побудови пам’яті змінився після перегляду: викличте start_run без confirm, покажіть авторові новий перегляд і дочекайтеся згоди'
EXTRACT_FINGERPRINT = 'Для запуску character_extract передайте plan_fingerprint із показаного авторові перегляду (start_run без confirm)'
CHAT_EXTRACT_FINGERPRINT = ('Для відкриття пошуку передайте plan_fingerprint із показаного авторові перегляду '
                            '(open_character_search без confirm)')
CHAT_EXTRACT_STALE = ('План пошуку змінився після перегляду: викличте open_character_search без confirm, покажіть авторові '
                      'новий перегляд і повторіть з його plan_fingerprint')
CHAT_EXTRACT_PROSE = ('Проза сцени, яку пошук ще не прочитав, змінилася: відкрийте пошук заново — open_character_search(scope={scope}) '
                      'без confirm, згода автора, потім з confirm=true, plan_fingerprint і restart=true')
MEMORY_RESULT_SCENE = 'Зберігайте пам’ять зі scene_id із завдання (get_stage_task дає його в scene_id)'
EXTRACT_PLAN_STALE = ('План пошуку персонажів змінився після перегляду: викличте start_run без confirm, покажіть авторові новий '
                      'перегляд і дочекайтеся згоди')
SCOPE_EXTRACT_ONLY = 'scope задається лише для character_extract'
SETTING_FINGERPRINT = 'Для запуску place_setting передайте plan_fingerprint із показаного авторові перегляду (start_run без confirm)'
SETTING_PLAN_STALE = ('План запису обстановки змінився після перегляду: викличте start_run без confirm, покажіть авторові новий '
                      'перегляд і дочекайтеся згоди')
COMPARE_FINGERPRINT = 'Для запуску place_compare передайте plan_fingerprint із показаного авторові перегляду (start_run без confirm)'
COMPARE_PLAN_STALE = ('План звірки обстановки змінився після перегляду: викличте start_run без confirm, покажіть авторові новий '
                      'перегляд і дочекайтеся згоди')
# action: (preview path, fingerprint field, consent missing, the queue's refusal of a changed plan, what the chat hears)
SETTING_RUNS = {
    'place_setting': ('place-setting', 'setting_plan_fingerprint', SETTING_FINGERPRINT, SETTING_PLAN_CHANGED, SETTING_PLAN_STALE),
    'place_compare': ('place-compare', 'compare_plan_fingerprint', COMPARE_FINGERPRINT, COMPARE_PLAN_CHANGED, COMPARE_PLAN_STALE)}
# LOCATION-ENTRIES §4.1: the skips whose task removes what an earlier `place_setting` of the scene wrote.
WAITING_SHOWN = 10  # LOCATION-ENTRIES: the waiting scene ids `next_steps` names; the rest are counted («і ще N»)
SETTING_TRACES = {'no_places': 'Сцена тепер без місць', 'flashback': 'Сцена тепер флешбек',
                  'bible': 'Твір тепер біблія серії'}
ENTITIES_FINGERPRINT = 'Для запуску memory_entities передайте plan_fingerprint із показаного авторові перегляду (start_run без confirm)'
ENTITIES_PLAN_STALE = ('План розмітки сутностей змінився після перегляду: викличте start_run без confirm, покажіть авторові новий '
                       'перегляд і дочекайтеся згоди')
# MCP-BRIDGE-S58: action -> (path of the preview, field of the plan fingerprint, refusal of a changed plan).
FACT_RUNS = {
    'memory_facts': ('memory-facts', 'memory_facts_plan_fingerprint', 'План доповнення пам’яті змінився; перегляньте знову'),
    'fact_check': ('fact-check', 'fact_check_plan_fingerprint', 'План перевірки фактів змінився; перегляньте знову'),
}
# LITERARY-EDITOR: the review by the Obscura model; its choices belong to no other action.
LITERARY_FINGERPRINT = 'Для запуску literary передайте plan_fingerprint із показаного авторові перегляду (start_run без confirm)'
LITERARY_PLAN_CHANGED = 'План літературного редагування змінився; перегляньте знову'  # `literary_plan.PLAN_CHANGED`
LITERARY_PLAN_STALE = ('План літературної перевірки змінився після перегляду: викличте start_run без confirm, покажіть авторові новий '
                       'перегляд і дочекайтеся згоди')
LITERARY_ONLY = 'reading, overview і scope=repeats задаються лише для literary'
LITERARY_SCOPES = 'Для literary scope — all або repeats'
LITERARY_PREVIEW = ('ready', 'scope', 'reading', 'scenes', 'skipped', 'model', 'calls', 'series', 'overview', 'cost', 'plan_fingerprint')
FACT_PREVIEW = ('warnings', 'scenes', 'skipped', 'calls_bound', 'cost', 'measured', 'experimental', 'model', 'models', 'untagged',
                'prompt_json', 'warning', 'limits_hint', 'plan_fingerprint')
FACT_FINGERPRINT = 'Для запуску {action} передайте plan_fingerprint із показаного авторові перегляду (start_run без confirm)'
FACT_PLAN_STALE = ('План змінився після перегляду: викличте start_run без confirm, покажіть авторові новий перегляд і дочекайтеся '
                   'згоди')
IRREVERSIBLE = ('Дія незворотна для теки даних: після запуску старіша Obscura її не відкриє, повернення — лише з резервної копії. '
                'Скажіть це авторові разом із переглядом')
NOT_PROOF = 'Порожній список не доводить, що суперечностей немає'
MEMORY_NOTHING = 'Усі сцени вже мають чинну пам’ять: будувати нічого'
OUTLINE_DRAFT_ONLY = 'Варіант конспекту — лише для етапу чернетки'
AUTHOR_RUNS = ('Твір у режимі «Пишу сам»: прозу пише автор, а з чату Obscura запускає лише перевірку зв’язків, пошук '
               'персонажів, розмітку сутностей пам’яті, запис обстановки сцен, літературну перевірку, доповнення пам’яті й перевірку фактів. Завдання й пам’ять сцени проходьте з чату: get_stage_task(stage=brief) чи get_stage_task(stage=memory) '
               'і save_stage_result; або автор перемикає режим твору в налаштуваннях Obscura')
MEMORY_CHAT_PATH = ('Твір у режимі «пише чат»: Obscura не запускає побудову пам’яті. Проходьте сцени по черзі з чату: '
                    'get_stage_task(stage=memory) і save_stage_result; або автор перемикає режим твору в налаштуваннях Obscura')
# IO_REPARSE_TAG_SYMLINK and IO_REPARSE_TAG_MOUNT_POINT; other tags (OneDrive, dedup) are ordinary files for the reader.
LINK_REPARSE_TAGS = (0xA000000C, 0xA0000003)
MANUSCRIPT_EXTENSIONS = ('.docx', '.md', '.txt')
MANUSCRIPT_MAX_BYTES = 20 * 1024 * 1024
MANUSCRIPT_BASE64_MAX = 2 * 1024 * 1024
# The mapping type of the kept manuscript previews; a test replaces it with one that checks the lock on every access.
PREVIEW_STORE = dict
MANUSCRIPT_PREVIEW_KEYS = ('import_id', 'fingerprint', 'file_name', 'title_suggestion', 'chapter_source', 'scenes', 'parts',
                           'front_matter', 'warnings', 'tracked_changes', 'edition')
MANUSCRIPT_REPEAT = 'Перегляд рукопису застарів або втрачений: викличте import_manuscript без confirm ще раз'
MANUSCRIPT_CACHE = 8
MEMORY_SERIES_HINT = ('Попередня книга серії вже має пам’ять, а ця ще не взяла з неї знімок початку. Оновлення робить автор у вікні '
                      'Obscura («Оновити з попередньої книги» в діалозі побудови пам’яті); запропонуйте це до запуску. Без оновлення '
                      'пам’ять не враховуватиме попередню книгу')
MEMORY_APPROVAL = 'Попередня пам’ять потребує вашого підтвердження в Obscura: відкрийте сцену й підтвердьте використання пам’яті'
# EDITOR-CARRY: the prose editor behind a stopped memory carry; the app starts it as an edit loop after the author's consent.
EDITOR_APPROVAL = ('Перенос пам’яті зупинився на сцені «{p0}», і редактор потребує згоди автора на стару пам’ять: '
                   'запустіть редактора цієї сцени в Obscura')
LANGUAGES = ('uk', 'en')
PUBLICATION_FIELDS = tuple(PublicationData.model_fields)
EXPORT_FORMATS = ('fb2', 'epub', 'pdf', 'md', 'txt', 'docx', 'rtf')
COVER_EXTENSIONS = ('.png', '.jpg', '.jpeg')
COVER_MAX_BYTES = 10 * 1024 * 1024
COVER_PALETTES = ('ink', 'paper', 'wine', 'forest')
DRIVE_REMOTE = 4
SETTINGS_SECTIONS = ('writing',) + ROLES
WRITING_FIELDS = ('target_words', 'ending_goal', 'genre', 'tone', 'point_of_view', 'tense', 'rules', 'previous_tail_chars', 'tone_sample')
PROVIDER_FIELDS = ('provider', 'model', 'base_url', 'timeout', 'response_mode', 'include_usage', 'local_disable_thinking',
                   'venice_include_system_prompt', 'venice_disable_thinking', 'venice_reasoning_effort', 'openrouter_reasoning_effort',
                   'anthropic_effort', 'openai_reasoning_effort')
# Fields that only one provider accepts: a provider switch that does not pass them drops them.
PROVIDER_ONLY_FIELDS = ('openrouter_reasoning_effort', 'anthropic_effort', 'openai_reasoning_effort')
ROLE_FIELDS = ('context_tokens', 'max_output_tokens', 'max_input_chars', 'temperature', 'future_plan_mode', 'future_plan_count', 'stop_sequences')
EDITOR_FIELDS = ('edit_mode', 'edit_review', 'edit_pass_limit')
DEFAULT_KEYS = ('OPENROUTER_API_KEY', 'VENICE_API_KEY', 'ANTHROPIC_API_KEY', 'OPENAI_API_KEY')
MODELS_LIMIT = 200
# update_scene: null is a real plan_version_id (the scene has no plan version yet), so "not given" needs its own value.
NOT_GIVEN = ''
# WRITING-MODE: the server limits only requests that carry this header; the bridge sends it on every request.
BRIDGE_HEADERS = {'X-Obscura-Client': 'mcp'}
STORY_STEPS = (('title', 'PATCH', ''), ('language', 'PUT', '/language'), ('content_rating', 'PUT', '/content-rating'))
INSTRUCTIONS = ('Obscura — локальний редактор історій. Прочитайте контекст сцени (get_scene_context) і поточну чернетку '
                '(get_scene_text з material=draft), напишіть чернетку мовою сцени й збережіть її через save_draft з revision і '
                'context_fingerprint з контексту та draft_version_id з прочитаної чернетки. Переписуючи чернетку, беріть саме '
                'прочитаний текст: у ньому можуть бути правки автора. Конфлікт 409 означає, що сцена чи чернетка змінилася: '
                'прочитайте їх знову. Новий твір: create_story → get_templates → import_plan_and_characters (план, персонажі й, за бажанням, локації за шаблоном) '
                '→ get_story. План сцени переписуйте лише поверх прочитаного: plan_version_id з get_scene_text(material=plan). '
                'Публікація: get_publication → update_publication (лише змінені поля, revision з прочитаного) → export_book. '
                'Налаштування: get_settings → update_settings (один розділ, fingerprint з прочитаного). '
                'Картки персонажів: get_characters → update_characters без confirm (перегляд) → показати авторові → той самий виклик '
                'з confirm=true; залежні сцени позначає неперевіреними лише mark_unchecked=true за відповіддю автора. '
                'Імпорт локацій (import_plan_and_characters з locations_markdown): спершу спитайте автора, чи позначити '
                'неперевіреними сцени, яким файл змінить показані відомості, і передайте відповідь як mark_unchecked. '
                'Етапи brief, edit, memory, place_setting і place_compare: get_stage_task (інструкції й матеріал, як для моделі Obscura) → відповідь у форматі '
                'result_format → save_stage_result з task_fingerprint; інструкції чернетки — поле instructions у get_scene_context. '
                'place_setting — стала обстановка місць сцени (підлога, стіни, меблі) з її прози в картки локацій; це окреме завдання '
                'після пам’яті сцени, яке пропонує next_steps; skipped у завданні — етап для сцени не потрібен (message каже чому). '
                'Сцени, що чекають на обстановку (етап ще не проходив або має пройти знову), записує start_run(action=place_setting): '
                'усі без scene_id або одну зі scene_id, у будь-якому режимі, перегляд без confirm, згода автора, запуск із plan_fingerprint; у режимах «chat» і '
                '«author» чат може пройти їх і сам завданнями get_stage_task(stage=place_setting) — їх називає next_steps. '
                'place_compare — звірка нових відомостей із прози сцени з тими, що вже діють у її місцях: несумісні стають суперечностями, '
                'які вирішує автор на сторінці «Локації». Правила ті самі, що в place_setting: start_run(action=place_compare) у будь-якому режимі або завдання чату. '
                'Режим твору (writing_mode у get_story): «chat» — тексти пише чат; «obscura» — тексти пишуть моделі Obscura, '
                'і save_draft та етапи з чату відхиляються, а етап чи пропозицію картки запускає start_run (спершу перегляд без confirm, '
                'запуск — лише після згоди автора; стан — get_run). Перевірку зв’язків Ревізором (start_run з action=audit: сцена зі '
                'scene_id або вся книга без нього) можна запускати в будь-якому режимі, бо Ревізор не пише тексту твору. '
                '«author» («Пишу сам») — прозу пише автор: чат читає контекст, проходить з чату завдання й пам’ять сцени '
                '(get_stage_task і save_stage_result для brief, memory, place_setting і place_compare) і запускає перевірку зв’язків, пошук персонажів, розмітку сутностей пам’яті, запис і звірку обстановки сцен, доповнення пам’яті й перевірку фактів, '
                'але save_draft, редактура й інші запуски start_run відхиляються. '
                'Режим змінює лише автор у налаштуваннях твору. '
                'Готовий рукопис (.docx, .md, .txt): import_manuscript без confirm — перегляд сцен, показати авторові, потім з confirm=true '
                '(створює нову книгу без моделей і без пам’яті); далі start_run(action=rebuild_memory): перегляд вартості, згода автора, '
                'запуск із plan_fingerprint (лише у творі «obscura»). '
                'Якщо в імпортованої книги ще немає карток персонажів, перед побудовою пам’яті запропонуйте пошук персонажів: '
                'start_run(action=character_extract) — перегляд без confirm, згода автора, запуск із plan_fingerprint (у будь-якому режимі); '
                'коли запуск завершено, перегляньте пропозицію в get_run і прийміть вибране через accept_character_proposal '
                '(спершу без confirm, потім з confirm=true). '
                'Прохід лише по місцях — start_run(action=character_extract, scope=places) або open_character_search(scope=places): '
                'модель чи чат читає прозу й плани сцен і пропонує місця сцен, відомості обстановки місць (entries) і розбіжності '
                '(conflicts), без карток персонажів; вибране приймає accept_character_proposal(entries, conflicts). Пропозиція одна на '
                'книгу: get_run показує її proposal_scope. '
                'Старі записи пам’яті без учасників і локацій розмічає start_run(action=memory_entities): без scene_id, у будь-якому '
                'режимі, перегляд без confirm, згода автора, запуск із plan_fingerprint, результат у get_run (memory_entities.summary); '
                'розмітку можна зробити й самим чатом: get_stage_task(stage=memory_entities, story_id, after?) → відповідь у '
                'result_format → save_stage_result(stage=memory_entities, story_id, after, task_fingerprint), далі з next_after, '
                'доки він не стане null. '
                'Пошук персонажів можна зробити й самим чатом, без моделі Obscura: open_character_search без confirm — перегляд, '
                'згода автора, з confirm=true і plan_fingerprint → get_stage_task(stage=character_extract, story_id) → відповідь у '
                'result_format → save_stage_result(stage=character_extract, story_id, task_fingerprint), доки done не стане true; '
                'далі пропозиція — у get_run(run_id) і accept_character_proposal, як після start_run. Пам’ять до межі будує чат так само: '
                'set_memory_limit (перегляд, згода автора, confirm=true) → get_stage_task(stage=memory, story_id) → '
                'save_stage_result(stage=memory, scene_id із завдання), доки done не стане true; done=true дає place_setting_scene_ids — '
                'сцени, для яких далі можна пройти get_stage_task(stage=place_setting, scene_id). '
                'Доповнення пам’яті сталими фактами (start_run(action=memory_facts)) і перевірка фактів на суперечності '
                '(start_run(action=fact_check)) — у будь-якому режимі, для сцени зі scene_id або всієї книги: перегляд без confirm, '
                'згода автора, запуск із plan_fingerprint, підсумок у get_run; знахідки — get_fact_findings (лише читання). '
                'Відхиляє знахідки й змінює поріг довіри тільки автор в Obscura. '
                'Літературна перевірка — у будь-якому режимі твору: зауваги з дослівними цитатами й повтори фраз між сценами стають '
                'коментарями чернетки, проза й текст чернетки не змінюються. Сам чат, без моделі Obscura й без грошей: '
                'get_stage_task(stage=literary, scene_id) → {"notes": […]} → save_stage_result; сцени проходьте по порядку й '
                'тримайте прочитані в розмові, для однієї сцени спершу прочитайте попередні з earlier_scenes. Зауваги з unplaced '
                'місця не знайшли: щоб виправити цитати, візьміть завдання знову й надішліть повний список зауваг, бо збереження '
                'замінює попереднє. Ті, що лишилися в unplaced, покажіть авторові повністю: ніде більше їх немає. Моделлю Obscura — start_run(action=literary): сцена зі scene_id або вся книга, перегляд без '
                'confirm, згода автора, запуск із plan_fingerprint, підсумок у get_run. '
                'Після сцени чи твору дайте людині посилання з next_steps, щоб читати й правити твір у вікні Obscura. '
                'Якщо скіл Obscura (start-story, draft-scene, publish, revise, series-bible, setup-models) у вас не підключено, спершу '
                'викличте get_guide з назвою задачі й дотримуйтеся отриманих кроків; якщо підключено — не викликайте. Скіл revise — правка вже написаного твору (зміна факту, локальна правка).')
START_STORY = ('Допоможіть людині написати історію з Obscura. Задум: {idea}\n'
               '1. Розпитайте про задум коротко й створіть твір: create_story з writing_mode="chat" (тексти пишете ви).\n'
               '2. Візьміть шаблони плану, персонажів і локацій (get_templates), заповніть їх разом із людиною; локації — за бажанням.\n'
               '3. Імпортуйте план, персонажів і локації (import_plan_and_characters) і перевірте сцени (get_story).\n'
               '4. Для кожної сцени: get_scene_context і get_scene_text(material=draft), напишіть чернетку мовою сцени, '
               'збережіть її через save_draft.\n'
               '5. Після сцени чи всього твору викличте next_steps і запропонуйте людині відкрити посилання: у вікні Obscura '
               'вона читає й править текст. Нову історію можна почати тут же, у чаті.')
START_STORY_IDEA = 'Задум автора: {idea}\n\n'
NO_GUIDE = 'Провідник недоступний у цій збірці: скілів Obscura немає поруч із мостом'
DEFAULT = object()


def check_url(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme != 'http' or parts.hostname not in LOOPBACK:
        raise SystemExit(f'storygen-mcp працює лише з локальною Obscura (http://127.0.0.1, localhost або [::1]), а не {url}')
    return url


def client_label(name: str | None) -> str:
    cleaned = re.sub(r'[^A-Za-z0-9 ._-]', '', name or '').strip()[:64].strip()
    return cleaned or FALLBACK_CLIENT


def scene_state(scene: dict, status: dict | None) -> str:
    """sceneStatusKey of web/static/workspace-status.js in the words MCP clients already know (VALID-LINKS):
    valid → prose, unchecked and discrepancy → needs_review. `status` is the scene's material_status row; the
    validity and links themselves go to the client as separate fields. An outline draft head without prose is
    `outline` (SCENE-OUTLINE-S11), as in the scene list."""
    heads = scene.get('heads') or {}
    status = status or {}
    if not heads.get('prose') and not heads.get('draft'):
        return 'no_text' if heads.get('brief') else 'not_started'
    if not heads.get('prose') and status.get('draft_form') == 'outline':
        return 'outline'
    validity = status.get('validity')
    if validity in {'unchecked', 'discrepancy'}:
        return 'needs_review'
    if validity == 'valid':
        return 'prose'
    if scene.get('needs_review') or status.get('prose') == 'pending':
        return 'needs_review'
    return 'prose' if heads.get('prose') else 'draft'


IDENTIFIER = re.compile(r'[A-Za-z0-9_-]{1,64}')


def identifier(value: str) -> str:
    """IDs go into URL paths: only the repository's ID alphabet, so `..`, `/` or `?` cannot reach another endpoint."""
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise ToolError(f'Недопустимий ідентифікатор: {str(value)[:80]!r}')
    return value


def _remote_drive(path: str) -> bool:
    if os.name != 'nt':
        return False
    import ctypes
    drive = os.path.splitdrive(path)[0]
    return ctypes.windll.kernel32.GetDriveTypeW(drive + '\\') == DRIVE_REMOTE


def local_cover_path(file_path: str) -> str:
    """MCP-BRIDGE-S29: a cover is read only from a local disk; network and device paths are refused before any file access."""
    raw = file_path if isinstance(file_path, str) else ''
    network = ToolError('Обкладинка має лежати на локальному диску: мережеві шляхи й шляхи пристроїв не приймаються')
    if raw.replace('/', '\\').startswith('\\\\'):
        raise network
    if not os.path.splitext(raw)[1].lower() in COVER_EXTENSIONS:
        raise ToolError('Обкладинка — файл .png, .jpg або .jpeg')
    absolute = re.match(r'[A-Za-z]:[\\/]', raw) if os.name == 'nt' else os.path.isabs(raw)
    if not absolute:
        raise ToolError('Вкажіть повний шлях до файла обкладинки' + (' з літерою диска' if os.name == 'nt' else ''))
    real = paths.real(raw)
    if real.replace('/', '\\').startswith('\\\\') or _remote_drive(real):
        raise network
    try:
        info = os.stat(real)
    except OSError as error:
        raise ToolError(f'Файл обкладинки не знайдено: {raw}') from error
    if not stat.S_ISREG(info.st_mode):
        raise ToolError(f'Обкладинка має бути звичайним файлом: {raw}')
    if info.st_size > COVER_MAX_BYTES:
        raise ToolError('Обкладинка має бути до 10 MiB')
    return real


def local_manuscript_path(file_path: str) -> tuple[str, os.stat_result]:
    """R-48 §6: a manuscript is read only from a local disk: a regular .docx, .md or .txt file of at most 20 MiB, not a link.
    Every check runs before the file is opened. ONLY the last path component is checked for being a symbolic link or a
    junction (reparse tag symlink or mount point; cloud placeholders such as OneDrive are accepted); parent components are
    not checked, so 8.3 short names and subst drives work. Returns the path and its `lstat`, which the reader compares
    with the opened handle (the file cannot be swapped between check and read)."""
    raw = file_path if isinstance(file_path, str) else ''
    if raw.replace('/', '\\').startswith('\\\\'):
        raise ToolError('Рукопис має лежати на локальному диску: мережеві шляхи й шляхи пристроїв не приймаються')
    if os.path.splitext(raw)[1].lower() not in MANUSCRIPT_EXTENSIONS:
        raise ToolError('Рукопис — файл .docx, .md або .txt')
    if not (re.match(r'[A-Za-z]:[\\/]', raw) if os.name == 'nt' else os.path.isabs(raw)):
        raise ToolError('Вкажіть повний шлях до файла рукопису' + (' з літерою диска' if os.name == 'nt' else ''))
    try:
        info = os.lstat(raw)
    except OSError as error:
        raise ToolError(f'Файл рукопису не знайдено: {raw}') from error
    if Path(raw).is_symlink() or stat.S_ISLNK(info.st_mode) or getattr(info, 'st_reparse_tag', 0) in LINK_REPARSE_TAGS:
        raise ToolError(f'Рукопис не може бути посиланням: вкажіть сам файл: {raw}')
    if not stat.S_ISREG(info.st_mode):
        raise ToolError(f'Рукопис має бути звичайним файлом, а не каталогом чи пристроєм: {raw}')
    if info.st_size > MANUSCRIPT_MAX_BYTES:
        raise ToolError('Рукопис має бути до 20 MiB')
    if _remote_drive(paths.real(raw)):
        raise ToolError('Рукопис лежить на мережевому диску: скопіюйте його на локальний диск')
    return raw, info


def _detail(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return response.text[:2000]
    if isinstance(body, dict) and 'detail' in body:
        detail = body['detail']
        return detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
    return json.dumps(body, ensure_ascii=False)[:4000]


def _original(response: httpx.Response) -> str:
    """The server's own (untranslated) refusal text: the app sends it beside the localized `detail`."""
    try:
        body = response.json()
    except ValueError:
        return ''
    if isinstance(body, dict):
        value = body.get('detail_original', body.get('detail'))
        return value if isinstance(value, str) else ''
    return ''


def fingerprint(value) -> str:
    """MCP-BRIDGE-S34: the content of one settings section, the same way for reading and for the check before a write."""
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')).hexdigest()


def role_scope(data: dict, role: str) -> dict:
    return {'settings': (data.get('roles') or {}).get(role), 'prompt': (data.get('prompts') or {}).get(role, ''),
            'prepare': data.get('prepare_prompt') if role == 'planner' else None, 'contract': (data.get('prompt_contracts') or {}).get(role)}


def writing_scope(data: dict) -> dict:
    return {'profile': data.get('profile'), 'target_words': (data.get('story') or {}).get('target_words')}


def section_fingerprint(data: dict, section: str) -> str:
    return fingerprint(writing_scope(data) if section == 'writing' else role_scope(data, section))


def preset_fingerprint(data: dict, evaluator: dict | None) -> str:
    """A preset replaces its roles (four, plus the auditor and the literary editor when it has them) and, when it carries one, the evaluator: both are in the check."""
    return fingerprint({'roles': {role: role_scope(data, role) for role in ROLES},
                        'evaluator': {key: value for key, value in evaluator.items() if key != 'block'} if evaluator else None})


def role_fields(role: str) -> tuple[str, ...]:
    return PROVIDER_FIELDS + ROLE_FIELDS + (EDITOR_FIELDS if role == 'editor' else ())


def role_view(settings: dict, role: str) -> dict:
    provider = settings.get('provider') or {}
    return {name: provider.get(name) if name in PROVIDER_FIELDS else settings.get(name) for name in role_fields(role)}


def writing_view(data: dict) -> dict:
    return {'target_words': (data.get('story') or {}).get('target_words'), **{name: (data.get('profile') or {}).get(name) for name in WRITING_FIELDS[1:]}}


def preset_keys(settings: dict) -> list[str]:
    keys = [(settings.get('provider') or {}).get('key_env')]
    classification = settings.get('classification') or {}
    keys.append((classification.get('provider') or {}).get('key_env'))
    return [key for key in keys if key]


def story_series(data: dict) -> dict | None:
    """SERIES: the series of a book in get_story — title, number, start and the snapshot state; None outside a series."""
    series = data.get('series')
    if not series:
        return None
    status = series.get('status') or {}
    return {'title': series['title'], 'number': series['number'], 'bible': bool(series.get('bible')),
            'start': series.get('start'), 'sources': series.get('source_numbers'),
            'status': status.get('state'), 'prequel': bool(status.get('prequel')),
            'resolved_count': len(status.get('resolved') or [])}


def guide_plugin() -> Path | None:
    """The Obscura plugin next to the packaged bridge, or in the source checkout."""
    source = skill_bundles.marketplace_source(frozen=getattr(sys, 'frozen', False), executable=Path(sys.executable),
                                              checkout=paths.resolved(__file__).parents[3])
    return skill_bundles.plugin_root(source)


def build_server(http: httpx.Client | None, client_name: str | None = None, *, connection: Connection | None = None,
                 plugin: Path | None | object = DEFAULT) -> MCPServer:
    """Exactly one of `http` (a fixed client) and `connection` (STORE-MCP: found or started on demand).
    `plugin` is the Obscura skills folder for get_guide; by default it is looked up next to the bridge."""
    if (http is None) == (connection is None):
        raise ValueError('build_server needs exactly one of http and connection')
    found: list[Path | None] = [] if plugin is DEFAULT else [plugin]

    def skills() -> Path | None:
        # Looked up on first use: building the server touches no files.
        if not found:
            found.append(guide_plugin())
        return found[0]

    server = MCPServer('Obscura', instructions=INSTRUCTIONS)

    @server.prompt(name='start_story', title='Почати історію')
    def start_story(idea: str = '') -> str:
        """STORE-MCP-001 S06: the author's idea, then the start-story skill (the short path when the skills are absent)."""
        idea = idea.strip() or 'ще не названо — спитайте людину'
        plugin = skills()
        if plugin is not None:
            try:
                return START_STORY_IDEA.format(idea=idea) + skill_bundles.guide_text(plugin, 'start-story')
            except (OSError, skill_bundles.BundleError):
                pass
        return START_STORY.format(idea=idea)

    @server.tool()
    def get_guide(task: str, reference: str | None = None) -> dict[str, Any]:
        """Кроки Obscura для задачі, якщо скіл Obscura у клієнті не підключено. task: start-story, draft-scene, publish,
        revise (правка вже написаного твору), series-bible або setup-models. Без reference — текст скіла й перелік його довідок; з reference — текст довідки."""
        plugin = skills()
        if plugin is None:
            raise ToolError(NO_GUIDE)
        try:
            if reference is None:
                return {'task': task, 'text': skill_bundles.guide_text(plugin, task),
                        'references': skill_bundles.guide_references(plugin, task)}
            return {'task': task, 'reference': reference, 'text': skill_bundles.guide_reference(plugin, task, reference)}
        except skill_bundles.BundleError as error:
            raise ToolError(str(error)) from error
        except OSError as error:
            raise ToolError(f'{NO_GUIDE} ({type(error).__name__})') from error

    def base() -> str:
        # The address of the Obscura serving now: links the chat hands out follow a restart on another port.
        return connection.base if connection is not None else str(http.base_url).rstrip('/')

    def raw(method: str, path: str, **kwargs) -> httpx.Response:
        try:
            return (connection or http).request(method, path, **kwargs)
        except ObscuraUnavailable as error:
            raise ToolError(str(error)) from error

    def send(method: str, path: str, **kwargs) -> httpx.Response:
        try:
            return raw(method, path, **kwargs)
        except httpx.TransportError as error:
            raise ToolError(f'Obscura не запущено за адресою {base()}: запустіть її і повторіть ({type(error).__name__})') from error

    def edition_hint(detail: str) -> str:
        """STORE-MCP-001 S05: the hint for an edition refusal. `/api/app-info` of the running Obscura is read with each
        refusal (rare), so the trial state (LONG-PROSE-TRIAL) is current; the build marker is not inside the bridge folder."""
        try:
            answer = raw('GET', '/api/app-info')
            info = answer.json() if answer.status_code == 200 else {}
        except (httpx.HTTPError, ToolError, ValueError, AttributeError):
            info = {}
        info = info if isinstance(info, dict) else {}
        trial = info.get('long_prose_trial')
        # WAITLIST-001-S20: after a used trial the hint opens the waitlist labelled store_trial (computed by Obscura);
        # an older Obscura without that field gives its plain waitlist_url.
        used = isinstance(trial, dict) and trial.get('state') == 'used'
        url = (info.get('waitlist_trial_url') if used else None) or info.get('waitlist_url', '')
        return edition_refusal(detail, url if isinstance(url, str) else '', trial if isinstance(trial, dict) else None)

    def edition_check(response: httpx.Response) -> None:
        """An edition refusal becomes a hint about the paid version; any other refusal is left to the caller."""
        if response.status_code in (400, 403, 409, 422):
            original = _original(response)
            if edition_refusal(original, '') is not None:
                raise ToolError(edition_hint(original))

    def request(method: str, path: str, **kwargs):
        response = send(method, path, **kwargs)
        if response.status_code >= 400:
            edition_check(response)
            raise ToolError(f'Obscura відповіла {response.status_code}: {_detail(response)}')
        return response.json()

    def origin_client(ctx: Context | None) -> str:
        if client_name:
            return client_label(client_name)
        try:
            return client_label(ctx.request_context.session.client_params.client_info.name)
        except (AttributeError, ValueError, LookupError):
            return FALLBACK_CLIENT

    @server.tool()
    def list_stories() -> list[dict[str, Any]]:
        """Історії в Obscura (без кошика): id, назва, мова, рейтинг, режим твору (writing_mode: chat, obscura чи author), кількість сцен."""
        return request('GET', '/api/stories')

    @server.tool()
    def get_story(story_id: str) -> dict[str, Any]:
        """Сцени історії по порядку: id, позиція, назва, revision, стан (not_started, no_text, draft, outline — чернетка-конспект без прози, prose,
        needs_review), валідність сцени (valid, unchecked, discrepancy, incomplete) і статуси її зв'язків brief/prose/memory."""
        data = request('GET', f'/api/stories/{identifier(story_id)}')
        materials = data.get('material_status') or {}
        story = data['story']
        # BOOK-STRUCTURE: part and arc of each scene (one implicit part and arc for a flat book).
        arcs = {a['id']: (p, a) for p in (data.get('book_structure') or {}).get('parts', []) for a in p['arcs']}
        none = ({'id': None, 'title': ''}, {'id': None, 'title': ''})

        def place(scene):
            part, arc = arcs.get(scene.get('arc_id'), none)
            return {'part_id': part['id'], 'part_title': part['title'], 'arc_id': arc['id'], 'arc_title': arc['title'],
                    'arc_ids': scene.get('arc_ids') or ([arc['id']] if arc['id'] else [])}
        scenes = [{'id': s['id'], 'position': s['position'], 'title': s['title'], 'revision': s['revision'],
                   'state': scene_state(s, materials.get(s['id'])),
                   'validity': (materials.get(s['id']) or {}).get('validity'),
                   'links': {link: value['status'] for link, value in ((materials.get(s['id']) or {}).get('links') or {}).items()},
                   **place(s)} for s in data['scenes']]
        names = data.get('character_names') or {}
        return {'id': story['id'], 'title': story['title'], 'language': story.get('language'),
                'language_locked': data.get('language_locked'), 'revision': story.get('revision'),
                'content_rating': story.get('content_rating'), 'target_words': story.get('target_words'),
                'writing_mode': story.get('writing_mode', 'chat'), 'series': story_series(data),
                'characters': [{'id': key, 'name': value} for key, value in names.items()], 'scenes': scenes,
                'plan_preamble': plan_preamble(story['id'])}

    def plan_preamble(story_id: str) -> dict[str, Any]:
        # PLAN-PREAMBLE: the plan title and text before the first scene, seen by models in every scene.
        data = request('GET', f'/api/stories/{identifier(story_id)}/plan-preamble')
        return {key: data.get(key) for key in ('text', 'plan_version_id', 'editable')}

    @server.tool()
    def get_scene_context(scene_id: str) -> dict[str, Any]:
        """Усе потрібне для чернетки сцени: план, бриф, картки персонажів, пам’ять попередніх сцен, рейтинг, мова,
        цільова довжина, локації сцени з відомостями місця (locations[{path, entries:[{aspect, text}]}]: aspect — зі закритого списку аспектів, підпис не надсилається; лише відомості, що вміщаються в межу 2000 знаків запиту; локація без показаних відомостей має лише path; сцена без місць не має поля locations), revision і context_fingerprint (обидва передайте
        в save_draft). place_setting_skip — чому етап place_setting для сцени зараз не потрібен (no_places, no_prose, flashback,
        bible, unchanged), або null, коли його можна пройти."""
        return request('GET', f'/api/scenes/{identifier(scene_id)}/writing-context')

    @server.tool()
    def get_scene_text(scene_id: str, material: str, offset: int = 0, max_chars: int = 20000) -> dict[str, Any]:
        """Поточний текст одного матеріалу сцени: plan, brief, draft, prose або memory (таблиця тверджень пам’яті в JSON).
        У рядках memory slot_name — постійне поле героя (clothing — одяг, carried — при собі, location — місце, body —
        тілесний стан, company — з ким), slot_owner — ім'я цього героя; null — запис не є таким полем або картки героя немає.
        Нічого не змінює й не коштує грошей. Повертає version_id поточної версії (null, якщо матеріалу немає) — для draft
        передайте його в save_draft як draft_version_id. Довгий текст приходить частинами: читайте далі з next_offset, доки
        він не стане null; якщо content_sha256 частин різний, матеріал змінився — прочитайте його знову з offset=0."""
        if material not in MATERIALS:
            raise ToolError(f'Невідомий матеріал {str(material)[:40]!r}: оберіть один із {", ".join(MATERIALS)}')
        return request('GET', f'/api/scenes/{identifier(scene_id)}/text/{material}', params={'offset': offset, 'max_chars': max_chars})

    @server.tool()
    def import_plan_and_characters(story_id: str, plan_markdown: str | None = None, characters_markdown: str | None = None,
                                   locations_markdown: str = '', mark_unchecked: bool | None = None) -> dict[str, Any]:
        """Імпортувати план, персонажів і/або локації в Markdown — так само, як форма «Імпорт» в Obscura. Повтор не робиться
        автоматично. proposed_scenes[].character_ids — склад, збережений у створених сценах (також із карток цього самого
        виклику). locations_markdown — файл локацій за шаблоном (get_templates): «## Шлях / Місце», далі рядки «Аспект: текст»;
        відомості діють від початку історії, повтор не дублюється, інший текст підлоги, стін чи стелі стає розбіжністю
        (files[].added_entries, conflicts, skipped_repeats). Сцени із завданням, яким файл локацій змінить показані
        відомості, — dependent_scenes [{id, title}]. Передаючи locations_markdown, спершу спитайте автора, чи позначити такі
        сцени неперевіреними, і передайте відповідь як mark_unchecked (true чи false): після імпорту позначити їх з чату вже
        не можна. marked — кількість позначених сцен."""
        if mark_unchecked is not None and not isinstance(mark_unchecked, bool):
            raise ToolError('mark_unchecked — true або false')
        files = []
        if plan_markdown and plan_markdown.strip():
            files.append(('plan', ('plan.md', plan_markdown.encode('utf-8'), 'text/markdown')))
        if characters_markdown and characters_markdown.strip():
            files.append(('characters', ('characters.md', characters_markdown.encode('utf-8'), 'text/markdown')))
        if locations_markdown and locations_markdown.strip():
            files.append(('locations', ('locations.md', locations_markdown.encode('utf-8'), 'text/markdown')))
        if not files:
            raise ToolError('Передайте план, персонажів або локації')
        result = request('POST', f'/api/stories/{identifier(story_id)}/sources', files=files)
        # VALID-CARDS (import), spec 2026-12-19 §4: the union over the imported locations files, as the import form takes it.
        scenes, cards = [], []
        for file in result.get('files') or []:
            if file.get('status') == 'imported':
                scenes += [id for id in file.get('dependent_scene_ids') or [] if id not in scenes]
                cards += [c['id'] for c in file.get('changed_locations') or [] if c['id'] not in cards]
        if not scenes or not cards:
            return result
        # The import is already written: a failed read of the titles must not hide it.
        try:
            story = send('GET', f'/api/stories/{identifier(story_id)}')
        except ToolError:  # the connection failed: the same as a refusal here
            story = None
        titles = ({scene['id']: scene.get('title', '') for scene in story.json().get('scenes') or []}
                  if story is not None and story.status_code < 400 else {})
        result = {**result, 'dependent_scenes': [{'id': id, 'title': titles.get(id, '')} for id in scenes], 'marked': False}
        if story is None or story.status_code >= 400:
            result['titles_unavailable'] = True
        if not mark_unchecked:
            if mark_unchecked is None:
                result['message'] = ('Файл змінив відомості, які бачать сцени із завданням (dependent_scenes); їх не позначено '
                                     'неперевіреними, бо автор не відповів (mark_unchecked)')
            return result
        # VALID-CARDS: only the author's answer marks scenes; the reason names at most 1000 cards (InvalidationReason).
        try:
            answer = send('POST', f'/api/stories/{identifier(story_id)}/links/invalidate',
                          json={'scene_ids': scenes, 'reason': {'kind': 'location', 'ids': cards[:1000]}})
        except ToolError as error:
            result['message'] = f'Файл імпортовано, але сцени не позначено ({error})'
            return result
        if answer.status_code >= 400:
            result['message'] = (f'Файл імпортовано, але сцени не позначено (Obscura відповіла {answer.status_code}: '
                                 f'{_detail(answer)})')
        else:
            result['marked'] = len(answer.json().get('scene_ids') or [])
        return result

    @server.tool()
    def get_characters(story_id: str) -> dict[str, Any]:
        """Картки персонажів твору повністю: revision (передайте в update_characters), cards (id, name, entries з id, text,
        availability, available_from_scene_id, origin, sources), scenes (id, title, position — для from_scene) і warnings.
        availability: timeless — правда завжди (зовнішність, характер, голос); book_start — яким герой є на початок книги,
        до сцени 1 (вік, стосунки, мета); from_scene — зміна або таємниця, відома від сцени available_from_scene_id. Нічого не змінює й не коштує грошей."""
        data = request('GET', f'/api/stories/{identifier(story_id)}/characters')
        return {key: data.get(key) for key in ('story_id', 'revision', 'cards', 'scenes', 'warnings')}

    def story_language(story_id: str) -> str:
        return next((item.get('language') or 'uk' for item in request('GET', '/api/stories') if item.get('id') == story_id), 'uk')

    @server.tool()
    def update_characters(story_id: str, expected_revision: int, changes: list[dict[str, Any]], confirm: bool = False,
                          mark_unchecked: bool | None = None) -> dict[str, Any]:
        """Змінює картки персонажів поверх прочитаних (revision з get_characters). Грошей не коштує. changes — операції по
        порядку: {"op": "add_character", "name", "entries"?: [{"text", "availability"?, "available_from_scene_id"?}]};
        {"op": "rename", "character_id", "name", "keep_old_name"?: true} — старе ім'я лишається в рядку «Інше ім'я:», тож
        плани зі старим ім'ям працюють; {"op": "set_entry", "character_id", "entry_id"?, "text"?, "availability"?,
        "available_from_scene_id"?} — без entry_id нова відомість; availability — як у get_characters, типово book_start; {"op": "remove_entry", "character_id", "entry_id"}.
        Картку цілком вилучає лише автор в Obscura. Без confirm нічого не записує й повертає перегляд: changes,
        dependent_scenes, unresolved_scenes, warnings. Покажіть його авторові; запис — лише після згоди, тим самим викликом
        з confirm=true. Якщо dependent_scenes не порожній, спитайте автора, чи позначити ці сцени неперевіреними, і
        передайте відповідь як mark_unchecked (true чи false). Зміну, після якої ім'я в плані чи картці перестане
        розпізнаватися (unresolved_scenes), інструмент не запише: спершу виправте плани (update_scene)."""
        identifier(story_id)
        if mark_unchecked is not None and not isinstance(mark_unchecked, bool):
            raise ToolError('mark_unchecked: true або false')
        data = request('GET', f'/api/stories/{story_id}/characters')
        if data['revision'] != expected_revision:
            raise ToolError(f'Obscura відповіла 409: картки чи твір змінено (revision {data["revision"]}, а не {expected_revision}) — '
                            'прочитайте їх знову (get_characters)')
        try:
            # Only a rename may need the story language (a new «Інше ім'я:» line), and the story list is not free to read.
            renames = isinstance(changes, list) and any(isinstance(c, dict) and c.get('op') == 'rename' for c in changes)
            cards = character_changes.apply_changes(data['cards'], changes, story_language(story_id) if renames else 'uk')
        except character_changes.ChangeError as error:
            raise ToolError(str(error)) from error
        body = {'expected_revision': expected_revision, 'cards': cards}
        check = request('POST', f'/api/stories/{story_id}/characters/check', json=body)
        titles = {scene['id']: scene['title'] for scene in data.get('scenes') or []}
        preview = {'revision': expected_revision, 'changes': character_changes.describe(data['cards'], cards),
                   'changed_character_ids': check['changed_character_ids'],
                   'dependent_scenes': [{'id': id, 'title': titles.get(id, '')} for id in check['dependent_scene_ids']],
                   'unresolved_scenes': check['unresolved_scenes'], 'warnings': check['warnings']}
        if not confirm:
            message = 'Покажіть зміни авторові; запис — лише після його згоди, тим самим викликом з confirm=true'
            if check['dependent_scene_ids']:
                message += '. Спитайте також, чи позначити залежні сцени неперевіреними (mark_unchecked)'
            if check['unresolved_scenes']:
                message = 'Цю зміну не буде записано: імена в unresolved_scenes перестануть розпізнаватися. Спершу виправте плани (update_scene)'
            return preview | {'saved': False, 'message': message}
        if check['unresolved_scenes']:
            places = '; '.join(f'«{item["title"][:80]}»: {", ".join(item["problems"])}' for item in check['unresolved_scenes'][:5])
            raise ToolError(f'Після зміни імена не розпізнаються: {places}. Спершу виправте плани (update_scene) або залиште старе ім’я')
        if check['dependent_scene_ids'] and mark_unchecked is None:
            raise ToolError('Зміна зачіпає сцени із завданням: спитайте автора, чи позначити їх неперевіреними, і передайте mark_unchecked')
        saved = request('PUT', f'/api/stories/{story_id}/characters', json=body)
        result = {'saved': True, 'revision': saved['revision'], 'cards': saved['cards'],
                  'changed_character_ids': saved['changed_character_ids'], 'marked': False}
        if mark_unchecked and saved['dependent_scene_ids']:
            # VALID-CARDS: the invalidation takes the fingerprints of the links as they are now, so it goes after the save.
            answer = send('POST', f'/api/stories/{story_id}/links/invalidate', json={
                'scene_ids': saved['dependent_scene_ids'], 'reason': {'kind': 'character', 'ids': saved['changed_character_ids']}})
            if answer.status_code >= 400:
                result['message'] = (f'Картки збережено, але сцени не позначено (Obscura відповіла {answer.status_code}: {_detail(answer)}). '
                                     'Щоб позначити їх, автор зберігає правку цих карток на сторінці «Персонажі» й відповідає «Так»')
            else:
                result['marked'] = len(answer.json().get('scene_ids') or [])
        return result

    previews: dict[str, dict] = PREVIEW_STORE()
    # Tools may run concurrently: every read-modify-write of `previews` holds this lock (review M-11).
    previews_lock = threading.Lock()

    def remember_preview(data: dict, language: str) -> None:
        # The server keeps no list of scenes for a confirm without `scenes`, and a new preview would overwrite the parse
        # settings (and the fingerprint): the bridge keeps the proposal of the preview the author was shown.
        with previews_lock:
            previews.pop(data['import_id'], None)
            previews[data['import_id']] = {'fingerprint': data['fingerprint'], 'language': language, 'scenes': data['scenes'],
                                           'parts': data['parts'], 'front_matter': list(data.get('front_matter') or [])}
            while len(previews) > MANUSCRIPT_CACHE:
                previews.pop(next(iter(previews)))

    def kept_preview(import_id: str) -> dict | None:
        with previews_lock:
            return previews.get(import_id)

    def manuscript_source(file_path: str | None, file_name: str | None, content_base64: str | None) -> tuple[str, bytes]:
        if file_path is not None and content_base64 is not None:
            raise ToolError('Передайте або file_path, або content_base64, не обидва')
        if file_path is not None:
            path, checked = local_manuscript_path(file_path)
            with open(path, 'rb') as handle:
                opened = os.fstat(handle.fileno())
                if (opened.st_ino, opened.st_dev) != (checked.st_ino, checked.st_dev) or not stat.S_ISREG(opened.st_mode):
                    raise ToolError(f'Файл рукопису змінився під час перевірки: повторіть виклик: {path}')
                content = handle.read(MANUSCRIPT_MAX_BYTES + 1)
            if len(content) > MANUSCRIPT_MAX_BYTES:
                raise ToolError('Рукопис має бути до 20 MiB')
            return os.path.basename(path), content
        name = os.path.basename((file_name or '').replace('\\', '/'))
        if os.path.splitext(name)[1].lower() not in MANUSCRIPT_EXTENSIONS:
            raise ToolError('Із content_base64 передайте file_name з розширенням .docx, .md або .txt')
        if len(content_base64) > MANUSCRIPT_BASE64_MAX:
            raise ToolError('content_base64 має бути до 2 MiB; більший файл передайте через file_path')
        try:
            return name, base64.b64decode(content_base64, validate=True)
        except (ValueError, TypeError) as error:
            raise ToolError('content_base64 не є коректним base64') from error

    def manuscript_fields(language: str, chapter_markers, part_markers, chapter_source) -> list:
        fields: list = [('language', (None, language))]
        for key, values in (('chapter_markers', chapter_markers), ('part_markers', part_markers)):
            fields += [(key, (None, value)) for value in values or []]
        if chapter_source is not None:
            fields.append(('chapter_source', (None, str(chapter_source))))
        return fields

    def manuscript_refusal(response: httpx.Response) -> ToolError:
        edition_check(response)
        hint = f'. {MANUSCRIPT_REPEAT}' if response.status_code in (404, 409) else ''
        return ToolError(f'Obscura відповіла {response.status_code}: {_detail(response)}{hint}')

    @server.tool()
    def import_manuscript(file_path: str | None = None, file_name: str | None = None, content_base64: str | None = None,
                          language: Literal['uk', 'en'] | None = None, chapter_markers: list[str] | None = None,
                          part_markers: list[str] | None = None, chapter_source: str | None = None, import_id: str | None = None,
                          confirm: bool = False, fingerprint: str | None = None, title: str | None = None,
                          content_rating: dict[str, int] | str | None = None, scenes: list[dict[str, Any]] | None = None,
                          parts: list[dict[str, Any]] | None = None, include_front_matter: bool = False,
                          series: dict[str, Any] | None = None) -> dict[str, Any]:
        """Імпорт готового рукопису (.docx, .md, .txt) у НОВУ книгу; наявних книг не змінює, моделей не викликає, грошей не коштує.
        Без confirm — перегляд: файл читається або з file_path (повний шлях до локального файла до 20 MiB, не посилання), або з
        file_name + content_base64 (до 2 MiB); з import_id і новими маркерами (chapter_markers, part_markers, chapter_source: auto,
        markers, 1, 2 чи 3) той самий файл розбирається знову, мовою попереднього перегляду, якщо language не передано. Повертає
        import_id, fingerprint, title_suggestion, chapter_source, scenes (start, end — індекси абзаців, title, words, part_index,
        proposed, warnings), parts, front_matter (індекси абзаців вступного тексту: присвята, епіграф; у сцени він потрапляє лише з
        include_front_matter=true), warnings, tracked_changes і edition. Покажіть сцени авторові й дочекайтеся згоди. З confirm=true потрібні import_id, fingerprint і title з показаного
        перегляду: без scenes створюються запропоновані сцени (з include_front_matter=true перша з них починається з вступного
        тексту), або передайте свої межі scenes[{start, title, part_index}] та
        parts[{index, title}] (частини й серії — лише в повній збірці). content_rating — {sexual, violence, themes}. Повертає
        story_id, scene_ids, warnings і next_steps. Мова книги — мова перегляду (інша мова в confirm відхиляється). Пам'ять побудуйте окремо: start_run(action='rebuild_memory')."""
        if not confirm:
            if import_id is not None:
                identifier(import_id)
                if file_path is not None or content_base64 is not None:
                    raise ToolError('Передайте або файл, або import_id')
                name, content = '', b''
            elif file_path is None and content_base64 is None:
                raise ToolError('Передайте file_path, або file_name з content_base64, або import_id попереднього перегляду')
            else:
                name, content = manuscript_source(file_path, file_name, content_base64)
            if language is None and import_id is not None:
                # Review M-7: a re-preview by import_id keeps the language of the preview the author was shown.
                language = (kept_preview(import_id) or {}).get('language')
            files = manuscript_fields(language or 'uk', chapter_markers, part_markers, chapter_source)
            files.append(('import_id', (None, import_id)) if import_id is not None else ('file', (name, content, 'application/octet-stream')))
            response = send('POST', '/api/manuscript-import/preview', files=files)
            if response.status_code >= 400:
                raise manuscript_refusal(response)
            data = response.json()
            result = {key: data.get(key) for key in MANUSCRIPT_PREVIEW_KEYS}
            remember_preview(result, language or 'uk')
            return result
        if not (import_id and fingerprint and title and title.strip()):
            raise ToolError('Для confirm потрібні import_id, fingerprint і title із показаного авторові перегляду')
        identifier(import_id)
        kept = kept_preview(import_id)
        fresh = kept is not None and kept['fingerprint'] == fingerprint
        if language is not None and fresh and language != kept['language']:
            raise ToolError(f"Мова книги ({language}) відрізняється від мови перегляду ({kept['language']}): "
                            'назви сцен залежать від неї; зробіть перегляд з потрібною мовою ще раз')
        language = language or (kept['language'] if fresh else 'uk')
        if scenes is None:
            if kept is None or kept['fingerprint'] != fingerprint:
                raise ToolError(MANUSCRIPT_REPEAT)
            scenes = [{'start': scene['start'], 'title': scene['title'], 'part_index': scene.get('part_index')} for scene in kept['scenes']]
            front = kept.get('front_matter') or []
            if include_front_matter and front and scenes:
                # Cross-review P2: as the browser does, the front matter opens the first scene (the server requires the
                # first boundary at the first included paragraph).
                scenes[0]['start'] = min(scenes[0]['start'], front[0])
        if parts is None and kept is not None and kept['fingerprint'] == fingerprint:
            parts = [{'index': part['index'], 'title': part['title']} for part in kept['parts']]
        if isinstance(content_rating, str):
            try:
                content_rating = json.loads(content_rating)
            except ValueError as error:
                raise ToolError('content_rating — JSON-об’єкт {"sexual": 0, "violence": 0, "themes": 0}') from error
        body: dict[str, Any] = {'fingerprint': fingerprint, 'title': title.strip(), 'language': language, 'scenes': scenes,
                                'parts': parts or [], 'include_front_matter': include_front_matter}
        if content_rating is not None:
            body['content_rating'] = content_rating
        if series is not None:
            body['series'] = series
        response = send('POST', f'/api/manuscript-import/{import_id}', json=body)
        if response.status_code >= 400:
            raise manuscript_refusal(response)
        created = response.json()
        with previews_lock:
            previews.pop(import_id, None)
        story = identifier(created['story_id'])
        return {'story_id': story, 'scene_ids': created['scene_ids'], 'warnings': created.get('warnings') or [],
                'next_steps': (f"Книгу створено без пам'яті. Відкрийте її в Obscura: {base()}/stories/{story}?build_memory=1\n"
                               "1. Перегляньте сцени (get_story) і за потреби додайте картки персонажів.\n"
                               "2. Побудова пам'яті сцен: start_run(action='rebuild_memory', story_id) без confirm — перегляд "
                               "вартості, показати авторові; запуск (confirm=true і plan_fingerprint) лише після його згоди. "
                               "Потрібен режим «пише Obscura»; стан — get_run.")}

    @server.tool()
    def save_draft(scene_id: str, text: str, expected_revision: int, context_fingerprint: str, draft_version_id: str | None,
                   content_format: str = 'markdown', model: str | None = None, ctx: Context | None = None) -> dict[str, Any]:
        """Зберегти чернетку сцени як нову поточну версію з позначкою зовнішнього клієнта; попередня лишається в історії.
        Грошей не коштує. expected_revision і context_fingerprint беруться з get_scene_context, draft_version_id — з
        get_scene_text(material='draft') (null, якщо чернетки ще немає). Якщо сцену чи чернетку змінено після читання,
        Obscura відповість 409."""
        if draft_version_id:
            identifier(draft_version_id)
        origin = {'client': origin_client(ctx), 'model': (model or '')[:128] or None}
        body = {'text': text, 'expected_revision': expected_revision, 'content_format': content_format,
                'external_origin': origin, 'expected_context_fingerprint': context_fingerprint,
                'expected_draft_version_id': draft_version_id or None}
        result = request('POST', f'/api/scenes/{identifier(scene_id)}/draft', json=body)
        version, scene = result.get('version') or {}, result.get('scene') or {}
        return {'version_id': version.get('id'), 'revision': scene.get('revision'), 'external_origin': version.get('external_origin')}

    @server.tool()
    def create_story(title: str, language: str = 'uk', target_words: int = 7000, content_rating: dict[str, int] | None = None,
                     writing_mode: Literal['chat', 'obscura', 'author'] = 'chat') -> dict[str, Any]:
        """Створити новий твір в Obscura. Грошей не коштує; видалити твір можна лише в Obscura. language — uk або en
        (мову можна змінити до першого тексту від моделі чи чату); content_rating — {sexual, violence, themes} з рівнями 0–2.
        Якщо рейтинг перевищує межу цього видання Obscura, твір не створюється. writing_mode — хто пише тексти: chat (типово,
        чат), obscura (моделі Obscura; тоді чат не зберігає чернеток і етапів) або author («Пишу сам»: прозу пише автор,
        моделі й чат не пишуть і не переписують її)."""
        body: dict[str, Any] = {'title': title, 'language': language, 'target_words': target_words, 'writing_mode': writing_mode}
        if content_rating is not None:
            body['content_rating'] = content_rating
        story = request('POST', '/api/stories', json=body)
        return {key: story.get(key) for key in ('id', 'title', 'revision', 'language', 'content_rating', 'target_words', 'writing_mode')}

    @server.tool()
    def get_templates(language: str) -> dict[str, str]:
        """Шаблони плану, персонажів і локацій (uk або en) — ті самі файли, що дає сторінка твору. Нічого не змінює."""
        if language not in LANGUAGES:
            raise ToolError(f'Невідома мова {str(language)[:20]!r}: оберіть uk або en')
        suffix = '' if language == 'uk' else '-en'
        files = {}
        for key, name in (('plan_markdown', 'story-plan'), ('characters_markdown', 'characters'), ('locations_markdown', 'locations')):
            response = send('GET', f'/static/templates/{name}{suffix}.md')
            if response.status_code >= 400:
                raise ToolError(f'Obscura відповіла {response.status_code}: шаблон {name}{suffix}.md недоступний')
            files[key] = response.content.decode('utf-8')
        return {**files, 'hint': 'Заповніть шаблони й передайте їх у import_plan_and_characters: імпорт приймає саме цей формат.'}

    @server.tool()
    def update_story(story_id: str, expected_revision: int, title: str | None = None, language: str | None = None,
                     content_rating: dict[str, int] | None = None) -> dict[str, Any]:
        """Змінити назву, мову й/або рейтинг твору. Грошей не коштує. Зміни виконуються по черзі (назва, мова, рейтинг);
        помилка зупиняє решту й повідомляє applied (застосовано), rejected (відхилено, нічого не змінило), unknown (відповіді
        немає — перечитайте get_story) і not_attempted. Зниження рейтингу робить застарілими тексти вищого рейтингу."""
        values = {'title': title, 'language': language, 'content_rating': content_rating}
        steps = [step for step in STORY_STEPS if values[step[0]] is not None]
        if not steps:
            raise ToolError('Передайте title, language або content_rating')
        path = f'/api/stories/{identifier(story_id)}'
        revision, applied = expected_revision, []
        for index, (field, method, suffix) in enumerate(steps):
            rest = [name for name, *_ in steps[index + 1:]]
            try:
                response = raw(method, path + suffix, json={field: values[field], 'expected_revision': revision})
            except httpx.TransportError as error:
                raise ToolError('Невідомо, чи застосовано крок: перечитайте твір (get_story) перед повтором. ' + json.dumps(
                    {'applied': applied, 'unknown': field, 'not_attempted': rest, 'error': type(error).__name__}, ensure_ascii=False)) from error
            if response.status_code >= 400:
                raise ToolError('Зміну твору зупинено. ' + json.dumps(
                    {'applied': applied, 'rejected': field, 'not_attempted': rest, 'revision': revision,
                     'error': f'Obscura відповіла {response.status_code}: {_detail(response)}'}, ensure_ascii=False))
            revision = response.json()['revision']
            applied.append(field)
        return {'revision': revision, 'applied': applied}

    @server.tool()
    def update_plan_preamble(story_id: str, text: str, plan_version_id: str) -> dict[str, Any]:
        """Замінити вступ плану — назву й текст до першої сцени, які моделі бачать у кожній сцені як глобальні авторські
        вказівки. Грошей не коштує. plan_version_id — з get_story (plan_preamble.plan_version_id); якщо план змінено після
        читання, Obscura відповість 409 — перечитайте get_story. Сцени лишаються ті самі; вступ, що змінив би поділ на сцени
        (заголовок рівня сцен, рядок «Сцена N:»), відхиляється. Після зміни сцени, написані з попереднім вступом,
        потребують перевірки. Серію змінюють у налаштуваннях твору, не тут."""
        identifier(plan_version_id)
        result = request('PUT', f'/api/stories/{identifier(story_id)}/plan-preamble',
                         json={'text': text, 'expected_plan_version_id': plan_version_id})
        return {key: result.get(key) for key in ('changed', 'plan_version_id', 'revision')}

    @server.tool()
    def add_scene(story_id: str, title: str, plan_markdown: str | None = None, position: int | None = None,
                  target_words: int = 1000, character_ids: list[str] | None = None,
                  narrator: dict[str, Any] | None = None) -> dict[str, Any]:
        """Додати сцену до твору (position — місце від 0; без нього — у кінець). Грошей не коштує. Без плану Obscura
        підставить план за зразком попередньої сцени. character_ids — id персонажів із get_story. narrator — оповідач
        сцени: {"person": "first"|"third_limited"|"third_omniscient", "character_id": id героя або null для всезнаючого};
        без нього діє стиль твору. Рядок плану «Оповідач: Юлія, перша особа» має перевагу."""
        body: dict[str, Any] = {'title': title, 'beats': plan_markdown or '', 'target_words': target_words,
                                'character_ids': [identifier(value) for value in character_ids or []]}
        if narrator is not None:
            body['narrator'] = narrator
        if position is not None:
            body['position'] = position
        scene = request('POST', f'/api/stories/{identifier(story_id)}/scenes', json=body)
        return {key: scene.get(key) for key in ('id', 'title', 'position', 'revision')}

    @server.tool()
    def update_scene(story_id: str, scene_id: str, expected_revision: int, plan_markdown: str | None = None,
                     plan_version_id: str | None = NOT_GIVEN, title: str | None = None, target_words: int | None = None,
                     character_ids: list[str] | None = None, prose_language: str | None = None,
                     narrator: dict[str, Any] | None = NOT_GIVEN) -> dict[str, Any]:
        """Змінити план і/або властивості сцени. Грошей не коштує; попередній план лишається в історії версій. План
        переписуйте поверх прочитаного: plan_version_id з get_scene_text(material='plan') обов’язковий разом із планом
        (null, якщо версії плану ще немає). Якщо план змінено після читання, Obscura відповість 409. prose_language — uk, en
        або story (мова твору). narrator — {"person": "first"|"third_limited"|"third_omniscient", "character_id": id або
        null}; null повертає оповідача зі стилю твору."""
        body: dict[str, Any] = {'story_id': identifier(story_id), 'expected_revision': expected_revision}
        given = plan_version_id != NOT_GIVEN
        if plan_markdown is not None:
            if not given:
                raise ToolError('Разом із планом передайте plan_version_id з get_scene_text(material=plan) (null, якщо версії плану немає)')
            if plan_version_id is not None:
                identifier(plan_version_id)
            body['beats'] = plan_markdown
            body['expected_plan_version_id'] = plan_version_id
        elif given:
            raise ToolError('plan_version_id передається лише разом із plan_markdown')
        for key, value in (('title', title), ('target_words', target_words), ('prose_language', prose_language)):
            if value is not None:
                body[key] = value
        if character_ids is not None:
            body['character_ids'] = [identifier(value) for value in character_ids]
        if narrator != NOT_GIVEN:
            body['narrator'] = narrator
        if len(body) == 2:
            raise ToolError('Передайте план або властивість сцени')
        response = send('PATCH', f'/api/scenes/{identifier(scene_id)}', json=body)
        if response.status_code >= 400:
            try:
                applied = response.json().get('plan_applied') is True
            except ValueError:
                applied = False
            note = ' План записано, властивості — ні: перечитайте сцену (get_scene_text, get_story).' if applied else ''
            edition_check(response)
            raise ToolError(f'Obscura відповіла {response.status_code}: {_detail(response)}{note}')
        scene = response.json()
        result = {'id': scene['id'], 'revision': scene['revision'], 'title': scene['title']}
        if plan_markdown is not None:
            # Only the plan the chat itself wrote: a metadata-only update must not hand out the id of an unread plan.
            result['plan_version_id'] = (scene.get('heads') or {}).get('plan')
        return result

    @server.tool()
    def open_ghost_mode(story_id: str, scene_id: str, draft_version_id: str | None = None) -> dict[str, Any]:
        """Посилання, що відкриває в Obscura переписування по пам’яті (Ghost Mode) поточної чернетки сцени. Нічого не
        змінює й не коштує грошей; браузер відкриває автор кліком. draft_version_id (з get_scene_text чи save_draft)
        перевіряється: якщо чернетку вже змінено, посилання не видається, а сторінка й сама не відкриє режим."""
        identifier(story_id), identifier(scene_id)
        if draft_version_id:
            identifier(draft_version_id)
        data = request('GET', f'/api/stories/{story_id}')
        scene = next((item for item in data.get('scenes') or [] if item.get('id') == scene_id), None)
        if scene is None:
            raise ToolError('Сцени немає в цьому творі: перевірте story_id і scene_id (get_story)')
        head = (scene.get('heads') or {}).get('draft')
        if not head:
            raise ToolError('У сцени немає чернетки: спершу збережіть її (save_draft)')
        if draft_version_id and draft_version_id != head:
            raise ToolError('Чернетку змінено після того, як її прочитали — прочитайте її знову (get_scene_text)')
        suffix = f'&draft={draft_version_id}' if draft_version_id else ''
        return {'url': f'{base()}/stories/{story_id}?scene={scene_id}&material=draft&ghost=1{suffix}', 'draft_version_id': head}

    @server.tool()
    def keep_scene_memory(story_id: str, scene_id: str, prose_version_id: str, memory_version_id: str) -> dict[str, Any]:
        """Залишити чинну пам'ять сцени після зміни її прози — як «Залишити попередню пам'ять» у панелі «Узгодженість
        сцени». Викликайте лише після згоди автора, коли ви звірили прозу з пам'яттю й записи пам'яті далі правдиві: рішення
        записується як рішення автора. Пам'ять не перебудовується, тож наступна сцена не потребує перевірки цієї зміни.
        prose_version_id і memory_version_id — version_id прочитаних прози й пам'яті (get_scene_text); якщо котрусь уже
        змінено, нічого не записується. Грошей не коштує й працює в обох режимах твору. 409 — пам'ять переноситься або перенос
        не зійшовся (тоді потрібна нова пам'ять сцени) чи зв'язок змінився: прочитайте сцену знову."""
        identifier(story_id), identifier(scene_id), identifier(prose_version_id), identifier(memory_version_id)
        data = request('GET', f'/api/stories/{story_id}')
        scene = next((item for item in data.get('scenes') or [] if item.get('id') == scene_id), None)
        if scene is None:
            raise ToolError('Сцени немає в цьому творі: перевірте story_id і scene_id (get_story)')
        heads = scene.get('heads') or {}
        if heads.get('prose') != prose_version_id or heads.get('memory') != memory_version_id:
            raise ToolError('Прозу чи пам’ять сцени змінено після того, як їх прочитали — прочитайте їх знову (get_scene_text)')
        link = (((data.get('material_status') or {}).get(scene_id) or {}).get('links') or {}).get('memory') or {}
        if link.get('status') == 'valid':
            return {'memory': 'valid', 'validity': ((data.get('material_status') or {}).get(scene_id) or {}).get('validity')}
        if link.get('status') == 'discrepancy':
            # An auditor's discrepancy stays the author's decision in Obscura, like the stops of book validation.
            raise ToolError(KEEP_REFUSALS['discrepancy'])
        if not link.get('fingerprint') or link.get('status') != 'unchecked':
            raise ToolError(KEEP_REFUSALS.get(link.get('reason'), KEEP_REFUSALS[None]))
        result = request('POST', f'/api/scenes/{scene_id}/links/memory/decision',
                         json={'action': 'approve', 'fingerprint': link['fingerprint'], 'decision_marker': link.get('decision_marker')})
        return {'memory': result['link']['status'], 'validity': result['validity']}

    def publication_view(card_response: dict, signatures: list[dict]) -> dict[str, Any]:
        card = {name: card_response['card'].get(name) for name in PUBLICATION_FIELDS}
        card['revision'] = card_response['card']['revision']
        cover = card_response.get('cover')
        return {'card': card, 'revision': card['revision'], 'effective_title': card_response.get('effective_title'),
                'cover': {key: cover.get(key) for key in ('id', 'width', 'height', 'mime_type')} if cover else None,
                'signatures': [{'id': item['id'], 'display_name': item['display_name'], 'revision': item['revision'],
                                'archived': bool(item.get('archived_at'))} for item in signatures]}

    def read_publication(story_id: str) -> tuple[dict, list[dict]]:
        card = request('GET', f'/api/stories/{story_id}/publication')
        signatures = request('GET', '/api/publication-signatures', params={'include_archived': 'true'})['signatures']
        return card, signatures

    @server.tool()
    def get_publication(story_id: str, genres_language: str | None = None) -> dict[str, Any]:
        """Картка публікації твору (назва, автори, жанри, анотація, обкладинка…) з її revision і довідник підписів
        (авторів і перекладачів). genres_language (uk чи en) додає каталог жанрів FB2: коди однакові для обох мов.
        card.ai_involvement — заява автора про участь ШІ (manual, assisted, ai_edited, generated, unknown або null — не вибрано);
        ai_involvement_hint (value, reason, scenes, ai_share — частка слів ШІ в тексті, 0..1) лише радить і нічого не записує в картку."""
        identifier(story_id)
        if genres_language is not None and genres_language not in LANGUAGES:
            raise ToolError(f'genres_language: одне з {", ".join(LANGUAGES)}')
        card, signatures = read_publication(story_id)
        # R16-META-S05: only GET carries the hint; update_publication returns the PUT response, which has none.
        result = publication_view(card, signatures) | {'ai_involvement_hint': card.get('ai_involvement_hint')}
        if genres_language:
            result['genres'] = request('GET', '/api/publication/genres', params={'language': genres_language})['genres']
        return result

    @server.tool()
    def update_publication(story_id: str, expected_revision: int, fields: dict[str, Any]) -> dict[str, Any]:
        """Змінює лише передані поля картки публікації поверх прочитаної (revision з get_publication); інші поля лишаються.
        Поля: title, author_ids, language, genres, annotation, keywords, cover_id, cycle_title, cycle_number,
        publication_date, publisher, isbn, rights, translator_ids, source_language, ai_involvement (manual, assisted,
        ai_edited, generated, unknown або null; ставте лише за словами автора, не з ai_involvement_hint). author_ids/translator_ids — id з
        довідника підписів (add_signature), cover_id — з upload_cover, genres — коди з get_publication(genres_language).
        Повертає збережену картку, як get_publication, але без ai_involvement_hint: підказку дає лише get_publication."""
        identifier(story_id)
        unknown = sorted(set(fields) - set(PUBLICATION_FIELDS))
        if not fields or unknown:
            raise ToolError(f'Невідомі поля картки: {", ".join(unknown)}' if unknown else 'Передайте хоча б одне поле картки (fields)')
        for name in ('author_ids', 'translator_ids'):
            if name in fields:
                if not isinstance(fields[name], list):
                    raise ToolError(f'{name}: список id підписів')
                for value in fields[name]:
                    identifier(value)
        if fields.get('cover_id') is not None:
            identifier(fields['cover_id'])
        current, signatures = read_publication(story_id)
        if current['card']['revision'] != expected_revision:
            raise ToolError(f'Obscura відповіла 409: картку публікації змінено (revision {current["card"]["revision"]}, а не '
                            f'{expected_revision}) — прочитайте її знову (get_publication)')
        data = {name: current['card'].get(name) for name in PUBLICATION_FIELDS} | fields
        revisions = {item['id']: item['revision'] for item in signatures}
        people = list(dict.fromkeys([*(data.get('author_ids') or []), *(data.get('translator_ids') or [])]))
        missing = [person for person in people if person not in revisions]
        if missing:
            raise ToolError(f'Немає підписів {", ".join(missing)}: додайте їх (add_signature) або візьміть id з get_publication')
        response = send('PUT', f'/api/stories/{story_id}/publication', json={
            'expected_revision': expected_revision, 'data': data,
            'expected_signature_revisions': {person: revisions[person] for person in people}})
        if response.status_code == 422:
            # The server names no field: point the chat at the vocabularies it can read.
            edition_check(response)
            hint = ('Перевірте значення полів: коди жанрів — з get_publication(genres_language), мова — код на кшталт uk чи en, '
                    'дата — РРРР-ММ-ДД, ключові слова й списки без повторів і порожніх значень')
            if 'ai_involvement' in fields:
                hint += '; ai_involvement — одне з manual, assisted, ai_edited, generated, unknown або null'
            raise ToolError(f'Obscura відповіла 422: {_detail(response)}. {hint}')
        if response.status_code >= 400:
            edition_check(response)
            raise ToolError(f'Obscura відповіла {response.status_code}: {_detail(response)}')
        return publication_view(response.json(), signatures)

    @server.tool()
    def add_signature(display_name: str) -> dict[str, Any]:
        """Додає підпис (ім'я автора чи перекладача) до спільного довідника; його id ставлять в author_ids/translator_ids."""
        data = request('POST', '/api/publication-signatures', json={'display_name': display_name})
        return {'id': data['id'], 'display_name': data['display_name'], 'revision': data['revision']}

    @server.tool()
    def upload_cover(story_id: str, file_path: str) -> dict[str, Any]:
        """Завантажує обкладинку з локального файла (абсолютний шлях, PNG чи JPEG до 10 MiB). Картку не змінює: щоб
        поставити обкладинку, передайте cover_id в update_publication."""
        identifier(story_id)
        path = local_cover_path(file_path)
        with open(path, 'rb') as handle:
            content = handle.read(COVER_MAX_BYTES + 1)
        if len(content) > COVER_MAX_BYTES:
            raise ToolError('Обкладинка має бути до 10 MiB')
        mime = 'image/png' if path.lower().endswith('.png') else 'image/jpeg'
        data = request('POST', f'/api/stories/{story_id}/publication/cover', files={'file': (os.path.basename(path), content, mime)})
        return {'cover_id': data['id'], 'width': data['width'], 'height': data['height'], 'mime_type': data['mime_type']}

    @server.tool()
    def generate_cover(story_id: str, palette: str = 'ink') -> dict[str, Any]:
        """Малює текстову обкладинку (назва, серія з номером, автори) зі збереженої картки публікації в одній із палітр
        ink, paper, wine, forest. Картку не змінює: щоб поставити обкладинку, передайте cover_id в update_publication."""
        identifier(story_id)
        if palette not in COVER_PALETTES:
            raise ToolError(f'palette: одне з {", ".join(COVER_PALETTES)}')
        card = request('GET', f'/api/stories/{story_id}/publication')['card']
        body = {'palette': palette, **{name: card[name] for name in ('title', 'cycle_title', 'cycle_number', 'author_ids', 'language')}}
        data = request('POST', f'/api/stories/{story_id}/publication/cover/generate', json=body)
        return {'cover_id': data['id'], 'width': data['width'], 'height': data['height'], 'mime_type': data['mime_type']}

    @server.tool()
    def export_book(story_id: str, format: str, allow_incomplete: bool = False) -> dict[str, Any]:
        """Експортує книгу (fb2, epub, pdf, md, txt, docx чи rtf) з картки публікації й затвердженої прози; повертає посилання на файл.
        Незавершений твір (сцени без прози) експортується лише з allow_incomplete=true. FB2 потребує автора й жанру в картці.
        docx і rtf — рукопис для редактора (A4, сцени з нової сторінки); docx містить приховані мітки сцен для імпорту редакції."""
        identifier(story_id)
        if format not in EXPORT_FORMATS:
            raise ToolError(f'format: одне з {", ".join(EXPORT_FORMATS)}')
        links = request('POST', f'/api/stories/{story_id}/export', json={'format': format, 'allow_incomplete': allow_incomplete})
        manifest = request('GET', links['manifest_url'])
        return {'download_url': f'{base()}{links["download_url"]}', 'format': manifest['format'], 'complete': manifest['complete'],
                'warnings': manifest['warnings'], 'word_count': manifest['word_count'], 'age_rating': manifest['age_rating']}

    def read_settings(story_id: str) -> dict:
        data = request('GET', f'/api/stories/{story_id}/settings')
        # MODEL-001: an auditor or a literary editor without a row of its own comes marked `derived`; for the tools it is
        # not configured, so update_settings never copies the derived values and their marker into a saved row.
        roles = data.get('roles') or {}
        derived = {role for role, settings in roles.items() if (settings or {}).get('derived')}
        if derived:
            data['roles'] = {role: settings for role, settings in roles.items() if role not in derived}
            data['prompts'] = {role: text for role, text in (data.get('prompts') or {}).items() if role not in derived}
            data['prompt_contracts'] = {role: value for role, value in (data.get('prompt_contracts') or {}).items() if role not in derived}
        return data

    def read_evaluator(story_id: str) -> dict | None:
        response = send('GET', f'/api/stories/{story_id}/evaluator')
        if response.status_code == 400:
            return None  # "Оцінювач не налаштовано"
        if response.status_code >= 400:
            edition_check(response)
            raise ToolError(f'Obscura відповіла {response.status_code}: {_detail(response)}')
        return response.json()

    def key_state(name: str | None) -> dict | None:
        if not name:
            return None
        state = request('GET', f'/api/provider-keys/{identifier(name)}')
        return {'name': state['name'], 'source': state['source']}

    def settings_view(data: dict, section: str) -> dict:
        if section == 'writing':
            return {'settings': writing_view(data), 'fingerprint': section_fingerprint(data, 'writing')}
        settings = (data.get('roles') or {}).get(section)
        return {'configured': settings is not None, 'settings': role_view(settings, section) if settings else None,
                'fingerprint': section_fingerprint(data, section)}

    def changed_fields(before: dict | None, after: dict | None) -> dict[str, list]:
        before, after = before or {}, after or {}
        return {name: [before.get(name), after.get(name)] for name in after if before.get(name) != after.get(name)}

    @server.tool()
    def get_settings(story_id: str, include_prompts: bool = False, models_for_role: str | None = None,
                     models_query: str | None = None) -> dict[str, Any]:
        """Налаштування твору: профіль письма й обсяг (writing), шість ролей (planner, writer, editor, memory, auditor, literary; Літературний редактор без власних налаштувань бере модель Белетриста; Ревізор без власних налаштувань бере модель редактора) з
        fingerprint кожного розділу для update_settings, стан ключа провайдера (без значення), пресети ролей і
        preset_fingerprint для apply_role_preset. include_prompts додає тексти промптів; models_for_role — список моделей
        провайдера цієї ролі (models_query фільтрує за підрядком). Нічого не змінює й моделі не викликає."""
        identifier(story_id)
        if models_for_role is not None and models_for_role not in ROLES:
            raise ToolError(f'models_for_role: одна з {", ".join(ROLES)}')
        data = read_settings(story_id)
        roles = {}
        for role in ROLES:
            settings = (data.get('roles') or {}).get(role)
            entry = {'configured': settings is not None, 'fingerprint': section_fingerprint(data, role)}
            if settings:
                provider = settings.get('provider') or {}
                entry |= role_view(settings, role)
                entry['key'] = None if provider.get('provider') == 'local' else key_state(provider.get('key_env'))
                entry['custom_prompt'] = bool(settings.get('prompt_version_id'))
            roles[role] = entry
        result = {'writing': {**writing_view(data), 'fingerprint': section_fingerprint(data, 'writing')}, 'roles': roles,
                  'preset_fingerprint': preset_fingerprint(data, read_evaluator(story_id)),
                  'presets': request('GET', '/api/role-profiles')['profiles']}
        if include_prompts:
            result['prompts'] = {role: text for role, text in (data.get('prompts') or {}).items() if role in ROLES}
            if (data.get('roles') or {}).get('planner'):
                result['prepare_prompt'] = data.get('prepare_prompt')
        if models_for_role:
            settings = (data.get('roles') or {}).get(models_for_role)
            if not settings:
                raise ToolError(f'Роль {models_for_role} ще не налаштовано: спершу задайте провайдера й модель (update_settings)')
            models = request('POST', '/api/providers/discover', json=settings['provider'])['models']
            if models_query:
                models = [item for item in models if models_query.lower() in str(item.get('id', '')).lower()]
            models.sort(key=lambda item: str(item.get('id', '')))
            result['models'] = [{key: item.get(key) for key in ('id', 'context_tokens', 'max_output_tokens', 'tariff', 'uncensored', 'retirement', 'reasoning')}
                                for item in models[:MODELS_LIMIT]]
            result['models_total'] = len(models)
        return result

    @server.tool()
    def update_settings(story_id: str, section: str, expected_fingerprint: str, fields: dict[str, Any]) -> dict[str, Any]:
        """Змінює лише передані поля одного розділу налаштувань поверх прочитаного (fingerprint розділу з get_settings).
        section: writing (target_words, ending_goal, genre, tone, point_of_view, tense, rules, previous_tail_chars, tone_sample) або
        роль planner/writer/editor/memory/auditor/literary (provider, model, base_url лише для local, timeout, response_mode, include_usage,
        local_disable_thinking, venice_include_system_prompt, venice_disable_thinking, venice_reasoning_effort,
        openrouter_reasoning_effort (лише OpenRouter: none вимикає reasoning, рівні minimal…max; дозволене моделлю — у полі reasoning
        списку моделей: mandatory=true забороняє none, efforts=[] — рівень вибрати не можна, null — будь-який),
        anthropic_effort (лише Anthropic: low…max), openai_reasoning_effort (лише OpenAI: none…max),
        context_tokens, max_output_tokens, max_input_chars, temperature, future_plan_mode, future_plan_count,
        stop_sequences; для editor ще edit_mode, edit_review, edit_pass_limit — максимум проходів редактури 1–10). Нова роль потребує provider і model. Назву ключа, промпти,
        оцінювача й бюджет змінює лише автор. Моделі не викликає, але від моделі залежить вартість наступних запусків."""
        identifier(story_id)
        if section not in SETTINGS_SECTIONS:
            raise ToolError(f'section: одне з {", ".join(SETTINGS_SECTIONS)}')
        if not isinstance(fields, dict) or not fields:
            raise ToolError('Передайте хоча б одне поле розділу (fields)')
        if 'key_env' in fields:
            raise ToolError('Назву змінної ключа змінює лише автор на сторінці налаштувань')
        allowed = WRITING_FIELDS if section == 'writing' else role_fields(section)
        unknown = sorted(set(fields) - set(allowed))
        if unknown:
            raise ToolError(f'Поля поза розділом {section}: {", ".join(unknown)}. Допустимі: {", ".join(allowed)}')
        data = read_settings(story_id)
        if section_fingerprint(data, section) != expected_fingerprint:
            raise ToolError(f'Obscura відповіла 409: розділ {section} змінено після того, як його прочитали — прочитайте його знову (get_settings)')
        before = settings_view(data, section)['settings']
        revision = data['story']['revision']
        if section == 'writing':
            body = {'expected_revision': revision,
                    'profile': (data.get('profile') or {}) | {name: value for name, value in fields.items() if name != 'target_words'}}
            if 'target_words' in fields:
                body['target_words'] = fields['target_words']
        else:
            current = (data.get('roles') or {}).get(section)
            if current is None and not {'provider', 'model'} <= set(fields):
                raise ToolError(f'Роль {section} ще не налаштовано: передайте provider і model')
            settings = copy.deepcopy(current) if current else {'provider': {}}
            provider = settings.setdefault('provider', {})
            previous = provider.get('provider')
            for name, value in fields.items():
                (provider if name in PROVIDER_FIELDS else settings)[name] = value
            if provider.get('provider') != previous:
                # The new provider's own key and address: the stored ones belong to the old provider (SECURITY-002).
                provider.pop('key_env', None)
                # OPENROUTER-REASONING / DIRECT-PROVIDERS: each field belongs to one provider; another provider rejects it.
                for name in PROVIDER_ONLY_FIELDS:
                    if name not in fields:
                        provider.pop(name, None)
                if 'base_url' not in fields:
                    provider.pop('base_url', None)
            if 'base_url' in fields and provider.get('provider') != 'local':
                raise ToolError('base_url задається лише для локального провайдера; хмарні мають офіційну адресу')
            body = {'expected_revision': revision, 'role': section, 'settings': settings}
        response = send('PUT', f'/api/stories/{story_id}/settings', json=body)
        if response.status_code == 422:
            edition_check(response)
            raise ToolError(f'Obscura відповіла 422: {_detail(response)}. Перевірте значення полів: числа в межах форми '
                            '(max_output_tokens менше за context_tokens, temperature 0–2), provider — local, openrouter, venice, anthropic чи openai')
        if response.status_code >= 400:
            edition_check(response)
            raise ToolError(f'Obscura відповіла {response.status_code}: {_detail(response)}')
        after = settings_view(read_settings(story_id), section)
        return {'section': section, **after, 'changed': changed_fields(before, after['settings'])}

    @server.tool()
    def apply_role_preset(story_id: str, profile_id: str, version: int, expected_fingerprint: str, confirm: bool = False) -> dict[str, Any]:
        """Застосовує збережений пресет ролей (id і version з get_settings.presets). Без confirm лише показує, що
        зміниться; confirm=true застосовує ролі пресета й, якщо пресет його містить, оцінювача — як кнопка на сторінці.
        expected_fingerprint — preset_fingerprint з get_settings. Моделі не викликає."""
        identifier(story_id), identifier(profile_id)
        if not isinstance(version, int) or version < 1:
            raise ToolError('version: ціле число від 1')
        data = read_settings(story_id)
        if preset_fingerprint(data, read_evaluator(story_id)) != expected_fingerprint:
            raise ToolError('Obscura відповіла 409: ролі чи оцінювача змінено після того, як їх прочитали — прочитайте знову (get_settings)')
        preview = request('POST', f'/api/stories/{story_id}/role-profiles/preview',
                          json={'profile_id': profile_id, 'version': version, 'expected_revision': data['story']['revision']})
        current = data.get('roles') or {}
        allowed_keys = set(DEFAULT_KEYS) | {key for settings in current.values() if settings for key in preset_keys(settings)}
        roles, foreign = {}, []
        for role, settings in (preview.get('roles') or {}).items():
            keys = preset_keys(settings)
            foreign += [key for key in keys if key not in allowed_keys]
            roles[role] = {'changed': changed_fields(role_view(current[role], role) if current.get(role) else None, role_view(settings, role)),
                           'keys': keys}
        result = {'profile_id': profile_id, 'version': version, 'name': preview.get('name'), 'roles': roles,
                  'evaluator': preview.get('evaluator') is not None, 'applied': False}
        if not confirm:
            return result
        if foreign:
            raise ToolError(f'Пресет ставить назву ключа, якої немає серед ролей твору: {", ".join(sorted(set(foreign)))}. '
                            'Такий пресет застосовує автор на сторінці налаштувань')
        request('POST', f'/api/stories/{story_id}/role-profiles/apply',
                json={'profile_id': profile_id, 'version': version, 'expected_revision': preview['expected_revision']})
        return result | {'applied': True}

    def known_stage(stage: str) -> str:
        if stage not in STAGES:
            raise ToolError(f'Невідомий етап {str(stage)[:40]!r}: оберіть один із {", ".join(STAGES)}')
        return stage

    def stage_scope(scene_id: str | None, stage: str | None, story_id: str | None, after: str | None) -> str:
        """The stage and the keys it needs: `memory_entities` and `character_extract` walk a story (story_id; the cursor after
        only for `memory_entities`), `memory` takes a scene or, with story_id alone, the next scene of the range; the others a scene."""
        if stage is None:
            raise ToolError(f'Вкажіть етап: один із {", ".join(STAGES)}')
        known_stage(stage)
        if stage in STORY_STAGES:
            if scene_id is not None:
                raise ToolError(f'{stage} стосується твору: не передавайте scene_id, передайте story_id')
            if story_id is None:
                raise ToolError(f'Для {stage} потрібен story_id')
            if after is not None and stage != 'memory_entities':
                raise ToolError('after стосується лише етапу memory_entities')
        elif stage == 'memory' and scene_id is None:
            if story_id is None:
                raise ToolError('Для memory потрібен scene_id сцени або story_id (наступна сцена до межі пам’яті)')
            if after is not None:
                raise ToolError('after стосується лише етапу memory_entities')
        else:
            if scene_id is None:
                raise ToolError('Для етапу сцени потрібен scene_id')
            if after is not None:  # a stray story_id is ignored, as before: FastMCP dropped unknown arguments
                raise ToolError('after стосується лише етапу memory_entities')
        return stage

    @server.tool()
    def get_stage_task(scene_id: str | None = None, stage: str | None = None, offset: int = 0, max_chars: int = 20000,
                       story_id: str | None = None, after: str | None = None) -> dict[str, Any]:
        """Завдання етапу сцени — brief, edit, memory, place_setting або place_compare (зі scene_id) — таким, яким його отримала б модель Obscura: instructions
        (системний текст ролі) і material (матеріал). Нічого не змінює (крім place_setting: сцена, що вже мала цей етап і втратила місця
        чи стала флешбеком, спершу втрачає записане з неї в картках локацій) і не коштує грошей. Довгий матеріал приходить частинами: читайте
        далі з next_offset, доки він не стане null; content_sha256 однаковий для всіх частин одного завдання. Відповідайте у форматі
        result_format (json; для edit — prose, patches або diff) і передайте task_fingerprint у save_stage_result.
        Етап memory_entities (зі story_id, без scene_id, у будь-якому режимі твору) — розмітка учасників і локацій старих записів
        пам'яті: завдання описує першу групу записів після курсора after (без after — з початку); next_after — курсор для
        наступного завдання, null — це остання група; records_count=0 і message — розмічати більше нічого. Курсор, якого вже
        немає, дає 409: почніть без after.
        Етап character_extract (зі story_id, після open_character_search) — пошук персонажів самим чатом: завдання першої групи сцен
        (group з groups_total); done=true і run_id — пошук завершено, пропозиція в get_run. Етап memory зі story_id без scene_id —
        пам'ять наступної сцени до межі (set_memory_limit): scene_id, remaining, total; done=true — будувати більше нічого,
        place_setting_scene_ids — сцени, для яких далі можна пройти place_setting.
        Етап place_setting (зі scene_id, у режимах «chat» і «author») — стала обстановка місць сцени з її прози в картки локацій;
        skipped і message замість завдання — етап для сцени зараз не потрібен (немає місць чи прози, флешбек, біблія світу або
        обстановку вже записано для цієї прози й місць).
        Етап place_compare (зі scene_id, у тих самих режимах) — звірка нових відомостей із прози сцени з чинними в її місцях, до 8
        нових в одному завданні; skipped — звіряти нічого або спершу потрібен place_setting (message каже, що саме).
        Етап literary (зі scene_id, у будь-якому режимі) — літературна перевірка сцени самим чатом: material — лише ця сцена й
        відхилені автором зауваги, earlier_scenes — попередні сцени (scene_id і material для get_scene_text); skipped і message —
        сцену зараз не перевірити."""
        stage = stage_scope(scene_id, stage, story_id, after)
        if stage == 'memory_entities':
            params: dict[str, Any] = {'offset': offset, 'max_chars': max_chars}
            if after is not None:
                params['after'] = after
            return request('GET', f'/api/stories/{identifier(story_id)}/memory-entities/chat-task', params=params)
        if stage == 'character_extract':
            task = send('GET', f'/api/stories/{identifier(story_id)}/character-extract/chat-task',
                        params={'offset': offset, 'max_chars': max_chars})
            if task.status_code == 409 and EXTRACT_PROSE_CHANGED in _original(task):
                # not start_run: that is the paid model search; the session is reopened with its own scope (LOCATION-ENTRIES §5)
                session = request('POST', f'/api/stories/{identifier(story_id)}/character-extract/preview',
                                  json={'executor': 'chat'}).get('chat_session') or {}
                raise ToolError(CHAT_EXTRACT_PROSE.format(scope=repr(session.get('scope', 'all'))))
            if task.status_code >= 400:
                edition_check(task)
                raise ToolError(f'Obscura відповіла {task.status_code}: {_detail(task)}')
            return task.json()
        if stage == 'memory' and scene_id is None:
            return request('GET', f'/api/stories/{identifier(story_id)}/memory/chat-task',
                           params={'offset': offset, 'max_chars': max_chars})
        return request('GET', f'/api/scenes/{identifier(scene_id)}/chat-task/{stage}',
                       params={'offset': offset, 'max_chars': max_chars})

    @server.tool()
    def save_stage_result(scene_id: str | None = None, stage: str | None = None, task_fingerprint: str | None = None,
                          result: str | dict[str, Any] | None = None, model: str | None = None, ctx: Context | None = None,
                          story_id: str | None = None, after: str | None = None) -> dict[str, Any]:
        """Зберегти відповідь чату на завдання етапу (get_stage_task). Obscura розбирає її так само, як відповідь своєї моделі, і
        зберігає новою версією з позначкою зовнішнього клієнта; грошей не коштує. result — JSON-об'єкт або рядок (для edit — у
        форматі result_format). Неправильну відповідь Obscura не зберігає й повертає всі порушення разом: виправте їх і збережіть
        знову з тим самим task_fingerprint. Після трьох відмов поспіль зупиніться й покажіть порушення авторові. 409 — завдання
        застаріло або потрібне підтвердження автора: візьміть завдання знову. state=needs_review — результат чекає рішення автора.
        Для memory_entities передайте story_id замість scene_id і той самий after, з яким брали завдання: відповідь повертає
        marked, nothing_found, skipped і next_after; наявну розмітку автора й моделі вона не стирає.
        Для character_extract передайте story_id: відповідь дає наступну групу або done=true і run_id.
        place_setting версії не пише: відповідь повертає added, repeats, conflicts, dropped, over_cap і dependent_scene_ids;
        revision — сцени; картки локацій книги змінюються, тож ревізію книги беріть з get_story;
        неправильна відповідь — 422 з violations; 409 — прозу чи місця сцени змінено: візьміть завдання знову.
        place_compare теж версії не пише: contradictions — скільки суперечностей відкрито (їх вирішує автор на сторінці «Локації»),
        compared — скільки пар звірено, left — скільки нових відомостей сцени ще чекає: якщо не 0, візьміть наступне завдання.
        literary: result — {"notes": [{title, quotes: [{scene, text}], comment}]}, повний список зауваг сцени; збереження замінює
        зауваги попередньої перевірки. Відповідь має placed, repeats, dropped, repeats_dropped і unplaced — зауваги без місця з
        причиною: not_found — цитати дослівно немає в сцені завдання (цитати лише з іншої сцени замало), dismissed — автор уже
        відхилив її, occupied — на цьому місці коментар автора. Щоб виправити цитату, візьміть завдання знову й надішліть усі
        зауваги. Решту unplaced і кількість dropped покажіть авторові: ніде більше їх немає. 409 «Літературне редагування вже
        виконується» — твір перевіряє модель Obscura: дочекайтеся кінця запуску."""
        stage = stage_scope(scene_id, stage, story_id, after)
        if stage == 'memory' and scene_id is None:
            raise ToolError(MEMORY_RESULT_SCENE)
        if task_fingerprint is None or result is None:
            raise ToolError('Потрібні task_fingerprint і result')
        text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
        body = {'task_fingerprint': task_fingerprint, 'text': text,
                'external_origin': {'client': origin_client(ctx), 'model': (model or '')[:128] or None}}
        if stage == 'memory_entities':
            response = send('POST', f'/api/stories/{identifier(story_id)}/memory-entities/chat-result', json={**body, 'after': after})
        elif stage == 'character_extract':
            response = send('POST', f'/api/stories/{identifier(story_id)}/character-extract/chat-result', json=body)
        else:
            response = send('POST', f'/api/scenes/{identifier(scene_id)}/chat-result/{stage}', json=body)
        if response.status_code == 422:
            edition_check(response)
            try:
                details = response.json()
            except ValueError:
                details = {}
            if isinstance(details, dict) and isinstance(details.get('detail'), str):
                listed = {key: details[key] for key in ('memory_violations', 'editor_failure', 'planner_failure', 'warnings', 'violations')
                          if details.get(key)}
                raise ToolError(f"Obscura відповіла 422: {details['detail']}\n{json.dumps(listed, ensure_ascii=False)}")
        if response.status_code >= 400:
            edition_check(response)
            raise ToolError(f'Obscura відповіла {response.status_code}: {_detail(response)}')
        return response.json()

    def usd(nanos: Any) -> str | None:
        return None if nanos is None else f'{int(nanos) / 1_000_000_000:.4f}'

    def extract_run(story: str, scene_id: str | None, confirm: bool, budget_limit_usd: str | None, plan_fingerprint: str | None,
                    group_words: int | None, scene_range: tuple[str, str] | None = None, scope: str = 'all') -> dict[str, Any]:
        """R-51: the preview of a character search and, with consent, its launch; the plan fingerprint is the consent.
        ONBOARDING §5: `scene_range` (from, until) limits the search to those scenes. LOCATION-ENTRIES §5: `scope='places'`
        is the pass over places only; `all` sends no scope, as before it."""
        if scene_id is not None:
            raise ToolError('character_extract стосується твору: не передавайте scene_id')
        span = {'from_scene_id': scene_range[0], 'until_scene_id': scene_range[1]} if scene_range else {}
        scoped = {'scope': scope} if scope != 'all' else {}
        ready = request('POST', f'/api/stories/{story}/character-extract/preview',
                        json={**({} if group_words is None else {'group_words': group_words}), **span, **scoped})
        budget = request('GET', f'/api/stories/{story}/budget')
        policy = budget.get('policy') or {}
        reason = ready.get('reason')
        hint = edition_hint(reason) if isinstance(reason, str) and edition_refusal(reason, '') else None
        preview = {'ready': ready.get('ready'), 'reason': hint or reason, 'roles': ready.get('roles') or {},
                   'warnings': ready.get('warnings') or [], 'groups_count': len(ready.get('groups') or []),
                   'scenes_count': ready.get('scenes_count'), 'skipped': ready.get('skipped') or [],
                   'calls_bound': ready.get('calls_bound'), 'cost': ready.get('cost'), 'cards_count': ready.get('cards_count'),
                   'has_protagonist': ready.get('has_protagonist'), 'pending_proposal': ready.get('pending_proposal'),
                   'plan_fingerprint': ready.get('plan_fingerprint'), 'scope': scope,
                   'budget': {'limit_usd': usd(budget.get('limit_nanos')), 'spent_usd': usd(budget.get('exposure_nanos')),
                              'available_usd': usd(budget.get('available_nanos')),
                              'default_run_limit_usd': usd(policy.get('default_run_limit_nanos'))}}
        if not confirm:
            return {'started': False, 'preview': preview,
                    'message': 'Покажіть перегляд авторові; запуск — лише після його згоди, викликом з confirm=true і plan_fingerprint'}
        if not ready.get('ready'):
            raise ToolError(hint or f"Запуск не готовий: {ready.get('reason')}")
        if not plan_fingerprint:
            raise ToolError(EXTRACT_FINGERPRINT)
        if plan_fingerprint != ready.get('plan_fingerprint'):
            raise ToolError(EXTRACT_PLAN_STALE)
        body: dict[str, Any] = {'story_id': story, 'mode': 'character_extract', 'extract_plan_fingerprint': plan_fingerprint}
        if scope != 'all':
            body['extract_scope'] = scope
        if scene_range:
            body.update(extract_from_scene_id=scene_range[0], extract_until_scene_id=scene_range[1])
        if group_words is not None:
            body['group_words'] = group_words
        if budget_limit_usd is not None:
            body['budget_limit_usd'] = budget_limit_usd
        queued = send('POST', '/api/runs', json={'request_id': 'mcp-' + uuid.uuid4().hex, 'request': body})
        if queued.status_code == 409 and EXTRACT_PLAN_CHANGED in _original(queued):
            raise ToolError(EXTRACT_PLAN_STALE)
        if queued.status_code >= 400:
            edition_check(queued)
            raise ToolError(f'Obscura відповіла {queued.status_code}: {_detail(queued)}')
        run = queued.json()
        return {'started': True, 'run_id': run['id'], 'state': run['state'], 'preview': preview}

    def entities_run(story: str, scene_id: str | None, confirm: bool, budget_limit_usd: str | None,
                     plan_fingerprint: str | None) -> dict[str, Any]:
        """MEMORY-ENTITIES-S08: the preview of the marking of old memory records and, with consent, its launch; the plan
        fingerprint is the consent. Marking writes no text of the book, so either writing mode."""
        if scene_id is not None:
            raise ToolError('memory_entities стосується твору: не передавайте scene_id')
        ready = request('POST', f'/api/stories/{story}/memory-entities/preview')
        budget = request('GET', f'/api/stories/{story}/budget')
        policy = budget.get('policy') or {}
        reason = ready.get('reason')
        hint = edition_hint(reason) if isinstance(reason, str) and edition_refusal(reason, '') else None
        preview = {'ready': ready.get('ready'), 'reason': hint or reason, 'roles': ready.get('roles') or {},
                   'warnings': ready.get('warnings') or [], 'records_count': ready.get('records_count'),
                   'groups_count': len(ready.get('groups') or []), 'skipped': ready.get('skipped') or [],
                   'calls_bound': ready.get('calls_bound'), 'cost': ready.get('cost'), 'cards_count': ready.get('cards_count'),
                   'locations_count': ready.get('locations_count'), 'plan_fingerprint': ready.get('plan_fingerprint'),
                   'budget': {'limit_usd': usd(budget.get('limit_nanos')), 'spent_usd': usd(budget.get('exposure_nanos')),
                              'available_usd': usd(budget.get('available_nanos')),
                              'default_run_limit_usd': usd(policy.get('default_run_limit_nanos'))}}
        if not confirm:
            return {'started': False, 'preview': preview,
                    'message': 'Покажіть перегляд авторові; запуск — лише після його згоди, викликом з confirm=true і plan_fingerprint'}
        if not ready.get('ready'):
            raise ToolError(hint or f"Запуск не готовий: {ready.get('reason')}")
        if not plan_fingerprint:
            raise ToolError(ENTITIES_FINGERPRINT)
        if plan_fingerprint != ready.get('plan_fingerprint'):
            raise ToolError(ENTITIES_PLAN_STALE)
        body: dict[str, Any] = {'story_id': story, 'mode': 'memory_entities', 'entities_plan_fingerprint': plan_fingerprint}
        if budget_limit_usd is not None:
            body['budget_limit_usd'] = budget_limit_usd
        queued = send('POST', '/api/runs', json={'request_id': 'mcp-' + uuid.uuid4().hex, 'request': body})
        if queued.status_code == 409 and ENTITIES_PLAN_CHANGED in _original(queued):
            raise ToolError(ENTITIES_PLAN_STALE)
        if queued.status_code >= 400:
            edition_check(queued)
            raise ToolError(f'Obscura відповіла {queued.status_code}: {_detail(queued)}')
        run = queued.json()
        return {'started': True, 'run_id': run['id'], 'state': run['state'], 'preview': preview}

    def setting_run(action: str, story: str, scene_id: str | None, confirm: bool, budget_limit_usd: str | None,
                    plan_fingerprint: str | None) -> dict[str, Any]:
        """LOCATION-ENTRIES §4.1 «Окремий запуск»: the preview of the place setting of the scenes waiting for it and, with
        consent, its launch; `scene_id` limits it to that scene. The plan fingerprint is the consent. The stage writes no text
        of the book, so any mode. `place_compare` (LOCATION-ENTRIES-S16) goes the same way over the scenes waiting for the
        comparison."""
        path, field, no_consent, changed, stale = SETTING_RUNS[action]
        scene = identifier(scene_id) if scene_id is not None else None
        ready = request('POST', f'/api/stories/{story}/{path}/preview', json={'scene_id': scene})
        budget = request('GET', f'/api/stories/{story}/budget')
        policy = budget.get('policy') or {}
        reason = ready.get('reason')
        hint = edition_hint(reason) if isinstance(reason, str) and edition_refusal(reason, '') else None
        scene_ids = ready.get('scene_ids') or []
        preview = {'ready': ready.get('ready'), 'reason': hint or reason, 'roles': ready.get('roles') or {},
                   'warnings': ready.get('warnings') or [], 'scene_ids': scene_ids, 'scenes_count': len(scene_ids),
                   'calls': ready.get('calls'), 'cost': ready.get('cost'), 'plan_fingerprint': ready.get('plan_fingerprint'),
                   'budget': {'limit_usd': usd(budget.get('limit_nanos')), 'spent_usd': usd(budget.get('exposure_nanos')),
                              'available_usd': usd(budget.get('available_nanos')),
                              'default_run_limit_usd': usd(policy.get('default_run_limit_nanos'))}}
        if not confirm:
            return {'started': False, 'preview': preview,
                    'message': 'Покажіть перегляд авторові; запуск — лише після його згоди, викликом з confirm=true і plan_fingerprint'}
        if not plan_fingerprint:
            raise ToolError(no_consent)
        if not ready.get('ready'):
            raise ToolError(hint or f"Запуск не готовий: {reason}")
        if plan_fingerprint != ready.get('plan_fingerprint'):
            raise ToolError(stale)
        body: dict[str, Any] = {'story_id': story, 'mode': action, 'scene_id': scene, field: plan_fingerprint}
        if budget_limit_usd is not None:
            body['budget_limit_usd'] = budget_limit_usd
        queued = send('POST', '/api/runs', json={'request_id': 'mcp-' + uuid.uuid4().hex, 'request': body})
        if queued.status_code == 409 and changed in _original(queued):
            raise ToolError(stale)
        if queued.status_code >= 400:
            edition_check(queued)
            raise ToolError(f'Obscura відповіла {queued.status_code}: {_detail(queued)}')
        run = queued.json()
        return {'started': True, 'run_id': run['id'], 'state': run['state'], 'preview': preview}

    def fact_run(action: str, story: str, scene_id: str | None, confirm: bool, budget_limit_usd: str | None,
                 plan_fingerprint: str | None) -> dict[str, Any]:
        """The preview of a memory supplement or a fact check and, with consent, its launch; the plan fingerprint is the
        consent. Neither writes a text of the book, so any writing mode."""
        path, field, changed = FACT_RUNS[action]
        scene = identifier(scene_id) if scene_id is not None else None
        ready = request('POST', f'/api/stories/{story}/{path}/preview', json={'scene_id': scene})
        budget = request('GET', f'/api/stories/{story}/budget')
        policy = budget.get('policy') or {}
        reason = ready.get('reason')
        hint = edition_hint(reason) if isinstance(reason, str) and edition_refusal(reason, '') else None
        preview = {'ready': ready.get('ready'), 'reason': hint or reason, 'roles': ready.get('roles') or {},
                   **{key: ready[key] for key in FACT_PREVIEW if key in ready}, 'notice': IRREVERSIBLE,
                   'budget': {'limit_usd': usd(budget.get('limit_nanos')), 'spent_usd': usd(budget.get('exposure_nanos')),
                              'available_usd': usd(budget.get('available_nanos')),
                              'default_run_limit_usd': usd(policy.get('default_run_limit_nanos'))}}
        if not confirm:
            return {'started': False, 'preview': preview,
                    'message': 'Покажіть перегляд авторові; запуск — лише після його згоди, викликом з confirm=true і plan_fingerprint'}
        if not plan_fingerprint:
            raise ToolError(FACT_FINGERPRINT.format(action=action))
        if not ready.get('ready'):
            raise ToolError(hint or f"Запуск не готовий: {reason}")
        if plan_fingerprint != ready.get('plan_fingerprint'):
            raise ToolError(FACT_PLAN_STALE)
        body: dict[str, Any] = {'story_id': story, 'mode': action, 'scene_id': scene, field: plan_fingerprint}
        if budget_limit_usd is not None:
            body['budget_limit_usd'] = budget_limit_usd
        queued = send('POST', '/api/runs', json={'request_id': 'mcp-' + uuid.uuid4().hex, 'request': body})
        if queued.status_code == 409 and changed in _original(queued):
            raise ToolError(FACT_PLAN_STALE)
        if queued.status_code >= 400:
            edition_check(queued)
            raise ToolError(f'Obscura відповіла {queued.status_code}: {_detail(queued)}')
        run = queued.json()
        return {'started': True, 'run_id': run['id'], 'state': run['state'], 'preview': preview}

    def literary_run(story: str, scene_id: str | None, confirm: bool, budget_limit_usd: str | None, plan_fingerprint: str | None,
                     scope: str, reading: str | None, overview: bool) -> dict[str, Any]:
        """The preview of a literary review and, with consent, its launch; the plan fingerprint is the consent. It writes comments,
        never the text, so any writing mode."""
        scene = identifier(scene_id) if scene_id is not None else None
        repeats = scope == 'repeats'
        params = {**({'scene_id': scene} if scene else {}), 'scope': scope, **({'reading': reading} if reading else {}),
                  **({'overview': True} if overview and not repeats else {})}
        ready = request('GET', f'/api/stories/{story}/literary-review/preview', params=params)
        budget = request('GET', f'/api/stories/{story}/budget')
        policy = budget.get('policy') or {}
        reason = ready.get('reason')
        hint = edition_hint(reason) if isinstance(reason, str) and edition_refusal(reason, '') else None
        preview = {**{key: ready.get(key) for key in LITERARY_PREVIEW}, 'reason': hint or reason,
                   'budget': {'limit_usd': usd(budget.get('limit_nanos')), 'spent_usd': usd(budget.get('exposure_nanos')),
                              'available_usd': usd(budget.get('available_nanos')),
                              'default_run_limit_usd': usd(policy.get('default_run_limit_nanos'))}}
        if not confirm:
            return {'started': False, 'preview': preview,
                    'message': 'Покажіть перегляд авторові; запуск — лише після його згоди, викликом з confirm=true і plan_fingerprint'}
        if not plan_fingerprint:
            raise ToolError(LITERARY_FINGERPRINT)
        if not ready.get('ready'):
            raise ToolError(hint or f'Запуск не готовий: {reason}')
        if plan_fingerprint != ready.get('plan_fingerprint'):
            raise ToolError(LITERARY_PLAN_STALE)
        body: dict[str, Any] = {'story_id': story, 'mode': 'literary', 'scene_id': scene, 'literary_plan_fingerprint': plan_fingerprint}
        if repeats:
            body['literary_scope'] = scope
        elif scene is None:
            body['literary_reading'] = ready['reading']  # the setting of the role may change before the run is queued
        if ready['overview']['included']:
            body['literary_overview'] = True
        if budget_limit_usd is not None:
            body['budget_limit_usd'] = budget_limit_usd
        queued = send('POST', '/api/runs', json={'request_id': 'mcp-' + uuid.uuid4().hex, 'request': body})
        if queued.status_code == 409 and LITERARY_PLAN_CHANGED in _original(queued):
            raise ToolError(LITERARY_PLAN_STALE)
        if queued.status_code >= 400:
            edition_check(queued)
            raise ToolError(f'Obscura відповіла {queued.status_code}: {_detail(queued)}')
        run = queued.json()
        return {'started': True, 'run_id': run['id'], 'state': run['state'], 'preview': preview}

    @server.tool()
    def start_run(story_id: str, action: str, scene_id: str | None = None, confirm: bool = False,
                  budget_limit_usd: str | None = None, plan_fingerprint: str | None = None,
                  selection_key: str | None = None, group_words: int | None = None,
                  draft_variant: Literal['prose', 'outline'] | None = None,
                  until_scene_id: str | None = None, from_scene_id: str | None = None,
                  scope: Literal['all', 'places', 'repeats'] | None = None, reading: Literal['scenes', 'book'] | None = None,
                  overview: bool | None = None) -> dict[str, Any]:
        """Запустити моделлю Obscura один етап сцени (brief, draft, edit, memory), побудову пам'яті книги (rebuild_memory),
        пропозицію картки публікації
        (publication_suggest, без scene_id) або перевірку зв'язків Ревізором (audit: зі scene_id — одна сцена, без нього —
        валідація всієї книги). Етапи й пропозиція — лише у творі з режимом «пише Obscura»; audit — у будь-якому режимі, бо
        Ревізор не пише тексту твору. rebuild_memory будує пам'ять сцен підряд від scene_id (без нього — від першої сцени без
        чинної пам'яті, див. scenes_count) до кінця книги або до until_scene_id включно (перші розділи): її перегляд має cost (верхня межа), unfit_scenes, series_refresh (з
        series_refresh_hint: оновлення з попередньої книги робить автор в Obscura), cast і plan_fingerprint;
        запуск — лише з plan_fingerprint із показаного перегляду, а склад сцен за іменами в прозі Obscura проставляє перед стартом.
        Якщо відповідь каже, що план змінився, покажіть новий перегляд (start_run без confirm). КОШТУЄ ГРОШЕЙ за тарифами моделей ролей.
        Без confirm нічого не запускає й повертає перегляд: готовність, моделі, кількість викликів (calls; з них auto_retries —
        до одного автоматичного повтору етапу на ціль після збою: на сцену, а для prepare — на підготовку), попередження, бюджет твору
        і cost (total_usd — верхня межа вартості, інакше пояснення в cost.reason; обидва порожні у готовому перегляді — без оплати
        провайдеру; typical_usd — орієнтовна ціна за попередніми викликами моделі, а не гарантія: називайте авторові обидві суми,
        «орієнтовно typical_usd, не більше total_usd», а без typical_usd — лише межу; у перегляді, відхиленому до підрахунку викликів, cost немає — null, а порожні поля оплати не означають);
        carry_blocked_scene у перегляді edit — назва сцени, на якій зупинився перенос пам'яті: редактор у режимі prose тоді потребує
        згоди автора на стару пам'ять, тож його запускає автор в Obscura, а не start_run (режими diff і patches не чекають);
        для audit ще зв'язки до перевірки (links), кількість невалідних сцен, plan_fingerprint і cost — верхню межу й орієнтовну ціну
        (total_usd і typical_usd; якщо суми немає — пояснення в cost.reason). Покажіть перегляд авторові й дочекайтеся його згоди в чаті; лише
        тоді викличте з confirm=true, а для audit передайте plan_fingerprint із показаного перегляду: якщо план змінився,
        Obscura відмовить, і перегляд треба показати знову. Для publication_suggest перегляд має selection: якщо книжка не
        вміщається повністю, модель прочитає ідею й сцени 1–included із total (попередження — у warnings); покажіть це авторові
        й передайте selection_key = selection.key з показаного перегляду, тоді змінений відбір Obscura відхилить. budget_limit_usd — ліміт цього запуску в доларах (рядок, напр.
        "0.50"). Запуск іде у фоні: стан і результат — get_run(run_id); результат етапу читайте get_scene_text, пропозиції
        картки — у get_run. Кожен виклик з confirm=true створює новий запуск; другу побудову пам'яті, поки перша в черзі,
        виконується чи призупинена, Obscura відхиляє (409): стан першої — get_run.
        character_extract (без scene_id; у будь-якому режимі твору, бо пропозиція нічого не пише в книгу, доки автор її не прийме):
        модель читає прозу книги групами й пропонує картки персонажів, імена та склад сцен. Перегляд має groups_count,
        scenes_count, skipped, calls_bound, cost, cards_count, has_protagonist, pending_proposal і plan_fingerprint; запуск —
        лише з plan_fingerprint (і тим самим group_words, 1000–20000 слів на групу, якщо його задано) із показаного перегляду.
        from_scene_id і until_scene_id (обидва) обмежують пошук цими сценами включно, напр. першими розділами.
        Результат — get_run, прийняття — accept_character_proposal. scope='places' — прохід лише по місцях: модель читає прозу
        й плани сцен і пропонує місця сцен, відомості обстановки місць (entries) і розбіжності з наявними (conflicts), без
        карток персонажів і складу сцен; scope='all' (типово) — пошук персонажів і місць, як раніше. Пропозиція одна на книгу:
        новий пошук будь-якого scope робить попередню неприйнятою (pending_proposal у перегляді).
        place_setting (зі scene_id — одна сцена, без нього — усі, що чекають; у будь-якому режимі твору, бо обстановка не пише тексту книги): модель ролі «Пам'ять»
        записує сталу обстановку місць у картки локацій для сцен, що чекають на неї (етап після пам'яті ще не проходив або має
        пройти знову). Перегляд має scene_ids, scenes_count, calls, cost і plan_fingerprint; запуск — лише з plan_fingerprint
        із показаного перегляду й згодою автора. Збій сцени — попередження в get_run (warning), запуск іде далі.
        Кожну записану сцену той самий запуск одразу звіряє, тож calls рахує до двох викликів на сцену.
        place_compare (так само зі scene_id чи без нього, у будь-якому режимі): модель ролі «Пам'ять» звіряє нові відомості з прози
        сцен із тими, що вже діють у їхніх місцях; несумісні стають відкритими суперечностями, які вирішує автор на сторінці
        «Локації». Перегляд і запуск — як у place_setting; до 8 нових відомостей сцени на виклик.
        memory_entities (без scene_id; у будь-якому режимі твору, бо розмітка не пише тексту книги): модель ролі «Пам'ять» читає
        тексти й цитати старих записів пам'яті, імена карток і назви локацій та ставить записам учасників і локації; наявну
        розмітку не стирає. Перегляд має records_count, groups_count, skipped, calls_bound, cost, cards_count, locations_count і
        plan_fingerprint; запуск — лише з plan_fingerprint із показаного перегляду й згодою автора. Результат — get_run
        (memory_entities.summary). Самим чатом ту саму розмітку роблять get_stage_task і save_stage_result зі stage=memory_entities.
        memory_facts (зі scene_id — одна сцена, без нього — уся книга; у будь-якому режимі твору): модель Ревізора записує зі
        сцен сталі факти, яких звичайна пам'ять не тримає; тексту й журналу не змінює. fact_check (так само): моделі ролей «Пам'ять»
        і Ревізора шукають суперечності між фактами сцени й фактами книжки. Перегляди мають scenes, skipped, calls_bound, cost,
        measured, experimental, notice і plan_fingerprint, а fact_check ще untagged, warning (scenes_without_facts із scenes —
        результат може бути неповним), prompt_json і limits_hint; запуск — лише з plan_fingerprint. Результат — get_run і
        get_fact_findings.
        literary (зі scene_id — одна сцена, без нього — уся книга; у будь-якому режимі твору): Літературний редактор читає прозу й
        лишає зауваги та повтори фраз коментарями чернеток; прози й тексту чернетки не змінює. Перегляд має scenes, skipped,
        reading, overview, calls, cost, model і plan_fingerprint; запуск — лише з plan_fingerprint і тими самими параметрами.
        reading: 'scenes' — виклик на кожну сцену, 'book' — вся книга одним викликом (типово — з налаштувань ролі). Після останньої
        сцени готової книги чи книги по сценах додається огляд усієї книги — ще один платний виклик (overview.included);
        overview=false його прибирає. Непридатну відповідь моделі Obscura питає ще раз, тож calls і верхня межа cost — по два виклики на
        запит. Якщо ліміт відповіді з'їло міркування моделі, повтору немає: запуск зупиняється (failed), доки автор не змінить роль
        literary і не повторить етап в Obscura. scope='repeats' — лише повтори фраз, без моделі й оплати. Результат — get_run (literary).
        Те саме для сцени чат може зробити й сам, без грошей: get_stage_task(stage=literary).
        draft_variant='outline' (лише з action=draft) просить у Белетриста покроковий конспект сцени замість прози: прозу за ним
        пише автор у Ghost Mode, а get_scene_text показує конспект як draft_form='outline'."""
        if action not in RUN_ACTIONS:
            raise ToolError('Невідома дія; можливі: ' + ', '.join(RUN_ACTIONS))
        outline = draft_variant == 'outline'
        if draft_variant is not None and action != 'draft':
            raise ToolError(OUTLINE_DRAFT_ONLY)  # SCENE-OUTLINE-S09
        if until_scene_id is not None and action not in ('rebuild_memory', 'character_extract'):
            raise ToolError(UNTIL_REBUILD_ONLY)  # ONBOARDING §5
        if from_scene_id is not None and action != 'character_extract':
            raise ToolError(FROM_EXTRACT_ONLY)
        if action == 'character_extract' and (from_scene_id is None) != (until_scene_id is None):
            raise ToolError(EXTRACT_BOTH_ENDS)
        if action == 'literary':
            if scope == 'places':
                raise ToolError(LITERARY_SCOPES)
        elif reading is not None or overview is not None or (scope == 'repeats' and action == 'character_extract'):
            raise ToolError(LITERARY_ONLY)
        elif scope is not None and action != 'character_extract':
            raise ToolError(SCOPE_EXTRACT_ONLY)  # LOCATION-ENTRIES §5
        until = identifier(until_scene_id) if until_scene_id is not None else None
        story = identifier(story_id)
        if action == 'character_extract':
            return extract_run(story, scene_id, confirm, budget_limit_usd, plan_fingerprint, group_words,
                               (identifier(from_scene_id), until) if from_scene_id is not None else None, scope or 'all')
        if action == 'literary':
            return literary_run(story, scene_id, confirm, budget_limit_usd, plan_fingerprint, scope or 'all', reading, overview is not False)
        if action in SETTING_RUNS:
            return setting_run(action, story, scene_id, confirm, budget_limit_usd, plan_fingerprint)
        if action == 'memory_entities':
            return entities_run(story, scene_id, confirm, budget_limit_usd, plan_fingerprint)
        if action in FACT_RUNS:
            return fact_run(action, story, scene_id, confirm, budget_limit_usd, plan_fingerprint)
        if action == 'publication_suggest':
            if scene_id is not None:
                raise ToolError('publication_suggest стосується твору: не передавайте scene_id')
        elif scene_id is None and action not in ('audit', 'rebuild_memory'):
            raise ToolError('Для етапу сцени потрібен scene_id')
        scene = identifier(scene_id) if scene_id is not None else None
        audit_scope = ('scene' if scene else 'story') if action == 'audit' else None
        # R-44 PR 4: the auditor writes no story text, so the writing mode limits only the stages and the card suggestion.
        mode = request('GET', f'/api/stories/{story}')['story'].get('writing_mode', 'chat') if audit_scope is None else None
        if mode == 'author':
            raise ToolError(AUTHOR_RUNS)  # R-49: the author writes the prose; the chat runs no model from here
        if audit_scope is None and mode != 'obscura':
            raise ToolError(MEMORY_CHAT_PATH if action == 'rebuild_memory' else CHAT_WRITES)
        build = None
        if action == 'rebuild_memory':
            # R-48 §5: the build starts from the first scene without valid memory, counting the proposed cast.
            build = request('GET', f'/api/stories/{story}/memory-build', params={'until': until} if until else None)
            if scene is None:
                scene = build.get('scene_id')
                if scene is None:
                    raise ToolError(MEMORY_NOTHING)
        if action == 'publication_suggest':
            ready = request('GET', f'/api/stories/{story}/publication/suggestions/readiness')
        elif audit_scope is not None:
            ready = request('POST', f'/api/stories/{story}/audit/preview', json={'scope': audit_scope, 'scene_id': scene})
        else:
            ready = request('GET', f'/api/stories/{story}/readiness',
                            params={'scene_id': scene, 'operation': action, **({'draft_variant': 'outline'} if outline else {}),
                                    **({'memory_until_scene_id': until} if until else {})})['operations'][action]
        budget = request('GET', f'/api/stories/{story}/budget')
        policy = budget.get('policy') or {}
        # STORE-MCP-001 S05: readiness answers 200 with the edition limit as its reason.
        reason = ready.get('reason')
        hint = edition_hint(reason) if isinstance(reason, str) and edition_refusal(reason, '') else None
        blocked_scene = ready.get('carry_blocked_scene')
        editor_approval = EDITOR_APPROVAL.replace('{p0}', blocked_scene) if blocked_scene is not None else None
        # RUN-AUTO-RETRY: `calls` already holds up to one automatic retry per target; a preview without the count has none.
        preview = {'ready': ready.get('ready'), 'reason': hint or editor_approval or reason, 'roles': ready.get('roles') or {},
                   'calls': ready.get('calls'), 'auto_retries': ready.get('auto_retries') or 0,
                   'warnings': ready.get('warnings') or [], 'cost': ready.get('cost'), 'carry_blocked_scene': blocked_scene,
                   'budget': {'limit_usd': usd(budget.get('limit_nanos')), 'spent_usd': usd(budget.get('exposure_nanos')),
                              'available_usd': usd(budget.get('available_nanos')),
                              'default_run_limit_usd': usd(policy.get('default_run_limit_nanos'))}}
        if action == 'publication_suggest':
            preview['selection'] = ready.get('selection')
        if action == 'rebuild_memory':
            preview.update({'scene_id': scene, 'scenes_count': build.get('count') if scene == build.get('scene_id') else None,
                            'unfit_scenes': ready.get('unfit_scenes') or [],
                            'series_refresh': ready.get('series_refresh'), 'cast': ready.get('cast'),
                            'plan_fingerprint': ready.get('plan_fingerprint')})
            if ready.get('series_refresh'):
                preview['series_refresh_hint'] = MEMORY_SERIES_HINT
        if audit_scope is not None:
            cost = ready.get('cost') or {}
            preview.update({'links': ready.get('links') or [], 'invalid_scenes': ready.get('invalid_scenes'),
                            'plan_fingerprint': ready.get('plan_fingerprint'),
                            'cost': {key: cost.get(key) for key in ('per_call_usd', 'total_usd', 'typical_usd', 'reason')}})
        if not confirm:
            return {'started': False, 'preview': preview,
                    'message': editor_approval or 'Покажіть перегляд авторові; запуск — лише після його згоди, викликом з confirm=true'}
        if not ready.get('ready'):
            if hint or editor_approval:
                raise ToolError(hint or editor_approval)
            raise ToolError(MEMORY_APPROVAL if ready.get('can_confirm') else f"Запуск не готовий: {ready.get('reason')}")
        if action == 'publication_suggest':
            body: dict[str, Any] = {'story_id': story, 'mode': 'publication_suggest'}
            selection = ready.get('selection') or {}
            if selection_key or selection.get('included', 0) < selection.get('total', 0):
                # R16-SUGGEST-S07: the key of the preview shown; without it, the fresh readiness of this confirm call.
                body['expected_selection'] = selection_key or selection.get('key')
        elif audit_scope is not None:
            if not plan_fingerprint:
                raise ToolError(AUDIT_FINGERPRINT)
            body = {'story_id': story, 'scene_id': scene, 'mode': 'audit', 'audit_scope': audit_scope,
                    'audit_plan_fingerprint': plan_fingerprint}
        elif action == 'rebuild_memory':
            if not plan_fingerprint:
                raise ToolError(MEMORY_FINGERPRINT)
            # The preview of this very call is fresh: a fingerprint of an older one is refused before anything is changed.
            if plan_fingerprint != ready.get('plan_fingerprint'):
                raise ToolError(MEMORY_PLAN_STALE)
            # Infer writes the casts before the run is queued: a refused enqueue (budget, limits) leaves them written, with no run.
            # R-48 §5.1: the casts from the names in the prose go in right before the run; the fingerprint hashes the result.
            revision = request('GET', f'/api/stories/{story}')['story']['revision']
            cast = send('POST', f'/api/stories/{story}/scene-cast/infer', json={'expected_revision': revision})
            if cast.status_code == 409:
                raise ToolError(MEMORY_PLAN_STALE)
            if cast.status_code >= 400:
                raise ToolError(f'Obscura відповіла {cast.status_code}: {_detail(cast)}')
            body = {'story_id': story, 'scene_id': scene, 'mode': 'rebuild_memory', 'memory_plan_fingerprint': plan_fingerprint,
                    **({'memory_until_scene_id': until} if until else {})}
        else:
            body = {'story_id': story, 'scene_id': scene, 'mode': 'stage', 'stage': action}
            if outline:
                body['draft_variant'] = 'outline'
        if budget_limit_usd is not None:
            body['budget_limit_usd'] = budget_limit_usd
        payload = {'request_id': 'mcp-' + uuid.uuid4().hex, 'request': body}
        if action == 'rebuild_memory':
            queued = send('POST', '/api/runs', json=payload)
            if queued.status_code == 409 and MEMORY_PLAN_CHANGED in _original(queued):
                raise ToolError(MEMORY_PLAN_STALE)
            if queued.status_code >= 400:
                edition_check(queued)
                raise ToolError(f'Obscura відповіла {queued.status_code}: {_detail(queued)}')
            run = queued.json()
        else:
            run = request('POST', '/api/runs', json=payload)
        return {'started': True, 'run_id': run['id'], 'state': run['state'], 'preview': preview}

    @server.tool()
    def get_run(run_id: str, cancel: bool = False) -> dict[str, Any]:
        """Стан запуску Obscura: state (queued, running, completed, failed, cancelled…), помилка, спроби (state, error,
        result_version_id), для character_extract — блок character_extract (scope запуску, phase, calls_made, groups_pending
        і пропозиція персонажів і місць сцен, поки її можна прийняти; proposal_scope — її scope: для places пропозиція має
        entries — відомості обстановки місць (id pe<N>, scene_id, path, aspect, text, quote, source prose|plan, sources,
        selected — чи вибрана типово) і conflicts — розбіжності з наявними відомостями (id pc<N>)), для memory_entities — блок memory_entities (phase, calls_made,
        groups_pending і summary: marked, nothing_found, skipped, partial, calls, cost_usd), для memory_facts і
        fact_check — блок із тією самою назвою (phase, calls_made, summary; partial — запуск зупинено раніше, partial_scenes —
        скільки сцен перевірено не повністю: не кажіть «перевірено повністю», якщо їх більше за 0), для literary — блок
        literary (phase, reading, steps_pending і results — рядок на крок: scene_id, skipped — причина пропуску, retried — повтор теж не вдався, placed — скільки зауваг
        стали коментарями, repeats, dropped і repeats_dropped — понад ліміти, unplaced — зауваги без місця з причиною, scenes — куди
        їх записано, series: left_out — записи попередніх книг серії не вмістилися в запит), для publication_suggest — актуальні пропозиції картки, для audit — область (audit_scope) і
        checkpoint зупинки: state=needs_review і checkpoint.scene_id — сцена, де Ревізор знайшов розбіжність чи не зміг
        перевірити зв'язок; рішення ухвалює й перевірку продовжує автор у вікні Obscura. Грошей не коштує. Довгий запуск не
        чекайте в одному виклику: перевіряйте стан повторно. auto_retry_pending {scene_id, stage} — запуск чекає на
        автоматичний повтор етапу після збою: остання спроба failed тоді не є зупинкою запуску, перевірте стан пізніше.
        cancel=true спершу скасовує запуск — лише той, що почав чат."""
        run_path = f'/api/runs/{identifier(run_id)}'
        if cancel:
            request('POST', f'{run_path}/cancel', json={})
        data = request('GET', run_path)
        run = data['run']
        mode = run['request'].get('mode')
        result: dict[str, Any] = {
            'run_id': run['id'], 'story_id': run['story_id'], 'state': run['state'], 'error': run.get('error'),
            'warning': run.get('warning'), 'action': run['request'].get('stage') if mode == 'stage' else mode,
            'scene_id': run['request'].get('scene_id'), 'origin': run.get('origin'),
            'auto_retry_pending': data.get('auto_retry_pending'),
            'attempts': [{'stage': a.get('stage'), 'state': a.get('state'), 'error': a.get('error'),
                          'result_version_id': a.get('result_version_id')} for a in data.get('attempts') or []]}
        if mode == 'audit':
            result['audit_scope'] = run['request'].get('audit_scope')
            result['checkpoint'] = run.get('checkpoint')
        if mode == 'character_extract':
            # R-51: the proposal belongs to this run only while it is the book's current one; a newer run supersedes it.
            checkpoint = run.get('checkpoint') or {}
            proposal = scope = None
            found = send('GET', f"/api/stories/{identifier(run['story_id'])}/character-proposal")
            if found.status_code == 200 and found.json().get('run_id') == run['id']:
                proposal, scope = found.json().get('proposal'), found.json().get('scope')
            # Phase `done` keeps no running state: the calls are those of the published proposal.
            calls_made = (checkpoint.get('state') or checkpoint.get('proposal') or {}).get('calls')
            result['character_extract'] = {'scope': run['request'].get('extract_scope', 'all'),
                                           'phase': checkpoint.get('phase'), 'calls_made': calls_made,
                                           'groups_pending': len(checkpoint['pending']) if 'pending' in checkpoint else None,
                                           'proposal': proposal, 'proposal_scope': scope}
        if mode == 'memory_entities':
            # MEMORY-ENTITIES-S08: phase `marking` counts calls in the checkpoint, phase `done` keeps them in the summary.
            checkpoint = run.get('checkpoint') or {}
            summary = checkpoint.get('summary')
            result['memory_entities'] = {'phase': checkpoint.get('phase'),
                                         'calls_made': checkpoint.get('calls', (summary or {}).get('calls')),
                                         'groups_pending': len(checkpoint['pending']) if 'pending' in checkpoint else None,
                                         'summary': summary}
        if mode == 'literary':
            checkpoint = run.get('checkpoint') or {}
            result['literary'] = {'phase': checkpoint.get('phase'), 'reading': checkpoint.get('reading'),
                                  'steps_pending': len(checkpoint['pending']) if 'pending' in checkpoint else None,
                                  'results': checkpoint.get('results') or []}
        if mode in FACT_RUNS:
            checkpoint = run.get('checkpoint') or {}
            summary = checkpoint.get('summary')
            result[mode] = {'phase': checkpoint.get('phase'), 'calls_made': checkpoint.get('calls', (summary or {}).get('calls')),
                            'summary': summary}
        if mode == 'publication_suggest':
            suggestions = request('GET', f"/api/stories/{identifier(run['story_id'])}/publication/suggestions")
            result['suggestions'] = {'proposals': suggestions.get('proposals') or [], 'history': suggestions.get('history') or []}
        return result

    @server.tool()
    def open_character_search(story_id: str, from_scene_id: str | None = None, until_scene_id: str | None = None,
                              group_words: int | None = None, restart: bool = False, plan_fingerprint: str | None = None,
                              confirm: bool = False, scope: Literal['all', 'places'] = 'all') -> dict[str, Any]:
        """Пошук персонажів самим чатом (без моделі Obscura й без грошей), у будь-якому режимі твору. Без confirm — перегляд:
        групи сцен, пропущені сцени, межа завдань, plan_fingerprint і наявна сесія chat_session; покажіть його авторові. З його
        згоди — той самий виклик з confirm=true і plan_fingerprint відкриває сесію; незавершена сесія над тим самим діапазоном
        і scope продовжується з місця зупинки, restart=true починає заново. Діапазон — обидві межі from_scene_id і until_scene_id або
        жодної (уся книга). scope='places' — прохід лише по місцях (проза й плани сцен; місця, відомості обстановки й
        розбіжності, без карток персонажів), як start_run(action=character_extract, scope='places'). Далі:
        get_stage_task(stage=character_extract, story_id) і save_stage_result, доки done не стане true."""
        story = identifier(story_id)
        if (from_scene_id is None) != (until_scene_id is None):
            raise ToolError(EXTRACT_BOTH_ENDS)
        span = {'from_scene_id': from_scene_id, 'until_scene_id': until_scene_id} if from_scene_id else {}
        words = {} if group_words is None else {'group_words': group_words}
        scoped = {'scope': scope} if scope != 'all' else {}  # `all` sends no scope, as before LOCATION-ENTRIES
        ready = request('POST', f'/api/stories/{story}/character-extract/preview',
                        json={**words, **span, **scoped, 'executor': 'chat'})
        preview = {'ready': ready.get('ready'), 'reason': ready.get('reason'), 'groups_count': len(ready.get('groups') or []),
                   'scenes_count': ready.get('scenes_count'), 'skipped': ready.get('skipped') or [],
                   'calls_bound': ready.get('calls_bound'), 'cards_count': ready.get('cards_count'),
                   'has_protagonist': ready.get('has_protagonist'), 'pending_proposal': ready.get('pending_proposal'),
                   'plan_fingerprint': ready.get('plan_fingerprint'), 'scope': scope, 'chat_session': ready.get('chat_session')}
        if not confirm:
            return {'opened': False, 'preview': preview,
                    'message': 'Покажіть перегляд авторові; відкриття — лише після його згоди, викликом з confirm=true і plan_fingerprint'}
        if not ready.get('ready'):
            raise ToolError(f"Пошук не готовий: {ready.get('reason')}")
        if not plan_fingerprint:
            raise ToolError(CHAT_EXTRACT_FINGERPRINT)
        if plan_fingerprint != ready.get('plan_fingerprint'):
            raise ToolError(CHAT_EXTRACT_STALE)
        response = send('POST', f'/api/stories/{story}/character-extract/chat-session',
                        json={**words, **span, **scoped, 'extract_plan_fingerprint': plan_fingerprint, 'restart': restart})
        if response.status_code == 409 and EXTRACT_PLAN_CHANGED in _original(response):
            raise ToolError(CHAT_EXTRACT_STALE)
        if response.status_code >= 400:
            edition_check(response)
            raise ToolError(f'Obscura відповіла {response.status_code}: {_detail(response)}')
        return {'opened': True, 'session': response.json(),
                'message': 'Далі: get_stage_task(stage=character_extract, story_id) → save_stage_result, доки done не стане true'}

    @server.tool()
    def set_memory_limit(story_id: str, until_scene_id: str | None = None, confirm: bool = False) -> dict[str, Any]:
        """Межа, до якої чат будує пам'ять сцен (until_scene_id включно; без нього — до кінця книги). Записати її можна в
        будь-якому режимі, але у творі «obscura» пам'ять будує модель Obscura, і завдань пам'яті чат не отримає. Без confirm — перегляд: поточна межа й кількість сцен до нової межі; покажіть авторові. З confirm=true межа
        записується, а склад сцен заповнюється з імен у прозі, як перед побудовою пам'яті. Далі: get_stage_task(stage=memory,
        story_id) → save_stage_result(stage=memory, scene_id із завдання), доки done не стане true."""
        story = identifier(story_id)
        limit = request('GET', f'/api/stories/{story}/chat-memory')
        ids = [scene['id'] for scene in request('GET', f'/api/stories/{story}')['scenes']]
        count = len(ids) if until_scene_id is None else (ids.index(until_scene_id) + 1 if until_scene_id in ids else None)
        if not confirm:
            return {'set': False, 'limit': limit, 'until_scene_id': until_scene_id, 'scenes_count': count,
                    'message': 'Покажіть авторові межу й кількість сцен; запис — лише після його згоди, викликом з confirm=true'}
        response = send('PUT', f'/api/stories/{story}/chat-memory',
                        json={'until_scene_id': until_scene_id, 'expected_revision': limit['revision']})
        if response.status_code >= 400:
            edition_check(response)
            raise ToolError(f'Obscura відповіла {response.status_code}: {_detail(response)}')
        written = response.json()
        return {'set': True, 'limit': {key: written[key] for key in ('until_scene_id', 'revision')},
                'cast_changed': written.get('cast_changed') or [],
                'message': 'Далі: get_stage_task(stage=memory, story_id) → save_stage_result(stage=memory, scene_id із завдання)'}

    @server.tool()
    def get_fact_findings(story_id: str, scene_id: str | None = None) -> dict[str, Any]:
        """Знахідки перевірки фактів (лише читання, грошей не коштує). Без scene_id — стан книги: сцени з числом знахідок, станом
        (unchecked, complete, partial — перевірено частково, stale — сцену змінено після перевірки), попередженням warning і порогом
        threshold. Зі scene_id — findings (own і book: текст і дослівна цитата, а для постійного поля героя — slot_name (clothing —
        одяг, carried — при собі, location — місце, body — тілесний стан, company — з ким) і slot_owner, його ім'я;
        source — сцена-джерело, confidence, explanation,
        judge.reason; pending — ще не розібрано), dismissed (відхилені автором), reasons і warning. Знахідка — припущення моделі:
        покажіть авторові обидві цитати. Відхиляє знахідки й змінює поріг лише автор в Obscura."""
        story = identifier(story_id)
        if scene_id is None:
            return {**request('GET', f'/api/stories/{story}/fact-check'), 'notice': NOT_PROOF}
        scene = identifier(scene_id)
        if scene not in {item['id'] for item in request('GET', f'/api/stories/{story}')['scenes']}:
            raise ToolError('Сцени немає в цьому творі')
        return {**request('GET', f'/api/scenes/{scene}/fact-check'), 'notice': NOT_PROOF}

    @server.tool()
    def accept_character_proposal(story_id: str, run_id: str, fingerprint: str, cards: list[dict[str, Any]] | None = None,
                                  name_updates: list[dict[str, Any]] | None = None, protagonist: bool = False,
                                  casts: list[str] | None = None, locations: list[dict[str, Any]] | None = None,
                                  entries: list[str] | None = None, conflicts: list[str] | None = None,
                                  resolutions: dict[str, dict[str, Any]] | None = None, declined: list[str] | None = None,
                                  confirm: bool = False) -> dict[str, Any]:
        """Прийняти вибране з пропозиції персонажів і місць завершеного запуску character_extract (run_id і
        proposal.fingerprint — з get_run). cards — [{key, names}]: нові картки за key із пропозиції, names — імена, які автор
        лишає; name_updates — [{card_id, names}]: нові імена наявних карток; protagonist=true — позначити головного героя;
        casts — scene_id сцен, чий склад із пропозиції приймаємо; locations — [{scene_id, places}]: місця сцени за шляхами
        (path) з пункту proposal.locations цієї сцени; entries — id відомостей обстановки (pe<N>) і conflicts — id
        розбіжностей (pc<N>) з пропозиції scope='places' (передайте id, які вибрав автор, — типово ті, де selected=true; без них нічого не приймається; розбіжність із відомістю цієї
        самої пропозиції приймається лише разом із нею). resolutions — {pc<N>: {action, text}}: рішення автора для вибраної
        розбіжності, action — лише з її actions: keep — діє наявна відомість, replace — діє нова в усій
        книзі, from_scene — нова діє від цієї сцени, both — обидва правильні, з text — одним рядком до 300 знаків; недіючий текст
        лишається на картці, і автор може змінити вибір; без рішення розбіжність лишається
        відкритою на картці місця. declined — id відомостей (selected=true), які автор відхилив: пошук їх більше не
        пропонуватиме. Усе, що не вибрано, лишається не прийнятим. Без confirm нічого не пише:
        повертає, що буде застосовано й пропущено (applied, skipped, changed_card_ids, changed_scene_ids,
        changed_location_ids, stale_memory_scenes) — покажіть це авторові; запис — лише після його згоди, викликом з
        confirm=true. Прийняття одне, однією транзакцією; пам'ять сцен зі зміненим складом чи місцями (stale_memory_scenes)
        після цього варто перебудувати. Грошей не коштує."""
        story = identifier(story_id)
        body = {'run_id': identifier(run_id), 'fingerprint': fingerprint, 'cards': cards or [], 'name_updates': name_updates or [],
                'protagonist': protagonist, 'casts': casts or [], 'locations': locations or [],
                'entries': entries or [], 'conflicts': conflicts or [],
                'resolutions': resolutions or {}, 'declined': declined or []}
        result = request('POST', f'/api/stories/{story}/character-proposal/accept', json={**body, 'dry_run': not confirm})
        if not confirm:
            return {'accepted': False, 'preview': result,
                    'message': 'Покажіть авторові, що буде застосовано; запис — лише після його згоди, викликом з confirm=true'}
        return {'accepted': True, 'result': result}

    @server.tool()
    def next_steps(scene_id: str) -> str:
        """Що робити далі в Obscura після збереження чернетки."""
        context = request('GET', f'/api/scenes/{identifier(scene_id)}/writing-context')
        story_id = identifier(context['story_id'])
        url = f"{base()}/stories/{story_id}?scene={scene_id}&material=draft"
        story = request('GET', f'/api/stories/{story_id}')
        mode = story['story'].get('writing_mode')
        obscura_writes = mode == 'obscura'

        def place_setting(number: int) -> str:
            """LOCATION-ENTRIES (design §4.1): the place setting of this scene and of the scenes waiting for it. The chat
            («chat», «Пишу сам») takes the tasks itself, and the task of a keyed scene that now skips the stage as
            `no_places`, `flashback` or `bible` removes its traces; in «obscura» the separate run writes the waiting ones, and the
            memory stage of such a keyed scene, followed by its `place_setting`, removes its traces. The scenes waiting for
            the comparison (`place_compare`, S16) come last."""
            places = request('GET', f'/api/stories/{story_id}/locations')
            waiting, comparing = places['waiting_scene_ids'], places['waiting_compare_scene_ids']
            lines = []
            skip = context['place_setting_skip']
            keyed = next((item.get('place_setting_key') for item in story['scenes'] if item['id'] == scene_id), None)
            traces = skip in SETTING_TRACES and keyed is not None
            if obscura_writes:
                # The bridge refuses the chat's stage task here; the memory stage of the scene is followed by its
                # `place_setting`, which removes the traces of a keyed scene that now skips it.
                if traces:
                    lines.append(f"{SETTING_TRACES[skip]}, а обстановка, записана з неї раніше, лишилася в картках локацій: її "
                                 f"зніме пам’ять сцени, побудована знову, — start_run(action='memory', scene_id='{scene_id}'): "
                                 "спершу перегляд без confirm, запуск лише після згоди автора (коштує грошей).")
                if waiting:
                    lines.append(f"Сцени, що чекають на обстановку місць ({len(waiting)}): start_run(action='place_setting') — "
                                 "спершу перегляд без confirm, запуск із plan_fingerprint лише після згоди автора (коштує грошей).")
                if comparing:  # LOCATION-ENTRIES-S16
                    lines.append(f"Сцени, що чекають на звірку обстановки ({len(comparing)}): start_run(action='place_compare') — "
                                 "спершу перегляд без confirm, запуск із plan_fingerprint лише після згоди автора (коштує грошей).")
                return ''.join(f'\n{number + index}. {line}' for index, line in enumerate(lines))
            if skip is None:
                lines.append("Після пам’яті сцени запишіть сталу обстановку її місць у картки локацій: "
                             f"get_stage_task(stage='place_setting', scene_id='{scene_id}') і save_stage_result.")
            elif traces:
                lines.append(f"{SETTING_TRACES[skip]}, а обстановка, записана з неї раніше, лишилася в картках локацій: "
                             f"get_stage_task(stage='place_setting', scene_id='{scene_id}') зніме її.")
            others = [item for item in waiting if item != scene_id]
            if others:  # the first WAITING_SHOWN ids: a long book does not fill the answer with them
                more = f' і ще {len(others) - WAITING_SHOWN}' if len(others) > WAITING_SHOWN else ''
                lines.append(f"Сцени, що чекають на обстановку місць ({len(others)}): для кожної get_stage_task(stage="
                             "'place_setting', scene_id) і save_stage_result; scene_id: "
                             + ', '.join(others[:WAITING_SHOWN]) + more + '.')
            if comparing:  # LOCATION-ENTRIES-S16: this scene too, once its setting is written
                more = f' і ще {len(comparing) - WAITING_SHOWN}' if len(comparing) > WAITING_SHOWN else ''
                lines.append(f"Сцени, що чекають на звірку обстановки ({len(comparing)}): для кожної get_stage_task(stage="
                             "'place_compare', scene_id) і save_stage_result, доки left не стане 0; scene_id: "
                             + ', '.join(comparing[:WAITING_SHOWN]) + more + '.')
            return ''.join(f'\n{number + index}. {line}' for index, line in enumerate(lines))
        prose = next((item.get('heads') or {} for item in story['scenes'] if item['id'] == scene_id), {}).get('prose')
        review = '' if prose is None else (
            " За бажанням перед пам’яттю — літературна перевірка: зауваги й повтори фраз стануть коментарями чернетки, проза не зміниться. "
            f"Її робить сам чат — get_stage_task(stage='literary', scene_id='{scene_id}') і save_stage_result — або модель Obscura: "
            "start_run(action='literary'), спершу перегляд без confirm, запуск лише після згоди автора (коштує грошей).")
        if mode == 'author':
            return (f'Відкрийте сцену в Obscura: {url}\n'
                    '1. Твір у режимі «Пишу сам»: прозу пише автор у редакторі Obscura або в режимі Ghost Mode (open_ghost_mode).' + review + '\n'
                    '2. Коли проза готова, пам’ять сцени можна пройти з чату: get_stage_task(stage=\'memory\') і save_stage_result; '
                    'або автор будує її в Obscura.' + place_setting(3))
        stages = ("4. Твір у режимі «пише Obscura»: етапи запускає start_run(action='brief'|'draft'|'edit'|'memory') — спершу "
                  "перегляд без confirm, запуск лише після згоди автора (коштує грошей); стан і результат — get_run.") if obscura_writes else (
                  "4. Етапи можна пройти й з чату: get_stage_task(stage='brief') — завдання, get_stage_task(stage='edit') — редактура "
                  "чернетки, get_stage_task(stage='memory') — пам’ять затвердженої прози; відповідь зберігає save_stage_result.")
        return (f'Відкрийте сцену в Obscura: {url}\n'
                '0. Щоб доопрацювати чернетку з чату, спершу прочитайте її (get_scene_text) і пишіть поверх прочитаного.\n'
                '1. Перегляньте чернетку в редакторі; попередня версія лишається в історії версій.\n'
                '2. За потреби доопрацюйте текст у режимі Ghost Mode: open_ghost_mode дасть посилання, що відкриє його одразу.\n'
                '3. Коли текст готовий, затвердіть прозу й оновіть пам’ять сцени, щоб наступні сцени її бачили.' + review + '\n' + stages +
                place_setting(5))

    return server


def build_client(url: str) -> httpx.Client:
    return httpx.Client(base_url=url, timeout=30, headers=BRIDGE_HEADERS)


def connection_for(url: str | None, data_dir: Path | None) -> Connection:
    """STORE-MCP: `--url` is used as given; the installed bridge or an explicit `--data-dir` searches the record and
    starts Obscura. A checkout without arguments keeps the old address, because its `storygen` serves ./data on 8760
    and writes no record: searching the default library there would start a second Obscura over another folder."""
    if url is not None:
        return Connection(None, check_url(url), client_factory=build_client)
    if data_dir is None and not getattr(sys, 'frozen', False):
        return Connection(None, DEFAULT_URL, client_factory=build_client)
    if data_dir is None:
        from ..desktop import default_data_dir
        data_dir = default_data_dir()
    return Connection(paths.resolved(data_dir), None, client_factory=build_client)


def _utf8_streams() -> None:
    """Clients read the bridge through pipes, which Windows opens in the ANSI code page: Ukrainian help and errors
    would crash it. The MCP transport wraps the byte stream itself, so this only changes text written by the bridge."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8')


def main(argv: list[str] | None = None) -> None:
    _utf8_streams()
    parser = argparse.ArgumentParser(prog='storygen-mcp', description='MCP-сервер (stdio) для локальної Obscura')
    parser.add_argument('--url', default=None,
                        help='адреса запущеної Obscura; без неї установлений міст (або міст із --data-dir) сам знаходить Obscura теки творів і за потреби запускає її')
    parser.add_argument('--data-dir', type=Path, default=None, help='тека творів (типово %%USERPROFILE%%\\Obscura в установленій збірці)')
    parser.add_argument('--client-name', default=None, help='назва клієнта для позначки версій (типово з clientInfo)')
    parser.add_argument('--self-check', action='store_true',
                        help='перевірка збирання: створити HTTP-клієнт, як перший виклик інструмента, і вийти')
    args = parser.parse_args(argv)
    if args.self_check:
        # STORE-MCP: the build runs this next to Obscura.exe; `--help` alone never creates the TLS context httpx needs.
        build_client(DEFAULT_URL).close()
        plugin = guide_plugin()
        if plugin is not None:
            skill_bundles.guide_text(plugin, 'start-story')
        print('storygen-mcp: ok')
        print(f"guide: {'ok' if plugin is not None else 'absent'}")
        raise SystemExit(0)
    connection = connection_for(args.url, args.data_dir)
    try:
        build_server(None, args.client_name, connection=connection).run('stdio')
    finally:
        connection.close()


if __name__ == '__main__':
    main()
