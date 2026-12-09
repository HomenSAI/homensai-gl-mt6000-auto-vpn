# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-110 test methods #2 (stateful property test), #3 (the Python / Lua twins on the same random sequence) and #10
(metamorphic relations) - TEST-METHODS-RESEARCH-110, owner 30.11 («найти методы тестирования ... и этими методами протестировать наше
приложение»; «все эти тесты добавь по умолчанию в нашу систему CI»). The harness: ov_stateful110.py (seeded, no Hypothesis in the gate
image, own ddmin shrinking). Default = the gate (fixed seeds, bounded); HS_TEST_NIGHTLY=1 = the long random mode (many seeds, longer runs).
  SF-1  random event sequences (server / host death and return, the WAN, the owner's removal, the bridge toggled, the power cut): no
        invariant breaks (no direct WAN, a removed server never tried, the golden rule, the bridge, the 203 records - trace_conform);
        a failure is shrunk to its minimal event list in the message
  SF-2  (test_ov_twin110, its own module: the gate runs it in parallel) the Lua twin replays every controller call of a run on its
        own state chain: the same action and state after every call
  SF-3  K110-1 (product, logging - found by SF-1, seed 22 of 30.11; FIXED in -110, fix/a12-110-bridgeend): an OpenVPN member walked
        behind the bridge ended its walk with NO journal line - ov_ctl (both twins) ended the bridge silently «if not ovpn_known(bf)»,
        while the code text of 175 promises «none found = the tunnel of the other protocol stays the carrier (VPN-OWN-159 bridge=end)»;
        the 203 transition stayed open and the next rounds of that member looked like golden-rule repeats in the journal. Now
        ov_ctl.bridge_ended says 159 bridge=end why=<cap|code|tried> for an OpenVPN member too and ov_trans closes the 203 as
        bridge-end in the same tick. Minimal reproducer (shrunk): carrier v1, bridge on, every OpenVPN host dies at 104 s
  MR-1  permuting the server list order keeps the SET of servers of the first walk (every server dead: all of them, once)
  MR-2  renaming every server id (same order) changes nothing in the journal but the names
  MR-3  bridge on / off with a WireGuard carrier whose servers all die (OpenVPN alive): the same WireGuard walk ORDER; only the bridge
        codes (175 / 034 bridge=back) and the LAN path differ"""
import re
import unittest

import ov_stateful110 as S
import trace_conform as TC

NIGHTLY = S.NIGHTLY
SEEDS = range(1, 301) if NIGHTLY else range(1, 11)


def _bad(spec):
    """the findings of a run, without the KNOWN consequences of K110-1: after a silent end of the bridge from an OpenVPN member the
    open 203 transition is closed much later as a bogus «bridge-back» (seed 67 of the nightly run, 30.11: seconds=806, tried=6, no
    034 bridge=back) - the T-* rules then fire on that record; they are counted as K110-1, not as new defects"""
    r = S.run_spec(spec)
    k1 = min([k[1] for k in r.known if k[0] == 'K110-1'] or [None]) if r.known else None
    return [x for x in S.judge(r) if not (k1 is not None and x['rule'].startswith('T-') and x['t'] >= k1)]


class Stateful(unittest.TestCase):
    maxDiff = None

    def test_sf1_random_sequences_keep_the_invariants(self):
        hits = []
        for seed in SEEDS:
            spec = S.gen_spec(seed)
            found = _bad(spec)
            if found:
                rules = {x['rule'] for x in found}
                small = S.shrink(spec, lambda c: bool({x['rule'] for x in _bad(c)} & rules))
                self.fail('seed %d: %s\nshrunk: %s\nfindings of the shrunk run: %s' % (
                    seed, [(x['rule'], x['msg']) for x in found][:5], small, [(x['rule'], x['msg']) for x in _bad(small)][:5]))
            hits.append(seed)
        self.assertEqual(len(hits), len(SEEDS))

    def test_sf3_k110_1_ovpn_walk_behind_the_bridge_ends_with_159(self):
        spec = {'seed': 'K110-1', 'n': 4, 'm': 2, 'ticks': 300, 'bridge': 'on', 'carrier': 'v1', 'events': [[104, 'ov_all', 'dead']]}
        r = S.run_spec(spec)
        end = [ln for ln in r.journal if ' VPN-OWN-159 ' in ln and 'tunnel=v1' in ln and 'bridge=end' in ln]
        self.assertEqual(len(end), 1, r.journal)
        self.assertIn('why=tried', end[0])  # an OpenVPN member names why its walk ended (no WireGuard tried= count)
        self.assertNotIn('tried=', end[0].replace('why=tried', ''))
        t = end[0].split()[0]
        # ov_trans closes the open transition as bridge-end in the SAME tick (before: it stayed open)
        self.assertTrue(any(ln.startswith(t + ' VPN-OWN-203 kind=bridge-end ') and 'from=v1' in ln for ln in r.journal), r.journal)
        self.assertEqual(r.known, [])
        self.assertEqual(S.judge(r), [])

    def test_sf3_k110_1_no_bogus_bridge_back_record(self):
        """the consequence (shrunk from nightly seed 67): the open transition of the silent bridge end is closed 13 min later as
        «bridge-back» (seconds=806, tried=6) by a plain 034 - a 203 bridge-back must come with its 034 bridge=back"""
        spec = {'seed': 67, 'n': 3, 'm': 2, 'ticks': 1203, 'bridge': 'on', 'carrier': 'v1',
                'events': [[317, 'ov_all', 'dead'], [422, 'ov_alive', 1], [1083, 'wg_all', 'dead']]}
        r = S.run_spec(spec)
        # K110-2 (ov_trans counts the 012 live=pending / wait line of an OpenVPN member as an attempt - T-REAL «counted non-attempt
        # lines») is fixed on its own branch (fix/a12-110-stats-fsck): since the -110 golden-rule fix the untried OpenVPN host goes
        # before WireGuard's second round, so its pending line falls into the WG walk-exhausted record of this run - not counted here
        found = [x for x in S.judge(r) if x['rule'].startswith('T-') and 'non-attempt lines' not in x['msg']]
        self.assertEqual([x['rule'] for x in found], [], found)
        self.assertFalse(any(' VPN-OWN-203 kind=bridge-back ' in ln for ln in r.journal), r.journal)  # no 034 bridge=back in this run
        self.assertTrue(any(' VPN-OWN-159 ' in ln and 'bridge=end' in ln and 'tunnel=v1' in ln for ln in r.journal), r.journal)

    def test_sf3_k110_1_no_silent_bridge_end_in_the_seeds(self):
        """-110: the harness's K110-1 marker (a bridge that ended with no 175 / 034 bridge=back / 159 bridge=end line) never fires -
        neither in the shrunk reproducers nor in any seed of SF-1 (-109: seed 22 and the reproducer marked it)"""
        specs = [{'seed': 'K110-1', 'n': 4, 'm': 2, 'ticks': 300, 'bridge': 'on', 'carrier': 'v1', 'events': [[104, 'ov_all', 'dead']]},
                 {'seed': 67, 'n': 3, 'm': 2, 'ticks': 1203, 'bridge': 'on', 'carrier': 'v1',
                  'events': [[317, 'ov_all', 'dead'], [422, 'ov_alive', 1], [1083, 'wg_all', 'dead']]}] + [S.gen_spec(x) for x in (22,) + tuple(SEEDS)]
        for spec in specs:
            r = S.run_spec(spec)
            self.assertEqual(r.known, [], spec['seed'])
            if spec['seed'] == 'K110-1':
                self.assertTrue(any(' VPN-OWN-175 ' in ln and 'from=v1' in ln for ln in r.journal))


def _wg_walk(run, until_159=True):
    """the WireGuard servers attempted on t1 before its first walk end (a 159 ends the round in its own tick: decide says the walk
    end and picks the next round's first server in one call)"""
    ev = [p for p in (TC.parse_line(ln) for ln in run.journal) if p is not None]
    end = next((t for t, code, f, _ in ev if code == 'VPN-OWN-159' and f.get('tunnel') == 't1'), None) if until_159 else None
    return [f['server'] for t, code, f, _ in ev if code == 'VPN-OWN-012' and f.get('tunnel') == 't1' and f.get('server')
            and (end is None or t < end)]


def _all_dead_spec(seed, carrier='t1', bridge='off', ov='alive'):
    import random
    r = random.Random(seed)
    n = r.randint(3, 6)
    ev = [[r.randint(20, 120), 'wg_all', 'dead']]
    if ov == 'dead':
        ev.append([ev[0][0], 'ov_all', 'dead'])
    return {'seed': seed, 'n': n, 'm': 2, 'ticks': 420, 'bridge': bridge, 'carrier': carrier, 'events': ev}


class Metamorphic(unittest.TestCase):
    SEEDS = range(1, 41) if NIGHTLY else range(1, 3)

    def test_mr1_permuted_server_list_keeps_the_set_of_the_first_walk(self):
        import random
        for seed in self.SEEDS:
            spec = _all_dead_spec(seed, ov='dead')
            ids = ['s%d' % i for i in range(1, spec['n'] + 1)]
            base = S.run_spec(spec)
            perm = ids[1:]
            random.Random(seed).shuffle(perm)
            p = S.run_spec(spec, ids=[ids[0]] + perm)  # the carrier's first server stays first (the one it dies on)
            a, b = _wg_walk(base), _wg_walk(p)
            self.assertEqual(sorted(set(a)), sorted(set(ids) - {'s1'}), 'seed %d: %s' % (seed, a))
            self.assertEqual(sorted(set(a)), sorted(set(b)), 'seed %d: %s vs %s (order %s)' % (seed, a, b, perm))
            self.assertEqual(len(a), len(set(a)), a)
            self.assertEqual(len(b), len(set(b)), b)

    def test_mr2_renamed_server_ids_change_nothing_but_the_names(self):
        for seed in self.SEEDS:
            spec = S.gen_spec(seed, ticks=600)
            n = spec['n']
            ids = ['s%d' % i for i in range(1, n + 1)]
            new = ['q%d' % i for i in range(1, n + 1)]  # the same order of the names
            a = S.run_spec(spec)
            b = S.run_spec(spec, ids=new)
            back = dict(zip(new, ids))

            def norm(lines, m):
                return [re.sub(r'(?<==)(q\d+)(?![0-9])', lambda x: m[x.group(1)], ln) for ln in lines]
            self.assertEqual(norm(b.journal, back), a.journal, 'seed %d' % seed)

    def test_mr3_bridge_on_off_same_wireguard_walk_order(self):
        for seed in self.SEEDS:
            off = S.run_spec(_all_dead_spec(seed, bridge='off'))
            on = S.run_spec(_all_dead_spec(seed, bridge='on'))
            wo, wn = _wg_walk(off), _wg_walk(on)
            self.assertTrue(wo, off.journal)
            self.assertEqual(wo, wn, 'seed %d: bridge off %s, on %s' % (seed, wo, wn))
            codes_off = {TC.parse_line(x)[1] for x in off.journal if TC.parse_line(x)}
            codes_on = {TC.parse_line(x)[1] for x in on.journal if TC.parse_line(x)}
            self.assertNotIn('VPN-OWN-175', codes_off)
            self.assertIn('VPN-OWN-175', codes_on)


if __name__ == '__main__':
    unittest.main()
