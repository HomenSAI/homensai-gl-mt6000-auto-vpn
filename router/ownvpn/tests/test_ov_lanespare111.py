# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 lanespare (stand -110 01.12 07:41: the lane c2 = WireGuard t2 carrying + spare OpenVPN v2; v2 died, VPN-OWN-120,
and was NOT revived for 1 h 43 min - ov_ctl._lane_member_repair runs only when the lane's ACTIVE member is dead; the reason of the death was
lost with its RAM log at the power cut).
  LS-1 a dead spare OpenVPN member of a healthy lane is repaired: the first repair ovpn_self_retry step 1 after it was first seen dead,
       the next one step 2 after the last repair (capped by ovpn_fail_hold), never sooner; an answer resets the count   -> Spare
  LS-2 the same account limits as every OpenVPN login: the executor's own waits (ovpn_next / ovpn_wait), budget_lane, the account guards
       of gate (storm, session budget) - no golden-rule override (no walk); the pair member is the pair's business       -> Limits
  LS-3 the pair (channel c1): a dead OpenVPN reserve beside a healthy carrier IS repaired by decide (its reserve maintenance) - no gap -> Pair
  LS-4 stateful: the spare dies while the active is healthy -> repaired after the self-retry delay within the account limits   -> Stateful
  LS-5 the last words of an OpenVPN process that ended by itself go into the journal (VPN-OWN-585), never an auth / password / token
       line; a known exit code 0 writes nothing; once per process                                                          -> Words
Every pure call is replayed on the Lua twin (Twin); the executor's words by ov_driver_lanespare111.lua."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_ovpn  # noqa: E402
import ov_ovrun  # noqa: E402
from test_ov_srv import LUA, Twin  # noqa: E402
import test_ov_hold as H  # noqa: E402

C = ov_codes.code
ON = {'dst_net1': {'character': 'normal', 'other_country': True, 'other_protocol': True, 'return_after': 300}}
OFF = {'dst_net1': {'character': 'normal', 'other_country': True, 'other_protocol': False, 'return_after': 300}}
CFG = {'bridge': 'on', 'return_primary': 'never', 'fails_needed': 2, 'restart': 'on', 'restart_every': 300, 'attempts_per_min': 99,
       'budget_lane': 99}
NOW = 1000
STEP1, STEP2 = 120, 180  # ovpn_self_retry 120 -> 300 ..., each capped by ovpn_fail_hold 180 (the product defaults)


def dead_spare(extra=None):
    """t2 carries (no failure), v2 judged dead (2 failures)."""
    st = {'fails': {'t2': 0, 'v2': 2}, 'stats': {'t2': {'ring': '11', 'rtt': 20, 'ok_since': NOW - 3000}}}
    st.update(extra or {})
    return st


class Lanes(Twin):
    def lanes(self, st, probes=None, nxt=True, lanes=ON, cfg=CFG, facts=None, now=NOW, model=None):
        f = {'ovpn_next': {'v1': True, 'v2': nxt}, 'sessions': 3}
        f.update(facts or {})
        return self.call('ov_ctl.decide_lanes', model or H.model(), st, probes or {'t2': True, 'v2': False}, now, cfg, lanes, True, f)


class Spare(Lanes):
    def test_first_seen_dead_waits_step_1(self):
        act, st = self.lanes(dead_spare())
        self.assertEqual(act['do'], 'none')
        self.assertEqual(act['notes'], [{'code': C('OWN-OVPN-HOST-PAUSE'), 'channel': 'c2', 'tunnel': 'v2', 'retry_at': NOW + STEP1,
                                         'rule': 'ovpn_self_retry'}])
        self.assertEqual(st['sprep'], {'v2': [0, NOW]})

    def test_repaired_after_step_1(self):
        act, st = self.lanes(dead_spare({'sprep': {'v2': [0, NOW - STEP1]}}))
        self.assertEqual((act['do'], act['tunnel'], act['channel'], act['code'], act.get('server')),
                         ('server', 'v2', 'c2', C('OWN-SERVER-CHANGE'), None))
        self.assertTrue(act['spare_fix'] and act['async'] and act['optional'] and act['lane'])
        self.assertNotIn('spare', act)  # never the walk's flag (no golden-rule override)
        self.assertEqual(st['sprep'], {'v2': [1, NOW]})
        self.assertNotIn('walk_ep', st)  # no failure episode of the lane: this is no walk

    def test_next_repair_waits_step_2(self):
        act, _st = self.lanes(dead_spare({'sprep': {'v2': [1, NOW - STEP2 + 1]}}))
        self.assertEqual(act['do'], 'none')
        self.assertEqual(act['notes'][0]['retry_at'], NOW + 1)
        act, _st = self.lanes(dead_spare({'sprep': {'v2': [1, NOW - STEP2]}}))
        self.assertEqual((act['do'], act['tunnel']), ('server', 'v2'))

    def test_owner_steps_from_the_fact(self):
        act, _st = self.lanes(dead_spare({'sprep': {'v2': [0, NOW - 60]}}), facts={'ovpn_retry': {'v2': [60, 90]}})
        self.assertEqual(act['do'], 'server')
        act, _st = self.lanes(dead_spare({'sprep': {'v2': [1, NOW - 60]}}), facts={'ovpn_retry': {'v2': [60, 90]}})
        self.assertEqual(act['notes'][0]['retry_at'], NOW + 30)

    def test_rule_off_repairs_at_once(self):
        cfg = dict(CFG, stops={'rules': {'ovpn_self_retry': False}})
        act, _st = self.lanes(dead_spare(), cfg=cfg)
        self.assertEqual((act['do'], act['tunnel']), ('server', 'v2'))

    def test_other_protocol_off_too(self):
        act, _st = self.lanes(dead_spare({'sprep': {'v2': [0, NOW - STEP1]}}), lanes=OFF)
        self.assertEqual((act['do'], act['tunnel']), ('server', 'v2'))  # the hot reserve is kept up like at the boot

    def test_answer_resets(self):
        act, st = self.lanes(dead_spare({'sprep': {'v2': [2, NOW - 5]}, 'fails': {'t2': 0, 'v2': 0}}), probes={'t2': True, 'v2': True})
        self.assertEqual(act['do'], 'none')
        self.assertNotIn('sprep', st)
        st = self.call('ov_ctl.prune', {'sprep': {'v2': [2, NOW - 5]}, 'fails': {'v2': 0}}, NOW, CFG)
        self.assertNotIn('sprep', st)
        st = self.call('ov_ctl.prune', {'sprep': {'v2': [2, NOW - 5]}, 'fails': {'v2': 3}}, NOW, CFG)
        self.assertEqual(st['sprep'], {'v2': [2, NOW - 5]})

    def test_one_failure_is_not_dead(self):
        act, st = self.lanes(dead_spare({'fails': {'t2': 0, 'v2': 1}}))
        self.assertEqual((act['do'], act['notes']), ('none', []))
        self.assertNotIn('sprep', st)

    def test_repair_in_flight_waits(self):
        act, st = self.lanes(dead_spare({'sprep': {'v2': [1, NOW - 999]}, 'pending': {'v2': ['restart', '', NOW - 3, 0, 1, False]}}))
        self.assertEqual((act['do'], act['notes']), ('none', []))
        self.assertEqual(st['sprep'], {'v2': [1, NOW - 999]})

    def test_dead_active_keeps_the_walk(self):
        """the active dead = the old path (_lane_member_repair, the golden rule) - the spare fix never runs there"""
        st = {'fails': {'t2': 2, 'v2': 2}, 'walk_ep': {'t2': NOW - 200}, 'failed_at': {'t2': {x: NOW - 100 for x in ('s8', 's9', 's11')}},
              'strikes': {x: [1, NOW - 100] for x in ('s8', 's9', 's11')}, 'blocked': {x: NOW + 1700 for x in ('s8', 's9', 's11')}}
        act, st2 = self.lanes(st, probes={'t2': False, 'v2': False})
        self.assertEqual((act['do'], act['tunnel']), ('server', 'v2'))
        self.assertTrue(act['spare'])
        self.assertNotIn('spare_fix', act)
        self.assertNotIn('sprep', st2)


class Limits(Lanes):
    def test_executor_wait_is_said(self):
        act, _st = self.lanes(dead_spare({'sprep': {'v2': [0, NOW - STEP1]}}), nxt=False,
                              facts={'ovpn_wait': {'v2': [C('OWN-OVPN-LOGIN-GAP'), NOW + 40]}})
        self.assertEqual(act['do'], 'none')
        self.assertEqual(act['notes'], [{'code': C('OWN-OVPN-LOGIN-GAP'), 'channel': 'c2', 'tunnel': 'v2', 'retry_at': NOW + 40,
                                         'rule': 'ovpn_login_gap'}])

    def test_executor_without_host_is_quiet(self):
        act, _st = self.lanes(dead_spare({'sprep': {'v2': [0, NOW - STEP1]}}), nxt=False)
        self.assertEqual((act['do'], act['notes']), ('none', []))

    def test_storm_guard_holds(self):
        act, st = self.lanes(dead_spare({'sprep': {'v2': [0, NOW - STEP1]}, 'att': [NOW - 10, NOW - 5]}),
                             cfg=dict(CFG, attempts_per_min=2))
        self.assertEqual(act['do'], 'none')
        self.assertEqual(act['notes'][0]['rule'], 'storm')
        self.assertEqual(st['sprep'], {'v2': [0, NOW - STEP1]})  # nothing left: the count is not spent

    def test_session_budget_holds(self):
        act, _st = self.lanes(dead_spare({'sprep': {'v2': [0, NOW - STEP1]}}), facts={'sessions': 8})
        self.assertEqual(act['do'], 'none')
        self.assertEqual(act['notes'][0]['rule'], 'session_budget')

    def test_lane_budget_holds(self):
        act, _st = self.lanes(dead_spare({'sprep': {'v2': [0, NOW - STEP1]}, 'opt': {'v2': [NOW - 30, NOW - 20]}}),
                              cfg=dict(CFG, budget_lane=2))
        self.assertEqual(act['do'], 'none')
        self.assertEqual((act['notes'][0]['code'], act['notes'][0]['rule']), (C('OWN-BUDGET'), 'budget_lane'))

    def test_pair_member_is_not_a_lane_spare(self):
        m = H.model()
        m['channels'][1]['members'] = ['t2', 'v1']  # v1 belongs to the pair
        act, st = self.lanes(dead_spare({'fails': {'t2': 0, 'v1': 2}}), probes={'t2': True, 'v1': False}, model=m)
        self.assertEqual((act['do'], act['notes']), ('none', []))
        self.assertNotIn('sprep', st)


class Pair(Twin):
    def test_dead_openvpn_reserve_beside_a_healthy_carrier_is_repaired(self):
        st = {'fails': {'t1': 0, 'v1': 1}, 'stats': {'t1': {'ring': '11', 'rtt': 20, 'ok_since': NOW - 3000}}}
        act, _st = self.call('ov_ctl.decide', H.model(), st, {'t1': True, 'v1': False, 't2': True, 'v2': True}, NOW, CFG, True,
                             {'ovpn_next': {'v1': True, 'v2': True}, 'sessions': 3})
        self.assertEqual((act['do'], act['tunnel'], act.get('optional')), ('server', 'v1', True))


class Stateful(Twin):
    """1-s ticks through the real decide + decide_lanes + start_pending / resolve_pending / prune; the executor of v2 is a stub with the
    account's login gap (a login every GAP s at most: ovpn_next false meanwhile, ovpn_wait says it). v2 dies at T_DIE while t2 carries;
    its first repair fails (the host is still down), the second one connects."""
    GAP, T_DIE, END, JOB = 120, 50, 900, 5

    def test_spare_dies_while_the_active_is_healthy(self):
        m, st, cfg = H.model(), {}, dict(CFG)
        v2_up, host_up, last_login, job, repairs, notes = True, True, None, None, [], []
        for now in range(0, self.END):
            if now == self.T_DIE:
                v2_up, host_up = False, False
            if repairs and now == repairs[0] + 60:
                host_up = True  # the server comes back after the first repair failed
            gap_ok = last_login is None or now - last_login >= self.GAP
            facts = {'ovpn_next': {'v1': True, 'v2': gap_ok and job is None}, 'sessions': 3,
                     'ovpn_wait': {} if gap_ok else {'v2': [C('OWN-OVPN-LOGIN-GAP'), last_login + self.GAP]}}
            probes = {'t1': True, 'v1': True, 't2': True, 'v2': v2_up}
            if job is not None and now >= job[0] + self.JOB:
                v2_up = host_up
                st, res = self.call('ov_ctl.resolve_pending', st, 'v2', host_up, now, cfg, m)
                self.assertIsNotNone(res)
                job = None
                probes['v2'] = v2_up
            act, st = self.call('ov_ctl.decide', m, st, probes, now, cfg, True, facts)
            self.assertEqual(act['do'], 'none', now)  # the pair is never touched
            la, st = self.call('ov_ctl.decide_lanes', m, st, probes, now, cfg, ON, True, facts)
            notes += [(now, n['code'], n.get('rule')) for n in la['notes']]
            if la['do'] != 'none':
                self.assertEqual((la['do'], la['tunnel'], la.get('spare_fix')), ('server', 'v2', True), now)
                self.assertTrue(gap_ok)  # never over the account's login gap
                repairs.append(now)
                last_login = now
                job = (now,)
                st = self.call('ov_ctl.start_pending', st, la, now, cfg)
            st['ev'] = []
            st = self.call('ov_ctl.prune', st, now, cfg)
        self.assertFalse(v2_up is False, 'v2 never revived: repairs %r' % repairs)
        self.assertEqual(len(repairs), 2, repairs)
        dead_seen = self.T_DIE + 1  # judged dead after fails_needed (2) missed probes
        self.assertGreaterEqual(repairs[0], dead_seen + STEP1)
        self.assertLessEqual(repairs[0], dead_seen + STEP1 + 1)
        self.assertGreaterEqual(repairs[1] - repairs[0], STEP2)  # never more often than ovpn_self_retry
        self.assertIn((dead_seen, C('OWN-OVPN-HOST-PAUSE'), 'ovpn_self_retry'), notes)
        self.assertNotIn('sprep', st)  # it answers: the count is gone


class Words(unittest.TestCase):
    ENTRY = None
    LOG = ('2026-12-01 07:40:58 TCP/UDP: Preserving recently used remote address: [AF_INET]198.51.100.4:1194\n'
           '2026-12-01 07:40:59 AUTH: Received control message: AUTH_FAILED,session expired\n'
           '2026-12-01 07:40:59 PUSH: Received control message: \'PUSH_REPLY,auth-token SESS_ID_secret\'\n'
           'Tue Dec  1 07:41:00 2026 [nl1.example] Inactivity timeout (--ping-restart), restarting\n'
           '2026-12-01 07:41:00 SIGUSR1[soft,ping-restart] received, process restarting\n'
           '\r\n'
           '2026-12-01 07:41:01 Exiting due to fatal error\n')

    def test_exit_tail(self):
        x = ov_ovpn.exit_tail(self.LOG)
        self.assertEqual(x['lines'], ['TCP/UDP: Preserving recently used remote address: [AF_INET]198.51.100.4:1194',
                                      '[nl1.example] Inactivity timeout (--ping-restart), restarting',
                                      'SIGUSR1[soft,ping-restart] received, process restarting', 'Exiting due to fatal error'])
        self.assertEqual(x['cut'], 2)
        self.assertEqual(ov_ovpn.exit_tail(self.LOG, 2), {'lines': ['SIGUSR1[soft,ping-restart] received, process restarting',
                                                                     'Exiting due to fatal error'], 'cut': 0})
        self.assertEqual(ov_ovpn.exit_tail('', 20), {'lines': [], 'cut': 0})

    def run_tunnel(self, rc, text):
        """connect, then the process dies: check() three times (once per process)."""
        import gen_ov_cases_g3 as G3
        logs = []
        io = ov_ovrun.FakeIO({'wait': [G3.UP], 'probe': [True], 'tick': [{'alive': True}] * 3, 'dead': [True, True, True],
                              'words': {'ovo1': [rc, text]}})
        t = ov_ovrun.Tunnel(G3.ENTRY, G3.TABLE, None, G3.RUN, G3.TARGET, log=lambda c, f: logs.append([c, f]), io=io,
                            cfg={'stops': {'rules': G3.NO_GAP}})
        t.connect(0, 1000)
        for _ in range(3):
            t.check(1001)
        return [x for x in logs if x[0] == C('OWN-OVPN-EXIT-TAIL')], G3

    def test_tunnel_writes_the_last_words_once(self):
        w, _g = self.run_tunnel(1, self.LOG)
        self.assertEqual([x[1]['i'] for x in w], [1, 2, 3, 4])
        self.assertEqual(w[0][1], {'tunnel': 'v1', 'dev': 'ovo1', 'host': '203.0.113.10', 'rc': 1, 'i': 1, 'of': 4, 'cut': 2,
                                   'text': 'TCP/UDP: Preserving recently used remote address: [AF_INET]198.51.100.4:1194'})
        joined = json.dumps(w).lower()
        for bad in ('auth', 'sess_id', 'push_reply', 'secret'):
            self.assertNotIn(bad, joined)
        for x in w:
            ov_codes.CODES[x[0]]  # a known code
            import ov_journal
            ov_journal.line(x[0], sorted([k, v] for k, v in x[1].items()))  # a valid journal line

    def test_clean_exit_writes_nothing(self):
        self.assertEqual(self.run_tunnel(0, self.LOG)[0], [])

    def test_unknown_rc_and_nothing_left(self):
        w, _g = self.run_tunnel(None, 'AUTH: Received control message: AUTH_FAILED\n')
        self.assertEqual(len(w), 1)
        self.assertEqual(w[0][1], {'tunnel': 'v1', 'dev': 'ovo1', 'host': '203.0.113.10', 'i': 0, 'of': 0, 'cut': 1})

    def test_real_io_reads_the_end_of_the_log(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'out.log'), 'w', encoding='utf-8', newline='') as f:
                f.write('x' * 9000 + '\n' + self.LOG)

            class P:
                run_dir = d
                p = None
            rc, text = ov_ovrun.RealIO({}).last_words(P())
            self.assertIsNone(rc)
            self.assertEqual(text, self.LOG)  # the partial first line is dropped
            P.run_dir = os.path.join(d, 'gone')
            self.assertIsNone(ov_ovrun.RealIO({}).last_words(P()))

    @unittest.skipUnless(LUA, 'lua5.1 not installed (the Lua twin is checked in the gate image)')
    def test_lua_twin(self):
        cases = [[1, self.LOG], [0, self.LOG], [None, 'AUTH: x\n']]
        py = []
        for rc, text in cases:
            w, g3 = self.run_tunnel(rc, text)
            py.append([x[1] for x in w])
        tails = [ov_ovpn.exit_tail(self.LOG), ov_ovpn.exit_tail(self.LOG, 2)]
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'out.log'), 'w', encoding='utf-8', newline='') as f:
                f.write('x' * 9000 + '\n' + self.LOG)
            inp = {'entry': g3.ENTRY, 'table': g3.TABLE, 'run': g3.RUN, 'target': g3.TARGET, 'up': g3.UP, 'no_gap': g3.NO_GAP,
                   'cases': [{'rc': rc, 'text': text} for rc, text in cases], 'log': self.LOG, 'dir': d}
            r = subprocess.run([LUA, str(HERE / 'ov_driver_lanespare111.lua'), str(PKG / 'lua')], input=json.dumps(inp),
                               capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        out = json.loads(r.stdout)
        self.assertEqual([x if x != {} else [] for x in out['words']], py)  # cjson: an empty table is {}
        self.assertEqual(out['tails'], tails)
        self.assertEqual(out['real'], self.LOG)


if __name__ == '__main__':
    unittest.main()
