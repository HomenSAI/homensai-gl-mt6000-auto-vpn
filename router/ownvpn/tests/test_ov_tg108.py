# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-108 tg (owner 29.11.2026 22:00 «Почему тут нет данных по времени включения инета? Это нужно сделать.»): the data of
the Telegram timeline - the boot timeline of this boot (ov_boottl, <ram>/boottl.json, published in core.json 'bt'), the last sign of life
on flash (<conf>/alive.json), the boot notice VPN-OWN-491 (once per boot, not when the power-cut notice VPN-OWN-380 of the same boot exists)
and the probe quality of every tunnel in the core snapshot ('q').
  TG-1  shared unit cases of ov_boottl (new / clean / mark / observe / alive / alive_clean / alive_due): the Lua twin answers alike
  TG-2  the App: the first daemon of a boot reads the previous boot's alive stamp; a restart in the same boot keeps the timeline; the
        tunnels milestone; the first answers of the channels and of the pair; VPN-OWN-491 once; both twins alike
  TG-3  the boot notice is not kept when the 380 notice of this boot is in the ring; a daemon started late (an enable) says no 491
  TG-4  the alive stamp: only with the mode on and a synchronised clock, then every ALIVE_EVERY s or at an internet change (>= ALIVE_MIN)
  TG-5  core.json carries 'bt' and 'q' (RTT in whole ms, the share of failed probes in %); both twins alike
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
sys.path.insert(0, str((PKG / 'py').resolve()))
import ov_boottl as B  # noqa: E402
import ov_codes  # noqa: E402
import ov_exec  # noqa: E402
import ov_main  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')
W0 = 1800000000


def _norm(x):
    """the twins' JSON alike: an empty list / object = {} (lua-cjson cannot tell them), a null value = no key"""
    if isinstance(x, dict):
        return {k: _norm(v) for k, v in x.items() if v is not None}
    if isinstance(x, list):
        return [_norm(v) for v in x] if x else {}
    return x


def lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_tg108.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', timeout=120, env=dict(os.environ, OV_MAIN_LIB='1'))
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-2000:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


PREV = {'v': 1, 'b': 'boot-A', 'u': 5000, 'w': W0 - 400, 'net': 1}
CHANS = [{'id': 'c1', 'role': 'pair', 'carrier': 't1', 'server': 's1', 'proto': 'wg', 'ok': True},
         {'id': 'c2', 'role': 'lane', 'carrier': 'o1', 'server': 'h1', 'proto': 'ovpn', 'ok': False}]
UNIT = [
    {'op': 'new', 'a': ['boot-B', 41.7, PREV]},
    {'op': 'mark', 'a': ['tun', 70.2]}, {'op': 'mark', 'a': ['tun', 90]}, {'op': 'mark', 'a': ['bogus', 9]},
    {'op': 'observe', 'a': [CHANS, 112.9]}, {'op': 'observe', 'a': [CHANS, 113]},
    {'op': 'observe', 'a': [[dict(CHANS[1], ok=True), {'id': 'c9', 'role': 'other', 'ok': True}, 'junk'], 130]},
    {'op': 'state'},
    {'op': 'clean', 'a': [{'v': 1, 'b': 'boot-B', 'start': 41, 'tun': 70, 'net': 112, 'prev': {'b': 'boot-A', 'u': 5000, 'w': W0 - 400, 'net': 1},
                           'ch': {'c1': {'u': 112, 'r': 'pair', 't': 't1', 's': 's1', 'p': 'wg'}, 'bad': {'u': 'x', 'r': 'pair'},
                                  'c3': {'u': 5, 'r': 'nope'}}}, 'boot-B']},
    {'op': 'clean', 'a': [{'v': 1, 'b': 'boot-A', 'start': 41}, 'boot-B']},
    {'op': 'clean', 'a': [{'v': 2, 'b': 'boot-B', 'start': 41}, 'boot-B']},
    {'op': 'new', 'a': ['boot-B', 3, dict(PREV, b='boot-B')]},
    {'op': 'new', 'a': ['boot-B', 3, dict(PREV, w=None)]},
    {'op': 'new', 'a': ['boot-B', 3, dict(PREV, net=True)]},
    {'op': 'alive', 'a': ['boot-B', 300.9, W0 + 0.5, True]}, {'op': 'alive', 'a': ['boot-B', 300, None, True]},
    {'op': 'alive', 'a': [None, 300, W0, False]},
    {'op': 'alive_clean', 'a': [PREV]}, {'op': 'alive_clean', 'a': [dict(PREV, v=7)]}, {'op': 'alive_clean', 'a': ['x']},
    {'op': 'due', 'a': [None, None, 5, True]}, {'op': 'due', 'a': [100, 1, 699, True]}, {'op': 'due', 'a': [100, 1, 700, True]},
    {'op': 'due', 'a': [100, 1, 150, False]}, {'op': 'due', 'a': [100, 1, 160, False]}, {'op': 'due', 'a': [100, 1, 50, True]},
]


def unit_py(steps):
    r, bt = [], None
    for s in steps:
        a = s.get('a') or []
        op = s['op']
        if op == 'new':
            bt = B.new(*a)
            r.append(json.loads(json.dumps(bt)))
        elif op == 'clean':
            x = B.clean(*a)
            r.append(x)
            bt = x or bt
        elif op == 'mark':
            r.append(B.mark(bt, *a))
        elif op == 'observe':
            r.append(B.observe(bt, *a))
        elif op == 'state':
            r.append(json.loads(json.dumps(bt)))
        elif op == 'alive':
            r.append(B.alive(*a))
        elif op == 'alive_clean':
            r.append(B.alive_clean(*a))
        elif op == 'due':
            r.append(B.alive_due(*a))
    return r


class Unit(unittest.TestCase):
    def test_reference_answers(self):
        r = unit_py(UNIT)
        self.assertEqual(r[0], {'v': 1, 'b': 'boot-B', 'start': 41, 'ch': {}, 'prev': {'b': 'boot-A', 'u': 5000, 'w': W0 - 400, 'net': 1}})
        self.assertEqual(r[1:4], [True, False, False], 'the first tunnels time only')
        self.assertEqual(r[4:7], [True, False, True])
        self.assertEqual(r[7]['net'], 112)
        self.assertEqual(r[7]['ch'], {'c1': {'u': 112, 'r': 'pair', 't': 't1', 's': 's1', 'p': 'wg'},
                                      'c2': {'u': 130, 'r': 'lane', 't': 'o1', 's': 'h1', 'p': 'ovpn'}})
        self.assertEqual(sorted(r[8]['ch']), ['c1'], 'damaged channel records go')
        self.assertEqual(r[9:11], [None, None], 'another boot / version')
        self.assertNotIn('prev', r[11], 'a stamp of the same boot is no previous boot')
        self.assertNotIn('prev', r[12], 'a stamp without a wall clock says nothing')
        self.assertNotIn('prev', r[13], 'net must be 0 / 1')
        self.assertEqual(r[14], {'v': 1, 'b': 'boot-B', 'u': 300, 'w': W0, 'net': 1})
        self.assertEqual(r[15:17], [None, None])
        self.assertEqual(r[17], {'b': 'boot-A', 'u': 5000, 'w': W0 - 400, 'net': 1})
        self.assertEqual(r[18:20], [None, None])
        self.assertEqual(r[20:], [True, False, True, False, True, True])

    @unittest.skipUnless(LUA, 'no lua5.1')
    def test_lua_twin_alike(self):
        self.assertEqual(_norm(lua({'op': 'unit', 'steps': UNIT})['r']), _norm(unit_py(UNIT)))


MODEL = {'channels': [{'id': 'c1', 'role': 'pair', 'members': ['t1'], 'active': 't1'},
                      {'id': 'c2', 'role': 'lane', 'members': ['t2'], 'active': 't2'}],
         'tunnels': [{'id': 't1', 'dev': 'ovw0', 'active': 's1', 'servers': ['s1']}, {'id': 't2', 'dev': 'ovw1', 'active': 's2', 'servers': ['s2']}],
         'servers': [], 'identities': []}
VIEW_LANE = {'wan': 'up', 'channels': {'c1': {'carrier': 't1', 'members': ['t1'], 'ok': False}, 'c2': {'carrier': 't2', 'members': ['t2'], 'ok': True}},
             'tunnels': {'t1': {'server': 's1', 'proto': 'wg'}, 't2': {'server': 's2', 'proto': 'wg'}}}
VIEW_ALL = {'wan': 'up', 'channels': {'c1': {'carrier': 't1', 'members': ['t1'], 'ok': True}, 'c2': {'carrier': 't2', 'members': ['t2'], 'ok': True}},
            'tunnels': {'t1': {'server': 's1', 'proto': 'wg'}, 't2': {'server': 's2', 'proto': 'wg'}}}


def setup_dirs(t, mode='on', alive=PREV, ring=None, synced=True, ctl=None):
    d = tempfile.mkdtemp()
    t.addCleanup(shutil.rmtree, d, True)
    conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
    os.makedirs(conf)
    os.makedirs(ram)
    if mode:
        Path(conf, 'mode.json').write_text(json.dumps({'mode': mode}), encoding='utf-8')
    if alive:
        Path(conf, 'alive.json').write_text(json.dumps(alive), encoding='utf-8')
    if ring:
        Path(ram, 'notices.json').write_text(json.dumps(ring), encoding='utf-8')
    if synced:
        Path(ram, 'clock-synced').write_text('', encoding='utf-8')
    if ctl:
        Path(ram, 'ctl.json').write_text(json.dumps(ctl), encoding='utf-8')
    return conf, ram


def run_py(conf, ram, case):
    said = []
    app = ov_main.App(conf, ram, out=said.append)
    clock = {'now': case.get('now', 100), 'wall': case.get('wall', W0)}
    app.ctx.clock = lambda: clock['now']
    app.ctx.wall = lambda: clock['wall']
    app.ctx.boot_id = lambda: case['boot']
    if case.get('nosync'):
        app.clock_synced = lambda: False  # no chronyc in the test image = a plausible clock
    r = []
    app.bt_start()
    r.append(json.loads(json.dumps(app._bt)))
    if case.get('again'):
        app._bt = None
        app.bt_start()
        r.append(json.loads(json.dumps(app._bt)))
    for st in case.get('steps') or []:
        clock['now'] = st['now']
        if st.get('mark'):
            r.append(app.bt_mark(st['mark']))
        if st.get('view'):
            r.append(app.bt_observe(case['model'], st['view'], st['now']))
        if st.get('alive'):
            clock['wall'] = st.get('wall', clock['wall'])
            r.append(app.alive_stamp(st['now']))
    core = app.core_build(clock['now'])
    return {'r': r, 'said': said, 'bt': app._bt, 'core_bt': core.get('bt'), 'core_q': core['q']}


def codes_said(said):
    return [ln.split(' ')[0] for ln in said]


class App(unittest.TestCase):
    CASE = {'boot': 'boot-B', 'now': 40.3, 'model': MODEL, 'again': True,
            'steps': [{'now': 70, 'mark': 'tun'}, {'now': 95, 'view': VIEW_LANE}, {'now': 112.4, 'view': VIEW_ALL},
                      {'now': 113, 'view': VIEW_ALL}]}

    def both(self, case, **kw):
        conf, ram = setup_dirs(self, **kw)
        py = run_py(conf, ram, case)
        ring = ov_exec.read_json(os.path.join(ram, 'notices.json'))
        alive = ov_exec.read_json(os.path.join(conf, 'alive.json'))
        lu = None
        if LUA:
            conf2, ram2 = setup_dirs(self, **kw)
            lu = lua(dict(case, op='boot', conf=conf2, ram=ram2))
            self.assertEqual(_norm(lu['r']), _norm(py['r']))
            self.assertEqual(codes_said(lu['said']), codes_said(py['said']))
            self.assertEqual(_norm(lu['bt']), _norm(py['bt']))
            self.assertEqual(_norm(lu['core_bt']), _norm(py['core_bt']))
            self.assertEqual(_norm(lu['core_q']), _norm(py['core_q']))
            ring2 = ov_exec.read_json(os.path.join(ram2, 'notices.json'))
            self.assertEqual([(x['kind'], x.get('b')) for x in (ring2 or {}).get('items') or []],
                             [(x['kind'], x.get('b')) for x in (ring or {}).get('items') or []])
            self.assertEqual(_norm(ov_exec.read_json(os.path.join(conf2, 'alive.json'))), _norm(alive))
        return py, ring, alive

    def test_the_boot_timeline_and_the_boot_notice(self):
        py, ring, _ = self.both(self.CASE)
        self.assertEqual(py['r'][0], {'v': 1, 'b': 'boot-B', 'start': 40, 'ch': {}, 'prev': {'b': 'boot-A', 'u': 5000, 'w': W0 - 400, 'net': 1}})
        self.assertEqual(py['r'][1], py['r'][0], 'a daemon restart in the same boot keeps the timeline')
        self.assertEqual(py['r'][2:], [True, True, True, False])
        self.assertEqual(py['bt']['tun'], 70)
        self.assertEqual(py['bt']['net'], 112)
        self.assertEqual(py['bt']['ch']['c2'], {'u': 95, 'r': 'lane', 't': 't2', 's': 's2', 'p': 'wg'})
        self.assertEqual(codes_said(py['said']).count(C('OWN-BOOT-ONLINE')), 1)
        self.assertIn('after=112', [ln for ln in py['said'] if ln.startswith(C('OWN-BOOT-ONLINE'))][0])
        self.assertEqual([(x['kind'], x['key'], x.get('b')) for x in ring['items']], [('boot', 'OWN-BOOT-ONLINE', 'boot-B')])
        self.assertEqual(py['core_bt'], py['bt'], 'the core snapshot publishes the timeline')

    def test_no_boot_notice_after_the_power_cut_notice_of_the_same_boot(self):
        ring = {'v': 1, 'n': 3, 'last': {}, 'items': [{'n': 3, 't': 1, 'kind': 'power-cut', 'code': C('OWN-TRANS-POWERCUT'),
                                                       'key': 'OWN-TRANS-POWERCUT', 'reason': 'continue', 'b': 'boot-B'}]}
        _, got, _ = self.both(self.CASE, ring=ring)
        self.assertEqual([x['kind'] for x in got['items']], ['power-cut'])
        ring['items'][0]['b'] = 'boot-A'  # a cut of an earlier boot does not hold it
        _, got, _ = self.both(self.CASE, ring=ring)
        self.assertEqual([x['kind'] for x in got['items']], ['power-cut', 'boot'])

    def test_a_late_daemon_says_no_boot_notice(self):
        case = dict(self.CASE, now=900, steps=[{'now': 950, 'view': VIEW_ALL}])
        py, ring, _ = self.both(case)
        self.assertEqual(py['bt']['net'], 950)
        self.assertNotIn(C('OWN-BOOT-ONLINE'), codes_said(py['said']))
        self.assertIsNone(ring)

    def test_the_power_cut_notice_carries_the_boot(self):
        conf, ram = setup_dirs(self)
        app = ov_main.App(conf, ram, out=lambda l: None)
        app.ctx.boot_id = lambda: 'boot-B'
        self.assertEqual(app.notice(C('OWN-TRANS-POWERCUT'), [['kind', 'switch'], ['action', 'continue']]), 'power-cut')
        self.assertEqual(ov_exec.read_json(os.path.join(ram, 'notices.json'))['items'][0]['b'], 'boot-B')
        self.assertEqual(app.notice(C('OWN-ALL-DEAD'), [['tunnel', 't1']]), 'all-dead')
        self.assertNotIn('b', ov_exec.read_json(os.path.join(ram, 'notices.json'))['items'][1], 'other kinds stay as they were')

    def test_the_alive_stamp(self):
        case = {'boot': 'boot-B', 'now': 40, 'model': MODEL, 'wall': W0,
                'steps': [{'now': 112, 'view': VIEW_ALL}, {'now': 113, 'alive': True, 'wall': W0 + 73},
                          {'now': 200, 'alive': True, 'wall': W0 + 160}, {'now': 300, 'view': VIEW_LANE},
                          {'now': 301, 'alive': True, 'wall': W0 + 261}, {'now': 900, 'alive': True, 'wall': W0 + 860},
                          {'now': 902, 'alive': True, 'wall': W0 + 862}]}
        py, _, alive = self.both(case)
        # observe (first answers) / first stamp / 87 s later: not due / nothing new / the internet went: stamped / 599 s: not due / 601 s
        self.assertEqual(py['r'], [py['r'][0], True, True, False, False, True, False, True])
        self.assertEqual(alive, {'v': 1, 'b': 'boot-B', 'u': 902, 'w': W0 + 862, 'net': 0})

    def test_no_stamp_without_the_mode_or_the_clock(self):
        case = {'boot': 'boot-B', 'now': 40, 'model': MODEL, 'steps': [{'now': 113, 'alive': True}]}
        for c, kw in ((case, {'mode': 'off'}), (dict(case, nosync=True), {'synced': False})):
            py, _, alive = self.both(c, alive=None, **kw)
            self.assertEqual(py['r'][-1], False, kw)
            self.assertIsNone(alive, kw)

    def test_the_core_quality(self):
        ctl = {'stats': {'t1': {'ring': '1101', 'rtt': 41.6, 'ok_since': 3}, 't2': {'ring': '', 'rtt': None}, 'o1': {'ring': '0000'}}}
        py, _, _ = self.both({'boot': 'boot-B', 'now': 40, 'model': MODEL}, ctl=ctl)
        self.assertEqual(py['core_q'], {'t1': {'rtt': 42, 'loss': 25}, 't2': {}, 'o1': {'loss': 100}})


class Codes(unittest.TestCase):
    def test_the_boot_notice_code(self):
        c = C('OWN-BOOT-ONLINE')
        self.assertEqual((c, ov_codes.CODES[c]['number'], ov_codes.CODES[c]['class']), ('VPN-OWN-491', '005-015-491', 'info'))
        self.assertEqual(ov_main.App.notice_kind(c, [['after', 112]]), ('boot', None))
        self.assertIn('boot', ov_main.App.TIMELINE_KINDS)

    def test_the_files_are_classified(self):
        self.assertIn('alive.json', ov_exec.TWIN_PLAIN)
        self.assertIn('boottl.json', ov_exec.TWIN_PLAIN)


if __name__ == '__main__':
    unittest.main()
