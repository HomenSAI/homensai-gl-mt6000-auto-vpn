# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-102. Python is the reference; the Lua twin answers alike (ov_driver_enable102.lua).
  1  OWNER DECISION 28.11 ~21:20: enabling «Свой VPN» also tries OpenVPN. When EVERY WireGuard member of the pair stayed silent in the
     enable walk (and only then), the hand-off runs the normal way (our kill switch since bring_up, GL's clients down, never a direct way
     out) with the pair moved to its OpenVPN member; the daemon's executor walks the OpenVPN hosts by the golden rule (the enable itself
     never logs in: the account's gap / pace stay with the executor) while the enable waits at most enable_ovpn_wait s / enable_ovpn_hosts
     logins for the pair to carry (VPN-OWN-374 in status.enable). Carried -> on (VPN-OWN-051 ovpn=true); not carried -> the usual return
     to GL (restore 'enable-ovpn-failed', with the hold rules) + VPN-OWN-366 why=ovpn (wg_tried, ovpn_tried, seconds, end) + the pair
     back on its WireGuard member. The owner's «off» during the wait -> VPN-OWN-312 (its own return runs). Setting 0 / a CLI enable ->
     the old answer (VPN-OWN-366 why=silent, GL untouched).
  2  The WireGuard handshake kick (VPN-OWN-373) also after the owner's server change (cmd_server) of a tunnel that does not carry."""
import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_exec  # noqa: E402
import ov_main  # noqa: E402
import ov_ovpn  # noqa: E402
import ov_plan  # noqa: E402
import ov_stops as S  # noqa: E402
from test_ov_srv import edited, wg  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')


def enable_model():
    m = edited()
    m['servers'] += [wg('s7', '203.0.113.7')]
    m['tunnels'][0]['servers'] += ['s7']
    return m


def fields(line):
    out = {}
    for part in line.split(' ')[1:]:
        if '=' in part:
            k, v = part.split('=', 1)
            out[k] = v
    return out


def norm(x):
    if isinstance(x, dict):
        return {k: norm(v) for k, v in x.items() if v is not None}
    if isinstance(x, list):
        return [norm(v) for v in x] if x else {}
    return x


# ---- 1: the whole enable --------------------------------------------------------------------------------------------------------------
# ev: {sleep number: [actions]} - login (the daemon's executor logged in now), egress (the pair member answered in the daemon's tick),
# off (the owner's «off»: the background return set 'restoring' and status.enable = VPN-OWN-312), returned (the module's own return)
CASES = [
    {'name': 'ovpn-carries', 'ev': {'1': ['login'], '6': ['egress']}},
    {'name': 'hosts-spent', 'ev': {'1': ['login'], '10': ['login'], '20': ['login'], '30': ['login']}},
    {'name': 'hosts-2', 'settings': {'enable_ovpn_hosts': 2}, 'ev': {'1': ['login'], '10': ['login']}},
    # the first tick of the daemon (inside daemon_start, before the wait) logged in already: that login counts too
    {'name': 'first-tick-login', 'settings': {'enable_ovpn_hosts': 2}, 'start_login': True, 'ev': {'10': ['login']}},
    {'name': 'timeout', 'settings': {'enable_ovpn_hosts': 0}, 'ev': {'1': ['login']}},
    {'name': 'owner-off', 'ev': {'3': ['off']}},
    {'name': 'returned', 'ev': {'3': ['returned']}},
    {'name': 'setting-off', 'settings': {'enable_ovpn_wait': 0}, 'ev': {}},
    {'name': 'cli', 'confirm': False, 'ev': {}},
    {'name': 'wg-answers', 'live': ['s3'], 'ev': {}},
]


def run_py(conf, ram, case):
    lines, kinds, order, restores, seen = [], [], [], [], []
    app = ov_main.App(conf, ram, out=lines.append)
    app.settings.update(case.get('settings') or {})
    app.confirm_daemon = case.get('confirm', True)
    clk = [1000.0]
    nsleep = [0]
    app.ctx.clock = lambda: clk[0]
    app.ctx.boot_id = lambda: 'b1'
    logins = []

    def login():
        logins.append(clk[0])
        ov_exec.write_json(app.p('ovpn-logins.json'), ov_ovpn.logins_file(list(logins), 'b1', clk[0], {}), sync=False)

    def sleep(s):
        nsleep[0] += 1
        clk[0] += s
        if nsleep[0] == 1:
            en = ov_exec.read_json(app.r('enable.json'))
            seen.append([en.get('code'), en.get('ovpn'), en.get('wait'), en.get('hosts'), app.mode()])
        for a in case['ev'].get(str(nsleep[0]), []):
            if a == 'login':
                login()
            elif a == 'egress':
                ov_exec.write_json(app.r('egress.json'), {'v': 1, 'up': clk[0], 'devs': [{'dev': 'ovo1', 'tunnel': 'v1', 'role': 'pair',
                                                                                          'ok': clk[0]}]}, sync=False)
            elif a == 'off':
                app.set_mode('restoring')
                ov_exec.write_json(app.r('enable.json'), {'code': C('OWN-ENABLE-CANCELLED'), 't': 1}, sync=False)
            elif a == 'returned':
                app.set_mode('restoring')
    app.ctx.sleep = sleep
    app.mode_allowed = lambda: {'ok': True}
    app.gate = lambda boot=False: {'ok': True, 'reasons': []}
    app.model = lambda: ov_exec.read_json(app.p('model.json'))
    app.gl_backup_read = lambda why=None: None
    app.gl_backup = lambda: {}
    app.gl_backup_write = lambda b: True
    app.records_stale = app.gl_before_write = app.boot_notes = app.wan_mtu_read = app.walk_clear = lambda *a: None
    app.gl_backup_retire = lambda *a: order.append('retire')
    app.stale_devs_drop = lambda m: []
    app.lanes_sync = lambda m, force=False: None
    app.dns_ensure = lambda m, lanes=None: None
    app.want = lambda m, only=None: {'links': [], 'peers': [], 'routes': [], 'rules': [], 'owned': [], 'lanes': [],
                                     'pair': next(c['active'] for c in m['channels'] if c['role'] == 'pair')}

    def enable_claim(kept):
        app.set_mode('enabling')
        return None
    app.enable_claim = enable_claim

    def converge(m, desired, kind='apply', fail_closed=True, async_devs=None, hs=None):
        kinds.append([kind, fail_closed is not False, desired.get('pair')])
        if kind != 'boot-pair':
            return {'phase': 'COMMITTED', 'waited': []}
        clk[0] += 12
        c = next(x for x in m['channels'] if x['role'] == 'pair')
        t = next(x for x in m['tunnels'] if x['id'] == c['active'])
        if t['active'] in (case.get('live') or []):
            return {'phase': 'COMMITTED', 'waited': [[t['dev'], 3, True]]}
        return {'phase': 'ROLLED-BACK', 'waited': [[t['dev'], hs, False]]}
    app.converge = converge
    app.gl_ovpn_read = lambda b: order.append('gl_ovpn_read') or None
    app.gl_cool_write = lambda glo: order.append('gl_cool_write')
    app._full = lambda b, take=False: b

    def daemon_start():
        order.append('daemon_start:' + app.mode())
        if case.get('start_login'):
            login()
        return True, None
    app.daemon_start = daemon_start
    app.lock = lambda wait=None: order.append('lock') or True
    app.unlock = lambda force=False: order.append('unlock')

    def restore(reason):
        restores.append(reason)
        app.set_mode('off')
        return C('OWN-RESTORED')
    app.restore = restore

    def apply(ctx, plan, *a, **k):
        order.append('gl-off:' + app.mode())
        return {'phase': 'COMMITTED', 'code': None}
    app.save_model(enable_model())
    with mock.patch.object(ov_main.ov_exec, 'apply', apply), mock.patch.object(ov_main.ov_plan, 'gl_off_steps', lambda b: {'steps': []}), \
            mock.patch.object(ov_main.ov_plan, 'gl_full', lambda b: False), mock.patch.object(ov_main.ov_plan, 'gl_taken', lambda b: []):
        code = app.cmd_enable()
    m = ov_exec.read_json(app.p('model.json'))
    return {'code': code, 'kinds': kinds, 'order': order, 'restores': restores, 'seen': seen, 'mode': app.mode(),
            'active': next(c['active'] for c in m['channels'] if c['role'] == 'pair'),
            'said': [[l.split(' ')[0], fields(l)] for l in lines
                     if l.split(' ')[0] in (C('OWN-ENABLE-OVPN'), C('OWN-ENABLE-ABORTED'), C('OWN-ENABLED'))],
            'ov': len(app._ov), 'clock': clk[0]}


def run_lua(conf, ram, case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_enable102.lua'), str(LIBLUA)],
                       input=json.dumps({'op': 'enable', 'conf': conf, 'ram': ram, 'case': case, 'model': enable_model()}),
                       capture_output=True, text=True, encoding='utf-8', timeout=120, env=dict(os.environ, OV_MAIN_LIB='1'))
    if r.returncode != 0 or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-2000:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


def dirs():
    d = tempfile.mkdtemp()
    conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
    os.makedirs(conf)
    os.makedirs(ram)
    return d, conf, ram


def run_all(fn):
    out = {}
    for c in CASES:
        d, conf, ram = dirs()
        try:
            out[c['name']] = fn(conf, ram, copy.deepcopy(c))
        finally:
            shutil.rmtree(d, True)
    return out


PY = run_all(run_py)
WG = 't1:s1,t1:s2,t1:s3,t1:s7'


def said(r, code):
    return [f for c, f in r['said'] if c == code]


class EnableTriesOpenVPN(unittest.TestCase):
    maxDiff = None

    def test_wg_silent_ovpn_carries_mode_on(self):
        r = PY['ovpn-carries']
        self.assertEqual(r['code'], C('OWN-ENABLED'))
        self.assertEqual(r['mode'], 'on')
        self.assertEqual(r['active'], 'v1')  # the pair stays on the OpenVPN member; WireGuard is walked in the background by the daemon
        self.assertEqual(r['restores'], [])
        on = said(r, C('OWN-ENABLED'))[0]
        self.assertEqual((on['ovpn'], on['carrier'], on['ovpn_tried']), ('true', 'v1', '1'))
        self.assertEqual(said(r, C('OWN-ENABLE-OVPN'))[0], {'wg_tried': WG, 'ovpn': 'v1', 'wait': '300', 'hosts': '4'})
        # the page sees VPN-OWN-374 during the wait (the mode is on, the daemon carries the walk)
        self.assertEqual(r['seen'], [[C('OWN-ENABLE-OVPN'), 'v1', 300, 4, 'on']])

    def test_the_kill_switch_holds_and_the_hand_off_is_the_normal_one(self):
        for name in ('ovpn-carries', 'hosts-spent', 'timeout'):
            r = PY[name]
            with self.subTest(case=name):
                # bring_up: our kill switch, the WireGuard walk (all silent), then the full state with the pair on OpenVPN (blackholed until
                # the daemon's OpenVPN carries); never a plan without the kill switch (no enable-abort, no fail_closed=False)
                self.assertEqual([k[0] for k in r['kinds']], ['killswitch'] + ['boot-pair'] * 4 + ['enable-ovpn'])
                self.assertTrue(all(k[1] for k in r['kinds']))
                self.assertEqual(r['kinds'][-1][2], 'v1')
                # GL's OpenVPN hosts read before its clients stop, GL off while the mode is still enabling, the cool-down record for the
                # executor, then the daemon (mode on), then the wait without the lock
                self.assertEqual(r['order'][:5], ['gl_ovpn_read', 'gl-off:enabling', 'gl_cool_write', 'daemon_start:on', 'unlock'])
                self.assertEqual(r['ov'], 0)  # the enable never runs the OpenVPN executor itself (the account pace stays with the daemon)
                self.assertNotIn('retire', r['order'])

    def test_all_silent_back_to_gl_with_366(self):
        r = PY['hosts-spent']
        self.assertEqual(r['code'], C('OWN-ENABLE-ABORTED'))
        self.assertEqual(r['restores'], ['enable-ovpn-failed'])  # the usual return to GL (hold / re-raise rules inside restore)
        self.assertEqual(r['order'][-2:], ['unlock', 'lock'])
        self.assertEqual(r['active'], 't1')  # the next enable starts with the WireGuard walk again
        f = said(r, C('OWN-ENABLE-ABORTED'))[0]
        self.assertEqual({k: f[k] for k in ('wg_tried', 'ovpn', 'ovpn_tried', 'why', 'end', 'mode')},
                         {'wg_tried': WG, 'ovpn': 'v1', 'ovpn_tried': '4', 'why': 'ovpn', 'end': 'hosts', 'mode': 'off'})
        self.assertGreaterEqual(int(f['seconds']), 48 + 60 + S.val('ovpn_connect_wait'))
        self.assertEqual(ov_main.App.notice_kind(C('OWN-ENABLE-ABORTED'), list(f.items()))[0], 'enable-failed')  # Telegram

    def test_the_login_limit_and_the_window(self):
        h2 = said(PY['hosts-2'], C('OWN-ENABLE-ABORTED'))[0]
        self.assertEqual((h2['ovpn_tried'], h2['end']), ('2', 'hosts'))
        ft = said(PY['first-tick-login'], C('OWN-ENABLE-ABORTED'))[0]
        self.assertEqual((ft['ovpn_tried'], ft['end']), ('2', 'hosts'))  # the login of the first daemon tick counts
        self.assertLess(PY['hosts-2']['clock'], PY['hosts-spent']['clock'])
        t = PY['timeout']
        f = said(t, C('OWN-ENABLE-ABORTED'))[0]
        self.assertEqual((f['end'], f['ovpn_tried'], t['restores']), ('timeout', '1', ['enable-ovpn-failed']))
        self.assertGreaterEqual(t['clock'] - 1048, 300)
        self.assertLess(t['clock'] - 1048, 300 + 2 * ov_main.App.ENABLE_OVPN_STEP)

    def test_the_owner_off_and_the_module_return_during_the_wait(self):
        o = PY['owner-off']
        self.assertEqual((o['code'], o['restores'], said(o, C('OWN-ENABLE-ABORTED'))), (C('OWN-ENABLE-CANCELLED'), [], []))
        r = PY['returned']
        self.assertEqual(r['restores'], [])
        self.assertEqual(said(r, C('OWN-ENABLE-ABORTED'))[0]['end'], 'returned')

    def test_no_ovpn_try_keeps_the_old_answer(self):
        for name in ('setting-off', 'cli'):
            r = PY[name]
            with self.subTest(case=name):
                self.assertEqual(r['code'], C('OWN-JOURNAL-ROLLED-BACK'))
                self.assertEqual(r['mode'], 'off')
                self.assertEqual([k[0] for k in r['kinds']][-1], 'enable-abort')
                self.assertNotIn('gl-off:enabling', r['order'])  # GL never touched
                f = said(r, C('OWN-ENABLE-ABORTED'))[0]
                self.assertEqual((f['wg_tried'], f['ovpn'], f['ovpn_tried'], f['why']), (WG, 'v1', '0', 'silent'))
                self.assertEqual(said(r, C('OWN-ENABLE-OVPN')), [])

    def test_a_wireguard_answer_needs_no_ovpn(self):
        r = PY['wg-answers']
        self.assertEqual((r['code'], r['active'], said(r, C('OWN-ENABLE-OVPN'))), (C('OWN-ENABLED'), 't1', []))
        self.assertEqual([k[0] for k in r['kinds']], ['killswitch', 'boot-pair', 'boot-pair', 'boot-pair', 'boot-all'])

    def test_settings_and_rules(self):
        self.assertEqual((S.val('enable_ovpn_wait'), S.val('enable_ovpn_hosts')), (300, 4))
        self.assertEqual(ov_main.SETTINGS['enable_ovpn_wait'], 300)
        self.assertEqual(C('OWN-ENABLE-OVPN'), 'VPN-OWN-374')
        self.assertEqual(ov_codes.CODES['VPN-OWN-374']['class'], 'info')
        self.assertIn('VPN снова ведёт GL. Обычно это значит, что ни один сервер не ответил', ov_codes.CODES['VPN-OWN-366']['ru'])  # a13-149 texts
        self.assertIn('GL runs VPN again. Usually it means that no server answered', ov_codes.CODES['VPN-OWN-366']['en'])

    def test_a_lost_worker_of_the_try_is_seen(self):
        d, conf, ram = dirs()
        try:
            app = ov_main.App(conf, ram, out=lambda l: None)
            app.worker_alive = lambda pid: False
            self.assertEqual(app.enable_lost({'code': C('OWN-ENABLE-OVPN'), 't': 1}, {'id': 'x', 't': 0, 'pid': 5})[0], 'dead')
        finally:
            shutil.rmtree(d, True)

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_alike(self):
        lua = run_all(run_lua)
        for c in CASES:
            p, l = PY[c['name']], lua[c['name']]
            with self.subTest(case=c['name']):
                for k in ('code', 'mode', 'active', 'restores', 'order', 'seen', 'ov'):
                    self.assertEqual(norm(l[k]), norm(p[k]), k)
                self.assertEqual(l['kinds'], p['kinds'])
                self.assertEqual(norm(l['said']), norm(p['said']))
                self.assertEqual(l['clock'], p['clock'])


# ---- 2: the kick after the owner's server change --------------------------------------------------------------------------------------
def kick_model():
    m = enable_model()
    next(c for c in m['channels'] if c['role'] == 'pair')['active'] = 'v1'  # OpenVPN carries the pair: t1 carries nothing
    return m


KICKS = [['t1', 's2', 'COMMITTED'], ['t1', 's3', 'ROLLED-BACK'], ['t2', 's5', 'COMMITTED']]


def kick_py(conf, ram):
    out = []
    for tid, sid, phase in KICKS:
        lines, runs = [], []
        app = ov_main.App(conf, ram, out=lines.append)
        app.set_mode('on')
        app.save_model(kick_model())
        app.want = lambda m, only=None: {}
        app.converge = lambda m, d, kind='apply', fail_closed=True, async_devs=None, hs=None, ph=phase: {'phase': ph, 'waited': [],
                                                                                                         'code': C('OWN-PLAN-READY')}
        app.proof_outcome = lambda *a: None
        app.ctx.run = lambda argv, *a, **k: runs.append(argv) or (0, '', '')
        app.cmd_server(tid, sid)
        out.append({'kicks': [fields(l) for l in lines if l.startswith(C('OWN-WG-KICK'))],
                    'runs': [r for r in runs if r[:2] == ['sh', '-c']]})
    return out


class ServerChangeKick(unittest.TestCase):
    maxDiff = None

    def run_py(self):
        d, conf, ram = dirs()
        try:
            return kick_py(conf, ram)
        finally:
            shutil.rmtree(d, True)

    def test_the_owner_change_of_a_member_that_does_not_carry_is_kicked(self):
        r = self.run_py()
        self.assertEqual(r[0]['kicks'], [{'tunnel': 't1', 'server': 's2', 'dev': 'ovw1', 'rc': '0'}])
        self.assertEqual(r[0]['runs'][0][:3], ['sh', '-c', ov_plan.WG_KICK_SH])
        self.assertEqual(r[1]['kicks'], [])  # rolled back: no new peer
        self.assertEqual(r[2]['kicks'], [])  # the lane's carrier: its change waited for the handshake already

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_alike(self):
        py = self.run_py()
        d, conf, ram = dirs()
        try:
            r = subprocess.run([LUA, str(HERE / 'ov_driver_enable102.lua'), str(LIBLUA)],
                               input=json.dumps({'op': 'kick', 'conf': conf, 'ram': ram, 'kicks': KICKS, 'model': kick_model()}),
                               capture_output=True, text=True, encoding='utf-8', timeout=60, env=dict(os.environ, OV_MAIN_LIB='1'))
        finally:
            shutil.rmtree(d, True)
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        self.assertEqual(norm(json.loads(r.stdout.strip().splitlines()[-1])), norm(py))


if __name__ == '__main__':
    unittest.main()
