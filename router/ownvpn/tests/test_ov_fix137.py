# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a13-137 review fixes 13.12.2026 (private/fix-a1270/FIX-LIST-137-20261213.ru.md, F1..F16): one reproduction per finding, every
pure call replayed on the Lua twin (test_ov_srv.Twin: the Python result is the reference, tearDown runs the same calls in Lua 5.1).
  F1  a broken table (the forward chain lost its hook) is never «the text we wrote»: the plan rewrites it in one atomic nft -f
      (add + delete + the whole text) and the guard confirms the repair by the next kernel read
  F2  a carrier through which no site opens dies by the map whatever its RX (none / traffic / an OpenVPN device without a WireGuard
      window); «no address» never counts; data arriving asks one failure more
  F8  «DEAD_N in a row» is in a row: an inconclusive check between two failures breaks it
  F4  the map's fresh «yes» moves the LAN onto a member kept alive by its traffic (ICMP blocked: passive)
  F3  every tier move of the provider reserve (a lane to the reserve, its way home by steady answers, the owner's choice) takes the same
      fresh-answer criterion: a ping window alone never moves the LAN
  F5  the owner's «switch here» moves the LAN at once only onto a member with a fresh «yes» of the map (ready.json); otherwise the daemon
      takes the command (the walk over its servers, or its WAIT form) and moves as soon as the map says «yes»
  F7  a «yes» counts for a move at most 120 s (the setting's bound, the controller, the RPC side)
  F6  after the return to GL the page never gets the daemon's last «on»: the mode off without a daemon = a state built now (whatever
      file is left), the retiring daemon removes its core state, a daemon state without the daemon is never fresh (any mode)
  F9  the request id: its check and claim are ONE step under a short inter-process lock - N parallel calls with one rid: exactly one
      runs; N parallel answers of different rids: none lost
  F10 the lane's move onto a fresh «yes» never takes a member the owner takes away and says the walk end (VPN-OWN-159, online) before
      its 034; Nano D7: the walk record of a removed lane goes
  F11 the move onto a fresh «yes» with the bridge off has its own code VPN-OWN-712 (not the bridge 175): the journal step, the
      transition stopwatch (bridge-start), the headline and the Telegram step read it like the bridge start
  F14 the page reads an OpenVPN probe by the controller's endpoint (ov_ovprof.probe_ep: no port = 1194, no protocol = udp): a host row
      without port / protocol is never «alive» by a probe of 443/tcp the controller does not count
  F15 the state is published every TICK_S s, or at once (MIN_GAP apart) when the loop's change signature moved - never the heavy build every
      ~3 s of a quiet loop
  F16 Nano lows: D6 a failed readiness map never strips a held OpenVPN member of stamp's form; D9 the state reuses the tick's kernel read
      only for the same model (D4 / D5 / D10 by design or by F4 - see status-137/fixes.md; D7 in F10, D8 in F6)"""
import copy
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_ctl  # noqa: E402
import ov_kernel  # noqa: E402
import ov_main  # noqa: E402
import ov_online  # noqa: E402
import ov_plan  # noqa: E402
import test_ov_hold as H  # noqa: E402
import test_ov_online137 as O  # noqa: E402
import test_ov_prov111 as PV  # noqa: E402
import test_ov_routing137 as R  # noqa: E402
import test_ov_ui94 as U  # noqa: E402
from test_ov_srv import Twin  # noqa: E402

HOOKS = {'forward': 'type filter hook forward priority -5; policy accept;',
         'prerouting': 'type filter hook prerouting priority -150; policy accept;',
         'postrouting': 'type nat hook postrouting priority srcnat; policy accept;',
         'dstnat': 'type nat hook prerouting priority dstnat; policy accept;',
         'output': 'type route hook output priority mangle; policy accept;',
         'outfilter': 'type filter hook postrouting priority filter; policy accept;',
         'raw': 'type filter hook prerouting priority raw; policy accept;', 'input': 'type filter hook input priority filter; policy accept;'}


def listing(text, drop_hook=None):
    """our nft text -> the plain `nft list table` form; drop_hook = a chain printed WITHOUT its hook line (a plain chain)"""
    chains, order, sets = {}, [], []
    for line in text.split('\n'):
        if line.startswith('add set inet homensai_ov '):
            sets.append(line.split()[4])
        if line.startswith('add chain inet homensai_ov '):
            ch = line.split()[4]
            if ch not in chains:
                chains[ch] = []
                order.append(ch)
        if line.startswith('add rule inet homensai_ov '):
            ch, _, rest = line[len('add rule inet homensai_ov '):].partition(' ')
            chains[ch].append(re.sub(r'counter', 'counter packets 0 bytes 0', rest))
    out = ['table inet homensai_ov {']
    for x in sets:
        out += ['\tset %s {' % x, '\t\ttype ipv4_addr', '\t}', '']
    for ch in order:
        head = [] if ch == drop_hook else ['\t\t' + HOOKS.get(ch, 'type filter hook input priority 0; policy accept;')]
        out += ['\tchain %s {' % ch] + head + ['\t\t' + r for r in chains[ch]] + ['\t}']
    return '\n'.join(out + ['}', ''])


def f1_raw(drop_hook=None):
    d = R.desired()
    text = ov_plan.build(d, None)['texts']['nft:final']
    raw = dict(R.RAW_BASE, rules=json.dumps(R.rules_json(d['rules'])), nft=listing(text, drop_hook))
    return d, text, raw


class F1BrokenTable(Twin):
    def test_the_whole_table_is_recognised(self):
        _d, text, raw = f1_raw()
        o = self.call('ov_kernel.observe', raw, R.model(), {}, {'nft_texts': [text]})['observed']
        self.assertEqual(o['nft'], text)
        self.assertNotIn('nft_broken', o)

    def test_no_hook_is_rewritten_atomically(self):
        d, text, raw = f1_raw('forward')
        self.assertIs(ov_kernel.nft_guard(raw['nft']), False)
        o = self.call('ov_kernel.observe', raw, R.model(), {}, {'nft_texts': [text]})['observed']
        self.assertIs(o['nft_broken'], True)
        self.assertIsNone(o.get('nft'))  # the metadata matched our text: before F1 this was «our text, nothing to write»
        for fc in (False, True):
            p = self.call('ov_plan.build', d, o, fc)
            ks = [s for s in p['steps'] if s['phase'] == 'killswitch']
            self.assertEqual(ks[0]['argv'], ['nft', '-f', '/dev/stdin'])
            self.assertEqual(ks[0]['stdin'], 'nft:rearm')
            self.assertTrue(p['texts']['nft:rearm'].startswith('add table inet homensai_ov\ndelete table inet homensai_ov\nadd table '))
            self.assertEqual(p['texts']['nft:rearm'].split('\n', 2)[2], p['texts']['nft:union'])
            self.assertEqual(ks[0].get('undo') is not None, not fc)  # fail closed: never a rollback that removes the table
        # a whole table: no rearm, the usual path
        _d, _t, good = f1_raw()
        o = ov_kernel.observe(good, R.model(), {}, {'nft_texts': [text]})['observed']
        self.assertNotIn('nft:rearm', self.call('ov_plan.build', d, o, False)['texts'])


    def test_the_guard_confirms_by_the_next_read(self):
        with tempfile.TemporaryDirectory() as dd:
            case = R.tick_case(dd)
            good = case['ticks'][0]['kernel'][0]['observed']
            broken = dict(good, nft_broken=True)
            case['ticks'] = [{'kernel': [{'observed': broken}, {'observed': good}]},  # repaired: said once (repair)
                             {'kernel': [{'observed': broken}, {'observed': broken}]}]  # still broken after the repair: said again, ok false
            py = R.py_tick(case)
            ks = 'say:' + R.C('OWN-BOOT-KILLSWITCH')
            self.assertEqual([t['ev'] for t in py], [['kernel', ks, 'killswitch', 'converge:repair', 'kernel'],
                                                     ['kernel', ks, 'killswitch', 'converge:repair', 'kernel', 'rearm!', 'kernel', ks]])  # R11: rebuilt
            if R.LUA:
                with tempfile.TemporaryDirectory() as d2:
                    case2 = R.tick_case(d2)
                    case2['ticks'] = case['ticks']
                    case2['conf'], case2['ram'] = os.path.join(d2, 'conf'), os.path.join(d2, 'ram')
                    self.assertEqual(R.norm(R.run_lua(dict(case2, op='tick'))), R.norm(py))


class R2ForeignRoute(unittest.TestCase):
    """a13-137 R2-1 (Codex 6.3 re-review №1, CRITICAL): a foreign route in a module table (more specific than our blackhole) is removed
    by the tick guard itself, the kernel read again (VPN-OWN-713 once per change), and a broken nft table is rewritten without the plan
    (killswitch_rearm) when converge did not repair it."""
    FR = [{'table': 5201, 'dst': '203.0.113.0/24', 'dev': 'eth0'}]
    DEL = 'run:ip route del 203.0.113.0/24 dev eth0 table 5201'

    def test_argv(self):
        a = ov_main.App.route_foreign_argv
        self.assertEqual(a(self.FR[0]), ['ip', 'route', 'del', '203.0.113.0/24', 'dev', 'eth0', 'table', '5201'])
        self.assertEqual(a({'table': 5202, 'dst': '10.0.0.0/8', 'dev': 'unreachable'}),
                         ['ip', 'route', 'del', 'unreachable', '10.0.0.0/8', 'table', '5202'])
        self.assertIsNone(a({'table': 5201, 'dst': 'default', 'dev': 'blackhole'}))  # never our blackhole default
        self.assertIsNone(a({'table': 5201, 'dst': '1.2.3.4; reboot', 'dev': 'eth0'}))
        self.assertIsNone(a({'table': 5201, 'dst': '1.2.3.4', 'dev': 'a' * 16}))
        self.assertIsNone(a({'table': '5201', 'dst': '1.2.3.4', 'dev': 'eth0'}))

    def test_tick(self):
        with tempfile.TemporaryDirectory() as dd:
            case = R.tick_case(dd)
            good = case['ticks'][0]['kernel'][0]['observed']
            broken = dict(good, nft_broken=True)
            fr = self.FR
            case['ticks'] = [
                {'kernel': [{'observed': good, 'foreign_routes': fr}, {'observed': good}]},          # removed: said once, ok
                {'kernel': [{'observed': good, 'foreign_routes': fr}, {'observed': good}]},          # the same again: removed, not said
                {'kernel': [{'observed': broken, 'foreign_routes': fr}, {'observed': broken, 'foreign_routes': fr},
                            {'observed': broken, 'foreign_routes': fr}, {'observed': good}]},       # stays + broken: rearm repairs
                {'kernel': [{'observed': broken, 'foreign_routes': fr}, {'observed': None}]}]   # R3-1: the re-read fails: rearm at once
            py = R.py_tick(case)
            r713, ks = 'say:' + R.C('OWN-ROUTE-FOREIGN-REMOVED'), 'say:' + R.C('OWN-BOOT-KILLSWITCH')
            self.assertEqual(py[0]['ev'], ['kernel', self.DEL, 'kernel', r713])
            self.assertEqual(py[1]['ev'], ['kernel', self.DEL, 'kernel'])
            self.assertEqual(py[2]['ev'][:4], ['kernel', self.DEL, 'kernel', r713])
            self.assertIn('rearm!', py[2]['ev'])  # R11: the broken table rebuilt
            self.assertEqual(py[2]['ev'][-2:], ['rearm!', 'kernel'])  # repaired by the rearm: no «ok false»
            self.assertEqual(py[3]['ev'][-2:], [ks, 'rearm!'])  # R3-1 (Codex 6.3 r3 №1): a known broken table is never left for later
            if R.LUA:
                with tempfile.TemporaryDirectory() as d2:
                    case2 = R.tick_case(d2)
                    case2['ticks'] = case['ticks']
                    case2['conf'], case2['ram'] = os.path.join(d2, 'conf'), os.path.join(d2, 'ram')
                    self.assertEqual(R.norm(R.run_lua(dict(case2, op='tick'))), R.norm(py))


NET6 = {'ok': 0, 'net': 6, 'asked': 6}
STUB = {'ok': 0, 'net': 0, 'asked': 6}  # every site answered a stub / a broken reply
NOADDR = {'ok': 0, 'net': 0, 'asked': 6, 'dns': 6}
PART = {'ok': 1, 'net': 5, 'asked': 6}


def seq(key, checks):
    """checks [(sites, rx10)] on one tunnel, one per 10 s -> ops: note + dead after each, then a stamp of a pinging probe"""
    ops = []
    for i, ck in enumerate(checks):
        sites, rx = ck[0], ck[1]
        kind = ck[2] if len(ck) > 2 else 'full'  # R2-8: a light check in the row
        ops += [['note', key, key, 's', 'i', kind, sites, rx, 10 * i], ['dead', key, 'i']]
    return ops + [['stamp', {key: {'ok': True, 'passive': True}}, {key: 'i'}, 10 * len(checks)]]


F2_CASES = [('rx-none', [(NET6, None)] * 2, [False, True]), ('rx-traffic', [(NET6, 5000)] * 3, [False, False, True]),
            ('stub', [(STUB, 0)] * 2, [False, True]), ('stub-none', [(STUB, None)] * 2, [False, True]),
            ('no-address', [(NOADDR, None)] * 4, [False] * 4),
            ('f8-unsure-between', [(NET6, 0), (PART, None), (NET6, 0)], [False, False, False]),
            ('f8-then-two', [(NET6, 0), (PART, None), (NET6, 0), (NET6, 0)], [False, False, False, True]),
            # R2-8 (Codex 6.3 re-review №8): a light miss between two full failures breaks the row too
            ('r2-8-light-between', [(NET6, 0), ({'ok': 0, 'net': 1, 'asked': 1}, None, 'light'), (NET6, 0)], [False, False, False])]


class F2F8Map(unittest.TestCase):
    def ops(self):
        out = []
        for name, checks, _want in F2_CASES:
            out += seq(name, checks)
        return out

    def test_python(self):
        r = O.run_py_ops(self.ops())
        i = 0
        for name, checks, want in F2_CASES:
            got = [r[i + 2 * k + 1] for k in range(len(checks))]
            self.assertEqual(got, want, name)
            st = r[i + 2 * len(checks)][name]
            if want[-1]:
                self.assertEqual((st['ok'], st.get('judged')), (False, 'dead-active'), name)
                self.assertNotIn('passive', st)
            else:
                self.assertIs(st['ok'], True, name)
            i += 2 * len(checks) + 1

    @unittest.skipUnless(O.LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        self.assertEqual(O.norm(O.run_py_ops(self.ops())), O.norm(O.run_lua({'op': 'pure', 'ops': self.ops()})))

    def test_openvpn_carrier_dies_through_the_daemon(self):
        """P1 / C2: the OpenVPN carrier v1 (no WireGuard RX window ever) pings, but no site opens through ovo1: dead-active after 2"""
        base = {'ovdevs': {'v1': 'ovo1'}, 'carriers': ['v1'],
                'probes': {'t1': {'ok': True, 'gen': 0}, 't2': {'ok': True, 'gen': 0}, 'v1': {'ok': True}}}
        steps = [O.step(0, **base), O.step(1, write=[{'tid': 'v1', 'text': O.ALL_NET}], **base), O.step(6, **base),
                 O.step(7, write=[{'tid': 'v1', 'text': O.ALL_NET}], **base), O.step(8, **base)]
        d = O.Daemon('both')
        rows, _d = d.both(steps)
        d.doCleanups()
        self.assertEqual(rows[1]['probes']['v1'], [True, False, None])  # 1 of 2
        self.assertEqual(rows[3]['probes']['v1'], [False, False, 'dead-active'])  # 2 of 2: the ping no longer keeps the LAN there
        self.assertIn(['v1', 'no', 'sites-none', 'full'], rows[3]['map'])


NOW = 1000
PROD = dict({k: ov_main.SETTINGS[k] for k in ov_main.CTL_KEYS}, bridge='on')


class F4PassiveReady(Twin):
    def test_passive_reserve_with_a_fresh_yes_carries(self):
        # R2-3 (Codex 6.3 re-review №3): without nocap (a reserve, not a carrier) and with its passive clock long past passive_max
        for bridge, strict, nocap in ((b, s, n) for b in ('on', 'off') for s in (0, 1) for n in (True, False)):
            m = H.model()
            m['channels'][0]['active'] = 't1'
            st = {'fails': {'t1': 3, 'v1': 0}, 'stats': {'v1': {'ring': '1' * 20, 'rtt': 20, 'ok_since': NOW - 900}}, 'pas': {'v1': NOW - 3600}}
            probes = {'t1': {'ok': False, 'ready': False}, 'v1': {'ok': True, 'passive': True, 'ready': 1.0}}
            if nocap:
                probes['v1']['nocap'] = True
            cfg = dict(PROD, bridge=bridge, online_strict=strict, return_primary='never')
            act = self.call('ov_ctl.decide', m, st, probes, NOW, cfg, True, {'ovpn_next': {'v1': True}, 'sessions': 3})[0]
            if strict == 0 or bridge == 'on':
                self.assertEqual((act.get('do'), act.get('tunnel')), ('switch', 'v1'), (bridge, strict, act))
        self.assertTrue(ov_ctl._fresh_answer({'v1': {'ok': True, 'passive': True, 'ready': 0.0}}, 'v1'))
        self.assertFalse(ov_ctl._fresh_answer({'v1': {'ok': True, 'passive': True}}, 'v1'))  # traffic alone never moves
        self.assertFalse(ov_ctl._fresh_answer({'v1': {'ok': True, 'passive': True, 'ready': False}}, 'v1'))


class F3TierFresh(Twin):
    def world(self):
        m, st, pr = PV.PV6LaneAndSession.lane_world(None)
        pr = {k: dict(v, ready=1.0 if v.get('ok') else False) for k, v in pr.items()}  # stamped by the map like in production
        return m, st, pr

    def test_lane_to_the_reserve_needs_a_fresh_yes(self):
        m, st, pr = self.world()
        a = self.call('ov_provctl.decide_lane_reserve', m, st, pr, 200, PV.CFG, {}, {}, None)[0]
        self.assertEqual((a['tunnel'], a['code']), ('t3', R.C('OWN-LANE-RESERVE')))
        pr['t3'] = {'ok': True, 'ready': False}  # the reserve pings, its sites not checked fresh: no move
        self.assertIsNone(self.call('ov_provctl.decide_lane_reserve', m, st, pr, 200, PV.CFG, {}, {}, None)[0])

    def test_lane_home_by_steady_pings_needs_a_fresh_yes(self):
        m, st, pr = self.world()
        a, st1 = self.call('ov_provctl.decide_lane_reserve', m, st, pr, 200, PV.CFG, {}, {}, None)
        m2 = json.loads(json.dumps(self.call('ov_model.switch_tier', m, 'l1', 't3')[0]))
        m2['channels'][1]['targets'] = {'set': 'set'}
        st2 = dict(st1, fails={}, stats={'t5': {'ok_since': 300}})
        lc = {'set': {'return_after': 120}}
        # review C3: t5 answered pings for 120 s but ready=False (no fresh site «yes»): before F3 this was 575 why=steady
        stale = dict(pr, t5={'ok': True, 'ready': False})
        self.assertIsNone(self.call('ov_provctl.decide_lane_reserve', m2, st2, stale, 420, PV.CFG, lc, {}, None)[0])
        fresh = dict(pr, t5={'ok': True, 'ready': 2.0})
        a = self.call('ov_provctl.decide_lane_reserve', m2, st2, fresh, 420, PV.CFG, lc, {}, None)[0]
        self.assertEqual((a['tunnel'], a['why'], a['code']), ('t5', 'steady', R.C('OWN-LANE-RESERVE-BACK')))
        self.assertNotIn('forced', a)
        # the reserve dies: home at once (forced) - onto the member it came from (the kill switch holds the LAN, its walk goes on).
        # R4-4 (Codex 6.3 r4 №4, owner 13.12): only a CONFIRMED death (fails_needed counted misses, PV.CFG 3) - no evidence or fewer: it stays
        dead = dict(stale, t3={'ok': False, 'ready': False})
        self.assertIsNone(self.call('ov_provctl.decide_lane_reserve', m2, st2, dead, 420, PV.CFG, lc, {}, None)[0])
        self.assertIsNone(self.call('ov_provctl.decide_lane_reserve', m2, dict(st2, fails={'t3': 2}), dead, 420, PV.CFG, lc, {}, None)[0])
        a = self.call('ov_provctl.decide_lane_reserve', m2, dict(st2, fails={'t3': 3}), dead, 420, PV.CFG, lc, {}, None)[0]
        self.assertEqual((a['tunnel'], a['why'], a.get('forced')), ('t5', 'reserve_dead', True))  # a13-150 F10
        # Nano a137r4 X1: a member no tier counts (the pair on the reserve walks only its own) - the readiness map's confirmed death
        mapdead = dict(stale, t3={'ok': False, 'ready': False, 'dead': True})
        a = self.call('ov_provctl.decide_lane_reserve', m2, st2, mapdead, 420, PV.CFG, lc, {}, None)[0]
        self.assertEqual((a['tunnel'], a['why'], a.get('forced')), ('t5', 'reserve_dead', True))  # a13-150 F10

    def test_criterion(self):
        import ov_provctl
        s = {'fails': {}, 'pending': {}}
        for p, want in (({'ok': True, 'ready': 1.0}, True), ({'ok': True, 'ready': False}, False), ({'ok': True, 'passive': True, 'ready': 0.5}, True),
                        ({'ok': True, 'passive': True}, False), ({'ok': False, 'ready': 1.0}, False)):
            self.assertIs(ov_provctl._tier_ok({'m': p}, s, 'm'), want, p)
            self.assertIs(self.call('ov_provctl._fresh_active', {'m': p}, 'm'), want and p['ok'], p)


def py_app(conf, ram, calls):
    """the Python side of ov_driver_fix137.lua: App-level calls with the same stubs"""
    said, conv, manual = [], [], []
    app = ov_main.App(conf, ram, out=lambda line: said.append(line))
    clock = [0]
    app.ctx.clock = lambda: clock[0]
    app.set_manual = lambda model, cid, tid: manual.append([cid, tid])
    app.mode = lambda: 'on'
    app.converge = lambda m2, want, why, *a, **k: conv.append(why) or {'phase': 'COMMITTED', 'code': 'VPN-OWN-016'}
    app.save_model = lambda m: None
    app.want = lambda m: {}
    out = []
    for c in calls:
        del said[:], conv[:], manual[:]
        clock[0] = c.get('clock', 0)
        if c.get('ready') is not None:
            ov_main.ov_exec.write_json(app.r('ready.json'), c['ready'], sync=False)
        if c.get('walk') is not None:
            ov_main.ov_exec.write_json(app.r('owner-walk.json'), c['walk'], sync=False)
        if c.get('ctl') is not None:  # R3-2: the controller's restart clock
            ov_main.ov_exec.write_json(app.r('ctl.json'), c['ctl'], sync=False)
        if c.get('settings') is not None:  # R11: the owner's current settings (online_fresh lowered)
            app.settings.update(c['settings'])
        a = copy.deepcopy(c['args'])
        r = None
        if c['fn'] == 'owner_fresh':
            r = app.owner_fresh(a[0], a[1])
        elif c['fn'] == 'cmd_switch':
            app.model = lambda m=a[0]: m
            app._ovcheck = a[3] or {}
            r = app.cmd_switch(a[1], a[2])
        elif c['fn'] == 'online_failed':  # Nano D6
            r = ov_main.App.online_failed(a[0])
        elif c['fn'] == 'kernel_same':  # Nano D9
            r = ov_main.App.kernel_key(a[0]) == ov_main.App.kernel_key(a[1])
        elif c['fn'] == 'publish':  # F15: state_publish(force, sig) with a stub build (a[2]: the build fails - Nano X2)
            def _build(src, bad=len(a) > 2 and a[2] is True):
                if bad:
                    raise RuntimeError('write failed')
                return {'n': 1}
            app.state_build = _build
            r = app.state_publish(a[0] is True, a[1])
        elif c['fn'] == 'walk_step':
            w = app.owner_walk_step(a[0], a[0], a[1], a[2], clock[0], False)
            r = {'do': w.get('do'), 'channel': w.get('channel'), 'tunnel': w.get('tunnel'), 'code': w.get('code')} if w else None
        wk = ov_main.ov_exec.read_json(app.r('owner-walk.json'))
        wk = {'tunnel': wk.get('tunnel'), 'channel': wk.get('channel'), 'wait': wk.get('wait') is True, 'moving': wk.get('moving') is True} \
            if isinstance(wk, dict) else None
        out.append([r, [re.match(r'(VPN-OWN-\d+)', l).group(1) if re.match(r'VPN-OWN-\d+', l) else l for l in said], list(conv),
                    [list(x) for x in manual], wk])
    return out


def both_app(tc, calls):
    import tempfile as tf
    d = tf.mkdtemp()
    tc.addCleanup(shutil.rmtree, d, True)
    for x in ('conf', 'ram', 'lconf', 'lram'):
        os.makedirs(os.path.join(d, x))
    py = py_app(os.path.join(d, 'conf'), os.path.join(d, 'ram'), calls)
    if O.LUA:
        r = subprocess.run([O.LUA, str(HERE / 'ov_driver_fix137.lua'), str(PKG / 'lua')], capture_output=True, text=True, encoding='utf-8',
                           input=json.dumps({'conf': os.path.join(d, 'lconf'), 'ram': os.path.join(d, 'lram'), 'calls': calls}), timeout=120,
                           env=dict(os.environ, OV_MAIN_LIB='1'))
        tc.assertEqual(r.returncode, 0, r.stderr[-2000:])
        tc.assertEqual(O.norm(json.loads(r.stdout.strip().splitlines()[-1])), O.norm(json.loads(json.dumps(py))))
    return py


ALIVE = {'v1': {'dev': 'ovo1', 'verdict': 'alive'}}


def ready(items, fresh_s=120):
    return {'fresh_s': fresh_s, 'items': items, 'up': 0}


def idn_of(model, tid, server=None, host=None, gen=None):
    """R2-2: the measurement identity the daemon writes for `tid` on `server` (default its active one; `host` = another endpoint)"""
    t = next(x for x in model['tunnels'] if x['id'] == tid)
    s = dict(next(x for x in model['servers'] if x['id'] == (server or t['active'])))
    if host is not None:
        s['host'] = host
    return ov_main.App.judge_idn(dict(t, active=server or t['active']), s, {'restarts': {tid: gen}} if gen is not None else None)


class F5OwnerSwitch(unittest.TestCase):
    def test_owner_switch_needs_a_fresh_yes(self):
        m = H.model()
        W, SW = R.C('OWN-OWNER-WALK'), R.C('OWN-CHANNEL-SWITCH')
        yes = lambda at: [{'key': 'v1', 'tunnel': 'v1', 'server': 'h1', 'idn': 'ovpn|ovo1|198.51.100.1', 'state': 'yes', 'at': at}]
        calls = [
            {'fn': 'cmd_switch', 'args': [m, 'c1', 'v1', ALIVE], 'clock': 1000},                                         # no map at all
            {'fn': 'cmd_switch', 'args': [m, 'c1', 'v1', ALIVE], 'clock': 1000, 'ready': ready(yes(800))},               # 200 s old
            {'fn': 'cmd_switch', 'args': [m, 'c1', 'v1', ALIVE], 'clock': 1000, 'ready': ready(yes(500), 900)},          # F7: > 120 s
            {'fn': 'cmd_switch', 'args': [m, 'c1', 'v1', ALIVE], 'clock': 1000, 'ready': ready(yes(990))},               # R2-2: the daemon's
        ]
        mw = H.model()
        mw['channels'][0]['active'] = 'v1'  # the owner chooses the WireGuard member t1 (3 servers)
        calls += [
            {'fn': 'cmd_switch', 'args': [mw, 'c1', 't1', ALIVE], 'clock': 1000,
             'ready': ready([{'key': 't1', 'server': 's2', 'idn': idn_of(mw, 't1', 's2'), 'state': 'yes', 'at': 990}])},  # another server's yes
            {'fn': 'cmd_switch', 'args': [mw, 'c1', 't1', ALIVE], 'clock': 1000,
             'ready': ready([{'key': 't1', 'server': 's1', 'idn': idn_of(mw, 't1'), 'state': 'yes', 'at': 990}])},        # its own: at once
            {'fn': 'owner_fresh', 'args': [mw, 't1'], 'clock': 1000, 'ready': ready([{'key': 't1', 'server': 's1', 'state': 'no', 'at': 999}])},
            {'fn': 'owner_fresh', 'args': [mw, 't1'], 'clock': 1000,
             'ready': ready([{'key': 't1', 'server': 's1', 'idn': idn_of(mw, 't1', host='192.0.2.77'), 'state': 'yes', 'at': 990}])},  # R2-2
            {'fn': 'owner_fresh', 'args': [mw, 't1'], 'clock': 1000,
             'ready': ready([{'key': 't1', 'server': 's1', 'state': 'yes', 'at': 990}])},                                     # no identity
            # R3-2 (Codex 6.3 r3 №2): the tunnel restarted at 995 after the «yes» of 990 - the old connection's answer never counts
            {'fn': 'owner_fresh', 'args': [mw, 't1'], 'clock': 1000, 'ctl': {'restarts': {'t1': 995.0}},
             'ready': ready([{'key': 't1', 'server': 's1', 'idn': idn_of(mw, 't1'), 'state': 'yes', 'at': 990}])},
            # R4-2 (Codex 6.3 r4 №2): the reserve tier restarted it (prov.rst.restarts) - the same rule
            {'fn': 'owner_fresh', 'args': [mw, 't1'], 'clock': 1000, 'ctl': {'restarts': {}, 'prov': {'rst': {'restarts': {'t1': 995.0}}}},
             'ready': ready([{'key': 't1', 'server': 's1', 'idn': idn_of(mw, 't1'), 'state': 'yes', 'at': 990}])},
            # ... and the answer measured AFTER that restart counts (the generation of the latest restart of either tier)
            {'fn': 'owner_fresh', 'args': [mw, 't1'], 'clock': 1000, 'ctl': {'restarts': {'t1': 900.0}, 'prov': {'rst': {'restarts': {'t1': 995.0}}}},
             'ready': ready([{'key': 't1', 'server': 's1', 'idn': idn_of(mw, 't1', gen=995.0), 'state': 'yes', 'at': 998}])},
        ]
        r = both_app(self, calls)
        for i in (0, 1, 2, 3):  # R2-2: an OpenVPN member, even with a fresh «yes»: the daemon checks its host (whole idn)
            self.assertEqual((r[i][0], r[i][2]), (W, []), i)  # handed to the daemon, nothing converged
            self.assertEqual(r[i][4], {'tunnel': 'v1', 'channel': 'c1', 'wait': True, 'moving': False}, i)  # an OpenVPN member: the wait form
        self.assertEqual((r[4][0], r[4][2], r[4][4]['wait']), (W, [], False))  # a WireGuard member with servers: the walk
        self.assertEqual(r[5][2], ['switch'])
        self.assertIs(r[6][0], False)
        self.assertIs(r[7][0], False)  # R2-2: a «yes» measured on another endpoint never counts
        self.assertIs(r[8][0], False)
        self.assertIs(r[9][0], False)  # R3-2: an answer of the connection before the restart
        self.assertIs(r[10][0], False)  # R4-2: a restart by the reserve tier
        self.assertIs(r[11][0], True)   # R4-2: measured after it
        self.assertEqual(SW, R.C('OWN-CHANNEL-SWITCH'))

    def test_the_daemon_moves_on_the_first_fresh_yes(self):
        m = H.model()
        walk = {'tunnel': 'v1', 'channel': 'c1', 'tried': [], 't': 100, 'wait': True}
        st = {'pending': {}}
        moved = copy.deepcopy(m)
        moved['channels'][0]['active'] = 'v1'
        calls = [{'fn': 'walk_step', 'args': [m, st, {'v1': {'ok': True, 'ready': False}}], 'clock': 110, 'walk': walk},  # pings: wait
                 {'fn': 'walk_step', 'args': [m, st, {'v1': {'ok': True, 'ready': 2.0}}], 'clock': 120},                  # fresh: the move
                 {'fn': 'walk_step', 'args': [m, st, {'v1': {'ok': True, 'ready': 2.0}}], 'clock': 121},                  # in flight
                 {'fn': 'walk_step', 'args': [moved, st, {'v1': {'ok': True, 'ready': 2.0}}], 'clock': 122},              # it carries: done
                 {'fn': 'walk_step', 'args': [m, st, {'v1': {'ok': True, 'ready': 2.0}}], 'clock': 2000,
                  'walk': dict(walk, t=1000)}]                                                                            # TTL: 710
        r = both_app(self, calls)
        self.assertIsNone(r[0][0])
        self.assertEqual(r[1][0], {'do': 'switch', 'channel': 'c1', 'tunnel': 'v1', 'code': R.C('OWN-CHANNEL-SWITCH')})
        self.assertIsNone(r[2][0])
        self.assertEqual((r[3][0], r[3][1], r[3][3], r[3][4]), (None, [R.C('OWN-OWNER-WALK-DONE')], [['c1', 'v1']], None))
        self.assertEqual((r[4][0], r[4][1], r[4][4]), (None, [R.C('OWN-OWNER-WALK-EXHAUSTED')], None))

    def test_no_retry_storm_after_a_failed_switch(self):
        # Nano a137fix X1: the wait form honours switch_hold like every other switch path - a failed switch onto v1 (switch_fail until 140)
        m = H.model()
        walk = {'tunnel': 'v1', 'channel': 'c1', 'tried': [], 't': 100, 'wait': True}
        held = {'pending': {}, 'switch_fail': {'v1': 140}}
        fresh = {'v1': {'ok': True, 'ready': 2.0}}
        r = both_app(self, [{'fn': 'walk_step', 'args': [m, held, fresh], 'clock': 120, 'walk': walk},    # held: no new attempt
                            {'fn': 'walk_step', 'args': [m, held, fresh], 'clock': 141, 'walk': walk}])   # the hold is over: the move
        self.assertIsNone(r[0][0])
        self.assertEqual(r[0][4]['wait'], True)  # the command waits (its TTL still ends it)
        self.assertEqual(r[1][0]['do'], 'switch')


class F7FreshBound(unittest.TestCase):
    def test_bound(self):
        self.assertEqual(ov_online.FRESH_MAX, 120)
        self.assertEqual(ov_online.BOUNDS['online_fresh'], (30, 120))
        self.assertEqual(ov_online.cfg({'online_fresh': 500})['online_fresh'], 120)  # out of bounds = the default
        self.assertEqual(ov_main.product_map({'online_fresh_s': '500'}), {'online_fresh': 120})
        self.assertEqual(ov_main.MAX_SETTING['online_fresh'], 120)
        ops = [['cfg', {'online_fresh': 500}], ['note', 'a', 'a', 's', 'i', 'full', {'ok': 6, 'net': 0, 'asked': 6}, None, 0],
               ['fresh', 'a', 'i', 120], ['fresh', 'a', 'i', 121], ['fresh', 'a', 'i', 500]]
        r = O.run_py_ops(ops)
        self.assertEqual(r[2:], [120, None, None])
        if O.LUA:
            self.assertEqual(O.norm(O.run_lua({'op': 'pure', 'ops': ops})), O.norm(r))
        ui = (PKG.parents[3] / 'ui' / 'settings_table.js').read_text(encoding='utf-8')
        self.assertIn("{id:'online_fresh',sec:3,", ui)
        self.assertRegex(ui, r"id:'online_fresh'[^\n]*min:30,max:120,")


class F6OffState(U.Base):
    def test_the_off_page_never_gets_the_daemons_on(self):
        calls = [['daemon'], ['call', 'state_publish', True], ['call', 'set_mode', 'off'], ['reinit'], ['rpcfull', 'ownvpn_state', {}],
                 ['filej', 'ram:core-state.json']]
        for twin, a, _, _ram, _ in self.both(self.on, calls):
            r = a['results']
            self.assertEqual(r[1], [True], twin)
            s = r[4][0]
            # review C6 / P2: before F6 this was the daemon's file - source daemon, mode.raw on, fresh
            self.assertEqual((s['meta']['source'], s['mode']['raw'], s['meta']['fresh']), ('rpc', 'off', True), twin)
            self.assertIsNotNone(r[5][0], twin)  # the rpc wrote nothing (the old file is simply not served)

    def test_the_retiring_daemon_removes_its_state(self):
        calls = [['daemon'], ['call', 'state_publish', True], ['filej', 'ram:core-state.json'], ['call', 'set_mode', 'off'],
                 ['call', 'daemon_retire'], ['filej', 'ram:core-state.json']]
        for twin, a, _, _ram, _ in self.both(self.on, calls):
            r = a['results']
            self.assertIsNotNone(r[2][0], twin)
            self.assertEqual(r[4], [R.C('OWN-DAEMON-RETIRED')], twin)
            self.assertEqual(r[5], [None], twin)



class F6Serve(Twin):
    def test_a_daemon_state_without_the_daemon_is_never_fresh(self):
        st = {'meta': {'up': 100, 'boot': 'b', 'source': 'daemon'}, 'headline': {'key': 'ok'}}
        for mode in ('off', 'on', 'unknown'):
            o = self.call('ov_state.serve', st, 101, 'b', False, mode)
            self.assertEqual((o['meta']['fresh'], o['meta']['stale_reason']), (False, 'daemon'), mode)
        self.assertTrue(self.call('ov_state.serve', st, 101, 'b', True, 'on')['meta']['fresh'])
        rpc = dict(st, meta=dict(st['meta'], source='rpc'))
        self.assertTrue(self.call('ov_state.serve', rpc, 101, 'b', False, 'off')['meta']['fresh'])


PY_RACE = '''
import os, sys, time
sys.path.insert(0, sys.argv[1])
import ov_main
conf, ram, go, rid, op = sys.argv[2:7]
a = ov_main.App(conf, ram, out=lambda l: None)
while not os.path.exists(go):
    time.sleep(0.001)
r = a.rid_claim(rid) if op == 'claim' else a.rid_put(rid, 'x')
print('1' if r else '0')
'''
LUA_RACE = '''
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local A=dofile(dir..'/ov_main.lua')
local conf,ram,go,rid,op=arg[2],arg[3],arg[4],arg[5],arg[6]
local a=A.new(conf,ram,function() end)
while true do local f=io.open(go,'r'); if f then f:close(); break end end
local r
if op=='claim' then r=a:rid_claim(rid) else r=a:rid_put(rid,'x') end
io.write(r and '1' or '0','\\n')
'''

# a13-137 R6: one rid operation per process (both twins): claim -> its generation | '-'; drop <g> -> the refusal of generation g
PY_SEQ = '''
import sys
sys.path.insert(0, sys.argv[1])
import ov_main
conf, ram, rid, op = sys.argv[2:6]
a = ov_main.App(conf, ram, out=lambda l: None)
if op == 'claim':
    print(a._rid_tok_c if a.rid_claim(rid) else '-')
else:
    a._rid_tok_c = sys.argv[6]
    a.rid_put(rid, None if op == 'drop' else '{}', op == 'drop')
    print('ok')
'''
LUA_SEQ = '''
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local A=dofile(dir..'/ov_main.lua')
local conf,ram,rid,op=arg[2],arg[3],arg[4],arg[5]
local a=A.new(conf,ram,function() end)
if op=='claim' then io.write(a:rid_claim(rid) and tostring(a.rid_tok_c) or '-','\\n')
else a.rid_tok_c=arg[6];a:rid_put(rid,op=='drop' and nil or '{}',op=='drop');io.write('ok\\n') end
'''


class F9RidAtomic(unittest.TestCase):
    N = 8

    def seq(self, lua):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        src = os.path.join(d, 'seq.lua' if lua else 'seq.py')
        with open(src, 'w') as f:
            f.write(LUA_SEQ if lua else PY_SEQ)
        base = ([O.LUA, src, str(PKG / 'lua')] if lua else [sys.executable, src, str(PKG / 'py')]) + \
            [os.path.join(d, 'conf'), os.path.join(d, 'ram'), '.r7']  # a rid starting with a dot (Lua: ls -a)

        def run(*a):
            r = subprocess.run(base + list(a), capture_output=True, text=True, encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'))
            self.assertEqual(r.returncode, 0, r.stderr[-800:])
            return r.stdout.strip().splitlines()[-1]
        t1 = run('claim')
        self.assertNotEqual(t1, '-', lua)
        self.assertEqual(run('claim'), '-', lua)  # running: refused
        run('drop', t1)
        with open(os.path.join(d, 'ram', 'rid.d', 'r-.r7', 'released'), 'w') as f:
            f.write('1.000')  # R10: released long ago
        t2 = run('claim')  # after the refusal: the next caller
        self.assertNotIn(t2, ('-', t1), lua)
        run('drop', t1)  # a late refusal of the first one: nothing changes
        self.assertEqual(run('claim'), '-', lua)
        run('put', t2)  # done
        self.assertEqual(run('claim'), '-', lua)
        self.assertEqual(os.listdir(os.path.join(d, 'ram', 'rid.d')), ['r-.r7'])
        self.assertEqual(os.listdir(os.path.join(d, 'ram', 'rid.d', 'r-.r7')), ['done'])
        done = os.path.join(d, 'ram', 'rid.d', 'r-.r7', 'done')
        with open(done) as f:
            v = f.read().strip()
        self.assertRegex(v, r'^\d+\.\d+$', lua)  # R9: the monotonic end time (both twins)
        self.assertGreater(float(v), 2.0, lua)  # R10: its own end, never the old «released» time
        with open(done, 'w') as f:
            f.write('77-1797200581-3')  # R9: the token still there (an unknown age)
        self.assertEqual(run('claim'), '-', lua)  # its own claim sweeps it? never with an unknown age
        with open('/proc/uptime') as f:
            up = float(f.read().split()[0])
        if up > 2000:  # R9 (r9 №4): a rid repeated alone sweeps its own old marker (needs an uptime past RID_SWEEP)
            with open(done, 'w') as f:
                f.write('1.000')
            os.remove(os.path.join(d, 'ram', 'rid.json'))  # its answer expired too (RID_TTL)
            self.assertNotEqual(run('claim'), '-', lua)
        # R8: rids that could name a state file or a parent ('released', '.', '..'): each only its own marker
        other = base[:-1]

        def run2(rid, *a):
            r = subprocess.run(other + [rid] + list(a), capture_output=True, text=True, encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'))
            self.assertEqual(r.returncode, 0, r.stderr[-800:])
            return r.stdout.strip().splitlines()[-1]
        tr = run2('released', 'claim')
        run2('released', 'drop', tr)
        for rid in ('.', '..'):
            run2(rid, 'claim')
        self.assertTrue(os.path.isfile(os.path.join(d, 'ram', 'rid.d', 'r-released', 'released')), lua)
        self.assertNotEqual(run2('released', 'claim'), '-', lua)

    def seq12(self, lua):
        """a13-137 R12 (Codex 6.3 r12 HIGH): the first claim is ONE atomic rename of a private directory holding the token - an empty marker
        is taken over, a claimer stalled past RID_SWEEP with its private directory loses it to the sweep (renamed away) and can never
        own the marker another claimer made meanwhile"""
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        src = os.path.join(d, 'seq.lua' if lua else 'seq.py')
        with open(src, 'w') as f:
            f.write(LUA_SEQ if lua else PY_SEQ)
        base = ([O.LUA, src, str(PKG / 'lua')] if lua else [sys.executable, src, str(PKG / 'py')]) + \
            [os.path.join(d, 'conf'), os.path.join(d, 'ram')]

        def run(rid, *a):
            r = subprocess.run(base + [rid] + list(a), capture_output=True, text=True, encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'))
            self.assertEqual(r.returncode, 0, r.stderr[-800:])
            return r.stdout.strip().splitlines()[-1]
        rd = os.path.join(d, 'ram', 'rid.d')
        os.makedirs(os.path.join(rd, 'r-e1'))  # an empty marker (a crash mid-sweep): taken over at once
        t = run('e1', 'claim')
        self.assertNotEqual(t, '-', lua)
        self.assertEqual(os.listdir(os.path.join(rd, 'r-e1')), ['taken.' + t], lua)
        self.assertEqual(run('e1', 'claim'), '-', lua)  # held: the second one fails (rename onto a non-empty marker)
        # Codex r12 scenario: claimer A stalled with its private directory (token written) past RID_SWEEP
        a = os.path.join(rd, '.t-A')
        os.makedirs(a)
        with open(os.path.join(a, 'taken.A'), 'w') as f:
            f.write('A')
        old = time.time() - 5000
        os.utime(a, (old, old))
        y = os.path.join(rd, '.t-Y')  # a young one (a claimer right now): never touched
        os.makedirs(y)
        tb = run('x2', 'claim')
        self.assertNotEqual(tb, '-', lua)
        self.assertEqual(sorted(x for x in os.listdir(rd) if x.startswith('.')), ['.t-Y'], lua)  # .t-A swept (and its .x- copy gone)
        with self.assertRaises(OSError):
            os.rename(a, os.path.join(rd, 'r-x2'))  # A resumes: its directory is gone - it can never own B's marker
        self.assertEqual(os.listdir(os.path.join(rd, 'r-x2')), ['taken.' + tb], lua)

    def test_r12_atomic_claim_py(self):
        self.seq12(False)

    @unittest.skipUnless(O.LUA, 'lua5.1 not installed')
    def test_r12_atomic_claim_lua(self):
        self.seq12(True)

    def test_generations_py(self):
        self.seq(False)

    @unittest.skipUnless(O.LUA, 'lua5.1 not installed')
    def test_generations_lua(self):
        self.seq(True)

    def race(self, lua, op, same):
        import tempfile as tf
        d = tf.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
        os.makedirs(conf)
        os.makedirs(ram)
        go = os.path.join(d, 'go')
        src = os.path.join(d, 'race.lua' if lua else 'race.py')
        with open(src, 'w') as f:
            f.write(LUA_RACE if lua else PY_RACE)
        procs = []
        for i in range(self.N):
            argv = ([O.LUA, src, str(PKG / 'lua')] if lua else [sys.executable, src, str(PKG / 'py')]) + \
                [conf, ram, go, 'r1' if same else 'r%d' % i, op]
            procs.append(subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                          env=dict(os.environ, OV_MAIN_LIB='1')))
        import time
        time.sleep(1.0 if lua else 1.5)  # every process waits on the start file
        open(go, 'w').close()
        outs = [p.communicate(timeout=60) for p in procs]
        for p, (o, e) in zip(procs, outs):
            self.assertEqual(p.returncode, 0, e[-1500:])
        got = [o.strip() for o, _e in outs]
        with open(os.path.join(ram, 'rid.json')) as f:
            return got, json.load(f)

    def check(self, lua):
        got, rid = self.race(lua, 'claim', True)
        self.assertEqual(got.count('1'), 1, got)  # review C9: before F9 several parallel calls with one rid all ran
        self.assertEqual(list(rid), ['r1'])
        got, rid = self.race(lua, 'put', False)
        self.assertEqual(got, ['1'] * self.N)
        self.assertEqual(sorted(rid), sorted('r%d' % i for i in range(self.N)))  # Nano X1: no answer lost

    def test_python(self):
        self.check(False)

    @unittest.skipUnless(O.LUA, 'lua5.1 not installed')
    def test_lua(self):
        self.check(True)

    def test_a_held_lock_refuses_and_a_stale_one_is_broken(self):
        import tempfile as tf
        d = tf.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        app = ov_main.App(os.path.join(d, 'conf'), os.path.join(d, 'ram'), out=lambda l: None)
        os.makedirs(app.r('rid.lock'))
        app.RID_LOCK_WAIT = 0.2
        lk = app.r('rid.lock')
        app.ctx.wall = lambda: os.stat(lk).st_mtime + 1  # a holder 1 s old (deterministic under any CI load)
        self.assertFalse(app.rid_claim('r1'))  # held by a live call: refused (busy), never run
        app.ctx.wall = __import__('time').time
        old = __import__('time').time() - 60
        os.utime(lk, (old, old))
        self.assertTrue(app.rid_claim('r1'))  # a dead holder never blocks
        self.assertFalse(os.path.exists(app.r('rid.lock')))
        self.assertFalse(app.rid_claim('r1'))  # claimed: a repeat never runs

    def test_r7_the_claim_is_an_atomic_marker_never_evicted_never_doubled(self):
        """a13-137 R5-R7 (Codex 6.3 r5-r7): a running rid is refused even after RID_KEEP other rids pushed it out of rid.json; exactly
        one claimer wins (mkdir / rename released -> taken); a refusal frees only its OWN claim (a late refusal changes nothing); a done
        rid is refused; only a FINISHED marker is swept, RID_SWEEP s after its end, and then the rid may run again"""
        import tempfile as tf
        d = tf.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        mk = lambda: ov_main.App(os.path.join(d, 'conf'), os.path.join(d, 'ram'), out=lambda l: None)  # noqa: E731
        app = mk()
        t = [1000.0]
        app.ctx.clock = lambda: t[0]
        self.assertTrue(app.rid_claim('r1'))
        for i in range(app.RID_KEEP + 8):
            t[0] += 0.01  # newer ones push the oldest out
            self.assertTrue(app.rid_claim('x%d' % i))
        self.assertNotIn('r1', app.rid_read())  # pushed out of rid.json
        self.assertFalse(app.rid_claim('r1'))  # ... and still refused: the marker
        self.assertIsNotNone(app._rid_mark('r2'))
        self.assertIsNone(app._rid_mark('r2'))  # a second claimer (e.g. paused past the lock) loses
        a, b, c = mk(), mk(), mk()
        self.assertTrue(a.rid_claim('r3'))
        a.rid_put('r3', None, True)  # A refused: its claim released
        self.assertTrue(b.rid_claim('r3'))  # B runs it now (rename released -> taken.B)
        a.rid_put('r3', None, True)  # A's refusal again, late: B's claim stays
        self.assertFalse(c.rid_claim('r3'))  # C never runs B's command
        b.rid_put('r3', '{"done": true}')  # B done
        self.assertFalse(c.rid_claim('r3'))
        r3 = os.path.join(app.r('rid.d'), 'r-r3')
        self.assertEqual(os.listdir(r3), ['done'])
        with open(os.path.join(r3, 'done')) as f:
            self.assertRegex(f.read().strip(), r'^\d+\.\d+$')  # R9: the monotonic end time
        running = os.path.join(app.r('rid.d'), 'r-r2')
        c.ctx.clock = lambda: __import__('time').monotonic() + app.RID_SWEEP + 5  # its end is RID_SWEEP s old now
        self.assertTrue(c.rid_claim('x-other'))  # any claim sweeps the finished old markers ...
        self.assertFalse(os.path.exists(r3))
        self.assertTrue(os.path.isdir(running))  # ... never a running one (r2: taken)
        late = mk()
        late.ctx.clock = lambda: __import__('time').monotonic() + 10 * app.RID_TTL  # its answer expired in rid.json too
        self.assertTrue(late.rid_claim('r3'))  # long after its end: may run again

    def test_r8_names_sweep_recheck_and_a_failed_run(self):
        """a13-137 R8 (Codex 6.3 r8, Nano a137r7 X2): no rid can name another marker's state ('.', 'released'); a sweeper that read an
        old end and then took a YOUNG one (retired and claimed anew meanwhile) puts it back; a command that fails ends its claim (done)"""
        import tempfile as tf
        d = tf.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        mk = lambda: ov_main.App(os.path.join(d, 'conf'), os.path.join(d, 'ram'), out=lambda l: None)  # noqa: E731
        a = mk()
        self.assertTrue(a.rid_claim('released'))
        a.rid_put('released', None, True)  # its claim released (state file «released» in r-released/)
        for rid in ('.', '..'):
            self.assertTrue(mk().rid_claim(rid) in (True, False))  # never an error
        self.assertTrue(os.path.isfile(os.path.join(a.r('rid.d'), 'r-released', 'released')))  # nothing taken over by '.'
        self.assertTrue(mk().rid_claim('released'))  # its own next claim still works
        # the sweep re-check: the first read says «old», what the rename took is young (a new end) - it goes back
        b = mk()
        self.assertTrue(b.rid_claim('s1'))
        b.rid_put('s1', '{}')
        q = os.path.join(b.r('rid.d'), 'r-s1')
        b.ctx.clock = lambda: 10000.0
        seq = iter([0.0, 9999.0])
        real = ov_main.App._rid_time
        b._rid_time = lambda f: next(seq) if f.startswith(q + os.sep) else real(f)
        b._rid_sweep(b.r('rid.d'), None)
        self.assertEqual(os.listdir(q), ['done'])  # put back, the marker stays
        # R9: an unknown age (the token still in the state file: the holder paused between its rename and the time) is never swept
        b._rid_time = ov_main.App._rid_time
        with open(os.path.join(q, 'done'), 'w') as f:
            f.write('123-456.789')
        b.ctx.clock = lambda: 1e9
        b._rid_sweep(b.r('rid.d'), None)
        self.assertEqual(os.listdir(q), ['done'])
        # R9 (Codex 6.3 r9 №4): a rid repeated ALONE - its own old marker is swept by its own claim
        with open(os.path.join(q, 'done'), 'w') as f:
            f.write('5.0')
        lone = mk()
        lone.ctx.clock = lambda: 1e9  # its answer expired too
        self.assertTrue(lone.rid_claim('s1'))
        # a command that raises: its claim ends as done (a repeat refused; the sweep may retire it later)
        c = mk()
        c.rpc_run = lambda method, text: (_ for _ in ()).throw(RuntimeError('boom'))
        with self.assertRaises(RuntimeError):
            c.rpc('ownvpn', json.dumps({'action': 'x', 'rid': 'f1'}))
        self.assertEqual(os.listdir(os.path.join(c.r('rid.d'), 'r-f1')), ['done'])
        self.assertFalse(mk().rid_claim('f1'))
        # R10 (Codex 6.3 r10): a claim after a refusal takes the old «released» file with its OLD end time - ended, the done must never
        # carry that time (a holder paused between its rename and its end time: the token is in, an unknown age, never swept)
        e1, e2 = mk(), mk()
        self.assertTrue(e1.rid_claim('e1'))
        e1.rid_put('e1', None, True)
        rel = os.path.join(e1.r('rid.d'), 'r-e1', 'released')
        with open(rel, 'w') as f:
            f.write('1.000')  # released long ago
        self.assertTrue(e2.rid_claim('e1'))

        def no_clock():
            raise OSError('paused before the end time')
        e2.ctx.clock = no_clock
        e2._rid_end('e1', e2._rid_tok_c, 'done')
        done = os.path.join(e2.r('rid.d'), 'r-e1', 'done')
        self.assertIsNone(ov_main.App._rid_time(done))  # the token, not 1.000
        e3 = mk()
        e3.ctx.clock = lambda: 1e9
        e3._rid_sweep(e3.r('rid.d'), None)
        self.assertTrue(os.path.isfile(done))  # never swept
        # R10: an accepted answer too long for the cache keeps «accepted» and the phase
        big = mk()
        big.rpc_run = lambda method, text: {'done': False, 'accepted': True, 'phase': 'REQUESTED', 'code': R.C('OWN-OWNER-WALK'),
                                            'status': {'pad': 'x' * 20000}}
        req2 = json.dumps({'action': 'server_now', 'rid': 'big1'})
        big.rpc('ownvpn', req2)
        rep = mk()
        rep.rpc_run = lambda method, text: self.fail('ran again')
        r2 = rep.rpc('ownvpn', req2)
        self.assertEqual((r2.get('accepted'), r2.get('phase'), r2.get('done')), (True, 'REQUESTED', False))
        # R9 (Codex 6.3 r9 №1): an ACCEPTED command (server_now: the owner walk started, done=false) ran - a repeat of its rid gets its
        # answer and never starts it again; a plain refusal releases the rid
        runs = []
        w = mk()
        w.rpc_run = lambda method, text: runs.append(text) or {'done': False, 'accepted': True, 'code': R.C('OWN-OWNER-WALK')}
        req = json.dumps({'action': 'server_now', 'rid': 'w1'})
        first = w.rpc('ownvpn', req)
        again = mk()
        again.rpc_run = w.rpc_run
        second = again.rpc('ownvpn', req)
        self.assertEqual(len(runs), 1)
        self.assertEqual((second.get('accepted'), second.get('code'), second.get('rid')), (True, first.get('code'), 'w1'))
        self.assertEqual(os.listdir(os.path.join(w.r('rid.d'), 'r-w1')), ['done'])
        n = mk()
        n.rpc_run = lambda method, text: runs.append(text) or {'done': False, 'code': R.C('OWN-GATE-BUSY')}
        n.rpc('ownvpn', json.dumps({'action': 'x', 'rid': 'n1'}))
        self.assertEqual(os.listdir(os.path.join(n.r('rid.d'), 'r-n1')), ['released'])

    def test_r2_5_no_write_without_the_lock_and_only_the_own_lock_goes(self):
        """a13-137 R2-5 (Codex 6.3 re-review №5): rid_put after a lock timeout writes nothing; a slow holder never removes another's lock"""
        import tempfile as tf
        d = tf.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        app = ov_main.App(os.path.join(d, 'conf'), os.path.join(d, 'ram'), out=lambda l: None)
        os.makedirs(app.r('rid.lock'))
        with open(os.path.join(app.r('rid.lock'), 'owner'), 'w') as f:
            f.write('another')
        app.RID_LOCK_WAIT = 0.2
        lk = app.r('rid.lock')
        app.ctx.wall = lambda: os.stat(lk).st_mtime + 1
        self.assertFalse(app.rid_put('r9', {'ok': True}))  # the answer write after the timeout: refused
        self.assertFalse(os.path.exists(app.r('rid.json')))  # and nothing written past the lock
        app._rid_tok = 'mine'
        app.rid_unlock()
        self.assertTrue(os.path.isdir(lk))  # another holder's lock stays
        app.ctx.wall = __import__('time').time
        os.remove(os.path.join(lk, 'owner'))
        os.rmdir(lk)
        self.assertTrue(app.rid_put('r9', {'ok': True}))
        self.assertFalse(os.path.exists(lk))  # its own lock removed after the write


class F10LaneOnline(Twin):
    def world(self):
        m = H.model()
        m['tunnels'][1]['servers'] = ['s8']
        m['tunnels'][1]['other'] = []
        st = {'fails': {'t2': 2, 'v2': 0}, 'walk': {}, 'stats': {'v2': {'ring': '1' * 20, 'rtt': 20, 'ok_since': NOW - 900}}}
        probes = {'t1': {'ok': True, 'ready': 1.0}, 'v1': {'ok': True, 'ready': 1.0}, 't2': {'ok': False, 'ready': False},
                  'v2': {'ok': True, 'ready': 1.0}}
        cfg = dict(PROD, return_primary='never', fails_needed=2, online_strict=0)
        return m, st, probes, cfg

    def test_walk_end_and_gone(self):
        m, st, probes, cfg = self.world()
        facts = {'ovpn_next': {'v1': True, 'v2': True}, 'sessions': 3}
        act, s2 = self.call('ov_ctl.decide_lanes', m, st, probes, NOW, cfg, H.LANES, True, facts)
        self.assertEqual((act['do'], act['tunnel'], act.get('online')), ('switch', 'v2', True))
        ev = [e for e in s2.get('ev') or [] if e.get('code') == R.C('OWN-WALK-DONE')]
        self.assertEqual([(e['tunnel'], e['lane'], e.get('online')) for e in ev], [('t2', 'c2', True)])  # Nano X3: 159 before the 034
        act, _s = self.call('ov_ctl.decide_lanes', m, st, probes, NOW, cfg, H.LANES, True, dict(facts, gone=['v2']))
        self.assertNotEqual((act['do'], act.get('tunnel')), ('switch', 'v2'))  # Nano X3: never onto a member the owner takes away

    def test_removed_lane_walk_record_goes(self):
        m, st, probes, cfg = self.world()
        st = dict(st, fails={}, lmove={'gone-lane': 't9', 'c2': 't2'})
        probes['t2'] = {'ok': False, 'ready': False}
        _a, s2 = self.call('ov_ctl.decide_lanes', m, st, probes, NOW, cfg, H.LANES, True, {'ovpn_next': {'v2': True}, 'sessions': 3})
        self.assertNotIn('gone-lane', s2.get('lmove') or {})


class F11OnlineCode(Twin):
    def world(self, bridge, strict):
        m = H.model()
        m['channels'][0]['active'] = 't1'
        st = {'fails': {'t1': 3, 'v1': 0}, 'stats': {'v1': {'ring': '1' * 20, 'rtt': 20, 'ok_since': NOW - 900}}}
        probes = {'t1': {'ok': False, 'ready': False}, 'v1': {'ok': True, 'ready': 1.0}}
        return m, st, probes, dict(PROD, bridge=bridge, online_strict=strict, return_primary='never')

    def test_own_code_only_for_the_online_move(self):
        seen = {}
        for bridge in ('on', 'off'):
            m, st, probes, cfg = self.world(bridge, 0)
            act, s2 = self.call('ov_ctl.decide', m, st, probes, NOW, cfg, True, {'ovpn_next': {'v1': True}, 'sessions': 3})
            seen[bridge] = (act.get('do'), act.get('tunnel'), act.get('code'), act.get('bridge'), act.get('online'))
        self.assertEqual(seen['on'], ('switch', 'v1', 'VPN-OWN-175', 'start', None))  # the owner's bridge keeps its code
        self.assertEqual(seen['off'], ('switch', 'v1', 'VPN-OWN-712', 'start', True))  # owner 13.12: the move on a fresh «yes»
        self.assertEqual(R.C('OWN-ONLINE-MOVE'), 'VPN-OWN-712')

    def test_stopwatch_and_step(self):
        import test_ov_trans as T
        steps = [T.O(300), T.E('OWN-PROBE-FAIL', 300, 300.1, tunnel='t1'),
                 T.E('OWN-ONLINE-MOVE', 300, 301, channel='c1', to='v1', phase='COMMITTED', **{'from': 't1'}),
                 T.E('OWN-WALK-DONE', 330, 330, tunnel='t1', tried=3, bridge='end'), T.O(332, carrier='v1')]
        py = T.run_py(steps)
        if T.LUA:
            self.assertEqual(T.norm(T.run_lua({'op': 'seq', 'steps': steps})), T.norm(py))
        self.assertEqual([x['kind'] for x in py['recs']], ['bridge-start', 'bridge-end'])
        import ov_netlog
        self.assertIn('OWN-ONLINE-MOVE', ov_netlog.STEP_EXTRA)
        lua = (PKG / 'lua' / 'ov_netlog.lua').read_text(encoding='utf-8')
        self.assertIn("'OWN-ONLINE-MOVE'", lua.split('M.STEP_EXTRA=')[1].split('}')[0])
        tg = (PKG.parent / 'homensai-vpn')
        self.assertIn("'712':", (tg / 'tg_own.py').read_text(encoding='utf-8'))
        self.assertIn("['712']=", (tg / 'lua' / 'tg_own.lua').read_text(encoding='utf-8'))

    def test_headline(self):
        import ov_state
        import test_ov_core137 as K
        for online, want in ((False, 'VPN-OWN-175'), (True, 'VPN-OWN-712')):
            x = K.variant('rich')
            x['st']['bridge'] = dict({'tunnel': 't1', 'since': 990.0}, **({'online': True} if online else {}))
            py = ov_state.build(copy.deepcopy(x))
            self.assertEqual((py['headline']['key'], py['headline']['code']), ('bridge', want))
            if K.LUA:
                lua = K.run_lua({'op': 'build', 'inp': x})
                self.assertEqual(lua['headline']['code'], want)


class F14ProbeEndpoint(unittest.TestCase):
    def test_one_endpoint_for_the_page_and_the_controller(self):
        import ov_ovprof
        import ov_state
        import test_ov_core137 as K
        x = K.variant('rich')
        x['ovh'].append({'id': 'h8', 'entry': 'v1', 'name': 'nl-ovpn-8', 'host': '5.5.5.12', 'country': 'nl', 'enabled': True})  # no port / proto
        x['ovh'].append({'id': 'h9', 'entry': 'v1', 'name': 'nl-ovpn-9', 'host': '5.5.5.13', 'country': 'nl', 'enabled': True})
        x['probe']['hosts']['5.5.5.12'] = {'state': 'alive', 'at': 990.0, 'port': 443, 'proto': 'tcp', 'rtt_ms': 30}
        x['probe']['hosts']['5.5.5.13'] = {'state': 'alive', 'at': 990.0, 'port': 1194, 'proto': 'udp', 'rtt_ms': 30}
        py = ov_state.build(copy.deepcopy(x))
        got = {r['id']: (r['state'], (r['facts'].get('probe') or {}).get('endpoint')) for r in py['servers'] if r['id'] in ('h8', 'h9')}
        self.assertEqual(got, {'h8': ('unchecked', None), 'h9': ('alive', '5.5.5.13:1194/udp')})
        # the controller's verdict of the same records agrees: 443/tcp says nothing of the default endpoint, 1194/udp is it
        rec = {'alive': True, 'at': 990.0, 'port': 443, 'proto': 'tcp'}
        self.assertIsNone(ov_ovprof.probe_alive({'host': '5.5.5.12'}, rec, 1000.0, 600))
        self.assertTrue(ov_ovprof.probe_alive({'host': '5.5.5.13'}, dict(rec, port=1194, proto='udp'), 1000.0, 600))
        if K.LUA:
            lua = K.run_lua({'op': 'build', 'inp': x})
            self.assertEqual({r['id']: r['state'] for r in lua['servers'] if r['id'] in ('h8', 'h9')}, {'h8': 'unchecked', 'h9': 'alive'})
            self.assertEqual(K.norm(lua['servers']), K.norm(json.loads(json.dumps(py['servers']))))


class F15Publish(unittest.TestCase):
    def test_every_tick_or_on_a_change(self):
        P = lambda t, sig, force=False: {'fn': 'publish', 'clock': t, 'args': [force, sig]}  # noqa: E731
        calls = [P(0, 'a'), P(1, 'a'), P(4, 'a'), P(9.9, 'a'), P(10, 'a'), P(11, 'b'), P(13.5, 'b'), P(14, 'c'), P(15, None),
                 P(15.5, None, True), P(25.4, None), P(25.5, None)]
        r = [x[0] for x in both_app(self, calls)]
        self.assertEqual(r, [True, None, None, None, True, None, True, None, None, True, None, True],
                         'the first write; quiet: nothing for TICK_S; a change waits MIN_GAP, then at once; force: at once')
        # Nano a137fix X2: a failed write is no publication - the same signature is written again past MIN_GAP (not only after TICK_S)
        F = lambda t, sig, bad=False: {'fn': 'publish', 'clock': t, 'args': [False, sig, bad]}  # noqa: E731
        r = [x[0] for x in both_app(self, [F(0, 'a'), F(4, 'b', True), F(7, 'b'), F(8, 'b')])]
        self.assertEqual(r, [True, False, True, None])
        sig = ov_main.App.state_sig
        base = {'mode': 'on', 'wan': 'up', 'bridge': None, 'channels': [{'id': 'c1', 'carrier': 't1', 'server': 's1'}],
                'tunnels': [{'id': 't1', 'server': 's1'}], 'trans': [], 'last': 'VPN-OWN-001', 'seq': 1, 't': 5, 'q': {'t1': {'rtt': 20}}}
        self.assertEqual(sig(base), sig(dict(base, seq=2, t=6, q={'t1': {'rtt': 31}})), 'the counters and the RTT are no change')
        for k, v in (('channels', [{'id': 'c1', 'carrier': 'v1'}]), ('bridge', 't1'), ('last', 'VPN-OWN-054'), ('wan', 'down'), ('trans', ['c1'])):
            self.assertNotEqual(sig(base), sig(dict(base, **{k: v})), k)
        self.assertIsNone(sig(None))
        src = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        self.assertIn('self:state_publish(false,App.state_sig(core))', src)
        self.assertIn('self.state_publish(sig=self.state_sig(core))', (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8'))


class F16NanoLows(unittest.TestCase):
    def test_d6_held_member_keeps_its_form(self):
        probes = {'t1': {'ok': True, 'ready': 1.0}, 'v1': {'ok': True, 'held': True}, 'v2': {'ok': False}}
        r = both_app(self, [{'fn': 'online_failed', 'args': [probes]}])[0][0]
        self.assertEqual(r, {'t1': {'ok': True, 'ready': False}, 'v1': {'ok': True, 'held': True}, 'v2': {'ok': False, 'ready': False}})
        # the controller still moves onto the held member by its login (no `ready` = not «a failed map»)
        self.assertNotIn('ready', r['v1'])

    def test_d9_kernel_read_of_another_model_is_not_reused(self):
        m1 = H.model()
        m2 = copy.deepcopy(m1)
        m2['channels'][0]['active'] = 'v1'  # a switch in the tick (save_model)
        m3 = copy.deepcopy(m1)
        m3['tunnels'] = m3['tunnels'][:1]  # a purge in the tick
        r = [x[0] for x in both_app(self, [{'fn': 'kernel_same', 'args': [m1, copy.deepcopy(m1)]}, {'fn': 'kernel_same', 'args': [m1, m2]},
                                           {'fn': 'kernel_same', 'args': [m1, m3]}])]
        self.assertEqual(r, [True, False, False])
        import tempfile as tf
        d = tf.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        app = ov_main.App(os.path.join(d, 'c'), os.path.join(d, 'r'), out=lambda l: None)
        reads = []
        app.kernel = lambda m: reads.append(m) or {'k': len(reads)}
        app._status_only, app._daemon = True, True
        app._klast, app._klast_t, app._klast_key = {'k': 0}, app.ctx.clock(), ov_main.App.kernel_key(m1)
        self.assertEqual(app.status_kernel(m1), {'k': 0})  # the same model: the tick's read
        self.assertEqual(app.status_kernel(m2), {'k': 1})  # another model: read again
        self.assertEqual(len(reads), 1)


class R5OnlineTick(unittest.TestCase):
    """a13-137 R5 (Codex 6.3 r5 №2/№3): the readiness map's own path in the daemon (py; the Lua twin is line for line the same code)"""

    def app(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        a = ov_main.App(os.path.join(d, 'conf'), os.path.join(d, 'ram'), out=lambda l: None)
        a.judge_spawn = lambda tid, script: None  # nothing is started: only the identities and the map file are looked at
        a._internal = []
        a.usb_internal = lambda where, e: a._internal.append(where)
        return a

    def test_the_identity_without_a_handshake_carries_the_restart(self):
        a = self.app()
        m = H.model()
        t = next(x for x in m['tunnels'] if x['id'] == 't1')
        s = next(x for x in m['servers'] if x['id'] == t['active'])
        items = [('t1', t['dev'], 5, [])]
        a.judge_spawn = lambda tid, script: a.r('judge.' + tid)  # «started»: the map's entry gets the identity
        a.online_tick({'t1': {'ok': True}}, items, {}, 100, False, {'t1'}, {}, m, {'restarts': {'t1': 90.0}})
        e = a._omap['items']['t1']
        self.assertEqual(e['idn'], ov_main.App.judge_idn(t, s, {'restarts': {'t1': 90.0}}))
        self.assertTrue(e['idn'].endswith('|90.000'))  # before R5: '-' - a «yes» of the connection before the restart kept its identity

    def test_a_failed_ready_write_is_written_again(self):
        a = self.app()
        m = H.model()
        t = next(x for x in m['tunnels'] if x['id'] == 't1')
        items = [('t1', t['dev'], 5, [])]
        real = ov_main.ov_exec.write_json
        calls = []

        def flaky(path, obj, sync=True, mode=0o600):
            if path.endswith('ready.json'):
                calls.append(path)
                if len(calls) == 1:
                    raise OSError(28, 'No space left on device')
            return real(path, obj, sync, mode)
        ov_main.ov_exec.write_json = flaky
        try:
            a.online_tick({'t1': {'ok': True}}, items, {}, 100, False, {'t1'}, {}, m, None)
            self.assertEqual(a._internal, ['ready'])
            self.assertFalse(os.path.exists(a.r('ready.json')))
            a.online_tick({'t1': {'ok': True}}, items, {}, 101, False, {'t1'}, {}, m, None)  # the same map: written now
        finally:
            ov_main.ov_exec.write_json = real
        self.assertEqual(len(calls), 2)
        self.assertTrue(os.path.exists(a.r('ready.json')))


R11_LUA = r"""
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local A=dofile(dir..'/ov_main.lua')
local K=require('ov_kernel')
local out={}
for _,c in ipairs(json.decode(io.read('*a'))) do
  if c.op=='argv' then
    local f={}
    for k,v in pairs(c.f) do if v~=json.null then f[k]=v end end
    local r=A.App.route_foreign_argv(f)
    out[#out+1]=r or json.null
  elseif c.op=='foreign' then
    local _,_,fr=K.parse_routes(c.text)
    out[#out+1]=fr or json.null
  elseif c.op=='refill' then  -- R12: a rebuild asks the next tick for a forced lane refill
    local a=A.new(c.conf,c.ram,function() end)
    a.committed=function() return c.state end
    a.ctx.run=function() return 0,'','' end
    a:killswitch_rearm(c.rb)
    out[#out+1]=a.lanes_refill==true
  elseif c.op=='commit' then  -- R14: the state write marks the journal; R15: an open plan is closed
    local E=require('ov_exec')
    local a=A.new(c.conf,c.ram,function() end)
    E.write_json(a:r('journal.json'),c.journal or {journal={phase='COMMITTED'},plan={texts={}}},false)
    a:commit_state(c.state)
    local j=E.read_json(a:r('journal.json')) or {}
    if c.journal then out[#out+1]={j.state_written==true,(j.journal or {}).phase,a:hint().sec_texts}
    else out[#out+1]=j.state_written==true end
  elseif c.op=='commitfail' then  -- R16: the journal cannot be written
    local E=require('ov_exec')
    local a=A.new(c.conf,c.ram,function() end)
    E.write_json(a:r('journal.json'),c.journal,false)
    local real=E.write_json
    E.write_json=function(p,...) if string.find(p,'journal.json',1,true) then error('ENOSPC') end return real(p,...) end
    a:commit_state(c.state)
    E.write_json=real
    local f=io.open(a:r('journal.json'),'r')
    if f then f:close() end
    local has=false
    for _,t in ipairs(a:hint().sec_texts) do if t==c.old then has=true end end
    out[#out+1]={f~=nil,has}
  elseif c.op=='r17' then
    local E=require('ov_exec')
    local P=require('ov_plan')
    local a=A.new(c.conf,c.ram,function() end)
    local function eq(x,y)
      if type(x)~=type(y) then return false end
      if type(x)~='table' then return x==y end
      for k,v in pairs(x) do if not eq(v,y[k]) then return false end end
      for k in pairs(y) do if x[k]==nil then return false end end
      return true
    end
    E.write_json(a:r('state.json'),{desired=c.app,nft=c.new,peers={}},false)
    local p2,target=a:restart_journal({steps={},texts={}},c.want)
    local tt=P.after(c.app).nft
    local got={eq(target,c.app),p2.texts['nft:final']==tt,p2.texts['nft:old']==tt}
    local p3,t3=a:restart_journal({steps={},texts={['nft:final']=c.new}},c.want)
    got[#got+1]=eq(t3,c.want) and p3.texts['nft:final']==c.new and p3.texts['nft:old']==nil
    E.write_json(a:r('state.json'),{desired=c.stale,nft=c.new,peers={}},false)
    for _,ph in ipairs({'ROLLING-BACK','APPLYING','ROLLBACK-INCOMPLETE'}) do
      E.write_json(a:r('journal.json'),{journal={phase=ph},prev=c.app,target=c.want,plan={texts={}}},false)
      got[#got+1]=eq(a:applied_ref(),c.app)
    end
    E.write_json(a:r('journal.json'),{journal={phase='COMMITTED'},target=c.want,plan={texts={['nft:final']=''}}},false)
    local has=false
    for _,t in ipairs(a:hint().sec_texts) do if t==c.new then has=true end end
    got[#got+1]=has
    got[#got+1]=eq(a:applied_ref(),c.stale)
    out[#out+1]=got
  elseif c.op=='r18' then  -- R18: a rollback never splits the guard and the rearm
    local E=require('ov_exec')
    local P=require('ov_plan')
    local a=A.new(c.conf,c.ram,function() end)
    E.write_json(a:r('journal.json'),{journal={phase='ROLLED-BACK'},prev=c.a,target=c.b,plan={texts={['nft:old']=P.after(c.b).nft}}},false)
    local r=a:applied_ref()
    local sec=a:hint().sec_texts
    out[#out+1]={type(r)=='table' and json.encode(r.direct)==json.encode(c.a.direct),#sec==1 and sec[1]==P.after(c.a).nft}
  elseif c.op=='applied' then  -- R15
    local E=require('ov_exec')
    local a=A.new(c.conf,c.ram,function() end)
    if c.state then E.write_json(a:r('state.json'),c.state,false) end
    E.write_json(a:r('journal.json'),c.journal,false)
    out[#out+1]=a:applied_ref() or json.null
  elseif c.op=='hint' then  -- R13: the texts that may vouch, by the journal's phase
    local E=require('ov_exec')
    local a=A.new(c.conf,c.ram,function() end)
    E.write_json(a:r('state.json'),c.state,false)
    E.write_json(a:r('journal.json'),c.journal,false)
    out[#out+1]=a:hint().sec_texts
  elseif c.op=='orphan' then
    local a=A.new(c.conf,c.ram,function() end)
    a.ctx.clock=function() return c.now end
    a:rid_sweep(c.base,'')
    out[#out+1]='ok'
  end
end
io.write(json.encode(out),'\n')
"""


def r11_lua(tc, cases):
    if not O.LUA:
        return None
    d = tempfile.mkdtemp()
    tc.addCleanup(shutil.rmtree, d, True)
    src = os.path.join(d, 'r11.lua')
    with open(src, 'w') as f:
        f.write(R11_LUA)
    r = subprocess.run([O.LUA, src, str(PKG / 'lua')], capture_output=True, text=True, encoding='utf-8', input=json.dumps(cases),
                       timeout=120, env=dict(os.environ, OV_MAIN_LIB='1'))
    tc.assertEqual(r.returncode, 0, r.stderr[-1500:])
    return json.loads(r.stdout.strip().splitlines()[-1])


NFT_R11 = """table inet homensai_ov {
\tchain forward {
\t\ttype filter hook forward priority -5; policy accept;
\t\tmeta nfproto ipv6 counter packets 0 bytes 0 drop comment "hv_ov_leak6"
%s
\t\tiifname "br-lan" counter packets 0 bytes 0 drop comment "hv_ov_leak"
\t\tiifname "br-guest" oifname "ovw1" accept comment "hv_ov_carry"
\t\toifname != { "br-lan", "br-guest", "ovw1", "ovw2" } counter packets 0 bytes 0 drop comment "hv_ov_out"
\t}
}"""


class R11KillSwitch(Twin):
    """a13-137 R11 (Codex 6.3 r11 CRITICAL): the kill switch rebuild, a foreign multipath route, a pass before the drops"""

    def test_guard_refuses_a_pass_without_our_devices(self):
        ok = ['\t\tiifname "br-lan" oifname { "ovw1", "ovw2" } accept comment "hv_ov_local"',
              '\t\tiifname "br-lan" oifname "ovw1" accept', '\t\toifname { "ovw1" } tcp flags syn tcp option maxseg size set rt mtu comment "hv_ov_mss"']
        bad = ['\t\tiifname "br-lan" accept',                         # Codex r11: an unconditional LAN accept before the drops
               '\t\tiifname "br-lan" counter packets 3 bytes 9 accept',
               '\t\tiifname "br-lan" oifname "eth0" accept',           # an accept to the WAN (not in hv_ov_out)
               '\t\tiifname "br-lan" oifname != "ovw1" accept',        # a negative device match
               '\t\tiifname "br-lan" return',                          # return in a base chain = the policy accept
               '\t\tiifname "br-lan" jump elsewhere', '\t\tiifname "br-lan" goto elsewhere', '\t\tiifname "br-lan" queue num 1',
               '\t\tiifname vmap { "br-lan" : accept }', '\t\tiifname "br-lan" oifname "eth0" counter packets 1 bytes 2 accept',
               '\t\tiifname "br-lan" oifname { "ovw1", "eth0" } accept comment "hv_ov_local"']
        for line in ok:
            self.assertIs(self.call('ov_kernel.nft_guard', NFT_R11 % line), True, line)
        for line in bad:
            self.assertIs(self.call('ov_kernel.nft_guard', NFT_R11 % line), False, line)

    def test_rearm_rebuilds_a_broken_table_atomically(self):
        import test_ov_core98 as CORE
        d = CORE.desired_state()
        for st in (d, dict(d, fw='ipt')):
            plain = self.call('ov_plan.rearm_steps', st)
            rb = self.call('ov_plan.rearm_steps', st, True)
            nft = [x for x in rb if x['argv'][:2] == ['nft', '-f']]
            self.assertEqual(len(nft), 1)
            pre = 'add table inet homensai_ov\ndelete table inet homensai_ov\n'
            self.assertTrue(nft[0]['stdin'].startswith(pre))  # ONE nft -f: removed and written anew (never `add chain` over a damaged one)
            self.assertEqual(nft[0]['stdin'][len(pre):], next(x for x in plain if x['argv'][:2] == ['nft', '-f'])['stdin'])
            self.assertFalse([x for x in plain if 'delete table' in (x.get('stdin') or '')])  # the periodic rearm stays idempotent

    def test_a_foreign_multipath_route_is_deleted_by_proto(self):
        T = 5201
        mp = {'dst': 'default', 'table': str(T), 'protocol': 'static', 'metric': 5, 'nexthops': [{'dev': 'eth0'}, {'dev': 'eth1'}]}
        texts = [
            [mp, {'dst': 'default', 'table': str(T), 'dev': 'ovw1', 'protocol': '199'}],            # deletable: one static default
            [dict(mp, metric=None), {'dst': 'default', 'table': str(T), 'dev': 'ovw1', 'protocol': '199'}],
            [mp, {'dst': 'default', 'table': str(T), 'dev': 'ovo1', 'protocol': 'static', 'metric': 9}],  # ours with the same proto: kept
            [dict(mp, protocol=None)]]                                                                 # no proto: kept (refused)
        got = []
        for v in texts:
            v = [{k: x for k, x in r.items() if x is not None} for r in v]
            fr = self.call('ov_kernel.parse_routes', json.dumps(v))[2]
            got.append([ov_main.App.route_foreign_argv(f) for f in fr])
        self.assertEqual(got[0], [['ip', 'route', 'del', 'default', 'table', str(T), 'proto', 'static', 'metric', '5']])
        self.assertEqual(got[1], [['ip', 'route', 'del', 'default', 'table', str(T), 'proto', 'static']])
        self.assertEqual(got[2], [None])
        self.assertEqual(got[3], [None])
        lua = r11_lua(self, [{'op': 'argv', 'f': f} for v in texts
                             for f in ov_kernel.parse_routes(json.dumps([{k: x for k, x in r.items() if x is not None} for r in v]))[2]])
        if lua is not None:
            self.assertEqual([x if x is not None else None for x in lua], [a for g in got for a in g])


class R11Fresh(unittest.TestCase):
    """a13-137 R11 (Codex 6.3 r11 HIGH): the owner's «switch here» honours the CURRENT freshness setting; a changed setting is written"""

    def test_a_lowered_limit_counts_at_once(self):
        mw = H.model()
        mw['channels'][0]['active'] = 'v1'
        y = lambda at: ready([{'key': 't1', 'server': 's1', 'idn': idn_of(mw, 't1'), 'state': 'yes', 'at': at}], 120)
        r = both_app(self, [
            {'fn': 'owner_fresh', 'args': [mw, 't1'], 'clock': 1000, 'ready': y(940)},                                  # 60 s, limit 120
            {'fn': 'owner_fresh', 'args': [mw, 't1'], 'clock': 1000, 'ready': y(940), 'settings': {'online_fresh': 30}},  # owner: 30 s
            {'fn': 'owner_fresh', 'args': [mw, 't1'], 'clock': 1000, 'ready': y(980), 'settings': {'online_fresh': 30}}])
        self.assertEqual([x[0] for x in r], [True, False, True])

    def test_a_changed_setting_rewrites_the_map(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        a = ov_main.App(os.path.join(d, 'conf'), os.path.join(d, 'ram'), out=lambda l: None)
        a.judge_spawn = lambda tid, script: None
        m = H.model()
        t = next(x for x in m['tunnels'] if x['id'] == 't1')
        items = [('t1', t['dev'], 5, [])]
        a.online_tick({'t1': {'ok': True}}, items, {}, 100, False, {'t1'}, {}, m, None)
        self.assertEqual(ov_main.ov_exec.read_json(a.r('ready.json'))['fresh_s'], 120)
        a.settings['online_fresh'] = 30
        a.online_tick({'t1': {'ok': True}}, items, {}, 101, False, {'t1'}, {}, m, None)  # the same map, a new limit: written
        self.assertEqual(ov_main.ov_exec.read_json(a.r('ready.json'))['fresh_s'], 30)


class R11RidOrphan(unittest.TestCase):
    """a13-137 R11 (Nano a137r10 X1): a marker a crash left (empty / only `swept`) goes once old; young ones and running claims stay"""

    def layout(self, base, now):
        old, young = now - 5000, now - 10
        mk = lambda n, files: (os.makedirs(os.path.join(base, n)), [open(os.path.join(base, n, f), 'w').write(v) for f, v in files.items()])
        mk('r-a', {})                                  # empty, old mtime -> goes
        mk('r-b', {})                                  # empty, young -> stays (a claimer between mkdir and its token write)
        mk('r-c', {'swept': '%d' % old})                # a sweep crashed after the rename, old end -> goes
        mk('r-d', {'swept': '%d' % young})              # young end -> stays
        mk('r-e', {'swept': 'tok-1'})                   # unknown age -> stays
        mk('r-f', {'taken.x': 'x'})                     # a running claim -> never touched
        w = time.time() - 5000
        os.utime(os.path.join(base, 'r-a'), (w, w))

    def check(self, base):
        self.assertEqual(sorted(os.listdir(base)), ['r-b', 'r-d', 'r-e', 'r-f'])

    def test_python(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        a = ov_main.App(os.path.join(d, 'conf'), os.path.join(d, 'ram'), out=lambda l: None)
        a.ctx.clock = lambda: 10000
        base = os.path.join(d, 'rid.d')
        self.layout(base, 10000)
        a._rid_sweep(base, '')
        self.check(base)

    def test_lua(self):
        if not O.LUA:
            self.skipTest('lua5.1 not installed')
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        base = os.path.join(d, 'rid.d')
        self.layout(base, 10000)
        r11_lua(self, [{'op': 'orphan', 'conf': os.path.join(d, 'conf'), 'ram': os.path.join(d, 'ram'), 'base': base, 'now': 10000}])
        self.check(base)


class R12Guard(Twin):
    """a13-137 R12 (Codex 6.3 r12 CRITICAL): a unicast route without dev, proto 0 / unspec, a tampered exemption, a dormant table, the
    IPv6 drop turned into IPv4 - none passes as our kill switch / none deletes a route of ours"""

    def test_unicast_without_dev_and_unnamed_protos(self):
        T = 5201
        cases = [[{'dst': 'default', 'table': str(T), 'type': 'unicast', 'protocol': 'static', 'nexthops': [{'dev': 'eth0'}]}],
                 [{'dst': 'default', 'table': str(T), 'type': 'unicast', 'protocol': 'static', 'nexthops': [{'dev': 'eth0'}]},
                  {'dst': 'default', 'table': str(T), 'type': 'unicast', 'protocol': 'static', 'dev': 'ovo1'}],  # ours on the same key
                 [{'dst': 'default', 'table': str(T), 'protocol': '0', 'nexthops': [{'dev': 'eth0'}]}],
                 [{'dst': 'default', 'table': str(T), 'protocol': 'unspec', 'nexthops': [{'dev': 'eth0'}]}]]
        got = []
        for v in cases:
            fr = self.call('ov_kernel.parse_routes', json.dumps(v))[2]
            self.assertEqual([f['dev'] for f in fr], ['?'])  # never 'unicast' (before R12: `ip route del unicast default` = any route)
            got.append(ov_main.App.route_foreign_argv(fr[0]))
        self.assertEqual(got, [['ip', 'route', 'del', 'default', 'table', str(T), 'proto', 'static'], None, None, None])
        self.assertIsNone(ov_main.App.route_foreign_argv({'table': T, 'dst': 'default', 'dev': 'unicast'}))
        lua = r11_lua(self, [{'op': 'argv', 'f': f} for f in [ov_kernel.parse_routes(json.dumps(v))[2][0] for v in cases] +
                             [{'table': T, 'dst': 'default', 'dev': 'unicast'}]])
        if lua is not None:
            self.assertEqual(lua, got + [None])

    def test_a_tampered_forward_chain_is_broken(self):
        _d, text, raw = f1_raw()
        nft = raw['nft']
        self.assertIs(ov_kernel.nft_guard(nft), True)
        out = next(l for l in nft.split('\n') if 'hv_ov_out' in l)
        leak = next(l for l in nft.split('\n') if '"hv_ov_leak"' in l)
        l6 = next(l for l in nft.split('\n') if 'hv_ov_leak6' in l)
        # Codex r12: eth0 added to the exemption + an early LAN -> eth0 accept (the guard alone says «whole»)
        t1 = nft.replace(out, out.replace('oifname != { ', 'oifname != { "eth0", ')).replace(
            leak, '\t\tiifname "br-lan" oifname "eth0" accept\n' + leak)
        self.assertNotEqual(t1, nft)
        o = self.call('ov_kernel.observe', dict(raw, nft=t1), R.model(), {}, {'nft_texts': [text]})['observed']
        self.assertIs(o.get('nft_broken'), True)
        self.assertIsNone(o.get('nft'))
        o = self.call('ov_kernel.observe', raw, R.model(), {}, {'nft_texts': [text]})['observed']
        self.assertNotIn('nft_broken', o)  # the whole table stays ours
        t2 = nft.replace('table inet homensai_ov {\n', 'table inet homensai_ov {\n\tflags dormant\n', 1)
        t3 = nft.replace(l6, l6.replace('meta nfproto ipv6', 'meta nfproto ipv4'))
        t4 = nft.replace(out, out.replace('oifname != {', 'ip daddr 192.0.2.1 oifname != {'))
        for t in (t2, t3, t4):
            self.assertNotEqual(t, nft)
            self.assertIs(self.call('ov_kernel.nft_guard', t), False, t[:80])

    def test_r13_the_refill_flag_is_taken_once(self):
        """Codex r13 LOW: the flag is taken whatever `repaired` (before: `repaired or pop()` left it for one more forced fill)"""
        with tempfile.TemporaryDirectory() as dd:
            case = R.tick_case(dd)
            good = case['ticks'][0]
            rep = case['ticks'][2]  # broken -> repaired (repaired=True: before R13 the flag survived this tick)
            case['ticks'] = [dict(good, refill=True), good, dict(rep, refill=True), good]
            case['probe_force'] = True
            r = R.py_tick(case)
        self.assertEqual([t['force'] for t in r], [True, False, True, False])  # R14 (Codex r14 LOW): the `repaired` tick takes it too

    def test_r13_a_finished_plan_never_vouches_with_its_old_text(self):
        """Codex r13 CRITICAL: after COMMITTED only the final text vouches; while APPLYING all three; after ROLLED-BACK the old one"""
        d, new, raw_new = f1_raw()
        old = new.replace('oifname != { ', 'oifname != { "br-guest", ', 1) if 'oifname != { ' in new else None
        self.assertIsNotNone(old)
        self.assertNotEqual(ov_kernel.nft_meta_text(old)['fsec'], ov_kernel.nft_meta_text(new)['fsec'])
        got = []
        # R14 (Codex 6.3 r14 CRITICAL): 'COMMITTED-stale' = the journal committed, the daemon died before state.json was written (the
        # state still the OLD text): the stale state never vouches; 'COMMITTED-written' = state.json written after it: only state.json
        for ph in ('COMMITTED', 'APPLYING', 'ROLLED-BACK', 'COMMITTED-stale', 'COMMITTED-written'):
            dd = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, dd, True)
            a = ov_main.App(os.path.join(dd, 'conf'), os.path.join(dd, 'ram'), out=lambda l: None)
            st_nft = old if ph in ('ROLLED-BACK', 'COMMITTED-stale') else new
            ov_main.ov_exec.write_json(a.r('state.json'), {'nft': st_nft, 'peers': []}, sync=False)
            ov_main.ov_exec.write_json(a.r('journal.json'), dict({'journal': {'phase': ph.split('-')[0] if ph != 'ROLLED-BACK' else ph},
                                                                  'plan': {'texts': {'nft:final': new, 'nft:union': new, 'nft:old': old}}},
                                                                 **({'state_written': True} if ph == 'COMMITTED-written' else {})), sync=False)
            h = a.hint()
            got.append([ph, old in h['sec_texts'], new in h['sec_texts'], old in h['nft_texts']])
            # the kernel shows the OLD exemption (the owner removed it): broken after COMMITTED, ours while the plan runs
            o = self.call('ov_kernel.observe', dict(raw_new, nft=listing(old)), R.model(), {}, h)['observed']
            got[-1].append(o.get('nft_broken') is True)
        self.assertEqual(got, [['COMMITTED', False, True, True, True], ['APPLYING', True, True, True, False],
                               ['ROLLED-BACK', True, False, True, False], ['COMMITTED-stale', False, True, True, True],
                               ['COMMITTED-written', False, True, True, True]])
        phs = ('COMMITTED', 'APPLYING', 'ROLLED-BACK', 'COMMITTED-stale', 'COMMITTED-written')
        lua = r11_lua(self, [{'op': 'hint', 'conf': os.path.join(tempfile.mkdtemp(), 'c'), 'ram': os.path.join(tempfile.mkdtemp(), 'r%d' % i),
                              'state': {'nft': old if ph in ('ROLLED-BACK', 'COMMITTED-stale') else new, 'peers': []},
                              'journal': dict({'journal': {'phase': ph.split('-')[0] if ph != 'ROLLED-BACK' else ph},
                                               'plan': {'texts': {'nft:final': new, 'nft:union': new, 'nft:old': old}}},
                                              **({'state_written': True} if ph == 'COMMITTED-written' else {}))}
                             for i, ph in enumerate(phs)])
        if lua is not None:
            self.assertEqual([[old in x, new in x] for x in lua], [g[1:3] for g in got])

    def test_r14_the_state_write_marks_the_journal(self):
        import test_ov_core98 as CORE
        dd = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, dd, True)
        a = ov_main.App(os.path.join(dd, 'conf'), os.path.join(dd, 'ram'), out=lambda l: None)
        ov_main.ov_exec.write_json(a.r('journal.json'), {'journal': {'phase': 'COMMITTED'}, 'plan': {'texts': {}}}, sync=False)
        a._commit_state(CORE.desired_state())
        self.assertIs(ov_main.ov_exec.read_json(a.r('journal.json')).get('state_written'), True)
        lua = r11_lua(self, [{'op': 'commit', 'conf': os.path.join(dd, 'lc'), 'ram': os.path.join(dd, 'lr'), 'state': CORE.desired_state()}])
        if lua is not None:
            self.assertEqual(lua, [True])

    def test_r14_a_peer_restart_keeps_the_state_as_reference(self):
        """a restart journal (ov_plan.restart_steps: no nft text) never takes the applied state's vouching away"""
        _d, new, _raw = f1_raw()
        dd = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, dd, True)
        a = ov_main.App(os.path.join(dd, 'conf'), os.path.join(dd, 'ram'), out=lambda l: None)
        ov_main.ov_exec.write_json(a.r('state.json'), {'nft': new, 'peers': []}, sync=False)
        ov_main.ov_exec.write_json(a.r('journal.json'), {'journal': {'phase': 'COMMITTED'}, 'plan': {'texts': {}}}, sync=False)
        self.assertEqual(a.hint()['sec_texts'], [new])
        lua = r11_lua(self, [{'op': 'hint', 'conf': os.path.join(dd, 'lc'), 'ram': os.path.join(dd, 'lr'), 'state': {'nft': new, 'peers': []},
                              'journal': {'journal': {'phase': 'COMMITTED'}, 'plan': {'texts': {}}}}])
        if lua is not None:
            self.assertEqual(lua, [[new]])

    def test_r15_a_superseded_open_plan_is_closed(self):
        """Codex r15 HIGH: a resume with no steps commits - the open journal (APPLYING, its old text) is closed, never vouches again"""
        import test_ov_core98 as CORE
        _d, new, _raw = f1_raw()
        old = new.replace('oifname != { ', 'oifname != { "br-guest", ', 1)
        d = CORE.desired_state()
        j0 = ov_main.ov_journal.begin({'steps': [{'n': i} for i in range(1, 10)]}, 'boot-1', 0)  # R16: a valid journal (schema, boot)
        self.assertEqual(ov_main.ov_journal.on_boot(j0, 'boot-1')['action'], 'resume')
        jr = {'journal': j0, 'plan': {'texts': {'nft:final': new, 'nft:old': old}}}
        dd = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, dd, True)
        a = ov_main.App(os.path.join(dd, 'conf'), os.path.join(dd, 'ram'), out=lambda l: None)
        ov_main.ov_exec.write_json(a.r('journal.json'), jr, sync=False)
        a._commit_state(d)
        j = ov_main.ov_exec.read_json(a.r('journal.json'))
        st = ov_main.ov_exec.read_json(a.r('state.json'))
        got = [j['state_written'], j['journal']['phase'], a.hint()['sec_texts']]
        self.assertEqual(got, [True, 'COMMITTED', [st['nft']]])
        self.assertNotIn(old, a.hint()['sec_texts'])
        self.assertNotEqual(ov_main.ov_journal.on_boot(j['journal'], 'boot-1')['action'], 'resume')  # never resumed again (same boot)
        lua = r11_lua(self, [{'op': 'commit', 'conf': os.path.join(dd, 'lc'), 'ram': os.path.join(dd, 'lr'), 'state': d, 'journal': jr}])
        if lua is not None:
            self.assertEqual(lua, [got])

    def test_r15_rearm_uses_the_reference_the_guard_trusts(self):
        """Codex r15 HIGH: committed, crashed before state.json -> the blind rearm writes the PLAN's target, never the stale state;
        MEDIUM: state.json lost while marked written -> the plan's text vouches (never «no judgement»)"""
        import test_ov_core98 as CORE
        t_new = CORE.desired_state()
        t_old = dict(CORE.desired_state(), direct=['br-guest'])
        _d, new, _raw = f1_raw()
        dd = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, dd, True)
        cases = [({'desired': t_old, 'nft': new, 'peers': []}, {'journal': {'phase': 'COMMITTED'}, 'target': t_new,
                                                                'plan': {'texts': {'nft:final': new}}}),                       # stale state
                 ({'desired': t_old, 'nft': new, 'peers': []}, {'journal': {'phase': 'COMMITTED'}, 'target': t_new, 'state_written': True,
                                                                'plan': {'texts': {'nft:final': new}}})]                       # written
        got = []
        for i, (st, jr) in enumerate(cases):
            a = ov_main.App(os.path.join(dd, 'c%d' % i), os.path.join(dd, 'r%d' % i), out=lambda l: None)
            ov_main.ov_exec.write_json(a.r('state.json'), st, sync=False)
            ov_main.ov_exec.write_json(a.r('journal.json'), jr, sync=False)
            got.append(a.applied_ref() == t_new)
        self.assertEqual(got, [True, False])
        a = ov_main.App(os.path.join(dd, 'cm'), os.path.join(dd, 'rm'), out=lambda l: None)
        ov_main.ov_exec.write_json(a.r('journal.json'), dict(cases[1][1]), sync=False)  # written, but state.json gone
        self.assertEqual(a.hint()['sec_texts'], [ov_plan.after(t_new)['nft']])  # R18: the reference = the text of applied_ref
        self.assertEqual(a.applied_ref(), t_new)
        lua = r11_lua(self, [{'op': 'applied', 'conf': os.path.join(dd, 'lc%d' % i), 'ram': os.path.join(dd, 'lr%d' % i), 'state': st,
                              'journal': jr} for i, (st, jr) in enumerate(cases)] +
                      [{'op': 'applied', 'conf': os.path.join(dd, 'lcm'), 'ram': os.path.join(dd, 'lrm'), 'journal': cases[1][1]}])
        if lua is not None:
            self.assertEqual([O.norm(x) == O.norm(json.loads(json.dumps(t_new))) for x in lua], [True, False, True])

    def test_r16_a_journal_that_cannot_be_closed_is_removed(self):
        """Codex r16 HIGH-1: the superseded open plan's journal cannot be written -> it is removed (never left open, vouching, resumed)"""
        import test_ov_core98 as CORE
        _d, new, _raw = f1_raw()
        old = new.replace('oifname != { ', 'oifname != { "br-guest", ', 1)
        d = CORE.desired_state()
        got = []
        for ph in ('APPLYING', 'ROLLING-BACK', 'ROLLBACK-INCOMPLETE'):
            dd = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, dd, True)
            a = ov_main.App(os.path.join(dd, 'conf'), os.path.join(dd, 'ram'), out=lambda l: None)
            ov_main.ov_exec.write_json(a.r('journal.json'), {'journal': {'phase': ph}, 'plan': {'texts': {'nft:old': old}}}, sync=False)
            real = ov_main.ov_exec.write_json

            def flaky(path, obj, sync=True, mode=0o600, real=real):
                if path.endswith('journal.json'):
                    raise OSError(28, 'No space left on device')
                return real(path, obj, sync, mode)
            ov_main.ov_exec.write_json = flaky
            try:
                a._commit_state(d)
            finally:
                ov_main.ov_exec.write_json = real
            got.append([os.path.exists(a.r('journal.json')), old in a.hint()['sec_texts']])
        self.assertEqual(got, [[False, False]] * 3)
        lua = r11_lua(self, [{'op': 'commitfail', 'conf': os.path.join(dd, 'lc%d' % i), 'ram': os.path.join(dd, 'lr%d' % i), 'state': d,
                              'journal': {'journal': {'phase': ph}, 'plan': {'texts': {'nft:old': old}}}, 'old': old}
                             for i, ph in enumerate(('APPLYING', 'ROLLING-BACK', 'ROLLBACK-INCOMPLETE'))])
        if lua is not None:
            self.assertEqual(lua, got)

    def test_r16_a_new_plan_records_the_trusted_prev(self):
        """Codex r16 HIGH-2: a plan after a crash before state.json records as prev the applied state the guard trusts (the last plan's
        target), never the stale state.json - a rollback / a blind rearm never brings a removed exemption back"""
        import test_ov_core98 as CORE
        t_new = CORE.desired_state()
        t_old = dict(CORE.desired_state(), direct=['br-guest'])
        _d, new, _raw = f1_raw()
        dd = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, dd, True)
        a = ov_main.App(os.path.join(dd, 'conf'), os.path.join(dd, 'ram'), out=lambda l: None)
        ov_main.ov_exec.write_json(a.r('state.json'), {'desired': t_old, 'nft': new, 'peers': []}, sync=False)
        ov_main.ov_exec.write_json(a.r('journal.json'), {'journal': {'phase': 'COMMITTED'}, 'target': t_new,
                                                        'plan': {'texts': {'nft:final': new}}}, sync=False)
        a.kernel = lambda m: {'observed': {}, 'code': None}
        a._ready = []
        a.ctx.run = lambda *x, **k: (0, '', '')
        seen = []
        real = ov_main.ov_exec.apply
        ov_main.ov_exec.apply = lambda ctx, plan, desired, prev, *x, **k: seen.append(prev) or {'phase': 'ROLLED-BACK', 'code': 'x'}
        try:
            a.converge(None, CORE.desired_state(), 'apply', True)
        finally:
            ov_main.ov_exec.apply = real
        self.assertEqual(seen, [t_new])

    def test_r17_restart_journal_open_prev_and_empty_texts(self):
        """Codex r17: HIGH-1 a peer restart's journal = the APPLIED state as target and its table as final + old (never the wanted one);
        HIGH-2 an open plan's prev is the applied reference (a resume's new plan never takes the stale state); MEDIUM-2 an empty text is
        no text (the state keeps vouching)"""
        import test_ov_core98 as CORE
        t_app = CORE.desired_state()
        t_want = dict(CORE.desired_state(), direct=['br-guest'])
        _d, new, _raw = f1_raw()
        dd = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, dd, True)
        a = ov_main.App(os.path.join(dd, 'conf'), os.path.join(dd, 'ram'), out=lambda l: None)
        ov_main.ov_exec.write_json(a.r('state.json'), {'desired': t_app, 'nft': new, 'peers': []}, sync=False)
        p2, target = a.restart_journal({'steps': [], 'texts': {}}, t_want)
        tt = ov_plan.after(t_app)['nft']
        got = [target == t_app, p2['texts'].get('nft:final') == tt, p2['texts'].get('nft:old') == tt]
        p3, t3 = a.restart_journal({'steps': [], 'texts': {'nft:final': new}}, t_want)  # a rebuild plan (own texts): unchanged
        got.append(t3 == t_want and p3['texts'] == {'nft:final': new})
        stale = dict(CORE.desired_state(), direct=['eth9'])
        ov_main.ov_exec.write_json(a.r('state.json'), {'desired': stale, 'nft': new, 'peers': []}, sync=False)
        for ph in ('ROLLING-BACK', 'APPLYING', 'ROLLBACK-INCOMPLETE'):
            ov_main.ov_exec.write_json(a.r('journal.json'), {'journal': {'phase': ph}, 'prev': t_app, 'target': t_want,
                                                            'plan': {'texts': {}}}, sync=False)
            got.append(a.applied_ref() == t_app)
        ov_main.ov_exec.write_json(a.r('journal.json'), {'journal': {'phase': 'COMMITTED'}, 'target': t_want,
                                                        'plan': {'texts': {'nft:final': ''}}}, sync=False)
        got.append(new in a.hint()['sec_texts'])
        got.append(a.applied_ref() == stale)  # an empty final is no reference: the state
        self.assertEqual(got, [True] * 9)
        lua = r11_lua(self, [{'op': 'r17', 'conf': os.path.join(dd, 'lc'), 'ram': os.path.join(dd, 'lr'), 'app': t_app, 'want': t_want,
                              'stale': stale, 'new': new}])
        if lua is not None:
            self.assertEqual(lua, [[True] * 9])

    def test_r18_restart_of_a_changed_peer_is_a_full_plan(self):
        """Codex r18 MEDIUM-1 (normal path): the wanted peer differs from the applied one (a new endpoint) -> a full plan (converge), never
        the restart steps under a journal of the applied state; the same peer -> the restart steps (journal = applied, R17)"""
        import test_ov_core98 as CORE
        d_app = CORE.desired_state()
        d_new = copy.deepcopy(d_app)
        d_new['peers'][0]['host'] = '203.0.113.99'
        d_key = copy.deepcopy(d_app)  # Codex r19 LOW: a key-only change of the same server is a changed peer too
        d_key['peers'][0]['pub'] = 'K' * 43 + '='
        got = []
        for want in (d_app, d_new, d_key):
            dd = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, dd, True)
            a = ov_main.App(os.path.join(dd, 'conf'), os.path.join(dd, 'ram'), out=lambda l: None)
            a._commit_state(d_app)
            a.want = lambda m, want=want: copy.deepcopy(want)
            a.kernel = lambda m: {'observed': ov_plan.after(d_app), 'code': None}
            ev = []
            a.converge = lambda *x, **k: ev.append('converge') or {'phase': 'COMMITTED', 'waited': [], 'code': None}
            real = ov_main.ov_exec.apply
            ov_main.ov_exec.apply = lambda *x, **k: ev.append('apply') or {'phase': 'COMMITTED', 'waited': [['ovw1', 1, True]], 'code': None}
            try:
                a.restart({'tunnels': [{'id': 't1', 'dev': 'ovw1'}], 'channels': [], 'servers': []}, 't1')
            finally:
                ov_main.ov_exec.apply = real
            got.append(ev)
        self.assertEqual(got, [['apply'], ['converge'], ['converge']])

    def test_r18_settings_compare_with_the_trusted_state(self):
        """Codex r18 HIGH-1: committed, state.json stale (a crash): the setting comparison and the guard's repair use applied_ref"""
        import test_ov_core98 as CORE
        t_new = CORE.desired_state()
        t_old = dict(CORE.desired_state(), direct=['br-guest'])
        _d, new, _raw = f1_raw()
        dd = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, dd, True)
        a = ov_main.App(os.path.join(dd, 'conf'), os.path.join(dd, 'ram'), out=lambda l: None)
        ov_main.ov_exec.write_json(a.r('state.json'), {'desired': t_old, 'nft': new, 'peers': []}, sync=False)
        ov_main.ov_exec.write_json(a.r('journal.json'), {'journal': {'phase': 'COMMITTED'}, 'target': t_new,
                                                        'plan': {'texts': {'nft:final': new}}}, sync=False)
        a.want = lambda m: copy.deepcopy(t_old)  # the owner returned to the stale state's setting: it IS a change of the applied state
        self.assertIs(a.settings_changed({'tunnels': []}), True)

    def test_r19_the_guard_repairs_to_the_trusted_state(self):
        """Codex r19 LOW (coverage of R18 HIGH-1): committed, state.json stale (a crash), a frozen tick, the table gone: tick_guard repairs
        to applied_ref (the committed target), never to the stale state.json"""
        import test_ov_core98 as CORE
        t_new = CORE.desired_state()
        t_old = dict(CORE.desired_state(), direct=['br-guest'])
        _d, new, _raw = f1_raw()
        dd = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, dd, True)
        a = ov_main.App(os.path.join(dd, 'conf'), os.path.join(dd, 'ram'), out=lambda l: None)
        ov_main.ov_exec.write_json(a.r('state.json'), {'desired': t_old, 'nft': new, 'peers': []}, sync=False)
        ov_main.ov_exec.write_json(a.r('journal.json'), {'journal': {'phase': 'COMMITTED'}, 'target': t_new,
                                                        'plan': {'texts': {'nft:final': new}}}, sync=False)
        obs = dict(ov_plan.after(t_new), nft_present=False)
        a.kernel = lambda m: {'observed': copy.deepcopy(obs), 'code': None}
        a.rule_foreign_note = lambda k: None
        a.fw_backend = lambda: 'nft'
        a.killswitch_routes = lambda m: None
        a.killswitch_rearm = lambda *x: None
        a.say = lambda *x, **k: None
        a.want = lambda m: copy.deepcopy(t_old)
        a._frozen = True
        seen = []
        a.converge = lambda m, t, kind, *x, **k: seen.append((t, kind)) or {'phase': 'COMMITTED', 'code': None}
        a.tick_guard({'tunnels': [], 'channels': [], 'servers': []})
        self.assertEqual(seen, [(t_new, 'repair')])

    def test_r18_a_rollback_never_splits_guard_and_rearm(self):
        """Codex r18 HIGH-2: a resumed plan rolled back whose live «old» table (B) is not its prev (A): the guard's reference and the rearm
        are the same state (applied_ref = prev A, its text)"""
        import test_ov_core98 as CORE
        t_a = dict(CORE.desired_state(), direct=['br-guest'])
        t_b = CORE.desired_state()
        dd = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, dd, True)
        a = ov_main.App(os.path.join(dd, 'conf'), os.path.join(dd, 'ram'), out=lambda l: None)
        ov_main.ov_exec.write_json(a.r('journal.json'), {'journal': {'phase': 'ROLLED-BACK'}, 'prev': t_a, 'target': t_b,
                                                        'plan': {'texts': {'nft:old': ov_plan.after(t_b)['nft']}}}, sync=False)
        self.assertEqual(a.applied_ref(), t_a)
        self.assertEqual(a.hint()['sec_texts'], [ov_plan.after(t_a)['nft']])  # before R18: the old text of B (the rearm wrote A)
        lua = r11_lua(self, [{'op': 'r18', 'conf': os.path.join(dd, 'lc'), 'ram': os.path.join(dd, 'lr'), 'a': t_a, 'b': t_b}])
        if lua is not None:
            self.assertEqual(lua, [[True, True]])

    def test_r18_a_restart_resume_never_requires_a_handshake(self):
        """Codex r18 MEDIUM-2: the resume of a peer restart waits asynchronously (a timeout never rolls back the re-added peer)"""
        import test_ov_core98 as CORE
        d = CORE.desired_state()
        dd = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, dd, True)
        a = ov_main.App(os.path.join(dd, 'conf'), os.path.join(dd, 'ram'), out=lambda l: None)
        a.mode = lambda: 'on'
        a.model = lambda: {'tunnels': [], 'channels': [], 'servers': []}
        a.kernel = lambda m: {'observed': ov_plan.after(d), 'code': None}
        j = ov_main.ov_journal.begin({'steps': [{'n': 1}, {'n': 2}]}, a.ctx.boot_id(), 0, 'restart')
        ov_main.ov_exec.write_json(a.r('journal.json'), {'journal': j, 'target': d, 'prev': d, 'plan': {'steps': [], 'texts': {}}}, sync=False)
        seen = []
        a.converge = lambda m, t, kind, fc=True, adevs=None, *x, **k: seen.append(adevs) or {'phase': 'COMMITTED', 'code': R.C('OWN-PLAN-NOOP')}
        a.cmd_resume()
        self.assertEqual(seen, [[l['dev'] for l in d['links']]])

    def test_r14_a_wrong_ipv6_drop_opens_nothing(self):
        _d, text, raw = f1_raw()
        nft = raw['nft']
        l6 = next(l for l in nft.split('\n') if 'hv_ov_leak6' in l)
        fake = l6.replace('meta nfproto ipv6', 'meta nfproto ipv4')
        t = nft.replace(l6, fake + '\n\t\tiifname "br-lan" oifname "ovw1" accept\n' + l6)  # Codex r14: a fake drop, an accept, the real one
        self.assertIs(self.call('ov_kernel.nft_guard', t), False)

    def test_r13_order_counts(self):
        _d, text, raw = f1_raw()
        nft = raw['nft']
        l6 = next(l for l in nft.split('\n') if 'hv_ov_leak6' in l)
        acc = next(l for l in nft.split('\n') if l.strip().endswith(' accept'))
        moved = nft.replace(l6 + '\n', '', 1).replace(acc, acc + '\n' + l6, 1)  # the IPv6 drop below an accept
        self.assertNotEqual(moved, nft)
        self.assertIs(self.call('ov_kernel.nft_guard', moved), False)
        o = self.call('ov_kernel.observe', dict(raw, nft=moved), R.model(), {}, {'nft_texts': [text]})['observed']
        self.assertIs(o.get('nft_broken'), True)

    def test_a_rebuild_refills_the_lane_sets(self):
        import test_ov_core98 as CORE
        got = []
        for rb in (False, True):
            d = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, d, True)
            a = ov_main.App(os.path.join(d, 'conf'), os.path.join(d, 'ram'), out=lambda l: None)
            a.committed = lambda: CORE.desired_state()
            a.ctx.run = lambda *x, **k: (0, '', '')
            a.killswitch_rearm(rb)
            got.append(a.__dict__.get('_lanes_refill') is True)
        self.assertEqual(got, [False, True])  # Codex r12 MEDIUM: the elements a rebuild dropped come back at the next readable tick
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        lua = r11_lua(self, [{'op': 'refill', 'conf': os.path.join(d, 'c%d' % i), 'ram': os.path.join(d, 'r%d' % i),
                              'state': CORE.desired_state(), 'rb': rb} for i, rb in enumerate((False, True))])
        if lua is not None:
            self.assertEqual(lua, got)


if __name__ == '__main__':
    unittest.main()

