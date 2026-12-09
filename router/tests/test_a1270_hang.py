"""a12-70 A70-HANG B (private/fix-a1270/A70-HANG.ru.md; MT3000 22.11.2026 10:43 hang, boot 11:05, stuck 11:06-11:34), Python line.
Lua twin: tests/lua/test_a1270_hang.lua (it also replays the whole boot sequence). Shared cases: tests/hang_recovery_cases.json.

After a hard hang with the journal COMMITTED on the reserve the boot cleanup held HELD-ON-RESERVE SOURCE-NOT-VERIFIED for 28+ min: no pair
tunnel was up and nobody started one. Now the held cleanup starts the down pair tunnels for SOURCE-NOT-VERIFIED too (also after a Stop), and
a hold never lasts for ever: after HOLD_FALLBACK_BOUND s it is closed on a channel the kernel and a live probe prove (PAIR-RECOVERY-FALLBACK),
or - the reserve order of a primary-first session - the session hands the proven reserve over; nothing proven keeps the VPN-only guard.
"""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch, MagicMock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'files/usr/lib/homensai-vpn'))
sys.path.insert(0,str(Path(__file__).resolve().parent))
import native_switch as native
import pair_auto as pair
from test_fast_operator_switch import Switch

CASES=json.loads((Path(__file__).resolve().parent/'hang_recovery_cases.json').read_text(encoding='utf-8'))


class SharedConstants(unittest.TestCase):
    def test_constants_and_codes(self):
        self.assertEqual((pair.HOLD_FALLBACK_BOUND,pair.HOLD_FALLBACK_EVERY),(CASES['bound'],CASES['every']))
        self.assertEqual(native.HOLD_FALLBACK_CODE,'PAIR-RECOVERY-FALLBACK')
        self.assertEqual(pair.HOLD_FALLBACK_NO_ROUTE_CODE,'PAIR-RECOVERY-FALLBACK-NO-ROUTE')
        self.assertEqual(set(pair.CLEANUP_TUNNEL_REASONS),{'RESERVE-NOT-CONNECTED','SOURCE-NOT-VERIFIED'})


class FallbackDue(unittest.TestCase):
    def test_shared_cases(self):
        for case in CASES['due']:
            pair._hold_fallback_reset()
            for i,step in enumerate(case['steps']):
                with patch.object(pair,'_uptime',return_value=float(step['clock'])):
                    self.assertEqual(pair.recovery_fallback_due({'phase':step['phase'],'tx':step['tx']}),step['due'],'%s step %d'%(case['name'],i+1))
                if step.get('try'):pair._hold_fallback['last']=float(step['clock'])
        pair._hold_fallback_reset()


class HoldFallback(Switch):
    """The forward fixture: one automatic failover onto the reserve (COMMITTED), then the hold the boot cleanup writes."""
    def held(self):
        self.assertIsNone(self.error)
        journal=native.journal_read()
        self.assertEqual(journal['phase'],'COMMITTED')
        journal.update(phase='HELD-ON-RESERVE',reason='SOURCE-NOT-VERIFIED',reserve_healthy=False)
        native.journal_write(journal)
        return native.journal_read()

    def test_shared_cases(self):
        for case in CASES['fallback']:
            with self.subTest(case=case['name']):
                self.setUp_case()
                journal=self.held()
                orders={'before':journal['before'],'after':journal['after']}
                self.b.kernel=list(orders[case['kernel']]);self.b.current=list(orders[case.get('uci',case['kernel'])])
                self.b.health_of[journal['source']]=case['health']['source'];self.b.health_of[journal['target']]=case['health']['target']
                saved_fp=self.b.fingerprint
                if case.get('foreign'):self.b.fingerprint='cd'*(len(self.b.fingerprint)//2)
                applies=[];apply=self.b.apply
                def counted(*a,**k):applies.append(1);return apply(*a,**k)
                uci_before=list(self.b.current)
                with patch.object(self.b,'apply',side_effect=counted):role,closed=native.hold_fallback(self.b,journal,list(self.before))
                after=native.journal_read()
                if case['role'] is None:
                    self.assertEqual((role,closed,len(applies)),(None,False,0))
                    self.assertEqual(after['phase'],'HELD-ON-RESERVE');self.assertEqual(self.b.current,uci_before)
                else:
                    self.assertEqual((role,closed),(case['role'],case['closed']))
                    self.assertEqual(after['recovery_fallback'],case['role']);self.assertIs(after['kernel_policy_verified'],True)
                    if case['closed']:
                        self.assertEqual((after['phase'],after['reason'],after['restored_order']),('ROLLED-BACK','PAIR-RECOVERY-FALLBACK',orders[case['restored']]))
                    else:
                        self.assertEqual((after['phase'],after['reason'],after['reserve_healthy']),('HELD-ON-RESERVE','SOURCE-NOT-VERIFIED',True))
                    self.assertEqual(self.b.kernel,orders[case['restored']])
                    self.assertEqual(bool(applies),case['moved'])
                self.b.fingerprint=saved_fp

    def test_unproven_move_restores_the_held_order(self):
        """a12-70 NANO-A (hang 102bbace X2): the vendor rebuild does not move the kernel (attest unproven), the reserve is dead: the
        UCI order goes back to the held order (no hold left on an unverified order; the next try passes the entry check)."""
        self.setUp_case()
        journal=self.held()
        self.b.kernel=list(journal['after']);self.b.current=list(journal['after'])
        self.b.health_of[journal['source']]=True;self.b.health_of[journal['target']]=False
        lines=[]
        with patch.object(self.b,'apply',return_value=None) as apply,patch.object(native,'safe_log',side_effect=lines.append):
            self.assertEqual(native.hold_fallback(self.b,journal,list(self.before)),(None,False))
        self.assertEqual(self.b.current,journal['after'],'the held order is back')
        self.assertEqual(apply.call_count,2,'the unproven move and the restore')
        self.assertTrue(any('the held order is restored' in l for l in lines),lines)
        self.assertEqual(native.journal_read()['phase'],'HELD-ON-RESERVE')

    def test_nano_x2_an_error_reading_the_order_after_an_unproven_move_restores_the_held_order(self):
        """a12-71 Nano X2 (review of 8b8fdd27; Lua twin: test_a1270_hang.lua): the move is not proven and the order read right after it raises -
        the error reaches hold_fallback, which restores the held order (vendor rebuild + guard) like the Lua twin; the old code returned
        (None, False) at once and left the kernel on the unverified order."""
        self.setUp_case()
        journal=self.held()
        self.b.kernel=list(journal['after']);self.b.current=list(journal['after'])
        self.b.health_of[journal['source']]=True;self.b.health_of[journal['target']]=False
        reads=[];order=self.b.order
        def flaky():
            reads.append(1)
            if len(reads)==2:raise OSError('uci read failed')
            return order()
        lines=[]
        with patch.object(self.b,'apply',return_value=None) as apply,patch.object(self.b,'order',side_effect=flaky),patch.object(native,'safe_log',side_effect=lines.append):
            self.assertEqual(native.hold_fallback(self.b,journal,list(self.before)),(None,False))
        self.assertEqual(self.b.current,journal['after'],'the held order is back')
        self.assertEqual(apply.call_count,2,'the unproven move and the restore')
        self.assertTrue(any('the held order is restored' in l for l in lines),lines)
        self.assertEqual(native.journal_read()['phase'],'HELD-ON-RESERVE')

    def _write_failure(self,error):
        """One held journal, the reserve carries but is unhealthy, the primary is healthy; the journal write always fails; three tries."""
        self.setUp_case()
        journal=self.held()
        sc=CASES['journal_write_failure_scenario']
        orders={'before':journal['before'],'after':journal['after']}
        self.b.kernel=list(orders[sc['kernel_start']]);self.b.current=list(orders[sc['kernel_start']])
        self.b.health_of[journal['source']]=True;self.b.health_of[journal['target']]=False
        native._ram_flush['last']=None
        applies=[];apply=self.b.apply
        def counted(*a,**k):applies.append(1);return apply(*a,**k)
        def broken(value):
            if error=='storage':raise OSError(28,'No space left on device')
            raise native.Refused('JOURNAL-INTEGRITY-FAILED')
        lines=[];counts=[];first=None
        with patch.object(self.b,'apply',side_effect=counted),patch.object(native,'journal_write',side_effect=broken),patch.object(native,'safe_log',side_effect=lines.append):
            for attempt in range(3):
                before=len(applies);current=native.journal_read()
                result=native.hold_fallback(self.b,current,list(self.before))
                counts.append(len(applies)-before)
                if attempt==0:first=(result,current)
        return orders,sc,counts,first,lines

    def test_opm2_a_failed_journal_write_after_the_proven_move_keeps_the_kernel_on_the_proven_channel(self):
        """OP-M2 (Opus review 22.11; shared cases journal_write_failure): the move onto the working primary is proven, then the journal write
        fails for ever (flash full / other): the kernel and UCI stay on the proven primary (one rebuild in all, none on the next tries); a
        storage error keeps the journal in RAM (PAIR-STATE-FLASH-UNWRITABLE) and the hold closes, any other error returns nothing."""
        for case in CASES['journal_write_failure']:
            with self.subTest(case=case['name']):
                orders,sc,counts,first,lines=self._write_failure(case['error'])
                (result,current)=first
                self.assertEqual(counts,case['applies'],'vendor rebuilds per try')
                self.assertEqual(result,(case['role'],case['closed']))
                self.assertEqual((self.b.kernel,self.b.current),(orders[sc['kernel_end']],orders[sc['kernel_end']]),'the proven channel stays')
                flash=native._journal_read_flash()
                self.assertEqual(flash['phase'],'HELD-ON-RESERVE','the flash keeps the held record')
                self.assertEqual((native.RUNTIME/native.RAM_JOURNAL).exists(),case['ram_kept'])
                text='\n'.join(lines)
                if case['ram_kept']:
                    self.assertEqual(native.journal_read()['phase'],'ROLLED-BACK','the reader sees the RAM journal')
                    self.assertEqual(current['phase'],'ROLLED-BACK','the caller follows the RAM journal')
                    self.assertIn('%s: the journal of the proven primary'%sc['ram_code'],text)
                else:
                    self.assertEqual(native.journal_read()['phase'],'HELD-ON-RESERVE');self.assertNotIn('recovery_fallback',current)
                    self.assertIn('the journal write of the proven primary',text)
                self.assertNotIn('the held order is restored',text)

    def test_opm2_the_ram_journal_goes_to_the_flash_when_it_takes_writes_again(self):
        orders,sc,counts,first,lines=self._write_failure('storage')
        self.assertEqual(native.journal_read()['phase'],'ROLLED-BACK');self.assertEqual(native._journal_read_flash()['phase'],'HELD-ON-RESERVE')
        last=native._ram_flush['last']
        with patch.object(native.time,'monotonic',return_value=last+10),patch.object(native,'journal_write',side_effect=OSError(30,'Read-only file system')):
            self.assertEqual(native.journal_read()['phase'],'ROLLED-BACK','inside the pacing the RAM journal stands')
        with patch.object(native.time,'monotonic',return_value=last+native.RAM_FLUSH_EVERY+1):
            self.assertEqual(native.journal_read()['phase'],'ROLLED-BACK')
        self.assertEqual(native._journal_read_flash()['phase'],'ROLLED-BACK','the flash took the journal')
        self.assertFalse((native.RUNTIME/native.RAM_JOURNAL).exists(),'the RAM copy is gone')

    def test_opm2_a_ram_journal_of_another_transaction_is_ignored_and_a_newer_write_removes_it(self):
        self._write_failure('storage')
        flash=native._journal_read_flash();flash['tx']='ab'*16
        native.atomic_json(native.JOURNAL,{'schema':1,'data':flash,'sha256':native.digest(flash)})
        self.assertEqual(native.journal_read()['phase'],'HELD-ON-RESERVE','the RAM journal of the other transaction is ignored')
        native.journal_write(flash)
        self.assertFalse((native.RUNTIME/native.RAM_JOURNAL).exists(),'a successful write removes the RAM copy')

    def test_codex_h1_the_restore_attests_the_kernel_when_the_uci_order_already_matches(self):
        """Codex H1: the UCI order already names the primary (no reorder) and the vendor rebuild breaks the kernel rules and fails; the
        reserve is dead. The restore finds the same UCI order but attests the kernel and rebuilds it (the old helper returned at once)."""
        self.setUp_case()
        journal=self.held()
        self.b.kernel=list(journal['after']);self.b.current=list(journal['before'])
        self.b.health_of[journal['source']]=True;self.b.health_of[journal['target']]=False
        lines=[];applies=[];apply=self.b.apply
        def interrupted(*a,**k):
            applies.append(1)
            if len(applies)==1:self.b.kernel=['broken'];raise OSError('iptables-restore interrupted')
            return apply(*a,**k)
        with patch.object(self.b,'apply',side_effect=interrupted),patch.object(native,'safe_log',side_effect=lines.append):
            self.assertEqual(native.hold_fallback(self.b,journal,list(self.before)),(None,False))
        self.assertEqual(len(applies),2,'the failed rebuild and the rebuild of the restore')
        self.assertEqual(self.b.kernel,journal['before'],'the kernel rules match the held UCI order again')
        self.assertTrue(any('the UCI order matched, the kernel rules were rebuilt' in l for l in lines),lines)
        self.assertEqual(native.journal_read()['phase'],'HELD-ON-RESERVE')

    def test_codex_h1_a_kernel_matching_the_held_order_is_left_alone(self):
        """Codex H1: same UCI order and a kernel attested on the held carrier: the restore changes nothing (no extra rebuild)."""
        self.setUp_case()
        journal=self.held()
        self.b.kernel=list(journal['after']);self.b.current=list(journal['after'])
        calls=len(self.b.calls)
        native.hold_fallback_restore(self.b,journal,list(journal['after']),'target')
        self.assertEqual(self.b.calls[calls:],[],'nothing rebuilt')

    def setUp_case(self):
        """Every case starts from the same committed failover: the journal and the backend orders are put back."""
        if not hasattr(self,'_base'):
            self._base=native.journal_read()
            self._orders=(list(self.b.current),list(self.b.kernel),dict(self.b.health_of))
        native.journal_write(dict(self._base))
        self.b.current,self.b.kernel,self.b.health_of=list(self._orders[0]),list(self._orders[1]),dict(self._orders[2])


class TunnelStart(unittest.TestCase):
    def setUp(self):
        pair._cleanup_tunnel.update(done=False,tries=0,last=None);self.addCleanup(pair._cleanup_tunnel.update,done=False,tries=0,last=None)
        self.started=[];self.lines=[]
        b=MagicMock()
        b.carry_pair.return_value=[{'id':'wireguard:peer_2074','interface':'wgclient2'},{'id':'openvpn:40354_2041','interface':'ovpnclient3'}]
        b.tunnel_up.return_value=False
        b.tunnel_start.side_effect=lambda m:self.started.append(m['interface']) or True
        self.b=b

    def test_source_not_verified_and_owner_stop_start_the_pair(self):
        """The incident 22.11: SOURCE-NOT-VERIFIED with the owner's Stop - both pair tunnels are started."""
        held={'phase':'HELD-ON-RESERVE','reason':'SOURCE-NOT-VERIFIED'}
        with patch.object(pair,'owner_stop',return_value=True),patch.object(pair,'carry_marker',return_value=None), \
             patch.object(pair,'_log',side_effect=self.lines.append),patch.object(pair,'_uptime',return_value=120.0):
            self.assertEqual(pair.cleanup_tunnel_start(self.b,{},held),'STARTED')
        self.assertEqual(self.started,['wgclient2','ovpnclient3'])
        self.assertIn('HELD-ON-RESERVE SOURCE-NOT-VERIFIED',self.lines[-1])

    def test_bound_due_runs_the_tunnel_start_after_the_owner_stop(self):
        with patch.object(pair,'cleanup_tunnel_start') as start,patch.object(pair,'cleanup_bound_check',return_value=(None,None)):
            pair.cleanup_bound_due(self.b,{},{'phase':'HELD-ON-RESERVE'},{},None,True)
            pair.cleanup_bound_due(self.b,{},{'phase':'HELD-ON-RESERVE'},{},'a'*32,True)
        self.assertEqual(start.call_count,1,'the passes after the Stop (quick), never the Stop request pass itself')


class RecoveryFallback(unittest.TestCase):
    STATE={'id':'1'*32,'phase':'HELD','order':['r1','r2'],'policy_hash':'ab'*32,'owned':['wgclient2','ovpnclient3'],
           'before_flags':{'wgclient2':'0','ovpnclient3':'0'}}

    def setUp(self):
        pair._hold_fallback_reset();self.addCleanup(pair._hold_fallback_reset)
        self.lines=[];self.saved=[];self.steps=[]
        self.b=MagicMock();self.b.carry_pair.return_value=[{'id':'w','interface':'wgclient2'}];self.b.tunnel_up.return_value=True
        self.b.devices.return_value=['wgclient1']
        self.stack=[patch.object(pair,'_log',side_effect=self.lines.append),patch.object(pair,'save',side_effect=lambda s:self.saved.append(dict(s))),
                    patch.object(pair,'boot_step',side_effect=self.steps.append),patch.object(pair,'_uptime',return_value=400.0)]
        import contextlib,auto_control
        self.record={}
        self.stack+=[patch.object(auto_control,'control_lock',side_effect=lambda *a,**k:contextlib.nullcontext()),
                     patch.object(pair,'read_state',side_effect=lambda *a,**k:self.record)]
        for p in self.stack:p.start();self.addCleanup(p.stop)
        pair._hold_fallback.update(tx='t'*32,since=100.0)

    def test_a_start_during_the_held_recovery_is_not_overwritten(self):
        """a12-70 NANO-A (hang 102bbace X1): the owner's Start handed the session over (another id, or STOPPED) while the fallback ran:
        the handover is written under the control lock after a re-read - nothing is written, the cleanup ends (K11)."""
        for record in ({'id':'2'*32,'phase':'RUNNING'},dict(self.STATE,phase='STOPPED')):
            self.record=record;state=dict(self.STATE,phase='STOPPING');self.saved.clear()
            with patch.object(native,'hold_fallback',return_value=('target',False)):
                self.assertEqual(pair.recovery_fallback(self.b,state,{'tx':'t'*32,'phase':'HELD-ON-RESERVE','source':'w','target':'o'}),'superseded')
            self.assertEqual(self.saved,[]);self.assertNotIn('handover',state);self.assertIn('superseded by a hand-over',self.steps[-1])

    def test_closed_ends_the_session_by_the_cleanup(self):
        with patch.object(native,'hold_fallback',return_value=('source',True)):
            self.assertEqual(pair.recovery_fallback(self.b,dict(self.STATE),{'tx':'t'*32,'phase':'HELD-ON-RESERVE','source':'w','target':'o'}),'closed')
        self.assertEqual(self.saved,[]);self.assertIn('the session ends on the working primary',self.steps[-1])

    def test_the_reserve_of_a_primary_first_session_is_handed_over(self):
        state=dict(self.STATE)
        with patch.object(native,'hold_fallback',return_value=('target',False)):
            self.assertEqual(pair.recovery_fallback(self.b,state,{'tx':'t'*32,'phase':'HELD-ON-RESERVE','source':'w','target':'o'}),'handed')
        self.assertEqual(state['phase'],'STOPPED');self.assertEqual(state['handover'],{'tx':'t'*32,'order':['r1','r2'],'policy_hash':'ab'*32,'at':400.0,'fallback':True})
        self.assertEqual(state['kept'],['wgclient2','ovpnclient3']);self.b.guard.assert_called_with(['wgclient1'])
        with patch.object(native,'journal_read',return_value={'tx':'t'*32,'phase':'HELD-ON-RESERVE'}):self.assertTrue(pair.handover_valid(state['handover']))
        with patch.object(native,'journal_read',return_value={'tx':'t'*32,'phase':'ROLLED-BACK'}):self.assertFalse(pair.handover_valid(state['handover']))

    def test_nothing_proven_keeps_the_guard_and_says_no_route_rate_limited(self):
        self.b.tunnel_up.return_value=False;self.b.tunnel_start.return_value=True
        with patch.object(native,'hold_fallback',return_value=(None,False)):
            for clock in (400.0,460.0,520.0,580.0,640.0,700.0,1000.0):
                with patch.object(pair,'_uptime',return_value=clock):
                    self.assertIsNone(pair.recovery_fallback(self.b,dict(self.STATE),{'tx':'t'*32,'phase':'HELD-ON-RESERVE','reason':'SOURCE-NOT-VERIFIED'}))
        no_route=[l for l in self.lines if l.startswith('PAIR-RECOVERY-FALLBACK-NO-ROUTE: ')]
        tries=[l for l in self.lines if 'down pair tunnels started again' in l]
        self.assertEqual(len(no_route),2,'at once and after HOLD_FALLBACK_NO_ROUTE_EVERY s');self.assertEqual(len(tries),pair.HOLD_FALLBACK_TUNNEL_TRIES)
        self.b.unguard.assert_not_called();self.assertEqual(self.saved,[])

    def test_the_state_record_accepts_the_fallback_handover(self):
        from agent import checksum
        data={'id':'1'*32,'phase':'STOPPED','owned':[],'network_identity':'aa'*32,'before_flags':{'wgclient2':'0','ovpnclient3':'0'},
              'interfaces':{'wgclient2':'wgclient','ovpnclient3':'ovpnclient'},'order':['r1','r2'],'policy_hash':'ab'*32,
              'handover':{'tx':'c'*32,'order':['r1','r2'],'policy_hash':'ab'*32,'at':400.0}}
        self.assertEqual(pair._checked({'data':data,'sha256':checksum(data)})['handover']['tx'],'c'*32,'the plain boot handover')
        data['handover']['fallback']=True
        self.assertIs(pair._checked({'data':data,'sha256':checksum(data)})['handover']['fallback'],True)
        data['handover']['fallback']=False
        with self.assertRaises(ValueError):pair._checked({'data':data,'sha256':checksum(data)})

if __name__=='__main__':
    unittest.main()
