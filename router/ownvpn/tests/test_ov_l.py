# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, lessons 22.11 from the -70/-71 reviews (private/OWN-VPN-MODULE-LESSONS.ru.md, last section).

- №12 network watchdog (ov_netwd): «transmit timed out» or eth TX + conntrack frozen >= 20 s with the carrier up ->
  evidence -> reboot only with the setting (default OFF: VPN-OWN-140), boot-loop guard by boot_id/uptime (VPN-OWN-142),
  never on a plain WAN-down; the daemon writes the evidence to flash BEFORE `reboot`;
- №14 the module never reads kernel files that write to dmesg (debugfs, hnat hook_toggle) and never runs dmesg/logread
  in its periodic paths;
- the Lua twin answers every shared case like Python (ov_driver_l.lua; skipped without lua5.1 + cjson)."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
MOD = ROOT / '../files/usr/lib/homensai-ov'
sys.path.insert(0, str(MOD / 'py'))
sys.path.insert(0, str(HERE))
import gen_ov_cases_l as G  # noqa: E402
import ov_codes  # noqa: E402
import ov_netwd as W  # noqa: E402

CASES = json.loads((HERE / 'ov_cases_l.json').read_text(encoding='utf-8'))
LUA = shutil.which('lua5.1')
norm = __import__('test_ov_core').norm
C = ov_codes.code


def named(name):
    return next(x for x in CASES['scen'] if x['name'] == name)['out']


def verdicts(name):
    return [o['v'] for o in named(name) if o != 'reboot' and o['v'] is not None]


class SharedCasesCurrent(unittest.TestCase):
    def test_cases_file_is_what_the_reference_produces(self):
        self.assertEqual(norm(json.loads(json.dumps(G.build()))), norm(CASES),
                         'ov_cases_l.json is stale: run python router/ownvpn/tests/gen_ov_cases_l.py')


class Watchdog(unittest.TestCase):
    def test_default_off_saves_evidence_only(self):
        self.assertFalse(W.CFG['enabled'])
        v = verdicts('tx-timeout-off-by-default')
        self.assertEqual([(x['code'], x['reboot'], x['reason'], x['evidence']) for x in v],
                         [(C('OWN-NETWD-HANG'), False, 'tx-timeout', True)])

    def test_frozen_20s(self):
        v = verdicts('frozen-20s-reboot')
        self.assertEqual([(x['code'], x['reboot'], x['reason'], x['frozen_s']) for x in v],
                         [(C('OWN-NETWD-REBOOT'), True, 'frozen', 20)])
        self.assertEqual(named('frozen-20s-reboot')[-1]['persist'], {'chain': [G.B1]})
        self.assertEqual(verdicts('frozen-19s-nothing'), [])

    def test_never_on_plain_wan_down(self):
        for n in ('wan-down-carrier-never', 'upstream-down-tx-grows', 'unreadable-counters', 'no-uptime-no-boot'):
            self.assertEqual(verdicts(n), [], n)
        v = verdicts('carrier-flap-restarts-timer')
        self.assertEqual(len(v), 1)
        self.assertEqual(v[0]['frozen_s'], 20)  # counted from the carrier coming back (417), not from 400

    def test_boot_guard_by_uptime_and_boot_id(self):
        # Opus 22.11 OP-M5 (a): before min_uptime 300 s of this boot a trigger is DROPPED (it used to be remembered and fired
        # at the 300 s mark without a new look); a hang that is still there after the guard fires
        self.assertEqual(verdicts('early-boot-trigger-dropped'), [])
        v = verdicts('early-boot-still-frozen-fires')
        self.assertEqual([(x['reason'], x['frozen_s']) for x in v], [('frozen', 30)])  # since 270, judged at 300
        self.assertEqual(len(verdicts('latched-once-per-boot')), 1)
        v = verdicts('loop-guard-third-boot')
        self.assertEqual([x['code'] for x in v], [C('OWN-NETWD-REBOOT')] * 2 + [C('OWN-NETWD-LOOP-GUARD')])
        self.assertEqual([x['reboot'] for x in v], [True, True, False])
        out = named('stable-boot-clears-chain')
        self.assertEqual(norm(out[1]['persist']['chain']), [])
        self.assertEqual(out[2]['v']['code'], C('OWN-NETWD-REBOOT'))

    def test_opus_trigger_conditions(self):
        """Opus 22.11 OP-M5 (b)(c), OP-M6, OP-M7 on the shared cases (both twins replay them)."""
        for n in ('other-device-lines-ignored', 'no-route-no-frozen', 'no-lan-neighbour-no-frozen',
                  'unknown-route-no-frozen'):
            self.assertEqual(verdicts(n), [], n)  # a usb0 / wlan / bridge line, no route, no LAN client: no verdict
        self.assertEqual([x['reason'] for x in verdicts('eth1-line-counts')], ['tx-timeout'])
        v = verdicts('gap-restarts-timer')  # a 35 s silence between two samples restarts the timer: fires 20 s LATER
        self.assertEqual([(x['reason'], x['frozen_s']) for x in v], [('frozen', 20)])
        out = named('gap-restarts-timer')
        self.assertTrue(all(o['v'] is None for o in out[:5]))
        out = named('busy-postpones-not-latched')  # postponed while busy, then decided (not latched by the busy look)
        self.assertTrue(all(o['v'] is None for o in out[:6]))
        self.assertEqual(out[6]['v']['reason'], 'frozen')
        v = verdicts('history-unknown-no-reboot')  # damaged netwd.json: evidence, never a reboot
        self.assertEqual([(x['code'], x['reboot'], x['history']) for x in v], [(C('OWN-NETWD-HANG'), False, 'unknown')])
        self.assertIs(named('history-unknown-no-reboot')[-1]['persist'], False)

    def test_cfg(self):
        self.assertEqual(verdicts('cfg-bad-kept-default')[0]['code'], C('OWN-NETWD-HANG'))  # enabled must be True
        self.assertEqual(verdicts('cfg-freeze-floor-10')[0]['frozen_s'], 10)
        self.assertEqual(CASES['cfg'][3][1]['freeze'], 20)


class LuaTwin(unittest.TestCase):
    @unittest.skipUnless(LUA and subprocess.run([LUA or 'lua5.1', '-e', 'require("cjson")'],
                                                capture_output=True).returncode == 0 if LUA else False,
                         'lua5.1 + lua-cjson not installed')
    def test_lua_answers_like_python(self):
        r = subprocess.run([LUA, str(HERE / 'ov_driver_l.lua'), str(ROOT), str(HERE / 'ov_cases_l.json')],
                           capture_output=True, text=True, check=True)
        out = json.loads(r.stdout)
        for i, sc in enumerate(CASES['scen']):
            self.assertEqual(norm(out['scen'][i]), norm(sc['out']), sc['name'])
        for i, c in enumerate(CASES['cfg']):
            self.assertEqual(norm(out['cfg'][i]), norm(c[1]), c[0])


class DaemonHook(unittest.TestCase):
    def test_evidence_on_flash_before_reboot(self):
        import ov_main
        with tempfile.TemporaryDirectory() as conf, tempfile.TemporaryDirectory() as ram:
            app = ov_main.App(conf, ram, out=lambda *a: None)
            calls, notes = [], []

            def run(argv, *a, **k):
                calls.append((list(argv), sorted(os.listdir(conf))))
                return 0, '', ''
            app.ctx.run = run
            app.notice = lambda code, fields=(): notes.append(code)
            Path(conf, 'mode.json').write_text('{"mode": "on"}')  # OP-M6: a verdict waits while a transition runs
            self.assertIsNone(app.netwd_tick(G.s(400, 1, 1)))
            app.settings['netwd'] = {'enabled': True}
            v = app.netwd_tick(G.s(401, 2, 2, klog=[G.TXTO]))
            self.assertEqual(v['code'], C('OWN-NETWD-REBOOT'))
            # Opus 22.11 OP-M6: `reboot -f` in the background with the sysrq fallback, like the product's watchdog
            self.assertEqual([c[0] for c in calls], [['sh', '-c', app.REBOOT_CMD]])
            self.assertIn('reboot -f', app.REBOOT_CMD)
            self.assertIn('netwd-b0000001-401.json', calls[0][1])  # the evidence existed when reboot ran
            self.assertEqual(json.loads(Path(conf, 'netwd.json').read_text())['chain'], [G.B1])
            self.assertEqual([n for n in notes if n != C('OWN-KLOG')], [C('OWN-NETWD-REBOOT')])  # a12-111 stick week: + the kernel line (673)
            self.assertIsNone(app.netwd_tick(G.s(402, 3, 3, klog=[G.TXTO])))  # latched
            self.assertEqual(len(calls), 1)


class NoDmesgWriters(unittest.TestCase):
    """Lesson 14 (hook_toggle): a periodic read of /sys/kernel/debug/hnat/hook_toggle printed into dmesg every minute."""
    BAD = re.compile(r'/sys/kernel/debug|hook_toggle|hnat/|["\'](dmesg|logread)["\']|/proc/sysrq|sysrq-trigger')

    def test_module_never_reads_dmesg_writers(self):
        files = (sorted((MOD / 'py').glob('*.py')) + sorted((MOD / 'lua').glob('*.lua'))
                 + sorted((MOD / 'service').glob('*')))
        self.assertGreater(len(files), 30)
        for f in files:
            for n, line in enumerate(f.read_text(encoding='utf-8').splitlines(), 1):
                code = line.split('--', 1)[0] if f.suffix == '.lua' else line.split('#', 1)[0]
                if 'REBOOT_CMD' in code:  # Opus 22.11 OP-M6: the sysrq `b` WRITE of the reboot fallback (never a read)
                    continue
                if f.stem == 'ov_wear':  # a12-111 wear (owner 30.11): ONLY the UBI wear-leveling table, at most once per hour (a seq_file of
                    # the in-memory erase counters; the stand read it 30.11) - every other debugfs path stays banned, also in ov_wear
                    code = code.replace('/sys/kernel/debug/ubi/ubi0/detailed_erase_block_info', '')
                if f.stem == 'ov_main' and 'NL_LOGREAD' in code:  # a12-111 stick week (owner 01.12): the syslog excerpt of a loss - logread
                    code = code.replace("'logread'", '')  # reads logd's RAM ring (ubus), never writes to dmesg; <= 6 an hour; only here
                self.assertIsNone(self.BAD.search(code), '%s:%d %s' % (f.name, n, line.strip()))


if __name__ == '__main__':
    unittest.main()
