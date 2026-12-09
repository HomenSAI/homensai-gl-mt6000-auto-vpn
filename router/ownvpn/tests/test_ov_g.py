# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, stage G part 1 (phase F6, OpenVPN in the module) - offline contracts + the Lua twin on the shared cases.

- ov_cases_g.json is exactly what the Python reference produces now (gen_ov_cases_g.build());
- argv: one remote, nobind, unix management socket in the run directory, management-hold, management-query-passwords,
  auth-nocache, auth-retry none, short timeouts, persist-tun, route-nopull + route-noexec + pull-filter, GCM data-ciphers
  with the CBC fallback, comp-lzo exactly as the profile, explicit-exit-notify on UDP only, never a secret in argv;
- spec checks refuse names, leading zeros, foreign devices, unsafe paths, weak ciphers (VPN-OWN-118);
- the auth reply quotes the secret and refuses control characters (VPN-OWN-119); an auth-token line keeps no value;
- AUTH_FAILED (lesson 11, stand X2): every refusal pauses new logins of the whole account 300 -> 600 -> 1200 -> 1800 s
  after the last refusal, never a host exclusion; 2 hosts / session limit = VPN-OWN-113 without a server penalty; an old
  state's exclusion is forgiven; storm guard and session budget (А7), SIGKILL pauses the host 60 s;
- bytecount liveness: rx grew = alive, tx without rx >= 20 s = VPN-OWN-121, a late tick resets (VPN-OWN-093);
- the Lua twin answers every shared case like Python (ov_driver_g.lua; skipped without lua5.1 + cjson)."""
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
import gen_ov_cases_g as G  # noqa: E402
import ov_codes  # noqa: E402
import ov_ovpn as O  # noqa: E402

CASES_PATH = HERE / 'ov_cases_g.json'
CASES = json.loads(CASES_PATH.read_text(encoding='utf-8'))
LUA = shutil.which('lua5.1')
norm = __import__('test_ov_core').norm
C = ov_codes.code
GOOD = ('nord-udp', 'nord-tcp-no-een', 'tls-crypt-gcm-mark-mtu', 'key-direction-0-adaptive')


def roundtrip(v):
    return json.loads(json.dumps(v))


def argv_of(name):
    return next(a for a in CASES['argv'] if a['name'] == name)['out']


def scen(name):
    s = next(x for x in CASES['scen'] if x['name'] == name)
    return [(st, o['res'], o['st']) for st, o in zip(s['steps'], s['out'])]


def pairs(a):
    return {a[i]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith('--')}


class SharedCasesCurrent(unittest.TestCase):
    def test_cases_file_is_what_the_reference_produces(self):
        self.assertEqual(norm(roundtrip(G.build())), norm(CASES),
                         'ov_cases_g.json is stale: run python router/ownvpn/tests/gen_ov_cases_g.py')


class Argv(unittest.TestCase):
    def test_safety_flags(self):
        a, err = argv_of('nord-udp')
        self.assertIsNone(err)
        for flag in ('--nobind', '--management-hold', '--management-query-passwords', '--auth-nocache', '--persist-tun',
                     '--route-nopull', '--route-noexec', '--auth-user-pass'):
            self.assertIn(flag, a)
        p = pairs(a)
        self.assertEqual(p['--auth-retry'], 'none')
        self.assertEqual(p['--server-poll-timeout'], '10')
        self.assertEqual(p['--hand-window'], '20')
        self.assertEqual(p['--connect-retry-max'], '1')
        self.assertEqual(p['--explicit-exit-notify'], '2')
        self.assertEqual(p['--data-ciphers'], 'AES-256-GCM:AES-128-GCM:CHACHA20-POLY1305')
        self.assertEqual(p['--data-ciphers-fallback'], 'AES-256-CBC')
        self.assertEqual(p['--comp-lzo'], 'no')
        self.assertEqual(p['--script-security'], '1')
        self.assertEqual(p['--reneg-sec'], '0')
        i = a.index('--management')
        self.assertEqual(a[i + 1:i + 3], ['/var/run/homensai-ov/ovo1/mgmt.sock', 'unix'])
        self.assertEqual(a.count('--remote'), 1)
        self.assertEqual(a[a.index('--auth-user-pass') + 1], '--auth-nocache')  # no file argument: socket only
        ign = [a[k + 2] for k in range(len(a)) if a[k] == '--pull-filter']
        for opt in ('redirect-gateway', 'dhcp-option', 'route', 'ping-restart', 'ping'):
            self.assertIn(opt, ign)
        # a12-96 (ANALYSIS-OVPN-DROPS-20261128): our ping 10 / ping-restart 180 stay - a pushed «ping 60» never shrinks the margin
        self.assertEqual((p['--ping'], p['--ping-restart']), ('10', '180'))

    def test_tcp_has_no_een_and_trailing_slash(self):
        a, _ = argv_of('nord-tcp-no-een')
        self.assertNotIn('--explicit-exit-notify', a)
        self.assertIn('/var/run/homensai-ov/ovo1/mgmt.sock', a)

    def test_profile_without_cipher_and_comp(self):
        a, _ = argv_of('tls-crypt-gcm-mark-mtu')
        self.assertNotIn('--comp-lzo', a)
        self.assertNotIn('--tls-auth', a)
        p = pairs(a)
        self.assertEqual(p['--data-ciphers-fallback'], 'AES-256-CBC')
        self.assertEqual(p['--mark'], '65536')
        self.assertEqual(p['--tun-mtu'], '1420')
        a0, _ = argv_of('key-direction-0-adaptive')
        self.assertEqual(a0[a0.index('--tls-auth') + 2], '0')
        self.assertEqual(pairs(a0)['--comp-lzo'], 'adaptive')

    def test_refusals(self):
        for c in CASES['argv']:
            a, err = c['out']
            if c['name'] in GOOD:
                self.assertIsNone(err, c['name'])
            else:
                self.assertIsNone(a, c['name'])
                self.assertEqual(err['code'], C('OWN-OVPN-SPEC-BAD'), c['name'])


class Management(unittest.TestCase):
    def test_boot_order(self):
        self.assertEqual(CASES['boot'][-1], 'hold release')
        self.assertLess(CASES['boot'].index('state on all'), CASES['boot'].index('hold release'))

    def test_auth_reply(self):
        out = {tuple(c['input']): c['out'] for c in CASES['auth']}
        self.assertEqual(out[('user@example.test', 'pa"ss\\word')][0],
                         ['username "Auth" "user@example.test"', 'password "Auth" "pa\\"ss\\\\word"'])
        self.assertIsNone(out[('u', 'x' * 256)][1])
        for bad in (('', 'x'), ('u', ''), ('u', 'a\nb'), ('u\r', 'x'), ('u', 'tab\there'), ('u', 'x' * 257),
                    ('u', 'del\x7f'), (None, 'x')):
            self.assertEqual(out[bad], [None, C('OWN-OVPN-SECRET-BAD')], bad)

    def test_parse_and_codes(self):
        p = {c['input']: c for c in CASES['parse']}
        ok = p['>STATE:1763800000,CONNECTED,SUCCESS,10.8.3.7,203.0.113.10,1194,,\r\n']
        self.assertEqual((ok['out']['remote'], ok['out']['rport'], ok['code']),
                         ('203.0.113.10', 1194, C('OWN-OVPN-CONNECTED')))
        self.assertEqual(p['>STATE:1763800002,EXITING,auth-failure,,,,,']['code'], C('OWN-OVPN-AUTH-FAILED'))
        self.assertEqual(p['>STATE:1763800004,RECONNECTING,server_poll,,,']['code'], C('OWN-OVPN-TLS-ERROR'))
        self.assertEqual(p['>STATE:1763800006,RECONNECTING,remote-exit,,,']['code'], C('OWN-OVPN-REMOTE-EXIT'))
        self.assertEqual(p['>STATE:1763800005,RECONNECTING,ping-restart,,,']['code'], C('OWN-OVPN-PING-RESTART'))
        self.assertIsNone(p['>STATE:1763800007,EXITING,SIGTERM,,,']['code'])
        self.assertEqual(p[">PASSWORD:Verification Failed: 'Auth'"]['code'], C('OWN-OVPN-AUTH-FAILED'))
        self.assertEqual(p['>FATAL:Cannot open TUN/TAP dev /dev/net/tun']['code'], C('OWN-OVPN-FATAL'))
        tok = p['>PASSWORD:Auth-Token:SECRETTOKENVALUE']['out']
        self.assertEqual(tok, {'ev': 'auth_token'})  # the token value never leaves parse()
        self.assertEqual(p['>BYTECOUNT:123456,7890']['out'], {'ev': 'bytes', 'rx': 123456, 'tx': 7890})


class AuthPolicy(unittest.TestCase):
    P, ACC = C('OWN-OVPN-AUTH-PAUSE'), C('OWN-OVPN-AUTH-ACCOUNT')

    def test_same_host_stepped_pause_never_excluded(self):
        tr = scen('same-host-stepped-pause')
        fails = [r for s, r, _ in tr if s[0] == 'fail']
        self.assertEqual([r['code'] for r in fails], [self.P] * 5)
        self.assertEqual([r['retry_at'] for r in fails], [2 + 300, 304 + 600, 904 + 1200, 2104 + 1800, 3904 + 1800])
        self.assertTrue(all(r['penalised'] is False for r in fails))
        self.assertEqual(tr[3][1], [False, self.P, 302])
        # a12-73 stand 24.11 20:55: NordVPN answers AUTH_FAILED with the right password when it refuses the ACCOUNT (session limit / a
        # temporary block); walking the other hosts only made it worse (30 logins in 30 s) - the account pause holds every host
        self.assertEqual(tr[4][1][:2], [False, self.P])
        self.assertEqual(tr[5][1], [True, None, None])
        self.assertEqual((tr[8][1][0], tr[9][1][0]), (False, True))
        self.assertEqual((tr[13][1][0], tr[14][1][0]), (False, True))
        self.assertNotIn(C('OWN-OVPN-AUTH-EXCLUDED'), json.dumps(CASES['scen']))  # VPN-OWN-112 is never produced

    def test_two_hosts_account_no_penalty(self):
        tr = scen('two-hosts-account-no-penalty')
        self.assertEqual((tr[0][1]['code'], tr[1][1]['code']), (self.P, self.ACC))
        self.assertFalse(tr[1][1]['penalised'])
        self.assertEqual(norm(tr[1][2]['fails']), [])
        self.assertEqual(norm(tr[1][2]['paused']), [])
        self.assertEqual(tr[2][1], [False, self.ACC, 10 + 600])
        # a12-73 stand 24.11 20:55: NordVPN answers AUTH_FAILED with the right password when it refuses the ACCOUNT (session limit / a
        # temporary block); walking the other hosts only made it worse (30 logins in 30 s) - the account pause holds every host
        self.assertEqual((tr[3][1][0], tr[4][1][0]), (False, True))
        self.assertEqual(tr[5][1]['retry_at'], 615 + 1200)  # the 3rd step of the row
        self.assertEqual(tr[-1][1], [True, None, None])

    def test_account_limit_window_success(self):
        tr = scen('account-limit-first-failure')
        self.assertEqual(tr[0][1]['code'], self.ACC)
        self.assertEqual(tr[1][1], [False, self.ACC, 300])
        tr = scen('window-forgets-old-row')
        self.assertEqual((tr[1][1]['code'], tr[1][1]['n'], tr[1][1]['retry_at']), (self.P, 1, 3900))
        tr = scen('success-breaks-the-row')
        self.assertEqual((tr[2][1]['n'], tr[3][1]['n'], tr[3][1]['retry_at']), (1, 2, 1500))
        tr = scen('storm-and-session-budget')
        # a12-73 (ov_stops): .10 was only started, never failed - an UNTRIED host passes the storm guard and the session budget (the
        # golden rule); a TRIED host is held (test_ov_g2 storm-all-tried, test_ov_stops)
        self.assertEqual(tr[6][1], [True, None, None])
        self.assertEqual(tr[8][1], [True, None, None])

    def test_old_state_forgiven(self):
        tr = scen('old-state-excluded-forgiven')
        # a12-73 stand 24.11 20:55: NordVPN answers AUTH_FAILED with the right password when it refuses the ACCOUNT (session limit / a
        # temporary block); walking the other hosts only made it worse (30 logins in 30 s) - the account pause holds every host
        self.assertEqual(tr[0][1][:2], [False, C('OWN-OVPN-AUTH-ACCOUNT')])
        self.assertEqual(tr[1][1], [True, None, None])
        self.assertEqual((tr[2][1]['code'], tr[2][1]['retry_at']), (self.P, 410))
        self.assertEqual(norm(tr[2][2]['excluded']), [])

    def test_pause_floor_cfg_and_kill(self):
        self.assertEqual(O._cfg({'auth_backoff': [30, 90]})['auth_backoff'], [60, 90])
        self.assertEqual(O.CFG['auth_backoff'], [300, 600, 1200, 1800])
        tr = scen('pause-floor-60-and-clear')
        self.assertEqual([tr[k][1]['retry_at'] for k in (0, 3, 4)], [60, 160, 250])
        self.assertEqual(tr[-1][1], [True, None, None])
        tr = scen('bad-cfg-ignored')
        self.assertEqual((tr[0][1]['retry_at'], tr[1][1]['retry_at']), (300, 601))
        tr = scen('stop-kill-pauses-host')
        self.assertEqual([r for _, r, _ in tr[:3]], [None, C('OWN-OVPN-STOP-KILL'), C('OWN-OVPN-STOP-KILL')])
        self.assertEqual(tr[3][1], [True, None, None])  # a12-73: the kill pause never holds an UNTRIED host (golden rule)

    def test_stop_steps(self):
        st = next(c['out'] for c in CASES['stop'] if c['input'] == 4242)
        self.assertEqual(st[0]['line'], 'signal SIGTERM')
        self.assertEqual(st[1]['seconds'], 3)
        self.assertEqual(st[2]['argv'], ['kill', '-KILL', '4242'])
        self.assertEqual(len(next(c['out'] for c in CASES['stop'] if c['input'] == 1)), 2)  # never kill pid 1


class Bytes(unittest.TestCase):
    def test_tx_no_rx_20(self):
        infos = [o['info'] for o in CASES['bytes'][0]['out']]
        self.assertTrue(infos[1]['alive'])
        self.assertEqual(infos[4]['code'], C('OWN-TICK-LATE'))
        self.assertEqual([i['code'] for i in infos].count(C('OWN-OVPN-TX-NO-RX')), 1)
        self.assertEqual(infos[12]['txnorx'], 20)
        self.assertTrue(infos[13]['alive'])


def sess(name):
    c = next(x for x in CASES['sess'] if x['name'] == name)
    return [(st, o['acts'], o['verdict']) for st, o in zip(c['steps'], c['out'])]


class Session(unittest.TestCase):
    def test_lab_wrong_password_one_policy_verdict(self):
        tr = sess('lab-wrong-password')
        auth = [v for _, _, v in tr if v and v.get('auth')]
        self.assertEqual(len(auth), 1)  # the AUTH policy runs once although the log line and EXITING follow
        self.assertEqual(tr[-1][2], {'code': C('OWN-OVPN-AUTH-FAILED'), 'decide': True})
        self.assertEqual(sum(1 for _, a, _ in tr if a == [{'do': 'auth'}]), 1)

    def test_dead_port_decided_once_and_hold_kept(self):
        tr = sess('lab-dead-port')
        self.assertEqual([v['code'] for _, _, v in tr if v], [C('OWN-OVPN-TLS-ERROR')])
        self.assertTrue(all(a == [] or a == [{'do': 'auth'}] for _, a, _ in tr))  # never a release by itself

    def test_process_retry_stopped(self):
        tr = sess('process-retry-is-stopped')
        self.assertEqual(tr[3][1], [{'do': 'stop'}])
        self.assertEqual(tr[3][2]['code'], C('OWN-ATTEMPT-STORM'))
        self.assertEqual((tr[4][1], tr[4][2]), ([], None))  # never answered again while stopping

    def test_other_server_and_renegotiation(self):
        self.assertEqual(sess('other-server-is-stopped')[-1][1], [{'do': 'stop'}])
        self.assertEqual([a for _, a, _ in sess('renegotiation-after-up') if a], [[{'do': 'auth'}]] * 2)

    def test_our_stop_is_not_a_failure(self):
        self.assertIsNone(sess('lab-good-then-our-stop')[-1][2])
        self.assertEqual(sess('exit-we-did-not-ask')[3][2]['code'], C('OWN-OVPN-FATAL'))
        self.assertIsNone(sess('exit-we-did-not-ask')[4][2])


@unittest.skipUnless(LUA, 'lua5.1 not installed (run router/ownvpn/run_tests.sh)')
class LuaTwin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        res = subprocess.run([LUA, str(HERE / 'ov_driver_g.lua'), str(ROOT), str(CASES_PATH)], capture_output=True,
                             text=True, encoding='utf-8')
        if res.returncode != 0:
            raise AssertionError('ov_driver_g.lua failed: ' + res.stderr[-2000:])
        cls.out = json.loads(res.stdout)

    def test_argv(self):
        self.assertEqual(norm(self.out['argv']), norm([c['out'] for c in CASES['argv']]))

    def test_boot_auth_parse_stop(self):
        self.assertEqual(self.out['boot'], CASES['boot'])
        self.assertEqual(norm(self.out['auth']), norm([c['out'] for c in CASES['auth']]))
        self.assertEqual(norm(self.out['parse']), norm([{'out': c['out'], 'code': c['code']} for c in CASES['parse']]))
        self.assertEqual(norm(self.out['stop']), norm([c['out'] for c in CASES['stop']]))

    def test_scenarios(self):
        for i, s in enumerate(CASES['scen']):
            self.assertEqual(norm(self.out['scen'][i]), norm(s['out']), s['name'])

    def test_sessions(self):
        for i, c in enumerate(CASES['sess']):
            self.assertEqual(norm(self.out['sess'][i]), norm(c['out']), c['name'])

    def test_bytes(self):
        for i, b in enumerate(CASES['bytes']):
            self.assertEqual(norm(self.out['bytes'][i]), norm(b['out']), b['name'])


if __name__ == '__main__':
    unittest.main()
