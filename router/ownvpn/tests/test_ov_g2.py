# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, stage G part 2 (phase F6): the OpenVPN model + profile import + server order + routes + MBB plan.

- ov_cases_g2.json is exactly what the Python reference produces now (gen_ov_cases_g2.build());
- a Nord-like profile becomes servers + options; its `up` / `script-security 2` never reach the argv; a name remote is
  skipped (А3), a key/ca in a file, a client certificate, compress, tap, BF-CBC, an auth file -> VPN-OWN-123;
- the GL import hook: profile + login -> kind 'ovpn' entry (VPN-OWN-122) with the secrets apart (never in the model);
  without a profile the stage-1 record VPN-OWN-009 stays, a bad profile / no login is named (VPN-OWN-123);
- order: other hosts (same port+protocol first) -> other ports of the host -> the other protocol (R18);
- pick: paused hosts are skipped (an old exclusion is forgiven, lesson 11), an account/storm refusal stops the search (VPN-OWN-126);
- routes replace the device route and keep the blackhole (kill switch); the probe table makes `ping -I ovoN` work;
- the MBB plan: start + wait + probe BEFORE the route moves, the old process stops only after; on_fail stops the new one;
- the Lua twin answers every shared case like Python (ov_driver_g2.lua; skipped without lua5.1 + cjson)."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / '../files/usr/lib/homensai-ov/py'))
sys.path.insert(0, str(HERE))
import gen_ov_cases_g2 as G  # noqa: E402
import ov_codes  # noqa: E402

CASES_PATH = HERE / 'ov_cases_g2.json'
CASES = json.loads(CASES_PATH.read_text(encoding='utf-8'))
LUA = shutil.which('lua5.1')
norm = __import__('test_ov_core').norm
C = ov_codes.code


def roundtrip(v):
    return json.loads(json.dumps(v))


def prof(name):
    return next(p for p in CASES['profiles'] if p['name'] == name)['out']


def named(key, name):
    return next(x for x in CASES[key] if x['name'] == name)['out']


class SharedCasesCurrent(unittest.TestCase):
    def test_cases_file_is_what_the_reference_produces(self):
        self.assertEqual(norm(roundtrip(G.build())), norm(CASES),
                         'ov_cases_g2.json is stale: run python router/ownvpn/tests/gen_ov_cases_g2.py')


class Profile(unittest.TestCase):
    def test_nord_profile(self):
        p, blobs, bad = prof('nord-udp')
        self.assertIsNone(bad)
        # a12-72e Ф6: the profile's verify-x509-name pins the certificate name of its server (argv --verify-x509-name)
        self.assertEqual(p['servers'], [{'host': '203.0.113.10', 'port': 1194, 'proto': 'udp', 'x509': 'CN=de1.example'}])
        self.assertEqual((p['cipher'], p['auth'], p['comp_lzo'], p['tls'], p['key_direction'], p['mtu']),
                         ('AES-256-CBC', 'SHA512', 'no', 'auth', 1, 1500))
        self.assertIn('BEGIN CERTIFICATE', blobs['ca'])
        self.assertEqual(prof('nord-crlf'), prof('nord-udp'))

    def test_foreign_scripts_never_reach_argv(self):
        a = CASES['argv_of_spec'][0]
        self.assertIsNone(CASES['argv_of_spec'][1])
        self.assertNotIn('/etc/evil.sh', a)
        self.assertEqual(a[a.index('--script-security') + 1], '1')
        self.assertNotIn('--up', a)

    def test_multi_remote_order_and_names(self):
        p = prof('multi-remote')[0]
        self.assertEqual(p['names'], 1)
        self.assertEqual([(s['host'], s['port'], s['proto']) for s in p['servers']],
                         [('203.0.113.10', 1194, 'udp'), ('203.0.113.11', 443, 'tcp'), ('203.0.113.12', 1195, 'udp')])

    def test_refusals(self):
        want = {'only-names': 'remote', 'ca-file': 'key_file', 'no-ca': 'ca', 'client-cert': 'client_cert',
                'compress': 'compress', 'tap': 'tap', 'bf-cipher': 'cipher', 'auth-file': 'auth_file',
                'no-auth-user-pass': 'no_auth', 'remote-bad-port': 'remote', 'unclosed-block': 'block',
                'tls-both': 'tls_both', 'bad-key-body': 'tls_key', 'mtu-low': 'mtu', 'empty': 'text',
                'not-text': 'text', 'too-big': 'text'}
        for name, reason in want.items():
            self.assertEqual(prof(name)[2], {'code': C('OWN-OVPN-PROFILE-BAD'), 'reason': reason}, name)
            self.assertIsNone(prof(name)[0], name)


class Import(unittest.TestCase):
    def test_imported_entry_and_secrets_apart(self):
        model, secrets = named('imports', 'gl-ovpn-imported')
        e = model['openvpn'][0]
        self.assertEqual((e['kind'], e['dev'], e['code'], e['secrets']), ('ovpn', 'ovo1', C('OWN-OVPN-IMPORTED'),
                                                                           'ovpn:v1'))
        self.assertEqual(list(secrets), ['ovpn:v1'])
        text = json.dumps(model)
        for v in secrets['ovpn:v1'].values():
            if v:
                self.assertNotIn(v.strip(), text)

    def test_deferred_and_refused(self):
        self.assertEqual(named('imports', 'gl-ovpn-no-profile')[0]['openvpn'][0]['code'], C('OWN-OVPN-DEFERRED'))
        for name, reason in (('gl-ovpn-no-login', 'credentials'), ('gl-ovpn-bad-profile', 'tap')):
            m, s = named('imports', name)
            self.assertEqual(m['openvpn'][0]['reason'], reason)
            self.assertEqual(s, {})
            self.assertIn({'code': C('OWN-OVPN-PROFILE-BAD'), 'source': 'ovpnclient:40354_2034', 'detail': reason},
                          m['notes'])


class OrderPickRoutes(unittest.TestCase):
    def test_order(self):
        self.assertEqual(named('order', 'from-0'), [4, 3, 2, 1])
        self.assertEqual(named('order', 'from-1-tcp'), [3, 4, 0, 2])

    def test_pick(self):
        self.assertEqual(named('pick', 'free')[:2], [4, None])
        # a12-73 (owner 24.11 15:00, ov_stops): an UNTRIED host is held by no guard (the kill pause, the account pause, the storm guard -
        # the golden rule); before: 3 / NO-CANDIDATE
        for n in ('next-host-paused', 'old-exclusion-forgiven', 'storm'):
            self.assertEqual(named('pick', n)[:2], [4, None], n)
        # a12-73 stand 24.11 20:55: NordVPN answers AUTH_FAILED with the right password when it refuses the ACCOUNT (session limit / a
        # temporary block); walking the other hosts only made it worse (30 logins in 30 s) - the account pause holds every host
        for n in ('account-stops-all', 'all-hosts-out'):
            self.assertEqual(named('pick', n)[:2], [None, C('OWN-OVPN-NO-CANDIDATE')], n)
        # every host tried: the guards hold (the later rounds are paced)
        for n, k in (('storm-all-tried', 5), ('account-all-tried', 4)):
            self.assertEqual(named('pick', n)[:2], [None, C('OWN-OVPN-NO-CANDIDATE')], n)
            # every other server named (no early end: an untried one may follow); a12-82 (L1): the current one last when it has a failure
            self.assertEqual(len(named('pick', n)[2]), k, n)

    def test_routes_keep_blackhole(self):
        r = CASES['route'][0]
        self.assertEqual(r[0][:5], ['ip', 'route', 'replace', 'blackhole', 'default'])
        self.assertEqual(r[1][:6], ['ip', 'route', 'replace', 'default', 'dev', 'ovo2'])
        self.assertEqual(CASES['route'][1:], [None, None])
        self.assertEqual(CASES['kill'][0][0][3], 'blackhole')
        self.assertEqual(CASES['kill'][0][1][:6], ['ip', 'route', 'del', 'default', 'dev', 'ovo2'])
        self.assertEqual(len(CASES['kill'][1]), 1)
        self.assertEqual(CASES['probe'][0]['add'][1], ['ip', 'rule', 'add', 'priority', '5103', 'oif', 'ovo3',
                                                       'lookup', '5303'])
        self.assertEqual(CASES['free_dev'], ['ovo1', 'ovo2', 'ovo3', 'ovo1'])

    def test_live(self):
        self.assertEqual([x['out'][1] for x in CASES['live']],
                         ['alive', 'alive', 'dead', 'wait', 'dead', 'wait', 'wait', 'wait'])

    def test_mbb_order(self):
        plan = named('switch', 'mbb-to-host-2')
        do = [s['do'] for s in plan['steps']]
        # a12-73: break-before-make (NordVPN: one session per account login) - the old process stops FIRST
        self.assertLess(do.index('stop'), do.index('start'))
        route_at = max(i for i, s in enumerate(plan['steps']) if s['do'] == 'cmds' and
                       any('dev' in a for a in s['argv']) and any(a[2] == 'replace' and a[3] == 'default'
                                                                  for a in s['argv']))
        self.assertLess(do.index('probe'), route_at)
        self.assertLess(do.index('stop'), route_at)
        self.assertEqual(plan['on_fail'][0], {'do': 'stop', 'dev': 'ovo3'})
        self.assertEqual(plan['code'], C('OWN-OVPN-SWITCH'))
        for n in ('same-dev-refused', 'bad-idx', 'bad-dev', 'bad-table'):
            self.assertIsNone(named('switch', n), n)


@unittest.skipUnless(LUA, 'lua5.1 not installed (run router/ownvpn/run_tests.sh)')
class LuaTwin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        res = subprocess.run([LUA, str(HERE / 'ov_driver_g2.lua'), str(ROOT), str(CASES_PATH)], capture_output=True,
                             text=True, encoding='utf-8')
        if res.returncode != 0:
            raise AssertionError('ov_driver_g2.lua failed: ' + res.stderr[-2000:])
        cls.out = json.loads(res.stdout)

    def test_profiles(self):
        for i, p in enumerate(CASES['profiles']):
            self.assertEqual(norm(self.out['profiles'][i]), norm(p['out']), p['name'])

    def test_model_parts(self):
        for k in ('entry', 'entry_ta', 'secrets', 'files', 'spec', 'argv_of_spec', 'free_dev', 'route', 'kill',
                  'probe'):
            self.assertEqual(norm(self.out[k]), norm(CASES[k]), k)
        self.assertEqual(norm(self.out['live']), norm([x['out'] for x in CASES['live']]))

    def test_order_pick(self):
        self.assertEqual(norm(self.out['order']), norm([o['out'] for o in CASES['order']]))
        for i, p in enumerate(CASES['pick']):
            self.assertEqual(norm(self.out['pick'][i]), norm(p['out']), p['name'])

    def test_imports(self):
        for i, c in enumerate(CASES['imports']):
            self.assertEqual(norm(self.out['imports'][i]), norm(c['out']), c['name'])

    def test_switch(self):
        for i, s in enumerate(CASES['switch']):
            self.assertEqual(norm(self.out['switch'][i]), norm(s['out']), s['name'])


if __name__ == '__main__':
    unittest.main()
