# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-71 Nano review (private/fix-a1270/NANO-REVIEW-71b.ru.md, part 2, MEDIUM): since c307098d only the FIRST attestation of rollback() tolerated GL's busy
worker (attest_policy tolerate_busy, with the direct write plannable). live_rescue, hold_fallback and identity_close still called attest_policy() strictly,
so after a power cut with GL busy they refused again and again (ROLLBACK-GIVEN-UP until GL went quiet). Now they attest through the same restore_attest.
Safety as before: the kernel graph is read and compared the same way, every other diagnostic blocker still stops it, the VPN-only guard is untouched.
Python twin of tests/lua/test_a1271_nano2.lua; shared cases: boot_restore_cases.json (rescue_busy)."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'files/usr/lib/homensai-vpn'))
sys.path.insert(0,str(Path(__file__).resolve().parent))
import native_switch as native
from test_fast_operator_switch import Switch

CASES=json.loads((Path(__file__).resolve().parent/'boot_restore_cases.json').read_text(encoding='utf-8'))['rescue_busy']


class RescuePaths(Switch):
    """The forward fixture: one automatic failover (COMMITTED on the reserve); every case rebuilds the journal it needs."""
    def setUp_case(self):
        """Every case starts from the same committed failover: the journal, the backend orders, the attestation and the fingerprint are put back."""
        if not hasattr(self,'_base'):
            self._base=native.journal_read()
            self._orders=(list(self.b.current),list(self.b.kernel),dict(self.b.health_of))
            self._attest=self.b.attest_policy;self._fingerprint=self.b.fingerprint;self._apply=self.b.apply
        native.journal_write(dict(self._base))
        self.b.current,self.b.kernel,self.b.health_of=list(self._orders[0]),list(self._orders[1]),dict(self._orders[2])
        self.b.attest_policy=self._attest;self.b.fingerprint=self._fingerprint;self.b.apply=self._apply;self.b.fast_path=None

    def busy_gl(self,busy):
        real=self.b.attest_policy;self.kinds=[]
        def attest(selection=None,tolerate_busy=False):
            self.kinds.append('tolerant' if tolerate_busy else 'strict')
            if busy and selection is None and not tolerate_busy:
                return {'verified':False,'repairable_missing':False,'code':'KERNEL-POLICY-UNVERIFIED','site':'diag:VENDOR-WORKER-BUSY'}
            return real(selection)
        self.b.attest_policy=attest

    def interrupted_forward(self):
        self.assertIsNone(self.error)
        journal=native.journal_read()
        journal.update(phase='APPLYING',failure_code='COMMAND-FAILED',rollback_failures=2,rtp_dispatched=True);journal.pop('confirmed',None)
        native.journal_write(journal)
        self.b.current=list(self.before);self.b.kernel=list(self.before)
        return native.journal_read()

    def held(self):
        self.assertIsNone(self.error)
        journal=native.journal_read()
        journal.update(phase='HELD-ON-RESERVE',reason='SOURCE-NOT-VERIFIED',reserve_healthy=False)
        native.journal_write(journal)
        return native.journal_read()

    def run_case(self,case):
        self.setUp_case()
        self.busy_gl(case['busy'])
        apply=self._apply
        def applied(*a,**k):  # the direct write of the pair says so (backend.fast_path), as the live backend does
            result=apply(*a,**k);self.b.fast_path={'used':case['ready'] is True};return result
        self.b.apply=applied
        with patch.object(native,'direct_ready',return_value=case['ready']):
            if case['path']=='live_rescue':
                journal=self.interrupted_forward()
                self.b.health_of[journal['source']]=False
                result=native.live_rescue(self.b,journal)
            elif case['path']=='hold_fallback':
                journal=self.held()
                self.b.kernel=list(journal['after']);self.b.current=list(journal['after'])
                self.b.health_of[journal['source']]=True;self.b.health_of[journal['target']]=False
                result=list(native.hold_fallback(self.b,journal,list(self.before)))
            else:
                journal=self.interrupted_forward()
                self.b.fingerprint='cd'*(len(self.b.fingerprint)//2)
                self.b.health_of[journal['source']]=True
                try:native.rollback(self.b,journal,'SUPERVISOR-RECOVERY')
                except native.Refused as caught:self.assertEqual(str(caught),'POLICY-IDENTITY-CHANGED')
                result=native.journal_read()['phase']=='ROLLED-BACK'
        return result

    def test_shared_cases(self):
        self.assertGreaterEqual(len(CASES),9)
        for case in CASES:
            with self.subTest(case=case['name']):
                result=self.run_case(case)
                expect=case['expect']
                self.assertEqual(result,expect['result'])
                self.assertEqual(native.journal_read()['phase'],expect['phase'])
                self.assertTrue(self.kinds,'the path attests')
                self.assertEqual(set(self.kinds),{expect['attests']},self.kinds)

    def test_x1_after_our_own_move_busy_gl_is_tolerated_only_when_the_direct_write_was_used(self):
        """Nano 71b X1: `ready` was read before the move; if the move fell back to the vendor rebuild (fast_path not used) the proof after it is strict."""
        self.setUp_case()
        self.busy_gl(True)
        apply=self._apply
        def vendor(*a,**k):
            result=apply(*a,**k);self.b.fast_path={'used':False};return result
        self.b.apply=vendor
        journal=self.interrupted_forward();self.b.health_of[journal['source']]=False
        with patch.object(native,'direct_ready',return_value=True):self.assertFalse(native.live_rescue(self.b,journal))
        self.assertEqual(self.kinds,['tolerant','strict'])
        self.assertEqual(native.journal_read()['phase'],'APPLYING')

    def test_x2_identity_close_refuses_when_the_order_changed_during_the_attestation(self):
        """Nano 71b X2: GL's busy worker rewrote the policy while it was attested: the journal is not closed on that proof."""
        self.setUp_case()
        self.busy_gl(True)
        tolerant=self.b.attest_policy
        def moving(selection=None,tolerate_busy=False):
            proof=tolerant(selection,tolerate_busy);self.b.fingerprint='ef'*(len(self.b.fingerprint)//2);return proof
        self.b.attest_policy=moving
        journal=self.interrupted_forward()
        self.b.fingerprint='cd'*(len(self.b.fingerprint)//2);self.b.health_of[journal['source']]=True
        with patch.object(native,'direct_ready',return_value=True),self.assertRaises(native.Refused) as caught:
            native.rollback(self.b,journal,'SUPERVISOR-RECOVERY')
        self.assertEqual(str(caught.exception),'POLICY-IDENTITY-CHANGED')
        self.assertEqual(native.journal_read()['phase'],'APPLYING')

    def test_hold_fallback_without_a_move_refuses_when_the_policy_changed_after_the_proof(self):
        """Nano 71b (round 2): no move - the journal is closed on the proof read before the health probe; GL rewrote the policy meanwhile."""
        self.setUp_case()
        self.busy_gl(True)
        journal=self.held()
        self.b.kernel=list(journal['after']);self.b.current=list(journal['after'])
        self.b.health_of[journal['source']]=False;self.b.health_of[journal['target']]=True  # the reserve carries and passes: no move
        health=self.b.health
        def slow(identifier):
            result=health(identifier);self.b.fingerprint='ef'*(len(self.b.fingerprint)//2);return result  # GL rewrites during the probe
        lines=[]
        with patch.object(native,'direct_ready',return_value=True),patch.object(self.b,'health',side_effect=slow),patch.object(native,'safe_log',side_effect=lines.append):
            self.assertEqual(native.hold_fallback(self.b,journal,list(self.before)),(None,False))
        self.assertEqual(native.journal_read()['phase'],'HELD-ON-RESERVE')
        self.assertTrue(any('the policy changed while the carrying channel was proven' in l for l in lines),lines)

    def test_restore_ready_never_raises(self):
        for error in (RuntimeError('boom'),OSError('io'),ValueError('v'),TypeError('t')):
            with patch.object(native,'direct_ready',side_effect=error):self.assertIs(native.restore_ready(self.b,{}),False)
        with patch.object(native,'direct_ready',return_value=True):self.assertIs(native.restore_ready(self.b,{}),True)
        with patch.object(native,'direct_ready',return_value='yes'):self.assertIs(native.restore_ready(self.b,{}),False)


class Tolerance(unittest.TestCase):
    def test_the_busy_tolerance_never_lifts_another_blocker(self):
        """tolerate_busy removes GL busy only: the real backend still refuses every other diagnostic blocker."""
        b=native.Linux.__new__(native.Linux)
        b.diagnostic=lambda *a,**k:(['VENDOR-WORKER-BUSY','UNSUPPORTED-FIRMWARE'],{'source':{}})
        self.assertEqual(b.attest_policy(None,True)['site'],'diag:UNSUPPORTED-FIRMWARE')


class LaneWalkPacing(unittest.TestCase):
    """Nano 71b part 5 (owner decision: the lane repair has no counter limit): with no candidate left the walk waits for the first expiry of the
    30-minute skip of a rejected server, it never spins (lane_dispatch.decide_repair answers wait/no-server with nothing executed:
    a1271_lanes_cases.json 'every server of the channel dead'; each try is one candidate whose skip has expired)."""
    def test_a_rejected_server_is_skipped_for_exactly_reject_hold_seconds(self):
        import server_pick as S
        self.assertEqual(S.REJECT_HOLD,1800)
        state={'rejected':{'676:10004_2056':1000.0,'676:10004_2057':1500.0}}
        self.assertEqual(S.rejected(state,676,1000+1799),['10004_2056','10004_2057'])
        self.assertEqual(S.rejected(state,676,1000+1800),['10004_2057'],'the first skip ends: the first candidate comes back, the second still waits')
        self.assertEqual(S.rejected(state,676,1500+1800),[])
        self.assertEqual(S.rejected(state,677,1000),[],'another tunnel is not affected')


if __name__=='__main__':
    unittest.main()
