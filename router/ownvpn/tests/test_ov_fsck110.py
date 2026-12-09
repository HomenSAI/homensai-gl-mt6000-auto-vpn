# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, 30.11 (a12-110; owner 30.11 ~12:30): a DIRTY exFAT stick of ours is repaired BEFORE the module takes it (both twins).
After a power cut GL's mountd mounts the stick (exFAT, label HSLOGS) read-write and the kernel says «Volume was not properly unmounted.
Some data may be corrupt. Please run fsck.»; the module took it anyway. Now the writer (never the daemon) checks it first. «Dirty» =
the exFAT VolumeDirty flag of the boot sector (critic -110 B: the boot-mount line is printed before the daemon's /dev/kmsg reader opens;
one reader, never a `dmesg` process) or a dirty kernel line of that partition the daemon's reader saw (a stick plugged in later):
  FK-1  shared unit cases (kmsg_dev, exfat_dirty, fsck_clean, fsck_rc)
  FK-2  a dirty stick + fsck.exfat present -> unmounted first (plain umount), the check started on an UNMOUNTED partition, the logs stay
        on the router (why=checking), `block mount` at its end, 431 why=done rc seconds, then the stick (at its new path) is taken
  FK-3  no fsck.exfat -> 431 why=tool once, taken as before; no dirty line and a clean boot sector -> nothing at all
  FK-4  never on a mounted file system: a busy unmount -> 431 why=busy, no check; the stick IN USE is never unmounted (a dirty line of it
        later = the kernel finding 402 with its partition only); a stick without our label is never touched
  FK-5  critic -110 M-2 (replaces B): the boot-sector VolumeDirty flag ALONE never starts the check (a driver may set it while mounted);
        this boot's kernel log read once from its start (/dev/kmsg records) with the «not properly unmounted» line of the partition +
        the flag starts it (a program that cannot run, rc 126 = why=tool); a clean flag vetoes the boot line; each boot line is used once
  FK-6  a long check: 431 why=long once after 5 minutes, never killed, the daemon never calls the writer hung (no 405 where=hung);
        one kernel line is handled once (no second check of the same line)
  FK-7  01.12 (fix usbfsck; stand -110 04:30, private/fix-a1270/install110/usb-after-fsck-evidence.txt): GL mounts sticks by its mountd
        (/tmp/mountd/disk1_part1; fstab anon_mount=0 - `block mount` mounts nothing) and fsck.exfat -p ended rc=1 with the VolumeDirty
        bit still set -> the stick stayed unmounted (400), mounted again = «not properly unmounted» again -> 402 -> a second check -> 400.
        Now: mounted back exactly the way it was (mount -t exfat -o <its options> <dev> <its mount point>), never `block mount` for a
        mountd path; the bit read after the check (dirty=1) = no further check of that partition in this boot whatever kernel line
        follows (no 431 -> 400 -> 402 loop); a failed mount back = 431 why=nomount once, the stick left to the owner (no retry); a stick
        mounted by block / fstab (/mnt/...) gets `block mount` after the plain tries; a cleared bit (dirty=0) keeps FSCK_MAX
  FK-8  01.12 (coordinator, stand facts): GL's fsck.exfat is relan exfatfsck 1.2.7 (gl-sdk4-nas-exfat; no -p, check only - our -p was
        a usage error, rc 1). The flavour is read once (`fsck.exfat -V`: only exfatprogs prints «exfatprogs version»): no repair = the
        stick is never unmounted, taken as it is, 431 why=norepair dirty=<bit> once per partition per boot (a re-plug with a dirty line =
        nothing more); exfatprogs = the repair path as before
Python is the reference; the Lua twin must answer alike."""
import os
import shutil
import tempfile
import unittest

from test_ov_usb107 import LUA, W0, C, U, _codes, _norm, _setup, app_py, lua

DIRTY = '[    5.120000] exFAT-fs (sda1): Volume was not properly unmounted. Some data may be corrupt. Please run fsck.'
LABELS = '/dev/sda1: UUID="1234-ABCD" LABEL="HSLOGS" VERSION="exfat 1.00" TYPE="exfat"\n'
TOOL = '/usr/sbin/fsck.exfat'
GLOPTS = 'rw,relatime,fmask=0000,dmask=0000,allow_utime=0022,iocharset=utf8,errors=remount-ro'  # GL mountd's exFAT mount (/proc/mounts)
GLM = 'ubi0_1 /overlay ubifs rw 0 0\n/dev/sda1 /tmp/mountd/disk1_part1 exfat %s 0 0\n' % GLOPTS
# critic -110 M-2: this boot's kernel log as /dev/kmsg gives it (one record per read: `pri,seq,usec,flag;message`, continuation lines)
KRING = ('6,330,4900000,-;usb-storage 1-1:1.0: USB Mass Storage device detected\n'
         '4,339,5120000,-;exFAT-fs (sda1): Volume was not properly unmounted. Some data may be corrupt. Please run fsck.\n'
         ' SUBSYSTEM=block\n 6,340,5130000,-;exFAT-fs (sda1): mounted')


def _unit_steps():
    s = [{'op': 'kdev', 'line': x} for x in (DIRTY, '[ 1.0] usb 1-1: new device', '[ 2.0] sd 0:0:0:0: [sdb] Attached', None)]
    sec = '000000' + '4558464154202020' + '00' * 95
    s += [{'op': 'xdirty', 'hex': h} for h in (sec + '02' + '00' * 405, sec + '00' + '00' * 405, sec + '03' + '00' * 405,
                                               '00' * 512, sec + '02')]
    s += [{'op': 'fclean', 'x': x} for x in ({'devs': {'sda1': {'t': 5.12, 'n': 1}, 'bad/x': {'n': 1}, 'sdb1': {'n': 'x'}},
                                              'run': {'dev': '/dev/sda1', 't0': 100, 'long': 1}},
                                             {'devs': [], 'run': {'dev': '/dev/mmcblk0p1', 't0': 1}}, 'damaged', None)]
    s += [{'op': 'frc', 'text': t} for t in ('0\n', '4', ' 1 \n', '', 'x', '1234', None, '-1\n', '126')]
    s += [{'op': 'kring', 'text': t} for t in (KRING, KRING.replace('sda1', 'sdb2') + '\n' + KRING, ' SUBSYSTEM=block\n6,1,1,-;usb 1-1: new', '', None)]
    # fix usbfsck: the kept mount way, the mount check, the remount plan, the kept fields of usb-fsck.json
    s += [{'op': 'mntrec', 'text': GLM, 'dev': '/dev/sda1', 'dir': '/tmp/mountd/disk1_part1'},
          {'op': 'mntrec', 'text': GLM.replace(GLOPTS, 'rw,"x y"'), 'dev': '/dev/sda1', 'dir': '/tmp/mountd/disk1_part1'},
          {'op': 'mntrec', 'text': GLM, 'dev': '/dev/sda1', 'dir': '/tmp/mountd/disk1_part2'},
          {'op': 'mntrec', 'text': '/dev/sda1 /tmp/mountd/a\\040b exfat rw 0 0', 'dev': '/dev/sda1', 'dir': '/tmp/mountd/a b'},
          {'op': 'mntrec', 'text': None, 'dev': '/dev/sda1', 'dir': '/x'}]
    s += [{'op': 'mntat', 'text': GLM, 'dev': '/dev/sda1', 'dir': None}, {'op': 'mntat', 'text': GLM, 'dev': '/dev/sda1', 'dir': '/mnt/sda1'},
          {'op': 'mntat', 'text': GLM, 'dev': '/dev/sda2', 'dir': None}, {'op': 'mntat', 'text': GLM, 'dev': '/dev/sda1', 'dir': '/tmp/mountd/disk1_part1'}]
    s += [{'op': 'rplan', 'dev': '/dev/sda1', 'mnt': {'dir': '/tmp/mountd/disk1_part1', 'fs': 'exfat', 'opts': GLOPTS}},
          {'op': 'rplan', 'dev': '/dev/sda1', 'mnt': {'dir': '/mnt/sda1', 'fs': 'exfat', 'opts': ''}},
          {'op': 'rplan', 'dev': '/dev/sda1', 'mnt': None}]
    s += [{'op': 'fclean', 'x': {'devs': {'sda1': {'n': 1, 'left': 1}, 'sdb1': {'n': 2, 'left': 'yes'}},
                                 'run': {'dev': '/dev/sda1', 't0': 5, 'mnt': {'dir': '/tmp/mountd/disk1_part1', 'fs': 'exfat', 'opts': GLOPTS}}}},
          {'op': 'fclean', 'x': {'devs': {}, 'run': {'dev': '/dev/sda1', 't0': 5, 'mnt': {'dir': '/tmp/../etc', 'fs': 'exfat', 'opts': 'rw'}}}},
          {'op': 'fclean', 'x': {'devs': {}, 'run': {'dev': '/dev/sda1', 't0': 5, 'mnt': {'dir': '/mnt/sda1', 'fs': 'exfat', 'opts': 'rw;reboot'}}}}]
    s += [{'op': 'fkind', 'text': t} for t in ('exfatprogs version : 1.1.3\n', 'exfatfsck 1.2.7\nUsage: fsck.exfat [-V] <device>\n',
                                               '\n', 'exfatfsck 1.3.0\nCopyright (C) 2011-2018  Andrew Nayenko', None)]
    s += [{'op': 'mdplace', 'name': 'sda', 'text': GLM}, {'op': 'mdplace', 'name': 'sdb', 'text': ''},
          {'op': 'mdplace', 'name': 'sda', 'text': '/dev/sda1 /mnt/sda1 exfat rw 0 0\n'},
          {'op': 'mdplace', 'name': 'sda', 'text': '/dev/sda2 /tmp/run/mountd/disk3_part2 ext4 rw 0 0\n'},
          {'op': 'mdparts', 'name': 'sdb', 'root': '/tmp/mountd', 'disk': 'disk2'}]
    return s


def unit_py(steps):
    out = []
    for s in steps:
        op = s['op']
        if op == 'kdev':
            r = U.kmsg_dev(s['line'])
        elif op == 'xdirty':
            r = U.exfat_dirty(bytes.fromhex(s['hex']))
        elif op == 'fclean':
            r = U.fsck_clean(s['x'])
        elif op == 'kring':
            r = U.kring_dirty(s['text'])
        elif op == 'mntrec':
            r = U.mnt_rec(s['text'], s['dev'], s['dir'])
        elif op == 'mntat':
            r = U.mounted_at(s['text'], s['dev'], s['dir'])
        elif op == 'rplan':
            r = U.remount_plan(s['dev'], s['mnt'])
        elif op == 'fkind':
            r = U.fsck_kind(s['text'])
        elif op == 'mdplace':
            r = list(U.mountd_place(s['name'], s['text']))
        elif op == 'mdparts':
            r = U.mountd_parts(s['name'], s['root'], s['disk'])
        else:
            r = U.fsck_rc(s['text'])
        out.append(r)
    return out


class Fk1Unit(unittest.TestCase):
    def test_py(self):
        r = unit_py(_unit_steps())
        self.assertEqual(r[:4], ['sda1', None, 'sdb', None])
        self.assertEqual(r[4:9], [True, False, True, None, None])
        self.assertEqual(r[9], {'devs': {'sda1': {'n': 1}}, 'run': {'dev': '/dev/sda1', 't0': 100, 'long': 1}})
        self.assertEqual(r[10:12], [{'devs': {}, 'run': None}] * 2)
        self.assertEqual(r[13:22], [0, 4, 1, None, None, None, None, -1, 126])
        self.assertEqual(r[22:27], [['sda1'], ['sda1', 'sdb2'], [], [], []])  # critic -110 M-2: the boot log's dirty partitions
        mp = '/tmp/mountd/disk1_part1'
        self.assertEqual(r[27:32], [{'dir': mp, 'fs': 'exfat', 'opts': GLOPTS}, {'dir': mp, 'fs': 'exfat', 'opts': ''}, None, None, None])
        self.assertEqual(r[32:36], [True, False, False, True])
        self.assertEqual(r[36], [['mkdir', '-p', mp], ['mount', '-t', 'exfat', '-o', GLOPTS, '/dev/sda1', mp],
                                 ['mount', '-t', 'exfat', '/dev/sda1', mp]])  # GL mountd's path: never `block mount`
        self.assertEqual(r[37], [['mkdir', '-p', '/mnt/sda1'], ['mount', '-t', 'exfat', '/dev/sda1', '/mnt/sda1'], ['block', 'mount']])
        self.assertEqual(r[38], [['block', 'mount']])  # an older run record without the way
        self.assertEqual(r[39], {'devs': {'sda1': {'n': 1, 'left': 1}, 'sdb1': {'n': 2}},
                                 'run': {'dev': '/dev/sda1', 't0': 5, 'long': 0, 'mnt': {'dir': mp, 'fs': 'exfat', 'opts': GLOPTS}}})
        self.assertEqual(r[40], {'devs': {}, 'run': {'dev': '/dev/sda1', 't0': 5, 'long': 0}})  # '..': the way is dropped
        self.assertEqual(r[41]['run']['mnt'], {'dir': '/mnt/sda1', 'fs': 'exfat', 'opts': ''})  # options not plain: mounted without
        self.assertEqual(r[42:47], ['repair', 'norepair', 'norepair', 'norepair', 'norepair'])  # 01.12: only exfatprogs repairs
        self.assertEqual(r[47:51], [['/tmp/mountd', 'disk1'], ['/tmp/mountd', 'disk2'], ['/tmp/mountd', 'disk1'], ['/tmp/run/mountd', 'disk3']])
        self.assertEqual(r[51], [['/dev/sdb1', 'exfat', '/tmp/mountd/disk2_part1'], ['/dev/sdb2', 'ext4', '/tmp/mountd/disk2_part2']])

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_lua_twin(self):
        steps = _unit_steps()
        py = unit_py(steps)
        lu = lua({'op': 'unit', 'steps': steps})
        for i, (a, b) in enumerate(zip(py, lu)):
            self.assertEqual(_norm(a), _norm(b), 'step %d %s' % (i, steps[i]))


def _line(lines, code, n=0):
    x = [y for y in lines if code in y]
    return x[n] if len(x) > n else ''


class Fk2App(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def cases(self, tag):
        out = {}
        self.sticks = {}

        def env(name, labels=LABELS, fsck=TOOL, kring=None, **k):
            e = _setup(os.path.join(self.d, tag, name))
            if kring is not None:  # critic -110 M-2: this boot's kernel log (read once from its start)
                k['kmsg'] = os.path.join(e['ram'], '..', 'kmsg')
                with open(k['kmsg'], 'w') as f:
                    f.write(kring)
            with open(e['mounts'], 'w') as f:
                f.write('ubi0_1 /overlay ubifs rw 0 0\n/dev/sda1 %s exfat rw,relatime 0 0\n' % e['stick'])
            new = e['stick'] + 'b'  # the path `block mount` gives it again
            remount = 'ubi0_1 /overlay ubifs rw 0 0\n/dev/sda1 %s exfat rw,relatime 0 0\n' % new
            self.sticks[name] = e['stick']
            return dict(e, now=100.0, wall=W0, free=900, labels=labels, fsck=fsck, **k), new, remount
        # FK-2 the stand -109 case: dirty line + the tool
        c, new, remount = env('dirty')
        c['steps'] = [{'op': 'klog', 'lines': [DIRTY]}, {'op': 'tick'}, {'op': 'why'}, {'op': 'spawned'}, {'op': 'runs'}, {'op': 'tick', 'now': 101.0},
                      {'op': 'why'},
                      {'op': 'mkdir', 'path': new}, {'op': 'mounts', 'text': remount}, {'op': 'fsckrc', 'text': '1\n', 'now': 140.0},
                      {'op': 'tick'}, {'op': 'wstate'}, {'op': 'runs'}, {'op': 'fsckfile'}, {'op': 'tick', 'now': 160.0}]
        out['dirty'] = c
        # FK-3 no tool; nothing dirty
        c, _, _ = env('notool', fsck=None)
        c['steps'] = [{'op': 'klog', 'lines': [DIRTY]}, {'op': 'tick'}, {'op': 'runs'}, {'op': 'tick', 'now': 120.0}]
        out['notool'] = c
        c, _, _ = env('clean')
        c['steps'] = [{'op': 'klog', 'lines': ['[ 5.1] exFAT-fs (sda1): mounted']}, {'op': 'bootsec', 'name': 'sda1', 'dirty': False},
                      {'op': 'tick'}, {'op': 'runs'}, {'op': 'spawned'}]
        out['clean'] = c
        # FK-4 busy; in use; not ours
        c, _, _ = env('busy', rcs={'umount': 1})
        c['steps'] = [{'op': 'klog', 'lines': [DIRTY]}, {'op': 'tick'}, {'op': 'spawned'}, {'op': 'runs'}]
        out['busy'] = c
        c, _, _ = env('inuse')
        c['steps'] = [{'op': 'tick'}, {'op': 'flag'},
                      {'op': 'klog', 'lines': [DIRTY.replace('5.120000', '700.000000')], 'now': 700.0}, {'op': 'tick'},
                      {'op': 'tick', 'now': 1100.0}, {'op': 'runs'}, {'op': 'spawned'}]
        out['inuse'] = c
        c, _, _ = env('foreign', labels='/dev/sda1: UUID="1234-ABCD" LABEL="PHOTOS" TYPE="exfat"\n')
        c['steps'] = [{'op': 'klog', 'lines': [DIRTY]}, {'op': 'tick'}, {'op': 'runs'}, {'op': 'spawned'}]
        out['foreign'] = c
        # FK-5 the flag alone: never (critic -110 M-2); the flag + this boot's kernel line: checked once; a clean flag vetoes the line
        c, new, remount = env('flag')
        c['steps'] = [{'op': 'bootsec', 'name': 'sda1', 'dirty': True}, {'op': 'tick'}, {'op': 'why'}, {'op': 'spawned'}, {'op': 'runs'}]
        out['flag'] = c
        c, new, remount = env('flagboot', kring=KRING)
        c['steps'] = [{'op': 'bootsec', 'name': 'sda1', 'dirty': True}, {'op': 'tick'}, {'op': 'why'}, {'op': 'spawned'},
                      {'op': 'fsckrc', 'text': '126\n', 'now': 105.0}, {'op': 'tick'}]  # the program could not run
        out['flagboot'] = c
        c, new, remount = env('bootonce', kring=KRING)  # the line is used once: the flag still set later (our own writes) = no new check
        c['steps'] = [{'op': 'bootsec', 'name': 'sda1', 'dirty': False}, {'op': 'tick'}, {'op': 'why'},
                      {'op': 'bootsec', 'name': 'sda1', 'dirty': True}, {'op': 'mounts', 'text': 'ubi0_1 /overlay ubifs rw 0 0\n', 'now': 130.0},
                      {'op': 'tick'}, {'op': 'mounts', 'text': 'ubi0_1 /overlay ubifs rw 0 0\n/dev/sda1 %s exfat rw,relatime 0 0\n' % self.sticks['bootonce'],
                                       'now': 160.0}, {'op': 'tick'}, {'op': 'spawned'}, {'op': 'runs'}]
        out['bootonce'] = c
        # FK-6 long; the same line once
        c, new, remount = env('long')
        c['steps'] = [{'op': 'klog', 'lines': [DIRTY]}, {'op': 'tick'}, {'op': 'tick', 'now': 300.0}, {'op': 'tick', 'now': 401.0},
                      {'op': 'dtick', 'now': 461.0},
                      {'op': 'tick', 'now': 470.0}, {'op': 'why'}, {'op': 'mkdir', 'path': new}, {'op': 'mounts', 'text': remount},
                      {'op': 'fsckrc', 'text': '0\n', 'now': 900.0}, {'op': 'tick'}, {'op': 'tick', 'now': 1300.0}, {'op': 'spawned'}]
        out['long'] = c
        return out

    def check(self, r):
        a = {k: [[] if x == {} else x for x in v['answers']] for k, v in r.items()}  # Lua: an empty list is {}
        cs = {k: [c for c in _codes(v['lines']) if c >= 'VPN-OWN-396' or c == C('OWN-USB-FSCK')] for k, v in r.items()}
        F, U396 = C('OWN-USB-FSCK'), C('OWN-USB-USED')
        # FK-2
        d = a['dirty'][1:]  # [0] = the klog step
        self.assertEqual(d[0], 'internal')  # not taken: the check runs first
        self.assertEqual(d[1], 'checking')
        self.assertEqual(d[2], [[TOOL, '/dev/sda1', False]])  # started on an UNMOUNTED partition
        self.assertEqual(d[3], [['umount', self.sticks['dirty']]])  # a plain unmount (never -l)
        self.assertEqual(d[5], 'checking')  # still running (the shell's pid alive): never killed
        self.assertEqual(d[9], 'usb')  # the check ended -> block mount -> taken at its new path in the same step
        self.assertEqual(d[10]['dir'], self.sticks['dirty'] + 'b')
        self.assertEqual(d[11], [['umount', self.sticks['dirty']]])  # fix usbfsck: mountd had mounted it again already: no mount, no block mount
        self.assertIsNone(d[12].get('run'))
        self.assertEqual(d[12]['devs']['sda1']['n'], 1)
        self.assertEqual(cs['dirty'], [C('OWN-USB-FSERR'), F, U396])  # the kernel finding (402 kind=dirty dev=/dev/sda1), the check, the take
        ln = _line(r['dirty']['lines'], F)
        for x in ('why=done', 'dev=/dev/sda1', 'rc=1', 'seconds=40'):
            self.assertIn(x, ln)
        # FK-3
        self.assertEqual(a['notool'][1], 'usb')
        self.assertEqual(a['notool'][2], [])
        self.assertEqual(cs['notool'], [C('OWN-USB-FSERR'), F, U396])  # once, then taken as before
        self.assertIn('why=tool', _line(r['notool']['lines'], F))
        self.assertEqual(a['clean'][2:], ['usb', [], []])
        self.assertEqual(cs['clean'], [U396])
        # FK-4
        self.assertEqual(a['busy'][1], 'usb')
        self.assertEqual(a['busy'][2], [])
        self.assertEqual(a['busy'][3], [['umount', self.sticks['busy']]])
        self.assertIn('why=busy', _line(r['busy']['lines'], F))
        self.assertIn('rc=1', _line(r['busy']['lines'], F))
        self.assertEqual(a['inuse'][0], 'usb')
        self.assertEqual(a['inuse'][3:5], ['usb', 'usb'])
        self.assertEqual(a['inuse'][5:], [[], []])  # the stick in use is never unmounted, never checked
        self.assertNotIn(F, cs['inuse'])
        self.assertIn('dev=/dev/sda1', _line(r['inuse']['lines'], C('OWN-USB-FSERR')))  # the kernel finding names its partition
        self.assertIn('kind=dirty', _line(r['inuse']['lines'], C('OWN-USB-FSERR')))
        self.assertEqual(a['foreign'][1:], ['usb', [], []])  # not our label: never touched
        self.assertNotIn(F, cs['foreign'])
        # FK-5 (critic -110 M-2)
        self.assertEqual(a['flag'][1], 'usb')  # the flag alone: taken as before, never unmounted, never checked
        self.assertEqual(a['flag'][3:5], [[], []])
        self.assertNotIn(F, cs['flag'])
        self.assertEqual(a['flagboot'][1:3], ['internal', 'checking'])
        self.assertEqual(a['flagboot'][3], [[TOOL, '/dev/sda1', False]])
        self.assertIn('why=tool', _line(r['flagboot']['lines'], F))  # rc 126: the program could not run
        self.assertIn('rc=126', _line(r['flagboot']['lines'], F))
        self.assertEqual(a['bootonce'][1], 'usb')  # a clean flag vetoes the boot line
        self.assertEqual(a['bootonce'][8:10], [[], []])  # the line was used at the first look: the flag set later = no check
        self.assertNotIn(F, cs['bootonce'])
        # FK-6
        g = a['long'][1:]
        self.assertEqual(g[:5], ['internal'] * 5)
        self.assertEqual(g[5], 'checking')
        self.assertEqual(g[9], 'usb')  # the check ended (never killed) -> block mount -> taken
        self.assertEqual(g[10], 'usb')
        self.assertEqual(len(g[11]), 1)  # the same kernel line is never checked twice
        self.assertEqual([c for c in cs['long'] if c not in (U396, C('OWN-USB-FSERR'))], [F, F])  # long once, done once
        self.assertIn('why=long', _line(r['long']['lines'], F, 0))
        self.assertIn('seconds=301', _line(r['long']['lines'], F, 0))
        self.assertIn('why=done', _line(r['long']['lines'], F, 1))
        self.assertIn('dirty=-', _line(r['long']['lines'], F, 1))  # fix usbfsck: the bit could not be read = left (no new check)
        self.assertNotIn(C('OWN-USB-SLOW'), _codes(r['long']['lines']))  # never «hung» while it checks
        for k, v in r.items():
            self.assertNotIn(C('OWN-USB-INTERNAL'), _codes(v['lines']), k)

    def test_py(self):
        self.check({k: app_py(c) for k, c in self.cases('py').items()})

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_lua_twin(self):
        lu = {k: lua(dict(c, op='app')) for k, c in self.cases('lua').items()}
        self.check(lu)
        py = {k: app_py(c) for k, c in self.cases('lp').items()}
        for k in py:
            self.assertEqual(_codes(py[k]['lines']), _codes(lu[k]['lines']), k)


class Fk7GlRemount(unittest.TestCase):
    """FK-7 (fix usbfsck, stand -110 01.12 04:30): the 431 -> 400 -> 402 -> 431 -> 400 loop of the evidence is gone (both twins)."""
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def cases(self, tag):
        out, self.sticks = {}, {}

        def env(name, fstab=False, **k):
            e = _setup(os.path.join(self.d, tag, name))
            stick = e['stick']
            if fstab:  # mounted by block / fstab (/mnt/sda1), not by GL's mountd
                stick = os.path.join(self.d, tag, name, 'mnt', 'sda1')
                os.makedirs(stick)
                e['roots'] = e['roots'] + [os.path.join(self.d, tag, name, 'mnt') + '/']
                k['blockmount'] = '/dev/sda1 %s exfat rw,noatime 0 0' % stick
            with open(e['mounts'], 'w') as f:
                f.write('ubi0_1 /overlay ubifs rw 0 0\n/dev/sda1 %s exfat %s 0 0\n' % (stick, GLOPTS))
            self.sticks[name] = stick
            bare = 'ubi0_1 /overlay ubifs rw 0 0\n'
            return dict(e, stick=stick, now=100.0, wall=W0, free=900, labels=LABELS, fsck=TOOL, **k), bare + '/dev/sda1 %s exfat %s 0 0\n' % (stick, GLOPTS), bare
        # the stand -110: dirty at the start, fsck.exfat -p rc=1 leaves the bit, GL's `block mount` mounts nothing
        c, plugged, bare = env('stand')
        c['steps'] = [{'op': 'klog', 'lines': [DIRTY]}, {'op': 'tick'}, {'op': 'why'},  # 1 2: checking
                      {'op': 'bootsec', 'name': 'sda1', 'dirty': True}, {'op': 'fsckrc', 'text': '1\n', 'now': 101.0}, {'op': 'tick'},  # 3 4 5
                      {'op': 'wstate'}, {'op': 'runs'}, {'op': 'fsckfile'},  # 6 7 8
                      # our own mount printed «not properly unmounted» again; then the owner pulls the stick and plugs it in (mountd)
                      {'op': 'klog', 'lines': [DIRTY.replace('5.120000', '102.000000')], 'now': 102.0}, {'op': 'tick'},  # 9 10
                      {'op': 'mounts', 'text': bare, 'now': 200.0}, {'op': 'tick'}, {'op': 'why'},  # 11 12 13
                      {'op': 'mounts', 'text': plugged, 'now': 230.0},
                      {'op': 'klog', 'lines': [DIRTY.replace('5.120000', '230.000000')]}, {'op': 'tick'}, {'op': 'tick', 'now': 700.0},  # 14..17
                      {'op': 'spawned'}, {'op': 'fsckfile'}]  # 18 19
        out['stand'] = c
        # the bit cleared by the check: dirty=0, no «left» (a later real power cut may be checked once more: FSCK_MAX)
        c, plugged, bare = env('cleared')
        c['steps'] = [{'op': 'klog', 'lines': [DIRTY]}, {'op': 'tick'}, {'op': 'bootsec', 'name': 'sda1', 'dirty': False},
                      {'op': 'fsckrc', 'text': '1\n', 'now': 101.0}, {'op': 'tick'}, {'op': 'fsckfile'},
                      {'op': 'mounts', 'text': bare, 'now': 200.0}, {'op': 'tick'}, {'op': 'mounts', 'text': plugged, 'now': 230.0},
                      {'op': 'bootsec', 'name': 'sda1', 'dirty': True},
                      {'op': 'klog', 'lines': [DIRTY.replace('5.120000', '230.000000')]}, {'op': 'tick'}, {'op': 'why'}, {'op': 'spawned'}]
        out['cleared'] = c
        # the mount back fails: 431 why=nomount once, never another try, the stick left to the owner
        c, plugged, bare = env('nomount', rcs={'mount': 32})
        c['steps'] = [{'op': 'klog', 'lines': [DIRTY]}, {'op': 'tick'}, {'op': 'bootsec', 'name': 'sda1', 'dirty': True},
                      {'op': 'fsckrc', 'text': '1\n', 'now': 101.0}, {'op': 'tick'}, {'op': 'wstate'}, {'op': 'runs'},
                      {'op': 'tick', 'now': 500.0}, {'op': 'tick', 'now': 900.0}, {'op': 'runs'}, {'op': 'spawned'}]
        out['nomount'] = c
        # a stick mounted by block / fstab: the plain tries fail -> `block mount` (its sections) mounts it
        c, plugged, bare = env('fstab', fstab=True, rcs={'mount': 32})
        c['steps'] = [{'op': 'klog', 'lines': [DIRTY]}, {'op': 'tick'}, {'op': 'bootsec', 'name': 'sda1', 'dirty': False},
                      {'op': 'fsckrc', 'text': '0\n', 'now': 101.0}, {'op': 'tick'}, {'op': 'wstate'}, {'op': 'runs'}]
        out['fstab'] = c
        return out

    def check(self, r):
        a = {k: [[] if x == {} else x for x in v['answers']] for k, v in r.items()}
        F, U396, U400, F402 = C('OWN-USB-FSCK'), C('OWN-USB-USED'), C('OWN-USB-UNSUPPORTED'), C('OWN-USB-FSERR')
        cs = {k: [c for c in _codes(v['lines']) if c in (F, U396, U400, F402)] for k, v in r.items()}
        st = self.sticks['stand']
        s = a['stand']
        self.assertEqual(s[1:3], ['internal', 'checking'])
        self.assertEqual(s[5], 'usb')  # mounted back and taken in the same step (on -110: 400 why=unmounted, left unmounted)
        self.assertEqual(s[6]['dir'], st)  # at its own mountd path again
        self.assertEqual(s[7], [['umount', st], ['mkdir', '-p', st], ['mount', '-t', 'exfat', '-o', GLOPTS, '/dev/sda1', st]])  # never block mount
        self.assertEqual(s[8]['devs'], {'sda1': {'n': 1, 'left': 1}})
        self.assertIsNone(s[8].get('run'))
        self.assertEqual(s[10], 'usb')  # our own mount's kernel line: the stick in use is never unmounted
        self.assertEqual(s[13], 'none')  # pulled out
        self.assertEqual(s[16:18], ['usb', 'usb'])  # plugged in again with a dirty line: taken, no second check (no loop)
        self.assertEqual(len(s[18]), 1)
        self.assertEqual(s[19]['devs'], {'sda1': {'n': 1, 'left': 1}})
        self.assertEqual(cs['stand'].count(F), 1)
        self.assertNotIn(U400, cs['stand'][:cs['stand'].index(U396)])  # never «unmounted» after the check
        ln = _line(r['stand']['lines'], F)
        for x in ('why=done', 'dev=/dev/sda1', 'rc=1', 'seconds=1', 'dirty=1'):
            self.assertIn(x, ln)
        self.assertNotIn('nomount', '\n'.join(r['stand']['lines']))
        # cleared
        c = a['cleared']
        self.assertEqual(c[5]['devs'], {'sda1': {'n': 1}})
        self.assertIn('dirty=0', _line(r['cleared']['lines'], F))
        self.assertEqual(c[12], 'checking')  # a new real dirty line later: checked once more (FSCK_MAX 2)
        self.assertEqual(len(c[13]), 2)
        # nomount
        n = a['nomount']
        sn = self.sticks['nomount']
        self.assertNotEqual(n[5]['target'], 'usb')
        self.assertEqual(n[6], [['umount', sn], ['mkdir', '-p', sn], ['mount', '-t', 'exfat', '-o', GLOPTS, '/dev/sda1', sn],
                                ['mount', '-t', 'exfat', '/dev/sda1', sn]])  # no block mount on a mountd path
        self.assertEqual(n[9], n[6])  # never another try
        self.assertEqual(len(n[10]), 1)
        fl = [x for x in r['nomount']['lines'] if F in x]
        self.assertEqual(len(fl), 2)
        self.assertIn('why=done', fl[0])
        self.assertIn('why=nomount', fl[1])
        self.assertIn('rc=32', fl[1])
        # fstab
        f = a['fstab']
        sf = self.sticks['fstab']
        self.assertEqual(f[4], 'usb')
        self.assertEqual(f[5]['dir'], sf)
        self.assertEqual(f[6], [['umount', sf], ['mkdir', '-p', sf], ['mount', '-t', 'exfat', '-o', GLOPTS, '/dev/sda1', sf],
                                ['mount', '-t', 'exfat', '/dev/sda1', sf], ['block', 'mount']])
        self.assertNotIn('nomount', '\n'.join(r['fstab']['lines']))
        for k, v in r.items():
            self.assertNotIn(C('OWN-USB-INTERNAL'), _codes(v['lines']), k)

    def test_py(self):
        self.check({k: app_py(c) for k, c in self.cases('py').items()})

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_lua_twin(self):
        lu = {k: lua(dict(c, op='app')) for k, c in self.cases('lua').items()}
        self.check(lu)
        py = {k: app_py(c) for k, c in self.cases('lp').items()}
        for k in py:
            self.assertEqual(_codes(py[k]['lines']), _codes(lu[k]['lines']), k)


class Fk8NoRepair(unittest.TestCase):
    """FK-8 (01.12, stand facts): GL's relan exfatfsck 1.2.7 cannot repair - the stick is never unmounted for it (both twins)."""
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def cases(self, tag):
        out, self.sticks = {}, {}
        for name, kind in (('gl', 'real'), ('glset', 'norepair')):
            e = _setup(os.path.join(self.d, tag, name))
            bare = 'ubi0_1 /overlay ubifs rw 0 0\n'
            plugged = bare + '/dev/sda1 %s exfat %s 0 0\n' % (e['stick'], GLOPTS)
            with open(e['mounts'], 'w') as f:
                f.write(plugged)
            self.sticks[name] = e['stick']
            c = dict(e, now=100.0, wall=W0, free=900, labels=LABELS, fsck=TOOL, fkind=kind)
            c['steps'] = [{'op': 'klog', 'lines': [DIRTY]}, {'op': 'bootsec', 'name': 'sda1', 'dirty': True}, {'op': 'tick'},  # 0 1 2
                          {'op': 'runs'}, {'op': 'spawned'}, {'op': 'fsckfile'},  # 3 4 5
                          {'op': 'mounts', 'text': bare, 'now': 200.0}, {'op': 'tick'},  # 6 7 pulled out
                          {'op': 'mounts', 'text': plugged, 'now': 230.0}, {'op': 'klog', 'lines': [DIRTY.replace('5.120000', '230.000000')]},
                          {'op': 'tick'}, {'op': 'tick', 'now': 700.0}, {'op': 'runs'}, {'op': 'spawned'}]  # 8..13
            out[name] = c
        return out

    def check(self, r):
        a = {k: [[] if x == {} else x for x in v['answers']] for k, v in r.items()}
        F = C('OWN-USB-FSCK')
        for k in ('gl', 'glset'):
            g = a[k]
            self.assertEqual(g[2], 'usb', k)  # taken as it is (the kernel exfat driver mounts a dirty volume)
            self.assertEqual(g[4], [], k)  # no check started
            self.assertEqual(g[5]['devs'], {'sda1': {'n': 1, 'left': 1}}, k)
            self.assertEqual(g[10:12], ['usb', 'usb'], k)  # re-plugged with a dirty line: nothing more
            self.assertEqual(g[13], [], k)
            self.assertNotIn('umount', [x[0] for x in g[12]], k)  # never unmounted for a repair it cannot do
            fl = [x for x in r[k]['lines'] if F in x]
            self.assertEqual(len(fl), 1, k)  # once per partition per boot
            for x in ('why=norepair', 'dev=/dev/sda1', 'dirty=1'):
                self.assertIn(x, fl[0], k)
        self.assertEqual(a['gl'][3], [[TOOL, '-V']])  # the flavour read once (`fsck.exfat -V`: no «exfatprogs version» = no repair)
        self.assertEqual(a['gl'][12], [[TOOL, '-V']])
        self.assertEqual(a['glset'][12], [])

    def test_py(self):
        self.check({k: app_py(c) for k, c in self.cases('py').items()})

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_lua_twin(self):
        lu = {k: lua(dict(c, op='app')) for k, c in self.cases('lua').items()}
        self.check(lu)
        py = {k: app_py(c) for k, c in self.cases('lp').items()}
        for k in py:
            self.assertEqual(_codes(py[k]['lines']), _codes(lu[k]['lines']), k)


if __name__ == '__main__':
    unittest.main()
