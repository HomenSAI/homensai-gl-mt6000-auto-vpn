# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, owner decision 25.11 08:30: the OpenVPN login pace - at most 6 account logins per 10 minutes (rule ovpn_login_pace,
VPN-OWN-174). NordVPN refused the 8th login within ~11 min on the stand (24.11 s4) even with the right password; the module now waits
instead. The rule is exempt from the golden rule (a provider refusal is never walked through) and switchable (stops.rules / master).
Python is the reference; the Lua twin must answer alike."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
import ov_codes  # noqa: E402
import ov_ovpn  # noqa: E402
import ov_stops  # noqa: E402

LUA = shutil.which('lua5.1')
C = ov_codes.code

# (now, host, cfg) probes after logins at t = 0, 60, ..., 300 (six logins)
LOGINS = [0, 60, 120, 180, 240, 300]
PROBES = [(330, 'h7', {}), (599, 'h7', {}), (600, 'h7', {}), (660, 'h7', {}),
          (330, 'h7', {'stops': {'master': 'off'}}), (420, 'h7', {'stops': {'rules': {'ovpn_login_pace': False}}})]  # a12-82: 420 = past the login gap


def py_run():
    st = {}
    for t in LOGINS:
        st = ov_ovpn.started(st, t)
    out = []
    for now, host, cfg in PROBES:
        ok, code, at = ov_ovpn.may_try(st, host, now, cfg, {'ev': []})
        out.append([ok, code, at])
    return out


LUA_SCRIPT = r'''
package.path=arg[1]..'/?.lua;'..package.path
local O=require('ov_ovpn')
local json=require('cjson')
local st={}
for _,t in ipairs(json.decode(arg[2])) do st=O.started(st,t) end
local out={}
for _,p in ipairs(json.decode(arg[3])) do
  local ok,code,at=O.may_try(st,p[2],p[1],p[3],{ev={}})
  out[#out+1]={ok,code or json.null,at or json.null}
end
io.write(json.encode(out))
'''


class LoginPace(unittest.TestCase):
    def test_the_seventh_login_waits_for_the_window(self):
        out = py_run()
        self.assertEqual(out[0], [False, C('OWN-OVPN-LOGIN-PACE'), 600])  # 6 logins in 10 min: the 7th waits until the 1st is 10 min old
        self.assertEqual(out[1][:2], [False, C('OWN-OVPN-LOGIN-PACE')])
        self.assertEqual(out[2], [True, None, None])  # the first login left the window
        self.assertEqual(out[3], [True, None, None])

    def test_switched_off_never_waits(self):
        out = py_run()
        self.assertEqual(out[4], [True, None, None])  # stops.master = off
        self.assertEqual(out[5], [True, None, None])  # the rule alone off

    def test_the_rule_is_in_the_table_exempt_and_switchable(self):
        r = ov_stops.rule('ovpn_login_pace')
        self.assertEqual((r['value'], r['switchable'], r['golden_exempt'], r['code']), (6, True, True, 'OWN-OVPN-LOGIN-PACE'))
        self.assertEqual(C('OWN-OVPN-LOGIN-PACE'), 'VPN-OWN-174')

    def test_an_untried_host_still_waits(self):
        st = {}
        for t in LOGINS:
            st = ov_ovpn.started(st, t)
        self.assertFalse(ov_ovpn.tried(st, 'never-seen', 330))
        self.assertEqual(ov_ovpn.may_try(st, 'never-seen', 330, {}, {'ev': []})[1], C('OWN-OVPN-LOGIN-PACE'))  # exempt from the golden rule

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin_alike(self):
        r = subprocess.run([LUA, '-', str(LIBLUA), json.dumps(LOGINS), json.dumps([list(p) for p in PROBES])], input=LUA_SCRIPT,
                           capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertEqual(json.loads(r.stdout), py_run())


# Fable a1279 H3: one list per ACCOUNT (the pair's v1 and a lane's v2 share it) that survives a daemon restart
STEPS = [{'now': 1000 + 60 * i, 'login': True, 'tid': 'v1' if i % 2 else 'v2'} for i in range(5)] + [
    {'now': 1300, 'login': True, 'tid': 'v1', 'restart': True},   # the 6th login after a daemon restart
    {'now': 1330, 'login': False, 'tid': 'v2'},                   # the other member: the account is at 6/10 min
    {'now': 1601, 'login': False, 'tid': 'v2', 'restart': True}]  # the first login left the window


def app_steps_py(conf, ram):
    import ov_main
    app, out = None, []
    for s in STEPS:
        if app is None or s.get('restart'):
            app = ov_main.App(conf, ram, out=lambda l: None)
        t = type('T', (), {})()
        t.st = {}
        app._ovlogins_in(t, s['now'])
        if s['login']:
            t.st = ov_ovpn.started(t.st, s['now'])
        app._ovlogins_out(t, s['now'])
        ok, code, _ = ov_ovpn.may_try(t.st, 'hx', s['now'], {}, {'ev': []})
        out.append([len(t.st['logins']), ok, code])
    return out


class AccountLogins(unittest.TestCase):
    def run_twin(self, twin):
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
            os.makedirs(conf)
            os.makedirs(ram)
            if twin == 'py':
                return app_steps_py(conf, ram)
            r = subprocess.run([LUA, str(HERE / 'ov_driver_indep.lua'), str(LIBLUA), '-'], capture_output=True, text=True,
                               encoding='utf-8', input=json.dumps({'conf': conf, 'ram': ram, 'root': '', 'uci': {}, 'op': 'ovlogins',
                                                                    'steps': STEPS}), env=dict(os.environ, OV_MAIN_LIB='1'), timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr[-1500:])
            return json.loads(r.stdout)

    def action_twin(self, twin):
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
            os.makedirs(conf)
            os.makedirs(ram)
            if twin == 'lua':
                r = subprocess.run([LUA, str(HERE / 'ov_driver_indep.lua'), str(LIBLUA), '-'], capture_output=True, text=True,
                                   encoding='utf-8', input=json.dumps({'conf': conf, 'ram': ram, 'root': '', 'uci': {}, 'op': 'ovaction'}),
                                   env=dict(os.environ, OV_MAIN_LIB='1'), timeout=60)
                self.assertEqual(r.returncode, 0, r.stderr[-1500:])
                return json.loads(r.stdout)
            import ov_main

            class T:
                st = {}

                def switch(self, now, wait=False, want=None):  # a12-111 probeguard: ov_main passes want
                    self.st = ov_ovpn.started(self.st, now)
                    return {'pending': True, 'gen': 1}
                restart = switch
            app, t = ov_main.App(conf, ram, out=lambda l: None), T()
            app._ov = {'v1': t}
            app.ovpn_action({'do': 'server', 'tunnel': 'v1', 'code': 'VPN-OWN-012'}, {}, 1000, {})
            app.ovpn_action({'do': 'restart', 'tunnel': 'v1', 'code': 'VPN-OWN-065'}, {}, 1100, {})
            app._ovlogins_in(t, 1200)  # the next tick
            t2 = T()
            ov_main.App(conf, ram, out=lambda l: None)._ovlogins_in(t2, 1200)  # a daemon restart
            return [len(t.st['logins']), len(t2.st['logins'])]

    def leave_twin(self, twin):
        """merge a12-81: the owner's leave (ov_ctl.decide_leave -> ovpn_action with leave=True, Tunnel.switch blame=False) runs inside the
        account's login list like every controller rotation (F79-5 not lost by the merge) -> [logins now, after a daemon restart, blames]."""
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
            os.makedirs(conf)
            os.makedirs(ram)
            if twin == 'lua':
                r = subprocess.run([LUA, str(HERE / 'ov_driver_indep.lua'), str(LIBLUA), '-'], capture_output=True, text=True,
                                   encoding='utf-8', input=json.dumps({'conf': conf, 'ram': ram, 'root': '', 'uci': {}, 'op': 'ovleave'}),
                                   env=dict(os.environ, OV_MAIN_LIB='1'), timeout=60)
                self.assertEqual(r.returncode, 0, r.stderr[-1500:])
                return json.loads(r.stdout)
            import ov_main

            class T:
                st = {}
                blames = []

                def switch(self, now, wait=False, blame=True, want=None):  # a12-111 probeguard
                    self.blames = self.blames + [blame]
                    self.st = ov_ovpn.started(self.st, now)
                    return {'pending': True, 'gen': 1}

                def restart(self, now, wait=False):
                    raise AssertionError('a leave is never a restart')
            app, t = ov_main.App(conf, ram, out=lambda l: None), T()
            app._ov = {'v1': t}
            app.ovpn_action({'do': 'server', 'tunnel': 'v1', 'code': 'VPN-OWN-012', 'leave': True, 'server': None}, {}, 1000, {})
            app.ovpn_action({'do': 'server', 'tunnel': 'v1', 'code': 'VPN-OWN-012'}, {}, 1100, {})
            app._ovlogins_in(t, 1200)  # the next tick
            t2 = T()
            ov_main.App(conf, ram, out=lambda l: None)._ovlogins_in(t2, 1200)  # a daemon restart
            return [len(t.st['logins']), len(t2.st['logins']), t.blames]

    def test_an_owner_leave_is_counted(self):
        self.assertEqual(self.leave_twin('py'), [2, 2, [False, True]])

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_an_owner_leave_is_counted_lua(self):
        self.assertEqual(self.leave_twin('lua'), [2, 2, [False, True]])

    def test_a_controller_rotation_is_counted(self):
        self.assertEqual(self.action_twin('py'), [2, 2])  # F79-5 (stand 25.11)

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_a_controller_rotation_is_counted_lua(self):
        self.assertEqual(self.action_twin('lua'), [2, 2])

    def test_shared_and_persisted(self):
        out = self.run_twin('py')
        self.assertEqual([o[0] for o in out], [1, 2, 3, 4, 5, 6, 6, 5])  # the members add to one list; the restart keeps it
        self.assertEqual(out[6][1:], [False, C('OWN-OVPN-LOGIN-PACE')])  # the other member waits: 6 account logins in 10 min
        self.assertEqual(out[7][1:], [True, None])

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin_alike(self):
        self.assertEqual(self.run_twin('lua'), self.run_twin('py'))


class WaitSaidOnce(unittest.TestCase):
    """a12-96 (stand -93 27.11): a member whose login waits for the account's gap was said `VPN-OWN-065 live=wait` on EVERY tick (346 of 1090
    events.log lines; the rotation pushed the test evidence out). Now the wait is said once - again when the wait code / retry_at changes or
    after an attempt. Python is the reference; the Lua twin must say alike."""
    RESULTS = [{'wait': True, 'code': 'VPN-OWN-243', 'retry_at': 500}] * 3 + [{'wait': True, 'code': 'VPN-OWN-243', 'retry_at': 600},
                                                                              {'pending': True, 'gen': 1}, {'wait': True, 'code': 'VPN-OWN-243', 'retry_at': 600}]
    WANT = [['VPN-OWN-065', 'wait', 500], ['VPN-OWN-065', 'wait', 600], ['VPN-OWN-065', 'pending', None], ['VPN-OWN-065', 'wait', 600]]

    def said(self, twin):
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
            os.makedirs(conf)
            os.makedirs(ram)
            if twin == 'lua':
                r = subprocess.run([LUA, str(HERE / 'ov_driver_indep.lua'), str(LIBLUA), '-'], capture_output=True, text=True,
                                   encoding='utf-8', input=json.dumps({'conf': conf, 'ram': ram, 'root': '', 'uci': {}, 'op': 'ovwait'}),
                                   env=dict(os.environ, OV_MAIN_LIB='1'), timeout=60)
                self.assertEqual(r.returncode, 0, r.stderr[-1500:])
                return json.loads(r.stdout)
            import ov_main
            res = iter(self.RESULTS)

            class T:
                st = {}

                def switch(self, now, wait=False, want=None):  # a12-111 probeguard: ov_main passes want
                    return dict(next(res))
                restart = switch
            app, out = ov_main.App(conf, ram, out=lambda l: None), []
            app._ov = {'v1': T()}
            app.say = lambda code, f: out.append([code, str(dict(f).get('live')), dict(f).get('retry_at')])
            for k in range(len(self.RESULTS)):
                app.ovpn_action({'do': 'restart', 'tunnel': 'v1', 'code': 'VPN-OWN-065'}, {}, 1001 + k, {})
            return out

    def test_wait_said_once(self):
        self.assertEqual(self.said('py'), self.WANT)

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin_alike(self):
        self.assertEqual(self.said('lua'), self.said('py'))


if __name__ == '__main__':
    unittest.main()
