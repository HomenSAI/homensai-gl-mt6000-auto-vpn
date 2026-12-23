# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-72e: the GL takeover (owner 24.11 08:20 «Если что-то в GL мешает, забирай на себя, а в GL отключай, оптимизируй»;
private/ownvpn/DECISION-GL-TAKEOVER-20261124.ru.md, inventory and decisions private/ownvpn/TAKEOVER-72E.ru.md).
- the copy records GL's route policy (route_policy.global.enabled = '1') and the marker /tmp/run/vpn-client-booted;
- the hand-off takes GL's route policy runtime LAST by GL's own switch (option '0' + rtp2.sh, the marker removed): its mangle chains,
  ip rules, DNS conntrack zones and the dnsmasq pair per GL client no longer run (vpn-client stop is a no-op on GL 4.11.0);
- the return puts the option and the marker back BEFORE `vpn-client start` (rtp2.sh exits without the marker: after a boot with the mode
  on GL's rules were never rebuilt by the -72d return);
- the healer takes again what GL brought back while the mode is on (VPN-OWN-157); the observer shows it (status gl_takeover);
- the return checks «GL before == after» against the copy (VPN-OWN-158);
- the rtp2.sh step gets the GL deadline.
Explicit expectations (they FAIL on the -72d code); the Lua twin answers like Python (ov_driver_e72.lua: pure cases, ov_driver_e72b.lua:
the App-level wiring)."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PKG = ROOT.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import gen_ov_cases_e72 as G  # noqa: E402
import ov_codes  # noqa: E402
import ov_exec  # noqa: E402
import ov_main  # noqa: E402
import ov_plan  # noqa: E402
import test_ov_core as core  # noqa: E402

CASES = json.loads((HERE / 'ov_cases_e72.json').read_text(encoding='utf-8'))
LUA = shutil.which('lua5.1')
POSIX = os.name == 'posix' and shutil.which('sh') is not None
C = ov_codes.code
norm = core.norm
BY = {c['name']: c for c in CASES['cases']}
HP = ov_plan.GL_HOTPLUG
NETWORK = ("network.wgclient1=interface\nnetwork.wgclient1.proto='wgclient'\nnetwork.wgclient2=interface\nnetwork.wgclient2.proto='wgclient'\n"
           "network.wgclient2.auto='1'\nnetwork.lan=interface\nnetwork.lan.proto='static'\n")


def out_of(name):
    return BY[name]['out']


def lua_run(driver, *args):
    r = subprocess.run([LUA, str(HERE / driver)] + [str(a) for a in args], capture_output=True, text=True, encoding='utf-8')
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver %s: rc=%d %s' % (driver, r.returncode, r.stderr[-800:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


def lua_app(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_e72b.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'), timeout=60)
    if r.returncode != 0:
        raise AssertionError(r.stderr[-1500:])
    return json.loads(r.stdout)


class SharedCasesCurrent(unittest.TestCase):
    def test_cases_file_is_what_the_reference_produces(self):
        self.assertEqual(norm(json.loads(json.dumps(G.build()))), norm(CASES),
                         'ov_cases_e72.json is stale: run python router/ownvpn/tests/gen_ov_cases_e72.py and review the diff')

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin_answers_like_python(self):
        got = lua_run('ov_driver_e72.lua', ROOT, HERE / 'ov_cases_e72.json')
        self.assertEqual(len(got), len(CASES['cases']))
        for g, c in zip(got, CASES['cases']):
            with self.subTest(c['name']):
                self.assertEqual(g['name'], c['name'])
                self.assertEqual(norm(g['out']), norm(c['out']))


class TheCopy(unittest.TestCase):
    def test_the_route_policy_item_is_taken_only_when_gl_runs_its_policy(self):
        self.assertEqual(out_of('backup-takes-the-route-policy-when-on')['rtp'], {'enabled': '1', 'booted': True})
        self.assertEqual(out_of('backup-marker-absent')['rtp'], {'enabled': '1', 'booted': False})
        for name in ('backup-policy-off-nothing-to-take', 'backup-policy-option-absent', 'backup-policy-foreign-value',
                     'backup-setting-off-no-rtp'):
            self.assertNotIn('rtp', out_of(name), name)
        self.assertIsNone(out_of('rtp-of-an-old-copy'))      # a -72d copy: the route policy was never taken, nothing to give back
        self.assertIsNone(out_of('rtp-damaged'))

    def check_backup(self, fn):
        with tempfile.TemporaryDirectory() as d:
            conf, ram, root = os.path.join(d, 'c'), os.path.join(d, 'r'), os.path.join(d, 'root')
            for x in (conf, ram, root + '/etc/rc.d', root + '/tmp/run', os.path.dirname(root + HP)):
                os.makedirs(x)
            for n in ('S95vpn-client', 'K10vpn-client'):
                open(root + '/etc/rc.d/' + n, 'w').close()
            open(root + ov_plan.GL_BOOTED, 'w').close()
            open(root + HP, 'w').close()
            on = fn({'conf': conf, 'ram': ram, 'root': root, 'rp': '1', 'network': NETWORK})
            off = fn({'conf': conf, 'ram': ram, 'root': root, 'rp': '1', 'network': NETWORK, 'setting': 'off'})
        self.assertEqual(on['rtp'], {'enabled': '1', 'booted': True})
        self.assertEqual((on['links'], on['hotplug']), (['K10vpn-client', 'S95vpn-client'], True))
        self.assertNotIn('rtp', off)      # the stand switch gl_takeover=off: the -72d hand-off

    def test_the_app_reads_the_option_and_the_marker(self):
        def py(case):
            app = ov_main.App(case['conf'], case['ram'], out=lambda line: None)
            app.root = case['root']
            if case.get('setting'):
                app.settings['gl_takeover'] = case['setting']
            app.ctx.run = fake_run(case)
            return json.loads(json.dumps(app.gl_backup()))
        self.check_backup(py)

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_the_app_reads_the_option_and_the_marker_lua(self):
        self.check_backup(lambda case: lua_app(dict(case, op='backup'))['backup'])

    def test_the_settings_default_and_the_stand_switch(self):
        self.assertEqual((ov_main.SETTINGS['gl_takeover'], ov_main.SETTINGS['gl_watch']), ('on', 60))
        self.assertFalse(ov_main._same_type('gl_watch', 60, 1))      # never a healer that runs every second
        self.assertTrue(ov_main._same_type('gl_watch', 60, 5))
        self.assertFalse(ov_main._same_type('gl_takeover', 'on', False))


class HandOffAndReturnOrder(unittest.TestCase):
    def argvs(self, name):
        return [s['argv'] for s in out_of(name)['steps']]

    def test_the_route_policy_goes_last_by_gls_own_switch_and_its_undo_rebuilds_it(self):
        st = out_of('off-steps-route-policy-last')['steps']
        # -73 indep: after GL's own switch one `network reload` makes the kernel follow GL's config (GL's ip rules / dnsmasq go)
        self.assertEqual(st[-1]['argv'], ['ubus', 'call', 'network', 'reload'])
        st = st[:-1]
        # a12-73 stand: before the reload GL's VPN rules of uci network go to the neutral file (the undo puts them back)
        self.assertEqual((st[-1]['argv'], st[-1]['stdin'], st[-1]['undo']), (['sh', '-s'], 'sh:netrules-off',
                                                                          {'argv': ['sh', '-s'], 'stdin': 'sh:netrules-on'}))
        st = st[:-1]
        self.assertEqual(st[-1]['argv'], ['sh', '-c', ov_plan.RTP_OFF])
        self.assertEqual(st[-1]['undo']['argv'], ['sh', '-c', ov_plan.rtp_on(True, True)])
        self.assertTrue(all(s['argv'][:3] != ['sh', '-c', ov_plan.RTP_OFF] for s in st[:-1]))
        self.assertIn('uci set route_policy.global.enabled=0 && uci commit route_policy', ov_plan.RTP_OFF)
        self.assertIn('rtp2.sh not_reload_network', ov_plan.RTP_OFF)      # GL's boot form: no `network reload`
        self.assertTrue(ov_plan.RTP_OFF.endswith('rm -f ' + ov_plan.GL_BOOTED))

    def test_every_gl_argv_is_safe_for_the_lua_executor(self):
        # kernel suite gl21 (first run of -72e): the Lua Ctx:run refuses a ' or a newline in an argv (ov_exec.lua shq) - the quoted
        # `enabled='0'` crashed the Lua enable while Python passed. Every argv and undo argv of the hand-off, the return and the healer:
        argvs = []
        for name in [c['name'] for c in CASES['cases'] if c['fn'] in ('plan.gl_off_steps', 'plan.gl_restore_steps')]:
            for s in out_of(name)['steps']:
                argvs += [s.get('argv') or [], (s.get('undo') or {}).get('argv') or []]
        argvs += ov_plan.gl_heal_steps(list(ov_plan.TAKE_ITEMS))
        for argv in argvs:
            for a in argv:
                self.assertFalse("'" in a or '\n' in a or '\0' in a, a)

    def test_a_72d_copy_hands_off_exactly_as_before(self):
        self.assertEqual(len(self.argvs('off-steps-old-copy-as-72d')), len(self.argvs('off-steps-route-policy-last')) - 3)  # - RTP_OFF - netrules - the network reload (-73)
        self.assertNotIn('rtp2.sh', json.dumps(out_of('off-steps-old-copy-as-72d')))
        self.assertNotIn('rtp2.sh', json.dumps(out_of('restore-steps-old-copy-as-72d')))

    def test_the_return_puts_the_option_and_the_marker_back_before_vpn_client_start(self):
        av = self.argvs('restore-steps-route-policy-before-start')
        i = av.index(['sh', '-c', ov_plan.rtp_on(True, False)])
        self.assertLess(i, av.index(['/etc/init.d/vpn-client', 'enable']))
        self.assertLess(i, av.index(['/etc/init.d/vpn-client', 'start']))
        self.assertGreater(i, av.index(['uci', 'batch']))
        self.assertIn('touch ' + ov_plan.GL_BOOTED, av[i][2])
        self.assertNotIn('rtp2.sh', av[i][2])      # GL's own `vpn-client start` rebuilds it (one run, not two)
        # the marker was not there before: it is not created by the return (exactly as before)
        av2 = self.argvs('restore-steps-marker-absent')
        self.assertIn(['sh', '-c', ov_plan.rtp_on(False, False)], av2)
        self.assertNotIn('touch', ov_plan.rtp_on(False, False))

    def test_gls_network_vpn_rules_go_and_come_back_exactly(self):
        # a12-73 stand (24.11 23:40): GL's uci network VPN rules (800 / 6000 / 9910 / 9920) survived the route policy switch: taken once
        # into the neutral file, back at the return BEFORE GL's VPN service starts (then a network reload puts them in the kernel)
        off = out_of('off-steps-route-policy-last')
        self.assertEqual(off['texts']['sh:netrules-off'], ov_plan.NETRULES_OFF)
        for sec in ('novpn_to_main', 'vpn_leak_block', 'vpn_block_[A-Za-z0-9_]+_leak', 'main_static_net'):
            self.assertIn(sec, ov_plan.NETRULES_OFF)
        # a second take keeps the first copy of a section; a NEW GL section (a new client's leak rule) is added and taken too (Nano X2)
        self.assertIn('grep -q "^network\\.$s=" "$f" ||', ov_plan.NETRULES_OFF)
        self.assertIn('uci -q delete "network.$s"', ov_plan.NETRULES_OFF)
        self.assertIn('ubus call network reload', ov_plan.NETRULES_ON)
        av = self.argvs('restore-steps-route-policy-before-start')
        i = av.index(['sh', '-s'])
        self.assertLess(i, av.index(['/etc/init.d/vpn-client', 'start']))
        self.assertEqual(out_of('restore-steps-route-policy-before-start')['texts']['sh:netrules-on'], ov_plan.NETRULES_ON)
        self.assertNotIn(['sh', '-s'], self.argvs('off-steps-old-copy-as-72d'))  # a -72d copy took nothing of GL's VPN rules

    def test_the_rtp2_step_gets_the_gl_deadline(self):
        self.assertEqual(out_of('timeout-route-policy-step'), ov_exec.GL_CMD_TIMEOUT)
        self.assertEqual(out_of('timeout-route-policy-undo'), ov_exec.GL_CMD_TIMEOUT)
        self.assertEqual(out_of('timeout-marker-only-stays-short'), ov_exec.CMD_TIMEOUT)


@unittest.skipUnless(POSIX, 'needs a POSIX sh')
class TheScriptsInAShell(unittest.TestCase):
    """RTP_OFF / rtp_on run in a real sh against a fake `uci` and a fake rtp2.sh (the paths moved into a temporary directory)."""

    def run_script(self, text, marker, uci_rc=0):
        d = tempfile.mkdtemp()
        try:
            os.makedirs(d + '/bin')
            log = d + '/log'
            with open(d + '/bin/uci', 'w') as f:
                f.write('#!/bin/sh\necho "uci $*" >> %s\nexit %d\n' % (log, uci_rc))
            with open(d + '/rtp2.sh', 'w') as f:
                f.write('#!/bin/sh\necho "rtp2 $*" >> %s\n' % log)
            for p in (d + '/bin/uci', d + '/rtp2.sh'):
                os.chmod(p, 0o755)
            if marker:
                open(d + '/booted', 'w').close()
            t = (text.replace(ov_plan.GL_BOOTED, d + '/booted').replace(ov_plan.GL_RTP, d + '/rtp2.sh')
                 .replace('/tmp/resolv.conf.d', d + '/resolv').replace('/tmp/hosts.vpn', d + '/hosts'))
            r = subprocess.run(['sh', '-c', t], env=dict(os.environ, PATH=d + '/bin:' + os.environ.get('PATH', '')), capture_output=True,
                               text=True)
            lines = []
            if os.path.exists(log):
                with open(log) as f:
                    lines = f.read().split('\n')[:-1]
            return r.returncode, lines, os.path.exists(d + '/booted'), os.path.isdir(d + '/resolv')
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_off_with_the_marker_runs_gls_cleanup_and_removes_the_marker(self):
        rc, log, marker, _ = self.run_script(ov_plan.RTP_OFF, True)
        self.assertEqual((rc, marker), (0, False))
        # a12-97 (A1): the route_policy values at '0' are read before GL's run and pinned to '0' again after it
        self.assertEqual(log, ["uci set route_policy.global.enabled=0", 'uci commit route_policy', 'uci -q -X show route_policy',
                               'rtp2 not_reload_network', 'uci set route_policy.global.enabled=0', 'uci commit route_policy'])

    def test_off_without_the_marker_only_sets_the_option(self):
        rc, log, marker, _ = self.run_script(ov_plan.RTP_OFF, False)
        self.assertEqual((rc, marker, log[-1]), (0, False, 'uci commit route_policy'))

    def test_a_failing_rtp2_fails_the_step_and_keeps_the_marker(self):
        # Nano a72e p1 X1: the failure of GL's cleanup is not hidden behind the final rm -f
        d = tempfile.mkdtemp()
        try:
            text = ov_plan.RTP_OFF.replace(ov_plan.GL_RTP, d + '/rtp2.sh')
            with open(d + '/rtp2.sh', 'w') as f:
                f.write('#!/bin/sh\nexit 3\n')
            os.chmod(d + '/rtp2.sh', 0o755)
            os.makedirs(d + '/bin')
            with open(d + '/bin/uci', 'w') as f:
                f.write('#!/bin/sh\nexit 0\n')
            os.chmod(d + '/bin/uci', 0o755)
            open(d + '/booted', 'w').close()
            r = subprocess.run(['sh', '-c', text.replace(ov_plan.GL_BOOTED, d + '/booted')],
                               env=dict(os.environ, PATH=d + '/bin:' + os.environ.get('PATH', '')))
            self.assertEqual((r.returncode, os.path.exists(d + '/booted')), (1, True))
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_a_failing_uci_fails_the_step_and_touches_nothing_else(self):
        rc, log, marker, _ = self.run_script(ov_plan.RTP_OFF, True, uci_rc=1)
        self.assertEqual((rc, marker), (1, True))
        self.assertNotIn('rtp2 not_reload_network', log)

    def test_the_undo_rebuilds_with_the_marker(self):
        rc, log, marker, dirs = self.run_script(ov_plan.rtp_on(True, True), False)
        self.assertEqual((rc, marker, dirs), (0, True, True))
        self.assertEqual(log, ["uci set route_policy.global.enabled=1", 'uci commit route_policy', 'rtp2 not_reload_network'])

    def test_the_return_step_leaves_the_rebuild_to_vpn_client_start(self):
        rc, log, marker, _ = self.run_script(ov_plan.rtp_on(True, False), False)
        self.assertEqual((rc, marker), (0, True))
        self.assertNotIn('rtp2 not_reload_network', log)
        rc, log, marker, _ = self.run_script(ov_plan.rtp_on(False, True), False)
        self.assertEqual((rc, marker), (0, False))


def fake_run(case, calls=None, rc_box=None):
    def run(args, *a, **k):
        if calls is not None and args[:3] not in (['uci', '-q', 'get'], ['uci', '-q', 'show']):  # reads (-73 indep: show route_policy)
            calls.append(list(args))
        if args[:3] == ['uci', '-q', 'get']:
            return (0, case['rp'] + '\n', '') if case.get('rp') is not None else (1, '', '')
        if args[:3] == ['uci', '-q', 'show']:
            return 0, case.get('network', ''), ''
        if args[:1] == ['ubus']:
            return 0, '{"up": false}', ''
        return (rc_box[0] if rc_box else 0), '', ''
    return run


def stand(d, backup, mode='on'):
    conf, ram, root = os.path.join(d, 'c'), os.path.join(d, 'r'), os.path.join(d, 'root')
    for x in (conf, ram, root + '/etc/rc.d', root + '/tmp/run', os.path.dirname(root + HP)):
        os.makedirs(x)
    with open(os.path.join(conf, 'gl-backup.json'), 'w') as f:
        json.dump(backup, f)
    with open(os.path.join(conf, 'mode.json'), 'w') as f:
        json.dump({'mode': mode}, f)
    return conf, ram, root


def gl_back(root):
    """GL brought everything back: the hotplug file, the vpn-client links, the marker (the option is answered by the fake uci)."""
    open(root + HP, 'w').close()
    open(root + '/etc/rc.d/S95vpn-client', 'w').close()
    open(root + ov_plan.GL_BOOTED, 'w').close()


class TheHealer(unittest.TestCase):
    ROUNDS = [0, 1, 1]  # works / fails / fails again (said once)
    CLOCKS = [0, 100000, 200000]  # far apart: the back-off of a taken item never holds these rounds

    def check(self, got):
        r1, r2, r3 = got
        self.assertEqual(r1['drift'], ['hotplug', 'links', 'rtp'])
        self.assertEqual(r1['cmds'], ov_plan.gl_heal_steps(['hotplug', 'links', 'rtp']))
        self.assertEqual([l.split(' ')[0] for l in r1['said']], [C('OWN-GL-RETAKEN')] * 3)
        self.assertTrue(all('ok=true' in l for l in r1['said']))
        self.assertTrue(r1['said'][0].startswith('VPN-OWN-157 item=hotplug'))
        self.assertEqual(len(r2['said']), 3)
        self.assertTrue(all('ok=false' in l for l in r2['said']))
        self.assertEqual((len(r3['said']), len(r3['cmds'])), (0, 3))      # still retried, said once per item

    def rounds_py(self, d, backup, rounds, rp='1', clocks=None):
        conf, ram, root = stand(d, backup)
        gl_back(root)
        lines = []
        app = ov_main.App(conf, ram, out=lines.append)
        app.root = root
        out = []
        for k, rc in enumerate(rounds):
            t = (clocks or self.CLOCKS)[k] if k < len(clocks or self.CLOCKS) else 0
            app.ctx.clock = lambda t=t: t
            calls, n0 = [], len(lines)
            app.ctx.run = fake_run({'rp': rp}, calls, [rc])
            drift = app.gl_heal()
            out.append({'drift': drift, 'cmds': calls, 'said': lines[n0:]})
        return out, ram

    def test_python(self):
        with tempfile.TemporaryDirectory() as d:
            got, ram = self.rounds_py(d, G.B, self.ROUNDS, clocks=self.CLOCKS)
            with open(os.path.join(ram, 'gl-takeover.json')) as f:
                st = json.load(f)
        self.check(got)
        self.assertEqual((st['healed'], sorted(st['failed'])), ({'hotplug': 1, 'links': 1, 'rtp': 1}, ['hotplug', 'links', 'rtp']))

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        with tempfile.TemporaryDirectory() as d:
            conf, ram, root = stand(d, G.B)
            gl_back(root)
            got = lua_app({'op': 'heal', 'conf': conf, 'ram': ram, 'root': root, 'rp': '1', 'rounds': self.ROUNDS,
                           'clocks': self.CLOCKS})['rounds']
        self.check(got)

    def check_backoff(self, got):
        # Nano a72e p2 X3: GL brings the items back at once again: the healer waits gl_watch*2 (120 s) before the 2nd taking, then 240 s
        r1, r2, r3, r4 = got
        self.assertEqual(len(r1['cmds']), 3)
        self.assertEqual((len(r2['cmds']), len(r2['said'])), (0, 0))      # 60 s later: held back
        self.assertEqual(len(r3['cmds']), 3)                              # 130 s: taken again
        self.assertEqual(len(r4['cmds']), 0)                              # 300 s: the next wait is 240 s (from 130)
        self.assertEqual(ov_plan.gl_heal_wait(1, 60), 120)
        self.assertEqual(ov_plan.gl_heal_wait(9, 60), ov_plan.HEAL_MAX)

    BACKOFF = ([0, 0, 0, 0], [0, 60, 130, 300])

    def test_a_gl_part_that_keeps_bringing_items_back_is_backed_off(self):
        with tempfile.TemporaryDirectory() as d:
            got, _ = self.rounds_py(d, G.B, self.BACKOFF[0], clocks=self.BACKOFF[1])
        self.check_backoff(got)

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_a_gl_part_that_keeps_bringing_items_back_is_backed_off_lua(self):
        with tempfile.TemporaryDirectory() as d:
            conf, ram, root = stand(d, G.B)
            gl_back(root)
            got = lua_app({'op': 'heal', 'conf': conf, 'ram': ram, 'root': root, 'rp': '1', 'rounds': self.BACKOFF[0],
                           'clocks': self.BACKOFF[1]})['rounds']
        self.check_backoff(got)

    def test_only_the_marker_when_the_option_stayed_off(self):
        with tempfile.TemporaryDirectory() as d:
            got, _ = self.rounds_py(d, G.B, [0], rp='0')
        self.assertEqual(got[0]['drift'], ['hotplug', 'links', 'marker'])
        self.assertEqual(got[0]['cmds'][-1], ['sh', '-c', ov_plan.RTP_OFF])      # GL's cleanup again (option 0), then the marker goes

    def test_never_outside_the_mode_and_never_on_a_72d_copy_for_the_policy(self):
        for mode in ('restoring', 'off', 'enabling'):
            with tempfile.TemporaryDirectory() as d:
                conf, ram, root = stand(d, G.B, mode)
                gl_back(root)
                app = ov_main.App(conf, ram, out=lambda line: None)
                app.root = root
                calls = []
                app.ctx.run = fake_run({'rp': '1'}, calls)
                self.assertEqual((app.gl_heal(), calls), ([], []), mode)
        with tempfile.TemporaryDirectory() as d:
            got, _ = self.rounds_py(d, G.B_OLD, [0])
        self.assertEqual(got[0]['drift'], ['hotplug', 'links'])

    def test_the_daemon_heals_inside_the_lock(self):
        src = (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        i = src.index("elif m == 'on' and pend is None and self.lock(wait=5):")  # a12-103: after the owner's return pickup (test_ov_fix103)
        self.assertLess(i, src.index('self.gl_watch()  # a12-72e'))
        # Nano a72e p2 X2: at the daemon start too, inside the try that releases the lock
        j = src.index('self.gl_watch(True)')
        self.assertLess(src.rindex('try:', 0, j), j)
        self.assertGreater(src.rindex('try:', 0, j), src.rindex('self.product_apply(True)', 0, j))
        lsrc = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        i = lsrc.index("elseif m=='on' and pend==nil and self:lock(5) then")  # a12-103: after the return pickup; -73 indep: gl_watch, the guarded gl_sync and the tick inside the lock
        self.assertLess(i, lsrc.index('local okt,err=pcall(function()', i))
        self.assertLess(lsrc.index('local okt,err=pcall(function()', i), lsrc.index('self:gl_watch()', i))
        self.assertLess(lsrc.index('self:gl_watch()', i), lsrc.index('pcall(self.gl_sync,self)', i))
        self.assertLess(lsrc.index('pcall(self.gl_sync,self)', i), lsrc.index('self:cmd_tick()', i))
        self.assertLess(lsrc.index('self:cmd_tick()', i), lsrc.index('self:unlock()', i))
        self.assertNotIn("if m=='on' then self:product_apply();self:gl_watch() end", lsrc)


class GlBeforeEqualsAfter(unittest.TestCase):
    AFTER_OK = "network.wgclient1=interface\nnetwork.wgclient1.proto='wgclient'\nnetwork.wgclient2=interface\nnetwork.wgclient2.proto='wgclient'\nnetwork.wgclient2.auto='1'\n"

    def backup(self):
        return ov_plan.gl_backup([{'.name': 'wgclient1', '.type': 'interface', 'proto': 'wgclient'},
                                  {'.name': 'wgclient2', '.type': 'interface', 'proto': 'wgclient', 'auto': '1'}],
                                 ['S95vpn-client'], ['wgclient2'], True, {'enabled': '1', 'booted': True})

    def prep(self, d, same):
        b = self.backup()
        conf, ram, root = stand(d, b, 'restoring')
        open(root + HP, 'w').close()
        open(root + '/etc/rc.d/S95vpn-client', 'w').close()
        if same:
            open(root + ov_plan.GL_BOOTED, 'w').close()
        return b, conf, ram, root

    def said_py(self, same):
        with tempfile.TemporaryDirectory() as d:
            b, conf, ram, root = self.prep(d, same)
            lines = []
            app = ov_main.App(conf, ram, out=lines.append)
            app.root = root
            app.ctx.run = fake_run({'rp': '1' if same else '0', 'network': self.AFTER_OK})
            app._restore_done(b, {'phase': 'COMMITTED'}, 'owner')
            return lines

    def test_exactly_as_before_says_nothing(self):
        self.assertEqual(self.said_py(True), [])

    def test_a_difference_is_named(self):
        lines = self.said_py(False)
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith('VPN-OWN-158 items=rtp,marker reason=owner'), lines[0])

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        for same in (True, False):
            with tempfile.TemporaryDirectory() as d:
                b, conf, ram, root = self.prep(d, same)
                got = lua_app({'op': 'done', 'conf': conf, 'ram': ram, 'root': root, 'rp': '1' if same else '0', 'network': self.AFTER_OK,
                               'backup': b})['said']
            self.assertEqual(norm(got), norm(self.said_py(same)))


class TheObserver(unittest.TestCase):
    def check(self, gt):
        self.assertEqual(gt['taken'], ['hotplug', 'auto', 'links', 'clients', 'rtp', 'marker', 'netrules'])  # a12-73 stand: + netrules
        self.assertEqual(gt['state'], {'hotplug': 'gl', 'links': 'gl', 'rtp': 'gl', 'marker': 'gl'})

    def test_python(self):
        with tempfile.TemporaryDirectory() as d:
            conf, ram, root = stand(d, G.B)
            gl_back(root)
            lines = []
            app = ov_main.App(conf, ram, out=lines.append)
            app.root = root
            app.ctx.clock = lambda: 0
            app.ctx.run = fake_run({'rp': '1'}, None, [1])
            app.cmd_status()
            self.check(json.loads(lines[-1])['gl_takeover'])

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        with tempfile.TemporaryDirectory() as d:
            conf, ram, root = stand(d, G.B)
            gl_back(root)
            self.check(lua_app({'op': 'status', 'conf': conf, 'ram': ram, 'root': root, 'rp': '1', 'rc': 1})['gl_takeover'])

    def test_no_view_when_the_mode_is_off(self):
        with tempfile.TemporaryDirectory() as d:
            conf, ram, root = stand(d, G.B, 'off')
            lines = []
            app = ov_main.App(conf, ram, out=lines.append)
            app.root = root
            app.ctx.clock = lambda: 0
            app.ctx.run = fake_run({'rp': '1'}, None, [1])
            app.cmd_status()
            self.assertIsNone(json.loads(lines[-1])['gl_takeover'])


class Codes(unittest.TestCase):
    def test_the_new_codes(self):
        for key, num, cls in (('OWN-GL-TAKEN', '156', 'info'), ('OWN-GL-RETAKEN', '157', 'temp'), ('OWN-GL-RESTORE-DIFF', '158', 'temp')):
            c = C(key)
            self.assertEqual(c, 'VPN-OWN-' + num)
            self.assertEqual(ov_codes.CODES[c]['number'], '005-015-' + num)
            self.assertEqual(ov_codes.CODES[c]['class'], cls)
            self.assertTrue(ov_codes.describe(c).startswith(c + ' (005-015-' + num + '): '))
        self.assertIn('что GL включил сам, модуль выключает снова', ov_codes.CODES['VPN-OWN-152']['ru'])  # 152 no longer says «the module does not stop them»
        self.assertNotIn('does not stop them', ov_codes.CODES['VPN-OWN-152']['en'])

    def test_the_error_database_and_the_help_know_them(self):
        db = (ROOT.parent.parent / 'vendor' / 'errors' / 'errors.VPN.json').read_text(encoding='utf-8')
        for c in ('VPN-OWN-156', 'VPN-OWN-157', 'VPN-OWN-158'):
            self.assertIn('"%s"' % c, db)
        for lang in ('ru', 'en'):
            help_ = (ROOT.parent.parent / 'docs' / ('BUILTIN-HELP.%s.md' % lang)).read_text(encoding='utf-8')
            for c in ('VPN-OWN-156', 'VPN-OWN-157', 'VPN-OWN-158'):
                self.assertIn(c, help_, lang)


if __name__ == '__main__':
    unittest.main()
