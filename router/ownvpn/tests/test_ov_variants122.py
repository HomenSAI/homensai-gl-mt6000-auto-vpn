# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a13-122 (owner 04.12 «порядок каналов задаю я»): the ORDER of the variants «provider + protocol».
  op variants {order: [{provider, proto}, ...]} (2..4): 1st = the pair's main channel, 2nd = its second channel (the bridge), 3rd + 4th = the reserve
  tier (c['tier2']); the pair is no longer tied to ONE provider and the reserve tier no longer to ONE provider either.
  - the model: members / primary / tier2 / variants / the reserve provider of model['providers'];
  - attach_reserve builds the reserve tier from c['tier2'] as it is (also when it is the provider of the pair);
  - refusals: form, unknown provider, a variant twice, a provider without that protocol;
  - the default (no order) is the -121 behaviour (the whole suite).
Python is the reference; the Lua twin must answer alike (Twin replays every call)."""
import copy
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov' / 'py'))
import ov_main  # noqa: E402
import ov_prov  # noqa: E402
from test_ov_srv import Twin  # noqa: E402
from test_ov_reserveui111 import errs, ok, two  # noqa: E402

C = ov_main.C


def pair(m):
    return next(c for c in m['channels'] if c.get('role') == 'pair')


def V(provider, proto):
    return {'provider': provider, 'proto': proto}


class Variants(Twin):
    def edit(self, m, sec, ops, mode='off'):
        return self.call('ov_servers.edit', m, sec, ops, {'mode': mode})

    def test_proton_first_then_nord(self):
        m, sec = two()
        order = [V('proton', 'wg'), V('proton', 'ovpn'), V('nordvpn', 'wg'), V('nordvpn', 'ovpn')]
        r = self.edit(m, sec, [{'op': 'variants', 'order': order}])
        m2 = ok(self, r)
        c = pair(m2)
        # the pair is Proton's WireGuard + Proton's OpenVPN (v3), the reserve tier is Nord's WireGuard (t1) + Nord's OpenVPN (v1)
        self.assertEqual(c['members'][1], 'v3')
        self.assertEqual(c['primary'], c['members'][0])
        self.assertEqual(c['tier2'], ['t1', 'v1'])
        self.assertEqual(ov_prov.provider_of_tunnel(m2, c['members'][0]), 'proton')
        self.assertEqual(m2['variants'], order)
        self.assertEqual(self.call('ov_prov.primary_name', m2), 'proton')
        self.assertEqual(self.call('ov_prov.reserve_name', m2), 'nordvpn')
        # every channel of the order is kept in the model (nothing is dropped)
        ids = {t['id'] for t in m2['tunnels']} | {e['id'] for e in m2['openvpn']}
        for x in c['members'] + c['tier2']:
            self.assertIn(x, ids)
        a = self.call('ov_prov.attach_reserve', copy.deepcopy(m2), 0, 1)
        rs = pair(a)['reserve']
        self.assertEqual((rs['members'], rs['primary'], rs['provider']), (['t1', 'v1'], 't1', 'nordvpn'))
        self.assertEqual(rs['keep'], ['t1'])

    def test_a_mixed_pair_and_a_mixed_reserve(self):
        m, sec = two()
        order = [V('nordvpn', 'ovpn'), V('proton', 'wg'), V('nordvpn', 'wg'), V('proton', 'ovpn')]
        m2 = ok(self, self.edit(m, sec, [{'op': 'variants', 'order': order}]))
        c = pair(m2)
        self.assertEqual(c['members'][0], 'v1')
        self.assertEqual(ov_prov.provider_of_tunnel(m2, c['members'][1]), 'proton')
        self.assertEqual(c['tier2'], ['t1', 'v3'])
        # the reserve provider is the 3rd variant's provider = the pair's main provider: the order is the owner's
        self.assertEqual(self.call('ov_prov.reserve_name', m2), 'nordvpn')
        a = self.call('ov_prov.attach_reserve', copy.deepcopy(m2), 0, 1)
        self.assertEqual(pair(a)['reserve']['members'], ['t1', 'v3'])

    def test_two_variants_only_drop_the_reserve_tier(self):
        m, sec = two()
        m = ok(self, self.edit(m, sec, [{'op': 'variants', 'order': [V('nordvpn', 'wg'), V('proton', 'wg'), V('nordvpn', 'ovpn'), V('proton', 'ovpn')]}]))
        self.assertIn('tier2', pair(m))
        m2 = ok(self, self.edit(m, sec, [{'op': 'variants', 'order': [V('nordvpn', 'ovpn'), V('nordvpn', 'wg')]}]))
        self.assertNotIn('tier2', pair(m2))
        self.assertEqual((pair(m2)['members'], pair(m2)['primary']), (['v1', 't1'], 'v1'))
        self.assertEqual([p for p in m2.get('providers', []) if p.get('role') == 'reserve'], [])
        a = self.call('ov_prov.attach_reserve', copy.deepcopy(m2), 0, 1)
        self.assertNotIn('reserve', pair(a))

    def test_the_active_channel_stays_when_it_is_still_a_member(self):
        m, sec = two()
        self.assertEqual(pair(m)['active'], 't1')
        m2 = ok(self, self.edit(m, sec, [{'op': 'variants', 'order': [V('proton', 'wg'), V('nordvpn', 'wg')]}]))
        self.assertEqual(pair(m2)['active'], 't1')  # Nord's WireGuard is the 2nd member: still the active one
        m3 = ok(self, self.edit(m, sec, [{'op': 'variants', 'order': [V('proton', 'wg'), V('proton', 'ovpn')]}]))
        self.assertEqual(pair(m3)['active'], pair(m3)['members'][0])  # t1 left the pair: the 1st variant is the active one

    def test_removing_the_reserve_provider_clears_the_stale_reserve_record(self):
        # found on the MT6000 04.12: a provider move SAVED c['reserve'] into the pair; after «no reserve provider» it stayed and kept the tunnel up
        m, sec = two()
        m = ok(self, self.edit(m, sec, [{'op': 'provider_reserve', 'provider': 'proton', 'on': True}]))
        pair(m)['reserve'] = {'provider': 'proton', 'members': ['t3'], 'primary': 't3', 'keep': ['t3'], 'sessions': 1}  # what save_model left
        m2 = ok(self, self.edit(m, sec, [{'op': 'provider_reserve', 'provider': 'proton', 'on': False}]))
        self.assertNotIn('reserve', pair(m2))
        self.assertNotIn('tier2', pair(m2))
        self.assertEqual(m2.get('providers', []), [])
        # the order is cleared with it (the reserve tier was the 3rd + 4th variant)
        m3 = ok(self, self.edit(two()[0], sec, [{'op': 'variants', 'order': [V('nordvpn', 'wg'), V('nordvpn', 'ovpn'), V('proton', 'wg'), V('proton', 'ovpn')]}]))
        self.assertIn('tier2', pair(m3))
        m4 = ok(self, self.edit(m3, sec, [{'op': 'provider_reserve', 'provider': 'proton', 'on': False}]))
        self.assertNotIn('tier2', pair(m4))
        self.assertNotIn('variants', m4)

    # --- Nano review of -122 (X1..X5) ---
    def test_x1_a_removed_tier2_channel_does_not_switch_the_reserve_off(self):
        m, sec = two()
        m2 = ok(self, self.edit(m, sec, [{'op': 'variants', 'order': [V('proton', 'wg'), V('proton', 'ovpn'), V('nordvpn', 'wg'), V('nordvpn', 'ovpn')]}]))
        pair(m2)['tier2'] = ['gone1', 'gone2']
        self.assertEqual(self.call('ov_prov.reserve_name', m2), 'nordvpn')  # the providers entry decides when no tier2 channel is alive

    def test_x3_the_order_with_the_main_provider_as_3rd_variant_is_a_valid_reserve(self):
        m, sec = two()
        m2 = ok(self, self.edit(m, sec, [{'op': 'variants', 'order': [V('nordvpn', 'wg'), V('proton', 'wg'), V('nordvpn', 'ovpn')]}]))
        v = self.call('ov_servers.providers_view', m2, {})
        self.assertNotEqual(v['state'], 'empty')
        self.assertTrue(v['members'])

    def test_x4_x5_keep_follows_the_protocol_and_the_start_protocol_picks_the_primary(self):
        m, sec = two()
        m2 = ok(self, self.edit(m, sec, [{'op': 'variants', 'order': [V('proton', 'wg'), V('proton', 'ovpn'), V('nordvpn', 'ovpn'), V('nordvpn', 'wg')]}]))
        a = self.call('ov_prov.attach_reserve', copy.deepcopy(m2), 1, 1)
        rs = pair(a)['reserve']
        self.assertEqual(rs['keep'], ['v1'])        # reserve_keep 1 = OpenVPN
        self.assertEqual(rs['primary'], 'v1')       # the 3rd variant is OpenVPN: the reserve starts with it
        b = self.call('ov_prov.attach_reserve', copy.deepcopy(m2), 0, 1)
        self.assertEqual(pair(b)['reserve']['keep'], ['t1'])  # reserve_keep 0 = WireGuard

    def test_refusals(self):
        m, sec = two()
        cases = [([V('proton', 'wg')], 'form'),                                            # one variant
                 ([V('proton', 'wg')] * 2, 'duplicate'),                                    # a variant twice
                 ([V('proton', 'wg'), V('nordvpn', 'tcp')], 'form'),                        # a protocol that does not exist
                 ([V('proton', 'wg'), {'provider': 'proton'}], 'form'),
                 ([V('proton', 'wg')] + [V('nordvpn', 'wg')] * 4, 'form'),                  # five
                 ([V('proton', 'wg'), V('mullvad', 'wg')], 'no_member')]                    # Mullvad has no server in the copy
        for order, why in cases:
            r = self.edit(m, sec, [{'op': 'variants', 'order': order}])
            self.assertFalse(r['ok'], order)
            self.assertEqual(errs(r)[0]['why'], why, order)
        r = self.edit(m, sec, [{'op': 'variants', 'order': [V('proton', 'wg'), V('nowhere', 'wg')]}])
        self.assertFalse(r['ok'])
        self.assertEqual(errs(r)[0]['code'], C('OWN-UNKNOWN-ID'))


if __name__ == '__main__':
    unittest.main()
