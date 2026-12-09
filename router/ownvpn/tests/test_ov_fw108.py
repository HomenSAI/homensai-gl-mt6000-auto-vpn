# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-108 fw (owner 29.11 20:02 «what happens when the router firmware is upgraded? everything is lost, as I understand -
this case must be thought through too» / 20:13 «a module that at boot after a firmware update checks whether our program is compatible
with the new firmware; if not - an error is shown and we cannot work on it»). Both twins (Python reference; the Lua twin through
ov_driver_fw108.lua) and the shell pieces:
  1  ov_gate.fw_compat: compatible / first check / changed-but-listed / not listed / unknown board / a fact unread (= incompatible) /
     GL's vpn-client script changed or removed / tools missing; the module board makes an incompatible state «relevant» (shown);
  2  the App's check (`fwcheck`): the record <conf>/fw-compat.json is written and the code said only when something changes (no flash write
     per boot); VPN-OWN-480 / 465 (prev = the old firmware) / 466 (Telegram kind fw-incompatible only where the module matters); the enable
     gate refuses with VPN-OWN-466 FIRST; status.fw.banner; the owner's «Проверить снова» (RPC fwcheck); the init's pre-upgrade record
     fw-upgrade.json said once (VPN-OWN-467 / 468) and kept aside;
  3  the shipped list fw-compat.json (the shell's) = ov_gate.SHIPPED_ALLOW (both twins); service/homensai-ov-fwcompat.sh;
  4  /lib/upgrade/homensai-ov.sh: the hook goes FIRST into sysupgrade_init_conffiles and acts only for a real upgrade (not -T / -b / -l);
  5  the init: fw_prepare (mode off / the module's return / the hold / the shell return from the copy / a failure or a timeout = 468, never
     direct), ov_fwcheck before `early` (incompatible = the shell block, no `early`), ov_gone (the program gone + mode off = the kept copy
     removes itself; never while an orphan block waits)."""
import hashlib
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
INIT = PKG / 'service' / 'homensai-ov.init'
FWCOMPAT = PKG / 'service' / 'homensai-ov-fwcompat.sh'
HOOK = PKG / 'service' / 'homensai-ov-upgrade.sh'
LIST = PKG / 'fw-compat.json'
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_exec  # noqa: E402
import ov_gate  # noqa: E402
import ov_main  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')
SH = shutil.which('sh')
MT3000 = 'glinet,mt3000-snand'
PIN = ov_gate.SHIPPED_ALLOW['boards'][MT3000]['vpn_client_sha256'][0]
TOOLS = {'wg': True, 'nft': True, 'proto': True}


def F(**kw):
    f = {'board': MT3000, 'firmware': '4.11.0', 'build': '1147', 'kernel': '5.4.211', 'init_sha256': PIN, 'tools': dict(TOOLS), 'unread': []}
    f.update(kw)
    return f


def SEEN(**kw):
    s = {k: v for k, v in F().items() if k in ov_gate.FP_KEYS}
    s.update(kw)
    return s


COMPAT = [
    # (name, facts, seen, extra allow, used) -> (state, why, changed, relevant)
    ('same', F(), SEEN(), None, False, ('ok', [], [], True)),
    ('first', F(), None, None, False, ('ok', [], [], True)),
    ('changed-listed', F(firmware='4.12.0', build='1200'), SEEN(), {'boards': {MT3000: {'firmware': ['4.12.0']}}}, True,
     ('changed-ok', [], ['firmware', 'build'], True)),
    ('kernel-only', F(kernel='5.4.212'), SEEN(), None, False, ('changed-ok', [], ['kernel'], True)),
    ('not-listed', F(firmware='4.12.0'), SEEN(), None, False, ('incompatible', ['firmware'], ['firmware'], True)),
    ('mt6000-unused', F(board='glinet,mt6000'), None, None, False, ('incompatible', ['board'], [], False)),
    # a12-111 (owner 01.12): the real MT6000 board (its read-only facts of 27.11) is in the shipped list - exact firmware + pin
    ('mt6000-listed', F(board='glinet,gl-mt6000', kernel='5.4.238', build='1095'), None, None, False, ('ok', [], [], True)),
    ('mt6000-other-firmware', F(board='glinet,gl-mt6000', firmware='4.12.0'), None, None, False, ('incompatible', ['firmware'], [], True)),
    ('mt6000-other-hash', F(board='glinet,gl-mt6000', init_sha256='1' * 64), None, None, False, ('incompatible', ['vpn_client'], [], True)),
    ('mt6000-used', F(board='glinet,mt6000'), None, None, True, ('incompatible', ['board'], [], True)),
    ('board-unread', F(board=None, unread=['board']), SEEN(), None, False, ('incompatible', ['board', 'unread'], ['board'], False)),
    ('hash-unread', F(init_sha256=None, unread=['init_sha256']), SEEN(), None, True,
     ('incompatible', ['vpn_client', 'unread'], ['vpn_client'], True)),
    ('hash-changed', F(init_sha256='0' * 64), SEEN(), None, False, ('incompatible', ['vpn_client'], ['vpn_client'], True)),
    ('vpn-client-removed', F(init_sha256=ov_gate.ABSENT), SEEN(), None, False, ('changed-ok', [], ['vpn_client'], True)),
    ('no-wg', F(tools={'wg': False, 'nft': True, 'proto': True}), SEEN(), None, False, ('incompatible', ['tools'], [], True)),
    ('firmware-missing', F(firmware=None), SEEN(), None, False, ('incompatible', ['firmware', 'unread'], ['firmware'], True)),
]


def norm(x):
    """cjson writes an empty list as {}: [] here (both twins compare alike)."""
    if isinstance(x, dict):
        return [] if x == {} else {k: norm(v) for k, v in x.items()}
    if isinstance(x, list):
        return [norm(v) for v in x]
    return x


def run_lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_fw108.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1', PATH=case.get('path', os.environ.get('PATH', ''))),
                       timeout=120)
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-1500:]))
    return norm(json.loads(r.stdout.strip().splitlines()[-1]))


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', newline='\n') as f:
        f.write(text)


class Codes(unittest.TestCase):
    def test_new_codes(self):
        for k, n, cls in (('OWN-FW-OK', '480', 'info'), ('OWN-FW-CHANGED-OK', '465', 'info'), ('OWN-FW-INCOMPATIBLE', '466', 'perm'),
                          ('OWN-FW-UPGRADE-PREPARED', '467', 'info'), ('OWN-FW-UPGRADE-UNPREPARED', '468', 'perm'),
                          ('OWN-FW-SERVICE-GONE', '469', 'info')):
            c = C(k)
            row = ov_codes.CODES[c]
            self.assertEqual((c, row['number'], row['class']), ('VPN-OWN-' + n, '005-015-' + n, cls))
            self.assertTrue(row['ru'] and row['en'])

    def test_the_shell_list_is_the_shipped_list(self):
        # fw-compat.json (the kit / the stand / the shell) and SHIPPED_ALLOW (the module) are ONE list
        d = json.loads(LIST.read_text(encoding='utf-8'))
        self.assertEqual(d['boards'], ov_gate.SHIPPED_ALLOW['boards'])
        for line in LIST.read_text(encoding='utf-8').splitlines():  # one board per line (the shell's grep)
            if '"firmware"' in line:
                self.assertTrue(line.startswith('"') and '"vpn_client_sha256"' in line, line)
        if LUA:
            self.assertEqual(run_lua({'op': 'compat', 'cases': []})['shipped'], ov_gate.SHIPPED_ALLOW)


class Compat(unittest.TestCase):
    def cases(self):
        return [{'facts': f, 'seen': s, 'extra': e, 'used': u} for _, f, s, e, u, _ in COMPAT]

    def test_python(self):
        for name, f, s, e, u, want in COMPAT:
            r = ov_gate.fw_compat(f, ov_gate.effective_allow(e), s, u)
            self.assertEqual((r['state'], r['why'], r['changed'], r['relevant']), want, name)
            self.assertEqual(r['code'], {'ok': C('OWN-FW-OK'), 'changed-ok': C('OWN-FW-CHANGED-OK'),
                                         'incompatible': C('OWN-FW-INCOMPATIBLE')}[r['state']], name)

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_alike(self):
        got = run_lua({'op': 'compat', 'cases': self.cases()})['got']
        for (name, f, s, e, u, _), g in zip(COMPAT, got):
            r = ov_gate.fw_compat(f, ov_gate.effective_allow(e), s, u)
            self.assertEqual(g, {k: r[k] for k in ('state', 'code', 'why', 'changed', 'relevant')}, name)


# ---------------------------------------------------------------------------------------------------------------------- the App
VPNC = '#!/bin/sh /etc/rc.common\n# a GL vpn-client stand-in\n'
VPNC_SHA = hashlib.sha256(VPNC.encode()).hexdigest()
ALLOW = json.dumps({'boards': {MT3000: {'vpn_client_sha256': [VPNC_SHA]}}})
ALLOW12 = json.dumps({'boards': {MT3000: {'firmware': ['4.12.0'], 'vpn_client_sha256': [VPNC_SHA]}}})
BASE = {'/tmp/sysinfo/board_name': MT3000 + '\n', '/etc/glversion': '4.11.0\n', '/etc/version.build': '1147\n',
        '/proc/sys/kernel/osrelease': '5.4.211\n', '/etc/init.d/vpn-client': VPNC, '/lib/netifd/proto/wireguard.sh': '#\n'}
STEPS = [
    # 0: the first check after the install: compatible, recorded, said once
    {'files': BASE, 'conf': {'gate-allow.json': ALLOW}, 'by': 'install'},
    # 1: the next boot, nothing changed: no write, nothing said
    {'by': 'boot'},
    # 2: a firmware upgrade to a LISTED version: changed-ok, prev = 4.11.0, Telegram fw-changed
    {'files': {'/etc/glversion': '4.12.0\n', '/etc/version.build': '1200\n'}, 'conf': {'gate-allow.json': ALLOW12}, 'by': 'boot'},
    # 3: the init's pre-upgrade record is said once and kept aside
    {'conf': {'fw-upgrade.json': '{"v":1,"t":1764440000,"mode":"on","how":"module","why":"-","ok":true}'}, 'by': 'boot'},
    # 4: an upgrade to a version NOT in the list: incompatible (relevant: a module board), the banner, Telegram fw-incompatible
    {'files': {'/etc/glversion': '4.13.0\n'}, 'by': 'boot'},
    # 5: the enable gate refuses with VPN-OWN-466 first
    {'call': 'gate'},
    # 6: the owner's «Проверить снова» while still incompatible
    {'call': 'rpc'},
    # 7: the previous firmware is back: compatible again, the banner ends
    {'files': {'/etc/glversion': '4.12.0\n'}, 'call': 'rpc'},
    # 8: a failed pre-upgrade return record -> 468
    {'conf': {'fw-upgrade.json': '{"v":1,"t":1764440001,"mode":"on","how":"-","why":"timeout","ok":false}'}, 'by': 'boot'},
    # 9: the vpn-client script cannot be read (a directory) -> incompatible (unread)
    {'files': {'/etc/init.d/vpn-client': None}, 'mkdir': '/etc/init.d/vpn-client', 'by': 'boot'},
]


class App(unittest.TestCase):
    def setUp(self):
        self._saved = (dict(ov_exec.FLASH_RO), ov_exec.MOUNTS)
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        self.conf, self.ram, self.root, self.bin = (os.path.join(d, x) for x in ('conf', 'ram', 'root', 'bin'))
        for x in (self.conf, self.ram, self.root, self.bin):
            os.makedirs(x)
        for n in ('wg', 'nft'):
            put(os.path.join(self.bin, n), '#!/bin/sh\nexit 0\n')
            os.chmod(os.path.join(self.bin, n), 0o755)
        self.mounts = os.path.join(d, 'mounts')
        put(self.mounts, '/dev/ubi0_2 /overlay ubifs rw,relatime 0 0\n')
        self.path = self.bin + ':' + os.environ.get('PATH', '/usr/bin:/bin')

    def tearDown(self):
        ov_exec.FLASH_RO.clear()
        ov_exec.FLASH_RO.update(self._saved[0])
        ov_exec.MOUNTS = self._saved[1]

    def apply(self, st):
        for name, text in (st.get('files') or {}).items():
            p = self.root + name
            if text is None:
                if os.path.isfile(p):
                    os.remove(p)
            else:
                put(p, text)
        if st.get('mkdir'):
            os.makedirs(self.root + st['mkdir'], exist_ok=True)
        for name, text in (st.get('conf') or {}).items():
            put(os.path.join(self.conf, name), text)

    def py_steps(self, steps):
        ov_exec.MOUNTS = self.mounts
        out = []
        with mock.patch.dict(os.environ, {'PATH': self.path}):
            for st in steps:
                self.apply(st)
                lines = []
                app = ov_main.App(self.conf, self.ram, out=lines.append)
                app.root = self.root
                app.ctx.run = lambda argv, stdin=None, timeout=None, max_out=None: (0, '', '')
                res = {}
                if st.get('call') == 'gate':
                    g = app.gate(False)
                    res.update(code=g['code'], first=g['reasons'][0] if g['reasons'] else None)
                elif st.get('call') == 'rpc':
                    r = app.rpc('ownvpn', json.dumps({'action': 'fwcheck', 'version': 0}))
                    res.update(code=r['code'], done=r['done'], banner=(r.get('status') or {}).get('fwcompat', {}).get('banner'))
                else:
                    res['code'] = app.cmd_fwcheck(st.get('by'))
                s = ov_exec.read_json(os.path.join(self.conf, 'fw-compat.json')) or {}
                res.update(state=s.get('state'), t=s.get('t'), why=s.get('why') or [], changed=s.get('changed') or [],
                           prev=(s.get('prev') or {}).get('firmware'))
                v = app.fw_view()
                res['banner'] = v['banner'] if v else None
                res['said'] = [x.split(' ', 1)[0] for x in lines if x]
                res['lines'] = lines
                n = ov_exec.read_json(os.path.join(self.ram, 'notices.json')) or {}
                res['kinds'] = ['%s:%s' % (x['kind'], x['reason']) for x in n.get('items') or []]
                res['upgrade'] = os.path.exists(os.path.join(self.conf, 'fw-upgrade.json'))
                res['upgrade_prev'] = os.path.exists(os.path.join(self.conf, 'fw-upgrade.prev.json'))
                out.append(res)
        return out

    def check(self, out):
        s = out
        self.assertEqual((s[0]['code'], s[0]['state'], s[0]['said']), (C('OWN-FW-OK'), 'ok', [C('OWN-FW-OK')]))
        self.assertIn('by=install', s[0]['lines'][0])
        self.assertEqual((s[1]['code'], s[1]['said'], s[1]['t']), (C('OWN-FW-OK'), [], s[0]['t']))  # nothing written, nothing said
        self.assertEqual((s[2]['code'], s[2]['state'], s[2]['changed'], s[2]['prev']),
                         (C('OWN-FW-CHANGED-OK'), 'changed-ok', ['firmware', 'build'], '4.11.0'))
        self.assertIn('changed=firmware,build prev=4.11.0', s[2]['lines'][0])
        self.assertIn('fw-changed:', s[2]['kinds'])
        self.assertFalse(s[2]['banner'])
        self.assertEqual(s[3]['said'], [C('OWN-FW-UPGRADE-PREPARED')])  # the record said once, the state is the same (no 480 again)
        self.assertIn('how=module mode=on', s[3]['lines'][0])
        self.assertEqual((s[3]['upgrade'], s[3]['upgrade_prev']), (False, True))
        self.assertIn('fw-upgrade:module', s[3]['kinds'])
        self.assertEqual((s[4]['code'], s[4]['state'], s[4]['why'], s[4]['banner']), (C('OWN-FW-INCOMPATIBLE'), 'incompatible', ['firmware'], True))
        self.assertIn('why=firmware relevant=true', s[4]['lines'][0])
        self.assertIn('fw-incompatible:firmware', s[4]['kinds'])
        self.assertEqual((s[5]['code'], s[5]['first']), (C('OWN-FW-INCOMPATIBLE'), C('OWN-FW-INCOMPATIBLE')))  # the enable refused FIRST
        self.assertEqual((s[6]['code'], s[6]['done'], s[6]['banner']), (C('OWN-FW-INCOMPATIBLE'), False, True))
        self.assertEqual((s[7]['code'], s[7]['done'], s[7]['banner'], s[7]['state']), (C('OWN-FW-CHANGED-OK'), True, False, 'changed-ok'))
        self.assertEqual(s[8]['said'], [C('OWN-FW-UPGRADE-UNPREPARED')])
        self.assertIn('why=timeout mode=on', s[8]['lines'][0])  # Telegram: one notice per kind per hour (step 3 told fw-upgrade)
        self.assertEqual((s[9]['code'], s[9]['why']), (C('OWN-FW-INCOMPATIBLE'), ['vpn_client', 'unread']))

    def test_python(self):
        self.check(self.py_steps(STEPS))

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_alike(self):
        steps = [dict(st, files={k: v for k, v in (st.get('files') or {}).items()}) for st in STEPS]
        for st in steps:  # the Lua driver writes the files itself; directories are made here (and the vpn-client dir of step 9 below)
            for name in st['files']:
                os.makedirs(os.path.dirname(self.root + name), exist_ok=True)
        steps[9] = dict(steps[9], files={})
        # step 9 needs a directory where the script was: done between the two halves
        lua1 = run_lua({'op': 'app', 'conf': self.conf, 'ram': self.ram, 'root': self.root, 'mounts': self.mounts, 'path': self.path,
                        'steps': steps[:9]})['steps']
        os.remove(self.root + '/etc/init.d/vpn-client')
        os.makedirs(self.root + '/etc/init.d/vpn-client')
        lua2 = run_lua({'op': 'app', 'conf': self.conf, 'ram': self.ram, 'root': self.root, 'mounts': self.mounts, 'path': self.path,
                        'steps': steps[9:]})['steps']
        self.check(lua1 + lua2)

    def test_mt6000_never_used_is_quiet(self):
        # the product on a board the module is not for: incompatible but not relevant - no banner, no Telegram notice
        ov_exec.MOUNTS = self.mounts
        self.apply({'files': dict(BASE, **{'/tmp/sysinfo/board_name': 'glinet,mt6000\n'})})
        with mock.patch.dict(os.environ, {'PATH': self.path}):
            lines = []
            app = ov_main.App(self.conf, self.ram, out=lines.append)
            app.root = self.root
            self.assertEqual(app.cmd_fwcheck('install'), C('OWN-FW-INCOMPATIBLE'))
            self.assertFalse(app.fw_view()['banner'])
            self.assertIn('why=board relevant=false', lines[0])
            self.assertFalse(os.path.exists(os.path.join(self.ram, 'notices.json')))
            put(os.path.join(self.conf, 'mode.json'), '{"mode":"off"}')  # the module was used here: shown
            app.cmd_fwcheck('owner')
            self.assertTrue(app.fw_view()['banner'])

    def test_cli_exit_codes(self):
        # the init and postinst read the exit status: 0 = compatible, 1 = not (perm)
        ov_exec.MOUNTS = self.mounts
        self.apply({'files': BASE, 'conf': {'gate-allow.json': ALLOW}})
        env = dict(os.environ, PATH=self.path)
        runs = [[sys.executable, str(PKG / 'py' / 'ov_main.py')]] + ([[LUA, str(PKG / 'lua' / 'ov_main.lua')]] if LUA else [])
        for run in runs:
            for fw, rc in (('4.11.0', 0), ('4.99.0', 1)):
                put(self.root + '/etc/glversion', fw + '\n')
                r = subprocess.run(run + ['--conf', self.conf, '--ram', self.ram, '--root', self.root, 'fwcheck', 'boot'], env=env,
                                   capture_output=True, text=True, timeout=60)
                self.assertEqual(r.returncode, rc, (run[0], fw, r.stdout, r.stderr[-800:]))


# ---------------------------------------------------------------------------------------------------------------------- the shell
@unittest.skipUnless(SH, 'sh not installed')
class FwCompatSh(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        self.root = os.path.join(d, 'root')
        self.list = os.path.join(d, 'fw-compat.json')
        put(self.list, LIST.read_text(encoding='utf-8').replace(PIN, VPNC_SHA))
        for k, v in BASE.items():
            put(self.root + k, v)

    def run_sh(self, lst=None):
        r = subprocess.run([SH, str(FWCOMPAT), self.list if lst is None else lst], env=dict(os.environ, OV_ROOT=self.root),
                           capture_output=True, text=True, timeout=30)
        return r.returncode, r.stdout.strip()

    def test_verdicts(self):
        self.assertEqual(self.run_sh(), (0, 'FWCOMPAT result=ok code=VPN-OWN-480 board=%s gl=4.11.0' % MT3000))
        put(self.root + '/etc/glversion', '4.12.0\n')
        self.assertEqual(self.run_sh(), (1, 'FWCOMPAT result=incompatible code=VPN-OWN-466 board=%s gl=4.12.0 why=firmware' % MT3000))
        put(self.root + '/etc/glversion', '4.11.0\n')
        put(self.root + '/etc/init.d/vpn-client', VPNC + '# changed\n')
        self.assertIn('why=vpn_client', self.run_sh()[1])
        os.remove(self.root + '/etc/init.d/vpn-client')
        self.assertEqual(self.run_sh()[0], 0)  # GL's VPN service removed: nothing of it is called (ov_gate.ABSENT)
        put(self.root + '/tmp/sysinfo/board_name', 'glinet,mt6000\n')
        self.assertIn('why=board', self.run_sh()[1])
        # a12-111 (owner 01.12): the real MT6000 board passes on 4.11.0 with the pinned script; another firmware / hash does not
        put(self.root + '/etc/init.d/vpn-client', VPNC)
        put(self.root + '/tmp/sysinfo/board_name', 'glinet,gl-mt6000\n')
        self.assertEqual(self.run_sh(), (0, 'FWCOMPAT result=ok code=VPN-OWN-480 board=glinet,gl-mt6000 gl=4.11.0'))
        put(self.root + '/etc/glversion', '4.12.0\n')
        self.assertIn('why=firmware', self.run_sh()[1])
        put(self.root + '/etc/glversion', '4.11.0\n')
        put(self.root + '/etc/init.d/vpn-client', VPNC + '# changed\n')
        self.assertIn('why=vpn_client', self.run_sh()[1])
        os.remove(self.root + '/etc/init.d/vpn-client')
        put(self.root + '/tmp/sysinfo/board_name', 'glinet,gl-mt6000-x\n')
        self.assertIn('why=board', self.run_sh()[1])
        os.remove(self.root + '/tmp/sysinfo/board_name')
        self.assertEqual(self.run_sh(), (1, 'FWCOMPAT result=incompatible code=VPN-OWN-466 board=- gl=4.11.0 why=unread'))
        self.assertEqual(self.run_sh('/nonexistent/list.json')[0], 2)

    def test_the_shipped_list_on_the_stand_values(self):
        # the real list with the real pin: the MT3000 on 4.11.0 with GL's own vpn-client passes (the stand facts of 29.11)
        lst = str(LIST)
        put(self.root + '/etc/init.d/vpn-client', VPNC)
        self.assertIn('why=vpn_client', self.run_sh(lst)[1])  # a stand-in script is not GL's (the pin is the real file's)


@unittest.skipUnless(SH, 'sh not installed')
class KitPackage(unittest.TestCase):
    """The USB kit's `--mode package` (recovery/hs-recover.sh): the firmware block of the script itself (cut from its text), run on an .ipk
    built like build_ipk (outer tar.gz, ./data.tar.gz inside): the package's own list decides; an older package without a list = unknown."""
    REC = PKG / 'recovery' / 'hs-recover.sh'

    def block(self):
        t = self.REC.read_text(encoding='utf-8')
        a = t.index('    tar -xzOf "$W/f.package.ipk"')
        b = t.index('\n    fi\n', a) + len('\n    fi\n')
        return t[a:b]

    def ipk(self, d, files):
        import io
        import tarfile

        def tgz(items):
            raw = io.BytesIO()
            with tarfile.open(fileobj=raw, mode='w:gz') as tar:
                for name, data in items:
                    info = tarfile.TarInfo('./' + name)
                    info.size = len(data)
                    tar.addfile(info, io.BytesIO(data))
            return raw.getvalue()
        p = os.path.join(d, 'f.package.ipk')
        with open(p, 'wb') as f:
            f.write(tgz([('debian-binary', b'2.0\n'), ('data.tar.gz', tgz(files))]))

    def run_block(self, files, fw='4.11.0'):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        root = os.path.join(d, 'root')
        for k, v in BASE.items():
            put(root + k, v)
        put(root + '/etc/glversion', fw + '\n')
        self.ipk(d, files)
        body = ('W="%s"; ROOT="%s"; board=%s; gl=%s\nsay() { echo "HSREC $*"; }\n%s\necho "HSREC continues"\n'
                % (d, root, MT3000, fw, self.block()))
        r = subprocess.run([SH, '-c', body], capture_output=True, text=True, timeout=60)
        return r.returncode, r.stdout

    def test_the_package_list_decides(self):
        lst = LIST.read_text(encoding='utf-8').replace(PIN, VPNC_SHA).encode()
        files = [('usr/lib/homensai-ov/fw-compat.json', lst), ('usr/lib/homensai-ov/service/homensai-ov-fwcompat.sh', FWCOMPAT.read_bytes())]
        rc, out = self.run_block(files)
        self.assertEqual(rc, 0, out)
        self.assertIn('HSREC fw result=ok code=VPN-OWN-480', out)
        self.assertIn('HSREC continues', out)
        rc, out = self.run_block(files, fw='4.12.0')  # a firmware the package does not name: refused, nothing installed
        self.assertEqual(rc, 1, out)
        self.assertIn('why=firmware detail=the package is not verified', out)
        self.assertIn('result=refused code=VPN-OWN-466', out)
        self.assertNotIn('HSREC continues', out)
        rc, out = self.run_block([('usr/lib/homensai-vpn/x.py', b'#\n')])  # a package older than a12-108
        self.assertEqual(rc, 0, out)
        self.assertIn('why=no-list', out)


@unittest.skipUnless(SH, 'sh not installed')
class UpgradeHook(unittest.TestCase):
    """/lib/upgrade/homensai-ov.sh as /sbin/sysupgrade uses it: `include /lib/upgrade` (sourced), then run_hooks over the list."""

    def run_hook(self, env_lines, before='add_conffiles add_luci_conffiles', twice=False):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        log = os.path.join(d, 'log')
        stub = os.path.join(d, 'init')
        put(stub, '#!/bin/sh\necho "init $*" >>"%s"\n' % log)
        os.chmod(stub, 0o755)
        body = ('sysupgrade_init_conffiles="%s"\n%s\n. "%s"\n%s'
                'add_conffiles() { echo "add_conffiles $1" >>"%s"; }\nadd_luci_conffiles() { echo "luci $1" >>"%s"; }\n'
                'for func in $sysupgrade_init_conffiles; do eval "$func /tmp/sysupgrade.conffiles"; done\necho "list=$sysupgrade_init_conffiles" >>"%s"\n'
                % (before, env_lines, HOOK, ('. "%s"\n' % HOOK) if twice else '', log, log, log))
        r = subprocess.run([SH, '-c', body], env=dict(os.environ, OV_FW_INIT=stub), capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return Path(log).read_text().splitlines()

    def test_a_real_upgrade_runs_fw_prepare_first(self):
        log = self.run_hook('IMAGE=/tmp/firmware.img; TEST=0; CONF_BACKUP=; CONF_BACKUP_LIST=0', twice=True)
        self.assertEqual(log[0], 'init fw_prepare')  # before the list of kept files is made
        self.assertEqual(log[1:3], ['add_conffiles /tmp/sysupgrade.conffiles', 'luci /tmp/sysupgrade.conffiles'])
        self.assertEqual(log[3], 'list=homensai_ov_fw_prepare add_conffiles add_luci_conffiles')  # once, also when sourced twice

    def test_not_for_a_test_a_backup_or_a_list(self):
        for env in ('IMAGE=/tmp/firmware.img; TEST=1', 'IMAGE=; CONF_BACKUP=/tmp/b.tgz', 'IMAGE=; CONF_BACKUP_LIST=1', 'IMAGE='):
            log = self.run_hook(env)
            self.assertFalse([x for x in log if x.startswith('init ')], env)

    def test_the_hook_is_sourced_safely(self):
        t = HOOK.read_text(encoding='utf-8')
        self.assertNotIn('exit', t.replace('never exits', ''))  # it is sourced by sysupgrade: an exit would end the upgrade shell
        self.assertNotIn('set -e', t)


# ---------------------------------------------------------------------------------------------------------------------- the init
STUB_SYSCTL = '#!/bin/sh\necho "sysctl $*" >>"$LOG"\n[ "$1" = "-n" ] && echo 1\nexit 0\n'
STUB_NFT = '#!/bin/sh\necho "nft $*" >>"$LOG"\nexit 0\n'
STUB_IPT = '#!/bin/sh\necho "$(basename "$0") $*" >>"$LOG"\ncase "$2" in -C|-L|-D) exit 1 ;; esac\nexit 0\n'
HARNESS = ('procd_open_instance() { echo open >>"$LOG"; }\nprocd_set_param() { echo "param $*" >>"$LOG"; }\n'
           'procd_close_instance() { echo close >>"$LOG"; }\nprocd_kill() { echo "procd_kill $*" >>"$LOG"; }\n'
           'logger() { shift 2; echo "logger $*" >>"$LOG"; }\n. "$INIT"\n')


@unittest.skipUnless(SH, 'sh not installed')
class Init(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        self.d = d
        self.conf, self.ram, self.root = (os.path.join(d, x) for x in ('conf', 'ram', 'root'))
        for x in (self.conf, self.ram, os.path.join(self.root, 'etc', 'rc.d'), os.path.join(self.root, 'etc', 'init.d')):
            os.makedirs(x)
        for n, text in (('sysctl', STUB_SYSCTL), ('nft', STUB_NFT), ('iptables', STUB_IPT), ('ip6tables', STUB_IPT)):
            put(os.path.join(d, n), text)
            os.chmod(os.path.join(d, n), 0o755)
        self.log = os.path.join(d, 'log')

    def stub(self, name, body):
        p = os.path.join(self.d, name)
        put(p, '#!/bin/sh\n' + body)
        os.chmod(p, 0o755)
        return p

    def mode(self, m):
        put(os.path.join(self.conf, 'mode.json'), json.dumps({'mode': m}))

    def sh(self, cmd, **env):
        e = dict(os.environ, LOG=self.log, INIT=str(INIT), OV_CONF=self.conf, OV_RAM=self.ram, OV_ROOT=self.root,
                 OV_SYSCTL=os.path.join(self.d, 'sysctl'), OV_NFT=os.path.join(self.d, 'nft'), OV_IPT=os.path.join(self.d, 'iptables'),
                 OV_IP6T=os.path.join(self.d, 'ip6tables'), OV_UCI=self.stub('uci', 'echo "uci $*" >>"$LOG"\nexit 0\n'),
                 OV_GLVPN=os.path.join(self.d, 'no-vpn-client'), OV_GLBOOT_DELAY='0')
        e.update(env)
        if os.path.exists(self.log):
            os.remove(self.log)
        r = subprocess.run([SH, '-c', HARNESS + cmd + '\n'], env=e, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return Path(self.log).read_text().splitlines() if os.path.exists(self.log) else []

    def record(self):
        p = os.path.join(self.conf, 'fw-upgrade.json')
        return json.loads(Path(p).read_text()) if os.path.exists(p) else None

    def test_prepare_with_the_mode_off(self):
        self.mode('off')
        log = self.sh('fw_prepare', OV_RUN=self.stub('run', 'echo "run $*" >>"$LOG"\n'))
        self.assertFalse([x for x in log if x.startswith('run ')])  # nothing to return
        self.assertIn('logger VPN-OWN-467 fw=prepared how=off mode=off', log)
        r = self.record()
        self.assertEqual((r['how'], r['ok'], r['mode']), ('off', True, 'off'))

    def test_prepare_runs_the_module_return(self):
        self.mode('on')
        run = self.stub('run', 'echo "run $*" >>"$LOG"\nprintf \'{"mode":"off"}\' >"$OV_CONF/mode.json"\n')
        log = self.sh('fw_prepare', OV_RUN=run, OV_TIMEOUT=self.stub('to', 'echo "timeout $1" >>"$LOG"\nshift\nexec "$@"\n'))
        self.assertIn('timeout 180', log)
        self.assertIn('run --conf %s --ram %s restore fw-upgrade' % (self.conf, self.ram), log)
        self.assertIn('logger VPN-OWN-467 fw=prepared how=module mode=on', log)
        self.assertFalse([x for x in log if x.startswith(('procd_kill', 'sysctl'))])  # no stop, no block
        self.assertEqual(self.record()['how'], 'module')

    def test_prepare_counts_the_hold_as_returned(self):
        self.mode('on')
        run = self.stub('run', 'printf \'{"mode":"restoring"}\' >"$OV_CONF/mode.json"\necho \'{"devs":["wgclient1"]}\' >"$OV_CONF/gl-hold.json"\n')
        log = self.sh('fw_prepare', OV_RUN=run, OV_TIMEOUT=self.stub('to', 'shift\nexec "$@"\n'))
        self.assertIn('logger VPN-OWN-467 fw=prepared how=hold mode=on', log)

    def test_prepare_falls_back_to_the_shell_return_from_the_copy(self):
        # the module's return failed (rc 1, the mode still on): the daemon stops, GL's settings come back from the kept copy in shell
        self.mode('on')
        put(os.path.join(self.conf, 'gl-backup.json'), '{"v":1}')
        lua = self.stub('lua', 'cat >/dev/null\necho E\n')  # a complete plan with no items
        log = self.sh('fw_prepare', OV_RUN=self.stub('run', 'exit 1\n'), OV_TIMEOUT=self.stub('to', 'shift\nexec "$@"\n'), OV_LUA=lua)
        self.assertIn('procd_kill homensai-ov', log)
        self.assertTrue(any(x.startswith('logger VPN-OWN-234 orphan=gl-returned mode=on') for x in log), log)
        self.assertIn('logger VPN-OWN-467 fw=prepared how=shell mode=on', log)
        self.assertEqual(json.loads(Path(self.conf, 'mode.json').read_text())['mode'], 'off')
        self.assertEqual(self.record()['how'], 'shell')

    def test_prepare_failure_never_opens_the_lan(self):
        # no readable copy, the module's return timed out: 468, the shell block stands (never direct), the upgrade goes on
        self.mode('on')
        log = self.sh('fw_prepare', OV_RUN=self.stub('run', 'exit 0\n'), OV_TIMEOUT=self.stub('to', 'exit 124\n'),
                      OV_LUA=self.stub('lua', 'exit 1\n'))
        self.assertIn('logger VPN-OWN-468 fw=unprepared why=timeout mode=on now=on', log)
        self.assertIn('sysctl -w net.ipv4.ip_forward=0', log)  # the guard of the orphan path (VPN-OWN-235)
        self.assertTrue(any(x.startswith('logger VPN-OWN-235') for x in log), log)
        r = self.record()
        self.assertEqual((r['ok'], r['why']), (False, 'timeout'))

    def test_fwcheck_runs_first_and_an_incompatible_firmware_never_runs_early(self):
        self.mode('on')
        run = self.stub('run', 'echo "run $*" >>"$LOG"\nexit 0\n')
        bad = self.stub('fwbad', 'echo "fwcheck $*" >>"$LOG"\nexit 1\n')
        log = self.sh('start_service', OV_RUN=run, OV_FWCHECK=bad)
        self.assertEqual(log[0], 'fwcheck --conf %s --ram %s fwcheck boot' % (self.conf, self.ram))
        self.assertFalse([x for x in log if x.endswith(' early')], log)  # the module never takes the LAN on that firmware
        self.assertIn('sysctl -w net.ipv4.ip_forward=0', log)  # the shell block instead
        self.assertTrue(any('VPN-OWN-136 early=guard why=fw-on' in x for x in log), log)
        self.assertTrue(any(x.startswith('param command') and x.endswith(' daemon') for x in log))  # its boot gate returns GL
        good = self.stub('fwok', 'echo "fwcheck $*" >>"$LOG"\nexit 0\n')
        log = self.sh('start_service', OV_RUN=run, OV_FWCHECK=good)
        self.assertTrue(log[1].endswith(' early'), log)
        self.assertNotIn('sysctl -w net.ipv4.ip_forward=0', log)

    def test_fwcheck_with_the_mode_off_changes_nothing(self):
        self.mode('off')
        bad = self.stub('fwbad', 'echo "fwcheck $*" >>"$LOG"\nexit 1\n')
        log = self.sh('start_service', OV_RUN=self.stub('run', 'echo "run $*" >>"$LOG"\n'), OV_FWCHECK=bad)
        self.assertEqual(log, ['fwcheck --conf %s --ram %s fwcheck boot' % (self.conf, self.ram)])  # GL's VPN untouched

    def test_the_kept_copy_removes_itself_when_the_program_is_gone(self):
        self.mode('off')
        files = [os.path.join(self.root, 'etc', 'rc.d', 'S19homensai-ov'), os.path.join(self.root, 'etc', 'rc.d', 'K89homensai-ov'),
                 os.path.join(self.root, 'etc', 'init.d', 'homensai-ov')]
        for f in files:
            put(f, '#\n')
        gone = os.path.join(self.d, 'gone', 'ov_main.lua')
        # an orphan block mark on flash: this start handles the block (ov_orphan_rehold), never removes the copy
        put(os.path.join(self.conf, 'orphan-hold'), 't=1\nmode=on\ndevs=\ntg=1.1.1.1\n')
        self.sh('start_service', OV_MAIN=gone, OV_FWCHECK='')
        self.assertTrue(all(os.path.exists(f) for f in files))
        if os.path.exists(os.path.join(self.conf, 'orphan-hold')):
            os.remove(os.path.join(self.conf, 'orphan-hold'))
        log = self.sh('start_service', OV_MAIN=gone, OV_FWCHECK='')
        self.assertIn('logger VPN-OWN-469 fw=service-gone mode=off', log)
        self.assertFalse([f for f in files if os.path.exists(f)])
        self.assertTrue(os.path.exists(os.path.join(self.conf, 'mode.json')))  # the module settings stay for a reinstall

    def test_the_init_offers_fw_prepare(self):
        t = INIT.read_text(encoding='utf-8')
        self.assertIn('EXTRA_COMMANDS="hold_release fw_prepare"', t)
        self.assertEqual(t.rstrip('\n').splitlines()[-1], '}')  # the postinst refresh form check


if __name__ == '__main__':
    unittest.main()
