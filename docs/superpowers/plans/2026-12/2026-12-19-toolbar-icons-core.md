# Іконки на панелі етапу — план ядра

> **Для виконавця:** superpowers:executing-plans, кожна задача inline зі своїм комітом. Кроки — чекбокси `- [ ]`.

**Мета:** кнопки `.editor-toolbar` показують іконки; основна кнопка — іконку й коротке слово, повна назва в `aria-label` і `title`.

**Архітектура:** іконки — нові файли `static/icons/*.svg` у наявній системі `.icon` (маска). `primaryAction()` отримує поля `short`, `icon`, `saves`; `render()` у `workspace-route.js` малює кнопку з окремих вузлів. Вторинні кнопки й меню змінюються в шаблоні та в `sync()` меню.

**Стек:** ванільний JS-модуль, Jinja-шаблон, CSS, тести node (`tests/web/js/*.mjs` через pytest) і Playwright (`pnpm --dir frontend exec playwright test <spec>`).

**Специфікація:** `docs/superpowers/specs/2026-12/2026-12-19-toolbar-icons-design.md`

## Глобальні обмеження

- Набір кнопок на кожній вкладці, умови видимості й доступності не змінюються.
- Повна назва дії = нинішній текст, байт у байт; вона стає `aria-label` і першим рядком `title`.
- Додаткова підказка (причина недоступності, підказка чату, `plan.renumber_hint`, `sync.trashed`, `stylist.locked_outline` / `stylist.mode_hint`) іде в `title` новим рядком (`\n`) після повної назви.
- Іконки з архіву власника (`C:\Users\yuriy\Downloads\obscura-toolbar-icons.zip`, розпаковано в `C:\Users\yuriy\AppData\Local\Temp\claude\s\862803750793\scratchpad\icons-zip\icons\`); `x.svg` — Lucide X. Ліцензія — наявна `licenses/lucide-ISC.txt`.
- Рядки локалізації додаються в `uk` і `en` `static/i18n.json`.

## Фокус рев'ю

1. Зміна мови UA/EN на відкритій сторінці: коротке слово, `aria-label` і `title` основної кнопки перемальовуються (через `uiText`/`uiAttr`), без застарілого тексту — тест у задачі 3.
2. Остання сцена на вкладці «Пам'ять»: «Публікація», а не «Далі» — тест у задачі 2.
3. Запуск іде й кнопка показує «Зупинити»: іконка `x`, без крапки, `aria-label` «Зупинити» — тест у задачі 3.
4. `#save-text` після зникнення сцени з кошика (`sync.trashed`) і повернення: `title` знову дорівнює «Зберегти» — тест у задачі 4.
5. Заблоковане меню Стиліста в сцені з конспекту: `title` = назва + `\n` + «Сцену пишуть із конспекту» — тест у задачі 4.

---

### Задача 1: файли іконок і CSS

**Файли:**
- Створити: `src/storygen/web/static/icons/{save,refresh-cw,list-ordered,clipboard-list,feather,list-tree,sparkles,file-check-2,wand-sparkles,spell-check,file-pen-line,ghost,check-check,brain,arrow-right,book-up-2,x}.svg`
- Змінити: `src/storygen/web/static/app.css` (поруч із `.icon-undo`, рядок ~658)
- Тест: `tests/web/test_workspace_toolbar_css.py`

**Інтерфейси:**
- Дає: класи `.icon-<ім'я файлу>` для кожного файлу вище; `#workspace-primary.has-unsaved::after` — крапка.

Відповідність файлів архіву: `save→save`, `regenerate→refresh-cw`, `renumber→list-ordered`, `brief→clipboard-list`, `draft→feather`, `outline→list-tree`, `generate→sparkles`, `take-as-prose→file-check-2`, `style-and-errors→wand-sparkles`, `errors-only→spell-check`, `edit→file-pen-line`, `ghost-mode→ghost`, `accept-edits→check-check`, `memory→brain`, `next-scene→arrow-right`, `publish→book-up-2`. `expand` і `edit-prose` не копіюємо (є `maximize.svg`, `pencil.svg`).

- [ ] **Крок 1: тест**

```python
TOOLBAR_ICONS = ['save','refresh-cw','list-ordered','clipboard-list','feather','list-tree','sparkles','file-check-2',
                 'wand-sparkles','spell-check','file-pen-line','ghost','check-check','brain','arrow-right','book-up-2','x','pencil']

def test_toolbar_icon_classes_point_at_shipped_files():
    """R20-WORKSPACE-ICONS: every toolbar icon class names an SVG that ships in static/icons."""
    css = (STATIC / 'app.css').read_text(encoding='utf-8')
    for name in TOOLBAR_ICONS:
        assert f'.icon-{name} {{ --icon: url(/static/icons/{name}.svg); }}' in css, name
        svg = (STATIC / 'icons' / f'{name}.svg').read_text(encoding='utf-8')
        assert ('viewBox="0 0 24 24"' in svg, 'stroke="currentColor"' in svg, '<script' in svg) == (True, True, False), name

def test_unsaved_dot_sits_on_the_primary_button():
    css = (STATIC / 'app.css').read_text(encoding='utf-8')
    dot = rule(css, '#workspace-primary.has-unsaved::after')
    assert ('position: absolute' in dot, 'border-radius: 50%' in dot) == (True, True)
```

- [ ] **Крок 2:** `python -m pytest tests/web/test_workspace_toolbar_css.py -q` → FAIL.
- [ ] **Крок 3:** скопіювати файли (`x.svg`: Lucide X, `<path d="M18 6 6 18"/><path d="m6 6 12 12"/>` з атрибутами як у `pencil.svg`); додати класи; `#workspace-primary { position: relative }` і крапку 8px з обвідкою `var(--bg-surface)`, колір — новий токен `--unsaved-dot` у світлій і темній темах (контраст ≥ 3:1 до `--accent-primary`).
- [ ] **Крок 4:** той самий тест → PASS.
- [ ] **Крок 5:** коміт `feat(toolbar): іконки панелі етапу`.

### Задача 2: `primaryAction()` — `short`, `icon`, `saves`

**Файли:**
- Змінити: `src/storygen/web/static/workspace-state.js:13-36`, `src/storygen/web/static/i18n.json` (`uk`, `en`)
- Тест: `tests/web/js/workspace_route.mjs`

**Інтерфейси:**
- Дає: `primaryAction(state) → {…нинішні поля, label: string, short: string, icon: string, saves: boolean}`. `label` — нинішня повна назва. Для вкладки «Пам'ять» `label` тепер обирається тут: остання сцена (`state.view?.scenes?.at(-1)?.id===state.scene?.id`) → `m_0471f5c4220f`, інакше `m_58a98c56a879`.
- Ключі: `toolbar.short.{brief,draft,outline,edit,ghost,accept,memory,next,publish,write,use,stop}`; `uk`: Завдання, Чернетка, Конспект, Редагувати, Ghost Mode, Прийняти, Пам’ять, Далі, Публікація, Писати, Взяти, Зупинити; `en`: Brief, Draft, Outline, Edit, Ghost Mode, Accept, Memory, Next, Publish, Write, Use, Stop.

Таблиця (специфікація, Т1): plan → brief/`clipboard-list`; brief → draft/`sparkles` (конспект: outline/`sparkles`); draft → edit/`file-pen-line`; draft-конспект → ghost/`ghost`; review → accept/`check-check`; prose → memory/`brain`; memory → next/`arrow-right` або publish/`book-up-2`; автор `write` → write/`pencil`; автор `use_draft` → use/`file-check-2`. Коли `result.target` і `state.scene.heads[result.target]` (крім draft) — `icon='refresh-cw'`. `saves = !!state.dirty`.

- [ ] **Крок 1: тест** — додати в `workspace_route.mjs`:

```js
// R20-WORKSPACE-ICONS: one short word for all three forms; ↻ only for a new version; the dot follows dirty.
{const plan=h=>({scene:{id:'c',heads:h},mode:'plan',dirty:false});
const pick=a=>[a.short,a.icon,a.saves];
assert.deepEqual(pick(primaryAction(plan({}))),['Завдання','clipboard-list',false]);
assert.deepEqual(pick(primaryAction({...plan({}),dirty:true})),['Завдання','clipboard-list',true]);
assert.deepEqual(pick(primaryAction(plan({brief:'b'}))),['Завдання','refresh-cw',false]);
assert.deepEqual(pick(primaryAction({...plan({brief:'b'}),dirty:true})),['Завдання','refresh-cw',true]);
assert.equal(primaryAction({...plan({brief:'b'}),dirty:true}).label,'Зберегти й створити новий варіант завдання');
assert.deepEqual(pick(primaryAction({scene:{id:'c',heads:{draft:'d',prose:'p'}},mode:'draft',dirty:false})),['Редагувати','file-pen-line',false]);
assert.deepEqual(pick(primaryAction({scene:{id:'c',heads:{}},mode:'review',dirty:false})),['Прийняти','check-check',false]);
assert.deepEqual(pick(primaryAction({scene:{id:'c',heads:{memory:'m'}},mode:'prose',dirty:false})),['Пам’ять','refresh-cw',false]);
const mem=last=>({scene:{id:'c',heads:{memory:'m'}},mode:'memory',dirty:true,view:{scenes:[{id:last?'a':'c'},{id:last?'c':'z'}]}});
assert.deepEqual([primaryAction(mem(false)).label,...pick(primaryAction(mem(false)))],['Зберегти вибір і перейти до наступної сцени','Далі','arrow-right',true]);
assert.deepEqual([primaryAction(mem(true)).label,...pick(primaryAction(mem(true)))],['Зберегти вибір і перейти до публікації','Публікація','book-up-2',true]);}
```

Плюс по одному `deepEqual` для brief (чернетка й конспект — конспект через `setDraftVariant('c','outline')`), draft-конспекту (`workspaceMaterials.draft={id:'d',draft_form:'outline'}`), і двох рядків «Пишу сам» (`view:{story:{writing_mode:'author'}}`), з очікуваннями з таблиці вище.

- [ ] **Крок 2:** `python -m pytest tests/web/test_workspace_route.py -q` → FAIL.
- [ ] **Крок 3:** реалізувати в `primaryAction`; ключі в обох мовах.
- [ ] **Крок 4:** `python -m pytest tests/web/test_workspace_route.py tests/web/test_localization.py -q` → PASS.
- [ ] **Крок 5:** коміт `feat(toolbar): коротке слово, іконка й ознака Save основної дії`.

### Задача 3: основна кнопка в `render()`

**Файли:**
- Змінити: `src/storygen/web/templates/story.html` (`#workspace-primary`), `src/storygen/web/static/workspace-route.js:76-85`
- Тест: створити `tests/web/browser/toolbar-icons.spec.mjs`; змінити `tests/web/browser/scene-outline.spec.mjs`, `tests/web/browser/author-mode.spec.mjs:27`

**Інтерфейси:**
- Споживає: `primaryAction()` із задачі 2.
- Дає: розмітку `#workspace-primary > span.icon.primary-icon[aria-hidden] + span.primary-short`.

Поведінка: `canStop` → іконка `x`, `short`=`toolbar.short.stop`, `aria-label`=«Зупинити» (`workspace.stop` без «✕ »: новий ключ `workspace.stop_name` = «Зупинити»/«Stop»), без `has-unsaved`. Немає `action.label` → `.primary-icon` прихована, `.primary-short` = `m_b31265827ca7` / «Оберіть сцену», `aria-label` знято. Інакше: клас іконки `icon-${action.icon}`, `aria-label=action.label`, `title = action.label + (tip ? '\n'+tip : '')`, де `tip` — нинішній вираз `title` (рядок 85). `has-unsaved` = `action.saves && !canStop`. Підміну тексту для «Пам'яті» (рядок 78) прибрати: її робить `primaryAction`. Усе через `uiText`/`uiAttr`, щоб UA/EN перемальовувались.

- [ ] **Крок 1: тест** `toolbar-icons.spec.mjs` (фікстура `/test-draft-writer`, як у `scene-outline.spec.mjs`):
  - вкладка «План», три стани (перший запуск; є голова brief; є голова brief + введення): `boundingBox().width` `#workspace-primary` однакова у всіх трьох; `toHaveText('Завдання')`; `toHaveAccessibleName` з повною назвою кожного стану; `has-unsaved` лише в третьому; `.primary-icon` має `icon-refresh-cw` у другому й третьому;
  - перемикання мови на EN: `toHaveText('Brief')`, `toHaveAccessibleName` англійською;
  - запуск, що висить (фікстура з активним запуском, як у `workspace-cancel.spec.mjs`): `toHaveText('Зупинити')`, `icon-x`, без `has-unsaved`.
- [ ] **Крок 2:** `pnpm --dir frontend exec playwright test toolbar-icons.spec.mjs` → FAIL.
- [ ] **Крок 3:** реалізувати; у `scene-outline.spec.mjs` і `author-mode.spec.mjs:27` `toHaveText(<повна назва>)` → `toHaveAccessibleName(<повна назва>)`.
- [ ] **Крок 4:** `pnpm --dir frontend exec playwright test toolbar-icons.spec.mjs scene-outline.spec.mjs author-mode.spec.mjs workspace-telemetry.spec.mjs workspace-cancel.spec.mjs save-and-run.spec.mjs` → PASS (desktop і mobile).
- [ ] **Крок 5:** коміт `feat(toolbar): основна кнопка з іконкою й коротким словом`.

### Задача 4: вторинні кнопки й меню

**Файли:**
- Змінити: `src/storygen/web/templates/story.html` (`#save-text`, `#plan-renumber`, `#workspace-use-draft`, `#workspace-edit-prose`, обидва меню), `src/storygen/web/static/draft-variant.js` (`sync`), `src/storygen/web/static/stylist-mode.js` (`sync`), `src/storygen/web/static/scene-sync-workspace.js:65-66`
- Тест: дописати в `tests/web/browser/toolbar-icons.spec.mjs`; `tests/web/browser/store-footer.spec.mjs:9`, `tests/web/browser/stylist-mode.spec.mjs` (якщо перевіряє текст кнопки меню)

Поведінка: чотири кнопки — `class="secondary icon-button"`, вміст `<span class="icon icon-{save|list-ordered|file-check-2|pencil}" aria-hidden="true"></span>`, `aria-label` і `title` з нинішнього ключа через `data-i18n-attrs`; для `#plan-renumber` `title` = `plan.renumber` + `\n` + `plan.renumber_hint` (рядок у JS через `uiAttr` при старті, бо `data-i18n-attrs` не склеює). `scene-sync-workspace.js`: `title` = «Зберегти» + `\n` + `sync.trashed` / назад «Зберегти» (не `''`). Меню: замість `.draft-variant-label` / `.stylist-mode-label` — `span.icon` з класом вибраного пункту (`feather`/`list-tree`, `wand-sparkles`/`spell-check`), ▾ лишається; `aria-label` як зараз; `title` = той самий текст, для Стиліста + `\n` + нинішня підказка (`stylist.locked_outline` або `stylist.mode_hint`). Пункти меню отримують іконку перед підписом.

- [ ] **Крок 1: тест** у `toolbar-icons.spec.mjs`:
  - для кожної з чотирьох кнопок, коли видима: `toHaveAccessibleName(<нинішній підпис>)`, `toHaveText('')`;
  - `#plan-renumber`: `toHaveAttribute('title','Перенумерувати\n<plan.renumber_hint uk>')`;
  - `#save-text` після `sync.trashed` і повернення сцени: `title` = «Зберегти»;
  - заблоковане меню Стиліста (сцена з `outline_mode`): `title` = `'Режим Стиліста: Тільки помилки\nСцену пишуть із конспекту'`;
  - вікно 1280×800, права панель відкрита: на кожній з шести вкладок усі видимі прямі нащадки `.editor-toolbar` (крім `#current-kind`) мають однаковий `boundingBox().y` (лише project `desktop`, `test.skip` для mobile через `testInfo.project.name` — так уже роблять інші spec; перевір і використовуй той самий прийом).
- [ ] **Крок 2:** `pnpm --dir frontend exec playwright test toolbar-icons.spec.mjs` → FAIL.
- [ ] **Крок 3:** реалізувати; поправити `store-footer.spec.mjs:9` на `toHaveAccessibleName(/Use as prose|Взяти як прозу/)` і перевірки тексту меню в `stylist-mode.spec.mjs` / `scene-outline.spec.mjs` на `aria-label`.
- [ ] **Крок 4:** `pnpm --dir frontend exec playwright test` (увесь набір) і `python -m pytest tests/web -q -n auto` → PASS.
- [ ] **Крок 5:** коміт `feat(toolbar): вторинні кнопки й меню іконками`.

### Задача 5: специфікація

**Файли:**
- Змінити: `docs/spec-sections/R20-WORKSPACE.md` (вимога й сценарій R20-WORKSPACE-ICONS, текст зі специфікації дизайну, розділ «Специфікація (SPEC)»), `docs/spec-sections/SCENE-OUTLINE.md:19`, `docs/spec-sections/STYLIST-MODE.md:12` (кнопка меню показує іконку вибраного пункту й ▾).

- [ ] **Крок 1:** внести текст; сценарій посилається на `toolbar-icons.spec.mjs` так, як це роблять сусідні сценарії.
- [ ] **Крок 2:** `python scripts/check_docs.py` → без помилок.
- [ ] **Крок 3:** повний гейт з `detent.json` → нуль падінь.
- [ ] **Крок 4:** коміт `docs(spec): R20-WORKSPACE-ICONS`.
