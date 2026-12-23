# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 sessgap (owner 01.12, private/fix-a1270/NORDVPN-PACE-EXPERIMENT.ru.md: with the module on NordVPN refused about one
login per series - the module closes the old OpenVPN session (break-before-make, a12-73) and logged in again 0.1-0.2 s later; with 20-40 s
between sessions no refusal): the setting ovpn_session_gap (0..120 s, default 0 = the behaviour of before) - before ANY new OpenVPN login of an
account the executor waits until ovpn_session_gap s have passed since the last OpenVPN process of the SAME account exited (VPN-OWN-586).
  SG-1  the gate ov_ovpn.may_login (one more gate beside the login gap / unclean pause): the exit anchor 'closed', its code / retry, an exit a
        moment ahead of the clock, the rule switched off, 0 = no wait, the page key (0..120), page_view, defaults (0; login gap 120 unchanged)
  SG-2  the executor (ov_ovrun.Tunnel over FakeIO): every process exit is recorded (the plan's stop, a failed attempt, the reaped dead
        carrier, down(now)); a server change waits after its break-before-make stop and then starts the SAME target host (again); gap 0 =
        the run of before (no wait, the same trace)
  SG-3  the controller: the wait is a PACING wait (ov_ctl PACE_RULES / EXEC_WAIT / OVPN_WAIT_RULE; ov_main PACE_CODES): an untried host that
        waits keeps the walk open (no VPN-OWN-159 «walk ended»), bridge off = the kill switch waits, bridge on = the dead WireGuard member's
        untried servers / the bridge go meanwhile
  SG-4  the bridge estimator (ov_estim, item 27) adds the gap before every login; the walk cap (ov_main.ovpn_walk_cap) counts it
  SG-5  the daemon keeps the anchor per provider account in RAM only (<ram>/ovpn-closed.json; never in ovpn-logins.json on flash)
  SG-6  the stateful harness ov_stateful110 at the product's own OpenVPN values (login gap 120 s, unclean pause 60 s, the pace 6 / 600 s,
        the hold 180 s) with the session gap 0 and 30, bridge on and off: I-NODIRECT / I-GONE / I-OUTAGE / I-ONCE and trace_conform
        (G-OV / G-WG / P-ORDER / B-* / T-*) clean (the KNOWN F5 I-ROUND of test off + bridge on filtered as in test_ov_seeds112);
        gate seeds 301-312 each, nightly (HS_TEST_NIGHTLY=1) 1-250 each
  TWIN  every SG-1 / SG-2 / SG-3 / SG-4 / SG-5 case on the Lua twin (ov_driver_sessgap111.lua) - the same answers"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ov_stateful110 as S  # noqa: E402  (first: it puts the module's py/ on the path)
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_estim  # noqa: E402
import ov_main  # noqa: E402
import ov_ovpn as O  # noqa: E402
import ov_ovrun as R  # noqa: E402
import ov_stops  # noqa: E402

C = ov_codes.code
SG = C('OWN-OVPN-SESSION-GAP')
TWIN = unittest.skipUnless(S.LUA, 'lua5.1 missing (the gate image has it)')
NIGHTLY = S.NIGHTLY
OFF = {'ovpn_login_gap': False, 'ovpn_unclean_pause': False}  # isolate the session gap in the executor cases (like ov_cases_g3)
ENTRY = {'id': 'v1', 'kind': 'ovpn', 'dev': 'ovo1', 'active': 0, 'secrets': 'ovpn:v1', 'tls': 'auth', 'key_direction': 1,
         'comp_lzo': 'adaptive', 'servers': [{'host': '203.0.113.10', 'port': 1194, 'proto': 'udp'},
                                             {'host': '203.0.113.11', 'port': 443, 'proto': 'tcp'},
                                             {'host': '203.0.113.12', 'port': 1195, 'proto': 'udp'}]}
UP = ['up', {'code': C('OWN-OVPN-CONNECTED')}]


def lua(case):
    r = subprocess.run([S.LUA, str(HERE / 'ov_driver_sessgap111.lua'), str(S.LIBLUA)], input=json.dumps(case), capture_output=True,
                       text=True, encoding='utf-8', timeout=300, env=dict(os.environ, OV_MAIN_LIB='1'))
    if r.returncode != 0 or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-2000:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


def py_call(c):
    mod = {'ov_ovpn': O, 'ov_estim': ov_estim, 'ov_stops': ov_stops, 'ov_ctl': ov_ctl}[c['mod']]
    r = getattr(mod, c['fn'])(*json.loads(json.dumps(c['args'])))
    return list(r) if isinstance(r, tuple) else [r]


def gate(st, now, cfg, nret=3):
    return {'mod': 'ov_ovpn', 'fn': 'may_login', 'args': [st, now, cfg], 'nret': nret}


# -- SG-1 the gate ----------------------------------------------------------------------------------------------------------------
GATE_CALLS = [
    gate({'closed': 100.5}, 100, {'session_gap': 30}),  # an exit a moment ahead of the clock (a stop waited 0.5 s): wait from the exit
    gate({'closed': 100.5}, 130, {'session_gap': 30}),
    gate({'closed': 100.5}, 130.5, {'session_gap': 30}),  # the gap is over
    gate({'closed': 100.5}, 101, {}),  # the default 0 = no wait (the behaviour of before)
    gate({'closed': 100.5}, 101, {'session_gap': 30, 'stops': {'rules': {'ovpn_session_gap': False}}}),  # the rule switched off
    gate({'closed': 100}, 101, {'session_gap': 30, 'stops': {'master': 'off'}}),  # the master switch: off too (a switchable rule)
    gate({'closed': 100, 'last': 90}, 101, {'session_gap': 30}),  # the login gap (120 s) is said first, the session gap behind it
    gate({'closed': 100, 'last': -500}, 101, {'session_gap': 120}),
    gate({'closed': 5000}, 101, {'session_gap': 30}),  # a broken anchor far ahead never holds forever (only 'closed' < now + gap)
    {'mod': 'ov_ovpn', 'fn': 'may_try', 'args': [{'closed': 100}, '203.0.113.10', 110, {'session_gap': 30}, {'ev': []}], 'nret': 3},
    {'mod': 'ov_ovpn', 'fn': 'session_end', 'args': [{'closed': 200}, 150], 'nret': 1},  # the latest exit wins
    {'mod': 'ov_ovpn', 'fn': 'session_end', 'args': [{'closed': 200}, 250], 'nret': 1},
    {'mod': 'ov_ovpn', 'fn': 'session_wait', 'args': [{'session_gap': 45}], 'nret': 1},
    {'mod': 'ov_ovpn', 'fn': 'session_wait', 'args': [{'session_gap': 45, 'stops': {'rules': {'ovpn_session_gap': False}}}], 'nret': 1},
    {'mod': 'ov_ovpn', 'fn': 'page_view', 'args': [{'session_gap': 25}], 'nret': 1},
    {'mod': 'ov_ovpn', 'fn': 'page_set', 'args': [{'login_gap': 120}, 'ovpn_session_gap', 40], 'nret': 1},
    {'mod': 'ov_ovpn', 'fn': 'page_set', 'args': [{}, 'ovpn_session_gap', 121], 'nret': 1},
    {'mod': 'ov_ovpn', 'fn': 'page_set', 'args': [{}, 'ovpn_session_gap', 0], 'nret': 1},
    {'mod': 'ov_ovpn', 'fn': 'cfg_now', 'args': [{'session_gap': 0}], 'nret': 1},
    {'mod': 'ov_stops', 'fn': 'rule', 'args': ['ovpn_session_gap'], 'nret': 1},
    {'mod': 'ov_stops', 'fn': 'val', 'args': ['ovpn_login_gap'], 'nret': 1},
]


class Gate(unittest.TestCase):
    def test_sg1_gate(self):
        o = [py_call(c) for c in GATE_CALLS]
        self.assertEqual(o[0], [False, SG, 130.5])
        self.assertEqual(o[1], [False, SG, 130.5])
        self.assertEqual(o[2], [True, None, None])
        self.assertEqual(o[3], [True, None, None])
        self.assertEqual(o[4], [True, None, None])
        self.assertEqual(o[5], [True, None, None])
        self.assertEqual(o[6], [False, C('OWN-OVPN-LOGIN-GAP'), 210])
        self.assertEqual(o[7], [False, SG, 220])
        self.assertEqual(o[8], [True, None, None])
        self.assertEqual(o[9], [False, SG, 130])  # may_try goes through may_login (every start: the walk, the pair, a lane, the reserve)
        self.assertEqual(o[10][0]['closed'], 200)
        self.assertEqual(o[11][0]['closed'], 250)
        self.assertEqual((o[12], o[13]), ([45], [0]))
        self.assertEqual(o[14][0]['ovpn_session_gap'], 25)
        self.assertEqual(o[15], [{'login_gap': 120, 'session_gap': 40}])
        self.assertEqual((o[16], o[17]), ([None], [{'session_gap': 0}]))
        self.assertEqual(o[18][0]['session_gap'], 0)
        r = o[19][0]
        self.assertEqual((r['value'], r['code'], r['switchable'], r['golden_exempt'], r['safety'], r['unit']),
                         (0, 'OWN-OVPN-SESSION-GAP', True, True, False, 's'))
        self.assertEqual(o[20], [120])  # owner 01.12 ~08:00: every OpenVPN timing default ON HOLD - the login gap stays 120 s

    def test_sg1_defaults_and_tables(self):
        self.assertEqual(O.CFG['session_gap'], 0)
        self.assertEqual(O.PAGE['ovpn_session_gap'], ('session_gap', 0, 120))
        self.assertEqual(R.WAIT_CODES[SG], 'ovpn_session_gap')
        self.assertEqual(ov_ctl.OVPN_WAIT_RULE[SG], 'ovpn_session_gap')
        self.assertIn('ovpn_session_gap', ov_ctl.PACE_RULES)
        self.assertIn('ovpn_session_gap', ov_ctl.EXEC_WAIT)
        self.assertIn(SG, ov_main.App.PACE_CODES)
        self.assertIn(('ovpn_session_gap', 'session_gap'), ov_main.STOPS_NOW_OVPN)
        self.assertEqual(ov_main.stops_now({'ovpn': {'session_gap': 30}, 'stops': {}}).get('ovpn_session_gap'), 30)
        self.assertEqual(ov_codes.CODES[SG]['class'], 'temp')
        self.assertIn('Перед новым входом модуль ждёт, пока провайдер закроет прошлое подключение OpenVPN', ov_codes.CODES[SG]['ru'])
        self.assertFalse(ov_main.ovpn_risky('set:ovpn_session_gap', '0'))  # 0 is the default: no risk question
        self.assertNotIn('closed', O.logins_file([1], 'b', 2, {'last': 1, 'closed': 2}))  # never on flash

    @TWIN
    def test_sg1_twin(self):
        lo = lua({'op': 'calls', 'calls': GATE_CALLS})
        for c, x in zip(GATE_CALLS, lo):
            self.assertEqual(S._norm(py_call(c)), S._norm(x), c)


# -- SG-2 the executor ------------------------------------------------------------------------------------------------------------
def tcase(name, cfg, script, ops):
    return {'name': name, 'cfg': cfg, 'script': script, 'ops': ops}


TCASES = [
    # a host change of a live carrier: the old session stops (0.2 s), the start waits 30 s, then the SAME target (host 1) starts
    tcase('change-waits-then-same-host', {'session_gap': 30, 'stops': {'rules': OFF}},
          {'probe': [True, True], 'stop': [[True, 0.2]], 'wait': [UP, UP]},
          [['connect', 0, 1000], ['switch', 1100], ['switch', 1120], ['switch', 1131]]),
    tcase('change-gap-0-as-before', {'stops': {'rules': OFF}},
          {'probe': [True, True], 'stop': [[True, 0.2]], 'wait': [UP, UP]},
          [['connect', 0, 1000], ['switch', 1100]]),
    tcase('restart-waits-same-host', {'session_gap': 20, 'stops': {'rules': OFF}},
          {'probe': [True, True], 'stop': [[True, 1.5]], 'wait': [UP, UP]},
          [['connect', 0, 1000], ['restart', 1100], ['restart', 1110], ['restart', 1122]]),
    # the dead carrier is reaped by the switch: its exit holds every host (a wait, no attempt), then the walk goes on
    tcase('dead-carrier-reaped', {'session_gap': 30, 'stops': {'rules': OFF}},
          {'probe': [True, True], 'dead': [True], 'tick': [{'alive': True}], 'wait': [UP, UP]},
          [['connect', 0, 1000], ['check', 1005], ['switch', 1010], ['switch', 1042]]),
    # a failed attempt's process exit counts too (the next host waits after it)
    tcase('failed-attempt-exit', {'session_gap': 30, 'soft_backoff': [60], 'stops': {'rules': OFF}},
          {'probe': [True], 'wait': [['down', {'code': C('OWN-OVPN-TLS-ERROR'), 'decide': True}], UP]},
          [['connect', 0, 1000], ['connect', 1, 1010], ['connect', 1, 1032]]),
    # down(now) (the member leaves / the mode goes off) records its exits
    tcase('down-records-exit', {'session_gap': 30, 'stops': {'rules': OFF}},
          {'probe': [True, True], 'wait': [UP, UP]},
          [['connect', 0, 1000], ['down', 1050], ['connect', 0, 1060], ['connect', 0, 1082]]),
    # the real defaults (login gap 120, unclean pause 60) + the session gap 30: the login gap holds longer, nothing else changes
    tcase('real-defaults-gap-30', {'session_gap': 30},
          {'probe': [True, True], 'stop': [[True, 0.2]], 'wait': [UP, UP]},
          [['connect', 0, 1000], ['switch', 1100], ['switch', 1125], ['switch', 1140], ['switch', 1156]]),
]


def py_tunnels(cases):
    out = []
    for c in json.loads(json.dumps(cases)):
        io_ = R.FakeIO(c['script'])
        log = []
        t = R.Tunnel(ENTRY, 5202, None, '/var/run/homensai-ov', '198.51.100.1', log=lambda code, f: log.append([code, f]), io=io_,
                     cfg=c['cfg'])
        res = []
        for op in c['ops']:
            k = op[0]
            if k == 'connect':
                res.append(t.connect(op[1], op[2]))
            elif k == 'switch':
                res.append(t.switch(op[1]))
            elif k == 'restart':
                res.append(t.restart(op[1]))
            elif k == 'check':
                res.append(list(t.check(op[1])))
            elif k == 'down':
                t.down(op[1])
                res.append(None)
        out.append({'out': res, 'trace': io_.trace, 'st': t.st, 'dev': t.dev, 'idx': t.idx, 'again': t.again, 'procs': sorted(t.procs),
                    'log': log})
    return out


def starts(o):
    return [x for x in o['trace'] if x[0] == 'start']


class Executor(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.o = {c['name']: r for c, r in zip(TCASES, py_tunnels(TCASES))}

    def test_sg2_change_waits_then_the_same_host(self):
        o = self.o['change-waits-then-same-host']
        sw, w2, ok = o['out'][1], o['out'][2], o['out'][3]
        self.assertEqual((sw['ok'], sw['code'], sw['retry_at'], sw.get('wait')), (False, SG, 1130.2, True))
        self.assertEqual((w2['ok'], w2['code'], w2['idx']), (False, SG, 1))  # the same target waits (no fresh pick from the top)
        self.assertEqual((ok['ok'], ok['idx']), (True, 1))
        self.assertEqual(len(starts(o)), 2)  # no login while it waited
        self.assertEqual(o['st']['closed'], 1100.2)
        self.assertEqual([x for x in o['log'] if x[0] == SG], [[SG, {'retry_in': 30, 'rule': 'ovpn_session_gap', 'idx': 1}]])  # said once
        self.assertIsNone(o['again'])

    def test_sg2_gap_0_is_the_behaviour_of_before(self):
        o = self.o['change-gap-0-as-before']
        self.assertEqual((o['out'][1]['ok'], o['out'][1]['idx']), (True, 1))
        self.assertEqual(len(starts(o)), 2)
        self.assertEqual(o['st']['closed'], 1100.2)  # recorded, never acted on

    def test_sg2_restart_and_reap_and_failed_attempt_and_down(self):
        o = self.o['restart-waits-same-host']
        self.assertEqual([(x.get('ok'), x.get('code'), x.get('idx')) for x in o['out'][1:3]], [(False, SG, 0), (False, SG, 0)])
        self.assertEqual((o['out'][3]['ok'], o['out'][3]['idx'], o['out'][1]['retry_at']), (True, 0, 1121.5))
        d = self.o['dead-carrier-reaped']
        self.assertEqual(d['out'][1][0], 'dead')
        self.assertEqual((d['out'][2]['ok'], d['out'][2]['code'], d['out'][2].get('wait'), d['out'][2]['retry_at']), (False, SG, True, 1041))
        self.assertTrue(d['out'][3]['ok'])
        f = self.o['failed-attempt-exit']
        self.assertEqual((f['out'][0]['ok'], f['out'][1]['ok'], f['out'][1]['code'], f['out'][1]['retry_at']), (False, False, SG, 1031))
        self.assertTrue(f['out'][2]['ok'])
        n = self.o['down-records-exit']
        self.assertEqual((n['out'][2]['ok'], n['out'][2]['code'], n['out'][2]['retry_at']), (False, SG, 1081))
        self.assertTrue(n['out'][3]['ok'])
        r = self.o['real-defaults-gap-30']
        # 1100: the login gap (120 s since 1000) holds the change - the live carrier is not stopped (no exit); 1125: the break-before-make
        # stop, then the session gap from its exit (1125.2 + 30); 1156: the same target logs in
        self.assertEqual(r['out'][1].get('wait'), True)
        self.assertEqual((r['out'][2]['code'], r['out'][2]['retry_at'], r['out'][3]['code']), (SG, 1155.2, SG))
        self.assertEqual((r['out'][4]['ok'], r['out'][4]['idx'], len(starts(r))), (True, r['out'][2]['idx'], 2))

    @TWIN
    def test_sg2_twin(self):
        lo = lua({'op': 'tunnels', 'entry': ENTRY, 'table': 5202, 'run': '/var/run/homensai-ov', 'target': '198.51.100.1', 'cases': TCASES})
        for c, x in zip(TCASES, lo):
            py = self.o[c['name']]
            for k in ('out', 'trace', 'st', 'dev', 'idx', 'again', 'procs'):
                self.assertEqual(S._norm(py[k]), S._norm(x.get(k)), (c['name'], k))
            self.assertEqual(S._norm([[a, b] for a, b in py['log']]), S._norm(x.get('log')), c['name'])


# -- SG-3 the controller ----------------------------------------------------------------------------------------------------------
def ctl_call(tried, bridge, code=SG, fresh=True):
    m = S.model_pair(3)
    m['channels'][0]['active'] = 'v1'
    st = {'fails': {'v1': 5, 't1': 5}, 'walk_ep': {'v1': 900, 't1': 900}, 'dead_since': 900,
          'failed_at': {'t1': {'s%d' % i: 900 + 6 * i for i in range(1, tried + 1)}}}
    f = {'ovpn_next': {'v1': False}, 'ovpn_wait': {'v1': [code, 1050]}, 'ovpn_fresh': {'v1': fresh}, 'ovpn_untried': {'v1': True}}
    return {'mod': 'ov_ctl', 'fn': 'decide', 'nret': 2,
            'args': [m, st, {'t1': {'ok': False}, 'v1': {'ok': False}}, 1000, {'bridge': bridge, 'return_primary': 'never', 'test': 'on'},
                     None, f]}


CTL_CALLS = [ctl_call(t, b, c) for t in (2, 3) for b in ('on', 'off') for c in (SG, C('OWN-OVPN-LOGIN-GAP'))]


class Controller(unittest.TestCase):
    def test_sg3_a_session_gap_wait_is_a_pacing_wait_like_the_login_gap(self):
        for c in CTL_CALLS:
            act, st = py_call(c)
            code = c['args'][6]['ovpn_wait']['v1'][0]
            tried, bridge = len(c['args'][1]['failed_at']['t1']), c['args'][4]['bridge']
            twin = [x for x in CTL_CALLS if x['args'][1] == c['args'][1] and x['args'][4] == c['args'][4]]
            other = [py_call(x)[0] for x in twin if x is not c][0]
            # the same answer as the login gap, only the code / rule of the wait differ
            norm = lambda a: {k: v for k, v in a.items() if k not in ('code', 'rule', 'retry_at')}  # noqa: E731
            self.assertEqual(norm(act), norm(other), (tried, bridge))
            ends = [e for e in st.get('ev') or [] if e.get('code') == C('OWN-WALK-DONE') and e.get('tunnel') == 'v1']
            self.assertEqual(ends, [], (tried, bridge, code))  # an untried host that waits: never «walk ended» (-110 C1 lesson)
            if bridge == 'off' or tried == 3:
                self.assertEqual((act['do'], act['code']), ('none', code), (tried, bridge))
                if code == SG and act.get('rule') is not None:
                    self.assertEqual(act['rule'], 'ovpn_session_gap')
            else:
                self.assertEqual((act['do'], act.get('tunnel')), ('server', 't1'))  # bridge on: the WireGuard member goes meanwhile

    def test_sg3_ovpn_waits_untried_host_keeps_the_walk_open(self):
        d = tempfile.mkdtemp(prefix='sg3-')
        try:
            app = ov_main.App(os.path.join(d, 'c'), os.path.join(d, 'r'), out=lambda _l: None)
            t = S._T(dict(ENTRY), {'session_gap': 30})
            t.idx, t.ep = None, 900
            t.st = O.session_end({}, 1000)
            app._ov = {'v1': t}
            w, fr = app.ovpn_waits(1010)
            self.assertEqual((w['v1'], fr), ([SG, 1030], {'v1': True}))
            self.assertEqual(app.ovpn_untried(1010), {'v1': True})
        finally:
            shutil.rmtree(d, ignore_errors=True)

    @TWIN
    def test_sg3_twin(self):
        lo = lua({'op': 'calls', 'calls': CTL_CALLS})
        for c, x in zip(CTL_CALLS, lo):
            self.assertEqual(S._norm(py_call(c)), S._norm(x))


# -- SG-4 the estimator / walk cap ----------------------------------------------------------------------------------------------
EST_CALLS = [{'mod': 'ov_estim', 'fn': 'ov_walk', 'args': a, 'nret': 1} for a in (
    [3, 26, 120, 6, 600], [3, 26, 120, 6, 600, 0], [3, 26, 120, 6, 600, 30], [3, 26, 0, 6, 600, 30], [8, 26, 30, 6, 600, 40],
    [0, 26, 120, 6, 600, 30])]


class Estimator(unittest.TestCase):
    def test_sg4_the_gap_before_every_login(self):
        o = [py_call(c)[0] for c in EST_CALLS]
        self.assertEqual(o[0], o[1])  # 0 = the formula of before
        self.assertEqual(o[0], 2 * 120 + 26)
        self.assertEqual(o[2], 30 + 2 * 120 + 26)  # the gap 120 > 26 + 30: only the first login waits after the carrier's exit
        self.assertEqual(o[3], 30 + 2 * (26 + 30) + 26)
        self.assertEqual(o[5], 0)
        m = S.model_pair(3)
        m['openvpn'][0]['servers'] = [{'id': 'h%d' % i, 'host': '10.8.0.%d' % i} for i in (1, 2, 3)]
        e0 = ov_estim.estimate(m, {'ovpn': {}, 'stops': {}, 'bridge': 'off'}, None)
        e1 = ov_estim.estimate(m, {'ovpn': {'session_gap': 30}, 'stops': {}, 'bridge': 'off'}, None)
        e2 = ov_estim.estimate(m, {'ovpn': {'session_gap': 30}, 'stops': {'rules': {'ovpn_session_gap': False}}, 'bridge': 'off'}, None)
        self.assertEqual((e0['sgap'], e1['sgap'], e2['sgap']), (0, 30, 0))
        self.assertEqual(e1['ov_s'], e0['ov_s'] + 30)
        self.assertEqual(e2['ov_s'], e0['ov_s'])

    def test_sg4_walk_cap(self):
        d = tempfile.mkdtemp(prefix='sg4-')
        try:
            app = ov_main.App(os.path.join(d, 'c'), os.path.join(d, 'r'), out=lambda _l: None)
            app._ov = {'v1': S._T(dict(ENTRY), {}), 'v2': S._T(dict(ENTRY, id='v2'), {'session_gap': 30})}
            cap = app.ovpn_walk_cap()
            self.assertEqual(cap['v2'] - cap['v1'], 3 * 30 * 2)
        finally:
            shutil.rmtree(d, ignore_errors=True)

    @TWIN
    def test_sg4_twin(self):
        lo = lua({'op': 'calls', 'calls': EST_CALLS})
        for c, x in zip(EST_CALLS, lo):
            self.assertEqual(S._norm(py_call(c)), S._norm(x))


# -- SG-5 RAM only --------------------------------------------------------------------------------------------------------------
APP_STEPS = [{'closed': 1000.5, 'now': 1001}, {'closed': 900, 'now': 1002}, {'fresh': True, 'now': 1003}, {'closed': 1100, 'now': 1101},
             {'now': -5000}]


class RamOnly(unittest.TestCase):
    def py_app(self, conf, ram):
        app = ov_main.App(conf, ram, out=lambda _l: None)
        app.ctx.boot_id = lambda: 'b1'
        out = []
        for s in APP_STEPS:
            if s.get('closed') is not None:
                app._ovclosed_out(type('T', (), {'entry': {}, 'st': {'closed': s['closed']}})())
            if s.get('fresh'):
                app._ovclosed = None
            f = ov_main.ov_exec.read_json(os.path.join(ram, 'ovpn-closed.json'))
            out.append({'get': app._ovclosed_get('main', s['now']), 'file': ((f or {}).get('closed') or {}).get('main'),
                        'logins': ov_main.ov_exec.read_json(os.path.join(conf, 'ovpn-logins.json'))})
        return out

    def test_sg5_ram_file_only_latest_exit(self):
        d = tempfile.mkdtemp(prefix='sg5-')
        try:
            os.makedirs(os.path.join(d, 'c'))
            os.makedirs(os.path.join(d, 'r'))
            o = self.py_app(os.path.join(d, 'c'), os.path.join(d, 'r'))
            self.assertEqual([x['get'] for x in o], [1000.5, 1000.5, 1000.5, 1100, None])
            self.assertEqual([x['file'] for x in o], [1000.5, 1000.5, 1000.5, 1100, 1100])
            self.assertEqual([x['logins'] for x in o], [None] * 5)  # never on flash
        finally:
            shutil.rmtree(d, ignore_errors=True)

    @TWIN
    def test_sg5_twin(self):
        d = tempfile.mkdtemp(prefix='sg5l-')
        try:
            for x in ('c', 'r', 'lc', 'lr'):
                os.makedirs(os.path.join(d, x))
            py = self.py_app(os.path.join(d, 'c'), os.path.join(d, 'r'))
            lo = lua({'op': 'app', 'conf': os.path.join(d, 'lc'), 'ram': os.path.join(d, 'lr'), 'steps': APP_STEPS})
            self.assertEqual(S._norm(py), S._norm(lo))
        finally:
            shutil.rmtree(d, ignore_errors=True)


# -- SG-6 the stateful harness at the product's own values ------------------------------------------------------------------------
SEEDS = range(1, 251) if NIGHTLY else range(301, 313)
OCFG_REAL = {'login_gap': ov_stops.val('ovpn_login_gap'), 'unclean_pause': ov_stops.val('ovpn_unclean_pause')}


def known(x, spec):
    """F5 (test_ov_seeds112): I-ROUND of a run with the continuous test off and the bridge on - an open owner decision"""
    return x['rule'] == 'I-ROUND' and spec.get('test') != 'on' and spec.get('bridge') == 'on'


def real_spec(seed, bridge, gap):
    sp = S.gen_spec(seed)
    sp['ocfg'] = dict(OCFG_REAL, session_gap=gap)
    sp['bridge'] = bridge
    sp['events'] = [e for e in sp['events'] if e[1] != 'bridge']
    return sp


def judge_spec(spec):
    """-> (findings without the known ones, the session-gap waits of the run)"""
    r = S.run_spec(spec)
    k1 = min([k[1] for k in r.known if k[0] == 'K110-1'] or [None]) if r.known else None
    f = [x for x in S.judge(r) if not known(x, spec) and not (k1 is not None and x['rule'].startswith('T-') and x['t'] >= k1)]
    return f, sum(1 for ln in r.journal if ' code=%s' % SG in ln)


class Stateful(unittest.TestCase):
    maxDiff = None

    def test_sg6_real_values_gap_0_and_30_bridge_on_and_off(self):
        bad, waits = [], 0
        for gap in (0, 30):
            for bridge in ('on', 'off'):
                for seed in SEEDS:
                    f, n = judge_spec(real_spec(seed, bridge, gap))
                    waits += n if gap else 0
                    if f:
                        bad.append((gap, bridge, seed, [(x['rule'], x['t'], x['msg'][:140]) for x in f][:3]))
                    if not gap and n:
                        bad.append((gap, bridge, seed, 'a session-gap wait with the gap 0'))
        self.assertEqual(bad, [])
        self.assertGreater(waits, 0)  # the gap 30 really held logins in these runs


if __name__ == '__main__':
    unittest.main()
