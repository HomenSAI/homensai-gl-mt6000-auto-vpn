"""a12-14 CR-04 (code review 10.11.2026): the router's timezone instead of a hard-coded Berlin; Berlin only as the fallback.
a12-33 R4 (review 15.11): UCI system.zoneinfo (its rule from LuCI tzdata.lua) -> system.timezone -> /etc/TZ -> Berlin.
Lua twin: tests/lua/test_router_tz.lua (same cases)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'files/usr/lib/homensai-vpn'))
import timezone_compat  # noqa: E402

CASES = [('EST5EDT,M3.2.0,M11.1.0\n', 'EST5EDT,M3.2.0,M11.1.0'), ('<+03>-3\n', '<+03>-3'), ('UTC0', 'UTC0'),
         ('CET-1CEST,M3.5.0,M10.5.0/3', 'CET-1CEST,M3.5.0,M10.5.0/3'), ('', None), ('x', None), ('UTC0; reboot', None),
         ('5EST', None), ('A' * 65, None)]

NONE = '/nonexistent/none'
TZDATA = ("TZ = {\n\t{ 'America/New_York', 'EST5EDT,M3.2.0,M11.1.0' },\n\t{ 'Europe/Berlin', 'CET-1CEST,M3.5.0,M10.5.0/3' },\n"
          "\t{ 'Europe/Kyiv', 'EET-2EEST,M3.5.0/3,M10.5.0/4' },\n\t{ 'Bad/Rule', 'UTC0; reboot' },\n}\n")
# (name, /etc/config/system, /etc/TZ, expected): tests/lua/test_router_tz.lua has the same table
UCI_CASES = [
    ('zoneinfo wins', "config system\n\toption hostname 'GL'\n\toption timezone 'UTC0'\n\toption zoneinfo 'Europe/Kyiv'\n", 'UTC0',
     'EET-2EEST,M3.5.0/3,M10.5.0/4'),
    ('unknown zone -> timezone', "config system\n\toption zoneinfo 'Mars/Base'\n\toption timezone 'EST5EDT,M3.2.0,M11.1.0'\n", 'UTC0',
     'EST5EDT,M3.2.0,M11.1.0'),
    ('bad zone rule -> timezone', "config system\n\toption zoneinfo 'Bad/Rule'\n\toption timezone \"<+03>-3\"\n", '', '<+03>-3'),
    ('zone with a quote refused', "config system\n\toption zoneinfo 'Europe/Kyiv''\n", 'UTC0', 'UTC0'),
    ('bare value', "config system\n\toption zoneinfo America/New_York\n", '', 'EST5EDT,M3.2.0,M11.1.0'),
    ('bad timezone -> /etc/TZ', "config system\n\toption timezone 'UTC0; reboot'\n", 'UTC0', 'UTC0'),
    ('only the first system section', "config timeserver 'ntp'\n\toption zoneinfo 'Europe/Kyiv'\nconfig system\n\toption hostname 'x'\n"
     "config system\n\toption zoneinfo 'Europe/Kyiv'\n", 'UTC0', 'UTC0'),
    ('nothing usable -> Berlin', "config system\n\toption timezone 'x'\n", '5EST', 'CET-1CEST,M3.5.0,M10.5.0/3'),
    ('crlf config', "config system\r\n\toption zoneinfo 'Europe/Kyiv'\r\n", '', 'EET-2EEST,M3.5.0/3,M10.5.0/4'),
]


class RouterTz(unittest.TestCase):
    def test_cases(self):
        for text, expected in CASES:
            with self.subTest(text=text), tempfile.TemporaryDirectory() as d:
                path = Path(d) / 'TZ'
                path.write_text(text, encoding='ascii')
                self.assertEqual(timezone_compat.router_tz(str(path), NONE, NONE), expected or timezone_compat.DEFAULT_TZ)

    def test_missing_file_is_berlin(self):
        self.assertEqual(timezone_compat.router_tz('/nonexistent/TZ', NONE, NONE), 'CET-1CEST,M3.5.0,M10.5.0/3')

    def test_uci_order(self):
        for name, system, tz, expected in UCI_CASES:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as d:
                (Path(d) / 'system').write_bytes(system.encode())
                (Path(d) / 'tzdata.lua').write_bytes(TZDATA.encode())
                (Path(d) / 'TZ').write_bytes(tz.encode())
                self.assertEqual(timezone_compat.router_tz(str(Path(d) / 'TZ'), str(Path(d) / 'system'), str(Path(d) / 'tzdata.lua')),
                                 expected)

    def test_init_script_uses_the_same_order(self):
        text = (Path(__file__).resolve().parents[1] / 'files/etc/init.d/homensai-vpn').read_text(encoding='utf-8')
        self.assertIn('homensai_tz=$(homensai_router_tz)', text)
        order = [text.index(s) for s in ('system.@system[0].zoneinfo', 'zoneinfo/tzdata.lua', 'system.@system[0].timezone',
                                          'head -c 64 /etc/TZ', "echo 'CET-1CEST,M3.5.0,M10.5.0/3'")]
        self.assertEqual(order, sorted(order))
        self.assertNotIn("TZ='CET-1CEST", text)
        self.assertNotIn('TZ="$(cat /etc/TZ', text)


if __name__ == '__main__':
    unittest.main()
