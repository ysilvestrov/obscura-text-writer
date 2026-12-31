<a id="r23-rewrite"></a>
### Requirement: R23-REWRITE — Один виклик письменника за збереженими вказівками

RunRequest.mode=rewrite SHALL вимагати scene_id/source_version_id/comment_set_id/comment_fingerprint; ці додаткові поля заборонені в інших режимах. Preflight перевіряє власника, поточний complete draft, останній exact comment set/fingerprint, непорожні вказівки й усі valid anchors. Черга створює один task rewrite, поза STAGES; штатні brief/draft/edit/memory не змінено. Окремий assisted_writer_{uk,en}_v2.txt SHALL застосовувати налаштування writer, але не його custom draft prompt або response schema. Весь source, всі вказівки, canon/style/cast, writer horizon і попередня пам’ять входять до точного запиту; brief не є передумовою. Завантаження source SHALL нормалізувати лише CommonMark soft-break whitespace з exact raw extent, включно з CRLF; Python line offsets SHALL використовувати лише CR/LF, не U+2028/U+2029, які лишаються символами тексту. Token/context/billing використовують чинні оцінку реального body, резерв, usage і cancellation; прихованого скорочення чи повтору немає. Переписування, запущене виправленням розбіжності, має ще `fix_verdict_id`: чинне завдання в запиті й залежність від нього ([CONSISTENCY-FIX](CONSISTENCY-FIX.md#consistency-fix)); без цього поля запит не змінюється.

ContextBundle SHALL зберігати повний immutable snapshot notes, source ID/hash/format, request/settings, dependency snapshot, fingerprint та TargetCAS draft. Контекст читається з одного ContextView; source/notes повторно перевіряються після capture. Scope author_rewrite має frozen_author_source_id у refs; лише власна complete історична draft цього scope не успадковує source_stale як ongoing залежність. Hash/complete/ownership/baseline/cycle guards і всі зовнішні selectors залишаються чинними. Поточний draft head і latest notes перевіряються на старті/прийнятті, але не стають live selectors нового draft, щоб його публікація та очищення notes не робили результат self-stale.

execute_stage SHALL записати attempt до provider call, зберігати partial/usage та приймати лише stop із непорожнім текстом без відмови. Успішний diff стає rewrite_proposal/needs_review, ніколи head. Concurrent source/notes/dependencies переводять його в alternative. No-change завершується без пропозиції; cancellation, empty, incomplete, length і refusal не дають прийняття. Реальна причина зберігається у rewrite_failure; автоматичного повтору немає. Recovery та явний repeat працюють за чинним загальним контрактом.

#### Scenario: R23-REWRITE-S01 — Один запит без передумови brief
GIVEN збережена чернетка з general та кількома чинними коментарями й writer з JSON configuration
WHEN queued rewrite виконується через fake gateway
THEN один plain-response запит містить повний текст і вказівки; пропозиція не замінює draft, повтор request_id не створює другого run.

#### Scenario: R23-REWRITE-S02 — Джерела та невдала відповідь
GIVEN rewrite з точними source/notes
WHEN anchors потребують перегляду, notes змінено або модель повернула empty/length/refusal/cancel
THEN preflight блокує непридатний ввід; зміни під час call дають alternative; невдала відповідь не дає пропозиції й не стирає source/notes.

#### Scenario: R23-REWRITE-S03 — Історичне джерело без self dependency
GIVEN author_rewrite snapshot із frozen draft source
WHEN поточний head змінюється або змінено зовнішній plan чи пошкоджено source blob
THEN head сам по собі не змінює ongoing snapshot, але зовнішня залежність і точний hash лишаються перевірюваними; старт і apply окремо перевіряють current head.


