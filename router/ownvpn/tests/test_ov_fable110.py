# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-110 stage 4 of the golden-rule hunt (the final independent review): REPRODUCERS on the real code for the defects
the review found in integ/a12-110 (711cb3548). Tests only - the product is not changed. Report: private/fix-a1270/golden-hunt/
STAGE4-FABLE.ru.md (the table F1..F7 with severity and the fix proposals).

Convention (the same as test_ov_gfind110): a test of a CONFIRMED defect states the CORRECT behaviour and is an expectedFailure - it turns
into an «unexpected success» the day the product is fixed (then remove the decorator). The PIN tests state today's behaviour of a risk
that needs an owner / core decision.
a12-112 (fix/a12-110-outage, coordinator 30.11): F1, F2, F3, F4 FIXED (both twins) - their tests pass normally; F1 also with the hosts'
earlier failures inside the new 180-s hold (ovpn_fail_hold: the window of F1 shrank from 30 to 3 min, it did not vanish); F5, F6, F7 stay
expectedFailure (-111; F5 conflicts with test_ov_golden95 bridge_on_revive - a revived but already tried WireGuard server taken in the
OpenVPN gaps as a bridge - an owner decision is needed; the real 120-s login gap shows F5 on some bridge-on seeds, test_ov_seeds112).

  F1  G1/G2 (medium-high): an OpenVPN carrier dies in a NEW failure episode while its other hosts still carry the 30-minute hold of an
      EARLIER episode: the daemon builds the executor's facts (ovpn_next / ovpn_wait / ovpn_fresh / ovpn_untried) BEFORE decide() opens
      the new episode, so in the death tick the executor says «no host» - decide() ends the OpenVPN walk at once (a false VPN-OWN-159
      why=tried, 203 tried=0) and moves the pair to WireGuard without ONE OpenVPN host tried; a tick later the live host IS tried (as a
      spare). Bridge off = the owner's strict mode is skipped; bridge on = a plain 034 instead of the bridge 175 (no way back)
  F2  G9 (low-medium): the same stale fact for a dead OpenVPN member whose episode is re-opened by a new failure of the pair: VPN-OWN-159
      tunnel=v1 why=tried is said in that very tick, before any host of the new episode was tried; the real walk end is never said
  F3  G5 + account / flash protection (medium): the continuous test (ovwp2) answers by a HANDSHAKE; a server that handshakes but passes
      no traffic is taken again every ~12-17 s for ever (tested_live ignores the block and the walk memory, the gate is overridden)
  F4  G3 (low): an OpenVPN carrier's LATER round (ovpn_untried false) is started before the dead WireGuard member's untried servers
  F5  G3/G5 (low, test off + bridge on): a dead WireGuard member's later round runs while the OpenVPN carrier's untried host only waits
      for its pacing (the mirror of GR-110; the stateful harness' own I-ROUND finds it on nightly seeds 1172 / 1500 / 1521)
  F6  order (low-medium): a LANE in the list order starts from the TOP of the list, not after the failed server with the wrap
  F7  G9 (low): the «walk end said» latch of a dead OpenVPN member (ovdone) is not on flash - VPN-OWN-159 is said again after a power cut
  a12-111: F6, F7 FIXED (test_ov_fix111: both twins + the harness checks I-ONCE / the lane order) - their reproducers are normal tests now;
      F5 stays OPEN: the strict fix breaks golden95 bridge_on_revive (with the test off a revived tried WG server is found only by a
      later-round attempt in the OpenVPN gaps) - an owner decision
  R1  PIN: with the continuous test on, the pair's dead OpenVPN member logs in at every free slot of the account's gap - a dead OpenVPN
      lane (same account) never gets a slot when the pair is asked first (ov_main: «one plan per tick, the pair first»)"""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ov_stateful110 as S  # noqa: E402  (first: it puts the module's py/ on the path)
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_lane110 as L  # noqa: E402
import ov_ovpn as O  # noqa: E402

C = ov_codes.code


def cfgn(**k):
    return ov_ctl._cfg(dict({'bridge': 'off', 'return_primary': 'never'}, **k))


def lines(run, t0=0, t1=1e9):
    out = []
    for ln in run.journal:
        try:
            t = float(ln.split()[0])
        except ValueError:
            continue
        if t0 <= t <= t1 and ' VPN-OWN-54' not in ln and ' VPN-OWN-203 ' not in ln:
            out.append(ln)
    return out


# the OpenVPN carrier v1 walks h1 (dies) -> h2 (dead) -> h3 (answers) at 30 s; h1 and h2 come back at 100 s; v1 carries on h3 for 254 s
# (the episode is closed: walk_fresh 120 s) and h3 dies at 300 s. WireGuard t1 answers all the time.
F1_EVENTS = [[30, 'ov_dead', 1], [30, 'ov_dead', 2], [100, 'ov_alive', 1], [100, 'ov_alive', 2], [300, 'ov_dead', 3]]
# a12-112: the same inside the 180-s hold of ovpn_fail_hold - h3 dies at 185 s (the episode closed at ~175 s), h1 / h2 failed at ~30-50 s
# and are still held by their EARLIER episode when the death tick's facts are built
F1_EVENTS_HOLD = [[30, 'ov_dead', 1], [30, 'ov_dead', 2], [100, 'ov_alive', 1], [100, 'ov_alive', 2], [185, 'ov_dead', 3]]


class Fable(unittest.TestCase):
    maxDiff = None

    # ---- F1 -----------------------------------------------------------------------------------------------------------------------
    def test_F1_ovpn_carrier_new_episode_bridge_off_tries_its_hosts_before_wireguard(self):
        """owner 27.11: bridge OFF + the OpenVPN carrier fails while WG is alive -> STRICT: every distinct OpenVPN server once, the LAN
        waits, only then WG. Today: 034 to=t1 in the death tick (203 tried=0, 159 why=tried), h1 is tried one second LATER (ok=true)"""
        for test in ('off', 'on'):
            for ev, t0 in ((F1_EVENTS, 300), (F1_EVENTS_HOLD, 185)):
                r = S.run_spec({'seed': 'F1', 'n': 3, 'm': 3, 'ticks': t0 + 120, 'bridge': 'off', 'carrier': 'v1', 'test': test,
                                'events': ev})
                after = lines(r, t0)
                first = next((ln for ln in after if ' VPN-OWN-290 ' in ln or ' VPN-OWN-034 ' in ln), '')
                self.assertIn(' VPN-OWN-290 ', first, (test, t0, after))  # a host of the carrier's own protocol first
                self.assertEqual(r.final['carrier'], 'v1', after)  # h1 answers: the pair never needed the other protocol
                self.assertEqual([x['rule'] for x in S.judge(r)], [], (test, t0))

    def test_F1_ovpn_carrier_new_episode_bridge_on_is_a_bridge_with_its_way_back(self):
        """bridge ON (the product default): the LAN goes through WG as a BRIDGE (175), the OpenVPN hosts are walked behind it and the LAN
        comes back (034 bridge=back). Today: a plain 034 (no mark, no way back; return_primary is 'never' by default) - the LAN stays on
        the reserve although the primary's host h1 answers one second later"""
        for ev, t0 in ((F1_EVENTS, 300), (F1_EVENTS_HOLD, 185)):
            r = S.run_spec({'seed': 'F1b', 'n': 3, 'm': 3, 'ticks': t0 + 220, 'bridge': 'on', 'carrier': 'v1', 'test': 'on', 'events': ev})
            after = lines(r, t0)
            self.assertTrue(any(' VPN-OWN-175 ' in ln for ln in after), after)
            self.assertEqual(r.final['carrier'], 'v1', after)
            self.assertEqual([x['rule'] for x in S.judge(r)], [], t0)

    def test_F1_root_cause_the_facts_of_the_death_tick_belong_to_the_old_episode(self):
        """the mechanism, pure controller (a12-112: FIXED - was the PIN of the defect): the executor's answer in the death tick belongs to
        the OLD episode (the daemon built it before decide() opened the new one) - decide() neither moves nor says the walk end in that tick;
        with the facts of the NEW episode (the next tick: a host to try) it walks the carrier's own channel"""
        m = S.model_pair(3)
        m['channels'][0]['active'] = 'v1'
        st = {'fails': {'v1': 2, 't1': 0}, 'last_switch': 0, 'stats': {'t1': {'ring': '1' * 20, 'rtt': None, 'ok_since': 0}}}
        pr = {'t1': {'ok': True}, 'v1': {'ok': False}}
        stale = {'ovpn_next': {'v1': False}, 'ovpn_wait': {}, 'ovpn_fresh': {}, 'ovpn_untried': {'v1': False}}
        act, st2 = ov_ctl.decide(m, st, pr, 1000, cfgn(fails_needed=3), None, stale)
        self.assertEqual((act['do'], act.get('tunnel'), act.get('why')), ('none', 'v1', 'ovpn_episode'))
        self.assertEqual(st2['walk_ep'].get('v1'), 1000)  # the episode was opened in THIS call - the facts were built before it
        self.assertNotIn({'code': C('OWN-WALK-DONE'), 'tunnel': 'v1', 'why': 'tried'}, st2['ev'])
        fresh = {'ovpn_next': {'v1': True}, 'ovpn_wait': {}, 'ovpn_fresh': {}, 'ovpn_untried': {'v1': True}}
        st2['ev'] = []
        act, _ = ov_ctl.decide(m, st2, pr, 1001, cfgn(fails_needed=3), None, fresh)
        self.assertEqual((act['do'], act.get('tunnel')), ('server', 'v1'))
        act, _ = ov_ctl.decide(m, st, pr, 1000, cfgn(fails_needed=3), None, fresh)
        self.assertEqual((act['do'], act.get('tunnel'), act.get('why')), ('none', 'v1', 'ovpn_episode'))  # whatever the facts say
        old = {'ovpn_next': {'v1': False}, 'ovpn_wait': {}, 'ovpn_fresh': {}}  # a caller without the -110 fact: the old behaviour
        act, _ = ov_ctl.decide(m, st, pr, 1000, cfgn(fails_needed=3), None, old)
        self.assertEqual((act['do'], act.get('tunnel')), ('switch', 't1'))

    # ---- F2 -----------------------------------------------------------------------------------------------------------------------
    def test_F2_no_walk_end_of_a_dead_ovpn_member_before_a_host_of_its_new_episode_was_tried(self):
        """shrunk from the stateful seed 48: v1 dies at 163 (its walk ends, the pair goes to t1), every WG server dies at 589 = a NEW
        failure of the pair = a new episode for v1 too. Today: «VPN-OWN-159 tunnel=v1 why=tried» at 590 (no host tried yet), the hosts
        h1 / h2 are tried at 614 / 629 and their walk end is never said (trace_conform G-OV fires on the next test round)"""
        r = S.run_spec({'seed': 48, 'n': 5, 'm': 2, 'ticks': 889, 'bridge': 'off', 'carrier': 'v1', 'test': 'on',
                        'events': [[163, 'ov_all', 'dead'], [589, 'wg_all', 'dead']]})
        j = lines(r, 589)
        end = [float(ln.split()[0]) for ln in j if ' VPN-OWN-159 ' in ln and 'tunnel=v1' in ln]
        tries = [float(ln.split()[0]) for ln in j if ' VPN-OWN-290 ' in ln]
        self.assertTrue(end and tries, j)
        self.assertGreaterEqual(end[0], tries[0], j)  # the walk end after the first attempt of the new episode, never before
        self.assertEqual([x['rule'] for x in S.judge(r)], [])

    # ---- F3 -----------------------------------------------------------------------------------------------------------------------
    def test_F3_a_test_answer_of_a_server_whose_real_attempt_just_failed_is_not_taken_again_at_once(self):
        """every member dead, the continuous test on. Server s2 answers the test's HANDSHAKE (warm_note True) but its real tunnel passes
        no traffic (the asynchronous change fails by pending_wait). Correct: after the first failed real attempt the server is left
        alone for its block (or a growing pause). Today: taken again after EVERY test answer - 6 real changes in ~70 s, strike 6, the
        storm guard and the block overridden (gate walk=True, tested_live blocked={}), failed_at rewritten each time (a flash write of
        kind 'fail' each time: up to ov_persist.FAIL_CAP = 180 an hour)"""
        m = S.model_pair(3)
        cfg = cfgn(test='on')
        st = {'fails': {'v1': 5, 't1': 5}, 'walk_ep': {'v1': 900, 't1': 900}, 'dead_since': 900,
              'failed_at': {'t1': {'s1': 905, 's2': 911, 's3': 917}}, 'walk_done': 't1'}
        f = {'ovpn_next': {'v1': False}, 'ovpn_wait': {}, 'ovpn_fresh': {}, 'ovpn_untried': {'v1': False}}
        pr = {'t1': {'ok': False}, 'v1': {'ok': False}}
        now, taken = 1000, []
        for _ in range(6):
            st = ov_ctl.warm_note(st, 's2', True, now, cfg)  # the test interface got the handshake of s2
            act, st = ov_ctl.decide(m, st, pr, now + 1, cfg, None, f)
            if act.get('do') == 'server':
                taken.append((now + 1, act['server']))
                st = ov_ctl.start_pending(st, act, now + 1, cfg)
                t = now + 1
                while 't1' in st.get('pending', {}):  # no traffic through the tunnel on s2: judged failed after pending_wait
                    t += 1
                    _a, st = ov_ctl.decide(m, st, pr, t, cfg, None, f)
                now = t
            else:
                now += 7
            st['ev'] = []
        self.assertLessEqual(len(taken), 2, taken)
        self.assertLessEqual(st['strikes']['s2'][0], 2)

    # ---- F4 -----------------------------------------------------------------------------------------------------------------------
    def test_F4_ovpn_carriers_later_round_never_before_the_wireguard_members_untried_servers(self):
        """G3 («a new round only when every server of BOTH protocols was tried»), the mirror of GR-110: every member dead, the OpenVPN
        carrier's hosts are all tried (ovpn_untried false) and the executor offers a host AGAIN (the continuous test's next login, or a
        hold that ended); the dead WireGuard member t1 still has the untried s2..s4. Today: the OpenVPN later round starts first (with
        the test on: right after decide said «159 v1 why=tried» in the same call)"""
        m = S.model_pair(4)
        m['channels'][0]['active'] = 'v1'
        for test in ('off', 'on'):
            st = {'fails': {'v1': 5, 't1': 5}, 'walk_ep': {'v1': 900, 't1': 900}, 'dead_since': 900, 'failed_at': {'t1': {'s1': 905}}}
            f = {'ovpn_next': {'v1': True}, 'ovpn_wait': {}, 'ovpn_fresh': {}, 'ovpn_untried': {'v1': False}}
            act, _ = ov_ctl.decide(m, st, {'t1': {'ok': False}, 'v1': {'ok': False}}, 1000, cfgn(test=test), None, f)
            self.assertEqual((act['do'], act.get('tunnel')), ('server', 't1'), (test, act))

    # ---- F5 -----------------------------------------------------------------------------------------------------------------------
    def test_F5_no_later_round_of_the_wireguard_member_while_the_ovpn_carriers_untried_host_waits(self):
        """shrunk from the stateful seed 1172 (test off, bridge on): t1's servers were all tried in its open episode; the OpenVPN carrier
        dies at 415 and its untried hosts wait for the login gap - t1's later round (s6 at 426, s6 again at 442) ran in between.
        a12-111 (owner 01.12 ~07:00, option A «проба моста»): ONE bridge probe per OpenVPN gap, no later round (I-ROUND / I-PROBE)"""
        r = S.run_spec({'seed': 1172, 'n': 6, 'm': 4, 'ticks': 535, 'bridge': 'on', 'carrier': 'v1', 'test': 'off',
                        'events': [[32, 'powercut', None], [218, 'wg_all', 'dead'], [287, 'ov_dead', 2], [415, 'ov_all', 'dead']]})
        self.assertEqual([p for p in r.problems if p[0] in ('I-ROUND', 'I-PROBE')], [])
        probes = [ln for ln in r.journal if ' VPN-OWN-012 ' in ln and 'tunnel=t1' in ln and 'probe=true' in ln]
        self.assertEqual(len(probes), 1, probes)  # s6 at 426 - in the one gap before the OpenVPN walk ended (442)
        self.assertEqual([x['rule'] for x in S.judge(r)], [])

    # ---- F6 -----------------------------------------------------------------------------------------------------------------------
    def test_F6_a_lane_in_the_list_order_goes_on_after_the_failed_server_with_the_wrap(self):
        """owner 23.11 15:42 + Help «по списку GL - следующий по списку после отказавшего, в конце списка по кругу; это действует и в
        паре, и в полосах». The stage-2 scenario LA07 starts on the LAST server only (there «the top of the list» = «after the failed
        one»); from the 2nd..4th server the lane takes l1 first"""
        for start in (1, 2, 3):
            r = L.LaneRun({'n': 3, 'k': 5, 'ticks': 300, 'bridge': 'off', 'events': [[30, 'l_all', 'dead']], 'start': start,
                           'order': 'list'})
            r.run()
            self.assertEqual(L.lchk_l_order(r), [], start)

    def test_F6_the_pair_in_the_list_order_does_wrap(self):
        """the pair's walk (walk_pick, ov_model.ranked 'after') follows the rule - only the lane path (_lane_select) does not"""
        m = S.model_pair(5)
        m['tunnels'][0]['active'] = 's3'
        s = ov_ctl._st({})
        to, _f, _u = ov_ctl.walk_pick(m, s, 't1', 1000, cfgn(server_order='list'), {}, [], True, True)
        self.assertEqual(to, 's4')

    # ---- F7 -----------------------------------------------------------------------------------------------------------------------
    def test_F7_the_walk_end_of_a_dead_ovpn_member_is_said_once_per_episode_also_across_a_power_cut(self):
        r = S.run_spec({'seed': 'F7', 'n': 3, 'm': 2, 'ticks': 500, 'bridge': 'off', 'carrier': 't1', 'test': 'on',
                        'events': [[30, 'wg_all', 'dead'], [30, 'ov_all', 'dead'], [200, 'powercut', None]]})
        end = [ln for ln in r.journal if ' VPN-OWN-159 ' in ln and 'tunnel=v1' in ln]
        self.assertEqual(len(end), 1, end)

    # ---- R1 -----------------------------------------------------------------------------------------------------------------------
    def test_R1_pin_the_pairs_test_login_and_a_lanes_untried_host_become_free_in_the_same_tick(self):
        """PIN (the policy level; the daemon's order «the pair's plan first, the lanes only when the pair does nothing» then gives the
        slot to the pair every time): the account's login gap ends for the pair's tested host (a later round) and for a lane's UNTRIED
        host at the same second - whoever is asked first logs in and the other waits one more full gap"""
        cfg = {'login_gap': 120, 'unclean_pause': 0}
        acct = {'logins': [0, 120, 240], 'last': 240}  # the account's logins so far (shared by every member: ov_main._ovlogins_in)
        pair = dict(acct, soft={'10.8.0.1': [1, 250]}, held={'10.8.0.1': 2050})  # the pair's host failed in this episode
        self.assertFalse(O.may_try(pair, '10.8.0.1', 359, cfg, {'ep': 100, 'testing': True})[0])
        self.assertFalse(O.may_try(dict(acct), '10.9.9.9', 359, cfg, {'ep': 100})[0])
        self.assertTrue(O.may_try(pair, '10.8.0.1', 360, cfg, {'ep': 100, 'testing': True})[0])  # no soft hold while testing
        self.assertTrue(O.may_try(dict(acct), '10.9.9.9', 360, cfg, {'ep': 100})[0])  # the lane's untried host: free in the same tick
        after = dict(acct, logins=[0, 120, 240, 360], last=360)  # the pair went first
        ok, code, at = O.may_try(after, '10.9.9.9', 361, cfg, {'ep': 100})
        self.assertEqual((ok, code, at), (False, C('OWN-OVPN-LOGIN-GAP'), 480))


if __name__ == '__main__':
    unittest.main()
