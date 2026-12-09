# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Fault matrix item 155 (08.11.2026, private/fault-matrix-20261108): findings on a full / read-only flash and a wall clock
stepped back, replayed on the real supervisors of BOTH runtimes (tests/trace_driver.py, tests/lua/trace_driver.lua: events
flash_full / flash_ro / flash_ok / wall_back) with the shared cases tests/fault_findings_f155_cases.json. Lua twin of the
unit cases: tests/lua/test_flash_unwritable.lua.

F-155-4: after a failed flash write and a power cut the session record stayed RUNNING without the nft guard; recovery,
every pass and the owner's Stop could not end it, the Lua supervisor restarted every pass. Now an ending record is kept in
RAM (pair_auto.save / pair.save, code PAIR-STATE-FLASH-UNWRITABLE), a Stop whose latch cannot be written removes the resume
marker, the RAM record goes back to flash once it is writable. F-155-1 (Lua part): durable write errors are a refusal with
that code, never a supervisor death. F-155-3: readopt ledger entries from the future count as made now. F-155-5 (09.11.2026): an owner Start after a Stop with the
wall clock stepped back is stamped just after the stop latch (boot_resume.start_time), and a HELD session's Start is not
refused STOP-SUPERSEDED-START by a latch stamp ahead of the clock. F-155-5 remaining places (09.11.2026): the legacy Start
request (auto_control.effective_intent/request_horizon, every stop latch writer floored at it) and pair_auto.owner_stopped
against a programmatic session's own start (decided by the control revision) - shared cases legacy_intent, stop_floor,
owner_stopped (Lua twins: tests/lua/test_flash_unwritable.lua, tests/lua/test_control_request.lua).
"""
import errno
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'files/usr/lib/homensai-vpn'))
sys.path.insert(0, str(HERE))
import agent  # noqa: E402
import native_switch as native  # noqa: E402
import pair_auto as pair  # noqa: E402
import trace_driver  # noqa: E402
from test_trace_fixes import run_both  # noqa: E402

CASES = json.loads((HERE / 'fault_findings_f155_cases.json').read_text(encoding='utf-8'))
NONTERMINAL = ('STARTING', 'RUNNING', 'STOPPING')


class Scenarios(unittest.TestCase):
    def check(self, case, runtime, steps):
        label = '%s [%s]' % (case['name'], runtime)
        power = next((i for i, row in enumerate(steps) if row['event'] == 'power'), None)
        recover = next((i for i, row in enumerate(steps) if row['event'] == 'recover' and (power is None or i > power)), None)
        if case.get('safe_after_power'):
            self.assertIsNotNone(recover, label)
            for row in steps[recover:]:
                if row['event'] == 'power':
                    continue      # the power cut itself: RAM and nft lost, the recovery follows
                obs = row['obs']
                self.assertFalse(obs['sess'] in NONTERMINAL and obs['guard'] == 'none',
                                 '%s: %s/%s left %s without the guard' % (label, row['event'], row['end'], obs['sess']))
        if case.get('no_down_after_recover'):
            start = recover if recover is not None else 0
            downs = [row for row in steps[start:] if row['end'] == 'DOWN' and row['event'] not in ('power', 'crash')]
            self.assertEqual(downs, [], label + ': the supervisor died on a failed flash write')
        if 'stop_reply' in case:
            self.assertIn([row for row in steps if row['event'] == 'stop'][-1].get('reply'), case['stop_reply'], label)
        if case.get('never_held_after_start'):
            at = max(i for i, row in enumerate(steps) if row['event'] == 'start')
            self.assertNotIn('HELD', [row['obs']['sess'] for row in steps[at:]], label)
        if 'start_reply' in case:
            self.assertIn([row for row in steps if row['event'] == 'start'][-1].get('reply'), case['start_reply'], label)
        if case.get('readopt_kept'):
            at = [i for i, row in enumerate(steps) if row['event'] == 'wall_back'][0]
            self.assertGreaterEqual(steps[at]['obs']['readopt'], steps[at - 1]['obs']['readopt'], label)
            self.assertGreaterEqual(min(row['obs']['readopt'] for row in steps[at:]), steps[at - 1]['obs']['readopt'], label)
        if case.get('last_recover_no_stopping'):
            last = [row for row in steps if row['event'] == 'recover'][-1]
            self.assertNotIn('STOPPING', [snap['sess'] for snap in last.get('writes') or []], label)
            self.assertEqual(last['obs']['sess'], 'STOPPED', label)
        for key, value in case.get('final', {}).items():
            self.assertEqual(steps[-1]['obs'][key], value, '%s: final %s' % (label, key))

    def test_shared_scenarios_on_both_supervisors(self):
        for case in CASES['scenarios']:
            with self.subTest(case=case['name']):
                out = run_both(case['events'])
                for runtime, steps in out.items():
                    self.check(case, runtime, steps)
                if 'lua' in out:
                    for key in ('sess', 'guard', 'intent', 'marker', 'readopt'):
                        self.assertEqual(out['python'][-1]['obs'][key], out['lua'][-1]['obs'][key], '%s: parity %s' % (case['name'], key))
                    self.check_driver_gaps(case, out['python'], out['lua'])

    def check_driver_gaps(self, case, py, lua):
        """Driver gaps F/G (triage 09.11.2026): row-by-row parity of the two drivers."""
        if not case.get('parity_rows') and not case.get('same_clock'):
            return
        self.assertEqual([row['event'] for row in py], [row['event'] for row in lua], case['name'])
        for index, (a, b) in enumerate(zip(py, lua)):
            for key in case.get('parity_rows', []):
                self.assertEqual(a['obs'][key], b['obs'][key], '%s: row %d %s parity %s' % (case['name'], index, a['event'], key))
            if case.get('same_clock'):
                self.assertAlmostEqual(a['t'] - py[0]['t'], b['t'] - lua[0]['t'], places=3,
                                       msg='%s: row %d %s clock' % (case['name'], index, a['event']))


class RamRecord(unittest.TestCase):
    """The flash and RAM files themselves (Python driver)."""
    def run_driver(self, events):
        driver = trace_driver.Driver()
        driver.setUp()
        self.addCleanup(driver.doCleanups)
        self.addCleanup(lambda: (pair.handover_log_reset(), pair.outside_guard_reset(), pair._skip_logged.clear(),
                                 pair.LATE_ABORTS.clear(), setattr(native, 'STOP', False)))
        driver.run_scenario(events.split())
        return driver

    def flash_phase(self, driver):
        return json.loads((driver.dir / 'pair-auto-state.json').read_text())['data']['phase']

    def test_the_stopped_record_waits_in_ram_and_goes_back_to_flash(self):
        driver = self.run_driver('tick start tick tick flash_full tick power tick tick')
        self.assertEqual(self.flash_phase(driver), 'RUNNING', 'the flash could not be written')
        ram = json.loads((driver.ram / pair.RAM_STATE).read_text())['data']
        self.assertEqual((ram['phase'], ram['storage_error']), ('STOPPED', pair.STORAGE_CODE))
        self.assertEqual(pair.read_state()['phase'], 'STOPPED')
        status = pair.stopped_status(pair.read_state(), True)
        self.assertEqual((status['reason'], status['blockers']), (pair.STORAGE_CODE, [pair.STORAGE_CODE]))
        driver.run_scenario(['flash_ok', 'tick'])   # a supervisor restart, then one pass with a writable flash
        self.assertEqual(self.flash_phase(driver), 'STOPPED', 'written back once the flash takes writes again')
        self.assertFalse((driver.ram / pair.RAM_STATE).exists())
        self.assertNotIn('storage_error', json.loads((driver.dir / 'pair-auto-state.json').read_text())['data'])

    def test_a_running_record_is_never_ram_only(self):
        driver = self.run_driver('tick start tick tick')
        state = pair.read_state()
        driver.flash = errno.ENOSPC
        with self.assertRaises(OSError):
            pair.save(dict(state, phase='RUNNING'))
        self.assertFalse((driver.ram / pair.RAM_STATE).exists())

    def test_a_start_on_a_full_flash_is_refused_with_the_code(self):
        self.run_driver('tick flash_full start tick tick')
        self.assertEqual(pair.intent().get('failure_code'), pair.STORAGE_CODE)
        self.assertEqual(pair.read_state(), {})

    def test_a_ram_copy_of_another_session_is_ignored(self):
        driver = self.run_driver('tick start tick tick')
        state = pair.read_state()
        other = dict(state, id='f' * 32, phase='STOPPED', storage_error=pair.STORAGE_CODE)
        agent.atomic_json(driver.ram / pair.RAM_STATE, {'data': other, 'sha256': agent.checksum(other)})
        self.assertEqual(pair.read_state()['phase'], 'RUNNING')


class StorageCodes(unittest.TestCase):
    def test_a_full_or_read_only_flash_is_named(self):
        for number in (errno.ENOSPC, errno.EROFS, errno.EIO):
            self.assertTrue(pair.storage_error(OSError(number, 'x')))
        self.assertFalse(pair.storage_error(OSError(errno.ENOENT, 'x')))
        self.assertFalse(pair.storage_error(ValueError('PAIR-SYSTEM-001')))
        published = []
        with patch.object(pair, 'read_state', return_value={}), patch.object(native, 'publish', side_effect=published.append):
            pair.publish_failure(OSError(errno.EROFS, 'Read-only file system'))
        self.assertEqual(published[-1]['blockers'], [pair.STORAGE_CODE])


class Readopt(unittest.TestCase):
    def test_shared_ledger_cases(self):
        now = 1794000000.0
        work = Path(tempfile.mkdtemp(prefix='f155-readopt-'))
        self.addCleanup(shutil.rmtree, work, True)
        for case in CASES['readopt']:
            with self.subTest(case=case['name']):
                events = [now + x if isinstance(x, (int, float)) else x for x in case['offsets']]
                (work / 'pair-readopt.json').write_text(json.dumps({'events': events}))
                with patch.object(agent, 'RUNTIME', work):
                    kept, allowed = pair.readopt_allowed(now)
                self.assertEqual(len(kept), case['count'])
                self.assertEqual([x - now for x in kept], case['clamped'])
                self.assertEqual(allowed, case['allowed'])


class StartMarker(unittest.TestCase):
    """F-155-5: the owner's Start is stamped newer than a stop latch that stands ahead of a stepped-back wall clock."""
    def test_shared_start_marker_cases(self):
        import boot_resume
        now = 1794000000.0
        for case in CASES['start_marker']:
            with self.subTest(case=case['name']):
                work = Path(tempfile.mkdtemp(prefix='f155-marker-'))
                self.addCleanup(shutil.rmtree, work, True)
                latch = case['latch']
                if latch is not None:
                    stamp = now + latch if isinstance(latch, (int, float)) else latch
                    (work / 'native-stop.json').write_text(json.dumps({'requested': stamp, 'trial': None, 'all_trials': True}))
                self.assertAlmostEqual(boot_resume.start_time(work, now) - now, case['time'], places=5)
                boot_resume.remember(work, now)
                self.assertAlmostEqual(json.loads((work / boot_resume.MARKER).read_text())['time'] - now, case['time'], places=5)
                self.assertEqual(boot_resume.wanted(work)[0], case['wanted'])



NOW = 1794000000.0


def offset(value):
    return None if value is None else NOW + value


class LegacyIntent(unittest.TestCase):
    """F-155-5: a legacy Start request stamped just after a stop latch that stands ahead of a stepped-back wall clock."""
    def test_shared_legacy_intent_cases(self):
        import auto_control as control
        settings = {'native_trial': 'nonce', 'native_until': str(NOW + 3600)}
        for case in CASES['legacy_intent']:
            with self.subTest(case=case['name']):
                stopped = {}
                if case['latch'] is not None:
                    stopped = {'requested': offset(case['latch'])}
                    stopped.update({'all_trials': True, 'trial': None} if case['all_trials'] else {'trial': 'nonce'})
                request = {'mode': 'on', 'trial': 'nonce', 'until': NOW + 3600, 'time': offset(case['time'])}
                self.assertEqual(list(control.effective_intent(settings, stopped, request, NOW)), case['intent'])


class StopFloor(unittest.TestCase):
    """F-155-5: every stop latch writer reaches a legacy Start request stamped ahead of the clock."""
    def setUp(self):
        self.work = Path(tempfile.mkdtemp(prefix='f155-floor-'))
        self.addCleanup(shutil.rmtree, self.work, True)

    def prepare(self, case):
        for name in ('native-stop.json', 'auto-control.json', 'auto-control-revision.json'):
            (self.work / name).unlink(missing_ok=True)
        agent.atomic_json(self.work / 'native-stop.json', {'requested': offset(case['previous']), 'trial': 'nonce'})
        if case['request'] is not None:
            agent.atomic_json(self.work / 'auto-control.json', {'mode': 'on', 'trial': 'nonce', 'until': NOW + 3600,
                                                              'time': offset(case['request'])})

    def latch(self):
        return json.loads((self.work / 'native-stop.json').read_text())['requested'] - NOW

    def test_owner_stop(self):
        import auto_control as control
        settings = json.dumps({'settings': {'native_trial': 'nonce'}}).encode()
        for case in CASES['stop_floor']:
            with self.subTest(case=case['name']):
                self.prepare(case)
                with patch.object(agent, 'command', return_value=settings), patch('time.time', return_value=NOW):
                    reply = control.stop(runtime=self.work, persist=self.work, request_source='manual')
                self.assertTrue(reply.get('queued'), reply)
                self.assertAlmostEqual(self.latch(), case['latch'], places=5)

    def test_give_up_latch(self):
        for case in CASES['stop_floor']:
            with self.subTest(case=case['name']):
                self.prepare(case)
                with patch.object(native, 'RUNTIME', self.work), patch.object(native, 'PERSIST', self.work), \
                        patch('time.time', return_value=NOW):
                    native.stop_latch('nonce')
                self.assertAlmostEqual(self.latch(), case['latch'], places=5)


class OwnerStopped(unittest.TestCase):
    """F-155-5: a stop latch ahead of the clock against the session's own start is decided by the control revision."""
    def test_shared_owner_stopped_cases(self):
        import boot_resume
        revision = 'a' * 32
        for case in CASES['owner_stopped']:
            with self.subTest(case=case['name']):
                work = Path(tempfile.mkdtemp(prefix='f155-owner-'))
                self.addCleanup(shutil.rmtree, work, True)
                latch = {'requested': offset(case['latch']), 'trial': None, 'all_trials': True}
                if case['failed']:
                    latch['control_revision_failed'] = True
                agent.atomic_json(work / 'native-stop.json', latch)
                if case['marker'] is not None:
                    agent.atomic_json(work / boot_resume.MARKER, {'enabled': True, 'time': offset(case['marker']), 'request_source': 'manual'})
                if case['revision'] != 'none':
                    agent.atomic_json(work / 'auto-control-revision.json', {'revision': revision if case['revision'] == 'same' else 'b' * 32})
                state = {'started': offset(case['started']), 'revision': revision}
                with patch.object(agent, 'PERSIST', work), patch.object(agent, 'RUNTIME', work), patch('time.time', return_value=NOW):
                    self.assertEqual(pair.owner_stopped(state), case['stopped'])


if __name__ == '__main__':
    unittest.main()
