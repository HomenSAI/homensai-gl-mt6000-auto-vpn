# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a13-156 (matrix of 155 on the MT3000, 25.12.2026):
  A  r0-01-loss70: an OpenVPN member alive by the probe without a login, its login waiting for the account's gap, was the target of the LAN's
     move: «nothing this tick» for 40 s beside free WireGuard servers and a live reserve -> such a member is no target until its login may start
  B  a guard (sessions / storm) holds the change under heavy loss -> the live reserve carries (it needs no login)
  C  r0-08-loss70: the reserve lost 70 % for 53 s beside a steady main server -> the LAN goes back at once (563 why=loss)"""
import copy
import unittest

from test_ov_fix155 import CFG, H1, NOW, facts
from test_ov_prov111 import C, H, LUA, Rec, base


class Swallowed(unittest.TestCase):
    def setUp(self):
        self.R = Rec()

    def tearDown(self):
        if LUA is not None:
            self.assertEqual(H.lua_replay(self.R.calls), [])

    def tick(self, st, pr, waits=True, model=None, now=NOW, cfg=None, **fx):
        f = dict(facts(), **fx)
        f['ovpn_try'] = {'v1': {H1: {'ok': not waits, 'carry': not waits, 'failed': 0}}}
        return self.R('ov_provctl.decide_providers', model or base(), copy.deepcopy(st), pr, now, dict(CFG, **(cfg or {})), True, f)

    STEADY = {'stats': {'t1': {'ring': '1111', 'rtt': 20, 'ok_since': NOW - 300}, 'v1': {'ring': '1111', 'rtt': None, 'ok_since': NOW - 300},
                        't3': {'ring': '1111', 'rtt': 30, 'ok_since': NOW - 300}}}

    @staticmethod
    def pr(t1=True, t3=True, v1=None, **kw):
        return {'t1': dict({'ok': t1, 'hs_age': 33}, **kw), 'v1': v1 or {'ok': True, 'rtt': None, 'held': True},
                't3': {'ok': True, 'ready': 2.0} if t3 else {'ok': False}, 'v2': {'ok': False}}

    LOSS = {'force': 'OWN-QUALITY-FAIL'}

    def test_a_the_change_runs_when_the_other_member_s_login_waits(self):
        for t3 in (True, False):
            act, _st = self.tick(self.STEADY, self.pr(t3=t3, **self.LOSS))
            self.assertEqual((act['do'], act['tunnel']), ('server', 't1'), t3)
            self.assertNotEqual(act['server'], 'w1')

    def test_a_the_login_that_may_start_is_no_wait(self):
        act, _st = self.tick(self.STEADY, self.pr(t3=False, **self.LOSS), waits=False)
        self.assertEqual((act['do'], act['tunnel'], act.get('carry')), ('server', 'v1', True))
        act, _st = self.tick(self.STEADY, self.pr(**self.LOSS), waits=False)
        self.assertEqual((act['do'], act['tunnel'], act.get('tier')), ('tier', 't3', 'reserve'))

    def test_a_a_member_with_its_session_carries_as_before(self):
        act, _st = self.tick(self.STEADY, self.pr(v1={'ok': True, 'ready': 1.0}, **self.LOSS))
        self.assertEqual((act['do'], act['tunnel'], act.get('bridge')), ('switch', 'v1', 'start'))

    def test_a_one_server_and_a_waiting_login_leave_the_reserve(self):
        m = base()
        next(t for t in m['tunnels'] if t['id'] == 't1')['servers'] = ['w1']
        act, _st = self.tick(self.STEADY, self.pr(**self.LOSS), model=m)
        self.assertEqual((act['do'], act['tunnel'], act.get('tier'), act['why']), ('tier', 't3', 'reserve', 'loss'))

    def test_a_a_dead_carrier_walks_its_own_servers(self):
        dying = {'fails': {'t1': 2}, 'stats': dict(self.STEADY['stats'], t1={'ring': '1100', 'rtt': 20, 'ok_since': None})}
        act, st = self.tick(dying, self.pr(t1=False, t3=False))
        self.assertEqual((act['do'], act['tunnel']), ('server', 't1'))
        self.assertIn(act['server'], ('w2', 'w3'))
        self.assertFalse(act.get('all_dead'))  # v1 answers its probe
        self.assertEqual([e for e in st['ev'] if e.get('step') == 'claim'], [])

    def test_a_the_login_comes_when_every_server_is_silent(self):
        """the walk behind a waiting login ends at that login as soon as the account allows it"""
        m = base()
        next(t for t in m['tunnels'] if t['id'] == 't1')['servers'] = ['w1']
        dead = {'fails': {'t1': 9}, 'stats': {'t1': {'ring': '0000', 'rtt': None, 'ok_since': None}, 'v1': self.STEADY['stats']['v1']}}
        act, _st = self.tick(dead, self.pr(t1=False, t3=False), model=m)
        self.assertNotEqual(act['tunnel'] if act['do'] == 'switch' else None, 'v1')
        act, _st = self.tick(dead, self.pr(t1=False, t3=False), waits=False, model=m)
        self.assertEqual((act['do'], act['tunnel'], act.get('carry')), ('server', 'v1', True))

    def test_a_the_reserve_comes_after_one_silent_server(self):
        """the waiting v1 counted as «the main provider answers»: neither the silent bridge nor the one after provider_bridge_after ran"""
        dead = {'fails': {'t1': 9}, 'stats': {'t1': {'ring': '0000', 'rtt': None, 'ok_since': None}, 'v1': self.STEADY['stats']['v1']}}
        for ago, extra, want in ((15, {'mute': {'t1': {'w2': NOW - 5}}, 'failed_at': {'t1': {'w2': NOW - 5}}}, 'silent'), (181, {}, 'bridge'), (15, {}, None)):
            act, _st = self.tick(dict(dead, prov={'dark': NOW - ago}, **extra), self.pr(t1=False))
            self.assertEqual(act.get('why') if act.get('tier') == 'reserve' else None, want, ago)

    def test_b_a_held_change_leaves_the_reserve(self):
        for held in ({'sessions': 9}, {'att': [NOW - i for i in range(1, 9)]}):
            st = dict(self.STEADY, **({'att': held['att']} if 'att' in held else {}))
            fx = {'sessions': held['sessions']} if 'sessions' in held else {}
            act, _st = self.tick(st, self.pr(v1={'ok': False}, **self.LOSS), **fx)
            self.assertEqual((act['do'], act['tunnel'], act.get('tier'), act.get('why')), ('tier', 't3', 'reserve', 'loss'), held)
            act, _st = self.tick(st, self.pr(t3=False, v1={'ok': False}, **self.LOSS), **fx)
            self.assertEqual(act['do'], 'none', held)

    def on_reserve(self, since, steady, force=True, ready=2.0, **pv):
        m = base()
        m['channels'][0]['active'] = 't3'
        st = {'stats': {'t1': {'ring': '1111', 'rtt': 20, 'ok_since': NOW - steady}, 'v1': {'ring': '', 'rtt': None, 'ok_since': None}},
              'prov': dict({'on': 'reserve', 'mode': 'full', 'since': NOW - since, 'pa': 't1', 'up': ['t3'], 'ret': {'after': 240, 'back': NOW - 900}}, **pv)}
        t3 = dict({'ok': True, 'rtt': 60}, **(self.LOSS if force else {}))
        t1 = dict({'ok': True, 'rtt': 20}, **({'ready': ready} if ready is not None else {}))
        return self.tick(st, {'t1': t1, 'v1': {'ok': False}, 't3': t3, 'v2': {'ok': False}}, model=m)

    def test_c_a_lossy_reserve_gives_the_lan_back(self):
        act, st = self.on_reserve(200, 241)
        self.assertEqual((act['do'], act['tunnel'], act['tier'], act['code'], act['why'], act['stable_s']),
                         ('tier', 't1', 'primary', C('OWN-PROVIDER-RETURN'), 'loss', 200))
        self.assertEqual((act['from'], act['signal']), ('t3', 'OWN-QUALITY-FAIL'))
        self.assertEqual((st['prov']['on'], st['prov']['ret']), ('primary', {'after': 240, 'back': NOW}))

    def test_c_not_without_the_signal_the_steady_time_the_site_or_the_owner(self):
        for a, kw in (((200, 241), {'force': False}), ((59, 300), {}), ((200, 59), {}), ((200, 241), {'ready': None}), ((200, 241), {'manual': True})):
            act, st = self.on_reserve(*a, **kw)
            self.assertNotEqual((act['do'], act.get('tier')), ('tier', 'primary'), (a, kw))
            self.assertEqual(st['prov']['on'], 'reserve', (a, kw))


if __name__ == '__main__':
    unittest.main()
