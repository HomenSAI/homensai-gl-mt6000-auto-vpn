# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-110 test method #3 (TEST-METHODS-RESEARCH-110): the Python and the Lua twin of the controller on the SAME random
event sequence. ov_stateful110.Run(record=True) records every controller call of a seeded random run (decide / after / start_pending /
resolve_pending / prune, the tick's event reset, the power cut with the walk memory on flash); ov_driver_stateful110.lua replays the
same inputs on the Lua twin with ITS OWN state chain; the first call where the action or the state differs fails the test.
  SF-2  the twins agree on every call (gate: 2 seeds x 400 s; HS_TEST_NIGHTLY=1: 40 seeds x 900..2400 s)"""
import unittest

import ov_stateful110 as S

NIGHTLY = S.NIGHTLY
TWIN_SEEDS = range(1, 41) if NIGHTLY else (3, 22)


class Twins(unittest.TestCase):
    @unittest.skipUnless(S.LUA, 'lua5.1 missing (the gate image has it)')
    def test_sf2_lua_twin_same_decisions_on_random_sequences(self):
        for seed in TWIN_SEEDS:
            spec = S.gen_spec(seed, ticks=None if NIGHTLY else 400)
            r = S.Run(spec, record=True).run()
            self.assertGreater(len(r.calls), 400)
            d = S.lua_replay(r)
            self.assertIsNone(d, 'seed %d: the twins differ at call %s' % (seed, d))


if __name__ == '__main__':
    unittest.main()
