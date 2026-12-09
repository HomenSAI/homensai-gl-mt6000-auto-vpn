# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 OpenVPN pre-auth liveness probe, part D (tests only; harness ov_probe111.py): the SEEDED pair runs with a static
OpenVPN truth (ov_probe111.static_spec: a random part of the hosts dies, maybe every WireGuard server, an AUTH host, a power cut in the walk)
and the Lua twin replay of the probe paths. Gate: 6 seeds + 2 twin runs (ov_parallel runs it beside the other probe modules);
HS_TEST_NIGHTLY=1: static seeds 1-400, 20 twin runs (pending parts: see test_ov_probe111).
  PS-1  static seeds: every safety invariant with the probe on (I-PROBE-NOT-TRY, I-PROBE-SKIP, I-OV, G1-PROBE, I-ONCE, I-NODIRECT, I-OUTAGE,
        I-PROBE-RATE / -REQ, I-GUARD-FRESH, trace_conform) and LIVENESS against the same seed without the probe (never more OpenVPN
        logins, the first working OpenVPN carrier not later than + PROBE_SLACK)
  PS-2  (R+B) the probe pays: over the static seeds strictly fewer OpenVPN logins than without it (dead hosts cost no login)
  PS-5  the Lua twin replays every controller call of a probe run (decide WITH the ovprobe_req it appends) and every pick of the walk"""
import unittest

import ov_probe111 as X
import ov_stateful110 as S

STATIC = range(1, 401) if X.NIGHTLY else range(1, 7)
TWIN = [X.scn_half_dead('off'), X.scn_all_dead('on')] + ([X.static_spec(i) for i in range(1, 19)] if X.NIGHTLY else [])
_MEMO = {}


def static(seed):
    if seed not in _MEMO:
        sp = X.static_spec(seed)
        bad, on, off = X.compare(sp)
        _MEMO[seed] = (sp, bad, X.judge_probe(on), len(X.ov_logins(on)), len(X.ov_logins(off)))
    return _MEMO[seed]


class Seeds(unittest.TestCase):
    maxDiff = None

    def test_ps1_static_seeds_safety_and_liveness(self):
        bad = []
        for seed in STATIC:
            sp, live, found, _a, _b = static(seed)
            if live or found:
                bad.append((seed, live, [(x['rule'], x['t'], x['msg'][:140]) for x in found][:4], sp['events']))
        self.assertEqual(bad, [])

    def test_ps2_the_probe_saves_logins(self):
        on = sum(static(s)[3] for s in STATIC)
        off = sum(static(s)[4] for s in STATIC)
        self.assertLess(on, off)


class Twin(unittest.TestCase):
    @unittest.skipUnless(S.LUA, 'lua5.1 missing (the gate image has it)')
    def test_ps5_lua_twin_replays_the_probe_runs(self):
        for sp in TWIN:
            r = X.run_probe(X.with_probe(sp), record=True)
            self.assertTrue(any(c['fn'] == 'pick' for c in r.calls))
            d = X.lua_replay(r)
            self.assertIsNone(d, '%s: the twins differ at %s' % (sp['seed'], d))


if __name__ == '__main__':
    unittest.main()
