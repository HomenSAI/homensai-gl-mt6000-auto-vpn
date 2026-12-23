# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 item 31 (owner 30.11 ~20:45 / ~22:05): PROVIDER FAILOVER (NordVPN main -> Proton reserve and back). Unit + twin.
  PV-1  ov_prov: provider_of (Nord / Proton / Mullvad / other by host, name, CN, comment), the one profile table (every number with its source;
        the OpenVPN timing numbers = the CURRENT values, the spec's numbers only 'proposed' - owner 30.11 22:15), profile_cfg, providers /
        roles, set_reserve (576 same provider, 576 same hosts under another label - Nano S10, 571 nothing to run), attach_reserve (one WG
        member over every reserve server, the OpenVPN member, keep by reserve_keep / the connections), tier_view, the logins file v1 -> v2,
        session_limit, outage_estimate, the settings bounds
  PV-2  ov_provctl.exhausted (G11): every condition false alone -> not exhausted (an untried WireGuard server, an untried host waiting for the
        pace, a pending attempt, the episode opened in this very tick - Fable F1, the WAN cold / down, a late tick); the account pause = the
        end; no servers = exhausted why=empty
  PV-3  decide_providers (G10-G22) on short scripted runs: no reserve = exactly ov_ctl.decide; 561 then 560 one tick after the walk; the keep
        dead -> the reserve walked, 568 before its OpenVPN login; 563 after the window, 564 on a flap with the window doubled; 562 after
        provider_bridge_after s of darkness (owner В1 default ON); 570 when the owner switches it off; no move without the WAN; 573 with the
        held country; the manual choice
  PV-4  ov_model.switch_tier / desired (the reserve's kept tunnel up, its route only when carrying), ov_persist (prov on flash: which reserve
        member carried - Nano S3, the latches across a power cut, a long power-off = nothing), the settings wiring of ov_main, codes 560-577
  PV-5  the Lua twin replays every call of PV-1..PV-4 (one generic driver: ov_driver_prov111.lua)
Python is the reference; the Lua twin must answer alike."""
import copy
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_main  # noqa: E402
import ov_mode  # noqa: E402
import ov_model  # noqa: E402
import ov_ovpn  # noqa: E402
import ov_persist  # noqa: E402
import ov_prov  # noqa: E402
import ov_provctl as PC  # noqa: E402
import ov_stateful111 as H  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')
MODS = {'ov_ctl': ov_ctl, 'ov_mode': ov_mode, 'ov_prov': ov_prov, 'ov_provctl': PC, 'ov_model': ov_model, 'ov_persist': ov_persist, 'ov_ovpn': ov_ovpn}


class Rec:
    """Every call made through it is recorded (fn, args, out) for the Lua replay."""
    def __init__(self):
        self.calls = []

    def __call__(self, fn, *args):
        mod, name = fn.split('.')
        a = json.loads(json.dumps(args))
        out = getattr(MODS[mod], name)(*args)
        self.calls.append({'fn': fn, 'args': a, 'out': json.loads(json.dumps(out))})
        return out


R = Rec()


def base():
    return H.model_two(3, 2, 2, 1)


def probes(**kw):
    out = {'t1': {'ok': True}, 'v1': {'ok': False}, 't3': {'ok': True}, 'v2': {'ok': False}}
    for k, v in kw.items():
        out[k] = {'ok': v}
    return out


CFG = {'bridge': 'off', 'fails_needed': 3, 'provider_bridge': 0, 'provider_failover': 1, 'provider_return_after': 120,
       'provider_bridge_after': 180, 'reserve_plan': 1, 'test': 'off'}


def tick(model, st, pr, now, cfg=None, wan=None, facts=None):
    return R('ov_provctl.decide_providers', model, st, pr, now, cfg or CFG, wan, facts or {})


class PV1Prov(unittest.TestCase):
    def test_provider_of(self):
        for args, want in ((['US-FREE#125', None], 'proton'), ([None, 'node-ch-03.protonvpn.net'], 'proton'), ([None, 'de1402.nordvpn.com'], 'nordvpn'),
                           ([None, 'de12.wg.nordhold.net'], 'nordvpn'), (['se-got-wg-001', None], 'mullvad'), (['home', '1.2.3.4'], 'other'),
                           (['x', '5.6.7.8', None, '# Proton VPN config'], 'proton'), (['proton-ch-1', None], 'proton'),
                           (['srv', '1.1.1.1', 'node-us-125.protonvpn.net'], 'proton')):
            self.assertEqual(R('ov_prov.provider_of', *args), want, args)
        self.assertEqual(R('ov_prov.name_of', 'wg'), 'other')

    def test_profiles_current_values_and_sources(self):
        for name in ('nordvpn', 'proton', 'mullvad', 'other'):
            p = R('ov_prov.profile', name)
            self.assertEqual(p['login_gap'], [120, 'current'])
            self.assertEqual(p['login_pace'], [6, 'current'])
            self.assertEqual(p['auth_pause'], [300, 'current'])
        self.assertEqual(R('ov_prov.profile', 'proton')['max_sessions'], [1, 'official'])
        self.assertEqual(R('ov_prov.profile', 'nordvpn')['proposed']['login_pace'][0], 5)
        c = R('ov_prov.profile_cfg', 'proton', {'login_gap': 200}, None)
        self.assertEqual((c['login_gap'], c['login_pace'], c['max_sessions'], c['auth_backoff']), (200, 6, 1, [300, 600, 1200, 1800]))
        self.assertEqual(R('ov_prov.profile_cfg', 'proton', None, 10)['max_sessions'], 10)
        self.assertEqual(R('ov_prov.profile_cfg', 'zzz', None, None)['max_sessions'], 1)

    def test_providers_and_reserve(self):
        m = base()
        ps = R('ov_prov.providers', m)
        self.assertEqual([(p['name'], p['role'], p['accounts']) for p in ps],
                         [('nordvpn', 'primary', ['wg:i1', 'ovpn:v1']), ('proton', 'reserve', ['wg:i3', 'ovpn:v2'])])
        self.assertEqual(R('ov_prov.provider_of_tunnel', m, 't3'), 'proton')
        self.assertEqual(R('ov_prov.provider_of_tunnel', m, 'v1'), 'nordvpn')
        self.assertEqual(R('ov_prov.reserve_name', m), 'proton')
        _m2, code = R('ov_prov.set_reserve', m, 'nordvpn', None)
        self.assertEqual(code, 'OWN-PROVIDER-SAME-ACCOUNT')
        _m2, code = R('ov_prov.set_reserve', m, 'mullvad', None)
        self.assertEqual(code, 'OWN-PROVIDER-NO-RESERVE')
        m3, code = R('ov_prov.set_reserve', m, None, None)
        self.assertEqual((code, R('ov_prov.reserve_name', m3)), ('OWN-PROVIDER-FAILOVER-OFF', None))
        m4, code = R('ov_prov.set_reserve', m3, 'proton', 2)
        self.assertEqual((code, m4['providers']), ('OWN-PROVIDER-PROFILE', [{'name': 'proton', 'role': 'reserve', 'plan': 2}]))
        # Nano S10: the same NordVPN host under an unknown label = the same account
        m5 = copy.deepcopy(m3)
        m5['identities'].append({'id': 'i9', 'address': ['10.9.9.2/32'], 'mtu': 1420})
        m5['servers'].append({'id': 'x1', 'host': '10.9.0.2', 'port': 51820, 'usable': True, 'identity': 'i9', 'pub': 'X', 'keepalive': 25})
        self.assertEqual(R('ov_prov.set_reserve', m5, 'other', None)[1], 'OWN-PROVIDER-SAME-ACCOUNT')

    def test_attach_and_views(self):
        m = base()
        r = m['channels'][0]['reserve']
        self.assertEqual((r['provider'], r['members'], r['keep'], r['sessions']), ('proton', ['t3', 'v2'], ['t3'], 1))
        t3 = ov_model._by_id(m['tunnels'], 't3')
        self.assertEqual((t3['dev'], t3['servers']), ('ovw2', ['p1', 'p2']))
        m0 = copy.deepcopy(m)
        m0['channels'][0].pop('reserve')
        m1 = copy.deepcopy(m0)
        m1['tunnels'] = [t for t in m1['tunnels'] if t['id'] != 't3']
        m1 = R('ov_prov.attach_reserve', m1, 0, None)  # no tunnel holds the reserve's servers yet: a new one, the next free id / device
        self.assertEqual([(t['id'], t['dev'], t['servers'], t['active']) for t in m1['tunnels']], [('t1', 'ovw1', ['w1', 'w2', 'w3'], 'w1'),
                                                                                                  ('t2', 'ovw2', ['p1', 'p2'], 'p1')])
        self.assertEqual(m1['channels'][0]['reserve']['members'], ['t2', 'v2'])
        self.assertEqual(R('ov_prov.attach_reserve', m0, 2, 1)['channels'][0]['reserve']['keep'], ['t3'])  # both only with >= 2 connections
        self.assertEqual(R('ov_prov.attach_reserve', m0, 2, 2)['channels'][0]['reserve']['keep'], ['t3', 'v2'])
        self.assertEqual(R('ov_prov.attach_reserve', m0, 1, 1)['channels'][0]['reserve']['keep'], ['v2'])
        v = R('ov_prov.tier_view', m, 'reserve', None, None)
        self.assertEqual((v['channels'][0]['members'], v['channels'][0]['active'], 'reserve' in v['channels'][0]), (['t3', 'v2'], 't3', False))
        v = R('ov_prov.tier_view', m, 'reserve', None, ['t3'])
        self.assertEqual(v['channels'][0]['members'], ['t3'])
        self.assertEqual(R('ov_provctl.primary_view', m, None)['tunnels'][0]['id'], 't1')
        self.assertEqual([t['id'] for t in R('ov_provctl.primary_view', m, None)['tunnels']], ['t1'])

    def test_logins_v2_and_misc(self):
        v1 = {'boot': 'b', 't': 5, 'logins': [1, 2], 'last': 2}
        sp = R('ov_prov.logins_split', v1, 'nordvpn')
        self.assertEqual(sp, {'nordvpn': {'boot': 'b', 't': 5, 'logins': [1, 2], 'last': 2}})
        j = R('ov_prov.logins_join', dict(sp, proton={'logins': [3]}), 'b2', 9)
        self.assertEqual(j, {'v': 2, 'boot': 'b2', 't': 9, 'accounts': {'nordvpn': {'logins': [1, 2], 'last': 2}, 'proton': {'logins': [3]}}})
        self.assertEqual(R('ov_prov.logins_split', j, 'nordvpn')['proton'], {'boot': 'b2', 't': 9, 'logins': [3]})
        self.assertTrue(R('ov_prov.session_limit', 'AUTH_FAILED: Maximum connection limit reached'))
        self.assertFalse(R('ov_prov.session_limit', 'AUTH_FAILED'))
        self.assertEqual(R('ov_prov.outage_estimate', 10, 10, 120, 6), 10 * 11 + 10 * 120)
        self.assertEqual(R('ov_prov.cfg_of', {'provider_bridge': 0, 'reserve_plan': 99}),
                         {'provider_failover': 1, 'provider_return_after': 120, 'provider_bridge': 0, 'provider_bridge_after': 180, 'provider_bridge_silent': 1,
                          'reserve_plan': 1, 'reserve_keep': 0})


def run_until(model, st, now, end, pr, cfg=None, wan=None, facts=None, stop=None):
    """ticks now..end-1 with constant probes; -> (model, st, [acts with their tick])"""
    acts = []
    for t in range(now, end):
        a, st = tick(model, st, pr if not callable(pr) else pr(t, model, st), t, cfg, wan, facts)
        acts.append((t, a))
        if a.get('do') == 'tier':
            model = R('ov_model.switch_tier', model, 'c1', a['tunnel'])[0]
        st = R('ov_provctl.clear_ev', st) if not (stop and stop(a, st)) else st
        if stop and stop(a, st):
            break
    return model, st, acts


class PV2Exhausted(unittest.TestCase):
    def view_dead(self, n_tried=3):
        m = base()
        v = R('ov_provctl.primary_view', m, 't1')
        s = {'fails': {'t1': 3, 'v1': 3}, 'walk_ep': {'t1': 100, 'v1': 100},
             'failed_at': {'t1': {('w%d' % i): 101 + i for i in range(1, n_tried + 1)}}}
        return v, s

    def test_each_condition(self):
        v, s = self.view_dead()
        f = {'ovpn_next': {'v1': False}}
        self.assertTrue(R('ov_provctl.exhausted', v, s, f, 200, CFG)[0])
        info = R('ov_provctl.exhausted', v, s, f, 200, CFG)[1]
        self.assertEqual((info['tried_wg'], info['seconds'], info['ep']), (3, 100, 100))
        v2, s2 = self.view_dead(2)  # w3 untried
        self.assertFalse(R('ov_provctl.exhausted', v2, s2, f, 200, CFG)[0])
        self.assertFalse(R('ov_provctl.exhausted', v, s, {'ovpn_next': {'v1': True}}, 200, CFG)[0])
        self.assertFalse(R('ov_provctl.exhausted', v, s, {'ovpn_fresh': {'v1': True}, 'ovpn_wait': {'v1': [C('OWN-OVPN-LOGIN-PACE'), 260]}},
                           200, CFG)[0])  # an untried host waits for the pace: no end (F9)
        self.assertTrue(R('ov_provctl.exhausted', v, s, {'ovpn_fresh': {'v1': True}, 'ovpn_wait': {'v1': [C('OWN-OVPN-AUTH-PAUSE'), 900]}},
                          200, CFG)[0])  # the account pause after a refusal = the end (F95G-01)
        self.assertFalse(R('ov_provctl.exhausted', v, dict(s, walk_ep={'t1': 100, 'v1': 200}), f, 200, CFG)[0])  # F1
        self.assertFalse(R('ov_provctl.exhausted', v, dict(s, pending={'t1': ['server', 'w1', 199, 0, 0, False]}), f, 200, CFG)[0])
        self.assertFalse(R('ov_provctl.exhausted', v, dict(s, fails={'t1': 3, 'v1': 1}), f, 200, CFG)[0])
        self.assertFalse(R('ov_provctl.exhausted', v, dict(s, wan='down'), f, 200, CFG)[0])
        self.assertFalse(R('ov_provctl.exhausted', v, dict(s, wan_up=190), f, 200, dict(CFG, wan_cold=30))[0])
        self.assertFalse(R('ov_provctl.exhausted', v, s, dict(f, late=True), 200, CFG)[0])
        # walkfix L2 (review B L2): a clock without NTP never holds the end of the walk; a clock jump's no-penalty window does
        self.assertTrue(R('ov_provctl.exhausted', v, s, dict(f, no_penalty=True, jumped=False), 200, CFG)[0])
        self.assertFalse(R('ov_provctl.exhausted', v, s, dict(f, no_penalty=True, jumped=True), 200, CFG)[0])
        self.assertFalse(R('ov_provctl.exhausted', v, s, dict(f, no_penalty=True), 200, CFG)[0])  # an old caller: as before
        e = copy.deepcopy(v)
        e['tunnels'][0]['servers'] = []
        e['openvpn'] = []
        ok, info = R('ov_provctl.exhausted', e, s, f, 200, CFG)
        self.assertEqual((ok, info['why']), (True, 'empty'))


class PV3Decide(unittest.TestCase):
    def test_no_reserve_is_plain_decide(self):
        m = base()
        m['channels'][0].pop('reserve')
        pr = probes(t1=False)
        for t in range(10, 20):
            a1, s1 = ov_ctl.decide(m, {}, pr, t, CFG, None, {})
            a2, s2 = tick(m, {}, pr, t)
            self.assertEqual((a1, s1), (a2, s2))

    def dead_world(self, cfg=None, t3=True, facts=None):
        """the main provider dead and walked (every WireGuard server failed in this episode, no OpenVPN host to offer)"""
        m = base()
        st = {'fails': {'t1': 3, 'v1': 3}, 'walk_ep': {'t1': 100, 'v1': 100}, 'failed_at': {'t1': {'w1': 101, 'w2': 111, 'w3': 121}}}
        f = dict({'ovpn_next': {'v1': False}, 'reserve': {'ovpn_next': {'v2': True}}}, **(facts or {}))
        return m, st, probes(t1=False, v1=False, t3=t3), f

    def test_failover_then_return_then_flap(self):
        m, st, pr, f = self.dead_world()
        a, st = tick(m, st, pr, 200, CFG, None, f)
        self.assertEqual((a['do'], a['code'], a['tunnel'], a['why']), ('tier', C('OWN-PROVIDER-FAILOVER'), 't3', 'walk'))
        self.assertIn(C('OWN-PROVIDER-EXHAUSTED'), [e['code'] for e in PC.ev_of(st)])
        m = R('ov_model.switch_tier', m, 'c1', 't3')[0]
        st = R('ov_provctl.clear_ev', st)
        # the main member answers again: back only after 120 s of answers
        m, st, acts = run_until(m, st, 201, 400, probes(t1=True, v1=False, t3=True), facts=f,
                                stop=lambda a, s: a.get('do') == 'tier')
        t, a = acts[-1]
        self.assertEqual((a['code'], a['why'], a['tunnel']), (C('OWN-PROVIDER-RETURN'), 'steady', 't1'))
        self.assertGreaterEqual(t - 201, 120)
        m = R('ov_model.switch_tier', m, 'c1', 't1')[0]
        st = R('ov_provctl.clear_ev', st)
        # a flap: the main one dies 20 s later -> back on the reserve at once, the window doubled
        m, st, acts = run_until(m, st, t + 1, t + 60, probes(t1=False, v1=False, t3=True), facts=f, stop=lambda a, s: a.get('do') == 'tier')
        a = acts[-1][1]
        self.assertEqual((a['code'], a.get('after')), (C('OWN-PROVIDER-RETURN-FLAP'), 240))
        self.assertEqual(ov_model._by_id(m['channels'], 'c1')['active'], 't3')

    def test_failover_on_by_default_rc4(self):
        """rc4 (owner 02.12 ~09:15): the reserve provider's failover is ON by default - a settings dict WITHOUT any provider key (the owner
        only added the reserve, e.g. Proton WireGuard): with NordVPN fully down the channel goes to the reserve and returns after the
        stability window (provider_return_after 120 s). ov_prov.SETTINGS provider_failover = 1 (py ov_prov.py:38, lua ov_prov.lua:10)."""
        self.assertEqual(R('ov_prov.cfg_of', {})['provider_failover'], 1)
        self.assertEqual(R('ov_prov.cfg_of', {})['provider_return_after'], 120)
        bare = {k: v for k, v in CFG.items() if k not in ('provider_failover', 'provider_return_after', 'provider_bridge_after', 'reserve_plan')}
        m, st, pr, f = self.dead_world()
        a, st = tick(m, st, pr, 200, bare, None, f)
        self.assertEqual((a['do'], a['code'], a['tunnel']), ('tier', C('OWN-PROVIDER-FAILOVER'), 't3'))
        m = R('ov_model.switch_tier', m, 'c1', 't3')[0]
        st = R('ov_provctl.clear_ev', st)
        m, st, acts = run_until(m, st, 201, 400, probes(t1=True, v1=False, t3=True), cfg=bare, facts=f,
                                stop=lambda a, s: a.get('do') == 'tier')
        t, a = acts[-1]
        self.assertEqual((a['code'], a['why'], a['tunnel']), (C('OWN-PROVIDER-RETURN'), 'steady', 't1'))
        self.assertGreaterEqual(t - 201, 120)

    def test_no_move_without_wan_and_withdraw(self):
        m, st, pr, f = self.dead_world(t3=False)
        a, st = tick(m, st, pr, 200, CFG, None, f)
        self.assertNotEqual(a.get('do'), 'tier')
        self.assertEqual(st['prov']['said'], 100)
        a, st = tick(m, R('ov_provctl.clear_ev', st), pr, 205, CFG, False, f)
        self.assertNotIn('said', st['prov'])
        self.assertIn(C('OWN-WAN-FAIL-WITHDRAWN'), [e['code'] for e in PC.ev_of(st)])

    def reserve_walk(self, pr_of, f, end, m=None, cfg=CFG):
        """a13-149 (audit A1 / A2): the exhausted main provider, the reserve's acts EXECUTED (the server of t3 changes, the attempt is pending)
        -> [(t, act)] up to the first move of the LAN"""
        m0, st, _pr, f0 = self.dead_world()
        m, f0, acts = m or m0, dict(f0, **f), []
        for t in range(200, end):
            tn = ov_model._by_id(m['tunnels'], 't3')
            a, st = tick(m, st, pr_of(t, tn['active'], a if t > 200 else {}), t, cfg, None, f0)
            st = R('ov_provctl.clear_ev', st)
            acts.append((t, a))
            if a.get('do') == 'tier':
                break
            if a.get('tier') == 'reserve' and a.get('do') in ('server', 'restart'):
                if a['tunnel'] == 't3' and a['do'] == 'server':
                    tn['active'] = a['server']
                st = R('ov_provctl.start_pending_tier', st, a, t, cfg)
        return acts

    def test_audit149_unconfirmed_reserve_is_walked(self):
        """A1 (KNOWN-LIMITATIONS L-25 g): the reserve's server answers the ping but no site confirms it -> after UNCONF_WAIT s its next server;
        the LAN never moves onto an unconfirmed one"""
        f = {'reserve': {'ovpn_next': {'v2': False}}}
        first = ov_model._by_id(base()['tunnels'], 't3')['active']

        def world(t, srv, _a):
            pr = probes(t1=False, v1=False, v2=False)
            pr['t3'] = {'ok': True, 'ready': False if srv == first else 1.0}
            return pr
        acts = self.reserve_walk(world, f, 400)
        steps = [(t, a['server']) for t, a in acts if a.get('tier') == 'reserve' and a.get('do') == 'server']
        self.assertEqual(len(steps), 1, acts[-1])
        self.assertNotEqual(steps[0][1], first)
        self.assertTrue(200 + PC.UNCONF_WAIT <= steps[0][0] <= 200 + PC.UNCONF_WAIT + 5, steps)
        t, a = acts[-1]
        self.assertEqual((a['do'], a['tunnel'], a['why']), ('tier', 't3', 'walk'))
        self.assertLessEqual(t - steps[0][0], 5)
        # no server is ever confirmed: every one gets its turn, the LAN never moves
        def never(_t, _srv, _a):
            pr = probes(t1=False, v1=False, v2=False)
            pr['t3'] = {'ok': True, 'ready': False}
            return pr
        acts = self.reserve_walk(never, f, 330)
        self.assertEqual({a['server'] for _t, a in acts if a.get('tier') == 'reserve' and a.get('do') == 'server'}, {'p1', 'p2'})
        self.assertFalse([a for _t, a in acts if a.get('do') == 'tier'])

    def test_149r5_lost_pings_never_renew_the_wait(self):
        """Codex r5 #2: a reserve that loses one ping every 20 s is still walked after UNCONF_WAIT s"""
        def world(t, _srv, _a):
            pr = probes(t1=False, v1=False, v2=False)
            pr['t3'] = {'ok': t % 20 != 0, 'ready': False}
            return pr
        acts = self.reserve_walk(world, {'reserve': {'ovpn_next': {'v2': False}}}, 260)
        steps = [t for t, a in acts if a.get('tier') == 'reserve' and a.get('do') == 'server']
        self.assertTrue(steps and steps[0] <= 201 + PC.UNCONF_WAIT + 5, steps)

    def test_149r5_dormant_openvpn_of_the_reserve_gets_its_turn(self):
        """Codex r5 #1: one connection, the reserve's OpenVPN is not kept up (no executor, no probe): after its WireGuard servers failed it is
        started once per DORM_AGAIN s, the WireGuard down first"""
        def world(_t, _srv, _a):
            pr = probes(t1=False, v1=False, t3=False)
            pr.pop('v2')
            return pr
        acts = self.reserve_walk(world, {'reserve': {}}, 200 + 200)
        v2 = [(t, a) for t, a in acts if a.get('tunnel') == 'v2']
        self.assertEqual(len(v2), 1, v2)
        self.assertLessEqual(v2[0][0], 245)
        self.assertEqual((v2[0][1]['do'], v2[0][1].get('down')), ('server', ['t3']))
        # while the kept WireGuard member answers nothing of it is started
        acts = self.reserve_walk(lambda _t, _s, _a: {'t1': {'ok': False}, 'v1': {'ok': False}, 't3': {'ok': True, 'ready': 1.0}}, {'reserve': {}}, 210)
        self.assertEqual([(a['do'], a['tunnel']) for _t, a in acts][-1], ('tier', 't3'))

    def test_149r5_unconfirmed_spare_never_blocks_the_reserve(self):
        """Codex r5 #3 / #8: the main carrier is dead, its OpenVPN spare answers the ping but no site confirms it: after SPARE_WAIT s it counts
        as not answering and the reserve provider takes the LAN (before: «not exhausted» for ever)"""
        m, st, _pr, f = self.dead_world()
        st['fails'], st['walk_ep'] = {'t1': 3}, {'t1': 100}
        pr = probes(t1=False, t3=True)
        pr['v1'] = {'ok': True, 'ready': False}
        m, st, acts = run_until(m, st, 200, 300, pr, facts=f, stop=lambda a, s: a.get('do') == 'tier')
        t, a = acts[-1]
        self.assertEqual((a['do'], a.get('tunnel')), ('tier', 't3'))
        self.assertLessEqual(t, 200 + ov_ctl.SPARE_WAIT + 6)
        # a confirmed spare takes the LAN at once, as before
        m, st, _pr, f = self.dead_world()
        st['fails'], st['walk_ep'] = {'t1': 3}, {'t1': 100}
        pr['v1'] = {'ok': True, 'ready': 0.5}
        m, st, acts = run_until(m, st, 200, 205, pr, facts=f, stop=lambda a, s: a.get('do') == 'switch')
        self.assertEqual((acts[-1][1]['do'], acts[-1][1]['tunnel']), ('switch', 'v1'))

    def test_149r5_the_reserve_walks_inside_the_held_country(self):
        """Codex r5 #5 / #6: the pair holds «de»; the reserve stands on a foreign server that answers and has one server in «de» -> it goes
        there; a held OpenVPN host abroad never stops the walk; without a server in the country it waits (573) as before"""
        m = base()
        m['channels'][0]['hold'] = {'on': True, 'country': 'de'}
        ov_model._by_id(m['servers'], 'p2')['country'] = 'de'

        def world(_t, srv, _a):
            pr = probes(t1=False, v1=False)
            pr['t3'] = {'ok': True, 'ready': 1.0}
            pr['v2'] = {'ok': True, 'rtt': None, 'held': True}
            return pr
        acts = self.reserve_walk(world, {'reserve': {'ovpn_next': {'v2': False}}}, 260, m=m)
        steps = [(t, a['server']) for t, a in acts if a.get('tier') == 'reserve' and a.get('do') == 'server' and a.get('tunnel') == 't3']
        self.assertEqual(steps[0][1], 'p2', acts[:4])
        self.assertEqual((acts[-1][1]['do'], acts[-1][1]['tunnel']), ('tier', 't3'))

    def test_149r6_openvpn_is_judged_by_its_host(self):
        """Codex r6 #1 / #5: an OpenVPN reserve member on a host inside the held country may carry whatever its profile says; a new host starts its
        own wait"""
        m = base()
        e = ov_model._by_id(m['openvpn'], 'v2')
        e['country'] = 'us'
        e['servers'] = [{'host': '10.9.1.1', 'port': 1194, 'proto': 'udp', 'country': 'us'}, {'host': '10.9.1.2', 'port': 1194, 'proto': 'udp', 'country': 'de'}]
        m['channels'][0]['hold'] = {'on': True, 'country': 'de'}
        for host, want in (('10.9.1.1', None), ('10.9.1.2', 'v2')):
            _m, st, _pr, f = self.dead_world(t3=False)
            pr = probes(t1=False, v1=False, t3=False)
            pr['v2'] = {'ok': True, 'ready': 0.5}
            f = dict(f, ovpn_host={'v2': host}, reserve={'ovpn_next': {'v2': False}})
            st['prov'] = {'up': ['v2']}
            a, st = tick(m, st, pr, 200, CFG, None, f)
            self.assertEqual(a.get('tunnel') if a.get('do') == 'tier' else None, want, host)
        # Codex r7 #1: it answers from abroad and has a host inside the country (the daemon filters its list: countries) -> its executor rotates
        m['openvpn'] = [dict(x, countries=['de']) if x['id'] == 'v2' else x for x in m['openvpn']]
        _m, st, _pr, f = self.dead_world(t3=False)
        st['prov'] = {'up': ['v2']}
        pr['v2'] = {'ok': True, 'ready': 0.5}
        seen = []
        for t in range(200, 212):
            a, st = tick(m, st, pr, t, CFG, None, dict(f, ovpn_host={'v2': '10.9.1.1'}, reserve={'ovpn_next': {'v2': True}}))
            st = R('ov_provctl.clear_ev', st)
            seen.append((a.get('do'), a.get('tunnel')))
        self.assertIn(('server', 'v2'), seen)
        self.assertNotIn(('tier', 'v2'), seen)
        # Codex r8 #1: two connections, both answer abroad, only the OpenVPN has a host inside -> it still rotates
        m['channels'][0]['reserve'].update(sessions=2, keep=['t3', 'v2'])
        _m, st, _pr, f = self.dead_world()
        st['prov'] = {'up': ['t3', 'v2']}
        pr['t3'] = {'ok': True, 'ready': 0.5}
        seen = []
        for t in range(200, 212):
            a, st = tick(m, st, pr, t, CFG, None, dict(f, ovpn_host={'v2': '10.9.1.1'}, reserve={'ovpn_next': {'v2': True}}))
            st = R('ov_provctl.clear_ev', st)
            seen.append((a.get('do'), a.get('tunnel')))
        self.assertIn(('server', 'v2'), seen)
        self.assertFalse([x for x in seen if x[0] == 'tier'], seen)
        m = base()
        _m, st, _pr, f = self.dead_world(t3=False)
        pr = probes(t1=False, v1=False, t3=False)
        pr['v2'] = {'ok': True, 'ready': False}
        st['prov'] = {'up': ['v2']}
        a, st = tick(m, st, pr, 200, CFG, None, dict(f, ovpn_host={'v2': 'h1'}))
        self.assertEqual(st['prov']['unc'], {'v2': ['h1', 200]})
        a, st = tick(m, st, pr, 225, CFG, None, dict(f, ovpn_host={'v2': 'h2'}))
        self.assertEqual(st['prov']['unc'], {'v2': ['h2', 225]})

    def test_149r5_gl_only_after_all_dead_of_this_outage(self):
        """Codex r5 #7: «all dead» of an earlier outage never hands the LAN to GL in a later one"""
        cfg = dict(CFG, all_dead='gl', all_dead_gl_after=20)
        m, st, pr, f = self.dead_world(t3=False)
        f['reserve'] = {'ovpn_next': {'v2': False}}
        st['prov'] = {'rst': {'fails': {'t3': 3, 'v2': 3}, 'walk_ep': {'t3': 150, 'v2': 150}, 'failed_at': {'t3': {'p1': 151, 'p2': 161}}}}
        m, st, _acts = run_until(m, st, 200, 260, pr, cfg=cfg, facts=f, stop=lambda a, s: s['prov'].get('said566') is not None)
        self.assertIsNotNone(st['prov'].get('said566'))
        good = {'t1': {'ok': True, 'ready': 0.5}, 'v1': {'ok': False}, 't3': {'ok': False}, 'v2': {'ok': False}}
        m, st, _acts = run_until(m, st, 260, 270, good, cfg=cfg, facts=f)
        self.assertIsNone(st['prov'].get('said566'))

    def test_149r5_preferred_reserve_counts_its_own_steady_time(self):
        """Codex r5 #12: the steady time belongs to the member AND its server"""
        m = base()
        m['channels'][0]['reserve']['prefer'] = True
        pr = {'t1': {'ok': True, 'ready': 0.5}, 'v1': {'ok': False}, 't3': {'ok': True, 'ready': 0.5}, 'v2': {'ok': False}}
        st = {}
        for t in range(10, 100):
            a, st = tick(m, st, pr, t)
        self.assertEqual(st['prov']['pref_m'], 't3|p1')
        ov_model._by_id(m['tunnels'], 't3')['active'] = 'p2'
        a, st = tick(m, st, pr, 100)
        self.assertEqual((st['prov']['pref_m'], st['prov']['pref_ok']), ('t3|p2', 100))

    def test_149_reserve_with_two_servers_goes_to_the_next(self):
        """a13-149: the tunnel ov_prov makes for a reserve provider carries no EMPTY list of countries (= no server allowed): its dead server is
        followed by its next one; a model saved with the empty list (alpha13-111 .. -148) is read as «any country»"""
        m = base()
        m['tunnels'] = [t for t in m['tunnels'] if t['id'] != 't3']
        m['channels'][0].pop('reserve')
        m = R('ov_prov.attach_reserve', m, 'proton', 1)
        t3 = next(t for t in m['tunnels'] if set(t['servers']) == {'p1', 'p2'})
        self.assertNotIn('countries', t3)
        old = base()
        for t in old['tunnels']:
            if t['id'] == 't3':
                t['countries'] = []
        got = R('ov_model.any_country', old)
        self.assertEqual([t.get('countries') for t in got['tunnels']], [['de'], None])
        acts = self.reserve_walk(lambda _t, _s, _a: probes(t1=False, v1=False, v2=False, t3=False), {'reserve': {'ovpn_next': {'v2': False}}}, 215)
        self.assertEqual([(t, a['server']) for t, a in acts if a.get('tier') == 'reserve'][0], (202, 'p2'))

    def test_audit149_late_yes_and_wan_loss(self):
        """A1: a «yes» that comes while waiting is taken at once; the time of a WAN outage never counts"""
        f = {'reserve': {'ovpn_next': {'v2': False}}}

        def late(t, _srv, _a):
            pr = probes(t1=False, v1=False, v2=False)
            pr['t3'] = {'ok': True, 'ready': 0.5 if t >= 220 else False}
            return pr
        acts = self.reserve_walk(late, f, 300)
        self.assertEqual((acts[-1][0], acts[-1][1]['do']), (220, 'tier'))
        self.assertFalse([a for _t, a in acts if a.get('tier') == 'reserve' and a.get('do') == 'server'])
        m, st, pr, f0 = self.dead_world()
        pr['t3'] = {'ok': True, 'ready': False}
        a, st = tick(m, st, pr, 200, CFG, None, f0)
        self.assertEqual(st['prov']['unc'], {'t3': [ov_model._by_id(m['tunnels'], 't3')['active'], 200]})
        a, st = tick(m, st, pr, 210, CFG, False, f0)
        self.assertNotIn('unc', st['prov'])

    def test_audit149_unconfirmed_respects_the_held_country(self):
        """A1: «hold the country» still keeps the reserve out for as long as the owner's hold lasts - nothing is walked behind it"""
        m = base()
        m['channels'][0]['hold'] = {'on': True, 'country': 'de'}
        acts = self.reserve_walk(lambda t, _s, _a: probes(t1=False, v1=False, v2=False, t3=True), {'reserve': {'ovpn_next': {'v2': False}}}, 300, m=m)
        self.assertFalse([a for _t, a in acts if a.get('do') == 'tier' or a.get('tier') == 'reserve'])

    def test_audit149_held_openvpn_gets_its_login(self):
        """A2: the reserve's OpenVPN host answers without a session (held) and its WireGuard is dead -> the reserve is walked (its WireGuard's
        servers, then the login of v2), never an endless wait «unconfirmed»"""
        login = []

        def world(t, _srv, a):
            if a.get('tunnel') == 'v2' and a.get('do') == 'server':
                login.append(t)
            pr = probes(t1=False, v1=False, t3=False)
            pr['v2'] = {'ok': True, 'rtt': None, 'held': True} if not login else {'ok': False, 'skip': True} if t < login[0] + 6 \
                else {'ok': True, 'ready': 0.5}
            return pr
        acts = self.reserve_walk(world, {}, 260)
        self.assertEqual(len(login), 1, acts[-1])  # one login, never a second one beside it
        self.assertLessEqual(login[0], 230)  # after the other server of its WireGuard was tried
        t, a = acts[-1]
        self.assertEqual((a['do'], a['tunnel']), ('tier', 'v2'))  # the LAN only once the session answers with a fresh «yes»
        self.assertGreaterEqual(t, login[0] + 6)

    def test_keep_dead_walks_the_reserve_with_break_before_make(self):
        m, st, pr, f = self.dead_world(t3=False)
        st['prov'] = {'rst': {'fails': {'t3': 3, 'v2': 3}, 'walk_ep': {'t3': 150, 'v2': 150}, 'failed_at': {'t3': {'p1': 151, 'p2': 161}}}}
        seen = []
        for t in range(200, 210):
            a, st = tick(m, st, pr, t, CFG, None, f)
            seen.append(a)
            if a.get('do') in ('server', 'restart') and a.get('tunnel') == 'v2':
                break
            st = R('ov_provctl.clear_ev', st)
        a = seen[-1]
        self.assertEqual((a['tunnel'], a['tier'], a.get('down')), ('v2', 'reserve', ['t3']))
        self.assertIn(C('OWN-PROVIDER-SESSION-SWAP'), [e['code'] for e in PC.ev_of(st)])
        self.assertEqual((st['prov']['up'], st['prov']['swap']), (['v2'], True))

    def test_bridge_after_180_s(self):
        cfg = dict(CFG, bridge='on', provider_bridge=1, provider_bridge_silent=0)  # a13-146: the timer alone (the silent rule has its own test)
        m = base()
        st = {}
        # the main one dark, its walk not over (ovpn_next True all the time): the reserve carries as a bridge only after 180 s
        f = {'ovpn_next': {'v1': True}, 'reserve': {}}
        m, st, acts = run_until(m, st, 10, 400, probes(t1=False, v1=False, t3=True), cfg=cfg, facts=f,
                                stop=lambda a, s: a.get('do') == 'tier')
        t, a = acts[-1]
        self.assertEqual((a.get('do'), a.get('code')), ('tier', C('OWN-PROVIDER-BRIDGE')))
        self.assertGreaterEqual(a['seconds'], 180)
        # with the provider bridge off: no move at all
        m2, st2, acts2 = run_until(base(), {}, 10, 400, probes(t1=False, v1=False, t3=True), cfg=dict(cfg, provider_bridge=0), facts=f)
        self.assertFalse(any(x[1].get('do') == 'tier' for x in acts2))

    def test_bridge_at_once_when_silent_146(self):
        # a13-146 (owner 20.12 «мост сразу при молчании»): 2 servers of the main provider failed within the outage -> the bridge at once
        cfg = dict(CFG, bridge='on', provider_bridge=1)
        f = {'ovpn_next': {'v1': True}, 'reserve': {}}

        def walked(t, m, st):  # the executor's side: every 15 s one more server of t1 failed silent (failed_at + a13-148 mute)
            st.setdefault('failed_at', {}).setdefault('t1', {})['w%d' % (t // 15)] = t
            st.setdefault('mute', {}).setdefault('t1', {})['w%d' % (t // 15)] = t
            return probes(t1=False, v1=False, t3=True)
        m, st, acts = run_until(base(), {}, 10, 400, walked, cfg=cfg, facts=f, stop=lambda a, s: a.get('do') == 'tier')
        t, a = acts[-1]
        self.assertEqual((a.get('do'), a.get('code'), a.get('why')), ('tier', C('OWN-PROVIDER-BRIDGE'), 'silent'))
        self.assertLess(a['seconds'], 180)
        self.assertGreaterEqual(a['silent'], PC.SILENT_N)
        self.assertEqual(PC.SILENT_N, 1)  # a13-149 (owner 21.12 after matrix 148): ONE silent server of this outage is enough (148: 2)

        # a13-149 (Codex 149 r1 A3): exactly ONE silent server (the carrier's own death without a handshake, nothing injected) bridges at once
        def one(t, m, st):
            return probes(t1=False, v1=False, t3=True)
        _m1, _s1, acts1 = run_until(base(), {}, 10, 400, one, cfg=cfg, facts=f, stop=lambda a, s: a.get('do') == 'tier')
        self.assertEqual((acts1[-1][1].get('why'), acts1[-1][1].get('silent'), acts1[-1][1].get('seconds')), ('silent', 1, 0))
        # the setting off: only the timer (>= 180 s), why=bridge, no silent field
        m2, st2, acts2 = run_until(base(), {}, 10, 400, walked, cfg=dict(cfg, provider_bridge_silent=0), facts=f,
                                   stop=lambda a, s: a.get('do') == 'tier')
        a2 = acts2[-1][1]
        self.assertEqual((a2.get('do'), a2.get('why')), ('tier', 'bridge'))
        self.assertGreaterEqual(a2['seconds'], 180)
        self.assertNotIn('silent', a2)
        # Codex 146 r1 M2: the way back from the bridge arms the flap guard (ret.back) like the steady return
        def back(t, m, st):
            return probes(t1=True, v1=False, t3=True)
        m4, st4, acts4 = run_until(m, R('ov_provctl.clear_ev', st), t + 1, t + 400, back, cfg=cfg, facts=f,
                                   stop=lambda a, s: a.get('do') == 'tier')
        self.assertEqual((acts4[-1][1].get('code'), acts4[-1][1].get('why')), (C('OWN-PROVIDER-RETURN'), 'bridge'))
        self.assertEqual(st4['prov']['ret'].get('back'), acts4[-1][0])
        self.assertTrue(st4['prov'].get('lit'))  # the outage ended: its failures never count for the next one
        # the bridge itself off: the silent rule never moves either
        m3, st3, acts3 = run_until(base(), {}, 10, 400, walked, cfg=dict(cfg, bridge='off'), facts=f)
        self.assertFalse(any(x[1].get('why') == 'silent' for x in acts3))
        # a13-148 (Codex 147 r1 #4): failures that are no silence (slow, cookie, a quality signal: failed_at only) never bridge early
        def slow(t, m, st):  # a13-149: the carrier dies with a FRESH handshake (tx-no-rx) - its own death is no silence either
            st.setdefault('failed_at', {}).setdefault('t1', {})['w%d' % (t // 15)] = t
            return dict(probes(v1=False, t3=True), t1={'ok': False, 'hs_age': 5})
        m5, st5, acts5 = run_until(base(), {}, 10, 400, slow, cfg=cfg, facts=f, stop=lambda a, s: a.get('do') == 'tier')
        self.assertEqual(acts5[-1][1].get('why'), 'bridge')
        self.assertGreaterEqual(acts5[-1][1]['seconds'], 180)

    def hs_only(self, now, end, good=None, wan=None, cfg=None):
        """The main provider's servers shake hands (the change of server succeeds: ov_ctl.after(ok) starts its misses at 0) but no data
        passes (the ping still answers for 15 s, no site opens - the matrix had ~36 s per server); from tick `good` on the carrier answers
        with a fresh site «yes». -> (st, [(t, act)])"""
        cfg = dict(CFG, bridge='on', provider_bridge=1, **(cfg or {}))
        f = {'ovpn_next': {'v1': True}, 'reserve': {}}
        m, st, acts, took = H.model_two(8, 2, 2, 1), {}, [], now - 15
        for t in range(now, end):
            w = wan(t) if wan else None
            ok = good is not None and t >= good
            pr = {'t1': {'ok': ok or t - took < 15, 'ready': 1.0 if ok else False, 'hs_age': t - took}, 'v1': {'ok': False, 'ready': False},
                  't3': {'ok': True, 'ready': 2.0}, 'v2': {'ok': False, 'ready': False}}
            a, st = tick(m, st, pr, t, cfg, w, f)
            acts.append((t, a))
            if a.get('do') == 'tier':
                break
            st = R('ov_provctl.clear_ev', st)
            if a.get('do') == 'server' and a.get('tunnel') == 't1':
                pv = st.get('prov')
                st = R('ov_ctl.after', st, a, True, t, cfg, R('ov_provctl.primary_view', m, None))
                st['prov'] = pv
                self.assertEqual(st['fails']['t1'], 0)
                m, took = R('ov_model.apply_server', m, 't1', a['server']), t
        return st, acts

    def test_a_handshake_without_data_never_ends_the_outage_149(self):
        # self-audit 22.12 A1 (matrix 148 pair_inside_blackhole: 142-149 s, 562 said seconds=30): every server of the main provider answers
        # the handshake and passes nothing - the outage clock runs on over the server changes, the bridge comes after provider_bridge_after s
        _st, acts = self.hs_only(10, 400)
        t, a = acts[-1]
        self.assertGreater(len([x for _t, x in acts if x.get('do') == 'server']), 5)  # the servers were changed meanwhile
        self.assertEqual((a.get('do'), a.get('code'), a.get('why')), ('tier', C('OWN-PROVIDER-BRIDGE'), 'bridge'))
        t0 = 10 + CFG['fails_needed'] - 1  # the first dead verdict
        self.assertEqual(a['seconds'], t - t0)  # the true length of the outage
        self.assertGreaterEqual(a['seconds'], 180)
        self.assertLess(a['seconds'], 180 + 20)  # at the first dead verdict after it (the old code: more than 300 s)

    def test_a_good_server_ends_the_outage_149(self):
        # an ordinary short change to a server that passes data: no bridge, the clock and the marks of the outage are closed
        st, acts = self.hs_only(10, 400, good=20)
        self.assertFalse([x for _t, x in acts if x.get('do') == 'tier'])
        self.assertNotIn('dark', st['prov'])
        self.assertEqual(st['prov'].get('lit'), 20)

    def test_the_wan_outage_is_no_provider_outage_149(self):
        # the WAN goes 5 s after the death and is away for 200 s: its time never counts for the bridge (the clock starts anew)
        st, acts = self.hs_only(10, 300, wan=lambda t: False if 17 <= t < 217 else True, cfg={'provider_bridge_silent': 0})
        self.assertFalse([x for _t, x in acts if x.get('do') == 'tier'])
        self.assertGreaterEqual(st['prov']['dark'], 217)

    def test_a_delayed_flap_survives_a_handshake_149(self):
        # the return flapped while the reserve waited for its retry (ret.flap): a handshake without data keeps it (564, never 562 later)
        for ready, kept in ((False, True), (3.0, False)):
            st = {'fails': {'t1': 0, 'v1': 3}, 'prov': {'on': 'primary', 'dark': 90, 'ret': {'after': 240, 'flap': 95}}}
            pr = {'t1': {'ok': True, 'passive': True, 'ready': ready} if ready is False else {'ok': True, 'ready': ready},
                  'v1': {'ok': False, 'ready': False}, 't3': {'ok': True, 'ready': 2.0}, 'v2': {'ok': False, 'ready': False}}
            _a, st2 = tick(base(), st, pr, 100, dict(CFG, bridge='on', provider_bridge=1), None, {'ovpn_next': {'v1': True}, 'reserve': {}})
            self.assertEqual((st2['prov'].get('dark'), st2['prov']['ret'].get('flap')), (90, 95) if kept else (None, None))

    def test_failed_move_keeps_the_outage_evidence_148(self):
        # a13-148 (Codex 147 r1 #2): the silent bridge's move did not commit (the model stays on the main provider): the rollback is no
        # recovery - lit is not stamped, the silent marks still count and the bridge is tried again on the next ticks
        cfg = dict(CFG, bridge='on', provider_bridge=1)
        f = {'ovpn_next': {'v1': True}, 'reserve': {}}

        def walked(t, m, st):
            st.setdefault('failed_at', {}).setdefault('t1', {})['w%d' % (t // 15)] = t
            st.setdefault('mute', {}).setdefault('t1', {})['w%d' % (t // 15)] = t
            return probes(t1=False, v1=False, t3=True)
        m, st, acts = run_until(base(), {}, 10, 400, walked, cfg=cfg, facts=f, stop=lambda a, s: a.get('do') == 'tier')
        t, a = acts[-1]
        self.assertEqual(a.get('why'), 'silent')
        lit0 = st['prov'].get('lit')
        st = R('ov_provctl.clear_ev', st)
        a2, st2 = tick(base(), st, walked(t + 1, None, st), t + 1, cfg, None, f)  # the model unchanged = the move rolled back
        self.assertEqual(st2['prov'].get('lit'), lit0)
        self.assertNotIn('back', st2['prov'].get('ret') or {})
        # Codex 148 r1 #2: the outage start of before the move comes back (the bridge timer is not reset) and the next bridge waits
        # BRIDGE_RETRY s while the main walk goes on - never the same failing move on every tick
        self.assertEqual(st2['prov'].get('dark'), t - a['seconds'])
        self.assertEqual(st2['prov'].get('bfail'), {a['tunnel']: t + 1})  # Codex 148 r3 #1: per member
        self.assertNotEqual(a2.get('do'), 'tier')
        _m3, _s3, acts3 = run_until(base(), R('ov_provctl.clear_ev', st2), t + 2, t + 120, walked, cfg=cfg, facts=f,
                                    stop=lambda a, s: a.get('do') == 'tier')
        t3, a3 = acts3[-1]
        self.assertEqual((a3.get('do'), a3.get('why')), ('tier', 'silent'))  # tried again after BRIDGE_RETRY (147: never - lit stamped)
        self.assertGreaterEqual(t3 - (t + 1), PC.BRIDGE_RETRY)
        self.assertEqual(a3['seconds'], t3 - (t - a['seconds']))  # counted from the original outage start
        # the move committed: the kept outage start and the retry pace go
        m4 = R('ov_model.switch_tier', base(), 'c1', a3['tunnel'])[0]
        _a4, st4 = tick(m4, R('ov_provctl.clear_ev', _s3), walked(t3 + 1, None, _s3), t3 + 1, cfg, None, f)
        self.assertNotIn('dark0', st4['prov'])
        self.assertNotIn('bfail', st4['prov'])

    def test_answering_reserve_holds_gl_on_every_path_148(self):
        # Codex 148 r4 #1 / #2 (python reference; the Lua twin pinned by source): a gl-restore of the main tier (an elapsed G16
        # deadline, said566 kept) never escapes while (a) a rolled-back reserve that answers waits for its retry - outside G11 too -
        # or (b) the reserve carries and answers in the bridge / manual mode
        cfg = dict(CFG, bridge='on', provider_bridge=1)
        f = {'ovpn_next': {'v1': True}, 'reserve': {}}

        def walked(t, m, st):
            st.setdefault('failed_at', {}).setdefault('t1', {})['w%d' % (t // 15)] = t
            st.setdefault('mute', {}).setdefault('t1', {})['w%d' % (t // 15)] = t
            return probes(t1=False, v1=False, t3=True)

        def go(model, st, t0, t1, stop):
            for t in range(t0, t1):
                a, st = PC.decide_providers(model, st, walked(t, model, st), t, cfg, None, f)
                if stop(a):
                    return t, a, st
            raise AssertionError('no stop')
        t, a, st = go(base(), {}, 10, 400, lambda a: a.get('do') == 'tier')
        _a, st2 = PC.decide_providers(base(), PC.clear_ev(st), walked(t + 1, None, st), t + 1, cfg, None, f)  # rolled back
        self.assertEqual(st2['prov'].get('bfail'), {a['tunnel']: t + 1})
        real = PC.ov_ctl.decide
        try:
            PC.ov_ctl.decide = lambda *x, **k: ({'do': 'gl-restore', 'code': C('OWN-GL-RESTORE'), 'channel': 'c1'}, copy.deepcopy(x[1]))
            s3 = copy.deepcopy(st2)
            s3['prov']['said566'] = s3['prov'].get('ep') or 1
            a3, _s = PC.decide_providers(base(), s3, walked(t + 2, None, s3), t + 2, cfg, None, f)
            self.assertNotEqual(a3.get('do'), 'gl-restore')
            # (b) the bridge committed onto the answering reserve
            m4 = ov_model.switch_tier(base(), 'c1', a['tunnel'])[0]
            PC.ov_ctl.decide = real
            _a4, s4 = PC.decide_providers(m4, PC.clear_ev(st), walked(t + 1, None, st), t + 1, cfg, None, f)
            self.assertEqual((s4['prov'].get('on'), s4['prov'].get('mode')), ('reserve', 'bridge'))
            PC.ov_ctl.decide = lambda *x, **k: ({'do': 'gl-restore', 'code': C('OWN-GL-RESTORE'), 'channel': 'c1'}, copy.deepcopy(x[1]))
            for mode in ('bridge', 'manual'):
                s5 = copy.deepcopy(s4)
                s5['prov']['said566'] = 1
                if mode == 'manual':
                    s5['prov']['manual'] = True
                a5, _s = PC.decide_providers(m4, s5, walked(t + 2, None, s5), t + 2, cfg, None, f)
                self.assertNotEqual(a5.get('do'), 'gl-restore', mode)
        finally:
            PC.ov_ctl.decide = real
        lua = (PKG / 'lua' / 'ov_provctl.lua').read_text(encoding='utf-8')
        self.assertIn("if act['do']=='gl-restore' and dark then  -- a13-148 (Codex 148 r4 #1)", lua)
        self.assertIn("prov.rdown=nil\n  if act['do']=='gl-restore' then act={['do']='none'", lua)

    def test_spare_silence_before_the_outage_never_bridges_149(self):
        # Codex 149 r1 A1: a spare member (v1) failed silent while the carrier t1 still answered - no evidence of the outage that
        # starts later; only the carrier's own death (or a server walked in this outage) may bridge at once
        s = {'failed_at': {'v1': {'h1': 12}, 't1': {'s1': 15}}, 'mute': {'v1': {'h1': 12}}}  # t1 died (tx-no-rx: no mute) on its verdict 15
        c = {'members': ['t1', 'v1'], 'active': 't1'}
        self.assertEqual(R('ov_provctl._silent', s, c, 17), 0)
        s1 = {'failed_at': {'v1': {'h1': 16}, 't1': {'s1': 15}}, 'mute': {'v1': {'h1': 16}}}
        self.assertEqual(R('ov_provctl._silent', s1, c, 17), 1)  # walked after the carrier's death, before the dark stamp: counts
        self.assertEqual(R('ov_provctl._silent', s, dict(c, active='v1'), 17), 1)  # the carrier's own (one tick before the verdict) counts
        s2 = {'failed_at': {'v1': {'h1': 17}}, 'mute': {'v1': {'h1': 17}}}
        self.assertEqual(R('ov_provctl._silent', s2, c, 17), 1)  # the spare silent on / after the verdict tick counts
        f = {'ovpn_silent': {'v1': [12, 2]}}
        self.assertEqual(R('ov_provctl._silent', {'walk_ep': {'v1': 12}}, c, 17, None, f, ['v1']), 0)  # its episode opened before
        self.assertEqual(R('ov_provctl._silent', {'walk_ep': {'v1': 12}}, dict(c, active='v1'), 17, None, f, ['v1']), 2)

    def test_a_stale_reserve_miss_never_blocks_the_bridge_149(self):
        # Codex 149 r1 A2: one old counted miss of the reserve member (its tier state is not ticked while the main walk acts) - its current
        # fresh active answer is taken by an automatic move; without now (no automatic move) the old rule stays
        m = base()
        c = ov_model._by_id(m['channels'], 'c1')
        r = {'members': ['t3']}
        fresh = {'t3': {'ok': True, 'ready': 3}}
        rst = {'fails': {'t3': 1}}
        self.assertEqual(R('ov_provctl._reserve_live', m, c, r, {}, fresh, rst, {}, 100), 't3')  # automatic: the fresh answer wins
        self.assertIsNone(R('ov_provctl._reserve_live', m, c, r, {}, fresh, rst, {}))  # no `now`: the old rule (no counted miss)
        self.assertIsNone(R('ov_provctl._reserve_live', m, c, r, {}, {'t3': {'ok': True, 'ready': False}}, rst, {}, 100))  # no fresh answer
        self.assertIsNone(R('ov_provctl._reserve_live', m, c, r, {}, fresh, dict(rst, pending={'t3': 1}), {}, 100))  # pending: never

    def test_codex149_r2_reserve_misses_and_lane_pending_149(self):
        # A1/A2: the move onto a reserve member is taken on its fresh answer - its old counted misses go (python; the Lua twin by source)
        m = base()
        c = ov_model._by_id(m['channels'], 'c1')
        prov = {'rst': {'fails': {'t3': 2, 't5': 1}}}
        PC._go_reserve(c, prov, 't3', 100, 'bridge', 't1', 'silent', 'OWN-PROVIDER-BRIDGE', {'ev': []})
        self.assertEqual(prov['rst']['fails'], {'t3': 0, 't5': 1})
        lua = (PKG / 'lua' / 'ov_provctl.lua').read_text(encoding='utf-8')
        self.assertIn("prov.rst.fails[tid]~=nil then prov.rst.fails[tid]=0 end", lua)
        # B1: a pending reserve member never takes a lane (both twins by source)
        py = (PKG / 'py' / 'ov_provctl.py').read_text(encoding='utf-8')
        self.assertIn("if m in (rst.get('pending') or {}) or not (_ok_now(probes, rst, m) or _ok_now(probes, s, m))", py)
        self.assertIn("if (rst.pending or {})[m]==nil and (ok_now(probes,rst,m) or ok_now(probes,s,m))", lua)
        # B2: malformed OpenVPN evidence counts in neither twin
        cc = {'members': ['t1', 'v1'], 'active': 'v1'}
        self.assertEqual(R('ov_provctl._silent', {'walk_ep': {'v1': 12}}, cc, 17, None, {'ovpn_silent': {'v1': [12, 1, 9]}}, ['v1']), 0)

    def test_codex149_r3_golden_audit_149(self):
        # a13-149 r3 (Opus golden audit B4): an OLDER failure of the carrier never moves the outage's start back - a spare member
        # silent at 90 while the carrier's server w1 still answered (dead at 100) is no evidence
        c = {'members': ['t1', 'v1'], 'active': 't1'}
        s = {'failed_at': {'t1': {'w2': 86, 'w1': 100}, 'v1': {'h1': 90}}, 'mute': {'v1': {'h1': 90}}}
        self.assertEqual(R('ov_provctl._silent', s, c, 100), 0)
        # B3 (Codex #10): a held OpenVPN member (no session, no `ready`) is never a tier target nor an answering reserve
        held = {'t3': {'ok': True, 'held': True}}
        self.assertFalse(R('ov_provctl._tier_ok', held, {}, 't3'))
        self.assertFalse(R('ov_provctl._rans', held, {}, 't3'))
        fresh = {'t3': {'ok': True, 'ready': 3}}
        self.assertTrue(R('ov_provctl._rans', fresh, {'fails': {'t3': 2}}, 't3'))  # an old miss does not count
        self.assertFalse(R('ov_provctl._rans', fresh, {'pending': {'t3': 1}}, 't3'))
        self.assertFalse(R('ov_provctl._rans', {'t3': {'ok': True, 'ready': False}}, {}, 't3'))
        m = base()
        cc = ov_model._by_id(m['channels'], 'c1')
        self.assertIsNone(R('ov_provctl._reserve_live', m, cc, {'members': ['t3']}, {}, held, {}, {}, 100))
        # A2 (Codex #4): a return flap whose reserve answers one tick later moves as 564, never 560 why=walk before exhaustion
        f = {'ovpn_next': {'v1': True}, 'reserve': {}}
        st = {'fails': {'t1': 3, 'v1': 3}, 'walk_ep': {'t1': 1000, 'v1': 1000}, 'failed_at': {'t1': {'w1': 1001}},
              'prov': {'on': 'primary', 'ret': {'after': 120, 'back': 990}, 'since': 990}}
        p1 = {'t1': {'ok': False}, 'v1': {'ok': False}, 't3': {'ok': True, 'ready': False}, 'v2': {'ok': False}}
        a1, s1 = tick(m, st, p1, 1002, None, None, f)
        self.assertEqual(s1['prov']['ret'].get('flap'), 1002)
        p2 = dict(p1, t3={'ok': True, 'ready': 4.0})
        a2, _s2 = tick(m, R('ov_provctl.clear_ev', s1), p2, 1003, None, None, f)
        self.assertEqual((a2.get('do'), a2.get('code'), a2.get('why')), ('tier', C('OWN-PROVIDER-RETURN-FLAP'), 'flap'))
        # #11: no silent / timed bridge while the WAN is down, the tick late or in a clock-jump window; a13-152 (audit LA-1): a cold WAN no longer (python; Lua by source)
        py = (PKG / 'py' / 'ov_provctl.py').read_text(encoding='utf-8')
        lua = (PKG / 'lua' / 'ov_provctl.lua').read_text(encoding='utf-8')
        self.assertIn("all(_dead(s, m, need) for m in c.get('members') or []) and _auto_ok(dict(s, wan_up=None), fp, now, ccfg):", py)
        self.assertIn("num(prov.dark) and auto_ok(s,fp,now,ccfg,true) then", lua)
        # A1 (Codex #6): a reserve that answers now holds the GL hand-over (both twins by source; behaviour in the agent's s05b)
        self.assertIn("act.get('do') == 'gl-restore' and dark and any(_rans(rp, rst, m) and _hold_ok(model, s, c, m) for m in r['members'])", py)
        self.assertIn("for _,m in ipairs(r.members) do if rans(rp,rst,m) and hold_ok(model,s,c,m) then return M._hold_act(act,c),s end end", lua)

    def test_codex149_r4_country_blocked_reserve_never_holds_gl_149(self):
        # Codex 149 r3 A: a reserve member that answers but the held country forbids never holds the GL hand-over (else the LAN
        # waits forever); an allowed one does
        m = base()
        c = ov_model._by_id(m['channels'], 'c1')
        t3 = ov_model._by_id(m['tunnels'], 't3')
        here = (ov_model._by_id(m['servers'], t3['active']) or {}).get('country') or 'us'
        st = {'fails': {'t1': 3, 'v1': 3}, 'walk_ep': {'t1': 100, 'v1': 100}, 'failed_at': {'t1': {'w1': 101}},
              'prov': {'on': 'primary', 'dark': 150, 'said566': 100, 'ep': 100, 'said': 100}}
        pr = {'t1': {'ok': False}, 'v1': {'ok': False}, 't3': {'ok': True, 'ready': 5.0}, 'v2': {'ok': False}}
        f = {'ovpn_next': {'v1': True}, 'reserve': {}}
        real = PC.ov_ctl.decide
        try:
            PC.ov_ctl.decide = lambda *x, **k: ({'do': 'gl-restore', 'code': C('OWN-GL-RESTORE'), 'channel': 'c1'}, copy.deepcopy(x[1]))
            for country, want_gl in (('jp' if here != 'jp' else 'br', True), (here, False)):
                mm = copy.deepcopy(m)
                ov_model._by_id(mm['channels'], 'c1')['hold'] = {'on': True, 'country': country}
                st2 = copy.deepcopy(st)
                st2['prov']['bfail'] = {'t3': 195}  # its move rolled back: not selectable for BRIDGE_RETRY s
                a, _s = PC.decide_providers(mm, st2, pr, 200, CFG, None, f)
                self.assertEqual(a.get('do') == 'gl-restore', want_gl, (country, a))
        finally:
            PC.ov_ctl.decide = real
        self.assertTrue(c is not None)

    def test_codex149_r4_flap_wins_over_exhaustion_149(self):
        # Codex 149 r4 #2: the delayed return flap stays 564 even when the main walk became exhausted before the reserve answered
        m = base()
        f = {'ovpn_next': {'v1': False}, 'reserve': {}}
        st = {'fails': {'t1': 3, 'v1': 3}, 'walk_ep': {'t1': 1000, 'v1': 1000},
              'failed_at': {'t1': {'w1': 1001, 'w2': 1002, 'w3': 1003}},
              'prov': {'on': 'primary', 'ret': {'after': 240, 'flap': 1004}, 'since': 990, 'dark': 1001}}
        self.assertTrue(PC.exhausted(PC.primary_view(m, 't1'), st, f, 1010, CFG)[0])
        pr = {'t1': {'ok': False}, 'v1': {'ok': False}, 't3': {'ok': True, 'ready': 4.0}, 'v2': {'ok': False}}
        a, _s = tick(m, st, pr, 1010, None, None, f)
        self.assertEqual((a.get('do'), a.get('code'), a.get('why')), ('tier', C('OWN-PROVIDER-RETURN-FLAP'), 'flap'))

    def test_562_says_silent_146(self):
        # Codex 146 r1 L1: the tier act's «silent» reaches the journal line of both twins (the field whitelist of the tier move)
        py = (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        lua = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        self.assertIn("'seconds', 'seconds_on_reserve', 'stable_s', 'after', 'silent') if act.get(k) is not None]", py)
        self.assertIn("'seconds','seconds_on_reserve','stable_s','after','silent'}) do", lua)

    def test_silent_count_146(self):
        c = {'members': ['t1', 'v1'], 'active': 't1'}  # a13-149: t1 carries (its death may precede the verdict)
        fa = {'t1': {'w1': 100, 'w2': 120, 'w3': 84}, 'v1': {'h1': 130, 'w1': 131}, 't3': {'r1': 140}}
        s = {'failed_at': fa, 'mute': copy.deepcopy(fa)}  # a13-148: every failure here was silent (mute)
        self.assertEqual(R('ov_provctl._silent', s, c, 100), 3)  # w1 w2 h1 (w1 of v1 again: distinct); w3 at 84 < 100-15 out; t3 not a member
        self.assertEqual(R('ov_provctl._silent', s, c, 99), 4)  # w3 at 84 = 99-15 in
        self.assertEqual(R('ov_provctl._silent', s, c, 116), 3)  # w2 120, h1 130, w1 131 (v1); t1's w1 at 100 < 101 out
        self.assertEqual(R('ov_provctl._silent', s, c, 200), 0)
        self.assertEqual(R('ov_provctl._silent', {}, c, 100), 0)
        self.assertEqual(R('ov_provctl._silent', {'failed_at': {'t1': {'w1': True, 'w2': 'x', '': 120}}}, c, 100), 0)
        self.assertEqual(R('ov_provctl._silent', {'failed_at': 'bad'}, c, 100), 0)
        self.assertEqual(R('ov_provctl._silent', {'failed_at': {'t1': [1, 2]}}, {'members': ['t1'], 'active': 't1'}, 100), 0)
        # a13-148 (Codex 147 r1 #4): failed_at without a mute mark (slow / cookie / quality / suspect) is no silence; a mute mark of a
        # server failed_at no longer holds (it answered since) neither
        self.assertEqual(R('ov_provctl._silent', {'failed_at': fa}, c, 100), 0)
        self.assertEqual(R('ov_provctl._silent', {'failed_at': fa, 'mute': {'t1': {'w1': 100}}}, c, 100), 1)
        self.assertEqual(R('ov_provctl._silent', {'failed_at': {'t1': {'w2': 120}}, 'mute': {'t1': {'w1': 100, 'w2': 120}}}, c, 100), 1)
        self.assertEqual(R('ov_provctl._silent', {'failed_at': fa, 'mute': 'bad'}, c, 100), 0)
        # Codex 148 r1 #4: the server answered (mute went with failed_at) or failed later for another reason (a cookie: failed_at 130 is
        # not the silent failure of 100) - the old silence never comes back
        self.assertEqual(R('ov_provctl._silent', {'failed_at': {'t1': {'w1': 130}}, 'mute': {'t1': {'w1': 100}}}, c, 100), 0)
        # Codex 146 r1 M1: w1 failed at 100, the carrier answered again at 104 (lit), w2 failed at 112 = a NEW outage with ONE failure
        s2 = {'failed_at': {'t1': {'w1': 100, 'w2': 112}}, 'mute': {'t1': {'w1': 100, 'w2': 112}}}
        self.assertEqual(R('ov_provctl._silent', s2, {'members': ['t1'], 'active': 't1'}, 112), 2)
        self.assertEqual(R('ov_provctl._silent', s2, {'members': ['t1'], 'active': 't1'}, 112, 104), 1)
        self.assertEqual(R('ov_provctl._silent', s2, {'members': ['t1'], 'active': 't1'}, 112, 50), 2)  # an older lit never widens the window
        # Codex 146 r1 H1 + a13-148 (Codex 147 r1 #1 / #4): the OpenVPN hosts whose login failed by the network in the member's CURRENT
        # episode (ovpn_silent [episode, n] with the episode == walk_ep, opened within this outage) count (one WG server + 2 hosts = 3)
        s3 = {'failed_at': {'t1': {'w1': 110}}, 'mute': {'t1': {'w1': 110}}, 'walk_ep': {'v1': 111}}
        f3 = {'ovpn_silent': {'v1': [111, 2]}}
        self.assertEqual(R('ov_provctl._silent', s3, c, 112, None, f3, ['v1']), 3)
        self.assertEqual(R('ov_provctl._silent', s3, c, 112, None, f3, []), 1)  # not an OpenVPN member: its count is not taken
        self.assertEqual(R('ov_provctl._silent', dict(s3, walk_ep={'v1': 90}), c, 112, None, {'ovpn_silent': {'v1': [90, 2]}}, ['v1']), 1)
        # the tick a NEW episode opens (walk_ep 111) still sees the executor's PREVIOUS episode (90): never counted (Codex 147 r1 #1)
        self.assertEqual(R('ov_provctl._silent', s3, c, 112, None, {'ovpn_silent': {'v1': [90, 2]}}, ['v1']), 1)
        self.assertEqual(R('ov_provctl._silent', s3, c, 112, None, {'ovpn_tried': {'v1': 2}}, ['v1']), 1)  # all attempts: not silence
        self.assertEqual(R('ov_provctl._silent', s3, c, 112, None, {'ovpn_silent': {'v1': [111, True]}}, ['v1']), 1)

    def test_owner_off_releases_and_hold_and_manual(self):
        m, st, pr, f = self.dead_world()
        a, st = tick(m, st, pr, 200, CFG, None, f)
        m = R('ov_model.switch_tier', m, 'c1', 't3')[0]
        a, st2 = tick(m, R('ov_provctl.clear_ev', st), pr, 201, dict(CFG, provider_failover=0), None, f)
        self.assertEqual((a['do'], a['code'], a['tunnel'], a.get('down')), ('tier', C('OWN-PROVIDER-FAILOVER-OFF'), 't1', ['t3']))
        # «hold the country» de while the reserve (us) carries -> released at once (573)
        m2 = copy.deepcopy(m)
        m2['channels'][0]['hold'] = {'on': True, 'country': 'de'}
        a, st3 = tick(m2, R('ov_provctl.clear_ev', st), pr, 201, CFG, None, f)
        self.assertEqual((a['do'], a['tier'], a['why']), ('tier', 'primary', 'hold'))
        # the hold before the move: no reserve, 573 once
        m3, s3, pr3, f3 = self.dead_world()
        m3['channels'][0]['hold'] = {'on': True, 'country': 'de'}
        a, s3 = tick(m3, s3, pr3, 200, CFG, None, f3)
        self.assertNotEqual(a.get('do'), 'tier')
        self.assertIn(C('OWN-PROVIDER-RESERVE-HOLD'), [e['code'] for e in PC.ev_of(s3)])
        self.assertEqual([e.get('why') for e in PC.ev_of(s3) if e['code'] == C('OWN-PROVIDER-RESERVE-HOLD')], ['hold'])
        # a13-142 F2 (MT3000 18.12 19:12:58): no hold, the reserve answers but has no fresh site «yes» -> 573 says why=unconfirmed
        m5, s5, pr5, f5 = self.dead_world()
        pr5['t3'] = {'ok': True, 'ready': False}
        a, s5 = tick(m5, s5, pr5, 200, CFG, None, f5)
        self.assertNotEqual(a.get('do'), 'tier')
        self.assertEqual([(e.get('why'), e.get('country')) for e in PC.ev_of(s5) if e['code'] == C('OWN-PROVIDER-RESERVE-HOLD')],
                         [('unconfirmed', None)])
        # manual: the owner's «switch here» on the answering reserve while the main one works
        m4 = base()
        a, s4 = tick(m4, {}, probes(), 50, CFG, None, {'manual': {'tier': 'reserve', 'tunnel': 't3'}})
        self.assertEqual((a['do'], a['why'], s4['prov']['manual']), ('tier', 'owner', True))

    def test_manual_hold_on_dead_reserve_said_once(self):
        # a13-124 (stand 04.12: VPN-OWN-565 why=manual every ~2 s while the held reserve member was dead): said once per episode, again after it answered
        man = {'manual': {'tier': 'reserve', 'tunnel': 't3'}}
        m, st, n = base(), {}, []
        for t in range(50, 110, 5):
            a, st = tick(m, R('ov_provctl.clear_ev', st), probes(t3=False), t, CFG, None, man)
            n.append(sum(1 for e in PC.ev_of(st) if e['code'] == C('OWN-PROVIDER-RESERVE-DOWN')))
        self.assertEqual(sum(n), 1, n)
        self.assertEqual(st['prov'].get('mdown'), 't3')
        # the member answers: the owner's hold takes it (the record ends); a later death is said again
        a, s5 = tick(base(), {'prov': {'mdown': 't3'}}, probes(), 50, CFG, None, man)
        self.assertEqual((a.get('do'), a.get('why')), ('tier', 'owner'))
        self.assertNotIn('mdown', s5['prov'])
        # no hold any more: the record is dropped too
        st2 = {'prov': {'mdown': 't3'}}
        a, st2 = tick(base(), st2, probes(), 130, CFG, None, {})
        self.assertNotIn('mdown', st2.get('prov') or {})

    def test_tier_bookkeeping_keeps_prov(self):
        st = {'prov': {'on': 'reserve', 'rst': {}}, 'fails': {}}
        a = {'do': 'server', 'tunnel': 't3', 'server': 'p2', 'tier': 'reserve'}
        s = R('ov_provctl.after_tier', st, a, False, 10, CFG, base())
        self.assertIn('p2', s['prov']['rst']['strikes'])
        s = R('ov_provctl.prune_tier', s, 11, CFG)
        self.assertEqual(s['prov']['on'], 'reserve')
        s = R('ov_provctl.start_pending_tier', s, dict(a, server='p1'), 12, CFG)
        s, res = R('ov_provctl.resolve_pending_tier', s, 't3', True, 13, CFG, 'reserve')
        self.assertEqual(res['ok'], True)


class PV4ModelPersist(unittest.TestCase):
    def test_switch_tier_and_desired(self):
        m = base()
        m2, code = R('ov_model.switch_member', m, 'c1', 't3')
        self.assertEqual(code, C('OWN-NOT-MEMBER'))  # never across the tiers by a plain switch
        m2, code = R('ov_model.switch_tier', m, 'c1', 't3')
        self.assertEqual((code, m2['channels'][0]['active'], m2['channels'][0]['on']), (C('OWN-PROVIDER-FAILOVER'), 't3', 'reserve'))
        m3, code = R('ov_model.switch_tier', m2, 'c1', 't1')
        self.assertEqual((code, 'on' in m3['channels'][0]), (C('OWN-PROVIDER-RETURN'), False))
        d = R('ov_model.desired', m, None, None)
        self.assertEqual([x['dev'] for x in d['links']], ['ovw1', 'ovw2'])  # the kept reserve WG is up
        self.assertEqual(d['routes'], [{'table': 5201, 'dev': 'ovw1'}])
        self.assertIn('ovw2', d['owned'])
        d2 = R('ov_model.desired', m2, None, None)
        self.assertEqual(d2['routes'], [{'table': 5201, 'dev': 'ovw2'}])
        mm = copy.deepcopy(m)
        mm['channels'][0]['reserve']['up'] = ['v2']
        self.assertEqual([x['dev'] for x in R('ov_model.desired', mm, None, None)['links']], ['ovw1'])  # 568: the reserve WG down

    def test_persist_prov(self):
        st = {'walk_ep': {'t1': 100}, 'failed_at': {'t1': {'w1': 101}},
              'prov': {'on': 'reserve', 'mode': 'full', 'since': 300, 'ep': 100, 'said': 100, 'pa': 't1', 'up': ['v2'], 'swap': True,
                       'ret': {'after': 240, 'back': 250}, 'dark': 5, 'ready': True,
                       'rst': {'walk_ep': {'t3': 200}, 'failed_at': {'t3': {'p1': 201}}, 'stats': {'t3': {'ring': '1', 'rtt': 1, 'ok_since': 1}}}}}
        snap = R('ov_persist.snapshot', st, {})
        pv = snap['ctl']['prov']
        self.assertNotIn('dark', pv)
        self.assertNotIn('rst', pv)
        self.assertEqual(pv['rwalk'], {'walk_ep': {'t3': 200}, 'failed_at': {'t3': {'p1': 201}}})
        saved = R('ov_persist.file', snap, 'b0', 400, None, False, None, None)
        rs, info = R('ov_persist.restore', saved, 'b1', 0, None, False, None)
        p = rs['ctl']['prov']
        self.assertEqual((p['boot'], 'on' in p, p['up'], p['swap'], p['said'], p['ep']), ({'was': 'reserve', 'exhausted': True}, False, ['v2'], True,
                                                                                         -300, -300))
        self.assertEqual(p['rst']['walk_ep'], {'t3': -200})
        self.assertEqual(R('ov_persist.change', {'ctl': {}, 'hosts': {}}, snap), 'fail')
        # a long power-off (trusted clocks, >= failed_memory): nothing of the providers comes back
        saved2 = dict(saved, wall=1000)
        rs2, _ = R('ov_persist.restore', saved2, 'b1', 0, 1000 + 400 + 4000, True, None)
        self.assertNotIn('prov', rs2['ctl'])
        # the boot marker makes decide_providers say 577 once and start on the main one
        m = base()
        a, s = tick(m, rs['ctl'], probes(t1=True), 1)
        self.assertIn(C('OWN-PROVIDER-RESTORED'), [e['code'] for e in PC.ev_of(s)])
        self.assertNotIn('boot', s['prov'])

    def test_freeze_and_reage_move_the_provider_times(self):
        """(e) Nano D4: a WAN outage freezes the reserve's walk memory and the 561/566 latches with walk_ep (no 561 again after the WAN);
        NTP after a restore re-ages the reserve's walk memory too (its leaves follow prov.rst)."""
        raw = {'walk_ep': {'t1': 100}, 'prov': {'on': 'reserve', 'ep': 100, 'said': 100, 'since': 150,
                                               'rst': {'walk_ep': {'t3': 120}, 'failed_at': {'t3': {'p1': 121}},
                                                       'ovdone': {'v2': 122}}}}  # integ -111: the reserve's walk-end latch moves too (py WALK)
        out = R('ov_persist.freeze', raw, 30, None)
        self.assertEqual((out['walk_ep']['t1'], out['prov']['ep'], out['prov']['said'], out['prov']['since'], out['prov']['rst']['walk_ep']['t3'],
                          out['prov']['rst']['failed_at']['t3']['p1'], out['prov']['rst']['ovdone']['v2']), (130, 130, 130, 150, 150, 151, 152))
        st = {'walk_ep': {'t1': 300}, 'prov': {'on': 'reserve', 'ep': 300, 'said': 300, 'rst': {'walk_ep': {'t3': 320}}}}
        saved = R('ov_persist.file', R('ov_persist.snapshot', st, {}), 'b0', 400, 1000, True, None, None)
        rs, info = R('ov_persist.restore', saved, 'b1', 10, None, False, None)
        self.assertEqual(rs['ctl']['prov']['rst']['walk_ep'], {'t3': -80})
        self.assertTrue(any(x[0][:3] == ['ctl', 'prov', 'rst'] for x in info['reage']['leaves']))
        snap, r = R('ov_persist.reage', rs, info['reage'], 10, 1110, None)
        self.assertEqual((r['off'], snap['ctl']['prov']['rst']['walk_ep']['t3'], snap['ctl']['prov']['said']), (100, -180, -200))

    def test_reserve_ovpn_runs_only_instead_of_its_wireguard(self):
        """(d) one connection: the reserve's OpenVPN member gets an executor only while it is kept up (prov.up after 568), never beside t3"""
        m = base()
        self.assertEqual([e['id'] for e in R('ov_mode.ovpn_members', m)], ['v1'])
        m['channels'][0]['reserve']['up'] = ['v2']
        self.assertEqual([e['id'] for e in R('ov_mode.ovpn_members', m)], ['v1', 'v2'])
        self.assertEqual([x['dev'] for x in R('ov_model.desired', m, None, None)['links']], ['ovw1'])  # t3 down
        self.assertEqual((R('ov_provctl.tier_of', m, 'v2'), R('ov_provctl.tier_of', m, 'v1')), ('reserve', 'primary'))
        st = {'walk_ep': {'t1': 5}, 'prov': {'rst': {'walk_ep': {'v2': 7}}}}
        self.assertEqual(R('ov_provctl.walk_eps', st), {'t1': 5, 'v2': 7})
        s2 = R('ov_provctl.start_pending_tier', st, {'do': 'server', 'tunnel': 'v2', 'server': '', 'tier': 'reserve'}, 10, CFG)
        s3 = R('ov_provctl.hold_pending_tier', s2, 'v2', 20, CFG, 'reserve')
        self.assertEqual(s3['prov']['rst']['pending']['v2'][2], 20)

    def test_x2_and_the_provider_of_an_entry(self):
        """step 3: Nano X2 - the connection-limit reason that comes AFTER the PASSWORD refusal still reaches the attempt (a note verdict, never
        a second judgement); the PASSWORD line itself may carry it. The provider of an OpenVPN entry: the ovpnimport profile {id, plan}."""
        s0 = R('ov_ovpn.session', 'h', 1194)
        s1, a1, v1 = R('ov_ovpn.session_step', s0, R('ov_ovpn.parse', ">PASSWORD:Verification Failed: 'Auth'"), 10)
        self.assertEqual((v1['auth'], 'session_limit' in v1), (True, False))
        s2, a2, v2 = R('ov_ovpn.session_step', s1, R('ov_ovpn.parse', '>LOG:1,F,AUTH: Received control message: AUTH_FAILED,Maximum connection limit reached'), 11)
        self.assertEqual(v2, {'code': C('OWN-OVPN-AUTH-FAILED'), 'session_limit': True})
        s3, a3, v3 = R('ov_ovpn.session_step', s2, R('ov_ovpn.parse', '>LOG:1,F,AUTH_FAILED,Maximum connection limit reached'), 12)
        self.assertIsNone(v3)  # said once
        self.assertEqual(R('ov_ovpn.parse', ">PASSWORD:Verification Failed: 'Auth' ['Maximum connection limit reached']"),
                         {'ev': 'auth_failed', 'session_limit': True})
        m = base()
        e = [x for x in m['openvpn'] if x['id'] == 'v2'][0]
        e.pop('provider')
        e['provider_auto'] = {'id': 'proton', 'plan': 'free'}
        self.assertEqual(R('ov_prov.provider_of_tunnel', m, 'v2'), 'proton')
        e.pop('provider_auto')
        e['servers'][0]['name'] = 'CH-FREE#1'
        self.assertEqual(R('ov_prov.provider_of_tunnel', m, 'v2'), 'proton')

    def test_critic_111_c1_h1_h2_h3_m3(self):
        """failfix (CRITIC-111-INTEG-OPUS): C1 a power cut while the LAN is on the reserve - the boot puts the pair (and a lane) on their own
        members, and a model still on the reserve is taken as «the reserve carries» (the way back / reserve_dead work); H1 the dead carrier
        of the reserve is never kept up beside its OpenVPN; H2 the owner's hold {channel: member} reaches the main tier and holds a reserve
        member; H3 a move that did not commit is no «you switched it off» (570); M3 a step behind the reserve never waits in the tick."""
        m = base()
        m2 = R('ov_model.switch_tier', m, 'c1', 't3')[0]
        m2['channels'].append({'id': 'c2', 'role': 'lane', 'members': ['t1'], 'active': 't3', 'on': 'reserve', 'reserve': True})
        b, moved = R('ov_prov.boot_model', m2)
        self.assertEqual((moved, b['channels'][0]['active'], 'on' in b['channels'][0], b['channels'][1]['active'], 'on' in b['channels'][1]),
                         (True, 't1', False, 't1', False))
        self.assertEqual(R('ov_prov.boot_model', m)[1], False)
        # C1: the model still on t3 after a restore (no prov.on): the reserve dead, the main one alive -> 563 reserve_dead at once
        st = {'prov': {'up': ['t3'], 'said': 50, 'ep': 50}, 'fails': {}}
        st2 = None
        for t in range(10, 20):
            a, st = tick(R('ov_model.switch_tier', m, 'c1', 't3')[0], st, probes(t1=True, t3=False), t)
            st = R('ov_provctl.clear_ev', st)
            if a.get('do') == 'tier':
                st2 = a
                break
        self.assertEqual((st2['code'], st2['tunnel'], st2['why']), (C('OWN-PROVIDER-RETURN'), 't1', 'reserve_dead'))
        # H1: an explicit kept-up set (after 568) never puts the dead carrier t3 back
        c = dict(m2['channels'][0], reserve=dict(m2['channels'][0]['reserve'], up=['v2']))
        self.assertEqual(R('ov_model.reserve_up', c), ['v2'])
        self.assertEqual(R('ov_model.reserve_up', dict(m2['channels'][0], reserve=dict(m2['channels'][0]['reserve']))), ['t3'])
        # H2: {channel: member} - a reserve member answering takes the LAN (owner), the main tier keeps its own hold
        a, s2 = tick(m, {}, probes(), 50, CFG, None, {'manual': {'c1': 't3'}})
        self.assertEqual((a['do'], a['tunnel'], a['why']), ('tier', 't3', 'owner'))
        self.assertEqual(R('ov_provctl._facts_tier', {'manual': {'c1': 'v1'}}, ['t1', 'v1'], ['t3', 'v2']), {'manual': {'c1': 'v1'}})
        self.assertEqual(R('ov_provctl._facts_tier', {'manual': {'c1': 't3'}}, ['t1', 'v1'], ['t3', 'v2']), {})
        # H3: prov says reserve, the route stayed on t1 (the move did not commit): a silent sync, no 570
        a, s3 = tick(m, {'prov': {'on': 'reserve', 'mode': 'full', 'since': 1, 'pa': 't1'}}, probes(), 60)
        self.assertNotEqual(a.get('code'), C('OWN-PROVIDER-FAILOVER-OFF'))
        self.assertEqual(s3['prov']['on'], 'primary')
        self.assertTrue(R('ov_ctl.asynchronous', {'do': 'server', 'tunnel': 't1', 'behind': True}))

    def test_settings_and_codes(self):
        for k, v in ov_prov.SETTINGS.items():
            self.assertEqual(ov_main.SETTINGS[k], v)
            self.assertIn(k, ov_main.App.PAGE_SAVE)
            self.assertIn(k, ov_main.App.RELOAD_KEYS)
            self.assertEqual((ov_main.MIN_SETTING[k], ov_main.MAX_SETTING[k]), ov_prov.BOUNDS[k])
        self.assertEqual(ov_main.SETTINGS['provider_bridge'], 1)  # owner 30.11 ~22:05 (В1): ON by default
        for n in range(560, 578):
            self.assertIn('VPN-OWN-%d' % n, ov_codes.CODES)


class PV6LaneAndSession(unittest.TestCase):
    """a12-111 (b) lanes «use the reserve provider» (574 / 575) and (c) the Proton connection limit in the OpenVPN log (569)."""
    def lane_world(self, countries=('us',), flag=True):
        m = base()
        for i in (1, 2):
            m['servers'].append({'id': 'x%d' % i, 'host': '10.5.0.%d' % i, 'port': 51820, 'usable': True, 'country': countries[0],
                                 'identity': 'i1', 'pub': 'X%d' % i, 'keepalive': 25, 'psk': None, 'name': 'x%d.nordvpn.com' % i,
                                 'provider': 'nordvpn'})
        m['tunnels'].append({'id': 't5', 'dev': 'ovw5', 'kind': 'wg', 'servers': ['x1', 'x2'], 'active': 'x1', 'identity': 'i1',
                             'countries': list(countries)})
        lane = {'id': 'l1', 'role': 'lane', 'table': 5202, 'prio': 5212, 'mark': '0x00020000', 'members': ['t5'], 'active': 't5'}
        if flag:
            lane['reserve'] = True
        m['channels'].append(lane)
        st = {'fails': {'t5': 3}, 'walk_ep': {'t5': 100}, 'failed_at': {'t5': {'x1': 101, 'x2': 111}}}
        pr = {'t1': {'ok': True}, 'v1': {'ok': False}, 't3': {'ok': True}, 't5': {'ok': False}, 'v2': {'ok': False}}
        return m, st, pr

    def test_flag_and_switch_tier_on_a_lane(self):
        m, st, pr = self.lane_world(flag=False)
        self.assertFalse(R('ov_prov.lane_reserve', m['channels'][1]))
        self.assertFalse(R('ov_prov.lane_reserve', m['channels'][0]))  # the pair is never a lane
        self.assertFalse(R('ov_prov.lane_reserve', None))
        m2, code = R('ov_model.switch_tier', m, 'l1', 't3')  # refused without the lane flag
        self.assertEqual(code, C('OWN-NOT-MEMBER'))
        m2, key = R('ov_prov.set_lane_reserve', m, 'l1', True)
        self.assertEqual((key, m2['channels'][1]['reserve']), ('OWN-SETTING-SAVED', True))
        self.assertTrue(R('ov_prov.lane_reserve', m2['channels'][1]))
        self.assertNotIn('reserve', m['channels'][1])  # the input is not touched
        m3, key = R('ov_prov.set_lane_reserve', m2, 'l1', False)
        self.assertEqual(key, 'OWN-SETTING-SAVED')
        self.assertNotIn('reserve', m3['channels'][1])
        self.assertEqual(R('ov_prov.set_lane_reserve', m2, 'c1', True)[1], 'OWN-UNKNOWN-ID')  # the pair is not a lane
        self.assertEqual(R('ov_prov.set_lane_reserve', m2, 'zz', True)[1], 'OWN-UNKNOWN-ID')
        m4, code = R('ov_model.switch_tier', m2, 'l1', 't3')  # to the PAIR's reserve member
        l1 = m4['channels'][1]
        self.assertEqual((code, l1['active'], l1['on']), (C('OWN-PROVIDER-FAILOVER'), 't3', 'reserve'))
        m5, code = R('ov_model.switch_tier', m4, 'l1', 't5')  # and back
        self.assertEqual((code, m5['channels'][1]['active'], 'on' in m5['channels'][1]), (C('OWN-PROVIDER-RETURN'), 't5', False))
        self.assertEqual(R('ov_model.switch_tier', m2, 'l1', 't1')[1], C('OWN-NOT-MEMBER'))  # never to the pair's own member

    def test_574_then_575(self):
        m, st, pr = self.lane_world()
        a, st1 = R('ov_provctl.decide_lane_reserve', m, st, pr, 200, CFG, {}, {}, None)
        self.assertEqual((a['do'], a['channel'], a['tunnel'], a['tier'], a['code'], a['why'], a['lane']),
                         ('tier', 'l1', 't3', 'reserve', C('OWN-LANE-RESERVE'), 'walk', True))
        self.assertEqual(st1['prov']['lanes'], {'l1': {'la': 't5', 'since': 200}})
        # the flag off / the failover off / no WAN / the reserve silent: nothing
        m0, _s, _p = self.lane_world(flag=False)
        self.assertIsNone(R('ov_provctl.decide_lane_reserve', m0, st, pr, 200, CFG, {}, {}, None)[0])
        self.assertIsNone(R('ov_provctl.decide_lane_reserve', m, st, pr, 200, dict(CFG, provider_failover=0), {}, {}, None)[0])
        self.assertIsNone(R('ov_provctl.decide_lane_reserve', m, st, pr, 200, CFG, {}, {}, False)[0])
        self.assertIsNone(R('ov_provctl.decide_lane_reserve', m, st, dict(pr, t3={'ok': False}), 200, CFG, {}, {}, None)[0])
        self.assertIsNone(R('ov_provctl.decide_lane_reserve', m, st, pr, 200, CFG, {}, {'late': True}, None)[0])
        # the walk of the lane not over (an untried server): nothing
        s2 = copy.deepcopy(st)
        del s2['failed_at']['t5']['x2']
        self.assertIsNone(R('ov_provctl.decide_lane_reserve', m, s2, pr, 200, CFG, {}, {}, None)[0])
        # the lane countries: «Строгая» = its own (de) - the reserve server is in us: nothing; any other country allowed (not stable) = 574
        md, sd, prd = self.lane_world(countries=('de',))
        lc = {'set': {'character': 'stable', 'other_country': True}}
        md['channels'][1]['targets'] = {'set': 'set'}
        self.assertIsNone(R('ov_provctl.decide_lane_reserve', md, sd, prd, 200, CFG, lc, {}, None)[0])
        self.assertIsNone(R('ov_provctl.decide_lane_reserve', md, sd, prd, 200, CFG, {}, {}, None)[0])
        a, _s = R('ov_provctl.decide_lane_reserve', md, sd, prd, 200, CFG, {'set': {'other_country': True}}, {}, None)
        self.assertEqual((a['code'], a['tunnel']), (C('OWN-LANE-RESERVE'), 't3'))
        # a held country (us) = that one only
        mh = copy.deepcopy(md)
        mh['channels'][1]['hold'] = {'on': True, 'country': 'us'}
        a, _s = R('ov_provctl.decide_lane_reserve', mh, sd, prd, 200, CFG, {}, {}, None)
        self.assertEqual(a['tunnel'], 't3')
        # on the reserve: the lane's own carrier stays visible to decide_lanes
        m2 = R('ov_model.switch_tier', m, 'l1', 't3')[0]
        v = R('ov_provctl.lanes_view', m2, st1)
        self.assertEqual((v['channels'][1]['active'], 'on' in v['channels'][1]), ('t5', False))
        self.assertEqual(m2['channels'][1]['active'], 't3')  # the input is not touched
        self.assertEqual(R('ov_provctl.lanes_view', m, {}), m)
        # home after return_after s of steady answers of its own member (575), not before
        st2 = dict(copy.deepcopy(st1), fails={}, stats={'t5': {'ok_since': 300}})
        pr2 = dict(pr, t5={'ok': True})
        lc2 = {'set': {'return_after': 120}}
        m2['channels'][1]['targets'] = {'set': 'set'}
        self.assertIsNone(R('ov_provctl.decide_lane_reserve', m2, copy.deepcopy(st2), pr2, 400, CFG, lc2, {}, None)[0])
        a, st3 = R('ov_provctl.decide_lane_reserve', m2, copy.deepcopy(st2), pr2, 420, CFG, lc2, {}, None)
        self.assertEqual((a['tunnel'], a['tier'], a['code'], a['why'], a['lane']), ('t5', 'primary', C('OWN-LANE-RESERVE-BACK'), 'steady', True))
        self.assertNotIn('lanes', st3['prov'])
        # the reserve died / the flag went off while on it: home at once
        pr3 = dict(pr, t3={'ok': False})
        # a13-137 R4-4 (owner 13.12): «died» = confirmed by fails_needed counted misses (no evidence = not dead)
        self.assertIsNone(R('ov_provctl.decide_lane_reserve', m2, copy.deepcopy(st1), pr3, 420, CFG, lc2, {}, None)[0])
        a, _s = R('ov_provctl.decide_lane_reserve', m2, dict(copy.deepcopy(st1), fails={'t3': 3}), pr3, 420, CFG, lc2, {}, None)
        self.assertEqual((a['tunnel'], a['why']), ('t5', 'reserve_dead'))
        m6 = copy.deepcopy(m2)
        m6['channels'][1].pop('reserve')
        a, _s = R('ov_provctl.decide_lane_reserve', m6, copy.deepcopy(st1), pr, 420, CFG, lc2, {}, None)
        self.assertEqual((a['tunnel'], a['why']), ('t5', 'off'))
        self.assertIsNone(R('ov_provctl.decide_lane_reserve', m2, copy.deepcopy(st1), pr3, 420, CFG, lc2, {}, False)[0])

    def test_session_limit_in_the_openvpn_log(self):
        ev = R('ov_ovpn.parse', '>LOG:1,F,AUTH_FAILED: Maximum connection limit reached')
        self.assertEqual((ev['auth_failed'], ev['session_limit']), (True, True))
        ev = R('ov_ovpn.parse', '>LOG:1,F,AUTH_FAILED')
        self.assertTrue(ev['auth_failed'])
        self.assertNotIn('session_limit', ev)
        self.assertNotIn('session_limit', R('ov_ovpn.parse', '>LOG:1,I,Maximum connection limit reached'))  # not an auth refusal
        sess = R('ov_ovpn.session', '10.0.0.1', 1194)
        s, acts, verdict = R('ov_ovpn.session_step', sess, R('ov_ovpn.parse', '>LOG:1,F,AUTH_FAILED: Maximum connection limit reached'), 5)
        self.assertEqual((verdict['code'], verdict['auth'], verdict.get('session_limit')), (C('OWN-OVPN-AUTH-FAILED'), True, True))
        sess = R('ov_ovpn.session', '10.0.0.1', 1194)
        s, acts, verdict = R('ov_ovpn.session_step', sess, R('ov_ovpn.parse', '>LOG:1,F,AUTH_FAILED: bad password'), 5)
        self.assertNotIn('session_limit', verdict)


@unittest.skipUnless(LUA, 'lua5.1 not installed (the Lua twin is checked in the gate image)')
class PV5Twin(unittest.TestCase):
    def test_lua_replays_every_unit_call(self):
        loader = unittest.TestLoader()
        suite = unittest.TestSuite([loader.loadTestsFromTestCase(k) for k in (PV1Prov, PV2Exhausted, PV3Decide, PV4ModelPersist, PV6LaneAndSession)])
        R.calls = []
        res = unittest.TestResult()
        suite.run(res)
        self.assertTrue(res.wasSuccessful(), res.failures + res.errors)
        self.assertGreater(len(R.calls), 100)
        bad = H.lua_replay(R.calls)
        self.assertEqual(bad, [])


if __name__ == '__main__':
    unittest.main()
