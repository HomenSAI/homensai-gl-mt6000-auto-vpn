# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-53 X1 (independent review private/A1252-X1-REVIEW.ru.md): the cleanup bound with the own carry on the healthy primary
(native_switch.release_unready_reserve, carrier 'source') reorders GL to the session order (the reserve first) and applies it while the
reserve is not connected. The LAN then lives only on the own carry; the ungated releases (owner Stop / mode gate, the OWN_SESSION_CEILING)
would drop it. The close now names its carrier in the journal (bound_carry); pair_own keeps the carry against those releases while GL's
first tunnel is not proven and lets it go only onto GL's proven first (own_release_to_gl). Harness: test_own_carry.OwnStepTests (real
pair_own / pair_auto, fake backend). Lua twin: lua/test_a1253_bound_carry.lua."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_own_carry as oc  # noqa: E402
from test_own_carry import n, pair_auto, pair_own  # noqa: E402

BOUND = {'phase': 'ROLLED-BACK', 'reason': 'PAIR-CLEANUP-BOUND', 'source': 'A', 'target': 'B', 'bound_carry': 'A'}


class BoundCarryX1(unittest.TestCase):
    make = oc.OwnStepTests.make;names = oc.OwnStepTests.names;step = oc.OwnStepTests.step;logs = oc.OwnStepTests.logs

    def setUp(self):
        self.make();self.assertEqual(self.step(), 'OWN-ON');self.assertEqual(self.marker['carrier'], 'A')
        self.journal = dict(BOUND);self.live = [False]
        for patcher in (mock.patch.object(n, 'journal_read', lambda: dict(self.journal)),
                        mock.patch.object(pair_auto, 'carry_session_live', lambda: self.live[0])):
            patcher.start();self.addCleanup(patcher.stop)
        # GL's graph after the bound: reserve first (t2 = B), the reserve not connected (not up) -> GL's first is not proven
        self.backend.graph = True;self.backend.first = 't2';self.backend.up['B'] = False;self.backend.ready = True
        del self.events[:]

    def prove_reserve(self):
        self.backend.up['B'] = True

    def test_flag_reads_only_the_explicit_field(self):
        marker = dict(self.marker)
        self.assertIs(pair_auto.bound_keeps_carry(marker), True)
        for name, change in (('no field (-50..-52 journal)', {'bound_carry': None}), ('another reason', {'reason': 'OWNER-RECOVERY'}),
                             ('a new journal', {'phase': 'COMMITTED'}), ('field not the source', {'bound_carry': 'B'})):
            self.journal = {k: v for k, v in dict(BOUND, **change).items() if v is not None}
            self.assertIs(pair_auto.bound_keeps_carry(marker), False, name)
        self.journal = dict(BOUND)
        self.assertIs(pair_auto.bound_keeps_carry(dict(marker, carrier='B')), False, 'the carry on another tunnel')
        self.assertIs(pair_auto.bound_keeps_carry(dict(marker, own=False)), False, 'no active carry')
        with mock.patch.object(n, 'journal_read', side_effect=n.Refused('JOURNAL')):
            self.assertIs(pair_auto.bound_keeps_carry(marker), False, 'never raises')

    def test_owner_stop_keeps_the_carry_while_gl_first_is_dead(self):
        self.wanted[0] = False
        self.clock[0] = 300.0
        self.assertEqual(self.step(), 'BOOT-CARRY-NOT-WANTED', 'the status stays the gate reason (the watcher Stop handling)')
        self.assertNotIn('remove', self.names());self.assertTrue(self.marker['own']);self.assertEqual(self.marker['carrier'], 'A')
        self.assertEqual(len(self.logs('BOOT-CARRY-BOUND-KEPT: BOOT-CARRY-NOT-WANTED, own carry kept on A at 300 s')), 1)
        self.assertIn(('install', 'wgclient1'), self.events, 'the read-first repair of the kept pieces')
        for clock in (301.0, 306.0, 900.0, 74.0 + pair_own.OWN_SESSION_CEILING + 10):
            self.clock[0] = clock;self.assertEqual(self.step(), 'BOOT-CARRY-NOT-WANTED', clock)
        self.assertNotIn('remove', self.names());self.assertEqual(len(self.logs('BOOT-CARRY-BOUND-KEPT')), 1, 'one line per carry')

    def test_mode_gate_is_held_too_but_never_the_platform_gate(self):
        with mock.patch.object(pair_auto, 'boot_mode', lambda settings: 'calm'):
            self.clock[0] = 300.0;self.assertEqual(self.step(), 'MODE')
        self.assertNotIn('remove', self.names());self.assertTrue(self.marker['own'])
        with mock.patch.object(oc.OwnFake, 'carry_platform', lambda self: False):
            self.clock[0] = 301.0;self.assertEqual(self.step(), 'BOOT-CARRY-PLATFORM')
        self.assertIn('remove', self.names());self.assertEqual(self.marker['released'], 'BOOT-CARRY-PLATFORM')

    def test_ceiling_keeps_the_carry_while_gl_first_is_dead(self):
        self.live[0] = True
        self.clock[0] = 74.0 + pair_own.OWN_SESSION_CEILING
        self.assertEqual(self.step(), 'OWN-SESSION-WAIT')
        self.assertNotIn('remove', self.names());self.assertTrue(self.marker['own'])
        self.assertEqual(len(self.logs('BOOT-CARRY-BOUND-KEPT: SESSION-BOUND, own carry kept on A')), 1)
        self.clock[0] += 7200;self.assertEqual(self.step(), 'OWN-SESSION-WAIT');self.assertNotIn('remove', self.names())

    def test_gate_release_goes_via_own_release_to_gl_once_proven(self):
        self.wanted[0] = False;self.clock[0] = 300.0
        self.assertEqual(self.step(), 'BOOT-CARRY-NOT-WANTED');self.assertNotIn('remove', self.names())
        self.prove_reserve();self.clock[0] = 302.0
        self.assertEqual(self.step(), 'BOOT-CARRY-NOT-WANTED');self.assertNotIn('remove', self.names(), 'paced: OWN_CHECK_EVERY')
        calls = []
        real = pair_own.own_release_to_gl
        with mock.patch.object(pair_own, 'own_release_to_gl', side_effect=lambda *a: calls.append(a[2]) or real(*a)), \
                mock.patch.object(pair_own, '_release_follow', side_effect=AssertionError('no unproven release')):
            self.clock[0] = 305.0;self.assertEqual(self.step(), 'BOOT-CARRY-NOT-WANTED')
        self.assertEqual(calls, ['BOOT-CARRY-NOT-WANTED'])
        self.assertIn('remove', self.names());self.assertFalse(self.marker['own']);self.assertEqual(self.marker['released'], 'BOOT-CARRY-NOT-WANTED')
        self.assertIn(('reset', 'A', 'B'), self.events, 'the LAN moved onto GL\'s proven reserve: the carrier flows go')

    def test_ceiling_release_goes_via_own_release_to_gl_once_proven(self):
        self.live[0] = True;self.prove_reserve()
        calls = []
        real = pair_own.own_release_to_gl
        with mock.patch.object(pair_own, 'own_release_to_gl', side_effect=lambda *a: calls.append(a[2]) or real(*a)), \
                mock.patch.object(pair_own, '_release_follow', side_effect=AssertionError('no unproven release')):
            self.clock[0] = 74.0 + pair_own.OWN_SESSION_CEILING;self.assertEqual(self.step(), 'OWN-SESSION-BOUND')
        self.assertEqual(calls, ['SESSION-BOUND']);self.assertEqual(self.marker['released'], 'SESSION-BOUND')

    def test_a_failure_inside_the_hold_keeps_the_carry(self):
        """Nano on ab958bac: once the rule applies, any failure in the hold is fail-closed (kept), never the unproven release."""
        self.wanted[0] = False;self.clock[0] = 300.0
        with mock.patch.object(pair_own, 'own_release_to_gl', side_effect=RuntimeError('backend')):
            self.assertEqual(self.step(), 'BOOT-CARRY-NOT-WANTED')
        self.assertNotIn('remove', self.names());self.assertTrue(self.marker['own'])
        self.live[0] = True;self.wanted[0] = True;self.clock[0] = 74.0 + pair_own.OWN_SESSION_CEILING
        with mock.patch.object(pair_own, 'own_release_to_gl', side_effect=RuntimeError('backend')):
            self.assertEqual(self.step(), 'OWN-SESSION-WAIT')
        self.assertNotIn('remove', self.names());self.assertTrue(self.marker['own'])

    def test_target_close_and_old_journals_release_as_before(self):
        """carrier==target writes no bound_carry (test_a1252_carry_on_target), so its journal releases as before; so does a -50..-52
        source close without the field and a carry on another tunnel than the named one."""
        for name, journal in (('target close', dict(BOUND, bound_carry=None)), ('another carrier named', dict(BOUND, bound_carry='B', source='B'))):
            self.journal = {k: v for k, v in journal.items() if v is not None}
            self.marker = dict(self.marker, own=True);self.marker.pop('released', None);del self.events[:]
            self.wanted[0] = False;self.clock[0] = 300.0
            self.assertEqual(self.step(), 'BOOT-CARRY-NOT-WANTED', name)
            self.assertIn('remove', self.names(), name);self.assertEqual(self.marker['released'], 'BOOT-CARRY-NOT-WANTED', name)
            self.assertFalse(self.logs('BOOT-CARRY-BOUND-KEPT'), name)


if __name__ == '__main__':
    unittest.main()
