# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-47 (owner decision 17.11.2026 «откат как Стоп + журнал»; plug -45 P8 83610, private/P4-LAN-RETURN-a1245.ru.md): a power cut
0.5 s after the owner's Stop on a held reserve; after the boot our guard kept the LAN 117 s: 84 s the reserve waited for primary_stable
120 s, then the full LAN block of the restore for 33 s, GL's autostart came back only after it.

(a) stop_quick (owner Stop + Auto off) -> finish_committed/hold_unchanged prove the primary with rescue_stable (10 s), not 120 s;
(b) the preparation restore runs before the rollback (preparation_control before_rollback);
(c) PAIR-CLEANUP-WAIT <reason> on every change, at most every CLEANUP_WAIT_EVERY s while unchanged;
(d) the restore of such a Stop keeps no full LAN block (VPN-only on the up tunnels, none -> no new block).
Without the owner's Stop (P2/P3: Auto on, a recovery, a hold) everything stays as before. Lua twin: lua/test_a1247_stop_rollback.lua."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'files/usr/lib/homensai-vpn'))
import native_switch as native  # noqa: E402
import pair_auto  # noqa: E402
import preparation_control as prep  # noqa: E402
from recovery_settings import stable_seconds  # noqa: E402

JOURNAL = {'source': 'primary', 'target': 'reserve', 'before': ['a', 'b'], 'after': ['b', 'a'], 'hash': 'h' * 64, 'phase': 'HELD-ON-RESERVE',
           'reason': 'SOURCE-NOT-VERIFIED'}
CONTEXT = {'primary_order': ['a', 'b'], 'session_order': ['a', 'b']}


def backend_ready_upto(seconds_ok):
    backend = Mock();asked = []
    def ready(identifier, settings):
        seconds = stable_seconds(settings);asked.append(seconds);return seconds <= seconds_ok
    backend.recovery_ready.side_effect = ready
    backend.health.return_value = True
    backend.order.return_value = (['b', 'a'], 'h' * 64)
    backend.policy.return_value = {'settings': {'recovery_return_policy': 'hold_reserve'}}
    return backend, asked


class QuickReturn(unittest.TestCase):
    def finish(self, quick, owner_stop=True, upto=10):
        backend, asked = backend_ready_upto(upto)
        journal = dict(JOURNAL)
        self.calls = []
        with patch.object(native, 'bind_policy_context'), patch('pair_policy.metadata', return_value=CONTEXT), \
                patch('pair_policy.role', return_value='source'), \
                patch.object(native, 'rollback', side_effect=lambda *a, **k: self.calls.append('rollback')) as rollback, \
                patch.object(pair_auto, 'prep_before_rollback', side_effect=lambda: self.calls.append('prep')), \
                patch.object(native, 'journal_write'), patch.object(native, 'guard_if_devices'):
            returned = native.finish_committed(backend, journal, 'PAIR-STOPPED', restore_order=['a', 'b'], owner_stop=owner_stop, quick=quick)
        return returned, journal, asked, rollback

    def test_b_gl_autostart_comes_back_right_before_the_rollback_only(self):
        self.finish(True);self.assertEqual(self.calls, ['prep', 'rollback'])
        self.finish(True, upto=9);self.assertEqual(self.calls, [], 'a pass that stays HELD restores nothing (Nano X1)')
        self.finish(False);self.assertEqual(self.calls, [])

    def test_owner_stop_with_auto_off_returns_after_the_rescue_check(self):
        returned, journal, asked, rollback = self.finish(True)
        self.assertTrue(returned);rollback.assert_called_once();self.assertEqual(asked, [10])

    def test_without_quick_the_stop_still_waits_primary_stable(self):
        returned, journal, asked, rollback = self.finish(False)
        self.assertFalse(returned);rollback.assert_not_called();self.assertEqual(asked, [120])
        self.assertEqual((journal['phase'], journal['reason']), ('HELD-ON-RESERVE', 'SOURCE-NOT-VERIFIED'))

    def test_quick_primary_not_ready_keeps_the_hold(self):
        returned, journal, asked, rollback = self.finish(True, upto=9)
        self.assertFalse(returned);rollback.assert_not_called();self.assertEqual(asked, [10])

    def test_hold_unchanged_asks_the_same_check(self):
        for quick, upto, expect in ((True, 10, False), (False, 10, True), (True, 9, True)):
            backend, asked = backend_ready_upto(upto)
            with patch('pair_policy.metadata', return_value=CONTEXT), patch('pair_policy.role', return_value='source'):
                self.assertEqual(native.hold_unchanged(backend, dict(JOURNAL), 'PAIR-STOPPED', ['a', 'b'], None, True, quick), expect)

    def test_legacy_journal_without_context_follows_quick(self):
        backend, asked = backend_ready_upto(10)
        journal = dict(JOURNAL, phase='COMMITTED')
        with patch.object(native, 'bind_policy_context'), patch('pair_policy.metadata', return_value=None), \
                patch.object(native, 'rollback') as rollback, patch.object(native, 'journal_write'), patch.object(native, 'publish'), \
                patch.object(native, 'guard_if_devices'):
            self.assertTrue(native.finish_committed(backend, dict(journal), 'PAIR-STOPPED', owner_stop=True, quick=True))
            self.assertFalse(native.finish_committed(backend, dict(journal), 'PAIR-STOPPED', owner_stop=True))
        self.assertEqual(asked, [10, 120])


class StopQuick(unittest.TestCase):
    def test_only_the_owners_stop_with_auto_off(self):
        with patch.object(pair_auto, 'owner_stop', return_value=False), patch.object(pair_auto, 'intent', return_value={'mode': 'off'}):
            self.assertFalse(pair_auto.stop_quick({}), 'no Stop (P2/P3 recovery, Auto on): as before')
        with patch.object(pair_auto, 'owner_stop', return_value=True), patch.object(pair_auto, 'intent', return_value={'mode': 'off'}):
            self.assertTrue(pair_auto.stop_quick({}))
        with patch.object(pair_auto, 'owner_stop', return_value=True), patch.object(pair_auto, 'intent', return_value={}):
            self.assertTrue(pair_auto.stop_quick({}), 'no intent after the boot (RAM) is not on')
        with patch.object(pair_auto, 'owner_stop', return_value=True), patch.object(pair_auto, 'intent', return_value={'mode': 'on'}):
            self.assertFalse(pair_auto.stop_quick({}), 'a Start after the Stop wins')
        with patch.object(pair_auto, 'owner_stop', return_value=True), patch.object(pair_auto, 'intent', side_effect=ValueError('PAIR-INTENT-UNVERIFIED')):
            self.assertFalse(pair_auto.stop_quick({}), 'an unreadable intent: as before')


class RollbackGuard(unittest.TestCase):
    def run_guard(self, reason, quick, devices, own=False):
        backend = Mock();backend.devices.return_value = devices
        with patch.object(pair_auto, 'stop_quick', return_value=quick), patch.object(pair_auto, 'read_state', return_value={}), \
                patch.object(pair_auto, 'own_vpn_guard', return_value=own):
            native.rollback_guard(backend, reason)
        return backend.guard.call_args_list

    def test_stop_restore_is_vpn_only(self):
        self.assertEqual([c.args for c in self.run_guard('PAIR-STOPPED', True, ['wgclient1', 'ovpnclient1'])], [(['wgclient1', 'ovpnclient1'],)])

    def test_stop_restore_without_tunnels_adds_no_block(self):
        self.assertEqual(self.run_guard('PAIR-STOPPED', True, []), [])

    def test_every_other_restore_keeps_the_full_block(self):
        self.assertEqual([c.args for c in self.run_guard('PAIR-STOPPED', False, ['wgclient1'])], [()])
        self.assertEqual([c.args for c in self.run_guard('PRIMARY-STABLY-RECOVERED', True, ['wgclient1'])], [()])
        self.assertEqual([c.args for c in self.run_guard('TRANSACTION-FAILED', False, [])], [()])

    def test_own_carry_rule_unchanged(self):
        self.assertEqual([c.args for c in self.run_guard('PRIMARY-STABLY-RECOVERED', False, ['wgclient1'], own=True)], [(['wgclient1'],)])


class CleanupWait(unittest.TestCase):
    def test_reason_logged_on_change_and_rate_limited(self):
        pair_auto._cleanup_wait_last.clear()
        lines = []
        clock = [100.0]
        with patch.object(pair_auto, '_log', side_effect=lines.append), patch.object(pair_auto.time, 'monotonic', side_effect=lambda: clock[0]):
            self.assertTrue(pair_auto.cleanup_wait('SOURCE-NOT-VERIFIED', JOURNAL, True))
            clock[0] = 110;self.assertFalse(pair_auto.cleanup_wait('SOURCE-NOT-VERIFIED', JOURNAL, True))
            clock[0] = 131;self.assertTrue(pair_auto.cleanup_wait('SOURCE-NOT-VERIFIED', JOURNAL, True))
            clock[0] = 132;self.assertTrue(pair_auto.cleanup_wait('RESERVE-NOT-CONNECTED', JOURNAL, False))
        self.assertEqual(lines, ['PAIR-CLEANUP-WAIT: SOURCE-NOT-VERIFIED (journal HELD-ON-RESERVE, owner Stop yes)'] * 2
                         + ['PAIR-CLEANUP-WAIT: RESERVE-NOT-CONNECTED (journal HELD-ON-RESERVE, owner Stop no)'])


class RestoreBeforeRollback(unittest.TestCase):
    def allowed(self, before, phase, journal_phase, mode='off', stopped=1000.0):
        with patch.object(pair_auto, 'intent', return_value={'mode': mode}), patch.object(pair_auto, 'read_state', return_value={'phase': phase}), \
                patch.object(native, 'journal_read', return_value={'phase': journal_phase}), \
                patch.object(prep, '_owner_stop_time', return_value=stopped), patch.object(prep, 'read_json', return_value={}):
            return prep._restore_allowed(before)

    def test_held_reserve_session_is_restored_before_the_rollback(self):
        for phase in ('RUNNING', 'STOPPING', 'HELD'):
            for journal_phase in ('COMMITTED', 'HELD-ON-RESERVE'):
                self.assertEqual(self.allowed(True, phase, journal_phase), (None, 1000.0), (phase, journal_phase))

    def test_the_after_stop_restore_is_unchanged(self):
        self.assertEqual(self.allowed(False, 'RUNNING', 'HELD-ON-RESERVE')[0], 'session-not-stopped')
        self.assertEqual(self.allowed(False, 'STOPPED', 'HELD-ON-RESERVE')[0], 'route-not-settled')
        self.assertEqual(self.allowed(False, 'STOPPED', 'ROLLED-BACK'), (None, 1000.0))

    def test_the_other_conditions_still_hold(self):
        self.assertEqual(self.allowed(True, 'RUNNING', 'HELD-ON-RESERVE', mode='on')[0], 'auto-on')
        self.assertEqual(self.allowed(True, 'RUNNING', 'HELD-ON-RESERVE', stopped=None)[0], 'no-owner-stop')
        self.assertEqual(self.allowed(True, 'STARTING', 'HELD-ON-RESERVE')[0], 'session-not-stopped')
        self.assertEqual(self.allowed(True, 'RUNNING', 'RESTORING')[0], 'route-not-settled')

    def test_cli_accepts_only_the_two_forms(self):
        import subprocess
        script = str(Path(prep.__file__))
        bad = subprocess.run([sys.executable, script, 'restore-autostart', 'other'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.assertEqual(bad.returncode, 2)


class CleanupCallsPrepFirst(unittest.TestCase):
    """(b) cleanup passes quick to finish_committed after ensure_devices, only for an owner Stop with Auto off on a COMMITTED/HELD journal."""

    def run_cleanup(self, quick):
        order = []
        state = {'id': 's', 'phase': 'RUNNING', 'order': ['a', 'b'], 'policy_hash': 'h' * 64, 'owned': [], 'network_identity': 'n'}
        backend = Mock();backend.order.return_value = (['b', 'a'], 'h' * 64)
        with patch.object(native, 'journal_read', return_value=dict(JOURNAL)), patch('pair_policy.metadata', return_value=CONTEXT), \
                patch('pair_interfaces.state', return_value=[]), patch.object(pair_auto, 'reserve_renumbered', return_value=False), \
                patch.object(pair_auto, 'stop_quick', return_value=quick), \
                patch.object(pair_auto, 'prep_before_rollback', side_effect=lambda: order.append('prep')), \
                patch.object(pair_auto, 'held_unchanged', return_value=None), patch.object(pair_auto, 'reserve_waits', return_value=False), \
                patch.object(pair_auto, 'outside_recheck', return_value=False), patch.object(pair_auto, 'read_state', return_value=state), \
                patch.object(pair_auto, 'save'), patch.object(pair_auto, 'ensure_devices', side_effect=lambda *a: order.append('devices')), patch.object(pair_auto, 'boot_handover', return_value=False), \
                patch.object(pair_auto, 'cleanup_hold_fast', return_value=(None, False, None)), patch.object(pair_auto, 'owner_stop', return_value=quick), \
                patch.object(pair_auto, 'cleanup_keeps_primary', return_value=False), patch.object(pair_auto, 'cleanup_reason', return_value='PAIR-STOPPED'), \
                patch.object(pair_auto, 'cleanup_wait', side_effect=lambda *a: order.append(('wait',) + a[:1] + a[2:])), \
                patch.object(native, 'finish_committed', side_effect=lambda *a, **k: order.append(('finish', k.get('quick'))) or False), \
                patch('auto_control.control_lock'):
            self.assertFalse(pair_auto.cleanup(backend, dict(state), keep=True, restart=True))
        return order

    def test_order_with_the_owners_stop(self):
        # Nano review of -47 X4/X1: cleanup never restores GL's autostart itself; finish_committed(quick) does it right before the rollback
        self.assertEqual(self.run_cleanup(True), ['devices', ('finish', True), ('wait', 'SOURCE-NOT-VERIFIED', True)])

    def test_no_restore_without_it(self):
        self.assertEqual(self.run_cleanup(False), ['devices', ('finish', False), ('wait', 'SOURCE-NOT-VERIFIED', False)])


if __name__ == '__main__':
    unittest.main()
