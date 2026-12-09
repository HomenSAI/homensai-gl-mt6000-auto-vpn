# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-73: OpenVPN WITHOUT the management interface (stand -72e 24.11: GL 4.11 openvpn 2.6.12 refused
`--management`, the start waited 5 s per member, the tick 15 s, every WG step 51-76 s, no switch to OpenVPN after the walk).

- caps: the stand answer -> launch 'nomgmt'; a management build -> 'mgmt'; no binary -> None ('missing'); a launch option the
  binary rejects -> None ('options:<option>') - VPN-OWN-167;
- the launch without management: no management option, the login in <run dir>/auth (never in the argv), --version probe;
- the process log -> the same verdicts as the management session (CONNECTED + remote check, AUTH_FAILED once, one 'decide'
  per attempt end, our own stop is no failure, `Options error` / no binary = VPN-OWN-167);
- the executor (FakeIO): start failures back off 5 -> 10 -> ... s with no start in between; VPN-OWN-167 = never started again
  and no host hold; a success ends the backoff;
- the import: a binary that cannot run keeps the GL OpenVPN clients out of the pair and the lanes (VPN-OWN-167 notes);
- the real process (a fake `openvpn` script on PATH, posix only): the start returns at once (no wait for anything), the poll
  sees CONNECTED from the log, the 0600 auth file holds the login and the argv does not, the stop removes the run dir; an
  `Options error` process is VPN-OWN-167 at the next look;
- every pure case and the executor/process cases give the same answers in the Lua twin (ov_driver_n73.lua)."""
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
LIB = ROOT / '../files/usr/lib/homensai-ov'
sys.path.insert(0, str(LIB / 'py'))
sys.path.insert(0, str(HERE))
import gen_ov_cases_f6 as F6  # noqa: E402
import gen_ov_cases_g3 as G3  # noqa: E402
import ov_codes  # noqa: E402
import ov_import  # noqa: E402
import ov_ovnm as N  # noqa: E402
import ov_ovrun as R  # noqa: E402
import test_ov_core as core  # noqa: E402

LUA = shutil.which('lua5.1')
C = ov_codes.code
norm = core.norm

GL411 = ('Options error: Unrecognized option or missing or extra parameter(s) in [CMD-LINE]:1: management (2.6.12)\n'
         'Use --help for more information.\n')
GL411_VER = ('OpenVPN 2.6.12 aarch64-openwrt-linux-gnu [SSL (OpenSSL)] [LZO] [LZ4] [EPOLL] [MH/PKTINFO] [AEAD] [DCO]\n'
             'library versions: OpenSSL 1.1.1q  5 Jul 2022, LZO 2.10\n')
LAB_VER = 'OpenVPN 2.5.1 x86_64-pc-linux-gnu [SSL (OpenSSL)] [LZO] [LZ4] [EPOLL] [PKCS11] [MH/PKTINFO] [AEAD] built on May 14 2021\n'
OLD = 'Options error: Unrecognized option or missing or extra parameter(s) in [CMD-LINE]:1: data-ciphers (2.4.7)\n'
CAPS_IN = [[1, GL411], [0, GL411_VER], [0, LAB_VER], [127, ''], [1, OLD], [1, 'segfault'], [0, 'OpenVPN x'], [None, None]]
RUN_IN = [[0, GL411_VER], [1, OLD], [127, 'sh: openvpn: not found'], [1, ''], [1, 'Options error: something odd']]

# caps(): the answers of the caps probe and the launch probes, in call order
CAPS_RUNS = {
    'gl411': [[1, GL411], [0, GL411_VER]],
    'mgmt': [[0, LAB_VER], [0, LAB_VER]],
    'mgmt-full-refused': [[0, LAB_VER], [1, OLD], [0, LAB_VER]],
    'missing': [[127, '']],
    'old-binary': [[1, GL411], [1, OLD]],
}

LOGS = {
    'connected': ['OpenVPN 2.6.12 aarch64', 'TCP/UDP: Preserving recently used remote address: [AF_INET]10.31.0.2:1231',
                  '[so1.lab] Peer Connection Initiated with [AF_INET]10.31.0.2:1231', 'TUN/TAP device ovo1 opened',
                  'Initialization Sequence Completed'],
    'mismatch': ['Peer Connection Initiated with [AF_INET]10.31.0.9:1231', 'Initialization Sequence Completed'],
    'auth': ['AUTH: Received control message: AUTH_FAILED', 'SIGTERM[soft,auth-failure] received, process exiting'],
    'auth-exit-only': ['SIGTERM[soft,auth-failure] received, process exiting'],
    'tls': ['TLS Error: TLS key negotiation failed to occur within 20 seconds (check your network connectivity)',
            'TLS Error: TLS handshake failed', 'SIGUSR1[soft,tls-error] received, process restarting',
            'All connections have been connect-retry-max (1) times unsuccessful, exiting'],
    'silent': ['Server poll timeout, trying next remote entry...', 'SIGUSR1[soft,server_poll] received, process restarting'],
    'ping': ['Initialization Sequence Completed', 'Inactivity timeout (--ping-restart), restarting',
             'SIGUSR1[soft,ping-restart] received, process restarting'],
    'options': [GL411.split('\n')[0], 'Use --help for more information.'],
    'missing': ['sh: openvpn: not found'],
    'x509': ['VERIFY X509NAME ERROR: CN=so9.lab, must be CN=so1.lab', 'SIGUSR1[soft,tls-error] received, process restarting'],
    'fatal': ['Exiting due to fatal error'],
    'our-stop': ['Initialization Sequence Completed', 'SIGTERM[hard,] received, process exiting'],
    'gone-silent': ['TLS Error: TLS key negotiation failed to occur within 20 seconds'],
    'gone-nothing': [],
}
STOP_AFTER = {'our-stop': 1}  # the module itself stops after this many lines
GONE = ('gone-silent', 'gone-nothing', 'connected')


def log_run(name):
    s = N.session('10.31.0.2', 1231)
    out = []
    for i, ln in enumerate(LOGS[name]):
        if STOP_AFTER.get(name) == i:
            s = N.stopping(s)
        s, v = N.line(s, ln)
        out.append(v)
    if name in GONE:
        s, v = N.gone(s)
        out.append(v)
    return out


# the executor over a scripted I/O (FakeIO of ov_ovrun, shared with the Lua twin)
TUNNELS = [
    {'name': 'start-error-backs-off', 'script': {'start': {'ovo1': C('OWN-OVPN-FATAL')}},
     'ops': [['switch', 1000], ['switch', 1002], ['switch', 1005], ['switch', 1010], ['switch', 1016]]},
    {'name': 'unrunnable-at-start-never-again', 'script': {'start': {'ovo1': C('OWN-OVPN-UNRUNNABLE')}},
     'ops': [['switch', 1000], ['switch', 1100], ['switch', 5000]]},
    {'name': 'unrunnable-in-poll-no-host-hold', 'script': {'poll': [['down', {'code': C('OWN-OVPN-UNRUNNABLE'), 'decide': True,
                                                                          'why': 'options:data-ciphers'}]]},
     'ops': [['begin', 0, 1000], ['poll', 1001], ['switch', 1002]]},
    {'name': 'success-ends-the-backoff', 'script': {'start': {}, 'poll': [['up', {'code': C('OWN-OVPN-CONNECTED')}]],
                                                    'probe': [True]},
     'ops': [['preset_errs', 3, 900], ['begin', 0, 1000], ['poll', 1001], ['errs']]},
]


def tunnel_run(c, launch_lua=False):
    io_ = R.FakeIO(c['script'])
    t = R.Tunnel(G3.ENTRY, G3.TABLE, None, G3.RUN, G3.TARGET, io=io_, cfg={'stops': {'rules': G3.NO_GAP}})  # a12-82: the gap has its own tests
    out = []
    for op in c['ops']:
        if op[0] == 'switch':
            out.append(t.switch(op[1], wait=False))
        elif op[0] == 'begin':
            out.append(t.begin(op[1], op[2]))
        elif op[0] == 'poll':
            out.append(t.poll(op[1]))
        elif op[0] == 'preset_errs':
            t.errs = [op[1], op[2]]
            out.append(None)
        elif op[0] == 'errs':
            out.append(list(t.errs))
    return {'out': out, 'trace': io_.trace, 'held': (t.st or {}).get('held'), 'bad': t.bad}


IMPORT_IN = dict(F6.STAND)


def import_run(unrun):
    m, s = ov_import.import_gl(IMPORT_IN, {'ovpn_unrunnable': unrun} if unrun else None)
    return {'openvpn': [{k: e.get(k) for k in ('id', 'kind', 'code', 'reason')} for e in m['openvpn']],
            'channels': [c['members'] for c in m['channels']],
            'notes': [n for n in m['notes'] if n['code'] in (C('OWN-OVPN-UNRUNNABLE'), C('OWN-OVPN-DEFERRED'))],
            'secrets': sorted(k for k in s if k.startswith('ovpn:'))}


def caps_run(name):
    answers = list(CAPS_RUNS[name])
    calls = []

    def run(argv):
        calls.append(argv[-1] == '--version' and '--management' in argv and len(argv) == 5)
        return tuple(answers.pop(0)) if answers else (1, '')
    c = R.caps(run, '/var/run/homensai-ov/ovpn/probe')
    return {'caps': c, 'calls': calls}


def py_all():
    sp = N.probe_spec()
    return {
        'caps_of': [N.caps_of(rc, out) for rc, out in CAPS_IN],
        'run_check': [list(N.run_check(rc, out)) for rc, out in RUN_IN],
        'option_of': [N.option_of(x) for x in (GL411, OLD, 'no option here', '[CMD-LINE]:12: tls-crypt-v2 (2.5)')],
        'argv': N.argv(dict(sp, dev='ovo3'), '/var/run/homensai-ov/ovpn/ovo3/')[0],
        'argv_bad': N.argv(dict(sp, host='x'), '/var/run/homensai-ov/ovpn/ovo3')[1],
        'probe_argv': [N.probe_argv('nomgmt', '/var/run/homensai-ov/ovpn/probe'),
                       N.probe_argv('mgmt', '/var/run/homensai-ov/ovpn/probe')],
        'auth_text': [list(N.auth_text(u, p)) for u, p in (('user1', 'pass word'), ('a\nb', 'p'), ('u', ''), (None, 'p'),
                                                           ('u', 'x' * 257))],
        'logs': {k: log_run(k) for k in sorted(LOGS)},
        'backoff': [N.backoff_wait(n) for n in (0, 1, 2, 3, 6, 7, 99)],
        'tunnels': [tunnel_run(c) for c in TUNNELS],
        'caps': {k: caps_run(k) for k in sorted(CAPS_RUNS)},
        'imports': [import_run(None), import_run('options:data-ciphers')],
    }


def lua_all():
    case = {'caps_in': CAPS_IN, 'run_in': RUN_IN, 'logs': LOGS, 'stop_after': STOP_AFTER, 'gone': list(GONE),
            'tunnels': TUNNELS, 'entry': G3.ENTRY, 'table': G3.TABLE, 'run': G3.RUN, 'target': G3.TARGET,
            'caps_runs': CAPS_RUNS, 'import_in': IMPORT_IN}
    r = subprocess.run([LUA, str(HERE / 'ov_driver_n73.lua'), str(ROOT)], input=json.dumps(case), capture_output=True,
                       text=True, encoding='utf-8', timeout=120)
    if r.returncode != 0:
        raise AssertionError(r.stderr[-2000:])
    return json.loads(r.stdout)


PY = py_all()


class Caps(unittest.TestCase):
    def test_stand_answer_is_no_management(self):
        self.assertEqual(PY['caps_of'][0], {'mgmt': False, 'run': True, 'why': 'no-management', 'version': None})
        self.assertEqual(PY['caps_of'][2]['mgmt'], True)
        self.assertEqual(PY['caps_of'][3], {'mgmt': False, 'run': False, 'why': 'missing', 'version': None})
        self.assertEqual(PY['caps_of'][5]['why'], 'no-answer')

    def test_run_check(self):
        self.assertEqual(PY['run_check'], [[True, None], [False, 'options:data-ciphers'], [False, 'missing'], [False, 'missing'],
                                           [False, 'options']])
        self.assertEqual(PY['option_of'], ['management', 'data-ciphers', '', 'tls-crypt-v2'])

    def test_caps_launch(self):
        c = PY['caps']
        self.assertEqual(c['gl411']['caps']['launch'], 'nomgmt')
        self.assertEqual(c['gl411']['calls'], [True, False])
        self.assertEqual(c['gl411']['caps']['version'], '2.6.12')  # named by the launch probe
        self.assertEqual(c['mgmt']['caps']['launch'], 'mgmt')
        self.assertEqual(c['mgmt-full-refused']['caps']['launch'], 'nomgmt')  # fewer options: the launch without management
        self.assertEqual((c['missing']['caps']['launch'], c['missing']['caps']['why'], len(c['missing']['calls'])),
                         (None, 'missing', 1))
        self.assertEqual((c['old-binary']['caps']['launch'], c['old-binary']['caps']['run'], c['old-binary']['caps']['why']),
                         (None, False, 'options:data-ciphers'))


class Launch(unittest.TestCase):
    def test_argv_without_management(self):
        a = PY['argv']
        self.assertFalse([x for x in a if x.startswith('--management')])
        self.assertNotIn('unix', a)
        i = a.index('--auth-user-pass')
        self.assertEqual(a[i + 1], '/var/run/homensai-ov/ovpn/ovo3/auth')
        for x in ('--auth-nocache', '--auth-retry', '--writepid', '--verify-x509-name', '--pull-filter', '--nobind'):
            self.assertIn(x, a)
        self.assertEqual(PY['argv_bad']['code'], C('OWN-OVPN-SPEC-BAD'))
        self.assertEqual(PY['probe_argv'][0][-1], '--version')
        self.assertIn('--management', PY['probe_argv'][1])

    def test_auth_text(self):
        self.assertEqual(PY['auth_text'][0], ['user1\npass word\n', None])
        for x in PY['auth_text'][1:]:
            self.assertEqual(x, [None, C('OWN-OVPN-SECRET-BAD')])


class Logs(unittest.TestCase):
    def code(self, name, i):
        v = PY['logs'][name][i]
        return v and v['code']

    def test_verdicts(self):
        L = PY['logs']
        self.assertEqual(L['connected'][4], {'code': C('OWN-OVPN-CONNECTED'), 'remote': '10.31.0.2', 'rport': 1231,
                                             'mismatch': False})
        self.assertEqual(L['connected'][5], {'code': C('OWN-OVPN-FATAL'), 'decide': True})  # gone after CONNECTED, not by us
        self.assertTrue(L['mismatch'][1]['mismatch'])
        self.assertEqual(L['auth'], [{'code': C('OWN-OVPN-AUTH-FAILED'), 'auth': True},
                                     {'code': C('OWN-OVPN-AUTH-FAILED'), 'decide': True}])
        self.assertEqual(L['auth-exit-only'], [{'code': C('OWN-OVPN-AUTH-FAILED'), 'decide': True, 'auth': True}])
        self.assertEqual([v and v['code'] for v in L['tls']], [None, None, C('OWN-OVPN-TLS-ERROR'), None])
        self.assertEqual(L['silent'][1], {'code': C('OWN-OVPN-TLS-ERROR'), 'decide': True})
        self.assertEqual(L['ping'][2], {'code': C('OWN-OVPN-PING-RESTART'), 'decide': True})
        self.assertEqual(L['options'][0], {'code': C('OWN-OVPN-UNRUNNABLE'), 'decide': True, 'why': 'options:management'})
        self.assertEqual(L['missing'][0], {'code': C('OWN-OVPN-UNRUNNABLE'), 'decide': True, 'why': 'missing'})
        self.assertEqual(L['x509'][1]['code'], C('OWN-OVPN-TLS-ERROR'))
        self.assertEqual(L['fatal'][0], {'code': C('OWN-OVPN-FATAL'), 'decide': True})
        self.assertEqual(L['our-stop'], [{'code': C('OWN-OVPN-CONNECTED'), 'remote': None, 'rport': None, 'mismatch': False},
                                         None])
        self.assertEqual(L['gone-silent'][-1], {'code': C('OWN-OVPN-TLS-ERROR'), 'decide': True})
        self.assertEqual(L['gone-nothing'], [{'code': C('OWN-OVPN-FATAL'), 'decide': True}])

    def test_backoff(self):
        self.assertEqual(PY['backoff'], [0, 5, 10, 20, 120, 120, 120])


class Executor(unittest.TestCase):
    def test_start_error_backs_off(self):
        t = PY['tunnels'][0]
        starts = [x for x in t['trace'] if x[0] == 'start']
        self.assertEqual(len(starts), 3)  # 1000 start, 1002 held, 1005 start, 1010 held (10 s), 1016 start
        o = t['out']
        self.assertEqual((o[0]['backoff'], o[0]['retry_at']), (1, 1005))
        self.assertEqual((o[1]['ok'], o[1]['retry_at'], o[1]['backoff']), (False, 1005, 1))
        self.assertEqual((o[2]['backoff'], o[2]['retry_at']), (2, 1015))
        self.assertEqual(o[3]['retry_at'], 1015)
        self.assertEqual((o[4]['backoff'], o[4]['retry_at']), (3, 1036))

    def test_unrunnable_never_again(self):
        t = PY['tunnels'][1]
        self.assertEqual(len([x for x in t['trace'] if x[0] == 'start']), 1)
        self.assertEqual(t['bad'], {'code': C('OWN-OVPN-UNRUNNABLE'), 'why': 'options'})
        self.assertTrue(all(x['code'] == C('OWN-OVPN-UNRUNNABLE') and x['ok'] is False for x in t['out']))

    def test_unrunnable_in_poll_holds_no_host(self):
        t = PY['tunnels'][2]
        self.assertEqual(t['bad'], {'code': C('OWN-OVPN-UNRUNNABLE'), 'why': 'options:data-ciphers'})
        self.assertFalse(t['held'])
        self.assertEqual(t['out'][2]['code'], C('OWN-OVPN-UNRUNNABLE'))
        self.assertEqual(len([x for x in t['trace'] if x[0] == 'start']), 1)

    def test_success_ends_backoff(self):
        t = PY['tunnels'][3]
        self.assertTrue(t['out'][2]['ok'])
        self.assertEqual(t['out'][3], [0, None])


class Import(unittest.TestCase):
    def test_unrunnable_keeps_openvpn_out(self):
        ok, bad = PY['imports']
        self.assertTrue(any(e['kind'] == 'ovpn' for e in ok['openvpn']))
        self.assertTrue(any(len(m) == 2 for m in ok['channels']))
        self.assertFalse(any(e.get('kind') == 'ovpn' for e in bad['openvpn']))
        self.assertTrue(all(e['code'] == C('OWN-OVPN-UNRUNNABLE') and e['reason'] == 'options:data-ciphers'
                            for e in bad['openvpn']))
        self.assertFalse(any(m for m in bad['channels'] if any(x.startswith('v') for x in m)))
        self.assertEqual(bad['secrets'], [])
        self.assertTrue(any(n['code'] == C('OWN-OVPN-UNRUNNABLE') for n in bad['notes']))
        self.assertFalse(any(n['code'] == C('OWN-OVPN-DEFERRED') for n in bad['notes']))


class AppCaps(unittest.TestCase):
    def test_daemon_follows_a_fresh_import(self):
        # Nano a73 p2 X1: a daemon that cached «cannot run» must follow the RAM file an import rewrote after openvpn was repaired
        import ov_main
        with tempfile.TemporaryDirectory() as d:
            conf, ram = os.path.join(d, 'c'), os.path.join(d, 'r')
            os.makedirs(conf)
            os.makedirs(ram)
            app = ov_main.App(conf, ram, out=lambda l: None)
            answers = {'v': (127, '', 'not found')}
            app.ctx.run = lambda argv, *a, **k: answers['v']
            self.assertIsNone(app.ovpn_caps()['launch'])
            self.assertIsNone(app.ovpn_caps()['launch'])  # cached in the RAM file, no new probe
            answers['v'] = (1, GL411, '')
            other = ov_main.App(conf, ram, out=lambda l: None)
            other.ctx.run = lambda argv, *a, **k: (1, GL411, '') if '--management' in argv else (0, GL411_VER, '')
            self.assertEqual(other.ovpn_caps(fresh=True)['launch'], 'nomgmt')  # the import
            self.assertEqual(app.ovpn_caps()['launch'], 'nomgmt')  # the daemon follows at its next tick


class AppStatusRpc(unittest.TestCase):
    """Stand -72e: lane c3 carried by OpenVPN v2 crashed the status of the Lua RPC (ov_main.lua:2771) and of its Python fallback;
    the fallback then ran «enable» a second time. The status shows such a lane; the Python fallback never runs again a mutating
    action the Lua RPC began less than 120 s ago (VPN-OWN-015 op=lua-started)."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.conf, self.ram, self.root = (os.path.join(self.d, x) for x in ('c', 'r', 'root'))
        for x in (self.conf, self.ram, self.root):
            os.makedirs(x)
        m, s = ov_import.import_gl(F6.STAND)
        self.model = m
        Path(self.conf, 'model.json').write_text(json.dumps(m), encoding='utf-8')
        Path(self.conf, 'secrets.json').write_text(json.dumps(s), encoding='utf-8')
        Path(self.ram, 'ovpn.json').write_text(json.dumps({'v2': {'dev': 'ovo2', 'verdict': 'dead', 'code': 'VPN-OWN-167'}}),
                                               encoding='utf-8')

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def app(self):
        import ov_main
        lines = []
        app = ov_main.App(self.conf, self.ram, out=lines.append)
        app.root = self.root
        app.ctx.run = lambda argv, *a, **k: (1, '', '')
        return app, lines

    def test_python(self):
        self.assertEqual([c['active'] for c in self.model['channels'] if c['role'] == 'lane'], ['t1', 'v2'])
        app, lines = self.app()
        app.cmd_status()
        st = json.loads(lines[-1])
        c3 = next(x for x in st['lanes'] if x['channel'] == 'c3')
        self.assertEqual((c3['tunnel'], c3['dev'], c3['server']), ('v2', 'ovo2', None))
        app, lines = self.app()
        Path(self.ram, 'rpc-lua.json').write_text(json.dumps({'action': 'enable', 't': app.ctx.clock()}), encoding='utf-8')
        r = app.rpc('ownvpn', '{"action": "enable"}')
        self.assertEqual((r['done'], r['code']), (False, C('OWN-PLAN-NOOP')))
        self.assertFalse(os.path.exists(os.path.join(self.root, 'spawned.json')))
        self.assertIsNotNone(r['status'])
        # another action is not held by the mark
        app, lines = self.app()
        r = app.rpc('ownvpn', '{"action": "off"}')
        self.assertNotEqual(r['code'], C('OWN-PLAN-NOOP'))

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua(self):
        case = {'op': 'app', 'conf': self.conf, 'ram': self.ram, 'root': self.root}
        r = subprocess.run([LUA, str(HERE / 'ov_driver_n73.lua'), str(ROOT)], input=json.dumps(case), capture_output=True,
                           text=True, encoding='utf-8', timeout=60, env=dict(os.environ, OV_MAIN_LIB='1'))
        if r.returncode != 0:
            raise AssertionError(r.stderr[-2000:])
        got = json.loads(r.stdout)
        self.assertTrue(got['ok'], got.get('err'))
        c3 = next(x for x in got['lanes'] if x['channel'] == 'c3')
        self.assertEqual((c3['tunnel'], c3['dev']), ('v2', 'ovo2'))
        self.assertIsNotNone(got['rpc']['code'])
        self.assertEqual(got['mark']['action'], 'enable')  # the mark the Python fallback reads


@unittest.skipUnless(LUA, 'lua5.1 not installed')
class LuaTwin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = lua_all()

    def test_same_answers(self):
        for k in sorted(PY):
            self.assertEqual(norm(core.roundtrip(self.out[k])), norm(core.roundtrip(PY[k])), k)


# ----------------------------------------------------------------------------------------------------------------------
# the real process: a fake `openvpn` on PATH (posix only)
# ----------------------------------------------------------------------------------------------------------------------
FAKE = """#!/bin/sh
for a in "$@"; do case "$a" in --management) echo 'Options error: Unrecognized option or missing or extra parameter(s) in [CMD-LINE]:1: management (2.6.12)'; exit 1;; esac; done
case " $* " in *" --version "*) echo 'OpenVPN 2.6.12 fake-linux-gnu [SSL (OpenSSL)]'; exit 0;; esac
[ -f "$FAKE_OVPN_MODE" ] && mode=$(cat "$FAKE_OVPN_MODE") || mode=ok
if [ "$mode" = options ]; then echo 'Options error: Unrecognized option or missing or extra parameter(s) in [CMD-LINE]:1: data-ciphers (2.4.7)'; exit 1; fi
pidf=''; prev=''
for a in "$@"; do [ "$prev" = --writepid ] && pidf=$a; prev=$a; done
[ -n "$pidf" ] && echo $$ > "$pidf"
sleep 0.3
echo 'Peer Connection Initiated with [AF_INET]10.31.0.2:1231'
echo 'Initialization Sequence Completed'
trap 'echo "SIGTERM[hard,] received, process exiting"; exit 0' TERM
while :; do sleep 0.1; done
"""
ENTRY = {'id': 'v1', 'kind': 'ovpn', 'dev': 'ovo1', 'tls': 'auth', 'key_direction': 1, 'cipher': 'AES-256-CBC', 'auth': 'SHA512',
         'servers': [{'host': '10.31.0.2', 'port': 1231, 'proto': 'udp', 'x509': 'CN=so1.lab'}]}
SECRET = {'ca': 'CA-TEXT', 'tls': 'TLS-TEXT', 'user': 'labuser', 'password': 'fake-lab-word'}


def exec_cmdline(pid, alive, wait=5.0):
    """a12-85 (release CI a1284-e94fde6c, omarchy loaded: r['cmd'] was ''): /proc/<pid>/cmdline right after the spawn may still be the
    forked parent's or empty while the child is inside execve. Bounded poll (<= wait s) until the fake openvpn script itself runs (its
    path is an argv element) - then the SAME checks as before run on its real command line; a process that never gets there -> what was
    last read (the checks fail as before)."""
    end, cmd = time.monotonic() + wait, ''
    while True:
        try:
            cmd = Path('/proc/%d/cmdline' % pid).read_bytes().decode() if alive() else ''
        except OSError:
            cmd = ''
        if '/openvpn\x00' in cmd or time.monotonic() >= end:
            return cmd
        time.sleep(0.02)


@unittest.skipUnless(os.name == 'posix', 'posix only (a shell script as openvpn)')
class RealProcess(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        b = os.path.join(self.d, 'bin')
        os.makedirs(b)
        with open(os.path.join(b, 'openvpn'), 'w') as f:
            f.write(FAKE)
        os.chmod(os.path.join(b, 'openvpn'), 0o755)
        self.env = dict(os.environ, PATH=b + ':' + os.environ.get('PATH', ''), FAKE_OVPN_MODE=os.path.join(self.d, 'mode'))
        self.run_dir = os.path.join(self.d, 'run', 'ovo1')

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def py_case(self, mode):
        with open(self.env['FAKE_OVPN_MODE'], 'w') as f:
            f.write(mode)
        old = dict(os.environ)
        os.environ.update(self.env)
        try:
            p = R.ProcNM(ENTRY, 0, 'ovo1', self.run_dir, SECRET)
            t0 = time.monotonic()
            err = p.start()
            took = time.monotonic() - t0
            auth = os.stat(self.run_dir + '/auth') if err is None else None
            authtext = Path(self.run_dir + '/auth').read_text() if err is None else None
            cmd = exec_cmdline(p.p.pid, p.alive) if p.p else ''
            states = []
            end = time.monotonic() + 5
            while time.monotonic() < end:
                st, v = p.poll_connected()
                states.append(st)
                if st != 'pending':
                    break
                time.sleep(0.1)
            exited, waited = p.stop()
            return {'err': err, 'took': took, 'auth_mode': auth and stat.S_IMODE(auth.st_mode), 'auth': authtext, 'cmd': cmd,
                    'state': st, 'code': (v or {}).get('code'), 'why': (v or {}).get('why'), 'exited': exited,
                    'waited': waited, 'gone': not os.path.exists(self.run_dir)}
        finally:
            os.environ.clear()
            os.environ.update(old)

    def check_ok(self, r):
        self.assertIsNone(r['err'])
        self.assertLess(r['took'], 0.5)  # the start never waits (the stand: 5 s per member)
        self.assertEqual(r['auth_mode'], 0o600)
        self.assertEqual(r['auth'], 'labuser\nfake-lab-word\n')
        self.assertNotIn('fake-lab-word', r['cmd'])
        self.assertIn('--auth-user-pass', r['cmd'])
        self.assertEqual((r['state'], r['code']), ('up', C('OWN-OVPN-CONNECTED')))
        self.assertTrue(r['exited'])
        self.assertTrue(r['gone'])  # the run dir with the auth file is removed

    def test_py_connects_and_stops(self):
        self.check_ok(self.py_case('ok'))

    def test_py_options_error_is_unrunnable(self):
        r = self.py_case('options')
        self.assertEqual((r['state'], r['code'], r['why']), ('down', C('OWN-OVPN-UNRUNNABLE'), 'options:data-ciphers'))

    def test_py_caps_on_the_fake(self):
        old = dict(os.environ)
        os.environ.update(self.env)
        try:
            def run(argv):
                p = subprocess.run(argv, capture_output=True, text=True)
                return p.returncode, p.stdout + p.stderr
            with open(self.env['FAKE_OVPN_MODE'], 'w') as f:
                f.write('version')
            c = R.caps(run, self.run_dir)
        finally:
            os.environ.clear()
            os.environ.update(old)
        self.assertFalse(c['mgmt'])
        self.assertEqual(c['why'], 'no-management')

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        for mode in ('ok', 'options'):
            with open(self.env['FAKE_OVPN_MODE'], 'w') as f:
                f.write(mode)
            case = {'op': 'proc', 'entry': ENTRY, 'secret': SECRET, 'run_dir': self.run_dir}
            r = subprocess.run([LUA, str(HERE / 'ov_driver_n73.lua'), str(ROOT)], input=json.dumps(case), capture_output=True,
                               text=True, encoding='utf-8', timeout=60, env=self.env)
            if r.returncode != 0:
                raise AssertionError(r.stderr[-2000:])
            got = json.loads(r.stdout)
            if mode == 'ok':
                got['auth_mode'] = int(got['auth_mode'], 8) if got.get('auth_mode') else None
                self.check_ok(got)
            else:
                self.assertEqual((got['state'], got['code'], got['why']),
                                 ('down', C('OWN-OVPN-UNRUNNABLE'), 'options:data-ciphers'))


if __name__ == '__main__':
    unittest.main()
