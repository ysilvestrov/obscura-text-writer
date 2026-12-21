# Правила проєкту

## Архітектурна специфікація

- Специфікація — індекс [SPEC.MD](SPEC.MD) і файли розділів `docs/spec-sections/<ID>.md` — є головним джерелом правди щодо архітектури проєкту. Перед архітектурними змінами прочитайте індекс і відповідні файли розділів.
- Будь-яка архітектурна зміна коду MUST бути відображена в специфікації (`SPEC.MD` і `docs/spec-sections/`) в тому самому наборі змін і коміті. Робота не завершена без актуальної специфікації.
- Архітектурні зміни включають компоненти та їхні межі, домен/схему даних, збереження й версії, залежності та інвалідацію, чергу/відновлення/стани, контекст і пам’ять, провайдерів, API й контракт UI/сервера, конфігурацію/секрети, оцінювання, експорт, безпеку та спосіб запуску/пакування.
- Оновлюйте відповідні OpenSpec Requirement/Scenario, технічний опис, інваріанти, сумісність/міграції та відомі обмеження. Для виправлення дефекту вкажіть усунене відхилення; не залишайте опис відомого дефекту як чинний факт.
- Розбіжність між кодом і специфікацією треба явно дослідити. Не переписуйте вимогу лише для узаконення регресії; навмисна зміна архітектури змінює і код, і контракт. Відомі дефекти відокремлюйте від бажаної поведінки.
- Старі плани, бріфи, чати й звіти не мають переваги над чинною специфікацією щодо архітектури. Специфікація не скасовує інструкцій вищого пріоритету та прямих актуальних рішень користувача.
- Мова документації — українська; структурні маркери OpenSpec (`Requirement`, `Scenario`, `GIVEN`, `WHEN`, `THEN`, `SHALL`, `MUST`) залишаються англійськими.
- Кожен Scenario має сталий унікальний ID та запис у файлі своєї вимоги `docs/verification/traceability/<ID>.json` із конкретним тестом або явною ручною процедурою й причиною. Зміну перевіряйте `python scripts/check_docs.py`; відсутній зв’язок є помилкою цієї команди. Наявність тесту/процедури не оголошуйте успішним виконанням; фактичний запуск підтверджуйте через `python scripts/verify.py`. Результат прогону (коміт і passed/failed/errors/skipped із його звіту) достатньо навести в описі PR; згенерований `docs/STATUS.md` у PR не комітьте, окремих PR лише для нього не відкривайте, якщо власник не попросив.
- Windows: тимчасові теки pytest — у `C:\tmp\pt\` (ротація pytest, ставить `tests/conftest.py`), тож `scripts/verify.py` і повний pytest запускайте прямо з будь-якого checkout, зокрема `.claude/worktrees/...`, інтерпретатором основної теки (`C:\Projects\text-generator\.venv\Scripts\python.exe`), бо у worktree `.venv` немає; detached worktree і junction для цього не потрібні. `C:\tmp\` — одноразова зона: `scripts/sweep_tmp.py` (щоденне завдання Планувальника, яке реєструє власник) видаляє там одиниці, старші за 7 днів, тому нічого цінного туди не кладіть. Тимчасові файли моделей — у теку сесії, а без неї — у `C:\tmp\scratch\`. Дані стендів з обліком витрат — у корені стендів (`OBSCURA_BENCH_DIR`, типово `C:\work\bench\`). Моделі не запускають `sweep_tmp.py --apply` і не реєструють завдання Планувальника без явної згоди власника.

## Актуальність користувацької документації

- Кожна зміна коду, що входить у коміт, MUST бути розглянута на необхідність оновлення користувацької документації, включно з інструкціями встановлення, користування й зображеннями інтерфейсу. Це правило діє також для неархітектурних змін.
- У повідомленні коміту або описі PR зазначайте оновлені інструкції/мовні версії або конкретну причину, чому зміна документації не потрібна. Сам факт проходження тестів не замінює таку перевірку.
- Користувацькі інструкції сайту лежать у `docs/site/{uk,en}/` (маніфест `docs/site/site.json`). Змінивши одну мовну версію сторінки, оновіть іншу й підтвердіть пару `python scripts/check_site.py --rehash <slug>`; інакше `scripts/check_docs.py` падає. Підтримуйте українську й англійську документацію узгодженими; знімки редактора й налаштувань використовуйте лише з нейтральними прикладами без приватних матеріалів. Архітектурна SPEC.MD і її traceability залишаються обов’язковими незалежно від сайту.

## Дизайн інтерфейсу

- Коренева [DESIGN.md](DESIGN.md) — затверджена дизайн-система: токени кольорів, типографіки, радіусів і відступів (frontmatter), компоненти й правила. Перед будь-якою зміною вигляду (CSS, шаблони, розмітка в JS, сайт `docs/site/`) прочитайте її. DESIGN.md має пріоритет над смаком будь-якої дизайнерської навички чи загальних порад: не вводьте нових шрифтів, палітр, мережевих ресурсів, анімацій чи тіней, яких вона не передбачає.
- Кольори — лише через чинні CSS-змінні з `src/storygen/web/static/app.css`; жодних нових hex/rgb у правилах компонентів і жодних резервних значень `var(--x, #…)`. Потрібен новий відтінок — спершу токен в обох палітрах (`:root` і `[data-theme="dark"]`) і у frontmatter DESIGN.md. Пари тексту й фону беріть з розділу «Пари кольорів і контраст» DESIGN.md (звичайний текст ≥ 4.5:1).
- Відступи й розміри шрифту — зі шкали DESIGN.md і вже вживаних у сусідніх компонентах значень; нові одиничні значення (на кшталт 13.5px чи 18px «на око») не додавайте. Розміщення дотримується чинної сітки робочого простору й адаптації (1100px, 720px, 650px); цілі натискання на mobile — не менше 42px.
- Зміну вигляду MUST перевірити візуально до показу власнику: відкрийте сторінку в браузері, зробіть знімки на десктопі й на вузькому екрані (≤ 650px), українською та англійською, і перегляньте стани hover/focus/disabled та порожні/довгі тексти. Знімки кладіть у теку сесії або `C:\tmp\scratch\`, у репозиторій — лише нейтральні приклади для документації. Перевірка тестами чи читанням CSS не замінює погляду на результат.
- Змінивши візуальні правила, оновіть DESIGN.md у тому самому коміті; локальний `.impeccable/design.json` після цього застаріває (процедура — [супровід дизайну](docs/design-sidecar-maintenance.md)).

## План найближчих сесій

- Активний порядок розробки — [PLAN.md](PLAN.md): продуктові сутності, пріоритети й дедлайни. Конкретні задачі — у GitHub issues; [старий беклог](docs/superpowers/plans/2026-10-20-remediation-backlog.md) — лише історія.
- Стан, перевірки та рішення записуйте в специфікацію зміни, її план і опис PR. [Журнал виконання](docs/superpowers/plans/2026-10-20-remediation-progress.md) заморожено 08.12.2026: нових записів у нього не додавайте. Перед реалізацією кожного пакета оформлюйте окрему специфікацію зміни; нові відкриті продуктові рішення не вважайте автоматично погодженими разом із порядком робіт.

## PLAN.md

У корені проєкту лежить `PLAN.md` — беклог і календар продуктових сутностей (кампанії, етапи планів, пакети робіт). Його читає щоденний планувальник Control plane.

- Закінчив, почав або перепланував щось із `PLAN.md` — онови рядок (статус, дату) і дату «Оновлено».
- З'явилась нова продуктова сутність або зовнішня дата — додай рядок.
- Конкретні задачі (issues, рядки `tracker.csv`) у `PLAN.md` не дублюй — лише посилання в колонці «Посилання».
- Формат і словники — у шапці файлу; не змінюй назви розділів і порядок колонок.

## Повний набір тестів: нуль падінь

Повний прогін тестів (гейт `detent.json`, `scripts/verify.py`) має сенс лише тоді, коли він повністю зелений: якщо в ньому терпимо червоні тести, нема причини не запускати лише частину набору.

- Тест, що падає або «блимає» (залежно від порядку чи навантаження) і не пов'язаний з поточною зміною, — це вада, а не фон. Заведи на неї issue, по одному на кожну незалежну ваду; коли й хто її виправляє — у розділах «Знайдені дорогою вади» й «Один потік виправлень».
- Поточна зміна йде своїм PR; у його описі назви червоний тест і його issue.
- Не роби набір зеленим обхідними шляхами: `skip`, `xfail`, позначка `serial`, ретраї чи послаблені твердження лише заради зеленого прогону заборонені.
- Звіт про прогін із відомими падіннями не вважається успішним.

## Черга гейта: один повний прогін на машину

Набір сам розкладається на всі ядра, тож два повні прогони водночас змагаються за процесор, порти й буфери сокетів і дають хибні падіння.

- Повний прогін — це гейт `detent.json`, `scripts/verify.py` без аргументів, повний `pytest` або повний браузерний набір Playwright. На машині йде лише один, з якої б сесії, worktree чи агента його не запустили. Свої pytest і Playwright теж запускай по черзі, а не разом.
- У Claude Code чергу тримає хук `.claude/hooks/gate_queue.py` (DEV-GATE-QUEUE): запускай повний прогін однією звичайною командою, без власної петлі очікування; команда почнеться, коли підійде її черга. Якщо хук відмовив через 45 хвилин, не обходь його — повідом власника.
- Без хука (Codex, інший агент, гілка без цього файлу, запуск із власного скрипта) перед повним прогоном перевір, чи не йде чужий:

  ```powershell
  Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='node.exe'" | Where-Object { $_.CommandLine -match 'pytest|verify\.py|playwright' } | Select-Object ProcessId, CreationDate, CommandLine
  ```

- Якщо йде — чекай, доки він закінчиться, і лише тоді запускай свій. Чужий прогін не зупиняй. Одразу після старту перевір ще раз: якщо одночасно стартував інший повний прогін, далі йде той, що почався раніше (`CreationDate`), а пізніший зупиняє свій і чекає.
- Вибіркові тести (окремі файли чи `-k`) черги не потребують. Але падіння, отримане поруч із чужим повним прогоном, спершу перевір повтором без нього.

## Знайдені дорогою вади: issue, свій PR, потім питання

Стосується будь-якої проблеми, яку знайдено під час іншої задачі й не спричинено нею: блимання тесту, баг, хиба інструмента.

- Пошукай наявний issue. Є — додай туди нове спостереження; немає — заведи новий, по одному на незалежну ваду, одразу з мітками типу й пріоритету.
- Не відволікайся на виправлення й не відкривай і не пропонуй для нього окремої сесії. Доведи початкову задачу до PR.
- Після відкриття PR назви власникові заведені issues з пріоритетами й спитай, чи братися. Без його «так» не починай.
- Якщо без виправлення початкову задачу довести неможливо, зупинись і спитай власника одразу.

## Один потік виправлень

Баги й блимання тестів, на які є issues, виправляє не більше ніж один потік (сесія чи агент) водночас.

- Потік позначає взятий issue міткою `in-progress`. Перед стартом перевір обидва списки: `gh issue list --label bug --label in-progress` і `gh issue list --label flaky --label in-progress`. Якщо хоч один не порожній, потік зайнятий: не починай, скажи власникові, який issue в роботі.
- Один потік може взяти кілька issues, якщо в них спільний механізм; мітку став на кожен.
- Знімай мітку, коли відкрито PR із `Closes #N` або роботу відкладено. Issue, на який уже є відкритий PR, удруге не бери.
- Мітка без живої сесії й без свіжих комітів може бути забутою: спитай власника, перш ніж знімати чужу.

## Пріоритети issues

Кожен відкритий issue має рівно одну мітку пріоритету й одну мітку типу: `bug` (вада продукту чи інструмента), `flaky` (тест блимає) або `enhancement` (нове чи дослідження).

| Мітка | Коли ставити |
|---|---|
| `P1` | Автор втрачає текст чи дані; витік ключів або приватного; зайві витрати без згоди; основний сценарій не працює й обходу немає; гейт падає й тоді, коли на машині не йде нічого іншого |
| `P2` | Вада з обходом або в неосновному сценарії; тест блимав у гейті pytest, повторно або без стороннього навантаження; заплановане поліпшення |
| `P3` | Тест блимнув лише під стороннім навантаженням; незручність розробки; ідея, дослідження, відкладене |

- Issue, що належить до рядка `PLAN.md`, успадковує його пріоритет; змінився рядок — онови мітку. Шкала в обох місцях одна.
- Порядок роботи: спершу `P1`, далі `P2`, потім `P3`. У межах одного пріоритету — `bug`, `flaky`, `enhancement`, а серед однакових — старіший перший. Пряме доручення власника важливіше за цей порядок.
- `flaky` з `P3` спершу перевір повним прогоном без стороннього навантаження. Не відтворюється — запиши це в issue й спитай власника, чи закривати; відтворюється — підвищ до `P2`.
- Пріоритет ставить той, хто заводить issue. Змінюєш його — коротко поясни причину коментарем. Рішення власника агент не змінює.

## Завершення задачі та збереження результатів

- Перевірка безпеки перед PR: якщо зміна зачіпає локальний вебсервер і його API (`src/storygen/web/`), MCP-інструменти, читання/запис файлів (імпорт, експорт, шляхи), ключі провайдерів і секрети, `workers/` або інсталятор чи оновлення, після коміту й до відкриття PR запустіть `/security-review` у worktree гілки задачі (на `main` після злиття діф порожній). Знахідки виправте або обґрунтовано відхиліть; у описі PR наведіть результат («знахідок немає» або що виправлено). Порожній звіт не гарантує безпеки: команда навмисно пропускає DoS, ліміти запитів і загальне посилення захисту. Для змін лише в документації, стендах і спеках перевірка не потрібна.
- Після завершення погодженої задачі MUST зафіксувати перевірені зміни комітом, відправити гілку в GitHub і створити або оновити PR. Посилання на PR навести у відповіді користувачу.
- MUST оновити основну робочу теку `C:\Projects\text-generator` до перевіреного результату. Не залишати єдину копію змін у тимчасовому worktree або лише в локальному коміті.
- Перед оновленням основної теки перевірити її локальні зміни. Зберегти резервну копію правок, що перетинаються з оновленням, та узгодити їх без втрати авторських позначок, конфігурації, даних і сторонніх незавершених файлів. Не використовувати `reset --hard` або `clean` для такого оновлення.
- Після оновлення перевірити ревізію основної теки та наявність потрібних файлів. У підсумку вказати PR, коміт і стан основної теки; явно повідомити про перешкоду, якщо збереження в GitHub або синхронізацію не вдалося завершити.

## Cloudflare: бюджет

- Користувач використовує Cloudflare Free і хоче залишатися на Free.
- Перед конфігурацією або операцією Cloudflare, яка ймовірно збільшить щомісячний рахунок, потрібна окрема явна згода користувача з поясненням можливих платежів: підписка, ставки використання та відповідні ліміти.
- Операції, які безкоштовні за умовами сервісу або очевидно малим обсягом лишаються в безкоштовному ліміті, можна виконувати в межах уже погодженого проєкту без повторного погодження бюджету.
- Перевіряйте актуальні ціни та ліміти конкретної зміни. Малий трафік не робить обов’язкову платну мінімальну підписку безкоштовною.

- Усі PR MUST відкриватися виключно на `main`, ніколи на побічні гілки.

<!-- detent:constitution v1 begin — edit outside these markers; `npx -y @ysilvestrov/detent install` rewrites this block -->
## Development rules (detent)

Paths and commands named in backticks below (`specFile`, `specsDir`, …) are keys of `detent.json`
at the repository root; read their values there.

1. **The spec is the single source of truth.** Before changing behaviour, read `specFile`. If the
   change needs a new sentence in the spec, update the spec in the same PR. When code and spec
   disagree, the spec wins: the mismatch is a defect in the code, or a reason to change the spec
   through the full cycle. Design specs live in `<specsDir>/<YYYY-MM>/`.

2. **Classify after the probe, never on entry.** There are three paths: `spike` (commits
   nothing), the light path, and the full cycle. The light path is allowed only when all four
   conditions hold:
   (a) the fix restores behaviour the spec already describes and needs no new sentence in it;
   (b) the mechanism of the defect was proven by a live probe or a replay before classifying;
   (c) the change fits in two files plus their tests and introduces no new concept;
   (d) it does not change a rule that applies to all data.
   The trace of the light path is an issue plus a commit message that names the mechanism.

3. **The ratchet only goes one way.** The moment any light-path condition fails, stop. Record
   what you have (diagnosis, probe output, draft fix, measurements) as input, and start the
   change over through the full cycle. Never write a spec after the fact to fit a finished fix.
   Never reclassify downwards.

4. **Claim → evidence.** Every place where the system records something as fact gets a row in the
   spec's claim → evidence table. The format is in the `detent-design-spec` skill
   (`spec-format.md` next to its `SKILL.md`).

5. **Test quality.**
   - Exact assertions that pin the test's own fact, not the current state the next change will
     move. No weak assertions (truthy, defined, at-least) where an exact value is known.
   - A global value that grows with the code is pinned by exactly one test.
   - No conditional logic in tests: no branches, no early returns; one deterministic path.
   - No tautologies: do not compare a function with itself, do not check mock state instead of
     the code.
   - Cover boundaries, empty inputs and errors, not only the happy path.
   - Do not compute the expected value by repeating production logic in the test.

<!-- detent:run constitution begin -->
6. **The reviewer is not the author.** Before a PR, and before a spec goes to the owner, a model
   of another family reviews it. In Codex, use `cross_review` on server `detent`: spec arguments
   `{author:"codex",kind:"spec",path,revision:"HEAD"}`; code arguments
   `{author:"codex",kind:"code",base,head:"HEAD"}`, with base defaulting to `baseBranch` in `detent.json`.
   Use requested refs unchanged in Codex MCP arguments: a requested spec commit goes in `revision`, and requested code refs go in `base` and `head`. Only unspecified revision/head default to `HEAD`; unspecified base defaults to `baseBranch` from `detent.json`. These examples are defaults, not fixed refs.
   Codex CLI, Desktop, and IDE use the shared project MCP grant. Call the tool when available.
   If the tool is missing, pause the review. Have the operator run setup in this checkout with
   `detent install --agents --hosts codex-cli` for CLI or
   `detent install --agents --hosts codex-desktop` for Desktop. For IDE, use one of those supported
   setup routes for the shared project grant. The readiness target covers the selected CLI or Desktop
   context. IDE readiness remains unverified. After successful setup, refresh the requesting client:
   start a new Codex session in the same checkout. If the tool is still missing, report that it is
   unavailable. If access is denied, respect the host decision and report the reason to the operator.
   In both cases, leave the review pending. No shell fallback (including Node or npx) and no automatic
   paid retry.
   Take the marker and report from the completed response.
   In Antigravity, use `npx -y @ysilvestrov/detent cross-review --author <id>` (add
   `--spec <file>` for a spec), --author agy on Gemini or --author claude on Claude.
   The protocol is in `detent-cross-review`. CI's `detent pr-review` complements this review;
   the rule of another family applies only to cross-review.
<!-- detent:run constitution end -->

7. **Superpowers overrides** (apply only when Superpowers is installed). They name behaviour, not
   branch names inside those skills, because branch names change between releases. These
   overrides were checked against Superpowers 7.0.1 (brainstorming, writing-plans,
   subagent-driven-development, executing-plans, finishing-a-development-branch,
   using-git-worktrees, requesting-code-review); on a new Superpowers release, re-read them.
   - `superpowers:brainstorming`:
     - A "quick, clear task — just do it" or "small change — short doc" route does not bypass
       classification. A behaviour change without a spec is possible only on the light path (all
       four conditions, after the probe); everything else gets a full spec per
       `detent-design-spec`. A human opting out of questions cancels the questions, not the spec.
     - Sizing is the estimate game of `detent-design-spec`, not the author naming a size: the
       question that ends your first message is the owner's size (XS–XL), and yours comes only
       after an approach is picked.
     - Before the owner sees a spec: builder check, then spec review per `detent-cross-review`. The builder is of
       your family and is not the reviewer of rule 6; its questions only the owner can answer go
       into the spec's questions for the owner, not a separate round. More than three such
       questions means the spec is not ready: ask them in one message before the cross-review.
     - A spike commits nothing. Specs go to `<specsDir>/<YYYY-MM>/`, never flat.
   - `superpowers:writing-plans`: slice the plan per `detent-pr-slicing` and save it under
     `<plansDir>/<YYYY-MM>/`. Do not ask the owner to review the plan or pick an execution method:
     pick it per `detent-pr-slicing` and say which in one line.
   - `superpowers:subagent-driven-development`: do a small task inline (the conditions are in
     `detent-pr-slicing`) instead of dispatching it.
   - `superpowers:subagent-driven-development` and `superpowers:executing-plans`: the final
     review of a core plan is its end-to-end review: write the harness plan next, and finish the
     branch only after the last plan. A ruling that would change the spec's owner section stops
     the run: it is an amendment that returns the spec for approval. Never delete the plan's
     workspace; rule 8 applies.
   - `superpowers:finishing-a-development-branch`: do not ask for the base branch: rebase on
     `baseBranch`, run the gate, run the PR review per `detent-cross-review`, then open the PR by default, without asking,
     against the branch `baseBranch` names (without the remote). Only a human merges.

8. **Deletion.** Never type a recursive delete as a command (`rm -r…`, `Remove-Item -Recurse`,
   `find -delete`, `git clean`, `rmtree` and the like). Write a script file with literal absolute
   paths and guards (fail on unset variables, refuse paths outside the folder being cleaned),
   show the owner a dry run listing exactly what will go, and run it only after the owner says
   yes. Never in the background. Reason: an inline cleanup whose path variable expanded to empty
   once deleted far outside its folder.
<!-- detent:constitution end -->
