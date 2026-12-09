# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-88 (stand -86 walk_ovpn_golden83 --bridge off --keep 6, 27.11 01:05-01:47, events
private/ownvpn/ovtest-83/results/eventslog-golden-off-86.txt; report private/fix-a1270/FIX-88-ACCT.ru.md).
  A88-1 the executor's start (Tunnel._open -> ov_ovpn.may_try) knew nothing of the member's failure episode (ep), while its pick did:
        once the episode of the dead OpenVPN carrier was renewed (30 min, ov_ctl.prune), the pick offered a host held by the EARLIER
        episode (untried in this one), the controller ordered the change (VPN-OWN-165 account_pause / storm), and the start refused the
        same host with VPN-OWN-127 - ten refused «attempts» in 20 s (stand 2584-2603), the storm guard filled by them, the host tried
        only when its old hold ended                                                                                 -> EpisodeStart
  A88-2 the key/account check (VPN-OWN-094/095) is about the account of the tunnel whose servers went silent (a WireGuard identity):
        its pause never holds a member of another account (an OpenVPN member, a WireGuard tunnel of another identity) and a failure
        there never grows it; a real problem of the WireGuard account still pauses that account's tunnels                 -> Scope
  A88-3 the stand sequence: WireGuard all silent + every OpenVPN host of the line dying one by one -> every host attempted once,
        the login gap between them, no account pause on the OpenVPN walk                                              -> StandSequence
Every pure call is replayed on the Lua twin (Twin of test_ov_srv); the executor walk runs on both twins (ov_driver_small84.lua)."""
import copy
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_ovpn  # noqa: E402
import ov_ctl  # noqa: E402,F401 (through the twin)
from test_ov_srv import Twin  # noqa: E402
import test_ov_hold as H  # noqa: E402
import test_ov_small84 as W  # noqa: E402

C = ov_codes.code
TLS = W.TLS
CFG = {'bridge': 'off', 'return_primary': 'never', 'fails_needed': 2}
NOW = 5000
FULL = ov_ctl._cfg(CFG)  # gate takes the merged settings


# ---------------------------------------------------------------------------------------------------------------------- A88-1
class EpisodeStart(unittest.TestCase):
    """Two hosts failed in the episode that began at 1000 (h1 at 1000, h2 at 1130, each held 30 min); the episode is renewed at 2700
    (ov_ctl.prune after failed_memory). At 2790 h1 is still held by the OLD episode (until 2800) - untried in the new one: the walk
    takes it now (under the login gap), never «host paused» for the controller's change."""

    def steps(self, renewed):
        return [[1000, 1000], [1130, 1000], [2790, 2700 if renewed else 1000]]

    def test_a_host_of_the_earlier_episode_is_started_in_the_new_one(self):
        lines = W.walk(W.case(2, {'wait': [TLS, TLS, TLS], 'probe': []}, self.steps(True)))
        self.assertEqual([(x['server'], x['n']) for x in lines], [('h1', 1), ('h2', 2), ('h1', 1)])  # the new episode counts from 1

    def test_the_same_episode_keeps_the_hold(self):
        # a12-112 (owner 30.11 ~18:50): the hold of a failed host is 180 s (was 30 min): inside the episode h1 is not taken again while
        # held (1150, 1179); its later round comes when the hold ends (1180; n goes on: the same episode)
        st = [[1000, 1000], [1130, 1000], [1150, 1000], [1179, 1000]]
        lines = W.walk(W.case(2, {'wait': [TLS, TLS, TLS], 'probe': []}, st))
        self.assertEqual([(x['server'], x['n']) for x in lines], [('h1', 1), ('h2', 2)])  # h1 failed in THIS episode: held
        lines = W.walk(W.case(2, {'wait': [TLS, TLS, TLS], 'probe': []}, st + [[1180, 1000]]))
        self.assertEqual([(x['server'], x['n']) for x in lines], [('h1', 1), ('h2', 2), ('h1', 3)])  # the later round after the hold

    def test_pick_and_start_agree(self):
        """The controller's question (ov_main.ovpn_next = ov_ovprof.pick) and the start answer alike: no refused start after a yes."""
        logs = W.walk_py(W.case(2, {'wait': [TLS, TLS, TLS], 'probe': []}, self.steps(True)))['logs']
        self.assertNotIn(C('OWN-OVPN-HOST-PAUSE'), [x[0] for x in logs])


# ---------------------------------------------------------------------------------------------------------------------- A88-2
def suspect_pair(carrier='v1', nxt=True):
    """The pair c1 = WireGuard t1 (s1..s6, every one failed in this episode) + OpenVPN v1; the key/account check of t1's account is
    suspect (VPN-OWN-095 until NOW+30); both members dead."""
    m = H.model()
    H.chan(m, 'c1')['active'] = carrier
    st = {'fails': {'t1': 2, 'v1': 2}, 'walk_ep': {'t1': NOW - 500, 'v1': NOW - 300},
          'failed_at': {'t1': {x: NOW - 100 for x in ('s1', 's2', 's3', 's4', 's5', 's6')}},
          'strikes': {x: [1, NOW - 100] for x in ('s1', 's2', 's3', 's4', 's5', 's6')}, 'restarts': {'t1': NOW - 10, 'v1': NOW - 10},
          'check': {'servers': ['s4', 's5', 's6'], 'tunnel': 't1', 'tried': True, 'suspect': True, 'next': NOW + 30, 'n': 1,
                    't': NOW - 40},
          'good': {'t1': 's9'}, 'stats': {'t1': {'ring': '00', 'rtt': None, 'ok_since': None},
                                          'v1': {'ring': '00', 'rtt': None, 'ok_since': None}}}
    return m, st, {'ovpn_next': {'v1': nxt, 'v2': False}}


class Scope(Twin):
    def decide(self, m, st, probes, facts, now=NOW, cfg=CFG):
        return self.call('ov_ctl.decide', m, st, probes, now, cfg, None, facts)

    def test_the_wireguard_account_pause_never_holds_a_dead_openvpn_reserve(self):
        # the WireGuard carrier t1 answers, its account's check is still suspect; the dead OpenVPN reserve v1 is repaired (an optional
        # action of another account) - before: held by VPN-OWN-095 (rule account_pause) like a WireGuard attempt
        m, st, f = suspect_pair('t1')
        st['fails'] = {'t1': 0, 'v1': 2}
        st.pop('walk_ep')
        act, _s = self.decide(m, st, {'t1': True, 'v1': False}, f)
        self.assertEqual((act['do'], act['tunnel'], act.get('rule')), ('server', 'v1', None))
        self.assertTrue(act.get('optional'))

    def test_the_wireguard_account_pause_still_holds_its_own_tunnel(self):
        # the OpenVPN carrier v1 answers; the dead WireGuard reserve t1 (every server failed: no untried one) waits for its account
        m, st, f = suspect_pair('v1')
        st['fails'] = {'t1': 2, 'v1': 0}
        st.pop('walk_ep')
        act, _s = self.decide(m, st, {'t1': False, 'v1': True}, f)
        self.assertEqual((act['do'], act['tunnel'], act['code'], act['rule'], act['retry_at']),
                         ('none', 't1', C('OWN-ACCOUNT-SUSPECT'), 'account_pause', NOW + 30))

    def test_an_openvpn_failure_never_grows_the_wireguard_pause(self):
        m, st, _f = suspect_pair()
        a = {'do': 'restart', 'tunnel': 'v1', 'server': None, 'rotate': True, 'code': C('OWN-SERVER-CHANGE')}
        s2 = self.call('ov_ctl.after', copy.deepcopy(st), a, False, NOW, CFG, m)
        self.assertEqual((s2['check']['n'], s2['check']['next']), (1, NOW + 30))
        # without the model (an old caller) the old behaviour stays: every failure counts
        s3 = self.call('ov_ctl.after', copy.deepcopy(st), a, False, NOW, CFG)
        self.assertEqual(s3['check']['n'], 2)

    def test_a_wireguard_failure_of_the_same_account_grows_it(self):
        m, st, _f = suspect_pair()
        a = {'do': 'restart', 'tunnel': 't1', 'code': C('OWN-TUNNEL-RESTART')}
        s2 = self.call('ov_ctl.after', copy.deepcopy(st), a, False, NOW, CFG, m)
        self.assertEqual(s2['check']['n'], 2)
        self.assertGreater(s2['check']['next'], NOW + 30)

    def test_a_wireguard_tunnel_of_another_identity_is_not_held(self):
        m, st, f = suspect_pair('t1')
        m['identities'].append({'id': 'i2', 'address': ['10.6.0.2/32'], 'mtu': 1420, 'provider': 'nordvpn'})
        H.tun(m, 't2')['identity'] = 'i2'
        next(x for x in m['servers'] if x['id'] == H.tun(m, 't2')['active'])['identity'] = 'i2'  # a12-89 F88-04: the active server's key
        self.assertEqual(self.call('ov_ctl.account_of', m, 't2'), 'wg:i2')
        self.assertEqual(self.call('ov_ctl.account_of', m, 't1'), 'wg:i1')
        self.assertEqual(self.call('ov_ctl.account_of', m, 'v1'), 'ovpn:v1')
        self.assertIsNone(self.call('ov_ctl.account_of', m, 'zz'))
        s = dict(st, att=[], ev=[])  # the controller's own state shape of gate (check, att, ev)
        a, held = self.call('ov_ctl.gate', s, {'do': 'restart', 'tunnel': 't2', 'code': C('OWN-TUNNEL-RESTART')}, NOW, FULL, {}, False,
                            False, m)
        self.assertIsNone(held)
        self.assertEqual(a['tunnel'], 't2')
        a, held = self.call('ov_ctl.gate', s, {'do': 'restart', 'tunnel': 't2', 'code': C('OWN-TUNNEL-RESTART')}, NOW, FULL, {}, False,
                            False)
        self.assertEqual((a, held['rule']), (None, 'account_pause'))  # without the model: the old behaviour


# ---------------------------------------------------------------------------------------------------------------------- A88-3
class StandSequence(Twin):
    """The stand -86 sequence through the controller: the OpenVPN carrier v1 dead, every WireGuard server silent (the check of t1's
    account suspect, its pause growing); the OpenVPN executor still has a host -> the walk goes on there at once (the golden rule,
    VPN-OWN-165 is no longer needed: the pause is not the OpenVPN account's); none left but one waiting for the login gap -> the gap is
    the reason (VPN-OWN-243 ovpn_login_gap), never the WireGuard account pause; nothing left at all -> the WireGuard walk, paced by its
    own account pause."""

    def decide(self, nxt, wait=None):
        m, st, f = suspect_pair('v1', nxt)
        if wait:
            f['ovpn_wait'] = {'v1': wait}
        return self.call('ov_ctl.decide', m, st, {'t1': False, 'v1': False}, NOW, CFG, None, f)

    def test_a_host_left_goes_on_without_an_override(self):
        act, s2 = self.decide(True)
        self.assertEqual((act['do'], act['tunnel'], act['code']), ('server', 'v1', C('OWN-SERVER-CHANGE')))
        self.assertNotIn(C('OWN-STOP-OVERRIDE'), [e['code'] for e in s2['ev']])  # nothing of another account to override

    def test_the_login_gap_is_the_reason(self):
        act, _s = self.decide(False, [C('OWN-OVPN-LOGIN-GAP'), NOW + 90])
        self.assertEqual((act['do'], act['code'], act['rule'], act['retry_at']),
                         ('none', C('OWN-OVPN-LOGIN-GAP'), 'ovpn_login_gap', NOW + 90))

    def test_nothing_left_the_wireguard_walk_is_paced_by_its_account(self):
        act, _s = self.decide(False)
        self.assertEqual((act['do'], act['code'], act['rule'], act['retry_at']),
                         ('none', C('OWN-ACCOUNT-SUSPECT'), 'account_pause', NOW + 30))

    def test_every_openvpn_host_once_with_the_login_gap(self):
        """The executor over the stand's six hosts of the line, all silent: one attempt per host in this episode, the starts at least
        the login gap (120 s) apart, none twice."""
        gap = ov_ovpn.CFG['login_gap']
        self.assertGreaterEqual(gap, 120)  # the owner's calm default
        steps = [[1000 + i * 10, 1000] for i in range(int(6 * gap / 10) + 30)]  # the controller asks every 10 s
        c = W.case(6, {'wait': [TLS] * 6, 'probe': []}, steps)
        c['cfg'] = {}  # the product's own rules: the login gap ON (the shared walk harness switches it off)
        c['entry']['servers'][1].update(proto='udp', port=1194)
        # the Python twin step by step: when each attempt line appeared
        io = W.ov_ovrun.FakeIO(copy.deepcopy(c['script']))
        logs = []
        t = W.ov_ovrun.Tunnel(copy.deepcopy(c['entry']), c['table'], None, c['run'], c['target'], io=io, cfg={},
                              log=lambda code, fields: logs.append([code, dict(fields)]))
        at = []
        for now, ep in steps:
            t.ep = ep
            before = sum(1 for x in logs if x[0] == C('OWN-OVPN-HOST-TRY'))
            t.switch(now)
            if sum(1 for x in logs if x[0] == C('OWN-OVPN-HOST-TRY')) > before:
                at.append(now)
        lines = W.walk(dict(c, cfg={'stops': {}}))  # the Lua twin logs the same lines (gap on)
        # a12-112 (owner 30.11): the hold is 180 s now - after the walk (each host once) LATER rounds follow (each host after its hold)
        self.assertEqual(sorted(x['server'] for x in lines[:6]), ['h%d' % i for i in range(1, 7)])
        self.assertEqual([x['n'] for x in lines], list(range(1, len(lines) + 1)))
        self.assertGreaterEqual(len(at), 6)
        self.assertTrue(all(b - a >= gap for a, b in zip(at, at[1:])), at)  # never two logins inside the gap
        self.assertTrue(all(b - a <= gap + 10 for a, b in zip(at[:6], at[1:6])), at)  # the walk: no longer pause than the gap (no 30 min)


if __name__ == '__main__':
    unittest.main()
