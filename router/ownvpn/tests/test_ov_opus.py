# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module: the fixes of the independent Opus review 22.11 (private/codex-review/OPUS-REVIEW-20261122.md), both twins
through ONE set of cases (Python App in-process, Lua App via tests/ov_driver_opus.lua), plus the shell scripts.

- OP-H1: a return to GL without a GL VPN client at the copy finishes on the default route (no endless uci/vpn-client
  loop); an interrupted enabling/restoring (power cut) always finishes and lifts the init block; automatic returns that
  keep rolling back stop after 3 tries for 30 min (VPN-OWN-144), the owner's button always tries;
- OP-M3: the `netwd` setting object is read by the Lua twin too;
- OP-M4: `frozen` after a rolled-back return ends when the gate reads good again; the real code is returned, not 028;
- OP-M5/M6: ov_netwd (shared cases ov_cases_l.json) + the daemon: the decision carries its code, `reboot -f`, postponed
  while a transition / the lock runs, a failed start of the reboot is retried; OP-M7: a write that does not fit never
  replaces a whole file; an unreadable mode file is `unknown` (never `off`), a damaged netwd.json = no reboot;
- OP-L2: `early` on a busy lock = VPN-OWN-136 (exit 1); OP-L3: guard_lift checks its results; OP-L4: a failed start of
  the enable worker drops the reservation; OP-L5: the watchdog counts strikes without a RAM directory."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
import ov_codes  # noqa: E402
import ov_exec  # noqa: E402
import ov_main  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')
SH = shutil.which('sh')
PY = sys.executable or 'python3'
WAN = json.dumps([{'dst': 'default', 'gateway': '192.0.2.1', 'dev': 'eth0'}])
DOWN = json.dumps({'up': False})
UP = json.dumps({'up': True})
NOCLIENT = {'schema': 1, 'clients': [], 'links': [], 'up': []}
WITHVPN = {'schema': 1, 'clients': [{'iface': 'wgclient1', 'auto': '1'}], 'links': ['S99vpn-client'], 'up': ['wgclient1']}
MODEL = {'servers': [], 'channels': [], 'identities': [], 'tunnels': []}
B1 = 'b0000001-aaaa'
TXTO = 'mtk_soc_eth 15100000.ethernet eth0: transmit timed out'
CODE = re.compile(r'VPN-OWN-\d+')


def smp(up, tx, ct, **kw):
    d = {'up': up, 'boot': B1, 'carrier': True, 'tx': tx, 'ct': ct, 'klog': [], 'route': True, 'lan': True}
    d.update(kw)
    return d


def runner(answers, calls):
    def run(argv, *a, **k):
        calls.append(' '.join(argv))
        for w1, w2, rc, out in answers or []:
            if argv[0] == w1 and (w2 is None or w2 in (argv[-1], argv[1] if len(argv) > 1 else None,
                                                       argv[2] if len(argv) > 2 else None)):
                return rc, out or '', ''
        return 0, '', ''
    return run


def seed(c):
    for name, data in (c.get('conf_files') or {}).items():
        with open(os.path.join(c['conf'], name), 'w', encoding='utf-8') as f:
            f.write(data if isinstance(data, str) else json.dumps(data))
    for name, data in (c.get('ram_files') or {}).items():
        with open(os.path.join(c['ram'], name), 'w', encoding='utf-8') as f:
            f.write(data if isinstance(data, str) else json.dumps(data))
    for d in c.get('ram_dirs') or []:
        os.makedirs(os.path.join(c['ram'], d), exist_ok=True)


def names(d):
    return sorted(n for n in os.listdir(d) if not n.startswith('.'))


def run_py(case):
    clock = [case.get('clock0', 1000)]
    calls, said = [], []
    seed(case)
    out = {}
    if case['cmd'] == 'route':
        class Ctx:
            run = staticmethod(runner(case['answers'], calls))
        out['proof'] = ov_exec.gl_route_proof(Ctx(), case['ifaces'], case['any_of'], bool(case.get('final')),
                                              bool(case.get('late')))
        return out
    app = ov_main.App(case['conf'], case['ram'], out=lambda line: said.append((CODE.search(line or '') or [None])[0]))
    app.root = ''
    app.ctx.run = runner(case.get('answers'), calls)
    app.ctx.sleep = lambda s: clock.__setitem__(0, clock[0] + (s or 0))
    app.ctx.clock = lambda: clock[0]
    app.wan_mtu_read = lambda: None
    app.dns_stop = lambda: None
    app.ovpn_down = lambda *a, **k: None
    if case['cmd'] == 'settings':
        n = app.settings['netwd']
        out.update({'keys': len(n), 'enabled': n.get('enabled') is True, 'freeze': n.get('freeze')})
    elif case['cmd'] == 'mode':
        out['mode'] = app.mode()
    elif case['cmd'] == 'flow':
        app.kernel = lambda m: {'observed': {}}
        app.want = lambda m, ids=None: {'links': [], 'peers': [], 'routes': [], 'rules': [], 'owned': ['ovw1'], 'lanes': []}
        app.converge = lambda *a, **k: {'phase': 'COMMITTED'}
        out['steps'] = []
        for st in case['steps']:
            if st.get('advance'):
                clock[0] += st['advance']
            if st.get('answers') is not None:
                app.ctx.run = runner(st['answers'], calls)
            try:
                ok, r = True, getattr(app, st['cmd'])(*st.get('args', []))
            except Exception as e:  # noqa: BLE001
                ok, r = False, repr(e)
            out['steps'].append({'ok': ok, 'ret': r, 'mode': app.mode()})
        out.update({'said': said, 'calls': calls, 'conf': names(case['conf']), 'ram': names(case['ram'])})
    elif case['cmd'] == 'tick_frozen':
        gates, state = case['gates'], {'i': 0}
        app.mode_allowed = lambda: {'ok': True}

        def gate(boot=False):
            g = gates[min(state['i'], len(gates) - 1)]
            state['i'] += 1
            return {'ok': g['ok'], 'code': (g['reasons'] or ['VPN-OWN-050'])[0], 'reasons': g['reasons'], 'unread': []}
        app.gate = gate
        app.restore = lambda why: case['restore_code']

        class Steer(Exception):
            pass

        def lanes_sync(*_a, **_k):
            raise Steer()
        # A81-01 (b): a frozen tick still reads the kernel (the safety self-check runs first): a healthy read; steering = lanes_sync
        app.kernel = lambda m: {'code': 'VPN-OWN-015', 'observed': {'nft_present': True, 'links': [], 'rules': [], 'blackholes': []},
                                'handshakes': {}}
        app.fw_backend = lambda: 'nft'
        app.committed = lambda: None
        app.want = lambda m, only=None: {}
        app.settings_changed = lambda m: False
        app.lanes_sync = lanes_sync
        out['steps'] = []
        for adv in case['advances']:
            clock[0] += adv
            try:
                r = app.cmd_tick()
            except Steer:
                r = 'steering'
            out['steps'].append({'ret': r, 'frozen': app._frozen is True})
        out['said'] = said
    elif case['cmd'] == 'netwd':
        app.settings['netwd'] = case.get('cfg') or {}
        out['steps'] = []
        for s in case['samples']:
            v = app.netwd_tick(dict(s))
            out['steps'].append(None if v is None else {'code': v['code'], 'reboot': v['reboot'], 'reason': v['reason'],
                                                        'history': v.get('history')})
        out.update({'said': said, 'calls': calls, 'conf': names(case['conf'])})
        p = os.path.join(case['conf'], 'netwd.json')
        out['netwd'] = open(p, encoding='utf-8').read() if os.path.exists(p) else None
    elif case['cmd'] == 'spawn_fail':
        app.op_id = 'op1'
        with open(os.path.join(case['ram'], 'enable-op.json'), 'w') as f:
            json.dump({'id': 'op1', 't': 1}, f)
        with mock.patch.object(ov_main.subprocess, 'Popen', side_effect=OSError('no fork')):
            out['code'] = app.spawn_start()
        out.update({'op_left': os.path.exists(os.path.join(case['ram'], 'enable-op.json')), 'said': said})
    return out


def run_lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_opus.lua'), str(PKG / 'lua')], input=json.dumps(case),
                       capture_output=True, text=True, encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'))
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-800:]))
    out = json.loads(r.stdout.strip().splitlines()[-1])
    if out.get('errs'):
        raise AssertionError('lua stderr: %s' % out['errs'])
    for k in ('said', 'calls', 'conf', 'ram'):
        if out.get(k) == {}:
            out[k] = []  # cjson: an empty table is {}
    return out


class Mixin:
    drive = None

    def dirs(self, **kw):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        conf, ram = os.path.join(d.name, 'conf'), os.path.join(d.name, 'ram')
        os.makedirs(conf)
        os.makedirs(ram)
        c = {'conf': conf, 'ram': ram}
        c.update(kw)
        if 'settings.json' not in (c.get('conf_files') or {}):  # (14): these scenarios check the return itself, not the held block
            c['conf_files'] = dict(c.get('conf_files') or {}, **{'settings.json': {'hold_gl': False}})
        return c

    # OP-H1 ----------------------------------------------------------------------------------------------------------
    def test_route_proof(self):
        wan = [['ip', None, 0, WAN]]
        down = wan + [['ubus', 'network.interface.wgclient1', 0, DOWN]]
        r = self.drive({'cmd': 'route', 'answers': wan, 'ifaces': [], 'any_of': []})
        self.assertEqual(r['proof'], 'default')
        r = self.drive({'cmd': 'route', 'answers': wan + [['ubus', None, 0, UP]], 'ifaces': ['wgclient1'], 'any_of': []})
        self.assertEqual(r['proof'], 'clients')
        r = self.drive({'cmd': 'route', 'answers': down, 'ifaces': [], 'any_of': ['wgclient1']})
        self.assertIsNone(r['proof'])
        r = self.drive({'cmd': 'route', 'answers': down, 'ifaces': [], 'any_of': ['wgclient1'], 'final': True})
        self.assertEqual(r['proof'], 'default')
        r = self.drive({'cmd': 'route', 'answers': down, 'ifaces': ['wgclient1'], 'any_of': [], 'final': True})
        self.assertIsNone(r['proof'])
        r = self.drive({'cmd': 'route', 'answers': down, 'ifaces': ['wgclient1'], 'any_of': [], 'final': True, 'late': True})
        self.assertEqual(r['proof'], 'default')

    def test_return_without_gl_vpn_finishes_once(self):
        """Scenario 1 of OP-H1: GL had no VPN client up at the copy; the return must succeed - once, no loop."""
        c = self.dirs(conf_files={'mode.json': {'mode': 'on'}, 'model.json': MODEL, 'gl-backup.json': NOCLIENT},
                      ram_files={'guard.json': {'forward4': '1', 'forward6': '1'}},
                      answers=[['ip', None, 0, WAN]], steps=[{'cmd': 'restore', 'args': ['setting-off']}])
        r = self.drive(dict(c, cmd='flow'))
        st = r['steps'][0]
        self.assertEqual((st['ret'], st['mode']), (C('OWN-RESTORED'), 'off'))
        self.assertNotIn(C('OWN-RESTORE-ROLLED-BACK'), r['said'])
        self.assertEqual(sum(1 for x in r['calls'] if x.startswith('uci batch')), 1)
        self.assertNotIn('guard.json', r['ram'])
        self.assertNotIn('gl-backup.json', r['conf'])

    def test_power_cut_in_restoring_always_finishes_and_lifts_the_block(self):
        """Scenario 2 of OP-H1: the init block stands, the mode is restoring/enabling, GL VPN does not come up (or there
        was none): boot and the watchdog finish the return, the block goes, the LAN gets its network."""
        for backup, cmd, mode, notice in ((NOCLIENT, 'cmd_boot', 'enabling', False), (NOCLIENT, 'cmd_recover', 'restoring', False),
                                          (WITHVPN, 'cmd_boot', 'restoring', True), (WITHVPN, 'cmd_recover', 'enabling', True)):
            c = self.dirs(conf_files={'mode.json': {'mode': mode}, 'model.json': MODEL, 'gl-backup.json': backup},
                          ram_files={'guard.json': {'forward4': '1', 'forward6': '1'}},
                          answers=[['ip', None, 0, WAN], ['ubus', None, 0, DOWN]], steps=[{'cmd': cmd}])
            r = self.drive(dict(c, cmd='flow'))
            st = r['steps'][0]
            self.assertEqual((st['ret'], st['mode']), (C('OWN-RESTORED'), 'off'), (backup, cmd, mode))
            self.assertNotIn('guard.json', r['ram'])
            self.assertIn('sysctl -w net.ipv4.ip_forward=1', r['calls'])
            self.assertEqual(C('OWN-RESTORE-NO-GL-VPN') in r['said'], notice, (backup, cmd, mode))

    def test_interrupted_without_any_default_route_stays_blocked(self):
        c = self.dirs(conf_files={'mode.json': {'mode': 'restoring'}, 'model.json': MODEL, 'gl-backup.json': WITHVPN},
                      ram_files={'guard.json': {'forward4': '1', 'forward6': '1'}},
                      answers=[['ip', None, 0, '[]'], ['ubus', None, 0, DOWN]], steps=[{'cmd': 'cmd_recover'}])
        r = self.drive(dict(c, cmd='flow'))
        self.assertEqual(r['steps'][0]['mode'], 'restoring')  # nothing proven: the block stays, the watchdog retries
        self.assertIn('guard.json', r['ram'])

    def test_rolling_back_returns_are_bounded(self):
        """GL VPN that was up cannot come up: three automatic returns roll back, then a 30 min pause (VPN-OWN-144, once);
        the owner's button always tries; after the pause the tries start again."""
        ans = [['ip', None, 0, WAN], ['ubus', None, 0, DOWN]]
        c = self.dirs(conf_files={'mode.json': {'mode': 'on'}, 'model.json': MODEL, 'gl-backup.json': WITHVPN})
        steps = [{'cmd': 'restore', 'args': ['setting-off'], 'answers': ans}] * 3 + [{'cmd': 'restore', 'args': ['setting-off']}] * 2
        steps += [{'cmd': 'restore', 'args': ['owner']}, {'cmd': 'restore', 'args': ['setting-off'], 'advance': 100},
                  {'cmd': 'restore', 'args': ['setting-off'], 'advance': 1900}]
        r = self.drive(dict(c, cmd='flow', answers=ans, steps=steps))
        rets = [s['ret'] for s in r['steps']]
        B, G = C('OWN-RESTORE-ROLLED-BACK'), C('OWN-RESTORE-GIVEN-UP')
        self.assertEqual(rets, [B, B, B, G, G, B, G, B])
        self.assertEqual(r['said'].count(G), 1)  # said once per pause, not on every paused tick
        self.assertEqual({s['mode'] for s in r['steps']}, {'on'})
        # the paused tries (4th, 5th, 7th) and the owner's failure touched nothing more: 5 real attempts x (return + GL off again)
        self.assertEqual(sum(1 for x in r['calls'] if x.startswith('uci batch')), 10)

    # OP-M3 ----------------------------------------------------------------------------------------------------------
    def test_netwd_setting_object_is_read(self):
        c = self.dirs(conf_files={'settings.json': {'netwd': {'enabled': True, 'freeze': 15, 'min_uptime': 120}}})
        r = self.drive(dict(c, cmd='settings'))
        self.assertEqual((r['keys'], r['enabled'], r['freeze']), (3, True, 15))
        c = self.dirs(conf_files={'settings.json': {'netwd': [1, 2]}})
        self.assertEqual(self.drive(dict(c, cmd='settings'))['keys'], 0)  # an array is not an object: ignored

    # OP-M4 ----------------------------------------------------------------------------------------------------------
    def test_frozen_ends_when_the_gate_reads_good(self):
        bad = {'ok': False, 'reasons': ['VPN-OWN-049']}
        c = self.dirs(conf_files={'mode.json': {'mode': 'on'}, 'model.json': MODEL})
        B = C('OWN-RESTORE-ROLLED-BACK')
        r = self.drive(dict(c, cmd='tick_frozen', gates=[bad, bad, bad, {'ok': True, 'reasons': []}], restore_code=B,
                            advances=[31, 5, 31, 31]))
        self.assertEqual([(s['ret'], s['frozen']) for s in r['steps']],
                         [(B, True), (B, True), ('steering', False), ('steering', False)])  # never 028 «copy damaged»

    # OP-M5 / M6 / M7: the daemon ------------------------------------------------------------------------------------
    def netwd(self, samples, files=None, dirs=(), answers=None, cfg=None):
        c = self.dirs(conf_files=dict({'mode.json': {'mode': 'on'}}, **(files or {})), ram_dirs=list(dirs),
                      answers=answers)
        return self.drive(dict(c, cmd='netwd', cfg=cfg or {'enabled': True}, samples=samples))

    def test_netwd_decision_is_published_and_reboots_with_dash_f(self):
        r = self.netwd([smp(400, 1, 1), smp(401, 2, 2, klog=[TXTO])])
        self.assertEqual(r['steps'][0], None)
        self.assertEqual((r['steps'][1]['code'], r['steps'][1]['reboot']), (C('OWN-NETWD-REBOOT'), True))
        # a12-111 stick week: the kernel line of the hang is recorded too (VPN-OWN-673 OWN-KLOG, the week's analysis) - beside the decision
        self.assertEqual([c for c in r['said'] if c != C('OWN-KLOG')], [C('OWN-NETWD-REBOOT')])  # the code reaches the event log, not only the notice
        self.assertIn(C('OWN-KLOG'), r['said'])
        self.assertEqual(len(r['calls']), 1)
        self.assertIn('reboot -f', r['calls'][0])
        self.assertIn('sysrq-trigger', r['calls'][0])

    def test_netwd_postponed_while_a_transition_or_the_lock_runs(self):
        r = self.netwd([smp(401, 2, 2, klog=[TXTO])], dirs=['lock'])
        self.assertEqual((r['steps'], r['calls'], [c for c in r['said'] if c != C('OWN-KLOG')]), ([None], [], []))  # a12-111: 673 = the kernel line
        r = self.netwd([smp(401, 2, 2, klog=[TXTO])], files={'mode.json': {'mode': 'restoring'}})
        self.assertEqual((r['steps'], r['calls']), ([None], []))
        r = self.netwd([smp(401, 2, 2, klog=[TXTO])], files={'mode.json': ''})  # unknown mode = no reboot either
        self.assertEqual((r['steps'], r['calls']), ([None], []))

    def test_netwd_failed_reboot_start_decides_again(self):
        r = self.netwd([smp(401, 2, 2, klog=[TXTO]), smp(402, 3, 3, klog=[TXTO])], answers=[['sh', None, 1, '']])
        self.assertEqual(len(r['calls']), 2)  # not latched: the second look tries again
        self.assertEqual(r['said'].count(C('OWN-NETWD-HANG')), 2)
        self.assertEqual(json.loads(r['netwd'])['chain'], [B1])  # the chain does not count one boot twice

    def test_netwd_damaged_history_never_reboots(self):
        r = self.netwd([smp(401, 2, 2, klog=[TXTO])], files={'netwd.json': ''})
        st = r['steps'][0]
        self.assertEqual((st['code'], st['reboot'], st['history']), (C('OWN-NETWD-HANG'), False, 'unknown'))
        self.assertEqual((r['calls'], r['netwd']), ([], ''))  # the damaged file is left as it is

    # OP-M7 ----------------------------------------------------------------------------------------------------------
    def test_unreadable_mode_file_is_unknown_never_off(self):
        for text, want in ((None, 'off'), ('', 'unknown'), ('{"mode":"on"}', 'on'), ('{"mode": "restoring"}', 'restoring'),
                           ('{"mode":"zzz"}', 'unknown'), ('{"mo', 'unknown'), ('[]', 'unknown'), ('{"mode":3}', 'unknown')):
            c = self.dirs(conf_files={} if text is None else {'mode.json': text})
            self.assertEqual(self.drive(dict(c, cmd='mode'))['mode'], want, text)

    def test_unknown_mode_boot_paths(self):
        unknown = {'mode.json': ''}
        guard = {'guard.json': {'forward4': '1', 'forward6': '1'}}
        c = self.dirs(conf_files=unknown, ram_files=guard, steps=[{'cmd': 'cmd_early'}])
        r = self.drive(dict(c, cmd='flow'))
        self.assertEqual(r['steps'][0]['ret'], C('OWN-BOOT-GUARD'))  # exit 1: the init sets its block
        self.assertEqual(r['said'][:2], [C('OWN-MODE-UNKNOWN'), C('OWN-BOOT-GUARD')])
        for cmd in ('cmd_boot', 'cmd_recover'):
            c = self.dirs(conf_files=unknown, ram_files=guard, steps=[{'cmd': cmd}])  # no GL copy: GL was never touched
            r = self.drive(dict(c, cmd='flow'))
            self.assertEqual((r['steps'][0]['ret'], r['steps'][0]['mode']), (C('OWN-MODE-UNKNOWN'), 'off'), cmd)
            self.assertNotIn('guard.json', r['ram'])
            c = self.dirs(conf_files=dict(unknown, **{'gl-backup.json': NOCLIENT, 'model.json': MODEL}), ram_files=guard,
                          answers=[['ip', None, 0, WAN]], steps=[{'cmd': cmd}])  # a copy: the return to GL runs
            r = self.drive(dict(c, cmd='flow'))
            self.assertEqual((r['steps'][0]['ret'], r['steps'][0]['mode']), (C('OWN-RESTORED'), 'off'), cmd)
            self.assertNotIn('guard.json', r['ram'])

    # OP-L3 / OP-L4 --------------------------------------------------------------------------------------------------
    def test_guard_lift_checks_its_results(self):
        guard = {'guard.json': {'forward4': '1', 'forward6': '0'}}
        cases = (([['nft', 'delete', 1, ''], ['nft', 'list', 0, 'table']], False, ['nft']),  # still there
                 ([['sysctl', None, 1, '']], False, None),
                 ([['nft', 'delete', 1, ''], ['nft', 'list', 1, '']], True, None),  # already gone: fine
                 ([], True, None))
        for answers, lifted, _ in cases:
            c = self.dirs(conf_files={'mode.json': {'mode': 'on'}}, ram_files=guard,
                          steps=[{'cmd': 'guard_lift', 'args': ['t'], 'answers': answers}])
            r = self.drive(dict(c, cmd='flow'))
            self.assertEqual(r['steps'][0]['ret'], lifted, answers)
            self.assertEqual('guard.json' in r['ram'], not lifted, answers)
            self.assertEqual(C('OWN-GUARD-LIFT-FAILED') in r['said'], not lifted, answers)

    def test_failed_worker_start_drops_the_enable_reservation(self):
        c = self.dirs(conf_files={'mode.json': {'mode': 'off'}})
        r = self.drive(dict(c, cmd='spawn_fail'))
        self.assertEqual((r['code'], r['op_left']), (C('OWN-STATE-UNKNOWN'), False))


class Python(Mixin, unittest.TestCase):
    drive = staticmethod(run_py)


@unittest.skipUnless(LUA, 'lua5.1 not installed')
class Lua(Mixin, unittest.TestCase):
    drive = staticmethod(run_lua)


@unittest.skipUnless(SH and os.name == 'posix', 'needs a POSIX sh')
class FullFlash(unittest.TestCase):
    """OP-M7: a write that does not fit (RLIMIT_FSIZE: the write stops half way, like a full flash) never replaces a whole
    file with a truncated one, and leaves no .pending file. SIGXFSZ ignored so the write fails instead of killing us."""
    BIG = 4000

    def check(self, argv_of, good='{"mode":"on"}'):  # the path reaches the child in the environment variable P
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'mode.json')
            with open(path, 'w') as f:
                f.write(good)
            r = subprocess.run([SH, '-c', 'trap "" XFSZ; ulimit -f 1; exec "$@"', 'sh'] + argv_of(path), capture_output=True,
                               text=True,
                               stdin=subprocess.DEVNULL, env=dict(os.environ, P=path))
            self.assertIn('FAILED', r.stdout + r.stderr, r.stdout + r.stderr)
            with open(path) as f:
                self.assertEqual(f.read(), good)
            self.assertEqual([n for n in os.listdir(d) if n != 'mode.json'], [])

    def test_python_twin(self):
        code = ('import os,sys,json;sys.path.insert(0,%r);import ov_exec\n'
                'try:\n ov_exec.write_json(os.environ["P"],{"big":"x"*%d})\n print("WRITTEN")\n'
                'except OSError:\n print("FAILED")\n' % (str(PKG / 'py'), self.BIG))
        self.check(lambda p: [PY, '-c', code])

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        code = ('package.path=%r..\'/?.lua;\'..package.path;local E=require("ov_exec");local json=require("cjson")\n'
                'local ok=pcall(E.write_json,os.getenv("P"),{big=string.rep("x",%d)},true)\n'
                'print(ok and "WRITTEN" or "FAILED")\n' % (str(PKG / 'lua'), self.BIG))
        self.check(lambda p: [LUA, '-e', code, '-'])


@unittest.skipUnless(SH and os.name == 'posix', 'needs a POSIX sh')
class Early(unittest.TestCase):
    """OP-L2: `early` with the module lock held by a live process = VPN-OWN-136 and exit 1 (the init then sets its block)."""

    def run_early(self, argv):
        with tempfile.TemporaryDirectory() as d:
            conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
            os.makedirs(os.path.join(ram, 'lock'))
            os.makedirs(conf)
            with open(os.path.join(ram, 'lock', 'pid'), 'w') as f:
                f.write(str(os.getpid()))
            with open(os.path.join(conf, 'mode.json'), 'w') as f:
                f.write('{"mode":"on"}')
            r = subprocess.run(argv + ['--conf', conf, '--ram', ram, 'early'], capture_output=True, text=True, timeout=60)
            self.assertIn('VPN-OWN-136', r.stdout + r.stderr)
            self.assertEqual(r.returncode, 1)

    def test_python_twin(self):
        self.run_early([PY, str(PKG / 'py' / 'ov_main.py')])

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        self.run_early([LUA, str(PKG / 'lua' / 'ov_main.lua')])


@unittest.skipUnless(SH, 'sh not installed')
class Shell(unittest.TestCase):
    """OP-L5 (watchdog strikes without the RAM directory) and OP-M7 (an unreadable mode file is not `off`)."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.base = d.name
        self.conf = os.path.join(d.name, 'conf')
        os.makedirs(self.conf)

    def mode(self, text):
        with open(os.path.join(self.conf, 'mode.json'), 'w') as f:
            f.write(text)

    def watchdog(self, ram):
        env = dict(os.environ, OV_CONF=self.conf, OV_RAM=ram, OV_CMD='echo CMD', OV_PROC=os.path.join(self.base, 'proc'))
        r = subprocess.run([SH, str(PKG / 'service' / 'homensai-ov-watchdog.sh')], env=env, capture_output=True, text=True)
        return r.stdout

    def test_watchdog_counts_strikes_without_the_ram_directory(self):
        for text, why in (('{"mode": "restoring"}', 'interrupted-restoring'), ('', 'interrupted-unknown'),
                          ('{"mode":"zz"}', 'interrupted-unknown')):
            self.mode(text)
            ram = os.path.join(self.base, 'newram-%s' % abs(hash(text)))  # does not exist yet
            first = self.watchdog(ram)
            self.assertIn('strike=1', first, text)
            second = self.watchdog(ram)
            self.assertIn('watchdog=recover why=' + why, second, text)
            self.assertIn('CMD recover watchdog', second, text)

    def test_missing_or_off_mode_is_idle(self):
        self.assertIn('watchdog=idle', self.watchdog(os.path.join(self.base, 'r1')))
        self.mode('{"mode":"off"}')
        self.assertIn('watchdog=idle', self.watchdog(os.path.join(self.base, 'r2')))

    def test_init_takes_the_guard_path_for_an_unreadable_mode(self):
        import test_ov_codex as T
        for text, runs in (('', True), ('{"mo', True), ('{"mode":"off"}', False)):
            log = os.path.join(self.base, 'log')
            for name, body in (('sysctl', T.STUB_SYSCTL), ('nft', T.STUB_NFT), ('run', T.STUB_RUN)):
                p = os.path.join(self.base, name)
                with open(p, 'w', newline='\n') as f:
                    f.write(body)
                os.chmod(p, 0o755)
            self.mode(text)
            ram = os.path.join(self.base, 'ram')
            env = dict(os.environ, LOG=log, INIT=str(PKG / 'service' / 'homensai-ov.init'), OV_CONF=self.conf, OV_RAM=ram,
                       OV_RUN=os.path.join(self.base, 'run'), EARLY_RC='1', OV_SYSCTL=os.path.join(self.base, 'sysctl'),
                       OV_NFT=os.path.join(self.base, 'nft'))
            if os.path.exists(log):
                os.remove(log)
            subprocess.run([SH, '-c', T.HARNESS], env=env, capture_output=True, text=True, check=True)
            lines = open(log).read().splitlines() if os.path.exists(log) else []
            self.assertEqual(any(x.startswith('run ') and x.endswith('early') for x in lines), runs, text)
            self.assertEqual('sysctl -w net.ipv4.ip_forward=0' in lines, runs, text)  # early failed: the block is set
            if os.path.exists(os.path.join(ram, 'guard.json')):
                os.remove(os.path.join(ram, 'guard.json'))
        # a missing mode file = never enabled: nothing at all
        os.remove(os.path.join(self.conf, 'mode.json'))
        if os.path.exists(log):
            os.remove(log)
        subprocess.run([SH, '-c', T.HARNESS], env=env, capture_output=True, text=True, check=True)
        self.assertFalse(os.path.exists(log))


if __name__ == '__main__':
    unittest.main()
