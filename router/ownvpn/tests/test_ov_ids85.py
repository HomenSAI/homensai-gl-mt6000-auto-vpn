# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-85 (Nano review n84small X1, private/release-pipeline/runs/nano-review-wt-84-small-n84small-*/REPORT.md): a FULL
import («Импорт» / «Обновить из GL» with the mode off on an unedited copy) numbered its records by position (import_gl s1.. / i1..,
upgrade h1..) and only then store_write sealed own.next - the new copy could give a NEW server an id of the replaced one, and with it the
controller's memory of another server. ov_import.renumber (both twins) runs before anything stores or references the fresh copy: the
same record keeps its id of the replaced copy, every other one gets an id above everything that copy ever gave.
  Renumber (Twin of test_ov_srv: every call replayed on the Lua twin)  - the pure function
  FullImport (both twins, ov_driver_ids85.lua)                          - App.cmd_import over GL texts on a copy with other ids"""
import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import gen_ov_cases as G1  # noqa: E402
import ov_exec  # noqa: E402
import ov_import  # noqa: E402
import ov_main  # noqa: E402
from test_ov_srv import Twin, base, wg, host, entry, key  # noqa: E402

LUA = shutil.which('lua5.1')


def rename(model, secrets, ren):
    """The copy `model` with its WireGuard server ids renamed {old: new} everywhere (servers, tunnels, psk secrets)."""
    m, sec = copy.deepcopy(model), dict(secrets)
    for s in m['servers']:
        s['id'] = ren.get(s['id'], s['id'])
    for t in m['tunnels']:
        for k in ('servers', 'other'):
            if isinstance(t.get(k), list):
                t[k] = [ren.get(x, x) for x in t[k]]
        t['active'] = ren.get(t['active'], t['active'])
    return m, {('psk:' + ren.get(k[4:], k[4:]) if k.startswith('psk:') else k): v for k, v in sec.items()}


def drop(model, secrets, sid):
    m, sec = copy.deepcopy(model), dict(secrets)
    m['servers'] = [s for s in m['servers'] if s['id'] != sid]
    for t in m['tunnels']:
        for k in ('servers', 'other'):
            if isinstance(t.get(k), list):
                t[k] = [x for x in t[k] if x != sid]
        if t['active'] == sid:
            t['active'] = t['servers'][0]
    sec.pop('psk:' + sid, None)
    return m, sec


def wkey(s):
    return (s['pub'], s['host'], s['port'])


class Renumber(Twin):
    def fresh(self):
        """A fresh import: positional ids s1.., i1.., hosts without ids."""
        f = base()
        f['servers'] = [wg('s1', '203.0.113.3'), wg('s2', '203.0.113.50', pub=key('new')), wg('s3', '203.0.113.99', pub=key('s5')),
                        wg('s4', '203.0.113.1', identity='i2', pub=key('s1'))]
        f['identities'] = [{'id': 'i1', 'address': ['10.5.0.2/32'], 'mtu': 1420}, {'id': 'i2', 'address': ['10.7.0.2/32'], 'mtu': 1420}]
        f['tunnels'] = [{'id': 't1', 'dev': 'ovw1', 'kind': 'wg', 'gl_iface': 'wgclient1', 'identity': 'i1', 'servers': ['s1', 's2', 's3'],
                         'active': 's2', 'other': ['s4'], 'countries': ['de'], 'cost': 0}]
        f['servers'][0]['pub'] = key('s3')
        f['openvpn'] = [entry('v1', [host('198.51.100.2', name='de1061.nordvpn.com'), host('198.51.100.77')])]
        f['channels'] = f['channels'][:1]
        f['notes'] = [{'code': ov_import.C('OWN-DUP-SERVER'), 'source': 'wireguard:peer_9', 'detail': 's2'}]
        return f

    def test_the_same_records_keep_their_ids_the_others_go_above(self):
        prev = ov_import.upgrade(base())               # s1..s6, i1, h1..h4 (h3 = 198.51.100.2:1194:udp)
        prev['own']['next']['s'] = 12                   # s7..s11 were given and removed
        psec = {'key:i1': 'K1', 'psk:s3': 'P3'}
        fsec = {'key:i1': 'K1', 'key:i2': 'K2', 'psk:s1': 'P3', 'psk:s2': 'PN', 'ovpn:v1': {'user': 'u'}}
        m, sec = self.call('ov_import.renumber', self.fresh(), fsec, prev, psec)
        # s1 = prev s3 (key + address + port), s2 = a new server (above 12), s3 = prev s5's key on another address (the key alone),
        # s4 = prev s1 (same server)
        self.assertEqual([s['id'] for s in m['servers']], ['s3', 's12', 's5', 's1'])
        self.assertEqual([x['id'] for x in m['identities']], ['i1', 'i2'])      # i1 = the same account; i2 new (i1 was the only one)
        self.assertEqual(m['servers'][3]['identity'], 'i2')
        t = m['tunnels'][0]
        self.assertEqual((t['servers'], t['active'], t['other'], t['identity']), (['s3', 's12', 's5'], 's12', ['s1'], 'i1'))
        self.assertEqual(sec, {'key:i1': 'K1', 'key:i2': 'K2', 'psk:s3': 'P3', 'psk:s12': 'PN', 'ovpn:v1': {'user': 'u'}})
        self.assertEqual([s['id'] for s in m['openvpn'][0]['servers']], ['h3', 'h5'])  # the same host keeps h3, a new one above h4
        self.assertEqual(m['notes'][0]['detail'], 's12')
        self.assertEqual(m['own']['next'], {'s': 13, 'i': 3, 'h': 6})
        # never an id of the replaced copy for another record
        old = {s['id']: wkey(s) for s in prev['servers']}
        for s in m['servers']:
            self.assertTrue(s['id'] not in old or old[s['id']][0] == s['pub'], s)

    def test_without_a_previous_copy(self):
        m, sec = self.call('ov_import.renumber', self.fresh(), {'psk:s1': 'x'}, None, None)
        self.assertEqual(([s['id'] for s in m['servers']], sec), (['s1', 's2', 's3', 's4'], {'psk:s1': 'x'}))
        self.assertEqual(m['own']['next'], {'s': 5, 'i': 3, 'h': 1})
        self.assertEqual(m['openvpn'][0]['servers'][0].get('id'), None)  # hosts get their ids from upgrade as before

    def test_inputs_untouched_and_idempotent(self):
        prev = ov_import.upgrade(base())
        f = self.fresh()
        f0 = copy.deepcopy(f)
        m, sec = self.call('ov_import.renumber', f, {'key:i1': 'K1'}, prev, {'key:i1': 'K1'})
        self.assertEqual(f, f0)
        m2, sec2 = self.call('ov_import.renumber', m, sec, m, sec)       # the copy against itself: nothing moves
        self.assertEqual(([s['id'] for s in m2['servers']], sec2), ([s['id'] for s in m['servers']], sec))


def lua_import(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_ids85.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'), timeout=120)
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-1200:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


class FullImport(unittest.TestCase):
    """App.cmd_import, mode off, on an unedited copy whose ids differ from GL's positions (an earlier import of another GL state): the
    new copy keeps every server's id, a server the copy did not know gets an id above its own.next - both twins."""

    def test_full_import_never_gives_an_id_of_the_replaced_copy_to_another_server(self):
        texts = copy.deepcopy(G1.TEXTS)
        first, fsec = ov_import.import_gl(texts, {'resolve': lambda h: None})
        self.assertGreaterEqual(len(first['servers']), 7)
        prev, psec = rename(first, fsec, {'s1': 's2', 's2': 's1'})     # GL's order changed since that import
        prev, psec = drop(prev, psec, 's7')                              # s7: given and removed long ago ...
        prev = ov_import.upgrade(prev)
        prev['own']['next']['s'] = 20                                    # ... and more ids since
        by_key = {wkey(s): s['id'] for s in prev['servers']}
        new_key = wkey(next(s for s in first['servers'] if s['id'] == 's7'))
        for twin in ('py',) + (('lua',) if LUA else ()):
            d = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, d, True)
            conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
            os.makedirs(conf)
            os.makedirs(ram)
            ov_exec.write_json(os.path.join(conf, 'model.json'), dict(prev, store={'schema': ov_import.STORE_SCHEMA, 'how': 'import', 't': 1}))
            ov_exec.write_json(os.path.join(conf, 'secrets.json'), psec)
            if twin == 'py':
                app = ov_main.App(conf, ram, out=lambda _l: None)
                app.ctx.run = lambda argv, *a, **k: (1, '', '')
                app.gl_texts = lambda: copy.deepcopy(texts)
                app.cmd_import('refresh')
            else:
                lua_import({'conf': conf, 'ram': ram, 'texts': texts, 'how': 'refresh'})
            m = ov_exec.read_json(os.path.join(conf, 'model.json'))
            sec = ov_exec.read_json(os.path.join(conf, 'secrets.json'))
            got = {wkey(s): s['id'] for s in m['servers']}
            self.assertEqual({k: v for k, v in got.items() if k != new_key}, by_key, twin)   # e94fde6c: s1 / s2 swapped servers
            self.assertEqual(got[new_key], 's20', twin)                                       # e94fde6c: s7 again
            self.assertEqual(m['own']['next']['s'], 21, twin)
            t2 = next(t for t in m['tunnels'] if 's20' in t['servers'])
            self.assertEqual(t2['active'], 's20', twin)
            self.assertEqual(sorted(k for k in sec if k.startswith('psk:')), ['psk:s20'], twin)  # the key follows its server
            self.assertEqual(sec['psk:s20'], fsec['psk:s7'], twin)


# ---------------------------------------------------------------------------------------------- Nano n85ids X1: the old copy's secrets
def rename_i(model, secrets, ren):
    """The copy with its identity ids renamed {old: new} everywhere (identities, servers, tunnels, key secrets)."""
    m, sec = copy.deepcopy(model), dict(secrets)
    for x in m['identities']:
        x['id'] = ren.get(x['id'], x['id'])
    for s in m['servers'] + m['tunnels']:
        if 'identity' in s:
            s['identity'] = ren.get(s['identity'], s['identity'])
    return m, {('key:' + ren.get(k[4:], k[4:]) if k.startswith('key:') else k): v for k, v in sec.items()}


class SecretsFit(Twin):
    def prev(self):
        p = ov_import.upgrade(base())
        p['identities'].append({'id': 'i2', 'address': ['10.7.0.2/32'], 'mtu': 1420})
        return p

    def fresh(self):
        f = Renumber.fresh(self)
        f['identities'] = [{'id': 'i1', 'address': ['10.7.0.2/32'], 'mtu': 1420}, {'id': 'i2', 'address': ['10.5.0.2/32'], 'mtu': 1420}]
        return f

    def test_fit(self):
        p = self.prev()
        self.assertEqual([self.call('ov_import.secrets_fit', p, x) for x in (None, False, 'x', {}, {'key:i1': 'K1'},
                                                                             {'key:i1': 'K1', 'key:i2': 'K2'}, {'key:i1': 'K1', 'key:i2': 7})],
                         ['unreadable', 'unreadable', 'unreadable', 'mismatch', 'mismatch', None, 'mismatch'])
        self.assertIsNone(self.call('ov_import.secrets_fit', None, None))

    def test_unreadable_secrets_match_the_accounts_by_address_and_mtu(self):
        fsec = {'key:i1': 'K2', 'key:i2': 'K1'}
        for psec in (None, {}):  # missing / damaged file; an object without the keys (a power cut between the two writes)
            m, sec = self.call('ov_import.renumber', self.fresh(), fsec, self.prev(), psec)
            self.assertEqual([x['id'] for x in m['identities']], ['i2', 'i1'], psec)   # f201c1e4: i3, i4 (every account a new id)
            self.assertEqual(sec, {'key:i2': 'K2', 'key:i1': 'K1'})
            self.assertEqual(m['servers'][3]['identity'], 'i1')                        # fresh i2 (10.5.0.2) = the old i1
        # a READABLE but different key on the same address = another account (a new id above); the one without a key by its address
        m, _sec = self.call('ov_import.renumber', self.fresh(), fsec, self.prev(), {'key:i1': 'OTHER'})
        self.assertEqual([x['id'] for x in m['identities']], ['i2', 'i3'])
        self.assertEqual(m['own']['next']['i'], 4)


class FullImportSecrets(unittest.TestCase):
    """cmd_import with the old copy's secrets.json missing / damaged / without keys / raising: the import completes, says VPN-OWN-291 with
    why, the accounts keep their ids (addresses + MTU), the servers keep theirs - both twins (the raise: a read that throws)."""

    def setUp(self):
        self.texts = copy.deepcopy(G1.TEXTS)
        first, fsec = ov_import.import_gl(self.texts, {'resolve': lambda h: None})
        self.prev, self.psec = rename_i(first, fsec, {'i1': 'i3', 'i3': 'i1'})  # the accounts in another order than GL's now
        self.prev = ov_import.upgrade(self.prev)
        self.by_addr = {tuple(x['address']): x['id'] for x in self.prev['identities']}
        self.by_key = {wkey(s): s['id'] for s in self.prev['servers']}

    def run_twins(self, secrets_text, boom=False):
        out = []
        for twin in ('py',) + (('lua',) if LUA else ()):
            d = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, d, True)
            conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
            os.makedirs(conf)
            os.makedirs(ram)
            ov_exec.write_json(os.path.join(conf, 'model.json'), dict(self.prev, store={'schema': ov_import.STORE_SCHEMA, 'how': 'import', 't': 1}))
            if secrets_text is not None:
                with open(os.path.join(conf, 'secrets.json'), 'w', encoding='utf-8') as f:
                    f.write(secrets_text)
            if twin == 'py':
                said = []
                app = ov_main.App(conf, ram, out=said.append)
                app.ctx.run = lambda argv, *a, **k: (1, '', '')
                app.gl_texts = lambda: copy.deepcopy(self.texts)
                if boom:
                    def read_json(path, orig=ov_exec.read_json):
                        if path.endswith('secrets.json'):
                            raise RuntimeError('boom')
                        return orig(path)
                    old = ov_main.ov_exec.read_json
                    ov_main.ov_exec.read_json = read_json
                    try:
                        app.cmd_import('refresh')
                    finally:
                        ov_main.ov_exec.read_json = old
                else:
                    app.cmd_import('refresh')
            else:
                said = lua_import({'conf': conf, 'ram': ram, 'texts': self.texts, 'how': 'refresh', 'boom': boom})['said']
            out.append((twin, said, ov_exec.read_json(os.path.join(conf, 'model.json'))))
        return out

    def check(self, secrets_text, why, boom=False):
        for twin, said, m in self.run_twins(secrets_text, boom):
            code = ov_main.C('OWN-IMPORT-KEYS-UNREAD')
            line = [x for x in said if x.startswith(code + ' ')]
            self.assertEqual(line, ['%s how=refresh why=%s accounts=3' % (code, why)] if why else [], twin)
            self.assertTrue(any(x.startswith(ov_main.C('OWN-STORE-SAVED') + ' how=refresh ') for x in said), (twin, said))  # the import completed
            self.assertEqual({tuple(x['address']): x['id'] for x in m['identities']}, self.by_addr, twin)  # f201c1e4: i4, i5, i6
            self.assertEqual({wkey(s): s['id'] for s in m['servers']}, self.by_key, twin)
            self.assertEqual({s['id']: s['identity'] for s in m['servers']},
                             {s['id']: s['identity'] for s in self.prev['servers']}, twin)

    def test_secrets_fit(self):
        self.check(json.dumps(self.psec), None)

    def test_missing(self):
        self.check(None, 'unreadable')

    def test_damaged(self):
        self.check('{"key:i1": "K', 'unreadable')

    def test_without_the_keys(self):
        self.check(json.dumps({k: v for k, v in self.psec.items() if not k.startswith('key:')}), 'mismatch')

    def test_a_read_that_raises(self):
        self.check(json.dumps(self.psec), 'unreadable', boom=True)


if __name__ == '__main__':
    unittest.main()
