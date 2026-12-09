# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, review of the golden rule 23.11 (2) (Nano ov1 MEDIUM x2, ov2 X1):
- the search through the servers of the failed channel comes first on EVERY path of ov_ctl.decide (after a failed switch /
  during its hold, with the other member dead too); nothing to try or `server_first=off` keeps the old restart;
- an OpenVPN attempt the executor holds is waited for only `hold_max` seconds (the pending clock stops being renewed);
- ov_ovprof.pick never returns anything but a 3-tuple (ov2 X1: `pick(...)[0]` cannot fail on None - a false finding);
- ov_cases_x.json is exactly what the Python reference produces; the Lua twin answers like Python."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / '../files/usr/lib/homensai-ov/py'))
sys.path.insert(0, str(HERE))
import gen_ov_cases_x as X  # noqa: E402
import ov_ovprof  # noqa: E402

CASES_PATH = HERE / 'ov_cases_x.json'
CASES = json.loads(CASES_PATH.read_text(encoding='utf-8'))
LUA = shutil.which('lua5.1')
norm = __import__('test_ov_core').norm


def roundtrip(v):
    return json.loads(json.dumps(v))


def case(name):
    return next(x for x in CASES['ctl'] if x['name'] == name)


def steps(name):
    s = case(name)
    return [(t[1], o['act']['do'], o['act'].get('tunnel'), o['act'].get('server')) for t, o in zip(s['ticks'], s['out'])]


class SharedCasesCurrent(unittest.TestCase):
    def test_cases_file_is_what_the_reference_produces(self):
        self.assertEqual(norm(roundtrip(X.build())), norm(CASES),
                         'ov_cases_x.json is stale: run python router/ownvpn/tests/gen_ov_cases_x.py')


class ServersFirstOnEveryPath(unittest.TestCase):
    def test_failed_switch_hold_searches_servers_not_restart(self):
        got = steps('hold-servers-first')
        self.assertEqual([x[1:] for x in got[1:]], [('server', 't1', 's2'), ('server', 't1', 's3')])

    def test_hold_goes_through_the_whole_list_then_restarts(self):
        got = steps('hold-all-servers-then-restart')
        self.assertEqual([x[1:] for x in got[1:6]], [('server', 't1', 's2'), ('server', 't1', 's3'), ('server', 't1', 's6'),
                                                     ('server', 't1', 's5'), ('restart', 't1', None)])

    def test_a_block_from_before_the_failure_never_skips_a_server(self):
        # a12-82 W1 (stand 26.11 walkstat80): every other server was blocked BEFORE this failure (no strike of this episode) - the walk
        # still tries them (a block only orders); before -82 the module restarted the carrier and the pair then left the protocol
        self.assertEqual(steps('hold-nothing-left-restart')[1][1:], ('server', 't1', 's2'))

    def test_both_dead_searches_servers_before_a_restart(self):
        got = steps('both-dead-servers-first')
        self.assertEqual([x[1:] for x in got[1:]], [('server', 't1', 's2'), ('server', 't1', 's3')])
        self.assertTrue(case('both-dead-servers-first')['out'][1]['act']['all_dead'])

    def test_setting_off_keeps_restart_first(self):
        self.assertEqual(steps('both-dead-server-first-off')[1][1:], ('restart', 't1', None))


class ManualChoiceHoldsTheChannel(unittest.TestCase):
    """Owner 23.11 (as the product, HELDRES-71): the owner's choice of a channel member holds the CHANNEL - the pair does not
    go back to the primary on its own - and never a server: a failure inside it is searched through the channel's servers
    (the golden rule), the pair leaves only when none is left."""

    def test_held_member_is_not_returned_to_the_primary(self):
        self.assertEqual({x[1] for x in steps('manual-held-no-return')}, {'none'})

    def test_without_the_hold_the_pair_returns(self):
        got = steps('manual-not-held-returns')
        self.assertEqual(got[1][1:], ('switch', 't1', None))

    def test_a_hold_on_another_member_is_stale(self):
        self.assertEqual(steps('manual-stale-hold-ignored')[1][1:], ('switch', 't1', None))

    def test_held_channel_searches_its_servers_before_the_pair_leaves(self):
        got = steps('manual-held-dead-servers-first')
        self.assertEqual([x[1:] for x in got[1:3]], [('server', 't2', 's8'), ('switch', 't1', None)])


HOLD_STEPS = [
    {'op': 'holds', 'model': 'pair'},                       # the primary carries: nothing is held, no file written
    {'op': 'set', 'model': 'pair_t2', 'cid': 'c1', 'tid': 't2'},  # the owner moved the pair to t2: held
    {'op': 'holds', 'model': 'pair_t2'},
    {'op': 'holds', 'model': 'pair'},                       # the carrier moved on (emergency / return): the hold lapses
    {'op': 'set', 'model': 'pair_t2', 'cid': 'c1', 'tid': 't2'},
    {'op': 'set', 'model': 'pair', 'cid': 'c1', 'tid': 't1'},     # the owner chose the primary again: no hold
    {'op': 'set', 'model': 'pair_t2', 'cid': 'zz', 'tid': 't2'},  # an unknown channel: nothing held
    {'op': 'holds', 'model': 'pair_t2'},
]


def hold_py(steps_):
    import ov_main
    with tempfile.TemporaryDirectory() as d:
        conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
        os.makedirs(conf)
        os.makedirs(ram)
        app = ov_main.App(conf, ram, out=lambda line: None)
        app.root = ''
        out = []
        for s in steps_:
            m = X.MODELS[s['model']]
            r = {}
            if s['op'] == 'set':
                app.set_manual(m, s['cid'], s['tid'])
            else:
                r['holds'] = app.manual_holds(m)
            r['file'] = ov_ovpn_read(os.path.join(conf, 'manual.json'))
            out.append(r)
        return out


def ov_ovpn_read(path):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


class OwnerHoldWiring(unittest.TestCase):
    def test_hold_follows_the_carrier(self):
        got = hold_py(HOLD_STEPS)
        self.assertEqual(got[0], {'holds': {}, 'file': None})
        self.assertEqual(got[1]['file'], {'c1': 't2'})
        self.assertEqual(got[2]['holds'], {'c1': 't2'})
        self.assertEqual((got[3]['holds'], got[3]['file']), ({}, {}))
        self.assertEqual(got[5]['file'], {})
        self.assertEqual(got[6]['file'], {})
        self.assertEqual(got[7]['holds'], {})

    def test_the_controller_gets_the_hold_as_a_fact(self):
        import inspect
        import ov_main
        self.assertIn("facts['manual'] = holds", inspect.getsource(ov_main.App.cmd_tick))
        self.assertIn('self.set_manual(m2, cid, tid)', inspect.getsource(ov_main.App.cmd_switch))

    @unittest.skipUnless(LUA, 'lua5.1 not installed (run router/ownvpn/run_tests.sh)')
    def test_lua_twin(self):
        with tempfile.TemporaryDirectory() as d:
            conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
            os.makedirs(conf)
            os.makedirs(ram)
            res = subprocess.run([LUA, str(HERE / 'ov_driver_x2.lua'), str(ROOT / '../files/usr/lib/homensai-ov/lua')],
                                 input=json.dumps({'models': X.MODELS, 'steps': HOLD_STEPS, 'conf': conf, 'ram': ram}),
                                 capture_output=True, text=True, encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'))
        if res.returncode != 0:
            raise AssertionError('ov_driver_x2.lua failed: ' + res.stderr[-2000:])
        self.assertEqual(norm(json.loads(res.stdout)), norm(hold_py(HOLD_STEPS)))


class HeldAttemptIsBounded(unittest.TestCase):
    def test_the_wait_ends_after_hold_max(self):
        s = case('hold-pending-capped')
        resolved = [(t[1], r['ok']) for t, o in zip(s['ticks'], s['out']) for r in o['act'].get('resolved', [])]
        self.assertEqual([x[1] for x in resolved], [False])
        # started at 2, renewed while held (cap 40 from the start: last renewal at 37), judged 11 s after it
        self.assertEqual(resolved[0][0], 52)

    def test_without_a_pending_action_nothing_changes(self):
        import ov_ctl
        st = ov_ctl.start_pending({}, {'do': 'restart', 'tunnel': 't1', 'server': None}, 10, X.BASE)
        self.assertEqual(ov_ctl.hold_pending(st, 'nobody', 20, X.BASE)['pending']['t1'][2], 10)

    def test_hold_state_is_dropped_with_the_pending_action(self):
        import ov_ctl
        st = ov_ctl.start_pending({}, {'do': 'restart', 'tunnel': 't1', 'server': None}, 10, X.BASE)
        st = ov_ctl.hold_pending(st, 't1', 15, X.BASE)
        st, _ = ov_ctl.resolve_pending(st, 't1', False, 16, X.BASE)
        self.assertNotIn('held', ov_ctl._st(st))
        st = ov_ctl.start_pending(st, {'do': 'restart', 'tunnel': 't1', 'server': None}, 100, X.BASE)
        self.assertEqual(ov_ctl.hold_pending(st, 't1', 130, dict(X.BASE, hold_max=40))['pending']['t1'][2], 130)


class PickContract(unittest.TestCase):
    """Nano ov2 X1 (ov_main.ovpn_next: `ov_ovprof.pick(...)[0]` on None): a false finding - pick always returns a tuple."""

    def test_pick_always_returns_a_tuple(self):
        entry = {'id': 't1', 'kind': 'ovpn', 'servers': [{'host': '192.0.2.1', 'port': 1194, 'proto': 'udp'}]}
        for e, cur, st in ((entry, 0, {}), (entry, None, {}), (entry, 7, {}), ({'servers': []}, 0, {}), ({}, 0, {}),
                           (entry, 0, {'held': {'192.0.2.1': 10 ** 9}})):
            r = ov_ovprof.pick(e, cur, st, 100)
            self.assertIsInstance(r, tuple)
            self.assertEqual(len(r), 3)


@unittest.skipUnless(LUA, 'lua5.1 not installed (run router/ownvpn/run_tests.sh)')
class LuaTwin(unittest.TestCase):
    def test_ctl(self):
        res = subprocess.run([LUA, str(HERE / 'ov_driver_x.lua'), str(ROOT), str(CASES_PATH)], capture_output=True,
                             text=True, encoding='utf-8')
        if res.returncode != 0:
            raise AssertionError('ov_driver_x.lua failed: ' + res.stderr[-2000:])
        out = json.loads(res.stdout)
        for i, s in enumerate(CASES['ctl']):
            for k, o in enumerate(s['out']):
                self.assertEqual(norm(out[i][k]), norm(o), '%s tick %d' % (s['name'], k))


if __name__ == '__main__':
    unittest.main()
