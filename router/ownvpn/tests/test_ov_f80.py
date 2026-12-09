# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-80: the return to GL, the healer and the watchdog (stand -79, 25.11).
- F80-1 (12:45, LAN dead 44 s at «Наш VPN» -> GL): our tunnels went as soon as netifd called a GL client up; the client that carries the LAN
  came 44 s later and GL's kill switch held the LAN shut. The return now waits (our tunnels and kill switch untouched) until GL's way for
  the LAN is built: the carrier's default route, its ip rule, the firewall with its device, its mark, GL's scripts quiet; bounded.
- F80-2 (15:16, VPN-OWN-139): the second hand-off runs GL's cleaner even without the marker and brings GL's autostart clients down; the healer
  removes a leftover GL client link only when it is a VPN device and answers 0 when netifd's down was enough; GL's client ip rules left in
  the kernel are an item of the healer.
- F80-3 (review of F79-3): a service started again and again with a daemon that never works cannot escape the watchdog; the installed
  copy of the init script follows the package.
Each group has a test that fails on 23fb9d1c by its behaviour (the rest pin the new parts and what must stay). The scripts are run for real with stub commands; the pure cases are in ov_cases_indep.json (both twins)."""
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
import ov_codes  # noqa: E402
import ov_exec  # noqa: E402
import ov_main  # noqa: E402
import ov_plan  # noqa: E402
import test_ov_codex as codex  # noqa: E402
import test_ov_core as core  # noqa: E402

C = ov_codes.code
norm = core.norm
LUA = shutil.which('lua5.1')
SH = shutil.which('sh') if os.name == 'posix' else None
NET = [{'.name': 'wgclient2', '.type': 'interface', 'proto': 'wgclient'}, {'.name': 'ovpnclient3', '.type': 'interface', 'proto': 'ovpnclient'}]
VIA = {'@rule[0]': 'wgclient2', '@rule[1]': 'ovpnclient3'}


def copy_of(up=('ovpnclient3',), lan=('wgclient2',)):
    """The copy of the stand: five clients reduced to the two with a rule; only OpenVPN was up when it was taken."""
    b = ov_plan.gl_backup(NET, ['S95vpn-client'], list(up), True, {'enabled': '1', 'booted': True}, sorted(VIA), dict(VIA), True)
    return dict(b, lan=list(lan))


def lua_app(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_f80.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'), timeout=60)
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-800:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


class Bin:
    """A directory of stub commands in front of PATH; every stub is a shell text."""

    def __init__(self, case):
        self.d = tempfile.mkdtemp()
        case.addCleanup(shutil.rmtree, self.d, True)
        os.makedirs(self.d + '/bin')
        self.log = self.d + '/log'

    def cmd(self, name, text):
        p = self.d + '/bin/' + name
        with open(p, 'w', newline='\n') as f:
            f.write('#!/bin/sh\n' + text)
        os.chmod(p, 0o755)

    def put(self, name, text):
        p = os.path.join(self.d, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w', newline='\n') as f:
            f.write(text)
        return p

    def read(self, name):
        p = os.path.join(self.d, name)
        if not os.path.exists(p):
            return None
        with open(p) as f:
            return f.read()

    def run(self, text, path=None, **env):
        return subprocess.run([SH, '-c', text], env=dict(os.environ, PATH=path or (self.d + '/bin:' + os.environ.get('PATH', '')), LOG=self.log,
                                                         D=self.d, **env), capture_output=True, text=True, timeout=100)


# ---- F80-1 -------------------------------------------------------------------------------------------------------------------------
ROUTE = 'default dev wgclient2 table 1002 proto static scope link\ndefault via 10.0.0.1 dev eth0 proto static src 10.0.0.2\n'
RULE = '0:\tfrom all lookup local\n6000:\tfrom all fwmark 0x2000/0xf000 lookup 1002\n6000:\tfrom all fwmark 0x8000/0xf000 lookup main\n'
NAT = '-P POSTROUTING ACCEPT\n-A POSTROUTING -o eth0 -m comment --comment "!fw3" -j zone_wan_postrouting\n'
NAT_WG = NAT + '-A POSTROUTING -o wgclient2 -m comment --comment "!fw3" -j zone_wgclient2_postrouting\n'
FILTER = '-A zone_wgclient2_dest_ACCEPT -o wgclient2 -m comment --comment "!fw3" -j ACCEPT\n'
NFT = 'cat "$D/fw4" 2>/dev/null || exit 1\n'  # no fw4 table (or nft failing) = rc 1
MANGLE = '-A TUNNEL5841_ROUTE_POLICY -m comment --comment "TUNNEL5841 rule for set mark" -m mark --mark 0x0/0xf000 -j MARK --set-xmark 0x2000/0xf000\n'


@unittest.skipUnless(SH, 'sh not installed')
class ThePathScript(unittest.TestCase):
    def setUp(self):
        self.b = Bin(self)
        # every state file may be replaced at a given (simulated) second by <file>.<second>
        self.b.cmd('ip', 'case "$*" in "-4 route show table all") cat "$D/route" 2>/dev/null;; "-4 rule show") cat "$D/rule" 2>/dev/null;; esac\n')
        # natrc: the exit code of the nat listing (4 = the xtables lock timed out)
        self.b.cmd('iptables', 'echo "$*" >>"$LOG"\ncase "$*" in *"-t nat -S POSTROUTING") rc=$(cat "$D/natrc" 2>/dev/null); '
                   '[ "${rc:-0}" = 0 ] || exit $rc; cat "$D/nat" 2>/dev/null || exit 1;; '
                   '*"-t nat -S HV_OV_POST") exit 0;; *"-t mangle -S") cat "$D/mangle" 2>/dev/null;; *"-w 5 -S") cat "$D/filter" 2>/dev/null;; '
                   '*" -C "*) exit 1;; esac\nexit 0\n')
        self.b.cmd('nft', NFT)
        self.b.cmd('ps', 'cat "$D/ps" 2>/dev/null; exit 0\n')
        self.b.cmd('sleep', 't=$(cut -d. -f1 "$D/uptime"); t=$((t+1)); echo "$t.00 1.00" >"$D/uptime"; '
                   'for f in route rule nat natrc filter mangle ps fw4; do [ ! -e "$D/$f.$t" ] || cp "$D/$f.$t" "$D/$f"; done\n')
        self.b.put('uptime', '0.00 1.00\n')
        for n, x in (('route', ROUTE), ('rule', RULE), ('nat', NAT_WG), ('filter', FILTER), ('mangle', MANGLE)):
            self.b.put(n, x)

    path = None  # None = the stubs in front of the PATH of the host; only() = no command of the host but the plain tools

    def only(self, *tools):
        """The firewall tools of this router: the stubs named here, nothing of the test host (it may have its own iptables / nft)."""
        for t in ('iptables', 'nft'):
            if t not in tools and os.path.exists(self.b.d + '/bin/' + t):
                os.remove(self.b.d + '/bin/' + t)
        plain = self.b.d + '/plain'
        os.makedirs(plain, exist_ok=True)
        for t in ('cat', 'cp', 'cut', 'grep', 'head', 'sed'):
            if not os.path.exists(plain + '/' + t):
                os.symlink(shutil.which(t), plain + '/' + t)
        self.path = self.b.d + '/bin:' + plain
        self.b.put('uptime', '0.00 1.00\n')

    def text(self, observed, twin):
        pf = self.b.d + '/gl-path'
        if twin == 'py':
            return ov_plan.gl_path_step(copy_of(), observed, pf)['argv'][2]
        cases = self.b.put('cases.json', json.dumps({'fns': [{'fn': 'plan.gl_path_step', 'args': [copy_of(), observed, pf]}]}))
        r = subprocess.run([LUA, str(HERE / 'ov_driver_indep.lua'), str(ROOT), cases], capture_output=True, text=True, encoding='utf-8',
                           timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        return json.loads(r.stdout)[0]['out']['argv'][2]

    def go(self, observed=None, twin='py'):
        text = self.text(observed, twin).replace('/proc/uptime', self.b.d + '/uptime').replace('/tmp/run/rtp2.lock', self.b.d + '/rtp2.lock')
        r = self.b.run(text, self.path)
        self.assertEqual(r.returncode, 0, r.stderr)
        return ov_plan.gl_path_read(self.b.read('gl-path'))

    def test_a_built_path_is_ready_at_once(self):
        a = self.go()
        self.assertTrue(a['ready'])
        self.assertLessEqual(a['seconds'], 3)

    def test_the_stand_the_lan_carrier_comes_44_s_later(self):
        # the toggle of 25.11 12:45: ovpnclient3 up at once, wgclient2 (the LAN) 44 s later
        self.b.put('route', '')
        self.b.put('route.44', ROUTE)
        a = self.go()
        self.assertTrue(a['ready'])
        self.assertTrue(44 <= a['seconds'] <= 47, a)

    def test_every_missing_part_holds_the_return(self):
        for name, part in (('rule', 'rule'), ('nat', 'nat'), ('filter', 'forward'), ('mangle', 'mark')):
            old = self.b.read(name)
            self.b.put('uptime', '0.00 1.00\n')
            self.b.put(name, NAT if name == 'nat' else '')
            a = self.go()
            self.assertEqual((a['ready'], a['miss'], a['late']), (False, 'wgclient2:' + part, []), name)
            self.b.put(name, old)

    def test_gl_reloading_its_firewall_is_not_ready(self):
        self.b.put('ps', ' 123 root 1916 S    fw3 -q reload\n')
        self.b.put('ps.30', ' 124 root 1916 S    {rtp2.sh} /bin/sh /usr/bin/rtp2.sh interface_status_change wgclient2 up\n')
        self.b.put('ps.35', ' 125 root 1916 S    sh -c u() { cut -d. -f1 /proc/uptime; }; [f]w3 [r]tp2[.]sh i\n')  # our own line is no sign
        a = self.go()
        self.assertTrue(a['ready'] and 35 <= a['seconds'] <= 39, a)

    def test_rtp2_lock_is_not_ready(self):
        self.b.put('rtp2.lock', '1\n')
        a = self.go()
        self.assertEqual((a['ready'], a['miss']), (False, 'rtp2'))

    def test_a_dead_carrier_is_bounded_and_named(self):
        self.b.put('route', '')
        a = self.go()
        self.assertEqual((a['ready'], a['late'], a['miss']), (False, ['wgclient2'], 'wgclient2:table'))
        self.assertTrue(ov_plan.GL_PATH_WAIT <= a['seconds'] <= ov_plan.GL_PATH_WAIT + 2, a)

    def test_fw4_and_an_unknown_firewall(self):
        self.only()  # neither iptables nor nft: an unknown firewall is not judged
        self.assertTrue(self.go()['ready'])
        self.b.cmd('nft', NFT)
        self.only('nft')
        self.b.put('fw4', 'table inet fw4 {\n}\n')
        self.assertEqual(self.go()['miss'], 'wgclient2:nat')
        self.b.put('fw4', 'table inet fw4 {\n oifname "wgclient2" masquerade\n}\n')
        self.b.put('uptime', '0.00 1.00\n')
        self.assertTrue(self.go()['ready'])

    # a12-80 review (external): a firewall command that FAILS was read as «nothing missing» - three such looks gave ready=1 with no proof
    # of NAT / forward / mark. A tool that is there and fails is the miss fwfail; only a router with neither tool is not judged.
    # Every case runs the text of both twins.
    def twins(self):
        return ('py',) + (('lua',) if LUA else ())

    def test_a_failing_iptables_is_no_proof_fw3_with_and_without_nft(self):
        for tools in (('iptables', 'nft'), ('iptables',)):
            for twin in self.twins():
                self.only(*tools)
                self.b.put('natrc', '4\n')  # the xtables lock timed out; nft (when there) has no fw4 table
                a = self.go(twin=twin)
                self.assertEqual((a['ready'], a['miss'], a['late']), (False, 'wgclient2:fwfail', []), (tools, twin))
                self.assertTrue(ov_plan.GL_PATH_WAIT <= a['seconds'] <= ov_plan.GL_PATH_WAIT + 2, a)

    def test_a_lock_that_goes_away_makes_the_path_ready_only_then(self):
        for twin in self.twins():
            self.only('iptables')
            self.b.put('natrc', '4\n')
            self.b.put('natrc.6', '0\n')
            a = self.go(twin=twin)
            self.assertTrue(a['ready'] and 8 <= a['seconds'] <= 10, (twin, a))
            os.remove(self.b.d + '/natrc.6')

    def test_a_failing_nft_is_no_proof_fw4(self):
        for twin in self.twins():
            self.only('nft')  # fw4 without iptables: nft list fails, the table answers at 6 s
            self.b.put('fw4.6', 'table inet fw4 {\n oifname "wgclient2" masquerade\n}\n')
            if os.path.exists(self.b.d + '/fw4'):
                os.remove(self.b.d + '/fw4')
            a = self.go(twin=twin)
            self.assertTrue(a['ready'] and 8 <= a['seconds'] <= 10, (twin, a))
            os.remove(self.b.d + '/fw4.6')
            os.remove(self.b.d + '/fw4')
            self.b.put('uptime', '0.00 1.00\n')
            a = self.go(twin=twin)
            self.assertEqual((a['ready'], a['miss']), (False, 'wgclient2:fwfail'), twin)

    def test_iptables_without_fw3_zones_and_the_fw4_answer(self):
        self.b.put('nat', '-P POSTROUTING ACCEPT\n')
        for twin in self.twins():
            self.only('iptables')  # iptables answers, fw3 has no zones (not loaded), no nft: GL's NAT is not there
            self.b.put('natrc', '0\n')
            self.assertEqual(self.go(twin=twin)['miss'], 'wgclient2:nat', twin)
            # fw4 with iptables-nft (no fw3 zones) or a broken iptables-legacy: nft decides
            self.b.cmd('nft', NFT)
            self.b.put('fw4', 'table inet fw4 {\n oifname "wgclient2" masquerade\n}\n')
            for rc in ('0', '1'):
                self.only('iptables', 'nft')
                self.b.put('natrc', rc + '\n')
                self.assertTrue(self.go(twin=twin)['ready'], (twin, rc))
            os.remove(self.b.d + '/fw4')

    def test_our_own_jumps_come_back_while_waiting_and_nothing_else_is_changed(self):
        self.go({'ipt_present': True})
        log = self.b.read('log').splitlines()
        changes = [x for x in log if ' -I ' in x or ' -A ' in x or ' -D ' in x or ' -F ' in x or ' -X ' in x]
        self.assertTrue(changes)
        self.assertTrue(all('HV_OV_' in x and ' -I ' in x for x in changes), changes)  # only our jumps, never a removal: the kill switch stands
        os.remove(self.b.log)
        self.b.put('uptime', '0.00 1.00\n')
        self.go({})
        self.assertFalse([x for x in self.b.read('log').splitlines() if ' -I ' in x])


class ThePlan(unittest.TestCase):
    PF = '/var/run/homensai-ov/gl-path'
    OBS = {'links': [{'dev': 'ovw1', 'identity': 'i1', 'address': [], 'mtu': 1420}], 'nft': None, 'nft_present': True, 'peers': [], 'routes': [],
           'rules': [], 'blackholes': []}

    def steps(self, **kw):
        return ov_plan.gl_restore_steps(copy_of(), self.OBS, path_file=self.PF, **kw)['steps']

    def test_the_path_is_proven_before_gls_hotplug_and_before_anything_of_ours_goes(self):
        s = self.steps()
        at = [i for i, x in enumerate(s) if self.PF in ' '.join(x.get('argv') or [])]
        self.assertEqual(len(at), 1)
        wait = next(i for i, x in enumerate(s) if x.get('wait') == 'gl-route')
        self.assertEqual(at[0], wait + 1)
        self.assertIn(ov_plan.GL_NEUTRAL, s[wait + 2]['argv'][2])
        ours = [i for i, x in enumerate(s) if (x.get('argv') or [])[:3] in (['nft', 'delete', 'table'], ['ip', 'link', 'del'])]
        self.assertTrue(len(ours) == 2 and min(ours) > at[0], ours)
        self.assertEqual(s[at[0]]['phase'], 'gl-restore')  # a failure there rolls back to our VPN (nothing of ours is touched yet)
        self.assertIn('wgclient2', s[at[0]]['argv'][2])
        self.assertNotIn('ovpnclient3', s[at[0]]['argv'][2])  # a lane never holds the return

    def test_the_step_gets_the_deadline_of_gl_commands_and_fits_into_it(self):
        st = ov_plan.gl_path_step(copy_of(), None, self.PF)
        self.assertEqual(ov_exec.cmd_timeout(st['argv']), ov_exec.GL_CMD_TIMEOUT)
        self.assertLess(ov_plan.GL_PATH_WAIT + 30, ov_exec.GL_CMD_TIMEOUT)
        self.assertNotIn("'", st['argv'][2])

    def test_an_interrupted_return_does_not_wait(self):
        self.assertFalse([x for x in self.steps(interrupted=True) if self.PF in ' '.join(x.get('argv') or [])])

    def test_a_copy_of_an_older_build_uses_the_clients_of_its_rules(self):
        b = copy_of()
        del b['lan']
        self.assertEqual(ov_plan.gl_carriers(b), ['ovpnclient3', 'wgclient2'])


class MakeBeforeBreak(unittest.TestCase):
    """The whole App.restore with a simulated GL: netifd says ovpnclient3 (the client the copy had up) is up after 3 s, the client that
    carries the LAN has its way out after 44 s. Nothing of ours may go before (23fb9d1c: our kill switch and link went at 3 s)."""

    def restore(self, built):
        t = [0.0]
        gone, said = [], []
        with tempfile.TemporaryDirectory() as d:
            for name, data in (('gl-backup.json', copy_of()), ('mode.json', {'mode': 'on'})):
                with open(os.path.join(d, name), 'w') as f:
                    json.dump(data, f)
            app = ov_main.App(d, d, out=said.append)
            app.root = d
            app.kernel = lambda model: {'observed': ThePlan.OBS}
            app.ovpn_down = lambda force=False: None
            app.dns_stop = lambda: None
            app.ctx.clock = lambda: t[0]

            def sleep(s):
                t[0] += s

            def run(argv, *a, **k):
                text = ' '.join(argv)
                if argv[0] == 'ubus' and argv[-1] == 'status':
                    return 0, json.dumps({'up': 'ovpnclient3' in text and t[0] >= 3}), ''
                if 'gl-path' in text:  # the step waits for the carrier, at most 80 s (ThePathScript runs the real text)
                    s = min(max(built - t[0], 0), 80)
                    t[0] += s
                    ok = t[0] >= built
                    with open(os.path.join(d, 'gl-path'), 'w') as f:
                        f.write('ready=%d seconds=%d late=%s miss=\n' % (ok, s, '' if ok else 'wgclient2'))
                if argv[:2] == ['nft', 'delete'] or (argv[:3] == ['ip', 'link', 'del'] and 'ovw1' in argv):
                    gone.append(t[0])
                return 0, '', ''
            app.ctx.sleep, app.ctx.run = sleep, run
            code = app.restore('owner')
            self.assertEqual(app.mode(), 'off')
        return code, gone, said

    def test_the_lan_stays_on_our_tunnels_until_gls_way_is_built(self):
        code, gone, said = self.restore(44)
        self.assertEqual(code, C('OWN-RESTORED'))
        self.assertTrue(gone)
        self.assertGreaterEqual(min(gone), 44)
        self.assertTrue([x for x in said if x.startswith('VPN-OWN-058') and 'lan_path=ready' in x], said)

    def test_a_dead_carrier_never_blocks_the_return(self):
        code, gone, said = self.restore(10 ** 6)
        self.assertEqual(code, C('OWN-RESTORED'))
        self.assertLess(min(gone), 90)
        self.assertTrue([x for x in said if x.startswith('VPN-OWN-162') and 'late=wgclient2' in x], said)


class TheAnswer(unittest.TestCase):
    CASES = (('ready=1 seconds=46 late= miss=', 'clients', [['lan_path', 'ready'], ['lan_path_s', 46]], 0),
             ('ready=0 seconds=80 late=wgclient2 miss=wgclient2:table', 'clients',
              [['lan_path', 'late'], ['lan_path_s', 80], ['lan_path_miss', 'wgclient2:table']], 1),
             ('ready=0 seconds=80 late=wgclient2 miss=wgclient2:table', 'partial',
              [['lan_path', 'late'], ['lan_path_s', 80], ['lan_path_miss', 'wgclient2:table']], 0),
             ('rubbish', 'clients', [['lan_path', 'unknown']], 0), (None, 'clients', [['lan_path', 'unknown']], 0))

    def one(self, text, proof, how):
        with tempfile.TemporaryDirectory() as d:
            pf = os.path.join(d, 'gl-path')
            if text is not None:
                with open(pf, 'w') as f:
                    f.write(text + '\n')
            plan = {'steps': [{'kind': 'wait'}, {'argv': ['sh', '-c', 'x >"%s"' % pf]}]}
            if how == 'lua':
                r = lua_app({'op': 'path', 'conf': d, 'ram': d, 'plan': plan, 'pf': pf, 'res': {'gl_route': proof}})
                return r['fields'], r['said']
            lines = []
            app = ov_main.App(d, d, out=lines.append)
            return app._gl_path(plan, pf, {'gl_route': proof}, 'owner'), lines

    def test_both_twins(self):
        for how in ('py',) + (('lua',) if LUA else ()):
            for text, proof, fields, said in self.CASES:
                got, lines = self.one(text, proof, how)
                self.assertEqual((norm(got), len(lines)), (norm(fields), said), (how, text, proof))
                if said:
                    self.assertTrue(lines[0].startswith('VPN-OWN-162'), lines)
                    self.assertIn('late=wgclient2', lines[0])


class TheCopyKnowsTheLan(unittest.TestCase):
    RP = ("route_policy.global=policy\nroute_policy.global.enabled='1'\n"
          "route_policy.@rule[0]=rule\nroute_policy.@rule[0].enabled='1'\nroute_policy.@rule[0].via='wgclient2'\n"
          "route_policy.@rule[1]=rule\nroute_policy.@rule[1].enabled='1'\nroute_policy.@rule[1].via='ovpnclient3'\n"
          "route_policy.@rule[1].to_type='ipset'\nroute_policy.@rule[1].to='dst_net8065'\n")

    def test_both_twins(self):
        net = ''.join("network.%s=interface\nnetwork.%s.proto='%s'\n" % (n['.name'], n['.name'], n['proto']) for n in NET)
        with tempfile.TemporaryDirectory() as d:
            app = ov_main.App(d, d, out=lambda line: None)
            app.root = d

            def run(args, *a, **k):
                if args[:3] == ['uci', '-q', 'show']:
                    return 0, self.RP if args[3] == 'route_policy' else net, ''
                if args[:3] == ['uci', '-q', 'get']:
                    return 0, '1\n', ''
                return 0, '{"up": false}', ''
            app.ctx.run = run
            py = app.gl_backup()
            self.assertEqual(py['lan'], ['wgclient2'])
            if LUA:
                got = lua_app({'op': 'backup', 'conf': d, 'ram': d, 'root': d, 'rp': self.RP, 'network': net})
                self.assertEqual(norm(got['backup']), norm(py))


# ---- F80-2 -------------------------------------------------------------------------------------------------------------------------
@unittest.skipUnless(SH, 'sh not installed')
class HealTheLeftoverClient(unittest.TestCase):
    def setUp(self):
        self.b = Bin(self)
        self.b.cmd('ubus', 'echo "ubus $*" >>"$LOG"\n[ ! -e "$D/netifd" ] || rm -rf "$D/net/wgclient2"\nexit 0\n')
        self.b.cmd('ip', 'echo "ip $*" >>"$LOG"\nrm -rf "$D/net/$4"\n')

    def heal(self, up=('wgclient2',)):
        argv, _ = ov_plan.gl_heal_cmd('clients', copy_of(), {'up': list(up)})
        return self.b.run(argv[2].replace('/sys/class/net', self.b.d + '/net')).returncode

    def test_netifds_down_that_was_enough_is_a_success(self):
        # F79-4 answered 1 here (the last command was `[ -e link ]`): VPN-OWN-157 ok=false and no back-off at a healed client
        self.b.put('net/wgclient2/uevent', 'DEVTYPE=wireguard\n')
        self.b.put('netifd', '')
        self.assertEqual(self.heal(), 0)
        self.assertNotIn('link del', self.b.read('log'))

    def test_a_link_that_outlived_netifd_goes(self):
        for name, sub, text in (('wgclient2', 'uevent', 'DEVTYPE=wireguard\n'), ('ovpnclient3', 'tun_flags', '0x1001\n'),
                                ('wgclient2', 'uevent', 'DEVTYPE=amneziawg\n')):
            self.b.put('net/%s/uevent' % name, '')
            self.b.put('net/%s/%s' % (name, sub), text)
            self.assertEqual(self.heal([name]), 0)
            self.assertIn('ip link del dev ' + name, self.b.read('log'))

    def test_never_a_device_that_is_no_vpn_client(self):
        self.b.put('net/wgclient2/uevent', 'DEVTYPE=bridge\nINTERFACE=wgclient2\n')
        self.assertEqual(self.heal(), 1)
        self.assertNotIn('link del', self.b.read('log'))
        self.assertTrue(os.path.exists(self.b.d + '/net/wgclient2'))

    def test_never_ours(self):
        for dev in ('ovw1', 'ovo1', 'ovw1;reboot', 'br-lan', 'wgclient', 'xwgclient2', 'wgclient2x'):
            self.assertEqual(ov_plan.gl_heal_cmd('clients', copy_of(), {'up': [dev]}), (['sh', '-c', 'true'], None), dev)


@unittest.skipUnless(SH, 'sh not installed')
class HealTheLeftoverRules(unittest.TestCase):
    RULES = ('0:\tfrom all lookup local\n5290:\tfrom all iif br-lan lookup 5201\n6000:\tfrom all fwmark 0xc000/0xf000 lookup 1013\n'
             '6000:\tfrom all fwmark 0x2000/0xf000 lookup 1002\n32766:\tfrom all lookup main\n')

    def setUp(self):
        self.b = Bin(self)
        self.b.put('rules', self.RULES)
        self.b.cmd('ip', 'if [ "$3" = show ]; then cat "$D/rules"; exit 0; fi\necho "ip $*" >>"$LOG"\n'
                   'grep -q "fwmark $7 lookup $9" "$D/rules" || exit 2\ngrep -v "fwmark $7 lookup $9" "$D/rules" >"$D/r2"; mv "$D/r2" "$D/rules"\n')
        self.b.cmd('uci', 'echo "uci $*" >>"$LOG"\n[ "$2" != show ] || cat "$D/uci" 2>/dev/null\nexit 0\n')
        self.b.cmd('ubus', 'echo "ubus $*" >>"$LOG"\n')
        self.b.put('uci', '')
        self.b.cmd('rtp2.sh', 'echo "rtp2 $*" >>"$LOG"; [ -e "$D/booted" ] && echo marker >>"$LOG"; exit ${RTP_RC:-0}\n')

    def heal(self, **env):
        argv, _ = ov_plan.gl_heal_cmd('iprules', copy_of(), {'iprules': ['0x2000 1002', '0xc000 1013']})
        text = argv[2].replace(ov_plan.GL_RTP, self.b.d + '/bin/rtp2.sh').replace(ov_plan.GL_BOOTED, self.b.d + '/booted')
        return self.b.run(text.replace('/tmp/run', self.b.d + '/run'), **env).returncode

    def test_the_rules_go_and_only_they(self):
        self.assertEqual(self.heal(), 0)
        self.assertEqual(self.b.read('rules'), '0:\tfrom all lookup local\n5290:\tfrom all iif br-lan lookup 5201\n32766:\tfrom all lookup main\n')
        self.assertNotIn('rtp2', self.b.read('log'))  # uci has no such rule any more: GL's cleaner is not needed

    def test_gls_own_cleaner_first_while_uci_still_has_the_rule(self):
        self.b.put('uci', "network.rt_wgclient2=rule\nnetwork.rt_wgclient2.lookup='1002'\n")
        self.assertEqual(self.heal(), 0)
        log = self.b.read('log').splitlines()
        self.assertLess(log.index('rtp2 not_reload_network'), log.index('ubus call network reload'))
        self.assertIn('marker', log)  # rtp2.sh does nothing without it
        self.assertFalse(os.path.exists(self.b.d + '/booted'))

    def test_a_failing_cleaner_is_said_and_the_rules_go_anyway(self):
        self.b.put('uci', "network.rt_wgclient2.lookup='1002'\n")
        self.assertEqual(self.heal(RTP_RC='3'), 1)
        self.assertNotIn('1002', self.b.read('rules'))

    def test_facts_drift_and_heal_of_both_twins(self):
        net = ''.join("network.%s=interface\nnetwork.%s.proto='%s'\nnetwork.%s.auto='0'\nnetwork.%s.ip4table='%s'\n" % (
            n['.name'], n['.name'], n['proto'], n['.name'], n['.name'], t) for n, t in zip(NET, ('1002', '1013')))
        with tempfile.TemporaryDirectory() as d:
            for x in ('c', 'r', 'root/etc/rc.d'):
                os.makedirs(os.path.join(d, x))
            conf, ram, root = (os.path.join(d, x) for x in ('c', 'r', 'root'))
            for name, data in (('gl-backup.json', copy_of()), ('mode.json', {'mode': 'on'})):
                with open(os.path.join(conf, name), 'w') as f:
                    json.dump(data, f)
            lines, cmds = [], []
            app = ov_main.App(conf, ram, out=lines.append)
            app.root = root
            app.ctx.clock = lambda: 0

            def run(args, *a, **k):
                if args[:3] == ['uci', '-q', 'show']:
                    return 0, net if args[3] == 'network' else '', ''
                if args[:3] == ['uci', '-q', 'get']:
                    return 0, '0\n', ''
                if args == ['ip', '-4', 'rule', 'show']:
                    return 0, self.RULES, ''
                if args[0] == 'ubus':
                    return 0, '{"up": false}', ''
                cmds.append(list(args))
                return 0, '', ''
            app.ctx.run = run
            self.assertEqual(app.gl_heal(), ['iprules'])
            self.assertEqual(len(cmds), 1)
            self.assertEqual(cmds[0], ov_plan.gl_heal_cmd('iprules', copy_of(), {'iprules': ['0x2000 1002', '0xc000 1013']})[0])
            self.assertTrue(lines[0].startswith('VPN-OWN-157 item=iprules ok=true'), lines)
            if LUA:
                os.remove(os.path.join(ram, 'gl-takeover.json'))
                got = lua_app({'op': 'heal', 'conf': conf, 'ram': ram, 'root': root, 'network': net, 'rules': self.RULES})
                self.assertEqual((got['drift'], got['cmds'], got['said']), (['iprules'], cmds, lines))


class TheSecondHandOff(unittest.TestCase):
    """VPN-OWN-139: a rolled-back return is followed by a hand-off that really takes everything GL had built."""

    def check(self, cmds):
        text = [' '.join(c) for c in cmds]
        self.assertIn('sh -c ' + ov_plan.RTP_OFF_AGAIN, text)
        self.assertIn('ubus call network.interface.wgclient2 down', text)  # GL's autostart client the copy did not have up
        self.assertIn('ubus call network.interface.ovpnclient3 down', text)

    def test_python(self):
        seen = []
        with tempfile.TemporaryDirectory() as d:
            app = ov_main.App(d, d, out=lambda line: None)
            app.ctx.run = lambda argv, *a, **k: (seen.append(list(argv)) or (0, '', ''))
            plan = ov_plan.gl_restore_steps(copy_of(), {}, False, d + '/gl-path')
            w = next(s['n'] for s in plan['steps'] if s.get('wait') == 'gl-route')
            self.assertEqual(app._restore_failed(copy_of(), plan, {'failed': w, 'code': 'VPN-OWN-038'}, 'owner', 'on'), C('OWN-RESTORE-ROLLED-BACK'))
            # a failure of the path step itself is still «our objects untouched»
            self.assertEqual(app._restore_failed(copy_of(), plan, {'failed': w + 1, 'code': 'VPN-OWN-038'}, 'owner', 'on'), C('OWN-RESTORE-ROLLED-BACK'))
        self.check(seen)

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        with tempfile.TemporaryDirectory() as d:
            got = lua_app({'op': 'failed', 'conf': d, 'ram': d, 'backup': copy_of(), 'pf': d + '/gl-path'})
            self.assertEqual(got['codes'], [C('OWN-RESTORE-ROLLED-BACK')] * 2)
            self.check(got['cmds'])

    def test_the_first_hand_off_is_unchanged(self):
        text = [' '.join(s['argv']) for s in ov_plan.gl_off_steps(copy_of())['steps']]
        self.assertIn('sh -c ' + ov_plan.RTP_OFF, text)
        self.assertNotIn('ubus call network.interface.wgclient2 down', text)

    @unittest.skipUnless(SH, 'sh not installed')
    def test_the_cleaner_runs_without_the_marker(self):
        b = Bin(self)
        b.cmd('uci', 'echo "uci $*" >>"$LOG"\n')
        b.cmd('rtp2.sh', '[ -e "$D/booted" ] || exit 0\necho "rtp2 $*" >>"$LOG"\nexit ${RTP_RC:-0}\n')
        text = ov_plan.RTP_OFF_AGAIN.replace(ov_plan.GL_RTP, b.d + '/bin/rtp2.sh').replace(ov_plan.GL_BOOTED, b.d + '/booted').replace('/tmp/run', b.d)
        self.assertEqual(b.run(text).returncode, 0)
        self.assertIn('rtp2 not_reload_network', b.read('log'))
        self.assertFalse(os.path.exists(b.d + '/booted'))
        self.assertEqual(b.run(text, RTP_RC='4').returncode, 1)  # said and retried: the marker stays (the healer's item)
        self.assertTrue(os.path.exists(b.d + '/booted'))


# ---- F80-3 -------------------------------------------------------------------------------------------------------------------------
@unittest.skipUnless(SH, 'sh not installed')
class TheServiceCannotEscapeTheWatchdog(codex.InitScript):
    """Runs the installed init and watchdog; the base class's own tests run again on the new init."""

    def setUp(self):
        super().setUp()
        self.procd = os.path.join(self.lab.root, 'proc')
        os.makedirs(self.procd, exist_ok=True)

    def boot(self, t, mode='on'):
        with open(os.path.join(self.procd, 'uptime'), 'w') as f:
            f.write('%d.50 1.00\n' % t)
        os.environ['OV_PROC'] = self.procd
        try:
            return self.start(mode)
        finally:
            del os.environ['OV_PROC']

    def ram(self, name):
        p = os.path.join(self.lab.ram, name)
        if not os.path.exists(p):
            return None
        with open(p) as f:
            return f.read().strip()

    def strike(self):
        with open(os.path.join(self.lab.ram, 'watchdog.strikes'), 'w') as f:
            f.write('1\n')

    def loop(self, log):
        return next(x for x in log if x.startswith('param command') and 'watchdog' in x).split(' loop')[1].strip()

    def beat(self, up, ready=True):
        self.lab.put('heartbeat.json', {'t': up, 'up': up + 0.25, 'pid': 1, 'ready': ready}, ram=True)

    def test_the_stand_two_restarts_40_s_apart_are_no_evidence(self):  # F79-3 stays
        for t in (100, 140, 180):
            self.strike()
            self.assertEqual(self.loop(self.boot(t)), '')
            self.assertIsNone(self.ram('watchdog.strikes'))

    def test_a_service_restarted_again_and_again_with_a_dead_daemon_is_seen(self):
        # every 70 s: F79-3 cleared the strikes at each start, two passes (120 s) never came
        first = []
        for i in range(8):
            first.append(self.loop(self.boot(1000 + 70 * i)))
        self.assertEqual(first, ['', '', '', '', '', '5', '5', '5'])  # 5 starts in a row without a working daemon over 300 s
        self.assertEqual(self.ram('watchdog.strikes'), '1')
        out = codex.Watchdog.wd(self)  # the first pass, 5 s after the start
        self.assertIn('watchdog=restore why=no-heartbeat', out)
        self.assertIn('CMD restore watchdog', out)

    def test_a_stale_ready_heartbeat_of_an_old_daemon_is_no_health(self):
        self.beat(900)
        first = [self.loop(self.boot(1000 + 70 * i)) for i in range(7)]
        self.assertEqual(first[-1], '5')
        self.beat(1430, ready=False)  # it started, but never finished a controller pass
        self.assertEqual(self.loop(self.boot(1500)), '5')

    def test_an_operator_who_restarts_a_healthy_service_is_never_punished(self):
        for i in range(12):
            t = 1000 + 70 * i
            self.assertEqual(self.loop(self.boot(t)), '', i)
            self.beat(t + 30)

    def test_fast_restarts_below_300_s_are_no_evidence(self):
        self.assertEqual({self.loop(self.boot(1000 + 20 * i)) for i in range(15)}, {''})

    def test_a_living_daemon_at_the_early_look_is_ok(self):
        for i in range(8):
            self.boot(1000 + 70 * i)
        self.lab.proc(codex.DPID, b'/usr/bin/lua\0/usr/lib/homensai-ov/lua/ov_main.lua\0daemon\0')
        self.lab.put('heartbeat.json', {'t': 1, 'up': 1490, 'pid': codex.DPID, 'ready': False}, ram=True)
        self.assertIn('watchdog=ok', codex.Watchdog.wd(self))
        self.assertIsNone(self.ram('watchdog.strikes'))

    def test_off_forgets_the_chain(self):
        for i in range(8):
            self.boot(1000 + 70 * i)
        self.boot(1600, 'off')
        self.assertIsNone(self.ram('watchdog.starts'))
        self.assertEqual(self.loop(self.boot(1700)), '')
        self.lab.put('mode.json', {'mode': 'off'})
        self.assertIn('watchdog=idle', codex.Watchdog.wd(self))
        self.assertIsNone(self.ram('watchdog.starts'))

    def test_rubbish_and_an_unreadable_uptime(self):
        with open(os.path.join(self.lab.ram, 'watchdog.starts'), 'w') as f:
            f.write('x $(reboot) -7\n')
        self.assertEqual(self.loop(self.boot(1000)), '')
        self.assertEqual(self.ram('watchdog.starts'), '1000 0 1000')
        os.environ['OV_PROC'] = self.procd + '/none'
        try:
            self.strike()
            self.assertEqual(self.loop(self.start('on')), '')
        finally:
            del os.environ['OV_PROC']
        self.assertIsNone(self.ram('watchdog.strikes'))

    def test_the_loop_looks_after_the_given_seconds_first(self):
        b = Bin(self)
        b.cmd('sleep', 'echo "sleep $*" >>"$LOG"; [ "$1" = 60 ] && kill -9 $PPID; exit 0\n')
        self.lab.put('mode.json', {'mode': 'off'})
        env = dict(os.environ, PATH=b.d + '/bin:' + os.environ['PATH'], LOG=b.log, OV_CONF=self.lab.conf, OV_RAM=self.lab.ram)
        for arg, want in (('5', ['sleep 5', 'sleep 60']), (None, ['sleep 60'])):
            self.strike()
            subprocess.run([SH, str(PKG / 'service' / 'homensai-ov-watchdog.sh'), 'loop'] + ([arg] if arg else []), env=env, timeout=30,
                           capture_output=True)
            self.assertEqual(b.read('log').splitlines(), want)
            self.assertEqual(self.ram('watchdog.strikes'), None if arg else '1')  # the early pass ran / no pass at the start
            os.remove(b.log)

    def test_a_crash_loop_ends_in_a_return_to_gl(self):
        # procd gives up after 5 quick deaths: nobody starts the service, the strikes are never cleared, two passes are enough
        self.boot(1000)
        self.beat(1003, ready=False)
        with open(os.path.join(self.procd, 'uptime'), 'w') as f:
            f.write('1060.00 1.00\n')
        self.assertIn('strike=1 why=no-daemon', codex.Watchdog.wd(self))
        self.assertIn('watchdog=restore why=no-daemon', codex.Watchdog.wd(self))


class TheInstalledInitFollowsThePackage(unittest.TestCase):
    def prep(self, d, installed=b'#!/bin/sh /etc/rc.common\nold() { :; }\n', package=None):
        src, dst = d + '/usr/lib/homensai-ov/service/homensai-ov.init', d + '/etc/init.d/homensai-ov'
        for p in (src, dst):
            os.makedirs(os.path.dirname(p), exist_ok=True)
        data = package if package is not None else (PKG / 'service' / 'homensai-ov.init').read_bytes()
        with open(src, 'wb') as f:
            f.write(data)
        if installed is not None:
            with open(dst, 'wb') as f:
                f.write(installed)
        return dst, data

    def one(self, d, how):
        if how == 'lua':
            return lua_app({'op': 'refresh', 'conf': d, 'ram': d, 'root': d})['out']
        app = ov_main.App(d, d, out=lambda line: None)
        app.root = d
        return app.service_refresh()

    def test_both_twins(self):
        for how in ('py',) + (('lua',) if LUA else ()):
            with tempfile.TemporaryDirectory() as d:
                dst, data = self.prep(d)
                self.assertEqual(self.one(d, how), 'refreshed', how)
                self.assertEqual(Path(dst).read_bytes(), data)
                if os.name == 'posix':
                    self.assertTrue(os.access(dst, os.X_OK))
                self.assertFalse(os.path.exists(dst + '.pending'))
                self.assertEqual(self.one(d, how), 'same')
            with tempfile.TemporaryDirectory() as d:
                dst, _ = self.prep(d, None)
                self.assertEqual(self.one(d, how), 'absent')  # never installed by itself
                self.assertFalse(os.path.exists(dst))
            with tempfile.TemporaryDirectory() as d:  # a package file being written
                dst, _ = self.prep(d, package=(PKG / 'service' / 'homensai-ov.init').read_bytes()[:1500])
                before = Path(dst).read_bytes()
                self.assertEqual(self.one(d, how), 'error', how)
                self.assertEqual(Path(dst).read_bytes(), before)

    def test_the_running_daemon_does_it(self):
        with tempfile.TemporaryDirectory() as d:
            dst, data = self.prep(d)
            app = ov_main.App(d, d, out=lambda line: None)
            app.root = d
            app.ctx.clock = lambda: 0
            app.ctx.run = lambda args, *a, **k: (1, '', '')
            app.gl_watch(True)
            self.assertEqual(Path(dst).read_bytes(), data)
            if LUA:
                dst, data = self.prep(d)
                lua_app({'op': 'watch', 'conf': d, 'ram': d, 'root': d})
                self.assertEqual(Path(dst).read_bytes(), data)


if __name__ == '__main__':
    unittest.main()
