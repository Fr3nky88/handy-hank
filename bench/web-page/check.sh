#!/usr/bin/env bash
# Checks for the web-page task, run in the work dir: index.html driven in headless Chrome (playwright-core, as Hank's
# browser tool uses it): adding (trimmed, blank ignored, text shown as text), toggling, deleting, the count, the
# localStorage format, reloads, a list stored before the page opens; no console errors and no network requests.
[ -f index.html ] || { echo "FAIL: index.html is missing"; exit 1; }
pw=${HANDYHANK_PLAYWRIGHT_CORE:-}
[ -d "$pw" ] || pw=$(node -p "require.resolve('playwright-core')" 2>/dev/null | sed 's#\(.*/playwright-core\)/.*#\1#')
[ -d "$pw" ] || pw=$(ls -dt "$HOME"/.npm/_npx/*/node_modules/playwright-core 2>/dev/null | head -n 1)
[ -d "$pw" ] || { echo "FAIL: playwright-core not found"; exit 1; }
chrome=${CHROME:-$(ls /usr/bin/google-chrome /usr/bin/chromium /usr/bin/chromium-browser 2>/dev/null | head -n 1)}
PAGE="file://$PWD/index.html" CHROME="$chrome" NODE_PATH=$(dirname "$pw") timeout 300 node - <<'JS'
const { chromium } = require('playwright-core');
const fails = [];
const errors = [];
const no = (msg) => fails.push(msg);
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

async function open(browser) {
  const page = await (await browser.newContext()).newPage();
  page.setDefaultTimeout(5000);
  page.on('console', (m) => { if (m.type() === 'error') errors.push('console error: ' + m.text()); });
  page.on('pageerror', (e) => errors.push('uncaught exception: ' + e.message));
  page.on('request', (r) => { if (!r.url().startsWith('file:') && !r.url().startsWith('data:')) errors.push('a network request: ' + r.url()); });
  await page.goto(process.env.PAGE);
  return page;
}

async function state(page) {  // what the page shows, and what it stored
  return page.evaluate(() => {
    const items = [...document.querySelectorAll('#todo-list > li')].map((li) => ({
      title: li.querySelector('span.title') ? li.querySelector('span.title').textContent : null,
      done: li.classList.contains('done'),
      checked: li.querySelector('input.toggle') ? li.querySelector('input.toggle').checked : null,
      button: !!li.querySelector('button.delete'),
      html: li.querySelector('span.title') ? li.querySelector('span.title').children.length : 0,
    }));
    let stored;
    try { stored = JSON.parse(localStorage.getItem('todos')); } catch (e) { stored = 'not JSON'; }
    const count = document.querySelector('#count');
    return { items, stored, count: count ? count.textContent.trim().replace(/\s+/g, ' ') : null };
  });
}

async function expect(page, when, want) {  // want: [[title, done], ...]
  const s = await state(page);
  const shown = s.items.map((i) => [i.title, i.done]);
  if (!same(shown, want)) return no(`${when}: the list shows ${JSON.stringify(shown)}, not ${JSON.stringify(want)}`);
  if (s.items.some((i) => i.checked !== i.done)) no(`${when}: a checkbox does not match its item's done state`);
  if (s.items.some((i) => !i.button)) no(`${when}: an item has no button.delete`);
  if (s.items.some((i) => i.html)) no(`${when}: a title is shown as HTML`);
  const stored = Array.isArray(s.stored) ? s.stored.map((t) => [t && t.title, t && t.done]) : s.stored;
  if (!same(stored, want)) no(`${when}: localStorage 'todos' holds ${JSON.stringify(s.stored)}, not that list`);
  const left = want.filter(([, d]) => !d).length;
  const words = `${left} ${left === 1 ? 'item' : 'items'} left`;
  if (s.count !== words) no(`${when}: #count shows ${JSON.stringify(s.count)}, not ${JSON.stringify(words)}`);
}

async function reload(page) {  // Chrome may lose a localStorage write made just before a reload: wait a second
  await page.waitForTimeout(1000);
  await page.reload();
}

async function add(page, text) {
  await page.fill('#new-todo', text);
  await page.press('#new-todo', 'Enter');
  await page.waitForTimeout(100);
}

(async () => {
  const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROME || undefined, args: ['--no-sandbox'] });
  try {
    const page = await open(browser);
    const s0 = await state(page);
    if (s0.items.length || s0.count !== '0 items left') no(`a new page shows ${s0.items.length} items and #count ${JSON.stringify(s0.count)}`);
    await add(page, '  Buy milk  ');
    if (await page.inputValue('#new-todo') !== '') no('the field is not emptied after adding');
    await add(page, '   ');
    await add(page, '<b>Fix</b> the bike & <i>oil</i> it');
    await add(page, 'Call Anna');
    const T = ['Buy milk', '<b>Fix</b> the bike & <i>oil</i> it', 'Call Anna'];
    await expect(page, 'after adding three items and a blank one', [[T[0], false], [T[1], false], [T[2], false]]);
    await page.click('#todo-list > li:nth-child(2) input.toggle');
    await page.waitForTimeout(100);
    await expect(page, 'after ticking the second item', [[T[0], false], [T[1], true], [T[2], false]]);
    await reload(page);
    await expect(page, 'after a reload', [[T[0], false], [T[1], true], [T[2], false]]);
    await page.click('#todo-list > li:nth-child(1) button.delete');
    await page.waitForTimeout(100);
    await expect(page, 'after deleting the first item', [[T[1], true], [T[2], false]]);
    await page.click('#todo-list > li:nth-child(1) input.toggle');
    await page.waitForTimeout(100);
    await page.click('#todo-list > li:nth-child(2) input.toggle');
    await page.waitForTimeout(100);
    await add(page, 'Water the plants');
    await reload(page);
    await expect(page, 'after two more ticks, an item and a reload', [[T[1], false], [T[2], true], ['Water the plants', false]]);

    const other = await open(browser);  // a list stored before the page opens
    const seed = [{ title: 'Read', done: true }, { title: 'Write <p>', done: false }, { title: 'Sleep', done: true }];
    await other.evaluate((s) => localStorage.setItem('todos', JSON.stringify(s)), seed);
    await reload(other);
    await expect(other, 'a list stored before the page opens', seed.map((t) => [t.title, t.done]));
    await other.click('#todo-list > li:nth-child(3) button.delete');
    await other.waitForTimeout(100);
    await expect(other, 'that list after deleting its last item', [['Read', true], ['Write <p>', false]]);
  } catch (e) {
    no('the page could not be driven: ' + e.message.split('\n')[0]);
  }
  await browser.close();
  for (const e of [...new Set(errors)]) no(e);
  for (const f of fails) console.log('FAIL: ' + f);
  process.exit(fails.length ? 1 : 0);
})();
JS
