# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 nordpool: «Автопул провайдера» (ov_autopool, both twins) on the recorded NordVPN API answers of 01.12.2026
(fixtures/nordkeys/nord_ua_225.json - Kyiv, 12 servers; nord_de_berlin.json - Berlin; every technology, the public list).
  NP-1  in use: the cities / countries and protocols of the OWNER's NordVPN servers (WireGuard + OpenVPN), never of the auto servers
  NP-2  fetch + store with the cap: every list asked through the live device only (`--interface if!ovo1`), the least loaded servers
        of each city and protocol up to autopool_max, marked origin 'autopool', at the END of the lists (the owner's servers first)
  NP-3  dead: a WireGuard auto server the background check found silent (VPN-OWN-149) and an OpenVPN auto host the probe calls refused
        leave and are replaced from the same city; not taken again (the dead memory)
  NP-4  retired / no longer offered: an auto server missing from the list leaves at the next refresh and is replaced
  NP-5  never direct: no live VPN device = not one command (VPN-OWN-685), said once per streak by the daemon's runs
  NP-6  the setting off: nothing fetched, the auto servers leave (VPN-OWN-686); a server a tunnel carries now stays
  NP-7  no extra logins: one OpenVPN entry, the same account / CA / TLS key, the secrets untouched, the hosts are probe targets
  NP-8  the daemon: autopool-bg spawned when due (24 h, 3 / 15 min after a failure, at once after a death - not before KICK_GAP)
  NP-10 the provider moved a server (same name + key, another station): the copy updated at once (VPN-OWN-692, WireGuard and every
        OpenVPN port of it); a WireGuard key changed on an owner's server = VPN-OWN-690 (not used until the next import); a failed
        handshake of an owner's server makes the refresh run at once (not before KICK_GAP)
  NP-9  the wiring: settings (both twins), status view, the page row origin, codes, Telegram kind
Python is the reference; the Lua twin must answer alike on the same inputs."""
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str((PKG / 'py').resolve()))
import ov_autopool as AP  # noqa: E402
import ov_codes  # noqa: E402
import ov_exec  # noqa: E402
import ov_main  # noqa: E402
import ov_ovprobe  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')
FXD = HERE / 'fixtures' / 'nordkeys'
UA_LIST = (FXD / 'nord_ua_225.json').read_text(encoding='utf-8')
DE_LIST = (FXD / 'nord_de_berlin.json').read_text(encoding='utf-8')
API_IP = '104.17.49.74'
DE, UA, BERLIN, KYIV = 81, 225, 2181458, 8626766
COUNTRIES = json.dumps([{'id': DE, 'code': 'DE', 'name': 'Germany', 'cities': [{'id': BERLIN, 'name': 'Berlin', 'dns_name': 'berlin'}]},
                        {'id': UA, 'code': 'UA', 'name': 'Ukraine', 'cities': [{'id': KYIV, 'name': 'Kyiv', 'dns_name': 'kyiv'}]}])


def pub_of(text, name):
    for r in json.loads(text):
        if r['hostname'] == name:
            for t in r['technologies']:
                if t['identifier'] == 'wireguard_udp':
                    return t['metadata'][0]['value']
    raise KeyError(name)


def station_of(text, name):
    return next(r['station'] for r in json.loads(text) if r['hostname'] == name)


def norm(x):
    """the twins' JSON alike: an empty list / object = {}, a null value in an object = no key"""
    if isinstance(x, dict):
        return {k: norm(v) for k, v in x.items() if v is not None}
    if isinstance(x, list):
        return [norm(v) for v in x] if x else {}
    if isinstance(x, float) and x.is_integer():
        return int(x)
    return x


def model():
    """The owner's copy: WireGuard ua65 (Kyiv, t1 - the pair's carrier) and de1550 (Berlin, t2), OpenVPN ua68 UDP 1194 (v1)."""
    return {'identities': [{'id': 'i1', 'source': 'wireguard:peer_1', 'provider': 'nordvpn', 'address': ['10.5.0.2/32'], 'mtu': 1420}],
            'servers': [{'id': 's1', 'source': 'wireguard:peer_1', 'name': 'ua65.nordvpn.com', 'host': station_of(UA_LIST, 'ua65.nordvpn.com'),
                         'port': 51820, 'pub': pub_of(UA_LIST, 'ua65.nordvpn.com'), 'psk': False, 'identity': 'i1', 'keepalive': 25,
                         'country': 'ua', 'city': 'kyiv', 'usable': True, 'provider': 'nordvpn'},
                        {'id': 's2', 'source': 'wireguard:peer_2', 'name': 'de1550.nordvpn.com', 'host': station_of(DE_LIST, 'de1550.nordvpn.com'),
                         'port': 51820, 'pub': pub_of(DE_LIST, 'de1550.nordvpn.com'), 'psk': False, 'identity': 'i1', 'keepalive': 25,
                         'country': 'de', 'city': 'berlin', 'usable': True, 'provider': 'nordvpn'}],
            'tunnels': [{'id': 't1', 'dev': 'ovw1', 'kind': 'wg', 'gl_iface': 'wgclient1', 'identity': 'i1', 'servers': ['s1'], 'active': 's1',
                         'countries': ['ua'], 'cost': 0},
                        {'id': 't2', 'dev': 'ovw2', 'kind': 'wg', 'gl_iface': 'wgclient2', 'identity': 'i1', 'servers': ['s2'], 'active': 's2',
                         'countries': ['de'], 'cost': 0}],
            'openvpn': [{'id': 'v1', 'kind': 'ovpn', 'dev': 'ovo1', 'tls': 'auth', 'secrets': 'ovpn:v1', 'gl_iface': 'ovpnclient1', 'role': 'pair',
                         'active': 0, 'servers': [{'id': 'h1', 'host': '187.40.16.55', 'port': 1194, 'proto': 'udp', 'x509': 'CN=ua68.nordvpn.com',
                                                   'x509_type': 'name', 'name': 'ua68.nordvpn.com', 'country': 'ua'}]}],
            'channels': [{'id': 'c1', 'role': 'pair', 'table': 5201, 'prio': 5290, 'members': ['t1', 'v1'], 'active': 't1', 'primary': 't1'}],
            'own': {'v': 1, 'rev': 3}}


def resp(ua=UA_LIST, de=DE_LIST):
    out = {'doh:api.nordvpn.com': [0, json.dumps({'Status': 0, 'Answer': [{'name': 'x.', 'type': 1, 'data': API_IP}]})],
           'countries': [0, COUNTRIES]}
    for tech in ('wireguard_udp', 'openvpn_udp'):
        out['city:%d:%s' % (KYIV, tech)] = [0, ua]
        out['city:%d:%s' % (BERLIN, tech)] = [0, de]
    return out


def kind(argv):
    if argv[0] != 'curl':
        return 'other'
    u = argv[-1]
    if 'dns.google/resolve?name=' in u:
        return 'doh:' + u.split('name=', 1)[1].split('&', 1)[0]
    if u.endswith('/countries'):
        return 'countries'
    tech = u.split('identifier]=', 1)[1].split('&', 1)[0] if 'identifier]=' in u else '?'
    for k, tag in (('filters[country_city_id]=', 'city:'), ('filters[country_id]=', 'country:')):
        if k in u:
            return tag + u.split(k, 1)[1].split('&', 1)[0] + ':' + tech
    return 'curl?'


def dirs(t, mdl, settings=None, mode='on'):
    d = tempfile.mkdtemp()
    t.addCleanup(shutil.rmtree, d, True)
    conf, ram, root = (os.path.join(d, x) for x in ('conf', 'ram', 'root'))
    for x in (conf, ram, root):
        os.makedirs(x)
    Path(conf, 'mode.json').write_text(json.dumps({'mode': mode}), encoding='utf-8')
    Path(conf, 'model.json').write_text(json.dumps(mdl), encoding='utf-8')
    Path(conf, 'secrets.json').write_text(json.dumps({'ovpn:v1': {'user': 'TEST-ONLY', 'ca': 'TEST'}}), encoding='utf-8')
    Path(conf, 'settings.json').write_text(json.dumps(dict({'autopool_max': 3}, **(settings or {}))), encoding='utf-8')
    return conf, ram, root


def run_py(conf, ram, root, steps):
    said = []
    clock = {'now': 0}
    box = {'resp': {}, 'calls': []}

    def run(argv, stdin=None, timeout=None, max_out=None):
        box['calls'].append(list(argv))
        r = box['resp'].get(kind(argv))
        if r is None:
            return 1, '', ''
        return r[0], r[1], ''
    a = ov_main.App(conf, ram, out=said.append)
    a.root = root
    a.ctx.clock = lambda: clock['now']
    a.ctx.wall = lambda: 1800000000
    a.ctx.run = run
    res = []
    for st in steps:
        clock['now'] = st['now']
        box['resp'] = st.get('resp') or {}
        box['calls'] = []
        if 'egress' in st:
            if not st['egress']:
                try:
                    os.remove(os.path.join(ram, 'egress.json'))
                except OSError:
                    pass
            else:
                ov_exec.write_json(os.path.join(ram, 'egress.json'), {'v': 1, 'up': st['now'], 'devs': [
                    {'dev': 'ovo1', 'tunnel': 'v1', 'role': 'pair', 'ok': st['now']}]}, sync=False)
        for name, v in (st.get('files') or {}).items():
            ov_exec.write_json(os.path.join(ram, name), v, sync=False)
        for k, v in (st.get('set') or {}).items():
            a.settings[k] = v
        if st['op'] == 'autopool':
            r = AP.run(a, st.get('bg') is True)
        elif st['op'] == 'tick':
            a._autopool_next = None
            r = AP.tick(a)
        elif st['op'] == 'status':
            r = {'settings': {}}
            AP.status(a, r, None)
        res.append({'r': r, 'calls': box['calls']})
    return {'res': res, 'said': said}


def lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_nordpool111.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True,
                       text=True, encoding='utf-8', timeout=120, env=dict(os.environ, OV_MAIN_LIB='1'))
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-3000:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


def codes_said(said):
    return [ln.split(' ')[0] for ln in said]


class Base(unittest.TestCase):
    maxDiff = None

    def both(self, mdl, steps, settings=None, mode='on'):
        conf, ram, root = dirs(self, mdl, settings, mode)
        py = run_py(conf, ram, root, steps)
        pm = ov_exec.read_json(os.path.join(conf, 'model.json'))
        if LUA:
            conf2, ram2, root2 = dirs(self, mdl, settings, mode)
            lu = lua({'op': 'app', 'conf': conf2, 'ram': ram2, 'root': root2, 'steps': steps})
            self.assertEqual(codes_said(lu['said']), codes_said(py['said']))
            self.assertEqual([ln.split(' ', 1)[1:] for ln in lu['said']], [ln.split(' ', 1)[1:] for ln in py['said']], 'the same fields')
            for i, (x, y) in enumerate(zip(lu['res'], py['res'])):
                self.assertEqual(norm(x['calls']), norm(y['calls']), 'step %d calls' % i)
                if steps[i]['op'] != 'status':
                    self.assertEqual(norm(x['r']), norm(y['r']), 'step %d answer' % i)
                else:
                    self.assertEqual(norm(x['r']), norm(y['r']), 'step %d status' % i)
            lm = ov_exec.read_json(os.path.join(conf2, 'model.json'))
            self.assertEqual(norm(lm), norm(pm), 'the copy written by both twins')
            self.assertEqual(os.path.exists(os.path.join(root2, 'autopool-spawned.json')),
                             os.path.exists(os.path.join(root, 'autopool-spawned.json')))
        return py, pm, (conf, ram, root)

    def unit(self, steps):
        py = []
        for mod, f, a in steps:
            r = getattr(AP, f)(*copy.deepcopy(a))
            py.append(list(r) if isinstance(r, tuple) else r)
        if LUA:
            lu = lua({'op': 'unit', 'steps': [{'m': m, 'f': f, 'n': len(a), 'a': a} for m, f, a in steps]})['r']
            for i, (x, y) in enumerate(zip(lu, py)):
                self.assertEqual(norm(x), norm(y), (i, steps[i][1]))
        return py


def autos_of(m):
    return [(p, x['id'], x['name']) for p, x, _e in AP.autos(m)]


class InUse(Base):
    def test_np1_areas(self):
        m = model()
        r = self.unit([('ov_autopool', 'areas', [m])])[0]
        self.assertEqual(r, [{'key': 'DE/berlin', 'cc': 'DE', 'city': 'berlin', 'protos': ['wg']},
                             {'key': 'UA/kyiv', 'cc': 'UA', 'city': 'kyiv', 'protos': ['wg', 'udp']}])
        # an auto server never makes an area; an OpenVPN host of a country with two WireGuard cities = the country
        m2 = model()
        m2['servers'].append(dict(m2['servers'][1], id='s9', name='pl100.nordvpn.com', city='warsaw', origin='autopool', ap='PL/warsaw'))
        m2['servers'].append(dict(m2['servers'][0], id='s8', name='ua90.nordvpn.com', city='lviv'))
        r2 = self.unit([('ov_autopool', 'areas', [m2])])[0]
        self.assertEqual([a['key'] for a in r2], ['DE/berlin', 'UA', 'UA/kyiv', 'UA/lviv'])
        self.assertEqual(next(a for a in r2 if a['key'] == 'UA')['protos'], ['udp'])
        cmap = {'DE': DE, 'DE/berlin': BERLIN, 'UA': UA}  # no Kyiv in the countries answer: the country (fallback)
        ls = self.unit([('ov_autopool', 'lists_of', [r, cmap])])[0]
        self.assertEqual(ls, [{'area': 'DE/berlin', 'protos': ['wg'], 'tech': 'wireguard_udp', 'id': BERLIN, 'city': True},
                              {'area': 'UA/kyiv', 'protos': ['wg'], 'tech': 'wireguard_udp', 'id': UA, 'city': False},
                              {'area': 'UA/kyiv', 'protos': ['udp'], 'tech': 'openvpn_udp', 'id': UA, 'city': False}])

    def test_np1_offered(self):
        from ov_proof import parse_list
        recs = parse_list(UA_LIST)[0]
        r = self.unit([('ov_autopool', 'offered', [recs, 'wg']), ('ov_autopool', 'offered', [recs, 'udp'])])
        self.assertEqual(len(r[0]), 12)
        loads = [x['load'] for x in r[0]]
        self.assertEqual(loads, sorted(loads), 'the least loaded first')
        self.assertTrue(all(x['pub'] for x in r[0]) and not any(x['pub'] for x in r[1]))


class Fill(Base):
    def first(self, n=3):
        steps = [{'op': 'autopool', 'now': 100, 'egress': True, 'resp': resp()}]
        return self.both(model(), steps, {'autopool_max': n})

    def test_np2_fetch_store_cap_order(self):
        py, pm, _d = self.first()
        calls = py['res'][0]['calls']
        self.assertTrue(calls)
        for c in calls:
            self.assertEqual(c[0], 'curl')
            i = c.index('--interface')
            self.assertEqual(c[i + 1], 'if!ovo1', 'NP-2: every request bound to the live VPN device')
        self.assertEqual(sorted(set(kind(c) for c in calls)), sorted(['doh:api.nordvpn.com', 'countries', 'city:%d:wireguard_udp' % KYIV,
                                                                      'city:%d:openvpn_udp' % KYIV, 'city:%d:wireguard_udp' % BERLIN]))
        self.assertEqual(AP.counts(pm), {'wg:UA/kyiv': 3, 'udp:UA/kyiv': 3, 'wg:DE/berlin': 3})
        t1, t2 = pm['tunnels']
        self.assertEqual(t1['servers'][0], 's1', 'the owner first')
        self.assertEqual(t2['servers'][0], 's2')
        self.assertEqual(len(t1['servers']), 4)
        self.assertEqual(pm['openvpn'][0]['servers'][0]['id'], 'h1')
        self.assertEqual(pm['openvpn'][0]['active'], 0)
        names = [x['name'] for x in pm['servers'][2:]]
        self.assertNotIn('ua65.nordvpn.com', names, 'the owner server is never taken twice')
        recs = {r['hostname']: r for r in json.loads(UA_LIST)}
        ua = [x for x in pm['servers'] if x.get('ap') == 'UA/kyiv']
        for x in ua:
            self.assertEqual((x['origin'], x['identity'], x['port'], x['country'], x['city']), ('autopool', 'i1', 51820, 'ua', 'kyiv'))
            self.assertEqual(x['host'], recs[x['name']]['station'])
            self.assertEqual(x['pub'], pub_of(UA_LIST, x['name']))
        lo = sorted(r['load'] for n, r in recs.items() if n != 'ua65.nordvpn.com')
        self.assertEqual(sorted(recs[x['name']]['load'] for x in ua), lo[:3], 'the least loaded')
        hosts = [h for h in pm['openvpn'][0]['servers'] if h.get('origin') == 'autopool']
        self.assertEqual(len(hosts), 3)
        for h in hosts:
            self.assertEqual((h['proto'], h['port'], h['x509'], h['x509_type']), ('udp', 1194, 'CN=' + h['name'], 'name'))
            self.assertNotEqual(h['name'], 'ua68.nordvpn.com')
        self.assertEqual(codes_said(py['said']), [C('OWN-AUTOPOOL-CHANGED')])
        self.assertIn('added=9', py['said'][0])
        self.assertEqual(pm['own']['rev'], 4)
        # a second run with the same answers: nothing changes, nothing said
        conf, ram, root = _d
        py2 = run_py(conf, ram, root, [{'op': 'autopool', 'now': 200, 'egress': True, 'resp': resp()}])
        self.assertEqual(py2['said'], [])
        self.assertEqual(ov_exec.read_json(os.path.join(conf, 'model.json')), pm)

    def test_np7_no_extra_logins(self):
        _py, pm, (conf, _ram, _root) = self.first()
        self.assertEqual(len(pm['openvpn']), 1, 'no new OpenVPN tunnel / account')
        self.assertEqual(pm['openvpn'][0]['secrets'], 'ovpn:v1')
        self.assertEqual(json.loads(Path(conf, 'secrets.json').read_text(encoding='utf-8')), {'ovpn:v1': {'user': 'TEST-ONLY', 'ca': 'TEST'}})
        self.assertEqual(len(pm['identities']), 1)
        tg = ov_ovprobe.targets(pm)
        self.assertEqual(len(tg), 4, 'the probe without a login judges the new hosts (no login spent)')
        self.assertEqual(pm['channels'], model()['channels'], 'the lines are not changed')

    def test_np2_cap_ten_default(self):
        _py, pm, _d = self.first(10)
        self.assertEqual(AP.counts(pm), {'wg:UA/kyiv': 10, 'udp:UA/kyiv': 10, 'wg:DE/berlin': 10})


class Replace(Base):
    def test_np3_dead_replaced(self):
        m0 = model()
        conf, ram, root = dirs(self, m0, {'autopool_max': 3})
        run_py(conf, ram, root, [{'op': 'autopool', 'now': 100, 'egress': True, 'resp': resp()}])
        m1 = ov_exec.read_json(os.path.join(conf, 'model.json'))
        wg = next(x for x in m1['servers'] if x.get('ap') == 'UA/kyiv')
        oh = next(h for h in m1['openvpn'][0]['servers'] if h.get('origin') == 'autopool')
        files = {'ctl.json': {'warm': {'fail': {wg['id']: 900}, 'ok': {wg['id']: 500}}},
                 'ovprobe.json': {'hosts': {oh['host']: {'state': 'refused', 'at': 900}}}}
        steps = [{'op': 'autopool', 'now': 1000, 'egress': True, 'resp': resp(), 'files': files}]
        py, pm, _d = self.both(m1, steps, {'autopool_max': 3})
        names = [x['name'] for x in pm['servers']]
        self.assertNotIn(wg['name'], names, 'NP-3: the dead WireGuard server left')
        self.assertNotIn(oh['name'], [h['name'] for h in pm['openvpn'][0]['servers']])
        self.assertEqual(AP.counts(pm), {'wg:UA/kyiv': 3, 'udp:UA/kyiv': 3, 'wg:DE/berlin': 3}, 'replaced from the same city')
        self.assertIn('dead=2', py['said'][-1])
        st = ov_exec.read_json(os.path.join(_d[1], AP.FILE))
        self.assertEqual(sorted(st['dead']), sorted(['wg:' + wg['name'], 'udp:' + oh['name']]))

    def test_np3_tick_kick(self):
        m0 = model()
        conf, ram, root = dirs(self, m0, {'autopool_max': 3})
        run_py(conf, ram, root, [{'op': 'autopool', 'now': 100, 'egress': True, 'resp': resp()}])
        m1 = ov_exec.read_json(os.path.join(conf, 'model.json'))
        wg = next(x for x in m1['servers'] if x.get('ap') == 'UA/kyiv')
        st = ov_exec.read_json(os.path.join(ram, AP.FILE))
        files = {AP.FILE: st, 'ctl.json': {'warm': {'fail': {wg['id']: 300}}}}
        py, _pm, (c2, r2, root2) = self.both(m1, [{'op': 'tick', 'now': 500, 'files': files}, {'op': 'tick', 'now': 800}])
        self.assertEqual([x['r'] for x in py['res']], [False, True], 'NP-8: at once after a death, not before KICK_GAP')
        self.assertTrue(os.path.exists(os.path.join(root2, 'autopool-spawned.json')))

    def test_np4_retired_replaced(self):
        m0 = model()
        conf, ram, root = dirs(self, m0, {'autopool_max': 3})
        run_py(conf, ram, root, [{'op': 'autopool', 'now': 100, 'egress': True, 'resp': resp()}])
        m1 = ov_exec.read_json(os.path.join(conf, 'model.json'))
        gone = next(x for x in m1['servers'] if x.get('ap') == 'DE/berlin')
        de = json.dumps([r for r in json.loads(DE_LIST) if r['hostname'] != gone['name']])
        py, pm, _d = self.both(m1, [{'op': 'autopool', 'now': 100000, 'egress': True, 'resp': resp(de=de)}], {'autopool_max': 3})
        self.assertNotIn(gone['name'], [x['name'] for x in pm['servers']], 'NP-4: no longer offered = removed')
        self.assertEqual(AP.counts(pm)['wg:DE/berlin'], 3, 'and replaced')
        self.assertIn('gone=1', py['said'][0])

    def test_np4_owner_stopped_using(self):
        m0 = model()
        conf, ram, root = dirs(self, m0, {'autopool_max': 2})
        run_py(conf, ram, root, [{'op': 'autopool', 'now': 100, 'egress': True, 'resp': resp()}])
        m1 = ov_exec.read_json(os.path.join(conf, 'model.json'))
        m1['servers'] = [x for x in m1['servers'] if x['id'] != 's2']
        m1['tunnels'][1]['servers'] = [i for i in m1['tunnels'][1]['servers'] if i != 's2']
        m1['tunnels'][1]['active'] = m1['tunnels'][1]['servers'][0]
        py, pm, _d = self.both(m1, [{'op': 'autopool', 'now': 100000, 'egress': True, 'resp': resp()}], {'autopool_max': 2})
        self.assertEqual(AP.counts(pm), {'wg:UA/kyiv': 2, 'udp:UA/kyiv': 2, 'wg:DE/berlin': 1},
                         'the Berlin auto servers leave (unused) - except the one the tunnel carries now')
        self.assertIn('unused=1', py['said'][0])


class Guards(Base):
    def test_np5_never_direct(self):
        steps = [{'op': 'autopool', 'now': 100, 'resp': resp(), 'bg': True}, {'op': 'autopool', 'now': 400, 'resp': resp(), 'bg': True}]
        py, pm, _d = self.both(model(), steps)
        self.assertEqual([x['calls'] for x in py['res']], [[], []], 'NP-5: not one command without our VPN')
        self.assertEqual(codes_said(py['said']), [C('OWN-AUTOPOOL-FAIL')], 'said once per streak')
        self.assertIn('reason=no-vpn', py['said'][0])
        self.assertEqual(pm, model())

    def test_np6_disabled(self):
        m0 = model()
        conf, ram, root = dirs(self, m0, {'autopool_max': 2})
        run_py(conf, ram, root, [{'op': 'autopool', 'now': 100, 'egress': True, 'resp': resp()}])
        m1 = ov_exec.read_json(os.path.join(conf, 'model.json'))
        m1['tunnels'][0]['active'] = m1['tunnels'][0]['servers'][1]  # an auto server carries t1 now
        steps = [{'op': 'tick', 'now': 200, 'set': {'autopool': 0}}, {'op': 'autopool', 'now': 300, 'egress': True, 'resp': resp()},
                 {'op': 'autopool', 'now': 400, 'egress': True, 'resp': resp()}]
        py, pm, _d = self.both(m1, steps, {'autopool_max': 2, 'autopool': 0})
        self.assertEqual([x['calls'] for x in py['res']], [[], [], []], 'NP-6: off = nothing fetched')
        self.assertEqual(autos_of(pm), [('wg', m1['tunnels'][0]['active'], next(x['name'] for x in m1['servers']
                                                                                  if x['id'] == m1['tunnels'][0]['active']))],
                         'only the carrying auto server stays')
        self.assertEqual(codes_said(py['said']), [C('OWN-AUTOPOOL-OFF')], 'said once: the carried one leaves later, no repeat')
        self.assertIn('removed=5', py['said'][0])
        # off with no auto server: nothing at all
        py2, pm2, _d2 = self.both(model(), [{'op': 'tick', 'now': 100}, {'op': 'autopool', 'now': 200, 'egress': True, 'resp': resp()}],
                                  {'autopool': 0})
        self.assertEqual(py2['said'], [])
        self.assertEqual([x['calls'] for x in py2['res']], [[], []])
        self.assertEqual(pm2, model())

    def test_np8_tick_due(self):
        steps = [{'op': 'tick', 'now': 100}, {'op': 'tick', 'now': 150}]
        py, _pm, (_c, ram, root) = self.both(model(), steps)
        self.assertEqual([x['r'] for x in py['res']], [True, False], 'a fresh RAM: due at once; then the run marker holds')
        self.assertEqual(json.loads(Path(root, 'autopool-spawned.json').read_text(encoding='utf-8'))[-1], 'autopool-bg')
        u = self.unit([('ov_autopool', 'due', [{'t': 100, 'why': ''}, 100 + 86399, {}, model(), {}, {}]),
                       ('ov_autopool', 'due', [{'t': 100, 'why': ''}, 100 + 86400, {}, model(), {}, {}]),
                       ('ov_autopool', 'due', [{'t': 100, 'why': 'no-vpn'}, 280, {}, model(), {}, {}]),
                       ('ov_autopool', 'due', [{'t': 100, 'why': 'net'}, 999, {}, model(), {}, {}]),
                       ('ov_autopool', 'due', [{'t': 100, 'why': 'net'}, 1000, {}, model(), {}, {}]),
                       ('ov_autopool', 'due', [{'t': 100, 'why': '', 'run': 90}, 200, {}, model(), {}, {}]),
                       ('ov_autopool', 'due', [{}, 5, {'autopool': 0}, model(), {}, {}]),
                       ('ov_autopool', 'due', [{'t': 100, 'why': '', 'n': {'wg:UA/kyiv': 3}}, 699, {}, model(), {}, {}]),
                       ('ov_autopool', 'due', [{'t': 100, 'why': '', 'n': {'wg:UA/kyiv': 3}}, 700, {}, model(), {}, {}]),
                       ('ov_autopool', 'due', [{'t': 100, 'why': '', 'n': {'wg:UA/kyiv': 0}}, 700, {}, model(), {}, {}])])
        self.assertEqual(u, [None, 'run', 'run', None, 'run', None, None, None, 'run', None], 'the copy replaced from GL = filled again')
        # the mode off: the daemon never spawns
        py3, _pm3, (_c3, _r3, root3) = self.both(model(), [{'op': 'tick', 'now': 100}], mode='off')
        self.assertEqual(py3['res'][0]['r'], False)

    def test_np6_remove_keeps_owner_and_active(self):
        m = model()
        m['openvpn'][0]['servers'].insert(0, {'id': 'h7', 'host': '1.2.3.4', 'port': 1194, 'proto': 'udp', 'x509': 'CN=ua70.nordvpn.com',
                                              'name': 'ua70.nordvpn.com', 'origin': 'autopool', 'ap': 'UA/kyiv'})
        m['openvpn'][0]['active'] = 1
        r = self.unit([('ov_autopool', 'remove', [m, ['h7', 'h1', 's1'], []])])[0]
        mm, gone = r
        self.assertEqual(gone, ['h7'], 'never an owner record')
        self.assertEqual(mm['openvpn'][0]['active'], 0, 'the entry keeps its active host')
        self.assertEqual(mm['openvpn'][0]['servers'][0]['id'], 'h1')


class Moved(Base):
    def test_np10_address_and_key_change(self):
        m = model()
        m['servers'][0]['host'] = '187.40.16.250'  # ua65 moved by NordVPN: the copy still has the old station
        m['openvpn'][0]['servers'][0]['host'] = '187.40.16.251'  # ua68 OpenVPN too
        m['openvpn'][0]['servers'].append(dict(m['openvpn'][0]['servers'][0], id='h2', port=1195))
        m['servers'][1]['pub'] = 'BE8xQud+75lswo0wOzkdhRU7WmQdXQxDGHYjMrQMmaA='  # de1550: another key in the copy than in the list
        py, pm, _d = self.both(m, [{'op': 'autopool', 'now': 100, 'egress': True, 'resp': resp()}], {'autopool_max': 1})
        said = codes_said(py['said'])
        self.assertEqual(said.count(C('OWN-SERVER-MOVED')), 3, 'ua65 WireGuard + both OpenVPN ports of ua68')
        self.assertEqual(said.count(C('OWN-SERVER-KEY-CHANGED')), 1)
        self.assertEqual(pm['servers'][0]['host'], station_of(UA_LIST, 'ua65.nordvpn.com'))
        self.assertEqual([h['host'] for h in pm['openvpn'][0]['servers'][:2]], [station_of(UA_LIST, 'ua68.nordvpn.com')] * 2)
        self.assertEqual([h['id'] for h in pm['openvpn'][0]['servers'][:2]], ['h1', 'h2'], 'the ids stay (the walk memory)')
        s2 = pm['servers'][1]
        self.assertEqual((s2['usable'], s2['code']), (False, C('OWN-SERVER-KEY-CHANGED')))
        self.assertIn('old=187.40.16.250', py['said'][said.index(C('OWN-SERVER-MOVED'))])
        # nothing moved any more: a second run says nothing about it
        conf, ram, root = _d
        py2 = run_py(conf, ram, root, [{'op': 'autopool', 'now': 100000, 'egress': True, 'resp': resp()}])
        self.assertNotIn(C('OWN-SERVER-MOVED'), codes_said(py2['said']))
        self.assertNotIn(C('OWN-SERVER-KEY-CHANGED'), codes_said(py2['said']))

    def test_np10_failed_handshake_kicks(self):
        m = model()
        st = {'t': 1000, 'why': ''}
        u = self.unit([('ov_autopool', 'due', [st, 1599, {}, m, {'warm': {'fail': {'s1': 1200}}}, {}]),
                       ('ov_autopool', 'due', [st, 1600, {}, m, {'warm': {'fail': {'s1': 1200}}}, {}]),
                       ('ov_autopool', 'due', [st, 1600, {}, m, {'warm': {'fail': {'s1': 900}}}, {}]),
                       ('ov_autopool', 'due', [st, 1600, {}, m, {'warm': {'fail': {'s1': 1200}, 'ok': {'s1': 1300}}}, {}])])
        self.assertEqual(u, [None, 'run', None, None], 'a new failure after the last run only (no refresh loop on a dead server)')


def doh_ans(ip=None, nx=False):
    return [0, json.dumps({'Status': 3} if nx else {'Status': 0, 'Answer': [{'name': 'x.', 'type': 1, 'data': ip}]})]


def gone_model():
    """model() + two owner WireGuard servers of Berlin the recorded list does not carry: de1273 (retired: NXDOMAIN) and de1999 (still
    resolving: offline / no WireGuard now)"""
    m = model()
    for sid, name, host in (('s3', 'de1273.nordvpn.com', '185.130.184.73'), ('s4', 'de1999.nordvpn.com', '185.130.184.99')):
        m['servers'].append(dict(m['servers'][1], id=sid, source='wireguard:peer_%s' % sid, name=name, host=host))
        m['tunnels'][1]['servers'].append(sid)
    return m


class Retired(Base):
    """walkfix R4 (review A R4 / B M2, owner 01.12): an owner's NordVPN server the list no longer offers - its name through the tunnel"""

    def test_r4_retired_out_of_the_walk_live_only_marked(self):
        r = dict(resp(), **{'doh:de1273.nordvpn.com': doh_ans(nx=True), 'doh:de1999.nordvpn.com': doh_ans('185.130.184.99')})
        py, pm, d = self.both(gone_model(), [{'op': 'autopool', 'now': 100, 'egress': True, 'resp': r}], {'autopool_max': 1})
        said = codes_said(py['said'])
        self.assertEqual(said.count(C('OWN-SERVER-RETIRED')), 1)
        line = py['said'][said.index(C('OWN-SERVER-RETIRED'))]
        self.assertIn('server=s3', line)
        self.assertIn('reason=nxdomain', line)
        s3, s4 = pm['servers'][2], pm['servers'][3]
        self.assertEqual((s3['usable'], s3['code']), (False, C('OWN-SERVER-RETIRED')))
        self.assertEqual((s4['usable'], s4.get('api_missing'), s4.get('code')), (True, True, None))
        doh = [c for c in py['res'][0]['calls'] if kind(c).startswith('doh:de')]
        self.assertEqual([kind(c) for c in doh], ['doh:de1273.nordvpn.com', 'doh:de1999.nordvpn.com'])
        self.assertTrue(all('--interface' in c for c in py['res'][0]['calls'] if c[0] == 'curl'), 'every request through the tunnel')
        # the next run: s3 is out (never asked, never said again); s4 asked again and still only marked
        conf, ram, root = d
        py2 = run_py(conf, ram, root, [{'op': 'autopool', 'now': 100000, 'egress': True, 'resp': r}])
        self.assertNotIn(C('OWN-SERVER-RETIRED'), codes_said(py2['said']))
        self.assertEqual([kind(c) for c in py2['res'][0]['calls'] if kind(c).startswith('doh:de')], ['doh:de1999.nordvpn.com'])

    def test_r4_no_answer_or_no_vpn_judges_nothing(self):
        py, pm, _d = self.both(gone_model(), [{'op': 'autopool', 'now': 100, 'egress': True, 'resp': resp()}], {'autopool_max': 1})
        self.assertNotIn(C('OWN-SERVER-RETIRED'), codes_said(py['said']))
        self.assertEqual([(s['usable'], s.get('api_missing')) for s in pm['servers'][2:4]], [(True, None), (True, None)])  # (then the auto ones)

    def test_r4_units(self):
        m = gone_model()
        got = {'wg:DE/berlin': [{'name': 'de1550.nordvpn.com'}], 'wg:UA/kyiv': [{'name': 'ua65.nordvpn.com'}]}
        m2 = copy.deepcopy(m)
        m2['servers'][3]['api_missing'] = True
        got2 = dict(got, **{'wg:DE/berlin': [{'name': 'de1550.nordvpn.com'}, {'name': 'de1999.nordvpn.com'}]})
        u = self.unit([('ov_autopool', 'missing', [m, got]), ('ov_autopool', 'missing', [m, {}]),
                       ('ov_autopool', 'judge_missing', [m, got, {'de1273.nordvpn.com': 'nx', 'de1999.nordvpn.com': 'live'}]),
                       ('ov_autopool', 'judge_missing', [m2, got2, {}])])
        self.assertEqual(u[0], [['s3', 'de1273.nordvpn.com'], ['s4', 'de1999.nordvpn.com']])
        self.assertEqual(norm(u[1]), {})
        self.assertEqual((u[2][1], u[2][2]), ([['s3', 'de1273.nordvpn.com']], True))
        self.assertNotIn('api_missing', u[3][0]['servers'][3])  # offered again: the mark goes
        self.assertTrue(u[3][2])


class Wiring(Base):
    def test_np9_settings_status(self):
        self.assertEqual((ov_main.SETTINGS['autopool'], ov_main.SETTINGS['autopool_max'], ov_main.SETTINGS['autopool_every']), (1, 10, 86400))
        self.assertEqual((ov_main.MIN_SETTING['autopool_max'], ov_main.MAX_SETTING['autopool_max']), (1, 50))
        for k in AP.KEYS:
            self.assertIn(k, ov_main.App.PAGE_SAVE)
            self.assertIn(k, ov_main.App.RELOAD_KEYS)
        lu = (LIBLUA / 'ov_main.lua').read_text(encoding='utf-8')
        for frag in ("local AP=require('ov_autopool')", 'AP.tick(self)', 'AP.status(self,st,model)',
                     "['autopool-bg']=function(self) return AP.run(self,true) end", "cmd=='autopool-bg'",
                     "for _,k in ipairs(AP.KEYS) do App.PAGE_SAVE", "['OWN-AUTOPOOL-CHANGED']='autopool'"):
            self.assertIn(frag, lu)
        self.assertEqual(ov_main.App.NOTICE_KINDS['OWN-AUTOPOOL-CHANGED'], 'autopool')
        ui = HERE.parents[1] / 'ui' / 'settings_table.js'
        if ui.is_file():
            t = ui.read_text(encoding='utf-8')
            for k in AP.KEYS:
                self.assertIn("{id:'%s',sec:7," % k, t)
        for k in ('OWN-AUTOPOOL-CHANGED', 'OWN-AUTOPOOL-FAIL', 'OWN-AUTOPOOL-OFF'):
            self.assertTrue(C(k).startswith('VPN-OWN-68'))
        m0 = model()
        conf, ram, root = dirs(self, m0, {'autopool_max': 3})
        run_py(conf, ram, root, [{'op': 'autopool', 'now': 100, 'egress': True, 'resp': resp()}])
        m1 = ov_exec.read_json(os.path.join(conf, 'model.json'))
        py, _pm, _d = self.both(m1, [{'op': 'status', 'now': 160}], {'autopool_max': 3})
        v = py['res'][0]['r']['autopool']
        self.assertEqual((v['on'], v['total'], v['n_by_proto_city'], v['max']), (1, 9, {'wg:UA/kyiv': 3, 'udp:UA/kyiv': 3, 'wg:DE/berlin': 3}, 3))
        self.assertEqual(py['res'][0]['r']['settings'], {'autopool': 1, 'autopool_max': 3, 'autopool_every': 86400})
        import ov_ctl
        import ov_servers
        rows = ov_servers.view(m1, {'now': 0, 'ctl': ov_ctl._st({})})
        srv = rows.get('servers')
        self.assertEqual(sorted(set(r['origin'] for r in srv)), ['autopool', 'gl'])


if __name__ == '__main__':
    unittest.main()
