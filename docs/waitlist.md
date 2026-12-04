# Список очікування платної версії: розгортання

Розробницький документ для власника проєкту (WAITLIST-001 у [SPEC.MD](../SPEC.MD#waitlist-001)). Форма на сторінці сайту «Платна версія» надсилає адресу Cloudflare Worker'у `workers/waitlist/`, той перевіряє Turnstile і пише рядок у базу D1. Розгортає Worker власник у своєму акаунті Cloudflare. Автодеплою з GitHub немає.

## Що потрібно

- Акаунт Cloudflare, у якому є зона `obscurawriter.com`, і Node.js (команди нижче запускають `npx wrangler`).
- Усе вкладається в тариф Free: Workers (100 000 запитів на день), D1, Turnstile, один Cron Trigger. Якщо панель Cloudflare на будь-якому кроці просить оплату чи перехід на платний тариф, зупиніться й напишіть у PR (див. «Якщо власний домен попросить оплату»).

## Кроки власника

Усі команди — з теки `workers/waitlist`.

1. `npx wrangler login` — вхід у браузері.
2. `npx wrangler d1 create obscura-waitlist --jurisdiction=eu`. У відповіді буде `database_id`. Юрисдикцію пізніше змінити не можна, лише створити нову базу.
3. Впишіть цей `database_id` у `wrangler.toml` (замість `REPLACE_WITH_DATABASE_ID`): wrangler бере id бази звідти, і з заглушкою наступна команда падає з `Invalid uuid`. Потім `npx wrangler d1 execute obscura-waitlist --remote --file schema.sql` — таблиця `waitlist`.
4. Панель Cloudflare → Turnstile → **Add widget**: режим **Managed**, хости `obscurawriter.com` і `localhost`. Панель покаже публічний ключ (Site Key, починається з `0x`) і секрет (Secret Key).
5. `database_id` і публічний ключ — не секрети: напишіть їх у PR або закомітьте в `wrangler.toml` (`database_id`) і `docs/site/site.json` (`waitlist.sitekey`). Секрет нікуди не пишіть, крім наступного кроку.
6. `npx wrangler secret put TURNSTILE_SECRET` і вставте секрет у запит wrangler.
7. `npx wrangler deploy` з гілки PR, а не з `main`: `PRIVACY_EDITION` у `wrangler.toml` має збігатися з редакцією «Приватності», яку покаже сайт. Розгортання саме прив'язує піддомен `waitlist.obscurawriter.com` (із сертифікатом) і щоденне видалення старих записів. Розклад cron Cloudflare приймає лише в акаунті з піддоменом `workers.dev`: якщо `deploy` пише `You need a workers.dev subdomain` (code 10063), відкрийте в панелі Cloudflare розділ **Workers & Pages** — перший візит безкоштовно створить піддомен — і повторіть `npx wrangler deploy`.

Поки ключ віджета чи `database_id` у репозиторії — заглушки, workflow сайту не публікує сайт після злиття (`check_site.py --publish`), тож мертвої форми на `obscurawriter.com` не буде.

## Перевірка наживо до злиття

Процедура — [перевірка наживо](verification/manual.md#waitlist-live): тимчасовий `localhost` у Worker, локальна збірка сайту, записи й рядок у D1, потім повернення `wrangler.toml` і повторне розгортання.

## Після злиття

- Ту саму перевірку повторіть на `https://obscurawriter.com/paid.html` і `https://obscurawriter.com/en/paid.html`, видаліть тестові рядки.
- Приберіть хост `localhost` з віджета Turnstile.

## SQL

Запити — у консолі D1 (панель → D1 → `obscura-waitlist` → Console) або `npx wrangler d1 execute obscura-waitlist --remote --command "<запит>"`.

- Скільки записів від дати (поріг «50 за 90 днів»): `SELECT COUNT(*) FROM waitlist WHERE created_at >= '2026-12-01T00:00:00Z';`
- Вивантаження для листа: `SELECT email, lang FROM waitlist ORDER BY created_at;`
- Видалення на запит (адреса в нижньому регістрі): `DELETE FROM waitlist WHERE email = 'name@example.com';`
- Після листа про вихід платної версії: `DELETE FROM waitlist;`

Лист про вихід надсилає власник сам, один раз: прихованою копією зі своєї пошти або через сервіс розсилки на свій вибір, з поясненням, як відписатися.

## A/B-тест ціни (#408)

Дизайн — `docs/superpowers/specs/2026-12/2026-12-04-paid-price-ab-test-design.md` (WAITLIST-001-S11…S16 у [SPEC.MD](../SPEC.MD#waitlist-001)). Сторінка «Платна версія» з розділом `price_test` маніфесту показує одну з двох запланованих цін і надсилає її (`variant`: `low`/`high`) разом із міткою посилання (`source` з `utm_source`). Worker зберігає варіант із записом і веде загальний лічильник `signup_counts` за міткою, варіантом і мовою — без адрес і дат. Записи, зроблені до сторінки з цінами, мають `variant` `NULL` і канал `none`.

### Оновлення наявної бази

Усі команди — з теки `workers/waitlist`, після злиття PR Worker у `main`:

1. **Спершу міграція:** `npx wrangler d1 execute obscura-waitlist --remote --file migrations/2026-12-ab-test.sql`. Вона додає колонку `variant` і таблицю `signup_counts`. Команда разова: повторний запуск падає з `duplicate column name: variant` і нічого не змінює.
2. **Потім** `npx wrangler deploy` з `main`. Новий код до міграції писав би в неіснуючу колонку, і кожен запис давав би `#waitlist-error`.
3. Перевірка лічильника на живій базі — [процедура](verification/manual.md#waitlist-counts).

### Мітки посилань

`SOURCES` у `wrangler.toml`: `fb` (лише твій особистий профіль), `fb_group` (групи авторів у Facebook), `reddit`, `reddit_ads`, `discord`, `drukarnia`, `arkush`, `ukrwriter`, `youtube`. Мітка поза списком рахується як `other`, перехід без мітки (Store, пошук, пряме посилання) — як `none`. Нову мітку додай у `wrangler.toml` і розгорни Worker **до** першого посту з нею. Посилання: `https://obscurawriter.com/en/paid.html?utm_source=<мітка>` (англійська сторінка) і `https://obscurawriter.com/paid.html?utm_source=<мітка>` (українська).

### Перехід на сторінку з цінами

Редакція «Приватності» змінюється разом зі сторінкою, а `privacy_edition` у записі — це редакція, з якою людина погодилася. Тому Worker з новою `PRIVACY_EDITION` не розгортається раніше, ніж сайт її показав.

1. **До злиття PR сайту** — [перевірка наживо](verification/manual.md#waitlist-price-live) проти Worker з `main`, у якого ще стара дата редакції.
2. **Після злиття** дочекатися, поки workflow `site` опублікує сайт (вкладка Actions), і одразу з `main` виконати `npx wrangler deploy` (нова `PRIVACY_EDITION`).
3. Записи, що прийшли між публікацією й розгортанням, отримали стару дату. Їх точно видно, бо `variant` заповнює лише нова сторінка: `UPDATE waitlist SET privacy_edition = '<нова>' WHERE variant IS NOT NULL AND privacy_edition = '<стара>';` (дати — `PRIVACY_EDITION` до й після, у форматі `YYYY-MM-DD`).
4. Далі — «Старт тесту».

### Старт тесту

Після злиття PR сайту й перевірки на `obscurawriter.com`: видали свої тестові адреси, обнули лічильник `DELETE FROM signup_counts;` і запиши дату старту (UTC) у журнал виконання. Рядки тесту — `created_at >= '<старт>' AND variant IS NOT NULL`.

### Щотижня (контроль, не рішення)

- `SELECT source, variant, lang, n FROM signup_counts ORDER BY source, variant, lang;`
- Звірка: `SELECT (SELECT SUM(n) FROM signup_counts) AS counted, (SELECT COUNT(*) FROM waitlist WHERE created_at >= '<старт>') AS rows;` — розбіжність означає збій лічильника (журнал Worker: `{state: 'ok', count: …}`) або видалення адреси на запит.

Висновок про ціну до кінця тесту не роблять: проміжні числа — лише перевірка, що форма працює.

### Зупинка й підсумок

Тест закінчується через 6 тижнів від старту або на 100 рядках тесту, що настане раніше.

- Основний: `SELECT variant, COUNT(*) FROM waitlist WHERE created_at >= '<старт>' AND variant IS NOT NULL GROUP BY variant;` і точний двосторонній біноміальний тест (обидві мови разом):

  ```python
  from math import comb
  def p_two_sided(low, high):
      n = low + high
      pk = comb(n, low) / 2**n
      return sum(comb(n, i) / 2**n for i in range(n + 1) if comb(n, i) / 2**n <= pk * (1 + 1e-9))
  ```

  `p_two_sided(21, 9)` ≈ 0,043: за 30 записів різниця помітна лише від 21 : 9. За меншої вибірки висновок записують лише за напрямком.
- Без `fb` і без `reddit_ads` — **лише з лічильника**: сума `n` за варіантом по всіх каналах, крім виключених. Лічильник не зменшується при видаленні адреси, тож не віднімай його від рядків.
- Описово: кожна мова окремо, записи за каналом, вартість запису з реклами = витрата / `n` каналу `reddit_ads`.

Після підсумку ціну зі сторінки прибирає окрема зміна сайту. Таблиця `signup_counts` лишається (Worker і далі в неї пише); видаляти її — лише разом зі зміною Worker без лічильника.

## Якщо власний домен попросить оплату

Приберіть розділ `[[routes]]` з `wrangler.toml` і розгорніть Worker: він буде на `https://obscura-waitlist.<ваш піддомен>.workers.dev/`. Цю адресу треба вписати в `waitlist.action` маніфесту сайту, а правило `check_site.py --publish` про власний домен — змінити окремою зміною репозиторію. Напишіть про це в PR, і зміну зробить розробник.
