"""Item 159 F-05/F-11/F-14 (VM OpenWrt 24.10.8, 09.11.2026): on a monitor-only deployment (plain OpenWrt, monitor_only='1')
there is no Auto controller, so native-status.json never exists and every status answer carried the timeless
{state:'SERVICE-STOPPED'}. The page took it for a lost controller: "controller state out of date", wizard step 4 "Auto is
running", pair save "Stop Auto first" (CONFIG-STOP-AUTO-FIRST) that never saved.

native_public (Lua monitor_status.native_public = Python agent.native_public, shared cases below) reports the controller
as it is there: DISABLED, fresh (time=now), monitor_only, with the code that says why. A published native status always
wins; a GL router (monitor_only false) keeps the old answer byte for byte. The monitor pass and both status replies (Lua
rpc.status_reply, Python agent.status_reply) use it; the page model (auto_panel.inc.js autoControlModel) then reads a fresh,
OFF controller, so needsStop()/actionStop are false (checked by router/tests/test_monitor_only_page_ui.js)."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
LIB = HERE.parent/'files/usr/lib/homensai-vpn'
sys.path.insert(0, str(LIB))
LUA = shutil.which('lua5.1')
NOW = 1794215000.5

CASES = [
    # name, native (None = file missing -> the reader's default), monitor_only, code, expected
    ('gl-file-missing', {'state': 'SERVICE-STOPPED'}, False, 'MONITOR-ONLY-DEPLOYMENT', {'state': 'SERVICE-STOPPED'}),
    ('gl-published', {'state': 'OBSERVING', 'time': 5.0}, False, None, {'state': 'OBSERVING', 'time': 5.0}),
    ('plain-file-missing', {'state': 'SERVICE-STOPPED'}, True, 'PLAIN-OPENWRT-MONITOR-ONLY',
     {'state': 'DISABLED', 'monitor_only': True, 'time': NOW, 'code': 'PLAIN-OPENWRT-MONITOR-ONLY'}),
    ('other-model-monitor-only', {'state': 'SERVICE-STOPPED'}, True, 'MONITOR-ONLY-DEPLOYMENT',
     {'state': 'DISABLED', 'monitor_only': True, 'time': NOW, 'code': 'MONITOR-ONLY-DEPLOYMENT'}),
    ('unknown-code-is-not-echoed', {'state': 'SERVICE-STOPPED'}, True, 'EVIL<script>',
     {'state': 'DISABLED', 'monitor_only': True, 'time': NOW, 'code': 'MONITOR-ONLY-DEPLOYMENT'}),
    ('published-wins-on-monitor-only', {'state': 'STOPPED', 'time': 7.0}, True, 'PLAIN-OPENWRT-MONITOR-ONLY',
     {'state': 'STOPPED', 'time': 7.0}),
    ('stopped-with-time-is-a-real-answer', {'state': 'SERVICE-STOPPED', 'time': 9.0}, True, 'PLAIN-OPENWRT-MONITOR-ONLY',
     {'state': 'SERVICE-STOPPED', 'time': 9.0}),
    ('garbage-native', None, False, None, {'state': 'SERVICE-STOPPED'}),
    ('garbage-native-monitor-only', None, True, None,
     {'state': 'DISABLED', 'monitor_only': True, 'time': NOW, 'code': 'MONITOR-ONLY-DEPLOYMENT'}),
]


class Python(unittest.TestCase):
    def test_cases(self):
        import agent
        for name, native, mo, code, expected in CASES:
            self.assertEqual(agent.native_public(native, mo, code, NOW), expected, name)

    def test_code_from_settings(self):
        import agent
        self.assertEqual(agent.monitor_only_code({'platform': 'plain-openwrt'}), 'PLAIN-OPENWRT-MONITOR-ONLY')
        self.assertEqual(agent.monitor_only_code({'platform': 'gl'}), 'MONITOR-ONLY-DEPLOYMENT')
        self.assertEqual(agent.monitor_only_code(None), 'MONITOR-ONLY-DEPLOYMENT')

    def test_status_reply_keeps_a_monitor_only_snapshot_fresh(self):
        import agent
        snapshot = {'version': 'x', 'mode': 'monitor', 'time': 1.0,
                    'native_failover': {'state': 'DISABLED', 'monitor_only': True, 'time': 1.0, 'code': 'PLAIN-OPENWRT-MONITOR-ONLY'}}
        reply = agent.status_reply(load=lambda default: json.loads(json.dumps(snapshot)))
        native = reply['native_failover']
        self.assertEqual((native['state'], native['monitor_only'], native['code']), ('DISABLED', True, 'PLAIN-OPENWRT-MONITOR-ONLY'))
        self.assertGreater(native['time'], 1.0, 'stamped at the answer, so the page sees a fresh controller')
        gl = agent.status_reply(load=lambda default: {'version': 'x', 'mode': 'monitor', 'time': 1.0})
        self.assertEqual(gl['native_failover'], {'state': 'SERVICE-STOPPED'}, 'GL answer unchanged')


@unittest.skipUnless(LUA, 'needs lua5.1')
class Lua(unittest.TestCase):
    def test_cases_equal_python(self):
        driver = ("package.path='%s/lua/?.lua;%s/?.lua;'..package.path\n"
                  "local canon=require('canon');local m=require('monitor_status')\n"
                  "local cases=canon.decode(io.read('*a'))\n"
                  "local out={}\n"
                  "for i,c in ipairs(cases) do local n=c[2];if n==canon.null then n=nil end\n"
                  "  local code=c[4];if code==canon.null then code=nil end\n"
                  "  out[i]=m.native_public(n,c[3],code,%r) end\n"
                  "io.write(canon.encode(out))\n") % (LIB, LIB, NOW)
        cases = [[n, native, mo, code] for n, native, mo, code, _ in CASES]
        r = subprocess.run([LUA, '-e', driver], input=json.dumps(cases), capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        got = json.loads(r.stdout)
        for (name, *_rest, expected), value in zip(CASES, got):
            self.assertEqual(value, expected, name)

    def test_monitor_and_rpc_use_it(self):
        monitor = (LIB/'lua/monitor.lua').read_text(encoding='utf-8')
        rpc = (LIB/'lua/rpc.lua').read_text(encoding='utf-8')
        self.assertIn('page.native_public(native,', monitor)
        self.assertNotIn("if native.state==nil then status.native_failover=canon.object({state='SERVICE-STOPPED'}) end", monitor)
        self.assertIn("require('monitor_status').native_public(state.native_status()", rpc)


if __name__ == '__main__':
    unittest.main()
