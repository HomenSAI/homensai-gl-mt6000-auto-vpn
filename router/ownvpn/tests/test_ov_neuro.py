# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a13-158 neuro, the pure part (ov_neuro): what is recorded (outages, the case of the 126th second, the answer of a check), the plain
forecasts, the net and its learning on the router (the champion changes only when the student was closer on unseen checks, a worse
champion goes back), a damaged copy is never used. Every call runs on the Lua twin too and must give the same answer to the last bit."""
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
import ov_neuro as N  # noqa: E402

LUA = shutil.which('lua5.1')
NAN = float('nan')


def _wire(v):
    if isinstance(v, float) and v != v:
        return '@nan'
    if isinstance(v, dict):
        return {k: _wire(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_wire(x) for x in v]
    return v


def _plain(v):
    """One shape for both: no absent keys, every number a float, an empty table = an empty list."""
    if isinstance(v, dict):
        d = {k: _plain(x) for k, x in v.items() if x is not None}
        return d or []
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    if isinstance(v, str) and v.startswith('#'):
        return float(v[1:])
    if isinstance(v, int) and not isinstance(v, bool):
        return float(v)
    return v


def _py(fn, args):
    args = json.loads(json.dumps(_wire(args)), object_hook=None)

    def back(v):
        if v == '@nan':
            return NAN
        if isinstance(v, dict):
            return {k: back(x) for k, x in v.items()}
        if isinstance(v, list):
            return [back(x) for x in v]
        return v
    args = back(args)
    if fn in ('out_step', 'late_step'):
        s, done = getattr(N, fn)(*args)
        return {'s': s, 'done': done}
    if fn == 'brain_check':
        b, e = N.brain_check(*args)
        return {'b': b, 'e': e}
    if fn == 'run':
        b, events = N.brain_new(args[0]), []
        for k, row in enumerate(args[1], 1):
            b, e = N.brain_check(b, *row)
            if e:
                events.append([k, e])
        return {'b': b, 'events': events}
    return getattr(N, fn)(*args)


def stream(n, start=7):
    """Invented checks: the server answers when its 6-hour history is good, silent when bad; the plain rule knows nothing (0.6)."""
    a, out = start, []
    for _ in range(n):
        a = (a * 75 + 74) % 65537
        good = (a >> 3) % 3 != 0
        h = 0.8 if good else -0.8
        x = [h, h / 2, -0.5 if good else 0.5, 0.5 if good else -0.5, -1.0, -1.0, -0.6, -1.0]
        out.append([x, 1 if good else 0, 0.6])
    return out


class Neuro(unittest.TestCase):
    def both(self, calls):
        """calls = [(fn, [args])] -> the Python results, checked against the Lua twin."""
        py = [_py(fn, args) for fn, args in calls]
        if LUA:
            r = subprocess.run([LUA, str(HERE / 'ov_driver_neuro.lua'), str(PKG / 'lua')],
                               input=json.dumps([{'fn': f, 'args': _wire(a)} for f, a in calls]), capture_output=True, text=True,
                               encoding='utf-8', timeout=300)
            self.assertEqual(r.returncode, 0, r.stderr[-3000:])
            for (fn, args), p, q in zip(calls, py, json.loads(r.stdout)):
                self.assertEqual(_plain(q), _plain(p), '%s %r' % (fn, args if fn != 'run' else args[0]))
        return py

    def one(self, fn, *args):
        return self.both([(fn, list(args))])[0]

    def walk(self, fn, ticks):
        s, done = None, []
        for f in ticks:
            r = self.one(fn, s, f)
            s = r['s']
            if r['done'] is not None:
                done.append(r['done'])
        return s, done

    def test_outage_seconds(self):
        f = lambda now, ok, dead=False, wan=None: {'now': now, 'ok': ok, 'dead': dead, 'wan': wan, 'ep': 'e1'}
        _s, d = self.walk('out_step', [f(1, False), f(2, False, True), f(3, False, True), f(9, True)])
        self.assertEqual((len(d), d[0]['dark']), (1, 8))
        self.assertEqual(self.walk('out_step', [f(1, False), f(2, True)])[1], [])           # no verdict = no outage
        _s, d = self.walk('out_step', [f(1, False), f(2, False, True), f(3, None), f(5, None), f(6, True)])
        self.assertEqual(d[0]['unk'], 4)
        _s, d = self.walk('out_step', [f(1, False), f(2, False, True), f(3, False, True, False)])
        self.assertEqual(d[0]['void'], 'wan')
        _s, d = self.walk('out_step', [f(100, False), f(101, False, True), f(50, False)])
        self.assertEqual(d[0]['void'], 'clock')
        _s, d = self.walk('out_step', [f(0, False), f(1, False, True), f(400, False, True), f(700, False, True), f(701, True)])
        self.assertEqual([x['dark'] for x in d], [300])

    def test_the_126th_second(self):
        def f(now, age, tx=None, gen='k1', ok=True, wan=None, out=None, other=False):
            return {'now': now, 'gen': gen, 'age': age, 'tx': now * 10 if tx is None else tx, 'ok': ok, 'wan': wan, 'out': out,
                    'other': other, 'spare': True}
        for age, opens in ((126, False), (126.05, False), (126.99, False), (127, True), (179.9, True), (180, False), (NAN, False), (None, False)):
            s, _d = self.walk('late_step', [f(10, 121), f(11, age)])
            self.assertEqual(s.get('w') is not None, opens, age)
        for kw in (dict(tx=100), dict(ok=None), dict(ok=False), dict(wan=False)):
            s, _d = self.walk('late_step', [f(10, 121), f(11, 127, **kw)])
            self.assertIsNone(s.get('w'), kw)
        ticks = [f(10, 121), f(17, 127), f(19, 129, wan=False), f(20, 130)]
        s, d = self.walk('late_step', ticks)
        self.assertEqual((len(d), d[0]['void'], s.get('w')), (1, 'wan', None))             # one handshake = one case
        _s, d = self.walk('late_step', [f(10, 121), f(17, 127), f(30, 140, out='e1', other=True), f(31, 141, wan=False), f(77, 180),
                                        f(137, 240)])
        self.assertEqual((d[0]['broke'], d[0]['ep'], d[0]['void']), (30, 'e1', None))
        _s, d = self.walk('late_step', [f(10, 121), f(17, 127), f(20, 2, gen='k2'), f(77, 60, gen='k2'), f(137, 120, gen='k2')])
        self.assertEqual((d[0]['came'], d[0]['broke']), (20, None))
        _s, d = self.walk('late_step', [f(10, 121), f(17, 127), f(111, 180)])
        self.assertEqual(d[0]['void'], 'clock')

    def test_label(self):
        for (t0, empty, first), want in (((0, 9, 10), 1), ((0, 10, 10.1), 0), ((0, 9.9, None), None), ((0, None, None), None),
                                         ((0, 12, None), 0), ((None, 1, 2), None)):
            self.assertEqual(self.one('label', t0, empty, first), want, (t0, empty, first))

    def test_plain_forecasts(self):
        for a in ((None, False), (0.5, False), (30, False), (2, True), (8, False, [0.1, 0.5]), (8, False, [NAN, 1]), (-3, False)):
            self.assertTrue(0.02 <= self.one('rule_p', *a) <= 0.98, a)
        c = self.one('cnt_new', 0)
        for y in (1, 1, 0, None):
            c = self.one('cnt_add', c, y)
        old = self.one('cnt_age', c, 6 * 3600)
        self.assertAlmostEqual(old['a'], 1.0, 12)
        self.assertEqual(self.one('cnt_age', c, 61 * 3600)['a'], 0)
        self.assertTrue(0.02 <= self.one('bandit_p', c, {'a': 5.0, 'b': 2.0}) <= 0.98)

    def test_signs(self):
        f = {'h6': {'a': 3, 'b': 1}, 'h24': {'a': 9, 'b': 1}, 'ok_age': 100, 'bad_age': None, 'loss': 5, 'loss0': None,
             'near': 4, 'near_bad': 1, 'n': 12}
        x = self.one('signs', f)
        self.assertEqual(len(x), 8)
        for bad in ({'h6': {'a': -1, 'b': 0}}, {'near_bad': 9}, {'n': None}, {'h24': None}):
            self.assertIsNone(self.one('signs', dict(f, **bad)), bad)

    def test_damaged_input_says_nothing(self):
        w, x = [0] * 61, [0.0] * 8
        self.assertEqual(self.one('net_p', w, x), 0.5)
        for bw, bx in (([0] * 60, x), ([0] * 60 + [40000], x), ([0] * 60 + [NAN], x), (w, x[:7]), (w, [1.01] + x[1:]), (w, [NAN] + x[1:]),
                       (None, x), (w, None)):
            self.assertIsNone(self.one('net_p', bw, bx))
        self.assertIsNone(self.one('learn', w, x, 2))
        b = self.one('brain_new', 3)
        self.assertEqual(self.one('brain_ok', b), True)
        for k, v in (('v', 2), ('signs', 9), ('gen', -1), ('student', b['student'][:60]), ('champ', [0.5] * 61), ('duel', {'n0': 1})):
            bad = dict(b, **{k: v})
            self.assertEqual(self.one('brain_ok', bad), False, k)
            self.assertEqual(self.one('brain_check', bad, x, 1, 0.5)['e'], None)

    def test_newest_intact_copy(self):
        a = N.brain_new(1)
        older, newer, broken = dict(a, learned=5, gen=1), dict(a, learned=9, gen=1), dict(a, learned=50, student=[1.0])
        self.assertEqual(self.one('brain_newest', [broken, older, newer])['learned'], 9)
        self.assertEqual(self.one('brain_newest', [None, older])['learned'], 5)
        self.assertIsNone(self.one('brain_newest', [broken]))

    def test_lab_checks_teach_nothing(self):
        b = N.brain_new(1)
        x, y, rule = stream(1)[0]
        self.assertEqual(self.one('brain_check', b, x, y, rule, True)['b'], b)

    def test_it_learns_and_becomes_champion(self):
        rows = stream(600)
        r = self.one('run', 1, rows)
        b = r['b']
        self.assertEqual(b['learned'], 600)
        self.assertIn('promote', [e for _k, e in r['events']])
        self.assertTrue(all(float(v) == math.floor(v) for v in b['champ']))
        err = lambda w: sum((N.net_p(w, x) - y) ** 2 for x, y, _q in stream(200, 999)) / 200
        self.assertLess(err(b['champ']), 0.08)
        self.assertLess(err(b['champ']), err(N.seed_weights(1)))

    def test_a_worse_champion_goes_back(self):
        good = N.brain_new(1)
        for row in stream(600):
            good, _e = N.brain_check(good, *row)
        worst = [-v for v in good['champ']]
        # the champion was swapped for a bad one and the student cannot beat the former champion: the former one returns
        b = dict(good, champ=worst, prev=good['champ'], student=[float(v) for v in worst], duel=N._duel())
        x, y, rule = stream(1)[0]
        b = dict(b, duel={'n0': 19, 'n1': 20, 'rule': 5.0, 'champ': 30.0, 'prev': 1.0, 'student': 30.0})
        r = self.one('brain_check', b, x, 0, rule)
        self.assertEqual(r['e'], 'back')
        self.assertEqual(r['b']['champ'], good['champ'])

        def duel(former, **kw):
            return self.one('brain_check', dict(b, prev=former, duel=dict({'n0': 19, 'n1': 20}, **kw)), x, 0, rule)
        # worse than the plain rule and nobody better: no champion at all (DeepSeek 27.12)
        r = duel(None, rule=1.0, champ=30.0, prev=1.0, student=20.0)
        self.assertEqual((r['e'], r['b'].get('champ'), r['b']['gen']), ('drop', None, good['gen'] + 1))
        r = duel(good['champ'], rule=1.0, champ=30.0, prev=9.0, student=20.0)
        self.assertEqual((r['e'], r['b'].get('champ'), r['b'].get('prev')), ('drop', None, None))
        # the student beats the champion but not the former one: the former one returns, it is not lost
        r = duel(good['champ'], rule=9.0, champ=30.0, prev=1.0, student=5.0)
        self.assertEqual((r['e'], r['b']['champ']), ('back', good['champ']))
        # 5 % better than everybody, or nothing changes: a tie or a hair's breadth is chance
        self.assertEqual(duel(good['champ'], rule=9.0, champ=6.0, prev=7.0, student=5.9)['e'], None)
        self.assertEqual(duel(good['champ'], rule=9.0, champ=6.0, prev=7.0, student=4.5)['e'], 'promote')
        # a copy without the empty fields is usable
        r = self.one('brain_check', {k: v for k, v in N.brain_new(1).items() if v is not None}, x, 0, rule)
        self.assertEqual(r['b']['learned'], 1)


if __name__ == '__main__':
    unittest.main()
