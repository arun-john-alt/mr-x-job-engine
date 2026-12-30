// End-to-end checks in headless Chrome, for a local build or the live site. Not part of `node --test`: it needs Chrome.
//   python3 scripts/build.py && python3 -m http.server 8840 --bind 127.0.0.1 --directory dist
//   node tests/browser/checks.mjs http://127.0.0.1:8840 <folder for screenshots> [debugging port]
// It covers decisions while the toast is up, a role address typed over an open role, phone layout, old data and a failed first load.
import {launch, sleep} from './cdp.mjs';
import {mkdirSync, rmSync} from 'node:fs';

const base = process.argv[2].replace(/\/$/, '');
const shots = process.argv[3];
const port = Number(process.argv[4] || 9360);
const origin = new URL(base).origin;
mkdirSync(shots, {recursive: true});
const profile = `${shots}/profile-${Date.now()}`;
const chrome = await launch({port, profile});
const out = [];
const errors = [];
const say = (ok, name, detail = '') => { out.push(`${ok ? 'PASS' : 'FAIL'} ${name}${detail ? ` | ${detail}` : ''}`); };

async function fresh(options, before) {
  const page = await chrome.page(options);
  if (before) await before(page);
  return page;
}
const ready = page => page.waitFor(`document.querySelectorAll('#content article').length > 0 && !document.getElementById('loader')?.offsetParent`, 20000).catch(() => page.waitFor(`document.querySelectorAll('#content article').length > 0`, 5000));
// A real mouse click at the centre of the first visible button under `scope` whose text matches.
async function clickText(page, scope, pattern) {
  const point = await page.eval(`(() => { const re = new RegExp(${JSON.stringify(pattern)}); const root = document.querySelector(${JSON.stringify(scope)}); if (!root) return null;
    for (const el of root.querySelectorAll('button, a')) { const text = (el.innerText || el.getAttribute('aria-label') || '').trim().replace(/\\s+/g, ' '); const r = el.getBoundingClientRect();
      if (re.test(text) && r.width > 0 && r.height > 0) return {x: r.x + r.width / 2, y: r.y + r.height / 2, text}; } return null; })()`);
  if (!point) throw new Error(`no button ${pattern} in ${scope}`);
  for (const type of ['mouseMoved', 'mousePressed', 'mouseReleased']) await page.send('Input.dispatchMouseEvent', {type, x: point.x, y: point.y, button: type === 'mouseMoved' ? 'none' : 'left', clickCount: type === 'mouseMoved' ? 0 : 1});
  return point;
}
const store = (page, key) => page.eval(`localStorage.getItem(${JSON.stringify(key)})`);
const collect = page => { errors.push(...page.log.errors, ...page.log.console.filter(entry => entry.type === 'error').map(entry => entry.text)); };

try {
  // 1. Desktop: the toast must not swallow the next decision in the review deck.
  let page = await fresh({width: 1440, height: 900});
  await page.goto(`${base}/#/`); await ready(page);
  await clickText(page, 'body', '^Review \\d+ roles'); await page.waitFor(`document.getElementById('deck')?.open`); await sleep(700);
  const progress = [];
  for (const button of ['.deck-pass', '.deck-save', '.deck-pass', '.deck-save']) {
    await page.click(`#deck ${button}`); await sleep(900);
    progress.push(await page.eval(`(document.getElementById('deck').innerText.match(/(\\d+) of \\d+ reviewed/) || [])[1] || null`));
  }
  say(progress.join(',') === '1,2,3,4', 'deck decisions at 1440 with the toast up', `progress ${progress.join(',')}`);
  await page.screenshot(`${shots}/deck-1440.png`);
  collect(page); await page.close();

  // 1b. Desktop role file: Save, Next, Pass within the toast's life.
  page = await fresh({width: 1440, height: 900});
  await page.send('Storage.clearDataForOrigin', {origin, storageTypes: 'local_storage'});
  await page.goto(`${base}/#/`); await ready(page);
  const ids = await page.eval(`[...document.querySelectorAll('#content article')].slice(0, 3).map(a => a.id.replace(/^role-/, ''))`);
  await page.click('#content article .role-open'); await page.waitFor(`document.getElementById('file')?.open`); await sleep(600);
  await page.click('#file button.save'); await sleep(500);
  await page.click('#file [aria-label="Next"]'); await sleep(700);
  await page.click('#file button.pass'); await sleep(900);
  const saved = await store(page, 'mr.x.saved'), passed = await store(page, 'mr.x.passed');
  say(Boolean(saved && saved.includes(ids[0]) && passed && passed.includes(ids[1]) && !passed.includes(ids[0])), 'role file at 1440: Save, Next, Pass', `saved ${saved} | passed ${String(passed).slice(0, 80)}`);
  collect(page); await page.close();

  // 2. A role address typed over an open role.
  page = await fresh({width: 1440, height: 900});
  await page.send('Storage.clearDataForOrigin', {origin, storageTypes: 'local_storage'});
  await page.goto(`${base}/#/`); await ready(page);
  await page.click('#content article .role-open'); await page.waitFor(`document.getElementById('file')?.open`); await sleep(500);
  await page.eval(`location.hash = '#/role/${ids[1]}'`); await sleep(1200);
  const state = await page.eval(`({hash: location.hash, title: document.title, heading: document.querySelector('#file h2')?.innerText, open: document.getElementById('file').open})`);
  const second = await page.eval(`document.querySelector('#role-${ids[1]} .role-open')?.innerText || ''`);
  say(state.hash === `#/role/${ids[1]}` && state.open && state.title !== 'mr.x · Discover' && state.title.includes(state.heading), 'address typed over an open role', JSON.stringify(state));
  await page.key('s'); await sleep(600);
  const savedTyped = await store(page, 'mr.x.saved');
  say(Boolean(savedTyped && savedTyped.includes(ids[1]) && !savedTyped.includes('null')), 'S saves the role on screen after a typed address', String(savedTyped));
  await clickText(page, '#file', '^Close'); await sleep(900);
  const closed = await page.eval(`({hash: location.hash, title: document.title, open: document.getElementById('file').open})`);
  say(!closed.open && closed.hash === '#/' && closed.title === 'mr.x · Discover', 'Close after a typed address', JSON.stringify(closed));
  collect(page); await page.close();

  // 3. Phone screenshots and overflow.
  page = await fresh({width: 375, height: 812, mobile: true, scale: 2});
  await page.goto(`${base}/#/`); await ready(page); await sleep(1500);
  const hero = await page.eval(`({fresh: document.getElementById('freshness')?.innerText, late: document.getElementById('freshness')?.classList.contains('is-late'), stats: document.querySelector('.stats')?.innerText.replace(/\\n/g, ' '), overflow: document.documentElement.scrollWidth > document.documentElement.clientWidth})`);
  say(!hero.overflow && /ago|just now/.test(hero.fresh || ''), 'phone Discover: check age shown, no sideways overflow', JSON.stringify(hero));
  await page.screenshot(`${shots}/discover-375.png`);
  await page.eval(`document.querySelector('#content article')?.scrollIntoView({block: 'start'})`); await sleep(500);
  await page.screenshot(`${shots}/list-375.png`);
  await page.tap('#content article .role-open'); await page.waitFor(`document.getElementById('file')?.open`); await sleep(900);
  await page.screenshot(`${shots}/file-375.png`);
  const bar = await page.eval(`(() => { const f = document.querySelector('#file .file-actions'); const r = f.getBoundingClientRect(); return {height: Math.round(r.height), marginTop: getComputedStyle(f).marginTop, rows: new Set([...f.querySelectorAll('button, a')].map(b => Math.round(b.getBoundingClientRect().top))).size}; })()`);
  say(bar.rows === 1 && bar.marginTop === '0px', 'phone role file: one-row action bar, no dead band', JSON.stringify(bar));
  collect(page); await page.close();

  page = await fresh({width: 375, height: 812, mobile: true, scale: 2});
  await page.goto(`${base}/#/`); await ready(page);
  await page.key('r'); await page.waitFor(`document.getElementById('deck')?.open`); await sleep(700);
  await page.click('#deck .deck-save'); await sleep(900);
  await page.screenshot(`${shots}/deck-375-toast.png`);
  collect(page); await page.close();

  page = await fresh({width: 320, height: 568, mobile: true, scale: 2});
  await page.goto(`${base}/#/sources`); await page.waitFor(`document.querySelector('#content table')`, 20000); await sleep(1200);
  const table = await page.eval(`(() => { const w = document.querySelector('.table-wrap'); return {scroll: w.scrollWidth, client: w.clientWidth, doc: document.documentElement.scrollWidth, stats: document.querySelector('.stats')?.innerText.replace(/\\n/g, ' ')}; })()`);
  say(table.scroll <= table.client && table.doc <= 320, 'Sources table fits a 320px phone', JSON.stringify(table));
  await page.eval(`document.querySelector('.table-wrap').scrollIntoView({block: 'start'})`); await sleep(400);
  await page.screenshot(`${shots}/sources-320.png`);
  collect(page); await page.close();

  page = await fresh({width: 1440, height: 900});
  await page.goto(`${base}/#/`); await ready(page); await sleep(2500);
  await page.screenshot(`${shots}/discover-1440.png`);
  collect(page); await page.close();

  // 4. Old data: 13 hours and 49 hours after the check.
  for (const [hours, expectLate] of [[13, true], [49, true]]) {
    page = await fresh({width: 375, height: 812, mobile: true}, p => p.onNewDocument(`(() => { const R = Date, shift = ${hours} * 3600e3; class F extends R { constructor(...a) { if (a.length) super(...a); else super(R.now() + shift); } static now() { return R.now() + shift; } } window.Date = F; })()`));
    await page.send('Storage.clearDataForOrigin', {origin, storageTypes: 'local_storage'});
    await page.goto(`${base}/#/`); await page.waitFor(`document.getElementById('freshness')?.innerText.length > 8`, 20000); await sleep(1500);
    const old = await page.eval(`({fresh: document.getElementById('freshness').innerText, late: document.getElementById('freshness').classList.contains('is-late'), cards: document.querySelectorAll('#content article').length, empty: (document.querySelector('#content h2')?.innerText || ''), text: document.getElementById('content').innerText.slice(0, 220).replace(/\\n+/g, ' / '), clear: /Clear filters/.test(document.getElementById('content').innerText)})`);
    const ok = old.late === expectLate && (hours < 48 ? old.cards > 0 && /overdue/.test(old.fresh) : old.cards === 0 && !old.clear && !/Nothing matches these filters/.test(old.text));
    say(ok, `data ${hours} hours old`, JSON.stringify(old));
    if (hours === 49) await page.screenshot(`${shots}/expired-375.png`);
    collect(page); await page.close();
  }

  // 4b. A tab left open: the age of the check keeps up without a reload (the page's own one-minute timer).
  page = await fresh({width: 375, height: 812, mobile: true});
  await page.goto(`${base}/#/`); await ready(page);
  await page.eval(`(() => { const R = Date, shift = 13 * 3600e3; class F extends R { constructor(...a) { if (a.length) super(...a); else super(R.now() + shift); } static now() { return R.now() + shift; } } window.Date = F; })()`);
  const kept = await page.waitFor(`/overdue/.test(document.getElementById('freshness').innerText) && document.getElementById('freshness').innerText`, 75000, 1000).catch(() => null);
  say(Boolean(kept), 'an open tab keeps the check age current', String(kept || await page.eval(`document.getElementById('freshness').innerText`)));
  collect(page); await page.close();

  // 5. First load fails with nothing kept.
  page = await fresh({width: 375, height: 812, mobile: true});
  await page.send('Storage.clearDataForOrigin', {origin, storageTypes: 'local_storage'});
  await page.block(['*data/roles.json*', '*data/jobs.json*']);
  await page.goto(`${base}/#/`); await sleep(4000);
  const failed = await page.eval(`(() => { const n = document.querySelector('.notice'); const r = n?.getBoundingClientRect(); const c = document.querySelector('canvas'); let px = null; try { const b = c.getBoundingClientRect(); px = [...c.getContext('2d').getImageData(Math.round(c.width / 2), Math.round(c.height / 2), 1, 1).data]; } catch (e) { px = String(e).slice(0, 60); } return {notice: n?.innerText.slice(0, 120), top: r && Math.round(r.top), bottom: r && Math.round(r.bottom), solo: document.getElementById('hero')?.classList.contains('solo'), centre: px, loader: Boolean(document.getElementById('loader')?.offsetParent)}; })()`);
  say(Boolean(failed.notice) && failed.bottom < 812 && !(Array.isArray(failed.centre) && failed.centre[3] === 255 && failed.centre[0] + failed.centre[1] + failed.centre[2] === 0), 'first load fails: notice on the first screen, no black disc', JSON.stringify(failed));
  await page.screenshot(`${shots}/failed-375.png`);
  page.log.errors.length = 0; page.log.console.length = 0;   // the blocked request is expected to log
  await page.close();

  say(errors.length === 0, 'no page errors in any scenario', errors.slice(0, 4).join(' || ').slice(0, 400));
} catch (error) {
  out.push(`FAIL script stopped: ${String(error.stack || error).slice(0, 500)}`);
} finally {
  await chrome.close();
  try { rmSync(profile, {recursive: true, force: true}); } catch {}
}
console.log(out.join('\n'));
