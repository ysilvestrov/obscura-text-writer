<a id="r23-review"></a>
### Requirement: R23-REVIEW — Спільний diff і чернетка як ціль прийняття

GET /api/scenes/{scene}/rewrites та /{attempt} SHALL повертати список пропозицій і grouped diff з immutable notes цієї спроби. POST /rewrites/preflight приймає exact source/comment-set/fingerprint, не викликає модель; POST /{attempt}/selection-preview та /{attempt}/apply (також сумісний alias /{attempt}) вимагають selected_indices, expected_revision, expected_comments_revision і proposal_fingerprint, а необов’язково приймають split_groups і author_variants ([EDIT-SENTENCE-GROUPS-S05, S07](EDIT-SENTENCE-GROUPS.md#edit-sentence-groups)). Власник scene/attempt/source перевіряється. RewriteReview SHALL використовувати pure RewriteDiff/sentence_groups/format-group validation; hardcoded copyedit prose publisher не використовується. Початковий вибір порожній, assembled preview підтверджує поточний вибір перед apply. У rewrite review кнопка «Обрати всі зміни» SHALL локально позначати всі цілі sentence/format groups без запиту/публікації, скидаючи старий assembled preview. Вона підкоряється dirty/saving/busy/preview-loading/can_apply guards і прихована без змін; коли все позначено, вона стає «Зняти всі позначки» (REVIEW-BULK-SELECT, спільна для copyediting і rewrite adapters). Історія рішень доступна при reopen.

`expected_comments_revision` у відповіді SHALL бути ревізією набору пропозиції, а для пропозиції з рішеннями — чинного набору. Доки вибір можна змінити (R23-APPLY-S04), панель показує останній вибір і підказку «Перегляд завершено. Вибір можна змінити, доки чернетку й коментарі не змінено.». Apply неактивна, доки позначки, варіанти автора й розділення збігаються з останнім рішенням («Цей вибір уже застосовано»); інші позначки чи варіанти потребують нового assembled preview, а зміна самого розділення — ні. Коли вибір закрито, панель показує причину, а кнопку «Оновити перегляд» приховано. Після застосування редактор завантажує нову голову чернетки та її коментарі, також коли нової версії немає; тоді повідомлення каже, що рішення збережено без нової версії тексту. Панель редакторських правок цих змін не має.

Кожна source-coordinate зміна SHALL мати inside/outside/cross_boundary й comment_ids. Insertion точно на boundary — cross_boundary; group із різними locations або кількома окремими commented ranges — cross_boundary. Це геометрична позначка, не доказ виконання вказівок. Shared static/change-review.js працює через adapter; copyedits.js зберігає чинний editor API/поведінку, rewrite adapter додає notes revision/location/instruction history. Немає автоматичного classifier/evaluator.

Кнопка rewrite SHALL бути доступна лише для непорожньої візуальної draft із вказівками та valid anchors. Кнопка має основний стиль і показує налаштовану модель writer та один виклик. Доки триває будь-який запуск або пропозиція чекає на рішення, вона неактивна, а рядок під нею й підказка називають причину. Прийняти вибір можна кнопкою «Лише прийняти» (другорядна, без запуску) або основною дією «Прийняти й редагувати» ([R20-WORKSPACE-S13](R20-WORKSPACE.md#r20-workspace-s13)). Одне натискання без діалогу спочатку атомарно зберігає dirty source/notes; scene/epoch/revisions повторно перевіряються до preflight/enqueue, а повторне натискання під час операції заблоковане. Latest GET notes revision/source SHALL збігатися з локально прочитаною збереженою базою; чужий notes-only Save не підміняє вказівки непомітно. Preflight перед запуском перевіряє точні збережені дані; його попередження показуються під кнопкою без переривання запуску й залишаються видимими після оновлення стану; помилка збереження чи preflight, 409, незавершений popover або зміна вводу не запускають inference. Pending review усередині draft робить text/notes readonly й блокує наступну генерацію до рішення. Async response не перебудовує dirty буфер іншої сцени.

#### Scenario: R23-REVIEW-S01 — Розташування та спільний перегляд
GIVEN proposal з локальними коментарями й grouped changes
WHEN відкрито diff, вибрано subset або insertion лежить точно на межі
THEN початковий вибір порожній, цілі sentence/format groups неподільні, геометричні мітки точні й assembled preview відповідає вибору.

#### Scenario: R23-REVIEW-S02 — Збереження і прийняття у draft
GIVEN авторський робочий буфер із вказівками
WHEN автор одним натисканням запускає переписування, а збереження успішне або повертає помилку
THEN успішне збереження і preflight без діалогу створюють один queued call і readonly review; помилка зберігає ввід і не створює run. Прийняття лишає вкладку draft і очищає лише поточні notes, reject-all зберігає source/notes.

#### Scenario: R23-REVIEW-S03 — Обрати всі зміни
GIVEN поточна пропозиція переписування з порожнім або частковим вибором
WHEN автор натискає «Обрати всі зміни» і перемикає UA/EN
THEN усі групи SHALL бути позначені локально без POST/збереження, початковий вибір і тексти незмінні, а кнопка стає «Зняти всі позначки»; apply потребує нового assembled preview, зміна subset не обходить fingerprint/CAS; завершена пропозиція не застосовується повторно з тим самим вибором.

