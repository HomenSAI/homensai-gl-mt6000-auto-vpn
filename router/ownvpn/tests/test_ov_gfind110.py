# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-110 stage 2 of the golden-rule hunt: a REPRODUCER on the real code (Python, and the Lua twin through Twin.call / the
harness replay) for EACH of the 44 findings of the Nano code hunt (private/fix-a1270/golden-hunt/parsed-hunt-*.json: ov_ctl part 1 / part 2 x
glm53 + dsflash, ov_trans x glm53) and its verdict:
  CONFIRMED  the real code breaks the owner's rule: the test states the CORRECT behaviour and is an expectedFailure (it flips to an
             «unexpected success» the day the product is fixed - then remove the decorator)
  REJECTED   Nano misread the code (a guard, a documented design, a user setting): the test asserts the rejecting fact and passes
  UNCLEAR    the code does what Nano says, the owner's rule and a documented design disagree: the test PINS today's behaviour (needs an owner /
             core decision; change the pin together with the decision)
Names: test_<hunt>_<model>_<id>_<verdict>. The table with file:line evidence is private/fix-a1270/golden-hunt/STAGE2-SONNET.ru.md."""
import inspect
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ov_stateful110 as S  # noqa: E402  (first: it puts the module's py/ on the path)
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_main  # noqa: E402
import ov_persist  # noqa: E402
import ov_trans  # noqa: E402
import ov_golden110 as G  # noqa: E402
import test_ov_hold as H  # noqa: E402
from test_ov_srv import Twin  # noqa: E402

C = ov_codes.code
NOW = 1000


def cfgn(**k):
    return ov_ctl._cfg(dict({'bridge': 'off', 'return_primary': 'never'}, **k))


def scn(rid):
    """the scenario run of ov_golden110 (carrier / bridge variant named by the id), problems of the table's checks + the trace checker"""
    for r in G.RUNS:
        if r[0] == rid:
            return G.run_one(*r)
    raise KeyError(rid)


def pair(n=4, carrier='t1'):
    m = S.model_pair(n)
    m['channels'][0]['active'] = carrier
    return m


FACTS_OV = {'ovpn_next': {'v1': False}, 'ovpn_wait': {}, 'ovpn_fresh': {}}


class Hunt(Twin):
    maxDiff = None

    # ============================ ov_ctl part 1, dsflash ============================================================================
    # fixed in integ/a12-110 (GR-110 / K110-1, fix/a12-110-bridgeend): a normal test since golden3
    def test_ctl1_dsflash_F1_confirmed_round2_before_the_other_protocol(self):
        """G2/G3: both protocols dead from 30 s, the carrier is WireGuard: the carrier's SECOND round (s2 again at 43 s) starts before one
        OpenVPN host was tried (first host at 61 s). ov_ctl.py:1491 first_step() (fresh_only=False -> walk_pick's fallback 606-607 returns a
        failed server) runs BEFORE the loop at 1511 that walks the dead other member's untried servers"""
        probs, _ = scn('A03-wg-off')
        self.assertEqual(probs, [])

    def test_ctl1_dsflash_F2_decided_a_fresh_background_dead_verdict_is_skipped_an_older_one_tried_last(self):
        """golden3 decision 7 (owner 23.11 «known-dead -> skip, unknown -> probe»): a background «dead» younger than walk_fresh (120 s) is
        skipped by the walk (never untried, the walk ends without it); an older one (still inside the warm window) is tried, last (H7)"""
        m, now = S.model_pair(4), NOW
        cfg = cfgn()
        for age, want in ((5, (None, 0)), (200, ('s2', 0))):
            s = ov_ctl._st({})
            s['walk_ep'] = {'t1': now - 300}
            s['failed_at'] = {'t1': {'s3': now - 10, 's4': now - 5}}  # tried in THIS episode
            s['warm'] = {'fail': {'s2': now - age}, 'last': now - age}  # the background check found s2 silent `age` s ago
            skip = self.call('ov_ctl.walk_skip', s, 't1', now, True)
            to, _fresh, untried = self.call('ov_ctl.walk_pick', m, s, 't1', now, cfg, skip, [], True, True)
            self.assertEqual((to, untried), want, age)
        s['warm'] = {'fail': {'s2': now - 5}, 'last': now - 5}
        off = cfgn(stops={'master': 'on', 'rules': {'warm_dead_skip': False}})  # the rule switched off: never skipped
        to, _f, _u = self.call('ov_ctl.walk_pick', m, s, 't1', now, off, ov_ctl.walk_skip(s, 't1', now, True), [], True, True)
        self.assertEqual(to, 's2')

    def test_ctl1_dsflash_F3_decided_the_walk_cap_is_an_optional_setting_off_by_default(self):
        """golden3 decision 8: the daemon gives the cap fact only with the setting ovpn_walk_cap 1 (default 0: no cap, the walk ends only
        when no host is left); with the setting on, the controller still ends the walk by the cap (below)"""
        r = S.Run({'seed': 'F3', 'n': 2, 'm': 2, 'ticks': 1, 'bridge': 'off', 'carrier': 't1', 'events': []})
        r.boot = 0
        app = r._new_app()
        app._ov = {'v1': S._T({'servers': [{'host': '10.8.0.1', 'port': 1194, 'proto': 'udp'}]}, dict(S.OCFG))}
        self.assertEqual(ov_main.SETTINGS['ovpn_walk_cap'], 0)
        self.assertIsNone(app.ovpn_cap_facts())
        app.settings['ovpn_walk_cap'] = 1
        self.assertEqual(sorted(app.ovpn_cap_facts()), ['v1'])
        m = pair(3, 'v1')
        st = {'walk_ep': {'v1': 0}, 'fails': {'v1': 5, 't1': 0}, 'stats': {'t1': {'ring': '1' * 20, 'rtt': None, 'ok_since': 0}}}
        f = {'ovpn_next': {'v1': True}, 'ovpn_wait': {}, 'ovpn_fresh': {'v1': True}, 'ovpn_cap': {'v1': 100}}
        act, _ = ov_ctl.decide(m, st, {'t1': {'ok': True}, 'v1': {'ok': False}}, 500, cfgn(), None, f)
        self.assertEqual((act['do'], act['tunnel']), ('switch', 't1'), act)  # a host is left to try now, the cap (100 s) is long over

    def test_ctl1_dsflash_F4_rejected_lane_episode_only_for_lanes_that_share_a_pair_tunnel(self):
        m = H.model()
        probes = {'t1': {'ok': False}, 'v1': {'ok': True}, 't2': {'ok': True}, 'v2': {'ok': True}}
        st = {}
        for now in range(NOW, NOW + 3):
            _act, st = ov_ctl.decide(m, st, probes, now, cfgn(fails_needed=2), None, {'ovpn_next': {'v1': False, 'v2': False}})
        self.assertIn('t1', st.get('walk_ep', {}))
        self.assertNotIn('t2', st.get('walk_ep', {}))  # a lane of its own tunnels (O1-04, _pair_lane_mates) keeps its own episode
        self.assertNotIn('v2', st.get('walk_ep', {}))

    def test_ctl1_dsflash_F5_rejected_removed_server_is_never_picked(self):
        probs, r = scn('C01-wg-off')
        self.assertEqual(probs, [])
        self.assertNotIn('s2', [x[2] for x in r.attempts])  # ov_model.ranked works on the tunnel's own server list: a removed one is not a candidate

    def test_ctl1_dsflash_F6_rejected_untried_counts_only_servers_not_failed_in_the_episode(self):
        m, now = S.model_pair(5), NOW
        s = ov_ctl._st({})
        s['walk_ep'] = {'t1': now - 30}
        s['failed_at'] = {'t1': {'s2': now - 20}}
        s['warm'] = {'fail': {'s3': now - 5}, 'last': now - 5}
        cfg = cfgn()
        skip = ov_ctl.walk_skip(s, 't1', now, True)
        to, _f, untried = self.call('ov_ctl.walk_pick', m, s, 't1', now, cfg, skip, [], True, True)
        self.assertEqual((to, untried), ('s4', 1))  # s5 never failed in this episode: untried; s3 is KNOWN dead (fresh verdict, decision 7)

    def test_ctl1_dsflash_F7_rejected_159_is_true_when_round_two_follows(self):
        """159 says «every server tried» and the next round's first attempt is in the same tick: tried == the real attempts (T-REAL, T-TRIED
        hold); the real defect is that round 2 comes BEFORE the other protocol (F1)"""
        _probs, r = scn('A03-wg-off')
        rules = [x['rule'] for x in S.judge(r)]
        self.assertEqual([x for x in rules if x.startswith('T-')], [])
        self.assertTrue(any(' VPN-OWN-159 tried=3 tunnel=t1' in ln for ln in r.journal), r.journal[:12])

    def test_ctl1_dsflash_F8_rejected_bridge_after_the_cap_moves_the_lan_onto_a_live_member_only(self):
        m = pair(3, 'v1')
        st = {'walk_ep': {'v1': 0}, 'fails': {'v1': 5, 't1': 0}, 'stats': {'t1': {'ring': '1' * 20, 'rtt': None, 'ok_since': 0}}}
        f = {'ovpn_next': {'v1': False}, 'ovpn_wait': {'v1': [C('OWN-OVPN-LOGIN-GAP'), 900]}, 'ovpn_fresh': {'v1': True}, 'ovpn_cap': {'v1': 100}}
        act, _ = ov_ctl.decide(m, st, {'t1': {'ok': True}, 'v1': {'ok': False}}, 500, cfgn(bridge='on'), None, f)
        self.assertEqual((act['do'], act['tunnel']), ('switch', 't1'))  # a LIVE member, never direct (I-NODIRECT)
        self.assertNotEqual(act['do'], 'gl-restore')

    def test_ctl1_dsflash_F9_rejected_memory_refuted_after_BRIDGE_CONFIRM_is_the_documented_F79_1_rule(self):
        self.assertEqual(ov_ctl.BRIDGE_CONFIRM, 10)
        src = inspect.getsource(ov_ctl).split('BRIDGE_CONFIRM stays only the F79-1 proof')[1][:120]
        self.assertIn('walk memory is void', src)  # the constant is the F79-1 proof of the memory, the knob bridge_confirm is the way back
        self.assertEqual(ov_ctl.CFG['bridge_confirm'], 60)

    # ============================ ov_ctl part 1, glm53 ==============================================================================
    # fixed in integ/a12-110 (GR-110 / K110-1, fix/a12-110-bridgeend): a normal test since golden3
    def test_ctl1_glm53_X1_confirmed_same_as_dsflash_F1(self):
        probs, _ = scn('A03-wg-on')
        self.assertEqual(probs, [])

    # fixed in integ/a12-110 (GR-110 / K110-1, fix/a12-110-bridgeend): a normal test since golden3
    def test_ctl1_glm53_X2_confirmed_K110_1_bridge_end_of_an_openvpn_walk_has_no_159_line(self):
        """= K110-1 (found by test_ov_stateful110, expectedFailure there too): ov_ctl.py:1339 / 1483 say 159 bridge=end only «if not ovpn_known(bf)»"""
        spec = {'seed': 'K110-1', 'n': 4, 'm': 2, 'ticks': 300, 'bridge': 'on', 'carrier': 'v1', 'events': [[104, 'ov_all', 'dead']]}
        r = S.run_spec(spec)
        self.assertTrue(any(' VPN-OWN-159 ' in ln and 'tunnel=v1' in ln and 'bridge=end' in ln for ln in r.journal), r.journal)

    def test_ctl1_glm53_X3_decided_the_openvpn_members_host_goes_last(self):
        """golden3 decision 10 (A-6): a WireGuard server on the host the pair's OpenVPN member stands on now (the daemon's fact ovpn_host)
        is taken only when no other server is left; walk_avoid stays the hard avoid of the WireGuard tunnels' hosts"""
        m = pair(4)
        m['servers'][1]['host'] = '198.51.100.9'
        self.assertEqual(self.call('ov_ctl.walk_avoid', m, 't1'), [])
        s = ov_ctl._st({})
        s['walk_ep'] = {'t1': NOW - 5}
        to, _f, _u = self.call('ov_ctl.walk_pick', m, s, 't1', NOW, cfgn(server_order='list'), {}, [], True, False)
        self.assertEqual(to, 's2')  # no fact: the list order
        to, _f, untried = self.call('ov_ctl.walk_pick', m, s, 't1', NOW, cfgn(server_order='list'), {}, [], True, False, False, ['198.51.100.9'])
        self.assertEqual((to, untried), ('s3', 2))  # s2 (the OpenVPN member's host) last, still untried
        s['failed_at'] = {'t1': {'s3': NOW - 2, 's4': NOW - 1}}
        to, _f, _u = self.call('ov_ctl.walk_pick', m, s, 't1', NOW, cfgn(server_order='list'), {}, [], True, False, False, ['198.51.100.9'])
        self.assertEqual(to, 's2')  # nothing else left: taken
        probes = {'t1': {'ok': False}, 'v1': {'ok': False}}
        f = dict(FACTS_OV, ovpn_host={'v1': '198.51.100.9'})
        act, _ = self.call('ov_ctl.decide', m, {'fails': {'t1': 5, 'v1': 5}, 'walk_ep': {'t1': NOW - 5}}, probes, NOW,
                           cfgn(server_order='list'), None, f)
        self.assertEqual((act['do'], act['server']), ('server', 's3'))

    def test_ctl1_glm53_X4_decided_same_as_dsflash_F2(self):
        self.test_ctl1_dsflash_F2_decided_a_fresh_background_dead_verdict_is_skipped_an_older_one_tried_last()

    def test_ctl1_glm53_X5_rejected_cold_wan_window_failures_are_no_verdict_by_design(self):
        """a12-102: inside the cold WAN window (wan_cold, the product default) the carrier's silence is no verdict: no failed mark, the walk
        takes the others first (cold_at) - documented in ov_ctl.cold / after(cold=True)"""
        m = pair(4)
        st = {'wan_up': NOW - 5, 'fails': {'t1': 1}}
        act, st2 = ov_ctl.decide(m, st, {'t1': {'ok': False}, 'v1': {'ok': False}}, NOW, cfgn(wan_cold=60, fails_needed=2), None, FACTS_OV)
        self.assertTrue(act.get('dead_now'))
        self.assertNotIn('failed_at', st2)  # not struck, not «tried»
        self.assertTrue(ov_ctl.cold(st2, NOW, cfgn(wan_cold=60)))

    def test_ctl1_glm53_X6_rejected_pending_pick_of_a_removed_server_is_left_by_the_normal_change(self):
        m = pair(4)
        m['tunnels'][0]['active'] = 's3'
        m['tunnels'][0]['servers'].remove('s3')  # the owner removed it while its change was in flight
        probes = {'t1': {'ok': True}, 'v1': {'ok': True}}
        act, _ = ov_ctl.decide_leave(m, {}, probes, NOW, cfgn(), {}, None, FACTS_OV, ['t1'])
        self.assertEqual((act['do'], act['tunnel']), ('server', 't1'))
        self.assertNotEqual(act['server'], 's3')

    def test_ctl1_glm53_X7_rejected_a_pending_attempt_is_not_persisted_nor_judged_at_boot(self):
        s = ov_ctl._st({})
        s['pending'] = {'t1': ['server', 's2', NOW - 5, 0, 3, False]}
        s['failed_at'] = {'t1': {'s3': NOW - 50}}
        s['walk_ep'] = {'t1': NOW - 60}
        snap = ov_persist.snapshot(s, {})
        saved = ov_persist.file(snap, 'b0', NOW, None, False, ov_persist.used(s, NOW))
        rest, _info = ov_persist.restore(saved, 'b1', 30, None, False, cfgn())
        self.assertNotIn('pending', rest['ctl'])  # an attempt with no verdict is lost with the power, never scored as a failure
        self.assertIn('s3', rest['ctl']['failed_at']['t1'])  # the walk memory (the failures) comes back

    # ============================ ov_ctl part 2, dsflash ============================================================================
    def test_ctl2_dsflash_F1_decided_a_background_handshake_never_clears_the_memory_of_the_open_walk(self):
        """golden3 decision 9: inside the OPEN failure episode of its tunnel a server that failed keeps its walk memory (never untried again
        in the round) whatever the background check says; outside an open episode (an older failure) the answer clears it as before (W1)"""
        s = ov_ctl._st({})
        s['failed_at'] = {'t1': {'s2': NOW - 5}}
        s['blocked'] = {'s2': NOW + 100}
        s['strikes'] = {'s2': [1, NOW - 5]}
        s2 = self.call('ov_ctl.warm_note', s, 's2', True, NOW, cfgn())
        self.assertNotIn('failed_at', s2)
        self.assertEqual((s2['blocked'], s2['strikes']), ({}, {}))  # no open episode: «it answers now»
        s['walk_ep'] = {'t1': NOW - 30}
        s3 = self.call('ov_ctl.warm_note', s, 's2', True, NOW, cfgn())
        self.assertEqual(s3['failed_at'], {'t1': {'s2': NOW - 5}})
        self.assertEqual((s3['blocked'], s3['strikes']), ({'s2': NOW + 100}, {'s2': [1, NOW - 5]}))
        self.assertEqual(s3['warm']['ok'], {'s2': NOW})  # the answer itself is kept (it orders nothing inside the round)
        s['walk_ep'] = {'t1': NOW - 1}  # the failure was BEFORE this episode: an earlier round - cleared
        s4 = self.call('ov_ctl.warm_note', s, 's2', True, NOW, cfgn())
        self.assertNotIn('failed_at', s4)

    def test_ctl2_dsflash_F2_rejected_bridge_off_openvpn_walk_is_strict(self):
        probs, _ = scn('A01-ov-off')
        self.assertEqual(probs, [])  # allown: no move to WireGuard before every host was attempted

    def test_ctl2_dsflash_F3_rejected_server_first_off_is_the_owners_setting(self):
        probs, r = scn('I01-wg-off')
        self.assertEqual(probs, [])
        self.assertTrue(any(' VPN-OWN-034 ' in ln for ln in r.journal[:6]))  # moves at once - that is what the setting says

    def test_ctl2_dsflash_F4_rejected_lane_server_first_off_is_the_owners_setting(self):
        m = H.model()
        st = {'fails': {'t2': 3}, 'stats': {'t2': {'ring': '0000', 'rtt': None, 'ok_since': None}}}
        f = {'ovpn_next': {'v1': False, 'v2': False}}
        probes = {'t1': {'ok': True}, 'v1': {'ok': True}, 't2': {'ok': False}, 'v2': {'ok': True}}
        on, _ = ov_ctl.decide_lanes(m, st, probes, NOW, cfgn(server_first='on', restart_every=0), H.LANES, None, f)
        off, _ = ov_ctl.decide_lanes(m, st, probes, NOW, cfgn(server_first='off', restart_every=0), H.LANES, None, f)
        self.assertEqual((on['do'], off['do']), ('server', 'restart'))  # on (default): a server first; off: the restart first, as set

    def test_ctl2_dsflash_F5_rejected_lane_walk_is_not_held_by_budget_lane_for_an_untried_server(self):
        m = H.model()
        st = {'fails': {'t2': 3}, 'opt': {'t2': [NOW - 1, NOW - 2, NOW - 3]}, 'stats': {'t2': {'ring': '0000', 'rtt': None, 'ok_since': None}}}
        probes = {'t1': {'ok': True}, 'v1': {'ok': True}, 't2': {'ok': False}, 'v2': {'ok': False}}
        act, _ = ov_ctl.decide_lanes(m, st, probes, NOW, cfgn(budget_lane=1), H.LANES, None, {'ovpn_next': {'v1': False, 'v2': False}})
        self.assertEqual(act['do'], 'server')  # the rule budget_lane is overridden for an untried server (ov_ctl.py:1975-1979)

    # fixed in integ/a12-110 (GR-110 / K110-1, fix/a12-110-bridgeend): a normal test since golden3
    def test_ctl2_dsflash_F6_confirmed_K110_1(self):
        self.test_ctl1_glm53_X2_confirmed_K110_1_bridge_end_of_an_openvpn_walk_has_no_159_line()

    def test_ctl2_dsflash_F7_rejected_see_ctl1_glm53_X7(self):
        self.test_ctl1_glm53_X7_rejected_a_pending_attempt_is_not_persisted_nor_judged_at_boot()

    def test_ctl2_dsflash_F8_rejected_lane_fastest_order_uses_the_background_check_then_the_list(self):
        """_lane_select: the background-live servers first (the check measures nothing about latency: «fastest» of a lane = a server that answers
        now), then the list order of ov_model.select_server; the pair's speed table (rank_order) is not used by lanes - by design
        a12-83 (the lane walk is ordered by episode age, R82-06)"""
        src = inspect.getsource(ov_ctl._lane_select)
        self.assertIn('_fresh_live', src)
        self.assertNotIn('rank_order', src)

    # golden3: fixed (a normal test now, STAGE3-OPUS.ru.md)
    def test_ctl2_dsflash_F9_confirmed_openvpn_lane_leaves_for_the_other_protocol_while_a_host_only_waits_for_its_pace(self):
        """decide_lanes (ov_ctl.py:1910-1912, 1932-1943): an OpenVPN lane whose executor has no host to start NOW (ovpn_next false: the login gap
        holds an UNTRIED host) takes its WireGuard member at once; the pair holds in this case (ovpn_walking, 1444-1447, owner 27.11 decision 1)"""
        m = H.model()
        m['channels'][1]['active'] = 'v2'
        st = {'fails': {'v2': 3}, 'stats': {'v2': {'ring': '0000', 'rtt': None, 'ok_since': None}}}
        probes = {'t1': {'ok': True}, 'v1': {'ok': True}, 't2': {'ok': True}, 'v2': {'ok': False}}
        f = {'ovpn_next': {'v1': False, 'v2': False}, 'ovpn_wait': {'v2': [C('OWN-OVPN-LOGIN-GAP'), NOW + 100]}, 'ovpn_fresh': {'v2': True}}
        act, _ = self.call('ov_ctl.decide_lanes', m, st, probes, NOW, cfgn(), H.LANES, None, f)
        self.assertNotEqual(act['do'], 'switch', act)
        self.assertEqual(act['do'], 'none')  # no restart either: the lane holds (its kill switch) with the executor's wait as the reason
        self.assertEqual([(n['code'], n['tunnel'], n['retry_at']) for n in act['notes']], [(C('OWN-OVPN-LOGIN-GAP'), 'v2', NOW + 100)])
        # the account pause is no pacing: a refused host ends that walk at once (F95G-01) - the lane moves
        f2 = dict(f, ovpn_wait={'v2': [C('OWN-OVPN-AUTH-PAUSE'), NOW + 100]})
        act, _ = self.call('ov_ctl.decide_lanes', m, st, probes, NOW, cfgn(), H.LANES, None, f2)
        self.assertEqual((act['do'], act['tunnel']), ('switch', 't2'))
        # the optional cap (setting ovpn_walk_cap on: the fact ovpn_cap) ends the hold
        f3 = dict(f, ovpn_cap={'v2': 100})
        act, _ = self.call('ov_ctl.decide_lanes', m, dict(st, walk_ep={'v2': NOW - 200}), probes, NOW, cfgn(), H.LANES, None, f3)
        self.assertEqual((act['do'], act['tunnel']), ('switch', 't2'))

    def test_ctl2_dsflash_F10_rejected_account_pause_never_holds_a_lane_walk(self):
        m = H.model()
        st = {'fails': {'t2': 3}, 'check': {'servers': ['s8'], 'tunnel': 't2', 'tried': False, 'suspect': True, 'n': 0, 't': NOW - 5,
                                            'next': NOW + 300},
               'stats': {'t2': {'ring': '0000', 'rtt': None, 'ok_since': None}}}
        probes = {'t1': {'ok': True}, 'v1': {'ok': True}, 't2': {'ok': False}, 'v2': {'ok': False}}
        act, _ = ov_ctl.decide_lanes(m, st, probes, NOW, cfgn(), H.LANES, None, {'ovpn_next': {'v1': False, 'v2': False}})
        self.assertEqual(act['do'], 'server')  # walk='lane' overrides the suspect pause (ov_ctl.py:1983, gate)

    def test_ctl2_dsflash_F11_rejected_a_guard_never_holds_the_carriers_untried_server(self):
        sp = {'seed': 'F11', 'n': 4, 'm': 3, 'ticks': 200, 'bridge': 'off', 'carrier': 't1', 'events': [[30, 'wg_all', 'dead']],
              'cfg': {'attempts_per_min': 1}}
        r = S.run_spec(sp)
        first_ov = next((x[0] for x in r.attempts if x[1] == 'v1'), 10 ** 9)
        self.assertEqual({x[2] for x in r.attempts if x[1] == 't1' and x[0] < first_ov}, {'s2', 's3', 's4'})  # every untried server despite a storm limit of 1/min

    # ============================ ov_ctl part 2, glm53 ==============================================================================
    def test_ctl2_glm53_X1_rejected_failed_memory_is_the_walk_memory_by_design(self):
        s = ov_ctl._st({})
        s['failed_at'] = {'t1': {'s2': 0}}
        s2 = ov_ctl.prune(s, int(ov_ctl.CFG['failed_memory']) + 1, cfgn())
        self.assertNotIn('failed_at', s2)  # 30 min = the owner's walk memory; an OpenVPN host's memory is ov_ovpn's (soft_window / held), not failed_at

    # golden3: fixed (a normal test now, STAGE3-OPUS.ru.md)
    def test_ctl2_glm53_X2_confirmed_prune_drops_the_episode_of_a_dead_fast_lane(self):
        """ov_ctl.py:2462: the episode is kept «while fails >= cfg fails_needed» - a 'fast' lane is dead one failure EARLIER
        (decide_lanes: need = fails_needed - 1, 1884)"""
        m = H.model()
        lanes = {'dst_net1': {'character': 'fast', 'other_country': True, 'other_protocol': False, 'return_after': 300}}
        cfg = cfgn(fails_needed=3)
        probes = {'t1': {'ok': True}, 'v1': {'ok': True}, 't2': {'ok': False}, 'v2': {'ok': True}}
        st = {'fails': {'t2': 2}, 'walk_ep': {'t2': 0}, 'stats': {'t2': {'ring': '00', 'rtt': None, 'ok_since': None}}}
        act, st1 = self.call('ov_ctl.decide_lanes', m, st, probes, 5000, cfg, lanes, None, {'ovpn_next': {'v1': False, 'v2': False}})
        self.assertEqual(act['do'], 'server')  # the fast lane IS dead at 2 failures
        self.assertEqual(st1['ep_need'], {'t2': 2})
        st2 = self.call('ov_ctl.prune', st1, 5000, cfg)
        self.assertIn('t2', st2.get('walk_ep', {}))  # ... so its episode is kept while it is dead (its own threshold, golden3)
        st3 = self.call('ov_ctl.prune', dict(st1, fails={'t2': 0}), 5000, cfg)
        self.assertNotIn('walk_ep', st3)  # alive again: the old episode goes, its threshold with it
        self.assertNotIn('ep_need', st3)

    def test_ctl2_glm53_X3_decided_same_as_dsflash_F3(self):
        self.test_ctl1_dsflash_F3_decided_the_walk_cap_is_an_optional_setting_off_by_default()

    # golden3: fixed (a normal test now, STAGE3-OPUS.ru.md)
    def test_ctl2_glm53_X4_confirmed_a_lane_success_wipes_the_pairs_silent_run(self):
        st = ov_ctl._st({})
        st['run'] = ['s1', 's2']  # the pair's N silent servers in a row (the account check evidence)
        s2 = self.call('ov_ctl.after', st, {'do': 'server', 'tunnel': 't2', 'server': 's9', 'lane': True, 'async': True}, True, NOW, cfgn(), None)
        self.assertEqual(s2['run'], ['s1', 's2'])  # ov_ctl.py:1603 clears it for ANY ok (the failure path 1671 has the lane guard)

    # fixed in integ/a12-110 (GR-110 / K110-1, fix/a12-110-bridgeend): a normal test since golden3
    def test_ctl2_glm53_X5_confirmed_K110_1_and_the_stale_bridge_mark_pop_is_silent(self):
        self.test_ctl1_glm53_X2_confirmed_K110_1_bridge_end_of_an_openvpn_walk_has_no_159_line()

    def test_ctl2_glm53_X6_rejected_gl_restore_only_with_the_owners_all_dead_setting(self):
        m = pair(3)
        probes = {'t1': {'ok': False}, 'v1': {'ok': False}}
        fa = {'t1': {'s1': 4990, 's2': 4990, 's3': 4990}}  # every server of the channel failed a moment ago, no restart due, the round pause runs: nothing to start now
        st = {'fails': {'t1': 9, 'v1': 9}, 'dead_since': 0, 'failed_at': fa, 'walk_ep': {'t1': 4980}, 'restarts': {'t1': 4990}, 'att': [4999]}
        a, _ = ov_ctl.decide(m, dict(st), probes, 5000, cfgn(round_pause=100), None, FACTS_OV)
        self.assertNotEqual(a['do'], 'gl-restore')  # default all_dead=killswitch (owner 21.11 #3)
        b, _ = ov_ctl.decide(m, dict(st), probes, 5000, cfgn(all_dead='gl', all_dead_gl_after=60, round_pause=100), None, FACTS_OV)
        self.assertEqual(b['do'], 'gl-restore')  # the user's setting, documented

    def test_ctl2_glm53_X7_decided_same_as_dsflash_ctl2_F1(self):
        self.test_ctl2_dsflash_F1_decided_a_background_handshake_never_clears_the_memory_of_the_open_walk()

    def test_ctl2_glm53_X8_rejected_a_late_verdict_is_filtered_by_its_generation_in_ov_main(self):
        src = inspect.getsource(ov_main.App.ovpn_settle)
        self.assertIn("self._ovjob[tid] != r.get('gen')", src)  # ov_ctl.resolve_pending is only called for the current job's generation

    # golden3: fixed (a normal test now, STAGE3-OPUS.ru.md)
    def test_ctl2_glm53_X9_confirmed_bridge_way_back_onto_a_removed_server(self):
        """ov_ctl.py:1409-1415 (the way back after the bridge member died) has no _gone check, unlike 1325 / 1372 / 1958 (a12-89)"""
        m = pair(4, 'v1')
        m['tunnels'][0]['servers'].remove('s1')  # the owner took the walked tunnel's server away (it still answers)
        st = {'bridge': {'from': 't1', 'since': NOW - 100}, 'fails': {'v1': 5, 't1': 0}, 'stats': {'t1': {'ring': '1' * 20, 'rtt': None, 'ok_since': NOW - 100}}}
        act, _ = self.call('ov_ctl.decide', m, st, {'t1': {'ok': True}, 'v1': {'ok': False}}, NOW, cfgn(bridge='on'), None,
                           dict(FACTS_OV, gone=['t1']))  # ov_main.own_gone: t1 stands on a removed server
        self.assertNotEqual((act['do'], act.get('tunnel')), ('switch', 't1'))
        self.assertEqual((act['do'], act['tunnel'], act['bridge']), ('server', 't1', 'walk'))  # its server change first (s2)
        m['tunnels'][0]['servers'] = []  # nothing to change to: the emergency move (an emergency is never held by _gone)
        act, _ = self.call('ov_ctl.decide', m, st, {'t1': {'ok': True}, 'v1': {'ok': False}}, NOW, cfgn(bridge='on'), None,
                           dict(FACTS_OV, gone=['t1']))
        self.assertEqual((act['do'], act['tunnel']), ('switch', 't1'))

    # ============================ ov_trans, glm53 ===================================================================================
    def _feed(self, lines):
        """lines = [(t, code key, {field: value})] -> (state, records)"""
        s = ov_trans.new()
        recs = []
        return s, recs

    def test_trans_glm53_X1_rejected_a_bridge_end_closes_the_transition_for_good(self):
        s = ov_trans.new()
        ob = lambda now, ok, car='t1': ov_trans.observe(s, now, {'wan': 'up', 'bridge': None, 'channels': {'c1': {'carrier': car, 'members': ['t1', 'v1'], 'ok': ok}},
                                                                 'tunnels': {'t1': {'server': 's1', 'proto': 'wg'}, 'v1': {'server': 'h1', 'proto': 'ovpn'}}})
        ob(0, True)
        ov_trans.feed(s, 10, 10, C('OWN-PROBE-FAIL'), [['tunnel', 't1']])
        recs = ov_trans.feed(s, 10, 10, C('OWN-BRIDGE'), [['channel', 'c1'], ['to', 'v1'], ['from', 't1'], ['phase', 'COMMITTED']])
        recs += ov_trans.feed(s, 400, 400, C('OWN-WALK-DONE'), [['tunnel', 't1'], ['bridge', 'end'], ['tried', 4]])
        self.assertEqual([r['kind'] for r in recs], ['bridge-start', 'bridge-end'])  # the walk behind the bridge ended: one record, no second one
        self.assertEqual(s['open'], {})

    def test_trans_glm53_X2_rejected_attempt_lines_do_not_carry_a_to_field(self):
        for rid in ('A01-wg-off', 'A01-ov-off'):
            _p, r = scn(rid)
            self.assertEqual([x['rule'] for x in S.judge(r) if x['rule'] in ('T-TRIED', 'T-REAL')], [])
            self.assertFalse(any(' to=' in ln for ln in r.journal if ' VPN-OWN-012 ' in ln or ' VPN-OWN-290 ' in ln))

    def test_trans_glm53_X3_unclear_no_record_for_a_failure_that_straddles_a_power_cut(self):
        _p, r = scn('F01-wg-off')
        cut = next(i for i, ln in enumerate(r.journal) if ln.startswith('# power cut'))
        before = [ln for ln in r.journal[:cut] if ' VPN-OWN-203 ' in ln]
        after = [ln for ln in r.journal[cut:] if ' VPN-OWN-203 ' in ln]
        self.assertEqual(before, [])  # the failure had not ended at the cut
        self.assertEqual(after, [])   # ... and after the boot the open transition is gone (RAM only, documented): the episode is never measured

    def test_trans_glm53_X4_rejected_a_channel_that_leaves_the_view_loses_its_open_transition(self):
        s = ov_trans.new()
        view = lambda ok, ch=True: {'wan': 'up', 'channels': {'c2': {'carrier': 't2', 'members': ['t2', 'v2'], 'ok': ok}} if ch else {},
                                    'tunnels': {'t2': {'server': 'l1', 'proto': 'wg'}}}
        ov_trans.observe(s, 0, view(True))
        ov_trans.feed(s, 5, 5, C('OWN-PROBE-FAIL'), [['tunnel', 't2']])
        self.assertIn('c2', s['open'])
        ov_trans.observe(s, 6, view(False, ch=False))  # the lane left the model (the owner switched it off): nothing to measure
        self.assertNotIn('c2', s['open'])

    # golden3: fixed (a normal test now, STAGE3-OPUS.ru.md)
    def test_trans_glm53_X5_confirmed_bridge_start_dark_time_is_left_out_of_the_no_internet_total(self):
        """ov_trans.py:359: gap_ds drops every record with b == 1; the bridge-start record's ds is the DARK time from the verdict to the bridge
        (175), e.g. 600 s when the bridge was switched on late"""
        sm = ov_trans.summary_new()
        rec = {'kind': 'bridge-start', 'channel': 'c1', 'from': 't1', 'from_server': 's1', 'from_proto': 'wg', 'to': 'v1', 'to_server': 'h1',
               'to_proto': 'ovpn', 'ds': 6000, 'tried': 3, 'bridge': 1, 'wan': 0, 'leave': 0, 'again': 0}
        ov_trans.add(sm, rec, 1000)
        d = self.call('ov_trans.day', sm, 1010)
        self.assertEqual(d['gap_ds'], 6000)
        ov_trans.add(sm, dict(rec, kind='bridge-back', ds=9000), 1005)  # the way back (through the bridge: the traffic flowed) - not counted
        self.assertEqual(self.call('ov_trans.day', sm, 1010)['gap_ds'], 6000)

    def test_trans_glm53_X6_unclear_only_the_first_round_end_is_observed(self):
        s = ov_trans.new()
        ov_trans.observe(s, 0, {'wan': 'up', 'channels': {'c1': {'carrier': 't1', 'members': ['t1', 'v1'], 'ok': True}},
                                'tunnels': {'t1': {'server': 's1', 'proto': 'wg'}}})
        ov_trans.feed(s, 5, 5, C('OWN-PROBE-FAIL'), [['tunnel', 't1']])
        ov_trans.feed(s, 20, 20, C('OWN-WALK-DONE'), [['tunnel', 't1'], ['tried', 3]])
        bad = {'wan': 'up', 'channels': {'c1': {'carrier': 't1', 'members': ['t1', 'v1'], 'ok': False}}, 'tunnels': {'t1': {'server': 's1', 'proto': 'wg'}}}
        recs = ov_trans.observe(s, 21, bad)
        self.assertEqual([r['kind'] for r in recs], ['walk-exhausted'])
        ov_trans.feed(s, 60, 60, C('OWN-WALK-DONE'), [['tunnel', 't1'], ['tried', 3]])  # the end of round 2
        self.assertIsNone(s['open']['c1']['walk'])  # not observed (ov_trans.py:255 «not o['again']»)

    # golden3: fixed (a normal test now, STAGE3-OPUS.ru.md)
    def test_trans_glm53_X7_confirmed_walk_exhausted_names_a_server_that_was_never_taken(self):
        s = ov_trans.new()
        ov_trans.observe(s, 0, {'wan': 'up', 'channels': {'c1': {'carrier': 't1', 'members': ['t1', 'v1'], 'ok': True}},
                                'tunnels': {'t1': {'server': 's1', 'proto': 'wg'}}})
        ov_trans.feed(s, 5, 5, C('OWN-PROBE-FAIL'), [['tunnel', 't1']])
        ov_trans.observe(s, 30, {'wan': 'up', 'channels': {'c1': {'carrier': 't1', 'members': ['t1', 'v1'], 'ok': False}},
                                 'tunnels': {'t1': {'server': 's3', 'proto': 'wg'}}})  # the tunnel stands on the last tried candidate
        ov_trans.feed(s, 31, 31, C('OWN-WALK-DONE'), [['tunnel', 't1'], ['tried', 3]])
        recs = ov_trans.observe(s, 32, {'wan': 'up', 'channels': {'c1': {'carrier': 't1', 'members': ['t1', 'v1'], 'ok': False}},
                                        'tunnels': {'t1': {'server': 's3', 'proto': 'wg'}}})
        self.assertEqual(recs[0]['kind'], 'walk-exhausted')
        self.assertIsNone(recs[0]['to_server'])  # no switch happened: «to» is not a server (ov_trans.py:144-149 fills it from the tunnel's current one)

    def test_trans_glm53_X8_unclear_the_flash_copy_is_throttled_to_one_write_per_ten_minutes(self):
        self.assertFalse(ov_trans.flash_due(100, 200, True))  # a power cut in the window loses the record (design: flash wear) - owner: «ничего не терять»
        self.assertTrue(ov_trans.flash_due(100, 100 + ov_trans.FLASH_EVERY, True))

    # ============================ found by this harness =============================================================================
    # golden3: fixed (a normal test now, STAGE3-OPUS.ru.md)
    def test_new_N2_confirmed_a_dead_tunnel_is_restarted_on_a_server_the_owner_removed(self):
        """the owner removes the server the dead tunnel t1 stands on (C05): the maintenance restart (VPN-OWN-065) at ov_ctl.py:1175 handshakes
        with it again; no _gone / removal check on the restart path (the server change path has it through the tunnel's own list)"""
        probs, _ = scn('C05-wg-off')
        self.assertEqual(probs, [])


    # ============================ golden3 (Opus, stage 3): the fixes beyond the stage-2 reproducers =================================
    def test_golden3_N2_a_dead_reserve_is_never_restarted_on_a_removed_server(self):
        m = pair(4, 'v1')
        st = {'fails': {'t1': 5, 'v1': 0}, 'stats': {'v1': {'ring': '1' * 20, 'rtt': None, 'ok_since': NOW - 100}}}
        probes = {'t1': {'ok': False}, 'v1': {'ok': True}}
        a, _ = self.call('ov_ctl.decide', m, st, probes, NOW, cfgn(), None, FACTS_OV)
        self.assertEqual((a['do'], a['tunnel']), ('restart', 't1'))  # the reserve's maintenance restart (its server is still the owner's)
        b, _ = self.call('ov_ctl.decide', m, st, probes, NOW, cfgn(), None, dict(FACTS_OV, gone=['t1']))
        self.assertEqual((b['do'], b['tunnel'], b['server']), ('server', 't1', 's2'))  # removed: another server, never a restart there

    def test_golden3_N2_a_lane_is_never_restarted_on_a_removed_server(self):
        m = H.model()
        st = {'fails': {'t2': 3}, 'stats': {'t2': {'ring': '0000', 'rtt': None, 'ok_since': None}}}
        f = {'ovpn_next': {'v1': False, 'v2': False}}
        probes = {'t1': {'ok': True}, 'v1': {'ok': True}, 't2': {'ok': False}, 'v2': {'ok': True}}
        a, _ = self.call('ov_ctl.decide_lanes', m, st, probes, NOW, cfgn(server_first='off', restart_every=0), H.LANES, None, f)
        b, _ = self.call('ov_ctl.decide_lanes', m, st, probes, NOW, cfgn(server_first='off', restart_every=0), H.LANES, None,
                         dict(f, gone=['t2']))
        self.assertEqual((a['do'], b['do']), ('restart', 'server'))

    def test_golden3_X4_a_lane_cookie_never_clears_the_pairs_run(self):
        st = ov_ctl._st({})
        st['run'] = ['s1', 's2']
        s2 = self.call('ov_ctl.after', st, {'do': 'server', 'tunnel': 't2', 'server': 's9', 'lane': True, 'diag': C('OWN-HS-COOKIE')},
                       False, NOW, cfgn(), None)
        self.assertEqual(s2['run'], ['s1', 's2'])
        s3 = self.call('ov_ctl.after', st, {'do': 'server', 'tunnel': 't1', 'server': 's3'}, True, NOW, cfgn(), None)
        self.assertEqual(s3['run'], [])  # the pair's own success clears it as before

    def test_golden3_H2_a_lane_signal_is_its_server_change(self):
        m = H.model()
        probes = {'t1': {'ok': True}, 'v1': {'ok': True}, 't2': {'ok': True, 'force': 'OWN-QUALITY-FAIL'}, 'v2': {'ok': True}}
        to = self.call('ov_ctl.signal_target', m, {}, 't2', NOW, cfgn())
        act, st = self.call('ov_ctl.decide_lanes', m, {}, probes, NOW, cfgn(), H.LANES, None, {'ovpn_next': {'v1': False, 'v2': False}})
        if to is None:
            self.assertEqual(act['do'], 'none')
        else:
            self.assertEqual((act['do'], act['tunnel'], act['server'], act['signal']), ('server', 't2', to, 'OWN-QUALITY-FAIL'))
            self.assertIn('t2', st['failed_at'])


if __name__ == '__main__':
    unittest.main()
