# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-82: the bridge (ov_ctl.bridge_entry, decide/after) after the independent logic review of -81 (Fable,
private/fix-a1270/FABLE-LOGIC-REVIEW-a1281.ru.md). A small world simulator around ov_ctl.decide/after (the reviewer's approach): one
tick = 1 s; a synchronous WG attempt takes 1 s (answered) or 10 s (silent); an asynchronous one (ov_ctl.asynchronous) is applied at
once and judged by the probes; an OpenVPN host change is a job of `ovdt` s judged by the world at its end.
R6  the way back needs bridge_confirm s (ov_stops rule + setting, owner 26.11: 60 s; was the constant 10 s) and obeys switch_hold;
    bridge on + server_first off = VPN-OWN-253 once per failure (the bridge is not in effect).
L2  the bridge limiter: bridge_flap bridges from ONE server within bridge_flap_window (2 in 600 s) = the server flaps - it is left
    behind the bridge (strike + block, a normal server change), VPN-OWN-254; bridge_budget per bridge_window (3 per 3600 s) spent = the
    way back waits bridge_stable (300 s), VPN-OWN-255 (the reviewer's flap2/flap_s1: 80 LAN switches in 10 minutes on -81).
L7  the product's dead threshold fails_needed = 2 failed checks in a row (owner 02.12; 3 from owner 26.11; was 2: at 2 % lost probes 1.6 false bridges
    per hour, at 5 % 8.7); the pure controller's own default stays 2 (ov_stops.lib: the shared cases were built on it).
L8  a step of the walk behind a live bridge runs without waiting (ov_ctl.asynchronous): the tick stays 1 s, the bridge member's
    death is noticed by the normal health path; worst case «LAN on a dead bridge member while a live WG server exists» = fails_needed
    ticks + pending_wait s (measured here; -81: every attempt held the tick 10 s).
L12 the switch line of the bridge's way back carries bridge=back (175: bridge=start) - ov_ctl.switch_fields.
W1  (stand 26.11 walkstat80, bridge off: round 2 skipped s1-s5, round 3 left WireGuard 8 s after the carrier died with nine servers
    alive) every NEW failure episode walks every server of the protocol once (not switched off / removed by the owner); an earlier
    failure or block only orders the candidates (never failed first, recently failed last); a background handshake (148) clears the
    «known bad» mark. Bridge on: the same for the walk behind the bridge.
L3  the bridge starts only from the PRIMARY (or the member the owner chose): a reserve that carries legitimately (after VPN-OWN-159,
    after a boot with «hold the working channel») dies -> a plain move to the primary, nothing calls the LAN back to the reserve.
Python is the reference; the Lua twin (ov_driver_bridge82.lua) must answer alike."""
import json
import os
from pathlib import Path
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
from test_ov_stops import model_owner  # noqa: E402

LUA = shutil.which('lua5.1')
C = ov_codes.code
BASE = {'bridge': 'on', 'return_primary': 'never', 'pending_wait': 11}
ALL = ['s%d' % i for i in range(1, 11)]


def _async(act):
    f = getattr(ov_ctl, 'asynchronous', None)
    return f(act) if f else bool(act.get('optional') or act.get('fresh'))


def product():
    """The controller settings the daemon passes with the product defaults (ov_main.SETTINGS over CTL_KEYS) + the bridge on."""
    import ov_main
    return dict({k: ov_main.SETTINGS[k] for k in ov_main.CTL_KEYS}, bridge='on')


def resolve(spec):
    """'cfg': 'product' -> the product settings (JSON for the Lua twin too)."""
    if spec.get('cfg') == 'product':
        return dict(spec, cfg=dict(product(), **spec.get('cfg_extra', {})))
    return spec


def run_py(spec):
    spec = resolve(spec)
    """spec {'carrier', 'primary', 'cfg', 'ovdt' (s, default 15), 'phases': [{'alive': WG servers that answer | 'ALL', 'v1': bool,
    'ticks': n, 'next': bool, 'manual': member, 'okswitch': bool}]} (the last phase lasts to the end) -> rows
    [t, do, target, code, ok, bridge, events, mark from, carrier, retry_at, rule] + the final state."""
    model, st, now, rows, last, ovjob = model_owner(10), {}, 0, [], None, None
    model['channels'][0]['active'] = spec.get('carrier', 't1')
    model['channels'][0]['primary'] = spec.get('primary', 't1')
    cfg = dict(BASE, **spec.get('cfg', {}))
    ovdt = spec.get('ovdt', 15)
    wins, t = [], 0
    for ph in spec['phases']:
        wins.append((t, t + ph['ticks'], ph))
        t += ph['ticks']
    T = t
    kills, clears, dead = list(spec.get('kills') or []), list(spec.get('clears') or []), []
    while now < T:
        w = next(x[2] for x in wins if x[0] <= now < x[1])
        while clears and clears[0] <= now:  # the stand's walkstat test: every block removed at the end of a round
            clears.pop(0)
            dead = []
        while kills and kills[0] <= now:  # ... and the server that CARRIES now is blocked
            kills.pop(0)
            if model['tunnels'][0]['active'] not in dead:
                dead.append(model['tunnels'][0]['active'])
        alive = [x for x in (ALL if w['alive'] == 'ALL' else w['alive']) if x not in dead]
        a = model['tunnels'][0]['active']
        probes = {'t1': {'ok': a in alive}}
        mk = (spec.get('t1miss') or {}).get(str(now)) if a in alive else None  # a12-107: '0' a lost probe, 'x' tx without rx
        if mk in ('0', 'x'):  # ('p' = a passive answer: for the controller an answer like any other)
            probes['t1'] = dict({'ok': False}, **({'txnorx': True} if mk == 'x' else {}))
        if ovjob is not None:
            if now >= ovjob:
                st, _r = ov_ctl.resolve_pending(st, 'v1', bool(w['v1']), now, cfg)
                ovjob = None
                probes['v1'] = {'ok': bool(w['v1'])}
            else:
                st = ov_ctl.hold_pending(st, 'v1', now, cfg)
        else:
            probes['v1'] = {'ok': bool(w['v1'])}
        facts = {'ovpn_next': {'v1': w.get('next', True)}}
        if w.get('manual'):
            facts['manual'] = {'c1': w['manual']}
        act, st = ov_ctl.decide(model, st, probes, now, cfg, None, facts)
        ev = [d['code'] for d in act.get('dead_now') or []]
        ev += [e['code'] + (':%d' % e['tried'] if 'tried' in e else '') + ('/' + e['bridge'] if e.get('bridge') else '')
               for e in st['ev']]
        st['ev'] = []
        do, ok, dt, target = act['do'], None, 1, act.get('server') or act.get('tunnel')
        if do == 'switch':
            ok = w.get('okswitch', True)
            st = ov_ctl.after(st, act, ok, now, cfg)
            if ok:
                model = ov_model.switch_member(model, act['channel'], act['tunnel'])[0]
        elif do in ('server', 'restart') and act['tunnel'] == 'v1':
            st = ov_ctl.start_pending(st, dict(act, do='restart', server=None, rotate=(do == 'server')), now, cfg)
            ovjob = now + ovdt
        elif do in ('server', 'restart') and _async(act):
            if do == 'server':
                model = ov_model.apply_server(model, 't1', act['server'])
            st = ov_ctl.start_pending(st, act, now, cfg)
        elif do in ('server', 'restart'):
            ok = (act['server'] if do == 'server' else a) in alive
            a2 = act if ok else dict(act, silent=10, diag=C('OWN-HS-SILENT'), failed_now=True)
            st = ov_ctl.after(st, a2, ok, now, cfg)
            if ok and do == 'server':
                model = ov_model.apply_server(model, 't1', act['server'])
            dt = 1 if ok else 10
        ev += [e['code'] + ('/' + e['bridge'] if e.get('bridge') else '') for e in st['ev']]
        st['ev'] = []
        note = [act['code'], act.get('retry_at'), act.get('rule')]
        if do != 'none' or ev or note != last:
            rows.append([now, do, target, act['code'], ok, act.get('bridge'), ev, (st.get('bridge') or {}).get('from'),
                         model['channels'][0]['active'], act.get('retry_at'), act.get('rule')])
        last = note
        st = ov_ctl.prune(st, now, cfg)
        now += dt
    return {'rows': rows, 'carrier': model['channels'][0]['active'], 'server': model['tunnels'][0]['active'],
            'bridge': (st.get('bridge') or {}).get('from'), 'failed': sorted((st.get('failed_at') or {}).get('t1') or {})}


def run_lua(spec):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_bridge82.lua'), str(LIBLUA)], input=json.dumps({'spec': resolve(spec), 'base': BASE}),
                       capture_output=True, text=True, encoding='utf-8', timeout=300, env=dict(os.environ, OV_MAIN_LIB='1'))
    if r.returncode != 0 or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-1500:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


def ph(alive, v1, ticks, **kw):
    return dict({'alive': alive, 'v1': v1, 'ticks': ticks}, **kw)


def blips(period, down, t0=30, end=1800, alive_down=(), up='ALL'):
    """phases: the WG servers (alive_down = the ones that stay up during a blip) go silent `down` s every `period` s from t0."""
    out, t = [ph(up, True, t0)], t0
    while t < end:
        out += [ph(list(alive_down), True, down), ph(up, True, period - down)]
        t += period
    return out


def stand_rounds(bridge, gap2=330, gap3=390):
    """The stand's walkstat test (26.11): the CARRYING WG server is blocked every 35 s, 10 times (every server once, then the other
    protocol); 60 s after the 10th block every block is removed and the return policy brings the LAN back to WG; the next round
    starts gap s later. -> (spec, [round starts])."""
    k1 = [30 + 35 * i for i in range(10)]
    c1 = k1[-1] + 60
    k2 = [c1 + gap2 + 35 * i for i in range(10)]
    c2 = k2[-1] + 60
    k3 = [c2 + gap3 + 35 * i for i in range(10)]
    return ({'cfg': 'product', 'cfg_extra': {'bridge': bridge, 'return_primary': 'always'}, 'kills': k1 + k2 + k3,
             'clears': [c1, c2, k3[-1] + 60], 'phases': [ph('ALL', True, k3[-1] + 200)]}, [k1[0], k2[0], k3[0]])


def round_walks(r, starts):
    """Per round: (the WG servers attempted from the round start to its walk end, the walk end event) - the walk end is the first
    VPN-OWN-159 of t1 after the round start."""
    out = []
    for t0 in starts:
        end = next((x for x in r['rows'] if x[0] >= t0 and any(e.startswith(C('OWN-WALK-DONE')) for e in x[6])), None)
        t1 = end[0] if end else 10 ** 9
        tried = [x[2] for x in r['rows'] if t0 <= x[0] <= t1 and x[1] == 'server' and x[2] != 'v1']
        out.append((tried, [e for e in end[6] if e.startswith(C('OWN-WALK-DONE'))] if end else None))
    return out


def switches(r):
    """[(t, to, code, bridge)] of the LAN switches that succeeded."""
    return [(x[0], x[2], x[3], x[5]) for x in r['rows'] if x[1] == 'switch' and x[4]]


SPECS = {
    # L3 sequence 1 (the reviewer's boot_rev): the saved carrier is the OpenVPN reserve (after an earlier 159, «hold the working
    # channel»); at the boot the WG primary answers at once, OpenVPN connects after 20 s
    'boot-rev': {'carrier': 'v1', 'ovdt': 20, 'phases': [ph('ALL', False, 20), ph('ALL', True, 100)]},
    'boot-rev-always': {'carrier': 'v1', 'ovdt': 20, 'cfg': {'return_primary': 'always'},
                        'phases': [ph('ALL', False, 20), ph('ALL', True, 380)]},
    # L3 sequence 2 (rev_run): the reserve carries, its host dies, the next host answers; WG fine
    'rev-run': {'carrier': 'v1', 'ovdt': 20, 'phases': [ph('ALL', True, 30), ph('ALL', False, 30), ph('ALL', True, 140)]},
    # the owner chose the reserve (manual.json): ITS failure may bridge - the way back is to the member the owner chose
    'held-reserve': {'carrier': 'v1', 'ovdt': 20, 'phases': [ph('ALL', True, 30, manual='v1'), ph('ALL', False, 30, manual='v1'),
                                                             ph('ALL', True, 140, manual='v1')]},
    # the primary's failure still bridges: s1 dies for good, the others live
    's1-dies': {'phases': [ph('ALL', True, 30), ph(ALL[1:], True, 90)]},
    's1-dies-10': {'cfg': {'bridge_confirm': 10}, 'phases': [ph('ALL', True, 30), ph(ALL[1:], True, 90)]},
    's1-dies-sf-off': {'cfg': {'server_first': 'off'}, 'phases': [ph('ALL', True, 30), ph(ALL[1:], True, 90)]},
    # L2: only s1 flaps (2 s every 90 s; the threshold pinned at 2 here, item L7 changes the default): the way back succeeds each time
    'flap-s1': {'cfg': {'fails_needed': 2}, 'phases': blips(90, 2, alive_down=ALL[1:])},
    'flap-s1-off': {'cfg': {'fails_needed': 2, 'stops': {'master': 'on', 'rules': {'bridge_flap': False, 'bridge_budget': False}}},
                    'phases': blips(90, 2, alive_down=ALL[1:])},
    # L2: the whole WG path blips 2 s every 90 s: the flap rule moves server by server, the budget then holds the LAN on OpenVPN
    'flap-path': {'cfg': {'fails_needed': 2}, 'phases': blips(90, 2)},
    # the reviewer's flap2 / flap_s1 (2 s every 15 s for 10 minutes)
    'rev-flap2': {'cfg': {'fails_needed': 2}, 'phases': blips(15, 2, end=630) + [ph('ALL', True, 10)]},
    'rev-flap-s1': {'cfg': {'fails_needed': 2}, 'phases': blips(15, 2, end=630, alive_down=ALL[1:]) + [ph('ALL', True, 10)]},
    # L7: the product settings (ov_main.SETTINGS -> CTL_KEYS): two lost checks in a row are no verdict any more, three are
    'lost1-product': {'cfg': 'product', 'phases': [ph('ALL', True, 30), ph([], True, 1), ph('ALL', True, 100)]},  # a12-112: default 2
    'lost2-product': {'cfg': 'product', 'phases': [ph('ALL', True, 30), ph([], True, 2), ph('ALL', True, 100)]},
    'lost3-product': {'cfg': 'product', 'phases': [ph('ALL', True, 30), ph([], True, 3), ph('ALL', True, 100)]},
    # L8: WG dies (only s9 lives), the bridge carries, OpenVPN dies at t=60 while the walk goes on behind it (product settings)
    'member-dies': {'cfg': 'product', 'phases': [ph('ALL', True, 30), ph(['s9'], True, 30), ph(['s9'], False, 150)]},
    # the carrier blips 3 s: the way back with bridge_confirm 1 s still waits switch_hold (10 s) after the bridge started
    'stand-off': stand_rounds('off')[0],
    'stand-on': stand_rounds('on')[0],
    'blip-hold': {'cfg': {'bridge_confirm': 1}, 'phases': [ph('ALL', True, 30), ph([], True, 3), ph('ALL', True, 40)]},
    # a12-84 F83-05 (Fable -83): four outages of the whole WG path (the fourth bridge finds the budget 3/h spent, VPN-OWN-255), then
    # ONE lost check every 200 s (never dead: fails_needed 3) - on -83 the LAN stayed on the bridge to the end (never 300 s unbroken)
    'stable-loss': {'cfg': 'product', 'phases': [ph('ALL', True, 30)] + [p for _ in range(4) for p in (ph([], True, 8), ph('ALL', True, 150))]
                    + [p for _ in range(18) for p in (ph([], True, 1), ph('ALL', True, 199))]},
    # ... and the same with three lost checks in a row every 200 s (dead each time: the calm window starts again, the LAN stays)
    'stable-dead': {'cfg': 'product', 'phases': [ph('ALL', True, 30)] + [p for _ in range(4) for p in (ph([], True, 8), ph('ALL', True, 150))]
                    + [p for _ in range(9) for p in (ph([], True, 3), ph('ALL', True, 197))]},
}


class Bridge82(unittest.TestCase):
    def test_l3_boot_with_the_reserve_saved_moves_once(self):
        # Fable -81 L3 (reproduced on -81: 175 to t1 at second 1, 034 bridge=back to v1 at second 32): exactly ONE switch, to the
        # primary, never back to the reserve; with return_primary=always no third switch either
        for name in ('boot-rev', 'boot-rev-always'):
            with self.subTest(name=name):
                r = run_py(SPECS[name])
                self.assertEqual([(x[1], x[2], x[3]) for x in switches(r)], [('t1', C('OWN-CHANNEL-SWITCH'), None)], r['rows'])
                self.assertEqual((r['carrier'], r['bridge']), ('t1', None))

    def test_l3_the_reserve_host_dies_plain_move(self):
        # a12-95: SUPERSEDED for this case by the owner's decision 2 of 27.11 (bridge on: a reserve OpenVPN carrier that worked and died
        # with hosts left -> the live WG carries as a BRIDGE (VPN-OWN-175), the OpenVPN walk goes on behind it, its answer = the way back);
        # the plain move of L3 stays for a reserve that never answered (boot-rev above) or has nothing left (test_ov_golden95)
        r = run_py(SPECS['rev-run'])
        self.assertEqual([(x[1], x[2], x[3]) for x in switches(r)], [('t1', C('OWN-BRIDGE'), 'start'), ('v1', C('OWN-CHANNEL-SWITCH'), 'back')],
                         r['rows'])
        self.assertEqual(r['carrier'], 'v1')

    def test_l3_the_owners_choice_may_bridge(self):
        r = run_py(SPECS['held-reserve'])
        self.assertEqual([(x[1], x[3]) for x in switches(r)], [('t1', 'start'), ('v1', 'back')], r['rows'])
        self.assertEqual(r['carrier'], 'v1')

    def test_l3_the_primary_still_bridges(self):
        r = run_py(SPECS['s1-dies'])
        self.assertEqual([(x[1], x[3]) for x in switches(r)], [('v1', 'start'), ('t1', 'back')], r['rows'])
        self.assertEqual((r['carrier'], r['server']), ('t1', 's2'))

    def test_l3_bridge_entry_table(self):
        # the ONE decision: (carrier, primary, member, held, untried) -> answer; bridge off / server_first off -> None
        on = ov_ctl._cfg(dict(BASE))
        rows = [('t1', 't1', 'v1', False, True, 'start'), ('t1', 't1', 'v1', False, False, None),
                ('v1', 't1', 't1', False, True, 'plain'), ('v1', 't1', 't1', False, False, 'plain'),
                ('v1', 't1', 't1', True, True, 'start'), ('v1', 't1', 'v2', False, True, None)]
        for car, pri, mem, held, unt, want in rows:
            self.assertEqual(ov_ctl.bridge_entry({}, on, 0, car, pri, mem, held, lambda: unt), want, (car, mem, held, unt))
        for k, v in (('bridge', 'off'), ('server_first', 'off')):
            self.assertIsNone(ov_ctl.bridge_entry({}, ov_ctl._cfg(dict(BASE, **{k: v})), 0, 't1', 't1', 'v1', False, lambda: True))

    def test_r6_the_way_back_waits_bridge_confirm(self):
        # Fable -81 R6/L13: the 10 s were a constant outside ov_stops; now the rule / setting bridge_confirm (default 60 s)
        d = {}
        for name in ('s1-dies', 's1-dies-10'):
            sw = switches(run_py(SPECS[name]))
            self.assertEqual([x[3] for x in sw], ['start', 'back'], name)
            d[name] = sw[1][0] - sw[0][0]
        self.assertEqual(d['s1-dies'] - d['s1-dies-10'], 60 - 10, d)

    def test_r6_bridge_confirm_is_a_named_setting(self):
        import ov_stops
        r = ov_stops.rule('bridge_confirm')
        self.assertEqual((r['value'], r['switchable'], r['safety']), (60, False, False))
        self.assertEqual(ov_ctl._cfg({})['bridge_confirm'], 60)
        self.assertEqual(ov_ctl._cfg({'bridge_confirm': 0})['bridge_confirm'], 60)   # never 0: the F79-2 old-handshake way back
        self.assertEqual(ov_ctl._cfg({'bridge_confirm': 25})['bridge_confirm'], 25)

    def test_r6_the_way_back_obeys_switch_hold(self):
        sw = switches(run_py(SPECS['blip-hold']))
        self.assertEqual([x[3] for x in sw], ['start', 'back'])
        self.assertGreaterEqual(sw[1][0] - sw[0][0], ov_ctl._cfg({})['hold'])

    def test_r6_server_first_off_says_the_bridge_is_not_in_effect(self):
        r = run_py(SPECS['s1-dies-sf-off'])
        evs = [e for x in r['rows'] for e in x[6]]
        self.assertEqual(evs.count(C('OWN-BRIDGE-INACTIVE')), 1, r['rows'])
        self.assertEqual([(x[1], x[2], x[3]) for x in switches(r)], [('v1', C('OWN-CHANNEL-SWITCH'), None)])

    def test_l2_a_flapping_server_is_left(self):
        r = run_py(SPECS['flap-s1'])
        sw = switches(r)
        self.assertEqual([x[3] for x in sw], ['start', 'back', 'start', 'back'], r['rows'])      # two bridges from s1, then never again
        flap = [x for x in r['rows'] if C('OWN-BRIDGE-FLAP') in x[6]]
        self.assertEqual(len(flap), 1)
        self.assertEqual(flap[0][0], sw[2][0])                                                   # said at the second bridge's start
        srv = [x for x in r['rows'] if x[1] == 'server' and x[0] > sw[2][0]]
        self.assertEqual((srv[0][2], srv[0][5]), ('s2', 'walk'))                                 # the normal change behind the bridge
        self.assertEqual((r['carrier'], r['server'], r['bridge']), ('t1', 's2', None))
        off = switches(run_py(SPECS['flap-s1-off']))                                             # the rules off = back to s1 every time
        self.assertGreaterEqual(len(off), 30)

    def test_l2_the_bridge_budget_holds_the_lan_on_the_other_protocol(self):
        r = run_py(SPECS['flap-path'])
        sw = switches(r)
        budget = [x for x in r['rows'] if C('OWN-BRIDGE-BUDGET') in x[6]]
        self.assertEqual(len(budget), 1, r['rows'])
        self.assertEqual([x[3] for x in sw if x[0] >= budget[0][0]], ['start'])                 # no way back while the path flaps
        self.assertEqual(len([x for x in sw if x[3] == 'start']), ov_ctl._cfg({})['bridge_budget'] + 1)
        self.assertEqual(r['carrier'], 'v1')
        self.assertLessEqual(len(sw), 8)

    def test_f83_05_a_single_lost_check_never_keeps_the_lan_on_the_bridge(self):
        # a12-84 F83-05: with the budget spent the way back waits bridge_stable (300 s) WITHOUT A DEATH of the walked member (the
        # carrier's loss rule: fails_needed misses in a row), and the last bridge_confirm (60 s) unbroken answers as always
        r = run_py(SPECS['stable-loss'])
        sw = switches(r)
        budget = [x for x in r['rows'] if C('OWN-BRIDGE-BUDGET') in x[6]]
        self.assertEqual(len(budget), 1, r['rows'])
        back = [x for x in sw if x[0] > budget[0][0]]
        self.assertEqual([(x[1], x[3]) for x in back], [('t1', 'back')], r['rows'])            # -83: no way back for 3600 s
        self.assertGreaterEqual(back[0][0] - budget[0][0], ov_ctl._cfg({})['bridge_stable'])   # the calm window holds
        self.assertLess(back[0][0] - budget[0][0], ov_ctl._cfg({})['bridge_stable'] + 120)
        self.assertEqual((r['carrier'], r['bridge']), ('t1', None))
        d = run_py(SPECS['stable-dead'])                                                          # a death restarts the window
        budget = [x for x in d['rows'] if C('OWN-BRIDGE-BUDGET') in x[6]]
        self.assertEqual([x for x in switches(d) if x[0] > budget[0][0]], [], d['rows'])
        self.assertEqual(d['carrier'], 'v1')

    def test_f83_05_the_calm_window_is_kept_in_the_state(self):
        st = ov_ctl._st({'bridge': {'from': 't1', 'since': 100, 'stable': True, 'up': 120}})
        self.assertEqual(st['bridge'], {'from': 't1', 'since': 100, 'stable': True, 'up': 120})
        self.assertNotIn('up', ov_ctl._st({'bridge': {'from': 't1', 'since': 100, 'up': 'x'}})['bridge'])

    def test_l2_the_reviewers_flap_cases(self):
        # -81: 80 LAN switches in 10 minutes, 0 server changes (flap2); t1 stayed on s1 (flap_s1)
        for name in ('rev-flap2', 'rev-flap-s1'):
            with self.subTest(name=name):
                r = run_py(SPECS[name])
                self.assertLessEqual(len(switches(r)), 4, r['rows'])
        self.assertNotEqual(run_py(SPECS['rev-flap-s1'])['server'], 's1')

    def test_l2_bridge_limits_table(self):
        cfg = ov_ctl._cfg(dict(BASE))
        s = {'brh': [[100, 't1', 's1'], [400, 't1', 's2'], [500, 't1', 's1']]}
        self.assertEqual(ov_ctl.bridge_limits(s, cfg, 600, 't1', 's1'), ('s1', 3, True, 3))
        self.assertEqual(ov_ctl.bridge_limits(s, cfg, 750, 't1', 's1'), ('s1', 2, True, 3))   # 100 is out of the 600 s window
        self.assertEqual(ov_ctl.bridge_limits(s, cfg, 4200, 't1', 's1'), (None, 1, False, 0))
        self.assertEqual(ov_ctl.bridge_limits(s, cfg, 600, 'v1', ''), (None, 1, True, 3))      # OpenVPN: never «left» here
        off = ov_ctl._cfg(dict(BASE, stops={'master': 'off'}))
        self.assertEqual(ov_ctl.bridge_limits(s, off, 600, 't1', 's1'), (None, 3, False, 3))

    def test_l7_the_product_needs_two_lost_checks(self):
        # a12-112 (owner 02.12 14:00): the default is 2 (a server failure seen in ~15 s instead of ~25 s); 3 from 26.11 to 02.12
        import ov_main
        import ov_stops
        self.assertEqual((ov_stops.val('fails_needed'), ov_main.SETTINGS['fails_needed'], ov_stops.lib('fails_needed')), (2, 2, 2))
        self.assertEqual(ov_ctl._cfg(product())['fails_needed'], 2)
        self.assertEqual(switches(run_py(SPECS['lost1-product'])), [])
        self.assertEqual([x[3] for x in switches(run_py(SPECS['lost2-product']))], ['start', 'back'])
        self.assertEqual([x[3] for x in switches(run_py(SPECS['lost3-product']))], ['start', 'back'])

    def test_l8_the_bridge_members_death_is_seen_while_walking(self):
        r = run_py(SPECS['member-dies'])
        cfg = ov_ctl._cfg(product())
        dead_v1 = 60
        seen = next(x[0] for x in r['rows'] if x[0] >= dead_v1 and C('OWN-PROBE-FAIL') in x[6])
        self.assertLessEqual(seen - dead_v1, cfg['fails_needed'], r['rows'])   # the bridge member's death seen by the health path
        sw = [x for x in switches(r) if x[0] >= dead_v1]
        self.assertTrue(sw and sw[0][1] == 't1', r['rows'])                    # then the rest of the WG walk (M2) finds s9: back
        walk = [x for x in r['rows'] if x[1] == 'server' and x[5] == 'walk' and x[0] < dead_v1]
        self.assertTrue(walk and all(x[4] is None for x in walk), walk)    # applied without a wait (judged by the probes)
        self.assertEqual((r['carrier'], r['server']), ('t1', 's9'))

    def test_l8_asynchronous_table(self):
        f = ov_ctl.asynchronous
        self.assertEqual([f({'optional': True}), f({'fresh': True}), f({'bridge': 'walk', 'all_dead': False}),
                          f({'bridge': 'walk', 'all_dead': True}), f({'all_dead': False}), f({})], [True, True, True, False, False, False])

    ACTS = [{'code': C('OWN-CHANNEL-SWITCH'), 'channel': 'c1', 'tunnel': 't1', 'from': 'v1', 'bridge': 'back'},
            {'code': C('OWN-BRIDGE'), 'channel': 'c1', 'tunnel': 'v1', 'from': 't1', 'bridge': 'start'},
            {'code': C('OWN-CHANNEL-SWITCH'), 'channel': 'c1', 'tunnel': 't1', 'from': 'v1'},
            {'code': C('OWN-RETURN-PRIMARY'), 'channel': 'c1', 'tunnel': 't1', 'from': 'v1', 'optional': True}]
    WANT = ['VPN-OWN-034 channel=c1 to=t1 from=v1 phase=COMMITTED bridge=back',
            'VPN-OWN-175 channel=c1 to=v1 from=t1 phase=COMMITTED bridge=start',
            'VPN-OWN-034 channel=c1 to=t1 from=v1 phase=COMMITTED',
            'VPN-OWN-063 channel=c1 to=t1 from=v1 phase=COMMITTED']

    def test_l12_the_way_back_line_says_bridge_back(self):
        import ov_journal
        self.assertEqual([ov_journal.line(a['code'], ov_ctl.switch_fields(a, 'COMMITTED')) for a in self.ACTS], self.WANT)
        if LUA:
            r = subprocess.run([LUA, str(HERE / 'ov_driver_bridge82.lua'), str(LIBLUA)], input=json.dumps({'op': 'fields', 'acts': self.ACTS}),
                               capture_output=True, text=True, encoding='utf-8', timeout=60)
            self.assertEqual(json.loads(r.stdout.strip().splitlines()[-1]), self.WANT, r.stderr[-500:])

    def test_w1_every_new_episode_walks_every_server(self):
        for bridge in ('off', 'on'):
            with self.subTest(bridge=bridge):
                spec, starts = stand_rounds(bridge)
                r = run_py(spec)
                for k, (tried, end) in enumerate(round_walks(r, starts)):
                    self.assertEqual(len(set(tried)), 9, (bridge, k + 1, tried))       # every server but the dead carrier, once ...
                    self.assertEqual(len(tried), len(set(tried)), (bridge, k + 1, tried))
                    self.assertEqual(end, [C('OWN-WALK-DONE') + ':10' + ('/end' if bridge == 'on' else '')], (bridge, k + 1))
                    t_end = next(x[0] for x in r['rows'] if x[0] >= starts[k] and C('OWN-WALK-DONE') + ':10' in ''.join(x[6]))
                    moved = [x for x in switches(r) if starts[k] <= x[0] < t_end and x[1] == 'v1' and x[3] != 'start']
                    self.assertEqual(moved, [], (bridge, k + 1))                          # ... before the other protocol

    def test_w1_walk_fresh_is_a_named_setting(self):
        import ov_stops
        r = ov_stops.rule('walk_fresh')
        self.assertEqual((r['value'], r['switchable']), (120, False))
        self.assertEqual(ov_ctl._cfg({'walk_fresh': 0})['walk_fresh'], 120)

    def test_w1_a_background_answer_clears_the_known_bad_mark(self):
        st = {'failed_at': {'t1': {'s3': 100, 's4': 100}}, 'blocked': {'s3': 2000}, 'strikes': {'s3': [1, 100]}}
        s = ov_ctl.warm_note(st, 's3', True, 200, {})
        got = {'failed': {k: sorted(v) for k, v in (s.get('failed_at') or {}).items()}, 'blocked': sorted(s['blocked']),
               'strikes': sorted(s['strikes'])}
        self.assertEqual(got, {'failed': {'t1': ['s4']}, 'blocked': [], 'strikes': []})
        if LUA:
            r = subprocess.run([LUA, str(HERE / 'ov_driver_bridge82.lua'), str(LIBLUA)],
                               input=json.dumps({'op': 'warm', 'st': st, 'sid': 's3', 'ok': True, 'now': 200}),
                               capture_output=True, text=True, encoding='utf-8', timeout=60)
            self.assertEqual(json.loads(r.stdout.strip().splitlines()[-1]), got, r.stderr[-500:])

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin_alike(self):
        for name, spec in sorted(SPECS.items()):
            with self.subTest(name=name):
                self.assertEqual(run_lua(spec), json.loads(json.dumps(run_py(spec))))


if __name__ == '__main__':
    unittest.main()
