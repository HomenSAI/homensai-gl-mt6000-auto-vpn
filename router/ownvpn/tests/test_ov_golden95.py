# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-95: the owner's golden rule for the pair's OpenVPN member while its untried hosts WAIT (stand -93, 27.11
walk_ovpn_golden83 --bridge off --keep 6: VPN-OWN-012 of the pair's dead WireGuard member t1 at 14702 while five untried OpenVPN
hosts only waited for the 120-s login gap), the independent review (Fable -95: F95G-01..06) and the owner's decisions of 27.11:
  1. bridge OFF: the OpenVPN carrier fails -> every distinct OpenVPN server first (each once, paced), the LAN waits (kill switch) also
     when WireGuard is ALIVE; only then WireGuard. The mirror (WG carrier -> every WG server first, then OpenVPN) holds as before.
  2. bridge ON: while OpenVPN waits for its pacing, WireGuard servers ARE tried; one that answers carries the LAN as a BRIDGE (VPN-OWN-175)
     and the OpenVPN walk goes on behind it to its end (every distinct IP once).
  no stall: an OpenVPN that cannot log in (the account pause VPN-OWN-111/113, every IP held) ends its walk at once: VPN-OWN-159 why=<code>.
TIME-DRIVEN: run_g95 = ov_ctl.decide + the OpenVPN executor policy on the REAL functions (ov_ovprof.pick, ov_ovpn.may_try / started /
soft_failed / auth_failed, ov_main.App.ovpn_waits / ovpn_ep, the daemon-restart memory App._ovhosts_out/_in), one tick = 1 s, an OpenVPN
attempt 10 s, a silent WG attempt 6 s; the same run on the Lua twin (ov_driver_golden95.lua) must give the same summary.
  G95-1  stand: bridge off, WG dead, 6 OpenVPN IPs: no WG action before the last OpenVPN attempt, every IP once, then WG; 159 why=tried
  G95-2  F95G-02: 20 IPs (19 x 120 s > failed_memory 1800 s): the walk ends (every IP once) and WG gets its turn
  G95-3  F95G-01: the account refuses (AUTH_FAILED): WG gets its turn at once, 159 why=VPN-OWN-111
  G95-4  decision 1: bridge off, WG ALIVE: the switch to t1 (034) only after the last OpenVPN IP
  G95-5  decision 2 / F95G-03: bridge on, WG dead and revived during the walk: WG walked in the gaps, VPN-OWN-175, the walk goes on
  G95-5b decision 2: bridge on, WG alive: VPN-OWN-175 at once (never the plain move), every IP walked behind the bridge
  G95-6  mirror: WG carrier, every WG server dead, OpenVPN alive, bridge off: every WG server first, then OpenVPN
  G95-7  F95G-06: a daemon restart in the middle of the walk: no IP twice
  G95-8  decide units: an untried PACING wait holds the other protocol; the account pause / a later round / server_first off do not;
         F95G-04 a bridge mark + bridge off holds, bridge on walks the bridge member
  G95-9  App.ovpn_waits names only an untried PACING wait (py and Lua)
Python is the reference; the Lua twin must answer alike."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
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
import ov_model  # noqa: E402
import ov_ovpn as O  # noqa: E402
import ov_ovprof as P  # noqa: E402
from test_ov_stops import model_owner  # noqa: E402
import test_ov_ctl80 as T80  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')
ATTEMPT, WG_SILENT = 10, 6


class _T:
    """a fake executor as ov_main keeps it (entry, idx, st, cfg, ep)"""
    def __init__(self, entry, cfg):
        self.entry, self.idx, self.st, self.cfg, self.ep = entry, 0, {}, cfg, None


def run_g95(spec, d):
    """spec: m (OpenVPN hosts = distinct IPs), kill 'ov' | 'wg' at `cut`, carrier 'v1' | 't1', wg_alive (server ids alive from the start),
    wg_back [t, sid] (a WG server answers from t), auth (the OpenVPN failures are refusals), restart (t of a daemon restart), cfg, ticks.
    -> summary {ov: [[t, host]], wg: [[t, do, sid, ok]], sw: [[t, tunnel, code, bridge]], walk: [[t, tunnel, why]], carrier}"""
    conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
    os.makedirs(conf, exist_ok=True)
    os.makedirs(ram, exist_ok=True)
    app = ov_main.App(conf, ram, out=lambda l: None)
    m = spec['m']
    ent = {'servers': [{'host': '10.8.0.%d' % i, 'port': 1194, 'proto': 'udp'} for i in range(1, m + 1)]}
    model = model_owner(10)
    model['channels'][0].update(active=spec.get('carrier', 'v1'), primary='t1')
    cfg = dict(spec.get('cfg') or {})
    ocfg = {}
    t = _T(ent, ocfg)
    app._ov = {'v1': t}
    st, now, cut, kill = {}, 0, spec.get('cut', 30), spec.get('kill', 'ov')
    wg_alive = set(spec.get('wg_alive') or [])
    carrying = True  # the OpenVPN process stands on host 0 (it carries / is ready)
    out = {'ov': [], 'wg': [], 'sw': [], 'walk': []}
    restarted = False
    while now < spec['ticks']:
        if spec.get('wg_back') and now >= spec['wg_back'][0]:
            wg_alive.add(spec['wg_back'][1])
        if kill == 'wg' and now >= cut:
            wg_alive = set()
        if spec.get('restart') is not None and not restarted and now >= spec['restart']:
            restarted = True  # the daemon restarts: the account's lists survive (their files), the executor is new
            app._ovhosts_out('v1', t)
            app = ov_main.App(conf, ram, out=lambda l: None)
            t2 = _T(ent, ocfg)
            t2.idx = t.idx
            t2.st = {k: t.st[k] for k in ('logins', 'last', 'unclean', 'account') if k in t.st}
            app._ovhosts_in('v1', t2)
            t = t2
            app._ov = {'v1': t}
            carrying = False
        tun = model['tunnels'][0]
        ov_ok = carrying and not (kill == 'ov' and now >= cut)
        wg_ok = tun['active'] in wg_alive
        app.ovpn_ep(st)
        nxt = P.pick(ent, t.idx, t.st, now, ocfg, ov_main._ovpn_epf(t))[0]
        w, f = app.ovpn_waits(now)
        # a12-112: + the -110 fact ovpn_untried (the daemon always gives it; a later round's wait is no reason of the walk end)
        facts = {'ovpn_next': {'v1': nxt is not None}, 'ovpn_wait': w, 'ovpn_fresh': f, 'ovpn_untried': app.ovpn_untried(now)}
        act, st = ov_ctl.decide(model, st, {'t1': {'ok': wg_ok}, 'v1': {'ok': ov_ok}}, now, cfg, None, facts)
        dt = 1
        do = act['do']
        if do == 'switch':
            st = ov_ctl.after(st, act, True, now, cfg)
            model = ov_model.switch_member(model, act['channel'], act['tunnel'])[0]
            out['sw'].append([now, act['tunnel'], act['code'], act.get('bridge')])
        elif do in ('server', 'restart') and act['tunnel'] == 'v1':
            if carrying and not ov_ok:  # ov_ovrun.Tunnel.switch: the host it died on is a failed one (once per process)
                t.st = O.soft_failed(t.st, ent['servers'][t.idx]['host'], now, ocfg, {'wan_up': True})[0]
                carrying = False
            idx = P.pick(ent, t.idx, t.st, now, ocfg, ov_main._ovpn_epf(t))[0]
            if idx is None:
                st = ov_ctl.after(st, act, False, now, cfg)
            else:
                h = ent['servers'][idx]['host']
                O.may_try(t.st, h, now, ocfg, {'ev': [], 'ep': t.ep})
                t.st = O.started(t.st, now, ocfg)
                st = ov_ctl.start_pending(st, act, now, cfg)
                t.idx = idx
                if spec.get('auth'):
                    t.st = O.auth_failed(t.st, h, now + ATTEMPT, ocfg, {'t0': now})[0]
                else:
                    t.st = O.soft_failed(t.st, h, now + ATTEMPT, ocfg, {'wan_up': True})[0]
                st = ov_ctl.resolve_pending(st, 'v1', False, now + ATTEMPT, cfg)[0]
                out['ov'].append([now, h])
                dt = ATTEMPT
        elif do in ('server', 'restart'):
            sid = act['server'] if do == 'server' else tun['active']
            ok = sid in wg_alive
            if act.get('optional') or act.get('fresh') or act.get('async'):
                if do == 'server':
                    model = ov_model.apply_server(model, 't1', act['server'])
                st = ov_ctl.start_pending(st, act, now, cfg)
            else:
                st = ov_ctl.after(st, act if ok else dict(act, silent=WG_SILENT, diag=C('OWN-HS-SILENT')), ok, now, cfg)
                if ok and do == 'server':
                    model = ov_model.apply_server(model, 't1', act['server'])
                dt = 1 if ok else WG_SILENT
            out['wg'].append([now, do, sid, ok])
        for e in st['ev']:
            if e['code'] == C('OWN-WALK-DONE'):
                out['walk'].append([now, e.get('tunnel'), e.get('why') or e.get('bridge') or ''])
        st['ev'] = []
        st = ov_ctl.prune(st, now, cfg)
        now += dt
    out['carrier'] = model['channels'][0]['active']
    return out


def run_lua(spec, d):
    case = {'spec': spec, 'conf': os.path.join(d, 'conf'), 'ram': os.path.join(d, 'ram')}
    os.makedirs(case['conf'], exist_ok=True)
    os.makedirs(case['ram'], exist_ok=True)
    r = subprocess.run([LUA, str(HERE / 'ov_driver_golden95.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True,
                       text=True, encoding='utf-8', timeout=600, env=dict(os.environ, OV_MAIN_LIB='1'))
    if r.returncode != 0 or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-1500:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


OFF = {'bridge': 'off', 'return_primary': 'never'}
ON = {'bridge': 'on', 'return_primary': 'never'}
SPECS = {
    'stand6': {'m': 6, 'cfg': OFF, 'ticks': 1300},
    'many16': {'m': 20, 'cfg': OFF, 'ticks': 3000},
    'auth': {'m': 6, 'cfg': OFF, 'auth': True, 'ticks': 700},
    'live_wg_off': {'m': 6, 'cfg': OFF, 'wg_alive': ['s1'], 'ticks': 1300},
    'bridge_on_revive': {'m': 6, 'cfg': ON, 'wg_back': [100, 's4'], 'ticks': 1300},
    'bridge_on_live': {'m': 6, 'cfg': ON, 'wg_alive': ['s1'], 'ticks': 1300},
    'mirror_wg': {'m': 3, 'cfg': OFF, 'carrier': 't1', 'kill': 'wg', 'wg_alive': ['s%d' % i for i in range(1, 11)], 'ticks': 400},
    'restart': {'m': 6, 'cfg': OFF, 'restart': 290, 'ticks': 1300},
}
_CACHE = {}


def res(name):
    if name not in _CACHE:
        with tempfile.TemporaryDirectory() as d:
            _CACHE[name] = json.loads(json.dumps(run_g95(SPECS[name], d)))
    return _CACHE[name]


def hosts(m):
    return ['10.8.0.%d' % i for i in range(1, m + 1)]


class TimeDriven(unittest.TestCase):
    maxDiff = None

    def walk_then_wg(self, r, m):
        """the FIRST PASS of the episode = the OpenVPN attempts until every IP was tried (10.8.0.1 = the one it died on); later rounds
        (a host's own 30-min hold over, not fresh) are allowed and run beside the other protocol"""
        want, seen, first = set(hosts(m)) - {'10.8.0.1'}, set(), []
        for x in r['ov']:
            if want <= seen:
                break
            first.append(x)
            seen.add(x[1])
        ips = [h for _t, h in first]
        self.assertEqual(len(ips), len(set(ips)), ips)                                   # no IP twice in the episode's walk
        self.assertEqual(seen, want, r['ov'])                                            # every IP
        last = first[-1][0]
        before = [x for x in r['wg'] if 30 <= x[0] < last + ATTEMPT]
        self.assertEqual(before, [], 'WG walked before the last OpenVPN attempt')
        return last

    def test_g95_1_stand_six_ips_then_wg(self):
        r = res('stand6')
        last = self.walk_then_wg(r, 6)
        self.assertTrue(r['wg'] and r['wg'][-1][0] >= last, r['wg'][-3:])                # WG gets its turn
        self.assertIn([v1 for _t, v1, why in r['walk'] if why == 'tried'], [['v1']])        # 159 tunnel=v1 why=tried, once
        gaps = [b[0] - a[0] for a, b in zip(r['ov'], r['ov'][1:])]
        self.assertTrue(all(g >= 120 for g in gaps), gaps)                               # paced by the login gap (from the starts)

    def test_g95_2_sixteen_ips_the_walk_ends(self):
        r = res('many16')
        last = self.walk_then_wg(r, 20)
        self.assertTrue([x for x in r['wg'] if last <= x[0] <= last + 300], 'WG never got its turn after %s' % last)

    def test_g95_3_a_refused_account_never_stalls(self):
        r = res('auth')
        self.assertTrue(r['ov'], r)
        first = r['ov'][0][0]
        self.assertTrue([x for x in r['wg'] if first <= x[0] <= first + 60], (first, r['wg'][:5]))   # WG at once after the refusal
        self.assertIn(C('OWN-OVPN-AUTH-PAUSE'), [why for _t, _v, why in r['walk']], r['walk'])

    def test_g95_4_bridge_off_live_wg_waits_for_every_ip(self):
        r = res('live_wg_off')
        last = self.walk_then_wg(r, 6)
        sw = [x for x in r['sw'] if x[0] >= 30]
        self.assertTrue(sw, r)
        self.assertEqual((sw[0][1], sw[0][2]), ('t1', C('OWN-CHANNEL-SWITCH')))
        self.assertGreaterEqual(sw[0][0], last + ATTEMPT)
        self.assertEqual(r['carrier'], 't1')

    def test_g95_5_bridge_on_wg_in_the_gaps_then_bridge_and_the_walk_goes_on(self):
        r = res('bridge_on_revive')
        ips = until_walk_end(r)  # a12-112 (critic H2): every IP once until the walk end 159 - which must be said
        self.assertEqual(len(ips), len(set(ips)), ips)
        self.assertEqual(sorted(set(ips) | {'10.8.0.1'}), sorted(hosts(6)))               # the walk went on to its end
        br = [x for x in r['sw'] if x[2] == C('OWN-BRIDGE')]
        self.assertTrue(br, r['sw'])
        self.assertEqual((br[0][1], br[0][3]), ('t1', 'start'))
        self.assertTrue([x for x in r['wg'] if 30 <= x[0] < 100], 'WG not walked in the gaps')          # F95G-03
        self.assertTrue([x for x in r['ov'] if x[0] > br[0][0]], 'the OpenVPN walk stopped at the bridge')
        self.assertEqual(r['carrier'], 't1')

    def test_g95_5b_bridge_on_live_wg_bridge_at_once_the_walk_goes_on(self):
        r = res('bridge_on_live')
        sw = [x for x in r['sw'] if x[0] >= 30]
        self.assertTrue(sw, r)
        self.assertEqual((sw[0][1], sw[0][2], sw[0][3]), ('t1', C('OWN-BRIDGE'), 'start'))  # not the plain move of L3
        ips = [h for t_, h in zip([x[0] for x in r['ov']], until_walk_end(r)) if t_ >= sw[0][0]]  # a12-112 (critic H2): until the 159
        self.assertEqual(len(ips), len(set(ips)), ips)
        self.assertEqual(sorted(set(ips) | {'10.8.0.1'}), sorted(hosts(6)), r['ov'])      # every IP behind the bridge
        self.assertEqual(r['carrier'], 't1')

    def test_g95_6_mirror_every_wg_server_first(self):
        r = res('mirror_wg')
        sw = [x for x in r['sw'] if x[0] >= 30]
        self.assertTrue(sw, r)
        self.assertEqual(sw[0][1], 'v1')
        tried = {x[2] for x in r['wg'] if 30 <= x[0] < sw[0][0] and x[1] == 'server'}
        self.assertEqual(tried | {'s1'}, {'s%d' % i for i in range(1, 11)}, r['wg'])

    def test_g95_7_a_daemon_restart_never_repeats_an_ip(self):
        r = res('restart')
        self.assertTrue([x for x in r['ov'] if x[0] < 290] and [x for x in r['ov'] if x[0] > 290], r['ov'])
        self.walk_then_wg(r, 6)

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin_alike(self):
        for name in sorted(SPECS):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as d:
                self.assertEqual(run_lua(SPECS[name], d), res(name))


GAP = [C('OWN-OVPN-LOGIN-GAP'), 215]
AUTH = [C('OWN-OVPN-AUTH-ACCOUNT'), 1900]


def case(wait, fresh, cfg=None, st=None, carrier='v1'):
    mo = model_owner(10)
    mo['channels'][0].update(active=carrier, primary='t1')
    facts = {'ovpn_next': {'v1': False}, 'ovpn_wait': {'v1': wait}}
    if fresh:
        facts['ovpn_fresh'] = {'v1': True}
    return {'model': mo, 'st': st or {'fails': {'t1': 2, 'v1': 2}}, 'probes': {'t1': {'ok': False}, 'v1': {'ok': False}}, 'now': 100,
            'cfg': dict({'bridge': 'off'}, **(cfg or {})), 'facts': facts}


def both(c):
    out = [('py', ov_ctl.decide(json.loads(json.dumps(c['model'])), json.loads(json.dumps(c['st'])), c['probes'], c['now'], c['cfg'],
                                None, c['facts'])[0])]
    if LUA:
        import test_ov_m72 as m72
        out.append(('lua', m72.lua(dict(c, op='decide'))))
    return out


class Decide(unittest.TestCase):
    def test_g95_8a_an_untried_pacing_wait_holds_the_other_protocol(self):
        for twin, a in both(case(GAP, True)):
            with self.subTest(twin=twin):
                self.assertEqual((a['do'], a['code'], a.get('retry_at'), a.get('rule'), a.get('all_dead')),
                                 ('none', C('OWN-OVPN-LOGIN-GAP'), 215, 'ovpn_login_gap', True))

    def test_g95_8b_account_pause_later_round_server_first_off_walk_wg(self):
        for c in (case(AUTH, True), case(GAP, False), case(GAP, True, {'server_first': 'off'}), case(GAP, True, {'bridge': 'on'})):
            for twin, a in both(c):
                with self.subTest(twin=twin, cfg=c['cfg'], wait=c['facts']['ovpn_wait'], fresh='ovpn_fresh' in c['facts']):
                    self.assertIn((a['do'], a['tunnel']), (('server', 't1'), ('restart', 't1')))

    def test_g95_8c_bridge_mark_off_holds_on_walks(self):
        # F95G-04: the LAN went to WG by a bridge (mark from=v1), WG died too, the walked OpenVPN channel only waits for its pacing
        st = {'fails': {'t1': 2, 'v1': 2}, 'bridge': {'from': 'v1', 'since': 50}}
        for cfg, want in (({'bridge': 'off'}, ('none', 'v1', C('OWN-OVPN-LOGIN-GAP'))), ({'bridge': 'on'}, ('server', 't1', None))):
            for twin, a in both(case(GAP, True, cfg, st, carrier='t1')):
                with self.subTest(twin=twin, cfg=cfg):
                    got = (a['do'], a.get('tunnel'), a['code'] if want[2] else None)
                    if want[0] == 'server':
                        self.assertIn(got[:2], (('server', 't1'), ('restart', 't1')))
                    else:
                        self.assertEqual(got, want)


def until_walk_end(r):
    """a12-112 (critic CRITIC-110-OUTAGE H2 / C1): the OpenVPN attempts up to the walk end of v1 (VPN-OWN-159, said once) - the walk's own
    round; the later rounds after it (every ovpn_fail_hold s since -112) are the reserve's maintenance. No walk end = a failure (C1)"""
    ends = [t for t, tun, _why in r['walk'] if tun == 'v1']
    assert ends, ('no VPN-OWN-159 of v1', r['walk'], r['ov'])
    return [h for t, h in r['ov'] if t <= ends[0]]


class Waits(unittest.TestCase):
    # [executor state, now, cfg] -> [ovpn_wait, ovpn_fresh] of v1: hosts 2/3 untried, held by the gap (fresh); every host failed before
    # and only the gap holds (a later round: a wait, not fresh); a free host (no wait); the account pause holds untried hosts (not fresh)
    ENTRY = {'servers': [{'host': '10.8.0.%d' % i, 'port': 1194, 'proto': 'udp'} for i in range(1, 4)]}
    WAITS = [[{'last': 95, 'logins': [95], 'soft': {'10.8.0.1': [1, 90]}, 'held': {'10.8.0.1': 2000}}, 100, {}],
             [{'last': 95, 'logins': [95], 'soft': {'10.8.0.%d' % i: [1, 50] for i in range(1, 4)}}, 100, {}],
             [{'logins': [0, 10]}, 100, {}],
             [{'account': {'n': 2, 'until': 400, 'last': 90, 'hosts': ['10.8.0.1'], 'acct': True}}, 100, {}]]
    WAITS_OUT = [[[C('OWN-OVPN-LOGIN-GAP'), 215], True], [[C('OWN-OVPN-LOGIN-GAP'), 215], None], [None, None],
                 [[C('OWN-OVPN-AUTH-ACCOUNT'), 400], None]]

    def test_g95_9_ovpn_waits_names_an_untried_pacing_wait(self):
        got = []
        with tempfile.TemporaryDirectory() as d:
            conf, ram = Path(d) / 'conf', Path(d) / 'ram'
            conf.mkdir()
            ram.mkdir()
            app = T80.app_py(str(conf), str(ram))
            for st, now, cfg in self.WAITS:
                app._ov = {'v1': type('T', (), {'entry': self.ENTRY, 'idx': 0, 'st': st, 'cfg': cfg})()}
                w, f = app.ovpn_waits(now)
                got.append([w.get('v1'), f.get('v1')])
                self.assertEqual(app.ovpn_wait(now), w)
            self.assertEqual(got, self.WAITS_OUT)
            if LUA:
                lua = T80.run_lua({'op': 'waits2', 'entry': self.ENTRY, 'steps': self.WAITS, 'conf': str(conf), 'ram': str(ram)})
                self.assertEqual(lua, self.WAITS_OUT, 'lua')


if __name__ == '__main__':
    unittest.main()
