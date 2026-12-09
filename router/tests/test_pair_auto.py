import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'files/usr/lib/homensai-vpn'))
import agent
import auto_control
import native_switch as native
import native_proof
import pair_auto as pair


class Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        root=Path(self.temp.name);self.runtime=root/'run';self.persist=root/'persist'
        self.runtime.mkdir();self.persist.mkdir()
        for module in (agent,auto_control,native):
            for name,value in (('RUNTIME',self.runtime),('PERSIST',self.persist)):
                if hasattr(module,name):
                    p=patch.object(module,name,value);p.start();self.addCleanup(p.stop)
        self.revision=auto_control.current_revision()
        self.state=dict(id='a'*32,phase='RUNNING',owned=['wgclient1'],
            before_flags={'wgclient1':'1','ovpnclient1':'0'},network_identity='b'*64,
            protected={},process_bindings=None,order=['a','b'],policy_hash='c'*64,revision=self.revision)

    def test_pair_start_source_is_preserved_and_duplicate_cannot_relabel(self):
        self.assertTrue(pair.request(self.revision,request_source='test')['accepted'])
        self.assertEqual(pair.intent()['request_source'],'test')
        self.assertTrue(pair.request(self.revision,request_source='manual')['already_requested'])
        self.assertEqual(pair.intent()['request_source'],'test')
        self.assertEqual(auto_control.public_status()['activation_source'],'test')

    def test_retry_budget_is_rolling_and_survives_a_new_session(self):
        events=[100,200,300]
        kept,allowed=pair.budget(events,400)
        self.assertEqual(kept,events);self.assertFalse(allowed)
        self.assertEqual(pair.budget(events,1000),([100,200,300],True),'100 stops counting; the ledger keeps it for the flap damping')
        self.assertEqual(pair.budget([401],400)[0],[400],'a future attempt (clock stepped back) counts as now');
        for bad in ([True],[float('nan')],None,[-1]):
            with self.assertRaises(ValueError):pair.budget(bad,400)

    def test_custom_window_preserves_attempts_for_later_policy_changes(self):
        events=[100,400,850];retained,allowed=pair.budget(events,1000,window=300,limit=2)
        self.assertEqual(retained,[100,400,850]);self.assertTrue(allowed)
        retained,allowed=pair.budget(retained,1000,window=900,limit=2)
        self.assertEqual(retained,[100,400,850]);self.assertFalse(allowed)
        self.assertTrue(pair.budget(retained,1000,window=900,limit=3)[1])
        for window,limit in ((59,3),(901,3),(900,0),(900,11),(True,3)):
            with self.assertRaises(ValueError):pair.budget(events,1000,window=window,limit=limit)

    def test_automatic_switch_uses_custom_attempt_policy_without_erasing_history(self):
        pair.request(self.revision);self.state['id']=pair.intent()['id'];pair.save(self.state)
        selection={'source':{'id':'a'},'target':{'id':'b'},'vendor_identity':'d'*64}
        backend=Mock();backend.diagnostic.return_value=([],selection);backend.order.return_value=(self.state['order'],self.state['policy_hash'])
        agent.atomic_json(self.persist/'pair-auto-budget.json',{'events':[9800,9900]})
        settings={'pair_auto_mode':pair.MODE,'recovery_attempt_limit':'2','recovery_attempt_window':'5','failure_model':'consecutive','recovery_return_policy':'healthy_primary',
                  'recovery_flap_limit':'2','recovery_flap_window':'5'}
        with patch.object(native,'journal_read',return_value={}),patch.object(pair,'network',return_value=[]),patch.object(pair,'normalized_network',return_value=self.state['network_identity']),patch.object(pair,'configs',return_value={}),patch('failover_plan.streak',return_value=True),patch('failure_diagnosis.diagnose',return_value={'suppress_switch':False}),patch.object(native,'publish'),patch.object(native,'attempt',side_effect=lambda *args,**kwargs:kwargs['on_dispatch']())as attempt,patch.object(pair,'configure_lease',return_value=20000):
            # The cooldown spacing still applies; the attempt count no longer blocks leaving a failed primary
            # (flap damping, test_flap_damping.py): it lengthens the hold before the return instead.
            with patch.object(pair.time,'time',return_value=9950):pair.tick(backend,settings,self.revision)
            attempt.assert_not_called()
            with patch.object(pair.time,'time',return_value=10000):pair.tick(backend,settings,self.revision)
            attempt.assert_called_once()
        self.assertEqual(agent.read_json(self.persist/'pair-auto-budget.json')['events'],[9800,9900,10000])
        self.assertEqual(pair.ledger_hold(settings,10000),480,'3 failovers in the 5-minute window, limit 2: 120 s (default since 03.11.2026) doubled twice')
        self.assertEqual(pair.ledger_hold(settings,10101),240,'9800 aged out of the custom window')

    def test_duplicate_start_is_idempotent_and_stop_revision_fences_it(self):
        first=pair.request(self.revision);saved=pair.intent()
        second=pair.request(self.revision)
        self.assertTrue(first['accepted']);self.assertTrue(second['already_requested'])
        self.assertEqual(pair.intent(),saved)
        new=auto_control.current_revision(rotate=True)
        self.assertFalse(pair.request(self.revision)['accepted'])
        with auto_control.control_lock():pair.stop_locked(new)
        self.assertIsNone(pair.public_intent())

    def test_display_phase_covers_queue_start_cleanup_and_terminal_failure(self):
        self.assertIsNone(pair.public_phase())
        pair.request(self.revision)
        self.assertEqual(pair.public_phase(),'STARTING')
        self.state.update(id=pair.intent()['id'],phase='STARTING')
        pair.save(self.state)
        self.assertEqual(pair.public_phase(),'STARTING')
        self.state['phase']='RUNNING';pair.save(self.state)
        self.assertEqual(pair.public_phase(),'RUNNING')
        with auto_control.control_lock():pair.stop_locked(self.revision)
        self.assertEqual(pair.public_phase(),'STOPPING')
        self.state['phase']='STOPPED';pair.save(self.state)
        self.assertEqual(pair.public_phase(),'STOPPED')
        pair.request(self.revision)
        self.assertEqual(pair.public_phase(),'STARTING')
        self.state.update(id=pair.intent()['id'],phase='FAILED');pair.save(self.state)
        self.assertEqual(pair.public_phase(),'FAILED')

    def test_unrecovered_owned_profiles_refuse_new_start(self):
        pair.save(self.state)
        self.assertIn('PAIR-RECOVERY-REQUIRED',pair.request(self.revision)['blockers'])

    def test_failed_start_stop_status_keeps_latest_request_timestamp(self):
        pair.request(self.revision)
        started=auto_control.public_status()
        self.assertEqual(started['requested'],'on')
        self.state.update(id=pair.intent()['id'],phase='STOPPED');pair.save(self.state)
        with auto_control.control_lock():pair.stop_locked(self.revision)
        stopped=auto_control.public_status()
        self.assertEqual(stopped['requested'],'off')
        self.assertEqual(stopped['pair_phase'],'STOPPED')
        self.assertGreaterEqual(stopped['requested_at'],started['requested_at'])
        self.assertEqual(stopped['requested_at'],pair.intent()['time'])

    def test_corrupt_state_never_becomes_fresh_start(self):
        pair.paths()[1].write_text('{"data":{},"sha256":"wrong"}')
        self.assertFalse(pair.request(self.revision)['accepted'])
        self.assertEqual(pair.paths()[1].read_text(),'{"data":{},"sha256":"wrong"}')

    def test_nested_invalid_ownership_refuses_even_with_valid_checksum(self):
        state=copy.deepcopy(self.state);state['owned']=[{}]
        pair.save(state)
        with self.assertRaisesRegex(ValueError,'PAIR-STATE-UNVERIFIED'):pair.read_state()

    def test_profile_identity_ignores_only_owned_disabled_flags(self):
        rows=[{'.name':'wgclient1','disabled':'1','config':'peer_1'},{'.name':'lan','ipaddr':'192.0.2.1'}]
        changed=copy.deepcopy(rows);changed[0]['disabled']='0'
        self.assertEqual(pair.normalized_network(rows),pair.normalized_network(changed))
        changed[0]['config']='peer_2'
        self.assertNotEqual(pair.normalized_network(rows),pair.normalized_network(changed))
        changed=copy.deepcopy(rows);changed[1]['ipaddr']='192.0.2.2'
        self.assertNotEqual(pair.normalized_network(rows),pair.normalized_network(changed))

    def test_external_policy_is_never_overwritten_by_stop(self):
        backend=Mock();backend.order.return_value=(['external','b'],'c'*64)
        with patch.object(native,'journal_read',return_value={}),patch.object(native,'command')as command:
            with self.assertRaisesRegex(ValueError,'PAIR-EXTERNAL-POLICY-CHANGE'):pair.cleanup(backend,self.state)
            command.assert_not_called();backend.unguard.assert_not_called()

    def test_stop_on_unhealthy_primary_holds_reserve_and_never_stops_profiles(self):
        backend=Mock()
        with patch.object(native,'journal_read',return_value={'phase':'COMMITTED'}),patch.object(native,'finish_committed',return_value=False),patch.object(native,'command')as command:
            self.assertFalse(pair.cleanup(backend,self.state))
            self.assertEqual(pair.read_state()['phase'],'HELD')
            command.assert_not_called()

    def test_external_network_change_never_dispatches_ifdown(self):
        backend=Mock();backend.order.return_value=(self.state['order'],self.state['policy_hash'])
        with patch.object(native,'journal_read',return_value={}),patch.object(pair,'network',return_value=[{'.name':'external'}]),patch.object(native,'command')as command:
            with self.assertRaisesRegex(ValueError,'PAIR-EXTERNAL-NETWORK-CHANGE'):pair.cleanup(backend,self.state)
            command.assert_not_called()

    def test_restart_never_resumes_previous_intent(self):
        pair.request(self.revision);pair.save(self.state)
        with patch.object(pair,'cleanup')as cleanup:
            pair.recover(Mock())
        cleanup.assert_called_once();self.assertIsNone(pair.public_intent())

    def test_router_proof_never_matches_hosted_or_external(self):
        proof={'proof_scope':native_proof.ROUTER}
        for other in ({},{'proof_scope':native_proof.HOSTED}):
            self.assertFalse(native_proof.matches(proof,other))
            self.assertFalse(native_proof.matches(other,proof))
        with self.assertRaises(ValueError):native_proof.requested({'native_proof_scope':native_proof.ROUTER})
        self.assertEqual(native_proof.requested({'native_proof_scope':native_proof.ROUTER,'pair_auto_mode':pair.MODE}),pair.MODE)

    def test_observer_does_not_consume_an_attempt_or_claim_lan_certificate(self):
        self.state['id']=pair.request(self.revision)and pair.intent()['id'];pair.save(self.state)
        selection={'source':{'id':'a'},'target':{'id':'b'},'vendor_identity':'d'*64}
        backend=Mock();backend.diagnostic.return_value=([],selection)
        backend.order.return_value=(self.state['order'],self.state['policy_hash'])
        with patch.object(native,'journal_read',return_value={}),patch.object(pair,'network',return_value=[]),patch.object(pair,'normalized_network',return_value=self.state['network_identity']),patch.object(pair,'configs',return_value={}),patch('failover_plan.streak',return_value=False),patch('failure_diagnosis.diagnose',return_value={'suppress_switch':False}),patch.object(native,'publish')as publish,patch.object(native,'attempt')as attempt:
            self.assertTrue(pair.tick(backend,{'pair_auto_mode':pair.MODE,'failure_model':'consecutive','recovery_return_policy':'healthy_primary'},self.revision))
        attempt.assert_not_called();status=publish.call_args.args[0]
        self.assertEqual(status['state'],'OBSERVING');self.assertFalse(status['certified'])
        self.assertFalse(status['external_lan_verified']);self.assertTrue(status['readiness_verified'])
        self.assertFalse((self.persist/'pair-auto-budget.json').exists())

    def test_profile_ownership_is_durable_before_each_activation(self):
        request={'id':'a'*32,'revision':self.revision}
        selection={'source':{'id':'wireguard:peer_1','interface':'wgclient1'},'target':{'id':'openvpn:1_1','interface':'ovpnclient1'},
                   'source_rule':'a','target_rule':'b','direction':'first','process_bindings':None,'order':['a','b'],'hash':'c'*64}
        rows=[{'.name':k,'proto':v,'auto':'0','disabled':'1','config':'selected'}for k,v in pair.INTERFACES.items()]
        changed=[]
        def write(state,interface,value,revision):
            durable=pair.read_state()
            self.assertIn(interface,durable['owned']);self.assertEqual(durable['phase'],'STARTING')
            self.assertEqual(value,'0');changed.append(interface)
        backend=Mock();backend.devices.return_value=['wgclient1','ovpnclient1']
        with patch.object(pair,'preflight',return_value=selection),patch.object(pair,'network',return_value=rows),patch.object(pair,'configs',return_value={}),patch.object(pair,'quiet'),patch.object(pair,'set_disabled',side_effect=write),patch.object(native,'forward_dispatch')as dispatch:
            state=pair.begin(backend,{},request)
        self.assertEqual(changed,['wgclient1','ovpnclient1']);self.assertEqual(state['phase'],'RUNNING')
        self.assertEqual(dispatch.call_count,2)
        self.assertEqual([call.args[0] for call in dispatch.call_args_list],
                         [['ifup','-w','wgclient1'],['ifup','-w','ovpnclient1']])

    def test_stop_between_profile_starts_prevents_second_activation(self):
        request={'id':'a'*32,'revision':self.revision}
        selection={'source':{'id':'wireguard:peer_1','interface':'wgclient1'},'target':{'id':'openvpn:1_1','interface':'ovpnclient1'},
                   'source_rule':'a','target_rule':'b','direction':'first','process_bindings':None,'order':['a','b'],'hash':'c'*64}
        rows=[{'.name':k,'proto':v,'auto':'0','disabled':'1','config':'selected'}for k,v in pair.INTERFACES.items()]
        backend=Mock()
        with patch.object(pair,'preflight',return_value=selection),patch.object(pair,'network',return_value=rows),patch.object(pair,'configs',return_value={}),patch.object(pair,'quiet'),patch.object(pair,'set_disabled')as write,patch.object(native,'forward_dispatch',side_effect=lambda *a,**k:auto_control.current_revision(rotate=True)):
            with self.assertRaisesRegex(native.Refused,'CLIENT-STOP'):pair.begin(backend,{},request)
        self.assertEqual(write.call_count,1);self.assertEqual(pair.read_state()['owned'],['wgclient1'])

    def test_attempt_limit_never_blocks_failover_and_ledger_rolls_without_reset(self):
        request=pair.request(self.revision);self.state['id']=pair.intent()['id'];pair.save(self.state)
        selection={'source':{'id':'a'},'target':{'id':'b'},'vendor_identity':'d'*64}
        backend=Mock();backend.diagnostic.return_value=([],selection)
        backend.order.return_value=(self.state['order'],self.state['policy_hash'])
        with patch.object(native,'journal_read',return_value={}),patch.object(pair,'network',return_value=[]),patch.object(pair,'normalized_network',return_value=self.state['network_identity']),patch.object(pair,'configs',return_value={}),patch('failover_plan.streak',return_value=True),patch('failure_diagnosis.diagnose',return_value={'suppress_switch':False}),patch.object(native,'publish'),patch.object(native,'attempt',side_effect=lambda *args,**kwargs:kwargs['on_dispatch']())as attempt,patch.object(pair,'configure_lease',return_value=20000):
            for stamp in (10000,10300,10600,10900,10901):
                with patch.object(pair.time,'time',return_value=stamp):pair.tick(backend,{'pair_auto_mode':pair.MODE,'failure_model':'consecutive','recovery_return_policy':'healthy_primary'},self.revision)
        # Every failover is made (the count no longer blocks it); the cooldown spacing still refuses 10901.
        # At the exact window boundary the oldest attempt stops counting; the ledger keeps it for the flap damping.
        self.assertEqual(attempt.call_count,4)
        ledger=json.loads((self.persist/'pair-auto-budget.json').read_text())
        self.assertEqual(ledger['events'],[10000,10300,10600,10900])
        self.assertTrue(pair.budget(ledger['events'],10900+1,900,4)[1],'10000 no longer counts against the rate limit')

    def test_daemon_cli_and_imported_helpers_share_refused_and_stop(self):
        import subprocess
        root=Path(pair.__file__).parent
        code="""import sys,types,pathlib
sys.path.insert(0,sys.argv[1]);path=pathlib.Path(sys.argv[1])/'native_switch.py'
module=types.ModuleType('__main__');module.__file__=str(path);sys.modules['__main__']=module
sys.argv=[str(path),'invalid']
try:exec(compile(path.read_text(),str(path),'exec'),module.__dict__)
except SystemExit:pass
import native_switch,pair_auto
assert native_switch is module
module.STOP=True
try:pair_auto.require_running('invalid')
except module.Refused:pass
else:raise AssertionError('CLI/helper exceptions diverged')
"""
        result=subprocess.run([sys.executable,'-c',code,str(root)],capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)

    def stopped_reserve(self,disabled='0',up=False,pending=False):
        """Running pair whose reserve client is enabled but not connected."""
        pair.request(self.revision);self.state.update(id=pair.intent()['id'],owned=[],started=1.0);pair.save(self.state)
        rows=[{'.name':'wgclient1','disabled':'0'},{'.name':'ovpnclient1','disabled':disabled}]
        status={'wgclient1':{'up':True},'ovpnclient1':{'up':up,'pending':pending,'available':True}}
        def ubus(args,timeout=5):return json.dumps(status[args[2].rsplit('.',1)[1]]).encode()
        backend=Mock();backend.devices.return_value=['wgclient1','ovpnclient1']
        backend.diagnostic.return_value=(['PROFILE-IDENTITY-CHANGED'],None)
        return backend,rows,ubus

    def tick_at(self,backend,rows,ubus,stamp,journal=None):
        with patch.object(native,'journal_read',return_value=journal or {}),patch.object(pair,'network',return_value=rows),patch.object(pair,'normalized_network',return_value=self.state['network_identity']),patch.object(pair,'configs',return_value={}),patch.object(native,'command',side_effect=ubus),patch.object(native,'publish')as publish,patch.object(native,'forward_dispatch')as dispatch,patch.object(pair,'quiet')as quiet,patch.object(pair.time,'time',return_value=stamp):
            pair.tick(backend,{'pair_auto_mode':pair.MODE,'failure_model':'consecutive','recovery_return_policy':'healthy_primary'},self.revision)
        return dispatch,publish,quiet

    def test_enabled_but_stopped_reserve_is_started_instead_of_blocking_the_pair(self):
        backend,rows,ubus=self.stopped_reserve()
        dispatch,publish,quiet=self.tick_at(backend,rows,ubus,10000)
        dispatch.assert_called_once_with(['ifup','-w','ovpnclient1'],self.revision,timeout=20)
        quiet.assert_called_once_with(45,self.revision)
        backend.diagnostic.assert_not_called()
        backend.guard.assert_called_once_with(['wgclient1','ovpnclient1'],control_revision=self.revision)
        self.assertEqual(pair.read_state()['owned'],['ovpnclient1'])
        self.assertEqual(pair.read_state()['phase'],'RUNNING')

    def test_stopped_client_attempts_are_paused_and_bounded_then_recover_with_time(self):
        backend,rows,ubus=self.stopped_reserve()
        started=[]
        for stamp in (10000,10050,10121,10242,10363,10484,10901):
            dispatch,_,_=self.tick_at(backend,rows,ubus,stamp)
            if dispatch.called:started.append(stamp)
        # 10050 waits for the pause; 10484 hits the four-per-window limit;
        # the 10000 attempt leaves the 900 s window before 10901.
        self.assertEqual(started,[10000,10121,10242,10363,10901])

    def test_operator_disabled_or_connecting_client_is_never_started(self):
        for kwargs in ({'disabled':'1'},{'pending':True},{'up':True}):
            with self.subTest(kwargs):
                (self.runtime/'pair-revive.json').unlink(missing_ok=True)
                backend,rows,ubus=self.stopped_reserve(**kwargs)
                dispatch,_,_=self.tick_at(backend,rows,ubus,10000)
                dispatch.assert_not_called();backend.diagnostic.assert_called_once()

    def test_unconnected_reserve_is_waiting_during_start_window_then_a_real_blocker(self):
        backend,rows,ubus=self.stopped_reserve(up=True)
        backend.diagnostic.return_value=(['RESERVE-NOT-CONNECTED'],None)
        for started,expected in ((9950,'ARMED'),(1.0,'BLOCKED')):
            self.state['started']=started;pair.save(self.state)
            _,publish,_=self.tick_at(backend,rows,ubus,10000)
            self.assertEqual(publish.call_args.args[0]['state'],expected)
            self.assertEqual(publish.call_args.args[0]['blockers'],['RESERVE-NOT-CONNECTED'])

    def test_stopped_client_is_not_started_during_a_transaction(self):
        backend,rows,ubus=self.stopped_reserve()
        dispatch,_,_=self.tick_at(backend,rows,ubus,10000,journal={'phase':'APPLYING'})
        dispatch.assert_not_called()

    def test_failed_client_start_neither_fails_nor_blocks_the_running_pair(self):
        import subprocess
        backend,rows,ubus=self.stopped_reserve()
        with patch.object(native,'journal_read',return_value={}),patch.object(pair,'network',return_value=rows),patch.object(pair,'normalized_network',return_value=self.state['network_identity']),patch.object(pair,'configs',return_value={}),patch.object(native,'command',side_effect=ubus),patch.object(native,'publish')as publish,patch.object(native,'forward_dispatch',side_effect=subprocess.CalledProcessError(1,'ifup')),patch.object(pair,'quiet')as quiet:
            self.assertTrue(pair.tick(backend,{'pair_auto_mode':pair.MODE,'failure_model':'consecutive','recovery_return_policy':'healthy_primary'},self.revision))
        publish.assert_not_called();quiet.assert_not_called()
        self.assertEqual(pair.read_state()['phase'],'RUNNING')

    def test_start_brings_up_an_enabled_but_stopped_client_and_a_stop_keeps_it(self):
        # Option A (07.11.2026): the client is owned (before_flags '0'); the owner's Stop leaves it up (StopKeepsVpn below).
        # Before, the Stop stopped it again ("restores it on Stop") and the LAN lost its tunnel.
        request={'id':'a'*32,'revision':self.revision}
        selection={'source':{'id':'wireguard:peer_1','interface':'wgclient1'},'target':{'id':'openvpn:1_1','interface':'ovpnclient1'},
                   'source_rule':'a','target_rule':'b','direction':'first','process_bindings':None,'order':['a','b'],'hash':'c'*64}
        rows=[{'.name':k,'proto':v,'auto':'0','disabled':'0','config':'selected'}for k,v in pair.INTERFACES.items()]
        status={'wgclient1':{'up':True},'ovpnclient1':{'up':False,'pending':False}}
        def ubus(args,timeout=5):return json.dumps(status[args[2].rsplit('.',1)[1]]).encode()
        backend=Mock();backend.devices.return_value=['wgclient1']
        with patch.object(pair,'preflight',return_value=selection),patch.object(pair,'network',return_value=rows),patch.object(pair,'configs',return_value={}),patch.object(pair,'quiet'),patch.object(pair,'set_disabled')as write,patch.object(native,'command',side_effect=ubus),patch.object(native,'forward_dispatch')as dispatch:
            state=pair.begin(backend,{},request)
        write.assert_not_called()
        self.assertEqual([call.args[0] for call in dispatch.call_args_list],[['ifup','-w','ovpnclient1']])
        self.assertEqual(state['owned'],['ovpnclient1']);self.assertEqual(state['before_flags']['ovpnclient1'],'0')
        self.assertEqual(pair.read_state()['owned'],['ovpnclient1'])
        backend.order.return_value=(['a','b'],'c'*64);status['ovpnclient1']['up']=True
        with patch.object(pair,'network',return_value=rows),patch.object(pair,'normalized_network',return_value=state['network_identity']),patch.object(pair,'configs',return_value={}),patch.object(native,'journal_read',return_value={}),patch.object(native,'command',side_effect=ubus)as command,patch.object(pair,'set_disabled')as write:
            self.assertTrue(pair.cleanup(backend,state,keep=True))
        self.assertNotIn(['ifdown','ovpnclient1'],[call.args[0] for call in command.call_args_list]);write.assert_not_called()
        self.assertEqual((pair.read_state()['owned'],pair.read_state()['clients_kept']),([],['ovpnclient1']))

    def test_vendor_exit_options_are_not_an_external_firewall_edit(self):
        base=b"config zone\n\toption name 'wan'\n\toption gl_wan_like '1'\nconfig zone\n\toption name 'ovpnclient2'\n"
        up=base+b"\toption gl_wan_like '1'\r\n\toption gl_bwa_managed '1'\n\toption gl_bwa_exit_id 'ovpnclient2'\n\toption gl_bwa_bridge_reject '0'\n"
        self.assertEqual(pair.config_digest('firewall',base),pair.config_digest('firewall',up))
        self.assertNotEqual(pair.config_digest('firewall',base),pair.config_digest('firewall',base+b"\toption src 'lan'\n"))
        self.assertNotEqual(pair.config_digest('firewall',base),pair.config_digest('firewall',base.replace(b'wan',b'lan')))
        self.assertNotEqual(pair.config_digest('network',base),pair.config_digest('network',up))

    def test_vendor_exit_options_count_outside_a_vpn_client_zone_or_with_a_foreign_value(self):
        # F-34: the four stock options are ignored only on the zone of a VPN client and only with stock values
        wan=b"config zone\n\toption name 'wan'\n\toption network 'wan wan6'\n\toption input 'REJECT'\n"
        own=b"config zone 'ovpnclient2'\n\toption name 'ovpnclient2'\n\toption network 'ovpnclient2'\n"
        exit_options=b"\toption gl_wan_like '1'\r\n\toption gl_bwa_managed '1'\n\toption gl_bwa_exit_id 'ovpnclient2'\n\toption gl_bwa_bridge_reject '0'\n"
        lan=b"config zone\n\toption name 'lan'\n\tlist network 'lan'\n\tlist network 'wgclient1'\n"
        base=wan+own+lan
        digest=lambda data:pair.config_digest('firewall',data)
        self.assertEqual(digest(base),digest(wan+own+exit_options+lan))
        self.assertEqual(digest(base),digest(wan+own+lan+exit_options))  # a zone listing the client in `list network`
        # the same option on the WAN zone is an external edit, whichever value it takes
        self.assertNotEqual(digest(base),digest(wan+b"\toption gl_bwa_bridge_reject '1'\n"+own+lan))
        self.assertNotEqual(digest(wan+b"\toption gl_bwa_bridge_reject '0'\n"+own+lan),digest(wan+b"\toption gl_bwa_bridge_reject '1'\n"+own+lan))
        self.assertNotEqual(digest(base),digest(wan+b"\toption gl_wan_like '1'\n"+own+lan))
        # a rule or forwarding section never carries them silently
        self.assertNotEqual(digest(base),digest(base+b"config rule\n\toption name 'x'\n\toption gl_bwa_managed '1'\n"))
        # R4-05 (night2 N3-regress 5): every valid header form ends the VPN zone - quoted type, a trailing comment, double
        # quotes, bare name - so a later foreign edit of the LAN zone is seen; an unparsable header is a section of its own too
        for header in (b"config 'zone' 'lan'\n",b"config zone 'lan' # LAN policy\n",b'config "zone" "lan"\n',b"config zone lan\n",
                       b"config zone 'lan' extra words\n",b"config\tzone\t'lan'\t#x\n"):
            with self.subTest(header=header):
                foreign=own+header+b"\tlist network 'lan'\n\toption gl_bwa_bridge_reject '%s'\n"
                self.assertNotEqual(digest(foreign%b'0'),digest(foreign%b'1'))
                self.assertNotEqual(digest(own+header+b"\tlist network 'lan'\n"),digest(foreign%b'1'))
        # the same forms still name the client's own zone
        for header in (b"config 'zone' 'ovpnclient2'\n",b"config zone 'ovpnclient2' # exit\n",b'config "zone" "ovpnclient2"\n',b"config zone ovpnclient2\n"):
            with self.subTest(header=header):
                self.assertEqual(digest(wan+header+lan),digest(wan+header+exit_options+lan))
        self.assertNotEqual(digest(base+b"config rule\n\toption name 'x'\n"),digest(base+b"config rule\n\toption name 'x'\n\toption gl_bwa_managed '1'\n"))
        # a value the stock client never writes counts even on the client's zone
        self.assertNotEqual(digest(base),digest(wan+own+b"\toption gl_bwa_managed 'yes'\n"+lan))
        self.assertNotEqual(digest(base),digest(wan+own+b"\toption gl_bwa_exit_id 'lan'\n"+lan))
        self.assertNotEqual(digest(base),digest(wan+own+b"\toption gl_bwa_exit_id ''\n"+lan))
        # the one-line form without quotes or with a trailing comment is not the stock form
        self.assertNotEqual(digest(base),digest(wan+own+b"\toption gl_wan_like 1\n"+lan))
        # the client's zone is still protected for every other option
        self.assertNotEqual(digest(base),digest(wan+own+b"\toption masq '1'\n"+lan))
        self.assertNotEqual(digest(wan+own+exit_options+lan),digest(wan+own.replace(b"'ovpnclient2'",b"'ovpnclient3'")+exit_options+lan))

    def test_stop_lets_ifdown_undo_the_firewall_edit_but_not_other_config_drift(self):
        self.state.update(owned=['ovpnclient1'],protected={'firewall':'a'*64,'dhcp':'b'*64})
        backend=Mock();backend.order.return_value=(self.state['order'],self.state['policy_hash'])
        with patch.object(native,'journal_read',return_value={}),patch.object(pair,'network',return_value=[]),patch.object(pair,'normalized_network',return_value=self.state['network_identity']),patch.object(pair,'configs',return_value={'firewall':'c'*64,'dhcp':'b'*64}),patch.object(native,'command')as command,patch.object(pair,'quiet'),patch.object(pair,'set_disabled')as write:
            self.assertTrue(pair.cleanup(backend,self.state))
            command.assert_called_once_with(['ifdown','ovpnclient1'],timeout=20);write.assert_called_once()
        # a running session again (on disk too: K11, a cleanup never writes over a record that finished meanwhile)
        self.state.update(phase='RUNNING',owned=['ovpnclient1']);pair.save(self.state)
        with patch.object(native,'journal_read',return_value={}),patch.object(pair,'network',return_value=[]),patch.object(pair,'normalized_network',return_value=self.state['network_identity']),patch.object(pair,'configs',return_value={'firewall':'a'*64,'dhcp':'d'*64}),patch.object(native,'command')as command,patch.object(pair,'quiet'):
            with self.assertRaisesRegex(ValueError,'PAIR-EXTERNAL-CONFIG-CHANGE'):pair.cleanup(backend,self.state)
            command.assert_not_called()

    def test_stopped_stock_leftover_clients_do_not_count_as_external_network_change(self):
        managed={'wgclient1':'wgclient','ovpnclient2':'ovpnclient'}
        net=[{'.name':'lan','ipaddr':'1'},{'.name':'ovpnclient1','disabled':'1'},{'.name':'wgclient1','disabled':'0'},{'.name':'ovpnclient2','disabled':'0'}]
        without=[net[0],net[2],net[3]]
        self.assertEqual(pair.normalized_network(net,managed),pair.normalized_network(without,managed))
        self.assertNotEqual(pair.normalized_network(net,managed),pair.normalized_network([net[0],net[1],net[2]],managed))
        self.assertNotEqual(pair.normalized_network([net[0],dict(net[1],disabled='0'),net[2],net[3]],managed),pair.normalized_network(without,managed))
        self.assertNotEqual(pair.normalized_network(net,managed),pair.normalized_network([dict(net[0],ipaddr='2')]+net[1:],managed))

    def test_stopped_stock_leftover_dnsmasq_sections_are_not_an_external_dhcp_edit(self):
        before=b"config dnsmasq 'lan'\n\toption port '53'\n\nconfig dnsmasq 'ovpnclient1'\n\toption port '4153'\n\toption disabled '1'\n\nconfig dnsmasq 'wgclient1'\n\toption port '4154'\n"
        after=b"config dnsmasq 'lan'\n\toption port '53'\n\nconfig dnsmasq 'wgclient1'\n\toption port '4154'\n"
        managed={'wgclient1':'wgclient','ovpnclient2':'ovpnclient'}
        self.assertEqual(pair.config_digest('dhcp',before,managed),pair.config_digest('dhcp',after,managed))
        self.assertNotEqual(pair.config_digest('dhcp',before.replace(b"'1'",b"'0'"),managed),pair.config_digest('dhcp',after,managed))
        self.assertNotEqual(pair.config_digest('dhcp',after+b"\nconfig dnsmasq 'ovpnclient2'\n\toption disabled '1'\n",managed),pair.config_digest('dhcp',after,managed))
        self.assertNotEqual(pair.config_digest('dhcp',after.replace(b'4154',b'4155'),managed),pair.config_digest('dhcp',after,managed))

    def held_session(self,code='PAIR-EXTERNAL-POLICY-CHANGE'):
        pair.request(self.revision);self.state.update(id=pair.intent()['id'],phase='HELD',owned=[],recovery_error=code,started=1.0);pair.save(self.state)
        with auto_control.control_lock():pair.stop_locked(self.revision)

    def test_start_hands_over_a_session_held_only_by_an_outside_change(self):
        self.held_session()
        with patch.object(native,'journal_read',return_value={'phase':'ROLLED-BACK'}):
            reply=pair.request(self.revision)
        self.assertTrue(reply['accepted']);self.assertNotIn('blockers',reply)
        saved=pair.read_state();self.assertEqual(saved['phase'],'STOPPED');self.assertEqual(saved['owned'],[])
        self.assertEqual(saved['operator_resolution']['reason'],'AUTOMATIC-EXTERNAL-CHANGE-READOPT');self.assertFalse(saved['operator_resolution']['old_flags_restored'])
        archives=list((self.persist/'session-recovery').glob('pair-'+self.state['id']+'-readopt-*.json'));self.assertEqual(len(archives),1)
        self.assertEqual(json.loads(archives[0].read_text())['data']['phase'],'HELD')

    def test_handover_never_applies_to_a_reserve_hold_unknown_codes_or_an_exhausted_budget(self):
        for code,journal,events in (('PAIR-EXTERNAL-POLICY-CHANGE',{'phase':'HELD-ON-RESERVE'},[]),('PAIR-STATE-UNVERIFIED',{'phase':'ROLLED-BACK'},[]),('PAIR-EXTERNAL-POLICY-CHANGE',{'phase':'ROLLED-BACK'},[9990,9991,9992])):
            with self.subTest(code=code,journal=journal,events=events):
                (self.runtime/'pair-readopt.json').unlink(missing_ok=True)
                for path in pair.paths():path.unlink(missing_ok=True)
                if events:agent.atomic_json(self.runtime/'pair-readopt.json',{'events':events})
                self.held_session(code)
                with patch.object(native,'journal_read',return_value=journal),patch.object(pair.time,'time',return_value=10000):
                    self.assertEqual(pair.request(self.revision)['blockers'],['PAIR-RECOVERY-REQUIRED'])
                self.assertEqual(pair.read_state()['phase'],'HELD')

    def test_running_session_adopts_a_change_made_outside_the_app_and_starts_again_by_itself(self):
        pair.request(self.revision);first=pair.intent()['id'];self.state.update(id=first,phase='RUNNING',owned=[],started=1.0);pair.save(self.state)
        backend=Mock();backend.order.return_value=(self.state['order'],self.state['policy_hash'])
        with patch.object(native,'journal_read',return_value={}),patch.object(pair,'network',return_value=[]),patch.object(pair,'normalized_network',return_value='f'*64),patch.object(pair,'configs',return_value={}),patch.object(native,'publish')as publish:
            self.assertTrue(pair.tick(backend,{'pair_auto_mode':pair.MODE,'failure_model':'consecutive','recovery_return_policy':'healthy_primary'},self.revision))
        self.assertEqual(pair.read_state()['phase'],'STOPPED')
        row=pair.intent();self.assertEqual(row['mode'],'on');self.assertNotEqual(row['id'],first);self.assertEqual(row['revision'],self.revision)
        self.assertEqual(publish.call_args.args[0]['reason'],'PAIR-READOPTED')
        # A persistent conflict is not retried forever: after the budget the ordinary held state returns.
        for _ in range(pair.READOPT_LIMIT+1):
            state=pair.read_state();pair.request(self.revision) if pair.intent().get('mode')!='on' else None
            state.update(id=pair.intent()['id'],phase='RUNNING',owned=[]);pair.save(state)
            with patch.object(native,'journal_read',return_value={}),patch.object(pair,'network',return_value=[]),patch.object(pair,'normalized_network',return_value='f'*64),patch.object(pair,'configs',return_value={}),patch.object(native,'publish'):
                pair.tick(backend,{'pair_auto_mode':pair.MODE,'failure_model':'consecutive','recovery_return_policy':'healthy_primary'},self.revision)
        self.assertEqual(pair.read_state()['phase'],'HELD');self.assertEqual(pair.read_state()['recovery_error'],'PAIR-EXTERNAL-NETWORK-CHANGE')

    def test_renaming_a_tunnel_does_not_change_the_policy_identity(self):
        a={'.name':'cfg0592bd','.anonymous':True,'.type':'rule','name':'Tunnel 4','via':'ovpnclient2','enabled':'1','tunnel_id':'4192'}
        b=dict(a,name='OpenVPN');c=dict(a,via='wgclient1')
        self.assertEqual(native.policy_order([a]),native.policy_order([b]));self.assertEqual(native.policy_hash([a]),native.policy_hash([b]))
        self.assertNotEqual(native.policy_hash([a]),native.policy_hash([c]))


    def test_failed_start_and_held_session_name_their_code_in_the_public_status(self):
        pair.request(self.revision);row=pair.intent();self.state.update(id=row['id'],phase='STOPPED');pair.save(self.state)
        self.assertIsNone(auto_control.public_status()['failure'])
        self.assertTrue(pair.fail_request(row,self.revision,ValueError('PAIR-EXTERNAL-POLICY-CHANGE')))
        failure=auto_control.public_status()['failure'];self.assertEqual(failure['code'],'PAIR-EXTERNAL-POLICY-CHANGE');self.assertGreater(failure['time'],0)
        for path in pair.paths():path.unlink(missing_ok=True)
        self.state.update(phase='HELD',recovery_error='PAIR-EXTERNAL-NETWORK-CHANGE',started=5.0);pair.save(self.state)
        self.assertEqual(auto_control.public_status()['failure']['code'],'PAIR-EXTERNAL-NETWORK-CHANGE')


    def test_failed_primary_with_reserve_already_first_keeps_auto_running(self):
        pair.request(self.revision);self.state['id']=pair.intent()['id'];pair.save(self.state)
        selection={'source':{'id':'a'},'target':{'id':'b'},'vendor_identity':'d'*64,'order':['t','s'],'source_rule':'s','target_rule':'t','direction':'first'}
        backend=Mock();backend.diagnostic.return_value=([],selection);backend.order.return_value=(self.state['order'],self.state['policy_hash'])
        with patch.object(native,'journal_read',return_value={}),patch.object(pair,'network',return_value=[]),patch.object(pair,'normalized_network',return_value=self.state['network_identity']),patch.object(pair,'configs',return_value={}),patch('failover_plan.streak',return_value=True),patch('failure_diagnosis.diagnose',return_value={'suppress_switch':False}),patch.object(native,'publish')as publish,patch.object(native,'attempt')as attempt:
            self.assertTrue(pair.tick(backend,{'pair_auto_mode':pair.MODE,'failure_model':'consecutive','recovery_return_policy':'healthy_primary'},self.revision))
        attempt.assert_not_called();self.assertEqual(publish.call_args.args[0]['reason'],'RESERVE-ALREADY-FIRST');self.assertEqual(pair.intent()['mode'],'on')



class StopKeepsVpn(unittest.TestCase):
    """Option A (owner 07.11.2026, MT3000 2.1.0-alpha10-1): a Stop turns the automation off and never leaves the LAN without
    a working VPN tunnel (pair.release_clients). Lua twin: tests/lua/test_stop_keeps_vpn.lua."""
    ROLES={'source_rule':'a','target_rule':'b','direction':'first','generic_rules':['a','b'],'source_id':'wireguard:peer_1','target_id':'openvpn:1_1'}
    PROFILES=[{'id':'wireguard:peer_1','interface':'wgclient1'},{'id':'openvpn:1_1','interface':'ovpnclient1'}]

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        root=Path(self.temp.name);self.runtime=root/'run';self.persist=root/'persist'
        self.runtime.mkdir();self.persist.mkdir()
        for module in (agent,auto_control,native):
            for name,value in (('RUNTIME',self.runtime),('PERSIST',self.persist)):
                if hasattr(module,name):
                    p=patch.object(module,name,value);p.start();self.addCleanup(p.stop)
        self.revision=auto_control.current_revision()
        self.state=dict(id='a'*32,phase='RUNNING',ran=True,owned=['wgclient1','ovpnclient1'],interfaces=dict(pair.INTERFACES),
            before_flags={'wgclient1':'0','ovpnclient1':'0'},network_identity='b'*64,protected={},process_bindings=None,
            order=['a','b'],policy_hash='c'*64,revision=self.revision,policy_roles=dict(self.ROLES))
        self.up={'wgclient1':True,'ovpnclient1':True}
        self.profiles=copy.deepcopy(self.PROFILES)
        self.backend=Mock();self.backend.order.return_value=(['a','b'],'c'*64)
        self.ifdown=[];self.flags=[];self.lines=[];self.identity='b'*64
        def command(args,timeout=5):
            if args[0]=='ifdown':self.ifdown.append(args[1]);self.up[args[1]]=False
            return b''
        def flag(state,interface,value,revision=None):self.flags.append((interface,value))
        for target,name,kwargs in ((native,'journal_read',dict(return_value={})),(native,'command',dict(side_effect=command)),
                                   (pair,'network',dict(return_value=[])),(pair,'normalized_network',dict(side_effect=lambda *a:self.identity)),
                                   (pair,'configs',dict(return_value={})),(pair,'quiet',dict()),(pair,'set_disabled',dict(side_effect=flag)),
                                   (pair,'interface_up',dict(side_effect=lambda name:self.up[name])),(pair,'_log',dict(side_effect=self.lines.append)),
                                   (agent,'inventory',dict(side_effect=lambda:{'profiles':copy.deepcopy(self.profiles)}))):
            p=patch.object(target,name,**kwargs);p.start();self.addCleanup(p.stop)

    def stop(self):
        return pair.cleanup(self.backend,self.state,keep=True)

    def test_stop_from_observing_keeps_both_tunnels_clears_ownership_and_removes_the_guard(self):
        self.assertTrue(self.stop())
        self.assertEqual(self.ifdown,[]);self.assertEqual(self.flags,[])
        saved=pair.read_state()
        self.assertEqual((saved['phase'],saved['owned'],saved['clients_kept']),('STOPPED',[],['wgclient1','ovpnclient1']))
        self.backend.unguard.assert_called_once_with()
        self.assertEqual(pair.stopped_status(saved,True)['clients_kept'],['wgclient1','ovpnclient1'])
        self.assertIs(pair.stopped_status(saved,True)['vpn_up'],True)

    def test_a_reserve_the_owner_had_disabled_goes_down_with_its_flag_while_the_primary_carries(self):
        self.state['before_flags']['ovpnclient1']='1'
        self.assertTrue(self.stop())
        self.assertEqual(self.ifdown,['ovpnclient1']);self.assertEqual(self.flags,[('ovpnclient1','1')])
        self.assertEqual(pair.read_state()['clients_kept'],['wgclient1'])

    def test_the_carrying_client_stays_up_even_when_the_owner_had_disabled_it(self):
        self.state['before_flags']={'wgclient1':'1','ovpnclient1':'1'}
        self.assertTrue(self.stop())
        self.assertEqual(self.ifdown,['ovpnclient1']);self.assertEqual(self.flags,[('ovpnclient1','1')],'the carrier keeps its 0')
        self.assertTrue(any(line.startswith('PAIR-STOP-KEPT-CARRYING: wgclient1') for line in self.lines),self.lines)

    def test_the_carrier_is_the_role_of_the_restored_order(self):
        roles=dict(self.ROLES,direction='last')   # the reserve rule 'b' carries in this policy
        self.state.update(policy_roles=roles,before_flags={'wgclient1':'1','ovpnclient1':'1'})
        self.assertEqual(pair.carrying_interface(self.backend,self.state),'ovpnclient1')
        self.assertTrue(self.stop());self.assertEqual(self.ifdown,['wgclient1'])

    def test_a_carrier_that_is_down_keeps_the_last_working_tunnel(self):
        self.state['before_flags']['ovpnclient1']='1';self.up['wgclient1']=False
        self.assertTrue(self.stop())
        self.assertEqual(self.ifdown,[]);self.assertEqual(pair.read_state()['clients_kept'],['wgclient1','ovpnclient1'])
        self.assertTrue(any(line.startswith('PAIR-STOP-KEPT-LAST-TUNNEL: ovpnclient1') for line in self.lines),self.lines)
        self.assertIs(pair.vpn_up(pair.read_state()),True)
        # both down: nothing works anyway, the disabled one returns to its flag
        self.up['ovpnclient1']=False;self.state.update(phase='RUNNING',owned=['wgclient1','ovpnclient1']);self.state.pop('clients_kept',None);pair.save(self.state)
        self.assertTrue(self.stop());self.assertEqual(self.ifdown,['ovpnclient1'])
        self.assertIs(pair.stopped_status(pair.read_state(),True)['vpn_up'],False)

    def test_an_unproven_carrier_keeps_every_client(self):
        self.state['before_flags']['ovpnclient1']='1'
        for case in ('order','roles','inventory'):
            with self.subTest(case=case):
                state=copy.deepcopy(self.state)
                if case=='order':self.backend.order.return_value=(['b','a'],'c'*64)
                if case=='roles':state.pop('policy_roles')
                if case=='inventory':self.profiles=[]
                self.assertIsNone(pair.carrying_interface(self.backend,state))
                self.assertEqual(pair.release_clients(state,None),['wgclient1','ovpnclient1'])
                self.assertEqual(self.ifdown,[])

    def test_an_outside_change_before_the_stop_refuses_before_any_action(self):
        self.state['before_flags']['ovpnclient1']='1';self.identity='d'*64
        with self.assertRaisesRegex(ValueError,'PAIR-EXTERNAL-NETWORK-CHANGE'):self.stop()
        self.assertEqual(self.ifdown,[]);self.backend.unguard.assert_not_called()
        self.identity='b'*64;self.state['phase']='RUNNING';pair.save(self.state)
        with patch.object(pair,'changed',return_value=True):
            with self.assertRaisesRegex(ValueError,'PAIR-EXTERNAL-CONFIG-CHANGE'):self.stop()
        self.assertEqual(self.ifdown,[]);self.backend.unguard.assert_not_called()

    def test_a_stop_on_the_reserve_with_a_dead_primary_waits_and_stops_nothing(self):
        self.up['wgclient1']=False
        with patch.object(native,'journal_read',return_value={'phase':'HELD-ON-RESERVE'}),patch.object(native,'finish_committed',return_value=False),patch.object(pair,'cleanup_hold',return_value=None),patch.object(pair,'boot_handover',return_value=False):
            self.assertFalse(self.stop())
        saved=pair.read_state()
        self.assertEqual(self.ifdown,[]);self.assertEqual((saved['phase'],saved['owned']),('HELD',['wgclient1','ovpnclient1']))
        self.backend.unguard.assert_not_called()

    def test_the_supervisor_stop_path_publishes_the_kept_clients_and_vpn_up(self):
        pair.save(self.state)
        with patch.object(native,'publish') as publish:
            self.assertTrue(pair.tick(self.backend,{'pair_auto_mode':pair.MODE},self.revision))
        value=publish.call_args.args[0]
        self.assertEqual((value['state'],value['original_restored'],value['clients_kept'],value['vpn_up']),('STOPPED',True,['wgclient1','ovpnclient1'],True))
        self.assertEqual(self.ifdown,[])

    def test_the_recovery_after_a_restart_follows_the_stop_rule(self):
        # R4 (owner decision 07.11.2026 "Stop = automation only", 08.11.2026): recover() releases the clients like the owner's
        # Stop; before, it stopped every owned client (ROADMAP Lua item 5). No owner marker here: no restart Start, no keep.
        self.state['before_flags']['ovpnclient1']='1';pair.save(self.state)
        self.assertTrue(pair.recover(self.backend))
        saved=pair.read_state()
        self.assertEqual(self.ifdown,['ovpnclient1'],'only the non-carrying client the owner had disabled')
        self.assertEqual(self.flags,[('ovpnclient1','1')])
        self.assertEqual((saved['phase'],saved['owned'],saved['clients_kept']),('STOPPED',[],['wgclient1']))
        self.assertNotIn('kept',saved);self.backend.unguard.assert_called_once_with()

    def test_the_recovery_never_leaves_the_lan_without_a_tunnel_and_refuses_after_an_outside_change(self):
        # the carrier down, the disabled reserve up: the last working tunnel stays (PAIR-STOP-KEPT-LAST-TUNNEL)
        self.state['before_flags']['ovpnclient1']='1';self.up['wgclient1']=False;pair.save(self.state)
        self.assertTrue(pair.recover(self.backend))
        self.assertEqual(self.ifdown,[]);self.assertEqual(pair.read_state()['clients_kept'],['wgclient1','ovpnclient1'])
        self.assertTrue(any(line.startswith('PAIR-STOP-KEPT-LAST-TUNNEL: ovpnclient1') for line in self.lines),self.lines)
        # an outside network change: nothing is touched, the honest code is published and the record is kept
        self.up['wgclient1']=True;self.state.update(phase='RUNNING',owned=['wgclient1','ovpnclient1']);self.state.pop('clients_kept',None)
        pair.save(self.state);self.identity='d'*64
        with patch.object(pair,'publish_failure') as failure:self.assertFalse(pair.recover(self.backend))
        self.assertEqual(str(failure.call_args.args[0]),'PAIR-EXTERNAL-NETWORK-CHANGE')
        self.assertEqual(self.ifdown,[]);self.assertEqual(pair.read_state()['owned'],['wgclient1','ovpnclient1'])

    def test_the_cleanup_of_a_failed_start_keeps_the_old_full_release(self):
        # only the cleanup of a failed Start (no keep) returns the clients that Start brought up
        self.state['phase']='STARTING'
        self.assertTrue(pair.cleanup(self.backend,self.state))
        self.assertEqual(self.ifdown,['ovpnclient1','wgclient1']);self.assertNotIn('clients_kept',pair.read_state())

    def failed_start(self,source):
        """Plug-cut test 09.11.2026 (MT3000 alpha12): the boot resume's Start failed and the full release of the failed Start took
        BOTH tunnels down. pair_auto.tick: a failed programmatic Start releases by the rule of an owner Stop (Lua twin:
        tests/lua/test_stop_keeps_vpn.lua)."""
        self.state.update(phase='STARTING',before_flags={'wgclient1':'1','ovpnclient1':'1'});pair.save(self.state)
        self.up['ovpnclient1']=False
        agent.atomic_json(pair.paths()[0],{'mode':'on','revision':self.revision,'time':__import__('time').time(),'id':'d'*32,'request_source':source})
        with patch.object(native,'publish'):  # the status file lives in the real /var/run (read-only in the CI container)
            self.assertTrue(pair.tick(self.backend,{'pair_auto_mode':pair.MODE},self.revision))
        self.assertEqual(pair.read_state()['phase'],'STOPPED')

    def test_a_failed_resume_start_keeps_the_carrying_tunnel_up(self):
        self.failed_start('programmatic')
        self.assertEqual(self.ifdown,['ovpnclient1']);self.assertTrue(self.up['wgclient1'],'the carrying primary is never stopped')

    def test_the_owner_own_failed_start_keeps_the_old_full_release(self):
        self.failed_start('manual')
        self.assertFalse(self.up['wgclient1'])

    def test_a_start_after_a_kept_stop_brings_nothing_up(self):
        self.assertTrue(self.stop())
        selection={'source':{'id':'wireguard:peer_1','interface':'wgclient1'},'target':{'id':'openvpn:1_1','interface':'ovpnclient1'},
                   'source_rule':'a','target_rule':'b','direction':'first','process_bindings':None,'order':['a','b'],'hash':'c'*64}
        rows=[{'.name':k,'proto':v,'auto':'0','disabled':'0','config':'selected'} for k,v in pair.INTERFACES.items()]
        status=lambda args,timeout=5:json.dumps({'up':self.up[args[2].rsplit('.',1)[1]],'pending':False}).encode()
        self.backend.devices.return_value=['wgclient1','ovpnclient1']
        with patch.object(pair,'preflight',return_value=selection),patch.object(pair,'network',return_value=rows),patch.object(native,'command',side_effect=status),patch.object(native,'forward_dispatch')as dispatch:
            state=pair.begin(self.backend,{},{'id':'e'*32,'revision':self.revision})
        dispatch.assert_not_called();self.assertEqual(self.flags,[])
        self.assertEqual((state['phase'],state['owned']),('RUNNING',[]));self.assertNotIn('clients_kept',state)

    def test_release_kept_follows_the_same_rule(self):
        self.state.update(phase='STOPPED',kept=['wgclient1','ovpnclient1'],kept_flags={'wgclient1':'0','ovpnclient1':'0'},kept_at=1.0)
        pair.release_kept(self.backend,self.state)
        saved=pair.read_state()
        self.assertEqual(self.ifdown,[]);self.assertEqual((saved['owned'],saved['clients_kept']),([],['wgclient1','ovpnclient1']))
        self.assertNotIn('kept',saved);self.backend.unguard.assert_called_once_with()
        self.state.update(phase='STOPPED',owned=['wgclient1','ovpnclient1'],kept=['wgclient1','ovpnclient1'],kept_flags={'wgclient1':'1','ovpnclient1':'1'},kept_at=1.0)
        self.state.pop('clients_kept')
        pair.release_kept(self.backend,self.state)
        self.assertEqual(self.ifdown,['ovpnclient1']);self.assertEqual(pair.read_state()['clients_kept'],['wgclient1'])

    def test_the_kept_record_is_verified(self):
        self.assertTrue(self.stop())
        good=pair.read_state()
        for bad in (['lan'],['wgclient1','wgclient1'],'wgclient1'):
            with self.subTest(bad=bad):
                pair.save(dict(good,clients_kept=bad))
                with self.assertRaisesRegex(ValueError,'PAIR-STATE-UNVERIFIED'):pair.read_state()
        pair.save(dict(good,phase='RUNNING',clients_kept=[]))
        with self.assertRaisesRegex(ValueError,'PAIR-STATE-UNVERIFIED'):pair.read_state()


if __name__=='__main__':unittest.main()
