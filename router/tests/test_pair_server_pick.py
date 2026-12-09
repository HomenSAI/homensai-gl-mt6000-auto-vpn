"""Stage 2 of the best-server pick (2.1.0-alpha2): the Auto supervisor changes the idle reserve's server itself, inside
its control lock, and re-binds its own session - no PAIR-EXTERNAL-*/SOURCE-ORDER-MISMATCH, no PAIR-READOPTED (MT3000
02.11.2026: a change from outside the pair cost the working channel a 7.1 s LAN stall). Lua twin:
tests/lua/test_auto_server_pick.lua (the same world and decisions)."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'files/usr/lib/homensai-vpn'))
import agent  # noqa: E402
import auto_control  # noqa: E402
import native_switch as native  # noqa: E402
import pair_auto as pair  # noqa: E402
from pair_policy import proof  # noqa: E402
import server_pick as S  # noqa: E402

H1,H2='ab'*32,'cd'*32
UCI_RULE=("route_policy.cfg0456cd=rule\nroute_policy.cfg0456cd.tunnel_id='4192'\nroute_policy.cfg0456cd.via_type='openvpn'\n"
          "route_policy.cfg0456cd.via='ovpnclient1'\nroute_policy.cfg0456cd.group_id='40354'\nroute_policy.cfg0456cd.client_id='%s'\n"
          "route_policy.cfg0456cd.profiles='/etc/vpn_profiles.d/profile4192'\nroute_policy.cfg0456cd.mark='0xb000'\n"
          "route_policy.cfg0123ab=rule\nroute_policy.cfg0123ab.tunnel_id='5841'\nroute_policy.cfg0123ab.via_type='wireguard'\nroute_policy.cfg0123ab.via='wgclient1'\n"
          "route_policy.cfg0123ab.group_id='10004'\nroute_policy.cfg0123ab.peer_id='2002'\nroute_policy.cfg0123ab.profiles='/etc/vpn_profiles.d/profile5841'\n"
          "route_policy.cfg0123ab.mark='0x1000'\n")


def sha(text):return hashlib.sha256(text.encode()).hexdigest()


class World:
    """The router: uci of the reserve rule and its interface; a commit of route_policy renames the anonymous reserve rule."""
    def __init__(self,clock,fail_commit=False):
        self.clock=clock;self.client='2020';self.config='40354_2020';self.staged={};self.exec=[];self.logs=[];self.files={}
        self.healthy={};self.blockers=[];self.kernel_role='source';self.fail_commit=fail_commit
        self.live=['r1','r2'];self.hash=H1;self.journal={};self.wg_config='peer_2002'
        self.selection={'source':{'id':'wireguard:peer_1','protocol':'wireguard','interface':'wgclient1'},
                        'target':{'id':'openvpn:40354_2020','protocol':'openvpn','interface':'ovpnclient1'},
                        'source_rule':'r1','target_rule':'r2','order':['r1','r2'],'generic_rules':['r1','r2'],'hash':H1,'direction':'first',
                        'process_bindings':None,'vendor_identity':'ef'*32}
        self.probes=[]
        self.io={'runtime':'/run','read':self.files.get,'write':self.write,'alive':lambda pid:False,'log':self.logs.append,'exec':self.run}

    def write(self,path,text):self.files[path]=text;return True

    def run(self,argv,seconds):
        if argv[:2]==['sh','-c'] and argv[3:4] in (['wg_probe'],['ovpn_probe']):  # a12-66 (SRV-NOHS): the probe handshake (not logged)
            self.probes.append(argv[4:]);(getattr(self,'on_probe',None) or (lambda:None))();return getattr(self,'probe_rc',0),''
        line=' '.join(argv);self.exec.append(line)
        if line.startswith('ubus -t 3 call network.interface.') and getattr(self,'iface_up',False):return 0,'{"up": true}'  # a12-69
        if argv[0]=='logread':return 0,getattr(self,'logread','')  # a12-70: GL's client lines (AUTH_FAILED with the server's text)
        if line=='uci -q -X show route_policy':return 0,UCI_RULE%self.client
        if line.startswith('uci set route_policy.cfg0456cd.client_id='):self.staged['client']=line.rsplit('=',1)[1]
        if line.startswith('uci set network.ovpnclient1.config='):self.staged['config']=line.rsplit('=',1)[1]
        if line.startswith('uci set route_policy.cfg0123ab.peer_id='):self.staged['peer']=line.rsplit('=',1)[1]
        if line=='uci commit route_policy' and 'peer' in self.staged and 'client' not in self.staged:
            # a12-64: the SOURCE rule is anonymous too: a new peer renames it; the live order keeps the slot of the rule
            old=self.selection['source_rule'];new='r1_'+self.staged.pop('peer')
            self.live=[new if x==old else x for x in self.live]
            self.selection.update(source_rule=new,order=[new if x==old else x for x in self.selection['order']],
                                  generic_rules=[new if x==old else x for x in self.selection['generic_rules']],hash=H2);self.hash=H2
        if line=='uci commit route_policy':
            if self.fail_commit:self.fail_commit=False;return 1,''
            if 'client' in self.staged:
                self.client=self.staged.pop('client');rule='r2' if self.client=='2020' else 'r2_'+self.client
                self.live=['r1',rule];self.hash=H1 if self.client=='2020' else H2
                self.selection.update(target_rule=rule,order=list(self.live),generic_rules=list(self.live),hash=self.hash)
        if line.startswith('uci set network.wgclient1.config='):self.staged['wg']=line.rsplit('=',1)[1]
        if line=='uci commit network' and 'wg' in self.staged:
            self.wg_config=self.staged.pop('wg');self.selection['source']['id']='wireguard:'+self.wg_config
        if line=='uci commit network' and 'config' in self.staged:
            self.config=self.staged.pop('config');self.selection['target']['id']='openvpn:'+self.config
        return 0,''

    def rows(self):return [{'.name':'wgclient1','config':self.wg_config,'disabled':'0'},{'.name':'ovpnclient1','config':self.config,'disabled':'0'}]

    # the backend
    def order(self):return list(self.live),self.hash
    def diagnostic(self):return list(self.blockers),copy.deepcopy(self.selection) if not self.blockers else None
    def attest_policy(self,selection=None):
        order=list(self.live) if self.kernel_role=='source' else list(reversed(self.live))
        return {'verified':True,'role':self.kernel_role,'order':order,'policy_hash':self.hash,'time':self.clock[0],'kernel_fingerprint':'0'*64}
    def health(self,identifier):return self.healthy.get(identifier)
    def use_process_bindings(self,bindings):pass
    def recovery_ready(self,identifier,settings):return False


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
        self.clock=[1761830400.0]
        p=patch.object(pair.time,'time',side_effect=lambda:self.clock[0]);p.start();self.addCleanup(p.stop)
        self.settings={'pair_auto_mode':pair.MODE,'server_pick':'1','failure_model':'consecutive','plan_source_tunnel':'wireguard:wgclient1','plan_target_tunnel':'openvpn:ovpnclient1'}
        self.published=[]

    def world(self,fail_commit=False):
        w=World(self.clock,fail_commit)
        pair.request(self.revision)
        state={'id':pair.intent()['id'],'phase':'RUNNING','ran':True,'started':self.clock[0]-1000,'revision':self.revision,
               'network_identity':sha('net:40354_2020'),'interfaces':{'wgclient1':'wgclient','ovpnclient1':'ovpnclient'},
               'protected':{'route_policy':sha('rp:2020'),'wireguard':'0'*64},'owned':[],'before_flags':{'wgclient1':'0','ovpnclient1':'0'},
               'process_bindings':None,'order':['r1','r2'],'policy_hash':H1,'policy_roles':proof(w.selection),
               'selected_policy':{'role':'source','order':['r1','r2'],'hash':H1,'since':self.clock[0]-900}}
        pair.save(state)
        agent.atomic_json(self.runtime/'status.json',{'time':self.clock[0],'samples':[],'profiles':[]})
        patches=[patch.object(pair,'SERVER_IO',w.io),patch.object(pair,'network',side_effect=w.rows),
                 patch.object(pair,'normalized_network',side_effect=lambda rows,managed=None:sha('net:'+next(r['config'] for r in rows if r['.name']=='ovpnclient1'))),
                 patch.object(pair,'configs',side_effect=lambda managed=None:{'route_policy':sha('rp:'+w.client),'wireguard':'0'*64}),
                 patch.object(pair,'client_down',return_value=False),
                 patch.object(native,'journal_read',side_effect=lambda:copy.deepcopy(w.journal)),
                 patch.object(native,'journal_write',side_effect=lambda value:setattr(w,'journal',copy.deepcopy(value))),
                 patch.object(native,'publish',side_effect=lambda value:self.published.append(value)),
                 patch('failover_plan.streak',return_value=False),patch('failure_diagnosis.diagnose',return_value={'suppress_switch':False})]
        for p in patches:p.start();self.addCleanup(p.stop)
        return w

    def request(self,w,**over):
        row={'time':self.clock[0],'tunnel_id':4192,'protocol':'openvpn','interface':'ovpnclient1','section':'cfg0456cd','from':'40354_2020','to':'40354_2016',
             'group_id':'40354','profile_id':'2016','from_ms':48,'to_ms':21,'from_location':'Kyiv','to_location':'Berlin'}
        row.update(over);w.files['/run/'+S.CHANGE]=json.dumps(row)

    def writes(self,w):return sum(1 for line in w.exec if line.startswith(('uci set','ifdown','ifup')))

    def no_readopt(self,state_id):
        self.assertFalse((self.runtime/'pair-readopt.json').exists(),'no readopt')
        self.assertEqual(pair.intent()['id'],state_id,'the same Auto request (no re-arm)');self.assertEqual(pair.read_state()['id'],state_id)

    def tick(self):return pair.tick(self.world_backend,self.settings,self.revision)

    def test_the_idle_reserve_gets_the_new_server_inside_the_session(self):
        w=self.world();self.world_backend=w;sid=pair.intent()['id']
        self.request(w)
        self.assertTrue(self.tick())
        self.assertEqual(w.exec,['uci -q -X show route_policy','uci set route_policy.cfg0456cd.client_id=2016','uci -q delete route_policy.cfg0456cd.peer_id',
                                 'uci set route_policy.cfg0456cd.group_id=40354','uci set network.ovpnclient1.config=40354_2016','uci set network.ovpnclient1.disabled=0',
                                 'uci commit route_policy','uci commit network','ifdown ovpnclient1','ifup ovpnclient1'])
        state=pair.read_state()
        self.assertEqual(state['order'],['r1','r2_2016']);self.assertEqual(state['policy_hash'],H2);self.assertEqual(state['network_identity'],sha('net:40354_2016'))
        self.assertEqual(state['protected'],{'route_policy':sha('rp:2016'),'wireguard':'0'*64})
        self.assertEqual(state['policy_roles'],proof(w.selection),'the roles equal a fresh proof of the new selection')
        self.assertEqual(state['policy_roles']['target_id'],'openvpn:40354_2016')
        self.assertEqual(state['selected_policy']['order'],['r1','r2_2016']);self.assertEqual(state['selected_policy']['hash'],H2)
        self.assertEqual(state['server_change']['phase'],'CONNECTING');self.assertEqual(state['server_change']['to']['id'],'openvpn:40354_2016')
        self.assertEqual(state['server_change']['from'],{'group_id':'40354','profile_id':'2020'})
        self.assertEqual((self.published[-1]['state'],self.published[-1]['reason']),('OBSERVING','SERVER-CHANGING'))
        self.assertEqual(json.loads(w.files['/run/'+S.STATE])['changes']['4192'],[self.clock[0]])
        self.no_readopt(sid)
        before=len(w.exec);self.clock[0]+=5
        self.assertTrue(self.tick());self.assertEqual(len(w.exec),before);self.assertEqual(self.published[-1]['reason'],'SERVER-CHANGING')
        w.healthy['openvpn:40354_2016']=True;self.clock[0]+=5
        self.assertTrue(self.tick());self.assertEqual(pair.read_state()['server_change']['phase'],'SETTLING')
        self.assertEqual(json.loads(w.files['/run/'+S.EVENT])['tunnels'][0]['code'],'SERVER-PICKED')
        self.assertEqual(w.logs[-1],'SERVER-PICKED VPN-SRV-022 (005-010-022): server of the channel changed (tunnel 4192 openvpn): Kyiv -> Berlin, 48 -> 21 ms')
        self.assertEqual(json.loads(w.files['/run/'+S.STATE])['last']['4192']['to'],'40354_2016')
        self.clock[0]+=2
        self.assertTrue(self.tick());self.assertNotIn('server_change',pair.read_state(),'the diagnostic is clear: the change is finished')
        last=self.published[-1]
        self.assertEqual((last['state'],last['reason'],last['target']),('OBSERVING','PAIR-WATCHING','openvpn:40354_2016'),'the normal pass, no EXTERNAL code')
        self.assertEqual(pair.read_state()['phase'],'RUNNING');self.no_readopt(sid)
        self.assertEqual(self.writes(w),6,'the hand-off is taken once')

    def test_an_openvpn_candidate_refusing_the_login_in_its_connect_test_is_never_changed_to(self):
        """a12-67 (owner 21.11.2026 ~22:05; live test: ro65 AUTH_FAILED): the OpenVPN connect test runs before any write;
        AUTH_FAILED -> nothing written, OVPN-SERVER-AUTH-FAILED, the client rejected."""
        w=self.world();self.world_backend=w;self.request(w);w.probe_rc=10
        self.tick()
        self.assertEqual(w.probes,[['40354_2016','ovpnclient1']])
        self.assertEqual(self.writes(w),0)
        self.assertTrue(w.logs[-1].startswith('OVPN-SERVER-AUTH-FAILED: the new OpenVPN server refused the login'),w.logs[-1])
        self.assertTrue(w.logs[-1].endswith('; not changed; AUTH_FAILED in a test connection'),w.logs[-1])
        self.assertEqual(S.rejected(json.loads(w.files['/run/'+S.STATE]),4192,self.clock[0]),['40354_2016'])
        self.assertNotIn('server_change',pair.read_state())

    def test_an_openvpn_host_tested_less_than_a_minute_ago_waits_without_a_verdict(self):
        """a12-67: one connect test per host per minute (NordVPN fresh-session limit): exit 8 -> nothing written, no event,
        no rejection."""
        w=self.world();self.world_backend=w;self.request(w);w.probe_rc=8
        self.tick()
        self.assertEqual(self.writes(w),0)
        self.assertFalse(any(l.startswith(('OVPN-SERVER','SERVER-PICK-FAILED')) for l in w.logs),w.logs)
        state=json.loads(w.files.get('/run/'+S.STATE) or '{}')
        self.assertEqual(S.rejected(state,4192,self.clock[0]),[])

    def test_the_connect_window_starts_after_a_slow_connect_test(self):
        """Nano a12-67 o2 D4: the probe (up to 20 s for OpenVPN) must not eat the CONNECT_WAIT of the change itself."""
        w=self.world();self.world_backend=w;self.request(w)
        w.on_probe=lambda:self.clock.__setitem__(0,self.clock[0]+15)
        t0=self.clock[0]
        self.tick()
        change=pair.read_state()['server_change']
        self.assertEqual(change['started'],t0+15);self.assertEqual(change['deadline']-change['started'],S.CONNECT_WAIT)

    def test_refused_while_carrying_not_at_rest_over_the_limit_or_off(self):
        w=self.world();self.world_backend=w
        self.request(w,interface='wgclient1',protocol='wireguard',section='cfg0123ab',tunnel_id=5841,**{'from':'10004_2002','to':'10004_2000'},group_id='10004',profile_id='2000')
        self.assertIsNotNone(S.claim(w.io,json.loads(w.files['/run/'+S.CHANGE]),self.clock[0]),'a live hand-off, refused only as carrying')
        self.assertTrue(self.tick());self.assertEqual(self.writes(w),0);self.assertEqual(self.published[-1]['reason'],'PAIR-WATCHING')
        self.request(w);w.kernel_role='target'
        self.assertFalse(pair.server_start(w,pair.read_state(),self.settings,self.revision,{}),'on the reserve: the reserve carries')
        w.kernel_role='source'
        self.assertFalse(pair.server_start(w,pair.read_state(),self.settings,self.revision,{'phase':'APPLYING'}),'a transaction in progress')
        state=pair.read_state();state['manual_hold']='source'
        self.assertFalse(pair.server_start(w,state,self.settings,self.revision,{}),'a manual hold')
        self.assertFalse(pair.server_start(w,pair.read_state(),dict(self.settings,plan_target_tunnel=None),self.revision,{}),'bound by profile id only')
        self.assertFalse(pair.server_start(w,pair.read_state(),dict(self.settings,server_pick='0'),self.revision,{}),'the owner switch off')
        self.request(w,**{'from':'40354_2011'})
        self.assertFalse(pair.server_start(w,pair.read_state(),self.settings,self.revision,{}),'a stale hand-off')
        self.assertEqual(self.writes(w),0)
        now=self.clock[0];self.request(w)
        w.files['/run/'+S.STATE]=json.dumps({'changes':{'4192':[now-100,now-200,now-300,now-400]},'last':{}})
        self.assertFalse(pair.server_start(w,pair.read_state(),self.settings,self.revision,{}));self.assertEqual(self.writes(w),0)
        self.assertEqual(json.loads(w.files['/run/'+S.EVENT])['tunnels'][0]['code'],'SERVER-PICK-LIMIT')
        logs=len(w.logs);self.assertFalse(pair.server_start(w,pair.read_state(),self.settings,self.revision,{}))
        self.assertEqual(len(w.logs),logs,'the same refusal is logged once')

    SOURCE_ROW={'tunnel_id':5841,'protocol':'wireguard','interface':'wgclient1','section':'cfg0123ab','from':'10004_2002','to':'10004_2000',
                'group_id':'10004','profile_id':'2000'}

    def idle_source(self,live,kernel='target',journal=None):
        """a12-64 (F6a), the stand 19.11.2026: hold_reserve after a Stop/Start; the traffic is on the reserve, the source rule idles."""
        w=self.world();self.world_backend=w;w.kernel_role=kernel;w.live=list(live);w.journal=dict(journal or {})
        self.request(w,**self.SOURCE_ROW);return w

    def test_the_idle_source_under_hold_reserve_is_changed_with_the_reserve_rule_first(self):
        # live order [lanes..., reserve, source] vs the session order [source, reserve]: only the two pair rules swapped
        w=self.idle_source(['r2','r1']);sid=pair.intent()['id']
        self.assertTrue(self.tick(),'the supervisor executes the hand-off')
        self.assertIn('uci set route_policy.cfg0123ab.peer_id=2000',w.exec)
        state=pair.read_state()
        self.assertEqual(state['order'],['r1_2000','r2'],'the session order keeps its layout, the changed rule renamed')
        self.assertEqual(state['policy_roles']['source_id'],'wireguard:peer_2000');self.assertEqual(state['policy_hash'],H2)
        self.assertEqual(w.live,['r2','r1_2000']);self.assertEqual(state['server_change']['role'],'source')
        self.assertEqual(state['server_change']['phase'],'CONNECTING');self.no_readopt(sid)
        self.assertEqual(json.loads(w.files['/run/'+S.STATE])['changes']['5841'],[self.clock[0]])

    def test_a_finished_rolled_back_journal_at_rest_lets_the_idle_source_change(self):
        # a12-65 (A-DESIGN P1, marathon 19-21.11: 75 x 'role-not-allowed (journal ROLLED-BACK)', the dead primary was never changed)
        w=self.idle_source(['r2','r1'],journal={'phase':'ROLLED-BACK','before':['r1','r2'],'after':['r2','r1'],'restored_order':['r1','r2'],'hash':H1})
        self.assertTrue(pair.server_start(w,pair.read_state(),self.settings,self.revision,w.journal))
        self.assertIn('uci set route_policy.cfg0123ab.peer_id=2000',w.exec)
        self.assertFalse(any('role-not-allowed' in line for line in w.logs))
        state=pair.read_state();self.assertEqual(state['order'],['r1_2000','r2']);self.assertEqual(state['server_change']['role'],'source')

    def test_the_idle_reserve_changes_after_a_return_left_its_journal_committed(self):
        """a12-65 (coordinator 21.11, live srv-single a2: after the return to WG the idle OpenVPN reserve was DEFERRED
        'role-not-allowed (journal COMMITTED)'): the kernel proves the primary carrying AND the COMMITTED return journal's current
        order puts the primary first - the reserve's server changes and the journal is re-bound (the pair's check holds)."""
        from pair_policy import transition,state_order_matches
        w=self.world();self.world_backend=w
        context=transition(dict(w.selection,order=['r2','r1']),['r1','r2'],'source')
        w.journal={'tx':'dd'*16,'phase':'COMMITTED','before':['r2','r1'],'after':['r1','r2'],'hash':H1,
                   'source':w.selection['source']['id'],'target':w.selection['target']['id'],'pair_transition':context}
        self.assertTrue(state_order_matches(pair.read_state(),w.journal,w.order()),'fixture: a committed return')
        self.request(w)
        self.assertTrue(pair.server_start(w,pair.read_state(),self.settings,self.revision,w.journal))
        self.assertIn('uci set route_policy.cfg0456cd.client_id=2016',w.exec)
        state=pair.read_state()
        self.assertEqual(state['order'],['r1','r2_2016']);self.assertEqual(state['server_change']['role'],'target')
        self.assertEqual((w.journal['phase'],w.journal['after'],w.journal['target'],w.journal['hash']),('COMMITTED',['r1','r2_2016'],'openvpn:40354_2016',H2))
        self.assertTrue(state_order_matches(state,w.journal,w.order()),'the pair sees its own change, not an outside edit')
        self.assertFalse(any('role-not-allowed' in line for line in w.logs))

    def dead_reserve_first(self,journal):
        """a12-68 (OVPN-FAST-FIX F1; MT3000 21-22.11 m66-ovpair/ovlane: the dead OpenVPN reserve was DEFERRED 'order-differs-from-session
        (reserve change)' for 20+ min while the kernel proved the WireGuard primary carrying): the session was started under hold_reserve
        with the reserve rule first (RESERVE-ALREADY-FIRST at 22:27), the return closed its journal (or none is left) and GL now stands
        primary-first - only the two pair rules swapped against the session order. The reserve now passes the primary's session check
        (rest_order_matches); the session order keeps its layout, the changed rule renamed - the pair's own check holds afterwards."""
        from pair_policy import rest_order_matches
        w=self.world();self.world_backend=w;w.journal=dict(journal)
        state=pair.read_state();state['order']=['r2','r1'];state['selected_policy'].update(order=['r2','r1'],role='target');pair.save(state)
        self.request(w)
        self.assertTrue(pair.server_start(w,pair.read_state(),self.settings,self.revision,w.journal))
        self.assertIn('uci set route_policy.cfg0456cd.client_id=2016',w.exec)
        self.assertFalse(any('order-differs' in line for line in w.logs),w.logs)
        state=pair.read_state()
        self.assertEqual(state['order'],['r2_2016','r1'],'the session layout kept, the reserve rule renamed')
        self.assertEqual(w.live,['r1','r2_2016']);self.assertEqual(state['policy_hash'],H2)
        self.assertEqual(state['server_change']['role'],'target');self.assertEqual(state['policy_roles']['target_id'],'openvpn:40354_2016')
        self.assertTrue(rest_order_matches(state,w.journal,w.order()),'the pair sees its own change, not an outside edit')
        return w

    def test_the_dead_reserve_at_rest_with_the_reserve_rule_first_is_changed(self):
        self.dead_reserve_first({})

    def test_the_dead_reserve_first_after_a_closed_journal_is_changed_and_the_journal_follows(self):
        w=self.dead_reserve_first({'phase':'ROLLED-BACK','before':['r2','r1'],'after':['r1','r2'],'restored_order':['r1','r2'],'hash':H1})
        self.assertEqual(w.journal['restored_order'],['r1','r2_2016'],'the closed journal follows')

    def test_the_reserve_with_a_foreign_rule_between_the_pair_rules_still_defers(self):
        """a12-68: only the swap of the two pair rules is the pair's own rest; any other difference stays an outside edit."""
        w=self.world();self.world_backend=w;w.live=['r1','x','r2'];self.request(w)
        self.assertFalse(pair.server_start(w,pair.read_state(),self.settings,self.revision,{}));self.assertEqual(self.writes(w),0)
        self.assertIn('order-differs-from-session (reserve change)',w.logs[-1])

    def test_an_open_journal_still_names_the_refusing_check(self):
        w=self.idle_source(['r2','r1'],journal={'phase':'APPLYING','before':['r1','r2'],'after':['r2','r1'],'hash':H1})
        self.assertFalse(pair.server_start(w,pair.read_state(),self.settings,self.revision,w.journal));self.assertEqual(self.writes(w),0)
        self.assertIn('SERVER-PICK-DEFERRED',w.logs[-1]);self.assertIn('role-not-allowed (journal APPLYING)',w.logs[-1])

    def test_the_idle_source_with_the_session_order_itself_is_changed(self):
        w=self.idle_source(['r1','r2']);self.assertTrue(self.tick());self.assertEqual(pair.read_state()['order'],['r1_2000','r2'])

    def test_a_carrying_source_is_never_changed(self):
        w=self.idle_source(['r1','r2'],kernel='source')
        self.assertFalse(pair.server_start(w,pair.read_state(),self.settings,self.revision,{}));self.assertEqual(self.writes(w),0)
        self.assertEqual(json.loads(w.files['/run/'+S.EVENT])['tunnels'][0]['code'],'SERVER-PICK-CARRYING')

    def test_a_real_order_mismatch_defers_with_its_reason_logged_once_per_ten_minutes(self):
        w=self.idle_source(['r2','x','r1'])  # an outside edit: another rule moved between the pair rules
        lines=lambda:[x for x in w.logs if x.startswith('SERVER-PICK-DEFERRED')]
        for _ in range(5):
            self.clock[0]+=3;self.request(w,**self.SOURCE_ROW)  # the job rewrites the hand-off every round
            self.assertFalse(pair.server_start(w,pair.read_state(),self.settings,self.revision,{}))
        self.assertEqual(self.writes(w),0);self.assertEqual(len(lines()),1,'one line, not one per pass')
        self.assertIn('order-differs-from-session (primary change)',lines()[0])
        self.clock[0]+=S.NOTE_EVERY;self.request(w,**self.SOURCE_ROW)
        self.assertFalse(pair.server_start(w,pair.read_state(),self.settings,self.revision,{}));self.assertEqual(len(lines()),2)
        w.live=['r1','r2'];w.hash=H2  # another policy content: an outside edit too
        self.clock[0]+=S.NOTE_EVERY;self.request(w,**self.SOURCE_ROW)
        self.assertFalse(pair.server_start(w,pair.read_state(),self.settings,self.revision,{}));self.assertEqual(self.writes(w),0)

    def test_a_new_server_that_fails_the_check_is_rolled_back(self):
        w=self.world();self.world_backend=w;sid=pair.intent()['id']
        self.request(w);self.assertTrue(self.tick())
        w.healthy['openvpn:40354_2016']=False
        for _ in range(6):
            self.clock[0]+=10;self.assertTrue(self.tick())
        state=pair.read_state()
        self.assertEqual(state['server_change']['phase'],'SETTLING');self.assertTrue(state['server_change']['rolled_back'])
        self.assertEqual(state['order'],['r1','r2']);self.assertEqual(state['policy_hash'],H1);self.assertEqual(state['policy_roles']['target_id'],'openvpn:40354_2020')
        self.assertEqual(state['network_identity'],sha('net:40354_2020'));self.assertEqual(state['protected']['route_policy'],sha('rp:2020'))
        self.assertEqual(w.exec[-9],'uci set route_policy.cfg0456cd.client_id=2020')
        # a12-69: the note says whether the OpenVPN tunnel came up (this world's netifd never answers: not up)
        self.assertEqual(w.logs[-1],'SERVER-PICK-FAILED VPN-SRV-017 (005-010-017): server change of the channel failed (tunnel 4192 openvpn): Kyiv -> Berlin, 48 -> 21 ms; rolled back'
                         '; the tunnel did not connect within 60 s')
        self.assertEqual(json.loads(w.files['/run/'+S.EVENT])['tunnels'][0]['code'],'SERVER-PICK-FAILED')
        self.clock[0]+=2;self.assertTrue(self.tick())
        self.assertNotIn('server_change',pair.read_state());self.assertEqual(self.published[-1]['reason'],'PAIR-WATCHING')
        self.no_readopt(sid)

    def test_an_openvpn_change_that_came_up_but_carried_nothing(self):
        """a12-69 (MT3000 22.11.2026, -68: 40354_2041/2042 up within 15 s, the pair's check never passed in 60 s): rolled back as
        before, the note says the tunnel connected, and no «did not connect» evidence is written for the server."""
        import server_health as Hm
        w=self.world();self.world_backend=w
        self.request(w);self.assertTrue(self.tick())
        w.healthy['openvpn:40354_2016']=False;w.iface_up=True
        w.last_health={'openvpn:40354_2016':{'code':'VPN-003','dns_ok':True,'https':0}}  # what the real backend.health measured last
        for _ in range(6):
            self.clock[0]+=10;self.assertTrue(self.tick())
        state=pair.read_state()
        self.assertEqual(state['server_change']['phase'],'SETTLING');self.assertTrue(state['server_change']['rolled_back'])
        self.assertEqual(w.logs[-1],'SERVER-PICK-FAILED VPN-SRV-017 (005-010-017): server change of the channel failed (tunnel 4192 openvpn): Kyiv -> Berlin, 48 -> 21 ms; rolled back'
                         '; the tunnel connected, but DNS/HTTPS did not pass through it within 60 s; last check VPN-003, DNS ok, HTTPS 0')
        self.assertNotIn('4192:40354_2016',Hm.read(w.io)['servers'],'no OVPN-SERVER-NO-CONNECT for a server that connected')
        self.assertIn('40354_2016',S.rejected(json.loads(w.files['/run/'+S.STATE]),4192,self.clock[0]),'the server is still not tried again for 30 min')

    # ---- a12-70: AUTH_FAILED like the NordVPN client, the account suspicion, the clock trust ----------------------------
    AUTH_LINE='Sun Nov 22 06:45:10 2026 daemon.err ovpnclient1[14869]: AUTH: Received control message: AUTH_FAILED,Session limit (2)'

    def fail_change(self,w):
        self.request(w);self.assertTrue(self.tick())
        w.healthy['openvpn:40354_2016']=False
        for _ in range(6):
            self.clock[0]+=10;self.assertTrue(self.tick())
        self.assertTrue(pair.read_state()['server_change']['rolled_back'])

    def test_a_first_auth_failed_pauses_the_server_instead_of_excluding_it(self):
        import server_health as Hm
        w=self.world();self.world_backend=w;w.logread=self.AUTH_LINE
        self.fail_change(w)
        self.assertTrue(w.logs[-1].startswith('OVPN-AUTH-RETRY-PAUSED: AUTH_FAILED below the threshold in a row'),w.logs[-1])
        self.assertTrue(w.logs[-1].endswith('; AUTH_FAILED 1 of 3 in a row: the server is kept, retry after 120 s; reason: AUTH_FAILED Session limit (2)'),w.logs[-1])
        state=json.loads(w.files['/run/'+S.STATE])
        self.assertIn('40354_2016',S.rejected(state,4192,self.clock[0]),'paused')
        self.assertNotIn('40354_2016',S.rejected(state,4192,self.clock[0]+S.AUTH_PAUSE),'retried after the pause (no 30 min exclusion)')
        ev=Hm.read(w.io)['servers']['4192:40354_2016']['evidence'][Hm.AUTH_FAILED]
        self.assertEqual(ev['detail'],'AUTH_FAILED Session limit (2)','the reason text is the evidence')

    def test_the_third_auth_failed_in_a_row_excludes_the_server_for_30_min(self):
        w=self.world();self.world_backend=w;w.logread=self.AUTH_LINE
        w.files['/run/'+S.STATE]=json.dumps({'auth':{'4192:40354_2016':{'n':2,'t':self.clock[0]-300}}})
        self.fail_change(w)
        self.assertTrue(w.logs[-1].startswith('SERVER-PICK-FAILED VPN-SRV-017 (005-010-017): '),w.logs[-1]);self.assertIn('; reason: AUTH_FAILED Session limit (2)',w.logs[-1])
        self.assertIn('40354_2016',S.rejected(json.loads(w.files['/run/'+S.STATE]),4192,self.clock[0]+S.AUTH_PAUSE+60),'excluded (REJECT_HOLD)')

    def test_auth_failed_from_a_second_host_is_the_account_and_no_server_is_penalised(self):
        import server_health as Hm
        w=self.world();self.world_backend=w;w.logread=self.AUTH_LINE
        w.files['/run/'+S.STATE]=json.dumps({'auth_recent':[{'t':self.clock[0]-100,'host':'187.13.7.92'}]})
        self.fail_change(w)
        self.assertTrue(w.logs[-1].startswith('ACCOUNT-SESSION-LIMIT-SUSPECTED: '),w.logs[-1])
        self.assertIn('AUTH_FAILED from 187.13.7.92, 40354_2016 within 10 min',w.logs[-1])
        state=json.loads(w.files['/run/'+S.STATE])
        self.assertEqual(S.rejected(state,4192,self.clock[0]),[],'no server penalised');self.assertIsNotNone(S.account_until(state,self.clock[0]))
        self.assertNotIn('4192:40354_2016',Hm.read(w.io)['servers'],'no server evidence for an account problem')
        # no new OpenVPN session while the account is suspected: the next OpenVPN change defers
        for _ in range(5):
            if 'server_change' not in pair.read_state():break
            self.clock[0]+=60;self.tick()
        self.assertNotIn('server_change',pair.read_state())
        self.request(w,time=self.clock[0]);n=len(w.exec);self.tick()
        self.assertIn('account-session-limit-suspected',' | '.join(w.logs[-3:]),w.logs[-3:])
        self.assertFalse([x for x in w.exec[n:] if x.startswith(('uci set','ifdown','ifup'))],'no new OpenVPN session')

    def test_auth_failed_at_the_session_budget_is_the_account_at_once(self):
        """a12-70 (coordinator 22.11: the owner's MT6000 + phone use the same NordVPN account): with used >= limit - 1 the first
        AUTH_FAILED is the account (ACCOUNT-SESSION-LIMIT-SUSPECTED), the host is never excluded."""
        w=self.world();self.world_backend=w;w.logread=self.AUTH_LINE
        w.files['/run/'+S.RESULT]=json.dumps({'tunnels':[{'tunnel_id':4192,'protocol':'openvpn','provider':'NordVPN'}],
                                             'accounts':[{'account':'nordvpn','sessions':5,'other':5,'used':10,'limit':10}]})
        self.fail_change(w)
        self.assertTrue(w.logs[-1].startswith('ACCOUNT-SESSION-LIMIT-SUSPECTED: '),w.logs[-1])
        self.assertEqual(S.rejected(json.loads(w.files['/run/'+S.STATE]),4192,self.clock[0]),[])

    def test_a_failed_change_without_an_uplink_is_no_evidence(self):
        """a12-70 (Nano ac50b097 X1): a WAN outage never counts against the server - no evidence, no exclusion."""
        import server_health as Hm
        w=self.world();self.world_backend=w;w.io['wan']=lambda:None;w.logread=self.AUTH_LINE
        self.fail_change(w)
        self.assertIn('no uplink with the default route: no evidence against the server',w.logs[-1])
        self.assertEqual(S.rejected(json.loads(w.files.get('/run/'+S.STATE) or '{}'),4192,self.clock[0]),[])
        self.assertNotIn('4192:40354_2016',Hm.read(w.io)['servers'])
        self.assertTrue(S.wan_ok({'wan':lambda:'eth0'}));self.assertTrue(S.wan_ok({}));self.assertFalse(S.wan_ok({'wan':lambda:None}))

    def test_a_failed_change_before_the_clock_sync_is_no_evidence(self):
        import server_health as Hm
        w=self.world();self.world_backend=w;w.io['clock']=lambda:30.0;w.logread=self.AUTH_LINE
        self.fail_change(w)
        self.assertTrue(w.logs[-1].startswith('SERVER-CHECK-CLOCK-UNSYNCED: '),w.logs[-1])
        # a12-71 (Nano ac50b097 X1): no rejection (no evidence), only the short RAM hold against a tight re-probe loop
        state=json.loads(w.files['/run/'+S.STATE])
        self.assertEqual(S.rejections(state,self.clock[0]),{})
        self.assertEqual(S.rejected(state,4192,self.clock[0]),['40354_2016'])
        self.assertEqual(S.rejected(state,4192,self.clock[0]+S.CLOCK_HOLD),[])
        self.assertNotIn('4192:40354_2016',Hm.read(w.io)['servers'])
        w.files['/run/'+S.CLOCK_FILE]='1795000000'
        self.assertTrue(S.clock_ok(w.io),'NTP reported the sync')

    def test_a_failed_step_is_undone_and_a_rolled_back_journal_follows_the_session(self):
        w=self.world(fail_commit=True);self.world_backend=w
        self.request(w);self.assertTrue(self.tick())
        state=pair.read_state()
        self.assertTrue(state['server_change']['rolled_back']);self.assertEqual(state['order'],['r1','r2']);self.assertEqual(state['policy_hash'],H1)
        self.assertEqual(w.logs[-1],'SERVER-PICK-FAILED VPN-SRV-017 (005-010-017): server change of the channel failed (tunnel 4192 openvpn): Kyiv -> Berlin, 48 -> 21 ms; rolled back')
        # a finished return (ROLLED-BACK with its pair context) is renamed with the session: the cleanup's check holds
        from pair_policy import transition,metadata,state_order_matches
        context=transition(w.selection,['r1','r2'],'target')
        journal={'tx':'cc'*16,'phase':'ROLLED-BACK','before':['r1','r2'],'after':['r2','r1'],'restored_order':['r1','r2'],'hash':H1,
                 'source':w.selection['source']['id'],'target':w.selection['target']['id'],'pair_transition':context}
        value,renamed=S.rebind(pair.read_state(),journal,['r1','r2_2016'],H2,'openvpn:40354_2016')
        self.assertEqual(metadata(renamed)['session_order'],value['order']);self.assertEqual(renamed['hash'],value['policy_hash'])
        self.assertEqual(renamed['after'],['r2_2016','r1']);self.assertTrue(state_order_matches(value,renamed,(['r1','r2_2016'],H2)))

    def test_a_foreign_lan_edit_during_the_change_is_never_adopted_as_our_own(self):
        # F-27: the whole network identity is compared; only the selected interface's config may name the from/to server
        w=self.world();self.world_backend=w;sid=pair.intent()['id']
        lan={'.name':'lan','ipaddr':'192.168.8.1'}
        rows=lambda:[lan]+w.rows()
        p=patch.object(pair,'network',side_effect=rows);p.start();self.addCleanup(p.stop)
        whole=lambda rows,managed=None:sha(json.dumps([{k:v for k,v in r.items() if k!='disabled'} for r in rows],sort_keys=True))
        p=patch.object(pair,'normalized_network',side_effect=whole);p.start();self.addCleanup(p.stop)
        state=pair.read_state();state['network_identity']=whole(rows());pair.save(state)
        self.assertTrue(pair.server_network_delta_only(state,rows(),state['interfaces'],'ovpnclient1','openvpn'))
        # the own write alone is explainable
        self.request(w);self.assertTrue(self.tick())
        self.assertEqual(pair.read_state()['order'],['r1','r2_2016'],'rebound: only the selected interface changed')
        self.assertEqual(pair.read_state()['network_identity'],whole(rows()))
        # a second change with a LAN edit made meanwhile: not ours, the session keeps its baseline
        w.healthy['openvpn:40354_2016']=True;self.clock[0]+=5;self.assertTrue(self.tick());self.clock[0]+=2;self.assertTrue(self.tick())
        self.assertNotIn('server_change',pair.read_state())
        before=pair.read_state();self.clock[0]+=3600
        self.request(w,**{'from':'40354_2016','to':'40354_2011'},profile_id='2011')
        original=w.run
        def run(argv,seconds):
            rc,out=original(argv,seconds)
            if ' '.join(argv)=='uci commit network':lan['ipaddr']='192.168.9.1'  # the owner's edit lands with our commit
            return rc,out
        w.io['exec']=run
        self.assertTrue(self.tick())
        state=pair.read_state()
        self.assertEqual(state['network_identity'],before['network_identity'],'the foreign LAN edit was not absorbed')
        self.assertEqual(state['order'],before['order']);self.assertEqual(state['policy_hash'],before['policy_hash'])
        self.assertEqual(json.loads(w.files['/run/'+S.EVENT])['tunnels'][0]['code'],'SERVER-PICK-FAILED')
        self.assertFalse(pair.server_network_delta_only(state,rows(),state['interfaces'],'ovpnclient1','openvpn'))

    def test_only_the_tunnels_rule_may_change_and_only_its_server_fields(self):
        # F-27: a named rule keeps its id when its options change; the section comparison still sees a foreign edit
        before=[{'.name':'global','.type':'policy','enabled':'1'},{'.name':'cfg0456cd','.type':'rule','via':'ovpnclient1','group_id':'40354','client_id':'2020'},
                {'.name':'cfg0123ab','.type':'rule','via':'wgclient1','group_id':'10004','peer_id':'2002'}]
        own=copy.deepcopy(before);own[1].update(client_id='2016');own[1].pop('peer_id',None)
        self.assertTrue(S.policy_delta_only(before,own,'cfg0456cd'))
        self.assertTrue(S.policy_delta_only(before,before,'cfg0456cd'))
        other=copy.deepcopy(before);other[2]['peer_id']='2000'
        self.assertFalse(S.policy_delta_only(before,other,'cfg0456cd'),'another profile changed')
        option=copy.deepcopy(own);option[1]['killswitch']='0'
        self.assertFalse(S.policy_delta_only(before,option,'cfg0456cd'),'a non-server option of our rule changed')
        moved=copy.deepcopy(own);moved[1],moved[2]=moved[2],moved[1]
        self.assertFalse(S.policy_delta_only(before,moved,'cfg0456cd'),'order changed')
        self.assertFalse(S.policy_delta_only(before,own+[{'.name':'x','.type':'rule'}],'cfg0456cd'),'a rule added')
        self.assertFalse(S.policy_delta_only(before,own,None))


    # ---- a12-60 (MT3000 19.11.2026 13:58: the owner's in-tunnel server switch was never executed): one row per tunnel ----------
    def rows_file(self,w,*rows):w.files['/run/'+S.CHANGE]=json.dumps({'rows':{str(r['tunnel_id']):r for r in rows}})

    def reserve_row(self,**over):
        row={'time':self.clock[0],'tunnel_id':4192,'protocol':'openvpn','interface':'ovpnclient1','section':'cfg0456cd','from':'40354_2020','to':'40354_2016',
             'group_id':'40354','profile_id':'2016','from_ms':48,'to_ms':21,'from_location':'Kyiv','to_location':'Berlin'};row.update(over);return row

    def source_row(self,**over):
        row={'time':self.clock[0]-5,'tunnel_id':5841,'protocol':'wireguard','interface':'wgclient1','section':'cfg0123ab','from':'10004_2002','to':'10004_2000',
             'group_id':'10004','profile_id':'2000','from_ms':30,'to_ms':22,'from_location':'Berlin','to_location':'Frankfurt'};row.update(over);return row

    def logged(self,w,code):return sum(1 for line in w.logs if line.startswith(code+':'))

    def test_carrying_source_and_idle_reserve_both_failed_the_reserve_request_survives(self):
        w=self.world();self.world_backend=w;self.rows_file(w,self.source_row(),self.reserve_row())
        self.assertTrue(self.tick())
        self.assertEqual(self.writes(w),6,'the reserve was changed')
        self.assertEqual(pair.read_state()['server_change']['to']['id'],'openvpn:40354_2016')
        self.assertEqual(self.logged(w,'SERVER-PICK-CARRYING'),1,'the carrying source: an event, logged once')
        stamp=json.loads(w.files['/run/'+S.STATE])
        self.assertEqual(stamp['taken_by']['4192'],self.clock[0]);self.assertNotIn('5841',stamp['taken_by'])
        w.healthy['openvpn:40354_2016']=True
        for _ in range(3):self.clock[0]+=5;self.assertTrue(self.tick())
        event=json.loads(w.files['/run/'+S.EVENT]);self.assertEqual((event['tunnels'][0]['code'],event['tunnels'][0]['tunnel_id']),('SERVER-PICKED',4192))
        self.assertEqual(self.logged(w,'SERVER-PICK-CARRYING'),1,'rate limited: still one line')

    def test_an_unchanged_refused_row_is_shown_once_per_10_minutes(self):
        w=self.world();self.world_backend=w;self.rows_file(w,self.source_row(time=self.clock[0]))
        for _ in range(4):self.assertTrue(self.tick());self.clock[0]+=2
        self.assertEqual(self.writes(w),0);self.assertEqual(self.logged(w,'SERVER-PICK-CARRYING'),1)
        event=json.loads(w.files['/run/'+S.EVENT]);self.assertEqual((event['tunnels'][0]['code'],event['tunnels'][0]['tunnel_id']),('SERVER-PICK-CARRYING',5841))
        self.assertEqual(S.events(event,None,S.OUTCOME_CODES)[0]['code'],'SERVER-PICK-CARRYING');self.assertEqual(S.events(event,None),[])
        self.clock[0]+=S.NOTE_EVERY;self.rows_file(w,self.source_row(time=self.clock[0]))
        self.assertTrue(self.tick());self.assertEqual(self.logged(w,'SERVER-PICK-CARRYING'),2,'after 10 minutes once more')

    def test_deferred_is_an_event_too(self):
        w=self.world();self.world_backend=w;self.rows_file(w,self.reserve_row())
        for _ in range(3):self.assertFalse(pair.server_start(w,pair.read_state(),self.settings,self.revision,{'phase':'APPLYING'}))
        self.assertEqual(self.writes(w),0);self.assertEqual(self.logged(w,'SERVER-PICK-DEFERRED'),1)
        self.assertEqual(json.loads(w.files['/run/'+S.EVENT])['tunnels'][0]['code'],'SERVER-PICK-DEFERRED')

    def test_the_old_single_row_file_is_read_and_a_taken_row_runs_once(self):
        w=self.world();self.world_backend=w;self.request(w)
        self.assertTrue(self.tick());self.assertEqual(self.writes(w),6)
        taken=json.loads(w.files['/run/'+S.STATE])['taken_by']['4192']
        self.rows_file(w,self.reserve_row(time=taken));self.clock[0]+=1;self.tick()
        self.assertEqual(sum(1 for line in w.exec if line.startswith('uci set')),4,'the change is made once')

    def test_hand_put_none_with_an_unreadable_file_is_false_and_retried(self):
        w=self.world();now=self.clock[0]
        self.assertTrue(S.hand_put(w.io,5841,self.source_row(),now))
        def boom(path):raise OSError('unreadable')
        io=dict(w.io);io['read']=boom
        self.assertFalse(S.hand_put(io,5841,None,now),'the file may still hold the row')
        self.assertFalse(S.hand_put(io,4192,self.reserve_row(),now),'the row of another tunnel is never overwritten by an unreadable read')
        self.assertTrue(S.hand_put(w.io,5841,None,now),'readable again: dropped')

    def test_hand_file_is_read_merged_and_per_tunnel(self):
        w=self.world();now=self.clock[0]
        self.assertTrue(S.hand_put(w.io,5841,self.source_row(),now));self.assertTrue(S.hand_put(w.io,4192,self.reserve_row(),now))
        self.assertEqual([r['tunnel_id'] for r in S.hand_rows(w.files['/run/'+S.CHANGE])],[5841,4192],'both rows, oldest first')
        self.assertTrue(S.hand_put(w.io,5841,None,now));self.assertEqual([r['tunnel_id'] for r in S.hand_rows(w.files['/run/'+S.CHANGE])],[4192])
        self.assertTrue(S.hand_put(w.io,4192,None,now+S.REQUEST_AGE+1));self.assertEqual(S.hand_rows(w.files['/run/'+S.CHANGE]),[],'rows older than REQUEST_AGE go')


if __name__=='__main__':unittest.main()
