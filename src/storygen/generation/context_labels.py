"""Model-facing context labels by story language (STORY-LANGUAGE, #32).

Only text that reaches the model lives here; UI diagnostics stay Ukrainian and go through the i18n catalog.
Ukrainian values are the exact strings used before #32: a Ukrainian request must not change byte for byte.
English section names match the ones the English prompts refer to ("CORE STATE", "ACTIVE THREADS", "DAY CHANGED").
"""
LABELS: dict[str, dict[str, str]] = {
    'scene_header': {'uk': 'СЦЕНА {number}/{total}: {title}\nЦільовий обсяг: {words} слів.',
                     'en': 'SCENE {number}/{total}: {title}\nTarget length: {words} words.'},
    'author_source': {'uk': 'АВТОРСЬКЕ ДЖЕРЕЛО', 'en': 'AUTHOR SOURCE'},
    'current_prose': {'uk': 'ПОТОЧНА ПРОЗА', 'en': 'CURRENT PROSE'},
    'memory_core': {'uk': 'ЯДРО СТАНУ ВІДСТЕЖУВАНИХ ПЕРСОНАЖІВ — УСІ СЛОТИ ОБОВ’ЯЗКОВІ',
                    'en': 'CORE STATE OF TRACKED CHARACTERS — ALL SLOTS REQUIRED'},
    'memory_threads': {'uk': 'АКТИВНІ ЛІНІЇ — ДЛЯ КОЖНОЇ ОБОВ’ЯЗКОВЕ open/closed',
                       'en': 'ACTIVE THREADS — open/closed REQUIRED FOR EACH'},
    'memory_claims': {'uk': 'ЧИННІ ТВЕРДЖЕННЯ — MUTABLE ДЛЯ UPDATE/RETIRE, IMMUTABLE ЛИШЕ ДЛЯ УНИКНЕННЯ ПОВТОРІВ',
                      'en': 'CURRENT CLAIMS — MUTABLE FOR UPDATE/RETIRE, IMMUTABLE ONLY TO AVOID REPEATS'},
    'day_changed': {'uk': 'ЗМІНИВСЯ ДЕНЬ: {before} → {after} ({name})\n'
                          'Одяг, речі при собі й тілесний стан могли застаріти: якщо проза їх не підтверджує, познач unknown із причиною.',
                    'en': 'DAY CHANGED: {before} → {after} ({name})\n'
                          'Clothing, items carried and bodily state may be out of date: if the prose does not confirm them, mark them unknown with a reason.'},
    # Brief, draft, full edit, rewrite and MCP writing-context: the day change is data, the rules live in the prompts.
    'writer_day_changed': {'uk': 'ЗМІНИВСЯ ДЕНЬ: {before} → {after} ({name})\n'
                                 'Одяг, речі при собі й тілесний стан у «ЯДРО СТАНУ» — з попереднього дня й можуть бути вже не чинні.',
                           'en': 'DAY CHANGED: {before} → {after} ({name})\n'
                                 'Clothing, items carried and bodily state in "CORE STATE" are from the previous day and may no longer hold.'},
    # #707: the first scene of a hero in a book of a series; the states come from the end of an earlier book.
    'series_gap': {'uk': 'ЗМІНИВСЯ ДЕНЬ: від кінця книги {number} минуло {distance} ({name})\n'
                         'Одяг, речі при собі, місце, тілесний стан і товариство могли застаріти: якщо проза їх не підтверджує, познач unknown із причиною.',
                   'en': 'DAY CHANGED: {distance} have passed since the end of book {number} ({name})\n'
                         'Clothing, items carried, location, bodily state and company may be out of date: if the prose does not confirm them, mark them unknown with a reason.'},
    'writer_series_gap': {'uk': 'ЗМІНИВСЯ ДЕНЬ: від кінця книги {number} минуло {distance} ({name})\n'
                                'Одяг, речі при собі, місце, тілесний стан і товариство у «ЯДРО СТАНУ» — з попередньої книги серії й можуть бути вже не чинні.',
                          'en': 'DAY CHANGED: {distance} have passed since the end of book {number} ({name})\n'
                                'Clothing, items carried, location, bodily state and company in "CORE STATE" are from an earlier book of the series and may no longer hold.'},
    'series_at_least': {'uk': 'щонайменше {distance}', 'en': 'at least {distance}'},
    'scene_locations': {'uk': 'ЛОКАЦІЇ СЦЕНИ', 'en': 'SCENE LOCATIONS'},
    # LOCATION-ENTRIES: the closing line when entries do not fit the limit of the scene locations section.
    'location_entries_more': {'uk': '…ще {count} (сторінка «Локації»)', 'en': '…{count} more (Locations page)'},
    'allowed_location_ids': {'uk': 'ДОЗВОЛЕНІ LOCATION_IDS: додайте до нового запису location_ids місць цієї сцени, яких він стосується (порожній список — запис не про місце)',
                             'en': 'ALLOWED LOCATION_IDS: give a new record the location_ids of the places of this scene it is about (an empty list — not about a place)'},
    'allowed_participant_ids': {'uk': 'ДОЗВОЛЕНІ PARTICIPANT_IDS: додайте до нового факту, лінії чи події хронології participant_ids усіх персонажів, які діють у записі чи про яких у ньому йдеться (порожній список — якщо таких немає). Словник ID → ім’я:',
                                'en': 'ALLOWED PARTICIPANT_IDS: give a new fact, thread or timeline event the participant_ids of every character who acts in it or whom it is about (an empty list if there are none). ID → name:'},
    # Wire v5 (the built-in prompt): one entity_ids list replaces the v4 tag fields, and a v4 key in add[i] is refused, so the
    # instructions name entity_ids; the v4 sentences above stay for custom /4 prompts.
    'allowed_location_ids_v5': {'uk': 'ДОЗВОЛЕНІ LOCATION_IDS: додайте до entity_ids нового запису ID місць цієї сцени, яких він стосується (жодного — запис не про місце)',
                                'en': 'ALLOWED LOCATION_IDS: put into the entity_ids of a new record the IDs of the places of this scene it is about (none — not about a place)'},
    'allowed_participant_ids_v5': {'uk': 'ДОЗВОЛЕНІ PARTICIPANT_IDS: додайте до entity_ids нового факту, лінії чи події хронології ID усіх персонажів, які діють у записі чи про яких у ньому йдеться (жодного — якщо таких немає). Словник ID → ім’я:',
                                   'en': 'ALLOWED PARTICIPANT_IDS: put into the entity_ids of a new fact, thread or timeline event the IDs of every character who acts in it or whom it is about (none if there are none). ID → name:'},
    'allowed_ids': {'uk': 'ДОЗВОЛЕНІ CHARACTER_IDS ДЛЯ НОВИХ СТАНІВ', 'en': 'ALLOWED CHARACTER_IDS FOR NEW STATES'},
    'prose_fragments': {'uk': 'ПОТОЧНА ПРОЗА [version_id={id}] — НУМЕРОВАНІ ФРАГМЕНТИ',
                        'en': 'CURRENT PROSE [version_id={id}] — NUMBERED FRAGMENTS'},
    'draft': {'uk': 'ЧЕРНЕТКА', 'en': 'DRAFT'},
    'draft_fragments': {'uk': 'ЧЕРНЕТКА [version_id={id}] — НУМЕРОВАНІ ФРАГМЕНТИ',
                        'en': 'DRAFT [version_id={id}] — NUMBERED FRAGMENTS'},
    'style': {'uk': 'ПРОФІЛЬ ПИСЬМА', 'en': 'WRITING PROFILE'},
    'canon': {'uk': 'АВТОРСЬКИЙ КАНОН', 'en': 'AUTHOR CANON'},
    'global_notes': {'uk': 'ГЛОБАЛЬНІ АВТОРСЬКІ ВКАЗІВКИ', 'en': 'GLOBAL AUTHOR NOTES'},
    'future_plan': {'uk': 'МАЙБУТНІ ПОДІЇ — ПЛАН СЦЕНИ {number}', 'en': 'FUTURE EVENTS — PLAN OF SCENE {number}'},
    # SCENE-NARRATOR (narration.py).
    'narrator': {'uk': 'ОПОВІДАЧ СЦЕНИ — ДЛЯ ЦІЄЇ СЦЕНИ ЗАМІНЯЄ point_of_view ЗІ СТИЛЮ',
                 'en': 'SCENE NARRATOR — FOR THIS SCENE REPLACES point_of_view FROM THE STYLE'},
    'narrator_first': {'uk': 'Перша особа: розповідає {name}.', 'en': 'First person: told by {name}.'},
    'narrator_third_limited': {'uk': 'Третя особа через героя: {name} (лише його сприйняття й знання).',
                               'en': 'Third person through a character: {name} (only their perception and knowledge).'},
    'narrator_third_omniscient': {'uk': 'Третя особа, всезнаючий оповідач.', 'en': 'Third person, omniscient narrator.'},
    'tone_sample': {'uk': 'ЗРАЗОК ЗВУЧАННЯ — НЕ СЮЖЕТ: ПЕРЕЙМИ РИТМ, ЛЕКСИКУ Й БУДОВУ РЕЧЕНЬ; НЕ БЕРИ ПОДІЙ, ІМЕН ЧИ СВІТУ',
                    'en': 'VOICE SAMPLE — NOT PLOT: TAKE ITS RHYTHM, VOCABULARY AND SENTENCE STRUCTURE; NOT ITS EVENTS, NAMES OR WORLD'},
    'ending_goal': {'uk': 'АВТОРСЬКИЙ ОРІЄНТИР ФІНАЛУ — ЗАДУМ, НЕ ЗДІЙСНЕНІ ПОДІЇ',
                    'en': 'AUTHOR ENDING GOAL — INTENT, NOT EVENTS THAT HAVE HAPPENED'},
    # SERIES-S10: records of later books a prequel must not contradict; not memory, no quotes.
    'future_facts': {'uk': 'МАЙБУТНЄ, ЯКОМУ НЕ МОЖНА СУПЕРЕЧИТИ — ПОДІЇ ПІЗНІШИХ КНИГ СЕРІЇ, ЩЕ НЕ ЗДІЙСНЕНІ В ЦІЙ КНИЗІ',
                     'en': 'THE FUTURE YOU MUST NOT CONTRADICT — EVENTS OF LATER BOOKS OF THE SERIES, NOT YET HAPPENED IN THIS BOOK'},
    'future_more': {'uk': '…і ще записів майбутнього, що не вмістилися: {count}',
                    'en': '…and {count} more future records that did not fit'},
    # LITERARY-EDITOR-S16: what the literary editor is told about the records of the earlier books (literary_series.py).
    'literary_series': {'uk': 'ПОПЕРЕДНІ КНИГИ СЕРІЇ',
        'en': 'EARLIER BOOKS OF THE SERIES'},
    'literary_series_scene': {'uk': 'Записи нижче правдиві на кінець попередніх книг. Сцени цієї книги могли змінити стан героїв (одяг, місце, речі, самопочуття, хто поруч) — це не суперечність. Зауважуй, коли сцена для перевірки суперечить події, факту чи строку з попередніх книг, і в коментарі назви книгу. Не вимагай згадувати ці події й не пиши зауваг про самі записи. Цитуй лише сцени. Решту зауваг пиши так само докладно, як без цих записів.',
        'en': 'The records below are true at the end of the earlier books. The scenes of this book may have changed the state of the heroes (clothing, place, things, health, who is near), which is no contradiction. Note when the scene to review contradicts an event, a fact or a time from the earlier books, and name the book in the comment. Do not ask for these events to be mentioned and write no notes about the records themselves. Quote only the scenes. Write the other notes in as much detail as without these records.'},
    'literary_series_book': {'uk': 'Записи нижче правдиві на кінець попередніх книг. Сцени цієї книги могли змінити стан героїв (одяг, місце, речі, самопочуття, хто поруч) — це не суперечність. Зауважуй, коли сцена суперечить події, факту чи строку з попередніх книг, і в коментарі назви книгу. Не вимагай згадувати ці події й не пиши зауваг про самі записи. Цитуй лише сцени. Решту зауваг пиши так само докладно, як без цих записів.',
        'en': 'The records below are true at the end of the earlier books. The scenes of this book may have changed the state of the heroes (clothing, place, things, health, who is near), which is no contradiction. Note when a scene contradicts an event, a fact or a time from the earlier books, and name the book in the comment. Do not ask for these events to be mentioned and write no notes about the records themselves. Quote only the scenes. Write the other notes in as much detail as without these records.'},
    'literary_series_chat': {'uk': '- На початку матеріалу — записи попередніх книг серії; самі книги читати не треба.',
        'en': '- The material begins with the records of the earlier books of the series; the books themselves need not be read.'},
    'literary_series_future': {'uk': 'Зауважуй, коли сцена суперечить цим записам; те, що ці події ще не сталися, — не суперечність. Цитуй лише сцени.',
        'en': 'Note when a scene contradicts these records; that these events have not happened yet is no contradiction. Quote only the scenes.'},
    # SERIES-S17: how long before the scene the events of earlier books happened (memory/series_calendar.py).
    'series_calendar': {'uk': 'КАЛЕНДАР СЕРІЇ — ВІДНОСНО ЦІЄЇ СЦЕНИ', 'en': 'SERIES CALENDAR — RELATIVE TO THIS SCENE'},
    'series_calendar_whole_book': {'uk': 'КАЛЕНДАР СЕРІЇ — ВІДНОСНО ПОЧАТКУ ЦІЄЇ КНИГИ', 'en': 'SERIES CALENDAR — RELATIVE TO THE START OF THIS BOOK'},
    'series_calendar_book': {'uk': '- Книга {number}: {began}, {ended}', 'en': '- Book {number}: {began}, {ended}'},
    'series_calendar_own': {'uk': '- Ця книга: {began}', 'en': '- This book: {began}'},
    'series_calendar_note': {'uk': 'Проміжки наближені. Називай строк, лише коли він потрібен сцені, і не вигадуй іншого. Де час невідомий, строку не називай.',
                             'en': 'The distances are approximate. Name one only when the scene needs it, and do not invent another. Where the time is unknown, name none.'},
    'series_began': {'uk': 'почалася {time}', 'en': 'began {time}'},
    'series_began_ahead': {'uk': 'почнеться {time}', 'en': 'will begin {time}'},
    'series_began_unknown': {'uk': 'час початку невідомий', 'en': 'beginning unknown'},
    'series_ended': {'uk': 'закінчилася {time}', 'en': 'ended {time}'},
    'series_ended_ahead': {'uk': 'закінчиться {time}', 'en': 'will end {time}'},
    'series_ended_unknown': {'uk': 'час кінця невідомий', 'en': 'end unknown'},
    'series_mark': {'uk': '[кн. {number}, {time}]', 'en': '[book {number}, {time}]'},
    'series_mark_book': {'uk': '[кн. {number}]', 'en': '[book {number}]'},
    'series_mark_unknown': {'uk': '[раніша книга, час невідомий]', 'en': '[an earlier book, time unknown]'},
    'series_time_unknown': {'uk': 'час невідомий', 'en': 'time unknown'},
    'series_same_day': {'uk': 'того ж дня', 'en': 'the same day'},
    'series_ago': {'uk': '~{distance} тому', 'en': '~{distance} ago'},
    'series_ahead': {'uk': 'через ~{distance}', 'en': 'in ~{distance}'},
    'series_years': {'uk': '{count} р.', 'en': '{count} yr'},
    'series_months': {'uk': '{count} міс.', 'en': '{count} mo'},
    'series_days': {'uk': '{count} дн.', 'en': '{count} d'},
    # SERIES-BIBLE: the memory stage of a world bible scene.
    'bible_facts': {'uk': 'БІБЛІЯ СВІТУ: УСЕ НОВЕ — ФАКТИ, ДО 10 ЗІ СЦЕНИ; БЕЗ СТАНІВ, ЛІНІЙ І ХРОНОЛОГІЇ',
                    'en': 'WORLD BIBLE: EVERYTHING NEW IS A FACT, UP TO 10 PER SCENE; NO STATES, THREADS OR TIMELINE'},
    'memory_header': {'uk': 'ЗДІЙСНЕНІ ПОДІЇ — ПЕРЕВІРЕНА ПАМ’ЯТЬ', 'en': 'EVENTS THAT HAVE HAPPENED — VERIFIED MEMORY'},
    # STORY-TIME: facts of flashbacks of other arcs earlier than the start of this scene's arc; no structure names.
    'foreign_flashbacks': {'uk': 'МИНУЛЕ ІНШИХ АРОК — ФАКТИ СПОГАДІВ', 'en': 'THE PAST OF OTHER ARCS — FACTS FROM FLASHBACKS'},
    'foreign_flashback_scene': {'uk': 'Сцена {number} ({time}):', 'en': 'Scene {number} ({time}):'},
    'previous_tail': {'uk': 'ЗАВЕРШЕННЯ ПОПЕРЕДНЬОЇ СЦЕНИ (явно вибраний фрагмент)',
                      'en': 'ENDING OF THE PREVIOUS SCENE (explicitly selected excerpt)'},
    'rewrite_source': {'uk': 'ЗБЕРЕЖЕНА ЧЕРНЕТКА ДЛЯ ПЕРЕПИСУВАННЯ', 'en': 'SAVED DRAFT TO REWRITE'},
    'head_brief': {'uk': 'ЗАВДАННЯ ПИСЬМЕННИКУ', 'en': 'WRITER BRIEF'},
    'head_draft': {'uk': 'ЧЕРНЕТКА ДЛЯ РЕДАКТУРИ', 'en': 'DRAFT TO EDIT'},
    'head_prose': {'uk': 'ПОТОЧНА ПРОЗА — ДЖЕРЕЛО НОВОЇ ПАМ’ЯТІ', 'en': 'CURRENT PROSE — SOURCE OF NEW MEMORY'},
    'rewrite_notes': {'uk': 'АВТОРСЬКІ ВКАЗІВКИ — JSON ДАНІ', 'en': 'AUTHOR NOTES — JSON DATA'},
    # Memory projection (memory/projection.py, memory/selection.py).
    'memory_reader_unknown': {'uk': ' (читачеві невідомо: якщо знадобиться, введи в тексті як нове)',
                              'en': ' (unknown to the reader: if needed, introduce it in the text as new)'},
    'memory_facts': {'uk': 'ФАКТИ', 'en': 'FACTS'},
    'memory_character_states': {'uk': 'ПОТОЧНІ СТАНИ', 'en': 'CURRENT STATES'},
    'memory_open_threads': {'uk': 'ВІДКРИТІ ЛІНІЇ', 'en': 'OPEN THREADS'},
    'memory_timeline': {'uk': 'ХРОНОЛОГІЯ', 'en': 'TIMELINE'},
    'memory_scene_prefix': {'uk': 'Сцена {number}: ', 'en': 'Scene {number}: '},
    'memory_core_earlier_today': {'uk': ' (раніше цього дня: {value})', 'en': ' (earlier this day: {value})'},
    'memory_core_owner': {'uk': 'ЯДРО СТАНУ — {name}', 'en': 'CORE STATE — {name}'},
    'memory_protagonist': {'uk': 'протагоніст', 'en': 'protagonist'},
    'memory_none': {'uk': 'Немає.', 'en': 'None.'},
    'memory_dropped': {'uk': 'Не показано записів: {count}{scenes}.', 'en': 'Entries not shown: {count}{scenes}.'},
    'memory_dropped_scenes': {'uk': ' (сцени {ranges})', 'en': ' (scenes {ranges})'},
    'summary_scenes': {'uk': 'Підсумок сцен {first}–{last}: {text}', 'en': 'Summary of scenes {first}–{last}: {text}'},
    'summary_part': {'uk': 'Підсумок частини «{title}» (сцени {first}–{last}): {text}', 'en': 'Summary of part “{title}” (scenes {first}–{last}): {text}'},
    # Characters (characters/projection.py, characters/context.py, characters/acquaintance.py).
    'characters': {'uk': 'КАРТКИ ПЕРСОНАЖІВ', 'en': 'CHARACTER CARDS'},
    'character': {'uk': 'ПЕРСОНАЖ: ', 'en': 'CHARACTER: '},
    'character_also': {'uk': ' (також: {names})', 'en': ' (also: {names})'},
    # EDITOR-NAME-SPELLING: the editor keeps the spelling of the scene cast's names (characters/context.py).
    'name_spelling': {'uk': 'НАПИСАННЯ ІМЕН', 'en': 'NAME SPELLING'},
    'name_spelling_rule': {'uk': 'Пиши імена персонажів точно так, як подано нижче: тими самими літерами й тим самим алфавітом. '
                                 'Не транслітеруй, не перекладай і не замінюй їх іншими формами. Відмінюй їх так, як це вже робить чернетка.',
                           'en': 'Write the character names exactly as given below: the same letters in the same alphabet. '
                                 'Do not transliterate, translate or replace them with other forms. Inflect them the way the draft already does.'},
    'character_timeless': {'uk': 'ПОЗАЧАСОВІ ВІДОМОСТІ', 'en': 'TIMELESS DETAILS'},
    'character_layer_start': {'uk': 'СТАНОМ НА ПОЧАТОК КНИГИ {number}{elapsed}. Пізніші події та відомості нижче важливіші за цей опис:',
                              'en': 'AS OF THE BEGINNING OF BOOK {number}{elapsed}. Later events and the details below outweigh this description:'},
    'character_layer_later': {'uk': 'СТАНОМ НА ПОЧАТОК КНИГИ {number}, ЯКА ВІДБУВАЄТЬСЯ ПІЗНІШЕ. Відомості нижче важливіші за цей опис:',
                              'en': 'AS OF THE BEGINNING OF BOOK {number}, WHICH HAPPENS LATER. The details below outweigh this description:'},
    'character_layer_revealed': {'uk': 'СТАЛО ВІДОМО В КНИЗІ {number}:', 'en': 'REVEALED IN BOOK {number}:'},
    'character_layer_unknown': {'uk': 'З ПОПЕРЕДНЬОЇ КНИГИ. Пізніші події та відомості нижче важливіші за цей опис:',
                                'en': 'FROM AN EARLIER BOOK. Later events and the details below outweigh this description:'},
    'character_layer_world': {'uk': 'ЗІ СВІТУ СЕРІЇ. Відомості нижче важливіші за цей опис:',
                              'en': 'FROM THE WORLD OF THE SERIES. The details below outweigh this description:'},
    # CHARACTER-TIME: «before scene 1» tells the age of the description also where the character first appears later.
    'character_book_start': {'uk': 'СТАНОМ НА ПОЧАТОК ЦІЄЇ КНИГИ, ДО СЦЕНИ 1. Пізніші події та відомості нижче важливіші за цей опис:',
                             'en': 'AS OF THE BEGINNING OF THIS BOOK, BEFORE SCENE 1. Later events and the details below outweigh this description:'},
    'character_from_scene': {'uk': 'ВІД СЦЕНИ {number}. Важливіше за ранішні відомості; авторська вказівка, не доказ минулих подій:',
                             'en': 'FROM SCENE {number}. Outweighs the earlier details; an author note, not evidence of past events:'},
    'acquaintance_header': {'uk': 'ЗНАЙОМСТВА ГОЛОВНОГО ГЕРОЯ — {name}', 'en': 'WHOM THE PROTAGONIST KNOWS — {name}'},
    'acquaintance_known': {'uk': 'Знайомі: ', 'en': 'Known: '},
    'acquaintance_before': {'uk': 'до початку історії', 'en': 'before the story begins'},
    # SERIES-S20: meetings in the earlier books of the series.
    'acquaintance_met': {'uk': 'кн. {number}', 'en': 'book {number}'},
    'acquaintance_met_time': {'uk': 'кн. {number}, {time}', 'en': 'book {number}, {time}'},
    'acquaintance_before_book': {'uk': 'до початку кн. {number}', 'en': 'before book {number} begins'},
    'acquaintance_before_book_time': {'uk': 'до початку кн. {number}, понад ~{distance} тому', 'en': 'before book {number} begins, more than ~{distance} ago'},
    'acquaintance_since': {'uk': 'зі сцени {number}', 'en': 'since scene {number}'},
    'acquaintance_unknown': {'uk': 'Ще не представлені: ', 'en': 'Not yet introduced: '},
    'acquaintance_rule': {'uk': 'Не називай ще не представлених на ім’я, доки їх не представлено в тексті історії; до того описуй їх як незнайомців.',
                          'en': 'Do not call characters who have not been introduced by name until the story text introduces them; until then describe them as strangers.'},
    'acquaintance_brief_rule': {'uk': ' Якщо представлення відбувається в цій сцені, додай їхні ID в поле introduced.',
                                'en': ' If the introduction happens in this scene, add their IDs to the introduced field.'},
    # CONSISTENCY-FIX: the end of a brief request that fixes the current brief.
    'brief_fix_rule': {'uk': 'ВИПРАВЛЕННЯ ЗАВДАННЯ\nНижче — чинне завдання сцени й розбіжності, які знайшов ревізор. Поверни те саме завдання, усунувши лише названі розбіжності. Решту полів, бітів і обмежень залиш дослівно, у тому самому порядку. Якщо розбіжність хибна (завдання насправді не суперечить плану й пам’яті), нічого через неї не змінюй. Не додавай нових подій. proposed_changes залиш порожнім.',
                       'en': 'BRIEF FIX\nBelow are the current scene brief and the discrepancies the auditor found. Return the same brief with only the named discrepancies removed. Leave the other fields, beats and constraints word for word, in the same order. If a discrepancy is wrong (the brief does not really contradict the plan and the memory), change nothing because of it. Do not add new events. Leave proposed_changes empty.'},
    'brief_fix_current': {'uk': 'ЧИННЕ ЗАВДАННЯ', 'en': 'CURRENT BRIEF'},
    'brief_fix_findings': {'uk': 'РОЗБІЖНОСТІ', 'en': 'DISCREPANCIES'},
    # Story horizon (story_horizon.py).
    'horizon_last': {'uk': 'Поточна сцена остання: виконайте її власний план.',
                     'en': 'The current scene is the last one: carry out its own plan.'},
    'horizon_not_last': {'uk': 'Поточна сцена не остання: не завершуйте весь твір і не переносіть розв’язку сюди.',
                         'en': 'The current scene is not the last one: do not end the whole story and do not move the resolution here.'},
    'horizon': {'uk': 'МЕЖІ ПОТОЧНОЇ СЦЕНИ\nРеалізуйте лише біти поточної сцени. Майбутні плани та орієнтир фіналу — задум, а не вже здійснені події. ',
                'en': 'LIMITS OF THE CURRENT SCENE\nCarry out only the beats of the current scene. Future plans and the ending goal are intent, not events that have happened. '},
    # Prose language of a scene that differs from the story (STORY-LANGUAGE-S03); said in the story language.
    'prose_directive_en': {'uk': 'Пиши прозу цієї сцени англійською мовою.', 'en': "Write this scene's prose in English."},
    'prose_directive_uk': {'uk': 'Пиши прозу цієї сцени українською мовою.', 'en': "Write this scene's prose in Ukrainian."},
}


def label(key, language, **params):
    text = LABELS[key][language]
    return text.format(**params) if params else text


def prose_language_directive(story, scene, language_of_instructions=None):
    """One sentence in the instruction language when the scene's prose language differs from the story; otherwise None."""
    from ..language import prose_language
    prose = prose_language(story, scene)
    if prose == story.language:
        return None
    return label('prose_directive_' + prose, language_of_instructions or story.language)
