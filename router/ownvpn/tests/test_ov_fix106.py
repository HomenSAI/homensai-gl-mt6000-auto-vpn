# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-106 (stand MT3000 on -105, power cuts during transitions, 29.11 morning; times from the flash journal trans-log.json
of each boot). Both twins (Python reference; the Lua twin through ov_driver_srv.lua for the pure calls and ov_driver_fix106.lua):
  1  E1 (the power cut 0.7 s after «enable», before the hand-off touched GL): the boot's return ran GL's whole return while GL's own boot
     was starting the same clients, failed after 202 s (VPN-OWN-038), the second return passed at 240 s, the LAN was back at 265 s. Now an
     interrupted ENABLE with GL exactly as its copy (ov_plan.gl_untouched) gives nothing back and starts nothing of GL (GL's boot does):
     only our objects go (the kill-switch-only state with the hold) and the hold waits for GL's confirmed VPN (VPN-OWN-386);
  2  R1 / D1g (the power cut during the return): the route wait of the boot's return ran its full 120 s before the hold looked at GL - now
     left out when the hold confirms GL's VPN and no link of ours exists (ov_plan.gl_hold_nowait); a return whose tunnels still carry keeps
     it (make before break);
  3  R2: the watch of GL's LAN clients after the return raises a client still not up 30 s after it began (at once after a hold), when no
     client went up a stage during the last 60 s (the hold's own raise rule is unchanged)."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_exec  # noqa: E402
import ov_main  # noqa: E402
import ov_mode  # noqa: E402
import ov_plan  # noqa: E402
from test_ov_srv import LUA, Twin  # noqa: E402

C = ov_codes.code
B = {'schema': 1, 'clients': [{'iface': 'ovpnclient3', 'auto': None}, {'iface': 'wgclient2', 'auto': '1'}], 'links': ['S95vpn-client'],
     'up': ['ovpnclient3', 'wgclient2'], 'hotplug': True, 'rules': ['@rule[3]'], 'rules_via': {'@rule[3]': 'ovpnclient3'},
     'rtp': {'enabled': '1', 'booted': True}, 'lan': ['ovpnclient3']}
FACTS = {'hotplug': True, 'links': ['S95vpn-client'], 'rp': '1', 'booted': False, 'rules_on': ['@rule[3]'],
         'auto': {'ovpnclient3': None, 'wgclient2': '1'}, 'names': ['ovpnclient3', 'wgclient2']}
NET = ("network.ovpnclient3=interface\nnetwork.ovpnclient3.proto='ovpnclient'\n"
       "network.wgclient2=interface\nnetwork.wgclient2.proto='wgclient'\nnetwork.wgclient2.auto='1'\n")
RP_SHOW = "route_policy.global=global\nroute_policy.global.enabled='1'\nroute_policy.@rule[3]=rule\nroute_policy.@rule[3].enabled='1'\n" \
          "route_policy.@rule[3].via='ovpnclient3'\n"
EMPTY = {'links': [], 'peers': [], 'routes': [], 'rules': [], 'owned': [], 'lanes': []}
OBS = {'links': [], 'peers': [], 'routes': [], 'blackholes': [], 'rules': [], 'nft': None, 'nft_present': False}
LINK = {'dev': 'ovw1', 'identity': None, 'address': '10.5.0.2/32', 'mtu': 1420, 'up': True}


def lines(plan):
    return ['|'.join([s.get('kind') or '', ' '.join(s.get('argv') or []), s.get('wait') or '', ','.join(s.get('ifaces') or []),
                      ','.join(s.get('any_of') or []), 'late' if s.get('late_default') else '']) for s in plan['steps']]


def run_lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_fix106.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'), timeout=60)
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-1500:]))
    out = json.loads(r.stdout.strip().splitlines()[-1])
    for k in ('said', 'lines', 'runs'):
        if out.get(k) == {}:
            out[k] = []
    if isinstance(out.get('plans'), list):
        out['plans'] = [[] if p == {} else p for p in out['plans']]
    return out


# ----------------------------------------------------------------------------------------------------------------------- the pure parts
class Pure(Twin):
    def test_gl_untouched(self):
        self.assertTrue(self.call('ov_plan.gl_untouched', B, FACTS, [], []))
        for k, v in (('hotplug', False), ('links', []), ('rp', '0'), ('rules_on', []), ('auto', {'ovpnclient3': '0', 'wgclient2': '0'}),
                     ('names', ['wgclient2']), ('auto', None), ('links', None), ('names', None), ('rules_on', None),
                     ('auto', {'ovpnclient3': '1', 'wgclient2': '1'})):
            self.assertFalse(self.call('ov_plan.gl_untouched', B, dict(FACTS, **{k: v}), [], []), (k, v))
        self.assertFalse(self.call('ov_plan.gl_untouched', B, FACTS, ['gl-neutral/network-rules'], []))
        self.assertFalse(self.call('ov_plan.gl_untouched', B, FACTS, [], ['services']))
        self.assertFalse(self.call('ov_plan.gl_untouched', dict(B, emergency=True), FACTS, [], []))
        self.assertFalse(self.call('ov_plan.gl_untouched', {'schema': 1}, FACTS, [], []))
        self.assertFalse(self.call('ov_plan.gl_untouched', B, None, [], []))
        # nothing the copy took: no rules / route policy item - only the clients and the links count
        b2 = dict(B, rules=None, rtp=None)
        self.assertTrue(self.call('ov_plan.gl_untouched', b2, dict(FACTS, rp='0', rules_on=[]), [], []))

    def test_gl_hold_nowait(self):
        self.assertTrue(self.call('ov_plan.gl_hold_nowait', OBS, True, EMPTY))
        self.assertFalse(self.call('ov_plan.gl_hold_nowait', dict(OBS, links=[LINK]), True, EMPTY))  # our tunnel still carries
        self.assertFalse(self.call('ov_plan.gl_hold_nowait', OBS, False, EMPTY))  # the owner's return: make before break
        self.assertFalse(self.call('ov_plan.gl_hold_nowait', OBS, True, None))  # no hold: the wait guards the guard lift
        self.assertFalse(self.call('ov_plan.gl_hold_nowait', None, True, EMPTY))

    def test_the_watch_raises_sooner_the_hold_unchanged(self):
        F, Q = ov_plan.GL_LAN_RAISE_FIRST, ov_plan.GL_LAN_RAISE_QUIET
        self.assertEqual((F, Q), (30, 60))
        # a plain interrupted return: the watch's first round starts the clock (its first sight of a client counts as progress), the
        # first raise when the client stayed quiet 60 s (was 180 s)
        st, due = self.call('ov_plan.gl_raise_step', None, ['ovpnclient3'], 'ovpnclient3:table', 1000.0, F, Q)
        self.assertFalse(due)
        st, due = self.call('ov_plan.gl_raise_step', st, ['ovpnclient3'], 'ovpnclient3:table', 1030.0, F, Q)
        self.assertFalse(due)
        st, due = self.call('ov_plan.gl_raise_step', st, ['ovpnclient3'], 'ovpnclient3:table', 1060.0, F, Q)
        self.assertTrue(due)
        self.assertTrue(self.call('ov_plan.gl_raise_step', {'t0': 1000.0, 'n': 0, 'prog': {}}, ['ovpnclient3'], 'unread', 1030.0, F, Q)[1])
        self.assertFalse(self.call('ov_plan.gl_raise_step', {'t0': 1000.0, 'n': 0, 'prog': {}}, ['ovpnclient3'], 'unread', 1029.0, F, Q)[1])
        # a client that went up a stage within the last 60 s is never reset
        st, due = self.call('ov_plan.gl_raise_step', None, ['ovpnclient3'], 'ovpnclient3:table', 1000.0, F, Q)
        st, due = self.call('ov_plan.gl_raise_step', st, ['ovpnclient3'], 'ovpnclient3:nat', 1020.0, F, Q)
        st, due = self.call('ov_plan.gl_raise_step', st, ['ovpnclient3'], 'ovpnclient3:nat', 1070.0, F, Q)
        self.assertFalse(due)
        st, due = self.call('ov_plan.gl_raise_step', st, ['ovpnclient3'], 'ovpnclient3:nat', 1080.0, F, Q)
        self.assertTrue(due)
        # after the hold (its record: t0 long ago, no raise yet): at once when the client is quiet
        rec = {'t0': 30.0, 'at': 30.0, 'n': 0, 'prog': {'ovpnclient3': {'r': 3, 't': 100.0}}}
        st, due = self.call('ov_plan.gl_raise_step', rec, ['ovpnclient3'], 'ovpnclient3:nat', 170.0, F, Q)
        self.assertTrue(due)
        st, due = self.call('ov_plan.gl_raise_step', rec, ['ovpnclient3'], 'ovpnclient3:nat', 170.0)
        self.assertFalse(due)  # the hold itself: 180 s of the hold, 300 s for a client at nat
        # a later raise keeps the 120 s between raises
        rec = {'t0': 30.0, 'at': 150.0, 'n': 1, 'prog': {'ovpnclient3': {'r': 1, 't': 100.0}}}
        self.assertFalse(self.call('ov_plan.gl_raise_step', rec, ['ovpnclient3'], 'ovpnclient3:table', 200.0, F, Q)[1])
        self.assertTrue(self.call('ov_plan.gl_raise_step', rec, ['ovpnclient3'], 'ovpnclient3:table', 270.0, F, Q)[1])


class Plans(unittest.TestCase):
    CASES = [{'b': B, 'observed': OBS, 'keep': EMPTY, 'interrupted': True},
             {'b': B, 'observed': dict(OBS, links=[LINK]), 'keep': EMPTY, 'interrupted': True},
             {'b': B, 'observed': OBS, 'keep': None, 'interrupted': True},
             {'b': B, 'observed': OBS, 'keep': EMPTY, 'interrupted': False},
             {'b': B, 'observed': OBS, 'keep': EMPTY, 'untouched': True},
             {'b': B, 'observed': OBS, 'keep': None, 'untouched': True}]

    def py(self):
        out = []
        for c in self.CASES:
            if c.get('untouched'):
                out.append(lines(ov_plan.gl_untouched_steps(c['b'], c['observed'], c['keep'])))
            else:
                out.append(lines(ov_plan.gl_restore_steps(c['b'], c['observed'], c['interrupted'], None, c['keep'], None)))
        return out

    def test_the_route_wait(self):
        p = self.py()
        waits = [[x for x in pl if '|gl-route|' in x] for pl in p]
        self.assertEqual(waits[0], [])  # a boot's return with the hold: the hold confirms GL
        self.assertEqual(waits[1], ['wait||gl-route|ovpnclient3,wgclient2||late'])  # our tunnel still carries
        self.assertEqual(waits[2], ['wait||gl-route|ovpnclient3,wgclient2||late'])  # no hold
        self.assertEqual(len(waits[3]), 1)
        self.assertTrue(any('/etc/init.d/vpn-client start' in x for x in p[0]))  # GL's steps stay
        self.assertTrue(any(ov_plan._HP_ON in x for x in p[0]))
        for pl in p[4:]:  # untouched: no step of GL's
            self.assertFalse([x for x in pl if 'vpn-client' in x or 'network.interface' in x or 'route_policy' in x or 'uci' in x])
        self.assertEqual(waits[4], [])
        self.assertEqual(waits[5], ['wait||gl-route|ovpnclient3,wgclient2||late'])

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        self.assertEqual(run_lua({'op': 'plans', 'cases': self.CASES})['plans'], self.py())


# ----------------------------------------------------------------------------------------------------------------- the boot's return
def lab(d, mode, touched=False):
    conf, ram, root = (os.path.join(d, x) for x in ('conf', 'ram', 'root'))
    for x in (conf, ram, root, os.path.join(root, 'etc/rc.d'), os.path.join(root, 'etc/hotplug.d/iface')):
        os.makedirs(x, exist_ok=True)
    for name, data in (('mode.json', {'mode': mode}), ('gl-backup.json', B), ('gl-backup.2.json', B),
                       ('settings.json', {'full_control': True, 'full_control_consent': ov_mode.WARNING_VERSION})):
        with open(os.path.join(conf, name), 'w') as f:
            json.dump(data, f)
    with open(os.path.join(root, 'etc/rc.d/S95vpn-client'), 'w') as f:
        f.write('')
    if not touched:
        with open(os.path.join(root, 'etc/hotplug.d/iface/99-vpn-client-tunnel-switch'), 'w') as f:
            f.write('')
    return {'conf': conf, 'ram': ram, 'root': root}


def run_py(case):
    out = {'said': [], 'lines': [], 'runs': []}
    app = ov_main.App(case['conf'], case['ram'], out=lambda line: out['lines'].append(line))
    app.root = case['root']
    clk = {'t': 1000.0}
    app.ctx.clock = lambda: clk['t']
    app.ctx.wall = lambda: 1700000000.0 + clk['t']
    app.ctx.sleep = lambda s: clk.__setitem__('t', clk['t'] + s)

    def run(argv, stdin=None, *a, **k):
        s = ' '.join(argv)
        out['runs'].append(s)
        if s == 'uci -q show network':
            return 0, case['net'], ''
        if s == 'uci -q show route_policy':
            return 0, case['rp_show'], ''
        if s == 'uci -q get route_policy.global.enabled':
            return 0, case['rp'] + '\n', ''
        return 0, '', ''
    app.ctx.run = run
    app.hold_keep = lambda b, reason: case['keep']
    app.kernel = lambda model: {'observed': case['observed']}
    out['untouched'] = app.gl_untouched(ov_exec.read_json(os.path.join(case['conf'], 'gl-backup.json')))
    out['code'] = app.restore(case['reason'])
    out['hold'] = os.path.exists(os.path.join(case['conf'], 'gl-hold.json'))
    out['mode'] = ov_exec.read_json(os.path.join(case['conf'], 'mode.json'))['mode']
    out['said'] = [x.split()[0] for x in out['lines'] if x.strip()]
    out['runs'] = [x for x in out['runs'] if not x.startswith('ls -1 ')]  # the Lua twin lists rc.d through ls
    return out


class Mixin:
    drive = None

    def case(self, mode, touched=False, rp='1', **kw):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        c = dict(lab(d, mode, touched), net=NET, rp_show=RP_SHOW, rp=rp, keep=EMPTY, observed=OBS, reason='boot-' + mode)
        c.update(kw)
        return c

    def test_e1_an_enable_cut_before_gl_was_touched(self):
        r = self.drive(self.case('enabling'))
        self.assertTrue(r['untouched'])
        self.assertIn(C('OWN-ENABLE-CUT-UNTOUCHED'), r['said'])
        self.assertEqual(r['code'], C('OWN-GL-HOLD'))  # the hold waits for GL's confirmed VPN (the guard stays)
        self.assertTrue(r['hold'])
        self.assertEqual(r['mode'], 'restoring')
        gl = [x for x in r['runs'] if 'vpn-client' in x or 'network.interface.' in x or x.startswith('uci batch')
              or 'route_policy.global.enabled=' in x]
        self.assertEqual(gl, [])  # nothing of GL given back or restarted: GL's own boot brings its VPN
        line = [x for x in r['lines'] if x.startswith(C('OWN-ENABLE-CUT-UNTOUCHED'))][0]
        self.assertIn('hold=true', line)
        self.assertIn('clients=ovpnclient3,wgclient2', line)

    def test_a_touched_gl_gets_the_full_return(self):
        for c in (self.case('enabling', touched=True), self.case('enabling', rp='0'), self.case('restoring')):
            r = self.drive(c)
            self.assertNotIn(C('OWN-ENABLE-CUT-UNTOUCHED'), r['said'])
            self.assertIn('/etc/init.d/vpn-client start', r['runs'])
            self.assertEqual(r['code'], C('OWN-GL-HOLD'))


class AppPython(Mixin, unittest.TestCase):
    drive = staticmethod(run_py)


@unittest.skipUnless(LUA, 'lua5.1 not installed')
class AppLua(Mixin, unittest.TestCase):
    drive = staticmethod(run_lua)

    def case(self, mode, touched=False, rp='1', **kw):
        return dict(Mixin.case(self, mode, touched, rp, **kw), op='restore')


# ---------------------------------------------------------------------------------------------- the init's guard at S19 (SAFETY)
# stand -105, every boot: «VPN-OWN-136 early=guard ... nft=forward:1,input:1,ct:1» - `nft -f -` reads /dev/stdin, which GL 4.11 does not
# have («Error: Could not open file "/dev/stdin"»; the same rulesets load with `nft -c -f <file>` on the stand). Only ip_forward=0 held the
# LAN; the router's DNS answered the LAN through the WAN. Now a file of the RAM directory; an nft that still refuses = iptables (VPN-OWN-387).
import test_ov_core83 as C83  # noqa: E402

GL411_NFT = ('#!/bin/sh\necho "nft $*" >>"$LOG"\nif [ "$1" = "-f" ]; then [ "$2" = "-" ] && { echo "Error: Could not open file \\"/dev/stdin\\"" >&2; '
             'exit 1; }; cat "$2" >>"$NFT_IN"; fi\nexit 0\n')
DEAD_NFT = '#!/bin/sh\necho "nft $*" >>"$LOG"\nexit 1\n'


@unittest.skipUnless(C83.SH, 'sh not installed')
class InitGuard(unittest.TestCase):
    run_init = C83.InitGuardDns.run_init

    def test_the_guard_loads_on_gl411_nft(self):
        o = self.run_init('ov_guard early-enabling\nls "$OV_RAM"', GL411_NFT)
        self.assertIn('type filter hook forward priority -400; policy drop;', o['nft.in'])
        self.assertIn('iifname != "lo" udp dport { 53, 853, 3053 } counter drop', o['nft.in'])
        self.assertIn('ct original proto-dst { 53, 853 }', o['nft.in'])
        self.assertIn('logger VPN-OWN-136 early=guard why=early-enabling nft=forward:0,input:0,ct:0', o['log'])
        self.assertNotIn('VPN-OWN-387', o['log'])
        self.assertNotIn('iptables', o['log'])
        self.assertEqual(sorted(os.listdir(o['ram'])), ['guard.json'])  # the transaction files are gone

    def test_an_nft_that_refuses_falls_back_to_iptables_and_the_lift_removes_it(self):
        o = self.run_init('ov_guard early-restoring', DEAD_NFT)
        log = o['log']
        self.assertIn('logger VPN-OWN-387 guard=iptables why=early-restoring nft=forward:1,input:1,ct:1 ipt=0 ip6t=0', log)
        for t in ('iptables', 'ip6tables'):
            for want in ('-w -N hv_ov_guard_fwd', '-w -A hv_ov_guard_fwd -j DROP', '-w -I FORWARD 1 -j hv_ov_guard_fwd',
                         '-w -A hv_ov_guard -i lo -j RETURN', '-w -I INPUT 1 -j hv_ov_guard'):
                self.assertIn('%s %s\n' % (t, want), log)
            for p in ('udp', 'tcp'):
                for d in ('53', '853', '3053'):
                    self.assertIn('%s -w -A hv_ov_guard -p %s --dport %s -j DROP\n' % (t, p, d), log)
                self.assertIn('%s -w -A hv_ov_guard -p %s -m conntrack --ctdir ORIGINAL --ctorigdstport 53 -j DROP\n' % (t, p), log)
        self.assertNotIn('--dport 22', log)  # SSH / LuCI / DHCP are never touched
        self.assertNotIn('--dport 80', log)
        self.assertIn('sysctl -w net.ipv4.ip_forward=0', log)
        self.assertTrue(os.path.exists(os.path.join(o['ram'], 'guard-ipt')))
        o = self.run_init('ov_guard early-restoring\nov_guard_lift', DEAD_NFT)
        for t in ('iptables', 'ip6tables'):
            for want in ('-w -D INPUT -j hv_ov_guard', '-w -D FORWARD -j hv_ov_guard_fwd', '-w -X hv_ov_guard', '-w -X hv_ov_guard_fwd'):
                self.assertIn('%s %s\n' % (t, want), o['log'])
        self.assertFalse(os.path.exists(os.path.join(o['ram'], 'guard-ipt')))
        o = self.run_init('ov_guard_lift', DEAD_NFT)  # no fallback this boot: the lift leaves iptables alone
        self.assertNotIn('iptables', o['log'])


def lift_py(case):
    out = {'said': [], 'lines': [], 'runs': []}
    app = ov_main.App(case['conf'], case['ram'], out=lambda line: out['lines'].append(line))

    def run(argv, stdin=None, *a, **k):
        out['runs'].append(' '.join(argv))
        return (case['ipt_rc'], '', '') if argv[:2] == ['sh', '-c'] else (0, '', '')
    app.ctx.run = run
    out['ok'] = app.guard_lift('t')
    out['guard'] = os.path.exists(os.path.join(case['ram'], 'guard.json'))
    out['mark'] = os.path.exists(os.path.join(case['ram'], 'guard-ipt'))
    out['said'] = [x.split()[0] for x in out['lines'] if x.strip()]
    return out


class ModuleLift(unittest.TestCase):
    def both(self, mark, ipt_rc):
        outs = []
        for run in [lift_py] + ([lambda c: run_lua(dict(c, op='lift'))] if LUA else []):
            d = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, d, True)
            conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
            os.makedirs(conf)
            os.makedirs(ram)
            with open(os.path.join(ram, 'guard.json'), 'w') as f:
                json.dump({'forward4': '1', 'forward6': '1', 'why': 'early-on'}, f)
            if mark:
                open(os.path.join(ram, 'guard-ipt'), 'w').close()
            outs.append(run({'conf': conf, 'ram': ram, 'ipt_rc': ipt_rc}))
        for o in outs[1:]:
            self.assertEqual({k: o[k] for k in ('ok', 'guard', 'mark', 'said', 'runs')},
                             {k: outs[0][k] for k in ('ok', 'guard', 'mark', 'said', 'runs')}, 'Lua twin differs')
        return outs[0]

    def test_the_lift_removes_the_fallback(self):
        o = self.both(True, 0)
        self.assertEqual((o['ok'], o['guard'], o['mark']), (True, False, False))
        self.assertIn('sh -c ' + ov_plan.GUARD_IPT_LIFT, o['runs'])
        o = self.both(True, 1)  # a chain still there: the block stays known, the lift is repeated (VPN-OWN-146)
        self.assertEqual((o['ok'], o['guard'], o['mark']), (False, True, True))
        self.assertIn(C('OWN-GUARD-LIFT-FAILED'), o['said'])
        o = self.both(False, 1)  # no fallback: iptables untouched
        self.assertEqual((o['ok'], o['guard']), (True, False))
        self.assertFalse([x for x in o['runs'] if x.startswith('sh -c')])
        self.assertNotIn("'", ov_plan.GUARD_IPT_LIFT)  # the Lua executor refuses a quote in argv


class Sources(unittest.TestCase):
    def test_codes_and_calls(self):
        self.assertEqual(ov_codes.CODES['VPN-OWN-386']['key'], 'OWN-ENABLE-CUT-UNTOUCHED')
        self.assertEqual(ov_codes.CODES['VPN-OWN-386']['class'], 'info')
        self.assertEqual((ov_codes.CODES['VPN-OWN-387']['key'], ov_codes.CODES['VPN-OWN-387']['class']), ('OWN-GUARD-FALLBACK', 'temp'))
        py = (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        lua = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        self.assertIn('ov_plan.gl_raise_step(st.get(\'rec\'), left, miss, now, ov_plan.GL_LAN_RAISE_FIRST, ov_plan.GL_LAN_RAISE_QUIET)', py)
        self.assertIn('P.gl_raise_step(rec,left,miss,now,P.GL_LAN_RAISE_FIRST,P.GL_LAN_RAISE_QUIET)', lua)
        self.assertIn('st, due = ov_plan.gl_raise_step(ov_exec.read_json(path), devs, miss, now)', py)  # the hold: unchanged


if __name__ == '__main__':
    unittest.main()
