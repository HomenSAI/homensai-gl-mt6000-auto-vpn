# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-72e Ф6: OpenVPN on the REAL GL 4.11 data and the owner's scenario (б) «переходы между каналами» WG <-> OpenVPN
(private/ownvpn/F6-OVPN-72E.ru.md).
- the import reads what GL keeps on the router: the tunnel's server list (/etc/vpn_profiles.d/profile<tunnel_id>), the profile of every
  listed ovpnclient section (/etc/openvpn/profiles/<group>/<host>.udp.ovpn: one host, ports 1231-1234, verify-x509-name), the login of
  the GL auth file (auth-user-pass /etc/openvpn/...) or of uci (client / group); the -72d stand had VPN-OWN-009 for every OpenVPN
  client (no profile was read at all);
- one OpenVPN tunnel walks every server of its GL list (merge; a profile with other keys is skipped: VPN-OWN-160);
- two lane rules with the same target list (WG 676 + OpenVPN 9231) are one lane with two protocols (VPN-OWN-161);
- the process pins the certificate name of the chosen server (--verify-x509-name);
- the module DNS asks through the LIVE OpenVPN pair device too (a pair carried by OpenVPN keeps DNS);
- the GOLDEN RULE (owner, ~25 times): the first walk through the failed carrier's channel tries every server once and is never held by
  the account check or the storm guard (-72d: 3 silent servers -> VPN-OWN-095 pause with the LAN dead); only then the other protocol;
  the reverse (the OpenVPN executor has no host left -> WG); the return per the user setting; a later round of a walk where nothing
  answers is paced by the guards (VPN-OWN-159 marks the end of a walk).
Explicit expectations (they FAIL on the -72e code before Ф6); the Lua twin answers like Python (ov_driver_f6.lua: functions,
ov_driver_w.lua: controller sequences, ov_driver_f6b.lua: the App import)."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PKG = ROOT.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import gen_ov_cases_f6 as G  # noqa: E402
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_import  # noqa: E402
import ov_main  # noqa: E402
import test_ov_core as core  # noqa: E402

CASES = json.loads((HERE / 'ov_cases_f6.json').read_text(encoding='utf-8'))
LUA = shutil.which('lua5.1')
C = ov_codes.code
norm = core.norm


def fake_run(args, *a, **k):
    """GL's uci of the fixture; a12-73: the openvpn caps probes answer like a management build (openvpn 2.5.1 of the lab)."""
    if args[0] == 'openvpn':
        return 0, 'OpenVPN 2.5.1 x86_64-pc-linux-gnu [SSL (OpenSSL)]', ''
    if args[:3] == ['uci', '-q', 'show'] and args[3] in G.UCI:
        return 0, G.UCI[args[3]], ''
    return 1, '', ''


def outs(fn):
    return [c['out'] for c in CASES['fns'] if c['fn'] == fn]


def seq(name):
    return next(s for s in CASES['ctl'] if s['name'] == name)


def steps(name):
    """[(now, do, channel, tunnel, server, code)] - the pair's answer, or the lanes' when the pair stays quiet."""
    s = seq(name)
    out = []
    for t, o in zip(s['ticks'], s['out']):
        a = o['lane'] if o['act']['do'] == 'none' and o['lane'] else o['act']
        out.append((t['now'], a['do'], a.get('channel'), a.get('tunnel'), a.get('server'), a['code']))
    return out


def lua_run(driver, *args):
    r = subprocess.run([LUA, str(HERE / driver)] + [str(a) for a in args], capture_output=True, text=True, encoding='utf-8')
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver %s: rc=%d %s' % (driver, r.returncode, r.stderr[-800:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


class SharedCasesCurrent(unittest.TestCase):
    def test_cases_file_is_what_the_reference_produces(self):
        self.assertEqual(norm(json.loads(json.dumps(G.build()))), norm(CASES),
                         'ov_cases_f6.json is stale: run python router/ownvpn/tests/gen_ov_cases_f6.py and review the diff')

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin_functions(self):
        got = lua_run('ov_driver_f6.lua', ROOT, HERE / 'ov_cases_f6.json')
        self.assertEqual(len(got), len(CASES['fns']))
        for i, (g, c) in enumerate(zip(got, CASES['fns'])):
            with self.subTest('%d %s' % (i, c['fn'])):
                self.assertEqual(g['fn'], c['fn'])
                self.assertEqual(norm(g['out']), norm(c['out']))

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin_controller(self):
        got = lua_run('ov_driver_w.lua', ROOT, HERE / 'ov_cases_f6.json')
        self.assertEqual(len(got), len(CASES['ctl']))
        for g, s in zip(got, CASES['ctl']):
            with self.subTest(s['name']):
                self.assertEqual(norm(g), norm(s['out']))


class GlProfiles(unittest.TestCase):
    def test_the_gl_nordvpn_profile_is_accepted(self):
        prof, blobs, bad = outs('prof.parse')[0]
        self.assertIsNone(bad)
        self.assertEqual([s['port'] for s in prof['servers']], [1231, 1232, 1233, 1234])  # one host, four ports
        self.assertEqual({s['x509'] for s in prof['servers']}, {'CN=de1063.nordvpn.com'})
        self.assertEqual(prof['auth_file'], G.AUTH)
        self.assertNotIn('auth', blobs)  # the login is not in the profile: the import reads the GL file

    def test_only_gls_own_store_is_read_as_a_password_file(self):
        self.assertEqual([o[2]['reason'] for o in outs('prof.parse')[2:4]], ['auth_file', 'auth_file'])

    def test_certificate_names(self):
        # Nano p2 X1: a printable name is ONE argv item (never a shell word): `;` is harmless; an unknown type is refused
        self.assertEqual(outs('prof.parse')[4][0]['servers'][0]['x509'], 'CN=x;reboot')
        self.assertEqual(outs('prof.parse')[5][2]['reason'], 'x509')
        self.assertEqual(outs('prof.parse')[1][0]['servers'][0]['x509_type'], 'name-prefix')

    def test_a_quoted_certificate_subject(self):
        # Nano p2 X1: the narrow alphabet refused valid profiles; a quoted subject with spaces is one argv item now
        p = outs('prof.parse')
        self.assertEqual(p[7][0]['servers'][0]['x509'], 'CN=Example Inc,O=Org')
        self.assertEqual(p[7][0]['servers'][0]['x509_type'], 'subject')
        self.assertEqual(p[8][0]['servers'][0]['x509'], 'C=DE, CN=de1063.nordvpn.com')
        self.assertEqual([x[2]['reason'] for x in p[9:14]], ['x509'] * 5)  # quote, backslash, leading -, unclosed, 2 types
        a = outs('ovpn.argv')[0][0]
        self.assertEqual(a[a.index('--verify-x509-name') + 1:a.index('--verify-x509-name') + 3], ['CN=Example Inc,O=Org', 'subject'])

    def test_inline_login_block(self):
        prof, blobs, bad = outs('prof.parse')[6]
        self.assertIsNone(bad)
        self.assertEqual(blobs['auth'], 'example-user\nfake-pass-word\n')

    def test_merge(self):
        two, mixed, one_bad, none, unread, big = outs('prof.merge')
        self.assertEqual(len(two[0]['servers']), 8)
        self.assertEqual(mixed[2], [['OWN-OVPN-PROFILE-MIXED', 'b', 'differs']])
        self.assertEqual(len(mixed[0]['servers']), 4)
        self.assertEqual(one_bad[2][0][:2], ['OWN-OVPN-PROFILE-BAD', 'a'])
        self.assertEqual(one_bad[0]['servers'][0]['host'], '203.0.113.43')  # the first that parses is the base
        self.assertEqual(none[:2], [None, None])
        self.assertEqual(unread[2], [['OWN-OVPN-PROFILE-BAD', 'a', 'unread']])
        self.assertEqual(len(big[0]['servers']), 64)

    def test_login_text(self):
        self.assertEqual(outs('prof.login_text'), [['example-user', 'fake-pass-word'], ['u', 'p'], [None, None], [None, None],
                                                   ['u', 'p'], [None, None], [None, None]])

    def test_the_process_pins_the_certificate_name(self):
        a = outs('ovpn.argv')[1][0]
        self.assertEqual(a[a.index('--verify-x509-name') + 1], 'CN=de1063.nordvpn.com')
        b = outs('ovpn.argv')[2][0]
        self.assertEqual(b[b.index('--verify-x509-name') + 2], 'name')
        self.assertEqual([o[1]['reason'] for o in outs('ovpn.argv')[3:5]], ['x509', 'x509'])


class StandImport(unittest.TestCase):
    def setUp(self):
        self.model, self.secrets = outs('import.gl')[0]

    def test_the_files_to_read(self):
        self.assertEqual(outs('import.list_paths')[0], {'anon_rule_1': '/etc/vpn_profiles.d/profile9231',
                                                        'anon_rule_2': '/etc/vpn_profiles.d/profile8065',
                                                        'anon_rule_4': '/etc/vpn_profiles.d/profile4192'})
        self.assertEqual(len(outs('import.profile_paths')[0]), 9)  # every section of the three lists
        self.assertEqual(sorted(outs('import.profile_paths')[1]), ['40354_2035', '40354_2053', '40354_2063'])  # no list read
        self.assertEqual(outs('import.auth_paths')[0], [G.AUTH])
        self.assertEqual(outs('import.list_secs')[0], ['40354_2063', '40354_2043'])

    def test_every_openvpn_client_is_a_tunnel_now(self):
        ov = {e['id']: e for e in self.model['openvpn']}
        self.assertEqual(sorted(ov), ['v1', 'v2', 'v3'])
        self.assertTrue(all(e['kind'] == 'ovpn' for e in ov.values()))
        self.assertEqual(len(ov['v3']['servers']), 12)  # 2063, 2043, 2061 x 4 ports (2065 other key, 2058 unread)
        self.assertEqual(ov['v3']['servers'][0], {'host': '203.0.113.63', 'port': 1231, 'proto': 'udp',
                                                  'x509': 'CN=de1063.nordvpn.com'})  # the current GL client first
        codes = [(n['code'], n['source']) for n in self.model['notes']]
        self.assertIn((C('OWN-OVPN-PROFILE-MIXED'), 'ovpnclient:40354_2065'), codes)
        self.assertNotIn(C('OWN-OVPN-DEFERRED'), [n['code'] for n in self.model['notes']])

    def test_the_channels_of_the_stand(self):
        ch = {c['id']: (c['role'], c['members'], c['active']) for c in self.model['channels']}
        self.assertEqual(ch['c1'], ('pair', ['t2', 'v3'], 't2'))   # 5841 WG + 4192 OpenVPN
        self.assertEqual(ch['c2'], ('lane', ['t1', 'v1'], 't1'))   # 676 WG + 9231 OpenVPN: one lane, two protocols
        self.assertEqual(ch['c3'], ('lane', ['v2'], 'v2'))         # 8065 OpenVPN only
        self.assertIn(C('OWN-LANE-MERGED'), [n['code'] for n in self.model['notes']])

    def test_the_login_never_enters_the_model(self):
        self.assertEqual(self.secrets['ovpn:v3']['user'], 'example-user')
        text = json.dumps(self.model)
        self.assertNotIn('fake-pass-word', text)
        self.assertNotIn('example-user', text)
        self.assertNotIn('BEGIN CERTIFICATE', text)

    def test_the_login_sources(self):
        uci = outs('import.gl')[1]
        grp = outs('import.gl')[2]
        self.assertTrue(all(e['code'] == C('OWN-OVPN-DEFERRED') and e['reason'] == 'credentials' for e in uci[0]['openvpn']))
        self.assertEqual(grp[1]['ovpn:v3']['user'], 'example-group')

    def test_without_the_lists(self):
        unmerged, nolist, nothing = outs('import.gl')[3:6]
        self.assertEqual([c['members'] for c in unmerged[0]['channels'] if c['role'] == 'lane'], [['t1'], ['v1'], ['v2']])
        self.assertEqual(len(next(e for e in nolist[0]['openvpn'] if e['id'] == 'v3')['servers']), 4)
        self.assertTrue(all(e['code'] == C('OWN-OVPN-DEFERRED') for e in nothing[0]['openvpn']))  # as before Ф6

    def test_the_last_check_before_a_read(self):
        self.assertEqual(outs('import.read_ok'), [True, False, True, False, False, True, False, False, False])

    def test_dns_through_the_live_openvpn_pair_device(self):
        a, b, c = outs('dns.servers_text')
        self.assertIn('@ovo3', a)
        self.assertNotIn('@ovo1', a)  # a lane member never carries the module DNS (C-2)
        self.assertIn('@ovo53', b)    # the make-before-break twin: another name -> a new servers-file -> SIGHUP
        self.assertNotIn('@ovo', c)


class GoldenRuleScenarioB(unittest.TestCase):
    def test_every_wg_server_first_then_openvpn(self):
        st = steps('b-all-wg-dead-walk-then-ovpn')
        tried = [x[4] for x in st if x[1] == 'server']
        self.assertEqual(sorted(tried), ['s3', 's4', 's5', 's6', 's7'])     # all five other WG servers of 5841, once each
        self.assertEqual(st[6][1:4], ('switch', 'c1', 'v3'))                 # only then OpenVPN
        out = seq('b-all-wg-dead-walk-then-ovpn')['out']
        evs = [e['code'] for e in out[6]['st']['ev']]
        self.assertIn(C('OWN-ACCOUNT-SUSPECT'), evs)                         # the account check opened (as at -72d) ...
        self.assertIn(C('OWN-WALK-DONE'), evs)                               # ... and still the walk went to its end
        self.assertTrue(all(x[5] != C('OWN-ACCOUNT-SUSPECT') for x in st))   # never a pause of the walk

    def test_wg_back_return_per_setting(self):
        st = steps('b-all-wg-dead-walk-then-ovpn')
        self.assertEqual(st[9][1:4], ('switch', 'c1', 't2'))                  # healthy_primary: back after 120 s healthy
        self.assertEqual(st[9][5], C('OWN-RETURN-PRIMARY'))
        self.assertEqual([x[1] for x in st[7:9]], ['none', 'none'])          # not before
        hold = steps('b-hold-reserve-no-return')
        self.assertEqual(hold[-1][1], 'none')                                # hold_reserve: stays on OpenVPN

    def test_storm_guard_never_holds_the_first_walk(self):
        st = steps('b-storm-guard-never-holds-the-walk')
        self.assertEqual([x[1] for x in st[1:]], ['server'] * 4)              # 4 attempts in 4 s with attempts_per_min 2

    def test_nothing_answers_the_next_round_is_paced(self):
        st = steps('b-everything-dead-new-round')
        self.assertEqual([x[1] for x in st[1:6]], ['server'] * 5)            # the first walk: every server
        acts = [o['act'] for o in seq('b-everything-dead-new-round')['out']]
        # a later round waits (no storm). a12-72e merge: the check opened only after the LAST server (50 s), its first pause
        # (30 s) ends at 80 s - the next round then takes the longest failed server first (never before the pause ends)
        # a12-88: the check is about the WireGuard account - the OpenVPN member v3 (no executor facts here: a restart) is never held by
        # its pause and its failure never grows it
        self.assertEqual((acts[6]['do'], acts[6]['tunnel']), ('restart', 'v3'))
        self.assertEqual(acts[7]['code'], C('OWN-ACCOUNT-SUSPECT'))
        sts = [o['st'] for o in seq('b-everything-dead-new-round')['out']]
        self.assertEqual((sts[6]['check']['n'], sts[6]['check']['next']), (sts[5]['check']['n'], sts[5]['check']['next']))
        self.assertEqual((acts[8]['do'], acts[8]['server']), ('server', 's3'))
        self.assertGreaterEqual(125, acts[7]['retry_at'])
        self.assertTrue(all(a['do'] != 'gl-restore' for a in acts))         # the kill switch holds, never GL

    def test_reverse_openvpn_walks_its_hosts_then_wg(self):
        st = steps('b-ovpn-dead-walk-then-wg')
        self.assertEqual([x[1] for x in st[1:4]], ['server'] * 3)            # the executor's next hosts (ovpn_next True)
        self.assertEqual(st[4][1:4], ('switch', 'c1', 't2'))                 # no host left -> WG

    def test_lane_two_protocols(self):
        st = steps('lane-two-protocols-walk-then-ovpn')
        self.assertEqual([x[4] for x in st if x[1] == 'server'], ['s8', 's9'])  # the lane's own WG servers first
        self.assertEqual(st[-1][1:4], ('switch', 'c2', 'v1'))                 # then the OpenVPN member of the lane

    def test_openvpn_only_lane_never_touches_the_pair(self):
        st = steps('lane-ovpn-only-down')
        self.assertTrue(all(x[2] in (None, 'c3') for x in st))


class AppImport(unittest.TestCase):
    """cmd_import on a fake GL root: the files are read only from GL's store, the login goes only to secrets.json."""

    def root(self, d):
        conf, ram, root = (os.path.join(d, x) for x in ('c', 'r', 'root'))
        os.makedirs(conf)
        os.makedirs(ram)
        files = {'/etc/vpn_profiles.d/profile%s' % k: v for k, v in
                 (('4192', G.LISTS['anon_rule_4']), ('9231', G.LISTS['anon_rule_1']), ('8065', G.LISTS['anon_rule_2']))}
        for sec, host, _ip in G.ALL_OV:
            if sec in G.PROFILES:
                files[G.PATH % host] = G.PROFILES[sec]
        files[G.AUTH] = G.AUTH_TEXT
        files.update(G.LANE_LISTS)
        files['/etc/shadow'] = 'root:secret\n'
        for p, t in files.items():
            os.makedirs(os.path.dirname(root + p), exist_ok=True)
            with open(root + p, 'w', encoding='utf-8', newline='\n') as f:
                f.write(t)
        return conf, ram, root

    def result(self, conf):
        with open(os.path.join(conf, 'model.json'), encoding='utf-8') as f:
            model = json.load(f)
        with open(os.path.join(conf, 'secrets.json'), encoding='utf-8') as f:
            secrets = json.load(f)
        return model, secrets

    def lua_case(self, case):
        r = subprocess.run([LUA, str(HERE / 'ov_driver_f6b.lua'), str(LIBLUA)], capture_output=True, text=True, encoding='utf-8',
                           input=json.dumps(case), env=dict(os.environ, OV_MAIN_LIB='1'), timeout=60)
        if r.returncode != 0:
            raise AssertionError(r.stderr[-1500:])
        return json.loads(r.stdout)

    def py_import(self, conf, ram, root):
        lines = []
        app = ov_main.App(conf, ram, out=lines.append)
        app.root = root
        app.ctx.run = fake_run
        return app.cmd_import(), lines

    def test_an_invalid_utf8_profile_is_not_read_by_either_twin(self):
        # Nano p3 D2: the Lua read must refuse what Python's decode refuses (the profile is «unread», the tunnel keeps the rest)
        got = []
        for twin in ('py', 'lua'):
            if twin == 'lua' and not LUA:
                continue
            with tempfile.TemporaryDirectory() as d:
                conf, ram, root = self.root(d)
                with open(root + G.PATH % 'de1061.nordvpn.com', 'wb') as f:
                    f.write(b'client\n\xff\xfe broken\n')
                if twin == 'py':
                    self.py_import(conf, ram, root)
                else:
                    self.lua_case({'conf': conf, 'ram': ram, 'root': root, 'uci': G.UCI})
                model, _secrets = self.result(conf)
                model = json.loads(json.dumps(model).replace(conf, '<conf>'))  # -73 indep: the lane list copies live under <conf>
                model.pop('store', None)
            v3 = next(e for e in model['openvpn'] if e['id'] == 'v3')
            self.assertEqual(len(v3['servers']), 8)
            self.assertIn({'code': C('OWN-OVPN-PROFILE-BAD'), 'source': 'ovpnclient:40354_2061', 'detail': 'unread'}, model['notes'])
            got.append(norm(model))
        if len(got) == 2:
            self.assertEqual(got[0], got[1])

    def test_dns_devices_of_the_openvpn_members(self):
        class T:
            def __init__(self, dev):
                self.dev = dev
        # a12-82: App() creates its RAM dir; an absolute /nonexistent-r needs root (the CI runs as an unprivileged user)
        ram = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, ram, True)
        app = ov_main.App('/nonexistent-c', ram, out=lambda l: None)
        app._ov = {'v3': T('ovo53'), 'v1': T(None), 'v2': T('ovo2'), 'v4': T('ovo4')}
        app._ov['v4'].gone = True  # a13-157: its process ended - no device to ask through
        app._ov['v2'].dead_at = 5.0  # silent, still there: kept
        self.assertEqual(app.ovpn_dns_devs(), {'v2': 'ovo2', 'v3': 'ovo53'})  # a holder of a device, not only a passing check
        if LUA:
            got = self.lua_case({'op': 'dnsdevs', 'conf': '/nonexistent-c', 'ram': ram, 'root': '', 'uci': {}})
            self.assertEqual(got['devs'], {'v2': 'ovo2', 'v3': 'ovo53'})
            self.assertEqual(got['key'], 'v2=ovo2,v3=ovo53')

    def check(self, model, secrets, said, conf=None):
        want_model, want_secrets = outs('import.gl')[0]
        # -73 indep: model.json is the module's OWN copy - the lane lists point at their copies under <conf>/lists (GL's path kept as
        # gl_list), plus the record of the copy (store); everything else is what import_gl gave
        want_model = json.loads(json.dumps(want_model))
        lists = ov_import.own_lists(want_model, G.LANE_LISTS, conf) if conf else {}
        if conf:  # -81: cmd_import binds every lane to its GL rule
            ov_import.lane_ids(want_model, G.UCI['route_policy'])
        self.assertTrue(lists)
        for path, text in lists.items():
            with open(path, encoding='utf-8') as f:
                self.assertEqual(f.read(), text)
        self.assertEqual((model.pop('store', {}) or {}).get('how'), 'import')
        want_model = ov_import.upgrade(want_model)  # a12-81: the stored copy has the own block (revision) and the stable OpenVPN host ids
        want_model['own']['rev'] = 1
        self.assertEqual(norm(model), norm(want_model))
        self.assertEqual(norm(secrets), norm(want_secrets))
        self.assertFalse(any('fake-pass-word' in l or 'example-user' in l for l in said))

    def test_python(self):
        with tempfile.TemporaryDirectory() as d:
            conf, ram, root = self.root(d)
            lines = []
            app = ov_main.App(conf, ram, out=lines.append)
            app.root = root
            app.ctx.run = fake_run
            code = app.cmd_import()
            self.assertEqual(code, C('OWN-PLAN-READY'))
            self.check(*self.result(conf), lines, conf=conf)

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        with tempfile.TemporaryDirectory() as d:
            conf, ram, root = self.root(d)
            r = subprocess.run([LUA, str(HERE / 'ov_driver_f6b.lua'), str(LIBLUA)], capture_output=True, text=True, encoding='utf-8',
                               input=json.dumps({'conf': conf, 'ram': ram, 'root': root, 'uci': G.UCI}),
                               env=dict(os.environ, OV_MAIN_LIB='1'), timeout=60)
            if r.returncode != 0:
                raise AssertionError(r.stderr[-1500:])
            got = json.loads(r.stdout)
            self.assertEqual(got['code'], C('OWN-PLAN-READY'))
            self.check(*self.result(conf), got['said'], conf=conf)


class Codes(unittest.TestCase):
    def test_new_codes_after_158(self):
        self.assertEqual([C(k) for k in ('OWN-WALK-DONE', 'OWN-OVPN-PROFILE-MIXED', 'OWN-LANE-MERGED')],
                         ['VPN-OWN-159', 'VPN-OWN-160', 'VPN-OWN-161'])
        self.assertEqual(ov_codes.CODES['VPN-OWN-159']['number'], '005-015-159')

    def test_the_gate_never_holds_the_first_walk(self):
        s = ov_ctl._st({'check': {'servers': ['s2'], 'tunnel': 't1', 'tried': True, 'suspect': True, 'next': 999, 'n': 1, 't': 1},
                        'att': [1, 2, 3, 4, 5, 6]})
        cfg = ov_ctl._cfg({})
        a = {'do': 'server', 'tunnel': 't1', 'server': 's3'}
        self.assertEqual(ov_ctl.gate(s, a, 10, cfg, {}, True), (a, None))
        self.assertEqual(ov_ctl.gate(s, a, 10, cfg, {}, False)[1]['code'], C('OWN-ACCOUNT-SUSPECT'))
        # a12-73 (owner 24.11 15:00, ov_stops): an UNTRIED server of a dead lane / of the walk is held by NO guard - the storm guard of a
        # lane and the session budget too (the override is logged VPN-OWN-165 with the rule); a failed one again is paced as before
        self.assertEqual(ov_ctl.gate(s, a, 10, cfg, {}, 'lane'), (a, None))
        self.assertEqual(ov_ctl.gate(s, a, 10, cfg, {'sessions': 8}, True), (a, None))
        s['check'] = None
        held = ov_ctl.gate(s, a, 10, cfg, {'sessions': 8}, False)[1]
        self.assertEqual((held['code'], held['rule']), (C('OWN-ATTEMPT-STORM'), 'storm'))
        s['att'] = []
        held = ov_ctl.gate(s, a, 10, cfg, {'sessions': 8}, False)[1]
        self.assertEqual((held['code'], held['rule']), (C('OWN-SESSION-BUDGET'), 'session_budget'))
        self.assertEqual([e['rule'] for e in s['ev']], ['account_pause', 'storm'] * 3 + ['session_budget'])
        self.assertEqual({e['code'] for e in s['ev']}, {C('OWN-STOP-OVERRIDE')})


if __name__ == '__main__':
    unittest.main()
