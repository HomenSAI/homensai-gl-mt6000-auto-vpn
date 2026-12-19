# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a13-142 F3 (MT3000 02.12-18.12.2026, -135..-141): `VPN-OWN-065 tunnel=v3 live=false ovpn=true code=VPN-OWN-126` every 300 s (about 575
journal lines a day) while the account pause held every host of the OpenVPN lane c3 - no login was made, the line claimed a restart.
  Z-1  the executor allowed no host (VPN-OWN-126, nothing started): the controller still gets the failed step, the line is said ONCE per run
  Z-2  any other outcome (a started login, a real failed attempt, another code) ends the run: the next «no host» is said again
Both twins (ov_driver_ovnone142.lua)."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
import ov_codes  # noqa: E402

LUA = shutil.which('lua5.1') or shutil.which('lua')
C = ov_codes.code
NONE = {'ok': False, 'code': C('OWN-OVPN-NO-CANDIDATE'), 'why': []}
FAIL = {'ok': False, 'code': C('OWN-OVPN-HOST-PAUSE'), 'retry_at': 999, 'idx': 0}
STEPS = [{'now': 300, 'res': NONE}, {'now': 600, 'res': NONE}, {'now': 900, 'res': NONE},
         {'now': 1200, 'res': FAIL}, {'now': 1500, 'res': NONE}, {'now': 1800, 'res': NONE}]


class FakeT:
    dev = None

    def __init__(self):
        self.cur = None

    def restart(self, now=None, wait=True):
        return self.cur

    def switch(self, now=None, wait=True, blame=True, want=None):
        return self.cur


def run_py(steps):
    import ov_main
    d = tempfile.mkdtemp()
    try:
        os.makedirs(os.path.join(d, 'ram'))
        app = ov_main.App(os.path.join(d, 'conf'), os.path.join(d, 'ram'), out=lambda line: None)
        said = []
        app.say = lambda code, fields=None: said.append([code, [[k, v] for k, v in (fields or []) if v is not None]])
        t = FakeT()
        app._ov = {'v3': t}
        app._ov_step = lambda tid, tt, now, fn: fn()
        app.ovpn_ep = lambda st: None
        app.ovpn_claim = lambda *a: False
        app.wan_up = lambda: True
        out = []
        for s in steps:
            del said[:]
            t.cur = dict(s['res'])
            app.ovpn_action({'do': 'restart', 'tunnel': 'v3', 'code': C('OWN-TUNNEL-RESTART')}, {}, s['now'], {},
                            {'tunnels': [], 'channels': []})
            out.append([list(x) for x in said] or None)
        return out
    finally:
        shutil.rmtree(d, True)


def run_lua(steps):
    d = tempfile.mkdtemp()
    try:
        os.makedirs(os.path.join(d, 'ram'))
        r = subprocess.run([LUA, str(HERE / 'ov_driver_ovnone142.lua'), str(LIBLUA)], capture_output=True, text=True, encoding='utf-8',
                           input=json.dumps({'conf': os.path.join(d, 'conf'), 'ram': os.path.join(d, 'ram'), 'steps': steps}),
                           env=dict(os.environ, OV_MAIN_LIB='1'), timeout=60)
        assert r.returncode == 0, r.stderr[-1500:]
        return json.loads(r.stdout.strip().splitlines()[-1])
    finally:
        shutil.rmtree(d, True)


class NoHost(unittest.TestCase):
    def test_once_per_run(self):
        rows = run_py(STEPS)
        line = [C('OWN-TUNNEL-RESTART'), [['tunnel', 'v3'], ['live', False], ['ovpn', True], ['code', C('OWN-OVPN-NO-CANDIDATE')]]]
        self.assertEqual(rows[0], [line])  # Z-1: said once
        self.assertIsNone(rows[1])
        self.assertIsNone(rows[2])
        self.assertEqual(rows[3][0][1][-1], ['code', C('OWN-OVPN-HOST-PAUSE')])  # another outcome is said as before
        self.assertEqual(rows[4], [line])  # Z-2: a new run is said again
        self.assertIsNone(rows[5])
        if LUA:
            self.assertEqual(run_lua(STEPS), rows)

    def test_wait_ends_the_run143(self):
        """a13-143 (review of 143): an account wait (VPN-OWN-243) is another outcome - the next «no host» is said again"""
        wait = {'ok': False, 'wait': True, 'code': C('OWN-OVPN-LOGIN-GAP'), 'retry_at': 777}
        steps = [{'now': 300, 'res': NONE}, {'now': 600, 'res': wait}, {'now': 900, 'res': NONE}]
        rows = run_py(steps)
        self.assertEqual(rows[1][0][1][1], ['live', 'wait'])
        self.assertIsNotNone(rows[2])
        self.assertEqual(rows[2], rows[0])
        if LUA:
            self.assertEqual(run_lua(steps), rows)


if __name__ == '__main__':
    unittest.main()
