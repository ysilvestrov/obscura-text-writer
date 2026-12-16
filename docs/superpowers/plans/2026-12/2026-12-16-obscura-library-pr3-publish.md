# Бібліотека Obscura, PR 3 — публікація з Obscura: план реалізації

> **Для агентних виконавців:** ОБОВ'ЯЗКОВИЙ ПІДСКІЛ: superpowers:subagent-driven-development (рекомендовано) або superpowers:executing-plans. Кроки позначено чекбоксами (`- [ ]`).

**Мета:** на сторінці публікації Obscura з'являються кнопки «Опублікувати в бібліотеці» й «Зняти з бібліотеки». Кнопка публікації перевіряє картку, збирає пакет з одного знімка твору й надсилає його на obscurabooks.com. Після успіху сторінка показує посилання на книжку.

**Архітектура:** новий пакет `src/storygen/library/` складається з чотирьох модулів:
- `connection.py` — адреса бібліотеки й токен;
- `package.py` — збирання маніфесту й файлів;
- `client.py` — HTTP через `httpx`;
- `service.py` — перевірки, надсилання, запис стану.

Маршрути лежать у `src/storygen/web/routes_library.py`, інтерфейс — блок «Бібліотека» на сторінці публікації. Стан публікації кожного твору зберігається окремим записом `app_settings['library:<story_id>']`, а не в картці. Так картка не отримує нової ревізії від кожного надсилання й не конфліктує з правками автора.

**Стек:** Python 3.12, FastAPI, pydantic, `httpx` (уже в залежностях), наявні експортери EPUB/PDF, pytest. Нових залежностей немає.

**Спека:** `docs/superpowers/specs/2026-12/2026-12-16-obscura-library-design.md`, «Частина 3». Контракт сервера — `spec.md` у `ysilvestrov/obscura-library`, розділи `PUBLISH-001` і `PUBLISH-002`; сервер уже розгорнуто на obscurabooks.com (реліз `2b53eed`).

**Нарізка:** це останній PR зміни; PR 1, 2а і 2б злито. PR має бути один: публікація без інтерфейсу нічого не дає автору, а інтерфейс без пакета нічого не надсилає.

**Виконання:** subagent-driven. Задачі 1 і 2 незалежні, 3 стоїть на 1 і 2, 4 — на 3, 5 — на всіх.

**Робоче місце:** worktree від `origin/main` у `.claude/worktrees/library-publish`, гілка `claude/library-publish`. PR проти `main`. Окремого issue для бібліотеки немає, тож `Closes` не потрібен.

## Глобальні обмеження

- **Контракт сервера (PUBLISH-001):**
  - `PUT <url>/api/books/{edition_id}`, `multipart/form-data`, `Authorization: Bearer <token>`;
  - частини форми: `manifest` (файлова частина `application/json`, байти рівно ті, з яких рахується `package_sha256`), `epub`, `pdf`, `cover`;
  - відповідь — `{url, updated_at, package_sha256}`: 201 для нової книжки, 200 для заміни чи повтору.
- **Коди помилок і повідомлення українською.** Код статусу відповіді для кожного випадку (§ «Помилки» нижче):
  - 400 `edition_id` / `manifest` (з `issues`) — «Бібліотека відхилила пакет: …» з першими трьома `issues` (шлях і повідомлення);
  - 401 — «Бібліотека не прийняла токен. Перевірте токен публікації.»;
  - 413 — «Твір завеликий для бібліотеки (понад 32 МБ).»;
  - 422 — «Файл пакета не збігся з маніфестом (<field>). Спробуйте ще раз.»;
  - 429 — «Забагато запитів до бібліотеки. Спробуйте через <N> с.» з `Retry-After`;
  - 5xx — «Бібліотека відповіла помилкою (<код>). Спробуйте пізніше.»;
  - мережа чи таймаут — «Бібліотека недоступна. Перевірте з'єднання.».
- **Зняття (PUBLISH-002):** `DELETE <url>/api/books/{edition_id}` — 204, а 404 означає «книжки вже немає». Обидва випадки — успіх для автора, і запис стану видаляється.
- **Токен:**
  - зберігається через `providers/secrets.py` під назвою `OBSCURA_LIBRARY_TOKEN` (змінна середовища має перевагу, як для ключів провайдерів, SECURITY-002);
  - ніколи не повертається в інтерфейс, не логується, не потрапляє в повідомлення помилок і в дані твору;
  - текст помилки `httpx` перед показом проходить наявне редагування секретів, якщо воно є, інакше замінюється на загальне повідомлення.
- **Адреса бібліотеки:**
  - `app_settings['library']` = `{url}`, типово `https://obscurabooks.com`;
  - приймається `https://` з хостом або, для розробки, `http://127.0.0.1:<port>` чи `http://localhost:<port>`;
  - кінцевий `/` обрізається.
- **Пакет:**
  - не містить внутрішніх ID твору чи сцен, ID версій, назв моделей, плану й ідеї;
  - маніфест — рівно ключі схеми сервера; необов'язкові поля без значення не надсилаються взагалі (не `null`);
  - `edition_id` — той самий, що в експорті (`uuid5(EDITION_NAMESPACE, story_id)`).
- **Перевірки до надсилання** (кожна з повідомленням, усі одразу списком):
  - рейтинг твору задано (`age_rating` експорту не `None`);
  - є назва (ефективна), хоча б один автор-підпис, анотація й обкладинка;
  - анотація не довша за 5000 символів;
  - мова картки відповідає `^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,4})?$`;
  - вибрано `ai_involvement`;
  - кожна активна сцена має прозу (застаріла чи неперевірена проза допустима);
  - для 16+ і 18+ — галочка «обкладинка й анотація без вікових обмежень»;
  - для 18+ — ще й галочка «твір не присвячено еротиці»;
  - задано токен.
- **Стан публікації:** `app_settings['library:<story_id>']` = `{url, published_at, updated_at, package_sha256, age_rating}`, пишеться лише після успішної відповіді. При цьому `package_sha256` відповіді має дорівнювати локальному. Якщо не дорівнює, це помилка «Бібліотека повернула інший відбиток пакета», і стан не змінюється.
- **MCP-інструментів для бібліотеки немає** (рішення спеки).
- **Інтерфейс** — українською й англійською, через наявну i18n сторінки; вигляд — за `DESIGN.md`.

## Фокус рев'ю

1. **Відбиток пакета.** `package_sha256` рахується з тих самих байтів, які йдуть частиною `manifest`. Переведення рядків у JSON не змінюються при надсиланні. Тест — у задачі 3: байти, отримані підставним транспортом, мають sha256, що дорівнює записаному в стан.
2. **Нічого внутрішнього назовні.** Маніфест реального твору з двома частинами, жирним і курсивом має рівно очікувану множину ключів; у його JSON немає `story_id`, ID сцен і версій чи назви моделі. Тест — у задачі 2.
3. **Токен не витікає.** Помилка мережі, 401 і 500 повертають повідомлення без значення токена; лог-рядки публікації без нього; `GET` стану не містить токена. Тест — у задачах 3 і 4.
4. **Невдача не псує стан.** Помилка мережі, 4xx, 5xx чи інший відбиток лишають попередній запис `library:<story_id>` без змін. Тест — у задачі 4.
5. **Ворота віку в Obscura.** Для 18+ без обох галочок і для 16+ без першої публікація не стартує й нічого не надсилає (підставний транспорт не отримує жодного запиту). Тест — у задачі 4.

---

## Структура файлів

```
src/storygen/library/__init__.py
src/storygen/library/connection.py   адреса (app_settings['library']), назва токена, перевірка адреси
src/storygen/library/package.py      preflight(snapshot/book) → issues; build_package(repo, story_id) → Package
src/storygen/library/client.py       LibraryClient.publish / unpublish; LibraryError з повідомленням
src/storygen/library/service.py      library_state, publish_story, unpublish_story
src/storygen/web/routes_library.py   /api/library/connection, /api/stories/{id}/library
src/storygen/web/static/library.js   блок «Бібліотека» на сторінці публікації
docs/spec-sections/LIBRARY-PUBLISH.md, рядок у змісті SPEC.MD, traceability
docs/site/uk/library.md, docs/site/en/library.md (за правилами сайту документації)
tests/library/*.py, tests/web/test_routes_library.py (за наявною структурою tests/)
```

---

### Задача 1: Підключення до бібліотеки

**Файли:**
- Створити: `src/storygen/library/__init__.py`, `src/storygen/library/connection.py`
- Тести: `tests/library/test_connection.py`

**Інтерфейси:**
- `TOKEN_NAME = 'OBSCURA_LIBRARY_TOKEN'`, `DEFAULT_URL = 'https://obscurabooks.com'`.
- `normalize_url(value: str) -> str`:
  - обрізає пробіли й кінцеві `/`;
  - приймає `https://<host>[:port]` без шляху, запиту й фрагмента;
  - для розробки приймає також `http://127.0.0.1:<port>` і `http://localhost:<port>`;
  - інше — `ValueError('Адреса бібліотеки має бути https://… без шляху')`.
- `get_url(repo) -> str` — значення з `app_settings['library']` або `DEFAULT_URL`.
- `set_url(repo, value: str) -> str` — нормалізує й зберігає `{url}`; порожній рядок повертає до типового (видаляє запис).
- Токен читається лише через `secrets.resolve_key(TOKEN_NAME)`; модуль не має функції, що повертає токен назовні, крім клієнта задачі 3.

- [ ] **Крок 1: напиши тести, що падають.**
  - `normalize_url(' https://obscurabooks.com/ ')` дає `'https://obscurabooks.com'`; `'http://127.0.0.1:8789'` лишається як є.
  - Відкидаються `'http://obscurabooks.com'`, `'https://obscurabooks.com/x'`, `'https://obscurabooks.com?a=1'`, `'ftp://x'`, `''` для `normalize_url`, `'https://'`.
  - `get_url` без запису дає `DEFAULT_URL`; після `set_url(repo, 'https://lib.example')` — `'https://lib.example'`; після `set_url(repo, '')` — знову `DEFAULT_URL`.
- [ ] **Крок 2:** тести падають.
- [ ] **Крок 3:** реалізація.
- [ ] **Крок 4:** гейт з `detent.json` (`python scripts/check_docs.py && python -m pytest -q`) зелений.
- [ ] **Крок 5: коміт.** `feat(library): адреса бібліотеки й назва токена публікації`

---

### Задача 2: Пакет публікації

**Файли:**
- Створити: `src/storygen/library/package.py`
- Тести: `tests/library/test_package.py`

**Інтерфейси:**
- `@dataclass(frozen=True) class Package: edition_id: str; manifest: bytes; epub: bytes; pdf: bytes; cover: bytes; cover_mime: str; age_rating: str; title: str`, плюс властивість `package_sha256` = sha256(`manifest`).
- `@dataclass(frozen=True) class Confirmations: age_neutral_cover: bool = False; not_erotica: bool = False`.
- `preflight(repo, story_id, confirmations, *, token_present: bool) -> list[str]` — повідомлення з глобальних обмежень у тому порядку, як там перелічено; порожній список означає, що все гаразд. Рейтинг, автори й сцени береться з того самого `capture`, що й пакет.
- `build_package(repo, story_id) -> Package`:
  - один `capture(repo, story_id, 'epub', allow_incomplete=True)`;
  - EPUB і PDF рендеряться з цього самого `Book` (`publication.epub.render`, `publication.pdf.render`).
- Маніфест:
  ```
  {schema: 1, title, language, annotation,
   authors: [{display_name}],
   genres: [{code, label_uk, label_en}],
   age_rating, ai_involvement,
   cycle_title?, cycle_number?,
   word_count,
   parts: [{title?, sections: [{title, paragraphs: [[{text, bold?, italic?}]]}]}],
   files: {epub: {sha256, size}, pdf: {…}, cover: {…}}}
  ```
  - `cycle_*` — після `series_cycle`; порожня назва циклу означає, що обох ключів немає;
  - підписи жанрів — з `genre_catalog('uk')` і `genre_catalog('en')`;
  - `word_count` — сума `entry['word_count']`, як у маніфесті експорту;
  - частини йдуть за `Book.parts`/`Chapter.part_index`; книжка без структури має одну частину без ключа `title`;
  - абзаци — з `publication.markup.chapter_paragraphs`; порожні абзаци (`()`) пропускаються;
  - `bold`/`italic` записуються лише зі значенням `true`.
- Серіалізація: `json.dumps(manifest, ensure_ascii=False, separators=(',', ':')).encode('utf-8')`.

- [ ] **Крок 1: напиши тести, що падають.** Фікстура — твір із двома частинами (друга — «Частина друга»), трьома сценами, автором, жанром, анотацією, обкладинкою PNG, рейтингом 0+ і `ai_involvement='assisted'`. Тексти записані в тесті.
  - **(Фокус 2)** `json.loads(package.manifest)` дорівнює словнику, записаному в тесті повністю: усі ключі, назви частин і абзаци з ранами, наприклад `[{'text':'Він '},{'text':'біг','bold':True},{'text':'.'}]`. `sha256` і `size` — з байтів, обчислених у тесті `hashlib` від `package.epub`, `package.pdf` і `package.cover` (це не повтор логіки маніфесту). У байтах маніфесту немає `story_id` фікстури, ID сцен і версій.
  - Книжка без структури має `parts == [{'sections': [...]}]` без ключа `title`.
  - Твір без циклу не має ключів `cycle_title` і `cycle_number`. Твір у серії «Відьми» з номером 2 має `cycle_title='Відьми'` і `cycle_number=2`.
  - `package.edition_id` дорівнює `edition_id` маніфесту експорту EPUB того самого твору: тест запускає `export_story` і читає його маніфест.
  - `preflight` порожньої картки повертає точний список повідомлень у визначеному порядку.
  - `preflight` твору 18+ з `Confirmations(age_neutral_cover=True)` повертає рівно одне повідомлення — про еротику; твору 16+ без галочок — рівно одне, про обкладинку.
  - Сцена без прози дає повідомлення «Сцена «<назва>» ще без прози». Застаріла проза повідомлення не дає.
  - Анотація з 5001 символу дає повідомлення про ліміт, а мова `en-Latn-US` — про мовний тег.
- [ ] **Крок 2:** тести падають.
- [ ] **Крок 3:** реалізація.
- [ ] **Крок 4:** гейт зелений.
- [ ] **Крок 5: коміт.** `feat(library): пакет публікації з одного знімка твору`

---

### Задача 3: Клієнт бібліотеки

**Файли:**
- Створити: `src/storygen/library/client.py`
- Тести: `tests/library/test_client.py`

**Інтерфейси:**
- `class LibraryError(Exception)` — `message` (український текст з глобальних обмежень), `status: int | None`, `retry_after: int | None`.
- `@dataclass(frozen=True) class Published: url: str; updated_at: str; package_sha256: str; created: bool`.
- `class LibraryClient(base_url: str, token: str, *, transport: httpx.BaseTransport | None = None, timeout: float = 120.0)`:
  - `publish(package) -> Published`. Частини multipart:
    - `('manifest', ('manifest.json', package.manifest, 'application/json'))`;
    - `('epub', ('book.epub', …, 'application/epub+zip'))`;
    - `('pdf', ('book.pdf', …, 'application/pdf'))`;
    - `('cover', ('cover.<png|jpg>', …, package.cover_mime))`.
  - `unpublish(edition_id) -> bool` — `True` для 204, `False` для 404.
  - Будь-яка інша відповідь чи виняток `httpx` дає `LibraryError`. Текст винятку `httpx` у повідомлення не потрапляє.
- Відповідь 200/201 без потрібних ключів дає `LibraryError('Бібліотека повернула неочікувану відповідь')`.

- [ ] **Крок 1: напиши тести, що падають.** Транспорт — `httpx.MockTransport`.
  - **(Фокус 1)** Транспорт записує запит. Частина `manifest` має рівно байти `package.manifest`, тип `application/json` і sha256, що дорівнює `package.package_sha256`. Заголовок — `Authorization: Bearer <токен фікстури>`, метод і шлях — `PUT /api/books/<edition_id>`.
  - 201 і 200 дають `Published(created=True/False)` з полями відповіді.
  - Таблиця (через `pytest.mark.parametrize`): для 400 з `issues`, 401, 413, 422, 429 з `Retry-After: 7`, 503 і `httpx.ConnectError` — точне повідомлення й `retry_after` (7 лише для 429).
  - **(Фокус 3)** Жодне повідомлення з цієї таблиці не містить токена фікстури. Для `ConnectError` з токеном у тексті винятку це перевірено окремо.
  - `unpublish` дає `True` на 204 і `False` на 404; 401 — `LibraryError`.
- [ ] **Крок 2:** тести падають.
- [ ] **Крок 3:** реалізація.
- [ ] **Крок 4:** гейт зелений.
- [ ] **Крок 5: коміт.** `feat(library): клієнт публікації й зняття`

---

### Задача 4: Сервіс і маршрути

**Файли:**
- Створити: `src/storygen/library/service.py`, `src/storygen/web/routes_library.py`
- Змінити: реєстрація роутера в `src/storygen/web/app.py`
- Тести: `tests/library/test_service.py`, `tests/web/test_routes_library.py`

**Інтерфейси:**
- `library_state(repo, story_id) -> dict` — `{connection: {url, token: {source, stored, store_available}}, published: {url, published_at, updated_at, package_sha256, age_rating} | None, age_rating, issues}`. `age_rating` — поточний рейтинг експорту (від нього залежить, які галочки показати), `issues` — `preflight` без галочок. Токена в стані немає.
- `publish_story(repo, story_id, confirmations, *, client_factory=LibraryClient) -> dict`:
  - `preflight`; якщо є повідомлення — `ValueError` з ними (маршрут повертає 422 `{issues}`);
  - потім `build_package`, `client.publish`, звірка `package_sha256`, запис стану;
  - `published_at` — з першої публікації (зберігається при повторних), `updated_at` — з відповіді.
- `unpublish_story(repo, story_id, *, client_factory=LibraryClient) -> None` видаляє запис стану після 204/404. Без запису стану все одно надсилає `DELETE`: книжка могла лишитися з іншого комп'ютера.
- Маршрути:
  - `GET /api/library/connection` → `{url, token: {...}}`; `PUT /api/library/connection {url}` → те саме або 400 з повідомленням адреси;
  - токен ставиться й видаляється через наявні `/api/provider-keys/OBSCURA_LIBRARY_TOKEN`;
  - `GET /api/stories/{id}/library` → `library_state`;
  - `POST /api/stories/{id}/library {age_neutral_cover, not_erotica}` → стан після публікації; 422 `{issues}`; `LibraryError` → 502 `{error: message, retry_after}`;
  - `DELETE /api/stories/{id}/library` → стан; `LibraryError` → 502.
- Лог: `library_publish` / `library_unpublish` з `story_id`, `status`, `package_sha256`; без токена й тіла.

- [ ] **Крок 1: напиши тести, що падають.** Клієнт підставляється через `client_factory` з `MockTransport`; секрети — через `secrets.set_backend` з пам'яттю.
  - Успіх: `published.url` дорівнює URL з відповіді, а запис `app_settings['library:<id>']` — значенню, записаному в тесті. Повторна публікація зберігає `published_at` і оновлює `updated_at`.
  - **(Фокус 4)** Є попередній запис. Помилка мережі, 401, 503 і відповідь з іншим `package_sha256` лишають його байт у байт тим самим (параметризований тест).
  - **(Фокус 5)** 18+ без `not_erotica` дає 422 з точним повідомленням, а транспорт не отримав жодного запиту. Те саме для 16+ без `age_neutral_cover`.
  - Без токена — 422 з повідомленням «Задайте токен публікації».
  - **(Фокус 3)** `GET /api/stories/{id}/library` і `GET /api/library/connection` не містять значення токена; лог-рядки під час публікації й 401 — теж (`caplog`).
  - `DELETE` для 204 і для 404 прибирає запис і повертає `published: None`; 401 дає 502, і запис лишається.
  - `PUT /api/library/connection` з `http://example.com` дає 400 з повідомленням з задачі 1.
- [ ] **Крок 2:** тести падають.
- [ ] **Крок 3:** реалізація.
- [ ] **Крок 4:** гейт зелений.
- [ ] **Крок 5: коміт.** `feat(library): публікація й зняття з бібліотеки через API Obscura`

---

### Задача 5: Інтерфейс, спека й документація

**Файли:**
- Створити: `src/storygen/web/static/library.js`, `docs/spec-sections/LIBRARY-PUBLISH.md`, сторінки сайту документації uk/en про бібліотеку
- Змінити:
  - `src/storygen/web/templates/publication.html` і `src/storygen/web/static/publication.js` — місце для блоку;
  - словники i18n сторінки;
  - `SPEC.MD` — рядок у змісті групи публікації й traceability;
  - `docs/spec-sections/R16-META.md` — посилання на LIBRARY-PUBLISH;
  - `PLAN.md` — рядок O-11;
  - `docs/site/*/publication.md` — посилання на нову сторінку.
- Тести: тест JS за наявним зразком тестів статичних модулів (наприклад, як для `provider-key.js`), за потреби — тест шаблону.

**Інтерфейси:**
- Блок «Бібліотека» під карткою публікації:
  - **Стан.** «Не опубліковано» або «Опубліковано <дата>, оновлено <дата>» з посиланням на `published.url` (`target=_blank`, `rel=noopener`).
  - **Список `issues`,** якщо вони є.
  - **Галочки:**
    - для 16+ і 18+ — «Обкладинка й анотація без вікових обмежень»;
    - для 18+ — ще «Твір не присвячено еротиці».
  - **Кнопки.** «Опублікувати в бібліотеці» (або «Оновити в бібліотеці», якщо твір уже опубліковано) і «Зняти з бібліотеки» з підтвердженням: «Твір зникне з сайту. Файли, які хтось уже завантажив, лишаться в людей.»
  - **Під час запиту** кнопки вимкнено; результат чи помилка — в рядку стану `role=status`.
  - **Розгорнутий підблок «Підключення»:** поле адреси з кнопкою «Зберегти» і блок токена через `mountProviderKey` з фіксованою назвою `OBSCURA_LIBRARY_TOKEN`; поле назви приховане.
- `LIBRARY-PUBLISH.md` — вимога зі сценаріями GIVEN/WHEN/THEN на:
  - перевірки;
  - успішну публікацію;
  - повтор;
  - кожну помилку з глобальних обмежень;
  - зняття, зокрема 404;
  - незмінний стан після невдачі;
  - відсутність токена в інтерфейсі.
  Плюс таблиця «Заявка → доказ»: «Твір опубліковано в цій версії» — `library.package_sha256` дорівнює відбитку сервера, сильна. Посилання на контракт сервера.
- Сторінка документації: як отримати токен (від власника сервера, у `runtime.env` це `PUBLISH_TOKEN`), де його ввести, що бачать читачі, як зняти твір.

- [ ] **Крок 1: напиши тести, що падають.**
  - JS: з відповіддю стану `published: null`, `age_rating: '18+'` блок показує обидві галочки, а кнопка публікації вимкнена, доки вони не стоять. З `age_rating: '0+'` галочок немає. Помилка 502 показує `error` у рядку стану.
  - Документація: `python scripts/check_docs.py` приймає новий файл вимоги й рядок змісту.
- [ ] **Крок 2:** тести падають.
- [ ] **Крок 3:** реалізація.
- [ ] **Крок 4:** гейт зелений, плюс `python scripts/verify.py`, якщо його використовують для PR цього репозиторію.
- [ ] **Крок 5: ручна перевірка** проти локального сервера бібліотеки. У `C:\Projects\obscura-library` виконай `npm run build`, запусти `node dist/index.js` з тимчасовим `DATA_DIR` і тестовим `PUBLISH_TOKEN`. В Obscura вкажи адресу `http://127.0.0.1:<port>` і той самий токен, опублікуй тестовий твір 0+ і твір 18+, потім заміни й зніми їх. Перевір у вбудованому браузері сторінку книжки на сервері. Скріншоти покласти у звіт, не в репозиторій.
- [ ] **Крок 6: коміт.** `feat(library): блок «Бібліотека» на сторінці публікації, спека LIBRARY-PUBLISH і документація`

---

## Після плану

- Фінальне рев'ю гілки, перехресне рев'ю `npx -y @ysilvestrov/detent cross-review --author claude`, PR проти `main`. Зливає власник.
- Після злиття власник вводить токен (`PUBLISH_TOKEN` з `runtime.env` сервера) у блоці «Підключення» й публікує перший твір.
- У спеці додати «Фактично: <розмір>, <n> PR, <m> задач» до оцінки й позначити рядок O-11 у `PLAN.md` виконаним.
