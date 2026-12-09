# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-91: the golden rule of a lane under a SUSPECT key/account check (stand -90 lanes83 c9, 27.11 06:59-07:35, events
private/ownvpn/ovtest-83/results/eventslog-c9-90.txt; report private/fix-a1270/FABLE-C9-REGRESSION-90.ru.md).
  C9-A a suspect check (VPN-OWN-095) whose own tunnel answers again is over (VPN-OWN-096) - before, the pair's t1 came back by a member
       switch (VPN-OWN-034) and the check stayed suspect for strike_forget (1 h): every failure of the account's lane tunnel went
       unpunished (cool 10 s only) and was paced by account_pause                                               -> CheckEnds, Stand
  C9-B the lane's walk takes the servers not yet attempted in this episode first also when the failures are not punished (the check
       is really suspect: its tunnel is silent); an attempted one is a later round - only after the other protocol   -> Unpunished
Every pure call is replayed on the Lua twin (Twin of test_ov_srv)."""
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402,F401 (through the twin)
import ov_model  # noqa: E402
from test_ov_srv import Twin, wg  # noqa: E402
import test_ov_hold as H  # noqa: E402

C = ov_codes.code
IDS = ['s%d' % i for i in range(15, 24)]  # the nine home servers of the lane's WireGuard member (the stand: ua s15..s23)
LANES = {'dst_net1': {'character': 'normal', 'other_country': False, 'other_protocol': True, 'return_after': 120}}
CFG = {'server_first': 'on', 'return_primary': 'always', 'server_order': 'fastest', 'warm': 'on'}
T0 = 12783.0  # the stand: lane c2 dies (VPN-OWN-062 tunnel=t2)
FACTS = {'ovpn_next': {'v1': True, 'v2': True}, 'sessions': 2}


def model():
    """The pair c1 = t1 (s1 s2 s3) + v1; the lane c2 = t2 (nine home servers, on s18, no other country) + OpenVPN v2. One account."""
    m = H.model()
    m['servers'] = [s for s in m['servers'] if s['id'] in ('s1', 's2', 's3')] + \
        [wg(i, '203.0.113.%d' % (100 + k), 'ua') for k, i in enumerate(IDS)]
    H.tun(m, 't1')['other'] = []
    t2 = H.tun(m, 't2')
    t2.update({'servers': list(IDS), 'other': [], 'active': 's18', 'countries': ['ua']})
    t2.pop('fallback', None)
    return m


def state():
    """The stand before c9: the key check of the pair's t1, opened at 11217.94 by a 35 min total outage (VPN-OWN-094 good=s6, then 095,
    the pause grown to 300 s), still suspect; t1 carries the pair again since 12395 (it took the channel by a member switch)."""
    return {'check': {'servers': ['s1', 's2', 's3'], 'tunnel': 't1', 'tried': True, 'suspect': True, 'n': 5, 't': 11217.94,
                      'next': 12335.83},
            'good': {'t1': 's1', 't2': 's18'},
            'stats': {'t1': {'ring': '1' * 20, 'rtt': 34, 'ok_since': 12395.0}, 't2': {'ring': '1' * 20, 'rtt': 54, 'ok_since': 12600.0},
                      'v2': {'ring': '1' * 20, 'rtt': None, 'ok_since': 11235.0},
                      'v1': {'ring': '1' * 20, 'rtt': None, 'ok_since': 12419.0}}}


class Walk(Twin):
    def run_lane(self, st, probes, secs):
        """One tick per second like ov_main: decide (the pair, the pending verdicts), decide_lanes, the asynchronous server change, prune.
        -> (the servers attempted in order, seconds until the lane moved to v2 | None, the codes of the notes)"""
        m, now, tried, notes = model(), T0, [], []
        while now < T0 + secs:
            act, st = self.call('ov_ctl.decide', m, st, probes, now, CFG, True, FACTS)
            self.assertEqual(act['do'], 'none')  # the pair is never touched
            la, st = self.call('ov_ctl.decide_lanes', m, st, probes, now, CFG, LANES, True, FACTS)
            notes += [(n['code'], n.get('rule')) for n in la.get('notes') or []]
            if la['do'] == 'server':
                self.assertEqual(la['tunnel'], 't2')
                tried.append(la['server'])
                m = ov_model.apply_server(m, 't2', la['server'])
                st = self.call('ov_ctl.start_pending', st, la, now, CFG)
            elif la['do'] == 'switch':
                self.assertEqual((la['tunnel'], la['from'], la['code']), ('v2', 't2', C('OWN-CHANNEL-SWITCH')))
                return tried, now - T0, notes
            st['ev'] = []
            st = self.call('ov_ctl.prune', st, now, CFG)
            now += 1.0
        return tried, None, notes


class CheckEnds(Twin):
    def decide(self, st, probes, now=T0):
        return self.call('ov_ctl.decide', model(), st, probes, now, CFG, True, FACTS)

    def test_a_suspect_check_ends_when_its_tunnel_answers(self):
        _act, st = self.decide(state(), {'t1': True, 'v1': True, 't2': True, 'v2': True})
        self.assertIsNone(st.get('check'))  # before: suspect until 14817.94 (t + strike_forget)
        self.assertIn({'code': C('OWN-ACCOUNT-OK'), 'tunnel': 't1'}, st['ev'])

    def test_not_before_it_answered_without_a_break(self):
        st = state()
        st['stats']['t1']['ok_since'] = T0 - 3  # answering for 3 s only (BRIDGE_CONFIRM 10)
        _act, st = self.decide(st, {'t1': True, 'v1': True, 't2': True, 'v2': True})
        self.assertTrue(st['check']['suspect'])

    def test_a_silent_tunnel_keeps_the_check(self):
        _act, st = self.decide(state(), {'t1': False, 'v1': True, 't2': True, 'v2': True})
        self.assertTrue(st['check']['suspect'])
        _act, st = self.decide(state(), {'v1': True, 't2': True, 'v2': True})  # no probe of t1 in this tick
        self.assertTrue(st['check']['suspect'])

    def test_another_tunnels_answer_keeps_the_check(self):
        st = state()
        st['check']['tunnel'] = 't2'
        st['stats']['t2']['ok_since'] = None
        _act, st = self.decide(st, {'t1': True, 'v1': True, 't2': False, 'v2': True})
        self.assertTrue(st['check']['suspect'])


class Stand(Walk):
    def test_c9_every_home_server_once_then_the_other_protocol(self):
        """The stand sequence of lanes83 c9 with the stale suspect check of the pair's tunnel in the state. On 7896c634 (and on -88
        72496290 alike): s15, s16, VPN-OWN-095 rule=account_pause, then one of the two every ~300 s; the lane leaves after 2135 s."""
        tried, moved, notes = self.run_lane(state(), {'t1': True, 'v1': True, 't2': False, 'v2': True}, 300)
        # a12-92: the server the lane died on (s18) was tried in this episode - like the pair's walk it is not attempted again before the
        # other protocol; each of the other eight once, none twice
        self.assertEqual(sorted(tried), [x for x in IDS if x != 's18'])
        self.assertIsNotNone(moved)
        self.assertLess(moved, 200)  # the stand -88: ~122 s (9 attempts of ~11 s, then VPN-OWN-034)
        self.assertNotIn((C('OWN-ACCOUNT-SUSPECT'), 'account_pause'), notes)


class Unpunished(Walk):
    def test_a_really_suspect_key_never_keeps_the_lane_from_the_other_protocol(self):
        """The check is really suspect (its tunnel t1 gives no answer: C9-A does not end it), so no failure is punished (cool 10 s). The
        lane still tries every server before any repeat and then moves to its OpenVPN member. On 7896c634: s15, s16, s15, s16 ...,
        nothing else and no move within 15 min."""
        tried, moved, _notes = self.run_lane(state(), {'v1': True, 't2': False, 'v2': True}, 900)
        self.assertEqual(sorted(tried), [x for x in IDS if x != 's18'])  # every other one once, never one twice (a12-92: s18 = died on)
        self.assertIsNotNone(moved)
        self.assertLess(moved, 200)  # a12-92: no account_pause wait at all - nothing untried is left, the other protocol at once


if __name__ == '__main__':
    unittest.main()
