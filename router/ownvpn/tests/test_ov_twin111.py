# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 item 31: the Lua twin replays every ov_provctl call of stateful runs (seeds 1-30 + 11 P0 scenarios of the matrix):
the same act and the same state after every call (I-TWIN)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ov_golden111 as G  # noqa: E402
import ov_stateful111 as H  # noqa: E402


@unittest.skipUnless(H.LUA, 'lua5.1 not installed (the Lua twin is checked in the gate image)')
class Twin111(unittest.TestCase):
    def test_replay(self):
        specs = [G.convert(x)[0] for x in G.scenarios()[::10]]
        H.check(self, seeds=list(range(1, 31)), specs=specs, twin=True)


if __name__ == '__main__':
    unittest.main()
