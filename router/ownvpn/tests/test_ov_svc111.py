# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 rc4c (stand rc3 02.12, private/fix-a1270/install111rc3/HANDOFF-rc3-executor-20261202-1016.txt):
  W1  an enable of an ACCEPTED install (consent given) over a missing boot service /etc/init.d/homensai-ov: the enable first installs
      the service and its extras like `mode confirm` (VPN-OWN-698), or refuses at once (VPN-OWN-699) - never the 120 s wait for an
      absent daemon and the rollback (VPN-OWN-137). Both twins alike (service_ensure), wired into enable_check and the enable itself.
  W2  the package postinst syncs the note on GL's admin pages (homensai-ov-glui.sh sync) after every install / upgrade / reinstall.
  W3  the router test kit refuses a reinstall of the same version (it resets the consent) unless --allow-same-version.
  rc5 (rc4 critics A2 / B2): consent != 1 -> nothing installed on either path of either twin (A2 LOW-5); the enable installs the
      service only after its gate (B2 LOW-1); the GL page note of service_ensure is synced in the background, never waited for under
      the module lock (B2 LOW-2); the kit names the build of a same-version reinstall (A2 / B2 LOW-4)."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent.parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str((PKG / 'py').resolve()))
import ov_codes  # noqa: E402
import ov_exec  # noqa: E402
import ov_main  # noqa: E402
import ov_mode  # noqa: E402

LUA = shutil.which('lua5.1')
DRIVER = HERE / 'ov_driver_svc111.lua'
INIT = '#!/bin/sh /etc/rc.common\n# test init\nstop_service() {\n}\n'
C = ov_codes.code


class Ctx:
    def __init__(self):
        self.runs = []

    def run(self, argv, *a, **k):
        self.runs.append(list(argv))
        return 0, '', ''


def py_ensure(root, src=None, dst=None, rcd=None, glui=None):
    a = ov_main.App.__new__(ov_main.App)
    a.root = root
    a.ctx = Ctx()
    said = []
    a.say = lambda code, fields=(): said.append([code, [list(x) for x in fields]]) or code
    if src:
        a.SERVICE_SRC = src
    if dst:
        a.SERVICE_DST = dst
    if rcd:
        a.RC_D = rcd
    if glui:
        a.GLUI_SH = glui
    res = a.service_ensure('enable')
    return {'res': res, 'said': said, 'runs': a.ctx.runs}


def lua_ensure(root, src=None, dst=None, rcd=None, glui=None):
    case = {'dir': str((PKG / 'lua').resolve()), 'root': root}
    for k, v in (('src', src), ('dst', dst), ('rcd', rcd), ('glui', glui)):
        if v:
            case[k] = v
    env = dict(os.environ, OV_MAIN_LIB='1')
    r = subprocess.run([LUA, str(DRIVER)], input=json.dumps(case), capture_output=True, text=True, encoding='utf-8', timeout=60, env=env)
    if r.returncode != 0:
        raise AssertionError('driver failed: ' + r.stderr[-2000:])
    out = json.loads(r.stdout)
    out['said'] = [[c, f if isinstance(f, list) else []] for c, f in (out.get('said') or [])]
    out['runs'] = out.get('runs') if isinstance(out.get('runs'), list) else []
    return out


class Ensure(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def twins(self):
        return [('py', py_ensure)] + ([('lua', lua_ensure)] if LUA else [])

    def fresh(self, name, src=True, dst=False):
        root = self.tmp / name
        if src:
            p = root / ov_main.App.SERVICE_SRC.lstrip('/')
            p.parent.mkdir(parents=True)
            p.write_bytes(INIT.encode())
        if dst:
            p = root / ov_main.App.SERVICE_DST.lstrip('/')
            p.parent.mkdir(parents=True)
            p.write_bytes(b'#!/bin/sh /etc/rc.common\n# old copy\n')
        return root

    def test_missing_service_is_installed_with_its_extras(self):
        for tw, fn in self.twins():
            root = self.fresh('miss-' + tw)
            r = fn(str(root))
            self.assertIsNone(r['res'], tw)
            self.assertEqual((root / ov_main.App.SERVICE_DST.lstrip('/')).read_text(), INIT, tw)
            self.assertEqual(len(r['said']), 1, (tw, r))
            code, fields = r['said'][0]
            self.assertEqual(code, C('OWN-SERVICE-REINSTALLED'), tw)
            self.assertEqual(fields[:2], [['service', 'installed'], ['action', 'enable']], tw)
            self.assertEqual([f[0] for f in fields[2:]], ['watchdog', 'ntp', 'upgrade', 'glui'], tw)
            self.assertEqual(r['runs'], [], 'a lab root runs nothing (%s)' % tw)
        if LUA:
            p = py_ensure(str(self.fresh('miss-p2')))
            q = lua_ensure(str(self.fresh('miss-l2')))
            self.assertEqual(p['said'], q['said'], 'the twins say the same line')

    def test_present_service_and_lab_layout_change_nothing(self):
        for tw, fn in self.twins():
            root = self.fresh('there-' + tw, dst=True)
            r = fn(str(root))
            self.assertEqual((r['res'], r['said'], r['runs']), (None, [], []), tw)
            self.assertIn('old copy', (root / ov_main.App.SERVICE_DST.lstrip('/')).read_text(), 'never rewritten by the enable')
            root = self.fresh('lab-' + tw, src=False)
            r = fn(str(root))
            self.assertEqual((r['res'], r['said'], r['runs']), (None, [], []), tw)
            self.assertFalse((root / ov_main.App.SERVICE_DST.lstrip('/')).exists())

    def test_cannot_install_refuses_at_once(self):
        for tw, fn in self.twins():
            root = self.fresh('bad-' + tw)
            (root / 'etc').mkdir()
            (root / 'etc' / 'init.d').write_text('a file where the directory belongs')
            r = fn(str(root))
            self.assertEqual(r['res'], C('OWN-SERVICE-MISSING'), tw)
            self.assertEqual(r['said'], [[C('OWN-SERVICE-MISSING'), [['service', 'error'], ['action', 'enable']]]], tw)
            self.assertEqual(r['runs'], [], tw)

    def test_router_branch_enable_link_and_absent_package_file(self):
        for tw, fn in self.twins():
            d = self.tmp / ('router-' + tw)
            rcd = d / 'rc.d'
            rcd.mkdir(parents=True)
            dst = d / 'homensai-ov'
            dst.write_text(INIT)
            # the copy is there, its autostart link is not -> `enable`, said once
            r = fn('', src=str(d / 'src.init'), dst=str(dst), rcd=str(rcd))
            self.assertEqual(r['res'], None, tw)
            self.assertEqual(r['runs'], [[str(dst), 'enable']], tw)
            self.assertEqual(r['said'], [[C('OWN-SERVICE-REINSTALLED'), [['service', 'enabled'], ['action', 'enable']]]], tw)
            (rcd / 'S99homensai-ov').write_text('')
            r = fn('', src=str(d / 'src.init'), dst=str(dst), rcd=str(rcd))
            self.assertEqual((r['res'], r['said'], r['runs']), (None, [], []), tw)
            # no copy, the package file there: installed (the router path runs `enable` itself)
            dst.unlink()
            (d / 'src.init').write_bytes(INIT.encode())
            r = fn('', src=str(d / 'src.init'), dst=str(dst), rcd=str(rcd))
            self.assertEqual(r['res'], None, tw)
            self.assertEqual(r['runs'][0], [str(dst), 'enable'], tw)
            self.assertEqual(r['said'][0][0], C('OWN-SERVICE-REINSTALLED'), tw)
            self.assertEqual(dst.read_text(), INIT)
            # neither: a test layout, nothing to ensure (the enable goes on as before)
            dst.unlink()
            (d / 'src.init').unlink()
            r = fn('', src=str(d / 'src.init'), dst=str(dst), rcd=str(rcd))
            self.assertEqual((r['res'], r['said'], r['runs']), (None, [], []), tw)

    def test_glui_note_in_the_background(self):
        """rc5 (critic B2 LOW-2): service_ensure runs under the module lock in enable_check - the note's helper (nginx -t / reload, up to
        60 s) is started in the background (`timeout 60 ... sync &`), never waited for; the argv passes the real guard"""
        for tw, fn in self.twins():
            d = self.tmp / ('glui-' + tw)
            rcd = d / 'rc.d'
            rcd.mkdir(parents=True)
            (d / 'src.init').write_bytes(INIT.encode())
            glui = d / 'glui.sh'
            glui.write_text('echo installed\n')
            dst = d / 'homensai-ov'
            r = fn('', src=str(d / 'src.init'), dst=str(dst), rcd=str(rcd), glui=str(glui))
            self.assertIsNone(r['res'], tw)
            bg = ['sh', '-c', 'timeout 60 /bin/sh %s sync </dev/null >/dev/null 2>&1 &' % glui]
            self.assertIn(bg, r['runs'], tw)
            self.assertFalse([x for x in r['runs'] if x[:2] == ['/bin/sh', str(glui)]], 'never waited for (%s)' % tw)
            self.assertIsNone(ov_exec.argv_problem(bg))
            self.assertIn(['glui', 'bg'], r['said'][0][1], tw)


def app_case(tmp, name, settings, src=True):
    base = Path(tmp) / name
    conf, ram, root = base / 'conf', base / 'ram', base / 'root'
    for x in (conf, ram, root):
        x.mkdir(parents=True)
    (conf / 'settings.json').write_text(json.dumps(settings))
    if src:
        p = root / ov_main.App.SERVICE_SRC.lstrip('/')
        p.parent.mkdir(parents=True)
        p.write_bytes(INIT.encode())
    return {'op': 'app', 'dir': str((PKG / 'lua').resolve()), 'conf': str(conf), 'ram': str(ram), 'root': str(root)}


def py_app(case):
    said, runs, gates = [], [], []
    app = ov_main.App(case['conf'], case['ram'], out=said.append)
    app.root = case['root']
    app.ctx.run = lambda argv, *a, **k: runs.append(list(argv)) or (0, '', '')
    if case.get('gate_refuse'):
        app.gate = lambda *a, **k: gates.append(1) or {'ok': False, 'code': 'VPN-OWN-466', 'reasons': ['VPN-OWN-466']}
    chk, start = (None, False) if case.get('skip_check') else app.enable_check()
    en = app.cmd_enable()
    return {'chk': chk, 'start': start, 'en': en, 'said': said, 'runs': runs, 'gates': len(gates)}


def lua_app(case):
    r = subprocess.run([LUA, str(DRIVER)], input=json.dumps(case), capture_output=True, text=True, encoding='utf-8', timeout=60,
                       env=dict(os.environ, OV_MAIN_LIB='1'))
    if r.returncode != 0:
        raise AssertionError('driver failed: ' + r.stderr[-2000:])
    out = json.loads(r.stdout)
    for k in ('said', 'runs'):
        out[k] = out[k] if isinstance(out.get(k), list) else []
    return out


class Consent(unittest.TestCase):
    """rc5 (critic A2 LOW-5, the main invariant of rc4c): without the owner's setting AND the confirmed warning (consent != 1) neither
    the button's check (enable_check) nor the enable itself (cmd_enable) installs anything - no service file, no extras, no 698, no
    command - in both twins. rc5 (critic B2 LOW-1): an enable the gate refuses installs nothing either."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def twins(self):
        return [('py', py_app)] + ([('lua', lua_app)] if LUA else [])

    def nothing_installed(self, case, out, tw):
        root = Path(case['root'])
        self.assertFalse((root / ov_main.App.SERVICE_DST.lstrip('/')).exists(), tw)
        for extra in (ov_main.App.NTP_DST, ov_main.App.UPG_DST):
            self.assertFalse((root / extra.lstrip('/')).exists(), (tw, extra))
        self.assertFalse([x for x in out['said'] if x.startswith(C('OWN-SERVICE-REINSTALLED'))], (tw, out['said']))
        # -112: cmd_enable ends its flash-journal record (tlog_end, a12-103) and asks the clock for its wall time - a read-only query
        # (`chronyc tracking`), never an install; every other command is one the refused enable must not run
        self.assertEqual([x for x in out['runs'] if x not in self.READ_ONLY], [], tw)

    READ_ONLY = (['chronyc', 'tracking'],)

    def test_no_consent_installs_nothing(self):
        for tw, fn in self.twins():
            for name, st, code in (('consent0', {'full_control': True, 'full_control_consent': 0}, C('OWN-CONSENT-MISSING')),
                                   ('old', {'full_control': True, 'full_control_consent': ov_mode.WARNING_VERSION + 1},
                                    C('OWN-CONSENT-MISSING')),
                                   ('setting-off', {'full_control': False, 'full_control_consent': ov_mode.WARNING_VERSION},
                                    C('OWN-MODE-NOT-ALLOWED'))):
                case = app_case(self.tmp, '%s-%s' % (tw, name), st)
                out = fn(case)
                self.assertEqual((out['chk'], out['start'], out['en']), (code, False, code), (tw, name))
                self.nothing_installed(case, out, '%s %s' % (tw, name))

    def test_gate_refused_enable_installs_nothing(self):
        for tw, fn in self.twins():
            case = dict(app_case(self.tmp, tw + '-gate', {'full_control': True, 'full_control_consent': ov_mode.WARNING_VERSION}),
                        gate_refuse=True, skip_check=True)
            out = fn(case)
            self.assertEqual((out['en'], out['gates']), ('VPN-OWN-466', 1), tw)
            self.nothing_installed(case, out, tw)

    def test_consent_given_check_installs(self):  # the control: with the consent the button's check installs the service (698)
        for tw, fn in self.twins():
            case = dict(app_case(self.tmp, tw + '-ok', {'full_control': True, 'full_control_consent': ov_mode.WARNING_VERSION}),
                        gate_refuse=True)
            out = fn(case)
            self.assertEqual((out['chk'], out['start']), (None, True), tw)
            self.assertTrue((Path(case['root']) / ov_main.App.SERVICE_DST.lstrip('/')).exists(), tw)
            self.assertEqual(len([x for x in out['said'] if x.startswith(C('OWN-SERVICE-REINSTALLED'))]), 1, tw)


class Wiring(unittest.TestCase):
    def test_enable_paths_call_ensure_in_both_twins(self):
        py = (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        lu = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        chk = py[py.index('    def enable_check(self):'):py.index('    OP_TTL = 900')]
        self.assertLess(chk.index("svc = self.service_ensure('enable')"), chk.index("op = ov_exec.read_json(self.r('enable-op.json'))"))
        self.assertGreater(chk.index("svc = self.service_ensure('enable')"), chk.index("if self.mode() != 'off':"))
        i = py.index('    def _cmd_enable(self):')
        en = py[i:py.index('        model = self.model()\n        if model is None:', i)]
        self.assertGreater(en.index("svc = self.service_ensure('enable')"), en.index('g = self.gate()'))  # rc5 (B2 LOW-1)
        self.assertGreater(en.index("svc = self.service_ensure('enable')"), en.index('a = self.mode_allowed()'))
        chk = lu[lu.index('function App:enable_check()'):]
        chk = chk[:chk.index("local op=E.read_json(self:r('enable-op.json'))")]
        self.assertIn("local svc=self:service_ensure('enable')", chk)
        self.assertIn('if svc~=nil then return svc,false end', chk)
        en = lu[lu.index('function App:cmd_enable0()'):]
        en = en[:en.index('local model=self:model()')]
        self.assertGreater(en.index("local svc=self:service_ensure('enable')"), en.index('local g=self:gate(false)'))  # rc5 (B2 LOW-1)
        self.assertIn('local a=self:mode_allowed()', en)

    def test_codes(self):
        lu = (PKG / 'lua' / 'ov_codes.lua').read_text(encoding='utf-8')
        for c, k, cls in (('VPN-OWN-698', 'OWN-SERVICE-REINSTALLED', 'info'), ('VPN-OWN-699', 'OWN-SERVICE-MISSING', 'perm')):
            r = ov_codes.CODES[c]
            self.assertEqual((r['key'], r['class'], r['number']), (k, cls, '005-015-' + c[-3:]))
            self.assertTrue(r['ru'] and r['en'])
            self.assertIn('{"%s","%s","%s",' % (c, k, cls), lu)
        self.assertIn('VPN ведёт GL', ov_codes.CODES['VPN-OWN-699']['ru'])
        self.assertIn('Подтвердить', ov_codes.CODES['VPN-OWN-699']['ru'])

    def test_postinst_syncs_glui(self):
        sys.path.insert(0, str(REPO / 'router'))
        import package_hooks
        post = package_hooks.scripts('9.9.9')['postinst']
        line = '/bin/sh /usr/lib/homensai-ov/service/homensai-ov-glui.sh sync >/dev/null 2>&1 || true'
        self.assertIn(line, post)
        self.assertLess(post.index(line), post.rindex('/etc/init.d/rpcd reload'))
        mk = (REPO / 'router' / 'package-hooks.mk').read_text(encoding='utf-8')
        self.assertIn('homensai-ov-glui.sh sync', mk, 'package-hooks.mk regenerated')

    def test_kit_refuses_same_version(self):
        kit = (REPO / 'router-test-kit' / '02-install.sh').read_text(encoding='utf-8')
        self.assertIn('--allow-same-version) ALLOW_SAME=1;;', kit)
        guard = kit[kit.index('SAME_VERSION=0'):kit.index('# Owner decision 07.11.2026')]
        self.assertIn('if [ "$(cat "$KIT/version.before" 2>/dev/null)" = "$EXPECTED_VERSION" ]; then', guard)
        self.assertIn('STOP: SAME-VERSION-REINSTALL', guard)
        self.assertIn('«Подтвердить»', guard)
        self.assertIn('exit 30', guard)
        self.assertLess(kit.index('SAME_VERSION=0'), kit.index('preinstall_backup\n'), 'refused before the router copy and the install')
        self.assertIn('opkg install --force-reinstall "$IPK"', kit)

    @unittest.skipUnless(shutil.which('sh'), 'sh not installed')
    def test_kit_guard_runs(self):
        kit = (REPO / 'router-test-kit' / '02-install.sh').read_text(encoding='utf-8')
        guard = kit[kit.index('SAME_VERSION=0'):kit.index('# Owner decision 07.11.2026')]
        with tempfile.TemporaryDirectory() as d:
            sha_a, sha_b = 'a' * 64, 'b' * 64
            # rc5 (critics A2 / B2 LOW-4): the installed build = the sha256 of the head entry of the recorded release chain
            line = ('{"entry":{"artifact":"x","date_utc":"2026-12-02T10:00:00Z","evidence_sha256":"%s","key_id":"0123456789abcdef",'
                    '"origin":"t","package_version":"2.1.0-x-1","prev":"%s","revoked":"","seq":1,"sha256":"%s","size":1,'
                    '"source_commit":"%s","version":"2.1.0-x"},"sig":"s"}\n')
            for before, allow, chain, rc, want in (
                    ('2.1.0-x-1', 0, None, 30, 'SAME-VERSION-REINSTALL build=unknown'),
                    ('2.1.0-x-1', 0, sha_a, 30, 'SAME-VERSION-REINSTALL build=same'),
                    ('2.1.0-x-1', 0, sha_b, 30, 'другая сборка той же версии'),
                    ('2.1.0-x-1', 1, sha_b, 0, 'SAME=1'), ('2.1.0-x-0', 0, sha_b, 0, 'SAME=0'), ('', 0, None, 0, 'SAME=0')):
                Path(d, 'version.before').write_text(before + '\n' if before else '')
                ch = Path(d, 'chain.jsonl')
                if chain:
                    ch.write_text(line % ('c' * 64, 'd' * 64, chain, 'e' * 40), encoding='utf-8')
                elif ch.exists():
                    ch.unlink()
                script = 'KIT=%s\nINSTALLED_CHAIN=%s\nSHA=%s\nEXPECTED_VERSION=2.1.0-x-1\nALLOW_SAME=%d\n%s\necho SAME=$SAME_VERSION\n' % (
                    Path(d).as_posix(), ch.as_posix(), sha_a, allow, guard)
                r = subprocess.run(['sh', '-c', script], capture_output=True, text=True, encoding='utf-8')
                self.assertEqual(r.returncode, rc, (before, allow, chain, r.stderr))
                self.assertIn(want, r.stdout + r.stderr, (before, allow, chain))
                if chain == sha_b and rc == 30:
                    self.assertIn('installed sha256 ' + sha_b, r.stderr)


if __name__ == '__main__':
    unittest.main()
