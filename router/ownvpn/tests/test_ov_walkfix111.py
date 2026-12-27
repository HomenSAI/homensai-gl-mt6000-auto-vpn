# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 walkfix (independent walk / switching review A, 01.12; review B H1): every pure call is replayed on the Lua twin
(Twin, ov_driver_srv.lua).
  R1  the pair's OpenVPN member WITHOUT a session of its account (one session per account; a lane's carrier on another member of the same
      NordVPN account holds it) is alive by the probe without a login ('held'). Its carrier died: the controller no longer sends a switch
      the executor refuses (VPN-OWN-131 every 10 s, no login for ever with the bridge off) - it sends the LOGIN that claims the session
      (the pair first: the lane gives it back, VPN-OWN-583 step=claim / release) on the host whose pre-auth probe answered; the bridge off
      keeps the strict golden rule (the WireGuard walk first)
  R2  the passive liveness (transport rx / OpenVPN bytecount while the active probe fails) keeps a tunnel alive at most passive_max s
      (product 20) of continuous failed active probes; then the active probe judges, the dark clock counts from the first failed probe"""
import copy
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_health  # noqa: E402
import ov_mode  # noqa: E402
from test_ov_srv import Twin  # noqa: E402
import test_ov_hold as H  # noqa: E402

C = ov_codes.code
H1 = '198.51.100.1'
CFG = {'fails_needed': 3, 'outage_max': 180, 'test': 'off', 'return_primary': 'never', 'server_first': 'on', 'walk_fresh': 120,
       'pending_wait': 11, 'dead_wait': 11}


def lane_on_v2():
    m = H.model()
    m['channels'][1]['active'] = 'v2'  # the lane carries over OpenVPN v2 (the same account as v1): v1 holds no session
    return m


def facts(now, ok=True, alive=True):
    return {'late': False, 'no_penalty': False, 'sessions': 1, 'ovpn_next': {'v1': True}, 'ovpn_wait': {}, 'ovpn_fresh': {},
            'ovpn_untried': {'v1': True}, 'ovprobe_on': True, 'ovprobe_cal': {'v1': 'ok'}, 'ovprobe_req': [], 'ovpn_host': {'v2': '198.51.100.4'},
            'ovprobe': {H1: {'alive': alive, 'at': now - 30, 'rtt_ms': 30, 'proto': 'udp', 'port': 1194}},
            'ovpn_try': {'v1': {H1: {'ok': ok, 'failed': 0}}}}


def probes(held=True, gen=0):
    v1 = {'ok': True, 'rtt': None, 'gen': gen}
    if held:
        v1['held'] = True
    return {'t1': {'ok': False, 'gen': gen}, 'v1': v1}


def dying(now):
    """t1 failed twice: this tick's failure is the third (the dead verdict)"""
    return {'fails': {'t1': 2}, 'stats': {'t1': {'ring': '1100', 'rtt': 20, 'ok_since': None}}}


class R1Carry(Twin):
    NOW = 5000

    def decide(self, st, pr, cfg, f=None, model=None):
        return self.call('ov_ctl.decide', model or lane_on_v2(), st, pr, self.NOW, cfg, True, f if f is not None else facts(self.NOW))

    def walks_meanwhile(self, act, st2):
        """a13-156: the login of v1 may not start now - no login, no claim (the lane keeps its session), no penalty; the pair does not stand
        still any more («none», why=ovpn_session, for 40 s in the matrix of 155): its own next WireGuard server is tried"""
        self.assertEqual((act['do'], act['tunnel'], act['server'], act.get('carry')), ('server', 't1', 's2', None))
        self.assertEqual([e for e in st2['ev'] if e.get('step') == 'claim'], [])
        self.assertEqual(st2['switch_fail'], {})

    def test_the_bridge_switch_onto_a_held_member_is_its_login(self):
        act, st2 = self.decide(dying(self.NOW), probes(), dict(CFG, bridge='on'))
        self.assertEqual((act['do'], act['tunnel'], act.get('carry')), ('server', 'v1', True))
        self.assertEqual(act['probe']['host'], H1)
        self.assertNotIn('bridge', act)
        self.assertNotIn('from', act)
        claim = [e for e in st2['ev'] if e['code'] == C('OWN-OVPN-ACCT-SESSIONS')]
        self.assertEqual(claim, [{'code': C('OWN-OVPN-ACCT-SESSIONS'), 'tunnel': 'v1', 'step': 'claim', 'channel': 'c1', 'server': 'h1'}])
        self.assertEqual(st2['switch_fail'], {})  # no penalty

    def test_a_member_with_its_session_is_switched_to_as_before(self):
        act, _s = self.decide(dying(self.NOW), probes(held=False), dict(CFG, bridge='on'))
        self.assertEqual((act['do'], act['tunnel'], act['bridge']), ('switch', 'v1', 'start'))

    def test_no_probed_host_allowed_now_is_the_executors_next_host(self):
        act, _s = self.decide(dying(self.NOW), probes(), dict(CFG, bridge='on'), facts(self.NOW, alive=False))
        self.assertEqual((act['do'], act['tunnel'], act.get('carry')), ('server', 'v1', True))
        self.assertNotIn('probe', act)
        self.assertIsNone(act.get('server'))
        # (Nano R1 F2) no host may take a login now (the member's own backoff, the account's gap): it waits - the lane keeps its session
        self.walks_meanwhile(*self.decide(dying(self.NOW), probes(), dict(CFG, bridge='on'), facts(self.NOW, ok=False)))

    def test_the_session_limit_never_hides_the_probed_host_but_a_stale_answer_does(self):
        # (cross review B on A) the daemon's ovpn_try says ok False for a member without a session (583: the lane holds it) - 'carry' says
        # whether everything else allows the login (the claim frees the session first)
        f = facts(self.NOW, ok=False)
        f['ovpn_try']['v1'][H1]['carry'] = True
        act, _s = self.decide(dying(self.NOW), probes(), dict(CFG, bridge='on'), f)
        self.assertEqual((act['do'], act['probe']['host']), ('server', H1))
        f['ovpn_try']['v1'][H1]['carry'] = False  # the account's gap / pace / pause: no login now - it waits (Nano R1 F2)
        self.walks_meanwhile(*self.decide(dying(self.NOW), probes(), dict(CFG, bridge='on'), f))
        # (cross review A on B) only a fresh answer picks the host: within two probe rounds (120 s)
        f = facts(self.NOW)
        f['ovprobe'][H1]['at'] = self.NOW - 121
        act, _s = self.decide(dying(self.NOW), probes(), dict(CFG, bridge='on'), f)
        self.assertEqual((act['do'], act.get('carry')), ('server', True))
        self.assertNotIn('probe', act)

    def test_a_login_in_flight_is_waited_for_and_the_guards_may_hold_it(self):
        # (a login in flight hides v1 from the tick - the daemon skips it - so decide never switches there; the wrapper still waits)
        s = ov_ctl._st({'pending': {'v1': ['server', '', self.NOW - 5, 0, 0]}})
        act = ov_ctl._carry_held(lane_on_v2(), {'do': 'switch', 'tunnel': 'v1', 'channel': 'c1', 'code': 'X', 'bridge': 'start'}, s,
                                 probes(), self.NOW, ov_ctl._cfg(CFG), facts(self.NOW))
        self.assertEqual((act['do'], act.get('why'), 'bridge' in act), ('none', 'ovpn_session', False))
        st = dying(self.NOW)
        st['att'] = [self.NOW - 10 + i * 0.1 for i in range(5)]  # the storm guard holds a login now
        self.walks_meanwhile(*self.decide(st, probes(), dict(CFG, bridge='on', attempts_per_min=5)))  # (an untried server is never held)

    def test_the_reserve_tier_switch_is_untouched(self):
        act = {'do': 'switch', 'tier': 'reserve', 'tunnel': 'v1', 'code': 'X'}
        self.assertIs(ov_ctl._carry_held(lane_on_v2(), act, ov_ctl._st({}), probes(), self.NOW, ov_ctl._cfg(CFG), facts(self.NOW)), act)


def run(bridge, secs=300):
    """review A repro R1 (revA-repro-r1.py) on the fixed controller: the daemon marks v1 'held'; a switch onto v1 would be refused (131)"""
    m = lane_on_v2()
    st, log = {}, []
    cfg = dict(CFG, bridge=bridge)
    for now in range(1000, 1000 + secs):
        act, st = ov_ctl.decide(m, st, probes(gen=st.get('gen', 0)), now, cfg, True, facts(now))
        st['ev'] = []
        d, tid = act['do'], act.get('tunnel')
        if d == 'switch':
            ref = ov_mode.switch_refused(m, tid, {})
            log.append((now - 1000, 'switch', tid, ref))
            st = ov_ctl.after(st, act, False if ref else True, now, cfg, m)
        elif d in ('server', 'restart') and tid == 'v1':
            log.append((now - 1000, d, tid, act.get('probe', {}).get('host')))
            break
        elif d in ('server', 'restart'):
            log.append((now - 1000, d, tid, act.get('server')))
            st = ov_ctl.start_pending(st, act, now, cfg)
    return log


class R1Repro(unittest.TestCase):
    def test_bridge_on_the_login_at_the_dead_verdict(self):
        log = run('on')
        self.assertEqual(log[-1][1:], ('server', 'v1', H1))
        self.assertLessEqual(log[-1][0], 3)
        self.assertFalse([x for x in log if x[1] == 'switch'])

    def test_bridge_off_strict_walk_then_the_login(self):
        log = run('off')
        self.assertEqual(log[-1][1:], ('server', 'v1', H1))
        self.assertEqual([x[3] for x in log if x[2] == 't1'], ['s2', 's3'])  # every WireGuard server of the channel first
        self.assertLessEqual(log[-1][0], 30)
        self.assertFalse([x for x in log if x[1] == 'switch'])


class R2Passive(Twin):
    NOW = 1000

    def tick(self, st, now, t1, cfg):
        pr = {'t1': dict(t1, gen=st.get('gen', 0) if isinstance(st, dict) else 0), 'v1': {'ok': True, 'rtt': 30, 'gen': 0}}
        return self.call('ov_ctl.decide', H.model(), st, pr, now, cfg, True, {'late': False, 'no_penalty': False, 'sessions': 1})

    def walk(self, cfg, n=30, active_at=None):
        st, acts = {}, []
        for i in range(n):
            t1 = {'ok': True, 'rtt': 20} if active_at is not None and i == active_at else {'ok': True, 'rtt': None, 'passive': True}
            act, st = self.tick(st, self.NOW + i, t1, cfg)
            acts.append(act)
            st['ev'] = []
            if act['do'] != 'none':
                break
        return acts, st

    def test_the_passive_liveness_is_capped(self):
        acts, st = self.walk(dict(CFG, bridge='on', passive_max=20))
        i = len(acts) - 1
        self.assertEqual((acts[i]['do'], acts[i]['tunnel'], acts[i]['bridge']), ('switch', 'v1', 'start'))
        self.assertEqual(i, 22)  # 20 s alive by the rx only, then 3 failed active probes
        self.assertEqual(acts[20]['dead_now'] if 'dead_now' in acts[20] else None, None)
        self.assertEqual(acts[22]['dead_now'], [{'tunnel': 't1', 'code': C('OWN-PROBE-FAIL'), 'passive_s': 22}])
        self.assertEqual(st['dark'], self.NOW)  # the dark clock from the first failed active probe

    def test_a_partial_mask_is_capped_too(self):
        """(cross review B on A) rx every 2 s: the failures never reached 3 in a row and the outage guard never ran - the clock counts from
        the first failed ACTIVE probe and only an active answer stops it"""
        st, acts = {}, []
        cfg = dict(CFG, bridge='on', passive_max=20)
        for i in range(40):
            t1 = {'ok': True, 'rtt': None, 'passive': True} if i % 2 else {'ok': False, 'rtt': None}
            act, st = self.tick(st, self.NOW + i, t1, cfg)
            acts.append(act)
            st['ev'] = []
            if act['do'] != 'none':
                break
        self.assertEqual((len(acts) - 1, acts[-1]['do'], acts[-1]['tunnel']), (22, 'switch', 'v1'))
        self.assertEqual(st['dark'], self.NOW)

    def test_off_is_the_old_passive_liveness(self):
        acts, st = self.walk(dict(CFG, bridge='on'))
        self.assertTrue(all(a['do'] == 'none' for a in acts))
        self.assertNotIn('dark', st)
        self.assertNotIn('pas', st)

    def test_an_active_answer_starts_the_clock_anew(self):
        acts, st = self.walk(dict(CFG, bridge='on', passive_max=20), n=35, active_at=15)
        self.assertTrue(all(a['do'] == 'none' for a in acts))  # 15 s + 19 s alive by the rx: the clock started anew at the answer
        self.assertEqual(st['pas'], {'t1': self.NOW + 16})

    def test_a_dead_member_is_not_pre_charged(self):
        """(Nano R2 F2) failures without a passive tick (a member without a process) start no clock: a fresh session alive by its bytes
        only gets its full passive_max"""
        cfg = dict(CFG, bridge='on', passive_max=20)
        st = {}
        for i in range(40):
            _a, st = self.tick(st, self.NOW + i, {'ok': False}, cfg)
            st['ev'] = []
        self.assertNotIn('pas', st)
        st['fails'] = {}
        _a, st = self.tick(st, self.NOW + 40, {'ok': True, 'passive': True}, cfg)
        self.assertEqual((st['pas'], st['fails']['t1']), ({'t1': self.NOW + 40}, 0))

    def test_no_wan_and_a_late_tick_forget_the_clock(self):
        cfg = dict(CFG, bridge='on', passive_max=20)
        _a, st = self.tick({'pas': {'t1': self.NOW - 100}}, self.NOW, {'ok': True, 'passive': True}, cfg)
        self.assertIsNone(_a.get('dead_now'))
        self.assertEqual(st['fails']['t1'], 1)  # capped at once: the earlier failures count
        act, st2 = self.call('ov_ctl.decide', H.model(), {'pas': {'t1': self.NOW - 100}}, {'t1': {'ok': False}}, self.NOW, cfg, False, {})
        self.assertNotIn('pas', st2)
        act, st2 = self.call('ov_ctl.decide', H.model(), {'pas': {'t1': self.NOW - 100}}, {'t1': {'ok': False}}, self.NOW, cfg, True,
                             {'late': True})
        self.assertNotIn('pas', st2)


class R2Health(unittest.TestCase):
    def test_review_a_repro_r2_is_caught(self):
        """revA-repro-r2.py with the product's passive_max: a session that rekeys, transport packets arrive, the probe fails"""
        m = H.model()
        cfg = dict(CFG, bridge='on', passive_max=20)
        st, h, rx, tx, wall0 = {}, None, 10000, 10000, 1795500000
        hs_wall, first = wall0, None
        for now in range(1000, 1600):
            wall = wall0 + (now - 1000)
            if (now - 1000) % 120 == 0:
                hs_wall = wall
            rx0 = rx
            rx += 32 if now % 2 == 0 else 96
            tx += 1500
            h, info = ov_health.track(h, now, wall, True, {'t1': {'pub': 'PUB-s1', 'hs': hs_wall, 'rx': rx, 'tx': tx}}, 1.0, False)
            pr = ov_health.adjust({'t1': {'ok': False, 'rtt': None, 'gen': st.get('gen', 0)}, 'v1': {'ok': True, 'rtt': 30, 'gen': 0}},
                                  info, {'t1': ov_health.rx_window(rx0, rx)})
            act, st = ov_ctl.decide(m, st, pr, now, cfg, True, {'late': False, 'no_penalty': False, 'sessions': 1})
            st['ev'] = []
            if act['do'] != 'none':
                first = (now - 1000, act['do'], act['tunnel'])
                break
        self.assertEqual(first, (23, 'switch', 'v1'))  # the first tick has no rx baseline: passive from 1 s, capped at 21 s
        self.assertEqual(st['dark'], 1000)


class R1Daemon(unittest.TestCase):
    """the daemon side (Python; the Lua twin is the same code, checked by reading + luac): ovpn_try's 'carry' word for a member without a
    session, the claim that ends when the channel's carrier answers again (no CLAIM_TTL inertia: the lane takes its session back at once)"""

    def test_carry_word_and_the_claim_end(self):
        import os
        import tempfile
        import ov_ovrun
        import test_ov_onesess111 as OS
        import test_ov_ovacct as acct
        keep = ov_ovrun.RealIO
        try:
            with tempfile.TemporaryDirectory() as d:
                os.makedirs(os.path.join(d, 'conf'))
                os.makedirs(os.path.join(d, 'ram'))
                app = acct.make_app(OS.case(), d, 'b1', {}, {})
                m = OS.model(active2='v2')  # the lane carries over v2: the account's one session is the lane's
                app._ovfails = {'t1': 0}
                app.ovpn_probe(m, 100)
                self.assertEqual((app._ovslot['v1'], app._ovslot['v2']), (False, True))
                tr = app.ovpn_try(100)['v1']
                self.assertTrue(tr and all('carry' in x for x in tr.values()))
                self.assertNotIn('carry', next(iter(app.ovpn_try(100)['v2'].values())))
                app._ovfails = {'t1': 3}  # the pair's WireGuard is dead: v1 claims (ovpn_action / the refusal safety net)
                self.assertTrue(app.ovpn_claim('v1', {'fails': {'t1': 3}}, {'fails_needed': 3}, m, 101))
                app.ovpn_slots(m, 101)
                self.assertEqual((app._ovslot['v1'], app._ovslot['v2']), (True, False))  # the pair first
                app.ovpn_slots(m, 150)
                self.assertTrue(app._ovslot['v1'])  # still dark: the claim holds
                app._ovfails = {'t1': 0}  # the LAN is back on t1: the claim ends at once, the lane gets its session back
                app.ovpn_slots(m, 160)
                self.assertEqual((app._ovslot['v1'], app._ovslot['v2']), (False, True))
                self.assertNotIn('v1', app._ovclaim)
        finally:
            ov_ovrun.RealIO = keep


class R1Loop(unittest.TestCase):
    """Fable stage 7 #3 (the residual R1 loop): the pair's WireGuard dead, the lane holds the account's one session, the carry logins fail
    while the probe answers - the member read «alive by the probe» / «dead by its process» in turn and the all-dead clock (the reserve
    provider, 561) kept starting anew. A host that refused a REAL login within HELD_VOID s gives no held verdict «alive» by its probe."""

    def test_a_failed_real_login_voids_the_probe_answer(self):
        import os
        import tempfile
        import ov_ovpn
        import ov_ovrun
        import test_ov_onesess111 as OS
        import test_ov_ovacct as acct
        keep = ov_ovrun.RealIO
        try:
            with tempfile.TemporaryDirectory() as d:
                os.makedirs(os.path.join(d, 'conf'))
                os.makedirs(os.path.join(d, 'ram'))
                app = acct.make_app(OS.case(), d, 'b1', {}, {})
                m = OS.model(active2='v2')
                app._ovfails = {'t1': 3}
                app.ovpn_probe(m, 100)
                self.assertFalse(app._ovslot['v1'])
                host = m['openvpn'][0]['servers'][0]['host']
                app._ovprobe_seen = {host: {'alive': True, 'at': 150}}
                self.assertEqual(app.ovpn_probe(m, 150)['v1'], {'ok': True, 'rtt': None, 'held': True})
                t = app._ov['v1']
                t.st, _r = ov_ovpn.soft_failed(t.st, host, 160, None, {'wan_up': True})  # the carry login there failed
                app._ovprobe_seen = {host: {'alive': True, 'at': 170}}  # the probe still answers
                self.assertEqual(app.ovpn_probe(m, 170)['v1'], {'ok': False, 'rtt': None, 'held': True})  # dead: the all-dead clock runs
                app._ovprobe_seen = {host: {'alive': True, 'at': 1065}}
                self.assertEqual(app.ovpn_probe(m, 1065)['v1']['ok'], True)  # HELD_VOID later: one more paced try
        finally:
            ov_ovrun.RealIO = keep


class R5OffLane(unittest.TestCase):
    """-111 rc3 sess (stand 02.12, lanesess111: VPN-OWN-587 lines=c3 for the lane c3 the owner had switched OFF): lane_switch gets the FULL
    copy; its claim / session plan / release must use the effective model like ovpn_probe - a switched-off lane's OpenVPN member (here v0,
    sorted before v2, the same NordVPN account) never ranks, never takes the session from the claiming lane c2, never counts as needed."""

    def test_the_claim_ignores_a_switched_off_lane(self):
        import os
        import tempfile
        import ov_model
        import ov_ovrun
        import test_ov_onesess111 as OS
        import test_ov_ovacct as acct
        keep = ov_ovrun.RealIO
        try:
            with tempfile.TemporaryDirectory() as d:
                os.makedirs(os.path.join(d, 'conf'))
                os.makedirs(os.path.join(d, 'ram'))
                case = dict(OS.case(), users={'v0': 'nord-acc', 'v1': 'nord-acc', 'v2': 'nord-acc'})
                app = acct.make_app(case, d, 'b1', {}, {})
                full = {'channels': [{'id': 'c1', 'role': 'pair', 'active': 't1', 'table': 5201, 'members': ['t1', 'v1']},
                                     {'id': 'c2', 'role': 'lane', 'active': 't2', 'table': 5202, 'members': ['t2', 'v2']},
                                     {'id': 'c3', 'role': 'lane', 'active': 'v0', 'table': 5203, 'members': ['t3', 'v0'], 'enabled': False}],
                        'openvpn': [OS.nord('v0', 3), OS.nord('v1', 1), OS.nord('v2', 2)], 'tunnels': [], 'servers': []}
                eff = ov_model.effective(full)
                self.assertNotIn('c3', [c['id'] for c in eff['channels']])
                app._ovfails = {'t1': 0}
                app.ovpn_probe(eff, 100)
                self.assertEqual((app._ovslot.get('v1'), app._ovslot.get('v2')), (True, False))
                app._ovcheck['v2'] = {'dev': None, 'verdict': 'held', 'code': C('OWN-OVPN-ACCT-SESSIONS'), 'connecting': False, 'probe': True}
                act = {'do': 'switch', 'channel': 'c2', 'tunnel': 'v2', 'from': 't2', 'code': C('OWN-CHANNEL-SWITCH')}
                app.lane_switch(full, act, {'fails': {'t2': 3}}, 101, dict(CFG))
                self.assertNotIn('v0', app._ovslot)  # the off lane's member never enters the plan
                self.assertEqual((app._ovslot.get('v1'), app._ovslot.get('v2')), (False, True))  # the lane's claim beats the pair SPARE
                self.assertEqual(app._ovneed['v2']['need'], 1)  # only c2 needs the account's session; the off lane c3 is not counted
                self.assertEqual(app._ovneed['v2']['wait'], [])
        finally:
            ov_ovrun.RealIO = keep


class R3Proof(Twin):
    """R3 (review A / cross B: on the MT6000 every WireGuard server of the pair is a proven one): a proven server that gave no handshake on
    its first use is reverted only after PROOF_FAILS (3) failed uses outside a general outage; a general outage is nobody's fault"""

    def model(self, **proof):
        p = {'old_host': None, 'station': '187.13.10.99', 'keyless': True}
        p.update(proof)
        return {'servers': [{'id': 's1', 'host': '187.13.10.99', 'usable': True, 'code': None, 'proof': p}]}

    def test_counted_outside_an_outage_reverted_at_the_third(self):
        m = self.model()
        m2, how = self.call('ov_proof.failed', m, 's1', True)
        self.assertEqual((how, m2), ('outage', m))
        for n, want in ((1, 'counted'), (2, 'counted'), (3, 'reverted')):
            m, how = self.call('ov_proof.failed', m, 's1', False)
            self.assertEqual(how, want)
        s = m['servers'][0]
        self.assertEqual((s['usable'], s['proof']['refused']), (False, 'no-handshake'))
        self.assertNotIn('fails', s['proof'])

    def test_a_confirmed_or_unproven_server_is_left(self):
        for m in (self.model(ok=True), {'servers': [{'id': 's1', 'host': '1.2.3.4', 'usable': True}]}, {'servers': []}):
            m2, how = self.call('ov_proof.failed', m, 's1', False)
            self.assertEqual((m2, how), (m, None))


if __name__ == '__main__':
    unittest.main()
