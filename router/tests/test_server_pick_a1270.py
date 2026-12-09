# HomenS.AI Auto VPN · © 2026 Serhii Khomenko · https://homensai.com/ · https://github.com/HomenSAI
"""a12-70 (private/fix-a1270/A70-FIXES.ru.md): the WireGuard probe 12 s + nft counter (WG-SERVER-SILENT / WG-SERVER-LOADED),
IPv4-only endpoints, the tx/rx dead-tunnel signal (whitepaper §6.5; TUNNEL-DATA-SILENT), the clock trust (T4), AUTH_FAILED
like the NordVPN client (OVPN-AUTH-RETRY-PAUSED) and the account suspicion (ACCOUNT-SESSION-LIMIT-SUSPECTED). Shared cases:
server_pick_a1270_cases.json (gen_server_pick_a1270_cases.py; the Lua twin: lua/test_server_pick_a1270.lua)."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIB = HERE.parent / 'files/usr/lib/homensai-vpn'
sys.path.insert(0, str(LIB))
import server_pick as S  # noqa: E402

CASES = json.loads((HERE / 'server_pick_a1270_cases.json').read_text(encoding='utf-8'))


class Shared(unittest.TestCase):
    def test_cases_current(self):
        before = (HERE / 'server_pick_a1270_cases.json').read_text(encoding='utf-8')
        subprocess.run([sys.executable, str(HERE / 'gen_server_pick_a1270_cases.py')], check=True)
        self.assertEqual((HERE / 'server_pick_a1270_cases.json').read_text(encoding='utf-8'), before, 'run gen_server_pick_a1270_cases.py')

    def test_txrx_clock_detail(self):
        for c in CASES['txrx']:self.assertEqual(S.txrx_verdict(c['before'], c['after']), c['expect'], c['name'])
        for c in CASES['clock']:self.assertIs(S.clock_trusted(c['synced'], c['uptime']), c['expect'], c)
        for c in CASES['probe_detail']:self.assertEqual(S.probe_detail(c['text']), c['expect'], c)

    def test_auth_sequence(self):
        state = {}
        for i, c in enumerate(CASES['auth']):
            if c['op'] in ('decide', 'decide_near'):got = list(S.auth_decide(state, *c['args']))
            elif c['op'] == 'rejected':got = S.rejected(state, *c['args'])
            elif c['op'] == 'retry_until':got = S.account_retry_until(state, *c['args'])  # a12-70 NANO-A
            else:got = S.account_until(state, *c['args'])
            self.assertEqual(got, c['expect'], (i, c))

    def test_accounts(self):
        for c in CASES['account_sessions']:self.assertEqual(S.account_sessions(c['uci'], c['tunnels']), c['expect'])
        for c in CASES['budget']:
            rows = S.with_budget([dict(a) for a in CASES['account_sessions'][0]['expect']], c['other'], c['limit'])
            self.assertEqual(rows, c['expect'], c)
            self.assertEqual(([S.budget_full(r) for r in rows], [S.budget_full(r, 2) for r in rows], [S.budget_near(r) for r in rows]),
                             (c['full'], c['full2'], c['near']), c)
        for c in CASES['account_text']:self.assertEqual(S.account_text(c['limit'], c['accounts'], c['lang']), c['expect'])


class Meaning(unittest.TestCase):
    def test_auth_like_the_nordvpn_client(self):
        """1st and 2nd AUTH_FAILED of a server in a row: kept and paused AUTH_PAUSE s; the 3rd: excluded (the caller's
        reject, 30 min); the threshold is the owner setting; a second host within 10 min = the account, no server penalised."""
        state = {}
        self.assertEqual(S.auth_decide(state, 1, '9_1', 'h1', 100.0)[:2], ('pause', 1))
        self.assertEqual(S.rejected(state, 1, 100.0 + S.AUTH_PAUSE - 1), ['9_1'])
        self.assertEqual(S.rejected(state, 1, 100.0 + S.AUTH_PAUSE), [])
        self.assertEqual(S.auth_decide(state, 1, '9_1', 'h1', 700.0)[:2], ('pause', 2))
        self.assertEqual(S.auth_decide(state, 1, '9_1', 'h1', 1300.0)[:2], ('reject', 3))
        state = {}
        self.assertEqual(S.auth_decide(state, 1, '9_1', 'h1', 100.0, 1)[0], 'reject', 'threshold 1 = the old behaviour')
        state = {}
        S.auth_decide(state, 1, '9_1', 'h1', 100.0)
        action, n, hosts = S.auth_decide(state, 2, '9_7', 'h2', 300.0)
        self.assertEqual((action, n, hosts), ('account', 0, ['h1', 'h2']))
        self.assertEqual(S.account_until(state, 301.0), 300.0 + S.ACCOUNT_HOLD)
        self.assertEqual(S.account_view(state, 301.0)['code'], S.ACCOUNT_LIMIT)
        self.assertEqual(S.auth_k('4'), 4);self.assertEqual(S.auth_k(0), 3);self.assertEqual(S.auth_k(True), 3);self.assertEqual(S.auth_k(11), 3)

    def test_record_keeps_the_auth_memory(self):
        files = {}
        io = {'runtime': '/run', 'read': files.get, 'write': lambda p, t: files.__setitem__(p, t) is None}
        self.assertEqual(S.auth_failed(io, 4192, '40354_2040', '1.2.3.4', 1000.0)[0], 'pause')
        self.assertTrue(S.record(io, 4192, 1001.0))
        state = json.loads(files['/run/' + S.STATE])
        for key in ('auth', 'auth_recent'):self.assertIn(key, state)
        S.auth_clear(io, 4192, '40354_2040')
        self.assertEqual(json.loads(files['/run/' + S.STATE])['auth'], {})
        self.assertIsNone(S.account_blocked(io, 1002.0))
        self.assertEqual(S.auth_failed(io, 'x', '40354_2040', None, 1.0), ('reject', 0, []), 'doubt -> the old behaviour')

    def test_account_clear(self):
        """a12-71 (Nano a1270 X4): the suspicion and the two-host memory go, the per-server counts stay; nothing left -> False."""
        files = {'/run/' + S.STATE: json.dumps({'account': {'since': 1.0, 'until': 9e9, 'hosts': ['a', 'b'], 'last': 2.0, 'events': 2},
                                                 'auth_recent': [{'t': 1.0, 'host': 'a'}], 'auth': {'1:9_9': {'n': 1, 't': 1.0}}})}
        io = {'runtime': '/run', 'read': files.get, 'write': lambda p, t: files.__setitem__(p, t) is None}
        self.assertTrue(S.account_clear(io))
        state = json.loads(files['/run/' + S.STATE])
        self.assertNotIn('account', state);self.assertNotIn('auth_recent', state);self.assertIn('1:9_9', state['auth'])
        self.assertFalse(S.account_clear(io));self.assertIsNone(S.account_blocked(io, 1000.0))
        self.assertFalse(S.account_clear({'runtime': '/run', 'read': lambda p: 'junk', 'write': None}))

    def test_probe_no_evidence_list(self):
        for name in ('silent', 'loaded', 'auth-failed', 'tls-error', 'no-answer'):self.assertIn(name, S.PROBE_NO_EVIDENCE)
        for name in ('ok', 'neighbour', 'wait'):self.assertNotIn(name, S.PROBE_NO_EVIDENCE)

    def test_probe_script(self):
        """12 s window on the monotonic clock, IPv4 literal only, nft counter by UDP length (72 cookie / 100 response),
        the counter table removed with the interface, exit 12 silent / 13 loaded / 14 a name."""
        p = S.PROBE_SCRIPT
        self.assertEqual(S.PROBE_WAIT, 12);self.assertGreaterEqual(S.PROBE_SECONDS, S.PROBE_WAIT + 5)
        for part in ('udp length 72 counter', 'udp length 100 counter', 'cut -d. -f1 /proc/uptime', '|| exit 14',
                     'endpoint "$h:$o"', 'nft delete table inet $t', 'exit 12', 'exit 13', 'hvp w=$w cookie=', '-ge $w ] && break'):
            self.assertIn(part, p, part)
        for gone in ('date +%s', 'endpoint "$e"'):self.assertNotIn(gone, p, gone)
        self.assertEqual(S._PROBE_RC[12], 'silent');self.assertEqual(S._PROBE_RC[13], 'loaded');self.assertNotIn(14, S._PROBE_RC)
        self.assertEqual(S.probe_code('loaded', 'wireguard'), S.LOADED);self.assertEqual(S.probe_code('silent', 'wireguard'), S.SILENT)
        self.assertNotIn('no-answer', S.PROBE_REJECT)

    def test_probe_full_detail(self):
        io = {'exec': lambda argv, s: (13, 'hvp w=12 cookie=2 reply=0 all=2 s=12\n')}
        self.assertEqual(S.probe_full(io, {'protocol': 'wireguard', 'interface': 'wgclient1'}, {'group_id': '1', 'profile_id': '2'}),
                         ('loaded', 'cookie 2, reply 0, all 2 in 12 s'))
        self.assertIn('cookie 2, reply 0', S.probe_note('loaded', 'wireguard', 'cookie 2, reply 0, all 2 in 12 s'))

    def test_txrx_state_memory_and_wait(self):
        """A kept sample 15..300 s old decides at once; none: with wait a fresh pair TXRX_WINDOW s apart (io sleep)."""
        clock = [1000.0];stats = {'rx': '500', 'tx': '100'}
        files = {}
        def read(path):
            if path.startswith('/sys/class/net/ovpnclient2/statistics/'):return stats[path.rsplit('/', 1)[1].split('_')[0]]
            return files.get(path)
        def sleep(s):clock[0] += s;stats['tx'] = '5000'
        io = {'runtime': '/run', 'read': read, 'write': lambda p, t: files.__setitem__(p, t) is None, 'clock': lambda: clock[0], 'sleep': sleep}
        self.assertEqual(S.txrx_state(io, 'ovpnclient2'), 'unknown', 'no memory, no wait')
        clock[0] += 20;stats['tx'] = '9000'
        self.assertEqual(S.txrx_state(io, 'ovpnclient2'), 'broken', 'the kept sample is 20 s old')
        files.clear();stats['tx'] = '100'
        self.assertEqual(S.txrx_state(io, 'ovpnclient2', wait=True), 'broken', 'a fresh pair with the sleep')
        self.assertEqual(S.txrx_state(io, 'wgclient1;x'), 'unknown')


if __name__ == '__main__':
    unittest.main()
