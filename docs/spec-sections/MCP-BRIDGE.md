<a id="mcp-bridge"></a>
### Requirement: MCP-BRIDGE — Локальний MCP-клієнт до сервера Obscura

Застосунок SHALL мати stdio MCP-сервер `storygen-mcp` (`src/storygen/mcp/bridge.py`, extra `[mcp]` з `mcp==2.3.0`, console script), через який чат-клієнт (Claude Desktop, Claude Code, Codex CLI) працює з Obscura на цьому комп’ютері: з `--url` — лише за цією адресою; установлений міст або міст із `--data-dir` — з Obscura теки творів (типово `%USERPROFILE%\Obscura`), яку сам знаходить і за потреби тихо запускає ([STORE-MCP-001](STORE-MCP-001.md#store-mcp-001)); міст робочої копії без аргументів — з `http://127.0.0.1:8760`, портом `storygen` робочої копії. Клієнт MUST не відкривати базу й файли творів (з теки творів він читає лише запис запущеного сервера `server.json`, DESKTOP-001) і не мати власного стану творів: кожен інструмент — HTTP-запит до поточної адреси сервера через `httpx` без заголовка `Origin`, із заголовком `X-Obscura-Client: mcp` на кожному запиті (`build_client`, WRITING-MODE) і з таймаутом 30 с. Тому PIPE-002 (один виконавець на каталог) і SECURITY-001 не змінюються. Адреса з не-loopback хостом (поза `127.0.0.1`, `localhost`, `::1`) або не `http` зупиняє клієнт на старті. Obscura модель для цього не викликає й бюджет не рахує; ключів і значень середовища клієнту не віддає, а промпти — лише як робочі інструкції етапів (`instructions`, пакет 3) і, на прохання, як тексти налаштувань ролей (`get_settings`).

Набір інструментів SHALL бути рівно таким: `list_stories` (`GET /api/stories`: неархівовані твори з `id`, назвою, мовою, рейтингом, режимом `writing_mode` і кількістю сцен), `get_story(story_id)` (`revision`, `content_rating`, `target_words`, `writing_mode` і персонажі `characters: [{id, name}]` твору; `plan_preamble: {text, plan_version_id, editable}` (PLAN-PREAMBLE); сцени з позицією, назвою, `revision` і станом тим самим словником, що список сцен: `not_started`, `no_text`, `draft`, `outline` (чернетка-конспект без прози, [SCENE-OUTLINE](SCENE-OUTLINE.md#scene-outline) S11), `prose`, `needs_review`; з R-44 сцена також має `validity` і `links` з [VALID-LINKS](VALID-LINKS.md#valid-links), а стан дописаної сцени виводиться з них: `valid` — `prose`, `unchecked`/`discrepancy` — `needs_review`), `get_scene_context(scene_id)` (`GET /api/scenes/{id}/writing-context` як є), `get_scene_text(scene_id, material, offset=0, max_chars=20000)` (`GET /api/scenes/{id}/text/{material}`, `material` перевіряється переліком `plan`, `brief`, `draft`, `prose`, `memory` до запиту), `import_plan_and_characters(story_id, plan_markdown?, characters_markdown?, locations_markdown?, mark_unchecked?)` (той самий `POST /api/stories/{id}/sources`, що форма імпорту, без автоматичного повтору; `locations_markdown` — файл локацій [LOCATION-ENTRIES](LOCATION-ENTRIES.md#location-entries); коли файл змінив показані відомості сцен із завданням, результат має `dependent_scenes [{id, title}]` і `marked`, а `POST …/links/invalidate` з `reason.kind='location'` міст шле лише з `mark_unchecked=true` — відповіддю автора, яку чат питає до імпорту ([VALID-CARDS](VALID-CARDS.md#valid-cards)); збій читання назв дає `titles_unavailable: true` і не ховає записаного імпорту), `save_draft(scene_id, text, expected_revision, context_fingerprint, draft_version_id, content_format='markdown', model?)` (`draft_version_id` обов’язковий у схемі: рядок або `null`, коли чернетки ще немає) `next_steps(scene_id)` (посилання на сцену в Obscura й подальші кроки), а також інструменти початку твору: `create_story(title, language='uk', target_words=7000, content_rating?, writing_mode='chat')` (`POST /api/stories`; повертає й `writing_mode`), `get_templates(language)` (вміст `static/templates/story-plan[-en].md`, `characters[-en].md` і `locations[-en].md` — тих самих файлів, що дає сторінка твору; `language ∈ {uk, en}` перевіряється до запиту), `update_story(story_id, expected_revision, title?, language?, content_rating?)`, `update_plan_preamble(story_id, text, plan_version_id)` (`PUT /api/stories/{id}/plan-preamble`, PLAN-PREAMBLE), `add_scene(story_id, title, plan_markdown?, position?, target_words=1000, character_ids?)` (`POST /api/stories/{id}/scenes`; без плану діє SCENE-PLAN-TEMPLATE) і `update_scene(story_id, scene_id, expected_revision, plan_markdown?, plan_version_id, title?, target_words?, character_ids?, prose_language?)` (`PATCH /api/scenes/{id}`), а також `open_ghost_mode(story_id, scene_id, draft_version_id?)` шість інструментів публікації: `get_publication`, `update_publication`, `add_signature`, `upload_cover`, `generate_cover`, `export_book` три інструменти налаштувань: `get_settings`, `update_settings`, `apply_role_preset` два інструменти етапів з чату: `get_stage_task`, `save_stage_result` два інструменти запусків: `start_run`, `get_run`, провідник `get_guide(task, reference?)`, `import_manuscript` ([MANUSCRIPT-IMPORT](MANUSCRIPT-IMPORT.md#manuscript-import)), `keep_scene_memory(story_id, scene_id, prose_version_id, memory_version_id)` (рішення «Залишити попередню пам'ять», [VALID-MEMORY](VALID-MEMORY.md#valid-memory)) і два інструменти карток персонажів: `get_characters`, `update_characters` (R-52) і прийняття пропозиції персонажів `accept_character_proposal` (картки, імена, герой, склад і місця сцен `locations`; [CHARACTER-EXTRACT](CHARACTER-EXTRACT.md#character-extract)), `get_fact_findings(story_id, scene_id?)` (знахідки перевірки фактів, лише читання; MCP-BRIDGE-S58), а також `open_character_search` і `set_memory_limit` (пошук персонажів і пам'ять до межі самим чатом; MCP-BRIDGE-S59, S60) — разом тридцять шість. `get_guide` HTTP-запиту не робить: він повертає текст скіла Obscura (шість: `start-story`, `draft-scene`, `publish`, `revise`, `series-bible`, `setup-models`) з переліком його довідок або текст довідки з плагіна поруч із мостом ([CLAUDE-SKILLS](CLAUDE-SKILLS.md#claude-skills)); `INSTRUCTIONS` радять викликати його першим лише клієнтам, у яких скілів Obscura немає; і `INSTRUCTIONS`, і опис `get_guide` називають усі шість скілів, а `revise` — коротко як правку вже написаного твору (зміна факту, локальна правка). Перейменування чи видалення інструмента вимагає оновити скіли плагіна `obscura` ([CLAUDE-SKILLS](CLAUDE-SKILLS.md#claude-skills), S03). `generate_cover(story_id, palette='ink')` читає збережену картку й передає її `title`, `cycle_title`, `cycle_number`, `author_ids`, `language` у `POST /api/stories/{id}/publication/cover/generate` (R16-COVER-S03); палітра перевіряється переліком `ink`, `paper`, `wine`, `forest` до запиту; повертає `{cover_id, width, height, mime_type}` і картку не змінює. `open_ghost_mode` нічого не змінює: один `GET /api/stories/{id}` перевіряє, що сцена належить твору, має чернетку і її голова дорівнює `draft_version_id` (якщо передано); інакше помилка інструмента без посилання. Він повертає `{url, draft_version_id}` з адресою `/stories/{story}?scene={scene}&material=draft&ghost=1[&draft=…]` (GHOST-REWRITE) на базі поточної адреси сервера. `writing-context` для цього не використовується, бо в Store-збірці його блокує межа рейтингу, а сам режим межею не обмежений; браузер відкриває автор кліком. `next_steps` радить `open_ghost_mode`. Інструментів видалення, кошика, перестановки сцен, запуску конвеєра поза одним етапом сцени, побудовою пам'яті книги чи пропозицією картки публікації (`start_run`, лише в режимі `obscura` і після перегляду) та перевіркою зв'язків Ревізором (`start_run(action='audit')`, у будь-якому режимі й після перегляду), запуску оцінювача, налаштувань оцінювача й бюджету, зміни промптів і ключів немає; з властивостей твору чат змінює лише назву, мову й рейтинг, а з плану твору — вступ (`update_plan_preamble`), картки персонажів — без вилучення картки цілком (`update_characters`), картку публікації — інструментами публікації, а профіль письма й моделі ролей — інструментами налаштувань. Ідентифікатори твору, сцени, кожен із `character_ids`, `author_ids`, `translator_ids`, непорожні `draft_version_id` (зокрема в `open_ghost_mode`), `plan_version_id`, `cover_id` і `profile_id` пресета MUST відповідати `[A-Za-z0-9_-]{1,64}` до формування запиту: інакше `..`, `/` чи `?` в ідентифікаторі (наприклад, з prompt injection у тексті плану) спрямували б запит на інший ендпоінт, як-от скасування запуску. Недоступний сервер повертається як помилка інструмента «Obscura не запущено за адресою <url>…», а відповідь ≥ 400 — як помилка з кодом і текстом сервера (`detail` або тіло результату імпорту).

Інструменти публікації (R16-META, EXPORT) SHALL бути такими: `get_publication(story_id, genres_language?)` читає `GET /api/stories/{id}/publication` і `GET /api/publication-signatures?include_archived=true` та повертає `card` (поля `PublicationData` і `revision`), `revision`, `effective_title`, `ai_involvement_hint` (`value`, `reason`, `scenes`, `ai_share` з відповіді сервера, R16-META-S05; лише порада, інструмент її не записує), `cover` (`id`, `width`, `height`, `mime_type` або `null`; без `relative_path`) і `signatures` (`id`, `display_name`, `revision`, `archived`); з `genres_language ∈ {uk, en}` додає каталог жанрів FB2 з `GET /api/publication/genres` (`code`, `label`; коди однакові для обох мов). `update_publication(story_id, expected_revision, fields)` змінює лише передані поля: порожній `fields` чи поле поза `PublicationData` → помилка без запиту; клієнт читає картку й довідник підписів, розбіжність ревізії з `expected_revision` → помилка «Obscura відповіла 409 … (get_publication)» без `PUT`; потім накладає поля на прочитану картку й надсилає повну картку `PUT /api/stories/{id}/publication` з тією самою ревізією, тож сервер повторює перевірку. Результат — збережена картка в тій самій формі, що й `get_publication`, але без `ai_involvement_hint`: відповідь `PUT` підказки не має. `expected_signature_revisions` клієнт бере з довідника, прочитаного в тому самому виклику, для всіх `author_ids`/`translator_ids` злитої картки; id, якого немає в довіднику, → помилка без `PUT`. Загальна відповідь 422 доповнюється підказкою, де взяти допустимі значення (коди жанрів — `get_publication(genres_language)`); коли серед переданих полів є `ai_involvement`, підказка називає допустимі значення `manual, assisted, ai_edited, generated, unknown` чи `null`. `add_signature(display_name)` — `POST /api/publication-signatures`, повертає `id`, `display_name`, `revision`. `upload_cover(story_id, file_path)` читає файл сам клієнт: до будь-якого звернення до файлової системи він відхиляє мережеві шляхи й шляхи пристроїв (`\\host\share`, `//host/share`, `\\?\`, `\\.\`), розширення поза `.png`/`.jpg`/`.jpeg` і шлях без літери диска (Windows) чи відносний; після `realpath` знову відхиляє UNC і мережевий диск (`GetDriveTypeW` = `DRIVE_REMOTE`); далі вимагає звичайний файл до 10 MiB і надсилає його multipart-полем `file` на `POST /api/stories/{id}/publication/cover`, де сервер перевіряє зображення. Повертає `cover_id`, `width`, `height`, `mime_type`; картку не змінює — `cover_id` записує `update_publication`. Сервер шляхів не отримує. `export_book(story_id, format, allow_incomplete=false)` перевіряє `format ∈ {fb2, epub, pdf, md, txt}` до запиту, викликає `POST /api/stories/{id}/export`, читає `manifest_url` і повертає `download_url` (повна адреса на базі поточної адреси сервера), `format`, `complete`, `warnings`, `word_count`, `age_rating`. Шляху у каталозі даних відповідь не містить.

Інструменти налаштувань (R21-SETTINGS, ROLE-PROFILES, SECURITY-002) SHALL бути такими: `get_settings(story_id, include_prompts=false, models_for_role?, models_query?)` читає `GET /api/stories/{id}/settings`, налаштування оцінювача (`GET /api/stories/{id}/evaluator`; 400 «Оцінювач не налаштовано» — оцінювача немає), `GET /api/role-profiles` і для кожної налаштованої хмарної ролі `GET /api/provider-keys/{key_env}`; повертає `writing` (`target_words` і поля `StyleProfile`) з `fingerprint`, `roles` — для кожної ролі реєстру (п’яти, з Ревізором) `configured`, `fingerprint`, а для налаштованої ще плоскі поля провайдера й ролі без `key_env`, `key` (`name`, `source ∈ {env, store, null}`; для `local` — `null`) і `custom_prompt`; `preset_fingerprint`; `presets` як у списку пресетів. `include_prompts` додає тексти промптів налаштованих ролей і промпт підготовки (якщо налаштовано планувальника). `models_for_role` (налаштована роль) додає `models` з `POST /api/providers/discover` для провайдера цієї ролі: `id`, `context_tokens`, `max_output_tokens`, `tariff`, `uncensored`, `retirement` (MODEL-RETIREMENT), відсортовані за `id`, не більше 200, з `models_total`; `models_query` фільтрує за підрядком `id` без урахування регістру. Відбиток розділу — SHA-256 канонічного JSON (`sort_keys`, без пробілів) його вмісту: для `writing` — профіль і обсяг, для ролі — налаштування, промпт, промпт підготовки (лише планувальник) і контракт промпту; `preset_fingerprint` — усі ролі реєстру й налаштування оцінювача без `block`. Похідний Ревізор (без власного рядка, `derived` у відповіді сервера) для інструментів «не налаштований»: міст прибирає його з `roles`, `prompts` і `prompt_contracts` ([VALID-AUDITOR](VALID-AUDITOR.md#valid-auditor)). `update_settings(story_id, section, expected_fingerprint, fields)`, `section ∈ {writing, planner, writer, editor, memory, auditor}`, змінює лише передані поля: порожній `fields`, поле поза розділом, `key_env`, ідентифікатори промптів, `classification` → помилка без запиту; клієнт перечитує налаштування, розбіжність відбитка розділу → помилка «Obscura відповіла 409 … (get_settings)» без `PUT`; інакше накладає поля на прочитаний розділ і надсилає `PUT /api/stories/{id}/settings` зі свіжою `story.revision` (ревізія твору змінюється й від сцен та назви, тож порівнюється вміст розділу, як `checkScope` сторінки). Нова роль потребує `provider` і `model`. `key_env` від чату клієнт не надсилає ніколи: зберігає значення ролі, а при зміні `provider` прибирає `key_env` і `base_url` (крім `base_url`, переданого для `local`), тож сервер ставить стандартні ключ і адресу нового провайдера; `base_url` для хмарного провайдера → помилка. Відповідь — новий стан розділу (`settings`, `fingerprint`) і `changed` (`поле: [було, стало]`); загальна 422 доповнюється підказкою про межі значень. `apply_role_preset(story_id, profile_id, version, expected_fingerprint, confirm=false)` перечитує ролі й оцінювача, розбіжність із `preset_fingerprint` → помилка 409 без запитів запису; потім `POST …/role-profiles/preview` і відповідь `roles` (`changed`, `keys`), `evaluator` (чи містить пресет оцінювача), `applied`; з `confirm=true` — `POST …/role-profiles/apply` з ревізією перегляду. Якщо пресет ставить ролі (чи класифікатору редактора) назву ключа поза {назви ключів поточних ролей твору, `OPENROUTER_API_KEY`, `VENICE_API_KEY`}, `confirm` відхиляється без `apply`. Оцінювача, бюджет, промпти, створення, імпорт і експорт пресетів чат не змінює. Інструменти налаштувань моделі не викликають; список моделей — запит до провайдера з ключем ролі, як кнопка «Отримати список моделей».

Інструменти етапів з чату (пакет 3; PIPE-001, MEMORY-002, MEMORY-REUSE, MEMORY-CONFIRM) SHALL бути такими: `get_stage_task(scene_id, stage, offset=0, max_chars=20000)` → `GET /api/scenes/{id}/chat-task/{stage}` і `save_stage_result(scene_id, stage, task_fingerprint, result, model?)` → `POST /api/scenes/{id}/chat-result/{stage}`, `stage ∈ {brief, edit, memory, place_setting, place_compare, literary}` перевіряється до запиту (`literary` — перевірка сцени самим чатом у кожному режимі твору, з власним завданням і відповіддю, див. [LITERARY-EDITOR](LITERARY-EDITOR.md#literary-editor); `place_setting` — див. нижче й [LOCATION-ENTRIES](LOCATION-ENTRIES.md#location-entries); розмітка сутностей пам’яті — окремий етап `memory_entities` зі `story_id` і курсором `after`, див. [MEMORY-ENTITIES](MEMORY-ENTITIES.md#memory-entities); пошук персонажів самим чатом — етап `character_extract` зі `story_id`, а `memory` зі `story_id` без `scene_id` — наступна сцена до межі пам'яті, див. нижче й [CHARACTER-EXTRACT](CHARACTER-EXTRACT.md#character-extract)). Сервер (`application/chat_stages.py`) будує контекст етапу тим самим `build_context`, що й конвеєр, з налаштуваннями ролі етапу (`brief` → планувальник, `edit` → редактор, `memory` і `place_setting` → пам’ять); для ненастроєної ролі — типові налаштування з `context_tokens=131072` і `max_output_tokens=8192` (вікно чату; стандартні 8192 токени ролі не вмістили б редактуру довгої сцени). Завдання повертає `scene_id`, `stage`, `revision`, `task_fingerprint`, `instructions` (`system_text` цілком), `material` (частина `user_text`; `offset ≥ 0`, `1000 ≤ max_chars ≤ 50000`), `offset`, `next_offset`, `total_chars`, `content_sha256` усього `user_text`, `result_format` (`json` для `brief`, `memory` і `place_setting`, для `edit` — `edit_mode` ролі: `prose`, `patches` або `diff`) і `warnings` (попередження контексту). `task_fingerprint` — SHA-256 `ContextBundle.fingerprint` разом із ціллю CAS (голова й ревізія голови цільового матеріалу): відбиток контексту не залежить від цільової голови, і без неї повторна відповідь на те саме завдання створила б другу версію. Помилки `build_context` (немає попереднього етапу, застарілий матеріал, рейтинг не задано чи понад межу видання, переповнення) → 400; `MemoryApprovalRequired` → 409 «Попередня пам’ять потребує вашого підтвердження в Obscura…»: дозвіл MEMORY-REUSE дає лише автор. Результат (`ChatStageResult{task_fingerprint, text, external_origin}`, `external_origin` обов’язковий) сервер приймає лише після того, як заново побудований контекст дає той самий `task_fingerprint` (інакше 409 «Завдання застаріло — візьміть його знову (get_stage_task)» без запису), і передає в `execute_stage` зі шлюзом `ExternalTextGateway`, що віддає текст чату одним фрагментом і завершення `stop` без обліку вартості й без спостереження токенів (`api_request` порожній). Отже розбір, послаблення (зняття обгортки JSON із попередженням), перевірка пам’яті `parse_memory_result` + `validate_memory_journal`, режими редактора, `needs_review` завдання із запропонованими змінами й редактури в режимі вибору правок, знімок залежностей і CAS голови — ті самі, що для відповіді моделі. `execute_stage` отримує необов’язковий `external_origin` і записує його у версію та контекст спроби; панель ядра пам’яті бачить рішення чату (`has_wire`). Відповідь: `completed` або `needs_review` → 200 `{state, version_id, revision, warnings, message?}`; `failed` → 422 `{detail, warnings, memory_violations?, editor_failure?, planner_failure?}`, версії немає; спроба `alternative` (сцену змінено між перевіркою й перемиканням голови) → 409, версія лишається в історії непоточною. Міст повертає 422 чату з усіма порушеннями; обмеження кількості спроб на сервері немає — опис інструмента просить чат після трьох відмов поспіль зупинитися й показати порушення авторові. Підтвердження ядра пам’яті (MEMORY-CONFIRM) лишається дією автора. Активний запуск твору запису не блокує: конфлікт ловить CAS голови, як для ручної правки.

Пошук персонажів і пам'ять до межі самим чатом (специфікація `docs/superpowers/specs/2026-12/2026-12-05-onboarding-claude-design.md`, §3, §3а): `STAGES` має ще `character_extract` з областю твору (`story_id`, без `scene_id` і `after`; завдання й відповідь — `GET|POST /api/stories/{id}/character-extract/chat-task|chat-result`), а `memory` зі `story_id` без `scene_id` бере `GET /api/stories/{id}/memory/chat-task`; відповідь пам'яті зберігається лише зі `scene_id` завдання (`save_stage_result` без нього — помилка інструмента до запиту). `open_character_search(story_id, from_scene_id?, until_scene_id?, group_words?, restart=false, plan_fingerprint?, confirm=false, scope='all')` без `confirm` повертає перегляд плану чату (`POST …/character-extract/preview` з `executor='chat'`: групи, пропуски, межа завдань, `plan_fingerprint`, `scope` і наявна сесія `chat_session`) і нічого не пише; `scope='places'` — прохід лише по місцях ([LOCATION-ENTRIES](LOCATION-ENTRIES.md#location-entries)): міст передає `scope` у перегляд і відкриття сесії, а для `all` не передає нічого нового, тож запити ті самі, що до зміни; з `confirm=true` без відбитка чи з давнім відбитком — помилка інструмента, інакше `POST …/character-extract/chat-session`. 409 `EXTRACT_PROSE_CHANGED` завдання `character_extract` міст перекладає в пораду відкрити пошук заново через `open_character_search(scope=…)` з `scope` наявної сесії й `restart=true`, а не `start_run`. `set_memory_limit(story_id, until_scene_id?, confirm=false)` без `confirm` показує поточну межу й кількість сцен до нової; з `confirm=true` пише її (`PUT …/chat-memory` з ревізією з прочитаного) і повертає змінений склад сцен. `start_run(action='character_extract', scope?)` лишається пошуком моделлю Obscura (`scope='places'` — прохід по місцях, тіло запуску має `extract_scope='places'`; `scope` для іншої дії — помилка «scope задається лише для character_extract» до запиту). Обидва шляхи завершуються тим самим `get_run` (блок `character_extract` має `scope` запуску й `proposal_scope` пропозиції) і `accept_character_proposal` (`entries` і `conflicts` — ID відомостей `pe<N>` і розбіжностей `pc<N>` пропозиції проходу; без них нічого з них не приймається).

Обстановка місць з чату ([LOCATION-ENTRIES](LOCATION-ENTRIES.md#location-entries), етап `place_setting`; дизайн `docs/superpowers/specs/2026-12/2026-12-18-location-entries-design.md`, §4.1): `get_stage_task(scene_id, stage='place_setting')` і `save_stage_result` ідуть тим самим контрактом сценного етапу, що `memory` (`GET /api/scenes/{id}/chat-task/place_setting`, `POST …/chat-result/place_setting`), у режимах `chat` і `author`; у творі `obscura` міст отримує 409 «Твір у режимі «пише Obscura»…» і на завдання, і на запис, як для `memory` (перевірка режиму — до зняття слідів нижче). Завдання — запит моделі Obscura для тієї самої сцени (`build_context(…, 'place_setting', …)` з роллю «Пам’ять» і межею виходу 4000); його `task_fingerprint` — від відбитка контексту, який несе ключ етапу (голова прози й місця сцени), бо цілі CAS етап не має. Сцена, для якої етап не потрібен (`setting_skip`: `no_places`, `no_prose`, `flashback`, `bible`, `unchanged`), завдання не має: відповідь `{scene_id, stage, skipped, message}` без `task_fingerprint`, а сцена з ключем, що тепер пропускає етап із `no_places`, `flashback` чи `bible`, спершу знімає свої сліди (`clear_scene_setting`; запис усередині `GET`, ідемпотентний); `save_stage_result` для такої сцени — 409 «Завдання застаріло…». Відповідь застосовується правилом LOCATION-ENTRIES і версії не пише: 200 `{state: 'completed', revision (сцени), added, repeats, conflicts, dropped, over_cap, stale, dependent_scene_ids, warnings}`; ревізію твору чат бере з `get_story`. Ключ, що змінився між завданням і записом (`stale`), — 409 «Завдання застаріло…» без змін; відповідь поза схемою чи з новими битими літерами — 422 з `violations: [текст помилки]`. `get_scene_context` має `place_setting_skip` — причину або `null`. `next_steps` читає `waiting_scene_ids` з `GET /api/stories/{id}/locations` і `place_setting_key` сцени з `get_story` та після кроку пам’яті додає нумеровані рядки. У творі не `obscura`: для сцени, чий `place_setting_skip` — `null`, — «Після пам’яті сцени запишіть сталу обстановку її місць у картки локацій: get_stage_task(stage='place_setting', scene_id=…) і save_stage_result»; для сцени з ключем, що тепер пропускає етап із `no_places`, `flashback` чи `bible`, — «Сцена тепер без місць» / «Сцена тепер флешбек» / «Твір тепер біблія серії», «а обстановка, записана з неї раніше, лишилася в картках локацій: get_stage_task(stage='place_setting', scene_id=…) зніме її»; коли чекають інші сцени — «Сцени, що чекають на обстановку місць (N): для кожної get_stage_task(stage='place_setting', scene_id) і save_stage_result; scene_id: …» (перші 10 ID, далі «і ще N»). У творі `obscura` завдань чату немає: для такої сцени з ключем — рядок, що її сліди зніме пам’ять сцени, побудована знову (`start_run(action='memory', scene_id=…)`, перегляд і згода автора), а коли є сцени, що чекають, — «Сцени, що чекають на обстановку місць (N): start_run(action='place_setting') — спершу перегляд без confirm, запуск із plan_fingerprint лише після згоди автора (коштує грошей).». `start_run(action='place_setting')` (окремий запуск, [LOCATION-ENTRIES](LOCATION-ENTRIES.md#location-entries)) — усі сцени, що чекають, або одна зі `scene_id`, у будь-якому режимі твору: без `confirm` повертає перегляд з `POST /api/stories/{id}/place-setting/preview` і бюджету (`ready`, `reason`, `roles`, `warnings`, `scene_ids`, `scenes_count`, `calls`, `cost`, `plan_fingerprint`, `budget`); з `confirm=true` без `plan_fingerprint` — «Для запуску place_setting передайте plan_fingerprint із показаного авторові перегляду (start_run без confirm)», неготовий — «Запуск не готовий: …», інший відбиток (також 409 сервера «План обстановки змінився…») — порада показати новий перегляд, і в усіх трьох випадках запуску немає; інакше `POST /api/runs` з `{mode: 'place_setting', scene_id, setting_plan_fingerprint}`. `done` пам’яті до межі (`memory` зі `story_id`) від етапу не залежить і несе `place_setting_scene_ids` — сцени до межі, для яких етап піде, у порядку книги. Набір інструментів не змінюється.

Звірка обстановки з чату ([LOCATION-ENTRIES-S16](LOCATION-ENTRIES.md#location-entries), етап `place_compare`): той самий контракт, що в `place_setting`, у режимах `chat` і `author`. Завдання — одна група до 8 нових відомостей; сцена без пар чи зі ще не записаною обстановкою дає `{scene_id, stage, skipped, message}`. Відповідь: `{state, revision, contradictions, compared, dependent_scene_ids, left, warnings}`; чат бере завдання сцени знову, доки `left` не стане 0. Змінені тим часом тексти — 409 «Завдання застаріло…», відповідь поза схемою — 422 з `violations`. `start_run(action='place_compare')` — у будь-якому режимі, перегляд без `confirm`, запуск лише з `plan_fingerprint` (без нього сервер відповідає мосту 409). `next_steps` останнім рядком називає сцени, що чекають на звірку: у режимах чату — завдання етапу, у творі `obscura` — окремий запуск.

Інструменти запусків (пакет 6, PR 2; WRITING-MODE, BUDGET, PIPE-001, R16-META) SHALL бути такими: `start_run(story_id, action, scene_id?, confirm=false, budget_limit_usd?, plan_fingerprint?, selection_key?, draft_variant?)`, `action ∈ {brief, draft, edit, memory, publication_suggest, audit, rebuild_memory, character_extract, memory_entities, memory_facts, fact_check, place_setting, place_compare, literary}` перевіряється до запиту (`literary` — з необов’язковим `scene_id`, у будь-якому режимі, перегляд і запуск із `plan_fingerprint`, див. [LITERARY-EDITOR](LITERARY-EDITOR.md#literary-editor); `character_extract` — див. вище й [CHARACTER-EXTRACT](CHARACTER-EXTRACT.md#character-extract), з необов'язковим `scope`; `place_setting` — з необов’язковим `scene_id`, у будь-якому режимі, перегляд і запуск із `plan_fingerprint` — див. «Обстановка місць з чату» вище; `memory_facts` і `fact_check` — з необов’язковим `scene_id`, у будь-якому режимі, див. MCP-BRIDGE-S58; `memory_entities` — без `scene_id`, у будь-якому режимі, перегляд і запуск із `plan_fingerprint` описує [MEMORY-ENTITIES](MEMORY-ENTITIES.md#memory-entities); `publication_suggest` — без `scene_id`, етап — із ним, `audit` — зі `scene_id` для однієї сцени або без нього для всієї книги, `rebuild_memory` — з необов'язковим `scene_id`; перегляд і запуск `rebuild_memory` з обов'язковим `plan_fingerprint` описує [MANUSCRIPT-IMPORT](MANUSCRIPT-IMPORT.md#manuscript-import)). Для етапу й пропозиції міст читає твір і в режимі `chat` повертає помилку «Твір у режимі «пише чат»…», а в режимі `author` — «Твір у режимі «Пишу сам»…» (WRITING-MODE-S07) без подальших запитів; для `audit` режим не читається, бо Ревізор не пише тексту твору ([VALID-RUN](VALID-RUN.md#valid-run)). Інакше читає готовність (`GET /api/stories/{id}/readiness?scene_id&operation=<action>`, для `publication_suggest` — `GET …/publication/suggestions/readiness`) і бюджет (`GET …/budget`) та повертає перегляд: `ready`, `reason`, `roles`, `calls`, `carry_blocked_scene` (назва сцени, на якій зупинився перенос пам’яті, або `null`), `auto_retries` (скільки з `calls` — автоматичні повтори, [RUN-AUTO-RETRY](RUN-AUTO-RETRY.md#run-auto-retry); відсутнє значення — 0), `warnings`, `cost {per_call_usd, total_usd, typical_usd, reason}` (сервера як є, `null` у перегляді, відхиленому до підрахунку викликів) і `budget {limit_usd, spent_usd, available_usd, default_run_limit_usd}`. Для `audit` готовність береться з `POST /api/stories/{id}/audit/preview {scope, scene_id}`, а перегляд має ще `links`, `invalid_scenes`, `plan_fingerprint` і `cost {per_call_usd, total_usd, reason}` ([VALID-RUN](VALID-RUN.md#valid-run)). Для `publication_suggest` перегляд має ще `selection` (R16-SUGGEST-S07); при неповному відборі `confirm=true` передає в запуск `expected_selection` = `selection_key` з показаного перегляду, а без нього — ключ готовності, перечитаної цим викликом (слабша гарантія, ніж для `audit`: відбір не змінює ціни виклику, а попередження автор бачив у перегляді). Без `confirm` запуску немає; опис інструмента просить показати перегляд авторові й дочекатися згоди. З `confirm=true` неготовий запуск → помилка з причиною, пам’ять із `can_confirm` → порада підтвердити в Obscura, редактор із `can_confirm` → порада запустити його в Obscura з назвою сцени зупинки ([EDITOR-CARRY](EDITOR-CARRY.md#editor-carry)); для `audit` з `confirm=true` без `plan_fingerprint` → помилка «Для запуску audit передайте plan_fingerprint із показаного авторові перегляду (start_run без confirm)» без запиту запуску: міст не підставляє щойно перечитаний відбиток, бо згода автора стосується показаного плану й суми; готовий → `POST /api/runs` з `request_id='mcp-'+uuid4` (для `audit` — `{mode: 'audit', audit_scope, scene_id, audit_plan_fingerprint}`) і повертає `run_id`, `state`, `preview`. Застарілий відбиток дає 409 «План перевірки змінився. Перегляньте його ще раз» як помилку інструмента. `draft_variant` (`'prose' | 'outline'`) дозволено лише з `action='draft'` (інакше помилка «Варіант конспекту — лише для етапу чернетки» до будь-якого запиту); `'outline'` міст передає в готовність (`draft_variant=outline`) і в тіло запуску ([SCENE-OUTLINE](SCENE-OUTLINE.md#scene-outline) S09), а режим твору перевіряється так само, як для звичайної чернетки. Виклик не чекає завершення. `get_run(run_id, cancel=false)` читає `GET /api/runs/{id}` і повертає `state`, `error`, `warning`, `action`, `scene_id`, `origin`, `auto_retry_pending` (`{scene_id, stage}` сервера як є, поки запуск чекає на автоматичний повтор, інакше `null`; опис інструмента каже, що остання спроба `failed` у цей час не є зупинкою, [RUN-AUTO-RETRY](RUN-AUTO-RETRY.md#run-auto-retry)) і спроби (`stage`, `state`, `error`, `result_version_id`), для `publication_suggest` — ще `suggestions {proposals, history}` з `GET …/publication/suggestions`, для `audit` — `audit_scope` і `checkpoint` (зупинена перевірка: `state=needs_review`, `checkpoint.scene_id` — сцена зупинки; рішення ухвалює й перевірку продовжує автор в Obscura); `cancel=true` спершу надсилає `POST /api/runs/{id}/cancel`.

Сервер (`web/bridge_marker.py`) для запитів із `X-Obscura-Client: mcp` SHALL: у `POST /api/runs` дозволяти лише `mode ∈ {stage, publication_suggest, audit, rebuild_memory, character_extract, memory_entities, memory_facts, fact_check, place_setting, literary}` (`BRIDGE_RUN_MODES`, інакше 403 «Цю дію із запуском виконує лише автор в Obscura»), а `stage`, `publication_suggest` і `rebuild_memory` — лише у творі `obscura`; `rebuild_memory` — ще й лише з `memory_plan_fingerprint` (інакше 409 «Побудову пам’яті з чату запускають із відбитком плану, який бачив автор: спершу покажіть перегляд») (інакше 409 «Твір у режимі «пише чат»: напишіть текст самі (get_stage_task, save_draft)»); `audit` проходить у будь-якому режимі (`guard_bridge_run`); `literary` — теж, а без `literary_plan_fingerprint` сам запит недійсний (422); `place_setting` — теж у будь-якому режимі, але лише з `setting_plan_fingerprint` (інакше 409 «Запис обстановки сцен з чату запускають із відбитком плану, який бачив автор: спершу покажіть перегляд»); ставити такий запуск з `Run.origin='mcp'` (`RunCoordinator.enqueue(..., origin)`; старі запуски читаються з `origin=None`); `POST /api/runs/{id}/cancel` запуску з іншим `origin` → 403 без зміни стану. Проміжний обробник `local_requests` до розбору тіла відхиляє 403 тим самим текстом POST-запити моста до `/api/stories/{id}/prepare|evaluate|impact…|review…`, `/api/scenes/{id}/rebuild-memory`, `…/copyedits/{attempt}/classify`, `/api/runs/cancel-request` і `/api/runs/{id}/pause|resume|continue-after-acceptance`. Запуск від моста — звичайний запуск: готовність, бюджет і ліміт хмарного провайдера перевіряє `enqueue`, як для кнопок.

Інструменти карток персонажів (R-52; CHARACTER-NAMES, VALID-CARDS; специфікація зміни `docs/superpowers/specs/2026-11/2026-11-25-r52-mcp-character-cards-design.md`) SHALL бути такими: `get_characters(story_id)` читає `GET /api/stories/{id}/characters` і повертає `story_id`, `revision`, `cards` (усі поля карток і відомостей), `scenes` і `warnings` без сирого `source`. `update_characters(story_id, expected_revision, changes, confirm=false, mark_unchecked?)` читає картки тим самим маршрутом (ревізія не збігається → помилка 409 з порадою `get_characters`) і застосовує до них по порядку 1–100 операцій (`mcp/character_changes.py::apply_changes`): `add_character {name, entries?: [{text, availability?, available_from_scene_id?}]}`, `rename {character_id, name, keep_old_name=true}`, `set_entry {character_id, entry_id?, text?, availability?, available_from_scene_id?}` (без `entry_id` — нова відомість; `availability` інше, ніж `from_scene`, очищає сцену, а `from_scene` її вимагає; стани — `timeless`, `book_start` (типовий) і `from_scene`, колишній `unclassified` приймається як `book_start`, інший відмовляє з переліком чинних) і `remove_entry {character_id, entry_id}`. Невідома операція чи поле, бракуюче поле, порожні ім'я чи текст, невідомий ID картки чи відомості → помилка інструмента з номером зміни без запиту на запис. Відомість, створена чи змінена операцією, отримує `origin: author`, джерела лишаються; решта карток і відомостей не змінюється. `rename` з `keep_old_name`, якщо старого імені немає серед інших імен картки, дописує його до першого рядка-маркера `OTHER_NAMES` відомості, не прив'язаної до сцени (префікс і розмітка лишаються, рядок збирається з імен `other_names_line`, тож заповнювач зникає) або додає відомість `timeless` «Інше ім'я: …» («Other name: …» у творі `en`); відомість `from_scene` не змінюється. Новий список міст надсилає в `POST /api/stories/{id}/characters/check {expected_revision, cards}` (`characters/service.py::check_character_material`): ті самі ревізія й `_normalize`, що й `PUT`, без запису; відповідь — `revision`, нормалізовані `cards`, `changed_character_ids`, `dependent_scene_ids`, `warnings` (`name_warnings`) і `unresolved_scenes`: місця, де ім'я картки розпізнається за поточними картками, але не за новими (рядки «Учасники:» і «Оповідач:» плану активної сцени за `scene.beats` з `scene_id` і назвою, рядки «Знайомий з:» карток з `character_id`; до п'яти нових проблем на місце; проблеми, що вже є, не рахуються). Без `confirm` інструмент повертає перегляд: `changes` (по картках ім'я було → стало, відомості додано, змінено з текстом було → стало, вилучено), `changed_character_ids`, `dependent_scenes` (`id`, `title`), `unresolved_scenes`, `warnings`, `saved: false` і пораду показати авторові. З `confirm=true` міст повторює читання, операції й перевірку і MUST NOT записувати, якщо `unresolved_scenes` не порожній («Після зміни імена не розпізнаються…») або якщо `dependent_scene_ids` не порожній, а `mark_unchecked` не передано; далі `PUT /api/stories/{id}/characters` з тим самим `expected_revision`, а за `mark_unchecked=true` і непорожніх `dependent_scene_ids` відповіді запису — `POST /api/stories/{id}/links/invalidate {scene_ids, reason: {kind: character, ids: changed_character_ids}}` після запису, бо інвалідація бере поточні відбитки зв'язків ([VALID-CARDS](VALID-CARDS.md#valid-cards)). Результат — `saved: true`, `revision`, `cards`, `changed_character_ids` і `marked` (кількість позначених сцен або `false`); відмова інвалідації лишає картки збереженими й повертає текст сервера з порадою автору. Інструменти працюють в обох режимах твору; рейтинг і межа видання вмісту карток не перевіряють, як і сторінка «Персонажі». Відомі обмеження: картку цілком чат не вилучає; невдалу позначку сцен чат повторити не може (автор зберігає правку карток на сторінці й відповідає «Так»); перегляд не попереджає, що зміна рядка «Вік:» може заблокувати генерацію сцен із `sexual >= 1` (RATING-002); що саме змінив чат, з картки не видно (`origin: author`, версія карток без `external_origin`); згоду автора сервер не перевіряє, як і для решти інструментів запису моста.

Відомі обмеження запусків з чату: перегляд кожного запуску дає моделі, кількість викликів, бюджет і верхню межу `cost` (BUDGET-001); продовжити чи поставити на паузу зупинену перевірку чат не може (продовження лишається за автором); повтор `start_run(confirm=true)` створює новий запуск (ідемпотентність — лише всередині одного виклику); результат етапу чат читає `get_scene_text`, а зміни, що чекають рішення автора (`needs_review`), приймає автор в Obscura; перелік заборонених шляхів треба доповнювати разом із новими маршрутами запуску.

`GET /api/scenes/{id}/writing-context` (`application/writing_context.py`) SHALL повертати план сцени, бриф (якщо є), картки учасників і попередження про них, проєкцію пам’яті попередніх сцен, локації сцени з описами `locations` лише для сцени з локаціями ([MEMORY-LOCATIONS](MEMORY-LOCATIONS.md#memory-locations)), `place_setting_skip` (чому етап `place_setting` для сцени не потрібен: `no_places`, `no_prose`, `flashback`, `bible`, `unchanged`, або `null`; LOCATION-ENTRIES), `day_change` (текст «ЗМІНИВСЯ ДЕНЬ…» з `generation.context.writer_day_change`, як у контексті draft, зокрема на межі книг серії, або `null`; CONTEXT-002), `instructions` — системний текст етапу `draft` (`generation.context.stage_system_text`, та сама функція, що в `make_context`) за налаштуваннями письменника або типовими для чату, і `instructions_error` — текст відмови, якщо конвеєр відхилив би промпт письменника (тоді `instructions=null`, а матеріали читаються далі); обидва поля входять у `context_fingerprint`, віковий рейтинг, ефективну мову прози, цільову довжину, `revision` і `context_fingerprint`. Картки беруться з `characters.context.character_material`, а проєкція пам’яті — з `generation.context.memory_projection`, тих самих функцій, якими будується контекст етапу `draft`. Промптів Obscura відповідь не містить. `context_fingerprint` (`application.writing_context.context_fingerprint`) — SHA-256 канонічного JSON зі знімка залежностей ручної чернетки з селекторами дня (`_manual_snapshot(repo, scene, 'draft', day_selectors=True)` — той самий знімок отримує збережена чернетка з `external_origin`; ручні збереження автора селекторів дня не мають) і всіх полів відповіді, крім `revision` (зокрема мови твору `story_language`). Тому відбиток змінюється й від змін рівня твору, які не змінюють ревізії сцени: картки, рейтинг, мова твору, пам’ять попередніх сцен. Запис обчислює відбиток тією самою функцією; якщо контекст прочитати вже не можна (наприклад, застаріла пам’ять попередньої сцени), запис відхиляється так само, як читання. `GET /api/stories` повертає неархівовані твори.

`GET /api/scenes/{id}/text/{material}?offset=0&max_chars=20000` (`application.writing_context.scene_text`, [#108](https://github.com/ysilvestrov/obscura-text-writer/issues/108)) SHALL повертати один матеріал сцени з одного `context_view`: `scene_id`, `story_id`, `material`, `revision`, `version_id` (голова матеріалу або `null`), `kind`, `content_format`, `stale`, `external_origin`, `text`, `offset`, `total_chars`, `next_offset` (`null` на останній частині) і `content_sha256` — SHA-256 усього тексту матеріалу в момент читання. Для `plan` без голови текст — `Scene.beats`; `brief` — збережений JSON завдання; `draft` і `prose` — текст версії; `memory` — канонічний JSON масиву тверджень таблиці пам’яті (`memory-view`: `claim_id`, `category`, `text`, `source_scene`, `source_title`, `quote`, `supporting_quotes`, `forward`, `closed`, `slot_name`, `slot_owner`; останні два — код постійного поля героя й ім'я власника, чинне в сцені, або `null`, [MEMORY-SELECT-S10](MEMORY-SELECT.md#memory-select-s10)), тож хеш змінюється й від вибору передачі без нової версії; наявна пам’ять без тверджень — `[]`. Відсутній матеріал повертає `version_id=null` і порожній текст, а не 404. Текст ріжеться за символами: `max_chars` 1000–50000 (поза межами → 422), `offset` від 0 до `total_chars` (інакше → 400). Межа рейтингу видання (BUILD-EDITION-001) застосовується до всіх матеріалів, як до контексту письма. Відповідь не містить шляхів файлів, знімків залежностей і промптів.

`POST /api/scenes/{id}/draft` (DATA-007) SHALL приймати необов’язкові `external_origin {client, model?}` і `expected_context_fingerprint` (64 hex). Поле `client` має 1–64 символи `[A-Za-z0-9 ._-]`, а `model` — до 128 символів. Ні те, ні інше не можна передавати разом із `comment_set`. `external_origin` без відбитка → 400. Запис з `external_origin` MUST також містити `expected_draft_version_id` — ідентифікатор голови чернетки, яку клієнт прочитав через `get_scene_text` (`null`, якщо чернетки не було); без поля → 400, а поле без `external_origin` → 422. Порядок перевірок: межа видання, ревізія, `expected_draft_version_id == heads.draft` (розбіжність → `RevisionConflict` «Чернетку змінено після того, як її прочитали — прочитайте її знову (get_scene_text)» → 409), відбиток; усі — до збереження версії. Свіжа ревізія не доводить, що клієнт переписав поточну чернетку, а не свою стару копію ([#108](https://github.com/ysilvestrov/obscura-text-writer/issues/108)); ідентифікатор голови чернетки клієнт отримує лише з `get_scene_text`, бо `writing-context` і `get_story` голів не віддають. Якщо відбиток передано, сервер спершу перевіряє ревізію, потім обчислює поточний відбиток. При розбіжності запис відхиляється `RevisionConflict` «Контекст сцени змінився — прочитайте його знову» → 409, і чернетка не змінюється. Чернетка з `external_origin` завжди створює нову версію (без скорочення «без змін») і стає поточною; попередня лишається в історії. `VersionRef.external_origin` — заява клієнта, а не підтверджений факт: Obscura не знає моделі й промпту клієнта. `storygen-mcp` бере `client` з `--client-name`, інакше з `clientInfo.name` під час initialize; недопустимі символи вилучаються, порожній результат стає «MCP client». `model` передає клієнт.

Під час механічного переносу пам'яті ([VALID-MEMORY](VALID-MEMORY.md#valid-memory)) чат MUST чекати: `POST /api/scenes/{id}/draft` з `external_origin` (одразу після перевірки сцени моста, до решти перевірок) і `POST /api/scenes/{id}/chat-result/{stage}` (до побудови контексту) відповідають 409 з текстом «Пам’ять переноситься: ця дія стане доступна, коли перенос пам’яті дійде до сцени», а за зупинкою — «Перенос пам’яті зупинився на сцені «…»: ця дія чекає, доки ви створите нову пам’ять тієї сцени або перебудуєте пам’ять від неї», якщо пам'ять сцени чи пам'ять, яку вона продовжує, ще чекає переносу. Для етапу `edit` діє [EDITOR-CARRY](EDITOR-CARRY.md#editor-carry): у режимах `diff` і `patches` завдання й результат доступні, а в режимі `prose` 409 дає вже `GET /api/scenes/{id}/chat-task/edit`. Ручні збереження автора не відмовляють. `POST /api/runs` з `mode=memory_carry` відхиляється 422 для будь-кого ще до перевірки моста, а `start_run` такого режиму не має (`RUN_ACTIONS`).

`update_story` SHALL виконувати зміни послідовними запитами в порядку назва (`PATCH /api/stories/{id}`), мова (`PUT …/language`), рейтинг (`PUT …/content-rating`); ревізію наступного кроку бере з відповіді попереднього. Хоча б одне поле обов’язкове. Відмова сервера зупиняє решту й повертає помилку інструмента з `applied`, `rejected`, `not_attempted` і текстом сервера; збій зв’язку чи таймаут — з `applied`, `unknown` (крок без відповіді), `not_attempted` і порадою перечитати `get_story`. Атомарного маршруту для трьох властивостей немає свідомо: кожна має власні правила (STORY-LANGUAGE, RATING-001, BUILD-EDITION-001).

`POST /api/stories` SHALL приймати необов’язкове `content_rating`: сервер перевіряє межу видання (BUILD-EDITION-001) до вставки, тож у Store-збірці твір із рейтингом понад межу не створюється (400), а заданий рейтинг стає чинним і початковим (`initial_content_rating`). Без поля поведінка не змінюється; інтерфейс поле не передає.

`PATCH /api/scenes/{id}` SHALL приймати необов’язкове `expected_plan_version_id` (до 64 символів) — голову `plan`, яку клієнт прочитав через `get_scene_text` (`null`, якщо версії плану не було). Поле без `beats` → 400. З полем `update_scene_plan` перевіряє ревізію й `expected_plan_version_id == heads.plan` до скорочення «без змін» і до збереження версії, і повторно в транзакції запису; розбіжність → `RevisionConflict` «План сцени змінено після того, як його прочитали — прочитайте його знову (get_scene_text)» → 409 без нової версії. Без поля поведінка інтерфейсу не змінюється. Маршрут перевіряє весь патч до першої зміни: зміни властивостей застосовуються до копії сцени (`Scene.model_validate`), і помилка поля (порожня назва, `target_words < 1`) → 400 без запису плану. Якщо після запису плану крок властивостей відхиляється гонитвою ревізії, відповідь 409 містить `plan_applied: true` і нову `revision`, а `update_scene` каже чату, що план записано, і радить перечитати сцену. `update_scene` відмовляє без запиту, якщо план передано без `plan_version_id` або `plan_version_id` без плану. План і властивості з чату не позначаються `external_origin` і мову твору не фіксують: це авторський матеріал, тож у історії версій план із чату не відрізняється від плану, записаного в Obscura.

Інтерфейс SHALL показувати походження: опція версії в історії має суфікс « · Зовнішній клієнт: <client>» (з моделлю — « · <model>»), а закріплена область над редактором (`#workspace-origin`) — ту саму позначку для версії в буфері (`static/external-origin.js::externalOriginLabel`, лише `textContent`; після збереження автором позначка береться з нової версії). Інструкцію підключення Claude Code, Claude Desktop і Codex опубліковано на сторінці сайту `mcp` (DOCS-SITE).

Відкрита робоча сторінка SHALL помічати зміни сцен, зроблені ззовні (чат-клієнт, інше вікно), коли автор повертається до неї ([#105](https://github.com/ysilvestrov/obscura-text-writer/issues/105)). На `visibilitychange` (сторінка стала видимою) і `focus` вікна, не частіше ніж раз на 2 с, `static/scene-sync-workspace.js` запитує `GET /api/stories/{id}/scene-revisions` → `{"scenes": {id: revision}, "writing_mode": …, "story_revision": n}`; перевірка запускається також на `pageshow` з `persisted` (сторінку відновлено з кешу браузера після «Назад»). Відповідь містить неархівовані сцени й будується одним SQL-запитом без `context_view` (`Repository.scene_revisions`); невідомий твір або твір у кошику → 404. Повний `refresh()` (`GET /api/stories/{id}`, PERF-001) іде лише тоді, коли набір сцен чи ревізії відрізняються від завантаженого view, змінився режим письма або ревізія твору (`scene-sync.js::storyChanged`; відсутнє поле — без змін), наприклад після змін на сторінці «Локації» ([MEMORY-LOCATIONS-S12](MEMORY-LOCATIONS.md#memory-locations-s12)); `refresh` не перезаписує брудного буфера. Перевірка, викликана під час збереження, власного `refresh` чи попередньої перевірки, не губиться: вона виконується після завершення поточної операції (`scene-sync.js::createSceneSync`). Помилка мережі під час перевірки тиха; наступне повернення пробує знову. Буфер підміняє лише наявний обробник `story-refreshed` у `versions.js` і лише чистий буфер: без незбережених правок, без збереження, без відкритого переписування по пам’яті (`body.ghost-open`) і не з історії (UI-002). Після зміни ззовні чистий буфер перезавантажується в будь-якому матеріалі (план, бриф, чернетка, правка, проза, пам’ять), навіть якщо змінився інший матеріал сцени, щоб буфер не лишався зі старою ревізією; пропозиція blueprint чистою не вважається, а кнопка для неї та для версії з історії відкриває план. Інакше сторінка показує «Сцену змінено ззовні» («The scene was changed elsewhere») з кнопкою «Відкрити новішу версію», яка викликає команду `show` з наявним підтвердженням незбережених змін. Якщо поточну сцену перенесено в кошик в іншому вікні, чистий буфер очищується тим самим `clearSceneBuffer`, що й після кошика в цьому вікні, і сторінка вибирає іншу сцену. Брудний буфер лишає текст на екрані з повідомленням «Сцену перенесено в кошик в іншому вікні — скопіюйте текст», а `saveBuffer` відмовляє з тією самою причиною. Статуси вкладок і метадані матеріалу читають голови з `liveScene(state.scene, state.view.scenes)`: з view, якщо його ревізія не старша за ревізію буфера, інакше з буфера. `state.scene` лишається знімком буфера для перевірки ревізії. Якщо view уже актуальний (його оновила власна дія автора), а буфер відстає, перевірка позначає це один раз без повного запиту. Буфер, що став чистим, поки відставав (автор скасував правки), перезавантажується. `show()` бере ту зі сцен view і буфера, у якої вища `revision` (`newerScene`), тож вкладка «Завдання», що завантажила свіжу сцену, не лишає «Чернетку» зі старим станом.

Сумісність: старі версії без поля читаються з `external_origin=None`; фіксація мови твору (STORY-LANGUAGE) зважає на `source_run_id` або `external_origin`. Усунене відхилення [#108](https://github.com/ysilvestrov/obscura-text-writer/issues/108): раніше клієнт не міг прочитати поточну чернетку й, зберігаючи зі своєї копії зі свіжою ревізією, губив правки автора. Відомі обмеження: чат не бачить незбережених правок відкритого редактора; між частинами довгого тексту матеріал може змінитися, і склеювання частин сервер не бачить — клієнт порівнює `content_sha256`; історію версій через MCP не прочитати; що частина в 20000 символів вміщується в ліміт відповіді інструмента чат-клієнтів — гіпотеза, перевірювана прийманням (MCP-BRIDGE-S07). Збереження версії й перемикання голови — окремі транзакції: якщо сцену змінять між перевірками й `set_head`, запис відхиляється 409, а збережена версія лишається в історії непоточною. Чернетку з чату Obscura автоматично не оцінює й у бюджеті не рахує; відверті сцени чат-клієнт може відмовитися писати, і Obscura цього не обходить; повідомлення про не-loopback адресу на консолі Windows без UTF-8 виводиться екранованим. `update_story` може застосувати частину змін і зупинитися на помилці; `update_scene` з планом і властивостями при гонитві між кроками може лишити новий план без нових властивостей (`plan_applied`), а гонитва між попередньою перевіркою плану й транзакцією лишає версію плану в історії непоточною. Чат може створювати твори без обмеження кількості, а видаляє їх лише автор. Належність `character_ids` до карток твору сервер не перевіряє (як і для інтерфейсу). Посилання `open_ghost_mode` і `next_steps` ведуть на адресу, за якою міст знайшов Obscura в момент виклику; усунене відхилення: раніше вони вели на `--url` і на іншому порту не відкривалися. Посилання, видане до перезапуску Obscura на іншому порту, не відкриється; між видачею посилання й кліком стан може змінитися, тоді спрацьовує перевірка сторінки. Відкрита сторінка помічає зміни ззовні лише під час повернення до неї: поки її вікно активне, зміни не видно до наступного фокуса чи власної дії автора. Зміни рівня твору без зміни ревізій сцен (картки, рейтинг, мова, локації) він помічає за ревізією твору; усунене відхилення: раніше не помічав, тож таблиця пам’яті після змін на іншій сторінці давала конфлікт. Усунуте відхилення [#105](https://github.com/ysilvestrov/obscura-text-writer/issues/105): раніше редактор не бачив такої чернетки до перезавантаження, а вкладка «Завдання» лишала «Чернетку» зі старим станом сцени. Імпорт плану, де сцени позначено рядком «Сцена N:» без `##`, робить заголовок плану зайвою сценою й не прив’язує учасників до карток того самого імпорту ([#103](https://github.com/ysilvestrov/obscura-text-writer/issues/103)); це дефект спільного імпорту, а не моста. Перевірка відбитка й запис версії — окремі кроки, не одна транзакція: зміна рівня твору (мова, рейтинг, картки), що надійде між ними, не відхилить запис; для локального застосунку з одним автором це вікно в мілісекунди, а знімок залежностей версії фіксує стан у момент запису, тож змінені картки покажуть чернетку застарілою. Ревізії підписів `update_publication` бере в тому самому виклику: перейменування підпису між `get_publication` і записом не відхиляє запис, ім'я чат бачить у відповіді. `download_url` веде на ту саму поточну адресу, що й посилання `next_steps`. Обкладинку з мережевого диска чи спільної теки чат не завантажить: файл треба скопіювати на локальний диск. Вікна контексту чату Obscura не знає: межі завдань етапів — межі ролі або типові (131072/8192), тож завдання може не вміститися в менше вікно чату, а відбір пам’яті відкинути записи, які чат вмістив би. Відповідь чату перевіряється лише за формою й доказами, як відповідь моделі; невдалі спроби чату лишаються в базі як невдалі спроби й в інтерфейсі не видні. Зміна промпту чи налаштувань письменника змінює `context_fingerprint`, тож чернетку, прочитану до зміни, сервер відхилить 409. Відкрита сторінка публікації помічає зміни з чату лише під час повернення до неї, як і робоча сторінка. Налаштування ролей не мають історії (як і з інтерфейсу): попередні значення після зміни з чату видно лише в `changed` відповіді. Автор, що тримає ключ під власною назвою змінної, після перемикання провайдера з чату отримає стандартну назву. Захист `key_env` діє для шляху через `storygen-mcp`; прямий HTTP до Obscura поза мостом він не обмежує, як і решту API. Відкрита сторінка налаштувань, що перезавантажила лише одну роль після власного збереження, бере новий знімок вмісту цілком, тож зміна з чату в іншому розділі в цю мить буде помічена лише збереженням того розділу.

<a id="mcp-bridge-s01"></a>
#### Scenario: MCP-BRIDGE-S01 — Сервер не запущено
- GIVEN за адресою `--url` Obscura не відповідає
- WHEN чат-клієнт викликає інструмент
- THEN інструмент повертає помилку «Obscura не запущено за адресою <url>»
- AND клієнт не створює й не відкриває каталогу даних.

<a id="mcp-bridge-s02"></a>
#### Scenario: MCP-BRIDGE-S02 — Імпорт через MCP
- GIVEN твір і план та персонажі в Markdown
- WHEN клієнт викликає `import_plan_and_characters`
- THEN результат той самий, що від форми імпорту
- AND повтору немає, а порожній виклик без плану й персонажів відхиляється.

<a id="mcp-bridge-s03"></a>
#### Scenario: MCP-BRIDGE-S03 — Запис чернетки зі застарілою ревізією
- GIVEN сцену змінено після читання контексту
- WHEN клієнт зберігає чернетку з попередньою ревізією
- THEN 409 повертається клієнту як помилка інструмента з текстом сервера
- AND поточна чернетка не змінюється.

<a id="mcp-bridge-s04"></a>
#### Scenario: MCP-BRIDGE-S04 — Чернетка з чату
- GIVEN сцена з поточною чернеткою і свіжий контекст письма
- WHEN клієнт зберігає чернетку
- THEN створюється нова поточна версія з `external_origin` (назва клієнта й заявлена модель), навіть якщо текст той самий
- AND попередня чернетка лишається в історії, а мова твору фіксується.

<a id="mcp-bridge-s05"></a>
#### Scenario: MCP-BRIDGE-S05 — Не-loopback адреса
- GIVEN `--url` з хостом поза loopback або не `http`
- WHEN запускається `storygen-mcp`
- THEN клієнт не стартує й пояснює причину
- AND адреси `127.0.0.1`, `localhost` і `[::1]` приймаються.

<a id="mcp-bridge-s06"></a>
#### Scenario: MCP-BRIDGE-S06 — Набір інструментів
- GIVEN запущений `storygen-mcp`
- WHEN клієнт запитує `tools/list`
- THEN список містить рівно тридцять шість інструментів
- AND серед них немає руйнівних (видалення, кошик, перестановка сцен), платних, крім `start_run` з обов’язковим переглядом, чи тих, що змінюють оцінювача, бюджет, промпти чи ключі, а ідентифікатор із `..`, `/` чи `?` відхиляється без запиту.

<a id="mcp-bridge-s07"></a>
#### Scenario: MCP-BRIDGE-S07 — Приймання з реальним клієнтом
- GIVEN Obscura запущена, а `storygen-mcp` зареєстровано в Claude Desktop, Claude Code або Codex
- WHEN автор просить чат імпортувати план, прочитати контекст сцени й записати чернетку, а потім доповнити наявну чернетку
- THEN чернетка з’являється в Obscura поточною версією з позначкою клієнта, а доповнення містить правки автора, зроблені до прохання
- AND конфлікт ревізії чи застарілої чернетки доходить до чату зрозумілою помилкою, а довгий текст чат читає частинами без обрізання.

<a id="mcp-bridge-s08"></a>
#### Scenario: MCP-BRIDGE-S08 — Картки змінено між читанням контексту й записом
- GIVEN клієнт прочитав контекст сцени, після чого автор змінив картки персонажів, рейтинг або мову твору
- WHEN клієнт зберігає чернетку з тією самою ревізією сцени й старим відбитком
- THEN запис відхиляється 409 «Контекст сцени змінився — прочитайте його знову»
- AND чернетка не змінюється.

<a id="mcp-bridge-s09"></a>
#### Scenario: MCP-BRIDGE-S09 — Контекст письма сцени без власної пам’яті
- GIVEN сцена A з пам’яттю і наступна сцена B без власної пам’яті
- WHEN клієнт читає `writing-context` сцени B
- THEN проєкція пам’яті та сама, що в контексті етапу `draft` сцени B
- AND відповідь не містить промптів Obscura, а відбиток збігається з тим, що перевіряє запис.

<a id="mcp-bridge-s10"></a>
#### Scenario: MCP-BRIDGE-S10 — Позначка зовнішнього клієнта
- GIVEN поточна чернетка сцени записана через `storygen-mcp` з назвою клієнта й моделлю
- WHEN автор відкриває чернетку, перемикає мову інтерфейсу й зберігає власну правку
- THEN історія версій і рядок стану показують «Зовнішній клієнт: <client> · <model>» («External client: …») як текст, без розмітки
- AND після збереження правки автора рядок стану позначку не показує, а в історії вона лишається біля версії клієнта; версії без `external_origin` позначки не мають.

#### Scenario: MCP-BRIDGE-S11 — Оновлення відкритої сторінки після змін ззовні
- GIVEN сцена відкрита в Obscura, а чат-клієнт або інше вікно записує нову чернетку чи переносить сцену в кошик
- WHEN автор повертається у вкладку чи вікно Obscura
- THEN без незбережених правок і відкритого переписування по пам’яті редактор показує нову версію, а статуси вкладок і список сцен оновлюються
- AND з незбереженими правками текст лишається, з’являється «Сцену змінено ззовні» з кнопкою, що перед заміною питає підтвердження; для сцени в кошику текст лишається, а збереження відхиляється з поясненням
- AND перевірка, що збіглася зі збереженням чи власним оновленням, виконується після нього; помилка перевірки нічого не показує.

<a id="mcp-bridge-s12"></a>
#### Scenario: MCP-BRIDGE-S12 — Читання матеріалу сцени з поточною версією
- GIVEN сцена з планом, завданням, чернеткою, прозою й пам’яттю
- WHEN клієнт викликає `get_scene_text` для кожного матеріалу
- THEN відповідь містить текст голови та її `version_id` і ревізію сцени, для пам’яті — таблицю тверджень у JSON
- AND відсутній матеріал повертає `version_id=null` і порожній текст, план без голови — план сцени, а відповідь не містить шляхів і знімків.

<a id="mcp-bridge-s13"></a>
#### Scenario: MCP-BRIDGE-S13 — Запис поверх застарілої чернетки
- GIVEN клієнт прочитав чернетку A, після чого автор зберіг чернетку B
- WHEN клієнт зберігає чернетку зі свіжими ревізією й відбитком, але з `draft_version_id=A`
- THEN запис відхиляється 409 «Чернетку змінено після того, як її прочитали…», і текст доходить до чату
- AND поточною лишається B, а нова версія не створюється.

<a id="mcp-bridge-s14"></a>
#### Scenario: MCP-BRIDGE-S14 — Ідентифікатор прочитаної чернетки обов’язковий
- GIVEN запис чернетки з `external_origin`
- WHEN поля `expected_draft_version_id` немає
- THEN сервер відповідає 400, а `save_draft` без `draft_version_id` відхиляється без запиту
- AND явний `null` на сцені без чернетки приймається, а запис автора без `external_origin` поля не потребує й з ним відхиляється.

<a id="mcp-bridge-s15"></a>
#### Scenario: MCP-BRIDGE-S15 — Довгий текст частинами
- GIVEN чернетка довша за `max_chars`
- WHEN клієнт читає її, доки `next_offset` не стане `null`
- THEN склеєні частини дорівнюють цілому тексту, а `content_sha256` однаковий у всіх частинах
- AND зміна вибору передачі пам’яті змінює `content_sha256` пам’яті при тому самому `version_id`; `offset` чи `max_chars` поза межами відхиляються.

<a id="mcp-bridge-s16"></a>
#### Scenario: MCP-BRIDGE-S16 — Межа Store-збірки для читання
- GIVEN збірка `store` і твір з рейтингом понад межу видання
- WHEN клієнт читає будь-який матеріал сцени
- THEN сервер відмовляє з текстом межі видання
- AND читання в інтерфейсі Obscura не змінюється.

<a id="mcp-bridge-s17"></a>
#### Scenario: MCP-BRIDGE-S17 — Створення твору з рейтингом
- GIVEN запущена Obscura
- WHEN клієнт викликає `create_story` з рейтингом
- THEN твір створюється з цим рейтингом як чинним і початковим
- AND у збірці `store` рейтинг понад межу видання відхиляється, і твору не стає в `list_stories`.

<a id="mcp-bridge-s18"></a>
#### Scenario: MCP-BRIDGE-S18 — Шаблони плану й персонажів
- GIVEN мова `uk` або `en`
- WHEN клієнт викликає `get_templates`
- THEN вміст збігається з файлами шаблонів, які дає сторінка твору
- AND невідома мова відхиляється без запиту.

<a id="mcp-bridge-s19"></a>
#### Scenario: MCP-BRIDGE-S19 — Запис плану поверх застарілого
- GIVEN чат прочитав план сцени, а автор потім його змінив
- WHEN чат викликає `update_scene` зі свіжою ревізією й старим `plan_version_id`
- THEN сервер відповідає 409 з порадою прочитати план знову
- AND план автора лишається поточним, а нової версії плану в історії немає.

<a id="mcp-bridge-s20"></a>
#### Scenario: MCP-BRIDGE-S20 — Кілька властивостей твору
- GIVEN твір із зафіксованою мовою
- WHEN клієнт викликає `update_story` з назвою, мовою й рейтингом
- THEN назва застосовується, мова відхиляється, рейтинг не надсилається
- AND помилка інструмента перелічує `applied`, `rejected` і `not_attempted`, а збій зв’язку позначає крок як `unknown`.

<a id="mcp-bridge-s21"></a>
#### Scenario: MCP-BRIDGE-S21 — Нова сцена без плану
- GIVEN твір зі сценою, що має план, і картка персонажа
- WHEN клієнт викликає `add_scene` без плану з `id` персонажа
- THEN сцена отримує план за зразком попередньої сцени (SCENE-PLAN-TEMPLATE)
- AND персонаж призначений сцені.

<a id="mcp-bridge-s22"></a>
#### Scenario: MCP-BRIDGE-S22 — План із чату не фіксує мову
- GIVEN твір без тексту від моделі чи чату
- WHEN чат записує план сцени через `update_scene`
- THEN `language_locked` лишається `false`
- AND мову твору можна змінити через `update_story`.

<a id="mcp-bridge-s23"></a>
#### Scenario: MCP-BRIDGE-S23 — Посилання відкриває Ghost Mode поточної чернетки
- GIVEN сцена з чернеткою, голова якої — версія з посилання (або посилання без `draft`)
- WHEN автор відкриває посилання `open_ghost_mode` у браузері
- THEN після завантаження кроку чернетки цієї сцени відкривається Ghost Mode, як іконкою «Ghost Mode: переписати по пам’яті» на панелі
- AND `ghost` і `draft` прибрано з адреси, тож перезавантаження режим не відкриває.

<a id="mcp-bridge-s24"></a>
#### Scenario: MCP-BRIDGE-S24 — Застаріле посилання
- GIVEN чернетку змінено після того, як чат дав посилання, або є незавершене переписування старішої чернетки
- WHEN автор відкриває посилання
- THEN Ghost Mode не відкривається
- AND сторінка показує сцену й причину («чернетку змінено після того, як чат дав посилання» чи «є незавершене переписування старішої чернетки»)
- AND якщо сцени з посилання немає серед сцен твору (наприклад, вона в кошику), сторінка відкриває звичайне місце роботи й каже «Ghost Mode не відкрито: сцени з посилання немає серед сцен твору.»

<a id="mcp-bridge-s25"></a>
#### Scenario: MCP-BRIDGE-S25 — Інструмент не видає посилання, що не спрацює
- GIVEN сцена без чернетки, сцена іншого твору або застарілий `draft_version_id`
- WHEN клієнт викликає `open_ghost_mode`
- THEN інструмент повертає помилку без посилання
- AND ідентифікатор із `..`, `/` чи `?` відхиляється без запиту.

<a id="mcp-bridge-s26"></a>
#### Scenario: MCP-BRIDGE-S26 — Читання картки публікації
- GIVEN твір із карткою публікації й довідником підписів
- WHEN клієнт викликає `get_publication`, за потреби з `genres_language`
- THEN відповідь містить поля картки з `revision`, підписи й обкладинку без внутрішніх шляхів
- AND з `genres_language` — каталог жанрів FB2 тією мовою, без нього каталогу немає.

<a id="mcp-bridge-s27"></a>
#### Scenario: MCP-BRIDGE-S27 — Часткове оновлення картки
- GIVEN картка з ревізією, прочитаною чатом
- WHEN клієнт викликає `update_publication` з частиною полів
- THEN змінюються лише передані поля, інші лишаються
- AND застаріла ревізія повертає помилку 409 без `PUT`, а порожній `fields` чи невідоме поле відхиляються без запиту.

<a id="mcp-bridge-s28"></a>
#### Scenario: MCP-BRIDGE-S28 — Підпис із чату й FB2
- GIVEN твір із прозою й підпис, доданий через `add_signature`
- WHEN клієнт експортує FB2 без жанру, а потім з автором і жанром
- THEN перший експорт відхиляється з причиною про жанр
- AND другий повертає `download_url`, за яким файл завантажується.

<a id="mcp-bridge-s29"></a>
#### Scenario: MCP-BRIDGE-S29 — Обкладинка з локального файла
- GIVEN шлях до файла обкладинки
- WHEN клієнт викликає `upload_cover`
- THEN мережевий шлях чи шлях пристрою відхиляється без звернення до файлової системи, а відносний шлях, інше розширення, файл понад 10 MiB, відсутній файл чи тека — без запиту; не-зображення відхиляє сервер
- AND PNG повертає `cover_id`, `width`, `height`, `mime_type`, і обкладинка прив'язується до картки через `update_publication`.

<a id="mcp-bridge-s30"></a>
#### Scenario: MCP-BRIDGE-S30 — Експорт повертає посилання
- GIVEN твір, у якому не всі сцени мають прозу
- WHEN клієнт викликає `export_book` без `allow_incomplete`, а потім з ним
- THEN перший виклик відхиляється
- AND другий повертає `download_url`, `complete=false` і попередження; формат поза переліком відхиляється без запиту.

<a id="mcp-bridge-s31"></a>
#### Scenario: MCP-BRIDGE-S31 — Сторінка публікації помічає зміни ззовні
- GIVEN відкрита сторінка публікації, а чат змінив картку чи додав підпис
- WHEN автор повертається на сторінку
- THEN чиста форма перезавантажує картку, а форма з незбереженими правками чи під час збереження лишається й показує «Картку публікації змінено ззовні…»
- AND новий, перейменований чи архівований підпис з'являється в довіднику, якщо рядок довідника не редагується.

<a id="mcp-bridge-s32"></a>
#### Scenario: MCP-BRIDGE-S32 — Примітка про новий день у контексті письма
- GIVEN поточна сцена з протагоністом починається іншим днем, ніж його попередня сцена
- WHEN клієнт читає `writing-context` і зберігає чернетку з `external_origin`
- THEN поле `day_change` містить той самий текст «ЗМІНИВСЯ ДЕНЬ…», що контекст етапу draft (без переходу — `null`)
- AND знімок збереженої MCP-чернетки має селектори `memory_day_key` і `tracked_characters`, тож зміна дня сцени порівняння робить її застарілою, а ручна чернетка автора таких селекторів не має.

<a id="mcp-bridge-s33"></a>
#### Scenario: MCP-BRIDGE-S33 — Читання налаштувань
- GIVEN твір із налаштованою хмарною роллю, ключ якої задано змінною середовища
- WHEN клієнт викликає `get_settings`, за потреби з `include_prompts`
- THEN відповідь містить розділи з відбитками, ролі без `key_env` і стан ключа (`name`, `source`) без значення, пресети
- AND тексти промптів є лише з `include_prompts`.

<a id="mcp-bridge-s34"></a>
#### Scenario: MCP-BRIDGE-S34 — Часткове оновлення розділу
- GIVEN розділ налаштувань, прочитаний чатом
- WHEN клієнт викликає `update_settings` з частиною полів
- THEN змінюються лише передані поля, а відповідь показує `changed`
- AND нова сцена між читанням і записом запис не блокує, а зміна самого розділу повертає помилку 409 без `PUT`.

<a id="mcp-bridge-s35"></a>
#### Scenario: MCP-BRIDGE-S35 — Ключ і заборонені поля
- GIVEN роль із власною назвою ключа
- WHEN клієнт передає `key_env`, ідентифікатор промпту, `classification` чи невідоме поле, або змінює провайдера
- THEN заборонені поля відхиляються без запиту
- AND зміна провайдера (локальний ↔ хмарний) зберігається зі стандартними ключем і адресою нового провайдера.

<a id="mcp-bridge-s36"></a>
#### Scenario: MCP-BRIDGE-S36 — Нова роль
- GIVEN твір без налаштованої ролі
- WHEN клієнт викликає `update_settings` для неї без `provider` чи `model`, а потім з ними
- THEN перший виклик відхиляється з поясненням
- AND другий створює роль з типовими значеннями решти полів.

<a id="mcp-bridge-s37"></a>
#### Scenario: MCP-BRIDGE-S37 — Пресет ролей
- GIVEN збережений пресет і `preset_fingerprint` з `get_settings`
- WHEN клієнт викликає `apply_role_preset` без `confirm`, а потім з `confirm=true`
- THEN перегляд нічого не змінює й показує змінені поля ролей, а підтвердження застосовує пресет
- AND зміна ролей чи оцінювача після читання і пресет із чужою назвою ключа відхиляються без застосування.

<a id="mcp-bridge-s38"></a>
#### Scenario: MCP-BRIDGE-S38 — Сторінка налаштувань помічає зміни ззовні
- GIVEN відкрита сторінка налаштувань, а чат змінив роль, профіль, рейтинг чи мову
- WHEN автор повертається на сторінку
- THEN сторінка без незбережених правок і збереження перезавантажується, а з правками лишається й показує «Налаштування змінено ззовні…»
- AND нова сцена чи зміна назви твору сторінку не перезавантажує; твір без налаштованого оцінювача теж перевіряється.

<a id="mcp-bridge-s39"></a>
#### Scenario: MCP-BRIDGE-S39 — Список моделей ролі
- GIVEN налаштована роль
- WHEN клієнт викликає `get_settings` з `models_for_role`, за потреби з `models_query`
- THEN відповідь містить не більше 200 моделей, відсортованих за `id`, і `models_total`; фільтр звужує список
- AND роль поза переліком чи ненастроєна роль відхиляється.

<a id="mcp-bridge-s40"></a>
#### Scenario: MCP-BRIDGE-S40 — Завдання етапу для чату
- GIVEN сцена з прозою й ненастроєна роль пам’яті
- WHEN клієнт читає `get_stage_task(stage='memory')` частинами
- THEN `instructions` дорівнює `system_text`, склеєні частини — `user_text` контексту конвеєра з тими самими налаштуваннями, `content_sha256` і `task_fingerprint` однакові в усіх частинах
- AND ненастроєна роль дає типові налаштування з межами 131072/8192.

<a id="mcp-bridge-s41"></a>
#### Scenario: MCP-BRIDGE-S41 — Пам’ять від чату
- GIVEN завдання пам’яті
- WHEN чат зберігає правильну відповідь (рядком, об’єктом або в обгортці ```json)
- THEN вона стає поточною версією `memory` з `external_origin`, обгортка знімається з попередженням, а панель ядра бачить рішення чату
- AND відповідь із порушеннями → 422 з усіма порушеннями й без версії; голова пам’яті не змінюється.

<a id="mcp-bridge-s42"></a>
#### Scenario: MCP-BRIDGE-S42 — Завдання сцени від чату
- GIVEN завдання етапу `brief`
- WHEN чат зберігає бриф без запропонованих змін
- THEN він стає поточним із позначкою походження
- AND бриф із запропонованими змінами отримує `needs_review` і голову не змінює.

<a id="mcp-bridge-s43"></a>
#### Scenario: MCP-BRIDGE-S43 — Редактура від чату
- GIVEN сцена з брифом і чернеткою
- WHEN чат зберігає редактуру в режимі `prose`
- THEN вона стає поточною прозою виду `edited` з позначкою походження
- AND у режимі `patches` з `edit_review='review'` пропозиція потрапляє в «Правки Стиліста» (`needs_review`), а проза не змінюється.

<a id="mcp-bridge-s44"></a>
#### Scenario: MCP-BRIDGE-S44 — Застаріле завдання
- GIVEN чат отримав завдання етапу
- WHEN до запису змінюються налаштування ролі, матеріал сцени чи цільова голова (зокрема власним попереднім записом із тим самим відбитком)
- THEN `save_stage_result` отримує 409 «Завдання застаріло…»
- AND нової версії немає.

<a id="mcp-bridge-s45"></a>
#### Scenario: MCP-BRIDGE-S45 — Пам’ять потребує підтвердження автора
- GIVEN прозу попередньої сцени змінено після її пам’яті
- WHEN чат просить завдання пам’яті наступної сцени
- THEN відповідь 409 радить підтвердити використання пам’яті в Obscura
- AND запуску чи запису немає.

<a id="mcp-bridge-s46"></a>
#### Scenario: MCP-BRIDGE-S46 — Інструкції чернетки
- GIVEN сцена
- WHEN клієнт читає `get_scene_context`
- THEN `instructions` дорівнює системному тексту етапу `draft`, який отримала б модель, а зміна промпту письменника змінює `context_fingerprint`
- AND промпт, який конвеєр відхилив би, дає `instructions=null` з `instructions_error`, а матеріали читаються.

<a id="mcp-bridge-s47"></a>
#### Scenario: MCP-BRIDGE-S47 — Перегляд перед запуском
- GIVEN твір у режимі `obscura` і сцена
- WHEN чат викликає `start_run` без `confirm`
- THEN відповідь містить готовність, моделі, кількість викликів і з них автоматичних повторів (`auto_retries`, без значення сервера — 0), попередження, бюджет твору й `cost` сервера як є (для етапу й пропозиції картки теж; без підрахунку викликів — `null`)
- AND запуску немає.

<a id="mcp-bridge-s48"></a>
#### Scenario: MCP-BRIDGE-S48 — Запуск етапу з чату
- GIVEN готовий етап у творі `obscura`
- WHEN чат викликає `start_run` з `confirm=true`
- THEN у черзі з’являється запуск етапу з `origin='mcp'` і лімітом запуску, якщо його передано, а чат отримує `run_id`
- AND неготовий етап відхиляється з причиною, пам’ять, що потребує підтвердження, — з порадою підтвердити в Obscura, а запуску немає; редактора за зупиненим переносом описує EDITOR-CARRY-S11.

<a id="mcp-bridge-s49"></a>
#### Scenario: MCP-BRIDGE-S49 — Запуск у творі «пише чат»
- GIVEN твір у режимі `chat`
- WHEN міст просить запуск етапу чи пропозиції картки
- THEN відповідь 409 радить писати самому, і запуску немає
- AND той самий запит з інтерфейсу автора ставить запуск
- AND перевірка зв'язків Ревізором (`audit`) від моста в такому творі ставиться з `origin='mcp'`.

<a id="mcp-bridge-s50"></a>
#### Scenario: MCP-BRIDGE-S50 — Стан і скасування запуску
- GIVEN запуск, поставлений чатом, і запуск, поставлений автором
- WHEN чат викликає `get_run`, зокрема з `cancel=true`
- THEN `get_run` повертає стан, дію, спроби й `auto_retry_pending` (поки запуск чекає на автоматичний повтор), для `publication_suggest` — пропозиції картки, а власний запуск скасовується
- AND скасування запуску автора відхиляється 403, і його стан не змінюється.

<a id="mcp-bridge-s51"></a>
#### Scenario: MCP-BRIDGE-S51 — Керування, яке лишається за автором
- GIVEN твір у режимі `obscura`
- WHEN міст просить запуск сцени цілком, підготовки чи перебудови пам’яті або надсилає паузу, продовження, `cancel-request`, оцінювання чи класифікацію правок
- THEN відповідь 403 «Цю дію із запуском виконує лише автор в Obscura»
- AND запуску немає, а англійська локаль отримує перекладений текст
- AND у творі `chat` запуск сцени цілком від моста теж відповідає 403, хоча `audit` там дозволено.

<a id="mcp-bridge-s52"></a>
#### Scenario: MCP-BRIDGE-S52 — Текстова обкладинка з чату
- GIVEN збережена картка публікації
- WHEN клієнт викликає `generate_cover` з палітрою
- THEN повертаються `cover_id`, `width`, `height`, `mime_type` ресурсу 1600×2560 PNG, а картка не змінюється; невідома палітра відхиляється без запиту
- AND обкладинка прив'язується до картки через `update_publication`.

<a id="mcp-bridge-s53"></a>
#### Scenario: MCP-BRIDGE-S53 — Провідник для клієнта без скілів
- GIVEN міст поруч із плагіном `obscura`
- WHEN клієнт викликає `get_guide` з назвою задачі, а потім з назвою довідки
- THEN він отримує текст скіла, де шляхи плагіна замінено викликами `get_guide(task=…, reference=…)`, і перелік довідок, а потім текст довідки
- AND невідома задача чи довідка, зокрема з `..` чи `\`, відхиляється з переліком допустимих без читання поза плагіном; без плагіна — помилка «Провідник недоступний у цій збірці», а сам міст працює.
- AND `INSTRUCTIONS` називають усі шість скілів, а `get_guide(task="revise")` повертає скіл `revise` з довідками `fact-change` і `local-edit`, які віддає й `get_guide(task="revise", reference=…)`.

<a id="mcp-bridge-s54"></a>
#### Scenario: MCP-BRIDGE-S54 — Перевірка Ревізором з чату
- GIVEN твір у режимі `chat` чи `obscura` з невалідними сценами
- WHEN чат викликає `start_run(action='audit')` без `confirm`, з `confirm=true` і `plan_fingerprint` показаного перегляду, зі `scene_id` або без відбитка чи з давнім відбитком
- THEN перегляд містить зв'язки, кількість невалідних сцен, `plan_fingerprint` і `cost` (для хмарного Ревізора — `total_usd`), а запуску немає
- AND згода з відбитком ставить валідацію книги, а зі `scene_id` — перевірку сцени, обидві з `origin='mcp'`
- AND без відбитка чи з давнім відбитком запуску немає, а `get_run` зупиненої валідації повертає `audit_scope` і `checkpoint.scene_id` сцени зупинки з фазою `awaiting_author`.

<a id="mcp-bridge-s55"></a>
#### Scenario: MCP-BRIDGE-S55 — Перейменування картки з чату
- GIVEN твір із карткою «Анна» і планом сцени «Хто бере участь: Анна»
- WHEN чат викликає `update_characters` з `rename` на «Ганна» без `confirm`, а потім той самий виклик з `confirm=true`
- THEN перегляд показує ім'я було → стало й нову відомість «Інше ім'я: Анна», нічого не записуючи
- AND згода записує картку з тим самим ID і відомістю `timeless` з `origin: author`, незмінена імпортована відомість зберігає походження й джерела, а наявний рядок-маркер з розміткою дописується, а не дублюється.

<a id="mcp-bridge-s56"></a>
#### Scenario: MCP-BRIDGE-S56 — Зміна карток, що ламає імена, не записується
- GIVEN картка «Анна», план сцени з «Хто бере участь: Анна» і картка з «Знайомий з: Анна»
- WHEN чат перейменовує «Анну» з `keep_old_name=false`, з `confirm=true` чи без нього, або передає давню ревізію, невідомий ID чи хибну операцію
- THEN перегляд називає сцену й картку в `unresolved_scenes`, а згода повертає помилку «імена не розпізнаються» без запису
- AND давня ревізія дає 409 з порадою `get_characters`, хибна зміна — помилку з номером зміни, і ревізія твору не змінюється.

<a id="mcp-bridge-s57"></a>
#### Scenario: MCP-BRIDGE-S57 — Нова картка й відомість від сцени з чату
- GIVEN твір із карткою й сценою
- WHEN чат одним викликом з `confirm=true` додає картку з відомістю та відомість `from_scene` з ID сцени
- THEN нова картка й відомості записуються з `origin: author`, а відомість має `available_from_scene_id` сцени
- AND перехід відомості з `from_scene` на іншу доступність очищає сцену.

<a id="mcp-bridge-s58"></a>
#### Scenario: MCP-BRIDGE-S58 — Доповнення пам’яті й перевірка фактів із чату
- GIVEN твір у режимі `chat`, `obscura` або `author`
- WHEN чат викликає `start_run` з `memory_facts` чи `fact_check` для сцени або книги
- THEN без `confirm` нічого SHALL не стати в чергу, а перегляд SHALL мати межу викликів, ціну, попередження й незворотність; запуск SHALL вимагати відбитка показаного плану, і сервер SHALL відхиляти міст без нього чи зі старим
- AND `get_run` SHALL віддавати підсумок, `get_fact_findings` — знахідки з цитатами, оцінкою, причиною судді, станом і попередженням; сторони, які є постійним полем героя, SHALL мати код поля `slot_name` та ім’я `slot_owner`
- AND відхилення знахідок і поріг SHALL лишатися за автором: жоден інструмент їх не змінює.

<a id="mcp-bridge-s59"></a>
#### Scenario: MCP-BRIDGE-S59 — Пошук персонажів самим чатом
- GIVEN книга з прозою в режимі `chat`, `obscura` чи `author`
- WHEN чат викликає `open_character_search` без `confirm`, потім з `confirm=true` і `plan_fingerprint`, і проходить `get_stage_task(stage=character_extract, story_id)` та `save_stage_result`, доки `done` не стане true
- THEN перегляд нічого не пише, неправильна відповідь повертається з порушеннями, а остання прийнята відповідь дає `run_id` завершеного запуску з пропозицією в `get_run` і `external_origin.model` клієнта
- AND `character_extract` без `story_id` чи зі `scene_id` — помилка інструмента до запиту, без сесії — 404, а `confirm=true` без відбитка нічого не відкриває
- AND з `scope='places'` сесія SHALL бути проходом по місцях, її пропозицію SHALL приймати `accept_character_proposal` з `entries`, а після зміни прози чи плану непрочитаної сцени міст SHALL радити відкрити пошук знову з тим самим `scope`.

<a id="mcp-bridge-s60"></a>
#### Scenario: MCP-BRIDGE-S60 — Пам'ять до межі самим чатом
- GIVEN книга з прозою без межі пам'яті чату
- WHEN чат викликає `set_memory_limit` без `confirm`, потім з `confirm=true`, і бере `get_stage_task(stage=memory, story_id)`
- THEN перегляд не пише ні межі, ні складу сцен, запис межі повертає її ревізію, а завдання дає першу сцену до межі з `remaining` і `total`
- AND неправильна відповідь пам'яті зі `scene_id` завдання повертає 422, а `get_stage_task(stage=memory)` зі `scene_id` працює, як раніше, і без `scene_id` та `story_id` — помилка інструмента.

<a id="mcp-bridge-s61"></a>
#### Scenario: MCP-BRIDGE-S61 — Обстановка місць з чату
- GIVEN твір у режимі `chat` чи `author` зі сценою з місцями й прозою після пам’яті, сцена без місць і твір у режимі `obscura`
- WHEN чат бере `get_stage_task(stage='place_setting', scene_id)`, зберігає відповідь через `save_stage_result` і читає `next_steps`
- THEN матеріал завдання SHALL дорівнювати запиту моделі Obscura для тієї самої сцени з роллю «Пам’ять», а збережена відповідь SHALL застосовуватися до карток локацій без версії й повертати лічильники `added`, `repeats`, `conflicts`, `dropped`, `over_cap` і `dependent_scene_ids`
- AND сцена, для якої етап не потрібен, SHALL мати `skipped` з причиною замість завдання, а відповідь після зміни прози SHALL отримувати 409 «Завдання застаріло…» без змін; відповідь поза схемою SHALL отримувати 422 з `violations`, а твір `obscura` SHALL відхиляти запис
- AND `next_steps` SHALL пропонувати завдання `place_setting` після пам’яті лише для сцени з місцями, чий етап ще піде, і не в творі `obscura`, а `done` пам’яті до межі SHALL нести `place_setting_scene_ids`
- AND `next_steps` у режимах чату SHALL називати інші сцени, що чекають на обстановку (до 10 ID і «і ще N»), і завдання, що знімає сліди сцени з ключем без місць, флешбеку чи сцени біблії, а в творі `obscura` — `start_run(action='place_setting')` і пам’ять такої сцени
- AND `start_run(action='place_setting')` SHALL давати перегляд без `confirm` у будь-якому режимі й запускати лише з `plan_fingerprint` показаного перегляду: без нього, з іншим чи зі `scope` запуску SHALL не бути; зі `scene_id` перегляд і запуск SHALL стосуватися лише цієї сцени.
