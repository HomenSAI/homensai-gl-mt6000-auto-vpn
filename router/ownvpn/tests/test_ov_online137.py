# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a13-137 stage 5 «ИНТЕРНЕТ ВСЕГДА» (owner 13.12.2026, private/fix-a1270/DESIGN-ALWAYS-ONLINE-137.ru.md): the readiness map (ov_online)
  O-1  the pure map: the cadence (full first, light after «yes», full at once after a light miss), yes / unsure / no, DEAD_N, freshness,
       a new measurement identity starts anew, an older result never overwrites a newer one, the sweep circle, the view - both twins equal
  O-2  ov_ctl._fresh_answer: a probe stamped by the map moves the LAN only with `ready` a number (a fresh «yes»); a ping is a hint
  O-3  the daemon (App.judge_tick + App.online_tick, both twins step by step): the carrier and the reserve checked by the cadence even
       while their ping answers, the light circle, the miss -> full at once, the OpenVPN device, the WAN down clears, DEAD_N active
       failures make a pinging carrier dead (judged dead-active)
  O-4  the settings: the defaults 5 / 15 / 30 / 120 s in both daemons, the bounds, the product UCI <key>_s
  O-5  the core state: `ready` + servers[].facts.sites (both twins: test_ov_core137 K-1 carries a map in every fixture)"""
import copy
import re
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_ctl  # noqa: E402
import ov_judge  # noqa: E402
import ov_online as OL  # noqa: E402

LUA = shutil.which('lua5.1') or shutil.which('lua')
ALL_OK = '\n'.join('W %s %s' % (s[0], s[2]) for s in ov_judge.SITES)
ALL_NET = '\n'.join('W %s 000' % s[0] for s in ov_judge.SITES)


def norm(x):
    """cjson writes an empty Lua table as {} and drops nil fields: compare without None fields; 1.0 == 1"""
    if isinstance(x, dict):
        return {k: norm(v) for k, v in x.items() if v is not None} or []
    if isinstance(x, list):
        return [norm(v) for v in x] if x else []
    if isinstance(x, float) and x == int(x):
        return int(x)
    return x


def run_lua(case, env=None):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_online137.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True,
                       text=True, encoding='utf-8', timeout=120, env=dict(os.environ, OV_MAIN_LIB='1', **(env or {})))
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-2000:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


OPS = [
    ['due', 't1', 'i1', 'carrier', 0],
    ['started', 't1', 't1', 's1', 'i1', 0, 'carrier'],
    ['note', 't1', 't1', 's1', 'i1', 'full', {'ok': 4, 'net': 0, 'asked': 6}, None, 0],
    ['due', 't1', 'i1', 'carrier', 3], ['due', 't1', 'i1', 'carrier', 5], ['due', 't1', 'i1', 'reserve', 5],
    ['due', 't1', 'i1', 'reserve', 15],
    ['light_site', 't1'], ['light_site', 't1'],
    ['started', 't1', 't1', 's1', 'i1', 5, 'carrier'],
    ['note', 't1', 't1', 's1', 'i1', 'light', {'ok': 0, 'net': 1, 'asked': 1}, None, 5],
    ['due', 't1', 'i1', 'carrier', 5.5],
    ['fresh', 't1', 'i1', 6],
    ['stamp', {'t1': {'ok': True}, 't2': {'ok': True}}, {'t1': 'i1'}, 6],
    ['started', 't1', 't1', 's1', 'i1', 6, 'carrier'],
    ['due', 't1', 'i1', 'carrier', 6.5],
    ['note', 't1', 't1', 's1', 'i1', 'full', {'ok': 0, 'net': 6, 'asked': 6}, 0, 6], ['dead', 't1', 'i1'],
    ['note', 't1', 't1', 's1', 'i1', 'full', {'ok': 0, 'net': 6, 'asked': 6}, 0, 7], ['dead', 't1', 'i1'],
    ['stamp', {'t1': {'ok': True, 'passive': True, 'nocap': True}}, {'t1': 'i1'}, 8],
    ['note', 't1', 't1', 's1', 'i1', 'full', {'ok': 6, 'net': 0, 'asked': 6}, None, 1],  # older than the last: ignored
    ['dead', 't1', 'i1'],
    ['note', 't1', 't1', 's1', 'i1', 'full', {'ok': 0, 'net': 6, 'asked': 6}, 50000, 8],  # data arrives: still «no» (F2), one more needed
    ['dead', 't1', 'i1'],
    ['note', 't1', 't1', 's1', 'i1', 'full', {'ok': 2, 'net': 4, 'asked': 6}, 0, 9],  # partial: unsure
    ['note', 't1', 't1', 's2', 'i2', 'full', {'ok': 6, 'net': 0, 'asked': 6}, None, 10],  # a new identity: a new entry
    ['fresh', 't1', 'i1', 11], ['fresh', 't1', 'i2', 11], ['fresh', 't1', 'i2', 130], ['fresh', 't1', 'i2', 131],
    ['note', 't2', 't2', 's3', 'j1', 'full', None, None, 10],  # an incomplete check: nothing learned
    ['note', 't2', 't2', 's3', 'j1', 'light', {'ok': 1, 'net': 0, 'asked': 1}, None, 11],
    ['sweep_pick', [{'server': 'a'}, {'server': 'b'}], 0], ['sweep_pick', [{'server': 'a'}, {'server': 'b'}], 10],
    ['sweep_pick', [{'server': 'a'}, {'server': 'b'}], 30], ['sweep_pick', [{'server': 'a'}, {'server': 'b'}], 61],
    ['sweep_pick', [], 200],
    ['view', 12], ['prune', ['t2']], ['view', 12], ['wan_down'], ['view', 12],
    ['cfg', {'online_carrier': 1, 'online_reserve': 20, 'online_sweep': 'x', 'online_fresh': 60.5}],
    ['cfg', {'online_carrier': 300, 'online_reserve': 900, 'online_sweep': 3600, 'online_fresh': 30, 'online_strict': 1}],
    ['cfg', {'online_strict': 2}], ['cfg', {'online_strict': True}],
    # R4-4 (Codex 6.3 r4 №4): checked as a reserve 1 s ago, now the carrier = the full judge at once; as a reserve: not due
    ['started', 't9', 't9', 's9', 'k9', 0, 'reserve'], ['due', 't9', 'k9', 'carrier', 1], ['due', 't9', 'k9', 'reserve', 1],
    # R5 (Codex 6.3 r5 №4): carrier -> reserve -> carrier before the next check = a new carrier again
    ['started', 't8', 't8', 's8', 'k8', 0, 'carrier'], ['due', 't8', 'k8', 'reserve', 1], ['due', 't8', 'k8', 'carrier', 2],
    # R6 (Codex 6.3 r6 №5): the same while an urgent check is due (a light miss), then the urgent one ends without a start
    ['started', 't7', 't7', 's7', 'k7', 0, 'carrier'],
    ['note', 't7', 't7', 's7', 'k7', 'light', {'ok': 0, 'net': 1, 'asked': 1}, None, 0],
    ['due', 't7', 'k7', 'reserve', 1],
    ['note', 't7', 't7', 's7', 'k7', 'full', {'ok': 6, 'net': 0, 'asked': 6}, None, 1],
    ['due', 't7', 'k7', 'carrier', 2],
]


def run_py_ops(ops):
    m = OL.new()
    c = OL.cfg({})
    out = []
    for op in ops:
        f, a = op[0], copy.deepcopy(op[1:])
        if f == 'due':
            r = OL.due(m, a[0], a[1], a[2], a[3], c)
        elif f == 'started':
            OL.started(m, *a)
            r = None
        elif f == 'note':
            r = OL.note(m, *a)
        elif f == 'light_site':
            r = OL.light_site(m, a[0])
        elif f == 'fresh':
            r = OL.fresh(m, a[0], a[1], a[2], c)
        elif f == 'dead':
            r = OL.dead(m, a[0], a[1])
        elif f == 'stamp':
            r = OL.stamp(a[0], m, a[1], a[2], c)
        elif f == 'sweep_pick':
            r = OL.sweep_pick(m, a[0], a[1], c)
        elif f == 'view':
            r = OL.view(m, a[0], c)
        elif f == 'prune':
            OL.prune(m, a[0])
            r = None
        elif f == 'wan_down':
            OL.wan_down(m)
            r = None
        elif f == 'cfg':
            r = OL.cfg(a[0])
        out.append(json.loads(json.dumps(r)))
    return out


class StaleNo(unittest.TestCase):
    """a13-149 (Codex r5 #13): a confirmed «no» counts only while the checks go on"""
    def test_stale_no(self):
        c = OL.cfg({})
        bad = {'ok': 0, 'net': 6, 'asked': 6}
        ops = [['note', 't1', 't1', 's1', 'i1', 'full', bad, 0, 0], ['note', 't1', 't1', 's1', 'i1', 'full', bad, 0, 10]]
        m = OL.new()
        for o in ops:
            OL.note(m, *o[1:])
        pr = {'t1': {'ok': True}}
        self.assertEqual(OL.stamp(pr, m, {'t1': 'i1'}, 20, c)['t1'], {'ok': False, 'ready': False, 'judged': 'dead-active', 'dead': True, 'noyes': 20.0})
        self.assertEqual(OL.stamp(pr, m, {'t1': 'i1'}, 10 + c['online_fresh'] + 1, c)['t1'], {'ok': True, 'ready': False})
        if LUA:
            src = ('package.path=arg[1].."/?.lua;"..package.path;local O=require("ov_online");local c=O.cfg({});local m=O.new();'
                   'local b={ok=0,net=6,asked=6};O.note(m,"t1","t1","s1","i1","full",b,0,0);O.note(m,"t1","t1","s1","i1","full",b,0,10);'
                   'local function f(t) local q=O.stamp({t1={ok=true}},m,{t1="i1"},t,c).t1;return tostring(q.ok)..tostring(q.dead) end;'
                   'print(f(20).." "..f(10+c.online_fresh+1))')
            r = subprocess.run([LUA, '-', str(LIBLUA)], input=src, capture_output=True, text=True, timeout=30)
            self.assertEqual(r.stdout.strip(), 'falsetrue truenil', r.stderr)


class Pure(unittest.TestCase):
    """O-1"""

    def test_cadence_and_states(self):
        r = run_py_ops(OPS)
        self.assertEqual(r[0], 'full')  # never checked: the full judge first
        self.assertEqual(r[2], 'yes')
        self.assertEqual(r[3:7], [None, 'light', None, 'light'])
        self.assertEqual(r[-10:-8], ['full', None])  # R4-4: a new carrier at once
        self.assertEqual(r[-7:-5], [None, 'full'])  # R5: carrier -> reserve -> carrier
        self.assertEqual((r[-3], r[-1]), ('full', 'full'))  # R6: urgent as a reserve, answered, a carrier again = at once  # carrier every 5 s, reserve every 15 s, light after «yes»
        self.assertEqual(r[7:9], [0, 1])  # the light circle
        self.assertEqual(r[10], 'unsure')  # a light miss
        self.assertEqual(r[11], 'full')  # ... the full judge at once
        self.assertIsNone(r[12])  # the latest answer is not «yes»: no move
        self.assertEqual(r[13], {'t1': {'ok': True, 'ready': False, 'noyes': 1.0}, 't2': {'ok': True, 'ready': False}})  # a13-145: 1 s without a site
        self.assertIsNone(r[15])  # the urgent check started: not due again at once
        self.assertEqual((r[16], r[17], r[18], r[19]), ('no', False, 'no', True))  # DEAD_N = 2 active failures
        self.assertEqual(r[20], {'t1': {'ok': False, 'ready': False, 'judged': 'dead-active', 'dead': True, 'noyes': 3.0}})  # the ping / traffic «ok» loses
        self.assertEqual((r[21], r[22]), ('no', True))  # an older result is ignored
        # a13-137 F2: data arriving no longer saves a tunnel through which no site opens - it only asks DEAD_N + 1 failures (3rd here)
        self.assertEqual((r[23], r[24]), ('no', True))
        self.assertEqual(r[25], 'unsure')
        self.assertEqual(r[26], 'yes')  # a new server on the tunnel: its own entry
        self.assertEqual((r[27], r[28], r[29], r[30]), (None, 1, 120, None))  # fresh <= online_fresh from the START
        self.assertEqual((r[31], r[32]), ('unchecked', 'yes'))
        self.assertEqual(r[33:38], [{'server': 'a'}, None, {'server': 'b'}, {'server': 'a'}, None])
        self.assertEqual([x['key'] for x in r[38]['items']], ['t1', 't2'])
        self.assertEqual([x['key'] for x in r[40]['items']], ['t2'])
        self.assertEqual(r[42]['items'], [])
        self.assertEqual(r[43], {'online_carrier': 5, 'online_reserve': 20, 'online_sweep': 30, 'online_fresh': 120, 'online_strict': 0})
        self.assertEqual(r[44], {'online_carrier': 300, 'online_reserve': 900, 'online_sweep': 3600, 'online_fresh': 30,
                                 'online_strict': 1})
        self.assertEqual((r[38]['strict'], r[38]['sweep_active']), (0, False))
        self.assertEqual((r[45]['online_strict'], r[46]['online_strict']), (0, 0))  # out of bounds / a bool = the default  # owner 13.12: the sweep is shown as not active yet

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_twins_equal(self):
        self.assertEqual(norm(run_py_ops(OPS)), norm(run_lua({'op': 'pure', 'ops': OPS})))


FRESH = [[{'t': {'ok': True}}, 't'], [{'t': {'ok': True, 'ready': False}}, 't'], [{'t': {'ok': True, 'ready': 3.5}}, 't'],
         [{'t': {'ok': True, 'ready': 0}}, 't'], [{'t': {'ok': True, 'ready': True}}, 't'],
         [{'t': {'ok': True, 'ready': 3.5, 'passive': True}}, 't'],
         [{'t': {'ok': True, 'ready': 3.5, 'judged': 'sites', 'web_age': 9}}, 't'],
         [{'t': {'ok': True, 'ready': 3.5, 'judged': 'sites', 'web_age': 2}}, 't'], [{}, 't']]


class Gate(unittest.TestCase):
    """O-2"""

    def test_fresh_answer(self):
        got = [ov_ctl._fresh_answer(json.loads(json.dumps(p)), m) for p, m in FRESH]
        # a13-137 F4: the map's fresh «yes» (ready a number) is sufficient - a passive member and an old judge result with it move
        self.assertEqual(got, [True, False, True, True, False, True, True, True, True])
        if LUA:
            self.assertEqual(run_lua({'op': 'fresh', 'cases': FRESH}), got)


MODEL = {'tunnels': [{'id': 't1', 'active': 's1'}, {'id': 't2', 'active': 's2'}]}
ITEMS = [['t1', 'ovw1'], ['t2', 'ovw2']]


def kp(rx1=1000, rx2=1000, i1='I1', i2='I2'):
    return {'t1': ['P1', rx1, i1], 't2': ['P2', rx2, i2]}


def step(now, **k):
    s = {'now': now, 'items': ITEMS, 'kp': kp(), 'carriers': ['t1'], 'model': MODEL,
         'probes': {'t1': {'ok': True, 'gen': 0}, 't2': {'ok': True, 'gen': 0}}}
    s.update(k)
    return s


STEPS = [
    step(0, ovdevs={'v1': 'ovo1'}, probes={'t1': {'ok': True, 'gen': 0}, 't2': {'ok': True, 'gen': 0}, 'v1': {'ok': True}}),
    step(1, ovdevs={'v1': 'ovo1'}, write=[{'tid': 't1', 'text': ALL_OK}, {'tid': 't2', 'text': ALL_NET}, {'tid': 'v1', 'text': ALL_OK}],
         probes={'t1': {'ok': True, 'gen': 0}, 't2': {'ok': True, 'gen': 0}, 'v1': {'ok': True}}),
    step(3),
    step(6),
    step(7, write=[{'tid': 't1', 'text': 'W nmcheck.gnome.org 000'}]),
    step(8, write=[{'tid': 't1', 'text': ALL_OK}]),
    step(16),
    step(17, write=[{'tid': 't2', 'text': ALL_NET}]),
    step(18, kp=kp(i1='I1b')),  # the carrier's server changed: its entry starts anew
    step(19, wan_down=True),
    step(20),
]


def run_py_app(steps):
    import ov_main
    d = tempfile.mkdtemp()
    try:
        os.makedirs(os.path.join(d, 'ram'), exist_ok=True)
        app = ov_main.App(os.path.join(d, 'conf'), os.path.join(d, 'ram'), out=lambda line: None)
        app.say = lambda code, fields=None: None
        started = []
        app.ctx.run = lambda argv, stdin=None, **k: started.append(stdin) or (0, '', '')
        rows = []
        for st in steps:
            del started[:]
            for w in st.get('write') or []:
                job = app.__dict__.get('_ojob', {}).get(w['tid'])
                if job:
                    with open(job['path'], 'w') as f:
                        f.write(w['text'])
            items = [(t, dv, 1, ['1.1.1.1']) for t, dv in st['items']]
            kps = {t: {'pub': x[0], 'rx': x[1], 'idn': x[2]} for t, x in st['kp'].items()}
            probes = app.judge_tick(json.loads(json.dumps(st['probes'])), items, {'tunnels': {}}, kps, st['now'], bool(st.get('wan_down')),
                                    set(st['carriers']), set())
            res = app.online_tick(probes, items, kps, st['now'], bool(st.get('wan_down')), set(st['carriers']), st.get('ovdevs') or {},
                                  st['model'], st.get('st'))
            view = OL.view(app._omap, st['now'], OL.cfg(app.settings))
            rows.append({'probes': {t: [p.get('ok') is True, p.get('ready'), p.get('judged')] for t, p in res.items()},
                         'started': ['%s:%s' % (s.split('if!')[1][:4], 'L' if s.count('reply=$(dig') == 1 else 'F') for s in started] or None,
                         'jobs': sorted(app.__dict__.get('_ojob') or {}) or None,
                         'map': [[x['key'], x['state'], x['why'], x['kind']] for x in view['items']] or None,
                         # a13-142 F1: the checks started with a recent address of a site (the DNS failure path of ov_judge.web_script)
                         'cached': [s.split('if!')[1][:4] for s in started if re.search(r"ip='[0-9]", s)] or None})
        return rows, d
    except Exception:
        shutil.rmtree(d, True)
        raise


class Daemon(unittest.TestCase):
    """O-3"""

    def both(self, steps):
        rows, d = run_py_app(steps)
        self.addCleanup(shutil.rmtree, d, True)
        if LUA:
            d2 = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, d2, True)
            os.makedirs(os.path.join(d2, 'ram'), exist_ok=True)
            lua = run_lua({'op': 'app', 'conf': os.path.join(d2, 'conf'), 'ram': os.path.join(d2, 'ram'), 'steps': steps})
            self.assertEqual(norm(rows), norm(lua))
        return rows, d

    def test_live_snapshot_matches_peer139(self):
        import ov_main
        import test_ov_core137 as fixtures
        app = object.__new__(ov_main.App)
        tunnel = {'id': 't1', 'active': 's1'}
        server = {'id': 's1', 'pub': 'P', 'host': 'example.org', 'port': 1234}
        model = {'servers': [server], 'tunnels': [tunnel]}
        app.model = lambda: model
        app.settings = {}
        app._ovacct = {'test': {'until': 1050}}
        app._ovacct_key = lambda tid: 'test'
        for age, restart, expected in ((10, False, 'alive'), (121, False, 'unchecked'), (5, True, 'unchecked')):
            inp = fixtures.variant('changed')
            st = inp['st']
            st['ovpn']['v1'].update(verdict='dead', code='VPN-OWN-126')
            app.status_table = lambda: st
            app.state_inputs = lambda *args: inp
            app._omap = OL.new()
            key = app.judge_idn(tunnel, server, st['ctl'])
            OL.note(app._omap, 't1', 't1', 's1', key, 'full', {'asked': 6, 'ok': 6, 'net': 0}, None, 1000-age)
            inp['ready'] = OL.view(app._omap, 1000, OL.cfg(app.settings))
            if restart:
                st['ctl']['restarts'] = {'t1': 999}
            if LUA:
                result = run_lua({'op': 'snapshot139', 'inp': inp, 'model': model, 'omap': app._omap})
                self.assertEqual(result, [expected, 51, expected == 'alive'])
            out = app.state_build('daemon')
            self.assertEqual(out['pair']['carrier']['state'], expected)
            self.assertEqual(out['ready']['items'][0]['fresh'], expected == 'alive')
            self.assertEqual(out['detail']['ovpn']['v1']['auth_wait_s'], 51)
            self.assertEqual(st['ctl']['good']['t1'], 's2')

    def test_saturated_carriers_leave_room_for_reserve(self):
        ids = ['t1', 't2', 't3', 't4', 't5']
        steps = [step(i, items=[[k, 'ovw' + k[1:]] for k in ids],
                      kp={k: ['P' + k, 1000, 'I' + k] for k in ids}, carriers=ids[:4],
                      model={'tunnels': [{'id': k, 'active': 's' + k[1:]} for k in ids]},
                      probes={k: {'ok': True, 'gen': 0} for k in ids},
                      write=[{'tid': k, 'text': ALL_NET} for k in ids[:4] if i and i % 5 == 0]
                      + [{'tid': 't5', 'text': ALL_OK}]) for i in range(16)]
        rows, _ = self.both(steps)
        self.assertTrue(any(row['probes']['t5'][1] is not False for row in rows))
        self.assertTrue(all(len(row['jobs'] or []) <= OL.JOBS for row in rows))

    def test_cadence_through_the_daemon(self):
        rows, d = self.both(STEPS)
        r0, r1, r3, r4, r5 = rows[0], rows[1], rows[3], rows[4], rows[5]
        self.assertEqual(r0['started'], ['ovw1:F', 'ovw2:F', 'ovo1:F'])  # the carrier first; every kept-up tunnel even while it pings
        self.assertEqual(r0['probes']['t1'], [True, False, None])  # pinging, no map yet: no move onto it
        self.assertEqual(r1['probes']['t1'], [True, 1.0, None])  # a fresh «yes» (1 s from the check's start)
        self.assertEqual(r1['probes']['v1'], [True, 1.0, None])  # the OpenVPN device too
        self.assertEqual(r1['probes']['t2'][1], False)  # every site failed: no «yes»
        self.assertIn(['t2', 'no', 'sites-none', 'full'], r1['map'])  # a13-137 F2: no site opened = a failure, RX window or not
        self.assertIsNone(rows[2]['started'])
        self.assertEqual(r3['started'], ['ovw1:L'])  # 5 s: a light site on the carrier (the reserve: 15 s)
        self.assertEqual(r4['probes']['t1'], [True, False, None])  # a light miss: no «yes» now
        self.assertEqual(r4['started'], ['ovw1:F'])  # ... the full judge at once
        self.assertEqual(r5['probes']['t1'], [True, 1.0, None])
        self.assertEqual(rows[6]['started'], ['ovw1:L', 'ovw2:F'])  # the reserve after 15 s (full: its last answer was not «yes»)
        self.assertIn(['t2', 'no', 'sites', 'full'], rows[7]['map'])  # the RX window is known now: every site failed = «no» (2 of 2)
        self.assertEqual(rows[7]['probes']['t2'], [False, False, 'dead-active'])  # a13-137 F2: two in a row, whatever the ping
        self.assertEqual(rows[8]['probes']['t1'], [True, False, None])  # a new server: unchecked, no move until checked
        self.assertIn('ovw1:F', rows[8]['started'])
        self.assertIsNone(rows[9]['jobs'])  # the WAN down: nothing runs, the map starts anew
        self.assertIsNone(rows[9]['map'])
        self.assertIsNone(rows[9]['started'])
        self.assertEqual(rows[10]['started'], ['ovw1:F', 'ovw2:F'])
        with open(os.path.join(d, 'ram', 'ready.json')) as f:
            self.assertEqual(json.load(f)['fresh_s'], 120)

    def test_two_active_failures_kill_a_pinging_carrier(self):
        steps = [step(0), step(6, write=[{'tid': 't1', 'text': ALL_NET}]), step(7), step(11, write=[{'tid': 't1', 'text': ALL_NET}]),
                 step(12), step(16, write=[{'tid': 't1', 'text': ALL_OK}])]
        rows, _d = self.both(steps)
        self.assertEqual(rows[1]['probes']['t1'], [True, False, None])  # 1 of 2
        self.assertEqual(rows[3]['probes']['t1'], [False, False, 'dead-active'])  # 2 of 2: dead whatever the ping says
        self.assertEqual(rows[4]['probes']['t1'], [False, False, 'dead-active'])
        self.assertEqual(rows[5]['probes']['t1'], [True, 5.0, None])  # the sites answer again: alive, ready


class Settings(unittest.TestCase):
    """O-4"""

    def test_defaults_and_uci(self):
        import ov_main
        for k, v in (('online_carrier', 5), ('online_reserve', 15), ('online_sweep', 30), ('online_fresh', 120)):
            self.assertEqual(ov_main.SETTINGS[k], v)
            self.assertEqual((ov_main.MIN_SETTING[k], ov_main.MAX_SETTING[k]), OL.BOUNDS[k])
            self.assertIn(k, ov_main.App.PAGE_NUM)
            self.assertIn(k, ov_main.App.PAGE_SAVE)
            self.assertIn(k + '_s', ov_main.App.PRODUCT_UCI)
        self.assertEqual(ov_main.product_map({'online_carrier_s': '7', 'online_reserve_s': '1', 'online_fresh_s': ' 60 '}),
                         {'online_carrier': 7, 'online_reserve': 15, 'online_fresh': 60})
        # owner 13.12: online_strict 0 = move at once (the default), 1 = the strict wait; UCI homensai_vpn.main.online_strict
        self.assertEqual(ov_main.SETTINGS['online_strict'], 0)
        self.assertEqual((ov_main.MIN_SETTING['online_strict'], ov_main.MAX_SETTING['online_strict']), (0, 1))
        for k in ('PAGE_NUM', 'PAGE_SAVE', 'PRODUCT_UCI'):
            self.assertIn('online_strict', getattr(ov_main.App, k))
        self.assertIn('online_strict', ov_main.CTL_KEYS)
        self.assertEqual(ov_main.product_map({'online_strict': '1'}), {'online_strict': 1})
        self.assertEqual(ov_main.product_map({'online_strict': '2'}), {'online_strict': 0})
        self.assertEqual(ov_main.product_map({'online_strict': None}), {})

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_defaults(self):
        code = ("package.path=arg[1]..'/?.lua;'..package.path; local A=dofile(arg[1]..'/ov_main.lua'); "
                "local a=A.new(arg[2],arg[3],function() end); local s=a.settings; "
                "io.write(s.online_carrier,' ',s.online_reserve,' ',s.online_sweep,' ',s.online_fresh,' ',s.online_strict,'\\n')")
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        with open(os.path.join(d, 'x.lua'), 'w') as f:
            f.write(code)
        r = subprocess.run([LUA, os.path.join(d, 'x.lua'), str(LIBLUA), os.path.join(d, 'conf'), os.path.join(d, 'ram')], capture_output=True,
                           text=True, timeout=60, env=dict(os.environ, OV_MAIN_LIB='1'))
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        self.assertEqual(r.stdout.split(), ['5', '15', '30', '120', '0'])


if __name__ == '__main__':
    unittest.main()
