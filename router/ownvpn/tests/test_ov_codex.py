# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module: the fixes of the independent Codex review 22.11 (private/codex-review/CODEX-REVIEW-20261122.md),
both twins through ONE set of cases (Python App in-process, Lua App via tests/ov_driver_codex.lua), plus the shell
scripts (init through its real start_service, watchdog) with stub system commands.

- H2: the init starts `early` + the daemon also for an interrupted enabling/restoring; `early` there answers VPN-OWN-136
  (the init sets its guard); the daemon's boot and the watchdog's `recover` hand control back to GL;
- H3: `early` = VPN-OWN-051-class success only with BOTH kill switches proven, else VPN-OWN-136 (exit 1); the init's
  independent minimal block (forwarding off + own nft table) for each mechanism failing alone and both, and for a missing
  model; the module lifts the block at a proven state (nft kill switch committed / GL restored);
- H4: `start` (the «enable» button) starts the service and waits for a ready heartbeat of a live module daemon, else
  VPN-OWN-137 and the enable is rolled back to GL;
- H5: one enable reservation under the lock; a stale worker changes nothing; an unfinished return keeps the GL copy;
- H6: a return to GL that fails before the GL route is confirmed goes back to `on` (VPN-OWN-139); otherwise `restoring`
  stays for the controlled recovery; the daemon keeps its carriers while restoring;
- M3: null inside the NordVPN answer is judged on raw types identically; M4: byte cap + structure cap (VPN-OWN-138);
- M5: the watchdog ages the heartbeat by its uptime stamp and checks the process identity; M6: bounded log buffer."""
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
sys.path.insert(0, str(PKG / 'py'))
import ov_codes  # noqa: E402
import ov_main  # noqa: E402
import ov_mode  # noqa: E402
import ov_proof  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')
SH = shutil.which('sh')
MODEL = {'servers': [], 'channels': [], 'identities': [], 'tunnels': []}
BACKUP = {'schema': 1, 'clients': [{'iface': 'wgclient1', 'auto': '1'}], 'links': ['S99vpn-client'], 'up': ['wgclient1']}
FRESH = {'schema': 1, 'clients': [{'iface': 'wgclient1', 'auto': '0'}], 'links': [], 'up': []}
DPID = 3999999  # a pid that does not exist on the test host (the watchdog may `kill -9` it)


def norm(v):
    """The Lua twin's cjson writes an empty list as {}: compare files with both spellings as []."""
    if v == {}:
        return []
    if isinstance(v, dict):
        return {k: norm(x) for k, x in v.items()}
    if isinstance(v, list):
        return [norm(x) for x in v]
    return v


class Lab:
    def __init__(self, base, mode=None, model=True, confirmed=True):
        self.conf, self.ram, self.root = (os.path.join(base, x) for x in ('conf', 'ram', 'root'))
        for d in (self.conf, self.ram, self.root):
            os.makedirs(d)
        if mode:
            self.put('mode.json', {'mode': mode})
        if model:
            self.put('model.json', MODEL)
        if confirmed:
            # (14): these scenarios check the return itself; the held block until GL's VPN has its own tests (test_ov_a82)
            self.put('settings.json', {'full_control': True, 'full_control_consent': ov_mode.WARNING_VERSION, 'hold_gl': False})

    def put(self, name, data, ram=False):
        with open(os.path.join(self.ram if ram else self.conf, name), 'w', encoding='utf-8') as f:
            f.write(data if isinstance(data, str) else json.dumps(data))

    def get(self, name, ram=False):
        p = os.path.join(self.ram if ram else self.conf, name)
        if not os.path.exists(p):
            return None
        with open(p, encoding='utf-8') as f:
            return norm(json.load(f))

    def has(self, name, ram=False):
        return os.path.exists(os.path.join(self.ram if ram else self.conf, name))

    def proc(self, pid, cmdline):
        d = os.path.join(self.root, 'proc', str(pid))
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, 'cmdline'), 'wb') as f:
            f.write(cmdline)

    def case(self, cmd, args=(), stubs=None, **kw):
        c = {'conf': self.conf, 'ram': self.ram, 'root': self.root, 'cmd': cmd, 'args': list(args), 'stubs': stubs or {}}
        c.update(kw)
        return c


def run_py(case):
    app = ov_main.App(case['conf'], case['ram'], out=lambda *_: None)
    app.root = case.get('root') or ''
    st = case.get('stubs') or {}
    out = {'calls': [], 'applies': []}
    if not case.get('real_run'):
        def run(argv, *a, **k):
            out['calls'].append(list(argv))
            for x in st.get('run_rc', []):
                if argv[0] == x[0]:
                    return x[1], (x[2] if len(x) > 2 else ''), ''
            return 0, '', ''
        app.ctx.run = run
    app.ctx.sleep = lambda s: None
    patches = []
    if 'routing' in st:
        patches.append(mock.patch.object(ov_main.ov_exec, 'routing_killswitch', lambda ctx, m: st['routing']))
    if 'converge' in st:
        def converge(*a, **k):
            out['converged'] = True
            return {'phase': st['converge']}
        app.converge = converge
    if 'observed' in st:
        app.kernel = lambda m: {'observed': None if st['observed'] is False else st['observed'], 'code': 'VPN-OWN-001'}
    if st.get('want'):
        app.want = lambda m, ids=None: {'links': [], 'peers': [], 'routes': [], 'rules': [], 'owned': ['ovw1'], 'lanes': []}
    if 'apply' in st:
        seq = st['apply']

        def apply(ctx, plan, target, prev, path, kind, *a, **k):
            out['applies'].append(kind)
            r = seq[min(len(out['applies']), len(seq)) - 1]
            return {'phase': r['phase'], 'code': r.get('code') or 'VPN-OWN-016', 'failed': r.get('failed'), 'waited': []}
        patches.append(mock.patch.object(ov_main.ov_exec, 'apply', apply))
    if 'enable' in st:
        app.gate = lambda boot=False: {'ok': True, 'reasons': []}
        app.bring_up = lambda m: st['enable'].get('bring_up', True)
        app.dns_ensure = lambda *a, **k: None
        app.wan_mtu_read = lambda: None
        app.boot_notes = lambda m: None
        app.gl_backup = lambda: json.loads(json.dumps(st['enable']['fresh']))
    app.dns_stop = lambda: None
    app.ovpn_down = lambda *a, **k: None
    for k, v in (case.get('set') or {}).items():
        setattr(app, k, v)
    for p in patches:
        p.start()
    try:
        r1 = r2 = None
        if case['cmd'] == 'lines':
            for i in range(500):
                app.ctx.log('VPN-OWN-015', [['i', i]])
            r1 = len(app.ctx.lines)
            app.ctx.lines_max = 0
            for i in range(10):
                app.ctx.log('VPN-OWN-015', [['i', i]])
            r2 = len(app.ctx.lines)
        elif case['cmd'] == 'run_cap':
            rc, o, _ = app.ctx.run(case['argv'], max_out=case.get('max')) if case.get('max') is not None else \
                app.ctx.run(case['argv'])
            r1, r2 = rc, len(o)
        else:
            res = getattr(app, case['cmd'])(*case.get('args', []))
            r1, r2 = (res if isinstance(res, tuple) else (res, None))
            if isinstance(r1, dict):
                r1 = json.dumps(r1)
        out.update({'ok': True, 'code': r1, 'extra': r2})
    finally:
        for p in patches:
            p.stop()
    out['mode'] = app.mode()
    return out


def verify_py(server, text):
    v = ov_proof.verify(server, text)
    return {'code': v['code'], 'reason': v['reason'], 'proof_ok': v['ok']}


def run_lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_codex.lua'), str(PKG / 'lua')], input=json.dumps(case),
                       capture_output=True, text=True, encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'))
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-600:]))
    out = json.loads(r.stdout.strip().splitlines()[-1])
    for k in ('calls', 'applies'):
        out[k] = out[k] or []  # cjson: an empty table is {}
    if out.get('ok') is False:
        raise AssertionError('lua error: %s' % out.get('code'))
    return out


def verify_lua(server, text):
    return run_lua({'cmd': 'verify', 'server': server, 'text': text})


EARLY = {'want': True}


class Mixin:
    drive = None
    verify = None

    def lab(self, **kw):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        return Lab(d.name, **kw)

    # H3 -----------------------------------------------------------------------------------------------------------
    def test_early_each_mechanism(self):
        lab = self.lab(mode='on')
        quiet = {'links': [], 'nft_present': False}
        for routing, nft, want in ((True, 'COMMITTED', C('OWN-BOOT-KILLSWITCH')), (False, 'COMMITTED', C('OWN-BOOT-GUARD')),
                                   (True, 'ROLLED-BACK', C('OWN-BOOT-GUARD')), (False, 'ROLLED-BACK', C('OWN-BOOT-GUARD'))):
            r = self.drive(lab.case('cmd_early', stubs=dict(EARLY, routing=routing, converge=nft, observed=quiet)))
            self.assertEqual(r['code'], want, (routing, nft))
            self.assertEqual(ov_codes.CODES[r['code']]['class'], 'info' if want == C('OWN-BOOT-KILLSWITCH') else 'perm')
        # a service start on a running mode keeps the live tunnels (no kill-switch-only plan)
        r = self.drive(lab.case('cmd_early', stubs=dict(EARLY, routing=True, converge='ROLLED-BACK',
                                                       observed={'links': ['ovw1'], 'nft_present': True})))
        self.assertEqual(r['code'], C('OWN-BOOT-KILLSWITCH'))
        self.assertNotIn('converged', r)

    def test_early_no_model_and_interrupted(self):
        lab = self.lab(mode='on', model=False)
        self.assertEqual(self.drive(lab.case('cmd_early', stubs=EARLY))['code'], C('OWN-BOOT-GUARD'))
        for mode in ('enabling', 'restoring'):  # H2
            lab.put('mode.json', {'mode': mode})
            r = self.drive(lab.case('cmd_early', stubs=EARLY))
            self.assertEqual((r['code'], r['calls']), (C('OWN-BOOT-GUARD'), []), mode)
        lab.put('mode.json', {'mode': 'off'})
        self.assertEqual(self.drive(lab.case('cmd_early', stubs=EARLY))['code'], C('OWN-OFF'))

    def test_restore_lifts_guard_and_retires_backup(self):
        lab = self.lab(mode='on')
        lab.put('gl-backup.json', BACKUP)
        lab.put('guard.json', {'forward4': '1', 'forward6': '0', 'why': 'early-on'}, ram=True)
        r = self.drive(lab.case('restore', ['owner'], stubs={'observed': {}, 'apply': [{'phase': 'COMMITTED'}]}))
        self.assertEqual((r['code'], r['mode'], r['applies']), (C('OWN-RESTORED'), 'off', ['gl-restore']))
        self.assertFalse(lab.has('guard.json', ram=True))
        for argv in (['nft', 'delete', 'table', 'inet', 'homensai_ov_guard'], ['sysctl', '-w', 'net.ipv4.ip_forward=1'],
                     ['sysctl', '-w', 'net.ipv6.conf.all.forwarding=0']):
            self.assertIn(argv, r['calls'])
        self.assertFalse(lab.has('gl-backup.json'))  # H5: the copy is spent only after a completed return
        self.assertEqual(lab.get('gl-backup.prev.json'), BACKUP)

    # H6 -----------------------------------------------------------------------------------------------------------
    def test_restore_fails_before_gl_route_back_to_on(self):
        lab = self.lab(mode='on')
        lab.put('gl-backup.json', BACKUP)
        lab.put('guard.json', {'forward4': '1', 'forward6': '1'}, ram=True)
        r = self.drive(lab.case('restore', ['owner'], stubs={'observed': {}, 'apply': [
            {'phase': 'ROLLED-BACK', 'failed': 2, 'code': C('OWN-JOURNAL-ROLLED-BACK')}, {'phase': 'COMMITTED'}]}))
        self.assertEqual((r['code'], r['mode'], r['applies']), (C('OWN-RESTORE-ROLLED-BACK'), 'on', ['gl-restore', 'gl-off']))
        self.assertTrue(lab.has('gl-backup.json'))
        self.assertTrue(lab.has('guard.json', ram=True))  # nothing proven: the block stays
        # GL cannot be switched off again -> controlled recovery (restoring), the backup stays
        r = self.drive(lab.case('restore', ['owner'], stubs={'observed': {}, 'apply': [
            {'phase': 'ROLLED-BACK', 'failed': 1, 'code': C('OWN-JOURNAL-ROLLED-BACK')}, {'phase': 'ROLLED-BACK'}]}))
        self.assertEqual((r['code'], r['mode']), (C('OWN-JOURNAL-ROLLED-BACK'), 'restoring'))
        # failure after the GL route was confirmed (in our teardown): no way back to on
        lab.put('mode.json', {'mode': 'on'})
        r = self.drive(lab.case('restore', ['owner'], stubs={'observed': {}, 'apply': [
            {'phase': 'ROLLED-BACK', 'failed': 99, 'code': C('OWN-JOURNAL-ROLLED-BACK')}]}))
        self.assertEqual((r['mode'], r['applies']), ('restoring', ['gl-restore']))
        self.assertTrue(lab.has('gl-backup.json'))

    # H2 / H6 ------------------------------------------------------------------------------------------------------
    def test_recover_and_boot_finish_interrupted(self):
        for cmd, mode in (('cmd_recover', 'enabling'), ('cmd_recover', 'restoring'), ('cmd_boot', 'enabling'),
                          ('cmd_boot', 'restoring')):
            lab = self.lab(mode=mode)
            lab.put('gl-backup.json', BACKUP)
            lab.put('guard.json', {'forward4': '1', 'forward6': '1'}, ram=True)
            r = self.drive(lab.case(cmd, stubs={'observed': {}, 'apply': [{'phase': 'COMMITTED'}]}))
            self.assertEqual((r['code'], r['mode']), (C('OWN-RESTORED'), 'off'), (cmd, mode))
            self.assertFalse(lab.has('guard.json', ram=True))
        lab = self.lab(mode='on')
        r = self.drive(lab.case('cmd_recover', stubs={'observed': {}, 'apply': [{'phase': 'COMMITTED'}]}))
        self.assertEqual((r['code'], r['mode'], r['applies']), (C('OWN-PLAN-NOOP'), 'on', []))

    # H5 -----------------------------------------------------------------------------------------------------------
    def test_one_enable_reservation(self):
        lab = self.lab(mode='off', model=False)
        a = json.loads(self.drive(lab.case('rpc', ['ownvpn', json.dumps({'action': 'enable'})]))['code'])
        self.assertEqual((a['done'], a['code']), (True, C('OWN-ENABLE-STARTED')))
        op = lab.get('enable-op.json', ram=True)
        with open(os.path.join(lab.root, 'spawned.json')) as f:
            argv = json.load(f)
        self.assertEqual(argv[-2:], ['start', op['id']])
        a = json.loads(self.drive(lab.case('rpc', ['ownvpn', json.dumps({'action': 'enable'})]))['code'])
        self.assertEqual((a['done'], a['code']), (False, C('OWN-PLAN-NOOP')))  # second tab: busy
        self.assertEqual(lab.get('enable-op.json', ram=True), op)
        before = lab.get('enable.json', ram=True)
        r = self.drive(lab.case('cmd_start', ['another-id'], stubs={'enable': {'fresh': FRESH}}))
        self.assertEqual(r['code'], C('OWN-PLAN-NOOP'))
        self.assertEqual((lab.get('enable.json', ram=True), lab.has('gl-backup.json')), (before, False))
        lab.put('mode.json', {'mode': 'on'})  # the right id, but the mode moved on: nothing, the reservation goes
        r = self.drive(lab.case('cmd_start', [op['id']], stubs={'enable': {'fresh': FRESH}}))
        self.assertEqual((r['code'], lab.has('enable-op.json', ram=True)), (C('OWN-PLAN-NOOP'), False))

    @staticmethod
    def handed_off(lab):
        """a12-72e FIX Н6: GL still shows our hand-off (its failover hotplug in the module's neutral folder) = an unfinished return."""
        p = lab.root + ov_main.ov_plan.GL_NEUTRAL
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, 'w').close()

    def test_enable_keeps_unfinished_backup(self):
        lab = self.lab(mode='off')
        lab.put('gl-backup.json', BACKUP)
        self.handed_off(lab)
        st = {'enable': {'fresh': FRESH}, 'apply': [{'phase': 'COMMITTED'}]}
        r = self.drive(lab.case('cmd_enable', stubs=st))
        self.assertEqual((r['code'], r['mode']), (C('OWN-ENABLED'), 'on'))
        self.assertEqual(lab.get('gl-backup.json'), BACKUP)  # never overwritten while GL shows the unfinished return
        lab = self.lab(mode='off')
        r = self.drive(lab.case('cmd_enable', stubs=st))
        self.assertEqual((r['code'], lab.get('gl-backup.json')), (C('OWN-ENABLED'), FRESH))
        # a12-72e FIX Н6 (stage V: a copy of 02:39 kept at 08:18): GL runs as GL (its vpn-client link is there, no neutral hotplug) =
        # the old copy is stale: it becomes gl-backup.prev.json and a fresh copy is taken
        lab = self.lab(mode='off')
        lab.put('gl-backup.json', BACKUP)
        os.makedirs(lab.root + '/etc/rc.d', exist_ok=True)
        open(lab.root + '/etc/rc.d/S99vpn-client', 'w').close()
        st3 = dict(st, run_rc=[['ls', 0, 'S99vpn-client\n']])
        r = self.drive(lab.case('cmd_enable', stubs=st3))
        self.assertEqual((r['code'], lab.get('gl-backup.json'), lab.get('gl-backup.prev.json')), (C('OWN-ENABLED'), FRESH, BACKUP))
        # bring-up fails, GL untouched: a fresh copy is spent, a kept one stays
        lab = self.lab(mode='off')
        st2 = {'enable': {'fresh': FRESH, 'bring_up': False}, 'converge': 'COMMITTED'}
        r = self.drive(lab.case('cmd_enable', stubs=st2))
        self.assertEqual((r['code'], r['mode'], lab.has('gl-backup.json')), (C('OWN-JOURNAL-ROLLED-BACK'), 'off', False))
        lab.put('gl-backup.json', BACKUP)
        self.handed_off(lab)
        self.drive(lab.case('cmd_enable', stubs=st2))
        self.assertEqual(lab.get('gl-backup.json'), BACKUP)

    # H4 -----------------------------------------------------------------------------------------------------------
    def test_start_confirms_live_daemon(self):
        st = {'enable': {'fresh': FRESH}, 'apply': [{'phase': 'COMMITTED'}], 'observed': {}}
        lab = self.lab(mode='off')
        lab.put('enable-op.json', {'id': 'op1', 't': 0}, ram=True)
        lab.put('heartbeat.json', {'t': 1, 'up': 1, 'pid': DPID, 'ready': True}, ram=True)
        lab.proc(DPID, b'lua\0/usr/lib/homensai-ov/lua/ov_main.lua\0--conf\0/etc/homensai-ov\0daemon\0')
        r = self.drive(lab.case('cmd_start', ['op1'], stubs=st, set={'daemon_wait': 0}))
        self.assertEqual((r['code'], r['mode']), (C('OWN-ENABLED'), 'on'))
        with open(os.path.join(lab.root, 'daemon-start.json')) as f:
            self.assertEqual(json.load(f), ['/etc/init.d/homensai-ov', 'start'])
        self.assertEqual(lab.get('enable.json', ram=True)['code'], C('OWN-ENABLED'))
        self.assertFalse(lab.has('enable-op.json', ram=True))
        for hb, cmdline in ((None, None), ({'t': 1, 'up': 1, 'pid': DPID, 'ready': False}, b'ov_main.lua\0daemon\0'),
                            ({'t': 1, 'up': 1, 'pid': DPID, 'ready': True}, b'/bin/sh\0-c\0sleep\0')):
            lab = self.lab(mode='off')
            if hb:
                lab.put('heartbeat.json', hb, ram=True)
                lab.proc(DPID, cmdline)
            r = self.drive(lab.case('cmd_start', [], stubs=st, set={'daemon_wait': 0}))
            self.assertEqual((r['code'], r['mode']), (C('OWN-DAEMON-DEAD'), 'off'), hb)
            self.assertEqual(r['applies'], ['gl-off', 'gl-restore'])  # rolled back to GL
            self.assertEqual(lab.get('enable.json', ram=True)['code'], C('OWN-DAEMON-DEAD'))

    # M3 / M4 ------------------------------------------------------------------------------------------------------
    def test_proof_raw_types_and_caps(self):
        srv = {'proposed_host': 'de123.nordvpn.com', 'pub': 'KEY'}
        key = {'name': 'public_key', 'value': 'KEY'}

        def rec(techs):
            return {'hostname': 'de123.nordvpn.com', 'station': '198.51.100.7', 'status': 'online', 'technologies': techs}
        wg = {'identifier': 'wireguard_udp', 'pivot': {'status': 'online'}, 'metadata': [key]}
        for answer, want in (([rec([wg, None])], (C('OWN-API-BAD'), 'broken')),
                             ([rec([wg]), None], (C('OWN-API-BAD'), 'broken')),
                             ([rec([dict(wg, metadata=[None, key])])], (C('OWN-PROOF-OK'), None)),
                             ([rec([dict(wg, pivot=None)])], (C('OWN-SERVER-UNSUITABLE'), 'no-wg')),
                             ([rec({})], (C('OWN-SERVER-UNSUITABLE'), 'no-wg')),
                             ([rec([wg])] * 51, (C('OWN-API-TOO-BIG'), 'records')),
                             ([rec([wg] * 65)], (C('OWN-API-TOO-BIG'), 'technologies')),
                             ([rec([dict(wg, metadata=[key] * 65)])], (C('OWN-API-TOO-BIG'), 'metadata'))):
            v = self.verify(srv, json.dumps(answer))
            self.assertEqual((v['code'], v['reason']), want, json.dumps(answer)[:120])

    def test_run_byte_cap(self):
        lab = self.lab()
        argv = ['sh', '-c', 'printf 0123456789abcdef']
        r = self.drive(lab.case('run_cap', real_run=True, argv=argv, max=10))
        self.assertEqual((r['code'], r['extra']), (r['code'], 11))
        r = self.drive(lab.case('run_cap', real_run=True, argv=argv, max=None))
        self.assertEqual((r['code'], r['extra']), (0, 16))

    # Fable F-M4 ---------------------------------------------------------------------------------------------------
    def test_exit_code_never_success_on_failure(self):
        values = [0, 256, 2 * 256, 9, -1, None, 'x']
        self.assertEqual(self.exits(values), [0, 1, 2, 137, 255, 255, 255])

    # Fable F-L1 ---------------------------------------------------------------------------------------------------
    def test_stale_lock_takeover_is_atomic(self):
        lab = self.lab()
        lock = os.path.join(lab.ram, 'lock')

        def held(pid):
            os.makedirs(lock, exist_ok=True)
            with open(os.path.join(lock, 'pid'), 'w') as f:
                f.write(pid)
        held(str(DPID))  # a dead holder: taken over, nothing left behind
        r = self.drive(lab.case('lock', [1]))
        self.assertTrue(r['code'])
        self.assertEqual(sorted(x for x in os.listdir(lab.ram) if x.startswith('lock')), ['lock'])
        shutil.rmtree(lock)
        held('12345')  # the judged dead holder was 999 but a fresh lock (12345) is there now: put back, not broken
        r = self.drive(lab.case('lock_break', [lock, '999']))
        self.assertFalse(r['code'])
        with open(os.path.join(lock, 'pid')) as f:
            self.assertEqual(f.read(), '12345')
        self.assertEqual(sorted(x for x in os.listdir(lab.ram) if x.startswith('lock')), ['lock'])
        r = self.drive(lab.case('lock_break', [lock, '12345']))  # the right holder: broken, gone
        self.assertEqual((r['code'], os.path.exists(lock)), (True, False))
        self.assertFalse(self.drive(lab.case('lock_break', [lock, '12345']))['code'])  # nothing to break

    # M6 -----------------------------------------------------------------------------------------------------------
    def test_log_buffer_bounded(self):
        r = self.drive(self.lab().case('lines'))
        self.assertEqual((r['code'], r['extra']), (200, 200))  # 500 lines -> the last 200; lines_max=0 keeps nothing new


class Python(Mixin, unittest.TestCase):
    drive = staticmethod(run_py)

    @staticmethod
    def exits(values):  # the Python twin gets returncodes, not wait statuses: the same verdicts on its own inputs
        m = {0: 0, 256: 1, 512: 2, 9: -9, -1: None}
        return [ov_main.ov_exec.exit_code(m.get(v, v) if not isinstance(v, str) else v) if v != -1 else
                ov_main.ov_exec.exit_code(None) for v in values]

    def test_signal_and_missing_returncode(self):
        self.assertEqual([ov_main.ov_exec.exit_code(x) for x in (0, 1, -9, -15, None, True)], [0, 1, 137, 143, 255, 255])
    verify = staticmethod(verify_py)

    def test_ovrun_closes_files(self):  # L4
        src = (PKG / 'py' / 'ov_ovrun.py').read_text(encoding='utf-8')
        self.assertNotIn(".read().split()[0])\n            cmd = open(", src)
        self.assertNotIn("if open('/proc/%d/stat'", src)


@unittest.skipUnless(LUA, 'lua5.1 not installed')
class Lua(Mixin, unittest.TestCase):
    drive = staticmethod(run_lua)

    @staticmethod
    def exits(values):
        return run_lua({'cmd': 'exit_code', 'values': values})['code']
    verify = staticmethod(verify_lua)


# shell: init (H2/H3) and watchdog (M5/H2/H6) ---------------------------------------------------------------------------
STUB_SYSCTL = '#!/bin/sh\necho "sysctl $*" >>"$LOG"\n[ "$1" = "-n" ] && echo 1\nexit 0\n'
STUB_NFT = '#!/bin/sh\necho "nft $*" >>"$LOG"\ncat >/dev/null\nexit 0\n'
STUB_RUN = '#!/bin/sh\necho "run $*" >>"$LOG"\nexit ${EARLY_RC:-0}\n'
HARNESS = ('procd_open_instance() { echo open >>"$LOG"; }\nprocd_set_param() { echo "param $*" >>"$LOG"; }\n'
           'procd_close_instance() { echo close >>"$LOG"; }\nlogger() { :; }\n. "$INIT"\nstart_service\n')


@unittest.skipUnless(SH, 'sh not installed')
class InitScript(unittest.TestCase):
    """The installed init's start_service (sourced with procd stubbed) with stub sysctl/nft and a stub or REAL `early`."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.base = d.name
        self.lab = Lab(os.path.join(d.name, 'lab'))
        self.log = os.path.join(d.name, 'log')
        for name, text in (('sysctl', STUB_SYSCTL), ('nft', STUB_NFT), ('run', STUB_RUN)):
            p = os.path.join(d.name, name)
            with open(p, 'w', newline='\n') as f:
                f.write(text)
            os.chmod(p, 0o755)

    def start(self, mode, early_rc=0, run=None):
        if mode:
            self.lab.put('mode.json', {'mode': mode})
        env = dict(os.environ, LOG=self.log, INIT=str(PKG / 'service' / 'homensai-ov.init'), OV_CONF=self.lab.conf,
                   OV_RAM=self.lab.ram, OV_RUN=run or os.path.join(self.base, 'run'), EARLY_RC=str(early_rc),
                   OV_SYSCTL=os.path.join(self.base, 'sysctl'), OV_NFT=os.path.join(self.base, 'nft'))
        if os.path.exists(self.log):
            os.remove(self.log)
        r = subprocess.run([SH, '-c', HARNESS], env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.out = r.stdout + r.stderr
        if not os.path.exists(self.log):
            return []
        with open(self.log) as f:
            return f.read().splitlines()

    def test_on_with_proven_early(self):
        log = self.start('on')
        self.assertTrue(log[0].startswith('run ') and log[0].endswith(' early'), log)
        self.assertFalse([x for x in log if x.startswith(('sysctl', 'nft'))])
        self.assertIn('open', log)
        self.assertTrue(any(x.startswith('param command') and x.endswith(' daemon') for x in log))

    def test_failed_early_sets_guard_before_daemon(self):
        log = self.start('on', early_rc=1)
        i_open = log.index('open')
        for want in ('sysctl -w net.ipv4.ip_forward=0', 'sysctl -w net.ipv6.conf.all.forwarding=0'):
            self.assertLess(log.index(want), i_open, log)
        nft = [i for i, x in enumerate(log) if x.startswith('nft -f ')]  # a12-106: a file of the RAM dir, never /dev/stdin
        self.assertTrue(nft and nft[0] < i_open and 'nft -f -' not in log, log)
        g = self.lab.get('guard.json', ram=True)
        self.assertEqual((g['forward4'], g['forward6'], g['why']), ('1', '1', 'early-on'))

    def test_interrupted_modes_start_early_and_daemon(self):
        for mode in ('enabling', 'restoring'):
            log = self.start(mode)
            self.assertTrue(log and log[0].endswith(' early') and 'open' in log, (mode, log))

    def test_off_and_missing_mode_start_nothing(self):
        self.assertEqual(self.start('off'), [])
        os.remove(os.path.join(self.lab.conf, 'mode.json'))
        self.assertEqual(self.start(None), [])

    def test_real_early_interrupted_enabling_guards(self):
        """H2 through the installed path: power cut in `enabling` -> the real `early` (both twins) says VPN-OWN-136,
        exits 1, the init sets the guard and still registers the daemon (its boot returns GL)."""
        runs = ['%s %s' % (sys.executable, PKG / 'py' / 'ov_main.py')]
        if LUA:
            runs.append('%s %s' % (LUA, PKG / 'lua' / 'ov_main.lua'))
        for run in runs:
            if self.lab.has('guard.json', ram=True):
                os.remove(os.path.join(self.lab.ram, 'guard.json'))
            log = self.start('enabling', run=run)
            self.assertIn('VPN-OWN-136', self.out, run)  # the real early answered, not a crash
            self.assertIn('sysctl -w net.ipv4.ip_forward=0', log, run)
            self.assertIn('open', log)
            self.assertEqual(self.lab.get('guard.json', ram=True)['why'], 'early-enabling')


@unittest.skipUnless(SH, 'sh not installed')
class Watchdog(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.lab = Lab(os.path.join(d.name, 'lab'), mode='on')
        self.procd = os.path.join(self.lab.root, 'proc')
        self.lab.proc(DPID, b'/usr/bin/lua\0/usr/lib/homensai-ov/lua/ov_main.lua\0--conf\0/etc/homensai-ov\0daemon\0')
        self.uptime(1010.5)
        self.lab.put('heartbeat.json', {'t': 1000.2, 'up': 1000.2, 'pid': DPID, 'ready': True}, ram=True)

    def uptime(self, v):
        with open(os.path.join(self.procd, 'uptime'), 'w') as f:
            f.write('%.2f 100.00\n' % v)

    def wd(self):
        env = dict(os.environ, OV_CONF=self.lab.conf, OV_RAM=self.lab.ram, OV_PROC=self.procd, OV_STALE='90',
                   OV_CMD='echo CMD')
        r = subprocess.run([SH, str(PKG / 'service' / 'homensai-ov-watchdog.sh')], env=env, capture_output=True,
                           text=True)
        return r.stdout

    def test_fresh_heartbeat_ok(self):
        self.assertIn('watchdog=ok', self.wd())

    def test_stale_by_uptime_two_strikes(self):
        self.uptime(1200.0)
        self.assertIn('strike=1 why=silent-200s', self.wd())
        out = self.wd()
        self.assertIn('watchdog=restore why=silent-200s', out)
        self.assertIn('CMD restore watchdog', out)

    def test_future_stamp_and_reused_pid_are_broken(self):
        self.uptime(900.0)  # the stamp is from the future (never trusted as fresh)
        self.assertIn('why=future-', self.wd())
        os.remove(os.path.join(self.lab.ram, 'watchdog.strikes'))
        self.uptime(1010.5)
        self.lab.proc(DPID, b'/bin/sh\0-c\0sleep 100\0')  # a reused pid is not our daemon
        self.assertIn('why=no-daemon', self.wd())

    def test_interrupted_transition(self):
        self.lab.put('mode.json', {'mode': 'restoring'})
        lock = os.path.join(self.lab.ram, 'lock')
        os.makedirs(lock)
        with open(os.path.join(lock, 'pid'), 'w') as f:
            f.write(str(DPID))  # a live lock holder = a command at work
        self.assertIn('watchdog=busy mode=restoring', self.wd())
        shutil.rmtree(lock)
        self.assertIn('strike=1 why=interrupted-restoring', self.wd())
        out = self.wd()
        self.assertIn('watchdog=recover', out)
        self.assertIn('CMD recover watchdog', out)
        self.lab.put('mode.json', {'mode': 'off'})
        self.assertIn('watchdog=idle', self.wd())


if __name__ == '__main__':
    unittest.main()
