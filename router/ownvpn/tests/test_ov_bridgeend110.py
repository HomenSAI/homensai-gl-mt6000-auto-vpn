# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-110 fixes found by the -110 test methods (TEST-METHODS-RESEARCH-110; branch fix/a12-110-bridgeend). Every pure call
is replayed on the Lua twin (Twin, ov_driver_srv.lua).
  K110-1  (stateful test SF-1 seed 22 / nightly seed 67) an OpenVPN member walked behind the bridge that runs out of hosts ends the bridge
          with VPN-OWN-159 bridge=end (why=tried | cap | the wait code) - before: no journal line at all («if not ovpn_known(bf)»), the
          203 transition stayed open and closed minutes later as a bogus bridge-back. Both paths of decide (the bridge member alive /
          every member dead); a WireGuard member keeps its tried= count.
  K110-3  (trace test, stand -109 lanes83 c9) a lane that walked every server of its channel and moves to its member of the other
          protocol says its walk end first: VPN-OWN-159 lane=<channel> tunnel=<the walked tunnel> tried=N (an OpenVPN lane: why=) in the
          tick of the 034 lane=true, flushed BEFORE that move (ov_main, both twins).
  GR-110  (mutation test -110, private/wt-110-muttests test_ov_mut110, report «Real product defects» 3) the golden rule across protocols:
          every member dead, the WireGuard carrier's walk over (159) - its SECOND round (a failed server again / a restart) no longer
          starts while a dead member of the other protocol has an untried server / host (the executor's next host now, or one that only
          waits for its pacing: the kill switch holds with that wait); with nothing untried left anywhere the later round goes on as before.
  CT-110  (owner 30.11 ~16:30: «когда интернета нет, все хосты сдохли - постоянно тестировать по двум протоколам, моментально
          восстанавливаемся») the continuous test of the all-dead state: ov_ctl.test_cands / tested_live (an answer is taken at once, the
          test replaces the WireGuard later rounds, OpenVPN goes on at the account's pace), ov_main.App.test_step on both twins (the
          throw-away interface ovwp2, the window, the answer, the WAN stop, VPN-OWN-540..542), the stateful harness with the REAL
          test_step: one WireGuard server back -> carried within 15 s; OpenVPN back during the test; the WAN down / up; the Lua twin."""
import json
import os
from pathlib import Path
import random
import re
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402,F401 (through the twin)
import ov_import  # noqa: E402
import ov_model  # noqa: E402
from test_ov_srv import LUA, Twin, base, wg  # noqa: E402
import ov_stateful110 as S  # noqa: E402
import test_ov_c9_91 as C9  # noqa: E402
import test_ov_lane92 as L92  # noqa: E402
from test_ov_lane87 import Lanes, CFG as LCFG, NOW as LNOW  # noqa: E402
import test_ov_hold as H  # noqa: E402

C = ov_codes.code
FACTS = {'late': False, 'no_penalty': False, 'sessions': 2}
NOW = 1000.0
DEAD = {'ok': False, 'gen': 0}
LIVE = {'ok': True, 'rtt': 20, 'gen': 0}


def pair():
    """The pair c1 = WireGuard t1 (s1 s2 s3, primary) + OpenVPN v1 (three hosts; its executor walks them)."""
    m = base()
    m['channels'] = m['channels'][:1]
    return ov_model.effective(ov_import.upgrade(m))


def pair_wg():
    """The pair c1 = WireGuard t1 (s1 active, s2, s3, s7; primary) + WireGuard t2 (s4 active, s5) - test_ov_mut110.model()."""
    m = base()
    m['servers'] += [wg('s7', '203.0.113.7')]
    m['servers'][3]['country'] = m['servers'][4]['country'] = 'de'
    m['tunnels'][0]['servers'] = ['s1', 's2', 's3', 's7']
    m['tunnels'][1].update(countries=['de'], servers=['s4', 's5'])
    m['tunnels'][1].pop('other', None)
    m['openvpn'] = []
    m['channels'] = [{'id': 'c1', 'role': 'pair', 'table': 5201, 'prio': 5290, 'mark': None, 'targets': None, 'members': ['t1', 't2'],
                      'active': 't1', 'primary': 't1'}]
    return ov_model.effective(ov_import.upgrade(m))


def walk_end(st, **k):
    return [e for e in st['ev'] if e['code'] == C('OWN-WALK-DONE') and all(e.get(a) == b for a, b in k.items())]


class K110_1(Twin):
    """The bridge from the OpenVPN member v1: the LAN rides t1 (WireGuard), v1's hosts are walked behind it."""

    def decide(self, st, probes, facts, cfg=None):
        return self.call('ov_ctl.decide', pair(), st, probes, NOW, dict({'bridge': 'on'}, **(cfg or {})), True, dict(FACTS, **facts))

    def bridged(self, **k):
        st = {'bridge': {'from': 'v1', 'since': NOW - 60}, 'fails': {'v1': 5}, 'walk_ep': {'v1': NOW - 70, 't1': NOW - 70},
              'last_switch': NOW - 60, 'stats': {'t1': {'ring': '1' * 10, 'rtt': 20, 'ok_since': NOW - 60}}}
        st.update(k)
        return st

    def test_ovpn_bridge_ends_with_159_while_the_bridge_member_carries(self):
        _a, s = self.decide(self.bridged(), {'t1': LIVE, 'v1': DEAD}, {'ovpn_next': {'v1': False}, 'ovpn_fresh': {'v1': True}})
        self.assertNotIn('bridge', s)  # the bridge ended: t1 stays the carrier
        self.assertEqual(walk_end(s), [{'code': C('OWN-WALK-DONE'), 'tunnel': 'v1', 'bridge': 'end', 'why': 'tried'}])  # -109: []
        self.assertEqual(s['bridge_end'], NOW)

    def test_ovpn_bridge_ends_with_159_when_every_member_is_dead(self):
        st = self.bridged(fails={'v1': 5, 't1': 5})
        _a, s = self.decide(st, {'t1': DEAD, 'v1': DEAD}, {'ovpn_next': {'v1': False}, 'ovpn_fresh': {'v1': True}})
        self.assertNotIn('bridge', s)
        self.assertEqual(walk_end(s, tunnel='v1'), [{'code': C('OWN-WALK-DONE'), 'tunnel': 'v1', 'bridge': 'end', 'why': 'tried'}])

    def test_the_cap_ended_walk_names_the_cap(self):
        """the executor still offers a host, but the walk's safety cap is over (ovpn_cap s since the episode start): why=cap"""
        _a, s = self.decide(self.bridged(), {'t1': LIVE, 'v1': DEAD}, {'ovpn_next': {'v1': True}, 'ovpn_fresh': {'v1': True},
                                                                         'ovpn_cap': {'v1': 30}})
        self.assertNotIn('bridge', s)
        self.assertEqual(walk_end(s), [{'code': C('OWN-WALK-DONE'), 'tunnel': 'v1', 'bridge': 'end', 'why': 'cap'}])

    def test_a_host_left_keeps_the_bridge_and_says_nothing(self):
        a, s = self.decide(self.bridged(), {'t1': LIVE, 'v1': DEAD}, {'ovpn_next': {'v1': True}, 'ovpn_fresh': {'v1': True}})
        self.assertEqual((a['do'], a['tunnel'], a.get('bridge')), ('server', 'v1', 'walk'))
        self.assertEqual(s['bridge']['from'], 'v1')
        self.assertEqual(walk_end(s), [])

    def test_a_wireguard_bridge_end_keeps_its_tried_count(self):
        m = pair()
        m['channels'][0]['active'] = 'v1'
        st = {'bridge': {'from': 't1', 'since': NOW - 60}, 'fails': {'t1': 5}, 'walk_ep': {'t1': NOW - 70, 'v1': NOW - 70},
              'last_switch': NOW - 60, 'failed_at': {'t1': {'s1': NOW - 70, 's2': NOW - 50, 's3': NOW - 40}},
              'stats': {'v1': {'ring': '1' * 10, 'rtt': 20, 'ok_since': NOW - 60}}}
        _a, s = self.call('ov_ctl.decide', m, st, {'t1': DEAD, 'v1': LIVE}, NOW, {'bridge': 'on'}, True,
                          dict(FACTS, ovpn_next={'v1': True}))
        self.assertNotIn('bridge', s)
        self.assertEqual(walk_end(s), [{'code': C('OWN-WALK-DONE'), 'tunnel': 't1', 'bridge': 'end', 'tried': 3}])


class K110_3(Lanes):
    def test_lane_walk_end_is_said_with_its_move_to_the_other_protocol(self):
        st = L92.suspect(['s8', 's9', 's12', 's13', 's14'])
        act, s = self.lanes(st, {'t2': False, 'v2': True}, model=L92.big(), cfg=dict(LCFG, warm='off'))
        self.assertEqual((act['do'], act['tunnel'], act['from'], act['lane']), ('switch', 'v2', 't2', True))
        self.assertEqual(walk_end(s), [{'code': C('OWN-WALK-DONE'), 'tunnel': 't2', 'lane': 'c2', 'tried': 5}])  # -109: no line

    def test_no_walk_end_while_a_server_is_untried(self):
        act, s = self.lanes(L92.suspect(['s8', 's9']), {'t2': False, 'v2': True}, model=L92.big(), cfg=dict(LCFG, warm='off'))
        self.assertEqual((act['do'], act['server']), ('server', 's12'))
        self.assertEqual(walk_end(s), [])

    def openvpn_lane(self, facts):
        m = H.model()
        H.chan(m, 'c2')['active'] = 'v2'
        st = {'fails': {'v2': 2}, 'walk_ep': {'v2': LNOW - 200}, 'stats': {'v2': {'ring': '00', 'rtt': None, 'ok_since': None}},
              'restarts': {'v2': LNOW - 10}}
        return self.call('ov_ctl.decide_lanes', m, st, {'t2': True, 'v2': False}, LNOW, LCFG, L92.ON, True, facts)

    def test_an_openvpn_lane_names_why(self):
        act, s = self.openvpn_lane({'ovpn_next': {'v2': False}})
        self.assertEqual((act['do'], act['tunnel'], act['from']), ('switch', 't2', 'v2'))
        self.assertEqual(walk_end(s), [{'code': C('OWN-WALK-DONE'), 'tunnel': 'v2', 'lane': 'c2', 'why': 'tried'}])
        act, s = self.openvpn_lane({'ovpn_next': {'v2': False}, 'ovpn_wait': {'v2': [C('OWN-OVPN-LOGIN-GAP'), LNOW + 60]}})
        self.assertEqual(act['do'], 'switch')
        self.assertEqual(walk_end(s)[0]['why'], C('OWN-OVPN-LOGIN-GAP'))

    def test_the_stand_c9_walk_ends_with_159_in_the_tick_of_the_move(self):
        """the stand sequence of lanes83 c9 (test_ov_c9_91): nine home servers of t2, then v2 - the move's tick carries the walk end"""
        m, now, st = C9.model(), C9.T0, C9.state()
        probes = {'t1': True, 'v1': True, 't2': False, 'v2': True}
        ends = []
        while now < C9.T0 + 300:
            _act, st = self.call('ov_ctl.decide', m, st, probes, now, C9.CFG, True, C9.FACTS)
            la, st = self.call('ov_ctl.decide_lanes', m, st, probes, now, C9.CFG, C9.LANES, True, C9.FACTS)
            ends += [(now, e) for e in walk_end(st)]
            if la['do'] == 'server':
                m = ov_model.apply_server(m, 't2', la['server'])
                st = self.call('ov_ctl.start_pending', st, la, now, C9.CFG)
            elif la['do'] == 'switch':
                break
            st['ev'] = []
            st = self.call('ov_ctl.prune', st, now, C9.CFG)
            now += 1.0
        self.assertEqual(la['do'], 'switch')
        self.assertEqual(ends, [(now, {'code': C('OWN-WALK-DONE'), 'tunnel': 't2', 'lane': 'c2', 'tried': 9})])


class FlushOrder(unittest.TestCase):
    """ov_main (both twins): the controller's events of decide_lanes are flushed BEFORE the lane's move is executed (its 034 line)."""

    def order(self, path, decide, flush, move):
        src = path.read_text(encoding='utf-8')
        i = src.index(decide)
        j = src.index(flush, i)
        k = src.index(move, i)
        self.assertLess(j, k, path.name)

    def test_py(self):
        self.order(PKG / 'py' / 'ov_main.py', 'ov_ctl.decide_lanes(', 'self.flush_ev(st)', 'self.lane_switch(')

    def test_lua(self):
        self.order(PKG / 'lua' / 'ov_main.lua', 'Ctl.decide_lanes(', 'self:flush_ev(st)', 'self:lane_switch(')


class GoldenRounds(Twin):
    """Every member dead; the WireGuard carrier t1 tried s1 s2 s3 in this walk (its walk is over)."""

    def decide(self, facts, cfg=None, m=None, st=None):
        st = st or {'fails': {'t1': 5, 'v1': 5}, 'cdead': {'t1': NOW - 60}, 'walk_ep': {'t1': NOW - 50, 'v1': NOW - 50},
                    'failed_at': {'t1': {'s1': NOW - 40, 's2': NOW - 30, 's3': NOW - 29}}}
        return self.call('ov_ctl.decide', m or pair(), st, {'t1': DEAD, 'v1': DEAD}, NOW, cfg or {}, True, dict(FACTS, **facts))

    def test_the_untried_openvpn_host_goes_before_wireguards_second_round(self):
        a, s = self.decide({'ovpn_next': {'v1': True}})
        self.assertEqual((a['do'], a['tunnel']), ('server', 'v1'))  # -109: server t1 s2 (the second round)
        self.assertEqual(walk_end(s), [{'code': C('OWN-WALK-DONE'), 'tunnel': 't1', 'tried': 3}])

    def test_also_with_the_bridge_on(self):
        a, _s = self.decide({'ovpn_next': {'v1': True}}, {'bridge': 'on'})
        self.assertEqual((a['do'], a['tunnel']), ('server', 'v1'))

    def test_a_host_waiting_for_its_pace_holds_the_lan(self):
        """the next untried host waits for the account's login gap: the kill switch holds with that wait - no WireGuard round meanwhile"""
        for cfg in ({}, {'bridge': 'on'}):
            a, _s = self.decide({'ovpn_next': {'v1': False}, 'ovpn_fresh': {'v1': True},
                                 'ovpn_wait': {'v1': [C('OWN-OVPN-LOGIN-GAP'), NOW + 60]}}, cfg)
            self.assertEqual((a['do'], a['code'], a['retry_at'], a.get('rule')), ('none', C('OWN-OVPN-LOGIN-GAP'), NOW + 60, 'ovpn_login_gap'),
                             cfg)

    def test_the_account_pause_is_no_untried_host(self):
        """F95G-01: a refused account ends that walk - the WireGuard round goes on (no stall of the LAN for the pause)"""
        a, _s = self.decide({'ovpn_next': {'v1': False}, 'ovpn_fresh': {'v1': True},
                             'ovpn_wait': {'v1': [C('OWN-OVPN-AUTH-PAUSE'), NOW + 600]}})
        self.assertEqual((a['do'], a['tunnel']), ('server', 't1'))

    def test_nothing_untried_anywhere_the_later_round_goes_on(self):
        a, s = self.decide({'ovpn_next': {'v1': False}})
        self.assertEqual((a['do'], a['tunnel']), ('server', 't1'))  # as before: the later round, paced by round_pause
        self.assertEqual(walk_end(s), [{'code': C('OWN-WALK-DONE'), 'tunnel': 't1', 'tried': 3}])

    def test_the_cap_ended_openvpn_walk_lets_the_round_go(self):
        a, _s = self.decide({'ovpn_next': {'v1': True}, 'ovpn_cap': {'v1': 30}})
        self.assertEqual((a['do'], a['tunnel']), ('server', 't1'))

    def test_an_untried_carrier_server_still_goes_first(self):
        st = {'fails': {'t1': 5, 'v1': 5}, 'cdead': {'t1': NOW - 60}, 'walk_ep': {'t1': NOW - 50, 'v1': NOW - 50},
              'failed_at': {'t1': {'s1': NOW - 40, 's2': NOW - 30}}}
        a, s = self.decide({'ovpn_next': {'v1': True}}, st=st)
        self.assertEqual((a['do'], a['tunnel'], a['server']), ('server', 't1', 's3'))
        self.assertEqual(walk_end(s), [])

    def test_a_wireguard_reserve_with_an_untried_server(self):
        st = {'fails': {'t1': 5, 't2': 5}, 'cdead': {'t1': NOW - 60}, 'walk_ep': {'t1': NOW - 50, 't2': NOW - 50},
              'failed_at': {'t1': {'s1': NOW - 40, 's2': NOW - 30, 's3': NOW - 29, 's7': NOW - 28}, 't2': {'s4': NOW - 45}}}
        a, _s = self.call('ov_ctl.decide', pair_wg(), st, {'t1': DEAD, 't2': DEAD}, NOW, {}, True, FACTS)
        self.assertEqual((a['do'], a['tunnel'], a['server']), ('server', 't2', 's5'))  # -109: t1's second round first


class Harness(unittest.TestCase):
    """the stateful harness's I-ROUND invariant on the shrunk scenario (every server and host dies at once)"""

    def test_no_interleaved_rounds(self):
        import ov_stateful110 as S
        for bridge in ('off', 'on'):
            r = S.run_spec({'seed': 'GR-110', 'n': 4, 'm': 3, 'ticks': 400, 'bridge': bridge, 'carrier': 't1',
                            'events': [[20, 'wg_all', 'dead'], [20, 'ov_all', 'dead']]})
            self.assertEqual([p for p in r.problems if p[0] == 'I-ROUND'], [], bridge)
            lines = [ln for ln in r.journal if re.search(r' VPN-OWN-(012 tunnel=t1 server=|290 )', ln)]
            first_ov = next(i for i, ln in enumerate(lines) if ' VPN-OWN-290 ' in ln)
            # a12-112: the FIRST OpenVPN round (each host once) - its later rounds come every ovpn_fail_hold (180 s) now and may alternate
            # with t1's later rounds once both protocols were walked (owner 30.11: a new round after the hold)
            t0 = float(lines[first_ov].split()[0])
            ends = [float(ln.split()[0]) for ln in r.journal if ' VPN-OWN-159 ' in ln and 'tunnel=v1' in ln and float(ln.split()[0]) >= t0]
            t_end = ends[0] if ends else 1e9  # the walk end of v1 (VPN-OWN-159) closes its first round
            last_ov = max(i for i, ln in enumerate(lines) if ' VPN-OWN-290 ' in ln and float(ln.split()[0]) <= t_end)
            wg1 = [ln.split('server=')[1].split()[0] for ln in lines[:first_ov]]
            self.assertEqual(sorted(wg1), ['s2', 's3', 's4'], lines)  # the WireGuard walk (s1 died), once each
            self.assertFalse(any(' tunnel=t1 ' in ln for ln in lines[first_ov:last_ov]), lines)  # no t1 round between the OpenVPN hosts


# ---------------------------------------------------------------------------------------------------------------------------- CT-110
# a12-110 (owner 30.11 ~16:30): «когда определили, что интернета нет, все хосты сдохли - мы всё равно должны постоянно тестировать по двум
# каналам, по двум протоколам; интернет может в любой момент появиться - моментально восстанавливаемся»
TON = {'test': 'on'}


def dead_all(**k):
    st = {'fails': {'t1': 5, 'v1': 5}, 'cdead': {'t1': NOW - 60}, 'walk_ep': {'t1': NOW - 50, 'v1': NOW - 50}, 'dead_since': NOW - 50,
          'failed_at': {'t1': {'s1': NOW - 40, 's2': NOW - 30, 's3': NOW - 29}}}
    st.update(k)
    return st


class TestCands(Twin):
    def cands(self, st, cfg=TON, facts=None, m=None):
        return self.call('ov_ctl.test_cands', m or pair(), st, NOW, cfg, dict(FACTS, **(facts or {})))

    def test_every_wireguard_server_of_a_dead_pair_but_the_active_one(self):
        self.assertEqual(self.cands(dead_all()), [['t1', 's2'], ['t1', 's3']])
        st = dead_all(fails={'t1': 5, 't2': 5})
        self.assertEqual(self.cands(st, m=pair_wg()), [['t1', 's2'], ['t1', 's3'], ['t1', 's7'], ['t2', 's5']])

    def test_no_test_while_a_member_answers_the_wan_is_down_or_it_is_off(self):
        self.assertIsNone(self.cands(dead_all(fails={'t1': 5, 'v1': 1})))
        self.assertIsNone(self.cands(dead_all(wan='down')))
        self.assertIsNone(self.cands(dead_all(), cfg={}))  # the controller's own default: off (the product: on)
        self.assertIsNone(self.cands(dead_all(), facts={'late': True}))
        self.assertIsNone(self.cands(dead_all(), cfg={'test': 'on', 'server_first': 'off'}))

    def test_never_a_tunnel_whose_attempt_is_in_flight(self):
        self.assertIsNone(self.cands(dead_all(pending={'t1': ['server', 's2', NOW - 2, 0, 1]})))


class Live(Twin):
    def decide(self, st, facts=None, cfg=TON, m=None, probes=None):
        return self.call('ov_ctl.decide', m or pair(), st, probes or {'t1': DEAD, 'v1': DEAD}, NOW, cfg, True,
                         dict(FACTS, **(facts or {'ovpn_next': {'v1': False}})))

    def test_an_answer_of_the_test_is_taken_at_once(self):
        a, s = self.decide(dead_all(warm={'ok': {'s3': NOW - 2}}))
        self.assertEqual((a['do'], a['tunnel'], a['server'], a.get('fresh')), ('server', 't1', 's3', True))
        self.assertTrue(ov_ctl.asynchronous(a))  # no probe wait inside the tick

    def test_an_answer_older_than_the_outage_is_no_evidence(self):
        a, _s = self.decide(dead_all(warm={'ok': {'s3': NOW - 51}}))
        self.assertEqual((a['do'], a['code']), ('none', C('OWN-ALL-DEAD')))

    def test_the_test_replaces_the_wireguard_later_rounds(self):
        a, _s = self.decide(dead_all())
        self.assertEqual((a['do'], a['code'], a['all_dead']), ('none', C('OWN-ALL-DEAD'), True))  # the kill switch holds; testing goes on
        a, _s = self.decide(dead_all(), cfg={})
        self.assertEqual((a['do'], a['tunnel']), ('server', 't1'))  # the test off: the later round as before

    def test_the_untried_round_still_goes(self):
        a, _s = self.decide(dead_all(failed_at={'t1': {'s1': NOW - 40, 's2': NOW - 30}}))
        self.assertEqual((a['do'], a['tunnel'], a['server']), ('server', 't1', 's3'))

    def test_openvpn_goes_on_at_its_pace(self):
        a, _s = self.decide(dead_all(), {'ovpn_next': {'v1': True}})
        self.assertEqual((a['do'], a['tunnel']), ('server', 'v1'))
        a, _s = self.decide(dead_all(), {'ovpn_next': {'v1': False}, 'ovpn_fresh': {'v1': True},
                                         'ovpn_wait': {'v1': [C('OWN-OVPN-LOGIN-GAP'), NOW + 60]}})
        self.assertEqual(a['do'], 'none')  # the pace holds OpenVPN; WireGuard is tested meanwhile (test_cands is not held)
        self.assertEqual(self.call('ov_ctl.test_cands', pair(), dead_all(), NOW, TON, FACTS), [['t1', 's2'], ['t1', 's3']])

    def test_the_other_members_answer(self):
        st = {'fails': {'t1': 5, 't2': 5}, 'cdead': {'t1': NOW - 60}, 'walk_ep': {'t1': NOW - 50, 't2': NOW - 50}, 'dead_since': NOW - 50,
              'failed_at': {'t1': {'s1': NOW - 40, 's2': NOW - 30, 's3': NOW - 29, 's7': NOW - 28}, 't2': {'s4': NOW - 45, 's5': NOW - 20}},
              'warm': {'ok': {'s5': NOW - 1}}}
        a, _s = self.decide(st, {}, m=pair_wg(), probes={'t1': DEAD, 't2': DEAD})
        self.assertEqual((a['do'], a['tunnel'], a['server'], a.get('fresh')), ('server', 't2', 's5', True))
        st['warm']['ok']['s7'] = NOW - 1  # the carrying channel's own answer goes first (the golden rule's priority)
        a, _s = self.decide(st, {}, m=pair_wg(), probes={'t1': DEAD, 't2': DEAD})
        self.assertEqual((a['tunnel'], a['server']), ('t1', 's7'))


def run_app_py(case):
    """App.test_step on a fake command runner (no kernel, no network): -> {'steps': [{cmds, said, warm, flying, testing}]}"""
    import ov_main
    with tempfile.TemporaryDirectory() as d:
        conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
        os.makedirs(conf)
        os.makedirs(ram)
        said, calls, hs = [], [], {}
        app = ov_main.App(conf, ram, out=lambda line: said.append((re.search(r'(VPN-OWN-\d+.*)$', line or '') or [None])[0]))
        app.root = ''
        app.ctx.secrets = dict(case['secrets'])

        def run(argv, stdin=None, timeout=None, max_out=None):
            calls.append(' '.join(argv))
            if argv[:2] == ['wg', 'show']:
                return 0, ''.join('%s\t%d\n' % (s['pub'], hs.get(s['id'], 0)) for s in case['model']['servers']), ''
            return 0, '', ''
        app.ctx.run = run
        app.settings.update(case.get('settings') or {})
        cfg = app.ctl_cfg()
        st, out = json.loads(json.dumps(case['st'])), {'steps': []}
        for s in case['steps']:
            hs.clear()
            hs.update(s.get('hs') or {})
            calls.clear()
            said.clear()
            act = {'do': s.get('act') or 'none', 'tunnel': s.get('tunnel')}
            if s.get('server'):  # a12-112 outage: the server of a real WireGuard step (the test beside the walk)
                act['server'] = s['server']
            st = app.test_step(case['model'], st, act, s.get('wan'), s.get('facts') or {}, s['now'], cfg)
            out['steps'].append({'ok': True, 'cmds': list(calls), 'said': list(said), 'warm': (st.get('warm') or {}).get('ok'),
                                 'flying': app._test is not None and bool(app._test.get('batch')), 'testing': app._test is not None})
        return out


def run_app_lua(case):
    with tempfile.TemporaryDirectory() as d:
        conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
        os.makedirs(conf)
        os.makedirs(ram)
        res = subprocess.run([LUA, str(HERE / 'ov_driver_test110.lua'), str(PKG / 'lua')], input=json.dumps(dict(case, conf=conf, ram=ram)),
                             capture_output=True, text=True, encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'))
    if res.returncode != 0:
        raise AssertionError('ov_driver_test110.lua failed: ' + res.stderr[-2000:])
    return json.loads(res.stdout)


def norm_app(r):
    for s in r['steps']:
        s['warm'] = s['warm'] or None  # (cjson shows an empty table as {})
        s['said'] = list(s['said'] or [])
        s['cmds'] = list(s['cmds'] or [])
    return r


class AppTest(unittest.TestCase):
    """ov_main.App.test_step (both twins): the interface, the batch window, the answer, the stops"""

    def case(self, steps_, settings=None, st=None):
        m = json.loads(json.dumps(pair_wg()))
        return {'model': m, 'secrets': {'key:i1': 'FAKE-KEY-test-i1'}, 'settings': settings or {},
                'st': st or {'fails': {'t1': 5, 't2': 5}, 'dead_since': NOW - 30}, 'steps': steps_}

    def both(self, case):
        py = norm_app(run_app_py(case))
        if LUA:
            lua = norm_app(run_app_lua(case))
            self.assertEqual(lua, py)
        return py['steps']

    def test_a_batch_starts_reads_and_rotates(self):
        s = self.both(self.case([{'now': NOW}, {'now': NOW + 2}, {'now': NOW + 6}, {'now': NOW + 7}]))
        self.assertEqual([x.split()[0] for x in s[0]['said']], [C('OWN-TEST-START')])
        self.assertIn('servers=4', s[0]['said'][0])
        self.assertEqual([c for c in s[0]['cmds'] if c.startswith('wg set ovwp2 peer')].__len__(), 4)  # test_batch peers at once
        self.assertTrue(any('allowed-ips 0.0.0.0/0' in c for c in s[0]['cmds']))
        self.assertTrue(any('allowed-ips 192.0.2.3/32' in c for c in s[0]['cmds']))
        self.assertFalse(any('route' in c or 'rule' in c or 'nft' in c or 'FAKE-KEY' in c for c in s[0]['cmds']))
        self.assertTrue(s[0]['flying'])
        self.assertEqual(s[1]['cmds'], ['wg show ovwp2 latest-handshakes'])  # inside the window: only a read
        self.assertIn('ip link del dev ovwp2', s[2]['cmds'])  # the window is over: removed, the next batch starts
        self.assertTrue(any(c.startswith('ip link add dev ovwp2') for c in s[2]['cmds']))
        self.assertEqual(s[2]['said'], [])

    def test_an_answer_is_noted_and_the_interface_goes_first(self):
        s = self.both(self.case([{'now': NOW}, {'now': NOW + 1, 'hs': {'s3': 1700000000}}]))
        self.assertEqual([x.split()[0] for x in s[1]['said']], [C('OWN-TEST-ANSWER')])
        self.assertIn('server=s3', s[1]['said'][0])
        self.assertEqual(s[1]['warm'], {'s3': NOW + 1})
        self.assertIn('ip link del dev ovwp2', s[1]['cmds'])
        self.assertFalse(s[1]['flying'])

    def test_a_real_wireguard_action_abandons_the_batch(self):
        s = self.both(self.case([{'now': NOW}, {'now': NOW + 1, 'act': 'server', 'tunnel': 't1', 'hs': {'s3': 1700000000}}]))
        self.assertEqual(s[1]['cmds'], ['ip link del dev ovwp2'])  # no read, no verdict
        self.assertIsNone(s[1]['warm'])
        self.assertTrue(s[1]['testing'])

    def test_the_wan_down_stops_and_the_wan_back_starts_again(self):
        s = self.both(self.case([{'now': NOW}, {'now': NOW + 1, 'wan': False}, {'now': NOW + 9, 'wan': False}, {'now': NOW + 10}]))
        self.assertEqual([x.split()[0] for x in s[1]['said']], [C('OWN-TEST-STOP')])
        self.assertIn('why=wan', s[1]['said'][0])
        self.assertEqual((s[2]['cmds'], s[2]['said']), ([], []))  # no test without the WAN
        self.assertEqual([x.split()[0] for x in s[3]['said']], [C('OWN-TEST-START')])

    def test_a_member_answering_ends_it_and_the_setting_off_starts_nothing(self):
        case = self.case([{'now': NOW}])
        s = self.both(case)
        self.assertTrue(s[0]['testing'])
        case = self.case([{'now': NOW}], st={'fails': {'t1': 5, 't2': 0}})
        self.assertEqual(self.both(case)[0]['said'], [])
        case = self.case([{'now': NOW}], settings={'test': 'off'})
        self.assertEqual(self.both(case)[0]['cmds'], [])


class Harness110(unittest.TestCase):
    """the stateful harness (ov_stateful110, spec 'test') with the REAL App.test_step: the recovery after the servers come back"""

    def spec(self, seed, test='on'):
        r0 = random.Random(seed)
        n = r0.randint(3, 9)
        back = r0.randint(150, 500)
        return {'seed': 'CT-%d' % seed, 'n': n, 'm': 3, 'ticks': back + 120, 'bridge': r0.choice(('on', 'off')),
                'carrier': r0.choice(('t1', 'v1')), 'test': test,
                'events': [[20, 'wg_all', 'dead'], [20, 'ov_all', 'dead'], [back, 'wg_alive', 's%d' % r0.randint(1, n)]]}

    def test_one_wireguard_server_back_is_carried_within_15_s(self):
        """the target of the owner's requirement: <= 15 s from the return of ONE WireGuard server (of 3..9) to the channel carrying.
        The harness runs an OpenVPN attempt synchronously (ATTEMPT s without a tick) while the product's executor runs it in the
        background (the ticks go on): a recovery whose window holds an OpenVPN attempt line gets those ATTEMPT s on top"""
        took = []
        for seed in range(1, 9 if not S.NIGHTLY else 201):
            r = S.run_spec(self.spec(seed))
            self.assertEqual([x['rule'] for x in S.judge(r)], [], seed)
            self.assertTrue(r.recover, (seed, r.journal[-20:]))
            for t0, x in r.recover:
                self.assertIsNotNone(x, (seed, r.recover))
                ov = any(' VPN-OWN-290 ' in ln and t0 <= float(ln.split()[0]) <= t0 + x for ln in r.journal)
                self.assertLessEqual(x, 15 + (S.ATTEMPT if ov else 0), (seed, r.recover))
                took.append(x - (S.ATTEMPT if ov else 0))
        self.assertLessEqual(max(took), 15)

    def test_without_the_test_the_same_return_waits_for_a_later_round(self):
        """the -109 behaviour (test off): the WireGuard later rounds are paced by the blocks - minutes, or not within the run"""
        slow = 0
        for seed in range(1, 9):
            r = S.run_spec(self.spec(seed, 'off'))
            slow += any(x is None or x > 15 for _t, x in r.recover)
        self.assertGreater(slow, 0)

    def test_openvpn_back_during_the_wireguard_testing(self):
        """every server dead; an OpenVPN host comes back: the executor's next paced attempt takes it, WireGuard was tested meanwhile"""
        sp = {'seed': 'CT-ov', 'n': 5, 'm': 3, 'ticks': 700, 'bridge': 'off', 'carrier': 't1', 'test': 'on',
              'events': [[20, 'wg_all', 'dead'], [20, 'ov_all', 'dead'], [200, 'ov_alive', 2]]}
        r = S.run_spec(sp)
        self.assertEqual([x['rule'] for x in S.judge(r)], [])
        self.assertTrue(r.recover and r.recover[-1][1] is not None, r.journal[-30:])
        # the later rounds of OpenVPN are spread over the account's pace (6 logins / 10 min = one per 100 s): the host that came back is
        # reached within one round of the three hosts + its attempt
        self.assertLessEqual(r.recover[-1][1], 3 * 100 + 10)
        logins = [float(ln.split()[0]) for ln in r.journal if ' VPN-OWN-290 ' in ln]
        self.assertTrue(all(b - a >= 15 for a, b in zip(logins, logins[1:])), logins)  # never faster than the gap
        self.assertLessEqual(max(sum(1 for x in logins if t <= x < t + 600) for t in logins), 6)  # never more than the pace
        self.assertTrue(any(' VPN-OWN-290 ' in ln and 'ok=true' in ln for ln in r.journal))
        starts = [float(ln.split()[0]) for ln in r.journal if ' VPN-OWN-540 ' in ln]
        self.assertTrue(starts)
        self.assertGreater(r.batches, 3)  # the WireGuard batches ran while OpenVPN waited for its pace

    def test_wan_down_during_the_outage(self):
        sp = {'seed': 'CT-wan', 'n': 5, 'm': 3, 'ticks': 300, 'bridge': 'off', 'carrier': 't1', 'test': 'on',
              'events': [[20, 'wg_all', 'dead'], [20, 'ov_all', 'dead'], [120, 'wan_down', 30], [200, 'wg_alive', 's3']]}
        r = S.run_spec(sp)
        self.assertEqual([x['rule'] for x in S.judge(r)], [])
        stops = [ln for ln in r.journal if ' VPN-OWN-541 ' in ln]
        self.assertTrue(any('why=wan' in ln for ln in stops), stops)
        t_stop = float(next(ln for ln in stops if 'why=wan' in ln).split()[0])
        again = [float(ln.split()[0]) for ln in r.journal if ' VPN-OWN-540 ' in ln and float(ln.split()[0]) > t_stop]
        self.assertTrue(again and again[0] - t_stop <= 40, (t_stop, again))  # the WAN back (30 s) + the dead verdict again
        self.assertFalse(any(' VPN-OWN-542 ' in ln and t_stop < float(ln.split()[0]) < t_stop + 29 for ln in r.journal))
        self.assertTrue(r.recover and all(x is not None and x <= 15 for _t, x in r.recover), r.recover)

    @unittest.skipUnless(S.LUA, 'lua5.1 missing (the gate image has it)')
    def test_the_lua_twin_agrees_on_a_testing_run(self):
        r = S.Run(self.spec(3), record=True).run()
        self.assertTrue(any(c['fn'] == 'warm_note' for c in r.calls))
        self.assertIsNone(S.lua_replay(r))

if __name__ == '__main__':
    unittest.main()
