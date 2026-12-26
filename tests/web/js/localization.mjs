import assert from 'node:assert/strict';
const {t,setLocale,getLocale,uiText,uiAttr,chooseLocale}=await import('../../../src/storygen/web/static/i18n.js');
assert.equal(chooseLocale(null,'en-US,en;q=0.8'),'en');assert.equal(chooseLocale('uk','en'),'uk');
assert.equal(chooseLocale(null,'en;q=0,fr'),'uk');assert.equal(t('ui.save'),'Зберегти');
const output={textContent:'',isConnected:true},input={value:'Авторський текст',selectionStart:3,selectionEnd:7,placeholder:'',isConnected:true};
uiText(output,'textContent',()=>t('ui.save'));uiText(input,'placeholder',()=>t('ui.save'));
await setLocale('en');assert.equal(getLocale(),'en');assert.equal(output.textContent,'Save');assert.equal(input.placeholder,'Save');
assert.equal(input.value,'Авторський текст');assert.equal(input.selectionStart,3);assert.equal(input.selectionEnd,7);
await setLocale('uk');assert.equal(output.textContent,'Зберегти');
console.log('Locale and live presentation bindings passed');

const {diagnostic,msg,labelEntries}=await import('../../../src/storygen/web/static/i18n.js');
const labels={get name(){return t('ui.save')}};let tuple=labelEntries(labels)[0][1];
uiText(output,'textContent',()=>tuple);await setLocale('en');assert.equal(output.textContent,'Save');
assert.equal(diagnostic('Матеріал не знайдено'),'Material not found');
assert.equal(diagnostic('<b>Рукопис автора</b>'),'<b>Рукопис автора</b>');
// LOCATION-ENTRIES: refusals of the entries API arrive in Ukrainian and show in the page's language.
assert.deepEqual(['Невідомий аспект','Порожня відомість','Відомість — один рядок','Відомість задовга','У картці вже 200 відомостей',
  'Сцена недоступна','Відомість не знайдено','Картку злито','Для цього аспекту вже є відомість із тим самим початком; змініть її',
  'Така відомість уже є','Невідома локація'].map(diagnostic),['Unknown aspect','The entry is empty',
  'An entry is a single line','The entry is too long','The card already has 200 entries','The scene is not available',
  'Entry not found','The card has been merged','This aspect already has an entry with the same start; change that one',
  'This entry already exists','Unknown location']);

// #645: the counts of broken characters in a model's answer (`generation/broken_text.py`).
assert.deepEqual(['Відповідь моделі пошкоджена: слів із символом «�» — 3. Нічого не збережено; повторіть запуск. Автоматичного повтору немає.',
  'Відкинуто правок із пошкодженими літерами «�»: 2. Решту показано.','У тексті слів із символом «�»: 1. Виправте їх у редакторі.'].map(diagnostic),
  ['The model’s answer is damaged: words with the character «�» — 3. Nothing was saved; run it again. No automatic retry.',
  'Edits with broken characters «�» left out: 2. The rest are shown.','Words with the character «�» in the text: 1. Fix them in the editor.']);

const catalog=(await import('../../../src/storygen/web/static/i18n.json',{with:{type:'json'}})).default;
const paramKey=Object.keys(catalog.uk).find(k=>catalog.uk[k]==='{p0}: {p1} · було: {p2}; тепер: {p3}');
assert.ok(t(paramKey,{p0:'{p1}',p1:'<author>',p2:'a',p3:'b'}).startsWith('{p1}: <author>'));
assert.ok(diagnostic('Некоректні дані: Спершу додайте план сцени 7').includes('7'));

const row={isConnected:true,children:[],get firstChild(){return this.children[0]},get textContent(){return this.children.map(n=>n.nodeValue).join('')},set textContent(value){this.children=[{nodeType:3,nodeValue:value,parentNode:this}]}};
uiText(row,'textContent',()=>t('ui.save'));const badge={nodeType:1,nodeValue:'badge',parentNode:row};row.children.push(badge);
await setLocale('uk');assert.ok(row.children.includes(badge),'a label update must preserve appended status children');
assert.equal(row.firstChild.nodeValue,'Зберегти');

const streamed={textContent:'',isConnected:true};
uiText(streamed,'textContent',()=>t('ui.save'));
uiText(streamed,'textContent',()=>(''));
streamed.textContent+='Авторський потік <b>буквально</b>';
setLocale('en');
assert.equal(streamed.textContent,'Авторський потік <b>буквально</b>');
setLocale('uk');
assert.equal(diagnostic('Некоректні дані: unknown cause'),'Некоректні дані: unknown cause');
assert.equal(diagnostic('Copyeditor error: unknown cause'),'Помилка Стиліста: unknown cause');
setLocale('en');
assert.equal(diagnostic('Некоректні дані: unknown cause'),'Invalid data: unknown cause');
// The stage place_setting names its scene: the title stays, the text after it is translated.
assert.equal(diagnostic('Сцена «Ранок»: Обстановку місць не записано: результат не відповідає правилам збереження'),'Scene “Ранок”: Place setting not recorded: the result does not follow the saving rules');
assert.equal(diagnostic('Сцена «Ліс»: Роль не налаштовано'),'Scene “Ліс”: Role is not configured');

const {live}=await import('../../../src/storygen/web/static/i18n.js');
const {createTextEditor}=await import('../../../src/storygen/web/static/text-editor.js');
const {primaryAction}=await import('../../../src/storygen/web/static/workspace-state.js');
const {compactBudgetText}=await import('../../../src/storygen/web/static/workspace-links.js');
const state={mode:'draft',dirty:true,scene:{heads:{prose:'p'}}};
uiText(output,'textContent',()=>primaryAction(state).label);
input.addEventListener=()=>{};
createTextEditor(input).placeholder(live(()=>t('ui.save')));
const englishAction=output.textContent;
setLocale('uk');assert.notEqual(output.textContent,englishAction);assert.equal(input.placeholder,'Зберегти');
const budget={textContent:'',isConnected:true};
uiText(budget,'textContent',()=>compactBudgetText({exposure_nanos:125000000,limit_nanos:1000000000}));
const ukBudget=budget.textContent;setLocale('en');assert.notEqual(budget.textContent,ukBudget);
assert.ok(budget.textContent.includes('$0.125'));

// MODEL-003/MODEL-004: server block texts reach English UI users in English, role name included.
setLocale('en');
assert.equal(diagnostic('Модель «x/y» не має позначки Uncensored, а рейтинг цього запиту 2/0/0. Підтвердьте в налаштуваннях ролі «Белетрист», що погоджуєтеся на виклики цієї моделі для дорослого змісту, або виберіть іншу модель.'),
  'Model “x/y” has no Uncensored mark, and this request is rated 2/0/0. Confirm in the “Scribe” role settings that you agree to calls of this model for adult content, or choose another model.');
assert.equal(diagnostic('Некоректні дані: Модель «a/b» уже відмовила ролі «Архіваріус» через зміст на запиті з рейтингом 1/0/0. Виклики з рейтингом 2/0/0 заблоковано: зніміть позначку в налаштуваннях ролі або виберіть іншу модель.'),
  'Invalid data: Model “a/b” already refused the “Archivist” role on content for a request rated 1/0/0. Calls rated 2/0/0 are blocked: clear the mark in the role settings or choose another model.');
setLocale('uk');
console.log('Model policy block diagnostics passed');

// VALID-LINKS: a context refused for an unchecked link names the scene in English too.
setLocale('en');
assert.equal(diagnostic('Некоректні дані: Сцена «Ранок»: прозу не перевірено — затвердьте відповідність завданню або прийміть прозу як авторську'),
  'Invalid data: Scene “Ранок”: the prose has not been checked — approve its match with the brief or accept the prose as your own');
setLocale('uk');
console.log('Stale link diagnostics passed');

// MEMORY-CARRY: a context refused because the previous memory could not be carried names the scene in English too.
setLocale('en');
assert.equal(diagnostic('Некоректні дані: Сцена «Ранок»: пам’ять не вдалося перенести на нову пам’ять попередньої сцени — створіть нову пам’ять цієї сцени'),
  'Invalid data: Scene “Ранок”: its memory could not be carried onto the new memory of the previous scene — create a new memory for this scene');
setLocale('uk');
console.log('Memory carry diagnostics passed');

// MEMORY-CARRY: the carry stop warning keeps its specific translation; another reason is carried into the general one.
setLocale('en');
assert.equal(diagnostic('Перенос пам’яті зупинено на сцені «Ранок»: її записи посилаються на твердження, яких немає в новій пам’яті попередньої сцени — створіть нову пам’ять цієї сцени'),
  'The memory carry stopped at scene “Ранок”: its records refer to claims the new memory of the previous scene does not have — create a new memory for this scene');
assert.equal(diagnostic('Перенос пам’яті зупинено на сцені «Ранок»: Пам’ять сцени не має власного джерела — створіть нову пам’ять цієї сцени'),
  'The memory carry stopped at scene “Ранок”: Пам’ять сцени не має власного джерела — create a new memory for this scene');
setLocale('uk');
console.log('Memory carry warnings passed');
// RUN-AUTO-RETRY: `Run.error` after a failed automatic retry; the text before the sentence is translated on its own.
setLocale('en');
assert.equal(diagnostic('Повтор після паузи теж не вдався.'),'The retry after a pause failed too.');
assert.equal(diagnostic('Матеріал не знайдено Повтор після паузи теж не вдався.'),'Material not found The retry after a pause failed too.');
assert.equal(diagnostic('Матеріал не знайдено. Повтор після паузи теж не вдався.'),'Material not found. The retry after a pause failed too.');
assert.equal(diagnostic('HTTP 504: Перевищено час очікування відповіді провайдера. Повтор після паузи теж не вдався.'),
  'HTTP 504: Provider response timed out. The retry after a pause failed too.');
assert.equal(diagnostic('HTTP 503: Джерело <b>x</b>. Повтор після паузи теж не вдався.'),'HTTP 503: Джерело <b>x</b>. The retry after a pause failed too.');
assert.equal(diagnostic('Матеріал не знайдено Повтор після паузи теж не вдався'),'Матеріал не знайдено Повтор після паузи теж не вдався');
assert.equal(diagnostic('Етап зупинено. Перевірте контекст, конфігурацію й збережені спроби; повтор після паузи теж не вдався.'),
  'Stage stopped. Check context, configuration and saved attempts; the retry after a pause failed too.');
assert.equal(diagnostic('Контекст 9 перевищує ліміт вибраної моделі 8 токенів. Змініть налаштування; повтор після паузи теж не вдався.'),
  'Context 9 exceeds the selected model limit of 8 tokens. Change the settings; the retry after a pause failed too.');
// The memory, copyeditor and plotter errors of stages.py: a failed retry changes their tail; the head is translated on its own.
assert.equal(diagnostic('Помилка пам’яті: Порушено схему пам’яті. Оригінальну відповідь збережено; повтор після паузи теж не вдався.'),'Memory error: The memory schema is violated. The original response was kept; the retry after a pause failed too.');
assert.equal(diagnostic('Помилка пам’яті: Порушено схему пам’яті. Оригінальну відповідь збережено; автоматичного повтору немає.'),'Memory error: The memory schema is violated. The original response was kept; there is no automatic retry.');
assert.equal(diagnostic('Помилка Стиліста: JSON містить повтор ключа. Оригінальну відповідь збережено; повтор після паузи теж не вдався.'),'Copyeditor error: JSON contains a duplicate key. The original response was kept; the retry after a pause failed too.');
assert.equal(diagnostic('Помилка Драматурга: Некоректний JSON: рядок 1, стовпець 2; потрібен один JSON-об’єкт без пояснень. Оригінальну відповідь збережено; повтор після паузи теж не вдався.'),
  'Plotter error: Invalid JSON: line 1, column 2; one JSON object without commentary is required. The original response was kept; the retry after a pause failed too.');
assert.equal(diagnostic('Помилка Драматурга: Некоректний JSON: рядок 1, стовпець 2; потрібен один JSON-об’єкт без пояснень. Оригінальну відповідь збережено; автоматичного повтору немає.'),
  'Plotter error: Invalid JSON: line 1, column 2; one JSON object without commentary is required. The original response was kept; there is no automatic retry.');
setLocale('uk');
assert.equal(diagnostic('HTTP 504: Provider response timed out. The retry after a pause failed too.'),'HTTP 504: Перевищено час очікування відповіді провайдера. Повтор після паузи теж не вдався.');
assert.equal(diagnostic('Material not found. The retry after a pause failed too.'),'Матеріал не знайдено. Повтор після паузи теж не вдався.');
assert.equal(diagnostic('The retry after a pause failed too.'),'Повтор після паузи теж не вдався.');
assert.equal(diagnostic('Copyeditor error: JSON contains a duplicate key. The original response was kept; the retry after a pause failed too.'),'Помилка Стиліста: JSON містить повтор ключа. Оригінальну відповідь збережено; повтор після паузи теж не вдався.');
console.log('Failed retry diagnostics passed');

// R24-MESSAGES-S01 (#723): server texts with parameters and with the retry tail, which is translated on its own.
setLocale('en');
assert.equal(diagnostic('Спершу завершіть попередній етап: brief'),'Finish the previous stage first: brief');
assert.equal(diagnostic('Пам’ять застаріла: спершу оновіть її'),'The memory is outdated: update it first');
assert.equal(diagnostic('Запит перервано або провайдер недоступний. Автоматичного повтору немає.'),'The request was interrupted or the provider is unavailable. No automatic retry.');
assert.equal(diagnostic('Прозу сцени «Ранок» не можна прийняти масово: вона застаріла й після прийняття (needs_review)'),'The prose of the scene “Ранок” cannot be accepted in bulk: it is still outdated after acceptance (needs_review)');
setLocale('uk');
assert.equal(diagnostic('Finish the previous stage first: brief'),'Спершу завершіть попередній етап: brief');
console.log('Server texts passed');

// RATING-002-S01 (#720): the rating block lists its reasons; the page translates each one, as the server does.
const blockedUk=reasons=>`Генерацію заблоковано: сцена має рейтинг сексуального змісту 2, а ${reasons}. Допишіть у картку рядок «Вік: …» (число від 18 або «дорослий»), приберіть персонажа зі складу сцени або позначте сцену рейтингом «сексуальний зміст 0».`;
const blockedEn=reasons=>`Generation blocked: the scene has sexual content rating 2, and ${reasons}. Add an “Age: …” line to the card (a number from 18 or “adult”), remove the character from the scene cast, or mark the scene with the rating “sexual content 0”.`;
for(const [uk,en] of [
  ['персонаж «Bo» молодший за 18','character “Bo” is under 18'],
  ['персонаж «A; character “B» молодший за 18','character “A; character “B” is under 18'],
  ['персонаж «A; персонаж «B» молодший за 18','character “A; персонаж «B” is under 18'],
  ['вік персонажа «Bo» записано в книзі 2, і календар серії не підтверджує, що під час цієї сцени персонаж уже дорослий: допишіть вік на час сцени; персонаж «Ія» не має вказаного віку',
    'the age of character “Bo” is recorded in book 2, and the series calendar does not confirm that the character is already an adult in this scene: add the age at the time of the scene; character “Ія” has no age specified'],
  ['персонаж «Анна; Bo» молодший за 18; персонаж «Борис» не має вказаного віку','character “Анна; Bo” is under 18; character “Борис” has no age specified'],
  ['вік персонажа «Ія» указано лише у відомості, доступній від сцени 3 «Ранок; вечір» (перевірте «Першу сцену доступності»); персонаж «Bo» молодший за 18; і ще 2',
    'the age of character “Ія” is set only in an entry available from scene 3 “Ранок; вечір” (check “First available scene”); character “Bo” is under 18; and 2 more'],
]){
  setLocale('en');assert.equal(diagnostic(blockedUk(uk)),blockedEn(en));
  setLocale('uk');assert.equal(diagnostic(blockedEn(en)),blockedUk(uk));
}
// LINK-FIX: the reason why the rewrite did not start is a diagnostic too.
setLocale('en');
assert.equal(diagnostic('Чернетку з коментарями збережено, але переписування не почалося; натисніть «Виправити автоматично» ще раз. Причина: Роль не налаштовано'),
  'The draft with comments is saved, but the rewrite did not start; press “Fix automatically” again. Reason: Role is not configured');
setLocale('uk');
console.log('Rating block reasons passed');
