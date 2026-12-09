# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-52 CARRY-ON-TARGET (-51 stand 18.11 05:05-05:16, P1.1 filler nt10-plugp13805, private/exp-20261117/pairlog-a1251-051519.txt).

After the power cut the own carry ran on the session target (the OpenVPN reserve) and kept the LAN (internet ~89 s), but GL's vendor view
never called the reserve connected: recovery_ready(target) stayed false, the cleanup waited PAIR-CLEANUP-WAIT RESERVE-NOT-CONNECTED and the
-51 bound (carry on the primary only) logged PAIR-CLEANUP-BOUND-WAIT: CARRY own=True carrier=<reserve> every ~62 s; Auto 400-820 s.
-52: with the own carry on the journal's target, the order the release writes routing to that target, 90 s of carry and the target's live
probe healthy, the same bounded release closes the journal (PAIR-CLEANUP-BOUND-TARGET). The owner Stop wins, an unhealthy target never
releases, a reserve GL already calls ready takes the usual return.

Realistic context (as T10): the REAL pair_policy transition, role and current_role, the REAL native_switch.release_unready_reserve, a
backend whose recovery_ready is false for BOTH ids (the reserve's vendor group not SETTLED: coordination not READY) and whose health is
true only for the reserve (the primary was the cut channel). Lua twin: lua/test_a1252_carry_on_target.lua."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'files/usr/lib/homensai-vpn'))
import native_switch as native  # noqa: E402
import pair_auto  # noqa: E402
import pair_policy  # noqa: E402

H = 'h' * 64


class CarryOnTargetT11(unittest.TestCase):
    def setUp(self):
        selection = {'source_rule': 's', 'target_rule': 't', 'direction': 'first', 'generic_rules': ['s', 't', 'other'],
                     'order': ['global', 's', 't', 'other'], 'source': {'id': 'primary'}, 'target': {'id': 'reserve'}}
        before = selection['order'];after = ['global', 't', 's', 'other']
        # the stand: the session order is the reserve's (role target), the held journal's live order the reserve's too
        self.context = pair_policy.transition(selection, list(after), 'target')
        self.journal = {'phase': 'HELD-ON-RESERVE', 'reason': 'RESERVE-NOT-CONNECTED', 'source': 'primary', 'target': 'reserve', 'tx': 't1',
                        'before': before, 'after': after, 'hash': H, 'pair_transition': self.context}
        self.assertEqual(pair_policy.metadata(self.journal), self.context)
        self.state = {'id': 's', 'phase': 'HELD', 'order': list(after), 'policy_hash': H}
        self.assertEqual(pair_policy.role(self.context, self.state['order']), 'target')
        self.assertEqual(pair_policy.current_role(self.journal), 'target')
        self.lines = [];self.native_logs = [];self.writes = []
        for item in (pair_auto._cleanup_bound_last, pair_auto._bound_why, pair_auto._bound_on):
            item.clear();self.addCleanup(item.clear)
        self.marker = {'own': True, 'carrier': 'reserve', 'own_at': 80.0}
        self.up = 175.0;self.owner = False;self.live = True

    def backend(self, reserve_healthy=True, vendor_ready=False, order=None):
        backend = Mock()
        backend.writer_unresolved.return_value = False
        backend.policy.return_value = {'settings': {}}
        backend.recovery_ready.side_effect = lambda ident, settings: vendor_ready if ident == 'reserve' else False
        backend.health.side_effect = lambda ident: reserve_healthy if ident == 'reserve' else False
        backend.order.return_value = (list(order or self.journal['after']), H)
        backend.devices.return_value = ['ovpnclient1']
        return backend

    def patches(self):
        return [patch.object(pair_auto, '_uptime', side_effect=lambda: self.up), patch.object(pair_auto, 'carry_marker', side_effect=lambda: self.marker),
                patch.object(pair_auto, 'carry_session_live', side_effect=lambda: self.live),
                patch.object(pair_auto, 'owner_stop', side_effect=lambda *a: self.owner), patch.object(pair_auto, '_log', side_effect=self.lines.append),
                patch.object(native, 'safe_log', side_effect=self.native_logs.append),
                patch.object(native, 'journal_write', side_effect=lambda j: self.writes.append(dict(j))), patch.object(native, 'abandon')]

    def run_bound(self, backend, journal=None, state=None, stop_revision=None, quick=False):
        """The cleanup's own sequence: cleanup_bound_due, then (when due) cleanup_bound_release."""
        journal = dict(self.journal) if journal is None else journal
        state = dict(self.state) if state is None else state
        ps = self.patches()
        for p in ps:p.start()
        try:
            age = pair_auto.cleanup_bound_due(backend, state, journal, self.context, stop_revision, quick)
            closed = pair_auto.cleanup_bound_release(backend, state, journal, age) if age is not None else None
        finally:
            for p in reversed(ps):p.stop()
        return age, closed, journal

    def test_t11_fires_on_the_healthy_target_and_closes_without_moving_traffic(self):
        backend = self.backend()
        age, closed, journal = self.run_bound(backend)
        self.assertEqual(age, 95.0);self.assertIs(closed, True)
        self.assertEqual(journal['phase'], 'ROLLED-BACK');self.assertEqual(journal['reason'], 'PAIR-CLEANUP-BOUND')
        self.assertEqual(journal['restored_order'], self.journal['after'], 'the order that already routes to the carrier')
        self.assertIs(journal['kernel_policy_verified'], False)
        backend.reorder.assert_not_called();backend.apply.assert_called_once();backend.guard.assert_called_once_with(['ovpnclient1'])
        backend.health.assert_any_call('reserve')
        self.assertNotIn(('primary',), [c.args for c in backend.health.call_args_list], 'the cut primary is never what is asked')
        self.assertEqual(self.lines, [], 'no wait line on the pass that fires')
        self.assertEqual(len(self.native_logs), 1)
        self.assertTrue(self.native_logs[0].startswith('PAIR-CLEANUP-BOUND-TARGET: CARRY-ON-TARGET reserve not connected in the vendor view after '
                                                       '95 s of own carry on the healthy reserve reserve;'), self.native_logs[0])
        self.assertEqual(pair_auto._cleanup_bound_last.get('at'), 175.0)
        self.assertEqual(pair_auto._bound_on, {}, 'the carrier role is spent by the release')

    def test_t11_unhealthy_target_never_releases(self):
        for health in (False, None):
            pair_auto._bound_why.clear()
            backend = self.backend(reserve_healthy=health)
            age, closed, journal = self.run_bound(backend)
            self.assertIsNone(age, health);self.assertEqual(journal['phase'], 'HELD-ON-RESERVE')
            backend.apply.assert_not_called();backend.reorder.assert_not_called()
            self.assertEqual(self.lines[-1], 'PAIR-CLEANUP-BOUND-WAIT: CARRY-ON-TARGET target not healthy')

    def test_t11_vendor_ready_is_the_usual_return(self):
        backend = self.backend(vendor_ready=True)
        age, closed, journal = self.run_bound(backend)
        self.assertIsNone(age);backend.apply.assert_not_called();self.assertEqual(journal['phase'], 'HELD-ON-RESERVE')
        self.assertEqual(self.lines[-1], 'PAIR-CLEANUP-BOUND-WAIT: RESERVE-READY (the usual return)')

    def test_t11_owner_stop_wins(self):
        for kwargs, owner in ((dict(stop_revision=7), False), (dict(quick=True), False), ({}, True), ({}, None)):
            self.owner = owner;pair_auto._cleanup_bound_last.clear()
            backend = self.backend()
            age, closed, journal = self.run_bound(backend, **kwargs)
            self.assertIsNone(age, (kwargs, owner));backend.apply.assert_not_called();backend.health.assert_not_called()

    def test_t11_a1253_no_role_check_of_its_own(self):
        """a12-53 (X1 review 1.1b): reason RESERVE-NOT-CONNECTED is written only for a restore order of role target, so the a12-52 role
        check of the target branch was always true; the branch no longer reads the session order's role (a reader that raises for that
        order changes nothing) and the target close writes no bound_carry."""
        state = dict(self.state)
        real = pair_policy.role

        def role(context, order):
            if order is state['order']:raise ValueError('the target branch must not read the session order role')
            return real(context, order)
        backend = self.backend()
        with patch.object(pair_policy, 'role', side_effect=role):
            age, closed, journal = self.run_bound(backend, state=state)
        self.assertEqual(age, 95.0);self.assertIs(closed, True)
        self.assertEqual(journal['phase'], 'ROLLED-BACK');self.assertNotIn('bound_carry', journal)

    def test_t11_a1253_writer_refuses_an_order_not_routing_to_the_carrier(self):
        """a12-53 (Nano on -53): the role check now lives in the writer. A crafted held journal (reason RESERVE-NOT-CONNECTED with a
        session order of the primary, role source) and the carry on the healthy reserve: the release would move the kernel away from
        the live channel; release_unready_reserve refuses before any reorder/apply, the journal stays HELD."""
        context = pair_policy.transition({'source_rule': 's', 'target_rule': 't', 'direction': 'first', 'generic_rules': ['s', 't', 'other'],
                                          'order': ['global', 's', 't', 'other'], 'source': {'id': 'primary'}, 'target': {'id': 'reserve'}},
                                         ['global', 's', 't', 'other'], 'target')
        self.context = context
        journal = dict(self.journal, pair_transition=context)
        state = dict(self.state, order=['global', 's', 't', 'other'])
        backend = self.backend()
        age, closed, journal = self.run_bound(backend, journal=journal, state=state)
        self.assertEqual(age, 95.0);self.assertIs(closed, False)
        backend.apply.assert_not_called();backend.reorder.assert_not_called();backend.order.assert_not_called()
        self.assertEqual(journal['phase'], 'HELD-ON-RESERVE');self.assertEqual(self.writes, [])
        self.assertEqual(self.native_logs, ['PAIR-CLEANUP-BOUND-RETRY: CARRY-ON-TARGET restore order role=source does not route to the '
                                            'carrier; the journal stays HELD-ON-RESERVE'])

    def test_t11_a1253_reason_implies_a_target_role_restore_order(self):
        """The invariant behind dropping the check: pair_hold_reason gives RESERVE-NOT-CONNECTED only for a desired (restore) order of
        role target; for the primary's order it is SOURCE-NOT-VERIFIED (or None)."""
        backend = Mock();backend.recovery_ready.return_value = False
        journal = dict(self.journal)
        with patch.object(native, 'source_ready', return_value=False):
            for desired, wanted in ((self.context['session_order'], 'target'), (self.context['primary_order'], 'source')):
                self.assertEqual(pair_policy.role(self.context, desired), wanted)
                live = self.context['primary_order'] if wanted == 'target' else self.context['session_order']
                reason = native.pair_hold_reason(backend, journal, list(live), self.context, None, list(desired), {}, {'return_policy': 'healthy_primary'})
                self.assertEqual(reason, 'RESERVE-NOT-CONNECTED' if wanted == 'target' else 'SOURCE-NOT-VERIFIED', wanted)

    def test_t11_cheap_conditions_still_hold(self):
        cases = {'age 89 s': dict(up=169.0), 'no own carry': dict(marker=dict(own=False, carrier='reserve', own_at=80.0)),
                 'no session mark': dict(live=False), 'carrier unknown': dict(marker=dict(own=True, carrier='other', own_at=80.0)),
                 'paced after a try': dict(last=150.0)}
        for name, case in cases.items():
            self.up = case.get('up', 175.0);self.live = case.get('live', True)
            self.marker = case.get('marker', {'own': True, 'carrier': 'reserve', 'own_at': 80.0})
            pair_auto._cleanup_bound_last.clear()
            if 'last' in case:pair_auto._cleanup_bound_last['at'] = case['last']
            backend = self.backend()
            age, closed, journal = self.run_bound(backend)
            self.assertIsNone(age, name);backend.apply.assert_not_called()

    def test_t11_the_primary_carry_path_is_unchanged(self):
        """The -51 bound (carry on the primary, its live probe) keeps its line and never asks the reserve's health."""
        self.marker = {'own': True, 'carrier': 'primary', 'own_at': 80.0}
        backend = self.backend()
        backend.health.side_effect = lambda ident: ident == 'primary'
        age, closed, journal = self.run_bound(backend)
        self.assertEqual(age, 95.0);self.assertIs(closed, True)
        self.assertTrue(self.native_logs[0].startswith('PAIR-CLEANUP-BOUND: reserve not ready after 95 s of own carry on the healthy primary primary'))
        self.assertNotIn(('reserve',), [c.args for c in backend.health.call_args_list])
        self.assertEqual(journal['bound_carry'], 'primary', 'a12-53: the source-carrier close names its carrier')


if __name__ == '__main__':
    unittest.main()
