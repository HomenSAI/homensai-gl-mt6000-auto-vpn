"""Item 159 F-09 (VM OpenWrt 24.10.8, 09.11.2026): with the WireGuard test server stopped the channel kept VPN-003, the same
code as a live server without Internet, so nobody could see the server was dead. On plain OpenWrt a WireGuard VPN-003 row
whose newest handshake is older than 180 s (or never happened) becomes the existing VPN-001 "VPN did not connect", with
handshake_age_s and cause 'wg-handshake-stale'; a fresh handshake keeps VPN-003 (alive, passes nothing). Python
plain_openwrt.mark_dead_peers = Lua plain_openwrt.mark_dead_peers on the same cases; the monitor (Lua) and agent.py call it
on plain OpenWrt only."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
LIB = HERE.parent/'files/usr/lib/homensai-vpn'
sys.path.insert(0, str(LIB))
import plain_openwrt  # noqa: E402

LUA = shutil.which('lua5.1')
NOW = 1794216000
WG = 'peerkeyAAA=\t%d\npeerkeyBBB=\t%d\n'
CASES = [
    # name, row, wg output (None = unreadable), expected code, expected age
    ('dead-for-5-min', {'id': 'wireguard:a', 'protocol': 'wireguard', 'code': 'VPN-003', 'device': 'wgtest'}, WG % (NOW - 300, 0), 'VPN-001', 300),
    ('never', {'id': 'wireguard:b', 'protocol': 'wireguard', 'code': 'VPN-003', 'device': 'wg3'}, 'k=\t0\n', 'VPN-001', None),
    ('fresh-handshake-no-internet', {'id': 'wireguard:c', 'protocol': 'wireguard', 'code': 'VPN-003', 'device': 'wgtest'}, WG % (NOW - 20, NOW - 400), 'VPN-003', 'absent'),
    ('exactly-180-is-still-alive', {'id': 'wireguard:d', 'protocol': 'wireguard', 'code': 'VPN-003', 'device': 'wgtest'}, WG % (NOW - 180, 0), 'VPN-003', 'absent'),
    ('unreadable-keeps-code', {'id': 'wireguard:e', 'protocol': 'wireguard', 'code': 'VPN-003', 'device': 'wgtest'}, None, 'VPN-003', 'absent'),
    ('openvpn-untouched', {'id': 'openvpn:f', 'protocol': 'openvpn', 'code': 'VPN-003', 'device': 'tun_f'}, WG % (NOW - 999, 0), 'VPN-003', 'absent'),
    ('ok-row-untouched', {'id': 'wireguard:g', 'protocol': 'wireguard', 'code': None, 'device': 'wgtest'}, WG % (NOW - 999, 0), None, 'absent'),
    ('bad-device-name', {'id': 'wireguard:h', 'protocol': 'wireguard', 'code': 'VPN-003', 'device': 'wg;reboot'}, WG % (NOW - 999, 0), 'VPN-003', 'absent'),
]


def expected_row(row, code, age):
    out = dict(row, code=code)
    if age != 'absent':
        out.update(handshake_age_s=age, cause='wg-handshake-stale')
    return out


class Python(unittest.TestCase):
    def test_cases(self):
        for name, row, text, code, age in CASES:
            rows = [dict(row)]
            plain_openwrt.mark_dead_peers(rows, NOW, read=lambda d, t=text: plain_openwrt.wg_latest(t) if t is not None else None)
            self.assertEqual(rows[0], expected_row(row, code, age), name)

    def test_parser(self):
        self.assertEqual(plain_openwrt.wg_latest(WG % (5, 9)), 9)
        self.assertIsNone(plain_openwrt.wg_latest(''))
        self.assertEqual(plain_openwrt.wg_latest('k=\t0\n'), 0)

    def test_device_name_is_checked_before_any_command(self):
        self.assertIsNone(plain_openwrt.read_wg_latest('wg;reboot'))
        self.assertIsNone(plain_openwrt.read_wg_latest('-x'))


@unittest.skipUnless(LUA, 'needs lua5.1')
class Lua(unittest.TestCase):
    def test_cases_equal_python(self):
        driver = ("package.path='%s/lua/?.lua;%s/?.lua;'..package.path\n"
                  "local canon=require('canon');local po=require('plain_openwrt')\n"
                  "local cases=canon.decode(io.read('*a'));local out=canon.array()\n"
                  "for i,c in ipairs(cases) do local row=c[2];local text=c[3]\n"
                  "  local rows={row};po.mark_dead_peers(rows,%d,function(d) if text==canon.null then return nil end return po.wg_latest(text) end,canon.null)\n"
                  "  out[i]=rows[1] end\nio.write(canon.encode(out))\n") % (LIB, LIB, NOW)
        cases = [[n, row, text] for n, row, text, _c, _a in CASES]
        r = subprocess.run([LUA, '-e', driver], input=json.dumps(cases), capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        for (name, row, _t, code, age), value in zip(CASES, json.loads(r.stdout)):
            self.assertEqual(value, expected_row(row, code, age), name)


class Wiring(unittest.TestCase):
    def test_called_on_plain_openwrt_only(self):
        monitor = (LIB/'lua/monitor.lua').read_text(encoding='utf-8')
        agent = (LIB/'agent.py').read_text(encoding='utf-8')
        self.assertIn("settings.platform=='plain-openwrt' and runner.wg_handshakes then", monitor)
        self.assertIn('po.mark_dead_peers(rows,runner.wall()', monitor)
        self.assertIn("if settings.get('platform')=='plain-openwrt':", agent)
        self.assertIn('mark_dead_peers(rows,time.time())', agent)
        self.assertLess(monitor.index('po.mark_dead_peers('), monitor.index('-- events: a changed verdict per profile'),
                        'the changed code reaches the events of the same pass')
        io = (LIB/'lua/monitor_io.lua').read_text(encoding='utf-8')
        self.assertIn("'wg show '..device..' latest-handshakes'", io)


if __name__ == '__main__':
    unittest.main()
