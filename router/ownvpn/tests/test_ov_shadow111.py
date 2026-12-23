# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 shadow (owner 30.11 ~15:35): the detector SCIENCE SHADOW (ov_shadow pure + ov_shadowd daemon side) - the
alternative detectors (prod baseline, kofn, ewma, cusum_loss, cusum_rtt) on the SAME probes and verdicts as production, read only.
  SH-1  the methods, both twins: consecutive losses, isolated losses, a slowdown (cusum_rtt), warm-up, relearn, txnorx
  SH-2  the comparison: hit with lead (method earlier) and lag (later), a false alarm, a miss, a merged flap, a WAN reset, the bound of
        the tunnels, the probes / verdicts never changed (read only)
  SH-3  the store: hourly buckets, retention, the 24 h / N days summaries, the comparison run (start, restart, stop, due), the fields of
        VPN-OWN-641, clean() of a damaged / Lua-written file, the view, the CPU guard
  SH-4  REPLAY of the recorded stand probe trace (-107, 29.11, fixtures/shadow_trace107.json, 1183 ticks): the baseline agrees with the
        production rule exactly (det = verdicts, 0 false alarms, 0 misses, lead 0), every method counted, both twins identical; plus a
        synthetic day (flaps, slowdowns, a long outage) for the resource numbers
  SH-5  the App, both twins: the daemon tick writes the store only when it changed, the flash copy, the page's run request (640 / 641),
        the run end, the shadow off, the CPU guard pause (642), a damaged file (643), get / request / status, a daemon restart
  SH-6  the wiring: ov_main calls the shadow right after decide (daemon only), the RPC actions, the settings in both twins, the codes
        640-643 in both tables and errdb, the page card
  SH-7  the cost on this host (printed): one step over 16 tunnels, the store at its bound
Python is the reference; the Lua twin must answer alike."""
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
LIBPY = (PKG / 'py').resolve()
ROUTER = HERE.parent.parent
sys.path.insert(0, str(LIBPY))
import ov_codes  # noqa: E402
import ov_exec  # noqa: E402
import ov_main  # noqa: E402
import ov_shadow as SH  # noqa: E402
import ov_shadowd as SHD  # noqa: E402

LUA = shutil.which('lua5.1')
W0 = 1796051653  # s (30.11.2026 UTC)
TRACE = json.loads((HERE / 'fixtures' / 'shadow_trace107.json').read_text(encoding='utf-8'))


def lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_shadow111.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', timeout=600, env=dict(os.environ, OV_MAIN_LIB='1'))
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


def probes_of(p):
    return {tid: {'ok': v[0] == 1, 'rtt': v[1], 'txnorx': v[2] == 1} for tid, v in (p or {}).items()}


def unit_py(steps):
    out = []
    sh = SH.new()
    store = SH.clean(None)[0]
    for s in steps:
        op = s['op']
        if op == 'mstep':
            r = SH.mstep(s['m'], copy.deepcopy(s['ms']), s.get('ok') is True, s.get('rtt'), s.get('txnorx') is True, s['need'])
        elif op == 'step':
            sh, evs, nv = SH.step(sh, s['now'], probes_of(s.get('probes')), s.get('dead') or [], s.get('need'), s.get('reset') is True)
            r = [evs, nv]
        elif op == 'sh':
            r = copy.deepcopy(sh)
        elif op == 'add':
            r = SH.add(store, s['wall'], s.get('evs') or [], s.get('nv') or 0, s.get('days'))
        elif op == 'observe':
            r = SH.observe(store, s['wall'], s.get('days'))
        elif op == 'summary':
            r = SH.summary(store, s['wall'], s['hours'])
        elif op == 'run_start':
            r = copy.deepcopy(SH.run_start(store, s['wall'], s.get('secs'), s.get('by')))
        elif op == 'run_stop':
            r = copy.deepcopy(SH.run_stop(store, s['wall'], s['why']))
        elif op == 'run_due':
            r = copy.deepcopy(SH.run_due(store, s['wall']))
        elif op == 'run_fields':
            r = SH.run_fields(store['last'])
        elif op == 'clean':
            r = list(SH.clean(s.get('store')))
        elif op == 'view':
            r = SH.view(store, s['wall'], s.get('on') is True, s.get('days'), s.get('cost'), s.get('paused'))
        elif op == 'cost':
            r = list(SH.cost_add(s.get('c'), s.get('us')))
        elif op == 'store':
            r = copy.deepcopy(store)
        elif op == 'days':
            r = [SH.days(s.get('v')), SH.run_secs(s.get('v'))]
        out.append(copy.deepcopy(r))
    return out


def seq_steps(m, oks, rtts=None, need=3, txnorx=None):
    ms = SH._ms(m)
    steps, out = [], []
    for i, ok in enumerate(oks):
        rtt = rtts[i] if rtts else (30 if ok else None)
        tx = bool(txnorx and txnorx[i])
        steps.append({'op': 'mstep', 'm': m, 'ms': copy.deepcopy(ms), 'ok': ok, 'rtt': rtt, 'txnorx': tx, 'need': need})
        ms = SH.mstep(m, ms, ok, rtt, tx, need)
        out.append(ms['a'])
    return steps, out


def verdicts(ticks, need=3):
    """The production rule of ov_ctl.decide, written here independently: fails_needed failed probes in a row (txnorx: at once) - the
    tick where the count CROSSES need (before < need <= now) is the verdict (act['dead_now'])."""
    fails, out = {}, []
    for _t, p in ticks:
        d = []
        for tid in sorted(p):
            ok, _rtt, tx = p[tid]
            before = fails.get(tid, 0)
            fails[tid] = 0 if ok else before + 1
            if tx and not ok:
                fails[tid] = max(fails[tid], need)
            if before < need <= fails[tid]:
                d.append(tid)
        out.append(d)
    return out


def replay_py(case):
    sh, store = SH.new(), SH.clean(None)[0]
    for i, (t, p) in enumerate(case['ticks']):
        wall = case['wall0'] + t
        if case.get('run') and i == 0:
            SH.run_start(store, wall, case['run'], 'test')
        sh, evs, nv = SH.step(sh, t, probes_of(p), case['dead'][i], case['need'])
        SH.observe(store, wall, case['days'])
        SH.add(store, wall, evs, nv, case['days'])
    last = case['ticks'][-1][0]
    wall = case['wall0'] + last + 120
    sh, evs, nv = SH.step(sh, last + 120, {}, [], case['need'])
    SH.add(store, wall, evs, nv, case['days'])
    return {'store': store, 'view': SH.view(store, wall, True, case['days'], None, None)}


def synthetic_day(n_tunnels=2, secs=86400, every=2, seed=7):
    """A synthetic day: 2 s ticks, per tunnel a base RTT, isolated losses (2 %), bursts of 2 losses, slowdowns (x4 RTT for 2 min), and
    outages of 10..300 s - deterministic (a linear congruential generator, never random())."""
    x = seed
    ticks = []
    state = {}

    def rnd():
        nonlocal x
        x = (1103515245 * x + 12345) % 2147483648
        return x / 2147483648.0
    for i in range(secs // every):
        t = float(i * every)
        p = {}
        for k in range(n_tunnels):
            tid = 't%d' % (k + 1)
            s = state.setdefault(tid, {'out': 0, 'slow': 0, 'base': 30 + 10 * k})
            r = rnd()
            if s['out'] == 0 and r < 0.0008:
                s['out'] = int(5 + rnd() * 150)
            if s['slow'] == 0 and rnd() < 0.0008:
                s['slow'] = 60
            if s['out'] > 0:
                s['out'] -= 1
                p[tid] = [0, None, 1 if s['out'] % 7 == 0 else 0]
                continue
            rtt = s['base'] * (4 if s['slow'] > 0 else 1) + int(rnd() * 8)
            if s['slow'] > 0:
                s['slow'] -= 1
            lost = rnd() < 0.02 or (rnd() < 0.003)
            p[tid] = [0, None, 0] if lost else [1, rtt, 0]
        ticks.append([t, p])
    return ticks


@unittest.skipIf(LUA is None, 'lua5.1 not installed')
class ShadowTwins(unittest.TestCase):
    def twin(self, steps):
        py = unit_py(steps)
        self.assertEqual(norm(py), norm(lua({'op': 'unit', 'steps': steps})))
        return py

    def test_sh1_methods(self):
        cases = []
        expect = {}
        burst = [True] * 4 + [False] * 4 + [True] * 3
        inter = [True, False, True, False, False, True, False, True, True, True]
        for m in SH.METHODS:
            st1, a1 = seq_steps(m, burst)
            st2, a2 = seq_steps(m, inter)
            cases += st1 + st2
            expect[m] = (a1, a2)
        self.twin(cases)
        # 4 losses in a row after answers: prod / kofn / cusum_loss at the 3rd loss, ewma at the 2nd (earlier), cusum_rtt never (RTT only)
        self.assertEqual(expect['prod'][0], [0, 0, 0, 0, 0, 0, 1, 1, 0, 0, 0])
        self.assertEqual(expect['kofn'][0], [0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 0])  # clears when < 3 of the last 5 failed
        self.assertEqual(expect['ewma'][0], [0, 0, 0, 0, 0, 1, 1, 1, 1, 1, 0])  # 400, 640 -> alarm; 870 -> 522, 313, 188: clear below 300
        self.assertEqual(expect['cusum_loss'][0], [0, 0, 0, 0, 0, 0, 1, 1, 0, 0, 0])
        self.assertEqual(expect['cusum_rtt'][0], [0] * 11)
        # isolated losses (L . L L . L): prod never; kofn at 3 of 5; cusum_loss sums them (3912 - 681 + 3912 + 3912 -> alarm)
        self.assertEqual(expect['prod'][1], [0] * 10)
        self.assertEqual(expect['kofn'][1][4], 1)
        self.assertEqual(expect['cusum_loss'][1][4], 1)
        # txnorx: the production rule is dead at once (as ov_ctl.decide)
        _s, a = seq_steps('prod', [False], txnorx=[True])
        self.assertEqual(a, [1])

    def test_sh1_rtt(self):
        rtts = [40] * 12 + [200] * 6 + [40] * 40
        steps, a = seq_steps('cusum_rtt', [True] * len(rtts), rtts)
        out = self.twin(steps)
        self.assertEqual(a[:12], [0] * 12)  # warm-up (10 answers) and calm
        self.assertIn(1, a[12:18])  # the slowdown x5 is seen within a few answers
        first = a.index(1)
        self.assertLessEqual(first - 12, 3)
        self.assertEqual(a[18], 0)  # the first calm answer ends the alarm
        self.assertEqual(out[-1]['b'], 40)
        # a level that stays slow is the new normal after CR_HOLD answers (learned again)
        rtts2 = [40] * 11 + [400] * (SH.CR_HOLD + 30)
        _s, a2 = seq_steps('cusum_rtt', [True] * len(rtts2), rtts2)
        self.assertEqual(a2[-1], 0)

    def test_sh2_compare(self):
        A = {'t1': [1, 30, 0]}
        L = {'t1': [0, None, 0]}
        steps, part = [], {}
        t = [0.0]

        def go(name, seq, gap=2):
            a = len(steps)
            for p, d, r in seq:
                steps.append({'op': 'step', 'now': t[0], 'probes': p, 'dead': d, 'need': 3, 'reset': r})
                t[0] += gap
            part[name] = (a, len(steps))
        # 1) a failure: 4 losses, production's verdict at the 3rd (its rule) - ewma earlier (+2 s at a 2 s tick), the others lead 0;
        #    cusum_rtt (still warming up) never alarms -> its miss once MATCH s passed
        go('fail', [(A, [], False), (A, [], False), (L, [], False), (L, [], False), (L, ['t1'], False), (L, [], False)]
           + [(A, [], False)] * 5)
        t[0] += 70
        go('fail_end', [(A, [], False)])
        # 2) a production verdict the methods never saw (a forced one, e.g. a quality signal): a miss of every method after MATCH s
        go('forced', [(A, ['t1'], False)])
        t[0] += 70
        go('forced_end', [(A, [], False)])
        # 3) isolated losses: kofn / ewma / cusum_loss alarm, production never -> false alarms once the alarm ended + MATCH
        go('iso', [(A, [], False), (L, [], False), (A, [], False), (L, [], False), (L, [], False)] + [(A, [], False)] * 4)
        t[0] += 70
        go('iso_end', [(A, [], False)])
        # 4) a WAN outage: no verdict, the counters reset (2 losses, reset, 1 loss = no alarm of prod)
        go('wan', [(L, [], False), (L, [], False), (L, [], True), (L, [], False), (A, [], False)])
        out = self.twin(steps)

        def evs(name):
            a, b = part[name]
            return [e for o in out[a:b] for e in o[0]]
        hits = {e[1]: e[3] for e in evs('fail') if e[2] == 'hit'}
        self.assertEqual(hits, {'prod': 0, 'kofn': 0, 'ewma': 20, 'cusum_loss': 0})  # deciseconds: ewma 2.0 s earlier
        self.assertEqual(sum(o[1] for o in out[part['fail'][0]:part['fail'][1]]), 1)
        self.assertEqual([e[1:3] for e in evs('fail_end')], [['cusum_rtt', 'miss']])
        self.assertEqual(evs('forced'), [])
        self.assertEqual(sorted(e[1] for e in evs('forced_end') if e[2] == 'miss'), sorted(SH.METHODS))
        self.assertEqual(sorted(e[1] for e in evs('iso_end') if e[2] == 'fa'), ['cusum_loss', 'ewma', 'kofn'])
        self.assertNotIn(['t1', 'prod', 'alarm', 0], evs('wan'))

    def test_sh2_lag_bound_readonly(self):
        # production first (txnorx: dead at once), kofn needs 3 losses -> lag -4 s; cusum_rtt never alarms -> miss
        L = {'t1': [0, None, 1]}
        steps = [{'op': 'step', 'now': 0, 'probes': {'t1': [1, 30, 0]}, 'dead': [], 'need': 3},
                 {'op': 'step', 'now': 2, 'probes': L, 'dead': ['t1'], 'need': 3},
                 {'op': 'step', 'now': 4, 'probes': L, 'dead': [], 'need': 3},
                 {'op': 'step', 'now': 6, 'probes': L, 'dead': [], 'need': 3},
                 {'op': 'step', 'now': 70, 'probes': L, 'dead': [], 'need': 3}]
        many = {'x%02d' % i: [1, 20, 0] for i in range(SH.TUNNELS + 4)}
        steps.append({'op': 'step', 'now': 72, 'probes': many, 'dead': [], 'need': 3})
        steps.append({'op': 'sh'})
        out = self.twin(steps)
        evs = [e for o in out[:5] for e in o[0]]
        hits = {e[1]: e[3] for e in evs if e[2] == 'hit'}
        self.assertEqual(hits['prod'], 0)
        self.assertEqual(hits['kofn'], -40)
        self.assertIn(['t1', 'cusum_rtt', 'miss', 0], evs)
        self.assertLessEqual(len(out[-1]['t']), SH.TUNNELS)
        # read only: the production probes and verdicts are never changed
        probes = probes_of(many)
        p0, d0 = copy.deepcopy(probes), ['x01']
        SH.step(SH.new(), 1.0, probes, d0, 3)
        self.assertEqual((probes, d0), (p0, ['x01']))

    def test_sh3_store(self):
        evs = [['t1', 'prod', 'alarm', 0], ['t1', 'prod', 'hit', 0], ['t1', 'ewma', 'hit', 20], ['t1', 'kofn', 'fa', 0],
               ['t1', 'cusum_rtt', 'miss', 0]]
        h = 3600
        steps = [{'op': 'observe', 'wall': W0, 'days': 7}, {'op': 'observe', 'wall': W0 + 5, 'days': 7},
                 {'op': 'run_start', 'wall': W0, 'secs': 3600, 'by': 'owner'},
                 {'op': 'add', 'wall': W0 + 10, 'evs': evs, 'nv': 1, 'days': 7},
                 {'op': 'add', 'wall': W0 + 2 * h, 'evs': evs[:3], 'nv': 1, 'days': 7},
                 {'op': 'add', 'wall': W0 + 2 * h, 'evs': [], 'nv': 0, 'days': 7},
                 {'op': 'summary', 'wall': W0 + 2 * h, 'hours': 24},
                 {'op': 'summary', 'wall': W0 + 2 * h, 'hours': 1},
                 {'op': 'run_due', 'wall': W0 + 1800}, {'op': 'run_due', 'wall': W0 + 3600},
                 {'op': 'run_fields'},
                 {'op': 'run_start', 'wall': W0 + 9 * h, 'secs': 5, 'by': 'x'},
                 {'op': 'run_start', 'wall': W0 + 9 * h + 7, 'secs': 600},
                 {'op': 'run_stop', 'wall': W0 + 9 * h + 60, 'why': 'owner'},
                 {'op': 'run_stop', 'wall': W0 + 9 * h + 61, 'why': 'owner'},
                 {'op': 'observe', 'wall': W0 + 9 * 24 * h, 'days': 7},
                 {'op': 'view', 'wall': W0 + 9 * 24 * h, 'on': True, 'days': 7, 'cost': {'n': 1, 'avg': 5, 'max': 5}, 'paused': None},
                 {'op': 'store'},
                 {'op': 'days', 'v': 0}, {'op': 'days', 'v': 30}, {'op': 'days', 'v': 3600}, {'op': 'days', 'v': 2.5},
                 {'op': 'cost', 'c': None, 'us': 100},
                 {'op': 'cost', 'c': {'n': 9, 'avg': 40000, 'max': 40000}, 'us': 40000},
                 {'op': 'cost', 'c': {'n': 10, 'avg': 1000, 'max': 2000}, 'us': 500}]
        out = self.twin(steps)
        self.assertEqual(out[:2], [True, False])  # one bucket per hour
        s24 = out[6]
        self.assertEqual((s24['v'], s24['obs']), (2, 2))
        self.assertEqual(s24['m']['prod'], {'det': 2, 'fa': 0, 'miss': 0, 'alarms': 2, 'lead': 0.0})
        self.assertEqual(s24['m']['ewma']['lead'], 2.0)
        self.assertEqual((s24['m']['kofn']['fa'], s24['m']['cusum_rtt']['miss']), (1, 1))
        self.assertNotIn('lead', s24['m']['kofn'])
        self.assertEqual(out[7]['v'], 1)
        self.assertIsNone(out[8])
        self.assertEqual((out[9]['stop'], out[9]['v'], out[9]['m']['prod']), ('done', 1, [1, 0, 0, 0, 1]))  # only the events inside the run
        self.assertEqual(out[10][:3], [['seconds', 3600], ['verdicts', 1], ['stop', 'done']])
        self.assertIn('ewma 1/0/0 +2.0s', out[10][3][1])
        self.assertEqual((out[11]['secs'], out[11]['by']), (SH.RUN[2], 'owner'))  # 5 s is below the minimum: the default hour
        self.assertEqual(out[13]['stop'], 'owner')
        self.assertIsNone(out[14])
        v = out[16]
        self.assertEqual(v['dn']['v'], 0)  # 9 days later: the buckets older than 7 days are gone
        self.assertEqual(len(out[17]['b']), 1)
        self.assertEqual(v['last']['stop'], 'owner')
        self.assertEqual(len(v['e']), 0)  # the events follow the retention
        self.assertEqual(out[18:22], [[7, 3600], [30, 3600], [7, 3600], [7, 3600]])
        self.assertEqual(out[22], [{'n': 1, 'avg': 100, 'max': 100}, False])
        self.assertEqual(out[23][1], True)  # 10 steps above 30 ms on average: pause
        self.assertEqual(out[24][1], False)

    def test_sh3_clean(self):
        good = {'b': [{'h': 5, 'o': 1, 'v': 1, 'm': {'prod': [1, 0, 0, 0, 1], 'bad': [1], 'kofn': [1, 2]}}, {'h': 'x'}],
                'e': [[1, 't1', 'prod', 'hit', 0], [1, 't1', 'nope', 'hit', 0], [1, 't1', 'prod', 'alarm', 0]], 'k': 3,
                'run': {'t0': 1, 'end': 2, 'secs': 1, 'v': 0, 'm': {}}, 'last': {'t0': 'x'}}
        out = self.twin([{'op': 'clean', 'store': good}, {'op': 'clean', 'store': {'b': {}, 'e': {}, 'k': 0}},
                         {'op': 'clean', 'store': [1, 2]}, {'op': 'clean', 'store': None}])
        st, ok = out[0]
        self.assertTrue(ok)
        self.assertEqual(st['b'], [{'h': 5, 'o': 1, 'v': 1, 'm': {'prod': [1, 0, 0, 0, 1]}}])
        self.assertEqual(st['e'], [[1, 't1', 'prod', 'hit', 0]])
        self.assertNotIn('last', st)
        self.assertTrue(out[1][1])  # the Lua twin writes an empty list as {}
        self.assertFalse(out[2][1])
        self.assertTrue(out[3][1])

    def test_sh4_replay_stand_trace(self):
        ticks = TRACE['ticks']
        self.assertGreater(len(ticks), 1000)
        dead = verdicts(ticks)
        case = {'ticks': ticks, 'dead': dead, 'need': 3, 'wall0': W0, 'days': 7, 'run': 3600}
        py = replay_py(case)
        self.assertEqual(norm(py), norm(lua(dict(case, op='replay'))))
        v = py['view']
        nv = sum(len(d) for d in dead)
        self.assertGreater(nv, 5)
        self.assertEqual(v['d1']['v'], nv)
        b = v['d1']['m']['prod']
        self.assertEqual((b['det'], b['fa'], b['miss'], b['lead']), (nv, 0, 0, 0.0))  # the baseline = production, exactly
        self.assertEqual(v['run']['v'], nv)  # the 1-hour run covered the whole ~26 min trace
        print('\nSH-4 replay of the stand trace -107 (%d ticks, %d production verdicts):' % (len(ticks), nv))
        for m in SH.METHODS:
            x = v['d1']['m'][m]
            print('  %-10s det %3d  fa %3d  miss %3d  lead %s s' % (m, x['det'], x['fa'], x['miss'], x.get('lead', '-')))

    def test_sh4_replay_synthetic_day(self):
        ticks = synthetic_day()
        dead = verdicts(ticks)
        case = {'ticks': ticks, 'dead': dead, 'need': 3, 'wall0': W0, 'days': 7}
        py = replay_py(case)
        v = py['view']
        nv = sum(len(d) for d in dead)
        b = v['dn']['m']['prod']  # the day spans 25 hourly buckets: the 7-day view holds all of it
        self.assertEqual((v['dn']['v'], b['det'], b['fa'], b['miss']), (nv, nv, 0, 0))
        self.assertGreater(v['dn']['m']['cusum_rtt']['alarms'], 0)  # the slowdowns are seen
        self.assertGreater(v['dn']['m']['kofn']['fa'], 0)  # the isolated losses cost kofn false alarms
        part = dict(case, ticks=ticks[:6000], dead=dead[:6000])
        self.assertEqual(norm(replay_py(part)), norm(lua(dict(part, op='replay'))))
        size = len(json.dumps(py['store'], separators=(',', ':')))
        print('\nSH-4 synthetic day (2 tunnels, 43200 ticks, %d verdicts), store %d bytes:' % (nv, size))
        for m in SH.METHODS:
            x = v['dn']['m'][m]
            print('  %-10s det %4d  fa %4d  miss %4d  lead %s s' % (m, x['det'], x['fa'], x['miss'], x.get('lead', '-')))


def app_py(case):
    a = ov_main.App(case['conf'], case['ram'], out=lambda x: None)
    lines = []
    a.out = lines.append
    st = {'now': case['now'], 'wall': case['wall'], 'cpu': 0.0}
    a.ctx.clock = lambda: st['now']
    a.ctx.wall = lambda: st['wall']
    a.ctx.boot_id = lambda: 'b'
    a.clock_synced = lambda: True
    a.mode = lambda: case['mode']
    for k, v in (case.get('settings') or {}).items():
        a.settings[k] = v
    ans = []
    for s in case['steps']:
        if 'now' in s:
            st['now'] = s['now']
        if 'wall' in s:
            st['wall'] = s['wall']
        op = s['op']
        if op == 'tick':
            dead = [{'tunnel': t, 'code': 'VPN-OWN-030'} for t in s.get('dead') or []]
            calls = {'n': 0}

            def timer(cost=s.get('cost_us') or 0):
                calls['n'] += 1
                if calls['n'] > 1:
                    st['cpu'] += cost / 1000000.0
                return st['cpu']
            a.SHADOW_TIMER = timer
            SHD.tick(a, probes_of(s.get('probes')), {'dead_now': dead}, st['now'], {'fails_needed': s.get('need') or 3}, s.get('wan'),
                     s.get('late') is True)
            r = True
        elif op == 'get':
            r = SHD.get(a)
        elif op == 'req':
            r = SHD.request(a, s.get('secs'), s.get('stop') is True)
        elif op == 'status':
            x = {'settings': {}}
            SHD.status(a, x)
            r = x
        elif op == 'set':
            a.settings[s['k']] = s['v']
            r = True
        elif op == 'file':
            r = ov_exec.read_json(a.p(s['name']) if s.get('where') == 'conf' else a.r(s['name']))
        elif op == 'write':
            with open(a.p(s['name']) if s.get('where') == 'conf' else a.r(s['name']), 'w') as f:
                f.write(s['text'])
            r = True
        elif op == 'fresh':
            a._shadow = None
            r = True
        ans.append(copy.deepcopy(r))
    return {'answers': ans, 'lines': lines, 'err': getattr(a, '_shadow_err', None)}


def codes_of(lines):
    out = []
    for ln in lines:
        for c in ('VPN-OWN-640', 'VPN-OWN-641', 'VPN-OWN-642', 'VPN-OWN-643'):
            if c in ln:
                out.append(c)
    return out


@unittest.skipIf(LUA is None, 'lua5.1 not installed')
class ShadowApp(unittest.TestCase):
    def run_both(self, case):
        res = []
        for side in ('py', 'lua'):
            d = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, d, True)
            conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
            os.makedirs(conf)
            os.makedirs(ram)
            c = dict(case, conf=conf, ram=ram)
            res.append(app_py(c) if side == 'py' else lua(dict(c, op='app')))
        py, lu = res
        self.assertIsNone(py.get('err'))
        self.assertEqual(codes_of(py['lines']), codes_of(lu['lines']))
        self.assertEqual(norm(py['answers']), norm(lu['answers']))
        return py

    def test_sh5_app(self):
        A, L = {'t1': [1, 30, 0], 't2': [1, 40, 0]}, {'t1': [0, None, 0], 't2': [1, 40, 0]}
        steps = [{'op': 'req', 'secs': 3600},  # the module is not running: refused
                 {'op': 'tick', 'now': 100, 'wall': W0, 'probes': A},
                 {'op': 'file', 'name': 'shadow.json'}, {'op': 'file', 'name': 'shadow.json', 'where': 'conf'},
                 {'op': 'tick', 'now': 102, 'wall': W0 + 2, 'probes': A}]
        t, w = 104, W0 + 4
        for p, d in ((L, []), (L, []), (L, ['t1']), (A, [])):
            steps.append({'op': 'tick', 'now': t, 'wall': w, 'probes': p, 'dead': d})
            t, w = t + 2, w + 2
        steps += [{'op': 'get'}, {'op': 'status'}]
        case = {'now': 100, 'wall': W0, 'mode': 'off', 'settings': {}, 'steps': steps}
        py = self.run_both(case)
        ans = py['answers']
        self.assertEqual(ans[0], {'done': False, 'code': None, 'why': 'mode'})
        self.assertEqual(ans[2]['b'][0]['o'], 1)  # the first tick of the hour: the RAM store
        self.assertEqual(ans[3]['b'][0]['h'], ans[2]['b'][0]['h'])  # and the flash copy at once (the first write of this daemon)
        g = ans[-2]['shadow']
        self.assertEqual(g['d1']['v'], 1)
        self.assertEqual(g['d1']['m']['prod']['det'], 1)
        self.assertEqual(g['d1']['m']['ewma']['lead'], 2.0)
        self.assertTrue(g['on'])
        stt = ans[-1]
        self.assertEqual(stt['settings'], {'shadow': 1, 'shadow_days': 7})
        self.assertEqual(stt['shadow']['k'], g['k'])

    def test_sh5_run_off_guard_bad(self):
        A = {'t1': [1, 30, 0]}
        steps = [{'op': 'req', 'secs': 3600}, {'op': 'tick', 'now': 10, 'wall': W0, 'probes': A},
                 {'op': 'get'},
                 {'op': 'req', 'secs': 999999}, {'op': 'tick', 'now': 12, 'wall': W0 + 2, 'probes': A},  # a restart: 641 restart + 640
                 {'op': 'req', 'stop': True}, {'op': 'tick', 'now': 14, 'wall': W0 + 4, 'probes': A},
                 {'op': 'req', 'secs': 600}, {'op': 'tick', 'now': 16, 'wall': W0 + 6, 'probes': A},
                 {'op': 'tick', 'now': 18, 'wall': W0 + 606, 'probes': A},  # the run reached its end: 641 done
                 {'op': 'req', 'secs': 600}, {'op': 'tick', 'now': 20, 'wall': W0 + 608, 'probes': A},
                 {'op': 'set', 'k': 'shadow', 'v': 0}, {'op': 'tick', 'now': 22, 'wall': W0 + 610, 'probes': A},  # off: 641 off
                 {'op': 'tick', 'now': 24, 'wall': W0 + 612, 'probes': A}, {'op': 'req', 'secs': 600},
                 {'op': 'set', 'k': 'shadow', 'v': 1}]
        for i in range(11):  # 11 steps of 40 ms: the CPU guard pauses the shadow (642)
            steps.append({'op': 'tick', 'now': 30 + i, 'wall': W0 + 700 + i, 'probes': A, 'cost_us': 40000})
        steps += [{'op': 'status'}, {'op': 'tick', 'now': 50, 'wall': W0 + 720, 'probes': A},
                  {'op': 'fresh'}, {'op': 'write', 'name': 'shadow.json', 'text': '{broken'},
                  {'op': 'tick', 'now': 60, 'wall': W0 + 730, 'probes': A}, {'op': 'get'}]
        case = {'now': 10, 'wall': W0, 'mode': 'on', 'settings': {}, 'steps': steps}
        py = self.run_both(case)
        ans = py['answers']
        self.assertEqual(ans[0], {'done': True, 'code': None, 'why': None, 'secs': 3600})
        self.assertEqual(ans[2]['shadow']['run']['left'], 3600)
        self.assertEqual(ans[3]['secs'], SH.RUN[2])
        self.assertEqual(ans[15], {'done': False, 'code': None, 'why': 'off'})
        self.assertEqual(codes_of(py['lines']), ['VPN-OWN-640', 'VPN-OWN-641', 'VPN-OWN-640', 'VPN-OWN-641', 'VPN-OWN-640',
                                                 'VPN-OWN-641', 'VPN-OWN-640', 'VPN-OWN-641', 'VPN-OWN-642', 'VPN-OWN-643'])
        stops = [ln for ln in py['lines'] if 'VPN-OWN-641' in ln]
        self.assertEqual([('stop=restart' in stops[0]), ('stop=owner' in stops[1]), ('stop=done' in stops[2]), ('stop=off' in stops[3])],
                         [True, True, True, True])
        stt = ans[-6]
        self.assertIsNotNone(stt['shadow']['paused'])
        self.assertEqual(ans[-1]['shadow']['last']['stop'], 'off')  # the damaged RAM file (643): the flash copy is taken


class ShadowWiring(unittest.TestCase):
    def test_sh6_wiring(self):
        py = (LIBPY / 'ov_main.py').read_text(encoding='utf-8')
        lu = (LIBLUA / 'ov_main.lua').read_text(encoding='utf-8')
        i = py.index('act, st = ov_provctl.decide_providers(model, st, probes, now, cfg, wan, facts)')  # a12-111 item 31: = ov_ctl.decide without a reserve
        self.assertIn("if self._daemon:", py[i:i + 600])
        self.assertIn("ov_shadowd.tick(self, probes, act, now, cfg, wan, info['late'])", py[i:i + 600])
        j = lu.index('act,st=PC.decide_providers(model,st,probes,now,cfg,wan,facts)')
        self.assertIn('if self.daemon then SHD.tick(self,probes,act,now,cfg,wan,info.late) end', lu[j:j + 300])
        for s in ("action == 'shadow_get'", "('shadow_run', 'shadow_stop')", 'ov_shadowd.status(self, st)'):
            self.assertIn(s, py)
        for s in ("action=='shadow_get'", "action=='shadow_run' or action=='shadow_stop'", 'SHD.status(self,st)'):
            self.assertIn(s, lu)
        for k in SHD.KEYS:
            self.assertIn(k, ov_main.App.PAGE_SAVE)
            self.assertIn(k, ov_main.App.RELOAD_KEYS)
            self.assertIn(k, ov_main.SETTINGS)
        self.assertEqual((ov_main.SETTINGS['shadow'], ov_main.SETTINGS['shadow_days']), (1, 7))  # on by default (science always on)
        self.assertEqual((ov_main.MIN_SETTING['shadow_days'], ov_main.MAX_SETTING['shadow_days'], ov_main.MAX_SETTING['shadow']), (1, 30, 1))
        for key in ('OWN-SHADOW-RUN-START', 'OWN-SHADOW-RUN-DONE', 'OWN-SHADOW-PAUSED', 'OWN-SHADOW-STORE-BAD'):
            self.assertTrue(ov_codes.code(key).startswith('VPN-OWN-64'))
        codes_lua = (LIBLUA / 'ov_codes.lua').read_text(encoding='utf-8')
        for c in ('VPN-OWN-640', 'VPN-OWN-641', 'VPN-OWN-642', 'VPN-OWN-643'):
            self.assertIn('"%s"' % c, codes_lua)
        rec = {r['code']: r for r in json.loads((ROUTER.parent / 'vendor' / 'errors' / 'errors.VPN.json').read_text(encoding='utf-8'))['codes']}
        for n in ('640', '641', '642', '643'):  # a13-149 texts: each has a whole sentence as its title (errdb_own.title), no hand-made one
            t = rec['VPN-OWN-' + n]['title']
            self.assertTrue(ov_codes.CODES['VPN-OWN-' + n]['ru'].startswith(t['ru']) and ov_codes.CODES['VPN-OWN-' + n]['en'].startswith(t['en']), n)
            self.assertNotIn('…', t['ru'] + t['en'])
        ui = (ROUTER / 'ui' / 'shadow.js').read_text(encoding='utf-8')
        for s in ("'shadow_get'", "'shadow_run'", "'shadow_stop'", "B['sh.shadow']", 'Сравнение методов', 'Запустить сравнение на 1 час',
                  'Экспорт CSV'):
            self.assertIn(s, ui)
        shell = (ROUTER / 'ui' / 'shell.js').read_text(encoding='utf-8')
        self.assertIn('data-b="sh.shadow"', shell)
        views = (ROUTER / 'ui' / 'views.js').read_text(encoding='utf-8')
        self.assertIn('shadow:function(){shadowAct(a,e);}', views)
        tab = (ROUTER / 'ui' / 'settings_table.js').read_text(encoding='utf-8')
        self.assertIn("{id:'shadow',", tab)
        self.assertIn("{id:'shadow_days',", tab)
        build = (ROUTER / 'build_sidebar_ui.py').read_text(encoding='utf-8')
        self.assertIn("'shadow.js'", build)


class ShadowCost(unittest.TestCase):
    def test_sh7_cost(self):
        """The cost on this host: one step over 16 tunnels (all five methods, a probe each), the store at its bound (30 days of hourly
        buckets with every method counted + 200 events). The router (MT3000, 1.3 GHz A53) is ~5-10 x slower than a laptop core."""
        probes = {('t%02d' % i): {'ok': i % 5 != 0, 'rtt': 30 + i, 'txnorx': False} for i in range(SH.TUNNELS)}
        sh = SH.new()
        n = 2000
        t0 = time.process_time()
        for k in range(n):
            sh, _e, _v = SH.step(sh, float(k), probes, [], 3)
        us = (time.process_time() - t0) * 1e6 / n
        store = SH.clean(None)[0]
        for h in range(30 * 24):
            store['b'].append({'h': 500000 + h, 'o': 1, 'v': 99, 'm': {m: [999, 99999, 999, 999, 999] for m in SH.METHODS}})
        store['e'] = [[W0, 't16', 'cusum_loss', 'miss', -600]] * SH.EVENTS
        size = len(json.dumps(store, separators=(',', ':')))
        sh_size = len(json.dumps(sh, separators=(',', ':')))
        print('\nSH-7 cost (Python on this host): %.0f us per step of 16 tunnels; store at its bound %d bytes; method state %d bytes'
              % (us, size, sh_size))
        self.assertLess(us, SH.BUDGET_US / 5)  # a fifth of the router budget on the host
        self.assertLess(size, 200000)
        self.assertLess(sh_size, 8000)


if __name__ == '__main__':
    unittest.main()
