<a id="memory-merge"></a>
### Requirement: MEMORY-MERGE — Злиття пам’яті арок

Сцена, родовід якої має кілька голів (`needs_merge`: сцена зустрічі арок, перша сцена частини після перемежованих арок, перша сцена арки після кількох закінчених арок), SHALL продовжувати злитий журнал пам’яті цих голів, підтверджений автором. Змінене лише в одній гілці SHALL зливатися без питань, однаковий результат кількох гілок SHALL не бути конфліктом, а різні кінцеві значення того самого запису чи слота ядра SHALL бути конфліктом, який вирішує лише автор: значенням однієї гілки або власним значенням. Без придатного злиття контекст такої сцени MUST NOT будуватися, а конвеєр MUST зупинятися перед нею з причиною. Книга без точок злиття SHALL не змінюватися ([BOOK-LINEAGE-S01](BOOK-LINEAGE.md#book-lineage-s01)). Збереження злиття діє лише у виданні з довгою прозою (BUILD-EDITION-001).

Технічний опис (дизайн `docs/superpowers/specs/2026-11/2026-11-12-parallel-arcs-design.md`, розділ «Злиття»; план ядра `docs/superpowers/plans/2026-11/2026-11-13-memory-merge-core.md`).
- **Точка злиття.** Ключ — `book/lineage.py::merge_key(heads) = 'heads:' + ','.join(sorted(heads))`. Точки — сцени з `needs_merge` і кінець книги, коли остання частина закінчується кількома головами (`book_end_heads`). Сцени з тими самими головами (дві арки, що стартують на початку частини) ділять одне злиття. `storage/memory_merges.py::merge_point(story, scenes, *, scene_id=None, book_end=False) -> MergePoint{key, heads, target_scene_ids, book_end} | None`, `point_by_key`.
- **Чисте злиття.** `memory/merge.py` (без вводу-виводу). Ключ конфлікту — запис (`claim:<id>`, записи без слота) або слот ядра (`slot:<character>:<slot>`). База — спільний префікс журналів голів (`shared_base`: події джерел, спільних для всіх голів; вони мусять бути тим самим префіксом кожного журналу, інакше ValueError), а не пам’ять найпізнішого спільного предка; у payload це `base_source_prose_ids`. `plan_merge(branches, order) -> MergePlan{base, clean, conflicts}`: однаковий результат у кількох гілках бере події першої гілки в порядку читання; два нові записи того самого слота в різних гілках і закриття проти оновлення того самого запису — конфлікти, чиї події не потрапляють у журнал без рішення. `build_merged_journal(plan, decisions, source_prose_ids, author_source_id)`: база, чисті й вибрані події в порядку читання їхніх джерел (позиція джерела, індекс гілки, індекс у гілці), потім події автора. Рішення — `{choice: <ID сцени-голови>}` або `{choice: 'author', text}`; подія автора — `source_kind='author'`, без цитати, `source_version_id` — проза найпізнішої голови; порожній текст автора для запису, якого немає в базі, нічого не додає. `carry_decisions` переносить рішення лише для конфлікту з тим самим ключем і тими самими значеннями кожної голови.
- **Збереження.** Злиття — версія твору `memory_merge` (`scene_id=None`, JSON `{schema_version:1, merge_key, heads, head_memory_ids, base_source_prose_ids, conflicts[{key, values}], decisions, journal}`), `input_refs` — пам’ять голів. Голови — `Story.memory_merge_heads: dict[merge_key, version_id]` (до 10000). `save_merge(repo, story_id, key, decisions, expected_revision, expected_head_memory_ids) -> (story, version_id)` будує журнал, перевіряє його `validate_memory_journal` за прозою всіх джерел, записує версію, а `publish_merge` у `BEGIN IMMEDIATE` міняє голову з CAS на ревізію твору й поточну пам’ять голів і інвалідовує попередню голову ключа. Злиття придатне (`usable_merge`), якщо версія не застаріла і її `head_memory_ids` дорівнюють поточній пам’яті голів; інакше стан `stale`, і нове злиття переносить рішення (`carried`) з голови ключа або найпізнішого злиття зі спільною головою. Знімок залежностей сцени після точки злиття пише селектор `story/memory_merge_heads` зі значенням `{merge_key: version_id}` (`storage/snapshots.py::previous_memory_selector`).
- **Попередня пам’ять.** `memory/previous.py::previous_memory(view, scene, *, peek=False, require=True) -> PreviousMemory{memory_id, merge_key, ancestors}` — єдине джерело пам’яті, яку розширює сцена: пам’ять останнього предка, а для сцени точки злиття — придатне злиття; без нього — `MergeRequired(merge_key)` («Потрібне злиття пам’яті перед цією сценою»). `read_previous_journal` читає журнал (злиття — через `merge_journal`). На неї переведено етап memory і ручну пам’ять (`memory/service.py`; `memory/reuse.py` — власником кандидата повторного використання може бути злиття), контекст письма (`generation/context.py`), позначки типу, MEMORY-FORWARD, знімки (`storage/snapshots.py`, `generation/dependencies.py`) і статистику (`application/statistics.py`). Тест-охоронець `tests/test_previous_memory_guard.py` забороняє прямі читання пам’яті останнього предка поза `memory/previous.py`.
- **Конвеєр і API.** `generation/worker.py::_execute` ловить `MergeRequired` під час збирання контексту: завдання → `needs_review` з текстом причини, подія стану несе `merge_key`, провайдер не викликається. Після підтвердження злиття «Продовжити» (`RunCoordinator.resume`) перевіряє готовність і повертає той самий етап у чергу; «Продовжити після прийнятого етапу» відмовляє, бо зупинений етап не має результату. Усунене відхилення (план обв’язки): опис ядра хибно стверджував, що такий запуск не продовжується. `generation/readiness.preview` додає `reason_code='memory_merge_required'` і `merge_key`, тож черга не приймає запуск сцени без злиття. `GET /api/stories/{id}/memory-merges?scene_id=|point=book_end` → `{key, book_end, target_scene_ids, heads[{scene_id, number, title, memory_id, arc_titles}], state: none|fresh|stale|blocked|not_needed, reason, conflicts[{key, label, values}], carried, head_version_id, story_revision}`; `PUT /api/stories/{id}/memory-merges/{merge_key}` `{decisions, expected_revision, expected_head_memory_ids}` — 409 на застарілу ревізію чи пам’ять голів, 400 на невідомий ключ, конфлікт без рішення й видання без довгої прози (`web/routes_memory_merges.py`).
- **Кінець частини й книги.** `generation/timeline_summary.py::end_of_part_memory(view, story, scenes, block, *, require=True)` — пам’ять кінця блоку: пам’ять останньої сцени або, для частини, що закінчується кількома головами (`part_end_heads`), придатне злиття, з якого починається наступна частина чи кінець книги. Злиття кінця книги не зупиняє останню сцену; його потребує лише підсумок останньої частини ([MEMORY-SUMMARY](MEMORY-SUMMARY.md#memory-summary)).
- **Інтерфейс.** `web/static/memory-merge.js` — чисті функції `mergeRows(state)`, `keepChoices(oldRows, newRows)` (після відмови переносить вибір конфліктів із тим самим ключем і тими самими значеннями голів), `decisionsPayload`, `confirmReason`, `headMemoryIds`, `mergeStopScene(run, readiness, currentSceneId, required)`. `memory-merge-panel.js` — секція `#memory-merge` на вкладці пам’яті цільової сцени (для останньої активної сцени — ще й злиття кінця книги): стан, голови з номерами, назвами й арками, рядок конфлікту з перемикачем значення кожної голови й «Своє значення» (поле до 4000 символів), позначка перенесеного рішення, «Підтвердити злиття» з `expected_revision` і `expected_head_memory_ids`; на відмову — повідомлення, перечитування стану й `keepChoices`. Кнопка «Відкрити злиття пам’яті» в рядку стану запуску з’являється для запуску, зупиненого перед точкою злиття (`run.error` дорівнює `MERGE_REQUIRED`), і для поточної сцени, готовність якої має `reason_code='memory_merge_required'`; вона вибирає сцену й відкриває вкладку пам’яті. Тексти — `merge.*` в `i18n.json` (uk/en), серверні відмови злиття перекладаються за каталогом (`merge.server.*`).
- **Fsck.** `storage/merge_checks.py`: `invalid_memory_merge_head` — голова, що не є версією `memory_merge` цього твору з тим самим ключем; голова точки, якої вже немає, не є проблемою.

Інваріанти. І1: книга без точок злиття не має версій `memory_merge`, і її запити, відбитки й знімки не змінюються. І2: злитий журнал проходить ту саму валідацію відтворення й цитат, що журнал сцени; події бази й чистих змін переносяться без змін. І3: сцена точки злиття ніколи не бере пам’ять однієї голови замість злиття.

Сумісність. Без міграції SQLite: старі payload твору читаються з `memory_merge_heads={}`; прив’язка сцени до однієї арки лишається рядком.

Відомі обмеження. Рішення переносяться лише за точним збігом значень; змінене формулювання того самого стану — новий конфлікт.

<a id="memory-merge-s01"></a>
#### Scenario: MEMORY-MERGE-S01 — Конфлікти
- GIVEN дві арки з пам’яттю від спільної бази
- WHEN будується план злиття їхніх голів
- THEN запис, змінений в обох гілках по-різному, і слот ядра з різними значеннями SHALL бути конфліктами з значенням кожної голови
- AND змінене лише в одній гілці SHALL зливатися без питань, а однаковий результат кількох гілок SHALL не бути конфліктом і давати події першої гілки.

<a id="memory-merge-s02"></a>
#### Scenario: MEMORY-MERGE-S02 — Підтвердження й зупинка
- GIVEN сцена точки злиття без підтвердженого злиття
- WHEN будується її контекст, перевіряється готовність або конвеєр доходить до неї
- THEN контекст SHALL не будуватися, готовність SHALL називати причину `memory_merge_required` з ключем, а завдання SHALL зупинятися в `needs_review` без виклику провайдера
- AND після `PUT` злиття з рішеннями всіх конфліктів злитий журнал SHALL бути попередньою пам’яттю цільової сцени; застаріла ревізія чи пам’ять голів SHALL давати 409, а конфлікт без рішення — 400 без запису.

<a id="memory-merge-s03"></a>
#### Scenario: MEMORY-MERGE-S03 — Застарілість і перенос рішень
- GIVEN підтверджене злиття
- WHEN змінюється пам’ять будь-якої голови
- THEN злиття SHALL ставати непридатним (`stale`), і сцена точки знову SHALL потребувати підтвердження
- AND нове злиття SHALL переносити рішення конфліктів із тими самими ключами й значеннями, а решту SHALL показувати без рішення.

<a id="memory-merge-s05"></a>
#### Scenario: MEMORY-MERGE-S05 — Збирання журналу й спільні точки
- GIVEN два нові записи того самого слота в різних гілках або закриття проти оновлення того самого запису
- WHEN будується злитий журнал
- THEN це SHALL бути конфлікти, чиї події не потрапляють у журнал без рішення; після рішення журнал SHALL проходити валідацію відтворення, а подія автора SHALL посилатися на прозу найпізнішої голови
- AND дві арки, що стартують на початку частини з тих самих голів, SHALL ділити одне злиття
- AND книга, що закінчується кількома арками, SHALL мати злиття кінця книги, яке не зупиняє конвеєр і дає пам’ять кінця останньої частини її підсумку.

<a id="memory-merge-s04"></a>
#### Scenario: MEMORY-MERGE-S04 — Вікно злиття
- GIVEN видання з довгою прозою і сцена точки злиття з конфліктом
- WHEN автор відкриває вкладку пам’яті сцени або натискає «Відкрити злиття пам’яті» біля зупиненого запуску чи неготової сцени
- THEN вікно SHALL показувати голови з назвами арок і сцен, рядок кожного конфлікту зі значенням кожної голови й полем власного значення, а кнопка підтвердження SHALL бути вимкнена, доки в конфлікту немає вибору
- AND підтвердження SHALL зберігати злиття одним `PUT` з CAS, перенесені рішення SHALL бути позначені й змінювані, а відмова через зміну ревізії чи пам’яті голів SHALL не стирати вибору автора.

Перевірки: tests/memory/test_merge_plan.py, tests/storage/test_memory_merges.py, tests/web/test_memory_merge_ui.py, tests/web/js/memory_merge.mjs, tests/web/browser/memory-merge.spec.mjs, tests/memory/test_previous_memory.py, tests/test_previous_memory_guard.py, tests/generation/test_merge_stop.py, tests/web/test_memory_merges_api.py, tests/memory/test_summary_merge.py.

