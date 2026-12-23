# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-82 (owner 26.11.2026): «Держать страну» - hold the country of the pair and of each lane
(private/ownvpn/HOLD-COUNTRY-82.ru.md).
  view    ov_model.hold_view = THE ONE filter of the candidates: only servers / hosts of the held country; after the wait (the leave
          setting) + the leave order (the pair: hold 'to'; a lane: its fallback countries), in that order; 'hold_out' = the members that
          stand outside the country now.
  moves   no bridge, no emergency switch, no lane other-protocol move, no leave switch to a member outside the country.
  wait    ov_ctl.hold_track: the carrier dead + the country exhausted -> VPN-OWN-194; N minutes (WAN-down time never counts) with the
          leave setting -> VPN-OWN-195 and the wider view; back home -> VPN-OWN-196; the return after the leave by the return delay.
  edit    ov_servers op 'hold' (+ the page answer lines[].hold), the refusal when the country would keep no switched-on server.
Every pure call is replayed on the Lua twin (ov_driver_srv.lua) and must be equal. Each behaviour has a test that fails without the code."""
import copy
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov' / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_model  # noqa: E402
from test_ov_srv import Twin, wg, host, entry  # noqa: E402
import ov_ovprof  # noqa: E402,F401 (a12-83 R82-01: host_ok through the twin)

C = ov_codes.code
CFG = {'bridge': 'on', 'return_primary': 'never', 'fails_needed': 2}


def model(pair_hold=None, lane_hold=None):
    """The pair c1 = WireGuard t1 (de: s1 s2 s3; other: nl s4 s5, pl s6) + OpenVPN v1 (h1 de, h2 nl, h3 pl); the lane c2 = WireGuard
    t2 (nl: s8 s9; other: de s10, pl s11; fallback countries [pl]) + OpenVPN v2 (h4 nl)."""
    m = {'schema': 1, 'country_mode': 'strict',
         'identities': [{'id': 'i1', 'address': ['10.5.0.2/32'], 'mtu': 1420, 'provider': 'nordvpn'}],
         'servers': [wg('s1', '203.0.113.1'), wg('s2', '203.0.113.2'), wg('s3', '203.0.113.3'), wg('s4', '203.0.113.4', 'nl'),
                     wg('s5', '203.0.113.5', 'nl'), wg('s6', '203.0.113.6', 'pl'), wg('s8', '203.0.113.8', 'nl'),
                     wg('s9', '203.0.113.9', 'nl'), wg('s10', '203.0.113.10', 'de'), wg('s11', '203.0.113.11', 'pl')],
         'tunnels': [{'id': 't1', 'dev': 'ovw1', 'kind': 'wg', 'identity': 'i1', 'servers': ['s1', 's2', 's3'], 'other': ['s4', 's5', 's6'],
                      'active': 's1', 'countries': ['de'], 'cost': 0},
                     {'id': 't2', 'dev': 'ovw2', 'kind': 'wg', 'identity': 'i1', 'servers': ['s8', 's9'], 'other': ['s10', 's11'],
                      'active': 's8', 'countries': ['nl'], 'fallback': ['pl'], 'cost': 0}],
         'openvpn': [entry('v1', [host('198.51.100.1', id='h1', country='de'), host('198.51.100.2', id='h2', country='nl'),
                                  host('198.51.100.3', id='h3', country='pl')]),
                     entry('v2', [host('198.51.100.4', id='h4', country='nl')])],
         'channels': [{'id': 'c1', 'role': 'pair', 'table': 5201, 'prio': 5290, 'members': ['t1', 'v1'], 'active': 't1', 'primary': 't1'},
                      {'id': 'c2', 'role': 'lane', 'table': 5202, 'prio': 5212, 'mark': '0x00020000', 'members': ['t2', 'v2'],
                       'active': 't2', 'targets': {'set': 'dst_net1', 'list': '/etc/x.list'}, 'fallback': {'on': True}}],
         'own': {'v': 1, 'rev': 3, 'edits': True}, 'notes': []}
    if pair_hold is not None:
        m['channels'][0]['hold'] = pair_hold
    if lane_hold is not None:
        m['channels'][1]['hold'] = lane_hold
    return m


DE = {'on': True, 'country': 'de'}
DE_LEAVE = {'on': True, 'country': 'de', 'leave': True, 'after': 5, 'to': ['pl', 'nl']}
NL = {'on': True, 'country': 'nl'}
LANES = {'dst_net1': {'character': 'normal', 'other_country': True, 'other_protocol': True, 'return_after': 300}}


def tun(m, tid):
    return next(t for t in m['tunnels'] if t['id'] == tid)


def ent(m, tid):
    return next(e for e in m['openvpn'] if e['id'] == tid)


def chan(m, cid):
    return next(c for c in m['channels'] if c['id'] == cid)


def dead_pair(failed=('s1', 's2', 's3'), now=100):
    """The pair carrier t1 dead, its de servers failed (and blocked)."""
    return {'fails': {'t1': 2}, 'blocked': {x: now + 1800 for x in failed if x != 's1'}, 'restarts': {'t1': now - 10, 't2': now - 10},
            'failed_at': {'t1': {x: now - 10 for x in failed}}, 'stats': {'t1': {'ring': '00', 'rtt': None, 'ok_since': None}},
            # a12-82 W1 (bridge merge): the failures and their blocks belong to the CURRENT failure episode of t1 (a block struck
            # before the episode would only order the walk, never skip a server)
            'walk_ep': {'t1': now - 20}, 'strikes': {x: [1, now - 10] for x in failed if x != 's1'}}


class View(Twin):
    def test_off_is_the_same_model(self):
        m = model()
        self.assertIs(ov_model.hold_view(m, {}, {}), m)  # behaviour unchanged unless the owner turns it on
        self.assertEqual(self.call('ov_model.hold_view', m, {}, {}), m)
        self.assertEqual(self.call('ov_model.hold_view', model({'on': False, 'country': 'de'}), {}, {}), model({'on': False, 'country': 'de'}))
        self.assertIsNone(ov_model.hold_of({'hold': {'on': True, 'country': 'DE'}}))  # no valid country = off

    def test_pair_holds_its_country(self):
        v = self.call('ov_model.hold_view', model(DE), {}, {'v1': 'nl'})
        t1, v1, c1 = tun(v, 't1'), ent(v, 'v1'), chan(v, 'c1')
        self.assertEqual((t1['servers'], t1.get('other'), t1['countries'], t1['hold']), (['s1', 's2', 's3'], None, ['de'], 'c1'))
        self.assertEqual(v1['countries'], ['de'])
        self.assertEqual(c1['members'], ['t1', 'v1'])
        self.assertEqual(c1['hold_out'], ['v1'])  # the OpenVPN process stands on an nl host: never a switch / bridge target now
        self.assertEqual(chan(self.call('ov_model.hold_view', model(DE), {}, {'v1': 'de'}), 'c1')['hold_out'], [])
        self.assertEqual(chan(self.call('ov_model.hold_view', model(DE), {}, {'v1': ''}), 'c1')['hold_out'], ['v1'])  # unknown
        # the lane without a hold is untouched (its other-country servers stay)
        self.assertEqual(tun(v, 't2'), tun(model(), 't2'))

    def test_member_without_country_server_leaves(self):
        m = model(DE)
        ent(m, 'v1')['servers'] = [host('198.51.100.2', id='h2', country='nl')]
        v = self.call('ov_model.hold_view', m, {}, {})
        self.assertEqual(chan(v, 'c1')['members'], ['t1'])  # OpenVPN has no de host: no switch, no bridge, no walk there
        self.assertEqual(ent(v, 'v1')['countries'], ['de'])
        # the active member stays even without one
        m['channels'][0]['active'] = 'v1'
        self.assertEqual(chan(self.call('ov_model.hold_view', m, {}, {}), 'c1')['members'], ['t1', 'v1'])
        # a server without a country is never in the held country
        m2 = model(DE)
        for s in m2['servers']:
            if s['id'] in ('s2', 's3'):
                s['country'] = None
        self.assertEqual(tun(self.call('ov_model.hold_view', m2, {}, {}), 't1')['servers'], ['s1'])

    def test_released_pair_widens_by_its_order(self):
        v = self.call('ov_model.hold_view', model(DE_LEAVE), {'c1': True}, {})
        self.assertEqual(tun(v, 't1')['servers'], ['s1', 's2', 's3', 's6', 's4', 's5'])  # de, then pl, then nl
        self.assertEqual(tun(v, 't1')['countries'], ['de', 'pl', 'nl'])
        self.assertEqual(ent(v, 'v1')['countries'], ['de', 'pl', 'nl'])
        v2 = self.call('ov_model.hold_view', model(dict(DE_LEAVE, to=None)), {'c1': True}, {})  # an empty order = any country
        self.assertEqual(tun(v2, 't1')['servers'], ['s1', 's2', 's3', 's4', 's5', 's6'])
        self.assertNotIn('countries', tun(v2, 't1'))
        self.assertNotIn('countries', ent(v2, 'v1'))

    def test_lane_holds_and_leaves_by_its_fallback(self):
        v = self.call('ov_model.hold_view', model(None, NL), {}, {})
        self.assertEqual((tun(v, 't2')['servers'], tun(v, 't2').get('other'), tun(v, 't2')['countries']), (['s8', 's9'], None, ['nl']))
        # the lane's other-country walk is gone (it would have taken s10 de / s11 pl)
        sel = self.call('ov_model.select_server', v, 't2', {'now': 0, 'blocked': {'s9': 99}, 'other_country': True})
        self.assertEqual(sel['code'], C('OWN-SERVER-EXHAUSTED'))
        self.assertEqual(self.call('ov_model.select_server', model(), 't2', {'now': 0, 'blocked': {'s9': 99}, 'other_country': True})['to'],
                         's11')  # (without the hold: another country)
        self.assertEqual(self.call('ov_model.leave_order', model(None, NL), chan(model(None, NL), 'c2')), ['pl'])
        v2 = self.call('ov_model.hold_view', model(None, dict(NL, leave=True)), {'c2': True}, {})
        self.assertEqual(tun(v2, 't2')['servers'], ['s8', 's9', 's11'])  # the fallback countries [pl] only, never de

    def test_held_tunnel_server_outside_leaves(self):
        m = model(DE)
        t1 = tun(m, 't1')
        t1.update(active='s4', servers=['s1', 's2', 's3', 's4'], other=['s5', 's6'])  # the line takes any country (countries null)
        t1.pop('countries')
        v = self.call('ov_model.hold_view', m, {}, {})  # standing on an nl server (the owner just turned the hold on)
        self.assertEqual(self.call('ov_model.leaving', v), ['t1'])  # the normal change takes it home
        self.assertEqual(self.call('ov_model.leaving', ov_model.effective(m)), [])  # (without the hold it stays)
        m['own']['edits'] = False  # a copy the owner never edited on the page: the hold alone takes it home
        self.assertEqual(self.call('ov_model.leaving', self.call('ov_model.hold_view', m, {}, {})), ['t1'])


class Shared(Twin):
    """Nano n82hold X1 (high): a tunnel SHARED by the pair and a lane (or by two lanes) was filtered by the FIRST holding channel only;
    the next channel read the filtered tunnel and its foreign t.hold. Rule (HOLD-COUNTRY-82): a shared tunnel follows the PAIR's hold;
    a lane's hold never narrows a tunnel the pair uses; two lane holds on one tunnel = the intersection, never a foreign country."""
    @staticmethod
    def shared(pair_hold=None, lane_hold=None, lane2_hold=None):
        m = model(pair_hold, lane_hold)
        m['channels'][1]['members'] = ['t1', 't2', 'v2']  # the lane also uses the pair's WireGuard tunnel t1
        if lane2_hold is not None:
            m['channels'].append({'id': 'c3', 'role': 'lane', 'table': 5203, 'prio': 5213, 'mark': '0x00030000', 'members': ['t2'],
                                  'active': 't2', 'targets': {'set': 'dst_net2', 'list': '/etc/y.list'}, 'fallback': {'on': True},
                                  'hold': lane2_hold})
        return m

    def test_lane_hold_never_narrows_the_pairs_tunnel(self):
        v = self.call('ov_model.hold_view', self.shared(None, NL), {}, {})
        # the pair holds nothing: t1 keeps its de servers, the pair keeps both members (before: t1 = [] by the lane's nl -> t1 left the pair)
        self.assertEqual((tun(v, 't1')['servers'], tun(v, 't1').get('hold')), (['s1', 's2', 's3'], None))
        self.assertEqual(chan(v, 'c1')['members'], ['t1', 'v1'])
        self.assertNotIn('hold_out', chan(v, 'c1'))
        self.assertIn('t1', chan(v, 'c2')['hold_out'])  # for the lane t1 stands outside nl: never ITS target
        self.assertEqual(tun(v, 't2')['servers'], ['s8', 's9'])

    def test_shared_tunnel_follows_the_pairs_hold(self):
        m = self.shared(DE, NL)
        m['channels'][0], m['channels'][1] = m['channels'][1], m['channels'][0]  # the lane FIRST in the model order
        v = self.call('ov_model.hold_view', m, {}, {})
        self.assertEqual((tun(v, 't1')['servers'], tun(v, 't1')['hold'], tun(v, 't1')['countries']), (['s1', 's2', 's3'], 'c1', ['de']))
        self.assertEqual(chan(v, 'c1')['members'], ['t1', 'v1'])
        self.assertNotIn('t1', chan(v, 'c1')['hold_out'])

    def test_two_lane_holds_intersect(self):
        v = self.call('ov_model.hold_view', self.shared(None, NL, NL), {}, {})
        self.assertEqual(tun(v, 't2')['servers'], ['s8', 's9'])
        v = self.call('ov_model.hold_view', self.shared(None, NL, {'on': True, 'country': 'pl'}), {}, {})
        # nl and pl have nothing in common: no server at all - never the other lane's country
        self.assertEqual((tun(v, 't2')['servers'], tun(v, 't2')['countries']), ([], []))
        v = self.call('ov_model.hold_view', self.shared(None, NL, {'on': True, 'country': 'nl', 'leave': True, 'to': []}), {'c3': True}, {})
        self.assertEqual(tun(v, 't2')['servers'], ['s8', 's9'])  # «any country» of c3 after its wait does not widen c2's nl


class Moves(Twin):
    def decide(self, m, cur, st=None, probes=None):
        v = ov_model.hold_view(m, {}, cur)
        return self.call('ov_ctl.decide', v, st or {'fails': {'t1': 1}}, probes or {'t1': False, 'v1': True}, 100, CFG, True,
                         {'ovpn_next': {'v1': True}})

    def test_bridge_only_inside_the_country(self):
        a, _s = self.decide(model(), {'v1': 'nl'})
        self.assertEqual((a['do'], a.get('bridge')), ('switch', 'start'))  # without a hold: the bridge to the nl OpenVPN
        a, _s = self.decide(model(DE), {'v1': 'nl'})
        self.assertNotEqual(a['do'], 'switch')  # holding de: no bridge to nl - the de walk goes on
        self.assertEqual((a['do'], a['tunnel']), ('server', 't1'))
        a, _s = self.decide(model(DE), {'v1': 'de'})
        self.assertEqual((a['do'], a.get('bridge'), a['tunnel']), ('switch', 'start', 'v1'))  # a de OpenVPN: the bridge is allowed

    def test_no_emergency_switch_outside(self):
        st = dead_pair()
        a, _s = self.decide(model(DE), {'v1': 'nl'}, st)
        self.assertEqual((a['do'], a['code']), ('none', C('OWN-SERVER-EXHAUSTED')))  # every de server failed: wait, never the nl member
        a, _s = self.decide(model(), {'v1': 'nl'}, dead_pair())
        self.assertEqual((a['do'], a['tunnel']), ('switch', 'v1'))  # (without the hold: the other protocol)

    def test_lane_other_protocol_inside_only(self):
        m = model(None, NL)
        tun(m, 't2')['servers'] = ['s8']
        st = {'fails': {'t2': 2}, 'failed_at': {'t2': {'s8': 90}}, 'restarts': {'t2': 95}}
        for cur, want in (({'v2': 'nl'}, 'switch'), ({'v2': 'de'}, 'none')):
            v = ov_model.hold_view(m, {}, cur)
            a, _s = self.call('ov_ctl.decide_lanes', v, st, {'t2': False, 'v2': True}, 100, CFG, LANES, True, {'ovpn_next': {'v2': False}})
            self.assertEqual(a['do'], want, cur)

    def test_leave_switch_inside_only(self):
        m = model(DE)
        tun(m, 't1')['active'] = 's4'
        tun(m, 't1')['servers'] = ['s1']
        st = {'failed_at': {'t1': {'s1': 90}}}
        for cur, want in (({'v1': 'nl'}, 'none'), ({'v1': 'de'}, 'switch')):
            v = ov_model.hold_view(m, {}, cur)
            a, _s = self.call('ov_ctl.decide_leave', v, st, {'t1': True, 'v1': True}, 100, CFG, {}, True, {'ovpn_next': {'v1': True}},
                              ['t1'])
            self.assertEqual(a['do'], want, cur)

    def test_no_gl_return_while_holding(self):
        cfg = dict(CFG, all_dead='gl', all_dead_gl_after=10)
        st = dict(dead_pair(('s1', 's2', 's3', 's4', 's5', 's6')), dead_since=0)
        st['fails']['v1'] = 2
        facts = {'ovpn_next': {'v1': False}}
        for m, want in ((model(), 'gl-restore'), (model(DE), 'none')):
            v = ov_model.hold_view(m, {}, {'v1': 'de'})
            a, _s = self.call('ov_ctl.decide', v, st, {'t1': False, 'v1': False}, 100, cfg, True, facts)
            self.assertEqual(a['do'], want)
        st['hold'] = {'c1': {'cc': 'de', 'since': 0, 'out': 50}}  # let leave: the owner's GL setting applies again
        a, _s = self.call('ov_ctl.decide', ov_model.hold_view(model(DE_LEAVE), {'c1': True}, {}), st, {'t1': False, 'v1': False}, 100, cfg,
                          True, facts)
        self.assertEqual(a['do'], 'gl-restore')

    def test_walk_order_follows_the_countries(self):
        v = ov_model.hold_view(model(DE_LEAVE), {'c1': True}, {})
        st = ov_ctl._st({'failed_at': {'t1': {'s1': 90, 's2': 90, 's3': 90}}, 'rank': {'s4': [9, 0, 1.0], 's6': [1, 5, 25.0]}})
        to, _f, _u = self.call('ov_ctl.walk_pick', v, st, 't1', 100, ov_ctl._cfg(CFG), {}, [])
        self.assertEqual(to, 's6')  # pl before nl although s4 (nl) is the fastest
        self.assertEqual(self.call('ov_ctl.by_country', v, ['s4', 's5', 's6', 's1'], ['de', 'pl', 'nl']), ['s1', 's6', 's4', 's5'])


def track(t, m, st, now, wan=True, facts=None, lanes=None, out=None, cur=None):
    """One hold_track step on the hold_view of the controller state (as ov_main: the view uses the state's own leave)."""
    v = ov_model.hold_view(m, ov_ctl.hold_out(st) if out is None else out, cur or {})
    return t.call('ov_ctl.hold_track', v, st, now, wan, CFG, lanes or {}, facts or {'ovpn_next': {'v1': False}})


def codes(st):
    return [e['code'] for e in st.get('ev') or []]


class Wait(Twin):
    def test_wait_starts_when_the_country_is_exhausted(self):
        st = track(self, model(DE), dead_pair(('s1', 's2')), 100)
        self.assertNotIn('hold', st)  # s3 is still untried: no wait yet
        st = track(self, model(DE), dict(dead_pair(), pending={'t1': ['server', 's3', 95, 0, 0]}), 100)
        self.assertNotIn('hold', st)  # an attempt in flight
        st = track(self, model(DE), dead_pair(), 100, facts={'ovpn_next': {'v1': True}})
        self.assertNotIn('hold', st)  # the OpenVPN executor still has a (de) host
        st = track(self, model(DE), dead_pair(), 100, facts={'ovpn_wait': {'v1': [C('OWN-OVPN-LOGIN-PACE'), 400]}})
        self.assertNotIn('hold', st)  # its untried host only waits for the login pace
        st = track(self, model(DE), dead_pair(), 100)
        self.assertEqual(st['hold'], {'c1': {'cc': 'de', 'since': 100, 'pz': 0}})
        self.assertEqual(st['ev'], [{'code': C('OWN-HOLD-WAIT'), 'channel': 'c1', 'country': 'de'}])
        self.assertEqual(ov_ctl.hold_out(st), {})
        st = track(self, model(), dead_pair(), 100)
        self.assertNotIn('hold', st)  # no hold: nothing

    def test_exhaustion_uses_the_walks_candidates(self):
        # Nano n82hold X3: the only untried de server s3 sits on the host the lane's t2 uses now (or is cooling) - the walk never takes
        # it, so the country IS exhausted; before, ranked() without avoid_hosts / cool kept it «untried» forever (no 194, no leave)
        m = model(DE)
        next(x for x in m['servers'] if x['id'] == 's3')['host'] = '203.0.113.8'  # = s8, t2's active server
        st = track(self, m, dead_pair(('s1', 's2')), 100)
        self.assertEqual(codes(st), [C('OWN-HOLD-WAIT')])
        st = track(self, model(DE), dict(dead_pair(('s1', 's2')), cool={'s3': 160}), 100)
        self.assertEqual(codes(st), [C('OWN-HOLD-WAIT')])
        st = track(self, model(DE), dead_pair(('s1', 's2')), 100)
        self.assertNotIn('hold', st)  # (a free untried s3: no wait)

    def test_no_leave_before_n_then_by_the_list(self):
        m = model(DE_LEAVE)
        st = track(self, m, dead_pair(), 100)
        self.assertEqual(st['ev'][0], {'code': C('OWN-HOLD-WAIT'), 'channel': 'c1', 'country': 'de', 'minutes': 5})
        st['ev'] = []
        st = track(self, m, st, 100 + 299)
        self.assertEqual((codes(st), ov_ctl.hold_out(st)), ([], {}))  # 4 min 59 s: still waiting
        st = track(self, m, st, 100 + 300)
        self.assertEqual(codes(st), [C('OWN-HOLD-LEFT')])
        self.assertEqual(st['ev'][0]['to'], 'pl')  # strictly the order of the list: the first country only
        self.assertEqual(ov_ctl.hold_out(st), {'c1': 1})
        v = ov_model.hold_view(m, ov_ctl.hold_out(st), {})
        self.assertEqual(tun(v, 't1')['servers'], ['s1', 's2', 's3', 's6'])
        # the leave setting off: never leaves
        st = track(self, model(dict(DE_LEAVE, leave=False)), dead_pair(), 100)
        st = track(self, model(dict(DE_LEAVE, leave=False)), st, 100 + 86400)
        self.assertEqual(ov_ctl.hold_out(st), {})

    def test_leave_country_by_country(self):
        m = model(DE_LEAVE)
        st = track(self, m, dead_pair(), 100)
        st = track(self, m, st, 400)
        self.assertEqual((st['ev'][-1]['to'], ov_ctl.hold_out(st)), ('pl', {'c1': 1}))
        # the OpenVPN member stands on an nl host: with only pl let it is no bridge / switch target yet
        v = ov_model.hold_view(m, ov_ctl.hold_out(st), {'v1': 'nl'})
        self.assertEqual((ent(v, 'v1')['countries'], chan(v, 'c1')['hold_out']), (['de', 'pl'], ['v1']))
        a, _s = self.call('ov_ctl.decide', v, st, {'t1': False, 'v1': True}, 401, CFG, True, {'ovpn_next': {'v1': True}})
        self.assertEqual((a['do'], a.get('server')), ('server', 's6'))  # the pl server, never the bridge to nl
        st['ev'] = []
        st = track(self, m, st, 401, cur={'v1': 'nl'}, facts={'ovpn_next': {'v1': True}})
        self.assertEqual(ov_ctl.hold_out(st), {'c1': 1})  # pl is not exhausted yet (s6 untried, OpenVPN has a pl host)
        st['failed_at']['t1']['s6'] = 410
        st = track(self, m, st, 420, cur={'v1': 'nl'})
        self.assertEqual((codes(st), st['ev'][-1]['to'], ov_ctl.hold_out(st)), ([C('OWN-HOLD-LEFT')], 'nl', {'c1': 2}))
        v = ov_model.hold_view(m, ov_ctl.hold_out(st), {'v1': 'nl'})
        self.assertEqual((tun(v, 't1')['servers'], chan(v, 'c1')['hold_out']), (['s1', 's2', 's3', 's6', 's4', 's5'], []))
        st['ev'] = []
        st = track(self, m, st, 430, cur={'v1': 'nl'})
        self.assertEqual((codes(st), ov_ctl.hold_out(st)), ([], {'c1': 2}))  # the end of the list: nothing more

    def test_wan_down_does_not_advance_the_timer(self):
        m = model(DE_LEAVE)
        st = track(self, m, dead_pair(), 100)
        st = track(self, m, st, 160, wan=False)
        self.assertEqual(st['hold']['c1']['wd'], 160)
        st = track(self, m, st, 160 + 1200, wan=False)  # 20 min without the WAN
        st = track(self, m, st, 1360 + 1)
        self.assertEqual(st['hold']['c1']['pz'], 1201)
        st = track(self, m, st, 1361 + 239)
        self.assertEqual(ov_ctl.hold_out(st), {})  # 60 + 239 s of WAN-up waiting < 5 min
        st = track(self, m, st, 1361 + 240)
        self.assertEqual(ov_ctl.hold_out(st), {'c1': 1})

    def test_back_home_and_the_return_after_leaving(self):
        m = model(DE_LEAVE)
        st = track(self, m, dead_pair(), 100)
        st = track(self, m, st, 400)
        self.assertEqual(ov_ctl.hold_out(st), {'c1': 1})
        # the pair answers on a pl server: away; the return delay (return_after 120 s) ends the leave
        tun(m, 't1')['active'] = 's6'
        st['fails'], st['ev'], st['stats'] = {'t1': 0}, [], {'t1': {'ok_since': 405}}  # a13-150 F11: a probe answered (no counter alone)
        st = track(self, m, st, 410)
        self.assertEqual((st['hold']['c1'].get('away'), ov_ctl.hold_out(st)), (410, {'c1': 1}))
        st = track(self, m, st, 529)
        self.assertEqual(ov_ctl.hold_out(st), {'c1': 1})
        st = track(self, m, st, 530)
        # a12-83 R82-01: the return delay is over, but every de server failed in this wait (s1 tried, s2 s3 blocked): home is not
        # confirmed alive - the leave stays, VPN-OWN-260 once
        self.assertEqual((ov_ctl.hold_out(st), codes(st)), ({'c1': 1}, [C('OWN-HOLD-HOME-DEAD')]))
        st['ev'] = []
        st = track(self, m, st, 560)
        self.assertEqual((ov_ctl.hold_out(st), codes(st)), ({'c1': 1}, []))
        st = self.call('ov_ctl.warm_note', st, 's2', True, 565, CFG)  # the background check: s2 (de) answers
        st = track(self, m, st, 570)
        self.assertEqual(ov_ctl.hold_out(st), {})  # home confirmed: held again, the carrier outside leaves by the normal change
        v = ov_model.hold_view(m, {}, {})
        self.assertEqual(ov_model.leaving(v), ['t1'])
        tun(m, 't1')['active'] = 's2'  # the normal change brought it home
        st = track(self, m, st, 600)
        self.assertEqual((codes(st), st.get('hold')), ([C('OWN-HOLD-BACK')], None))
        # the wait ends with a server of the country: back as well
        st = track(self, m, dead_pair(), 700)
        st['fails'], st['ev'] = {'t1': 0}, []
        self.assertEqual(codes(track(self, m, st, 750)), [])  # a13-150 F11: the counter starts anew with a changed server - no answer yet
        st['stats'] = {'t1': {'ok_since': 755}}
        st = track(self, m, st, 760)
        self.assertEqual(codes(st), [C('OWN-HOLD-BACK')])

    def test_owner_edits_mid_wait(self):
        st = track(self, model(DE_LEAVE), dead_pair(), 100)
        st2 = track(self, model(), st, 200)
        self.assertNotIn('hold', st2)  # the hold switched off: the record goes
        st2 = track(self, model(dict(DE_LEAVE, country='at')), st, 200)
        self.assertEqual(st2['hold'], {'c1': {'cc': 'at', 'since': 200, 'pz': 0}})  # another country: a new wait from zero
        st2 = track(self, model(dict(DE_LEAVE, after=1)), st, 161)
        self.assertEqual(ov_ctl.hold_out(st2), {'c1': 1})  # a shorter N counts the time already waited

    def test_lane_wait_and_leave(self):
        m = model(None, dict(NL, leave=True, after=2))
        st = {'fails': {'t2': 2}, 'failed_at': {'t2': {'s8': 90, 's9': 90}}, 'blocked': {'s9': 2000}}
        st = track(self, m, st, 100, lanes=LANES, facts={'ovpn_next': {'v2': False}})
        self.assertEqual(codes(st), [C('OWN-HOLD-WAIT')])
        st = track(self, m, st, 220, lanes=LANES, facts={'ovpn_next': {'v2': False}})
        self.assertEqual(codes(st)[-1], C('OWN-HOLD-LEFT'))
        self.assertEqual(st['ev'][-1]['to'], 'pl')
        self.assertEqual(ov_ctl.hold_out(st), {'c2': 1})

    def test_lane_without_its_return_after_never_takes_the_pairs(self):
        # Nano n82hold X2: Lua used `lane and x.return_after or cfg.return_after` - a lane without its own return_after got the pair's
        # 120 s and ended its leave; py keeps None (no return). The twin replay (tearDown) compares every step.
        m = model(None, dict(NL, leave=True, after=2))
        lanes = {'dst_net1': {k: v for k, v in LANES['dst_net1'].items() if k != 'return_after'}}
        st = {'fails': {'t2': 2}, 'failed_at': {'t2': {'s8': 90, 's9': 90}}, 'blocked': {'s9': 2000}}
        st = track(self, m, st, 100, lanes=lanes, facts={'ovpn_next': {'v2': False}})
        st = track(self, m, st, 220, lanes=lanes, facts={'ovpn_next': {'v2': False}})
        self.assertEqual(ov_ctl.hold_out(st), {'c2': 1})
        tun(m, 't2')['active'] = 's11'  # the lane answers on its pl fallback server
        st['fails'], st['ev'] = {'t2': 0}, []
        st = track(self, m, st, 230, lanes=lanes, facts={'ovpn_next': {'v2': False}})
        st = track(self, m, st, 230 + 3600, lanes=lanes, facts={'ovpn_next': {'v2': False}})
        self.assertEqual(ov_ctl.hold_out(st), {'c2': 1})  # no own return_after: the leave stays

    def test_stable_lane_never_leaves(self):
        m = model(None, dict(NL, leave=True, after=1))
        lanes = {'dst_net1': dict(LANES['dst_net1'], character='stable')}
        st = {'fails': {'t2': 3}, 'failed_at': {'t2': {'s8': 90, 's9': 90}}, 'blocked': {'s9': 2000}}
        st = track(self, m, st, 100, lanes=lanes, facts={'ovpn_next': {'v2': False}})
        st = track(self, m, st, 100 + 86400, lanes=lanes, facts={'ovpn_next': {'v2': False}})
        self.assertEqual((codes(st), ov_ctl.hold_out(st)), ([C('OWN-HOLD-WAIT')], {}))  # «Стабильная» keeps its country as before
        r = self.call('ov_servers.edit', model(), {}, [{'op': 'hold', 'line': 'c2', 'on': True, 'leave': True}],
                      {'mode': 'on', 'stable': ['dst_net1']})
        self.assertEqual(r['errors'][0]['why'], 'stable')

    def test_state_survives_prune(self):
        st = track(self, model(DE_LEAVE), dead_pair(), 100)
        self.assertEqual(self.call('ov_ctl.prune', st, 200, CFG)['hold'], st['hold'])


class HomeDead(Twin):
    """a12-83 R82-01 (review -82, reproduced): the pair c1 holds de with the leave; every de server failed, the OpenVPN member v1 carries on a pl
    host after the leave. Before: return_after (120 s) ended the leave although nobody in de answered; hold_view narrowed v1 to de, the
    executor's pl host was «gone» and decide_leave changed it break-before-make into a dead de host - the LAN lost its working foreign
    server, waited N minutes again: ~2 min on / N+2 min off. Owner: back home only when home is CONFIRMED alive."""
    CFG = {'bridge': 'on', 'return_primary': 'never', 'fails_needed': 3, 'return_after': 120}

    def setup(self):
        m = model(DE_LEAVE)
        m['channels'][0]['active'] = 'v1'
        T = 1000
        st = {'fails': {'t1': 3}, 'stats': {'t1': {'ring': '000', 'rtt': None, 'ok_since': None},
                                            'v1': {'ring': '111', 'rtt': 30, 'ok_since': T - 50}},
              'failed_at': {'t1': {'s1': T - 300, 's2': T - 300, 's3': T - 300}},
              'hold': {'c1': {'cc': 'de', 'out': T - 60, 'k': 1}}}
        return m, st, T, {'ovpn_country': {'v1': 'pl'}, 'ovpn_next': {'v1': True}}

    def track(self, m, st, now, facts):
        v = self.call('ov_model.hold_view', m, ov_ctl.hold_out(st), facts['ovpn_country'])
        return self.call('ov_ctl.hold_track', v, st, now, None, self.CFG, {}, facts)

    def test_dead_home_keeps_the_working_foreign_server(self):
        m, st, T, facts = self.setup()
        st = self.track(m, st, T, facts)
        self.assertEqual(st['hold']['c1']['away'], T)
        st = self.track(m, st, T + 130, facts)
        self.assertEqual(ov_ctl.hold_out(st), {'c1': 1})  # before: {} (the leave ended with home dead)
        self.assertEqual(st['ev'], [{'code': C('OWN-HOLD-HOME-DEAD'), 'channel': 'c1', 'country': 'de', 'seconds': 130}])
        st['ev'] = []
        for t in (T + 200, T + 900, T + 3000):
            st = self.track(m, st, t, facts)
        self.assertEqual((ov_ctl.hold_out(st), codes(st)), ({'c1': 1}, []))  # said once; the leave stays as long as home is dead
        v = self.call('ov_model.hold_view', m, ov_ctl.hold_out(st), facts['ovpn_country'])
        # the pl host stays allowed: the executor's host is not «gone», v1 is no hold_out member - no break-first change
        self.assertEqual((ent(v, 'v1')['countries'], chan(v, 'c1')['hold_out']), (['de', 'pl'], []))
        self.assertTrue(self.call('ov_ovprof.host_ok', ent(v, 'v1'), host('198.51.100.3', id='h3', country='pl')))

    def test_member_at_home_confirms_and_takes_the_channel(self):
        m, st, T, facts = self.setup()
        st = self.track(m, st, T, facts)
        st = self.track(m, st, T + 130, facts)
        self.assertEqual(ov_ctl.hold_out(st), {'c1': 1})
        # t1 (WireGuard) answers on its de server s1: home is confirmed - the leave ends
        st['fails'] = {}
        st['stats']['t1'] = {'ring': '111', 'rtt': 20, 'ok_since': T + 140}
        st = self.track(m, st, T + 150, facts)
        self.assertEqual(ov_ctl.hold_out(st), {})
        v = self.call('ov_model.hold_view', m, ov_ctl.hold_out(st), facts['ovpn_country'])
        self.assertEqual(chan(v, 'c1')['hold_out'], ['v1'])
        probes = {'t1': {'ok': True}, 'v1': {'ok': True}}
        act, _s = self.call('ov_ctl.decide_leave', v, st, probes, T + 151, self.CFG, {}, True, facts, ['v1'])
        self.assertEqual((act['do'], act['tunnel'], act.get('bridge')), ('switch', 't1', 'start'))  # through the bridge to t1 at home
        act, _s = self.call('ov_ctl.decide_leave', v, st, probes, T + 151, dict(self.CFG, bridge='off'), {}, True, facts, ['v1'])
        # without the bridge: the make-before-break switch to t1 at home, never the break-first host change of the working v1
        self.assertEqual((act['do'], act['code'], act['tunnel']), ('switch', C('OWN-CHANNEL-SWITCH'), 't1'))

    def test_wireguard_carrier_with_an_untried_home_server_returns(self):
        # the WireGuard carrier abroad: its change is make-before-break with a required handshake - an untried de server is the probe
        m = model(DE_LEAVE)
        tun(m, 't1')['active'] = 's6'
        T = 1000
        st = {'fails': {}, 'stats': {'t1': {'ring': '111', 'rtt': 30, 'ok_since': T - 50}},
              'failed_at': {'t1': {'s1': T - 300, 's2': T - 300}}, 'hold': {'c1': {'cc': 'de', 'out': T - 60, 'k': 1}}}
        facts = {'ovpn_country': {}, 'ovpn_next': {'v1': False}}
        st = self.track(m, st, T, facts)
        st = self.track(m, st, T + 130, facts)
        self.assertEqual(ov_ctl.hold_out(st), {})  # s3 untried at home: the normal change tries it without a break
        st2 = dict(st, hold={'c1': {'cc': 'de', 'out': T - 60, 'k': 1, 'away': T}}, failed_at={'t1': {'s1': 700, 's2': 700, 's3': 700}})
        st2 = self.track(m, st2, T + 130, facts)
        self.assertEqual((ov_ctl.hold_out(st2), codes(st2)), ({'c1': 1}, [C('OWN-HOLD-HOME-DEAD')]))  # all tried: stays


class Edit(Twin):
    CTX = {'mode': 'on', 'busy': {'v1': ['h2']}}

    def edit(self, m, ops, ctx=None):
        return self.call('ov_servers.edit', m, {}, ops, ctx or self.CTX)

    def test_hold_op(self):
        r = self.edit(model(), [{'op': 'hold', 'line': 'c1', 'on': True}])
        self.assertTrue(r['ok'])
        self.assertEqual(chan(r['model'], 'c1')['hold'], {'on': True, 'country': 'de'})  # the country of the carrying server
        r = self.edit(model(), [{'op': 'hold', 'line': 'c1', 'on': True, 'country': 'nl', 'leave': True, 'after': 45,
                                 'countries': ['pl']}])
        self.assertEqual(chan(r['model'], 'c1')['hold'], {'on': True, 'country': 'nl', 'leave': True, 'after': 45, 'to': ['pl']})
        r = self.edit(model(), [{'op': 'hold', 'line': 'c2', 'on': True, 'countries': ['pl']}])
        self.assertEqual(r['errors'][0]['why'], 'lane')  # a lane leaves by its fallback countries
        r = self.edit(model(), [{'op': 'hold', 'line': 'c1', 'on': True, 'after': 0}])
        self.assertEqual(r['errors'][0]['why'], 'form')
        m = model()
        m['channels'][0]['active'] = 'v1'
        r = self.edit(m, [{'op': 'hold', 'line': 'c2', 'on': True}])
        self.assertEqual(chan(r['model'], 'c2')['hold']['country'], 'nl')
        r = self.edit(m, [{'op': 'hold', 'line': 'c1', 'on': True}], {'mode': 'on', 'busy': {'v1': ['h3']}})
        self.assertEqual(chan(r['model'], 'c1')['hold']['country'], 'pl')  # OpenVPN carries: its current host's country
        r = self.edit(m, [{'op': 'hold', 'line': 'c1', 'on': True}], {'mode': 'off'})
        self.assertEqual(r['errors'][0]['why'], 'country')  # nobody carries, no country given

    def test_country_without_switched_on_server_refused(self):
        r = self.edit(model(), [{'op': 'hold', 'line': 'c1', 'on': True, 'country': 'at'}])
        self.assertEqual((r['ok'], r['errors'][0]['code'], r['errors'][0]['why']), (False, C('OWN-EDIT-EMPTY-LINE'), 'hold'))
        ops = [{'op': 'enable', 'server': x, 'on': False} for x in ('s1', 's2', 's3', 'h1')]
        r = self.edit(model(DE), ops)
        self.assertEqual(r['errors'][0]['why'], 'hold')  # the owner switches every de server off: refused
        self.assertTrue(self.edit(model(), ops)['ok'])  # (without the hold: allowed, the line has nl / pl servers)
        self.assertTrue(self.edit(model(DE), ops[:3])['ok'])  # h1 (de) stays

    def test_page_answer(self):
        st = ov_ctl._st(track(self, model(DE_LEAVE), dead_pair(), 100))
        v = self.call('ov_servers.view', model(DE_LEAVE), {'mode': 'on', 'now': 160, 'ctl': st, 'cfg': CFG, 'lanes': LANES})
        h = next(x for x in v['lines'] if x['line'] == 'c1')['hold']
        self.assertEqual(h, {'on': True, 'country': 'de', 'leave': True, 'after': 5, 'to': ['pl', 'nl'], 'state': 'wait',
                             'code': C('OWN-HOLD-WAIT'), 'waited': 60, 'left': 240})
        h2 = next(x for x in v['lines'] if x['line'] == 'c2')['hold']
        self.assertEqual((h2['on'], h2['state'], h2['after']), (False, 'off', 30))


class Codes(unittest.TestCase):
    def test_codes(self):
        for k, n in (('OWN-HOLD-WAIT', '194'), ('OWN-HOLD-LEFT', '195'), ('OWN-HOLD-BACK', '196'), ('OWN-HOLD-HOME-DEAD', '260')):
            c = C(k)
            self.assertEqual(c, 'VPN-OWN-' + n)
            self.assertEqual(ov_codes.CODES[c]['number'], '005-015-' + n)
            self.assertTrue(ov_codes.CODES[c]['ru'] and ov_codes.CODES[c]['en'])
        for n in ('186', '187', '188'):
            self.assertNotIn('VPN-OWN-' + n, ov_codes.CODES)  # reserved for the page design


if __name__ == '__main__':
    unittest.main()
