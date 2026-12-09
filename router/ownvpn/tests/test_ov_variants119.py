# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a13-119 (owner 03.12 «произвольный порядок вариантов»): the protocol a provider STARTS with.
  op variant_first {provider, proto: 'wg' | 'ovpn'} of the page's one write path (ov_servers.edit; every call is replayed on the Lua twin):
  - the MAIN provider: the pair's member of that kind becomes the pair's primary;
  - the RESERVE provider: model['providers'] entry 'proto' (it survives choosing the same reserve again) and ov_prov.attach_reserve puts that
    member first (reserve['primary'], the kept-up members and the sessions stay as they were);
  - refused: another provider (not_reserve), an unknown provider (OWN-UNKNOWN-ID), a bad protocol (form), a protocol the provider has nothing of;
  providers_view rows say which protocol each provider starts with ('first')."""
import copy
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov' / 'py'))
import ov_main  # noqa: E402
import ov_prov  # noqa: E402
import ov_servers  # noqa: E402
from test_ov_srv import Twin  # noqa: E402
from test_ov_reserveui111 import errs, ok, two  # noqa: E402

C = ov_main.C


def pair(m):
    return next(c for c in m['channels'] if c.get('role') == 'pair')


class VariantFirst(Twin):
    def edit(self, m, sec, ops, mode='off'):
        return self.call('ov_servers.edit', m, sec, ops, {'mode': mode})

    def test_main_provider_starts_with_the_chosen_protocol(self):
        m, sec = two()
        self.assertEqual(pair(m)['members'], ['t1', 'v1'])
        self.assertEqual(pair(m)['primary'], 't1')
        r = self.edit(m, sec, [{'op': 'variant_first', 'provider': 'nordvpn', 'proto': 'ovpn'}])
        m2 = ok(self, r)
        self.assertEqual(r['results'], [{'i': 0, 'code': C('OWN-STORE-SAVED'), 'id': pair(m)['id']}])
        self.assertEqual(pair(m2)['primary'], 'v1')
        m3 = ok(self, self.edit(m2, sec, [{'op': 'variant_first', 'provider': 'nordvpn', 'proto': 'wg'}]))
        self.assertEqual(pair(m3)['primary'], 't1')

    def test_reserve_provider_starts_with_the_chosen_protocol(self):
        m, sec = two()
        m = ok(self, self.edit(m, sec, [{'op': 'provider_reserve', 'provider': 'proton', 'on': True}]))
        base = self.call('ov_prov.attach_reserve', copy.deepcopy(m), 0, 1)
        self.assertEqual(pair(base)['reserve']['members'][-1], 'v3')
        self.assertNotEqual(pair(base)['reserve']['primary'], 'v3')  # the default: the WireGuard member first
        r = self.edit(m, sec, [{'op': 'variant_first', 'provider': 'proton', 'proto': 'ovpn'}])
        m2 = ok(self, r)
        self.assertEqual(r['results'], [{'i': 0, 'code': C('OWN-PROVIDER-PROFILE'), 'id': 'proton'}])
        self.assertEqual(m2['providers'], [{'name': 'proton', 'role': 'reserve', 'proto': 'ovpn'}])
        a = self.call('ov_prov.attach_reserve', copy.deepcopy(m2), 0, 1)
        self.assertEqual(pair(a)['reserve']['primary'], 'v3')
        self.assertEqual(pair(a)['reserve']['members'], pair(base)['reserve']['members'])  # the same members, only the first changed
        self.assertEqual(pair(a)['reserve']['keep'], pair(base)['reserve']['keep'])
        m3 = ok(self, self.edit(m2, sec, [{'op': 'variant_first', 'provider': 'proton', 'proto': 'wg'}]))
        a3 = self.call('ov_prov.attach_reserve', copy.deepcopy(m3), 0, 1)
        self.assertEqual(pair(a3)['reserve']['primary'], pair(a3)['reserve']['members'][0])

    def test_the_same_reserve_chosen_again_keeps_its_first_protocol(self):
        m, sec = two()
        m = ok(self, self.edit(m, sec, [{'op': 'provider_reserve', 'provider': 'proton', 'on': True},
                                        {'op': 'variant_first', 'provider': 'proton', 'proto': 'ovpn'}]))
        m2 = ok(self, self.edit(m, sec, [{'op': 'provider_reserve', 'provider': 'proton', 'on': True}]))
        self.assertEqual(m2['providers'], [{'name': 'proton', 'role': 'reserve', 'proto': 'ovpn'}])

    def test_refusals(self):
        m, sec = two()
        m = ok(self, self.edit(m, sec, [{'op': 'provider_reserve', 'provider': 'proton', 'on': True}]))
        cases = [({'provider': 'mullvad', 'proto': 'wg'}, 'not_reserve'),   # neither the main nor the reserve provider
                 ({'provider': 'nordvpn', 'proto': 'tcp'}, 'form'),
                 ({'provider': 'nordvpn'}, 'form')]
        for op, why in cases:
            r = self.edit(m, sec, [dict(op, op='variant_first')])
            self.assertFalse(r['ok'], op)
            self.assertEqual(errs(r)[0]['why'], why, op)
        r = self.edit(m, sec, [{'op': 'variant_first', 'provider': 'nowhere', 'proto': 'wg'}])
        self.assertFalse(r['ok'])
        self.assertEqual(errs(r)[0]['code'], C('OWN-UNKNOWN-ID'))
        # a reserve without any OpenVPN host cannot start with OpenVPN
        m2, sec2 = two()
        m2['openvpn'] = [e for e in m2['openvpn'] if e['id'] != 'v3']
        m2 = ok(self, self.edit(m2, sec2, [{'op': 'provider_reserve', 'provider': 'proton', 'on': True}]))
        r = self.edit(m2, sec2, [{'op': 'variant_first', 'provider': 'proton', 'proto': 'ovpn'}])
        self.assertFalse(r['ok'])
        self.assertEqual(errs(r)[0]['why'], 'no_servers')

    def test_providers_view_says_what_each_provider_starts_with(self):
        m, sec = two()
        m = ok(self, self.edit(m, sec, [{'op': 'provider_reserve', 'provider': 'proton', 'on': True}]))
        rows = {x['name']: x for x in ov_servers.providers_view(m, {'mode': 'on'})['list']}
        self.assertEqual(rows['nordvpn']['first'], 'wg')
        self.assertEqual(rows['proton']['first'], 'wg')
        m = ok(self, self.edit(m, sec, [{'op': 'variant_first', 'provider': 'nordvpn', 'proto': 'ovpn'},
                                        {'op': 'variant_first', 'provider': 'proton', 'proto': 'ovpn'}]))
        rows = {x['name']: x for x in ov_servers.providers_view(m, {'mode': 'on'})['list']}
        self.assertEqual((rows['nordvpn']['first'], rows['proton']['first']), ('ovpn', 'ovpn'))
        self.assertIsNone(rows['mullvad']['first'])


if __name__ == '__main__':
    unittest.main()
