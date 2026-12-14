# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, stage G part 3 (phase F6): soft host hold, OpenVPN devices, the executor over a scripted I/O, kind
'ovpn' in channels.

- ov_cases_g3.json is exactly what the Python reference produces now (gen_ov_cases_g3.build());
- a TLS error / silence / failed probe holds the host 60 -> 120 -> 300 -> 300 s (VPN-OWN-127), the window resets it,
  a WAN outage never holds, wan_restored / connected end the hold, an AUTH pause stays the stronger answer;
- an OpenVPN tunnel has two fixed devices ovoN + ovo(N+50): make-before-break alternates between them;
- the executor: start -> wait -> probe table -> probe -> route -> active -> stop old; every failure runs on_fail (the new
  process stops, its probe table goes); a dead process is never 'alive' by an old rx (Nano 0b66bba1 X1);
- the GL pair WG primary + OpenVPN reserve imports as members [t1, v1]; desired moves the pair route onto the device the
  executor reports, keeps only the blackhole when the OpenVPN tunnel is not up; the plan WG -> OpenVPN is a route replace
  without a handshake wait, OpenVPN -> WG waits for the WG handshake; a route on ovoN is ours, never foreign;
- the Lua twin answers every shared case like Python (ov_driver_g3.lua; skipped without lua5.1 + cjson)."""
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
import gen_ov_cases_g3 as G  # noqa: E402
import ov_codes  # noqa: E402

CASES_PATH = HERE / 'ov_cases_g3.json'
CASES = json.loads(CASES_PATH.read_text(encoding='utf-8'))
LUA = shutil.which('lua5.1')
norm = __import__('test_ov_core').norm
C = ov_codes.code


def named(key, name):
    return next(x for x in CASES[key] if x['name'] == name)['out']


class SharedCasesCurrent(unittest.TestCase):
    def test_cases_file_is_what_the_reference_produces(self):
        self.assertEqual(norm(json.loads(json.dumps(G.build()))), norm(CASES),
                         'ov_cases_g3.json is stale: run python router/ownvpn/tests/gen_ov_cases_g3.py')


class Soft(unittest.TestCase):
    def test_repeats(self):
        o = named('soft', 'repeats-60-120-300-300')['out']
        self.assertEqual([o[i]['retry_at'] for i in (0, 2, 3, 4)], [1060, 1190, 1500, 1900])
        self.assertEqual(o[1], [False, C('OWN-OVPN-HOST-PAUSE'), 1060])
        self.assertEqual(o[5], [True, None, None])

    def test_wan_and_clear(self):
        o = named('soft', 'wan-down-no-hold')['out']
        self.assertTrue(o[0]['wan_down'])
        self.assertIsNone(o[0]['code'])
        self.assertEqual(o[1][0], True)
        self.assertEqual(named('soft', 'wan-restored-clears')['out'][3][0], True)
        o = named('soft', 'connected-clears-host')['out']
        self.assertEqual((o[3][0], o[4][1]), (True, C('OWN-OVPN-HOST-PAUSE')))
        self.assertEqual(named('soft', 'window-resets')['out'][1]['retry_at'], 2060)
        self.assertEqual(named('soft', 'auth-pause-wins-over-hold')['out'][2][1], C('OWN-OVPN-AUTH-PAUSE'))
        # a12-112 (owner 30.11 ~18:50 «убрать 30-минутную паузу OpenVPN»): the default hold is 180 s (was 30 min, owner 23.11); the case
        # named «30 min» is kept for the history and now shows the host free again at 1500 / 2799 / 2801
        self.assertEqual(named('soft', 'cfg-bad-kept-default')['out'][0]['retry_at'], 1180)
        d = named('soft', 'default-host-excluded-30-min-like-product')['out']
        self.assertEqual(d[0]['retry_at'], 1180)
        self.assertEqual([x[0] for x in d[1:4]], [True, True, True])
        h = named('soft', 'default-host-held-180-s')['out']
        self.assertEqual((h[0]['retry_at'], h[1][0], h[2][0]), (1180, False, True))


class Devices(unittest.TestCase):
    def test_devs(self):
        self.assertEqual(CASES['devs'], [['ovo1', 'ovo51'], ['ovo49', 'ovo99'], [], [], []])
        self.assertEqual(CASES['mbb'], ['ovo1', 'ovo51', None, 'ovo1'])


class Executor(unittest.TestCase):
    def test_mbb(self):
        o = named('tunnels', 'mbb-switch-ok')
        self.assertEqual((o['dev'], o['procs'], o['out'][1]['code']), ('ovo51', ['ovo51'], C('OWN-OVPN-SWITCH')))
        tr = [x[0] for x in o['trace']]
        self.assertLess(tr.index('probe', 3), tr.index('stop'))

    def test_failures_hold_and_clean(self):
        o = named('tunnels', 'tls-hold-repeats')
        self.assertEqual(o['out'][1]['code'], C('OWN-OVPN-HOST-PAUSE'))
        self.assertEqual([o['out'][i]['hold']['retry_at'] for i in (0, 2, 3, 4)], [1060, 1190, 1500, 1900])
        self.assertEqual(o['procs'], [])
        p = named('tunnels', 'probe-fail-hold')
        self.assertEqual(p['out'][0]['code'], C('OWN-OVPN-PROBE-FAIL'))
        self.assertIn(['stop', 'ovo1'], p['trace'])
        self.assertIn(['cmd', 'ip rule del priority 5101 oif ovo1 lookup 5301'], p['trace'])  # a12-105: the full spec
        self.assertEqual(named('tunnels', 'start-fail')['out'][0]['code'], C('OWN-OVPN-RUN-NO-SOCKET'))
        # a12-82 (owner rule 4, Fable -81 L5): without the WAN nothing starts at all - no process, no login, no hold (was: a failed start
        # without a hold, then CONNECTED)
        w = named('tunnels', 'wan-down-no-hold')
        self.assertEqual([(x['code'], x.get('wan_down')) for x in w['out']], [(C('OWN-WAN-DOWN'), True)] * 2)
        self.assertEqual([x for x in w['trace'] if x[0] == 'start'], [])
        self.assertEqual((w['st'].get('logins') or [], w['st'].get('held') or {}), ([], {}))
        s = named('tunnels', 'switch-skips-held-host')
        self.assertEqual(s['idx'], 2)
        self.assertEqual(named('tunnels', 'check-dead-process')['out'][1], ['dead', C('OWN-OVPN-FATAL')])


class Channels(unittest.TestCase):
    def test_import_pair(self):
        m = named('imports', 'wg-primary-ovpn-reserve')[0]
        self.assertEqual(m['channels'][0]['members'], ['t1', 'v1'])
        self.assertEqual(named('imports', 'ovpn-lane')[0]['channels'][1]['members'], ['v1'])

    def test_desired_and_plans(self):
        d = named('desired', 'ovpn-active-on-ovo1')
        self.assertEqual(d['routes'][0], {'table': 5201, 'dev': 'ovo1', 'ovpn': 'v1'})
        self.assertEqual(d['links'][0]['dev'], 'ovw1')  # the WG primary stays a hot link; no wg link for v1
        self.assertNotIn('ovo1', [x['dev'] for x in d['links']])
        self.assertEqual(named('desired', 'ovpn-active-not-up')['holes'], [5201])
        self.assertEqual(named('desired', 'ovpn-active-foreign-dev')['holes'], [5201])
        w = [s for s in named('plans', 'wg-to-ovpn')['steps'] if s['phase'] == 'routes']
        self.assertEqual([s['kind'] for s in w], ['cmd', 'cmd'])
        b = [s for s in named('plans', 'ovpn-to-wg')['steps'] if s['phase'] == 'routes']
        self.assertEqual(b[0]['kind'], 'wait')
        self.assertEqual([{k: f[k] for k in ('table', 'dst', 'dev')} for f in CASES['routes'][2]], [{'table': 5203, 'dst': 'default', 'dev': 'tun0'}])  # R11: + proto/metric/one


@unittest.skipUnless(LUA, 'lua5.1 not installed (run router/ownvpn/run_tests.sh)')
class LuaTwin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        res = subprocess.run([LUA, str(HERE / 'ov_driver_g3.lua'), str(ROOT), str(CASES_PATH)], capture_output=True,
                             text=True, encoding='utf-8')
        if res.returncode != 0:
            raise AssertionError('ov_driver_g3.lua failed: ' + res.stderr[-2000:])
        cls.out = json.loads(res.stdout)

    def test_soft(self):
        for i, c in enumerate(CASES['soft']):
            self.assertEqual(norm(self.out['soft'][i]), norm(c['out']), c['name'])

    def test_devices(self):
        self.assertEqual(norm(self.out['devs']), norm(CASES['devs']))
        self.assertEqual(norm(self.out['mbb']), norm(CASES['mbb']))

    def test_tunnels(self):
        for i, c in enumerate(CASES['tunnels']):
            self.assertEqual(norm(self.out['tunnels'][i]), norm(c['out']), c['name'])

    def test_channels(self):
        for k in ('imports', 'desired', 'plans'):
            for i, c in enumerate(CASES[k]):
                self.assertEqual(norm(self.out[k][i]), norm(c['out']), k + ':' + c['name'])
        self.assertEqual(norm(self.out['routes']), norm(CASES['routes']))


if __name__ == '__main__':
    unittest.main()
