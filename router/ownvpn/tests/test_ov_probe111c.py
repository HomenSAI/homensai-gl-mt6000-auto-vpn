# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 OpenVPN pre-auth liveness probe, part D (tests only; harness ov_probe111.py): the harness self-checks, the
provider that drops every probe, the lanes with an OpenVPN member and the walk rule itself (pending parts: see test_ov_probe111).
  PB-0  the probe hooks of ov_stateful110 change nothing: the run without the probe = the run of -110 (journal for journal)
  PB-1  the fake helper keeps the design's limits (<= 1 probe per host per 60 s, <= 4 in flight; a silent host lands after 3 s)
  PB-2  the provider drops every probe: calibration 'bad' -> the run equals the run without the probe EXACTLY (journal and logins); with a
        power cut in the walk (the calibration is RAM) never worse than without it
  PB-12 lanes with an OpenVPN member: (R) the lane's dead OpenVPN member gets its hosts probed; (B) the executor's pick of a lane skips
        fresh-dead hosts; the lane's WireGuard walk is the same with and without the probe facts
  PB-14 (A) the producer on the daemon's real model shape (OpenVPN members in model['openvpn']): its targets, the facts of the contract,
        the controller's request before the background, <= 1 probe per host per 60 s
  PB-13 (B) the walk rule itself (ov_ovprof.pick, both twins): fresh-dead skipped, stale-dead (> 600 s) / unknown / alive taken, a skip is
        never a try (ov_ovpn.tried stays false), calibration 'bad' = the facts of today"""
import copy
import json
import os
import subprocess
import tempfile
import unittest

import ov_probe111 as X
import ov_stateful110 as S
import ov_codes
import ov_ctl
import ov_ovpn as O
import ov_ovprof as P

C = ov_codes.code
_MEMO = {}


def cmp(name, sp, **opt):
    key = (name, json.dumps(opt, sort_keys=True))
    if key not in _MEMO:
        _MEMO[key] = X.compare(sp, **opt)
    return _MEMO[key]


NAMED = [('half', X.scn_half_dead), ('auth', X.scn_auth), ('cut', X.scn_powercut), ('alldead', X.scn_all_dead)]


def fmt(found):
    return [(x['rule'], x['t'], x['msg'][:150]) for x in found][:5]


class Harness(unittest.TestCase):
    maxDiff = None

    def test_pb0_hooks_change_nothing(self):
        for seed in (1, 2):
            sp = S.gen_spec(seed, ticks=400)
            self.assertEqual(S.run_spec(sp).journal, X.run_probe(sp).journal, seed)

    def test_pb1_the_fake_helper_keeps_the_limits(self):
        hosts = [{'host': '10.8.0.%d' % i, 'port': 1194, 'proto': 'udp'} for i in range(1, 9)]
        w = X.World({'v1': hosts}, {'on': True})
        alive = {'10.8.0.1', '10.8.0.2'}
        for up in range(0, 200):
            w.tick(up, up, lambda ip: ip in alive)
            f = w.facts({})
            f['ovprobe_req'].extend(h['host'] for h in hosts)  # a controller that asks for everything every tick
            w.asked(f, up, {h['host'] for h in hosts}, set())
            self.assertLessEqual(len(w.flight), X.MAX_CONC)
        last = {}
        for a, up, ip, _ans, kind, boot in w.log:
            if ip in last:
                self.assertGreaterEqual(up - last[ip], X.RATE_GAP, ip)
            last[ip] = up
        self.assertTrue(w.res['10.8.0.1']['alive'])
        self.assertFalse(w.res['10.8.0.5']['alive'])
        self.assertIsNone(w.res['10.8.0.5']['rtt_ms'])
        self.assertEqual(set(w.res), {h['host'] for h in hosts})  # 8 hosts at 4 in flight: all answered
        dead = [x for x in w.log if x[2] == '10.8.0.5']
        self.assertEqual(w.res['10.8.0.5']['at'], dead[-1][1] + X.TIMEOUT_UDP)
        w2 = X.World({'v1': hosts}, {'on': True, 'drops': ['v1']})
        self.assertTrue(w2.calibrate('v1', '10.8.0.1', 5, 5, lambda ip: True))  # alive for a login, silent for the probe -> 'bad'
        self.assertEqual(w2.cal, {'v1': 'bad'})
        self.assertEqual(w2.view(), {})  # a 'bad' tunnel's answers are absent from facts['ovprobe']


class Drops(unittest.TestCase):
    """PB-2: the provider drops every probe"""
    maxDiff = None

    def test_pb2_drops_equals_no_probe_exactly(self):
        for name, mk in (('half', X.scn_half_dead), ('alldead', X.scn_all_dead), ('auth', X.scn_auth)):
            for bridge in ('off', 'on'):
                bad, on, off = cmp('drops-' + name + bridge, mk(bridge), drops=['v1'])
                self.assertEqual(on.world.cal.get('v1'), 'bad', name)
                self.assertEqual([ln for ln in on.journal if not X._probe_line(ln)], off.journal, '%s bridge %s' % (name, bridge))
                self.assertEqual(on.attempts, off.attempts)
                self.assertEqual(bad, [])

    def test_pb2_drops_with_a_power_cut_never_worse(self):
        for bridge in ('off', 'on'):
            bad, on, _off = cmp('drops-cut' + bridge, X.scn_powercut(bridge), drops=['v1'])
            self.assertEqual(bad, [], bridge)
            self.assertEqual(fmt(X.judge_probe(on)), [])


# -- lanes with an OpenVPN member ------------------------------------------------------------------------------------------------------
def _lane_model():
    import ov_lane110 as L
    from test_ov_srv import entry, host
    m = L.model(3, 3)
    m['openvpn'][1] = entry('v2', [host('198.51.100.%d' % i, id='h%d' % i, country='de') for i in (4, 5, 6)])
    m['channels'][1]['active'] = 'v2'
    return m, copy.deepcopy(L.LANE_CFG)


def _lane_run(probe, ticks=60, alive_at=None):
    """the pair + the lane c2 carried by its OpenVPN member v2 that dies with every lane WireGuard server; -> (lane actions, asked IPs)"""
    m, lcfg = _lane_model()
    cfg = {'bridge': 'off', 'return_primary': 'never', 'fails_needed': 2, 'restart': 'on', 'attempts_per_min': 99, 'budget_lane': 99,
           'ovpn_probe': 'on' if probe else 'off', 'ovpn_probe_fresh': X.PROBE_FRESH}
    st, acts, asked = {}, [], []
    v2 = [h['host'] for h in m['openvpn'][1]['servers']]
    for up in range(ticks):
        probes = {'t1': {'ok': True}, 'v1': {'ok': True}, 't2': {'ok': False}, 'v2': {'ok': False}}
        facts = {'ovpn_next': {'v1': False, 'v2': True}, 'ovpn_wait': {}, 'ovpn_fresh': {}}
        if probe:
            res = {ip: {'alive': alive_at is not None and up >= alive_at and ip == v2[1], 'at': max(0, up - 2), 'rtt_ms': None,
                        'proto': 'udp', 'port': 1194} for ip in v2} if up >= 5 else {}
            facts.update(ovprobe=res, ovprobe_on=True, ovprobe_cal={'v2': 'ok', 'v1': 'ok'}, ovprobe_req=[])
            # reconcile -111 (part B's contract): ov_ctl has no list of the hosts - the daemon names a walking member's next untried hosts
            # without a fresh answer in facts ovpn_ahead (App.ovpn_probe_in / ov_ovprof.probe_ahead); here: the lane hosts not answered yet
            ah = [ip for ip in v2 if ip not in res]
            if ah:
                facts['ovpn_ahead'] = {'v2': ah}
        _a, st = ov_ctl.decide(m, st, probes, up, cfg, None, facts)
        la, st = ov_ctl.decide_lanes(m, st, probes, up, cfg, lcfg, None, facts)
        asked += list(facts.get('ovprobe_req') or [])
        if la.get('do') in ('server', 'restart', 'switch'):
            acts.append((up, la.get('do'), la.get('tunnel'), la.get('server')))
            if la['do'] == 'switch':
                st = ov_ctl.after(st, la, True, up, cfg)
            else:
                st = ov_ctl.start_pending(st, la, up, cfg)
                st, _ = ov_ctl.resolve_pending(st, la['tunnel'], False, up + 1, cfg)
        st['ev'] = []
        st = ov_ctl.prune(st, up, cfg)
    return acts, asked, v2


class Lanes(unittest.TestCase):
    maxDiff = None

    def test_pb12_lane_wireguard_walk_same_with_and_without_the_probe_facts(self):
        a_on, _asked, _v2 = _lane_run(True)
        a_off, _asked2, _v22 = _lane_run(False)
        self.assertEqual([x for x in a_on if x[2] == 't2'], [x for x in a_off if x[2] == 't2'])

    def test_pb12_lane_openvpn_member_gets_its_hosts_probed(self):
        _acts, asked, v2 = _lane_run(True)
        self.assertTrue(set(asked) & set(v2), asked)
        self.assertFalse([ip for ip in asked if ip.startswith('203.0.11')], asked)  # never a WireGuard server

    def test_pb12_lane_executor_skips_fresh_dead_hosts(self):
        m, _l = _lane_model()
        ent = m['openvpn'][1]
        ips = [h['host'] for h in ent['servers']]
        op = {ip: {'alive': False, 'at': 95, 'rtt_ms': None, 'proto': 'udp', 'port': 1194} for ip in ips}
        # integ -111: part B's contract - the executor's pick reads facts['probe'] = probe_view (ov_main._ovpn_epf / App.ovpn_probe_in)
        self.assertIsNone(P.pick(ent, 0, {}, 100, None, {'probe': P.probe_view(ent, op, 100, X.PROBE_FRESH, 'ok')})[0])
        op[ips[2]]['alive'] = True
        self.assertEqual(P.pick(ent, 0, {}, 100, None, {'probe': P.probe_view(ent, op, 100, X.PROBE_FRESH, 'ok')})[0], 2)


class Producer(unittest.TestCase):
    """PB-14 (A): the producer on the model the daemon really hands it. ov_main passes the controller's model to ov_ovprobed.facts / step,
    and there the OpenVPN members live in model['openvpn'] (ov_model / ov_ctl.ovpn_known / ov_stateful110.model_pair) - never in
    model['tunnels'] (WireGuard only). The probe targets must be found there, or the daemon probes nothing but its calibrations and the
    walk never sees an answer."""
    maxDiff = None

    def model(self):
        m = S.model_pair(3)
        m['openvpn'][0].update(servers=[{'host': '10.8.0.%d' % i, 'port': 1194, 'proto': 'udp'} for i in (1, 2, 3)], tls='auth')
        return m

    def test_pb14_targets_on_the_daemons_model(self):
        tg = X.OP.targets(self.model())
        self.assertEqual(sorted((t['ip'], t['tunnel']) for t in tg), [('10.8.0.%d' % i, 'v1') for i in (1, 2, 3)])
        self.assertFalse([t for t in tg if t['ip'].startswith('10.9.')])  # never a WireGuard server

    def test_pb14_facts_shape_of_the_contract(self):
        m = self.model()
        tg = [{'ip': h['host'], 'port': 1194, 'proto': 'udp', 'tunnel': 'v1'} for h in m['openvpn'][0]['servers']]  # the targets as meant
        cfg = {'ovpn_probe': 1, 'ovpn_probe_fresh': X.PROBE_FRESH}
        jobs, ps = X.OP.plan({}, tg, ['10.8.0.2'], [], 100, cfg, True)
        self.assertEqual(jobs[0]['ip'], '10.8.0.2')  # the controller's request before the background
        res = [dict(j, state='alive' if j['ip'] == '10.8.0.2' else 'dead', rtt_ms=40 if j['ip'] == '10.8.0.2' else None, dt=1 if j['ip'] == '10.8.0.2' else 3)
               for j in jobs]
        ps, _sm = X.OP.absorb(ps, res, 100, 104)
        f, on, cal = X.OP.facts_of(ps, tg, cfg)
        self.assertTrue(on)
        self.assertEqual(cal, {})
        self.assertEqual(set(f['10.8.0.2']), {'alive', 'at', 'rtt_ms', 'proto', 'port'})
        self.assertEqual((f['10.8.0.2']['alive'], f['10.8.0.2']['at'], f['10.8.0.2']['rtt_ms']), (True, 101, 40))
        # R2 critic M-2: ONE silent probe is no verdict (a lost UDP exchange) - unknown until a second silent probe in a row; refused at once
        self.assertNotIn('10.8.0.1', f)
        ps2, _sm = X.OP.absorb(ps, [_line('10.8.0.1', 'dead', 3)], 170, 174)
        f2 = X.OP.facts_of(ps2, tg, cfg)[0]
        self.assertEqual((f2['10.8.0.1']['alive'], f2['10.8.0.1']['at']), (False, 173))
        ps3, _sm = X.OP.absorb(ps, [_line('10.8.0.1', 'refused', 1)], 170, 174)
        self.assertIs(X.OP.facts_of(ps3, tg, cfg)[0]['10.8.0.1']['alive'], False)
        ps4, _sm = X.OP.absorb(ps2, [_line('10.8.0.1', 'alive', 1, rtt_ms=30)], 240, 244)
        ps4, _sm = X.OP.absorb(ps4, [_line('10.8.0.1', 'dead', 3)], 310, 314)
        self.assertNotIn('10.8.0.1', X.OP.facts_of(ps4, tg, cfg)[0])  # an answer breaks the streak
        jobs2, _ps = X.OP.plan(ps, tg, ['10.8.0.2'], [], 130, cfg, True)
        self.assertNotIn('10.8.0.2', [j['ip'] for j in jobs2])  # <= 1 probe per host per 60 s


def _line(ip, st, dt, **kw):
    """one line of the probe helper (ov_ovprobe.absorb input)"""
    return dict({'ip': ip, 'port': 1194, 'proto': 'udp', 'tunnel': 'v1', 'why': 'req', 'state': st, 'dt': dt}, **kw)


class WalkRule(unittest.TestCase):
    """PB-13: the probe in the executor's walk (ov_ovprof.pick) - and the Lua twin on the same inputs"""
    maxDiff = None

    ENT = {'id': 'v1', 'kind': 'ovpn', 'servers': [{'host': '10.8.0.%d' % i, 'port': 1194, 'proto': 'udp'} for i in range(1, 6)]}

    def facts(self, states, at=95, now=100):
        res = {}
        for i, s in enumerate(states):
            if s is not None:
                res['10.8.0.%d' % (i + 1)] = {'alive': s, 'at': at, 'rtt_ms': 30 if s else None, 'proto': 'udp', 'port': 1194}
        # integ -111: part B's contract - the executor's pick reads facts['probe'] = probe_view of the daemon's facts ovprobe (calibrated)
        v = P.probe_view(self.ENT, res, now, X.PROBE_FRESH, 'ok')
        return {'probe': v} if v is not None else None

    CASES = [
        # (name, cur, states of hosts 1..5 (None = no answer), now, the answer's time, expected index)
        ('fresh-dead skipped', 0, [None, False, False, True, None], 100, 95, 3),
        ('unknown is taken', 0, [None, None, False, False, None], 100, 95, 1),
        # integ -111: part B / DESIGN §2.2 - a fresh «alive» host goes first among the untried ones (before an unknown one)
        ('alive before unknown', 0, [None, None, False, True, None], 100, 95, 3),
        ('stale dead is taken', 0, [None, False, False, True, None], 800, 95, 1),
        ('all fresh-dead -> no login', 0, [None, False, False, False, False], 100, 95, None),
        ('alive first host', 0, [None, True, False, False, False], 100, 95, 1),
    ]

    def test_pb13_pick_skips_fresh_dead_only(self):
        for name, cur, states, now, at, want in self.CASES:
            st = {}
            got = P.pick(self.ENT, cur, st, now, None, self.facts(states, at, now))[0]
            self.assertEqual(got, want, name)
            for i, s in enumerate(states):
                self.assertFalse(O.tried(st, '10.8.0.%d' % (i + 1), now), name)  # a skip is never a try
        # no probe facts / calibration 'bad' (the daemon leaves the tunnel's answers out) = the walk of today
        self.assertEqual(P.pick(self.ENT, 0, {}, 100, None, {'ovprobe': {}, 'ovprobe_on': True})[0], P.pick(self.ENT, 0, {}, 100, None, None)[0])

    @unittest.skipUnless(S.LUA, 'lua5.1 missing (the gate image has it)')
    def test_pb13_lua_twin_same_pick(self):
        calls = [{'fn': 'pick', 'args': [self.ENT, cur, {}, now, None, self.facts(states, at, now)],
                  'out': list(P.pick(self.ENT, cur, {}, now, None, self.facts(states, at, now)))} for _n, cur, states, now, at, _w in self.CASES]
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'c.json')
            with open(path, 'w') as f:
                json.dump({'calls': calls}, f)
            r = subprocess.run([S.LUA, str(S.HERE / 'ov_driver_probe111.lua'), str(S.LIBLUA), path], capture_output=True, text=True,
                               encoding='utf-8', timeout=120, env=dict(os.environ, OV_MAIN_LIB='1'))
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        outs = json.loads(r.stdout.strip().splitlines()[-1])
        for c, lo in zip(calls, outs):
            self.assertEqual(S._norm(c['out']), S._norm(lo), c['args'][3:])


if __name__ == '__main__':
    unittest.main()
