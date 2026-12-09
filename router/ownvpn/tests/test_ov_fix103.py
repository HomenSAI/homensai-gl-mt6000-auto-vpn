# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-103 (the power-cut-during-transition series on the stand, -99 / -101, and the Nano review of -102). Both twins
(Python reference; the pure controller calls replayed on Lua through ov_driver_srv.lua, the App level through ov_driver_fix103.lua):
  1  the boot after a power cut never waits for a lane tunnel's handshake (boot-all: async = ov_model.lane_devs, like the enable since -73
     indep): a silent lane server rolled the whole boot-all back - the lanes stayed down and were rebuilt only by the tick's lane walk,
     which runs only on a tick the pair has nothing to do;
  2  Nano cold102 (medium): with wan_cold_wait > COLD_KEEP an attempt started at the end of the cold window got its verdict after the
     WAN-up time was dropped - its silence struck the server. The WAN-up time now stays while such an attempt is pending."""
import copy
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
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_import  # noqa: E402
import ov_main  # noqa: E402
import ov_mode  # noqa: E402
import ov_model  # noqa: E402
import ov_plan  # noqa: E402
import ov_stops as S_  # noqa: E402
from test_ov_srv import LUA, Twin, base  # noqa: E402
from test_ov_cold102 import CFG, FACTS, model as cold_model  # noqa: E402

C = ov_codes.code


class ColdEdge(Twin):
    """Nano cold102: the verdict of a cold attempt that comes after wan_cold + COLD_KEEP."""

    def test_long_cold_wait_is_still_cold_after_the_keep(self):
        m = cold_model()
        cfg = dict(CFG, wan_cold=180, wan_cold_wait=200)
        st = ov_ctl._st({'wan_up': 100})
        act = {'do': 'server', 'tunnel': 't1', 'server': 's2', 'code': C('OWN-SERVER-CHANGE'), 'cold': True}
        st = self.call('ov_ctl.start_pending', st, act, 279, cfg)  # the last second of the window (279 < 100 + 180)
        silent = {'t1': {'ok': False, 'gen': st['gen']}}
        # 420 >= 100 + 180 + COLD_KEEP (120): -102 dropped wan_up here and judged the silence at 479 as an ordinary failure
        _a, s1 = self.call('ov_ctl.decide', m, st, silent, 420, cfg, True, FACTS)
        self.assertEqual(s1.get('wan_up'), 100)
        self.assertIn('t1', s1['pending'])  # still within its 200 s
        a2, s2 = self.call('ov_ctl.decide', m, s1, silent, 479, cfg, True, FACTS)
        self.assertEqual(a2['resolved'][0]['ok'], False)
        self.assertEqual((s2['strikes'], s2.get('failed_at'), s2['silent']), ({}, None, {}))  # no verdict on the cold silence
        self.assertEqual(s2['cold_at'], {'t1': {'s2': 479}})
        _a, s3 = self.call('ov_ctl.decide', m, s2, {'t1': {'ok': False, 'gen': s2['gen']}}, 480, cfg, True, FACTS)
        self.assertNotIn('wan_up', s3)  # judged: the window memory goes at the next tick
        self.assertNotIn('cold_at', s3)

    def test_default_wait_unchanged(self):
        m = cold_model()
        _a, s = self.call('ov_ctl.decide', m, ov_ctl._st({'wan_up': 100, 'cold_at': {'t1': {'s2': 150}}}), {}, 400, dict(CFG), None, FACTS)
        self.assertNotIn('wan_up', s)  # nothing pending: wan_cold + COLD_KEEP as in -102
        st = ov_ctl._st({'wan_up': 100})
        st = self.call('ov_ctl.start_pending', st, {'do': 'server', 'tunnel': 't1', 'server': 's2', 'code': C('OWN-SERVER-CHANGE')}, 300,
                       dict(CFG))  # started after the window: not cold, never keeps wan_up
        _a, s2 = self.call('ov_ctl.decide', m, st, {'t1': {'ok': False, 'gen': st['gen']}}, 400, dict(CFG), True, FACTS)
        self.assertNotIn('wan_up', s2)
        _a, s3 = self.call('ov_ctl.decide', m, ov_ctl._st({'wan_up': 500}), {}, 400, dict(CFG), None, FACTS)
        self.assertNotIn('wan_up', s3)  # a clock that went back: dropped as before


def lane_model():
    return ov_model.effective(ov_import.upgrade(base()))


def lab(d):
    conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
    for x in (conf, ram):
        os.makedirs(x)
    for name, data in (('mode.json', {'mode': 'on'}),
                       ('settings.json', {'full_control': True, 'full_control_consent': ov_mode.WARNING_VERSION})):
        with open(os.path.join(conf, name), 'w') as f:
            json.dump(data, f)
    return conf, ram


def run_py(case):
    out = {'lines': [], 'converge': [], 'lanes_sync': [], 'cold': 0, 'seq': []}
    app = ov_main.App(case['conf'], case['ram'], out=lambda line: out['lines'].append(line))
    app.mode = lambda: 'on'
    app.mode_allowed = lambda: {'ok': True, 'bad': False}
    app.gate = lambda boot=False: {'ok': True, 'reasons': []}
    app.model = lambda: copy.deepcopy(case['model'])
    app.boot_notes = lambda m: None
    app.want = lambda m, only=None: {'owned': [], 'links': [], 'peers': [], 'routes': [], 'rules': [], 'lanes': [], 'only': sorted(only or [])}
    app.killswitch_routes = lambda m: True
    app.kernel = lambda m: {'observed': {'links': [], 'nft_present': False}}
    app.guard_lift = lambda by: True
    app.wan_ready = lambda: True
    app.wan_mtu_read = lambda: None
    app.dns_ensure = lambda m, lanes=None: None

    def lanes_sync(m, force=False):
        out['lanes_sync'].append(force)
        out['seq'].append('fill:%s' % ('force' if force else 'diff'))
    app.lanes_sync = lanes_sync
    app.leave_hs = lambda: 10
    app.enable_walk = lambda m, r1: (m, r1)

    def boot_cold():
        out['cold'] += 1
    app.boot_cold = boot_cold

    def converge(m, desired, kind='apply', fail_closed=True, async_devs=None, hs=None):
        out['converge'].append([kind, sorted(async_devs or [])])
        out['seq'].append(kind)
        return {'phase': case['phase'].get(kind, 'COMMITTED'), 'waited': []}
    app.converge = converge
    out['ret'] = app.bring_up(copy.deepcopy(case['model'])) if case.get('kind') == 'bringup' else app.cmd_boot()
    return out


def run_lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_fix103.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'), timeout=60)
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-1500:]))
    out = json.loads(r.stdout.strip().splitlines()[-1])
    for k in ('lines', 'converge', 'lanes_sync', 'said', 'seq'):
        if out.get(k) == {}:
            out[k] = []
    for k in ('pending', 'ret', 'restore'):  # a Lua nil is no key
        out.setdefault(k, None)
    for c in out.get('converge') or []:
        if c[1] == {}:
            c[1] = []
    return out


class BootLanes(unittest.TestCase):
    def both(self, case):
        outs = []
        for run in ([run_py] + ([run_lua] if LUA else [])):
            d = tempfile.mkdtemp()
            try:
                conf, ram = lab(d)
                outs.append(run(dict(case, conf=conf, ram=ram)))
            finally:
                shutil.rmtree(d)
        if len(outs) > 1:
            for k in ('ret', 'converge', 'lanes_sync', 'cold', 'seq'):
                self.assertEqual(outs[1][k], outs[0][k], 'Lua twin differs: ' + k)
        return outs

    def test_boot_all_never_waits_for_lane_handshakes(self):
        m = lane_model()
        lanes = sorted(ov_model.lane_devs(m))
        self.assertIn('ovw2', lanes)
        self.assertNotIn('ovw1', lanes)  # the pair is still waited for (boot-pair decides the rollback)
        for o in self.both({'model': m, 'phase': {}}):
            self.assertEqual(o['ret'], C('OWN-PLAN-READY'))
            self.assertEqual(o['converge'], [['killswitch', []], ['boot-pair', []], ['boot-all', lanes]])
            # a12-108 laneboot: one forced fill before boot-pair, the boot-all one only refills a changed / failed list
            self.assertEqual((o['lanes_sync'], o['cold']), ([True, False], 0))

    def test_boot_pair_silent_is_the_cold_window(self):
        for o in self.both({'model': lane_model(), 'phase': {'boot-pair': 'ROLLED-BACK'}}):
            self.assertEqual(o['converge'], [['killswitch', []], ['boot-pair', []]])
            self.assertEqual((o['lanes_sync'], o['cold']), ([True], 1))  # a12-108: the lane sets are filled anyway (the tick's pair)

    # a12-108 laneboot (stand -107 30.11 01:12:02, reboot_lanes83 exit_trace_whole_run: a lane-list target left through the PAIR's country
    # 0.5 s after the pair began to carry): the lane sets are new and empty after a reboot; -107 filled them only after boot-all, so in the
    # boot-pair -> boot-all window a lane target had no mark and the pair's `iif br-lan` rule carried it. Failed on -107 (fill after boot-all).
    def test_lane_sets_filled_before_the_pair_carries_boot(self):
        for o in self.both({'model': lane_model(), 'phase': {}}):
            self.assertEqual(o['seq'], ['killswitch', 'fill:force', 'boot-pair', 'boot-all', 'fill:diff'])

    def test_lane_sets_filled_before_the_pair_carries_enable(self):
        for o in self.both({'model': lane_model(), 'phase': {}, 'kind': 'bringup'}):
            self.assertIs(o['ret'], True)
            self.assertEqual(o['seq'], ['killswitch', 'fill:force', 'boot-pair', 'boot-all', 'fill:diff'])

    def test_no_fill_without_the_kill_switch(self):
        # the sets live in the kill switch table: a kill switch that did not commit has none to fill (the boot's later plans fill them)
        for o in self.both({'model': lane_model(), 'phase': {'killswitch': 'ROLLED-BACK'}}):
            self.assertEqual(o['seq'], ['killswitch', 'boot-pair', 'boot-all', 'fill:force'])
        for o in self.both({'model': lane_model(), 'phase': {'killswitch': 'ROLLED-BACK'}, 'kind': 'bringup'}):
            self.assertEqual((o['ret'], o['seq']), (False, ['killswitch']))


# ---- a12-103: the owner's return whose worker never ran (stand -101 22:14: VPN-OWN-163, the mode «on» 600 s) ------------------------------
def run_pickup_py(case):
    out = {'lines': []}
    app = ov_main.App(case['conf'], case['ram'], out=lambda line: out['lines'].append(line))
    app.root = case['root']
    app.ctx.clock = lambda: case['now']
    app.mode = lambda: 'on'
    app.restore = lambda reason: app.say(C('OWN-RESTORED'), [['reason', reason]])
    if case.get('boom'):
        def boom(reason):
            raise RuntimeError('boom')
        app.restore = boom
    app.off_settle = lambda code, why=None: None
    if case.get('op') is not None:
        ov_exec_write(app.r('restore-op.json'), case['op'])
    out['pending'] = app.restore_pending()
    out['ret'] = (app.daemon_pickup() if case.get('daemon') else app.restore_pickup()) if case.get('pickup') else None
    out['op_left'] = os.path.exists(app.r('restore-op.json'))
    rs = app.r('restore.json')
    out['restore'] = ov_main.ov_exec.read_json(rs)['code'] if os.path.exists(rs) else None
    out['said'] = [line.split()[0] for line in out['lines'] if line.strip()]
    return out


def ov_exec_write(path, data):
    with open(path, 'w') as f:
        json.dump(data, f)


def proc(root, pid, cmdline):
    d = os.path.join(root, 'proc', str(pid))
    os.makedirs(d)
    with open(os.path.join(d, 'cmdline'), 'wb') as f:
        f.write(cmdline.replace(' ', '\0').encode())


class RestorePickup(unittest.TestCase):
    def both(self, case, procs=()):
        outs = []
        for run in ([run_pickup_py] + ([run_lua] if LUA else [])):
            d = tempfile.mkdtemp()
            try:
                conf, ram = lab(d)
                root = os.path.join(d, 'root')
                os.makedirs(root)
                for pid, cmd in procs:
                    proc(root, pid, cmd)
                outs.append(run(dict(case, conf=conf, ram=ram, root=root, kind='pickup')))
            finally:
                shutil.rmtree(d)
        if len(outs) > 1:
            for k in ('pending', 'ret', 'op_left', 'restore', 'said'):
                a, b = outs[1].get(k), outs[0].get(k)
                self.assertEqual([] if a == {} else a, b, 'Lua twin differs: ' + k)
        return outs

    def test_no_or_stale_reservation(self):
        for o in self.both({'now': 1000}):
            self.assertIsNone(o['pending'])
        for o in self.both({'now': 1000, 'op': {'id': 'x', 't': 1000 - 900}, 'pickup': True}):
            self.assertEqual((o['pending'], o['ret'], o['restore']), (None, None, None))  # OP_TTL: a new press reserves anew

    def test_a_starting_or_running_worker_gets_the_lock(self):
        for o in self.both({'now': 1000, 'op': {'id': 'x', 't': 990}, 'pickup': True}):
            self.assertEqual((o['pending'], o['ret'], o['op_left']), ('yield', None, True))  # 10 s: the worker is starting - no tick
        live = (4242, 'lua /usr/lib/homensai-ov/lua/ov_main.lua --conf /etc/homensai-ov --ram /var/run/homensai-ov restore-bg x')
        for o in self.both({'now': 1000, 'op': {'id': 'x', 't': 900, 'pid': 4242}, 'pickup': True}, [live]):
            self.assertEqual((o['pending'], o['ret'], o['op_left']), ('yield', None, True))  # the worker runs the return

    def test_nobody_runs_it_the_daemon_does(self):
        other = (4242, 'dnsmasq -C /var/etc/dnsmasq.conf restore')
        for procs, op in (((), {'id': 'x', 't': 960}), ((other,), {'id': 'x', 't': 900, 'pid': 4242}), ((), {'id': 'x', 't': 900, 'pid': 7})):
            for o in self.both({'now': 1000, 'op': op, 'pickup': True}, procs):
                self.assertEqual(o['pending'], 'pickup')
                self.assertEqual(o['ret'], C('OWN-RESTORED'))
                self.assertEqual((o['op_left'], o['restore']), (False, C('OWN-RESTORED')))
                self.assertEqual(o['said'][:2], [C('OWN-RESTORE-STARTED'), C('OWN-RESTORED')])

    def test_a_failed_pickup_never_kills_the_daemon(self):
        # Nano fix103 X1: cmd_restore_bg re-raises after status.restore = 033; the daemon's branch says it and goes on
        for o in self.both({'now': 1000, 'op': {'id': 'x', 't': 900}, 'pickup': True, 'daemon': True, 'boom': True}):
            self.assertEqual(o['ret'], C('OWN-STATE-UNKNOWN'))
            self.assertEqual((o['op_left'], o['restore']), (False, C('OWN-STATE-UNKNOWN')))
            self.assertEqual(o['said'], [C('OWN-RESTORE-STARTED'), C('OWN-STATE-UNKNOWN')])
            self.assertIn('action=restore_pickup', o['lines'][-1])
        for o in self.both({'now': 1000, 'op': {'id': 'x', 't': 900}, 'pickup': True, 'daemon': True}):
            self.assertEqual((o['ret'], o['op_left'], o['restore']), (C('OWN-RESTORED'), False, C('OWN-RESTORED')))

    def test_the_daemon_loop_yields_and_picks_up(self):
        src = (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        loop = src.split('    def cmd_daemon(self):', 1)[1].split('\n    def ', 1)[0]
        self.assertIn("pend = self.restore_pending() if m == 'on' else None", loop)
        self.assertIn("self.daemon_pickup()", loop)
        self.assertIn("elif m == 'on' and pend is None and self.lock(wait=5):", loop)
        lsrc = (LIBLUA / 'ov_main.lua').read_text(encoding='utf-8')
        self.assertIn("if m=='on' then pend=self:restore_pending() end", lsrc)
        self.assertIn("elseif m=='on' and pend==nil and self:lock(5) then", lsrc)


# ---- a12-103: the watch of GL's LAN clients after the return (stand -101 hold cut: mode off at 132 s, the LAN's client later, LAN at 361 s) --
B_LAN = {'schema': 1, 'lan': ['ovpnclient3', 'wgclient2'], 'rules_via': {'@rule[4]': 'ovpnclient3', '@rule[3]': 'wgclient2'}}


def hold_answer(argv, case):
    """The stub answer of one confirmation check (ov_plan.gl_hold_cmd of one client): case['gl'] = {client: 'up' | miss word}."""
    for d, v in sorted((case.get('gl') or {}).items()):
        if ('for i in %s;' % d) in argv[2]:
            return 'ready=%s miss=' % d if v == 'up' else 'ready=- miss=%s:%s' % (d, v)
    return 'ready=- miss='


def run_watch_py(case):
    out = {'lines': [], 'runs': []}
    app = ov_main.App(case['conf'], case['ram'], out=lambda line: out['lines'].append(line))
    app.root = case['root']
    app.ctx.clock = lambda: case['now']
    app.ctx.wall = lambda: 1795900000
    app.mode = lambda: case.get('mode', 'off')
    if 'secs' in case:
        app.settings['gl_lan_watch'] = case['secs']

    def run(argv, stdin=None, timeout=None, max_out=None):
        if argv[:2] == ['sh', '-s']:
            out['runs'].append(stdin)
            return 0, 'raise=1 fail=0', ''
        return 0, hold_answer(argv, case), ''
    app.ctx.run = run
    if case.get('raise_rec') is not None:
        ov_exec_write(app.r(app.RAISE_FILE), case['raise_rec'])
    if case.get('watch') is not None:
        ov_exec_write(app.r(app.LAN_WATCH_FILE), case['watch'])
    if case['op'] == 'start':
        out['ret'] = app.lan_watch_start(case['b'], 'hold-end')
    else:
        out['ret'] = app.lan_watch_round(case['wid'])
    out['file'] = ov_main.ov_exec.read_json(app.r(app.LAN_WATCH_FILE))
    sp = os.path.join(case['root'], 'spawned-lanwatch.json')
    out['spawned'] = ov_main.ov_exec.read_json(sp) if os.path.exists(sp) else None
    out['said'] = [line.split()[0] for line in out['lines'] if line.strip()]
    return out


class LanWatch(Twin):
    def test_the_enabled_raise_text(self):
        t = self.call('ov_plan.gl_raise_text', ['ovpnclient3', 'bad name'], True)
        self.assertTrue(t.startswith('devs="ovpnclient3"\n'))
        self.assertIn('[ "$(uci -q get "network.$d.disabled")" != 1 ] || continue\n', t)
        self.assertEqual(self.call('ov_plan.gl_raise_text', ['ovpnclient3']), ov_plan.gl_raise_text(['ovpnclient3']))
        self.assertNotIn('.disabled', ov_plan.gl_raise_text(['ovpnclient3']))  # the hold's raise is unchanged

    def both(self, case):
        outs = []
        for run in ([run_watch_py] + ([run_lua] if LUA else [])):
            d = tempfile.mkdtemp()
            try:
                conf, ram = lab(d)
                root = os.path.join(d, 'root')
                os.makedirs(root)
                outs.append(run(dict(case, conf=conf, ram=ram, root=root, kind='lanwatch')))
            finally:
                shutil.rmtree(d)
        for o in outs:
            for k in ('runs', 'said', 'lines'):
                if o.get(k) == {}:
                    o[k] = []
            for k in ('file', 'spawned'):
                o.setdefault(k, None)
            if isinstance(o['file'], dict):
                o['file'].pop('id', None)
                if o['file'].get('rec') == {}:
                    o['file']['rec'] = None
        if len(outs) > 1:
            for k in ('runs', 'said', 'file'):
                self.assertEqual(json.loads(json.dumps(outs[1][k])), json.loads(json.dumps(outs[0][k])), 'Lua twin differs: ' + k)
            self.assertEqual(outs[1]['ret'] is None, outs[0]['ret'] is None)
        return outs

    def test_start_after_the_hold(self):
        rec = {'t0': 800, 'at': 900, 'n': 1, 'prog': {'ovpnclient3': {'r': 1, 't': 820}}}
        for o in self.both({'op': 'start', 'now': 1000, 'b': B_LAN, 'raise_rec': rec}):
            self.assertIsNotNone(o['ret'])
            self.assertEqual(o['file'], {'devs': ['ovpnclient3', 'wgclient2'], 't0': 1000, 'until': 1300, 'by': 'hold-end', 'rec': rec})
            self.assertEqual(o['spawned'][-2], 'gl-lan-watch')
        for case in ({'op': 'start', 'now': 1000, 'b': B_LAN, 'secs': 0}, {'op': 'start', 'now': 1000, 'b': B_LAN, 'mode': 'on'},
                     {'op': 'start', 'now': 1000, 'b': {'schema': 1}}, {'op': 'start', 'now': 1000, 'b': None}):
            for o in self.both(case):
                self.assertEqual((o['ret'], o['file'], o['spawned']), (None, None, None))

    def watch(self, **k):
        w = {'id': 'w1', 'devs': ['ovpnclient3', 'wgclient2'], 't0': 1000, 'until': 1300, 'by': 'hold-end',
             'rec': {'t0': 800, 'at': 900, 'n': 1, 'prog': {}}}
        w.update(k)
        return w

    def test_a_client_still_down_gets_the_gentle_raise(self):
        # the hold's record goes on: ovpnclient3 stuck at «table» since 850 (no progress for 180 s), the last raise at 900
        w = self.watch(rec={'t0': 800, 'at': 900, 'n': 1, 'prog': {'ovpnclient3': {'r': 1, 't': 850}}})
        for o in self.both({'op': 'round', 'wid': 'w1', 'now': 1030, 'watch': w, 'gl': {'ovpnclient3': 'table', 'wgclient2': 'up'}}):
            self.assertEqual(o['ret'], 'wait')
            self.assertEqual(o['runs'], [ov_plan.gl_raise_text(['ovpnclient3'], enabled=True)])
            self.assertEqual(o['said'], [C('OWN-GL-LAN-RAISE')])
            self.assertIn('rc=0', o['lines'][0])
            self.assertEqual(o['file']['devs'], ['ovpnclient3'])
            self.assertEqual((o['file']['rec']['n'], o['file']['rec']['at']), (2, 1030))

    def test_a_client_that_makes_progress_is_never_reset(self):
        w = self.watch(rec={'t0': 800, 'at': 900, 'n': 1, 'prog': {'ovpnclient3': {'r': 3, 't': 990}}})
        for o in self.both({'op': 'round', 'wid': 'w1', 'now': 1030, 'watch': w, 'gl': {'ovpnclient3': 'forward', 'wgclient2': 'up'}}):
            self.assertEqual((o['ret'], o['runs'], o['said']), ('wait', [], []))
            self.assertEqual(o['file']['rec']['prog']['ovpnclient3'], {'r': 4, 't': 1030})
        # a plain interrupted return (no hold record): the first raise only GL_RAISE_FIRST s after the watch began
        for o in self.both({'op': 'round', 'wid': 'w1', 'now': 1030, 'watch': self.watch(rec=None), 'gl': {'ovpnclient3': 'table'}}):
            self.assertEqual((o['ret'], o['runs']), ('wait', []))

    def test_all_up_ends_early_and_the_time_limit(self):
        for o in self.both({'op': 'round', 'wid': 'w1', 'now': 1030, 'watch': self.watch(), 'gl': {'ovpnclient3': 'up', 'wgclient2': 'up'}}):
            self.assertEqual((o['ret'], o['file'], o['runs']), ('end', None, []))
            self.assertEqual(o['said'], [C('OWN-GL-LAN-RAISE')])
            self.assertIn('end=up', o['lines'][0])
        for o in self.both({'op': 'round', 'wid': 'w1', 'now': 1300, 'watch': self.watch(), 'gl': {'ovpnclient3': 'probe', 'wgclient2': 'up'}}):
            self.assertEqual((o['ret'], o['file'], o['runs']), ('end', None, []))
            self.assertIn('end=left', o['lines'][0])
            self.assertIn('left=ovpnclient3', o['lines'][0])

    def test_an_enable_or_a_newer_watch_ends_it(self):
        for o in self.both({'op': 'round', 'wid': 'w1', 'now': 1030, 'watch': self.watch(), 'mode': 'on', 'gl': {'ovpnclient3': 'table'}}):
            self.assertEqual((o['ret'], o['file'], o['runs'], o['said']), ('end', None, [], []))
        for o in self.both({'op': 'round', 'wid': 'w0', 'now': 1030, 'watch': self.watch(), 'gl': {'ovpnclient3': 'table'}}):
            self.assertEqual((o['ret'], o['runs'], o['said']), ('end', [], []))
            self.assertIsNotNone(o['file'])  # the newer watch's file stays

    def test_the_rule_and_the_setting(self):
        self.assertEqual((S_.val('gl_lan_watch'), ov_main.SETTINGS['gl_lan_watch'], ov_main.MAX_SETTING['gl_lan_watch']), (300, 300, 1800))
        self.assertEqual(ov_main.stops_now(dict(ov_main.SETTINGS))['gl_lan_watch'], 300)
        self.assertEqual(ov_codes.CODES['VPN-OWN-377']['key'], 'OWN-GL-LAN-RAISE')


# ---- a12-103: an AUTH_FAILED right after a boot that interrupted our own OpenVPN session (stand -102 trans102 S1) ---------------------------
import ov_ovpn  # noqa: E402
import ov_ovrun as R  # noqa: E402
AUTH = ['auth', {'code': C('OWN-OVPN-AUTH-FAILED'), 'auth': True}]
LINGER = {'linger': {'at': 30, 'used': False}}


class SessionLinger(Twin):
    def test_the_first_refusal_in_the_window_is_the_old_session(self):
        st, pol = self.call('ov_ovpn.auth_failed', dict(LINGER, last=118), 'h1', 123, None, None)
        self.assertEqual((pol['code'], pol['linger'], pol['retry_at'], pol['n']), (C('OWN-OVPN-SESSION-LINGER'), True, 238, 0))
        self.assertEqual(st['linger'], {'at': 30, 'used': True})
        self.assertIsNone(st['account']['until'])  # no account pause
        self.assertEqual(st['soft'], {})  # the host is not held, not tried: the same host again
        st2, pol2 = self.call('ov_ovpn.auth_failed', st, 'h1', 245, None, None)  # the second refusal = the normal pause
        self.assertEqual((pol2['code'], pol2['retry_at']), (C('OWN-OVPN-AUTH-PAUSE'), 545))
        _s, pol3 = self.call('ov_ovpn.auth_failed', LINGER, 'h1', 30 + 600, None, None)  # outside ovpn_session_linger
        self.assertEqual(pol3['code'], C('OWN-OVPN-AUTH-PAUSE'))
        _s, pol4 = self.call('ov_ovpn.auth_failed', LINGER, 'h1', 123, {'linger': 0}, None)  # the rule at 0 = off
        self.assertEqual(pol4['code'], C('OWN-OVPN-AUTH-PAUSE'))
        _s, pol5 = self.call('ov_ovpn.auth_failed', {}, 'h1', 123, None, None)  # no interrupted session: as before
        self.assertEqual(pol5['code'], C('OWN-OVPN-AUTH-PAUSE'))

    def test_the_rule(self):
        self.assertEqual((S_.val('ovpn_session_linger'), ov_ovpn.CFG['linger']), (600, 600))
        self.assertEqual(ov_codes.CODES['VPN-OWN-378']['key'], 'OWN-OVPN-SESSION-LINGER')


import test_ov_logins as TL  # noqa: E402
LSCENS = {
    # the first refusal after the boot: the same host again, after the login gap (no 300-s pause), then it logs in
    'linger-retry': {'n': 3, 'script': {'wait': [AUTH, TL.UP], 'probe': [True, True]},
                     'ops': [['st', LINGER], ['connect', 0, 123], ['switch', 130], ['switch', 243]]},
    # the retry refused too: the normal account pause (the walk waits for it)
    'linger-twice': {'n': 3, 'script': {'wait': [AUTH, AUTH], 'probe': [True]},
                     'ops': [['st', LINGER], ['connect', 0, 123], ['switch', 244], ['switch', 300]]},
}


def lrun_py(sc):
    io = R.FakeIO(copy.deepcopy(sc['script']))
    logs = []
    t = R.Tunnel(TL.entry(sc['n']), TL.TABLE, None, TL.RUN, TL.TARGET, log=lambda c, f: logs.append([c, f]), io=io)
    out = []
    for op in sc['ops']:
        if op[0] == 'st':
            t.st = copy.deepcopy(op[1])
            out.append(None)
        elif op[0] == 'connect':
            out.append(t.connect(op[1], op[2]))
        else:
            out.append(t.switch(op[1]))
    return {'out': out, 'trace': io.trace, 'logs': logs, 'again': t.again}


def lrun_lua():
    case = {'scens': LSCENS, 'entries': {'3': TL.entry(3)}, 'run': TL.RUN, 'table': TL.TABLE, 'target': TL.TARGET, 'stand': TL.STAND,
            'adopt_in': TL.ADOPT_IN, 'entry3': TL.entry(3), 'entry1': TL.entry(1), 'entry2': TL.entry(2), 'events': TL.EVENTS,
            'lines': TL.LINES, 'marks': TL.MARKS, 'end_cases': TL.END_CASES}
    r = subprocess.run([LUA, str(HERE / 'ov_driver_logins.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', timeout=120)
    if r.returncode != 0 or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-2000:]))
    return json.loads(r.stdout.strip().splitlines()[-1])['scens']


class SessionLingerWalk(unittest.TestCase):
    def test_the_same_host_after_the_gap(self):
        o = lrun_py(LSCENS['linger-retry'])
        starts = [x for x in o['trace'] if x[0] == 'start']
        self.assertEqual([x[2] for x in starts], [0, 0])  # the same host (index 0) twice
        self.assertEqual(o['out'][1]['code'], C('OWN-OVPN-SESSION-LINGER'))
        self.assertTrue(o['out'][2]['wait'])  # 130: the login gap of the account (120 s from 123) holds the retry
        self.assertEqual((o['out'][2]['code'], o['out'][2]['retry_at']), (C('OWN-OVPN-LOGIN-GAP'), 243))
        self.assertEqual((o['out'][3]['ok'], o['out'][3]['idx']), (True, 0))  # 243: logged in on the same host
        tries = [f for c, f in o['logs'] if c == C('OWN-OVPN-HOST-TRY')]
        self.assertEqual([(f['n'], f['ok']) for f in tries], [(1, False), (2, True)])

    def test_a_second_refusal_is_the_normal_pause(self):
        o = lrun_py(LSCENS['linger-twice'])
        self.assertEqual(o['out'][2]['code'], C('OWN-OVPN-AUTH-PAUSE'))  # 244: the same host refused again
        self.assertIsNone(o['again'])
        self.assertIs(o['out'][3]['ok'], False)  # every host waits for the account's pause (no host left now)
        self.assertEqual(len([x for x in o['trace'] if x[0] == 'start']), 2)  # 300: no third login under the pause

    @unittest.skipUnless(LUA, 'lua5.1')
    def test_the_lua_twin_walks_the_same(self):
        lua = lrun_lua()
        for name, sc in LSCENS.items():
            py = lrun_py(sc)
            lu = lua[name]
            self.assertEqual([x for x in lu['trace'] if x[0] == 'start'], [x for x in py['trace'] if x[0] == 'start'], name)
            self.assertEqual([(r or {}).get('code') if isinstance(r, dict) else None for r in lu['out']],
                             [(r or {}).get('code') if isinstance(r, dict) else None for r in py['out']], name)
            self.assertEqual([c for c, _f in lu['logs']], [c for c, _f in py['logs']], name)


# the App level: the flash mark of our sessions, the linger record of the next boot, the one retry shared by the account
def run_linger_py(case):
    out = {'lines': []}
    app = ov_main.App(case['conf'], case['ram'], out=lambda line: out['lines'].append(line))
    app.ctx.clock = lambda: case['now']
    app.ctx.boot_id = lambda: case['boot']
    if case.get('live') is not None:
        ov_exec_write(app.p('ovpn-live.json'), case['live'])
    if case.get('ram_linger') is not None:
        ov_exec_write(app.r('ovpn-linger.json'), case['ram_linger'])
    out['linger'] = app.linger_boot()
    out['live'] = ov_main.ov_exec.read_json(app.p('ovpn-live.json'))
    t = type('T', (), {})()
    t.st = {}
    app._ovlogins_in(t, case['now'])
    out['st_linger'] = t.st.get('linger')
    if case.get('spend'):
        t.st, _pol = ov_ovpn.auth_failed(t.st, 'h1', case['now'], None, None)
        app._ovlogins_out(t, case['now'])
    out['ram'] = ov_main.ov_exec.read_json(app.r('ovpn-linger.json'))
    out['wrote'] = app.ovlive_write(['10.8.0.1'])
    out['wrote_again'] = app.ovlive_write(['10.8.0.1'])
    out['live_after'] = ov_main.ov_exec.read_json(app.p('ovpn-live.json'))
    return out


class SessionLingerApp(unittest.TestCase):
    def both(self, case):
        outs = []
        for run in ([run_linger_py] + ([run_lua] if LUA else [])):
            d = tempfile.mkdtemp()
            try:
                conf, ram = lab(d)
                outs.append(run(dict(case, conf=conf, ram=ram, kind='linger')))
            finally:
                shutil.rmtree(d)
        for o in outs:
            for k in ('linger', 'st_linger', 'ram', 'live', 'live_after'):
                o.setdefault(k, None)
                if isinstance(o[k], dict) and o[k].get('hosts') == {}:
                    o[k]['hosts'] = []
        if len(outs) > 1:
            for k in ('linger', 'st_linger', 'ram', 'live', 'wrote', 'wrote_again', 'live_after'):
                self.assertEqual(json.loads(json.dumps(outs[1][k])), json.loads(json.dumps(outs[0][k])), 'Lua twin differs: ' + k)
        return outs

    def test_a_boot_after_our_session(self):
        for o in self.both({'now': 25, 'boot': 'b2', 'live': {'boot': 'b1', 'hosts': ['10.8.0.1']}}):
            self.assertEqual(o['linger'], {'at': 25, 'used': False})
            self.assertEqual(o['live'], {'boot': 'b2', 'hosts': []})  # the mark starts empty for this boot
            self.assertEqual(o['st_linger'], {'at': 25, 'used': False})
            self.assertEqual((o['wrote'], o['wrote_again']), (True, False))
            self.assertEqual(o['live_after'], {'boot': 'b2', 'hosts': ['10.8.0.1']})

    def test_the_retry_is_spent_for_the_account(self):
        for o in self.both({'now': 123, 'boot': 'b2', 'live': {'boot': 'b1', 'hosts': ['10.8.0.1']}, 'spend': True}):
            self.assertEqual(o['ram'], {'at': 123, 'used': True})

    def test_no_session_or_a_clean_stop_or_the_same_boot(self):
        for live in ({'boot': 'b1', 'hosts': []}, None):
            for o in self.both({'now': 25, 'boot': 'b2', 'live': live}):
                self.assertEqual((o['linger'], o['st_linger']), (None, None))
        # a daemon restart in the same boot: the RAM record of this boot
        for o in self.both({'now': 300, 'boot': 'b2', 'live': {'boot': 'b2', 'hosts': ['10.8.0.1']}, 'ram_linger': {'at': 25, 'used': True}}):
            self.assertEqual((o['linger'], o['st_linger']), ({'at': 25, 'used': True}, {'at': 25, 'used': True}))


if __name__ == '__main__':
    unittest.main()
