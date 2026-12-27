# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a13-155 (matrix of 154 on the MT3000, 24.12.2026): 8 of 43 runs took the OpenVPN session of a lane (VPN-OWN-583 step=claim) for the pair; they
were the 8 longest gaps apart from cuts of the internet itself, 7 of the 8 logins were refused - the LAN waited beside an answering reserve.
  A  the main carrier dead, the next step is such a login -> the reserve carries at once (562 why=login), the claim is not made in that tick
  B  heavy loss (522) and nothing but such a login -> the reserve carries at once (560 why=loss) instead of «wait» every 60 s
  C  after a leave the steady time of the way back counts from the leave (r0-29: 294 s from before it -> back onto the lossy server after 40 s)"""
import copy
import unittest

from test_ov_prov111 import C, H, LUA, PC, Rec, base

NOW = 5000
CFG = {'bridge': 'on', 'fails_needed': 3, 'provider_bridge': 1, 'provider_failover': 1, 'provider_return_after': 120, 'provider_bridge_after': 180,
       'provider_bridge_silent': 1, 'reserve_plan': 1, 'test': 'off', 'return_primary': 'always', 'server_first': 'on', 'hold': 30}
H1 = '10.8.0.1'


def facts():
    return {'late': False, 'no_penalty': False, 'sessions': 1, 'ovpn_next': {'v1': True}, 'ovpn_wait': {}, 'ovpn_fresh': {}, 'ovpn_untried': {'v1': True},
            'ovprobe_on': True, 'ovprobe_cal': {'v1': 'ok'}, 'ovprobe_req': [], 'ovpn_host': {},
            'ovprobe': {H1: {'alive': True, 'at': NOW - 30, 'rtt_ms': 30, 'proto': 'udp', 'port': 1194}}, 'ovpn_try': {'v1': {H1: {'ok': True, 'failed': 0}}}}


class Claim(unittest.TestCase):
    def setUp(self):
        self.R = Rec()

    def tearDown(self):
        if LUA is not None:
            self.assertEqual(H.lua_replay(self.R.calls), [])

    def tick(self, st, pr, now=NOW, cfg=None, model=None):
        return self.R('ov_provctl.decide_providers', model or base(), copy.deepcopy(st), pr, now, dict(CFG, **(cfg or {})), True, facts())

    def pr(self, t1=False, t3=True, held=True, **kw):
        v1 = {'ok': True, 'rtt': None}
        if held:
            v1['held'] = True
        return {'t1': dict({'ok': t1, 'hs_age': 33}, **kw), 'v1': v1, 't3': {'ok': t3, 'ready': 2.0} if t3 else {'ok': False}, 'v2': {'ok': False}}

    DYING = {'fails': {'t1': 2}, 'stats': {'t1': {'ring': '1100', 'rtt': 20, 'ok_since': None}}}

    @staticmethod
    def claims(st):
        return [e for e in st['ev'] if e.get('step') == 'claim']

    def test_a_the_reserve_carries_instead_of_waiting_for_the_login(self):
        act, st = self.tick(self.DYING, self.pr())
        self.assertEqual((act['do'], act['tunnel'], act.get('tier'), act['code'], act['why']), ('tier', 't3', 'reserve', C('OWN-PROVIDER-BRIDGE'), 'login'))
        self.assertNotIn('silent', act)
        self.assertEqual((self.claims(st), st['prov']['on'], st['prov']['mode']), ([], 'reserve', 'bridge'))

    def test_a_without_an_answering_reserve_the_login_is_made(self):
        act, st = self.tick(self.DYING, self.pr(t3=False))
        self.assertEqual((act['do'], act['tunnel'], act.get('carry')), ('server', 'v1', True))
        self.assertEqual(len(self.claims(st)), 1)

    def test_a_the_owner_s_settings_stay_the_law(self):
        for off in ({'provider_bridge_silent': 0}, {'provider_bridge': 0}, {'provider_failover': 0}):
            act, _st = self.tick(self.DYING, self.pr(), cfg=off)
            self.assertNotEqual(act.get('tier'), 'reserve', off)

    def test_a_a_member_with_its_session_is_taken_as_before(self):
        act, _st = self.tick(self.DYING, self.pr(held=False))
        self.assertEqual((act['do'], act['tunnel'], act.get('tier')), ('switch', 'v1', None))

    def lossy(self, **kw):
        m = base()
        t1 = next(t for t in m['tunnels'] if t['id'] == 't1')
        t1['servers'] = t1['servers'][:1]  # no other WireGuard server to change to
        st = {'stats': {'t1': {'ring': '1111', 'rtt': 20, 'ok_since': NOW - 300}, 'v1': {'ring': '1111', 'rtt': None, 'ok_since': NOW - 300}}}
        return self.tick(st, self.pr(t1=True, force='OWN-QUALITY-FAIL', **kw), model=m)

    def test_b_heavy_loss_goes_to_the_reserve_not_into_a_waiting_login(self):
        act, st = self.lossy()
        self.assertEqual((act['do'], act['tunnel'], act.get('tier'), act['code'], act['why']), ('tier', 't3', 'reserve', C('OWN-PROVIDER-FAILOVER'), 'loss'))
        self.assertEqual(self.claims(st), [])

    def test_b_without_a_reserve_the_login_is_made(self):
        act, st = self.lossy(t3=False)
        self.assertEqual((act['do'], act['tunnel'], act.get('carry')), ('server', 'v1', True))
        self.assertEqual(len(self.claims(st)), 1)

    def test_c_the_way_back_counts_from_the_leave(self):
        since = NOW - 200
        m = base()
        m['channels'][0]['active'] = 't3'
        st = {'stats': {'t1': {'ring': '1111', 'rtt': 20, 'ok_since': since - 254}, 'v1': {'ring': '', 'rtt': None, 'ok_since': None}},
              'prov': {'on': 'reserve', 'mode': 'full', 'since': since, 'pa': 't1', 'up': ['t3']}}
        pr = {'t1': {'ok': True, 'ready': 2.0}, 'v1': {'ok': False}, 't3': {'ok': True, 'ready': 2.0}, 'v2': {'ok': False}}
        back = [self.tick(st, pr, now=since + s, model=m)[0].get('code') == C('OWN-PROVIDER-RETURN') for s in (40, 119, 120, 121)]
        self.assertEqual(back, [False, False, True, True])
        self.assertEqual(self.tick(st, pr, now=since + 130, model=m)[0]['stable_s'], 130)


    def test_d_a_lane_keeps_its_session_while_the_reserve_carries(self):
        """Codex 155-01: the LAN is on t3; v1 answers only the probe (a lane holds the session): no login is asked while t3 lives, at once when not"""
        m = base()
        m['channels'][0]['active'] = 't3'
        for n in (0, 3):
            st = {'fails': {'t1': 9}, 'stats': {'t1': {'ring': '0000', 'rtt': None, 'ok_since': None}},
                  'prov': {'on': 'reserve', 'mode': 'bridge', 'since': NOW - 60, 'pa': 't1', 'up': ['t3'], 'rst': {'fails': {'t3': n}}}}
            now, got = NOW, None
            for _ in range(8):  # t3 dead: its own servers first, then the login
                act, st = self.tick(st, self.pr(t3=n == 0), now=now, model=m)
                if act.get('carry') is True:
                    got = now - NOW
                    break
                st = dict(copy.deepcopy(st), ev=[])  # the recorder keeps the former one for the Lua replay
                if act['do'] in ('server', 'restart'):
                    now += 11
                    st = PC.after_tier(st, dict(act, server=act.get('server') or 'w1'), False, now, dict(CFG), m)
                now += 2
            self.assertEqual(got is not None and got <= 60, n == 3, (n, got))

    def on_reserve(self, fails, t3, pa='v1', **pv):
        m = base()
        m['channels'][0]['active'] = 't3'
        st = {'fails': {'t1': 9, 'v1': 0}, 'stats': {'t1': {'ring': '0000', 'rtt': None, 'ok_since': None}},
              'prov': dict({'on': 'reserve', 'mode': 'full', 'since': NOW - 60, 'pa': pa, 'up': ['t3'], 'rst': {'fails': {'t3': fails}}}, **pv)}
        return self.tick(st, self.pr(t3=t3), model=m)

    def test_e_the_member_the_lan_left_is_asked_when_the_reserve_dies(self):
        """Codex 155 r3 #1: the LAN left v1 for the reserve, a lane took v1's session, t1 is down; the reserve dies -> the login of v1 at once"""
        for pa in ('v1', 't1'):
            act, st = self.on_reserve(3, False, pa)
            self.assertEqual((act['do'], act['tunnel'], act.get('carry')), ('server', 'v1', True), pa)
            self.assertEqual(len(self.claims(st)), 1)

    def test_e_not_while_the_reserve_carries_or_the_login_runs(self):
        for fails, t3 in ((0, True), (0, False), (3, True)):  # it lives; one miss; it answers again in this very tick (r3 #3)
            for mode in ({}, {'mode': 'bridge'}, {'manual': True}):
                for pa in ('v1', 't1'):
                    act, _st = self.on_reserve(fails, t3, pa, **mode)
                    self.assertIsNone(act.get('carry'), (fails, t3, pa, mode))

    def test_e_the_claim_does_not_spend_the_reserve_s_turn(self):
        """Codex 155 r4 #1: the reserve's sleeping OpenVPN v2 was chosen in the tick of the claim - its login did not run, its turn stays"""
        real, seen = PC._dorm_turn, []
        for d0 in (None, {'v2': NOW - 900}):
            def turn(prov, a, rp0, ovids, now):
                seen.append(1)
                prov['dorm'] = dict(prov.get('dorm') or {}, v2=now)
            m = base()
            m['channels'][0]['active'] = 't3'
            st = {'fails': {'t1': 9, 'v1': 0}, 'prov': {'on': 'reserve', 'mode': 'full', 'since': NOW - 60, 'pa': 'v1', 'up': ['t3'], 'rst': {'fails': {'t3': 3}}}}
            if d0:
                st['prov']['dorm'] = d0
            try:
                PC._dorm_turn = turn
                act, s = PC.decide_providers(m, copy.deepcopy(st), self.pr(t3=False), NOW, dict(CFG), True, facts())
            finally:
                PC._dorm_turn = real
            self.assertEqual((act.get('carry'), s['prov'].get('dorm')), (True, d0))
        self.assertEqual(len(seen), 2)

    def test_e_a_running_login_is_waited_for(self):
        act, st = self.on_reserve(3, False)
        st = PC.start_pending_tier(copy.deepcopy(dict(st, ev=[])), dict(act, do='restart', server=None, rotate=True), NOW, dict(CFG))
        m = base()
        m['channels'][0]['active'] = 't3'
        pr = dict(self.pr(t3=False), v1={'ok': False, 'rtt': None, 'skip': True})  # ov_main.ovpn_probe while its job runs
        act, st = self.tick(st, pr, now=NOW + 2, model=m)
        self.assertIsNone(act.get('carry'))
        self.assertIn('v1', st['pending'])


class Texts(unittest.TestCase):
    def test_the_twins_name_the_same_reasons(self):
        lua = (H.LIBLUA if hasattr(H, 'LIBLUA') else __import__('test_ov_prov111').LIBLUA) / 'ov_provctl.lua'
        self.assertIn("'login'", lua.read_text(encoding='utf-8'))
        self.assertTrue(PC._claim({'do': 'server', 'carry': True}))
        self.assertFalse(PC._claim({'do': 'server'}))


if __name__ == '__main__':
    unittest.main()
