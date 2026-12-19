# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a13-143 C (MT3000 18-19.12.2026, -142): `VPN-OWN-073 lane=c3 tunnel=v3` (OWN-LANE-DOWN, numeric 005-015-073: «линия не работает,
её туннель не отвечает») was logged again every 300 s - 181 lines in 13.4 h - while the account pause allowed no host of the OpenVPN lane
c3: each lane restart (do=restart every 300 s) cleared the said note of the lane (_lnote[c3]) although its OpenVPN step only repeated an
already said refusal (VPN-OWN-126 OWN-OVPN-NO-CANDIDATE «ни один хост OpenVPN сейчас не разрешён», quiet since a13-142 F3) and did nothing.
  N-1  the executor allows no host (126, no login made): 073 is said ONCE; a repeated refusal keeps the said note of the lane
  N-2  the same for the repeated account wait (VPN-OWN-243 OWN-OVPN-LOGIN-GAP «пауза между входами аккаунта», res.wait, the same key)
  N-3  a real outcome ends it: a started login (live=pending), another answer (VPN-OWN-127 OWN-OVPN-HOST-PAUSE), a new wait key or another
       note code -> the next 073 is said again
  N-4  a WireGuard lane restart (run_action) re-says 073 after every restart as before; a stale quiet flag never leaks into it
  N-5  ovpn_action itself sets the quiet flag (py App._ovquiet, lua App.ovquiet) only on the two «repeat, nothing done» paths
The REAL cmd_tick runs (both twins: ov_driver_lnote143.lua); only its world edges and the decisions are stubbed: ov_provctl.decide_providers
(a quiet pair), ov_ctl.decide_lanes (the scripted lane plan), the executor (FakeT answers), the kernel read and the probes."""
import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
from test_ov_srv import wg, host, entry  # noqa: E402

LUA = shutil.which('lua5.1') or shutil.which('lua')
C = ov_codes.code
DOWN = C('OWN-LANE-DOWN')        # VPN-OWN-073
RESTART = C('OWN-TUNNEL-RESTART')  # VPN-OWN-065
NONE = {'ok': False, 'code': C('OWN-OVPN-NO-CANDIDATE'), 'why': []}           # 126: no host allowed, nothing started
FAIL = {'ok': False, 'code': C('OWN-OVPN-HOST-PAUSE'), 'retry_at': 999, 'idx': 0}  # 127: another answer
PEND = {'ok': False, 'pending': True, 'gen': 7}                                 # a login was started
WAIT = {'ok': False, 'wait': True, 'code': C('OWN-OVPN-LOGIN-GAP'), 'retry_at': 2000}  # 243: the account gap


def model():
    """The pair c1 = WireGuard t1; the lane c3 = OpenVPN v3 (the stand's lane); the lane c2 = WireGuard t2."""
    return {'schema': 1, 'country_mode': 'strict',
            'identities': [{'id': 'i1', 'address': ['10.5.0.2/32'], 'mtu': 1420, 'provider': 'nordvpn'}],
            'servers': [wg('s1', '203.0.113.1'), wg('s2', '203.0.113.2', 'nl')],
            'tunnels': [{'id': 't1', 'dev': 'ovw1', 'kind': 'wg', 'identity': 'i1', 'servers': ['s1'], 'other': [], 'active': 's1',
                         'countries': ['de'], 'cost': 0},
                        {'id': 't2', 'dev': 'ovw2', 'kind': 'wg', 'identity': 'i1', 'servers': ['s2'], 'other': [], 'active': 's2',
                         'countries': ['nl'], 'cost': 0}],
            'openvpn': [entry('v3', [host('198.51.100.3', id='h3', country='pl')])],
            'channels': [{'id': 'c1', 'role': 'pair', 'table': 5201, 'prio': 5290, 'members': ['t1'], 'active': 't1', 'primary': 't1'},
                         {'id': 'c3', 'role': 'lane', 'table': 5203, 'prio': 5213, 'mark': '0x00030000', 'members': ['v3'],
                          'active': 'v3', 'targets': {'set': 'dst_net1', 'list': '/etc/x.list'}},
                         {'id': 'c2', 'role': 'lane', 'table': 5202, 'prio': 5212, 'mark': '0x00020000', 'members': ['t2'],
                          'active': 't2', 'targets': {'set': 'dst_net1', 'list': '/etc/y.list'}}],
            'own': {'v': 1, 'rev': 3, 'edits': True}, 'notes': []}


LCFG = {'dst_net1': {'character': 'normal', 'other_country': True, 'other_protocol': True, 'return_after': 300,
                     'probe_targets': ['1.1.1.1']}}


def note(ch, tid, code=DOWN):
    return {'channel': ch, 'tunnel': tid, 'code': code, 'retry_at': None}


def quiet(now, ch='c3', tid='v3', code=DOWN):
    """a tick of the lane plan without a step: the lane's state note only (ov_ctl.decide_lanes: no repair now -> 073)"""
    return {'now': now, 'la': {'do': 'none', 'code': C('OWN-PLAN-NOOP'), 'lane': True, 'notes': [note(ch, tid, code)]}}


def step(now, res, ch='c3', tid='v3', **k):
    """a tick with the lane's restart (ov_ctl.decide_lanes: every restart_every = 300 s; the shape of its act - no 073 note of the lane in
    this tick, the said one comes from ctl.json); `res` = the executor's answer"""
    return dict({'now': now, 'res': res, 'la': {'do': 'restart', 'code': RESTART, 'async': True, 'lane': True, 'notes': [],
                                                'channel': ch, 'tunnel': tid, 'optional': True}}, **k)


# N-1 / N-3: the stand's run (no host allowed every 300 s), then a started login, then another answer, then another note code
NOHOST = [quiet(0), step(5, NONE), quiet(10), step(300, NONE), quiet(305), step(600, NONE), quiet(605),
          step(900, PEND), quiet(905), step(1200, NONE), quiet(1205), step(1500, NONE), quiet(1505),
          step(1800, FAIL), quiet(1805), step(2100, NONE), quiet(2105), step(2400, NONE), quiet(2405),
          quiet(2410, code=C('OWN-BUDGET')), quiet(2415)]
# N-2 / N-3: the repeated account wait, then a new wait key (retry_at moved)
WAITS = [quiet(0), step(5, WAIT), quiet(10), step(300, WAIT), quiet(305), step(600, WAIT), quiet(605),
         step(900, dict(WAIT, retry_at=2600)), quiet(905)]
# N-4: a WireGuard lane restarts every 300 s (run_action): 073 again after each, the stale quiet flag of a pair step never leaks
WG = [quiet(0, 'c2', 't2'), step(5, None, 'c2', 't2'), quiet(10, 'c2', 't2'), step(300, None, 'c2', 't2', stale=True),
      quiet(305, 'c2', 't2')]
# N-5: the flag of ovpn_action itself, per path
FLAG = [NONE, NONE, PEND, NONE, FAIL, NONE, NONE, WAIT, WAIT, dict(WAIT, retry_at=2600)]


class FakeT:
    dev = None
    job = None
    idx = None

    def __init__(self):
        self.cur = None
        self.entry = {}

    def restart(self, now=None, wait=True):
        return copy.deepcopy(self.cur)

    def switch(self, now=None, wait=True, blame=True, want=None):
        return copy.deepcopy(self.cur)

    def wan_restored(self, now, since=None):
        return None


def py_app(d, steps_said):
    import ov_main
    os.makedirs(os.path.join(d, 'ram'), exist_ok=True)
    app = ov_main.App(os.path.join(d, 'conf'), os.path.join(d, 'ram'), out=lambda line: None)
    app.say = lambda code, fields=None: steps_said.append([code, [[k, v] for k, v in (fields or []) if v is not None]])
    t = FakeT()
    app._ov = {'v3': t}
    app._ov_step = lambda tid, tt, now, fn: fn()
    app.ovpn_ep = lambda st: None
    app.ovpn_claim = lambda *a: False
    app.wan_up = lambda: True
    return app, t


def run_py(steps):
    """The REAL App.cmd_tick per step; the world and the decisions stubbed -> [[said lines], ...] per tick"""
    import ov_main
    ov_ctl, ov_provctl, ov_ovprobed, ov_lossd = ov_main.ov_ctl, ov_main.ov_provctl, ov_main.ov_ovprobed, ov_main.ov_lossd
    d = tempfile.mkdtemp()
    try:
        said = []
        app, t = py_app(d, said)
        clock = {'now': 0}
        app.ctx.clock = lambda: clock['now']
        app.ctx.wall = lambda: 1.8e9 + clock['now']
        app.ctx.sleep = lambda s: None
        app.ctx.run = lambda argv, *a, **k: (0, '', '')
        m = model()
        app.mode = lambda: 'on'
        app.mode_allowed = lambda: {'ok': True, 'bad': False}
        app.model = lambda: copy.deepcopy(m)
        app.own_sync = lambda x: None
        app.own_purge = lambda x: x
        app.tick_guard = lambda full: ({'code': C('OWN-PLAN-NOOP'), 'observed': {'links': []}, 'handshakes': {}}, False)
        app.tick_gate = lambda now: None
        app._frozen = False
        app.walk_restore = lambda: None
        app.walk_reage = lambda raw, now, cfg: raw
        app.walk_freeze = lambda raw, now: raw
        app.prov_attach = lambda full, mm, st: (full, mm)
        app.ovpn_countries = lambda: {}
        app.settings_changed = lambda x: False
        app.direct_note = app.nets_note = app.wan_note = lambda: None
        app.lanes_sync = lambda *a, **k: {}
        app.dns_ensure = lambda *a, **k: None
        app.lanes_cfg = lambda x: copy.deepcopy(LCFG)
        app.probe_many = lambda items: {}
        app.ovpn_probe = lambda mm, now: {}
        app.ovpn_settle = lambda st, now, cfg, mm: st
        app.ovpn_dev_follow = lambda x: None
        app.rx_window = lambda *a: {}
        app.clock_synced = lambda: True
        app.judge_tick = lambda probes, *a: probes
        app.online_tick = lambda probes, *a: probes
        app.analog_step = lambda mm, probes, *a: probes
        app.trans_observe = lambda *a: None
        app.ping_note = lambda *a: None
        app.own_gone = lambda x: []
        app.manual_holds = lambda *a: {}
        app.ovpn_probe_in = lambda *a: None
        app.ovpn_next = lambda now: {'v3': False}
        app.ovpn_waits = lambda now: ({}, {})
        app.ovpn_hosts_now = lambda: {}
        app.ovpn_cap_facts = lambda: None
        app.ovpn_untried = lambda now: {}
        app.ovpn_flight = lambda: ({}, {})
        app.ovpn_try = lambda now: {}
        app.ovpn_retry = lambda: {}
        app.nl_observe = lambda *a: None
        app.egress_write = lambda *a: None
        app.walk_wan = lambda raw, st, act, now: st
        app.owner_pick_take = lambda *a: None
        app.owner_walk_step = lambda *a: None
        app.own_leave = lambda full, mm, st, act, *a: (st, act)
        app.run_action = lambda full, la, st, *a: st  # a WireGuard step: whatever it did, it was a real step
        app.warm_step = lambda mm, st, *a: st
        app.test_step = lambda mm, st, *a: st
        app.ovpn_dns_devs = lambda: None
        app._dnsov = None
        app.walk_save = lambda st, now: None
        cur = {}
        noop = {'do': 'none', 'code': C('OWN-PLAN-NOOP'), 'all_dead': False}
        out = []
        with mock.patch.object(ov_provctl, 'decide_providers', lambda mm, st, *a: (dict(noop), st)), \
                mock.patch.object(ov_provctl, 'lanes_view', lambda mm, st: mm), \
                mock.patch.object(ov_provctl, 'decide_lane_reserve', lambda mm, st, *a: (None, st)), \
                mock.patch.object(ov_ctl, 'decide_lanes', lambda view, st, *a: (copy.deepcopy(cur['la']), st)), \
                mock.patch.object(ov_ctl, 'hold_track', lambda mm, st, *a: st), \
                mock.patch.object(ov_ovprobed, 'facts', lambda *a: None), mock.patch.object(ov_ovprobed, 'step', lambda *a: None), \
                mock.patch.object(ov_lossd, 'facts', lambda app_, mm, st, now: st), mock.patch.object(ov_lossd, 'step', lambda *a: None):
            for s in steps:
                del said[:]
                clock['now'] = 1000 + s['now']
                cur['la'] = s['la']
                t.cur = s.get('res')
                if s.get('stale'):
                    app._ovquiet = True  # a pair step of this process left the flag on (never read by another lane)
                app.cmd_tick()
                out.append([list(x) for x in said] or None)
        return out
    finally:
        shutil.rmtree(d, True)


def flags_py(answers):
    """ovpn_action alone per answer -> [the quiet flag after it, the lines said]"""
    d = tempfile.mkdtemp()
    try:
        said = []
        app, t = py_app(d, said)
        out = []
        for i, r in enumerate(answers):
            del said[:]
            t.cur = r
            app._ovquiet = False
            app.ovpn_action({'do': 'restart', 'tunnel': 'v3', 'code': RESTART}, {}, 300 * (i + 1), {}, {'tunnels': [], 'channels': []})
            out.append([getattr(app, '_ovquiet', None), len(said)])
        return out
    finally:
        shutil.rmtree(d, True)


def run_lua(op, steps):
    d = tempfile.mkdtemp()
    try:
        os.makedirs(os.path.join(d, 'ram'))
        r = subprocess.run([LUA, str(HERE / 'ov_driver_lnote143.lua'), str(LIBLUA)], capture_output=True, text=True, encoding='utf-8',
                           input=json.dumps({'op': op, 'conf': os.path.join(d, 'conf'), 'ram': os.path.join(d, 'ram'), 'steps': steps,
                                             'model': model(), 'lcfg': LCFG}),
                           env=dict(os.environ, OV_MAIN_LIB='1'), timeout=120)
        assert r.returncode == 0, r.stderr[-2500:]
        return json.loads(r.stdout.strip().splitlines()[-1])
    finally:
        shutil.rmtree(d, True)


def down_said(rows, ch='c3'):
    """per tick: was 073 lane=<ch> said in it"""
    return [any(x[0] == DOWN and ['lane', ch] in x[1] for x in (r or [])) for r in rows]


class LaneNote(unittest.TestCase):
    def twin(self, steps):
        rows = run_py(steps)
        if LUA:
            self.assertEqual(run_lua('tick', steps), json.loads(json.dumps(rows)))
        return rows

    def test_no_host_said_once(self):
        rows = self.twin(NOHOST)
        got = down_said(rows)
        want = [True, False, True,           # 0..10: the first refusal (said, 126 once) - a real outcome, 073 again after it
                False, False, False, False,  # 300..605 N-1: repeated refusals - 073 stays said (-142: again at 305 and 605)
                False, True,                 # 900 a started login (pending) -> 905 said again
                False, True,                 # 1200 the first refusal after the login (said) -> 1205 again
                False, False,                # 1500 repeated -> quiet
                False, True,                 # 1800 another answer (127) -> 1805 again
                False, True, False, False,   # 2100 the first refusal again (said) -> 2105; 2400 repeated -> quiet
                False, True]                 # 2410 another note code (said), 2415 073 again
        self.assertEqual(got, want, rows)
        restart = [[x for x in (r or []) if x[0] == RESTART] for r in rows]
        self.assertEqual(restart[1], [[RESTART, [['tunnel', 'v3'], ['live', False], ['ovpn', True], ['code', NONE['code']]]]])
        self.assertEqual(restart[3], [])  # a13-142 F3 kept: the repeated refusal is not said either
        self.assertEqual(restart[7][0][1][1], ['live', 'pending'])
        self.assertEqual(restart[13][0][1][-1], ['code', FAIL['code']])
        self.assertEqual(sum(1 for r in rows for x in (r or []) if x[0] == DOWN), 7)  # the stand: 181 lines in 13.4 h, now one per run

    def test_wait_said_once(self):
        rows = self.twin(WAITS)
        self.assertEqual(down_said(rows), [True, False, True, False, False, False, False, False, True], rows)
        waits = [[x for x in (r or []) if x[0] == RESTART] for r in rows]
        self.assertEqual(waits[1][0][1][1], ['live', 'wait'])
        self.assertEqual(waits[3], [])  # the same wait is said once (a12-96)
        self.assertEqual(waits[7][0][1][-1], ['retry_at', 2600])  # a new key: said, a real outcome for the lane note

    def test_wireguard_lane_as_before(self):
        rows = self.twin(WG)
        self.assertEqual(down_said(rows, 'c2'), [True, False, True, False, True], rows)

    def test_ovpn_action_flag(self):
        got = flags_py(FLAG)
        self.assertEqual([x[0] for x in got], [False, True, False, False, False, False, True, False, True, False], got)
        self.assertEqual([x[1] for x in got], [1, 0, 1, 1, 1, 1, 0, 1, 0, 1], got)  # quiet = nothing said
        if LUA:
            self.assertEqual(run_lua('flag', FLAG), json.loads(json.dumps(got)))


if __name__ == '__main__':
    unittest.main()
