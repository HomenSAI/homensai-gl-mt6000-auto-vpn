# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-86 (stand -83, private/ownvpn/ovtest-83/LANES-C0-ANALYSIS.ru.md; owner: «наш VPN должен уметь добавлять и убирать
каналы, в том числе полосы»): a copy the owner ever edited (own.edits) went to the additions-only merge on «Обновить из GL» / «Импорт»,
which only added servers - the lanes GL has (dst_net676, dst_net8065 on the stand) could never reach it through the page or RPC.
  MergeLanes (Twin: every pure call replayed on the Lua twin) - ov_import.merge_new / lanes_new / chan_num / compare and the edit
                                                                 operation lane_remove (the tombstone «Обновить из GL» respects)
  AppRefresh (both twins, ov_driver_lanes86.lua)              - App.cmd_import('refresh') on an edited pair-only copy, mode off and on
  Replace (both twins)                                        - «Заменить копию из GL»: rpc refused with the mode on / another revision /
                                                                 no confirmation; cmd_replace with the mode off: backup + whole import"""
import copy
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import gen_ov_cases_f6 as F  # noqa: E402
import ov_exec  # noqa: E402
import ov_import  # noqa: E402
import ov_main  # noqa: E402
from test_ov_srv import Twin  # noqa: E402
from test_ov_core import norm  # noqa: E402

LUA = shutil.which('lua5.1')
C = ov_main.C
FRESH, FSEC = ov_import.import_gl(F.STAND)  # GL now (the stand): pair c1 [wgclient2, ovpnclient3], lanes dst_net676 [wgclient1,
#                                              ovpnclient2] and dst_net8065 [ovpnclient1]


def pair_only():
    """The stand's copy: imported once with other ids, then edited (own.edits) down to the pair alone - the lane tunnels gone too; the
    owner named a server, switched another off, ordered the WireGuard servers and removed one of the lane servers (wg tombstone)."""
    m, sec = ov_import.renumber(FRESH, FSEC, None)
    m = ov_import.upgrade(m)
    for s in m['servers']:  # ids of an earlier copy: s21.. (never GL's positions)
        s['id'] = 's%d' % (20 + int(s['id'][1:]))
    for t in m['tunnels']:
        t['servers'] = ['s%d' % (20 + int(x[1:])) for x in t['servers']]
        t['other'] = ['s%d' % (20 + int(x[1:])) for x in t.get('other') or []]
        t['active'] = 's%d' % (20 + int(t['active'][1:]))
    pair = next(c for c in m['channels'] if c['role'] == 'pair')
    m['channels'] = [pair]
    m['tunnels'] = [t for t in m['tunnels'] if t['id'] in pair['members']]
    m['openvpn'] = [e for e in m['openvpn'] if e.get('id') in pair['members']]
    t = m['tunnels'][0]
    t.pop('other', None)
    m['servers'] = [s for s in m['servers'] if s['id'] in t['servers']]
    lane_srv = next(s for s in FRESH['servers'] if s['id'] == 's8')  # a server of the dst_net676 WireGuard tunnel only
    m['servers'][1]['label'] = 'Мой Берлин'
    m['servers'][2]['enabled'] = False
    m['own'].update(edits=True, rev=27, order={'wg': {'mode': 'list', 'ids': list(reversed(t['servers']))}},
                    removed=[{'key': ov_import.wg_key(lane_srv), 'proto': 'wg', 'name': lane_srv['name'], 'host': lane_srv['host'],
                              'port': lane_srv['port']}])
    m['own']['next'] = {'s': 40, 'i': 5, 'h': 60}
    sec = {k: v for k, v in sec.items() if k in ('key:i1',) or k == 'ovpn:' + m['openvpn'][0]['id']}
    return m, sec, lane_srv


def lanes(m):
    return {c['targets']['set']: c for c in m['channels'] if c['role'] == 'lane'}


def ids_of(m):
    return {s['id'] for s in m['servers']} | {h['id'] for e in ov_import.ov_entries(m) for h in ov_import.ov_hosts(e)}


class MergeLanes(Twin):
    def test_refresh_adds_both_gl_lanes_to_an_edited_copy(self):
        old, osec, lane_srv = pair_only()
        m, sec, added = self.call('ov_import.merge_new', old, osec, FRESH, FSEC)
        ln = lanes(m)
        self.assertEqual(sorted(ln), ['dst_net676', 'dst_net8065'])           # 4af3656b: only servers, never a lane
        self.assertEqual([x for x in added if x.startswith('lane:')], ['lane:dst_net676', 'lane:dst_net8065'])
        a, b = ln['dst_net676'], ln['dst_net8065']
        self.assertEqual((a['id'], a['table'], a['prio'], a['mark']), ('c2', 5202, 5212, '0x00020000'))
        self.assertEqual((b['id'], b['table'], b['prio'], b['mark']), ('c3', 5203, 5213, '0x00030000'))
        self.assertNotIn('enabled', a)                                         # switched on, like a fresh import
        self.assertEqual(a['targets'], {'set': 'dst_net676', 'list': '/etc/domain_mac_list/dst_net676'})
        # members: a NEW WireGuard tunnel of wgclient1 + new OpenVPN entries; ids above everything the copy holds
        t = next(x for x in m['tunnels'] if x['id'] == a['members'][0])
        self.assertEqual((t['id'], t['dev'], t['gl_iface'], a['active']), ('t3', 'ovw3', 'wgclient1', 't3'))
        v4 = next(e for e in m['openvpn'] if e.get('id') == a['members'][1])
        v5 = next(e for e in m['openvpn'] if e.get('id') == b['members'][0])
        self.assertEqual((v4['id'], v4['dev'], v4['gl_iface'], v4['secrets']), ('v4', 'ovo4', 'ovpnclient2', 'ovpn:v4'))
        self.assertEqual((v5['id'], v5['dev'], v5['gl_iface']), ('v5', 'ovo5', 'ovpnclient1'))
        self.assertEqual(sec['ovpn:v4'], FSEC['ovpn:v1'])
        self.assertEqual(sec['ovpn:v5'], FSEC['ovpn:v2'])
        # ids sealed: every new server / host id at or above the copy's own.next, never one of the copy's
        old_ids = ids_of(old)
        for i in ids_of(m) - old_ids:
            self.assertGreaterEqual(int(i[1:]), {'s': 40, 'h': 60}[i[0]], i)
        self.assertTrue(old_ids <= ids_of(m))
        self.assertGreaterEqual(m['own']['next']['s'], 40)
        # the server the owner removed never comes back; his name, switch and order are kept
        self.assertFalse(any(s['pub'] == lane_srv['pub'] for s in m['servers']))
        self.assertEqual(m['servers'][1]['label'], 'Мой Берлин')
        self.assertIs(m['servers'][2]['enabled'], False)
        self.assertEqual(m['own']['order']['wg']['ids'][:len(old['own']['order']['wg']['ids'])], old['own']['order']['wg']['ids'])
        self.assertIs(m['own']['edits'], True)
        self.assertEqual(m['channels'][0], old['channels'][0])                 # the pair untouched
        # again: nothing more to add (the lanes are there now)
        m2, _s2, added2 = self.call('ov_import.merge_new', m, sec, FRESH, FSEC)
        self.assertEqual([x for x in added2 if x.startswith('lane:')], [])
        self.assertEqual(m2['channels'], m['channels'])
        self.assertEqual(self.call('ov_import.compare', m, FRESH)['channels'], [])

    def test_a_lane_the_owner_removed_is_not_brought_back(self):
        old, osec, _ = pair_only()
        old['own']['removed'].append({'key': 'lane:dst_net8065', 'proto': 'lane', 'name': 'Банк', 'line': 'c5', 'n': 5})
        m, _sec, added = self.call('ov_import.merge_new', old, osec, FRESH, FSEC)
        self.assertEqual(sorted(lanes(m)), ['dst_net676'])
        self.assertEqual([x for x in added if x.startswith('lane:')], ['lane:dst_net676'])
        c = lanes(m)['dst_net676']
        self.assertEqual((c['id'], c['table'], c['prio'], c['mark']), ('c6', 5206, 5216, '0x00060000'))  # above the removed lane's 5
        self.assertEqual(len(m['openvpn']), 2)                                 # no entry for ovpnclient1
        self.assertEqual(self.call('ov_import.compare', m, FRESH)['channels'], [])  # the removed lane is no news (VPN-OWN-169)
        self.assertEqual(self.call('ov_import.compare', old, FRESH)['channels'], ['lane:dst_net676'])

    def test_lane_remove_and_restore(self):
        old, osec, _ = pair_only()
        m, sec, _a = self.call('ov_import.merge_new', old, osec, FRESH, FSEC)
        m['channels'][1]['label'] = 'Украина'
        r = self.call('ov_servers.edit', m, sec, [{'op': 'lane_remove', 'line': 'c2'}], {'mode': 'on'})
        self.assertTrue(r['ok'], r)
        self.assertEqual(r['results'], [{'i': 0, 'code': C('OWN-LANE-REMOVED'), 'id': 'c2'}])
        m2 = r['model']
        self.assertEqual([c['id'] for c in m2['channels']], ['c1', 'c3'])
        self.assertEqual([(t['id'], t['gl_iface']) for t in m2['tunnels']], [(t['id'], t['gl_iface']) for t in m['tunnels']])  # stay
        self.assertIn({'key': 'lane:dst_net676', 'proto': 'lane', 'line': 'c2', 'n': 2, 'name': 'Украина'}, m2['own']['removed'])
        m3, _s, added = self.call('ov_import.merge_new', m2, r['secrets'], FRESH, FSEC)
        self.assertEqual(sorted(lanes(m3)), ['dst_net8065'])                  # «Обновить из GL» never brings it back
        self.assertEqual([x for x in added if x.startswith('lane:')], [])
        # «Разрешить из GL» lifts the tombstone; the next refresh brings the lane back - on its own tunnels (they stayed in the copy)
        r2 = self.call('ov_servers.edit', m3, r['secrets'], [{'op': 'restore', 'key': 'lane:dst_net676'}], {'mode': 'off'})
        self.assertTrue(r2['ok'], r2)
        m4, _s, added = self.call('ov_import.merge_new', r2['model'], r2['secrets'], FRESH, FSEC)
        back = lanes(m4)['dst_net676']
        self.assertEqual(back['members'], lanes(m)['dst_net676']['members'])
        self.assertEqual(back['id'], 'c4')                                     # above c3 (c2's number left with the tombstone)
        # the pair is never removed
        r3 = self.call('ov_servers.edit', m, sec, [{'op': 'lane_remove', 'line': 'c1'}], {'mode': 'off'})
        self.assertFalse(r3['ok'])
        self.assertEqual(r3['errors'][0]['why'], 'pair')

    def test_limits_and_numbers(self):
        old, osec, _ = pair_only()
        for n in range(2, 8):  # pair + 6 lanes of the owner: room for one more channel only
            old['channels'].append({'id': 'c%d' % n, 'role': 'lane', 'table': 5200 + n, 'prio': 5210 + n, 'mark': '0x%08x' % (n << 16),
                                    'targets': {'set': 'own%d' % n, 'list': '/etc/x%d' % n}, 'members': [old['tunnels'][0]['id']],
                                    'active': old['tunnels'][0]['id']})
        m, _sec, added = self.call('ov_import.merge_new', old, osec, FRESH, FSEC)
        self.assertEqual([x for x in added if x.startswith('lane:')], ['lane:dst_net676'])
        self.assertEqual(lanes(m)['dst_net676']['id'], 'c8')
        self.assertEqual(len(m['channels']), ov_import.MAX_CHANNELS)
        self.assertEqual([self.call('ov_import.chan_num', c) for c in (
            {'id': 'c2', 'table': 5209, 'role': 'lane', 'prio': 5211, 'mark': '0x00030000'}, {'id': 'x', 'role': 'pair', 'table': 5201},
            {'id': 'c3', 'role': 'lane', 'mark': '0x000a0000'}, None, {'n': 12})], [9, 1, 10, 0, 12])


# --------------------------------------------------------------------------------------------------------------------------- the App
def lua_run(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_lanes86.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'), timeout=120)
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-1500:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


TWINS = ('py',) + (('lua',) if LUA else ())


class Box:
    """One conf / ram / root of a twin with the copy written."""

    def __init__(self, test, model, secrets, mode=None):
        d = tempfile.mkdtemp()
        test.addCleanup(shutil.rmtree, d, True)
        self.conf, self.ram, self.root = (os.path.join(d, x) for x in ('conf', 'ram', 'root'))
        for x in (self.conf, self.ram, self.root):
            os.makedirs(x)
        if model is not None:
            ov_exec.write_json(os.path.join(self.conf, 'model.json'), dict(model, store={'schema': ov_import.STORE_SCHEMA, 'how': 'import',
                                                                                         't': 1}))
            ov_exec.write_json(os.path.join(self.conf, 'secrets.json'), secrets)
        if mode is not None:
            ov_exec.write_json(os.path.join(self.conf, 'mode.json'), {'mode': mode})

    def model(self):
        return ov_exec.read_json(os.path.join(self.conf, 'model.json'))

    def run(self, twin, what, **k):
        """-> (said lines, out) on the twin: what = import (how) | replace (base) | rpc (method, text) | backup (n)."""
        if twin == 'lua':
            r = lua_run(dict(k, conf=self.conf, ram=self.ram, root=self.root, texts=F.STAND, run=what))
            out = r['out']
            return r['said'], json.loads(out) if what == 'rpc' else out
        said = []
        app = ov_main.App(self.conf, self.ram, out=said.append)
        app.root = self.root
        app.ctx.run = lambda argv, *a, **kw: (1, '', '')
        app.gl_texts = lambda: copy.deepcopy(F.STAND)
        app.ovpn_caps = lambda fresh=False: {'launch': 'mgmt'}
        if what == 'import':
            out = app.cmd_import(k['how'])
        elif what == 'replace':
            out = app.cmd_replace(k['base'])
        elif what == 'rpc':
            out = app.rpc(k['method'], k['text'])
        else:
            out = [app.copy_backup() for _ in range(k['n'])]
        return said, out


def code_lines(said, key):
    return [x for x in said if x.startswith(C(key) + ' ')]


def comparable(m, conf=None):
    """The copy without its write time; the box's own directory as <conf> (two twins write into two directories)."""
    m = copy.deepcopy(m)
    m.pop('store', None)
    return json.loads(json.dumps(m).replace(json.dumps(conf)[1:-1], '<conf>')) if conf else m


class AppRefresh(unittest.TestCase):
    def check(self, mode, applies):
        old, osec, _ = pair_only()
        got = []
        for twin in TWINS:
            box = Box(self, old, osec, mode)
            said, code = box.run(twin, 'import', how='refresh')
            m = box.model()
            ln = lanes(m)
            self.assertEqual(sorted(ln), ['dst_net676', 'dst_net8065'], twin)
            self.assertEqual(code_lines(said, 'OWN-LANE-ADDED'), [
                '%s how=refresh lane=dst_net676 line=c2 members=t3,v4 applies=%s' % (C('OWN-LANE-ADDED'), applies),
                '%s how=refresh lane=dst_net8065 line=c3 members=v5 applies=%s' % (C('OWN-LANE-ADDED'), applies)], twin)
            saved = code_lines(said, 'OWN-STORE-SAVED')
            self.assertEqual(len(saved), 1, (twin, said))
            self.assertTrue(re.search(r' how=refresh servers=\d+ added=\d+ lists=2 lanes=dst_net676,dst_net8065\Z', saved[0]), saved)
            # the lane lists: the module's own copies of GL's lists, the GL rule identity like a full import
            for name, c in ln.items():
                t = c['targets']
                self.assertEqual(t['gl_list'], '/etc/domain_mac_list/' + name, twin)
                self.assertEqual(t['list'], os.path.join(box.conf, 'lists', name + '.list'), twin)
                with open(t['list'], encoding='utf-8') as f:
                    self.assertEqual(f.read(), F.STAND['lane_lists'][t['gl_list']], twin)
                self.assertTrue(isinstance(t.get('gl_id'), str) and t['gl_id'].startswith(('676.', '8065.')), (twin, t))
            sec = ov_exec.read_json(os.path.join(box.conf, 'secrets.json'))
            self.assertEqual(sorted(k for k in sec if k.startswith('ovpn:')), ['ovpn:v3', 'ovpn:v4', 'ovpn:v5'], twin)
            self.assertIs(m['own']['edits'], True, twin)
            self.assertEqual(m['own']['rev'], 28, twin)
            got.append((twin, norm(comparable(m, box.conf)), said))
        if len(got) == 2:
            self.assertEqual(got[0][1], got[1][1])
            self.assertEqual([x for x in got[0][2] if not x.startswith(C('OWN-HOST-RESOLVED'))],
                             [x for x in got[1][2] if not x.startswith(C('OWN-HOST-RESOLVED'))])

    def test_mode_off(self):
        self.check(None, 'enable')

    def test_mode_on_only_adds_and_says_now(self):
        self.check('on', 'now')

    def test_tombstoned_lane_stays_away(self):
        old, osec, _ = pair_only()
        old['own']['removed'].append({'key': 'lane:dst_net676', 'proto': 'lane', 'name': 'dst_net676', 'line': 'c2', 'n': 2})
        for twin in TWINS:
            box = Box(self, old, osec)
            said, _code = box.run(twin, 'import', how='refresh')
            self.assertEqual(sorted(lanes(box.model())), ['dst_net8065'], twin)
            self.assertEqual(lanes(box.model())['dst_net8065']['id'], 'c3', twin)
            self.assertEqual(len(code_lines(said, 'OWN-LANE-ADDED')), 1, twin)
            self.assertEqual(code_lines(said, 'OWN-GL-DIFF'), [], (twin, said))  # nothing left to name: the removed lane is no news

    def test_own_async_lane_devices(self):
        """A settings plan on an unedited copy never waits for a lane tunnel (the added lane is built without waiting for its server)."""
        app = ov_main.App(tempfile.mkdtemp(), tempfile.mkdtemp(), out=lambda _l: None)
        self.assertEqual(app.own_async(FRESH), ['ovw1'])                       # t1 = the dst_net676 WireGuard tunnel
        m = copy.deepcopy(FRESH)
        m['own'] = {'edits': True}
        self.assertEqual(app.own_async(m), ['ovw1', 'ovw2'])


class Replace(unittest.TestCase):
    def rpc(self, box, twin, req):
        return box.run(twin, 'rpc', method='ownvpn', text=json.dumps(req))

    def test_refused_while_the_mode_runs_and_without_confirmation(self):
        old, osec, _ = pair_only()
        for mode, req, why in (('on', {'action': 'replace', 'base': 27}, 'mode'), ('restoring', {'action': 'replace', 'base': 27}, 'mode'),
                               (None, {'action': 'replace', 'base': 26}, 'revision'), (None, {'action': 'replace'}, 'form'),
                               (None, {'action': 'replace', 'base': True}, 'form')):
            for twin in TWINS:
                box = Box(self, old, osec, mode)
                said, ans = self.rpc(box, twin, req)
                self.assertEqual((ans['done'], ans['code'], ans['why']), (False, C('OWN-REPLACE-REFUSED'), why), (twin, mode, req, ans))
                self.assertEqual(ans['rev'], 27, twin)
                self.assertFalse(os.path.exists(os.path.join(box.root, 'spawned.json')), twin)
                self.assertEqual(comparable(box.model()), comparable(dict(old)), twin)
                self.assertFalse(os.path.exists(os.path.join(box.conf, 'backup')), twin)
                # the background command checks again under the lock (the mode may have started meanwhile)
                if mode == 'on':
                    said, code = box.run(twin, 'replace', base='27')
                    self.assertEqual(code, C('OWN-REPLACE-REFUSED'), twin)
                    self.assertEqual(comparable(box.model()), comparable(dict(old)), twin)
                    self.assertEqual(ov_exec.read_json(os.path.join(box.ram, 'refresh.json'))['code'], C('OWN-REPLACE-REFUSED'), twin)

    def test_mode_off_starts_in_the_background(self):
        old, osec, _ = pair_only()
        for twin in TWINS:
            box = Box(self, old, osec, 'off')
            _said, ans = self.rpc(box, twin, {'action': 'replace', 'base': 27})
            self.assertEqual((ans['done'], ans['code'], ans['why']), (True, C('OWN-REFRESH-STARTED'), None), (twin, ans))
            argv = ov_exec.read_json(os.path.join(box.root, 'spawned.json'))
            self.assertEqual(argv[-2:], ['replace', '27'], twin)
            self.assertEqual(argv[-6:-2], ['--conf', box.conf, '--ram', box.ram], twin)

    def test_replace_keeps_a_backup_and_imports_the_whole_gl(self):
        old, osec, _ = pair_only()
        got = []
        for twin in TWINS:
            box = Box(self, old, osec)
            with open(os.path.join(box.conf, 'model.json'), 'rb') as f:
                before = f.read()
            said, code = box.run(twin, 'replace', base='27')
            self.assertEqual(code, C('OWN-PLAN-READY'), (twin, said))
            self.assertEqual(ov_exec.read_json(os.path.join(box.ram, 'refresh.json'))['code'], C('OWN-PLAN-READY'), twin)
            d = os.path.join(box.conf, 'backup')
            names = sorted(os.listdir(d))
            self.assertEqual(len(names), 2, names)
            self.assertTrue(re.match(r'model-\d{8}-\d{6}\.json\Z', names[0]) and names[1] == 'secrets' + names[0][5:], names)
            with open(os.path.join(d, names[0]), 'rb') as f:
                self.assertEqual(f.read(), before, twin)
            self.assertEqual(ov_exec.read_json(os.path.join(d, names[1])), osec, twin)
            if os.name == 'posix':
                for n in names:
                    self.assertEqual(stat.S_IMODE(os.stat(os.path.join(d, n)).st_mode), 0o600, (twin, n))
            bk = code_lines(said, 'OWN-COPY-BACKUP')
            self.assertEqual(len(bk), 1, (twin, said))
            self.assertTrue(re.search(r' file=\S*backup.%s rev=27 edits=true\Z' % re.escape(names[0]), bk[0]), (twin, bk))
            self.assertEqual(len(code_lines(said, 'OWN-STORE-SAVED')), 1, twin)
            self.assertIn(' how=replace ', code_lines(said, 'OWN-STORE-SAVED')[0], twin)
            m = box.model()
            self.assertEqual(sorted(lanes(m)), ['dst_net676', 'dst_net8065'], twin)
            self.assertNotIn('edits', m['own'], twin)                          # the owner's edits are dropped (that is the point)
            self.assertNotIn('removed', m['own'], twin)
            self.assertNotIn('label', json.dumps(m['servers']), twin)
            self.assertEqual(m['own']['rev'], 28, twin)
            self.assertEqual(m['store']['how'], 'replace', twin)
            # the same records keep their ids (renumber): the pair's servers are the copy's s21.. again; new ones above own.next
            olds = {s['pub']: s['id'] for s in old['servers']}
            for s in m['servers']:
                if s['pub'] in olds:
                    self.assertEqual(s['id'], olds[s['pub']], twin)
                else:
                    self.assertGreaterEqual(int(s['id'][1:]), 40, (twin, s['id']))
            got.append(norm(comparable(m, box.conf)))
        if len(got) == 2:
            self.assertEqual(got[0], got[1])

    def test_backups_keep_the_three_newest(self):
        old, osec, _ = pair_only()
        for twin in TWINS:
            box = Box(self, old, osec)
            _said, paths = box.run(twin, 'backup', n=5)
            self.assertEqual(len(set(paths)), 5, (twin, paths))
            names = sorted(os.listdir(os.path.join(box.conf, 'backup')))
            self.assertEqual([n for n in names if n.startswith('model-')], sorted(os.path.basename(p) for p in paths[2:]), (twin, names))
            self.assertEqual(len(names), 6, twin)
        box = Box(self, None, None)
        self.assertEqual(box.run('py', 'backup', n=1)[1], [None])               # no copy: nothing to keep


if __name__ == '__main__':
    unittest.main()
