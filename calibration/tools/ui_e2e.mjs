// Headless end-to-end test of the phone web app against a local server and
// the simulator in follow mode (it renders every call the page emits from a
// random position and streams it like the device).
//
//   PACAL_URL=http://127.0.0.1:8091 PLAYWRIGHT_DIR=/path/to/node_modules node calibration/tools/ui_e2e.mjs <outdir>
//   (deployed: PACAL_ACCESS_KEY_FILE=<file with an access key> to sign in first)
//
// The server must run with PACAL_DEV_NO_AUTH=1 and `pacal-sim follow` must be
// streaming to it. Writes screenshots and ui-e2e.json to <outdir>.
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';

const require = createRequire(path.join(process.env.PLAYWRIGHT_DIR || '.', 'x.js'));
const { chromium } = require('playwright');
const url = process.env.PACAL_URL || 'http://127.0.0.1:8091';
const out = process.argv[2] || '.';
fs.mkdirSync(out, { recursive: true });
const log = { console: [], errors: [], steps: [] };
const step = (s) => { log.steps.push(`${new Date().toISOString()} ${s}`); console.log(s); };

const browser = await chromium.launch({ args: ['--autoplay-policy=no-user-gesture-required'] });
const page = await browser.newPage({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 });
page.on('console', (m) => log.console.push(`${m.type()}: ${m.text()}`));
page.on('pageerror', (e) => log.errors.push(String(e)));
await page.goto(url);
if (process.env.PACAL_ACCESS_KEY_FILE) {
  // Sign in with an access key read from a file (never logged).
  await page.waitForSelector('#codeform:not(.hidden)', { timeout: 15000 });
  await page.fill('#code', fs.readFileSync(process.env.PACAL_ACCESS_KEY_FILE, 'utf8').trim());
  await Promise.all([page.waitForNavigation(), page.click('#codeform button')]);
  step('signed in with access key');
}
await page.waitForSelector('#app:not(.hidden)', { timeout: 15000 });
step('app visible');
await page.waitForFunction(() => document.getElementById('devpill').textContent.includes('streaming'), null, { timeout: 30000 });
step('device streaming: ' + await page.textContent('#devdetail'));
await page.fill('#duration', process.env.PACAL_MINUTES || '0.75');
await page.fill('#interval', '1.0');
await page.waitForFunction(() => document.getElementById('sync').textContent.includes('round trip'), null, { timeout: 15000 });
step(await page.textContent('#sync'));
await page.click('#startbtn');
step('started');
await page.waitForTimeout(25000);
step('run: ' + await page.textContent('#runstate'));
step('latest: ' + await page.textContent('#latest'));
await page.screenshot({ path: path.join(out, 'ui-running.png'), fullPage: false });
await page.locator('#skycard').screenshot({ path: path.join(out, 'ui-sky.png') });
await page.waitForFunction(() => /Result saved|finished/.test(document.getElementById('runstate').textContent), null, { timeout: 150000 });
step('final: ' + await page.textContent('#runstate'));
step('verdict: ' + await page.textContent('#verdict'));
step('checks: ' + await page.textContent('#checks'));
const rows = await page.$$eval('#caltable tr', (r) => r.map((x) => x.innerText.replace(/\s+/g, ' ')));
step('calibration rows: ' + rows.length);
rows.forEach((r) => step('  ' + r));
const json = await page.getAttribute('#dljson', 'href');
step('json link: ' + json);
const res = await page.evaluate(async (h) => (await fetch(h)).json(), json);
step(`result: ${res.solution.n_calls_used} calls, sigma ${res.solution.sigma_us.toFixed(3)} us, verdict ${res.coverage.verdict}`);
await page.screenshot({ path: path.join(out, 'ui-final.png'), fullPage: true });
// Sign out so no UI session is left behind.
await page.evaluate(async () => { await fetch('/auth/logout', { method: 'POST', credentials: 'same-origin' }); });
log.ok = rows.length === 9 && log.errors.length === 0;
fs.writeFileSync(path.join(out, 'ui-e2e.json'), JSON.stringify(log, null, 2));
await browser.close();
step(log.ok ? 'UI E2E PASS' : 'UI E2E FAIL');
process.exit(log.ok ? 0 : 1);
