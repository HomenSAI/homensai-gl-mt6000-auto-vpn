// HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
// a12-111 glui: node tests of the script injected into GL's admin pages (router/files/usr/lib/homensai-ov/glui/glui.js) against the
// fixtures of GL 4.11.0 (tests/fixtures/glui: gl_home.html as served, the VPN pages reconstructed from GL's view bundles).
// Run: node router/ownvpn/tests/glui/test_glui.js <repo root>   (test_ov_glui111.py runs it when node is installed). Exit 0 = all passed.
'use strict';
const fs = require('fs');
const path = require('path');
const assert = require('assert');
const { makeWindow, Event } = require('./minidom');

const ROOT = path.resolve(process.argv[2] || path.join(__dirname, '..', '..', '..', '..'));
const SRC = path.join(ROOT, 'router/files/usr/lib/homensai-ov/glui/glui.js');
const FIX = path.join(ROOT, 'router/ownvpn/tests/fixtures/glui');
const G = require(SRC);
const fx = (n) => fs.readFileSync(path.join(FIX, n), 'utf8');

const ON = { v: 1, mode: 'on', state: 'on', wan: 'up', lang: 'ru', page: '/cgi-bin/luci/admin/services/homensai-vpn',
  channels: [{ id: 'c1', role: 'pair', proto: 'wireguard', server: 'de1605.nordvpn.com', country: 'DE' },
             { id: 'c2', role: 'lane', proto: 'openvpn', server: 'de1552.nordvpn.com', country: 'DE', connecting: true }] };

// a fake XMLHttpRequest: every request is kept; respond(i, status, obj) answers it
function xhrClass(log) {
  return function XHR() {
    const x = { headers: {}, readyState: 0, status: 0, responseText: '' };
    x.open = (m, u) => { x.method = m; x.url = u; };
    x.setRequestHeader = (k, v) => { x.headers[k] = v; };
    x.send = (b) => { x.body = b; log.push(x); };
    x.respond = (status, obj) => { x.status = status; x.responseText = typeof obj === 'string' ? obj : JSON.stringify(obj); x.readyState = 4; x.onreadystatechange(); };
    return x;
  };
}

function page(fixture, hash, opt) {
  opt = opt || {};
  const w = makeWindow(fx(fixture), hash);
  const calls = [];
  w.document.cookie = 'theme=dark; Admin-Token=abc123def';
  const log = [];
  w.XMLHttpRequest = xhrClass(log);
  // GL's own Vue click handlers: bubbling listeners on the elements GL binds
  for (const e of w.document.querySelectorAll('[data-gl-handler]')) e.addEventListener('click', () => calls.push(e.getAttribute('data-gl-handler')));
  const api = G.start(w, w.document);
  if (opt.status !== undefined) log[0].respond(200, { jsonrpc: '2.0', id: 1, result: opt.status });
  return { w, d: w.document, api, calls, log };
}
const click = (el) => el.dispatchEvent(new Event('click'));
const banner = (d) => d.querySelector('[data-hs-glui="banner"]');
const dialog = (d) => d.querySelector('[data-hs-glui="dialog"]');

const tests = [];
const test = (name, fn) => tests.push([name, fn]);

test('routes and kinds', () => {
  assert.strictEqual(G.routeOf('#/vpndashboard'), 'vpndashboard');
  assert.strictEqual(G.routeOf('#/vpn-client?x=1'), 'vpn-client');
  assert.strictEqual(G.routeOf('#/wgclient/2'), 'wgclient');
  assert.strictEqual(G.routeOf(''), 'internet');
  assert.strictEqual(G.routeOf('#/'), 'internet');
  assert.strictEqual(G.kindOf('ovpnclient'), 'vpn');
  assert.strictEqual(G.kindOf('internet'), 'dash');
  assert.strictEqual(G.kindOf('wireless'), null);
  assert.strictEqual(G.langOf('ru'), 'ru');
  assert.strictEqual(G.langOf('RU-ru'), 'ru');
  assert.strictEqual(G.langOf('en'), 'en');
  assert.strictEqual(G.langOf('de'), 'en');
  assert.strictEqual(G.langOf(undefined), 'en');
});

test('controls of GL 4.11.0 are classified, everything else is not', () => {
  const w = makeWindow(fx('vpndashboard.html'), '#/vpndashboard');
  const d = w.document;
  assert.strictEqual(G.controlOf(d.querySelector('.tunnel-card__power-btn')), 'power');
  assert.strictEqual(G.controlOf(d.querySelector('.icon-power-switch.power-icon')), 'power');
  assert.strictEqual(G.controlOf(d.querySelector('.tunnel-card__power-btn .circle')), 'power');
  assert.strictEqual(G.controlOf(d.querySelector('.express-tunnel-card__power-btn i')), 'power');
  assert.strictEqual(G.controlOf(d.querySelector('.gl-switch input')), null);
  assert.strictEqual(G.controlOf(d.querySelector('[data-gl-handler="handleApply"]')), null);
  assert.strictEqual(G.controlOf(d.querySelector('.tunnel-card__name')), null);
  const w2 = makeWindow(fx('vpn_client.html'), '#/vpn-client');
  const items = w2.document.querySelectorAll('.gl-dropdown-item');
  assert.deepStrictEqual(items.map((i) => G.controlOf(i)), ['startstop', 'startstop', null, null]);
  assert.strictEqual(G.controlOf(items[0].querySelector('.icon-play')), 'startstop');
  assert.strictEqual(G.controlOf(w2.document.querySelector('.toggle-inp')), null);
  const w3 = makeWindow(fx('future_layout.html'), '#/vpndashboard');
  for (const e of w3.document.querySelectorAll('*')) assert.strictEqual(G.controlOf(e), null, e.className);
});

test('vpndashboard: the power button is caught in the capture phase, GL handler never runs', () => {
  const p = page('vpndashboard.html', '#/vpndashboard', { status: ON });
  const b = banner(p.d);
  assert.ok(b, 'note shown');
  assert.strictEqual(b.nextSibling, p.d.querySelector('.vpn-dashboard-wrapper'), 'note before GL wrapper');
  assert.ok(/VPN этого роутера работает через HomenS\.AI «Свой VPN»/.test(b.textContent));
  assert.ok(b.textContent.includes('Основной канал: WireGuard, de1605.nordvpn.com (DE)'));
  assert.ok(b.textContent.includes('Линия c2: OpenVPN, de1552.nordvpn.com (DE), подключается'));
  assert.strictEqual(b.querySelector('a').getAttribute('href'), '/cgi-bin/luci/admin/services/homensai-vpn');
  const ok = click(p.d.querySelector('.icon-power-switch.power-icon'));
  assert.strictEqual(ok, false, 'default prevented');
  assert.deepStrictEqual(p.calls, [], 'GL handler not called');
  const dl = dialog(p.d);
  assert.ok(dl && dl.textContent.includes('VPN-OWN-603 (005-015-603)'));
  assert.strictEqual(dl.querySelector('[role="dialog"]').getAttribute('data-control'), 'power');
  assert.strictEqual(p.d.activeElement.getAttribute('data-act'), 'open');
  click(dl.querySelector('[data-act="cancel"]'));
  assert.strictEqual(dialog(p.d), null, 'cancel closes');
  click(p.d.querySelector('.express-tunnel-card__power-btn'));
  assert.ok(dialog(p.d));
  click(dialog(p.d).querySelector('[data-act="open"]'));
  assert.strictEqual(p.w.location.assigned, '/cgi-bin/luci/admin/services/homensai-vpn');
  assert.strictEqual(dialog(p.d), null);
  // GL controls that are not the VPN on/off still work
  click(p.d.querySelector('[data-gl-handler="handleApply"]'));
  click(p.d.querySelector('.gl-switch'));
  assert.deepStrictEqual(p.calls, ['handleApply', 'killswitch']);
});

test('a13-157: the link names LuCI\'s port before the first answer and after a failed one', () => {
  const w = makeWindow(fx('vpndashboard.html'), '#/vpndashboard');
  const s = w.document.createElement('script');
  s.setAttribute('data-luci-port', '8080');
  w.document.body.appendChild(s);
  w.location.protocol = 'http:'; w.location.hostname = '192.168.12.1'; w.location.port = '';
  const api = G.start(w, w.document);
  const want = 'http://192.168.12.1:8080/cgi-bin/luci/admin/services/homensai-vpn';
  const href = () => banner(w.document).querySelector('a').getAttribute('href');
  assert.strictEqual(href(), want, 'no answer yet');
  w.location.protocol = 'https:'; api.apply(Object.assign({}, ON, { luci_port: 8080 }));
  assert.strictEqual(href(), want, 'GL on https: the port of listen_http is plain http');
  w.location.protocol = 'http:';
  api.apply(Object.assign({}, ON, { luci_port: 8081 }));
  assert.strictEqual(href(), want.replace('8080', '8081'), 'the answer wins');
  api.apply({ mode: 'unknown', state: 'unknown', code: 'VPN-OWN-604', channels: [] });
  assert.strictEqual(href(), want.replace('8080', '8081'), 'a failed answer keeps the port');
});

test('the rpc request: GL session from the cookie, object homensai_ov, never anything else', () => {
  const p = page('vpndashboard.html', '#/vpndashboard');
  assert.strictEqual(p.log.length, 1);
  const x = p.log[0];
  assert.strictEqual(x.method, 'POST');
  assert.strictEqual(x.url, '/rpc');
  assert.deepStrictEqual(JSON.parse(x.body), { jsonrpc: '2.0', id: 1, method: 'call', params: ['abc123def', 'homensai_ov', 'glui_status', {}] });
  assert.ok(!banner(p.d).textContent.includes('abc123def'));
});

test('vpn-client: Start/Stop of the row menu caught, Modify/Delete pass', () => {
  const p = page('vpn_client.html', '#/vpn-client', { status: Object.assign({}, ON, { lang: 'en' }) });
  const items = p.d.querySelectorAll('.gl-dropdown-item');
  click(items[0].querySelector('.icon-play'));
  assert.ok(dialog(p.d));
  assert.ok(dialog(p.d).textContent.includes('The VPN is controlled by «Own VPN»'));
  p.api.closeDialog();
  click(items[1]);
  click(items[2]);
  click(items[3]);
  assert.deepStrictEqual(p.calls, ['handleModify', 'handleRemoveSingle']);
  assert.strictEqual(banner(p.d).nextSibling, p.d.querySelector('.vpn-client-wrapper'));
  assert.ok(banner(p.d).textContent.includes('Main channel: WireGuard, de1605.nordvpn.com (DE)'));
});

test('Escape closes the dialog', () => {
  const p = page('vpndashboard.html', '#/vpndashboard', { status: ON });
  click(p.d.querySelector('.tunnel-card__power-btn'));
  const ev = Object.assign(new Event('keydown'), { key: 'Escape' });
  p.d.dispatchEvent(ev);
  assert.strictEqual(dialog(p.d), null);
});

test('mode off: no note, no interception (GL works as normal)', () => {
  const p = page('vpndashboard.html', '#/vpndashboard', { status: { v: 1, mode: 'off', state: 'off', channels: [], lang: 'ru' } });
  assert.strictEqual(banner(p.d), null);
  click(p.d.querySelector('.tunnel-card__power-btn'));
  assert.strictEqual(dialog(p.d), null);
  assert.deepStrictEqual(p.calls, ['handleChangeEnable']);
});

test('mode turns off while the tab is open: the next status removes everything', () => {
  const p = page('vpndashboard.html', '#/vpndashboard', { status: ON });
  click(p.d.querySelector('.tunnel-card__power-btn'));
  assert.ok(dialog(p.d));
  p.api.fetch();
  p.log[1].respond(200, { jsonrpc: '2.0', id: 1, result: { v: 1, mode: 'off', state: 'off', channels: [] } });
  assert.strictEqual(dialog(p.d), null);
  assert.strictEqual(banner(p.d), null);
  click(p.d.querySelector('.tunnel-card__power-btn'));
  assert.deepStrictEqual(p.calls, ['handleChangeEnable']);
});

test('no status (session expired / no object): note with VPN-OWN-604, interception stays', () => {
  const p = page('vpndashboard.html', '#/vpndashboard');
  p.log[0].respond(200, { jsonrpc: '2.0', id: 1, error: { code: -32000, message: 'Access denied' } });
  const b = banner(p.d);
  assert.ok(b.textContent.includes('VPN-OWN-604 (005-015-604)'));
  click(p.d.querySelector('.tunnel-card__power-btn'));
  assert.ok(dialog(p.d));
  assert.deepStrictEqual(p.calls, []);
  const p2 = page('vpndashboard.html', '#/vpndashboard');
  p2.log[0].respond(500, 'garbage');
  assert.ok(banner(p2.d).textContent.includes('VPN-OWN-604'));
});

test('stale module: state line + 604', () => {
  const d = G.describe({ mode: 'on', state: 'stale', code: 'VPN-OWN-604', channels: [] }, 'ru');
  assert.strictEqual(d.state, 'Состояние: модуль не отвечает');
  assert.ok(d.code.startsWith('VPN-OWN-604'));
  const e = G.describe({ mode: 'on', state: 'nowan', channels: [{ role: 'pair', proto: 'openvpn' }] }, 'en');
  assert.strictEqual(e.state, 'State: no internet from the provider (WAN)');
  assert.deepStrictEqual(e.channels, ['Main channel: OpenVPN, no server chosen']);
  assert.strictEqual(e.code, null);
  const u = G.describe({ mode: 'weird', state: '<b>x</b>', channels: 'no' }, 'en');
  assert.strictEqual(u.state, 'State: state unknown');
  assert.deepStrictEqual(u.channels, []);
});

test('describe uses only whitelisted fields (an extra key never reaches the page)', () => {
  const d = G.describe({ mode: 'on', state: 'on', channels: [{ role: 'pair', proto: 'wireguard', server: 's', country: 'DE', pub: 'SECRETKEY', host: '10.1.2.3' }], psk: 'X', sid: 'Y' }, 'en');
  const s = JSON.stringify(d);
  for (const bad of ['SECRETKEY', '10.1.2.3', '"X"', '"Y"']) assert.ok(!s.includes(bad), bad);
});

test('internet dashboard: a small fixed note, its VPN button still works', () => {
  const p = page('internet.html', '#/internet', { status: ON });
  const b = banner(p.d);
  assert.ok(b.className.includes('hs-glui-dash') && b.className.includes('hs-glui-fixed'));
  assert.strictEqual(b.parentNode, p.d.body);
  assert.ok(b.textContent.includes('VPN работает через «Свой VPN» · Состояние: работает'));
  click(p.d.querySelector('[data-gl-handler="handleToVPN"]'));
  assert.deepStrictEqual(p.calls, ['handleToVPN']);
});

test('future GL layout: only the fixed note, every GL handler runs', () => {
  const p = page('future_layout.html', '#/vpndashboard', { status: ON });
  const b = banner(p.d);
  assert.ok(b && b.className.includes('hs-glui-fixed'));
  assert.strictEqual(b.parentNode, p.d.body);
  click(p.d.querySelector('.tile-power i'));
  click(p.d.querySelector('.menu-entry'));
  assert.deepStrictEqual(p.calls, ['toggle', 'other']);
  assert.strictEqual(dialog(p.d), null);
});

test('other GL pages: no note, no interception, no polling', () => {
  const p = page('vpndashboard.html', '#/wireless');
  assert.strictEqual(p.log.length, 0);
  assert.strictEqual(banner(p.d), null);
  click(p.d.querySelector('.tunnel-card__power-btn'));
  assert.deepStrictEqual(p.calls, ['handleChangeEnable']);
  // route change to the VPN page: the note comes, the status is asked
  p.w.location.hash = '#/vpndashboard';
  p.w.fire('hashchange');
  assert.ok(banner(p.d));
  assert.strictEqual(p.log.length, 1);
});

test('the note comes back when Vue removes it; ensure is idempotent', () => {
  const p = page('vpndashboard.html', '#/vpndashboard', { status: ON });
  const b = banner(p.d);
  p.api.ensure();
  assert.strictEqual(banner(p.d), b, 'same node kept');
  b.parentNode.removeChild(b);
  assert.strictEqual(banner(p.d), null);
  p.api.ensure();
  assert.ok(banner(p.d));
  assert.strictEqual(p.d.querySelectorAll('[data-hs-glui="banner"]').length, 1);
});

test('our own dialog buttons are never classified as GL controls', () => {
  const p = page('vpn_client.html', '#/vpn-client', { status: ON });
  click(p.d.querySelector('.icon-stop'));
  for (const e of dialog(p.d).querySelectorAll('*')) assert.strictEqual(G.controlOf(e), null);
});

test('page link is only our LuCI page', () => {
  const p = page('vpndashboard.html', '#/vpndashboard', { status: Object.assign({}, ON, { page: 'https://evil.example/' }) });
  assert.strictEqual(banner(p.d).querySelector('a').getAttribute('href'), '/cgi-bin/luci/admin/services/homensai-vpn');
});

test('CSP-safe source: no eval, no Function, no innerHTML, no document.write, no string timers', () => {
  const s = fs.readFileSync(SRC, 'utf8');
  for (const bad of [/\beval\s*\(/, /new\s+Function\b/, /innerHTML/, /outerHTML/, /document\.write/, /insertAdjacentHTML/, /setTimeout\(\s*['"]/, /\.style\./]) {
    assert.ok(!bad.test(s), String(bad));
  }
  const css = fs.readFileSync(path.join(path.dirname(SRC), 'glui.css'), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '').replace(/@media[^{]*\{/g, '');
  assert.ok(!/expression\(|url\(|@import/.test(css));
  for (const sel of css.match(/(^|\})\s*([^{}@]+)\{/g) || []) {
    for (const part of sel.replace(/[{}]/g, '').split(',')) {
      const t = part.trim();
      if (t) assert.ok(/^\.hs-glui/.test(t), 'only our classes: ' + t);
    }
  }
});

test('the script loads in a page without module (browser) and starts without throwing', () => {
  const vm = require('vm');
  const w = makeWindow(fx('vpndashboard.html'), '#/vpndashboard');
  const log = []; w.XMLHttpRequest = xhrClass(log);
  w.window = w;
  vm.runInNewContext(fs.readFileSync(SRC, 'utf8'), w);
  assert.strictEqual(log.length, 1);
  assert.ok(banner(w.document));
  // a page whose DOM throws: still no exception out of the script
  const bad = { document: { get body() { throw new Error('boom'); }, documentElement: null, addEventListener() {} }, location: { hash: '#/vpndashboard' },
    addEventListener() {}, setTimeout() {}, setInterval() {} };
  bad.window = bad;
  vm.runInNewContext(fs.readFileSync(SRC, 'utf8'), bad);
});

let failed = 0;
for (const [name, fn] of tests) {
  try { fn(); console.log('ok   ' + name); } catch (e) { failed++; console.log('FAIL ' + name + '\n     ' + (e && e.stack || e)); }
}
console.log((tests.length - failed) + '/' + tests.length + ' passed');
process.exit(failed ? 1 : 0);
