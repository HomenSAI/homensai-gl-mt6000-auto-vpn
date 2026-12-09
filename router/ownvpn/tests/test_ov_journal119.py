# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-119 (owner 03.12: the journal by time, probes collapsed, a link to the full journal): ov_jview.
- parse: a stick line `<wall> <uptime> VPN-OWN-NNN <fields>`; lines that are no event are skipped;
- select: the window since..until, newest first, a run of the same probe line is ONE row with its count, other lines one row each, paging by
  `more_before` (the page after it starts exactly where this one stopped, no line twice, none lost);
- the Lua twin (lua/ov_jview.lua, driver ov_driver_journal119.lua) answers alike where lua5.1 exists."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
import ov_jview as J  # noqa: E402

LUA = shutil.which('lua5.1')
W0 = 1796000000


def run_lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_journal119.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', timeout=60)
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-1500:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


def L(w, code, fields=''):
    return '%d %.3f %s%s' % (W0 + w, 1000 + w, code, (' ' + fields) if fields else '')


def both_select(lines, since=None, until=None, limit=100):
    a = J.select(lines, None if since is None else W0 + since, None if until is None else W0 + until, limit)
    if LUA:
        b = run_lua({'op': 'select', 'lines': lines, 'since': None if since is None else W0 + since, 'upto': None if until is None else W0 + until,
                     'limit': limit})
        if b.get('rows') == {}:
            b['rows'] = []  # cjson encodes an empty Lua table as an object
        assert a == b, (a, b)
    return a


class Journal(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(J.parse(L(5, 'VPN-OWN-203', 'kind=bridge-back a=1')), (W0 + 5, 'VPN-OWN-203', 'kind=bridge-back a=1'))
        self.assertEqual(J.parse(L(6, 'VPN-OWN-055')), (W0 + 6, 'VPN-OWN-055', ''))
        for bad in ('', 'text', '12 3 VPN-OWN-1', '1796000000 abc VPN-OWN-001', '1796000000 5.0 VPN-OWN-001x', None, '1796000000 5.0 CODE'):
            self.assertIsNone(J.parse(bad), bad)
        if LUA:
            lines = [L(5, 'VPN-OWN-203', 'kind=x'), L(6, 'VPN-OWN-055'), '', 'text', '12 3 VPN-OWN-1', '1796000000 abc VPN-OWN-001', '1796000000 5.0 VPN-OWN-001x']
            exp = [list(J.parse(x)) if J.parse(x) else None for x in lines]
            self.assertEqual(run_lua({'op': 'parse', 'lines': lines}), exp)

    def test_collapse_and_order(self):
        lines = [L(1, 'VPN-OWN-664', 'n=15'), L(2, 'VPN-OWN-664', 'n=14'), L(3, 'VPN-OWN-203', 'kind=bridge-start'), L(4, 'VPN-OWN-664', 'n=13'),
                 L(5, 'VPN-OWN-673', 'kind=link'), L(6, 'VPN-OWN-664', 'n=12'), L(7, 'VPN-OWN-055')]
        r = both_select(lines)
        self.assertEqual([x[1] for x in r['rows']], ['VPN-OWN-055', 'VPN-OWN-664', 'VPN-OWN-673', 'VPN-OWN-664', 'VPN-OWN-203', 'VPN-OWN-664'])
        self.assertEqual([x[3] for x in r['rows']], [1, 1, 1, 1, 1, 2])  # the first two 664 lines are ONE row of n = 2
        self.assertEqual(r['rows'][-1][2], 'n=14')  # the NEWEST line of a run is shown
        self.assertEqual(r['oldest'], W0 + 1)
        self.assertIsNone(r['more_before'])

    def test_window(self):
        lines = [L(i, 'VPN-OWN-%03d' % (100 + i)) for i in range(1, 11)]
        r = both_select(lines, since=4, until=7)
        self.assertEqual([x[0] - W0 for x in r['rows']], [7, 6, 5, 4])
        self.assertEqual(r['oldest'], W0 + 1)  # the depth that is stored, not the window

    def test_paging_no_loss_no_twice(self):
        lines = []
        for i in range(1, 60):
            lines.append(L(i * 10, 'VPN-OWN-664', 'n=%d' % i) if i % 3 else L(i * 10, 'VPN-OWN-%03d' % (100 + i)))
        every = both_select(lines, limit=2000)['rows']
        seen, until, guard = [], None, 0
        while guard < 100:
            guard += 1
            r = both_select(lines, until=until, limit=7)
            seen += r['rows']
            if r['more_before'] is None:
                break
            until = r['more_before'] - W0
        self.assertEqual(sum(x[3] for x in seen), sum(x[3] for x in every))  # every line counted once
        self.assertEqual(len(seen), len(every))

    def test_limits_and_empty(self):
        r = both_select([], limit=0)
        self.assertEqual(r['rows'], [])
        self.assertIsNone(r['oldest'])
        self.assertIsNone(r['more_before'])
        r = both_select([L(1, 'VPN-OWN-055')], limit=10 ** 9)
        self.assertEqual(len(r['rows']), 1)

    def test_periods(self):
        self.assertEqual(J.period_s('1d'), 86400)
        self.assertEqual(J.period_s('10d'), 864000)
        self.assertEqual(J.period_s('nonsense'), 6 * 3600)


if __name__ == '__main__':
    unittest.main()
