# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-103 flash (owner 29.11 00:45: «контроль записи переходов на флеш для гарантии после обрыва»): the one durable write
helper (ov_exec.write_bytes / replace_durable / remove_durable / pending_sweep), the transition journal on flash (ov_tlog, <conf>/
trans-log.json) and its use by the App (tlog_begin / tlog_end / tlog_switch / tlog_boot, cmd_boot, the status). Audit and design:
private/fix-a1270/FLASH-DURABILITY-103.ru.md.
  FL-1  crash simulation of the durable write (a REAL process killed with exit 9): killed right before the rename -> the old complete file,
        a temporary file left; killed in the middle of the write -> the old complete file; never a torn / empty one; the boot sweep removes
        the leftovers older than PENDING_AGE (never a young one, never another file); both twins
  FL-2  the cost: a synced write = 2 fsyncs (file + directory), a RAM write = 0; a durable rename / removal = 1 directory fsync; the Lua
        twin without nixio = 2 `sync` calls per synced write and none for a RAM write (with nixio: 0 global syncs)
  FL-3  shared unit cases of ov_tlog (begin / finish / drop / stale / switch / interrupted / capped / view / merge / clean, the KEEP bound,
        damaged files): the Lua twin answers alike
  FL-4  the boot reading an interrupted transition of every kind (enable, return-gl, hold, switch, server) under every mode (on, off,
        enabling, restoring, unknown): the open record becomes done with i=1, r=VPN-OWN-380 and the boot's action, before the boot's own
        steps; a cut write's leftover is swept (VPN-OWN-381); both twins alike
  FL-5  the flash writes per transition: 2 (begin + end), a repeated start of a mode transition 0, the wear cap of channel transitions
        (HOUR_CAP writes an hour; an end of a written begin is always written), the status merge shows «power-cut»; both twins alike
  FL-6  the order: the open record is on flash BEFORE the mode file says 'enabling' / 'restoring' (both twins, by the source)
Python is the reference; the Lua twin must answer alike."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
LIBPY = (PKG / 'py').resolve()
sys.path.insert(0, str(LIBPY))
import ov_codes  # noqa: E402
import ov_exec  # noqa: E402
import ov_main  # noqa: E402
import ov_tlog as TL  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')
B1, B2 = 'boot-one', 'boot-two'
W0 = 1800000000
CUT = C('OWN-TRANS-POWERCUT')
DONE = C('OWN-ENABLED')


def _norm(x):
    """the twins' JSON alike: an empty list / object = {} (lua-cjson cannot tell them), a null value = no key"""
    if isinstance(x, dict):
        return {k: _norm(v) for k, v in x.items() if v is not None}
    if isinstance(x, list):
        return [_norm(v) for v in x] if x else {}
    return x


def lua(case, rc_ok=(0,)):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_flash103.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True,
                       text=True, encoding='utf-8', timeout=300, env=dict(os.environ, OV_MAIN_LIB='1'))
    if r.returncode not in rc_ok:
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-2000:]))
    if r.returncode != 0:
        return r.returncode
    return json.loads(r.stdout.strip().splitlines()[-1])


def unit_py(cases):
    out = []
    for c in cases:
        lg = TL.clean(c.get('lg') or TL.new())
        ans = []
        for s in c['steps']:
            op = s['op']
            if op == 'clean':
                lg = TL.clean(s.get('x'))
                r = True
            elif op == 'begin':
                r = TL.begin(lg, s.get('key'), s.get('kind'), s.get('boot'), s.get('up'), s.get('wall'), s.get('ids'))
            elif op == 'finish':
                r = TL.finish(lg, s.get('key'), s.get('code'), s.get('up'), s.get('wall'), s.get('ids'), s.get('boot'))
            elif op == 'drop':
                r = TL.drop(lg, s.get('key'))
            elif op == 'stale':
                r = TL.stale(lg, s.get('boot'))
            elif op == 'switch':
                r = TL.switch(lg, s.get('before'), s.get('after'), s.get('recs'), s.get('boot'), s.get('up'), s.get('wall'), s.get('code'),
                              s.get('may', True))
            elif op == 'interrupted':
                r = TL.interrupted(lg, s.get('boot'), s.get('action'), s.get('code'))
            elif op == 'capped':
                r = TL.capped(s.get('writes'), s.get('now'), s.get('kind'))
            elif op == 'view':
                r = TL.view(lg, s.get('boot'), s.get('n', TL.SHOW))
            elif op == 'merge':
                r = TL.merge(s.get('rows'), lg, s.get('boot'))
            ans.append([r, json.loads(json.dumps(lg))])
        out.append(ans)
    return out


def _cases():
    sw = {'p': {'t0': 100.5, 'from': 't1', 'fs': 's1', 'fp': 'wg'}}
    rec = {'channel': 'p', 'to': 'v1', 'to_server': 'h2', 'to_proto': 'ovpn', 'kind': 'protocol-change'}
    many = []
    for i in range(60):
        many.append({'op': 'begin', 'key': 'server:t%d' % i, 'kind': 'server', 'boot': B1, 'up': i * 10, 'wall': W0 + i})
        many.append({'op': 'finish', 'key': 'server:t%d' % i, 'code': DONE, 'up': i * 10 + 3.7, 'wall': W0 + i, 'boot': B1})
    rows = {'kinds': [{'kind': 'server-change', 'n': 3, 'avg_ds': 20, 'max_ds': 40, 'last_ds': 10, 'last_wall': W0 + 30}],
            'recent': [{'k': 'server-change', 'ds': 10, 'w': W0 + 30}, {'k': 'server-change', 'ds': 40, 'w': W0 + 20},
                       {'k': 'server-change', 'ds': 10}], 'total': 3}
    return [
        {'steps': [{'op': 'begin', 'key': 'enable', 'kind': 'enable', 'boot': B1, 'up': 10.25, 'wall': W0},
                   {'op': 'begin', 'key': 'enable', 'kind': 'enable', 'boot': B1, 'up': 12, 'wall': W0 + 2},  # a repeat keeps the first
                   {'op': 'finish', 'key': 'enable', 'code': DONE, 'up': 15.0, 'wall': W0 + 5, 'boot': B2},  # another boot: never here
                   {'op': 'finish', 'key': 'enable', 'code': DONE, 'up': 15.0, 'wall': W0 + 5, 'boot': B1},
                   {'op': 'finish', 'key': 'enable', 'code': DONE, 'up': 16.0, 'wall': None, 'boot': B1},  # nothing open
                   {'op': 'view', 'boot': B1}]},
        {'steps': [{'op': 'begin', 'key': 'sw:p', 'kind': 'switch', 'boot': B1, 'up': 5, 'wall': None, 'ids': {'ch': 'p', 'f': 't1'}},
                   {'op': 'begin', 'key': 'sw:p', 'kind': 'switch', 'boot': B1, 'up': 9, 'wall': None, 'ids': {'ch': 'p', 'f': 't2'}},
                   {'op': 'begin', 'key': 'bad key with space/x', 'kind': 'hold', 'boot': B1, 'up': 1, 'wall': None},
                   {'op': 'begin', 'key': 'x', 'kind': 'bogus', 'boot': B1, 'up': 1, 'wall': None},
                   {'op': 'begin', 'key': 'y', 'kind': 'hold', 'boot': '', 'up': 1, 'wall': None},
                   {'op': 'begin', 'key': 'z', 'kind': 'hold', 'boot': B1, 'up': -1, 'wall': None},
                   {'op': 'drop', 'key': 'sw:p'}, {'op': 'drop', 'key': 'sw:p'}]},
        {'steps': [{'op': 'begin', 'key': 'enable', 'kind': 'enable', 'boot': B1, 'up': 50, 'wall': W0},
                   {'op': 'begin', 'key': 'return-gl', 'kind': 'return-gl', 'boot': B1, 'up': 60, 'wall': None, 'ids': {'why': 'owner'}},
                   {'op': 'begin', 'key': 'sw:p', 'kind': 'switch', 'boot': B2, 'up': 3, 'wall': W0 + 900},
                   {'op': 'view', 'boot': B2},
                   {'op': 'interrupted', 'boot': B2, 'action': 'return-gl', 'code': CUT},
                   {'op': 'interrupted', 'boot': B2, 'action': 'return-gl', 'code': CUT},
                   {'op': 'interrupted', 'boot': 'boot-three', 'action': 'bogus', 'code': CUT},
                   {'op': 'view', 'boot': 'boot-three', 'n': 2}]},
        {'steps': many + [{'op': 'view', 'boot': B1, 'n': 3}]},
        {'steps': [{'op': 'clean', 'x': {'v': 1, 'open': {'a': {'k': 'bogus', 'b': B1, 'u': 1}, 'ok': {'k': 'hold', 'b': B1, 'u': 4}},
                                         'done': [{'k': 'enable', 'b': 'x', 'u': 1}, {'k': 'enable', 'b': 'x', 'u': 1, 'r': CUT, 'i': 1,
                                                                                    'a': 'none', 'w': 'later'}]}},
                   {'op': 'clean', 'x': {'v': 1, 'open': [], 'done': {}}},
                   {'op': 'clean', 'x': {'v': 2, 'open': {'ok': {'k': 'hold', 'b': B1, 'u': 4}}}},
                   {'op': 'clean', 'x': False}, {'op': 'clean', 'x': None}]},
        {'steps': [{'op': 'switch', 'before': {}, 'after': sw, 'recs': [], 'boot': B1, 'up': 103, 'wall': W0 + 3, 'code': C('OWN-TRANSITION')},
                   {'op': 'switch', 'before': sw, 'after': sw, 'recs': [], 'boot': B1, 'up': 104, 'wall': W0 + 4, 'code': C('OWN-TRANSITION')},
                   {'op': 'switch', 'before': sw, 'after': {}, 'recs': [rec], 'boot': B1, 'up': 110.4, 'wall': W0 + 10,
                    'code': C('OWN-TRANSITION')},
                   {'op': 'switch', 'before': {}, 'after': sw, 'recs': [], 'boot': B1, 'up': 120, 'wall': None, 'code': C('OWN-TRANSITION'),
                    'may': False},
                   {'op': 'switch', 'before': {}, 'after': sw, 'recs': [], 'boot': B1, 'up': 120, 'wall': None, 'code': C('OWN-TRANSITION')},
                   {'op': 'switch', 'before': sw, 'after': {'p': dict(sw['p'], t0=200)}, 'recs': [], 'boot': B1, 'up': 201,
                    'wall': W0 + 101, 'code': C('OWN-TRANSITION')},
                   {'op': 'switch', 'before': {'p': dict(sw['p'], t0=200)}, 'after': {}, 'recs': [], 'boot': B1, 'up': 230, 'wall': None,
                    'code': C('OWN-TRANSITION')},
                   {'op': 'begin', 'key': 'enable', 'kind': 'enable', 'boot': B1, 'up': 1, 'wall': None},
                   {'op': 'begin', 'key': 'sw:q', 'kind': 'switch', 'boot': B1, 'up': 1, 'wall': None},
                   {'op': 'begin', 'key': 'sw:r', 'kind': 'switch', 'boot': B2, 'up': 1, 'wall': None},
                   {'op': 'stale', 'boot': B1}]},
        {'steps': [{'op': 'capped', 'writes': [10 + i for i in range(40)], 'now': 100, 'kind': 'switch'},
                   {'op': 'capped', 'writes': [10 + i for i in range(40)], 'now': 100, 'kind': 'enable'},
                   {'op': 'capped', 'writes': [10 + i for i in range(39)], 'now': 100, 'kind': 'server'},
                   {'op': 'capped', 'writes': [10 + i for i in range(40)], 'now': 3615, 'kind': 'switch'}]},
        {'steps': [{'op': 'begin', 'key': 'sw:p', 'kind': 'switch', 'boot': B1, 'up': 3, 'wall': W0 + 25, 'ids': {'ch': 'p', 'f': 't1', 'fs': 's1',
                                                                                                          'fp': 'wg'}},
                   {'op': 'begin', 'key': 'sw:l1', 'kind': 'switch', 'boot': B1, 'up': 3, 'wall': None, 'ids': {'ch': 'l1', 'f': 't3'}},
                   {'op': 'begin', 'key': 'hold', 'kind': 'hold', 'boot': B1, 'up': 3, 'wall': W0 + 26},
                   {'op': 'interrupted', 'boot': B2, 'action': 'continue', 'code': CUT},
                   {'op': 'merge', 'rows': rows, 'boot': B2},
                   {'op': 'merge', 'rows': {'kinds': [], 'recent': [], 'total': 0}, 'boot': B2},
                   {'op': 'merge', 'rows': None, 'boot': B2}]},
    ]


def _app(conf, ram, st, lines):
    a = ov_main.App(conf, ram, out=lines.append)
    a.ctx.clock = lambda: st['now']
    a.ctx.wall = lambda: st['wall']
    a.ctx.boot_id = lambda: st['boot']
    a.clock_synced = lambda: st['synced'] is True
    return a


def boot_py(conf, ram, boot, now, wall, synced):
    lines, rest = [], []
    a = _app(conf, ram, {'now': now, 'wall': wall, 'boot': boot, 'synced': synced}, lines)
    a.restore = lambda reason: rest.append(reason) or 'R'
    a._unknown_mode = lambda by: rest.append('unknown-' + by) or 'U'
    a.mode_allowed = lambda: {'ok': False, 'bad': False, 'code': C('OWN-OFF')}
    a.cmd_boot()
    return {'lines': lines, 'restore': rest}


def app_py(case):
    lines = []
    st = {'now': case['now'], 'wall': case['wall'], 'boot': case['boot'], 'synced': case['synced']}
    a = _app(case['conf'], case['ram'], st, lines)
    writes = [0]
    wj = ov_exec.write_json

    def count(p, o, sync=True, mode=0o600):
        if p.endswith(TL.FILE):
            writes[0] += 1
        return wj(p, o, sync, mode)
    ov_exec.write_json = count
    ans = []
    try:
        for s in case['steps']:
            if 'now' in s:
                st['now'] = s['now']
            if 'boot' in s:
                st['boot'] = s['boot']
            op = s['op']
            if op == 'begin':
                r = a.tlog_begin(s['key'], s['kind'], s.get('ids'))
            elif op == 'end':
                r = a.tlog_end(s['key'], s['code'], s.get('ids')) is not None
            elif op == 'boot':
                r = len(a.tlog_boot(s['action']))
            elif op == 'switch':
                a._trans = {'open': s.get('after') or {}}
                if 'fresh' in s:
                    a._tlog_fresh = s['fresh']
                r = a.tlog_switch(s.get('before') or {}, s.get('recs') or [])
            elif op == 'rows':
                r = TL.merge({'kinds': [], 'recent': [], 'total': 0}, a.tlog_read(), st['boot'])
            ans.append(r)
    finally:
        ov_exec.write_json = wj
    return {'answers': ans, 'writes': writes[0], 'lines': lines, 'log': json.loads(json.dumps(a.tlog_read()))}


def _codes(lines):
    return [m.group(0) for m in (re.search(r'VPN-OWN-\d+', x) for x in lines) if m]


class Fl1Crash(unittest.TestCase):
    """FL-1: a durable write killed at the worst moments leaves the old complete file (both twins)."""

    PY_CHILD = r'''
import json, os, sys
sys.path.insert(0, sys.argv[1])
import ov_exec
path, at = sys.argv[2], sys.argv[3]
ov_exec.write_json(path, {"v": "old", "n": list(range(50))}, sync=True)
if at == "rename":
    os.replace = lambda *a, **k: os._exit(9)
else:
    real = os.write
    def half(fd, data):
        real(fd, data[:5])
        os._exit(9)
    os.write = half
ov_exec.write_json(path, {"v": "new", "n": list(range(5000))}, sync=True)
print("survived")
'''

    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def _left(self, d):
        return sorted(n for _, _, fs in os.walk(d) for n in fs if ov_exec.pending_name(n))

    def _py(self, at):
        path = os.path.join(self.d, 'conf', 'mode.json')
        r = subprocess.run([sys.executable, '-c', self.PY_CHILD, str(LIBPY), path, at], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 9, r.stderr)
        self.assertEqual(ov_exec.read_json(path), {'v': 'old', 'n': list(range(50))})
        return path

    def test_py_kill_before_rename(self):
        path = self._py('rename')
        self.assertEqual(len(self._left(self.d)), 1)  # the temporary file of the killed write
        conf = os.path.dirname(path)
        self.assertEqual(ov_exec.pending_sweep(conf), [])  # young: it may be a write running now - kept
        for n in self._left(self.d):
            t = time.time() - 600
            os.utime(os.path.join(conf, n), (t, t))
        with open(os.path.join(conf, 'keep.json'), 'w') as f:
            f.write('{}')
        os.makedirs(os.path.join(conf, 'lists'))
        sub = os.path.join(conf, 'lists', 'a.list.pending')
        with open(sub, 'w') as f:
            f.write('x')
        os.utime(sub, (time.time() - 600, time.time() - 600))
        got = ov_exec.pending_sweep(conf)
        self.assertEqual(len(got), 2)
        self.assertIn('lists/a.list.pending', got)
        self.assertEqual(self._left(self.d), [])
        self.assertTrue(os.path.exists(os.path.join(conf, 'keep.json')))
        self.assertEqual(ov_exec.read_json(path)['v'], 'old')

    def test_py_kill_mid_write(self):
        self._py('write')

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_lua_kill_before_rename_and_mid_write(self):
        for at in ('rename', 'write'):
            path = os.path.join(self.d, at, 'mode.json')
            rc = lua({'op': 'crash', 'path': path, 'old': {'v': 'old'}, 'new': {'v': 'new', 'n': list(range(3000))}, 'at': at},
                     rc_ok=(9,))
            self.assertEqual(rc, 9, at)
            self.assertEqual(ov_exec.read_json(path), {'v': 'old'}, at)
            left = self._left(os.path.dirname(path))
            self.assertEqual(len(left), 1, at)
            self.assertEqual(lua({'op': 'sweep', 'dir': os.path.dirname(path), 'age': 60}), {}, at)  # young: kept
            t = time.time() - 600
            os.utime(os.path.join(os.path.dirname(path), left[0]), (t, t))
            self.assertEqual(lua({'op': 'sweep', 'dir': os.path.dirname(path), 'age': 60}), left, at)
            self.assertEqual(self._left(os.path.dirname(path)), [], at)


class Fl2Cost(unittest.TestCase):
    """FL-2: what a write costs (fsync / sync calls)."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.n = 0
        self.fs = os.fsync

        def count(fd):
            self.n += 1
            return self.fs(fd)
        os.fsync = count

    def tearDown(self):
        os.fsync = self.fs
        shutil.rmtree(self.d, ignore_errors=True)

    def test_py_fsyncs(self):
        p = os.path.join(self.d, 'a.json')
        ov_exec.write_json(p, {'a': 1}, sync=True)
        self.assertEqual(self.n, 2 if os.name == 'posix' else 1)
        self.n = 0
        ov_exec.write_json(p, {'a': 2}, sync=False)
        self.assertEqual(self.n, 0)
        ov_exec.write_bytes(p + '.x', b'abc', True, 0o644)
        if hasattr(os, 'fchmod'):
            self.assertEqual(os.stat(p + '.x').st_mode & 0o777, 0o644)
        self.n = 0
        self.assertTrue(ov_exec.replace_durable(p, p + '.prev'))
        self.assertTrue(ov_exec.remove_durable(p + '.prev'))
        self.assertEqual(self.n, 2 if os.name == 'posix' else 0)
        self.n = 0
        self.assertFalse(ov_exec.remove_durable(p + '.prev'))
        self.assertFalse(ov_exec.replace_durable(p, p + '.prev'))
        self.assertEqual(self.n, 0)

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_lua_syncs(self):
        a = lua({'op': 'write', 'path': os.path.join(self.d, 'b.json'), 'data': '{"a":1}', 'sync': True})
        b = lua({'op': 'write', 'path': os.path.join(self.d, 'b.json'), 'data': '{"a":2}', 'sync': False})
        self.assertIn(a['sync'], (0, 2))  # with nixio: fsync of the file and the directory (no global sync); without: 2 `sync`
        self.assertEqual(b['sync'], 0)
        with open(os.path.join(self.d, 'b.json')) as f:
            self.assertEqual(f.read(), '{"a":2}')


class Fl3Unit(unittest.TestCase):
    """FL-3: the shared cases of ov_tlog."""

    def test_py_reference(self):
        r = unit_py(_cases())
        a = r[0]
        self.assertTrue(a[0][0])
        self.assertFalse(a[1][0])  # a repeated start of a mode transition keeps the first
        self.assertIsNone(a[2][0])  # another boot never finishes it
        self.assertEqual(a[3][0]['ds'], 48)  # 15.0 s - 10.25 s in tenths (floors: 150 - 102)
        self.assertEqual(a[3][0]['w'], W0)
        self.assertIsNone(a[4][0])
        b = r[1]
        self.assertTrue(b[1][0])  # a switch of the same key replaces
        self.assertEqual(b[1][1]['open']['sw:p']['f'], 't2')
        self.assertTrue(b[2][0])  # the key is made safe
        self.assertIn('bad_key_with_space_x', b[2][1]['open'])
        self.assertEqual([x[0] for x in b[3:8]], [False, False, False, True, False])
        c = r[2]
        self.assertEqual([x['key'] for x in c[4][0]], ['enable', 'return-gl'])
        self.assertTrue(all(x['i'] == 1 and x['a'] == 'return-gl' and x['r'] == CUT for x in c[4][0]))
        self.assertEqual(c[5][0], [])
        self.assertEqual(c[3][0]['open'][0].get('cut'), 1)
        self.assertNotIn('a', c[6][0][0])  # an unknown action is not stored
        d = r[3]
        self.assertEqual(len(d[-1][1]['done']), TL.KEEP)
        self.assertEqual(d[-1][1]['done'][0]['key'], 'server:t10')
        self.assertEqual(d[-1][0]['done'][0]['ds'], 37)
        e = r[4]
        self.assertEqual(e[0][1]['open'], {'ok': {'k': 'hold', 'b': B1, 'u': 4}})
        self.assertEqual(len(e[0][1]['done']), 1)
        self.assertNotIn('w', e[0][1]['done'][0])
        self.assertTrue(all(x[1] == TL.new() for x in e[1:]))
        f = r[5]
        self.assertTrue(f[0][0])
        self.assertEqual(f[0][1]['open']['sw:p']['w'], W0 + 1)  # the wall of its own start (t0 = up - 2.5)
        self.assertFalse(f[1][0])
        self.assertTrue(f[2][0])
        self.assertEqual(f[2][1]['done'][-1]['tk'], 'protocol-change')
        self.assertEqual(f[2][1]['done'][-1]['ds'], 99)
        self.assertFalse(f[3][0])  # over the cap: not begun
        self.assertTrue(f[4][0])
        self.assertTrue(f[5][0])  # reopened (another t0)
        self.assertTrue(f[6][0])  # gone without a record: dropped
        self.assertEqual(f[10][0], ['sw:q'])
        self.assertEqual(sorted(f[10][1]['open']), ['enable', 'sw:r'])
        g = r[6]
        self.assertEqual([x[0] for x in g], [True, False, False, False])
        h = r[7]
        m = h[4][0]
        self.assertEqual([x.get('w') for x in m['recent']], [W0 + 30, W0 + 25, W0 + 20, None, None])
        self.assertEqual(m['recent'][1], {'k': 'power-cut', 'ds': 0, 'ch': 'p', 'f': 't1', 'fs': 's1', 'fp': 'wg', 'w': W0 + 25,
                                          'a': 'continue'})
        self.assertEqual(m['kinds'][-1], {'kind': 'power-cut', 'n': 2, 'last_wall': W0 + 25})  # a13-149: its length is not known - no «0 s»
        self.assertEqual(m['total'], 5)
        self.assertEqual(m['flash']['interrupted'], 3)
        self.assertIsNone(h[6][0])

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_lua_twin(self):
        cases = _cases()
        py = unit_py(json.loads(json.dumps(cases)))  # merge changes its rows in place: the Lua twin gets the untouched cases
        lu = lua({'op': 'unit', 'cases': cases})
        self.assertEqual(len(py), len(lu))
        for i, (a, b) in enumerate(zip(py, lu)):
            for j, (x, y) in enumerate(zip(a, b)):
                self.assertEqual(_norm(x), _norm(y), 'case %d step %d' % (i, j))


def _open_file(conf, key, kind, mode, damaged=False):
    os.makedirs(conf, exist_ok=True)
    ov_exec.write_json(os.path.join(conf, TL.FILE), {'v': 1, 'open': {key: {'k': kind, 'b': B1, 'u': 50, 'ut': 505, 'w': W0}},
                                                     'done': [{'k': 'enable', 'key': 'enable', 'b': 'boot-zero', 'u': 7, 'ds': 12,
                                                               'r': DONE}]})
    if damaged:
        with open(os.path.join(conf, 'mode.json'), 'w') as f:
            f.write('{"mo')
    else:
        ov_exec.write_json(os.path.join(conf, 'mode.json'), {'mode': mode})
    left = os.path.join(conf, '.model.json.4242.pending')
    with open(left, 'w') as f:
        f.write('{"half')
    os.utime(left, (time.time() - 600, time.time() - 600))


KINDS = (('enable', 'enable'), ('return-gl', 'return-gl'), ('hold', 'hold'), ('sw:p', 'switch'), ('server:t1', 'server'))
MODES = (('on', 'continue', ['setting-off']), ('off', 'none', []), ('enabling', 'return-gl', ['boot-enabling']),
         ('restoring', 'return-gl', ['boot-restoring']), ('unknown', 'unknown', ['unknown-boot']))


class Fl4Boot(unittest.TestCase):
    """FL-4: the boot reads an interrupted transition of every kind under every mode."""

    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def _one(self, key, kind, mode, action, rest, twin):
        base = os.path.join(self.d, twin, kind, mode)
        conf, ram = os.path.join(base, 'conf'), os.path.join(base, 'ram')
        os.makedirs(ram, exist_ok=True)
        _open_file(conf, key, kind, mode, damaged=mode == 'unknown')
        args = (conf, ram, B2, 30.0, W0 + 4000, True)
        res = boot_py(*args) if twin == 'py' else lua({'op': 'boot_app', 'conf': conf, 'ram': ram, 'boot': B2, 'now': 30.0,
                                                       'wall': W0 + 4000, 'synced': True})
        lg = TL.clean(ov_exec.read_json(os.path.join(conf, TL.FILE)))
        self.assertEqual(lg['open'], {}, (kind, mode))
        last = lg['done'][-1]
        self.assertEqual((last['key'], last['k'], last['i'], last['r'], last.get('a'), last['b'], last['u'], last['w']),
                         (key, kind, 1, CUT, action, B1, 50, W0), (twin, kind, mode))
        self.assertEqual(lg['done'][0]['key'], 'enable')  # the older records stay
        codes = _codes(res['lines'])
        self.assertIn(C('OWN-FLASH-LEFTOVER'), codes)
        self.assertIn(CUT, codes)
        self.assertLess(codes.index(CUT), len(codes))
        self.assertEqual(list(res['restore'] or []), rest, (twin, kind, mode))
        self.assertFalse(os.path.exists(os.path.join(conf, '.model.json.4242.pending')))
        return {'log': json.loads(json.dumps(lg)), 'codes': codes, 'restore': list(res['restore'] or [])}

    def test_py_every_kind_every_mode(self):
        for key, kind in KINDS:
            for mode, action, rest in MODES:
                self._one(key, kind, mode, action, rest, 'py')

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_lua_twin_alike(self):
        for key, kind in KINDS:
            for mode, action, rest in MODES:
                a = self._one(key, kind, mode, action, rest, 'py')
                b = self._one(key, kind, mode, action, rest, 'lua')
                self.assertEqual(_norm(a['log']), _norm(b['log']), (kind, mode))
                self.assertEqual(a['codes'], b['codes'], (kind, mode))

    def test_py_nothing_open_nothing_written(self):
        conf, ram = os.path.join(self.d, 'c2'), os.path.join(self.d, 'r2')
        os.makedirs(conf)
        os.makedirs(ram)
        ov_exec.write_json(os.path.join(conf, 'mode.json'), {'mode': 'off'})
        res = boot_py(conf, ram, B2, 30.0, W0, True)
        self.assertFalse(os.path.exists(os.path.join(conf, TL.FILE)))  # a healthy boot writes nothing
        self.assertNotIn(CUT, _codes(res['lines']))


def _app_steps():
    s = [{'op': 'begin', 'key': 'enable', 'kind': 'enable'}, {'op': 'end', 'key': 'enable', 'code': DONE, 'now': 70},
         {'op': 'end', 'key': 'enable', 'code': DONE},
         {'op': 'begin', 'key': 'return-gl', 'kind': 'return-gl', 'ids': {'why': 'owner'}, 'now': 80},
         {'op': 'begin', 'key': 'return-gl', 'kind': 'return-gl', 'ids': {'why': 'watchdog'}, 'now': 81},
         {'op': 'end', 'key': 'return-gl', 'code': C('OWN-RESTORED'), 'now': 95}]
    sw = {'p': {'t0': 100, 'from': 't1', 'fs': 's1', 'fp': 'wg'}}
    rec = {'channel': 'p', 'to': 'v1', 'to_server': 'h2', 'to_proto': 'ovpn', 'kind': 'protocol-change'}
    for i in range(25):  # 25 channel transitions within the hour: 20 written (40 writes = HOUR_CAP), 5 skipped
        t0 = 100 + i * 100
        o = {'p': dict(sw['p'], t0=t0)}
        s.append({'op': 'switch', 'before': {}, 'after': o, 'now': t0 + 1})
        s.append({'op': 'switch', 'before': o, 'after': {}, 'recs': [rec], 'now': t0 + 9})
    o = {'p': dict(sw['p'], t0=7000)}  # the hour is over: written again
    s.append({'op': 'switch', 'before': {}, 'after': o, 'now': 7001})
    s.append({'op': 'begin', 'key': 'hold', 'kind': 'hold', 'now': 7002})  # mode kinds are never capped
    s.append({'op': 'boot', 'action': 'continue', 'boot': B2, 'now': 20})  # a power cut: the open hold and the open channel transition
    s.append({'op': 'switch', 'before': {}, 'after': {}, 'fresh': False, 'now': 21})
    s.append({'op': 'rows', 'now': 22})
    return s


class Fl5Writes(unittest.TestCase):
    """FL-5: flash writes per transition, the wear cap, the boot and the status merge (both twins)."""

    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def _case(self, twin):
        conf, ram = os.path.join(self.d, twin, 'conf'), os.path.join(self.d, twin, 'ram')
        os.makedirs(conf)
        os.makedirs(ram)
        return {'op': 'app', 'conf': conf, 'ram': ram, 'boot': B1, 'now': 60, 'wall': W0, 'synced': True, 'steps': _app_steps()}

    def test_py(self):
        r = app_py(self._case('py'))
        a = r['answers']
        self.assertEqual(a[:6], [True, True, False, True, False, True])
        # enable 2 + return 2 + 20 channel transitions x 2 + the one after the hour 1 + hold 1 + boot 1 (+0: nothing stale)
        self.assertEqual(r['writes'], 2 + 2 + 40 + 1 + 1 + 1)
        self.assertEqual(a[6:46].count(True), 40)
        self.assertEqual(a[46:56], [False] * 10)
        self.assertEqual(a[-3], 2)
        done = r['log']['done']
        self.assertEqual(len([x for x in done if x['k'] == 'switch' and 'i' not in x]), 20)
        cut = [x for x in done if x.get('i') == 1]
        self.assertEqual(sorted(x['key'] for x in cut), ['hold', 'sw:p'])
        self.assertTrue(all(x['a'] == 'continue' for x in cut))
        self.assertEqual(r['log']['open'], {})
        self.assertEqual(a[-1]['kinds'][-1]['kind'], 'power-cut')
        self.assertEqual(done[1]['k'], 'return-gl')
        self.assertEqual(done[1]['why'], 'owner')  # the first start kept
        self.assertEqual(done[1]['ds'], 150)
        self.assertEqual(_codes(r['lines']).count(CUT), 2)

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_lua_twin_alike(self):
        a = app_py(self._case('py'))
        b = lua(self._case('lua'))
        self.assertEqual(_norm(a['answers']), _norm(b['answers']))
        self.assertEqual(a['writes'], b['writes'])
        self.assertEqual(_norm(a['log']), _norm(b['log']))
        self.assertEqual(_codes(a['lines']), _codes(b['lines']))


class Fl6Order(unittest.TestCase):
    """FL-6: the open record is written before the mode file says 'enabling' / 'restoring' (both twins, by the source)."""

    def _body(self, text, start, end):
        i = text.index(start)
        return text[i:text.index(end, i + len(start))]

    def test_py(self):
        t = (LIBPY / 'ov_main.py').read_text(encoding='utf-8')
        b = self._body(t, 'def enable_claim(self, kept):', 'race = self.auto_claimed()')
        self.assertLess(b.index("self.tlog_begin('enable', 'enable')"), b.index("self.set_mode('enabling')"))
        b = self._body(t, 'def _restore(self, reason):', 'self.net_wait(reason)')
        self.assertLess(b.index("self.tlog_begin('return-gl'"), b.index("self.set_mode('restoring')"))
        b = self._body(t, 'def cmd_boot(self):', "if mode == 'unknown':")
        self.assertIn('self.flash_sweep()', b)
        self.assertIn('self.tlog_boot(', b)

    def test_lua(self):
        t = (LIBLUA / 'ov_main.lua').read_text(encoding='utf-8')
        b = self._body(t, 'function App:enable_claim(kept)', 'local race=self:auto_claimed()')
        self.assertLess(b.index("self:tlog_begin('enable','enable')"), b.index("self:set_mode('enabling')"))
        b = self._body(t, 'function App:restore0(reason)', 'self:net_wait(reason)')
        self.assertLess(b.index("self:tlog_begin('return-gl'"), b.index("self:set_mode('restoring')"))
        b = self._body(t, 'function App:cmd_boot()', "if mode=='unknown'")
        self.assertIn('self:flash_sweep()', b)
        self.assertIn('self:tlog_boot(', b)


if __name__ == '__main__':
    unittest.main()
