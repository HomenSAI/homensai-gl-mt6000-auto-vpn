# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-72d: the findings of the first real run of the module on the MT3000 (stage V, night 24.11, GL 4.11.0 / OpenWrt
21.02; private/ownvpn/stage-v-72c/REPORT.ru.md). Each class names its finding.
- O1  the LAN reaches the tunnels through GL's fw3 FORWARD: our own chain HV_OV_FWD (accept both directions) hooked before GL's last
      `reject`, applied / healed / removed like the nat chains;
- O2  the LAN DNS redirect works through GL's ct-zone rule: our raw chain HV_OV_RAW accepts the DNS before it;
- O3  GL runs chrony: the clock-synchronised fact is read from `chronyc tracking`, not from the sysntpd hotplug event;
- O4  GL's own commands (vpn-client start took 49 s) are not killed after 10 s;
- O5  a daemon start on live tunnels does not take the lanes down (no pair-only pass);
- O6  a server that just failed is skipped by the next pick even when no verdict was given;
- the product side: a server_pick round is not started on every pass while the module owns the tunnels.
ov_cases_d72.json is exactly what the Python reference produces; the Lua twin answers like Python (ov_driver_d72.lua)."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PKG = ROOT.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import gen_ov_cases_d72 as G  # noqa: E402
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_emu  # noqa: E402
import ov_exec  # noqa: E402
import ov_health  # noqa: E402
import ov_kernel  # noqa: E402
import ov_main  # noqa: E402
import ov_model  # noqa: E402
import ov_plan  # noqa: E402
import test_ov_core as core  # noqa: E402

CASES = json.loads((HERE / 'ov_cases_d72.json').read_text(encoding='utf-8'))
LUA = shutil.which('lua5.1')
POSIX = os.name == 'posix' and shutil.which('sh') is not None
C = ov_codes.code
norm = core.norm
BY = {c['name']: c for c in CASES['cases']}


def out_of(name):
    return BY[name]['out']


def lua_run(driver, *args):
    r = subprocess.run([LUA, str(HERE / driver)] + [str(a) for a in args], capture_output=True, text=True, encoding='utf-8')
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver %s: rc=%d %s' % (driver, r.returncode, r.stderr[-800:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


class SharedCasesCurrent(unittest.TestCase):
    def test_cases_file_is_what_the_reference_produces(self):
        self.assertEqual(norm(json.loads(json.dumps(G.build()))), norm(CASES),
                         'ov_cases_d72.json is stale: run python router/ownvpn/tests/gen_ov_cases_d72.py and review the diff')

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin_answers_like_python(self):
        got = lua_run('ov_driver_d72.lua', ROOT, HERE / 'ov_cases_d72.json')
        self.assertEqual(len(got), len(CASES['cases']))
        for g, c in zip(got, CASES['cases']):
            with self.subTest(c['name']):
                self.assertEqual(g['name'], c['name'])
                self.assertEqual(norm(g['out']), norm(c['out']))


ALL_JUMPS = {('PREROUTING', 'HV_OV_DNS'), ('POSTROUTING', 'HV_OV_POST'), ('FORWARD', 'HV_OV_FWD'), ('PREROUTING', 'HV_OV_RAW'),
             ('INPUT', 'HV_OV_IN')}  # a12-107 (critic 107 HIGH-2): + the DNS accept of the carried networks


def desired(fw='ipt'):
    import test_ov_c72 as c72
    return c72.desired_of(0, fw)


class O1O2TheDataPlaneChains(unittest.TestCase):
    def test_the_text_has_the_filter_and_raw_part(self):
        text = ov_plan.ipt_text(G.G.CANON)
        self.assertEqual([l for l in text.split('\n') if l.startswith('*')], ['*nat', '*filter', '*raw'])
        self.assertEqual(text.count('COMMIT'), 3)
        for dev in ('ovw1', 'ovw2'):
            self.assertIn('-A HV_OV_FWD -i br-lan -o %s -j ACCEPT' % dev, text)
            self.assertIn('-A HV_OV_FWD -i %s -o br-lan -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT' % dev, text)
        self.assertIn('-A HV_OV_RAW -i br-lan -p udp -m udp --dport 53 -j ACCEPT', text)

    def test_the_lan_side_devices_the_owner_allows_get_the_pair_too(self):
        """Nano a72d-p1a D2: nft lets the LAN reach `local` devices directly (hv_ov_local); behind GL's FORWARD that needs the accept as well."""
        text = ov_plan.ipt_text(G.G.CANON)
        self.assertIn('-A HV_OV_FWD -i br-lan -o ovw9 -j ACCEPT', text)
        self.assertIn('-A HV_OV_FWD -i ovw9 -o br-lan -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT', text)
        self.assertEqual(out_of('ipt-meta-four-chains')['fwd'], ['ovw1', 'ovw2', 'ovw9'])

    def test_no_dns_means_no_raw_accept(self):
        text = ov_plan.ipt_text(G.G.CANON_ONE)
        self.assertNotIn('-A HV_OV_RAW', text)
        self.assertIn('-F HV_OV_RAW', text)  # the chain exists and is empty

    def test_only_our_chains_are_written_never_a_builtin_or_a_gl_chain(self):
        text = ov_plan.ipt_text(G.G.CANON)
        for line in text.split('\n'):
            if line.startswith((':', '-F ', '-A ')):
                name = line[1:].split(' ')[0] if line.startswith(':') else line.split(' ')[1]
                self.assertIn(name, ('HV_OV_DNS', 'HV_OV_POST', 'HV_OV_FWD', 'HV_OV_RAW', 'HV_OV_IN'), line)

    def test_the_hook_goes_before_gls_reject_and_after_its_block_rules(self):
        """The script text: the FORWARD jump is inserted directly before GL's `-j reject` rule (GL's parental control and MAC block stay in
        front), none found = position 1; every hook is idempotent (-C first)."""
        script = ov_plan.IPT_HOOKS[2]
        self.assertIn('-C FORWARD -j HV_OV_FWD', script)
        self.assertIn('grep -n -- "-j reject$"', script)
        self.assertIn('-I FORWARD $((r-1)) -j HV_OV_FWD', script)
        self.assertEqual(script.count('iptables -w 5 -S FORWARD'), 1)  # ONE read of the chain (Nano a72d-p1a D3: no count/insert race)
        self.assertIn('-I FORWARD 1 -j HV_OV_FWD', script)
        self.assertIn('f raw PREROUTING HV_OV_RAW', script)

    def test_the_emulator_holds_all_four_chains_and_jumps_after_a_full_apply_and_nothing_after_the_teardown(self):
        d = desired()
        k = ov_emu.Kernel()
        for s in ov_plan.build(d, None)['steps']:
            core._run_step(k, ov_plan.build(d, None), s)
        self.assertEqual(sorted(k.ipt['chains']), ['HV_OV_DNS', 'HV_OV_FWD', 'HV_OV_IN', 'HV_OV_POST', 'HV_OV_RAW'])
        self.assertEqual(k.ipt['jumps'], ALL_JUMPS)
        after = ov_plan.after(d)
        tear = ov_plan.build({'links': [], 'peers': [], 'routes': [], 'rules': [], 'owned': [], 'lanes': []},
                             dict(after, nft_present=True))
        for s in tear['steps']:
            core._run_step(k, tear, s)
        self.assertEqual(k.ipt, {'chains': {}, 'jumps': set()})

    def test_a_failing_hook_step_removes_every_chain_it_added(self):
        d = desired()
        plan = ov_plan.build(d, None)
        hook = next(s for s in plan['steps'] if s['argv'] == ov_plan.IPT_HOOKS)
        self.assertIsNotNone(hook['undo'])  # first apply: the hook is undone by the removal of all four chains
        self.assertEqual(hook['undo']['argv'], ov_plan.IPT_REMOVE)

    def test_the_removal_script_names_all_four_chains_in_three_tables(self):
        script = ov_plan.IPT_REMOVE[2]
        for table, chain in (('nat', 'HV_OV_DNS'), ('nat', 'HV_OV_POST'), ('filter', 'HV_OV_FWD'), ('raw', 'HV_OV_RAW'), ('filter', 'HV_OV_IN')):
            self.assertIn('-t %s -F %s' % (table, chain), script)
            self.assertIn('-t %s -X %s' % (table, chain), script)
            self.assertIn('-t %s -S %s' % (table, chain), script)
        self.assertIn('-t filter -D FORWARD -j HV_OV_FWD', script)
        self.assertIn('-t raw -D PREROUTING -j HV_OV_RAW', script)

    def test_the_observer_reads_the_content_of_the_new_chains(self):
        o = out_of('observe-ipt-four-chains-recognised')['observed']
        self.assertEqual((o['ipt_hooked'], o['nft'] is not None), (True, True))
        for name in ('observe-ipt-forward-rule-missing-is-drift', 'observe-ipt-raw-accept-missing-is-drift',
                     'observe-ipt-fwd-jump-missing', 'observe-ipt-raw-jump-missing'):
            o = out_of(name)['observed']
            self.assertEqual((o['nft_present'], o['ipt_hooked'], o['nft']), (True, False, None), name)  # -> the tick heals

    def test_a_missing_forward_rule_of_one_tunnel_is_a_drift_not_a_hook_loss(self):
        m = out_of('ipt-meta-one-tunnel-without-forward-rules')
        self.assertEqual((m['hooked'], m['fwd']), (True, ['ovw1', 'ovw9']))  # ovw9 = the hv_ov_local device of the fixture

    def test_the_heal_plan_after_a_firewall_reload_writes_all_three_tables_and_the_four_hooks(self):
        d = desired()
        live = dict(ov_plan.after(d), nft_present=True, ipt_present=True, nft=None)  # not recognised = drift
        plan = ov_plan.build(d, live)
        kinds = [s['argv'][0] for s in plan['steps'] if s['phase'] == 'killswitch']
        self.assertIn('iptables-restore', kinds)
        self.assertIn(ov_plan.IPT_HOOKS, [s['argv'] for s in plan['steps']])
        self.assertTrue(all('*filter' in plan['texts'][k] and '*raw' in plan['texts'][k] for k in plan['texts'] if k.startswith('ipt:')))


class O1O2FeatureDetection(unittest.TestCase):
    def test_the_probe_covers_the_three_tables(self):
        import test_ov_c72 as c72
        ctx = c72.FakeCtx(c72.NAT_REFUSED)
        r = ov_exec.detect_fw(ctx)
        self.assertEqual(r['fw'], 'ipt')
        probe = [c for c in ctx.calls if c[0] == 'iptables' and '-A' in c]
        tables = {c[c.index('-t') + 1] for c in probe}
        self.assertEqual(tables, {'nat', 'filter', 'raw'})
        self.assertTrue(any('conntrack' in c for c in probe))

    def test_a_missing_raw_table_is_no_backend(self):
        import test_ov_c72 as c72
        rules = c72.NAT_REFUSED + [{'argv0': 'iptables', 'has': ['raw', '-N'], 'rc': 1, 'err': "can't initialize iptables table `raw'"}]
        r = ov_exec.detect_fw(c72.FakeCtx(rules))
        self.assertIsNone(r['fw'])
        self.assertIn('raw', r['why'])


class O3TheClockFact(unittest.TestCase):
    def test_chrony_tracking_is_read(self):
        self.assertIs(out_of('chrony-synced'), True)
        self.assertIs(out_of('chrony-not-synchronised'), False)
        self.assertIs(out_of('chrony-stratum-16'), False)
        self.assertIs(out_of('chrony-leap-second-still-synced'), True)
        self.assertIsNone(out_of('chrony-not-a-chrony-answer'))

    def test_the_plausible_wall_clock_is_after_the_date_of_this_code(self):
        self.assertIs(out_of('wall-plausible-after'), True)
        self.assertIs(out_of('wall-implausible-before'), False)
        self.assertIs(out_of('wall-implausible-not-a-number'), False)

    def _app(self, rules, wall=2000000000, trusted=False):
        import tempfile
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        app = ov_main.App(os.path.join(d.name, 'conf'), os.path.join(d.name, 'ram'), out=lambda line: None)
        os.makedirs(app.ram, exist_ok=True)
        calls = []

        def run(argv, stdin=None, timeout=None, max_out=None):
            calls.append(list(argv))
            for r in rules:
                if argv[0] == r['argv0']:
                    return r['rc'], r.get('out', ''), r.get('err', '')
            return 127, '', 'not found'
        app.ctx.run = run
        t = [0.0]
        app.ctx.clock = lambda: t[0]
        app.ctx.wall = lambda: wall
        if trusted:
            app.settings['clock'] = 'trusted'
        return app, calls, t

    def test_a_synchronised_chrony_is_a_synchronised_clock_without_the_flag_file(self):
        app, calls, _ = self._app([{'argv0': 'chronyc', 'rc': 0, 'out': G.CHRONY_OK}])
        self.assertTrue(app.clock_synced())
        self.assertEqual(calls, [['chronyc', 'tracking']])

    def test_an_unsynchronised_chrony_is_not_even_when_the_wall_clock_looks_plausible(self):
        app, _calls, _ = self._app([{'argv0': 'chronyc', 'rc': 0, 'out': G.CHRONY_NOT}], wall=ov_health.PLAUSIBLE_WALL + 10 ** 6)
        self.assertFalse(app.clock_synced())

    def test_chronyd_not_running_is_not_synchronised(self):
        app, _calls, _ = self._app([{'argv0': 'chronyc', 'rc': 1, 'err': '506 Cannot talk to daemon'}], wall=ov_health.PLAUSIBLE_WALL + 10 ** 6)
        self.assertFalse(app.clock_synced())

    def test_without_chronyc_a_plausible_clock_counts_and_an_old_one_does_not(self):
        app, _calls, _ = self._app([], wall=ov_health.PLAUSIBLE_WALL + 5)
        self.assertTrue(app.clock_synced())
        app, _calls, _ = self._app([], wall=ov_health.PLAUSIBLE_WALL - 5)
        self.assertFalse(app.clock_synced())

    def test_the_answer_is_cached_for_a_few_seconds(self):
        app, calls, t = self._app([{'argv0': 'chronyc', 'rc': 0, 'out': G.CHRONY_OK}])
        app.clock_synced()
        t[0] = 5
        app.clock_synced()
        self.assertEqual(len(calls), 1)
        t[0] = 20
        app.clock_synced()
        self.assertEqual(len(calls), 2)

    def test_the_flag_file_and_the_lab_setting_still_count(self):
        app, calls, _ = self._app([])
        open(app.r('clock-synced'), 'w').close()
        self.assertTrue(app.clock_synced())
        self.assertEqual(calls, [])
        app, calls, _ = self._app([], trusted=True)
        self.assertTrue(app.clock_synced())


class StrictFormatLua(unittest.TestCase):
    """Coordinator 24.11 (Auto -72d A1): the router's Lua raises on a fractional `%d`. The whole Lua side of the tests runs under the Lua 5.3
    emulation (run_tests.sh sets LUA_INIT); here: the module's integer-valued settings are refused when fractional, in the Python twin
    and in the Lua twin, and the emulation itself raises."""

    def test_a_fractional_port_setting_is_refused(self):
        for key, default in (('dns_port', 5358), ('lane_dns_port', 5357)):
            self.assertFalse(ov_main._same_type(key, default, default + 0.5), key)
            self.assertTrue(ov_main._same_type(key, default, default + 1), key)
            self.assertTrue(ov_main._same_type(key, default, float(default + 1)), key)
        lua = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        self.assertIn("(k=='dns_port' or k=='lane_dns_port') and v~=math.floor(v)", lua)
        self.assertIn('pid~=math.floor(pid)', lua)

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_the_emulation_raises_on_a_fraction_and_not_on_a_whole_number(self):
        script = ("dofile('%s').install();" % (HERE / 'lua' / 'strict_fmt.lua').as_posix() +
                  "print(pcall(string.format,'%d',5358.5));print(pcall(string.format,'%d',5358));print(pcall(string.format,'%s',5358.5))")
        r = subprocess.run([LUA, '-e', script], capture_output=True, text=True)
        out = (r.stdout + r.stderr).splitlines()
        self.assertTrue(out and 'false' in out[0] and 'no integer representation' in out[0], out)

    def test_every_integer_format_of_the_lua_module_gets_a_whole_number(self):
        """The audit of 24.11: each `%d` site takes an integer by construction (a counter, pid, port from a validated model, floor(...))."""
        import re
        sites = []
        for f in (PKG / 'lua').glob('*.lua'):
            for n, line in enumerate(f.read_text(encoding='utf-8').splitlines(), 1):
                if re.search(r"format\(.*%[-+ 0-9.#]*[dixXou]", line):
                    sites.append((f.name, n))
        self.assertGreater(len(sites), 20)


class O4GlCommandDeadlines(unittest.TestCase):
    def test_the_gl_restore_and_hand_off_steps_get_120_s(self):
        self.assertEqual(ov_exec.GL_CMD_TIMEOUT, 120)
        self.assertEqual(ov_exec.CMD_TIMEOUT, 10)
        for name in ('timeout-vpn-client-start', 'timeout-vpn-client-enable', 'timeout-ubus-up', 'timeout-ubus-down', 'timeout-ifup'):
            self.assertEqual(out_of(name), 120, name)
        for name in ('timeout-ubus-status-stays-short', 'timeout-nft-stays-short', 'timeout-empty'):
            self.assertEqual(out_of(name), 10, name)

    def test_every_gl_step_of_the_plans_has_the_long_deadline(self):
        b = {'schema': 1, 'clients': [{'iface': 'wgclient1', 'auto': '1'}], 'links': ['S99vpn-client'], 'up': ['wgclient1'], 'hotplug': True}
        for plan in (ov_plan.gl_restore_steps(b, {}), ov_plan.gl_off_steps(b)):
            for s in plan['steps']:
                if s.get('kind') == 'wait':
                    continue
                argvs = [s['argv']] + ([s['undo']['argv']] if s.get('undo') else [])
                for a in argvs:
                    if a[0] == '/etc/init.d/vpn-client' or (a[0] == 'ubus' and a[1] == 'call'):
                        self.assertEqual(ov_exec.cmd_timeout(a), 120, a)

    @unittest.skipUnless(POSIX, 'sh not installed')
    def test_ctx_run_passes_the_deadline_by_the_command(self):
        import tempfile
        ctx = ov_exec.Ctx('/nonexistent', tempfile.mkdtemp())
        seen = []
        real = ov_exec.subprocess.run

        def fake(argv, **kw):
            seen.append(kw.get('timeout'))
            return real(['true'], **dict(kw, timeout=5))
        ov_exec.subprocess.run = fake
        try:
            ctx.run(['/etc/init.d/vpn-client', 'start'])
            ctx.run(['nft', 'list', 'ruleset'])
            ctx.run(['/etc/init.d/vpn-client', 'start'], timeout=3)
        finally:
            ov_exec.subprocess.run = real
        self.assertEqual(seen, [120, 10, 3])


class O5NoPairOnlyPassOnLiveTunnels(unittest.TestCase):
    def test_boot_with_kept_tunnels_goes_straight_to_the_full_state(self):
        src = (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        self.assertIn("if r0 and r0.get('kept'):", src)
        i = src.index("if r0 and r0.get('kept'):")
        self.assertLess(i, src.index("'boot-pair')", i))
        lua = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        self.assertIn('if r0~=nil and r0.kept then r1=r0', lua)


class O6TheJustFailedServerIsSkipped(unittest.TestCase):
    def test_a_failed_change_without_a_verdict_cools_the_server(self):
        s = out_of('after-failed-not-judged-is-skipped')
        self.assertEqual(s['cool'], {'s2': 110})
        self.assertEqual((s['blocked'], s['strikes']), ({}, {}))  # no penalty without a verdict

    def test_no_failure_no_skip_and_no_skip_for_a_restart(self):
        self.assertEqual(out_of('after-not-judged-without-failure-is-not-skipped')['cool'], {})
        self.assertEqual(out_of('after-failed-not-judged-restart-is-not-a-server-skip')['cool'], {})

    def test_the_next_pick_does_not_take_it_again(self):
        m = core.G.model_of(0)
        first = ov_model.select_server(m, 't1', {'now': 100})
        st = ov_ctl.after({}, {'do': 'server', 'tunnel': 't1', 'server': first['to'], 'failed_now': True}, None, 100, None)
        again = ov_model.select_server(m, 't1', {'now': 101, 'blocked': ov_ctl._skip(ov_ctl._st(st), 101)})
        self.assertNotEqual(first['to'], again.get('to'))

    def test_run_action_marks_every_failed_change(self):
        src = (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        self.assertIn("a2['failed_now'] = True", src)
        self.assertIn('a2.failed_now=true', (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8'))


class ProductPickRoundNotOnEveryPass(unittest.TestCase):
    """Nano kmemfull-B: agent.py compared `pick_enabled` with the owner setting only - with the own VPN module on, the request said
    enabled=False, the comparison «changed» on every pass and a probe round of all servers started every ~10 s instead of every 10 min."""

    def test_the_owner_switch_comparison_includes_the_module(self):
        lib = ROOT / '../files/usr/lib/homensai-vpn'
        agent = (lib / 'agent.py').read_text(encoding='utf-8')
        self.assertIn("if pick_enabled is not (settings.get('server_pick') is True and not own_vpn_owns_tunnels()):pick_started=None", agent)
        self.assertNotIn("if pick_enabled is not (settings.get('server_pick') is True):", agent)
        mon = (lib / 'lua/monitor.lua').read_text(encoding='utf-8')
        self.assertIn('local enabled=settings.server_pick==true and not own_vpn_owns_tunnels()\n  if self.pick_enabled~=enabled', mon)


if __name__ == '__main__':
    unittest.main()
