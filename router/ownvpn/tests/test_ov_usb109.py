# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-109 usb: the re-check of a stick that is not used and the stick WATCHDOG (both twins).
Stand -108 (30.11 01:51, power cut, single-partition exFAT stick HSLOGS): one look at the boot said `VPN-OWN-397 error=write where=look`
and the stick was never taken again (status.logs target=internal why=write for 25 minutes, no HomenSAI folder). Root cause (Lua twin, the
stand runs it): nixio reads a mode as the decimal digits of the octal mode - `nixio.fs.mkdir(p,493)` raised «bad argument #2» at every
look, mapped to EIO = «error=write», said once (the same why is never said again). Owner 29.11 21:40: the stick never disappears silently.
  UW-1  shared unit cases of the new ov_usb helpers (retry_after, disk_of, dev_gone, pwr_fix, kmsg_gone, watch_view, view)
  UW-2  a look that fails at the boot (the stick refuses writes) is repeated after 15 s, not after 300 s: re-taken (396) and the return
        said once (492); the 397 line names the system error (errno); a stick mounted late is taken at once (the mount change)
  UW-3  the watchdog: a stick pulled out while idle is seen within 15 s through sysfs (494 why=gone) and taken again when back (492);
        a stick that stops taking writes while idle is seen by the write test within 60 s (494 why=io); a kernel «USB disconnect» makes
        the check at once; the disk gone at a periodic look is never a silent «held»
  UW-4  the USB autosuspend of the chosen stick: control=auto -> on (493 once per hour), given back at the release; on stays untouched
  UW-5  a write test that hangs = the writer silent = the daemon falls back on the stale heartbeat (405 where=hung, unchanged); the
        daemon never touches the stick
  UW-6  the Lua sources never pass nixio a mode that is not octal digits
Python is the reference; the Lua twin must answer alike."""
import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from test_ov_usb107 import LUA, PKG, W0, C, U, _codes, _norm, _setup, app_py, lua

BARE = 'ubi0_1 /overlay ubifs rw 0 0\n'


def _sysfs(d, control='on'):
    """A fake sysfs of one USB stick: /sys/block/sda -> .../usb1/1-1/1-1:1.0/host0/target0:0:0/0:0:0:0/block/sda (1-1 = the USB device
    with idVendor and power/control)."""
    sysd = os.path.join(d, 'sys')
    usbdev = os.path.join(sysd, 'devices', 'platform', '11200000.xhci', 'usb1', '1-1')
    scsi = os.path.join(usbdev, '1-1:1.0', 'host0', 'target0:0:0', '0:0:0:0')
    blk = os.path.join(scsi, 'block', 'sda')
    os.makedirs(blk)
    os.makedirs(os.path.join(usbdev, 'power'))
    os.makedirs(os.path.join(sysd, 'block'))
    for path, text in ((os.path.join(usbdev, 'idVendor'), '090c\n'), (os.path.join(usbdev, 'serial'), '3E7E8D3E655C5D74\n'),
                       (os.path.join(usbdev, 'power', 'control'), control + '\n'),
                       (os.path.join(usbdev, 'power', 'autosuspend_delay_ms'), '2000\n'),
                       (os.path.join(usbdev, 'power', 'runtime_status'), 'active\n'), (os.path.join(scsi, 'state'), 'running\n')):
        with open(path, 'w') as f:
            f.write(text)
    os.symlink(scsi, os.path.join(blk, 'device'))
    os.symlink(blk, os.path.join(sysd, 'block', 'sda'))
    return {'sysdir': sysd, 'link': os.path.join(sysd, 'block', 'sda'), 'blk': blk, 'control': os.path.join(usbdev, 'power', 'control')}


def _unit_steps():
    s = [{'op': 'retry', 'n': n} for n in (1, 2, 3, 4, 9, 0)]
    s += [{'op': 'diskof', 'dev': x} for x in ('/dev/sda1', '/dev/sdb', '/dev/sdab12', '/dev/mmcblk0p1', '/dev/sda1x', 'sda1')]
    s += [{'op': 'devgone', 'present': p, 'state': t} for p, t in ((True, 'running\n'), (True, 'offline\n'), (False, 'running'), (True, ''))]
    s += [{'op': 'pwrfix', 'text': t} for t in ('auto\n', 'on\n', '', 'auto ')]
    s += [{'op': 'kgone', 'line': t} for t in ('[  9.1] usb 1-1: USB disconnect, device number 2', 'usb 1-1: new high-speed USB device', '')]
    s += [{'op': 'wview', 'st': x} for x in ({'hb': 200.5, 'ok': 140.2, 'pwr': 'set', 'fix': 100.0}, {'hb': 900.0, 'ok': 899.0, 'pwr': 'x', 'fix': 100.0},
                                             {'ok': 1.0}, {})]
    s += [{'op': 'view109', 'state': {'target': 'usb', 'sub': 'HomenSAI/r', 'free_mb': 900, 'hb': 300.0, 'ok': 290.0, 'pwr': 'on'}, 'setting': 1},
          {'op': 'view109', 'state': {'target': 'internal', 'hb': 300.0, 'ok': 290.0, 'pwr': 'on', 'code': 'VPN-OWN-494'}, 'setting': 1}]
    return s


def unit_py(steps):
    out = []
    for s in steps:
        op = s['op']
        r = None
        if op == 'retry':
            r = U.retry_after(s['n'])
        elif op == 'diskof':
            r = U.disk_of(s['dev'])
        elif op == 'devgone':
            r = U.dev_gone(s['present'], s['state'])
        elif op == 'pwrfix':
            r = U.pwr_fix(s['text'])
        elif op == 'kgone':
            r = U.kmsg_gone(s['line'])
        elif op == 'wview':
            r = U.watch_view(s['st'])
        elif op == 'view109':
            r = U.view(s['state'], s['setting'])
        out.append(r)
    return out


class Uw1Unit(unittest.TestCase):
    def test_py(self):
        r = unit_py(_unit_steps())
        self.assertEqual(r[:6], [15, 60, 300, 300, 300, 15])
        self.assertEqual(r[6:12], ['sda', 'sdb', 'sdab', None, None, None])
        self.assertEqual(r[12:16], [None, 'offline', 'gone', None])
        self.assertEqual(r[16:20], [True, False, False, True])
        self.assertEqual(r[20:23], [True, False, False])
        self.assertEqual(r[23], {'seen': 60, 'pwr': 'set', 'fixed': 100})  # fixed 100.5 s ago (shown FIX_SHOW s)
        self.assertEqual(r[24], {'seen': 1})
        self.assertEqual(r[25:27], [{}, {}])
        self.assertEqual(r[27]['seen'], 10)
        self.assertEqual(r[27]['pwr'], 'on')
        self.assertNotIn('seen', r[28])
        self.assertNotIn('pwr', r[28])

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_lua_twin(self):
        steps = _unit_steps()
        py = unit_py(steps)
        lu = lua({'op': 'unit', 'steps': steps})
        for i, (a, b) in enumerate(zip(py, lu)):
            self.assertEqual(_norm(a), _norm(b), 'step %d %s' % (i, steps[i]))


def _line(lines, code):
    return next((x for x in lines if code in x), '')


class Uw2Uw5App(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def cases(self, tag):
        out = {}

        def env(name, sysfs=None, mounts=None):
            e = _setup(os.path.join(self.d, tag, name))
            if mounts is not None:
                with open(e['mounts'], 'w') as f:
                    f.write(mounts)
            sf = _sysfs(os.path.join(self.d, tag, name), sysfs) if sysfs else None
            if sf:
                e = dict(e, sysdir=sf['sysdir'])
            return e, sf
        # UW-2 the boot: the stick refuses the write test at the first look, takes writes 5 s later
        e, _ = env('boot')
        out['boot'] = dict(e, now=100.0, wall=W0, free=900, steps=[
            {'op': 'eio'}, {'op': 'tick'}, {'op': 'view'}, {'op': 'eio_off', 'now': 105.0}, {'op': 'tick', 'now': 110.0},
            {'op': 'tick', 'now': 115.0}, {'op': 'view'}, {'op': 'tick', 'now': 200.0}])
        # UW-2 the stick mounted late (GL's mountd after the module's first look)
        e, _ = env('late', mounts=BARE)
        out['late'] = dict(e, now=100.0, wall=W0, free=900, steps=[
            {'op': 'tick'}, {'op': 'tick', 'now': 115.0}, {'op': 'tick', 'now': 175.0},
            {'op': 'mounts', 'text': BARE + '/dev/sda1 %s exfat rw,relatime 0 0\n' % e['stick'], 'now': 277.0}, {'op': 'tick'}, {'op': 'view'}])
        # UW-3 pulled out while idle (sysfs), back 15 s later
        e, sf = env('pull', 'on')
        out['pull'] = dict(e, now=100.0, wall=W0, free=900, steps=[
            {'op': 'tick'}, {'op': 'view'}, {'op': 'tick', 'now': 130.0}, {'op': 'sysrm', 'path': sf['link'], 'now': 140.0},
            {'op': 'tick', 'now': 145.0}, {'op': 'view'}, {'op': 'sysln', 'to': sf['blk'], 'path': sf['link']}, {'op': 'tick', 'now': 160.0}])
        # UW-3 the stick stops taking writes while idle (no sysfs): the write test finds it
        e, _ = env('idle')
        out['idle'] = dict(e, now=100.0, wall=W0, free=900, steps=[
            {'op': 'tick'}, {'op': 'tick', 'now': 101.0}, {'op': 'rm', 'path': e['stick'], 'now': 150.0}, {'op': 'tick', 'now': 155.0},
            {'op': 'tick', 'now': 161.0}, {'op': 'view'}])  # 101: the first batch (the 396 line) written - then nothing to write
        # UW-3 a kernel «USB disconnect»: the check at once (not after 15 s)
        e, sf = env('kgone', 'on')
        out['kgone'] = dict(e, now=100.0, wall=W0, free=900, steps=[
            {'op': 'tick'}, {'op': 'sysrm', 'path': sf['link']},
            {'op': 'klog', 'lines': ['[  612.5] usb 1-1: USB disconnect, device number 2'], 'now': 101.0}, {'op': 'tick'}])
        # UW-3 the disk gone exactly at a periodic look (the mount still listed): never a silent «held»
        e, sf = env('look', 'on')
        out['look'] = dict(e, now=100.0, wall=W0, free=900, steps=[
            {'op': 'tick'}, {'op': 'event', 'line': 'x', 'n': 2, 'now': 399.0}, {'op': 'flush', 'force': True},
            {'op': 'sysrm', 'path': sf['link']}, {'op': 'tick', 'now': 400.0}])
        # UW-4 autosuspend on (control=auto): switched off, said once, given back at the release
        e, sf = env('susp', 'auto')
        out['susp'] = dict(e, now=100.0, wall=W0, free=900, steps=[
            {'op': 'tick'}, {'op': 'sysread', 'path': sf['control']}, {'op': 'view'},
            {'op': 'syswrite', 'path': sf['control'], 'text': 'auto\n', 'now': 120.0}, {'op': 'tick'}, {'op': 'sysread', 'path': sf['control']},
            {'op': 'exists', 'path': os.path.join(e['ram'], 'usb-pwr.json')}, {'op': 'setting', 'v': 0, 'now': 130.0}, {'op': 'tick'},
            {'op': 'sysread', 'path': sf['control']}, {'op': 'exists', 'path': os.path.join(e['ram'], 'usb-pwr.json')}])
        e, sf = env('on', 'on')
        out['on'] = dict(e, now=100.0, wall=W0, free=900, steps=[
            {'op': 'tick'}, {'op': 'view'}, {'op': 'setting', 'v': 0, 'now': 130.0}, {'op': 'tick'}, {'op': 'sysread', 'path': sf['control']},
            {'op': 'exists', 'path': os.path.join(e['ram'], 'usb-pwr.json')}])
        # UW-5 the write test hangs: the writer is silent, the daemon falls back on the stale heartbeat (unchanged); never the stick itself
        e, _ = env('hung')
        out['hung'] = dict(e, now=100.0, wall=W0, free=900, steps=[
            {'op': 'tick'}, {'op': 'guard'}, {'op': 'dtick', 'now': 131.0}, {'op': 'view'}])
        return out

    def check(self, r):
        a = {k: v['answers'] for k, v in r.items()}
        cs = {k: [c for c in _codes(v['lines']) if c >= 'VPN-OWN-396'] for k, v in r.items()}
        # UW-2
        self.assertEqual(a['boot'][1], 'internal')
        self.assertEqual(a['boot'][2]['code'], C('OWN-USB-LOST'))
        self.assertEqual(a['boot'][2]['why'], 'write')
        self.assertEqual(a['boot'][4], 'internal')  # no look before 15 s
        self.assertEqual(a['boot'][5], 'usb')  # re-taken 15 s after the failed look (the old code: 300 s)
        self.assertEqual(a['boot'][6]['dir'], 'HomenSAI/GL-MT3000')
        self.assertEqual(cs['boot'], [C('OWN-USB-LOST'), C('OWN-USB-USED'), C('OWN-USB-BACK')])  # the return said once
        self.assertIn('errno=EIO', _line(r['boot']['lines'], C('OWN-USB-LOST')))
        self.assertIn('after=15', _line(r['boot']['lines'], C('OWN-USB-BACK')))
        self.assertIn('was=%s' % C('OWN-USB-LOST'), _line(r['boot']['lines'], C('OWN-USB-BACK')))
        self.assertEqual(a['late'][:3], ['internal', 'internal', 'internal'])
        self.assertEqual(a['late'][4], 'usb')
        self.assertEqual(cs['late'], [C('OWN-USB-USED')])  # absence is no loss: no 397 / 492
        # UW-3
        self.assertEqual(a['pull'][0], 'usb')
        self.assertEqual(a['pull'][1]['pwr'], 'on')
        self.assertEqual(a['pull'][1]['seen'], 0)
        self.assertEqual(a['pull'][2], 'usb')
        self.assertEqual(a['pull'][4], 'internal')  # 5 s after the pull (the cheap check every 15 s)
        self.assertEqual(a['pull'][5]['code'], C('OWN-USB-WATCH-LOST'))
        self.assertEqual(a['pull'][7], 'usb')  # back after 15 s
        self.assertEqual(cs['pull'], [C('OWN-USB-USED'), C('OWN-USB-WATCH-LOST'), C('OWN-USB-USED'), C('OWN-USB-BACK')])
        self.assertIn('why=gone', _line(r['pull']['lines'], C('OWN-USB-WATCH-LOST')))
        self.assertEqual(a['idle'][3], 'usb')  # no write test before 60 s without a write
        self.assertEqual(a['idle'][4], 'internal')  # 60 s after the last verified write (<= 90 s)
        self.assertEqual(a['idle'][5]['code'], C('OWN-USB-WATCH-LOST'))
        lw = _line(r['idle']['lines'], C('OWN-USB-WATCH-LOST'))
        self.assertIn('why=io', lw)
        self.assertIn('error=ENOENT', lw)
        self.assertIn('idle=60', lw)
        self.assertEqual(a['kgone'][2], ['gone'])
        self.assertEqual(a['kgone'][3], 'internal')  # 1 s after the pull
        self.assertEqual(cs['kgone'], [C('OWN-USB-USED'), C('OWN-USB-WATCH-LOST')])
        self.assertEqual(a['look'][4], 'internal')
        self.assertEqual(cs['look'], [C('OWN-USB-USED'), C('OWN-USB-WATCH-LOST')])
        # UW-4
        self.assertEqual(a['susp'][1], 'on')
        self.assertEqual(a['susp'][2]['pwr'], 'set')
        self.assertEqual(a['susp'][2]['fixed'], 0)
        self.assertEqual(a['susp'][5], 'on')  # switched off again
        self.assertTrue(a['susp'][6])
        self.assertEqual(a['susp'][9], 'auto')  # given back at the release
        self.assertFalse(a['susp'][10])
        self.assertEqual(cs['susp'], [C('OWN-USB-USED'), C('OWN-USB-AUTOSUSPEND')])  # once per hour
        ls = _line(r['susp']['lines'], C('OWN-USB-AUTOSUSPEND'))
        for x in ('set=on', 'delay=2000', 'dev=1-1', 'status=active'):
            self.assertIn(x, ls)
        self.assertEqual(a['on'][1]['pwr'], 'on')
        self.assertEqual(a['on'][4], 'on')  # never written
        self.assertFalse(a['on'][5])
        self.assertEqual(cs['on'], [C('OWN-USB-USED')])
        # UW-5
        self.assertEqual(a['hung'][2], 'internal')
        self.assertEqual(a['hung'][3]['why'], 'hung')
        self.assertEqual(cs['hung'], [C('OWN-USB-USED'), C('OWN-USB-SLOW')])
        self.assertIn('where=hung', _line(r['hung']['lines'], C('OWN-USB-SLOW')))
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
            self.assertEqual(_norm(py[k]['answers']), _norm(lu[k]['answers']), k)
            self.assertEqual(_codes(py[k]['lines']), _codes(lu[k]['lines']), k)


class Uw6NixioModes(unittest.TestCase):
    def test_lua_modes_are_octal_digits(self):
        """nixio reads a mode as the decimal digits of the octal mode: any digit 8 or 9 raises (the stand -108 root cause)."""
        bad = []
        for f in sorted((PKG / 'lua').glob('*.lua')):
            for n, line in enumerate(f.read_text(encoding='utf-8').split('\n'), 1):
                for m in re.finditer(r'(?:fs\.mkdir|fs\.chmod|\bx\.open|nixio\.open|nx\.open)\(([^()]|\([^()]*\))*,\s*([0-9]+)\s*\)', line):
                    if re.search('[89]', m.group(2)):
                        bad.append('%s:%d %s' % (f.name, n, m.group(0)))
        self.assertEqual(bad, [])

    def test_watchdog_only_in_the_writer(self):
        py = (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        tick = py.split('    def usb_tick(self, now=None):')[1].split('\n    def ')[0]
        self.assertNotIn('usb_watch', tick)
        self.assertNotIn('usb_pwr', tick)
        step = py.split('    def usb_writer_step(self, now):')[1].split('\n    def ')[0]
        self.assertIn('self.usb_watch(now)', step)


if __name__ == '__main__':
    unittest.main()
