// A small Chrome DevTools Protocol driver for QA scripts. No packages: Node 22+ and the installed Chrome only.
//
//   import {launch} from './cdp.mjs';
//   const chrome = await launch({port: 9342, profile: '/abs/path/to/profile-dir'});   // one port and one profile per agent
//   const page = await chrome.page({width: 375, height: 812, mobile: true});
//   await page.goto('http://127.0.0.1:8830/#/');          // a full load. A URL that differs only by its #hash does NOT reload.
//   await page.waitFor(`document.querySelector('#content article')`);
//   await page.click('#some-button');                     // real mouse events at the element's centre
//   console.log(await page.eval(`document.title`), page.log.errors, page.log.console);
//   await page.screenshot('/abs/path/shot.png');
//   await chrome.close();
import {spawn} from 'node:child_process';
import {mkdirSync, writeFileSync} from 'node:fs';

const CHROME = process.env.CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
export const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

export async function launch({port, profile, headless = true, flags = []} = {}) {
  if (!port || !profile) throw new Error('launch needs {port, profile}');
  mkdirSync(profile, {recursive: true});
  const child = spawn(CHROME, [
    `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`, ...(headless ? ['--headless=new'] : []),
    '--no-first-run', '--no-default-browser-check', '--disable-background-networking', '--disable-component-update',
    '--disable-sync', '--disable-extensions', '--mute-audio', '--hide-scrollbars', '--window-size=1440,900', ...flags, 'about:blank',
  ], {stdio: 'ignore'});
  const base = `http://127.0.0.1:${port}`;
  for (let tries = 0; ; tries++) {
    try { await (await fetch(`${base}/json/version`)).json(); break; }
    catch { if (tries > 150) { child.kill(); throw new Error('Chrome did not start'); } await sleep(100); }
  }
  const pages = [];
  return {
    port, child,
    async page(options = {}) { const page = await open(base, options); pages.push(page); return page; },
    async close() { for (const page of pages) try { page.socket.close(); } catch {} child.kill(); await sleep(300); },
  };
}

async function open(base, {width = 1440, height = 900, mobile = false, scale = 1} = {}) {
  const target = await (await fetch(`${base}/json/new?about:blank`, {method: 'PUT'})).json();
  const socket = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => { socket.onopen = resolve; socket.onerror = () => reject(new Error('socket failed')); });
  let next = 0;
  const waiting = new Map(), listeners = new Set();
  socket.onmessage = event => {
    const message = JSON.parse(event.data);
    if (message.id) {
      const entry = waiting.get(message.id);
      waiting.delete(message.id);
      if (entry) message.error ? entry.reject(new Error(`${entry.method}: ${message.error.message}`)) : entry.resolve(message.result);
    } else for (const listener of [...listeners]) listener(message);
  };
  const send = (method, params = {}) => new Promise((resolve, reject) => {
    const id = ++next;
    waiting.set(id, {resolve, reject, method});
    socket.send(JSON.stringify({id, method, params}));
  });
  // Resolves with the next event of that name; start it BEFORE the action that causes the event.
  const once = (method, timeout = 15000, test = () => true) => new Promise((resolve, reject) => {
    const timer = setTimeout(() => { listeners.delete(listener); reject(new Error(`timeout waiting for ${method}`)); }, timeout);
    const listener = message => { if (message.method === method && test(message.params)) { clearTimeout(timer); listeners.delete(listener); resolve(message.params); } };
    listeners.add(listener);
  });
  // Everything the page printed, threw or requested since the page opened (or since clear()).
  const log = {console: [], errors: [], requests: []};
  const requests = new Map();
  listeners.add(({method, params}) => {
    if (method === 'Runtime.consoleAPICalled') log.console.push({type: params.type, text: params.args.map(arg => arg.value ?? arg.description ?? '').join(' ')});
    else if (method === 'Runtime.exceptionThrown') log.errors.push(params.exceptionDetails.exception?.description || params.exceptionDetails.text);
    else if (method === 'Log.entryAdded' && ['error', 'warning'].includes(params.entry.level)) log.console.push({type: params.entry.level, text: `${params.entry.text} ${params.entry.url || ''}`.trim()});
    else if (method === 'Network.requestWillBeSent') requests.set(params.requestId, {url: params.request.url, method: params.request.method, type: params.type, started: params.timestamp});
    else if (method === 'Network.responseReceived') Object.assign(requests.get(params.requestId) || {}, {status: params.response.status, mime: params.response.mimeType, fromCache: Boolean(params.response.fromDiskCache || params.response.fromPrefetchCache), protocol: params.response.protocol, headers: params.response.headers});
    else if (method === 'Network.loadingFinished') { const entry = requests.get(params.requestId); if (entry) { entry.bytes = params.encodedDataLength; entry.finished = params.timestamp; log.requests.push(entry); } }
    else if (method === 'Network.loadingFailed') { const entry = requests.get(params.requestId); if (entry) { entry.failed = params.errorText; log.requests.push(entry); } }
  });
  for (const domain of ['Page', 'Runtime', 'Network', 'Log', 'Performance']) await send(`${domain}.enable`);

  const page = {
    socket, send, once, log, sleep,
    async viewport(w, h, {mobile: touch = false, scale: factor = 1} = {}) {
      await send('Emulation.setDeviceMetricsOverride', {width: w, height: h, deviceScaleFactor: factor, mobile: touch});
      await send('Emulation.setTouchEmulationEnabled', {enabled: touch});
    },
    // A full navigation waits for the load event. A URL that only changes the #hash loads no new document and returns at once.
    async goto(url, {timeout = 30000} = {}) {
      const loaded = once('Page.loadEventFired', timeout).catch(() => null);
      const result = await send('Page.navigate', {url});
      if (result.errorText) throw new Error(`navigate ${url}: ${result.errorText}`);
      if (result.loaderId) await loaded;
      return result;
    },
    async reload({ignoreCache = false, timeout = 30000} = {}) {
      const loaded = once('Page.loadEventFired', timeout);
      await send('Page.reload', {ignoreCache});
      await loaded;
    },
    // Evaluates in the page and returns the JSON value; an async expression is awaited. Throws on a page exception.
    async eval(expression) {
      const result = await send('Runtime.evaluate', {expression, awaitPromise: true, returnByValue: true, userGesture: true});
      if (result.exceptionDetails) throw new Error(result.exceptionDetails.exception?.description || result.exceptionDetails.text);
      return result.result.value;
    },
    async waitFor(expression, timeout = 10000, every = 100) {
      const end = Date.now() + timeout;
      for (;;) {
        const value = await page.eval(expression).catch(() => null);
        if (value) return value;
        if (Date.now() > end) throw new Error(`waitFor timed out: ${expression}`);
        await sleep(every);
      }
    },
    async box(selector) {
      const box = await page.eval(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); if (!el) return null; el.scrollIntoView({block: 'center', inline: 'center'}); const r = el.getBoundingClientRect(); return {x: r.x + r.width / 2, y: r.y + r.height / 2, width: r.width, height: r.height}; })()`);
      if (!box) throw new Error(`no element: ${selector}`);
      return box;
    },
    async click(selector) {
      const {x, y} = await page.box(selector);
      await send('Input.dispatchMouseEvent', {type: 'mouseMoved', x, y});
      await send('Input.dispatchMouseEvent', {type: 'mousePressed', x, y, button: 'left', clickCount: 1});
      await send('Input.dispatchMouseEvent', {type: 'mouseReleased', x, y, button: 'left', clickCount: 1});
    },
    async tap(selector) {
      const {x, y} = await page.box(selector);
      await send('Input.dispatchTouchEvent', {type: 'touchStart', touchPoints: [{x, y}]});
      await send('Input.dispatchTouchEvent', {type: 'touchEnd', touchPoints: []});
    },
    // key('Escape'), key('Tab', {shift: true}), key('j'), key('ArrowRight'). Printable keys also insert their text.
    async key(key, {shift = false, ctrl = false, alt = false, meta = false} = {}) {
      const named = {Enter: 13, Escape: 27, Tab: 9, Backspace: 8, ' ': 32, ArrowLeft: 37, ArrowUp: 38, ArrowRight: 39, ArrowDown: 40, Delete: 46, Home: 36, End: 35, PageUp: 33, PageDown: 34};
      const virtual = named[key] ?? key.toUpperCase().charCodeAt(0);
      const modifiers = (alt ? 1 : 0) | (ctrl ? 2 : 0) | (meta ? 4 : 0) | (shift ? 8 : 0);
      const code = key.length > 1 ? key : /[a-z]/i.test(key) ? `Key${key.toUpperCase()}` : /\d/.test(key) ? `Digit${key}` : key === ' ' ? 'Space' : '';
      const text = key.length === 1 && !ctrl && !meta ? key : key === 'Enter' ? '\r' : undefined;
      const event = {key, code, windowsVirtualKeyCode: virtual, nativeVirtualKeyCode: virtual, modifiers};
      await send('Input.dispatchKeyEvent', {type: text ? 'keyDown' : 'rawKeyDown', ...event, ...(text ? {text} : {})});
      await send('Input.dispatchKeyEvent', {type: 'keyUp', ...event});
    },
    async type(text) { for (const character of text) await page.key(character); },
    async media({reducedMotion, dark} = {}) {
      await send('Emulation.setEmulatedMedia', {features: [
        ...(reducedMotion === undefined ? [] : [{name: 'prefers-reduced-motion', value: reducedMotion ? 'reduce' : 'no-preference'}]),
        ...(dark === undefined ? [] : [{name: 'prefers-color-scheme', value: dark ? 'dark' : 'light'}]),
      ]});
    },
    // network({offline: true}); network({latency: 150, down: 1.6e6 / 8, up: 750e3 / 8}) is roughly "slow 4G"; network() clears it.
    async network({offline = false, latency = 0, down = -1, up = -1} = {}) {
      await send('Network.emulateNetworkConditions', {offline, latency, downloadThroughput: down, uploadThroughput: up});
    },
    async cpu(rate = 1) { await send('Emulation.setCPUThrottlingRate', {rate}); },          // 4 = a mid-range phone
    async cache(disabled) { await send('Network.setCacheDisabled', {cacheDisabled: disabled}); },
    async block(urls = []) { await send('Network.setBlockedURLs', {urls}); },                // e.g. ['*data/jobs.json*']; [] clears
    async onNewDocument(source) { await send('Page.addScriptToEvaluateOnNewDocument', {source}); },   // runs before the page's own scripts on every load
    async screenshot(file, {full = false} = {}) {
      let clip;
      if (full) { const {cssContentSize: size} = await send('Page.getLayoutMetrics'); clip = {x: 0, y: 0, width: size.width, height: size.height, scale: 1}; }
      const {data} = await send('Page.captureScreenshot', {format: 'png', ...(clip ? {clip, captureBeyondViewport: true} : {})});
      writeFileSync(file, Buffer.from(data, 'base64'));
      return file;
    },
    async metrics() { const {metrics} = await send('Performance.getMetrics'); return Object.fromEntries(metrics.map(metric => [metric.name, metric.value])); },
    async back() { await page.eval('history.back()'); await sleep(500); },
    async forward() { await page.eval('history.forward()'); await sleep(500); },
    clear() { log.console.length = 0; log.errors.length = 0; log.requests.length = 0; },
    async close() { try { await send('Page.close'); } catch {} try { socket.close(); } catch {} },
  };
  await page.viewport(width, height, {mobile, scale});
  return page;
}
