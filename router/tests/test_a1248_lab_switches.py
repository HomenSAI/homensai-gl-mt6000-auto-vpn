# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-48 EXPERIMENT SWITCHES (owner 17.11.2026, private/EXPERIMENT-SWITCHES-a1248.ru.md): stand-only options of the section 'lab' of
/etc/config/homensai_vpn. Every default is exactly -47 (no section = no change anywhere); every switch changes only its own decision.
Lua twin: lua/test_a1248_lab_switches.lua (same parse/check/lines cases)."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'files/usr/lib/homensai-vpn'))
import gl_nudge  # noqa: E402
import lab_switch  # noqa: E402
import own_carry  # noqa: E402
import pair_auto  # noqa: E402
import pair_own  # noqa: E402

UCI = """config main 'main'
\toption enabled '1'

config lab 'lab'
\toption gl_nudge '0'
\toption dns_cache_port '5353'
\toption kpu_retry '999'
\toption dns_handback 'stop-server'
\toption bogus 'x'
"""


class Lab(unittest.TestCase):
    """A temporary uci file behind HOMENSAI_LAB_CONFIG; every test starts with an empty cache."""
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, 'homensai_vpn')
        self.env = patch.dict(os.environ, {'HOMENSAI_LAB_CONFIG': self.path})
        self.env.start()
        self.write('')

    def tearDown(self):
        self.env.stop()
        lab_switch.reset()
        self.dir.cleanup()

    def write(self, text, **options):
        if options:
            text = "config main 'main'\n\toption enabled '1'\n\nconfig lab 'lab'\n" + ''.join("\toption %s '%s'\n" % kv for kv in options.items())
        with open(self.path, 'w', encoding='utf8') as handle:
            handle.write(text)
        lab_switch.reset()


class ParseCheck(Lab):
    def test_parse_reads_only_the_lab_section(self):
        self.assertEqual(lab_switch.parse(UCI), {'gl_nudge': '0', 'dns_cache_port': '5353', 'kpu_retry': '999', 'dns_handback': 'stop-server', 'bogus': 'x'})
        self.assertEqual(lab_switch.parse("config main 'main'\n\toption gl_nudge '0'\n"), {})
        self.assertEqual(lab_switch.parse('config lab lab\n\toption gl_nudge 0\n'), {'gl_nudge': '0'})
        self.assertEqual(lab_switch.parse(None), {})

    def test_check_types_and_bounds(self):
        self.assertEqual(lab_switch.check('gl_nudge', '0'), (False, True))
        self.assertEqual(lab_switch.check('gl_nudge', 'off'), (True, False))
        self.assertEqual(lab_switch.check('dns_cache_port', '5353'), (5353, True))
        self.assertEqual(lab_switch.check('dns_cache_port', '53'), (5354, False))
        self.assertEqual(lab_switch.check('dns_cache_port', '-1'), (5354, False))
        self.assertEqual(lab_switch.check('kpu_retry', '120'), (120, True))
        self.assertEqual(lab_switch.check('kpu_retry', '121'), (0, False))
        self.assertEqual(lab_switch.check('dns_handback', 'stop-router'), ('stop-router', True))
        self.assertEqual(lab_switch.check('dns_handback', 'later'), ('start', False))
        self.assertEqual(lab_switch.check('nope', '1'), (None, False))

    def test_no_file_and_no_section_are_every_default(self):
        os.unlink(self.path);lab_switch.reset()
        for name, _, default, _, _ in lab_switch.SPEC:
            self.assertEqual(lab_switch.get(name), default, name)
            self.assertTrue(lab_switch.is_default(name))
        self.assertEqual(lab_switch.lines(), [])
        self.write("config main 'main'\n\toption enabled '1'\n")
        self.assertEqual(lab_switch.lines(), [])

    def test_the_journal_lines(self):
        self.write(UCI)
        lines = lab_switch.lines()
        self.assertEqual(lines, [
            'LAB-SWITCH-ON: dns_cache_port 5353 (default 5354; H4 own carry DNS cache port)',
            'LAB-SWITCH-ON: dns_handback stop-server (default start; H3 DNS hand-back trigger)',
            'LAB-SWITCH-ON: gl_nudge 0 (default 1; H5 gl_nudge watch under Stop)',
            'LAB-SWITCH-INVALID: kpu_retry 999 ignored, default 0 used (H11 KERNEL-POLICY-UNVERIFIED re-verified s before BLOCKED)',
            'LAB-SWITCH-INVALID: bogus unknown option ignored'])
        for line in lines:
            self.assertNotIn('=', line)
        self.assertEqual(lab_switch.get('kpu_retry'), 0)
        self.assertIs(lab_switch.get('gl_nudge'), False)

    def test_a_value_set_to_its_default_writes_no_line(self):
        self.write('', gl_nudge='1', dns_cache_port='5354')
        self.assertEqual(lab_switch.lines(), [])

    def test_journal_logs_each_line(self):
        self.write(UCI)
        with patch.object(lab_switch, 'log') as log:
            out = lab_switch.journal()
        self.assertEqual([c.args[0] for c in log.call_args_list], out)

    def test_action_rate_limit(self):
        with patch.object(lab_switch, 'log') as log:
            self.assertTrue(lab_switch.action('x_test_once', 'a', 0))
            self.assertFalse(lab_switch.action('x_test_once', 'b', 0))
            self.assertTrue(lab_switch.action('x_test_free', 'c'))
            self.assertTrue(lab_switch.action('x_test_free', 'd'))
        self.assertEqual(log.call_count, 3)
        self.assertTrue(log.call_args_list[0].args[0].startswith('LAB-SWITCH-ACTION: x_test_once '))


class DnsCache(Lab):
    DEVS = [{'dev': 'wgclient1', 'ifindex': '7'}]

    def test_defaults_are_the_a1247_cache(self):
        self.assertEqual(own_carry.DNS_PORT, '5354')
        self.assertEqual(own_carry.DNS_CACHE_MODE, 'dnsmasq')
        self.assertEqual(own_carry.cache_start_argv('/r/carry-dns.conf', '/var/run/homensai-vpn'),
                         ['sh', '-c', 'exec dnsmasq -C "$1" </dev/null >/dev/null 2>&1', 'sh', '/r/carry-dns.conf'])
        self.assertNotIn('use-stale-cache', own_carry.dns_conf('192.168.8.1', '/var/run/homensai-vpn', self.DEVS))

    def test_h1_stale_cache_line(self):
        self.write('', dns_stale_cache='1')
        conf = own_carry.dns_conf('192.168.8.1', '/var/run/homensai-vpn', self.DEVS)
        self.assertIn('\nuse-stale-cache\n', conf)

    def test_h4_link_and_copy_commands(self):
        link = own_carry.cache_start_argv('/r/c.conf', '/var/run/homensai-vpn', 'link')
        self.assertEqual(link[-1], '/var/run/homensai-vpn-dns/hv-dnscache')
        self.assertIn('ln -sfn', link[2])
        copy = own_carry.cache_start_argv('/r/c.conf', '/var/run/homensai-vpn', 'copy')
        self.assertIn('cp "$b" "$2.tmp"', copy[2])
        self.assertTrue(copy[2].endswith('exec "$2" -C "$1" </dev/null >/dev/null 2>&1'))

    def test_gl_dns_live_counts_live_pid_files(self):
        with tempfile.TemporaryDirectory() as run, tempfile.TemporaryDirectory() as proc:
            for name, pid in (('dnsmasq.cfg01411c.pid', '101'), ('dnsmasq.lan2.pid', '102'), ('other.pid', '103')):
                Path(run, name).write_text(pid + '\n')
            os.mkdir(os.path.join(proc, '101'));Path(proc, '101', 'stat').write_text('101 (dnsmasq) S 1')
            self.assertEqual(own_carry.gl_dns_live(run, proc), 1)
            os.mkdir(os.path.join(proc, '102'));Path(proc, '102', 'stat').write_text('102 (dnsmasq) S 1')
            self.assertEqual(own_carry.gl_dns_live(run, proc), 2)
        self.assertIsNone(own_carry.gl_dns_live('/nonexistent-a1248', '/proc'))


class Handback(Lab):
    def backend(self, live):
        b = Mock()
        b.gl_dns_live.side_effect = list(live)
        b.own_dns_server.return_value = True
        b.own_dns_release.return_value = True
        return b

    def run_marker(self, mode, live):
        if mode is not None:self.write('', dns_handback=mode)
        b = self.backend(live)
        marker = {'own': True, 'dev': 'wgclient1', 'own_at': 70.0}
        with patch.object(pair_auto, 'carry_store', side_effect=lambda row: row), patch.object(pair_auto, 'carry_log'), \
                patch.object(lab_switch, 'log'):
            for _ in live:
                marker = pair_own._handback_stop(b, marker, 90.0)
        return b, marker

    def test_default_start_never_reads(self):
        b, marker = self.run_marker(None, [3, 0])
        b.gl_dns_live.assert_not_called();b.own_dns_server.assert_not_called();b.own_dns_release.assert_not_called()
        self.assertNotIn('dns_live_peak', marker)

    def test_stop_server_on_fewer_live(self):
        b, marker = self.run_marker('stop-server', [3, 3, 1])
        b.own_dns_server.assert_called_once_with();b.own_dns_release.assert_not_called()
        self.assertEqual(marker['dns_server'], 90.0);self.assertEqual(marker['dns_live_peak'], 1)

    def test_stop_router_hands_without_proof(self):
        b, marker = self.run_marker('stop-router', [3, 0])
        b.own_dns_release.assert_called_once_with();b.own_dns_server.assert_not_called()
        self.assertEqual(marker['dns_handed'], 90.0)

    def test_steady_live_does_nothing(self):
        b, marker = self.run_marker('stop-server', [3, 3, 3])
        b.own_dns_server.assert_not_called();self.assertEqual(marker['dns_live_peak'], 3)

    def test_stall_values_follow_the_switches(self):
        self.assertEqual((pair_own._stall_span(), pair_own._stall_min()), (pair_own.OWN_DNS_STALL_SPAN, pair_own.OWN_DNS_STALL_MIN))
        self.write('', dns_stall_span='2', dns_stall_min='1')
        self.assertEqual((pair_own._stall_span(), pair_own._stall_min()), (2, 1))


class BootSwitches(Lab):
    def test_h5_nudge_default_poll_and_off(self):
        self.assertEqual(gl_nudge.poll_passes(), (gl_nudge.POLL, gl_nudge.PASSES))
        self.write('', gl_nudge_poll='5')
        self.assertEqual(gl_nudge.poll_passes(), (5, gl_nudge.WINDOW // 5))
        self.write('', gl_nudge='0')
        with patch('gl_nudge.watch') as watch, patch.object(pair_auto, '_uptime', return_value=66.0), patch.object(lab_switch, 'log') as log:
            self.assertEqual(pair_auto.stop_nudge(Mock()), 'OFF')
        watch.assert_not_called();self.assertIn('LAB-SWITCH-ACTION: gl_nudge 0', log.call_args.args[0])

    def test_h5_default_nudge_runs(self):
        with patch('gl_nudge.watch', return_value='up') as watch:
            self.assertEqual(pair_auto.stop_nudge(Mock()), 'up')
        watch.assert_called_once()

    def test_h8_prep_early(self):
        with patch('preparation_control.autostart_after_stop', return_value='R') as restore:
            self.assertEqual(pair_auto.stop_restore(), 'R')
            self.write('', prep_early='0')
            with patch.object(pair_auto, '_uptime', return_value=60.0), patch.object(lab_switch, 'log'):
                self.assertIsNone(pair_auto.stop_restore())
        restore.assert_called_once_with()

    def test_h8_boot_keep_primary(self):
        recovery = {'return_policy': 'hold_reserve'}
        with patch('recovery_settings.priority_role', return_value='source'):
            self.assertTrue(pair_auto.boot_keeps_primary(recovery))
            self.write('', boot_keep_primary='0')
            with patch.object(lab_switch, 'log'):
                self.assertFalse(pair_auto.boot_keeps_primary(recovery))

    def test_h9_stop_quick(self):
        with patch.object(pair_auto, 'owner_stop', return_value=True), patch.object(pair_auto, 'intent', return_value={'mode': 'off'}):
            self.assertTrue(pair_auto.stop_quick({}))
            self.write('', stop_quick='0')
            with patch.object(lab_switch, 'log'):
                self.assertFalse(pair_auto.stop_quick({}))
        with patch.object(pair_auto, 'owner_stop', return_value=False):
            self.assertFalse(pair_auto.stop_quick({}))

    def test_h7_ntp_wait(self):
        self.assertEqual(pair_auto.lab_boot_start('wwan', lambda s: None), 'OFF')
        self.write('', ntp_wait='10')
        clock = {'up': 60.0, 'wall': 1000.0}
        def nap(seconds):
            clock['up'] += seconds;clock['wall'] += seconds
            if clock['up'] >= 63:clock['wall'] += 0 if clock.get('stepped') else 31;clock['stepped'] = True
        with patch.object(pair_auto, '_uptime', side_effect=lambda: clock['up']), patch('time.time', side_effect=lambda: clock['wall']), \
                patch.object(lab_switch, 'log') as log:
            self.assertEqual(pair_auto.lab_boot_start('wwan', nap), 'STEP')
        self.assertIn('wall clock stepped 31 s', log.call_args.args[0])
        clock = {'up': 60.0, 'wall': 1000.0}
        def flat(seconds):
            clock['up'] += seconds;clock['wall'] += seconds
        with patch.object(pair_auto, '_uptime', side_effect=lambda: clock['up']), patch('time.time', side_effect=lambda: clock['wall']), \
                patch.object(lab_switch, 'log') as log:
            self.assertEqual(pair_auto.lab_boot_start('wwan', flat), 'TIMEOUT')
        self.assertGreaterEqual(clock['up'], 70.0);self.assertLess(clock['up'], 71.5)

    def test_h6_boot_hook_line(self):
        self.write('', boot_hook='lan')
        with patch.object(pair_auto, '_uptime', return_value=31.0), patch.object(lab_switch, 'log') as log:
            self.assertEqual(pair_auto.lab_boot_start('lan', lambda s: None), 'OFF')
        self.assertIn('boot watcher started by lan at 31 s', log.call_args.args[0])

    def test_h11_kpu_retry(self):
        bad = {'verified': False, 'repairable_missing': False, 'code': 'KERNEL-POLICY-UNVERIFIED'}
        good = {'verified': True, 'role': 'source'}
        b = Mock();b.attest_policy.side_effect = [bad, good]
        self.assertIs(pair_auto.kpu_tolerate(b, {}, bad, lambda s: None), bad)
        b.attest_policy.assert_not_called()
        self.write('', kpu_retry='5')
        with patch.object(lab_switch, 'log'):
            self.assertIs(pair_auto.kpu_tolerate(b, {}, bad, lambda s: None), good)
        self.assertEqual(b.attest_policy.call_count, 2)
        b = Mock();b.attest_policy.return_value = bad
        with patch.object(lab_switch, 'log'):
            self.assertEqual(pair_auto.kpu_tolerate(b, {}, bad, lambda s: None), bad)
        self.assertEqual(b.attest_policy.call_count, 5)
        missing = {'verified': False, 'repairable_missing': True}
        b = Mock()
        self.assertIs(pair_auto.kpu_tolerate(b, {}, missing, lambda s: None), missing)
        b.attest_policy.assert_not_called()

    def test_h6_stop_seed_early_hook(self):
        b = Mock()
        with patch.object(pair_own, '_stop_seed', return_value='SEEDED') as seed, patch.object(pair_auto, '_uptime', return_value=28.0),                 patch.object(pair_own, 'own_gate', return_value=('BOOT-CARRY-NOT-WANTED', None)):
            self.assertEqual(pair_own.lab_seed_early(b, 'lan'), 'OFF')  # default 'late': the LAN ifup does nothing
            self.write('', stop_seed='off')
            self.assertEqual(pair_own.lab_seed_early(b, 'lan'), 'OFF')
            seed.assert_not_called()
            self.write('', stop_seed='early')
            self.assertEqual(pair_own.lab_seed_early(b, 'lan'), 'SEEDED')
            seed.assert_called_once_with(b, 'lan ifup')
        with patch.object(pair_own, '_stop_seed') as seed, patch.object(pair_auto, '_uptime', return_value=28.0),                 patch.object(pair_own, 'own_gate', return_value=(None, None)):
            self.assertEqual(pair_own.lab_seed_early(b, 'lan'), 'WANTED')  # Auto wanted: the normal boot path, nothing here
            seed.assert_not_called()
        with patch.object(pair_own, '_stop_seed') as seed, patch.object(pair_auto, '_uptime', return_value=80.0), patch.object(lab_switch, 'log'):
            self.assertEqual(pair_own.lab_seed_early(b, 'lan'), 'LATE')
            seed.assert_not_called()

    def test_h6_stop_seed_modes(self):
        b = Mock();b.carry_pair.return_value = [{'id': 'wg1'}]
        with patch.object(pair_own.wgs, 'seed_boot', return_value='SEEDED') as seed, patch.object(pair_auto, '_uptime', return_value=66.0),                 patch.object(lab_switch, 'log') as log:
            os.unlink(self.path);lab_switch.reset()
            self.assertEqual(pair_own._stop_seed(b), 'SEEDED')  # late without a section lab: exactly -47, no new line
            log.assert_not_called();seed.assert_called_once_with(b, [{'id': 'wg1'}], True)
            self.write('', stop_seed='late')
            self.assertEqual(pair_own._stop_seed(b), 'SEEDED')
            self.assertIn('LAB-SWITCH-ACTION: stop_seed late: KEPT-STOP seed at 66 s by the WAN watcher: SEEDED', log.call_args.args[0])
            self.write('', stop_seed='off');seed.reset_mock()
            self.assertEqual(pair_own._stop_seed(b), 'LAB-OFF')
            seed.assert_not_called()  # no seed under Stop (before -31): seed_boot never runs, nothing written
            self.assertIn('stop_seed off: no WG seed under Stop at 66 s', log.call_args.args[0])

    def test_h12_adopt_firewall(self):
        state = {'protected': {'wireguard': 'w1', 'ovpnclient': 'o1', 'firewall': 'f1', 'route_policy': 'r1', 'wireless': 'l1', 'dhcp': 'd1',
                               'gl-dns-v2': 'g1'}, 'interfaces': {'wgclient1': 'wgclient', 'ovpnclient1': 'ovpnclient'}}
        observed = dict(state['protected'], firewall='f2')
        with patch.object(pair_auto, 'configs', return_value=observed), patch.object(pair_auto, 'firewall_bytes', return_value=b'x'):
            row = pair_auto.readopt_class(state, 'PAIR-EXTERNAL-CONFIG-CHANGE', now=5.0)
            self.assertEqual((row['decision'], row['why']), ('HOLD', 'FOREIGN-PACKAGES'))
            self.write('', adopt_firewall='1')
            with patch.object(lab_switch, 'log') as log:
                row = pair_auto.readopt_class(state, 'PAIR-EXTERNAL-CONFIG-CHANGE', now=5.0)
            self.assertEqual((row['decision'], row['why'], row['packages']), ('ADOPT', 'ADOPT-PACKAGES-ONLY', ['firewall']))
            self.assertIn('LAB-SWITCH-ACTION: adopt_firewall 1', log.call_args.args[0])
            observed['wireguard'] = 'w2'
            row = pair_auto.readopt_class(state, 'PAIR-EXTERNAL-CONFIG-CHANGE', now=5.0)
            self.assertEqual(row['decision'], 'HOLD')  # the VPN profiles are still held



class HotplugLab(unittest.TestCase):
    """61-homensai-carry with a stub uci: defaults = -47 (lan: nothing); boot_hook lan starts the watcher on the LAN ifup;
    stop_seed early runs lab-seed-stop on it; fw_repair fast only kicks on any other ifup."""
    SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'files', 'etc', 'hotplug.d', 'iface', '61-homensai-carry')

    def run_event(self, iface, values):
        import shutil
        import subprocess
        import time
        sh = shutil.which('sh')
        if sh is None or os.name == 'nt':self.skipTest('needs a POSIX sh')
        tmp = tempfile.mkdtemp();self.addCleanup(shutil.rmtree, tmp, True)
        run = os.path.join(tmp, 'run');auto = os.path.join(tmp, 'auto.lua');Path(auto).write_text('')
        Path(tmp, 'uptime').write_text('31.20 10.00\n')
        bindir = os.path.join(tmp, 'bin');os.mkdir(bindir)
        Path(bindir, 'lua').write_text('#!/bin/sh\necho "$@" >> "%s"\n' % os.path.join(tmp, 'lua.args'));os.chmod(os.path.join(bindir, 'lua'), 0o755)
        cases = ''.join('    homensai_vpn.lab.%s) echo %s ;;\n' % kv for kv in values.items())
        Path(bindir, 'uci').write_text('#!/bin/sh\ncase "$3" in\n%s    *) exit 1 ;;\nesac\n' % cases);os.chmod(os.path.join(bindir, 'uci'), 0o755)
        Path(tmp, 'hotplug').write_text(Path(self.SCRIPT).read_text().replace('/proc/uptime', os.path.join(tmp, 'uptime')))
        env = dict(os.environ, ACTION='ifup', INTERFACE=iface, HOMENSAI_CARRY_RUN=run, HOMENSAI_CARRY_AUTO=auto, PATH=bindir + ':' + os.environ.get('PATH', ''))
        subprocess.run([sh, os.path.join(tmp, 'hotplug')], env=env, check=True, timeout=10)
        args = Path(tmp, 'lua.args')
        for _ in range(50):
            if args.exists():break
            time.sleep(0.02)
        kick = Path(run, 'carry.kick')
        return (kick.read_text() if kick.exists() else None), (args.read_text().split()[1:] if args.exists() else None)

    def test_defaults_do_nothing_for_the_lan(self):
        self.assertEqual(self.run_event('lan', {}), (None, None))

    def test_boot_hook_lan_starts_the_watcher(self):
        self.assertEqual(self.run_event('lan', {'boot_hook': 'lan'}), ('31 lan\n', ['carry-watch', 'lan']))

    def test_stop_seed_early_runs_the_seed_only(self):
        self.assertEqual(self.run_event('lan', {'stop_seed': 'early'}), (None, ['lab-seed-stop', 'lan']))

    def test_fw_repair_fast_only_kicks(self):
        self.assertEqual(self.run_event('lan', {'fw_repair': 'fast'}), ('31 lan\n', None))


if __name__ == '__main__':
    unittest.main()
