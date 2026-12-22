// Runs the /view inline script against a minimal DOM stub and prints JSON
// results. Usage: node viewer_harness.js <html-file>
const fs = require('fs');
const vm = require('vm');
const html = fs.readFileSync(process.argv[2], 'utf8');
const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]);
const code = scripts[scripts.length - 1];

function makeEl() {
  const attrs = {};
  const listeners = {};
  const cls = new Set();
  return {
    attrs, listeners, hidden: false, value: '', textContent: '', innerHTML: '', style: {},
    children: [], dataset: {}, disabled: false, title: '',
    setAttribute(k, v) { attrs[k] = String(v); },
    getAttribute(k) { return k in attrs ? attrs[k] : (k === 'src' ? this._src : null); },
    removeAttribute(k) { delete attrs[k]; },
    addEventListener(t, f) { (listeners[t] = listeners[t] || []).push(f); },
    classList: { toggle(c, on) { on ? cls.add(c) : cls.delete(c); }, add: c => cls.add(c), remove: c => cls.delete(c), contains: c => cls.has(c) },
    click() { (listeners.click || []).forEach(f => f({})); },
    set src(v) { this._src = v; attrs.src = v; }, get src() { return this._src; },
    appendChild() {}, removeChild() {},
  };
}

function run(stored, swMode) {
  const els = {};
  const store = Object.assign({}, stored || {});
  const timers = [];
  const doc = {
    getElementById(id) { return els[id] || (els[id] = makeEl()); },
    querySelectorAll() { return []; },
    body: { style: {} },
  };
  const swListeners = {};
  const sw = swMode === 'none' ? undefined : {
    register() {
      if (swMode === 'fail') return Promise.reject(new Error('boom'));
      return Promise.resolve({ active: {} });
    },
    addEventListener() {},
  };
  const ctx = {
    document: doc, console, JSON, Math, Promise, Error, String, Set, parseInt, encodeURIComponent,
    location: { origin: 'https://x.test' },
    navigator: { serviceWorker: sw },
    localStorage: { getItem: k => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } },
    __uv$config: { prefix: '/uv/service/', encodeUrl: u => 'ENC(' + u + ')' },
    BareMux: { BareMuxConnection: function () { this.setTransport = () => Promise.resolve(); } },
    fetch: () => Promise.resolve(),
    setTimeout: (f) => { timers.push(f); return timers.length; },
    requestAnimationFrame: () => 1, cancelAnimationFrame: () => {},
    MouseEvent: function () {},
    Function, window: null,
  };
  ctx.window = { addEventListener() {}, innerWidth: 1000, ...ctx };
  ctx.window.addEventListener = () => {};
  vm.createContext(ctx);
  vm.runInContext(code, ctx);
  return { els, store, timers, ctx };
}
const tick = () => new Promise(r => setImmediate(r));
const flush = (h) => { while (h.timers.length) h.timers.shift()(); };

(async () => {
  const out = {};

  // 1. default ON: proxy toggle pressed, sandbox absent, key persisted on switch
  let h = run({});
  await tick();
  out.default_on = { pressed: h.els['proxy-toggle'].attrs['aria-pressed'], sandbox: h.els.frame.attrs.sandbox || null };

  // 2. Switch to OFF with history -> confirm row, Cancel keeps ON & src
  const srcBefore = h.els.frame.src;
  h.els['proxy-toggle'].click();
  out.confirm_shown = h.els.confirm.hidden === false;
  h.els['confirm-cancel'].click();
  out.cancel = { pressed: h.els['proxy-toggle'].attrs['aria-pressed'], src_same: h.els.frame.src === srcBefore, confirm_hidden: h.els.confirm.hidden };

  // 3. Switch to OFF: direct URL, sandbox set, referrerpolicy, persisted '0'
  h.els['proxy-toggle'].click();
  h.els['confirm-switch'].click();
  flush(h);
  out.off = {
    pressed: h.els['proxy-toggle'].attrs['aria-pressed'], src: h.els.frame.src,
    sandbox: h.els.frame.attrs.sandbox || null, referrer: h.els.frame.attrs.referrerpolicy || null,
    allow: h.els.frame.attrs.allow || null, stored: Object.values(h.store)[0],
  };
  out.off_sandbox_has_top_nav = /top-navigation/.test(out.off.sandbox || '');

  // 4. Back ON: proxied URL, sandbox removed
  h.els['proxy-toggle'].click();
  h.els['confirm-switch'].click();
  flush(h);
  out.on_again = { src: h.els.frame.src, sandbox: h.els.frame.attrs.sandbox || null };

  // 5. persisted OFF + fresh load starts direct
  const KEY = 'aw-mini-browser-proxy:' + /var USER_KEY = "([^"]*)"/.exec(code)[1];
  h = run({ [KEY]: '0' });
  await tick();
  out.persisted_off = { pressed: h.els['proxy-toggle'].attrs['aria-pressed'], src: h.els.frame.src, sandbox: !!h.els.frame.attrs.sandbox };

  // 6. engine failure / no service workers: switching to Proxy on must show
  // the failure and must not leave needsProxyLoad pending.
  for (const mode of ['fail', 'none']) {
    h = run({ [KEY]: '0' }, mode);
    await tick(); await tick();
    h.els['proxy-toggle'].click();
    h.els['confirm-switch'].click();
    flush(h);
    out['engine_' + mode] = { status: h.els.status.textContent, src_changed_to_proxy: /ENC\(/.test(h.els.frame.src || '') };
  }
  console.log(JSON.stringify(out));
})();
