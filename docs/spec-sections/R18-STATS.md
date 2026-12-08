### Requirement: R18-STATS — Локальна статистика матеріалів, пам’яті й контексту

Система SHALL показувати окремі counts plan/brief/draft/prose за selected heads, version/stale/complete та зіставлення слів прози з target_words. Історія й альтернативи не додаються до готового обсягу; absent матеріал SHALL бути unknown/відсутній, а не нуль. Рядок прози в UI: «Поточна проза: {слова сцени} / {ціль сцени} цільових слів ({слова твору} / {ціль твору} весь твір)» за `story_totals`; правило, що історія й альтернативи не підсумовуються, пояснює сторінка інструкції про статистику, а не сам рядок. Видання Store показує в розділі «Статистика сцени» лише таблицю збережених матеріалів, рядок прози й «Оновити статистику» і запитує `details=false` без `stage` (STORE-FOOTER). Plan без голови використовує поточні beats із явною позначкою «Без версії». Символи — Unicode code points з пробілами/переносами; слова — Unicode літери/цифри після NFC з внутрішніми апострофами ' ’ ʼ та дефісами - ‐ ‑, тире є роздільником.

#### Scenario: R18-STATS-S01 — Збережене й незбережене не змішуються

- GIVEN сцена з вибраною прозою, історією й альтернативами та ручний буфер
- WHEN автор вводить текст або відкриває статистику
- THEN компактний рядок локально рахує видимий буфер і позначає dirty/saving/history/JSON/table-memory, а деталі показують лише збережені heads з актуальністю й target; ввід не викликає API, модель або запис матеріалів
- AND запізніла відповідь іншої сцени не змінює панель.

#### Scenario: R18-STATS-S02 — Пам’ять лише до поточної сцени

- GIVEN накопичені журнали попередніх і поточної сцен
- WHEN статистика завантажена
- THEN окремо показано префікс попередніх сцен і журнал після поточної, counts чинних claims/історичних events за facts/character_states/open_threads/timeline, add/update/retire й внесок сцени
- AND майбутнє/невідоме джерело робить відповідну статистику недоступною з причиною; stale/incomplete журнал явно позначений, відсутній журнал не видається за порожній; перед першою сценою порожній префікс відомий.

#### Scenario: R18-STATS-S03 — Оцінка справжнього запиту й фактичний usage

- GIVEN обраний brief/draft/edit/memory і поточний профіль ролі
- WHEN автор відкриває або оновлює панель контексту
- THEN read-only GET будує справжній запит локально, показує модель, вхідний бюджет/резерв/вікно, метод оцінки, розбивку system/plans/characters/memory/previous-tail/brief/draft/prose/other/schema/protocol та окремо останній actual usage із датою/моделлю
- AND сума JSON bytes дорівнює canonical API body; сума розподіленої оцінки дорівнює token_estimate; пропорційний розподіл не називається токенізацією; overflow показує розбивку, відсутні prerequisites — причину, не фіктивний нуль; немає gateway/queue/reservation/write.

<a id="r18-stats-s04"></a>
#### Scenario: R18-STATS-S04 — Підсумок за твір і легка відповідь

- GIVEN твір із кількома активними сценами (з прозою і без) та сценою в кошику
- WHEN статистика сцени завантажена, з `details=false` чи без
- THEN `story_totals` містить суму слів вибраної прози й суму цільових слів лише активних сцен і їхню кількість
- AND з `details=false` у відповіді є матеріали й `story_totals`, але немає `memory`, `context` і `last_usage`; запит так само без записів і викликів моделі.

Техніка: application/statistics.py — counts/read facade, generation/context_metrics.py — metadata-only breakdown із тих самих system/sections/body в make_context; optional ContextBundle.context_breakdown default={} та ContextOverflow.breakdown. JSON escaping враховано, response_format виділено; wrappers/escaped separators/provider options і резерв256/rounding віднесені protocol. Підрахунок не змінює messages/max_tokens/temperature чи чинну логіку бюджетів; емпіричний профіль лишається чинним token_estimate. Без явної пари editor_source_head/editor_source_version_id standalone edit використовує editor_loop.context з current prose або draft; він приймає captured ContextView. Показано початкову робочу копію наступної редактури, а не майбутній невідомий текст її проходів. Джерела всіх підрахунків матеріалів/пам’яті взяті з captured SQL view; налаштування ролі зафіксовані окремим чинним read. Usage останньої спроби — окреме історичне читання, не приписується оцінці поточного профілю.

API GET /api/scenes/{scene_id}/statistics?stage=brief|draft|edit|memory повертає counts, refs/статуси й metadata, не текст прози/промптів/цитат/секретів. Відповідь завжди має `story_totals {prose_words, target_words, scenes}` — суму слів вибраної прози й суму `target_words` активних сцен твору (архівні не входять). Параметр `details=false` пропускає обчислення `memory`, `context` і `last_usage` (ключів у відповіді немає); `stage` усе одно перевіряється. Панель під редактором: компактний рядок + details, select етапу/ручне оновлення, ліниві GET на open/scene-selected/story-refreshed; немає polling. scene/epoch guard і textContent зберігають буфер/безпечний рендер. JSON пам’яті/завдання рахується як JSON, таблиця пам’яті не видається за текст прози. Counts журналу включають приховані записи; їхній forwarding/scope впливає на справжню проєкцію контексту, а не переписує журнал. Старі attempts без context_breakdown сумісні, SQL migration відсутня. Інструкція: https://obscurawriter.com/writing-tools.html#статистика-сцени. Це не оцінка літературної якості.


