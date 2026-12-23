# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 item 31 - blocker of -111: ov_prov.set_reserve had no caller (no RPC, no page control), so the owner could never
choose the reserve provider and the provider failover NordVPN -> Proton could never run. Now:
  1. op provider_reserve {provider | account, on} of the page's ONE write path (rpc ownvpn edit, ov_servers.edit; all or nothing) ->
     ov_prov.set_reserve: refused for the primary provider / an account sharing its hosts (VPN-OWN-576 why same_account), for a provider /
     account without a server or host of its own (VPN-OWN-571 why no_servers), for no such provider / account (OWN-UNKNOWN-ID), «off» for
     a provider that is not the reserve (why not_reserve); the result VPN-OWN-572 (set) / VPN-OWN-170 (removed), one journal line;
  2. providers_view (servers_get 'providers' and status 'providers'): the main provider, the reserve, the reserve's state (none / empty /
     off / ready / starting / kept / down / carrying), the kept tunnel and its kind, the item-31 settings and the rows of the providers
     with «may be the reserve» and the refusal code.
Pure (Twin: every call replayed on the Lua twin) and App (both twins: rpc ownvpn edit / servers_get, status)."""
import copy
import json
import os
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_ctl  # noqa: E402
import ov_exec  # noqa: E402
import ov_import  # noqa: E402
import ov_main  # noqa: E402
from test_ov_srv import SEC, Twin, base, entry, host, wg  # noqa: E402
from test_ov_lanes86 import TWINS, Box, code_lines  # noqa: E402
from test_ov_acct111 import journal  # noqa: E402

C = ov_main.C
PRIV3 = 'R' * 42 + 'A='


def two():
    """base() (NordVPN: pair t1 + v1, lane t2 + v2) + a Proton WireGuard account i3 (US-FREE#125, a .conf of the page, in no line), a Proton
    OpenVPN account v3 (an .ovpn of the page), an 'other' account i4 whose server is a NordVPN host (the same account under another label)
    and a Mullvad account i5 with no server left."""
    m = ov_import.upgrade(base())
    m['identities'] += [{'id': 'i3', 'source': 'manual', 'address': ['10.2.0.2/32'], 'mtu': 1420, 'provider': 'proton'},
                        {'id': 'i4', 'source': 'manual', 'address': ['10.6.0.2/32'], 'mtu': 1420, 'provider': 'wg'},
                        {'id': 'i5', 'source': 'manual', 'address': ['10.7.0.2/32'], 'mtu': 1420, 'provider': 'mullvad'}]
    m['servers'] += [wg('s50', '149.88.27.235', 'us', identity='i3', provider='proton', name='US-FREE#125', source='manual', origin='file'),
                     wg('s51', '203.0.113.1', 'de', identity='i4', provider='wg', source='manual', origin='file')]
    m['openvpn'].append(entry('v3', [host('185.159.157.1', name='node-ch-01.protonvpn.net', id='h9')], origin='file',
                              provider_auto={'id': 'proton', 'plan': 'free'}))
    m['own']['edits'] = True
    sec = dict(SEC, **{'key:i3': PRIV3, 'ovpn:v3': {'ca': 'CA3', 'tls': None, 'user': 'pu', 'password': 'pp'}})
    return m, sec


def errs(r):
    return [{k: v for k, v in e.items() if k != 'bad'} for e in r['errors']]


def ok(self, r):
    self.assertTrue(r['ok'], r)
    return r['model']


class Op(Twin):
    def edit(self, m, sec, ops, mode='off'):
        return self.call('ov_servers.edit', m, sec, ops, {'mode': mode})

    def test_chosen_by_provider_and_by_account_then_removed(self):
        m, sec = two()
        for ops in ([{'op': 'provider_reserve', 'provider': 'proton', 'on': True}],
                    [{'op': 'provider_reserve', 'account': 'wg:i3', 'on': True}],
                    [{'op': 'provider_reserve', 'account': 'v3', 'on': True}],  # the bare id of an OpenVPN account
                    [{'op': 'provider_reserve', 'account': 'i3', 'provider': 'proton', 'on': True}]):
            r = self.edit(m, sec, ops)
            m2 = ok(self, r)
            self.assertEqual(r['results'], [{'i': 0, 'code': C('OWN-PROVIDER-PROFILE'), 'id': 'proton'}], ops)
            self.assertEqual(m2['providers'], [{'name': 'proton', 'role': 'reserve'}], ops)
            self.assertEqual(self.call('ov_prov.reserve_name', m2), 'proton')
            self.assertNotIn(PRIV3, json.dumps([r['results'], m2]))
        # the daemon attaches the reserve tier from it (ov_main.prov_attach): its own WireGuard tunnel over US-FREE#125, kept up
        c = next(x for x in self.call('ov_prov.attach_reserve', m2, 0, 1)['channels'] if x['role'] == 'pair')
        self.assertEqual((c['reserve']['provider'], c['reserve']['members'], c['reserve']['keep']), ('proton', ['t3', 'v3'], ['t3']))
        # removed: the key leaves the copy (no empty providers list), the reserve is gone; «off» again is harmless
        r = self.edit(m2, sec, [{'op': 'provider_reserve', 'provider': 'proton', 'on': False}])
        m3 = ok(self, r)
        self.assertEqual(r['results'], [{'i': 0, 'code': C('OWN-STORE-SAVED'), 'id': 'proton'}])
        self.assertNotIn('providers', m3)
        self.assertIsNone(self.call('ov_prov.reserve_name', m3))
        ok(self, self.edit(m3, sec, [{'op': 'provider_reserve', 'on': False}]))
        # another provider's role kept (an owner's 'none' row stays), only the reserve leaves
        m4 = copy.deepcopy(m2)
        m4['providers'].insert(0, {'name': 'mullvad', 'role': 'none'})
        self.assertEqual(ok(self, self.edit(m4, sec, [{'op': 'provider_reserve', 'on': False}]))['providers'], [{'name': 'mullvad', 'role': 'none'}])

    def test_refusals(self):
        m, sec = two()
        P = 'provider_reserve'
        for op, field, why, key in (
                ({'op': P, 'provider': 'nordvpn', 'on': True}, 'provider', 'same_account', 'OWN-PROVIDER-SAME-ACCOUNT'),    # the primary
                ({'op': P, 'account': 'ovpn:v1', 'on': True}, 'account', 'same_account', 'OWN-PROVIDER-SAME-ACCOUNT'),     # its account
                ({'op': P, 'provider': 'other', 'on': True}, 'provider', 'same_account', 'OWN-PROVIDER-SAME-ACCOUNT'),      # a NordVPN host
                ({'op': P, 'provider': 'mullvad', 'on': True}, 'provider', 'no_servers', 'OWN-PROVIDER-NO-RESERVE'),        # nothing to run
                ({'op': P, 'account': 'wg:i5', 'on': True}, 'account', 'no_servers', 'OWN-PROVIDER-NO-RESERVE'),
                ({'op': P, 'provider': 'expressvpn', 'on': True}, 'provider', 'unknown', 'OWN-UNKNOWN-ID'),
                ({'op': P, 'account': 'wg:i9', 'on': True}, 'account', 'unknown', 'OWN-UNKNOWN-ID'),
                ({'op': P, 'account': 'i3', 'provider': 'mullvad', 'on': True}, 'provider', 'account', 'OWN-EDIT-REFUSED'),
                ({'op': P, 'provider': 'proton'}, 'on', 'form', 'OWN-EDIT-REFUSED'),
                ({'op': P, 'provider': 'proton', 'on': 'yes'}, 'on', 'form', 'OWN-EDIT-REFUSED'),
                ({'op': P, 'on': True}, 'provider', 'form', 'OWN-EDIT-REFUSED'),
                ({'op': P, 'account': 7, 'on': True}, 'account', 'form', 'OWN-EDIT-REFUSED'),
                ({'op': P, 'provider': 'proton', 'on': False}, 'provider', 'not_reserve', 'OWN-EDIT-REFUSED')):
            r = self.edit(m, sec, [op])
            self.assertFalse(r['ok'], op)
            self.assertEqual(errs(r), [{'i': 0, 'field': field, 'code': C(key), 'why': why}], op)
        # an account whose servers were all removed: no server of its own
        m2 = copy.deepcopy(m)
        next(s for s in m2['servers'] if s['id'] == 's50')['enabled'] = False
        self.assertEqual(errs(self.edit(m2, sec, [{'op': P, 'account': 'wg:i3', 'on': True}]))[0]['why'], 'no_servers')
        # all or nothing: a refused reserve keeps the rest of the batch out
        r = self.edit(m, sec, [{'op': 'enable', 'server': 's2', 'on': False}, {'op': P, 'provider': 'nordvpn', 'on': True}])
        self.assertEqual((r['ok'], r['results']), (False, []))


def prov_rows(v):
    return [(x['name'], x['role'], x['ok'], x.get('why'), x['wg'], x['ovpn']) for x in v['list']]


class View(Twin):
    def test_rows_and_states(self):
        m, sec = two()
        v = self.call('ov_servers.providers_view', m, {'mode': 'off'})
        self.assertEqual((v['primary'], v['reserve'], v['state']), ('nordvpn', None, 'none'))
        self.assertEqual(prov_rows(v), [('nordvpn', 'primary', False, 'primary', 6, 3), ('mullvad', 'none', False, 'no_servers', 0, 0),
                                        ('other', 'none', False, 'same_account', 1, 0), ('proton', 'none', True, None, 1, 1)])
        self.assertEqual(v['list'][3]['accounts'], [{'id': 'wg:i3', 'kind': 'wg', 'servers': 1}, {'id': 'ovpn:v3', 'kind': 'ovpn', 'servers': 1}])
        self.assertEqual((v['list'][1]['code'], v['list'][2]['code']), (C('OWN-PROVIDER-NO-RESERVE'), C('OWN-PROVIDER-SAME-ACCOUNT')))
        self.assertEqual(v['settings'], {'provider_failover': 1, 'provider_return_after': 120, 'provider_bridge': 1, 'provider_bridge_after': 180, 'provider_bridge_silent': 1,
                                         'reserve_plan': 1, 'reserve_keep': 0})
        m2 = ok(self, self.call('ov_servers.edit', m, sec, [{'op': 'provider_reserve', 'provider': 'proton', 'on': True}], {'mode': 'off'}))
        f = {'mode': 'off', 'now': 1000.0}
        v = self.call('ov_servers.providers_view', m2, f)
        self.assertEqual((v['reserve'], v['state'], v['members'], v['keep'], v['keep_kind']), ('proton', 'ready', ['t3', 'v3'], ['t3'], ['wg']))
        self.assertEqual(v['list'][3]['role'], 'reserve')
        self.assertEqual(self.call('ov_servers.providers_view', m2, dict(f, prov_cfg={'provider_failover': 0}))['state'], 'off')
        self.assertEqual(self.call('ov_servers.providers_view', m2, dict(f, prov_cfg={'reserve_keep': 1}))['keep_kind'], ['ovpn'])
        on = dict(f, mode='on')
        self.assertEqual(self.call('ov_servers.providers_view', m2, on)['state'], 'starting')
        v = self.call('ov_servers.providers_view', m2, dict(on, prov={'ready': True, 'up': ['t3']}))
        self.assertEqual((v['state'], v['code']), ('kept', C('OWN-PROVIDER-RESERVE-READY')))
        v = self.call('ov_servers.providers_view', m2, dict(on, prov={'up': ['t3'], 'rst': {'fails': {'t3': 3}}}))
        self.assertEqual((v['state'], v['code']), ('down', C('OWN-PROVIDER-RESERVE-DOWN')))
        v = self.call('ov_servers.providers_view', m2, dict(on, prov={'up': ['v3'], 'swap': True}))  # 568: its OpenVPN instead of its WG
        self.assertEqual((v['state'], v['keep'], v['keep_kind']), ('starting', ['v3'], ['ovpn']))
        v = self.call('ov_servers.providers_view', m2, dict(on, prov={'on': 'reserve', 'mode': 'full', 'since': 940.4, 'ready': True}))
        self.assertEqual((v['state'], v['bridge'], v['for_s'], v['code']), ('carrying', False, 60, C('OWN-PROVIDER-FAILOVER')))
        v = self.call('ov_servers.providers_view', m2, dict(on, prov={'on': 'reserve', 'mode': 'bridge', 'since': 990}))
        self.assertEqual((v['state'], v['bridge'], v['code']), ('carrying', True, C('OWN-PROVIDER-BRIDGE')))
        # the reserve lost its servers (removed on the page) / they are switched off: chosen, nothing to run - 571
        m3 = copy.deepcopy(m2)
        m3['servers'] = [s for s in m3['servers'] if s['id'] != 's50']
        m3['openvpn'] = [e for e in m3['openvpn'] if e['id'] != 'v3']
        v = self.call('ov_servers.providers_view', m3, on)
        self.assertEqual((v['reserve'], v['state'], v['code']), ('proton', 'empty', C('OWN-PROVIDER-NO-RESERVE')))  # its key is still there
        m3 = copy.deepcopy(m2)
        next(s for s in m3['servers'] if s['id'] == 's50')['enabled'] = False
        m3['openvpn'][-1]['servers'] = []
        v = self.call('ov_servers.providers_view', m3, on)
        self.assertEqual((v['reserve'], v['state'], v['code']), ('proton', 'empty', C('OWN-PROVIDER-NO-RESERVE')))

    def test_servers_get_carries_the_block(self):
        m, sec = two()
        v = self.call('ov_servers.view', m, {'mode': 'off', 'now': 1000.0, 'ctl': ov_ctl.prune({}, 1000, {}), 'cfg': {}, 'ovpn': {}, 'lanes': {},
                                             'login': []})
        self.assertEqual((v['providers']['primary'], v['providers']['state']), ('nordvpn', 'none'))
        self.assertNotIn(PRIV3, json.dumps(v))


class AppEdit(unittest.TestCase):
    def rpc(self, box, twin, action, **k):
        return box.run(twin, 'rpc', method='ownvpn', text=json.dumps(dict({'action': action}, **k)))

    def test_rpc_edit_then_servers_get_and_status(self):
        m, sec = two()
        m['own']['rev'] = 5
        for twin in TWINS:
            box = Box(self, m, sec)
            _s, ans = self.rpc(box, twin, 'edit', base=5, rid='resv111-%s-a' % twin,
                               ops=[{'op': 'provider_reserve', 'provider': 'proton', 'on': True}])
            self.assertEqual((ans['done'], ans['results'][0]['code']), (True, C('OWN-PROVIDER-PROFILE')), (twin, ans))
            self.assertEqual(box.model()['providers'], [{'name': 'proton', 'role': 'reserve'}], twin)
            self.assertEqual(code_lines(journal(box), 'OWN-PROVIDER-PROFILE'),
                             ['%s op=provider_reserve id=proton on=true' % C('OWN-PROVIDER-PROFILE')], twin)
            _s, v = self.rpc(box, twin, 'servers_get')
            p = v['providers']
            self.assertEqual((p['primary'], p['reserve'], p['state'], p['keep_kind']), ('nordvpn', 'proton', 'ready', ['wg']), twin)
            self.assertNotIn(PRIV3, json.dumps(v), twin)
            # refused: nothing written, the code named
            _s, ans = self.rpc(box, twin, 'edit', base=6, rid='resv111-%s-b' % twin,
                               ops=[{'op': 'provider_reserve', 'provider': 'nordvpn', 'on': True}])
            self.assertEqual((ans['done'], ans['errors'][0]['code'], ans['errors'][0]['why']),
                             (False, C('OWN-PROVIDER-SAME-ACCOUNT'), 'same_account'), twin)
            _s, ans = self.rpc(box, twin, 'edit', base=6, rid='resv111-%s-c' % twin,
                               ops=[{'op': 'provider_reserve', 'provider': 'proton', 'on': False}])
            self.assertEqual((ans['done'], ans['results'][0]['code']), (True, C('OWN-STORE-SAVED')), (twin, ans))
            self.assertNotIn('providers', box.model(), twin)
            self.assertEqual(code_lines(journal(box), 'OWN-STORE-SAVED')[-2], '%s op=provider_reserve id=proton on=false' % C('OWN-STORE-SAVED'), twin)

    def test_status_names_the_providers(self):
        m, sec = two()
        m['providers'] = [{'name': 'proton', 'role': 'reserve'}]
        for twin in TWINS:
            box = Box(self, m, sec, 'on')
            ov_exec.write_json(os.path.join(box.ram, 'ctl.json'), {'prov': {'on': 'primary', 'ready': True, 'up': ['t3']}})
            _s, st = box.run(twin, 'rpc', method='ownvpn_status', text='{}')
            p = st['providers']
            self.assertEqual((p['primary'], p['reserve'], p['state'], p['keep']), ('nordvpn', 'proton', 'kept', ['t3']), twin)


if __name__ == '__main__':
    unittest.main()
