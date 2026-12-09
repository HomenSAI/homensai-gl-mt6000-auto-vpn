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
            T.tick(tr, st['m'], st.get('w'), st['rx'], st['tx'])
    return {'saved': T.saved(tr), 'view': T.view(tr, wall)}


def both(steps, wall):
    a = seq_py(steps, wall)
    if LUA:
        b = run_lua({'op': 'seq', 'steps': steps, 'wall': wall})
        assert norm(a) == norm(b), (a, b)
    return a


def S(m, w, rx, tx):
    return {'m': m, 'w': w, 'rx': rx, 'tx': tx}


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
        steps += [S(10 * i, W0 + 10 * i, 1250000 * i, 0) for i in range(1, 13)]  # two minutes at 1 Mbit/s
        r = both(steps, W0 + 119)
        self.assertEqual(r['view']['max_dl'], 1.0)
        self.assertEqual(r['view']['avg_dl'], 0.92)  # 11 of 12 steps carry bytes (the first is the baseline)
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
        self.assertEqual(py[-1], {'v': 1, 'b': [[5, 1, 1], [8, 2, 3]]})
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
            self.assertEqual(T.read_counters(d), (30, 3))
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(T.read_counters(d))


if __name__ == '__main__':
    unittest.main()
