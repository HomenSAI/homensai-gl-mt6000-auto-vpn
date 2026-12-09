# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, review of 04.12 (Codex audit, branch audit/2026-12-04) - regression tests of the backend findings; Python is the reference, the Lua
twin must answer alike (Twin replays every call):
  A05  variant_member never takes a MIXED WireGuard tunnel (one that also holds another provider's server) and never an OpenVPN entry whose hosts are all
       switched off / removed;
  A03  variant_member prefers the channels of the pair (members, tier2, reserve) - never «the first tunnel of the provider»; providers_view publishes that
       mapping per provider (row['go']);
  A02  server_now_phase: the answer of the RPC says accepted / REQUESTED / COMMITTED / REFUSED and whether the request carries the LAN."""
import copy
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov' / 'py'))
import ov_main  # noqa: E402
from test_ov_srv import Twin  # noqa: E402
from test_ov_reserveui111 import two  # noqa: E402

C = ov_main.C


def pair(m):
    return next(c for c in m['channels'] if c.get('role') == 'pair')


class VariantMember(Twin):
    def test_a05_a_mixed_tunnel_is_never_taken(self):
        m, _sec = two()
        # t9 holds Proton's s50 AND a NordVPN server (s1), the active one is Nord's: it is nobody's variant
        m['tunnels'].append({'id': 't9', 'dev': 'ovw9', 'kind': 'wg', 'identity': 'i1', 'servers': ['s50', 's1'], 'active': 's1', 'countries': [], 'cost': 0})
        self.assertIsNone(self.call('ov_prov.variant_member', copy.deepcopy(m), 'proton', 'wg', False))
        made = self.call('ov_prov.variant_member', copy.deepcopy(m), 'proton', 'wg', True)
        self.assertNotEqual(made, 't9')  # a new, clean tunnel is made over Proton's servers

    def test_a05_an_ovpn_entry_without_a_usable_host_is_skipped(self):
        m, _sec = two()
        v3 = next(e for e in m['openvpn'] if e['id'] == 'v3')
        v4 = copy.deepcopy(v3)
        v4['id'] = 'v4'
        v4['servers'] = [{'id': 'h10', 'host': '185.159.157.2', 'name': 'node-ch-02.protonvpn.net', 'port': 1194, 'proto': 'udp'}]
        for h in v3['servers']:
            h['enabled'] = False
        m['openvpn'].append(v4)
        self.assertEqual(self.call('ov_prov.variant_member', copy.deepcopy(m), 'proton', 'ovpn', False), 'v4')
        for h in v4['servers']:
            h['del'] = True
        self.assertIsNone(self.call('ov_prov.variant_member', copy.deepcopy(m), 'proton', 'ovpn', False))

    def test_a03_the_pair_channel_comes_first(self):
        m, _sec = two()
        for tid, dev in (('t5', 'ovw5'), ('t6', 'ovw6')):
            m['tunnels'].append({'id': tid, 'dev': dev, 'kind': 'wg', 'identity': 'i3', 'servers': ['s50'], 'active': 's50', 'countries': [], 'cost': 0})
        pair(m)['tier2'] = ['t6']
        self.assertEqual(self.call('ov_prov.variant_member', copy.deepcopy(m), 'proton', 'wg', False), 't6')
        pair(m).pop('tier2')
        self.assertEqual(self.call('ov_prov.variant_member', copy.deepcopy(m), 'proton', 'wg', False), 't5')  # no pair channel: the first clean one

    def test_a03_providers_view_publishes_the_channel_of_every_variant(self):
        m, _sec = two()
        rows = {r['name']: r for r in self.call('ov_servers.providers_view', copy.deepcopy(m), {})['list']}
        self.assertEqual(rows['nordvpn']['go'], {'wg': 't1', 'ovpn': 'v1'})  # the pair's channels, not the lane's t2 / v2
        self.assertEqual(rows['proton']['go'], {'ovpn': 'v3'})              # Proton has no WireGuard tunnel yet: no button, no guess
        self.assertNotIn('go', rows['mullvad'])
        # round 2 A03: which of those channels carry the LAN (the page names the button after it)
        self.assertEqual(rows['nordvpn']['go_lan'], {'wg': True, 'ovpn': True})
        self.assertEqual(rows['proton']['go_lan'], {'ovpn': False})  # v3 is no member of the pair: its server changes, the LAN is not moved

    def test_a03_round2_ovpn_prefers_the_pair_channel(self):
        m, _sec = two()
        v3 = next(e for e in m['openvpn'] if e['id'] == 'v3')
        v4 = copy.deepcopy(v3)
        v4['id'] = 'v4'
        v4['servers'] = [{'id': 'h11', 'host': '185.159.157.3', 'name': 'node-ch-03.protonvpn.net', 'port': 1194, 'proto': 'udp'}]
        m['openvpn'].append(v4)
        self.assertEqual(self.call('ov_prov.variant_member', copy.deepcopy(m), 'proton', 'ovpn', False), 'v3')  # no pair channel: the first clean one
        pair(m)['tier2'] = ['v4']
        self.assertEqual(self.call('ov_prov.variant_member', copy.deepcopy(m), 'proton', 'ovpn', False), 'v4')  # the reserve tier of the pair comes first

    def test_a05_round2_the_walk_criterion_host_ok(self):
        m, _sec = two()
        v3 = next(e for e in m['openvpn'] if e['id'] == 'v3')
        v4 = copy.deepcopy(v3)
        v4['id'] = 'v4'
        v4['servers'] = [{'id': 'h12', 'host': '185.159.157.4', 'name': 'node-ch-04.protonvpn.net', 'port': 1194, 'proto': 'udp', 'country': 'ch'}]
        m['openvpn'].append(v4)
        # v3's only host is away: not a host the walk may take (it is switched on, but host_ok says no)
        v3['servers'][0]['away'] = True
        self.assertEqual(self.call('ov_prov.variant_member', copy.deepcopy(m), 'proton', 'ovpn', False), 'v4')
        # v4's line allows another country than its host's: no entry left
        v4['countries'] = ['de']
        self.assertIsNone(self.call('ov_prov.variant_member', copy.deepcopy(m), 'proton', 'ovpn', False))
        # the country matches: v4 again
        v4['countries'] = ['ch']
        self.assertEqual(self.call('ov_prov.variant_member', copy.deepcopy(m), 'proton', 'ovpn', False), 'v4')


class ServerNowPhase(Twin):
    def phase(self, m, code, tid):
        return self.call('ov_servers.server_now_phase', copy.deepcopy(m), code, tid)

    def test_a02_the_answer_says_what_happened(self):
        m, _sec = two()
        ok_code = C('OWN-JOURNAL-COMMITTED')
        # a WireGuard member of the pair: committed, carries the LAN
        self.assertEqual(self.phase(m, ok_code, 't1'), {'phase': 'COMMITTED', 'accepted': True, 'moves_lan': True, 'lan_phase': 'NONE'})
        # an OpenVPN member: only REQUESTED (the daemon does the host change), here it is the pair's own member
        self.assertEqual(self.phase(m, ok_code, 'v1'), {'phase': 'REQUESTED', 'accepted': True, 'moves_lan': True, 'lan_phase': 'NONE'})
        # a lane's tunnel: accepted, but the request does not move the pair's LAN
        self.assertEqual(self.phase(m, ok_code, 't2'), {'phase': 'COMMITTED', 'accepted': True, 'moves_lan': False, 'lan_phase': 'NONE'})
        # an OpenVPN entry outside the pair: REQUESTED, no LAN move
        self.assertEqual(self.phase(m, ok_code, 'v3'), {'phase': 'REQUESTED', 'accepted': True, 'moves_lan': False, 'lan_phase': 'NONE'})
        # the move onto the reserve provider is a REQUEST (the tick does it), not a refusal
        self.assertEqual(self.phase(m, C('OWN-PROVIDER-FAILOVER'), 't3')['phase'], 'REQUESTED')
        # a refusal stays a refusal
        for code in (C('OWN-OFF'), C('OWN-UNKNOWN-ID'), C('OWN-NOT-SUPPORTED'), C('OWN-GATE-BUSY')):
            self.assertEqual(self.phase(m, code, 't1')['phase'], 'REFUSED', code)
            self.assertFalse(self.phase(m, code, 't1')['accepted'], code)

    def test_a02_round2_two_stages_noop_and_half_done(self):
        m, _sec = two()
        same, ok_code = C('OWN-SERVER-SAME'), C('OWN-JOURNAL-COMMITTED')
        # the server was already the chosen one and the channel carries the LAN: a NOOP, not a refusal and not a «switched»
        r = self.call('ov_servers.server_now_phase', copy.deepcopy(m), same, 't1', {'server': 'NOOP', 'lan': 'CARRIER'})
        self.assertEqual((r['phase'], r['accepted'], r['server_phase'], r['lan_phase']), ('NOOP', True, 'NOOP', 'CARRIER'))
        # the server of the channel WAS changed but the move of the LAN was refused: told as it is (round 2 A02 item 4)
        r = self.call('ov_servers.server_now_phase', copy.deepcopy(m), C('OWN-OVPN-RESERVE-NOT-ALIVE'), 't1', {'server': 'COMMITTED', 'lan': 'REFUSED'})
        self.assertEqual((r['phase'], r['accepted'], r['server_phase'], r['lan_phase']), ('REFUSED', False, 'COMMITTED', 'REFUSED'))
        # both stages done
        r = self.call('ov_servers.server_now_phase', copy.deepcopy(m), ok_code, 't1', {'server': 'COMMITTED', 'lan': 'COMMITTED'})
        self.assertEqual((r['phase'], r['server_phase'], r['lan_phase']), ('COMMITTED', 'COMMITTED', 'COMMITTED'))
        # the move onto the reserve provider is only requested
        r = self.call('ov_servers.server_now_phase', copy.deepcopy(m), C('OWN-PROVIDER-FAILOVER'), 't3', {'server': 'COMMITTED', 'lan': 'REQUESTED'})
        self.assertEqual((r['phase'], r['lan_phase']), ('REQUESTED', 'REQUESTED'))
        # an old caller without a stage: the old answer plus lan_phase NONE
        r = self.phase(m, ok_code, 't1')
        self.assertEqual(r['lan_phase'], 'NONE')
        self.assertNotIn('server_phase', r)


if __name__ == '__main__':
    unittest.main()
