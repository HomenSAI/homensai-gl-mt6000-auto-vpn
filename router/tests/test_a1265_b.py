"""a12-65 B (private/fix-a1265/B-DIAG.ru.md, B-FIX.ru.md), Python line. Lua twin: tests/lua/test_a1265_b.lua.

B1  a confirmed return to the primary closes the pair journal (ROLLED-BACK on the primary order), so a later power cut is no
    RESTART-INTERRUPTED-RESERVE-HOLD; the open journal of alpha12-64 is closed by the recovery; the cleanup keeps the working primary
    of a confirmed return; the held cleanup without an own carry starts the down pair tunnels once.
B2  an interrupted return whose kernel is on the healthy primary is closed there (SUPERVISOR-RETURN-FINISHED); a rollback refused
    POLICY-IDENTITY-CHANGED closes on the channel the kernel proves (ROLLBACK-CLOSED-ON-LIVE-CHANNEL).
B3  the supervisor's own end writes the exit note (SUPERVISOR-EXIT-RECOVERY) that the next start reads (RESTART-SELF-RECOVERY).
"""
import json
import os
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch, MagicMock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'files/usr/lib/homensai-vpn'))
sys.path.insert(0,str(Path(__file__).resolve().parent))
import native_switch as native
import pair_auto as pair
import pair_policy
import forward_resume as fr
import interruption as I
from test_fast_operator_switch import Switch, EVIDENCE


class ConfirmedReturn(Switch):
    """The forward-resume fixture: one automatic failover (COMMITTED on the reserve), then the planned return to the healthy primary."""
    def run_attempt(self,**kwargs):
        children=[]
        def wait(timeout=None):
            if not children:children.append(1);native.child(native.journal_read()['tx'])
            return 0
        process=MagicMock(pid=os.getpid(),returncode=0);process.wait.side_effect=wait;process.poll.return_value=0
        with patch.object(native.subprocess,'Popen',return_value=process),patch.object(native.time,'sleep',side_effect=self.sleep):
            native.attempt(self.b,self.b.selection,time.time()+180,False,control_revision=self.revision,pair_session_order=self.before,**kwargs)

    def crash(self,point,manual=False):
        self.traced=[];self.slept=[];self.error=None
        self.run_attempt(probe_evidence=dict(EVIDENCE))
        self.forward=native.journal_read()
        self.b.health_of[self.b.selection['source']['id']]=True
        self.b.selection['order']=list(self.b.current)
        try:self.run_attempt(pair_destination='source',pair_return=True)
        except native.Refused as caught:self.error=str(caught)

    def test_b1_the_confirmed_return_closes_the_journal_on_the_primary(self):
        self.assertEqual(self.forward['phase'],'COMMITTED','the failover still commits')
        self.assertIsNone(self.error)
        journal=native.journal_read()
        self.assertEqual(journal['phase'],'ROLLED-BACK');self.assertEqual(journal['reason'],'PRIMARY-STABLY-RECOVERED')
        self.assertEqual(journal['restored_order'],self.before);self.assertEqual(pair_policy.current_role(journal),'source')
        self.assertIn('COMMITTED',[row['phase'] for row in journal['phase_evidence']])
        self.assertEqual(journal['finished'],journal['confirmed'])
        self.assertFalse(pair.open_return(journal))
        self.assertEqual(self.b.current,self.before)

    def test_b1_the_open_journal_of_alpha12_64_is_closed_by_the_recovery(self):
        journal=native.journal_read()
        journal.update(phase='COMMITTED');journal.pop('restored_order');journal.pop('finished');journal.pop('reason')
        native.journal_write(journal)
        legacy=native.journal_read()
        self.assertTrue(pair.open_return(legacy))
        self.assertEqual(I.classify({'fresh':True,'previous':'running','phase':'COMMITTED','role':pair_policy.current_role(legacy),'auto_on':True}),
                         'RESTART-INTERRUPTED-OPERATION')
        self.assertEqual(I.classify({'fresh':True,'previous':'running','phase':'COMMITTED','role':'target','auto_on':True}),
                         'RESTART-INTERRUPTED-RESERVE-HOLD')
        self.b.current=list(reversed(self.before))
        self.assertFalse(pair.settle_return_boot(self.b),'a live order that is not the return order: left to the cleanup')
        self.assertEqual(native.journal_read()['phase'],'COMMITTED')
        self.b.current=list(self.before)
        self.assertTrue(pair.settle_return_boot(self.b))
        closed=native.journal_read()
        self.assertEqual((closed['phase'],closed['restored_order'],closed['tx']),('ROLLED-BACK',self.before,legacy['tx']))
        self.assertFalse(pair.settle_return_boot(self.b),'once')

    def test_b1_the_cleanup_keeps_the_working_primary_of_a_confirmed_return(self):
        journal=native.journal_read();ctx=pair_policy.metadata(journal)
        state={'order':list(reversed(self.before)),'policy_hash':self.b.fingerprint}
        live=(list(self.before),self.b.fingerprint)
        with patch.object(pair,'owner_stop',return_value=False):
            self.assertTrue(pair.cleanup_keeps_return(self.b,state,journal,ctx,None,live))
            self.assertFalse(pair.cleanup_keeps_return(self.b,state,journal,ctx,'rev',live),'an owner Stop of this revision')
            self.assertFalse(pair.cleanup_keeps_return(self.b,state,journal,ctx,None,(list(reversed(self.before)),self.b.fingerprint)),'live elsewhere')
            self.assertFalse(pair.cleanup_keeps_return(self.b,state,journal,ctx,None,(list(self.before),'cd'*32)),'another policy')
            self.assertFalse(pair.cleanup_keeps_return(self.b,dict(state,order=list(self.before)),journal,ctx,None,live),'session on the primary')
            self.b.health_of[journal['source']]=False
            self.assertFalse(pair.cleanup_keeps_return(self.b,state,journal,ctx,None,live),'a failing primary')
            self.b.health_of[journal['source']]=True
        with patch.object(pair,'owner_stop',return_value=True):
            self.assertFalse(pair.cleanup_keeps_return(self.b,state,journal,ctx,None,live),'the owner stopped Auto')

    def interrupted(self):
        journal=native.journal_read()
        journal.update(phase='APPLYING',failure_code='KERNEL-POLICY-UNVERIFIED',rollback_failures=1,rtp_dispatched=True)
        for key in ('restored_order','finished','reason','confirmed'):journal.pop(key,None)
        native.journal_write(journal)
        return native.journal_read()

    def test_b2_an_interrupted_return_on_the_healthy_primary_is_closed_there(self):
        journal=self.interrupted()
        lines=[]
        with patch.object(fr,'_log',side_effect=lines.append):
            self.assertEqual(fr.attempt(self.b,journal),(True,None))
        closed=native.journal_read()
        self.assertEqual((closed['phase'],closed['reason'],closed['restored_order']),('ROLLED-BACK','SUPERVISOR-RETURN-FINISHED',self.before))
        self.assertEqual(closed['rollback_failures'],0);self.assertIs(closed['kernel_policy_verified'],True)
        self.assertTrue(any(line.startswith('SUPERVISOR-RETURN-FINISHED: ') for line in lines))

    def test_b2_the_interrupted_return_is_not_finished_without_proof(self):
        journal=self.interrupted()
        self.b.kernel=list(reversed(self.before))  # unverified (the kernel is not the UCI order)
        self.assertEqual(fr.finish_return(self.b,journal),(False,'KERNEL'))
        self.b.kernel=list(self.before);self.b.health_of[journal['source']]=False
        self.assertEqual(fr.finish_return(self.b,journal),(False,'SOURCE-NOT-HEALTHY'))
        self.b.health_of[journal['source']]=True;self.b.current=list(reversed(self.before));self.b.kernel=list(self.b.current)
        self.assertEqual(fr.finish_return(self.b,journal),(False,'ORDER'))
        self.assertEqual(native.journal_read()['phase'],'APPLYING','nothing written')

    def test_b2_a_rollback_refused_policy_identity_changed_closes_on_the_proven_channel(self):
        journal=self.interrupted()
        self.b.fingerprint='cd'*64 if len(self.b.fingerprint)==128 else 'cd'*(len(self.b.fingerprint)//2)
        resets=[];self.b.flow_reset=lambda old,new:resets.append((old,new)) or {'code':'FLOW-RESET-OK'}
        native.rollback(self.b,journal,'SUPERVISOR-RECOVERY')
        closed=native.journal_read()
        self.assertEqual((closed['phase'],closed['reason'],closed['restored_order']),('ROLLED-BACK',native.LIVE_CLOSE_REASON,self.before))
        self.assertEqual(self.b.current,self.before,'nothing written')
        # Nano X4 (review of -65, fixed in -66): the flows NATed to the channel left end, as after a rollback / live rescue
        self.assertEqual(resets,[(journal['target'],journal['source'])])

    def test_b2_unverified_kernel_still_refuses_policy_identity_changed(self):
        journal=self.interrupted()
        self.b.fingerprint='cd'*(len(self.b.fingerprint)//2);self.b.kernel=list(reversed(self.before))
        with self.assertRaises(native.Refused) as caught:native.rollback(self.b,journal,'SUPERVISOR-RECOVERY')
        self.assertEqual(str(caught.exception),'POLICY-IDENTITY-CHANGED')
        self.assertEqual(native.journal_read()['phase'],'APPLYING')

    def test_b2_nano_x1_a_dead_restore_channel_keeps_the_refusal(self):
        journal=self.interrupted()
        self.b.fingerprint='cd'*(len(self.b.fingerprint)//2)
        self.b.current=list(reversed(self.before));self.b.kernel=list(self.b.current)  # the kernel on the reserve (the restore role)
        self.b.health_of[journal['target']]=False
        with self.assertRaises(native.Refused) as caught:native.rollback(self.b,journal,'SUPERVISOR-RECOVERY')
        self.assertEqual(str(caught.exception),'POLICY-IDENTITY-CHANGED')
        self.assertEqual(native.journal_read()['phase'],'APPLYING')


class GiveUpRescue(Switch):
    """a12-65 P0 (SRV-SINGLE-TEST a3/a5): the give-up never keeps the LAN dead while a pair channel is proven working."""
    def interrupted_forward(self):
        self.assertIsNone(self.error)
        journal=native.journal_read()
        journal.update(phase='APPLYING',failure_code='COMMAND-FAILED',rollback_failures=2,rtp_dispatched=True);journal.pop('confirmed',None)
        native.journal_write(journal)
        self.b.current=list(self.before);self.b.kernel=list(self.before)  # the rtp2 dispatch never moved the kernel: the dead primary
        return native.journal_read()

    def test_p0_the_give_up_moves_the_lan_onto_the_proven_reserve(self):
        journal=self.interrupted_forward()
        self.b.health_of[journal['source']]=False
        self.assertTrue(native.live_rescue(self.b,journal))
        held=native.journal_read()
        self.assertEqual((held['phase'],held['reason'],held['reserve_healthy']),('HELD-ON-RESERVE','SOURCE-NOT-VERIFIED',True))
        self.assertEqual(self.b.current,held['after']);self.assertEqual(self.b.kernel,held['after'])
        self.assertEqual(pair_policy.current_role(held),'target')

    def test_p0_give_up_rescues_at_once(self):
        journal=self.interrupted_forward()
        self.b.health_of[journal['source']]=False
        with patch.object(native,'rollback',side_effect=native.Refused('KERNEL-POLICY-UNVERIFIED')),patch.object(native,'stop_wait'):
            self.assertEqual(native.give_up(self.b,journal,'ROLLBACK-GIVEN-UP'),'RECOVERED')
        self.assertEqual(native.journal_read()['phase'],'HELD-ON-RESERVE')

    def test_p0_nothing_is_touched_while_the_carrier_is_proven_or_nothing_is_healthy(self):
        journal=self.interrupted_forward()
        self.b.health_of[journal['source']]=True
        self.assertFalse(native.live_rescue(self.b,journal));self.assertEqual(self.b.current,self.before)
        self.b.health_of[journal['source']]=False;self.b.health_of[journal['target']]=False
        self.assertFalse(native.live_rescue(self.b,journal));self.assertEqual(native.journal_read()['phase'],'APPLYING')
        self.b.health_of[journal['target']]=True;self.b.fingerprint='cd'*(len(self.b.fingerprint)//2)
        self.assertFalse(native.live_rescue(self.b,journal),'a foreign policy is never reordered');self.assertEqual(self.b.current,self.before)


class CleanupTunnelStart(unittest.TestCase):
    def setUp(self):
        pair._cleanup_tunnel.update(done=False,tries=0,last=None);self.addCleanup(pair._cleanup_tunnel.update,done=False,tries=0,last=None)
        self.started=[];self.up={'wgclient1':False,'ovpnclient1':True};self.lines=[]
        b=MagicMock()
        b.carry_pair.return_value=[{'id':'wireguard:peer_1','interface':'wgclient1'},{'id':'openvpn:1_1','interface':'ovpnclient1'}]
        b.tunnel_up.side_effect=lambda m:self.up[m['interface']]
        b.tunnel_start.side_effect=lambda m:self.started.append(m['interface']) or True
        self.b=b

    def test_b1_the_held_cleanup_without_own_carry_starts_the_down_pair_tunnels_once(self):
        held={'phase':'HELD-ON-RESERVE','reason':'RESERVE-NOT-CONNECTED'}
        with patch.object(pair,'owner_stop',return_value=False),patch.object(pair,'carry_marker',return_value=None), \
             patch.object(pair,'_log',side_effect=self.lines.append):
            with patch.object(pair,'_uptime',return_value=60.0):self.assertEqual(pair.cleanup_tunnel_start(self.b,{},held),'WAIT')
            with patch.object(pair,'_uptime',return_value=120.0):
                # a12-70 (A70-HANG B): SOURCE-NOT-VERIFIED and an owner Stop no longer keep the pair tunnels down; another hold reason does
                self.assertEqual(pair.cleanup_tunnel_start(self.b,{},dict(held,reason='OPERATOR-HOLD-RESERVE')),'JOURNAL')
                with patch.object(pair,'carry_marker',return_value={'own':True,'carrier':'wireguard:peer_1'}):
                    self.assertEqual(pair.cleanup_tunnel_start(self.b,{},held),'CARRY')
                self.assertEqual(pair.cleanup_tunnel_start(self.b,{},held),'STARTED');self.assertEqual(self.started,['wgclient1'])
                self.assertEqual(pair.cleanup_tunnel_start(self.b,{},held),'DONE');self.assertEqual(len(self.started),1)
        self.assertTrue(any(line.startswith('PAIR-CLEANUP-TUNNEL-START: ') for line in self.lines))

    def test_a1266_a_raised_start_is_tried_again_bounded_and_spaced(self):
        """Nano -65 p5 X2: an exception inside tunnel_start no longer burns the once-per-boot net: up to 3 tries, 30 s apart."""
        held={'phase':'HELD-ON-RESERVE','reason':'RESERVE-NOT-CONNECTED'}
        calls=[]
        def boom(m):calls.append(m['interface']);raise OSError('netifd')
        self.b.tunnel_start.side_effect=boom
        with patch.object(pair,'owner_stop',return_value=False),patch.object(pair,'carry_marker',return_value=None),              patch.object(pair,'_log',side_effect=self.lines.append):
            with patch.object(pair,'_uptime',return_value=120.0):self.assertEqual(pair.cleanup_tunnel_start(self.b,{},held),'ERROR')
            with patch.object(pair,'_uptime',return_value=130.0):self.assertEqual(pair.cleanup_tunnel_start(self.b,{},held),'WAIT')
            with patch.object(pair,'_uptime',return_value=150.0):self.assertEqual(pair.cleanup_tunnel_start(self.b,{},held),'ERROR')
            with patch.object(pair,'_uptime',return_value=180.0):self.assertEqual(pair.cleanup_tunnel_start(self.b,{},held),'ERROR')
            with patch.object(pair,'_uptime',return_value=900.0):self.assertEqual(pair.cleanup_tunnel_start(self.b,{},held),'DONE')
        self.assertEqual(calls,['wgclient1']*3)
        self.assertIn('try 3 of 3',self.lines[-1])
        pair._cleanup_tunnel.update(done=False,tries=0,last=None);self.b.tunnel_start.side_effect=lambda m:False
        with patch.object(pair,'owner_stop',return_value=False),patch.object(pair,'carry_marker',return_value=None),              patch.object(pair,'_log',side_effect=self.lines.append),patch.object(pair,'_uptime',return_value=120.0):
            self.assertEqual(pair.cleanup_tunnel_start(self.b,{},held),'START-REFUSED')
            self.assertEqual(pair.cleanup_tunnel_start(self.b,{},held),'DONE','a clean refusal stays final (once per boot)')


class ExitNote(unittest.TestCase):
    def test_b3_the_supervisors_own_end_writes_the_exit_note(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp,patch.object(native,'RUNTIME',Path(tmp)),patch.object(native,'safe_log') as log:
            native.exit_note('PAIR-RECOVERY-REQUIRED',{'phase':'APPLYING','tx':'ab'*16,'failure_code':'KERNEL-POLICY-UNVERIFIED','rollback_failures':1})
            row=json.loads((Path(tmp)/I.SELF_EXIT).read_text())
        self.assertEqual((row['code'],row['phase'],row['failure']),('PAIR-RECOVERY-REQUIRED','APPLYING','KERNEL-POLICY-UNVERIFIED'))
        self.assertIsInstance(row['time'],float)
        self.assertTrue(log.call_args[0][0].startswith('SUPERVISOR-EXIT-RECOVERY: PAIR-RECOVERY-REQUIRED'))


if __name__=='__main__':
    unittest.main()
