"""Browser UI shell served at ``GET /view`` (mounted under
``/api/apps/mini-browser`` by ``routes.py``). ``__HOME_URL__`` is
substituted with the app's configured ``home_url``, and
``__IDENTITY_TOKEN__`` with the caller's own raw identity JWT (extracted
and re-verified by ``routes.py::view()``), and ``__USER_KEY__`` with
``sha256(sub)[:16]`` (keys the per-user Proxy on/off preference in
localStorage), before serving.

The toolbar's "Proxy" toggle is client-only: ON (default) loads pages
through Ultraviolet + the Bare Server; OFF sets ``frame.src`` to the raw
URL, straight from the user's browser (no backend hop).

This app's ``auth_required`` config MUST be ``false`` for this route to
be reachable at all under this design — ``view()`` enforces auth itself
(see ``bare_server.py``'s docstring for the full why). If Mini Browser
stops loading with a 401 after a fresh install, check
Workspace → Apps → mini-browser → settings → "Authentication required".

Note: no ``<form>`` submission — this shell may itself be rendered inside a
sandboxed iframe (the declarative window's ``iframe`` widget), and a
sandboxed frame without ``allow-forms`` silently blocks form submits (both
click and Enter-to-submit). Click/keydown listeners sidestep that
entirely.

Navigation is powered by a vendored Ultraviolet (``static/uv/``) — a real
rewriting proxy intercepted via a service worker, not the old
header-stripping ``/proxy`` route (still present, used by nothing here
anymore). Confirmed live that Service Worker registration works inside
this exact sandboxed iframe (``sandbox="allow-scripts allow-forms
allow-same-origin"`` in aw-workspace-ui's ``AppWindow.jsx``) — SW
registration is only blocked by an *opaque* origin, and
``allow-same-origin`` prevents that.
"""

VIEWER_SHELL = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Mini Browser</title>
<style>
  * { box-sizing: border-box; }
  html, body { height: 100%; margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #1e1f22; }
  .browser { display: flex; height: 100vh; }
  .main { display: flex; flex-direction: column; flex: 1; min-width: 0; }
  .toolbar { display: flex; align-items: center; gap: 8px; padding: 10px 12px; background: #2b2d31; border-bottom: 1px solid #1a1b1e; }
  .icon-btn { background: #3a3d42; color: #e3e5e8; border: none; border-radius: 8px; width: 36px; height: 32px; font-size: 16px; cursor: pointer; display: flex; align-items: center; justify-content: center; flex-shrink: 0; }
  .icon-btn:hover { background: #47494f; }
  .icon-btn:disabled { opacity: .4; cursor: default; }
  .icon-btn.active { background: #5865f2; }
  .url-row { flex: 1; display: flex; align-items: center; gap: 8px; }
  #go { width: auto; padding: 0 14px; }
  #dev-toggle, #proxy-toggle { width: auto; padding: 0 12px; font-size: 12px; font-weight: 600; }
  #proxy-toggle[aria-pressed="true"] { background: #facc15; color: #1e1f22; }
  #proxy-toggle[aria-pressed="true"]:hover { background: #eab308; }
  #url-bar { flex: 1; height: 32px; border-radius: 16px; border: 1px solid #444; background: #1e1f22; color: #e3e5e8; padding: 0 14px; font-size: 14px; outline: none; }
  #url-bar:focus { border-color: #5865f2; }
  #status { font-size: 12px; color: #9aa0a6; padding: 4px 14px; min-height: 18px; background: #232428; }
  #strip { display: none; font-size: 12px; color: #e3e5e8; padding: 6px 14px; background: #2b2d31; border-bottom: 1px solid #1a1b1e; }
  #strip.open { display: block; }
  #strip .row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; padding: 2px 0; }
  #strip button { background: #3a3d42; color: #e3e5e8; border: none; border-radius: 6px; padding: 3px 10px; font-size: 12px; cursor: pointer; }
  #strip button:hover { background: #47494f; }
  #strip button.primary { background: #facc15; color: #1e1f22; }
  #strip [hidden] { display: none; }
  #dp-off { display: none; padding: 14px; font-size: 12px; color: #9aa0a6; }
  #devpanel.off #dp-off { display: block; }
  #devpanel.off .dp-tabs, #devpanel.off .dp-clear, #devpanel.off .dp-body { display: none; }
  .frame-wrap { flex: 1; background: #fff; }
  #frame { width: 100%; height: 100%; border: 0; display: block; }
  #devpanel { width: 380px; flex-shrink: 0; background: #202124; border-left: 1px solid #1a1b1e; display: none; flex-direction: column; color: #e3e5e8; }
  #devpanel.open { display: flex; }
  #dp-resize { width: 5px; flex-shrink: 0; cursor: col-resize; background: transparent; display: none; }
  #dp-resize.open { display: block; }
  #dp-resize:hover, #dp-resize.dragging { background: #5865f2; }
  .dp-tabs { display: flex; border-bottom: 1px solid #1a1b1e; }
  .dp-tab { flex: 1; padding: 10px; text-align: center; font-size: 12px; cursor: pointer; color: #9aa0a6; background: #2b2d31; }
  .dp-tab.active { color: #fff; background: #202124; border-bottom: 2px solid #5865f2; }
  .dp-body { flex: 1; overflow-y: auto; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 11px; }
  .dp-pane { display: none; padding: 8px; }
  .dp-pane.active { display: block; }
  .dp-row { padding: 6px 4px; border-bottom: 1px solid #2a2b2f; word-break: break-all; }
  .dp-row .m { color: #7dd3fc; font-weight: 600; margin-right: 6px; }
  .dp-row .s-ok { color: #86efac; }
  .dp-row .s-err { color: #fca5a5; }
  .dp-row .lvl-warn { color: #fde68a; }
  .dp-row .lvl-error { color: #fca5a5; }
  .dp-clear { font-size: 11px; color: #9aa0a6; padding: 6px 8px; cursor: pointer; text-align: right; }
</style>
</head>
<body>
<div class="browser">
  <div class="main">
    <div class="toolbar">
      <button id="back" class="icon-btn" title="Back">&#8592;</button>
      <button id="fwd" class="icon-btn" title="Forward">&#8594;</button>
      <button id="reload" class="icon-btn" title="Reload">&#8635;</button>
      <button id="home" class="icon-btn" title="Home">&#8962;</button>
      <div class="url-row">
        <input id="url-bar" type="text" spellcheck="false" autocomplete="off" placeholder="Type a URL...">
        <button id="go" type="button" class="icon-btn">Go</button>
        <button id="proxy-toggle" type="button" class="icon-btn" aria-pressed="true" title="Proxy on: pages load through the workspace backend proxy. Click to load pages directly from your browser instead.">Proxy</button>
        <button id="dev-toggle" type="button" class="icon-btn" title="Dev panel">Dev</button>
      </div>
    </div>
    <div id="status">Starting engine…</div>
    <div id="strip">
      <div class="row" id="confirm" hidden>
        <span id="confirm-text"></span>
        <button id="confirm-switch" type="button" class="primary">Switch</button>
        <button id="confirm-cancel" type="button">Cancel</button>
      </div>
      <div class="row" id="direct-hint" hidden>
        <span>Direct mode: pages load straight from your browser, with no proxy. Some sites block being shown inside another page; if the frame below is blank or shows an error, try again with the proxy.</span>
        <button id="hint-retry" type="button">Retry with Proxy on</button>
      </div>
    </div>
    <div class="frame-wrap"><iframe id="frame" title="Mini Browser Frame" allow="camera"></iframe></div>
  </div>
  <div id="dp-resize" title="Drag to resize"></div>
  <div id="devpanel">
    <div id="dp-off">Requests and Console need Proxy on. Turn Proxy on to see them.</div>
    <div class="dp-tabs">
      <div class="dp-tab active" data-pane="requests">Requests</div>
      <div class="dp-tab" data-pane="console">Console</div>
    </div>
    <div class="dp-clear" id="dp-clear">Clear</div>
    <div class="dp-body">
      <div class="dp-pane active" id="pane-requests"></div>
      <div class="dp-pane" id="pane-console"></div>
    </div>
  </div>
</div>

<script src="uv/uv.bundle.js"></script>
<script src="uv/uv.config.js"></script>
<script src="uv/baremux/index.js"></script>
<script>
(function(){
  var HOME = "__HOME_URL__";
  // The same identity JWT that got this page served — bare-as-module3
  // hardcodes credentials:"omit" on its own fetches, so it's re-verified
  // server-side (bare_server.py) as a URL path segment instead of a
  // cookie/header, since that's the one thing this app controls.
  var IDENTITY_TOKEN = "__IDENTITY_TOKEN__";
  var USER_KEY = "__USER_KEY__";
  var frame = document.getElementById('frame');
  var urlBar = document.getElementById('url-bar');
  var status = document.getElementById('status');
  var back = document.getElementById('back');
  var fwd = document.getElementById('fwd');
  var reload = document.getElementById('reload');
  var home = document.getElementById('home');
  var go = document.getElementById('go');
  var devToggle = document.getElementById('dev-toggle');
  var devPanel = document.getElementById('devpanel');
  var dpResize = document.getElementById('dp-resize');
  var paneRequests = document.getElementById('pane-requests');
  var paneConsole = document.getElementById('pane-console');
  var proxyToggle = document.getElementById('proxy-toggle');
  var strip = document.getElementById('strip');
  var confirmRow = document.getElementById('confirm');
  var confirmText = document.getElementById('confirm-text');
  var directHint = document.getElementById('direct-hint');

  var history = [];
  var index = -1;
  var engineReady = false;

  // Proxy on/off: per-user preference (localStorage keyed by a server-
  // injected hash of the identity sub), default ON. Read once at load, so
  // other open windows are never changed by a toggle here.
  var PROXY_KEY = 'aw-mini-browser-proxy:' + USER_KEY;
  var proxyOn = true;
  try { proxyOn = localStorage.getItem(PROXY_KEY) !== '0'; } catch (e) {}
  var pendingMode = null;
  var needsProxyLoad = false;
  var engineError = null;

  function normalize(raw){
    var t = (raw || '').trim();
    if (!t) return null;
    if (/^https?:\\/\\//i.test(t)) return t;
    if (/^[\\w-]+(\\.[\\w-]+)+/.test(t) && t.indexOf(' ') === -1) return 'https://' + t;
    return 'https://www.google.com/search?q=' + encodeURIComponent(t);
  }

  function proxiedUrl(url){
    return location.origin + __uv$config.prefix + __uv$config.encodeUrl(url);
  }

  // The one place that decides what frame.src gets.
  function frameUrl(url){
    return proxyOn ? proxiedUrl(url) : url;
  }

  function updateStrip(){
    directHint.hidden = proxyOn;
    confirmRow.hidden = pendingMode === null;
    strip.classList.toggle('open', !proxyOn || pendingMode !== null);
  }

  function applyModeUi(){
    proxyToggle.setAttribute('aria-pressed', proxyOn ? 'true' : 'false');
    proxyToggle.title = proxyOn
      ? 'Proxy on: pages load through the workspace backend proxy. Click to load pages directly from your browser instead.'
      : 'Proxy off: pages load directly from your browser, no backend hop. Click to use the proxy again.';
    if (proxyOn){
      frame.setAttribute('allow', 'camera');
      frame.removeAttribute('referrerpolicy');
      frame.removeAttribute('sandbox');
    } else {
      // Direct mode is a third-party context: no camera delegation and no
      // referrer leaking this workspace's URL.
      frame.removeAttribute('allow');
      frame.setAttribute('referrerpolicy', 'no-referrer');
      // No allow-top-navigation: a framed site cannot navigate this window.
      frame.setAttribute('sandbox', 'allow-scripts allow-forms allow-popups allow-same-origin allow-popups-to-escape-sandbox');
    }
    devPanel.classList.toggle('off', !proxyOn);
    updateStrip();
  }

  function loadCurrent(){
    var cur = history[index];
    if (!cur) return;
    if (proxyOn && !engineReady){
      if (engineError){ needsProxyLoad = false; status.textContent = engineError; return; }
      needsProxyLoad = true;
      status.textContent = 'Engine still starting…';
      return;
    }
    status.textContent = 'Reloading...';
    frame.src = 'about:blank';
    setTimeout(function(){ frame.src = frameUrl(cur); }, 30);
  }

  function setMode(on){
    proxyOn = on;
    pendingMode = null;
    try { localStorage.setItem(PROXY_KEY, on ? '1' : '0'); } catch (e) {}
    // Never show output captured under the other mode as if it were live.
    paneRequests.innerHTML = '';
    paneConsole.innerHTML = '';
    applyModeUi();
    loadCurrent();
  }

  function requestMode(on){
    if (on === proxyOn){ pendingMode = null; updateStrip(); return; }
    if (!history[index]){ setMode(on); return; }
    pendingMode = on;
    confirmText.textContent = (on ? 'Switch to Proxy on' : 'Switch to Proxy off (direct)') +
      '? The current page will reload and any unsaved page state may be lost.';
    updateStrip();
  }

  proxyToggle.addEventListener('click', function(){ requestMode(!proxyOn); });
  document.getElementById('confirm-switch').addEventListener('click', function(){
    if (pendingMode !== null) setMode(pendingMode);
  });
  document.getElementById('confirm-cancel').addEventListener('click', function(){
    pendingMode = null;
    updateStrip();
  });
  document.getElementById('hint-retry').addEventListener('click', function(){ requestMode(true); });

  function updateButtons(){
    back.disabled = index <= 0;
    fwd.disabled = index >= history.length - 1;
  }

  function navigate(url, push){
    if (proxyOn && !engineReady){ status.textContent = engineError || 'Engine still starting…'; return; }
    urlBar.value = url;
    status.textContent = 'Loading ' + url + (proxyOn ? '' : ' (direct)') + '...';
    frame.src = frameUrl(url);
    if (proxyOn) fetch('track-nav?url=' + encodeURIComponent(url)).catch(function(){});
    if (push !== false){
      history = history.slice(0, index + 1);
      history.push(url);
      index = history.length - 1;
    }
    updateButtons();
  }

  function goFromInput(){
    var url = normalize(urlBar.value);
    if (url) navigate(url);
  }

  frame.addEventListener('load', function(){
    if (frame.getAttribute('src') === 'about:blank') return;
    status.textContent = (proxyOn ? 'Ready — ' : 'Ready (direct) — ') + (history[index] || '');
  });

  go.addEventListener('click', goFromInput);
  urlBar.addEventListener('keydown', function(e){
    if (e.key === 'Enter'){ e.preventDefault(); goFromInput(); }
  });
  back.addEventListener('click', function(){
    if (index > 0){ index -= 1; navigate(history[index], false); }
  });
  fwd.addEventListener('click', function(){
    if (index < history.length - 1){ index += 1; navigate(history[index], false); }
  });
  reload.addEventListener('click', loadCurrent);
  home.addEventListener('click', function(){ navigate(HOME); });

  // --- Dev panel -----------------------------------------------------
  var DP_WIDTH_KEY = 'aw-mini-browser-devpanel-width';
  var savedWidth = parseInt(localStorage.getItem(DP_WIDTH_KEY), 10);
  if (savedWidth) devPanel.style.width = savedWidth + 'px';

  devToggle.addEventListener('click', function(){
    devPanel.classList.toggle('open');
    dpResize.classList.toggle('open');
    devToggle.classList.toggle('active');
  });

  (function(){
    var dragging = false;
    var pendingWidth = null;
    var rafId = null;

    function flush(){
      rafId = null;
      if (pendingWidth != null) devPanel.style.width = pendingWidth + 'px';
    }

    dpResize.addEventListener('mousedown', function(e){
      dragging = true;
      dpResize.classList.add('dragging');
      document.body.style.userSelect = 'none';
      // The iframe is a separate document — once the cursor crosses into it
      // during a drag, it (not us) receives mousemove/mouseup, so the resize
      // appears to freeze until the pointer re-enters the parent document.
      // Disabling pointer-events for the drag's duration keeps every event
      // routed to this listener instead.
      frame.style.pointerEvents = 'none';
      e.preventDefault();
    });
    window.addEventListener('mousemove', function(e){
      if (!dragging) return;
      pendingWidth = Math.max(200, Math.min(window.innerWidth - 200, window.innerWidth - e.clientX));
      if (rafId == null) rafId = requestAnimationFrame(flush);
    });
    window.addEventListener('mouseup', function(){
      if (!dragging) return;
      dragging = false;
      dpResize.classList.remove('dragging');
      document.body.style.userSelect = '';
      frame.style.pointerEvents = '';
      if (rafId != null){ cancelAnimationFrame(rafId); flush(); }
      localStorage.setItem(DP_WIDTH_KEY, parseInt(devPanel.style.width, 10));
    });
  })();
  document.querySelectorAll('.dp-tab').forEach(function(tab){
    tab.addEventListener('click', function(){
      document.querySelectorAll('.dp-tab').forEach(function(t){ t.classList.remove('active'); });
      document.querySelectorAll('.dp-pane').forEach(function(p){ p.classList.remove('active'); });
      tab.classList.add('active');
      document.getElementById('pane-' + tab.dataset.pane).classList.add('active');
    });
  });
  document.getElementById('dp-clear').addEventListener('click', function(){
    paneRequests.innerHTML = '';
    paneConsole.innerHTML = '';
  });

  var pendingReq = {};
  function addRow(container, html){
    var row = document.createElement('div');
    row.className = 'dp-row';
    row.innerHTML = html;
    container.appendChild(row);
    container.scrollTop = container.scrollHeight;
    // cap history so a chatty page doesn't grow this unboundedly
    while (container.children.length > 300) container.removeChild(container.firstChild);
  }

  function escapeHtml(s){
    return String(s == null ? '' : s).replace(/[&<>"']/g, function(c){
      return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];
    });
  }

  function onSWMessage(event){
    // sw.js broadcasts to every client of the shared worker, including
    // other windows; in direct mode none of it belongs to this frame.
    if (!proxyOn) return;
    var d = event.data || {};
    if (d.type === 'uv-request'){
      addRow(paneRequests, '<span class="m">' + escapeHtml(d.method) + '</span>' + escapeHtml(d.url));
    } else if (d.type === 'uv-response'){
      var ok = d.status && d.status < 400;
      addRow(paneRequests, '<span class="' + (ok ? 's-ok' : 's-err') + '">' + escapeHtml(d.status) + '</span> ' + escapeHtml(d.url));
    } else if (d.type === 'uv-console'){
      var cls = d.level === 'error' ? 'lvl-error' : (d.level === 'warn' ? 'lvl-warn' : '');
      addRow(paneConsole, '<span class="' + cls + '">[' + escapeHtml(d.level) + ']</span> ' + escapeHtml((d.args || []).join(' ')));
    }
  }

  // --- Remote pilot (postMessage) ---------------------------------------
  // Lets an agent drive THIS window from outside — via devctl's tab relay,
  // which reaches a real, already-open browser tab (not a piloted CDP
  // browser) but can only ever talk to the TOP page, and the top page
  // (the AW workspace SPA) is a different origin from this one (api.
  // subdomain), so it can't call into our DOM directly. postMessage is the
  // one channel that crosses that boundary safely. Origin-checked on
  // receipt: derived from our OWN origin (strip a leading "api.") rather
  // than hardcoded, so this works on any workspace's real domain.
  var PARENT_ORIGIN = location.origin.replace('://api.', '://');

  function pilotStatus(){
    return { url: history[index] || null, status: status.textContent, engineReady: engineReady, proxy: proxyOn };
  }

  function requireProxy(){
    if (proxyOn) return;
    var err = new Error('Proxy is off in this Mini Browser window. Pilot actions need Proxy on: ask the user to turn Proxy on.');
    err.code = 'proxy_off';
    throw err;
  }

  function pilotEval(js){
    var w = frame.contentWindow;
    if (!w) throw new Error('no page loaded');
    // NOT this page's own `Function` — that always closes over THIS
    // window's global scope regardless of .call()/.bind() target (a
    // `this`-binding trick does not change which `document`/`window`
    // free variables resolve to). Confirmed live: `document.title`
    // returned "Mini Browser" (this page's own title) instead of the
    // proxied page's. The proxied window's OWN Function constructor is
    // required so `document`/`window` inside `js` resolve there instead.
    // eslint-disable-next-line no-new-func
    var fn = new w.Function('return (async () => { ' + js + ' })()');
    return fn();
  }

  function pilotClick(x, y){
    var doc = frame.contentDocument;
    if (!doc) throw new Error('no page loaded');
    var el = doc.elementFromPoint(x, y);
    if (!el) throw new Error('nothing at (' + x + ', ' + y + ')');
    ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click'].forEach(function(type){
      el.dispatchEvent(new MouseEvent(type, { bubbles: true, cancelable: true, view: frame.contentWindow, clientX: x, clientY: y }));
    });
    return { ok: true, tag: el.tagName };
  }

  function pilotType(text){
    var doc = frame.contentDocument;
    if (!doc) throw new Error('no page loaded');
    var el = doc.activeElement;
    if (!el || el === doc.body) throw new Error('nothing focused — click a field first');
    frame.contentWindow.focus();
    doc.execCommand('insertText', false, text);
    return { ok: true };
  }

  async function handlePilotCommand(msg){
    if (msg.cmd !== 'status') requireProxy();
    switch (msg.cmd){
      case 'status': return pilotStatus();
      case 'navigate':
        navigate(msg.url);
        await new Promise(function(resolve){ frame.addEventListener('load', resolve, { once: true }); });
        return pilotStatus();
      case 'eval': return await pilotEval(msg.js);
      case 'click': return pilotClick(msg.x, msg.y);
      case 'type': return pilotType(msg.text);
      default: throw new Error('unknown cmd: ' + msg.cmd);
    }
  }

  window.addEventListener('message', function(e){
    if (e.origin !== PARENT_ORIGIN) return;
    var msg = e.data;
    if (!msg || msg.type !== 'mb-pilot-cmd') return;
    handlePilotCommand(msg).then(function(result){
      e.source.postMessage({ type: 'mb-pilot-result', id: msg.id, result: result }, e.origin);
    }).catch(function(err){
      e.source.postMessage({ type: 'mb-pilot-result', id: msg.id, error: String((err && err.message) || err), code: (err && err.code) || undefined }, e.origin);
    });
  });

  // --- Engine bootstrap ------------------------------------------------
  // Order matters (per Ultraviolet/bare-mux docs): register the SW, THEN
  // set the transport, THEN navigate — setting the transport after the SW
  // starts intercepting is a documented race condition.
  async function startEngine(){
    if (!navigator.serviceWorker){
      engineError = 'Service workers unavailable (needs HTTPS or localhost) — navigation disabled.';
      needsProxyLoad = false;
      if (proxyOn) status.textContent = engineError;
      return;
    }
    try {
      var registration = await navigator.serviceWorker.register('uv/sw.js', { scope: __uv$config.prefix });
      // NOT navigator.serviceWorker.ready — this page (/view) is OUTSIDE
      // the SW's own scope (__uv$config.prefix) on purpose, so `.ready`
      // (which waits for a worker controlling THIS document) never
      // resolves here. Wait on the registration's own activation instead.
      if (!registration.active){
        await new Promise(function(resolve){
          var w = registration.installing || registration.waiting;
          if (!w) { resolve(); return; }
          w.addEventListener('statechange', function(){
            if (w.state === 'activated') resolve();
          });
        });
      }
      navigator.serviceWorker.addEventListener('message', onSWMessage);

      var conn = new BareMux.BareMuxConnection('/api/apps/mini-browser/uv/baremux/worker.js');
      await conn.setTransport('/api/apps/mini-browser/uv/bare-module3/index.mjs', [
        location.origin + '/api/apps/mini-browser/bare/' + encodeURIComponent(IDENTITY_TOKEN) + '/'
      ]);

      engineReady = true;
      if (proxyOn){
        status.textContent = 'Ready';
        if (needsProxyLoad && history[index]){ needsProxyLoad = false; loadCurrent(); }
        else if (!history.length) navigate(HOME);
      }
    } catch (e) {
      engineError = 'Engine failed to start: ' + (e && e.message ? e.message : e);
      needsProxyLoad = false;
      if (proxyOn) status.textContent = engineError;
    }
  }

  applyModeUi();
  // Direct mode needs no engine: show HOME at once. The engine still starts
  // so switching to Proxy on later is instant.
  if (!proxyOn) navigate(HOME);
  startEngine();
})();
</script>
</body>
</html>
"""
