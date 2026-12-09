# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, 30.11 (a12-110; owner 30.11 ~13:00 «Флешку, которая изначально используется, записать (серийный номер) во флеш роутера;
если флешка поменялась - предупреждение: флешка неизвестна, была такая-то, поставлена эта; использовать ли эту флешку или нет»), both twins:
  ST-1  shared unit cases (ident_make, ident_same, ident_short / ident_text: the last 4 characters of a serial only, stick_decide, uuids)
  ST-2  the first stick is adopted silently (its identity on flash, no code); the same stick pulled out and plugged in again: no warning
  ST-3  another serial -> not used (no write, no folder, no check), VPN-OWN-413 once, the page shows both sticks (last 4 characters only);
        the same serial with another UUID (formatted again) -> the same warning; a stick without a serial: UUID + size + model (weak)
  ST-4  «Использовать эту флешку» -> its identity saved (414 do=accept), taken at once; «Не использовать» -> refused (414 do=refuse) until it
        is removed - plugged in again = asked again (413 once more); a wrong / stale page token -> 415 why=key, no stick waiting -> why=none
  ST-5  «Забыть флешку» -> the next stick is adopted and said once (414 do=adopt); the setting usb_warn_new 0 -> any stick taken as before
  ST-6  critic -110 M-1: the identity is the DISK - another partition of the SAME stick (HSKIT / HSDATA, another UUID) is the same stick
        (an older record with one UUID too, and it learns all the partitions); a partition formatted again elsewhere is not; a stick
        without a serial right after «Подготовить флешку» (all UUIDs new) is adopted, another weak stick of the same model is not
  ST-7  coordinator (Nano): the page's unknown-stick block passes new / was through ident_short whatever the writer kept (never a whole
        serial, never the identity key; refused only as 1)
Python is the reference; the Lua twin must answer alike."""
import json
import os
import shutil
import tempfile
import unittest

from test_ov_usb107 import LUA, W0, C, U, _codes, _norm, _setup, app_py, lua
from test_ov_usb109 import _sysfs

SN_A, SN_B = '3E7E8D3E655C5D74', '4C530001091022115372'
LABELS = '/dev/sda1: UUID="1234-ABCD" LABEL="HSLOGS" TYPE="vfat"\n'
PARTS = 'major minor  #blocks  name\n\n  31        0      65536 mtdblock0\n   8        0   15155200 sda\n   8        1   15154176 sda1\n'


def _unit_steps():
    a = U.ident_make(SN_A, 'SanDisk', 'Ultra Fit', 14800, '1234-ABCD', 'HSLOGS')
    b = U.ident_make(SN_B, 'Kingston', 'DataTraveler', 7400, 'AAAA-0001', 'HSLOGS')
    weak = U.ident_make('', 'Generic', 'Flash Disk', 3800, 'BEEF-0002', '')
    s = [{'op': 'imake', 'a': [' 3E7E 8D3E"\n', 'San<Disk>', 'Ultra  Fit', 14800, '1234-ABCD', 'HS LOGS']}, {'op': 'imake', 'a': [None, None, None, -1, None, None]}]
    s += [{'op': 'isame', 'a': x, 'b': y} for x, y in ((a, a), (a, b), (a, dict(a, uuid='9999-0000')), (a, dict(a, uuid='')), (weak, weak),
                                                      (weak, dict(weak, uuid='BEEF-0003')), (weak, dict(weak, size_mb=3900)), (a, dict(weak, uuid=a['uuid'], size_mb=a['size_mb'], model=a['model'])))]
    s += [{'op': 'ishort', 'x': x} for x in (a, weak, dict(b, seen='2026-11-29'), None)]
    s += [{'op': 'itext', 'x': x} for x in (a, weak, None)]
    s += [{'op': 'sdecide', 'k': k, 'i': i, 'w': w, 'p': p} for k, i, w, p in ((None, a, 1, None), ({'forgot': 1}, a, 1, None), (a, a, 1, None),
                                                                            (a, b, 1, None), (a, b, 0, None), (a, b, 1, SN_B))]
    s += [{'op': 'sclean', 'x': x} for x in ({'v': 1, 'forgot': 1}, dict(a, v=1, seen='2026-11-30'), dict(a, v=2), 'x', None)]
    s += [{'op': 'uuids', 'text': LABELS + '/dev/sdb1: LABEL="X" PARTUUID="77" TYPE="ext4"\n/dev/mtdblock5: UUID="1" TYPE="squashfs"\n'}]
    # ST-6 (critic -110 M-1), from step 29
    two = {'1': 'AAAA-1111', '2': '5678-EF01'}
    kit = U.ident_make(SN_A, 'SanDisk', 'Ultra Fit', 14800, 'AAAA-1111', 'HSKIT', two)
    data = U.ident_make(SN_A, 'SanDisk', 'Ultra Fit', 14800, '5678-EF01', 'HSDATA', two)
    wk = U.ident_make('', 'Generic', 'Flash Disk', 3800, 'AAAA-1111', 'HSKIT', two)
    wd = U.ident_make('', 'Generic', 'Flash Disk', 3800, '5678-EF01', 'HSDATA', two)
    s += [{'op': 'isame', 'a': x, 'b': y} for x, y in (
        (kit, data),                                                          # 29 another partition of the same stick
        (kit, dict(data, parts={'1': '9999-0000', '2': '5678-EF01'})),        # 30 partition 1 formatted again elsewhere
        ({k: v for k, v in data.items() if k != 'parts'}, kit),                                        # 31 an older record (one UUID, HSDATA) - HSKIT picked now
        (wk, wd),                                                             # 32 weak: another partition of the same stick
        (wk, U.ident_make('', 'Generic', 'Flash Disk', 3800, 'BBBB-2222', 'HSKIT', {'1': 'BBBB-2222', '2': 'CCCC-3333'})),  # 33 another weak
        (kit, U.ident_make(SN_B, 'SanDisk', 'Ultra Fit', 14800, 'AAAA-1111', 'HSKIT', two)))]  # 34 another serial
    prep_w = dict(U.ident_make('', 'Generic', 'Flash Disk', 3800, '', ''), disk='sda')
    new_w = U.ident_make('', 'Generic', 'Flash Disk', 3800, 'DDDD-4444', 'HSKIT', {'1': 'DDDD-4444', '2': 'EEEE-5555'})
    s += [{'op': 'pprep', 'p': pp, 'i': ii, 'disk': dd} for pp, ii, dd in (
        (prep_w, new_w, 'sda'), (prep_w, new_w, 'sdb'), (prep_w, dict(new_w, size_mb=3900), 'sda'),       # 35..37
        (dict(U.ident_make(SN_B, '', '', 7400, '', ''), disk='sda'), U.ident_make(SN_B, '', '', 7400, 'X', ''), 'sdb'),  # 38 serial: any disk
        (None, new_w, 'sda'))]                                                                             # 39
    s += [{'op': 'sdecide', 'k': k, 'i': i, 'w': 1, 'p': pr} for k, i, pr in ((wk, new_w, True), (wk, new_w, False))]  # 40, 41
    s += [{'op': 'dparts', 'm': {'/dev/sda1': 'AAAA-1111', '/dev/sda2': '5678-EF01', '/dev/sdb1': 'X', '/dev/sda': 'WHOLE'}, 'disk': 'sda'}]  # 42
    # ST-7 the page block, from step 43
    s += [{'op': 'iview', 'x': x} for x in (U.ident_make(SN_B, 'K', 'DT', 7400, 'AAAA-0001', 'HSLOGS'), U.ident_short(U.ident_make(SN_B, 'K', 'DT', 7400, 'A', 'L')),
                                            {'sn': SN_B, 'vendor': 'K'}, 'x', None)]   # 43..47
    s += [{'op': 'uview', 'x': {'token': 'u100', 'dev': '/dev/sda1', 'new': U.ident_make(SN_B, 'K', 'DT', 7400, 'AAAA-0001', 'HSLOGS'),
                                'was': {'sn': SN_A, 'model': 'Ultra Fit'}, 'refused': U.ident_key(U.ident_make(SN_B, '', '', 1, 'U', '')),
                                'key': 'x|y', 'ident': {'serial': SN_B}}},
          {'op': 'uview', 'x': {'token': 'u1;x', 'dev': '/dev/../x', 'new': {}, 'refused': 1}}]   # 48, 49
    return s


def unit_py(steps):
    out = []
    for s in steps:
        op = s['op']
        if op == 'imake':
            r = U.ident_make(*s['a'])
        elif op == 'isame':
            r = U.ident_same(s['a'], s['b'])
        elif op == 'ishort':
            r = U.ident_short(s['x'])
        elif op == 'itext':
            r = U.ident_text(s['x'])
        elif op == 'sdecide':
            r = U.stick_decide(s['k'], s['i'], s['w'], s['p'])
        elif op == 'sclean':
            r = U.stick_clean(s['x'])
        elif op == 'pprep':
            r = U.prepared_same(s['p'], s['i'], s['disk'])
        elif op == 'dparts':
            r = U.disk_parts(s['m'], s['disk'])
        elif op == 'iview':
            r = U.ident_view(s['x'])
        elif op == 'uview':
            r = U.unk_view(s['x'])
        else:
            r = U.uuids(s['text'])
        out.append(r)
    return out


class St1Unit(unittest.TestCase):
    def test_py(self):
        r = unit_py(_unit_steps())
        self.assertEqual(r[0], {'serial': '3E7E 8D3E', 'vendor': 'San Disk', 'model': 'Ultra Fit', 'size_mb': 14800, 'uuid': '1234-ABCD',
                                'label': 'HS LOGS', 'weak': 0})
        self.assertEqual(r[1], {'serial': '', 'vendor': '', 'model': '', 'size_mb': 0, 'uuid': '', 'label': '', 'weak': 1})
        self.assertEqual(r[2:10], [True, False, False, True, True, False, False, True])  # another UUID = formatted again; weak = uuid+size+model
        self.assertEqual(r[10]['sn'], '5D74')
        self.assertNotIn('serial', r[10])  # never the whole serial on the page
        self.assertEqual(r[11]['sn'], '')
        self.assertEqual(r[12]['seen'], '2026-11-29')
        self.assertIsNone(r[13])
        self.assertEqual(r[14:17], ['SanDisk/Ultra_Fit/14800MB/HSLOGS/..5D74', 'Generic/Flash_Disk/3800MB/-/weak', None])
        self.assertEqual(r[17:23], ['adopt', 'adopt-said', 'same', 'unknown', 'adopt', 'adopt'])
        self.assertEqual(r[23], {'forgot': 1})
        self.assertEqual(r[24]['seen'], '2026-11-30')
        self.assertEqual(r[25:28], [None, None, None])
        self.assertEqual(r[28], {'/dev/sda1': '1234-ABCD'})  # PARTUUID is no UUID; only USB partitions
        # ST-6 critic -110 M-1
        self.assertEqual(r[29:35], [True, False, True, True, False, False])
        self.assertEqual(r[35:40], [True, False, False, True, False])
        self.assertEqual(r[40:42], ['adopt', 'unknown'])
        self.assertEqual(r[42], {'1': 'AAAA-1111', '2': '5678-EF01'})
        # ST-7 the page never gets a whole serial
        self.assertEqual(r[43]['sn'], '5372')
        self.assertEqual(r[44]['sn'], '5372')
        self.assertEqual(r[45]['sn'], '5372')
        self.assertEqual(r[46:48], [None, None])
        self.assertEqual(r[48]['new']['sn'], '5372')
        self.assertEqual(r[48]['was']['sn'], '5D74')
        self.assertEqual(sorted(r[48]), ['dev', 'new', 'token', 'was'])  # never the key, the identity or a refused key
        for x in r[43:49]:
            self.assertNotIn(SN_B, json.dumps(x))
            self.assertNotIn(SN_A, json.dumps(x))
        self.assertEqual(r[49], {'refused': 1, 'new': {'vendor': '', 'model': '', 'size_mb': 0, 'label': '', 'sn': '', 'weak': 1}})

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


class St2App(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def cases(self, tag):
        out = {}

        def env(name, known=None, serial=SN_A, labels=LABELS, **k):
            base = os.path.join(self.d, tag, name)
            e = _setup(base)
            with open(e['parts'], 'w') as f:
                f.write(PARTS)
            sf = _sysfs(base, 'on')
            ser = os.path.join(os.path.dirname(os.path.dirname(sf['control'])), 'serial')  # the USB device's serial (sysfs)
            if serial is None:
                os.remove(ser)
            else:
                with open(ser, 'w') as f:
                    f.write(serial + '\n')
            if known is not None:
                with open(os.path.join(e['conf'], U.STICK_FILE), 'w') as f:
                    json.dump(known, f)
            with open(e['mounts']) as f:
                full = f.read()
            return dict(e, sysdir=sf['sysdir'], now=100.0, wall=W0, free=900, labels=labels, **k), ser, full
        known_a = dict(U.ident_make(SN_A, '', '', 14800, '1234-ABCD', 'HSLOGS'), v=1, seen='2026-11-29')
        bare = 'ubi0_1 /overlay ubifs rw 0 0\n'
        # ST-2 first stick adopted silently; pulled out and in again
        c, ser, full = env('first')
        c['steps'] = [{'op': 'tick'}, {'op': 'stickfile'}, {'op': 'mounts', 'text': bare, 'now': 130.0}, {'op': 'tick'},
                      {'op': 'mounts', 'text': full, 'now': 160.0}, {'op': 'tick'}]
        out['first'] = c
        # ST-3 another serial; formatted again; weak
        c, ser, full = env('other', known=known_a, serial=SN_B)
        c['steps'] = [{'op': 'tick'}, {'op': 'why'}, {'op': 'view'}, {'op': 'exists', 'path': c['base']}, {'op': 'tick', 'now': 500.0},
                      {'op': 'stickfile'}]
        out['other'] = c
        c, ser, full = env('reformat', known=known_a, labels=LABELS.replace('1234-ABCD', '5555-EEEE'))
        c['steps'] = [{'op': 'tick'}, {'op': 'why'}]
        out['reformat'] = c
        weak_k = dict(U.ident_make('', '', '', 14800, '1234-ABCD', 'HSLOGS'), v=1)
        c, ser, full = env('weak_same', known=weak_k, serial=None)
        c['steps'] = [{'op': 'tick'}]
        out['weak_same'] = c
        c, ser, full = env('weak_other', known=weak_k, serial=None, labels=LABELS.replace('1234-ABCD', '5555-EEEE'))
        c['steps'] = [{'op': 'tick'}, {'op': 'why'}]
        out['weak_other'] = c
        # ST-4 accept / refuse / bad tokens
        c, ser, full = env('accept', known=known_a, serial=SN_B)
        c['steps'] = [{'op': 'tick'}, {'op': 'stick', 'do': 'accept', 'token': 'u1'}, {'op': 'stick', 'do': 'accept', 'token': '@'},
                      {'op': 'tick', 'now': 101.0}, {'op': 'stickfile'}, {'op': 'stick', 'do': 'refuse', 'token': '@'}]
        out['accept'] = c
        c, ser, full = env('refuse', known=known_a, serial=SN_B)
        c['steps'] = [{'op': 'tick'}, {'op': 'stick', 'do': 'refuse', 'token': '@'}, {'op': 'tick', 'now': 101.0}, {'op': 'why'},
                      {'op': 'tick', 'now': 500.0}, {'op': 'mounts', 'text': bare, 'now': 530.0}, {'op': 'tick'},
                      {'op': 'mounts', 'text': full, 'now': 560.0}, {'op': 'tick'}, {'op': 'why'}]
        out['refuse'] = c
        # ST-5 forget; the warning off
        c, ser, full = env('forget', known=known_a)
        c['steps'] = [{'op': 'tick'}, {'op': 'stick', 'do': 'forget'}, {'op': 'stickfile'}, {'op': 'mounts', 'text': bare, 'now': 130.0},
                      {'op': 'tick'}, {'op': 'syswrite', 'path': ser, 'text': SN_B + '\n'}, {'op': 'mounts', 'text': full, 'now': 160.0},
                      {'op': 'tick'}, {'op': 'stickfile'}]
        out['forget'] = c
        c, ser, full = env('warnoff', known=known_a, serial=SN_B)
        c['steps'] = [{'op': 'dset', 'key': 'usb_warn_new', 'value': 0}, {'op': 'tick'}, {'op': 'stickfile'}]
        out['warnoff'] = c
        # ST-6 (critic -110 M-1): the record named HSDATA (an older record, one UUID); HSDATA is not mounted now - HSKIT of the same disk
        two_labels = ('/dev/sda1: UUID="1234-ABCD" LABEL="HSLOGS" TYPE="exfat"\n'
                      '/dev/sda2: UUID="5678-EF01" LABEL="HSDATA" TYPE="ext4"\n')
        known_d = dict(U.ident_make(SN_A, '', '', 14800, '5678-EF01', 'HSDATA'), v=1, seen='2026-11-29')
        c, ser, full = env('otherpart', known=known_d, labels=two_labels)
        c['steps'] = [{'op': 'tick'}, {'op': 'stickfile'}]
        out['otherpart'] = c
        c, ser, full = env('reformat2', known=dict(known_d, parts={'1': '0000-0000', '2': '5678-EF01'}), labels=two_labels)
        c['steps'] = [{'op': 'tick'}, {'op': 'why'}]
        out['reformat2'] = c
        # the weak stick right after «Подготовить флешку» (every UUID new): adopted; without the mark it would be unknown
        c, ser, full = env('prepweak', known=weak_k, serial=None, labels=LABELS.replace('1234-ABCD', '5555-EEEE'))
        c['steps'] = [{'op': 'prepmark', 'serial': '', 'vendor': '', 'model': '', 'size': 14800, 'disk': 'sda'}, {'op': 'tick'}, {'op': 'stickfile'}]
        out['prepweak'] = c
        c, ser, full = env('prepother', known=weak_k, serial=None, labels=LABELS.replace('1234-ABCD', '5555-EEEE'))
        c['steps'] = [{'op': 'prepmark', 'serial': '', 'vendor': '', 'model': '', 'size': 7400, 'disk': 'sda'}, {'op': 'tick'}, {'op': 'why'}]
        out['prepother'] = c
        return out

    def check(self, r):
        a = {k: [[] if x == {} else x for x in v['answers']] for k, v in r.items()}  # Lua: an empty list is {}
        cs = {k: [c for c in _codes(v['lines']) if c >= 'VPN-OWN-396' or c in (C('OWN-USB-UNKNOWN'), C('OWN-USB-STICK-SAVED'),
                                                                            C('OWN-USB-STICK-REFUSED'))] for k, v in r.items()}
        UN, SV, RF, USED = C('OWN-USB-UNKNOWN'), C('OWN-USB-STICK-SAVED'), C('OWN-USB-STICK-REFUSED'), C('OWN-USB-USED')
        # ST-2
        f = a['first']
        self.assertEqual(f[0], 'usb')
        self.assertEqual(f[1]['serial'], SN_A)
        self.assertEqual((f[1]['uuid'], f[1]['label'], f[1]['size_mb'], f[1]['weak']), ('1234-ABCD', 'HSLOGS', 14800, 0))
        self.assertEqual(f[5], 'usb')
        self.assertNotIn(UN, cs['first'])
        self.assertNotIn(SV, cs['first'])  # silent
        # ST-3
        o = a['other']
        self.assertEqual(o[0], 'internal')
        self.assertEqual(o[1], 'unknown')
        unk = o[2]['unk']
        self.assertEqual(unk['new']['sn'], '5372')
        self.assertEqual(unk['was']['sn'], '5D74')
        self.assertEqual(unk['was']['seen'], '2026-11-29')
        self.assertNotIn(SN_B, json.dumps(o[2]))  # never the whole serial on the page
        self.assertFalse(o[3])  # nothing written to it (no folder)
        self.assertEqual(o[4], 'internal')
        self.assertEqual(o[5]['serial'], SN_A)  # the known stick stays
        self.assertEqual(cs['other'], [UN])  # once
        ln = _line(r['other']['lines'], UN)
        self.assertIn('new=-/-/14800MB/HSLOGS/..5372', ln)
        self.assertIn('was=-/-/14800MB/HSLOGS/..5D74', ln)
        self.assertNotIn(SN_B, '\n'.join(r['other']['lines']))
        self.assertEqual(a['reformat'][:2], ['internal', 'unknown'])
        self.assertEqual(a['weak_same'][0], 'usb')
        self.assertEqual(a['weak_other'][:2], ['internal', 'unknown'])
        self.assertIn('weak=1', _line(r['weak_other']['lines'], UN))
        # ST-4
        c = a['accept']
        self.assertEqual(c[0], 'internal')
        self.assertEqual(c[1], RF)  # a stale token
        self.assertEqual(c[2], SV)
        self.assertEqual(c[3], 'usb')  # taken at once
        self.assertEqual(c[4]['serial'], SN_B)
        self.assertEqual(c[5], RF)  # nothing waits any more
        self.assertIn('why=key', _line(r['accept']['lines'], RF, 0))
        self.assertIn('why=none', _line(r['accept']['lines'], RF, 1))
        self.assertIn('do=accept', _line(r['accept']['lines'], SV))
        self.assertEqual([x for x in cs['accept'] if x != RF], [UN, SV, USED])
        f = a['refuse']
        self.assertEqual(f[1], SV)
        self.assertEqual(f[2:5], ['internal', 'refused', 'internal'])  # refused until removed
        self.assertEqual(f[8], 'internal')
        self.assertEqual(f[9], 'unknown')  # plugged in again: asked again
        self.assertEqual([x for x in cs['refuse'] if x in (UN, SV)], [UN, SV, UN])  # pulled out: 400 (not mounted) between
        self.assertIn('do=refuse', _line(r['refuse']['lines'], SV))
        # ST-5
        g = a['forget']
        self.assertEqual(g[0], 'usb')
        self.assertEqual(g[1], SV)
        self.assertEqual(g[2], {'forgot': 1})
        self.assertEqual(g[7], 'usb')  # the next stick adopted
        self.assertEqual(g[8]['serial'], SN_B)
        self.assertEqual([x for x in cs['forget'] if x in (UN, SV)], [SV, SV])  # forget, then adopt (said once)
        self.assertIn('do=adopt', _line(r['forget']['lines'], SV, 1))
        w = a['warnoff']
        self.assertEqual(w[1], 'usb')
        self.assertEqual(w[2]['serial'], SN_B)
        self.assertNotIn(UN, cs['warnoff'])
        # ST-6
        o = a['otherpart']
        self.assertEqual(o[0], 'usb')  # another partition of the same stick: no 413
        self.assertNotIn(UN, cs['otherpart'])
        self.assertEqual(o[1]['parts'], {'1': '1234-ABCD', '2': '5678-EF01'})  # the older record learnt every partition
        self.assertEqual(o[1]['uuid'], '5678-EF01')  # the rest of the record is kept
        self.assertEqual(a['reformat2'][:2], ['internal', 'unknown'])  # partition 1 formatted again elsewhere
        p = a['prepweak']
        self.assertEqual(p[1], 'usb')
        self.assertEqual((p[2]['uuid'], p[2]['weak']), ('5555-EEEE', 1))
        self.assertNotIn(UN, cs['prepweak'])
        self.assertEqual(a['prepother'][1:3], ['internal', 'unknown'])  # another size than the prepared disk: asked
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


if __name__ == '__main__':
    unittest.main()
