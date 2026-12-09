"""C (a12-16): the fastest operator switch with automatic switching on - the LAN blackout of a pair failover is shorter
while every check stays. Python line; Lua counterpart: tests/lua/test_auto_transaction.lua (the C-1..C-3 tests).

  C-1  the VPN-only guard follows the attested kernel policy of the destination; the exit trace (DNS, two HTTPS, the TLS
       exit lookup through the tunnel) no longer runs while the whole LAN is blocked;
  C-2  the verify wait polls a busy vendor worker every VERIFY_POLL s instead of 2 s (same budget, same checks);
  C-3  one journal write when a write kind is first recorded, not one per UCI command (the same journal again).

The real attempt() runs (its apply child in this process) on the forward-resume fixture router."""
import os
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch, MagicMock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'files/usr/lib/homensai-vpn'))
sys.path.insert(0,str(Path(__file__).resolve().parent))
import native_switch as native
from test_forward_resume import Crash

EVIDENCE={'source_streak_met':True,'reserve_streak_met':True,'required_failures':3,'required_successes':2}


class Switch(Crash):
    """The forward-resume fixture without the kill: crash() runs one whole automatic pair failover."""
    POINT=None

    def prepare(self):
        """Per-test hooks, installed before the attempt runs."""

    def crash(self,point,manual=False):
        self.traced=[];self.slept=[];self.error=None
        trace=native.trace
        def traced(profile):
            self.traced.append((profile['id'],self.b.guarded,self.b.kernel[:]))
            return trace(profile)
        children=[]
        def wait(timeout=None):
            if not children:  # the forward apply child; a rollback's own spawn finds nothing more to run
                children.append(1);native.child(native.journal_read()['tx'])
            return 0
        process=MagicMock(pid=os.getpid(),returncode=0);process.wait.side_effect=wait;process.poll.return_value=0
        self.prepare()
        with patch.object(native.subprocess,'Popen',return_value=process),patch.object(native,'trace',side_effect=traced), \
             patch.object(native.time,'sleep',side_effect=self.sleep):
            try:native.attempt(self.b,self.b.selection,time.time()+180,False,probe_evidence=dict(EVIDENCE),
                               control_revision=self.revision,pair_session_order=self.before)
            except native.Refused as caught:self.error=str(caught)

    def sleep(self,seconds):self.slept.append(seconds)


class GuardBeforeTrace(Switch):
    def test_the_exit_trace_runs_with_the_vpn_only_guard_on_the_attested_destination(self):
        self.assertIsNone(self.error)
        self.assertEqual(native.journal_read()['phase'],'COMMITTED')
        target=self.b.selection['target']['id']
        first=self.traced[0]
        self.assertEqual(first[0],target)
        self.assertEqual(first[1],'vpn-only','the LAN blackout ended before the trace')
        self.assertEqual(first[2],self.b.current,'the kernel already carries the destination')
        guards=[c[1] for c in self.b.calls if c[0]=='guard']
        self.assertEqual([g is None for g in guards],[True,False],'one blackout guard, one VPN-only guard')


class TraceFailsAfterTheGuard(Switch):
    def crash(self,point,manual=False):
        def refuse(profile):raise native.Refused('TARGET-HTTPS-DNS-FAILED')
        with patch.object(native,'trace',side_effect=refuse):super().crash(point,manual)

    def test_a_failing_trace_still_rolls_back(self):
        self.assertEqual(self.error,'TARGET-HTTPS-DNS-FAILED')
        self.assertEqual([t[1] for t in self.traced],['vpn-only'])
        self.assertEqual(native.journal_read()['phase'],'ROLLED-BACK')
        self.assertEqual(self.b.current,self.before)
        self.assertNotEqual(self.b.guarded,'full','a finished rollback never leaves the whole LAN blocked')


class SelectionChangedBeforeTheGuard(Switch):
    def prepare(self):
        attest=self.b.attest_policy;seen=[0]
        def attest_policy(selection=None):
            proof=attest(selection)
            if self.b.kernel!=self.before:
                seen[0]+=1
                if seen[0]==2:self.b.blockers=['PROFILE-IDENTITY-CHANGED']  # after the post-apply attestation
            return proof
        self.b.attest_policy=attest_policy
        reorder=self.b.reorder
        def restoring(order,before_write=None,write_command=None):
            if native.journal_read().get('phase')=='RESTORING':self.b.blockers=[]
            return reorder(order,before_write,write_command)
        self.b.reorder=restoring

    def test_refused_before_the_trace_and_rolled_back(self):
        self.assertEqual(self.error,'PROFILE-IDENTITY-CHANGED')
        self.assertEqual(self.traced,[],'refused before the exit trace, before the LAN guard is lifted')
        self.assertEqual(native.journal_read()['phase'],'ROLLED-BACK')
        self.assertEqual(self.b.kernel,self.before)


class VerifyPoll(Switch):
    def prepare(self):
        diagnostic=self.b.diagnostic;self.busy=[None]
        apply=self.b.apply
        def busy_apply(write_command=None):
            apply(write_command)
            if self.busy[0] is None:self.busy[0]=3  # three busy answers of the verify diagnostic
        self.b.apply=busy_apply
        def busy_diagnostic():
            if self.busy[0]:
                self.busy[0]-=1;return ['VENDOR-WORKER-BUSY'],None
            return diagnostic()
        self.b.diagnostic=busy_diagnostic

    def test_the_busy_worker_is_polled_every_verify_poll_seconds(self):
        self.assertEqual((native.VERIFY_POLL,native.VERIFY_VENDOR_WAIT),(0.5,20))
        self.assertIsNone(self.error)
        self.assertEqual(native.journal_read()['phase'],'COMMITTED')
        self.assertEqual(self.slept[:3],[0.5,0.5,0.5])


class OneJournalWritePerKind(Switch):
    def prepare(self):
        reorder=self.b.reorder
        def many(order,before_write=None,write_command=None):
            if write_command and before_write is None:
                write_command(['uci','reorder','route_policy']);write_command(['uci','reorder','route_policy'])
            return reorder(order,before_write,write_command)  # and the commit
        self.b.reorder=many
        self.applying=[]
        write=native.journal_write
        def spy(value):
            if value.get('phase')=='APPLYING':self.applying.append((value.get('forward_policy_touched'),value.get('rtp_dispatched')))
            return write(value)
        self.spy=patch.object(native,'journal_write',side_effect=spy);self.spy.start()

    def test_the_flags_are_written_once_each(self):
        self.spy.stop()
        self.assertIsNone(self.error)
        self.assertEqual(native.journal_read()['phase'],'COMMITTED')
        self.assertEqual(self.applying,[(False,False),(True,False),(True,True)])


class Constants(unittest.TestCase):
    def test_lua_twin_has_the_same_poll(self):
        lua=(Path(native.__file__).parent/'lua/transaction.lua').read_text(encoding='utf-8')
        self.assertIn('M.VERIFY_POLL=%s '%native.VERIFY_POLL,lua)


if __name__=='__main__':
    unittest.main()
