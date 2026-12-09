# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-107 probe (stand MT3000 on -106, 29.11 ~16:53-17:06, `again82 --bridge on` ABORT «not back on WG within 780 s
after walk 1»): walk 1 passed (every WG server tried, the bridge 175 to OpenVPN), the bridge budget was spent (VPN-OWN-255 stable=300),
the walls were lifted and t1 answered on s9 from 6895.9 - yet the LAN stayed on the bridge for 13 min. The module's own probe of t1 lost
a single answer about every minute (VPN-OWN-091 every ~62 s; earlier the same day the LAN PC pinged through the same tunnel with 0/60
lost in those seconds), and every lost probe restarted the tunnel's answer window ok_since: the way back (bridge_confirm 60 s of
unbroken answers) and the return to the primary (return_after 120 s) never completed.
Both twins (Python reference; the Lua twin through ov_driver_bridge82.lua and ov_driver_probe107.lua):
  1  the rule steady_miss (ov_stops; product value 2, the pure controller's own default 0 = the shared cases unchanged): an ISOLATED
     lost probe keeps ok_since - two in a row, more than steady_miss of the last 20 probes or «tx without rx» start it anew; the death
     (fails_needed misses in a row) and the bridge's calm window (bridge_stable) are unchanged; switched off = any miss restarts it;
  2  the router-side probe trace (<ram>/probe-trace.on -> <ram>/probe-trace.log): the cause of the periodic local misses is not provable
     from the code, the stand measures it (see ov_main.ptrace)."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_stops  # noqa: E402
from test_ov_bridge82 import ph, run_lua, run_py, switches  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')
BUDGET = [ph('ALL', True, 30)] + [p for _ in range(3) for p in (ph([], True, 8), ph('ALL', True, 150))]  # three bridges: 3/h spent
T4 = 30 + 3 * 158  # the fourth outage starts here (its bridge is the stable one, VPN-OWN-255)
UP = T4 + 8  # ... and the WireGuard path answers again from here


def every(start, period, mark, end, width=1):
    """{str(t): mark} every `period` s from `start` (width = that many seconds in a row)."""
    return {str(t + i): mark for t in range(start, end, period) for i in range(width)}


def stand(miss, cfg=None, tail=1500):
    """The 4th outage of the WG path with the bridge budget spent, then t1 answers with the lost probes `miss` (product settings + the
    stand's return_primary always / return_after 120)."""
    return {'cfg': 'product', 'cfg_extra': dict({'return_primary': 'always'}, **(cfg or {})), 't1miss': miss,
            'phases': BUDGET + [ph([], True, 8), ph('ALL', True, tail)]}


def walk_end(miss, cfg=None):
    """Every WG server silent long enough for the whole walk behind the bridge (VPN-OWN-159 bridge=end: OpenVPN carries as itself),
    then the WG path answers with the lost probes `miss`: the return policy (always, return_after 120 s) brings the LAN home."""
    return {'cfg': 'product', 'cfg_extra': dict({'return_primary': 'always'}, **(cfg or {})), 't1miss': miss,
            'phases': [ph('ALL', True, 30), ph([], True, 300), ph('ALL', True, 1200)]}


ISO = every(UP + 20, 40, '0', UP + 1500)                       # an isolated lost probe every 40 s (never 60 s unbroken)
ISO.update({k: 'p' for k in every(UP + 7, 62, 'p', UP + 1500) if k not in ISO})  # + VPN-OWN-091 every 62 s (an answer for the controller)
SPECS = {
    'iso': stand(ISO),
    'iso-off': stand(ISO, {'stops': {'master': 'on', 'rules': {'steady_miss': False}}}),
    'iso-zero': stand(ISO, {'steady_miss': 0}),
    'passive': stand(every(UP + 7, 62, 'p', UP + 1500)),
    'lossy': stand(every(UP + 2, 4, '0', UP + 1500)),          # 25 % lost, never two in a row: a really lossy server
    'pairs': stand(every(UP + 20, 40, '0', UP + 1500, 2)),     # two lost in a row every 40 s
    'dead': stand(every(UP + 20, 50, '0', UP + 1500, 3)),      # three in a row every 50 s = dead each time (fails_needed 3)
    'txnorx': stand(every(UP + 20, 40, 'x', UP + 1500)),       # tx without rx: dead at once
    'home-iso': walk_end(every(350, 40, '0', 1530)),
    'home-lossy': walk_end(every(332, 4, '0', 1530)),
}


def backs(r, after=UP):
    """The successful way back / return to t1 after `after`: [(t, code, bridge)]."""
    return [(x[0], x[2], x[3]) for x in switches(r) if x[0] >= after and x[1] == 't1']


class Twins(unittest.TestCase):
    def run_both(self, name):
        r = run_py(SPECS[name])
        if LUA:
            lr = run_lua(SPECS[name])
            self.assertEqual(lr['rows'], json.loads(json.dumps(r['rows'])), name)
            self.assertEqual((lr['carrier'], lr['server'], lr['bridge']), (r['carrier'], r['server'], r['bridge']), name)
        return r


class SteadyMiss(Twins):
    def test_the_rule(self):
        r = ov_stops.rule('steady_miss')
        self.assertEqual((r['value'], r['switchable'], r['safety'], r['kind']), (2, True, False, 'ping'))
        self.assertEqual(ov_stops.lib('steady_miss'), 0)               # the pure controller / the shared cases: any miss restarts
        self.assertEqual(ov_ctl._cfg({})['steady_miss'], 0)
        import ov_main
        self.assertEqual(ov_main.SETTINGS['steady_miss'], 2)           # the product
        self.assertIn('steady_miss', ov_main.CTL_KEYS)
        self.assertIn(('steady_miss', 'steady_miss'), ov_main.STOPS_NOW)

    def test_keeps_table(self):
        on = ov_ctl._cfg({'steady_miss': 2})
        rows = [('1110', False, on, True), ('1100', False, on, False), ('0', False, on, True), ('1010101', False, on, False), ('10101', False, on, True),
                ('1111111101', False, on, True), ('11110', True, on, False), ('1110', False, ov_ctl._cfg({}), False),
                ('1110', False, ov_ctl._cfg({'steady_miss': 2, 'stops': {'rules': {'steady_miss': False}}}), False),
                ('1110', False, ov_ctl._cfg({'steady_miss': 2, 'stops': {'master': 'off'}}), False)]
        for ring, txnorx, cfg, want in rows:
            self.assertEqual(ov_ctl.steady_keeps(ring, txnorx, cfg), want, (ring, txnorx, cfg['steady_miss']))
        if LUA:
            out = run_drv({'op': 'keeps', 'rows': [[a, b, {'steady_miss': c['steady_miss'], 'stops': c['stops']}] for a, b, c, _w in rows]})
            self.assertEqual(out, [w for _a, _b, _c, w in rows])

    def test_isolated_misses_bring_the_lan_back(self):
        # the stand: t1 answers with a lost probe every 40 s (+ VPN-OWN-091 every 62 s) - on 4d19dce75 the LAN stayed on the bridge to the
        # end; now back once the calm window bridge_stable (300 s, the budget is spent) and the last bridge_confirm (60 s) hold
        r = self.run_both('iso')
        budget = [x for x in r['rows'] if C('OWN-BRIDGE-BUDGET') in x[6]]
        self.assertEqual(len(budget), 1, r['rows'])
        b = backs(r)
        self.assertEqual([(x[1], x[2]) for x in b], [(C('OWN-CHANNEL-SWITCH'), 'back')], r['rows'])
        self.assertGreaterEqual(b[0][0] - budget[0][0], ov_ctl._cfg({})['bridge_stable'])
        self.assertLess(b[0][0] - budget[0][0], ov_ctl._cfg({})['bridge_stable'] + 120)
        self.assertEqual((r['carrier'], r['bridge']), ('t1', None))

    def test_the_rule_off_is_the_old_behaviour(self):
        for name in ('iso-off', 'iso-zero'):
            with self.subTest(name=name):
                r = self.run_both(name)
                self.assertEqual(backs(r), [], r['rows'])
                self.assertEqual(r['carrier'], 'v1')

    def test_passive_answers_were_always_answers(self):
        b = backs(self.run_both('passive'))
        self.assertEqual([x[2] for x in b], ['back'])

    def test_a_lossy_or_dead_server_never_gets_the_lan(self):
        # 25 % lost (never two in a row), two in a row every 40 s, dead every 50 s, tx without rx every 40 s: the LAN stays on the bridge
        for name in ('lossy', 'pairs', 'dead', 'txnorx'):
            with self.subTest(name=name):
                r = self.run_both(name)
                self.assertEqual(backs(r), [], r['rows'])
                self.assertEqual(r['carrier'], 'v1')

    def test_the_return_to_the_primary_after_the_walk_end(self):
        # the bridge ended (VPN-OWN-159 bridge=end), OpenVPN carries as itself; the return policy (always, return_after 120 s) brings the
        # LAN home although t1 loses a probe every 40 s - never onto a lossy one
        r = self.run_both('home-iso')
        ends = [x for x in r['rows'] if any(e.startswith(C('OWN-WALK-DONE')) and e.endswith('/end') for e in x[6])]
        self.assertTrue(ends, r['rows'])
        b = backs(r, ends[0][0])
        self.assertTrue(b and b[0][1] == C('OWN-RETURN-PRIMARY'), r['rows'])
        self.assertEqual(r['carrier'], 't1')
        lossy = self.run_both('home-lossy')
        self.assertEqual(backs(lossy, 330), [], lossy['rows'])
        self.assertEqual(lossy['carrier'], 'v1')


PING_OK = ('PING 1.1.1.1 (1.1.1.1): 56 data bytes\n64 bytes from 1.1.1.1: seq=0 ttl=57 time=30.100 ms\n\n--- 1.1.1.1 ping statistics ---\n'
           '1 packets transmitted, 1 packets received, 0% packet loss\nround-trip min/avg/max = 30.100/30.100/30.100 ms\nrc=0\n')
PING_LOST = ('PING 9.9.9.9 (9.9.9.9): 56 data bytes\n\n--- 9.9.9.9 ping statistics ---\n'
             '1 packets transmitted, 0 packets received, 100% packet loss\nrc=1\n')
PING_UNREACH = 'ping: sendto: Network unreachable\nrc=1\n'
PROBE_ROWS = [
    ['t1', 'ovw1', 1, 1003.4, [['1.1.1.1', 0, 30.1, None], ['9.9.9.9', 1, None, None]], {'ok': True, 'hs_age': 12.34}, None, True],
    ['t1', 'ovw1', 1, 1002.0, [['1.1.1.1', 1, None, None], ['9.9.9.9', 1, None, 'ping: sendto: Network unreachable']],
     {'ok': True, 'passive': True, 'hs_age': 74.7}, True, True],
    ['t2', 'ovw2', 2, 2001.9, [], {'ok': False, 'txnorx': True}, False, False],
    ['t3', 'ovw3', 1, 0, None, None, None, None]]
PROBE_WANT = [
    'probe t1 dev=ovw1 tmo=1 ms=1003 1.1.1.1=0/30.1 9.9.9.9=1/- ok=1 passive=0 txnorx=0 win=- rxg=1 hs=12.3',
    'probe t1 dev=ovw1 tmo=1 ms=1002 1.1.1.1=1/- 9.9.9.9=1/-/ping:_sendto:_Network_unreachable ok=1 passive=1 txnorx=0 win=1 rxg=1 hs=74.7',
    'probe t2 dev=ovw2 tmo=2 ms=2001 ok=0 passive=0 txnorx=1 win=0 rxg=0 hs=-',
    'probe t3 dev=ovw3 tmo=1 ms=0 ok=0 passive=0 txnorx=0 win=- rxg=- hs=-']
LOOP_ROWS = [[100.0, {'set': 100.01, 'glw': 101.5, 'sync': 101.5, 'tick': 102.75}, 102.8], [7.0, {'set': 7.002}, 7.5]]
LOOP_WANT = ['loop set=10 glw=1490 sync=0 tick=1250 rest=50 all=2800', 'loop set=2 glw=- sync=- tick=- rest=498 all=500']


def body(text):
    """The trace lines without their uptime stamp."""
    return [ln.split(' ', 1)[1] for ln in (text or '').splitlines()]


class Trace(unittest.TestCase):
    """a12-107 probe: the router-side probe trace (the cause of the periodic local misses is measured on the stand, not guessed)."""

    def test_lines(self):
        import ov_health
        import ov_main
        self.assertEqual([ov_health.trace_probe(*r) for r in PROBE_ROWS], PROBE_WANT)
        self.assertEqual([ov_main.ptrace_loop(*r) for r in LOOP_ROWS], LOOP_WANT)
        if LUA:
            out = run_drv({'op': 'lines', 'probe': PROBE_ROWS, 'loop': LOOP_ROWS})
            self.assertEqual((out['probe'], out['loop']), (PROBE_WANT, LOOP_WANT))

    def case(self, **kw):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
        os.makedirs(conf)
        os.makedirs(ram)
        return dict({'op': 'app', 'conf': conf, 'ram': ram, 'max': 120, 'n': 12,
                     'answers': {'1.1.1.1': PING_OK, '9.9.9.9': PING_LOST, '8.8.8.8': PING_UNREACH},
                     'route': '1.1.1.1 dev ovw2 src 10.5.0.2 uid 0 \n    cache \n',
                     'items': [['t1', 'ovw1', 1, ['1.1.1.1', '9.9.9.9']], ['t2', 'ovw2', 1, ['8.8.8.8', '9.9.9.9']]]}, **kw)

    def run_py_app(self, case):
        import re
        import ov_main
        app = ov_main.App(case['conf'], case['ram'], out=lambda *_a: None)
        runs = []

        def run(argv, stdin=None, timeout=None, **_k):
            runs.append(' '.join(argv))
            if argv[0] == 'sh':
                for _dev, tg, f in re.findall(r'-I (\S+) (\S+) >(\S+) 2>&1', argv[2]):
                    with open(f, 'w') as fh:
                        fh.write(case['answers'][tg])
            if argv[0] == 'ip':
                return 0, case['route'], ''
            return 0, '', ''
        app.ctx.run = run
        out = {'off': app.ptrace_on()}
        open(os.path.join(case['ram'], app.PTRACE_FLAG), 'w').close()
        out['on'] = app.ptrace_on()
        got = app.probe_many([tuple(x) for x in case['items']])
        out['got'] = {k: {'ok': v['ok'], 'rtt': v['rtt']} for k, v in got.items()}
        out['ptp'] = app._ptp
        app.ptrace_miss('t2', 'ovw2', ['1.1.1.1', '9.9.9.9'])
        app.PTRACE_MAX = case['max']
        for i in range(1, case['n'] + 1):
            app.ptrace('line %d' % i)

        def rd(p):
            try:
                with open(p) as f:
                    return f.read()
            except OSError:
                return None
        log = os.path.join(case['ram'], app.PTRACE_LOG)
        out['log'], out['old'] = rd(log), rd(log + '.1')
        os.remove(os.path.join(case['ram'], app.PTRACE_FLAG))
        out['off2'] = app.ptrace_on()
        out['log2'], out['old2'] = rd(log), rd(log + '.1')
        out['runs'] = runs
        return out

    def check(self, out):
        self.assertEqual((out['off'], out['on'], out['off2'], out['log2'], out['old2']), (False, True, False, None, None))
        self.assertEqual(out['got'], {'t1': {'ok': True, 'rtt': 30.1}, 't2': {'ok': False, 'rtt': None}})
        self.assertEqual(out['ptp'], {'t1': [['1.1.1.1', 0, 30.1, None], ['9.9.9.9', 1, None, None]],
                                      't2': [['8.8.8.8', 1, None, 'ping: sendto: Network unreachable'], ['9.9.9.9', 1, None, None]]})
        both = body(out['old']) + body(out['log'])
        self.assertEqual(both[-1], 'line 12')  # rotated (one older copy): the newest lines are kept
        self.assertTrue(out['old'])
        self.assertLessEqual(len(out['log']), 120 + 40)
        self.assertIn('ip -4 route get 1.1.1.1 oif ovw2', out['runs'])

    def test_app(self):
        self.check(self.run_py_app(self.case()))
        if LUA:
            self.check(run_drv(self.case()))

    def test_miss_line(self):
        lines = body(self.run_py_app(self.case(max=262144, n=0))['log'])
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith('miss t2 route=1.1.1.1_dev_ovw2_src_10.5.0.2_uid_0 load='), lines)
        if LUA:
            lo = body(run_drv(self.case(max=262144, n=0))['log'])
            self.assertEqual([x.split(' load=')[0] for x in lo], [x.split(' load=')[0] for x in lines])


def run_drv(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_probe107.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'), timeout=60)
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-1500:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


if __name__ == '__main__':
    unittest.main()
