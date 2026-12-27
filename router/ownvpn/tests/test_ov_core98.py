# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-98 core (META-CRITIC-96 list (b), owner decisions 28.11). Python is the reference; the Lua twin answers alike
(ov_driver_core98.lua, ov_driver_logins.lua, test_ov_srv.Twin).
  1  ADOPT-STALE: an OpenVPN process adopted after an upgrade whose command line differs from the launch built now (stand -97: -96
     processes without --pull-filter reject / --allow-compression) is marked stale (VPN-OWN-364 step=found) and restarted ONCE by the
     daemon: one member at a time, never while another start runs, the account's gap / pause / pace, a reserve first, a carrier only after
     REFRESH_CARRIER_AFTER s (VPN-OWN-364 step=restart).
  2  GLCOOL (Nano ret97 X1): the daemon re-reads gl-ovpn-cool.json when its text changes (a second enable of the same boot).
  3  A-04: a walk-state.json written before NTP keeps the anchor of the pending re-age; the next boot ages those values by both gaps.
     A-06: a withdrawal (VPN-OWN-337) while the WAN is down is written at the urgent cadence.
  4  AR-09: the watchdog takes «restoring + gl-hold.json + a live daemon's fresh heartbeat» as the normal hold (no strike, no recover).
  5  AR-20: an unreadable kernel for KERNEL_REARM_EVERY ticks -> the kill switch of the applied state is installed again blindly
     (ov_plan.rearm_steps, VPN-OWN-363); the doors to «direct» are only direct_ifaces / hold_gl=false / all_dead='gl' (invariant).
  6  AR-19: the Lua writer syncs the directory after the rename without nixio.
  7  AR-06 (test_ov_p) + AR-07: the UCI server_bridge is not read; one default of sessions_others (2) everywhere, fails_needed 2 (owner 02.12; was 3).
  8  O-1: an external death of a healthy OpenVPN carrier -> one immediate retry of the same host, no soft hold (VPN-OWN-365).
  9  o6: the owner's leave walks the background-live servers first and waits for the third WireGuard initiation (leave_hs).
  10 enable (stand -97): a silent pair server never aborts the enable at once - the other WireGuard servers of the pair are tried for
     ENABLE_WALK s; the give-up is said with VPN-OWN-366 (Telegram kind enable-failed)."""
import copy
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
ROUTER = HERE.parent.parent
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_exec  # noqa: E402
import ov_main  # noqa: E402
import ov_model  # noqa: E402
import ov_ovnm as N  # noqa: E402
import ov_ovpn as O  # noqa: E402
import ov_ovprof as PF  # noqa: E402
import ov_ovrun as R  # noqa: E402
import ov_persist as PE  # noqa: E402
import ov_plan  # noqa: E402
import ov_stops as S  # noqa: E402
import test_ov_logins as TL  # noqa: E402
from test_ov_srv import Twin, edited, srv, wg  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')
SH = shutil.which('sh')
WATCHDOG = PKG / 'service' / 'homensai-ov-watchdog.sh'
RUN = '/var/run/homensai-ov'


def lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_core98.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', timeout=300, env=dict(os.environ, OV_MAIN_LIB='1'))
    if r.returncode != 0 or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-2000:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


def norm(x):
    """the twins' JSON alike: an empty list / object = {}, a null value = no key"""
    if isinstance(x, dict):
        return {k: norm(v) for k, v in x.items() if v is not None}
    if isinstance(x, list):
        return [norm(v) for v in x] if x else {}
    return x


def dirs():
    d = tempfile.mkdtemp()
    conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
    os.makedirs(conf)
    os.makedirs(ram)
    return d, conf, ram


# ---- 1: the stale launch of an adopted process ----------------------------------------------------------------------------------------
def spec_entry():
    return {'id': 'v1', 'kind': 'ovpn', 'dev': 'ovo1', 'tls': None,
            'servers': [{'host': '10.8.0.%d' % i, 'port': 1194, 'proto': 'udp'} for i in (1, 2)]}


def old96(a):
    """the -96 launch of the same host: no --pull-filter reject, no --allow-compression (a12-97 SEC-02 added them)"""
    out, i = [], 0
    while i < len(a):
        if a[i] == '--pull-filter' and a[i + 1] == 'reject':
            i += 3
            continue
        if a[i] == '--allow-compression':
            i += 2
            continue
        out.append(a[i])
        i += 1
    return out


NETS = ['192.168.8.0/24', '10.0.0.0/24']


def want_argv(mgmt, nets=NETS):
    sp = PF.spec(spec_entry(), 0, 'ovo1', RUN + '/ovo1')
    sp['lan_nets'] = nets
    return (O.argv if mgmt else N.argv)(sp, RUN + '/ovo1')[0]


class AdoptStale(unittest.TestCase):
    maxDiff = None

    def cases(self):
        w, wn = want_argv(True), want_argv(False)
        return {'pairs': [[w, w], [w, old96(w)], [w, want_argv(True, ['172.16.0.0/16'])], [wn, old96(wn)], [wn, w]],
                'tokens': [w, old96(wn), [], ['x']]}

    def test_drift_names_the_missing_security_flags(self):
        c = self.cases()
        d = [O.argv_drift(a, b) for a, b in c['pairs']]
        self.assertEqual(d[0], [])
        self.assertEqual(d[1], ['+--allow-compression no', '+--pull-filter reject ifconfig'])
        self.assertEqual(d[2], [], 'another router network is no change of the launch')
        self.assertEqual(d[3], ['+--allow-compression no', '+--pull-filter reject ifconfig'])
        self.assertIn('-' + '--management <path> unix', d[4])  # the management launch against the one without
        self.assertTrue(all('<path>' in t or '/' not in t for t in O.argv_tokens(c['tokens'][0])))

    def test_launch_drift(self):
        e = spec_entry()
        old = old96(want_argv(True))
        self.assertEqual(R.launch_drift(e, 0, 'ovo1', RUN + '/ovo1', old, True, NETS),
                         ['+--allow-compression no', '+--pull-filter reject ifconfig'])
        self.assertEqual(R.launch_drift(e, 0, 'ovo1', RUN + '/ovo1', want_argv(True), True, NETS), [])
        self.assertEqual(R.launch_drift(e, 5, 'ovo1', RUN + '/ovo1', old, True, NETS), ['?spec'])

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_alike(self):
        c = self.cases()
        got = lua(dict(c, op='drift'))
        self.assertEqual(norm(got['drift']), norm([O.argv_drift(a, b) for a, b in c['pairs']]))
        self.assertEqual(norm(got['tokens']), norm([O.argv_tokens(a) for a in c['tokens']]))
        e = spec_entry()
        ld = [{'entry': e, 'idx': 0, 'dev': 'ovo1', 'run_dir': RUN + '/ovo1', 'argv': old96(want_argv(m)), 'mgmt': m, 'nets': NETS}
              for m in (True, False)] + [{'entry': e, 'idx': 5, 'dev': 'ovo1', 'run_dir': RUN + '/ovo1', 'argv': [], 'mgmt': True,
                                          'nets': NETS}]
        self.assertEqual(norm(lua({'op': 'launch_drift', 'cases': ld})),
                         norm([R.launch_drift(x['entry'], x['idx'], x['dev'], x['run_dir'], x['argv'], x['mgmt'], x['nets']) for x in ld]))


UP = TL.UP
DRIFT = ['+--allow-compression no', '+--pull-filter reject ifconfig']
SCENS = {
    # 1: an adopted process with an older launch -> stale (VPN-OWN-364 step=found), it carries on until the daemon restarts it
    'adopt-stale': {'n': 3, 'script': {'adopt': {'ovo1': 1}, 'probe': [True, True], 'tick': [{'alive': True}], 'drift': {'ovo1': DRIFT}},
                    'ops': [['adopt', 'ovo1', 1000], ['check', 1001]]},
    'adopt-same': {'n': 3, 'script': {'adopt': {'ovo1': 1}, 'probe': [True, True], 'tick': [{'alive': True}], 'drift': {'ovo1': []}},
                   'ops': [['adopt', 'ovo1', 1000], ['check', 1001]]},
    # 8 (O-1): the carrier answered at 1005 and vanished at 1010 with no reason of the server -> the SAME host again, no soft hold; the
    # retry waits for the account's gap / unclean pause (from the death); a second external death within 600 s -> the normal walk
    'ext-death': {'n': 3, 'script': {'wait': [UP, UP, UP], 'probe': [True, True, True, True, True], 'tick': [{'alive': True}],
                                     'dead': [False, True]},
                  # Nano core98 X2: the retry is IMMEDIATE - the unclean pause of that very death does not hold it (the gap from the
                  # killed process's own start is long over); the second death within 600 s: the soft hold, the pause, the next host
                  'ops': [['connect', 0, 1000], ['check', 1195], ['check', 1200], ['switch', 1201],
                          ['set', 'dead', [False, True]], ['set', 'tick', [{'alive': True}]], ['check', 1210], ['check', 1215],
                          ['switch', 1216], ['switch', 1340]]},
    # the server ended the session (ping-restart): no external death, the normal walk with the soft hold
    'ext-death-server': {'n': 3, 'script': {'wait': [UP, UP], 'probe': [True, True, True], 'tick': [{'alive': True}],
                                            'dead': [False, True], 'ended': {'ovo1': C('OWN-OVPN-PING-RESTART')}},
                         'ops': [['connect', 0, 1000], ['check', 1005], ['check', 1010], ['switch', 1011], ['switch', 1140]]},
    # no good probe within EXT_FRESH s before the death: not «healthy» - the normal walk
    'ext-death-stale-probe': {'n': 3, 'script': {'wait': [UP, UP], 'probe': [True, True, True], 'tick': [{'alive': True}],
                                                 'dead': [False, True]},
                              'ops': [['connect', 0, 1000], ['check', 1005], ['check', 1100], ['switch', 1101], ['switch', 1230]]},
}


def run_py(sc):
    return TL.run_py(sc)


AGAIN_SCRIPT = {'wait': [UP, UP], 'probe': [True, True, True], 'tick': [{'alive': True}], 'dead': [False, True]}
# a13-157: `gone` beside each - the process ended by itself (its device is no way for the DNS), also after a verdict «probes failed»; then a new carrier
AGAIN_WANT = [False, False, True, True, True, False, False, False]  # before the death / after it (not reaped yet) / after the reap (the mark is exempt) / started


def again_py():
    io = R.FakeIO(copy.deepcopy(AGAIN_SCRIPT))
    t = R.Tunnel(TL.entry(3), TL.TABLE, None, TL.RUN, TL.TARGET, io=io)
    t.connect(0, 1000)
    t.check(1195)
    out = [t.again_ok(1196), t.gone]
    t.check(1200)
    out += [t.again_ok(1201), t.gone]
    t._reap(1201)
    out += [t.again_ok(1201), t.gone]
    t.switch(1201)
    out += [t.again_ok(1202), t.gone]
    return out


PYS = {k: run_py(v) for k, v in SCENS.items()}


def lua_scens():
    case = {'scens': SCENS, 'entries': {str(n): TL.entry(n) for n in sorted({v['n'] for v in SCENS.values()})}, 'run': TL.RUN,
            'table': TL.TABLE, 'target': TL.TARGET, 'stand': TL.STAND, 'adopt_in': TL.ADOPT_IN, 'entry3': TL.entry(3),
            'entry1': TL.entry(1), 'entry2': TL.entry(2), 'events': TL.EVENTS, 'lines': TL.LINES, 'marks': TL.MARKS,
            'end_cases': TL.END_CASES}
    r = subprocess.run([LUA, str(HERE / 'ov_driver_logins.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', timeout=120)
    if r.returncode != 0 or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-2000:]))
    return json.loads(r.stdout.strip().splitlines()[-1])['scens']


def logs(name, code):
    return [f for c, f in PYS[name]['logs'] if c == code]


def starts(name):
    return [x for x in PYS[name]['trace'] if x[0] == 'start']


class TunnelScenarios(unittest.TestCase):
    maxDiff = None

    def test_adopt_stale_is_said_and_marked(self):
        f = logs('adopt-stale', C('OWN-OVPN-ARGV-STALE'))
        self.assertEqual(f, [{'tunnel': 'v1', 'dev': 'ovo1', 'step': 'found', 'flags': ' '.join(DRIFT), 'n': 2}])
        self.assertEqual(PYS['adopt-stale']['out'][0], [True, None])
        self.assertEqual(logs('adopt-same', C('OWN-OVPN-ARGV-STALE')), [])
        io = R.FakeIO({'adopt': {'ovo1': 1}, 'probe': [True], 'drift': {'ovo1': DRIFT}})
        t = R.Tunnel(TL.entry(3), TL.TABLE, None, TL.RUN, TL.TARGET, io=io)
        t.adopt('ovo1', 1000)
        self.assertEqual(t.stale, DRIFT)

    def test_external_death_retries_the_same_host_once(self):
        f = logs('ext-death', C('OWN-OVPN-EXT-DEATH'))
        self.assertEqual(f[0], {'tunnel': 'v1', 'dev': 'ovo1', 'host': '10.8.0.1', 'retry': True})
        self.assertEqual((f[1]['retry'], f[1]['host']), (False, '10.8.0.1'))
        out = PYS['ext-death']['out']
        self.assertEqual((out[3]['ok'], out[3]['idx']), (True, 0))      # 1201: the SAME host again at once (no unclean pause)
        self.assertTrue(out[8]['wait'])                                 # 1216: the second death - the account's pause holds the walk
        st = starts('ext-death')
        self.assertEqual([[x[2]] for x in st], [[0], [0], [1]])         # the second death within 600 s: the normal walk (host 2)

    def test_the_exemption_is_only_that_mark_and_that_host(self):
        st = O.unclean_end({}, 1200)
        self.assertFalse(O.may_login(st, 1201, None)[0])
        self.assertTrue(O.may_login(st, 1201, None, {'ext_unclean': 1200})[0])
        self.assertFalse(O.may_login(O.unclean_end(st, 1203), 1204, None, {'ext_unclean': 1200})[0])  # a later unclean end holds
        self.assertTrue(O.may_try(st, '10.8.0.1', 1201, None, {'ext_unclean': 1200, 'ext_host': '10.8.0.1'})[0])
        self.assertFalse(O.may_try(st, '10.8.0.2', 1201, None, {'ext_unclean': 1200, 'ext_host': '10.8.0.1'})[0])
        gap = O.started({}, 1150)  # the login gap still holds the retry
        self.assertFalse(O.may_login(O.unclean_end(gap, 1200), 1201, None, {'ext_unclean': 1200})[0])

    def test_a_process_that_ends_after_failed_probes_is_gone_too(self):  # a13-157: the first verdict (VPN-OWN-125) stays, the device does not
        io = R.FakeIO({'wait': [UP], 'probe': [True] + [False] * 9, 'tick': [{'alive': False}] * 9, 'dead': [False] * 6 + [True]})
        t = R.Tunnel(TL.entry(3), TL.TABLE, None, TL.RUN, TL.TARGET, io=io)
        t.connect(0, 1000)
        for i in range(6):
            t.check(1005 + 5 * i)
        self.assertEqual((t.dead_at is not None, t.dead_by != C('OWN-OVPN-FATAL'), t.gone, t.dev), (True, True, False, 'ovo1'))
        t.check(1040)
        self.assertEqual((t.dead_by != C('OWN-OVPN-FATAL'), t.gone), (True, True))
        t.down(1041)
        self.assertFalse(t.gone)  # Codex round 2: never taken over by the next carrier

    def test_again_ok_tells_the_daemon(self):
        self.assertEqual(again_py(), AGAIN_WANT)

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_again_ok_lua_alike(self):
        self.assertEqual(lua({'op': 'again_ok', 'entry': TL.entry(3), 'table': TL.TABLE, 'run': TL.RUN, 'target': TL.TARGET,
                              'script': AGAIN_SCRIPT}), AGAIN_WANT)

    def test_server_side_end_and_stale_probe_walk_as_before(self):
        for name in ('ext-death-server', 'ext-death-stale-probe'):
            self.assertEqual(logs(name, C('OWN-OVPN-EXT-DEATH')), [], name)
            self.assertEqual([x[2] for x in starts(name)], [0, 1], name)

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_alike(self):
        got = lua_scens()
        for name in sorted(SCENS):
            with self.subTest(name=name):
                self.assertEqual(norm(got[name]), norm(json.loads(json.dumps(PYS[name]))))


class FakeT:
    """a member of the daemon for ovpn_refresh: restart() answers from `res` (pending -> a job with its gen)"""

    def __init__(self, tid, calls):
        self.id, self.calls = tid, calls
        self.st, self.cfg, self.job, self.stale, self.dev, self.table, self.res = {}, {}, None, None, None, None, None

    def restart(self, now, wait=True):
        self.calls.append([self.id, now, wait])
        r = copy.deepcopy(self.res) if self.res is not None else {'ok': None, 'pending': True, 'gen': 7}
        if r.get('pending'):
            self.job = {'gen': r['gen']}
        return r


REFRESH = [
    # t=100: v2 (a reserve, stale) restarts first, v1 (the carrier, stale) waits for REFRESH_CARRIER_AFTER
    {'now': 100, 'tunnels': {'v1': {'stale': DRIFT, 'dev': 'ovo1', 'table': 5201}, 'v2': {'stale': DRIFT, 'dev': 'ovo51', 'no_table': True},
                             'v3': {'dev': 'ovo101', 'no_table': True}}},
    {'now': 110, 'tunnels': {}},                                                    # v2's restart still connects: nothing else
    {'now': 120, 'tunnels': {'v2': {'job_done': True}}},                            # done; the carrier waits (20 s since it was seen)
    {'now': 700, 'tunnels': {'v1': {'st': {'last': 690}}}},                         # 600 s later: the account's login gap holds it
    {'now': 830, 'tunnels': {'v1': {'st': {}}}},                                    # the carrier restarts now
    {'now': 900, 'tunnels': {'v1': {'job_done': True}}},                            # nothing stale is left
]


def refresh_py(conf, ram):
    lines, calls = [], []
    app = ov_main.App(conf, ram, out=lines.append)
    app._ovlogins_in = app._ovlogins_out = lambda t, now: None  # the account's files are not under test here (the st of the fake is)
    app._ovacct_in = lambda tid, t, now: None
    app._ovacct_out = lambda tid, t, now, t0=None: None
    app._ov, app._ovcheck = {}, {}
    out = []
    for tk in REFRESH:
        for tid, x in sorted(tk['tunnels'].items()):
            t = app._ov.get(tid)
            if t is None:
                t = app._ov[tid] = FakeT(tid, calls)
            for k in ('stale', 'dev', 'table', 'res', 'st'):
                if k in x:
                    setattr(t, k, copy.deepcopy(x[k]))
            if x.get('job_done'):
                t.job = None
            if x.get('no_table'):
                t.table = None
            app._ovcheck[tid] = {'verdict': x.get('verdict') or 'alive'}
        out.append(app.ovpn_refresh(tk['now']))
    return {'out': out, 'calls': calls, 'lines': lines}


class Refresh(unittest.TestCase):
    def test_one_at_a_time_reserve_first_carrier_later_paced(self):
        d, conf, ram = dirs()
        try:
            r = refresh_py(conf, ram)
        finally:
            shutil.rmtree(d)
        self.assertEqual(r['out'], ['v2', None, None, None, 'v1', None])
        self.assertEqual(r['calls'], [['v2', 100, False], ['v1', 830, False]])
        said = [l for l in r['lines'] if C('OWN-OVPN-ARGV-STALE') in l]
        self.assertEqual(len(said), 2)
        self.assertIn('carrier=false', said[0])
        self.assertIn('carrier=true', said[1])

    def test_a_restart_that_could_not_begin_stays_stale(self):
        # Nano core98 X1: no WAN (or a spec error) before the plan - the old process still runs with the old launch: stale again after
        # REFRESH_RETRY s; a restart whose plan stopped the old process (dev gone) clears the mark
        d, conf, ram = dirs()
        try:
            lines = []
            app = ov_main.App(conf, ram, out=lines.append)
            app._ovlogins_in = app._ovlogins_out = lambda t, now: None
            app._ovacct_in = lambda tid, t, now: None
            app._ovacct_out = lambda tid, t, now, t0=None: None
            calls = []
            t = FakeT('v2', calls)
            t.stale, t.dev, t.res = DRIFT, 'ovo51', {'ok': False, 'code': C('OWN-WAN-DOWN'), 'wan_down': True}
            app._ov, app._ovcheck = {'v2': t}, {'v2': {'verdict': 'alive'}}
            self.assertEqual(app.ovpn_refresh(100), 'v2')
            self.assertEqual((t.stale, t.stale_retry), (DRIFT, 100 + app.REFRESH_RETRY))
            self.assertIn('step=retry', lines[-1])
            self.assertIsNone(app.ovpn_refresh(200))                       # the back-off holds it
            t.res = {'ok': False, 'code': C('OWN-OVPN-FATAL')}
            orig = t.restart
            t.restart = lambda now, wait=True: (setattr(t, 'dev', None), orig(now, wait))[1]  # the plan stopped the old process
            self.assertEqual(app.ovpn_refresh(400), 'v2')
            self.assertIsNone(t.stale)
            self.assertIn('step=restart', lines[-1])
            self.assertEqual([c[1] for c in calls], [100, 400])
        finally:
            shutil.rmtree(d)

    def test_a_wait_keeps_it_stale(self):
        d, conf, ram = dirs()
        try:
            app = ov_main.App(conf, ram, out=lambda l: None)
            app._ovlogins_in = app._ovlogins_out = lambda t, now: None
            app._ovacct_in = lambda tid, t, now: None
            app._ovacct_out = lambda tid, t, now, t0=None: None
            t = FakeT('v2', [])
            t.stale, t.dev, t.res = DRIFT, 'ovo51', {'ok': False, 'wait': True, 'code': C('OWN-OVPN-LOGIN-PACE')}
            app._ov, app._ovcheck = {'v2': t}, {'v2': {'verdict': 'alive'}}
            self.assertIsNone(app.ovpn_refresh(100))
            self.assertEqual(t.stale, DRIFT)
            app._ovcheck['v2'] = {'verdict': 'dead'}
            t.res = None
            self.assertIsNone(app.ovpn_refresh(200))  # a member that is not alive is never refreshed (the walk owns it)
        finally:
            shutil.rmtree(d)

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_alike(self):
        d, conf, ram = dirs()
        try:
            py = refresh_py(conf, ram)
        finally:
            shutil.rmtree(d)
        d, conf, ram = dirs()
        try:
            got = lua({'op': 'refresh', 'conf': conf, 'ram': ram, 'ticks': REFRESH})
        finally:
            shutil.rmtree(d)
        self.assertEqual(norm(got['out']), norm(py['out']))
        self.assertEqual(got['calls'], py['calls'])
        strip = lambda ls: [re.sub(r'^\S+ ', '', l) for l in ls if C('OWN-OVPN-ARGV-STALE') in l]  # noqa: E731
        self.assertEqual(len(strip(got['lines'])), len(strip(py['lines'])))


# ---- 2: the GL stop record follows the file ------------------------------------------------------------------------------------------
GLC = [{'write': {'boot': 'b1', 'at': 100, 'hosts': ['10.8.0.1'], 'any': False}, 'now': 110},
       {'now': 120},
       {'write': {'boot': 'b1', 'at': 500, 'hosts': ['10.8.0.2'], 'any': False}, 'now': 510},  # a second enable of the same boot
       {'write': {'boot': 'b0', 'at': 600, 'hosts': ['10.8.0.3'], 'any': False}, 'now': 610},  # another boot's record
       {'remove': True, 'now': 620}]


def glcool_py(conf, ram):
    app = ov_main.App(conf, ram, out=lambda l: None)
    app.ctx.boot_id = lambda: 'b1'
    out = []
    for s in GLC:
        p = os.path.join(ram, 'gl-ovpn-cool.json')
        if 'write' in s:
            with open(p, 'w') as f:
                json.dump(s['write'], f)
        if s.get('remove'):
            os.remove(p)
        out.append(app._glcool_now(s['now']))
    return out


class GlCool(unittest.TestCase):
    def test_the_daemon_follows_a_new_record(self):
        d, conf, ram = dirs()
        try:
            out = glcool_py(conf, ram)
        finally:
            shutil.rmtree(d)
        self.assertEqual([x and x['hosts'] for x in out], [['10.8.0.1'], ['10.8.0.1'], ['10.8.0.2'], None, None])

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_alike(self):
        d, conf, ram = dirs()
        try:
            py = glcool_py(conf, ram)
        finally:
            shutil.rmtree(d)
        d, conf, ram = dirs()
        try:
            got = lua({'op': 'glcool', 'conf': conf, 'ram': ram, 'steps': GLC})
        finally:
            shutil.rmtree(d)
        self.assertEqual(norm(got), norm(py))


# ---- 3: A-04 anchor / A-06 urgent withdrawal -----------------------------------------------------------------------------------------
W0 = 1800000000
SNAP = PE.snapshot({'failed_at': {'t1': {'s2': 990}}, 'walk_ep': {'t1': 980}}, {'v1': {'held': {'10.8.0.2': 2700}}})


def anchor_cases():
    """boot 1 (NTP) writes at 1000 -> 60 s off -> boot 2 restores at 40 without NTP (reage pending) and writes at 300 BEFORE NTP -> 120 s
    off -> boot 3: (a) NTP at the restore, (b) no NTP, NTP later."""
    f1 = PE.file(SNAP, 'b1', 1000, W0 + 1000, True)
    snap2, info2 = PE.restore(f1, 'b2', 40, 0, False, {})
    f2 = PE.file(snap2, 'b2', 300, 0, False, None, info2['reage'])
    wall3 = W0 + 1000 + 60 + 300 + 120 + 30  # true wall at boot 3 uptime 30
    return f1, info2, f2, wall3


class Anchor(unittest.TestCase):
    maxDiff = None

    def test_a_write_before_ntp_keeps_the_anchor(self):
        f1, info2, f2, wall3 = anchor_cases()
        self.assertNotIn('wall', f2)
        self.assertEqual(f2['reage']['w'], info2['reage']['w'] + 300)
        # (a) NTP at the next restore: the restored values of boot 1 move by BOTH gaps (60 + 120 s)
        snap3, info3 = PE.restore(f2, 'b3', 30, wall3, True, {})
        self.assertEqual((info3['clock'], info3['off']), ('anchor', 180))
        self.assertEqual(snap3['ctl']['walk_ep'], {'t1': 980 - 1000 - 300 - 180})
        self.assertEqual(snap3['hosts']['v1']['held'], {'10.8.0.2': 2700 - 1000 - 300 - 180})
        # (b) no NTP at the restore: the anchor waits for NTP (walk_reage) and moves the same values then
        snap4, info4 = PE.restore(f2, 'b3', 30, 0, False, {})
        self.assertEqual(info4['clock'], 'unknown')
        snap5, r5 = PE.reage(snap4, info4['reage'], 50, wall3 + 20, {})
        self.assertEqual(r5['off'], 180)
        self.assertEqual(snap5['ctl']['walk_ep'], {'t1': 980 - 1000 - 300 - 180})
        # a write with the clock synchronised carries the wall, never the anchor
        self.assertNotIn('reage', PE.file(SNAP, 'b2', 300, W0, True, None, info2['reage']))

    def test_a_long_double_gap_ends_the_episode(self):
        f1, info2, f2, wall3 = anchor_cases()
        snap3, info3 = PE.restore(f2, 'b3', 30, wall3 + 7200, True, {})
        self.assertEqual(info3['clock'], 'anchor')
        self.assertNotIn('walk_ep', snap3['ctl'])

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_alike(self):
        f1, info2, f2, wall3 = anchor_cases()
        snap2, _ = PE.restore(f1, 'b2', 40, 0, False, {})
        pf = [{'snap': snap2, 'boot': 'b2', 'now': 300, 'wall': 0, 'synced': False, 'rec': info2['reage']},
              {'snap': snap2, 'boot': 'b2', 'now': 300, 'wall': W0, 'synced': True, 'rec': info2['reage']}]
        got = lua({'op': 'pfile', 'cases': pf})
        self.assertEqual(norm(got), norm([PE.file(c['snap'], c['boot'], c['now'], c['wall'], c['synced'], None, c['rec']) for c in pf]))
        rs = [{'saved': f2, 'boot': 'b3', 'now': 30, 'wall': wall3, 'synced': True},
              {'saved': f2, 'boot': 'b3', 'now': 30, 'wall': 0, 'synced': False},
              {'saved': f2, 'boot': 'b3', 'now': 30, 'wall': wall3 + 7200, 'synced': True},
              {'saved': f2, 'boot': 'b3', 'now': 30, 'wall': wall3 + 2 * 86400, 'synced': True},
              {'saved': f2, 'boot': 'b2', 'now': 400, 'wall': 0, 'synced': False}]
        want = [list(PE.restore(json.loads(json.dumps(c['saved'])), c['boot'], c['now'], c['wall'], c['synced'], {})) for c in rs]
        self.assertEqual(norm(lua({'op': 'restore', 'cases': rs})), norm(json.loads(json.dumps(want))))


def walk_wan_py(conf, ram):
    app = ov_main.App(conf, ram, out=lambda l: None)
    app.ctx.boot_id = lambda: 'b1'
    app.ctx.clock = lambda: 0
    app.ctx.wall = lambda: W0
    app.clock_synced = lambda: True
    st1 = {'wan': 'up', 'failed_at': {'t1': {'s1': 5, 's2': 95}}, 'walk_ep': {'t1': 5}}
    app.walk_save(st1, 0)
    path = os.path.join(conf, PE.FILE)
    f0 = Path(path).read_text()
    st3 = dict(copy.deepcopy(st1), wan='down')
    st4 = app.walk_wan({'wan': 'up'}, st3, {}, 100)
    app.walk_save(st4, 100)
    return {'first': True, 'written': Path(path).read_text() != f0, 'urg': bool(getattr(app, '_wurg', False)),
            'file': ov_exec.read_json(path)}


class UrgentWithdraw(unittest.TestCase):
    def test_written_while_the_wan_is_down(self):
        d, conf, ram = dirs()
        try:
            r = walk_wan_py(conf, ram)
        finally:
            shutil.rmtree(d)
        self.assertTrue(r['written'])
        self.assertFalse(r['urg'])
        self.assertEqual(r['file']['ctl']['failed_at'], {'t1': {'s1': 5}})

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_alike(self):
        d, conf, ram = dirs()
        try:
            py = walk_wan_py(conf, ram)
        finally:
            shutil.rmtree(d)
        d, conf, ram = dirs()
        try:
            got = lua({'op': 'walk_wan', 'conf': conf, 'ram': ram})
        finally:
            shutil.rmtree(d)
        self.assertEqual((got['written'], got['urg'], norm(got['file']['ctl'])), (py['written'], py['urg'], norm(py['file']['ctl'])))


# ---- 4: AR-09 the watchdog and the GL hold ------------------------------------------------------------------------------------------
@unittest.skipUnless(SH, 'no sh')
class WatchdogHold(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.conf, self.ram, self.proc = (os.path.join(self.d, x) for x in ('conf', 'ram', 'proc'))
        for p in (self.conf, self.ram, self.proc):
            os.makedirs(p)
        with open(os.path.join(self.proc, 'uptime'), 'w') as f:
            f.write('1010.50 100.00\n')
        self.put('mode.json', {'mode': 'restoring'})
        self.put('gl-hold.json', {'t': 1, 'reason': 'owner', 'devs': ['wgclient1']})

    def tearDown(self):
        shutil.rmtree(self.d)

    def put(self, name, data, ram=False):
        with open(os.path.join(self.ram if ram else self.conf, name), 'w') as f:
            f.write(json.dumps(data))

    def daemon(self, up):
        self.put('heartbeat.json', {'t': up, 'up': up, 'pid': 4242, 'ready': True}, ram=True)
        os.makedirs(os.path.join(self.proc, '4242'), exist_ok=True)
        with open(os.path.join(self.proc, '4242', 'cmdline'), 'wb') as f:
            f.write(b'/usr/bin/lua\0/usr/lib/homensai-ov/lua/ov_main.lua\0daemon\0')

    def wd(self):
        env = dict(os.environ, OV_CONF=self.conf, OV_RAM=self.ram, OV_PROC=self.proc, OV_STALE='90', OV_CMD='echo CMD',
                   OV_LOGGER='true', OV_INIT=os.path.join(self.d, 'none'))
        return subprocess.run([SH, str(WATCHDOG)], env=env, capture_output=True, text=True, timeout=60).stdout

    def test_the_hold_with_a_live_daemon_is_normal(self):
        self.daemon(1000)
        for _ in range(3):
            out = self.wd()
            self.assertIn('VPN-OWN-015 watchdog=hold mode=restoring', out)
            self.assertNotIn('recover', out)
        self.assertFalse(os.path.exists(os.path.join(self.ram, 'watchdog.strikes')))

    def test_a_silent_daemon_or_no_hold_is_still_an_interrupted_transition(self):
        self.daemon(800)  # 210 s old
        self.assertIn('strike=1 why=interrupted-restoring', self.wd())
        self.assertIn('CMD recover watchdog', self.wd())
        os.remove(os.path.join(self.conf, 'gl-hold.json'))
        self.daemon(1000)
        self.assertIn('strike=1 why=interrupted-restoring', self.wd())


# ---- 5: AR-20 the blind rearm + the doors to «direct» -------------------------------------------------------------------------------
def desired_state(fw=None):
    m = edited()
    d = ov_model.desired(m, None, {'local': [], 'direct': [], 'wan': ['eth0'], 'dns': 3053, 'conntrack': True, 'lane_dns': [],
                                   'ovpn_dev': [], 'ovpn_addr': {}, 'fw': fw, 'noct': False})
    return json.loads(json.dumps(d))


class Rearm(unittest.TestCase):
    maxDiff = None

    def test_steps(self):
        d = desired_state()
        steps = ov_plan.rearm_steps(d)
        tables = sorted({r['table'] for r in d['routes']} | set(d.get('holes') or []))
        self.assertEqual([s['argv'][-3] for s in steps[:-1]], [str(t) for t in tables])
        self.assertTrue(all(s['argv'][:4] == ['ip', 'route', 'replace', 'blackhole'] for s in steps[:-1]))
        self.assertEqual(steps[-1]['argv'], ['nft', '-f', '/dev/stdin'])
        self.assertIn('hv_ov_out', steps[-1]['stdin'])
        self.assertFalse([s for s in steps if s['argv'][:2] == ['ip', 'rule']], 'never an ip rule without a read')
        ipt = ov_plan.rearm_steps(dict(d, fw='ipt'))
        self.assertEqual([s['argv'][0] for s in ipt[-3:]], ['nft', 'iptables-restore', 'sh'])
        self.assertEqual(ov_plan.rearm_steps(None), [])

    def app_run(self, fail=()):
        d, conf, ram = dirs()
        try:
            lines, runs = [], []
            app = ov_main.App(conf, ram, out=lines.append)

            def run(argv, stdin=None, timeout=None, max_out=None):
                runs.append([' '.join(argv), stdin is not None])
                return (1, '', '') if argv[0] in fail else (0, '', '')
            app.ctx.run = run
            app.committed = lambda: desired_state()
            for _ in range(25):
                app.kernel_unread({'code': C('OWN-STATE-UNKNOWN')})
            return {'runs': runs, 'lines': lines}
        finally:
            shutil.rmtree(d)

    def test_app_rearms_every_10_unread_ticks(self):
        r = self.app_run()
        n = len(ov_plan.rearm_steps(desired_state()))
        self.assertEqual(len(r['runs']), 2 * n)  # ticks 10 and 20
        said = [l for l in r['lines'] if C('OWN-KILLSWITCH-REARM') in l]
        self.assertEqual(len(said), 1)  # once per streak while the result stays the same
        self.assertIn('ok=true', said[0])
        bad = self.app_run(fail=('nft',))
        said = [l for l in bad['lines'] if C('OWN-KILLSWITCH-REARM') in l]
        self.assertIn('ok=false', said[0])
        self.assertIn('failed=nft_-f', said[0])  # say() writes a space of a value as _

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_alike(self):
        states = [desired_state(), dict(desired_state(), fw='ipt'), {'owned': []}]
        self.assertEqual(norm(lua({'op': 'rearm_steps', 'states': states})), norm([ov_plan.rearm_steps(s) for s in states]))
        d, conf, ram = dirs()
        try:
            got = lua({'op': 'rearm_app', 'conf': conf, 'ram': ram, 'state': desired_state(), 'ticks': 25, 'fail': ['nft']})
        finally:
            shutil.rmtree(d)
        py = self.app_run(fail=('nft',))
        self.assertEqual(got['runs'], py['runs'])
        self.assertEqual([re.sub(r'^\S+ ', '', l) for l in got['lines'] if C('OWN-KILLSWITCH-REARM') in l][:1] != [], True)


class DirectDoors(unittest.TestCase):
    """AR-20 invariant: the LAN reaches the internet outside our tunnels only through the three doors the owner opens - direct_ifaces (a
    network left to GL), hold_gl=false (the return to GL without our block) and all_dead='gl' (the return when every server is dead)."""

    def test_direct_only_from_direct_ifaces(self):
        for direct in ([], ['br-guest'], ['br-guest', 'eth0']):
            d = ov_model.desired(edited(), None, {'local': [], 'direct': direct, 'wan': ['eth0'], 'dns': 3053, 'conntrack': True,
                                                  'lane_dns': [], 'ovpn_dev': [], 'ovpn_addr': {}})
            self.assertEqual(d.get('direct') or [], [x for x in direct if x != 'eth0'], direct)
            text = ov_plan.nft_text(d['owned'], d['lanes'], d.get('local'), d.get('dns'), None, d.get('direct'))
            self.assertIn('hv_ov_out', text)
            for x in d.get('direct') or []:
                self.assertIn(x, text)

    def test_all_dead_returns_to_gl_only_by_the_setting(self):
        m = edited()
        for setting, want in (('killswitch', False), ('gl', True)):
            st, seen = {}, set()
            cfg = {'all_dead': setting, 'all_dead_gl_after': 30, 'return_primary': 'never', 'attempts_per_min': 99}
            for now in range(1000, 1400, 5):
                act, st = ov_ctl.decide(m, st, {'t1': False, 'v1': False}, now, cfg)
                seen.add(act['do'])
                if act['do'] in ('server', 'restart', 'switch'):
                    st = ov_ctl.after(st, act, False, now, cfg, m)
            self.assertEqual('gl-restore' in seen, want, setting)

    def test_the_return_keeps_the_block_unless_hold_gl_is_off(self):
        d, conf, ram = dirs()
        try:
            app = ov_main.App(conf, ram, out=lambda l: None)
            app.model = lambda: edited()
            app.gl_facts = lambda auto=False: {'names': ['wgclient1']}
            app.wan_devs_read = lambda: None
            b = {'up': ['wgclient1'], 'links': [], 'clients': ['wgclient1']}
            app.settings['hold_gl'] = True
            keep = app.hold_keep(b, 'owner')
            self.assertIsNotNone(keep)
            self.assertTrue(keep.get('closed'))
            app.settings['hold_gl'] = False
            self.assertIsNone(app.hold_keep(b, 'owner'))
        finally:
            shutil.rmtree(d)


# ---- 6: AR-19 --------------------------------------------------------------------------------------------------------------------------
class DirSync(unittest.TestCase):
    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_syncs_the_directory_after_the_rename(self):
        d = tempfile.mkdtemp()
        try:
            got = lua({'op': 'dir_sync', 'path': os.path.join(d, 'x', 'f.json')})
        finally:
            shutil.rmtree(d)
        if got['nixio']:
            self.skipTest('nixio present: the directory is fsynced by nixio')
        self.assertEqual((got['sync'], got['nosync']), (1, 0))


# ---- 7: AR-07 one default per knob ------------------------------------------------------------------------------------------------------
def js_def(row_id):
    text = (ROUTER / 'ui' / 'settings_table.js').read_text(encoding='utf-8')
    m = re.search(r"\{id:'%s',[^\n]*?def:(\d+)" % re.escape(row_id), text)
    return int(m.group(1)) if m else None


class Defaults(unittest.TestCase):
    def table(self):
        inv = (ROUTER / 'files' / 'usr' / 'lib' / 'homensai-vpn' / 'inventory.lua').read_text(encoding='utf-8')
        m = re.search(r'main\.account_sessions_other=\(other and other<=50\) and other or (\d+)', inv)
        return {
            'sessions_others': {'ov_stops.knob': S.knob('sessions_others'), 'SETTINGS': ov_main.SETTINGS['sessions_others'],
                                'ov_ctl.CFG': ov_ctl.CFG['sessions_others'], 'ov_ovpn.CFG': O.CFG['sessions_others'],
                                'product_map unset': ov_main.product_map({'account_sessions_other': None})['sessions_others'],
                                'product_map bad': ov_main.product_map({'account_sessions_other': 'x'})['sessions_others'],
                                'settings_table.js': js_def('acc_other'), 'inventory.lua': int(m.group(1)) if m else None},
            'fails_needed': {'ov_stops': S.val('fails_needed'), 'SETTINGS': ov_main.SETTINGS['fails_needed'],
                             'settings_table.js': js_def('fails_needed')},
        }

    def test_key_to_default(self):
        want = {'sessions_others': 2, 'fails_needed': 2}  # owner 28.11 13:35 / owner 02.12 14:00 (3 from 26.11)
        for key, rows in self.table().items():
            for where, v in rows.items():
                self.assertEqual(v, want[key], '%s in %s' % (key, where))
        cfg = (ROUTER / 'files' / 'usr' / 'lib' / 'homensai-vpn' / 'setup_config.py').read_text(encoding='utf-8')
        self.assertIn('other devices 0..50 (default 2', cfg)

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_alike(self):
        d, conf, ram = dirs()
        try:
            got = lua({'op': 'defaults', 'conf': conf, 'ram': ram})
        finally:
            shutil.rmtree(d)
        self.assertEqual(got, {'knob': 2, 'settings': 2, 'fails': 2, 'map': 2, 'map_bad': 2, 'ovpn': 2})  # a12-112 owner 02.12


# ---- 9: the owner's leave -----------------------------------------------------------------------------------------------------------------
class Leave(Twin):
    CFG = {'server_order': 'fastest', 'attempts_per_min': 99, 'restart': 'off', 'return_primary': 'never'}

    def five(self):
        m = edited()
        m['servers'] += [wg('s7', '203.0.113.7'), wg('s8', '203.0.113.8')]
        m['tunnels'][0]['servers'] += ['s7', 's8']
        return m

    def leave(self, m, st, gone, now=1000):
        return self.call('ov_ctl.decide_leave', ov_model.effective(m), ov_ctl._st(st), {'t1': True, 'v1': True}, now, dict(self.CFG), {},
                         True, {}, gone)

    def test_background_live_servers_first(self):
        m = self.five()
        srv(m, 's1')['enabled'] = False
        self.assertEqual(self.leave(m, {}, ['t1'])[0]['server'], 's2')                                     # no background answer
        act, _ = self.leave(m, {'warm': {'ok': {'s8': 995}, 'last': 995}}, ['t1'])
        self.assertEqual((act['server'], act['wait']), ('s8', True))                                         # the live one first
        act, _ = self.leave(m, {'warm': {'ok': {'s8': 100}, 'last': 100}}, ['t1'])                          # an old answer: no
        self.assertEqual(act['server'], 's2')

    def test_leave_waits_for_the_third_initiation(self):
        d, conf, ram = dirs()
        try:
            app = ov_main.App(conf, ram, out=lambda l: None)
            self.assertEqual(app.leave_hs(), S.val('dead_wait') + 1)
            self.assertGreaterEqual(app.leave_hs(), 12)
            app.settings['handshake_wait'] = 20
            self.assertEqual(app.leave_hs(), 20)
            calls = []
            app.converge = lambda *a, **k: calls.append(k.get('hs')) or None
            app.want = lambda m, only=None: {}
            app.proof_outcome = lambda *a: None
            app.wan_up = lambda: True
            m = edited()
            st = ov_ctl._st({})
            act = {'do': 'server', 'code': C('OWN-SERVER-CHANGE'), 'tunnel': 't1', 'server': 's2', 'leave': True, 'channel': 'c1'}
            app.run_action(m, act, st, 1000, ov_ctl._cfg({}), False)
            app.run_action(m, dict(act, leave=False), st, 1000, ov_ctl._cfg({}), False)
            app.run_action(m, act, st, 1000, ov_ctl._cfg({}), True)
            self.assertEqual(calls, [20, None, None])
        finally:
            shutil.rmtree(d)
        if LUA:
            d, conf, ram = dirs()
            try:
                got = lua({'op': 'leave_hs', 'conf': conf, 'ram': ram, 'settings': [{}, {'handshake_wait': 20}]})
            finally:
                shutil.rmtree(d)
            self.assertEqual(got, [S.val('dead_wait') + 1, 20])


# ---- 10: the enable walks the pair's WireGuard servers (stand -97 28.11: one silent host aborted the enable without a word) -----------
ENABLE_CASES = [
    {'name': 'third-answers', 'live': ['s3'], 'step': 12},
    {'name': 'none-answers', 'live': [], 'step': 12},
    {'name': 'window-ends', 'live': ['s3'], 'step': 130},  # every try 130 s: the window (120 s) ends after s2
    {'name': 'not-silent', 'live': [], 'step': 12, 'loud': True},
]


def enable_model():
    m = edited()
    m['servers'] += [wg('s7', '203.0.113.7')]
    m['tunnels'][0]['servers'] += ['s7']
    return m


def enable_py(conf, ram, case):
    lines, kinds, saved = [], [], []
    app = ov_main.App(conf, ram, out=lines.append)
    clk = [1000]
    app.ctx.clock = lambda: clk[0]
    app.want = lambda m, only=None: {'links': [], 'peers': [], 'routes': [], 'rules': [], 'owned': [], 'lanes': [], 'only': only}

    def converge(m, desired, kind='apply', fail_closed=True, async_devs=None, hs=None):
        kinds.append([kind, hs])
        if kind != 'boot-pair':
            return {'phase': 'COMMITTED', 'waited': []}
        clk[0] += case['step']
        c = next(x for x in m['channels'] if x['role'] == 'pair')
        t = next(x for x in m['tunnels'] if x['id'] == c['active'])
        if t['active'] in case['live']:
            return {'phase': 'COMMITTED', 'waited': [[t['dev'], 3, True]]}
        return {'phase': 'ROLLED-BACK', 'waited': [] if case.get('loud') else [[t['dev'], hs, False]]}
    app.converge = converge
    app.save_model = lambda m: saved.append(next(x for x in m['tunnels'] if x['id'] == 't1')['active'])
    app.lanes_sync = lambda m, force=False: None
    ok = app.bring_up(enable_model())
    em = app._enable_model
    return {'ok': ok, 'walk': app._enable_walk, 'active': next(x for x in em['tunnels'] if x['id'] == 't1')['active'], 'saved': saved,
            'kinds': kinds, 'said': [l.split(' ', 1)[1] for l in lines if C('OWN-SERVER-CHANGE') in l]}


class EnableWalk(unittest.TestCase):
    maxDiff = None

    def run_all(self):
        out = {}
        for c in ENABLE_CASES:
            d, conf, ram = dirs()
            try:
                out[c['name']] = enable_py(conf, ram, c)
            finally:
                shutil.rmtree(d)
        return out

    def test_walks_then_gives_up(self):
        r = self.run_all()
        hs = S.val('dead_wait') + 1
        a = r['third-answers']
        self.assertTrue(a['ok'])
        self.assertEqual((a['walk']['tried'], a['active'], a['saved']), (['t1:s1', 't1:s2', 't1:s3'], 's3', ['s3']))
        self.assertEqual([k for k in a['kinds'] if k[0] == 'boot-pair'], [['boot-pair', hs]] * 3)
        self.assertEqual(a['kinds'][-1][0], 'boot-all')
        n = r['none-answers']
        self.assertFalse(n['ok'])
        self.assertEqual((n['walk']['tried'], n['walk']['ovpn']), (['t1:s1', 't1:s2', 't1:s3', 't1:s7'], ['v1']))
        w = r['window-ends']
        self.assertFalse(w['ok'])
        self.assertEqual(w['walk']['tried'], ['t1:s1', 't1:s2'])
        self.assertEqual(r['not-silent']['walk']['tried'], [])

    def test_the_abort_is_said(self):
        d, conf, ram = dirs()
        try:
            lines = []
            app = ov_main.App(conf, ram, out=lines.append)
            app.mode_allowed = lambda: {'ok': True}
            app.mode = lambda: 'off'
            app.gate = lambda boot=False: {'ok': True, 'reasons': []}
            app.model = enable_model
            app.gl_backup_read = lambda why=None: None
            app.gl_backup = lambda: {}
            app.gl_backup_write = lambda b: True
            app.boot_notes = app.wan_mtu_read = app.walk_clear = app.gl_backup_retire = lambda *a: None
            app.enable_claim = lambda kept: None
            app.stale_devs_drop = lambda m: []
            app.set_mode = lambda m: None
            app.bring_up = lambda m: setattr(app, '_enable_walk', {'tried': ['t1:s1', 't1:s2'], 's': 24, 'ovpn': ['v1']}) or False
            app.converge = lambda *a, **k: {'phase': 'COMMITTED'}
            app.cmd_enable()
            said = [l for l in lines if C('OWN-ENABLE-ABORTED') in l]
            self.assertEqual(len(said), 1)
            for part in ('tried=t1:s1,t1:s2', 'seconds=24', 'ovpn=v1', 'why=silent'):
                self.assertIn(part, said[0])
            self.assertEqual(ov_main.App.notice_kind(C('OWN-ENABLE-ABORTED'), [['tried', 'x']])[0], 'enable-failed')
        finally:
            shutil.rmtree(d)

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_alike(self):
        py = self.run_all()
        for c in ENABLE_CASES:
            d, conf, ram = dirs()
            try:
                got = lua({'op': 'enable_walk', 'conf': conf, 'ram': ram, 'case': c, 'model': enable_model()})
            finally:
                shutil.rmtree(d)
            p = py[c['name']]
            with self.subTest(case=c['name']):
                self.assertEqual(got['ok'], p['ok'])
                self.assertEqual(norm(got['walk']), norm(p['walk']))
                self.assertEqual((got['active'], norm(got['saved'])), (p['active'], norm(p['saved'])))
                self.assertEqual(got['kinds'], p['kinds'])
                self.assertEqual(len(got['said']), len(p['said']))


if __name__ == '__main__':
    unittest.main()
