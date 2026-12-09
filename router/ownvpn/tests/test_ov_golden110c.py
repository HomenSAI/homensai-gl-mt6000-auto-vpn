# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-110 stage 2 (the golden-rule hunt): shard 3 of 6 of the scenario matrix of ov_golden110.py (the table, the checks, the
runner and the Lua twin replay live there; the six shards run in parallel processes of the gate, each <= 60 s)."""
import unittest

import ov_golden110 as G

Golden2 = G.make_class('Golden2', 2)


if __name__ == '__main__':
    unittest.main()
