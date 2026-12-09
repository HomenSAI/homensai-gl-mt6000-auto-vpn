# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-51: the package upgrade out of a stuck HELD-ON-RESERVE (stand -45 17.11.2026, private/A1250-DESIGN-20261117.ru.md problem 2).

The journal sat HELD-ON-RESERVE for an hour, the pair session STOPPING/HELD with KERNEL-POLICY-UNVERIFIED (the cleanup's rollback of the
held journal refused on a kernel without GL's route policy, every ~11 s), and the old prerm (lifecycle_guard) refused every upgrade
LIFECYCLE-STOP-AUTO-FIRST: the fixed package could not be installed. Now the supervisor keeps the age of that refusal on flash
(pair_auto.stuck_mark: PERSIST/pair-stuck-held.json, at most one write per 60 s) and the guard lets ONLY an upgrade/prepare through
(stuck_held: >= 900 s of marked stuck time, status BLOCKED/KPU, pair HELD/STOPPING with the same recovery_error, no apply child, no
unresolved writer). It writes nothing to the journal, the guard, the carry or the pair record. Removal keeps refusing; a healthy hold is
refused as before. Only an upgrade FROM a package with this guard (-51 on) is helped: opkg runs the OLD package's prerm.

Lua twin of the writer: lua/test_a1251_stuck_held.lua (shared cases: stuck_held_cases.json)."""
from contextlib import ExitStack, nullcontext
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'files/usr/lib/homensai-vpn'))
sys.path.insert(0, str(HERE.parent))
import agent  # noqa: E402
import lifecycle_guard as guard  # noqa: E402
import native_switch as native  # noqa: E402
import pair_auto  # noqa: E402

KPU = 'KERNEL-POLICY-UNVERIFIED'
TX = 'c' * 32
BOOT = '11111111-2222-3333-4444-555555555555'
BOOT2 = '66666666-7777-8888-9999-aaaaaaaaaaaa'
H = 'f' * 64
_SHARED = json.loads((HERE / 'stuck_held_cases.json').read_text(encoding='utf8'))
CASES = _SHARED['cases']
WAIT_CASES = _SHARED['wait_cases']  # a12-71


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


class StuckNextCases(unittest.TestCase):
    """S6: the record rules (shared with the Lua twin)."""

    def test_shared_cases(self):
        for name, row, tx, code, boot, up, expected in CASES:
            with self.subTest(name):self.assertEqual(pair_auto.stuck_next(row, tx, code, boot, up), expected)


class StuckWaitNextCases(unittest.TestCase):
    """a12-71: a cleanup pass that only waits marks the stuck hold when KPU is observed (shared with the Lua twin)."""

    def test_shared_wait_cases(self):
        self.assertGreaterEqual(len(WAIT_CASES), 10)
        for name, row, journal, kpu, boot, up, expected in WAIT_CASES:
            with self.subTest(name):self.assertEqual(pair_auto.stuck_wait_next(row, journal, kpu, boot, up), expected)


class Fixture(unittest.TestCase):
    """A router root (the -45 stand sample): journal HELD-ON-RESERVE, pair HELD/KPU, status BLOCKED/KPU, Auto intent off."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory();self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name);self.runtime = self.root / 'var/run/homensai-vpn';self.persist = self.root / 'etc/homensai-vpn'
        for path in (self.runtime, self.persist, self.root / 'proc/sys/kernel/random', self.root / 'proc/1'):path.mkdir(parents=True)
        (self.root / 'proc/1/cmdline').write_bytes(b'/sbin/procd\0')
        (self.root / 'proc/sys/kernel/random/boot_id').write_text(BOOT + '\n')
        self.uptime(2000)
        self.journal({'phase': 'HELD-ON-RESERVE', 'reason': 'RESERVE-NOT-CONNECTED'})
        self.pair({'phase': 'HELD', 'recovery_error': KPU})
        self.write(self.runtime / 'pair-auto-control.json', {'mode': 'off', 'revision': 'c' * 32})
        self.write(self.runtime / 'auto-control.json', {'mode': 'off'})
        self.status()
        self.mark({'tx': TX, 'code': KPU, 'boot_id': BOOT, 'up0': 1000, 'last_up': 1900, 'prior': 0})  # 900 s marked

    def write(self, path, value):path.write_text(json.dumps(value))

    def uptime(self, value):(self.root / 'proc/uptime').write_text('%s 1.0\n' % value)

    def status(self, **extra):
        self.write(self.runtime / 'native-status.json', dict({'state': 'BLOCKED', 'mode': 'continuous-pair', 'blockers': [KPU],
                                                               'original_restored': False, 'time': 100}, **extra))

    def mark(self, row):self.write(self.persist / guard.STUCK_HELD_FILE, row)

    def pair(self, extra):
        data = dict({'id': 'a' * 32, 'owned': ['wgclient1'], 'before_flags': {'wgclient1': '0', 'ovpnclient1': '1'},
                     'network_identity': 'e' * 64}, **extra)
        self.write(self.persist / 'pair-auto-state.json', {'data': data, 'sha256': digest(data)})

    def journal(self, extra):
        data = dict({'before': ['a', 'b', 'c'], 'after': ['b', 'a', 'c'], 'hash': H, 'source': 'wireguard:1', 'target': 'openvpn:2',
                     'trial_nonce': 'n' * 16, 'started': 90, 'deadline': 200, 'tx': TX}, **extra)
        self.write(self.persist / 'native-transaction.json', {'schema': 1, 'data': data, 'sha256': digest(data)})
        return data

    def loaded(self):
        envelope = json.loads((self.persist / 'native-transaction.json').read_text())
        return (envelope['data'], json.loads((self.runtime / 'native-status.json').read_text()),
                json.loads((self.persist / 'pair-auto-state.json').read_text()))

    def held(self):
        transaction, status, owned = self.loaded()
        return guard.stuck_held(self.root, transaction, status, owned)

    def outcome(self, upgrade=True):
        try:return guard.assess(*guard.snapshot(self.root, upgrade=upgrade))
        except ValueError as error:return str(error)

    def files(self):
        marker = self.persist / guard.MAINTENANCE_MARKER
        return {str(p): p.read_bytes() for p in sorted(self.root.rglob('*')) if p.is_file() and p != marker}

    def main(self, action):
        """lifecycle_guard.main on the fixture (as test_lifecycle_upgrade_recovery): the code it prints/refuses and the logger lines."""
        real = guard.snapshot;logged = [];printed = []
        def run(args, **kwargs):
            if args and args[0] == 'logger':logged.append(args[-1])
            return Mock(returncode=0, stdout=b'')
        with ExitStack() as stack:
            for item in (patch.object(guard, 'ROOT', self.root), patch.object(guard, 'control_lock', nullcontext),
                         patch.object(guard.subprocess, 'run', side_effect=run), patch.object(guard, 'wait_service_exit'),
                         patch.object(guard, 'service_processes', return_value=[]),
                         patch.object(guard, 'snapshot', side_effect=lambda root=None, upgrade=False: real(self.root, upgrade=upgrade)),
                         patch('builtins.print', side_effect=lambda *a, **k: printed.append(a[0]))):
                stack.enter_context(item)
            try:guard.main(action);code = None
            except SystemExit:code = printed[-1] if printed else 'exit'
        return code, logged, printed


class GuardConditions(Fixture):
    """S1/S2: every condition, each one false on its own."""

    def test_s1_age_900_passes_899_does_not(self):
        self.assertEqual(self.held(), 900)
        self.mark({'tx': TX, 'code': KPU, 'boot_id': BOOT, 'up0': 1000, 'last_up': 1899, 'prior': 0})
        self.assertIsNone(self.held())
        self.mark({'tx': TX, 'code': KPU, 'boot_id': BOOT, 'up0': 1000, 'last_up': 1901, 'prior': 0})
        self.assertEqual(self.held(), 901)

    def test_s2_each_condition_false_on_its_own(self):
        cases = {
            'phase RESTORING': lambda: self.journal({'phase': 'RESTORING'}),
            'state HELD': lambda: self.status(state='HELD'),
            'state STOPPED': lambda: self.status(state='STOPPED'),
            'blocker not KPU': lambda: self.status(blockers=['RESERVE-NOT-CONNECTED']),
            'status source differs': lambda: self.status(source='wireguard:9'),
            'status target differs': lambda: self.status(target='openvpn:9'),
            'record of another tx': lambda: self.mark({'tx': 'd' * 32, 'code': KPU, 'boot_id': BOOT, 'up0': 0, 'last_up': 1900, 'prior': 0}),
            'record of another code': lambda: self.mark({'tx': TX, 'code': 'X', 'boot_id': BOOT, 'up0': 0, 'last_up': 1900, 'prior': 0}),
            'record of another boot': lambda: self.mark({'tx': TX, 'code': KPU, 'boot_id': BOOT2, 'up0': 0, 'last_up': 1900, 'prior': 0}),
            'record stale': lambda: self.uptime(1900 + guard.STUCK_HELD_FRESH + 1),
            'record in the future': lambda: self.uptime(1800),
            'record extra field': lambda: self.mark({'tx': TX, 'code': KPU, 'boot_id': BOOT, 'up0': 0, 'last_up': 1900, 'prior': 0, 'x': 1}),
            'record nan-free but negative': lambda: self.mark({'tx': TX, 'code': KPU, 'boot_id': BOOT, 'up0': 0, 'last_up': 1900, 'prior': -1000}),
            'record missing': lambda: (self.persist / guard.STUCK_HELD_FILE).unlink(),
            'record damaged': lambda: (self.persist / guard.STUCK_HELD_FILE).write_text('{'),
            'record symlink': lambda: self.symlink_record(),
            'pair RUNNING': lambda: self.pair({'phase': 'RUNNING', 'recovery_error': KPU}),
            'pair other error': lambda: self.pair({'phase': 'HELD', 'recovery_error': 'PAIR-EXTERNAL-POLICY-CHANGE'}),
            'pair no error': lambda: self.pair({'phase': 'HELD'}),
            'pair recovery-required, status not KPU': lambda: (self.pair({'phase': 'HELD', 'recovery_error': 'PAIR-RECOVERY-REQUIRED'}),
                                                               self.status(blockers=['RESERVE-NOT-CONNECTED'])),
            'pair recovery-required, no mark': lambda: (self.pair({'phase': 'HELD', 'recovery_error': 'PAIR-RECOVERY-REQUIRED'}),
                                                        (self.persist / guard.STUCK_HELD_FILE).unlink()),
            'pair recovery-required, mark of another tx': lambda: (self.pair({'phase': 'HELD', 'recovery_error': 'PAIR-RECOVERY-REQUIRED'}),
                                                                   self.mark({'tx': 'd' * 32, 'code': KPU, 'boot_id': BOOT, 'up0': 0, 'last_up': 1900, 'prior': 0})),
            'pair recovery-required, mark stale': lambda: (self.pair({'phase': 'HELD', 'recovery_error': 'PAIR-RECOVERY-REQUIRED'}),
                                                           self.uptime(1900 + guard.STUCK_HELD_FRESH + 1)),
            'pair recovery-required, RUNNING': lambda: self.pair({'phase': 'RUNNING', 'recovery_error': 'PAIR-RECOVERY-REQUIRED'}),
            'pair checksum bad': lambda: self.write(self.persist / 'pair-auto-state.json', {'data': {'phase': 'HELD', 'recovery_error': KPU}, 'sha256': 'x'}),
            'apply child alive': lambda: self.apply_child(),
            'writer unresolved': lambda: (self.runtime / guard.WRITER_UNRESOLVED).write_text('1'),
            'no boot id': lambda: (self.root / 'proc/sys/kernel/random/boot_id').unlink(),
            'no uptime': lambda: (self.root / 'proc/uptime').unlink(),
        }
        for name, change in cases.items():
            with self.subTest(name):
                self.setUp();self.assertEqual(self.held(), 900);change()
                self.assertIsNone(self.held(), name)

    def symlink_record(self):
        path = self.persist / guard.STUCK_HELD_FILE;target = self.persist / 'elsewhere.json'
        target.write_text(path.read_text());path.unlink()
        try:path.symlink_to(target)
        except OSError:self.skipTest('no symlinks here')

    def apply_child(self):
        (self.root / 'proc/77').mkdir();(self.root / 'proc/77/cmdline').write_bytes(guard.APPLY_CHILD + TX.encode() + b'\0')

    def test_committed_journal_counts_too_nano_x2(self):
        self.journal({'phase': 'COMMITTED', 'reason': None});self.assertEqual(self.held(), 900)
        self.assertIsNone(self.outcome(), 'Nano X2: the same cleanup rollback refused KPU on a COMMITTED journal')
        self.assertEqual(self.outcome(upgrade=False), 'LIFECYCLE-STOP-AUTO-FIRST')

    def test_pair_recovery_required_with_proven_kpu_counts_a12_71(self):
        """Stand -69 22.11.2026: the supervisor's recover() wrote PAIR-RECOVERY-REQUIRED into the pair record, the guard asked for KPU."""
        for phase in ('HELD', 'STOPPING'):
            with self.subTest(phase):
                self.pair({'phase': phase, 'recovery_error': 'PAIR-RECOVERY-REQUIRED'});self.assertEqual(self.held(), 900)
        self.pair({'phase': 'HELD', 'recovery_error': 'PAIR-RECOVERY-REQUIRED'})
        self.assertIsNone(self.outcome(), 'the upgrade passes')
        self.assertEqual(self.outcome(upgrade=False), 'LIFECYCLE-STOP-AUTO-FIRST', 'removal keeps refusing')

    def test_stopping_pair_counts_and_reason_field_counts(self):
        self.pair({'phase': 'STOPPING', 'recovery_error': KPU});self.assertEqual(self.held(), 900)
        self.status(blockers=[], reason=KPU);self.assertEqual(self.held(), 900)


class AgeAcrossBoots(unittest.TestCase):
    """S3: the age sums the marked spans of earlier boots; only the marked time counts, never negative or non-finite."""

    def age(self, row, boot=BOOT, uptime=1000):
        return guard.stuck_row_age(dict({'tx': TX, 'code': KPU, 'boot_id': BOOT}, **row), TX, boot, uptime)

    def test_rows(self):
        self.assertEqual(self.age({'up0': 100, 'last_up': 700, 'prior': 300}, uptime=700), 900)
        self.assertEqual(self.age({'up0': 100, 'last_up': 700, 'prior': 300}, uptime=1000), 900, 'the current uptime never counts')
        self.assertIsNone(self.age({'up0': 100, 'last_up': 700, 'prior': 300}, boot=BOOT2), 'a mark of this boot is required')
        self.assertIsNone(self.age({'up0': 100, 'last_up': 700, 'prior': 300}, uptime=600), 'uptime before the mark')
        self.assertIsNone(self.age({'up0': 800, 'last_up': 700, 'prior': 300}))
        self.assertIsNone(self.age({'up0': 100, 'last_up': float('inf'), 'prior': 300}))
        self.assertIsNone(self.age({'up0': 100, 'last_up': 700, 'prior': float('nan')}))
        self.assertIsNone(self.age({'up0': 100, 'last_up': 700, 'prior': True}))
        self.assertIsNone(self.age({'up0': 100, 'last_up': 700, 'prior': 300}, uptime=None))


class SnapshotAssess(Fixture):
    """S4/S5: the -45 sample passes an upgrade/prepare, never a removal; a healthy hold is refused as before."""

    def test_s4_upgrade_passes_removal_refuses(self):
        self.assertEqual(guard.snapshot(self.root, upgrade=True)[5], 'stuck')
        self.assertIsNone(self.outcome())
        self.assertEqual(self.outcome(upgrade=False), 'LIFECYCLE-STOP-AUTO-FIRST')

    def test_s4_before_900_s_refused_as_on_45(self):
        self.mark({'tx': TX, 'code': KPU, 'boot_id': BOOT, 'up0': 1000, 'last_up': 1890, 'prior': 0})
        self.assertEqual(self.outcome(), 'LIFECYCLE-STOP-AUTO-FIRST')

    def test_s5_healthy_hold_still_refused(self):
        (self.persist / guard.STUCK_HELD_FILE).unlink()
        self.status(state='HELD-ON-RESERVE', blockers=[])
        self.pair({'phase': 'RUNNING'})
        self.assertEqual(self.outcome(), 'LIFECYCLE-STOP-AUTO-FIRST')
        self.pair({'phase': 'STOPPED'});self.status(state='BLOCKED', blockers=['RESERVE-NOT-CONNECTED'])
        self.assertEqual(self.outcome(), 'LIFECYCLE-JOURNAL-ACTIVE')

    def test_auto_on_or_live_intent_still_refused(self):
        self.write(self.runtime / 'pair-auto-control.json', {'mode': 'on', 'revision': 'c' * 32})
        self.assertEqual(self.outcome(), 'LIFECYCLE-STOP-AUTO-FIRST')
        self.write(self.runtime / 'pair-auto-control.json', {'mode': 'off', 'revision': 'c' * 32})
        self.write(self.runtime / 'auto-control.json', {'mode': 'on', 'trial': '', 'time': 1})  # the uci trial (empty) matches: a live request
        self.assertEqual(self.outcome(), 'LIFECYCLE-STOP-AUTO-FIRST')

    def test_guard_writes_nothing_but_the_maintenance_marker_and_logs_once(self):
        before = self.files()
        code, logged, printed = self.main('upgrade')
        self.assertIsNone(code);self.assertEqual(printed[-1], 'LIFECYCLE-UPGRADE-READY');self.assertEqual(self.files(), before)
        self.assertEqual(len(logged), 1);self.assertTrue(logged[0].startswith('LIFECYCLE-STUCK-HELD-ALLOWED: HELD-ON-RESERVE journal stuck 900 s'))
        code, logged, _ = self.main('check')
        self.assertEqual(code, 'LIFECYCLE-STOP-AUTO-FIRST');self.assertEqual(logged, [])

    def test_second_prerm_guard_accepts_the_supervisors_own_failed_shutdown_only_while_stuck(self):
        record = self.runtime / guard.SHUTDOWN_RECORD
        self.write(record, {'ok': False, 'code': 'PAIR-RECOVERY-REQUIRED', 'time': 5})
        self.assertIsNone(self.main('upgrade-stopped')[0])
        self.assertEqual(self.main('check-stopped')[0], 'LIFECYCLE-RECOVERY-UNFINISHED', 'removal never')
        self.write(record, {'ok': False, 'code': guard.SHUTDOWN_EXPECTED, 'expected': True, 'time': 5})
        self.assertEqual(self.main('upgrade-stopped')[0], 'LIFECYCLE-RECOVERY-UNFINISHED', 'a killed supervisor never')
        record.write_text('{')
        self.assertEqual(self.main('upgrade-stopped')[0], 'LIFECYCLE-RECOVERY-UNFINISHED')
        self.write(record, {'ok': False, 'code': 'PAIR-RECOVERY-REQUIRED', 'time': 5})
        self.mark({'tx': TX, 'code': KPU, 'boot_id': BOOT, 'up0': 1000, 'last_up': 1500, 'prior': 0})
        self.assertEqual(self.main('upgrade-stopped')[0], 'LIFECYCLE-RECOVERY-UNFINISHED', 'not stuck long enough')

    def test_prepare_of_the_next_package_passes_too(self):
        code, _, printed = self.main('prepare')
        self.assertIsNone(code);self.assertEqual(printed[-1], 'LIFECYCLE-INSTALL-READY')


class Writer(unittest.TestCase):
    """S6: stuck_mark / stuck_sync / stuck_clear on a flash directory."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory();self.addCleanup(temporary.cleanup)
        self.persist = Path(temporary.name);self.clock = [100.7, BOOT];self.lines = []
        for item in (patch.object(agent, 'PERSIST', self.persist), patch.object(pair_auto, 'boot_clock', side_effect=lambda: tuple(self.clock)),
                     patch.object(pair_auto, '_log', side_effect=self.lines.append)):
            item.start();self.addCleanup(item.stop)

    def row(self):
        path = self.persist / pair_auto.STUCK_FILE
        return json.loads(path.read_text()) if path.exists() else None

    def test_mark_pace_boot_tx_and_clear(self):
        j = {'phase': 'HELD-ON-RESERVE', 'tx': TX}
        self.assertTrue(pair_auto.stuck_mark(j, KPU))
        self.assertEqual(self.row(), {'tx': TX, 'code': KPU, 'boot_id': BOOT, 'up0': 100, 'last_up': 100, 'prior': 0})
        self.assertEqual(len(self.lines), 1);self.assertTrue(self.lines[0].startswith('PAIR-STUCK-HELD: '))
        self.clock[0] = 150;self.assertFalse(pair_auto.stuck_mark(j, KPU), 'paced')
        self.clock[0] = 161;self.assertTrue(pair_auto.stuck_mark(j, KPU));self.assertEqual(self.row()['last_up'], 161)
        self.assertEqual(len(self.lines), 1, 'one line per new record, not per mark')
        self.clock[:] = [30, BOOT2];self.assertTrue(pair_auto.stuck_mark(j, KPU))
        self.assertEqual(self.row(), {'tx': TX, 'code': KPU, 'boot_id': BOOT2, 'up0': 30, 'last_up': 30, 'prior': 61})
        self.assertFalse(pair_auto.stuck_sync(j), 'the same journal still held: kept')
        self.assertTrue(pair_auto.stuck_sync(dict(j, phase='ROLLED-BACK')));self.assertIsNone(self.row())
        self.assertTrue(pair_auto.stuck_mark(j, KPU));self.assertTrue(pair_auto.stuck_sync(dict(j, tx='d' * 32)))
        self.assertTrue(pair_auto.stuck_mark(j, KPU));self.assertTrue(pair_auto.stuck_clear());self.assertFalse(pair_auto.stuck_clear())
        self.assertFalse(pair_auto.stuck_sync({}), 'nothing to remove')

    def test_only_a_held_journal_and_kpu(self):
        self.assertFalse(pair_auto.stuck_mark({'phase': 'ARMED', 'tx': TX}, KPU))
        self.assertFalse(pair_auto.stuck_mark({'phase': 'ROLLED-BACK', 'tx': TX}, KPU))
        self.assertFalse(pair_auto.stuck_mark({'phase': 'HELD-ON-RESERVE', 'tx': TX}, 'RESERVE-NOT-CONNECTED'))
        self.assertFalse(pair_auto.stuck_mark({'phase': 'HELD-ON-RESERVE'}, KPU))
        self.clock[:] = [None, None];self.assertFalse(pair_auto.stuck_mark({'phase': 'HELD-ON-RESERVE', 'tx': TX}, KPU))
        self.assertIsNone(self.row())

    def test_committed_is_marked_nano_x2(self):
        self.assertTrue(pair_auto.stuck_mark({'phase': 'COMMITTED', 'tx': TX}, KPU))
        self.assertFalse(pair_auto.stuck_sync({'phase': 'COMMITTED', 'tx': TX}))
        self.assertTrue(pair_auto.stuck_sync({'phase': 'HELD-ON-RESERVE', 'tx': 'd' * 32}))

    def test_never_raises(self):
        (self.persist / pair_auto.STUCK_FILE).mkdir()
        self.assertFalse(pair_auto.stuck_mark({'phase': 'HELD-ON-RESERVE', 'tx': TX}, KPU))
        self.assertFalse(pair_auto.stuck_clear())


JOURNAL = {'source': 'primary', 'target': 'reserve', 'before': ['a', 'b'], 'after': ['b', 'a'], 'hash': H, 'phase': 'HELD-ON-RESERVE',
           'reason': 'RESERVE-NOT-CONNECTED', 'tx': TX}
STATE = {'id': 's', 'phase': 'HELD', 'order': ['b', 'a'], 'policy_hash': H, 'owned': [], 'network_identity': 'n', 'recovery_error': KPU}


def cleanup_pass(journal, finish, waiting=False, kpu=True, backend=None):
    """One pair_auto.cleanup pass of the held journal; finish_committed refuses (attest forever failing) or finishes."""
    if backend is None:backend = Mock()
    backend.order.return_value = (['b', 'a'], H)
    backend.attest_policy.return_value = ({'verified': False, 'code': KPU, 'site': 's'} if kpu else {'verified': True, 'role': 'source'})
    with ExitStack() as stack:
        for item in (
                patch.object(native, 'journal_read', return_value=dict(journal)),
                patch('pair_policy.metadata', return_value={'primary_order': ['a', 'b'], 'session_order': ['b', 'a']}),
                patch('pair_interfaces.state', return_value=[]), patch.object(pair_auto, 'reserve_renumbered', return_value=False),
                patch.object(pair_auto, 'stop_quick', return_value=False), patch.object(pair_auto, 'held_unchanged', return_value=None),
                patch.object(pair_auto, 'reserve_waits', return_value=waiting), patch.object(pair_auto, 'outside_recheck', return_value=False),
                patch.object(pair_auto, 'read_state', return_value=dict(STATE)), patch.object(pair_auto, 'save'),
                patch.object(pair_auto, 'ensure_devices'), patch.object(pair_auto, 'boot_handover', return_value=False),
                patch.object(pair_auto, 'cleanup_hold_fast', return_value=(None, False, None)), patch.object(pair_auto, 'owner_stop', return_value=False),
                patch.object(pair_auto, 'cleanup_keeps_primary', return_value=False), patch.object(pair_auto, 'cleanup_reason', return_value='PAIR-STOPPED'),
                patch.object(pair_auto, 'cleanup_wait'), patch.object(pair_auto, 'cleanup_bound_due', return_value=None),
                patch.object(pair_auto, 'skeleton_rebuild', return_value=False), patch.object(pair_auto, 'kernel_site_log'),
                patch.object(native, 'finish_committed', side_effect=finish),
                patch.object(pair_auto, 'boot_keep', return_value=False), patch.object(pair_auto, 'release_clients', return_value=[]),
                patch.object(pair_auto, 'carrying_interface', return_value=None), patch.object(pair_auto, '_finish_stopped'),
                patch('auto_control.control_lock')):
            stack.enter_context(item)
        try:return pair_auto.cleanup(backend, dict(STATE), keep=True, restart=True)
        except native.Refused as error:return str(error)


class UpgradeFromStuckState(Fixture):
    """CI 'upgrade from stuck state': HELD-ON-RESERVE and an attestation that never passes. The real cleanup passes (every 11 s) mark
    the age; the prerm guard pair (upgrade, then upgrade-stopped after the supervisor's failed shutdown) refuses before 900 s of marked
    stuck time and passes after it - with no write of its own. A finished cleanup removes the record."""

    def setUp(self):
        super().setUp()
        (self.persist / guard.STUCK_HELD_FILE).unlink()
        self.up = 1000.0;self.uptime(self.up)
        for item in (patch.object(agent, 'PERSIST', self.persist), patch.object(pair_auto, 'boot_clock', side_effect=lambda: (self.up, BOOT)),
                     patch.object(pair_auto, '_log')):
            item.start();self.addCleanup(item.stop)

    def refuse(self, *args, **kwargs):raise native.Refused(KPU)

    def run_until(self, until):
        while self.up < until:
            self.assertEqual(cleanup_pass(JOURNAL, self.refuse), KPU, 'the refusal is raised as before')
            self.up += 11;self.uptime(self.up)

    def prerm(self):
        self.write(self.runtime / guard.SHUTDOWN_RECORD, {'ok': False, 'code': 'PAIR-RECOVERY-REQUIRED', 'time': 5})
        first = self.main('upgrade')[0]
        second = self.main('upgrade-stopped')[0]
        return first, second

    def test_prerm_refuses_before_900_s_and_passes_after(self):
        self.assertEqual(self.prerm(), ('LIFECYCLE-STOP-AUTO-FIRST', 'LIFECYCLE-STOP-AUTO-FIRST'), 'no record yet: refused as on -45')
        self.run_until(1000 + 880)
        self.assertLess(json.loads((self.persist / guard.STUCK_HELD_FILE).read_text())['last_up'] - 1000, 900)
        self.assertEqual(self.prerm(), ('LIFECYCLE-STOP-AUTO-FIRST', 'LIFECYCLE-STOP-AUTO-FIRST'), 'before 900 s')
        self.assertEqual(self.outcome(upgrade=False), 'LIFECYCLE-STOP-AUTO-FIRST')
        self.run_until(1000 + 1000)
        before = self.files()
        self.assertEqual(self.prerm(), (None, None), 'after 900 s of marked stuck time')
        self.assertEqual(self.files(), before, 'the guard writes nothing (the shutdown record is the fixture\'s)')
        self.assertEqual(self.main('check')[0], 'LIFECYCLE-STOP-AUTO-FIRST', 'removal keeps refusing')
        row = json.loads((self.persist / guard.STUCK_HELD_FILE).read_text())
        self.assertEqual(row['code'], KPU);self.assertEqual(row['tx'], TX)

    def test_marks_at_most_once_a_minute(self):
        writes = []
        real = agent.atomic_json
        with patch.object(agent, 'atomic_json', side_effect=lambda p, v: writes.append(v['last_up']) or real(p, v)):
            self.run_until(1000 + 600)
        self.assertTrue(all(b - a >= pair_auto.STUCK_MARK_EVERY for a, b in zip(writes, writes[1:])), writes)
        self.assertLessEqual(len(writes), 11)

    def test_age_survives_a_reboot(self):
        self.run_until(1000 + 500)
        (self.root / 'proc/sys/kernel/random/boot_id').write_text(BOOT2 + '\n')
        self.up = 60.0;self.uptime(self.up)
        with patch.object(pair_auto, 'boot_clock', side_effect=lambda: (self.up, BOOT2)):
            self.run_until(60 + 300)
            self.assertEqual(self.prerm()[0], 'LIFECYCLE-STOP-AUTO-FIRST')
            self.run_until(60 + 520)
            self.assertEqual(self.prerm(), (None, None), 'about 500 s before the reboot + 400 s after')

    def test_finished_cleanup_removes_the_record(self):
        self.run_until(1000 + 100)
        self.assertTrue((self.persist / guard.STUCK_HELD_FILE).exists())
        self.assertTrue(cleanup_pass(JOURNAL, lambda *a, **k: True) is not None)
        self.assertFalse((self.persist / guard.STUCK_HELD_FILE).exists())

    def test_closed_journal_removes_the_record(self):
        self.run_until(1000 + 100)
        with patch.object(native, 'rollback'), patch('pair_policy.state_order_matches', return_value=False):
            cleanup_pass(dict(JOURNAL, phase='ROLLED-BACK'), self.refuse)
        self.assertFalse((self.persist / guard.STUCK_HELD_FILE).exists())


class UpgradeFromWaitingState(Fixture):
    """a12-71 (stand -69 22.11.2026): the journal HELD-ON-RESERVE, every cleanup pass (~32 s) only WAITS (PAIR-CLEANUP-WAIT: SOURCE-NOT-VERIFIED,
    owner Stop no), finish_committed is never reached, so no refusal marked the stuck hold and the mark stood at 397 s for good. The pair
    record says PAIR-RECOVERY-REQUIRED (recover()). A KPU the pass observes now keeps the mark growing; the guard lets the upgrade through
    after 900 s; a healthy hold of the owner (no KPU) never marks and never passes."""

    PASS = 32

    def setUp(self):
        super().setUp()
        (self.persist / guard.STUCK_HELD_FILE).unlink()
        self.up = 1000.0;self.uptime(self.up)
        self.pair({'phase': 'STOPPING', 'recovery_error': 'PAIR-RECOVERY-REQUIRED'})
        self.journal({'phase': 'HELD-ON-RESERVE', 'reason': 'SOURCE-NOT-VERIFIED'})
        self.backend = Mock()
        for item in (patch.object(agent, 'PERSIST', self.persist), patch.object(pair_auto, 'boot_clock', side_effect=lambda: (self.up, BOOT)),
                     patch.object(pair_auto, '_log')):
            item.start();self.addCleanup(item.stop)

    def no_finish(self, *args, **kwargs):raise AssertionError('a waiting pass never reaches finish_committed')

    def run_until(self, until, kpu=True):
        while self.up < until:
            self.assertIs(cleanup_pass(JOURNAL, self.no_finish, waiting=True, kpu=kpu, backend=self.backend), False)
            self.up += self.PASS;self.uptime(self.up)

    def record(self):
        path = self.persist / guard.STUCK_HELD_FILE
        return json.loads(path.read_text()) if path.exists() else None

    def outcome_pair(self):
        self.write(self.runtime / guard.SHUTDOWN_RECORD, {'ok': False, 'code': 'PAIR-RECOVERY-REQUIRED', 'time': 5})
        return self.main('upgrade')[0], self.main('upgrade-stopped')[0]

    def test_waiting_passes_with_kpu_grow_the_mark_and_the_guard_passes_after_900_s(self):
        self.assertEqual(self.outcome_pair(), ('LIFECYCLE-STOP-AUTO-FIRST', 'LIFECYCLE-STOP-AUTO-FIRST'), 'no mark yet: refused as on the stand')
        self.run_until(1000 + 400)
        row = self.record();self.assertEqual((row['tx'], row['code']), (TX, KPU))
        self.assertGreater(row['last_up'] - row['up0'], 300, 'the mark grows while the journal only waits')
        self.assertEqual(self.outcome_pair()[0], 'LIFECYCLE-STOP-AUTO-FIRST', 'before 900 s')
        self.run_until(1000 + 1000)
        row = self.record();self.assertGreaterEqual(row['last_up'] - row['up0'], 900)
        before = self.files()
        self.assertEqual(self.outcome_pair(), (None, None), 'after 900 s of marked waiting: the upgrade passes (PAIR-RECOVERY-REQUIRED + KPU)')
        self.assertEqual(self.files(), before, 'the guard writes nothing')
        self.assertEqual(self.main('check')[0], 'LIFECYCLE-STOP-AUTO-FIRST', 'removal keeps refusing')

    def test_healthy_hold_without_kpu_never_marks_and_never_passes(self):
        self.status(state='HELD-ON-RESERVE', blockers=[]);self.pair({'phase': 'RUNNING'})
        self.run_until(1000 + 2000, kpu=False)
        self.assertIsNone(self.record(), 'no KPU observed: no record at all')
        self.assertEqual(self.outcome_pair()[0], 'LIFECYCLE-STOP-AUTO-FIRST')
        self.assertEqual(self.outcome(), 'LIFECYCLE-STOP-AUTO-FIRST')

    def test_marks_at_most_once_a_minute_and_reads_the_attestation_only_when_due(self):
        writes = []
        real = agent.atomic_json
        with patch.object(agent, 'atomic_json', side_effect=lambda p, v: writes.append(v['last_up']) or real(p, v)):
            self.run_until(1000 + 640)
        self.assertTrue(all(b - a >= pair_auto.STUCK_MARK_EVERY for a, b in zip(writes, writes[1:])), writes)
        self.assertLessEqual(self.backend.attest_policy.call_count, len(writes) + 1, 'the read-only attestation only when a write is due')

    def test_kpu_that_clears_stops_the_growth(self):
        self.run_until(1000 + 300)
        last = self.record()['last_up']
        self.run_until(1000 + 700, kpu=False)
        self.assertEqual(self.record()['last_up'], last, 'no KPU observed: the record ages instead of growing')

    def test_waiting_mark_failure_never_breaks_the_pass(self):
        self.backend.attest_policy.side_effect = OSError('boom')
        self.assertIs(cleanup_pass(JOURNAL, self.no_finish, waiting=True, backend=self.backend), False)
        self.assertIsNone(self.record())


class OwnerStopWhileAutoIsOff(unittest.TestCase):
    """a12-71: the page's Stop (native_stop, request_source manual) at Auto already off still rotates the control revision and writes
    the pair's off intent with it - that is what lets the supervisor treat the held journal as an owner Stop and roll it back."""

    def test_repeated_manual_stop_rotates_the_revision_and_rewrites_the_pair_intent(self):
        import auto_control as control
        with tempfile.TemporaryDirectory() as name:
            path = Path(name)
            with patch.object(control, 'RUNTIME', path), patch.object(control, 'PERSIST', path), \
                    patch.object(agent, 'command', return_value=b'{"settings":{"native_trial":"nonce"}}'):
                agent.atomic_json(path / 'pair-auto-control.json', {'mode': 'off', 'revision': 'a' * 32, 'time': 1.0, 'request_source': 'manual'})
                self.assertTrue(control.stop(runtime=path, persist=path, request_source='manual')['queued'])
                first = json.loads((path / 'pair-auto-control.json').read_text())
                reply = control.stop(runtime=path, persist=path, request_source='manual')
                second = json.loads((path / 'pair-auto-control.json').read_text())
                revision = json.loads((path / 'auto-control-revision.json').read_text())['revision']
        self.assertTrue(reply['already_requested'])
        self.assertEqual((second['mode'], second['request_source']), ('off', 'manual'))
        self.assertEqual(second['revision'], revision)
        self.assertNotEqual(second['revision'], first['revision'], 'a new revision: the supervisor sees a new owner Stop')


class HooksCarryTheGuard(unittest.TestCase):
    def test_every_embedded_guard_has_stuck_held(self):
        from package_hooks import scripts
        source = (HERE.parent / 'files/usr/lib/homensai-vpn/lifecycle_guard.py').read_text(encoding='utf8')
        hooks = scripts()
        for name in ('preinst', 'postinst', 'prerm'):
            with self.subTest(name):
                self.assertIn('def stuck_held(', hooks[name]);self.assertIn(source, hooks[name])
        self.assertEqual(hooks['prerm'].count('def stuck_held('), 2, 'both prerm guards (before and after the stop)')


if __name__ == '__main__':
    unittest.main()
