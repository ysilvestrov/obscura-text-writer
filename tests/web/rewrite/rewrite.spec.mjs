import {test, expect} from '../../../frontend/browser-test.mjs';
test.use({locale: 'uk-UA'});

const A = 'Над морем повільно сідало сонце, і старий маяк на краю пристані засвітився раніше, ніж звичайно. Доглядачка піднялася сходами, протерла скло й довго дивилася на порожню затоку.';
const B = 'Уранці прийшов лист без зворотної адреси. У ньому був лише один рядок, написаний олівцем, і стара фотографія, на якій вона не впізнала ні себе, ні пристані, ні того дня.';
const TEXT = `${A}\n\n***\n\n${B}`;
const NOT_SAVED = 'Браузер не зберігає переписування: якщо закрити вкладку, написане зникне.';

const start = async (page, text = TEXT) => {
  await page.goto('/');
  await page.locator('#source').fill(text);
  await page.locator('#start').click();
  await expect(page.locator('#write-screen')).toBeVisible();
};
const write = async (page, text) => { await page.locator('#author').click(); await page.keyboard.type(text); };
const confirm = page => page.locator('#confirm-yes').click();
// The whole TEXT rewritten, on the result screen.
const complete = async page => {
  await start(page);
  await write(page, 'Перший блок.');
  await page.keyboard.press('Control+Enter');
  await page.keyboard.press('Control+Enter');
  await write(page, 'Другий блок.');
  await page.keyboard.press('Control+Enter');
  await expect(page.locator('#result-screen')).toBeVisible();
};

test('S01 the whole way: read, write, finish, copy', async ({page, context}) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  await page.goto('/');
  await expect(page.locator('#start')).toBeDisabled();
  await page.locator('#source').fill('   \n ');
  await expect(page.locator('#start')).toBeDisabled();
  await page.locator('#source').fill(TEXT);
  await page.locator('#start').click();
  await expect(page.locator('#progress')).toHaveText('Блок 1 з 3 · написано 0, пропущено 0');
  await expect(page.locator('#source-block')).toHaveText(A);
  await expect(page.locator(`#${test.info().project.metadata.opens}`)).toBeFocused();
  await expect(page.locator('#finish')).toBeDisabled();
  await write(page, 'Сонце сіло, маяк світив.');
  await expect(page.locator('#source-box')).toBeHidden();
  await page.keyboard.press('Control+Enter');
  await expect(page.locator('#separator-note')).toBeVisible();
  await page.keyboard.press('Control+Enter');
  await expect(page.locator('#progress')).toHaveText('Блок 3 з 3 · написано 1, пропущено 0');
  await write(page, 'Уранці прийшов лист без підпису.');
  await page.keyboard.press('Control+Enter');
  await expect(page.locator('#result-title')).toBeFocused();
  await expect(page.locator('#result')).toHaveValue('Сонце сіло, маяк світив.\n\n***\n\nУранці прийшов лист без підпису.');
  // Six four-word runs in nine words; the only one the original has is «уранці прийшов лист без».
  await expect(page.locator('#stats')).toHaveText('Переписано блоків: 2 з 2 (пропущено 0). Дослівний збіг з оригіналом: 17 %. Проблисків: 0 (0 с). Заблоковано вставок: 0.');
  await page.locator('#copy').click();
  await expect(page.locator('#notice')).toHaveText('Скопійовано.');
  expect((await page.evaluate(() => navigator.clipboard.readText())).replaceAll('\r\n', '\n')).toBe('Сонце сіло, маяк світив.\n\n***\n\nУранці прийшов лист без підпису.');
  // Copied, so nothing is asked.
  await page.locator('#another').click();
  await expect(page.locator('#start-screen')).toBeVisible();
  await expect(page.locator('#source')).toHaveValue('');
});

test('S02 a peek by key, by button and one cut short by losing focus', async ({page}) => {
  await page.clock.install({time: new Date('2026-12-29T10:00:00')});
  await start(page, A);
  await page.clock.pauseAt(new Date('2026-12-29T11:00:00'));
  // Before the first letter the original is on the screen: Tab does nothing.
  await page.locator('#author').focus();
  await page.keyboard.press('Tab');
  await expect(page.locator('#author')).toBeFocused();
  await page.keyboard.type('Моє');
  await page.keyboard.down('Tab');
  await expect(page.locator('#source-block')).toBeVisible();
  await expect(page.locator('#author-box')).toBeHidden();
  await page.keyboard.type('зайве');
  await page.clock.runFor(1000);
  await page.keyboard.up('Tab');
  await expect(page.locator('#source-box')).toBeHidden();
  await expect(page.locator('#author')).toBeFocused();
  await expect(page.locator('#author')).toHaveValue('Моє');
  await page.locator('#peek').dispatchEvent('pointerdown', {pointerId: 1});
  await expect(page.locator('#source-block')).toBeVisible();
  await page.clock.runFor(2000);
  await page.locator('#peek').dispatchEvent('pointerup', {pointerId: 1});
  await expect(page.locator('#source-box')).toBeHidden();
  // The window loses focus while Tab is down; the key is released later: one peek, one count of time.
  await page.keyboard.down('Tab');
  await page.clock.runFor(3000);
  await page.evaluate(() => window.dispatchEvent(new Event('blur')));
  await expect(page.locator('#source-box')).toBeHidden();
  await page.clock.runFor(4000);
  await page.keyboard.up('Tab');
  await page.locator('#finish').click();
  await expect(page.locator('#stats')).toContainText('Проблисків: 3 (6 с).');
});

test('S03 pasting and copying the original are off', async ({page, context}) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  await start(page, A);
  await page.evaluate(() => navigator.clipboard.writeText('чуже'));
  await write(page, 'Моє');
  await page.keyboard.press('Control+V');
  await page.keyboard.press('Control+V');
  await expect(page.locator('#notice')).toHaveText('Вставка вимкнена: тут пишемо своїми словами.');
  await expect(page.locator('#author')).toHaveValue('Моє');
  expect(await page.locator('#source-block').evaluate(node => node.dispatchEvent(new Event('copy', {bubbles: true, cancelable: true})))).toBe(false);
  await page.locator('#finish').click();
  await expect(page.locator('#stats')).toContainText('Заблоковано вставок: 2.');
});

test('S04 skipped blocks and a removed separator are confirmed and left out', async ({page}) => {
  await start(page);
  await page.locator('#skip').click();
  await expect(page.locator('#skipped-note')).toBeVisible();
  await expect(page.locator('#author-box')).toBeHidden();
  await page.locator('#next').click();
  await page.locator('#separator-toggle').click();
  await expect(page.locator('#removed-note')).toBeVisible();
  await page.locator('#next').click();
  await write(page, 'Лише другий блок.');
  await page.locator('#finish').click();
  await expect(page.locator('#confirm-text')).toHaveText('Пропущено блоків: 1. У готовому тексті їх не буде.');
  await page.locator('#confirm-no').click();
  await expect(page.locator('#write-screen')).toBeVisible();
  await page.locator('#finish').click();
  await confirm(page);
  await expect(page.locator('#result')).toHaveValue('Лише другий блок.');
});

test('S05 a reload keeps the rewrite and the result', async ({page}) => {
  await start(page);
  await write(page, 'Перший блок.');
  await page.keyboard.press('Control+Enter');
  await page.keyboard.press('Control+Enter');
  await page.reload();
  await expect(page.locator('#start-screen')).toBeVisible();
  await page.locator('#resume').click();
  await expect(page.locator('#progress')).toHaveText('Блок 3 з 3 · написано 1, пропущено 0');
  await write(page, 'Другий блок.');
  await page.locator('#finish').click();
  await expect(page.locator('#result')).toHaveValue('Перший блок.\n\n***\n\nДругий блок.');
  await page.reload();
  await expect(page.locator('#result')).toHaveValue('Перший блок.\n\n***\n\nДругий блок.');
  // Back to editing: the same place, the text can change.
  await page.locator('#edit').click();
  await expect(page.locator('#author')).toHaveValue('Другий блок.');
  await page.keyboard.press('Control+End');
  await page.keyboard.type(' Ще.');
  await page.locator('#finish').click();
  await expect(page.locator('#result')).toHaveValue('Перший блок.\n\n***\n\nДругий блок. Ще.');
});

test('S05 a broken record does not stop the page', async ({page}) => {
  await page.goto('/');
  await page.evaluate(() => localStorage.setItem('ghost:page:text', '{"version":1,"blocks":[]}'));
  await page.reload();
  await expect(page.locator('#resume-box')).toBeHidden();
  await page.locator('#source').fill(A);
  await page.locator('#start').click();
  await expect(page.locator('#source-block')).toHaveText(A);
});

test('S06 a new text replaces an unfinished rewrite only after a yes', async ({page}) => {
  await start(page);
  await write(page, 'Перший блок.');
  await page.reload();
  await page.locator('#source').fill(B);
  await page.locator('#start').click();
  await expect(page.locator('#confirm-text')).toHaveText('Почати з нового тексту? Незавершене переписування буде видалено.');
  await page.locator('#confirm-no').click();
  await expect(page.locator('#resume-box')).toBeVisible();
  await page.locator('#start').click();
  await confirm(page);
  await expect(page.locator('#source-block')).toHaveText(B);
  await expect(page.locator('#author')).toHaveValue('');
});

test('S06 cancel deletes the rewrite and gives the original back', async ({page}) => {
  await start(page);
  await write(page, 'Перший блок.');
  await page.locator('#cancel').click();
  await page.locator('#confirm-no').click();
  await expect(page.locator('#author')).toHaveValue('Перший блок.');
  await page.locator('#cancel').click();
  await confirm(page);
  await expect(page.locator('#start-screen')).toBeVisible();
  await expect(page.locator('#source')).toHaveValue(TEXT);
  await expect(page.locator('#resume-box')).toBeHidden();
  expect(await page.evaluate(() => localStorage.length)).toBe(0);
});

test('S06 another text after an uncopied result is asked about', async ({page}) => {
  await complete(page);
  await page.locator('#another').click();
  await expect(page.locator('#confirm-text')).toHaveText('Ви не скопіювали готовий текст. Видалити його?');
  await page.locator('#confirm-no').click();
  await expect(page.locator('#result')).toHaveValue('Перший блок.\n\n***\n\nДругий блок.');
  await page.locator('#another').click();
  await confirm(page);
  await expect(page.locator('#start-screen')).toBeVisible();
  await expect(page.locator('#source')).toHaveValue('');
  expect(await page.evaluate(() => localStorage.length)).toBe(0);
});

test('S07 without storage the page works and says what is lost', async ({page}) => {
  await page.addInitScript(() => Object.defineProperty(window, 'localStorage', {get() { throw new DOMException('denied', 'SecurityError'); }}));
  await start(page, A);
  await expect(page.locator('#notice')).toHaveText(NOT_SAVED);
  await write(page, 'Моє.');
  await page.locator('#finish').click();
  await expect(page.locator('#result')).toHaveValue('Моє.');
});

test('S07 storage that fills up midway is told about once', async ({page}) => {
  await start(page, A);
  await expect(page.locator('#notice')).toHaveText('');
  await page.evaluate(() => { Storage.prototype.setItem = () => { throw new DOMException('full', 'QuotaExceededError'); }; });
  await write(page, 'М');
  await expect(page.locator('#notice')).toHaveText(NOT_SAVED);
  await page.locator('#notice').evaluate(node => { node.textContent = ''; });
  await page.locator('#author').pressSequentially('оє.');
  await expect(page.locator('#author')).toHaveValue('Моє.');
  await expect(page.locator('#notice')).toHaveText('');
});

test('S08 a refused clipboard selects the text', async ({page}) => {
  await complete(page);
  await page.evaluate(() => { navigator.clipboard.writeText = () => Promise.reject(new Error('denied')); });
  await page.locator('#copy').click();
  await expect(page.locator('#notice')).toHaveText('Браузер не дав скопіювати. Текст виділено: натисніть Ctrl+C (на Mac — Cmd+C).');
  expect(await page.locator('#result').evaluate(node => node.value.slice(node.selectionStart, node.selectionEnd))).toBe('Перший блок.\n\n***\n\nДругий блок.');
});

test('S09 the policy is served and nothing is requested while writing', async ({page}) => {
  const errors = [];
  page.on('console', message => { if (message.type() === 'error') errors.push(message.text()); });
  page.on('pageerror', error => errors.push(error.message));
  const response = await page.goto('/');
  expect(response.headers()['content-security-policy']).toBe("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'none'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'");
  await page.waitForLoadState('networkidle');
  const requests = [];
  page.on('request', request => requests.push(request.url()));
  await page.locator('#source').fill(A);
  await page.locator('#start').click();
  await write(page, 'Моє.');
  await page.locator('#finish').click();
  await page.locator('#copy').click();
  await expect(page.locator('#notice')).not.toHaveText('');
  expect(requests).toEqual([]);
  expect(errors).toEqual([]);
  // The browser itself refuses to send.
  expect(await page.evaluate(() => fetch('/robots.txt').then(() => 'sent', () => 'refused'))).toBe('refused');
});

test('S10 the English page and a rewrite shared by both languages', async ({page}) => {
  await start(page);
  await write(page, 'Перший блок.');
  await page.goto('/en/');
  await expect(page.locator('h1').first()).toHaveText('Rewrite it in your own words');
  await page.locator('#resume').click();
  await expect(page.locator('#progress')).toHaveText('Block 1 of 3 · written 1, skipped 0');
  await expect(page.locator('footer a').first()).toHaveAttribute('href', 'https://obscurawriter.com/en/?utm_source=rewrite');
});

test('S11 a held Ctrl+Enter moves one block; Esc frees Tab', async ({page}) => {
  await start(page);
  await write(page, 'Перший блок.');
  await page.keyboard.down('Control');
  await page.keyboard.down('Enter');
  await page.keyboard.down('Enter');
  await page.keyboard.up('Enter');
  await page.keyboard.up('Control');
  await expect(page.locator('#progress')).toHaveText('Блок 2 з 3 · написано 1, пропущено 0');
  await page.locator('#back').click();
  await page.locator('#author').focus();
  // Esc goes on to the buttons after the field; Tab walks them.
  await page.keyboard.press('Escape');
  await expect(page.locator('#peek')).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(page.locator('#skip')).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(page.locator('#next')).toBeFocused();
});

test('S06 a held Enter never says yes', async ({page}) => {
  await start(page);
  await write(page, 'Перший блок.');
  await page.locator('#cancel').focus();
  for (let i = 0; i < 6; i++) await page.keyboard.down('Enter');
  await page.keyboard.up('Enter');
  await expect(page.locator('#confirm-no')).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.locator('#confirm')).toBeHidden();
  await expect(page.locator('#author')).toHaveValue('Перший блок.');
});

test('S06 a full storage does not bring the replaced rewrite back', async ({page}) => {
  await start(page);
  await write(page, 'Перший блок.');
  await page.reload();
  await page.locator('#source').fill(B);
  await page.evaluate(() => { Storage.prototype.setItem = () => { throw new DOMException('full', 'QuotaExceededError'); }; });
  await page.locator('#start').click();
  await confirm(page);
  await expect(page.locator('#source-block')).toHaveText(B);
  expect(await page.evaluate(() => localStorage.length)).toBe(0);
});

test('S07 leaving unkept writing is asked about, also after an earlier copy', async ({page}) => {
  await page.addInitScript(() => Object.defineProperty(window, 'localStorage', {get() { throw new DOMException('denied', 'SecurityError'); }}));
  const stays = () => page.evaluate(() => { const event = new Event('beforeunload', {cancelable: true}); window.dispatchEvent(event); return event.defaultPrevented; });
  await page.goto('/');
  expect(await stays()).toBe(false);
  await start(page, A);
  await write(page, 'Моє.');
  expect(await stays()).toBe(true);
  await page.locator('#finish').click();
  await page.evaluate(() => { navigator.clipboard.writeText = () => Promise.resolve(); });
  await page.locator('#copy').click();
  await expect(page.locator('#notice')).toHaveText('Скопійовано.');
  expect(await stays()).toBe(false);
  await page.locator('#edit').click();
  await write(page, ' Ще.');
  expect(await stays()).toBe(true);
});

test('S07 a removed separator after a copy is unkept work too', async ({page}) => {
  await page.addInitScript(() => Object.defineProperty(window, 'localStorage', {get() { throw new DOMException('denied', 'SecurityError'); }}));
  const stays = () => page.evaluate(() => { const event = new Event('beforeunload', {cancelable: true}); window.dispatchEvent(event); return event.defaultPrevented; });
  await complete(page);
  await page.evaluate(() => { navigator.clipboard.writeText = () => Promise.resolve(); });
  await page.locator('#copy').click();
  await expect(page.locator('#notice')).toHaveText('Скопійовано.');
  await page.locator('#edit').click();
  await page.locator('#back').click();
  await page.locator('#separator-toggle').click();
  await expect(page.locator('#removed-note')).toBeVisible();
  expect(await stays()).toBe(true);
});

test('S02 a peek ends wherever the key is released, and by Space on the button', async ({page}) => {
  await start(page, A);
  await write(page, 'Моє');
  await page.keyboard.down('Tab');
  await expect(page.locator('#cancel')).toBeDisabled();
  await page.evaluate(() => document.activeElement.blur());
  await page.keyboard.up('Tab');
  await expect(page.locator('#source-box')).toBeHidden();
  await page.locator('#peek').focus();
  await page.keyboard.down('Space');
  await expect(page.locator('#source-block')).toBeVisible();
  await page.keyboard.up('Space');
  await expect(page.locator('#source-box')).toBeHidden();
  await page.locator('#finish').click();
  await expect(page.locator('#stats')).toContainText('Проблисків: 2 (');
});

test('S11 a held Enter on the start button does not hide the first block', async ({page}) => {
  await page.goto('/');
  await page.locator('#source').fill(A);
  await page.locator('#start').focus();
  await page.keyboard.down('Enter');
  await expect(page.locator('#write-screen')).toBeVisible();
  await page.locator('#author').focus();
  await page.keyboard.down('Enter');
  await page.keyboard.up('Enter');
  await expect(page.locator('#source-block')).toBeVisible();
  await expect(page.locator('#author')).toHaveValue('');
});

for (const [width, height] of [[360, 740], [360, 400], [1366, 650]]) test(`S11 a block opens at its first line, ${width}x${height}`, async ({page}) => {
  await page.setViewportSize({width, height});
  const top = () => page.locator('#source-box').evaluate(node => Math.round(node.getBoundingClientRect().top) >= 0);
  await start(page, `${A} ${B}\n\n${B} ${A}`);
  expect(await top()).toBe(true);
  await write(page, 'Моє.');
  await page.locator('#next').click();
  await expect(page.locator('#source-block')).toHaveText(`${B} ${A}`);
  expect(await top()).toBe(true);
});

test('S11 a text of separators only is refused', async ({page}) => {
  await page.goto('/');
  await page.locator('#source').fill('***\n\n---');
  await page.locator('#start').click();
  await expect(page.locator('#notice')).toHaveText('У цьому тексті немає що переписувати.');
  await expect(page.locator('#start-screen')).toBeVisible();
});

test('S11 every screen fits 360 px', async ({page}) => {
  await page.setViewportSize({width: 360, height: 740});
  const overflow = () => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  await page.goto('/');
  expect(await overflow()).toBe(0);
  await page.screenshot({path: test.info().outputPath('start.png'), fullPage: true});
  await start(page, `${A} ${'довгеслово'.repeat(30)}`);
  expect(await overflow()).toBe(0);
  await page.screenshot({path: test.info().outputPath('write.png'), fullPage: true});
  await write(page, 'Моє.');
  await page.locator('#finish').click();
  expect(await overflow()).toBe(0);
  await page.screenshot({path: test.info().outputPath('result.png'), fullPage: true});
});
