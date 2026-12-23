# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a13-142 F1 (MT3000 18.12.2026 19:12:20-19:15:38 CET on -140, private/proof142): the pair carrier t1 stopped receiving, the module DNS
(127.0.0.1#dns_port) goes through the pair tunnels, so every site check of the alive Proton reserve t5 got no address (dig rc 9) and the
readiness map never had a fresh «yes» for it: the LAN stayed dark 196 s (VPN-OWN-670) while the reserve answered. The map's own checks
never learned the site addresses (only the judge's checks did, and the judge runs only when the pings are silent).
  N-1  a check of the map learns the addresses of its sites: the next check of THAT tunnel carries them (the DNS failure path of
       ov_judge.web_script: a certificate-verified HTTPS request to the recent address)
  N-2  with the DNS failing, the reserve's light check by the recent address gives a fresh «yes» (the LAN may move onto it)
  N-3  an OpenVPN device's learned addresses are not dropped by the judge (it never checks OpenVPN devices)
  N-4  a tunnel the map no longer checks loses its own addresses; a13-150 F16: a check without own ones takes the last known of any tunnel
Both twins step by step (the Lua driver ov_driver_online137.lua, op app)."""
import os
import shutil
import tempfile
import unittest

from test_ov_online137 import ALL_OK, LUA, norm, run_lua, run_py_app, step
import ov_judge

GNOME = ov_judge.SITES[0][0]


def learned(prefix):
    """a full check where every site answered with a fresh DNS address (the D lines the template prints)"""
    lines = []
    for i, s in enumerate(ov_judge.SITES):
        lines.append('D %s %s.%d 300' % (s[0], prefix, i + 1))
        lines.append('W %s %s' % (s[0], s[2]))
    return '\n'.join(lines)


# the DNS failed (no status line): the template took the recent address over HTTPS - H = the cache hit, W = the site's own answer
HIT = 'H %s\nW %s %s' % (GNOME, GNOME, ov_judge.SITES[0][2])

STEPS = [
    step(0, ovdevs={'v1': 'ovo1'}, probes={'t1': {'ok': True, 'gen': 0}, 't2': {'ok': True, 'gen': 0}, 'v1': {'ok': True}}),
    step(1, ovdevs={'v1': 'ovo1'}, write=[{'tid': 't1', 'text': ALL_OK}, {'tid': 't2', 'text': learned('9.9.9')},
                                          {'tid': 'v1', 'text': learned('8.8.8')}],
         probes={'t1': {'ok': True, 'gen': 0}, 't2': {'ok': True, 'gen': 0}, 'v1': {'ok': True}}),
    step(16, ovdevs={'v1': 'ovo1'}, probes={'t1': {'ok': True, 'gen': 0}, 't2': {'ok': True, 'gen': 0}, 'v1': {'ok': True}}),
    step(17, ovdevs={'v1': 'ovo1'}, write=[{'tid': 't2', 'text': HIT}],
         probes={'t1': {'ok': True, 'gen': 0}, 't2': {'ok': True, 'gen': 0}, 'v1': {'ok': True}}),
    step(32),  # v1 has no device any more: the map does not check it, its addresses go
    step(48, ovdevs={'v1': 'ovo1'}, probes={'t1': {'ok': True, 'gen': 0}, 't2': {'ok': True, 'gen': 0}, 'v1': {'ok': True}}),
]


class Learn(unittest.TestCase):
    def both(self, steps):
        rows, d = run_py_app(steps)
        self.addCleanup(shutil.rmtree, d, True)
        if LUA:
            d2 = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, d2, True)
            os.makedirs(os.path.join(d2, 'ram'), exist_ok=True)
            lua = run_lua({'op': 'app', 'conf': os.path.join(d2, 'conf'), 'ram': os.path.join(d2, 'ram'), 'steps': steps})
            self.assertEqual(norm(rows), norm(lua))
        return rows

    def test_map_learns_and_uses_recent_addresses(self):
        rows = self.both(STEPS)
        self.assertIsNone(rows[0]['cached'])  # nothing learned yet
        # N-1 / N-3: 15 s later the reserve WG tunnel and the OpenVPN device are checked again WITH their recent addresses
        self.assertIn('ovw2:L', rows[2]['started'] or [])
        self.assertEqual(sorted(rows[2]['cached'] or []), ['ovo1', 'ovw1', 'ovw2'])  # ovw1: the last known ones (a13-150 F16)
        # N-2: the DNS failed, the recent address answered over HTTPS: a fresh «yes» of the reserve
        self.assertEqual(rows[3]['probes']['t2'][:2], [True, 1.0])
        self.assertIn(['t2', 'yes', 'site', 'light'], rows[3]['map'])
        # N-4: v1 left the map (no device) - when it comes back it is checked with the last known addresses (a13-150 F16: without any before)
        self.assertIn('ovo1:F', rows[5]['started'] or [])
        self.assertIn('ovo1', rows[5]['cached'] or [])


if __name__ == '__main__':
    unittest.main()
