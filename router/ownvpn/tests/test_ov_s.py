# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module: the owner's GOLDEN RULE (23.11) for the pair and the lanes - a failed channel is first searched through
ALL its servers; the pair moves to another member (another protocol / channel) only when no server is left to try.

- explicit expectations (written by hand, they FAIL on the code before the fix: the pair used to move at once, a lane
  restarted the failed server first);
- ov_cases_s.json is exactly what the Python reference produces (gen_ov_cases_s.py);
- the Lua twin answers every shared sequence like Python (ov_driver_s.lua; skipped without lua5.1 + cjson)."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / '../files/usr/lib/homensai-ov/py'))
sys.path.insert(0, str(HERE))
import gen_ov_cases_s as S  # noqa: E402
import ov_codes  # noqa: E402

CASES_PATH = HERE / 'ov_cases_s.json'
CASES = json.loads(CASES_PATH.read_text(encoding='utf-8'))
LUA = shutil.which('lua5.1')
norm = __import__('test_ov_core').norm
C = ov_codes.code


def roundtrip(v):
    return json.loads(json.dumps(v))


def steps(name):
    """[(now, do, tunnel, server)] of the pair answers (lane answers when the pair stays quiet)."""
    s = next(x for x in CASES['ctl'] if x['name'] == name)
    out = []
    for t, o in zip(s['ticks'], s['out']):
        a = o['lane'] if o['act']['do'] == 'none' and o['lane'] else o['act']
        out.append((t[1], a['do'], a.get('tunnel'), a.get('server')))
    return out


class SharedCasesCurrent(unittest.TestCase):
    def test_cases_file_is_what_the_reference_produces(self):
        self.assertEqual(norm(roundtrip(S.build())), norm(CASES),
                         'ov_cases_s.json is stale: run python router/ownvpn/tests/gen_ov_cases_s.py')


class GoldenRulePair(unittest.TestCase):
    def test_every_server_of_the_channel_before_the_other_member(self):
        got = steps('pair-all-servers-then-switch')
        # the 2nd failed probe = dead; s2 s3 s6 (other hosts, list order) and s5 (the host of s1: last), then the switch
        self.assertEqual([x[1:] for x in got[:6]],
                         [('none', None, None), ('server', 't1', 's2'), ('server', 't1', 's3'),
                          ('server', 't1', 's6'), ('server', 't1', 's5'), ('switch', 't2', None)])

    def test_no_restart_of_the_failed_server_before_the_search(self):
        for _now, do, _t, _s in steps('pair-all-servers-then-switch')[:5]:
            self.assertNotEqual(do, 'restart')

    def test_setting_off_keeps_the_old_order(self):
        got = steps('pair-server-first-off')
        self.assertEqual(got[1][1:], ('switch', 't2', None))

    def test_optional_total_cap_ends_the_search(self):
        got = steps('pair-total-cap')
        # a12-73 (ov_stops, the golden rule): the cap first_total (20 s here) is a rule that never acts while an untried server of the
        # channel is left - the walk goes on to s6 / s5 after the cap expired (before: the switch at 32 s)
        self.assertEqual([x[1] for x in got[:5]], ['none', 'server', 'server', 'server', 'server'])

    def test_a_working_server_ends_the_search_without_a_switch(self):
        got = steps('pair-first-live-server-wins')
        self.assertEqual([x[1] for x in got], ['none', 'server', 'server', 'none'])

    def test_account_guard_after_silent_servers_never_cuts_the_walk_short(self):
        # a12-72e Ф6: before, the suspect account check (2 silent servers here) moved the pair at once (-72d: or held the walk
        # with the LAN dead); now every server of the carrier's channel first, then the switch
        got = steps('pair-account-suspect-moves')
        # a12-72e FIX (stage V 24.11): every server of t1 once (no check while one is left), only then the guard lets the pair move
        self.assertEqual([x[1] for x in got[:6]], ['none', 'server', 'server', 'server', 'server', 'switch'])
        self.assertEqual(sorted(x[3] for x in got[1:5]), ['s2', 's3', 's5', 's6'])

    def test_attempt_in_flight_is_waited_for(self):
        got = steps('pair-attempt-in-flight-waited')
        self.assertEqual([x[1] for x in got[:4]], ['none', 'server', 'none', 'none'])  # no switch while it runs
        self.assertEqual([x[1:] for x in got[4:]], [('server', 't1', 's3'), ('server', 't1', 's6')])

    def test_wan_down_judges_nothing(self):
        for _now, do, _t, _s in steps('pair-wan-down-no-search')[2:]:
            self.assertEqual(do, 'none')

    def test_both_dead_searches_the_servers_first_too(self):
        # 23.11 (2): the old restart-first order stays only for server_first=off / nothing left to try (test_ov_x)
        self.assertEqual(steps('pair-both-dead-servers-first')[1][1:], ('server', 't1', 's2'))

    def test_openvpn_carrier_rotates_hosts_then_the_pair_moves(self):
        got = steps('ovpn-hosts-first-then-switch')
        self.assertEqual([x[1:] for x in got], [('none', None, None), ('server', 't1', None), ('server', 't1', None),
                                                ('switch', 't2', None)])


class GoldenRuleLanes(unittest.TestCase):
    def test_servers_then_restart_then_down(self):
        s = next(x for x in CASES['ctl'] if x['name'] == 'lane-servers-then-restart-then-down')
        lane = [o['lane'] for o in s['out']]
        self.assertEqual([(x['do'], x.get('server')) for x in lane[1:4]],
                         [('server', 's8'), ('restart', None), ('none', None)])
        self.assertEqual([n['code'] for n in lane[3]['notes']], [C('OWN-LANE-DOWN')])

    def test_setting_off_restarts_first(self):
        s = next(x for x in CASES['ctl'] if x['name'] == 'lane-server-first-off')
        self.assertEqual(s['out'][1]['lane']['do'], 'restart')


class Wiring(unittest.TestCase):
    """ov_main hands the controller the settings and the executor's fact `ovpn_next` (the same ov_ovprof.pick as the switch)."""

    def test_settings_default_and_reach_the_controller(self):
        import ov_main
        self.assertEqual(ov_main.SETTINGS['server_first'], 'on')
        self.assertEqual(ov_main.SETTINGS['first_total'], 0)  # the protective total cap is OFF by default
        self.assertIn('server_first', ov_main.CTL_KEYS)
        self.assertIn('first_total', ov_main.CTL_KEYS)

    def test_ovpn_next_is_the_executors_candidate(self):
        import ov_main

        class T:
            pass
        t = T()
        t.entry = {'id': 't1', 'kind': 'ovpn', 'servers': [{'host': '192.0.2.1', 'port': 1194, 'proto': 'udp'},
                                                           {'host': '192.0.2.2', 'port': 1194, 'proto': 'udp'}]}
        t.idx, t.st, t.cfg = 0, {}, None
        app = type('A', (), {'_ov': {'t1': t}, '_ovlogins_in': lambda *a: None, '_ovacct_in': lambda *a: None})()  # a12-80: the account's lists
        self.assertEqual(ov_main.App.ovpn_next(app, 100), {'t1': True})
        # the other host is held (a known failure) and so is the current one (it just died): nothing left to try. a12-82 (Fable -81 L1): the
        # current host is a candidate again (the last one) once its own hold has ended - never excluded for good
        t.st = {'held': {'192.0.2.2': 999, '192.0.2.1': 999}}
        self.assertEqual(ov_main.App.ovpn_next(app, 100), {'t1': False})
        self.assertEqual(ov_main.App.ovpn_next(app, 1000), {'t1': True})  # the hold ended


@unittest.skipUnless(LUA, 'lua5.1 not installed (run router/ownvpn/run_tests.sh)')
class LuaTwin(unittest.TestCase):
    def test_ctl(self):
        res = subprocess.run([LUA, str(HERE / 'ov_driver_s.lua'), str(ROOT), str(CASES_PATH)], capture_output=True,
                             text=True, encoding='utf-8')
        if res.returncode != 0:
            raise AssertionError('ov_driver_s.lua failed: ' + res.stderr[-2000:])
        out = json.loads(res.stdout)
        for i, s in enumerate(CASES['ctl']):
            for k, o in enumerate(s['out']):
                self.assertEqual(norm(out[i][k]), norm(o), '%s tick %d' % (s['name'], k))


if __name__ == '__main__':
    unittest.main()
