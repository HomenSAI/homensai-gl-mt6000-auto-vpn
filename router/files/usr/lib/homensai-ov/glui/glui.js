/* HomenS.AI «Свой VPN» / Serhii Khomenko / https://homensai.com -- see LICENSE
 * a12-111 glui (owner 30.11, BACKLOG-110 item 9): on GL's admin pages (GL 4.x, Vue SPA, hash routes) while «Свой VPN» owns the VPN:
 *  - a note «VPN of this router works through HomenS.AI «Свой VPN»» with the state, the channels (protocol, server, country) and the
 *    link to our page; large on the VPN pages, small on the dashboard (#/internet); placed before GL's VPN wrapper, or fixed at the
 *    bottom when GL's layout is not recognised (only the note, never a broken GL page);
 *  - the VPN on/off controls of GL (power buttons of the tunnel cards, Start/Stop of a client config) are caught in the CAPTURE phase:
 *    GL's handler never runs (GL changing its VPN client under the module would break the routing), a dialog offers our page.
 * The state comes from GL's own /rpc (object homensai_ov, GL checks the admin session). Served only while the module owns the VPN
 * (nginx serve.lua); a status «off» removes everything at once. CSP-safe: an external file, no code from strings, no HTML strings, no inline styles;
 * every text through textContent. Any exception is swallowed: GL works as without this script. */
(function (root, factory) {
  var api = factory();
  if (typeof module === 'object' && module.exports) { module.exports = api; return; }
  try { if (root && root.document) { api.start(root, root.document); } } catch (e) { /* never break GL */ }
}(typeof window !== 'undefined' ? window : this, function () {
  'use strict';
  var VERSION = 1;
  var PAGE = '/cgi-bin/luci/admin/services/homensai-vpn';
  var POLL_MS = 15000;
  var VPN_ROUTES = { vpndashboard: 1, 'vpn-client': 1, wgclient: 1, ovpnclient: 1 };
  var DASH_ROUTES = { internet: 1 };
  // GL 4.11.0 bundles (gl-sdk4-ui-vpndashboard / gl-sdk4-ui-vpn-client render functions): see DESIGN.ru.md §1
  var ANCHORS = '.vpn-dashboard-wrapper, .vpn-client-wrapper, .wg-client-wrapper';
  var POWER = '.tunnel-card__power-btn, .express-tunnel-card__power-btn';
  var ITEM = 'li, [class*="dropdown-item"], [role="menuitem"]';
  var PLAYSTOP = '.icon-play, .icon-stop';
  var MARK = 'data-hs-glui';

  var T = {
    ru: {
      product: 'HomenS.AI «Свой VPN»',
      lead: 'VPN этого роутера работает через HomenS.AI «Свой VPN». GL сейчас не управляет VPN: кнопки включения VPN на этих страницах открывают «Свой VPN».',
      short: 'VPN работает через «Свой VPN»',
      open: 'Открыть «Свой VPN»',
      cancel: 'Отмена',
      state: 'Состояние',
      st: { on: 'работает', enabling: 'включается', restoring: 'возвращает управление GL', nowan: 'нет интернета от провайдера (WAN)',
            stale: 'модуль не отвечает', unknown: 'состояние неизвестно', off: 'выключен' },
      pair: 'Основной канал', lane: 'Линия', connecting: 'подключается', noserver: 'сервер не выбран',
      dlgTitle: 'VPN управляется модулем «Свой VPN»',
      dlgText: 'Пока работает «Свой VPN», включать и выключать VPN-клиенты GL нельзя: GL поменял бы маршруты под модулем, и интернет мог бы пропасть. Управляйте VPN на странице «Свой VPN». Чтобы GL снова управлял VPN сам, нажмите там «Вернуть управление GL» (или выключите «Свой VPN»).',
      code603: 'VPN-OWN-603 (005-015-603): нажатие кнопки VPN в админке GL перехвачено — GL не изменил свой VPN.',
      code604: 'VPN-OWN-604 (005-015-604): состояние модуля сейчас не получено (сессия GL истекла или модуль не отвечает). Откройте «Свой VPN».'
    },
    en: {
      product: 'HomenS.AI «Own VPN»',
      lead: 'The VPN of this router works through HomenS.AI «Own VPN». GL does not control the VPN now: the VPN on/off buttons on these pages open «Own VPN».',
      short: 'VPN works through «Own VPN»',
      open: 'Open «Own VPN»',
      cancel: 'Cancel',
      state: 'State',
      st: { on: 'working', enabling: 'switching on', restoring: 'handing control back to GL', nowan: 'no internet from the provider (WAN)',
            stale: 'the module does not answer', unknown: 'state unknown', off: 'off' },
      pair: 'Main channel', lane: 'Lane', connecting: 'connecting', noserver: 'no server chosen',
      dlgTitle: 'The VPN is controlled by «Own VPN»',
      dlgText: 'While «Own VPN» works, GL\'s VPN clients cannot be switched on or off: GL would change the routes under the module and the internet could be lost. Control the VPN on the «Own VPN» page. To let GL control the VPN again, press «Return control to GL» there (or switch «Own VPN» off).',
      code603: 'VPN-OWN-603 (005-015-603): a VPN button of the GL admin page was caught - GL did not change its VPN.',
      code604: 'VPN-OWN-604 (005-015-604): the module state is not available now (the GL session expired or the module does not answer). Open «Own VPN».'
    }
  };

  function routeOf(hash) {
    var h = String(hash || '').replace(/^#\/?/, '');
    var r = h.split(/[?\/]/)[0];
    return r || 'internet';
  }
  function kindOf(route) { return VPN_ROUTES[route] ? 'vpn' : (DASH_ROUTES[route] ? 'dash' : null); }
  function portOf(v) { return typeof v === 'number' && v >= 1 && v <= 65535 && v % 1 === 0 ? v : null; }
  function langOf(v) { return /^ru/i.test(String(v || '')) ? 'ru' : 'en'; }

  function closest(el, sel) {
    while (el && el.nodeType === 1) {
      if (el.matches && el.matches(sel)) { return el; }
      el = el.parentNode;
    }
    return null;
  }

  // the GL control a click target belongs to -> 'power' | 'startstop' | null (ours and everything else: null)
  function controlOf(el) {
    if (!el || el.nodeType !== 1) { return null; }
    if (closest(el, '[' + MARK + ']')) { return null; }
    if (closest(el, POWER)) { return 'power'; }
    var it = closest(el, ITEM);
    if (it && it.querySelector && it.querySelector(PLAYSTOP)) { return 'startstop'; }
    return null;
  }

  // the status (whitelisted fields only) -> the lines of the note (pure)
  function describe(st, lang) {
    var t = T[lang] || T.en;
    var s = st && typeof st === 'object' ? st : null;
    var state = s && t.st[s.state] ? s.state : 'unknown';
    var out = { title: t.product, lead: t.lead, state: t.state + ': ' + t.st[state], channels: [], code: null };
    if (!s || s.code === 'VPN-OWN-604' || state === 'stale' || state === 'unknown') { out.code = t.code604; }
    var chs = s && Object.prototype.toString.call(s.channels) === '[object Array]' ? s.channels : [];
    for (var i = 0; i < chs.length && i < 8; i++) {
      var c = chs[i] || {};
      var proto = c.proto === 'wireguard' ? 'WireGuard' : (c.proto === 'openvpn' ? 'OpenVPN' : '');
      var who = (c.role === 'pair' ? t.pair : t.lane + (typeof c.id === 'string' ? ' ' + c.id : '')) + ': ';
      var parts = [];
      if (proto) { parts.push(proto); }
      parts.push(typeof c.server === 'string' && c.server ? c.server + (typeof c.country === 'string' && c.country ? ' (' + c.country + ')' : '') : t.noserver);
      if (c.connecting === true) { parts.push(t.connecting); }
      out.channels.push(who + parts.join(', '));
    }
    return out;
  }

  function start(win, doc) {
    var st = { status: null, failed: 0, dialog: null, banner: null, timer: null, poll: null, port: null, lang: langOf(doc.documentElement && doc.documentElement.lang) };
    var api = { state: st };
    try {
      var tag = doc.querySelector('script[data-luci-port]');
      st.port = portOf(Number(tag && tag.getAttribute('data-luci-port')));
    } catch (e) { st.port = null; }
    function owned() { return !st.status || st.status.mode !== 'off'; }
    function lang() { return st.status && st.status.lang ? langOf(st.status.lang) : st.lang; }
    function route() { return routeOf(win.location && win.location.hash); }
    function el(tag, cls, text) {
      var e = doc.createElement(tag);
      if (cls) { e.className = cls; }
      if (text !== undefined && text !== null) { e.textContent = String(text); }
      return e;
    }
    function page() {
      var p = st.status && typeof st.status.page === 'string' && /^\/cgi-bin\/luci\//.test(st.status.page) ? st.status.page : PAGE;
      // a12-114 (owner 03.12): LuCI listens on its own port (uhttpd, 8080 on GL) - GL's admin on 80 would open GL's nginx instead
      // a13-157 (owner 27.12): the port comes with the page (serve.lua) and stays known when an answer of /rpc has none: a click before the
      // first answer, or after a failed one, opened port 80 and the page said VPN-RPC-040
      var lp = st.port;
      try {
        var loc = win.location;
        if (lp && loc && /^https?:$/.test(loc.protocol) && (loc.protocol !== 'http:' || String(loc.port || 80) !== String(lp))) {
          return 'http://' +  // a13-157: the port is uhttpd's `listen_http` - never https, also when GL's page is on https
            loc.hostname + ':' + lp + p;
        }
      } catch (e) { /* the plain path */ }
      return p;
    }
    function go() { try { win.location.assign(page()); } catch (e) { /* nothing */ } }

    function build(kind) {
      var d = describe(st.status, lang());
      var t = T[lang()];
      var b = el('div', 'hs-glui hs-glui-' + kind);
      b.setAttribute(MARK, 'banner');
      b.setAttribute('role', 'status');
      if (kind === 'dash') {
        b.appendChild(el('span', 'hs-glui-dot'));
        b.appendChild(el('span', 'hs-glui-short', t.short + ' · ' + d.state));
      } else {
        b.appendChild(el('div', 'hs-glui-title', d.title));
        b.appendChild(el('div', 'hs-glui-lead', d.lead));
        b.appendChild(el('div', 'hs-glui-state', d.state));
        for (var i = 0; i < d.channels.length; i++) { b.appendChild(el('div', 'hs-glui-ch', d.channels[i])); }
        if (d.code) { b.appendChild(el('div', 'hs-glui-code', d.code)); }
      }
      var a = el('a', 'hs-glui-open', t.open);
      a.setAttribute('href', page());
      b.appendChild(a);
      return b;
    }

    function removeBanner() {
      if (st.banner && st.banner.parentNode) { st.banner.parentNode.removeChild(st.banner); }
      st.banner = null;
    }

    // the note where it belongs (idempotent): before GL's VPN wrapper, else fixed at the bottom
    function ensure() {
      try {
        var kind = kindOf(route());
        if (!kind || !owned() || !doc.body) { removeBanner(); return; }
        var anchor = kind === 'vpn' ? doc.querySelector(ANCHORS) : null;
        var key = kind + '|' + (anchor ? 'in' : 'fixed') + '|' + page() + '|' + JSON.stringify(describe(st.status, lang()));
        if (st.banner && st.banner.parentNode && st.banner.getAttribute('data-key') === key &&
            (anchor ? st.banner.nextSibling === anchor : st.banner.parentNode === doc.body)) { return; }
        removeBanner();
        var b = build(kind);
        b.setAttribute('data-key', key);
        if (anchor && anchor.parentNode) { anchor.parentNode.insertBefore(b, anchor); }
        else { b.className += ' hs-glui-fixed'; doc.body.appendChild(b); }
        st.banner = b;
      } catch (e) { /* never break GL */ }
    }
    function later() {
      if (st.timer) { return; }
      st.timer = win.setTimeout(function () { st.timer = null; ensure(); }, 200);
    }

    function closeDialog() {
      if (st.dialog && st.dialog.parentNode) { st.dialog.parentNode.removeChild(st.dialog); }
      st.dialog = null;
    }
    function dialog(control) {
      closeDialog();
      var t = T[lang()];
      var o = el('div', 'hs-glui-overlay');
      o.setAttribute(MARK, 'dialog');
      var box = el('div', 'hs-glui-dialog');
      box.setAttribute('role', 'dialog');
      box.setAttribute('aria-modal', 'true');
      box.setAttribute('data-control', control);
      box.appendChild(el('div', 'hs-glui-title', t.dlgTitle));
      box.appendChild(el('div', 'hs-glui-lead', t.dlgText));
      box.appendChild(el('div', 'hs-glui-code', t.code603));
      if (!st.status || st.status.code === 'VPN-OWN-604') { box.appendChild(el('div', 'hs-glui-code', t.code604)); }
      var btns = el('div', 'hs-glui-btns');
      var open = el('button', 'hs-glui-btn hs-glui-primary', t.open);
      open.setAttribute('type', 'button');
      open.setAttribute('data-act', 'open');
      var cancel = el('button', 'hs-glui-btn', t.cancel);
      cancel.setAttribute('type', 'button');
      cancel.setAttribute('data-act', 'cancel');
      btns.appendChild(open);
      btns.appendChild(cancel);
      box.appendChild(btns);
      o.appendChild(box);
      o.addEventListener('click', function (e) {
        var act = e.target && e.target.getAttribute ? e.target.getAttribute('data-act') : null;
        if (act === 'open') { closeDialog(); go(); } else if (act === 'cancel' || e.target === o) { closeDialog(); }
      });
      doc.body.appendChild(o);
      st.dialog = o;
      try { open.focus(); } catch (e2) { /* nothing */ }
    }

    function onClick(e) {
      try {
        if (!owned() || !kindOf(route())) { return; }
        var c = controlOf(e.target);
        if (!c) { return; }
        e.preventDefault();
        e.stopImmediatePropagation();
        e.stopPropagation();
        dialog(c);
      } catch (x) { /* never break GL */ }
    }
    function onKey(e) {
      if (st.dialog && (e.key === 'Escape' || e.key === 'Esc')) { closeDialog(); }
    }

    function apply(status) {
      st.status = status;
      st.port = portOf(status && status.luci_port) || st.port;
      if (!owned()) { closeDialog(); removeBanner(); }
      ensure();
    }
    function cookie(name) {
      var parts = String(doc.cookie || '').split(';');
      for (var i = 0; i < parts.length; i++) {
        var p = parts[i].replace(/^\s+/, '');
        if (p.indexOf(name + '=') === 0) { return p.slice(name.length + 1); }
      }
      return '';
    }
    function fetchStatus() {
      try {
        if (!kindOf(route()) || (doc.hidden === true)) { return; }
        var x = new win.XMLHttpRequest();
        x.open('POST', '/rpc', true);
        x.setRequestHeader('Content-Type', 'application/json');
        x.timeout = 8000;
        x.onreadystatechange = function () {
          if (x.readyState !== 4) { return; }
          var r = null;
          try { r = JSON.parse(x.responseText); } catch (e) { r = null; }
          if (x.status === 200 && r && r.result && typeof r.result === 'object' && typeof r.result.mode === 'string') {
            st.failed = 0;
            apply(r.result);
          } else {
            st.failed += 1;
            apply({ mode: 'unknown', state: 'unknown', code: 'VPN-OWN-604', channels: [], lang: st.status && st.status.lang });
          }
        };
        x.send(JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'call', params: [cookie('Admin-Token'), 'homensai_ov', 'glui_status', {}] }));
      } catch (e) { /* never break GL */ }
    }

    doc.addEventListener('click', onClick, true);
    doc.addEventListener('keydown', onKey, true);
    win.addEventListener('hashchange', function () { closeDialog(); ensure(); fetchStatus(); });
    if (win.MutationObserver && doc.body) {
      try { new win.MutationObserver(later).observe(doc.body, { childList: true, subtree: true }); } catch (e) { /* nothing */ }
    }
    if (doc.addEventListener) { doc.addEventListener('visibilitychange', function () { if (!doc.hidden) { fetchStatus(); } }); }
    st.poll = win.setInterval(fetchStatus, POLL_MS);
    ensure();
    fetchStatus();
    api.ensure = ensure;
    api.apply = apply;
    api.fetch = fetchStatus;
    api.closeDialog = closeDialog;
    return api;
  }

  return { VERSION: VERSION, PAGE: PAGE, routeOf: routeOf, kindOf: kindOf, langOf: langOf, controlOf: controlOf, describe: describe,
           start: start, T: T, ANCHORS: ANCHORS, POWER: POWER };
}));
