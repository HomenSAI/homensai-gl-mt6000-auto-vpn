# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-110 (analogs research 107, the owner's choice 29.11 / into -110 on 30.11: ideas 1, 2, 4, 7). Both twins (Python
reference; the Lua twin through ov_driver_a110.lua and the product's telegram.lua):
  1  quality thresholds with a gap (mwan3track check_quality / dpinger): fail loss 40 % / latency 1000 ms, recover 10 % / 500 ms over the
     probe window, q_min probes before a verdict; degraded (VPN-OWN-520) / recovered (521); the dead verdict (fails_needed misses in a
     row) is unchanged by the defaults; with q_switch 1 a carrier bad for q_hold s gives ONE failure signal (522) per episode; k of the
     probe targets (probe_need, 1 = as before);
  2  the throughput probe (Martineau curlrate): curl bound to OUR WireGuard device only (never a WAN device), one tunnel at a time, every
     tput_every s, a confirmed slow result (two in a row on one server, 30 s apart) = ONE failure signal (523) into the same golden-rule
     machinery (decide's dead verdict), an «unknown» result (the test address is to blame, 524) and a «busy» tunnel never; the hourly
     signal budget (signal_max, 525 when held);
  4  the lane table keeps its blackhole default (the routing second line of defence besides the nft kill switch: a lane never falls
     through to main / the WAN) while its tunnel is down, and after it comes back; a lane removed loses its rule before its blackhole;
  7  the Telegram alert limiter: at most tg_max_hour notices per hour, a repeat of a kind folded with its count, ONE summary (526) once the
     hour is over, the safety kinds never held.
Critic -110: H-1 the probe's own process `tput-fetch`: the test address's name through the SAME tunnel (DoH, ov_news.doh_argv), never the
router's resolver, curl pinned (--resolve, -4, `if!<dev>`); no address / curl 6, 7, 35, 60 = unknown, never slow; H-3 the hold raised
again / ended never held; M-3 a held slow signal has its own Telegram kind; M-4 a spare tunnel's quality notice = the journal only."""
import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
VPN = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-vpn'
ERRDB = str(HERE.parent.parent / 'files' / 'www' / 'luci-static' / 'resources' / 'homensai-vpn' / 'errdb.txt')
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(VPN))
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_health  # noqa: E402
import ov_main  # noqa: E402
import ov_model  # noqa: E402
import ov_plan  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')
CASES = json.loads((HERE / 'ov_cases_f3.json').read_text(encoding='utf-8'))
MODEL = CASES['lane_model']  # pair c1 (t1 ovw1 s1/s2, t2 ovw2 s3) + lane c2 'video' (t3 ovw3, table 5202)
LANE_TABLE = 5202


def run_drv(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_a110.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'), timeout=120)
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-2000:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


def norm(v):
    """JSON-alike for the twin comparison: an empty container is None (cjson cannot tell {} from []), None dropped from objects, tuples
    as lists."""
    if isinstance(v, dict):
        out = {k: norm(x) for k, x in v.items()}
        out = {k: x for k, x in out.items() if x is not None}
        return out or None
    if isinstance(v, (list, tuple)):
        return [norm(x) for x in v] or None
    return v


def lua_only(fn):
    return unittest.skipUnless(LUA, 'lua5.1 not installed (run router/ownvpn/run_tests.sh)')(fn)


# 1 quality -----------------------------------------------------------------------------------------------------------------------------
def qseq(pattern, rtt=40, sid='s1', start=1000, dead=(), carrier=True):
    """pattern: '1' answered, '0' lost; rtt a number or a list per probe -> rows [tid, sid, ok, rtt, now, dead, carrier]."""
    rows = []
    for i, ch in enumerate(pattern):
        r = rtt[i] if isinstance(rtt, list) else rtt
        rows.append(['t1', sid if not callable(sid) else sid(i), ch == '1', r if ch == '1' else None, start + i, i in dead, carrier])
    return rows


def run_quality(rows, cfg=None):
    q, out = {}, []
    for r in rows:
        q, o = ov_health.quality(q, r[0], r[1], r[2], r[3], r[4], cfg, r[5], r[6])
        out.append(o)
    return out


QCASES = {
    'good': (qseq('1' * 30), None),
    # 10 answers, then every second probe lost: the loss climbs to 40 % (degraded), stays between the thresholds, then answers bring it
    # down to 10 % only after enough clean probes (the gap: no recovered at 35 %, 20 %)
    'lossy': (qseq('1' * 10 + '10' * 10 + '1' * 25), None),
    'slow': (qseq('1' * 40, [100] * 10 + [1500] * 10 + [700] * 12 + [100] * 8), None),
    'few': (qseq('0001' * 2), None),                                    # below q_min: no verdict at all
    'dead-resets': (qseq('1' * 10 + '0' * 12 + '1' * 15, dead=range(12, 22)), None),
    'server-change': (qseq('1' * 10 + '10' * 6 + '1' * 4, sid=lambda i: 's1' if i < 18 else 's2'), None),
    'switch': (qseq('1' * 10 + '10' * 30), {'q_switch': 1, 'q_hold': 5}),
    'switch-reserve': (qseq('1' * 10 + '10' * 30, carrier=False), {'q_switch': 1, 'q_hold': 5}),
    'switch-off': (qseq('1' * 10 + '10' * 30), {'q_switch': 0, 'q_hold': 5}),
    'gap-forced': (qseq('1' * 10 + '10' * 10 + '1' * 25), {'q_fail_loss': 30, 'q_rec_loss': 50}),  # rec >= fail: the gap is kept
}


class Quality(unittest.TestCase):
    def evs(self, name):
        rows, cfg = QCASES[name]
        return [(i, o['ev']) for i, o in enumerate(run_quality(rows, cfg)) if o['ev']]

    def test_defaults(self):
        self.assertEqual(ov_health.QDEF, {'q_fail_loss': 40, 'q_fail_rtt': 1000, 'q_rec_loss': 10, 'q_rec_rtt': 500, 'q_min': 10,
                                          'q_switch': 0, 'q_hold': 60, 'window': 20})
        for k, v in ov_health.QDEF.items():
            if k != 'window':
                self.assertEqual(ov_main.SETTINGS[k], v, k)
        self.assertEqual(ov_main.SETTINGS['probe_need'], 1)  # k of the targets: one, as before

    def test_good_tunnel_says_nothing(self):
        self.assertEqual(self.evs('good'), [])

    def test_loss_hysteresis(self):
        out = run_quality(*QCASES['lossy'])
        ev = self.evs('lossy')
        self.assertEqual([e for _i, e in ev], ['degraded', 'recovered'])
        self.assertEqual(out[ev[0][0]]['loss'], 40)          # the fail threshold
        self.assertLessEqual(out[ev[1][0]]['loss'], 10)      # back only at the recover threshold
        self.assertTrue(any(10 < o['loss'] < 40 for o in out[ev[0][0]:ev[1][0]]))  # in the gap: no event
        self.assertFalse(any(o['force'] for o in out))       # q_switch off (the default): never a signal

    def test_latency_hysteresis(self):
        ev = self.evs('slow')
        self.assertEqual([e for _i, e in ev], ['degraded', 'recovered'])
        out = run_quality(*QCASES['slow'])
        self.assertGreaterEqual(out[ev[0][0]]['rtt'], 1000)
        self.assertLessEqual(out[ev[1][0]]['rtt'], 500)
        self.assertGreater(ev[1][0], 32)                     # 700 ms (between the thresholds) never recovers it

    def test_no_verdict_below_q_min(self):
        self.assertEqual(self.evs('few'), [])

    def test_dead_is_the_old_path(self):
        # the dead verdict starts the window anew and says nothing: the dead codes speak (fails_needed unchanged)
        out = run_quality(*QCASES['dead-resets'])
        self.assertEqual([o['ev'] for o in out[10:22]], [None] * 12)
        self.assertEqual(self.evs('dead-resets'), [])
        self.assertEqual(out[22]['n'], 1)

    def test_server_change_starts_a_new_window(self):
        out = run_quality(*QCASES['server-change'])
        self.assertEqual(out[18]['n'], 1)

    def test_switch_signal_once_per_episode(self):
        out = run_quality(*QCASES['switch'])
        forced = [i for i, o in enumerate(out) if o['force']]
        deg = [i for i, o in enumerate(out) if o['ev'] == 'degraded']
        self.assertEqual(len(forced), 1)
        self.assertEqual(forced[0] - deg[0], 5)              # q_hold s after the degraded verdict
        self.assertEqual([i for i, o in enumerate(run_quality(*QCASES['switch-reserve'])) if o['force']], [])  # never a reserve
        self.assertEqual([i for i, o in enumerate(run_quality(*QCASES['switch-off'])) if o['force']], [])

    def test_the_gap_is_kept(self):
        c = ov_health._qcfg({'q_fail_loss': 30, 'q_rec_loss': 50, 'q_fail_rtt': 400, 'q_rec_rtt': 900})
        self.assertEqual((c['q_rec_loss'], c['q_rec_rtt']), (29, 399))
        self.assertEqual([e for _i, e in self.evs('gap-forced')], ['degraded', 'recovered'])

    @lua_only
    def test_lua_twin(self):
        for name, (rows, cfg) in sorted(QCASES.items()):
            with self.subTest(name=name):
                lua = run_drv({'op': 'quality', 'rows': [[r[0], r[1], r[2], r[3], r[4], r[5], r[6]] for r in rows], 'cfg': cfg or {}})
                self.assertEqual(norm(lua), norm(run_quality(rows, cfg)))


# 1+2 the failure signal inside decide (the SAME machinery) -----------------------------------------------------------------------------
CFG = dict(CASES['ctl'][0]['cfg'], fails_needed=2)
LCFG = {'video': dict(CASES['ctl'][0]['lcfg']['video'], character='stable')}


def ok(*tids):
    return {t: {'ok': True, 'rtt': 40.0} for t in tids}


def ticks_for(fail_t1):
    """Five calm ticks, then t1 fails at 1005 (fail_t1 = the probe of t1 at that tick)."""
    out = [{'now': 1000 + i, 'probes': ok('t1', 't2', 't3'), 'wan': True} for i in range(5)]
    for i, p in enumerate(fail_t1):
        pr = ok('t2', 't3')
        pr['t1'] = p
        out.append({'now': 1005 + i, 'probes': pr, 'wan': True})
    return out


def run_decide(ticks, model=MODEL, cfg=CFG, lcfg=LCFG):
    st, out = {}, []
    for tk in ticks:
        act, st = ov_ctl.decide(model, st, copy.deepcopy(tk['probes']), tk['now'], cfg, tk['wan'])
        la, st = ov_ctl.decide_lanes(model, st, copy.deepcopy(tk['probes']), tk['now'], cfg, lcfg, tk['wan'])
        out.append([act['do'], act['code'], act.get('tunnel') or False, act.get('server') or False,
                    [[d['tunnel'], d['code']] for d in act.get('dead_now') or []], la['do'], la.get('tunnel') or False,
                    la.get('server') or False])
    return out


DEAD = {'ok': False, 'rtt': None}
# a12-110 golden3 H-2 (critic CRITIC-110-INTEG): the signal marks a WORKING probe (ok stays True) - a server change, never a dead verdict
SLOW = {'ok': True, 'rtt': 40.0, 'force': 'OWN-TUNNEL-SLOW'}
QBAD = {'ok': True, 'rtt': 40.0, 'force': 'OWN-QUALITY-FAIL'}
DECIDE = {
    'dead': ticks_for([DEAD, DEAD]),                         # the old path: fails_needed (2) misses in a row
    'slow': ticks_for([SLOW, {'ok': True, 'rtt': 40.0}]),    # the signal: a server change of the working carrier, no verdict
    'quality': ticks_for([QBAD]),
    'failed-forced': ticks_for([{'ok': False, 'rtt': None, 'force': 'OWN-TUNNEL-SLOW'}]),  # a FAILED probe with a key = one plain miss
    'bad-key': ticks_for([{'ok': True, 'rtt': 40.0, 'force': 'OWN-NONSENSE'}]),        # an unknown key = nothing
    'lane-stable': [{'now': 1000 + i, 'probes': ok('t1', 't2', 't3'), 'wan': True} for i in range(5)]
    + [{'now': 1005, 'probes': dict(ok('t1', 't2'), t3=SLOW), 'wan': True}],
    'lane-plain': [{'now': 1000 + i, 'probes': ok('t1', 't2', 't3'), 'wan': True} for i in range(5)]
    + [{'now': 1005 + i, 'probes': dict(ok('t1', 't2'), t3=DEAD), 'wan': True} for i in range(3)],
}


class Signal(unittest.TestCase):
    def test_slow_is_a_server_change_of_the_working_carrier(self):
        """golden3 H-2: the signal = the carrier's normal server change to the next live server of the same protocol (s2), never a dead
        verdict (no dead_now, never all_dead), and the next tick (an ordinary answer) does nothing more"""
        slow, qual = run_decide(DECIDE['slow']), run_decide(DECIDE['quality'])
        for out in (slow, qual):
            self.assertEqual(out[5][:5], ['server', C('OWN-SERVER-CHANGE'), 't1', 's2', []])
        self.assertEqual(slow[6][:5], ['none', C('OWN-PLAN-NOOP'), False, False, []])

    def test_the_signal_never_bridges_nor_says_all_dead(self):
        st = {}
        for cfg in (dict(CFG, bridge='on'), dict(CFG, bridge='off')):
            for tk in DECIDE['slow'][:6]:
                act, st = ov_ctl.decide(MODEL, st, copy.deepcopy(tk['probes']), tk['now'], cfg, tk['wan'])
            self.assertEqual((act['do'], act['tunnel'], act['server'], act['all_dead'], act.get('bridge')), ('server', 't1', 's2', False, None))
            self.assertIn('s1', st['failed_at']['t1'])       # the slow server is a failed one for the walk memory (no return to it)
            self.assertIsNone(st.get('dead_since'))
            self.assertEqual(st['fails'].get('t1'), 0)
            st = {}

    def test_nothing_to_change_to_is_no_action(self):
        m = copy.deepcopy(MODEL)
        m['tunnels'][0]['servers'] = ['s1']   # t1 has no other server
        out = run_decide(DECIDE['slow'], model=m)
        self.assertEqual(out[5][:5], ['none', C('OWN-PLAN-NOOP'), False, False, []])
        self.assertIsNone(ov_ctl.signal_target(m, {}, 't1', 1005, CFG))
        self.assertEqual(ov_ctl.signal_target(MODEL, {}, 't1', 1005, CFG), 's2')

    def test_no_signal_no_change(self):
        self.assertEqual([x[4] for x in run_decide(DECIDE['failed-forced'])], [[]] * 6)  # one miss < fails_needed: no verdict
        self.assertEqual([x[0] for x in run_decide(DECIDE['failed-forced'])], ['none'] * 6)
        self.assertEqual([x[0] for x in run_decide(DECIDE['bad-key'])], ['none'] * 6)

    def test_a_lane_too(self):
        # a lane's signal is its own server change (t3: s4 -> s5), whatever its character; a dead lane walks as before
        self.assertEqual(run_decide(DECIDE['lane-stable'])[5][5:], ['server', 't3', 's5'])
        self.assertEqual(run_decide(DECIDE['lane-stable'])[5][0], 'none')

    @lua_only
    def test_lua_twin(self):
        for name, ticks in sorted(DECIDE.items()):
            with self.subTest(name=name):
                lua = run_drv({'op': 'decide', 'model': MODEL, 'cfg': CFG, 'lcfg': LCFG, 'ticks': ticks})
                self.assertEqual(norm(lua), norm(run_decide(ticks)))


# 2 throughput (pure) -------------------------------------------------------------------------------------------------------------------
PARSE = ['200 262144 2.000000 0.300000 rc=0', '200 262144.000 1.5 0.2\n rc=0', '000 0 15.001 0.000 rc=28', ' rc=127', '', 0,
         'garbage rc=x', '200 1000 0.1 0.05 rc=0']
RES_OK = {'rc': 0, 'http': 200, 'bytes': 262144, 'ms': 2000, 'st': 300}
JUDGE = [
    [RES_OK, None, None],                                                       # 262144 B in 1.7 s from the first byte: 150 KB/s
    [{'rc': 0, 'http': 200, 'bytes': 262144, 'ms': 9000, 'st': 1000}, None, None],   # 32 KB/s: slow
    [{'rc': 0, 'http': 200, 'bytes': 262144, 'ms': 9000, 'st': 1000}, None, 9 * 64 * 1024 + 1],  # the LAN's own traffic passes: busy
    [{'rc': 28, 'http': 0, 'bytes': 1000, 'ms': 15000, 'st': 0}, None, None],        # the timeout with almost nothing: slow
    [{'rc': 28, 'http': 200, 'bytes': 4000000, 'ms': 15000, 'st': 100}, None, None],  # a fast download too big for the time: unknown
    [{'rc': 7, 'http': 0, 'bytes': 0, 'ms': 3000, 'st': 0}, None, None],             # critic -110 H-1: no connection = unknown (the address)
    [{'rc': 6, 'http': 0, 'bytes': 0, 'ms': 10, 'st': 0}, None, None],               # no name: unknown (the address, not the tunnel)
    [{'rc': 0, 'http': 404, 'bytes': 300, 'ms': 300, 'st': 200}, None, None],       # HTTP error: unknown
    [{'rc': 0, 'http': 200, 'bytes': 1000, 'ms': 300, 'st': 200}, None, None],      # a tiny answer: unknown
    [{'rc': 127}, None, None],                                                     # no curl: unknown
    [None, None, None],
    [{'rc': 0, 'http': 200, 'bytes': 262144, 'ms': 9000, 'st': 1000}, {'tput_rate': 16}, None],  # the threshold is a setting
    [{'rc': 35, 'http': 0, 'bytes': 0, 'ms': 900, 'st': 0}, None, None],             # critic -110 H-1: TLS = unknown
    [{'rc': 60, 'http': 0, 'bytes': 0, 'ms': 900, 'st': 0}, None, None],             # the certificate = unknown
    [{'rc': 6}, None, None],                                                       # no address through the tunnel (cmd_tput_fetch)
    [{'rc': 56, 'http': 200, 'bytes': 2000, 'ms': 15000, 'st': 100}, None, None],    # the transfer itself broke: slow
]
CANDS = [['t1', 's1', 'ovw1'], ['t3', 's4', 'ovw3']]
DUE = [
    [{}, 1000, {}, CANDS],                                       # first: t1
    [{'last': 1000, 'rr': 't1'}, 1500, {}, CANDS],               # within tput_every (900 s): nothing
    [{'last': 1000, 'rr': 't1'}, 1900, {}, CANDS],               # round robin: t3
    [{'last': 1000, 'rr': 't3'}, 1900, {}, CANDS],               # ... and back to t1
    [{'last': 1000, 'rr': 't1', 'run': {'tid': 't1'}}, 9000, {}, CANDS],  # one probe at a time
    [{'last': 1000, 'conf': ['t3', 's4', 1010, 1]}, 1030, {}, CANDS],     # a confirmation waits 30 s
    [{'last': 1000, 'conf': ['t3', 's4', 1010, 1]}, 1040, {}, CANDS],     # ... then the same tunnel and server again
    [{'last': 1000, 'conf': ['t3', 's9', 1010, 1]}, 1040, {}, CANDS],     # the server changed: the normal period
    [{}, 1000, {'tput_rate': 0}, CANDS],                         # 0 = off
    [{}, 1000, {}, []],                                          # no carrier answered: nothing
]
SLOW_V, OK_V, UNK_V = {'v': 'slow', 'rate': 3, 'why': 'rate'}, {'v': 'ok', 'rate': 99, 'why': 'rate'}, {'v': 'unknown', 'why': 'rc6'}
AFTER = [
    [{'last': 1000, 'run': {'tid': 't1'}}, ['t1', 's1', 'ovw1'], SLOW_V, 1001],              # the first slow: a confirmation
    [{'conf': ['t1', 's1', 1001, 1]}, ['t1', 's1', 'ovw1'], SLOW_V, 1032],                   # the second: confirmed
    [{'conf': ['t1', 's1', 1001, 1]}, ['t1', 's2', 'ovw1'], SLOW_V, 1032],                   # another server: starts anew
    [{'conf': ['t1', 's1', 1001, 1]}, ['t1', 's1', 'ovw1'], OK_V, 1032],                     # ok ends it
    [{'conf': ['t1', 's1', 1001, 1]}, ['t1', 's1', 'ovw1'], UNK_V, 1032],                    # unknown ends it too
]
SIG = [[[], 1000, 2], [[1000], 1001, 2], [[1000, 1001], 1002, 2], [[1000, 1001], 4601, 2], [[], 1000, 0]]


class Throughput(unittest.TestCase):
    def pure(self):
        return {'parse': [ov_health.tput_parse(t) or False for t in PARSE],
                'judge': [ov_health.tput_judge(*r) for r in JUDGE],
                'due': [ov_health.tput_due(*r) or False for r in DUE],
                'after': [list(ov_health.tput_after(*r)) for r in AFTER],
                'sig': [list(ov_health.signal_take(*r)) for r in SIG]}

    def test_parse(self):
        p = self.pure()['parse']
        self.assertEqual(p[0], {'rc': 0, 'http': 200, 'bytes': 262144, 'ms': 2000, 'st': 300})
        self.assertEqual(p[1]['bytes'], 262144)
        self.assertEqual(p[2], {'rc': 28, 'http': 0, 'bytes': 0, 'ms': 15001, 'st': 0})
        self.assertEqual(p[3], {'rc': 127})
        self.assertEqual(p[4:7], [False, False, False])

    def test_judge(self):
        self.assertEqual([j['v'] for j in self.pure()['judge']],
                         ['ok', 'slow', 'busy', 'slow', 'unknown', 'unknown', 'unknown', 'unknown', 'unknown', 'unknown', 'unknown', 'ok',
                          'unknown', 'unknown', 'unknown', 'slow'])
        self.assertEqual(self.pure()['judge'][0]['rate'], 150)

    def test_due_one_at_a_time(self):
        d = self.pure()['due']
        self.assertEqual(d, [CANDS[0], False, CANDS[1], CANDS[0], False, False, CANDS[1], False, False, False])

    def test_confirmation(self):
        a = self.pure()['after']
        self.assertEqual(a[0], [{'last': 1000, 'run': None, 'conf': ['t1', 's1', 1001, 1]}, False])
        self.assertEqual(a[1], [{'conf': None, 'run': None}, True])
        self.assertEqual(a[2][1], False)
        self.assertEqual((a[3][1], a[3][0]['conf'], a[4][1], a[4][0]['conf']), (False, None, False, None))

    def test_signal_budget(self):
        self.assertEqual(self.pure()['sig'], [[[1000], True], [[1000, 1001], True], [[1000, 1001], False], [[4601], True], [[], False]])

    @lua_only
    def test_lua_twin(self):
        lua = run_drv({'op': 'tput', 'parse': PARSE, 'judge': JUDGE, 'due': DUE, 'after': AFTER, 'sig': SIG})
        self.assertEqual(norm(lua), norm(self.pure()))


# 1+2 the daemon step (App.analog_step: the curl argv, the confirmation, the signal, the budget) ------------------------------------------
SLOW_LINE = '200 262144 9.000 1.000 rc=0'
FAST_LINE = '200 262144 2.000 0.300 rc=0'
ALL_OK = {'t1': {'ok': True, 'rtt': 40.0}, 't2': {'ok': True, 'rtt': 41.0}, 't3': {'ok': True, 'rtt': 42.0}}
STEPS = [
    {'now': 1000, 'probes': ALL_OK},                                     # the first probe starts on t1 (ovw1)
    {'now': 1001, 'probes': ALL_OK, 'result': SLOW_LINE},                # slow (first)
    {'now': 1015, 'probes': ALL_OK},                                     # the confirmation waits 30 s
    {'now': 1031, 'probes': ALL_OK},                                     # ... re-probe of t1 on s1
    {'now': 1032, 'probes': ALL_OK, 'result': SLOW_LINE},                # confirmed: the signal (523, signal=yes) -> t1 forced
    {'now': 1931, 'probes': ALL_OK},                                     # the next period: t3 (round robin)
    {'now': 1932, 'probes': ALL_OK, 'result': FAST_LINE},                # ok: nothing
    {'now': 2831, 'probes': ALL_OK},                                     # t1 again
    {'now': 2832, 'probes': ALL_OK, 'result': SLOW_LINE, 'rx': ['ovw1', 999999999]},  # slow, but the LAN's traffic passes: busy
    {'now': 3731, 'probes': ALL_OK},                                     # t3
    {'now': 3732, 'probes': ALL_OK, 'result': '000 0 0.01 0.00 rc=6'},   # unknown: 524 once an hour
]


def run_analog(steps, settings=None, model=MODEL, idpub=None):
    with tempfile.TemporaryDirectory() as d:
        conf, ram, root = os.path.join(d, 'conf'), os.path.join(d, 'ram'), os.path.join(d, 'root')
        for x in (conf, ram):
            os.makedirs(x)
        for dev in ('ovw1', 'ovw2', 'ovw3'):
            os.makedirs(os.path.join(root, 'sys/class/net', dev, 'statistics'))
            with open(os.path.join(root, 'sys/class/net', dev, 'statistics/rx_bytes'), 'w') as f:
                f.write('1000\n')
        case = {'conf': conf, 'ram': ram, 'root': root, 'model': model, 'steps': steps, 'settings': settings or {}}
        if idpub is not None:
            case['idpub'] = idpub  # a13-148: the identities' public keys as App.idpub caches them (no `wg pubkey` in the test)
        py = _rams(_analog_py(case), ram)
        lua = None
        if LUA:
            for dev in ('ovw1', 'ovw2', 'ovw3'):
                with open(os.path.join(root, 'sys/class/net', dev, 'statistics/rx_bytes'), 'w') as f:
                    f.write('1000\n')
            case['ram'] = os.path.join(d, 'ram2')
            os.makedirs(case['ram'])
            lua = _rams(run_drv(dict(case, op='analog')), case['ram'])
        return py, lua


def _rams(steps, ram):
    """The RAM directory of a twin in its curl lines -> <ram> (each twin runs in its own directory)."""
    for s in steps:
        s['runs'] = [r.replace(ram, '<ram>') for r in s['runs']]
    return steps


def _analog_py(case):
    app = ov_main.App(case['conf'], case['ram'], out=lambda line: None)
    app.root = case['root']
    app.settings.update(case['settings'])
    if case.get('idpub') is not None:
        app._idpub = case['idpub']
    said, runs = [], []
    real = app.say

    def say(code, fields=()):
        said.append([code, [[f[0], f[1]] if f[1] is not None else [f[0]] for f in fields]])
        return real(code, fields)
    app.say = say

    def run(argv, stdin=None, timeout=None, max_out=None):
        runs.append(' '.join(argv))
        return 0, '', ''
    app.ctx.run = run
    out = []
    for s in case['steps']:
        del said[:], runs[:]
        if s.get('result'):
            with open(app.r('tput.out'), 'w') as f:
                f.write(s['result'])
        if s.get('rx'):
            with open(os.path.join(case['root'], 'sys/class/net', s['rx'][0], 'statistics/rx_bytes'), 'w') as f:
                f.write('%d\n' % s['rx'][1])
        hf = ov_main.ov_exec.read_json(app.r('a110-hf.json'))
        hf = hf if isinstance(hf, dict) else {}
        probes = app.analog_step(case['model'], copy.deepcopy(s['probes']), s.get('st') or {'fails': {}, 'pending': {}}, s['now'], hf)
        ov_main.ov_exec.write_json(app.r('a110-hf.json'), hf, sync=False)
        sp = os.path.join(case['root'], 'tput-spawned.json')
        spawn = ov_main.ov_exec.read_json(sp)
        if os.path.exists(sp):
            os.remove(sp)
        out.append({'probes': probes, 'said': list(said), 'runs': list(runs), 'tp': hf.get('tp'), 'spawn': spawn[-2:] if spawn else None})
    return json.loads(json.dumps(out))


def codes_of(step):
    # a13-146: the lane model's pair t1 and lane t3 run on one identity (i1) - its daily note VPN-OWN-715 has its own test (test_shared_key_note)
    return [x[0] for x in step['said'] if x[0] != C('OWN-SHARED-KEY')]


class Daemon(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.py, cls.lua = run_analog(STEPS, {'tput_rate': 64})  # golden3: the throughput probe is off by default - switched on here

    def test_curl_only_through_our_tunnel(self):
        # critic -110 H-1: the tick starts the probe's own process (the name through the tunnel there), never curl with the router's
        # DNS, and never through ctx.run (the argv guard refused the old `sh -c` line with quotes: the probe never ran)
        self.assertEqual([s['runs'] for s in self.py], [[]] * len(self.py))
        self.assertEqual([s['spawn'] for s in self.py], [['tput-fetch', 'ovw1'], None, None, ['tput-fetch', 'ovw1'], None,
                                                         ['tput-fetch', 'ovw3'], None, ['tput-fetch', 'ovw1'], None, ['tput-fetch', 'ovw3'], None])

    def test_a_failed_start_waits_the_period(self):
        steps = [{'now': 1000, 'probes': ALL_OK}, {'now': 1001, 'probes': ALL_OK}]
        with mock.patch.object(ov_main.App, 'tput_start', return_value=False):
            py, _ = run_analog(steps, {'tput_rate': 64})  # integ -110: golden3 made the probe off by default - switched on here
        self.assertEqual([s['tp'].get('last') for s in py], [1000, 1000], 'never a new start every tick')
        self.assertIsNone(py[0]['tp'].get('run'))

    def test_confirmed_slow_is_one_signal(self):
        self.assertEqual(codes_of(self.py[1]), [])
        self.assertEqual(self.py[1]['probes'], ALL_OK)                         # a first slow result changes nothing
        self.assertEqual(codes_of(self.py[4]), [C('OWN-TUNNEL-SLOW')])
        self.assertIn(['signal', 'yes'], self.py[4]['said'][0][1])
        self.assertIn(['rate', 32], self.py[4]['said'][0][1])
        self.assertEqual(self.py[4]['probes']['t1'], {'ok': True, 'rtt': 40.0, 'force': 'OWN-TUNNEL-SLOW'})  # golden3 H-2: it works
        self.assertEqual(self.py[4]['probes']['t3'], ALL_OK['t3'])

    def test_busy_and_unknown_are_no_signal(self):
        self.assertEqual(codes_of(self.py[6]), [])
        self.assertEqual(codes_of(self.py[8]), [])
        self.assertEqual(self.py[8]['probes'], ALL_OK)
        self.assertEqual(codes_of(self.py[10]), [C('OWN-TPUT-UNKNOWN')])
        self.assertEqual(self.py[10]['probes'], ALL_OK)

    def test_defaults_never_force_quality(self):
        # a lossy carrier that never misses twice in a row: degraded is said once, the probes are never forced (q_switch 0)
        steps = [{'now': 5000 + i, 'probes': dict(ALL_OK, t1={'ok': ch == '1', 'rtt': 40.0 if ch == '1' else None})}
                 for i, ch in enumerate('1' * 10 + '10' * 15)]
        py, lua = run_analog(steps, {'tput_rate': 0})
        said = [c for s in py for c in codes_of(s)]
        self.assertEqual(said, [C('OWN-QUALITY-DEGRADED')])
        self.assertFalse(any(s['probes']['t1'].get('force') for s in py))
        if lua is not None:
            self.assertEqual(norm(lua), norm(py))
        py, lua = run_analog(steps, {'tput_rate': 0, 'q_switch': 1, 'q_hold': 4})
        forced = [i for i, s in enumerate(py) if s['probes']['t1'].get('force') == 'OWN-QUALITY-FAIL']
        self.assertEqual(len(forced), 1)
        if lua is not None:
            self.assertEqual(norm(lua), norm(py))

    def test_nothing_to_change_to_raises_no_signal(self):
        """golden3 H-2: the carrier has no other live server - no signal (never a verdict / bridge / «all dead»), only 523 signal=none;
        the signal budget is not spent"""
        m = copy.deepcopy(MODEL)
        m['tunnels'][0]['servers'] = ['s1']
        steps = [{'now': 1000, 'probes': ALL_OK}, {'now': 1001, 'probes': ALL_OK, 'result': SLOW_LINE},
                 {'now': 1031, 'probes': ALL_OK}, {'now': 1032, 'probes': ALL_OK, 'result': SLOW_LINE}]
        py, lua = run_analog(steps, {'tput_rate': 64}, m)
        self.assertEqual(codes_of(py[3]), [C('OWN-TUNNEL-SLOW')])
        self.assertIn(['signal', 'none'], py[3]['said'][0][1])
        self.assertEqual(py[3]['probes'], ALL_OK)
        if lua is not None:
            self.assertEqual(norm(lua), norm(py))

    def test_shared_key_note_146(self):
        """a13-146 (owner 20.12): two carriers (the pair's t1, the lane's t3) on one identity i1 -> VPN-OWN-715 once a day; own identities -> never"""
        steps = [{'now': 1000, 'probes': ALL_OK}, {'now': 1001, 'probes': ALL_OK}, {'now': 1000 + 86399, 'probes': ALL_OK},
                 {'now': 1000 + 86400, 'probes': ALL_OK}]
        py, lua = run_analog(steps)
        notes = [[x for x in st['said'] if x[0] == C('OWN-SHARED-KEY')] for st in py]
        self.assertEqual(notes[0], [[C('OWN-SHARED-KEY'), [['tunnels', 't1,t3']]]])  # a13-148: only the tunnels, never a key
        self.assertEqual([len(n) for n in notes], [1, 0, 0, 1])
        if lua is not None:
            self.assertEqual(norm(lua), norm(py))
        m = copy.deepcopy(MODEL)
        m['tunnels'][2]['identity'] = 'i3'
        py2, lua2 = run_analog(steps[:2], None, m)
        self.assertEqual([x[0] for st in py2 for x in st['said']], [])
        if lua2 is not None:
            self.assertEqual(norm(lua2), norm(py2))

    def test_shared_key_by_public_key_148(self):
        """a13-148 (Codex 147 r1 #6): one NordVPN key imported twice (identities i1 and i3: another address / MTU) is ONE key -> 715;
        two identities with their own keys -> never (the server peer's key is never compared); no key known -> by identity as before"""
        steps = [{'now': 1000, 'probes': ALL_OK}]
        m = copy.deepcopy(MODEL)
        m['tunnels'][2]['identity'] = 'i3'
        for idpub, want in (({'i1': 'PKA=', 'i3': 'PKA='}, [[C('OWN-SHARED-KEY'), [['tunnels', 't1,t3']]]]),
                            ({'i1': 'PKA=', 'i3': 'PKB='}, []), ({}, [])):
            py, lua = run_analog(steps, None, m, idpub)
            self.assertEqual([x for x in py[0]['said'] if x[0] == C('OWN-SHARED-KEY')], want, idpub)
            self.assertNotIn('PKA=', json.dumps(py))  # the key itself never reaches a journal line
            if lua is not None:
                self.assertEqual(norm(lua), norm(py))

    def test_default_never_probes_the_throughput(self):
        py, lua = run_analog(STEPS[:5])  # golden3 (coordinator, H-2): tput_rate 0 by default - no curl, no signal
        self.assertEqual([len(x['runs']) for x in py], [0] * 5)
        self.assertEqual([c for x in py for c in codes_of(x)], [])
        if lua is not None:
            self.assertEqual(norm(lua), norm(py))

    def test_signal_budget_holds(self):
        steps = [{'now': 1000, 'probes': ALL_OK}, {'now': 1001, 'probes': ALL_OK, 'result': SLOW_LINE},
                 {'now': 1031, 'probes': ALL_OK}, {'now': 1032, 'probes': ALL_OK, 'result': SLOW_LINE}]
        py, lua = run_analog(steps, {'signal_max': 0, 'tput_rate': 64})
        self.assertEqual(codes_of(py[3]), [C('OWN-TUNNEL-SLOW'), C('OWN-SIGNAL-HELD')])
        self.assertIn(['signal', 'held'], py[3]['said'][0][1])
        self.assertEqual(py[3]['probes'], ALL_OK)
        if lua is not None:
            self.assertEqual(norm(lua), norm(py))

    def test_never_a_wan_device(self):
        bad = copy.deepcopy(MODEL)
        bad['tunnels'][0]['dev'] = 'eth0'   # a damaged model naming a WAN device: never probed through it
        py, lua = run_analog([{'now': 1000, 'probes': ALL_OK}], {'tput_rate': 64}, bad)
        self.assertFalse(any('eth0' in r for r in py[0]['runs']))
        self.assertEqual(py[0]['spawn'], ['tput-fetch', 'ovw3'])
        self.assertEqual(py[0]['tp']['run']['dev'], 'ovw3')   # the next carrier with OUR device is probed instead
        app = ov_main.App.__new__(ov_main.App)
        app.settings = dict(ov_main.SETTINGS)
        for dev in ('eth0', 'br-lan', 'wan', 'ovo1', 'pppoe-wan'):
            self.assertFalse(app.tput_start(['t1', 's1', dev]), dev)
        if lua is not None:
            self.assertEqual(norm(lua), norm(py))

    def test_url_setting_is_checked(self):
        for url, want in (('https://speed.cloudflare.com/__down?bytes=262144', True), ('https://1.1.1.1/', True),
                          ('http://speed.example/x', False), ("https://a.example/x';reboot;'", False), ('https://a b/', False),
                          ('https://example.com:443/f.bin', True), ('https://example.com:/f', False)):
            self.assertEqual(ov_main._same_type('tput_url', ov_main.SETTINGS['tput_url'], url), want, url)

    @lua_only
    def test_lua_twin(self):
        self.assertEqual(norm(self.lua), norm(self.py))


# critic -110 H-1: the probe's process (cmd_tput_fetch) - the name through the same tunnel, curl pinned --------------------------------
DOH_OK = '{"Status":0,"Answer":[{"type":5,"data":"x."},{"type":1,"data":"104.16.0.1"}]}'
TF = {
    'good': ({}, 'ovw1', {'doh': [0, DOH_OK], 'curl': [0, '200 262144 2.000 0.300']}),
    'no-dns': ({}, 'ovw1', {'doh': [6, '']}),
    'private-dns': ({}, 'ovw1', {'doh': [0, '{"Status":0,"Answer":[{"type":1,"data":"192.168.8.1"}]}'], 'curl': [0, 'x']}),
    'connect': ({}, 'ovw2', {'doh': [0, DOH_OK], 'curl': [7, '000 0 3.001 0.000']}),
    'literal': ({'tput_url': 'https://1.1.1.1/x'}, 'ovw1', {'curl': [0, '200 262144 2.0 0.3']}),
    'port': ({'tput_url': 'https://example.com:8443/f.bin'}, 'ovw1', {'doh': [0, DOH_OK], 'curl': [28, '200 1000 15.0 0.5']}),
    'wan-dev': ({}, 'eth0', {'doh': [0, DOH_OK], 'curl': [0, 'x']}),
    'bad-url': ({'tput_url': 'http://x.example/'}, 'ovw1', {'doh': [0, DOH_OK], 'curl': [0, 'x']}),
}


def tfetch_py(settings, dev, resp):
    with tempfile.TemporaryDirectory() as d:
        conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
        os.makedirs(conf)
        os.makedirs(ram)
        app = ov_main.App(conf, ram, out=lambda line: None)
        app.settings.update(settings)
        calls = []

        def run(argv, stdin=None, timeout=None, max_out=None):
            calls.append(list(argv))
            r = resp.get('doh' if 'dns.google' in argv[-1] else 'curl')
            return (r[0], r[1], '') if r else (1, '', '')
        app.ctx.run = run
        app.cmd_tput_fetch(dev)
        with open(os.path.join(ram, 'tput.out')) as f:
            return {'calls': calls, 'out': f.read()}


class TputFetch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = {k: tfetch_py(*v) for k, v in TF.items()}

    def test_the_name_through_the_tunnel(self):
        doh, curl = self.r['good']['calls']
        self.assertEqual(doh[-1], 'https://dns.google/resolve?name=speed.cloudflare.com&type=A')
        self.assertEqual(doh[doh.index('--interface') + 1], 'if!ovw1')
        self.assertEqual(doh[doh.index('--resolve') + 1], 'dns.google:443:8.8.8.8')
        self.assertEqual(curl[curl.index('--interface') + 1], 'if!ovw1')
        self.assertEqual(curl[curl.index('--resolve') + 1], 'speed.cloudflare.com:443:104.16.0.1', 'never the router resolver')
        for x in ('-4', '=https'):
            self.assertIn(x, curl)
        self.assertEqual(curl[curl.index('--max-redirs') + 1], '0')
        self.assertEqual(curl[-1], 'https://speed.cloudflare.com/__down?bytes=262144')
        self.assertEqual(self.r['good']['out'], '200 262144 2.000 0.300 rc=0\n')
        self.assertEqual(ov_health.tput_judge(ov_health.tput_parse(self.r['good']['out']))['v'], 'ok')
        for k, v in self.r.items():
            for c in v['calls']:
                self.assertIn('--interface', c, k)  # every request bound to the tunnel

    def test_no_address_no_request(self):
        for k in ('no-dns', 'private-dns'):
            self.assertEqual(len(self.r[k]['calls']), 1, k)  # only the DoH: no download without an address from the tunnel
            self.assertEqual(self.r[k]['out'], ' rc=6\n')
            self.assertEqual(ov_health.tput_judge(ov_health.tput_parse(self.r[k]['out'])), {'v': 'unknown', 'rate': None, 'why': 'rc6'})
        self.assertEqual(ov_health.tput_judge(ov_health.tput_parse(self.r['connect']['out']))['v'], 'unknown')
        self.assertEqual([c[0] for c in self.r['literal']['calls']], ['curl'])  # an IPv4 address: no name, no DoH
        self.assertNotIn('--resolve', self.r['literal']['calls'][0])
        self.assertEqual(self.r['port']['calls'][1][self.r['port']['calls'][1].index('--resolve') + 1], 'example.com:8443:104.16.0.1')
        self.assertEqual(ov_health.tput_judge(ov_health.tput_parse(self.r['port']['out']))['v'], 'slow')
        for k in ('wan-dev', 'bad-url'):
            self.assertEqual((self.r[k]['calls'], self.r[k]['out']), ([], ' rc=2\n'), k)

    @lua_only
    def test_lua_twin(self):
        for k, (settings, dev, resp) in sorted(TF.items()):
            with self.subTest(case=k):
                with tempfile.TemporaryDirectory() as d:
                    conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
                    os.makedirs(conf)
                    os.makedirs(ram)
                    lua = run_drv({'op': 'tputfetch', 'conf': conf, 'ram': ram, 'settings': settings, 'dev': dev, 'resp': resp})
                self.assertEqual(norm(lua), norm(self.r[k]))


class NoticeKinds(unittest.TestCase):
    """Critic -110 H-3 / M-3 / M-4: the kinds of the limiter (both twins through the notice driver of test 7)."""
    def test_never_held_and_kinds(self):
        for k in ('gl-hold-raise', 'gl-hold-end', 'update', 'gl-hold', 'all-dead', 'safety-stop'):
            self.assertIn(k, ov_main.App.ALERT_NEVER_HELD, k)
        K = ov_main.App.notice_kind
        self.assertEqual(K(C('OWN-GL-HOLD-RAISE'), []), ('gl-hold-raise', None))
        self.assertEqual(K(C('OWN-TUNNEL-SLOW'), [['tunnel', 'T1'], ['signal', 'yes']]), ('slow', 't1'))
        self.assertEqual(K(C('OWN-TUNNEL-SLOW'), [['tunnel', 'T1'], ['signal', 'held']]), ('slow-held', 't1'))
        self.assertEqual(K(C('OWN-QUALITY-DEGRADED'), [['tunnel', 't2'], ['carrier', False]]), (None, None), 'a spare: journal only')
        self.assertEqual(K(C('OWN-QUALITY-DEGRADED'), [['tunnel', 't2'], ['carrier', True]]), ('quality', 't2'))

    def test_spare_tunnel_never_reaches_telegram(self):
        # t2 (the pair's spare member) degrades: VPN-OWN-520 in the journal with carrier=False, no notice, the hourly limit untouched
        steps = [{'now': 5000 + i, 'probes': dict(ALL_OK, t2={'ok': ch == '1', 'rtt': 40.0 if ch == '1' else None})}
                 for i, ch in enumerate('1' * 10 + '10' * 10)]
        py, lua = run_analog(steps, {'tput_rate': 0})
        said = [x for s in py for x in s['said'] if x[0] == C('OWN-QUALITY-DEGRADED')]
        self.assertEqual(len(said), 1)
        self.assertIn(['carrier', False], said[0][1])
        if lua is not None:
            self.assertEqual(norm(lua), norm(py))


# 4 the lane table's blackhole (the routing second line of defence) ----------------------------------------------------------------------
OPTS = {'dns': 5358}
GONE = copy.deepcopy(MODEL)
GONE['channels'] = [c for c in GONE['channels'] if c['role'] != 'lane']
GONE['tunnels'] = [t for t in GONE['tunnels'] if t['id'] != 't3']


def plan_py():
    full = ov_model.desired(MODEL, None, OPTS)
    down = ov_model.desired(MODEL, ['c1'], OPTS)   # the lane's tunnel down / not up yet (the boot path brings the pair first)
    gone = ov_model.desired(GONE, None, OPTS)

    def argvs(p):
        return [' '.join(s['argv']) if s.get('argv') else 'wait %s' % s.get('wait') for s in p['steps']]
    a_full, a_down = ov_plan.after(full), ov_plan.after(down)
    miss = dict(a_down, blackholes=[t for t in a_down['blackholes'] if t != LANE_TABLE])
    return {'holes_down': down.get('holes') or [], 'up': argvs(ov_plan.build(full, None)), 'down': argvs(ov_plan.build(down, a_full)),
            'back': argvs(ov_plan.build(full, a_down)), 'gone': argvs(ov_plan.build(gone, a_full)),
            'after_down_holes': a_down['blackholes'], 'missing': ov_plan.routing_missing(down, miss),
            'missing_ok': ov_plan.routing_missing(down, a_down)}


HOLE = 'ip route replace blackhole default metric 65535 table %d proto 199' % LANE_TABLE
HOLE_DEL = 'ip route del blackhole default metric 65535 table %d' % LANE_TABLE
ROUTE = 'ip route replace default dev ovw3 table %d proto 199' % LANE_TABLE


class LaneHole(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = plan_py()

    def idx(self, steps, prefix):
        return next(i for i, s in enumerate(steps) if s.startswith(prefix))

    def test_up_blackhole_before_the_route_and_the_rule(self):
        up = self.p['up']
        rule = self.idx(up, 'ip rule add priority 5212 fwmark 0x00020000/0x00ff0000 lookup %d' % LANE_TABLE)
        self.assertLess(self.idx(up, HOLE), self.idx(up, ROUTE))
        self.assertLess(self.idx(up, HOLE), rule)       # the lane rule never points at a table without its blackhole

    def test_down_keeps_the_rule_and_the_blackhole(self):
        down = self.p['down']
        self.assertIn(LANE_TABLE, self.p['holes_down'])
        self.assertIn(LANE_TABLE, self.p['after_down_holes'])
        self.assertNotIn(HOLE_DEL, down)
        self.assertFalse(any(s.startswith('ip rule del') and 'lookup %d' % LANE_TABLE in s for s in down), down)
        self.assertIn('ip link del dev ovw3', down)     # the tunnel goes, its device route with it: only the blackhole answers

    def test_missing_blackhole_is_seen_by_the_tick(self):
        self.assertEqual(self.p['missing'], ['hole:%d' % LANE_TABLE])
        self.assertEqual(self.p['missing_ok'], [])

    def test_back_restores_the_route_over_the_kept_blackhole(self):
        back = self.p['back']
        self.assertIn(ROUTE, back)
        self.assertNotIn(HOLE_DEL, back)

    def test_a_removed_lane_loses_its_rule_first(self):
        gone = self.p['gone']
        rule_del = next(i for i, s in enumerate(gone) if s.startswith('ip rule del') and 'lookup %d' % LANE_TABLE in s)
        self.assertLess(rule_del, gone.index(HOLE_DEL))

    @lua_only
    def test_lua_twin(self):
        lua = run_drv({'op': 'plan', 'model': MODEL, 'gone_model': GONE, 'only': ['c1'], 'opts': OPTS, 'lane_table': LANE_TABLE})
        self.assertEqual(norm(lua), norm(self.p))


# 7 the Telegram alert limiter -------------------------------------------------------------------------------------------------------
def q(tid):
    return [['tunnel', tid], ['loss', 50]]


NOTICE = [
    {'t': 10000, 'code': C('OWN-QUALITY-DEGRADED'), 'fields': q('t1')},   # 1 told
    {'t': 10010, 'code': C('OWN-TUNNEL-SLOW'), 'fields': q('t3')},        # 2 told
    {'t': 10020, 'code': C('OWN-QUALITY-DEGRADED'), 'fields': q('t2')},   # the same kind within its hour: folded (count 1)
    {'t': 10030, 'code': C('OWN-ACCOUNT-SUSPECT'), 'fields': []},          # 3 told (= the limit of 3)
    {'t': 10040, 'code': C('OWN-USB-BACK'), 'fields': []},                 # over the limit: folded
    {'t': 10050, 'code': C('OWN-FLASH-RO'), 'fields': [['why', 'mount']]},  # a safety kind: never held
    {'t': 10060, 'code': C('OWN-ALL-DEAD'), 'fields': [['channel', 'c1']]},  # never held
    {'t': 10070, 'code': C('OWN-QUALITY-DEGRADED'), 'fields': q('t1')},   # folded again (count 2)
    {'t': 13000, 'release': True},                                          # the hour since the first folded one is not over
    {'t': 13620, 'release': True},                                          # over, and the limit has room: ONE summary
    {'t': 13700, 'release': True},                                          # nothing left
    {'t': 13710, 'code': C('OWN-QUALITY-DEGRADED'), 'fields': q('t1')},   # its hour is over: told again
]


def notice_py(steps, limit=3):
    with tempfile.TemporaryDirectory() as d:
        conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
        os.makedirs(conf)
        os.makedirs(ram)
        app = ov_main.App(conf, ram, out=lambda line: None)
        app.root = d  # no stand test marker
        app.settings['tg_max_hour'] = limit
        out = []
        clock = [0]
        with mock.patch('time.time', lambda: clock[0]):
            for s in steps:
                clock[0] = s['t']
                told = app.notice_release(s['t']) if s.get('release') else app.notice(s['code'], s.get('fields') or [])
                out.append({'told': told or False, 'data': ov_main.ov_exec.read_json(app.r('notices.json')) or False})
        py = json.loads(json.dumps(out))
        lua = None
        if LUA:
            ram2 = os.path.join(d, 'ram2')
            os.makedirs(ram2)
            lua = run_drv({'op': 'notice', 'conf': conf, 'ram': ram2, 'root': d, 'settings': {'tg_max_hour': limit}, 'steps': steps})
        return py, lua


class Alerts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.py, cls.lua = notice_py(NOTICE)

    def kinds(self, i):
        return [x['kind'] for x in self.py[i]['data']['items']]

    def test_limit_and_folding(self):
        told = [s['told'] for s in self.py]
        self.assertEqual(told[:8], ['quality', 'slow', False, 'account-suspect', False, 'flash-ro', 'all-dead', False])
        self.assertEqual(self.py[7]['data']['held'], {'OWN-QUALITY-DEGRADED': [2, 'quality'], 'OWN-USB-BACK': [1, 'usb-back']})
        self.assertEqual(self.py[7]['data']['hs'], 10020)
        self.assertEqual(len(self.py[7]['data']['ah']), 3)             # the safety kinds are not counted against the limit

    def test_summary_once_the_hour_is_over(self):
        self.assertFalse(self.py[8]['told'])
        self.assertEqual(self.py[9]['told'], C('OWN-ALERT-SUMMARY'))
        item = self.py[9]['data']['items'][-1]
        self.assertEqual((item['code'], item['reason'], item['held']), (C('OWN-ALERT-SUMMARY'), '3',
                                                                       [['OWN-QUALITY-DEGRADED', 2], ['OWN-USB-BACK', 1]]))
        self.assertNotIn('held', self.py[9]['data'])
        self.assertFalse(self.py[10]['told'])
        self.assertEqual(self.py[11]['told'], 'quality')

    def test_safety_kinds_never_held(self):
        # with a limit of 1 the safety kinds still go through one after another
        steps = [{'t': 20000, 'code': C('OWN-QUALITY-DEGRADED'), 'fields': q('t1')},
                 {'t': 20001, 'code': C('OWN-TUNNEL-SLOW'), 'fields': q('t1')},
                 {'t': 20002, 'code': C('OWN-FW-INCOMPATIBLE'), 'fields': [['why', 'board']]},
                 {'t': 20003, 'code': C('OWN-FLASH-RO'), 'fields': [['why', 'write']]},
                 {'t': 20004, 'code': C('OWN-ALL-DEAD'), 'fields': [['channel', 'c1']]},
                 {'t': 20005, 'code': C('OWN-DAEMON-CRASHLOOP'), 'fields': []}]
        py, lua = notice_py(steps, 1)
        self.assertEqual([s['told'] for s in py], ['quality', False, 'fw-incompatible', 'flash-ro', 'all-dead', 'crash-loop'])
        for k in ('all-dead', 'safety-stop', 'flash-ro', 'fw-incompatible', 'crash-loop', 'return-failed', 'auto-return'):
            self.assertIn(k, ov_main.App.ALERT_NEVER_HELD)
        if lua is not None:
            self.assertEqual(norm(lua['steps']), norm(py))

    def test_telegram_text(self):
        import errdb
        import telegram_report
        errdb.TABLE = ERRDB
        item = self.py[9]['data']['items'][-1]
        for lang in ('ru', 'en'):
            text = telegram_report.ownvpn_text(item, lang)
            self.assertIn('VPN-OWN-526 (005-015-526)', text)
            self.assertIn('VPN-OWN-520 (005-015-520)', text)
            self.assertIn(' ×2', text)
            self.assertIn('USB', text)
        q1 = self.py[0]['data']['items'][0]
        self.assertIn('t1', telegram_report.ownvpn_text(q1, 'en'))
        self.assertIn('VPN-OWN-520', telegram_report.ownvpn_text(q1, 'ru'))
        if LUA:
            items = [item, q1, self.py[1]['data']['items'][1]]
            lua = run_drv({'op': 'tgtext', 'tgdir': str(VPN / 'lua'), 'errdb': ERRDB, 'items': items})
            self.assertEqual(lua, [[telegram_report.ownvpn_text(x, 'ru'), telegram_report.ownvpn_text(x, 'en')] for x in items])

    @lua_only
    def test_lua_twin(self):
        self.assertEqual(norm(self.lua['steps']), norm(self.py))


class Settings(unittest.TestCase):
    def test_keys_bounds_and_page(self):
        for k in ov_main.ANALOG_KEYS:
            self.assertIn(k, ov_main.SETTINGS)
            self.assertIn(k, ov_main.App.PAGE_SAVE)
            self.assertIn(k, ov_main.App.RELOAD_KEYS)
            self.assertTrue(ov_main._same_type(k, ov_main.SETTINGS[k], ov_main.SETTINGS[k]), k)
            self.assertFalse(ov_main._same_type(k, ov_main.SETTINGS[k], ov_main.MAX_SETTING[k] + 1), k)
        self.assertIn('tput_url', ov_main.App.RELOAD_KEYS)
        self.assertEqual((ov_main.SETTINGS['q_switch'], ov_main.SETTINGS['tput_rate'], ov_main.SETTINGS['signal_max'],
                          ov_main.SETTINGS['tg_max_hour']), (0, 0, 2, 6))  # golden3: the throughput probe off by default (H-2)
        self.assertEqual(ov_main.SETTINGS['ovpn_walk_cap'], 0)  # golden3 decision 8: the optional OpenVPN walk cap, off by default
        table = (HERE.parent.parent / 'ui' / 'settings_table.js').read_text(encoding='utf-8')
        for k in ov_main.ANALOG_KEYS:
            self.assertIn("action:'set:%s'" % k, table)

    def test_codes(self):
        for key, num in (('OWN-QUALITY-DEGRADED', '520'), ('OWN-QUALITY-RECOVERED', '521'), ('OWN-QUALITY-FAIL', '522'),
                         ('OWN-TUNNEL-SLOW', '523'), ('OWN-TPUT-UNKNOWN', '524'), ('OWN-SIGNAL-HELD', '525'), ('OWN-ALERT-SUMMARY', '526')):
            c = C(key)
            self.assertEqual((c, ov_codes.CODES[c]['number']), ('VPN-OWN-' + num, '005-015-' + num))
        self.assertEqual(set(ov_ctl.FORCE_KEYS), {'OWN-TUNNEL-SLOW', 'OWN-QUALITY-FAIL'})


if __name__ == '__main__':
    unittest.main()
