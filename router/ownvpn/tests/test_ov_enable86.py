# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-86 (stand MT3000 -83, 26.11 21:32): after «Вернуть управление GL» + an import the owner's «Включить полное управление» met
GL's tunnel-switch.sh: the gate said VPN-OWN-048 («retried automatically»), nothing retried, the mode stayed off 15 min until a
second press. Now the `start` worker of the owner's press waits for the busy gate (VPN-OWN-310), the module lock free in between,
enables once it is free, gives up after ENABLE_WAIT s (VPN-OWN-311, nothing changed); the owner's «restore» / «off» cancels it
(VPN-OWN-312). Both twins through ONE set of cases (Python App in-process, Lua App via tests/ov_driver_enable86.lua)."""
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

C = ov_codes.code
LUA = shutil.which('lua5.1')
MODEL = {'servers': [], 'channels': [], 'identities': [], 'tunnels': []}
FRESH = {'schema': 1, 'clients': [{'iface': 'wgclient1', 'auto': '0'}], 'links': [], 'up': []}
BUSY = {'ok': False, 'code': 'VPN-OWN-048', 'reasons': ['VPN-OWN-048']}
FREE = {'ok': True, 'code': 'VPN-OWN-050', 'reasons': []}
OFFLOAD = {'ok': False, 'code': 'VPN-OWN-049', 'reasons': ['VPN-OWN-049']}
T0 = 1000.0


def norm(v):
    if v == {}:
        return []
    if isinstance(v, dict):
        return {k: norm(x) for k, x in v.items()}
    if isinstance(v, list):
        return [norm(x) for x in v]
    return v


class Lab:
    def __init__(self, base):
        self.conf, self.ram, self.root = (os.path.join(base, x) for x in ('conf', 'ram', 'root'))
        for d in (self.conf, self.ram, self.root):
            os.makedirs(d)
        self.put('mode.json', {'mode': 'off'})
        self.put('model.json', MODEL)
        self.put('settings.json', {'full_control': True, 'full_control_consent': ov_mode.WARNING_VERSION, 'hold_gl': False})

    def put(self, name, data, ram=False):
        with open(os.path.join(self.ram if ram else self.conf, name), 'w', encoding='utf-8') as f:
            f.write(json.dumps(data))

    def get(self, name, ram=False):
        p = os.path.join(self.ram if ram else self.conf, name)
        if not os.path.exists(p):
            return None
        with open(p, encoding='utf-8') as f:
            return norm(json.load(f))

    def has(self, name, ram=False):
        return os.path.exists(os.path.join(self.ram if ram else self.conf, name))

    def case(self, cmd, **kw):
        c = {'conf': self.conf, 'ram': self.ram, 'root': self.root, 'cmd': cmd, 'gates': [FREE], 'cancel_at': 0, 'cancel_by': None,
             'args': []}
        c.update(kw)
        return c


def run_py(case):
    """One case in-process: the gate answers case.gates one after another (the last repeats), the clock moves only by sleep, the
    owner's cancel runs at sleep number cancel_at through a SECOND App (its own lock, like the RPC process) - by 'restore' (the RPC)
    or 'off' (cmd_mode)."""
    out = {'said': [], 'gates': 0, 'sleeps': 0, 'locked_in_sleep': 0, 'applies': [], 'cancel': None, 'seen': [], 'beats': []}
    if case.get('worker_alive'):  # a12-89 Nano n89fable X1: this process is a live `start` worker (<root>/proc/<pid>/cmdline)
        d = os.path.join(case['root'], 'proc', str(os.getpid()))
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, 'cmdline'), 'wb') as f:
            f.write(b'python3\0ov_main.py\0start\0')
    clock = [T0]

    def mk(said):
        app = ov_main.App(case['conf'], case['ram'], out=lambda line: said.append(line))
        app.root = case['root']
        app.ctx.run = lambda argv, *a, **k: (1, '', '')
        app.ctx.clock = lambda: clock[0]
        return app

    app = mk(out['said'])
    gates = case['gates']

    def gate(boot=False):
        g = gates[min(out['gates'], len(gates) - 1)]
        out['gates'] += 1
        return dict(g, reasons=list(g['reasons']))

    def sleep(s):
        out['sleeps'] += 1
        if os.path.isdir(os.path.join(case['ram'], 'lock')):
            out['locked_in_sleep'] += 1
        en = ov_main.ov_exec.read_json(os.path.join(case['ram'], 'enable.json'))
        out['seen'].append(en.get('code') if isinstance(en, dict) else None)
        op = ov_main.ov_exec.read_json(os.path.join(case['ram'], 'enable-op.json'))
        out['beats'].append(op.get('beat') if isinstance(op, dict) else None)
        clock[0] += s
        if case['cancel_at'] and out['sleeps'] == case['cancel_at']:
            other = mk([])
            if case['cancel_by'] == 'restore':
                r = other.rpc('ownvpn', json.dumps({'action': 'restore', 'version': 0}))
                out['cancel'] = [r['code'], r['done']]
            elif case['cancel_by'] == 'new-press':  # a cancel, then a new press of the owner (another reservation)
                assert other.lock(1)
                try:
                    out['cancel'] = [other.enable_cancel('restore'), True]
                    ov_main.ov_exec.write_json(other.r('enable-op.json'), {'id': 'op2', 't': clock[0]}, sync=False)
                    ov_main.ov_exec.write_json(other.r('enable.json'), {'code': C('OWN-ENABLE-STARTED'), 't': 1}, sync=False)
                finally:
                    other.unlock()
            else:
                assert other.lock(1)
                try:
                    out['cancel'] = [other.cmd_mode('off'), True]
                finally:
                    other.unlock()
    app.ctx.sleep = sleep
    app.gate = gate
    app.bring_up = lambda m: True
    app.dns_ensure = lambda *a, **k: None
    app.wan_mtu_read = lambda: None
    app.boot_notes = lambda m: None
    app.gl_backup = lambda: json.loads(json.dumps(FRESH))
    app.daemon_start = lambda: (True, None)
    if case.get('press_in_daemon'):
        def daemon_start():
            """a12-89 F88-03: like the real one, the module lock goes while the daemon starts; the daemon dies (the enable rolls back to
            off) 60 s later and the owner presses «enable» again meanwhile (a second App, its own lock)."""
            app.unlock()
            out['in_enable'] = (ov_main.ov_exec.read_json(os.path.join(case['ram'], 'enable.json')) or {}).get('code')
            clock[0] += 60
            app.set_mode('off')
            other = mk([])
            assert other.lock(1)
            try:
                c, x = other.enable_check()
            finally:
                other.unlock()
            op = ov_main.ov_exec.read_json(os.path.join(case['ram'], 'enable-op.json'))
            out['press'] = [c, x, op.get('id') if isinstance(op, dict) else None]
            return False, C('OWN-DAEMON-DEAD')
        app.daemon_start = daemon_start
    app.dns_stop = lambda: None
    app.ovpn_down = lambda *a, **k: None

    def apply(ctx, plan, target, prev, path, kind, *a, **k):
        out['applies'].append(kind)
        return {'phase': 'COMMITTED', 'code': 'VPN-OWN-016', 'failed': None, 'waited': []}
    with mock.patch.object(ov_main.ov_exec, 'apply', apply):
        if case['cmd'] == 'enable_check':
            r = app.enable_check()
            out['code'] = r[0]
            out['extra'] = r[1]
            op = ov_main.ov_exec.read_json(os.path.join(case['ram'], 'enable-op.json'))
            out['op'] = op.get('id') if isinstance(op, dict) else None
        else:
            assert app.lock(1)  # main() runs every command but status / daemon under the module lock
            out['code'] = getattr(app, case['cmd'])(*case['args'])
    out['held'] = app._locked
    app.unlock()
    out['mode'] = app.mode()
    out['said'] = [line.split()[0] for line in out['said'] if line.split()]
    return out


def run_lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_enable86.lua'), str(PKG / 'lua')], input=json.dumps(case), capture_output=True,
                       text=True, encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'))
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-1500:]))
    out = json.loads(r.stdout.strip().splitlines()[-1])
    for k in ('said', 'applies', 'seen', 'beats'):
        out[k] = out[k] or []
    if isinstance(out.get('code'), dict) and 'age' not in out['code'] and out['code'].get('code') == C('OWN-ENABLE-WAIT-LOST'):
        out['code']['age'] = None  # cjson drops a null field of a table
    if out.get('cancel') == {}:
        out['cancel'] = None
    return out


class Mixin:
    drive = None

    def lab(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        return Lab(d.name)

    def reserved(self, lab, op='op1'):
        lab.put('enable-op.json', {'id': op, 't': 0}, ram=True)

    def test_busy_then_free_enables(self):
        """The gate busy three times (GL's tunnel-switch.sh), then free: the same press enables - no second press."""
        lab = self.lab()
        self.reserved(lab)
        r = self.drive(lab.case('cmd_start', args=['op1'], gates=[BUSY, BUSY, BUSY, FREE]))
        self.assertEqual((r['code'], r['mode']), (C('OWN-ENABLED'), 'on'))
        self.assertEqual(r['said'].count(C('OWN-ENABLE-WAITING')), 1)  # said once, not every 5 s
        self.assertEqual(r['sleeps'], 3)
        self.assertEqual(r['locked_in_sleep'], 0, 'the module lock is free while it waits (owner commands get through)')
        self.assertTrue(r['held'], 'enable itself ran under the lock')
        self.assertEqual(lab.get('enable.json', ram=True)['code'], C('OWN-ENABLED'))
        self.assertFalse(lab.has('enable-op.json', ram=True))
        self.assertIn('gl-off', r['applies'])

    def test_free_at_look_but_busy_in_enable_keeps_waiting(self):
        lab = self.lab()
        self.reserved(lab)
        r = self.drive(lab.case('cmd_start', args=['op1'], gates=[BUSY, FREE, BUSY, FREE]))
        self.assertEqual((r['code'], r['mode'], r['sleeps']), (C('OWN-ENABLED'), 'on', 2))

    def test_busy_beyond_window_gives_final_code(self):
        lab = self.lab()
        self.reserved(lab)
        r = self.drive(lab.case('cmd_start', args=['op1'], gates=[BUSY]))
        self.assertEqual((r['code'], r['mode']), (C('OWN-ENABLE-WAIT-EXPIRED'), 'off'))
        wait, step = ov_main.App.ENABLE_WAIT, ov_main.App.ENABLE_WAIT_STEP
        self.assertEqual(r['sleeps'], wait // step)
        self.assertEqual(lab.get('enable.json', ram=True)['code'], C('OWN-ENABLE-WAIT-EXPIRED'))
        self.assertFalse(lab.has('enable-op.json', ram=True))
        self.assertEqual((r['applies'], lab.has('gl-backup.json')), ([], False), 'nothing changed: GL untouched, no copy')
        self.assertEqual(r['locked_in_sleep'], 0)

    def test_waiting_state_visible(self):
        """status.enable = VPN-OWN-310 while it waits (read at every sleep: the owner's page sees «включение ждёт»)."""
        lab = self.lab()
        self.reserved(lab)
        r = self.drive(lab.case('cmd_start', args=['op1'], gates=[BUSY, BUSY, FREE]))
        self.assertEqual(r['code'], C('OWN-ENABLED'))
        self.assertEqual(r['seen'], [C('OWN-ENABLE-WAITING')] * 2)
        # Nano n86enable X2: the waiting worker checks in (its mark in the reservation, refreshed at every look)
        self.assertEqual(r['beats'], [T0, T0 + ov_main.App.ENABLE_WAIT_STEP])
        # a press during the wait answers VPN-OWN-310 (nothing started twice)
        lab2 = self.lab()
        lab2.put('enable-op.json', {'id': 'op1', 't': T0 - 100, 'beat': T0 - 7}, ram=True)
        lab2.put('enable.json', {'code': C('OWN-ENABLE-WAITING'), 't': 1, 'wait': 600}, ram=True)
        r = self.drive(lab2.case('enable_check'))
        self.assertEqual((r['code'], r['extra'], r['op']), (C('OWN-ENABLE-WAITING'), False, 'op1'))

    def test_dead_waiting_worker_never_blocks_a_new_press(self):
        """Nano n86enable X2: the waiting worker died (crash, killed): its reservation and the waiting state stay, but its mark
        gets old -> a new press clears the stale wait and starts a new worker (a new reservation); no mark at all is stale too."""
        for op in ({'id': 'op1', 't': T0 - 100, 'beat': T0 - ov_main.App.ENABLE_BEAT_STALE},
                   {'id': 'op1', 't': T0 - 100, 'beat': T0 - 300}, {'id': 'op1', 't': T0 - 100}):
            lab = self.lab()
            lab.put('enable-op.json', op, ram=True)
            lab.put('enable.json', {'code': C('OWN-ENABLE-WAITING'), 't': 1, 'wait': 600}, ram=True)
            r = self.drive(lab.case('enable_check'))
            self.assertEqual((r['code'], r['extra']), (None, True), op)
            self.assertTrue(r['op'] and r['op'] != 'op1', op)
            self.assertIn(C('OWN-PLAN-NOOP'), r['said'])
        # a fresh reservation that is NOT waiting (the worker runs import / enable) stays busy (015), as before
        lab = self.lab()
        lab.put('enable-op.json', {'id': 'op1', 't': T0 - 100}, ram=True)
        lab.put('enable.json', {'code': C('OWN-ENABLE-STARTED'), 't': 1}, ram=True)
        r = self.drive(lab.case('enable_check'))
        self.assertEqual((r['code'], r['extra'], r['op']), (C('OWN-PLAN-NOOP'), False, 'op1'))

    def test_owner_restore_cancels(self):
        lab = self.lab()
        self.reserved(lab)
        r = self.drive(lab.case('cmd_start', args=['op1'], gates=[BUSY, BUSY, BUSY, FREE], cancel_at=2, cancel_by='restore'))
        self.assertEqual(r['cancel'], [C('OWN-ENABLE-CANCELLED'), True])
        self.assertEqual((r['code'], r['mode'], r['applies']), (C('OWN-ENABLE-CANCELLED'), 'off', []))
        self.assertEqual(r['sleeps'], 2, 'the worker stops at its next look')
        self.assertEqual(lab.get('enable.json', ram=True)['code'], C('OWN-ENABLE-CANCELLED'))
        self.assertFalse(lab.has('enable-op.json', ram=True))
        self.assertFalse(lab.has('gl-backup.json'))

    def test_owner_off_cancels(self):
        lab = self.lab()
        self.reserved(lab)
        r = self.drive(lab.case('cmd_start', args=['op1'], gates=[BUSY], cancel_at=1, cancel_by='off'))
        self.assertEqual(r['cancel'], [C('OWN-MODE-OFF-SAVED'), True])
        self.assertEqual((r['code'], r['mode'], r['sleeps']), (C('OWN-ENABLE-CANCELLED'), 'off', 1))
        self.assertEqual(lab.get('enable.json', ram=True)['code'], C('OWN-ENABLE-CANCELLED'))

    def test_cancelled_worker_keeps_a_later_press(self):
        """A cancel + a new press (another reservation) before the old worker looks: the old worker writes nothing, removes nothing."""
        lab = self.lab()
        self.reserved(lab)
        r = self.drive(lab.case('cmd_start', args=['op1'], gates=[BUSY], cancel_at=1, cancel_by='new-press'))
        self.assertEqual(r['code'], C('OWN-ENABLE-CANCELLED'))
        self.assertEqual(lab.get('enable-op.json', ram=True)['id'], 'op2')
        self.assertEqual(lab.get('enable.json', ram=True)['code'], C('OWN-ENABLE-STARTED'))

    def test_other_refusal_is_final_at_once(self):
        lab = self.lab()
        self.reserved(lab)
        r = self.drive(lab.case('cmd_start', args=['op1'], gates=[OFFLOAD]))
        self.assertEqual((r['code'], r['mode'], r['sleeps']), (C('OWN-GATE-OFFLOAD'), 'off', 0))
        self.assertNotIn(C('OWN-ENABLE-WAITING'), r['said'])
        # the gate turns to another reason while it waits: that reason, at once
        lab = self.lab()
        self.reserved(lab)
        r = self.drive(lab.case('cmd_start', args=['op1'], gates=[BUSY, OFFLOAD]))
        self.assertEqual((r['code'], r['mode'], r['sleeps']), (C('OWN-GATE-OFFLOAD'), 'off', 1))

    def test_no_reservation_no_wait(self):
        """A `start` without a reservation id (a CLI run, not the owner's press) never waits."""
        lab = self.lab()
        r = self.drive(lab.case('cmd_start', args=[], gates=[BUSY]))
        self.assertEqual((r['code'], r['sleeps']), (C('OWN-GATE-BUSY'), 0))
        self.assertEqual(lab.get('enable.json', ram=True)['code'], C('OWN-GATE-BUSY'))


class PyTwin(Mixin, unittest.TestCase):
    drive = staticmethod(run_py)


@unittest.skipUnless(LUA, 'lua5.1 not installed (the test image has it)')
class LuaTwin(Mixin, unittest.TestCase):
    drive = staticmethod(run_lua)


class Codes(unittest.TestCase):
    def test_codes_free_numbers(self):
        for k, n, cls in (('OWN-ENABLE-WAITING', 'VPN-OWN-310', 'temp'), ('OWN-ENABLE-WAIT-EXPIRED', 'VPN-OWN-311', 'temp'),
                          ('OWN-ENABLE-CANCELLED', 'VPN-OWN-312', 'info')):
            self.assertEqual((C(k), ov_codes.CODES[n]['class']), (n, cls))


if __name__ == '__main__':
    unittest.main()
