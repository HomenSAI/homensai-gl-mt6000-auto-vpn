# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a13-131 (owner 07.12 «Переключиться сюда - это моя команда … если сервер не ответил, берём второй, третий …; нет серверов - никуда»):
the owner walk of a WireGuard member over its servers. Python and the router's Lua run the same steps and must answer alike.
  W-1  the chosen server failed: the walk starts (VPN-OWN-708), the next server = not tried, not the active, not paused
  W-2  a step in flight (just launched / its change pending) waits; a failed step -> the next server
  W-3  a server answered -> VPN-OWN-709 and the LAN moves (a switch of the pair onto the member, the owner's hold)
  W-4  no server left -> VPN-OWN-710, nothing moves, the walk file is gone
  W-5  the RPC phase of VPN-OWN-708 is REQUESTED (accepted)"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
LIBPY = HERE.parents[1] / 'files' / 'usr' / 'lib' / 'homensai-ov' / 'py'
LIBLUA = HERE.parents[1] / 'files' / 'usr' / 'lib' / 'homensai-ov' / 'lua'
sys.path.insert(0, str(LIBPY))
import ov_codes  # noqa: E402
import ov_servers  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1') or shutil.which('lua')

MODEL = {'tunnels': [{'id': 't1', 'dev': 'ovw1', 'active': 's1', 'servers': ['s1', 's2', 's3', 's4', 's5']}],
         'servers': [{'id': 's%d' % i, 'usable': True, 'host': '10.0.0.%d' % i} for i in range(1, 5)] +
                    [{'id': 's5', 'usable': True, 'host': '10.0.0.5', 'enabled': False}],  # s5 switched off: never a step (Codex walk r2)
         'channels': [{'id': 'c1', 'role': 'pair', 'members': ['t1', 'v1'], 'primary': 't1', 'active': 'v1'}]}
# each step: now, the model's active server of t1, t1 pending?, t1 probe ok?, blocked servers
STEPS = [
    {'now': 100, 'active': 's1', 'pending': False, 'ok': False, 'blocked': ['s3']},   # -> s2 (s3 paused, s1 active)
    {'now': 101, 'active': 's1', 'pending': False, 'ok': False, 'blocked': ['s3']},   # just launched: wait
    {'now': 104, 'active': 's2', 'pending': True, 'ok': False, 'blocked': ['s3']},    # in flight: wait
    {'now': 115, 'active': 's1', 'pending': False, 'ok': False, 'blocked': ['s3']},   # s2 failed (rolled back) -> s4
    {'now': 130, 'active': 's4', 'pending': False, 'ok': True, 'blocked': ['s3']},    # s4 answers -> the LAN move (switch)
    {'now': 131, 'active': 's4', 'pending': False, 'ok': True, 'blocked': ['s3']},    # the move in flight: wait
    {'now': 132, 'active': 's4', 'pending': False, 'ok': True, 'blocked': ['s3'], 'carrier': 't1'},  # it carries -> 709 + hold
    {'now': 133, 'active': 's4', 'pending': False, 'ok': True, 'blocked': ['s3'], 'carrier': 't1'},  # nothing left to do
]
STEPS_EX = [
    {'now': 200, 'active': 's1', 'pending': False, 'ok': False, 'blocked': ['s2', 's3', 's4']},  # nothing to try -> 710
]


def strip(a):
    if a is None:
        return None
    return {k: a.get(k) for k in ('do', 'tunnel', 'server', 'channel', 'from', 'code')}


def run_py(conf, ram, steps, start_now):
    import ov_main
    said = []
    fail_log = False

    def capture(line):
        if fail_log:
            raise OSError('injected log sink failure')
        said.append(line)

    app = ov_main.App(conf, ram, out=capture)
    app.ctx.clock = lambda: start_now
    manual = []
    app.set_manual = lambda model, cid, tid: manual.append([cid, tid])
    rows = [[app.owner_walk_start(json.loads(json.dumps(MODEL)), 't1', 's1'), list(said)]]
    for stp in steps:
        del said[:]
        fail_log = stp.get('fail_log', False)
        m = json.loads(json.dumps(MODEL))
        m['tunnels'][0]['active'] = stp['active']
        m['channels'][0]['active'] = stp.get('carrier', 'v1')
        st = {'pending': {'t1': ['server', stp['active'], 0, 0, 0, None]} if stp['pending'] else {},
              'blocked': {x: stp['now'] + 600 for x in stp['blocked']}}
        a = app.owner_walk_step(m, m, st, {'t1': {'ok': stp['ok']}}, stp['now'], stp.get('wan_down', False))
        rows.append([strip(a), list(said), os.path.exists(os.path.join(ram, 'owner-walk.json'))])
    return rows, manual


class OwnerWalk(unittest.TestCase):
    maxDiff = None

    def run_both(self, steps, start_now):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        for x in ('conf', 'ram', 'lconf', 'lram'):
            os.makedirs(os.path.join(d, x))
        rows, manual = run_py(os.path.join(d, 'conf'), os.path.join(d, 'ram'), steps, start_now)
        if LUA is not None:
            r = subprocess.run([LUA, str(HERE / 'ov_driver_ownerwalk131.lua'), str(LIBLUA)],
                               input=json.dumps({'conf': os.path.join(d, 'lconf'), 'ram': os.path.join(d, 'lram'), 'model': MODEL,
                                                 'steps': steps, 'start': start_now}),
                               capture_output=True, text=True, encoding='utf-8', timeout=120, env=dict(os.environ, OV_MAIN_LIB='1'))
            self.assertEqual(r.returncode, 0, r.stderr[-1500:])
            lo = json.loads(r.stdout.strip().splitlines()[-1])
            norm = lambda v: [] if v == {} else ([norm(x) for x in v] if isinstance(v, list) else v)  # cjson: an empty table is {}
            lo = {'rows': norm(lo['rows']), 'manual': norm(lo['manual'])}
            self.assertEqual(lo['rows'], rows)
            self.assertEqual(lo['manual'], manual)
        return rows, manual

    def test_w1_w4_walk(self):
        rows, manual = self.run_both(STEPS, 100)
        W, D, SC, SW = C('OWN-OWNER-WALK'), C('OWN-OWNER-WALK-DONE'), C('OWN-SERVER-CHANGE'), C('OWN-CHANNEL-SWITCH')
        self.assertEqual(rows[0], [True, [W + ' tunnel=t1 failed=s1 phase=START']])
        self.assertEqual(rows[1][0], {'do': 'server', 'tunnel': 't1', 'server': 's2', 'channel': None, 'from': None, 'code': SC})
        self.assertEqual(rows[1][1], [W + ' tunnel=t1 server=s2 tried=1 phase=NEXT'])
        self.assertIsNone(rows[2][0])
        self.assertIsNone(rows[3][0])
        self.assertEqual(rows[4][0]['server'], 's4')  # s2 failed, s3 paused
        self.assertEqual(rows[5][0], {'do': 'switch', 'tunnel': 't1', 'server': None, 'channel': 'c1', 'from': 'v1', 'code': SW})
        self.assertEqual(rows[5][1], [])  # no «done» before the LAN really moved (Codex walk P1-3)
        self.assertTrue(rows[5][2])
        self.assertEqual(rows[6], [None, [], True])
        self.assertEqual(rows[7], [None, [D + ' tunnel=t1 server=s4 tried=3'], False])
        self.assertEqual(manual, [['c1', 't1']])
        self.assertEqual(rows[8], [None, [], False])

    def test_w4_exhausted(self):
        rows, manual = self.run_both(STEPS_EX, 200)
        self.assertEqual(rows[1], [None, [C('OWN-OWNER-WALK-EXHAUSTED') + ' tunnel=t1 tried=1 why=no-server'], False])
        self.assertEqual(manual, [])

    def test_log_failure_keeps_the_next_server_and_wan_down_defers_timeout(self):
        steps = [dict(STEPS[0], fail_log=True), dict(STEPS[0], now=10_000, wan_down=True),
                 dict(STEPS[0], now=10_001)]
        rows, _ = self.run_both(steps, 100)
        self.assertEqual(rows[1][0]['server'], 's2')
        self.assertEqual(rows[1][1:], [[], True])
        self.assertEqual(rows[2], [None, [], True])
        self.assertEqual(rows[3], [None, [C('OWN-OWNER-WALK-EXHAUSTED') + ' tunnel=t1 tried=1 why=timeout'], False])

    def test_w5_phase(self):
        ph = ov_servers.server_now_phase(MODEL, C('OWN-OWNER-WALK'), 't1', {'server': 'REQUESTED', 'lan': 'REQUESTED'})
        self.assertEqual((ph['phase'], ph['accepted'], ph['moves_lan']), ('REQUESTED', True, True))


if __name__ == '__main__':
    unittest.main()
