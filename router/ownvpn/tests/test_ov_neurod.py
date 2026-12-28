# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a13-158 neuro, the daemon side (ov_neurod): a check's forecast is taken before its answer, the net learns only from a known answer that
was not made on the stand (lab), the two copies survive a restart, a damaged copy is not taken, a fault inside never raises. Both twins."""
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
sys.path.insert(0, str(PKG / 'py'))
import ov_neurod as D  # noqa: E402

LUA, START = shutil.which('lua5.1'), D.START


ENV = {}


class App:
    settings = {}

    def __init__(self, conf, ram):
        self.conf, self.ram = conf, ram
        self.ctx = type('Ctx', (), {'boot_id': staticmethod(lambda: ENV['boot']), 'wall': staticmethod(lambda: ENV['wall'])})

    @property
    def root(self):  # a test: a process is only noted, `proc` plays it
        return self.ram

    def self_argv(self):
        return ['me']

    def p(self, n):
        return os.path.join(self.conf, n)

    def r(self, n):
        return os.path.join(self.ram, n)


def proc(app):
    mark = app.r('neuro-save-spawned.json')
    if os.path.exists(mark):
        os.remove(mark)
        D.save_run(app)


def play(steps, conf, ram):
    ENV.update(boot='abcdef12-3456', wall=1798000000)
    app, view, D.START, hold = App(conf, ram), None, None, False  # the net of the package only where a test asks for it
    for s in steps:
        if s[0] == 'start':
            D.probe_start(app, *s[1:])
        elif s[0] == 'heard':
            D.heard(app, *s[1:])
        elif s[0] == 'end':
            D.probe_end(app, *s[1:])
        elif s[0] == 'watch':
            a = s[1]
            app._nl_obs = a['obs']
            D.watch(app, a['model'], {}, a['act'], a['probes'], a['peers'], a['wan'], a['now'])
        elif s[0] == 'save':
            D.save_run(app)
        elif s[0] == 'hold':
            hold = s[1]
        elif s[0] == 'unmark':
            os.remove(app.r('neuro-save-spawned.json'))
        elif s[0] == 'put':
            Path(app.r(s[1])).write_text(s[2])
        elif s[0] == 'adopt':
            D.adopt(app, app._neuro, dict(s[1]), s[2])
        elif s[0] == 'wall':
            ENV.update(wall=s[1], boot=s[2])
        elif s[0] == 'flush':
            D.flush(app)
        elif s[0] == 'lab':
            Path(app.r(D.LAB)).write_text('1') if s[1] else os.remove(app.r(D.LAB))
        elif s[0] == 'package':
            D.START = START
        elif s[0] == 'view':
            view = D.view(app)
        elif s[0] == 'get':
            view = D.copy_get(app)
        elif s[0] == 'give':
            view = D.copy_put(app, s[1], s[2])
        elif s[0] == 'step':
            D.copy_step(app, app._neuro, s[1])
        elif s[0] == 'unblock':
            os.remove(app.p(D.DIR))
        elif s[0] == 'reboot':  # RAM is empty after it
            for n in (D.RAM_COPY, D.SAVED, 'neuro-save-spawned.json'):
                if os.path.exists(app.r(n)):
                    os.remove(app.r(n))
            app = App(conf, ram)
        elif s[0] == 'fresh':
            app = App(conf, ram)
        if not hold:
            proc(app)
    m = getattr(app, '_neuro', None)
    b = m['brain'] if m else D.load(app)['brain']
    return {'pend': bool(m and m['pend']), 'queue': (m['q'] if m else None) or None, 'gen': b and b['gen'], 'learned': b and b['learned'],
            'student': ['%.17g' % v for v in b['student']] if b else None, 'loaded': b is not None, 'view': view,
            'mark': os.path.exists(app.r('neuro-save-spawned.json'))}


def flat(v):
    if isinstance(v, dict):
        return {k: flat(x) for k, x in v.items() if x is not None}
    if isinstance(v, list):
        return [flat(x) for x in v]
    return round(float(v), 9) if isinstance(v, (int, float)) and not isinstance(v, bool) else v  # cjson writes 14 digits


def nulls(v):
    """A record compared field by field, an unknown one included (null, never left out)."""
    if isinstance(v, dict):
        return {k: nulls(x) for k, x in v.items()}
    return flat(v)


def check(t, sid, polls, st=None, cut=False, who=None):
    """One check: polls = [(seconds after the start, handshake | None)]"""
    out = [['start', st or {}, sid, t, who]] + [['heard', hs, t + d] for d, hs in polls]
    return out + [['end', t + polls[-1][0] if polls else t, cut]]


def tick(now, ok=True, car='t1', srv='s1', proto='wg', wan=None, dead=(), do='none', ch='c1', seen=None, tx=None, hs=5, passive=False, spare=True, pair=True):
    """One tick of the daemon as ov_neurod.watch sees it."""
    chans = {'c2': {'role': 'lane', 'carrier': 't9', 'server': 's9', 'proto': 'wg', 'ok': False}}
    if pair:
        chans['c1'] = {'role': 'pair', 'carrier': car, 'server': srv, 'proto': proto, 'ok': ok}
    probes = {car: {'ok': ok, 'passive': True} if passive else {'ok': ok}, 'v1': {'ok': spare}}
    return ['watch', {'obs': {'chans': chans}, 'model': {'channels': [{'id': 'c1', 'members': ['t1', 'v1']}, {'id': 'c2', 'members': ['t9']}],
                                              'servers': [{'id': s} for s in ('s1', 's2', 's7', 's9')]},
                      'act': {'do': do, 'channel': ch, 'dead_now': [{'tunnel': t} for t in dead]}, 'probes': probes,
                      'peers': {} if seen is None else {car: {'pub': 'K', 'hs': hs, 'seen': seen, 'tx': now * 100 if tx is None else tx}},
                      'wan': wan, 'now': now}]


YES, NO = [(1, 0), (3, 1798000000)], [(1, 0), (11, 0), (22, 0)]


class Neurod(unittest.TestCase):
    def both(self, steps, ram=(), conf=None):
        """Runs the steps on each twin in its own folders; conf(dir) prepares the folder. -> the Python result"""
        res = []
        for lua in (False, True) if LUA else (False,):
            with tempfile.TemporaryDirectory() as t:
                c, r = os.path.join(t, 'conf'), os.path.join(t, 'ram')
                os.mkdir(c)
                os.mkdir(r)
                os.mkdir(os.path.join(r, 'neuro'))
                for n in ram:
                    Path(r, n).write_text('1')
                ENV.update(boot='abcdef12-3456', wall=1798000000)
                if conf:
                    conf(Path(c))
                if lua:
                    x = subprocess.run([LUA, str(HERE / 'ov_driver_neurod.lua'), str(PKG / 'lua'), c, r], input=json.dumps(steps),
                                       capture_output=True, text=True, encoding='utf-8', timeout=120)
                    self.assertEqual(x.returncode, 0, x.stderr[-3000:])
                    got = json.loads(x.stdout)
                    if (got.get('view') or {}).get('neuro') and got['view']['neuro']['log'] == {}:  # an empty list of the Lua twin
                        got['view']['neuro']['log'] = []
                    for k in ('log', 'votes') if (got.get('view') or {}).get('neuro') else ():
                        got['view']['neuro']['council'][k] = got['view']['neuro']['council'][k] or []
                else:
                    got = play(steps, c, r)
                got['files'] = sorted(os.listdir(os.path.join(c, D.DIR))) if os.path.isdir(os.path.join(c, D.DIR)) else []
                got['saved'] = {}
                for n in (x for x in got['files'] if x.startswith('brain')):
                    try:
                        got['saved'][n] = json.loads(Path(c, D.DIR, n).read_text())['brain'].get('learned')
                    except (ValueError, KeyError, TypeError):
                        got['saved'][n] = 'bad'
                got['rows'] = [json.loads(q) for q in got.pop('queue') or []]
                res.append(got)
        for x in res[1:]:
            self.assertEqual(x['student'], res[0]['student'])
            self.assertEqual(flat(x), flat(res[0]))
            self.assertEqual([nulls(r) for r in x['rows']], [nulls(r) for r in res[0]['rows']])
        res[0]['rows'] = [r for r in res[0]['rows'] if r['k'] != 'alarm']  # the net of a13-161: test_ov_council161
        return res[0]

    def test_answers_and_learning(self):
        steps = check(1000, 's1', YES) + check(1300, 's2', NO, {'loss': {'s2': [25]}, 'rank': {'s2': [1, 2, 30.0]}}) + check(1600, 's1', YES)
        a = self.both(steps)
        self.assertEqual(([r['y'] for r in a['rows']], a['learned'], a['pend']), ([1, 0, 1], 3, False))
        self.assertTrue(all(len(r['x']) == 8 and 0 < r['p']['net'] < 1 for r in a['rows']))
        self.assertLessEqual(a['rows'][1]['p']['rule'], 0.2)
        self.assertGreater(a['rows'][2]['p']['bandit'], a['rows'][1]['p']['bandit'] - 1)

    def test_no_evidence_teaches_nothing(self):
        new = self.both(check(1000, 's1', YES, cut=True))
        self.assertEqual((new['learned'], new['rows'][0].get('y')), (0, None))
        a = self.both(check(1000, 's1', [(1, None), (12, None), (22, None)]))     # only failed commands
        self.assertEqual((a['learned'], a['rows'][0].get('y'), a['rows'][0]['bad']), (0, None, 3))
        a = self.both([['start', {}, 's1', 1000], ['end', None, True], ['end', None, True]])      # warm_stop without a clock, twice
        self.assertEqual((len(a['rows']), a['learned']), (1, 0))
        a = self.both(check(1000, 's1', NO), ram=(D.LAB,))                          # the stand injects faults
        self.assertEqual((a['learned'], a['rows'][0]['lab'], a['rows'][0]['y']), (0, True, 0))

    def test_restart_and_damaged_copies(self):
        many = [s for i in range(12) for s in check(1000 + 200 * i, 's%d' % (i % 3), NO if i % 3 == 2 else YES)]
        a = self.both(many + [['save', 4000]])
        self.assertEqual(a['learned'], 12)
        self.assertIn('brain-a.json', a['files'])
        b = self.both(many + [['save', 4000], ['fresh']])
        self.assertEqual((b['loaded'], b['learned']), (True, 12))
        self.assertTrue(all(abs(float(x) - float(y)) <= 0.0005001 for x, y in zip(a['student'], b['student'])))
        good = {}

        def keep(c):
            app = App(str(c), str(c))
            for s in many:
                {'start': D.probe_start, 'heard': D.heard, 'end': D.probe_end}[s[0]](app, *s[1:])
            D.save_run(app)
            for s in check(4100, 's1', YES):
                {'start': D.probe_start, 'heard': D.heard, 'end': D.probe_end}[s[0]](app, *s[1:])
            D.save_run(app)
            good['n'] = app._neuro['brain']['learned']

        self.assertEqual(self.both([], conf=keep)['learned'], 13)                  # the newer of two
        for spoil in (lambda s: s[:len(s) // 2], lambda s: '', lambda s: s.replace('"learned":13', '"learned":14'), lambda s: '[]', lambda s: 'null'):
            def broken(c, spoil=spoil):
                keep(c)
                f = next(f for f in (c / D.DIR).iterdir() if '"learned":13' in f.read_text())
                f.write_text(spoil(f.read_text()))
            r = self.both([], conf=broken)
            self.assertEqual((r['loaded'], r['learned']), (True, 12))               # the other copy

        def none(c):
            keep(c)
            for n in D.COPIES:
                (c / D.DIR / n).write_text('{"check":1,"brain":{}}')
        self.assertFalse(self.both([], conf=none)['loaded'])

    def test_the_two_copies_take_turns_over_restarts(self):
        a = self.both(check(1000, 's1', YES) + [['flush'], ['reboot']] + check(1300, 's1', YES) + [['flush']])
        self.assertEqual(a['saved'], {'brain-a.json': 1, 'brain-b.json': 2})
        a = self.both(check(1000, 's1', YES) + [['flush'], ['reboot']] + check(1300, 's1', YES) + [['flush'], ['reboot']] + check(1600, 's1', YES) + [['flush']])
        self.assertEqual(a['saved'], {'brain-a.json': 3, 'brain-b.json': 2})         # the newer one is never the one overwritten

    def test_a_daemon_restart_loses_nothing(self):
        a = self.both(check(1000, 's1', YES) + [['flush']] + check(1300, 's1', YES) + [['fresh']] + check(1600, 's1', YES) + [['fresh']])
        self.assertEqual((a['learned'], a['saved']), (3, {'brain-a.json': 1}))       # taken from RAM, flash is behind
        a = self.both(check(1000, 's1', YES) + [['fresh']] + check(1300, 's1', NO, cut=True) + [['flush']])
        self.assertEqual(a['saved'], {'brain-a.json': 1})                            # what came from RAM still goes to flash
        self.assertEqual(self.both(check(1000, 's1', YES, cut=True) + [['flush']])['saved'], {})

    def test_the_counters_outlive_a_restart(self):
        first = [s for i in range(6) for s in check(1000 + 100 * i, 's%d' % (i % 2), NO if i == 3 else YES)]
        want = self.both(first + check(1700, 's1', YES))['rows'][-1]
        self.assertNotEqual(want['x'], self.both(check(1700, 's1', YES))['rows'][0]['x'])
        a = self.both(first + [['fresh']] + check(1700, 's1', YES))['rows'][-1]                       # the daemon only
        self.assertEqual((flat(a['x']), flat(a['p']['bandit'])), (flat(want['x']), flat(want['p']['bandit'])))
        # a reboot: the clock of the boot starts again, the wall clock went on by 1700 - 1503 s since the last save
        gone = first + [['flush'], ['reboot'], ['wall', 1798000000 + 197, 'fedcba98-1']]
        a = self.both(gone + check(50, 's1', YES))['rows'][-1]
        self.assertEqual([round(v, 6) for v in a['x']], [round(v, 6) for v in want['x']])
        new = self.both(check(50, 's1', YES))['rows'][0]['x']
        for wall in (1798000000 + 8 * 86400,):                                                              # too old
            a = self.both(first + [['flush'], ['reboot'], ['wall', wall, 'fedcba98-1']] + check(50, 's1', YES))['rows'][-1]
            self.assertEqual(a['x'], new, wall)
        good = {'v': 1, 'm': 900, 'w': 1798000000, 'boot': 'abcdef12-3456', 'all': {'a': 1, 'b': 1, 'mark': 900}, 'srv': {}, 'recent': []}
        for bad in ('', '[]', '7', json.dumps(dict(good, v=2)), json.dumps(dict(good, all={'a': 'x'})), json.dumps(dict(good, recent=[[1]])),
                    json.dumps(dict(good, srv={'s1': {}})), json.dumps(dict(good, srv={'s1': 5}))):
            def spoil(c, bad=bad):
                (c / D.DIR).mkdir()
                doc = D.packed(D.N.brain_new(1))
                doc['brain']['learned'] = 5
                doc['check'] = D.check_of(doc['brain'])
                odd = json.loads(bad) if bad else None
                doc.update(odd if isinstance(odd, dict) else {})
                (c / D.DIR / 'brain-a.json').write_text(json.dumps(doc))
            a = self.both(check(1000, 's1', YES), conf=spoil)
            self.assertEqual((a['learned'], a['rows'][0]['x']), (6, new), bad)           # the net stays, the counters start anew
        # the clock of a router without a battery is behind until it is synchronised: nothing learned is thrown away
        a = self.both(first + [['flush'], ['reboot'], ['wall', 1700000000, 'fedcba98-1']] + check(50, 's1', YES) + [['view']])
        self.assertNotEqual(a['rows'][-1]['x'], new)
        self.assertEqual(len(a['view']['neuro']['log']), 7)

    def test_saves_by_itself(self):
        def at(*t):
            return self.both([s for x in t for s in check(x, 's1', YES)])['saved']
        self.assertEqual(at(1000, 1500), {})
        self.assertEqual(at(1000, 1600), {'brain-a.json': 2})                        # the first one after 10 minutes
        self.assertEqual(at(1000, 1600, 5000), {'brain-a.json': 2})
        self.assertEqual(at(1000, 1600, 5300), {'brain-a.json': 2, 'brain-b.json': 3})  # then once an hour

        def blocked(c):
            (c / D.DIR).write_text('a file where the folder should be')
        fail = check(1000, 's1', YES) + check(1600, 's1', YES) + [['unblock']]
        self.assertEqual(self.both(fail + check(2100, 's1', YES), conf=blocked)['saved'], {})
        self.assertEqual(self.both(fail + check(2300, 's1', YES), conf=blocked)['saved'], {'brain-a.json': 3})  # again in 10 minutes, not in an hour

    def test_an_unusable_copy_is_set_aside(self):
        def bad(c):
            (c / D.DIR).mkdir()
            for n in D.COPIES:
                (c / D.DIR / n).write_text('{"check":1,"brain":{"learned":7}}')
        a = self.both(check(1000, 's1', YES) + [['flush']], conf=bad)
        self.assertEqual(a['saved'], {'brain-a.json': 1, 'brain-a.json.bad': 7, 'brain-b.json': 7})

        def field(name, key=None):
            def make(c):
                app = App(str(c), str(c))
                for s in check(1000, 's1', YES):
                    {'start': D.probe_start, 'heard': D.heard, 'end': D.probe_end}[s[0]](app, *s[1:])
                D.save_run(app)
                f = c / D.DIR / 'brain-a.json'
                doc = json.loads(f.read_text())
                if key:
                    doc['brain'][name][key] += 0.001
                elif name:
                    doc['brain'][name] += 1
                f.write_text(json.dumps(doc))
            return make
        self.assertTrue(self.both([], conf=field(None))['loaded'])
        for f in (('duel', 'rule'), ('duel', 'n1'), ('learned',), ('gen',)):
            self.assertFalse(self.both([], conf=field(*f))['loaded'], f)               # the sum covers every field

    def test_the_stand_mark_at_either_end(self):
        c = check(1000, 's1', NO)
        for steps in ([['lab', True], c[0], ['lab', False]] + c[1:], c[:-1] + [['lab', True], c[-1]]):
            a = self.both(steps)
            self.assertEqual((a['learned'], a['rows'][0]['lab']), (0, True))

    def test_an_id_reused_by_another_server(self):
        same = self.both(check(1000, 's1', YES, who='K1@h1') + check(1300, 's1', YES, who='K1@h1'))['rows']
        other = self.both(check(1000, 's1', YES, who='K1@h1') + check(1300, 's1', YES, who='K2@h2'))['rows']
        self.assertNotEqual(same[1]['x'], same[0]['x'])
        self.assertEqual(other[1]['x'], other[0]['x'])                               # it starts without a history

    def test_the_record_names_the_net_that_forecast(self):
        a = self.both(check(1000, 's1', YES) + check(1300, 's1', YES))
        self.assertEqual([(r['gen'], r['n'], r['by'], r['event']) for r in a['rows']], [(0, 0, 'student', None), (0, 1, 'student', None)])

    def test_outages(self):
        rows = lambda *t, **kw: [dict(r) for r in self.both(list(t), **kw)['rows']]
        a = rows(tick(1), tick(2, False), tick(3, False, dead=['t1'], do='switch'), tick(4, True, 'v1', 's2', 'ovpn'))
        self.assertEqual([(r['k'], r['t0'], r['dead'], r['back'], r['dark'], r.get('void')) for r in a], [('out', 2, 3, 4, 2, None)])
        self.assertEqual(rows(tick(1), tick(2, False), tick(3)), [])                                       # no verdict = a disturbance
        self.assertEqual(rows(tick(1, False, dead=['t9']), tick(2)), [])                                    # a lane's verdict is not the pair's
        a = rows(tick(1, False, dead=['t1']), tick(2, passive=True), tick(4, passive=True), tick(5))
        self.assertEqual((a[0]['dark'], a[0]['unk']), (4, 4))                                                # alive by counters = not measured
        a = rows(tick(1, False, dead=['t1']), tick(3, False, wan=False), tick(9))
        self.assertEqual([(r['void'], r.get('dark')) for r in a], [('wan', None)])
        self.assertEqual(rows(tick(1, False, dead=['t1']), tick(2, pair=False), tick(3)), [])                # the pair is gone
        a = rows(tick(1, False, dead=['t1']), tick(5), ram=(D.LAB,))
        self.assertTrue(a[0]['lab'])

    def test_the_126th_second(self):
        rows = lambda *t: [dict(r) for r in self.both(list(t))['rows']]
        s = dict(seen=1000)
        opened = [tick(1121, **s), tick(1127, **s)]
        a = rows(*opened, tick(1130, hs=6, seen=1130), tick(1185, hs=6, seen=1130), tick(1240, hs=6, seen=1130), tick(1247, hs=6, seen=1130))
        self.assertEqual([(r['k'], r['age'], r['spare'], r['came'], r.get('broke'), r.get('void')) for r in a], [('late', 127, True, 1130, None, None)])
        a = rows(*opened, tick(1135, False, **s), tick(1136, False, dead=['t1'], do='server', **s), *[tick(t, srv='s7', hs=9, seen=1140) for t in (1140, 1190, 1240, 1248)])
        self.assertEqual([r['k'] for r in a], ['out', 'late'])
        self.assertEqual((a[1]['broke'], a[1]['ep'], a[1].get('void')), (1136, a[0]['ep'], None))
        a = rows(*opened, tick(1140, do='switch', **s))
        self.assertEqual(a[0]['void'], 'other')                                                              # a move that no outage asked for
        a = rows(*opened, tick(1140, srv='s7', hs=9, seen=1139))
        self.assertEqual(a[0]['void'], 'other')                                                              # the owner changed the server between the ticks
        a = rows(*opened, tick(1140, do='switch', ch='c2', **s), *[tick(t, hs=8, seen=1150) for t in (1190, 1240, 1250)])
        self.assertIsNone(a[0].get('void'))                                                                  # a lane's move is not ours
        self.assertEqual(rows(tick(1121, proto='ovpn', **s), tick(1127, proto='ovpn', **s), tick(1260, proto='ovpn', **s)), [])

    def test_the_page(self):
        """The page reads what the daemon wrote: the net, the checks it learned from, what each forecast was; the stand's checks are left out."""
        steps = check(1000, 's1', YES) + [['lab', True]] + check(1300, 's2', NO) + [['lab', False]] + check(1600, 's2', NO)
        a = self.both(steps + [['view']])
        v = a['view']['neuro']
        self.assertEqual([(r['s'], r['y'], r['by']) for r in v['log']], [('s1', 1, 'student'), ('s2', 0, 'student')])
        for r, q in zip(v['log'], [q for q in a['rows'] if not q['lab']]):
            self.assertEqual([len(r[k]) for k in 'phx'], [4, 6, 8])
            self.assertAlmostEqual(r['p'][2], q['p']['net'], delta=0.0051)
            self.assertAlmostEqual(r['p'][0], q['p']['rule'], delta=0.0051)
        self.assertEqual((v['learned'], v['gen'], v['champ'], len(v['w']), v['duel'], v['lab'], v['now']), (2, 0, False, 61, [1, 1, 20], False, 1798000000))
        # kept over a restart and a reboot (flash), no more than the last hundred
        many = [s for i in range(104) for s in check(1000 + 300 * i, 's%d' % (i % 3 + 1), YES)]
        v = self.both(many + [['save', 40000], ['reboot'], ['view']])['view']['neuro']
        self.assertEqual((len(v['log']), v['learned'], v['saved'], v['log'][-1]['s']), (100, 104, 1798000000, 's2'))
        v = self.both(many[:12] + [['fresh']] + check(9000, 's3', NO) + [['view']])['view']['neuro']
        self.assertEqual([r['s'] for r in v['log']], ['s1', 's2', 's3', 's3'])

    def test_the_page_without_files_and_with_damaged_ones(self):
        v = self.both([['view']])
        self.assertEqual((v['view']['neuro']['log'], v['view']['neuro']['learned'], v['view']['neuro']['saved'], v['files']), ([], 0, None, []))
        good = {'t': 5, 's': 's1', 'y': 1, 'by': 'champ', 'p': [0.5] * 4, 'h': [0] * 6, 'x': [0] * 8}
        for bad in ({'t': 'x'}, {'s': 7}, {'y': 2}, {'y': None}, {'by': 'me'}, {'p': [0.5] * 3}, {'h': [2] * 6}, {'x': 'no'}, {'ev': 'x'}, {'s': 'x' * 33}, None, [good, None, good]):
            def conf(c, rows=[good, dict(good, **bad) if isinstance(bad, dict) else 5] if not isinstance(bad, list) else bad):
                (c / D.DIR).mkdir()
                (c / D.DIR / 'brain-a.json').write_text(json.dumps(dict(D.packed(D.N.brain_new(1)), v=1, w=9, log=rows)))
            self.assertEqual(self.both([['view']], conf=conf)['view']['neuro']['log'], [], bad)

    def test_the_net_of_the_package(self):
        """A router without a net of its own starts with the taught one; its own net then goes first."""
        a = self.both([['package'], ['view']])
        n = a['view']['neuro']['learned']
        self.assertEqual((n > 1000, a['view']['neuro']['start'], a['view']['neuro']['champ'], a['files']), (True, n, True, []))
        a = self.both([['package']] + check(1000, 's1', YES) + [['save', 1010], ['reboot'], ['view']])
        self.assertEqual((a['view']['neuro']['learned'], a['view']['neuro']['log'][0]['by'], a['files']), (n + 1, 'champ', ['brain-a.json']))

    def test_the_save_is_a_process_of_its_own(self):
        two = check(1000, 's1', YES) + check(1600, 's1', YES)
        a = self.both([['hold', True]] + two)                                        # the daemon only starts it: nothing on flash yet
        self.assertEqual((a['learned'], a['saved']), (2, {}))
        # an answer that says «failed» or is damaged: again in ten minutes; «ok»: in an hour
        for ans, again in (('{"ok":false,"n":[2,0]}', True), ('{"ok":tr', True), ('{"ok":true}', True), ('{"ok":true,"n":[2,0]}', False)):
            a = self.both([['hold', True]] + two + [['unmark'], ['put', D.SAVED, ans]] + check(2300, 's1', YES))
            self.assertEqual((a['learned'], a['mark']), (3, again), ans)
        a = self.both(two + [['fresh'], ['save', 0], ['save', 0]])                    # it knows as much as the flash: no second write
        self.assertEqual(a['saved'], {'brain-a.json': 2})

    def test_the_owners_file(self):
        many = [s for i in range(5) for s in check(1000 + 200 * i, 's1', YES)]
        doc = self.both(many + [['get']])['view']['copy']
        self.assertEqual(doc['brain']['learned'], 5)
        one = check(1000, 's1', YES)
        a = self.both(one + [['give', doc, True], ['step', 1100]])
        self.assertEqual((a['view']['done'], a['view']['learned'], a['learned'], a['rows'][-1]['from']), (True, 5, 5, 'file'))
        a = self.both(one + [['start', {}, 's1', 1200], ['give', doc, True], ['step', 1201]])
        self.assertEqual((a['learned'], a['pend']), (1, True))                        # never inside a check
        broken = json.loads(json.dumps(doc))
        broken['brain']['learned'] = 50
        for d, live, why in ((doc, False, 'off'), (broken, True, 'bad'), (None, True, 'bad'), ('x', True, 'bad'), ([], True, 'bad')):
            a = self.both(one + [['give', d, live], ['step', 1100]])
            self.assertEqual((a['view']['why'], a['learned']), (why, 1), d)
        a = self.both(many + check(3000, 's1', YES) + [['give', doc, True], ['step', 3100]])
        self.assertEqual((a['view']['why'], a['learned']), ('less', 6))

    def test_two_saves_go_one_after_the_other(self):
        with tempfile.TemporaryDirectory() as t:
            app, left, slept = App(t, t), [True, True, False], []
            ENV.update(boot='abcdef12-3456', wall=1798000000)
            app.ctx.sleep = lambda s: slept.append(s)
            for s in check(1000, 's1', YES):
                {'start': D.probe_start, 'heard': D.heard, 'end': D.probe_end}[s[0]](app, *s[1:])
            old = D.alive
            try:
                D.alive = lambda *a: left.pop(0) if left else False
                D.save_run(app)
                self.assertEqual((len(slept), sorted(x for x in os.listdir(app.p(D.DIR)) if 'brain' in x)), (2, ['brain-a.json']))
                D.alive = lambda *a: True                                             # it hangs: this one gives up, nothing is overwritten
                D.save_run(app)
                self.assertEqual((len(slept), sorted(x for x in os.listdir(app.p(D.DIR)) if 'brain' in x)), (2 + D.SAVE_WAIT, ['brain-a.json']))
            finally:
                D.alive = old

    def test_a_reset_router_with_the_taught_net(self):
        """The start net counts thousands of checks: what a router learned itself decides, not the number it came with."""
        b = dict(D.unpacked(D.doc_read(START)))
        b['base'] = b['learned']
        self.assertTrue(D.N.brain_ok(b))
        own = dict(b, learned=b['learned'] + 9)
        old = dict(D.N.brain_new(1), learned=40)                                      # learned from nothing, more by itself
        self.assertIs(D.N.brain_newest([b, own]), own)
        self.assertIs(D.N.brain_newest([own, old]), old)
        a = self.both([['package']] + check(1000, 's1', YES) + [['adopt', {k: v for k, v in own.items() if v is not None}, 1100], ['view']])
        v = a['view']['neuro']
        self.assertEqual((v['learned'], v['start'], len(v['log']), a['rows'][-1]['k']), (own['learned'], b['learned'], 1, 'restored'))

    def test_a_fault_never_raises(self):
        a = self.both([['start', {'loss': 5, 'rank': 'x'}, 's1', 1000], ['heard', 'abc', 1001], ['end', 1002, False], ['heard', 1, 5], ['end', 6, False]])
        self.assertFalse(a['pend'])

        for st in ({'loss': 5}, {'rank': 'x'}, {'loss': {'s1': 'x'}, 'rank': {'s1': 7}}, {'loss': {'s1': []}}):    # odd state: still a check
            self.assertEqual(self.both(check(1000, 's1', YES, st))['learned'], 1, st)

        def blocked(c):
            (c / D.DIR).write_text('a file where the folder should be')
        a = self.both(check(1000, 's1', YES) + check(9000, 's1', YES), conf=blocked)
        self.assertEqual(a['learned'], 2)


if __name__ == '__main__':
    unittest.main()
