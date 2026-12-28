# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a13-161 council: the scientific methods as neurons. The net «alarm» forecasts BEFORE the answer and learns only from a known answer (never
from a provider outage, a late tick, a change for another reason or the faults of the stand); the votes order only servers that are otherwise
equal, the setting council 0 = the order as before; the memory survives a restart, a damaged one starts anew. Both twins, the same numbers."""
import json
import math
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
import ov_council as O  # noqa: E402
import ov_councild as K  # noqa: E402
import ov_ctl  # noqa: E402
import ov_neurod as D  # noqa: E402
import ov_rival as R  # noqa: E402

LUA = shutil.which('lua5.1')
LATE = K.ov_codes.code('OWN-TICK-LATE')


class App:
    settings = {}
    root = property(lambda self: self.ram)

    def __init__(self, ram):
        self.ram, self.w = ram, 1798000000
        self.ctx = type('Ctx', (), {'boot_id': lambda s: 'abcdef12-3456', 'wall': lambda s: self.w})()

    def self_argv(self):
        return ['me']

    def p(self, n):
        return os.path.join(self.ram, 'conf', n)

    def r(self, n):
        return os.path.join(self.ram, n)


def play(steps, ram):
    app, out = App(ram), []
    for s in steps:
        k = s[0]
        if k == 'tick':  # [now, server, {tid: probe}, dead, wan, code]
            app.w = 1798000000 + math.floor(s[1])
            app._nl_obs = {'chans': {'c1': {'role': 'pair', 'carrier': 't1', 'server': s[2], 'proto': 'wg'}}}
            D.watch(app, {'servers': [{'id': x} for x in ('s1', 's2', 's3')], 'channels': []}, {}, {'dead_now': [{'tunnel': t} for t in s[4]], 'code': s[6]}, s[3], {}, s[5], s[1])
        elif k == 'check':  # [now, sid, answered]
            app.w = 1798000000 + math.floor(s[1])
            D.probe_start(app, {}, s[2], s[1], 'key-' + s[2])
            D.heard(app, 1 if s[3] else 0, s[1] + (1 if s[3] else 11))
            D.probe_end(app, s[1] + 12)
        elif k == 'lab':
            Path(app.r(D.LAB)).write_text('1') if s[1] else os.remove(app.r(D.LAB))
        elif k == 'set':
            app.settings = {'council': s[1]}
        elif k == 'restart':
            del app._neuro
        elif k == 'spoil':  # the kept memory of the methods is damaged, the net of ov_neuro is not
            doc = json.loads(Path(app.r(D.RAM_COPY)).read_text())
            doc['council'], doc['alog'], doc['rival'] = s[1], s[2], s[1]
            Path(app.r(D.RAM_COPY)).write_text(json.dumps(doc))
        elif k == 'prune':
            K.prune(app._neuro, {x: True for x in s[1]})
        elif k == 'facts':
            st = {'votes': {'old': 1}}
            D.facts(app, st, s[1])
            out.append(st.get('votes') or {})
        elif k == 'view':
            out.append(D.view(app)['neuro']['council'])
        elif k == 'recs':
            out.append([json.loads(x) for x in app._neuro['q'] if '"alarm"' in x])
        elif k == 'state':
            out.append(K.extra(app._neuro))
        elif k == 'rank':  # [state, candidates]
            out.append(ov_ctl.rank_order(ov_ctl._st(s[1]), s[2], 20))
        elif k == 'live':
            out.append(ov_ctl._fresh_live(ov_ctl._st(s[1]), s[2], ov_ctl._cfg({})))
        elif k == 'word':  # the judge gave team B the word / took it
            app._neuro['rival']['jc']['on'], app._neuro['vout'] = s[1], None
        elif k == 'judge':
            j, o = R.judge(), []
            for a, b in s[1]:
                R.judged(j, a, b)
                o.append(j['on'])
            out.append(o)
        elif k == 'rival':  # a long run of team B: ['c', ...] a check, ['f'] through the file, else an alarm
            r = R.new()
            for q in s[1]:
                if q[0] == 'c':
                    R.checked(r, *q[1:])
                elif q[0] == 'f':
                    r = R.read(json.loads(json.dumps(R.packed(r))))
                else:
                    got = R.alarm_p(r, q[1], q[2])
                    R.alarm_learn(r, q[1], got, q[2], q[3], q[4])
                    out.append('%.17g' % got[0])
            out.append(R.packed(r))
        elif k == 'reread':
            out.append(R.packed(R.read(s[1])))
        elif k == 'pure':  # a long run of the bare functions: the last bit
            v, al = O.vote_new('a', 100), O.alarm_new()
            for y, near, hour, f in s[1]:
                v = O.vote_add(O.vote_age(v, hour), y, near, hour)
                ks = O.alarm_keys(f)
                got = O.alarm_p(al, ks)
                O.alarm_learn(al, ks, got, y)
                out.append(['%.17g' % O.vote(v, hour), '%.17g' % got[0], ks])
            out.append(len(al['tab']))
    return out


def same(v):
    if isinstance(v, dict):
        return {k: same(x) for k, x in v.items() if x is not None} or []
    if isinstance(v, list):
        return [same(x) for x in v]
    return float(v) if isinstance(v, int) and not isinstance(v, bool) else v


def tick(now, ok=True, srv='s1', dead=(), wan=None, code='VPN-OWN-000', rtt=40, other=True):
    return ['tick', now, srv, {'t1': {'ok': ok, 'rtt': rtt if ok else None}, 't2': {'ok': other, 'rtt': 50}}, list(dead), wan, code]


class Council(unittest.TestCase):
    maxDiff = None

    def run_both(self, steps):
        steps = json.loads(json.dumps(steps))
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            start, D.START = D.START, None
            try:
                got = play(steps, a)
            finally:
                D.START = start
            if LUA:
                r = subprocess.run([LUA, str(HERE / 'ov_driver_council161.lua'), str(PKG / 'lua'), b], input=json.dumps(steps), capture_output=True, text=True, timeout=60)
                self.assertEqual(r.returncode, 0, r.stderr[-1500:])
                self.assertEqual(same(got), same(json.loads(r.stdout)))
        return got

    def test_an_outage_and_a_chance_loss(self):
        s = [tick(1), tick(2), tick(3, False), tick(4, False), tick(5, False, dead=['t1']), ['recs'], ['view']]
        recs, v = self.run_both(s)
        self.assertEqual([(r['y'], r['sid'], r['t0']) for r in recs], [(1, 's1', 3)])
        self.assertEqual((v['n'], v['hit'], len(v['log'][0]['o'])), (1, 1, 12))
        recs, v = self.run_both([tick(1), tick(2, False), tick(3), tick(11), ['recs'], tick(12), ['recs'], ['view']])[1:]
        self.assertEqual(([r['y'] for r in recs], v['hit']), ([0], 0))

    def test_the_forecast_is_taken_before_the_answer_and_learning_moves_it(self):
        s, t = [], 0
        for k in range(12):  # server s1: every first loss is an outage; s2: never one
            for srv, dead in (('s1', ['t1']), ('s2', [])):
                s += [tick(t, srv=srv), tick(t + 1, srv=srv), tick(t + 2, False, srv), tick(t + 3, bool(not dead), srv, dead), tick(t + 13, srv=srv), tick(t + 14, srv=srv)]
                t += 700
        recs = self.run_both(s + [['recs'], ['state']])[0]
        self.assertEqual([r['y'] for r in recs], [1, 0] * 12)
        self.assertGreater(recs[-2]['p'], 0.8)
        self.assertLess(recs[-1]['p'], 0.2)
        self.assertLess(abs(recs[0]['p'] - 0.5), 0.01)

    def test_nothing_is_learned_without_a_known_answer(self):
        for lost in ([tick(3, False, wan=False)], [tick(3, False, code=LATE)], [tick(3, srv='s9')]):
            r, v = self.run_both([tick(0), tick(1), tick(2, False)] + lost + [tick(20), ['recs'], ['view']])
            self.assertEqual((r, v['n']), ([], 0))
        r, v = self.run_both([['lab', True], tick(0), tick(1), tick(2, False), tick(3, False, dead=['t1']), ['recs'], ['view']])
        self.assertEqual(([x['lab'] for x in r], v['n'], v['log']), ([True], 0, []))
        r, v = self.run_both([tick(0), tick(1), tick(2, False), ['lab', True], tick(3, False, dead=['t1']), ['recs'], ['view']])
        self.assertEqual(([x['lab'] for x in r], v['n']), ([True], 0))
        self.assertEqual(self.run_both([tick(0, False), tick(1, False, dead=['t1']), ['recs']]), [[]])  # never seen alive: no first loss

    def test_votes_restart_and_damage(self):
        s = []
        for k in range(6):
            s += [['check', 300 * k, 's1', True], ['check', 300 * k + 40, 's2', k % 2 == 0], ['check', 300 * k + 80, 's3', False]]
        s += [tick(2000), tick(2001, False), tick(2002, False, dead=['t1'])]
        got = self.run_both(s + [['facts', 2100], ['restart'], ['facts', 2101], ['view'], ['set', 0], ['facts', 2102], ['set', 1], ['prune', ['s1']], ['facts', 2103]])
        a, b, v, off, one = got
        self.assertEqual(a, b)
        self.assertTrue(a['s1'] > a['s2'] > a['s3'])
        self.assertEqual((off, list(one), v['n'], v['on']), ({}, ['s1'], 1, True))
        for bad in (None, 5, {'v': 2}, {'v': 1, 'votes': 7, 'alarm': {'w': [1]}}, {'v': 1, 'votes': {'s1': {'who': 'x', 'h': 1, 'e': 9, 'c': [], 's': []}}, 'alarm': []}):
            got = self.run_both(s + [['spoil', bad, [{'t': 1}]], ['restart'], ['facts', 2100], ['view'], tick(2200), tick(2201, False), tick(2212), ['view']])
            self.assertEqual((got[0], got[1]['n'], got[1]['log'], got[2]['n']), ({}, 0, [], 1), bad)

    def test_the_order_of_the_servers(self):
        st = {'rank': {'s1': [5, 0, 1.0], 's2': [5, 0, 2.0], 's3': [5, 0, 3.0]}}
        c = ['s1', 's2', 's3', 's4']
        w = {'ok': {'s1': 90, 's2': 95, 's3': 80}, 'fail': {}}
        votes = {'s1': -0.2, 's2': 0.21, 's3': 0.2}
        got = self.run_both([['rank', st, c], ['rank', dict(st, votes=votes), c], ['rank', dict(st, votes=votes, loss={'s2': [30, 10], 's3': [15, 10]}), c],
                             ['live', {'warm': w}, 100], ['live', {'warm': w, 'votes': votes}, 100], ['live', {'warm': w, 'votes': dict(votes, s2=0.0)}, 100]])
        self.assertEqual(got, [['s1', 's2', 's3', 's4'], ['s2', 's3', 's4', 's1'], ['s4', 's3', 's1', 's2'], ['s2', 's1', 's3'], ['s2', 's3', 's1'], ['s3', 's2', 's1']])

    def test_the_judge(self):
        same_, better, worse = [[0.5, 0.5]] * 150, [[1, 0.4]] * 150, [[0, 1]] * 400
        noise = [[k % 2, 1 - k % 2] for k in range(600)]
        a, b, c = self.run_both([['judge', same_ + noise], ['judge', better], ['judge', better + worse]])
        self.assertFalse(any(a))
        self.assertEqual(b.index(True), R.NEED - 1)  # never on fewer events
        self.assertFalse(c[-1])                      # and the word goes back

    def test_team_b_tunes_itself_and_orders_only_with_the_word(self):
        s = []
        for k in range(120):  # s1 answers in long spells, s2 never, s3 always
            s += [['check', 600 * k, 's1', k // 30 % 2 == 0], ['check', 600 * k + 40, 's2', False], ['check', 600 * k + 80, 's3', True]]
        a, v, b, c, st = self.run_both(s + [['facts', 72100], ['view'], ['word', True], ['facts', 72101], ['word', False], ['facts', 72102], ['state']])
        self.assertEqual((v['rival']['jc']['on'], len(v['rival']['al'])), (False, 12))
        self.assertNotEqual(a, b)
        self.assertEqual(a, c)
        self.assertTrue(b['s3'] > b['s1'] > b['s2'])
        self.assertEqual(sorted(st['rival']['srv']), ['s1', 's2', 's3'])

    def test_the_memory_is_bounded(self):
        s = [['check', 60 * k, 'z%03d' % k, k % 3 > 0] for k in range(K.SRV_MAX + 40)]
        st = self.run_both(s + [['state']])[0]
        self.assertEqual((len(st['council']['votes']), sorted(st['council']['votes']) == sorted(st['rival']['srv'])), (K.SRV_MAX, True))
        self.assertIn('z%03d' % (K.SRV_MAX + 39), st['council']['votes'])
        # the hourly reading of the votes is not a check: the longest unchecked one goes first, and a month without a check says nothing
        h = 3600
        s = [['check', 0, 'zz', True]] + [['check', h + 20 * k, 'a%03d' % k, True] for k in range(K.SRV_MAX - 1)] + [['check', 9 * h, 'a000', True], ['facts', 9 * h + 20], ['check', 10 * h, 'new', True], ['state']]
        self.assertNotIn('zz', self.run_both(s)[-1]['council']['votes'])
        s = [['check', 0, 's1', False]] + [x for k in range(1, 9) for x in (['check', k * 100 * h, 's2', True], ['facts', k * 100 * h + 20])]
        got = self.run_both(s)
        self.assertTrue(got[0]['s1'] < 0)
        self.assertEqual(got[-1]['s1'], 0)

    def test_a_verdict_after_the_wait_is_another_outage(self):
        r = self.run_both([tick(1), tick(2, False), tick(3, False), tick(13, False, dead=['t1']), ['recs']])[0]
        self.assertEqual([x['y'] for x in r], [0])

    def test_team_b_agrees_to_the_last_bit(self):
        g, run, t = random.Random(162), [], 0
        for i in range(2500):
            t += g.choice((20, 100, 400, 4000))
            if i % 600 == 599:
                run.append(['f'])
            elif g.random() < 0.5:
                sid = 's%d' % g.randint(1, 9)
                run.append(['c', sid, 'k' if i < 2000 else 'new', int(g.random() < int(sid[1:]) / 10), t, t // 3600, g.uniform(-0.6, 0.4), g.uniform(-0.5, 0.5)])
            else:
                keys = ['%d:%d' % (q, g.randint(0, 30 if q in (1, 2) else 3)) for q in range(O.NN)]
                run.append(['a', keys, g.uniform(0.1, 0.9), i // 80 % 2, g.uniform(0, 1)])
        st = self.run_both([['rival', run]])[-1]
        self.assertTrue(sum(x['mv'] for x in st['al']['t']) > 5 and st['elo']['mv'] + st['mem']['mv'] > 0, st['al']['t'] + [st['elo'], st['mem']])
        self.assertEqual(R.packed(R.read(st)), st)
        for bad in (dict(st, mem=5), dict(st, al={}), dict(st, jc=None), dict(st, elo=dict(st['elo'], w=[0, 0, 0])), dict(st, srv={'a': {}}), dict(st, srv=7), dict(st, al=dict(st['al'], tab=7)), dict(st, v=2), 7, None):
            self.assertEqual(self.run_both([['reread', bad]])[0], json.loads(json.dumps(R.packed(R.new()))), bad)

    def test_the_twins_agree_to_the_last_bit(self):
        g = random.Random(161)
        run, hour = [], 100
        for i in range(1500):
            hour += g.choice((0, 0, 0, 1, 1, 7, 800 if i == 700 else 0, -3 if i == 900 else 0))
            run.append([g.randint(0, 1), [g.randint(0, 1) for _ in range(g.randint(0, 5))], hour,
                        {'age': g.choice((None, g.uniform(0, 20000), 7200, 3600.5)), 'sid': 's%d' % g.randint(1, 260), 'tid': 't%d' % g.randint(1, 4),
                         'hour': g.randint(0, 9), 'out': g.choice((None, g.uniform(0, 30000))), 'lost': g.randint(0, 40), 'fast': g.uniform(1, 300),
                         'slow': g.choice((None, g.uniform(1, 200))), 'bad': g.randint(0, 3), 'of': 6, 'slot': g.randint(0, 7), 'proto': g.choice(('wg', 'ovpn')),
                         'last': g.choice(('', '0', '1', '01', '11'))}])
        self.assertEqual(self.run_both([['pure', run]])[-1], O.TAB_MAX)


if __name__ == '__main__':
    unittest.main()
