# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111: the stage-5 independent review (Fable) of the golden rule WITH the provider tier (integ/a12-111 77b58b3bf).
Tests only. Report: private/fix-a1270/golden-hunt/STAGE5-FABLE-111.ru.md.

The confirmed defects are written as the CORRECT behaviour (fix/a12-111-failfix: all pass now; were expectedFailure). Each one turned into an «unexpected success» once it
is fixed (then the mark goes). The pins pass today and hold what the review checked.

  P1  a power cut / reboot while the reserve carries: the saved model keeps the pair on the reserve member (prov_move saves switch_tier),
      the restored provider state says «primary» (ov_persist.prov_restore drops 'on') - nothing ever moves the LAN back, a dead reserve is
      never noticed at the LAN level (G15 / G20)
  P1b the same for a lane on the reserve (prov.lanes is not on flash) (G19 / G20)
  P2  the route replace of a provider move did not commit (ROLLED-BACK / no plan): the provider state already moved - 560 answers with a
      false 570 «you switched the reserve off» every other tick; a 563 that did not commit is never tried again (G12 / G15)
  P3  all_dead = gl: the return to GL while the reserve carries as a bridge (G16: GL only after BOTH providers are dead)
  P4  the owner's hold of a pair member (manual.json, HELDRES-71) is lost once a reserve is attached (G22)
  P5  203: 564 is recorded as a provider-return; the dark time before 563 why=reserve_dead is not counted; 570 leaves the stopwatch on the
      reserve member (G24)
  P6  the facts ovpn_busy / ovpn_tried of G11 are read by ov_provctl.exhausted and never given by the daemon (561 says tried_ovpn=0)
  P7  the reserve carrier that answers again is taken down (568) for its OpenVPN member in the very tick it recovers (G13, one connection)
  P8  the dead WireGuard carrier of the reserve stays configured beside the login of its OpenVPN (ov_model.reserve_up; the Opus critic's H1)
Python is the reference; the Lua twin replays every recorded call (the defects are the same in both twins)."""
import copy
import json
import shutil
import sys
import types
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_model  # noqa: E402
import ov_persist  # noqa: E402
import ov_provctl as PC  # noqa: E402
import ov_trans  # noqa: E402
import ov_stateful111 as H  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')
MODS = {'ov_provctl': PC, 'ov_model': ov_model, 'ov_persist': ov_persist, 'ov_trans': ov_trans, 'ov_ctl': ov_ctl}
CFG = {'bridge': 'on', 'return_primary': 'never', 'test': 'on', 'fails_needed': 3, 'provider_bridge': 1, 'provider_failover': 1,
       'provider_return_after': 120, 'provider_bridge_after': 180, 'reserve_plan': 1}  # the factory settings of item 31
FACTS = {'ovpn_next': {'v1': False}, 'ovpn_wait': {}, 'ovpn_fresh': {}, 'ovpn_untried': {'v1': False}}
FACTS['reserve'] = dict(FACTS)


def K(code):
    return ov_codes.CODES[code]['key'] if code in ov_codes.CODES else code


class Rec:
    """Every call made through it is recorded (fn, args, out) for the Lua replay (like test_ov_prov111)."""
    def __init__(self):
        self.calls = []

    def __call__(self, fn, *args):
        mod, name = fn.split('.')
        a = json.loads(json.dumps(args))
        out = getattr(MODS[mod], name)(*args)
        self.calls.append({'fn': fn, 'args': a, 'out': json.loads(json.dumps(out))})
        return out


R = Rec()


def P(t1, v1, t3):
    return {'t1': {'ok': t1}, 'v1': {'ok': v1}, 't3': {'ok': t3}}


class Sim:
    """decide_providers tick by tick on the world main t1 (w1, w2) + v1 / reserve t3 (p1). A WireGuard attempt is judged at once (the
    servers in `alive` answer); a provider move is applied to the model only with apply=True (False = the route replace did not commit:
    ov_main.prov_move keeps the model and gives the state back as it is)."""
    def __init__(self, model=None, cfg=None, st=None):
        self.model, self.cfg, self.st = model or H.model_two(2, 1, 1, 0), dict(cfg or CFG), st or {}
        self.alive, self.log = set(), []

    def tick(self, t, probes, apply=True, facts=None, wan=None):
        act, st = R('ov_provctl.decide_providers', self.model, self.st, probes, t, self.cfg, wan, facts or FACTS)
        ev = [K(e['code']) for e in PC.ev_of(st)]
        st = PC.clear_ev(st)
        do = act.get('do')
        if do == 'tier' and apply:
            self.model = ov_model.switch_tier(self.model, act['channel'], act['tunnel'])[0]
        elif do in ('server', 'restart') and act.get('tunnel') in ('t1', 't3'):
            sid = act.get('server') or ov_model._by_id(self.model['tunnels'], act['tunnel'])['active']
            ok = sid in self.alive
            if act.get('fresh') or act.get('optional'):
                if do == 'server':
                    self.model = ov_model.apply_server(self.model, act['tunnel'], sid)
                st = PC.start_pending_tier(st, act, t, self.cfg)
            else:
                st = PC.after_tier(st, act if ok else dict(act, silent=6, diag=C('OWN-HS-SILENT')), ok, t, self.cfg, self.model)
                if ok and do == 'server':
                    self.model = ov_model.apply_server(self.model, act['tunnel'], sid)
        elif do == 'switch':
            st = PC.after_tier(st, act, True, t, self.cfg, self.model)
            self.model = ov_model.switch_member(self.model, 'c1', act['tunnel'])[0]
        self.st = PC.prune_tier(st, t, self.cfg)
        self.log.append((t, do, K(act.get('code')), act.get('tunnel'), act.get('tier'), act.get('why'), ev))
        return act

    def carrier(self):
        return self.model['channels'][0]['active']

    def moves(self):
        return [(x[0], x[2], x[3], x[5]) for x in self.log if x[1] == 'tier']

    def on_reserve(self, until=40):
        """the main provider dies at 10 s, is walked and the LAN moves to the reserve (560) -> the tick after the move"""
        for t in range(1, until):
            self.tick(t, P(t < 10, False, True))
            if self.carrier() == 't3':
                return t + 1
        raise AssertionError('no 560: %r' % (self.moves(),))


def cut(st, model, t=300, gap=20):
    """a power cut at uptime t: the flash copy of the controller state on the next boot's clock (ov_persist), the model as it was saved"""
    snap = R('ov_persist.snapshot', st, {})
    saved = json.loads(json.dumps(R('ov_persist.file', snap, 'b0', t, None, False, ov_persist.used(st, t), None)))
    rs, _info = R('ov_persist.restore', saved, 'b1', 0, None, False, ov_ctl._cfg(CFG))
    return copy.deepcopy(model), (rs['ctl'] if rs else {})


class Defects(unittest.TestCase):
    # -- P1 -------------------------------------------------------------------------------------------------------------------------------
    def _cut_on_reserve(self):
        s = Sim()
        t = s.on_reserve()
        for x in range(t, t + 60):
            s.tick(x, P(False, False, True))
        self.assertEqual((s.carrier(), s.st['prov']['on']), ('t3', 'reserve'))
        self.assertEqual(s.model['channels'][0].get('on'), 'reserve')  # what ov_main.prov_move saves (save_model after switch_tier)
        model, st = cut(s.st, s.model, t + 60)
        self.assertNotIn('on', st['prov'])  # ov_persist.prov_restore: the provider state starts on the main one ...
        self.assertEqual(model['channels'][0]['active'], 't3')  # ... the saved route does not (nothing in the boot path puts it back)
        return Sim(model, st=st)

    def test_P1_after_a_power_cut_on_the_reserve_the_lan_comes_back_to_the_main_provider(self):
        """G15 / G20: the main provider answers steadily after the boot -> the LAN is on it again (563 after the window, or the boot route
        on the main one). Today: no provider move at all in 600 s - the LAN stays on the reserve for good."""
        s = self._cut_on_reserve()
        s.alive = {'w1', 'w2'}
        for t in range(1, 600):
            s.tick(t, P(True, False, True))
        self.assertEqual(s.carrier(), 't1', s.moves())

    def test_P1_after_a_power_cut_on_the_reserve_a_dead_reserve_gives_the_lan_to_the_answering_main_provider(self):
        """G15.6: the reserve dies while the main provider answers -> the LAN on the main one at once. Today: the LAN stays on the dead
        reserve member (the kill switch holds it dark) although NordVPN answers."""
        s = self._cut_on_reserve()
        s.alive = {'w1', 'w2'}
        for t in range(1, 60):
            s.tick(t, P(True, False, True))
        for t in range(60, 400):
            s.tick(t, P(True, False, False))
        self.assertEqual(s.carrier(), 't1', s.moves())

    def test_P1b_a_lane_on_the_reserve_at_a_power_cut_comes_home(self):
        """G19 / G20: the lane's own tunnel answers steadily after the boot -> 575. Today: prov.lanes is not on flash, the saved lane keeps
        the reserve member as its carrier and neither decide_lanes nor decide_lane_reserve ever moves it."""
        import test_ov_prov111 as U
        m, st, pr = U.PV6LaneAndSession('test_574_then_575').lane_world()
        a, st1 = R('ov_provctl.decide_lane_reserve', m, st, pr, 200, U.CFG, {}, {}, None)
        self.assertEqual(a['code'], C('OWN-LANE-RESERVE'))
        m2 = ov_model.switch_tier(m, 'l1', 't3')[0]
        model, s = cut(st1, m2, 250)
        pr2 = dict(pr, t5={'ok': True})
        home = None
        for t in range(1, 900):
            la, s2 = R('ov_ctl.decide_lanes', PC.lanes_view(model, s), s, pr2, t, U.CFG, {}, None, {})
            lr = None
            if la['do'] == 'none':
                lr, s2 = R('ov_provctl.decide_lane_reserve', model, s2, pr2, t, U.CFG, {}, {}, None)
            s = ov_ctl.prune(s2, t, U.CFG)
            if lr is not None and lr.get('tier') == 'primary':
                home = t
                break
        self.assertIsNotNone(home)

    # -- P2 -------------------------------------------------------------------------------------------------------------------------------
    def test_P2_a_560_that_did_not_commit_is_not_answered_with_570(self):
        """the route replace of 560 fails (ROLLED-BACK, the kernel unread): the next tick must not say VPN-OWN-570 «you switched the reserve
        off» (nobody did). Today: 560, 570, 560, 570 ... one pair every 2 s for as long as the plan fails (both go to Telegram)."""
        # a13-149 (Codex 149 r1 A4): both paths - the silent bridge (SILENT_N 1, the factory settings) and the full move (bridge off)
        for pb, want in ((1, 'OWN-PROVIDER-BRIDGE'), (0, 'OWN-PROVIDER-FAILOVER')):
            s = Sim(cfg=dict(CFG, provider_bridge=pb))
            for t in range(1, 40):
                s.tick(t, P(t < 10, False, True), apply=False)
            codes = [x[1] for x in s.moves()]
            self.assertIn(want, codes, (pb, s.moves()))
            self.assertNotIn('OWN-PROVIDER-FAILOVER-OFF', codes, s.moves())

    def test_P2_a_563_that_did_not_commit_is_tried_again(self):
        """the route replace of the return fails once: the return is decided again. Today: the state says «primary», the model stays on
        the reserve - never again (the same stuck state as P1)."""
        s = Sim()
        t0 = s.on_reserve()
        s.alive = {'w1', 'w2'}
        back = []
        for t in range(t0, t0 + 400):
            a = s.tick(t, P(True, False, True), apply=False)
            if a.get('do') == 'tier' and a.get('tier') == 'primary':
                back.append(t)
        self.assertGreaterEqual(len(back), 2, back)

    # -- P3 -------------------------------------------------------------------------------------------------------------------------------
    def test_P3_no_return_to_gl_while_the_reserve_carries_as_a_bridge(self):
        """G16 / 2.2: all_dead = gl acts only after BOTH providers are dead. Today: the main tier's gl-restore passes through while the
        reserve bridges the LAN (mode bridge; the same with the owner's manual choice of the reserve)."""
        f = dict(FACTS, ovpn_wait={'v1': [C('OWN-OVPN-LOGIN-GAP'), 10 ** 6]}, ovpn_fresh={'v1': True}, ovpn_untried={'v1': True})
        f['reserve'] = dict(FACTS)
        s = Sim(cfg=dict(CFG, all_dead='gl'))
        gl = None
        for t in range(1, 700):
            a = s.tick(t, P(t < 10, False, True), facts=f)
            if a.get('do') == 'gl-restore':
                gl = (t, s.carrier(), s.st['prov'].get('mode'))
                break
        self.assertTrue(any(x[1] == 'OWN-PROVIDER-BRIDGE' for x in s.moves()), s.moves())
        self.assertIsNone(gl)

    # -- P4 -------------------------------------------------------------------------------------------------------------------------------
    def test_P4_the_owner_hold_of_a_pair_member_survives_an_attached_reserve(self):
        """the daemon's facts['manual'] = {channel: member} (manual_holds) holds the pair on the member the owner chose; _facts_tier drops
        the key, so with a reserve attached ov_ctl.decide returns the pair to its primary (return_primary = always)."""
        m = ov_model.switch_member(H.model_two(2, 1, 1, 0), 'c1', 'v1')[0]
        cfg = dict(CFG, return_primary='always')
        facts = dict(FACTS, manual={'c1': 'v1'})
        plain = copy.deepcopy(m)
        plain['providers'] = []
        plain['channels'][0].pop('reserve', None)
        got = {}
        for name, model in (('plain', plain), ('reserve', m)):
            st = {}
            for t in range(1, 600):
                act, st = R('ov_provctl.decide_providers', model, st, {'t1': {'ok': True}, 'v1': {'ok': True}, 't3': {'ok': True}}, t, cfg,
                            None, facts)
                st = PC.prune_tier(PC.clear_ev(st), t, cfg)
                if act.get('do') == 'switch':
                    got[name] = (t, K(act['code']), act['tunnel'])
                    break
        self.assertNotIn('plain', got)  # the -110 path keeps the owner's choice
        self.assertNotIn('reserve', got)

    # -- P5 -------------------------------------------------------------------------------------------------------------------------------
    def _trans(self, lines):
        s = ov_trans.new()
        s['chans'] = {'c1': {'carrier': 't1', 'members': ['t1', 'v1'], 'taint': False}}
        out = []
        for t, key, f in lines:
            out += R('ov_trans.feed', s, t, t, C(key), f)
        return out, s

    @staticmethod
    def _mv(frm, to, why):
        return [['channel', 'c1'], ['from', frm], ['to', to], ['why', why], ['phase', 'COMMITTED']]

    def test_P5_203_a_flap_is_a_failover_with_its_dark_time(self):
        """564 moves the LAN TO the reserve after the main one died: a provider-failover (or a kind of its own) from the verdict, never a
        provider-return with 0 s."""
        recs, _s = self._trans([[10, 'OWN-PROBE-FAIL', [['tunnel', 't1']]], [60, 'OWN-PROVIDER-FAILOVER', self._mv('t1', 't3', 'walk')],
                                [300, 'OWN-PROVIDER-RETURN', self._mv('t3', 't1', 'steady')], [330, 'OWN-PROBE-FAIL', [['tunnel', 't1']]],
                                [333, 'OWN-PROVIDER-RETURN-FLAP', self._mv('t1', 't3', 'flap')]])
        last = recs[-1]
        self.assertEqual((last['from'], last['to']), ('t1', 't3'))
        self.assertNotEqual(last['kind'], 'provider-return')
        self.assertEqual(last['ds'], 30)

    def test_P5_203_the_dark_time_before_a_return_from_a_dead_reserve_counts(self):
        """the reserve died at 500, the main one took the LAN at 540 (563 why=reserve_dead): 40 s without internet. Today: ds 0 and the
        kind that never counts in «без интернета»."""
        recs, _s = self._trans([[10, 'OWN-PROBE-FAIL', [['tunnel', 't1']]], [60, 'OWN-PROVIDER-FAILOVER', self._mv('t1', 't3', 'walk')],
                                [500, 'OWN-PROBE-FAIL', [['tunnel', 't3']]], [540, 'OWN-PROVIDER-RETURN', self._mv('t3', 't1', 'reserve_dead')]])
        last = recs[-1]
        self.assertEqual(last['ds'], 400)
        self.assertTrue(ov_trans.gap_of({'k': last['kind'], 'b': last.get('bridge')}))

    def test_P5_203_after_570_the_stopwatch_follows_the_main_carrier(self):
        """570 moves the LAN to the main member: its next failure is a transition again. Today: 570 is unknown to ov_trans, the carrier
        stays the reserve member and the later failures of the pair are not measured."""
        recs, s = self._trans([[10, 'OWN-PROBE-FAIL', [['tunnel', 't1']]], [60, 'OWN-PROVIDER-FAILOVER', self._mv('t1', 't3', 'walk')],
                               [300, 'OWN-PROVIDER-FAILOVER-OFF', self._mv('t3', 't1', 'owner')]])
        self.assertEqual(s['chans']['c1']['carrier'], 't1')

    # -- P6 -------------------------------------------------------------------------------------------------------------------------------
    def test_P6_the_daemon_gives_the_facts_exhausted_reads(self):
        """G11.3 «the OpenVPN executor is not connecting» (ovpn_busy) and the tried count of 561 (ovpn_tried) are read by
        ov_provctl.exhausted; no daemon (py / lua) ever sets them: 561 always says tried_ovpn=0 and an executor connecting on its own is
        no «in flight»."""
        for name in ('py/ov_main.py', 'lua/ov_main.lua'):
            src = (PKG / name).read_text(encoding='utf-8')
            self.assertTrue('ovpn_busy' in src, name + ': ovpn_busy is never set')
            self.assertTrue("facts['ovpn_tried']" in src or 'facts.ovpn_tried' in src, name + ': ovpn_tried is never set')

    # -- P7 -------------------------------------------------------------------------------------------------------------------------------
    def test_P7_the_answering_reserve_carrier_is_never_taken_down_for_its_openvpn(self):
        """G13 / 1.5 (one connection): the OpenVPN of the reserve only INSTEAD of a dead WireGuard. The reserve carrier was silent a few
        seconds and answers again; in that very tick (the previous state still says «dead») the reserve tier's step for its OpenVPN member
        goes through and the session guard takes the answering LAN carrier down (568). Harness seed 3543 (I-PROV-ORDER)."""
        wait = dict(FACTS, reserve={'ovpn_next': {'v2': False}, 'ovpn_wait': {'v2': [C('OWN-OVPN-LOGIN-GAP'), 10 ** 6]},
                                    'ovpn_fresh': {'v2': True}, 'ovpn_untried': {'v2': True}})
        free = dict(FACTS, reserve={'ovpn_next': {'v2': True}, 'ovpn_wait': {}, 'ovpn_fresh': {}, 'ovpn_untried': {'v2': True}})

        def pr(t1, t3):
            return {'t1': {'ok': t1}, 'v1': {'ok': False}, 't3': {'ok': t3}, 'v2': {'ok': False}}
        s = Sim(H.model_two(2, 1, 1, 1), dict(CFG, test='off'))
        t = 1
        while s.carrier() != 't3':
            s.tick(t, pr(t < 10, True), facts=wait)
            t += 1
            self.assertLess(t, 40)
        for _ in range(30):
            s.tick(t, pr(False, True), facts=wait)
            t += 1
        for _ in range(5):  # the reserve carrier is silent 5 s (its OpenVPN waits for the login gap)
            a = s.tick(t, pr(False, False), facts=wait)
            self.assertNotIn('t3', a.get('down') or [])
            t += 1
        a = s.tick(t, pr(False, True), facts=free)  # it answers again and the login gap is over
        self.assertEqual(s.carrier(), 't3')
        self.assertNotIn('t3', a.get('down') or [], (a.get('do'), a.get('tunnel'), s.log[-1][6]))


    # -- P8 (found by the Opus critic of -111 as H1; confirmed here) -----------------------------------------------------------------------
    def test_P8_the_dead_reserve_wireguard_goes_down_before_the_login_of_its_openvpn(self):
        """I-SESS (Proton Free = one connection): the reserve carried through its WireGuard t3, t3 died, the step of its OpenVPN v2 says
        down=[t3] and prov.up=[v2] - the kernel plan must not keep t3 (ov_model.reserve_up adds the channel's carrier back, so t3 stays
        configured beside the OpenVPN login)."""
        m = ov_model.switch_tier(H.model_two(2, 1, 1, 1), 'c1', 't3')[0]
        c = m['channels'][0]
        c['reserve'] = dict(c['reserve'], up=['v2'])  # what ov_main.prov_move builds from prov.up after the 568 step
        self.assertEqual(R('ov_model.reserve_up', c), ['v2'])


class Pins(unittest.TestCase):
    def test_561_says_no_tried_openvpn_host_today(self):
        """P6 seen in the journal of the harness (its facts are the daemon's): two OpenVPN hosts were tried, 561 says tried_ovpn=0"""
        r = H.Run({'seed': 'p6', 'n': 2, 'm': 3, 'r': 1, 'q': 0, 'ticks': 400, 'bridge': 'off', 'provider_bridge': 0,
                   'events': [[30, 'provider_dead', 'nord']]}).run()
        self.assertEqual(r.problems, [])
        self.assertGreaterEqual(len([a for a in r.attempts if a[1] == 'v1']), 2)
        line = next(x for x in r.journal if ' VPN-OWN-561 ' in x)
        self.assertIn('tried_ovpn=0', line)

    def test_the_walk_memory_of_both_tiers_and_the_latches_survive_a_power_cut(self):
        """G20: prov (ep, said, said566, up, swap, the return window), the reserve's walk memory (rwalk -> rst: failed_at, walk_ep, ovdone,
        tvoid, strikes) and the main tier's ovdone / tvoid / ttake come back re-aged; said_t / dark / ready / lanes do not"""
        st = {'walk_ep': {'t1': 100, 'v1': 100}, 'failed_at': {'t1': {'w1': 101}}, 'ovdone': {'v1': 100}, 'tvoid': {'w2': [2, 150]},
              'ttake': {'t1': 149},
              'prov': {'on': 'primary', 'ep': 100, 'said': 100, 'said566': 100, 'up': ['v2'], 'swap': True, 'said_t': 160, 'dark': 120,
                       'ready': True, 'lanes': {'l1': {'la': 't5', 'since': 300}}, 'ret': {'after': 240, 'back': 90},
                       'rst': {'walk_ep': {'t3': 200, 'v2': 200}, 'failed_at': {'t3': {'p1': 201}}, 'ovdone': {'v2': 200},
                               'tvoid': {'p1': [1, 210]}, 'strikes': {'p1': [1, 201]}}}}
        _m, s = cut(st, {}, 400)
        self.assertEqual((s['ovdone'], s['tvoid'], s['ttake'], s['walk_ep']),
                         ({'v1': -300}, {'w2': [2, -250]}, {'t1': -251}, {'t1': -300, 'v1': -300}))
        p = s['prov']
        self.assertEqual((p['ep'], p['said'], p['said566'], p['up'], p['swap'], p['ret']), (-300, -300, -300, ['v2'], True,
                                                                                       {'after': 240, 'back': -310}))
        self.assertEqual(p['boot'], {'was': 'primary', 'exhausted': True})
        for k in ('said_t', 'dark', 'ready', 'lanes', 'on'):
            self.assertNotIn(k, p)
        rst = p['rst']
        self.assertEqual((rst['walk_ep'], rst['failed_at'], rst['ovdone'], rst['tvoid'], rst['strikes']),
                         ({'t3': -200, 'v2': -200}, {'t3': {'p1': -199}}, {'v2': -200}, {'p1': [1, -190]}, {'p1': [1, -199]}))

    def test_the_flap_window_doubles_to_the_cap(self):
        cfg = ov_ctl._cfg(CFG)
        w, got = None, []
        for _ in range(5):
            w = PC._flap_after(w, cfg, 120)
            got.append(w)
        self.assertEqual(got, [240, 480, 960, 960, 960])

    def test_the_named_paths_with_the_continuous_test_on(self):
        """the factory setting test = on is not drawn by ov_stateful111 (its cfg says 'off'): the same harness with a model of
        ov_main.test_step (batches of 4 every 6 s over ov_ctl.test_cands, an answer = ov_ctl.warm_note) - the main provider is found by
        the TEST behind the reserve and the LAN returns after the window; every invariant holds on seeds 1-12"""
        T = harness_test_on()
        F, RT = 'OWN-PROVIDER-FAILOVER', 'OWN-PROVIDER-RETURN'
        for bridge in ('on', 'off'):
            r = T.Run({'seed': 'named', 'n': 4, 'm': 2, 'r': 2, 'q': 1, 'ticks': 1500, 'bridge': bridge, 'provider_bridge': 1, 'test': 'on',
                       'provider_bridge_silent': 0,  # a13-146: the test path behind a full move (the silent bridge: test_ov_golden111)
                       'events': [[60, 'provider_dead', 'nord'], [700, 'srv_alive', ['nord', 3]]]}).run()
            self.assertEqual(r.problems, [])
            self.assertEqual([(m[1], m[2]) for m in r.moves][:2], [(F, 'walk'), (RT, 'steady')], r.moves)
            self.assertTrue(any('TEST-ANSWER' in x for x in r.journal))
            back = next(m[0] for m in r.moves if m[1] == RT)
            self.assertLess(back - 700, 120 + 40)  # found within ~2 test windows + the 120-s return window
        bad = []
        for seed in range(1, 13):
            sp = T.gen_spec(seed)
            sp['test'] = 'on'
            r = T.Run(sp).run()
            if r.problems:
                bad.append((seed, r.problems[:2]))
        self.assertEqual(bad, [])


def harness_test_on():
    """ov_stateful111 with the continuous test of the main provider modelled (a source patch of the harness; every patch must apply)."""
    src = (HERE / 'ov_stateful111.py').read_text(encoding='utf-8')
    reps = [
        ("cfg = {'bridge': sp['bridge'], 'return_primary': 'never', 'test': 'off',",
         "cfg = {'bridge': sp['bridge'], 'return_primary': 'never', 'test': sp.get('test', 'off'),"),
        ("            st = self.call('prune_tier', st, t_up, cfg)\n",
         "            st = self.call('prune_tier', st, t_up, cfg)\n"
         "            st = self._test_sim(st, model, t_up, cfg, wan, alive)\n"),
        ("    def _judge_move(self,",
         "    def _test_sim(self, st, model, t_up, cfg, wan, alive):\n"
         "        cands = ov_ctl.test_cands(model, st, t_up, cfg, {}) if cfg.get('test') == 'on' and wan else None\n"
         "        if not cands:\n"
         "            self._tw = None\n"
         "            return st\n"
         "        tw = getattr(self, '_tw', None)\n"
         "        if tw is None:\n"
         "            tw = self._tw = {'t0': t_up, 'cur': 0}\n"
         "        if t_up - tw['t0'] < 6:\n"
         "            return st\n"
         "        n = min(4, len(cands))\n"
         "        batch = [cands[(tw['cur'] + i) % len(cands)] for i in range(n)]\n"
         "        tw['cur'] += n\n"
         "        tw['t0'] = t_up\n"
         "        for tid, sid in batch:\n"
         "            if sid in alive['nord' if tid == 't1' else 'proton']:\n"
         "                st = ov_ctl.warm_note(st, sid, True, t_up, cfg)\n"
         "                self.say(self.base + t_up, 'TEST-ANSWER', server=sid)\n"
         "                break\n"
         "        return st\n\n"
         "    def _judge_move(self,"),
    ]
    for a, b in reps:
        if a not in src:
            raise AssertionError('the harness changed: %r' % a[:60])
        src = src.replace(a, b, 1)
    m = types.ModuleType('ov_stateful111t')
    m.__file__ = str(HERE / 'ov_stateful111.py')
    exec(compile(src, str(HERE / 'ov_stateful111.py'), 'exec'), m.__dict__)
    return m


@unittest.skipUnless(LUA, 'lua5.1 not installed (the Lua twin is checked in the gate image)')
class Twin(unittest.TestCase):
    def test_lua_replays_every_recorded_call(self):
        """the defects above are the same in both twins: the Lua twin answers every recorded call like Python"""
        R.calls = []
        res = unittest.TestResult()
        loader = unittest.TestLoader()
        unittest.TestSuite([loader.loadTestsFromTestCase(Defects),
                            loader.loadTestsFromName('test_the_walk_memory_of_both_tiers_and_the_latches_survive_a_power_cut', Pins)]).run(res)
        self.assertEqual(res.errors, [])
        self.assertGreater(len(R.calls), 500)
        self.assertEqual(H.lua_replay(R.calls), [])


if __name__ == '__main__':
    unittest.main()
