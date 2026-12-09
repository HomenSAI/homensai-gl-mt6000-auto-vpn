"""a12-44 (MT3000 plug -43, cycle 8960 P2.3, 17.11.2026): the stuck state after a power cut at APPLYING.

Sequence on -43: boot rollback ROLLBACK-BOOT-RETRY: KERNEL-POLICY-UNVERIFIED from 114 s, one failure with another code at 208 s
('rollback failed'), the supervisor raised and died (RESTART-PROCESS 214 s), the respawn spent the second failure at the end of
the boot window (605 s): ROLLBACK-GIVEN-UP for ever (a power cut did not clear it), 6 of 6 owner Starts TRANSACTION-IN-PROGRESS,
owner Stop changed nothing, opkg remove refused LIFECYCLE-STOP-AUTO-FIRST. Each fix (a)-(d) is reproduced here.
"""
from pathlib import Path
import json
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'files/usr/lib/homensai-vpn'))
import native_switch as native
import lifecycle_guard as guard
import auto_control

BEFORE = ['global', 'r_source', 'r_target']
AFTER = ['global', 'r_target', 'r_source']


class Backend:
    def __init__(self, order=AFTER, fingerprint='h' * 64):
        self.current = list(order); self.fingerprint = fingerprint; self.calls = []
    def order(self): return list(self.current), self.fingerprint
    def reorder(self, order): self.calls.append(('reorder', list(order))); self.current = list(order)
    def apply(self): self.calls.append(('apply',))
    def devices(self): return ['wgclient1', 'ovpnclient1']
    def guard(self, devices=None): self.calls.append(('guard', devices))
    def unguard(self): self.calls.append(('unguard',))
    def policy(self): return {'settings': {'native_trial': 't' * 32}}


def stuck_journal():
    return {'phase': 'RESTORING', 'before': list(BEFORE), 'after': list(AFTER), 'hash': 'h' * 64, 'rollback_failures': 2,
            'rollback_package': 'old', 'source': 'wireguard:peer_2007', 'target': 'openvpn:40354_2034', 'trial_nonce': 'n' * 32,
            'restore_target_order': list(BEFORE), 'restore_before_order': list(AFTER),
            'restore_order_step': {'version': 1, 'kind': 'commit', 'before': BEFORE, 'after': BEFORE}}


class Harness(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.journal = stuck_journal(); self.published = []; self.lines = []
        def write(value): self.journal = json.loads(json.dumps(value))
        self.patches = [patch.object(native, 'OWNER_RECOVERY', self.dir / 'owner-recovery.json'),
                        patch.object(native, 'journal_read', side_effect=lambda: json.loads(json.dumps(self.journal))),
                        patch.object(native, 'journal_write', side_effect=write),
                        patch.object(native, 'publish', side_effect=lambda v: self.published.append(v)),
                        patch.object(native, 'stop_latch'), patch.object(native, 'clear_native_options', return_value=True),
                        patch.object(native, 'recovery_package', return_value='2.1.0-alpha12-44'),
                        patch.object(native, 'maintenance_live', return_value=False),
                        patch.object(native, 'safe_log', side_effect=self.lines.append),
                        patch.object(native, 'STOP', False)]
        for p in self.patches: p.start()
    def tearDown(self):
        for p in reversed(self.patches): p.stop()


class BootRollbackTransient(unittest.TestCase):
    def test_a_timed_out_command_inside_the_boot_window_is_retried_not_counted(self):
        calls = []
        def rollback(backend, journal, reason):
            calls.append(reason)
            if len(calls) == 1: raise subprocess.TimeoutExpired(['nft'], 5)
            if len(calls) == 2: raise OSError('busy')
            return 'done'
        journal = {}; slept = []
        with patch.object(native, 'rollback', side_effect=rollback), patch.object(native, 'journal_write'), \
                patch.object(native, 'STOP', False), patch('pair_auto._log'):
            native.boot_rollback(None, journal, uptime=lambda: 208, sleep=slept.append)
        self.assertEqual(len(calls), 3); self.assertEqual(slept, [native.BOOT_RETRY_WAIT] * 2)
        self.assertNotIn('rollback_failures', journal)

    def test_codes(self):
        self.assertEqual(native.boot_code(subprocess.TimeoutExpired(['x'], 5)), 'ROLLBACK-TRANSIENT')
        self.assertEqual(native.boot_code(native.Refused('POLICY-IDENTITY-CHANGED')), 'POLICY-IDENTITY-CHANGED')
        self.assertEqual(native.boot_code(KeyError('x')), 'NATIVE-SYSTEM-001')


class GiveUpWayOut(Harness):
    def run_give_up(self, backend, before_poll=None, rollback=None):
        polls = [0]
        def wait(seconds, poll=None):
            polls[0] += 1
            if before_poll: before_poll(polls[0])
            if polls[0] > 50: native.STOP = True
            return False
        with patch.object(native, 'stop_wait', side_effect=wait), \
                patch.object(native, 'rollback', side_effect=rollback or native.Refused('KERNEL-POLICY-UNVERIFIED')):
            return native.give_up(backend, self.journal, 'ROLLBACK-GIVEN-UP')

    def test_the_owner_stop_ends_the_give_up_with_the_order_before_the_switch(self):
        backend = Backend()
        def owner(n):
            if n == 2: (self.dir / 'owner-recovery.json').write_text(json.dumps({'source': 'stop', 'time': time.time()}))
        self.assertEqual(self.run_give_up(backend, owner), 'RECOVERED')
        self.assertEqual(backend.current, BEFORE); self.assertIn(('apply',), backend.calls)
        self.assertEqual(backend.calls[-1], ('guard', ['wgclient1', 'ovpnclient1']))  # VPN-only guard, never a full block
        self.assertEqual(self.journal['phase'], 'ROLLED-BACK'); self.assertEqual(self.journal['reason'], 'OWNER-RECOVERY')
        self.assertNotIn('restore_order_step', self.journal); self.assertIs(self.journal['kernel_policy_verified'], False)
        self.assertEqual(self.journal['rollback_failures'], 0); self.assertEqual(self.journal['restored_order'], BEFORE)
        self.assertEqual(self.published[-1]['state'], 'STOPPED'); self.assertFalse((self.dir / 'owner-recovery.json').exists())
        self.assertTrue(any('ROLLBACK-OWNER-RECOVERY' in line for line in self.lines))

    def test_an_owner_request_older_than_the_give_up_is_ignored(self):
        (self.dir / 'owner-recovery.json').write_text(json.dumps({'source': 'start', 'time': time.time() - 600}))
        self.assertEqual(self.run_give_up(Backend()), 'STOPPED')
        self.assertEqual(self.journal['phase'], 'RESTORING')

    def test_a_foreign_policy_is_released_not_rewritten(self):
        backend = Backend(fingerprint='f' * 64)
        def owner(n):
            if n == 1: (self.dir / 'owner-recovery.json').write_text(json.dumps({'source': 'start', 'time': time.time()}))
        self.assertEqual(self.run_give_up(backend, owner), 'RECOVERED')
        self.assertNotIn(('apply',), backend.calls); self.assertIn(('unguard',), backend.calls)
        self.assertEqual(self.journal['reason'], 'EXTERNAL-POLICY-CHANGE')

    def test_the_slow_retry_with_backoff_ends_it_when_the_rollback_succeeds(self):
        clock = [1000.0]
        attempts = []
        def rollback(backend, journal, reason):
            attempts.append(clock[0])
            if len(attempts) < 3: raise native.Refused('KERNEL-POLICY-UNVERIFIED')
            self.journal['phase'] = 'ROLLED-BACK'
        def tick(n): clock[0] += 10
        with patch.object(native.time, 'monotonic', side_effect=lambda: clock[0]):
            self.assertEqual(self.run_give_up(Backend(), tick, rollback), 'RECOVERED')
        gaps = [round(b - a) for a, b in zip(attempts, attempts[1:])]
        self.assertEqual(gaps, [120, 240])  # backoff
        self.assertTrue(any('ROLLBACK-GIVE-UP-RETRY: rollback done' in line for line in self.lines))

    def test_the_retries_are_bounded(self):
        # a12-65 B2: the COUNTED retries stay bounded (GIVE_UP_RETRY_WAITS); after them the slow phase tries every GIVE_UP_SLOW_EVERY s
        # (never counted) instead of going quiet for ever
        clock = [0.0]; attempts = []
        def rollback(backend, journal, reason): attempts.append((clock[0], journal.get('give_up_retries'))); raise native.Refused('KERNEL-POLICY-UNVERIFIED')
        def tick(n): clock[0] += 300
        with patch.object(native.time, 'monotonic', side_effect=lambda: clock[0]):
            self.assertEqual(self.run_give_up(Backend(), tick, rollback), 'STOPPED')
        counted = [n for _, n in attempts]
        self.assertEqual(counted[:len(native.GIVE_UP_RETRY_WAITS)], list(range(1, len(native.GIVE_UP_RETRY_WAITS) + 1)))
        slow = attempts[len(native.GIVE_UP_RETRY_WAITS) - 1:]
        self.assertGreater(len(slow), 1, 'the slow phase tries again')
        self.assertTrue(all(n == len(native.GIVE_UP_RETRY_WAITS) for _, n in slow), 'the slow phase adds no count')
        self.assertTrue(all(b - a >= native.GIVE_UP_SLOW_EVERY for (a, _), (b, _) in zip(slow, slow[1:])), 'paced')
        self.assertEqual(sum('ROLLBACK-GIVE-UP-SLOW' in line for line in self.lines), 1, 'one line when the slow phase begins')

    def test_a1245_the_retry_budget_survives_a_supervisor_restart(self):
        # Nano round 12 finding 4 (confirmed): a restart gave the whole GIVE_UP_RETRY_WAITS again
        clock = [0.0]; attempts = []
        def rollback(backend, journal, reason): attempts.append(journal.get('give_up_retries')); raise native.Refused('KERNEL-POLICY-UNVERIFIED')
        def tick(n): clock[0] += 300
        self.journal['give_up_retries'] = len(native.GIVE_UP_RETRY_WAITS) - 1
        with patch.object(native.time, 'monotonic', side_effect=lambda: clock[0]):
            self.assertEqual(self.run_give_up(Backend(), tick, rollback), 'STOPPED')
        # a12-65 B2: the one counted retry left, then only slow (uncounted) tries
        self.assertEqual(attempts[0], len(native.GIVE_UP_RETRY_WAITS), 'only the one retry left, counted before the try')
        self.assertTrue(all(n == len(native.GIVE_UP_RETRY_WAITS) for n in attempts), 'the slow phase adds no count')
        self.assertEqual(self.journal['give_up_retries'], len(native.GIVE_UP_RETRY_WAITS))
        attempts.clear(); clock[0] = 0.0
        with patch.object(native.time, 'monotonic', side_effect=lambda: clock[0]):
            native.STOP = False; self.assertEqual(self.run_give_up(Backend(), tick, rollback), 'STOPPED')
        self.assertTrue(all(n == len(native.GIVE_UP_RETRY_WAITS) for n in attempts), 'a spent budget stays spent (slow tries only)')
        for odd in ('3', -1, 99, True):
            self.journal['give_up_retries'] = odd; attempts.clear(); clock[0] = 0.0; native.STOP = False
            with patch.object(native.time, 'monotonic', side_effect=lambda: clock[0]):self.run_give_up(Backend(), tick, rollback)
            self.assertEqual(attempts[:len(native.GIVE_UP_RETRY_WAITS)], list(range(1, len(native.GIVE_UP_RETRY_WAITS) + 1)), odd)

    def test_a1245_an_unreadable_journal_still_takes_the_owner_request(self):
        # Nano round 12 finding 5 (confirmed): the request was ignored while journal_read() refused; the owner stayed locked
        backend = Backend()
        def owner(n):
            if n == 2: (self.dir / 'owner-recovery.json').write_text(json.dumps({'source': 'stop', 'time': time.time()}))
        with patch.object(native, 'journal_read', side_effect=native.Refused('JOURNAL-INTEGRITY-FAILED')):
            self.assertEqual(self.run_give_up(backend, owner), 'STOPPED')
        self.assertEqual(backend.calls.count(('unguard',)), 1, 'our guard goes once')
        self.assertFalse((self.dir / 'owner-recovery.json').exists())
        last = self.published[-1]
        self.assertEqual((last['state'], last['reason'], last['blockers']), ('STOPPED', 'OWNER-RECOVERY', ['JOURNAL-INTEGRITY-FAILED']))
        self.assertEqual(self.journal['phase'], 'RESTORING', 'the journal is kept for the operator')
        self.assertTrue(any('unreadable journal' in line for line in self.lines))

    def test_a_service_stop_leaves_the_shutdown_record_for_the_package_guard(self):
        with patch.object(native, 'give_up', return_value='STOPPED'), patch.object(native, 'shutdown_record') as record:
            self.assertEqual(native.held_give_up(Backend(), self.journal), 'STOPPED')
        record.assert_called_once_with(True, 'ROLLBACK-GIVEN-UP')


class OwnerCommand(unittest.TestCase):
    def setUp(self): self.dir = Path(tempfile.mkdtemp())
    def status(self, row): (self.dir / 'native-status.json').write_text(json.dumps(row))

    def test_start_or_stop_leaves_the_request_only_while_given_up(self):
        self.assertFalse(auto_control.owner_recovery_request('stop', self.dir))
        self.status({'state': 'BLOCKED', 'alarm': 'KERNEL-POLICY-UNVERIFIED'})
        self.assertFalse(auto_control.owner_recovery_request('stop', self.dir))
        self.status({'state': 'BLOCKED', 'alarm': 'ROLLBACK-GIVEN-UP'})
        self.assertTrue(auto_control.owner_recovery_request('start', self.dir))
        self.assertEqual(json.loads((self.dir / 'owner-recovery.json').read_text())['source'], 'start')
        self.assertFalse(auto_control.owner_recovery_request('other', self.dir))

    def test_the_manual_stop_is_the_request(self):
        self.status({'state': 'BLOCKED', 'alarm': 'ROLLBACK-GIVEN-UP'})
        with patch.object(auto_control, '_stop', return_value={'queued': True, 'already_requested': True}):
            self.assertEqual(auto_control.stop(runtime=self.dir, request_source='manual'),
                             {'queued': True, 'already_requested': True, 'owner_recovery': True})
            (self.dir / 'owner-recovery.json').unlink()
            self.assertNotIn('owner_recovery', auto_control.stop(runtime=self.dir, request_source='programmatic'))
        self.assertFalse((self.dir / 'owner-recovery.json').exists())

    def test_start_waits_bounded_for_the_closed_journal(self):
        phases = iter(['RESTORING', 'RESTORING', 'ROLLED-BACK'])
        with patch('native_switch.journal_read', side_effect=lambda: {'phase': next(phases)}):
            self.assertTrue(auto_control.wait_journal_closed(limit=5, sleep=lambda s: None))
        clock = [0]
        def sleep(s): clock[0] += s
        with patch('native_switch.journal_read', return_value={'phase': 'RESTORING'}):
            self.assertFalse(auto_control.wait_journal_closed(limit=2, sleep=sleep, clock=lambda: clock[0]))


class PackageGuard(unittest.TestCase):
    def root(self, status, journal):
        root = Path(tempfile.mkdtemp())
        (root / 'var/run/homensai-vpn').mkdir(parents=True); (root / 'proc/1').mkdir(parents=True)
        (root / 'proc/1/cmdline').write_bytes(b'/usr/bin/python3\x00/usr/lib/homensai-vpn/native_switch.py\x00daemon\x00')
        (root / 'var/run/homensai-vpn/native-status.json').write_text(json.dumps(status))
        return root

    def test_the_held_give_up_counts_as_a_safe_stop(self):
        j = stuck_journal()
        st = {'state': 'BLOCKED', 'alarm': 'ROLLBACK-GIVEN-UP', 'source': j['source'], 'target': j['target'], 'time': 1}
        self.assertTrue(guard.held_given_up(self.root(st, j), j, st))
        self.assertFalse(guard.held_given_up(self.root(st, j), dict(j, rollback_failures=1), st))
        self.assertFalse(guard.held_given_up(self.root(st, j), j, dict(st, alarm='KERNEL-POLICY-UNVERIFIED')))
        self.assertFalse(guard.held_given_up(self.root(st, j), dict(j, phase='ROLLED-BACK'), st))
        root = self.root(st, j); (root / 'proc/2').mkdir()
        (root / 'proc/2/cmdline').write_bytes(guard.APPLY_CHILD + b'tx\x00')
        self.assertFalse(guard.held_given_up(root, j, st), 'a live apply child is never a safe stop')

    def test_the_removal_of_the_held_give_up_is_not_refused(self):
        j = stuck_journal()
        st = {'state': 'BLOCKED', 'alarm': 'ROLLBACK-GIVEN-UP', 'source': j['source'], 'target': j['target'], 'time': 1,
              'guard': 'VPN-only; IPv6 forwarded traffic blocked'}
        # -43: check (opkg remove) had no exception: the journal refused it
        self.assertEqual(guard.assess({'native_enabled': '0'}, st, j, {}, {}), 'LIFECYCLE-JOURNAL-ACTIVE')
        self.assertIsNone(guard.assess({'native_enabled': '0'}, st, j, {'mode': 'off'}, {}, True))


if __name__ == '__main__':
    unittest.main()
