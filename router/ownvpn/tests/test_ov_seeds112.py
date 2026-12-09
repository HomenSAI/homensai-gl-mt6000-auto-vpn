# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-112 (coordinator 30.11, the Fable stage-4 review: «the gate runs only seeds 1-10 while seeds 11-3000 trip harness
invariants»): a LARGER bounded seed set of the stateful harness ov_stateful110 in the gate (its own module: ov_parallel runs it beside the
others, about a minute), the full set in the nightly mode (HS_TEST_NIGHTLY=1: seeds 1-3000 of 900 s + the long runs 5000-5600 of 2400 s with
14 events and the factory settings test on + bridge on).
  SD-1  random sequences (gen_spec): every invariant of the harness - I-NODIRECT, I-GONE, I-ROUND, I-OUTAGE (a12-112), trace_conform G-WG /
        G-OV (the golden rule G1 / G5), P-ORDER, LOG-N, B-*, T-*
  SD-2  the long runs with the factory settings: the same, plus the LAN outage while a WIREGUARD server is really alive stays <= outage_max
        (a live OpenVPN host is found only by a login at the account's pace - those outages are measured in the -112 report, not bounded)
  SD-3  (critic CRITIC-110-OUTAGE C1 / H2: the harness' OCFG runs a 15-s login gap, where the 180-s hold never shows) the same seeds with
        the product's own OpenVPN values (login gap 120 s, unclean pause 60 s, the pace 6 / 600 s and the hold 180 s by default), bridge
        on and bridge off: gate 101-125 each, nightly 1-600 each
KNOWN: none. (Until -111 F5 of the Fable stage-4 review was filtered here - I-ROUND of a run with the test off and the bridge on: a later
round of the dead WireGuard member while the OpenVPN carrier's untried host waited for its pacing; owner 01.12 ~07:00 decided option A,
the bridge probe: one per OpenVPN gap, outside the walk memory and 203 - ov_ctl.decide, the harness' I-PROBE.) The factory settings are judged in full."""
import unittest

import ov_stateful110 as S

NIGHTLY = S.NIGHTLY
SEEDS = range(1, 3001) if NIGHTLY else range(11, 101)
LONG = range(5000, 5601) if NIGHTLY else range(5000, 5006)


def known(x, spec):
    """a12-111: nothing known any more (F5 fixed by the bridge probe, see the header)"""
    return False


REAL = range(1, 601) if NIGHTLY else range(101, 126)
OCFG_REAL = {'login_gap': 120, 'unclean_pause': 60}  # the product's defaults (ov_stops ovpn_login_gap / ovpn_unclean_pause)


def run(spec):
    """-> (findings without the known ones, the longest outage with a live WireGuard server)"""
    r = S.run_spec(spec)
    k1 = min([k[1] for k in r.known if k[0] == 'K110-1'] or [None]) if r.known else None  # as test_ov_stateful110._bad
    f = [x for x in S.judge(r) if not known(x, spec) and not (k1 is not None and x['rule'].startswith('T-') and x['t'] >= k1)]
    return f, max([d for _t, d in S.outages(r, True)] or [0])


def real_spec(seed, bridge):
    sp = S.gen_spec(seed)
    sp['ocfg'] = dict(OCFG_REAL)
    sp['bridge'] = bridge
    sp['events'] = [e for e in sp['events'] if e[1] != 'bridge']
    return sp


def long_spec(seed):
    sp = S.gen_spec(seed, ticks=2400, nev=14)
    sp['bridge'], sp['test'] = 'on', 'on'
    sp['events'] = [e for e in sp['events'] if e[1] != 'bridge']
    return sp


class Seeds(unittest.TestCase):
    maxDiff = None

    def check(self, seeds, make, outage=False):
        bad = []
        for seed in seeds:
            f, wg = run(make(seed))
            if f:
                bad.append((seed, [(x['rule'], x['t'], x['msg'][:140]) for x in f][:3]))
            if outage and wg > S.OUTAGE_MAX:
                bad.append((seed, 'the LAN dark %.0f s while a WireGuard server was alive' % wg))
        self.assertEqual(bad, [], 'seeds %s..%s' % (seeds[0], seeds[-1]))

    def test_sd1_random_sequences(self):
        self.check(SEEDS, S.gen_spec)

    def test_sd2_long_runs_with_the_factory_settings(self):
        self.check(LONG, long_spec, True)

    def test_sd3_the_real_openvpn_values_bridge_on_and_off(self):
        import ov_stops
        self.assertEqual(OCFG_REAL, {'login_gap': ov_stops.val('ovpn_login_gap'), 'unclean_pause': ov_stops.val('ovpn_unclean_pause')})
        for bridge in ('on', 'off'):
            self.check(REAL, lambda seed: real_spec(seed, bridge))


if __name__ == '__main__':
    unittest.main()
