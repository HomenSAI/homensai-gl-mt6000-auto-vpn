# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 mt6000fit: «Свой VPN» on the owner's real MT6000 configuration (read only 01.12.2026; masked fixture
fixtures/mt6000_20261201_masked.json - fake keys, logins, certificates; the owner's target lists replaced), both twins.
  MF-1  import of the MT6000 data: the NordVPN WireGuard server de1273 with a city POOL address (berlin.de.wg.nordhold.net) is not
        usable yet, but it now WAITS for the proof (model.wait, VPN-OWN-678) instead of being lost; the pair is the OpenVPN v1 (7 servers)
  MF-2  F1: the proof runs through the OpenVPN carrier ovo1 (the MT6000 pair is one OpenVPN - before, `prove` found no WireGuard carrier
        and never ran); every request bound to it (`if!ovo1`), the name by DoH through it; the city list (Berlin) - the server proven,
        the tunnel t1 / ovw1 made and joined to the pair as its second member (pair = OpenVPN + WireGuard; the carrier unchanged)
  MF-3  F1 + RESOLVE-RULES (coordinator 01.12 17:10): de1273 retired by NordVPN (not in the list + NXDOMAIN) -> VPN-OWN-681; the server
        the pool answers with now (its station in the city list) takes its place with its own key; no such server -> refused, out
  MF-4  never without our VPN: no live carrier = not one command (VPN-OWN-680, said once per streak by the daemon's runs)
  MF-5  the daemon: prove-bg spawned only while servers wait and when due (proof_every / 15 min after a failure / 3 min without VPN)
  MF-6  F2: Shortcut-FE with a connection manager (fast_classifier / shortcut_fe_cm) = offload (VPN-OWN-049); shortcut_fe alone = not
  MF-7  F4: a rule without `via` (the switched-off «Ютуб_через_Германию») - its client derived when GL has its interface (then a lane);
        none -> VPN-OWN-029 names via_type + client; the switched-off «Крипта и банки Укр» (with via) stays a lane (VPN-OWN-172)
  MF-8  units: judge / parse_list / parse_countries / area_of / due / api_base, the Lua twin answers alike
  MF-9..11 the Nano review of fix/a12-111-nordkeys on this code: the account of a GL group, apply_key defaults, wanted guarded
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
import ov_codes  # noqa: E402
import ov_exec  # noqa: E402
import ov_import  # noqa: E402
import ov_main  # noqa: E402
import ov_proof as P  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')
FX = json.loads((HERE / 'fixtures' / 'mt6000_20261201_masked.json').read_text(encoding='utf-8'))['texts']
API_IP = '104.17.49.74'
DE, UA, BERLIN, KYIV = 81, 225, 2181458, 8626766
K2 = 'o9zNvhP62GxnXdG3XR0znC6OVV49MgNNwWVQ4ffL6bA='  # fake keys of de1561 / de1676 (valid shape)
K3 = 'BE8xQud+75lswo0wOzkdhRU7WmQdXQxDGHYjMrQMmaA='


def norm(x):
    """the twins' JSON alike: an empty list / object = {}, a null value in an object = no key"""
    if isinstance(x, dict):
        return {k: norm(v) for k, v in x.items() if v is not None}
    if isinstance(x, list):
        return [norm(v) for v in x] if x else {}
    if isinstance(x, float) and x.is_integer():
        return int(x)
    return x


def lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_mt6000fit111.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True,
                       text=True, encoding='utf-8', timeout=120, env=dict(os.environ, OV_MAIN_LIB='1'))
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-3000:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


def imp(texts, resolved=None, nord_keys=0):
    # fix/a12-111-nordpool: the keyless() hook is wired (ov_nordkeys); these F1 tests keep the F3 setting off (nord_keys 0) so the
    # keyless Kyiv peers stay skipped as before - F3 on the same data: test_ov_nordkeys111 NK-6 and test_ov_nordpool111
    o = {'nord_keys': nord_keys}
    if resolved:
        o['resolved'] = resolved
    m, sec = ov_import.import_gl(texts, o)
    return m, sec


def doh(ip=None, nx=False):
    if nx:
        return [0, json.dumps({'Status': 3})]
    return [0, json.dumps({'Status': 0, 'Answer': [{'name': 'x.', 'type': 1, 'data': ip}]})]


COUNTRIES = json.dumps([{'id': DE, 'code': 'DE', 'name': 'Germany', 'cities': [{'id': BERLIN, 'name': 'Berlin', 'dns_name': 'berlin'}]},
                        {'id': UA, 'code': 'UA', 'name': 'Ukraine', 'cities': [{'id': KYIV, 'name': 'Kyiv', 'dns_name': 'kyiv'}]}])


def rec(host, station, pub, status='online'):
    x = {'hostname': host, 'station': station, 'technologies': [
        {'identifier': 'openvpn_udp', 'metadata': []},
        {'identifier': 'wireguard_udp', 'metadata': [{'name': 'public_key', 'value': pub}]}]}
    if status is not None:
        x['status'] = status
    return x


def kind(argv):
    if argv[0] != 'curl':
        return 'other'
    u = argv[-1]
    if 'dns.google/resolve?name=' in u:
        return 'doh:' + u.split('name=', 1)[1].split('&', 1)[0]
    if u.endswith('/countries'):
        return 'countries'
    for k, tag in (('filters[country_city_id]=', 'city:'), ('filters[country_id]=', 'country:')):
        if k in u:
            return tag + u.split(k, 1)[1].split('&', 1)[0]
    return 'curl?'


def dirs(t, model, mode='on', secrets=None):
    d = tempfile.mkdtemp()
    t.addCleanup(shutil.rmtree, d, True)
    conf, ram, root = (os.path.join(d, x) for x in ('conf', 'ram', 'root'))
    for x in (conf, ram, root):
        os.makedirs(x)
    Path(conf, 'mode.json').write_text(json.dumps({'mode': mode}), encoding='utf-8')
    if model is not None:
        Path(conf, 'model.json').write_text(json.dumps(model), encoding='utf-8')
    Path(conf, 'secrets.json').write_text(json.dumps(secrets or {}), encoding='utf-8')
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
            if st['egress'] is None:
                try:
                    os.remove(os.path.join(ram, 'egress.json'))
                except OSError:
                    pass
            else:
                ov_exec.write_json(os.path.join(ram, 'egress.json'), {'v': 1, 'up': st['egress'], 'devs': [
                    {'dev': 'ovo1', 'tunnel': 'v1', 'role': 'pair', 'ok': st['egress']}]}, sync=False)
        op = st['op']
        if op == 'prove':
            r = a.cmd_prove(st.get('bg') is True)
        elif op == 'tick':
            r = a.proof_tick()
        elif op == 'sfe':
            r = a.sfe_fact()
        res.append({'r': r, 'calls': box['calls']})
    return {'res': res, 'said': said}


def codes_said(said):
    return [ln.split(' ')[0] for ln in said]


class Base(unittest.TestCase):
    def both(self, model, steps, mode='on'):
        conf, ram, root = dirs(self, model, mode)
        py = run_py(conf, ram, root, steps)
        pm = ov_exec.read_json(os.path.join(conf, 'model.json'))
        if LUA:
            conf2, ram2, root2 = dirs(self, model, mode)
            lu = lua({'op': 'app', 'conf': conf2, 'ram': ram2, 'root': root2, 'steps': steps})
            self.assertEqual(codes_said(lu['said']), codes_said(py['said']))
            self.assertEqual([ln.split(' ', 1)[1:] for ln in lu['said']], [ln.split(' ', 1)[1:] for ln in py['said']], 'the same fields')
            for i, (x, y) in enumerate(zip(lu['res'], py['res'])):
                self.assertEqual(norm(x['calls']), norm(y['calls']), 'step %d calls' % i)
                self.assertEqual(norm(x['r']), norm(y['r']), 'step %d answer' % i)
            lm = ov_exec.read_json(os.path.join(conf2, 'model.json'))
            self.assertEqual(norm(lm), norm(pm), 'the copy written by both twins')
            self.assertEqual(os.path.exists(os.path.join(root2, 'prove-spawned.json')), os.path.exists(os.path.join(root, 'prove-spawned.json')))
        return py, pm, (conf, ram, root)


class Import(Base):
    def test_mf1_mt6000_import_waits_for_the_proof(self):
        m, sec = imp(FX)
        self.assertEqual([(s['name'], s['usable'], s['code']) for s in m['servers']], [('de1273.nordvpn.com', False, C('OWN-WG-ENDPOINT-POOL'))])
        self.assertEqual(m['servers'][0]['proposed_host'], 'de1273.nordvpn.com')
        self.assertEqual(m['tunnels'], [])
        self.assertEqual(m['wait'], [{'gl_iface': 'wgclient1', 'role': 'pair', 'tunnel': None, 'servers': ['s1'], 'keyless': []}])
        self.assertEqual([(c['role'], c['members']) for c in m['channels']], [('pair', ['v1']), ('lane', ['v1'])])
        self.assertEqual(len(m['openvpn'][0]['servers']), 7)
        notes = [(n['code'], n.get('detail')) for n in m['notes']]
        self.assertIn((C('OWN-PROOF-WAIT'), 'tunnel=- pool=1 keyless=0'), notes)
        self.assertIn((C('OWN-NO-WG-SERVER'), 'wait=proof'), notes)
        self.assertEqual(sum(1 for c, _ in notes if c == C('OWN-WG-KEY-MISSING')), 4, 'the 4 Kyiv peers without keys: named (F3 elsewhere)')
        self.assertEqual(sorted(sec), ['key:i1', 'ovpn:v1'])
        if LUA:
            lu = lua({'op': 'import', 'texts': FX})
            self.assertEqual(norm(lu['model']), norm(m))
            self.assertEqual(lu['secrets'], sorted(sec))

    def test_mf1_renumber_keeps_the_wait_entry(self):
        m, sec = imp(FX)
        prev = copy.deepcopy(m)
        prev['servers'][0]['id'] = 's7'
        m2, _ = ov_import.renumber(m, sec, prev, {})
        self.assertEqual(m2['wait'][0]['servers'], ['s7'])

    def test_mf7_rule_without_via(self):
        m, _ = imp(FX)
        notes = [(n['code'], n['source'], n.get('detail')) for n in m['notes']]
        yt = [x for x in notes if x[0] == C('OWN-RULE-UNSUPPORTED')]
        self.assertEqual(len(yt), 1)
        self.assertEqual(yt[0][2], 'via via_type=openvpn client=96690_9', 'GL has no interface for client 9: named, never guessed')
        lane = [c for c in m['channels'] if c['role'] == 'lane']
        self.assertEqual([c['targets']['set'] for c in lane], ['dst_net9676'], '«Крипта и банки Укр» (off, with via) stays a lane')
        # GL made the interface of client 96690_9 (the owner switched the rule on once, then off again): the lane is imported
        tx = dict(FX)
        tx['network'] = FX['network'] + "network.ovpnclient2=interface\nnetwork.ovpnclient2.proto='ovpnclient'\nnetwork.ovpnclient2.config='96690_9'\n"
        tx['ovpn_profiles'] = dict(FX['ovpn_profiles'])
        m2, _ = imp(tx)
        sets = sorted(c['targets']['set'] for c in m2['channels'] if c['role'] == 'lane')
        self.assertEqual(sets, ['dst_net4004', 'dst_net9676'])
        yt2 = next(c for c in m2['channels'] if c['role'] == 'lane' and c['targets']['set'] == 'dst_net4004')
        v2 = next(e for e in m2['openvpn'] if e['id'] == yt2['members'][0])
        self.assertEqual(v2['gl_iface'], 'ovpnclient2')
        self.assertTrue(v2['servers'][0]['x509'].endswith('de1463.nordvpn.com'))
        self.assertIn('anon_rule_0', ov_import.ovpn_list_paths(tx))
        # two interfaces with the same client = ambiguous: never a guess
        tx3 = dict(tx)
        tx3['network'] = tx['network'] + "network.ovpnclient3=interface\nnetwork.ovpnclient3.proto='ovpnclient'\nnetwork.ovpnclient3.config='96690_9'\n"
        m3, _ = imp(tx3)
        self.assertEqual(sorted(c['targets']['set'] for c in m3['channels'] if c['role'] == 'lane'), ['dst_net9676'])
        # a WireGuard rule without via: its peer_id names the GL interface
        tx4 = dict(FX)
        tx4['route_policy'] = FX['route_policy'].replace("route_policy.@rule[2].via='wgclient1'\n", '')
        self.assertNotEqual(tx4['route_policy'], FX['route_policy'])
        m4, _ = imp(tx4)
        self.assertEqual(norm(m4['wait']), norm(m['wait']))
        if LUA:
            for t in (tx, tx3, tx4):
                lu = lua({'op': 'import', 'texts': t})
                self.assertEqual(norm(lu['model']), norm(imp(t)[0]))


def city_list(*recs):
    return [0, json.dumps(list(recs))]


class Prove(Base):
    def setUp(self):
        m, _ = imp(FX)
        self.m = ov_import.upgrade(m)  # as the copy on flash has it (store_write: the own block, rev)
        self.m['own']['rev'] = 3
        self.pub = self.m['servers'][0]['pub']

    def resp(self, berlin):
        return {'doh:api.nordvpn.com': doh(API_IP), 'countries': [0, COUNTRIES], 'city:%d' % BERLIN: berlin}

    def test_mf2_proof_through_the_openvpn_carrier_joins_the_pair(self):
        berlin = city_list(rec('de1273.nordvpn.com', '187.13.10.99', self.pub), rec('de1561.nordvpn.com', '187.13.8.122', K2))
        py, pm, _ = self.both(self.m, [{'op': 'prove', 'now': 100, 'egress': 99, 'resp': self.resp(berlin)}])
        calls = py['res'][0]['calls']
        self.assertEqual([kind(c) for c in calls], ['doh:api.nordvpn.com', 'countries', 'city:%d' % BERLIN])
        for c in calls:
            self.assertEqual(c[c.index('--interface') + 1], 'if!ovo1', 'every request through the OpenVPN carrier')
            self.assertIn('-4', c)
        for c in calls[1:]:
            self.assertIn('api.nordvpn.com:443:' + API_IP, c, 'the name pinned to the address found through the tunnel')
            self.assertEqual(c[c.index('--proto') + 1], '=https')
        self.assertEqual(codes_said(py['said']), [C('OWN-PROOF-OK'), C('OWN-PROOF-JOINED')])
        self.assertIn('via=ovo1', py['said'][0])
        s1 = pm['servers'][0]
        self.assertEqual((s1['host'], s1['usable'], s1['proof']['old_host']), ('187.13.10.99', True, 'berlin.de.wg.nordhold.net'))
        self.assertEqual(pm['tunnels'], [{'id': 't1', 'dev': 'ovw1', 'kind': 'wg', 'gl_iface': 'wgclient1', 'identity': 'i1',
                                          'servers': ['s1'], 'active': 's1', 'countries': ['de'], 'cost': 0}])
        pair = pm['channels'][0]
        self.assertEqual((pair['members'], pair['active'], pair['primary']), (['v1', 't1'], 'v1', 'v1'), 'joined; no switch by a proof')
        self.assertNotIn('wait', pm)
        self.assertEqual(ov_import.own_rev(pm), ov_import.own_rev(self.m) + 1)
        # the first handshake judges it: none -> reverted (the tunnel stays, its server unusable again). walkfix R3: a failure during a
        # general outage is not counted; the 3rd failure outside one reverts it
        a = ov_main.App(*dirs(self, pm)[:2], out=lambda _l: None)
        a.proof_outcome('s1', False, True)
        self.assertNotIn('fails', a.model()['servers'][0]['proof'])
        a.proof_outcome('s1', False)
        a.proof_outcome('s1', False)
        self.assertEqual((a.model()['servers'][0]['usable'], a.model()['servers'][0]['proof']['fails']), (True, 2))
        a.proof_outcome('s1', False)
        s1b = a.model()['servers'][0]
        self.assertEqual((s1b['host'], s1b['usable'], s1b['code']), ('berlin.de.wg.nordhold.net', False, C('OWN-WG-ENDPOINT-POOL')))

    def test_mf3_retired_server_swapped_by_the_pool_answer(self):
        berlin = city_list(rec('de1561.nordvpn.com', '187.13.8.122', K2), rec('de1676.nordvpn.com', '187.13.7.180', K3))
        r = dict(self.resp(berlin), **{'doh:de1273.nordvpn.com': doh(nx=True), 'doh:berlin.de.wg.nordhold.net': doh('187.13.8.122')})
        py, pm, _ = self.both(self.m, [{'op': 'prove', 'now': 100, 'egress': 99, 'resp': r}])
        self.assertEqual([kind(c) for c in py['res'][0]['calls']], ['doh:api.nordvpn.com', 'countries', 'city:%d' % BERLIN,
                                                                 'doh:de1273.nordvpn.com', 'doh:berlin.de.wg.nordhold.net'])
        self.assertEqual(codes_said(py['said']), [C('OWN-SERVER-RETIRED'), C('OWN-PROOF-OK'), C('OWN-PROOF-JOINED')])
        self.assertIn('swap=de1561.nordvpn.com', py['said'][0])
        s1 = pm['servers'][0]
        self.assertEqual((s1['name'], s1['pub'], s1['host'], s1['usable']), ('de1561.nordvpn.com', K2, '187.13.8.122', True))
        self.assertEqual((s1['proof']['old_pub'], s1['proof']['old_name']), (self.pub, 'de1273.nordvpn.com'))
        self.assertEqual(pm['channels'][0]['members'], ['v1', 't1'])
        a = ov_main.App(*dirs(self, pm)[:2], out=lambda _l: None)
        for _i in range(3):  # no handshake (walkfix R3: the 3rd failed use outside an outage): the old name and key back, unusable
            a.proof_outcome('s1', False)
        s1b = a.model()['servers'][0]
        self.assertEqual((s1b['name'], s1b['pub'], s1b['usable']), ('de1273.nordvpn.com', self.pub, False))

    def test_mf3_retired_without_a_replacement_and_only_missing(self):
        berlin = city_list(rec('de1561.nordvpn.com', '187.13.8.122', K2))
        r = dict(self.resp(berlin), **{'doh:de1273.nordvpn.com': doh(nx=True), 'doh:berlin.de.wg.nordhold.net': doh('187.13.9.9')})
        py, pm, _ = self.both(self.m, [{'op': 'prove', 'now': 100, 'egress': 99, 'resp': r}])
        self.assertEqual(codes_said(py['said']), [C('OWN-SERVER-RETIRED')])
        self.assertEqual(pm['servers'][0]['proof'], {'name': 'de1273.nordvpn.com', 'refused': 'retired'})
        self.assertEqual(P.wanted(pm), [], 'never asked again')
        self.assertEqual(pm['channels'][0]['members'], ['v1'])
        # still resolving = only missing now: unsuitable, asked again later, nothing changed
        r2 = dict(self.resp(berlin), **{'doh:de1273.nordvpn.com': doh('187.13.10.99')})
        py, pm2, _ = self.both(self.m, [{'op': 'prove', 'now': 100, 'egress': 99, 'resp': r2}])
        self.assertEqual(codes_said(py['said']), [C('OWN-SERVER-UNSUITABLE')])
        self.assertIsNone(pm2['servers'][0].get('proof'))

    def test_mf3_key_mismatch_refused(self):
        berlin = city_list(rec('de1273.nordvpn.com', '187.13.10.99', K2))
        py, pm, _ = self.both(self.m, [{'op': 'prove', 'now': 100, 'egress': 99, 'resp': self.resp(berlin)}])
        self.assertEqual(codes_said(py['said']), [C('OWN-SERVER-KEY-CHANGED')])  # codes review: the provider changed the key
        self.assertEqual(pm['servers'][0]['proof']['refused'], 'key')

    def test_mf4_never_without_our_vpn(self):
        steps = [{'op': 'prove', 'now': 100, 'egress': None, 'resp': self.resp(city_list())},
                 {'op': 'prove', 'now': 200, 'egress': 10, 'resp': self.resp(city_list()), 'bg': True},
                 {'op': 'prove', 'now': 300, 'bg': True}]
        py, pm, _ = self.both(self.m, steps)
        self.assertEqual([r['calls'] for r in py['res']], [[], [], []], 'not one command, not one packet')
        self.assertEqual(codes_said(py['said']), [C('OWN-PROOF-NO-VPN')], 'the daemon runs say it once per streak')
        self.assertEqual(norm(pm), norm(self.m))
        # the API name not resolved through the tunnel: nothing else runs
        py, _, _ = self.both(self.m, [{'op': 'prove', 'now': 100, 'egress': 99, 'resp': {}}])
        self.assertEqual([kind(c) for c in py['res'][0]['calls']], ['doh:api.nordvpn.com'])
        self.assertEqual(codes_said(py['said']), [C('OWN-PROOF-UNAVAILABLE')])
        self.assertIn('reason=dns', py['said'][0])
        # mode off: only an up GL client carries (none up here: only the reads of GL)
        py, _, _ = self.both(self.m, [{'op': 'prove', 'now': 100, 'resp': {}}], mode='off')
        self.assertTrue(all(c[0] != 'curl' for c in py['res'][0]['calls']))

    def test_mf5_daemon_spawns_when_due(self):
        conf, ram, root = dirs(self, self.m)
        steps = [{'op': 'tick', 'now': 1000}, {'op': 'tick', 'now': 1030}]
        py = run_py(conf, ram, root, steps)
        self.assertEqual([r['r'] for r in py['res']], [True, False])
        argv = ov_exec.read_json(os.path.join(root, 'prove-spawned.json'))
        self.assertEqual(argv[-1], 'prove-bg')
        self.assertEqual(ov_exec.read_json(os.path.join(ram, 'proof.json'))['run'], 1000)
        if LUA:
            conf2, ram2, root2 = dirs(self, self.m)
            lu = lua({'op': 'app', 'conf': conf2, 'ram': ram2, 'root': root2, 'steps': steps})
            self.assertEqual([r['r'] for r in lu['res']], [True, False])
            self.assertEqual(ov_exec.read_json(os.path.join(root2, 'prove-spawned.json'))[-1], 'prove-bg')
        # nothing waits: never spawned
        m2 = copy.deepcopy(self.m)
        m2.pop('wait')
        m2['servers'][0]['proof'] = {'refused': 'retired'}
        conf, ram, root = dirs(self, m2)
        self.assertEqual(run_py(conf, ram, root, [{'op': 'tick', 'now': 1000}])['res'][0]['r'], False)
        self.assertFalse(os.path.exists(os.path.join(root, 'prove-spawned.json')))


class Units(Base):
    def test_mf6_sfe(self):
        m, _ = imp(FX)
        for mods, want in (((), None), (('shortcut_fe', 'shortcut_fe_ipv6'), None), (('shortcut_fe', 'fast_classifier'), '1'),
                           (('shortcut_fe_cm',), '1')):
            conf, ram, root = dirs(self, m)
            for n in mods:
                os.makedirs(os.path.join(root, 'sys', 'module', n))
                Path(root, 'sys', 'module', n, 'initstate').write_text('live\n', encoding='utf-8')
            py = run_py(conf, ram, root, [{'op': 'sfe', 'now': 1}])
            self.assertEqual(py['res'][0]['r'], want, mods)
            if LUA:
                lu = lua({'op': 'app', 'conf': conf, 'ram': ram, 'root': root, 'steps': [{'op': 'sfe', 'now': 1}]})
                self.assertEqual(norm(lu['res'][0]['r']), norm(want), mods)

    def test_mf8_units_both_twins(self):
        pub = imp(FX)[0]['servers'][0]['pub']
        recs, _ = P.parse_list(json.dumps([rec('de1273.nordvpn.com', '187.13.10.99', pub)]))
        U = [('ov_proof', 'judge', [rec('a', '187.13.10.99', pub), 'a', pub]),
             ('ov_proof', 'judge', [rec('a', '187.13.10.99', pub), 'a', None]),
             ('ov_proof', 'judge', [rec('a', '187.13.10.99', pub, status='offline'), 'a', pub]),
             ('ov_proof', 'judge', [rec('a', '187.13.10.99', pub, status=None), 'a', pub]),
             ('ov_proof', 'judge', [rec('a', 'berlin.de.wg.nordhold.net', pub), 'a', pub]),
             ('ov_proof', 'judge', [{'nil': True}, 'a', pub]),
             ('ov_proof', 'judge', [{'hostname': 'a', 'station': '187.13.10.99', 'technologies': [
                 {'identifier': 'wireguard_udp', 'pivot': {'status': 'offline'}, 'metadata': [{'name': 'public_key', 'value': pub}]}]}, 'a', pub]),
             ('ov_proof', 'judge', [{'hostname': 'a', 'station': '187.13.10.99', 'technologies': [
                 {'identifier': 'wireguard_udp', 'metadata': [{'name': 'public_key', 'value': pub}, {'name': 'public_key', 'value': K2}]}]}, 'a', None]),
             ('ov_proof', 'parse_list', ['[{"hostname":"a","station":"1.2.3.4","technologies":[]},{"hostname":"b"}]']),
             ('ov_proof', 'parse_list', ['{"x":1}']),
             ('ov_proof', 'parse_list', [json.dumps([{'hostname': 'h%d' % i, 'station': '1.2.3.4', 'technologies': []} for i in range(3001)])]),
             ('ov_proof', 'parse_countries', [COUNTRIES]),
             ('ov_proof', 'parse_countries', ['[{"id":true,"code":"DE"},{"id":5,"code":"XYZ"}]']),
             ('ov_proof', 'area_of', [{'name': 'de1273.nordvpn.com', 'host': 'berlin.de.wg.nordhold.net'}, {'DE': DE, 'DE/berlin': BERLIN}]),
             ('ov_proof', 'area_of', [{'name': 'de1273.nordvpn.com', 'host': 'paris.fr.wg.nordhold.net'}, {'DE': DE, 'DE/berlin': BERLIN}]),
             ('ov_proof', 'area_of', [{'name': 'uk1.nordvpn.com'}, {'GB': 227}]),
             ('ov_proof', 'area_of', [{'name': 'xx1.nordvpn.com'}, {'DE': DE}]),
             ('ov_proof', 'due', [{}, 100, 21600]),
             ('ov_proof', 'due', [{'t': 100, 'why': ''}, 21000, 21600]),
             ('ov_proof', 'due', [{'t': 100, 'why': ''}, 21700, 21600]),
             ('ov_proof', 'due', [{'t': 100, 'why': 'no-vpn'}, 290, 21600]),
             ('ov_proof', 'due', [{'t': 100, 'why': 'net'}, 900, 21600]),
             ('ov_proof', 'due', [{'t': 100, 'why': 'net'}, 1000, 21600]),
             ('ov_proof', 'due', [{'t': 100, 'run': 150}, 200, 21600]),
             ('ov_proof', 'due', [{'t': 100, 'run': 150}, 400, 21600]),
             ('ov_proof', 'api_base', ['https://api.nordvpn.com/v1/servers']),
             ('ov_proof', 'api_base', ['http://api.nordvpn.com/v1/servers']),
             ('ov_proof', 'api_base', ['http://198.51.100.1:8088/v1/servers']),
             ('ov_proof', 'api_base', ["https://x/'a"]),
             ('ov_proof', 'doh_nx', ['{"Status":3}']),
             ('ov_proof', 'doh_nx', ['{"Status":0}']),
             ('ov_proof', 'by_station', [recs, '187.13.10.99'])]
        py = []
        for mod, f, a in U:
            a2 = [None if isinstance(x, dict) and x == {'nil': True} else x for x in a]
            r = getattr(P, f)(*a2)
            py.append(list(r) if isinstance(r, tuple) else r)
        self.assertEqual(py[0]['ok'], True)
        self.assertEqual((py[1]['ok'], py[1]['pub']), (True, pub), 'keyless: the one key taken')
        self.assertEqual(py[2]['reason'], 'offline')
        self.assertEqual(py[3]['ok'], True, 'no status field (the fields of the list) = accepted')
        self.assertEqual(py[4]['reason'], 'station')
        self.assertEqual(py[5]['reason'], 'no-name')
        self.assertEqual(py[6]['reason'], 'no-wg')
        self.assertEqual(py[7]['reason'], 'keys', 'two keys: never a guess')
        self.assertEqual(py[8][1]['code'], C('OWN-API-BAD'))
        self.assertEqual(py[10][1]['code'], C('OWN-API-TOO-BIG'))
        self.assertEqual(py[11], {'DE': DE, 'DE/berlin': BERLIN, 'UA': UA, 'UA/kyiv': KYIV})
        self.assertEqual(py[13:17], ['DE/berlin', 'DE', 'GB', None])
        self.assertEqual(py[17:25], [True, False, True, True, False, True, False, False])
        self.assertEqual((py[25]['host'], py[25]['ip'], py[26], py[27]['ip'], py[28]), ('api.nordvpn.com', None, None, '198.51.100.1', None))
        self.assertEqual(py[29:31], [True, False])
        self.assertEqual(py[31][0], 'de1273.nordvpn.com')
        if LUA:
            lu = lua({'op': 'unit', 'steps': [{'m': m, 'f': f, 'n': len(a), 'a': a} for m, f, a in U]})['r']
            for i, (x, y) in enumerate(zip(lu, py)):
                self.assertEqual(norm(x), norm(y), (i, U[i][1]))


class NordkeysReview(unittest.TestCase):
    """Nano review of fix/a12-111-nordkeys on this code (01.12): MF-9 the account of a GL GROUP (D-hook F6), MF-10 apply_key without a
    port in the record / with the Lua twin's {} servers (D-proof F1 / F4), MF-11 wanted never indexes a record blindly (D-proof F2)."""

    def both_units(self, steps):
        py = []
        for mod, f, a in steps:
            r = getattr(ov_import if mod == 'ov_import' else P, f)(*copy.deepcopy(a))
            py.append(list(r) if isinstance(r, tuple) else r)
        if LUA:
            lu = lua({'op': 'unit', 'steps': [{'m': m, 'f': f, 'n': len(a), 'a': a} for m, f, a in steps]})['r']
            for i, (x, y) in enumerate(zip(lu, py)):
                self.assertEqual(norm(x), norm(y), (i, steps[i][1]))
        return py

    def test_mf9_group_identity(self):
        ids = [{'id': 'i1', 'source': 'wireguard:peer_1', 'provider': 'wg'}, {'id': 'i2', 'source': 'wireguard:peer_2', 'provider': 'nordvpn'},
               {'id': 'i3', 'source': 'wireguard:peer_3', 'provider': 'nordvpn'}]
        groups = {'peer_1': '5696', 'peer_2': '7000', 'peer_3': '5696'}
        r = self.both_units([('ov_import', 'group_identity', [ids, groups, '5696']), ('ov_import', 'group_identity', [ids, groups, '7000']),
                             ('ov_import', 'group_identity', [ids, groups, '1']), ('ov_import', 'group_identity', [ids, groups, None]),
                             ('ov_import', 'group_identity', [[{'source': 'wireguard:peer_3', 'provider': 'nordvpn'}], groups, '5696'])])
        self.assertEqual(r, ['i3', 'i2', None, None, None])
        # the import still finds the account of the pool peer (its own tunnel) on the MT6000 data
        m, _ = imp(FX)
        self.assertEqual(m['identities'][0]['id'], 'i1')

    def test_mf10_apply_key_port_and_lua_lists(self):
        m = ov_import.upgrade(imp(FX)[0])
        m['wait'][0]['keyless'] = [{'name': 'ua66.nordvpn.com', 'source': 'wireguard:peer_2009', 'identity': 'i1', 'country': 'ua',
                                    'group': '5696', 'provider': 'nordvpn'}]  # no port, no keepalive (a hook may give less)
        m2 = copy.deepcopy(m)
        m2['servers'] = {}  # the Lua twin's empty list
        r = self.both_units([('ov_proof', 'apply_key', [m, 'wgclient1', 'ua66.nordvpn.com', '187.40.16.19', K2]),
                             ('ov_proof', 'apply_key', [m2, 'wgclient1', 'ua66.nordvpn.com', '187.40.16.19', K2])])
        for mm, sid in r:
            s = next(x for x in mm['servers'] if x['id'] == sid)
            self.assertEqual((s['port'], s['host'], s['pub'], s['usable']), (51820, '187.40.16.19', K2, True))
            self.assertEqual(mm['wait'][0]['proven'], [sid])
        # the same server again (port 51820 from the default): a duplicate, nothing added
        m3 = copy.deepcopy(r[0][0])
        m3['wait'][0]['keyless'] = [{'name': 'ua66.nordvpn.com', 'identity': 'i1', 'country': 'ua'}]
        r2 = self.both_units([('ov_proof', 'apply_key', [m3, 'wgclient1', 'ua66.nordvpn.com', '187.40.16.19', K2])])
        self.assertIsNone(r2[0][1])
        self.assertEqual(r2[0][0]['wait'][0]['keyless'][0]['refused'], 'duplicate')

    def test_mf11_wanted_is_guarded(self):
        m = imp(FX)[0]
        m2 = copy.deepcopy(m)
        m2['servers'][0]['proposed_host'] = None  # not a candidate at all
        r = self.both_units([('ov_proof', 'wanted', [m]), ('ov_proof', 'wanted', [m2])])
        self.assertEqual([x['name'] for x in r[0]], ['de1273.nordvpn.com'])
        self.assertEqual(r[1], [])


class Codes(unittest.TestCase):
    def test_codes(self):
        for k, n in (('OWN-PROOF-WAIT', 678), ('OWN-PROOF-JOINED', 679), ('OWN-PROOF-NO-VPN', 680), ('OWN-SERVER-RETIRED', 681)):
            self.assertEqual(C(k), 'VPN-OWN-%03d' % n)
            row = ov_codes.CODES[C(k)]
            self.assertTrue(row['ru'] and row['en'])


if __name__ == '__main__':
    unittest.main()
