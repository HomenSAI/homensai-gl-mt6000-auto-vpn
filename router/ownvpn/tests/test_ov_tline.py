# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-112 stats (owner 02.12 14:04: «статистика работы за сутки: на каком канале, на каком провайдере, сколько
времени, сколько перерывов»): the 24-hour timeline ov_tline.
- the buckets: the seconds of every tick go to the 5-minute bucket of the wall clock (carrier key when the probe answered, d when not),
  a bucket roll, 288 kept (the oldest dropped), a gap > MAX_DT not counted, an unsynchronised clock never bucketed, a clock set back;
- the losses: n counted once per loss (with its first accounted second), m = the longest (an ongoing one across buckets);
- a daemon restart: saved -> JSON -> clean keeps the buckets and the ongoing loss, the first tick after it adds no time;
- clean: damaged input dropped (bad keys, out-of-range numbers, unordered buckets, the Lua JSON quirk {} for an empty list);
- the sample of the pair (provider, protocol, bridge, reserve, WAN down = no internet);
- the daemon side: RAM every RAM_EVERY s / at a bucket roll, flash every FLASH_EVERY s, status field `timeline`.
Python is the reference; the Lua twin (lua/ov_tline.lua, driver ov_driver_tline.lua) must answer alike."""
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
import ov_tline as T  # noqa: E402

LUA = shutil.which('lua5.1')
W0 = 1764666000  # a wall clock on a bucket border (300 | W0)
K1 = 'NordVPN|wg|0|0'
K2 = 'NordVPN|ovpn|1|0'
K3 = 'Proton|wg|0|1'


def run_lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_tline.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', timeout=60)
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-1500:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


def norm(x):
    if isinstance(x, dict):
        if not x:
            return []
        return {k: norm(v) for k, v in x.items() if v is not None}
    if isinstance(x, list):
        return [norm(v) for v in x]
    return x


def seq_py(steps, wall):
    tl = T.new()
    for st in steps:
        if st.get('restart'):
            tl = T.clean(json.loads(json.dumps(T.saved(tl))))
        else:
            T.tick(tl, st['m'], st.get('w'), st.get('s'))
    return {'saved': T.saved(tl), 'view': T.view(tl, wall)}


def run(m0, w0, n, step, smp):
    """n ticks every step s from (m0, w0) with the same sample."""
    return [{'m': m0 + i * step, 'w': w0 + i * step, 's': smp} for i in range(n)]


CASES = {
    # 10 min on K1 (two buckets), the first tick adds nothing
    'roll': (run(1000, W0, 121, 5, {'key': K1, 'ok': True}), W0 + 600),
    # 1 min up, 2 min loss crossing a bucket border, 1 min up on the bridge
    'loss': (run(1000, W0 + 240, 13, 5, {'key': K1, 'ok': True})[:12] + run(1060, W0 + 300, 25, 5, {'key': K1, 'ok': False})[:24]
             + run(1180, W0 + 420, 13, 5, {'key': K2, 'ok': True}), W0 + 600),
    # two separate losses in one bucket
    'two': ([{'m': 0, 'w': W0, 's': {'key': K1, 'ok': True}}, {'m': 10, 'w': W0 + 10, 's': {'key': K1, 'ok': False}},
             {'m': 20, 'w': W0 + 20, 's': {'key': K1, 'ok': False}}, {'m': 30, 'w': W0 + 30, 's': {'key': K3, 'ok': True}},
             {'m': 40, 'w': W0 + 40, 's': {'key': K3, 'ok': False}}, {'m': 47, 'w': W0 + 47, 's': {'key': K3, 'ok': True}}], W0 + 60),
    # a gap > MAX_DT is not counted; an unsynchronised clock is not bucketed; None = the module carries nothing
    'gaps': ([{'m': 0, 'w': W0, 's': {'key': K1, 'ok': True}}, {'m': 10, 'w': W0 + 10, 's': {'key': K1, 'ok': True}},
              {'m': 500, 'w': W0 + 500, 's': {'key': K1, 'ok': True}}, {'m': 510, 'w': None, 's': {'key': K1, 'ok': True}},
              {'m': 520, 'w': W0 + 520, 's': {'key': K1, 'ok': True}}, {'m': 530, 'w': W0 + 530, 's': None},
              {'m': 540, 'w': W0 + 540, 's': {'key': K1, 'ok': True}}], W0 + 600),
    # a daemon restart in the middle of a loss: the buckets and the ongoing loss survive, the first tick after it adds nothing
    'restart': ([{'m': 0, 'w': W0, 's': {'key': K1, 'ok': True}}, {'m': 30, 'w': W0 + 30, 's': {'key': K1, 'ok': True}},
                 {'m': 40, 'w': W0 + 40, 's': {'key': K1, 'ok': False}}, {'m': 50, 'w': W0 + 50, 's': {'key': K1, 'ok': False}},
                 {'restart': True}, {'m': 3, 'w': W0 + 70, 's': {'key': K1, 'ok': False}},
                 {'m': 13, 'w': W0 + 80, 's': {'key': K1, 'ok': False}}, {'m': 23, 'w': W0 + 90, 's': {'key': K1, 'ok': True}},
                 {'restart': True}, {'m': 100, 'w': W0 + 400, 's': {'key': K1, 'ok': True}},
                 {'m': 110, 'w': W0 + 410, 's': {'key': K1, 'ok': True}}], W0 + 600),
    # a clock set back stays in the newest bucket; a bad key falls back to ?|?|0|0
    'back': ([{'m': 0, 'w': W0 + 400, 's': {'key': K1, 'ok': True}}, {'m': 10, 'w': W0 + 10, 's': {'key': K1, 'ok': True}},
              {'m': 20, 'w': W0 + 20, 's': {'key': 'x|y', 'ok': True}}], W0 + 600),
    # 290 buckets: the oldest two dropped (KEEP = 288); the view = the last 24 h of the wall given
    'keep': ([{'m': i * 60, 'w': W0 + i * 300, 's': {'key': K1, 'ok': True}} for i in range(290)], W0 + 289 * 300),
    'keepview': ([{'m': i * 60, 'w': W0 + i * 300, 's': {'key': K1, 'ok': True}} for i in range(20)], W0 + 320 * 300),
    # a12-113 (review A MED-1): fails_needed = 2 - one lost probe is no loss (its seconds go to the carrier), two in a row are one loss
    # with both ticks' seconds; a skipped carrier probe neither breaks nor advances the run (a confirmed loss goes on through it)
    'need': ([{'m': i * 10, 'w': W0 + i * 10, 's': dict(x, key=K1, need=2)} for i, x in enumerate([
        {'ok': True}, {'ok': False}, {'ok': True}, {'ok': False}, {'ok': False}, {'ok': False, 'skip': True}, {'ok': True},
        {'ok': False, 'skip': True}, {'ok': False}, {'ok': True}, {'ok': False}, {'ok': False, 'skip': True}, {'ok': False},
        {'ok': True}])], W0 + 200),
}

CLEAN = [0, [], {'v': 2, 'b': []}, {'v': 1, 'b': {}}, {'v': 1, 'b': [[5, 1, 1, 1, {K1: 10}], [4, 0, 0, 0, {}], [6, 999, 0, 0, {}],
         [7, 0, 0, 0, {'bad key': 3, K2: 0, K3: 20}], [8, 0, 0, 0, []], [9, 1.5, 0, 0, {}], 'x', [10, 0, 0, 0]], 'dn': 7},
         {'v': 1, 'b': [[1, 0, 0, 0, {}], [400, 0, 0, 0, {K1: 1}]], 'dn': -1}, {'v': 1, 'b': [[1, 0, True, 0, {}]], 'dn': 1.5}]

KEYS = [['NordVPN', 'wg', False, False], ['Proton VPN', 'ovpn', True, True], [None, None, False, False],
        ['a|b<script>', 'x', True, False], ['Ж' * 3 + 'Surfshark', 'wg', False, True], ['x' * 40, 'ovpn', False, False]]


def model(on=None, active='t1'):
    pair = {'id': 'c1', 'role': 'pair', 'active': active, 'members': ['t1', 'v1']}
    if on:
        pair['on'] = on
    return {'channels': [pair, {'id': 'c2', 'role': 'lane', 'active': 't9', 'members': ['t9']}]}


SAMPLES = [
    {'model': model(), 'view': {'wan': 'up', 'bridge': None, 'channels': {'c1': {'carrier': 't1', 'ok': True}},
                                'tunnels': {'t1': {'proto': 'wg'}}}, 'prov': {'t1': 'NordVPN'}},
    {'model': model(active='v1'), 'view': {'wan': 'up', 'bridge': 't1', 'channels': {'c1': {'carrier': 'v1', 'ok': True}},
                                           'tunnels': {'v1': {'proto': 'ovpn'}}}, 'prov': {'v1': 'NordVPN'}},
    {'model': model(on='reserve', active='r1'), 'view': {'wan': 'down', 'bridge': None, 'channels': {'c1': {'carrier': 'r1', 'ok': True}},
                                                         'tunnels': {'r1': {'proto': 'wg'}}}, 'prov': {'r1': 'Proton'}},
    {'model': model(), 'view': {'wan': 'up', 'bridge': None, 'channels': {'c1': {'carrier': 't1', 'ok': False}},
                                'tunnels': {'t1': {'proto': 'wg'}}}},
    {'model': model(active='boom'), 'view': {'wan': 'up', 'bridge': None, 'channels': {}, 'tunnels': {}}},
    {'model': {'channels': [{'id': 'c1', 'role': 'pair', 'members': ['t1']}]}, 'view': {}},
    {'model': model(active='v1'), 'view': {'wan': 'up', 'bridge': None, 'channels': {'c1': {'carrier': 'v1', 'ok': False, 'skip': True}},
                                           'tunnels': {'v1': {'proto': 'ovpn'}}}, 'prov': {'v1': 'NordVPN'}},
    {'model': model(active='v1'), 'view': {'wan': 'down', 'bridge': None, 'channels': {'c1': {'carrier': 'v1', 'ok': False, 'skip': True}},
                                           'tunnels': {'v1': {'proto': 'ovpn'}}}, 'prov': {'v1': 'NordVPN'}},
]


def sample_py(x):
    def prov(_, tid):
        if tid == 'boom':
            raise KeyError(tid)
        return (x.get('prov') or {}).get(tid)
    return T.sample(x['model'], x['view'], {}, prov)


class Buckets(unittest.TestCase):
    def both(self, steps, wall):
        a = seq_py(steps, wall)
        if LUA:
            self.assertEqual(norm(a), norm(run_lua({'op': 'seq', 'steps': steps, 'wall': wall})))
        return a

    def test_audit149_gap_ends_the_loss(self):
        """a13-149 (audit A6): not-ok samples on both sides of an hour without samples are two observed losses, never one with an invented start"""
        w = W0 + 3000
        bad = {'key': K1, 'ok': False, 'need': 3}
        r = self.both([{'m': i, 'w': w + i, 's': bad} for i in (0, 10, 20, 3620, 3630)], w + 3630)
        self.assertIsNone(r['view']['dn'])  # one more not-ok tick is needed to call it a loss again
        r = self.both([{'m': i, 'w': w + i, 's': bad} for i in (0, 10, 20, 3620, 3630, 3640)], w + 3640)
        self.assertEqual(r['view']['dn'], 20)
        self.assertEqual([x[1:4] for x in r['saved']['b']], [[20, 1, 20], [20, 1, 20]])
        # the module was off for an hour with a loss open: the same after the restart; a quick restart goes on with it (test_restart)
        st = [{'m': i, 'w': w + i, 's': {'key': K1, 'ok': False}} for i in (0, 10)]
        r = self.both(st + [{'restart': True}] + [{'m': i, 'w': w + 3600 + i, 's': {'key': K1, 'ok': False}} for i in (20, 30)], w + 3630)
        self.assertEqual(r['view']['dn'], 10)

    def test_149r5_restart_after_a_gap_inside_one_bucket(self):
        """Codex r5 #14: a restart 200 s after the last sample of an open loss (the same or the next 5-minute bucket) never extends it"""
        bad = {'key': K1, 'ok': False}
        for gap, dn in ((60, 20), (200, 10)):
            r = self.both([{'m': 0, 'w': W0, 's': bad}, {'m': 10, 'w': W0 + 10, 's': bad}, {'restart': True},
                           {'m': 5, 'w': W0 + 10 + gap, 's': bad}, {'m': 15, 'w': W0 + 20 + gap, 's': bad}], W0 + 20 + gap)
            self.assertEqual(r['view']['dn'], dn, gap)

    def test_audit149_clock_back(self):
        """a13-149 (audit A5): the clock set back by an hour - the buckets stay in the last 24 h, no second counted twice"""
        ok = {'key': K1, 'ok': True}
        steps = [{'m': i * 60, 'w': W0 + i * 60, 's': ok} for i in range(0, 121)]
        steps += [{'m': 7200 + i * 60, 'w': W0 + 3600 + i * 60, 's': ok} for i in range(1, 11)]
        r = self.both(steps, W0 + 4200)
        self.assertEqual(sum(sum(x[4].values()) for x in r['view']['b']), 130 * 60)
        idx = [x[0] for x in r['saved']['b']]
        self.assertEqual((idx, idx[-1]), (sorted(set(idx)), (W0 + 4200) // 300))

    def test_roll(self):
        r = seq_py(*CASES['roll'])
        b = r['saved']['b']
        self.assertEqual([x[0] for x in b], [W0 // 300, W0 // 300 + 1, W0 // 300 + 2])
        self.assertEqual(b[0][4], {K1: 295})  # the first tick adds nothing; the next 59 ticks on the first bucket = 295 s
        self.assertEqual(sum(sum(x[4].values()) for x in b), 600)
        self.assertEqual([x[1:4] for x in b], [[0, 0, 0]] * 3)
        self.assertEqual(r['view']['now'], W0 // 300 + 2)
        self.assertEqual(r['view']['bucket'], 300)

    def test_loss_across_buckets(self):
        b = seq_py(*CASES['loss'])['saved']['b']
        self.assertEqual(len(b), 2)
        self.assertEqual(b[0][4], {K1: 55})
        self.assertEqual(b[1][1:4], [120, 1, 120])  # the loss begins in bucket 1 (its first accounted second there) and lasts 120 s
        self.assertEqual(b[1][4], {K2: 65})  # a tick's sample is the state of the seconds since the previous tick

    def test_two_losses(self):
        b = seq_py(*CASES['two'])['saved']['b']
        self.assertEqual(b[0][1:4], [30, 2, 20])  # 10..30 down (20 s), 30..40 down again (a new loss, 10 s): a sample covers the seconds before it
        self.assertEqual(b[0][4], {K3: 17})  # the first tick adds nothing

    def test_gaps(self):
        r = seq_py(*CASES['gaps'])
        self.assertEqual(sum(sum(x[4].values()) for x in r['saved']['b']), 10 + 10 + 10)
        self.assertIsNone(r['saved']['dn'])

    def test_need_and_skip(self):
        b = seq_py(*CASES['need'])['saved']['b']
        self.assertEqual(len(b), 1)
        # losses: 30..50 (2 ticks, 20 s) + the skipped tick 50..60 inside it; 100..130 (not-ok, skip, not-ok = 30 s): 2 losses, 60 s
        self.assertEqual(b[0][1:4], [60, 2, 30])
        self.assertEqual(b[0][4], {K1: 20 + 10 + 30 + 10})  # 0..20 (one lost probe), 60..70, 70..100 (skip + one lost), 130..140

    def test_restart(self):
        r = seq_py(*CASES['restart'])
        b = r['saved']['b']
        self.assertEqual(b[0][4], {K1: 30 + 10})
        self.assertEqual(b[0][1:4], [20 + 10, 1, 30])  # one loss: 20 s before the restart + 10 s after (the restart tick adds nothing)
        self.assertEqual(b[-1][4], {K1: 10})

    def test_back_and_bad_key(self):
        b = seq_py(*CASES['back'])['saved']['b']
        self.assertEqual(len(b), 1)
        self.assertEqual(b[0][0], (W0 + 400) // 300)
        self.assertEqual(b[0][4], {K1: 10, '?|?|0|0': 10})

    def test_keep(self):
        r = seq_py(*CASES['keep'])
        self.assertEqual(len(r['saved']['b']), 288)
        self.assertEqual(r['saved']['b'][0][0], W0 // 300 + 2)
        self.assertEqual(len(r['view']['b']), 288)
        self.assertEqual(seq_py(*CASES['keepview'])['view']['b'], [])  # 300 buckets later: nothing of the last 24 h

    def test_clean(self):
        out = [T.saved(T.clean(x)) for x in CLEAN]
        self.assertEqual(out[0], {'v': 1, 'b': [], 'dn': None})
        self.assertEqual(out[4]['b'], [[5, 1, 1, 1, {K1: 10}], [7, 0, 0, 0, {K3: 20}], [8, 0, 0, 0, {}]])
        self.assertEqual(out[4]['dn'], 7)
        self.assertEqual(out[5]['b'], [[400, 0, 0, 0, {K1: 1}]])
        self.assertIsNone(out[5]['dn'])
        self.assertEqual(out[6], {'v': 1, 'b': [], 'dn': None})

    def test_keys(self):
        k = [T.key(*x) for x in KEYS]
        self.assertEqual(k[:4], ['NordVPN|wg|0|0', 'Proton VPN|ovpn|1|1', '?|?|0|0', 'abscript|?|1|0'])
        for x in k:
            self.assertTrue(T._KEY.match(x), x)

    def test_sample(self):
        s = [sample_py(x) for x in SAMPLES]
        self.assertEqual(s[0], {'key': 'NordVPN|wg|0|0', 'ok': True})
        self.assertEqual(s[1], {'key': 'NordVPN|ovpn|1|0', 'ok': True})
        self.assertEqual(s[2], {'key': 'Proton|wg|0|1', 'ok': False})  # the WAN is down: no internet
        self.assertEqual(s[3]['ok'], False)
        self.assertNotIn('skip', s[3])
        self.assertTrue(s[6]['skip'])  # a12-113: the carrier left out of the tick's probes
        self.assertNotIn('skip', s[7])  # the WAN is down: a verdict (no internet)
        self.assertEqual(s[4], {'key': '?|?|0|0', 'ok': False})
        self.assertIsNone(s[5])


class FakeCtx:
    def __init__(self):
        self.w = W0

    def wall(self):
        return self.w


class FakeApp:
    def __init__(self, d):
        self.d = Path(d)
        self.ctx = FakeCtx()
        self.synced = True

    def r(self, n):
        return str(self.d / 'ram' / n)

    def p(self, n):
        return str(self.d / 'flash' / n)

    def clock_synced(self):
        return self.synced


class Daemon(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.tmp, 'ram'))
        os.makedirs(os.path.join(self.tmp, 'flash'))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_observe_cadence_and_status(self):
        import ov_prov
        app = FakeApp(self.tmp)
        m = {'channels': [{'id': 'c1', 'role': 'pair', 'active': 't1', 'members': ['t1']}], 'tunnels': [], 'servers': [], 'openvpn': []}
        orig = ov_prov.provider_of_tunnel
        ov_prov.provider_of_tunnel = lambda model, tid: 'NordVPN'
        try:
            v = {'wan': 'up', 'bridge': None, 'channels': {'c1': {'carrier': 't1', 'ok': True}}, 'tunnels': {'t1': {'proto': 'wg'}}}
            ram, fl = Path(app.r(T.FILE)), Path(app.p(T.FILE))
            for i in range(0, 50, 5):  # 45 s: the first bucket was created -> RAM written at once; flash not yet (FLASH_EVERY)
                app.ctx.w = W0 + i
                T.observe(app, m, v, {}, 100 + i)
            self.assertTrue(ram.exists())
            self.assertFalse(fl.exists())
            app.ctx.w = W0 + 3700
            T.observe(app, m, v, {}, 100 + 3700)
            self.assertTrue(fl.exists())
            st = {}
            T.status(app, st)
            self.assertEqual(st['timeline']['b'][0][4], {K1: 45})
            self.assertEqual(st['timeline']['now'], (W0 + 3700) // 300)
            # a new daemon reads the RAM copy back (the restart), its first tick adds nothing
            app2 = FakeApp(self.tmp)
            app2.ctx.w = W0 + 3710
            T.observe(app2, m, v, {}, 5)
            self.assertEqual(app2._tline['b'][0][4], {K1: 45})
            app2.synced = False
            T.observe(app2, m, v, {}, 10)
            self.assertEqual(len(app2._tline['b']), 2)
        finally:
            ov_prov.provider_of_tunnel = orig

    def test_reboot_no_stale_loss(self):
        """a12-113 (review A LOW-1): only the flash copy (a reboot) - its ongoing loss is dropped; the RAM copy (a daemon restart) keeps it."""
        import ov_exec
        app = FakeApp(self.tmp)
        saved = {'v': 1, 'b': [[W0 // 300, 20, 1, 20, {K1: 10}]], 'dn': 20}
        ov_exec.write_json(app.p(T.FILE), saved, sync=False)
        self.assertIsNone(T._read(app)['dn'])
        self.assertEqual(T._read(app)['b'], saved['b'])
        ov_exec.write_json(app.r(T.FILE), saved, sync=False)
        self.assertEqual(T._read(app)['dn'], 20)

    def test_observe_need_from_settings(self):
        """a12-113: observe passes the daemon's fails_needed - one lost probe of the pair is no loss."""
        import ov_prov
        app = FakeApp(self.tmp)
        app.settings = {'fails_needed': 2}
        m = {'channels': [{'id': 'c1', 'role': 'pair', 'active': 't1', 'members': ['t1']}], 'tunnels': [], 'servers': [], 'openvpn': []}
        orig = ov_prov.provider_of_tunnel
        ov_prov.provider_of_tunnel = lambda model, tid: 'NordVPN'
        try:
            for i, ok in enumerate([True, False, True]):
                app.ctx.w = W0 + i * 10
                T.observe(app, m, {'wan': 'up', 'bridge': None, 'channels': {'c1': {'carrier': 't1', 'ok': ok}},
                                   'tunnels': {'t1': {'proto': 'wg'}}}, {}, 100 + i * 10)
            self.assertEqual(app._tline['b'][0][1:], [0, 0, 0, {K1: 20}])
        finally:
            ov_prov.provider_of_tunnel = orig


    def test_status_reads_the_daemon_memory(self):
        """a13-137 O12: the daemon's status (the core state) takes the timeline of its memory (this tick), never the RAM copy written at
        most every RAM_EVERY s; another process (no memory) reads the copy. Both twins."""
        import ov_exec
        ram = {'v': 1, 'b': [[W0 // 300, 0, 0, 0, {K1: 30}]], 'dn': None}
        mem = {'v': 1, 'b': [[W0 // 300, 25, 1, 25, {K1: 30}]], 'dn': 25}
        os.makedirs(os.path.join(self.tmp, 'lua'))
        ov_exec.write_json(os.path.join(self.tmp, 'ram', T.FILE), ram, sync=False)
        app = FakeApp(self.tmp)
        st = {}
        T.status(app, st)
        self.assertEqual((st['timeline']['b'][0][1], st['timeline']['dn']), (0, None), 'no memory: the RAM copy')
        app._tline = T.clean(mem)
        T.status(app, st)
        self.assertEqual((st['timeline']['b'][0][1], st['timeline']['dn']), (25, 25), 'the daemon: its memory')
        if LUA:
            for m, want in ((None, (0, None)), (mem, (25, 25))):
                got = run_lua({'op': 'status', 'dir': os.path.join(self.tmp, 'lua'), 'ram': ram, 'mem': m, 'wall': W0 + 10})
                self.assertEqual((got['b'][0][1], got.get('dn')), want, 'lua')


@unittest.skipUnless(LUA, 'lua5.1 not installed')
class Twin(unittest.TestCase):
    def test_seq(self):
        for name, (steps, wall) in CASES.items():
            with self.subTest(name):
                self.assertEqual(norm(run_lua({'op': 'seq', 'steps': steps, 'wall': wall})), norm(seq_py(steps, wall)))

    def test_clean(self):
        self.assertEqual(norm(run_lua({'op': 'clean', 'xs': CLEAN})), norm([T.saved(T.clean(x)) for x in CLEAN]))

    def test_keys(self):
        self.assertEqual(run_lua({'op': 'key', 'ks': KEYS}), [T.key(*x) for x in KEYS])

    def test_sample(self):
        self.assertEqual(norm(run_lua({'op': 'sample', 'xs': SAMPLES})), norm([sample_py(x) for x in SAMPLES]))


if __name__ == '__main__':
    unittest.main()
