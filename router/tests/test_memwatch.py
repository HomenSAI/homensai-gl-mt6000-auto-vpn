"""a12-70 A70-LEAK: memwatch.py, the Python twin of lua/mem_watch.lua (same options, codes and restart rule)."""
import gc
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / 'files' / 'usr' / 'lib' / 'homensai-vpn'
sys.path.insert(0, str(ROOT))
import memwatch  # noqa: E402


class Fake:
    def __init__(self, rss_kb):
        self.rss = rss_kb

    def read(self, path):
        return 'Name: python3\nVmRSS:\t %d kB\n' % self.rss if path == '/proc/self/status' else None


class MemWatchTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.logs = []

    def watch(self, rss_kb, config=None):
        fake = Fake(rss_kb)
        return fake, memwatch.Watch(self.dir.name, log=self.logs.append, wall=lambda: 1000.0, config=lambda: config, read=fake.read)

    def test_settings(self):
        s = memwatch.settings(None)
        self.assertEqual(s, {'enabled': True, 'heap_mb': 40, 'rss_mb': 64, 'growth_kb_h': 16 * 1024, 'heap_ceiling_mb': 80, 'rss_ceiling_mb': 128})
        s = memwatch.settings("config main 'main'\n\toption monitor_self_watch '0'\n\toption monitor_rss_limit_mb '80'\n\toption monitor_heap_limit_mb '3'\n")
        self.assertEqual(s, {'enabled': False, 'heap_mb': 40, 'rss_mb': 80, 'growth_kb_h': 16 * 1024, 'heap_ceiling_mb': 80, 'rss_ceiling_mb': 128})
        # a12-71 OPA-4: the growth and the ceilings are options; out of range -> default; a ceiling is never below the limit
        s = memwatch.settings("config main 'main'\n\toption monitor_growth_mb_h '40'\n\toption monitor_rss_ceiling_mb '200'\n\toption monitor_rss_limit_mb '150'\n")
        self.assertEqual((s['growth_kb_h'], s['rss_ceiling_mb'], s['rss_mb']), (40 * 1024, 200, 150))
        s = memwatch.settings("config main 'main'\n\toption monitor_growth_mb_h '0'\n\toption monitor_rss_ceiling_mb '10'\n\toption monitor_rss_limit_mb '150'\n")
        self.assertEqual((s['growth_kb_h'], s['rss_ceiling_mb']), (16 * 1024, 150), 'bad growth -> default; the ceiling is at least the limit')
        self.assertEqual(memwatch.settings("config main 'main'\n\toption monitor_growth_mb_h '513'\n")['growth_kb_h'], 16 * 1024)

    def test_restart_after_three_checks(self):
        fake, w = self.watch(130 * 1024)
        self.assertIsNone(w.tick(0))
        self.assertIsNone(w.tick(30))
        self.assertIsNone(w.tick(60))
        why = w.tick(120)
        self.assertIn('MONITOR-SELF-RESTART (VPN-MON-080)', why)
        self.assertIn('above the ceiling', why)
        self.assertIn('туннели', why)
        self.assertIn('tunnels', why)
        record = json.loads(Path(self.dir.name, memwatch.RECORD).read_text(encoding='utf-8'))
        self.assertEqual((record['number'], record['reason']), ('VPN-MON-080', 'ceiling'))

    def run_series(self, rss_of, minutes, config=None):
        """checks every 60 s for `minutes`; rss_of(minute) in KB; -> (the minute of the restart or None, the watch)"""
        fake, w = self.watch(rss_of(0), config)
        for minute in range(minutes + 1):
            fake.rss = rss_of(minute)
            if w.tick(minute * 60) is not None:
                return minute, w
        return None, w

    def test_a12_71_opa4_bounded_shelf_above_the_limit_is_left_alone(self):
        # the stand of 22.11: a ramp 28 -> 96 MB in 70 min, then a shelf of 78-110 MB (saw tooth) for hours - no restart
        def shelf(minute):
            if minute < 70:
                return int((28 + 68 * minute / 70) * 1024)
            return int((94 + 16 * (((minute * 7) % 23) / 23.0 - 0.5)) * 1024)  # 86..102 MB, a saw tooth
        minute, w = self.run_series(shelf, 8 * 60)
        self.assertIsNone(minute, 'the bounded shelf never restarts the monitor')
        self.assertEqual(len([l for l in self.logs if 'not needed' in l]), 1, 'named once')
        self.assertFalse(Path(self.dir.name, memwatch.RECORD).exists())

    def test_a12_71_opa4_sustained_growth_above_the_limit_restarts_after_the_settle_time(self):
        config = "config main 'main'\n\toption monitor_rss_ceiling_mb '400'\n"
        minute, w = self.run_series(lambda m: int((20 + 0.5 * m) * 1024), 400, config)  # +30 MB/h without end
        self.assertIsNotNone(minute)
        self.assertGreaterEqual(minute * 60, memwatch.SETTLE_S, 'not before the ramp to a shelf is over')
        record = json.loads(Path(self.dir.name, memwatch.RECORD).read_text(encoding='utf-8'))
        self.assertEqual(record['reason'], 'growth')
        self.assertGreaterEqual(record['growth_kb_h'], 16 * 1024)
        self.assertIn('sustained growth', w.restart)

    def test_a12_71_opa4_growth_option_is_the_threshold(self):
        config = "config main 'main'\n\toption monitor_rss_ceiling_mb '400'\n\toption monitor_growth_mb_h '40'\n"
        minute, w = self.run_series(lambda m: int((20 + 0.5 * m) * 1024), 400, config)  # 30 MB/h < 40 MB/h
        self.assertIsNone(minute)

    def test_a12_71_opa4_growth_slope(self):
        rows = [(m * 60, (100 + m * 0.5) * 1024) for m in range(0, 121)]
        self.assertAlmostEqual(memwatch.growth(rows, 120 * 60) / 1024, 30.0, places=3)
        self.assertIsNone(memwatch.growth(rows[:40], 39 * 60), 'a young process has no two windows')
        flat = [(m * 60, 90 * 1024) for m in range(0, 121)]
        self.assertAlmostEqual(memwatch.growth(flat, 120 * 60), 0.0)

    def test_dip_resets_and_switch_off(self):
        fake, w = self.watch(130 * 1024)
        w.tick(0); w.tick(60); fake.rss = 20 * 1024; w.tick(120); fake.rss = 130 * 1024
        self.assertIsNone(w.tick(180)); self.assertIsNone(w.tick(240)); self.assertIsNotNone(w.tick(300))
        fake, w = self.watch(90 * 1024, "config main 'main'\n\toption monitor_self_watch '0'\n")
        for i in range(10):
            self.assertIsNone(w.tick(i * 60))

    def test_one_restart_per_hour(self):
        fake, w = self.watch(130 * 1024)
        for i in range(4):
            w.tick(i * 60)
        self.assertIsNotNone(w.restart)
        w2 = memwatch.Watch(self.dir.name, log=self.logs.append, wall=lambda: 1600.0, config=lambda: None, read=fake.read)
        for i in range(6):
            self.assertIsNone(w2.tick(i * 60))
        self.assertIn('deferred', self.logs[-1])
        w3 = memwatch.Watch(self.dir.name, log=self.logs.append, wall=lambda: 1000.0 + 3601, config=lambda: None, read=fake.read)
        w3.tick(0); w3.tick(60)
        self.assertIsNotNone(w3.tick(120))
        self.assertEqual(memwatch.settings("config main 'main'\n\toption monitor_rss_limit_mb '20'\n")['rss_mb'], 64)
        # Nano 2cc5c06e X1: growth past the last restart's RSS ends the pause
        fake.rss = 130 * 1024 + memwatch.GROWTH_KB + 1024
        w4 = memwatch.Watch(self.dir.name, log=self.logs.append, wall=lambda: 1000.0 + 3601 + 600, config=lambda: None, read=fake.read)
        w4.tick(0); w4.tick(60)
        self.assertIsNotNone(w4.tick(120))

    def test_report_on_request(self):
        fake, w = self.watch(10 * 1024)
        Path(self.dir.name, memwatch.REQUEST).write_text('')
        w.tick(0)
        self.assertFalse(Path(self.dir.name, memwatch.REQUEST).exists())
        report = json.loads(Path(self.dir.name, memwatch.REPORT).read_text(encoding='utf-8'))
        self.assertEqual(report['rss_kb'], 10 * 1024)

    def test_twin_constants_match_lua(self):
        lua = (ROOT / 'lua' / 'mem_watch.lua').read_text(encoding='utf-8')
        for name in ('CHECK_EVERY', 'STRIKES', 'HEAP_LIMIT_MB', 'RSS_LIMIT_MB', 'MIN_LIMIT_MB', 'MAX_LIMIT_MB', 'WINDOW_S', 'SETTLE_S',
                     'GROWTH_MB_H', 'MAX_GROWTH_MB_H', 'RSS_CEILING_MB', 'HEAP_CEILING_MB', 'MAX_CEILING_MB', 'SAMPLES'):
            m = re.search(r'M\.%s=(\d+)' % name, lua)
            self.assertEqual(int(m.group(1)), getattr(memwatch, name), name)
        for name in ('REQUEST', 'REPORT', 'RECORD', 'CODE_RESTART', 'NUMBER_RESTART', 'CODE_HIGH', 'NUMBER_HIGH'):
            m = re.search(r"M\.%s=((?:'[^']+'(?:\.\.)?)+)" % name, lua)  # 'VPN-MON-'..'080': the number is no bare code literal
            self.assertEqual(''.join(re.findall(r"'([^']+)'", m.group(1))), getattr(memwatch, name), name)

    def test_codes_registered(self):
        db = json.loads((Path(__file__).resolve().parents[2] / 'vendor' / 'errors' / 'errors.VPN.json').read_text(encoding='utf-8'))
        text = json.dumps(db, ensure_ascii=False)
        for number, key in (('VPN-MON-080', 'MONITOR-SELF-RESTART'), ('VPN-MON-081', 'MONITOR-HEAP-HIGH')):
            self.assertIn('"code": "%s"' % number, text)
            self.assertIn(key, text)


if __name__ == '__main__':
    unittest.main()
