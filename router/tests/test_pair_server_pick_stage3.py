"""Stage 3 of the best-server pick (2.1.0-alpha3), the owner's main scenario: the PRIMARY fails, Auto moves the traffic
to the reserve (a real transaction: journal COMMITTED), the supervisor changes the failed primary's server inside its
lock and re-binds its session AND the open journal; the real return (finish_committed -> rollback, every journal write
validated) then brings the traffic back to the primary on its new profile id - no PAIR-EXTERNAL-*, no readopt.
Lua twin: tests/lua/test_auto_server_pick.lua (stage 3 tests, the same decisions)."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'files/usr/lib/homensai-vpn'))
import native_switch as n  # noqa: E402
import pair_auto as pair  # noqa: E402
import pair_policy  # noqa: E402
import server_pick as S  # noqa: E402
import test_pair_manual_directions as directions  # noqa: E402

NOW=directions.NOW;SOURCE=directions.SOURCE;TARGET=directions.TARGET
NEW='wireguard:peer_2000'
UCI=("route_policy.cfg0456cd=rule\nroute_policy.cfg0456cd.tunnel_id='4192'\nroute_policy.cfg0456cd.via_type='openvpn'\n"
     "route_policy.cfg0456cd.via='ovpnclient1'\nroute_policy.cfg0456cd.group_id='1'\nroute_policy.cfg0456cd.client_id='2'\n"
     "route_policy.cfg0456cd.profiles='/etc/vpn_profiles.d/profile4192'\nroute_policy.cfg0456cd.mark='0xb000'\n"
     "route_policy.cfg0123ab=rule\nroute_policy.cfg0123ab.tunnel_id='5841'\nroute_policy.cfg0123ab.via_type='wireguard'\nroute_policy.cfg0123ab.via='wgclient1'\n"
     "route_policy.cfg0123ab.group_id='10004'\nroute_policy.cfg0123ab.peer_id='%s'\nroute_policy.cfg0123ab.profiles='/etc/vpn_profiles.d/profile5841'\n"
     "route_policy.cfg0123ab.mark='0x1000'\n")


def sha(text):return hashlib.sha256(text.encode()).hexdigest()


class Stage3(unittest.TestCase):
    """The real transaction fixture of test_pair_manual_directions (real journal file, real child, real rollback)."""
    enterContext=directions.PairManualDirections.enterContext
    reorder=directions.PairManualDirections.reorder
    apply=directions.PairManualDirections.apply
    process=directions.PairManualDirections.process

    def setUp(self):
        directions.PairManualDirections.setUp(self)
        self.clock=[NOW]
        self.enterContext(patch('pair_manual.time.time',side_effect=lambda:self.clock[0]))  # the shared time module
        self.peer='3';self.wgconfig='peer_3';self.wg_digest='0'*64;self.staged={};self.exec=[];self.files={};self.logs=[];self.ready=[]
        self.handshake=None  # a12-65 (P3): the epoch `wg show wgclient1 latest-handshakes` reports (None: never)
        self.healthy={SOURCE:False,TARGET:True}
        self.backend.health.side_effect=lambda identifier:self.healthy.get(identifier)
        # F-27: server_apply compares the route_policy sections before and after its own write (a Mock answered a Mock
        # here, which the delta check rightly refused). The rules as the helper reports them; foreign_rule is a change
        # somebody else makes to the reserve's rule while the commit lands.
        self.foreign_rule={}
        self.backend.policy.side_effect=lambda:{'settings':dict(self.settings),'sections':[
            {'.name':'global','.type':'policy','enabled':'1'},
            {'.name':'cfg0456cd','.type':'rule','via':'ovpnclient1','via_type':'openvpn','group_id':'1','client_id':'2','tunnel_id':'4192',**self.foreign_rule},
            {'.name':'cfg0123ab','.type':'rule','via':'wgclient1','via_type':'wireguard','group_id':'10004','peer_id':self.peer,'tunnel_id':'5841'}]}
        self.backend.recovery_ready.side_effect=lambda identifier,settings=None:(self.ready.append(identifier),self.healthy.get(identifier) is True)[1]
        self.probes=[]
        self.io={'runtime':'/run','read':self.files.get,'write':self.write,'alive':lambda pid:False,'log':self.logs.append,'exec':self.uci}
        self.settings.update(server_pick='1',server_first='0',plan_source_tunnel='wireguard:wgclient1',plan_target_tunnel='openvpn:ovpnclient1')
        self.current=['s','t'];self.kernel_applied=True;self.kernel_order=None
        self.state.update(order=list(self.current),owned=[],interfaces={'wgclient1':'wgclient','ovpnclient1':'ovpnclient'},
                          network_identity=sha('net:peer_3'),protected={'route_policy':sha('rp:3'),'wireguard':'0'*64},
                          policy_roles=pair_policy.proof(self.selection))
        pair.save(self.state)
        rows=lambda:[{'.name':'wgclient1','config':self.wgconfig,'disabled':'0','proto':'wgclient','auto':'0'},
                     {'.name':'ovpnclient1','config':'1_2','disabled':'0','proto':'ovpnclient','auto':'0'}]
        self.enterContext(patch.object(pair,'SERVER_IO',self.io))
        self.enterContext(patch.object(pair,'_log',side_effect=self.logs.append))
        self.enterContext(patch.object(pair,'network',side_effect=rows))
        self.enterContext(patch.object(pair,'normalized_network',side_effect=lambda data,managed=None:sha('net:'+next(r['config'] for r in data if r['.name']=='wgclient1'))))
        self.enterContext(patch.object(pair,'configs',side_effect=lambda managed=None:{'route_policy':sha('rp:'+self.peer),'wireguard':self.wg_digest}))
        self.enterContext(patch.object(pair,'client_down',return_value=False))
        self.enterContext(patch('failure_diagnosis.diagnose',return_value={'suppress_switch':False}))
        # the return decision: the real one reads the monitor samples; here it asks the same fresh check of the
        # journal's source id that committed_recovery_decision asks (recovery_ready), then the REAL finish_committed runs
        self.decided=[]
        def decision(backend,journal,settings,samples,now,status=None,hold=None,priority_open=True):  # a12-38: priority_open
            self.decided.append(journal['source'])
            ready=backend.recovery_ready(journal['source'],settings) is True
            return {'action':'RESTORE-PRIMARY','reason':'PRIMARY-STABLY-RECOVERED'} if ready else {'action':'OBSERVE','reason':'CLIENT-CONFIRMED'}
        self.enterContext(patch.object(n,'committed_recovery_decision',side_effect=decision))

    def write(self,path,text):self.files[path]=text;return True

    def uci(self,argv,seconds):
        if argv[:2]==['sh','-c'] and argv[3:4] in (['wg_probe'],['ovpn_probe']):  # a12-66 (SRV-NOHS): the probe handshake (not logged)
            self.probes.append(argv[4:]);return getattr(self,'probe_rc',0),''
        if argv[:2]==['wg','show'] and argv[3:]==['latest-handshakes']:  # a12-65 (P3): the new peer's handshake (not logged)
            return 0,('PUBNEW=\t%d\n'%self.handshake if self.handshake else '')
        line=' '.join(argv);self.exec.append(line)
        if line=='uci -q -X show route_policy':return 0,UCI%self.peer
        if line.startswith('uci set route_policy.cfg0123ab.peer_id='):self.staged['peer']=line.rsplit('=',1)[1]
        if line.startswith('uci set network.wgclient1.config='):self.staged['config']=line.rsplit('=',1)[1]
        if argv[:2]==['sh','-c'] and argv[3]=='update_provider_config':self.wg_digest=sha('wg:'+argv[5])  # GL may rewrite wireguard
        if line=='uci commit route_policy' and 'peer' in self.staged:
            old=self.selection['source_rule'];self.peer=self.staged.pop('peer');new='s' if self.peer=='3' else 's_'+self.peer
            self.current=[new if x==old else x for x in self.current]
            if self.kernel_order is not None:self.kernel_order=[new if x==old else x for x in self.kernel_order]
            self.fingerprint='c'*64 if self.peer=='3' else sha('policy:'+self.peer)
            self.selection.update(source_rule=new,generic_rules=[new if x==old else x for x in self.selection['generic_rules']],hash=self.fingerprint)
        if line=='uci commit network' and 'config' in self.staged:
            self.wgconfig=self.staged.pop('config');self.selection['source']['id']='wireguard:'+self.wgconfig
            self.selection['source']['vendor_generation']='03'*16 if self.wgconfig!='peer_3' else self.generation
        return 0,''

    def kernel_proof(self,selection=None):
        actual=self.kernel_order if self.kernel_order is not None else self.current
        roles=pair_policy.proof(dict(copy.deepcopy(self.selection),order=list(self.current)))
        current=pair_policy.role(roles,actual)
        fingerprint=hashlib.sha256(repr((self.kernel_applied,actual if self.kernel_applied else None)).encode()).hexdigest()
        return {'verified':self.kernel_applied and actual==self.current,'repairable_missing':not self.kernel_applied,'role':current,
                'profile_id':self.selection['source']['id'] if current=='source' else TARGET,'order':list(self.current),'policy_hash':self.fingerprint,
                'time':n.time.time(),'kernel_fingerprint':fingerprint}

    def tick(self):
        with patch('failover_plan.streak',return_value=False):return pair.tick(self.backend,self.settings,self.revision)

    def published(self):return self.publish.call_args.args[0]

    def on_reserve(self):
        self.generation=self.selection['source']['vendor_generation']
        with patch('failover_plan.streak',return_value=True):
            self.assertTrue(pair.tick(self.backend,self.settings,self.revision))
        journal=n.journal_read()
        self.assertEqual(journal['phase'],'COMMITTED');self.assertEqual(self.current,['t','s']);self.assertEqual(journal['source'],SOURCE)
        self.assertIsNone(journal.get('manual_request_id'))
        self.assertTrue(self.tick());self.assertEqual((self.published()['state'],self.published()['reason']),('COMMITTED','CLIENT-CONFIRMED'))

    def request(self,**over):
        row={'time':self.clock[0],'tunnel_id':5841,'protocol':'wireguard','interface':'wgclient1','section':'cfg0123ab','from':'10004_3','to':'10004_2000',
             'group_id':'10004','profile_id':'2000','from_ms':None,'to_ms':35,'from_location':'Berlin','to_location':'Frankfurt'}
        row.update(over);self.files['/run/'+S.CHANGE]=json.dumps(row)

    def reserve_untouched(self):
        for line in self.exec:self.assertNotIn('ovpnclient1',line);self.assertNotIn('cfg0456cd.',line)

    def no_readopt(self):
        self.assertFalse((self.runtime/'pair-readopt.json').exists());self.assertEqual(pair.read_state()['id'],self.state['id'])
        self.assertEqual(pair.intent()['id'],self.state['id'])

    def test_primary_server_changed_on_the_reserve_and_the_return_comes_back_on_it(self):
        self.on_reserve();self.request()
        self.assertTrue(self.tick())
        self.assertEqual(self.exec,['uci -q -X show route_policy','uci set route_policy.cfg0123ab.peer_id=2000','uci -q delete route_policy.cfg0123ab.client_id',
                                    'uci set route_policy.cfg0123ab.group_id=10004','uci set network.wgclient1.config=peer_2000','uci set network.wgclient1.disabled=0',
                                    'uci commit route_policy','uci commit network','sh -c '+S.PROVIDER_SCRIPT+' update_provider_config 10004 2000 wgclient1',
                                    'ifdown wgclient1','ifup wgclient1'])
        self.reserve_untouched()
        state=pair.read_state();journal=n.journal_read()  # the real reader: validate_journal + pair metadata
        H3=sha('policy:2000')
        self.assertEqual(state['order'],['s_2000','t']);self.assertEqual(state['policy_hash'],H3)
        self.assertEqual(state['policy_roles'],pair_policy.proof(dict(self.selection,order=list(self.current))))
        self.assertEqual(state['policy_roles']['source_id'],NEW);self.assertEqual(state['selected_policy']['order'],['t','s_2000'])
        self.assertEqual(state['network_identity'],sha('net:peer_2000'))
        self.assertEqual(state['protected'],{'route_policy':sha('rp:2000'),'wireguard':sha('wg:2000')})
        self.assertEqual((state['server_change']['role'],state['server_change']['phase']),('source','CONNECTING'))
        self.assertEqual((journal['phase'],journal['source'],journal['target'],journal['hash']),('COMMITTED',NEW,TARGET,H3))
        self.assertEqual((journal['before'],journal['after']),(['s_2000','t'],['t','s_2000']))
        self.assertEqual(journal['pair_transition']['primary_order'],['s_2000','t']);self.assertEqual(journal['vendor_profiles']['source']['id'],NEW)
        self.assertTrue(pair_policy.state_order_matches(state,journal,self.backend.order()))
        self.assertEqual(self.kernel_proof()['role'],'target','the traffic stays on the reserve')
        self.assertEqual(self.published()['reason'],'SERVER-CHANGING')
        self.no_readopt()
        self.healthy[NEW]=True
        self.clock[0]+=5;self.assertTrue(self.tick());self.assertEqual(pair.read_state()['server_change']['phase'],'SETTLING')
        self.assertEqual(self.logs[-1],'SERVER-PICKED VPN-SRV-022 (005-010-022): server of the channel changed (tunnel 5841 wireguard): Berlin -> Frankfurt, ? -> 35 ms')
        self.clock[0]+=5;self.assertTrue(self.tick())
        self.assertNotIn('server_change',pair.read_state())
        self.assertEqual(n.journal_read()['vendor_profiles']['source']['vendor_generation'],'03'*16,'the journal records the observed profile')
        # the same pass went on with the normal return rules: the new id is ready -> back to the primary
        self.assertEqual(self.decided[-1],NEW);self.assertEqual(self.ready[-1],NEW)
        self.assertNotIn(SOURCE,self.ready[self.ready.index(NEW):],'the return never asks the old server again')
        journal=n.journal_read()
        self.assertEqual((journal['phase'],journal['restored_order']),('ROLLED-BACK',['s_2000','t']));self.assertEqual(self.current,['s_2000','t'])
        last=self.published()
        self.assertEqual((last['state'],last['reason'],last['source']),('ROLLED-BACK','PRIMARY-STABLY-RECOVERED',NEW))
        self.clock[0]+=5;self.assertTrue(self.tick())
        last=self.published()
        self.assertEqual((last['state'],last['reason'],last['source']),('OBSERVING','PAIR-WATCHING',NEW),'no EXTERNAL code after the return')
        self.assertEqual(pair.read_state()['phase'],'RUNNING');self.assertEqual(pair.read_state()['selected_policy']['role'],'source')
        self.no_readopt();self.reserve_untouched()

    def test_a_foreign_edit_of_the_reserve_rule_during_the_change_is_never_adopted(self):
        # F-27: the reserve's rule changes with our commit (somebody else's edit): neither the change nor its rollback
        # is explainable, so the session keeps its baseline and the normal checks see the external change
        self.on_reserve();self.request()
        uci=self.uci
        def foreign(argv,seconds):
            rc,out=uci(argv,seconds)
            if ' '.join(argv)=='uci commit route_policy' and not self.foreign_rule:self.foreign_rule={'client_id':'9'}
            return rc,out
        self.io['exec']=foreign
        before=pair.read_state();journal_before=n.journal_read()
        self.assertTrue(self.tick())
        state=pair.read_state();journal=n.journal_read()
        self.assertEqual(state['policy_roles']['source_id'],SOURCE,'not rebound to the new server');self.assertEqual(state['order'],before['order'])
        self.assertEqual(state['network_identity'],before['network_identity']);self.assertEqual(state['protected'],before['protected'])
        self.assertEqual((journal['source'],journal['hash'],journal['after']),(journal_before['source'],journal_before['hash'],journal_before['after']),'the open journal is not re-bound')
        self.assertTrue(state['server_change']['rolled_back'])
        self.assertTrue(self.logs[-1].startswith("SERVER-PICK-FAILED VPN-SRV-017 (005-010-017):"),self.logs[-1]);self.assertTrue(self.logs[-1].endswith('rollback failed'),self.logs[-1])
        self.assertEqual(self.peer,'3','uci itself holds the old server again');self.no_readopt()

    def test_refused_during_transitions_holds_or_without_the_tunnel_anchor(self):
        self.on_reserve();self.request()
        journal=n.journal_read()
        for phase in ('APPLYING','WAIT-CLIENT','RESTORING','HELD-ON-RESERVE'):
            self.assertFalse(pair.server_start(self.backend,pair.read_state(),self.settings,self.revision,dict(journal,phase=phase)),phase)
        self.assertFalse(pair.server_start(self.backend,pair.read_state(),self.settings,self.revision,dict(journal,manual_request_id='ab'*16)),'a manual switch')
        state=pair.read_state();state['manual_hold']='target'
        self.assertFalse(pair.server_start(self.backend,state,self.settings,self.revision,journal),'a manual hold')
        self.assertFalse(pair.server_start(self.backend,pair.read_state(),dict(self.settings,plan_source_tunnel=''),self.revision,journal),'bound by profile id')
        self.request(tunnel_id=4192,protocol='openvpn',interface='ovpnclient1',section='cfg0456cd',**{'from':'1_2','to':'1_5'},group_id='1',profile_id='5')
        self.assertFalse(pair.server_start(self.backend,pair.read_state(),self.settings,self.revision,journal),'the carrying reserve')
        self.assertEqual([x for x in self.exec if not x.startswith('uci -q -X show')],[])
        self.request()
        self.assertTrue(pair.server_start(self.backend,pair.read_state(),self.settings,self.revision,journal))
        self.reserve_untouched()

    def test_a_new_primary_server_without_a_handshake_is_rolled_back_after_20_s(self):
        """a12-65 (A-DESIGN P3, marathon M001-045 / M007-038): no handshake of the new WireGuard peer within WG_HANDSHAKE_WAIT s
        -> rolled back at once (WG-SERVER-NO-HANDSHAKE), the peer rejected for REJECT_HOLD s; SETTLING no longer holds the pass."""
        self.on_reserve();self.request();self.assertTrue(self.tick())
        self.healthy[NEW]=False
        self.clock[0]+=10;self.assertTrue(self.tick());self.assertEqual(pair.read_state()['server_change']['phase'],'CONNECTING')
        self.clock[0]+=10;self.assertTrue(self.tick())
        state=pair.read_state();journal=n.journal_read()
        self.assertTrue(state['server_change']['rolled_back']);self.assertEqual(state['order'],['s','t']);self.assertEqual(state['policy_hash'],'c'*64)
        self.assertEqual((journal['phase'],journal['source'],journal['after'],journal['hash']),('COMMITTED',SOURCE,['t','s'],'c'*64))
        self.assertTrue(self.logs[-1].startswith('WG-SERVER-NO-HANDSHAKE VPN-SRV-050 (005-010-050): the new WireGuard server did not answer'),self.logs[-1])
        self.assertTrue(self.logs[-1].endswith('rolled back; no handshake within 20 s'),self.logs[-1])
        self.assertEqual(S.rejected(json.loads(self.files['/run/'+S.STATE]),5841,self.clock[0]),['10004_2000'])
        self.assertEqual(self.kernel_proof()['role'],'target')
        self.clock[0]+=95;self.assertTrue(self.tick())
        self.assertNotIn('server_change',pair.read_state())
        self.no_readopt();self.reserve_untouched()

    def test_a_new_primary_server_that_fails_the_check_is_rolled_back(self):
        self.on_reserve();self.request();self.assertTrue(self.tick())
        self.healthy[NEW]=False
        self.handshake=self.clock[0]+5  # a12-65: the peer shook hands, the check through it still fails: the full CONNECT_WAIT
        for _ in range(6):
            self.clock[0]+=10;self.assertTrue(self.tick())
        state=pair.read_state();journal=n.journal_read()
        self.assertTrue(state['server_change']['rolled_back']);self.assertEqual(state['order'],['s','t']);self.assertEqual(state['policy_hash'],'c'*64)
        self.assertEqual(state['policy_roles']['source_id'],SOURCE);self.assertEqual(state['protected']['wireguard'],sha('wg:3'))
        self.assertEqual((journal['phase'],journal['source'],journal['after'],journal['hash']),('COMMITTED',SOURCE,['t','s'],'c'*64))
        self.assertEqual(self.logs[-1],'SERVER-PICK-FAILED VPN-SRV-017 (005-010-017): server change of the channel failed (tunnel 5841 wireguard): Berlin -> Frankfurt, ? -> 35 ms; rolled back')
        self.assertEqual(self.kernel_proof()['role'],'target')
        self.clock[0]+=95;self.assertTrue(self.tick())
        self.assertNotIn('server_change',pair.read_state())
        self.assertEqual((self.published()['state'],self.published()['reason']),('COMMITTED','CLIENT-CONFIRMED'))
        self.no_readopt();self.reserve_untouched()

    def applying(self,**over):
        """What server_start saved before its first write (the change record of the primary)."""
        state=pair.read_state()
        state['server_change']=dict({'tunnel_id':5841,'protocol':'wireguard','section':'cfg0123ab','interface':'wgclient1','phase':'APPLYING','role':'source',
                                     'from':{'group_id':'10004','profile_id':'3'},'to':{'group_id':'10004','profile_id':'2000','id':NEW},
                                     'started':self.clock[0],'deadline':self.clock[0]+60,'request':self.clock[0],'change':None},**over)
        pair.save(state)

    def boot(self):
        """The supervisor start after a power cut: Auto fenced, then the server change resume (native_switch.serve)."""
        pair.fence_recovery();return pair.server_resume_boot(self.backend)

    def restored(self):
        """The old primary server is live again and the session and the open journal name it (the reserve untouched)."""
        state=pair.read_state();journal=n.journal_read()
        self.assertEqual(self.peer,'3');self.assertEqual(self.wgconfig,'peer_3');self.assertNotIn('server_change',state)
        self.assertEqual((state['order'],state['policy_hash'],state['policy_roles']['source_id']),(['s','t'],'c'*64,SOURCE))
        self.assertEqual((journal['phase'],journal['source'],journal['after'],journal['hash']),('COMMITTED',SOURCE,['t','s'],'c'*64))
        self.assertTrue(pair_policy.state_order_matches(state,journal,self.backend.order()))
        self.assertEqual(self.kernel_proof()['role'],'target','the traffic stays on the reserve')
        self.reserve_untouched()

    def test_power_cut_between_the_uci_commits_and_the_session_write(self):
        self.on_reserve();self.applying()
        tunnel={'tunnel_id':5841,'protocol':'wireguard','section':'cfg0123ab','interface':'wgclient1'}
        self.assertEqual(S.execute(S.switch_plan(tunnel,{'group_id':'10004','profile_id':'2000'},True,True,False,False,1),self.io,True),S.PICKED)
        self.assertEqual(n.journal_read()['after'],['t','s'],'the journal still names the old rule')
        # the boot: the new server never passed its check -> the old one is restored before the COMMITTED journal is compared
        self.healthy[NEW]=True;self.exec.clear()
        self.assertTrue(self.boot())
        self.assertIn('uci set route_policy.cfg0123ab.peer_id=3',self.exec);self.restored()
        self.assertEqual(self.backend.order(),(n.journal_read()['after'],n.journal_read()['hash']),'native_switch.serve keeps the COMMITTED journal')
        self.assertEqual(self.logs[-1],'SERVER-PICK-RESUMED: adopted the recorded from server (the new one was not verified: restored)')
        # then the pair recovery (Auto fenced at boot): the cleanup returns to the primary on its old server
        self.healthy[SOURCE]=True;self.assertTrue(pair.recover(self.backend))
        journal=n.journal_read()
        self.assertEqual((journal['phase'],journal['source'],journal['restored_order']),('ROLLED-BACK',SOURCE,['s','t']))
        self.assertEqual(pair.read_state()['phase'],'STOPPED')
        # a cut between the two uci commits (route_policy only): not explainable, the normal checks decide
        state=pair.read_state();state['server_change']=dict(state.get('server_change') or {},tunnel_id=5841,protocol='wireguard',section='cfg0123ab',
            interface='wgclient1',phase='APPLYING',role='source',**{'from':{'group_id':'10004','profile_id':'3'},'to':{'group_id':'10004','profile_id':'2001'}})
        pair.save(state)
        self.uci(['uci','set','route_policy.cfg0123ab.peer_id=2001'],1);self.uci(['uci','commit','route_policy'],1)
        self.assertFalse(pair.server_resume(self.backend,pair.read_state()))
        self.assertNotIn('server_change',pair.read_state());self.assertEqual(n.journal_read()['source'],SOURCE)

    def test_power_cut_while_the_new_server_was_connecting_restores_the_old_one(self):
        self.on_reserve();self.request();self.assertTrue(self.tick())
        state=pair.read_state()
        self.assertEqual((state['server_change']['phase'],state['policy_roles']['source_id'],self.peer),('CONNECTING',NEW,'2000'))
        self.assertNotIn('verified',state['server_change'])
        self.exec.clear();self.assertTrue(self.boot())
        self.restored()
        self.assertEqual(self.exec[1:3],['uci set route_policy.cfg0123ab.peer_id=3','uci -q delete route_policy.cfg0123ab.client_id'])

    def test_power_cut_after_the_check_passed_keeps_the_new_server(self):
        self.on_reserve();self.request();self.assertTrue(self.tick())
        self.healthy[NEW]=True;self.clock[0]+=5;self.assertTrue(self.tick())
        self.assertEqual((pair.read_state()['server_change']['phase'],pair.read_state()['server_change']['verified']),('SETTLING',True))
        self.exec.clear();self.assertTrue(self.boot())
        state=pair.read_state();journal=n.journal_read()
        self.assertEqual(self.peer,'2000');self.assertEqual([x for x in self.exec if not x.startswith('uci -q -X show')],[],'nothing written')
        self.assertNotIn('server_change',state);self.assertEqual(state['policy_roles']['source_id'],NEW)
        self.assertEqual((journal['phase'],journal['source']),('COMMITTED',NEW));self.assertTrue(pair_policy.state_order_matches(state,journal,self.backend.order()))
        self.assertEqual(self.logs[-1],'SERVER-PICK-RESUMED: adopted the recorded to server')

    def test_an_unverified_new_server_whose_tunnel_carries_is_never_touched(self):
        self.on_reserve();self.request();self.assertTrue(self.tick())
        state=pair.read_state();state['server_change']['role']='target';pair.save(state)  # the kernel proves the traffic on this role
        self.exec.clear();self.boot()
        self.assertEqual(self.peer,'2000');self.assertEqual([x for x in self.exec if not x.startswith('uci -q -X show')],[],'nothing written')
        self.assertTrue(self.logs[-1].endswith('(not verified; its tunnel carries the traffic)'),self.logs[-1])

    def test_a_rollback_that_raised_after_its_uci_writes_is_resolved_by_the_next_tick(self):
        self.on_reserve();self.request();self.assertTrue(self.tick())
        self.healthy[NEW]=False;self.clock[0]+=61
        real=n.journal_write;calls=[]
        def broken(value):
            calls.append(value)
            if len(calls)==1:raise OSError('flash write failed')
            return real(value)
        with patch.object(n,'journal_write',side_effect=broken):self.assertTrue(self.tick())
        state=pair.read_state()
        self.assertEqual((state['server_change']['phase'],state['policy_roles']['source_id'],self.peer),('CONNECTING',NEW,'3'),'uci holds the old server, the session the new one')
        self.clock[0]+=5;self.assertTrue(self.tick())
        self.assertEqual((self.published()['state'],self.published()['reason']),('COMMITTED','CLIENT-CONFIRMED'),'no EXTERNAL code')
        self.restored();self.no_readopt()
        self.assertEqual(self.logs[-1],'SERVER-PICK-RESUMED: adopted the recorded from server')

    def test_provider_step_failing_both_ways_restores_the_old_server_without_a_restart(self):
        # MT3000 02.11.2026 23:36 (alpha5, Lua): the update_provider_config step raised (sys.exec refused its quotes) in
        # the change AND in its rollback; the log said `rollback failed` although uci and the session named peer 2002
        # again and wgclient1 was never restarted. The rollback restored the old server: say so.
        self.on_reserve();self.request()
        uci=self.uci
        def provider_raises(argv,seconds):
            if argv[:2]==['sh','-c'] and argv[3]=='update_provider_config':self.exec.append(' '.join(argv));raise OSError('sys: unsafe command argument')
            return uci(argv,seconds)
        self.io['exec']=provider_raises
        self.assertTrue(self.tick())
        self.assertFalse(any(line.startswith(('ifdown','ifup')) for line in self.exec),'the tunnel was never restarted')
        self.assertEqual(sum(1 for line in self.exec if line.startswith('sh -c')),2,'the change and its rollback')
        self.assertEqual(self.logs[-1],'SERVER-PICK-FAILED VPN-SRV-017 (005-010-017): server change of the channel failed (tunnel 5841 wireguard): Berlin -> Frankfurt, ? -> 35 ms; '
                                       'rolled back (the tunnel was not restarted)')
        state=pair.read_state();journal=n.journal_read()
        self.assertEqual((self.peer,self.wgconfig),('3','peer_3'))
        self.assertEqual((state['order'],state['policy_hash'],state['policy_roles']['source_id']),(['s','t'],'c'*64,SOURCE))
        self.assertEqual((journal['phase'],journal['source'],journal['after'],journal['hash']),('COMMITTED',SOURCE,['t','s'],'c'*64))
        self.assertTrue(state['server_change']['rolled_back']);self.reserve_untouched();self.no_readopt()

    def test_a_rollback_that_cannot_write_uci_is_a_failed_rollback(self):
        self.on_reserve();self.request()
        uci=self.uci;seen=[]
        def broken(argv,seconds):
            if argv[:2]==['sh','-c'] and argv[3]=='update_provider_config':self.exec.append(' '.join(argv));return 1,''
            if argv[:3]==['uci','set','route_policy.cfg0123ab.peer_id=3']:seen.append(argv);self.exec.append(' '.join(argv));return 1,''
            return uci(argv,seconds)
        self.io['exec']=broken
        self.assertTrue(self.tick());self.assertEqual(len(seen),1)
        self.assertTrue(self.logs[-1].endswith('; rollback failed'),self.logs[-1])

    def test_a_candidate_that_does_not_answer_the_probe_is_never_changed_to(self):
        """a12-66 (SRV-NOHS, MT3000 21.11.2026: de684/de688 never answered after the change, de1556 in 3 s): the probe
        handshake runs BEFORE any write; no answer -> nothing written, no restart, the peer rejected, a coded event."""
        self.on_reserve();self.request()
        before=(pair.read_state(),n.journal_read())
        self.probe_rc=1
        self.tick()
        self.assertEqual(self.probes,[['peer_2000','wgclient1','12','15']])  # a12-70: + the 12 s window; Codex 22.11: + the hvp<N> lock wait
        self.assertEqual([line for line in self.exec if not line.startswith('uci -q -X show')],[],'nothing written, never restarted')
        self.assertTrue(self.logs[-1].startswith('WG-SERVER-SILENT: the new WireGuard server sent no packet to a test handshake'),self.logs[-1])
        self.assertTrue(self.logs[-1].endswith('; not changed; no handshake in 12 s from a test interface'),self.logs[-1])
        self.assertEqual(S.rejected(json.loads(self.files['/run/'+S.STATE]),5841,self.clock[0]),['10004_2000'])
        state=pair.read_state()
        self.assertNotIn('server_change',state,'nothing to wait for')
        self.assertEqual((state['order'],state['policy_hash']),(before[0]['order'],before[0]['policy_hash']))
        self.assertEqual(n.journal_read()['phase'],before[1]['phase'])

    def test_a_silent_probe_without_an_uplink_is_no_evidence(self):
        """a12-70 (Nano ac50b097 X1): no uplink -> the silent probe neither rejects the candidate nor writes evidence."""
        import server_health as Hm
        self.on_reserve();self.request()
        self.io['wan']=lambda:None;self.probe_rc=12
        self.tick()
        self.assertTrue(any(l.startswith('WAN-001: no uplink') for l in self.logs),self.logs)
        self.assertEqual(S.rejected(json.loads(self.files.get('/run/'+S.STATE) or '{}'),5841,self.clock[0]),[])
        self.assertEqual(Hm.read(self.io)['servers'],{})

    def budget_full(self):
        self.files['/run/'+S.RESULT]=json.dumps({'tunnels':[{'tunnel_id':5841,'protocol':'wireguard','provider':'NordVPN'}],
                                                'accounts':[{'account':'nordvpn','sessions':5,'other':5,'used':10,'limit':10}]})

    def writes(self):return [line for line in self.exec if not line.startswith('uci -q -X show')]

    def test_no_probe_session_at_the_account_budget_limit(self):
        """a12-70 (coordinator 22.11): the probe is an extra session of the account; at the limit it is skipped (logged
        ACCOUNT-SESSION-BUDGET-FULL), no rejection. a12-71 (Nano a1270 X2): the change then goes on only for a server that answered
        a probe handshake lately (server_health.fresh_ok); GL replaces the old session."""
        import server_health as Hm
        self.on_reserve();self.request();self.budget_full()
        self.assertTrue(Hm.record_ok(self.io,5841,'wireguard','10004_2000',self.clock[0]-60))  # a probe 'ok' a minute ago
        self.probe_rc=1
        self.tick()
        self.assertEqual(self.probes,[],'no probe session')
        self.assertTrue(any(l.startswith('ACCOUNT-SESSION-BUDGET-FULL: tunnel 5841') for l in self.logs),self.logs)
        self.assertEqual(S.rejected(json.loads(self.files.get('/run/'+S.STATE) or '{}'),5841,self.clock[0]),[])
        self.assertIn('uci commit route_policy',self.writes(),'the change went on')

    def test_budget_full_without_a_fresh_probe_verdict_waits_and_changes_nothing(self):
        """a12-71 (Nano a1270 X2): at the budget limit the probe is skipped and the SRV-NOHS protection with it: a candidate with no
        fresh probe 'ok' (never probed, a stale one, or a failure after it) is DEFERRED - nothing written, nothing rejected, the row
        stays for a later pass."""
        import server_health as Hm
        self.on_reserve();self.request();self.budget_full()
        for case in ('never','stale','failed after'):
            if case=='stale':Hm.record_ok(self.io,5841,'wireguard','10004_2000',self.clock[0]-Hm.PROBE_FRESH-5)
            if case=='failed after':
                Hm.record_ok(self.io,5841,'wireguard','10004_2000',self.clock[0]-60);Hm.record_fail(self.io,5841,'wireguard','10004_2000',Hm.SILENT,self.clock[0]-30)
            self.tick()
            self.assertEqual(self.probes,[],case);self.assertEqual(self.writes(),[],case)
            self.assertEqual(S.rejected(json.loads(self.files.get('/run/'+S.STATE) or '{}'),5841,self.clock[0]),[],case)
            self.assertNotIn('server_change',pair.read_state(),case)
            self.assertTrue(any('SERVER-PICK-DEFERRED' in l and S.BUDGET_DEFER in l for l in self.logs),(case,self.logs[-2:]))
            self.assertIn('/run/'+S.CHANGE,self.files,case)
            self.clock[0]+=S.NOTE_EVERY+1;self.request()

    def test_the_server_health_fresh_ok_window(self):
        import server_health as Hm
        t=self.clock[0]
        self.assertFalse(Hm.fresh_ok(self.io,5841,'10004_2000',t))
        Hm.record_ok(self.io,5841,'wireguard','10004_2000',t-100)
        self.assertTrue(Hm.fresh_ok(self.io,5841,'10004_2000',t));self.assertFalse(Hm.fresh_ok(self.io,5841,'10004_2000',t+Hm.PROBE_FRESH+1))
        self.assertFalse(Hm.fresh_ok(self.io,5841,'10004_2000',t-200),'a clock behind the stamp')
        self.assertFalse(Hm.fresh_ok(self.io,5841,'10004_2001',t));self.assertFalse(Hm.fresh_ok(self.io,'x','10004_2000',t))
        Hm.record_fail(self.io,5841,'wireguard','10004_2000',Hm.SILENT,t-50)
        self.assertFalse(Hm.fresh_ok(self.io,5841,'10004_2000',t),'a failure after the success')

    def test_no_answer_probe_verdict_is_no_evidence_without_an_uplink_or_a_synced_clock(self):
        """a12-71 (Nano a1270 X1): PROBE_NO_EVIDENCE is the one list of the WAN and clock gates ('no-answer' was missing in both)."""
        import server_health as Hm
        for name in ('silent','loaded','auth-failed','tls-error','no-answer'):self.assertIn(name,S.PROBE_NO_EVIDENCE)
        for name in ('ok','neighbour','wait'):self.assertNotIn(name,S.PROBE_NO_EVIDENCE)
        self.on_reserve();self.request()
        with patch.dict(S._PROBE_RC,{1:'no-answer'}):
            self.io['wan']=lambda:None;self.probe_rc=1
            self.tick()
        self.assertTrue(any(l.startswith('WAN-001: no uplink') for l in self.logs),self.logs)
        self.assertEqual(S.rejected(json.loads(self.files.get('/run/'+S.STATE) or '{}'),5841,self.clock[0]),[])
        self.assertEqual(Hm.read(self.io)['servers'],{})
        self.io['wan']=lambda:'eth0'
        with patch.dict(S._PROBE_RC,{1:'no-answer'}),patch.object(S,'clock_ok',return_value=False):
            self.tick()
        self.assertTrue(any(l.startswith('SERVER-CHECK-CLOCK-UNSYNCED') for l in self.logs),self.logs[-3:])
        # no evidence: nothing in the rejected record; the candidate is only held CLOCK_HOLD s (a12-71 misc 1: rejected() skips it)
        st=json.loads(self.files.get('/run/'+S.STATE) or '{}')
        self.assertNotIn('rejected',st);self.assertIn('5841:10004_2000',st['clock_hold'])
        self.assertEqual(S.rejected(st,5841,self.clock[0]),['10004_2000'],'held for CLOCK_HOLD s')
        self.assertEqual(S.rejected(st,5841,self.clock[0]+S.CLOCK_HOLD+1),[],'the hold ended')

    def account(self):
        self.files['/run/'+S.STATE]=json.dumps({'account':{'since':self.clock[0]-100,'until':self.clock[0]+S.ACCOUNT_HOLD,'hosts':['h1','h2'],'last':self.clock[0]-50,'events':2},
                                                'auth_recent':[{'t':self.clock[0]-100,'host':'h1'},{'t':self.clock[0]-50,'host':'h2'}],'auth':{'4192:9_9':{'n':1,'t':self.clock[0]-50}}})

    def test_an_answered_probe_handshake_ends_the_account_suspicion(self):
        """a12-71 (Nano a1270 X4): a WireGuard probe session was accepted -> the account is fine; the per-server counts stay."""
        self.on_reserve();self.request();self.account();self.probe_rc=0
        self.assertIsNotNone(S.account_blocked(self.io,self.clock[0]))
        self.tick()
        state=json.loads(self.files['/run/'+S.STATE])
        self.assertNotIn('account',state);self.assertNotIn('auth_recent',state);self.assertIn('4192:9_9',state['auth'])
        self.assertIsNone(S.account_blocked(self.io,self.clock[0]))

    def test_a_failed_probe_keeps_the_account_suspicion(self):
        self.on_reserve();self.request();self.account();self.probe_rc=1
        self.tick()
        self.assertIn('account',json.loads(self.files['/run/'+S.STATE]))

    def test_an_owner_manual_switch_ends_the_account_suspicion(self):
        """a12-71 (Nano a1270 X4): the owner's confirmed manual switch (pair_manual.consume -> COMPLETED) drops the suspicion."""
        import pair_manual as manual
        self.account()
        answer=manual.request('reserve',self.revision);self.assertTrue(answer['accepted'],answer)
        manual.consume(self.backend,pair.read_state(),self.settings,self.revision)
        self.assertEqual(manual.public()['state'],'COMPLETED',manual.public())
        self.assertNotIn('account',json.loads(self.files['/run/'+S.STATE]))

    def test_a_candidate_on_the_host_of_another_wireguard_tunnel_is_never_changed_to(self):
        """a12-66 (SRV-NOHS): one key on one server from two tunnels breaks both - the probe refuses (exit 6)."""
        self.on_reserve();self.request()
        self.probe_rc=6
        self.tick()
        self.assertEqual([line for line in self.exec if not line.startswith('uci -q -X show')],[])
        self.assertTrue(self.logs[-1].endswith('; not changed; the server is the current server of another channel (one key, one server)'),self.logs[-1])

    def test_an_owner_stop_during_the_probe_drops_the_row_before_anything_is_saved(self):
        """Nano a12-66 X4: the probe runs outside the control lock (up to PROBE_WAIT s); a Stop that lands meanwhile drops
        the row - no server_change saved, nothing written."""
        self.on_reserve();self.request()
        real=pair.intent;stopped=[]
        uci=self.uci
        def probe_then_stop(argv,seconds):
            if argv[:2]==['sh','-c'] and argv[3:4] in (['wg_probe'],['ovpn_probe']):stopped.append(1);return 0,''
            return uci(argv,seconds)
        self.io['exec']=probe_then_stop
        with patch.object(pair,'intent',side_effect=lambda:dict(real(),mode='off') if stopped else real()):
            self.tick()
        self.assertEqual(stopped,[1])
        self.assertEqual([line for line in self.exec if not line.startswith('uci -q -X show')],[])
        self.assertNotIn('server_change',pair.read_state())

    def test_a_probe_that_cannot_run_keeps_the_change_with_its_handshake_check(self):
        """a12-66: a probe that could not run (no wg, data missing: exit 3/4/5) is not a verdict - the change goes on and the
        WG_HANDSHAKE_WAIT check after it still decides."""
        self.on_reserve();self.request()
        self.probe_rc=4
        self.assertTrue(self.tick())
        self.assertIn('ifup wgclient1',self.exec)

    def test_a_change_whose_first_write_fails_changed_nothing(self):
        self.on_reserve();self.request()
        before=(pair.read_state(),n.journal_read())
        uci=self.uci
        def refused(argv,seconds):
            if argv[:2]==['uci','set']:self.exec.append(' '.join(argv));return 1,''
            return uci(argv,seconds)
        self.io['exec']=refused
        self.assertTrue(self.tick())  # the normal pass of the same tick
        self.assertEqual([line for line in self.exec if not line.startswith('uci -q -X show')],['uci set route_policy.cfg0123ab.peer_id=2000'],'no rollback')
        self.assertEqual(self.logs[-1],'SERVER-PICK-FAILED VPN-SRV-017 (005-010-017): server change of the channel failed (tunnel 5841 wireguard): Berlin -> Frankfurt, ? -> 35 ms; not changed')
        state=pair.read_state();journal=n.journal_read()
        self.assertNotIn('server_change',state,'nothing to wait for')
        self.assertEqual((state['order'],state['policy_hash'],state['policy_roles']),(before[0]['order'],before[0]['policy_hash'],before[0]['policy_roles']))
        self.assertEqual((journal['phase'],journal['source'],journal['after']),(before[1]['phase'],before[1]['source'],before[1]['after']))
        self.assertEqual(json.loads(self.files['/run/'+S.EVENT])['tunnels'][0]['code'],S.FAILED)
        self.assertEqual(json.loads(self.files['/run/'+S.STATE])['changes']['5841'],[self.clock[0]],'counted for the hourly limit')
        self.clock[0]+=5;self.tick()
        self.assertEqual(sum(1 for line in self.exec if line.startswith('uci set')),1,'the hand-off is taken once')
        self.reserve_untouched();self.no_readopt()

if __name__=='__main__':unittest.main()
