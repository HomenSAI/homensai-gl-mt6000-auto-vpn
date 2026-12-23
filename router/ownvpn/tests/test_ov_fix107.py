# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-107 (stand MT3000 on -105, power-cut test E4 29.11 ~11:02: the cut came right after the enable took GL's items; after
the boot UBIFS logged «ubifs_iget: failed to read inode 377816, error -2» / «ubifs_lookup: dead directory entry 'aw_arp_scan', error -2»
and switched /overlay read-only; every flash write of the module failed, the daemon crash-looped, the watchdog's returns to GL failed).
Both twins (Python reference; the Lua twin through ov_driver_fix107.lua):
  1  GL's files of the firmware's lower layer are never RENAMED any more (overlayfs asks UBIFS of kernel 5.4 for RENAME_WHITEOUT, whose
     whiteout inode is written after its directory entry - the dead entry of the stand): GL's failover hotplug is copied (synced) and
     unlinked, the return renames the module's own copy back; GL's flash cron file (/etc/gl_crontabs/crontabs.d/aw_arp_scan) is not
     touched at all - only the RAM copy and the line of GL's crond (/tmp/gl_crontabs) are parked; a record of an older build is still
     given back;
  2  the read-only flash: the mount table (/overlay ro) or EROFS on a flash write switches the process to a RAM shadow (writes, renames,
     removals, reads) - nothing raises, nothing is written to flash; VPN-OWN-388 once per boot (the RAM mark), the Telegram notice kind
     flash-ro, the status flash_ro; a return to GL and an enable are refused (VPN-OWN-389); a daemon whose transition cannot finish stays
     alive and idle (no procd crash loop);
  3  the watchdog never starts a return or a recover while the flash is read-only: a broken daemon is killed / rearmed (why=flash-ro)."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_exec  # noqa: E402
import ov_main  # noqa: E402
import ov_plan  # noqa: E402
from test_ov_tg97 import SH, Watchdog  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')
# the stand's mount table after the boot of 29.11 ~11:03 (the root overlay itself still says rw)
RO = ('/dev/root /rom squashfs ro,relatime 0 0\n'
      '/dev/ubi0_2 /overlay ubifs ro,relatime,assert=read-only,ubi=0,vol=2 0 0\n'
      'overlayfs:/overlay / overlay rw,noatime,lowerdir=/,upperdir=/overlay/upper 0 0\n')
RW = RO.replace('ubifs ro,', 'ubifs rw,')


def run_lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_fix107.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'), timeout=60)
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-1500:]))
    out = json.loads(r.stdout.strip().splitlines()[-1])
    for k in ('said', 'lines', 'hooks', 'kinds'):
        if out.get(k) == {}:
            out[k] = []
    return out


def dirs(t):
    d = tempfile.mkdtemp()
    t.addCleanup(shutil.rmtree, d, True)
    conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
    os.makedirs(conf)
    os.makedirs(ram)
    mounts = os.path.join(d, 'mounts')
    return d, conf, ram, mounts


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as f:
        f.write(text)


class Reset(unittest.TestCase):
    """The module-level state of ov_exec never leaks from one test into the next."""

    def setUp(self):
        self._saved = (dict(ov_exec.FLASH_RO), ov_exec.MOUNTS)

    def tearDown(self):
        ov_exec.FLASH_RO.clear()
        ov_exec.FLASH_RO.update(self._saved[0])
        ov_exec.MOUNTS = self._saved[1]


# ------------------------------------------------------------------------------------------------------------------ 1 GL's files
class GlFiles(unittest.TestCase):
    def test_the_hotplug_is_copied_and_unlinked_never_renamed(self):
        off, on = ov_plan._HP_OFF, ov_plan._HP_ON
        self.assertNotIn('mv ' + ov_plan.GL_HOTPLUG, off)
        fs = '{ sync -f %s 2>/dev/null || sync; }'  # critic L-2: only the filesystem of the touched file / folder
        self.assertIn('cp -p %s %s.new && %s && mv -f %s.new %s && %s && rm -f %s && %s' %
                      (ov_plan.GL_HOTPLUG, ov_plan.GL_NEUTRAL, fs % (ov_plan.GL_NEUTRAL + '.new'), ov_plan.GL_NEUTRAL, ov_plan.GL_NEUTRAL,
                       fs % ov_plan.GL_NEUTRAL, ov_plan.GL_HOTPLUG, fs % '/etc/hotplug.d/iface'), off)
        self.assertIn('mv %s %s && %s' % (ov_plan.GL_NEUTRAL, ov_plan.GL_HOTPLUG, fs % ov_plan.GL_HOTPLUG), on)
        self.assertNotIn('&& sync &&', off + on)
        if LUA:
            r = run_lua({'op': 'texts'})
            self.assertEqual((r['hp_off'], r['hp_on'], r['full_lib'], r['full_read']), (off, on, ov_plan.FULL_LIB, ov_plan.FULL_READ))

    @unittest.skipUnless(SH, 'sh not installed')
    def test_the_hotplug_texts_run_in_a_fake_root(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        fix = lambda t: t.replace('/etc/', d + '/etc/')  # noqa: E731
        hp, ne = d + ov_plan.GL_HOTPLUG, d + ov_plan.GL_NEUTRAL
        put(hp, 'GL failover\n')
        os.chmod(hp, 0o755)
        self.assertEqual(subprocess.run([SH, '-c', fix(ov_plan._HP_OFF)]).returncode, 0)
        self.assertEqual((os.path.exists(hp), Path(ne).read_text(), os.path.exists(ne + '.new')), (False, 'GL failover\n', False))
        self.assertTrue(os.access(ne, os.X_OK))  # cp -p keeps the mode
        self.assertEqual(subprocess.run([SH, '-c', fix(ov_plan._HP_OFF)]).returncode, 0)  # idempotent: nothing left to take
        self.assertEqual(subprocess.run([SH, '-c', fix(ov_plan._HP_ON)]).returncode, 0)
        self.assertEqual((Path(hp).read_text(), os.path.exists(ne)), ('GL failover\n', False))

    def test_the_cron_take_never_names_gl_flash_folder(self):
        lib = ov_plan.FULL_LIB
        i, j = lib.index('cron_off() {'), lib.index('cron_on() {')
        self.assertNotIn('$CE', lib[i:j])
        self.assertNotIn('$CE', ov_plan.FULL_READ[len(lib):])
        self.assertIn('mv "$d/etc.$m" "$CE/$m" && { sync -f "$CE/$m" 2>/dev/null || sync; }', lib[j:])  # an older build's record, synced
        init = (PKG / 'service' / 'homensai-ov.init').read_text()
        self.assertIn('mv "$f" "$ce/$m" && { sync -f "$ce/$m" 2>/dev/null || sync; } || bad=1', init)
        # critic L-1: the copy a cut left between cp and its rename goes at the service start
        self.assertIn('rm -f "$OV_CONF/gl-neutral/99-vpn-client-tunnel-switch.new"', init)


# ------------------------------------------------------------------------------------------------------------- 2 the read-only flash
class Layer(Reset):
    TEXTS = [RO, RW, '', 'garbage\n', '/dev/x /overlay ubifs rw 0 0\n/dev/x /overlay ubifs ro,noatime 0 0\n',
             '/dev/x /overlay ubifs rw,errors=ro 0 0\n', '/dev/x /mnt/overlay ubifs ro 0 0\n']
    ERRS = ['/etc/homensai-ov/.mode.json.1-2-3.pending: Read-only file system', 'No space left on device', '']

    def test_the_mount_table_and_the_error_text(self):
        got = [ov_exec.mounts_ro(t) for t in self.TEXTS]
        self.assertEqual(got, [True, False, None, None, True, False, None])
        self.assertEqual([ov_exec.erofs(e) for e in self.ERRS], [True, False, False])
        self.assertTrue(ov_exec.erofs(OSError(30, 'x')))
        self.assertFalse(ov_exec.erofs(OSError(28, 'x')))
        if LUA:
            r = run_lua({'op': 'mounts', 'texts': self.TEXTS, 'errs': self.ERRS})
            self.assertEqual([None if v is None else v for v in r['got']], got)
            self.assertEqual(r['erofs'], [True, False, False])

    def py_shadow(self, conf, ram):
        hooks = []
        ov_exec.FLASH_RO.update(on=False, ram=ram, hook=hooks.append)
        a, b = os.path.join(conf, 'a.json'), os.path.join(conf, 'b.json')
        o = {'first': ov_exec.ro_enter('test'), 'second': ov_exec.ro_enter('again')}
        ov_exec.write_json(a, {'x': 1}, sync=True)
        o.update(flash_a=os.path.exists(a), shadow_a=os.path.exists(ov_exec.ro_path(a)), read_a=ov_exec.read_json(a),
                 ram_path=ov_exec.ro_path(os.path.join(ram, 'x.json')) is None)
        o['repl'] = ov_exec.replace_durable(a, b)
        o.update(read_a2=ov_exec.read_json(a), read_b=ov_exec.read_json(b))
        o['rm_b'] = ov_exec.remove_durable(b)
        o.update(read_b2=ov_exec.read_json(b), rm_b2=ov_exec.remove_durable(b))
        old = os.path.join(conf, 'old.json')
        o['flash_old'] = ov_exec.read_json(old)
        o['rm_old'] = ov_exec.remove_durable(old)
        o.update(old_after=ov_exec.read_json(old), old_flash=os.path.exists(old), exists_old=ov_exec.ro_exists(old), hooks=hooks)
        ov_exec.write_json(os.path.join(conf, 'c.json'), {'c': 3}, sync=True)
        o['ls'] = ov_exec.ro_listdir(conf)  # critic M-3: the flash names without the removed one + the shadow's own
        o['read_path_old'] = ov_exec.ro_read_path(old) != old and not os.path.exists(ov_exec.ro_read_path(old))
        return o

    def test_the_shadow_writes_reads_renames_and_removes_in_ram(self):
        _, conf, ram, _ = dirs(self)
        put(os.path.join(conf, 'old.json'), '{"k":2}')
        o = self.py_shadow(conf, ram)
        self.assertEqual(o, {'first': True, 'second': False, 'flash_a': False, 'shadow_a': True, 'read_a': {'x': 1}, 'ram_path': True,
                             'repl': True, 'read_a2': None, 'read_b': {'x': 1}, 'rm_b': True, 'read_b2': None, 'rm_b2': False,
                             'flash_old': {'k': 2}, 'rm_old': True, 'old_after': None, 'old_flash': True, 'exists_old': False,
                             'hooks': ['test'], 'ls': ['c.json'], 'read_path_old': True})
        self.assertEqual(sorted(os.listdir(conf)), ['old.json'])  # nothing written to the «flash»
        if LUA:
            _, conf2, ram2, _ = dirs(self)
            put(os.path.join(conf2, 'old.json'), '{"k":2}')
            r = run_lua({'op': 'shadow', 'conf': conf2, 'ram': ram2})
            r = {k: (None if v is None else v) for k, v in r.items() if k not in ('said', 'lines')}
            self.assertEqual(r, o)
            self.assertEqual(sorted(os.listdir(conf2)), ['old.json'])

    def test_erofs_on_a_flash_write_enters_the_state_and_never_raises(self):
        _, conf, ram, _ = dirs(self)
        hooks = []
        ov_exec.FLASH_RO.update(on=False, ram=ram, hook=hooks.append)
        real = os.open

        def ro_open(p, flags, *a):
            if str(p).startswith(conf + os.sep) and flags & (os.O_WRONLY | os.O_RDWR):
                raise OSError(30, 'Read-only file system', p)
            return real(p, flags, *a)
        with mock.patch.object(os, 'open', ro_open):
            ov_exec.write_json(os.path.join(conf, 'mode.json'), {'mode': 'restoring'}, sync=True)
            self.assertEqual((ov_exec.FLASH_RO['on'], hooks), (True, ['write']))
            self.assertEqual(ov_exec.read_json(os.path.join(conf, 'mode.json')), {'mode': 'restoring'})
            ov_exec.write_json(os.path.join(ram, 'r.json'), {'a': 1}, sync=False)  # RAM: as before
            ov_exec.FLASH_RO.update(on=False, ram=None)
            with self.assertRaises(OSError):  # no RAM dir set: raised as before (a tool, a test)
                ov_exec.write_json(os.path.join(conf, 'x.json'), {'a': 1}, sync=True)
        self.assertEqual(os.listdir(conf), [])
        if LUA:
            _, conf2, ram2, _ = dirs(self)
            r = run_lua({'op': 'erofs', 'conf': conf2, 'ram': ram2})
            self.assertEqual((r['ok'], r['on'], r['hooks'], r['read'], r['ram_ok'], r['no_ram_ok'], r['no_ram_err']),
                             (True, True, ['write'], {'mode': 'restoring'}, True, False, True))
            self.assertEqual(os.listdir(conf2), [])


    def test_critic107_m2_a_write_into_a_directory_that_cannot_be_created(self):
        # critic 107 MEDIUM-2: the Lua twin's `mkdir -p` failed silently on a read-only flash, io.open then said «No such file or
        # directory» (not EROFS) and the error crashed the daemon's tick; py's makedirs raised EROFS -> the RAM shadow. Now both decide
        # alike: EROFS, or the directory missing and /overlay read-only in the mount table (here: a file stands where the directory goes)
        for table, want in ((RO, True), (RW, False)):
            with self.subTest(ro=want):
                _, conf, ram, mounts = dirs(self)
                put(mounts, table)
                put(os.path.join(conf, 'sub'), 'not a directory')
                path = os.path.join(conf, 'sub', 'x.json')
                ov_exec.MOUNTS = mounts
                hooks = []
                ov_exec.FLASH_RO.update(on=False, ram=ram, hook=hooks.append)
                try:
                    ov_exec.write_json(path, {'x': 1}, sync=True)
                    o = {'ok': True, 'read': ov_exec.read_json(path)}
                except OSError:
                    o = {'ok': False, 'read': None}
                o.update(on=ov_exec.FLASH_RO['on'], hooks=hooks)
                self.assertEqual(o, {'ok': want, 'read': {'x': 1} if want else None, 'on': want, 'hooks': ['write'] if want else []})
                if LUA:
                    _, conf2, ram2, mounts2 = dirs(self)
                    put(mounts2, table)
                    put(os.path.join(conf2, 'sub'), 'not a directory')
                    r = run_lua({'op': 'missing-dir', 'path': os.path.join(conf2, 'sub', 'x.json'), 'ram': ram2, 'mounts': mounts2})
                    self.assertEqual((r['ok'], r['read'] or None, r['on'], r['hooks']), (o['ok'], o['read'], o['on'], o['hooks']), r['err'])
        # `mkdir -p` itself says «Read-only file system» (the mount table still rw): the Lua twin reads its errno text, py gets EROFS
        _, conf, ram, mounts = dirs(self)
        put(mounts, RW)
        ov_exec.MOUNTS = mounts
        ov_exec.FLASH_RO.update(on=False, ram=ram, hook=None)
        real = os.makedirs

        def ro_makedirs(d, *a, **k):
            if str(d).startswith(conf):
                raise OSError(30, 'Read-only file system', d)
            return real(d, *a, **k)
        with mock.patch.object(os, 'makedirs', ro_makedirs):
            ov_exec.write_json(os.path.join(conf, 'new', 'x.json'), {'x': 1}, sync=True)
        self.assertEqual((ov_exec.FLASH_RO['on'], ov_exec.read_json(os.path.join(conf, 'new', 'x.json'))), (True, {'x': 1}))
        if LUA:
            _, conf2, ram2, mounts2 = dirs(self)
            put(mounts2, RW)
            put(os.path.join(conf2, 'new'), 'not a directory')  # mkdir -p fails; its (stubbed) text names EROFS
            r = run_lua({'op': 'missing-dir', 'path': os.path.join(conf2, 'new', 'x.json'), 'ram': ram2, 'mounts': mounts2, 'popen': True})
            self.assertEqual((r['ok'], r['on'], r['read']), (True, True, {'x': 1}), r['err'])

    def test_critic107_low_ro_said_and_the_shadow_copy_mode(self):
        d, conf, ram, _ = dirs(self)
        paths = [os.path.join(d, 'no-ram-dir', 'x'), ram, ram]  # another mkdir error says it (py); the second process is silent
        got = [ov_exec.ro_said(p) for p in paths]
        self.assertEqual(got, [True, True, False])
        put(os.path.join(conf, 'a.json'), '{"a":1}')
        ov_exec.FLASH_RO.update(on=True, ram=ram, hook=None)
        self.assertTrue(ov_exec.replace_durable(os.path.join(conf, 'a.json'), os.path.join(conf, 'b.json')))
        mode = '%o' % (os.stat(ov_exec.ro_path(os.path.join(conf, 'b.json'))).st_mode & 0o777)
        self.assertEqual(mode, '600')
        if LUA:
            d2, conf2, ram2, _ = dirs(self)
            r = run_lua({'op': 'said', 'paths': [os.path.join(d2, 'no-ram-dir', 'x'), ram2, ram2]})
            self.assertEqual(r['got'], got)
            put(os.path.join(conf2, 'a.json'), '{"a":1}')
            r = run_lua({'op': 'ro-replace', 'conf': conf2, 'ram': ram2})
            self.assertEqual((r['repl'], r['mode']), (True, mode))

    def test_critic107_low_net_mode_is_an_object_in_both_twins(self):
        _, conf, ram, _ = dirs(self)
        put(os.path.join(conf, 'settings.json'), '{"net_mode":["br-guest"]}')
        app = ov_main.App(conf, ram, out=lambda x: None)
        self.assertEqual(app.settings['net_mode'], {})  # an array is ignored: the default object
        if LUA:
            _, conf2, ram2, _ = dirs(self)
            put(os.path.join(conf2, 'settings.json'), '{"net_mode":["br-guest"]}')
            r = run_lua({'op': 'netmode', 'conf': conf2, 'ram': ram2, 'raw': '{"net_mode":{},"tick":7}'})
            self.assertEqual(r['keys'], 0)
            self.assertNotIn('"net_mode":[]', r['text'])
            s = json.loads(r['text'])
            self.assertEqual((s.get('net_mode', {}), s['tick'], s['hold_gl']), ({}, 7, True))


class Degraded(Reset):
    def app(self, conf, ram, said):
        a = ov_main.App(conf, ram, out=said.append)
        a.ctx.run = lambda argv, *x, **k: (0, '', '')
        return a

    def test_the_mount_table_ro_says_388_once_and_refuses_the_return_and_the_enable(self):
        _, conf, ram, mounts = dirs(self)
        put(mounts, RO)
        put(os.path.join(conf, 'mode.json'), '{"mode":"on"}')
        ov_exec.MOUNTS = mounts
        said = []
        app = self.app(conf, ram, said)
        o = {'ro': app.flash_ro(), 'view': app.flash_ro_view()}
        app2 = self.app(conf, ram, said)  # another process of the boot: the RAM mark, silent
        o['ro2'] = app2.flash_ro()
        o['restore'] = app2.restore('watchdog')
        o['enable'], o['start'] = app2.enable_check()
        o['enable0'] = app2.cmd_enable()
        o['mode'] = ov_exec.read_json(os.path.join(conf, 'mode.json'))['mode']
        n = ov_exec.read_json(os.path.join(ram, 'notices.json'))
        o['kinds'] = ['%s:%s' % (x['kind'], x['reason']) for x in n['items']]
        codes = [x.split()[0] for x in said]
        self.assertEqual(o, {'ro': True, 'view': {'why': 'mount', 't': o['view']['t']}, 'ro2': True, 'restore': C('OWN-FLASH-RO-REFUSED'),
                             'enable': C('OWN-FLASH-RO-REFUSED'), 'start': False, 'enable0': C('OWN-FLASH-RO-REFUSED'), 'mode': 'on',
                             'kinds': ['flash-ro:mount']})
        # the enable's check and its worker in ONE process: the refusal is said once (critic M-2: once per action and reason)
        self.assertEqual(codes, [C('OWN-FLASH-RO')] + [C('OWN-FLASH-RO-REFUSED')] * 2)
        self.assertIn('why=mount', said[0])
        self.assertIn('action=return-gl', said[1])
        self.assertIn('reason=watchdog', said[1])
        self.assertEqual(sorted(os.listdir(conf)), ['mode.json'])  # the flash untouched
        if LUA:
            _, conf2, ram2, mounts2 = dirs(self)
            put(mounts2, RO)
            put(os.path.join(conf2, 'mode.json'), '{"mode":"on"}')
            r = run_lua({'op': 'app', 'conf': conf2, 'ram': ram2, 'mounts': mounts2})
            self.assertEqual((r['ro'], r['view']['why'], r['ro2'], r['restore'], r['enable'], r['start'], r['enable0'], r['mode'], r['kinds']),
                             (True, 'mount', True, o['restore'], o['enable'], False, o['enable0'], 'on', o['kinds']))
            self.assertEqual(r['said'], codes)
            self.assertEqual(sorted(os.listdir(conf2)), ['mode.json'])

    def test_a_writable_mount_table_changes_nothing(self):
        _, conf, ram, mounts = dirs(self)
        put(mounts, RW)
        ov_exec.MOUNTS = mounts
        said = []
        app = self.app(conf, ram, said)
        self.assertEqual((app.flash_ro(), app.flash_ro_view(), said), (False, None, []))
        app.set_mode('on')
        self.assertTrue(os.path.exists(os.path.join(conf, 'mode.json')))

    def test_erofs_met_by_a_write_of_the_app(self):
        _, conf, ram, mounts = dirs(self)
        put(mounts, RW)
        ov_exec.MOUNTS = mounts
        said = []
        app = self.app(conf, ram, said)
        real = os.open

        def ro_open(p, flags, *a):
            if str(p).startswith(conf + os.sep) and flags & (os.O_WRONLY | os.O_RDWR):
                raise OSError(30, 'Read-only file system', p)
            return real(p, flags, *a)
        with mock.patch.object(os, 'open', ro_open):
            o = {'ro0': app.flash_ro()}
            app.set_mode('restoring')
            o.update(mode=app.mode(), flash=os.path.exists(os.path.join(conf, 'mode.json')), ro=app.flash_ro())
            app.set_mode('on')
            o.update(mode2=app.mode(), mark=ov_exec.read_json(os.path.join(ram, 'flash-ro.json'))['why'])
        self.assertEqual(o, {'ro0': False, 'mode': 'restoring', 'flash': False, 'ro': True, 'mode2': 'on', 'mark': 'write'})
        self.assertEqual([x.split()[0] for x in said], [C('OWN-FLASH-RO')])
        if LUA:
            _, conf2, ram2, mounts2 = dirs(self)
            put(mounts2, RW)
            r = run_lua({'op': 'write', 'conf': conf2, 'ram': ram2, 'mounts': mounts2})
            self.assertEqual((r['ro0'], r['mode'], r['flash'], r['ro'], r['mode2'], r['mark']), (False, 'restoring', None, True, 'on', 'write'))
            self.assertEqual(r['said'], [C('OWN-FLASH-RO')])

    def test_the_daemon_with_a_transition_it_cannot_finish_stays_alive(self):
        _, conf, ram, mounts = dirs(self)
        put(mounts, RO)
        put(os.path.join(conf, 'mode.json'), '{"mode":"enabling"}')
        ov_exec.MOUNTS = mounts
        said = []
        app = self.app(conf, ram, said)
        beats, sleeps = [], []
        app.heartbeat = lambda ready=False: beats.append(ready)

        def sleep(s):
            sleeps.append(s)
            if len(sleeps) >= 3:
                raise RuntimeError('stop-here')
        app.ctx.sleep = sleep
        with self.assertRaises(RuntimeError):
            app.flash_ro_idle()
        self.assertEqual((len(beats), sleeps), (4, [max(min(app.settings['tick'], 10), 1)] * 3))  # the first round checks GL's VPN
        ov_exec.write_json(os.path.join(conf, 'mode.json'), {'mode': 'off'}, sync=True)  # the shadow
        app.ctx.sleep = lambda s: self.fail('no sleep once the mode reads off')
        self.assertEqual(app.flash_ro_idle(), C('OWN-FLASH-RO'))
        if LUA:
            _, conf2, ram2, mounts2 = dirs(self)
            put(mounts2, RO)
            put(os.path.join(conf2, 'mode.json'), '{"mode":"enabling"}')
            r = run_lua({'op': 'idle', 'conf': conf2, 'ram': ram2, 'mounts': mounts2})
            self.assertEqual((r['err'], r['beats'], r['code']), ('stop-here', 4, C('OWN-FLASH-RO')))

    NET = "network.wgclient2=interface\nnetwork.wgclient2.proto='wgclient'\nnetwork.wgclient2.auto='1'\n"

    def py_release(self, conf, ram, answer, said):
        app = self.app(conf, ram, said)
        hold = ov_plan.gl_hold_cmd(['wgclient2'], app.settings['probe_targets'])
        runs = []

        def run(argv, *x, **k):
            runs.append(argv)
            if argv == ['uci', '-q', 'show', 'network']:
                return 0, self.NET, ''
            if argv == hold:
                return 0, answer, ''
            return 0, '', ''
        app.ctx.run = run
        return app, runs, hold

    def test_m1_an_interrupted_transition_ends_in_ram_when_gl_vpn_answers(self):
        # critic M-1: mode enabling on a read-only flash, GL's VPN does not answer -> 389 once (the watchdog's repeated return says
        # nothing new), the block stays; GL's VPN answers -> the RAM-only end: ours removed, mode off in the shadow, VPN-OWN-230 flash=ro
        _, conf, ram, mounts = dirs(self)
        put(mounts, RO)
        put(os.path.join(conf, 'mode.json'), '{"mode":"enabling"}')
        ov_exec.MOUNTS = mounts
        said = []
        app, runs, hold = self.py_release(conf, ram, 'ready=- miss=wgclient2:down\n', said)
        o = {'w1': app.restore('watchdog'), 'w2': app.restore('watchdog'), 'mode1': app.mode()}
        app2, runs2, _ = self.py_release(conf, ram, 'ready=wgclient2 miss=\n', said)
        o.update(owner=app2.restore('owner'), mode2=app2.mode(), flash=json.loads(Path(conf, 'mode.json').read_text())['mode'])
        codes = [x.split()[0] for x in said]
        self.assertEqual(o, {'w1': C('OWN-FLASH-RO-REFUSED'), 'w2': C('OWN-FLASH-RO-REFUSED'), 'mode1': 'enabling',
                             'owner': C('OWN-GL-HOLD-CONFIRMED'), 'mode2': 'off', 'flash': 'enabling'})
        self.assertEqual(codes, [C('OWN-FLASH-RO'), C('OWN-FLASH-RO-REFUSED'), C('OWN-GL-HOLD-CONFIRMED')])
        self.assertIn('flash=ro', said[-1])
        self.assertIn(hold, runs2)
        if LUA:
            _, conf2, ram2, mounts2 = dirs(self)
            put(mounts2, RO)
            put(os.path.join(conf2, 'mode.json'), '{"mode":"enabling"}')
            r = run_lua({'op': 'release', 'conf': conf2, 'ram': ram2, 'mounts': mounts2, 'net': self.NET, 'devs': ['wgclient2']})
            self.assertEqual((r['w1'], r['w2'], r['mode1'], r['owner'], r['mode2'], r['flash']),
                             (o['w1'], o['w2'], 'enabling', o['owner'], 'off', 'enabling'))
            self.assertEqual(r['said'], codes)

    # critic 107 HIGH-1: the RAM-only end lifts the block only when nothing of GL is left taken (stand -105 E4: the cut inside the hand-off)
    COPY = {'schema': 1, 'clients': [{'iface': 'wgclient2', 'auto': '1'}], 'links': [], 'up': ['wgclient2'], 'hotplug': True}
    H1 = [('clean', None), ('fwrule', 'records'), ('hotplug-parked', 'marks,hotplug'), ('hotplug-gone', 'hotplug'), ('auto0', 'auto'),
          ('no-copy-hotplug-gone', 'hotplug'), ('no-copy-clean', None)]

    def h1_fixture(self, state):
        """-> conf, ram, mounts, root, net: mode enabling on a read-only flash, GL's VPN answers; the state of GL the cut left."""
        d, conf, ram, mounts = dirs(self)
        put(mounts, RO)
        put(os.path.join(conf, 'mode.json'), '{"mode":"enabling"}')
        root = os.path.join(d, 'root')
        os.makedirs(os.path.join(root, 'etc', 'rc.d'))
        if not state.startswith('no-copy'):
            put(os.path.join(conf, 'gl-backup.json'), json.dumps(self.COPY))
        else:
            put(root + ov_plan.GL_RTP, '')  # GL's VPN machinery is on the firmware
        if not state.startswith('hotplug') and state != 'no-copy-hotplug-gone':
            put(root + ov_plan.GL_HOTPLUG, 'GL failover\n')
        if state == 'fwrule':  # the hand-off switched GL's fw3 kill switch off (its record), auto=0 not written yet
            put(root + ov_plan.GL_FULL_DIR + '/fw-rules', 'explict_vpn_drop_wan_leaked 1\n')
        if state == 'hotplug-parked':
            put(root + ov_plan.GL_NEUTRAL, 'GL failover\n')
        net = self.NET.replace("auto='1'", "auto='0'") if state == 'auto0' else self.NET
        return conf, ram, mounts, root, net

    def test_h1_the_ram_only_end_never_lifts_the_block_while_gl_is_taken(self):
        for state, gl in self.H1:
            with self.subTest(state=state):
                conf, ram, mounts, root, net = self.h1_fixture(state)
                ov_exec.MOUNTS = mounts
                said = []
                app, runs, hold = self.py_release(conf, ram, 'ready=wgclient2 miss=\n', said)
                app.root = root
                real = app.ctx.run
                app.ctx.run = lambda argv, *x, **k: (0, net, '') if argv == ['uci', '-q', 'show', 'network'] else real(argv, *x, **k)
                o = {'owner': app.restore('owner'), 'idle': app.flash_ro_release('flash-ro-enabling'), 'mode': app.mode()}
                if gl is None:
                    self.assertEqual((o['owner'], o['mode']), (C('OWN-GL-HOLD-CONFIRMED'), 'off'))
                    self.assertIn(hold, runs)
                else:
                    self.assertEqual(o, {'owner': C('OWN-FLASH-RO-REFUSED'), 'idle': None, 'mode': 'enabling'})
                    self.assertNotIn(hold, runs)  # GL's VPN is never even asked: the block stays
                    refused = [x for x in said if x.startswith(C('OWN-FLASH-RO-REFUSED'))]
                    self.assertEqual(len(refused), 2)  # once for the owner, once for the idle daemon's reason
                    self.assertIn('gl=' + gl, refused[0])
                    self.assertIn('reason=owner', refused[0])
                self.assertEqual(ov_plan.gl_ro_taken(None, {}, [], [], False), [])
                if LUA:
                    c2, r2, m2, root2, net2 = self.h1_fixture(state)
                    r = run_lua({'op': 'taken', 'conf': c2, 'ram': r2, 'mounts': m2, 'root': root2, 'net': net2, 'devs': ['wgclient2']})
                    self.assertEqual((r['owner'], r['idle'], r['mode']), (o['owner'], o['idle'], o['mode']))
                    self.assertEqual(r['said'], [x.split()[0] for x in said])
                    self.assertEqual([x for x in r['lines'] if x.startswith(C('OWN-FLASH-RO-REFUSED'))],
                                     [x for x in said if x.startswith(C('OWN-FLASH-RO-REFUSED'))])

    def test_x1_owner_saves_are_refused_on_a_read_only_flash(self):
        # Nano integ107 X1: a setting, an edit of the copy, a lane list, «Обновить из GL» / «Заменить копию из GL» and the confirmation
        # went silently to the RAM shadow and answered «saved» - lost at the next reboot. Now VPN-OWN-389 reason=owner-write, nothing changed
        _, conf, ram, mounts = dirs(self)
        put(mounts, RO)
        put(os.path.join(conf, 'mode.json'), '{"mode":"off"}')
        put(os.path.join(conf, 'settings.json'), '{"tick":7}')
        ov_exec.MOUNTS = mounts
        said = []
        app = self.app(conf, ram, said)
        o = {'setting': app.cmd_setting('set:hold_gl', '1'),
             'edit': app.cmd_edit({'base': 0, 'rid': 'rid-0001', 'ops': [{'op': 'move'}]}),
             'lane': list(app.cmd_lane_put('video', 0, 'example.com\n')), 'lane_gl': list(app.cmd_lane_gl('video', 0)),
             'refresh': app.cmd_import('refresh'), 'replace': app.cmd_import('replace'), 'import': app.cmd_import(),
             'confirm': app.cmd_mode('confirm', str(ov_main.ov_mode.WARNING_VERSION)),
             'rpc': app.rpc('ownvpn', json.dumps({'action': 'set:hold_gl', 'version': 1}))}
        o['rpc'] = {k: o['rpc'].get(k) for k in ('done', 'code', 'applies')}
        o['edit'] = {k: o['edit'].get(k) for k in ('done', 'code', 'why')}
        R389 = C('OWN-FLASH-RO-REFUSED')
        self.assertEqual(o, {'setting': R389, 'edit': {'done': False, 'code': R389, 'why': 'flash-ro'}, 'lane': [R389, 'flash-ro', None],
                             'lane_gl': [R389, 'flash-ro', None], 'refresh': R389, 'replace': R389, 'import': R389, 'confirm': R389,
                             'rpc': {'done': False, 'code': R389, 'applies': None}})
        refused = [x for x in said if x.startswith(R389)]
        self.assertTrue(all('reason=owner-write' in x for x in refused))
        self.assertEqual(sorted(x.split('action=')[1].split()[0] for x in refused),
                         ['confirm', 'edit', 'import-import', 'import-refresh', 'import-replace', 'lane-list', 'setting'])
        self.assertEqual(json.loads(Path(conf, 'settings.json').read_text()), {'tick': 7})  # the flash file as it was
        self.assertFalse(os.path.exists(os.path.join(ram, 'flash-ro', conf.lstrip('/'), 'settings.json')))  # nothing in the shadow either
        self.assertEqual(sorted(os.listdir(conf)), ['mode.json', 'settings.json'])
        if LUA:
            _, conf2, ram2, mounts2 = dirs(self)
            put(mounts2, RO)
            put(os.path.join(conf2, 'mode.json'), '{"mode":"off"}')
            put(os.path.join(conf2, 'settings.json'), '{"tick":7}')
            r = run_lua({'op': 'owner-writes', 'conf': conf2, 'ram': ram2, 'mounts': mounts2,
                         'version': str(ov_main.ov_mode.WARNING_VERSION)})
            r['lane'] = [None if x is None else x for x in r['lane']][:2] + [None]
            r['lane_gl'] = [None if x is None else x for x in r['lane_gl']][:2] + [None]
            self.assertEqual({k: r[k] for k in o}, o)
            self.assertEqual([x for x in r['lines'] if x.startswith(R389)], refused)
            self.assertEqual(json.loads(Path(conf2, 'settings.json').read_text()), {'tick': 7})
            self.assertFalse(os.path.exists(os.path.join(ram2, 'flash-ro', conf2.lstrip('/'), 'settings.json')))

    def test_m2_the_automatic_returns_of_a_running_mode_say_389_once(self):
        _, conf, ram, mounts = dirs(self)
        put(mounts, RO)
        put(os.path.join(conf, 'mode.json'), '{"mode":"on"}')
        ov_exec.MOUNTS = mounts
        said = []
        app, runs, hold = self.py_release(conf, ram, 'ready=wgclient2 miss=\n', said)
        got = [app.restore(r) for r in ('setting-off', 'setting-off', 'tick-gate', 'all-dead-setting', 'setting-off')]
        self.assertEqual(got, [C('OWN-FLASH-RO-REFUSED')] * 5)
        self.assertEqual([x.split()[0] for x in said], [C('OWN-FLASH-RO')] + [C('OWN-FLASH-RO-REFUSED')] * 3)
        self.assertNotIn(hold, runs)  # a running mode never checks GL for an automatic return (its clients are ours: off)
        self.assertEqual(app.mode(), 'on')
        src = (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        lua = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        self.assertEqual(src.count("C('OWN-FLASH-RO-REFUSED')"), 4)  # the refusal + the three callers that go on walking
        self.assertEqual(lua.count("C('OWN-FLASH-RO-REFUSED')"), 4)

    def test_m3_a_new_process_reads_the_shadow_from_its_first_line(self):
        # critic M-3: the settings saved on a read-only flash, a removed GL copy, a hold mark - a second process of the boot sees them
        _, conf, ram, mounts = dirs(self)
        put(mounts, RO)
        put(os.path.join(conf, 'gl-backup.json'), '{"schema":1}')
        ov_exec.MOUNTS = mounts
        said = []
        app = self.app(conf, ram, said)
        ov_exec.write_json(app.p('settings.json'), {'tick': 7}, sync=True)
        ov_exec.remove_durable(app.p('gl-backup.json'))
        ov_exec.write_json(app.p(app.HOLD_FILE), {'devs': []}, sync=True)
        ov_exec.write_json(app.p('mode.json'), {'mode': 'restoring'}, sync=True)
        app2 = self.app(conf, ram, said)
        o = {'tick': app2.settings['tick'], 'holding': app2.holding(), 'copy': app2.gl_backup_any()}
        ov_exec.remove_durable(app.p('mode.json'))
        o['mode'] = app2.mode()  # no mode file and no takeover mark (the copy is gone in the shadow) = off
        self.assertEqual(o, {'tick': 7, 'holding': True, 'copy': False, 'mode': 'off'})
        self.assertEqual(sorted(os.listdir(conf)), ['gl-backup.json'])
        if LUA:
            _, conf2, ram2, mounts2 = dirs(self)
            put(mounts2, RO)
            put(os.path.join(conf2, 'gl-backup.json'), '{"schema":1}')
            r = run_lua({'op': 'shadow-app', 'conf': conf2, 'ram': ram2, 'mounts': mounts2})
            self.assertEqual((r['tick'], r['holding'], r['copy'], r['mode']), (7, True, False, 'off'))

    def test_l8_the_first_process_says_388(self):
        _, conf, ram, mounts = dirs(self)
        self.assertTrue(ov_exec.ro_said(ram))
        self.assertFalse(ov_exec.ro_said(ram))
        put(mounts, RO)
        ov_exec.MOUNTS = mounts
        said = []
        self.app(conf, ram, said)  # the mark of another process that found it at the same moment: silent
        self.assertEqual(said, [])

    def test_the_notice_kind_and_the_telegram_text(self):
        self.assertEqual(ov_main.App.notice_kind(C('OWN-FLASH-RO'), [['why', 'write'], ['mode', 'on']]), ('flash-ro', 'write'))
        self.assertEqual(ov_main.App.notice_kind(C('OWN-FLASH-RO-REFUSED'), [['action', 'enable']]), (None, None))
        sys.path.insert(0, str(PKG.parent / 'homensai-vpn'))
        import telegram_report as T
        for lang in ('en', 'ru'):
            text = T.ownvpn_text({'kind': 'flash-ro', 'key': 'OWN-FLASH-RO', 'reason': 'mount', 't': 1, 'n': 1}, lang)
            self.assertIn('VPN-OWN-388', text)  # a13-149 texts: the repair steps by their code, the how in plain words
            self.assertIn('install the same router firmware again keeping the settings' if lang == 'en' else 'установите ту же прошивку роутера заново с сохранением настроек', text)
            self.assertIn('found by a check' if lang == 'en' else 'обнаружено проверкой', text)
        self.assertIn('flash-ro', T.OWNVPN_IMPORTANT)


@unittest.skipUnless(shutil.which('node'), 'node not installed (the PC runs it)')
class Page(unittest.TestCase):
    JS = r'''
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const root=process.argv[1];const box={};vm.createContext(box);
vm.runInContext(fs.readFileSync(path.join(root,'ui/ownvpn_data.js'),'utf8')+'\n'+fs.readFileSync(path.join(root,'ui/ownvpn.js'),'utf8')+
  '\nthis.ovCreate=ovCreate;',box);
const esc=v=>String(v).replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
const FC={setting:true,consent:1,warning_version:1,allowed:true,code:null};
for(const lang of ['ru','en']){
  const t=(ru,en)=>lang==='ru'?ru:en;const ov=box.ovCreate({t,esc});
  const h=ov.html({full_control:FC,mode:'on',flash_ro:{why:'write',t:12.5}});
  assert(h.includes('data-ov-flash-ro="write"')&&h.includes('005-015-388')&&h.includes('VPN-OWN-389'),lang+' the banner with its codes');
  assert(!ov.html({full_control:FC,mode:'on',flash_ro:null}).includes('data-ov-flash-ro'),lang+' no banner on a writable flash');
}
console.log('PAGE OK');
'''

    def test_the_page_shows_the_read_only_flash(self):
        r = subprocess.run(['node', '-e', self.JS, str(HERE.parent.parent)], capture_output=True, text=True, timeout=60)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, 'PAGE OK'), r.stderr[-1500:])


# --------------------------------------------------------------------------------------------------------------------- 3 the watchdog
@unittest.skipUnless(SH, 'sh not installed')
class WatchdogRo(unittest.TestCase):
    setUp, stub, put, read, uptime, wd, wait_log = (Watchdog.setUp, Watchdog.stub, Watchdog.put, Watchdog.read, Watchdog.uptime, Watchdog.wd,
                                                     Watchdog.wait_log)

    def ro(self):
        with open(os.path.join(self.proc, 'mounts'), 'w') as f:
            f.write(RO)

    def test_a_crash_loop_on_a_read_only_flash_never_returns_to_gl(self):
        self.ro()
        self.put('daemon.starts', '950 980 1005\n', ram=True)
        self.assertIn('strike=1 why=crashloop', self.wd())
        out = self.wd()
        self.assertNotIn('CMD restore', out)
        self.assertIn('VPN-OWN-057 watchdog=flash-ro-keep why=crashloop', out)
        self.assertIn('VPN-OWN-388 watchdog=flash-ro broken=crashloop action=keep', out)
        self.assertIn('VPN-OWN-355 watchdog=rearm n=1 why=flash-ro', out)
        self.assertTrue(self.wait_log('init start'))
        # the system log once per boot, later passes on stdout only
        self.put('watchdog.strikes', '1', ram=True)
        self.uptime(1070.5)
        self.assertIn('VPN-OWN-388 watchdog=flash-ro', self.wd())
        self.assertEqual(self.read(self.log).count('VPN-OWN-388'), 1)

    def test_the_module_mark_alone_is_enough(self):
        self.put('flash-ro.json', {'t': 1, 'why': 'write'}, ram=True)
        self.put('watchdog.strikes', '1', ram=True)
        out = self.wd()
        self.assertNotIn('CMD restore', out)
        self.assertIn('watchdog=flash-ro broken=no-daemon action=keep', out)

    def test_an_interrupted_transition_is_not_recovered_on_a_read_only_flash(self):
        self.ro()
        for mode in ('enabling', 'restoring', 'unknown'):
            self.put('mode.json', {'mode': mode} if mode != 'unknown' else 'x')
            self.put('watchdog.strikes', '1', ram=True)
            out = self.wd()
            self.assertNotIn('CMD recover', out)
            self.assertIn('VPN-OWN-388 watchdog=flash-ro mode=%s action=none' % mode, out)

    def test_the_watchdog_reads_the_shadow_of_the_mode(self):
        # critic M-3: the module ended the return in RAM (mode off in the shadow); the flash still says on - the watchdog follows the shadow
        self.ro()
        self.put('flash-ro.json', {'t': 1, 'why': 'mount'}, ram=True)
        sh = os.path.join(self.ram, 'flash-ro', self.conf.lstrip('/'))
        os.makedirs(sh)
        with open(os.path.join(sh, 'mode.json'), 'w') as f:
            f.write('{"mode":"off"}')
        self.assertIn('watchdog=idle mode=not-on', self.wd())
        os.remove(os.path.join(sh, 'mode.json'))
        open(os.path.join(sh, 'mode.json.ro-gone'), 'w').close()
        self.assertIn('watchdog=idle mode=not-on', self.wd())  # removed in the shadow, no takeover mark = off

    def test_a_writable_flash_returns_as_before(self):
        with open(os.path.join(self.proc, 'mounts'), 'w') as f:
            f.write(RW)
        self.put('watchdog.strikes', '1', ram=True)
        self.assertIn('CMD restore watchdog', self.wd())


if __name__ == '__main__':
    unittest.main()
