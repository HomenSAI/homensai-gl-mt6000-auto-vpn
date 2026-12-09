# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-104 (stand MT3000 on -102, golden rule with the bridge on and «all WireGuard dead, bridge on» again82, 29.11
00:53-02:38): the daemon crashed at 01:08:27, 01:44:01 ... 02:19:05 with `lua: ov_exec: unsafe command argument` (ov_main.lua:4535 = the
re-raise of the tick's pcall) -> procd crash loop -> the watchdog returned to GL (VPN-OWN-354 reason=watchdog-crashloop); again82 tried 1
of 8 WireGuard servers while the bridge started 8 times. Both twins (Python reference; the Lua twin through tests/ov_driver_fix104.lua with
the REAL executor, os.execute recorded):
  1  root cause: ov_plan.WG_KICK_SH (a12-100, the handshake kick of a WireGuard member that carries no channel = exactly the WG walk behind a
     live OpenVPN bridge) held a single quote (the awk program) and goes as an argv element of `sh -c`; the Lua executor single-quotes every
     argument and refuses one with a quote - the kick raised right after every committed server change of t1 (VPN-OWN-022 kind=server, then
     no VPN-OWN-373 / 012: the daemon was gone). The Python twin runs argv without a shell, so its tests never saw it. Now the text has no
     quote (the awk program in double quotes, $ escaped);
  2  diagnostics: the refusal names the argument (index, kind, why, the first bad byte, a sanitised 40-character preview: secrets ->
     @secret, WireGuard-like keys -> @key) and the caller (file:line), in both twins;
  3  robustness: ov_exec Ctx.run refuses such an argv BEFORE anything runs, says VPN-OWN-383 and returns 126 (the step / action fails like
     any refused command), never an error that kills the daemon; the Python twin refuses the same arguments (an argv that works only in
     the reference fails here, not on the router); a refusal raised past Ctx.run ends only that tick (VPN-OWN-383 where=tick)."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_exec  # noqa: E402
import ov_main  # noqa: E402
import ov_plan  # noqa: E402
from test_ov_srv import LUA  # noqa: E402

C = ov_codes.code
PUB1 = 'A' * 43 + '='
PUB2 = 'Bb+/' * 10 + 'xyz='
# stand -102 again82 bridge on: the channel is carried by the OpenVPN member v1 (VPN-OWN-175 bridge=start), the WireGuard member t1 walks
MODEL = {'channels': [{'id': 'c1', 'role': 'pair', 'active': 'v1', 'members': ['t1', 'v1']}],
         'tunnels': [{'id': 't1', 'dev': 'ovw1'}, {'id': 'v1', 'dev': 'ovo1'}],
         'servers': [{'id': 's6', 'pub': PUB2, 'keepalive': 25}]}


def lab():
    d = tempfile.mkdtemp()
    conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
    for x in (conf, ram):
        os.makedirs(x)
    with open(os.path.join(conf, 'mode.json'), 'w') as f:
        json.dump({'mode': 'on'}, f)
    return d, conf, ram


def run_lua(case, lib=LIBLUA):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_fix104.lua'), str(lib)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'), timeout=60)
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-1500:]))
    out = json.loads(r.stdout.strip().splitlines()[-1])
    for k in ('said', 'lines', 'res'):
        if out.get(k) == {}:
            out[k] = []
    return out


# argv cases (JSON for the Lua driver: null = a hole / nil, {"n": x} = a number, {"b": x} = a boolean, {"t": 1} = a table)
CASES = [
    (['wg', 'show', 'ovw1'], ['wg', 'show', 'ovw1']),
    (['sh', '-c', 'a \'b\' c'], ['sh', '-c', 'a \'b\' c']),
    (['echo', 'x\ny'], ['echo', 'x\ny']),
    (['echo', 'x\x00y'], ['echo', 'x\x00y']),
    (['wg', 'set', 'ovw1', 'persistent-keepalive', 25], ['wg', 'set', 'ovw1', 'persistent-keepalive', {'n': 25}]),
    (['ip', None, 'x'], ['ip', None, 'x']),
    (['ip', True], ['ip', {'b': True}]),
    (['ip', ['x']], ['ip', {'t': 1}]),
    (['wg', 'set', 'ovw1', 'peer', PUB1 + "'"], ['wg', 'set', 'ovw1', 'peer', PUB1 + "'"]),
    (['x', "the secret-value-123 and a quote '"], ['x', "the secret-value-123 and a quote '"]),
    (['x', 'é\'' + 'z.' * 30], ['x', 'é\'' + 'z.' * 30]),
]
SECRETS = {'ovpn_pass': 'secret-value-123', 'empty': ''}


class Python(unittest.TestCase):
    def test_1_the_kick_argv_is_accepted_now(self):
        argv = ov_plan.wg_kick_argv('ovw1', PUB2, 25)
        self.assertNotIn("'", ov_plan.WG_KICK_SH)
        self.assertIsNone(ov_exec.argv_problem(argv))

    def test_1_reproduction_the_old_kick_text_is_refused(self):
        # the -100 ... -103 text (stand -102): the awk program in single quotes - exactly what the Lua daemon died on
        old = ov_plan.WG_KICK_SH.replace('"\\$1==k && \\$2>0 {f=1} END {exit !f}"', "'$1==k && $2>0 {f=1} END {exit !f}'")
        self.assertNotEqual(old, ov_plan.WG_KICK_SH)
        pr = ov_exec.argv_problem(['sh', '-c', old, 'sh', 'ovw1', PUB2, '25'])
        self.assertEqual((pr['i'], pr['kind'], pr['why']), (3, 'string', 'quote'))
        self.assertEqual(old[pr['at'] - 1], "'")

    def test_2_problem_fields(self):
        res = [ov_exec.argv_problem(py, SECRETS) for py, _l in CASES]
        self.assertIsNone(res[0])
        self.assertEqual(res[1], {'i': 3, 'kind': 'string', 'why': 'quote', 'at': 3, 'preview': 'a ?b? c'})
        self.assertEqual(res[2]['why'], 'newline')
        self.assertEqual(res[3]['why'], 'nul')
        self.assertEqual(res[4], {'i': 5, 'kind': 'number', 'why': 'type', 'at': None, 'preview': '25'})
        self.assertEqual(res[5], {'i': 2, 'kind': 'nil', 'why': 'type', 'at': None, 'preview': 'nil'})
        self.assertEqual(res[6]['kind'], 'boolean')
        self.assertEqual(res[7]['kind'], 'table')
        self.assertEqual(res[8]['preview'], '@key?')  # a WireGuard-like key never shows
        self.assertEqual(res[9]['preview'], '@secret')  # a secret value of the module never shows
        self.assertEqual(len(res[10]['preview']), 40)
        self.assertEqual(ov_exec.argv_problem('sh -c x')['why'], 'list')

    def test_3_run_refuses_before_anything_runs(self):
        d, conf, ram = lab()
        self.addCleanup(shutil.rmtree, d, True)
        lines = []
        ctx = ov_exec.Ctx(conf, ram, SECRETS, log=lines.append)
        called = []
        real = subprocess.run
        subprocess.run = lambda *a, **k: called.append(a)  # nothing may run
        try:
            rc, out, err = ctx.run(['wg', 'set', 'ovw1', 'persistent-keepalive', 25])
        finally:
            subprocess.run = real
        self.assertEqual((rc, out, called), (126, '', []))
        self.assertTrue(err.startswith(ov_exec.ARGV_REFUSED + ' #5 (number, type) [25] cmd=wg caller=test_ov_fix104.py:'), err)
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith(C('OWN-ARGV-REFUSED') + ' arg=5 kind=number why=type at=- preview=25 cmd=wg '
                                            'caller=test_ov_fix104.py:'), lines[0])

    def test_3_the_kick_through_the_real_executor(self):
        d, conf, ram = lab()
        self.addCleanup(shutil.rmtree, d, True)
        lines = []
        app = ov_main.App(conf, ram, out=lines.append)
        called = []
        real = subprocess.run

        class R:
            returncode, stdout, stderr = 0, b'', b''
        subprocess.run = lambda argv, *a, **k: called.append(argv) or R()
        try:
            argv = app.wg_kick(MODEL, 't1', 's6')
        finally:
            subprocess.run = real
        self.assertEqual(called, [argv])
        self.assertEqual(argv[:3], ['sh', '-c', ov_plan.WG_KICK_SH])
        self.assertEqual([x.split()[0] for x in lines], [C('OWN-WG-KICK')])

    def test_3_tick_catches_a_raised_refusal(self):
        self.assertTrue(issubclass(ov_exec.ArgvRefused, ValueError))
        py = (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        lua = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        self.assertIn("except ov_exec.ArgvRefused as e:", py)
        self.assertIn("self.say(C('OWN-ARGV-REFUSED'), [['where', 'tick'], ['error', str(e)[:96]]])", py)
        self.assertIn("if type(err)=='string' and string.sub(err,1,#E.ARGV_REFUSED)==E.ARGV_REFUSED then", lua)
        # a12-107: an EROFS error (the read-only flash) ends the tick too; anything else is raised as before
        self.assertIn("self:say(C('OWN-ARGV-REFUSED'),{{'where','tick'},{'error',string.sub(err,1,96)}})\n"
                      "        elseif E.erofs(err) then self:flash_ro_enter('tick')  -- a12-107: ends this tick only (see py)\n"
                      "        else error(err,0) end", lua)

    def test_codes(self):
        self.assertEqual(C('OWN-ARGV-REFUSED'), 'VPN-OWN-383')
        self.assertEqual(ov_codes.CODES['VPN-OWN-383']['class'], 'perm')


@unittest.skipUnless(LUA, 'lua5.1 not installed')
class Lua(unittest.TestCase):
    def test_2_problem_twin(self):
        out = run_lua({'op': 'problem', 'argvs': [lu for _p, lu in CASES], 'secrets': SECRETS})
        for (py, _l), lres in zip(CASES, out['res']):
            pres = ov_exec.argv_problem(py, SECRETS)
            if lres is not None and pres is not None:
                pres = dict(pres)
                # Lua counts bytes, Python characters: the only difference is a non-ASCII text before the bad byte
                bad = py[pres['i'] - 1]
                if isinstance(bad, str) and any(ord(ch) > 127 for ch in bad):
                    lres['at'] = pres['at']
                    self.assertEqual(lres['preview'][:2], '??')
                    lres['preview'] = pres['preview']
            self.assertEqual(lres, pres, py)

    def test_1_reproduction_and_fix_the_kick_through_the_real_executor(self):
        d, conf, ram = lab()
        self.addCleanup(shutil.rmtree, d, True)
        out = run_lua({'op': 'kick', 'conf': conf, 'ram': ram, 'model': MODEL, 'tid': 't1', 'sid': 's6'})
        self.assertTrue(out['ok'], out.get('err'))  # -100 ... -103: «ov_exec: unsafe command argument» raised here (the daemon died)
        self.assertEqual((out['execs'], out['sh']), (1, True))
        self.assertEqual(out['argv'][:3], ['sh', '-c', ov_plan.WG_KICK_SH])
        self.assertEqual(out['said'], [C('OWN-WG-KICK')])

    def test_3_run_refuses_with_126_and_names_the_caller(self):
        d, conf, ram = lab()
        self.addCleanup(shutil.rmtree, d, True)
        out = run_lua({'op': 'run', 'conf': conf, 'ram': ram, 'argv': ['wg', 'set', 'ovw1', 'persistent-keepalive', {'n': 25}]})
        self.assertTrue(out['ok'], out.get('err'))
        self.assertEqual((out['rc'], out['execs']), (126, 0))  # nothing ran
        self.assertTrue(out['err'].startswith(ov_exec.ARGV_REFUSED + ' #5 (number, type) [25] cmd=wg caller=ov_driver_fix104.lua:'),
                        out['err'])
        self.assertEqual(len(out['lines']), 1)
        self.assertRegex(out['lines'][0], r'^VPN-OWN-383 arg=5 kind=number why=type at=- preview=25 cmd=wg caller=ov_driver_fix104\.lua:\d+$')
        out = run_lua({'op': 'run', 'conf': conf, 'ram': ram, 'secrets': SECRETS, 'argv': ['x', 'pw secret-value-123\n']})
        self.assertEqual(out['rc'], 126)
        self.assertNotIn('secret-value-123', json.dumps(out))
        self.assertIn('preview=@secret', out['lines'][0])

    def test_3_a_raise_past_run_names_the_argument_and_the_caller(self):
        d, conf, ram = lab()
        self.addCleanup(shutil.rmtree, d, True)
        out = run_lua({'op': 'shq', 'path': os.path.join(ram, 'f.json'), 'mode': "6'00"})
        self.assertFalse(out['ok'])
        self.assertTrue(out['err'].startswith(ov_exec.ARGV_REFUSED + ' #1 (string, quote at 2) [6?00] cmd=- caller='), out['err'])
        self.assertNotIn('caller=ov_exec.lua', out['err'])
        self.assertNotIn('\n', out['err'])


# ------------------------------------------------------------------------------------------- 4 (stand -103 restart82 r2): the probe rule left
class ProbeLeftover(unittest.TestCase):
    """The first start of ovo2 after an enable connected, then `ip rule add priority 5102 oif ovo2 lookup 5302` failed «File exists» (a rule
    left by a process that ended without the module: the -102 crash loop / the watchdog's restore) -> VPN-OWN-120 why=cmd, 244 why=dead.
    The real I/O start removes the free device's leftover probe rule and table first (blind)."""
    WANT = ['ip rule del priority 5102 oif ovo2 lookup 5302', 'ip route flush table 5302', 'proc start']  # a12-105: the full spec

    def test_python(self):
        import ov_ovrun
        runs = []

        class FakeProc:
            def __init__(self, *a):
                pass

            def start(self):
                runs.append('proc start')
                return None
        with unittest.mock.patch.object(ov_ovrun, 'run', lambda argv, timeout=10: runs.append(' '.join(argv)) or (2, '', '')), \
                unittest.mock.patch.object(ov_ovrun, 'Proc', FakeProc):
            _p, err = ov_ovrun.RealIO({}).start({'servers': []}, 0, 'ovo2', '/nonexistent')
        self.assertEqual((runs, err), (self.WANT, None))

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua(self):
        out = run_lua({'op': 'iostart', 'dev': 'ovo2'})
        self.assertEqual((out['runs'], out['err']), (self.WANT, None))


# ------------------------------------------------------------------------------------- 5 (stand -103 toggle82): GL OpenVPN after the hand-off
P1 = 'P 4100 ovpnclient3\nE\n'
P2 = 'P 4100 ovpnclient3\nP 4300 ovpnclient2\nE\n'
NONE = 'E\n'
GLO = {'devs': ['ovpnclient3'], 'hosts': ['187.13.8.120'], 'any': False}


def run_gone_py(case):
    out = {'lines': [], 'runs': []}
    app = ov_main.App(case['conf'], case['ram'], out=out['lines'].append)
    clk = {'t': 100.0}
    app.ctx.clock = lambda: clk['t']
    app.ctx.boot_id = lambda: 'b1'

    def sleep(s):
        clk['t'] += s
    app.ctx.sleep = sleep
    n = [0]

    def run(argv, stdin=None, *a, **k):
        if argv[:2] == ['sh', '-s'] and stdin == ov_plan.GL_OVPN_PIDS:
            if argv[2:] == ['kill']:
                out['runs'].append('kill')
                return 0, '', ''
            n[0] += 1
            out['runs'].append('read')
            r = case['reads'][min(n[0], len(case['reads'])) - 1]
            return r[0], r[1], ''
        out['runs'].append(' '.join(argv))
        return 1, '', ''
    app.ctx.run = run
    out['devs'] = app.gl_ovpn_gone(case['glo'])
    out['waited'] = clk['t'] - 100.0
    out['cool'] = ov_exec.read_json(os.path.join(case['ram'], 'gl-ovpn-cool.json'))
    out['said'] = [x.split()[0] for x in out['lines']]
    return out


class GoneMixin:
    def case(self, reads, glo=GLO):
        d, conf, ram = lab()
        self.addCleanup(shutil.rmtree, d, True)
        return {'op': 'gone', 'conf': conf, 'ram': ram, 'reads': reads, 'glo': glo}

    def test_nothing_left_nothing_said(self):
        out = self.drive(self.case([[0, NONE]]))
        self.assertEqual((out['devs'], out['runs'], out['said'], out['waited']), ([], ['read'], [], 0))
        out = self.drive(self.case([[1, '']]))  # unread: as before (nothing waited, nothing killed)
        self.assertEqual((out['devs'], out['runs'], out['said']), ([], ['read'], []))

    def test_stand103_toggle82_the_exit_notification_is_waited_for(self):
        out = self.drive(self.case([[0, P1]] * 10 + [[0, NONE]]))  # GL's openvpn ends ~5 s after its SIGTERM
        self.assertEqual(out['devs'], ['ovpnclient3'])
        self.assertEqual(out['runs'], ['read'] * 11)  # no kill
        self.assertEqual(out['waited'], 5.0)
        self.assertEqual(out['said'], [C('OWN-GL-OVPN-LEFT')])
        self.assertIn('devs=ovpnclient3 waited_s=5.0 killed=0', out['lines'][0])
        self.assertIsNone(out['cool'])  # a client the copy knew: its stop record was written by gl_cool_write already

    def test_one_that_stays_is_killed_after_the_wait(self):
        out = self.drive(self.case([[0, P1]]))
        self.assertEqual(out['runs'], ['read'] * 25 + ['kill'])
        self.assertEqual(out['waited'], 12.0)
        self.assertIn('devs=ovpnclient3 waited_s=12.0 killed=1', out['lines'][0])

    def test_a_client_raised_after_the_copy_joins_the_stop_record(self):
        # the coordinator's race: the watch raised GL's clients right before the enable - a client the copy did not see
        out = self.drive(self.case([[0, P2], [0, NONE]], glo=None))
        self.assertEqual(out['devs'], ['ovpnclient2', 'ovpnclient3'])
        self.assertEqual(out['said'], [C('OWN-GL-OVPN-LEFT'), C('OWN-OVPN-GL-SESSION')])
        self.assertEqual((out['cool']['any'], out['cool']['hosts']), (True, []))
        out = self.drive(self.case([[0, P2], [0, NONE]]))
        self.assertEqual((out['cool']['any'], out['cool']['hosts']), (True, ['187.13.8.120']))


class GonePython(GoneMixin, unittest.TestCase):
    drive = staticmethod(run_gone_py)


@unittest.skipUnless(LUA, 'lua5.1 not installed')
class GoneLua(GoneMixin, unittest.TestCase):
    @staticmethod
    def drive(case):
        out = run_lua(case)
        for k in ('devs', 'runs'):
            if out.get(k) == {}:
                out[k] = []
        if out.get('cool') is not None and out['cool'].get('hosts') == {}:
            out['cool']['hosts'] = []
        return out


@unittest.skipUnless(os.name == 'posix' and shutil.which('sh') is not None, 'needs a POSIX sh')
class GlPidsInAShell(unittest.TestCase):
    """GL_OVPN_PIDS with a fake /proc (HV_ROOT) and a stub pidof: only GL clients; `kill` kills the real process behind the pid."""

    def test_read_and_kill(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        victim = subprocess.Popen(['sleep', '60'])
        self.addCleanup(lambda: victim.poll() is None and victim.kill())
        z = '\x00'
        root, b = Path(d) / 'root', Path(d) / 'bin'
        files = {'proc/%d/cmdline' % victim.pid: z.join(['/usr/sbin/openvpn', '--syslog', 'ovpnclient3', '--dev', 'ovpnclient3', '']),
                 'proc/4200/cmdline': z.join(['/usr/sbin/openvpn', '--dev', 'ovo1', '--writepid', '/var/run/homensai-ov/ovpn/p', '']),
                 'proc/4300/cmdline': z.join(['/usr/sbin/openvpn', '--dev', 'ovpnclient2;x', ''])}
        for p, text in files.items():
            (root / p).parent.mkdir(parents=True, exist_ok=True)
            (root / p).write_text(text)
        b.mkdir()
        (b / 'pidof').write_text('#!/bin/sh\n[ "$1" = openvpn ] && echo "%d 4200 4300"\n' % victim.pid)
        os.chmod(b / 'pidof', 0o755)
        env = dict(os.environ, PATH='%s:%s' % (b, os.environ.get('PATH', '')), HV_ROOT=str(root))
        r = subprocess.run(['sh', '-s'], input=ov_plan.GL_OVPN_PIDS, capture_output=True, text=True, timeout=30, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(ov_plan.gl_ovpn_pids(r.stdout), {'pids': [str(victim.pid)], 'devs': ['ovpnclient3']})
        self.assertIsNone(victim.poll())
        r = subprocess.run(['sh', '-s', 'kill'], input=ov_plan.GL_OVPN_PIDS, capture_output=True, text=True, timeout=30, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(victim.wait(timeout=10), -9)

    def test_twin_texts(self):
        lua = (PKG / 'lua' / 'ov_plan.lua').read_text(encoding='utf-8')
        m = re.search(r'M\.GL_OVPN_PIDS=\[==\[(.*?)\]==\]', lua, re.S)
        self.assertEqual(m.group(1), ov_plan.GL_OVPN_PIDS)
        self.assertIn('self.gl_cool_write(glo)  # from now on the provider may still hold GL\'s sessions at those hosts\n'
                      '        self.gl_ovpn_gone(glo)', (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8'))
        self.assertIn("self:gl_cool_write(glo)  -- from now on the provider may still hold GL's sessions at those hosts\n"
                      "  self:gl_ovpn_gone(glo)", (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8'))


class Sources(unittest.TestCase):
    def test_no_single_quote_in_a_sh_c_constant_of_the_lua_plan(self):
        """Every module-level text of the Lua plan that goes as the script of `sh -c` (not `sh -s` stdin) has no single quote."""
        lua = (PKG / 'lua' / 'ov_plan.lua').read_text(encoding='utf-8')
        self.assertIn("{'sh','-c',M.WG_KICK_SH,'sh',dev,pub,tostring(ka(keepalive))}", lua)
        m = re.search(r'M\.WG_KICK_LOOP=\[==\[(.*?)\]==\]', lua)
        self.assertEqual(m.group(1), ov_plan.WG_KICK_LOOP)
        self.assertNotIn("'", m.group(1))


if __name__ == '__main__':
    unittest.main()
