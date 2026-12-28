# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a13-155 (MT6000, night of 25.12.2026): the Ukrainian line stood 776, 458 and 426 s. Its server died, the three others were silent once and were
blocked for ~30 min; from then on only the restart of the LAST one was tried, once per restart_every (300 s) - no other server was looked at.
  A  warm_pick checks the blocked servers of a dead lane in the background (no traffic, no login, RECOVER_PROBE_EVERY per server)
  B  decide_lanes takes the one that answered after its failure - paced (rcv), voided by a failed take (ttake), never before an untried server
  C  the cause of such a drop is no more «the internet line» for its 4 s of 776
Python + the Lua twin (Twin)."""
import copy
import shutil
import subprocess
import unittest

from test_ov_codex148 import CFG, DEAD, LIVE, NOW, PKG, base, ov_import, ov_model, Twin, wg

LUA = shutil.which('lua5.1')


def lane_wg(pair=('t1',)):
    """The pair c1 on t1; the lanes c5 and c7 share the WireGuard tunnel t2 (s4 active, s5, s6, s8 - one country, no other protocol)."""
    m = base()
    m['servers'] = [x for x in m['servers'] if x['id'] not in ('s6', 's8')] + [wg('s6', '203.0.113.66'), wg('s8', '203.0.113.88')]
    for x in m['servers']:
        if x['id'] in ('s4', 's5', 's6', 's8'):
            x['country'] = 'ua'
    m['tunnels'][1].update(countries=['ua'], servers=['s4', 's5', 's6', 's8'], active='s4')
    m['tunnels'][1].pop('other', None)
    m['openvpn'] = []
    m['channels'] = [{'id': 'c1', 'role': 'pair', 'table': 5201, 'prio': 5290, 'mark': None, 'targets': None, 'members': list(pair),
                      'active': 't1', 'primary': 't1'}] + \
                    [{'id': c, 'role': 'lane', 'table': 5200 + n, 'prio': 5200 + n, 'mark': n, 'targets': {'set': 'set' + c}, 'members': ['t2'],
                      'active': 't2'} for c, n in (('c5', 5), ('c7', 7))]
    return ov_model.effective(ov_import.upgrade(m))


def struck(ok_at=None):
    st = {'fails': {'t1': 0, 't2': 9}, 'good': {'t1': 's1'}, 'wan': 'up', 'walk_ep': {'t2': 850.0}, 'restarts': {'t2': 920.0},
          'strikes': {'s5': [1, 900.0], 's6': [1, 905.0], 's8': [1, 910.0]},
          'blocked': {'s5': 2700.0, 's6': 2700.0, 's8': 2700.0},
          'failed_at': {'t2': {'s4': 880.0, 's5': 900.0, 's6': 905.0, 's8': 910.0}}}
    if ok_at is not None:
        st['warm'] = {'ok': {'s6': ok_at}}
    return st


class Lane(Twin):
    maxDiff = None

    def pick(self, st, now=NOW, model=None):
        return self.call('ov_ctl.warm_pick', model or lane_wg(), st, now, {}, {'sessions': 0})

    def lanes(self, st, now=NOW, model=None):
        return self.call('ov_ctl.decide_lanes', model or lane_wg(), copy.deepcopy(st), {'t1': LIVE, 't2': DEAD}, now, dict(CFG), {}, True,
                         {'late': False, 'no_penalty': False, 'sessions': 0})

    def test_a_the_blocked_servers_of_a_dead_lane_are_checked(self):
        st = struck()
        self.assertEqual(self.pick(st), {'tunnel': 't2', 'server': 's5', 'recover': True})
        st['warm'] = {'try': {'s5': NOW - 10}}
        self.assertEqual(self.pick(st)['server'], 's6')
        st['warm'] = {'try': {'s5': NOW - 10, 's6': NOW - 10, 's8': NOW - 10}}
        # a13-160: no dead server again yet; the ordinary check of the live tunnel's spare goes on
        self.assertEqual(self.pick(st), {'tunnel': 't1', 'server': 's2'})
        st['warm'] = {'try': {'s5': NOW - 90, 's6': NOW - 61, 's8': NOW - 10}}
        self.assertEqual(self.pick(st)['server'], 's5')

    def test_a_a_living_lane_and_the_pair_s_own_tunnel_are_left_alone(self):
        st = struck()
        st['fails']['t2'] = 0
        self.assertNotIn('recover', self.pick(st) or {})
        both = lane_wg(pair=('t1',))
        both['channels'][1]['active'] = both['channels'][2]['active'] = 't1'
        st = struck()
        st['fails'] = {'t1': 9, 't2': 0}  # the lanes ride on the dead tunnel of the pair: the pair's continuous search, not this one
        st['blocked'] = {'s2': 2700.0, 's3': 2700.0}
        self.assertIsNone(self.pick(st, model=both))

    def test_b_the_server_that_answered_is_taken(self):
        a, s = self.lanes(struck(ok_at=990.0))
        self.assertEqual((a.get('do'), a.get('tunnel'), a.get('server'), a.get('recover'), a.get('lane'), a.get('async')),
                         ('server', 't2', 's6', True, True, True))
        self.assertEqual((s['rcv'], s['ttake']['s6']), ({'t2': NOW}, NOW))
        self.assertEqual(s['blocked']['s6'], 2700.0)

    def test_b_never_without_a_fresh_answer(self):
        for ok_at in (None, 904.0, NOW - 400):  # none; before its failure; older than walk_fresh
            a, _s = self.lanes(struck(ok_at=ok_at))
            self.assertIsNone(a.get('recover'), ok_at)
        st = struck(ok_at=990.0)
        st['rcv'] = {'t2': NOW - 30}
        self.assertIsNone(self.lanes(st)[0].get('recover'))
        st = struck(ok_at=990.0)
        st['tvoid'] = {'s6': [1, NOW + 300]}
        self.assertIsNone(self.lanes(st)[0].get('recover'))

    def test_b_an_untried_server_comes_first(self):
        st = struck(ok_at=990.0)
        for k in ('strikes', 'blocked'):
            st[k].pop('s8')
        st['failed_at']['t2'].pop('s8')
        a, _s = self.lanes(st)
        self.assertEqual((a.get('server'), a.get('recover')), ('s8', None))

    def test_b_a_held_recovery_leaves_the_other_protocol_free(self):
        """Codex 155-02: the lane's budget holds the recovery -> the lane moves to its answering member, not «wait»"""
        m = lane_wg()
        for c in m['channels'][1:]:
            c['members'] = ['t2', 't3']
        m['tunnels'].append(dict(copy.deepcopy(m['tunnels'][1]), id='t3', servers=['s2'], active='s2', countries=None))
        st = struck(ok_at=990.0)
        lc = {'setc5': {'other_protocol': True}, 'setc7': {'other_protocol': True}}
        pr = {'t1': LIVE, 't2': DEAD, 't3': dict(LIVE, ready=2.0)}
        f = {'late': False, 'no_penalty': False, 'sessions': 0}
        for held in (False, True):
            if held:
                st['opt'] = {'t2': [NOW - i for i in range(1, 40)]}
            a, _s = self.call('ov_ctl.decide_lanes', m, copy.deepcopy(st), pr, NOW, dict(CFG, online_strict=1), lc, True, f)
            self.assertEqual((a.get('do'), a.get('tunnel'), a.get('recover')), ('switch', 't3', None) if held else ('server', 't2', True))

    def test_b_the_owner_s_budget_rule_switched_off(self):
        """Codex 155-02 (round 2): with the rule budget_lane off a full budget holds nothing"""
        st = struck(ok_at=990.0)
        st['opt'] = {'t2': [NOW - i for i in range(1, 40)]}
        for rules, want in (({}, None), ({'rules': {'budget_lane': False}}, True)):
            a, _s = self.call('ov_ctl.decide_lanes', lane_wg(), copy.deepcopy(st), {'t1': LIVE, 't2': DEAD}, NOW, dict(CFG, stops=rules), {}, True,
                              {'late': False, 'no_penalty': False, 'sessions': 0})
            self.assertEqual(a.get('recover'), want, rules)

    def test_b_a_server_blocked_by_another_tunnel_is_untried_here(self):
        """Codex 155 r3 #4: s6 failed on another tunnel, never on this one - a full budget does not hold it (the rule of every untried server)"""
        st = struck(ok_at=990.0)
        st['failed_at'] = {'t2': {k: v for k, v in st['failed_at']['t2'].items() if k != 's6'}, 't9': {'s6': 905.0}}
        st['opt'] = {'t2': [NOW - i for i in range(1, 40)]}
        a, _s = self.lanes(st)
        self.assertEqual((a.get('do'), a.get('server'), a.get('recover')), ('server', 's6', True))

    def test_a_a_voided_answer_takes_no_check(self):
        st = struck()
        st['tvoid'] = {'s5': [1, NOW + 300]}
        self.assertEqual(self.pick(st)['server'], 's6')

    def test_b_the_whole_stall(self):
        """the night's case: every server silent, s6 comes back 60 s later - the lane is on it within two minutes, not after ~30 min"""
        st, model, back, now = struck(), lane_wg(), NOW + 60, NOW
        while now < NOW + 400:
            a, st = self.lanes(st, now=now, model=model)
            if a.get('do') == 'server':
                break
            if a.get('do') == 'restart':
                st['restarts']['t2'] = now
            p = self.pick(st, now=now, model=model)
            if p:
                st = self.call('ov_ctl.warm_note', st, p['server'], None, now, {})
                now += 22
                st = self.call('ov_ctl.warm_note', st, p['server'], p['server'] == 's6' and now >= back, now, {})
            now += 5
        self.assertEqual((a.get('do'), a.get('server'), a.get('recover')), ('server', 's6', True))
        self.assertLessEqual(now - back, 120)


class Cause(Twin):
    def cause(self, ds, wan_s, gap_s=0, **cz):
        r = self.call('ov_netlog.cause', {'ds': ds, 'wan_s': wan_s, 'gap_s': gap_s, 'end': 'answer', 'cz': cz})
        return r[0] if isinstance(r, (list, tuple)) else r

    def test_c_seconds_of_the_line_do_not_name_a_long_drop(self):
        self.assertEqual(self.cause(7763, 4, wan='VPN-OWN-060', server='VPN-OWN-062'), 'server')
        self.assertEqual(self.cause(7763, 4, wan='VPN-OWN-060'), 'wan')  # nothing else is known
        self.assertEqual(self.cause(197, 11, wan='VPN-OWN-060', server='VPN-OWN-062'), 'wan')  # most of it
        self.assertEqual(self.cause(300, 2, wan='VPN-OWN-060', server='VPN-OWN-062'), 'wan')  # a short one: the line broke the tunnel
        self.assertEqual(self.cause(1000, 4, gap_s=70, wan='VPN-OWN-060'), 'restart')  # Codex 155-08: the module itself was away
        self.assertEqual(self.cause(924, 88, wan='VPN-OWN-060', server='VPN-OWN-062'), 'wan')


class Claim(unittest.TestCase):
    """Codex 155-01: the LAN is on the reserve provider t9 - a lane loses its OpenVPN session for the main provider only when t9 is dead too"""
    CASES = (('v1', {}, 3, True), ('v1', {}, 0, False), ('v1', {'on': 'reserve'}, None, False), ('v2', {}, 3, False))

    def test_behind_the_reserve(self):
        import ov_main
        m = {'channels': [{'id': 'c1', 'role': 'pair', 'members': ['t1', 'v1'], 'active': 't9'},
                          {'id': 'c2', 'role': 'lane', 'members': ['t2', 'v2'], 'active': 't9'}]}
        for tid, pv, n, want in self.CASES:
            app = type('A', (), {'_ovclaim': {}})()
            prov = pv or {'on': 'reserve', 'pa': 't1', 'rst': {'fails': {'t9': n}}}
            self.assertIs(ov_main.App.ovpn_claim(app, tid, {'fails': {'t1': 3, 't2': 3}, 'prov': prov}, {'fails_needed': 3}, m, 101), want, (tid, n))
            self.assertEqual(sorted(app._ovclaim), [tid] if want else [])

    def test_the_claim_ends_with_the_reserve_s_answer(self):
        """Codex 155 r3 #2 / #3: the misses of the carrier = its own tier's; dry = the question only, nothing is claimed"""
        import ov_main
        def on(active, *ms):
            return {'channels': [{'id': 'c1', 'role': 'pair', 'members': ['t1', 'v1'] + list(ms), 'active': active}]}
        for n in (0, 3):
            st = {'fails': {'t1': 3}, 'prov': {'on': 'reserve', 'rst': {'fails': {'t9': n}}}}
            self.assertEqual(ov_main.App.tier_fails(st, on('t9')), {'t1': 3, 't9': n})
        st = {'fails': {'t1': 0, 't9': 3}, 'prov': {'rst': {'fails': {'t9': 0}}}}  # r4 #2: t9 belongs to the main tier now
        self.assertEqual(ov_main.App.tier_fails(st, on('t9', 't9')), {'t1': 0, 't9': 3})
        self.assertEqual(ov_main.App.tier_fails({'fails': {'t1': 3}, 'prov': {'rst': None}}, on('t9')), {'t1': 3})
        self.assertEqual(ov_main.App.tier_fails(None, None), {})
        app = type('A', (), {'_ovclaim': {}})()
        m = {'channels': [{'id': 'c1', 'role': 'pair', 'members': ['t1', 'v1'], 'active': 't1'}]}
        self.assertTrue(ov_main.App.ovpn_claim(app, 'v1', {'fails': {'t1': 3}}, {'fails_needed': 3}, m, 101, True))
        self.assertEqual(app._ovclaim, {})
        if LUA is None:
            return
        src = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8').replace('\r\n', '\n')
        i = src.index('function App.tier_fails(')
        prog = 'local App={}\n' + src[i:src.index('\nend\n', i) + 5] + """
local function M(ms) return {channels={{id='c1',role='pair',members=ms,active='t9'}}} end
local function P(n) local x=App.tier_fails({fails={t1=3},prov={rst={fails={t9=n}}}},M({'t1','v1'}));return x.t1,x.t9 end
print(P(0));print(P(3));print(next(App.tier_fails(nil)))
print(App.tier_fails({fails={t9=3},prov={rst={fails={t9=0}}}},M({'t1','t9'})).t9)
"""
        out = subprocess.run([LUA, '-'], input=prog, capture_output=True, text=True)
        self.assertEqual((out.stdout.split(), out.stderr), (['3', '0', '3', '3', 'nil', '3'], ''))

    def test_the_lua_twin(self):
        if LUA is None:
            self.skipTest('no lua5.1')
        src = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8').replace('\r\n', '\n')
        i = src.index('function App:ovpn_claim(')
        body = src[i:src.index('\nend\n', i) + 5]
        prog = 'local App={}\n' + body + """
local m={channels={{id='c1',role='pair',members={'t1','v1'},active='t9'},{id='c2',role='lane',members={'t2','v2'},active='t9'}}}
local function go(tid,prov) return App.ovpn_claim({ovclaim={}},tid,{fails={t1=3,t2=3},prov=prov},{fails_needed=3},m,101) end
local function P(n) return {on='reserve',pa='t1',rst={fails={t9=n}}} end
print(go('v1',P(3)),go('v1',P(0)),go('v1',{on='reserve'}),go('v2',P(3)))
"""
        out = subprocess.run([LUA, '-'], input=prog, capture_output=True, text=True)
        self.assertEqual((out.stdout.split(), out.stderr), (['true', 'false', 'false', 'false'], ''))


if __name__ == '__main__':
    unittest.main()
