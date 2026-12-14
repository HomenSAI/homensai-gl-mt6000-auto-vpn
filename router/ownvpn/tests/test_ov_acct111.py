# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 (the Proton lane test 30.11, private/fix-a1270/PROTON-LANE-TEST.ru.md; BACKLOG-110 item 32):
  1. an account (WireGuard identity) can be removed: «Удалить аккаунт» (op account_remove) - refused while a server / tunnel uses it
     (VPN-OWN-661 with the users), else the identity and its private key leave secrets.json AND secrets.prev.json (VPN-OWN-660, the
     journal names the id, never the key); its removed servers nothing stands on leave with it;
  2. a lane can be created on the page: «Создать полосу» (op lane_create, VPN-OWN-662 / refused VPN-OWN-663): name, sites, member tunnels
     (one per protocol; a new WireGuard tunnel from chosen servers), place among the lanes, other_protocol; its list = <conf>/lists/own<N>.own;
     «Обновить из GL» never reports it; removing it (VPN-OWN-321) takes its list away; servers_get no longer says lane_create unsupported;
  3. a server that leaves its tunnel through a members change is named VPN-OWN-179 (answer note + journal line);
  4. the rpcd ownvpn branch makes its request file under umask 077.
  Pure (Twin: every call replayed on the Lua twin, ov_driver_srv.lua) and App (both twins, ov_driver_lanes86.lua: rpc ownvpn edit)."""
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
import ov_servers  # noqa: E402
from test_ov_srv import SEC, Twin, base, key, wg  # noqa: E402
from test_ov_lanes86 import TWINS, Box, code_lines  # noqa: E402

C = ov_main.C
PRIV2 = 'Q' * 42 + 'A='  # the Proton account's private key (never in an answer, never in the journal)


def proton(active=False, **k):
    """base() + the Proton account i2 with server s40 in the lane tunnel t2 (active there when `active`)."""
    m = ov_import.upgrade(base())
    m['identities'].append({'id': 'i2', 'source': 'manual', 'address': ['10.2.0.2/32'], 'mtu': 1420, 'provider': 'wg'})
    m['servers'].append(wg('s40', '194.180.33.3', 'ua', identity='i2', provider='wg', source='manual', origin='file', **k))
    t2 = m['tunnels'][1]
    t2['servers'].append('s40')
    if active:
        t2['active'], t2['identity'] = 's40', 'i2'
    m['own']['edits'] = True
    sec = dict(SEC, **{'key:i2': PRIV2})
    return m, sec


def journal(box):
    """The journal lines of the box's events.log (an rpc writes there, never to the caller's output), without the time."""
    try:
        with open(os.path.join(box.ram, 'events.log'), encoding='utf-8') as f:
            return [x.split(' ', 1)[1] for x in f.read().splitlines() if ' ' in x]
    except OSError:
        return []


def errs(r):
    return [{k: v for k, v in e.items() if k not in ('bad', 'id')} for e in r['errors']]


class Account(Twin):
    def test_refused_while_a_server_or_tunnel_uses_it(self):
        m, sec = proton()
        for mode in ('off', 'on'):
            r = self.call('ov_servers.edit', m, sec, [{'op': 'account_remove', 'account': 'i2'}], {'mode': mode})
            self.assertFalse(r['ok'])
            self.assertEqual(r['errors'], [{'i': 0, 'field': 'account', 'code': C('OWN-ACCOUNT-IN-USE'), 'why': 'in_use', 'users': ['s40']}])
        m, sec = proton(active=True)
        r = self.call('ov_servers.edit', m, sec, [{'op': 'remove', 'server': 's40'}, {'op': 'account_remove', 'account': 'i2'}], {'mode': 'on'})
        self.assertEqual(errs(r), [{'i': 1, 'field': 'account', 'code': C('OWN-ACCOUNT-IN-USE'), 'why': 'in_use', 'users': ['s40', 't2']}])
        self.assertNotIn(PRIV2, json.dumps(r))
        r = self.call('ov_servers.edit', m, sec, [{'op': 'account_remove', 'account': 'i9'}], {'mode': 'off'})
        self.assertEqual(errs(r), [{'i': 0, 'field': 'account', 'code': C('OWN-UNKNOWN-ID'), 'why': 'unknown'}])
        self.assertEqual(self.call('ov_servers.account_users', m, 'i1'), ['s1', 's2', 's3', 's4', 's5', 's6', 't1'])

    def test_removed_with_its_removed_server_and_key(self):
        m, sec = proton()
        for mode in ('off', 'on'):
            r = self.call('ov_servers.edit', m, sec, [{'op': 'remove', 'server': 's40'}, {'op': 'account_remove', 'account': 'i2'}],
                          {'mode': mode})
            self.assertTrue(r['ok'], r)
            self.assertEqual([x['code'] for x in r['results']], [C('OWN-EDIT-REMOVED'), C('OWN-ACCOUNT-REMOVED')])
            self.assertEqual(r['results'][1]['id'], 'i2')
            m2 = r['model']
            self.assertEqual([i['id'] for i in m2['identities']], ['i1'])
            self.assertNotIn('s40', [s['id'] for s in m2['servers']])            # purged with its account (the mode on too)
            self.assertNotIn('s40', m2['tunnels'][1]['servers'])
            self.assertNotIn('key:i2', r['secrets'])
            self.assertEqual(r['secrets']['key:i1'], SEC['key:i1'])
            self.assertEqual(r['forget'], ['key:i2'])                           # the caller takes it out of secrets.prev.json
            self.assertNotIn(PRIV2, json.dumps({k: v for k, v in r.items() if k != 'secrets'}))
        # the next server added gets a new account id, never i2 again (own.next)
        r2 = self.call('ov_servers.edit', r['model'], r['secrets'], [
            {'op': 'add', 'proto': 'wg', 'lines': [], 'host': '194.180.33.4', 'port': 51820, 'pub': key('n1'),
             'account': {'private_key': PRIV2, 'address': ['10.2.0.2/32']}}], {'mode': 'off'})
        self.assertTrue(r2['ok'], r2)
        self.assertEqual([i['id'] for i in r2['model']['identities']], ['i1', 'i3'])

    def test_purge_only_these(self):
        m, sec = proton()
        for s in m['servers']:
            if s['id'] in ('s40', 's5'):
                s['del'] = True
        m2, _s, gone, _ch = self.call('ov_servers.purge', m, sec, None, ['s40'])
        self.assertEqual(gone, ['s40'])
        self.assertIn('s5', [s['id'] for s in m2['servers']])


def lane_ops(**k):
    return [dict({'op': 'lane_create', 'name': 'Proton', 'list': 'Example.COM\n34.160.111.145\n# a comment\n', 'new_wg': ['s40'],
                  'place': 'first', 'other_protocol': False}, **k)]


class LaneCreate(Twin):
    def test_create_with_a_new_wireguard_tunnel(self):
        m, sec = proton()
        r = self.call('ov_servers.edit', m, sec, lane_ops(), {'mode': 'on'})
        self.assertTrue(r['ok'], r)
        self.assertEqual(r['results'], [{'i': 0, 'code': C('OWN-LANE-CREATED'), 'id': 'c3'}])
        m2 = r['model']
        self.assertEqual([c['id'] for c in m2['channels']], ['c1', 'c3', 'c2'])     # place first: before the other lanes
        c = m2['channels'][1]
        self.assertEqual(c, {'id': 'c3', 'role': 'lane', 'table': 5203, 'prio': 5213, 'mark': '0x00030000', 'label': 'Proton',
                             'targets': {'set': 'own3', 'gl_id': 'own:own3', 'origin': 'owner'}, 'members': ['t3'], 'active': 't3',
                             'other_protocol': False})
        self.assertEqual(m2['tunnels'][-1], {'id': 't3', 'dev': 'ovw3', 'kind': 'wg', 'identity': 'i2', 'servers': ['s40'], 'active': 's40',
                                             'cost': 0})
        self.assertEqual(r['lists'], {'own3': '# lane-id: own:own3\nexample.com\n34.160.111.145\n'})
        self.assertEqual(r['leaving'], [])
        self.assertEqual(self.call('ov_import.compare', m2, base())['channels'], [])  # «Обновить из GL»: no news
        d = self.call('ov_import.compare', m, base())['channels']
        self.assertNotIn('lane:own3', d)
        # removed again: its list goes with it, the tombstone keeps its number
        r2 = self.call('ov_servers.edit', m2, r['secrets'], [{'op': 'lane_remove', 'line': 'c3'}], {'mode': 'on'})
        self.assertTrue(r2['ok'], r2)
        self.assertEqual(r2['lists_gone'], ['own3'])
        r3 = self.call('ov_servers.edit', r2['model'], r2['secrets'], lane_ops(place='last', other_protocol=True, on=False), {'mode': 'off'})
        self.assertTrue(r3['ok'], r3)
        c4 = r3['model']['channels'][-1]
        self.assertEqual((c4['id'], c4['targets']['set'], c4['enabled'], c4['other_protocol']), ('c4', 'own4', False, True))
        self.assertEqual(c4['members'], ['t4'])                                    # t3 stays in the copy (like a removed GL lane's)

    def test_the_lane_reserve_flag(self):
        """a12-111 item 31 (owner В2): «use the reserve provider» of a lane - OFF by default (no key), on at the creation or by the lane row
        (op lane_reserve), shown in the lines of servers_get-like views; the provider level reads it (ov_prov.lane_reserve)."""
        m, sec = proton()
        r = self.call('ov_servers.edit', m, sec, lane_ops(), {'mode': 'on'})
        self.assertNotIn('reserve', r['model']['channels'][1])
        r = self.call('ov_servers.edit', m, sec, lane_ops(reserve=True), {'mode': 'on'})
        self.assertTrue(r['ok'], r)
        c = r['model']['channels'][1]
        self.assertEqual((c['id'], c.get('reserve')), ('c3', True))
        r2 = self.call('ov_servers.edit', r['model'], r['secrets'], [{'op': 'lane_reserve', 'line': 'c3', 'on': False}], {'mode': 'on'})
        self.assertTrue(r2['ok'], r2)
        self.assertNotIn('reserve', r2['model']['channels'][1])
        r3 = self.call('ov_servers.edit', r2['model'], r2['secrets'], [{'op': 'lane_reserve', 'line': 'c3', 'on': True}], {'mode': 'on'})
        self.assertEqual(r3['model']['channels'][1].get('reserve'), True)
        r4 = self.call('ov_servers.edit', r2['model'], r2['secrets'], [{'op': 'lane_reserve', 'line': 'c1', 'on': True}], {'mode': 'on'})
        self.assertFalse(r4['ok'])  # the pair is no lane

    def test_create_with_a_server_added_in_the_same_batch_and_an_openvpn_member(self):
        m, sec = proton()
        r = self.call('ov_servers.edit', m, sec, [
            {'op': 'add', 'proto': 'wg', 'lines': [], 'ref': 'n1', 'host': '194.180.33.9', 'port': 51820, 'pub': key('n9'), 'name': 'US-FREE#9',
             'country': 'us', 'account': 'i2'},
            {'op': 'lane_create', 'list': ['bank.example', '203.0.113.0/24'], 'new_wg': ['n1'], 'members': ['v2'], 'ref': 'L1'},
            {'op': 'lane_name', 'line': 'L1', 'name': 'x'}], {'mode': 'off'})
        # a lane created in the batch is not yet a line other operations of the batch can name (only servers have refs there)
        self.assertEqual(errs(r), [{'i': 2, 'field': 'line', 'code': C('OWN-UNKNOWN-ID'), 'why': 'unknown'}])
        r = self.call('ov_servers.edit', m, sec, [
            {'op': 'add', 'proto': 'wg', 'lines': [], 'ref': 'n1', 'host': '194.180.33.9', 'port': 51820, 'pub': key('n9'), 'name': 'US-FREE#9',
             'country': 'us', 'account': 'i2'},
            {'op': 'lane_create', 'list': ['bank.example', '203.0.113.0/24'], 'new_wg': ['n1'], 'members': ['v2']}], {'mode': 'off'})
        self.assertTrue(r['ok'], r)
        c = r['model']['channels'][-1]
        self.assertEqual((c['id'], c['members'], c['active'], c.get('label')), ('c3', ['t3', 'v2'], 't3', None))
        self.assertEqual(r['model']['tunnels'][-1]['servers'], ['s41'])
        self.assertEqual(r['lists'], {'own3': '# lane-id: own:own3\nbank.example\n203.0.113.0/24\n'})

    def test_refusals(self):
        m, sec = proton()
        cases = [
            (lane_ops(list='192.168.1.0/24\nok.example'), 'list', 'list_form', 'OWN-LANE-CREATE-REFUSED'),
            (lane_ops(list='# nothing\n'), 'list', 'list_empty', 'OWN-LANE-CREATE-REFUSED'),
            (lane_ops(list='a.example\n' * 6000), 'list', 'size', 'OWN-LANE-CREATE-REFUSED'),
            (lane_ops(list=7), 'list', 'form', 'OWN-LANE-CREATE-REFUSED'),
            (lane_ops(new_wg=None, members=[]), 'members', 'no_tunnel', 'OWN-LANE-CREATE-REFUSED'),
            (lane_ops(new_wg=None, members=['t1', 't2']), 'members', 'proto', 'OWN-LANE-CREATE-REFUSED'),
            (lane_ops(members=['t1']), 'new_wg', 'proto', 'OWN-LANE-CREATE-REFUSED'),
            (lane_ops(new_wg=None, members=['zz']), 'members', 'unknown', 'OWN-UNKNOWN-ID'),  # (+ id)
            (lane_ops(new_wg=['h1']), 'new_wg', 'unknown', 'OWN-UNKNOWN-ID'),
            (lane_ops(reserve='yes'), 'reserve', 'form', 'OWN-EDIT-REFUSED'),  # a12-111 item 31: the flag is a boolean
            (lane_ops(name='  '), 'name', 'name', 'OWN-EDIT-REFUSED'),
            (lane_ops(place='middle'), 'place', 'form', 'OWN-EDIT-REFUSED'),
            (lane_ops(other_protocol='yes'), 'other_protocol', 'form', 'OWN-EDIT-REFUSED'),
        ]
        for ops, field, why, code in cases:
            r = self.call('ov_servers.edit', m, sec, ops, {'mode': 'off'})
            self.assertEqual(errs(r), [{'i': 0, 'field': field, 'code': C(code), 'why': why}], (ops, r['errors']))
        r = self.call('ov_servers.edit', m, sec, lane_ops(list='192.168.1.0/24\nok.example\n1.0.0.0/4'), {'mode': 'off'})
        self.assertEqual(r['errors'][0]['bad'], [[1, 'local'], [3, 'broad']])
        # a lane without a switched-on server: the edit's own check (VPN-OWN-180)
        m2 = copy.deepcopy(m)
        m2['servers'][-1]['enabled'] = False
        r = self.call('ov_servers.edit', m2, sec, lane_ops(), {'mode': 'off'})
        self.assertEqual(errs(r), [{'i': 0, 'field': 'new_wg', 'code': C('OWN-EDIT-EMPTY-LINE'), 'why': 'empty_line'}])
        # the limits: channels, the lane numbers (a removed lane's number is never taken again)
        m3 = copy.deepcopy(m)
        m3['own']['removed'] = [{'key': 'lane:dst_net9', 'proto': 'lane', 'line': 'c7', 'n': 7}]
        r = self.call('ov_servers.edit', m3, sec, lane_ops(), {'mode': 'off'})
        self.assertEqual(r['model']['channels'][1]['id'], 'c8')
        m3['own']['removed'][0]['n'] = 79
        r = self.call('ov_servers.edit', m3, sec, lane_ops(), {'mode': 'off'})
        self.assertEqual(errs(r), [{'i': 0, 'field': 'line', 'code': C('OWN-LIMIT'), 'why': 'limit'}])
        m4 = copy.deepcopy(m)
        m4['channels'] += [dict(m['channels'][1], id='c%d' % n, table=5200 + n, prio=5210 + n, mark='0x%08x' % (n << 16),
                                targets={'set': 'dst_net%d' % n}) for n in range(3, 9)]
        r = self.call('ov_servers.edit', m4, sec, lane_ops(), {'mode': 'off'})
        self.assertEqual(errs(r), [{'i': 0, 'field': 'line', 'code': C('OWN-LIMIT'), 'why': 'limit'}])

    def test_servers_get_no_longer_says_unsupported(self):
        m, _sec = proton()
        facts = {'mode': 'off', 'now': 1000.0, 'ctl': ov_ctl.prune({}, 1000, {}), 'cfg': {}, 'ovpn': {}, 'lanes': {}, 'login': []}
        v = self.call('ov_servers.view', m, facts)
        self.assertEqual(v['unsupported'], ['devices', 'dns_rework'])
        self.assertNotIn(PRIV2, json.dumps(v))


class MembersLeaving(Twin):
    def test_members_change_names_179(self):
        m, sec = proton()
        r = self.call('ov_servers.edit', m, sec, [{'op': 'members', 'tunnel': 't1', 'servers': ['s2', 's3']}], {'mode': 'on'})
        self.assertTrue(r['ok'], r)
        self.assertEqual(r['leaving'], ['s1'])
        self.assertEqual(r['notes'], [{'i': 0, 'code': C('OWN-EDIT-LEAVING'), 'server': 's1', 'tunnel': 't1'}])
        self.assertEqual(r['results'], [{'i': 0, 'code': C('OWN-STORE-SAVED'), 'id': 't1'}])
        # OpenVPN: the host a process stands on leaves the entry
        r = self.call('ov_servers.edit', m, sec, [{'op': 'members', 'tunnel': 'v1', 'servers': ['h2']}], {'mode': 'on', 'busy': {'v1': ['h1']}})
        self.assertTrue(r['ok'], r)
        self.assertEqual(r['notes'], [{'i': 0, 'code': C('OWN-EDIT-LEAVING'), 'server': 'h1', 'tunnel': 'v1'}])
        # nothing leaves: no note; the mode off: no note (nothing runs)
        r = self.call('ov_servers.edit', m, sec, [{'op': 'members', 'tunnel': 't1', 'servers': ['s1', 's3']}], {'mode': 'on'})
        self.assertEqual((r['leaving'], r['notes']), ([], []))
        r = self.call('ov_servers.edit', m, sec, [{'op': 'members', 'tunnel': 't1', 'servers': ['s2', 's3']}], {'mode': 'off'})
        self.assertEqual((r['leaving'], r['notes']), ([], []))


# --------------------------------------------------------------------------------------------------------------------------- the App
class AppEdit(unittest.TestCase):
    def rpc(self, box, twin, ops, base):
        return box.run(twin, 'rpc', method='ownvpn', text=json.dumps({'action': 'edit', 'base': base, 'rid': 'acct111-%s-%d' % (twin, base),
                                                                       'ops': ops}))

    def test_account_key_leaves_secrets_and_the_previous_copy(self):
        m, sec = proton()
        m['own']['rev'] = 5
        for twin in TWINS:
            box = Box(self, m, sec)
            ov_exec.write_json(os.path.join(box.conf, 'secrets.prev.json'), sec)
            said, ans = self.rpc(box, twin, [{'op': 'remove', 'server': 's40'}, {'op': 'account_remove', 'account': 'i2'}], 5)
            self.assertEqual((ans['done'], ans['code']), (True, C('OWN-STORE-SAVED')), (twin, ans))
            for name in ('secrets.json', 'secrets.prev.json'):
                path = os.path.join(box.conf, name)
                got = ov_exec.read_json(path)
                self.assertNotIn('key:i2', got, (twin, name))
                self.assertEqual(got['key:i1'], SEC['key:i1'], (twin, name))
                self.assertEqual(os.stat(path).st_mode & 0o077, 0, (twin, name)) if os.name == 'posix' else None
                with open(path, encoding='utf-8') as f:
                    self.assertNotIn(PRIV2, f.read(), (twin, name))
            self.assertEqual(code_lines(journal(box), 'OWN-ACCOUNT-REMOVED'), ['%s op=account_remove id=i2 prev=clean' % C('OWN-ACCOUNT-REMOVED')],
                             (twin, said))
            self.assertFalse(any(PRIV2 in x for x in (said if isinstance(said, list) else []) + journal(box)), twin)  # (Lua: an empty said is {})
            self.assertNotIn(PRIV2, json.dumps(ans), twin)
            self.assertEqual([i['id'] for i in box.model()['identities']], ['i1'], twin)
            # refused while used: nothing written, the users named
            said, ans = self.rpc(box, twin, [{'op': 'account_remove', 'account': 'i1'}], 6)
            self.assertEqual((ans['done'], ans['errors'][0]['code'], ans['errors'][0]['users'][-1]), (False, C('OWN-ACCOUNT-IN-USE'), 't2'), twin)

    def test_lane_create_writes_its_list_and_remove_takes_it(self):
        m, sec = proton()
        m['own']['rev'] = 5
        for twin in TWINS:
            box = Box(self, m, sec)
            said, ans = self.rpc(box, twin, lane_ops(), 5)
            self.assertEqual((ans['done'], ans.get('results', [{}])[0].get('code')), (True, C('OWN-LANE-CREATED')), (twin, ans))
            self.assertNotIn('lists', ans, twin)
            path = os.path.join(box.conf, 'lists', 'own3.own')
            with open(path, encoding='utf-8') as f:
                self.assertEqual(f.read(), '# lane-id: own:own3\nexample.com\n34.160.111.145\n', twin)
            self.assertEqual(code_lines(journal(box), 'OWN-LANE-CREATED'), ['%s op=lane_create id=c3' % C('OWN-LANE-CREATED')], twin)
            c = next(x for x in box.model()['channels'] if x['id'] == 'c3')
            self.assertEqual(c['targets'], {'set': 'own3', 'gl_id': 'own:own3', 'origin': 'owner'}, twin)
            # the lane runs from its own list (lanes_read: source own)
            app = ov_main.App(box.conf, box.ram, out=lambda _l: None)
            x = app.lanes_read(box.model())['own3']
            self.assertEqual((x['source'], x['domains'], len(x['nets'])), ('own', ['example.com'], 1), twin)
            said, ans = self.rpc(box, twin, [{'op': 'lane_remove', 'line': 'c3'}], 6)
            self.assertTrue(ans['done'], (twin, ans))
            self.assertFalse(os.path.exists(path), twin)
            self.assertEqual(code_lines(journal(box), 'OWN-LANE-REMOVED'), ['%s op=lane_remove id=c3' % C('OWN-LANE-REMOVED')], twin)

    def test_members_change_journal_179(self):
        m, sec = proton()
        m['own']['rev'] = 5
        for twin in TWINS:
            box = Box(self, m, sec, 'on')
            said, ans = self.rpc(box, twin, [{'op': 'members', 'tunnel': 't1', 'servers': ['s2', 's3']}], 5)
            self.assertTrue(ans['done'], (twin, ans))
            self.assertEqual(ans['notes'], [{'i': 0, 'code': C('OWN-EDIT-LEAVING'), 'server': 's1', 'tunnel': 't1'}], twin)
            self.assertEqual(code_lines(journal(box), 'OWN-EDIT-LEAVING'), ['%s op=members id=s1 tunnel=t1' % C('OWN-EDIT-LEAVING')], (twin, said))


class Rpcd(unittest.TestCase):
    def test_ownvpn_request_file_under_umask_077(self):
        text = (PKG.parent.parent / 'libexec' / 'rpcd' / 'homensai-vpn').read_text(encoding='utf-8')
        branch = text[text.index('call:ownvpn:2|call:ownvpn_status:2|call:ownvpn_view:2|call:ownvpn_state:2)'):]
        branch = branch[:branch.index(';;')]
        self.assertIn('req=$(umask 077; mktemp /var/run/homensai-vpn/rpc-in.XXXXXX', branch)
        self.assertNotIn('req=$(mktemp', branch)


if __name__ == '__main__':
    unittest.main()
