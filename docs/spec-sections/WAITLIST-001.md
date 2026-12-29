<a id="waitlist-001"></a>
### Requirement: WAITLIST-001 — Список очікування платної версії

Список очікування платної версії SHALL бути окремим компонентом поза застосунком: Cloudflare Worker `workers/waitlist/` (тариф Workers Free) з базою D1 і перевіркою Cloudflare Turnstile. Застосунок і міст MCP з ним не говорять: вони лише відкривають `waitlist_url` маркера збірки (BUILD-EDITION-001). Store-збірка (`store-build.yml`, `docs/packaging.md`) передає `--waitlist-url https://obscurawriter.com/paid.html?utm_source=store_app`. Після використаної безкоштовної проби (LONG-PROSE-TRIAL, стан `used`) підказка у вікні (`long-prose-trial.js::usedNotice`) і в чаті (`bridge.py::edition_hint` → `edition_refusal`) веде на `waitlist_trial_url` з `/api/app-info` — `build_edition.waitlist_with_source(waitlist_url, 'store_trial')`: наявний `utm_source` (усі входження) замінено одним `store_trial` на місці першого, інші параметри й фрагмент збережено, порожня адреса лишається порожньою. Міст зі старішим Obscura без цього поля бере `waitlist_url`. Посилання в шапці й інші підказки ведуть на `waitlist_url`. Worker MUST приймати лише `POST /` з `Content-Type: application/x-www-form-urlencoded` і тілом до 4096 байтів (перевіряються і `Content-Length`, і прочитані байти), із заголовком `Origin`, що точно збігається з одним зі списку `ALLOWED_ORIGINS` (через кому). Інакше відповідь — `405`, `403`, `415` чи `413` без переадресації, з тілом `text/plain; charset=utf-8` `REFUSAL` (українською й англійською, з адресою privacy@obscurawriter.com); Turnstile і D1 при цьому не викликаються.

Поля форми: `email` (обрізання пробілів, нижній регістр, ≤ 254 символи; один `@`, видимі символи ASCII без пробілів, домен із непорожніх частин через крапку, щонайменше одна крапка), `consent` (MUST дорівнювати `yes`), `lang` (`en` → `en`, будь-що інше → `uk`), `variant` (запланована ціна, яку бачила людина під час тесту двох цін 04–06.12.2026, #408: рівно `low` чи `high`, будь-що інше чи відсутнє → `NULL`; сайт із 06.12.2026 його не надсилає), `source` (мітка посилання `utm_source`: обрізання, нижній регістр; значення зі списку `SOURCES` у `wrangler.toml` — як є, інше непорожнє → `other`, порожнє чи відсутнє → `none`) і токен `cf-turnstile-response`. Перевірки йдуть по черзі, і перша невдала визначає стан:
1. хибна адреса чи немає згоди → `invalid`, без виклику Turnstile й D1;
2. порожній токен, `siteverify` з `success` не `true` чи `hostname`, що не дорівнює хосту `Origin` запиту → `captcha`, без запису;
3. `INSERT INTO waitlist (email, lang, privacy_edition, created_at, variant) VALUES (?, ?, ?, ?, ?) ON CONFLICT(email) DO NOTHING` → `ok` і для нової, і для наявної адреси, тож відповідь не розкриває, чи адреса вже в списку;
4. виняток під час `siteverify` (мережа, не-200) чи D1 → `error`.

Після розбору форми відповідь SHALL бути `303` на `<Origin запиту>/<'' | 'en/'>paid.html#waitlist-<стан>`: переадресація веде лише на перевірений сайт. Для станів `invalid`, `captcha` і `error` з каналом, відмінним від `none`, перед якорем стоїть `?utm_source=<нормалізований канал>` (зі списку або `other`, ніколи текст форми), щоб повтор не загубив мітку; `ok` — без рядка запиту, а `variant` у переадресацію не потрапляє ніколи. Таблиця `waitlist` (`schema.sql`) має `email` (первинний ключ), `lang` (`uk`/`en`), `privacy_edition` (значення змінної `PRIVACY_EDITION` — дата редакції сторінки «Приватність», з якою людина погодилася), `created_at` (`YYYY-MM-DDTHH:MM:SSZ`, UTC) і `variant` (`low`/`high` або `NULL` для записів без тесту ціни; повторна адреса варіанта не змінює). Коли вставка додала рядок (`meta.changes === 1`), Worker збільшує агрегатний лічильник `INSERT INTO signup_counts (source, variant, lang, n) VALUES (?, ?, ?, 1) ON CONFLICT (source, variant, lang) DO UPDATE SET n = n + 1` (варіант `NULL` рахується як `none`); таблиця `signup_counts` (`source`, `variant` ∈ `low`/`high`/`none`, `lang`, `n`) не має ні адрес, ні дат, а повторна адреса її не змінює. Збій лічильника після вставки не змінює стану: відповідь `ok`, журнал `{state: 'ok', count: <клас помилки>}`. Наявна база отримує колонку й таблицю разовою міграцією `workers/waitlist/migrations/2026-12-ab-test.sql` (повторний запуск падає на `duplicate column`, нічого не змінивши); `schema.sql` дає ту саму схему новій базі. IP-адреса клієнта (`CF-Connecting-IP`) передається лише в `siteverify` як `remoteip` і не зберігається. Журнал Worker MUST NOT містити адреси й токена: один запис `{state}` (для `error` — ще назва класу винятку) або `{refused: <код>}`. Секрет `TURNSTILE_SECRET` задається лише `wrangler secret put` і MUST NOT бути у файлах репозиторію.

Worker SHALL щодня (Cron Trigger `17 3 * * *`) видаляти записи, старші за `RETENTION_MONTHS` місяців (`24`: власник визначив строк до листа про вихід платної версії, але не довше 24 місяців від запису): `DELETE FROM waitlist WHERE created_at < ?` з межею «зараз мінус `RETENTION_MONTHS` місяців» у форматі `created_at`; день, якого немає в цільовому місяці (29 лютого два роки тому, 31 березня мінус місяць), зводиться до останнього дня того місяця, тож жоден запис не видаляється раніше строку. Значення, що не є цілим числом більше нуля, MUST NOT нічого видаляти: Worker пише в журнал `{purge: 'invalid RETENTION_MONTHS'}`. Видалення всіх адрес після листа про вихід платної версії й видалення на запит власник робить вручну.

Форму на сайті SHALL малювати збирач (DOCS-SITE), а не markdown, бо сирий HTML у markdown екранується. Сторінка маніфесту з необов'язковим полем `"form": "waitlist"` (інших значень немає) отримує після вмісту markdown фіксований фрагмент `build_site.waitlist_form`: заголовок `id="waitlist-form"`, чотири блоки результату `id="waitlist-ok|invalid|captcha|error"` (приховані CSS, показ через `:target`; повідомлення `error` містить privacy@obscurawriter.com), форму `method="post"` на `action` розділу маніфесту `waitlist` з полями `email` (`type="email"`, `required`, `maxlength="254"`), обов'язковою позначкою `consent=yes` з посиланням на розділ списку очікування в `privacy.html` (`site_common.WAITLIST_PRIVACY_ANCHOR`: `список-очікування`/`waitlist`), прихованим `lang` мови сторінки, віджетом `cf-turnstile` з `sitekey` розділу й `<noscript>`. Тексти обома мовами живуть у збирачі. Скрипт `https://challenges.cloudflare.com/turnstile/v0/api.js` підключається лише на сторінці з `form` (місце `{scripts}` шаблону); решта сторінок побайтово ті самі. Сторінка з `form` без розділу `waitlist`, з `action` не `https://` чи з `sitekey` поза `[0-9A-Za-z_-]+` зупиняє збірку, а `check_site.py` падає, коли сторінки `privacy` немає чи якоря розділу немає будь-якою мовою.

Одна запланована ціна (#408, переглянутий дизайн 06.12.2026, `docs/superpowers/specs/2026-12/2026-12-06-paid-single-price-design.md`): у кожен момент усі відвідувачі бачать ту саму ціну; змінюється вона лише в часі. Необов'язковий розділ маніфесту `price` (`{"uk": "$19", "en": "$39"}`) SHALL мати для кожної мови сайту рядок 1–16 символів із цифрою без `<>&"` і бути лише на сайті зі сторінкою з `form`; інакше збірка зупиняється (`build_site.price_settings`). З розділом збирач перед формою малює `<p class="price">Запланована ціна: <ціна> разово. Може змінитися до релізу.</p>` / `<p class="price">Planned price: <price> one-time. May change before release.</p>`; без розділу рядка немає. Скрипта вибору ціни й поля `variant` на сайті немає. Розділ `price_test` (тест двох цін 04.12.2026) MUST зупиняти збірку повідомленням «price_test вилучено (#408)», щоб правка маніфесту не повернула різні ціни.

Форма на сторінці з `form` SHALL завжди мати порожнє приховане поле `source`, а сторінка — `<script src="<base>waitlist.js" defer>` (файл копіюється в корінь збірки лише за наявності сторінки з `form`). Скрипт `docs/site/waitlist.js` на подію `submit` форми `.waitlist-form` пише в `source` значення `utm_source` з рядка запиту сторінки, обрізане до 32 символів (без мітки — порожнє); до надсилання поле порожнє. Скрипт MUST NOT нічого зберігати на пристрої (cookies, `localStorage`, `sessionStorage`) і нічого надсилати, крім полів форми.

Необов'язковий розділ маніфесту `survey` (`{"uk": "<адреса>", "en": "<адреса>"}`, кожна мова необов'язкова) — адреси зовнішньої анонімної анкети Van Westendorp, яку веде власник. Кожна адреса SHALL бути `https://` з хостом, без userinfo (`@`), без пробілів, без рядка запиту й без фрагмента (зокрема без порожнього `?`), розділ — лише з мовами сайту й разом зі сторінкою з `form`; інакше збірка зупиняється (`build_site.survey_settings`). Для мови з адресою блок `#waitlist-ok` після тексту має посилання `<a href="<адреса>" target="_blank" rel="noopener noreferrer">Чотири питання про ціну</a> — анонімна форма, email не збирається.` / `Four questions about the price … no email is collected.`; поза цим блоком адреси немає. Сторінка мови без адреси побайтово та сама, що без розділу. Посилання не несе параметрів, щоб відповідь не можна було зв'язати із записом; анонімність самої анкети (збір email вимкнено, без входу в акаунт) залежить від налаштувань форми власника, яких репозиторій не бачить (`docs/waitlist.md`).

Сайт із формою MUST NOT публікуватися, поки форма не може працювати. `check_site.publication_problems` (`python scripts/check_site.py --publish`, крок задачі `deploy` workflow сайту перед збиранням) повертає проблеми, коли маніфест має сторінку з `form`, а `sitekey` не відповідає `0x[0-9A-Za-z_-]{16,}` (заглушка `REPLACE_WITH_SITEKEY` чи тестовий ключ Turnstile `1x…`), `database_id` у `workers/waitlist/wrangler.toml` не є UUID (заглушка `REPLACE_WITH_DATABASE_ID`), `ALLOWED_ORIGINS` не дорівнює рівно `base_url` без кінцевої `/` (зокрема з `localhost` після перевірки наживо) або хост `action` не є власним доменом Worker (`routes` з `custom_domain = true`). Тоді задача публікації зупиняється, і на сайті лишається попередня опублікована версія. Перевірка PR цього не вимагає: гілка зелена й до кроків власника в Cloudflare.

- **Модуль.** `workers/waitlist/src/index.js` (ES-модуль без залежностей npm): `REFUSAL`, `normalizeEmail`, `normalizeVariant`, `allowedSources`, `normalizeSource`, `allowedOrigins`, `verifyTurnstile(token, ip, env)` (`POST https://challenges.cloudflare.com/turnstile/v0/siteverify`, `FormData`), `handle(request, env, deps)` з підмінними `deps.verify`, `deps.now`, `deps.log`, `retentionCutoff(now, months)`, `purge(env, now)` і `export default { fetch, scheduled }`. `wrangler.toml`: `ALLOWED_ORIGINS = "https://obscurawriter.com"`, `RETENTION_MONTHS`, `PRIVACY_EDITION`, `SOURCES` (`fb,fb_group,reddit,reddit_hub,reddit_wwai,reddit_lounge,reddit_bookai,reddit_ads,discord,drukarnia,arkush,ukrwriter,youtube,store_app,store_trial,rewrite`; `store_*` — посилання із Store-застосунку, теплий трафік), прив'язка D1 `DB` (`database_id` вписує власник після створення бази), маршрут `waitlist.obscurawriter.com` з `custom_domain = true`, `[triggers] crons`.
- **Тести.** `workers/waitlist/test/index.test.mjs` (`node --test`, фейкова D1 і фейкова перевірка Turnstile; назва кожного тесту починається з ID сценарію). `tests/test_waitlist_worker.py` один раз запускає Node з репортером junit і для кожного сценарію перевіряє, що його тести Node пройшли. Без Node тести падають, а не пропускаються. Там само перевіряється, що `PRIVACY_EDITION` дорівнює даті редакції `docs/site/uk/privacy.md` і що в `wrangler.toml` немає секрету.
- **Відомі обмеження.** Підтвердження адреси листом немає: на тарифі Free Cloudflare не надсилає листів довільним адресатам. Тому в списку можуть бути чужі чи помилкові адреси, а від ботів захищає лише Turnstile. Worker розгортає власник вручну (`wrangler deploy`), автодеплою з GitHub немає; кроки, SQL і перевірку наживо описує `docs/waitlist.md`. Лист про вихід платної версії власник надсилає сам, поза цим компонентом. Якщо Worker недоступний, сайт про це не дізнається: людина бачить повідомлення про помилку з адресою privacy@. Канал у `signup_counts` — це мітка посилання, а не перевірене джерело: перепощене посилання приносить людей під чужою міткою. Видалення адреси на запит лічильника не зменшує, а за дуже малих чисел агрегат не анонімний (власник бази може зіставити один запис із каналом за часом).

<a id="waitlist-001-s01"></a>
#### Scenario: WAITLIST-001-S01 — Нова адреса
- GIVEN форма з коректною адресою, `consent=yes`, `lang=en` і токеном, який Turnstile підтверджує для `obscurawriter.com`
- WHEN її надіслано з `Origin: https://obscurawriter.com`
- THEN у D1 записано адресу в нижньому регістрі, `en`, `PRIVACY_EDITION` і час UTC до секунди
- AND відповідь — `303` на `https://obscurawriter.com/en/paid.html#waitlist-ok` (без `lang=en` — на `…/paid.html#waitlist-ok`, з дозволеного `http://localhost:8000` — туди ж)
- AND IP клієнта передано в Turnstile, але не в D1.

<a id="waitlist-001-s02"></a>
#### Scenario: WAITLIST-001-S02 — Повторна адреса
- GIVEN адреса вже є в списку
- WHEN її надіслано ще раз, зокрема з іншим регістром чи пробілами по краях
- THEN рядок не змінюється (`ON CONFLICT(email) DO NOTHING`), а відповідь та сама `#waitlist-ok`.

<a id="waitlist-001-s03"></a>
#### Scenario: WAITLIST-001-S03 — Хибна адреса чи немає згоди
- GIVEN форма з порожньою адресою, адресою без `@`, з двома `@`, без крапки в домені, з порожньою частиною домену, з пробілом, табуляцією чи кирилицею, довшою за 254 символи, або без `consent=yes`
- WHEN її надіслано з дозволеного сайту
- THEN відповідь — `303` на `#waitlist-invalid`
- AND Turnstile і D1 не викликаються.

<a id="waitlist-001-s04"></a>
#### Scenario: WAITLIST-001-S04 — Turnstile не підтвердив
- GIVEN коректна форма
- WHEN токен порожній, `siteverify` повертає `success: false` або `hostname`, що не дорівнює хосту `Origin` (зокрема без `hostname`)
- THEN відповідь — `303` на `#waitlist-captcha`, а в D1 нічого не записано.

<a id="waitlist-001-s05"></a>
#### Scenario: WAITLIST-001-S05 — Сторонній запит
- GIVEN запит не `POST /`, без `Origin`, з `Origin: null`, `https://www.obscurawriter.com` чи іншим сайтом, з іншим `Content-Type` або з тілом понад 4096 байтів (із заголовком `Content-Length` чи без нього)
- WHEN він надходить до Worker
- THEN відповідь — відповідно `405`, `403`, `415` чи `413` без `Location`, з тілом `REFUSAL` (`text/plain; charset=utf-8`, обома мовами з privacy@obscurawriter.com)
- AND Turnstile і D1 не викликаються, а в `wrangler.toml` немає `TURNSTILE_SECRET`.

<a id="waitlist-001-s06"></a>
#### Scenario: WAITLIST-001-S06 — Збій і журнал
- GIVEN коректна форма
- WHEN `siteverify` кидає помилку мережі або D1 відмовляє
- THEN відповідь — `303` на `#waitlist-error`
- AND журнал містить стан і назву класу помилки, але не адресу й не токен; для інших результатів — лише `{state}` чи `{refused: <код>}`.

<a id="waitlist-001-s07"></a>
#### Scenario: WAITLIST-001-S07 — Форма на сайті
- GIVEN маніфест зі сторінкою `paid` з `"form": "waitlist"` і розділом `waitlist`
- WHEN сайт зібрано
- THEN форма на `action` розділу, віджет із його `sitekey`, скрипт Turnstile, поле `lang` мови сторінки, чотири блоки результатів, посилання на розділ списку очікування в `privacy.html` і `<noscript>` є лише на `paid` обома мовами, а решта сторінок побайтово ті самі, що й без `form`
- AND без розділу `waitlist`, з `action` не `https://`, з хибним `sitekey` чи іншим значенням `form` збірка відмовляє, а без якоря розділу в `privacy.md` будь-якою мовою падає `check_site.py`.

<a id="waitlist-001-s08"></a>
#### Scenario: WAITLIST-001-S08 — Перевірка наживо
- GIVEN Worker розгорнуто в акаунті власника з тимчасовим `http://localhost:8000` в `ALLOWED_ORIGINS`, віджет Turnstile дозволяє `localhost`
- WHEN форму надіслано з локальної збірки сайту: нова адреса, та сама великими літерами, адреса без `@`
- THEN сторінки показують відповідно `ok`, `ok` і `invalid` потрібною мовою, а в D1 один рядок на адресу в базі з юрисдикцією `eu`
- AND після перевірки `wrangler.toml` повернуто й Worker розгорнуто знову з `ALLOWED_ORIGINS` рівно `https://obscurawriter.com`.

<a id="waitlist-001-s10"></a>
#### Scenario: WAITLIST-001-S10 — Сайт не публікується з непрацюючою формою
- GIVEN маніфест зі сторінкою з `form` і `base_url` `https://obscurawriter.com/`
- WHEN `check_site.py --publish` запускає задача публікації
- THEN заглушка чи тестовий ключ `sitekey`, заглушка `database_id` або `ALLOWED_ORIGINS` з `localhost` дають по рядку проблеми й код 1, а збирання й публікація не починаються
- AND зі справжнім ключем `0x…`, UUID бази й `ALLOWED_ORIGINS = "https://obscurawriter.com"` команда друкує «Сайт готовий до публікації.» і повертає 0
- AND у workflow цей крок стоїть у задачі `deploy` раніше за `build_site.py`.

<a id="waitlist-001-s09"></a>
#### Scenario: WAITLIST-001-S09 — Щоденне видалення
- GIVEN `RETENTION_MONTHS = "24"` і запуск за розкладом `2028-11-16T03:17:00Z`
- WHEN спрацьовує Cron Trigger
- THEN Worker видаляє рядки з `created_at < 2026-11-16T03:17:00Z` і пише в журнал кількість видалених
- AND запуск `2028-02-29T03:17:00Z` має межу `2026-02-28T03:17:00Z`, а не `2026-03-01`
- AND з `RETENTION_MONTHS` порожнім, нечисловим, дробовим, нулем чи від'ємним нічого не видаляється, а журнал містить `{purge: 'invalid RETENTION_MONTHS'}`.

<a id="waitlist-001-s11"></a>
#### Scenario: WAITLIST-001-S11 — Варіант ціни
- GIVEN коректна форма з полем `variant`
- WHEN `variant` дорівнює `low` чи `high`
- THEN рядок у D1 має цей варіант
- AND за порожнього, відсутнього чи іншого значення (`LOW`, `mid`, `low ` з пробілом) рядок має `NULL`
- AND повторна адреса з іншим варіантом лишає перший варіант, а міграція наявної бази дає старим рядкам `NULL` і відкидає чужі значення.

<a id="waitlist-001-s12"></a>
#### Scenario: WAITLIST-001-S12 — Лічильник за каналом
- GIVEN `SOURCES` у `wrangler.toml` і коректна форма з `source` і `variant`
- WHEN адресу записано вперше
- THEN `signup_counts` для `(source, variant, lang)` збільшується на 1, причому ` Reddit ` рахується як `reddit`, значення поза списком (чи будь-яке без `SOURCES`) — як `other`, порожнє — як `none`, а форма без нових полів — як `none | none`
- AND повторна адреса не змінює лічильника
- AND збій лічильника дає `ok`, рядок записано, а журнал — `{state: 'ok', count: <клас>}` без адреси й каналу.

<a id="waitlist-001-s13"></a>
#### Scenario: WAITLIST-001-S13 — Повтор після помилки зберігає канал
- GIVEN форма з `source=reddit` і `lang=en`
- WHEN вона дає `invalid`, `captcha` чи `error`
- THEN відповідь — `303` на `https://obscurawriter.com/en/paid.html?utm_source=reddit#waitlist-<стан>`
- AND `ok` і канал `none` дають адресу без рядка запиту, невідомий канал (зокрема `a@b.c<script>`) — `?utm_source=other`, а `variant` в адресі не з'являється за жодного стану.

<a id="waitlist-001-s16"></a>
#### Scenario: WAITLIST-001-S16 — Лічильник на живому D1
- GIVEN міграцію `2026-12-ab-test.sql` виконано, Worker розгорнуто
- WHEN з живої сторінки записано нову адресу, а потім ту саму великими літерами
- THEN лічильник `none | none | uk` зростає рівно на 1 після першої відправки й не змінюється після другої, а рядок адреси має `variant` `NULL`
- AND після перевірки тестову адресу видалено, а лічильник зменшено на 1 (справжні записи в ньому лишаються).

<a id="waitlist-001-s17"></a>
#### Scenario: WAITLIST-001-S17 — Одна ціна на сайті
- GIVEN маніфест зі сторінкою з `form` і розділом `price` (`$19` / `$39`)
- WHEN сайт зібрано
- THEN на `paid` обома мовами перед формою рівно один рядок ціни мови сторінки, а поля `variant`, блоків `data-price` і `price-test.js` немає ні в сторінках, ні в збірці
- AND без розділу рядка ціни немає, а решта сторінки та сама
- AND хибний `price` (не об'єкт, без мови, порожня ціна, без цифри, з `<`, довша за 16 символів, без сторінки з `form`) і будь-який `price_test` зупиняють збірку.

<a id="waitlist-001-s18"></a>
#### Scenario: WAITLIST-001-S18 — Мітка посилання у формі
- GIVEN сторінка з `form`
- WHEN сайт зібрано і форму надіслано зі сторінки з `?utm_source=store_app`
- THEN у формі рівно одне порожнє приховане поле `source`, `waitlist.js` підключено лише на `paid` обома мовами й скопійовано в корінь збірки (без сторінки з `form` файлу немає)
- AND скрипт пише мітку в `source` лише на `submit`, мітку з поточної адреси, до 32 символів; без мітки поле порожнє; без форми чи поля скрипт нічого не підключає; у сторінці без сховищ і мережі він працює.

<a id="waitlist-001-s19"></a>
#### Scenario: WAITLIST-001-S19 — Посилання на анкету
- GIVEN маніфест зі сторінкою з `form` і розділом `survey`
- WHEN сайт зібрано
- THEN адреса мови стоїть рівно один раз — у блоці `#waitlist-ok`, з `target="_blank" rel="noopener noreferrer"`
- AND сторінка мови без адреси побайтово та сама, що без розділу
- AND адреса з `?` (зокрема `?usp=sharing` і порожнім `?`) чи `#`, не `https://`, з пробілом, без хоста, з userinfo, не рядок, розділ не об'єкт чи з чужою мовою, розділ без сторінки з `form` зупиняють збірку.

<a id="waitlist-001-s20"></a>
#### Scenario: WAITLIST-001-S20 — Мітки Store-застосунку
- GIVEN видання `store` з `waitlist_url` `https://obscurawriter.com/paid.html?utm_source=store_app`
- WHEN інтерфейс читає `/api/app-info`, а автор після використаної проби бачить підказку у вікні чи в чаті
- THEN `waitlist_trial_url` — та сама адреса з `utm_source=store_trial` (рівно одна мітка; інші параметри й фрагмент збережено; порожня адреса — порожня), і підказка після використаної проби веде на неї
- AND шапка й підказки за іншого стану проби ведуть на `waitlist_url`, а міст зі старішим Obscura без поля — теж на `waitlist_url`
- AND `store-build.yml` і `docs/packaging.md` передають `--waitlist-url` з `utm_source=store_app`.

<a id="waitlist-001-s21"></a>
#### Scenario: WAITLIST-001-S21 — Одна ціна й мітка Store наживо
- GIVEN PR з одною ціною злито, сайт опубліковано, Worker розгорнуто з новими `SOURCES` і `PRIVACY_EDITION`
- WHEN власник відкриває `https://obscurawriter.com/en/paid.html` і `https://obscurawriter.com/paid.html`, кілька разів перезавантажуючи, і записує тестову адресу з `https://obscurawriter.com/en/paid.html?utm_source=store_app`
- THEN обидві сторінки щоразу показують ту саму ціну мови ($39 / $19) з позначкою «може змінитися до релізу», а серед мережевих запитів немає `price-test.js`
- AND лічильник `store_app | none | en` зростає рівно на 1, а рядок адреси має `variant` `NULL` і нову `privacy_edition`
- AND після перевірки тестову адресу видалено, а лічильник зменшено на 1.

