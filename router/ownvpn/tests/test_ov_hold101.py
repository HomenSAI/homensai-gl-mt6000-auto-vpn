# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-101: the raise of GL's VPN during the hold never restarts a GL client that makes progress (G-02, VPN-OWN-370).
Stand -99, a power cut during the hold (router uptime s): 23.2 «232 miss=ovpnclient3:table», 146.34 «232 ...:nat», 192.82 «370 n=1» (a
raise of every GL client), 193.52 «232 ...:table» (pushed back), 266.47 «...:probe», 305.64 «370 n=2», 306.34 «...:table» again, 359.55
«230» - GL confirmed at 359 s instead of ~150 s (-97, the same scenario), the LAN back after 476 s. Now (ov_plan.gl_raise_step, both twins;
the init's orphan loop: tests/test_ownvpn_package_lifecycle.py):
  * a client that went up a stage (table < rule < nat = fwfail < forward < mark < probe) during the last 120 s is never raised;
  * the first raise not before 180 s of this boot's hold; a client at nat or later gets 300 s without progress before the first raise;
  * a stuck / unread client is still raised every 120 s (the block never waits for nothing, no time limit, never a direct way out);
  * the end of such a hold (VPN-OWN-230) says no kernel item of the check «GL before = after» at once: they go to the settle (-100)."""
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
NET = ("network.ovpnclient3=interface\nnetwork.ovpnclient3.proto='ovpnclient'\nnetwork.ovpnclient3.ip4table='1003'\n"
       "network.wgclient1=interface\nnetwork.wgclient1.proto='wgclient'\nnetwork.wgclient1.ip4table='1001'\n"
       "network.vpn_leak_block=rule\nnetwork.vpn_leak_block.priority='9910'\n")
FULL = 'I 6000: from all fwmark 0x3000/0xf000 lookup 1003\nF lan_drop_leaked_dns\nD dnsmasq.conf.ovpnclient3\nE\n'
MISSING = 'F lan_drop_leaked_dns\nE\n'  # GL's client rule and its dnsmasq are not built yet right after the confirmation


def stand99(t):
    """The answer of the confirmation check at router uptime t, as on the stand (-99) but without the raises."""
    if t >= 359.5:
        return 'ready=ovpnclient3 miss='
    if t >= 266.47:
        return 'ready=- miss=ovpnclient3:probe'
    if t >= 146.34:
        return 'ready=- miss=ovpnclient3:nat'
    return 'ready=- miss=ovpnclient3:table'


def checks(t0, t1, answer):
    """The daemon's checks every 10 s from t0 to t1 (and t1 itself) with their answers."""
    out, t = [], t0
    while t < t1 - 1e-6:
        out.append([round(t, 2), answer(t)])
        t += 10
    out.append([t1, answer(t1)])
    return out


def walk(steps, devs=('ovpnclient3',), st=None):
    """The pure decision over a sequence [[now, miss], ...] -> (the raise times, the last record). The caller's part: n + 1, at = now."""
    raised = []
    for now, miss in steps:
        st, due = ov_plan.gl_raise_step(st, list(devs), miss, now)
        if due:
            st['n'], st['at'] = st['n'] + 1, now
            raised.append(now)
    return raised, st


# ------------------------------------------------------------------------------------------------------------------------------- plans
class Plans(Twin):
    """The pure functions, Python == Lua (every call is replayed on the Lua twin)."""

    def test_stages_from_the_miss(self):
        self.assertEqual(self.call('ov_plan.gl_hold_stages', 'ovpnclient3:table,wgclient1:probe,wgclient2:fwfail,wgclient4:mark'),
                         {'ovpnclient3': 1, 'wgclient1': 6, 'wgclient2': 3, 'wgclient4': 5})
        for bad in ('', 'unread', 'none', 'ovw1:table', 'wgclient1:what', 'rtp2,firewall', None, 7):
            self.assertEqual(self.call('ov_plan.gl_hold_stages', bad), {})

    def step(self, st, devs, miss, now):
        return self.call('ov_plan.gl_raise_step', st, devs, miss, now)

    def test_stand99_sequence_no_raise_while_the_client_progresses(self):
        st, raised = None, []
        for now, ans in checks(23.25, 353.25, stand99):
            st, due = self.step(st, ['ovpnclient3'], ans.split('miss=')[1], now)
            if due:
                raised.append(now)
                st['n'], st['at'] = st['n'] + 1, now
        self.assertEqual(raised, [])  # -99 raised at 143 s (120 s after the first check) and again 120 s later
        self.assertEqual(st['prog'], {'ovpnclient3': {'r': 6, 't': 273.25}})
        self.assertEqual((st['t0'], st['n']), (23.25, 0))

    def test_a_stuck_client_is_raised_after_180_s_then_every_120_s(self):
        st, raised = None, []
        for now, ans in checks(23.25, 623.25, lambda t: 'ready=- miss=ovpnclient3:table'):
            st, due = self.step(st, ['ovpnclient3'], ans.split('miss=')[1], now)
            if due:
                raised.append(now)
                st['n'], st['at'] = st['n'] + 1, now
        self.assertEqual(raised, [203.25, 323.25, 443.25, 563.25])

    def test_a_client_far_but_stuck_gets_300_s_before_the_first_raise(self):
        raised, st = walk(checks(23.25, 623.25, lambda t: 'ovpnclient3:table' if t < 30 else 'ovpnclient3:probe'))
        self.assertEqual(raised, [333.25, 453.25, 573.25])  # probe since 33.25: 300 s, then every 120 s
        self.assertEqual(st['n'], 3)
        self.step(None, ['ovpnclient3'], 'ovpnclient3:probe', 0.0)  # the Lua twin sees the shape too

    def test_one_client_progressing_holds_the_raise_of_all(self):
        def ans(t):
            w = 'wgclient1:table' if t < 200 else ('wgclient1:rule' if t < 300 else 'wgclient1:probe')
            return 'ovpnclient3:table,' + w
        raised, _ = walk(checks(23.25, 623.25, ans), devs=('ovpnclient3', 'wgclient1'))
        self.assertEqual(raised, [603.25])  # wgclient1 went up at 203.25 and 303.25; probe is far: 300 s before the first raise
        st, due = self.step(None, ['ovpnclient3', 'wgclient1'], 'ovpnclient3:table,wgclient1:table', 10.0)
        self.assertFalse(due)
        st, due = self.step(st, ['ovpnclient3', 'wgclient1'], 'ovpnclient3:table,wgclient1:nat', 200.0)
        self.assertFalse(due)  # wgclient1 went up just now
        st, due = self.step(st, ['ovpnclient3', 'wgclient1'], 'ovpnclient3:table,wgclient1:nat', 330.0)
        self.assertFalse(due)  # 130 s without progress, but nat is far: 300 s before the first raise
        st, due = self.step(st, ['ovpnclient3', 'wgclient1'], 'ovpnclient3:table,wgclient1:nat', 500.0)
        self.assertTrue(due)

    def test_a_stage_that_only_went_down_is_no_progress(self):
        raised, st = walk([[0.0, 'ovpnclient3:nat'], [10.0, 'ovpnclient3:table'], [20.0, 'ovpnclient3:table'], [300.0, 'ovpnclient3:table']])
        self.assertEqual(raised, [300.0])  # nat at 0 then down: the clock of 0 runs on (300 s since the last progress)
        self.assertEqual(st['prog'], {'ovpnclient3': {'r': 1, 't': 0.0}})

    def test_unread_keeps_what_was_known_and_never_blocks(self):
        raised, st = walk([[0.0, 'unread'], [100.0, 'unread'], [180.0, 'unread'], [250.0, 'none'], [300.0, 'unread']])
        self.assertEqual(raised, [180.0, 300.0])
        self.assertEqual(st['prog'], {})
        raised, st = walk([[0.0, 'ovpnclient3:nat'], [100.0, 'unread'], [200.0, 'unread']])
        self.assertEqual(st['prog'], {'ovpnclient3': {'r': 3, 't': 0.0}})
        self.assertEqual(raised, [])  # nat known: 300 s before the first raise

    def test_records_of_an_older_version_and_of_another_boot(self):
        st, due = self.step({'at': 50.0, 'n': 2}, ['ovpnclient3'], 'ovpnclient3:table', 300.0)  # -98 .. -100 record: at = its timer start
        self.assertEqual((st['t0'], st['at'], st['n']), (50.0, 50.0, 2))
        self.assertFalse(due)  # the client is seen for the first time: progress now
        st, due = self.step({'t0': 900.0, 'at': 950.0, 'n': 3, 'prog': {'ovpnclient3': {'r': 6, 't': 940.0}}}, ['ovpnclient3'],
                            'ovpnclient3:table', 20.0)  # a clock of another boot: everything starts again (n stays)
        self.assertEqual(st, {'t0': 20.0, 'at': 20.0, 'n': 3, 'prog': {'ovpnclient3': {'r': 1, 't': 20.0}}})
        self.assertFalse(due)
        st, due = self.step({'t0': 10.0, 'at': 5.0, 'n': -1, 'prog': {'ovpnclient3': {'r': 'x', 't': 1.0}, 'ovw1': {'r': 1, 't': 1.0}}},
                            ['ovpnclient3', 'ovw1', 7], 'unread', 400.0)
        self.assertEqual(st, {'t0': 10.0, 'at': 10.0, 'n': 0, 'prog': {}})
        self.assertTrue(due)
        st, due = self.step('garbage', [], 'unread', 400.0)
        self.assertFalse(due)


# ------------------------------------------------------------------------------------------------------------------------------- App level
def lab(d):
    conf, ram, root = (os.path.join(d, x) for x in ('conf', 'ram', 'root'))
    for x in (conf, ram, root):
        os.makedirs(x)
    for name, data in (('mode.json', {'mode': 'restoring'}),
                       ('settings.json', {'full_control': True, 'full_control_consent': ov_mode.WARNING_VERSION})):
        with open(os.path.join(conf, name), 'w') as f:
            json.dump(data, f)
    return {'conf': conf, 'ram': ram, 'root': root}


def run_py(case):
    out = {'order': [], 'lines': []}
    app = ov_main.App(case['conf'], case['ram'], out=lambda line: out['lines'].append(line))
    app.root = case['root']
    clk = {'t': 0.0}
    app.ctx.clock = lambda: clk['t']
    app.ctx.wall = lambda: 1700000000.0 + clk['t']
    app.ctx.sleep = lambda s: clk.__setitem__('t', clk['t'] + s)
    ans = {'v': ''}

    def run(argv, stdin=None, *a, **k):
        if argv[:2] == ['sh', '-c'] and 'ping -c 1 -W 1 -I' in argv[2]:
            out['order'].append('check')
            return 0, ans['v'] + '\n', ''
        if argv[:2] == ['sh', '-s'] and isinstance(stdin, str) and stdin.startswith('devs="'):
            out['order'].append('raise@%.2f %s' % (clk['t'], stdin.split('\n')[0]))
            return 0, 'raise=1 fail=0\n', ''
        if argv[:2] == ['sh', '-s'] and stdin == ov_plan.GL_SNAP_READ:
            return 0, case['snap'], ''
        if argv == ['uci', '-q', 'show', 'network']:
            return 0, NET, ''
        if argv[:2] == ['ubus', 'call'] and argv[-1] == 'status':
            return 0, '{"up": %s}' % ('true' if argv[2].split('.')[-1] in case.get('up', []) else 'false'), ''
        return 1, '', ''
    app.ctx.run = run
    out['codes'] = []
    for t, a in case['checks']:
        clk['t'], ans['v'] = t, a
        out['codes'].append(app.hold_check('daemon'))
    out['raise'] = ov_exec.read_json(os.path.join(case['ram'], 'gl-hold-raise.json'))
    out['spawned'] = ov_exec.read_json(os.path.join(case['root'], 'spawned-settle.json'))
    out['rec'] = ov_exec.read_json(os.path.join(case['ram'], 'gl-settle.json'))
    out['mode'] = app.mode()
    out['said'] = [x.split()[0] for x in out['lines']]
    return out


def run_lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_hold101.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'), timeout=60)
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-1500:]))
    out = json.loads(r.stdout.strip().splitlines()[-1])
    for k in ('said', 'lines', 'order', 'codes'):
        if out.get(k) in (None, {}):
            out[k] = []
    for k in ('raise', 'spawned', 'rec'):
        out.setdefault(k, None)
    if isinstance(out.get('rec'), dict) and out['rec'].get('items') == {}:
        out['rec']['items'] = []
    if isinstance(out.get('raise'), dict) and out['raise'].get('prog') in ([], None):
        out['raise']['prog'] = {}
    return out


class Mixin:
    drive = None

    def case(self, checks_, devs=('ovpnclient3',), snap=FULL, before=True):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        c = dict(lab(d), checks=checks_, snap=snap, up=['ovpnclient3'])
        os.makedirs(os.path.join(c['root'], 'usr/bin'))
        open(os.path.join(c['root'], 'usr/bin/rtp2.sh'), 'w').close()  # GL's VPN machinery is here (gl_vpn_present)
        with open(os.path.join(c['conf'], 'gl-hold.json'), 'w') as f:
            json.dump({'t': 1700000000, 'reason': 'interrupted', 'devs': list(devs)}, f)
        if before:
            b = dict(ov_plan.gl_snap_read(FULL, {'ovpnclient3': '1003'}), netrules=['vpn_leak_block'], tables={'ovpnclient3': '1003'})
            with open(os.path.join(c['conf'], 'gl-before.json'), 'w') as f:
                json.dump(b, f)
        return c

    def test_stand99_the_progressing_client_is_never_raised_and_the_end_says_no_kernel_item(self):
        r = self.drive(self.case(checks(23.25, 353.25, stand99) + [[359.5, stand99(359.5)]], snap=MISSING))
        self.assertEqual([x for x in r['order'] if x.startswith('raise')], [])  # -99: 370 at 192.82 and 305.64
        self.assertNotIn(C('OWN-GL-HOLD-RAISE'), r['said'])
        self.assertEqual(r['codes'][-1], C('OWN-GL-HOLD-CONFIRMED'))
        self.assertEqual(r['mode'], 'off')
        waits = [x for x in r['lines'] if x.startswith(C('OWN-GL-HOLD-WAIT'))]
        self.assertEqual([x.split('miss=')[1].split()[0] for x in waits], ['ovpnclient3:table', 'ovpnclient3:nat', 'ovpnclient3:probe'])
        # the end of the hold: the kernel items GL still builds (its client rule, its dnsmasq) are not said at once - the settle looks again
        self.assertNotIn(C('OWN-GL-RESTORE-DIFF'), r['said'])
        self.assertEqual(r['spawned'][-2], 'gl-settle')
        self.assertEqual((sorted(r['rec']['items']), r['rec']['when'], r['rec']['deep']), (['dnsmasq', 'iprules'], 'hold-end', True))
        self.assertIsNone(r['raise'])  # the raise record goes with the hold

    def test_a_stuck_client_is_still_raised(self):
        r = self.drive(self.case(checks(23.25, 623.25, lambda t: 'ready=- miss=ovpnclient3:table')))
        self.assertEqual([x for x in r['order'] if x.startswith('raise')],
                         ['raise@%.2f devs="ovpnclient3"' % t for t in (203.25, 323.25, 443.25, 563.25)])
        self.assertEqual(r['said'].count(C('OWN-GL-HOLD-RAISE')), 4)
        self.assertEqual(set(r['codes']), {C('OWN-GL-HOLD')})  # never released by time, never a direct way out
        self.assertEqual((r['raise']['n'], r['raise']['at'], r['raise']['t0']), (4, 563.25, 23.25))
        self.assertEqual(r['raise']['prog'], {'ovpnclient3': {'r': 1, 't': 23.25}})

    def test_a_client_going_up_after_a_raise_is_left_alone(self):
        def ans(t):
            if t < 213:
                return 'ready=- miss=ovpnclient3:table'
            return 'ready=- miss=ovpnclient3:rule' if t < 300 else 'ready=- miss=ovpnclient3:mark'
        r = self.drive(self.case(checks(23.25, 653.25, ans)))
        # raised once at 203.25 (stuck), then it went up at 213.25 and 303.25 (mark: far - but n > 0, so 120 s) -> next at 423.25
        self.assertEqual([x.split()[0] for x in r['order'] if x.startswith('raise')], ['raise@203.25', 'raise@423.25', 'raise@543.25'])


class Py(Mixin, unittest.TestCase):
    drive = staticmethod(run_py)


@unittest.skipUnless(LUA, 'lua5.1 not installed')
class Lua(Mixin, unittest.TestCase):
    drive = staticmethod(run_lua)


class Sources(unittest.TestCase):
    def test_the_raise_record_and_the_text(self):
        py = (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        lua = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        self.assertIn('st, due = ov_plan.gl_raise_step(ov_exec.read_json(path), devs, miss, now)', py)
        self.assertIn('local st,due=P.gl_raise_step(E.read_json(path),devs,miss,now)', lua)
        self.assertEqual(ov_main.App.HOLD_RAISE_EVERY, 120)
        for k, words in (('ru', ('модуль снова его запускает', 'Интернет закрыт до его ответа')), ('en', ('the module starts it again', 'The internet is closed until it answers'))):  # a13-149 texts
            for w in words:
                self.assertIn(w, ov_codes.CODES['VPN-OWN-370'][k])


if __name__ == '__main__':
    unittest.main()
