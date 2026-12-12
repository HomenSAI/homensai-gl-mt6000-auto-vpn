# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a13-136 WireGuard byte counters (MT6000 12.12.2026): `wg show all dump` rx/tx are unsigned 64-bit decimals; an 11-digit RX
(> 9 999 999 999 bytes) made parse_wg_dump return nil, the kernel snapshot failed and the background server checks (VPN-OWN-664) stopped.
  W-1  11-digit and 20-digit (2^64-1) counters parse in both twins, leading zeros read as the number
  W-2  2^64, 21 digits and a sign are refused (the whole dump is unreadable, as before for any bad field), also when only TX is bad
  W-3  handshake / keepalive keep the old 10-digit rule
  W-4  rx_of (`wg show all transfer`, the failed-probe RX window; Codex 12.12) reads the same uint64 counters
Known limits (Codex 12.12, low): Lua 5.1 keeps counters as doubles (exact up to 2^53 = 9 PB) and cjson writes 14 significant digits
(exact up to ~100 TB per peer between reboots) - far above real traffic, not handled."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
LIBPY = HERE.parents[1] / 'files' / 'usr' / 'lib' / 'homensai-ov' / 'py'
LIBLUA = HERE.parents[1] / 'files' / 'usr' / 'lib' / 'homensai-ov' / 'lua'
sys.path.insert(0, str(LIBPY))
import ov_kernel  # noqa: E402

LUA = shutil.which('lua5.1')
MAX = '18446744073709551615'


def dump(rx, tx, hs='1797087000', ka='25'):
    return ('ovw1\tPRIV\tPUB\t51820\toff\n'
            'ovw1\tPEER\t(none)\t1.2.3.4:51820\t0.0.0.0/0\t%s\t%s\t%s\t%s\n' % (hs, rx, tx, ka))


# name, dump text, expected (rx, tx) or None
CASES = [('11', dump('12345678901', '12345678901'), (12345678901, 12345678901)),
         ('max', dump(MAX, '7'), (int(MAX), 7)),
         ('lead0', dump('00000000000000000001', '0'), (1, 0)),
         ('max+1', dump('18446744073709551616', '1'), None),
         ('tx-over', dump('12345678901', '18446744073709551616'), None),
         ('21', dump('1' + '0' * 20, '1'), None),
         ('neg', dump('-1', '1'), None),
         ('hs11', dump('5', '5', hs='17970870001'), None),
         ('ka11', dump('5', '5', ka='10000000000'), None)]
XFER = [('11', 'ovw1\tPEER\t10000000000\t7', 10000000000), ('max', 'ovw1\tPEER\t%s\t7' % MAX, int(MAX)),
        ('over', 'ovw1\tPEER\t18446744073709551616\t7', None), ('other', 'ovw2\tPEER\t5\t7', None)]


class WgCounter(unittest.TestCase):
    def test_python_dump(self):
        for name, text, want in CASES:
            got = ov_kernel.parse_wg_dump(text)
            if want is None:
                self.assertIsNone(got, name)
                continue
            peer = got['ovw1']['peers'][0]
            self.assertEqual((peer['rx'], peer['tx']), want, name)

    def test_python_rx_of(self):
        for name, text, want in XFER:
            self.assertEqual(ov_kernel.rx_of(text, 'ovw1', 'PEER'), want, name)

    def lua(self, body, stdin):
        script = "package.path=%r..'/?.lua;'..package.path;local K=require('ov_kernel');local t=io.read('*a');%s" % (str(LIBLUA), body)
        out = subprocess.run([LUA, '-e', script], input=stdin, capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        return out.stdout.strip()

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin_same_verdicts(self):
        for name, text, want in CASES:
            got = self.lua("local r=K.parse_wg_dump(t);print(r and string.format('%.0f %.0f',r.ovw1.peers[1].rx,"
                           "r.ovw1.peers[1].tx) or 'nil')", text)
            if want is None:
                self.assertEqual(got, 'nil', name)
            elif max(want) < 2 ** 53:  # doubles are exact here; above 2^53 only acceptance is compared
                self.assertEqual(got, '%d %d' % want, name)
            else:
                self.assertNotEqual(got, 'nil', name)
        for name, text, want in XFER:
            got = self.lua("local r=K.rx_of(t,'ovw1','PEER');print(r and 'ok' or 'nil')", text)
            self.assertEqual(got, 'nil' if want is None else 'ok', name)


if __name__ == '__main__':
    unittest.main()
