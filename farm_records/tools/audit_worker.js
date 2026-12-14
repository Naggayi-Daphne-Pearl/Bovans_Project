// Playwright audit of the Worker UI. Run through the Playwright MCP `browser_run_code_unsafe` tool
// (filename=farm_records/tools/audit_worker.js) with the dev server on :8000 and the demo worker seeded.
// Checks per viewport: no console errors, no off-origin requests, first-load gzip payload < 15 KB per
// screen, no horizontal overflow, plus screenshots incl. offline "Saved on phone" and recovery.
async (page) => {
  const BASE = 'http://127.0.0.1:8000';
  const OUT = '/Users/daphnenaggayi/Downloads/bovans/farm_records/design_review';
  const SIZES = { phone: { width: 360, height: 740 }, tablet: { width: 768, height: 1024 }, desktop: { width: 1280, height: 800 } };
  const ctx = page.context();
  const report = { viewports: {}, payload: {}, problems: [] };
  let phase = 'online', consoleErrors = [], external = [], offlineNoise = 0;

  page.on('console', (m) => {
    if (m.type() !== 'error') return;
    if (phase === 'offline' && /ERR_INTERNET_DISCONNECTED|Failed to fetch|net::ERR/.test(m.text())) { offlineNoise++; return; }
    consoleErrors.push(`[${phase}] ${m.text()}`);
  });
  page.on('pageerror', (e) => consoleErrors.push(`[${phase}] pageerror: ${e.message}`));
  page.on('request', (r) => { const u = new URL(r.url()); if (!/^(127\.0\.0\.1|localhost)$/.test(u.hostname) && !/^(data|blob|about|chrome-error)/.test(u.protocol)) external.push(r.url()); });

  // gzip size measured in the page with CompressionStream (the audit sandbox has no zlib)
  async function payload(path) {
    return page.evaluate(async (paths) => {
      const gzLen = async (url) => {
        const buf = await (await fetch(url, { credentials: 'same-origin', cache: 'no-store' })).arrayBuffer();
        const out = await new Response(new Blob([buf]).stream().pipeThrough(new CompressionStream('gzip'))).arrayBuffer();
        return out.byteLength;
      };
      const parts = { html: await gzLen(paths[0]) };
      for (const a of paths.slice(1)) parts[a.split('/').pop()] = await gzLen(a);
      parts.total = Object.values(parts).reduce((x, y) => x + y, 0);
      return parts;
    }, [path, '/static/css/farm.css', '/static/js/queue.js', '/static/manifest.json', '/static/icon.svg']);
  }
  const overflow = () => page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
  const shot = (name) => page.screenshot({ path: `${OUT}/${name}.png`, fullPage: true });

  for (const [vp, size] of Object.entries(SIZES)) {
    await ctx.setOffline(false); phase = 'online';
    await ctx.clearCookies();
    await page.setViewportSize(size);
    const v = (report.viewports[vp] = { overflow: {} });

    await page.goto(BASE + '/login/');
    await page.evaluate(() => { try { localStorage.clear(); } catch (e) {} });
    v.overflow.login = await overflow(); await shot(`${vp}-1-login`);
    if (vp === 'phone') report.payload.login = await payload('/login/');
    await page.fill('#phone', '0700 000 001'); await page.fill('#pin', '1234');
    await page.click('form[action="/login/"] button[type=submit]');
    await page.waitForURL(BASE + '/');

    // prime the service worker cache while online
    for (let i = 0; i < 2; i++) for (const p of ['/', '/batch/1/daily/', '/batch/2/daily/', '/batch/1/weekly/', '/recent/']) { await page.goto(BASE + p); await page.waitForTimeout(150); }

    await page.goto(BASE + '/'); v.overflow.today = await overflow(); await shot(`${vp}-2-today`);
    await page.goto(BASE + '/batch/1/daily/'); await page.fill('#trays', '13'); await page.click('[data-step=trays][data-delta="1"]');            // stepper: 13 -> 14
    await page.fill('#loose_eggs', '7'); await page.fill('#avg_egg_weight_g', '63'); await page.click('[data-step=avg_egg_weight_g][data-delta="0.5"]'); // 63 -> 63.5
    v.stepperWeight = await page.inputValue('#avg_egg_weight_g'); v.dots = await page.locator('#dots i.on').count();
    v.totalReadout = await page.textContent('#total'); v.overflow.daily = await overflow(); await shot(`${vp}-3-daily-entry`);
    const t0 = Date.now();
    await page.click('#savebtn');
    await page.waitForSelector('#saved:not(.hide)');
    v.instantPanelMs = Date.now() - t0;
    await page.waitForSelector('#saved .ic.ok', { timeout: 10000 });
    v.savedOnlineText = (await page.textContent('#saved h2')).trim(); await shot(`${vp}-4-saved-online`);

    await page.goto(BASE + '/batch/1/weekly/'); v.overflow.weekly = await overflow(); await shot(`${vp}-5-weekly`);
    await page.goto(BASE + '/recent/'); v.overflow.recent = await overflow(); await shot(`${vp}-6-recent`);

    // offline submission and recovery
    phase = 'offline'; await ctx.setOffline(true);
    await page.goto(BASE + '/batch/2/daily/');
    await page.fill('#trays', '12'); await page.fill('#loose_eggs', '3'); await page.fill('#avg_egg_weight_g', '62.8'); await page.click('[data-step=deaths][data-delta="1"]');
    await page.click('#savebtn');
    await page.waitForSelector('#saved .ic.wait', { timeout: 10000 }); await page.waitForTimeout(1500);
    v.offlineText = (await page.textContent('#saved h2')).trim(); await shot(`${vp}-7-saved-on-phone`);
    await page.goto(BASE + '/'); await page.waitForTimeout(600);
    v.offlinePill = (await page.textContent('#sync')).trim(); await shot(`${vp}-8-today-offline-queued`);
    phase = 'online'; await ctx.setOffline(false);
    await page.evaluate(() => FarmQueue.flush()); await page.waitForTimeout(1200);
    await page.goto(BASE + '/'); await page.waitForTimeout(500);
    v.afterSyncPill = (await page.textContent('#sync')).trim(); await shot(`${vp}-9-today-synced`);
  }

  await page.goto(BASE + '/');
  for (const p of ['/', '/batch/1/daily/', '/batch/1/weekly/', '/recent/']) report.payload[p] = await payload(p);
  report.consoleErrors = consoleErrors; report.externalRequests = external; report.offlineNetworkNoise = offlineNoise;
  const over = Object.entries(report.viewports).filter(([, v]) => Object.values(v.overflow).some(Boolean)).map(([k]) => k);
  if (over.length) report.problems.push('horizontal overflow at ' + over.join(','));
  for (const [k, p] of Object.entries(report.payload)) if (p.total > 15360) report.problems.push(`${k} payload ${p.total} B gz`);
  if (consoleErrors.length) report.problems.push('console errors');
  if (external.length) report.problems.push('external requests');
  return JSON.stringify(report, null, 1);
}
