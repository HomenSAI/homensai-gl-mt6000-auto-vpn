# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-110 stage 2 (the golden-rule hunt): shard 1 of 6 of the scenario matrix of ov_golden110.py (the table, the checks, the
runner and the Lua twin replay live there; the six shards run in parallel processes of the gate, each <= 60 s) + the LANE runs of
ov_lane110.py (pair + lane through decide / decide_lanes, replayed on the Lua twin) + the meta tests of the matrix."""
import unittest

import ov_golden110 as G
import ov_lane110 as L

Golden0 = G.make_class('Golden0', 0)


def _lane_class():
    ns = {'maxDiff': None}

    def mk(rid, row, sp):
        def t(self):
            probs, r = L.run_lane(rid, row, sp)
            self.assertEqual(probs, [], '%s %s\nspec: %s\nlane attempts %s pair attempts %s switches %s' % (
                rid, row['title'], sp, r.lane_attempts, r.pair_attempts, r.switches))
        t.__doc__ = '%s [%s] %s' % (rid, row['nano'], row['title'])
        return unittest.expectedFailure(t) if rid in L.LKNOWN else t
    for rid, row, sp in L.LRUNS:
        ns['test_%s' % rid.replace('-', '_')] = mk(rid, row, sp)
    return type('Lanes', (unittest.TestCase,), ns)


Lanes = _lane_class()


class Matrix(unittest.TestCase):
    def test_the_matrix_has_at_least_120_runs(self):
        self.assertGreaterEqual(len(G.RUNS) + len(L.LRUNS), 120, len(G.RUNS) + len(L.LRUNS))
        self.assertGreaterEqual(len(L.LRUNS), 12)

    def test_every_check_name_exists_and_every_run_is_in_one_shard(self):
        for row in G.SCN:
            for c in row['checks']:
                self.assertIn(c, G.CHECKS)
        for row in L.LSCN:
            for c in row['checks']:
                self.assertIn(c, L.LCHECKS)
        ids = [r[0] for k in range(G.SHARDS) for r in G.shard(k)]
        self.assertEqual(sorted(ids), sorted(r[0] for r in G.RUNS))
        self.assertEqual(len(set(ids)), len(ids))
        self.assertTrue(set(G.KNOWN) <= set(ids))

    def test_known_failures_are_listed(self):
        self.assertTrue(all(isinstance(v, str) and v for v in G.KNOWN.values()))


if __name__ == '__main__':
    unittest.main()
