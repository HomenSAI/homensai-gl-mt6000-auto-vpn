# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""-81: the owner's address list of one lane (RPC ownvpn lane_get / lane_put), both twins: strict check, limits, repeats, revision, never over
an unreadable file, GL's file untouched, «Обновить из GL» keeps the list, the lane runs with it."""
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
sys.path.insert(0, str(PKG / 'py'))
import ov_codes  # noqa: E402
import ov_lanes  # noqa: E402
import ov_main  # noqa: E402

LUA = shutil.which('lua5.1')
C = ov_codes.code
SET = 'dst_net7'
TEXTS = ['', 'youtube.com\nYouTube.com.\n*.youtube.com\n', 'a.com, b.com;comment x\n# all\n203.0.113.7/24 203.0.113.0/24\r\n8.8.8.8\n8.8.8.8/32',
         '10.0.0.1\n192.168.8.0/24\n172.16.0.0/12\n224.0.0.1\n127.0.0.1\n100.64.1.1', '0.0.0.0/0\n8.0.0.0/7\n8.0.0.0/8\n1.2.3.4/33\n1.2.3.04\n1.2.3.256\n1.2.3',
         'localhost\n-a.com\na-.com\nhttps://youtube.com/x\na_b.com\n$(reboot).com\n<b>x</b>.com\nb.com|nft\nпример.рф\nK.com\nxn--e1afmkfd.xn--p1ai',
         '\n'.join('d%d.example' % i for i in range(515)), '\n'.join('9.%d.%d.1' % (i // 250, i % 250) for i in range(2050)),
         'x' * 64 + '.com', '.'.join(['abcdefgh'] * 29) + '.com', 'a..com', 'a.com\x0bb.com\x0cc.com', '1.1.1.1/', '/8', '255.255.255.255']


def lua_check(texts):
    src = ("local json=require('cjson');package.path=arg[1]..'/?.lua;'..package.path;local L=require('ov_lanes');local o={};"
           "for i,t in ipairs(json.decode(io.read('*a'))) do local r=L.check_list(t);"
           "o[i]={r,L.list_rev('own',r.items)} end;print(json.encode(o))")
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, 'x.lua')
        with open(p, 'w') as f:
            f.write(src)
        r = subprocess.run([LUA, p, str(PKG / 'lua')], input=json.dumps(texts), capture_output=True, text=True, encoding='utf-8')
    if r.returncode:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout)


def norm(v):
    return [] if v == {} else v


class Pure(unittest.TestCase):
    def test_check_list(self):
        c = ov_lanes.check_list
        self.assertEqual(c(TEXTS[1]), {'items': ['youtube.com'], 'domains': 1, 'nets': 0, 'dup': 2, 'bad': [], 'bad_n': 0})
        self.assertEqual((c(TEXTS[2])['items'], c(TEXTS[2])['dup']), (['a.com', 'b.com', '203.0.113.0/24', '8.8.8.8'], 2))
        self.assertEqual([w for _i, w in c(TEXTS[3])['bad']], ['local'] * 6)
        self.assertEqual([w for _i, w in c(TEXTS[4])['bad']], ['broad', 'broad', 'form', 'form', 'form', 'form'])
        self.assertEqual(c(TEXTS[5])['items'], ['xn--e1afmkfd.xn--p1ai'])
        self.assertEqual((c(TEXTS[6])['domains'], c(TEXTS[6])['bad_n'], c(TEXTS[6])['bad'][0]), (512, 3, [513, 'limit']))
        self.assertEqual((c(TEXTS[7])['nets'], c(TEXTS[7])['bad_n']), (2048, 2))
        for t in TEXTS:  # what is accepted is what the lane takes
            r = c(t)
            self.assertEqual(ov_lanes.parse_list('\n'.join(r['items']))['refused_n'], 0)
            self.assertEqual(c('\n'.join(r['items']))['items'], r['items'])
            self.assertLessEqual(len(r['bad']), 20)

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_parity(self):
        for t, (r, rev) in zip(TEXTS, lua_check(TEXTS)):
            p = ov_lanes.check_list(t)
            r['items'], r['bad'] = norm(r['items']), norm(r['bad'])
            self.assertEqual(r, p, t[:40])
            self.assertEqual(rev, ov_lanes.list_rev('own', p['items']))

    def test_codes(self):
        self.assertEqual(C('OWN-LANE-LIST-REFUSED'), 'VPN-OWN-189')


class Lab:
    def __init__(self, d, gl='a.example\nb.example\n'):
        self.conf, self.ram = os.path.join(d, 'c'), os.path.join(d, 'r')
        os.makedirs(os.path.join(self.conf, 'lists'))
        os.makedirs(self.ram)
        self.gl = os.path.join(d, 'gl.list')
        self.copy = os.path.join(self.conf, 'lists', SET + '.list')
        self.own = os.path.join(self.conf, 'lists', SET + '.own')
        if gl is not None:
            self.write(self.gl, gl)
        self.write(self.copy, 'copy.example\n')
        self.model = {'channels': [{'id': 'c1', 'role': 'pair', 'targets': None, 'members': ['t1'], 'active': 't1'},
                                   {'id': 'c2', 'role': 'lane', 'targets': {'set': SET, 'list': self.copy, 'gl_list': self.gl},
                                    'members': ['t1'], 'active': 't1'}], 'tunnels': [], 'servers': []}
        self.write(os.path.join(self.conf, 'model.json'), json.dumps(self.model))

    @staticmethod
    def write(p, t, mode='w'):
        with open(p, mode, **({} if 'b' in mode else {'encoding': 'utf-8', 'newline': '\n'})) as f:
            f.write(t)

    @staticmethod
    def read(p):
        with open(p, 'rb') as f:
            return f.read().decode('utf-8')

    def py(self, req):
        app = ov_main.App(self.conf, self.ram, out=lambda *_: None)
        return json.loads(json.dumps(app.rpc('ownvpn', json.dumps(req))))

    def lua(self, req):
        r = subprocess.run([LUA, str(PKG / 'lua' / 'ov_main.lua'), '--conf', self.conf, '--ram', self.ram, 'rpc', 'ownvpn'],
                           input=json.dumps(req), capture_output=True, text=True, encoding='utf-8')
        if r.returncode:
            raise AssertionError(r.stderr)
        a = json.loads(r.stdout)
        for k in ('items', 'gl_items', 'prev_items'):  # cjson: an empty list is {}
            if a.get('lane'):
                a['lane'][k] = norm(a['lane'][k])
        return a


class Mixin:
    twin = None

    def lab(self, **k):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        return Lab(d, **k)

    def rpc(self, lab, action, rev=None, text=None):
        req = {'action': action, 'version': 0}
        if rev is not None:
            req['rev'] = rev
        if text is not None:
            req['list'] = text
        return getattr(lab, self.twin)(req)

    def get(self, lab):
        r = self.rpc(lab, 'lane_get:' + SET)
        self.assertTrue(r['done'])
        return r['lane']

    def domains(self, lab):
        if self.twin == 'py':
            x = ov_main.App(lab.conf, lab.ram, out=lambda *_: None).lanes_read(lab.model)[SET]
            return sorted(x['domains']), x['error']
        r = subprocess.run([LUA, str(HERE / 'ov_driver_indep.lua'), str(PKG / 'lua'), '-'], capture_output=True, text=True, encoding='utf-8',
                           input=json.dumps({'conf': lab.conf, 'ram': lab.ram, 'root': '', 'uci': {}, 'op': 'lanes', 'model': lab.model}),
                           env=dict(os.environ, OV_MAIN_LIB='1'))
        x = json.loads(r.stdout)[SET]
        return sorted(norm(x['domains'])), x['error']

    def test_save_and_run(self):
        lab = self.lab()
        v = self.get(lab)
        self.assertEqual((v['source'], v['items'], v['gl_items']), ('gl', ['a.example', 'b.example'], ['a.example', 'b.example']))
        self.assertEqual(lab.read(lab.copy), 'copy.example\n')  # reading changes nothing
        r = self.rpc(lab, 'lane_put:' + SET, v['rev'], 'YouTube.com\nyoutube.com\n203.0.113.9/24')
        self.assertEqual((r['done'], r['code'], r['dup'], r['why']), (True, C('OWN-STORE-SAVED'), 1, None))
        self.assertEqual((r['lane']['source'], r['lane']['items']), ('own', ['youtube.com', '203.0.113.0/24']))
        self.assertEqual(lab.read(lab.own), '# lane-id: -\nyoutube.com\n203.0.113.0/24\n')
        self.assertFalse(os.path.exists(lab.own + '.pending'))
        self.assertEqual(lab.read(lab.gl), 'a.example\nb.example\n')  # GL's file untouched
        self.assertEqual(self.domains(lab), (['youtube.com'], None))
        self.assertEqual(lab.read(lab.copy), 'a.example\nb.example\n')  # the copy of GL's list is kept current as before
        self.assertEqual(self.get(lab)['gl_items'], ['a.example', 'b.example'])
        lab.write(lab.gl, 'c.example\n')  # GL edits do not touch the owner's list
        self.assertEqual(self.domains(lab)[0], ['youtube.com'])
        ev = lab.read(os.path.join(lab.ram, 'events.log'))
        self.assertIn('how=edit', ev)
        self.assertNotIn('youtube', ev)  # no addresses in the log

    def test_revision_and_repeat(self):
        lab = self.lab()
        v = self.get(lab)
        self.assertTrue(self.rpc(lab, 'lane_put:' + SET, v['rev'], 'one.example')['done'])
        r = self.rpc(lab, 'lane_put:' + SET, v['rev'], 'two.example')  # another tab with the old revision
        self.assertEqual((r['done'], r['code'], r['why'], r['lane']['items']), (False, C('OWN-LANE-LIST-REFUSED'), 'revision', ['one.example']))
        self.assertTrue(self.rpc(lab, 'lane_put:' + SET, v['rev'], 'one.example')['done'])  # the same request again (lost answer)
        for rev in (None, '', 5):
            self.assertEqual(self.rpc(lab, 'lane_put:' + SET, rev, 'two.example')['why'], 'revision')
        self.assertTrue(self.rpc(lab, 'lane_put:' + SET, r['lane']['rev'], 'two.example')['done'])
        lab = self.lab()  # GL's list changed between the read and the save
        v = self.get(lab)
        lab.write(lab.gl, 'z.example\n')
        self.assertEqual(self.rpc(lab, 'lane_put:' + SET, v['rev'], 'two.example')['why'], 'revision')
        self.assertFalse(os.path.exists(lab.own))

    def test_refused_whole(self):
        lab = self.lab()
        rev = self.get(lab)['rev']
        for text, why in (('ok.example\n10.0.0.1', 'form'), ('', 'empty'), ('# only\n', 'empty'), (None, 'size'), (7, 'size'),
                          ('#' + 'x' * 48000, 'size'), (TEXTS[6], 'form'), ('a.com\n$(x)', 'form')):
            r = self.rpc(lab, 'lane_put:' + SET, rev, text)
            self.assertEqual((r['done'], r['code'], r['why']), (False, C('OWN-LANE-LIST-REFUSED'), why), repr(text)[:30])
            self.assertFalse(os.path.exists(lab.own))
        self.assertEqual(self.rpc(lab, 'lane_put:' + SET, rev, 'ok.example\n10.0.0.1')['bad'], [[2, 'local']])
        for name in ('', 'nope', '../x', 'dst_net7/..', 'dst_net7\n', 'x' * 32):
            r = self.rpc(lab, 'lane_put:' + name, rev, 'ok.example')
            self.assertEqual((r['done'], r['why'], r['lane']), (False, 'lane', None), repr(name))
            self.assertEqual(self.rpc(lab, 'lane_get:' + name)['why'], 'lane', repr(name))
        self.assertEqual(sorted(os.listdir(os.path.join(lab.conf, 'lists'))), [SET + '.list'])

    def test_unreadable_never_overwritten(self):
        for data in (b'\xff\xfe', b'', b'garbage\n', b'a' * 48201):
            lab = self.lab()
            lab.write(lab.own, data, 'wb')
            v = self.get(lab)
            self.assertEqual((v['source'], v['items']), ('bad', ['a.example', 'b.example']))  # the lane goes on with GL's list
            self.assertEqual(self.domains(lab), (['a.example', 'b.example'], 'own-unreadable'))
            r = self.rpc(lab, 'lane_put:' + SET, v['rev'], 'ok.example')
            self.assertEqual((r['done'], r['why']), (False, 'unreadable'))
            with open(lab.own, 'rb') as f:
                self.assertEqual(f.read(), data)
        lab = self.lab()
        os.mkdir(lab.own)  # not a file at all
        self.assertEqual(self.get(lab)['source'], 'bad')

    def test_write_failure(self):
        lab = self.lab()
        v = self.get(lab)
        os.mkdir(lab.own + '.pending')
        r = self.rpc(lab, 'lane_put:' + SET, v['rev'], 'ok.example')
        self.assertEqual((r['done'], r['why'], r['lane']['source']), (False, 'write', 'gl'))
        self.assertFalse(os.path.exists(lab.own))

    def test_busy(self):
        lab = self.lab()
        rev = self.get(lab)['rev']
        if self.twin == 'py':
            b = ov_main.App(lab.conf, lab.ram, out=lambda *_: None)
            b.lock = lambda wait=0: False
            r = b.rpc('ownvpn', json.dumps({'action': 'lane_put:' + SET, 'rev': rev, 'list': 'ok.example'}))
        else:
            app = ov_main.App(lab.conf, lab.ram, out=lambda *_: None)
            self.assertTrue(app.lock(1))
            try:
                r = self.rpc(lab, 'lane_put:' + SET, rev, 'ok.example')
            finally:
                app.unlock()
        self.assertEqual((r['done'], r['code'], r['why']), (False, C('OWN-GATE-BUSY'), 'busy'))
        self.assertFalse(os.path.exists(lab.own))

    def bind(self, lab, gid):
        if gid is None:
            lab.model['channels'][1]['targets'].pop('gl_id', None)
        else:
            lab.model['channels'][1]['targets']['gl_id'] = gid
        lab.write(os.path.join(lab.conf, 'model.json'), json.dumps(lab.model))

    def test_bound_to_the_rule(self):
        lab = self.lab()
        self.bind(lab, '7.wireguard.aa')
        self.assertTrue(self.rpc(lab, 'lane_put:' + SET, self.get(lab)['rev'], 'mine.example')['done'])
        self.assertEqual(lab.read(lab.own), '# lane-id: 7.wireguard.aa\nmine.example\n')
        self.assertEqual(self.domains(lab), (['mine.example'], None))
        self.bind(lab, None)  # an older model: the lane it was saved for
        self.assertEqual(self.domains(lab)[0], ['mine.example'])
        for other in ('7.wireguard.bb', '7.openvpn.aa', '8.wireguard.aa'):
            self.bind(lab, other)
            v = self.get(lab)
            self.assertEqual((v['source'], v['items'], v['prev_items']), ('foreign', ['a.example', 'b.example'], ['mine.example']))
            self.assertEqual(self.domains(lab), (['a.example', 'b.example'], None))  # GL is followed
            self.assertEqual(lab.read(lab.own), '# lane-id: 7.wireguard.aa\nmine.example\n')  # kept
        r = self.rpc(lab, 'lane_put:' + SET, v['rev'], 'new.example')  # saved for this rule: the other list stays recoverable
        self.assertEqual((r['done'], r['lane']['source'], r['lane']['prev_items']), (True, 'own', ['mine.example']))
        self.assertEqual(lab.read(lab.own + '.prev'), '# lane-id: 7.wireguard.aa\nmine.example\n')
        lab.write(lab.own, 'handmade.example\n')  # no identity line: never applied
        self.assertEqual(self.get(lab)['source'], 'foreign')

    def test_unknown_id_bound_on_first_known(self):
        """a12-81 review: a list saved while the lane's GL rule was not known ('-') keeps belonging to the lane once its id is known
        (bound then: the header is rewritten, not in a status read); a list bound to a real id stays 'foreign' for another one."""
        lab = self.lab()
        self.bind(lab, None)
        self.assertTrue(self.rpc(lab, 'lane_put:' + SET, self.get(lab)['rev'], 'mine.example')['done'])
        self.assertEqual(lab.read(lab.own), '# lane-id: -\nmine.example\n')
        self.bind(lab, '7.wireguard.aa')  # a later import learned the rule
        v = self.get(lab)
        self.assertEqual((v['source'], v['items']), ('own', ['mine.example']))
        self.assertEqual(lab.read(lab.own), '# lane-id: -\nmine.example\n')  # a status read writes nothing
        self.assertEqual(self.domains(lab), (['mine.example'], None))
        self.assertEqual(lab.read(lab.own), '# lane-id: 7.wireguard.aa\nmine.example\n')  # bound now
        self.assertFalse(os.path.exists(lab.own + '.pending'))
        self.bind(lab, '7.wireguard.bb')  # another rule later: protected as before
        self.assertEqual(self.get(lab)['source'], 'foreign')
        self.assertEqual(self.domains(lab), (['a.example', 'b.example'], None))
        self.assertEqual(lab.read(lab.own), '# lane-id: 7.wireguard.aa\nmine.example\n')

    def test_return_to_gl(self):
        lab = self.lab()
        self.assertTrue(self.rpc(lab, 'lane_put:' + SET, self.get(lab)['rev'], 'mine.example')['done'])
        before = lab.read(lab.own)
        r = self.rpc(lab, 'lane_gl:' + SET, 'own:old')
        self.assertEqual((r['done'], r['code'], r['why']), (False, C('OWN-LANE-LIST-REFUSED'), 'revision'))
        self.assertEqual(lab.read(lab.own), before)
        rev = self.get(lab)['rev']
        r = self.rpc(lab, 'lane_gl:' + SET, rev)
        self.assertEqual((r['done'], r['code'], r['lane']['source'], r['lane']['prev_items']), (True, C('OWN-STORE-SAVED'), 'gl', ['mine.example']))
        self.assertFalse(os.path.exists(lab.own))
        self.assertEqual(lab.read(lab.own + '.prev'), before)
        self.assertEqual(self.domains(lab)[0], ['a.example', 'b.example'])
        self.assertTrue(self.rpc(lab, 'lane_gl:' + SET, rev)['done'])  # again: nothing to do
        self.assertEqual(self.rpc(lab, 'lane_gl:nope', rev)['why'], 'lane')
        lab.write(lab.own, b'\xff', 'wb')  # an unreadable own list is put away as it is
        self.assertTrue(self.rpc(lab, 'lane_gl:' + SET, self.get(lab)['rev'])['done'])
        with open(lab.own + '.prev', 'rb') as f:
            self.assertEqual(f.read(), b'\xff')
        lab = self.lab(gl=None)  # no GL list and no copy: the lane would have no targets
        self.assertTrue(self.rpc(lab, 'lane_put:' + SET, self.get(lab)['rev'], 'mine.example')['done'])
        os.remove(lab.copy)
        self.assertEqual(self.rpc(lab, 'lane_gl:' + SET, self.get(lab)['rev'])['why'], 'nogl')
        self.assertTrue(os.path.exists(lab.own))

    def test_foreign_said_once(self):
        if self.twin != 'py':
            return
        lab = self.lab()
        lab.write(lab.own, 'handmade.example\n')
        lines = []
        app = ov_main.App(lab.conf, lab.ram, out=lines.append)
        app.ctx.run = lambda *a, **k: (0, '', '')
        app.lanes_sync(lab.model)
        app.lanes_sync(lab.model)
        self.assertEqual(len([x for x in lines if C('OWN-LANE-LIST-FOREIGN') in x]), 1)

    def test_gl_gone(self):
        lab = self.lab(gl=None)
        v = self.get(lab)
        self.assertEqual((v['source'], v['items']), ('copy', ['copy.example']))
        self.assertTrue(self.rpc(lab, 'lane_put:' + SET, v['rev'], 'ok.example')['done'])
        self.assertEqual(self.domains(lab)[0], ['ok.example'])


class Py(Mixin, unittest.TestCase):
    twin = 'py'


@unittest.skipUnless(LUA, 'lua5.1 not installed')
class Lua(Mixin, unittest.TestCase):
    twin = 'lua'

    def test_revisions_equal(self):
        lab = self.lab()
        self.assertEqual(lab.py({'action': 'lane_get:' + SET}), lab.lua({'action': 'lane_get:' + SET}))
        v = lab.lua({'action': 'lane_get:' + SET})['lane']
        self.assertTrue(lab.py({'action': 'lane_put:' + SET, 'rev': v['rev'], 'list': 'ok.example\n9.9.9.9'})['done'])
        self.assertEqual(lab.py({'action': 'lane_get:' + SET}), lab.lua({'action': 'lane_get:' + SET}))


class RefreshKeeps(unittest.TestCase):
    """«Обновить из GL» (cmd_import refresh, mode off) rewrites <set>.list and says own_lists; <set>.own stays byte for byte."""

    def test_refresh(self):
        import test_ov_indep as T
        for twin in ['py'] + (['lua'] if LUA else []):
            with tempfile.TemporaryDirectory() as d:
                conf, ram, root = (os.path.join(d, x) for x in ('c', 'r', 'root'))
                for x in (conf, ram, root):
                    os.makedirs(x)
                T.write_root(root, T.G.MORE)
                uci = T.uci_of(T.G.MORE)
                lines = []

                def step():
                    if twin == 'lua':
                        r = subprocess.run([LUA, str(HERE / 'ov_driver_indep.lua'), str(PKG / 'lua'), '-'], capture_output=True, text=True,
                                           encoding='utf-8', input=json.dumps({'conf': conf, 'ram': ram, 'root': root, 'uci': uci, 'op': 'refresh'}),
                                           env=dict(os.environ, OV_MAIN_LIB='1'))
                        if r.returncode:
                            raise AssertionError(r.stderr)
                        lines.extend(json.loads(r.stdout)['said'])
                        return
                    app = ov_main.App(conf, ram, out=lines.append)
                    app.root = root
                    app.ctx.run = lambda args, *a, **k: ((0, uci[args[3]], '') if args[:3] == ['uci', '-q', 'show'] and args[3] in uci
                                                         else (1, '', ''))
                    app.cmd_import('refresh')
                step()
                self.assertFalse([x for x in lines if 'own_lists' in x])
                with open(os.path.join(conf, 'model.json')) as f:
                    sets = [c['targets']['set'] for c in json.load(f)['channels'] if c['role'] == 'lane']
                own = os.path.join(conf, 'lists', sets[0] + '.own')
                copy = os.path.join(conf, 'lists', sets[0] + '.list')
                fresh = Lab.read(copy)
                with open(os.path.join(conf, 'model.json')) as f:
                    gid = next(c['targets']['gl_id'] for c in json.load(f)['channels'] if c['role'] == 'lane')
                self.assertRegex(gid, r'^[0-9]+\.(wireguard|openvpn)\.[0-9a-f]{12}$')
                mine = '# lane-id: ' + gid + '\nmine.example\n'
                Lab.write(own, mine)
                Lab.write(os.path.join(conf, 'lists', 'dst_net1.own'), mine)  # a list whose lane is gone
                Lab.write(copy, 'stale.example\n')
                del lines[:]
                step()
                self.assertTrue([x for x in lines if 'own_lists=' + sets[0] in x], lines)
                self.assertEqual(Lab.read(own), mine)
                self.assertEqual([x for x in lines if C('OWN-LANE-LIST-FOREIGN') in x and 'lane=dst_net1 ' in x and 'no-lane' in x].__len__(), 1, lines)
                self.assertEqual(Lab.read(copy), fresh)  # the copy of GL's list is refreshed, the owner's list is not
                # the same set number, another rule (renamed): not applied, said, the file is kept
                uci['route_policy'] = uci['route_policy'].replace("name='", "name='X")
                del lines[:]
                step()
                self.assertTrue([x for x in lines if C('OWN-LANE-LIST-FOREIGN') in x and 'lane=' + sets[0] + ' ' in x], lines)
                self.assertFalse([x for x in lines if 'own_lists' in x])
                self.assertEqual(Lab.read(own), mine)


if __name__ == '__main__':
    unittest.main()
