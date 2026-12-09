# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 glog (owner 30.11 ~16:20: «все состояния всех серверов постоянно ... на флешку и на флеш-память внутреннюю
одновременно ... время до миллисекунд ... как база данных, но без СУБД ... защита от разрушений»): the state journal (ov_glog) and its
writers (the RAM journal of every process, the flash writer process glog-writer, the stick copier inside usb-writer, the reader glog-at).
Design + stand measurements: private/fix-a1270/GLOG-DESIGN.ru.md.
  GL-1  CRC32 (IEEE, zlib) of both twins: the check value of '123456789' = cbf43926, Unicode, empty, random texts; the Lua twin's
        arithmetic CRC (no bit library) = its nixio.bit one
  GL-2  the record line: identical bytes from both twins (every type, a newline in the payload, a cut over-long payload, big ms values
        above 2^31 - the router's int32 %d); parse refuses any changed character, a wrong length, a wrong CRC
  GL-3  a POWER CUT at EVERY byte of a segment: the reader keeps every whole record before the cut, the unfinished tail is counted as
        torn, never a damaged record taken (both twins); a damaged line in the middle is skipped and the reading goes on
  GL-4  the canonical JSON and the snapshot (every channel, tunnel, the last probe answered, the walk memory) identical in both twins;
        a change is written at once, the probe quality only in the keyframes (KEYFRAME s)
  GL-5  the flash wear budget: BURST commits at once, then RATE per s; the saver (one commit per SAVER_GAP s) above SAVER_BYTES an hour,
        nothing above HARD_BYTES until the hour ends; the once-a-second mode; both twins step by step alike
  GL-6  segments: names, the next one, the trim by the size cap (the newest always kept); both twins
  GL-7  the reader: copies merged without repeats, the boots ordered, the state at a time T = the last snapshot + the events after it;
        both twins; the PC reader (python ov_glog.py read) on folders
  GL-8  the App, both twins: every said line is an E record in the RAM journal; the RAM journal rotates (RAM_SEG) and stays within
        RAM_MAX; many processes (Python AND Lua) appending at the same time - every record whole, none lost
  GL-9  the flash writer, both twins: the RAM records copied to <conf>/glog once (a restarted writer goes on without repeats, in a NEW
        segment); a torn tail of the last flash segment -> VPN-OWN-531 + a new segment; glog_flash 0 -> nothing on the flash; the status
  GL-10 the stick copier, both twins: the records on <stick>/HomenSAI/<host>/glog; a stick taken again -> a new segment; the reader merges
        RAM + flash + stick without repeats
  GL-11 a REAL process killed (SIGKILL) while it writes the journal and the flash copy: every flash record readable, a new writer goes on
  GL-12 the wiring: say() appends after events.log, the daemon loop runs glog_tick, core_publish writes the snapshot, usb-writer copies
        in USB_POLL slices, the codes 530-535 in both tables; the settings and their bounds
Python is the reference; the Lua twin must answer alike."""
import json
import os
import random
import re
import shutil
import signal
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
import ov_glog as G  # noqa: E402
import ov_main  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')
BOOT = '0b1f2c3d-4e5f-6a7b-8c9d-0e1f2a3b4c5d'
W0 = 1796051653000  # ms (above 2^31: the router's int32 %d would raise)


def lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_glog111.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', timeout=600, env=dict(os.environ, OV_MAIN_LIB='1'))
    if r.returncode != 0:
        raise AssertionError('lua failed: %s %s' % (r.stdout[-2000:], r.stderr[-3000:]))
    return json.loads(r.stdout)


def norm(x):
    """the twins' JSON alike: an empty list / object = {} (lua-cjson cannot tell them), a null value = no key"""
    if isinstance(x, dict):
        return {k: norm(v) for k, v in x.items() if v is not None}
    if isinstance(x, list):
        return [norm(v) for v in x] if x else {}
    if isinstance(x, float) and x == int(x):
        return int(x)
    return x


CORE = {'mode': 'on', 'synced': True, 'channels': [{'id': 'pair', 'role': 'pair', 'carrier': 'wg1', 'server': 'de1'},
                                                     {'id': 'l1', 'role': 'lane', 'carrier': 'ov1', 'server': None}],
        'tunnels': [{'id': 'wg1', 'server': 'de1', 'dev': 'hs-wg1'}, {'id': 'ov1', 'server': 'h7', 'dev': 'hs-ov1'}],
        'trans': ['l1'], 'q': {'wg1': {'rtt': 41, 'loss': 0}, 'ov1': {'loss': 100}}}
CTL = {'wan': 'up', 'bridge': {'from': 'l1', 'since': 100.25}, 'stats': {'wg1': {'ring': '1101', 'rtt': 40.6}, 'ov1': {'ring': '110'}},
       'failed_at': {'ep1': {'h3': 120.5, 'h4': 133.125}}, 'walk_ep': {'l1': 118.0}, 'blocked': {'h3': 900.0}, 'strikes': {'h4': [2, 133.125]}}
HOSTS = {'ov1': {'soft': {'h3': 120.5}, 'held': {}}}


def unit_py(steps):
    out, b = [], None
    for s in steps:
        op = s['op']
        if op == 'record':
            r = G.record(s['mono'], s['wall'], s['boot'], s['pid'], s['n'], s['t'], s['p'])
        elif op == 'parse':
            r = G.parse(s['line'])
        elif op == 'scan':
            x = G.scan(s['text'])
            r = {'recs': x['recs'], 'bad': x['bad'], 'torn': x['torn'], 'end': x['end']}
        elif op == 'scans':
            r = []
            for t in s['texts']:
                x = G.scan(t)
                r.append([len(x['recs']), x['bad'], x['torn'], x['end']])
        elif op == 'parses':
            r = [G.parse(t) is not None for t in s['lines']]
        elif op == 'complete':
            r = G.complete(s['text'])
        elif op == 'segs':
            r = [G.seg_name(s['i']), G.seg_ok(s['name']), G.seg_num(s['name']), G.next_seg(s.get('names') or []),
                 G.trim(s.get('segs') or [], s['cap'], s.get('keep', True))]
        elif op == 'enc':
            r = G.enc(s['x'])
        elif op == 'state':
            st = G.state(s.get('core'), s.get('ctl'), s.get('hosts'), s.get('q', False))
            r = [G.enc(st), G.state_key(st)]
        elif op == 'due':
            r = G.state_due(s.get('last_key'), s.get('last_t'), s['key'], s['now'])
        elif op == 'bucket':
            b = G.bucket(s['now'])
            r = True
        elif op == 'plan':
            r = [G.flash_plan(b, s['now'], s['pend'], s.get('mode', 1), s.get('last'))]
            if s.get('spend'):
                G.flash_spent(b, s['spend'])
            r += [G.saver(b), round(b['tok'] * 1000) / 1000, b['hb']]
        elif op == 'merge':
            r = [G.enc(x) for x in G.merge(s['lists'])]
        elif op == 'at':
            a = G.at(G.merge(s['lists']), s['t'])
            r = {'state': G.enc(a['state']) if a['state'] is not None else None, 's_wall': a['s_wall'], 'events': a['events'], 'boot': a['boot']}
        elif op == 'setting':
            v = s.get('v')
            r = [G.setting(v, G.FLASH_MB), G.setting(v, G.USB_MB), G.flash_mode(v), G.on(v)]
        elif op == 'ends':
            r = [G.first_wall(s['text']), G.last_wall(s['text'])]
        elif op == 'ageold':
            r = G.age_old(s.get('last'), s['now'], s['keep'])
        elif op == 'agetrim':
            r = G.age_trim(s['lasts'], s['now'], s['keep'])
        elif op == 'rsetting':
            v = s.get('v')
            r = [G.setting(v, G.FLASH_HOURS), G.setting(v, G.NOSTICK_HOURS), G.setting(v, G.USB_DAYS)]
        out.append(r)
    return out


@unittest.skipIf(LUA is None, 'lua5.1 not installed')
class GlogTwins(unittest.TestCase):
    def twin(self, steps):
        py = unit_py(steps)
        lu = lua({'op': 'unit', 'steps': steps})
        self.assertEqual(norm(py), norm(lu))
        return py

    def test_gl1_crc(self):
        rnd = random.Random(111)
        strs = ['123456789', '', 'a', 'Журнал состояний «золотое правило» ✓', '#0041 1234 1796051653123 0b1f2c3d 0.7 E x']
        strs += [''.join(chr(rnd.randrange(32, 127)) for _ in range(rnd.randrange(1, 300))) for _ in range(40)]
        lu = lua({'op': 'crc', 'strs': strs})
        for s, (a, b) in zip(strs, lu):
            self.assertEqual(a, G.hex32(G.crc32(s)), s)
            self.assertEqual(b, a, 'the arithmetic CRC = the bit one')
        self.assertEqual(G.hex32(G.crc32('123456789')), 'cbf43926')

    def test_gl2_records(self):
        steps = [{'op': 'record', 'mono': 1234, 'wall': W0 + 123, 'boot': BOOT, 'pid': 4242, 'n': 7, 't': 'E',
                  'p': 'VPN-OWN-012 tunnel=v1 server=h2'},
                 {'op': 'record', 'mono': 3 * 86400000, 'wall': W0 * 2, 'boot': BOOT, 'pid': 99999, 'n': 3000000000, 't': 'S',
                  'p': G.enc(G.state(CORE, CTL, HOSTS, True))},
                 {'op': 'record', 'mono': 0, 'wall': 0, 'boot': '', 'pid': 1, 'n': 1, 't': 'B', 'p': 'line one\nline two\r'},
                 {'op': 'record', 'mono': 5, 'wall': 6, 'boot': 'XYZ', 'pid': 1, 'n': 2, 't': 'N', 'p': ''},
                 {'op': 'record', 'mono': 5, 'wall': 6, 'boot': BOOT, 'pid': 1, 'n': 2, 't': 'E', 'p': 'я' * 7000}]
        py = self.twin(steps)
        self.assertTrue(all(x.endswith('\n') and x.count('\n') == 1 for x in py))
        self.assertLessEqual(len(py[4].encode('utf-8')), G.MAX_BODY + 15)
        self.assertEqual(py[1].split(' ')[2], str(W0 * 2))  # above 2^31: never through %d on the router
        lines = list(py)
        bad = []
        for k in range(1, len(py[0]) - 1):  # every character of a record changed -> refused
            ch = py[0][k]
            bad.append(py[0][:k] + ('0' if ch != '0' else '1') + py[0][k + 1:])
        bad += [py[0][:-3] + '\n', '#0040' + py[0][5:], py[0].replace(' E ', ' X ')]
        steps2 = [{'op': 'parse', 'line': x} for x in lines] + [{'op': 'parses', 'lines': bad}]
        out = self.twin(steps2)
        self.assertEqual(out[0]['p'], 'VPN-OWN-012 tunnel=v1 server=h2')
        self.assertEqual(out[0]['wall'], W0 + 123)
        self.assertEqual(out[2]['p'], 'line one line two ')
        self.assertEqual(out[3]['boot'], '0')
        self.assertFalse(any(out[-1]), 'a changed record is never taken')

    def test_gl3_power_cut_every_byte(self):
        recs = [G.record(1000 + i, W0 + i, BOOT, 77, i + 1, 'E', 'VPN-OWN-0%02d k=%d' % (i, i)) for i in range(3)]
        text = ''.join(recs)
        cuts = [text[:k] for k in range(len(text) + 1)]
        out = self.twin([{'op': 'scans', 'texts': cuts}])[0]
        ends = [sum(len(r) for r in recs[:i + 1]) for i in range(3)]
        for k, (n, bad, torn, end) in enumerate(out):
            whole = len([e for e in ends if e <= k])
            self.assertEqual((n, bad, torn), (whole, 0, k - (ends[whole - 1] if whole else 0)), k)
        mid = recs[0] + recs[1][:20] + '\n' + recs[2] + recs[0][:9]  # a damaged line inside + a torn tail
        x = self.twin([{'op': 'scan', 'text': mid}, {'op': 'complete', 'text': mid}])
        self.assertEqual((len(x[0]['recs']), x[0]['bad'], x[0]['torn']), (2, 1, 9))
        self.assertEqual(x[1], len(mid) - 9)

    def test_gl4_enc_state(self):
        vals = [None, True, False, 0, -0.0, 1, -5, 2 ** 40, 1.5, 0.1, 100.25, 12345.6789, 1e-7, 'x"\\\n\t', 'Свой VPN «пара»', [], {},
                [1, [2, {}], {'b': 1, 'a': None}], {'z': [1, 2], 'a': {'y': 'w', 'x': 0.0001}}]
        steps = [{'op': 'enc', 'x': v} for v in vals]
        out = self.twin(steps)
        self.assertEqual(out[4], '0')
        self.assertEqual(out[11], '12345.679')
        self.assertEqual(out[15], '{}')
        self.assertEqual(out[17], '[1,[2,{}],{"b":1}]')
        st = self.twin([{'op': 'state', 'core': CORE, 'ctl': CTL, 'hosts': HOSTS, 'q': False},
                        {'op': 'state', 'core': CORE, 'ctl': CTL, 'hosts': HOSTS, 'q': True},
                        {'op': 'state', 'core': {}, 'ctl': None, 'hosts': None}])
        s0 = json.loads(st[0][0])
        self.assertEqual(s0['tu'], [['wg1', 'de1', 'hs-wg1', 1], ['ov1', 'h7', 'hs-ov1', 0]])  # the last probe of each tunnel
        self.assertEqual(s0['ch'][1], ['l1', 'lane', 'ov1', ''])
        self.assertEqual(s0['br'], 'l1')
        self.assertIn('failed_at', s0['w'])
        self.assertEqual(s0['h'], {'ov1': {'soft': {'h3': 120.5}}})
        self.assertNotIn('q', s0)
        self.assertEqual(json.loads(st[1][0])['q'], {'ov1': [-1, 100], 'wg1': [41, 0]})
        self.assertEqual(st[0][1], st[1][1], 'the probe quality is no state change')
        self.assertEqual(json.loads(st[2][0]), {'v': 1, 'sync': 0})
        k = st[0][1]
        due = self.twin([{'op': 'due', 'key': k, 'now': 10}, {'op': 'due', 'last_key': k, 'last_t': 10, 'key': k, 'now': 11},
                         {'op': 'due', 'last_key': k, 'last_t': 10, 'key': k + 'x', 'now': 11},
                         {'op': 'due', 'last_key': k, 'last_t': 10, 'key': k, 'now': 10 + G.KEYFRAME},
                         {'op': 'due', 'last_key': k, 'last_t': 10, 'key': k, 'now': 5}])
        self.assertEqual(due, ['change', None, 'change', 'key', 'key'])

    def test_gl5_budget(self):
        steps = [{'op': 'bucket', 'now': 0}]
        for i in range(32):  # a burst of records in one second: BURST commits at once, then they wait for a token
            steps.append({'op': 'plan', 'now': i * 0.01, 'pend': 200, 'spend': 0})
            steps[-1]['spend'] = 200 if i < G.BURST else 0
        steps += [{'op': 'plan', 'now': 1.5, 'pend': 200, 'spend': 200}, {'op': 'plan', 'now': 1.6, 'pend': 200},
                  {'op': 'plan', 'now': 1.7, 'pend': 0}]
        steps += [{'op': 'plan', 'now': 100, 'pend': G.SAVER_BYTES, 'spend': G.SAVER_BYTES},
                  {'op': 'plan', 'now': 101, 'pend': 300, 'last': 100}, {'op': 'plan', 'now': 110, 'pend': 300, 'last': 100, 'spend': 300},
                  {'op': 'plan', 'now': 200, 'pend': G.HARD_BYTES}, {'op': 'plan', 'now': 3700, 'pend': 300, 'spend': 300},
                  {'op': 'plan', 'now': 3700.5, 'pend': 300, 'mode': 2, 'last': 3700},
                  {'op': 'plan', 'now': 3701, 'pend': 300, 'mode': 2, 'last': 3700}]
        out = self.twin(steps)[1:]
        self.assertEqual([x[0] for x in out[:G.BURST]], ['commit'] * G.BURST)
        self.assertEqual([x[0] for x in out[G.BURST:G.BURST + 2]], ['wait', 'wait'])
        self.assertEqual(out[32][0], 'commit')  # a token came back
        self.assertEqual(out[33][0], 'wait')  # 1 per second
        self.assertIsNone(out[34][0])
        self.assertEqual(out[35][0], 'commit')
        self.assertEqual(out[35][1], 'saver')  # this hour holds more than SAVER_BYTES now
        self.assertEqual((out[36][0], out[37][0]), ('wait', 'commit'))  # the saver: one commit per SAVER_GAP s
        self.assertEqual(out[37][1], 'saver')
        self.assertEqual(out[38][0], 'drop')  # this hour's cap
        self.assertEqual((out[39][0], out[39][1]), ('commit', None))  # a new hour
        self.assertEqual((out[40][0], out[41][0]), ('wait', 'commit'))  # once a second

    def test_gl6_segments(self):
        segs = [['g00000003.glog', 100], ['g00000001.glog', 100], ['g00000002.glog', 100], ['x.glog', 5], ['g00000004.glog', 300]]
        out = self.twin([{'op': 'segs', 'i': 7, 'name': 'g00000012.glog', 'names': ['g00000003.glog', 'zz', 'g00000011.glog'],
                          'segs': segs, 'cap': 450},
                         {'op': 'segs', 'i': 100000001, 'name': 'g1.glog', 'segs': segs, 'cap': 0},
                         {'op': 'segs', 'i': 1, 'name': 'g00000001.glog/', 'segs': segs, 'cap': 0, 'keep': False},
                         {'op': 'setting', 'v': 64}, {'op': 'setting', 'v': 65}, {'op': 'setting', 'v': 2}, {'op': 'setting', 'v': 0},
                         {'op': 'setting', 'v': 16.5}, {'op': 'setting', 'v': True}])
        self.assertEqual(out[0], ['g00000007.glog', True, 12, 'g00000012.glog', ['g00000001.glog', 'g00000002.glog']])
        self.assertEqual(out[1][:4], ['g00000001.glog', False, None, 'g00000001.glog'])
        self.assertEqual(out[1][4], ['g00000001.glog', 'g00000002.glog', 'g00000003.glog'])  # the newest always stays
        self.assertEqual(len(out[2][4]), 4)
        self.assertEqual(out[3], [64, 64, 1, 1])
        self.assertEqual(out[4], [16, 65, 1, 1])
        self.assertEqual(out[6], [16, 1024, 0, 0])

    def test_gl13_retention_pure(self):
        """owner 30.11 ~18:00: whole segments whose LAST record is older than the window go, from the oldest, never the newest one;
        an unknown time stops the walk; the settings' bounds. Both twins alike."""
        recs = [G.record(1, W0 + i * 1000, BOOT, 1, i + 1, 'E', 'VPN-OWN-012 i=%d' % i) for i in range(4)]
        text = ''.join(recs)
        H = 3600000
        lasts = [['g00000003.glog', W0 - 1 * H], ['g00000001.glog', W0 - 5 * H], ['g00000002.glog', W0 - 3 * H],
                 ['g00000004.glog', W0 - 9 * H]]
        out = self.twin([{'op': 'ends', 'text': text}, {'op': 'ends', 'text': text[-40:] + text[:30]},
                         {'op': 'ends', 'text': recs[0][:20] + '\n' + recs[1] + recs[2][:9]},
                         {'op': 'ageold', 'last': W0 - 2 * H - 1, 'now': W0, 'keep': 2 * H}, {'op': 'ageold', 'last': W0 - 2 * H, 'now': W0, 'keep': 2 * H},
                         {'op': 'ageold', 'now': W0, 'keep': 1}, {'op': 'ageold', 'last': W0 + H, 'now': W0, 'keep': 1},
                         {'op': 'agetrim', 'lasts': lasts, 'now': W0, 'keep': 2 * H},
                         {'op': 'agetrim', 'lasts': [['g00000001.glog', W0 - 5 * H], ['g00000002.glog', None], ['g00000003.glog', W0 - 5 * H]],
                          'now': W0, 'keep': 2 * H},
                         {'op': 'agetrim', 'lasts': [['g00000001.glog', W0 - 5 * H]], 'now': W0, 'keep': 1},
                         {'op': 'rsetting', 'v': 2}, {'op': 'rsetting', 'v': 1}, {'op': 'rsetting', 'v': 90}, {'op': 'rsetting', 'v': 49},
                         {'op': 'rsetting', 'v': 'x'}])
        self.assertEqual(out[0], [W0, W0 + 3000])
        self.assertEqual(out[1], [None, None])  # no whole line at the start / the end
        self.assertEqual(out[2], [None, W0 + 1000])  # a damaged first line; the torn tail is skipped
        self.assertEqual(out[3:7], [True, False, False, False])
        self.assertEqual(out[7], ['g00000001.glog', 'g00000002.glog'])  # the newest (00000004) never goes, even when old
        self.assertEqual(out[8], ['g00000001.glog'])
        self.assertEqual(out[9], [])
        self.assertEqual(out[10:], [[2, 2, 2], [1, 24, 1], [2, 24, 90], [2, 49, 49], [2, 24, 10]])  # a12-111 stick week: the default 10 days

    def test_gl7_reader(self):
        def rec(boot, mono, wall, n, t, p):
            return G.parse(G.record(mono, wall, boot, 10, n, t, p))
        b1, b2 = 'aaaa0001', 'bbbb0002'
        s1 = G.enc(dict(G.state(CORE, CTL, HOSTS), sync=1))
        s2 = G.enc(dict(G.state(dict(CORE, mode='off'), CTL, HOSTS), sync=1))
        boot1 = [rec(b1, 1000, W0, 1, 'B', '{}'), rec(b1, 2000, W0 + 1000, 2, 'S', s1), rec(b1, 2500, W0 + 1500, 3, 'E', 'VPN-OWN-012 a=1'),
                 rec(b1, 3000, W0 + 2000, 4, 'E', 'VPN-OWN-040 a=2'), rec(b1, 9000, W0 + 8000, 5, 'S', s2)]
        boot2 = [rec(b2, 500, 0, 1, 'B', '{}'), rec(b2, 800, 0, 2, 'E', 'VPN-OWN-001 early=1'), rec(b2, 4000, W0 + 60000, 3, 'S', s1)]
        lists = [boot2 + boot1[:3], boot1, boot1[2:] + boot2[1:]]  # copies: overlapping, out of order
        out = self.twin([{'op': 'merge', 'lists': lists},
                         {'op': 'at', 'lists': lists, 't': W0 + 1600}, {'op': 'at', 'lists': lists, 't': W0 + 8000},
                         {'op': 'at', 'lists': lists, 't': W0 + 57000}, {'op': 'at', 'lists': lists, 't': W0 - 5}])
        merged = [json.loads(x) for x in out[0]]
        self.assertEqual(len(merged), 8)
        self.assertEqual([(m['boot'], m['n']) for m in merged], [(b1, 1), (b1, 2), (b1, 3), (b1, 4), (b1, 5), (b2, 1), (b2, 2), (b2, 3)])
        self.assertEqual(json.loads(out[1]['state'])['mode'], 'on')
        self.assertEqual(out[1]['events'], [[W0 + 1500, 'VPN-OWN-012 a=1']])
        self.assertEqual(json.loads(out[2]['state'])['mode'], 'off')
        self.assertEqual(out[3]['boot'], b2)  # boot 2 before its snapshot: its time comes from the synchronised offset of its snapshot
        self.assertIsNone(out[3]['state'])
        self.assertIsNone(out[4]['state'])

    def test_gl7_pc_reader(self):
        d = tempfile.mkdtemp()
        try:
            a, b = os.path.join(d, 'flash'), os.path.join(d, 'stick')
            os.makedirs(a)
            os.makedirs(b)
            lines = [G.record(1000 + i, W0 + i * 1000, BOOT, 5, i + 1, 'S' if i == 0 else 'E',
                              G.enc(dict(G.state(CORE, CTL, HOSTS), sync=1)) if i == 0 else 'VPN-OWN-012 i=%d' % i) for i in range(6)]
            with open(os.path.join(a, 'g00000001.glog'), 'w') as f:
                f.write(''.join(lines[:4]) + lines[4][:11])  # torn
            with open(os.path.join(b, 'g00000001.glog'), 'w') as f:
                f.write(''.join(lines[2:]))
            r = subprocess.run([sys.executable, '-B', str(LIBPY / 'ov_glog.py'), 'read', a, b, '--at', '2026-11-30T16:20:56.000Z'],
                               capture_output=True, text=True, timeout=60)
            x = json.loads(r.stdout)
            self.assertEqual((x['records'], x['torn'], x['bad']), (6, 11, 0))
            self.assertEqual(x['state']['mode'], 'on')
            self.assertEqual(G._parse_t('2026-11-30T16:20:56.5Z'), 1796055656500)
            self.assertEqual(lua({'op': 'app', 'conf': d, 'ram': d, 'boot': BOOT, 'now': 1, 'wall': 1,
                                  'steps': [{'op': 'parse_t', 's': '2026-11-30T16:20:56.5Z'}, {'op': 'parse_t', 's': '1796055656500'},
                                            {'op': 'parse_t', 's': '2024-02-29 23:59:59.999'}]})['answers'],
                             [1796055656500, 1796055656500, G._parse_t('2024-02-29 23:59:59.999')])
        finally:
            shutil.rmtree(d, ignore_errors=True)


class Env:
    def __init__(self):
        self.d = tempfile.mkdtemp()
        self.conf = os.path.join(self.d, 'conf')
        self.ram = os.path.join(self.d, 'ram')
        self.stick = os.path.join(self.d, 'mnt')
        for x in (self.conf, self.ram, self.stick):
            os.makedirs(x)

    def close(self):
        shutil.rmtree(self.d, ignore_errors=True)


def app_py(case):
    """The Python side of the driver's op 'app' (the same steps, the same answers)."""
    st = {'now': case['now'], 'wall': case['wall']}

    def mk():
        a = ov_main.App(case['conf'], case['ram'], out=lambda x: None)
        a.ctx.clock = lambda: st['now']
        a.ctx.wall = lambda: st['wall']
        a.ctx.boot_id = lambda: case['boot']
        a.ctx.sleep = lambda s: None
        a.clock_synced = lambda: case.get('synced', True) is not False
        for k, v in (case.get('settings') or {}).items():
            a.settings[k] = v
        a._usb_writer = True
        if case.get('stick'):
            a._usb = {'target': 'usb', 'dir': case['stick'], 'sub': 'HomenSAI/test', 'dev': '/dev/sdz1', 'fs': 'exfat'}
            a._usb_take = 1
        return a
    a = mk()
    lines = []
    a.out = lines.append
    ans = []
    for s in case['steps']:
        if 'now' in s:
            st['now'] = s['now']
        if 'wall' in s:
            st['wall'] = s['wall']
        op = s['op']
        if op == 'say':
            r = a.say(s['code'], s.get('fields') or [])
        elif op == 'put':
            r = a.glog_put(s['t'], s['p'])
        elif op == 'state':
            if s.get('ctl') is not None:
                ov_exec.write_json(a.r('ctl.json'), s['ctl'], sync=False)
            r = a.glog_state(s['core'], st['now'])
        elif op == 'wstart':
            a.glog_wstart(st['now'])
            r = a._gw['seg']
        elif op == 'wstep':
            r = a.glog_wstep(st['now'], s.get('force') is True)
        elif op == 'wnew':
            usb, take = a._usb, a._usb_take
            a = mk()
            a._usb, a._usb_take = usb, take
            a.out = lines.append
            r = True
        elif op == 'usb':
            r = a.glog_usb_step(st['now'])
        elif op == 'usbnew':
            a._gu = None
            a._usb_take += s.get('take', 0)
            r = True
        elif op == 'notes':
            a.glog_notes_take()
            r = True
        elif op == 'set':
            a.settings[s['k']] = s['v']
            r = True
        elif op == 'tick':
            r = a.glog_tick(st['now'])
        elif op == 'read':
            recs, info = a.glog_read(s.get('dirs'))
            r = {'recs': [[x['t'], x['p'], x['mono'], x['wall'], x['boot']] for x in recs], 'bad': info['bad'], 'torn': info['torn']}
        elif op == 'at':
            recs, _ = a.glog_read(s.get('dirs'))
            x = G.at(recs, s['t'])
            r = {'state': G.enc(x['state']) if x['state'] is not None else None, 'n': len(x['events'])}
        elif op == 'view':
            r = a.glog_view()
        elif op == 'pick':
            r = a.glog_pick(s['names'], s['dir'], s.get('t'), s.get('tail', 2))
        elif op == 'ftrim':
            a.glog_flash_trim(a.glog_cfg())
            r = [a._gw['keep_h'], a._gw['oldest']]
        elif op == 'usbjson':
            ov_exec.write_json(a.r('usb.json'), s['x'], sync=False)
            r = True
        ans.append(r)
    return {'answers': ans, 'lines': lines}


def segs(d):
    return sorted(n for n in os.listdir(d) if G.seg_ok(n)) if os.path.isdir(d) else []


def read_dir(d):
    out = []
    for n in segs(d):
        with open(os.path.join(d, n), 'rb') as f:
            out += G.scan(f.read())['recs']
    return out


@unittest.skipIf(LUA is None, 'lua5.1 not installed')
class GlogApp(unittest.TestCase):
    def both(self, steps, settings=None, stick=False, pre=None, synced=True):
        """Run the same steps on a fresh env per twin -> (py answer, lua answer, py env, lua env)."""
        res = []
        envs = []
        for side in ('py', 'lua'):
            e = Env()
            envs.append(e)
            if pre:
                pre(e)
            case = {'op': 'app', 'conf': e.conf, 'ram': e.ram, 'boot': BOOT, 'now': 100.0, 'wall': W0 / 1000.0, 'settings': settings or {},
                    'steps': steps, 'synced': synced}
            if stick:
                case['stick'] = e.stick
            res.append(app_py(case) if side == 'py' else lua(case))
        self.addCleanup(envs[0].close)
        self.addCleanup(envs[1].close)
        return res[0], res[1], envs[0], envs[1]

    @staticmethod
    def key(recs):
        return [(r['t'], r['p'], r['mono'], r['wall'], r['boot']) for r in recs]

    def test_gl8_say_into_ram(self):
        steps = [{'op': 'say', 'code': C('OWN-SERVER-CHANGE'), 'fields': [['tunnel', 'wg1'], ['server', 'de2']]},
                 {'op': 'say', 'code': C('OWN-SERVER-SAME'), 'fields': [], 'now': 100.257, 'wall': W0 / 1000.0 + 0.257},
                 {'op': 'put', 't': 'N', 'p': 'note'}]
        py, lu, ep, el = self.both(steps)
        rp, rl = read_dir(ep.ram), read_dir(el.ram)
        self.assertEqual(self.key(rp), self.key(rl))
        self.assertEqual([r['t'] for r in rp], ['E', 'E', 'N'])
        self.assertEqual(rp[0]['p'], C('OWN-SERVER-CHANGE') + ' tunnel=wg1 server=de2')
        self.assertEqual((rp[1]['mono'], rp[1]['wall']), (100257, W0 + 257))
        self.assertEqual(rp[0]['boot'], BOOT[:8])
        with open(os.path.join(ep.ram, 'events.log')) as f:
            self.assertIn(C('OWN-SERVER-CHANGE') + ' tunnel=wg1 server=de2', f.read())
        self.assertNotEqual(rp[0]['pid'], rl[0]['pid'])  # each process writes its own pid.n

    def test_gl8_ram_rotation(self):
        steps = [{'op': 'put', 't': 'E', 'p': 'VPN-OWN-012 big=' + ('x' * 9000) + str(i)} for i in range(160)]
        py, lu, ep, el = self.both(steps)
        for e in (ep, el):
            d = e.ram
            names = segs(d)
            sizes = [os.path.getsize(os.path.join(d, n)) for n in names]
            self.assertTrue(all(s <= G.RAM_SEG for s in sizes), sizes)
            self.assertLessEqual(sum(sizes), G.RAM_MAX)
            self.assertGreater(len(names), 2)
            self.assertEqual(G.seg_num(names[-1]) - G.seg_num(names[0]) + 1, len(names))
            recs = read_dir(d)
            self.assertEqual(recs[-1]['p'][-3:], '159')
        self.assertEqual(segs(ep.ram), segs(el.ram))

    def test_gl8_parallel_processes(self):
        e = Env()
        self.addCleanup(e.close)
        code = ('import sys; sys.path.insert(0, %r); import ov_main\n'
                'a = ov_main.App(%r, %r, out=lambda x: None)\n'
                'a.ctx.boot_id = lambda: %r\n'
                'for i in range(300):\n    a.glog_put("E", "VPN-OWN-012 tag=%%s i=%%d" %% (sys.argv[1], i + 1))\n') % (str(LIBPY), e.conf, e.ram, BOOT)
        procs = [subprocess.Popen([sys.executable, '-B', '-c', code, 'py%d' % k]) for k in range(4)]
        procs += [subprocess.Popen([LUA, str(HERE / 'ov_driver_glog111.lua'), str(LIBLUA)], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                   env=dict(os.environ, OV_MAIN_LIB='1')) for _ in range(2)]
        for k, p in enumerate(procs[4:]):
            p.communicate(json.dumps({'op': 'append', 'conf': e.conf, 'ram': e.ram, 'boot': BOOT, 'now': 1, 'wall': 1, 'n': 300,
                                      'tag': 'lua%d' % k}).encode())
        for p in procs[:4]:
            p.wait(120)
        d = e.ram
        bad = torn = 0
        recs = []
        for n in segs(d):
            with open(os.path.join(d, n), 'rb') as f:
                s = G.scan(f.read())
            recs += s['recs']
            bad += s['bad']
            torn += s['torn']
        self.assertEqual((bad, torn), (0, 0))
        tags = {}
        for r in recs:
            m = re.search(r'tag=(\S+) i=(\d+)', r['p'])
            tags.setdefault(m.group(1), set()).add(int(m.group(2)))
        self.assertEqual(sorted(tags), ['lua0', 'lua1', 'py0', 'py1', 'py2', 'py3'])
        self.assertTrue(all(v == set(range(1, 301)) for v in tags.values()))

    def test_gl9_flash_writer(self):
        steps = [{'op': 'say', 'code': C('OWN-SERVER-CHANGE'), 'fields': [['n', i]]} for i in range(20)]
        steps += [{'op': 'wstart'}, {'op': 'wstep', 'now': 101}, {'op': 'notes'}, {'op': 'wstep', 'now': 102},
                  {'op': 'say', 'code': C('OWN-SERVER-SAME'), 'fields': [['n', 99]]},
                  {'op': 'wnew'}, {'op': 'wstart', 'now': 103}, {'op': 'wstep', 'now': 103.05}, {'op': 'view'}]
        py, lu, ep, el = self.both(steps)
        self.assertEqual(norm(py['answers'][:-1]), norm(lu['answers'][:-1]))
        a = py['answers']
        self.assertEqual(a[20], 'g00000001.glog')
        self.assertEqual(a[21], 'commit')
        self.assertEqual(a[26], 'g00000002.glog')  # a restarted writer: a new segment
        for e in (ep, el):
            fl = read_dir(os.path.join(e.conf, 'glog'))
            ram = read_dir(e.ram)
            self.assertEqual(self.key(fl), self.key(ram))  # every RAM record once on the flash (no repeat after the restart)
            ks = [(r['pid'], r['n']) for r in fl]
            self.assertEqual(len(ks), len(set(ks)))
            self.assertEqual(segs(os.path.join(e.conf, 'glog')), ['g00000001.glog', 'g00000002.glog'])
        self.assertTrue(any(C('OWN-GLOG-WRITER') in x for x in py['lines']))
        self.assertTrue(any(C('OWN-GLOG-WRITER') in x for x in lu['lines']))
        v = a[-1]
        self.assertEqual((v['on'], v['flash_mode'], v['flash_mb']), (1, 1, 16))
        self.assertTrue(v['flash']['fresh'])
        self.assertEqual(norm(v), norm(lu['answers'][-1]))

    def test_gl9_torn_flash_tail(self):
        def pre(e):
            d = os.path.join(e.conf, 'glog')
            os.makedirs(d)
            r = G.record(5, W0, 'cccc0003', 1, 1, 'E', 'VPN-OWN-012 old=1')
            with open(os.path.join(d, 'g00000007.glog'), 'w') as f:
                f.write(r + r[:30])  # the power went during the second record
        steps = [{'op': 'put', 't': 'E', 'p': 'VPN-OWN-012 new=1'}, {'op': 'wstart'}, {'op': 'wstep'}, {'op': 'notes'},
                 {'op': 'read', 'dirs': None}]
        py, lu, ep, el = self.both(steps, pre=pre)
        self.assertEqual(py['answers'][1], 'g00000008.glog')
        self.assertEqual(lu['answers'][1], 'g00000008.glog')
        for res in (py, lu):
            torn = [x for x in res['lines'] if x.startswith(C('OWN-GLOG-TORN'))]
            self.assertEqual(len(torn), 1, res['lines'])
            self.assertIn('torn=30', torn[0])
        rp = read_dir(os.path.join(ep.conf, 'glog'))
        self.assertEqual([r['p'] for r in rp if r['t'] == 'E'][:2], ['VPN-OWN-012 old=1', 'VPN-OWN-012 new=1'])
        with open(os.path.join(ep.conf, 'glog', 'g00000007.glog'), 'rb') as f:
            self.assertTrue(f.read().endswith(G.record(5, W0, 'cccc0003', 1, 1, 'E', 'VPN-OWN-012 old=1')[:30].encode()))  # never appended

    def test_gl9_flash_off_and_status(self):
        steps = [{'op': 'put', 't': 'E', 'p': 'VPN-OWN-012 a=1'}, {'op': 'wstart'}, {'op': 'wstep'}, {'op': 'tick'}, {'op': 'view'}]
        py, lu, ep, el = self.both(steps, settings={'glog_flash': 0})
        for e in (ep, el):
            self.assertEqual(read_dir(os.path.join(e.conf, 'glog')), [])
            self.assertFalse(os.path.exists(os.path.join(e.d, 'glog-spawned.json')))
        self.assertEqual(py['answers'][2], 'drop')
        self.assertEqual(lu['answers'][2], 'drop')
        self.assertEqual(py['answers'][4]['flash']['drop'], 0)  # off by the owner: nothing counted as lost
        # the journal off: nothing even in RAM
        py, lu, ep, el = self.both([{'op': 'say', 'code': C('OWN-SERVER-SAME'), 'fields': []}], settings={'glog': 0})
        for e in (ep, el):
            self.assertEqual(segs(e.ram), [])

    def test_gl10_stick_copy(self):
        steps = [{'op': 'say', 'code': C('OWN-SERVER-CHANGE'), 'fields': [['n', i]]} for i in range(5)]
        steps += [{'op': 'usb'}, {'op': 'usb'}, {'op': 'say', 'code': C('OWN-SERVER-SAME'), 'fields': []}, {'op': 'usb'},
                  {'op': 'usbnew', 'take': 1}, {'op': 'say', 'code': C('OWN-SERVER-SAME'), 'fields': [['again', 1]]}, {'op': 'usb'},
                  {'op': 'wstart'}, {'op': 'wstep'}]
        py, lu, ep, el = self.both(steps, stick=True)
        self.assertEqual(norm(py['answers']), norm(lu['answers']))
        self.assertEqual(py['answers'][5:9], [True, False, C('OWN-SERVER-SAME'), True])
        for e in (ep, el):
            sd = os.path.join(e.stick, 'HomenSAI', 'test', 'glog')
            self.assertEqual(segs(sd), ['g00000001.glog', 'g00000002.glog'])  # a stick taken again: a new segment
            st = read_dir(sd)
            ram = read_dir(e.ram)
            self.assertEqual(self.key(st), self.key(ram))
        # the reader: RAM + flash + stick merged without repeats (both twins)
        r = self.both_read(ep, el)
        self.assertEqual(r[0]['bad'], 0)

    def both_read(self, ep, el):
        out = []
        for side, e in (('py', ep), ('lua', el)):
            dirs = [e.ram, os.path.join(e.conf, 'glog'), os.path.join(e.stick, 'HomenSAI', 'test', 'glog')]
            case = {'op': 'app', 'conf': e.conf, 'ram': e.ram, 'boot': BOOT, 'now': 200.0, 'wall': W0 / 1000.0,
                    'steps': [{'op': 'read', 'dirs': dirs}]}
            out.append((app_py(case) if side == 'py' else lua(case))['answers'][0])
        n = len(read_dir(ep.ram))
        self.assertEqual(len(out[0]['recs']), n)
        self.assertEqual(len(out[1]['recs']), len(read_dir(el.ram)))
        self.assertEqual([x[:2] for x in out[0]['recs']], [x[:2] for x in out[1]['recs']])
        return out

    def test_gl4_state_records(self):
        steps = [{'op': 'state', 'core': CORE, 'ctl': CTL}, {'op': 'state', 'core': CORE, 'now': 101},
                 {'op': 'state', 'core': dict(CORE, q={'wg1': {'rtt': 99}}), 'now': 102},
                 {'op': 'state', 'core': CORE, 'ctl': dict(CTL, stats={'wg1': {'ring': '1100'}, 'ov1': {'ring': '110'}}), 'now': 103},
                 {'op': 'state', 'core': CORE, 'now': 100 + G.KEYFRAME + 1}]
        py, lu, ep, el = self.both(steps)
        self.assertEqual(py['answers'], ['change', None, None, 'change', 'key'])
        self.assertEqual(norm(lu['answers']), norm(['change', None, None, 'change', 'key']))
        rp, rl = read_dir(ep.ram), read_dir(el.ram)
        self.assertEqual(self.key(rp), self.key(rl))  # the same snapshot bytes from both twins
        ss = [json.loads(r['p']) for r in rp]
        self.assertIn('q', ss[0])  # the first one is a keyframe
        self.assertNotIn('q', ss[1])
        self.assertEqual(ss[1]['tu'][0][3], 0)  # the probe of wg1 stopped answering: a state change at once
        self.assertIn('q', ss[2])

    def test_gl7_reader_index(self):
        """The router's reader takes only the segments around the time (the first record of each = the index), both twins alike."""
        e = Env()
        self.addCleanup(e.close)
        d = os.path.join(e.d, 'segs')
        os.makedirs(d)
        names = []
        for i in range(8):  # a segment every 10 minutes
            n = G.seg_name(i + 1)
            names.append(n)
            with open(os.path.join(d, n), 'w') as f:
                f.write(G.record(1000 + i, W0 + i * 600000, BOOT, 1, i + 1, 'E', 'VPN-OWN-012 i=%d' % i))
        with open(os.path.join(d, G.seg_name(9)), 'w') as f:
            f.write(G.record(1, 0, BOOT, 1, 99, 'E', 'VPN-OWN-012 unsynced'))
        names.append(G.seg_name(9))
        steps = [{'op': 'pick', 'names': names, 'dir': d, 't': W0 + 3 * 600000 + 5}, {'op': 'pick', 'names': names, 'dir': d, 'tail': 3},
                 {'op': 'pick', 'names': names, 'dir': d, 't': W0 - 1}, {'op': 'pick', 'names': names, 'dir': d, 't': W0 + 99 * 600000}]
        case = {'op': 'app', 'conf': e.conf, 'ram': e.ram, 'boot': BOOT, 'now': 1, 'wall': 1, 'steps': steps}
        py, lu = app_py(case)['answers'], lua(case)['answers']
        self.assertEqual(norm(py), norm(lu))
        self.assertEqual(py[0], names[2:4])  # from two keyframes (10 min) before t up to the last one beginning before t
        self.assertEqual(py[1], names[-3:])
        self.assertEqual(py[2], [])
        self.assertEqual(py[3], names[7:8])  # a segment without a known time after the last one decides nothing

    def test_gl13_flash_retention(self):
        """owner 30.11 ~18:00: the flash copy keeps glog_flash_hours (2) while a stick copy is active, glog_flash_hours_nostick (24)
        without one; whole segments by their last record; the active one never; nothing by age without a synchronised clock; the status
        names the oldest record of every medium. Both twins."""
        H = 3600000
        now = W0 / 1000.0

        def pre(e):
            d = os.path.join(e.conf, 'glog')
            os.makedirs(d)
            for i, age in enumerate((30, 20, 3, 1.5, 0.2)):  # hours old at the last record
                with open(os.path.join(d, G.seg_name(i + 1)), 'w') as f:
                    f.write(G.record(1, int(W0 - age * H) - 60000, BOOT, 1, 1, 'E', 'VPN-OWN-012 first'))
                    f.write(G.record(2, int(W0 - age * H), BOOT, 1, 2, 'E', 'VPN-OWN-012 last'))
        fresh = {'target': 'usb', 'hb': 100.0}
        steps = [{'op': 'wstart'}, {'op': 'ftrim'}, {'op': 'usbjson', 'x': fresh}, {'op': 'ftrim'}, {'op': 'view'}]
        py, lu, ep, el = self.both(steps, pre=pre, settings={'usb_logs': 1})
        self.assertEqual(norm(py['answers'][:4]), norm(lu['answers'][:4]))
        self.assertEqual(py['answers'][1], [24, int(W0 - 20 * H) - 60000])  # no stick: 24 h - the 30 h one went
        self.assertEqual(py['answers'][3], [2, int(W0 - 1.5 * H) - 60000])  # a stick copy active: 2 h
        for e in (ep, el):
            self.assertEqual(segs(os.path.join(e.conf, 'glog')), [G.seg_name(4), G.seg_name(5)])
        v = py['answers'][4]
        self.assertEqual((v['flash_hours'], v['flash_hours_nostick'], v['usb_days']), (2, 24, 10))  # a12-111 stick week: 10 days
        self.assertEqual(norm(v), norm(lu['answers'][4]))
        # without a synchronised clock nothing goes by age (the size cap still holds)
        py, lu, ep, el = self.both(steps[:2], pre=pre, settings={'glog_flash_hours': 1}, synced=False)
        for e in (ep, el):
            self.assertEqual(len(segs(os.path.join(e.conf, 'glog'))), 5)
        # the size cap stays the upper bound: 1 MB cap, segments of 600 KB
        def big(e):
            d = os.path.join(e.conf, 'glog')
            os.makedirs(d)
            for i in range(3):
                with open(os.path.join(d, G.seg_name(i + 1)), 'w') as f:
                    f.write(G.record(1, W0 - 1000, BOOT, 1, 1, 'E', 'VPN-OWN-012 ' + 'z' * 11000) * 55)
        py, lu, ep, el = self.both(steps[:2], pre=big, settings={'glog_flash_mb': 1})
        for e in (ep, el):
            self.assertEqual(segs(os.path.join(e.conf, 'glog')), [G.seg_name(3)])

    def test_gl13_stick_retention(self):
        """The stick copy keeps glog_usb_days: whole old segments go at the trim (a new segment or every TRIM_EVERY s), the active one never;
        the status names its oldest record. Both twins."""
        D = 86400000

        def pre(e):
            d = os.path.join(e.stick, 'HomenSAI', 'test', 'glog')
            os.makedirs(d)
            for i, age in enumerate((10, 8, 6, 1)):
                with open(os.path.join(d, G.seg_name(i + 1)), 'w') as f:
                    f.write(G.record(1, W0 - age * D - 5000, BOOT, 1, 1, 'E', 'VPN-OWN-012 first'))
                    f.write(G.record(2, W0 - age * D, BOOT, 1, 2, 'E', 'VPN-OWN-012 last'))
        steps = [{'op': 'say', 'code': C('OWN-SERVER-SAME'), 'fields': []}, {'op': 'usb'}, {'op': 'view'},
                 {'op': 'usb', 'now': 100 + G.TRIM_EVERY + 1}]
        py, lu, ep, el = self.both(steps, pre=pre, stick=True, settings={'glog_usb_days': 7})
        self.assertEqual(norm(py['answers'][:2]), norm(lu['answers'][:2]))
        for e in (ep, el):
            self.assertEqual(segs(os.path.join(e.stick, 'HomenSAI', 'test', 'glog')), [G.seg_name(3), G.seg_name(4), G.seg_name(5)])
        self.assertEqual(py['answers'][2]['usb']['oldest'], W0 - 6 * D - 5000)
        self.assertEqual(norm(py['answers'][2]['usb']), norm(lu['answers'][2]['usb']))
        self.assertEqual(py['answers'][2]['ram']['oldest'], W0)
        self.assertEqual(py['answers'][3], False)  # the periodic trim with nothing new: nothing written

    def test_gl11_killed_writer_process(self):
        e = Env()
        self.addCleanup(e.close)
        code = ('import sys, time; sys.path.insert(0, %r); import ov_main\n'
                'a = ov_main.App(%r, %r, out=lambda x: None)\n'
                'a.glog_wstart(time.monotonic())\n'
                'i = 0\n'
                'while True:\n'
                '    i += 1\n'
                '    a.glog_put("E", "VPN-OWN-012 i=%%d %%s" %% (i, "y" * (i %% 300)))\n'
                '    if i %% 7 == 0:\n'
                '        a.glog_wstep(time.monotonic(), force=True)\n') % (str(LIBPY), e.conf, e.ram)
        p = subprocess.Popen([sys.executable, '-B', '-c', code])
        d = os.path.join(e.conf, 'glog')
        t0 = time.time()
        while time.time() - t0 < 120 and sum(os.path.getsize(os.path.join(d, x)) for x in segs(d)) < 20000:  # the child writes (a busy gate)
            time.sleep(0.05)
        time.sleep(0.3)
        p.send_signal(signal.SIGKILL)
        p.wait(30)
        bad = 0
        n = 0
        for name in segs(d):
            with open(os.path.join(d, name), 'rb') as f:
                s = G.scan(f.read())
            bad += s['bad']
            n += len(s['recs'])
        self.assertEqual(bad, 0)
        self.assertGreater(n, 10)
        a = ov_main.App(e.conf, e.ram, out=lambda x: None)
        a.glog_wstart(time.monotonic())
        self.assertEqual(a._gw['seg'], G.next_seg(segs(d)))
        a.glog_wstep(time.monotonic(), force=True)
        fl = read_dir(d)
        ram = read_dir(e.ram)
        # every RAM record is on the flash; a repeat is possible only when the kill cut the write itself (the intent then says «not
        # landed» and the batch is copied again) - the reader's merge drops it
        ks = [(r['boot'], r['mono'], r['pid'], r['n']) for r in fl]
        self.assertEqual(set(ks), set((r['boot'], r['mono'], r['pid'], r['n']) for r in ram))
        self.assertLessEqual(len(ks) - len(set(ks)), 7)
        self.assertEqual(len(G.merge([fl, fl])), len(set(ks)))


class GlogWiring(unittest.TestCase):
    def src(self, name):
        with open(str(PKG / name), encoding='utf-8') as f:
            return f.read()

    def test_gl12_wiring(self):
        py, lu = self.src('py/ov_main.py'), self.src('lua/ov_main.lua')
        self.assertLess(py.index('        self._event(line)\n        self.glog_put(\'E\', line)'), py.index('self.notice(code, fields)'))  # integ -110: critic M-5 keeps its result (self._last_told = ...)
        self.assertIn("  self:event(line)\n  self:glog_put('E',line)", lu)
        self.assertIn('self.usb_tick()  # a12-107 usb: outside the lock; never raises\n            self.glog_tick()', py)
        self.assertIn("self:usb_tick()  -- a12-107 usb: outside the lock; never raises\n    self:glog_tick()", lu)
        self.assertIn('self.glog_state(core, now)', py)
        self.assertIn('self:glog_state(core,now)', lu)
        self.assertIn('self.glog_usb_slices(1.0)', py)
        self.assertIn('self:glog_usb_slices(1)', lu)
        for n in range(530, 536):
            c = 'VPN-OWN-%03d' % n
            self.assertIn(c, ov_codes.CODES)
            self.assertEqual(ov_codes.CODES[c]['number'], '005-015-%03d' % n)
            self.assertIn('"%s"' % c, self.src('lua/ov_codes.lua'))
        self.assertEqual(G.NOTE_CODES, frozenset('VPN-OWN-%03d' % n for n in range(530, 536)))

    def test_gl12_settings(self):
        d = tempfile.mkdtemp()
        try:
            a = ov_main.App(d, d, out=lambda x: None)
            self.assertEqual((a.settings['glog'], a.settings['glog_flash'], a.settings['glog_flash_mb'], a.settings['glog_usb_mb']),
                             (1, 1, 16, 1024))
            self.assertEqual((a.settings['glog_flash_hours'], a.settings['glog_flash_hours_nostick'], a.settings['glog_usb_days']), (2, 24, 10))  # a12-111 stick week
            self.assertEqual([ov_main.MIN_SETTING[k] for k in ('glog_flash_hours', 'glog_flash_hours_nostick', 'glog_usb_days')], [1, 2, 1])
            self.assertEqual([ov_main.MAX_SETTING[k] for k in ('glog_flash_hours', 'glog_flash_hours_nostick', 'glog_usb_days')], [48, 72, 90])
            for k in ('glog', 'glog_flash', 'glog_flash_mb', 'glog_usb_mb', 'glog_flash_hours', 'glog_flash_hours_nostick', 'glog_usb_days'):
                self.assertIn(k, ov_main.App.PAGE_SAVE)
                self.assertIn(k, ov_main.App.RELOAD_KEYS)
            self.assertEqual(ov_main.MAX_SETTING['glog_flash_mb'], 64)
            self.assertEqual(ov_main.MIN_SETTING['glog_usb_mb'], 16)
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
