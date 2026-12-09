# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-50.

(1) PAIR-CLEANUP-BOUND (plug -48 P1.1/P10.1, private/AUTO-400S-A1248-20261117.ru.md): the boot cleanup of a HELD-ON-RESERVE journal
waited PAIR-CLEANUP-WAIT RESERVE-NOT-CONNECTED ~250 s while the own carry kept the LAN on the healthy primary. After
CLEANUP_RESERVE_BOUND s of that carry, with the primary proven and the reserve not, the journal is closed ROLLED-BACK
(native_switch.release_unready_reserve) and the cleanup goes on to its tail.

(2) 9561 class on -49 (plug nt10-plugp23755): the boot rollback closed the journal (ROLLED-BACK) while its own carry still carried the
LAN; rollback_carry_table no longer accepted our rule 5000 (no rollback phase, no session of this boot), so the old session's cleanup
refused its restore KERNEL-POLICY-UNVERIFIED for ~200 s until the carry was handed to GL. carry_rollback_done accepts it; a KPU refusal of
that restore takes the bounded no-switch rebuild (cleanup_kernel_refused).

Lua twin: lua/test_a1250_cleanup_bound.lua."""
from contextlib import ExitStack
from pathlib import Path
import sys
import unittest
from unittest import mock
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'files/usr/lib/homensai-vpn'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import native_switch as native  # noqa: E402
import pair_auto  # noqa: E402
import pair_own  # noqa: E402
import test_own_carry as oc  # noqa: E402

H = 'h' * 64
# session order = the reserve's (role target), the journal held on the reserve (current role target)
CONTEXT = {'primary_order': ['a', 'b'], 'session_order': ['b', 'a']}
JOURNAL = {'source': 'primary', 'target': 'reserve', 'before': ['a', 'b'], 'after': ['b', 'a'], 'hash': H, 'phase': 'HELD-ON-RESERVE',
           'reason': 'RESERVE-NOT-CONNECTED', 'tx': 't1'}
STATE = {'id': 's', 'phase': 'HELD', 'order': ['b', 'a'], 'policy_hash': H, 'owned': [], 'network_identity': 'n'}
MARKER = {'own': True, 'carrier': 'primary', 'own_at': 80.0}


def ready_backend(source=True, target=False, writer=False):
    backend = Mock()
    backend.writer_unresolved.return_value = writer
    backend.policy.return_value = {'settings': {}}
    # a12-51: the primary is proven by its live probe (health); recovery_ready of the primary is False while the reserve's vendor group
    # is not SETTLED (the real coupling of diagnosis resolve_pair, -50 stand 18.11), so it is never what lets the bound through
    def ready(identifier, settings):
        if identifier == 'primary':return False
        value = {'reserve': target}[identifier]
        if isinstance(value, Exception):raise value
        return value
    def health(identifier):
        value = {'primary': source, 'reserve': target}[identifier]
        if isinstance(value, Exception):raise value
        return value
    backend.recovery_ready.side_effect = ready
    backend.health.side_effect = health
    return backend


class BoundCondition(unittest.TestCase):
    """T1/T2: cleanup_bound_due, every point false on its own."""

    def due(self, backend=None, state=None, journal=None, context=CONTEXT, stop_revision=None, quick=False, marker=MARKER, up=175.0,
            owner=False, live=True, current='target', wanted='target', last=None):
        pair_auto._cleanup_bound_last.clear()
        if last is not None:pair_auto._cleanup_bound_last['at'] = last
        with patch.object(pair_auto, 'carry_marker', return_value=marker), patch.object(pair_auto, '_uptime', return_value=up), \
                patch.object(pair_auto, 'owner_stop', return_value=owner), patch.object(pair_auto, 'carry_session_live', return_value=live), \
                patch('pair_policy.current_role', return_value=current), patch('pair_policy.role', return_value=wanted):
            return pair_auto.cleanup_bound_due(backend or ready_backend(), dict(state or STATE), dict(journal or JOURNAL), context,
                                               stop_revision, quick)

    def tearDown(self):pair_auto._cleanup_bound_last.clear()

    def test_t1_true_after_the_bound(self):
        self.assertEqual(self.due(), 95.0)
        self.assertEqual(self.due(up=170.0), 90.0, 'exactly the bound')
        self.assertEqual(self.due(current='source'), 95.0, '-49 fillers: the live order on the primary (handover refused ROLE source)')
        self.assertEqual(self.due(wanted='source'), 95.0, 'a12-51 (H2): a session started on the primary (session order role source)')

    def test_t2_each_point_false(self):
        cases = {
            'age 89 s': dict(up=169.0),
            'no own carry': dict(marker=dict(MARKER, own=False)),
            'carrier is neither source nor target': dict(marker=dict(MARKER, carrier='other')),
            'a12-52 carrier is the target, the target not healthy': dict(marker=dict(MARKER, carrier='reserve')),
            'no marker (another boot)': dict(marker=None),
            'own_at missing': dict(marker={'own': True, 'carrier': 'primary'}),
            'own_at negative': dict(marker=dict(MARKER, own_at=-1)),
            'own_at nan': dict(marker=dict(MARKER, own_at=float('nan'))),
            'owner stop': dict(owner=True),
            'owner stop unknown': dict(owner=None),
            'quick': dict(quick=True),
            'stop revision': dict(stop_revision=7),
            'no context': dict(context=None),
            'phase COMMITTED': dict(journal=dict(JOURNAL, phase='COMMITTED')),
            'reason SOURCE-NOT-VERIFIED': dict(journal=dict(JOURNAL, reason='SOURCE-NOT-VERIFIED')),
            'current role unknown': dict(current=None),
            'no session mark': dict(live=False),
            'server change': dict(state=dict(STATE, server_change={})),
            'source not ready': dict(backend=ready_backend(source=False)),
            'source ready unknown': dict(backend=ready_backend(source=None)),
            'source probe raises': dict(backend=ready_backend(source=OSError('x'))),
            'reserve ready': dict(backend=ready_backend(target=True)),
            'writer unresolved': dict(backend=ready_backend(writer=True)),
            'writer unknown': dict(backend=ready_backend(writer=None)),
            'paced after a try': dict(last=150.0),
        }
        for name, kwargs in cases.items():
            self.assertIsNone(self.due(**kwargs), name)
        self.assertEqual(self.due(last=100.0), 95.0, 'a try 75 s ago no longer paces')


class RealCouplingT10(unittest.TestCase):
    """a12-51 T10 (-50 stand 18.11 02:18-02:23, private/BOUND-NOFIRE-A1250-20261118.ru.md): the bound never fired. A real pair_policy
    journal context (a session started on the primary: session order role 'source', the live order the reserve's), the REAL role and
    current_role, recovery_ready False for BOTH ids (the reserve's vendor group not SETTLED: coordination not READY) and health True only
    for the primary. -50 returned None here (role 'source' and recovery_ready(primary) False); -51 closes after 90 s of own carry."""

    def setUp(self):
        import pair_policy
        selection = {'source_rule': 's', 'target_rule': 't', 'direction': 'first', 'generic_rules': ['s', 't', 'other'],
                     'order': ['global', 's', 't', 'other'], 'source': {'id': 'primary'}, 'target': {'id': 'reserve'}}
        before = selection['order']
        self.context = pair_policy.transition(selection, before, 'target')
        self.journal = {'phase': 'HELD-ON-RESERVE', 'reason': 'RESERVE-NOT-CONNECTED', 'source': 'primary', 'target': 'reserve', 'tx': 't1',
                        'before': before, 'after': ['global', 't', 's', 'other'], 'hash': H, 'pair_transition': self.context}
        self.assertEqual(pair_policy.metadata(self.journal), self.context)
        self.state = {'id': 's', 'phase': 'HELD', 'order': list(before), 'policy_hash': H}
        self.assertEqual(pair_policy.role(self.context, self.state['order']), 'source', 'the stand: a session started on the primary')
        self.assertEqual(pair_policy.current_role(self.journal), 'target')
        self.lines = []
        pair_auto._cleanup_bound_last.clear();pair_auto._bound_why.clear()
        self.addCleanup(pair_auto._cleanup_bound_last.clear);self.addCleanup(pair_auto._bound_why.clear)

    def backend(self, healthy=True, reserve=False):
        backend = Mock()
        backend.writer_unresolved.return_value = False
        backend.policy.return_value = {'settings': {}}
        backend.recovery_ready.side_effect = lambda ident, settings: reserve if ident == 'reserve' else False
        backend.health.side_effect = lambda ident: healthy if ident == 'primary' else False
        return backend

    def due(self, backend, marker=MARKER, up=175.0):
        with patch.object(pair_auto, '_uptime', return_value=up), patch.object(pair_auto, 'carry_marker', return_value=marker), \
                patch.object(pair_auto, 'carry_session_live', return_value=True), patch.object(pair_auto, 'owner_stop', return_value=False), \
                patch.object(pair_auto, '_log', side_effect=self.lines.append):
            return pair_auto.cleanup_bound_due(backend, dict(self.state), dict(self.journal), self.context)

    def test_t10_fires_on_the_healthy_primary_with_the_real_coupling_and_role(self):
        self.assertEqual(self.due(self.backend()), 95.0)
        self.assertEqual(self.lines, [])

    def test_t10_trace_names_what_holds_it_back(self):
        self.assertIsNone(self.due(self.backend(healthy=False)))
        self.assertEqual(self.lines, ['PAIR-CLEANUP-BOUND-WAIT: SOURCE-NOT-HEALTHY'])
        self.assertIsNone(self.due(self.backend(healthy=False), up=180.0))
        self.assertEqual(len(self.lines), 1, 'the same tag within 60 s: one line')
        self.assertIsNone(self.due(self.backend(reserve=True), up=181.0))
        self.assertEqual(self.lines[-1], 'PAIR-CLEANUP-BOUND-WAIT: RESERVE-READY (the usual return)', 'a new tag: at once')
        self.assertIsNone(self.due(self.backend(), marker=dict(MARKER, carrier='reserve'), up=182.0))
        # a12-53 (X1 review 1.1b): the target branch has no role check of its own (the real cleanup writes RESERVE-NOT-CONNECTED only
        # for a target-role restore order); this crafted primary-order fixture now stops at the reserve's live probe
        self.assertEqual(self.lines[-1], 'PAIR-CLEANUP-BOUND-WAIT: CARRY-ON-TARGET target not healthy')
        self.assertIsNone(self.due(self.backend(), marker=dict(MARKER, carrier='other'), up=183.0))
        self.assertEqual(self.lines[-1], 'PAIR-CLEANUP-BOUND-WAIT: CARRY own=True carrier=other')
        n = len(self.lines)
        self.assertIsNone(self.due(self.backend(), up=169.0), 'under the bound')
        self.assertEqual(len(self.lines), n, 'too early is silent')


def run_cleanup(due, release=True, finished=False, events=None):
    events = [] if events is None else events
    state = dict(STATE, phase='RUNNING')
    backend = Mock();backend.order.return_value = (['b', 'a'], H)
    def release_fn(b, journal, order, age):
        events.append(('release', list(order), age));return release
    with ExitStack() as stack:
        for item in (
                patch.object(native, 'journal_read', return_value=dict(JOURNAL)), patch('pair_policy.metadata', return_value=CONTEXT),
                patch('pair_interfaces.state', return_value=[]), patch.object(pair_auto, 'reserve_renumbered', return_value=False),
                patch.object(pair_auto, 'stop_quick', return_value=False), patch.object(pair_auto, 'held_unchanged', return_value=None),
                patch.object(pair_auto, 'reserve_waits', return_value=False), patch.object(pair_auto, 'outside_recheck', return_value=False),
                patch.object(pair_auto, 'read_state', return_value=state), patch.object(pair_auto, 'save', side_effect=lambda s: events.append(('save', s['phase']))),
                patch.object(pair_auto, 'ensure_devices'), patch.object(pair_auto, 'boot_handover', return_value=False),
                patch.object(pair_auto, 'cleanup_hold_fast', return_value=(None, False, None)), patch.object(pair_auto, 'owner_stop', return_value=False),
                patch.object(pair_auto, 'cleanup_keeps_primary', return_value=False), patch.object(pair_auto, 'cleanup_reason', return_value='PAIR-STOPPED'),
                patch.object(pair_auto, 'cleanup_wait', side_effect=lambda *a: events.append(('wait', a[0]))),
                patch.object(pair_auto, 'cleanup_bound_due', return_value=due), patch.object(pair_auto, '_uptime', return_value=175.0),
                patch.object(native, 'release_unready_reserve', side_effect=release_fn),
                patch.object(native, 'finish_committed', side_effect=lambda *a, **k: events.append(('finish',)) or finished),
                patch.object(pair_auto, 'boot_keep', return_value=False), patch.object(pair_auto, 'release_clients', return_value=[]),
                patch.object(pair_auto, 'carrying_interface', return_value=None),
                patch.object(pair_auto, '_finish_stopped', side_effect=lambda *a, **k: events.append(('stopped',))),
                patch('auto_control.control_lock')):
            stack.enter_context(item)
        result = pair_auto.cleanup(backend, dict(state), keep=True, restart=True)
    return result, events


class BoundInCleanup(unittest.TestCase):
    def tearDown(self):pair_auto._cleanup_bound_last.clear()

    def test_t3_due_releases_once_and_goes_to_the_tail(self):
        result, events = run_cleanup(95.0)
        self.assertTrue(result)
        self.assertEqual(events, [('save', 'STOPPING'), ('finish',), ('release', ['b', 'a'], 95.0), ('stopped',)])
        self.assertEqual(pair_auto._cleanup_bound_last.get('at'), 175.0, 'the try paces the next one')

    def test_t4_not_due_holds_as_before(self):
        result, events = run_cleanup(None)
        self.assertFalse(result)
        self.assertEqual(events, [('save', 'STOPPING'), ('finish',), ('save', 'HELD'), ('wait', 'RESERVE-NOT-CONNECTED')])

    def test_t4_failed_release_holds_as_before(self):
        result, events = run_cleanup(95.0, release=False)
        self.assertFalse(result)
        self.assertEqual(events[-2:], [('save', 'HELD'), ('wait', 'RESERVE-NOT-CONNECTED')])

    def test_finished_pass_never_asks_the_bound(self):
        with patch.object(pair_auto, 'cleanup_bound_due', side_effect=AssertionError('asked')):
            pass
        result, events = run_cleanup(95.0, finished=True)
        self.assertTrue(result);self.assertNotIn('release', [e[0] for e in events])


class BoundInReserveWaits(unittest.TestCase):
    """T5: the quiet branch never calls finish_committed, so a due bound makes it a full pass."""

    def setUp(self):
        pair_auto._hold_fallback_reset()  # a12-70: the bounded fallback tracker is module state; a stale hold start made it due

    def waits(self, due):
        backend = Mock();backend.devices.return_value = ['wgclient1']
        with patch.object(pair_auto, '_handover_open', return_value=False), patch.object(pair_auto, 'cleanup_bound_due', return_value=due), \
                patch.object(pair_auto, 'cleanup_reason', return_value='R'), patch.object(pair_auto, 'cleanup_hold', return_value=None), \
                patch.object(pair_auto, 'owner_stop', return_value=False), patch.object(pair_auto, 'cleanup_keeps_primary', return_value=False), \
                patch.object(pair_auto, 'stop_quick', return_value=False), patch.object(native, 'hold_unchanged', return_value=True):
            return pair_auto.reserve_waits(backend, dict(STATE), dict(JOURNAL), CONTEXT)

    def test_t5(self):
        self.assertFalse(self.waits(95.0))
        self.assertTrue(self.waits(None))


def release_backend(order=(['b', 'a'], H), apply_error=None, writer=False):
    backend = Mock()
    backend.writer_unresolved.return_value = writer
    backend.order.return_value = order
    backend.devices.return_value = ['wgclient1']
    if apply_error is not None:backend.apply.side_effect = apply_error
    return backend


class ReleaseUnreadyReserve(unittest.TestCase):
    def release(self, backend, journal=None, restore=('b', 'a')):
        journal = dict(JOURNAL) if journal is None else journal
        writes = [];logs = []
        with patch('pair_policy.metadata', return_value=CONTEXT), patch.object(native, 'journal_write', side_effect=lambda j: writes.append(dict(j))), \
                patch.object(native, 'safe_log', side_effect=logs.append), patch.object(native, 'abandon') as abandon:
            try:result = native.release_unready_reserve(backend, journal, list(restore), 95.4)
            except native.Refused as error:result = error
        return result, journal, writes, logs, abandon

    def test_t6_success(self):
        backend = release_backend(order=(['a', 'b'], H))
        result, journal, writes, logs, abandon = self.release(backend)
        self.assertIs(result, True)
        backend.reorder.assert_called_once_with(['b', 'a']);backend.apply.assert_called_once();backend.guard.assert_called_once_with(['wgclient1'])
        backend.unguard.assert_not_called();abandon.assert_not_called()
        self.assertEqual(journal['phase'], 'ROLLED-BACK');self.assertEqual(journal['reason'], 'PAIR-CLEANUP-BOUND')
        self.assertIs(journal['kernel_policy_verified'], False);self.assertEqual(journal['restored_order'], ['b', 'a'])
        self.assertEqual(journal['rollback_failures'], 0);self.assertEqual(len(writes), 1)
        self.assertEqual(logs, ['PAIR-CLEANUP-BOUND: reserve not ready after 95 s of own carry on the healthy primary primary; journal closed '
                                'ROLLED-BACK, the reserve is checked by the next session'])

    def test_t6_no_reorder_when_the_order_is_already_the_sessions(self):
        backend = release_backend()
        result = self.release(backend)[0]
        self.assertIs(result, True);backend.reorder.assert_not_called();backend.apply.assert_called_once()

    def test_t7_apply_fails_journal_stays_held(self):
        backend = release_backend(apply_error=OSError('rtp2'))
        result, journal, writes, logs, abandon = self.release(backend)
        self.assertIs(result, False);self.assertEqual(journal['phase'], 'HELD-ON-RESERVE');self.assertEqual(writes, [])
        backend.guard.assert_called_once_with(['wgclient1']);abandon.assert_not_called()
        self.assertTrue(logs[0].startswith('PAIR-CLEANUP-BOUND-RETRY'))

    def test_t8_foreign_policy_and_writer(self):
        result, journal, writes, logs, abandon = self.release(release_backend(order=(['b', 'a'], 'x' * 64)))
        self.assertEqual(str(result), 'EXTERNAL-POLICY-CHANGE-RELEASED');abandon.assert_called_once()
        result, journal, writes, logs, abandon = self.release(release_backend(order=(['c'], H)))
        self.assertEqual(str(result), 'EXTERNAL-POLICY-CHANGE-RELEASED')
        backend = release_backend(writer=True)
        result, journal, writes, logs, abandon = self.release(backend)
        self.assertEqual(str(result), 'WRITER-UNRESOLVED');self.assertEqual(journal['phase'], 'HELD-ON-RESERVE');self.assertEqual(writes, [])
        backend.apply.assert_not_called();abandon.assert_not_called()

    def test_only_the_session_or_primary_order_and_a_held_journal(self):
        backend = release_backend()
        self.assertIs(self.release(backend, restore=('x', 'y'))[0], False)
        self.assertIs(self.release(backend, journal=dict(JOURNAL, phase='COMMITTED'))[0], False)
        backend.apply.assert_not_called()


class R1NoFollowAfterTheBound(unittest.TestCase):
    """T9 / design risk R1: after the bound closes the journal, boot_keeps_carry is False (journal ROLLED-BACK). The cleanup pass that
    closed it already wrote STOPPING, then STOPPED; the resumed Start STARTING: own_step never follows GL onto the reserve between
    sessions (OWN_BETWEEN), and _gl_first needs GL's path on that tunnel proven. Lua twin: test_a1250_cleanup_bound.lua 'T9'."""
    make = oc.OwnStepTests.make;names = oc.OwnStepTests.names;installs = oc.OwnStepTests.installs;step = oc.OwnStepTests.step
    logs = oc.OwnStepTests.logs;session = oc.SessionBoundTests.session;state = oc.SessionRunningTests.state
    resets = oc.RebuildPendingTests.resets;gl = oc.RebuildPendingTests.gl;keep = oc.BootKeepPrimaryTests.keep

    def test_t9_no_follow_onto_the_reserve_after_the_journal_closed(self):
        self.make();self.assertEqual(self.step(), 'OWN-ON');self.assertEqual(self.marker['carrier'], 'A')
        self.session(True);self.keep(False);self.gl('t2')       # GL's graph (session order) routes by the reserve, proven
        self.state('STOPPING')
        for clock in (170.0, 175.0, 181.0):
            self.clock[0] = clock;self.assertEqual(self.step(), 'OWN-SESSION-WAIT', clock)
        self.session_phase[0] = 'STOPPED'
        for clock in (186.0, 200.0):
            self.clock[0] = clock;self.assertEqual(self.step(), 'OWN-SESSION-WAIT', clock)
        self.session_phase[0] = 'STARTING';self.clock[0] = 220.0;self.assertEqual(self.step(), 'OWN-SESSION-WAIT')
        self.assertEqual(self.marker['carrier'], 'A');self.assertEqual(self.resets(), []);self.assertNotIn('remove', self.names())
        self.assertEqual(self.installs(), ['wgclient1'])


def carry_rows(rows):
    def read_json(path, default=None):
        name = Path(str(path)).name
        return rows.get(name, default)
    return read_json


class CarryRollbackDone(unittest.TestCase):
    def done(self, journal, row, boot='b1'):
        import agent
        with patch.object(agent, 'read_json', carry_rows({pair_auto.CARRY_ROLLBACK_FILE: row})), patch.object(pair_auto, 'carry_boot_id', return_value=boot):
            return pair_auto.carry_rollback_done(journal)

    def test_only_this_boots_rolled_back_tx(self):
        row = {'boot_id': 'b1', 'tx': 't1'}
        self.assertTrue(self.done({'phase': 'ROLLED-BACK', 'tx': 't1'}, row))
        self.assertFalse(self.done({'phase': 'ROLLED-BACK', 'tx': 't2'}, row), 'another tx')
        self.assertFalse(self.done({'phase': 'ROLLED-BACK', 'tx': 't1'}, row, boot='b2'), 'another boot')
        self.assertFalse(self.done({'phase': 'COMMITTED', 'tx': 't1'}, row), 'not closed')
        self.assertFalse(self.done({'phase': 'RESTORING', 'tx': 't1'}, row), 'a rollback phase is carry_rollback_live')
        self.assertFalse(self.done({'phase': 'ROLLED-BACK', 'tx': ''}, row))
        self.assertFalse(self.done({'phase': 'ROLLED-BACK', 'tx': 't1'}, None), 'no mark')
        self.assertFalse(self.done(None, row))

    def test_rollback_carry_table_accepts_the_rule_after_the_boot_rollback(self):
        marker = {'own': True, 'own_table': '5100', 'carrier': 'A', 'dev': 'wgclient1'}
        journal = {'phase': 'ROLLED-BACK', 'tx': 't1'}
        for done, live, expected in ((True, False, '5100'), (False, False, None), (False, True, '5100')):
            with patch.object(native, 'journal_read', return_value=journal), patch.object(pair_auto, 'carry_rollback_live', return_value=False), \
                    patch.object(pair_auto, 'carry_rollback_done', return_value=done), patch.object(pair_auto, 'carry_session_live', return_value=live), \
                    patch.object(pair_auto, 'carry_marker', return_value=marker):
                self.assertEqual(pair_own.rollback_carry_table(), expected, (done, live))
        with patch.object(native, 'journal_read', return_value=journal), patch.object(pair_auto, 'carry_rollback_live', return_value=False), \
                patch.object(pair_auto, 'carry_rollback_done', return_value=True), patch.object(pair_auto, 'carry_session_live', return_value=False), \
                patch.object(pair_auto, 'carry_marker', return_value=dict(marker, own=False)):
            self.assertIsNone(pair_own.rollback_carry_table(), 'no active own carry')


class ClosedJournalCleanupKernel(unittest.TestCase):
    """-49 nt10-plugp23755: the closed journal's restore of the session order refused KERNEL-POLICY-UNVERIFIED: the site is logged once,
    the bounded rebuild is asked, the refusal is raised as before (the next pass retries)."""

    def run_closed(self, error):
        state = dict(STATE, phase='STOPPING', order=['a', 'b'])
        journal = dict(JOURNAL, phase='ROLLED-BACK', reason='SUPERVISOR-RECOVERY', restored_order=['b', 'a'])
        context = {'primary_order': ['a', 'b'], 'session_order': ['a', 'b']}
        backend = Mock();backend.order.return_value = (['b', 'a'], H);backend.recovery_ready.return_value = True
        backend.policy.return_value = {'settings': {}};backend.attest_policy.return_value = {'verified': False, 'site': 'rules-source-prior:5000'}
        calls = []
        with ExitStack() as stack:
            for item in (
                    patch.object(native, 'journal_read', return_value=journal), patch('pair_policy.metadata', return_value=context),
                    patch('pair_policy.state_order_matches', return_value=True), patch('pair_policy.role', return_value='source'),
                    patch('pair_interfaces.state', return_value=[]), patch.object(pair_auto, 'held_unchanged', return_value=None),
                    patch.object(pair_auto, 'reserve_waits', return_value=False), patch.object(pair_auto, 'outside_recheck', return_value=False),
                    patch.object(pair_auto, 'read_state', return_value=state), patch.object(pair_auto, 'save'), patch.object(pair_auto, 'ensure_devices'),
                    patch.object(native, 'rollback', side_effect=error), patch.object(pair_auto, '_log', side_effect=calls.append),
                    patch.object(pair_auto, 'skeleton_rebuild', side_effect=lambda b, why: calls.append(('rebuild', why)) or False),
                    patch('auto_control.control_lock')):
                stack.enter_context(item)
            pair_auto._kernel_site[0] = None
            with self.assertRaises(native.Refused) as raised:
                pair_auto.cleanup(backend, dict(state), keep=True, restart=True)
        pair_auto._kernel_site[0] = None
        return str(raised.exception), calls

    def test_kpu_asks_the_bounded_rebuild_and_names_the_site(self):
        code, calls = self.run_closed(native.Refused('KERNEL-POLICY-UNVERIFIED'))
        self.assertEqual(code, 'KERNEL-POLICY-UNVERIFIED')
        self.assertEqual(calls, ['PAIR-KERNEL-UNVERIFIED: site rules-source-prior:5000 (not repairable)', ('rebuild', 'cleanup')])

    def test_other_refusals_unchanged(self):
        code, calls = self.run_closed(native.Refused('POLICY-IDENTITY-CHANGED'))
        self.assertEqual(code, 'POLICY-IDENTITY-CHANGED');self.assertEqual(calls, [])


if __name__ == '__main__':
    unittest.main()
