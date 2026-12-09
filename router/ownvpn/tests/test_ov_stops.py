# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-73 (owner 24.11 15:00): ov_stops - ONE table of every stop / limit rule, ONE decision, ONE master switch.
THE GOLDEN RULE through the module (owner, ~25 times): 10 WireGuard servers blocked one after another -> every WG server tried once ->
the pair moves to OpenVPN; 10 OpenVPN hosts blocked one after another -> every host tried once -> the kill switch holds; everything
back -> the pair returns to WireGuard. With ALL rules at their defaults and again with the master switch OFF.
Also: every rule of the table is described and reachable; no stop constant lives outside ov_stops (grep); the decision answers and
the walk are the same on the Lua twin (ov_driver_stops.lua, under strict_fmt via LUA_INIT in run_tests.sh)."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_model  # noqa: E402
import ov_ovpn as O  # noqa: E402
import ov_ovprof as P  # noqa: E402
import ov_stops as S  # noqa: E402
import test_ov_core as core  # noqa: E402

LUA = shutil.which('lua5.1')
C = ov_codes.code
norm = core.norm
KINDS = ('time', 'ping', 'handshake', 'count', 'clock', 'account', 'storm', 'cooldown', 'restore', 'heal', 'wan', 'safety')
GUARD_CODES = {C(k) for k in ('OWN-ATTEMPT-STORM', 'OWN-ACCOUNT-SUSPECT', 'OWN-SESSION-BUDGET', 'OWN-BUDGET', 'OWN-ACCOUNT-CHECK',
                              'OWN-OVPN-AUTH-PAUSE', 'OWN-OVPN-AUTH-ACCOUNT', 'OWN-OVPN-HOST-PAUSE')}
MASTER_OFF = {'master': 'off', 'rules': {}}


def lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_stops.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True,
                       text=True, encoding='utf-8', timeout=180)
    if r.returncode != 0 or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-1500:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


def model_owner(n=10):
    """The pair c1 = t1 (WireGuard, n servers s1..sn, s1 active) + v1 (OpenVPN: the executor walks ENTRY's hosts)."""
    servers = [{'id': 's%d' % i, 'host': '10.9.0.%d' % i, 'port': 51820, 'usable': True, 'country': 'de', 'identity': 'i1',
                'pub': 'P%d' % i, 'keepalive': 25} for i in range(1, n + 1)]
    return {'identities': [{'id': 'i1', 'address': ['10.66.0.2/32'], 'mtu': 1420}], 'servers': servers,
            'tunnels': [{'id': 't1', 'dev': 'ovw1', 'kind': 'wg', 'servers': [s['id'] for s in servers], 'active': 's1',
                         'identity': 'i1', 'countries': ['de']}],
            'openvpn': [{'id': 'v1', 'kind': 'ovpn', 'dev': 'ovo1'}],
            'channels': [{'id': 'c1', 'role': 'pair', 'members': ['t1', 'v1'], 'active': 't1', 'primary': 't1', 'prio': 5290,
                          'table': 5201}]}


def entry(m=10):
    return {'servers': [{'host': '10.8.0.%d' % i, 'port': 1194, 'proto': 'udp'} for i in range(1, m + 1)]}


def run_owner(spec):
    """The owner's scenario through ov_ctl + the OpenVPN executor policy (ov_ovprof.pick / ov_ovpn), one tick = 1 s, like ov_main:
    (1) the carrying WG server is blocked after `ok_ticks` good ticks, `n` times (cumulative); (2) once the pair is on OpenVPN the
    carrying OpenVPN host is blocked the same way, `m` times (WG stays blocked); (3) `back` s after the OpenVPN walk found no host
    every block ends. A WG attempt is synchronous (`attempt` s, a failed one is silent 6 s), an OpenVPN attempt is the executor's
    asynchronous job (start_pending -> resolve_pending after `attempt` s). Rows: [t, do, target, ok, code, [event codes], [rules]]."""
    n, m = spec.get('n', 10), spec.get('m', 10)
    model, ent = model_owner(n), entry(m)
    cfg = dict(spec.get('cfg') or {})
    ocfg = {'stops': cfg['stops']} if 'stops' in cfg else {}
    attempt, ok_ticks, back = spec.get('attempt', 2), spec.get('ok_ticks', 2), spec.get('back', 30)
    dead_wg, dead_ov, wg_blocks, ov_blocks = set(), set(), [], []
    st, ovst, ocur, now, trace, ok_run, last, gone_at, back_at = {}, {}, 0, 0, [], 0, None, None, None
    for _ in range(spec['ticks']):
        t = model['tunnels'][0]
        carrier = model['channels'][0]['active']
        host = ent['servers'][ocur]['host']
        if back_at is None and gone_at is not None and now - gone_at >= back:
            dead_wg, dead_ov, back_at = set(), set(), now
            trace.append([now, 'unblock', None, None, None, [], []])
        if back_at is None and ok_run >= ok_ticks:
            if carrier == 't1' and len(wg_blocks) < n and t['active'] not in dead_wg:
                dead_wg.add(t['active'])
                wg_blocks.append(t['active'])
                ok_run = 0
            elif carrier == 'v1' and len(ov_blocks) < m and host not in dead_ov:
                dead_ov.add(host)
                ov_blocks.append(host)
                ok_run = 0
        alive = {'t1': t['active'] not in dead_wg, 'v1': host not in dead_ov}
        ok_run = ok_run + 1 if alive[carrier] else 0
        nxt = P.pick(ent, ocur, ovst, now, ocfg)[0]
        if len(ov_blocks) == m and gone_at is None and (nxt is None or O.tried(ovst, ent['servers'][nxt]['host'], now)):
            gone_at = now  # the OpenVPN walk is over: no host, or only a tried one again (every rule off: no hold at all)
        facts = {'ovpn_next': {'v1': nxt is not None}}
        act, st = ov_ctl.decide(model, st, {'t1': {'ok': alive['t1']}, 'v1': {'ok': alive['v1']}}, now, cfg, None, facts)
        ev = [e['code'] for e in st['ev']]
        rules = [e['rule'] for e in st['ev'] if e.get('rule')]
        st['ev'] = []
        row = None
        if act['do'] == 'switch':
            st = ov_ctl.after(st, act, True, now, cfg)
            model = ov_model.switch_member(model, act['channel'], act['tunnel'])[0]
            row = [now, 'switch', act['tunnel'], True, act['code'], ev, rules]
            now += 1
        elif act['do'] in ('server', 'restart') and act['tunnel'] == 'v1':
            evs = []
            # ov_ovrun.Tunnel.switch: the host the tunnel died on is a failed one (the soft hold), then the next allowed host
            ovst = O.soft_failed(ovst, ent['servers'][ocur]['host'], now, ocfg, {'wan_up': True})[0]
            idx = P.pick(ent, ocur, ovst, now, ocfg)[0]
            if idx is None:
                st = ov_ctl.after(st, act, False, now, cfg)
                row = [now, act['do'], 'v1:-', False, act['code'], ev, rules]
                now += 1
            else:
                h = ent['servers'][idx]['host']
                O.may_try(ovst, h, now, ocfg, {'ev': evs})  # the executor's own check (logs the overrides of ov_stops)
                ovst = O.started(ovst, now)
                st = ov_ctl.start_pending(st, act, now, cfg)
                ok = h not in dead_ov
                if ok:
                    ocur = idx
                    ovst = O.connected(ovst, h)
                else:
                    ovst = O.soft_failed(ovst, h, now + attempt, ocfg, {'wan_up': True})[0]
                st = ov_ctl.resolve_pending(st, 'v1', ok, now + attempt, cfg)[0]
                ev += [e['code'] for e in evs]
                rules += [e['rule'] for e in evs]
                row = [now, act['do'], 'v1:' + h, ok, act['code'], ev, rules + (['kill_switch'] if act.get('all_dead') else [])]
                now += attempt
        elif act['do'] in ('server', 'restart'):
            sid = act['server'] if act['do'] == 'server' else t['active']
            ok = sid not in dead_wg
            a2 = dict(act)
            if not ok and act['do'] == 'server':
                a2['silent'] = 6
            st = ov_ctl.after(st, a2, ok, now, cfg)
            if ok and act['do'] == 'server':
                model = ov_model.apply_server(model, 't1', act['server'])
            row = [now, act['do'], sid, ok, act['code'], ev, rules + (['kill_switch'] if act.get('all_dead') else [])]
            now += attempt
        else:
            ks = ['kill_switch'] if act.get('all_dead') else []  # nothing answers and nothing runs: the kill switch holds the LAN
            if (act['code'], bool(ks)) != last or ev:
                row = [now, act['do'], act.get('tunnel'), None, act['code'], ev,
                       rules + ([act['rule']] if act.get('rule') and act['rule'] not in ks else []) + ks]
            now += 1
        last = (act['code'], bool(act.get('all_dead')) and act['do'] == 'none')
        ev2 = [e['code'] for e in st['ev']]
        if ev2 and row is not None:
            row[5] = row[5] + ev2
            row[6] = row[6] + [e['rule'] for e in st['ev'] if e.get('rule')]
        st['ev'] = []
        st = ov_ctl.prune(st, now, cfg)
        if row:
            trace.append(row)
    return {'trace': trace, 'wg_blocks': wg_blocks, 'ov_blocks': ov_blocks, 'carrier': model['channels'][0]['active'],
            'gone_at': gone_at, 'back_at': back_at}


# owner 25.11: the OpenVPN login pace (ovpn_login_pace, 6 logins / 10 min) is a provider limit with its own test (test_ov_pace); this
# simulation fails a host every few seconds (10 logins in about a minute), so the pace is off here - the golden walk itself is tested
NO_PACE = {'rules': {'ovpn_login_pace': False, 'ovpn_login_gap': False, 'ovpn_unclean_pause': False}}  # a12-82: the gap / the pause too
NO_GAP = {'rules': {'ovpn_login_gap': False, 'ovpn_unclean_pause': False}}  # a12-82: the login gap / unclean pause have their own tests
SPECS = {
    'defaults': {'ticks': 700, 'cfg': {'return_primary': 'always', 'return_after': 60, 'stops': NO_PACE}},
    'master-off': {'ticks': 700, 'cfg': {'return_primary': 'always', 'return_after': 60, 'stops': MASTER_OFF}},
    'defaults-never': {'ticks': 700, 'cfg': {'return_primary': 'never', 'stops': NO_PACE}},
    # owner 25.11: the bridge (the product default; the controller's own default stays off - the plain golden order above)
    'bridge': {'ticks': 700, 'cfg': {'return_primary': 'always', 'return_after': 60, 'bridge': 'on', 'stops': NO_PACE}},
}


class GoldenRuleThroughStops(unittest.TestCase):
    """10 WG cumulative -> 10 OpenVPN cumulative -> return; defaults and the master switch off."""

    def check(self, res, name):
        tr = res['trace']
        self.assertEqual(len(res['wg_blocks']), 10, name)
        self.assertEqual(len(res['ov_blocks']), 10, name)
        sw = [i for i, r in enumerate(tr) if r[1] == 'switch']
        self.assertTrue(sw, name)
        first = tr[sw[0]]
        self.assertEqual((first[2], first[4]), ('v1', C('OWN-CHANNEL-SWITCH')), name)       # WG walk over -> OpenVPN
        wg = [r[2] for r in tr[:sw[0]] if r[1] == 'server']
        self.assertEqual(len(wg), len(set(wg)), (name, wg))                                 # every WG server ONCE ...
        self.assertEqual(sorted(set(wg) | {'s1'}, key=lambda x: int(x[1:])), ['s%d' % i for i in range(1, 11)], name)  # ... ALL
        self.assertTrue(all(r[3] for r in tr[:sw[0]] if r[1] == 'server'), name)           # never a blocked one while one untried
        self.assertIn(C('OWN-WALK-DONE'), [c for r in tr[:sw[0] + 1] for c in r[5]], name)  # 159 before the switch
        gone = next(i for i, r in enumerate(tr) if r[0] >= res['gone_at'])
        ov = [r[2] for r in tr[sw[0]:gone] if r[1] == 'server' and r[2].startswith('v1:')]
        self.assertEqual(len(ov), len(set(ov)), (name, ov))                                 # every OpenVPN host ONCE ...
        self.assertEqual(sorted(set(ov) | {'v1:10.8.0.1'}), sorted('v1:10.8.0.%d' % i for i in range(1, 11)), name)  # ... ALL
        self.assertTrue(all(r[3] for r in tr[sw[0]:gone] if r[1] == 'server' and r[2].startswith('v1:')), name)
        held = [r for r in tr[:sw[0]] if r[4] in GUARD_CODES or set(r[5]) & GUARD_CODES]
        self.assertEqual(held, [], name)                                                    # no guard held the WG walk ...
        held = [r for r in tr[sw[0]:gone] if (r[4] in GUARD_CODES or set(r[5]) & GUARD_CODES) and r[2] != 't1']
        self.assertEqual(held, [], name)       # ... nor the OpenVPN walk (the dead WG reserve's maintenance may be paced)
        self.assertNotIn('v1', [r[2] for r in tr[sw[0] + 1:gone] if r[1] == 'switch'], name)
        # everything failed: the kill switch holds (the safety rule), the walk of the next rounds may be paced
        after = tr[gone:]
        self.assertTrue(any(r[4] == C('OWN-ALL-DEAD') or 'kill_switch' in r[6] for r in after), (name, after[:6]))
        return sw

    def test_defaults(self):
        res = run_owner(SPECS['defaults'])
        self.check(res, 'defaults')
        self.assertEqual(res['carrier'], 't1')                                              # everything back -> WireGuard
        ovr = [x for r in res['trace'] for x in r[6]]
        self.assertIn('storm', ovr)                                 # the storm guard WOULD have held: overridden (VPN-OWN-165)

    def test_master_off(self):
        res = run_owner(SPECS['master-off'])
        self.check(res, 'master-off')
        self.assertEqual(res['carrier'], 't1')
        self.assertNotIn(C('OWN-STOP-OVERRIDE'), [c for r in res['trace'] for c in r[5]])  # nothing to override: the rules are off

    def test_login_pace_waits_instead_of_a_refusal(self):
        # owner 25.11: with the real defaults (the login pace on) a fast OpenVPN walk waits after 6 logins in 10 minutes (VPN-OWN-174)
        res = run_owner({'ticks': 700, 'cfg': {'return_primary': 'always', 'return_after': 60, 'stops': NO_GAP}})
        fast = run_owner(SPECS['defaults'])
        codes = [c for r in res['trace'] for c in [r[4]] + r[5]]
        tr = res['trace']
        gone = next(i for i, r in enumerate(tr) if r[0] >= res['gone_at'])
        ov = [r[2] for r in tr[:gone] if r[1] == 'server' and str(r[2]).startswith('v1:')]
        self.assertEqual(len(ov), len(set(ov)), ov)  # every OpenVPN host once ...
        self.assertEqual(sorted(set(ov) | {'v1:10.8.0.1'}), sorted('v1:10.8.0.%d' % i for i in range(1, 11)))  # ... ALL of them
        self.assertGreater(res['gone_at'], fast['gone_at'] + 400)  # ... only later: the 7th login waited for the 10-minute window
        self.assertNotIn(C('OWN-OVPN-AUTH-PAUSE'), codes)
        self.assertNotIn(C('OWN-OVPN-AUTH-ACCOUNT'), codes)

    def test_bridge_carries_the_lan_while_the_channel_is_walked(self):
        # owner 25.11: the carrier dies and the other protocol answers -> the LAN goes there at once (VPN-OWN-175), the WG servers are
        # tried behind it one by one (each once), a live one takes the traffic back (VPN-OWN-034 bridge back), and only after the whole
        # walk (VPN-OWN-159) the other protocol stays the carrier
        res = run_owner(SPECS['bridge'])
        tr = res['trace']
        sw = next(r for r in tr if r[1] == 'switch')
        self.assertEqual((sw[2], sw[4]), ('v1', C('OWN-BRIDGE')))                              # the first move is the bridge
        self.assertIn(('switch', 't1', C('OWN-CHANNEL-SWITCH')), [(r[1], r[2], r[4]) for r in tr])  # a live WG server takes it back
        gone = next(i for i, r in enumerate(tr) if r[0] >= res['gone_at'])
        wg = [r[2] for r in tr[:gone] if r[1] == 'server' and not str(r[2]).startswith('v1:')]
        self.assertEqual(len(wg), len(set(wg)), wg)                                          # every WG server ONCE ...
        self.assertEqual(sorted(set(wg) | {'s1'}, key=lambda x: int(x[1:])), ['s%d' % i for i in range(1, 11)])  # ... ALL
        codes = [c for r in tr for c in [r[4]] + r[5]]
        self.assertIn(C('OWN-WALK-DONE'), codes)
        ov = [r[2] for r in tr[:gone] if r[1] == 'server' and str(r[2]).startswith('v1:')]
        self.assertEqual(sorted(set(ov) | {'v1:10.8.0.1'}), sorted('v1:10.8.0.%d' % i for i in range(1, 11)))  # OpenVPN walk unchanged
        self.assertEqual(res['carrier'], 't1')                                               # everything back -> WireGuard

    def phases(self, twin, phases, okswitch=True, stops=None):
        cfg = {'return_primary': 'never', 'bridge': 'on', 'stops': stops or NO_PACE, 'bridge_confirm': 10}  # a12-82: the -80 confirmation
        if twin == 'lua':
            return lua({'op': 'phases', 'phases': phases, 'okswitch': okswitch, 'cfg': cfg})
        model, st, now, rows = model_owner(10), {}, 0, []
        for alive, ticks in phases:
            for _ in range(ticks):
                act, st = ov_ctl.decide(model, st, {'t1': {'ok': alive['t1']}, 'v1': {'ok': alive['v1']}}, now, cfg, None,
                                        {'ovpn_next': {'v1': True}})
                st['ev'] = []
                if act['do'] == 'switch':
                    st = ov_ctl.after(st, act, okswitch, now, cfg)
                    if okswitch:
                        model = ov_model.switch_member(model, act['channel'], act['tunnel'])[0]
                    rows.append([now, act['tunnel'], act['code'], act.get('bridge'), (st.get('bridge') or {}).get('from')])
                elif act['do'] != 'none':
                    st = ov_ctl.after(st, act, None, now, cfg)
                now += 1
        return {'rows': rows, 'bridge': (st.get('bridge') or {}).get('from'), 'carrier': model['channels'][0]['active']}

    M1 = [[{'t1': True, 'v1': True}, 5], [{'t1': False, 'v1': True}, 8], [{'t1': False, 'v1': False}, 6], [{'t1': True, 'v1': False}, 20]]
    M3 = [[{'t1': True, 'v1': True}, 5], [{'t1': False, 'v1': True}, 15]]

    def test_bridge_target_dies_and_the_walked_channel_answers_is_the_way_back(self):
        # Fable a1279 M1: WG died -> bridge on OpenVPN -> OpenVPN died -> a WG server answers: back to WG (034 bridge=back), never a new
        # bridge with from=v1 (it then took the LAN to OpenVPN again while WG carried; with return_primary=never it stayed there)
        res = self.phases('py', self.M1)
        self.assertEqual([r[1:4] for r in res['rows']], [['v1', C('OWN-BRIDGE'), 'start'], ['t1', C('OWN-CHANNEL-SWITCH'), 'back']])
        self.assertEqual((res['bridge'], res['carrier']), (None, 't1'))

    def test_failed_bridge_switch_leaves_no_mark(self):
        # Fable a1279 M3: the bridge's switch failed -> no «bridge works» mark (the page said so with the LAN in the kill switch)
        res = self.phases('py', self.M3, okswitch=False)
        self.assertTrue(res['rows'] and all(r[4] is None for r in res['rows']), res['rows'])
        self.assertIsNone(res['bridge'])

    F79 = [[{'t1': True, 'v1': True}, 5], [{'t1': False, 'v1': True}, 3], [{'t1': True, 'v1': True}, 1], [{'t1': False, 'v1': True}, 6]]

    def test_bridge_never_goes_back_on_a_stale_answer(self):
        # F79-2 (stand -79, every limit off): one answer of the walked tunnel right after the bridge (its old handshake) took the LAN back
        # to a dead tunnel (175 -> 034 -> 175); back only after an attempt answered or 10 s of unbroken answers after the bridge started
        res = self.phases('py', self.F79, stops=MASTER_OFF)
        self.assertEqual([r[1:4] for r in res['rows']], [['v1', C('OWN-BRIDGE'), 'start']], res['rows'])

    # Fable a1280 M4: the way back from the bridge is exactly 10 s of unbroken answers made AFTER the bridge started (phases, seconds of
    # the moves; a literal 10, not ov_ctl.BRIDGE_CONFIRM: the number itself is pinned)
    UP, DOWN = {'t1': True, 'v1': True}, {'t1': False, 'v1': True}
    BACK = {'steady': ([[UP, 5], [DOWN, 8], [UP, 20]], [6, 23]),
            'stale-2s': ([[UP, 5], [DOWN, 3], [UP, 2], [DOWN, 6]], [6]),
            'stale-9s': ([[UP, 5], [DOWN, 3], [UP, 9], [DOWN, 6]], [6]),
            'flapping': ([[UP, 5], [DOWN, 3]] + [[UP, 1], [DOWN, 1]] * 8 + [[UP, 14]], [6, 34])}

    def test_bridge_back_after_exactly_ten_seconds(self):
        for name, (ph, want) in sorted(self.BACK.items()):
            for stops in (None, MASTER_OFF):
                for impl in ('py',) + (('lua',) if LUA else ()):
                    rows = self.phases(impl, ph, True, stops)['rows']
                    self.assertEqual([r[0] for r in rows], want, (name, impl, rows))
                    self.assertEqual([[r[1], r[3]] for r in rows], [['v1', 'start'], ['t1', 'back']][:len(want)], (name, impl))

    def test_bridge_back_needs_proof_made_after_the_bridge(self):
        # an «answers since» older than the bridge is the old handshake: however long it lasts, it is no proof
        model = model_owner()
        model['channels'][0]['active'] = 'v1'
        cfg = {'bridge': 'on', 'return_primary': 'never', 'bridge_confirm': 10}  # a12-82: the -80 confirmation (default 60 s)
        for since, do in ((100, 'switch'), (99, 'none')):
            st = {'bridge': {'from': 't1', 'since': 100}, 'stats': {'t1': {'ring': '1' * 20, 'rtt': 30, 'ok_since': since},
                                                                    'v1': {'ring': '1' * 20, 'rtt': None, 'ok_since': 50}}}
            args = (model, st, {'t1': {'ok': True}, 'v1': {'ok': True}}, 115, cfg, None, {'ovpn_next': {'v1': True}})
            a = ov_ctl.decide(*args)[0]
            self.assertEqual((a['do'], a.get('bridge')), (do, 'back' if do == 'switch' else None), since)
            if LUA:
                import test_ov_m72 as m72
                b = m72.lua({'op': 'decide', 'model': model, 'st': st, 'probes': args[2], 'now': 115, 'cfg': cfg, 'facts': args[6]})
                self.assertEqual((b['do'], b.get('bridge')), (a['do'], a.get('bridge')), since)

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_bridge_phases_lua_twin_alike(self):
        for ph, ok in ((self.M1, True), (self.M3, False)):
            self.assertEqual(self.phases('lua', ph, ok), self.phases('py', ph, ok))
        self.assertEqual(self.phases('lua', self.F79, True, MASTER_OFF), self.phases('py', self.F79, True, MASTER_OFF))

    def test_return_per_setting_never(self):
        res = run_owner(SPECS['defaults-never'])
        self.check(res, 'defaults-never')
        # «Держать рабочий канал»: everything back - the OpenVPN host it carries answers again, the pair stays there (no return)
        self.assertEqual(res['carrier'], 'v1')
        self.assertEqual([r[2] for r in res['trace'] if r[1] == 'switch'], ['v1'])

    def test_round_pause_paces_only_the_later_round(self):
        """Coordinator 16:25 (stand -72e: after 159, OpenVPN unable to run, a 2nd WG round every ~23 s): the pace of the later rounds
        is the named rule round_pause (0 = the attempt itself); an untried server is never paced by it."""
        import test_ov_m72 as m72
        m = model_owner()
        dead = {'t1': {'ok': False}, 'v1': {'ok': False}}
        facts = {'ovpn_next': {'v1': False}}
        st = {'fails': {'t1': 2, 'v1': 2}, 'att': [10], 'failed_at': {'t1': {'s%d' % i: 5 for i in range(1, 11)}},
              'walk_ep': {'t1': 1}}  # a12-82 W1: every failure is of the current episode (a later round)
        for impl in ('py', 'lua'):
            if impl == 'lua' and not LUA:
                continue

            def dec(s, now, cfg):
                if impl == 'py':
                    return ov_ctl.decide(m, s, dead, now, cfg, None, facts)[0]
                return m72.lua({'op': 'decide', 'model': m, 'st': s, 'probes': dead, 'now': now, 'cfg': cfg, 'facts': facts})
            a = dec(st, 15, {'round_pause': 20})
            self.assertEqual((a['do'], a['code'], a['rule'], a['retry_at']), ('none', C('OWN-ALL-DEAD'), 'round_pause', 30), impl)
            self.assertEqual(dec(st, 31, {'round_pause': 20})['do'], 'server', impl)
            self.assertEqual(dec(st, 15, {})['do'], 'server', impl)                         # the default 0: no pause of its own
            self.assertEqual(dec(st, 15, {'round_pause': 20, 'stops': MASTER_OFF})['do'], 'server', impl)  # the rule off
            fresh = dict(st, failed_at={'t1': {'s1': 5}})                                   # an untried server: never paced
            self.assertEqual(dec(fresh, 15, {'round_pause': 20})['do'], 'server', impl)

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin_walks_the_same(self):
        for name, spec in sorted(SPECS.items()):
            with self.subTest(name=name):
                self.assertEqual(norm(lua({'op': 'walk', 'spec': spec})), norm(json.loads(json.dumps(run_owner(spec)))))


class Table(unittest.TestCase):
    def test_every_rule_is_described(self):
        self.assertEqual(len(S.ids()), len(set(S.ids())))
        for r in S.RULES:
            with self.subTest(rule=r['id']):
                self.assertRegex(r['id'], r'^[a-z][a-z0-9_]{2,30}$')
                self.assertIn(r['kind'], KINDS)
                self.assertGreater(len(r['ru']), 20)
                self.assertGreater(len(r['en']), 15)
                self.assertTrue(r['where'])
                self.assertIn(r['code'], ov_codes.BY_KEY)                                   # a refusal names a real code
                if r['safety']:
                    self.assertTrue(S.active(r['id'], MASTER_OFF))                           # never switched off
                    self.assertEqual(S.decide(r['id'], {'untried': True}, MASTER_OFF)[3], 'safety')
                if not r['golden_exempt']:
                    self.assertTrue(r['switchable'] and not r['safety'])                    # a walk stop is a switchable stop

    def test_safety_rules(self):
        self.assertEqual(S.summary()['safety'], ['kill_switch', 'no_leak', 'plan_lock', 'restore_rollback', 'gate_confirm'])

    def test_every_rule_is_reachable(self):
        """Each rule is used by the code outside ov_stops (S.val / S.decide / S.active / S.next_wait, py AND lua), or inside the
        decision itself (may_try / may_pause); no_leak is enforced by the plan (ov_plan / ov_kernel, documented in 'where')."""
        inner = {'account_pause', 'storm', 'session_budget', 'account_check'}
        py = '\n'.join(p.read_text(encoding='utf-8') for p in (PKG / 'py').glob('ov_*.py') if p.name != 'ov_stops.py')
        lu = '\n'.join(p.read_text(encoding='utf-8') for p in (PKG / 'lua').glob('ov_*.lua') if p.name != 'ov_stops.lua')
        for rid in S.ids():
            with self.subTest(rule=rid):
                if rid == 'no_leak':
                    continue
                pat = r"S_?\.?(?:val|decide|active|next_wait)?\(\s*'%s'|'rule'\]? = '%s'|rule='%s'|'%s'" % (rid, rid, rid, rid)
                self.assertTrue(rid in inner or re.search(pat, py), 'py: ' + rid)
                self.assertTrue(rid in inner or re.search(r"'%s'" % rid, lu), 'lua: ' + rid)

    def test_master_and_per_rule_flags(self):
        sw = S.switchable()
        self.assertEqual(S.summary(MASTER_OFF)['off'], sw)
        only = {'master': 'off', 'rules': {'storm': True}}
        self.assertEqual(S.summary({'stops': only})['on'], ['storm'])
        self.assertFalse(S.active('storm', {'stops': {'master': 'on', 'rules': {'storm': False}}}))
        self.assertTrue(S.active('handshake_wait', MASTER_OFF))                            # a limit of ONE attempt stays
        self.assertEqual(S.conf({'stops': {'master': 'maybe', 'rules': {'storm': 'no', 'nope': True}}}),
                         {'master': 'on', 'rules': {}})                                    # bad values = defaults

    def test_decide_golden_and_events(self):
        ev = []
        self.assertEqual(S.decide('storm', {'untried': False, 'wait': 77}), (False, 'storm', 77, 'stop'))
        self.assertEqual(S.decide('storm', {'untried': True, 'wait': 77, 'ev': ev, 'extra': {'server': 's3'}}),
                         (True, 'storm', None, 'golden'))
        self.assertEqual(ev, [{'code': C('OWN-STOP-OVERRIDE'), 'rule': 'storm', 'how': 'golden', 'server': 's3'}])
        self.assertEqual(S.decide('storm', {'ev': ev}, MASTER_OFF)[3], 'off')
        self.assertEqual(ev[-1]['code'], C('OWN-STOP-OFF'))
        self.assertEqual(S.decide('switch_hold', {'untried': True, 'wait': 5}), (False, 'switch_hold', 5, 'stop'))  # exempt
        self.assertEqual(S.may_switch_protocol({'untried_left': 2}), (False, S.GOLDEN, None))
        self.assertEqual(S.may_switch_protocol({'untried_left': 0}), (True, None, None))
        self.assertFalse(S.may_pause({'untried_left': 1, 'run': 5, 'check_after': 3})[0])
        self.assertTrue(S.may_pause({'untried_left': 0, 'run': 3, 'check_after': 3})[0])
        self.assertFalse(S.may_pause({'untried_left': 0, 'run': 3, 'check_after': 3}, MASTER_OFF)[0])
        self.assertEqual([S.next_wait('account_pause', k) for k in (1, 2, 4, 9)], [30, 60, 300, 300])
        self.assertEqual(S.next_wait('block_steps', 1, MASTER_OFF), 0)

    def test_codes_165_166(self):
        self.assertEqual([C('OWN-STOP-OVERRIDE'), C('OWN-STOP-OFF')], ['VPN-OWN-165', 'VPN-OWN-166'])
        self.assertEqual(ov_codes.CODES['VPN-OWN-166']['number'], '005-015-166')
        self.assertGreaterEqual(len(ov_codes.ROWS), 166)  # 167+ belong to later branches (fix/a12-73-ovpn-nomgmt: 167/168)

    def test_ovpn_tried_host_is_paced_untried_is_not(self):
        st = {'att': [95, 96, 97, 98, 99, 100], 'soft': {'h1': [1, 10]}}
        self.assertEqual(O.may_try(st, 'h1', 100)[:2], (False, C('OWN-ATTEMPT-STORM')))     # tried: the storm guard holds
        ev = []
        self.assertEqual(O.may_try(st, 'h2', 100, None, {'ev': ev}), (True, None, None))    # untried: overridden ...
        self.assertEqual([e['rule'] for e in ev], ['storm'])                                 # ... and named
        self.assertEqual(O.may_try(st, 'h1', 100, {'stops': MASTER_OFF}), (True, None, None))  # the rule off

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin_answers_the_same(self):
        cases = []
        for rid in S.ids():
            for cfg in (None, MASTER_OFF, {'stops': {'master': 'off', 'rules': {rid: True}}}):
                for untried in (False, True):
                    cases.append({'rid': rid, 'cfg': cfg, 'untried': untried})
        out = lua({'op': 'decide', 'cases': cases})
        py = []
        for c in cases:
            ev = []
            a = S.decide(c['rid'], {'untried': c['untried'], 'wait': 5, 'ev': ev}, c['cfg'])
            py.append([a[0], a[1], a[2], a[3], ev, S.active(c['rid'], c['cfg'])])
        self.assertEqual(norm(out['decide']), norm(json.loads(json.dumps(py))))
        self.assertEqual(norm(out['rules']), norm(json.loads(json.dumps(S.RULES))))         # the same table
        self.assertEqual(norm(out['summary']), norm(json.loads(json.dumps(S.summary(MASTER_OFF)))))
        st = {'att': [95, 96, 97, 98, 99, 100], 'soft': {'h1': [1, 10]}}
        self.assertEqual(norm(out['ovpn']), norm([list(O.may_try(st, 'h1', 100)), list(O.may_try(st, 'h2', 100))]))


# The stop constants that used to be scattered (a12-72e): their names / keys must not get a literal value outside ov_stops again
NAMES = ('HANDSHAKE_WAIT', 'DEAD_WAIT', 'GL_ROUTE_WAIT', 'GL_ROUTE_ALL', 'HEAL_MAX', 'CMD_TIMEOUT', 'GL_CMD_TIMEOUT', 'RESOLVE_BUDGET',
         'CONNECT_WAIT', 'PROBE_TRIES', 'CMD_TRIES', 'DEAD_PROBES', 'LATE', 'JUMP', 'JUMP_MAX', 'DEAD', 'TXNORX', 'AGING', 'STALE',
         'WARM_GAP', 'HS_FRESH', 'GATE_CONFIRM', 'GAP', 'CHAR_RETURN')
KEYS = ('fails_needed', 'all_dead_gl_after', 'wan_wait', 'handshake_wait', 'block_steps', 'strike_forget', 'return_after',
        'return_max', 'return_flap', 'return_reset', 'hold', 'budget_window', 'budget_optional', 'budget_return', 'restart_every', 'restart_wait',
        'budget_lane', 'dead_wait', 'account_sessions', 'attempts_per_min', 'check_after', 'first_total', 'warm_every',
        'warm_fresh', 'gl_watch', 'pending_wait', 'cool', 'silent_forget', 'hold_max', 'failed_memory', 'account_backoff',
        'auth_backoff', 'stop_wait', 'kill_pause', 'soft_backoff', 'soft_window', 'freeze', 'min_uptime', 'max_chain',
        'stable_uptime', 'round_pause')


class NoStopConstantOutside(unittest.TestCase):
    def scan(self, path, lua_file):
        bad = []
        bounds = False  # MIN_SETTING / MAX_SETTING: the lower / upper bounds of a user value, not a stop
        for i, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
            code = line.split('--')[0] if lua_file else line.split('  #')[0]
            if re.match(r'\s*(local )?(MIN_SETTING|MAX_SETTING)\s*=', code):
                bounds = True
            if not bounds:
                for n in NAMES:
                    if re.match(r'\s*(local |M\.)?%s\s*=\s*[-0-9{\[]' % n, code) or re.search(r'[;\s]M\.%s=[0-9{]' % n, code):
                        bad.append('%s:%d %s' % (path.name, i, line.strip()[:100]))
                for k in KEYS:
                    pat = (r'(?<![A-Za-z_.])%s=(\{\s*[0-9]|[0-9])' % k) if lua_file else (r"'%s':\s*[\[0-9]" % k)
                    if re.search(pat, code):
                        bad.append('%s:%d %s' % (path.name, i, line.strip()[:100]))
            if bounds and code.rstrip().endswith('}'):
                bounds = False
        return bad

    def test_grep_py_and_lua(self):
        bad = []
        for p in sorted((PKG / 'py').glob('ov_*.py')):
            if p.name != 'ov_stops.py':
                bad += self.scan(p, False)
        for p in sorted((PKG / 'lua').glob('ov_*.lua')):
            if p.name != 'ov_stops.lua':
                bad += self.scan(p, True)
        self.assertEqual(bad, [])


if __name__ == '__main__':
    unittest.main()
