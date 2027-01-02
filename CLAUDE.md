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
   of another family reviews it through `npx -y @ysilvestrov/detent cross-review`. The protocol is
   in the `detent-cross-review` skill. The review in CI (`detent pr-review`) complements
   `cross-review` and does not replace it; the rule of another family applies only to
   `cross-review`.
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

## Економія токенів

Кожен крок перечитує весь контекст сесії, тож дорого коштують зайві кроки, великі виводи й повернення до довгої сесії після паузи. Ці правила не скасовують гейта, перевірок і рев'ю, яких вимагають інші розділи.

- Незалежні команди об'єднуй в один виклик або надсилай паралельно в одному повідомленні.
- Вивід однієї команди тримай у межах приблизно 8000 символів: спершу `git diff --stat`, `grep -n` чи `wc`, потім лише потрібні файли й рядки. Повний вивід тестів пиши у файл, а читай підсумок і падіння.
- Не перечитуй рядки, які вже є в контексті й не змінилися.
- Субагентам для пошуку, збору фактів і механічних правок явно вказуй модель Sonnet. Складна реалізація й рев'ю лишаються на Opus.
- Рев'ю роби лише ті, яких вимагають detent і Superpowers; додаткових проходів «про всяк випадок» не запускай. Малу задачу роби сам, за умовами `detent-pr-slicing`.
- Коли задачу завершено або власник робить довгу перерву, запиши `.superpowers/handoff-<гілка>.md` (до 20 рядків, `/` у назві гілки заміни на `-`): мета, зроблене, останній результат, наступний крок, відкриті питання. Потім запропонуй `/clear` і назви шлях до файлу. Файл перезаписуй, а не доповнюй.
