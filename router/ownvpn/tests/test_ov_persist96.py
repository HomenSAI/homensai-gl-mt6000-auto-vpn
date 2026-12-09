# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-96: the walk memory on flash (ov_persist + ov_main.App.walk_restore / walk_save / walk_reage / walk_wan /
walk_freeze; owner 27.11 ~16:40 «чтобы информация сохранялась и не терялась при прерываниях»). Design: private/fix-a1270/
DESIGN-96-PERSIST-STATE.ru.md.
TIME-DRIVEN: run_p96 = the golden-rule simulation of test_ov_golden95 (ov_ctl.decide + the OpenVPN executor policy on the REAL functions,
one tick = 1 s, an OpenVPN attempt 10 s, a silent WG attempt 6 s) PLUS the real App methods of the tick (walk_save after every tick into a
real <conf>/walk-state.json, walk_freeze / walk_reage before prune, walk_wan after decide) and a POWER CUT: the RAM directory is wiped, the
boot id changes, the uptime clock starts again, the flash files stay (walk-state.json, the account's login list) and a new App restores them
(walk_restore, _ovhosts_in). Times in the summary are TRUE times (the pace is checked across the cut). The same run on the Lua twin
(ov_driver_persist96.lua) must give the same summary.
  P96-1  reboot mid-walk of the OpenVPN carrier (6 IPs, bridge off, WG dead): no IP twice in the episode's walk across the cut, the login
         gap (120 s between the starts) holds across the cut, VPN-OWN-333 clock=unknown, WG only after the last IP
  P96-2  reboot mid-walk of the WireGuard carrier (10 servers dead, OpenVPN alive): no WG server twice before the move to OpenVPN
  P96-3  long power-off, the clocks synchronised at the restore: VPN-OWN-334 why=off, the held hosts are free again at once (an IP of the
         old walk is tried again soon after the boot - the old episode is over)
  P96-3b long power-off, the clock unknown at the restore: no IP twice until NTP (VPN-OWN-333 ntp_later), at NTP VPN-OWN-338 episodes_end
         and the old IPs are tried again
  P96-4  WAN outage during a WG walk: the attempt cut by the WAN is withdrawn (VPN-OWN-337), no attempt while the WAN is down, the walk
         memory does not age during a 40-min outage (no server tried twice after the WAN is back), the cut server works afterwards
  P96-5  damaged / foreign / stale files: safe defaults + VPN-OWN-335 / 334, the bad copy kept in RAM (both twins through the App)
  P96-6  write cadence: a quiet state never writes; an urgent change at most every URGENT_GAP s; at most HOUR_CAP writes per hour
         (a12-108: a server newly tried in the episode - kind 'fail' - keeps URGENT_GAP up to FAIL_CAP writes per hour, test 6c)
  P96-7  shared unit cases of ov_persist (snapshot / change / due / restore / reage / freeze / withdraw / keep_episodes) and ov_ctl.prune
         with ep_keep: the Lua twin answers alike
Python is the reference; the Lua twin must answer alike."""
import json
import os
import re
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
import ov_exec  # noqa: E402
import ov_main  # noqa: E402
import ov_model  # noqa: E402
import ov_ovpn as O  # noqa: E402
import ov_ovprof as P  # noqa: E402
import ov_persist as PE  # noqa: E402
from test_ov_stops import model_owner  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')
ATTEMPT, WG_SILENT = 10, 6
W0 = 1800000000  # the wall clock at true time 0 (synchronised)


class _T:
    def __init__(self, entry, cfg):
        self.entry, self.idx, self.st, self.cfg, self.ep = entry, 0, {}, cfg, None


def _norm(x):
    """the twins' JSON alike: an empty list / object = {} (lua-cjson cannot tell them), a null value = no key"""
    if isinstance(x, dict):
        return {k: _norm(v) for k, v in x.items() if v is not None}
    if isinstance(x, list):
        return [_norm(v) for v in x] if x else {}
    return x


def run_p96(spec, d):
    """spec: m, carrier 'v1' | 't1', kill 'ov' | 'wg' at cut, wg_alive, cfg, ticks (true s), reboot {at, off, up, synced, ntp},
    wan_down [T0, T1] -> summary {ov: [[T, host]], wg: [[T, do, sid, ok]], sw, walk, codes: [[T, code, why]], writes: [T], carrier}"""
    conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
    os.makedirs(conf, exist_ok=True)
    os.makedirs(ram, exist_ok=True)
    clk = {'now': 0, 'base': 0, 'boot': 'b1', 'synced': True}
    lines = []

    def mk():
        app = ov_main.App(conf, ram, out=lines.append)
        app.ctx.clock = lambda: clk['now']
        app.ctx.wall = lambda: W0 + clk['base'] + clk['now']
        app.ctx.boot_id = lambda: clk['boot']
        app.clock_synced = lambda: clk['synced']
        return app
    app = mk()
    m = spec['m']
    ent = {'servers': [{'host': '10.8.0.%d' % i, 'port': 1194, 'proto': 'udp'} for i in range(1, m + 1)]}
    model = model_owner(10)
    model['channels'][0].update(active=spec.get('carrier', 'v1'), primary='t1')
    cfg = dict(spec.get('cfg') or {})
    ocfg = {}
    t = _T(ent, ocfg)
    app._ov = {'v1': t}
    st, cut, kill = {}, spec.get('cut', 30), spec.get('kill', 'ov')
    wg_alive = set(spec.get('wg_alive') or [])
    carrying = True
    out = {'ov': [], 'wg': [], 'sw': [], 'walk': [], 'codes': [], 'writes': []}
    rb, wd = spec.get('reboot'), spec.get('wan_down')
    rebooted, last_text = False, None
    seen = 0
    while clk['base'] + clk['now'] < spec['ticks']:
        now = clk['now']
        T = clk['base'] + now
        if spec.get('wg_back') and T >= spec['wg_back'][0]:
            wg_alive.add(spec['wg_back'][1])
        if kill == 'wg' and T >= cut and not spec.get('wg_keep'):
            wg_alive = set(spec.get('wg_after') or [])
        if rb and not rebooted and T >= rb['at']:
            rebooted = True  # the power goes: RAM and the processes die, the flash stays
            lf = O.logins_file(t.st.get('logins') or [], clk['boot'], now, {k: t.st[k] for k in ('last', 'unclean') if k in t.st})
            shutil.rmtree(ram)
            os.makedirs(ram)
            clk.update(base=T + rb['off'] - rb['up'], now=rb['up'], boot='b2', synced=rb.get('synced', False))
            now = clk['now']
            T = clk['base'] + now
            app = mk()
            app.walk_restore()
            raw = ov_exec.read_json(os.path.join(ram, 'ctl.json'))
            st = raw if isinstance(raw, dict) else {}
            t2 = _T(ent, ocfg)
            t2.idx = t.idx
            t2.st = dict(O.marks_load(lf, 'b2', now), logins=O.logins_load(lf, 'b2', now, O.login_keep(ocfg))[0])
            app._ovhosts_in('v1', t2)
            t = t2
            app._ov = {'v1': t}
            carrying = False
        just = False
        if rb and rebooted and rb.get('ntp') is not None and not clk['synced'] and now >= rb['ntp']:
            clk['synced'] = just = True
        wan_down = bool(wd) and wd[0] <= T < wd[1]
        raw = json.loads(json.dumps(st))  # the tick reads ctl.json
        raw = app.walk_freeze(app.walk_reage(raw, now, cfg), now)
        st = ov_ctl.prune(raw, now, cfg)
        if just:  # Nano n96persist X1: the walk memory right after the re-age
            out['fa_ntp'] = sorted((st.get('failed_at') or {}).get('t1') or {})
            out['ep_ntp'] = sorted(st.get('walk_ep') or {})
        tun = model['tunnels'][0]
        ov_ok = carrying and not (kill == 'ov' and T >= cut) and not wan_down
        wg_ok = tun['active'] in wg_alive and not wan_down
        app.ovpn_ep(st)
        nxt = P.pick(ent, t.idx, t.st, now, ocfg, ov_main._ovpn_epf(t))[0]
        w, f = app.ovpn_waits(now)
        facts = {'ovpn_next': {'v1': nxt is not None}, 'ovpn_wait': w, 'ovpn_fresh': f}
        act, st = ov_ctl.decide(model, st, {'t1': {'ok': wg_ok}, 'v1': {'ok': ov_ok}}, now, cfg, False if wan_down else None, facts)
        st = app.walk_wan(raw, st, act, now)
        dt = 1
        do = act['do']
        if do == 'switch':
            st = ov_ctl.after(st, act, True, now, cfg)
            model = ov_model.switch_member(model, act['channel'], act['tunnel'])[0]
            out['sw'].append([T, act['tunnel'], act['code'], act.get('bridge')])
        elif do in ('server', 'restart') and act['tunnel'] == 'v1':
            if carrying and not ov_ok:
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
                if kill == 'ov' or wan_down:
                    t.st = O.soft_failed(t.st, h, now + ATTEMPT, ocfg, {'wan_up': True})[0]
                    st = ov_ctl.resolve_pending(st, 'v1', False, now + ATTEMPT, cfg)[0]
                else:
                    st = ov_ctl.resolve_pending(st, 'v1', True, now + ATTEMPT, cfg)[0]
                    carrying = True
                out['ov'].append([T, h])
                dt = ATTEMPT
        elif do in ('server', 'restart'):
            sid = act['server'] if do == 'server' else tun['active']
            cut_by_wan = bool(wd) and T < wd[0] <= T + WG_SILENT  # the WAN goes while the attempt waits for its handshake
            ok = sid in wg_alive and not cut_by_wan
            if act.get('optional') or act.get('fresh') or act.get('async'):
                if do == 'server':
                    model = ov_model.apply_server(model, 't1', act['server'])
                st = ov_ctl.start_pending(st, act, now, cfg)
            else:
                st = ov_ctl.after(st, act if ok else dict(act, silent=WG_SILENT, diag=C('OWN-HS-SILENT')), ok, now + (0 if ok else WG_SILENT),
                                  cfg)
                if ok and do == 'server':
                    model = ov_model.apply_server(model, 't1', act['server'])
                dt = 1 if ok else WG_SILENT
            out['wg'].append([T, do, sid, ok])
        for e in st['ev']:
            if e['code'] == C('OWN-WALK-DONE'):
                out['walk'].append([T, e.get('tunnel'), e.get('why') or e.get('bridge') or ''])
        st['ev'] = []
        app._ovhosts_out('v1', t)
        app.walk_save(st, now)
        try:
            with open(os.path.join(conf, PE.FILE), encoding='utf-8') as fh:
                text = fh.read()
        except OSError:
            text = None
        if text != last_text and text is not None:
            out['writes'].append(T)
        last_text = text
        for ln in lines[seen:]:
            mm = re.search(r'VPN-OWN-(33[3-8])', ln)
            if mm:
                why, ck = re.search(r'\bwhy=(\w*)', ln), re.search(r'\bclock=(\w*)', ln)
                out['codes'].append([T, 'VPN-OWN-' + mm.group(1), why.group(1) if why and why.group(1) else ck.group(1) if ck else ''])
        seen = len(lines)
        clk['now'] = now + dt
    out['carrier'] = model['channels'][0]['active']
    return out


def run_lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_persist96.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True,
                       text=True, encoding='utf-8', timeout=900, env=dict(os.environ, OV_MAIN_LIB='1'))
    if r.returncode != 0 or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-2000:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


OFF = {'bridge': 'off', 'return_primary': 'never'}
WGALL = ['s%d' % i for i in range(1, 11)]
SPECS = {
    'reboot_ov': {'m': 6, 'cfg': OFF, 'ticks': 1300, 'reboot': {'at': 300, 'off': 60, 'up': 40, 'synced': False}},
    'reboot_wg': {'m': 3, 'cfg': OFF, 'carrier': 't1', 'kill': 'wg', 'wg_alive': WGALL, 'ticks': 400,
                  'reboot': {'at': 61, 'off': 20, 'up': 30, 'synced': False}},
    'long_trusted': {'m': 6, 'cfg': OFF, 'ticks': 7200 + 1100, 'reboot': {'at': 300, 'off': 7200, 'up': 40, 'synced': True}},
    'long_ntp': {'m': 6, 'cfg': OFF, 'ticks': 7200 + 1500, 'reboot': {'at': 300, 'off': 7200, 'up': 40, 'synced': False, 'ntp': 400}},
    'ntp_wan_wg': {'m': 3, 'cfg': OFF, 'carrier': 't1', 'kill': 'wg', 'wg_alive': WGALL, 'ticks': 8100,
                   'reboot': {'at': 61, 'off': 7200, 'up': 30, 'synced': False, 'ntp': 8000 - (61 + 7200 - 30)},
                   'wan_down': [7400, 8000]},
    'wan_wg': {'m': 3, 'cfg': OFF, 'carrier': 't1', 'kill': 'wg', 'wg_alive': WGALL, 'wg_after': ['s5'], 'ticks': 2900,
               'wan_down': [55, 55 + 2400]},
}
_CACHE = {}


def res(name):
    if name not in _CACHE:
        with tempfile.TemporaryDirectory() as d:
            _CACHE[name] = json.loads(json.dumps(run_p96(SPECS[name], d)))
    return _CACHE[name]


def hosts(m):
    return ['10.8.0.%d' % i for i in range(1, m + 1)]


def first_pass(r, m):
    """the OpenVPN attempts until every IP but the one it died on was tried"""
    want, seen, first = set(hosts(m)) - {'10.8.0.1'}, set(), []
    for x in r['ov']:
        if want <= seen:
            break
        first.append(x)
        seen.add(x[1])
    return first, seen, want


class TimeDriven(unittest.TestCase):
    maxDiff = None

    def test_p96_1_reboot_mid_ovpn_walk_no_ip_twice_pace_kept(self):
        r = res('reboot_ov')
        first, seen, want = first_pass(r, 6)
        ips = [h for _t, h in first]
        self.assertTrue([x for x in first if x[0] < 300] and [x for x in first if x[0] > 360], r['ov'])  # the cut is inside the walk
        self.assertEqual(len(ips), len(set(ips)), r['ov'])                                               # no IP twice across the cut
        self.assertEqual(seen, want, r['ov'])
        starts = [x[0] for x in r['ov']]
        self.assertTrue(all(b - a >= 120 for a, b in zip(starts, starts[1:])), starts)                 # the login gap across the cut
        self.assertIn(['VPN-OWN-333', 'unknown'], [[c, w] for _t, c, w in r['codes'] if c == 'VPN-OWN-333'] or [[None, None]], r['codes'])
        wg = [x for x in r['wg'] if 30 <= x[0] < first[-1][0] + ATTEMPT]
        self.assertEqual(wg, [], 'WG walked before the last OpenVPN IP')

    def test_p96_2_reboot_mid_wg_walk_no_server_twice(self):
        r = res('reboot_wg')
        sw = [x for x in r['sw'] if x[0] >= 30]
        self.assertTrue(sw, r)
        tried = [x[2] for x in r['wg'] if 30 <= x[0] < sw[0][0] and x[1] == 'server']
        self.assertTrue([x for x in r['wg'] if 30 <= x[0] < 61] and [x for x in r['wg'] if 81 <= x[0] < sw[0][0]], r['wg'])
        self.assertEqual(len(tried), len(set(tried)), r['wg'])                                           # no WG server twice
        self.assertEqual(set(tried) | {'s1'}, set(WGALL), r['wg'])
        self.assertEqual(sw[0][1], 'v1')

    def test_p96_3_long_power_off_trusted_clock_holds_expire(self):
        r = res('long_trusted')
        self.assertIn(['VPN-OWN-334', 'off'], [[c, w] for _t, c, w in r['codes']], r['codes'])
        before = {h for t_, h in r['ov'] if t_ < 300}
        after = [x for x in r['ov'] if x[0] > 300 + 7200]
        self.assertTrue(before and after, r['ov'])
        self.assertTrue(before & {h for _t, h in after if _t < 300 + 7200 + 700}, (before, after[:4]))  # an old IP again soon

    def test_p96_3b_long_power_off_unknown_clock_ntp_ages_once(self):
        r = res('long_ntp')
        codes = [[c, w] for _t, c, w in r['codes']]
        self.assertIn(['VPN-OWN-333', 'unknown'], codes, r['codes'])
        self.assertIn('VPN-OWN-338', [c for c, _w in codes], r['codes'])
        ntp = 300 + 7200 - 40 + 400
        before = {h for t_, h in r['ov'] if t_ < 300}
        pre = [h for t_, h in r['ov'] if 300 < t_ < ntp]
        self.assertFalse(before & set(pre), (before, pre))                                               # no old IP before NTP
        post = {h for t_, h in r['ov'] if ntp <= t_ < ntp + 900}
        self.assertTrue(before & post, (before, r['ov']))                                                # after NTP: the old walk is over

    def test_p96_3c_wan_outage_before_ntp_still_ages_by_the_real_gap(self):
        # Nano n96persist X1: boot without NTP -> WAN down 10 min (the freeze moves the walk memory) -> WAN up + NTP: the servers tried
        # before the 2-h power-off are aged by the real gap (gone), only the ones tried after the boot stay tried
        r = res('ntp_wan_wg')
        self.assertIn('VPN-OWN-338', [c for _t, c, _w in r['codes']], r['codes'])
        new = {x[2] for x in r['wg'] if 7261 <= x[0] < 7400 - PE.WAN_GRACE - WG_SILENT}   # tried again after the boot (kept)
        old = {x[2] for x in r['wg'] if x[0] < 61 and x[1] == 'server'} - new              # tried only before the power-off
        self.assertTrue(old and new and 'fa_ntp' in r, r)
        self.assertFalse(old & set(r['fa_ntp']), (old, r['fa_ntp']))
        self.assertTrue(new <= set(r['fa_ntp']), (new, r['fa_ntp']))

    def test_p96_4_wan_outage_withdraws_and_freezes(self):
        r = res('wan_wg')
        wd0, wd1 = SPECS['wan_wg']['wan_down']
        self.assertIn('VPN-OWN-337', [c for _t, c, _w in r['codes']], r['codes'])
        self.assertEqual([x for x in r['wg'] if wd0 <= x[0] < wd1], [], 'an attempt while the WAN was down')
        cut = [x for x in r['wg'] if x[0] < wd0 <= x[0] + WG_SILENT]
        self.assertEqual([x[2:] for x in cut], [['s5', False]], r['wg'])                                 # s5 lives, the WAN cut it
        kept = {x[2] for x in r['wg'] if 30 <= x[0] and x[0] + WG_SILENT < wd0 - PE.WAN_GRACE - 1 and x[1] == 'server'} | {'s1'}
        after = [x for x in r['wg'] if x[0] >= wd1]
        ok = [x for x in after if x[3]]
        self.assertTrue(ok, after)
        self.assertEqual(ok[0][2], 's5', after)                                                          # the cut server works again
        walked = [x[2] for x in after if x[0] <= ok[0][0] and x[1] == 'server']
        self.assertTrue(len(kept) >= 3 and walked, (kept, walked))
        self.assertFalse(kept & set(walked), (kept, walked))       # failures before the WAN went did not age during 40 min of outage

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin_alike(self):
        for name in sorted(SPECS):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as d:
                case = {'op': 'run', 'spec': SPECS[name], 'conf': os.path.join(d, 'conf'), 'ram': os.path.join(d, 'ram')}
                os.makedirs(case['conf'])
                os.makedirs(case['ram'])
                self.assertEqual(_norm(run_lua(case)), _norm(res(name)))


def app_files(twin, d, files, boot='b2', now=40, synced=False):
    """One App.walk_restore on prepared files -> {ctl, hosts, bad, flash, lines}"""
    conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
    os.makedirs(conf, exist_ok=True)
    os.makedirs(ram, exist_ok=True)
    for name, text in files.items():
        with open(os.path.join(conf, name), 'w', encoding='utf-8') as f:
            f.write(text if isinstance(text, str) else json.dumps(text))
    if twin == 'py':
        lines = []
        app = ov_main.App(conf, ram, out=lines.append)
        app.ctx.clock = lambda: now
        app.ctx.wall = lambda: W0 + 100000
        app.ctx.boot_id = lambda: boot
        app.clock_synced = lambda: synced
        app.walk_restore()
    else:
        lines = run_lua({'op': 'restore_app', 'conf': conf, 'ram': ram, 'boot': boot, 'now': now, 'wall': W0 + 100000, 'synced': synced})
    rd = ov_exec.read_json
    return {'ctl': rd(os.path.join(ram, 'ctl.json')), 'hosts': rd(os.path.join(ram, 'ovpn-hosts.json')),
            'bad': os.path.exists(os.path.join(ram, PE.BAD)), 'flash': os.path.exists(os.path.join(conf, PE.FILE)),
            'codes': [m.group(0) for m in (re.search(r'VPN-OWN-\d{3}', x) for x in lines) if m]}


GOOD = {'v': 1, 'boot': 'b1', 't': 1000, 'wall': W0 + 1000,
        'ctl': {'failed_at': {'t1': {'s2': 990, 's3': 995}}, 'walk_ep': {'t1': 980}, 'blocked': {'s2': 1100},
                'strikes': {'s2': [1, 990]}, 'bridge': {'from': 't1', 'since': 985}, 'good': {'t1': 's1'}},
        'hosts': {'v1': {'soft': {'10.8.0.2': [1, 900]}, 'held': {'10.8.0.2': 2700}}}}


class Files(unittest.TestCase):
    def twins(self):
        return ['py'] + (['lua'] if LUA else [])

    def test_p96_5a_damaged_file_safe_defaults(self):
        for twin in self.twins():
            for text in ('{"v":1,"boot"', '[]', json.dumps(dict(GOOD, v=7)), json.dumps(dict(GOOD, t='x'))):
                with self.subTest(twin=twin, text=text[:20]), tempfile.TemporaryDirectory() as d:
                    r = app_files(twin, d, {PE.FILE: text})
                    self.assertEqual((r['ctl'], r['hosts'], r['bad'], r['codes']), (None, None, True, ['VPN-OWN-335']))

    def test_p96_5b_restore_good_file_unknown_clock(self):
        for twin in self.twins():
            with self.subTest(twin=twin), tempfile.TemporaryDirectory() as d:
                r = app_files(twin, d, {PE.FILE: GOOD})
                self.assertEqual(r['codes'], ['VPN-OWN-333'])
                # the write moment = the boot moment (40 s of uptime, off unknown = 0): every time moves by -1000
                self.assertEqual(_norm(r['ctl']), _norm({'failed_at': {'t1': {'s2': -10, 's3': -5}}, 'walk_ep': {'t1': -20},
                                                         'blocked': {'s2': 100}, 'strikes': {'s2': [1, -10]},
                                                         'bridge': {'from': 't1', 'since': -15}, 'good': {'t1': 's1'},
                                                         'ep_keep': {'t1': 40 + PE.EP_KEEP}}))
                self.assertEqual(_norm(r['hosts']), _norm({'v1': {'soft': {'10.8.0.2': [1, -100]}, 'held': {'10.8.0.2': 1700}}}))

    def test_p96_5c_stale_file_by_age_removed(self):
        for twin in self.twins():
            with self.subTest(twin=twin), tempfile.TemporaryDirectory() as d:
                r = app_files(twin, d, {PE.FILE: dict(GOOD, wall=W0 + 100000 - 40 - PE.MAX_AGE - 5)}, synced=True)
                self.assertEqual((r['ctl'], r['flash'], r['codes']), (None, False, ['VPN-OWN-334']))

    def test_p96_5d_same_boot_ram_wins(self):
        for twin in self.twins():
            with self.subTest(twin=twin), tempfile.TemporaryDirectory() as d:
                os.makedirs(os.path.join(d, 'ram'))
                with open(os.path.join(d, 'ram', 'ctl.json'), 'w') as f:
                    f.write('{"good":{"t1":"s9"}}')
                r = app_files(twin, d, {PE.FILE: GOOD}, boot='b1', now=2000)
                self.assertEqual((r['ctl'], r['codes']), ({'good': {'t1': 's9'}}, []))


class Cadence(unittest.TestCase):
    def test_p96_6a_gaps(self):
        self.assertEqual([PE.due(None, 'idle', [], 5), PE.due(100, None, [], 5000), PE.due(100, 'urgent', [], 104),
                          PE.due(100, 'urgent', [], 100 + PE.URGENT_GAP), PE.due(100, 'normal', [], 159), PE.due(100, 'normal', [], 160),
                          PE.due(100, 'idle', [], 999), PE.due(100, 'idle', [], 1000), PE.due(100, 'urgent', [], 50)],
                         [True, False, False, True, False, True, False, True, True])
        full = list(range(0, 3600, 60))  # HOUR_CAP writes in the last hour
        self.assertEqual(PE.gap('urgent', full, 3599), PE.CAP_GAP)
        self.assertEqual(PE.gap('urgent', full, 3600 + 60), PE.URGENT_GAP)  # the first write left the window

    def test_p96_6b_app_writes_at_most_the_cap(self):
        with tempfile.TemporaryDirectory() as d:
            conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
            app = ov_main.App(conf, ram, out=lambda l: None)
            clk = {'now': 0}
            app.ctx.clock = lambda: clk['now']
            app.ctx.wall = lambda: W0 + clk['now']
            app.ctx.boot_id = lambda: 'b1'
            app.clock_synced = lambda: True
            path = os.path.join(conf, PE.FILE)
            writes, quiet, last = [], {'good': {'t1': 's1'}}, None
            for now in range(0, 7200):
                clk['now'] = now
                st = quiet if now < 600 else {'failed_at': {'t1': {'s%d' % (now % 97): now}}, 'walk_ep': {'t1': 600}}  # a storm
                app.walk_save(st, now)
                text = Path(path).read_text() if os.path.exists(path) else None
                if text != last:
                    writes.append(now)
                last = text
            self.assertEqual(writes[:1], [0])                                  # the first state of the boot is written once
            self.assertFalse([w for w in writes if 0 < w < 600], writes)       # a quiet state never writes
            storm = [w for w in writes if w >= 600]
            self.assertTrue(all(b - a >= PE.URGENT_GAP for a, b in zip(storm, storm[1:])), storm[:10])
            for h in range(600, 7200 - 3600, 60):  # a12-108: a storm of NEW failures is kind 'fail' (its own ceiling FAIL_CAP)
                self.assertLessEqual(len([w for w in storm if h <= w < h + 3600]), PE.FAIL_CAP + 3600 // PE.CAP_GAP, h)

    def test_p96_6c_new_failure_not_deferred_after_a_busy_hour(self):
        """a12-108 (stand -107 powercut_walk96 --bridge off 21:47): ~90 min of walk tests in one boot (HOUR_CAP writes in the hour), the
        carrier died, the next OpenVPN host failed - walk-state.json stayed 66 s old (the storm guard: one write per CAP_GAP s), the plug cut
        came 6 s after the failure and the boot tried that host again (golden rule broken). A failure must reach the flash within
        URGENT_GAP s whatever the busy hour; a change that tries no server keeps the storm guard."""
        with tempfile.TemporaryDirectory() as d:
            conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
            app = ov_main.App(conf, ram, out=lambda l: None)
            clk = {'now': 0}
            app.ctx.clock = lambda: clk['now']
            app.ctx.wall = lambda: W0 + clk['now']
            app.ctx.boot_id = lambda: 'b1'
            app.clock_synced = lambda: True
            path = os.path.join(conf, PE.FILE)
            app._ovhosts = {'v1': {'soft': {'10.8.0.2': [1, 5]}, 'held': {'10.8.0.2': 1805}}}
            for now in range(0, 3601):  # a normal change every 60 s for an hour: HOUR_CAP writes
                clk['now'] = now
                app.walk_save({'att': [now - now % 60], 'walk_ep': {'v1': 0}}, now)
            busy = [t for t in app._wn if 0 <= 3601 - t < 3600]
            self.assertGreaterEqual(len(busy), PE.HOUR_CAP)
            app._ovhosts = {'v1': {'soft': {'10.8.0.2': [1, 5], '10.8.0.3': [1, 3601]}, 'held': {'10.8.0.2': 1805, '10.8.0.3': 5401}}}
            seen = None
            for now in range(3601, 3601 + PE.URGENT_GAP + 1):
                clk['now'] = now
                app.walk_save({'att': [3600], 'walk_ep': {'v1': 0}}, now)
                if seen is None and '10.8.0.3' in (json.loads(Path(path).read_text()).get('hosts') or {}).get('v1', {}).get('soft', {}):
                    seen = now
            self.assertIsNotNone(seen, 'the new failure waited for the storm guard (CAP_GAP) - lost by a power cut')
            self.assertLessEqual(seen - 3601, PE.URGENT_GAP)
            t0 = app._wt
            for now in range(seen + 1, seen + 60):  # a change that tries no server (the budget clock) still obeys the storm guard
                clk['now'] = now
                app.walk_save({'att': [now], 'walk_ep': {'v1': 0}}, now)
            self.assertEqual(app._wt, t0)


# ---- P96-7: the shared unit cases ----
ST = {'failed_at': {'t1': {'s2': 990, 's3': 995}}, 'walk_ep': {'t1': 980}, 'blocked': {'s2': 1100, 's4': 1050},
      'strikes': {'s2': [1, 990], 's4': [2, 970]}, 'silent': {'s3': [6, 995]}, 'run': ['s2', 's3'], 'att': [970, 990],
      'brh': [[960, 't1', 's1']], 'opt': {'t1': [900]}, 'last_switch': 985, 'ret': {'after': 300, 'back': 950},
      'check': {'servers': ['s2'], 'tunnel': 't1', 'tried': False, 'suspect': False, 'next': None, 'n': 1, 't': 992},
      'hold': {'c1': {'cc': 'de', 'since': 970, 'pz': 4}}, 'good': {'t1': 's1'}, 'fails': {'t1': 3}, 'stats': {'t1': {'ring': '000'}},
      'pending': {'t1': ['server', 's5', 999, 0, 1, False]}, 'warm': {'ok': {'s6': 998}}, 'gen': 4, 'wan': 'up'}
HOSTS = {'v1': {'soft': {'10.8.0.2': [1, 900]}, 'held': {'10.8.0.2': 2700}}, 'v2': {}}
SNAP = PE.snapshot(ST, HOSTS)
UNIT = [
    {'op': 'snapshot', 'st': ST, 'hosts': HOSTS},
    {'op': 'change', 'old': None, 'new': SNAP},
    {'op': 'change', 'old': SNAP, 'new': SNAP},
    {'op': 'change', 'old': SNAP, 'new': PE.snapshot(dict(ST, att=[990, 999]), HOSTS)},
    {'op': 'change', 'old': SNAP, 'new': PE.snapshot(dict(ST, failed_at={'t1': {'s2': 990, 's3': 995, 's7': 999}}), HOSTS)},
    {'op': 'change', 'old': SNAP, 'new': PE.snapshot(dict(ST, blocked={'s2': 1100}), HOSTS)},
    {'op': 'change', 'old': SNAP, 'new': PE.snapshot({k: v for k, v in ST.items() if k != 'walk_ep'}, HOSTS)},
    {'op': 'change', 'old': SNAP, 'new': PE.snapshot(ST, {'v1': {'soft': {'10.8.0.2': [1, 900], '10.8.0.3': [1, 999]}}})},
    {'op': 'due', 'last': 100, 'kind': 'normal', 'writes': list(range(0, 3600, 60)), 'now': 3599},
    {'op': 'restore', 'saved': PE.file(SNAP, 'b1', 1000, W0 + 1000, True), 'boot': 'b1', 'now': 1005, 'wall': W0 + 1005, 'synced': True},
    {'op': 'restore', 'saved': PE.file(SNAP, 'b1', 1000, W0 + 1000, True), 'boot': 'b2', 'now': 40, 'wall': W0 + 1100, 'synced': True},
    {'op': 'restore', 'saved': PE.file(SNAP, 'b1', 1000, W0 + 1000, True), 'boot': 'b2', 'now': 40, 'wall': W0 + 9000, 'synced': True},
    {'op': 'restore', 'saved': PE.file(SNAP, 'b1', 1000, W0 + 1000, True), 'boot': 'b2', 'now': 40, 'wall': 5, 'synced': False},
    {'op': 'restore', 'saved': PE.file(SNAP, 'b1', 1000, None, False), 'boot': 'b2', 'now': 40, 'wall': W0 + 9000, 'synced': True},
    {'op': 'restore', 'saved': PE.file(SNAP, 'b1', 1000, W0 + 1000, True), 'boot': 'b2', 'now': 40, 'wall': W0 + 1000 + 2 * 86400,
     'synced': True},
    {'op': 'restore', 'saved': False, 'boot': 'b2', 'now': 40, 'wall': 5, 'synced': False},
    {'op': 'restore', 'saved': {'v': 1, 'boot': 'b1', 't': -3, 'ctl': {}}, 'boot': 'b2', 'now': 40, 'wall': 5, 'synced': False},
    {'op': 'restore', 'saved': None, 'boot': 'b2', 'now': 40, 'wall': 5, 'synced': False},
    {'op': 'reage_after', 'saved': PE.file(SNAP, 'b1', 1000, W0 + 1000, True), 'boot': 'b2', 'now': 40, 'later': 100,
     'wall_later': W0 + 1000 + 7200 + 100},
    {'op': 'reage_after', 'saved': PE.file(SNAP, 'b1', 1000, W0 + 1000, True), 'boot': 'b2', 'now': 40, 'later': 100,
     'wall_later': W0 + 1000 + 300 + 100},
    {'op': 'freeze', 'raw': ST, 'd': 5},
    {'op': 'freeze', 'raw': ST, 'd': 0},
    {'op': 'withdraw', 'st': ST, 't0': 985, 't1': 1000},
    {'op': 'withdraw', 'st': ST, 't0': 0, 't1': 900},
    {'op': 'keep', 'st': ST, 'now': 1000},
    {'op': 'keep', 'st': {'walk_ep': {'t1': 5}, 'ep_keep': {'t1': 9999}}, 'now': 1000},
    {'op': 'prune', 'st': {'walk_ep': {'t1': 0, 'v1': 0, 't2': 0}, 'ep_keep': {'t1': 2500, 'v1': 1900, 'x': 2500}, 'fails': {}}, 'now': 2000},
    {'op': 'prune', 'st': {'walk_ep': {'t1': 0}, 'ep_keep': {'t1': 2500}, 'fails': {}}, 'now': 2600},
    # a12-108: kind 'fail' = a server newly tried in the episode; the storm guard defers it only past FAIL_CAP writes an hour
    {'op': 'change', 'old': SNAP, 'new': PE.snapshot(ST, {'v1': {'soft': {'10.8.0.2': [2, 999]}, 'held': {'10.8.0.2': 2700}}})},
    {'op': 'change', 'old': SNAP, 'new': PE.snapshot(dict(ST, strikes={'s2': [2, 999], 's4': [2, 970]}), HOSTS)},
    {'op': 'change', 'old': SNAP, 'new': PE.snapshot(dict(ST, walk_ep={'t1': 980, 'v1': 999}), HOSTS)},
    {'op': 'due', 'last': 3540, 'kind': 'fail', 'writes': list(range(0, 3600, 60)), 'now': 3545},
    {'op': 'due', 'last': 3540, 'kind': 'urgent', 'writes': list(range(0, 3600, 60)), 'now': 3545},
    {'op': 'due', 'last': 3590, 'kind': 'fail', 'writes': list(range(0, 3600, 20)), 'now': 3599},
    # Nano -111 R5 (SPEC-FAILOVER G21): the WAN-down verdict withdraws the reserve tier's marks in prov.rst too
    {'op': 'withdraw', 'st': dict(ST, prov={'on': 'reserve', 'rst': {
        'failed_at': {'p1': {'r1': 995, 'r2': 900}}, 'strikes': {'r1': [1, 996], 'r3': [2, 997]}, 'blocked': {'r1': 1200},
        'silent': {'r4': [3, 999]}, 'run': ['r1', 'r4', 'r9'], 'walk_ep': {'p1': 990}, 'ep_keep': {'p1': 2000}}}),
     't0': 985, 't1': 1000},
    # Nano -111 R5 follow-up (SPEC-FAILOVER G13/G21): the WAN back / a late tick keeps the reserve tier's open episodes in prov.rst too
    {'op': 'keep', 'st': {'walk_ep': {'t1': 5}, 'prov': {'on': 'reserve', 'rst': {'walk_ep': {'p1': 900, 'p2': 950}, 'ep_keep': {'p2': 9999}}}},
     'now': 1000},
]


def unit_py(c):
    op = c['op']
    c = json.loads(json.dumps(c))
    if op == 'snapshot':
        return PE.snapshot(c['st'], c['hosts'])
    if op == 'change':
        return PE.change(c['old'], c['new'])
    if op == 'due':
        return [PE.due(c['last'], c['kind'], c['writes'], c['now']), PE.gap(c['kind'], c['writes'], c['now'])]
    if op == 'restore':
        snap, info = PE.restore(c['saved'], c['boot'], c['now'], c['wall'], c['synced'], {})
        return [snap, info]
    if op == 'reage_after':
        snap, info = PE.restore(c['saved'], c['boot'], c['now'], 0, False, {})
        snap2, inf2 = PE.reage(snap, info['reage'], c['later'], c['wall_later'], {})
        return [snap2, inf2]
    if op == 'freeze':
        return PE.freeze(c['raw'], c['d'])
    if op == 'withdraw':
        st, sids = PE.withdraw(c['st'], c['t0'], c['t1'])
        return [st, sids]
    if op == 'keep':
        return PE.keep_episodes(c['st'], c['now'])
    if op == 'prune':
        s = ov_ctl.prune(c['st'], c['now'], {})
        return {k: s.get(k) for k in ('walk_ep', 'ep_keep')}
    raise ValueError(op)


class Units(unittest.TestCase):
    maxDiff = None

    def test_p96_7a_python_reference(self):
        got = [unit_py(c) for c in UNIT]
        self.assertEqual(sorted(got[0]['ctl']), sorted(['att', 'blocked', 'brh', 'check', 'failed_at', 'good', 'hold', 'last_switch', 'opt',
                                                        'ret', 'run', 'silent', 'strikes', 'walk_ep']))  # no probes, pending, warm
        self.assertEqual(got[0]['hosts'], {'v1': HOSTS['v1']})
        self.assertEqual(got[1:8], ['fail', None, 'normal', 'fail', 'idle', 'urgent', 'fail'])  # a12-108: 'fail' = a server newly tried
        self.assertEqual(got[8], [True, PE.CAP_GAP])
        same, short, long_, unknown, nowall, old, dmg, neg, none = got[9:18]
        self.assertEqual((same[1]['clock'], same[0]['ctl']['walk_ep']), ('same-boot', {'t1': 980}))
        self.assertEqual((short[1]['code'], short[1]['clock'], short[1]['off']), ('OWN-PERSIST-RESTORED', 'trusted', 60))
        self.assertEqual(short[0]['ctl']['walk_ep'], {'t1': 980 - 1000 - 60})
        self.assertEqual(short[0]['ctl']['ep_keep'], {'t1': 40 + PE.EP_KEEP})
        self.assertEqual((long_[1]['code'], long_[1]['why'], long_[1]['off']), ('OWN-PERSIST-STALE', 'off', 7960))
        self.assertNotIn('walk_ep', long_[0]['ctl'])
        self.assertEqual(long_[0]['hosts']['v1']['held'], {'10.8.0.2': 2700 - 1000 - 7960})
        self.assertEqual((unknown[1]['clock'], unknown[1]['off'], bool(unknown[1]['reage'])), ('unknown', None, True))
        self.assertEqual((nowall[1]['clock'], nowall[1]['reage']), ('trusted', None) if False else ('unknown', None))
        self.assertEqual((old[0], old[1]['code'], old[1]['why']), (None, 'OWN-PERSIST-STALE', 'age'))
        self.assertEqual((dmg[0], dmg[1]['code'], dmg[1]['why']), (None, 'OWN-PERSIST-DAMAGED', 'damaged'))
        self.assertEqual((neg[0], neg[1]['why']), (None, 'clock'))
        self.assertEqual(none, [None, {'code': None}])
        ra_long, ra_short = got[18], got[19]
        self.assertEqual((ra_long[1]['off'], ra_long[1]['long']), (7200, True))
        self.assertNotIn('walk_ep', ra_long[0]['ctl'])
        self.assertEqual(ra_long[0]['hosts']['v1']['held'], {'10.8.0.2': 2700 - 1000 - 7200})
        self.assertEqual((ra_short[1]['off'], ra_short[1]['long']), (300, False))
        self.assertEqual(ra_short[0]['ctl']['walk_ep'], {'t1': 980 - 1000 - 300})
        self.assertEqual((got[20]['failed_at'], got[20]['walk_ep'], got[20]['blocked']), ({'t1': {'s2': 995, 's3': 1000}}, {'t1': 985},
                                                                                         ST['blocked']))
        self.assertEqual(got[21], ST)
        wst, wsids = got[22]
        self.assertEqual(wsids, ['s2', 's3'])
        self.assertEqual((wst.get('failed_at'), wst['strikes'], wst['blocked'], wst['silent'], wst['run'], wst['check'], wst['walk_ep']),
                         (None, {'s4': [2, 970]}, {'s4': 1050}, {}, [], None, {'t1': 980}))
        self.assertEqual(got[23][1], [])
        self.assertEqual(got[24]['ep_keep'], {'t1': 1000 + PE.EP_KEEP})
        self.assertEqual(got[25]['ep_keep'], {'t1': 9999})
        self.assertEqual(got[26], {'walk_ep': {'t1': 0}, 'ep_keep': {'t1': 2500}})
        self.assertEqual(got[27], {'walk_ep': None, 'ep_keep': None})
        # a12-108: a host failing again (soft changed) / a new episode = 'fail'; a strike count alone stays 'urgent'
        self.assertEqual(got[28:31], ['fail', 'urgent', 'fail'])
        self.assertEqual(got[31], [True, PE.URGENT_GAP])   # HOUR_CAP writes in the hour: a new failure still goes at once
        self.assertEqual(got[32], [False, PE.CAP_GAP])     # ... another urgent change waits for the storm guard
        self.assertEqual(got[33], [False, PE.CAP_GAP])     # FAIL_CAP writes in the hour: even a failure waits (flash wear ceiling)
        rst, rsids = got[34]  # Nano -111 R5: the main tier as in got[22] + the reserve tier's marks of the window withdrawn
        self.assertEqual(rsids, ['r1', 'r3', 'r4', 's2', 's3'])
        self.assertEqual(rst['failed_at'] if 'failed_at' in rst else None, None)
        self.assertEqual(rst['prov']['rst'], {'failed_at': {'p1': {'r2': 900}}, 'strikes': {'r3': [1, 997]}, 'blocked': {}, 'silent': {},
                                              'run': ['r9']})
        self.assertEqual(rst['prov']['on'], 'reserve')
        self.assertEqual(got[35]['ep_keep'], {'t1': 1000 + PE.EP_KEEP})  # R5 follow-up: the main tier as before ...
        self.assertEqual(got[35]['prov']['rst']['ep_keep'], {'p1': 1000 + PE.EP_KEEP, 'p2': 9999})  # ... and the reserve tier's episodes
        self.assertEqual(got[35]['prov']['rst']['walk_ep'], {'p1': 900, 'p2': 950})

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_p96_7b_lua_twin_alike(self):
        lua = run_lua({'op': 'unit', 'cases': UNIT})
        for i, c in enumerate(UNIT):
            with self.subTest(i=i, op=c['op']):
                self.assertEqual(_norm(lua[i]), _norm(json.loads(json.dumps(unit_py(c)))))


if __name__ == '__main__':
    unittest.main()
