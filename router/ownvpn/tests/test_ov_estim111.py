# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 (owner 30.11 ~19:05, BACKLOG-110 item 27): the ESTIMATE of the time without internet per bridge position (ov_estim,
the status 'bridge_est', the page at the bridge switch).
  ES-1  the nearest-rank percentile, the pair's counts (enabled OpenVPN hosts, usable enabled WireGuard servers; lanes and 'out' hosts never)
  ES-2  the strict walk of the OpenVPN hosts under the login gap and the pace (hand-computed schedules), a rule switched off waits nothing
  ES-3  the steps: the measured defaults below MIN_N records, the router's own statistics (p95 / median) from MIN_N records; a WireGuard
        walk per server, an OpenVPN record of one host attempt only
  ES-4  the estimate: bridge on / off, the outage guard (setting / 0 / absent = None), the hold read, never a hardcoded timing, no member of the other protocol = no bridge possible,
        recomputed when the pace or the host count changes
  ES-5  the twins answer alike (every case above through the Lua twin)
  ES-6  the wiring: the status of both twins exports bridge_est
Python is the reference; the Lua twin must answer alike."""
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
LIBPY = (PKG / 'py').resolve()
sys.path.insert(0, str(LIBPY))
import ov_estim as ES  # noqa: E402

LUA = shutil.which('lua5.1')


def lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_estim111.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', timeout=300)
    if r.returncode != 0:
        raise AssertionError('lua failed: %s %s' % (r.stdout[-2000:], r.stderr[-3000:]))
    return json.loads(r.stdout)


def norm(x):
    if isinstance(x, dict):
        return {k: norm(v) for k, v in x.items() if v is not None}
    if isinstance(x, list):
        return [norm(v) for v in x] if x else {}
    if isinstance(x, float) and x == int(x):
        return int(x)
    return x


def model(hosts=10, wg=10, extra=False):
    """A pair of a WireGuard member t1 (wg servers s1..) and an OpenVPN member v1 (hosts h1..); a lane t2 / v2 that never counts."""
    srv = [{'id': 's%d' % i, 'host': '10.0.0.%d' % i} for i in range(1, wg + 1)]
    hs = [{'id': 'h%d' % i, 'host': '10.1.0.%d' % i} for i in range(1, hosts + 1)]
    m = {'servers': srv + [{'id': 'x1'}, {'id': 'x2'}],
         'tunnels': [{'id': 't1', 'servers': [s['id'] for s in srv]}, {'id': 't2', 'servers': ['x1', 'x2']}],
         'openvpn': [{'id': 'v1', 'kind': 'ovpn', 'servers': hs, 'out': [{'id': 'o1'}]},
                     {'id': 'v2', 'kind': 'ovpn', 'servers': [{'id': 'y1'}, {'id': 'y2'}]}],
         'channels': [{'id': 'c1', 'role': 'pair', 'members': ([] if wg == 0 else ['t1']) + ([] if hosts == 0 else ['v1'])},
                      {'id': 'c2', 'role': 'lane', 'members': ['t2', 'v2']}]}
    if extra:  # the owner's switches: an off WireGuard server, an unusable one, a removed host, an off host
        srv[0]['enabled'] = False
        srv[1]['usable'] = False
        hs[0]['del'] = True
        hs[1]['enabled'] = False
    return m


def rec(k, ds, tp=None, **kw):
    r = {'k': k, 'ds': ds}
    if tp:
        r['tp'] = tp
    r.update(kw)
    return r


def unit_py(steps):
    out = []
    for s in steps:
        op = s['op']
        if op == 'pct':
            r = ES.pct(s['v'], s['p'])
        elif op == 'counts':
            r = list(ES.counts(s.get('model')))
        elif op == 'steps':
            r = ES.steps(s.get('sm'))
        elif op == 'walk':
            r = ES.ov_walk(s['h'], s['step'], s['gap'], s['pace'], s['window'])
        elif op == 'est':
            r = ES.estimate(s.get('model'), s.get('settings'), s.get('sm'))
        out.append(r)
    return out


class Estim(unittest.TestCase):
    def twin(self, steps):
        py = unit_py(steps)
        if LUA is not None:
            self.assertEqual(norm(py), norm(lua({'op': 'unit', 'steps': steps})), 'ES-5: the Lua twin answers alike')
        return py

    def test_es1_pct_counts(self):
        out = self.twin([{'op': 'pct', 'v': [30, 50, 66, 80, 100], 'p': 95}, {'op': 'pct', 'v': [30, 50, 66, 80, 100], 'p': 50},
                         {'op': 'pct', 'v': list(range(1, 21)), 'p': 95}, {'op': 'pct', 'v': [7], 'p': 95}, {'op': 'pct', 'v': [4, 1], 'p': 50},
                         {'op': 'counts', 'model': model()}, {'op': 'counts', 'model': model(extra=True)},
                         {'op': 'counts', 'model': model(hosts=0)}, {'op': 'counts', 'model': {}}, {'op': 'counts', 'model': None}])
        self.assertEqual(out[:5], [100, 66, 19, 7, 1])
        self.assertEqual(out[5], [10, 10], 'ES-1: the pair only (the lane t2 / v2 and the host taken out of the line never count)')
        self.assertEqual(out[6], [8, 8], 'ES-1: off / removed hosts and off / unusable servers do not count')
        self.assertEqual(out[7:], [[0, 10], [0, 0], [0, 0]])

    def test_es2_walk(self):
        out = self.twin([{'op': 'walk', 'h': 10, 'step': 26, 'gap': 120, 'pace': 6, 'window': 600},
                         {'op': 'walk', 'h': 10, 'step': 26, 'gap': 0, 'pace': 5, 'window': 600},
                         {'op': 'walk', 'h': 10, 'step': 26, 'gap': 0, 'pace': 0, 'window': 600},
                         {'op': 'walk', 'h': 1, 'step': 26, 'gap': 120, 'pace': 6, 'window': 600},
                         {'op': 'walk', 'h': 0, 'step': 26, 'gap': 120, 'pace': 6, 'window': 600},
                         {'op': 'walk', 'h': 7, 'step': 26, 'gap': 60, 'pace': 3, 'window': 600}])
        # gap 120: one login every 120 s (6 in 600 s never binds): 9 * 120 + 26
        self.assertEqual(out[0], 1106)
        # no gap, 5 per 600 s: 0, 26, 52, 78, 104 | 600, 626, 652, 678, 704 + 26
        self.assertEqual(out[1], 730)
        self.assertEqual(out[2], 260, 'ES-2: no rule in force = one host after the other (9 * 26 + 26)')
        self.assertEqual(out[3:5], [26, 0])
        # gap 60, 3 per 600: 0, 60, 120 | 600, 660, 720 | 1200 + 26
        self.assertEqual(out[5], 1226)

    def test_es3_steps(self):
        br5 = [rec('bridge-start', d, b=1) for d in (30, 50, 66, 80, 100)]
        wg5 = [rec('server-change', d, 'wg', n=1, nw=1) for d in (40, 60, 70, 90)] + [rec('server-change', 240, 'wg', n=2, nw=2)]
        ov = [rec('server-change', d, 'ovpn', n=1, no=1) for d in (97, 185, 200, 252)] + [rec('server-change', 2600, 'ovpn', n=3, no=3)]
        other = [rec('recovered', 5, 'wg'), rec('protocol-change', 400, 'ovpn'), {'k': 'bridge-start'}, 'junk']
        out = self.twin([{'op': 'steps', 'sm': None}, {'op': 'steps', 'sm': {'v': 1, 'kinds': {}, 'recent': br5[:4] + wg5[:4] + ov}},
                         {'op': 'steps', 'sm': {'v': 1, 'kinds': {}, 'recent': br5 + wg5 + ov + other + [rec('server-change', 255, 'ovpn')]}}])
        self.assertEqual(out[0], {'br': {'s': 10, 'src': 'measured', 'n': 0}, 'wg': {'s': 13, 'src': 'measured', 'n': 0},
                                  'ov': {'s': 26, 'src': 'measured', 'n': 0}}, 'ES-3: the measured defaults (stand 26.11 / NordVPN 30.11)')
        self.assertEqual([out[1][k]['src'] for k in ('br', 'wg', 'ov')], ['measured'] * 3, 'ES-3: 4 records < MIN_N 5 = the measured default')
        self.assertEqual([out[1][k]['n'] for k in ('br', 'wg', 'ov')], [4, 4, 4], 'ES-3: an OpenVPN walk of 3 hosts is no one-host step')
        live = out[2]
        self.assertEqual(live['br'], {'s': 10, 'src': 'live', 'n': 5, 'med_ds': 66, 'p95_ds': 100})
        self.assertEqual(live['wg'], {'s': 12, 'src': 'live', 'n': 5, 'med_ds': 70, 'p95_ds': 120}, 'ES-3: 24 s over 2 servers = 12 s each')
        self.assertEqual(live['ov'], {'s': 26, 'src': 'live', 'n': 5, 'med_ds': 200, 'p95_ds': 255})

    def test_es4_estimate(self):
        sm = {'v': 1, 'kinds': {}, 'recent': []}
        ovpn = {'login_gap': 120, 'login_pace': 6}
        cases = [{'op': 'est', 'model': model(), 'settings': {'bridge': 'on', 'ovpn': ovpn}, 'sm': sm},
                 {'op': 'est', 'model': model(), 'settings': {'bridge': 'off', 'ovpn': ovpn, 'outage_max': 240}, 'sm': sm},
                 {'op': 'est', 'model': model(hosts=5), 'settings': {'bridge': 'off', 'ovpn': {'login_gap': 0, 'login_pace': 5}}, 'sm': sm},
                 {'op': 'est', 'model': model(hosts=0), 'settings': {'bridge': 'on', 'outage_max': 0}, 'sm': sm},
                 {'op': 'est', 'model': model(), 'settings': {'bridge': 'on', 'ovpn': ovpn, 'stops': {'master': 'off'}}, 'sm': sm},
                 {'op': 'est', 'model': model(), 'settings': {'bridge': 'on', 'ovpn': ovpn,
                                                              'stops': {'master': 'on', 'rules': {'ovpn_login_gap': False}}}, 'sm': sm},
                 {'op': 'est', 'model': None, 'settings': None, 'sm': None}]
        out = self.twin(cases)
        a = out[0]
        self.assertEqual((a['bridge'], a['possible'], a['hosts'], a['wg'], a['gap'], a['pace'], a['window'], a['outage'], a['min_n']),
                         ('on', True, 10, 10, 120, 6, 600, None, 5))
        self.assertEqual(a['hold'], ES.ov_ovpn.cfg_now(None)['soft_backoff'][0], 'ES-4: the hold the module runs with')
        self.assertEqual((a['ov_s'], a['wg_s'], a['off_s'], a['on_s']), (1106, 130, 1236, 10),
                         'ES-4: bridge on = 10 s to the bridge; off = 10 hosts at 120 s + 10 WireGuard servers at 13 s (~21 min)')
        self.assertEqual((out[1]['bridge'], out[1]['outage'], out[1]['off_s']), ('off', 240, 1236), 'ES-4: the outage guard setting')
        self.assertEqual((out[2]['ov_s'], out[2]['off_s']), (130, 260), 'ES-4: recomputed with the pace and the host count (5 hosts, no gap)')
        self.assertEqual((out[3]['possible'], out[3]['outage'], out[3]['on_s'], out[3]['off_s']), (False, 0, 130, 130),
                         'ES-4: no OpenVPN member = no bridge possible: the strict walk in both positions')
        self.assertEqual((out[4]['gap'], out[4]['pace'], out[4]['ov_s']), (0, 0, 260), 'ES-4: «Остановки» off = no login wait')
        self.assertEqual((out[5]['gap'], out[5]['pace'], out[5]['ov_s']), (0, 6, 704),
                         'ES-4: only the gap off: 6 logins per 600 s (0..130 | 600..678 | +26)')
        self.assertEqual((out[6]['bridge'], out[6]['hosts'], out[6]['off_s'], out[6]['outage']), ('on', 0, 0, None))
        # a13-137 F12 (owner 13.12, review N-4): online_strict 0 (the default) = the bridge-off position moves onto a fresh «yes» like a bridge
        self.assertEqual([(x['strict'], x['online'], x['now_s']) for x in out[:4]], [(0, True, 10), (0, True, 10), (0, True, 10), (0, False, 130)])
        st = self.twin([{'op': 'est', 'model': model(), 'settings': {'bridge': 'off', 'ovpn': ovpn, 'online_strict': 1}, 'sm': sm},
                        {'op': 'est', 'model': model(), 'settings': {'bridge': 'off', 'ovpn': ovpn, 'server_first': 'off'}, 'sm': sm},
                        {'op': 'est', 'model': model(), 'settings': {'bridge': 'on', 'ovpn': ovpn, 'online_strict': 1}, 'sm': sm}])
        self.assertEqual([(x['strict'], x['online'], x['now_s']) for x in st], [(1, False, 1236), (0, False, 1236), (1, False, 10)])
        hold = self.twin([{'op': 'est', 'model': model(), 'settings': {'ovpn': {'soft_backoff': [180, 600], 'login_pace': 3, 'login_gap': 0}}, 'sm': sm}])[0]
        self.assertEqual((hold['hold'], hold['pace'], hold['gap']), (180, 3, 0), 'ES-4: the owner\'s values, whatever they are')


class EstimWiring(unittest.TestCase):
    def test_es6_wiring(self):
        py = (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        lu = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        self.assertIn("'bridge_est': ov_estim.estimate(model, self.settings, self.trans_read())", py)
        self.assertIn("st.bridge_est=require('ov_estim').estimate(model,self.settings,self:trans_read())", lu)
        self.assertTrue(os.path.isfile(LIBLUA / 'ov_estim.lua'))


if __name__ == '__main__':
    unittest.main()
