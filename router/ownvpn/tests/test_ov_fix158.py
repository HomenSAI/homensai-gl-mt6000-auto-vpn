# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a13-158: 1. the hourly limit of server changes never holds the way to a live reserve (matrix of 157, 27.12.2026: 170 s on a lossy server);
2. the 1-second states kept while the stick is held are never dropped silently (Codex review of 158). Both twins."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'files/usr/lib/homensai-ov/py'))
import ov_world150 as W  # noqa: E402
import test_ov_usb107 as T  # noqa: E402
from test_ov_fix150 import LUA, lua, norm  # noqa: E402

U = T.U


class LimitAndLiveReserve(unittest.TestCase):
    def one(self, seed, failover=1, kill='v'):
        s = W.Sim(q=0, r=1, n=3, m=1, record=LUA is not None, settings={'provider_failover': failover, 'return_primary': 'always', 'signal_max': 0})
        try:
            s.w.busy, s.w.tcp, s.w.lan_bytes = 5, True, 300
            s.w.rnd.seed(seed)
            a = s.on()
            self.assertEqual(a[:1], 'w')
            if kill:
                s.kill(kill)
            s.tick(60)
            if s.on() != a:
                return None
            s.w.lossy = {s.hosts[a]: 0.7}
            seen = []
            t = s.tick(120, until=lambda: seen.append(s.on() or a) or seen[-1][:1] != 'w')
            back = 0  # the loss goes on: the way back is not taken by the answers from before it
            if t is not None:
                for _ in range(100):
                    s.tick(1)
                    back += (s.on() or 'w')[:1] == 'w'
            self.assertEqual((s.probs, back), ([], 0))
            if LUA is not None:
                for c, r in zip(s.calls, lua('replay', s.calls)):
                    self.assertEqual(norm(r['r']), norm(c['out']), c['fn'])
            return t, (s.on() or '')[:1], sorted(set(seen) - {a, s.on()}), any('OWN-SIGNAL-HELD' in x for x in s.journal())
        finally:
            s.end()

    def test_the_lan_goes_to_the_live_reserve(self):
        got = [x for x in (self.one(i) for i in range(5)) if x is not None]
        self.assertGreaterEqual(len(got), 3)
        for t, on, between, held in got:
            self.assertIsNotNone(t, got)
            self.assertLessEqual(t, 60, got)
            self.assertEqual((on, between, held), ('p', [], True), got)      # straight there: no other server was tried over the limit

    def test_or_to_the_live_openvpn(self):
        got = [x for x in (self.one(i, kill=None) for i in range(4)) if x is not None]
        self.assertTrue(got and all(x[0] is not None and x[0] <= 75 and x[1] == 'v' for x in got), got)

    def test_nothing_live_the_limit_holds(self):
        got = [x for x in (self.one(i, failover=0) for i in range(2)) if x is not None]
        self.assertTrue(all(x[0] is None for x in got), got)

    def test_the_loss_that_follows_the_lan_moves_it_seldom(self):
        """a bad uplink: 70 % loss through whichever server carries (the others answer): no more moves than before 158 (23; without the brake 39), and
        the reserve gets its turn; what is left are real losses of three answers in a row"""
        s = W.Sim(q=0, r=1, n=3, m=1, settings={'provider_failover': 1, 'return_primary': 'always'})
        try:
            s.w.busy, s.w.tcp, s.w.lan_bytes = 5, True, 300
            s.w.rnd.seed(1)
            on, moves, seen = s.on(), 0, set()
            for _ in range(900):
                s.w.lossy = {s.hosts[on]: 0.7} if on else {}
                s.tick(1)
                if s.on() and s.on() != on:
                    on, moves = s.on(), moves + 1
                    seen.add(on[:1])
            self.assertLessEqual(moves, 30)
            self.assertIn('p', seen)
        finally:
            s.end()

    def test_the_brake(self):
        import ov_health as H
        sp, now = None, 1000
        for gap in (300, 600, 1200, 2400, 2400):
            self.assertTrue(H.spent_ok(sp, now))
            sp = H.spent_note(sp, now)
            self.assertEqual((H.spent_ok(sp, now + gap - 1), H.spent_ok(sp, now + gap)), (False, True))
            now += gap
        self.assertEqual(H.spent_note(sp, now + 4000)[1], 1)
        self.assertTrue(H.spent_ok([5000, 3], 10) and H.spent_ok('x', 1))            # the clock of a new boot, a damaged file
        if T.LUA:
            row = [(None, 5), ([1000, 1], 1299), ([1000, 1], 1300), ([1000, 2], 1599), ([1000, 4], 3399), ([1000, 9], 3400), ([5000, 3], 10), ('x', 1)]
            code = "package.path='%s/?.lua;'..package.path;local H,J=require('ov_health'),require('cjson');local o={};" % (
                Path(T.__file__).resolve().parents[2] / 'files/usr/lib/homensai-ov/lua')
            code += "for i,r in ipairs(J.decode(arg[1])) do local sp=r[1];if sp==J.null then sp=nil end;o[i]={H.spent_ok(sp,r[2]),H.spent_note(sp,r[2])} end;print(J.encode(o))"
            with tempfile.TemporaryDirectory() as d:
                Path(d, 'x.lua').write_text(code)
                out = json.loads(subprocess.run([T.LUA, d + '/x.lua', json.dumps(row)], capture_output=True, text=True, check=True).stdout)
            self.assertEqual(out, [[H.spent_ok(*r), H.spent_note(*r)] for r in row])

    def test_the_daemons_mark_the_probe_alike(self):
        d = Path(T.__file__).resolve().parents[2] / 'files/usr/lib/homensai-ov'
        self.assertEqual((d / 'py/ov_main.py').read_text(encoding='utf-8').count('force=key, spent=True'), 1)
        self.assertEqual((d / 'lua/ov_main.lua').read_text(encoding='utf-8').count('p.force,p.spent=key,true'), 1)


class KeptSeconds(unittest.TestCase):
    def both(self, steps, part=None, keep=None):
        out = []
        for run in (T.app_py, T.lua) if T.LUA else (T.app_py,):
            d = tempfile.mkdtemp(prefix='f158-')
            old = U.STATE_PART, U.STATE_KEEP
            try:
                env = T._setup(d)
                if run is T.app_py:
                    U.STATE_PART, U.STATE_KEEP = part or old[0], keep or old[1]
                r = run(dict(env, op='app', now=100.0, wall=T.W0, free=900, steps=steps, state_part=part, state_keep=keep))
                ups, bad = [], 0
                for f in sorted(Path(env['base'], 'days').rglob('*.jsonl')):
                    for x in f.read_text().split('\n'):
                        if x:
                            try:
                                ups.append(json.loads(x)['seq'])
                            except ValueError:
                                bad += 1
                out.append((ups, bad, r['answers'][-1]))
            finally:
                U.STATE_PART, U.STATE_KEEP = old
                shutil.rmtree(d, True)
        for x in out[1:]:
            self.assertEqual(x[:2], out[0][:2])
        return out[0]

    @staticmethod
    def seconds(n, t):
        return [{'op': 'publish', 'now': float(t + i)} for i in range(n)]

    def test_a_full_spool_keeps_them(self):
        ups, bad, _v = self.both([{'op': 'tick'}] + self.seconds(5, 101) + [{'op': 'spoolfill'}, {'op': 'flush', 'force': True, 'now': 110.0}]
                                 + self.seconds(2, 111) + [{'op': 'flush', 'force': True, 'now': 120.0}])
        self.assertEqual((ups, bad), (list(range(ups[0], ups[0] + 7)), 0))

    def test_they_go_in_parts_in_order(self):
        steps = [{'op': 'tick'}] + self.seconds(9, 101) + [{'op': 'flush', 'force': True, 'now': 120.0 + 10 * i} for i in range(9)]
        ups, bad, _v = self.both(steps, part=1)                              # at least one line in a part
        self.assertEqual((ups, bad), (list(range(ups[0], ups[0] + 9)), 0))

    def test_what_no_longer_fits_is_counted(self):
        steps = [{'op': 'tick'}] + self.seconds(9, 101) + [{'op': 'flush', 'force': True, 'now': 120.0}, {'op': 'dview'}]
        ups, _b, v = self.both(steps, keep=4)
        self.assertEqual((len(ups), v.get('lost')), (4, 5))

    def test_a_stick_error_leaves_them_for_the_retry(self):
        steps = [{'op': 'tick'}] + self.seconds(3, 101) + [{'op': 'eio', 'name': '08.jsonl'}, {'op': 'flush', 'force': True, 'now': 110.0}, {'op': 'eio_off'},
                                                         {'op': 'tick', 'now': 730.0}, {'op': 'flush', 'force': True, 'now': 740.0}]
        ups, bad, _v = self.both(steps)
        self.assertEqual((ups, bad), (list(range(ups[0], ups[0] + 3)) if ups else None, 0))


if __name__ == '__main__':
    unittest.main()
