# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-107 usb (owner 29.11 11:45: «писать на флешку - хорошая идея, давай сделаем»): the logs on a USB stick (ov_usb +
the App:usb_* functions of both twins).
  US-1  shared unit cases of ov_usb (mounts of GL mountd / block-mount / internal flash / eMMC / read-only / escaped names, df, pick,
        host dir, vfat-safe names, the allow list, decide, errno names, rotation, flush cadence, the bounded buffer, history line, view):
        the Lua twin answers alike
  US-2  the App on fake mounts, both twins alike: a stick is found (VPN-OWN-396) and gets the event mirror, the history and the copies;
        the stick removed mid-run -> the next flush falls back at once (VPN-OWN-397), no exception, nothing buffered any more; the
        stick found again after a hotplug mark; a full stick (VPN-OWN-398); ENOSPC during a write; «stick only» without a stick
        (VPN-OWN-399, ram); off = never a look; the rotation keeps events.log .. events.log.4; only allowed names ever on the stick
  US-3  the setting set:usb_logs (0..2 saved, 3 refused) in both twins; the statistics flash copy keeps the cadence with a stick
  US-4  a stick plugged in / pulled out is seen in /proc/mounts (no hotplug script: the package installs no module entry point); the
        daemon loop calls usb_tick (both twins)
Python is the reference; the Lua twin must answer alike."""
import errno
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
LIBPY = (PKG / 'py').resolve()
HOTPLUG = HERE.parent.parent / 'files' / 'etc' / 'hotplug.d' / 'block' / '40-homensai-ov-usb'
sys.path.insert(0, str(LIBPY))
import ov_codes  # noqa: E402
import ov_exec  # noqa: E402  # a12-111
import ov_main  # noqa: E402
import ov_usb as U  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')
W0 = 1800000000


def _norm(x):
    if isinstance(x, dict):
        return {k: _norm(v) for k, v in x.items() if v is not None}
    if isinstance(x, list):
        return [_norm(v) for v in x] if x else {}
    return x


def lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_usb107.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True,
                       text=True, encoding='utf-8', timeout=300, env=dict(os.environ, OV_MAIN_LIB='1'))
    if r.returncode != 0:
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-2000:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


MOUNTS = '\n'.join([
    'ubi0_1 /overlay ubifs rw,noatime 0 0',
    'overlayfs:/overlay / overlay rw,noatime,lowerdir=/,upperdir=/overlay/upper 0 0',
    'tmpfs /tmp tmpfs rw,nosuid,nodev,noatime 0 0',
    '/dev/mmcblk0p5 /mnt/data ext4 rw 0 0',  # the MT6000 eMMC: internal, never a stick
    '/dev/mtdblock5 /mnt/mtd squashfs ro 0 0',
    '/dev/sda1 /tmp/mountd/disk1_part1 vfat rw,relatime,fmask=0022 0 0',
    '/dev/sda1 /mnt/sda1 vfat rw 0 0',  # the same device again: the first mount point counts
    '/dev/sdb1 /mnt/sdb1 fuseblk rw,user_id=0 0 0',
    '/dev/sdc1 /mnt/my\\040stick ext4 ro,relatime 0 0',
    '/dev/sdd1 /home/sdd1 ext4 rw 0 0',  # not under a mount root
    '/dev/sde1 /mnt/sde1 iso9660 ro 0 0',
    ''])


def _unit_steps():
    s = [{'op': 'mounts', 'text': MOUNTS},
         {'op': 'mounts', 'text': MOUNTS, 'roots': ['/mnt/']},
         {'op': 'mounts', 'text': '/dev/sda1 /mnt/../etc vfat rw 0 0\n'},
         {'op': 'mounts', 'text': ''},
         {'op': 'df', 'text': 'Filesystem 1K-blocks Used Available Use% Mounted on\n/dev/sda1 15100000 100000 15000000 1% /tmp/mountd/disk1_part1\n'},
         {'op': 'df', 'text': 'garbage'},
         {'op': 'pick', 'cands': [], 'frees': {}},
         {'op': 'pick', 'cands': [{'dev': '/dev/sda1', 'dir': '/mnt/a', 'fs': 'vfat', 'ro': True}], 'frees': {}},
         {'op': 'pick', 'cands': [{'dev': '/dev/sda1', 'dir': '/mnt/a', 'fs': 'vfat', 'ro': False}], 'frees': {}},
         {'op': 'pick', 'cands': [{'dev': '/dev/sda1', 'dir': '/mnt/a', 'fs': 'vfat', 'ro': False}], 'frees': {'/mnt/a': 19}},
         {'op': 'pick', 'cands': [{'dev': '/dev/sda1', 'dir': '/mnt/a', 'fs': 'vfat', 'ro': False},
                                  {'dev': '/dev/sdb1', 'dir': '/mnt/b', 'fs': 'ext4', 'ro': False}], 'frees': {'/mnt/a': 25, '/mnt/b': 900}},
         {'op': 'pick', 'cands': [{'dev': '/dev/sda1', 'dir': '/mnt/a', 'fs': 'vfat', 'ro': False}], 'frees': {'/mnt/a': 5}, 'min': 4},
         {'op': 'host', 'name': 'GL-MT3000\n'}, {'op': 'host', 'name': 'my router:1/x'}, {'op': 'host', 'name': ''},
         {'op': 'host', 'name': '___'}, {'op': 'host', 'name': 'a' * 50},
         {'op': 'safe', 'name': 'events.log.1'}, {'op': 'safe', 'name': 'a:b'}, {'op': 'safe', 'name': '.hidden'},
         {'op': 'safe', 'name': 'x.'}, {'op': 'safe', 'name': ''}]
    for n in sorted(U.ALLOW) + ['mode.json', 'model.json', 'secrets.json', 'settings.json', 'gl-backup.json', 'gl-journal.json',
                                'walk-state.json', 'ovpn-logins.json', 'events.log.5', '../events.log', 'probe.tmp']:
        s.append({'op': 'allowed', 'name': n})
    pk = {'dev': '/dev/sda1', 'dir': '/mnt/a', 'fs': 'vfat', 'free': 100}
    for sett in (0, 1, 2, 7):
        for picked, why in ((pk, None), (None, 'none'), (None, 'small'), (None, 'write'), (None, 'ro')):
            for prev in (None, {'target': 'usb', 'dir': '/mnt/a'}, {'target': 'usb', 'dir': '/mnt/b'},
                         {'target': 'internal', 'why': 'small'}, {'target': 'ram', 'why': 'none'}, {'target': 'internal', 'why': 'write'}):
                s.append({'op': 'decide', 'setting': sett, 'picked': picked, 'why': why, 'prev': prev})
    for n in ('ENOSPC', 'EDQUOT', 'EFBIG', 'EIO', 'EROFS', 'ENOENT', 'X'):
        s.append({'op': 'fail', 'name': n})
    for num, msg in ((28, None), (5, None), (30, 'x'), (None, 'write: No space left on device'), (None, 'Read-only file system'),
                     (None, 'weird'), (999, 'No such file or directory')):
        s.append({'op': 'errname', 'num': num, 'msg': msg})
    s += [{'op': 'rotation', 'name': 'events.log', 'keep': 5}, {'op': 'rotation', 'name': 'h', 'keep': 2},
          {'op': 'rotation', 'name': 'h', 'keep': 1}]
    for n, last, now, force in ((0, None, 10, True), (10, None, 10, False), (10, 8, 10, True), (10, 4, 10, True), (10, 4, 10, False),
                                (10, 0, 31, False), (40000, 0, 6, False), (10, 50, 10, False)):
        s.append({'op': 'due', 'n': n, 'last': last, 'now': now, 'force': force})
    s.append({'op': 'buf', 'lines': ['x' * 1000 + '\n'] * 300})
    s.append({'op': 'buf', 'lines': ['a\n', '', 'б\n']})
    s.append({'op': 'hist', 'rec': {'kind': 'server-change', 'channel': 'c1', 'from': 't1', 'to_server': 'se/1 x', 'ds': 37,
                                    'ok': True, 'w': 5, 'x': None}, 'wall': W0 + 0.7})
    s.append({'op': 'hist', 'rec': {}, 'wall': None})
    s.append({'op': 'view', 'state': {'target': 'usb', 'sub': 'homensai/r', 'free_mb': 900, 'fs': 'vfat', 'dir': '/mnt/a',
                                      'base': '/mnt/a/homensai/r', 'code': 'VPN-OWN-396', 'lost': 0}, 'setting': 1})
    s.append({'op': 'view', 'state': {'target': 'internal', 'sub': 'homensai/r', 'free_mb': 900, 'why': 'write'}, 'setting': 2})
    s.append({'op': 'view', 'state': None, 'setting': 'x'})
    for v in (0, 1, 2, 3, -1, True, '1', None, 1.5):
        s.append({'op': 'setting', 'v': v})
    s += [{'op': 'kmsg', 'line': x} for x in KLINES]
    s += [{'op': 'parts', 'text': PARTS},
          {'op': 'unmounted', 'names': ['sda', 'sda1', 'sda2', 'sdb', 'sdc', 'sdc1'], 'text': '/dev/sda1 /tmp/mountd/disk1_part1 vfat rw 0 0\n'},
          {'op': 'unmounted', 'names': [], 'text': ''},
          {'op': 'foreign', 'text': MOUNTS + '/dev/sdf1 /tmp/mountd/disk6_part1 hfsplus rw 0 0\n/dev/sdg1 /mnt/x btrfs rw 0 0\n'},
          {'op': 'ident', 'c': {'dev': '/dev/sda1', 'fs': 'vfat'}, 'total': 14800}, {'op': 'ident', 'c': {'dev': '/dev/sda1', 'fs': 'vfat'}, 'total': None},
          {'op': 'dftotal', 'text': 'Filesystem 1K-blocks Used Available Use% Mounted on\n/dev/sda1 15155200 100000 15055200 1% /tmp/mountd/disk1_part1\n'},
          {'op': 'dftotal', 'text': ''}]
    s += [{'op': 'statename', 't': W0}, {'op': 'statename', 't': None}, {'op': 'statename', 't': W0 + 3599.9},
          {'op': 'statetrim', 'files': [['state-20270115-09.jsonl', 40], ['state-20270115-08.jsonl', 40], ['events.log', 999],
                                        ['state-20270115-10.jsonl', 40]], 'cap': 90},
          {'op': 'allowed', 'name': 'state-20270115-08.jsonl'}, {'op': 'allowed', 'name': 'state-2027011-08.jsonl'}]
    two = [{'dev': '/dev/sda1', 'dir': '/mnt/k', 'fs': 'exfat', 'ro': False}, {'dev': '/dev/sda2', 'dir': '/mnt/d', 'fs': 'ext4', 'ro': False}]
    lb = {'/dev/sda1': 'HSKIT', '/dev/sda2': 'HSDATA'}
    pt = 'major minor  #blocks  name\n   8        0   15155200 sda\n   8        1    2097152 sda1\n   8        2   13056000 sda2\n' \
         '   8       16    2000000 sdb\n 179        0    7634944 mmcblk0\n'
    mt = 'ubi0_1 /overlay ubifs rw 0 0\n/dev/sda1 /mnt/k exfat rw 0 0\n/dev/sda2 /mnt/d ext4 rw 0 0\n'
    s += [{'op': 'roles', 'cands': two, 'labels': lb}, {'op': 'roles', 'cands': two, 'labels': {}},
          {'op': 'disks', 'text': pt, 'labels': lb}, {'op': 'disks', 'text': '', 'labels': {}},
          {'op': 'prepcheck', 'name': 'sda', 'word': 'ERASE', 'ptext': pt, 'mtext': mt},
          {'op': 'prepcheck', 'name': 'sda', 'word': 'СТЕРЕТЬ', 'ptext': pt, 'mtext': mt},
          {'op': 'prepcheck', 'name': 'sda', 'word': 'erase', 'ptext': pt, 'mtext': mt},
          {'op': 'prepcheck', 'name': 'sdc', 'word': 'ERASE', 'ptext': pt, 'mtext': mt},
          {'op': 'prepcheck', 'name': 'sda1', 'word': 'ERASE', 'ptext': pt, 'mtext': mt},
          {'op': 'prepcheck', 'name': 'sdb', 'word': 'ERASE', 'ptext': pt, 'mtext': mt},
          {'op': 'prepcheck', 'name': 'sda', 'word': 'ERASE', 'ptext': pt, 'mtext': '/dev/sda2 /overlay ext4 rw 0 0\n'},
          {'op': 'prepplan', 'name': 'sda', 'size': 14800, 'have': ['mkfs.exfat', 'mkfs.ext4'], 'mtext': mt},
          {'op': 'prepplan', 'name': 'sda', 'size': 60000, 'have': ['mkfs.exfat', 'mkfs.ext4'], 'mtext': ''},
          {'op': 'prepplan', 'name': 'sda', 'size': 14800, 'have': ['mkfs.ext4'], 'mtext': mt},
          {'op': 'mbr', 'sectors': 30310400, 'kit': 2048}, {'op': 'mbr', 'sectors': 2 ** 32, 'kit': 2048},
          {'op': 'mbr', 'sectors': 4096 * 2048 + 2048 + 1000, 'kit': 4096}]
    for why in ('ro', 'fs', 'unmounted', 'slow', 'held'):
        for prev in (None, {'target': 'usb', 'dir': '/mnt/a'}, {'target': 'internal', 'why': why}):
            s.append({'op': 'decide', 'setting': 1, 'picked': None, 'why': why, 'prev': prev})
    return s


KLINES = ['[  612.120000] usb 1-1: device descriptor read/64, error -71',
          '[  700.000000] hub 1-0:1.0: over-current change on port 1',
          'usb 1-1: unable to enumerate USB device',
          'blk_update_request: I/O error, dev sda, sector 2048 op 0x1:(WRITE)',
          'Buffer I/O error on dev sda1, logical block 0, lost async page write',
          'sd 0:0:0:0: [sda] tag#0 Sense Key : Medium Error [current]',
          'FAT-fs (sda1): error, corrupted directory (invalid entries)',
          'FAT-fs (sda1): Filesystem has been set read-only',
          'EXT4-fs error (device sdb1): ext4_find_entry:1455: inode #2: comm ls: reading directory lblock 0',
          'EXT4-fs (sdb1): Remounting filesystem read-only',
          'FAT-fs (sda1): Volume was not properly unmounted. Some data may be corrupt. Please run fsck.',
          'exFAT-fs (sda1): Volume was not properly unmounted. Some data may be corrupt. Please run fsck.',
          'EXT4-fs (sdb1): warning: mounting fs with errors, running e2fsck is recommended',
          'FAT-fs (sda1): utf8 is not a recommended IO charset for FAT filesystems',
          'I/O error, dev mmcblk0, sector 100',  # the internal eMMC: never a stick finding
          'UBIFS error (ubi0:1 pid 1): ubifs_read_node: bad node type',  # the internal flash
          'usb 1-1: USB disconnect, device number 2',  # an ordinary pull
          '', None]
PARTS = 'major minor  #blocks  name\n\n  31        0      65536 mtdblock0\n   8        0   15155200 sda\n   8        1   15154176 sda1\n 179        0    7634944 mmcblk0\n   8       16    1000000 sdb\n'


def unit_py(steps):
    out = []
    for s in steps:
        op = s['op']
        if op == 'mounts':
            r = U.mounts(s['text'], s['roots']) if 'roots' in s else U.mounts(s['text'])
        elif op == 'df':
            r = U.df_free(s['text'])
        elif op == 'pick':
            r = list(U.pick(s['cands'], s['frees'], s['min']) if 'min' in s else U.pick(s['cands'], s['frees']))
        elif op == 'host':
            r = U.host_dir(s['name'])
        elif op == 'safe':
            r = U.safe_name(s['name'])
        elif op == 'allowed':
            r = U.allowed(s['name'])
        elif op == 'decide':
            r = U.decide(s['setting'], s['picked'], s['why'], s['prev'])
        elif op == 'fail':
            r = U.fail_kind(s['name'])
        elif op == 'errname':
            r = U.err_name(s['num'], s['msg'])
        elif op == 'rotation':
            r = U.rotation(s['name'], s['keep'])
        elif op == 'due':
            r = U.flush_due(s['n'], s['last'], s['now'], s['force'])
        elif op == 'buf':
            b = U.new_buf()
            for line in s['lines']:
                U.buf_add(b, line)
            r = {'n': b['n'], 'lost': b['lost'], 'count': len(b['lines']), 'first': b['lines'][0] if b['lines'] else None}
        elif op == 'hist':
            r = U.hist_line(s['rec'], s['wall'])
        elif op == 'view':
            r = U.view(s['state'], s['setting'])
        elif op == 'setting':
            r = U.setting(s['v'])
        elif op == 'kmsg':
            r = U.kmsg_kind(s['line'])
        elif op == 'parts':
            r = U.parts(s['text'])
        elif op == 'unmounted':
            r = U.unmounted(s['names'], s['text'])
        elif op == 'foreign':
            r = U.foreign(s['text'])
        elif op == 'ident':
            r = U.ident(s['c'], s['total'])
        elif op == 'dftotal':
            r = U.df_total(s['text'])
        elif op == 'roles':
            r = U.roles(s['cands'], s['labels'])
        elif op == 'disks':
            r = U.disks(s['text'], s.get('labels'))
        elif op == 'prepcheck':
            r = U.prepare_check(s['name'], s['word'], s['ptext'], s['mtext'])
        elif op == 'prepplan':
            r = list(U.prepare_plan(s['name'], s['size'], s['have'], s['mtext']))
        elif op == 'mbr':
            m = U.mbr(s['sectors'], s['kit'])
            r = m.hex() if m is not None else None
        elif op == 'statename':
            r = U.state_name(s['t'])
        elif op == 'statetrim':
            r = U.state_trim(s['files'], s['cap'])
        elif op == 'sanitize':
            r = U.sanitize(s['v'])
        elif op == 'hits':
            r = U.secret_hits(s['text'])
        elif op == 'mirrortext':
            a, b = U.mirror_text(s['raw'])
            r = [json.loads(a) if a is not None else None, b]
        elif op == 'histname':
            r = U.mirror_hist_name(s['name'], s['t'])
        elif op == 'histtrim':
            r = U.mirror_hist_trim(s['names'], s['keep'])
        elif op == 'mirrorok':
            r = U.mirror_ok(s['name'])
        elif op == 'recwhere':
            r = list(U.rec_where(s['t']))
        elif op == 'rectrim':
            r = U.rec_trim(s['files'], s['cap'])
        elif op == 'recok':
            r = [U.rec_ok(s['name']), U.day_ok(s['name']), U.rec_setting(s.get('v'))]
        elif op == 'holdfor':
            r = U.hold_for(s['n'])
        out.append(r)
    return out


class Us1Unit(unittest.TestCase):
    def test_py_reference(self):
        steps = _unit_steps()
        r = dict(zip(range(len(steps)), unit_py(steps)))
        m = r[0]
        self.assertEqual([(c['dev'], c['dir'], c['fs'], c['ro']) for c in m],
                         [('/dev/sdc1', '/mnt/my stick', 'ext4', True), ('/dev/sdb1', '/mnt/sdb1', 'fuseblk', False),
                          ('/dev/sda1', '/tmp/mountd/disk1_part1', 'vfat', False)])
        self.assertEqual([c['dev'] for c in r[1]], ['/dev/sdc1', '/dev/sda1', '/dev/sdb1'])  # only /mnt/: sda1 at /mnt/sda1
        self.assertEqual(r[2], [])
        self.assertEqual(U.mounts('/dev/sda1 /mnt/hslogs exfat rw,relatime,fmask=0022,dmask=0022 0 0\n'),
                         [{'dev': '/dev/sda1', 'dir': '/mnt/hslogs', 'fs': 'exfat', 'ro': False}])  # the stand stick (HSLOGS)
        self.assertEqual(r[4], 14648)
        self.assertIsNone(r[5])
        self.assertEqual([r[i][1] for i in range(6, 10)], ['none', 'ro', 'unknown', 'small'])
        self.assertEqual(r[10][0]['dir'], '/mnt/b')
        self.assertEqual(r[10][0]['free'], 900)
        self.assertEqual(r[11][0]['free'], 5)
        self.assertEqual([r[i] for i in range(12, 17)], ['GL-MT3000', 'my_router_1_x', 'router', 'router', 'a' * 32])
        self.assertEqual([r[i] for i in range(17, 22)], [True, False, False, False, False])
        al = [x for x, s in zip(unit_py(steps), steps) if s['op'] == 'allowed']
        self.assertEqual(al, [True] * len(U.ALLOW) + [False] * 11 + [True, False])  # a12-108: + the hour state files
        dec = [(s, x) for s, x in zip(steps, unit_py(steps)) if s['op'] == 'decide']
        for s, x in dec:
            if U.setting(s['setting']) == 0:
                self.assertEqual(x, {'target': 'internal', 'say': None, 'why': 'off'})
            elif s['picked'] is not None:
                self.assertEqual(x['target'], 'usb')
                self.assertEqual(x['say'], None if s['prev'] and s['prev'].get('target') == 'usb' and s['prev'].get('dir') == '/mnt/a'
                                 else 'OWN-USB-USED')
            else:
                self.assertEqual(x['target'], 'ram' if s['setting'] == 2 else 'internal')
                if s['prev'] and s['prev'].get('target') == 'usb':
                    self.assertEqual(x['say'], None if s['why'] == 'held' else U.WHY_CODE.get(s['why'], 'OWN-USB-LOST'))
        ev = U.rotation('events.log', 5)
        self.assertEqual(ev['remove'], 'events.log.4')
        self.assertEqual(ev['renames'][-1], ['events.log', 'events.log.1'])
        b = [x for x, s in zip(unit_py(steps), steps) if s['op'] == 'buf']
        self.assertLessEqual(b[0]['n'], U.BUF_MAX)
        self.assertEqual(b[0]['count'] + b[0]['lost'], 300)
        self.assertEqual(b[1], {'n': 5, 'lost': 0, 'count': 2, 'first': 'a\n'})
        k = [x for x, s in zip(unit_py(steps), steps) if s['op'] == 'kmsg']
        self.assertEqual(k, ['power', 'power', 'power', 'ioerr', 'ioerr', 'ioerr', 'fserr', 'fserr', 'fserr', 'fserr', 'dirty', 'dirty', 'dirty',
                             None, None, None, None, None, None])
        rest = {s['op'] + str(i): x for i, (x, s) in enumerate(zip(unit_py(steps), steps)) if s['op'] in ('parts', 'unmounted', 'foreign', 'dftotal')}
        vals = list(rest.values())
        self.assertEqual(vals[0], ['sda', 'sda1', 'sdb'])
        self.assertEqual(vals[1], ['sda2', 'sdb', 'sdc1'])  # sda1 mounted; a whole disk only without partitions
        self.assertEqual(vals[2], [])
        self.assertEqual(vals[3], [{'dev': '/dev/sde1', 'fs': 'iso9660'}, {'dev': '/dev/sdf1', 'fs': 'hfsplus'}, {'dev': '/dev/sdg1', 'fs': 'btrfs'}])
        self.assertEqual(vals[4], 14800)
        h = [x for x, s in zip(unit_py(steps), steps) if s['op'] == 'hist']
        self.assertEqual(h[0], '{"channel":"c1","ds":37,"from":"t1","kind":"server-change","to_server":"se_1_x","w":%d}\n' % W0)
        self.assertEqual(h[1], '{"w":0}\n')

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_lua_twin(self):
        steps = _unit_steps()
        py = unit_py(json.loads(json.dumps(steps)))
        lu = lua({'op': 'unit', 'steps': steps})
        self.assertEqual(len(py), len(lu))
        for i, (a, b) in enumerate(zip(py, lu)):
            self.assertEqual(_norm(a), _norm(b), 'step %d %s' % (i, json.dumps(steps[i])[:200]))


def _setup(d):
    conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
    os.makedirs(conf)
    os.makedirs(ram)
    stick = os.path.join(d, 'tmp', 'mountd', 'disk1_part1')
    os.makedirs(stick)
    mounts = os.path.join(d, 'mounts')
    with open(mounts, 'w') as f:
        f.write('ubi0_1 /overlay ubifs rw 0 0\n/dev/sda1 %s vfat rw,relatime 0 0\n' % stick)
    host = os.path.join(d, 'hostname')
    with open(host, 'w') as f:
        f.write('GL-MT3000\n')
    with open(os.path.join(conf, 'trans-log.json'), 'w') as f:
        f.write('{"v":1,"open":{},"done":[]}')
    with open(os.path.join(ram, 'transitions.json'), 'w') as f:
        f.write('{"v":1}')
    with open(os.path.join(ram, 'ctl.json'), 'w') as f:
        f.write('{"failed_at":{}}')
    partsf = os.path.join(d, 'partitions')
    with open(partsf, 'w') as f:
        f.write('major minor  #blocks  name\n\n  31        0      65536 mtdblock0\n')
    return {'conf': conf, 'ram': ram, 'mounts': mounts, 'host': host, 'parts': partsf, 'roots': [os.path.join(d, 'tmp', 'mountd') + '/'],
            'stick': stick, 'base': os.path.join(stick, 'HomenSAI', 'GL-MT3000')}


def app_py(case):
    """critic H-1: the daemon (d: RAM only, spools batches, says the writer's codes) and the writer (w: the stick) are two App objects
    on the same files, like the two processes on the router; a 'tick' = daemon tick, writer step, daemon tick."""
    lines = []
    st = {'now': case['now']}
    d = ov_main.App(case['conf'], case['ram'], out=lines.append)
    w = ov_main.App(case['conf'], case['ram'], out=lambda x: None)
    w._usb_writer = True
    for a in (d, w):
        a.ctx.clock = lambda: st['now']
        a.ctx.wall = lambda: case['wall']
        a.USB_MOUNTS, a.USB_HOST, a.USB_ROOTS, a.USB_PARTS = case['mounts'], case['host'], tuple(case['roots']), case['parts']
        a.OPKG_CONTROL = case.get('pkg') or '/nonexistent/homensai-auto-vpn.control'  # a13-137 version record: the test's control file
    d.settings['usb_logs'] = case.get('setting', 1)  # the owner chose auto (the default is off since 29.11 13:58)
    d.usb_spawn = lambda now: True
    d.usb_writer_alive = lambda: True
    free = [case.get('free')]
    w.usb_free = lambda p: free[0]
    total = [case.get('total')]
    w.usb_total = lambda p: total[0]
    timer = {'t': 0.0, 'step': 0.0, 'seq': []}

    def tick_timer():
        timer['t'] += timer['seq'].pop(0) if timer['seq'] else timer['step']
        return timer['t']
    w.usb_timer = tick_timer
    lab = [case.get('labels', '')]
    w.usb_labels = lambda: lab[0]
    tools = [list(case.get('tools', []))]
    w.usb_tools = lambda: list(tools[0])
    fk, spawned = [case.get('fsck')], []  # 30.11 (a12-110): the check of a dirty stick (test_ov_fsck110)
    w.usb_fsck_tool = lambda: fk[0]
    if case.get('fkind') != 'real':  # 01.12: the fsck flavour (exfatprogs = 'repair' by default; 'real' = the App reads `<tool> -V`)
        w.usb_fsck_kind = lambda tool: case.get('fkind') or 'repair'

    def fake_spawn(tool, dev):  # the check never runs in a test: its shell = pid 1 (alive); its end = the op fsckrc
        with open(case['mounts']) as f:
            mounted = any(x.split()[:1] == [dev] for x in f.read().split('\n'))
        spawned.append([tool, dev, mounted])
        with open(os.path.join(case['ram'], U.FSCK_PID), 'w') as f:
            f.write('1\n')
        return True
    w.usb_fsck_spawn = fake_spawn
    runs, rcs = [], dict(case.get('rcs') or {})

    def fake_run(argv, stdin=None, timeout=None, max_out=None):
        if argv[0] in ('sh', 'tar'):  # a12-108 the kit: hs-crypt.sh and tar run for real
            p = subprocess.run(list(argv), input=stdin, capture_output=True, text=True, timeout=120)
            return p.returncode, p.stdout, p.stderr
        runs.append([list(argv), stdin])
        if argv[0] == 'umount' and not rcs.get('umount'):  # critic 108 M-4: an unmount that worked leaves /proc/mounts
            with open(case['mounts']) as f:
                kept = [x for x in f.read().split('\n') if x.split()[1:2] != [argv[1]]]
            with open(case['mounts'], 'w') as f:
                f.write('\n'.join(kept))
        if argv[0] == 'mount' and not rcs.get('mount'):  # fix usbfsck: `mount [-t fs] [-o opts] dev dir` mounts it (a line appears)
            fs = argv[argv.index('-t') + 1] if '-t' in argv else 'auto'
            opts = argv[argv.index('-o') + 1] if '-o' in argv else 'rw'
            with open(case['mounts']) as f:
                t = f.read().rstrip('\n')
            with open(case['mounts'], 'w') as f:
                f.write(t + '\n%s %s %s %s 0 0\n' % (argv[-2], argv[-1], fs, opts))
        if argv[:2] == ['block', 'mount'] and case.get('blockmount') and not rcs.get('block'):  # GL: anon_mount=0 = nothing
            with open(case['mounts']) as f:
                t = f.read().rstrip('\n')
            with open(case['mounts'], 'w') as f:
                f.write(t + '\n' + case['blockmount'] + '\n')
        if argv[0] == 'sysupgrade' and argv[1:2] == ['-b']:  # a fake settings archive
            import gzip
            with open(argv[2], 'wb') as f:
                f.write(gzip.compress(b'etc/config/network fake\n', mtime=12345))
        return rcs.get(argv[0], 0), '', 'failed' if rcs.get(argv[0], 0) else ''
    w.ctx.run = fake_run
    w.ctx.sleep = lambda s: None
    w.USB_DEVDIR = case.get('devdir') or os.path.join(case['ram'], 'no-dev')  # a12-110: never the real /dev of the test machine
    w.USB_KMSG = case.get('kmsg') or os.path.join(case['ram'], 'no-kmsg')  # critic -110 M-2: never the real /dev/kmsg of the test machine
    w.USB_SYSDIR = case.get('sysdir') or os.path.join(case['ram'], 'no-sys')  # a12-109: never the real /sys of the test machine
    w.USB_SWAPS = case.get('swaps') or os.path.join(case['ram'], 'no-swaps')  # critic 108 M-4
    if case.get('board'):  # a12-108 the kit: the package sources and the router facts
        for a in (d, w):
            a.KIT_SRC, a.USB_BOARD, a.USB_GLVER = case['kitsrc'], case['board'], case['glver']
            if case.get('ipkdir'):
                a.IPK_DIR, a.OPKG_CONTROL = case['ipkdir'], case['control']
    size0 = U.EVENTS_SIZE
    smax0 = U.STATE_MAX
    if case.get('events_size'):
        U.EVENTS_SIZE = case['events_size']
    ans = []
    orig_open = os.open

    def round_():
        if w._usb is not None:
            w.usb_beat()  # the writer beats every second meanwhile (a test jumps the clock)
        d.usb_tick(st['now'])
        res = w.usb_writer_step(st['now'])
        d.usb_tick(st['now'])
        return res
    try:
        for s in case['steps']:
            if 'now' in s:
                st['now'] = s['now']
            op = s['op']
            if op == 'tick':
                round_()
                r = d._usb['target'] if d._usb else None
            elif op == 'dtick':  # the daemon alone (the writer hung)
                d.usb_tick(st['now'])
                r = d._usb['target'] if d._usb else None
            elif op == 'event':
                for i in range(s.get('n', 1)):
                    d._event('%s %d' % (s['line'], i + 1))
                r = d._usb_buf['n']
            elif op == 'hist':
                d.usb_hist(s['rec'], case['wall'])
                r = d._usb_hist['n']
            elif op == 'flush':
                if w._usb is not None:
                    w.usb_beat()
                ok = d.usb_flush(st['now'], s.get('force') is True)
                res = w.usb_writer_step(st['now'])
                d.usb_tick(st['now'])
                r = bool(ok and res)
            elif op == 'free':
                free[0] = s['free']
                r = True
            elif op == 'setting':
                d.settings['usb_logs'] = s['v']
                r = True
            elif op == 'rm':
                shutil.rmtree(s['path'])
                if 'mounts' in s:
                    with open(case['mounts'], 'w') as f:
                        f.write(s['mounts'])
                r = True
            elif op == 'nospace':
                under = s['under']

                def fake(p, flags, *x, **k):  # the writer opens the stick's files relative to its folder fd (dir_fd)
                    if flags & os.O_APPEND and (str(p).startswith(under) or k.get('dir_fd') is not None):
                        raise OSError(errno.ENOSPC, 'No space left on device')
                    return orig_open(p, flags, *x, **k)
                os.open = fake
                r = True
            elif op == 'mounts':
                with open(case['mounts'], 'w') as f:
                    f.write(s['text'])
                r = True
            elif op == 'flag':
                r = True
            elif op == 'link':  # C-1: a hostile stick - a link where the writer writes
                p = os.path.join(s['under'], s['name'])
                os.makedirs(os.path.dirname(p), exist_ok=True)
                if os.path.isdir(p) and not os.path.islink(p):
                    shutil.rmtree(p)
                elif os.path.lexists(p):
                    os.remove(p)
                os.symlink(s['to'], p)
                r = True
            elif op == 'copy_bad':
                d._usb_pend['mode.json'] = 'x'
                d._usb_last = None
                d.usb_flush(st['now'], True)
                w.usb_writer_step(st['now'])
                d.usb_tick(st['now'])
                r = True
            elif op == 'klog':
                d.usb_klog(s['lines'])
                r = list(d._usb_kinds)
            elif op == 'timer':
                timer['step'] = s['step']
                r = True
            elif op == 'timer_seq':
                timer['seq'] = list(s['seq'])
                r = True
            elif op == 'total':
                total[0] = s['v']
                r = True
            elif op == 'partsf':
                with open(case['parts'], 'w') as f:
                    f.write(s['text'])
                r = True
            elif op == 'why':
                r = (w._usb or {}).get('why')
            elif op == 'labels':
                lab[0] = s['text']
                r = True
            elif op == 'nonixio':  # the Lua twin only (M-128); Python has no such dependency
                r = True
            elif op == 'raise':  # M-032: a logic error inside the daemon's stick part
                def boom(now):
                    raise RuntimeError('boom')
                d.usb_mirror = boom
                r = True
            elif op == 'spoolfill':  # M-029: the RAM spool is full
                sp = os.path.join(case['ram'], 'usb-spool')
                os.makedirs(sp, exist_ok=True)
                with open(os.path.join(sp, '0000000000001-000001.json'), 'w') as f:
                    f.write('{"pad":"' + 'x' * (U.SPOOL_MAX + 10) + '"}')
                r = True
            elif op == 'dview':
                r = d.usb_view()
            elif op == 'keygen':
                code, key = d.usb_keygen(s['phrase'])
                r = [code, bool(key) and 'ENCRYPTED PRIVATE KEY' in key]
            elif op == 'tamper':
                with open(s['path'], 'a') as f:
                    f.write(s['text'])
                r = True
            elif op == 'reccheck':
                code, out = d.usb_recover_check()
                r = [code, out[-1] if out else None]
            elif op == 'prepask':  # a12-108 «Подготовить флешку» from the page (critic 108 H-2: + size, disk)
                r = d.usb_prepare_ask(s.get('name'), s.get('word'), s.get('size'), s.get('disk'))
            elif op == 'writer_dead':  # critic 108 H-2: the writer process does not run
                d.usb_writer_alive = lambda: False
                r = True
            elif op == 'swaps':  # critic 108 M-4: /proc/swaps
                with open(w.USB_SWAPS, 'w') as f:
                    f.write(s['text'])
                r = True
            elif op == 'kitbeats':  # critic 108 M-3: the beats the writer gives inside one kit look
                n, orig_beat = [0], w.usb_beat

                def counting():
                    n[0] += 1
                    orig_beat()
                w.usb_beat, w._kit_t, w._kit_t1 = counting, None, None
                w.usb_kit(st['now'])
                w.usb_beat = orig_beat
                r = n[0]
            elif op in ('keygen_ro', 'keygen_failpub'):  # critic 108 M-2: the flash turns read-only at the k_auth write / the pub write fails
                import ov_exec
                orig_wb = ov_exec.write_bytes

                def wb(path, data, *a, **k):
                    if op == 'keygen_ro' and path.endswith(U.AUTH_FILE):
                        ov_exec.ro_enter('test')
                    if op == 'keygen_failpub' and path.endswith('kit-pub.pem'):
                        raise OSError(errno.EIO, 'Input/output error')
                    return orig_wb(path, data, *a, **k)
                ov_exec.write_bytes = wb
                try:
                    code, key = d.usb_keygen(s['phrase'])
                finally:
                    ov_exec.write_bytes = orig_wb
                r = [code, key is not None]
            elif op == 'runs':
                r = [x[0] for x in runs] + [x[1] for x in runs if x[1]]
            elif op == 'pstate':  # fix usbfsck: the stick taken after «Подготовить флешку» (target, dir)
                r = {k: (w._usb or {}).get(k) for k in ('target', 'dir')}
            elif op == 'wstate':
                r = {k: (w._usb or {}).get(k) for k in ('target', 'why', 'dir', 'kit', 'disks')}
            elif op == 'publish':  # a12-108: the daemon's snapshot of this loop
                r = d.core_publish(st['now'])
            elif op == 'coreview':
                r = [d.core_view(), d.core_logs()]
            elif op == 'flash_now':
                r = d.usb_flash_now()
            elif op == 'wall':
                case['wall'] = s['wall']
                r = True
            elif op == 'conf':
                with open(os.path.join(case['conf'], s['name']), 'w', encoding='utf-8') as f:
                    f.write(s['text'])
                r = True
            elif op == 'dset':  # a daemon setting (the page's save re-read by the daemon)
                d.settings[s['key']] = s['value']
                r = True
            elif op == 'statecap':
                U.STATE_MAX = s['cap']
                r = True
            elif op == 'view':
                r = d.usb_view()
            elif op == 'setting_cmd':
                r = d.cmd_setting(s['action'], s['value'])
            elif op == 'eio':  # a12-109: every new file on the stick refused with EIO (a stick that does not take writes yet)
                def eio(p, flags, *x, only=s.get('name'), **k):
                    if flags & os.O_CREAT and only in (None, p) and k.get('dir_fd') is not None:
                        raise OSError(errno.EIO, 'Input/output error')
                    return orig_open(p, flags, *x, **k)
                os.open = eio
                r = True
            elif op == 'eio_off':
                os.open = orig_open
                r = True
            elif op == 'sysrm':  # a12-109: a sysfs node removed (the stick pulled out)
                os.remove(s['path'])
                r = True
            elif op == 'sysln':
                os.symlink(s['to'], s['path'])
                r = True
            elif op == 'syswrite':
                with open(s['path'], 'w') as f:
                    f.write(s['text'])
                r = True
            elif op == 'sysread':
                with open(s['path']) as f:
                    r = f.read().strip()
            elif op == 'exists':
                r = os.path.exists(s['path'])
            elif op == 'stick':  # 30.11 (a12-110): the page's choice about the stick (token '@' = the one the page shows now)
                tok = s.get('token')
                if tok == '@':
                    tok = ((d.usb_view() or {}).get('unk') or {}).get('token')
                r = d.usb_stick_ask(s['do'], tok, s.get('pin'))  # a12-111: + the PIN
            elif op == 'prepmark':  # critic -110 M-1 (a): the writer prepared this disk («Подготовить флешку»)
                w._usb_prepared = dict(U.ident_make(s['serial'], s['vendor'], s['model'], s['size'], '', ''), disk=s['disk'])
                r = True
            elif op == 'stickfile':
                try:
                    with open(os.path.join(case['conf'], U.STICK_FILE)) as f:
                        r = U.stick_clean(json.load(f))
                except (OSError, ValueError):
                    r = None
            elif op == 'fsckrc':  # 30.11 (a12-110)
                with open(os.path.join(case['ram'], U.FSCK_RC), 'w') as f:
                    f.write(s['text'])
                r = True
            elif op == 'spawned':
                r = [list(x) for x in spawned]
            elif op == 'fsckfile':
                try:
                    with open(os.path.join(case['ram'], U.FSCK_FILE)) as f:
                        r = U.fsck_clean(json.load(f))
                except (OSError, ValueError):
                    r = U.fsck_clean(None)
            elif op == 'bootsec':
                os.makedirs(w.USB_DEVDIR, exist_ok=True)
                with open(os.path.join(w.USB_DEVDIR, s['name']), 'wb') as f:
                    f.write(bytes(3) + b'EXFAT   ' + bytes(95) + bytes([2 if s.get('dirty') else 0]) + bytes(405))
                r = True
            elif op == 'mkdir':
                os.makedirs(s['path'], exist_ok=True)
                r = True
            elif op == 'guard':  # a12-109: the daemon never touches the stick (a test there raises)
                def touch(*a, **k):
                    raise RuntimeError('the daemon touched the stick')
                d.usb_probe = d.usb_base = d.usb_watch = touch
                r = True
            # a12-111 stick trust (test_ov_stick111): Telegram ready, the boot id, a RAM file, the RPCs, the Telegram ring, a file size
            elif op == 'tgready':
                d.STICK_TG = w.STICK_TG = s['v']
                r = True
            elif op == 'boot':
                for a in (d, w):
                    a.ctx.boot_id = (lambda b: (lambda: b))(s['id'])
                r = True
            elif op == 'ramw':
                with open(os.path.join(case['ram'], s['name']), 'w', encoding='utf-8') as f:
                    f.write(s['text'])
                r = True
            elif op == 'pinrpc':
                import ov_stick
                r = ov_stick.set_pin(d, s['req'])
            elif op == 'pinreset':  # the reset code the Telegram ring carries (the owner reads it in the chat)
                import ov_stick
                rc = [x.get('rc') for x in (ov_main.ov_exec.read_json(os.path.join(case['ram'], 'notices.json')) or {}).get('items', []) if x.get('rc')]
                r = ov_stick.set_pin(d, {'text': 'reset', 'token': (rc[-1] if rc else '').lower(), 'name': s['new']})
            elif op == 'trustrpc':
                import ov_stick
                r = ov_stick.set_mode(d, s['mode'], s.get('pin'))
            elif op == 'ejectrpc':
                import ov_stick
                r = ov_stick.eject_ask(d, s.get('pin'))
            elif op == 'notices':
                import re as _re
                x = ov_main.ov_exec.read_json(os.path.join(case['ram'], 'notices.json'))
                r = [[i.get('kind'), i.get('reason'), i.get('stick'), bool(_re.fullmatch(r'[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}', i.get('rc') or ''))]
                     for i in (x or {}).get('items', [])]
            elif op == 'readjson':
                r = ov_main.ov_exec.read_json(s['path'])
            elif op == 'stickstatus':
                import ov_stick
                r = ov_stick.status(d)
            elif op == 'size':
                r = os.path.getsize(s['path']) if os.path.exists(s['path']) else -1
            ans.append(r)
    finally:
        os.open = orig_open
        U.EVENTS_SIZE = size0
        U.STATE_MAX = smax0
    u = w._usb or {}
    return {'answers': ans, 'lines': lines, 'state': {'target': u.get('target'), 'why': u.get('why'), 'code': u.get('code'),
                                                      'sub': u.get('sub')}}


def _codes(lines):
    import re
    return [m.group(0) for m in (re.search(r'VPN-OWN-\d+', x) for x in lines) if m]


def _files(d):
    out = []
    for root, _dirs, names in os.walk(d):
        for n in names:
            out.append(os.path.relpath(os.path.join(root, n), d).replace(os.sep, '/'))
    return sorted(out)


REC = {'kind': 'server-change', 'channel': 'c1', 'from': 't1', 'to': 't1', 'from_server': 's1', 'to_server': 's2', 'from_proto': 'wg',
       'to_proto': 'wg', 'ds': 37, 'tried': 2, 'bridge': 0, 'wan': 'up', 'leave': 'dead', 'again': 0}


def _scenario(env):
    """found -> mirror + history + copies -> removed mid-run -> fallback -> found again after a hotplug mark."""
    return dict(env, now=100.0, wall=W0, free=900, steps=[
        {'op': 'tick'},  # 0 found (396)
        {'op': 'event', 'line': 'hello', 'n': 3},  # 1
        {'op': 'hist', 'rec': REC},  # 2
        {'op': 'flush', 'now': 106.0, 'force': True},  # 3 written (forced: the tick flushed at 100)
        {'op': 'copy_bad', 'now': 112.0},  # 4 a refused name never reaches the stick
        {'op': 'flash_now'},  # 5 False with a stick
        {'op': 'view'},  # 6
        {'op': 'rm', 'path': env['stick'], 'mounts': 'ubi0_1 /overlay ubifs rw 0 0\n'},  # 7 the stick pulled out (and unmounted)
        {'op': 'event', 'line': 'after', 'n': 1, 'now': 200.0},  # 8
        {'op': 'flush', 'force': True},  # 9 fails -> fallback (397)
        {'op': 'event', 'line': 'later', 'n': 1},  # 10 nothing buffered any more
        {'op': 'flash_now'},  # 11 True again
        {'op': 'tick', 'now': 210.0},  # 12 no look before DETECT_EVERY (stays internal)
        {'op': 'flag', 'now': 220.0},  # 13
        {'op': 'tick'},  # 14 the mark: a look at once (the stick is gone: internal, no code)
        {'op': 'view'},  # 15
    ])


class Us2App(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        for root, dirs, _ in os.walk(self.d):
            for x in dirs:
                try:
                    os.chmod(os.path.join(root, x), stat.S_IRWXU)
                except OSError:
                    pass
        shutil.rmtree(self.d, ignore_errors=True)

    def _env(self, sub):
        d = os.path.join(self.d, sub)
        os.makedirs(d)
        return _setup(d)

    def _check_scenario(self, r, env):
        a = r['answers']
        self.assertEqual(a[0], 'usb')
        self.assertGreater(a[1], 0)
        self.assertTrue(a[3])
        self.assertFalse(a[5])
        self.assertEqual(a[6]['target'], 'usb')
        self.assertEqual(a[6]['dir'], 'HomenSAI/GL-MT3000')
        self.assertEqual(a[6]['free_mb'], 900)
        self.assertFalse(a[9])
        self.assertEqual(a[10], 0)
        self.assertTrue(a[11])
        self.assertEqual(a[12], 'internal')
        self.assertEqual(a[14], 'internal')
        self.assertEqual(a[15]['target'], 'internal')
        self.assertEqual(a[15]['code'], C('OWN-USB-LOST'))
        cs = _codes(r['lines'])
        self.assertEqual([c for c in cs if c in (C('OWN-USB-USED'), C('OWN-USB-LOST'))], [C('OWN-USB-USED'), C('OWN-USB-LOST')])

    def test_py_scenario(self):
        env = self._env('py')
        # the files on the stick before it is pulled: stop right after the copy step
        case = _scenario(env)
        case['steps'] = case['steps'][:7]
        r1 = app_py(case)
        self.assertEqual(r1['answers'][0], 'usb')
        files = _files(env['stick'])
        self.assertEqual(files, ['HomenSAI/GL-MT3000/STICK-ID.json', 'HomenSAI/GL-MT3000/diag-ctl.json', 'HomenSAI/GL-MT3000/events.log',
                                 'HomenSAI/GL-MT3000/trans-log.json', 'HomenSAI/GL-MT3000/transitions-history.jsonl',
                                 'HomenSAI/GL-MT3000/transitions.json', 'HomenSAI/INDEX.html'])  # a12-111: + the trust mark, INDEX.html
        ev = Path(env['base'], 'events.log').read_text()
        self.assertIn('%d 100.000 ' % W0, ev)
        self.assertIn('hello 3', ev)
        self.assertIn('VPN-OWN-396', ev)
        self.assertIn('"to_server":"s2"', Path(env['base'], 'transitions-history.jsonl').read_text())
        env2 = self._env('py2')
        self._check_scenario(app_py(_scenario(env2)), env2)

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_lua_twin(self):
        env = self._env('lua')
        case = _scenario(env)
        case['steps'] = case['steps'][:7]
        r1 = lua(dict(case, op='app'))
        self.assertEqual(r1['answers'][0], 'usb')
        self.assertEqual(_files(env['stick']), ['HomenSAI/GL-MT3000/STICK-ID.json', 'HomenSAI/GL-MT3000/diag-ctl.json', 'HomenSAI/GL-MT3000/events.log',
                                                'HomenSAI/GL-MT3000/trans-log.json', 'HomenSAI/GL-MT3000/transitions-history.jsonl',
                                                'HomenSAI/GL-MT3000/transitions.json', 'HomenSAI/INDEX.html'])  # a12-111
        envp = self._env('luapy')
        rp = app_py(_scenario(envp))
        env2 = self._env('lua2')
        rl = lua(dict(_scenario(env2), op='app'))
        self._check_scenario(rl, env2)
        self.assertEqual(_norm(rp['answers']), _norm(rl['answers']))
        self.assertEqual(_codes(rp['lines']), _codes(rl['lines']))

    def _small(self, run, env):
        """full stick, ENOSPC mid-write, «stick only» without a stick, off, rotation."""
        out = {}
        out['full'] = run(dict(env, now=100.0, wall=W0, free=5, steps=[{'op': 'tick'}, {'op': 'view'}, {'op': 'flash_now'}]))
        out['nospace'] = run(dict(env, now=100.0, wall=W0, free=900, steps=[
            {'op': 'tick'}, {'op': 'event', 'line': 'x', 'n': 2}, {'op': 'nospace', 'under': env['stick']}, {'op': 'flush', 'force': True, 'now': 110.0},
            {'op': 'view'}]))
        return out

    def _check_small(self, o):
        self.assertEqual(o['full']['answers'][0], 'internal')
        self.assertEqual(o['full']['answers'][1]['code'], C('OWN-USB-FULL'))
        self.assertTrue(o['full']['answers'][2])
        self.assertEqual(o['nospace']['answers'][0], 'usb')
        self.assertFalse(o['nospace']['answers'][3])
        self.assertEqual(o['nospace']['answers'][4]['code'], C('OWN-USB-FULL'))
        self.assertEqual(o['nospace']['answers'][4]['target'], 'internal')

    def _more(self, run, mk):
        out = {}
        e = mk('only')
        with open(e['mounts'], 'w') as f:  # no stick mounted
            f.write('ubi0_1 /overlay ubifs rw 0 0\n')
        out['only'] = run(dict(e, now=100.0, wall=W0, free=900, setting=2, steps=[
            {'op': 'tick'}, {'op': 'flash_now'}, {'op': 'view'}, {'op': 'tick', 'now': 500.0}]))
        e = mk('off')
        out['off'] = run(dict(e, now=100.0, wall=W0, free=900, setting=0, steps=[
            {'op': 'tick'}, {'op': 'event', 'line': 'x'}, {'op': 'flash_now'}, {'op': 'setting', 'v': 1}, {'op': 'tick'}]))
        out['off_files'] = _files(e['stick'])
        e = mk('rot')
        steps = [{'op': 'tick'}]
        for i in range(8):
            steps += [{'op': 'event', 'line': 'y' * 200, 'n': 10, 'now': 100.0 + 10 * (i + 1)}, {'op': 'flush', 'force': True}]
        out['rot'] = run(dict(e, now=100.0, wall=W0, free=900, events_size=3000, steps=steps))
        out['rot_files'] = _files(e['stick'])
        e = mk('ro')
        out['ro_env'] = e
        return out

    def _check_more(self, o):
        self.assertEqual(o['only']['answers'][0], 'ram')
        self.assertFalse(o['only']['answers'][1])
        self.assertEqual(o['only']['answers'][2]['code'], C('OWN-USB-MISSING'))
        self.assertEqual(_codes(o['only']['lines']).count(C('OWN-USB-MISSING')), 1)  # once
        self.assertEqual(o['off']['answers'][0], 'internal')
        self.assertEqual(o['off']['answers'][1], 0)
        self.assertTrue(o['off']['answers'][2])
        self.assertEqual(o['off']['answers'][4], 'usb')  # the changed setting is looked at at once
        self.assertEqual([f for f in o['rot_files'] if 'events' in f], ['HomenSAI/GL-MT3000/events.log'] + ['HomenSAI/GL-MT3000/events.log.%d' % i for i in range(1, 5)])
        for f in o['rot_files'] + o['off_files']:
            self.assertTrue(U.allowed(f.split('/')[-1]) or f.split('/')[-1] in ('STICK-ID.json', 'INDEX.html'), f)  # a12-111: + mark, INDEX

    def test_py_small(self):
        self._check_small(self._small(app_py, self._env('s')))
        self._check_more(self._more(app_py, self._env))

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_lua_small(self):
        run = (lambda c: lua(dict(c, op='app')))
        o = self._small(run, self._env('ls'))
        self._check_small(o)
        p = self._small(app_py, self._env('lsp'))
        for k in o:
            self.assertEqual(_norm(o[k]['answers']), _norm(p[k]['answers']), k)
        m = self._more(run, lambda s: self._env('l' + s))
        self._check_more(m)
        mp = self._more(app_py, lambda s: self._env('p' + s))
        for k in ('only', 'off', 'rot'):
            self.assertEqual(_norm(m[k]['answers']), _norm(mp[k]['answers']), k)

    @unittest.skipIf(hasattr(os, 'geteuid') and os.geteuid() == 0, 'root writes into a read-only directory')
    def test_py_readonly_stick(self):
        env = self._env('rw')
        os.chmod(env['stick'], stat.S_IRUSR | stat.S_IXUSR)
        r = app_py(dict(env, now=100.0, wall=W0, free=900, steps=[{'op': 'tick'}, {'op': 'view'}]))
        self.assertEqual(r['answers'][0], 'internal')
        self.assertEqual(r['answers'][1]['why'], 'write')
        self.assertEqual(r['answers'][1]['code'], C('OWN-USB-LOST'))


class Us3Setting(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def _case(self, sub):
        env = _setup(os.path.join(self.d, sub))
        return dict(env, now=100.0, wall=W0, free=900, steps=[
            {'op': 'setting_cmd', 'action': 'set:usb_logs', 'value': '2'},
            {'op': 'setting_cmd', 'action': 'set:usb_logs', 'value': '3'},
            {'op': 'setting_cmd', 'action': 'set:usb_logs', 'value': '0'}]), env

    def test_py(self):
        case, env = self._case('py')
        r = app_py(case)
        self.assertEqual(r['answers'], [C('OWN-SETTING-SAVED'), C('OWN-SETTING-REFUSED'), C('OWN-SETTING-SAVED')])
        self.assertEqual(json.loads(Path(env['conf'], 'settings.json').read_text())['usb_logs'], 0)
        self.assertIn('usb_logs', ov_main.App.RELOAD_KEYS)
        self.assertEqual(ov_main.MAX_SETTING['usb_logs'], 2)
        self.assertEqual(ov_main.SETTINGS['usb_logs'], 0)  # owner 29.11 13:58: off until the owner chooses the stick

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_lua(self):
        case, env = self._case('lua')
        r = lua(dict(case, op='app'))
        self.assertEqual(r['answers'], [C('OWN-SETTING-SAVED'), C('OWN-SETTING-REFUSED'), C('OWN-SETTING-SAVED')])
        self.assertEqual(json.loads(Path(env['conf'], 'settings.json').read_text())['usb_logs'], 0)

    def test_py_statistics_cadence_with_a_stick(self):
        env = _setup(os.path.join(self.d, 'cad'))
        a = ov_main.App(env['conf'], env['ram'], out=lambda x: None)
        w = ov_main.App(env['conf'], env['ram'], out=lambda x: None)
        w._usb_writer = True
        now = [100.0]
        for x in (a, w):
            x.ctx.clock = lambda: now[0]
            x.ctx.wall = lambda: W0
            x.USB_MOUNTS, x.USB_HOST, x.USB_ROOTS, x.USB_PARTS = env['mounts'], env['host'], tuple(env['roots']), env['parts']
        w.usb_free = lambda d: 900
        a.settings['usb_logs'] = 1
        a.usb_spawn = lambda n: True
        a.usb_writer_alive = lambda: True
        a.usb_tick(100.0)
        w.usb_writer_step(100.0)
        a.usb_tick(100.0)
        self.assertEqual(a._usb['target'], 'usb')
        flash = Path(env['conf'], 'transitions.json')
        a._trans_sm = None
        a._trans_flash = 99.0  # a flash copy a second ago: the 10-minute cadence holds it
        now[0] = 120.0
        a.trans_done([dict(REC)])
        self.assertFalse(flash.exists())  # with a stick: no immediate flash copy
        w.usb_writer_step(120.0)  # the writer takes the spooled history
        self.assertIn('"kind":"server-change"', Path(env['base'], 'transitions-history.jsonl').read_text())
        a._usb = {'target': 'internal'}
        now[0] = 130.0
        a.trans_done([dict(REC)])
        self.assertTrue(flash.exists())  # without: at once (-103)


class Us4Wiring(unittest.TestCase):
    def _plug(self, run, d):
        """No hotplug script (the package installs no module entry point): a stick plugged in / pulled out is seen in /proc/mounts,
        read every MOUNTS_EVERY s (RAM, no write)."""
        env = _setup(d)
        stick_line = '/dev/sda1 %s vfat rw 0 0\n' % env['stick']
        bare = 'ubi0_1 /overlay ubifs rw 0 0\n'
        with open(env['mounts'], 'w') as f:
            f.write(bare)
        return run(dict(env, now=100.0, wall=W0, free=900, steps=[
            {'op': 'tick'},  # 0 no stick
            {'op': 'mounts', 'text': bare + stick_line, 'now': 110.0},  # 1 plugged in
            {'op': 'tick'},  # 2 seen at once (the first read of /proc/mounts)
            {'op': 'mounts', 'text': bare, 'now': 112.0},  # 3 pulled out
            {'op': 'tick'},  # 4 not read again before MOUNTS_EVERY
            {'op': 'tick', 'now': 126.0},  # 5 read: gone (397)
            {'op': 'tick', 'now': 142.0},  # 6 nothing changed: no look, no code
        ]))

    def _check_plug(self, r):
        self.assertEqual([r['answers'][i] for i in (0, 2, 4, 5, 6)], ['internal', 'usb', 'usb', 'internal', 'internal'])
        cs = [c for c in _codes(r['lines']) if c.startswith('VPN-OWN-39')]
        self.assertEqual(cs, [C('OWN-USB-USED'), C('OWN-USB-LOST')])

    def test_plug_seen_in_proc_mounts(self):
        d = tempfile.mkdtemp()
        try:
            r = self._plug(app_py, os.path.join(d, 'py'))
            self._check_plug(r)
            if LUA:
                rl = self._plug(lambda c: lua(dict(c, op='app')), os.path.join(d, 'lua'))
                self._check_plug(rl)
                self.assertEqual(_norm(r['answers']), _norm(rl['answers']))
        finally:
            shutil.rmtree(d, ignore_errors=True)
        self.assertFalse(HOTPLUG.exists())  # the package installs no hotplug entry of the module (test_ov_core isolation)

    def test_daemon_calls_usb_tick(self):
        py = (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        lu = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        self.assertIn('self.netwd_tick()  # lesson 12: outside the lock - a held lock never blinds the watchdog\n            self.usb_tick()', py)
        self.assertIn('self:netwd_tick()  -- lesson 12: outside the lock - a held lock never blinds the watchdog\n    self:usb_tick()', lu)

    def test_nothing_critical_on_the_stick(self):
        for name in ('mode.json', 'model.json', 'secrets.json', 'settings.json', 'gl-backup.json', 'gl-backup2.json', 'gl-journal.json',
                     'walk-state.json', 'ovpn-logins.json', 'ovpn-acct.json', 'orphan-hold', 'gl-hold.json'):
            self.assertFalse(U.allowed(name), name)
        for src in ((PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8'), (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')):
            self.assertIn("'trans-log.json'", src)
            self.assertNotIn("'mode.json'),", src.split('usb_mirror')[1].split('usb_tick')[0])


class Us5Failures(unittest.TestCase):
    """US-5 (owner 29.11 13:05: the real failure modes of USB sticks on OpenWrt / GL, private/fix-a1270/USB-STICK-FAILURES-107.ru.md):
    not mounted / another file system (400), read-only (401), file-system errors / dirty (402), I/O errors (403), USB resets / power
    (404), a slow test or write (405, held), another stick (406), NTFS through FUSE (407); both twins alike."""

    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def cases(self, tag):
        def env(name, mounts=None):
            e = _setup(os.path.join(self.d, tag, name))
            if mounts is not None:
                with open(e['mounts'], 'w') as f:
                    f.write(mounts % {'stick': e['stick']})
            return e
        bare = 'ubi0_1 /overlay ubifs rw 0 0\n'
        out = {}
        e = env('fs', bare + '/dev/sda1 %(stick)s hfsplus rw 0 0\n')
        out['fs'] = dict(e, now=100.0, wall=W0, free=900, steps=[{'op': 'tick'}, {'op': 'why'}])
        e = env('unm', bare)
        out['unm'] = dict(e, now=100.0, wall=W0, free=900, steps=[
            {'op': 'partsf', 'text': PARTS}, {'op': 'tick'}, {'op': 'why'}, {'op': 'tick', 'now': 500.0}])
        e = env('ro', bare + '/dev/sda1 %(stick)s vfat ro,relatime 0 0\n')
        out['ro'] = dict(e, now=100.0, wall=W0, free=900, steps=[{'op': 'tick'}, {'op': 'why'}])
        e = env('io')
        out['io'] = dict(e, now=100.0, wall=W0, free=900, steps=[
            {'op': 'tick'},  # 0 used
            {'op': 'klog', 'lines': ['Buffer I/O error on dev sda1, logical block 0, lost async page write', 'usb 1-1: new device']},  # 1
            {'op': 'tick', 'now': 101.0},  # 2 left at once (403), held
            {'op': 'tick', 'now': 300.0},  # 3 a later look: still held (the first hold is 5 min; no retake, no code)
            {'op': 'why'},  # 4
            {'op': 'klog', 'lines': ['Buffer I/O error on dev sda1, logical block 9']},  # 5 the same kind again within KMSG_GAP: not said
            {'op': 'tick', 'now': 600.0},  # 6
        ])
        e = env('pw')
        out['pw'] = dict(e, now=100.0, wall=W0, free=900, steps=[
            {'op': 'tick'}, {'op': 'klog', 'lines': ['[  612.1] usb 1-1: device descriptor read/64, error -71']}, {'op': 'tick', 'now': 101.0},
            {'op': 'why'}])
        e = env('fe')
        out['fe'] = dict(e, now=100.0, wall=W0, free=900, steps=[
            {'op': 'tick'}, {'op': 'klog', 'lines': ['FAT-fs (sda1): Filesystem has been set read-only']},
            {'op': 'mounts', 'text': bare + '/dev/sda1 %s vfat ro,relatime 0 0\n' % e['stick']},
            {'op': 'tick', 'now': 101.0}, {'op': 'why'}])  # 402 + at once a look: read-only (401)
        e = env('slow')
        out['slow'] = dict(e, now=100.0, wall=W0, free=900, steps=[
            {'op': 'timer', 'step': 11.0}, {'op': 'tick'}, {'op': 'why'}, {'op': 'timer', 'step': 0.0}, {'op': 'tick', 'now': 300.0},
            {'op': 'why'}])  # 405 at the test (slow twice, M-059), then held (5 min)
        e = env('slowf')
        out['slowf'] = dict(e, now=100.0, wall=W0, free=900, steps=[
            {'op': 'tick'}, {'op': 'event', 'line': 'x', 'n': 3}, {'op': 'timer', 'step': 26.0}, {'op': 'flush', 'force': True, 'now': 110.0},
            {'op': 'event', 'line': 'x', 'n': 3}, {'op': 'flush', 'force': True, 'now': 120.0},
            {'op': 'why'}, {'op': 'event', 'line': 'y'}])  # 405 at the 2nd slow write of 3 (M-060): left; a13-157: the lines wait
        e = env('chg')
        out['chg'] = dict(e, now=100.0, wall=W0, free=900, total=14800, steps=[
            {'op': 'tick'}, {'op': 'mounts', 'text': bare, 'now': 120.0}, {'op': 'tick'},
            {'op': 'total', 'v': 59000}, {'op': 'mounts', 'text': bare + '/dev/sda1 %s vfat rw 0 0\n' % e['stick'], 'now': 140.0}, {'op': 'tick'}])
        e = env('ntfs', bare + '/dev/sda1 %(stick)s fuseblk rw,user_id=0 0 0\n')
        out['ntfs'] = dict(e, now=100.0, wall=W0, free=900, steps=[{'op': 'tick'}])
        e = env('off', bare + '/dev/sda1 %(stick)s hfsplus rw 0 0\n')
        out['off'] = dict(e, now=100.0, wall=W0, free=900, setting=0, steps=[
            {'op': 'tick'}, {'op': 'klog', 'lines': ['Buffer I/O error on dev sda1, logical block 0']}, {'op': 'tick', 'now': 101.0}])
        return out

    def check(self, r):
        cs = {k: [c for c in _codes(v['lines']) if c[:9] == 'VPN-OWN-3' and c >= 'VPN-OWN-396' or c[:9] == 'VPN-OWN-4'] for k, v in r.items()}
        a = {k: v['answers'] for k, v in r.items()}
        self.assertEqual(cs['fs'], [C('OWN-USB-UNSUPPORTED')])
        self.assertEqual(a['fs'], ['internal', 'fs'])
        self.assertEqual(cs['unm'], [C('OWN-USB-UNSUPPORTED')])  # once (not again at the periodic look)
        self.assertEqual(a['unm'][2], 'unmounted')
        self.assertEqual(cs['ro'], [C('OWN-USB-READONLY')])
        self.assertEqual(cs['io'], [C('OWN-USB-USED'), C('OWN-USB-IO')])
        self.assertEqual(a['io'][1], ['ioerr'])
        self.assertEqual([a['io'][i] for i in (0, 2, 3, 4)], ['usb', 'internal', 'internal', 'held'])
        self.assertEqual(cs['pw'], [C('OWN-USB-USED'), C('OWN-USB-POWER')])
        self.assertIsNone(a['pw'][3])  # critic L-3: a USB reset only makes a look - the stick still answers, it stays in use
        self.assertEqual(cs['fe'], [C('OWN-USB-USED'), C('OWN-USB-FSERR'), C('OWN-USB-READONLY')])
        self.assertEqual(a['fe'][4], 'ro')
        self.assertEqual(cs['slow'], [C('OWN-USB-SLOW')])
        self.assertEqual([a['slow'][i] for i in (1, 2, 4, 5)], ['internal', 'slow', 'internal', 'slow'])  # no look yet: still left
        self.assertEqual(cs['slowf'], [C('OWN-USB-USED'), C('OWN-USB-SLOW')])
        self.assertTrue(a['slowf'][3])  # one slow batch keeps the stick (M-060)
        self.assertEqual(a['slowf'][6], 'slow')
        self.assertGreater(a['slowf'][7], 0)  # a13-157: kept in RAM for the next take
        self.assertEqual(cs['chg'], [C('OWN-USB-USED'), C('OWN-USB-LOST'), C('OWN-USB-USED'), C('OWN-USB-CHANGED'), C('OWN-USB-BACK')])  # a12-109: + back
        self.assertEqual(cs['ntfs'], [C('OWN-USB-USED'), C('OWN-USB-NTFS-FUSE')])
        self.assertEqual(cs['off'], [])  # off: no look, no stick findings

    def test_py(self):
        self.check({k: app_py(c) for k, c in self.cases('py').items()})

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_lua_twin(self):
        lu = {k: lua(dict(c, op='app')) for k, c in self.cases('lua').items()}
        self.check(lu)
        py = {k: app_py(c) for k, c in self.cases('lp').items()}
        for k in py:
            self.assertEqual(_norm(py[k]['answers']), _norm(lu[k]['answers']), k)
            self.assertEqual(_codes(py[k]['lines']), _codes(lu[k]['lines']), k)

    def test_kernel_lines_reach_the_stick_check(self):
        """the watchdog's /dev/kmsg reader feeds usb_klog in both twins (one reader, no `dmesg` process)"""
        py = (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        lu = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        self.assertIn("self.usb_klog(smp.get('klog')", py)
        self.assertIn('pcall(App.usb_klog,self,smp.klog)', lu)
        self.assertNotIn("['dmesg']", py.split('def usb_detect')[1].split('def usb_tick')[0])


class Us6Critic(unittest.TestCase):
    """US-6, critic CRITIC-107-OPUS: C-1 the writer never follows a link on the stick (probe.tmp / events.log / the folders as links to a
    file of the router: the file stays untouched, VPN-OWN-400 why=unsafe, the stick held); H-1 the daemon never touches the stick (a hung
    writer = the daemon falls back on the stale heartbeat, VPN-OWN-405 where=hung; the status says so), the writer process and its spawn."""

    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def cases(self, tag):
        out = {}
        for name, steps in (
                ('probe', [{'op': 'link', 'name': 'HomenSAI/GL-MT3000/probe.tmp'}, {'op': 'tick'}, {'op': 'why'}]),
                ('topdir', [{'op': 'link', 'name': 'HomenSAI', 'dir': True}, {'op': 'tick'}, {'op': 'why'}]),
                ('hostdir', [{'op': 'link', 'name': 'HomenSAI/GL-MT3000', 'dir': True}, {'op': 'tick'}, {'op': 'why'}]),
                ('events', [{'op': 'tick'}, {'op': 'link', 'name': 'HomenSAI/GL-MT3000/events.log'}, {'op': 'event', 'line': 'x', 'n': 2},
                            {'op': 'flush', 'force': True, 'now': 110.0}, {'op': 'why'}, {'op': 'tick', 'now': 300.0}, {'op': 'why'}]),
                ('rotate', [{'op': 'tick'}, {'op': 'link', 'name': 'HomenSAI/GL-MT3000/events.log.1'},
                            {'op': 'event', 'line': 'y' * 200, 'n': 20, 'now': 110.0}, {'op': 'flush', 'force': True},
                            {'op': 'event', 'line': 'z' * 200, 'n': 20, 'now': 120.0}, {'op': 'flush', 'force': True}, {'op': 'why'}]),
                ('hung', [{'op': 'tick'}, {'op': 'view'}, {'op': 'dtick', 'now': 140.0}, {'op': 'view'}, {'op': 'flash_now'},
                          {'op': 'dtick', 'now': 141.0}])):
            e = _setup(os.path.join(self.d, tag, name))
            victim = os.path.join(self.d, tag, name, 'victim')
            os.makedirs(victim)
            with open(os.path.join(victim, 'init'), 'w') as f:
                f.write('#!/bin/sh /etc/rc.common\n')
            st = []
            for s in steps:
                if s['op'] == 'link':
                    s = dict(s, under=e['stick'], to=victim if s.get('dir') else os.path.join(victim, 'init'))
                st.append(s)
            out[name] = (dict(e, now=100.0, wall=W0, free=900, events_size=3000 if name == 'rotate' else None, steps=st), victim)
        return out

    def check(self, res):
        cs = {k: [c for c in _codes(v['lines']) if c[:9] == 'VPN-OWN-4' or c[:10] in ('VPN-OWN-39',)] for k, (v, _) in res.items()}
        for k, (r, victim) in res.items():
            self.assertEqual(sorted(os.listdir(victim)), ['init'], k)
            with open(os.path.join(victim, 'init')) as f:
                self.assertEqual(f.read(), '#!/bin/sh /etc/rc.common\n', k + ': the router file is untouched')
        for k in ('probe', 'topdir', 'hostdir'):
            self.assertEqual(res[k][0]['answers'][1:], ['internal', 'unsafe'], k)
            self.assertEqual(cs[k], [C('OWN-USB-UNSUPPORTED')], k)
        ev = res['events'][0]['answers']
        self.assertEqual(ev[0], 'usb')
        self.assertFalse(ev[3])
        self.assertEqual(ev[4], 'unsafe')
        self.assertEqual(ev[6], 'unsafe')  # not taken again before the hold ends (5 min, then 30, 120) / a new plug
        self.assertEqual(cs['events'], [C('OWN-USB-USED'), C('OWN-USB-UNSUPPORTED')])
        self.assertEqual(res['rotate'][0]['answers'][-1], 'unsafe')
        h = res['hung'][0]['answers']
        self.assertEqual(h[0], 'usb')
        self.assertEqual(h[1]['target'], 'usb')
        self.assertEqual(h[2], 'internal')  # 40 s without the writer's heartbeat
        self.assertEqual(h[3], {'setting': 1, 'target': 'internal', 'why': 'hung', 'code': C('OWN-USB-USED'), 'lost': 0, 'errs': 0})
        self.assertTrue(h[4])
        self.assertEqual(cs['hung'], [C('OWN-USB-USED'), C('OWN-USB-SLOW')])  # said once

    def test_py(self):
        self.check({k: (app_py(c), v) for k, (c, v) in self.cases('py').items()})

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_lua_twin(self):
        lu = {k: (lua(dict(c, op='app')), v) for k, (c, v) in self.cases('lua').items()}
        self.check(lu)
        py = {k: (app_py(c), v) for k, (c, v) in self.cases('lp').items()}
        for k in py:
            self.assertEqual(_norm(py[k][0]['answers']), _norm(lu[k][0]['answers']), k)
            self.assertEqual(_codes(py[k][0]['lines']), _codes(lu[k][0]['lines']), k)

    def test_daemon_side_never_touches_the_stick(self):
        """H-1: the daemon's functions use RAM only - no stick write / lstat / statvfs / probe in them (both twins, by the source)."""
        py = (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        lu = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        dpy = py.split('# ---- the daemon side (RAM only) ----')[1].split('    STOPS_KEEP = 20')[0]
        dlu = lu.split('-- ---- the daemon side (RAM only) ----')[1].split('-- a12-82: the transition statistics')[0]
        for bad in ('usb_probe', '_usb_append', '_usb_copy(', 'usb_write_batch', 'usb_detect', 'statvfs', 'usb_free', 'fsync', 'usb_base'):
            self.assertNotIn(bad, dpy, bad)
        for bad in ('usb_probe', 'usb_append', 'usb_write_file', 'usb_write_batch', 'usb_detect', 'statvfs', 'usb_free', 'usb_base'):
            self.assertNotIn(bad, dlu, bad)
        loop_py = py.split('def cmd_daemon(self):')[1].split('def daemon_retire')[0]
        self.assertNotIn('usb_writer_step', loop_py)
        self.assertIn("'usb-writer': app.cmd_usb_writer", py)
        self.assertIn("['usb-writer']=function(self,dpid) return self:cmd_usb_writer(dpid) end", lu)

    def test_spawn_and_the_writer_loop(self):
        e = _setup(os.path.join(self.d, 'sp'))
        a = ov_main.App(e['conf'], e['ram'], out=lambda x: None)
        a.root = os.path.join(self.d, 'sp')
        self.assertTrue(a.usb_spawn(100.0))
        argv = json.loads(Path(a.root, 'usb-spawned.json').read_text())
        self.assertEqual(argv[-3:-1], ['--ram', e['ram']][1:] + ['usb-writer'])
        self.assertEqual(argv[-1], str(os.getpid()))
        self.assertFalse(a.usb_spawn(110.0))  # at most every 30 s
        w = ov_main.App(e['conf'], e['ram'], out=lambda x: None)
        w.USB_MOUNTS, w.USB_HOST, w.USB_ROOTS, w.USB_PARTS = e['mounts'], e['host'], tuple(e['roots']), e['parts']
        w.usb_free = lambda d: 900
        ov_main.ov_exec.write_json(os.path.join(e['ram'], 'usb-cmd.json'), {'setting': 1}, sync=False)
        self.assertEqual(w.cmd_usb_writer('999999999'), C('OWN-PLAN-NOOP'))  # the daemon is gone: one step, then the end
        self.assertEqual(ov_main.ov_exec.read_json(os.path.join(e['ram'], 'usb.json'))['target'], 'usb')
        self.assertTrue(os.path.exists(os.path.join(e['ram'], 'usb-writer.pid')))
        self.assertTrue(os.listdir(os.path.join(e['ram'], 'usb-notes')))  # the code waits for the daemon

    def _legacy(self, run, tag):
        e = _setup(os.path.join(self.d, tag))
        os.makedirs(os.path.join(e['stick'], 'homensai', 'GL-MT3000'))
        with open(os.path.join(e['stick'], 'homensai', 'GL-MT3000', 'events.log'), 'w') as f:
            f.write('old line\n')
        r = run(dict(e, now=100.0, wall=W0, free=900, steps=[{'op': 'tick'}]))
        return r, e

    def test_old_lower_case_folder_renamed_once(self):
        """owner 29.11 14:05: the folder is «HomenSAI»; an old «homensai» (a case-sensitive file system) is renamed once, its files kept."""
        runs = [('py', app_py)] + ([('lua', lambda c: lua(dict(c, op='app')))] if LUA else [])
        for tag, run in runs:
            r, e = self._legacy(run, tag)
            self.assertEqual(r['answers'], ['usb'], tag)
            names = sorted(os.listdir(e['stick']))
            if names != ['HomenSAI']:  # a case-insensitive host file system shows the folder under its old name
                self.assertEqual([n.lower() for n in names], ['homensai'], tag)
            self.assertIn('old line', Path(e['stick'], names[0], 'GL-MT3000', 'events.log').read_text(), tag)

    def test_path_and_node_rules(self):
        for p, ok in (('/tmp/mountd/disk1_part1', True), ('/mnt/hslogs', True), ("/mnt/a'b", False), ('/mnt/a b', False), ('/mnt/../etc', False),
                      ('/mnt//x', False), ('/mnt/x/', False), ('mnt/x', False), ('/mnt/x\ny', False)):
            self.assertEqual(U.path_ok(p), ok, p)
        self.assertEqual(U.check_node({'type': 'lnk', 'dev': 1, 'nlink': 1}, 1, 'reg'), 'link')
        self.assertEqual(U.check_node({'type': 'reg', 'dev': 2, 'nlink': 1}, 1, 'reg'), 'dev')
        self.assertEqual(U.check_node({'type': 'reg', 'dev': 1, 'nlink': 2}, 1, 'reg'), 'nlink')
        self.assertEqual(U.check_node({'type': 'other', 'dev': 1, 'nlink': 1}, 1, 'reg'), 'type')
        self.assertEqual(U.check_node(None, 1, 'reg'), 'absent')
        self.assertEqual(U.stat_line('symbolic link|2049|1|11\n'), {'type': 'lnk', 'dev': 2049, 'nlink': 1, 'size': 11})
        self.assertEqual(U.stat_line('regular empty file|5|1|0'), {'type': 'reg', 'dev': 5, 'nlink': 1, 'size': 0})
        self.assertIsNone(U.stat_line('garbage'))


class StickHoldCap(unittest.TestCase):
    """Owner 01.12 ~19:45: a held stick is held 5 minutes, then 20 minutes - within 5..20 min and never longer (was 5 -> 30 ->
    120 min). Every hold in a row, however many, stays at most 1200 s. Both twins alike."""

    NS = [1, 2, 3, 4, 5, 10, 100, 0, -1, None, 2.5, True]

    def steps(self):
        return [{'op': 'holdfor', 'n': n} for n in self.NS]

    def check(self, r):
        self.assertEqual(r[:2], [300, 1200])  # 5 min, then 20 min
        self.assertEqual(r[2:7], [1200] * 5)  # repeated holds: never past 20 min
        self.assertEqual(r[7:], [300] * 5)  # a bad count = the first hold
        for x in r:
            self.assertGreaterEqual(x, 300)
            self.assertLessEqual(x, 1200)

    def test_py(self):
        self.assertEqual(tuple(U.HOLD_STEPS), (300, 1200))
        self.assertLessEqual(U.BAD_HOLD, 1200)
        self.check(unit_py(self.steps()))

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_lua_twin(self):
        self.check(lua({'op': 'unit', 'steps': self.steps()}))


class Us7Matrix(unittest.TestCase):
    """US-7, the failure matrix USB-FAILURE-MATRIX-107 §7 (both twins alike):
    T01 hysteresis 40 / 20 MB and holds in a row with ONE code (M-094 / M-011); T03 a stick taken again gets every copy (M-014);
    T04 a folder swapped for a link after the take: the router file untouched (M-126), Lua without nixio: no stick (M-128);
    T05 sticky choice, labels, several unmarked sticks = none (M-012); T06 one slow test / one slow batch is no verdict (M-059 / M-060);
    T26 only a stick plugged in again loses its hold (M-033); T27 a full RAM spool counts the lost lines (M-029);
    T29 an internal error is counted and said (M-032), the chosen stick absent for hours = one reminder a day (M-001)."""

    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def cases(self, tag):
        out = {}

        def env(name):
            e = _setup(os.path.join(self.d, tag, name))
            e['stick2'] = os.path.join(self.d, tag, name, 'tmp', 'mountd', 'disk2_part1')
            os.makedirs(e['stick2'])
            e['victim'] = os.path.join(self.d, tag, name, 'victim')
            os.makedirs(e['victim'])
            with open(os.path.join(e['victim'], 'init'), 'w') as f:
                f.write('keep\n')
            return e
        bare = 'ubi0_1 /overlay ubifs rw 0 0\n'
        e = env('hyst')
        out['hyst'] = (dict(e, now=100.0, wall=W0, free=30, steps=[
            {'op': 'tick'}, {'op': 'free', 'free': 41}, {'op': 'tick', 'now': 400.0}, {'op': 'free', 'free': 25},
            {'op': 'tick', 'now': 700.0}, {'op': 'free', 'free': 19}, {'op': 'tick', 'now': 1000.0}]), e)
        e = env('flap')
        out['flap'] = (dict(e, now=100.0, wall=W0, free=900, steps=[
            {'op': 'tick'}, {'op': 'nospace', 'under': e['stick']},
            {'op': 'event', 'line': 'a'}, {'op': 'flush', 'force': True, 'now': 110.0},  # 3 fails: hold 5 min, FULL said
            {'op': 'tick', 'now': 300.0},  # 4 held
            {'op': 'tick', 'now': 420.0},  # 5 taken again (silent)
            {'op': 'event', 'line': 'b'}, {'op': 'flush', 'force': True, 'now': 430.0},  # 7 fails: hold 20 min (owner 01.12: was 30), silent
            {'op': 'tick', 'now': 1500.0},  # 8 still held
            {'op': 'tick', 'now': 1800.0},  # 9 taken again at the next look after the hold (430 + 1200; silent)
            {'op': 'why'},  # 10
            {'op': 'event', 'line': 'c'}, {'op': 'flush', 'force': True, 'now': 1810.0},  # 12 fails a third time: still 20 min (never 120)
            {'op': 'tick', 'now': 2900.0},  # 13 still held
            {'op': 'tick', 'now': 3210.0}]), e)  # 14 taken again at the next look (2900 + 300) after the hold (1810 + 1200 = 3010;
            # with the old third step, 120 min, it would still be held): the hold never grows past 20 min
        e = env('copies')
        out['copies'] = (dict(e, now=100.0, wall=W0, free=900, steps=[
            {'op': 'tick'}, {'op': 'mounts', 'text': bare, 'now': 120.0}, {'op': 'tick'},
            {'op': 'rm', 'path': os.path.join(e['stick'], 'HomenSAI')},  # another (empty) stick in the same port
            {'op': 'mounts', 'text': bare + '/dev/sda1 %s vfat rw 0 0\n' % e['stick'], 'now': 140.0},
            {'op': 'tick'}, {'op': 'tick', 'now': 150.0}]), e)
        e = env('swap')
        out['swap'] = (dict(e, now=100.0, wall=W0, free=900, steps=[
            {'op': 'tick'}, {'op': 'link', 'name': 'HomenSAI/GL-MT3000', 'dir': True, 'under': e['stick'], 'to': e['victim']},
            {'op': 'event', 'line': 'z', 'n': 2},
            {'op': 'flush', 'force': True, 'now': 110.0}, {'op': 'why'}]), e)
        two = bare + '/dev/sda1 %s vfat rw 0 0\n/dev/sdb1 %s vfat rw 0 0\n'
        e = env('many')
        with open(e['mounts'], 'w') as f:
            f.write(two % (e['stick'], e['stick2']))
        out['many'] = (dict(e, now=100.0, wall=W0, free=900, steps=[
            {'op': 'tick'}, {'op': 'why'}, {'op': 'labels', 'text': '/dev/sdb1: UUID="1" LABEL="HSLOGS" TYPE="exfat"\n'},
            {'op': 'tick', 'now': 400.0}, {'op': 'labels', 'text': ''}, {'op': 'free', 'free': 50}, {'op': 'tick', 'now': 800.0}]), e)
        e = env('slow1')
        out['slow1'] = (dict(e, now=100.0, wall=W0, free=900, steps=[{'op': 'timer_seq', 'seq': [0, 10.5]}, {'op': 'tick'}]), e)
        slow = [{'op': 'tick'}, {'op': 'event', 'line': 'before'}, {'op': 'timer', 'step': 26.0}, {'op': 'flush', 'force': True, 'now': 110.0},
                {'op': 'event', 'line': 'second'}, {'op': 'flush', 'force': True, 'now': 120.0}, {'op': 'timer', 'step': 0.0},
                {'op': 'event', 'line': 'while-held', 'n': 3}, {'op': 'tick', 'now': 300.0}, {'op': 'event', 'line': 'later'}]
        e = env('waits')  # a13-157: slow twice = held 5 min; its lines are written when the stick is taken again
        out['waits'] = (dict(e, now=100.0, wall=W0, free=900, steps=slow + [
            {'op': 'tick', 'now': 730.0}, {'op': 'flush', 'force': True, 'now': 740.0}]), e)
        for key, name in (('eiobatch', None), ('eiohist', U.HIST)):  # Codex round 2: a batch whose write failed waits too, no part written twice
            e = env(key)
            out[key] = (dict(e, now=100.0, wall=W0, free=900, steps=[
                {'op': 'tick'}, {'op': 'event', 'line': 'one', 'n': 2}, {'op': 'hist', 'rec': REC}, dict({'op': 'eio'}, **({'name': name} if name else {})),
                {'op': 'flush', 'force': True, 'now': 110.0}, {'op': 'eio_off'}, {'op': 'event', 'line': 'two'}, {'op': 'tick', 'now': 730.0},
                {'op': 'flush', 'force': True, 'now': 740.0}]), e)
        e = env('waitgone')  # the stick is pulled out while held: nothing is kept
        out['waitgone'] = (dict(e, now=100.0, wall=W0, free=900, steps=slow + [
            {'op': 'mounts', 'text': bare, 'now': 310.0}, {'op': 'tick', 'now': 700.0}, {'op': 'event', 'line': 'z'}]), e)
        e = env('replug')
        with open(e['mounts'], 'w') as f:
            f.write(two % (e['stick'], e['stick2']))
        out['replug'] = (dict(e, now=100.0, wall=W0, free=900, labels='/dev/sda1: LABEL="HSDATA"\n', steps=[
            {'op': 'tick'}, {'op': 'klog', 'lines': ['Buffer I/O error on dev sda1, logical block 1']}, {'op': 'tick', 'now': 101.0},  # held
            {'op': 'mounts', 'text': bare + '/dev/sda1 %s vfat rw 0 0\n' % e['stick'], 'now': 120.0}, {'op': 'tick'},  # sdb1 pulled: still held
            {'op': 'why'},
            {'op': 'mounts', 'text': bare, 'now': 140.0}, {'op': 'tick'},
            {'op': 'mounts', 'text': bare + '/dev/sda1 %s vfat rw 0 0\n' % e['stick'], 'now': 160.0}, {'op': 'tick'}]), e)  # sda1 again: taken
        e = env('spool')
        out['spool'] = (dict(e, now=100.0, wall=W0, free=900, steps=[
            {'op': 'tick'}, {'op': 'spoolfill'}, {'op': 'event', 'line': 'q', 'n': 4}, {'op': 'flush', 'force': True, 'now': 110.0},
            {'op': 'dview'}]), e)
        e = env('raise')
        out['raise'] = (dict(e, now=100.0, wall=W0, free=900, steps=[
            {'op': 'tick'}, {'op': 'raise'}, {'op': 'dtick', 'now': 110.0}, {'op': 'dtick', 'now': 120.0}, {'op': 'dview'}]), e)
        e = env('absent')
        with open(e['mounts'], 'w') as f:
            f.write(bare)
        out['absent'] = (dict(e, now=100.0, wall=W0, free=900, steps=[
            {'op': 'tick'}, {'op': 'dtick', 'now': 100.0 + 6 * 3600}, {'op': 'dtick', 'now': 100.0 + 7 * 3600},
            {'op': 'dtick', 'now': 100.0 + 31 * 3600}]), e)
        return out

    def codes_of(self, r):
        return [c for c in _codes(r['lines']) if c >= 'VPN-OWN-396' and c <= 'VPN-OWN-409']

    def check(self, res):
        a = {k: v[0]['answers'] for k, v in res.items()}
        cs = {k: self.codes_of(v[0]) for k, v in res.items()}
        self.assertEqual([a['hyst'][i] for i in (0, 2, 4, 6)], ['internal', 'usb', 'usb', 'internal'])  # 40 to take, 20 to keep
        self.assertEqual(cs['hyst'], [C('OWN-USB-FULL'), C('OWN-USB-USED'), C('OWN-USB-FULL')])
        self.assertEqual([a['flap'][i] for i in (0, 4, 5, 8, 9, 13, 14)], ['usb', 'internal', 'usb', 'internal', 'usb', 'internal', 'usb'])
        self.assertEqual(cs['flap'], [C('OWN-USB-USED'), C('OWN-USB-FULL')])  # ONE code for the whole flap (M-011)
        self.assertEqual(a['copies'][5], 'usb')
        st2 = res['copies'][1]['stick']
        self.assertTrue(os.path.exists(os.path.join(st2, 'HomenSAI', 'GL-MT3000', 'trans-log.json')))  # M-014: the copies again
        self.assertFalse(a['swap'][3])
        self.assertEqual(a['swap'][4], 'unsafe')
        self.assertEqual(sorted(os.listdir(res['swap'][1]['victim'])), ['init'])  # M-126: nothing written outside the stick
        self.assertEqual(Path(res['swap'][1]['victim'], 'init').read_text(), 'keep\n')
        self.assertEqual(cs['many'][:1], [C('OWN-USB-UNSUPPORTED')])
        self.assertEqual(a['many'][1], 'many')
        self.assertEqual(a['many'][3], 'usb')  # the labelled stick (HSLOGS)
        self.assertEqual(a['many'][6], 'usb')  # sticky: it stays (and holds our folder now)
        self.assertEqual(a['slow1'], [True, 'usb'])  # one slow test (10.5 s) is repeated and passes: no hold (M-059)
        self.assertEqual(cs['slow1'], [C('OWN-USB-USED')])
        self.assertEqual(cs['replug'], [C('OWN-USB-USED'), C('OWN-USB-IO'), C('OWN-USB-USED')])
        self.assertEqual(a['replug'][5], 'held')  # another stick pulled: the hold of sda1 stays (M-033)
        self.assertEqual(a['replug'][9], 'usb')  # sda1 plugged in again: a new chance
        self.assertEqual([a['waits'][i] for i in (0, 8, 10)], ['usb', 'internal', 'usb'])
        lines = [x.split(' ', 2)[2] for x in Path(res['waits'][1]['stick'], 'HomenSAI', 'GL-MT3000', 'events.log').read_text().splitlines()]
        mine = [x for x in lines if x.split(' ')[0] in ('before', 'second', 'while-held', 'later')]
        self.assertEqual(mine, ['before 1', 'second 1', 'while-held 1', 'while-held 2', 'while-held 3', 'later 1'])  # all, once, in order
        for key in ('eiobatch', 'eiohist'):
            d = Path(res[key][1]['stick'], 'HomenSAI', 'GL-MT3000')
            mine = [x.split(' ', 2)[2] for x in (d / 'events.log').read_text().splitlines() if x]
            self.assertEqual([x for x in mine if x.split(' ')[0] in ('one', 'two')], ['one 1', 'one 2', 'two 1'], key)
            self.assertEqual(len([x for x in (d / U.HIST).read_text().splitlines() if x]), 1, key)
        self.assertEqual(a['waitgone'][12], 0)
        self.assertGreaterEqual(a['spool'][4]['lost'], 4)  # M-029: the 4 lines counted
        self.assertEqual(a['raise'][4]['errs'], 2)  # M-032: counted every time
        self.assertEqual(cs['raise'], [C('OWN-USB-USED'), C('OWN-USB-INTERNAL')])  # said once per hour
        self.assertEqual(cs['absent'].count(C('OWN-USB-ABSENT-LONG')), 2)  # after 6 h, then again a day later (M-001)

    def test_py(self):
        self.check({k: (app_py(c), e) for k, (c, e) in self.cases('py').items()})

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_lua_twin(self):
        lu = {k: (lua(dict(c, op='app')), e) for k, (c, e) in self.cases('lua').items()}
        self.check(lu)
        py = {k: (app_py(c), e) for k, (c, e) in self.cases('lp').items()}
        for k in py:
            self.assertEqual(_norm(py[k][0]['answers']), _norm(lu[k][0]['answers']), k)
            self.assertEqual(self.codes_of(py[k][0]), self.codes_of(lu[k][0]), k)

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_lua_without_nixio_uses_no_stick(self):
        e = _setup(os.path.join(self.d, 'nn'))
        r = lua(dict(e, op='app', now=100.0, wall=W0, free=900, steps=[{'op': 'nonixio'}, {'op': 'tick'}, {'op': 'why'}]))
        self.assertEqual(r['answers'][1:], ['internal', 'tool'])
        self.assertEqual(self.codes_of(r), [C('OWN-USB-UNSUPPORTED')])
        self.assertFalse(os.path.exists(os.path.join(e['stick'], 'HomenSAI')))  # nothing created on the stick


class Us8Core(unittest.TestCase):
    """US-8, a12-108 (owner 29.11 13:48 «все данные должны браться из одного ядра данных, чтобы не было различий»): the daemon publishes
    ONE snapshot per loop (<ram>/core.json: v, seq, t, boot, up ...); the status takes 'core' verbatim and its 'logs' from it; the stick's
    1-second state file holds exactly the same lines - for the same seq the page and the stick show the identical object. Both twins."""

    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def case(self, tag):
        e = _setup(os.path.join(self.d, tag))
        with open(os.path.join(e['conf'], 'model.json'), 'w') as f:
            json.dump({'servers': [{'id': 's1'}], 'tunnels': [{'id': 't1', 'active': 's1', 'dev': 'wg0'}],
                       'channels': [{'id': 'c1', 'role': 'pair', 'active': 't1', 'members': ['t1']}]}, f)
        with open(os.path.join(e['ram'], 'ctl.json'), 'w') as f:
            json.dump({'wan': 'up'}, f)
        return dict(e, now=100.0, wall=W0, free=900, steps=[
            {'op': 'tick'}, {'op': 'publish', 'now': 101.0}, {'op': 'coreview'}, {'op': 'publish', 'now': 102.0}, {'op': 'coreview'},
            {'op': 'flush', 'force': True, 'now': 106.0}]), e

    def stick_lines(self, e):
        base = os.path.join(e['stick'], 'HomenSAI', 'GL-MT3000', 'days', '2027-01-15', 'state-1s')  # a12-108 (e): the day folders
        out = {}
        for n in sorted(os.listdir(base)):
            if U.rec_ok(n):
                for line in Path(base, n).read_text().splitlines():
                    x = json.loads(line)
                    out[x['seq']] = x
        return out

    def check(self, r, e):
        a = r['answers']
        p1, v1, p2, v2 = a[1], a[2], a[3], a[4]
        self.assertTrue(a[5])
        self.assertEqual(v1[0], p1)  # the page reads the published object as it is
        self.assertEqual(v2[0], p2)
        self.assertEqual(p2['seq'], p1['seq'] + 1)
        self.assertEqual(v2[1], p2['logs'])  # the status 'logs' come from the core (one source)
        lines = self.stick_lines(e)
        self.assertEqual(_norm(lines[p1['seq']]), _norm(p1))  # the stick line of the same seq = the page's object
        self.assertEqual(_norm(lines[p2['seq']]), _norm(p2))
        for x in (p1, p2):
            self.assertEqual(x['mode'], 'off')
            self.assertEqual(x['wan'], 'up')
            self.assertEqual(x['channels'], [{'id': 'c1', 'role': 'pair', 'carrier': 't1', 'server': 's1'}])
            self.assertEqual(x['t'], W0)
            self.assertIn('boot', x)
            self.assertEqual(x['logs']['target'], 'usb')
        self.assertEqual(p1['up'], 101.0)
        self.assertEqual(os.listdir(os.path.join(e['stick'], 'HomenSAI', 'GL-MT3000', 'days', '2027-01-15', 'state-1s')), ['08.jsonl'])
        self.assertFalse([n for n in os.listdir(os.path.join(e['stick'], 'HomenSAI', 'GL-MT3000')) if n.startswith('state-')])

    def test_py(self):
        c, e = self.case('py')
        self.check(app_py(c), e)

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_lua_twin(self):
        c, e = self.case('lua')
        self.check(lua(dict(c, op='app')), e)

    def test_slow_stick_loses_nothing(self):
        """a13-158 (the stand 27.12): batches of 15 s keep the stick; two of 26 s let it rest, the 1-second states of that time wait."""
        for twin in ('py', 'lua') if LUA else ('py',):
            c, e = self.case('slow-' + twin)
            t = [{'op': 'tick'}, {'op': 'timer', 'step': 15.0}]
            for k in range(4):
                t += [{'op': 'publish', 'now': 110.0 + 10 * k}, {'op': 'flush', 'force': True, 'now': 111.0 + 10 * k}]
            t += [{'op': 'why'}, {'op': 'timer', 'step': 26.0}]
            for k in range(2):
                t += [{'op': 'publish', 'now': 150.0 + 10 * k}, {'op': 'flush', 'force': True, 'now': 151.0 + 10 * k}]
            t += [{'op': 'why'}, {'op': 'timer', 'step': 0.0}, {'op': 'publish', 'now': 200.0}, {'op': 'publish', 'now': 201.0},
                  {'op': 'tick', 'now': 300.0}, {'op': 'publish', 'now': 301.0}, {'op': 'tick', 'now': 730.0},
                  {'op': 'flush', 'force': True, 'now': 740.0}, {'op': 'why'}]
            c = dict(c, steps=t)
            r = app_py(c) if twin == 'py' else lua(dict(c, op='app'))
            self.assertNotIn(r['answers'][10], ('slow', 'held', 'write'), twin)
            self.assertIn(r['answers'][16], ('slow', 'held'), twin)
            self.assertEqual(sorted(self.stick_lines(e)), list(range(1, 10)), twin)  # every second is there

    def test_status_reads_the_core(self):
        py = (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        lu = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        self.assertIn("'logs': self.core_logs(),", py)
        self.assertIn("'core': self.core_view(),", py)
        self.assertIn('st.logs=self:core_logs()', lu)
        self.assertIn('st.core=self:core_view() or json.null', lu)
        self.assertIn('self.core_publish()  # a12-108', py)
        self.assertIn('self:core_publish()  -- a12-108', lu)


DISK_ID = 'SanDisk Ultra Fit 4C530001'


def _usb_sys(sysd, name='sda', usb=True):
    """Critic 108 H-2 / M-4: a sysfs layout like the router's: /sys/block/<name> -> ../devices/.../usb1/1-1/1-1:1.0/host0/target0:0:0/
    0:0:0:0/block/<name>, its device -> the SCSI device (vendor, model), the USB device 1-1 (idVendor, serial). usb=False: a disk that is
    not on the USB bus (an internal controller)."""
    top = os.path.join(sysd, 'devices', 'platform', 'xhci', 'usb1', '1-1') if usb else os.path.join(sysd, 'devices', 'platform', 'ahci', 'ata1')
    scsi = os.path.join(top, '1-1:1.0', 'host0', 'target0:0:0', '0:0:0:0')
    os.makedirs(os.path.join(scsi, 'block', name))
    for n, v in (('vendor', 'SanDisk \n'), ('model', 'Ultra Fit       \n')):
        Path(scsi, n).write_text(v)
    for n, v in (('idVendor', '0781\n'), ('serial', '4C530001\n')):
        Path(top, n).write_text(v)
    os.symlink(os.path.join('..', '..'), os.path.join(scsi, 'block', name, 'device'))
    os.makedirs(os.path.join(sysd, 'block'), exist_ok=True)
    os.symlink(os.path.join(scsi, 'block', name), os.path.join(sysd, 'block', name))


class Us9TwoPartitions(unittest.TestCase):
    """US-9, a12-108 (owner 29.11 14:24; stand fact 29.11: GL 4.x has no sfdisk / fdisk / parted / blockdev): the two-partition stick
    HSKIT (exFAT, the kit) + HSDATA (ext4, the logs) found by the labels; «Подготовить флешку» with the typed word: refused at once without
    it / with the stick off, refused by the writer without mkfs.exfat / mkfs.ext4; the writer writes the MBR itself (first MiB zeroed,
    the 512-byte table), makes the kernel read it (sysfs delete + SCSI rescan, /dev/sdX1 and 2 within 20 s - else 437 step=reread), then
    mkfs.exfat HSKIT, mkfs.ext4 HSDATA, block mount; a failed step stops the plan. Both twins."""

    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def cases(self, tag):
        def env(name, parts_appear=True, usb=True):
            e = _setup(os.path.join(self.d, tag, name))
            e['kitdir'] = os.path.join(self.d, tag, name, 'tmp', 'mountd', 'disk1_part1')
            e['datadir'] = os.path.join(self.d, tag, name, 'tmp', 'mountd', 'disk1_part2')
            os.makedirs(e['datadir'])
            with open(e['mounts'], 'w') as f:
                f.write('ubi0_1 /overlay ubifs rw 0 0\n/dev/sda1 %s exfat rw 0 0\n/dev/sda2 %s ext4 rw 0 0\n' % (e['kitdir'], e['datadir']))
            with open(e['parts'], 'w') as f:
                f.write('major minor  #blocks  name\n   8        0   15155200 sda\n   8        1    2097152 sda1\n   8        2   13056000 sda2\n')
            dev = os.path.join(self.d, tag, name, 'dev')
            sysd = os.path.join(self.d, tag, name, 'sys')
            os.makedirs(dev)
            _usb_sys(sysd, usb=usb)
            os.makedirs(os.path.join(sysd, 'class', 'scsi_host', 'host0'))
            with open(os.path.join(dev, 'sda'), 'wb') as f:
                f.write(b'\xab' * (2 * 1024 * 1024))
            if parts_appear:
                for p in ('sda1', 'sda2'):
                    open(os.path.join(dev, p), 'wb').close()
            e['devdir'], e['sysdir'] = dev, sysd
            return e
        lb = '/dev/sda1: UUID="A" LABEL="HSKIT" TYPE="exfat"\n/dev/sda2: UUID="B" LABEL="HSDATA" TYPE="ext4"\n'
        full = ['mkfs.exfat', 'mkfs.ext4']
        out = {}
        e = env('roles')
        out['roles'] = (dict(e, now=100.0, wall=W0, free=900, labels=lb, steps=[{'op': 'tick'}, {'op': 'wstate'}]), e)
        e = env('prep')
        out['prep'] = (dict(e, now=100.0, wall=W0, free=900, labels=lb, tools=full, steps=[
            {'op': 'tick'}, {'op': 'prepask', 'name': 'sda', 'word': 'erase'},
            {'op': 'prepask', 'name': 'sda', 'word': 'ERASE', 'size': 14800, 'disk': DISK_ID},
            {'op': 'tick', 'now': 110.0}, {'op': 'runs'}, {'op': 'pstate'}]), e)
        e = env('pmfail')  # fix usbfsck: the new partitions cannot be mounted (GL: no mount sections, mount fails) = 437 step=mountd
        out['pmfail'] = (dict(e, now=100.0, wall=W0, free=900, labels=lb, tools=full, rcs={'mount': 32}, steps=[
            {'op': 'tick'}, {'op': 'prepask', 'name': 'sda', 'word': 'ERASE', 'size': 14800, 'disk': DISK_ID}, {'op': 'tick', 'now': 110.0},
            {'op': 'runs'}, {'op': 'wstate'}]), e)
        e = env('notool')
        out['notool'] = (dict(e, now=100.0, wall=W0, free=900, labels=lb, tools=['mkfs.ext4'], steps=[
            {'op': 'tick'}, {'op': 'prepask', 'name': 'sda', 'word': 'СТЕРЕТЬ', 'size': 14800, 'disk': DISK_ID}, {'op': 'tick', 'now': 110.0},
            {'op': 'runs'}]), e)
        e = env('fail')
        out['fail'] = (dict(e, now=100.0, wall=W0, free=900, labels=lb, tools=full, rcs={'mkfs.ext4': 1}, steps=[
            {'op': 'tick'}, {'op': 'prepask', 'name': 'sda', 'word': 'ERASE', 'size': 14800, 'disk': DISK_ID}, {'op': 'tick', 'now': 110.0},
            {'op': 'runs'}, {'op': 'wstate'}]), e)
        e = env('reread', parts_appear=False)
        out['reread'] = (dict(e, now=100.0, wall=W0, free=900, labels=lb, tools=full, steps=[
            {'op': 'tick'}, {'op': 'prepask', 'name': 'sda', 'word': 'ERASE', 'size': 14800, 'disk': DISK_ID}, {'op': 'tick', 'now': 110.0},
            {'op': 'runs'}]), e)
        # critic 108 H-2: a stale request, a dead writer, another disk; M-4: not on the USB bus, an active swap, a failed unmount
        g = dict(name='sda', word='ERASE', size=14800, disk=DISK_ID)
        e = env('stale')
        out['stale'] = (dict(e, now=100.0, wall=W0, free=900, labels=lb, tools=full, steps=[
            {'op': 'tick'}, dict(g, op='prepask'), {'op': 'tick', 'now': 300.0}, {'op': 'runs'}]), e)
        e = env('dead')
        out['dead'] = (dict(e, now=100.0, wall=W0, free=900, labels=lb, tools=full, steps=[
            {'op': 'tick'}, {'op': 'writer_dead'}, dict(g, op='prepask'), {'op': 'tick', 'now': 110.0}, {'op': 'runs'}]), e)
        e = env('size')
        out['size'] = (dict(e, now=100.0, wall=W0, free=900, labels=lb, tools=full, steps=[
            {'op': 'tick'}, dict(g, op='prepask', size=15000), {'op': 'tick', 'now': 110.0}, {'op': 'runs'}]), e)
        e = env('ident')
        out['ident'] = (dict(e, now=100.0, wall=W0, free=900, labels=lb, tools=full, steps=[
            {'op': 'tick'}, dict(g, op='prepask', disk='Kingston DataTraveler 1'), {'op': 'tick', 'now': 110.0}, {'op': 'runs'}]), e)
        e = env('nodisk')
        out['nodisk'] = (dict(e, now=100.0, wall=W0, free=900, labels=lb, tools=full, steps=[
            {'op': 'tick'}, {'op': 'prepask', 'name': 'sda', 'word': 'ERASE'}]), e)  # an old page without size / disk
        e = env('bus', usb=False)
        out['bus'] = (dict(e, now=100.0, wall=W0, free=900, labels=lb, tools=full, steps=[
            {'op': 'tick'}, dict(g, op='prepask'), {'op': 'tick', 'now': 110.0}, {'op': 'runs'}]), e)
        e = env('swap')
        out['swap'] = (dict(e, now=100.0, wall=W0, free=900, labels=lb, tools=full, steps=[
            {'op': 'tick'}, {'op': 'swaps', 'text': 'Filename\tType\tSize\tUsed\tPriority\n/dev/sda2 partition 1048572 0 -2\n'},
            dict(g, op='prepask'), {'op': 'tick', 'now': 110.0}, {'op': 'runs'}]), e)
        e = env('umount')
        out['umount'] = (dict(e, now=100.0, wall=W0, free=900, labels=lb, tools=full, rcs={'umount': 1}, steps=[
            {'op': 'tick'}, dict(g, op='prepask'), {'op': 'tick', 'now': 110.0}, {'op': 'runs'}, {'op': 'wstate'}]), e)
        e = env('off')
        out['off'] = (dict(e, now=100.0, wall=W0, free=900, setting=0, steps=[{'op': 'prepask', 'name': 'sda', 'word': 'ERASE'}]), e)
        return out

    def codes_of(self, r):
        return [c for c in _codes(r['lines']) if c >= 'VPN-OWN-396' and c <= 'VPN-OWN-462']

    def lines_of(self, r, code):
        return [x for x in r['lines'] if code in x]

    def check(self, res):
        a = {k: v[0]['answers'] for k, v in res.items()}
        cs = {k: self.codes_of(v[0]) for k, v in res.items()}
        ws = a['roles'][1]
        self.assertEqual(a['roles'][0], 'usb')
        self.assertEqual(ws['dir'], res['roles'][1]['datadir'])  # the logs go to HSDATA
        self.assertEqual(ws['kit'], res['roles'][1]['kitdir'])  # HSKIT is known as the kit partition
        self.assertEqual([(x['name'], x['size_mb'], x['labels'], x['id']) for x in ws['disks']], [('sda', 14800, ['HSKIT', 'HSDATA'], DISK_ID)])
        self.assertEqual(a['prep'][1], C('OWN-USB-PREPARE-REFUSED'))
        self.assertEqual(a['prep'][2], C('OWN-USB-PREPARE-STARTED'))
        dirs = [res['prep'][1]['kitdir'], res['prep'][1]['datadir']]
        self.assertEqual(a['prep'][4], [['umount', dirs[0]], ['umount', dirs[1]], ['mkfs.exfat', '-n', 'HSKIT', '/dev/sda1'],
                                        ['mkfs.ext4', '-F', '-q', '-L', 'HSDATA', '/dev/sda2'], ['block', 'mount'],
                                        ['mkdir', '-p', dirs[0]], ['mount', '-t', 'exfat', '/dev/sda1', dirs[0]],
                                        ['mkdir', '-p', dirs[1]], ['mount', '-t', 'ext4', '/dev/sda2', dirs[1]]])  # no sfdisk / fdisk
        # fix usbfsck: GL's `block mount` mounts nothing - the new partitions are mounted at GL mountd's paths, verified in /proc/mounts
        self.assertEqual(a['prep'][5], {'target': 'usb', 'dir': dirs[1]})
        self.assertEqual(a['pmfail'][3][-1], ['mount', '-t', 'ext4', '/dev/sda2', res['pmfail'][1]['datadir']])
        self.assertIn('step=mountd', self.lines_of(res['pmfail'][0], C('OWN-USB-FORMAT-FAIL'))[0])
        self.assertIn('rc=1', self.lines_of(res['pmfail'][0], C('OWN-USB-FORMAT-FAIL'))[0])
        self.assertEqual(a['pmfail'][4]['why'], 'prepare-failed')
        raw = Path(res['prep'][1]['devdir'], 'sda').read_bytes()
        self.assertEqual(raw[:512], U.mbr(14800 * 2048, 2048))  # the table the writer wrote itself
        self.assertEqual(raw[512:1024 * 1024], bytes(1024 * 1024 - 512))  # the first MiB zeroed
        self.assertEqual(raw[1024 * 1024:1024 * 1024 + 4], b'\xab' * 4)  # nothing beyond it
        self.assertEqual(Path(res['prep'][1]['sysdir'], 'block', 'sda', 'device', 'delete').read_text(), '1\n')
        self.assertEqual(Path(res['prep'][1]['sysdir'], 'class', 'scsi_host', 'host0', 'scan').read_text(), '- - -\n')
        self.assertIn(C('OWN-USB-FORMAT'), cs['prep'])
        self.assertEqual(cs['notool'][-1], C('OWN-USB-PREPARE-REFUSED'))
        self.assertFalse(a['notool'][3])  # nothing ran
        self.assertIn(C('OWN-USB-FORMAT-FAIL'), cs['fail'])
        self.assertNotIn(['block', 'mount'], a['fail'][3])  # stopped at the failed step
        self.assertEqual(a['fail'][4]['why'], 'prepare-failed')
        self.assertIn('step=reread', self.lines_of(res['reread'][0], C('OWN-USB-FORMAT-FAIL'))[0])
        self.assertFalse([x for x in a['reread'][3] if x[0] == 'mkfs.exfat'])
        self.assertEqual(a['off'][0], C('OWN-USB-PREPARE-REFUSED'))
        # critic 108 H-2 / M-4: refused before any byte of the disk is written (the MBR area keeps its old bytes, no mkfs ran)
        for k, why in (('stale', 'stale'), ('size', 'disk'), ('ident', 'disk'), ('bus', 'bus'), ('swap', 'swap'), ('umount', 'busy')):
            got = self.lines_of(res[k][0], C('OWN-USB-PREPARE-REFUSED'))
            self.assertTrue(got and 'why=' + why in got[-1], (k, got))
            self.assertNotIn(C('OWN-USB-FORMAT'), cs[k], k)
            self.assertEqual(Path(res[k][1]['devdir'], 'sda').read_bytes()[:512], b'\xab' * 512, k)
            self.assertFalse([x for x in a[k][-2 if k == 'umount' else -1] if x[0].startswith('mkfs')], k)
        self.assertEqual(a['umount'][-1]['why'], 'prepare-failed')
        self.assertEqual(a['dead'][2], C('OWN-USB-PREPARE-REFUSED'))  # never 462 without a live writer
        self.assertIn('why=writer', self.lines_of(res['dead'][0], C('OWN-USB-PREPARE-REFUSED'))[-1])
        self.assertFalse(a['dead'][4])  # nothing ran later either: no request was left
        self.assertEqual(Path(res['dead'][1]['devdir'], 'sda').read_bytes()[:512], b'\xab' * 512)
        self.assertEqual(a['nodisk'][1], C('OWN-USB-PREPARE-REFUSED'))

    def test_mbr_bytes(self):
        m = U.mbr(30310400, 2048)  # a 14.45 GiB stick, HSKIT 2 GB
        self.assertEqual(len(m), 512)
        self.assertEqual(m[510:], b'\x55\xaa')
        self.assertEqual(m[440:444], b'IASH')  # «HSAI» little endian
        e1, e2 = m[446:462], m[462:478]
        self.assertEqual(e1[:8], bytes([0, 0xfe, 0xff, 0xff, 0x07, 0xfe, 0xff, 0xff]))
        self.assertEqual(int.from_bytes(e1[8:12], 'little'), 2048)
        self.assertEqual(int.from_bytes(e1[12:16], 'little'), 2048 * 2048)
        self.assertEqual(e2[4], 0x83)
        s2, n2 = int.from_bytes(e2[8:12], 'little'), int.from_bytes(e2[12:16], 'little')
        self.assertEqual(s2, 2048 + 2048 * 2048)
        self.assertEqual(s2 % 2048, 0)
        self.assertEqual(n2 % 2048, 0)
        self.assertLessEqual(s2 + n2, 30310400)
        self.assertGreater(s2 + n2, 30310400 - 2048)
        self.assertEqual(m[478:510], bytes(32))
        self.assertIsNone(U.mbr(2 ** 32, 2048))  # over 2 TB
        self.assertIsNone(U.mbr(2048 * 2048 + 2048 + 100, 2048))  # no room for HSDATA

    def test_py(self):
        self.check({k: (app_py(c), e) for k, (c, e) in self.cases('py').items()})

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_lua_twin(self):
        lu = {k: (lua(dict(c, op='app')), e) for k, (c, e) in self.cases('lua').items()}
        self.check(lu)

KITSRC = str(PKG / 'recovery')
HSREC = str(PKG / 'recovery' / 'hs-recover.sh')


class Us10Kit(unittest.TestCase):
    """US-10, a12-108 (design §11 / §12a.1): the recovery kit on HSKIT - recovery/A and B with MANIFEST.txt (sha256 of every file), a new
    generation into one copy first (gen 1 -> B), the other one not before KIT_SECOND s and only after the first read back whole; a damaged
    copy said (VPN-OWN-442) and written again; what the kit lacks said once (VPN-OWN-426); the page check runs ONLY the installed program
    (--check). hs-recover.sh (busybox sh): the newest whole copy, the model / firmware / RAM / transition checks, the authenticity
    (installed list / release signature), refusals before any change, never firstboot / sysupgrade -n. Both twins for the writer."""

    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def env(self, tag):
        e = _setup(os.path.join(self.d, tag))
        root = os.path.join(self.d, tag)
        e['kitdir'] = os.path.join(root, 'tmp', 'mountd', 'disk1_part1')
        e['datadir'] = os.path.join(root, 'tmp', 'mountd', 'disk1_part2')
        os.makedirs(e['kitdir'], exist_ok=True)
        os.makedirs(e['datadir'])
        with open(e['mounts'], 'w') as f:
            f.write('ubi0_1 /overlay ubifs rw 0 0\n/dev/sda1 %s exfat rw 0 0\n/dev/sda2 %s ext4 rw 0 0\n' % (e['kitdir'], e['datadir']))
        for n, v in (('board_name', 'glinet,mt3000-snand\n'), ('glversion', '4.11.0\n')):
            with open(os.path.join(root, n), 'w') as f:
                f.write(v)
        e.update(board=os.path.join(root, 'board_name'), glver=os.path.join(root, 'glversion'), kitsrc=KITSRC,
                 rec=os.path.join(e['kitdir'], 'HomenSAI', 'GL-MT3000', 'recovery'))
        return e

    def case(self, tag):
        e = self.env(tag)
        lb = '/dev/sda1: LABEL="HSKIT" TYPE="exfat"\n/dev/sda2: LABEL="HSDATA" TYPE="ext4"\n'
        return dict(e, now=100.0, wall=W0, free=900, labels=lb, steps=[
            {'op': 'tick'},  # 0 gen 1 -> B first
            {'op': 'tick', 'now': 500.0},  # 1 A waits (KIT_SECOND)
            {'op': 'tick', 'now': 701.0},  # 2 A written
            {'op': 'tamper', 'path': os.path.join(e['rec'], 'A', 'hs-recover.sh'), 'text': '# x\n'},  # 3
            {'op': 'tick', 'now': 701.0 + 3600},  # 4 A damaged: said, written again
            {'op': 'reccheck'}]), e  # 5 the page check (the installed program)

    def files(self, e, x):
        p = os.path.join(e['rec'], x)
        return sorted(os.listdir(p)) if os.path.isdir(p) else []

    def check_run(self, r, e):
        a = r['answers']
        self.assertEqual(a[0], 'usb')
        cs = [c for c in _codes(r['lines']) if c in (C('OWN-USB-KIT-OLD'), C('OWN-USB-COPY-BAD'), C('OWN-USB-KIT-BAD'))]
        self.assertEqual(cs, [C('OWN-USB-KIT-OLD'), C('OWN-USB-COPY-BAD')])
        want = ['KIT.json', 'MANIFEST.json', 'MANIFEST.sha256', 'MANIFEST.txt', 'README-RECOVERY.txt', 'hs-crypt.sh', 'hs-recover.sh', 'hs-recover.sha256']
        self.assertEqual(self.files(e, 'A'), want)
        self.assertEqual(self.files(e, 'B'), want)
        ma = Path(e['rec'], 'A', 'MANIFEST.txt').read_text()
        mb = Path(e['rec'], 'B', 'MANIFEST.txt').read_text()
        self.assertEqual(ma.split('\n')[0], 'gen 1')
        self.assertEqual([x for x in ma.split('\n') if x.startswith('file')], [x for x in mb.split('\n') if x.startswith('file')])
        self.assertIn('model glinet,mt3000-snand', ma)
        self.assertEqual(Path(e['rec'], 'A', 'hs-recover.sh').read_bytes(), Path(HSREC).read_bytes().replace(b'\r\n', b'\n'))  # repaired
        self.assertEqual(a[5][0], C('OWN-USB-RECOVER-REFUSED'))  # the test host is no MT3000: the installed program refuses by model
        self.assertIn('why=model', a[5][1])

    def test_writer_py(self):
        c, e = self.case('py')
        self.check_run(app_py(c), e)

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_writer_lua(self):
        c, e = self.case('lua')
        self.check_run(lua(dict(c, op='app')), e)

    def test_writer_a_then_b_timing(self):
        c, e = self.case('ab')
        c['steps'] = c['steps'][:2]
        app_py(c)
        self.assertEqual(self.files(e, 'A'), [])  # the second copy waits KIT_SECOND
        self.assertIn('MANIFEST.sha256', self.files(e, 'B'))

    # ---- hs-recover.sh (sh) ----
    def kit(self, tag):
        c, e = self.case(tag)
        c['steps'] = c['steps'][:3]
        app_py(c)
        root = os.path.join(self.d, tag, 'root')
        os.makedirs(os.path.join(root, 'tmp', 'sysinfo'))
        os.makedirs(os.path.join(root, 'etc'))
        os.makedirs(os.path.join(root, 'proc'))
        os.makedirs(os.path.join(root, 'usr', 'lib', 'homensai-ov', 'recovery'))
        Path(root, 'tmp', 'sysinfo', 'board_name').write_text('glinet,mt3000-snand\n')
        Path(root, 'etc', 'glversion').write_text('4.11.0\n')
        Path(root, 'proc', 'meminfo').write_text('MemTotal: 500000 kB\nMemAvailable: 300000 kB\n')
        shutil.copy(os.path.join(KITSRC, 'hs-recover.sha256'), os.path.join(root, 'usr', 'lib', 'homensai-ov', 'recovery'))
        shutil.copy(os.path.join(KITSRC, 'KIT.json'), os.path.join(root, 'usr', 'lib', 'homensai-ov', 'recovery'))
        bind = os.path.join(self.d, tag, 'bin')
        os.makedirs(bind)
        for n in ('firstboot', 'jffs2reset', 'sysupgrade', 'opkg'):
            Path(bind, n).write_text('#!/bin/sh\necho "%s $*" >> %s/calls\n' % (n, root))
            os.chmod(os.path.join(bind, n), 0o755)
        return e, root, bind

    def run_rec(self, e, root, bind, *args, script=None):
        sh = shutil.which('sh')
        env = dict(os.environ, HS_ROOT=root, HS_BIN=bind, HS_NOW=str(W0 + 60))
        r = subprocess.run([sh, script or os.path.join(e['rec'], 'A', 'hs-recover.sh')] + list(args), env=env, capture_output=True,
                           text=True, timeout=60)
        return r.returncode, [x for x in r.stdout.split('\n') if x.startswith('HSREC')]

    @unittest.skipUnless(shutil.which('sh') and shutil.which('sha256sum'), 'sh / sha256sum missing')
    def test_hs_recover(self):
        e, root, bind = self.kit('sh')
        rc, out = self.run_rec(e, root, bind, '--check')
        self.assertEqual(rc, 0, out)
        self.assertIn('auth=installed', ' '.join(out))  # the kit copy equals the installed program list
        self.assertTrue(out[-1].startswith('HSREC result=ok code=VPN-OWN-439 why=checked package=no firmware=no config=no phrase=no'), out)
        self.assertTrue(any('kit_auth=unsigned' in x for x in out), out)  # a12-108 X4: «комплект не защищён фразой»
        self.assertTrue(any('use=' in x and 'gen=1' in x for x in out))
        Path(self.d, 'pp').write_text('correct horse battery staple')
        for mode in ('package', 'config', 'full'):  # a12-108 X4: no recovery key yet = no MAC = every change mode refused
            rc, out = self.run_rec(e, root, bind, '--mode', mode, '--passfile', os.path.join(self.d, 'pp'))
            self.assertEqual(rc, 1)
            self.assertIn('why=unsigned', out[-1])
        # a damaged copy A: the program uses B
        with open(os.path.join(e['rec'], 'A', 'README-RECOVERY.txt'), 'a') as f:
            f.write('x')
        rc, out = self.run_rec(e, root, bind, '--check', script=os.path.join(e['rec'], 'B', 'hs-recover.sh'))
        self.assertEqual(rc, 0)
        self.assertTrue(any('copy=A state=bad' in x for x in out) and any('use=B' in x for x in out), out)
        # both damaged: refused
        with open(os.path.join(e['rec'], 'B', 'README-RECOVERY.txt'), 'a') as f:
            f.write('x')
        rc, out = self.run_rec(e, root, bind, '--check', script=os.path.join(e['rec'], 'B', 'hs-recover.sh'))
        self.assertIn('why=kit-bad', out[-1])
        # another model: refused
        e2, root2, bind2 = self.kit('sh2')
        Path(root2, 'tmp', 'sysinfo', 'board_name').write_text('glinet,mt6000\n')
        rc, out = self.run_rec(e2, root2, bind2, '--check')
        self.assertIn('why=model', out[-1])
        # a running transition: refused
        os.makedirs(os.path.join(root2, 'var', 'run', 'homensai-ov', 'lock'))
        Path(root2, 'tmp', 'sysinfo', 'board_name').write_text('glinet,mt3000-snand\n')
        rc, out = self.run_rec(e2, root2, bind2, '--check')
        self.assertIn('why=transition', out[-1])
        # a changed program on the stick: not proven -> every mode refused
        e3, root3, bind3 = self.kit('sh3')
        evil = os.path.join(e3['rec'], 'A', 'hs-recover-evil.sh')
        Path(evil).write_text(Path(HSREC).read_text().replace('set -u', 'set -u\n# changed'))
        rc, out = self.run_rec(e3, root3, bind3, '--mode', 'package', '--kit', e3['rec'], script=evil)
        self.assertIn('auth=unproven', ' '.join(out))
        self.assertIn('why=auth', out[-1])
        for r in (root, root2, root3):
            self.assertFalse(os.path.exists(os.path.join(r, 'calls')))  # never firstboot / jffs2reset / sysupgrade / opkg here
        self.assertTrue(os.listdir(os.path.join(e['rec'], 'logs')))  # every run leaves its log

    def test_kit_files_current(self):
        """router/ownvpn/kit_build.py output (KIT.json + hs-recover.sha256) matches the shipped programs."""
        sys.path.insert(0, str(HERE.parent))
        import kit_build
        kit, lst = kit_build.build()
        self.assertEqual(Path(KITSRC, 'KIT.json').read_text(encoding='utf-8'), kit)
        self.assertEqual(Path(KITSRC, 'hs-recover.sha256').read_text(encoding='utf-8'), lst)
        src = Path(HSREC).read_text()
        for bad in ('firstboot', 'jffs2reset', 'sysupgrade -n', 'mtd erase'):
            self.assertFalse([x for x in src.split('\n') if bad in x and not x.lstrip().startswith('#')], bad)


CRYPT = str(PKG / 'recovery' / 'hs-crypt.sh')
# RFC 7748 §6.1 X25519 test vector
ALICE_PRIV = '77076d0a7318a57d3c16c17251b26645df4c2f87ebc0992ab177fba51db92c2a'
ALICE_PUB = '8520f0098930a754748b7ddcb43ef75a0dbf3a0d26381af4eba4a98eaa9b4e6a'
BOB_PRIV = '5dab087e624a8a4b79e17f8b83800ee66f3bb1292618b6fd1c2f8b27ff88e0eb'
BOB_PUB = 'de9edb7d7b7dc1b4d35b61c2ece435373f8343c85b78674dadfc7e146f882b4f'
SHARED = '4a5d9d5ba4ce2de1728e3bf480350f25e07e21c947d19e3376f09b3c1e161742'


def _pem(kind, raw_hex):
    import base64
    der = bytes.fromhex('302e020100300506032b656e04220420' + raw_hex) if kind == 'priv' else bytes.fromhex('302a300506032b656e032100' + raw_hex)
    tag = 'PRIVATE KEY' if kind == 'priv' else 'PUBLIC KEY'
    return '-----BEGIN %s-----\n%s\n-----END %s-----\n' % (tag, base64.b64encode(der).decode(), tag)


class Us11Crypt(unittest.TestCase):
    """US-11, a12-108 (coordinator 29.11: the router's OpenSSL 1.1.1, no age / python): hs-crypt.sh - X25519 (RFC 7748 vector), keys by
    SHA-256 of the shared secret, AES-256-CBC + HMAC-SHA256 encrypt-then-MAC (the tag checked before decrypting), the private key under the
    phrase; the writer's kit with the key: pub.pem + key.pem + the encrypted settings / module state + the package copy; hs-recover.sh
    --mode config decrypts with the phrase and restores the module state (the service stopped, never Auto), a wrong phrase is refused."""

    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def sh(self, *args, env=None):
        r = subprocess.run([shutil.which('sh'), CRYPT] + list(args), capture_output=True, text=True, timeout=120, env=env or dict(os.environ))
        return r.returncode

    @unittest.skipUnless(shutil.which('openssl') and shutil.which('sh'), 'openssl / sh missing')
    def test_known_vector_and_round_trip(self):
        import base64
        import hashlib
        import hmac as hm
        d = self.d
        for n, k, h in (('alice.pem', 'priv', ALICE_PRIV), ('bob.pem', 'priv', BOB_PRIV), ('bobpub.pem', 'pub', BOB_PUB)):
            Path(d, n).write_text(_pem(k, h))
        ss = subprocess.run(['openssl', 'pkeyutl', '-derive', '-inkey', os.path.join(d, 'alice.pem'), '-peerkey', os.path.join(d, 'bobpub.pem')],
                            capture_output=True, timeout=30).stdout
        self.assertEqual(ss.hex(), SHARED)  # the router's X25519 = RFC 7748
        plain = os.urandom(5000)
        Path(d, 'plain').write_bytes(plain)
        iv = '000102030405060708090a0b0c0d0e0f'
        env = dict(os.environ, HS_CRYPT_EPH=os.path.join(d, 'alice.pem'), HS_CRYPT_IV=iv)
        self.assertEqual(self.sh('enc', os.path.join(d, 'bobpub.pem'), os.path.join(d, 'plain'), os.path.join(d, 'enc'), env=env), 0)
        lines = Path(d, 'enc').read_text().split('\n')
        self.assertEqual(lines[0], 'HSENC1')
        self.assertEqual(base64.b64decode(lines[1][4:]).hex(), '302a300506032b656e032100' + ALICE_PUB)  # the ephemeral public key
        self.assertEqual(lines[2], 'iv ' + iv)
        ct = base64.b64decode(lines[5])
        kmac = hashlib.sha256(bytes.fromhex(SHARED) + b'hs-mac-v1').digest()
        self.assertEqual(lines[3], 'mac ' + hm.new(kmac, iv.encode() + ct, hashlib.sha256).hexdigest())  # encrypt-then-MAC over IV || ct
        self.assertEqual(len(ct) % 16, 0)
        self.assertEqual(self.sh('dec', os.path.join(d, 'bob.pem'), os.path.join(d, 'enc'), os.path.join(d, 'out')), 0)
        self.assertEqual(Path(d, 'out').read_bytes(), plain)
        # a flipped ciphertext byte: refused by the tag, nothing written
        bad = list(lines)
        raw = bytearray(ct)
        raw[7] ^= 1
        bad[5] = base64.b64encode(bytes(raw)).decode()
        Path(d, 'bad').write_text('\n'.join(bad))
        self.assertEqual(self.sh('dec', os.path.join(d, 'bob.pem'), os.path.join(d, 'bad'), os.path.join(d, 'out2')), 4)
        self.assertFalse(os.path.exists(os.path.join(d, 'out2')))
        # the wrong recipient key
        self.assertEqual(self.sh('dec', os.path.join(d, 'alice.pem'), os.path.join(d, 'enc'), os.path.join(d, 'out3')), 4)
        # keygen: the private key only under the phrase; a wrong phrase is refused
        Path(d, 'pass').write_text('correct horse battery staple')
        Path(d, 'wrong').write_text('not the phrase at all!!')
        self.assertEqual(self.sh('keygen', os.path.join(d, 'k.pem'), os.path.join(d, 'p.pem'), os.path.join(d, 'pass')), 0)
        self.assertIn('ENCRYPTED PRIVATE KEY', Path(d, 'k.pem').read_text())
        self.assertEqual(self.sh('enc', os.path.join(d, 'p.pem'), os.path.join(d, 'plain'), os.path.join(d, 'e2')), 0)
        self.assertEqual(self.sh('dec', os.path.join(d, 'k.pem'), os.path.join(d, 'e2'), os.path.join(d, 'o2'), os.path.join(d, 'pass')), 0)
        self.assertEqual(Path(d, 'o2').read_bytes(), plain)
        self.assertEqual(self.sh('dec', os.path.join(d, 'k.pem'), os.path.join(d, 'e2'), os.path.join(d, 'o3'), os.path.join(d, 'wrong')), 4)
        # no openssl: exit 3 (VPN-OWN-440 why=crypto)
        nob = os.path.join(d, 'nobin')
        os.makedirs(nob)
        for tool in ('sh', 'mktemp', 'chmod', 'rm', 'cat', 'od', 'tr', 'sed', 'head', 'mv', 'cp', 'printf'):
            pth = shutil.which(tool)
            if pth:
                os.symlink(pth, os.path.join(nob, tool))
        self.assertEqual(self.sh('enc', os.path.join(d, 'p.pem'), os.path.join(d, 'plain'), os.path.join(d, 'e4'), env=dict(os.environ, PATH=nob)), 3)

    def kitcase(self, tag):
        e = Us10Kit.env(self, tag)
        ipkdir = os.path.join(self.d, tag, 'tmpipk')
        os.makedirs(ipkdir)
        Path(ipkdir, 'homensai-auto-vpn_2.1.0-alpha12-106_all.ipk').write_bytes(b'!<arch>\n' + os.urandom(3000))
        control = os.path.join(self.d, tag, 'pkg.control')
        Path(control).write_text('Package: homensai-auto-vpn\nVersion: 2.1.0-alpha12-106\n')
        Path(e['conf'], 'settings.json').write_text('{"usb_logs": 1}')
        e['ipkdir'] = ipkdir
        lb = '/dev/sda1: LABEL="HSKIT" TYPE="exfat"\n/dev/sda2: LABEL="HSDATA" TYPE="ext4"\n'
        return dict(e, now=100.0, wall=W0, free=900, labels=lb, ipkdir=ipkdir, control=control, steps=[
            {'op': 'tick'}, {'op': 'keygen', 'phrase': 'short'}, {'op': 'keygen', 'phrase': 'correct horse battery staple'},
            {'op': 'publish', 'now': 100.0}, {'op': 'tick', 'now': 3800.0}, {'op': 'tick', 'now': 4500.0}]), e

    def check_kit(self, r, e):
        a = r['answers']
        self.assertEqual(a[1][0], C('OWN-USB-RECOVER-REFUSED'))  # the phrase too short
        self.assertEqual(a[2], [C('OWN-USB-KEY'), True])
        self.assertTrue(os.path.exists(os.path.join(e['conf'], 'kit-pub.pem')))
        for x in ('A', 'B'):
            names = os.listdir(os.path.join(e['rec'], x))
            for n in ('pub.pem', 'key.pem', 'cfg.tgz.hse', 'module.tgz.hse', 'package.ipk'):
                self.assertIn(n, names, (x, n))
        self.assertEqual(Path(e['rec'], 'A', 'package.ipk').read_bytes(), Path(e['ipkdir'], 'homensai-auto-vpn_2.1.0-alpha12-106_all.ipk').read_bytes())
        Path(self.d, 'pass').write_text('correct horse battery staple')
        out = os.path.join(self.d, 'cfg.tgz')
        rc = subprocess.run([shutil.which('sh'), CRYPT, 'dec', os.path.join(e['rec'], 'A', 'key.pem'), os.path.join(e['rec'], 'A', 'cfg.tgz.hse'),
                             out, os.path.join(self.d, 'pass')], timeout=60).returncode
        self.assertEqual(rc, 0)
        import gzip
        self.assertEqual(gzip.decompress(Path(out).read_bytes()), b'etc/config/network fake\n')
        for x in ('A', 'B'):  # never a secret in clear on the stick (the module state only encrypted)
            for n in os.listdir(os.path.join(e['rec'], x)):
                data = Path(e['rec'], x, n).read_bytes()
                self.assertNotIn(b'"usb_logs"', data, n)
                self.assertNotIn(b'correct horse', data, n)

    @unittest.skipUnless(shutil.which('openssl') and shutil.which('sh'), 'openssl / sh missing')
    def test_kit_with_key_py(self):
        c, e = self.kitcase('py')
        self.check_kit(app_py(c), e)

    @unittest.skipUnless(LUA and shutil.which('openssl'), 'lua5.1 / openssl missing')
    def test_kit_with_key_lua(self):
        c, e = self.kitcase('lua')
        self.check_kit(lua(dict(c, op='app')), e)

    @unittest.skipUnless(shutil.which('openssl') and shutil.which('sh'), 'openssl / sh missing')
    def test_recover_config_and_package(self):
        c, e = self.kitcase('rec')
        app_py(c)
        root = os.path.join(self.d, 'rec', 'root')
        for p in ('tmp/sysinfo', 'etc/init.d', 'proc', 'usr/lib/homensai-ov/recovery', 'overlay'):
            os.makedirs(os.path.join(root, p))
        Path(root, 'tmp', 'sysinfo', 'board_name').write_text('glinet,mt3000-snand\n')
        Path(root, 'etc', 'glversion').write_text('4.11.0\n')
        Path(root, 'proc', 'meminfo').write_text('MemAvailable: 300000 kB\n')
        for n in ('hs-recover.sha256', 'KIT.json'):
            shutil.copy(os.path.join(KITSRC, n), os.path.join(root, 'usr', 'lib', 'homensai-ov', 'recovery'))
        Path(root, 'etc', 'init.d', 'homensai-ov').write_text('#!/bin/sh\necho "init $*" >> %s/calls\n' % root)
        os.chmod(os.path.join(root, 'etc', 'init.d', 'homensai-ov'), 0o755)
        bind = os.path.join(self.d, 'rec', 'bin')
        os.makedirs(bind)
        for n in ('firstboot', 'jffs2reset', 'sysupgrade', 'opkg'):
            Path(bind, n).write_text('#!/bin/sh\necho "%s $*" >> %s/calls\n' % (n, root))
            os.chmod(os.path.join(bind, n), 0o755)
        Path(self.d, 'pass').write_text('correct horse battery staple')
        Path(self.d, 'wrong').write_text('wrong wrong wrong wrong')
        env = dict(os.environ, HS_ROOT=root, HS_BIN=bind, HS_NOW=str(W0 + 60))
        run = lambda *a: subprocess.run([shutil.which('sh'), os.path.join(e['rec'], 'A', 'hs-recover.sh')] + list(a), env=env,
                                        capture_output=True, text=True, timeout=120)
        r = run('--mode', 'config', '--passfile', os.path.join(self.d, 'wrong'))
        self.assertIn('why=kit-auth', r.stdout.strip().split('\n')[-1])  # a12-108 X4: the manifest MAC refuses a wrong phrase first
        self.assertFalse(os.path.exists(os.path.join(root, 'etc', 'homensai-ov', 'settings.json')))
        r = run('--mode', 'config', '--passfile', os.path.join(self.d, 'pass'))
        self.assertIn('why=module-state-restored', r.stdout.strip().split('\n')[-1], r.stdout)
        self.assertEqual(Path(root, 'etc', 'homensai-ov', 'settings.json').read_text(), '{"usb_logs": 1}')
        r = run('--mode', 'package')
        self.assertIn('why=phrase', r.stdout.strip().split('\n')[-1], r.stdout)  # a12-108 X4: no change without the phrase
        r = run('--mode', 'package', '--passfile', os.path.join(self.d, 'pass'))
        self.assertIn('why=package-installed', r.stdout.strip().split('\n')[-1], r.stdout)
        calls = Path(root, 'calls').read_text()
        self.assertIn('init stop', calls)
        self.assertIn('opkg install', calls)
        self.assertNotIn(e['rec'], calls)  # a12-108 X4: opkg gets the RAM copy checked by the MACed manifest, never the stick file
        for bad in ('firstboot', 'jffs2reset', 'sysupgrade', 'init start', 'init enable'):
            self.assertNotIn(bad, calls)


PH1 = 'correct horse battery staple'  # the phrase of Us11Crypt.kitcase
PH2 = 'another owner phrase, rotated'


def _kauth(phrase, salt):
    import hashlib
    return hashlib.pbkdf2_hmac('sha256', phrase.encode('utf-8'), bytes.fromhex(salt), 200000, 32)


def _mac(phrase, salt, data):
    import hashlib
    import hmac as hm
    return hm.new(_kauth(phrase, salt), data, hashlib.sha256).hexdigest()


class Us13Phrase(unittest.TestCase):
    """US-13, a12-108 X4 (Nano usb108 X4, owner 29.11 ~19:54 «фраза владельца»): the recovery kit never trusts itself. The keygen
    (both twins) keeps k_auth = PBKDF2-HMAC-SHA256(phrase, salt, 200000) on the router only (<conf>/kit-auth.key 0600); the writer puts
    `auth <salt>` into MANIFEST.txt and MANIFEST.mac = HMAC(k_auth, MANIFEST.txt); a new phrase MACs the kit again. hs-recover.sh (real sh)
    refuses every change before it changes anything: no MAC (unsigned), no phrase file, a wrong phrase, a tampered manifest, a tampered
    package.ipk whose manifest was re-sealed, auth=kit-list; the correct phrase passes and opkg gets the RAM copy."""

    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def build(self, tag, twin='py', rotate=False):
        c, e = Us11Crypt.kitcase(self, tag)
        if rotate:
            c['steps'] += [{'op': 'keygen', 'phrase': PH2}, {'op': 'publish', 'now': 4500.0}, {'op': 'tick', 'now': 8200.0},
                           {'op': 'tick', 'now': 8900.0}]
        r = app_py(c) if twin == 'py' else lua(dict(c, op='app'))
        return r, e

    def check_writer(self, r, e, phrase):
        auth = U.auth_parse(Path(e['conf'], 'kit-auth.key').read_text())
        self.assertIsNotNone(auth)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(e['conf'], 'kit-auth.key')).st_mode), 0o600)
        self.assertEqual(auth['key'], _kauth(phrase, auth['salt']).hex())  # k_auth of the phrase; the phrase itself is stored nowhere
        for x in ('A', 'B'):
            mt = Path(e['rec'], x, 'MANIFEST.txt').read_bytes()
            self.assertIn(b'\nauth ' + auth['salt'].encode() + b'\n', mt)
            self.assertEqual(Path(e['rec'], x, 'MANIFEST.mac').read_text().split(' ')[0], _mac(phrase, auth['salt'], mt), x)
            for n in os.listdir(os.path.join(e['rec'], x)):  # k_auth and the phrase never reach the stick
                data = Path(e['rec'], x, n).read_bytes()
                self.assertNotIn(auth['key'].encode(), data, n)
                self.assertNotIn(phrase.encode(), data, n)
        return auth

    @unittest.skipUnless(shutil.which('openssl') and shutil.which('sh'), 'openssl / sh missing')
    def test_writer_mac_py(self):
        self.check_writer(*self.build('wpy'), PH1)

    @unittest.skipUnless(LUA and shutil.which('openssl'), 'lua5.1 / openssl missing')
    def test_writer_mac_lua(self):
        self.check_writer(*self.build('wlua', 'lua'), PH1)

    @unittest.skipUnless(shutil.which('openssl') and shutil.which('sh'), 'openssl / sh missing')
    def test_rotation_py(self):
        r, e = self.build('rpy', rotate=True)
        self.assertEqual(r['answers'][6], [C('OWN-USB-KEY'), True])
        self.check_writer(r, e, PH2)

    @unittest.skipUnless(LUA and shutil.which('openssl'), 'lua5.1 / openssl missing')
    def test_rotation_lua(self):
        r, e = self.build('rlua', 'lua', rotate=True)
        self.assertEqual(r['answers'][6], [C('OWN-USB-KEY'), True])
        self.check_writer(r, e, PH2)

    def test_keygen_refusals(self):
        c, e = Us11Crypt.kitcase(self, 'kr')
        c['steps'] = [{'op': 'keygen', 'phrase': 'a phrase long enough\nsecond line'}]
        r = app_py(c)
        self.assertEqual(r['answers'][0][0], C('OWN-USB-RECOVER-REFUSED'))
        self.assertFalse(os.path.exists(os.path.join(e['conf'], 'kit-auth.key')))
        self.assertIn('kit-auth.key', U.MIRROR_DENY)
        self.assertNotIn('kit-auth.key', U.MIRROR_FILES)

    # ---- hs-recover.sh under real sh ----
    def root(self, tag, installed=True):
        root = os.path.join(self.d, tag, 'root')
        for p in ('tmp/sysinfo', 'etc/init.d', 'proc', 'usr/lib/homensai-ov/recovery', 'overlay'):
            os.makedirs(os.path.join(root, p), exist_ok=True)
        Path(root, 'tmp', 'sysinfo', 'board_name').write_text('glinet,mt3000-snand\n')
        Path(root, 'etc', 'glversion').write_text('4.11.0\n')
        Path(root, 'proc', 'meminfo').write_text('MemAvailable: 300000 kB\n')
        if installed:
            for n in ('hs-recover.sha256', 'KIT.json'):
                shutil.copy(os.path.join(KITSRC, n), os.path.join(root, 'usr', 'lib', 'homensai-ov', 'recovery'))
        else:
            shutil.copy(os.path.join(KITSRC, 'KIT.json'), os.path.join(root, 'usr', 'lib', 'homensai-ov', 'recovery'))
        bind = os.path.join(self.d, tag, 'bin')
        os.makedirs(bind, exist_ok=True)
        for n in ('firstboot', 'jffs2reset', 'sysupgrade', 'opkg'):
            Path(bind, n).write_text('#!/bin/sh\necho "%s $*" >> %s/calls\n' % (n, root))
            os.chmod(os.path.join(bind, n), 0o755)
        Path(self.d, 'p1').write_text(PH1 + '\n')  # a passfile written with echo: openssl reads its first line
        Path(self.d, 'p2').write_text(PH2)
        return root, bind

    def rec(self, root, bind, kit, *args, script=None):
        env = dict(os.environ, HS_ROOT=root, HS_BIN=bind, HS_NOW=str(W0 + 60))
        script = script or os.path.join(self.d, 'rec', 'tmp', 'mountd', 'disk1_part1', 'HomenSAI', 'GL-MT3000', 'recovery', 'B',
                                        'hs-recover.sh')  # the writer's copy (= the installed program, LF)
        r = subprocess.run([shutil.which('sh'), script, '--kit', kit] + list(args), env=env,
                           capture_output=True, text=True, timeout=120)
        out = [x for x in r.stdout.split('\n') if x.startswith('HSREC')]
        return r.returncode, out

    def copy(self, e, name):
        dst = os.path.join(self.d, 'kits', name)
        shutil.copytree(e['rec'], dst)
        return dst

    def reseal(self, kit, x, edit):
        """An attacker with the stick: edits MANIFEST.txt of copy x and makes MANIFEST.sha256 match again (no k_auth: the MAC stays)."""
        import hashlib
        p = Path(kit, x, 'MANIFEST.txt')
        t = edit(p.read_text())
        p.write_text(t)
        Path(kit, x, 'MANIFEST.sha256').write_text(hashlib.sha256(t.encode()).hexdigest() + '  MANIFEST.txt\n')

    @unittest.skipUnless(shutil.which('openssl') and shutil.which('sh') and shutil.which('sha256sum'), 'openssl / sh / sha256sum missing')
    def test_hs_recover_phrase(self):
        import hashlib
        _r, e = self.build('rec')
        root, bind = self.root('rec')
        p1, p2 = os.path.join(self.d, 'p1'), os.path.join(self.d, 'p2')
        calls = os.path.join(root, 'calls')
        # --check without the phrase: says the kit is phrase-protected, changes nothing
        rc, out = self.rec(root, bind, self.copy(e, 'c0'), '--check')
        self.assertEqual(rc, 0, out)
        self.assertTrue(any('kit_auth=phrase-needed' in x for x in out), out)
        self.assertTrue(out[-1].endswith('phrase=yes'), out)
        rc, out = self.rec(root, bind, self.copy(e, 'c1'), '--check', '--passfile', p1)
        self.assertTrue(any('kit_auth=ok' in x for x in out) and rc == 0, out)
        rc, out = self.rec(root, bind, self.copy(e, 'c2'), '--check', '--passfile', p2)
        self.assertIn('why=kit-auth', out[-1])
        # every refusal below happens before any change
        cases = []
        cases.append(('no-phrase', self.copy(e, 'k1'), (), 'why=phrase'))
        cases.append(('wrong-phrase', self.copy(e, 'k2'), ('--passfile', p2), 'why=kit-auth'))
        k = self.copy(e, 'k3')
        for x in ('A', 'B'):
            os.remove(os.path.join(k, x, 'MANIFEST.mac'))
        cases.append(('missing-mac', k, ('--passfile', p1), 'why=unsigned'))
        k = self.copy(e, 'k4')  # tampered manifest: another package version line, sha256 made to match
        for x in ('A', 'B'):
            self.reseal(k, x, lambda t: t.replace('\npkgv ', '\npkgv 9.9.9-evil-').replace('\nt ', '\nt 1'))
        cases.append(('tampered-manifest', k, ('--passfile', p1), 'why=kit-auth'))
        k = self.copy(e, 'k5')  # tampered package.ipk in A with a re-sealed manifest of a newer generation (A is chosen)
        evil = b'!<arch>\nevil package\n'
        Path(k, 'A', 'package.ipk').write_bytes(evil)
        old = [x for x in Path(k, 'A', 'MANIFEST.txt').read_text().split('\n') if x.endswith(' package.ipk')][0]
        self.reseal(k, 'A', lambda t: t.replace(old, 'file %s %d package.ipk' % (hashlib.sha256(evil).hexdigest(), len(evil)))
                    .replace('gen 2\n', 'gen 9\n'))
        cases.append(('tampered-package', k, ('--passfile', p1), 'why=kit-auth'))
        k = self.copy(e, 'k6')  # tampered package.ipk in both copies, manifests untouched: no whole copy
        for x in ('A', 'B'):
            Path(k, x, 'package.ipk').write_bytes(evil)
        cases.append(('tampered-both', k, ('--passfile', p1), 'why=kit-bad'))
        for name, kit, extra, why in cases:
            for mode in ('package', 'config'):
                rc, out = self.rec(root, bind, kit, '--mode', mode, *extra)
                self.assertEqual(rc, 1, (name, mode, out))
                self.assertIn(why, out[-1], (name, mode, out))
                self.assertFalse(os.path.exists(calls), (name, mode))  # nothing installed / stopped
                self.assertFalse(os.path.exists(os.path.join(root, 'etc', 'homensai-ov')), (name, mode))
        self.assertTrue(any('use=A gen=9' in x for x in self.rec(root, bind, cases[4][1], '--check')[1]))
        # auth=kit-list (a stick copy matching only the stick's own list): --check runs, every change refused
        root2, bind2 = self.root('rec2', installed=False)
        kit = self.copy(e, 'k7')
        rc, out = self.rec(root2, bind2, kit, '--check', script=os.path.join(kit, 'A', 'hs-recover.sh'))
        self.assertTrue(any('auth=kit-list' in x for x in out) and rc == 0, out)
        rc, out = self.rec(root2, bind2, kit, '--mode', 'package', '--passfile', p1, script=os.path.join(kit, 'A', 'hs-recover.sh'))
        self.assertIn('why=auth', out[-1])
        self.assertFalse(os.path.exists(os.path.join(root2, 'calls')))
        # the correct phrase: the package from the RAM copy checked by the MACed manifest
        rc, out = self.rec(root, bind, self.copy(e, 'k8'), '--mode', 'package', '--passfile', p1)
        self.assertIn('why=package-installed', out[-1], out)
        self.assertTrue(any('kit_auth=ok' in x for x in out), out)
        c = Path(calls).read_text()
        self.assertIn('opkg install', c)
        self.assertNotIn(os.path.join(self.d, 'kits'), c)
        for bad in ('firstboot', 'jffs2reset', 'sysupgrade'):
            self.assertNotIn(bad, c)

    @unittest.skipUnless(shutil.which('openssl') and shutil.which('sh'), 'openssl / sh missing')
    def test_crypt_kauth_mac(self):
        """hs-crypt.sh kauth = hashlib.pbkdf2_hmac (8-byte salt of openssl enc); mac = hmac.new(k_auth, data, sha256)."""
        Path(self.d, 'pp').write_text(PH1)
        r = subprocess.run([shutil.which('sh'), CRYPT, 'kauth', os.path.join(self.d, 'pp'), '0001020304050607'], capture_output=True,
                           text=True, timeout=60)
        self.assertEqual(r.stdout.split(), ['0001020304050607', _kauth(PH1, '0001020304050607').hex()])
        r = subprocess.run([shutil.which('sh'), CRYPT, 'kauth', os.path.join(self.d, 'pp'), 'new'], capture_output=True, text=True, timeout=60)
        salt, key = r.stdout.split()
        self.assertEqual(key, _kauth(PH1, salt).hex())
        self.assertEqual(len(salt), 16)
        Path(self.d, 'k').write_text(U.auth_text(salt, key))
        Path(self.d, 'f').write_bytes(b'gen 1\nfile x\n')
        r = subprocess.run([shutil.which('sh'), CRYPT, 'mac', os.path.join(self.d, 'k'), os.path.join(self.d, 'f')], capture_output=True,
                           text=True, timeout=60)
        self.assertEqual(r.stdout.strip(), _mac(PH1, salt, b'gen 1\nfile x\n'))
        for bad in ('xyz', '00010203040506'):  # not a 16-hex salt
            self.assertEqual(subprocess.run([shutil.which('sh'), CRYPT, 'kauth', os.path.join(self.d, 'pp'), bad], timeout=60).returncode, 5)


WGK = 'yAnz5TF+lXXJte14tji3zlMNq+hd2rYUIgJBgB3fBmk='  # a WireGuard key (the shape; the RFC-free sample of the wg docs)
TGT = '123456789' + ':' + 'AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsawZ'  # a fake token of the Telegram shape (split: no token literal in the source)
PEMK = '-----BEGIN ' + 'PRIVATE KEY-----\nMC4CAQAwBQYDK2VuBCIEIHcHbQpzGKV9PBbBclGyZkXfTC+H68CZKrF3+6UduSwq\n-----END PRIVATE KEY-----\n'
SETTINGS = {'usb_logs': 1, 'ovpn_login_pace': 6, 'sessions_others': 2, 'telegram': {'token': TGT, 'chat_id': 987654321, 'on': True},
            'note': 'my key is ' + WGK, 'nord': {'username': 'me@example.com', 'password': 'hunter2-long', 'service': 'nordvpn'},
            'lanes': [{'id': 'A', 'psk': 'abc'}, {'id': 'B', 'pass': None}]}
WGPUB = 'xTIBA5rboUvnH4htodjb6e697QjLERt1NAB4mZqp8Dg='  # a PUBLIC key: kept on the stick (owner 01.12 «открытые ключи не секрет»)
MODEL = {'servers': [{'id': 's1', 'public_key': WGPUB, 'host': '198.51.100.7', 'private_key': WGK, 'preshared_key': WGK}],
         'tunnels': [{'id': 't1', 'active': 's1', 'dev': 'wg0', 'ovpn': {'auth_user_pass': 'u\np', 'tls_auth': PEMK, 'key': PEMK}}],
         'channels': [{'id': 'c1', 'role': 'pair', 'active': 't1'}]}
RAW_SECRETS = [WGK, TGT, 'MC4CAQAwBQYDK2VuBCIEIHcHbQpzGKV9PBbBclGyZkXfTC', 'hunter2-long', 'me@example.com', '987654321', 'u\\np']


def _mirror_unit_steps():
    return [
        {'op': 'sanitize', 'v': SETTINGS}, {'op': 'sanitize', 'v': MODEL},
        {'op': 'hits', 'text': json.dumps(SETTINGS)}, {'op': 'hits', 'text': json.dumps(MODEL)},
        {'op': 'hits', 'text': '{"a": "***", "token": "***", "on": true, "key": null}'},
        {'op': 'hits', 'text': '{"password":"x"}'}, {'op': 'hits', 'text': '{"chat_id": -100123}'},
        {'op': 'mirrortext', 'raw': json.dumps(SETTINGS)}, {'op': 'mirrortext', 'raw': json.dumps(MODEL)}, {'op': 'mirrortext', 'raw': '{bad'},
        {'op': 'histname', 'name': 'settings.json', 't': W0}, {'op': 'histname', 'name': 'model.json', 't': W0 + 3661},
        {'op': 'histtrim', 'names': ['settings-20270115-080000.json', 'settings-20270115-070000.json', 'settings-20270115-090000.json',
                                     'model-20270115-080000.json', 'secrets-20270115-080000.json', 'junk.txt'], 'keep': 2},
        {'op': 'mirrorok', 'name': 'settings.json'}, {'op': 'mirrorok', 'name': 'secrets.json'}, {'op': 'mirrorok', 'name': 'model-20270115-080000.json'},
        {'op': 'mirrorok', 'name': 'secrets-20270115-080000.json'}, {'op': 'mirrorok', 'name': '../settings.json'},
    ]


class Us12Mirror(unittest.TestCase):
    """US-12, a12-108 (d) (coordinator 29.11): the sanitised mirror + settings history. Only the allow list (settings / mode / manual /
    model / rank) is mirrored, cleaned by the daemon (secret keys by name - token, chat_id, password, psk, private_key, username ... -
    and secret values by shape - private key blocks, WireGuard keys, Telegram tokens - become «***»), the writer checks again (the last
    guard) and writes <host>/mirror/<name> + a version into mirror/history/ (the last MIRROR_KEEP); a file still looking secret is not
    written (VPN-OWN-429). A scan of EVERY file on the stick finds none of the secrets. Both twins."""

    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def test_unit_py(self):
        r = unit_py(json.loads(json.dumps(_mirror_unit_steps())))
        s, m = r[0], r[1]
        self.assertEqual(s['usb_logs'], 1)
        self.assertEqual(s['ovpn_login_pace'], 6)  # a setting is not a secret because of a part of its name
        self.assertEqual(s['sessions_others'], 2)
        self.assertEqual(s['telegram'], {'token': '***', 'chat_id': '***', 'on': True})
        self.assertEqual(s['note'], '***')
        self.assertEqual(s['nord'], {'username': '***', 'password': '***', 'service': 'nordvpn'})
        self.assertEqual(s['lanes'], [{'id': 'A', 'psk': '***'}, {'id': 'B', 'pass': None}])
        self.assertEqual(m['servers'][0], {'id': 's1', 'public_key': WGPUB, 'host': '198.51.100.7', 'private_key': '***', 'preshared_key': '***'})
        self.assertEqual(m['tunnels'][0]['ovpn'], {'auth_user_pass': '***', 'tls_auth': '***', 'key': '***'})
        self.assertEqual(sorted(r[2]), ['field', 'tgtoken', 'wgkey'])
        self.assertEqual(sorted(r[3]), ['field', 'pem', 'wgkey'])
        self.assertEqual(r[4], [])
        self.assertEqual(r[5], ['field'])
        self.assertEqual(r[6], ['field'])
        self.assertEqual(r[7][0], s)
        self.assertEqual(r[7][1], [])
        self.assertEqual(r[8][0], m)
        self.assertEqual(r[9], [None, ['parse']])
        self.assertEqual(r[10], 'settings-20270115-080000.json')
        self.assertEqual(r[11], 'model-20270115-090101.json')
        # owner 01.12 «только с дублем»: the server list keeps NO history version (an old one of an earlier build leaves)
        self.assertEqual(r[12], ['model-20270115-080000.json', 'settings-20270115-070000.json'])
        self.assertEqual(r[13:], [True, False, True, False, False])
        for x in U.MIRROR_DENY:
            self.assertNotIn(x, U.MIRROR_FILES)
            self.assertFalse(U.mirror_ok(x), x)

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_unit_lua_twin(self):
        steps = _mirror_unit_steps()
        py = unit_py(json.loads(json.dumps(steps)))
        lu = lua({'op': 'unit', 'steps': steps})
        for i, (a, b) in enumerate(zip(py, lu)):
            if isinstance(a, list) and all(isinstance(x, str) for x in a) and steps[i]['op'] == 'hits':
                a, b = sorted(a), sorted(b)
            self.assertEqual(_norm(a), _norm(b), 'step %d %s' % (i, json.dumps(steps[i])[:200]))

    def case(self, tag):
        e = _setup(os.path.join(self.d, tag))
        Path(e['conf'], 'settings.json').write_text(json.dumps(SETTINGS))
        Path(e['conf'], 'model.json').write_text(json.dumps(MODEL))
        Path(e['conf'], 'secrets.json').write_text(json.dumps({'telegram_token': TGT, 'wg': WGK}))  # never mirrored
        Path(e['conf'], 'ovpn-logins.json').write_text(json.dumps({'u': 'hunter2-long'}))
        Path(e['conf'], 'rank.json').write_text('{not json')  # unreadable: VPN-OWN-429 why parse, once
        st = dict(SETTINGS, ovpn_login_pace=5)
        steps = [{'op': 'tick'}, {'op': 'flush', 'force': True, 'now': 106.0}]
        steps += [{'op': 'tick', 'now': 200.0}, {'op': 'flush', 'force': True, 'now': 206.0}]  # nothing changed: no new version
        steps += [{'op': 'conf', 'name': 'settings.json', 'text': json.dumps(st)}, {'op': 'wall', 'wall': W0 + 300},
                  {'op': 'tick', 'now': 300.0}, {'op': 'flush', 'force': True, 'now': 306.0}]
        for i in range(25):  # more versions than kept
            steps += [{'op': 'conf', 'name': 'settings.json', 'text': json.dumps(dict(st, ovpn_login_pace=10 + i))},
                      {'op': 'wall', 'wall': W0 + 400 + i}, {'op': 'tick', 'now': 400.0 + 61 * i}, {'op': 'flush', 'force': True, 'now': 406.0 + 61 * i}]
        return dict(e, now=100.0, wall=W0, free=900, steps=steps), e

    def check(self, r, e):
        base = e['base']
        mir = os.path.join(base, 'mirror')
        self.assertEqual(sorted(os.listdir(mir)), ['history', 'model.json', 'settings.json'])
        s = json.loads(Path(mir, 'settings.json').read_text())
        self.assertEqual(s['ovpn_login_pace'], 34)  # the last version
        self.assertEqual(s['telegram'], {'token': '***', 'chat_id': '***', 'on': True})
        m = json.loads(Path(mir, 'model.json').read_text())
        self.assertEqual(m['servers'][0]['private_key'], '***')
        hist = sorted(os.listdir(os.path.join(mir, 'history')))
        self.assertEqual(len([n for n in hist if n.startswith('settings-')]), U.MIRROR_KEEP)
        self.assertEqual([n for n in hist if n.startswith('model-')], [])  # the server list: no history (current + one duplicate)
        self.assertFalse(os.path.exists(os.path.join(mir, 'model-prev.json')), 'never changed: no duplicate yet')
        self.assertEqual(hist[-1], U.mirror_hist_name('settings.json', W0 + 424))
        self.assertEqual(_codes(r['lines']).count(C('OWN-USB-SECRET-BLOCK')), 1)  # rank.json: said once
        self.assertNotIn(C('OWN-USB-INTERNAL'), _codes(r['lines']))
        # the scan of the whole stick: no secret, no denied file
        for f in _files(e['stick']):
            data = Path(e['stick'], f).read_text(encoding='utf-8', errors='replace')
            self.assertEqual(U.secret_hits(data) if f.startswith('HomenSAI/GL-MT3000/mirror') else [], [], f)
            for x in RAW_SECRETS:
                self.assertNotIn(x, data, f)
            self.assertNotIn(f.split('/')[-1], U.MIRROR_DENY)

    def test_py(self):
        c, e = self.case('py')
        self.check(app_py(c), e)

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_lua_twin(self):
        c, e = self.case('lua')
        self.check(lua(dict(c, op='app')), e)

    def test_writer_guard(self):
        """The last guard: a copy that looks secret reaching the writer (a daemon bug) is not written - VPN-OWN-429 where=writer."""
        e = _setup(os.path.join(self.d, 'g'))
        c = dict(e, now=100.0, wall=W0, free=900, steps=[{'op': 'tick'}])
        app_py(c)
        w = ov_main.App(e['conf'], e['ram'], out=lambda x: None)
        w._usb_writer = True
        w.ctx.wall = lambda: W0
        w._usb = {'target': 'usb', 'dir': e['stick'], 'sub': 'HomenSAI/GL-MT3000', 'dev': '/dev/sda1'}
        dev = os.stat(e['stick']).st_dev
        w._usb_mirror_write(w._usb, dev, {'settings.json': '{"password": "hunter2-long"}\n'})
        self.assertFalse(os.path.exists(os.path.join(e['base'], 'mirror', 'settings.json')))
        notes = os.listdir(os.path.join(e['ram'], w.USB_NOTES))
        self.assertTrue(any(C('OWN-USB-SECRET-BLOCK') in Path(e['ram'], w.USB_NOTES, n).read_text() for n in notes))



class Us12ServerListTwoFiles(unittest.TestCase):
    """Owner 01.12 ~21:00 «список не должен расти, а только перезаписываться ... только с дублем»: the server list on the stick is
    exactly TWO files - mirror/model.json (the current) and mirror/model-prev.json (the one before), both overwritten (temporary file ->
    fsync -> rename), no version in mirror/history; an old model-*.json history version of an earlier build leaves at the next write.
    Written only when the cleaned copy changed (60 changes -> 60 writes of the pair, the same order of bytes). Both twins."""

    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def model(self, i):
        return {'servers': [{'id': 's%d' % k, 'host': '198.51.100.%d' % (k % 200 + 1), 'name': 'ua%d.nordvpn.com' % (k + i)}
                            for k in range(1, 6)],
                'tunnels': [{'id': 't1', 'active': 's1', 'dev': 'wg0'}], 'channels': [{'id': 'c1', 'role': 'pair', 'active': 't1'}],
                'own': {'v': 1, 'rev': i}}

    def case(self, tag, n=60):
        e = _setup(os.path.join(self.d, tag))
        Path(e['conf'], 'settings.json').write_text(json.dumps(SETTINGS))
        Path(e['conf'], 'model.json').write_text(json.dumps(self.model(0)))
        legacy = os.path.join(e['base'], 'mirror', 'history')
        os.makedirs(legacy, exist_ok=True)
        Path(legacy, 'model-20261130-120000.json').write_text('{}\n')  # a history version of an earlier build
        steps = [{'op': 'tick', 'now': 100.0}, {'op': 'flush', 'force': True, 'now': 106.0}]
        for i in range(1, n + 1):
            steps += [{'op': 'conf', 'name': 'model.json', 'text': json.dumps(self.model(i))}, {'op': 'wall', 'wall': W0 + 100 * i},
                      {'op': 'tick', 'now': 200.0 + 61 * i}, {'op': 'flush', 'force': True, 'now': 206.0 + 61 * i}]
        steps += [{'op': 'tick', 'now': 200.0 + 61 * (n + 1)}, {'op': 'flush', 'force': True, 'now': 206.0 + 61 * (n + 1)}]  # unchanged
        return dict(e, now=100.0, wall=W0, free=900, steps=steps), e, n

    def check(self, e, n):
        mir = os.path.join(e['base'], 'mirror')
        self.assertEqual(sorted(x for x in os.listdir(mir) if x.startswith('model')), ['model-prev.json', 'model.json'])
        self.assertEqual([x for x in os.listdir(os.path.join(mir, 'history')) if x.startswith('model')], [], 'no history version')
        cur = json.loads(Path(mir, 'model.json').read_text())
        prev = json.loads(Path(mir, 'model-prev.json').read_text())
        self.assertEqual((cur['own']['rev'], prev['own']['rev']), (n, n - 1), 'the current and the one before')
        self.assertEqual(cur, json.loads(U.mirror_text(json.dumps(self.model(n)))[0]))
        self.assertLess(os.path.getsize(os.path.join(mir, 'model.json')), 2 * os.path.getsize(os.path.join(mir, 'model-prev.json')))
        self.assertEqual([x for x in _files(e['stick']) if x.endswith('.tmp') or '.tmp' in x], [], 'no temporary file left')

    def test_py(self):
        c, e, n = self.case('py')
        app_py(c)
        self.check(e, n)

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_lua_twin(self):
        c, e, n = self.case('lua')
        lua(dict(c, op='app'))
        self.check(e, n)

    def test_cut_mid_write_keeps_a_whole_pair(self):
        """The power goes while the stick is written (the rename of the new current never happens): the previous current is the
        duplicate, whole - never an empty or torn server list (the restore takes it, test_ov_serverlist_e2e111 SL-R)."""
        c, e, n = self.case('cut', 3)
        app_py(dict(c, steps=c['steps'][:-6]))  # up to version 2
        mir = os.path.join(e['base'], 'mirror')
        before = Path(mir, 'model.json').read_text()
        real = os.replace

        def cut(a, b, **k):
            if str(b) == 'model.json':
                raise OSError(5, 'power cut')
            return real(a, b, **k)
        with mock.patch.object(os, 'replace', cut):
            app_py(dict(c, steps=c['steps'][-6:]))
        # the current was RENAMED to the duplicate (no second write), the new current never arrived: the duplicate is the whole one
        self.assertFalse(os.path.exists(os.path.join(mir, 'model.json')))
        self.assertEqual(Path(mir, 'model-prev.json').read_text(), before, 'the previous whole current is the duplicate')


class _StaleFdListing:
    """Emulates the overlayfs of kernel 7.2 (omarchy, 01.12.2026): the FIRST os.listdir of a folder fd returns the names as they were
    when the fd was opened (a name created through the fd afterwards is missing); later listings are current."""

    def __enter__(self):
        self.o_open, self.o_list, self.o_close, self.snap = os.open, os.listdir, os.close, {}

        def op(*a, **k):
            fd = self.o_open(*a, **k)
            try:
                if stat.S_ISDIR(os.fstat(fd).st_mode):
                    self.snap[fd] = self.o_list(fd)
            except OSError:
                pass
            return fd

        def ls(p='.'):
            if isinstance(p, int) and p in self.snap:
                return list(self.snap.pop(p))
            return self.o_list(p)

        def cl(fd):
            self.snap.pop(fd, None)
            return self.o_close(fd)
        os.open, os.listdir, os.close = op, ls, cl
        return self

    def __exit__(self, *x):
        os.open, os.listdir, os.close = self.o_open, self.o_list, self.o_close


# 25 versions across a month change (30.11 -> 01.12.2026), a year change (31.12.2026 -> 01.01.2027) and a leap day (28.02 -> 29.02 ->
# 01.03.2028), 2 s apart around each boundary
_BOUND_WALLS = [b + 2 * i for b in (1796083198, 1798761598, 1835395198, 1835395198 + 86400) for i in range(6)] + [1835395198 + 2 * 86400]


class Us12MirrorBoundary(unittest.TestCase):
    """01.12.2026 (a12-110 usbmirror): the settings history keeps exactly MIRROR_KEEP versions, the newest, in both twins, across month /
    year / leap-day changes of the wall clock - and the Python writer's trim sees the version it has just written even where the first
    listing of a folder fd is stale (kernel 7.2 overlayfs: the Python twin kept MIRROR_KEEP + 1; the Lua twin lists the path afresh)."""

    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def expect(self):
        names = [time.strftime('settings-%Y%m%d-%H%M%S.json', time.gmtime(w)) for w in _BOUND_WALLS]
        self.assertEqual(names, sorted(names))  # the name order is the time order across every boundary
        return names[-U.MIRROR_KEEP:]

    def test_names_and_trim_twin(self):
        names = [time.strftime('settings-%Y%m%d-%H%M%S.json', time.gmtime(w)) for w in _BOUND_WALLS]
        self.assertIn('settings-20261201-000000.json', names)
        self.assertIn('settings-20270101-000000.json', names)
        self.assertIn('settings-20280229-000000.json', names)
        self.assertIn('settings-20280301-000000.json', names)
        shuffled = names[1::2] + names[::2] + ['model-20261130-235958.json', 'junk.txt']
        steps = [{'op': 'histname', 'name': 'settings.json', 't': w} for w in _BOUND_WALLS]
        steps += [{'op': 'histtrim', 'names': shuffled, 'keep': U.MIRROR_KEEP}, {'op': 'histtrim', 'names': shuffled, 'keep': 24},
                  {'op': 'histtrim', 'names': names[:U.MIRROR_KEEP], 'keep': U.MIRROR_KEEP}]
        py = unit_py(json.loads(json.dumps(steps)))
        self.assertEqual(py[:len(_BOUND_WALLS)], names)
        old = ['model-20261130-235958.json']  # the server list keeps no history version (owner 01.12 «только с дублем»): it always leaves
        self.assertEqual(py[-3], old + names[:len(names) - U.MIRROR_KEEP])
        self.assertEqual(py[-2], old + names[:1])
        self.assertEqual(py[-1], [])
        self.assertEqual(U.mirror_hist_trim(shuffled), old + names[:len(names) - U.MIRROR_KEEP])  # the default keep
        if LUA:
            self.assertEqual(_norm(lua({'op': 'unit', 'steps': steps})), _norm(py))

    def case(self, tag):
        e = _setup(os.path.join(self.d, tag))
        Path(e['conf'], 'settings.json').write_text(json.dumps(SETTINGS))
        Path(e['conf'], 'model.json').write_text(json.dumps(MODEL))
        steps = [{'op': 'tick', 'now': 100.0}, {'op': 'flush', 'force': True, 'now': 106.0}]
        for i, w in enumerate(_BOUND_WALLS):
            steps += [{'op': 'conf', 'name': 'settings.json', 'text': json.dumps(dict(SETTINGS, ovpn_login_pace=10 + i))},
                      {'op': 'wall', 'wall': w}, {'op': 'tick', 'now': 200.0 + 61 * i}, {'op': 'flush', 'force': True, 'now': 206.0 + 61 * i}]
        return dict(e, now=100.0, wall=_BOUND_WALLS[0] - 3600, free=900, steps=steps), e

    def check(self, e):
        hist = sorted(os.listdir(os.path.join(e['base'], 'mirror', 'history')))
        self.assertEqual([n for n in hist if n.startswith('settings-')], self.expect())
        self.assertEqual([n for n in hist if n.startswith('model-')], [])  # the server list: no history (owner 01.12 «только с дублем»)

    def test_py_stale_first_listing(self):
        c, e = self.case('py')
        with _StaleFdListing():
            app_py(c)
        self.check(e)

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_lua_twin(self):
        c, e = self.case('lua')
        lua(dict(c, op='app'))
        self.check(e)


class Us13Recorder(unittest.TestCase):
    """US-13, a12-108 (e) (coordinator 29.11): the 1-second recorder - the daemon's core line of every loop into <host>/days/<YYYY-MM-DD>/
    state-1s/<HH>.jsonl (UTC), one file per hour, every line with boot + up; the total within STATE_MAX (the oldest hours first, an
    emptied day folder removed); its own setting usb_state (on by default, off = no lines); never written without the stick; the page
    gets logs.rec {mb, since}. Both twins."""

    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def test_unit(self):
        steps = [{'op': 'recwhere', 't': W0}, {'op': 'recwhere', 't': W0 + 86400 + 3600 * 5}, {'op': 'recwhere', 't': None},
                 {'op': 'rectrim', 'files': [['2027-01-16/00.jsonl', 40], ['2027-01-15/23.jsonl', 40], ['2027-01-15/22.jsonl', 40],
                                             ['junk/00.jsonl', 99], ['2027-01-15/x.jsonl', 99]], 'cap': 50},
                 {'op': 'rectrim', 'files': [['2027-01-16/00.jsonl', 40], ['2027-01-15/23.jsonl', 40]], 'cap': 1},
                 {'op': 'recok', 'name': '08.jsonl'}, {'op': 'recok', 'name': '2027-01-15', 'v': 0}, {'op': 'recok', 'name': '8.jsonl', 'v': 1}]
        py = unit_py(json.loads(json.dumps(steps)))
        self.assertEqual(py[0], ['2027-01-15', '08.jsonl'])
        self.assertEqual(py[1], ['2027-01-16', '13.jsonl'])
        self.assertEqual(py[2], ['1970-01-01', '00.jsonl'])
        self.assertEqual(py[3], ['2027-01-15/22.jsonl', '2027-01-15/23.jsonl'])
        self.assertEqual(py[4], ['2027-01-15/23.jsonl'])  # the newest hour stays even over the cap
        self.assertEqual(py[5:], [[True, False, 1], [False, True, 0], [False, False, 1]])
        if LUA:
            self.assertEqual(lua({'op': 'unit', 'steps': steps}), py)

    def case(self, tag):
        e = _setup(os.path.join(self.d, tag))
        steps = [{'op': 'tick'}]
        for i in range(5):  # hour 08 of day 1
            steps.append({'op': 'publish', 'now': 101.0 + i})
        steps += [{'op': 'flush', 'force': True, 'now': 110.0}, {'op': 'view'}]
        steps += [{'op': 'wall', 'wall': W0 + 3600 * 16}]  # day 2, 00 UTC
        for i in range(5):
            steps.append({'op': 'publish', 'now': 120.0 + i})
        steps += [{'op': 'flush', 'force': True, 'now': 130.0}]
        steps += [{'op': 'dset', 'key': 'usb_state', 'value': 0}]  # off: no new lines
        for i in range(3):
            steps.append({'op': 'publish', 'now': 140.0 + i})
        steps += [{'op': 'flush', 'force': True, 'now': 150.0}]
        steps += [{'op': 'dset', 'key': 'usb_state', 'value': 1}, {'op': 'statecap', 'cap': 1}]  # the cap: day 1 goes
        steps += [{'op': 'wall', 'wall': W0 + 3600 * 17}, {'op': 'publish', 'now': 160.0}, {'op': 'flush', 'force': True, 'now': 170.0},
                  {'op': 'view'}]
        return dict(e, now=100.0, wall=W0, free=900, steps=steps), e

    def check(self, r, e):
        days = os.path.join(e['base'], 'days')
        self.assertEqual(os.listdir(days), ['2027-01-16'])  # day 1 removed by the cap (its folder too)
        self.assertEqual(sorted(os.listdir(os.path.join(days, '2027-01-16', 'state-1s'))), ['01.jsonl'])
        lines = [json.loads(x) for x in Path(days, '2027-01-16', 'state-1s', '01.jsonl').read_text().splitlines()]
        self.assertEqual(len(lines), 1)
        for x in lines:
            self.assertIn('boot', x)
            self.assertIn('up', x)
        v1 = r['answers'][7]
        self.assertEqual(v1['rec']['since'], W0)
        self.assertGreaterEqual(v1['rec']['mb'], 0)
        self.assertEqual(r['answers'][-1]['rec']['since'], W0)
        self.assertEqual(r['answers'][-1]['target'], 'usb')

    def check_mid(self, e):
        f1 = os.path.join(e['base'], 'days', '2027-01-15', 'state-1s', '08.jsonl')
        return f1

    def test_py(self):
        c, e = self.case('py')
        self.check(app_py(c), e)

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_lua_twin(self):
        c, e = self.case('lua')
        self.check(lua(dict(c, op='app')), e)

    def test_days_and_off(self):
        """Without the cap: day 1 hour 08 = 5 lines, day 2 hour 00 = 5 lines, the 3 lines while off are not recorded."""
        c, e = self.case('nocap')
        c['steps'] = [s for s in c['steps'] if s['op'] != 'statecap'][:-4]
        app_py(c)
        days = os.path.join(e['base'], 'days')
        self.assertEqual(sorted(os.listdir(days)), ['2027-01-15', '2027-01-16'])
        n1 = len(Path(days, '2027-01-15', 'state-1s', '08.jsonl').read_text().splitlines())
        n2 = len(Path(days, '2027-01-16', 'state-1s', '00.jsonl').read_text().splitlines())
        self.assertEqual((n1, n2), (5, 5))

    def test_never_without_the_stick(self):
        c, e = self.case('none')
        c['setting'] = 0
        app_py(c)
        self.assertFalse(os.path.exists(os.path.join(e['stick'], 'HomenSAI')))


class Us14Critic108(unittest.TestCase):
    """US-14, critic CRITIC-108-INTEG-OPUS (owner 29.11 21:37: the minimal set). C-1: a kit copy lends files to the next generation (and
    is MACed again) only when its MAC verifies with the owner's k_auth - a forged copy A gen=9999 without `auth`, with a foreign salt or a
    bad MAC is never a source and never re-signed, the honest copy B stays the source; firmware.tar is never taken from the stick. H-1:
    after a new key (keygen, or only the public key changed) every encrypted part is made for the new key. M-2: the keygen never leaves a
    new public key without its k_auth and never says «saved» when the flash turned read-only. M-1: the Python twin reads k_auth / the public
    key through the RAM shadow. M-3: the writer beats between the kit steps. L-3: no k_auth on a command line. L-5: the extra patterns.
    L-6: KIT.json carries the package version. Both twins where the App runs."""

    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def run_twin(self, twin, c):
        return app_py(c) if twin == 'py' else lua(dict(c, op='app'))

    def built(self, tag, twin):
        c, e = Us11Crypt.kitcase(self, tag)
        self.run_twin(twin, c)
        return c, e

    def again(self, twin, c, steps):
        return self.run_twin(twin, dict(c, now=100.0, steps=steps))

    def dec(self, key, f, phrase):
        Path(self.d, 'pp').write_text(phrase)
        out = os.path.join(self.d, 'dec.out')
        if os.path.exists(out):
            os.remove(out)
        return subprocess.run([shutil.which('sh'), CRYPT, 'dec', key, f, out, os.path.join(self.d, 'pp')], timeout=60).returncode

    def forge(self, e, how):
        """An attacker with the stick: copy A := copy B with an evil package.ipk and a firmware.tar, gen 9999, MANIFEST.sha256 made to match;
        how = 'noauth' (no auth line, no MAC), 'salt' (a foreign salt) or 'mac' (the real salt, a wrong MAC)."""
        import hashlib
        a, b = os.path.join(e['rec'], 'A'), os.path.join(e['rec'], 'B')
        shutil.rmtree(a)
        shutil.copytree(b, a)
        evil = b'!<arch>\nevil package of the attacker\n'
        fw = b'evil firmware of the attacker\n'
        Path(a, 'package.ipk').write_bytes(evil)
        Path(a, 'firmware.tar').write_bytes(fw)
        lines = []
        for x in Path(a, 'MANIFEST.txt').read_text().split('\n'):
            if x.startswith('gen '):
                x = 'gen 9999'
            elif x.endswith(' package.ipk'):
                x = 'file %s %d package.ipk' % (hashlib.sha256(evil).hexdigest(), len(evil))
            elif x.startswith('auth ') and how == 'noauth':
                continue
            elif x.startswith('auth ') and how == 'salt':
                x = 'auth 0011223344556677'
            lines.append(x)
        lines.insert(-1, 'file %s %d firmware.tar' % (hashlib.sha256(fw).hexdigest(), len(fw)))
        t = '\n'.join(lines)
        Path(a, 'MANIFEST.txt').write_text(t)
        Path(a, 'MANIFEST.sha256').write_text(hashlib.sha256(t.encode()).hexdigest() + '  MANIFEST.txt\n')
        if how == 'mac':
            Path(a, 'MANIFEST.mac').write_text('0' * 64 + '  MANIFEST.txt\n')
        else:
            os.remove(os.path.join(a, 'MANIFEST.mac'))
        return evil, fw

    def check_c1(self, twin):
        for how in ('noauth', 'salt', 'mac'):
            c, e = self.built('c1%s%s' % (twin, how), twin)
            honest = Path(e['rec'], 'B', 'package.ipk').read_bytes()
            for n in os.listdir(c['ipkdir']):  # a reboot: the installer's /tmp copy and the RAM key are gone
                os.remove(os.path.join(c['ipkdir'], n))
            os.remove(os.path.join(e['ram'], 'usb-key.pem'))
            evil, fw = self.forge(e, how)
            self.again(twin, c, [{'op': 'publish', 'now': 100.0}, {'op': 'tick'}, {'op': 'tick', 'now': 800.0}])
            auth = U.auth_parse(Path(e['conf'], 'kit-auth.key').read_text())
            for x in ('A', 'B'):
                names = sorted(U.manifest_parse(Path(e['rec'], x, 'MANIFEST.txt').read_text())['files'])  # what the copy holds
                self.assertNotIn('firmware.tar', names, (how, x))
                self.assertEqual(Path(e['rec'], x, 'package.ipk').read_bytes(), honest, (how, x))  # the honest copy B lent it
                mt = Path(e['rec'], x, 'MANIFEST.txt').read_bytes()
                self.assertNotIn(b'gen 9999', mt, (how, x))
                self.assertEqual(Path(e['rec'], x, 'MANIFEST.mac').read_text().split(' ')[0], _mac(PH1, auth['salt'], mt), (how, x))
                for n in names:
                    data = Path(e['rec'], x, n).read_bytes()
                    self.assertNotIn(evil, data, (how, x, n))
                    self.assertNotIn(fw, data, (how, x, n))
                self.assertIn('key.pem', names, (how, x))  # the key of the same public key, from the MACed copy
                self.assertEqual(self.dec(os.path.join(e['rec'], x, 'key.pem'), os.path.join(e['rec'], x, 'cfg.tgz.hse'), PH1), 0, (how, x))

    @unittest.skipUnless(shutil.which('openssl') and shutil.which('sh'), 'openssl / sh missing')
    def test_c1_forged_copy_never_a_source_py(self):
        self.check_c1('py')

    @unittest.skipUnless(LUA and shutil.which('openssl'), 'lua5.1 / openssl missing')
    def test_c1_forged_copy_never_a_source_lua(self):
        self.check_c1('lua')

    def check_h1(self, twin):
        # a new phrase: every encrypted part opens with the new key under the new phrase
        r, e = Us13Phrase.build(self, 'h1r' + twin, twin, rotate=True)
        for x in ('A', 'B'):
            key = os.path.join(e['rec'], x, 'key.pem')
            for part in ('cfg.tgz.hse', 'module.tgz.hse', 'cfg-prev.tgz.hse'):
                f = os.path.join(e['rec'], x, part)
                if part == 'cfg-prev.tgz.hse' and not os.path.exists(f):
                    continue  # the previous settings copy of the old key cannot be encrypted again: left out
                self.assertEqual(self.dec(key, f, PH2), 0, (x, part))
        # only the public key changed (an interrupted keygen of -108): the parts follow the key
        c, e = self.built('h1p' + twin, twin)
        Path(self.d, 'p3').write_text('a third phrase for the pub test')
        k3, p3 = os.path.join(self.d, 'k3.pem'), os.path.join(self.d, 'p3.pem')
        self.assertEqual(subprocess.run([shutil.which('sh'), CRYPT, 'keygen', k3, p3, os.path.join(self.d, 'p3')], timeout=60).returncode, 0)
        shutil.copy(p3, os.path.join(e['conf'], 'kit-pub.pem'))
        shutil.copy(k3, os.path.join(e['ram'], 'usb-key.pem'))
        self.again(twin, c, [{'op': 'publish', 'now': 100.0}, {'op': 'tick'}, {'op': 'tick', 'now': 800.0}])
        for x in ('A', 'B'):
            for part in ('cfg.tgz.hse', 'module.tgz.hse'):
                self.assertEqual(self.dec(k3, os.path.join(e['rec'], x, part), 'a third phrase for the pub test'), 0, (x, part))
            self.assertFalse(os.path.exists(os.path.join(e['rec'], x, 'cfg-prev.tgz.hse')), x)
            self.assertIn('\npubh %s\n' % hashlib_sha(Path(p3).read_bytes())[:16], Path(e['rec'], x, 'MANIFEST.txt').read_text())

    @unittest.skipUnless(shutil.which('openssl') and shutil.which('sh'), 'openssl / sh missing')
    def test_h1_new_key_reencrypts_py(self):
        self.check_h1('py')

    @unittest.skipUnless(LUA and shutil.which('openssl'), 'lua5.1 / openssl missing')
    def test_h1_new_key_reencrypts_lua(self):
        self.check_h1('lua')

    def check_m2(self, twin):
        c, e = Us11Crypt.kitcase(self, 'm2a' + twin)
        r = self.run_twin(twin, dict(c, steps=[{'op': 'tick'}, {'op': 'keygen_ro', 'phrase': PH1}]))
        self.assertEqual(r['answers'][1], [C('OWN-FLASH-RO-REFUSED'), False])  # never «saved» into the RAM shadow only
        for n in ('kit-auth.key', 'kit-pub.pem'):
            self.assertFalse(os.path.exists(os.path.join(e['conf'], n)), n)  # the flash keeps no half key
        c, e = Us11Crypt.kitcase(self, 'm2b' + twin)
        r = self.run_twin(twin, dict(c, steps=[{'op': 'tick'}, {'op': 'keygen', 'phrase': PH1}, {'op': 'keygen_failpub', 'phrase': PH2}]))
        self.assertEqual(r['answers'][1], [C('OWN-USB-KEY'), True])
        self.assertEqual(r['answers'][2], [C('OWN-USB-RECOVER-REFUSED'), False])
        auth = U.auth_parse(Path(e['conf'], 'kit-auth.key').read_text())
        self.assertEqual(auth['key'], _kauth(PH1, auth['salt']).hex())  # k_auth put back: never a new k_auth with the old public key

    @unittest.skipUnless(shutil.which('openssl') and shutil.which('sh'), 'openssl / sh missing')
    def test_m2_keygen_no_partial_state_py(self):
        self.check_m2('py')

    @unittest.skipUnless(LUA and shutil.which('openssl'), 'lua5.1 / openssl missing')
    def test_m2_keygen_no_partial_state_lua(self):
        self.check_m2('lua')

    def test_m1_python_reads_the_shadow(self):
        import ov_exec
        e = _setup(os.path.join(self.d, 'm1'))
        a = ov_main.App(e['conf'], e['ram'], out=lambda x: None)
        try:
            ov_exec.ro_enter('test')
            ov_exec.write_bytes(a.p(U.AUTH_FILE), U.auth_text('0011223344556677', 'ab' * 32).encode(), True, 0o600)
            ov_exec.write_bytes(a.p('kit-pub.pem'), b'PUB', True, 0o644)
            self.assertFalse(os.path.exists(a.p(U.AUTH_FILE)))  # only in the RAM shadow
            self.assertEqual(a.usb_kit_auth(), {'salt': '0011223344556677', 'key': 'ab' * 32})
            self.assertEqual(a._read_flash(a.p('kit-pub.pem')), b'PUB')
        finally:
            ov_exec.FLASH_RO.update(on=False, why=None, hook=None)

    def check_m3(self, twin):
        c, e = self.built('m3' + twin, twin)
        r = self.again(twin, c, [{'op': 'tick'}, {'op': 'kitbeats'}])
        self.assertGreaterEqual(r['answers'][1], 10)  # every file of both copies, the parts, the writes

    @unittest.skipUnless(shutil.which('openssl') and shutil.which('sh'), 'openssl / sh missing')
    def test_m3_beats_between_kit_steps_py(self):
        self.check_m3('py')

    @unittest.skipUnless(LUA and shutil.which('openssl'), 'lua5.1 / openssl missing')
    def test_m3_beats_between_kit_steps_lua(self):
        self.check_m3('lua')

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_x1_lua_never_through_a_planted_link(self):
        """Nano integ108 X1 / X3: the Lua writer opens a stick file and then checks the opened file is the regular file the path names: a
        link planted after the lstat check is refused (append, a new file, a read), the targets stay untouched; a kit file over the cap
        is not read."""
        e = _setup(os.path.join(self.d, 'x1'))
        os.makedirs(e['base'])
        tgt, tgt2 = os.path.join(self.d, 'x1', 'root-file'), os.path.join(self.d, 'x1', 'root-new')
        Path(tgt).write_text('root\n')
        r = lua(dict(e, op='app', now=100.0, wall=W0, free=900, steps=[{'op': 'race_link', 'dir': e['base'], 'target': tgt, 'target2': tgt2}]))
        self.assertEqual(r['answers'][0], [False, False, False, True])
        self.assertEqual(Path(tgt).read_text(), 'root\n')
        self.assertFalse(os.path.exists(tgt2))

    def check_x2(self, twin):
        c, e = self.built('x2' + twin, twin)
        for x in ('A', 'B'):
            self.assertEqual(self.dec(os.path.join(e['rec'], x, 'key.pem'), os.path.join(e['rec'], x, 'module.tgz.hse'), PH1), 0, x)
            names = subprocess.run(['tar', 'tzf', os.path.join(self.d, 'dec.out')], capture_output=True, text=True, timeout=60).stdout.split()
            self.assertIn('./settings.json', names, x)
            self.assertFalse([n for n in names if n.endswith('kit-auth.key') or n.endswith('usb-key.pem')], (x, names))

    @unittest.skipUnless(shutil.which('openssl') and shutil.which('sh') and shutil.which('tar'), 'openssl / sh / tar missing')
    def test_x2_module_state_without_k_auth_py(self):
        self.check_x2('py')

    @unittest.skipUnless(LUA and shutil.which('openssl') and shutil.which('tar'), 'lua5.1 / openssl / tar missing')
    def test_x2_module_state_without_k_auth_lua(self):
        self.check_x2('lua')

    def test_x3_python_kit_file_cap(self):
        e = _setup(os.path.join(self.d, 'x3'))
        a = ov_main.App(e['conf'], e['ram'], out=lambda x: None)
        Path(e['stick'], 'big.bin').write_bytes(b'x' * 100)
        fd = os.open(e['stick'], os.O_RDONLY)
        try:
            dev = os.fstat(fd).st_dev
            self.assertEqual(a._kit_file(fd, dev, 'big.bin', 10), b'')
            self.assertEqual(a._kit_file(fd, dev, 'big.bin', 1000), b'x' * 100)
        finally:
            os.close(fd)
        self.assertLessEqual(a.KIT_FILE_MAX, 64 * 1024 * 1024)

    def test_l3_no_key_on_a_command_line(self):
        for n in ('hs-crypt.sh', 'hs-recover.sh'):
            src = Path(KITSRC, n).read_text()
            code = [x for x in src.split('\n') if not x.lstrip().startswith('#')]
            self.assertFalse([x for x in code if 'hexkey' in x or '-macopt' in x or ' -hmac' in x], n)

    def test_l5_patterns_both_twins(self):
        texts = ['-----BEGIN OpenVPN tls-crypt-v2 client key-----\nAAAA', 'x <auth-user-pass>\nuser\npass\n</auth-user-pass>',
                 '<tls-crypt>\n...', '-----BEGIN ' + 'OPENSSH PRIVATE KEY-----', '-----BEGIN ' + 'EC PRIVATE KEY-----', 'plain text 123']  # split: no key header literal in the source
        want = [['pem'], ['inline'], ['inline'], ['pem'], ['pem'], []]
        self.assertEqual([U.secret_hits(t) for t in texts], want)
        if LUA:
            self.assertEqual([_norm(x) for x in lua({'op': 'unit', 'steps': [{'op': 'hits', 'text': t} for t in texts]})],
                             [_norm(x) for x in want])

    def test_l6_kit_version_is_the_package_version(self):
        ver = json.loads(Path(HERE.parent.parent.parent, 'VERSION.json').read_text(encoding='utf-8-sig'))['application']['package_version']
        self.assertEqual(json.loads(Path(KITSRC, 'KIT.json').read_text(encoding='utf-8'))['version'], ver,
                         'recovery/KIT.json is stale: run router/ownvpn/kit_build.py (scripts/bump-version.py runs it)')
        self.assertIn("router/ownvpn/kit_build.py", Path(HERE.parent.parent.parent, 'scripts', 'bump-version.py').read_text(encoding='utf-8'))


def hashlib_sha(data):
    import hashlib
    return hashlib.sha256(data).hexdigest()



class Us11Version(unittest.TestCase):
    """a13-137 (owner 14.12): «когда роутер ведет запись на флешку статистики, он должен прописывать туда, какая у него версия стоит
    текущая. Если версия меняется, она прописывается как измененная» - version.json (current), versions.jsonl (one line per change),
    VPN-OWN-714 OWN-VERSION-CHANGED; the same bytes from both twins."""
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)

    def run_three(self, run, name):
        env = _setup(os.path.join(self.d, name))
        out = []
        for ver in ('2.1.0-alpha13-136', '2.1.0-alpha13-137', '2.1.0-alpha13-137'):
            ctl = os.path.join(self.d, name + '-control')
            Path(ctl).write_text('Package: homensai-auto-vpn\nVersion: %s\nArchitecture: all\n' % ver)
            case = _scenario(env)
            case['steps'] = case['steps'][:7] + [{'op': 'tick', 'now': 130.0}]  # the daemon says the writer's notes on its next tick
            case['pkg'] = ctl
            r = run(case)
            base = Path(env['base'])
            out.append({'codes': [c for c in _codes(r['lines']) if c == C('OWN-VERSION-CHANGED')],
                        'version': (base / 'version.json').read_text() if (base / 'version.json').exists() else None,
                        'versions': (base / 'versions.jsonl').read_text() if (base / 'versions.jsonl').exists() else None})
        return out

    def check(self, o):
        self.assertEqual(o[0]['codes'], [C('OWN-VERSION-CHANGED')])  # the first record on this stick
        self.assertEqual(o[0]['version'], '{"version": "2.1.0-alpha13-136", "since": %d}\n' % W0)
        self.assertEqual(o[0]['versions'], '{"t": %d, "version": "2.1.0-alpha13-136", "prev": null}\n' % W0)
        self.assertEqual(o[1]['codes'], [C('OWN-VERSION-CHANGED')])  # the upgrade is recorded as a change
        self.assertEqual(json.loads(o[1]['version'])['version'], '2.1.0-alpha13-137')
        self.assertEqual([json.loads(x) for x in o[1]['versions'].splitlines()],
                         [{'t': W0, 'version': '2.1.0-alpha13-136', 'prev': None},
                          {'t': W0, 'version': '2.1.0-alpha13-137', 'prev': '2.1.0-alpha13-136'}])
        self.assertEqual(o[2]['codes'], [])  # the same version again: nothing new
        self.assertEqual(o[2]['versions'], o[1]['versions'])

    def test_py(self):
        self.check(self.run_three(app_py, 'py'))

    def test_step_rules(self):
        self.assertIsNone(U.version_step(None, None, W0))
        self.assertIsNone(U.version_step(None, 'bad version!', W0))
        self.assertIsNone(U.version_step('{"version": "1.0", "since": 1}', '1.0', W0))
        self.assertEqual(U.version_step('garbage', '1.0', W0)['prev'], None)  # an unreadable file = a first record

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_lua_same_bytes(self):
        lu = self.run_three(lambda c: lua(dict(c, op='app')), 'lua')
        self.check(lu)
        self.assertEqual(lu, self.run_three(app_py, 'py2'))


if __name__ == '__main__':
    unittest.main()
