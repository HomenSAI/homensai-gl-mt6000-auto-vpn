# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-117 stats (owner 03.12: traffic per 24 h, average / maximum speed per minute, histogram): ov_traffic.
- the minute buckets: the counter delta goes to the minute of the wall clock; first sample / gap > MAX_DT / counter reset / unsynced clock
  count nothing; 1440 kept; a clock set back stays in the newest bucket;
- the view: totals, average and maximum minute speed (Mbit/s), 144 bins of 10 minutes;
- clean: damaged input dropped; a restart keeps the buckets;
- read_counters: the sum of the fixed device names.
Python is the reference; the Lua twin (lua/ov_traffic.lua, driver ov_driver_traffic117.lua) must answer alike."""
import json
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
import ov_traffic as T  # noqa: E402

LUA = shutil.which('lua5.1')
W0 = 1764666000  # a minute border


def run_lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_traffic117.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', timeout=60)
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-1500:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


def norm(x):
    if isinstance(x, dict):
        return [] if not x else {k: norm(v) for k, v in x.items() if v is not None}
    if isinstance(x, list):
        return [norm(v) for v in x]
    if isinstance(x, float) and x == int(x):
        return int(x)
    return x


def seq_py(steps, wall):
    tr = T.new()
    for st in steps:
        if st.get('restart'):
            tr = T.clean(json.loads(json.dumps(T.saved(tr))))
        else:
            T.tick(tr, st['m'], st.get('w'), st['devs'])
    return {'saved': T.saved(tr), 'view': T.view(tr, wall)}


def both(steps, wall):
    a = seq_py(steps, wall)
    if LUA:
        b = run_lua({'op': 'seq', 'steps': steps, 'wall': wall})
        assert norm(a) == norm(b), (a, b)
    return a


def S(m, w, rx, tx):
    return {'m': m, 'w': w, 'devs': {'ovw1': [rx, tx]}}


class Traffic(unittest.TestCase):
    def test_basic_minute_bucket(self):
        r = both([S(100, W0, 0, 0), S(110, W0 + 10, 1000, 500), S(120, W0 + 20, 3000, 700)], W0 + 20)
        self.assertEqual(r['saved']['b'], [[W0 // 60, 3000, 700]])
        self.assertEqual(r['view']['dl'], 3000)
        self.assertEqual(r['view']['ul'], 700)
        self.assertEqual(r['view']['minutes'], 1)
        self.assertEqual(len(r['view']['bins']), 144)

    def test_first_sample_gap_reset_unsynced(self):
        steps = [S(100, W0, 5000, 5000),  # baseline only
                 S(110, W0 + 10, 6000, 5100),  # +1000 / +100
                 S(400, W0 + 300, 9000, 9000),  # a gap > MAX_DT: baseline moves, nothing counted
                 S(410, W0 + 310, 100, 100),  # counter reset: nothing
                 S(420, None, 5000, 5000),  # unsynced clock: nothing
                 S(430, W0 + 330, 5200, 5100)]  # +200 / +100
        r = both(steps, W0 + 330)
        self.assertEqual(r['view']['dl'], 1200)
        self.assertEqual(r['view']['ul'], 200)

    def test_speed_figures(self):
        # 7_500_000 bytes in a minute = 1 Mbit/s
        steps = [S(0, W0, 0, 0)]
        steps += [S(10 * i, W0 + 10 * i, 1250000 * i, 0) for i in range(1, 12)]  # two minutes at 1 Mbit/s
        r = both(steps, W0 + 119)
        self.assertEqual(r['view']['max_dl'], 1.0)
        self.assertEqual(r['view']['avg_dl'], 0.92)  # 110 s of traffic over 2 measured minutes
        self.assertEqual(r['view']['minutes'], 2)

    def test_keep_1440_and_clock_back(self):
        steps = [S(0, W0, 0, 0)]
        for i in range(1, 1500):
            steps.append(S(i * 60, W0 + i * 60, i * 100, 0))
        r = both(steps, W0 + 1499 * 60)
        self.assertEqual(len(r['saved']['b']), 1440)
        both([S(0, W0 + 600, 0, 0), S(10, W0 + 610, 10, 0), S(20, W0, 20, 0)], W0 + 610)

    def test_restart_keeps_buckets(self):
        r = both([S(0, W0, 0, 0), S(10, W0 + 10, 100, 10), {'restart': True}, S(20, W0 + 20, 5, 5), S(30, W0 + 30, 105, 15)], W0 + 30)
        self.assertEqual(r['saved']['b'], [[W0 // 60, 200, 20]])

    def test_clean_damaged(self):
        xs = [None, 5, {'v': 2, 'b': []}, {'v': 1, 'b': 'x'},
              {'v': 1, 'b': [[5, 1, 1], [4, 1, 1], [6, -1, 0], [7, 1, 1, 1], [8, 2, 3], ['a', 1, 1], [9, 2 ** 41, 0]]}]
        py = [T.saved(T.clean(x)) for x in xs]
        self.assertEqual(py[-1], {'v': 1, 'b': [[5, 1, 1], [8, 2, 3]], 'm': []})
        if LUA:
            self.assertEqual(norm(py), norm(run_lua({'op': 'clean', 'xs': xs})))

    def test_no_clock_view(self):
        v = T.view(T.new(), None)
        self.assertIsNone(v['now'])
        self.assertEqual(v['bins'], [])

    def test_read_counters(self):
        with tempfile.TemporaryDirectory() as d:
            for name, rx, tx in (('ovw1', 10, 1), ('ovo2', 20, 2), ('other', 99, 99)):
                p = Path(d) / name / 'statistics'
                p.mkdir(parents=True)
                (p / 'rx_bytes').write_text('%d\n' % rx)
                (p / 'tx_bytes').write_text('%d\n' % tx)
            self.assertEqual(T.read_devs(d), {'ovw1': [10, 1], 'ovo2': [20, 2]})
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(T.read_devs(d))

    def test_audit149_one_device_unreadable(self):
        """A3: one device missing from a sample never brings its whole history back as new traffic; the others go on"""
        r = both([{'m': 0, 'w': W0, 'devs': {'ovw1': [1000, 0], 'ovw2': [1000000, 0]}}, {'m': 2, 'w': W0 + 2, 'devs': {'ovw1': [1100, 100]}},
                  {'m': 4, 'w': W0 + 4, 'devs': {'ovw1': [1200, 200], 'ovw2': [1000050, 7]}}], W0 + 4)
        self.assertEqual((r['view']['dl'], r['view']['ul']), (250, 207))
        # away for longer than MAX_DT: a new baseline; a device recreated: only its own delta is lost
        steps = [{'m': 0, 'w': W0, 'devs': {'ovw1': [1000, 1000], 'ovw2': [500, 500]}}]
        steps += [{'m': i, 'w': W0 + i, 'devs': {'ovw1': [1000 + i, 1000]}} for i in range(60, 241, 60)]
        steps += [{'m': 250, 'w': W0 + 250, 'devs': {'ovw1': [10, 5], 'ovw2': [9000, 9000]}},
                  {'m': 260, 'w': W0 + 260, 'devs': {'ovw1': [15, 6], 'ovw2': [9003, 9000]}}]
        r = both(steps, W0 + 260)
        self.assertEqual((r['view']['dl'], r['view']['ul']), (240 + 8, 1))

    def test_audit149_measured_minutes(self):
        """A4: a gap is no measured time, an idle minute is one; the minutes survive a restart; an older file = the span as before"""
        r = both([S(0, W0, 0, 0), S(1, W0 + 1, 60000000, 0), S(3601, W0 + 3601, 70000000, 0)], W0 + 3601)
        self.assertEqual((r['view']['minutes'], r['view']['avg_dl'], r['view']['max_dl']), (1, 8.0, 8.0))
        idle = [S(i * 10, W0 + i * 10, 0, 0) for i in range(0, 361)]
        self.assertEqual(both(idle, W0 + 3600)['view']['minutes'], 61)  # a whole hour without traffic: measured
        cut = idle[:180] + [{'restart': True}] + idle[180:]
        self.assertEqual(both(cut, W0 + 3600)['view']['minutes'], 61)
        old = T.clean({'v': 1, 'b': [[W0 // 60 - 30, 600, 0]]})
        T.tick(old, 0, W0, {'ovw1': [0, 0]})
        T.tick(old, 10, W0 + 10, {'ovw1': [10, 0]})
        self.assertEqual(T.view(old, W0 + 10)['minutes'], 31)
        day = [S(i * 60, W0 + i * 60, i, 0) for i in range(0, 1600)]
        self.assertTrue(1430 <= both(day, W0 + 1599 * 60)['view']['minutes'] <= 1440)

    def test_149r5_coverage_edges(self):
        """Codex r5 #10 / #11: a gap stays a gap when its bytes reach the edge of the day; a tick with nothing to compare measures nothing"""
        steps = [S(i * 60, W0 + i * 60, i * 100, 0) for i in range(0, 61)]
        steps += [S(i * 60, W0 + i * 60, i * 100, 0) for i in range(1380, 1500)]  # 22 h without samples in between
        for end in range(1440, 1500, 7):
            v = both([s for s in steps if s['m'] <= end * 60], W0 + end * 60)['view']
            self.assertLessEqual(v['minutes'], 60 + end - 1380 + 1, end)
        r = both([{'m': i * 10, 'w': W0 + i * 10, 'devs': {'ovw%d' % (1 + i % 2 if i < 2 else 3 + i): [5, 5]}} for i in range(0, 4)], W0 + 30)
        self.assertEqual((r['view']['minutes'], r['view']['dl']), (0, 0))

    def test_149r6_only_the_minutes_of_these_24_hours(self):
        """Codex r6 #16: five measured minutes of yesterday that share a 10-minute group with the edge of the window are not counted"""
        lo = W0 // 60 - (W0 // 60) % 10
        steps = [S((i - 1) * 60, (lo + i - 1) * 60, i * 100, 0) for i in range(1, 7)]
        end = (lo + 1440 + 5) * 60  # the window starts at minute lo + 6
        v = both(steps, end)['view']
        self.assertEqual((v['minutes'], v['dl']), (0, 0))
        self.assertEqual(both(steps, (lo + 1440 + 2) * 60)['view']['minutes'], 3)

    def test_audit149_clock_back(self):
        """A5: the wall clock set back - the traffic stays visible, nothing counted twice, the peak not inflated"""
        for back in (120, 3600, 7200):
            steps = [S(i * 60, W0 + i * 60, i * 1000, 0) for i in range(0, 91)]
            steps += [S(90 * 60 + i * 60, W0 + 90 * 60 - back + i * 60, 90000 + i * 1000, 0) for i in range(1, 11)]
            v = both(steps, W0 + 100 * 60 - back)['view']
            self.assertEqual((v['dl'], v['max_dl']), (100000, T.view({'b': [[W0 // 60, 2000, 0]], 'm': []}, W0)['max_dl']), back)
        # a clock wrong only for a while: the history before it keeps its place
        steps = [S(i * 60, W0 + i * 60, i * 1000, 0) for i in range(0, 11)] + [S(660, W0 + 660 + 7200, 11000, 0), S(720, W0 + 720, 12000, 0)]
        r = both(steps, W0 + 720)
        self.assertEqual(r['view']['dl'], 12000)
        self.assertEqual([x[0] - W0 // 60 for x in r['saved']['b']], list(range(1, 11)) + [12])


if __name__ == '__main__':
    unittest.main()
