# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""alpha12-18 part 1: the boot timeline for the Log window (owner spec 12.11.2026).

Every case of boot_timeline_cases.json runs here and in tests/lua/test_boot_timeline.lua with the same exact
expectations (parity of the Python and Lua twins). The extra tests check invariants and that junk never raises."""
import json
import math
import random
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'files/usr/lib/homensai-vpn'))
import boot_timeline as bt  # noqa: E402

CASES = json.loads((HERE / 'boot_timeline_cases.json').read_text(encoding='utf-8'))
BY_NAME = {case['name']: case for case in CASES['build']}


def logread(case):
    if 'generate' in case:
        g = case['generate']
        return '\n'.join(g['line'].replace('{i}', str(i)) for i in range(1, g['count'] + 1))
    if 'lines' in case:
        return '\n'.join(case['lines'])
    return case.get('logread')


def run(case):
    return bt.build(logread(case), case.get('uptime'), case.get('epoch'), case.get('files'))


class Shared(unittest.TestCase):
    def test_the_case_file(self):
        self.assertGreaterEqual(len(CASES['build']), 12)
        self.assertIn('sample-alpha12-15-boot', BY_NAME)
        self.assertEqual(len(BY_NAME), len(CASES['build']), 'case names are unique')

    def test_build_cases(self):
        for case in CASES['build']:
            with self.subTest(case=case['name']):
                rows = run(case)
                if 'expect' in case:
                    self.assertEqual(rows, case['expect'])
                else:
                    self.assertEqual(len(rows), case['expect_count'])
                    self.assertEqual(rows[0], case['expect_first'])
                    self.assertEqual(rows[-1], case['expect_last'])

    def test_format_cases(self):
        for case in CASES['format']:
            with self.subTest(case=case['name']):
                rows = run(BY_NAME[case['rows_from']]) if 'rows_from' in case else case.get('rows')
                self.assertEqual(bt.format_rows(rows, case.get('lang')), case['expect'])

    def test_online_cases(self):
        for case in CASES['online']:
            with self.subTest(case=case['name']):
                rows = run(BY_NAME[case['rows_from']]) if 'rows_from' in case else case['rows']
                self.assertEqual(bt.devices_online(rows), None if case.get('expect_none') else case['expect'])

    def test_gl_rotation_rows(self):
        rows = run(BY_NAME['gl-rotation-done-after-carry'])
        got = [(r['t'], r['who'], r['code'], r['detail']) for r in rows if r['who'] == 'GL']
        self.assertEqual(got, [(80, 'GL', 'BOOT-TL-GL-ROTATION', 'wgclient1'), (125, 'GL', 'BOOT-TL-GL-ROTATION-DONE', '3')])
        self.assertEqual(run(BY_NAME['gl-rotation-bad-tag-ignored']), [])
        self.assertEqual(run(BY_NAME['gl-rotation-no-iface-detail'])[0]['detail'], '')


class Invariants(unittest.TestCase):
    def check(self, rows):
        self.assertIsInstance(rows, list)
        self.assertLessEqual(len(rows), bt.MAX_ROWS)
        order = [(r['t'], bt.RANK[r['code']]) for r in rows]
        self.assertEqual(order, sorted(order))
        seen = set()
        episode = 0  # a12-45: rotation rows are unique per rotation episode (a DONE / FAILED row closes one)
        for r in rows:
            self.assertEqual(sorted(r), ['code', 'detail', 't', 'text_en', 'text_ru', 'who'])
            self.assertIs(type(r['t']), int)
            self.assertGreaterEqual(r['t'], 0)
            self.assertIn(r['who'], bt.WHO)
            self.assertTrue(all(' ' <= c <= '~' for c in r['detail']), r['detail'])
            key = (r['code'], r['detail'], r['text_en']) + ((episode,) if r['code'] in bt.ROTATION_CODES else ())
            self.assertNotIn(key, seen)
            seen.add(key)
            if r['code'] in bt.ROTATION_CODES[1:]: episode += 1

    def test_every_case_keeps_the_invariants(self):
        for case in CASES['build']:
            with self.subTest(case=case['name']):
                self.check(run(case))

    def test_bytes_and_text_give_the_same_rows(self):
        case = BY_NAME['sample-alpha12-15-boot']
        text = logread(case)
        self.assertEqual(bt.build(text.encode('utf-8'), case['uptime'], case['epoch'], case['files']), run(case))

    def test_a_later_capture_gives_the_same_rows(self):
        case = BY_NAME['sample-alpha12-15-boot']
        later = bt.build(logread(case), case['uptime'] + 600, case['epoch'] + 600, case['files'])
        self.assertEqual(later, run(case))

    def test_junk_arguments_never_raise(self):
        sample = logread(BY_NAME['sample-alpha12-15-boot'])
        for args in ((None, None, None, None), (sample, math.nan, math.inf, {}), (sample, -5, 1e300, []),
                     (sample, 10**400, 10**400, {'vpn_client_booted_mtime': math.nan}), ([sample], True, False, 7),
                     (b'\xff\xfe\x00' * 100, 1, 2, None), (sample, 400.68, None, {'fw3_state_mtime': 1e30})):
            with self.subTest(args=repr(args)[:60]):
                self.check(bt.build(*args))
        for rows in (None, 5, 'x', [None, 5, {}, {'t': math.inf, 'who': 'GL', 'text_en': 'x'}], {'t': 1}):
            self.assertEqual(bt.format_rows(rows, 'ru'), [])

    def test_mutated_logs_never_raise(self):
        lines = logread(BY_NAME['sample-alpha12-15-boot']).split('\n')
        rng = random.Random(7)
        for _ in range(200):
            out = []
            for line in lines:
                roll = rng.random()
                if roll < 0.1:
                    line = line[:rng.randrange(len(line) + 1)]
                elif roll < 0.2 and line:
                    i = rng.randrange(len(line))
                    line = line[:i] + chr(rng.randrange(256)) + line[i + 1:]
                elif roll < 0.25:
                    line = line * 3
                out.append(line)
            rng.shuffle(out)
            self.check(bt.build('\n'.join(out), 400.68, 1794483648.472031, BY_NAME['sample-alpha12-15-boot']['files']))


if __name__ == '__main__':
    unittest.main()
