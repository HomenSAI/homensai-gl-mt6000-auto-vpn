# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 OpenVPN pre-auth liveness probe, part D (tests only; harness ov_probe111.ProbeProvRun = ov_stateful111 + the fake
probe helper for BOTH providers' OpenVPN members): the provider level with the reserve Proton present. Gate: 2 seeds of 600 s;
HS_TEST_NIGHTLY=1: seeds 1-150 of 600..1200 s (pending parts: see test_ov_probe111).
  PS-3  the harness' invariants (I-NODIRECT, I-SESS, I-PROV-*, I-GONE) + the probe ones per provider (I-PROBE-SKIP, I-PROBE-NOT-TRY, I-OV,
        I-PROBE-REQ); never more logins of either provider with the probe; the reserve's calibration is its own (its provider drops the
        probes -> only the reserve falls back to the walk of today, the main one keeps its probe)
  PS-4  (R+B) the main provider's OpenVPN half dead (its WireGuard dead): fewer main logins with the probe, none on a dead host"""
import unittest

import ov_probe111 as X

PROV = range(1, 151) if X.NIGHTLY else range(1, 3)


def prov_judge(run):
    out = list(run.problems)
    if run.world is not None:
        out += run.world.bad
    return out


class Provider(unittest.TestCase):
    maxDiff = None

    def test_ps3_provider_level_with_the_reserve(self):
        bad = []
        for seed in PROV:
            sp = X.prov_spec(seed)
            live, on, _off = X.compare_prov(sp)
            f = prov_judge(on)
            if live or f:
                bad.append((seed, live, f[:3]))
        self.assertEqual(bad, [])

    def test_ps3_reserve_drops_probes_main_keeps_its_calibration(self):
        sp = X.prov_spec(2)
        sp['events'] = [e for e in sp['events'] if e[1] != 'power_cut']
        live, on, _off = X.compare_prov(sp, drops=['v2'])
        self.assertEqual(live, [])
        self.assertNotEqual(on.world.cal.get('v1'), 'bad')
        if on.world.cal.get('v2') == 'bad':  # calibrated only after a successful reserve login: then its answers never reach the facts
            self.assertFalse([ip for ip in on.world.view() if ip.startswith('10.6.')])
        self.assertEqual(prov_judge(on), [])

    def test_ps4_main_openvpn_half_dead_fewer_logins(self):
        sp = {'seed': 'pv-half', 'n': 2, 'm': 4, 'r': 2, 'q': 2, 'ticks': 600, 'bridge': 'off', 'provider_bridge': 0,
              # reconcile -111: hosts 2 and 3 dead from the start (the boot's background probe round sees them), host 1 (the current one)
              # dies at 40 s - the walk never waits for a probe answer and a host is probed at most once per 60 s (see scn_half_dead)
              'events': [[0, 'host_dead', ['nord', 2]], [0, 'host_dead', ['nord', 3]], [40, 'proto_dead', ['nord', 'wg']],
                         [40, 'host_dead', ['nord', 1]]]}
        live, on, off = X.compare_prov(sp)
        self.assertEqual(live, [])
        a = [x for x in on.attempts if x[1] == 'v1']
        b = [x for x in off.attempts if x[1] == 'v1']
        self.assertLess(len(a), len(b))
        self.assertEqual([x for x in a if x[2] in ('10.8.0.1', '10.8.0.2', '10.8.0.3')], [])


if __name__ == '__main__':
    unittest.main()
