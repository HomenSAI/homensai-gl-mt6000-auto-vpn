# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""The speed table and the background check of the spare servers: a server that once failed (30 s) and answers the background check again is
rehabilitated (the plain rule of «Нейро» showed «no answer» for servers that answered every time). Only an EXISTING score moves and only
towards a FASTER answer; a silent or slow check changes nothing. The Lua twin must give the same table."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
import ov_ctl  # noqa: E402

LUA = shutil.which('lua5.1')
BAD = [0, 1, 30.0]


def run(rank, ok, secs, sid='s1'):
    state = {'rank': rank} if rank else {}
    got = ov_ctl.warm_note(state, sid, ok, 1000, None, secs).get('rank') or {}
    if LUA:
        case = {'state': state, 'sid': sid, 'ok': ok, 'now': 1000, 'secs': secs}
        r = subprocess.run([LUA, str(HERE / 'ov_driver_warmrank.lua'), str(PKG / 'lua')], input=json.dumps({k: v for k, v in case.items() if v is not None}),
                           capture_output=True, text=True, timeout=60)
        assert r.returncode == 0, r.stderr[-1500:]
        lua = json.loads(r.stdout).get('rank') or {}
        assert {k: [float(x) for x in v] for k, v in lua.items()} == {k: [float(x) for x in v] for k, v in got.items()}, (lua, got)
    return got


class WarmRank(unittest.TestCase):
    def test_answers_rehabilitate_step_by_step(self):
        rank = {'s1': list(BAD)}
        for want in (16.5, 9.75, 6.38):
            rank = run(rank, True, 3)
            self.assertEqual(rank['s1'], [0, 1, want])  # the counts of real attempts stay

    def test_nothing_else_moves_the_table(self):
        for ok, secs in ((False, 3), (None, 3), (True, None), (True, -1), (True, 30), (True, 45)):
            self.assertEqual(run({'s1': list(BAD)}, ok, secs)['s1'], BAD, (ok, secs))
        self.assertEqual(run({'s1': [3, 0, 2.0]}, True, 9)['s1'], [3, 0, 2.0])  # a slower answer never pushes a fast server down

    def test_no_new_entry_for_a_server_never_tried(self):
        self.assertEqual(run({}, True, 3), {})
        self.assertEqual(sorted(run({'s2': list(BAD)}, True, 3)), ['s2'])

    def test_the_state_given_is_not_changed(self):
        state = {'rank': {'s1': list(BAD)}}
        ov_ctl.warm_note(state, 's1', True, 1000, None, 3)
        self.assertEqual(state['rank']['s1'], BAD)


if __name__ == '__main__':
    unittest.main()
