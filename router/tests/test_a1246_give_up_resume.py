"""a12-46 (Nano review of -45, X7 confirmed): the -45 boot resume branch that should end ROLLBACK-GIVEN-UP was dead code.

give_up wrote the stop latch (stamped no lower than the owner's resume marker) before it first published ROLLBACK-GIVEN-UP, so
boot_resume.wanted() was false whenever given_up() was true: after a power cut with the owner's Auto on and an interrupted journal
the resume never pressed Start and the LAN stayed under the VPN-only guard without internet until the owner pressed Start or Stop.
Here the exact sequence runs on real files: owner Start -> power cut -> boot -> give_up -> boot resume -> Start ends the give-up;
and the owner's real Stop always wins. Lua twin: lua/test_boot_resume.lua, lua/test_control_request.lua (a1246).
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'files/usr/lib/homensai-vpn'))
import agent
import auto_control
import boot_resume as br
import native_switch as native
import pair_auto

TRIAL = 't' * 32


class Backend:
    def __init__(self): self.calls = []
    def devices(self): return ['wgclient1']
    def guard(self, devices=None): self.calls.append(('guard', devices))
    def unguard(self): self.calls.append(('unguard',))
    def policy(self): return {'settings': {'native_trial': TRIAL}}


def interrupted_journal():
    return {'phase': 'RESTORING', 'before': ['global', 'a', 'b'], 'after': ['global', 'b', 'a'], 'hash': 'h' * 64,
            'rollback_failures': 2, 'source': 'wireguard:a', 'target': 'openvpn:b', 'trial_nonce': 'n' * 32,
            'give_up_retries': len(native.GIVE_UP_RETRY_WAITS)}


class GiveUpResume(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        self.runtime = Path(temp.name) / 'run'; self.persist = Path(temp.name) / 'etc'
        self.runtime.mkdir(); self.persist.mkdir()
        for module in (agent, auto_control, native):
            for name, value in (('RUNTIME', self.runtime), ('PERSIST', self.persist)):
                if hasattr(module, name):
                    p = patch.object(module, name, value); p.start(); self.addCleanup(p.stop)
        for name, value in (('STATE', self.runtime / 'native-status.json'), ('OWNER_RECOVERY', self.runtime / 'owner-recovery.json')):
            p = patch.object(native, name, value); p.start(); self.addCleanup(p.stop)
        self.lines = []
        for p in (patch.object(native, 'safe_log', side_effect=self.lines.append),
                  patch.object(native, 'clear_native_options', return_value=True),
                  patch.object(native, 'maintenance_live', return_value=False),
                  patch.object(native, 'publish', side_effect=lambda v: agent.atomic_json(self.runtime / 'native-status.json', v))):
            p.start(); self.addCleanup(p.stop)

    def latch(self): return agent.read_json(self.persist / 'native-stop.json')
    def marker(self): return agent.read_json(self.persist / br.MARKER)

    def boot_give_up(self):
        """The boot recovery gives up on the interrupted journal (budget spent): alarm, VPN-only guard, give_up's own latch."""
        with patch.object(native, 'STOP', True):
            self.assertEqual(native.give_up(Backend(), interrupted_journal(), 'ROLLBACK-GIVEN-UP'), 'STOPPED')
        self.assertTrue(auto_control.given_up(self.runtime))

    def owner_stop(self):
        with patch.object(agent, 'command', return_value=json.dumps({'settings': {'native_trial': TRIAL}})):
            return auto_control.stop(self.runtime, self.persist, request_source='manual')

    def resume(self, reply):
        """The boot resume (boot thread window) with a recorded Start."""
        calls = []
        def start(**kw): calls.append(kw); return reply(len(calls))
        clock = [0.0]
        def sleep(s): clock[0] += s
        with patch.object(auto_control, 'start', side_effect=start), \
                patch.object(auto_control, 'current_revision', return_value='a' * 32), \
                patch.object(pair_auto, 'intent', return_value={'mode': 'off'}):
            got = br._resume(self.runtime, self.persist, sleep, lambda: clock[0], 60, 'boot')
        return got[0], calls

    def test_power_cut_give_up_then_boot_resume_start_clears_it(self):
        br.remember(self.persist, now=1000.0)  # the owner's Start before the cut
        self.boot_give_up()
        latch = self.latch()
        self.assertEqual(latch['origin'], br.GIVE_UP_ORIGIN, 'give_up marks its own latch')
        self.assertGreaterEqual(latch['requested'], self.marker()['time'])
        self.assertEqual(br.wanted(self.persist), (False, 'AUTO-RESUME-STOPPED'), 'the -45 decision: the resume was skipped')
        self.assertEqual(br.resume_wanted(self.persist, self.runtime), (True, None))
        # the boot resume now presses Start (a final refusal ends this short run after exactly one press)
        state, calls = self.resume(lambda n: {'accepted': False, 'blockers': ['JOURNAL-INTEGRITY-FAILED']})
        self.assertEqual((state, len(calls)), ('FAILED', 1))
        self.assertEqual(calls[0]['request_source'], 'programmatic')
        # ... and that programmatic Start is the owner's recovery: request left, the give-up loop closes the journal, intent renewed
        backend = MagicMock(); backend.policy.return_value = {'settings': {'native_trial': TRIAL, 'native_until': '0'}}
        seen = []
        def loop_closes_journal(*a, **k):
            seen.append(agent.read_json(self.runtime / 'owner-recovery.json')['source'])
            agent.atomic_json(self.runtime / 'native-status.json', {'state': 'STOPPED', 'reason': 'OWNER-RECOVERY'})  # owner_release
            return True
        with patch.object(native, 'Linux', return_value=backend), \
                patch.object(native, 'journal_read', return_value=interrupted_journal()), \
                patch.object(auto_control, 'maintenance_blocker', return_value=None), \
                patch.object(auto_control, 'integrity_blocker', return_value=None), \
                patch.object(auto_control, 'service_auto_blocker', return_value=None), \
                patch('speed_pause.public', return_value={}), \
                patch.object(auto_control, 'wait_journal_closed', side_effect=loop_closes_journal), \
                patch('preparation_control.auto_blocker', return_value='TEST-HALT'):
            reply = auto_control.start(auto_control.current_revision(), request_source='programmatic')
        self.assertEqual(seen, ['start'], 'the give-up loop got the owner recovery request')
        self.assertEqual(reply['blockers'], ['TEST-HALT'], 'Start went on with its normal checks after the journal closed')
        self.assertGreater(self.marker()['time'], latch['requested'], 'the owner intent is renewed after give_up\'s latch')
        self.assertEqual(br.wanted(self.persist), (True, None), 'the new session and the next power cut keep the owner\'s Auto')

    def test_the_owners_real_stop_still_wins(self):
        br.remember(self.persist, now=1000.0)
        self.boot_give_up()
        reply = self.owner_stop()
        self.assertTrue(reply.get('owner_recovery'))
        self.assertNotIn('already_requested', reply, 'give_up\'s latch never answers the owner\'s Stop')
        latch = self.latch()
        self.assertNotIn('origin', latch); self.assertTrue(latch['all_trials'])
        self.assertEqual(br.resume_wanted(self.persist, self.runtime), (False, 'AUTO-RESUME-STOPPED'))
        self.assertFalse(br.keep_after_give_up(self.persist), 'the intent is never renewed against the owner\'s Stop')
        state, calls = self.resume(lambda n: {'accepted': True, 'queued': True})
        self.assertEqual((state, calls), ('SKIPPED', []), 'no Start after the owner\'s Stop')
        # a later give-up never turns the owner's Stop into give_up's own latch
        self.boot_give_up()
        self.assertNotIn('origin', self.latch())
        self.assertEqual(br.resume_wanted(self.persist, self.runtime), (False, 'AUTO-RESUME-STOPPED'))

    def test_a1268_a_give_up_ended_by_the_live_rescue_brings_auto_back(self):
        """a12-68 (OVPN-FAST-FIX F4; MT3000 22.11 01:32: the rescue closed the journal at +268 s and Auto stayed STOPPED until the
        owner pressed Start): the give-up ended by itself records the latch it ended; the resume presses Start although the status is
        STOPPED; the owner's Stop afterwards still wins. Lua twin: lua/test_boot_resume.lua (a1268)."""
        br.remember(self.persist, now=1000.0)
        with patch.object(native, 'journal_read', return_value=interrupted_journal()), \
                patch.object(native, 'live_rescue', side_effect=lambda b, v: agent.atomic_json(
                    self.runtime / 'native-status.json', {'state': 'STOPPED', 'reason': native.LIVE_RESCUE_CODE}) or True):
            self.assertEqual(native.give_up(Backend(), interrupted_journal(), 'ROLLBACK-GIVEN-UP'), 'RECOVERED')
        latch = self.latch()
        self.assertEqual(agent.read_json(self.persist / br.RECOVERED)['latch'], latch['requested'])
        self.assertTrue(any(line.startswith(native.AUTO_RESUME_CODE + ':') for line in self.lines), self.lines)
        self.assertEqual(br.resume_wanted(self.persist, self.runtime), (True, None), 'no permanent STOPPED after a self-ended give-up')
        state, calls = self.resume(lambda n: {'accepted': False, 'blockers': ['JOURNAL-INTEGRITY-FAILED']})  # a final refusal: one press
        self.assertEqual((state, len(calls)), ('FAILED', 1)); self.assertEqual(calls[0]['request_source'], 'programmatic')
        self.owner_stop()
        self.assertEqual(br.resume_wanted(self.persist, self.runtime), (False, 'AUTO-RESUME-STOPPED'), 'the owner\'s Stop wins')

    def test_owner_stop_before_the_give_up_wins(self):
        br.remember(self.persist, now=1000.0)
        self.owner_stop()
        self.boot_give_up()
        self.assertNotIn('origin', self.latch())
        self.assertFalse(br.give_up_resume(self.persist, self.runtime))
        self.assertEqual(self.resume(lambda n: {'accepted': True})[1], [])

    def test_give_up_latch_counts_again_once_the_alarm_ended_or_without_a_marker(self):
        br.remember(self.persist, now=1000.0)
        self.boot_give_up()
        agent.atomic_json(self.runtime / 'native-status.json', {'state': 'STOPPED', 'reason': 'SUPERVISOR-RECOVERY'})
        self.assertEqual(br.resume_wanted(self.persist, self.runtime), (False, 'AUTO-RESUME-STOPPED'), 'a retry ended it: Auto stays off')
        self.boot_give_up(); (self.persist / br.MARKER).unlink()
        self.assertEqual(br.resume_wanted(self.persist, self.runtime), (False, 'AUTO-RESUME-NOT-REQUESTED'))

    def test_alarm_is_published_before_give_ups_latch(self):
        order = []
        real = native.stop_latch
        def latch(*a, **k):
            order.append(('latch', auto_control.given_up(self.runtime))); return real(*a, **k)
        br.remember(self.persist, now=1000.0)
        with patch.object(native, 'stop_latch', side_effect=latch):self.boot_give_up()
        self.assertEqual(order, [('latch', True)])


class UnreadableJournalRelease(unittest.TestCase):
    """X10 (Nano review of -45, confirmed): a failed unguard published STOPPED 'release unconfirmed' and no owner request was ever
    taken again: the guard stayed until a power cycle. Now ROLLBACK-GIVEN-UP stays and the next owner request tries again."""
    def test_a_failed_release_keeps_the_alarm_and_the_next_owner_request_retries(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        runtime = Path(temp.name)
        published = []; lines = []
        class Flaky(Backend):
            def unguard(self):
                self.calls.append(('unguard',))
                if self.calls.count(('unguard',)) == 1: raise OSError('nft busy')
        backend = Flaky(); ticks = [0]
        def wait(seconds, done=None):
            ticks[0] += 1
            if ticks[0] in (2, 5):(runtime / 'owner-recovery.json').write_text(json.dumps({'source': 'stop', 'time': __import__('time').time()}))
            if ticks[0] > 8: native.STOP = True
        with patch.object(native, 'OWNER_RECOVERY', runtime / 'owner-recovery.json'), \
                patch.object(native, 'journal_read', side_effect=native.Refused('JOURNAL-INTEGRITY-FAILED')), \
                patch.object(native, 'publish', side_effect=published.append), patch.object(native, 'stop_latch'), \
                patch.object(native, 'clear_native_options', return_value=True), patch.object(native, 'safe_log', side_effect=lines.append), \
                patch.object(native, 'stop_wait', side_effect=wait), patch.object(native, 'STOP', False):
            self.assertEqual(native.give_up(backend, interrupted_journal(), 'ROLLBACK-GIVEN-UP'), 'STOPPED')
        self.assertEqual(backend.calls.count(('unguard',)), 2, 'the second owner request retried the release')
        failed_at = next(i for i, line in enumerate(lines) if 'could not be released' in line)
        self.assertGreater(failed_at, -1)
        states = [row['state'] for row in published]
        first_stopped = states.index('STOPPED')
        self.assertTrue(all(s == 'BLOCKED' for s in states[:first_stopped]))
        self.assertEqual(published[-1]['guard'], 'released')


if __name__ == '__main__':
    unittest.main()
