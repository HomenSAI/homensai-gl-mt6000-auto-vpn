# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-87: the golden rule of a LANE (stand -86, lanes83 c9, private/fix-a1270/LANE-C9-86.ru.md).
  L87-1 the second stage walks a DEAD member of the other protocol (its executor's next host / its next server) - before, nobody repaired a
        lane's spare member: the lane c2 sat 40 min on dead WireGuard while every OpenVPN host of the lane answered  -> SpareWalk
  L87-2 the second stage comes BEFORE a restart of the server that just failed (like the pair's walk: a restart is no search); with
        other_protocol off nothing changes                                                                             -> Order
  L87-3 a new episode whose servers are ALL old ones takes the one failed the longest ago first (walk_pick's order) - before, s15 again,
        failed 131 s before, ahead of eight servers failed 25 min before                                               -> OldOrder
  L87-4 «untried» of the lane's guards = not failed in THIS episode (W1, like the pair's walk) - before, an earlier episode's failure held
        the new walk by budget_lane                                                                                    -> Budget
Every pure call is replayed on the Lua twin (Twin)."""
import copy
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402,F401 (through the twin)
from test_ov_srv import Twin, wg  # noqa: E402
import test_ov_hold as H  # noqa: E402

C = ov_codes.code
ON = {'dst_net1': {'character': 'normal', 'other_country': True, 'other_protocol': True, 'return_after': 300}}
OFF = {'dst_net1': {'character': 'normal', 'other_country': True, 'other_protocol': False, 'return_after': 300}}
CFG = {'bridge': 'on', 'return_primary': 'never', 'fails_needed': 2, 'restart': 'on', 'restart_every': 300, 'attempts_per_min': 99,
       'budget_lane': 99}
NOW = 1000


def exhausted(now=NOW):
    """The lane c2's WireGuard member t2 dead; every server of its channel (nl s8 s9, the fallback country pl s11) failed and was blocked
    in THIS failure episode; no restart of t2 yet."""
    tried = ('s8', 's9', 's11')
    return {'fails': {'t2': 2}, 'walk_ep': {'t2': now - 200}, 'failed_at': {'t2': {x: now - 100 for x in tried}},
            'strikes': {x: [1, now - 100] for x in tried}, 'blocked': {x: now + 1700 for x in tried},
            'stats': {'t2': {'ring': '00', 'rtt': None, 'ok_since': None}}}


class Lanes(Twin):
    def lanes(self, st, probes, nxt=True, lanes=ON, cfg=CFG, model=None, now=NOW):
        return self.call('ov_ctl.decide_lanes', model or H.model(), st, probes, now, cfg, lanes, True, {'ovpn_next': {'v2': nxt}})


class SpareWalk(Lanes):
    def test_a_dead_openvpn_member_is_walked(self):
        act, st2 = self.lanes(exhausted(), {'t2': False, 'v2': False})
        self.assertEqual((act['do'], act['tunnel'], act['code'], act.get('server')), ('server', 'v2', C('OWN-SERVER-CHANGE'), None))
        self.assertTrue(act['spare'] and act['async'] and act['lane'])
        self.assertEqual(act['channel'], 'c2')
        self.assertEqual(st2['walk_ep'], {'t2': NOW - 200})  # the lane's episode goes on

    def test_its_repair_in_flight_is_waited_for(self):
        st = exhausted()
        st['pending'] = {'v2': ['restart', '', NOW - 5, 0, 1, False]}
        act, _s = self.lanes(st, {'t2': False})
        self.assertEqual(act['do'], 'none')  # no restart of the dead WireGuard server meanwhile
        self.assertEqual(act['notes'], [])  # and no «lane down» while the other protocol is being tried

    def test_it_answers_then_the_lane_moves(self):
        act, _s = self.lanes(exhausted(), {'t2': False, 'v2': True})
        self.assertEqual((act['do'], act['tunnel'], act['from'], act['code']), ('switch', 'v2', 't2', C('OWN-CHANNEL-SWITCH')))

    def test_no_host_left_then_restart_then_lane_down(self):
        act, _s = self.lanes(exhausted(), {'t2': False, 'v2': False}, nxt=False)
        self.assertEqual((act['do'], act['tunnel']), ('restart', 't2'))
        st = dict(exhausted(), restarts={'t2': NOW - 10})
        act, _s = self.lanes(st, {'t2': False, 'v2': False}, nxt=False)
        self.assertEqual(act['do'], 'none')
        self.assertEqual([n['code'] for n in act['notes']], [C('OWN-LANE-DOWN')])

    def test_a_dead_wireguard_member_gets_its_next_server(self):
        # an OpenVPN carrier (v2 active) whose executor has nothing left; the WireGuard member t2 (on s8, dead) gets s9
        m = H.model()
        H.chan(m, 'c2')['active'] = 'v2'
        st = {'fails': {'v2': 2}, 'stats': {'v2': {'ring': '00', 'rtt': None, 'ok_since': None}}, 'restarts': {'v2': NOW - 10}}
        act, _s = self.lanes(st, {'t2': False, 'v2': False}, nxt=False, model=m)
        self.assertEqual((act['do'], act['tunnel'], act['server'], act['spare']), ('server', 't2', 's9', True))

    def test_held_out_member_is_never_walked(self):
        m = H.model()
        H.chan(m, 'c2')['hold_out'] = ['v2']
        act, _s = self.lanes(exhausted(), {'t2': False, 'v2': False}, model=m)
        self.assertEqual((act['do'], act['tunnel']), ('restart', 't2'))


class PairMember(Lanes):
    """Nano n87lane X1: a lane member that is also a pair member is never a target of the lane's moves (the lane would ride the pair's
    tunnel), like the spare walk that never repairs it."""

    def shared(self):
        m = H.model()
        H.chan(m, 'c1')['members'] = ['t1', 'v2']  # the pair uses the lane's OpenVPN member v2
        return m

    def test_no_move_onto_a_pair_member(self):
        act, _s = self.lanes(exhausted(), {'t1': True, 't2': False, 'v2': True}, model=self.shared())
        self.assertEqual((act['do'], act['tunnel']), ('restart', 't2'))  # before: ('switch', 'v2')

    def test_no_return_onto_a_pair_member(self):
        m = H.model()
        H.chan(m, 'c2').update({'members': ['v1', 't2'], 'active': 't2'})  # the lane's first member v1 = the pair's OpenVPN member
        st = {'stats': {'v1': {'ring': '11', 'rtt': 20, 'ok_since': NOW - 900}, 't2': {'ring': '11', 'rtt': 20, 'ok_since': NOW - 900}}}
        act, _s = self.lanes(st, {'t1': True, 't2': True, 'v1': True}, model=m)
        self.assertEqual(act['do'], 'none')  # before: ('switch', 'v1', OWN-LANE-HOME)

    def test_a_pair_member_is_not_walked_either(self):
        act, _s = self.lanes(exhausted(), {'t1': True, 't2': False, 'v2': False}, model=self.shared())
        self.assertEqual((act['do'], act['tunnel']), ('restart', 't2'))


class Order(Lanes):
    def test_the_other_protocol_before_a_restart(self):
        act, _s = self.lanes(exhausted(), {'t2': False, 'v2': True})  # a restart of t2 is due (never restarted)
        self.assertEqual(act['do'], 'switch')  # before: the restart first, the switch only 300 s later at the earliest

    def test_other_protocol_off_is_unchanged(self):
        act, _s = self.lanes(exhausted(), {'t2': False, 'v2': True}, lanes=OFF)
        self.assertEqual((act['do'], act['tunnel']), ('restart', 't2'))
        st = dict(exhausted(), restarts={'t2': NOW - 10})
        act, _s = self.lanes(st, {'t2': False, 'v2': False}, lanes=OFF)
        self.assertEqual(act['do'], 'none')
        self.assertEqual([n['code'] for n in act['notes']], [C('OWN-LANE-DOWN')])

    def test_server_first_off_keeps_the_restart_first(self):
        act, _s = self.lanes(exhausted(), {'t2': False, 'v2': True}, cfg=dict(CFG, server_first='off'))
        self.assertEqual((act['do'], act['tunnel']), ('restart', 't2'))

    def test_an_untried_server_still_goes_first(self):
        st = exhausted()
        for k in ('failed_at', 'strikes', 'blocked'):
            st[k].pop('s9') if k != 'failed_at' else st[k]['t2'].pop('s9')
        act, _s = self.lanes(st, {'t2': False, 'v2': True})
        self.assertEqual((act['do'], act['tunnel'], act['server']), ('server', 't2', 's9'))


def big():
    """t2 with five servers of its country (nl): s8 (active) s9 s12 s13 s14."""
    m = H.model()
    m['servers'] += [wg('s12', '203.0.113.12', 'nl'), wg('s13', '203.0.113.13', 'nl'), wg('s14', '203.0.113.14', 'nl')]
    H.tun(m, 't2')['servers'] = ['s8', 's9', 's12', 's13', 's14']
    return m


class OldOrder(Lanes):
    def state(self, now=NOW):
        # a NEW episode (walk_ep = now) right after the old one aged out: s9 failed 131 s ago (the last round), s12 s13 s14 25 min ago
        failed = {'s9': now - 131, 's12': now - 1500, 's13': now - 1520, 's14': now - 1510}
        return {'fails': {'t2': 2}, 'walk_ep': {'t2': now}, 'failed_at': {'t2': dict(failed)},
                'strikes': {k: [1, v] for k, v in failed.items()}, 'blocked': {k: v + 1800 for k, v in failed.items()},
                'stats': {'t2': {'ring': '00', 'rtt': None, 'ok_since': None}}}

    def test_the_longest_ago_failed_first(self):
        act, _s = self.lanes(self.state(), {'t2': False, 'v2': False}, model=big())
        self.assertEqual((act['do'], act['server']), ('server', 's13'))  # before: s9 (the list order), failed 131 s ago

    def test_then_the_next_oldest_and_the_last_failed_last(self):
        st = self.state()
        seen = []
        for _ in range(4):
            act, st = self.lanes(copy.deepcopy(st), {'t2': False, 'v2': False}, model=big())
            seen.append(act['server'])
            st['failed_at']['t2'][act['server']] = NOW + 1  # it failed in THIS episode: struck, blocked
            st['strikes'][act['server']] = [2, NOW + 1]
            st['blocked'][act['server']] = NOW + 3600
        self.assertEqual(seen, ['s13', 's14', 's12', 's9'])  # every server once, the one failed last at the end

    def test_a_never_failed_server_still_first(self):
        st = self.state()
        m = big()
        m['servers'].append(wg('s15', '203.0.113.15', 'nl'))
        H.tun(m, 't2')['servers'].append('s15')
        act, _s = self.lanes(st, {'t2': False, 'v2': False}, model=m)
        self.assertEqual(act['server'], 's15')


class Budget(Lanes):
    def test_an_earlier_episodes_failure_is_untried_for_the_budget(self):
        st = {'fails': {'t2': 2}, 'walk_ep': {'t2': NOW - 50}, 'failed_at': {'t2': {'s9': NOW - 400}},
              'strikes': {'s9': [1, NOW - 400]}, 'blocked': {'s9': NOW + 1400}, 'opt': {'t2': [NOW - 30]},
              'stats': {'t2': {'ring': '00', 'rtt': None, 'ok_since': None}}}
        act, st2 = self.lanes(st, {'t2': False, 'v2': False}, cfg=dict(CFG, budget_lane=1))
        self.assertEqual((act['do'], act['server']), ('server', 's9'))  # before: VPN-OWN-064 rule=budget_lane (failed within 30 min)
        self.assertIn(C('OWN-STOP-OVERRIDE'), [e.get('code') for e in st2.get('ev') or []])

    def test_a_restart_after_the_walk_is_still_held(self):
        # a12-92: a server failed in THIS episode is never picked again (test_ov_lane92) - what the lane budget still holds is the
        # restart of the dead server once every server of the channel was tried (other_protocol off)
        st = {'fails': {'t2': 2}, 'walk_ep': {'t2': NOW - 500}, 'failed_at': {'t2': {'s9': NOW - 400, 's11': NOW - 300}},
              'strikes': {'s9': [1, NOW - 400]}, 'blocked': {}, 'opt': {'t2': [NOW - 30]},
              'stats': {'t2': {'ring': '00', 'rtt': None, 'ok_since': None}}}
        act, _s = self.lanes(st, {'t2': False, 'v2': False}, cfg=dict(CFG, budget_lane=1), nxt=False, lanes=OFF)
        self.assertEqual(act['do'], 'none')
        self.assertIn(C('OWN-BUDGET'), [n['code'] for n in act['notes']])


if __name__ == '__main__':
    unittest.main()
