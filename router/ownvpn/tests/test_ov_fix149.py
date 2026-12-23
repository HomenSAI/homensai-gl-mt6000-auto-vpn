# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a13-149: the fixes of the self-audit of 22.12 and of the Codex review of the whole 149 (private/proof149) that need the
App on real files. Both twins do the same work on the same files (ov_driver_fix149.lua).
  F1  Codex #1: a file that is there but cannot be read (I/O error; here a directory / a symlink loop in its place) is damaged, never missing:
      no return to GL, nothing of the owner's settings overwritten, no replace without a backup, no recovery over it
  F2  Codex #3: a page save whose settings.json the daemon could not read at once is taken over as soon as it reads, once
  F3  Codex #2: a kill at ANY rename / removal of a sequence of copy writes (the pair by store_write, the model alone by save_model), then a
      kill at any step of the recovery itself: the next process sees a model with the secrets it was saved with
  F4  Codex #4: the flash turns read-only during an owner's save, at ANY of its writes: «saved» only when a reboot still finds it, else
      VPN-OWN-389 and nothing changed in this boot either
  F5  self-audit C1: the .cmd-* files of killed processes go (the daemon's start, then hourly) - never those of a living process or fresh ones
  F6  self-audit C2: no function of the module is defined twice in one place (ov_main had wear_read / date / tick / view twice)"""
import ast
import errno
import json
import os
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
sys.path.insert(0, str(PKG / 'py'))
import ov_codes  # noqa: E402
import ov_exec  # noqa: E402
import ov_main  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')
POSIX = os.name == 'posix'


def lua(case, **env):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_fix149.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', timeout=120, env=dict(os.environ, OV_MAIN_LIB='1', **env))
    if case.get('cut') and r.returncode == 9:
        return {'cut': True}
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-2000:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


class Py:
    """the Python side of ov_driver_fix149.lua"""
    @staticmethod
    def app(case):
        return ov_main.App(case['conf'], case['ram'], out=lambda *_a: None)

    @staticmethod
    def read(case):
        return [{None: 'missing', False: 'damaged'}.get(v, 'read') if v is None or v is False else 'read'
                for v in (ov_exec.read_json(p) for p in case['paths'])]

    @classmethod
    def boot(cls, case):
        app, back = cls.app(case), []

        class Stop(Exception):
            pass

        def stop(*_a, **_k):
            raise Stop
        app.restore = lambda why: back.append(why) or 'x'
        app.flash_sweep = lambda *_a: None
        app.tlog_boot = lambda *_a: None
        app.gate = stop
        try:
            app.cmd_boot()
            stopped = False
        except Stop:
            stopped = True
        return {'bad': app.settings_bad is True, 'allowed': app.mode_allowed()['ok'] is True, 'mode': app.mode(), 'back': back, 'stop': stopped}

    @classmethod
    def save(cls, case):
        app = cls.app(case)
        app.glui_run = lambda *_a: 'x'
        return {'code': app.cmd_setting(case['action'], case['value'])}

    @classmethod
    def backup(cls, case):
        app = cls.app(case)
        try:
            return {'ok': True, 'none': app.copy_backup() is None}
        except OSError:
            return {'ok': False, 'none': False}


    @classmethod
    def reload(cls, case):
        app, f, out = cls.app(case), os.path.join(case['conf'], 'settings.json'), []
        app.product_apply = lambda *_a: None
        for s in case['steps']:
            if s == 'open':
                os.rmdir(f)
                os.rename(f + '.x', f)
            elif s != '-':
                w = cls.app(case)
                w.glui_run = lambda *_a: 'x'
                w.cmd_setting('set:fails_needed', s.split()[0])
                if 'block' in s:  # saved, unreadable at the next tick
                    os.rename(f, f + '.x')
                    os.mkdir(f)
            out.append([app.settings_reload(), app.settings['fails_needed']])
        return out


    @classmethod
    def copy(cls, case):
        """a cut = a forked child that dies (os._exit) before its n-th rename / removal"""
        def go():
            app = cls.app(case)
            app.say = lambda c, *_a: c
            for s in case.get('seq') or []:
                m = json.loads(json.dumps(case['model']))
                m['n'] = s[1]
                if s[0] == 'store':
                    app.store_write(m, {'key:i1': 'K%d' % s[2]}, {}, 't')
                else:
                    app.save_model(m)
            m = app.model()
            return {'n': m.get('n') if m else None, 'k': app.ctx.secrets.get('key:i1'),
                    'mark': os.path.exists(os.path.join(case['conf'], 'store.writing'))}
        if not case.get('cut'):
            return go()
        pid = os.fork()
        if pid == 0:
            n = [0]

            def dies(fn):
                def run(*a, **k):
                    n[0] += 1
                    if n[0] == case['cut']:
                        os._exit(9)
                    return fn(*a, **k)
                return run
            os.fsync = lambda _fd: None
            os.replace, os.rename, os.remove, os.unlink = dies(os.replace), dies(os.rename), dies(os.remove), dies(os.unlink)
            try:
                go()
                os._exit(0)
            finally:
                os._exit(1)
        rc = os.waitpid(pid, 0)[1] >> 8
        if rc not in (0, 9):
            raise AssertionError('child rc=%d' % rc)
        return {'cut': rc == 9}


    @classmethod
    def owner(cls, case):
        n, st = [0], {'on': False}
        keep = os.replace, os.rename, os.remove, ov_exec._write_bytes, ov_main.open if hasattr(ov_main, 'open') else None

        def ro(p):
            if not st['on'] or case.get('ro') is None or not str(p).startswith(case['conf'] + '/'):
                return
            n[0] += 1
            if n[0] >= case['ro']:
                raise OSError(errno.EROFS, 'Read-only file system', str(p))

        def two(fn):
            return lambda a, b, *x, **k: (ro(b), fn(a, b, *x, **k))[1]

        def one(fn):
            return lambda p, *x, **k: (ro(p), fn(p, *x, **k))[1]

        def op(p, mode='r', *x, **k):
            if any(c in mode for c in 'wa+'):
                ro(p)
            return open(p, mode, *x, **k)
        app = cls.app(case)
        app.glui_run = app.service_set = lambda *_a: 'x'
        app.extras_set = lambda *_a: []
        os.replace, os.rename, os.remove = two(keep[0]), two(keep[1]), one(keep[2])
        ov_exec._write_bytes, ov_main.open = one(keep[3]), op
        st['on'] = True
        try:
            what, arg = case['save']
            if what == 'edit':
                a = app.cmd_edit(arg)
                r = {'done': a['done'], 'code': a['code']}
            else:
                code = app.cmd_mode('confirm', '1') if what == 'confirm' else app.cmd_setting('set:fails_needed', arg)
                r = {'done': code != 'VPN-OWN-389', 'code': code}
        finally:
            os.replace, os.rename, os.remove, ov_exec._write_bytes = keep[:4]
            del ov_main.open
        return dict(r, turned=case.get('ro') is not None and n[0] >= case['ro'], flag=os.path.exists(os.path.join(case['ram'], 'settings.changed')))

    @classmethod
    def look(cls, case):
        app = cls.app(case)
        m = app.model()
        return {'fails': app.settings['fails_needed'], 'consent': app.settings['full_control'] is True, 'ids': [s['id'] for s in (m or {}).get('servers', [])],
                'psk': 'psk:s3' in app.ctx.secrets}


    @classmethod
    def sweep(cls, case):
        app, out = cls.app(case), []
        app.RPC_DIR = case['conf']
        for c in case['clocks']:
            app.ctx.clock = lambda c=c: c[0]
            if len(c) > 2:
                with open(c[2], 'w'):
                    os.utime(c[2], (time.time() - 3 * 86400,) * 2)
            app.rpc_sweep(c[1])
            out.append(sorted(n for n in os.listdir(case['ram']) if n.startswith('.cmd-')))
        return out


class Base(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.addCleanup(ov_exec.FLASH_RO.update, dict(ov_exec.FLASH_RO))

    def each(self, make, op, **case):
        """make(conf) prepares a fresh conf dir for every twin; -> [(twin, answer, conf)]"""
        out = []
        for twin in ('py', 'lua') if LUA else ('py',):
            d = tempfile.mkdtemp(dir=self.tmp)
            conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
            os.makedirs(conf)
            os.makedirs(ram)
            make(conf)
            c = dict(case, op=op, conf=conf, ram=ram)
            out.append((twin, getattr(Py, op)(c) if twin == 'py' else lua(c), conf))
        return out


def put(path, obj):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(obj, f)


ON = {'full_control': True, 'full_control_consent': 1, 'fails_needed': 4}


@unittest.skipUnless(POSIX, 'the read errors of a directory / a symlink loop (the gate image)')
class F1Unreadable(Base):
    @staticmethod
    def block(path, how):
        if how == 'dir':
            os.mkdir(path)  # it opens, the read fails (EISDIR)
        else:
            os.symlink(os.path.basename(path), path)  # the open itself fails (ELOOP)

    def test_only_a_missing_file_is_missing(self):
        self.block(os.path.join(self.tmp, 'a'), 'dir')
        self.block(os.path.join(self.tmp, 'b'), 'loop')
        put(os.path.join(self.tmp, 'c'), {'x': 1})
        with open(os.path.join(self.tmp, 'd'), 'w') as f:
            f.write('{')
        case = {'op': 'read', 'paths': [os.path.join(self.tmp, n) for n in ('a', 'b', 'c', 'd', 'none')]}
        want = ['damaged', 'damaged', 'read', 'damaged', 'missing']
        self.assertEqual(Py.read(case), want)
        if LUA:
            self.assertEqual(lua(case), want)

    def test_unreadable_settings_never_go_back_to_gl(self):
        for how in ('dir', 'loop'):
            def make(conf):
                put(os.path.join(conf, 'mode.json'), {'mode': 'on'})
                self.block(os.path.join(conf, 'settings.json'), how)
            for twin, r, _c in self.each(make, 'boot'):
                self.assertEqual((twin, r['bad'], r['mode'], r['back'] or [], r['stop']), (twin, True, 'on', [], True))

        def gone(conf):  # really missing = the setting is off: the way back to GL as before
            put(os.path.join(conf, 'mode.json'), {'mode': 'on'})
        for twin, r, _c in self.each(gone, 'boot'):
            self.assertEqual((twin, r['bad'], r['back'], r['stop']), (twin, False, ['setting-off'], False))

    def test_a_save_never_overwrites_unreadable_settings(self):
        for twin, r, conf in self.each(lambda conf: self.block(os.path.join(conf, 'settings.json'), 'loop'), 'save', action='set:fails_needed',
                                       value='5'):
            self.assertEqual((twin, r['code'], os.path.islink(os.path.join(conf, 'settings.json'))), (twin, C('OWN-SETTINGS-UNREADABLE'), True))

    def test_no_replace_without_a_backup(self):
        for twin, r, _c in self.each(lambda conf: self.block(os.path.join(conf, 'model.json'), 'dir'), 'backup'):
            self.assertEqual((twin, r['ok']), (twin, False))
        for twin, r, _c in self.each(lambda conf: None, 'backup'):
            self.assertEqual((twin, r['ok'], r['none']), (twin, True, True))

    def test_no_recovery_over_an_unreadable_model(self):
        def make(conf):
            self.block(os.path.join(conf, 'model.json'), 'dir')
            put(os.path.join(conf, 'model.prev.json'), {'tunnels': [], 'servers': [], 'channels': [], 'n': 1})
            put(os.path.join(conf, 'secrets.json'), {'k': 'new'})
            put(os.path.join(conf, 'secrets.prev.json'), {'k': 'old'})
            put(os.path.join(conf, 'settings.json'), ON)
        for twin, _r, conf in self.each(make, 'save', action='set:fails_needed', value='x'):
            self.assertEqual((twin, ov_exec.read_json(os.path.join(conf, 'secrets.json'))), (twin, {'k': 'new'}))


@unittest.skipUnless(POSIX, 'the read errors of a directory (the gate image)')
class F2Reload(Base):
    def test_a_save_survives_a_failed_read(self):
        def make(conf):
            put(os.path.join(conf, 'settings.json'), ON)

        for twin, r, _c in self.each(make, 'reload', steps=['-', '6 block', '-', 'open', '-', '7', '-']):
            r = [[ch or [], v] for ch, v in r]  # Lua cjson: an empty list is {}
            self.assertEqual((twin, r), (twin, [[[], 4], [[], 4], [[], 4], [['fails_needed'], 6], [[], 6], [['fails_needed'], 7], [[], 7]]))


@unittest.skipUnless(POSIX and os.path.exists('/proc/sys/kernel/random/boot_id'), 'fork + /proc (the gate image)')
class F3Pair(Base):
    # the secrets each model was saved with; models 2 and 4 are saved alone (a switch, a judged server) after the secrets had changed
    SEQ = [['store', 0, 0], ['store', 1, 1], ['model', 2], ['store', 3, 3], ['model', 4]]
    PAIR = {None: (None, 'K0'), 0: ('K0',), 1: ('K1',), 2: ('K1',), 3: ('K3',), 4: ('K3',)}  # the first copy cut: no model yet

    def walk(self, twin, run):
        import test_ov_srv
        model, cut, seen = test_ov_srv.base(), 0, set()
        while True:
            cut += 1
            for again in (None, 1, 2):
                d = tempfile.mkdtemp(dir=self.tmp)
                conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
                os.makedirs(conf)
                os.makedirs(ram)
                case = {'op': 'copy', 'conf': conf, 'ram': ram, 'model': model}
                died = run(dict(case, seq=self.SEQ, cut=cut)).get('cut')
                if again is not None:
                    run(dict(case, cut=again))  # the recovery dies too
                r = run(case)
                self.assertIn(r['k'], self.PAIR[r['n']], (twin, 'cut', cut, 'again', again, r))
                self.assertFalse(r['mark'], (twin, cut, again))
                seen.add(r['n'])
                if again is not None:
                    shutil.rmtree(d, True)
                    continue
                r = run(dict(case, seq=[['model', 7]]))  # life goes on: a model alone, a new process, a whole write
                self.assertEqual((r['n'], run(case)['k']), (7, r['k']), (twin, cut, again))
                run(dict(case, seq=[['store', 8, 8]]))
                r = run(case)
                self.assertEqual((r['n'], r['k']), (8, 'K8'), (twin, cut, again))
                shutil.rmtree(d, True)
            if not died:
                return cut, seen

    def test_every_kill_point_py(self):
        cut, seen = self.walk('py', Py.copy)
        self.assertGreater(cut, 15)
        self.assertEqual(seen, {None, 0, 1, 2, 3, 4})

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_every_kill_point_lua(self):
        cut, seen = self.walk('lua', lua)
        self.assertGreater(cut, 15)
        self.assertEqual(seen, {None, 0, 1, 2, 3, 4})

    def test_a_poll_between_the_rename_and_the_write_changes_nothing(self):
        # save_model of a living daemon: model.json is away for a moment - a status process that starts right then keeps the secrets
        def make(conf):
            m = {'tunnels': [], 'servers': [], 'channels': [], 'n': 1}
            put(os.path.join(conf, 'model.prev.json'), m)
            put(os.path.join(conf, 'secrets.json'), {'key:i1': 'NEW'})
            put(os.path.join(conf, 'secrets.prev.json'), {'key:i1': 'OLD'})
        for twin, r, conf in self.each(make, 'copy'):
            self.assertEqual((twin, r['n'], r['k']), (twin, 1, 'NEW'))
            self.assertEqual(ov_exec.read_json(os.path.join(conf, 'secrets.prev.json')), {'key:i1': 'OLD'}, twin)


@unittest.skipUnless(POSIX and os.path.exists('/proc/sys/kernel/random/boot_id'), 'the gate image')
class F4ReadOnly(Base):
    def world(self, conf):
        import ov_import
        import test_ov_srv
        m = ov_import.upgrade(test_ov_srv.base())
        m['own']['rev'] = 3
        put(os.path.join(conf, 'model.json'), m)
        put(os.path.join(conf, 'secrets.json'), {'key:i1': 'K1', 'psk:s3': 'P'})
        put(os.path.join(conf, 'settings.json'), {'fails_needed': 4})

    def walk(self, save, old, new):
        for twin in ('py', 'lua') if LUA else ('py',):
            run = lua if twin == 'lua' else (lambda c: getattr(Py, c['op'])(c))
            k, refused = 0, 0
            while True:
                k += 1
                d = tempfile.mkdtemp(dir=self.tmp)
                conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
                os.makedirs(conf)
                os.makedirs(ram)
                self.world(conf)
                case = {'conf': conf, 'ram': ram}
                a = run(dict(case, op='owner', save=save, ro=k))
                now = run(dict(case, op='look'))
                shutil.rmtree(ram)  # a reboot: the RAM is gone, the flash is as it was left
                os.makedirs(ram)
                later = run(dict(case, op='look'))
                want = new if a['done'] else old
                self.assertEqual((now, later), (want, want), (twin, save[0], 'read-only at write', k, a))
                if not a['done']:
                    refused += 1
                    self.assertFalse(a['flag'], (twin, k))
                    self.assertEqual(a['code'], C('OWN-FLASH-RO-REFUSED'), (twin, k))
                shutil.rmtree(d, True)
                if not a['turned']:
                    self.assertTrue(a['done'], (twin, k, a))
                    break
            self.assertGreater(refused, 0, twin)

    OLD = {'fails': 4, 'consent': False, 'ids': ['s1', 's2', 's3', 's4', 's5', 's6'], 'psk': True}

    def test_setting(self):
        self.walk(['setting', '5'], self.OLD, dict(self.OLD, fails=5))

    def test_confirm(self):
        self.walk(['confirm', None], self.OLD, dict(self.OLD, consent=True))

    def test_edit(self):
        req = {'base': 3, 'rid': 'fix149-edit-1', 'ops': [{'op': 'enable', 'server': 's2', 'on': False}, {'op': 'remove', 'server': 's6'}]}
        self.walk(['edit', req], self.OLD, dict(self.OLD, ids=['s1', 's2', 's3', 's4', 's5']))


@unittest.skipUnless(POSIX and os.path.exists('/proc/self/stat'), 'the gate image')
class F5Leftovers(Base):
    DEAD = 3999999999  # above any pid

    def put(self, d, name, age, text='x'):
        p = os.path.join(d, name)
        with open(p, 'w') as f:
            f.write(text)
        os.utime(p, (time.time() - age, time.time() - age))

    def test_only_old_files_of_dead_processes_go(self):
        for twin in ('py', 'lua') if LUA else ('py',):
            d = tempfile.mkdtemp(dir=self.tmp)
            conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
            os.makedirs(conf)
            os.makedirs(ram)
            day = 86400
            for ext in ('in', 'out', 'err', 'to'):
                self.put(ram, '.cmd-%d-1766000000-7.%s' % (self.DEAD, ext), day)
            keep = ['.cmd-%d-1766000000-8.out' % os.getpid(),  # its process lives (a long command)
                    '.cmd-%d-1766000000-9.out' % self.DEAD,  # the command may outlive its killed parent up to its deadline
                    '.cmd-foreign', '.cmd-%d-1766000000-1.json' % self.DEAD]
            for n, age in zip(keep, (day, 1200, day, day)):
                self.put(ram, n, age)
            self.put(ram, 'state.json', day, '{}')
            outside = os.path.join(d, 'outside')
            self.put(d, 'outside', day)
            link = '.cmd-%d-1766000000-2.out' % self.DEAD
            os.symlink(outside, os.path.join(ram, link))
            again = '.cmd-%d-1766000000-3.err' % self.DEAD
            case = {'op': 'sweep', 'conf': conf, 'ram': ram,
                    'clocks': [[100, 'rpc'], [101, 'start'], [161, 'tick', os.path.join(ram, again)], [3702, 'tick']]}
            r = Py.sweep(case) if twin == 'py' else lua(case)
            self.assertEqual(len(r[0]), 4 + len(keep) + 1, (twin, 'a page call sweeps nothing', r[0]))
            self.assertEqual([sorted(x) for x in r[1:]], [sorted(keep + [link]), sorted(keep + [link, again]), sorted(keep + [link])], twin)
            self.assertTrue(os.path.exists(outside) and os.path.exists(os.path.join(ram, 'state.json')), twin)
            with open(os.path.join(ram, 'events.log'), encoding='utf-8') as f:
                self.assertIn('cmd-files-removed 4', f.read(), twin)


class F6Twice(unittest.TestCase):
    def test_no_function_is_defined_twice(self):
        twice = []
        for f in sorted((PKG / 'py').glob('*.py')):
            tree = ast.parse(f.read_text(encoding='utf-8'))
            for scope in [tree] + [x for x in ast.walk(tree) if isinstance(x, ast.ClassDef)]:
                seen = set()
                for x in scope.body:
                    if isinstance(x, (ast.FunctionDef, ast.ClassDef)) and not x.decorator_list:
                        if x.name in seen:
                            twice.append('%s:%d %s' % (f.name, x.lineno, x.name))
                        seen.add(x.name)
        self.assertEqual(twice, [])


class F7ReserveServer(unittest.TestCase):
    """Codex r5 #4: the resting reserve given another server (its best measured one) in memory: one diff plan installs it, at most every
    OWN_PLAN_EVERY s; the reserve that carries and a tunnel of the main provider are not touched by it"""
    MODEL = {'tunnels': [{'id': 't1', 'dev': 'ovw1'}, {'id': 't3', 'dev': 'ovw2'}],
             'channels': [{'id': 'c1', 'role': 'pair', 'members': ['t1'], 'active': 't1', 'reserve': {'members': ['t3']}}]}

    def run_py(self, model, have, want):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        a = ov_main.App(os.path.join(d, 'conf'), os.path.join(d, 'ram'), out=lambda *_a: None)
        base = {'links': [], 'lanes': [], 'local': [], 'direct': [], 'carry': []}
        a.applied_ref = lambda: dict(base, peers=have)
        a.want = lambda _m: dict(base, peers=want)
        t = [1000]
        a.ctx.clock = lambda: t[0]
        out = [a.settings_changed(model)]
        t[0] = 1005
        out.append(a.settings_changed(model))
        t[0] = 1011
        return out + [a.settings_changed(model)], a.own_async(model)

    def run_lua(self, model, have, want):
        src = ("local L=dofile(arg[1]..'/ov_main.lua');local j=require('cjson');local c=j.decode(io.read('*a'));local A=L.App;"
               "local t=1000;local base=function(p) return {links={},lanes={},['local']={},direct={},carry={},peers=p} end;"
               "local a=setmetatable({ctx={clock=function() return t end},applied_ref=function() return base(c.have) end,"
               "want=function() return base(c.want) end},{__index=A});local o={a:settings_changed(c.model)};t=1005;"
               "o[2]=a:settings_changed(c.model);t=1011;o[3]=a:settings_changed(c.model);print(j.encode({o,a:own_async(c.model)}))")
        f = tempfile.NamedTemporaryFile('w', suffix='.lua', delete=False)
        self.addCleanup(os.remove, f.name)
        f.write("package.path=arg[1]..'/?.lua;'..package.path;" + src)
        f.close()
        r = subprocess.run([LUA, f.name, str(LIBLUA)], input=json.dumps({'model': model, 'have': have, 'want': want}), capture_output=True,
                           text=True, timeout=60, env=dict(os.environ, OV_MAIN_LIB='1'))
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        o, devs = json.loads(r.stdout.strip().splitlines()[-1])
        return o, devs or []

    def test_installed(self):
        P = lambda **k: [{'dev': d, 'server': s} for d, s in sorted(k.items())]  # noqa: E731
        carries = json.loads(json.dumps(self.MODEL))
        carries['channels'][0]['active'] = 't3'
        for run in [self.run_py] + ([self.run_lua] if LUA else []):
            self.assertEqual(run(self.MODEL, P(ovw1='w1', ovw2='p1'), P(ovw1='w1', ovw2='p2')), ([True, False, True], ['ovw2']))
            self.assertEqual(run(self.MODEL, P(ovw1='w1', ovw2='p1'), P(ovw1='w2', ovw2='p1'))[0], [False] * 3)
            self.assertEqual(run(carries, P(ovw1='w1', ovw2='p1'), P(ovw1='w1', ovw2='p2'))[0], [False] * 3)


if __name__ == '__main__':
    unittest.main()
