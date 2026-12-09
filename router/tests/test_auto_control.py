import os
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'files/usr/lib/homensai-vpn'))
from auto_control import readiness
import auto_control as control
import native_switch as native
import agent
import tempfile
import time
from unittest.mock import patch, MagicMock


class ReadinessTests(unittest.TestCase):
    def setUp(self):
        self.settings = {'native_until': '2000', 'native_trial': 'nonce', 'native_session_loss': '1'}
        self.selection = {'hash':'h', 'source':{'id':'a'}, 'target':{'id':'b'}, 'direction':'forward'}
        self.cert = {'hash':'h', 'source':'a', 'target':'b', 'direction':'forward', 'until':2000}
        self.consumed = {'trial':'nonce', 'count':1}

    def check(self, blockers=None):
        return readiness(self.settings, self.cert, self.consumed, self.selection, blockers or [], 1000)

    def test_matching_certification_can_resume(self):
        self.assertEqual(self.check(), [])

    def test_expired_window_cannot_be_extended(self):
        self.settings['native_until']='999'
        self.assertIn('BOUNDED-DEADLINE-REQUIRED', self.check())

    def test_new_nonce_cannot_force_an_uncertified_trial(self):
        self.settings['native_trial']='new'
        self.assertIn('LAN-TRIAL-REQUIRED', self.check())

    def test_changed_profile_or_policy_requires_new_trial(self):
        for key in ('hash','source','target','direction'):
            original=self.cert[key];self.cert[key]='changed'
            self.assertIn('LAN-TRIAL-REQUIRED', self.check())
            self.cert[key]=original

    def test_prerequisite_and_session_loss_are_enforced(self):
        self.settings['native_session_loss']='0'
        self.assertIn('SESSION-LOSS-NOT-ACCEPTED',self.check())
        self.assertIn('UNSUPPORTED-BOARD',self.check(['UNSUPPORTED-BOARD']))

    def test_attempt_limit_is_not_reset(self):
        self.consumed['count']=3
        self.assertIn('TRIAL-ATTEMPT-LIMIT',self.check())

    def test_newer_stop_wins_and_older_stop_can_be_resumed(self):
        request={'mode':'on','trial':'nonce','until':2000,'time':900}
        self.assertEqual(control.effective_intent(self.settings,{'trial':'nonce','requested':950},request,1000),(False,True))
        self.assertEqual(control.effective_intent(self.settings,{'trial':'nonce','requested':800},request,1000),(True,False))

    def test_future_intent_and_expired_window_never_enable(self):
        request={'mode':'on','trial':'nonce','until':2000,'time':1100}
        self.assertEqual(control.effective_intent(self.settings,{},request,1000),(False,True))
        request['time']=900
        self.assertEqual(control.effective_intent(self.settings,{},request,2001),(False,True))

    def test_old_ui_request_does_not_block_new_explicit_trial(self):
        self.settings['native_enabled']='1'
        request={'mode':'off','trial':'old','until':2000,'time':900}
        self.assertEqual(control.effective_intent(self.settings,{},request,1000),(True,False))

    def test_mismatched_deadline_never_enables(self):
        request={'mode':'on','trial':'nonce','until':2500,'time':900}
        self.assertEqual(control.effective_intent(self.settings,{},request,1000),(False,True))


class AtomicRequestTests(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory();self.addCleanup(self.directory.cleanup)
        self.path=Path(self.directory.name)
        for name in ('RUNTIME','PERSIST'):
            item=patch.object(control,name,self.path);item.start();self.addCleanup(item.stop)
        self.now=time.time();self.until=self.now+120
        self.settings={'native_trial':'nonce','native_until':str(self.until),'native_session_loss':'1','native_enabled':'0'}
        self.selection={'hash':'h','source':{'id':'a'},'target':{'id':'b'},'direction':'first'}
        self.backend=MagicMock();self.backend.policy.return_value={'settings':self.settings}
        self.backend.diagnostic.return_value=([],self.selection)
        for target,value in ((patch.object(native,'Linux',return_value=self.backend),None),(patch.object(native,'journal_read',return_value={'phase':'ROLLED-BACK'}),None)):
            target.start();self.addCleanup(target.stop)
        agent.atomic_json(self.path/'native-certificate.json',{'hash':'h','source':'a','target':'b','direction':'first','until':self.until})
        agent.atomic_json(self.path/'native-attempts.json',{'trial':'nonce','count':1})
        self.revision=control.current_revision()

    def test_start_is_one_atomic_intent_without_uci_or_network_write(self):
        with patch.object(agent,'command') as command:
            self.assertTrue(control.start(self.revision)['accepted'])
            command.assert_not_called()
        value=agent.read_json(self.path/'auto-control.json')
        self.assertEqual(value['trial'],'nonce');self.assertEqual(value['until'],self.until)
        self.assertEqual(self.settings['native_enabled'],'0')
        self.assertTrue(control.start(self.revision)['already_requested'])

    def test_own_vpn_switched_on_during_the_preflight_refuses_the_write(self):
        # Fable a1280 M2: asked again under the lock right before the intent is written
        own=self.path/'own-mode.json'
        def late():
            own.write_text('{"mode":"enabling"}');return [],self.selection
        self.backend.diagnostic.side_effect=late
        with patch.object(control,'OWN_MODE',str(own)):
            self.assertEqual(control.start(self.revision),{'accepted':False,'blockers':['OWN-AUTO-REFUSED']})
        self.assertFalse((self.path/'auto-control.json').exists())

    def test_a81_09_the_claim_comes_first_and_the_module_writing_after_it_wins(self):
        """A81-09 (the race «M2»): the product writes its claim BEFORE it reads mode.json; the module's 'enabling' written right after the
        claim (the injected interleaving) refuses the Start - no intent, the claim is gone."""
        own=self.path/'own-mode.json'
        real=control.atomic_json
        def write(path,value):
            real(path,value)
            if Path(path).name=='auto-claim.json':own.write_text('{"mode":"enabling"}')
        with patch.object(control,'OWN_MODE',str(own)),patch.object(control,'atomic_json',side_effect=write):
            self.assertEqual(control.start(self.revision),{'accepted':False,'blockers':['OWN-AUTO-REFUSED']})
        self.assertFalse((self.path/'auto-control.json').exists())
        self.assertFalse((self.path/'auto-claim.json').exists())

    def test_a81_09_the_claim_stands_while_the_product_reads_mode_and_writes(self):
        """The other order: the module reads while the product is between its claim and its intent - it sees the live claim (pid)."""
        seen=[]
        own_check=control.own_vpn_blocker
        def check(path=None):
            c=agent.read_json(self.path/'auto-claim.json',None)
            seen.append(c.get('pid') if isinstance(c,dict) else None)
            return own_check(path)
        with patch.object(control,'OWN_MODE',str(self.path/'missing.json')),patch.object(control,'own_vpn_blocker',side_effect=check):
            self.assertTrue(control.start(self.revision)['accepted'])
        self.assertEqual(seen[-1],os.getpid())  # the last check (right before the intent) ran under the claim of this process
        self.assertFalse((self.path/'auto-claim.json').exists())
        self.assertTrue((self.path/'auto-control.json').exists())

    def test_failed_write_leaves_no_enabled_intent(self):
        with patch.object(control,'atomic_json',side_effect=OSError('simulated storage failure')):
            with self.assertRaises(OSError):control.start(self.revision)
        self.assertFalse((self.path/'auto-control.json').exists())
        self.assertEqual(self.settings['native_enabled'],'0')

    def test_stop_overrides_start_and_repeated_stop_does_not_write_again(self):
        control.start(self.revision)
        with patch.object(agent,'command',return_value=b'{"settings":{"native_trial":"nonce"}}'):
            self.assertTrue(control.stop()['queued'])
            with patch.object(control,'atomic_json') as write:
                self.assertTrue(control.stop()['already_requested'])
                self.assertEqual([call.args[0].name for call in write.call_args_list],['auto-control-revision.json'])
        self.assertEqual(control.public_status()['requested'],'off')

    def test_start_after_stop_with_the_wall_clock_stepped_back(self):
        # F-155-5 (fault matrix 09.11.2026, shared cases tests/fault_findings_f155_cases.json legacy_intent/stop_floor): no
        # RTC; after a backward wall clock step the stop latch stands ahead of the clock. The legacy Start was refused
        # STOP-SUPERSEDED-START until the clock caught up; now it is stamped just after the latch, and every later Stop or
        # give-up still wins.
        reply='{"settings":{"native_trial":"nonce"}}'
        self.assertTrue(control.start(self.revision)['accepted'])
        with patch.object(agent,'command',return_value=reply):
            self.assertTrue(control.stop(runtime=self.path,persist=self.path)['queued'])
        back=time.time()-700
        def intent():
            return control.effective_intent(self.settings,agent.read_json(self.path/'native-stop.json'),
                                            agent.read_json(self.path/'auto-control.json'),back)
        with patch('time.time',return_value=back),patch.object(native,'RUNTIME',self.path),patch.object(native,'PERSIST',self.path):
            self.assertEqual(control.start(control.current_revision()),{'accepted':True,'queued':True})
            self.assertEqual(intent(),(True,False))
            self.assertTrue(control.start(control.current_revision())['already_requested'])
            with patch.object(agent,'command',return_value=reply):
                self.assertTrue(control.stop(runtime=self.path,persist=self.path)['queued'])
            self.assertEqual(intent(),(False,True))
            self.assertEqual(control.public_status()['requested'],'off')
            self.assertEqual(control.start(control.current_revision()),{'accepted':True,'queued':True})
            self.assertEqual(intent(),(True,False))
            native.stop_latch('nonce')  # a give-up
            self.assertEqual(intent(),(False,True))

    def test_expired_certificate_and_active_transaction_refuse_start(self):
        agent.atomic_json(self.path/'native-certificate.json',{})
        self.assertFalse(control.start(self.revision)['accepted'])
        with patch.object(native,'journal_read',return_value={'phase':'WAIT-CLIENT'}):
            self.assertEqual(control.start(self.revision)['blockers'],['TRANSACTION-IN-PROGRESS'])

    def test_a1245_the_boot_resume_of_the_owners_auto_ends_rollback_given_up(self):
        # Nano round 12 finding 6 (confirmed): after a power cut with the owner's Auto on, the boot resume's programmatic Start was
        # refused TRANSACTION-IN-PROGRESS and the router waited for the slow give-up retries (up to ~40 min)
        agent.atomic_json(self.path/'native-status.json',{'state':'BLOCKED','alarm':'ROLLBACK-GIVEN-UP'})
        with patch.object(native,'journal_read',return_value={'phase':'RESTORING'}), \
                patch.object(control,'wait_journal_closed',return_value=False) as wait, \
                patch.object(control,'_owner_resume_wanted',return_value=True):
            self.assertEqual(control.start(self.revision,request_source='programmatic')['blockers'],['ROLLBACK-GIVEN-UP'])
            self.assertEqual(agent.read_json(self.path/'owner-recovery.json')['source'],'start');wait.assert_called_once()
        (self.path/'owner-recovery.json').unlink()
        with patch.object(native,'journal_read',return_value={'phase':'RESTORING'}), \
                patch.object(control,'wait_journal_closed',return_value=False) as wait, \
                patch.object(control,'_owner_resume_wanted',return_value=False):
            self.assertEqual(control.start(self.revision,request_source='programmatic')['blockers'],['TRANSACTION-IN-PROGRESS'],
                             'another programmatic Start (no owner resume marker) is no recovery')
            wait.assert_not_called()
        self.assertFalse((self.path/'owner-recovery.json').exists())

    def test_return_request_only_when_reserve_is_held_or_committed(self):
        for phase in ('HELD-ON-RESERVE','COMMITTED'):
            with patch.object(native,'journal_read',return_value={'phase':phase,'tx':'t'}):
                self.assertEqual(control.return_request(self.path),{'accepted':True,'queued':True})
                self.assertEqual(agent.read_json(self.path/'native-return.json')['tx'],'t')
        (self.path/'native-return.json').unlink()
        for phase in ('ROLLED-BACK','WAIT-CLIENT',None):
            with patch.object(native,'journal_read',return_value={'phase':phase}):
                self.assertEqual(control.return_request(self.path)['code'],'RETURN-NOT-APPLICABLE')
        self.assertFalse((self.path/'native-return.json').exists())
        with patch.object(native,'journal_read',side_effect=native.Refused('JOURNAL-INTEGRITY-FAILED')):
            self.assertEqual(control.return_request(self.path)['code'],'JOURNAL-UNVERIFIED')

    def test_public_status_exposes_only_the_return_answer(self):
        agent.atomic_json(self.path/'native-return-result.json',{'request':5.0,'ok':False,'code':'SOURCE-NOT-HEALTHY','time':6.0,'secret':'x'})
        answer=control.public_status()['return_result']
        self.assertEqual(answer,{'request':5.0,'ok':False,'code':'SOURCE-NOT-HEALTHY','time':6.0})

    def test_request_origin_is_audit_only_and_does_not_bypass_revision(self):
        answer=control.start('0'*32,request_source='manual')
        self.assertFalse(answer['accepted']);self.assertFalse((self.path/'auto-control.json').exists())
        self.assertTrue(control.start(self.revision,request_source='manual')['accepted'])
        self.assertEqual(agent.read_json(self.path/'auto-control.json')['request_source'],'manual')
        self.assertEqual(control.action_context(self.path,self.path)['control_source'],'manual')
        self.assertTrue(control.start(self.revision,request_source='test')['already_requested'])
        self.assertEqual(agent.read_json(self.path/'auto-control.json')['request_source'],'manual','duplicate Start cannot rewrite who initiated the accepted request')

    def test_audit_context_allowlists_source_and_ignores_future_and_huge_times(self):
        agent.atomic_json(self.path/'auto-control.json',{'mode':'on','time':100,'request_source':'PRIVATE_SENTINEL'})
        self.assertEqual(control.action_context(self.path,self.path,110)['control_source'],'unknown')
        agent.atomic_json(self.path/'native-stop.json',{'requested':105,'request_source':'programmatic'})
        context=control.action_context(self.path,self.path,110)
        self.assertEqual(context,{'control_action':'stop','control_source':'programmatic','control_time':105})
        agent.atomic_json(self.path/'pair-auto-control.json',{'mode':'on','time':2**1024,'request_source':'manual'})
        self.assertEqual(control.action_context(self.path,self.path,110),context)
        self.assertNotIn('PRIVATE_SENTINEL',str(context))

    def test_manual_stop_keeps_its_source_without_changing_stop_safety(self):
        with patch.object(agent,'command',return_value='{"settings":{"native_trial":"nonce"}}'):
            result=control.stop(runtime=self.path,persist=self.path,request_source='manual')
        self.assertTrue(result['queued'])
        self.assertEqual(agent.read_json(self.path/'native-stop.json')['request_source'],'manual')
        context=control.action_context(self.path,self.path)
        self.assertEqual(context['control_action'],'stop');self.assertEqual(context['control_source'],'manual')

    def test_manual_transition_source_matches_active_pair_not_an_unrelated_request(self):
        value={'source':'wireguard:peer_1','target':'openvpn:1_1'}
        agent.atomic_json(self.path/'pair-manual-control.json',{'state':'CLAIMED','updated':100,'selection':dict(value),'request_source':'programmatic'})
        self.assertEqual(control.manual_action_source(self.path,value,110),'programmatic')
        self.assertEqual(control.manual_action_source(self.path,dict(value,target='openvpn:1_2'),110),'unknown')
        self.assertEqual(control.manual_action_source(self.path,value,200),'unknown')




class IntegrityGateStartTests(unittest.TestCase):
    """BH-04: integrity mode no-auto/stopped -> Start refused with INTEGRITY-AUTO-BLOCKED, no intent queued."""
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory();self.addCleanup(self.directory.cleanup)
        self.path=Path(self.directory.name)
        for name in ('RUNTIME','PERSIST'):
            item=patch.object(control,name,self.path);item.start();self.addCleanup(item.stop)

    def report(self,value):
        import json
        (self.path/'integrity.json').write_text(value if isinstance(value,str) else json.dumps(value))

    def test_blocker_by_mode(self):
        self.assertIsNone(control.integrity_blocker())
        for mode in ('no-auto','stopped'):
            self.report({'code':'INTEGRITY-TOOL-MISSING','mode':mode})
            self.assertEqual(control.integrity_blocker(),'INTEGRITY-AUTO-BLOCKED')
        # a12-33 N3 (owner 15.11.2026): INTEGRITY-UNVERIFIED (no manifest, no pristine copy) is mode normal: «not verified», Auto NOT blocked
        for value in ({'mode':'normal'},{'code':'INTEGRITY-UNVERIFIED','mode':'normal'},{'mode':'no-c'},{'mode':'python'},'{bad',[1]):
            self.report(value);self.assertIsNone(control.integrity_blocker(),value)

    def test_start_refused_before_any_diagnostics_and_nothing_written(self):
        self.report({'code':'INTEGRITY-TOOL-MISSING','mode':'no-auto'})
        with control.control_lock(self.path):revision=control.revision_locked(self.path)
        with patch('speed_pause.public',return_value={'active':False}),patch.object(native,'Linux') as linux:
            reply=control.start(revision,request_source='manual')
            linux.assert_not_called()
        self.assertEqual(reply,{'accepted':False,'blockers':['INTEGRITY-AUTO-BLOCKED']})
        self.assertFalse((self.path/'auto-control.json').exists())
        self.assertFalse((self.path/'pair-auto-control.json').exists())


class ServiceAutoGateStartTests(unittest.TestCase):
    """Owner decision 07.11.2026 15:10: the init runs the monitor but no Auto supervisor with option enabled != 1 and
    writes service-auto.json (SERVICE-AUTO-OFF): Start is refused with that code, nothing queued."""
    setUp=IntegrityGateStartTests.setUp
    report=IntegrityGateStartTests.report

    def gate(self,value):
        import json
        (self.path/'service-auto.json').write_text(value if isinstance(value,str) else json.dumps(value))

    def test_blocker_by_code(self):
        self.assertIsNone(control.service_auto_blocker())
        self.gate({'code':'SERVICE-AUTO-OFF','time':1})
        self.assertEqual(control.service_auto_blocker(),'SERVICE-AUTO-OFF')
        for value in ({'code':'OTHER'},{},'{bad',[1],'null'):
            self.gate(value);self.assertIsNone(control.service_auto_blocker(),value)

    def test_service_auto_off_refuses_start_and_writes_nothing(self):
        self.gate({'code':'SERVICE-AUTO-OFF','time':1})
        with control.control_lock(self.path):revision=control.revision_locked(self.path)
        for source in ('manual','programmatic'):
            with patch('speed_pause.public',return_value={'active':False}),patch.object(native,'Linux') as linux:
                reply=control.start(revision,request_source=source)
                linux.assert_not_called()
            self.assertEqual(reply,{'accepted':False,'blockers':['SERVICE-AUTO-OFF']},source)
        self.assertFalse((self.path/'auto-control.json').exists())
        self.assertFalse((self.path/'pair-auto-control.json').exists())
        self.assertFalse((self.path/'auto-resume.json').exists())

    def test_integrity_code_is_reported_first(self):
        self.gate({'code':'SERVICE-AUTO-OFF'});self.report({'mode':'no-auto'})
        with control.control_lock(self.path):revision=control.revision_locked(self.path)
        with patch('speed_pause.public',return_value={'active':False}):
            self.assertEqual(control.start(revision,request_source='manual')['blockers'],['INTEGRITY-AUTO-BLOCKED'])


class OwnVpnGateStartTests(unittest.TestCase):
    """Fable a1279 H2 (owner rule: Auto and «Наш VPN» never together): while the own VPN module runs VPN (mode.json on / enabling /
    restoring) Start is refused with VPN-OWN-176, nothing queued; off / no file: no blocker; damaged / unknown: closed (a1280 M1)."""
    setUp=IntegrityGateStartTests.setUp

    def own(self,value):
        import json
        p=self.path/'own-mode.json'
        p.write_text(value if isinstance(value,str) else json.dumps(value))
        return str(p)

    def test_blocker_by_mode(self):
        self.assertIsNone(control.own_vpn_blocker(str(self.path/'missing.json')))
        for mode in ('on','enabling','restoring'):
            self.assertEqual(control.own_vpn_blocker(self.own({'mode':mode})),'OWN-AUTO-REFUSED',mode)
        self.assertIsNone(control.own_vpn_blocker(self.own({'mode':'off'})))
        # Fable a1280 M1: what the module calls `unknown` (its kill switch stays) keeps the lock closed
        for value in ('','{"mode":"o','{bad','null','{}','[1]','{"mode":"frozen"}','{"mode":"ON"}','{"mode":null}','"off"'):
            self.assertEqual(control.own_vpn_blocker(self.own(value)),'OWN-AUTO-REFUSED',value)
        (self.path/'own-mode.json').write_bytes(b'\xff\xfe{')
        self.assertEqual(control.own_vpn_blocker(str(self.path/'own-mode.json')),'OWN-AUTO-REFUSED')
        self.assertEqual(control.own_vpn_blocker(str(self.path)),'OWN-AUTO-REFUSED')  # cannot be read at all

    def test_a81_10_one_truth_table_with_the_takeover_marks(self):
        """A81-10 + the open item: a missing mode.json is off only without a takeover mark next to it; agent.own_vpn_owns_tunnels answers
        from the same table (a damaged file is the module's side, never «not ours»)."""
        own=self.path/'mode.json'
        self.assertEqual(control.own_vpn_state(str(own)),'off')
        self.assertIsNone(control.own_vpn_blocker(str(own)))
        for mark in control.OWN_MARKS:
            p=self.path/mark;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('x')
            self.assertEqual(control.own_vpn_state(str(own)),'unknown',mark)
            self.assertEqual(control.own_vpn_blocker(str(own)),'OWN-AUTO-REFUSED',mark)
            own.write_text('{"mode":"off"}');self.assertEqual(control.own_vpn_state(str(own)),'off',mark);own.unlink()
            p.unlink()
        for text,want in (('{"mode":"on"}','on'),('{"mode":"enabling"}','enabling'),('{"mode":"restoring"}','restoring'),('{dam','unknown'),
                          ('','unknown'),('[1]','unknown'),('{"mode":"x"}','unknown')):
            own.write_text(text)
            self.assertEqual(control.own_vpn_state(str(own)),want,text)
            with patch.object(agent,'OWN_MODE_FILE',str(own)):
                self.assertEqual(agent.own_vpn_owns_tunnels(),want!='off',text)
        own.unlink()
        with patch.object(agent,'OWN_MODE_FILE',str(own)):
            self.assertFalse(agent.own_vpn_owns_tunnels())
            (self.path/'gl-backup.2.json').write_text('{}')
            self.assertTrue(agent.own_vpn_owns_tunnels())

    def test_pair_request_asks_the_lock_again(self):
        # Fable a1280 M2: «Наш VPN» came on during the preflight - under the control lock, at its start and right before the write
        import pair_auto
        path=self.path/'own-mode.json'
        with control.control_lock(self.path):revision=control.revision_locked(self.path)
        intent=pair_auto.intent
        def late():
            path.write_text('{"mode":"enabling"}');return intent()
        refused={'accepted':False,'blockers':['OWN-AUTO-REFUSED']}
        with patch.object(control,'OWN_MODE',str(path)),patch('speed_pause.public',return_value={'active':False}),\
                patch.object(agent,'RUNTIME',self.path),patch.object(agent,'PERSIST',self.path),\
                patch.object(pair_auto,'paths',return_value=(self.path/'pair-auto-control.json',self.path/'pair-auto-state.json')),\
                patch.object(pair_auto,'read_state',return_value={}):
            with patch.object(pair_auto,'intent',side_effect=late):
                self.assertEqual(pair_auto.request(revision,request_source='manual'),refused)
            with patch.object(pair_auto,'intent',side_effect=AssertionError('asked first')):
                self.assertEqual(pair_auto.request(revision,request_source='manual'),refused)
            self.assertFalse((self.path/'pair-auto-control.json').exists())
            self.assertFalse((self.path/'auto-resume.json').exists())
            path.unlink()
            with patch.object(pair_auto,'intent',return_value={}),patch('boot_resume.remember'):
                self.assertTrue(pair_auto.request(revision,request_source='manual')['accepted'])

    def test_a81_09_pair_request_claims_too(self):
        import pair_auto
        own=self.path/'own-mode.json'
        with control.control_lock(self.path):revision=control.revision_locked(self.path)
        real=control.atomic_json
        def write(path,value):
            real(path,value)
            if Path(path).name=='auto-claim.json':own.write_text('{"mode":"enabling"}')
        with patch.object(control,'OWN_MODE',str(own)),patch('speed_pause.public',return_value={'active':False}),                patch.object(agent,'RUNTIME',self.path),patch.object(agent,'PERSIST',self.path),                patch.object(pair_auto,'paths',return_value=(self.path/'pair-auto-control.json',self.path/'pair-auto-state.json')),                patch.object(pair_auto,'read_state',return_value={}),patch.object(pair_auto,'intent',return_value={}),                patch.object(control,'atomic_json',side_effect=write):
            self.assertEqual(pair_auto.request(revision,request_source='manual'),{'accepted':False,'blockers':['OWN-AUTO-REFUSED']})
        self.assertFalse((self.path/'pair-auto-control.json').exists())
        self.assertFalse((self.path/'auto-claim.json').exists())

    def test_own_vpn_refuses_start_and_writes_nothing(self):
        path=self.own({'mode':'on'})
        with control.control_lock(self.path):revision=control.revision_locked(self.path)
        with patch.object(control,'OWN_MODE',path),patch('speed_pause.public',return_value={'active':False}),patch.object(native,'Linux') as linux:
            reply=control.start(revision,request_source='manual')
            linux.assert_not_called()
        self.assertEqual(reply,{'accepted':False,'blockers':['OWN-AUTO-REFUSED']})
        self.assertFalse((self.path/'auto-control.json').exists())
        self.assertFalse((self.path/'pair-auto-control.json').exists())


if __name__ == '__main__':
    unittest.main()
