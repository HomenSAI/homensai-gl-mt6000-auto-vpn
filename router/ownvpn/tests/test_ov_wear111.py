# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 wear (owner 30.11 ~18:00): the router FLASH WEAR INDICATOR (ov_wear) - the UBI erase counters read at most once
per hour, the percent against flash_rated_cycles (an estimate), 70 % / 90 % said once (VPN-OWN-536 / 537, Telegram), more bad PEBs
(VPN-OWN-538), the daily record in the state journal's keyframe, the status flash_wear.
  WE-1  the debugfs table (a header, bad blocks without a count) and the sysfs values -> the same view in both twins; no UBI = src None
  WE-2  the thresholds said once each (only the highest when both are crossed at once), a lower rating says the next one, bad PEBs growth
  WE-3  the daily record and the «+N erases a day» delta
  WE-4  the App, both twins: the first reading writes the said file (the baseline), a threshold is said once, a second tick within the hour
        reads nothing, the status view (RAM cache, re-read after an hour or another rating), the daily record in the next keyframe only
  WE-5  the wiring: the daemon loop, the status, the settings, the codes 536-538 in both tables, the Telegram kinds and texts in both
Python is the reference; the Lua twin must answer alike."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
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
import ov_wear as WR  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')
BOOT = '0b1f2c3d-4e5f-6a7b-8c9d-0e1f2a3b4c5d'
W0 = 1796051653  # s (30.11.2026 UTC)

DETAIL = ('physical_block_number\terase_count\tblock_status\tread_status\n'
          '0                     \t76         \tgood        \tclean      \n'
          '1                     \t297        \tgood        \tclean      \n'
          '2                     \t1          \tgood        \tclean      \n'
          '3                     \t-1         \tbad         \tclean      \n'
          '4                     \t\tbad\n'
          'garbage line\n')


def lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_wear111.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', timeout=300, env=dict(os.environ, OV_MAIN_LIB='1'))
    if r.returncode != 0:
        raise AssertionError('lua failed: %s %s' % (r.stdout[-2000:], r.stderr[-3000:]))
    return json.loads(r.stdout)


def norm(x):
    if isinstance(x, dict):
        return {k: norm(v) for k, v in x.items() if v is not None}
    if isinstance(x, list):
        return [norm(v) for v in x] if x else {}
    if isinstance(x, float) and x == int(x):
        return int(x)
    return x


def unit_py(steps):
    out, said = [], None
    for s in steps:
        op = s['op']
        if op == 'detail':
            r = WR.parse_detail(s['text'])
        elif op == 'num':
            r = WR.num(s['text'])
        elif op == 'view':
            r = WR.view(s.get('detail'), s.get('sysv'), s.get('rated'), s.get('ts'))
        elif op == 'level':
            r = WR.level(s.get('pct'))
        elif op == 'notes':
            n, said = WR.notes(said, s['v'])
            r = [n, said]
        elif op == 'dayadd':
            d, rec = WR.day_add(s.get('days'), s.get('date'), s.get('mx'), s.get('mean'))
            r = [d, rec]
        elif op == 'delta':
            r = WR.day_delta(s.get('days'))
        elif op == 'rated':
            r = WR.rated(s.get('v'))
        out.append(r)
    return out


@unittest.skipIf(LUA is None, 'lua5.1 not installed')
class WearTwins(unittest.TestCase):
    def twin(self, steps):
        py = unit_py(steps)
        self.assertEqual(norm(py), norm(lua({'op': 'unit', 'steps': steps})))
        return py

    def test_we1_counters(self):
        d = WR.parse_detail(DETAIL)
        out = self.twin([{'op': 'detail', 'text': DETAIL}, {'op': 'detail', 'text': 'header only\n'}, {'op': 'num', 'text': '297\n'},
                         {'op': 'num', 'text': '\n'}, {'op': 'num', 'text': ' -3 '},
                         {'op': 'view', 'detail': d, 'sysv': {'max_ec': 297, 'bad_peb_count': 0, 'reserved_for_bad': 39,
                                                              'total_eraseblocks': 1938}, 'rated': 30000, 'ts': 5},
                         {'op': 'view', 'sysv': {'max_ec': 297, 'total_eraseblocks': 1938}, 'rated': 30000, 'ts': 5},
                         {'op': 'view', 'sysv': {}, 'rated': 999, 'ts': 5},
                         {'op': 'view', 'detail': {'n': 1938, 'mean': 77.3, 'min': 1, 'max': 297}, 'sysv': {}, 'rated': 1000, 'ts': 1},
                         {'op': 'rated', 'v': 60000}, {'op': 'rated', 'v': 999}, {'op': 'rated', 'v': 1.5}])
        self.assertEqual(out[0], {'n': 3, 'mean': 124.7, 'min': 1, 'max': 297})
        self.assertIsNone(out[1])
        self.assertEqual(out[2:5], [297, None, -3])
        self.assertEqual((out[5]['pct_max'], out[5]['src'], out[5]['bad'], out[5]['reserved'], out[5]['n']), (1.0, 'debugfs', 0, 39, 3))
        self.assertEqual((out[6]['src'], out[6]['pct_max'], out[6]['n']), ('sysfs', 1.0, 1938))
        self.assertNotIn('pct_mean', out[6])
        self.assertEqual((out[7]['src'], out[7]['rated']), (None, 30000))
        self.assertEqual((out[8]['pct_max'], out[8]['pct_mean']), (29.7, 7.7))  # the stand's mean 77.3 against 1000 cycles
        self.assertEqual(out[9:], [60000, 30000, 30000])

    def test_we2_notes(self):
        def v(pct, bad=0):
            return {'src': 'debugfs', 'pct_max': pct, 'pct_mean': pct / 2, 'max_ec': int(pct * 300), 'rated': 30000, 'bad': bad,
                    'reserved': 39}
        out = self.twin([{'op': 'notes', 'v': v(1.0)}, {'op': 'notes', 'v': v(69.9)}, {'op': 'notes', 'v': v(70.0)},
                         {'op': 'notes', 'v': v(75.0)}, {'op': 'notes', 'v': v(91.0, 2)}, {'op': 'notes', 'v': v(95.0, 2)},
                         {'op': 'notes', 'v': v(40.0, 3)}, {'op': 'notes', 'v': v(92.0, 3)}, {'op': 'notes', 'v': {'src': None}},
                         {'op': 'level', 'pct': 89.99}, {'op': 'level', 'pct': None}])
        keys = [[n[0] for n in o[0]] for o in out[:9]]
        self.assertEqual(keys, [[], [], ['OWN-FLASH-WEAR'], [], ['OWN-FLASH-WEAR-CRITICAL', 'OWN-FLASH-BAD-BLOCKS'], [],
                                ['OWN-FLASH-BAD-BLOCKS'], ['OWN-FLASH-WEAR-CRITICAL'], []])
        self.assertEqual(out[0][1], {'lv': 0, 'bad': 0})  # the first reading only records the bad count
        self.assertIn(['reason', '70'], out[2][0][0][1])
        self.assertEqual(out[4][0][1][1], [['bad', 2], ['was', 0], ['reserved', 39], ['reason', 'grew']])
        self.assertEqual(out[9:], [70, 0])

    def test_we3_days(self):
        out = self.twin([{'op': 'dayadd', 'days': [], 'date': '2026-11-30', 'mx': 297, 'mean': 77.3},
                         {'op': 'dayadd', 'days': [['2026-11-30', 297, 77.3]], 'date': '2026-11-30', 'mx': 298, 'mean': 77.4},
                         {'op': 'dayadd', 'days': [['2026-11-30', 297, 77.3]], 'date': '2026-12-01', 'mx': 301, 'mean': 77.5},
                         {'op': 'dayadd', 'days': [], 'date': None, 'mx': 1},
                         {'op': 'dayadd', 'days': [['2026-11-%02d' % i, i, i] for i in range(1, 9)], 'date': '2026-11-09', 'mx': 9, 'mean': 9},
                         {'op': 'delta', 'days': [['2026-11-30', 297, 77.3], ['2026-12-01', 301, 77.5]]},
                         {'op': 'delta', 'days': [['2026-11-30', 297, 77.3]]}, {'op': 'delta', 'days': [['2026-11-30', 297], ['2026-12-01', 300]]}])
        self.assertEqual(out[0][1], {'d': '2026-11-30', 'max_ec': 297, 'mean_ec': 77.3})
        self.assertIsNone(out[1][1])  # one record a day
        self.assertEqual(out[2][1]['d'], '2026-12-01')
        self.assertIsNone(out[3][1])  # no synchronised date: no record
        self.assertEqual(len(out[4][0]), WR.DAYS)
        self.assertEqual(out[5], {'day': '2026-11-30', 'day_max': 4, 'day_mean': 0.2})
        self.assertEqual(out[6], {})
        self.assertEqual(out[7], {'day': '2026-11-30', 'day_max': 3})


def app_py(case):
    a = ov_main.App(case['conf'], case['ram'], out=lambda x: None)
    lines = []
    a.out = lines.append
    st = {'now': case['now'], 'wall': case['wall']}
    a.ctx.clock = lambda: st['now']
    a.ctx.wall = lambda: st['wall']
    a.ctx.boot_id = lambda: case['boot']
    a.clock_synced = lambda: True
    a.WEAR_DEBUG, a.WEAR_SYS = case['debug'], case['sys']
    for k, v in (case.get('settings') or {}).items():
        a.settings[k] = v
    ans = []
    for s in case['steps']:
        if 'now' in s:
            st['now'] = s['now']
        if 'wall' in s:
            st['wall'] = s['wall']
        for name, text in (s.get('write') or {}).items():
            with open(name, 'w') as f:
                f.write(text)
        op = s['op']
        if op == 'tick':
            r = a.wear_tick(st['now'])
        elif op == 'view':
            r = a.wear_view()
        elif op == 'said':
            r = ov_exec.read_json(a.p(WR.SAID))
        elif op == 'state':
            r = a.glog_state(s['core'], st['now'])
        elif op == 'set':
            a.settings[s['k']] = s['v']
            r = True
        ans.append(r)
    return {'answers': ans, 'lines': lines}


@unittest.skipIf(LUA is None, 'lua5.1 not installed')
class WearApp(unittest.TestCase):
    def test_we4_app(self):
        core = {'mode': 'on', 'synced': True, 'channels': [], 'tunnels': []}
        res = []
        dirs = []
        for side in ('py', 'lua'):
            d = tempfile.mkdtemp()
            dirs.append(d)
            self.addCleanup(shutil.rmtree, d, True)
            conf, ram, sysd = os.path.join(d, 'conf'), os.path.join(d, 'ram'), os.path.join(d, 'sys')
            for x in (conf, ram, sysd):
                os.makedirs(x)
            dbg = os.path.join(d, 'detail')
            for k, v in (('max_ec', '297\n'), ('total_eraseblocks', '1938\n'), ('bad_peb_count', '0\n'), ('reserved_for_bad', '39\n'),
                         ('mean_ec', '\n')):
                with open(os.path.join(sysd, k), 'w') as f:
                    f.write(v)
            with open(dbg, 'w') as f:
                f.write(DETAIL)
            hot = DETAIL.replace('\t297 ', '\t21500')  # 71.7 % of 30 000
            steps = [{'op': 'tick'}, {'op': 'said'}, {'op': 'state', 'core': core}, {'op': 'tick', 'now': 200, 'write': {dbg: hot}},
                     {'op': 'view'},
                     {'op': 'tick', 'now': 100 + WR.EVERY, 'write': {dbg: hot, os.path.join(sysd, 'bad_peb_count'): '2\n'}},
                     {'op': 'said'}, {'op': 'tick', 'now': 100 + 2 * WR.EVERY, 'wall': W0 + 86400, 'write': {dbg: DETAIL.replace('\t297 ', '\t28000')}},
                     {'op': 'view', 'now': 101 + 2 * WR.EVERY}, {'op': 'set', 'k': 'flash_rated_cycles', 'v': 100000},
                     {'op': 'view', 'now': 102 + 2 * WR.EVERY},
                     {'op': 'state', 'core': core, 'now': 100 + 2 * WR.EVERY + G.KEYFRAME + 1},
                     {'op': 'state', 'core': core, 'now': 100 + 2 * WR.EVERY + 2 * G.KEYFRAME + 2}]
            case = {'op': 'app', 'conf': conf, 'ram': ram, 'boot': BOOT, 'now': 100.0, 'wall': W0, 'debug': dbg, 'sys': sysd, 'steps': steps}
            res.append(app_py(case) if side == 'py' else lua(case))
        py, lu = res
        self.assertEqual(norm(py['answers']), norm(lu['answers']))
        a = py['answers']
        self.assertEqual(a[0], True)
        self.assertEqual(a[1], {'lv': 0, 'bad': 0})  # the baseline written at the first reading
        self.assertEqual(a[3], False)  # within the hour: nothing read
        self.assertEqual(a[4]['pct_max'], 1.0)  # the status from the cache (the reading of the hour)
        self.assertEqual(a[6], {'lv': 70, 'bad': 2})
        self.assertEqual(a[8]['pct_max'], 93.3)
        self.assertEqual((a[8]['day'], a[8]['day_max']), ('2026-11-30', 28000 - 297))
        self.assertEqual(a[10]['pct_max'], 28.0)  # another rating: read again at once
        for res_ in (py, lu):
            codes = [x.split()[0] for x in res_['lines'] if x.startswith('VPN-OWN-53')]
            self.assertEqual(codes, [C('OWN-FLASH-WEAR'), C('OWN-FLASH-BAD-BLOCKS'), C('OWN-FLASH-WEAR-CRITICAL')], res_['lines'])
        # the daily records: the first keyframe of the run carries the first day, the next keyframe the second day, no other one
        for d in dirs:
            recs = []
            for n in sorted(x for x in os.listdir(os.path.join(d, 'ram')) if G.seg_ok(x)):
                with open(os.path.join(d, 'ram', n), 'rb') as f:
                    recs += G.scan(f.read())['recs']
            wears = [json.loads(r['p']).get('wear') for r in recs if r['t'] == 'S']
            self.assertEqual([w['d'] for w in wears if w], ['2026-11-30', '2026-12-01'])

    def test_we4_no_ubi(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        case = {'op': 'app', 'conf': d, 'ram': d, 'boot': BOOT, 'now': 1.0, 'wall': W0, 'debug': os.path.join(d, 'none'),
                'sys': os.path.join(d, 'none'), 'steps': [{'op': 'tick'}, {'op': 'said'}, {'op': 'view'}]}
        py, lu = app_py(case), lua(case)
        self.assertEqual(norm(py['answers']), norm(lu['answers']))
        self.assertIsNone(py['answers'][1])  # no UBI (an eMMC router): nothing written to the flash
        self.assertEqual(py['answers'][2], {'rated': 30000, 'ts': 1})


class WearWiring(unittest.TestCase):
    def test_we5_wiring(self):
        py = (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        lu = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        self.assertIn('self.glog_tick()  # a12-111 glog: the flash writer of the state journal (started / watched; never raises)\n'
                      '            self.wear_tick()', py)
        self.assertIn("self:glog_tick()  -- a12-111 glog: the flash writer of the state journal (see py)\n    self:wear_tick()", lu)
        self.assertIn("'flash_wear': self.wear_view()", py)
        self.assertIn('st.flash_wear=self:wear_view()', lu)
        for n, key in ((536, 'OWN-FLASH-WEAR'), (537, 'OWN-FLASH-WEAR-CRITICAL'), (538, 'OWN-FLASH-BAD-BLOCKS')):
            self.assertEqual(C(key), 'VPN-OWN-%03d' % n)
            self.assertIn('"VPN-OWN-%03d"' % n, (PKG / 'lua' / 'ov_codes.lua').read_text(encoding='utf-8'))
        self.assertEqual(ov_main.App.notice_kind(C('OWN-FLASH-WEAR'), [['pct', 71.7], ['reason', '70']]), ('flash-wear', '70'))
        self.assertEqual(ov_main.App.notice_kind(C('OWN-FLASH-WEAR-CRITICAL'), [['reason', '90']]), ('flash-wear', '90'))
        self.assertEqual(ov_main.App.notice_kind(C('OWN-FLASH-BAD-BLOCKS'), [['reason', 'grew']]), ('flash-bad', 'grew'))
        vpn = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-vpn'
        sys.path.insert(0, str(vpn))
        import telegram_report as TR
        for k in ('flash-wear', 'flash-bad'):
            self.assertIn(k, TR.OWNVPN_TEXT)
            self.assertIn(k, TR.OWNVPN_IMPORTANT)
            self.assertIn('["%s"]={' % k, (vpn / 'lua' / 'telegram.lua').read_text(encoding='utf-8'))
        d = tempfile.mkdtemp()
        try:
            a = ov_main.App(d, d, out=lambda x: None)
            self.assertEqual(a.settings['flash_rated_cycles'], 30000)
            self.assertIn('flash_rated_cycles', ov_main.App.PAGE_SAVE)
            self.assertIn('flash_rated_cycles', ov_main.App.RELOAD_KEYS)
            self.assertEqual((ov_main.MIN_SETTING['flash_rated_cycles'], ov_main.MAX_SETTING['flash_rated_cycles']), (1000, 1000000))
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
