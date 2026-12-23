# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, -110 mutation testing (method #5, private/fix-a1270/TEST-METHODS-RESULTS-110.ru.md §3.3/3.4): behaviour the unit tests did not
pin down - every test here was checked to FAIL with its surviving mutant applied (file:line in the test's docstring) and to pass on the product.
  ov_ctl   walk_pick: a server already tried in this walk never comes back through the background «dead» list (golden rule, :588), the
           background answer goes first only with warm=on and in the «fastest» order (:600); decide: probation lifts after `probation`
           answers in a row (:1022), the optional-action budget holds (:1206), a live carrier's reserve repair is no later round (:1038), the
           first_total cap never ends a walk that still has an untried server (:1254), the way back from the bridge waits switch_hold
           (:1322), the stable bridge's calm window starts (:1315), the bridge end of a WireGuard walk is said (:1339), the inactive bridge
           note (:1438), the cold window is kept while its attempt is pending (:931); decide_leave: only the walked member changes its host
           behind the bridge (:2187).
  ov_trans the WAN pause (open while down, a second down, the same-tick back, a back before the down), the rounding and a negative
           duration, taint (a restart then two silent ticks, a bridge of another channel), every kind (protocol change seen by the probe,
           bridge-back seen by the probe, a switch with nothing open, a return over an open transition, a 3rd member after the bridge), the
           walk end (twice, of another tunnel, on the again record, a look-alike line), the tried count (restart, a lane carrier), the
           summary guards (ids, numbers, bad records, add), FLASH_EVERY / DAY boundaries, the partial day, SHOW, the seconds text.
Python is the reference; the pure calls replay on the Lua twin (ov_driver_srv.lua), the stopwatch sequences on ov_driver_trans.lua."""
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov' / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_import  # noqa: E402
import ov_model  # noqa: E402
import ov_trans  # noqa: E402
from test_ov_srv import Twin, base, wg  # noqa: E402
import test_ov_trans as TT  # noqa: E402

C = ov_codes.code
FACTS = {'late': False, 'no_penalty': False, 'sessions': 2}


def model(active='t1'):
    """The pair c1 = WireGuard t1 (s1 active, s2, s3, s7; primary) + WireGuard t2 (s4 active, s5)."""
    m = base()
    m['servers'] += [wg('s7', '203.0.113.7')]
    m['servers'][3]['country'] = m['servers'][4]['country'] = 'de'
    m['tunnels'][0]['servers'] = ['s1', 's2', 's3', 's7']
    m['tunnels'][1].update(countries=['de'], servers=['s4', 's5'])
    m['tunnels'][1].pop('other', None)
    m['openvpn'] = []
    m['channels'] = [{'id': 'c1', 'role': 'pair', 'table': 5201, 'prio': 5290, 'mark': None, 'targets': None, 'members': ['t1', 't2'],
                      'active': active, 'primary': 't1'}]
    return ov_model.effective(ov_import.upgrade(m))


def P(**k):
    return {t: {'ok': v, 'rtt': 20 if v else None, 'gen': 0} for t, v in k.items()}


def codes(st):
    return [e['code'] for e in st['ev']]


class CtlWalkPick(Twin):
    def pick(self, st, cfg=None, first=True, fresh_only=False, warm_first=False):
        return self.call('ov_ctl.walk_pick', model(), ov_ctl._st(st), 't1', 100, ov_ctl._cfg(cfg or {}), {}, [], first, fresh_only, warm_first)

    def test_a_tried_server_never_returns_through_the_dead_list(self):
        """ov_ctl.py:588 (wdead without `x not in tried`): s2 failed in THIS walk and the background check calls it dead - it is neither
        counted as untried nor taken again while the walk lasts (the golden rule: every server ONCE)."""
        ep = {'walk_ep': {'t1': 50}, 'warm': {'fail': {'s2': 90}}}
        self.assertEqual(self.pick(dict(ep, failed_at={'t1': {'s1': 60, 's2': 70}})), ['s3', False, 1])
        # every server tried: nothing fresh is left - the pair may move (fresh_only), never s2 a second time
        self.assertEqual(self.pick(dict(ep, failed_at={'t1': {'s1': 60, 's2': 70, 's3': 71, 's7': 72}}), fresh_only=True), [None, False, 0])

    def test_the_background_answer_goes_first_only_when_on_and_fastest(self):
        """ov_ctl.py:600 (`cfg['warm'] == 'on'` dropped / `not listed` -> `listed`): s7 answered the background check."""
        st = {'warm': {'ok': {'s7': 95}}}
        self.assertEqual(self.pick(st), ['s7', True, 2])  # fastest + warm on: the live one first, applied without a probe
        self.assertEqual(self.pick(st, warm_first=True, first=False), ['s7', True, 2])  # the owner's leave (a12-98)
        self.assertEqual(self.pick(st, {'warm': 'off'}), ['s2', False, 2])  # the background check is off: the list order
        self.assertEqual(self.pick(st, {'server_order': 'list'}), ['s2', False, 2])  # the owner's list order is never overtaken
        self.assertEqual(self.pick(st, first=False), ['s2', False, 2])  # no golden-rule search, no leave: the order as it is


class CtlDecide(Twin):
    def decide(self, st, probes, now, cfg=None, m=None, facts=None):
        return self.call('ov_ctl.decide', m or model(), st, probes, now, cfg or {}, True, facts or FACTS)

    def test_probation_lifts_after_answers_in_a_row(self):
        """ov_ctl.py:1022 (the skip -> always): s1 is on probation (2 answers needed); 2 answers lift it (VPN-OWN-105, the strike goes),
        a miss puts the full probation back."""
        a, st = self.decide({'prob': {'s1': 2}, 'strikes': {'s1': [1, 50]}}, P(t1=True, t2=True), 100)
        self.assertEqual((st['prob'], st['ev']), ({'s1': 1}, []))
        a, st = self.decide(st, P(t1=True, t2=True), 101)
        self.assertEqual((st['prob'], st['strikes'], st['ev']), ({}, {}, [{'code': C('OWN-SERVER-TRUSTED'), 'server': 's1'}]))
        _a, st = self.decide({'prob': {'s1': 1}, 'strikes': {'s1': [1, 50]}}, P(t1=False, t2=True), 100)
        self.assertEqual(st['prob'], {'s1': 2})

    def test_the_optional_budget_holds_the_reserve_repair(self):
        """ov_ctl.py:1206 (budget() -> always None): the carrier t1 answers, the reserve t2 is dead; one optional action per 600 s is
        spent (at 90) -> VPN-OWN-064 rule=budget_optional until 690; with the budget free the restart runs."""
        cfg = {'budget_optional': 1, 'budget_window': 600}
        a, _st = self.decide({'fails': {'t2': 5}, 'opt': {'t2': [90]}}, P(t1=True, t2=False), 100, cfg)
        self.assertEqual((a['do'], a['code'], a['tunnel'], a['retry_at'], a['rule']), ('none', C('OWN-BUDGET'), 't2', 690, 'budget_optional'))
        a, _st = self.decide({'fails': {'t2': 5}}, P(t1=True, t2=False), 100, cfg)
        self.assertEqual((a['do'], a['tunnel'], a.get('optional')), ('restart', 't2', True))
        # the rule switched off by the owner: never holds (VPN-OWN-166)
        a, st = self.decide({'fails': {'t2': 5}, 'opt': {'t2': [90]}}, P(t1=True, t2=False), 100,
                            dict(cfg, stops={'rules': {'budget_optional': False}}))
        self.assertEqual(a['do'], 'restart')

    def test_a_live_carrier_reserve_repair_is_no_later_round(self):
        """ov_ctl.py:1038 (later = [True]): the carrier answers - the reserve's repair is never paced by round_pause (that pause is for a
        later round when NOTHING answers)."""
        a, _st = self.decide({'fails': {'t2': 5}, 'att': [95]}, P(t1=True, t2=False), 100, {'round_pause': 60})
        self.assertEqual((a['do'], a['tunnel']), ('restart', 't2'))

    def test_the_first_total_cap_never_ends_a_walk_with_an_untried_server(self):
        """ov_ctl.py:1254 (pick(carrier, True, True) -> False for `first` / `fresh_only`): the carrier t1 is dead for 90 s (first_total 60),
        the reserve t2 answers. s7 failed in an EARLIER episode (20 < walk_ep 50): in this walk it is untried - the cap is overridden
        (VPN-OWN-165 how=golden) and s7 is taken. Every server tried in this walk: the cap ends the walk, the pair moves (034)."""
        cfg = {'first_total': 60, 'restart': 'off'}
        st = {'fails': {'t1': 5}, 'cdead': {'t1': 10}, 'walk_ep': {'t1': 50}, 'failed_at': {'t1': {'s1': 60, 's2': 70, 's3': 71, 's7': 20}}}
        a, s = self.decide(st, P(t1=False, t2=True), 100, cfg)
        self.assertEqual((a['do'], a['tunnel'], a['server']), ('server', 't1', 's7'))
        self.assertEqual(s['ev'], [{'code': C('OWN-STOP-OVERRIDE'), 'rule': 'first_total', 'how': 'golden', 'tunnel': 't1'}])
        st['failed_at']['t1']['s7'] = 72
        a, s = self.decide(st, P(t1=False, t2=True), 100, cfg)
        self.assertEqual((a['do'], a['code'], a['tunnel']), ('switch', C('OWN-CHANNEL-SWITCH'), 't2'))
        # nothing answers, every server of t1 tried, the cap expired: no golden override is claimed and no walk end of t1 is said by the
        # capped first step (the later round of t1 follows from the generic repair)
        st2 = {'fails': {'t1': 5, 't2': 5}, 'cdead': {'t1': 10}, 'walk_ep': {'t1': 50, 't2': 50},
               'failed_at': {'t1': {'s1': 60, 's2': 70, 's3': 71, 's7': 72}, 't2': {'s4': 60}}}
        a, s = self.decide(st2, P(t1=False, t2=False), 100, cfg)
        # -110 integration (fix/a12-110-bridgeend GR-110, the golden rule): no later round of t1 while the other member t2 has an untried
        # server (s5) - before GR-110 this step was the 2nd round of t1 (s2); still no golden override claimed and no walk end said
        self.assertEqual((a['do'], a['tunnel'], a['server'], s['ev']), ('server', 't2', 's5', []))
        a, s = self.decide(st2, P(t1=False, t2=False), 100, dict(cfg, first_total=0))  # (the control: no cap = the walk end is said)
        self.assertEqual(codes(s), [C('OWN-WALK-DONE')])

    def test_the_way_back_from_the_bridge_waits_switch_hold(self):
        """ov_ctl.py:1322 (`not S.active('switch_hold')` -> `S.active(...)`): the LAN is on t2 as the bridge of t1; t1 has answered for 70 s
        (bridge_confirm 60). The last switch 5 s ago (hold 10): wait; 10 s ago / never: back (034 bridge=back); the rule off: back."""
        st = {'bridge': {'from': 't1', 'since': 20}, 'stats': {'t1': {'ring': '1111', 'ok_since': 30}}}
        want = {95: 'none', 90: 'switch', None: 'switch'}
        for ls, do in want.items():
            a, _s = self.decide(dict(st, last_switch=ls), P(t1=True, t2=True), 100, {'bridge': 'on'}, model('t2'))
            self.assertEqual((a['do'], a.get('bridge')), (do, 'back' if do == 'switch' else None), ls)
        a, _s = self.decide(dict(st, last_switch=95), P(t1=True, t2=True), 100, {'bridge': 'on', 'stops': {'rules': {'switch_hold': False}}},
                            model('t2'))
        self.assertEqual((a['do'], a['tunnel'], a['bridge']), ('switch', 't1', 'back'))

    def test_the_stable_bridge_starts_its_calm_window(self):
        """ov_ctl.py:1315 (the `up` mark never set): a bridge whose budget was spent waits bridge_stable (300 s) of «not dead» - the first
        tick marks it, 300 s later the LAN goes back."""
        st = {'bridge': {'from': 't1', 'since': 20, 'stable': True}, 'stats': {'t1': {'ring': '1111', 'ok_since': 30}}}
        a, st = self.decide(st, P(t1=True, t2=True), 100, {'bridge': 'on'}, model('t2'))
        self.assertEqual((a['do'], st['bridge'].get('up')), ('none', 100))
        a, st = self.decide(st, P(t1=True, t2=True), 400, {'bridge': 'on'}, model('t2'))
        self.assertEqual((a['do'], a['tunnel'], a['bridge']), ('switch', 't1', 'back'))

    def test_the_bridge_end_of_a_wireguard_walk_is_said(self):
        """ov_ctl.py:1339 (the VPN-OWN-159 bridge=end skipped): behind the live t2 every server of t1 was tried in this walk."""
        st = {'bridge': {'from': 't1', 'since': 20}, 'fails': {'t1': 5}, 'walk_ep': {'t1': 20},
              'failed_at': {'t1': {'s1': 21, 's2': 30, 's3': 40, 's7': 50}}}
        _a, s = self.decide(st, P(t1=False, t2=True), 100, {'bridge': 'on'}, model('t2'))
        self.assertNotIn('bridge', s)
        self.assertEqual((s['bridge_end'], s['ev']), (100, [{'code': C('OWN-WALK-DONE'), 'tunnel': 't1', 'tried': 4, 'bridge': 'end'}]))

    def test_the_inactive_bridge_note(self):
        """ov_ctl.py:1438 (`carrier == primary` / `(… or owner_held)` dropped): bridge on + server_first off -> VPN-OWN-253 only when the
        dead carrier is the primary or the owner's choice; a reserve that carries legitimately: no note."""
        cfg = {'bridge': 'on', 'server_first': 'off'}
        inactive = {'code': C('OWN-BRIDGE-INACTIVE'), 'why': 'server_first_off'}
        _a, s = self.decide({'fails': {'t1': 5}}, P(t1=False, t2=True), 100, cfg)
        self.assertEqual(s['ev'], [dict(inactive, tunnel='t1')])
        _a, s = self.decide({'fails': {'t2': 5}}, P(t1=True, t2=False), 100, cfg, model('t2'))
        self.assertEqual(s['ev'], [])
        _a, s = self.decide({'fails': {'t2': 5}}, P(t1=True, t2=False), 100, cfg, model('t2'), dict(FACTS, manual={'c1': 't2'}))
        self.assertEqual(s['ev'], [dict(inactive, tunnel='t2')])

    def test_the_cold_window_stays_while_its_attempt_is_pending(self):
        """ov_ctl.py:931 (`now >= wan_up` -> `<`): the WAN came up at 100 (wan_cold 180 + COLD_KEEP 120 = 400); at 401 an attempt
        started inside the window (270) is still pending: the WAN-up time stays for its verdict; without one it goes."""
        cfg = {'wan_cold': 180}
        st = self.call('ov_ctl.start_pending', ov_ctl._st({'wan_up': 100}),
                       {'do': 'server', 'tunnel': 't2', 'server': 's5', 'code': C('OWN-SERVER-CHANGE'), 'cold': True}, 270, cfg)
        _a, s = self.decide(st, {'t1': {'ok': True, 'gen': st['gen']}, 't2': {'ok': False, 'gen': st['gen']}}, 401, cfg)
        self.assertEqual(s.get('wan_up'), 100)
        _a, s = self.decide({'wan_up': 100}, P(t1=True, t2=True), 401, cfg)
        self.assertNotIn('wan_up', s)

    def test_a_pending_change_never_refutes_the_walk_memory(self):
        """ov_ctl.py:989 (`tid not in pending` dropped): t2's change to s5 is still judged (an answer of the OLD generation is no verdict);
        that old answer never refutes the walk memory of t2 (F79-1 needs the active server's own answer); once judged it may."""
        st = {'pending': {'t2': ['server', 's5', 95, 0, 1]}, 'gen': 1, 'stats': {'t2': {'ring': '1', 'ok_since': 50}},
              'failed_at': {'t2': {'s4': 60, 's5': 61}}}
        _a, s = self.decide(st, {'t1': {'ok': True, 'gen': 1}, 't2': {'ok': True, 'gen': 0}}, 100)
        self.assertEqual((list(s['pending']), s['failed_at']), (['t2'], {'t2': {'s4': 60, 's5': 61}}))
        _a, s = self.decide(dict(st, pending={}), {'t1': {'ok': True, 'gen': 1}, 't2': {'ok': True, 'gen': 1}}, 100)
        self.assertNotIn('failed_at', s)  # (the control: no pending change - the memory is refuted)


    def test_an_openvpn_member_the_executor_did_not_report(self):
        """ov_ctl.py:1075 (ovpn_known without `tid in ovnext`): the reserve OpenVPN v1 is dead; the executor's facts name no v1 - it is not
        handled as the executor's walk (the mutant: KeyError in ovpn_wait), the old restart path runs; named: the executor's host change / wait."""
        m = base()
        m['channels'] = m['channels'][:1]
        m = ov_model.effective(ov_import.upgrade(m))
        pr = {'t1': {'ok': True, 'gen': 0}, 'v1': {'ok': False, 'gen': 0}}
        want = (({}, 'restart'), ({'ovpn_next': {}}, 'restart'), ({'ovpn_next': {'v1': True}}, 'server'), ({'ovpn_next': {'v1': False}}, 'none'))
        for f, do in want:
            a, _s = self.decide({'fails': {'v1': 5}}, pr, 100, {}, m, dict(FACTS, **f))
            self.assertEqual(a['do'], do, f)


class CtlLeave(Twin):
    def test_only_the_walked_member_changes_its_host_behind_the_bridge(self):
        """ov_ctl.py:2187 (`gone or []` -> `gone and []`): the LAN is on t2 as the bridge of t1. The owner took away t1's server: t1 (the
        walked member) changes it behind the bridge; t2's server taken away: nothing now (the bridge member stays); without the bridge
        t2 changes."""
        def leave(st, gone, probes):
            a, _s = self.call('ov_ctl.decide_leave', model('t2'), st, probes, 100, {'bridge': 'on'}, None, True, FACTS, gone)
            return a['do'], a.get('tunnel'), a.get('server')
        br = {'bridge': {'from': 't1', 'since': 50}}
        self.assertEqual(leave(br, ['t1'], P(t1=False, t2=True)), ('server', 't1', 's2'))
        self.assertEqual(leave(br, ['t1', 't2'], P(t1=False, t2=True)), ('server', 't1', 's2'))
        self.assertEqual(leave(br, ['t2'], P(t1=False, t2=True)), ('none', None, None))
        self.assertEqual(leave({}, ['t2'], P(t1=True, t2=True)), ('server', 't2', 's5'))


# ---- ov_trans (the stopwatch of the transitions) ----------------------------------------------------------------------------------
O, E, view = TT.O, TT.E, TT.view
WALL = TT.WALL
INT_MAX = ov_trans.INT_MAX


def RAW(key, n, t, fields):
    """A journal line with the fields exactly as given (order, missing values)."""
    return {'e': C(key), 'n': n, 't': t, 'f': fields}


def OV(now, chans, tun=None, **k):
    """An observation with a hand-made view: chans = {ch: (carrier, [members], ok)}, tun = {tid: server} (proto wg)."""
    v = {'wan': 'up', 'bridge': None, 'channels': {ch: {'carrier': c, 'members': m, 'ok': ok} for ch, (c, m, ok) in chans.items()},
         'tunnels': {t: {'server': s, 'proto': 'wg'} for t, s in (tun or {}).items()}}
    v.update(k)
    return {'o': now, 'v': v}


def SW(key, n, t, to, frm=None, ch='c1', **k):
    f = dict(k, to=to, phase='COMMITTED')
    if frm is not None:
        f['from'] = frm
    if ch is not None:
        f['channel'] = ch
    return E(key, n, t, **f)


class TransSeq(TT.Twin):
    """The stopwatch sequences: Python at once, the Lua twin once per test (ov_driver_trans.lua op seqs) - one process, not one per call."""

    def setUp(self):
        super().setUp()
        self.lq = []

    def seq(self, steps):
        py = TT.run_py(steps)
        self.lq.append((json.loads(json.dumps(steps)), json.loads(json.dumps(py))))
        return py

    def tearDown(self):
        if self.lq and TT.LUA:
            lua = TT.run_lua({'op': 'seqs', 'cases': [st for st, _py in self.lq]})
            self.assertEqual(len(lua), len(self.lq))
            for (st, py), got in zip(self.lq, lua):
                self.assertEqual(TT.norm(got), TT.norm(py), 'the Lua twin differs: ' + json.dumps(st)[:400])
        super().tearDown()

    def kinds(self, steps, *keys):
        r = self.seq(steps)
        return [tuple(x[k] for k in keys) for x in r['recs']], r['open']


class TransWan(TransSeq):
    def test_a_transition_opened_while_the_wan_is_down(self):
        """ov_trans.py:85-86 (_open: wan / wt of a transition begun during the outage): 105..120 without the WAN is not counted."""
        got = self.kinds([O(100), E('OWN-WAN-DOWN', 100, 100), E('OWN-PROBE-FAIL', 105, 105, tunnel='t1'), E('OWN-WAN-BACK', 120, 120),
                          O(130, t1='s2')], 'kind', 'ds', 'wan')
        self.assertEqual(got, ([('server-change', 100, 1)], []))

    def test_the_walk_end_before_a_later_wan_outage(self):
        """ov_trans.py:92 (`end > wt` dropped), 153-154 (the again record's pause starts at the outage, not at the walk end), 102 (a second
        WAN-down keeps the first): the walk ends at 103, the WAN goes at 105 (said twice), back at 120."""
        got = self.kinds([O(100), E('OWN-PROBE-FAIL', 100, 100, tunnel='t1'), E('OWN-WALK-DONE', 103, 103, tunnel='t1', tried=1),
                          E('OWN-WAN-DOWN', 105, 105), E('OWN-WAN-DOWN', 112, 112), O(114, ok=False, wan='down'), E('OWN-WAN-BACK', 120, 120),
                          O(130, t1='s2')], 'kind', 'ds', 'again')
        # (the walk-exhausted record 100..103 says wan=1 although the outage began at 105 - reported, not pinned here)
        self.assertEqual(got, ([('walk-exhausted', 30, 0), ('server-change', 120, 1)], []))

    def test_two_wan_down_ticks_are_one_outage(self):
        """ov_trans.py:109 (a WAN-down seen again taken for its end): the pause runs 404..424."""
        got = self.kinds([O(400), E('OWN-PROBE-FAIL', 400, 400, tunnel='t1'), O(404, ok=False, wan='down'), O(414, ok=False, wan='down'),
                          O(424, t1='s2')], 'kind', 'ds', 'wan')
        self.assertEqual(got, ([('server-change', 40, 1)], []))

    def test_a_zero_or_negative_outage_pauses_nothing(self):
        """ov_trans.py:114 (max(0, ..) -> max(1, ..) / max(-1, ..)): down and back at the same second; a back line timed before the tick
        that saw the down."""
        got = self.kinds([O(400), E('OWN-PROBE-FAIL', 400, 400, tunnel='t1'), E('OWN-WAN-DOWN', 405, 405), E('OWN-WAN-BACK', 405, 405),
                          O(410, t1='s2')], 'ds', 'wan')
        self.assertEqual(got, ([(100, 1)], []))
        got = self.kinds([O(400), E('OWN-PROBE-FAIL', 400, 400, tunnel='t1'), O(404, ok=False, wan='down'), E('OWN-WAN-BACK', 404, 403.5),
                          O(410, t1='s2')], 'ds', 'wan')
        self.assertEqual(got, ([(100, 1)], []))

    def test_a_view_without_the_wan_field_never_ends_the_outage(self):
        """ov_trans.py:126 (no 'wan' in the view taken for «up»)."""
        nowan = O(410, ok=False)
        nowan['v'].pop('wan')
        got = self.kinds([O(400), E('OWN-PROBE-FAIL', 400, 400, tunnel='t1'), E('OWN-WAN-DOWN', 405, 405), nowan, E('OWN-WAN-BACK', 425, 425),
                          O(430, t1='s2')], 'ds', 'wan')
        self.assertEqual(got, ([(100, 1)], []))

    def test_another_line_never_ends_the_outage(self):
        """ov_trans.py:260 (any other code taken for VPN-OWN-061)."""
        got = self.kinds([O(400), E('OWN-PROBE-FAIL', 400, 400, tunnel='t1'), E('OWN-WAN-DOWN', 405, 405), E('OWN-ACCOUNT-OK', 410, 410),
                          E('OWN-WAN-BACK', 425, 425), O(430, t1='s2')], 'ds', 'wan')
        self.assertEqual(got, ([(100, 1)], []))

    def test_the_rounding_and_a_negative_duration(self):
        """ov_trans.py:95 (ds of sec <= 0 -> 0, never -1 / 1 / negative; .25 s rounds to 3 tenths)."""
        sw = [O(100), E('OWN-PROBE-FAIL', 100, 100, tunnel='t1')]
        self.assertEqual(self.kinds(sw + [SW('OWN-CHANNEL-SWITCH', 100, 100.25, 'v1', 't1')], 'kind', 'ds')[0], [('protocol-change', 3)])
        self.assertEqual(self.kinds(sw + [SW('OWN-CHANNEL-SWITCH', 100, 100, 'v1', 't1')], 'ds')[0], [(0,)])
        self.assertEqual(self.kinds(sw + [SW('OWN-BRIDGE', 100, 99.5, 'v1', 't1')], 'kind', 'ds')[0], [('bridge-start', 0)])


class TransTaint(TransSeq):
    def test_a_restart_then_silent_ticks_keeps_the_channel_tainted(self):
        """ov_trans.py:142 (the taint cleared by a tick that is not bridged but still silent), 202 (a dead verdict on a tainted channel)."""
        head = [O(600), E('OWN-PROBE-FAIL', 602, 602, tunnel='t1'), {'restart': True}, O(610, ok=False)]
        self.assertEqual(self.seq(head + [O(612, ok=False), E('OWN-SERVER-CHANGE', 612, 613, tunnel='t1', server='s3', phase='COMMITTED'),
                                          O(615, t1='s3')]), {'recs': [], 'open': []})
        self.assertEqual(self.seq(head + [E('OWN-PROBE-FAIL', 610, 610, tunnel='t1'), O(615, t1='s3')]), {'recs': [], 'open': []})

    def test_a_bridge_of_another_channel_never_taints_a_lane(self):
        """ov_trans.py:137 (bridged = any bridge in the view): the pair is on its bridge (t1 walked) at the first tick; the lane c2 answers -
        its later failure is timed."""
        got = self.kinds([O(500, carrier='v1', bridge='t1', lanes=(('c2', 't2', 's7', True),)), E('OWN-PROBE-FAIL', 502, 502, tunnel='t2'),
                          O(510, carrier='v1', bridge='t1', lanes=(('c2', 't2', 's8', True),))], 'channel', 'kind', 'ds')
        self.assertEqual(got, ([('c2', 'server-change', 80)], []))

    def test_a_channel_that_vanished_starts_anew(self):
        """ov_trans.py:175 (the open transition of a vanished channel kept), 172 (its taint history kept)."""
        c2 = (('c2', 't2', 's7', True),)
        self.assertEqual(self.seq([O(500, lanes=c2), E('OWN-PROBE-FAIL', 502, 502, tunnel='t2'), O(504), O(506, lanes=(('c2', 't2', 's8', True),))]),
                         {'recs': [], 'open': []})
        self.assertEqual(self.seq([O(500, lanes=c2), O(504), O(506, lanes=(('c2', 't2', 's7', False),)), E('OWN-PROBE-FAIL', 506, 506, tunnel='t2'),
                                   O(510, lanes=(('c2', 't2', 's8', True),))]), {'recs': [], 'open': []})
        # ov_trans.py:133 (a channel whose carrier is missing is no channel: its open transition goes, never closed «to nobody»)
        nocar = O(104)
        nocar['v']['channels']['c1']['carrier'] = None
        self.assertEqual(self.seq([O(100), E('OWN-PROBE-FAIL', 100, 100, tunnel='t1'), nocar]), {'recs': [], 'open': []})

    def test_a_restart_behind_the_bridge_stays_tainted_while_bridged(self):
        """ov_trans.py:142 (`ok` alone clears the taint): after a restart the LAN is still on the bridge and answers twice - the way back is
        not timed (its start is unknown); the first answer outside the bridge clears it."""
        got = self.kinds([O(700), E('OWN-PROBE-FAIL', 700, 700, tunnel='t1'), SW('OWN-BRIDGE', 700, 701, 'v1', 't1'), {'restart': True},
                          O(705, carrier='v1', bridge='t1'), O(708, carrier='v1', bridge='t1'), SW('OWN-CHANNEL-SWITCH', 712, 712.5, 't1', 'v1'),
                          O(714, t1='s2'), E('OWN-PROBE-FAIL', 720, 720, tunnel='t1'), O(724, t1='s3')], 'kind', 'ds')
        self.assertEqual(got, ([('bridge-start', 10), ('server-change', 40)], []))


class TransKinds(TransSeq):
    def test_kinds_seen_only_by_the_probe(self):
        """ov_trans.py:160 (another carrier answering = protocol-change), 168 (the walked member answering behind the bridge = bridge-back,
        the bridge member answering = nothing)."""
        got = self.kinds([O(100), E('OWN-PROBE-FAIL', 100, 100, tunnel='t1'), O(110, carrier='v1')], 'kind', 'ds', 'to')
        self.assertEqual(got, ([('protocol-change', 100, 'v1')], []))
        got = self.kinds([O(200), E('OWN-PROBE-FAIL', 200, 200, tunnel='t1'), SW('OWN-BRIDGE', 200, 201, 'v1', 't1'),
                          O(206, carrier='v1', bridge='t1'), O(230, carrier='t1', t1='s2')], 'kind', 'ds', 'to', 'to_server')
        self.assertEqual(got, ([('bridge-start', 10, 'v1', 'h1'), ('bridge-back', 300, 't1', 's2')], []))

    def test_a_switch_with_nothing_open(self):
        """ov_trans.py:227 (`code in (063, lane home)` dropped), 242 (untainted), 243 (leave=true of the line)."""
        got = self.kinds([O(100), SW('OWN-CHANNEL-SWITCH', 100, 101.5, 'v1', 't1')], 'kind', 'ds', 'leave', 'from')
        self.assertEqual(got, ([('protocol-change', 15, 0, 't1')], []))
        got = self.kinds([O(100), SW('OWN-CHANNEL-SWITCH', 100, 101.5, 'v1', 't1', leave=True)], 'kind', 'leave')
        self.assertEqual(got, ([('protocol-change', 1)], []))

    def test_a_return_over_an_open_transition(self):
        """ov_trans.py:227 (`o is None` dropped / and->or), 228 (a tainted channel): the reserve v1 carried and died, the controller
        returns to the primary - that IS the end of v1's failure (protocol-change), never a separate return record."""
        got = self.kinds([O(800, carrier='v1'), E('OWN-PROBE-FAIL', 800, 800, tunnel='v1'), SW('OWN-RETURN-PRIMARY', 802, 803.5, 't1', 'v1'),
                          O(805)], 'kind', 'ds', 'from', 'to')
        self.assertEqual(got, ([('protocol-change', 35, 'v1', 't1')], []))
        self.assertEqual(self.seq([O(800, carrier='v1', ok=False), SW('OWN-RETURN-PRIMARY', 802, 803.5, 't1', 'v1')]), {'recs': [], 'open': []})

    def test_the_bridge_line(self):
        """ov_trans.py:231-234: leave=true of a bridge with nothing open, a second bridge line (one start), a bridge on a tainted channel."""
        got = self.kinds([O(300), SW('OWN-BRIDGE', 300, 301, 'v1', 't1', leave=True)], 'kind', 'ds', 'leave', 'bridge')
        self.assertEqual(got, ([('bridge-start', 10, 1, 1)], ['c1']))
        got = self.kinds([O(300), E('OWN-PROBE-FAIL', 300, 300, tunnel='t1'), SW('OWN-BRIDGE', 300, 301, 'v1', 't1'),
                          SW('OWN-BRIDGE', 305, 306, 'v1', 't1')], 'kind', 'ds')
        self.assertEqual(got, ([('bridge-start', 10)], ['c1']))
        self.assertEqual(self.seq([O(300, ok=False), SW('OWN-BRIDGE', 300, 301, 'v1', 't1')]), {'recs': [], 'open': []})

    def test_a_third_member_after_the_bridge_is_a_protocol_change(self):
        """ov_trans.py:239 (`to == from` dropped / and->or): bridge t1 -> v1, then the channel moves to t3 - not the way back."""
        ch = {'c1': ('t1', ['t1', 'v1', 't3'], True)}
        got = self.kinds([OV(300, ch, {'t1': 's1', 't3': 's9'}), E('OWN-PROBE-FAIL', 300, 300, tunnel='t1'), SW('OWN-BRIDGE', 300, 301, 'v1', 't1'),
                          SW('OWN-CHANNEL-SWITCH', 310, 311, 't3', 'v1')], 'kind', 'ds', 'to', 'bridge')
        self.assertEqual(got, ([('bridge-start', 10, 'v1', 1), ('protocol-change', 110, 't3', 1)], []))

    def test_the_switch_line_fields(self):
        """ov_trans.py:217 (COMMITTED without `to`, or to=''), 220-223 (no channel field: the channel of `from`; an unknown channel),
        225 (`from` of the line first, else the carrier)."""
        head = [O(100), E('OWN-PROBE-FAIL', 100, 100, tunnel='t1')]
        for bad in ([['channel', 'c1'], ['from', 't1'], ['phase', 'COMMITTED']], [['channel', 'c1'], ['from', 't1'], ['phase', 'COMMITTED'], ['to', '']]):
            got = self.kinds(head + [RAW('OWN-CHANNEL-SWITCH', 104, 104, bad), O(110, t1='s2')], 'kind', 'ds', 'to')
            self.assertEqual(got, ([('server-change', 100, 't1')], []))
        got = self.kinds(head + [SW('OWN-CHANNEL-SWITCH', 104, 104.5, 'v1', 't1', ch=None)], 'channel', 'kind', 'ds')
        self.assertEqual(got, ([('c1', 'protocol-change', 45)], []))
        self.assertEqual(self.seq(head + [SW('OWN-CHANNEL-SWITCH', 104, 104.5, 'v1', 't1', ch='c9')]), {'recs': [], 'open': ['c1']})
        got = self.kinds([O(800, carrier='v1'), SW('OWN-RETURN-PRIMARY', 802, 803.5, 't1')], 'kind', 'from', 'to')
        self.assertEqual(got, ([('return-primary', 'v1', 't1')], []))
        got = self.kinds([O(800), SW('OWN-RETURN-PRIMARY', 802, 803.5, 't1', 'v1')], 'kind', 'from')
        self.assertEqual(got, ([('return-primary', 'v1')], []))


class TransWalk(TransSeq):
    def test_the_walk_end_variants(self):
        """ov_trans.py:255 (a second walk end moves it / the again record gets one), 249 (another tunnel's walk end), 246 (a look-alike line
        with tunnel=), 251 (a plain walk end behind the bridge; bridge=end without the bridge), 148 (the walk end and the answer in one tick)."""
        got = self.kinds([O(700), E('OWN-PROBE-FAIL', 700, 700, tunnel='t1'), E('OWN-WALK-DONE', 712, 712, tunnel='t1', tried=2),
                          E('OWN-WALK-DONE', 714, 714, tunnel='t1', tried=2), O(716, ok=False), E('OWN-WALK-DONE', 730, 730, tunnel='t1', tried=2),
                          O(732, ok=False), E('OWN-SERVER-CHANGE', 739, 740, tunnel='t1', server='s3', phase='COMMITTED'), O(742, t1='s3')],
                         'kind', 'ds', 'again')
        self.assertEqual(got, ([('walk-exhausted', 120, 0), ('server-change', 300, 1)], []))
        for line in (E('OWN-WALK-DONE', 712, 712, tunnel='v1', tried=2), E('OWN-ACCOUNT-OK', 712, 712, tunnel='t1')):
            got = self.kinds([O(700), E('OWN-PROBE-FAIL', 700, 700, tunnel='t1'), line, O(716, ok=False), O(720, t1='s2')], 'kind', 'ds')
            self.assertEqual(got, ([('server-change', 200)], []))
        got = self.kinds([O(300), E('OWN-PROBE-FAIL', 300, 300, tunnel='t1'), SW('OWN-BRIDGE', 300, 301, 'v1', 't1'),
                          E('OWN-WALK-DONE', 330, 330, tunnel='t1', tried=3), O(332, carrier='v1', bridge='t1')], 'kind')
        self.assertEqual(got, ([('bridge-start',)], ['c1']))
        got = self.kinds([O(300), E('OWN-PROBE-FAIL', 300, 300, tunnel='t1'), E('OWN-WALK-DONE', 330, 330, tunnel='t1', tried=3, bridge='end'),
                          O(332, ok=False)], 'kind', 'ds')
        self.assertEqual(got, ([('walk-exhausted', 300)], ['c1']))
        got = self.kinds([O(800), E('OWN-PROBE-FAIL', 800, 800, tunnel='t1'), E('OWN-WALK-DONE', 810, 810, tunnel='t1', tried=1),
                          O(812, t1='s2')], 'kind', 'ds')
        self.assertEqual(got, ([('server-change', 120)], []))

    def test_what_counts_as_tried(self):
        """ov_trans.py:210 (a restart is no try), 184-189 (_owner: an attempt on the other member counts; on the carrier of ANOTHER channel
        without its own transition it does not - with one it counts for both)."""
        self.assertEqual(self.kinds([O(100), E('OWN-PROBE-FAIL', 100, 100, tunnel='t1'), E('OWN-TUNNEL-RESTART', 100, 101, tunnel='t1'), O(104)],
                                    'kind', 'tried')[0], [('recovered', 0)])
        self.assertEqual(self.kinds([O(100), E('OWN-PROBE-FAIL', 100, 100, tunnel='t1'),
                                     E('OWN-SERVER-CHANGE', 100, 101, tunnel='v1', server='h2', phase='COMMITTED'), O(104, carrier='v1')],
                                    'kind', 'tried')[0], [('protocol-change', 0)])
        # -110 integration (fix/a12-110-stats-fsck, K110-2): the 012 / 074 of the OpenVPN member is no attempt - its host attempts are
        # its 290 lines, and the other member is walked only once the WireGuard walk ended (159): a 290 of v1 after the 159 of t1 counts
        self.assertEqual(self.kinds([O(100), E('OWN-PROBE-FAIL', 100, 100, tunnel='t1'), E('OWN-WALK-DONE', 100, 100, tunnel='t1', tried=1),
                                     TT.A(100, 101, 'v1', 'h2', 1, True),
                                     E('OWN-SERVER-CHANGE', 100, 101, tunnel='v1', server='h2', phase='COMMITTED'), O(104, carrier='v1')],
                                    'kind', 'tried')[0], [('protocol-change', 1)])
        tun = {'t1': 's1', 't2': 's4', 't3': 's6'}
        lane = {'c1': ('t1', ['t1', 't2'], True), 'c2': ('t2', ['t2'], False)}
        ok = {'c1': ('t1', ['t1', 't2'], True), 'c2': ('t2', ['t2'], True), 'c3': ('t3', ['t3'], True)}
        try_t2 = E('OWN-SERVER-CHANGE', 101, 102, tunnel='t2', server='s5', phase='COMMITTED', **{'async': True})
        got = self.kinds([OV(100, lane, tun), E('OWN-PROBE-FAIL', 100, 100, tunnel='t1'), try_t2, OV(110, lane, dict(tun, t1='s2'))],
                         'channel', 'kind', 'tried')
        self.assertEqual(got, ([('c1', 'server-change', 0)], []))  # the lane c2 (tainted, nothing open) maintains its own carrier
        got = self.kinds([OV(100, ok, tun), E('OWN-PROBE-FAIL', 100, 100, tunnel='t1'), try_t2, OV(110, ok, dict(tun, t1='s2', t2='s5'))],
                         'channel', 'kind', 'tried')
        self.assertEqual(got, ([('c1', 'server-change', 1), ('c2', 'server-change', 1)], []))  # the lane's own change opened its record
        # ov_trans.py:184: the failed tunnel itself counts even when it also carries a lane without a transition (a pair tunnel as a lane's
        # active member, the lane tainted)
        both = {'c1': ('t1', ['t1', 'v1'], True), 'c2': ('t1', ['t1'], False)}
        got = self.kinds([OV(100, both, tun), E('OWN-PROBE-FAIL', 100, 100, tunnel='t1'),
                          E('OWN-SERVER-CHANGE', 100, 101, tunnel='t1', server='s2', phase='COMMITTED'), OV(104, both, dict(tun, t1='s2'))],
                         'channel', 'kind', 'tried')
        self.assertEqual(got, ([('c1', 'server-change', 1)], []))
        # ov_trans.py:135: members that are not a list are no members (an attempt on v1 is not the pair's)
        dm = O(100)
        dm['v']['channels']['c1']['members'] = {'t1': 1, 'v1': 1}
        got = self.kinds([dm, E('OWN-PROBE-FAIL', 100, 100, tunnel='t1'), E('OWN-SERVER-CHANGE', 100, 101, tunnel='v1', server='h2', phase='COMMITTED'),
                          O(104, t1='s2')], 'kind', 'tried')
        self.assertEqual(got, ([('server-change', 0)], []))

    def test_a_second_dead_verdict_keeps_the_start(self):
        """ov_trans.py:202 (`ch not in open` dropped: a later verdict of the same failure restarted the stopwatch)."""
        got = self.kinds([O(100), E('OWN-PROBE-FAIL', 100, 100, tunnel='t1'), E('OWN-HANDSHAKE-NO-TRAFFIC', 104, 104, tunnel='t1'),
                          E('OWN-TX-NO-RX', 106, 106, tunnel='t1'), O(110, t1='s2')], 'kind', 'ds')
        self.assertEqual(got, ([('server-change', 100)], []))

    def test_a_switch_back_to_the_failed_member_without_a_bridge(self):
        """ov_trans.py:239 (`phase == 'bridge'` dropped): no bridge was made - a commit onto the failed member is no «bridge-back»."""
        got = self.kinds([O(100), E('OWN-PROBE-FAIL', 100, 100, tunnel='t1'), SW('OWN-CHANNEL-SWITCH', 104, 104.5, 't1', 'v1')],
                         'kind', 'ds', 'bridge')
        self.assertEqual(got, ([('protocol-change', 45, 0)], []))


class TransInput(TransSeq, Twin):
    def test_damaged_lines_and_views(self):
        """ov_trans.py:66 / 205 (to='' is no `to`; a START line WITH a `to` is not a start), 71-73 (_f: no fields, broken pairs, a pair
        without its value), 79 (a tunnel entry that is not a table), 122-133 (a view / its parts of the wrong type, a channel without a
        carrier)."""
        got = self.kinds([O(100), E('OWN-SERVER-CHANGE', 100, 101, tunnel='t1', server='s2', to='', phase='COMMITTED'), O(104, t1='s2')], 'kind', 'tried')
        self.assertEqual(got, ([('server-change', 1)], []))
        self.assertEqual(self.seq([O(100), E('OWN-SERVER-CHANGE', 100, 101, tunnel='t1', server='s2', to='v1', phase='COMMITTED'), O(104, t1='s2')]),
                         {'recs': [], 'open': []})
        self.assertEqual(self.seq([O(100), RAW('OWN-PROBE-FAIL', 100, 100, [['tunnel', 't1'], ['tunnel']]), O(104, t1='s2')]), {'recs': [], 'open': []})
        bad = O(100)
        bad['v']['tunnels']['t1'] = 'bogus'
        bad['v']['channels'].update(c8={'carrier': '', 'members': ['t1'], 'ok': True}, c9='bogus')
        got = self.kinds([bad, E('OWN-PROBE-FAIL', 100, 100, tunnel='t1'), O(104, t1='s2')], 'channel', 'kind', 'from_server', 'to_server')
        self.assertEqual(got, ([('c1', 'server-change', None, 's2')], []))
        s = ov_trans.new()
        for fields in (None, [[], 5, 'x', [5, 'y'], ['tunnel']]):
            self.assertEqual(self.call('ov_trans.feed', s, 100, 100, C('OWN-PROBE-FAIL'), fields), [])
        for v in (None, 'x', {'tunnels': 'x', 'channels': 'y', 'wan': 7}):
            self.assertEqual(self.call('ov_trans.observe', s, 100, v), [])


class TransSummary(Twin):
    def test_the_damaged_summary(self):
        """ov_trans.py:272-283 (_id: the safe characters at their edges, ''; _n: 0 and INT_MAX in, a bool / negative / over out; _rec: a
        non-table, an unknown kind, a bool ds), 304-313 (kinds of the wrong type; sum / max / last fall back to 0, a bad lw is dropped)."""
        x = {'v': 1, 'kinds': {'server-change': {'n': 3, 'sum': 'x', 'max': None, 'last': -5, 'lw': -1}, 'recovered': {'n': 0},
                               'bridge-end': {'n': 2, 'sum': 0, 'max': INT_MAX, 'last': 1, 'lw': 0}},
             'recent': [5, {'k': 'nope', 'ds': 1}, {'k': 'recovered', 'ds': True}, {'k': 'recovered', 'ds': -1},
                        {'k': 'recovered', 'ds': 0, 'f': '', 'fs': 'azAZ09_.:-@[`{/ ', 'n': 0, 'w': INT_MAX, 'wan': 1},
                        {'k': 'server-change', 'ds': INT_MAX, 'n': INT_MAX + 1, 'w': -1}]}
        sm = self.call('ov_trans.summary_clean', x)
        self.assertEqual(sm, {'v': 1, 'kinds': {'server-change': {'n': 3, 'sum': 0, 'max': 0, 'last': 0},
                                                'bridge-end': {'n': 2, 'sum': 0, 'max': INT_MAX, 'last': 1, 'lw': 0}},
                              'recent': [{'k': 'recovered', 'ds': 0, 'fs': 'azAZ09_.:-______', 'n': 0, 'w': INT_MAX, 'wan': 1},
                                         {'k': 'server-change', 'ds': INT_MAX}], 'd': [[INT_MAX, 'recovered', 0, 1, '']]})  # a13-149: + the day rows
        self.assertEqual(self.call('ov_trans.summary_clean', {'v': 1, 'kinds': 'bogus', 'recent': 'bogus'}), ov_trans.summary_new())

    def test_add_guards(self):
        """ov_trans.py:321 (an unknown kind), 323 (a negative ds = 0), 324 (the wall clock: 0 and INT_MAX kept; a bool, -1, over INT_MAX
        dropped), 325 (a new kind starts at 0: max of ds 0 is 0), 330 (no wall = no lw key)."""
        sm = ov_trans.summary_new()
        sm = self.call('ov_trans.add', sm, {'kind': 'bogus', 'ds': 5}, WALL)
        self.assertEqual(sm, ov_trans.summary_new())
        rec = {'kind': 'recovered', 'channel': 'c1', 'ds': -7, 'tried': 0, 'bridge': 0, 'wan': 0, 'leave': 0, 'again': 0}
        sm = self.call('ov_trans.add', sm, rec, None)
        self.assertEqual(sm['kinds'], {'recovered': {'n': 1, 'sum': 0, 'max': 0, 'last': 0}})
        for wall, lw in ((0, 0), (True, None), (-1, None), (INT_MAX, INT_MAX), (INT_MAX + 1, None)):
            sm = self.call('ov_trans.add', sm, dict(rec, ds=0), wall)
            self.assertEqual(sm['kinds']['recovered'].get('lw', 'absent'), 'absent' if lw is None else lw, wall)
            self.assertEqual(sm['recent'][-1].get('w'), lw, wall)
        self.assertEqual(sm['kinds']['recovered'], {'n': 6, 'sum': 0, 'max': 0, 'last': 0})

    def test_flash_every_and_the_day_boundaries(self):
        """ov_trans.py:345 (the same second is no new write: `now < last` -> `<=`), FLASH_EVERY 600 exactly; 348 DAY = 86400 exactly
        (a record 86399 s old counts, 86400 s old does not), 357 (partial looks at the OLDEST kept record), 360 (partial needs a FULL
        store - exactly KEEP = 50 - and an oldest record younger than the day)."""
        due = [[100, 100, True], [100, 699, True], [100, 700, True], [100, 99, True], [None, 5, True], [100, 900, False]]
        self.assertEqual([self.call('ov_trans.flash_due', *d) for d in due], [False, False, True, True, True, False])
        now = WALL + 200000

        def sm(ws):
            return {'v': 1, 'kinds': {}, 'recent': [{'k': 'server-change', 'ds': 10 + i, 'w': w} for i, w in enumerate(ws)]}
        day = self.call('ov_trans.day', sm([now - 86400, now - 86399]), now)
        self.assertEqual(day, {'n': 1, 'sum_ds': 11, 'gap_ds': 11, 'partial': False, 'max_ds': 11, 'lanes': 0,
                               'kinds': [{'kind': 'server-change', 'n': 1, 'avg_ds': 11, 'max_ds': 11}]})
        self.assertTrue(self.call('ov_trans.day', sm([now - 10] * 50), now)['partial'])
        self.assertFalse(self.call('ov_trans.day', sm([now - 10] * 49), now)['partial'])
        self.assertFalse(self.call('ov_trans.day', sm([now - 86400] + [now - 10] * 49), now)['partial'])
        self.assertTrue(self.call('ov_trans.day', sm([now - 86399] + [now - 10] * 49), now)['partial'])
        self.assertFalse(self.call('ov_trans.day', sm([now - 90000] + [now - 10] * 49), now)['partial'])
        nw = sm([now - 10] * 50)
        nw['recent'][0].pop('w')  # an oldest record without a wall time: «>= n», never a crash
        self.assertEqual(self.call('ov_trans.day', nw, now), {'n': 49, 'sum_ds': sum(range(11, 60)), 'gap_ds': sum(range(11, 60)), 'partial': True, 'max_ds': 59, 'lanes': 0,
                                                              'kinds': [{'kind': 'server-change', 'n': 49, 'avg_ds': sum(range(11, 60)) // 49, 'max_ds': 59}]})

    def test_rows_and_the_journal_text(self):
        """ov_trans.py:44 (SHOW = 10 records in the status), 373 (a kind without a wall time), 378 (a bool is no wall clock), 384 (the
        seconds text: 19 -> 1.9, 105 -> 10.5), 389 (no protocol known = '-')."""
        sm = {'v': 1, 'kinds': {'recovered': {'n': 2, 'sum': 9, 'max': 5, 'last': 4}},
              'recent': [{'k': 'recovered', 'ds': i} for i in range(12)]}
        r = self.call('ov_trans.rows', sm, True)
        self.assertEqual(r['kinds'], [{'kind': 'recovered', 'n': 2, 'avg_ds': 5, 'max_ds': 5, 'last_ds': 4}])  # 4.5 -> 5: one rounding everywhere (a13-149)
        self.assertEqual([x['ds'] for x in r['recent']], [11, 10, 9, 8, 7, 6, 5, 4, 3, 2])
        self.assertNotIn('day', r)
        rec = {'kind': 'recovered', 'channel': 'c1', 'from': 't1', 'from_server': 's1', 'to': 't1', 'to_server': 's1', 'from_proto': None,
               'to_proto': None, 'ds': 19, 'tried': 0, 'bridge': 0, 'wan': 0, 'leave': 0, 'again': 0}
        f = dict(self.call('ov_trans.fields', rec))
        self.assertEqual((f['proto'], f['seconds']), ('-/-', '1.9'))
        self.assertEqual([self.call('ov_trans.secs', d) for d in (19, 105, 0, 9)], ['1.9', '10.5', '0.0', '0.9'])


if __name__ == '__main__':
    unittest.main()
