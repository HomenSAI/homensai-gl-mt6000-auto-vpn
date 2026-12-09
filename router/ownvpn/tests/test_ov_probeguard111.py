# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 probeguard (owner 01.12; design private/fix-a1270/ovprobe/DESIGN.ru.md §2.3, §2.4, §3): the OpenVPN pre-auth
probe («жив ли сервер OpenVPN» without a login) in the controller and the transition statistics. Every pure call is replayed on the Lua
twin (Twin, ov_driver_srv.lua; the 203 sequences on ov_driver_trans.lua).
  Guard  the outage guard (VPN-OWN-543, bridge on) may take an OpenVPN host whose probe answered within ovprobe_guard (900) s - a REAL
         login (a try): the executor's holds and the account's gap / pace (facts ovpn_try ok), the session budget / storm guard (gate,
         walk=False); never the member's own current host, never a host that failed after the answer; a live WireGuard server first
  Rounds every member dead: the probe rounds ask every OpenVPN host (facts ovprobe_req, in place; not a host answered < ovprobe_round s
         ago, never a calibration-failed profile) and a real login goes ONLY to a host that answered after the outage began (VPN-OWN-542
         probe=alive); a calibrated profile whose episode walk is over has no blind later rounds; uncalibrated = the old paced rounds
  Exec   the executor takes THAT host (Tunnel.switch want=, want_idx) under every hold of _open; ov_main.ovpn_try / ovpn_action
  Trans  VPN-OWN-203 gets probed = the distinct hosts the probe skipped (VPN-OWN-665 lines) in the episode; tried stays real attempts
  Off    with ovprobe_on false (or no probe facts) decide answers exactly as before (the golden / outage / seeds suites run unchanged)"""
import copy
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_ovrun  # noqa: E402
import ov_trans  # noqa: E402
from test_ov_srv import LUA, Twin  # noqa: E402
import test_ov_hold as H  # noqa: E402
import test_ov_trans as T  # noqa: E402

C = ov_codes.code
NOW = 5000
DEAD = {'ok': False, 'gen': 0}
H1, H2, H3 = '198.51.100.1', '198.51.100.2', '198.51.100.3'
CFG = {'bridge': 'on', 'return_primary': 'never', 'fails_needed': 2, 'outage_max': 180, 'test': 'off', 'attempts_per_min': 99,
       'server_order': 'list', 'walk_fresh': 120}
BASE = {'late': False, 'no_penalty': False, 'sessions': 2, 'ovpn_next': {'v1': False}, 'ovpn_wait': {}, 'ovpn_fresh': {},
        'ovpn_untried': {'v1': False}}


def alive(at, rtt=30, port=1194, proto='udp'):
    return {'alive': True, 'at': at, 'rtt_ms': rtt, 'proto': proto, 'port': port}


def tries(ok=(H1, H2, H3), failed=None):
    f = failed or {}
    return {'v1': {h: {'ok': h in ok, 'failed': f.get(h, 0)} for h in (H1, H2, H3)}}


def facts(probe=None, on=True, cal='ok', ok=(H1, H2, H3), failed=None, **k):
    f = dict(BASE, ovprobe_on=on, ovprobe=probe or {}, ovpn_try=tries(ok, failed), ovprobe_req=[])
    if cal is not None:
        f['ovprobe_cal'] = {'v1': cal}
    f.update(k)
    return f


def gstate(dark, warm_ok=None):
    """the pair c1 (H.model: WireGuard t1 de s1 s2 s3 on s1 + OpenVPN v1 h1 h2 h3) with every member dead since `dark`, t1's s1 failed"""
    st = {'fails': {'t1': 5, 'v1': 5}, 'dark': dark, 'dead_since': dark, 'walk_ep': {'t1': dark, 'v1': dark},
          'failed_at': {'t1': {'s1': dark}},
          'stats': {'t1': {'ring': '00000', 'rtt': None, 'ok_since': None}, 'v1': {'ring': '00000', 'rtt': None, 'ok_since': None}}}
    if warm_ok:
        st['warm'] = {'ok': dict(warm_ok)}
    return st


def rstate(dark):
    """gstate with every server of t1's own country tried in this episode: the WireGuard walk is over (the all-dead rounds)"""
    st = gstate(dark)
    st['failed_at'] = {'t1': {'s1': dark, 's2': dark + 1, 's3': dark + 2}}
    return st


def g(ev, key):
    return [e for e in ev if e['code'] == C(key)]


class Guard(Twin):
    """(1) the outage guard takes an OpenVPN host that answered the probe within 900 s"""

    def decide(self, st, f, cfg=None, model=None, now=NOW):
        return self.call('ov_ctl.decide', model or H.model(), st, {'t1': DEAD, 'v1': DEAD}, now, cfg or CFG, True, f)

    def test_the_guard_takes_a_probed_openvpn_host_when_no_wireguard_answered(self):
        # h3 answered 150 s ago (older than the all-dead round window 120 s: the guard, not the round), h2 400 s ago, h1 is dead
        p = {H1: {'alive': False, 'at': NOW - 20, 'rtt_ms': None, 'proto': 'udp', 'port': 1194}, H2: alive(NOW - 400, 25),
             H3: alive(NOW - 150, 40)}
        act, st2 = self.decide(gstate(NOW - 200), facts(p))
        self.assertEqual((act['do'], act['tunnel'], act['guard']), ('server', 'v1', True))
        self.assertEqual(act['probe'], {'host': H2, 'port': 1194, 'proto': 'udp', 'server': 'h2', 'rtt_ms': 25, 'at': NOW - 400})
        self.assertIsNone(act.get('server'))
        self.assertEqual(g(st2['ev'], 'OWN-OUTAGE-GUARD'), [{'code': C('OWN-OUTAGE-GUARD'), 'tunnel': 'v1', 'server': 'h2', 'seconds': 200,
                                                             'rule': 'outage_max', 'probe': 'alive', 'rtt_ms': 25}])
        self.assertNotIn(H2, json.dumps(st2['ev']))  # the journal names the module id, never the address

    def test_a_live_wireguard_server_is_preferred(self):
        act, st2 = self.decide(gstate(NOW - 200, {'s3': NOW - 30}), facts({H2: alive(NOW - 150)}))
        self.assertEqual((act['tunnel'], act['server'], act.get('guard')), ('t1', 's3', True))
        self.assertNotIn('probe', act)

    def test_not_before_outage_max_nor_with_the_bridge_off(self):
        p = {H2: alive(NOW - 150)}
        act, _s = self.decide(gstate(NOW - 179), facts(p))
        self.assertFalse(act.get('guard'))
        self.assertNotIn('probe', act)
        act, _s = self.decide(gstate(NOW - 600), facts(p), cfg=dict(CFG, bridge='off'))
        self.assertFalse(act.get('guard'))

    def test_an_answer_older_than_900_s_or_void_is_no_evidence(self):
        act, _s = self.decide(gstate(NOW - 2000), facts({H2: alive(NOW - 900)}))
        self.assertNotIn('probe', act)
        act, _s = self.decide(gstate(NOW - 2000), facts({H2: alive(NOW - 899)}))
        self.assertEqual(act['probe']['host'], H2)
        # a real login failed there after the answer
        act, _s = self.decide(gstate(NOW - 2000), facts({H2: alive(NOW - 300)}, failed={H2: NOW - 100}))
        self.assertNotIn('probe', act)
        # a failure BEFORE the answer is no reason (the host answered since)
        act, _s = self.decide(gstate(NOW - 2000), facts({H2: alive(NOW - 300)}, failed={H2: NOW - 500}))
        self.assertEqual(act['probe']['host'], H2)
        # an answer from the future (a clock step) is no evidence
        act, _s = self.decide(gstate(NOW - 2000), facts({H2: alive(NOW + 5)}))
        self.assertNotIn('probe', act)

    def test_the_account_pace_and_the_host_hold_still_apply(self):
        """ovpn_try ok False = the executor's own hold / the login gap / the pace forbid a login now: the guard does not take it"""
        act, _s = self.decide(gstate(NOW - 300), facts({H2: alive(NOW - 150), H3: alive(NOW - 160, 90)}, ok=(H1, H3)))
        self.assertEqual(act['probe']['host'], H3)
        act, _s = self.decide(gstate(NOW - 300), facts({H2: alive(NOW - 150)}, ok=()))
        self.assertNotIn('probe', act)

    def test_the_session_budget_and_the_storm_guard_hold_it(self):
        """a guard-taken OpenVPN host is a real login = a try: walk=False (the session budget is never overridden)"""
        st = gstate(NOW - 300)
        act, st2 = self.decide(st, facts({H2: alive(NOW - 150)}, sessions=99))
        self.assertNotIn('probe', act)
        self.assertFalse(g(st2['ev'], 'OWN-OUTAGE-GUARD'))
        st = gstate(NOW - 300)
        st['att'] = [NOW - 10 + i * 0.1 for i in range(5)]
        act, _s = self.decide(st, facts({H2: alive(NOW - 150)}), cfg=dict(CFG, attempts_per_min=5))
        self.assertNotIn('probe', act)

    def test_never_its_own_current_host_nor_one_another_tunnel_stands_on(self):
        p = {H2: alive(NOW - 150, 10), H3: alive(NOW - 150, 50)}
        act, _s = self.decide(gstate(NOW - 300), facts(p, ovpn_host={'v1': H2}))
        self.assertEqual(act['probe']['host'], H3)
        m = H.model()
        m['servers'][0]['host'] = H3  # t1 stands on s1 = the same IP as h3
        act, _s = self.decide(gstate(NOW - 300), facts(p, ovpn_host={'v1': H2}), model=m)
        self.assertNotIn('probe', act)

    def test_calibration_failed_or_the_probe_off_is_the_old_guard(self):
        p = {H2: alive(NOW - 150)}
        for f in (facts(p, cal='bad'), facts(p, on=False)):
            act, _s = self.decide(gstate(NOW - 300), f)
            self.assertNotIn('probe', act)
        # not calibrated: an alive answer is verified by the key itself (HMAC) - it is taken
        act, _s = self.decide(gstate(NOW - 300), facts(p, cal=None))
        self.assertEqual(act['probe']['host'], H2)

    def test_a_pending_login_is_waited_for(self):
        st = gstate(NOW - 300)
        st['pending'] = {'v1': ['restart', '', NOW - 5, 0, 1]}
        act, _s = self.decide(st, facts({H2: alive(NOW - 150)}))
        self.assertNotIn('probe', act)


class Rounds(Twin):
    """(2) every member dead: probe rounds, a real login only on the first host that answers"""
    LATER = {'ovpn_next': {'v1': True}, 'ovpn_untried': {'v1': False}}

    def decide(self, st, f, cfg=None, now=NOW):
        return self.call('ov_ctl.decide', H.model(), st, {'t1': DEAD, 'v1': DEAD}, now, cfg or dict(CFG, bridge='off', test='on'), True, f)

    def test_the_rounds_ask_every_host_and_no_blind_login(self):
        act, _s = self.decide(rstate(NOW - 100), facts({}, **self.LATER))
        self.assertEqual(act['ovprobe_req'], [H1, H2, H3])
        self.assertFalse(act['do'] == 'server' and act.get('tunnel') == 'v1')  # the blind later round of v1 is replaced by the probe
        self.assertTrue(act['all_dead'])
        # the old behaviour without the probe: v1's later round is a blind login
        old, _s = self.decide(rstate(NOW - 100), dict(BASE, **self.LATER))
        self.assertEqual((old['do'], old['tunnel']), ('server', 'v1'))
        self.assertNotIn('probe', old)

    def test_the_request_is_appended_in_place_and_paced(self):
        f = facts({H1: alive(NOW - 30), H2: {'alive': False, 'at': NOW - 59, 'proto': 'udp', 'port': 1194},
                   H3: {'alive': False, 'at': NOW - 60, 'proto': 'udp', 'port': 1194}}, **self.LATER)
        f['ovprobe_req'] = [H3]  # another member asked for it already this tick
        act, _s = ov_ctl.decide(H.model(), rstate(NOW - 100), {'t1': DEAD, 'v1': DEAD}, NOW, dict(CFG, bridge='off', test='on'), True, f)
        self.assertEqual(f['ovprobe_req'], [H3])  # h1 answered 30 s ago, h2 59 s ago: not again yet; h3 asked already
        self.assertEqual((act['do'], act['tunnel'], act['probe']['host'], act.get('test')), ('server', 'v1', H1, True))
        f = facts({H2: {'alive': False, 'at': NOW - 59, 'proto': 'udp', 'port': 1194},
                   H3: {'alive': False, 'at': NOW - 60, 'proto': 'udp', 'port': 1194}}, **self.LATER)
        act, _s = ov_ctl.decide(H.model(), rstate(NOW - 100), {'t1': DEAD, 'v1': DEAD}, NOW, dict(CFG, bridge='off', test='on'), True, f)
        self.assertEqual(f['ovprobe_req'], [H1, H3])  # h2 was asked 59 s ago: not yet; h3 60 s ago: again
        self.assertEqual(act['ovprobe_req'], [H1, H3])

    def test_the_first_host_that_answers_is_logged_in(self):
        st = rstate(NOW - 100)
        act, st2 = self.decide(st, facts({H2: alive(NOW - 20, 80), H3: alive(NOW - 10, 30)}, **self.LATER))
        self.assertEqual((act['do'], act['tunnel'], act['probe']['host'], act['probe']['server'], act['test']),
                         ('server', 'v1', H3, 'h3', True))
        self.assertEqual(g(st2['ev'], 'OWN-TEST-ANSWER'), [{'code': C('OWN-TEST-ANSWER'), 'tunnel': 'v1', 'server': 'h3', 'seconds': 100,
                                                           'probe': 'alive'}])

    def test_an_answer_before_the_outage_or_two_rounds_old_is_not_taken(self):
        for at in (NOW - 101, NOW - 120):  # before dead_since (NOW - 100) / older than 2 rounds
            st = rstate(NOW - 200 if at == NOW - 120 else NOW - 100)
            act, _s = self.decide(st, facts({H2: alive(at)}, **self.LATER))
            self.assertNotIn('probe', act)

    def test_a_held_host_waits_for_the_account(self):
        act, _s = self.decide(rstate(NOW - 100), facts({H2: alive(NOW - 10)}, ok=(H1,), **self.LATER))
        self.assertNotIn('probe', act)
        self.assertFalse(act['do'] == 'server' and act.get('tunnel') == 'v1')

    def test_uncalibrated_keeps_the_paced_later_rounds(self):
        act, _s = self.decide(rstate(NOW - 100), facts({}, cal=None, **self.LATER))
        self.assertEqual((act['do'], act['tunnel']), ('server', 'v1'))  # the old blind round (a silence proves nothing)
        self.assertNotIn('probe', act)
        self.assertEqual(act['ovprobe_req'], [H1, H2, H3])  # the probe still asks: an answer would calibrate it
        act, _s = self.decide(rstate(NOW - 100), facts({}, cal='bad', **self.LATER))
        self.assertEqual((act['do'], act['tunnel']), ('server', 'v1'))
        self.assertNotIn('ovprobe_req', act)  # a calibration-failed profile is never probed

    def test_server_first_off_keeps_the_paced_later_rounds(self):
        """Nano -111 R1 (golden rule): server_first 'off' - the probe rounds do not run (decide), so the later rounds are never
        silenced: every dead OpenVPN member still gets its paced attempt (calibrated probe, all dead, the episode walked). The OpenVPN
        member carries the pair (its repair comes first): before the fix it got NO attempt (the WireGuard restart went instead)"""
        cfg = dict(CFG, bridge='off', test='on', server_first='off')
        m = H.model()
        m['channels'][0]['active'] = 'v1'
        for p in ({}, {H2: alive(NOW - 10)}):
            old = self.call('ov_ctl.decide', m, rstate(NOW - 100), {'t1': DEAD, 'v1': DEAD}, NOW, cfg, True, dict(BASE, **self.LATER))[0]
            act = self.call('ov_ctl.decide', m, rstate(NOW - 100), {'t1': DEAD, 'v1': DEAD}, NOW, cfg, True, facts(p, **self.LATER))[0]
            self.assertEqual((act['do'], act['tunnel'], act['code']), ('server', 'v1', C('OWN-SERVER-CHANGE')))
            self.assertNotIn('probe', act)
            self.assertNotIn('ovprobe_req', act)
            self.assertEqual(act, old)  # exactly the paced later round of the probe off
        # server_first on: the same state is the probe round (no blind login)
        act, _s = self.decide(rstate(NOW - 100), facts({}, **self.LATER), dict(cfg, server_first='on'))
        self.assertFalse(act['do'] == 'server' and act.get('tunnel') == 'v1')
        self.assertEqual(act['ovprobe_req'], [H1, H2, H3])

    def test_an_open_episode_walk_is_not_silenced(self):
        """the episode walk (untried hosts) is the walk's own business (the skip of probe-dead hosts, agent B): not quiet"""
        act, _s = self.decide(rstate(NOW - 100), facts({}, ovpn_next={'v1': True}, ovpn_untried={'v1': True}))
        self.assertEqual((act['do'], act['tunnel']), ('server', 'v1'))

    def test_a_live_wireguard_answer_of_the_test_goes_first(self):
        st = rstate(NOW - 100)
        st['warm'] = {'ok': {'s3': NOW - 5}}
        act, _s = self.decide(st, facts({H2: alive(NOW - 10)}, **self.LATER))
        self.assertEqual((act['tunnel'], act['server'], act.get('test')), ('t1', 's3', True))


class Off(Twin):
    """ovprobe_on false / no probe facts: decide answers exactly as before (no request, no probe action)"""

    def test_off_is_identical(self):
        p = {H1: alive(NOW - 10), H2: alive(NOW - 150), H3: alive(NOW - 400)}
        for st0, cfg, extra in ((gstate(NOW - 200), CFG, {}), (gstate(NOW - 100), dict(CFG, bridge='off', test='on'), Rounds.LATER),
                                (gstate(NOW - 300, {'s3': NOW - 30}), CFG, {})):
            old = self.call('ov_ctl.decide', H.model(), st0, {'t1': DEAD, 'v1': DEAD}, NOW, cfg, True, dict(BASE, **extra))
            new = self.call('ov_ctl.decide', H.model(), st0, {'t1': DEAD, 'v1': DEAD}, NOW, cfg, True, facts(p, on=False, **extra))
            self.assertEqual(new, old)
            self.assertNotIn('ovprobe_req', new[0])


class Exec(Twin):
    """the executor takes the probed host (Tunnel.switch want=, want_idx) - the probed port + protocol first; a host switched off is none"""
    E = {'id': 'v1', 'kind': 'ovpn', 'servers': [{'host': H1, 'port': 1194, 'proto': 'udp', 'id': 'h1'},
                                                 {'host': H2, 'port': 443, 'proto': 'tcp', 'id': 'h2'},
                                                 {'host': H2, 'port': 1194, 'proto': 'udp', 'id': 'h2u'},
                                                 {'host': H3, 'port': 1194, 'proto': 'udp', 'id': 'h3', 'enabled': False}]}

    def test_want_idx_prefers_the_probed_port_and_protocol(self):
        self.assertEqual(self.call('ov_ovrun.want_idx', self.E, {'host': H2, 'port': 1194, 'proto': 'udp'}), 2)
        self.assertEqual(self.call('ov_ovrun.want_idx', self.E, {'host': H2, 'port': 8443, 'proto': 'tcp'}), 1)
        self.assertEqual(self.call('ov_ovrun.want_idx', self.E, {'host': H2}), 1)
        self.assertIsNone(self.call('ov_ovrun.want_idx', self.E, {'host': '192.0.2.9'}))
        self.assertIsNone(self.call('ov_ovrun.want_idx', self.E, {'host': H3}))  # switched off by the owner


def walk_want(n, steps, waits):
    """The executor over a scripted I/O (test_ov_small84 'walk', both twins): steps [now, ep, want | None] -> (answers, 290 lines)."""
    import test_ov_small84 as W
    c = W.case(n, {'wait': waits, 'probe': []}, steps)
    c['cfg'] = {'stops': {}}
    for i, s in enumerate(c['entry']['servers']):
        s.update(proto='udp', port=1194, host='203.0.113.%d' % (20 + i))
    io = W.ov_ovrun.FakeIO(copy.deepcopy(c['script']))
    logs = []
    t = W.ov_ovrun.Tunnel(copy.deepcopy(c['entry']), c['table'], None, c['run'], c['target'], io=io, cfg=copy.deepcopy(c['cfg']),
                          log=lambda code, fields: logs.append([code, dict(fields)]))
    got = []
    for now, ep, want in steps:
        t.ep = ep
        may = t.may_host(want['host'], now)[0] if want else None
        r = t.switch(now, want=want)
        got.append({'ok': r.get('ok'), 'code': r.get('code'), 'wait': r.get('wait') is True, 'retry_at': r.get('retry_at'), 'may': may})
    tries = [x[1] for x in json.loads(json.dumps(logs)) if x[0] == C('OWN-OVPN-HOST-TRY')]
    if W.LUA:
        lua = W.lua_case(dict(c, op='walk'))
        norm = [{'ok': x.get('ok'), 'code': x.get('code'), 'wait': x.get('wait') is True, 'retry_at': x.get('retry_at'), 'may': x.get('may')}
                for x in lua['res']]
        assert norm == got, 'Lua twin differs: %s / %s' % (norm, got)
        assert [x[1] for x in lua['logs'] if x[0] == C('OWN-OVPN-HOST-TRY')] == tries, 'Lua twin 290 lines differ'
    return got, tries


class ExecWalk(unittest.TestCase):
    """Tunnel.switch(want=) logs in THAT host under every hold of _open; may_host = the same check without a change (both twins)"""

    def test_the_probed_host_is_the_attempt_and_the_holds_stay(self):
        import ov_ovpn
        import test_ov_small84 as W
        gap = ov_ovpn.CFG['login_gap']
        h3 = {'host': '203.0.113.22', 'port': 1194, 'proto': 'udp'}
        got, tries = walk_want(4, [[1000, 1000, h3], [1010, 1000, h3], [1010, 1000, {'host': '192.0.2.9'}],
                                   [1000 + gap, 1000, {'host': '203.0.113.23', 'port': 1194, 'proto': 'udp'}]], [W.TLS, W.TLS])
        self.assertEqual([x['server'] for x in tries], ['h3', 'h4'])  # the probed hosts, not the walk order (h1 first)
        self.assertEqual((got[0]['may'], got[0]['ok'], got[0]['wait']), (True, False, False))  # a real attempt (it failed: TLS)
        self.assertEqual((got[1]['may'], got[1]['ok'], got[1]['wait']), (False, False, True))  # held: no attempt
        self.assertEqual((got[2]['code'], got[2]['wait']), (C('OWN-OVPN-NO-CANDIDATE'), True))  # a host the module has not: nothing
        self.assertEqual((got[3]['may'], got[3]['wait']), (True, False))  # after the login gap the next probed host


class Daemon(unittest.TestCase):
    """ov_main: the fact ovpn_try (Tunnel.may_host per host the owner left on, the last failure) - both twins (ov_driver_probeguard111.lua);
    ovpn_action hands act['probe'] to Tunnel.switch(want=) (ExecWalk covers the executor's side)"""

    def case(self):
        import test_ov_small84 as W
        c = W.case(3, {'wait': [W.TLS], 'probe': []}, [])
        c['cfg'] = {'stops': {}}
        for i, s in enumerate(c['entry']['servers']):
            s.update(proto='udp', port=1194, host='203.0.113.%d' % (20 + i))
        c['entry']['servers'][2]['enabled'] = False
        return c

    def run_py(self, c, steps):
        import types
        import ov_main
        import ov_ovpn
        import test_ov_small84 as W
        t = W.ov_ovrun.Tunnel(copy.deepcopy(c['entry']), c['table'], None, c['run'], c['target'], io=W.ov_ovrun.FakeIO(c['script']),
                              cfg=copy.deepcopy(c['cfg']), log=lambda code, fields: None)
        app = types.SimpleNamespace(_ov={'v1': t})
        out = []
        for s in steps:
            if s.get('soft'):
                t.st = ov_ovpn.soft_failed(t.st, s['soft']['host'], s['soft']['at'], None, {'wan_up': True})[0]
            if s.get('last'):
                t.st['last'] = s['last']
            out.append(ov_main.App.ovpn_try(app, s['now']))
        return json.loads(json.dumps(out))

    def test_ovpn_try_both_twins(self):
        import os
        import subprocess
        c = self.case()
        steps = [{'now': 1000}, {'now': 1000, 'soft': {'host': '203.0.113.20', 'at': 990}, 'last': 990}]
        got = self.run_py(c, steps)
        self.assertEqual(got[0], {'v1': {'203.0.113.20': {'ok': True, 'failed': 0}, '203.0.113.21': {'ok': True, 'failed': 0}}})
        # h1 failed at 990 and the account logged in at 990: the login gap holds every host; h3 is switched off (never listed)
        self.assertEqual(got[1], {'v1': {'203.0.113.20': {'ok': False, 'failed': 990}, '203.0.113.21': {'ok': False, 'failed': 0}}})
        if LUA:
            r = subprocess.run([LUA, str(HERE / 'ov_driver_probeguard111.lua'), str(PKG / 'lua')], input=json.dumps(dict(c, steps=steps)),
                               capture_output=True, text=True, encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'), timeout=120)
            self.assertEqual(r.returncode, 0, r.stderr[-1500:])
            self.assertEqual(json.loads(r.stdout.strip().splitlines()[-1]), got)

    def test_a_test_double_without_the_check_takes_no_host(self):
        import types
        import ov_main
        app = types.SimpleNamespace(_ov={'v1': types.SimpleNamespace(entry=self.case()['entry'], st={})})
        self.assertFalse(ov_main.App.ovpn_try(app, 1000)['v1']['203.0.113.20']['ok'])


SKIP = 'OWN-OVPN-PROBE-SKIP'


class Trans(T.Twin):
    """(3) VPN-OWN-203 probed: the distinct OpenVPN hosts the probe skipped (VPN-OWN-665) in the episode; tried = real attempts only.
    The code row 665 belongs to the ovprobe branch (agent A): until it is merged the Python run injects a stand-in row and the Lua replay
    is skipped (after the merge both twins run)."""

    def setUp(self):
        self.injected = SKIP not in ov_codes.BY_KEY
        if self.injected:
            ov_codes.CODES['VPN-OWN-665'] = {'number': '005-015-665', 'key': SKIP, 'class': 'info', 'ru': '-', 'en': '-'}
            ov_codes.BY_KEY[SKIP] = 'VPN-OWN-665'

    def tearDown(self):
        if self.injected:
            ov_codes.CODES.pop('VPN-OWN-665', None)
            ov_codes.BY_KEY.pop(SKIP, None)

    def seq(self, steps):
        if self.injected:
            return T.run_py(steps)
        return super().seq(steps)

    def skip(self, n, t, server):
        return {'e': ov_codes.BY_KEY[SKIP], 'n': n, 't': t, 'f': [['server', server], ['state', 'dead'], ['tunnel', 'v1']]}

    def test_203_counts_the_hosts_the_probe_skipped(self):
        V = dict(carrier='v1', v1='h9')
        r = self.seq([T.O(100, **V), T.O(102, ok=False, **V), T.E('OWN-PROBE-FAIL', 102, 102.1, tunnel='v1'),
                      self.skip(103, 103.1, 'h1'), self.skip(103, 103.2, 'h2'), self.skip(110, 110.1, 'h1'),  # h1 twice = one host
                      T.A(112, 112.1, 'v1', 'h3', 1, True), T.O(120, carrier='v1', v1='h3')])
        self.assertEqual(len(r['recs']), 1)
        self.one(r['recs'][0], kind='server-change', tried=1, tried_ovpn=1, tried_wg=0, probed=2)
        f = dict(ov_trans.fields(r['recs'][0]))
        self.assertEqual((f['tried'], f['probed']), (1, 2))
        names = [x[0] for x in ov_trans.fields(r['recs'][0])]
        self.assertEqual(names[names.index('tried_ovpn') + 1], 'probed')

    def test_no_skip_no_field(self):
        V = dict(carrier='v1', v1='h9')
        r = self.seq([T.O(100, **V), T.O(102, ok=False, **V), T.E('OWN-PROBE-FAIL', 102, 102.1, tunnel='v1'),
                      T.A(112, 112.1, 'v1', 'h3', 1, True), T.O(120, carrier='v1', v1='h3')])
        self.assertNotIn('probed', r['recs'][0])
        self.assertNotIn('probed', [x[0] for x in ov_trans.fields(r['recs'][0])])

    def test_a_skip_of_a_member_not_walked_and_without_a_transition_is_not_counted(self):
        r = self.seq([T.O(100), self.skip(101, 101.1, 'h1'), T.O(102, ok=False), T.E('OWN-PROBE-FAIL', 102, 102.1, tunnel='t1'),
                      self.skip(103, 103.1, 'h2'),  # v1 is not walked (t1 failed, its walk is not over)
                      T.E('OWN-SERVER-CHANGE', 104, 106, tunnel='t1', server='s2', phase='COMMITTED'), T.O(108, t1='s2')])
        self.assertNotIn('probed', r['recs'][0])

    def test_the_summary_keeps_it(self):
        sm = ov_trans.summary_new()
        rec = {'kind': 'server-change', 'channel': 'c1', 'from': 'v1', 'from_server': 'h9', 'from_proto': 'ovpn', 'to': 'v1',
               'to_server': 'h3', 'to_proto': 'ovpn', 'ds': 180, 'tried': 1, 'tried_wg': 0, 'tried_ovpn': 1, 'probed': 2, 'bridge': 0,
               'wan': 0, 'leave': 0, 'again': 0}
        ov_trans.add(sm, rec, 1764150000)
        self.assertEqual(sm['recent'][-1]['p'], 2)
        self.assertEqual(ov_trans.summary_clean(json.loads(json.dumps(sm)))['recent'][-1]['p'], 2)
        rec2 = dict(rec)
        rec2.pop('probed')
        ov_trans.add(sm, rec2, 1764150001)
        self.assertNotIn('p', sm['recent'][-1])


if __name__ == '__main__':
    unittest.main()
