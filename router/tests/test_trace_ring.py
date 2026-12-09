"""a12-33 trace ring (owner decision 15.11.2026 ~15:50; trace_ring.py, Lua twin lua/trace_ring.lua driven here on the same cases): a RAM
ring of two segments (about 10 minutes at one line per second), to flash only on an event, a bounded dump, at most KEEP files, events
closer than DUMP_GAP share one dump, a surviving ring dumped once at the start, one TRACE-DUMPED line per dump; the Watch events."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'files/usr/lib/homensai-vpn'))
import trace_ring  # noqa: E402

LUA = shutil.which('lua5.1') or shutil.which('lua')
SUITE = HERE / 'lua/test_trace_ring.lua'


class TraceRing(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.ram = os.path.join(self.tmp.name, 'ram');self.flash = os.path.join(self.tmp.name, 'flash')
        self.t = [1000.0];self.wall = [1794744000.0];self.logs = []
        self.ring = trace_ring.Ring(self.ram, self.flash, self.logs.append, lambda: self.t[0], lambda: self.wall[0])

    def fill(self, n):
        for i in range(n):
            self.assertTrue(self.ring.record('beat', [{'id': 'wireguard:peer_1', 'rtt': 40.5, 'lost': 0, 'n': i}]))
            self.wall[0] += 1

    def dumps(self):return sorted(os.listdir(self.flash)) if os.path.isdir(self.flash) else []

    def test_two_segments_about_ten_minutes(self):
        self.fill(trace_ring.SEGMENT_LINES * 2 + 50)
        cur = Path(self.ram, trace_ring.CUR).read_text().splitlines();prev = Path(self.ram, trace_ring.PREV).read_text().splitlines()
        self.assertEqual((len(prev), len(cur)), (trace_ring.SEGMENT_LINES, 50))
        self.assertEqual(json.loads(cur[-1])[2][0]['n'], trace_ring.SEGMENT_LINES * 2 + 49)
        self.assertEqual(self.dumps(), [], 'nothing on flash without an event')

    def test_event_dump_bounded_named_and_logged_once(self):
        self.fill(trace_ring.SEGMENT_LINES * 2)
        name = self.ring.event('switch')
        self.assertRegex(name, r'^trace-\d{8}-\d{6}-switch\.log$')
        data = Path(self.flash, name).read_bytes()
        self.assertLessEqual(len(data), trace_ring.DUMP_MAX);self.assertTrue(data.endswith(b'\n'))
        self.assertTrue(all(json.loads(line) for line in data.splitlines()), 'whole lines only')
        self.assertEqual(self.logs, ['TRACE-DUMPED: switch %s %d B (%d lines)' % (name, len(data), data.count(b'\n'))])
        self.t[0] += trace_ring.DUMP_GAP - 1
        self.assertIsNone(self.ring.event('failure'), 'inside DUMP_GAP: shared with the dump before')
        self.t[0] += 2;self.wall[0] += 5
        self.assertIsNotNone(self.ring.event('failure'))

    def test_keep_rotation_and_unknown_reason(self):
        self.fill(3)
        for i in range(trace_ring.KEEP + 3):
            self.t[0] += trace_ring.DUMP_GAP;self.wall[0] += 1
            self.assertIsNotNone(self.ring.event('stop'))
        self.assertEqual(len(self.dumps()), trace_ring.KEEP)
        self.assertIsNone(self.ring.event('reboot-now'))

    def test_survived_ring_is_dumped_once_and_empty_ring_never(self):
        self.assertIsNone(self.ring.survived())
        self.fill(5)
        again = trace_ring.Ring(self.ram, self.flash, self.logs.append, lambda: self.t[0], lambda: self.wall[0])
        name = again.survived()
        self.assertRegex(name, r'-restart\.log$')
        self.assertEqual(again.event('switch'), None, 'the restart dump starts the gap')

    def test_oversized_line_and_unwritable_ram_never_raise(self):
        self.assertFalse(self.ring.record('beat', 'x' * trace_ring.LINE_MAX))
        broken = trace_ring.Ring('/proc/definitely/not/writable', self.flash, self.logs.append)
        self.assertFalse(broken.record('beat', []));self.assertIsNone(broken.event('switch'))

    def test_watch_events(self):
        w = trace_ring.Watch()
        self.assertEqual(w.observe('A', {'A': None, 'B': None}, 'on'), [])
        self.assertEqual(w.observe('A', {'A': None, 'B': None}, 'on'), [])
        self.assertEqual(w.observe('B', {'A': 'VPN-003', 'B': None}, 'on'), ['switch', 'failure'])
        self.assertEqual(w.observe('B', {'A': 'VPN-003', 'B': None}, 'on'), [], 'a code that stays is no new failure')
        self.assertEqual(w.observe(None, {}, 'off'), ['stop'])
        self.assertEqual(w.observe('B', {}, 'off'), [])

    def test_a1234_failure_only_with_auto_on_and_named_in_the_line(self):
        # install of -33 (15.11): two 'failure' dumps while Auto was off after a P4 cut (GL's channels flapping under Stop)
        w = trace_ring.Watch()
        self.assertEqual(w.observe('A', {'A': None, 'B': None}, 'off'), [])
        self.assertEqual(w.observe('A', {'A': 'VPN-001', 'B': None}, 'off'), [], 'Auto off: no failure dump')
        self.assertEqual(w.detail, 'A VPN-001')
        self.assertEqual(w.observe('A', {'A': None, 'B': None}, None), [])
        self.assertEqual(w.observe('A', {'A': 'VPN-001', 'B': None}, None), [], 'unknown request: the last known (off)')
        self.assertEqual(w.observe('A', {'A': None, 'B': None}, 'on'), [])
        self.assertEqual(w.observe('A', {'A': 'VPN-002', 'B': 'VPN-003'}, 'on'), ['failure'])
        self.assertEqual(w.detail, 'A VPN-002, B VPN-003')
        self.fill(3)
        name = self.ring.event('failure', detail=w.detail)
        self.assertTrue(self.logs[-1].endswith('lines) after A VPN-002, B VPN-003'), self.logs[-1])
        self.assertIn(name, self.logs[-1])
        self.t[0] += trace_ring.DUMP_GAP;self.wall[0] += 1
        self.ring.event('switch')
        self.assertTrue(self.logs[-1].endswith('lines)'), 'no detail: the old line')

    @unittest.skipUnless(LUA, 'lua5.1 is needed')
    def test_lua_twin(self):
        result = subprocess.run([LUA, str(SUITE)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120, check=False)
        self.assertEqual(result.returncode, 0, result.stdout.decode())


if __name__ == '__main__':
    unittest.main()
