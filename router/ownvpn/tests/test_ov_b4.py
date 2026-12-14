# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, stage Б part 4: the owner's setting command `mode confirm <warning version>` / `mode off` (RPC
`ownvpn`), both twins.

- confirm needs the CURRENT ov_mode.WARNING_VERSION: any other value (old, newer, not a number, missing) -> VPN-OWN-130
  and nothing is written; an unreadable settings file is never overwritten by confirm (VPN-OWN-103);
- confirm keeps the other settings keys, writes full_control=true + consent, installs the boot service (133) and does
  NOT enable the mode (mode.json stays off);
- off needs no confirmation, writes full_control=false + consent 0, moves an unreadable file to settings.json.bad,
  removes the service (134); a running mode is handed back to GL first, and when that fails the service stays;
- part 5: confirm installs the NTP hotplug (off removes it); owner 23.11 (stage V part A): the watchdog is NOT a cron line any more
  (GL runs its own crond on /tmp/gl_crontabs, /etc/crontabs is empty): nothing is written to /etc/crontabs/root, a line of an earlier
  build is removed (other lines byte for byte, a file that becomes empty is removed), the watchdog is an instance of the module service
  (not while GL is not back); the separate RPC action 'enable' starts `start` in the background (VPN-OWN-135, under
  --root only <root>/spawned.json), 'restore' gives control back to GL; the key mode events go to the Telegram ring
  <ram>/notices.json, at most one per kind per hour;
- the Lua twin answers the same (skipped without lua5.1 + cjson)."""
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
sys.path.insert(0, str(PKG / 'py'))
import ov_codes  # noqa: E402
import ov_main  # noqa: E402
import ov_mode  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')
V = str(ov_mode.WARNING_VERSION)


class Lab:
    def __init__(self, base):
        self.conf, self.ram, self.root = (os.path.join(base, x) for x in ('conf', 'ram', 'root'))
        os.makedirs(self.conf)
        svc = os.path.join(self.root, 'usr/lib/homensai-ov/service')
        os.makedirs(svc)
        shutil.copy(PKG / 'service' / 'homensai-ov.init', os.path.join(svc, 'homensai-ov.init'))
        shutil.copy(PKG / 'service' / 'homensai-ov-ntp.hotplug', os.path.join(svc, 'homensai-ov-ntp.hotplug'))
        self.dst = os.path.join(self.root, 'etc/init.d/homensai-ov')
        self.cron = os.path.join(self.root, 'etc/crontabs/root')
        self.ntp = os.path.join(self.root, 'etc/hotplug.d/ntp/90-homensai-ov')

    def crontab(self):
        if not os.path.exists(self.cron):
            return None
        with open(self.cron, 'rb') as f:
            return f.read()

    def settings(self):
        p = os.path.join(self.conf, 'settings.json')
        if not os.path.exists(p):
            return None
        with open(p, 'rb') as f:
            return f.read()

    def put(self, name, data):
        with open(os.path.join(self.conf, name), 'w', encoding='utf-8') as f:
            f.write(data if isinstance(data, str) else json.dumps(data))


def run_py(lab, *args):
    lines = []
    app = ov_main.App(lab.conf, lab.ram, out=lines.append)
    app.root = lab.root
    return app.cmd_mode(*args)


def run_lua(lab, *args):
    r = subprocess.run([LUA, str(PKG / 'lua' / 'ov_main.lua'), '--conf', lab.conf, '--ram', lab.ram, '--root', lab.root, 'mode'] + list(args),
                       capture_output=True, text=True, encoding='utf-8')
    out = [x for x in r.stdout.splitlines() if x.startswith('VPN-OWN-')]
    return out[-1].split()[0] if out else 'NO-CODE rc=%d %s' % (r.returncode, r.stderr[-300:])


def rpc_py(lab, method, text):
    app = ov_main.App(lab.conf, lab.ram, out=lambda *_: None)
    app.root = lab.root
    return json.loads(json.dumps(app.rpc(method, text)))


def rpc_lua(lab, method, text):
    r = subprocess.run([LUA, str(PKG / 'lua' / 'ov_main.lua'), '--conf', lab.conf, '--ram', lab.ram, '--root', lab.root,
                        'rpc', method], input=text, capture_output=True, text=True, encoding='utf-8')
    return json.loads(r.stdout)


class Mixin:
    cmd = None
    rpc = None

    def test_rpc_status_fresh_install_is_off(self):
        lab = self.lab()
        for method, text in (('ownvpn', 'not json'), ('ownvpn', '[1]')):  # a95 B-10: a broken body is refused, never the status
            st = self.rpc(lab, method, text)
            self.assertEqual((st['done'], st['code'], st['why']), (False, C('OWN-UNKNOWN-ACTION'), 'parse'), text)
        for method, text in (('ownvpn_status', ''), ('ownvpn', ''), ('ownvpn', '{}')):
            st = self.rpc(lab, method, text)
            f = st['full_control']
            self.assertEqual((st['mode'], f['setting'], f['consent'], f['allowed'], f['code']),
                             ('off', False, 0, False, C('OWN-MODE-NOT-ALLOWED')), (method, text))
            self.assertEqual(f['warning_version'], ov_mode.WARNING_VERSION)
        self.assertIsNone(lab.settings())  # reading never writes

    def test_rpc_write(self):
        lab = self.lab()
        for req in ({'action': 'confirm'}, {'action': 'confirm', 'version': 0}, {'action': 'confirm', 'version': '1'},
                    {'action': 'confirm', 'version': True}, {'action': 'confirm', 'version': ov_mode.WARNING_VERSION + 1}):
            a = self.rpc(lab, 'ownvpn', json.dumps(req))
            self.assertEqual((a['done'], a['code']), (False, C('OWN-CONSENT-MISSING')), req)
            self.assertFalse(a['status']['full_control']['setting'])
        self.assertIsNone(lab.settings())
        a = self.rpc(lab, 'ownvpn', json.dumps({'action': 'confirm', 'version': ov_mode.WARNING_VERSION}))
        self.assertEqual((a['done'], a['code']), (True, C('OWN-MODE-CONFIRMED')))
        f = a['status']['full_control']
        self.assertEqual((f['setting'], f['consent'], f['allowed']), (True, ov_mode.WARNING_VERSION, True))
        self.assertEqual(a['status']['mode'], 'off')  # confirmed, but the mode is not enabled by the setting
        a = self.rpc(lab, 'ownvpn', json.dumps({'action': 'off', 'version': 0}))
        self.assertEqual((a['done'], a['code']), (True, C('OWN-MODE-OFF-SAVED')))
        self.assertFalse(a['status']['full_control']['setting'])
        a = self.rpc(lab, 'ownvpn', json.dumps({'action': 'enable', 'version': 1}))  # the setting is off again
        self.assertEqual((a['done'], a['code']), (False, C('OWN-MODE-NOT-ALLOWED')))
        self.assertFalse(os.path.exists(os.path.join(lab.root, 'spawned.json')))
        a = self.rpc(lab, 'ownvpn', json.dumps({'action': 'bogus'}))
        self.assertEqual((a['done'], a['code']), (False, C('OWN-UNKNOWN-ACTION')))  # a95 B-10: an unknown action is said as such

    def test_rpc_enable_two_steps(self):
        """Part 5 (coordinator 22.11): confirm never enables; the separate «enable» starts `start` in the background
        (here: only <root>/spawned.json), answers VPN-OWN-135, status.enable carries it; a mode already on is not
        started twice (015); «give back to GL» with the mode off = 015, with the mode on = restore 'owner'."""
        lab = self.lab()
        a = self.rpc(lab, 'ownvpn', json.dumps({'action': 'enable'}))  # not confirmed yet
        self.assertEqual((a['done'], a['code']), (False, C('OWN-MODE-NOT-ALLOWED')))
        a = self.rpc(lab, 'ownvpn', json.dumps({'action': 'confirm', 'version': ov_mode.WARNING_VERSION}))
        self.assertEqual(a['status']['mode'], 'off')
        self.assertFalse(os.path.exists(os.path.join(lab.root, 'spawned.json')))  # confirm starts nothing
        a = self.rpc(lab, 'ownvpn', json.dumps({'action': 'enable'}))
        self.assertEqual((a['done'], a['code']), (True, C('OWN-ENABLE-STARTED')))
        self.assertEqual(a['status']['enable']['code'], C('OWN-ENABLE-STARTED'))
        with open(os.path.join(lab.root, 'spawned.json')) as f:
            argv = json.load(f)
        self.assertEqual(argv[-6:-1], ['--conf', lab.conf, '--ram', lab.ram, 'start'])  # + the reservation id (Codex H5)
        # a12-86: the press is still pending (its reservation): «give back to GL» with the mode off cancels it (312, status.enable)
        a = self.rpc(lab, 'ownvpn', json.dumps({'action': 'restore'}))  # mode still off
        self.assertEqual((a['done'], a['code'], a['status']['enable']['code']), (True, C('OWN-ENABLE-CANCELLED'), C('OWN-ENABLE-CANCELLED')))
        a = self.rpc(lab, 'ownvpn', json.dumps({'action': 'restore'}))  # nothing pending any more: 015
        self.assertEqual((a['done'], a['code']), (False, C('OWN-PLAN-NOOP')))
        lab.put('mode.json', {'mode': 'on'})
        a = self.rpc(lab, 'ownvpn', json.dumps({'action': 'enable'}))
        self.assertEqual((a['done'], a['code']), (False, C('OWN-PLAN-NOOP')))
        # A81-08: no GL copy here, the mode runs: the owner's button is never only an error - the emergency return starts
        a = self.rpc(lab, 'ownvpn', json.dumps({'action': 'restore'}))
        self.assertEqual((a['done'], a['code']), (True, C('OWN-RESTORE-STARTED')))
        self.assertTrue(a['status']['full_control']['setting'])  # «give back» keeps the confirmation

    def test_confirm_installs_ntp_and_never_writes_cron(self):
        # the baseline of the MT3000: no /etc/crontabs/root at all; GL's crond reads /tmp/gl_crontabs
        lab = self.lab()
        self.assertEqual(self.cmd(lab, 'confirm', V), C('OWN-MODE-CONFIRMED'))
        self.assertFalse(os.path.exists(lab.cron), 'no crontab file is created')
        self.assertTrue(os.path.exists(lab.ntp))
        self.assertEqual(self.cmd(lab, 'confirm', V), C('OWN-MODE-CONFIRMED'))
        self.assertFalse(os.path.exists(lab.cron))
        self.assertEqual(self.cmd(lab, 'off'), C('OWN-MODE-OFF-SAVED'))
        self.assertFalse(os.path.exists(lab.cron))
        self.assertFalse(os.path.exists(lab.ntp))
        self.assertFalse(os.path.exists(lab.dst))

    def test_a_cron_line_of_an_earlier_build_is_removed_and_nothing_else(self):
        lab = self.lab()
        os.makedirs(os.path.dirname(lab.cron))
        with open(lab.cron, 'wb') as f:
            f.write(b'0 4 * * * /usr/bin/other-job\n* * * * * x # homensai-ov-watchdog\n')
        self.assertEqual(self.cmd(lab, 'confirm', V), C('OWN-MODE-CONFIRMED'))
        self.assertEqual(lab.crontab(), b'0 4 * * * /usr/bin/other-job\n')       # only ours is gone, byte for byte
        os.remove(lab.cron)
        with open(lab.cron, 'wb') as f:
            f.write(b'* * * * * x # homensai-ov-watchdog\n')
        self.assertEqual(self.cmd(lab, 'confirm', V), C('OWN-MODE-CONFIRMED'))
        self.assertFalse(os.path.exists(lab.cron), 'a file that held only our line goes away: the baseline is no file')

    def test_off_while_running_keeps_the_service(self):
        lab = self.lab()
        self.assertEqual(self.cmd(lab, 'confirm', V), C('OWN-MODE-CONFIRMED'))
        lab.put('mode.json', {'mode': 'on'})
        self.assertEqual(self.cmd(lab, 'off'), C('OWN-RETURN-NEEDS-OWNER'))  # A81-08: no copy - never a blind return
        self.assertTrue(os.path.exists(lab.dst))  # GL is not back: the service (and its watchdog instance) stays
        self.assertTrue(os.path.exists(lab.ntp))

    def lab(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        return Lab(d.name)

    def test_confirm_needs_current_version(self):
        lab = self.lab()
        for bad in [(), ('confirm',), ('confirm', '0'), ('confirm', str(ov_mode.WARNING_VERSION + 1)), ('confirm', 'x1'),
                    ('confirm', '-1'), ('on', V)]:
            self.assertEqual(self.cmd(lab, *bad), C('OWN-CONSENT-MISSING'), bad)
        self.assertIsNone(lab.settings())
        self.assertFalse(os.path.exists(lab.dst))

    def test_confirm_writes_and_installs_but_does_not_enable(self):
        lab = self.lab()
        lab.put('settings.json', {'dns': 'gl', 'full_control_consent': 0})
        self.assertEqual(self.cmd(lab, 'confirm', V), C('OWN-MODE-CONFIRMED'))
        s = json.loads(lab.settings())
        self.assertEqual(s, {'dns': 'gl', 'full_control': True, 'full_control_consent': ov_mode.WARNING_VERSION})
        self.assertTrue(os.path.exists(lab.dst))
        self.assertFalse(os.path.exists(os.path.join(lab.conf, 'mode.json')))  # the mode is NOT enabled
        a = ov_main.App(lab.conf, lab.ram, out=lambda *_: None).mode_allowed()
        self.assertTrue(a['ok'])

    def test_confirm_never_overwrites_unreadable_settings(self):
        lab = self.lab()
        lab.put('settings.json', '{broken')
        self.assertEqual(self.cmd(lab, 'confirm', V), C('OWN-SETTINGS-UNREADABLE'))
        self.assertEqual(lab.settings(), b'{broken')
        self.assertFalse(os.path.exists(lab.dst))

    def test_off_saves_and_removes_service(self):
        lab = self.lab()
        self.assertEqual(self.cmd(lab, 'confirm', V), C('OWN-MODE-CONFIRMED'))
        self.assertEqual(self.cmd(lab, 'off'), C('OWN-MODE-OFF-SAVED'))
        self.assertEqual(json.loads(lab.settings()), {'full_control': False, 'full_control_consent': 0})
        self.assertFalse(os.path.exists(lab.dst))
        self.assertEqual(self.cmd(lab, 'off'), C('OWN-MODE-OFF-SAVED'))  # repeated off: same answer

    def test_off_with_unreadable_settings(self):
        lab = self.lab()
        lab.put('settings.json', '[1')
        self.assertEqual(self.cmd(lab, 'off'), C('OWN-MODE-OFF-SAVED'))
        self.assertEqual(json.loads(lab.settings()), {'full_control': False, 'full_control_consent': 0})
        with open(os.path.join(lab.conf, 'settings.json.bad'), 'rb') as f:
            self.assertEqual(f.read(), b'[1')

    def test_off_while_running_returns_gl_first(self):
        lab = self.lab()
        self.assertEqual(self.cmd(lab, 'confirm', V), C('OWN-MODE-CONFIRMED'))
        lab.put('mode.json', {'mode': 'on'})  # no GL copy: the return to GL cannot run -> the service stays
        self.assertEqual(self.cmd(lab, 'off'), C('OWN-RETURN-NEEDS-OWNER'))  # A81-08 (was VPN-OWN-028)
        self.assertTrue(os.path.exists(lab.dst))
        self.assertFalse(json.loads(lab.settings())['full_control'])  # the setting itself is off already


def notices(lab):
    p = os.path.join(lab.ram, 'notices.json')
    if not os.path.exists(p):
        return []
    with open(p) as f:
        return json.load(f)['items']


def say_py(lab, code, fields):
    ov_main.App(lab.conf, lab.ram, out=lambda *_: None).say(code, fields)


def say_lua(lab, code, fields):
    """The Lua twin through its CLI: `restore <reason>` without a GL copy says 107, so the ring is driven by a tiny
    driver that loads ov_main.lua's App via the test hook OV_MAIN_LIB=1 (no main)."""
    drv = ('package.path=%r..";"..package.path; local A=dofile(%r); local app=A.new(%r,%r,function() end); '
           'local f={}; for k,v in string.gmatch(%r,"([^=,]+)=([^,]*)") do f[#f+1]={k,tonumber(v) or v} end; '
           'app:say(%r,f)') % (str(PKG / 'lua') + '/?.lua', str(PKG / 'lua' / 'ov_main.lua'), lab.conf, lab.ram,
                              ','.join('%s=%s' % (k, v) for k, v in fields), code)
    r = subprocess.run([LUA, '-e', drv], capture_output=True, text=True, encoding='utf-8',
                       env=dict(os.environ, OV_MAIN_LIB='1'))
    if r.returncode:
        raise AssertionError(r.stderr[-400:])


class NoticeMixin:
    """Part 5: the key mode events go to the Telegram ring <ram>/notices.json, one per kind per hour."""
    say = None

    def test_notices(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        lab = Lab(d.name)
        self.say(lab, C('OWN-PLAN-NOOP'), [])
        self.assertEqual(notices(lab), [])
        self.say(lab, C('OWN-ENABLED'), [['tunnels', 2]])
        self.say(lab, C('OWN-ENABLED'), [['tunnels', 2]])  # within the hour: not again
        self.say(lab, C('OWN-RESTORED'), [['reason', 'owner']])
        self.say(lab, C('OWN-RESTORED'), [['reason', 'watchdog']])
        self.say(lab, C('OWN-ACCOUNT-SUSPECT'), [['retry_at', 5]])
        self.say(lab, C('OWN-RESTORED'), [['reason', 'tick-gate']])  # second auto-return within the hour
        got = [(x['n'], x['kind'], x['code'], x['key'], x['reason']) for x in notices(lab)]
        self.assertEqual(got, [(1, 'enabled', C('OWN-ENABLED'), 'OWN-ENABLED', ''),
                               (2, 'gl-returned', C('OWN-RESTORED'), 'OWN-RESTORED', 'owner'),
                               (3, 'auto-return', C('OWN-RESTORED'), 'OWN-RESTORED', 'watchdog'),
                               (4, 'account-suspect', C('OWN-ACCOUNT-SUSPECT'), 'OWN-ACCOUNT-SUSPECT', '')])
        p = os.path.join(lab.ram, 'notices.json')
        with open(p) as f:
            data = json.load(f)
        data['last']['enabled'] -= 3601  # an hour later
        with open(p, 'w') as f:
            json.dump(data, f)
        self.say(lab, C('OWN-ENABLED'), [])
        self.assertEqual(notices(lab)[-1]['n'], 5)


def _notice_clock_back(self):
    """a13-137: the wall clock stepped back (the last notice is 6 s in the future): the hour still holds (no second notice)"""
    d = tempfile.TemporaryDirectory()
    self.addCleanup(d.cleanup)
    lab = Lab(d.name)
    self.say(lab, C('OWN-ENABLED'), [])
    p = os.path.join(lab.ram, 'notices.json')
    with open(p) as f:
        data = json.load(f)
    data['last']['enabled'] += 6
    with open(p, 'w') as f:
        json.dump(data, f)
    self.say(lab, C('OWN-ENABLED'), [])
    self.assertEqual(len(notices(lab)), 1)
    with open(p) as f:
        data = json.load(f)
    data['last']['enabled'] += 7200  # Codex r7 №8: a step back of 2 h - still held
    with open(p, 'w') as f:
        json.dump(data, f)
    self.say(lab, C('OWN-ENABLED'), [])
    self.assertEqual(len(notices(lab)), 1)


NoticeMixin.test_clock_step_back_holds = _notice_clock_back


def _notice_hour_limit_clock_back(self):
    """a13-137 R6 (Codex 6.3 r6 №8): the hour limit of the notices counts its entries a few seconds «in the future» too"""
    d = tempfile.TemporaryDirectory()
    self.addCleanup(d.cleanup)
    lab = Lab(d.name)
    self.say(lab, C('OWN-ACCOUNT-SUSPECT'), [['retry_at', 5]])
    p = os.path.join(lab.ram, 'notices.json')
    with open(p) as f:
        data = json.load(f)
    data['ah'] = [data['items'][0]['t'] + 6] * ov_main.SETTINGS['tg_max_hour']  # the limit reached, the clock then stepped back 6 s
    data['last'] = {}
    with open(p, 'w') as f:
        json.dump(data, f)
    self.say(lab, C('OWN-ACCOUNT-SUSPECT'), [['retry_at', 6]])
    self.assertEqual(len(notices(lab)), 1)  # held by the limit (before: the «future» entries were dropped and it went out)


NoticeMixin.test_hour_limit_clock_back = _notice_hour_limit_clock_back


class PyNotice(NoticeMixin, unittest.TestCase):
    say = staticmethod(say_py)

    def test_start_without_gl_vpn(self):
        """`start` (background of the «enable» button): no model and no GL WireGuard -> the import code, in enable.json."""
        with tempfile.TemporaryDirectory() as base:
            lab = Lab(base)
            app = ov_main.App(lab.conf, lab.ram, out=lambda *_: None)
            app.ctx.run = lambda argv, *a, **k: (1, '', 'no uci')
            self.assertEqual(app.cmd_start(), C('OWN-NO-WG-SERVER'))
            with open(os.path.join(lab.ram, 'enable.json')) as f:
                self.assertEqual(json.load(f)['code'], C('OWN-NO-WG-SERVER'))


@unittest.skipUnless(LUA, 'lua5.1 not installed')
class LuaNotice(NoticeMixin, unittest.TestCase):
    say = staticmethod(say_lua)


MODEL = {'servers': [], 'tunnels': [], 'identities': [],
         'channels': [{'id': 'pair', 'role': 'primary', 'members': ['wg1', 'v1'], 'active': 'wg1'}],
         'openvpn': [{'id': 'v1', 'kind': 'ovpn', 'servers': []}]}


def switch_py(lab):
    lines = []
    app = ov_main.App(lab.conf, lab.ram, out=lines.append)
    return app.cmd_switch('pair', 'v1')


def switch_lua(lab):
    r = subprocess.run([LUA, str(PKG / 'lua' / 'ov_main.lua'), '--conf', lab.conf, '--ram', lab.ram, 'switch', 'pair', 'v1'],
                       capture_output=True, text=True, encoding='utf-8')
    out = [x for x in r.stdout.splitlines() if x.startswith('VPN-OWN-')]
    return out[-1].split()[0] if out else 'NO-CODE rc=%d %s' % (r.returncode, r.stderr[-300:])


class SwitchMixin:
    """Nano a94ea634/66701483 X1: an owner `switch` onto an OpenVPN member that is not alive is refused like the tick."""
    sw = None

    def test_owner_switch_to_dead_ovpn_refused(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        lab = Lab(d.name)
        lab.put('mode.json', {'mode': 'on'})
        lab.put('model.json', MODEL)
        os.makedirs(lab.ram, exist_ok=True)
        for view in (None, {'v1': {'dev': None, 'verdict': 'connecting', 'code': None}},
                     {'v1': {'dev': 'ovo1', 'verdict': 'dead', 'code': 'VPN-OWN-125'}}):
            if view is not None:
                with open(os.path.join(lab.ram, 'ovpn.json'), 'w') as f:
                    json.dump(view, f)
            self.assertEqual(self.sw(lab), C('OWN-OVPN-RESERVE-NOT-ALIVE'), view)
            self.assertEqual(json.loads(Path(lab.conf, 'model.json').read_text())['channels'][0]['active'], 'wg1')


class PySwitch(SwitchMixin, unittest.TestCase):
    sw = staticmethod(switch_py)


@unittest.skipUnless(LUA, 'lua5.1 not installed')
class LuaSwitch(SwitchMixin, unittest.TestCase):
    sw = staticmethod(switch_lua)


class Python(Mixin, unittest.TestCase):
    cmd = staticmethod(run_py)
    rpc = staticmethod(rpc_py)

    def test_main_dispatch(self):
        with tempfile.TemporaryDirectory() as base:
            lab = Lab(base)
            self.assertEqual(ov_main.main(['--conf', lab.conf, '--ram', lab.ram, '--root', lab.root, 'mode', 'confirm',
                                           '0']), 1)  # VPN-OWN-130 is perm
            self.assertEqual(ov_main.main(['--conf', lab.conf, '--ram', lab.ram, '--root', lab.root, 'mode', 'confirm',
                                           V]), 0)
            self.assertTrue(os.path.exists(lab.dst))


class ProductWiring(unittest.TestCase):
    """The rpcd object 'homensai-vpn': signatures in the shipped list, read/write ACL split, dispatcher branch."""

    def test_wiring(self):
        files = HERE.parent.parent / 'files'
        rpc_list = json.loads((files / 'usr/share/homensai-vpn/rpc-list.json').read_text(encoding='utf-8'))
        self.assertEqual(rpc_list['ownvpn'], {'action': '', 'version': 0, 'rev': '', 'list': '', 'base': 0, 'rid': '', 'ops': [], 'name': '',
                                              'text': '', 'token': '', 'ack': '', 'size': 0, 'disk': '', 'tunnel': '', 'server': ''})  # a95 F94-06: + ack; critic 108 H-2: + size, disk; a12-113: + tunnel, server (server_now)
        self.assertEqual(rpc_list['ownvpn_status'], {})
        acl = json.loads((files / 'usr/share/rpcd/acl.d/luci-app-homensai-vpn.json').read_text())['luci-app-homensai-vpn']
        read, write = acl['read']['ubus']['homensai-vpn'], acl['write']['ubus']['homensai-vpn']
        self.assertIn('ownvpn_status', read)
        self.assertEqual(rpc_list['ownvpn_view'], {'action': ''})  # a94 B7: the read-only method (servers_get / lane_get)
        self.assertIn('ownvpn_view', read)
        self.assertNotIn('ownvpn_view', write)
        self.assertNotIn('ownvpn', read)  # the setting write needs the write ACL
        self.assertIn('ownvpn', write)
        disp = (files / 'usr/libexec/rpcd/homensai-vpn').read_text(encoding='utf-8')
        self.assertIn('call:ownvpn:2|call:ownvpn_status:2|call:ownvpn_view:2|call:ownvpn_state:2)', disp)
        self.assertIn('/usr/lib/homensai-ov/lua/ov_main.lua rpc "$2"', disp)
        agent = (files / 'usr/lib/homensai-vpn/agent.py').read_text(encoding='utf-8')
        self.assertIn("if method in ('ownvpn','ownvpn_status','ownvpn_view','ownvpn_state'):", agent)


@unittest.skipUnless(LUA, 'lua5.1 not installed')
class Lua(Mixin, unittest.TestCase):
    cmd = staticmethod(run_lua)
    rpc = staticmethod(rpc_lua)


if __name__ == '__main__':
    unittest.main()
