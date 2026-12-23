# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-112 outage (branch fix/a12-110-outage, two owner requirements of 30.11). Every pure call is replayed on the Lua twin
(Twin, ov_driver_srv.lua); App.test_step on both twins (ov_driver_test110.lua); the stateful harness ov_stateful110.py (I-OUTAGE, I-G1/G5 =
trace_conform G-WG / G-OV, the Lua replay of a guard run).
  A  (owner 30.11 ~18:50: «Убрать 30-минутную паузу OpenVPN. Если за 10 минут можно 3 сервера проверить - каждые 3 минуты проверяем»)
     the hold of a failed OpenVPN host (rule ovpn_soft_backoff = the page key ovpn_fail_hold) is 180 s by default (60..1800); a single host's
     calm retry ovpn_self_retry is never longer; the walk memory of ONE episode stays (each host once per walk - the golden rule), a NEW
     round takes a failed host again after the hold; the login pace, the refusal pause, the kill pause, the session budget, failed_memory
     and the WireGuard block_steps are unchanged.                                                                         -> Hold
  B  (owner 30.11 ~18:55: «не должно быть ситуации, когда больше 3 минут нет интернета при том, что реально серверы живые»; the bridge on)
     the outage guard: the LAN dark >= outage_max s (180; WAN-down time never counts) while a server of a member of the pair answered a
     check within walk_fresh s and did not fail since -> the LAN goes there at once (a fresh change, VPN-OWN-543; the other member carries
     like a bridge, VPN-OWN-175); the continuous test goes on BESIDE a real WireGuard walk step (only the step's own server is kept out).
                                                                                                   -> Guard, Beside, Outage (I-OUTAGE), Lanes"""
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
import ov_main  # noqa: E402
import ov_model  # noqa: E402
import ov_ovpn  # noqa: E402
import ov_stops  # noqa: E402
from test_ov_srv import LUA, Twin, wg  # noqa: E402
import ov_stateful110 as S  # noqa: E402
import test_ov_hold as H  # noqa: E402
from test_ov_bridgeend110 import pair_wg, run_app_py, run_app_lua, norm_app  # noqa: E402

C = ov_codes.code
NOW = 5000
DEAD = {'ok': False, 'gen': 0}
LIVE = {'ok': True, 'rtt': 20, 'gen': 0}
CFG = {'bridge': 'on', 'return_primary': 'never', 'fails_needed': 2, 'outage_max': 180, 'test': 'off', 'attempts_per_min': 99,
       'server_order': 'list', 'walk_fresh': 120}
FACTS = {'late': False, 'no_penalty': False, 'sessions': 2, 'ovpn_next': {'v1': False}, 'ovpn_wait': {}, 'ovpn_fresh': {},
         'ovpn_untried': {'v1': False}}


def entry(*hosts):
    return {'servers': [{'host': h, 'port': 1194, 'proto': 'udp'} for h in hosts]}


class Hold(Twin):
    """A: the hold of a failed OpenVPN host"""

    def test_defaults_and_the_unchanged_rules(self):
        self.assertEqual(ov_stops.val('ovpn_soft_backoff'), [180])
        self.assertEqual(ov_ovpn.CFG['soft_backoff'], [180])
        self.assertEqual(self.call('ov_ovpn.fail_hold', None), 180)
        # unchanged (owner 30.11): the login pace, the refusal pause, the kill pause, the session budget, the walk memory, the WireGuard block
        self.assertEqual((ov_stops.val('ovpn_login_pace'), ov_ovpn.CFG['login_window']), (6, 600))  # owner 30.11 ~22:15: the pace stays 6 (the owner decides)
        self.assertEqual(ov_stops.val('ovpn_auth_pause'), [300, 600, 1200, 1800])
        self.assertEqual((ov_stops.val('ovpn_kill_pause'), ov_stops.val('session_budget')), (60, 10))
        self.assertEqual((ov_stops.val('failed_memory'), ov_stops.val('block_steps'), ov_ctl.CFG['block_steps']), (1800, [1800], [1800]))
        self.assertEqual(ov_stops.val('ovpn_self_retry'), [120, 300, 600, 1200, 1800])

    def test_the_page_key_ovpn_fail_hold(self):
        self.assertEqual(self.call('ov_ovpn.page_view', {})['ovpn_fail_hold'], 180)
        self.assertEqual(self.call('ov_ovpn.page_set', {'login_gap': 90}, 'ovpn_fail_hold', 300), {'login_gap': 90, 'soft_backoff': [300]})
        self.assertIsNone(self.call('ov_ovpn.page_set', {}, 'ovpn_fail_hold', 59))
        self.assertIsNone(self.call('ov_ovpn.page_set', {}, 'ovpn_fail_hold', 1801))
        self.assertEqual(self.call('ov_ovpn.page_view', {'soft_backoff': [600]})['ovpn_fail_hold'], 600)
        self.assertEqual(ov_ovpn.PAGE['ovpn_fail_hold'], ('soft_backoff', 60, 1800))
        self.assertEqual(ov_main.stops_now(dict(ov_main.SETTINGS))['ovpn_soft_backoff'], [180])

    def test_a_failed_host_waits_180_s_not_30_min(self):
        st, ev = self.call('ov_ovpn.soft_failed', {}, '10.8.0.1', 100, None, {'wan_up': True})
        self.assertEqual((ev['code'], ev['retry_at']), (C('OWN-OVPN-HOST-PAUSE'), 280))
        ok = self.call('ov_ovpn.may_try', st, '10.8.0.1', 279, None, {'ep': 50})
        self.assertEqual(ok, [False, C('OWN-OVPN-HOST-PAUSE'), 280])
        self.assertEqual(self.call('ov_ovpn.may_try', st, '10.8.0.1', 280, None, {'ep': 50}), [True, None, None])
        # the owner's value (the page): 600 s
        st, ev = self.call('ov_ovpn.soft_failed', {}, '10.8.0.1', 100, {'soft_backoff': [600]}, {'wan_up': True})
        self.assertEqual(ev['retry_at'], 700)
        self.assertFalse(self.call('ov_ovpn.may_try', st, '10.8.0.1', 699, {'soft_backoff': [600]}, {'ep': 50})[0])

    def test_one_walk_still_tries_each_host_once(self):
        """the golden rule G1/G5: inside the episode the failed host stays tried (an untried one first, whatever the hold says); a NEW
        round (every host tried) takes the longest failed first once its 180-s hold is over"""
        e = entry('10.8.0.1', '10.8.0.2', '10.8.0.3')
        st = self.call('ov_ovpn.soft_failed', {}, '10.8.0.1', 100, None, {'wan_up': True})[0]
        self.assertTrue(self.call('ov_ovpn.tried', st, '10.8.0.1', 100 + 2000, 50))  # the whole episode (beyond failed_memory)
        self.assertEqual(self.call('ov_ovprof.pick', e, 0, st, 400, None, {'ep': 50})[0], 1)  # the untried 10.8.0.2 first
        st = self.call('ov_ovpn.soft_failed', st, '10.8.0.2', 130, None, {'wan_up': True})[0]
        st = self.call('ov_ovpn.soft_failed', st, '10.8.0.3', 160, None, {'wan_up': True})[0]
        self.assertIsNone(self.call('ov_ovprof.pick', e, 2, st, 279, None, {'ep': 50})[0])  # every host held: the walk waits
        self.assertEqual(self.call('ov_ovprof.pick', e, 2, st, 280, None, {'ep': 50})[0], 0)  # the new round: the longest failed first

    def test_the_single_host_retry_is_never_longer_than_the_hold(self):
        e = entry('10.8.0.9')
        st = {}
        for t in (100, 300, 500, 700):  # four failures within the soft window: self_retry step 4 = 1200 s
            st = self.call('ov_ovpn.soft_failed', st, '10.8.0.9', t, None, {'wan_up': True})[0]
        self.assertEqual(st['soft']['10.8.0.9'][0], 4)
        self.assertIsNone(self.call('ov_ovprof.pick', e, 0, st, 879, None, {'ep': 50})[0])
        self.assertEqual(self.call('ov_ovprof.pick', e, 0, st, 880, None, {'ep': 50})[0], 0)  # 700 + 180, never 700 + 1200
        # the first step stays the calm 120 s
        st1 = self.call('ov_ovpn.soft_failed', {}, '10.8.0.9', 100, None, {'wan_up': True})[0]
        self.assertEqual(self.call('ov_ovprof.pick', e, 0, st1, 220, None, {'ep': 50})[0], 0)

    def test_the_account_pacing_still_holds_the_new_round(self):
        st = self.call('ov_ovpn.soft_failed', {}, '10.8.0.1', 100, None, {'wan_up': True})[0]
        st['logins'] = [250 + 10 * i for i in range(6)]  # six logins within 10 minutes (the pace)
        st['last'] = 300
        ok = self.call('ov_ovpn.may_try', st, '10.8.0.1', 480, None, {'ep': 50})
        self.assertEqual(ok[:2], [False, C('OWN-OVPN-LOGIN-PACE')])



def gstate(dark, warm_ok=None, failed=None, fails=None):
    """the pair c1 (H.model: WireGuard t1 de s1 s2 s3 on s1 + OpenVPN v1) with every member dead since `dark`"""
    st = {'fails': fails or {'t1': 5, 'v1': 5}, 'dark': dark, 'dead_since': dark, 'walk_ep': {'t1': dark, 'v1': dark},
          'failed_at': {'t1': dict({'s1': dark}, **(failed or {}))},
          'stats': {'t1': {'ring': '00000', 'rtt': None, 'ok_since': None}, 'v1': {'ring': '00000', 'rtt': None, 'ok_since': None}}}
    if warm_ok:
        st['warm'] = {'ok': dict(warm_ok)}
    return st


class Guard(Twin):
    """B: the outage guard in ov_ctl.decide (both twins)"""

    def decide(self, st, probes=None, now=NOW, cfg=None, wan=True, model=None, facts=None):
        return self.call('ov_ctl.decide', model or H.model(), st, probes or {'t1': DEAD, 'v1': DEAD}, now, cfg or CFG, wan, facts or FACTS)

    def test_the_guard_takes_a_recent_answer_after_outage_max(self):
        act, st2 = self.decide(gstate(NOW - 200, {'s3': NOW - 30}))
        self.assertEqual((act['do'], act['tunnel'], act['server']), ('server', 't1', 's3'))
        self.assertTrue(act['fresh'] and act['guard'])
        g = [e for e in st2['ev'] if e['code'] == C('OWN-OUTAGE-GUARD')]
        self.assertEqual(g, [{'code': C('OWN-OUTAGE-GUARD'), 'tunnel': 't1', 'server': 's3', 'seconds': 200, 'rule': 'outage_max'}])
        self.assertEqual(st2['dark'], NOW - 200)
        self.assertEqual(C('OWN-OUTAGE-GUARD'), 'VPN-OWN-543')

    def test_no_guard_before_outage_max(self):
        act, st2 = self.decide(gstate(NOW - 179, {'s3': NOW - 30}))
        self.assertEqual((act['do'], act['server']), ('server', 's2'))  # the walk in the list order
        self.assertFalse(act.get('guard'))
        self.assertFalse([e for e in st2['ev'] if e['code'] == C('OWN-OUTAGE-GUARD')])

    def test_no_guard_with_the_bridge_off_and_no_clock(self):
        act, st2 = self.decide(gstate(NOW - 600, {'s3': NOW - 30}), cfg=dict(CFG, bridge='off'))
        self.assertEqual(act['server'], 's2')
        self.assertNotIn('dark', st2)

    def test_the_stop_rules_switch_it_off(self):
        act, st2 = self.decide(gstate(NOW - 600, {'s3': NOW - 30}), cfg=dict(CFG, stops={'master': 'on', 'rules': {'outage_max': False}}))
        self.assertEqual(act['server'], 's2')
        self.assertNotIn('dark', st2)
        act, _st = self.decide(gstate(NOW - 600, {'s3': NOW - 30}), cfg=dict(CFG, outage_max=0))  # the controller's own default
        self.assertEqual(act['server'], 's2')

    def test_an_old_answer_or_a_failure_after_it_is_no_evidence(self):
        act, _s = self.decide(gstate(NOW - 600, {'s3': NOW - 121}))  # older than walk_fresh
        self.assertEqual((act['server'], act.get('guard')), ('s2', None))
        act, _s = self.decide(gstate(NOW - 600, {'s3': NOW - 30}, {'s3': NOW - 10}))  # failed after its answer
        self.assertEqual((act['server'], act.get('guard')), ('s2', None))

    def test_the_dark_clock_starts_at_the_first_miss_and_ends_with_an_answer(self):
        st = gstate(NOW, fails={'t1': 0, 'v1': 0})
        st.pop('dark')
        _a, st2 = self.decide(st)
        self.assertEqual(st2['dark'], NOW)
        _a, st3 = self.decide(st2, {'t1': LIVE, 'v1': DEAD}, NOW + 1)
        self.assertNotIn('dark', st3)

    def test_wan_down_time_never_counts(self):
        st = gstate(NOW - 150, {'s3': NOW - 30})
        _a, st = self.decide(st, now=NOW, wan=False)
        self.assertEqual(st['dark_wd'], NOW)
        st['warm']['ok']['s3'] = NOW + 90
        act, st = self.decide(st, now=NOW + 100)  # the WAN back: 150 s dark, the 100 s without the WAN do not count
        self.assertEqual(st['dark'], NOW - 50)
        self.assertNotIn('dark_wd', st)
        self.assertFalse(act.get('guard'))
        st['fails'] = {'t1': 5, 'v1': 5}
        act, st = self.decide(st, now=NOW + 130)
        self.assertEqual((act['server'], act.get('guard')), ('s3', True))

    def test_never_the_wan(self):
        act, _s = self.decide(gstate(NOW - 900))  # dark long, nothing known alive: the walk / the kill switch, never GL
        self.assertNotEqual(act['do'], 'gl-restore')
        self.assertFalse(act.get('guard'))

    def test_the_other_member_carries_like_a_bridge(self):
        """pair_wg: t1 (carrier, primary, dead on s1) + t2 (dead on s4); t2's s5 answered the check: the guard changes t2 to s5, and when
        t2 answers the LAN goes there as a bridge (VPN-OWN-175) - t1's walk goes on behind it"""
        m = pair_wg()
        fx = {'late': False, 'no_penalty': False, 'sessions': 2}
        st = {'fails': {'t1': 5, 't2': 5}, 'dark': NOW - 200, 'dead_since': NOW - 200, 'walk_ep': {'t1': NOW - 200, 't2': NOW - 200},
              'failed_at': {'t1': {'s1': NOW - 200, 's2': NOW - 150}}, 'warm': {'ok': {'s5': NOW - 20}}}
        act, st2 = self.decide(st, {'t1': DEAD, 't2': DEAD}, model=m, facts=fx)
        self.assertEqual((act['do'], act['tunnel'], act['server'], act.get('guard')), ('server', 't2', 's5', True))
        st2 = self.call('ov_ctl.start_pending', st2, act, NOW, CFG)
        m2 = ov_model.apply_server(m, 't2', 's5')
        st2['ev'] = []
        act, st3 = self.decide(st2, {'t1': DEAD, 't2': {'ok': True, 'rtt': 20}}, NOW + 1, model=m2, facts=fx)
        self.assertEqual((act['do'], act['tunnel'], act.get('bridge'), act['code']), ('switch', 't2', 'start', C('OWN-BRIDGE')))


class LateRound(Twin):
    """a12-111 lateround (owner 01.12 ~07:00; ~08:00: every OpenVPN timing ON HOLD - the setting exists, its default 0 = off as before): a
    LATER round's login (the host tried in this episode) outside the continuous test at most once per ovpn.later_gap s after the account's
    last login. Every call is replayed on the Lua twin."""

    def st(self):
        st = self.call('ov_ovpn.soft_failed', {}, '10.8.0.1', 100, None, {'wan_up': True})[0]
        st['logins'], st['last'] = [250], 250
        return st

    def test_the_default_is_off(self):
        self.assertEqual((ov_stops.val('ovpn_later_round'), ov_ovpn.CFG['later_gap']), (0, 0))
        self.assertEqual(self.call('ov_ovpn.may_try', self.st(), '10.8.0.1', 380, None, {'ep': 50}), [True, None, None])
        self.assertEqual(self.call('ov_ovpn.page_view', {})['ovpn_later_round'], 0)

    def test_180_spaces_a_later_round_only(self):
        cfg = {'later_gap': 180}
        self.assertEqual(self.call('ov_ovpn.may_try', self.st(), '10.8.0.1', 429, cfg, {'ep': 50}), [False, C('OWN-OVPN-HOST-PAUSE'), 430])
        self.assertEqual(self.call('ov_ovpn.may_try', self.st(), '10.8.0.1', 430, cfg, {'ep': 50}), [True, None, None])
        self.assertEqual(self.call('ov_ovpn.may_try', self.st(), '10.8.0.2', 380, cfg, {'ep': 50}), [True, None, None])  # untried: the walk
        self.assertTrue(self.call('ov_ovpn.may_try', self.st(), '10.8.0.1', 380, cfg, {'ep': 50, 'testing': True})[0])  # the test's spread
        off = dict(cfg, stops={'master': 'on', 'rules': {'ovpn_later_round': False}})
        self.assertTrue(self.call('ov_ovpn.may_try', self.st(), '10.8.0.1', 380, off, {'ep': 50})[0])  # the rule switched off

    def test_the_page_key(self):
        self.assertEqual(ov_ovpn.PAGE['ovpn_later_round'], ('later_gap', 0, 1800))
        self.assertEqual(self.call('ov_ovpn.page_set', {}, 'ovpn_later_round', 180), {'later_gap': 180})
        self.assertEqual(self.call('ov_ovpn.page_set', {}, 'ovpn_later_round', 0), {'later_gap': 0})
        self.assertIsNone(self.call('ov_ovpn.page_set', {}, 'ovpn_later_round', 1801))
        self.assertEqual(ov_main.stops_now(dict(ov_main.SETTINGS))['ovpn_later_round'], 0)


class Seed590(Twin):
    """a12-110 seed590 (Fable stage 5: the stateful seed 590, HS_TEST_NIGHTLY=1, G-OV on the -111 tree): the walk-end latch (ovdone) of an
    OpenVPN member WITHOUT a failure episode (a dead reserve) ends when the member answers - its next death is a new walk whose end is said
    again. A member with an episode keeps its latch (the episode key decides). Every call is replayed on the Lua twin."""

    def test_an_answer_of_a_member_without_an_episode_ends_its_latch(self):
        m = H.model()
        st = {'fails': {'t1': 0, 'v1': 0}, 'ovdone': {'v1': 201}}
        _a, st2 = self.call('ov_ctl.decide', m, st, {'t1': LIVE, 'v1': LIVE}, NOW, CFG, True, FACTS)
        self.assertNotIn('ovdone', st2)
        st = {'fails': {'t1': 0, 'v1': 0}, 'ovdone': {'v1': 201}, 'walk_ep': {'v1': NOW - 30}}
        _a, st2 = self.call('ov_ctl.decide', m, st, {'t1': LIVE, 'v1': LIVE}, NOW, CFG, True, FACTS)
        self.assertEqual(st2['ovdone'], {'v1': 201})  # an open episode keeps it
        st = {'fails': {'t1': 0, 'v1': 5}, 'ovdone': {'v1': 201}}
        _a, st2 = self.call('ov_ctl.decide', m, st, {'t1': LIVE, 'v1': DEAD}, NOW, CFG, True, dict(FACTS, ovpn_untried={'v1': True}))
        self.assertEqual(st2['ovdone'], {'v1': 201})  # no answer (an untried host left): kept


class Critic(Twin):
    """critic CRITIC-110-OUTAGE (01.12): C1 - the bridge's OpenVPN walk ends when no host of its episode is untried (the 180-s hold frees a host
    before the walk ends; its login-gap wait is a LATER round, never «the walk is still open»); H1 - a check's answer voided by a failed real
    attempt (tvoid) whether or not the failure left a block. Every call is replayed on the Lua twin."""
    LATER = {'ovpn_next': {'v1': True}, 'ovpn_wait': {}, 'ovpn_fresh': {}, 'ovpn_untried': {'v1': False}}

    def bridged(self, t1_ok):
        """the pair c1 (H.model): the OpenVPN primary v1 died, the LAN on the bridge through t1, every host of v1's episode tried"""
        m = H.model()
        H.chan(m, 'c1')['active'] = 't1'
        H.chan(m, 'c1')['primary'] = 'v1'
        st = {'fails': {'v1': 5, 't1': 0 if t1_ok else 5}, 'walk_ep': {'v1': NOW - 400}, 'bridge': {'from': 'v1', 'since': NOW - 400},
              'last_switch': NOW - 400, 'stats': {'v1': {'ring': '00000', 'rtt': None, 'ok_since': None},
                                                  't1': {'ring': '11111' if t1_ok else '00000', 'rtt': 20, 'ok_since': NOW - 300 if t1_ok else None}}}
        return m, st

    def test_c1_a_live_bridge_ends_when_every_host_was_tried(self):
        m, st = self.bridged(True)
        act, st2 = self.call('ov_ctl.decide', m, st, {'t1': LIVE, 'v1': DEAD}, NOW, dict(CFG, server_order='fastest'), True, self.LATER)
        self.assertNotIn('bridge', st2)
        self.assertIn({'code': C('OWN-WALK-DONE'), 'tunnel': 'v1', 'bridge': 'end', 'why': 'tried'}, st2['ev'])
        self.assertNotEqual(act.get('bridge'), 'walk')  # a later round of v1 is the reserve's maintenance, never the walk behind the bridge
        # with an untried host left the walk goes on behind the bridge (unchanged)
        act, st3 = self.call('ov_ctl.decide', m, st, {'t1': LIVE, 'v1': DEAD}, NOW, dict(CFG, server_order='fastest'), True,
                             dict(self.LATER, ovpn_untried={'v1': True}))
        self.assertEqual((act['do'], act['tunnel'], act.get('bridge')), ('server', 'v1', 'walk'))
        self.assertIn('bridge', st3)

    def test_c1_a_dead_bridge_ends_too(self):
        m, st = self.bridged(False)
        act, st2 = self.call('ov_ctl.decide', m, st, {'t1': DEAD, 'v1': DEAD}, NOW, dict(CFG, server_order='fastest'), True, self.LATER)
        self.assertNotIn('bridge', st2)
        self.assertIn({'code': C('OWN-WALK-DONE'), 'tunnel': 'v1', 'bridge': 'end', 'why': 'tried'}, st2['ev'])
        self.assertNotEqual(act.get('bridge'), 'walk')

    def f3(self, cfg, st_extra=None, facts_extra=None, n=6):
        """the Fable F3 scenario: every member dead, s2 answers the test's handshake but its real tunnel passes no traffic"""
        m = S.model_pair(3)
        st = dict({'fails': {'v1': 5, 't1': 5}, 'walk_ep': {'v1': 900, 't1': 900}, 'dead_since': 900,
                   'failed_at': {'t1': {'s1': 905, 's2': 911, 's3': 917}}, 'walk_done': 't1'}, **(st_extra or {}))
        f = dict({'ovpn_next': {'v1': False}, 'ovpn_wait': {}, 'ovpn_fresh': {}, 'ovpn_untried': {'v1': False}}, **(facts_extra or {}))
        pr = {'t1': {'ok': False}, 'v1': {'ok': False}}
        now, taken = 1000, []
        for _ in range(n):
            st = self.call('ov_ctl.warm_note', st, 's2', True, now, cfg)
            act, st = self.call('ov_ctl.decide', m, st, pr, now + 1, cfg, None, f)
            if act.get('do') == 'server' and act.get('server') == 's2':
                taken.append(now + 1)
                st = self.call('ov_ctl.start_pending', st, act, now + 1, cfg)
                t = now + 1
                while 't1' in st.get('pending', {}):
                    t += 1
                    _a, st = self.call('ov_ctl.decide', m, st, pr, t, cfg, None, f)
                now = t
            else:
                now += 7
            st['ev'] = []
        return taken, st

    def test_h1_a_voided_answer_is_not_taken_again_without_a_block(self):
        base = ov_ctl._cfg({'bridge': 'off', 'return_primary': 'never', 'test': 'on'})
        for name, cfg, extra, fx in (
                ('block', base, None, None),
                ('suspect account', base, {'check': {'servers': ['s1'], 'tunnel': 't1', 'tried': True, 'suspect': True, 'next': 990, 'n': 1,
                                                     't': 900}}, None),
                ('clock not synced', base, None, {'no_penalty': True}),
                ('block_steps off', dict(base, stops={'master': 'on', 'rules': {'block_steps': False}}), None, None)):
            with self.subTest(name):
                taken, st = self.f3(cfg, extra, fx)
                self.assertLessEqual(len(taken), 1, (name, taken))
                self.assertEqual(st['tvoid']['s2'][0], 1)
                self.assertGreater(st['tvoid']['s2'][1], taken[0] + 290)

    def test_h1_the_guard_never_takes_a_voided_answer(self):
        st = gstate(NOW - 300, {'s3': NOW - 30})
        st['tvoid'] = {'s3': [1, NOW + 200]}
        act, _s = self.call('ov_ctl.decide', H.model(), st, {'t1': DEAD, 'v1': DEAD}, NOW, CFG, True, FACTS)
        self.assertFalse(act.get('guard'))
        st['tvoid'] = {'s3': [1, NOW - 1]}  # the void ended
        act, _s = self.call('ov_ctl.decide', H.model(), st, {'t1': DEAD, 'v1': DEAD}, NOW, CFG, True, FACTS)
        self.assertEqual((act.get('server'), act.get('guard')), ('s3', True))

    def test_h1_the_void_survives_a_power_cut_and_is_pruned(self):
        import ov_persist
        self.assertEqual((ov_persist.TIMES['tvoid'], ov_persist.TIMES['ttake']), ('m1', 'm'))
        s = self.call('ov_ctl.prune', {'tvoid': {'s2': [1, 1000], 's3': [2, -700]}, 'ttake': {'s2': 900}}, 1200, None)
        self.assertEqual((s['tvoid'], s['ttake']), ({'s2': [1, 1000]}, {'s2': 900}))
        s = self.call('ov_ctl.prune', {'tvoid': {'s2': [1, 1000]}}, 1000 + 1800, None)
        self.assertNotIn('tvoid', s)


class Beside(unittest.TestCase):
    """B: the continuous test BESIDE a real WireGuard walk step (ov_main.App.test_step, both twins)"""

    def case(self, steps, settings=None):
        return {'model': json.loads(json.dumps(pair_wg())), 'secrets': {'key:i1': 'FAKE-KEY-test-i1'},
                'settings': dict({'test_batch': 2}, **(settings or {})), 'st': {'fails': {'t1': 5, 't2': 5}, 'dead_since': NOW - 30},
                'steps': steps}

    def both(self, case):
        py = norm_app(run_app_py(case))
        if LUA:
            self.assertEqual(norm_app(run_app_lua(case)), py)
        return py['steps']

    def peers(self, step):
        return [c.split()[4] for c in step['cmds'] if c.startswith('wg set ovwp2 peer')]

    def test_a_step_to_another_server_keeps_the_batch(self):
        s = self.both(self.case([{'now': NOW}, {'now': NOW + 1, 'act': 'server', 'tunnel': 't1', 'server': 's7', 'hs': {'s3': 1700000000}}]))
        self.assertEqual(len(self.peers(s[0])), 2)  # s2, s3
        self.assertEqual(s[1]['cmds'][0], 'wg show ovwp2 latest-handshakes')  # read, not abandoned
        self.assertEqual(s[1]['warm'], {'s3': NOW + 1})

    def test_a_step_to_a_server_of_the_batch_abandons_it(self):
        s = self.both(self.case([{'now': NOW}, {'now': NOW + 1, 'act': 'server', 'tunnel': 't1', 'server': 's3', 'hs': {'s3': 1700000000}}]))
        self.assertEqual(s[1]['cmds'], ['ip link del dev ovwp2'])
        self.assertIsNone(s[1]['warm'])

    def test_a_new_batch_starts_beside_a_step_without_its_server(self):
        s = self.both(self.case([{'now': NOW, 'act': 'server', 'tunnel': 't1', 'server': 's2'}]))
        self.assertTrue(s[0]['flying'])
        m = pair_wg()
        pub = {x['id']: x['pub'] for x in m['servers']}
        self.assertNotIn(pub['s2'], self.peers(s[0]))
        self.assertEqual(len(self.peers(s[0])), 2)

    def test_the_bridge_off_keeps_the_old_rule(self):
        s = self.both(self.case([{'now': NOW, 'act': 'server', 'tunnel': 't1', 'server': 's2'}], {'bridge': 'off'}))
        self.assertFalse(s[0]['flying'])
        s = self.both(self.case([{'now': NOW}, {'now': NOW + 1, 'act': 'server', 'tunnel': 't1', 'server': 's7'}], {'bridge': 'off'}))
        self.assertEqual(s[1]['cmds'], ['ip link del dev ovwp2'])


def worst(run):
    o = S.outages(run)
    return max([d for _t, d in o] or [0])


def dark_max(run):
    """the longest LAN outage (WAN-up seconds) with a server really alive, whatever the bridge setting"""
    out, cur = [], None
    tl = run.outl
    for i, (t, wan, _br, ok, live, _wg) in enumerate(tl):
        nxt = tl[i + 1][0] if i + 1 < len(tl) else t + 1
        if live and not ok:
            cur = (cur or 0.0) + (min(nxt - t, 10) if wan else 0)
        elif cur is not None:
            out.append(cur)
            cur = None
    return max(out + ([cur] if cur is not None else []) or [0])


class Outage(unittest.TestCase):
    """B: the stateful invariant I-OUTAGE (ov_stateful110) on the owner's scenarios; I-G1 / G5 = trace_conform G-WG / G-OV stay"""

    def clean(self, r):
        self.assertEqual([(x['rule'], x['msg']) for x in S.judge(r)], [])

    def test_a_long_wireguard_walk(self):
        """40 WireGuard servers, OpenVPN dead, the only live server is the LAST of the walk: with the bridge on the test beside the walk
        finds it - the LAN dark at most outage_max (before -112: the walk reached it after ~39 x 6 s = 234 s in the harness, ~7 min with the
        product's ~11 s per server)"""
        sp = {'seed': 'OUT-walk', 'n': 40, 'm': 2, 'ticks': 600, 'bridge': 'on', 'carrier': 't1', 'test': 'on',
              'events': [[10, 'ov_all', 'dead'], [20, 'wg_all', 'dead'], [21, 'wg_alive', 's40']]}
        r = S.run_spec(sp)
        self.clean(r)
        self.assertLessEqual(worst(r), S.OUTAGE_MAX)
        self.assertTrue(any(' VPN-OWN-542 ' in ln and 'server=s40' in ln for ln in r.journal))
        # the bridge OFF keeps the strict -110 order (the owner 27.11): the walk reaches s40 only at its end
        r0 = S.run_spec(dict(sp, bridge='off'))
        self.assertEqual([x['rule'] for x in S.judge(r0)], [])
        self.assertGreater(dark_max(r0), S.OUTAGE_MAX)

    def test_the_guard_takes_a_background_answer(self):
        """the list order, the test off: the walk goes s2, s3 ...; the background check found s40 alive at 150 s - after 180 s dark the
        guard takes it (VPN-OWN-543); with outage_max 1800 the walk reaches it only at its end"""
        sp = {'seed': 'OUT-guard', 'n': 40, 'm': 2, 'ticks': 600, 'bridge': 'on', 'carrier': 't1', 'test': 'off',
              'cfg': {'server_order': 'list'},
              'events': [[10, 'ov_all', 'dead'], [20, 'wg_all', 'dead'], [21, 'wg_alive', 's40'], [150, 'warm', ['s40', True]]]}
        r = S.run_spec(sp)
        self.clean(r)
        g = [ln for ln in r.journal if ' VPN-OWN-543 ' in ln]
        self.assertEqual(len(g), 1, g)
        self.assertIn('server=s40', g[0])
        self.assertLessEqual(worst(r), S.OUTAGE_MAX + S.OUTAGE_SLACK)
        r1 = S.run_spec(dict(sp, outage_max=1800))
        self.assertFalse([ln for ln in r1.journal if ' VPN-OWN-543 ' in ln])
        self.assertGreater(worst(r1), S.OUTAGE_MAX + S.OUTAGE_SLACK)
        self.assertIsNone(S.lua_replay(S.Run(sp, record=True).run()) if S.LUA else None)

    def test_openvpn_hosts_on_hold(self):
        """the OpenVPN carrier, WireGuard dead; every host dies, then comes back: the 180-s hold (A) lets the next round reach a host -
        the old 30-min hold kept the LAN dark until the end of the run (the stand: ~22 min after an all-dead episode)"""
        sp = {'seed': 'OUT-hold', 'n': 3, 'm': 3, 'ticks': 1500, 'bridge': 'on', 'carrier': 'v1', 'test': 'off',
              'events': [[30, 'wg_all', 'dead'], [30, 'ov_all', 'dead'], [300, 'ov_all', 'alive']]}
        r = S.run_spec(sp)
        self.clean(r)
        back = [d for t, d in S.outages(r) if t >= 300]
        self.assertTrue(back)
        self.assertLessEqual(max(back), S.OUTAGE_MAX)
        r0 = S.run_spec(dict(sp, ocfg={'soft_backoff': [1800], 'self_retry': [1800]}))  # the -110 hold
        self.assertGreater(max([d for t, d in S.outages(r0) if t >= 300]), 900)

    def test_after_a_power_cut(self):
        sp = {'seed': 'OUT-cut', 'n': 6, 'm': 2, 'ticks': 700, 'bridge': 'on', 'carrier': 't1', 'test': 'on',
              'events': [[20, 'wg_all', 'dead'], [20, 'ov_all', 'dead'], [120, 'powercut', None], [260, 'wg_alive', 's5']]}
        r = S.run_spec(sp)
        self.clean(r)
        self.assertTrue(r.recover and all(x is not None and x <= 15 for _t, x in r.recover), r.recover)

    def test_all_dead_then_one_server_back(self):
        for n, back in ((9, 200), (30, 400)):
            sp = {'seed': 'OUT-back-%d' % n, 'n': n, 'm': 3, 'ticks': back + 200, 'bridge': 'on', 'carrier': 't1', 'test': 'on',
                  'events': [[20, 'wg_all', 'dead'], [20, 'ov_all', 'dead'], [back, 'wg_alive', 's%d' % n]]}
            r = S.run_spec(sp)
            self.clean(r)
            lim = 15 if n <= 9 else 60  # one round of the test: n / test_batch batches of test_window s
            self.assertTrue(r.recover and all(x is not None and x <= lim for _t, x in r.recover), (n, r.recover))

    def test_random_sequences_with_the_bridge_on(self):
        """SF-1's generator with the bridge on: I-OUTAGE and every other invariant hold"""
        for seed in range(1, 9 if not S.NIGHTLY else 151):
            sp = S.gen_spec(seed)
            sp['bridge'] = 'on'
            sp['events'] = [e for e in sp['events'] if e[1] != 'bridge']
            r = S.run_spec(sp)
            self.assertEqual([(x['rule'], x['msg']) for x in S.judge(r)], [], seed)


class Lanes(Twin):
    """B, lanes: a lane needs no separate guard - it has no bridge (its other protocol is the owner's per-lane setting other_protocol, after
    its whole walk), every lane step is asynchronous, and its walk takes a server that answered a check FIRST (ov_ctl._lane_select) - so a
    known-live server is taken at the first step, not after outage_max (the continuous test is for the pair only)"""

    def test_a_dead_lane_takes_a_recently_answering_server_first(self):
        m = H.model()
        m['servers'].append(wg('s12', '203.0.113.12', 'nl'))
        H.tun(m, 't2')['servers'] = ['s8', 's9', 's12']
        st = {'fails': {'t2': 2}, 'stats': {'t2': {'ring': '00', 'rtt': None, 'ok_since': None}}, 'warm': {'ok': {'s12': NOW - 30}}}
        lanes = {'dst_net1': {'character': 'normal', 'other_country': True, 'other_protocol': False, 'return_after': 300}}
        cfg = dict(CFG, server_order='fastest', budget_lane=99)
        act, _s = self.call('ov_ctl.decide_lanes', m, st, {'t2': False}, NOW, cfg, lanes, True, {'ovpn_next': {'v2': False}})
        self.assertEqual((act['do'], act['tunnel'], act['server']), ('server', 't2', 's12'))


class Settings(unittest.TestCase):
    """the settings of both requirements: the defaults, the bounds, the page keys (ov_main both twins share these tables)"""

    def test_outage_max(self):
        self.assertEqual(ov_stops.val('outage_max'), 180)
        self.assertEqual(ov_stops.lib('outage_max'), 0)
        self.assertEqual(ov_main.SETTINGS['outage_max'], 180)
        self.assertIn('outage_max', ov_main.CTL_KEYS)
        self.assertIn('outage_max', ov_main.BRIDGE_KEYS)
        self.assertIn('outage_max', ov_main.App.PAGE_SAVE)
        self.assertIn('outage_max', ov_main.App.RELOAD_KEYS)
        self.assertEqual((ov_main.MIN_SETTING['outage_max'], ov_main.MAX_SETTING['outage_max']), (60, 1800))
        self.assertTrue(ov_main._same_type('outage_max', 180, 60))
        self.assertFalse(ov_main._same_type('outage_max', 180, 59))
        self.assertFalse(ov_main._same_type('outage_max', 180, 1801))
        self.assertEqual(ov_main.stops_now(dict(ov_main.SETTINGS))['outage_max'], 180)
        r = ov_stops.rule('outage_max')
        self.assertEqual((r['code'], r['switchable'], r['golden_exempt'], r['unit']), ('OWN-OUTAGE-GUARD', True, True, 's'))
        self.assertIn('VPN-OWN-543', r['ru'])
        self.assertIn('VPN-OWN-543', r['en'])

    def test_the_code(self):
        row = ov_codes.CODES['VPN-OWN-543']
        self.assertEqual((row['key'], row['class'], row['number']), ('OWN-OUTAGE-GUARD', 'info', '005-015-543'))
        self.assertIn('Интернета не было слишком долго, модуль берёт сервер, который недавно отвечал', row['ru'])  # a13-149 texts
        self.assertIn('There was no internet for too long, the module takes a server that answered recently', row['en'])


if __name__ == '__main__':
    unittest.main()
