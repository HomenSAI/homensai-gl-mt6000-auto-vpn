# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 item 31: the stateful provider-failover harness (ov_stateful111, invariants G10-G24 + I-SESS), seeds 201-300.
The seeds are split over three modules so the parallel gate runs them side by side (300 seeds in all)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ov_stateful111 as H  # noqa: E402


class Stateful111(unittest.TestCase):
    def test_invariants(self):
        H.check(self, seeds=list(range(201, 301)))


if __name__ == '__main__':
    unittest.main()
