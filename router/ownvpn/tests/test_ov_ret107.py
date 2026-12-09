# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-107 ret (stand MT3000 on -106, toggle82 29.11 14:47). Both twins (Python reference; the Lua twin through
ov_driver_ret107.lua).

The owner's return to GL (17 steps): VPN-OWN-163 at 719.67, VPN-OWN-020 kind=gl-restore steps=17 at 725.76, then VPN-OWN-023 step=10 at
873.81 (no VPN-OWN-042: a wait step, not a command), VPN-OWN-038 at 994.68, gl-off again, VPN-OWN-139: the mode went back «on». Step 10 of
the copy {up: ovpnclient3, wgclient2, full, rules_via, rtp, links, hotplug} is the gl-route wait (1 uci:on, 2 fwrules-on, 3 rules-on,
4 rtp, 5 netrules-on, 6 vpn-client enable, 7 vpn-client start, 8-9 ubus up, 10 wait, 11 GL's LAN path, 12 hotplug, 13-17 teardown): neither
GL client was up in netifd when its 120 s ran out (28 s of GL steps + 120 s = the 148 s seen). With the hold (setting hold_gl) our kill
switch stays after the return until GL's VPN is confirmed (VPN-OWN-229 -> 230) - a slow GL now goes on into that hold (VPN-OWN-460):
  1  the plan marks exactly GL's readiness steps (vpn-client start, ubus up, the route wait) and only with the hold;
  2  the route wait that runs out -> the return completes into the hold (229, mode restoring, the kill-switch-only state), no rollback,
     no gl-off; GL answers later -> VPN-OWN-230, mode off;
  3  `vpn-client start` cut by its deadline -> the same; a real failure (a refused uci batch) still rolls back; without the hold the
     route wait still fails and rolls back (no kill switch would be left behind: GL must carry before our tunnels go)."""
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

LUA = shutil.which('lua5.1')
C = ov_codes.code
# the stand's copy (gl-backup.json of -106, 29.11 14:39)
B = {'schema': 1, 'hotplug': True, 'rules': ['@rule[3]', '@rule[4]'],
     'clients': [{'iface': 'ovpnclient1'}, {'iface': 'ovpnclient2'}, {'iface': 'ovpnclient3'}, {'iface': 'wgclient1'}, {'iface': 'wgclient2'}],
     'rtp': {'enabled': '1', 'booted': True}, 'full': True, 'links': ['S95vpn-client'],
     'rules_via': {'@rule[4]': 'ovpnclient3', '@rule[3]': 'wgclient2'}, 'lan': ['ovpnclient3', 'wgclient2'],
     'up': ['ovpnclient3', 'wgclient2']}
NET = ''.join("network.%s=interface\nnetwork.%s.proto='%s'\n" % (i, i, 'wgclient' if i.startswith('wg') else 'ovpnclient')
              for i in ('ovpnclient1', 'ovpnclient2', 'ovpnclient3', 'wgclient1', 'wgclient2'))
RP_SHOW = ("route_policy.global=global\nroute_policy.global.enabled='0'\nroute_policy.@rule[3]=rule\nroute_policy.@rule[3].enabled='0'\n"
           "route_policy.@rule[3].via='wgclient2'\nroute_policy.@rule[4]=rule\nroute_policy.@rule[4].enabled='0'\n"
           "route_policy.@rule[4].via='ovpnclient3'\n")
EMPTY = {'links': [], 'peers': [], 'routes': [], 'rules': [], 'owned': [], 'lanes': []}
LINK = {'dev': 'ovw1', 'identity': None, 'address': '10.5.0.2/32', 'mtu': 1420, 'up': True}
OBS = {'links': [LINK], 'peers': [], 'routes': [], 'blackholes': [], 'rules': [], 'nft': None, 'nft_present': False}  # ours carries


def lines(plan):
    return ['|'.join([s.get('kind') or '', ' '.join(s.get('argv') or []), s.get('wait') or '',
                      'hold' if s.get(ov_plan.GL_SLOW_HOLD) else '']) for s in plan['steps']]


def run_lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_ret107.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'), timeout=120)
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-1500:]))
    out = json.loads(r.stdout.strip().splitlines()[-1])
    for k in ('said', 'lines', 'runs', 'got'):
        if out.get(k) == {}:
            out[k] = []
    if isinstance(out.get('plans'), list):
        out['plans'] = [[] if p == {} else p for p in out['plans']]
    return out


# ----------------------------------------------------------------------------------------------------------------------- the pure parts
class Pure(unittest.TestCase):
    CASES = [{'b': B, 'observed': OBS, 'interrupted': False, 'keep': EMPTY},  # the owner's return with the hold (the stand)
             {'b': B, 'observed': OBS, 'interrupted': False, 'keep': None},  # no hold
             {'b': B, 'observed': OBS, 'interrupted': True, 'keep': EMPTY}]  # a boot's return, ours still carries

    def py(self):
        return [lines(ov_plan.gl_restore_steps(c['b'], c['observed'], c['interrupted'], '/tmp/gl-path', c['keep'], None))
                for c in self.CASES]

    def test_step_10_is_the_route_wait(self):
        p = self.py()[0]
        plan = ov_plan.gl_restore_steps(B, OBS, False, '/tmp/gl-path', EMPTY, None)
        gl = [x for x in plan['steps'] if x.get('phase') == 'gl-restore']
        self.assertEqual(len(gl), 12)  # + the teardown (5 steps on the stand: VPN-OWN-020 kind=gl-restore steps=17)
        self.assertEqual(gl[-2]['argv'][:2], ['sh', '-c'])  # 11 = GL's LAN path (F80-1), 12 = GL's hotplug
        self.assertEqual(p[9], 'wait||gl-route|hold')  # step 10
        self.assertEqual(p[6], 'cmd|/etc/init.d/vpn-client start||hold')
        self.assertEqual(p[7:9], ['cmd|ubus call network.interface.ovpnclient3 up||hold', 'cmd|ubus call network.interface.wgclient2 up||hold'])
        held = [x for x in p if x.endswith('|hold')]
        self.assertEqual(len(held), 4)  # only GL's readiness: never a uci / settings step, the LAN path or the teardown

    def test_no_hold_no_marks(self):
        p = self.py()
        self.assertEqual([x for x in p[1] if x.endswith('|hold')], [])
        self.assertEqual(len([x for x in p[2] if x.endswith('|hold')]), 4)

    def test_timed_out(self):
        cases = [[127, 'timeout after 120 s'], [127, "Command '['ubus']' timed out after 120 seconds"], [127, 'No such file'],
                 [1, 'timeout after 5 s'], [0, '']]
        self.assertEqual([ov_exec.timed_out(rc, e) for rc, e in cases], [True, True, False, False, False])
        if LUA:
            self.assertEqual(run_lua({'op': 'timed_out', 'cases': cases})['got'], [True, True, False, False, False])

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        self.assertEqual(run_lua({'op': 'plans', 'cases': self.CASES})['plans'], self.py())


# ----------------------------------------------------------------------------------------------------------------- the owner's return
def lab(d):
    conf, ram, root = (os.path.join(d, x) for x in ('conf', 'ram', 'root'))
    for x in (conf, ram, root, os.path.join(root, 'etc/rc.d'), os.path.join(root, 'etc/homensai-ov/gl-neutral')):
        os.makedirs(x, exist_ok=True)
    for name, data in (('mode.json', {'mode': 'on'}), ('gl-backup.json', B), ('gl-backup.2.json', B),
                       ('settings.json', {'full_control': True, 'full_control_consent': ov_mode.WARNING_VERSION})):
        with open(os.path.join(conf, name), 'w') as f:
            json.dump(data, f)
    return {'conf': conf, 'ram': ram, 'root': root}


def run_py(case):
    out = {'said': [], 'lines': [], 'runs': []}
    app = ov_main.App(case['conf'], case['ram'], out=lambda line: out['lines'].append(line))
    app.root = case['root']
    clk = {'t': 1000.0}
    gl = {'up': False}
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
        if argv[:2] == ['ubus', 'call'] and len(argv) > 3 and argv[3] == 'status':
            return 0, '{"up":true}' if gl['up'] else '{"up":false}', ''
        if case.get('slow_start') and s == '/etc/init.d/vpn-client start':
            return 127, '', 'timeout after 120 s'
        if case.get('fail') and s == case['fail'] and not gl.get('failed'):
            gl['failed'] = True  # once: the rollback's gl-off runs the same command
            return 1, '', 'refused'
        if argv[:2] == ['sh', '-c'] and 'ping -c 1' in argv[2]:
            return 0, ('ready=ovpnclient3 miss=' if gl['up'] else 'ready=- miss=ovpnclient3:table,wgclient2:table') + '\n', ''
        return 0, '', ''
    app.ctx.run = run
    app.hold_keep = lambda b, reason: case['keep']
    app.kernel = lambda model: {'observed': case['observed']}
    out['code'] = app.restore(case['reason'])
    out['t'] = clk['t'] - 1000.0
    out['hold'] = os.path.exists(os.path.join(case['conf'], 'gl-hold.json'))
    out['mode'] = ov_exec.read_json(os.path.join(case['conf'], 'mode.json'))['mode']
    if case.get('then_up'):
        gl['up'] = True
        out['code2'] = app.hold_check('daemon')
        out['hold2'] = os.path.exists(os.path.join(case['conf'], 'gl-hold.json'))
        out['mode2'] = ov_exec.read_json(os.path.join(case['conf'], 'mode.json'))['mode']
    out['lines'] += list(app.ctx.lines)  # the executor's own lines (ctx.log: VPN-OWN-020 / 023 / 460)
    out['said'] = [x.split()[0] for x in out['lines'] if x.strip()]
    out['runs'] = [x for x in out['runs'] if not x.startswith('ls -1 ')]
    return out


class Mixin:
    drive = None

    def case(self, **kw):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        c = dict(lab(d), net=NET, rp_show=RP_SHOW, rp='0', keep=EMPTY, observed=OBS, reason='owner')
        c.update(kw)
        return c

    def line(self, r, key):
        return [x for x in r['lines'] if x.startswith(C(key) + ' ')]

    def assert_held(self, r):
        self.assertEqual(r['code'], C('OWN-GL-HOLD'))  # 229: the return completed, our kill switch holds the LAN
        self.assertTrue(r['hold'])
        self.assertEqual(r['mode'], 'restoring')
        for k in ('OWN-JOURNAL-FAILED', 'OWN-GL-RESTORE-STUCK', 'OWN-RESTORE-ROLLED-BACK'):
            self.assertNotIn(C(k), r['said'])
        self.assertNotIn('/etc/init.d/vpn-client stop', r['runs'])  # no gl-off: GL is never half-on, never taken again
        self.assertNotIn('/etc/init.d/vpn-client disable', r['runs'])
        self.assertIn(C('OWN-GL-SLOW-HOLD'), r['said'])

    def test_toggle82_slow_gl_goes_into_the_hold_then_230(self):
        r = self.drive(self.case(then_up=True))
        self.assert_held(r)
        line = self.line(r, 'OWN-GL-SLOW-HOLD')[0]
        self.assertIn('step=10', line)
        self.assertIn('what=route-wait', line)
        self.assertIn('late=ovpnclient3,wgclient2', line)
        self.assertGreaterEqual(r['t'], ov_plan.GL_ROUTE_WAIT)  # the wait still gave GL its whole time (make before break)
        self.assertEqual(r['code2'], C('OWN-GL-HOLD-CONFIRMED'))  # 230 once GL's VPN answers
        self.assertFalse(r['hold2'])
        self.assertEqual(r['mode2'], 'off')

    def test_a_vpn_client_start_cut_by_its_deadline(self):
        r = self.drive(self.case(slow_start=True))
        self.assert_held(r)
        self.assertTrue([x for x in self.line(r, 'OWN-GL-SLOW-HOLD') if 'what=cmd' in x and 'step=7' in x])

    def test_a_real_failure_still_rolls_back(self):
        r = self.drive(self.case(fail='uci batch'))
        self.assertEqual(r['code'], C('OWN-RESTORE-ROLLED-BACK'))
        self.assertEqual(r['mode'], 'on')
        self.assertFalse(r['hold'])
        self.assertNotIn(C('OWN-GL-SLOW-HOLD'), r['said'])

    def test_without_the_hold_the_wait_still_guards(self):
        r = self.drive(self.case(keep=None))
        self.assertEqual(r['code'], C('OWN-RESTORE-ROLLED-BACK'))  # no kill switch would stay: GL must carry before our tunnels go
        self.assertEqual(r['mode'], 'on')
        self.assertIn('/etc/init.d/vpn-client stop', r['runs'])  # GL off again by its own settings (never half-on)
        self.assertNotIn(C('OWN-GL-SLOW-HOLD'), r['said'])

    def test_codes(self):
        self.assertEqual(C('OWN-GL-SLOW-HOLD'), 'VPN-OWN-460')
        self.assertEqual(ov_codes.CODES['VPN-OWN-460']['class'], 'info')


class AppPython(Mixin, unittest.TestCase):
    drive = staticmethod(run_py)


@unittest.skipUnless(LUA, 'lua5.1 not installed')
class AppLua(Mixin, unittest.TestCase):
    drive = staticmethod(run_lua)

    def case(self, **kw):
        return dict(Mixin.case(self, **kw), op='restore')


if __name__ == '__main__':
    unittest.main()
