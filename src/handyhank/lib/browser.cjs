// Browser testuale per il modello locale: apre un URL, esegue azioni in sequenza e restituisce
// titolo, URL finale, esito delle azioni, errori di console/rete e l'albero di accessibilita' della pagina.
// Uso: node browser.cjs '<json {url, actions:[{action,selector,text,ms}], screenshot}>'
const { chromium } = require('playwright-core');

(async () => {
  const req = JSON.parse(process.argv[2]);
  const out = { console: [], steps: [] };
  const b = await chromium.launch({ headless: true, executablePath: process.env.CHROME || undefined, args: ['--no-sandbox'] });
  const p = await (await b.newContext()).newPage();
  p.on('console', m => { if (['error', 'warning'].includes(m.type())) out.console.push(m.type() + ': ' + m.text()); });
  p.on('pageerror', e => out.console.push('error: eccezione non gestita: ' + e.message));
  p.on('requestfailed', r => out.console.push('richiesta fallita: ' + r.url() + ' ' + ((r.failure() || {}).errorText || '')));
  p.on('response', r => { if (r.status() >= 400) out.console.push('HTTP ' + r.status() + ' ' + r.url()); });
  try {
    await p.goto(req.url, { waitUntil: 'networkidle', timeout: 45000 });
    for (const a of (req.actions || [])) {
      const what = a.action + ' ' + (a.selector || a.text || a.ms || '');
      try {
        const loc = a.selector ? p.locator(a.selector).first() : null;
        if (a.action === 'click') await loc.click({ timeout: 10000 });
        else if (a.action === 'fill') await loc.fill(a.text || '', { timeout: 10000 });
        else if (a.action === 'press') { if (loc) await loc.press(a.text); else await p.keyboard.press(a.text); }
        else if (a.action === 'select') await loc.selectOption(a.text, { timeout: 10000 });
        else if (a.action === 'goto') await p.goto(a.text, { waitUntil: 'networkidle', timeout: 45000 });
        else if (a.action === 'wait') await p.waitForTimeout(a.ms || 1000);
        else if (a.action === 'wait_for') await loc.waitFor({ timeout: a.ms || 10000 });
        else throw new Error('azione sconosciuta (usa click, fill, press, select, goto, wait, wait_for)');
        await p.waitForLoadState('networkidle', { timeout: 10000 }).catch(() => {});
        out.steps.push('OK ' + what);
      } catch (e) { out.steps.push('ERRORE ' + what + ': ' + e.message.split('\n')[0]); }
    }
    out.url = p.url();
    out.title = await p.title();
    out.aria = await p.locator('body').ariaSnapshot({ timeout: 10000 }).catch(e => 'albero non disponibile: ' + e.message);
    if (req.screenshot) { await p.screenshot({ path: req.screenshot, fullPage: true }); out.screenshot = req.screenshot; }
  } catch (e) { out.error = e.message.split('\n')[0]; }
  await b.close();
  process.stdout.write(JSON.stringify(out));
})();
