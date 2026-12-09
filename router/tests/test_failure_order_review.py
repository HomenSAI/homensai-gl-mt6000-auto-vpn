"""Review LOGIC-71 (F1-F8, private/codex-review/LOGIC-71-REVIEW.md): the limit server_first_wait covers the probe, the connect window and the
rollback (virtual clock, the reviewer's scenarios), a refusal known beforehand ends the episode, the episode is keyed by the interface,
a change that did not come up is not rolled back, the waiting blockers do not hold the pair after a spent attempt, gap_starve is an
option. Lua twin: tests/lua/test_failure_order_review.lua."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'files/usr/lib/homensai-vpn'))
import channel_model as CM  # noqa: E402
import pair_auto as pair  # noqa: E402
import server_pick as S  # noqa: E402

SOURCE='wireguard:peer_2074'


class Memory:
    def __init__(self):self.files={};self.logs=[]
    def io(self):
        return {'runtime':'/run','read':self.files.get,'write':lambda p,t:self.files.__setitem__(p,t) is None,
                'exec':lambda argv,t=None:(1,''),'log':self.logs.append}


class Clock:
    def __init__(self,t):self.t=t
    def __call__(self):return self.t


class StepBase(unittest.TestCase):
    SETTINGS={'server_pick':'1'}

    def setUp(self):
        pair.server_first_reset()
        self.mem=Memory();self.published=[];self.logs=[]
        self.state={'id':'s1','policy_roles':{'source_id':SOURCE,'target_id':'openvpn:40354_2037'}}
        self.mem.files['/run/'+S.CHANGE]=json.dumps({'rows':{'2':{'time':99.0,'tunnel_id':2,'interface':'wgclient2'}}})
        self.p=[patch.object(pair,'SERVER_IO',self.mem.io()),patch.object(pair,'_log',self.logs.append),
                patch('native_switch.publish',side_effect=self.published.append),patch.object(S,'wan_ok',return_value=True)]
        for p in self.p:p.start()
        self.addCleanup(lambda:[p.stop() for p in self.p])

    def step(self,now,settings=None,started=False,ident=SOURCE,state=None):
        with patch.object(pair,'server_start',return_value=started) as ss:
            got=pair.server_first_step(Mock(),state or self.state,settings if settings is not None else self.SETTINGS,1,{},ident,'wgclient2',now)
        return got,ss


class Proof(StepBase):
    """F2: wait only with a proof that a change is possible."""
    def test_no_hand_off_and_no_round_after_the_failure_waits_3_s_only(self):
        self.mem.files.pop('/run/'+S.CHANGE)
        self.assertTrue(self.step(100.0)[0]);self.assertTrue(self.step(102.9)[0])
        got,ss=self.step(103.0)
        self.assertFalse(got,'nothing proves a change is possible: the pair switches, no 10 s for nothing');ss.assert_not_called()
        self.assertTrue(any('no hand-off' in x for x in self.logs))

    def test_a_round_after_the_failure_is_a_proof_too(self):
        self.mem.files.pop('/run/'+S.CHANGE)
        self.mem.files['/run/'+S.RESULT]=json.dumps({'time':100.5,'tunnels':[]})
        self.assertTrue(self.step(100.0)[0]);self.assertTrue(self.step(105.0)[0])
        self.mem.files['/run/'+S.RESULT]=json.dumps({'time':99.0,'tunnels':[]})
        pair.server_first_reset()
        self.assertTrue(self.step(100.0)[0]);self.assertFalse(self.step(104.0)[0],'a round older than the failure proves nothing')

    def test_a_hand_off_already_taken_is_no_proof(self):
        self.mem.files['/run/'+S.STATE]=json.dumps({'taken_by':{'2':99.0}})
        self.assertTrue(self.step(100.0)[0]);self.assertFalse(self.step(103.0)[0])

    def test_a_refusal_known_beforehand_ends_the_episode_at_once(self):
        with patch.object(pair,'server_first_refusal',return_value='SERVER-PICK-LIMIT'):
            got,ss=self.step(100.0)
        self.assertFalse(got);ss.assert_not_called()
        self.assertTrue(any('the change is refused: SERVER-PICK-LIMIT' in x for x in self.logs))

    def test_the_dry_run_of_the_gate_lets_a_manual_committed_journal_through(self):
        backend=Mock();backend.attest_policy.return_value={'verified':True,'role':'target'}
        state={'phase':'RUNNING','policy_roles':{'source_id':'a','target_id':'b'}}
        manual={'phase':'COMMITTED','manual_request_id':'m1'}
        with patch.object(pair,'server_interfaces',return_value=('wgclient2','ovpnclient1',set())), patch('pair_policy.current_role',return_value='target'), \
             patch('native_switch.key_unaccepted',return_value=None):
            self.assertIsNone(pair.server_first_refusal(backend,state,{},manual,'ovpnclient1'),'the owner chose the reserve: only its server changes')
            # a12-71 held-reserve (owner 23.11.2026, golden rule; stand -71 P1): the owner's hold HELD-ON-RESERVE keeps the channel, not the server
            self.assertIsNone(pair.server_first_refusal(backend,state,{},{'phase':'HELD-ON-RESERVE','manual_request_id':'m1'},'ovpnclient1'))
            self.assertIn('role-not-allowed',pair.server_first_refusal(backend,state,{},{'phase':'RESTORING'},'ovpnclient1'),'a transition in progress is never changed')
            self.assertEqual(pair.server_first_refusal(backend,dict(state,phase='HELD'),{},manual,'ovpnclient1'),'session-not-running')
        with patch.object(pair,'server_interfaces',return_value=('wgclient2','ovpnclient1',set())), patch('pair_policy.current_role',return_value='target'), \
             patch('native_switch.key_unaccepted',return_value='KEY-NOT-ACCEPTED'):
            self.assertEqual(pair.server_first_refusal(backend,state,{},manual,'ovpnclient1'),'key-not-accepted')
        backend.attest_policy.return_value=None
        self.assertIsNone(pair.server_first_refusal(backend,state,{},manual,'ovpnclient1'),'the kernel proof is not known: the hand-off gate decides')

    def test_a_wan_class_diagnosis_neither_waits_nor_touches_the_tunnel(self):
        with patch.object(pair,'server_first_step',return_value=True) as step:
            self.assertFalse(pair.server_first_guarded(True,1,2));step.assert_not_called()
            self.assertTrue(pair.server_first_guarded(False,1,2));step.assert_called_once_with(1,2)


class HeldReserve(StepBase):
    """a12-71 held-reserve (owner 23.11.2026, golden rule: the servers of the SAME channel one after another, another protocol only when none is
    left; stand -71 P1: the OpenVPN reserve held by the owner (HELD-ON-RESERVE) left for WG with 9 live OpenVPN servers, 2 of 2). Lua twin:
    tests/lua/test_failure_order_review.lua."""
    HELD={'phase':'HELD-ON-RESERVE','manual_request_id':'m1'}

    def setUp(self):
        super().setUp()
        self.backend=Mock()
        self.state={'id':'s1','phase':'RUNNING','policy_roles':{'source_id':SOURCE,'target_id':'openvpn:40354_2043'}}
        self.mem.files.pop('/run/'+S.CHANGE)
        self.extra=[patch.object(pair,'server_interfaces',return_value=('wgclient1','ovpnclient3',set())),patch('pair_policy.current_role',return_value='target'),
                    patch('native_switch.key_unaccepted',return_value=None)]
        for p in self.extra:p.start()
        self.addCleanup(lambda:[p.stop() for p in self.extra])

    def walk(self,interface,role,journal,candidates,hand=True,hold=None,now=100.0):
        self.backend.attest_policy.return_value={'verified':True,'role':role}
        state=dict(self.state,manual_hold=hold) if hold else self.state
        self.mem.files['/run/'+S.RESULT]=json.dumps({'time':now-0.5,'tunnels':[{'interface':interface,'tunnel_id':4192,'protocol':'openvpn' if interface.startswith('ovpn') else 'wireguard',
            'current':'40354_2043','candidates':[{'profile':'40354_2043'}]+candidates}]})
        if hand:self.mem.files['/run/'+S.CHANGE]=json.dumps({'rows':{'4192':{'time':now-1,'tunnel_id':4192,'interface':interface}}})
        with patch.object(pair,'server_start',return_value=True) as ss:
            got=pair.server_first_step(self.backend,state,self.SETTINGS,1,journal,'openvpn:40354_2043',interface,now)
        return got,ss

    def test_held_openvpn_reserve_changes_to_the_next_openvpn_server(self):
        got,ss=self.walk('ovpnclient3','target',self.HELD,[{'profile':'40354_2041','alive':True,'latency_ms':28}],hold='target')
        self.assertTrue(got,'the pair does not switch: the next server of the same channel is tried');ss.assert_called_once()
        self.assertEqual(ss.call_args.kwargs.get('first'),'ovpnclient3')
        self.assertFalse(any('refused' in x for x in self.logs))

    def test_every_server_of_the_held_openvpn_channel_dead_the_pair_goes_to_wireguard(self):
        got,ss=self.walk('ovpnclient3','target',self.HELD,[{'profile':'40354_2041','alive':False},{'profile':'40354_2065','alive':False}],hand=False,hold='target')
        self.assertFalse(got,'no live server is left in the channel: only now the other protocol');ss.assert_not_called()
        self.assertTrue(any('no live or unverified server left in the channel' in x for x in self.logs),self.logs)
        self.assertFalse(any('role-not-allowed' in x for x in self.logs),'not refused by the role: the channel is dead')

    def test_held_primary_wireguard_changes_to_the_next_wireguard_server(self):
        """the owner holds the primary (manual_hold source, no open journal): its server changes too, the hold stays"""
        self.state['policy_roles']['source_id']='wireguard:peer_2074'
        with patch.object(pair,'server_interfaces',return_value=('wgclient1','ovpnclient3',set())):
            got,ss=self.walk('wgclient1','source',{},[{'profile':'40354_2041','alive':True,'latency_ms':30}],hold='source')
        self.assertTrue(got);ss.assert_called_once();self.assertEqual(ss.call_args.kwargs.get('first'),'wgclient1')

    def test_a_transition_in_progress_is_still_refused(self):
        got,ss=self.walk('ovpnclient3','target',{'phase':'RESTORING'},[{'profile':'40354_2041','alive':True}],hold='target')
        self.assertFalse(got);ss.assert_not_called();self.assertTrue(any('role-not-allowed' in x for x in self.logs))


class Episode(StepBase):
    """F6: the key is the interface; the record ends with time and with the session."""
    def test_a_spent_attempt_releases_the_waiting_blockers(self):
        self.assertFalse(pair.server_first_tried(100.0))
        pair.SERVER_FIRST_STATE['wgclient2']={'since':90.0,'tried':True,'seen':99.0,'wait':10}
        self.assertTrue(pair.server_first_tried(100.0));self.assertFalse(pair.server_first_tried(130.0))
        pair.GAP_STARVE.clear()
        with patch.object(pair,'plane_row',return_value={}), patch.object(pair,'_log',self.logs.append):
            self.assertTrue(pair.gap_broken({},{},['PROFILE-IDENTITY-CHANGED'],100.0,episode=True),'E1: no journal, no 30 s of waiting')
        self.assertTrue(any('the pair switches' in x for x in self.logs))

    def test_the_starve_time_is_the_owners_option(self):
        pair.GAP_STARVE.clear()
        s={'gap_starve':'12'}
        with patch.object(pair,'plane_row',return_value={}), patch.object(pair,'_log',self.logs.append):
            self.assertFalse(pair.gap_broken(s,{},['VENDOR-WORKER-BUSY'],100.0));self.assertFalse(pair.gap_broken(s,{},['VENDOR-WORKER-BUSY'],111.9))
            self.assertTrue(pair.gap_broken(s,{},['VENDOR-WORKER-BUSY'],112.0))
        self.assertEqual([CM.gap_starve_seconds(x) for x in ({},{'gap_starve':9},{'gap_starve':121},{'gap_starve':'x'},{'gap_starve':120})],[30,30,30,30,120])


class VirtualClock(StepBase):
    """F1: the limit covers the probe, the connect window and the rollback - the reviewer's scenarios on a virtual clock."""
    def setUp(self):
        super().setUp()
        self.clock=Clock(100.0);self.probes=[]
        self.backend=Mock();self.backend.attest_policy.return_value={'verified':True,'role':'source'};self.backend.order.return_value=['a','b']
        self.backend.policy.side_effect=ValueError('no policy')
        self.state.update(phase='RUNNING')
        self.saved=[]
        self.row=None
        patches=[patch('time.time',self.clock),patch.object(S,'clock_ok',return_value=True),patch.object(S,'vendor_busy',return_value=False),
                 patch.object(S,'account_blocked',return_value=None),patch.object(S,'budget_full',return_value=False),
                 patch.object(pair,'server_interfaces',return_value=('wgclient2','ovpnclient1',{'wgclient2','ovpnclient1'})),
                 patch('native_switch.key_unaccepted',return_value=None),patch.object(pair,'save',side_effect=lambda st:self.saved.append(dict(st))),
                 patch.object(pair,'_server_publish'),patch.object(pair,'server_apply',return_value=S.PICKED),
                 patch.object(pair,'intent',return_value={'mode':'on','revision':1}),patch('auto_control.revision_locked',return_value=1),
                 patch('pair_policy.rest_order_matches',return_value=True),patch('pair_policy.state_order_matches',return_value=True),
                 patch.object(S,'claim',side_effect=self.claim),patch.object(S,'probe_full',side_effect=self.probe)]
        for p in patches:p.start();self.addCleanup(p.stop)
        self.verdict=('silent','');self.duration=12.0;self.fresh=False
        import server_health
        p=patch.object(server_health,'fresh_ok',side_effect=lambda *a,**k:self.fresh);p.start();self.addCleanup(p.stop)
        p=patch.object(server_health,'note_probe');p.start();self.addCleanup(p.stop)

    def put_row(self,protocol,at=99.0):
        self.row={'time':at,'tunnel_id':2,'section':'cfg','protocol':protocol,'interface':'wgclient2','from':'x','to':'y','group_id':'10004','profile_id':'2001'}
        self.mem.files['/run/'+S.CHANGE]=json.dumps({'rows':{'2':self.row}})

    def claim(self,io,row,now):
        return {'tunnel':{'tunnel_id':2,'interface':'wgclient2','protocol':row['protocol'],'section':'cfg'},'target':{'group_id':'10004','profile_id':'2001'},
                'previous':{'group_id':'10004','profile_id':'2000'}}

    def probe(self,io,tunnel,target,lock_wait=None):
        self.probes.append(self.clock.t);self.clock.t+=self.duration
        return self.verdict

    def run_step(self,settings,since=100.0,at=None,protocol='wireguard'):
        """The failure is decided at `since` (nothing but the wait yet), the hand-off is there and the step is asked again at `at`."""
        self.mem.files.pop('/run/'+S.CHANGE,None)
        self.clock.t=since
        with patch.object(pair,'server_start',return_value=False):pair.server_first_step(self.backend,self.state,settings,1,{},SOURCE,'wgclient2',since)
        self.put_row(protocol);self.clock.t=since if at is None else at
        return pair.server_first_step(self.backend,self.state,settings,1,{},SOURCE,'wgclient2',self.clock.t)

    def test_a_call_at_9_5_s_with_a_20_s_openvpn_probe_never_starts_the_probe(self):
        self.duration=20.0
        got=self.run_step({'server_pick':'1','server_first_wait':'10'},at=109.5,protocol='openvpn')
        self.assertFalse(got);self.assertEqual(self.probes,[],'the probe (20 s) does not fit into the 0.5 s left')
        self.assertLessEqual(self.clock.t-100.0,10.0+1.0,'the pair switches within wait + a small allowance')
        taken=json.loads(self.mem.files['/run/'+S.STATE])['taken_by']['2']
        self.assertEqual(taken,99.0,'the hand-off is taken: the row is not tried again')

    def test_a_limit_of_10_s_does_not_begin_a_wireguard_probe_that_cannot_end_in_time(self):
        got=self.run_step({'server_pick':'1','server_first_wait':'10'})
        self.assertFalse(got);self.assertEqual(self.probes,[]);self.assertEqual(self.clock.t,100.0)

    def test_a_server_that_answered_a_probe_lately_is_changed_to_without_a_new_probe(self):
        self.fresh=True
        got=self.run_step({'server_pick':'1','server_first_wait':'10'})
        self.assertTrue(got);self.assertEqual(self.probes,[])
        pending=[s for s in self.saved if 'server_change' in s][0]['server_change']
        self.assertTrue(pending['first']);self.assertEqual(pending['deadline'],110.0,'the connect window ends with the limit')

    def test_the_connect_window_of_a_probed_change_ends_with_the_limit(self):
        self.verdict=('ok','');self.duration=20.0
        got=self.run_step({'server_pick':'1','server_first_wait':'30'},protocol='openvpn')
        self.assertTrue(got)
        pending=[s for s in self.saved if 'server_change' in s][0]['server_change']
        self.assertEqual(pending['deadline'],130.0,'max(probe end + 5, since + wait)')

    def test_a_change_that_did_not_come_up_is_not_rolled_back(self):
        """F1-3/F4: the old server is dead too, the pair switches; nothing restarts the carrying tunnel again."""
        state={'phase':'RUNNING','server_change':{'phase':'CONNECTING','first':True,'role':'source','started':100.0,'deadline':110.0,'tunnel_id':2,
               'protocol':'wireguard','section':'cfg','interface':'wgclient2','from':{'group_id':'10004','profile_id':'2000'},
               'to':{'group_id':'10004','profile_id':'2001','id':'wireguard:peer_2001'},'change':None,'request':99.0}}
        self.backend.health.return_value=False
        self.clock.t=111.0
        with patch.object(pair,'server_health_note',return_value=None), patch.object(pair,'server_reject') as reject, \
             patch.object(pair,'server_no_handshake',return_value=False), patch.object(S,'interface_up',return_value=False), patch.object(S,'event'):
            self.assertTrue(pair.server_pending(self.backend,state,{'server_pick':'1'},1))
        pair.server_apply.assert_not_called()
        self.assertEqual(state['server_change']['phase'],'SETTLING');self.assertIs(state['server_change']['rolled_back'],False);self.assertIs(state['server_change'].get('kept'),True)
        reject.assert_called_once()


UCI_RP="""route_policy.cfg0123ab=rule
route_policy.cfg0123ab.tunnel_id='5841'
route_policy.cfg0123ab.via_type='wireguard'
route_policy.cfg0123ab.via='wgclient1'
route_policy.cfg0123ab.group_id='10004'
route_policy.cfg0123ab.peer_id='2002'
route_policy.cfg0123ab.mark='0x1000'
route_policy.cfg0123ab.profiles='/etc/vpn_profiles.d/profile5841'
"""
IFACE='wgclient1'
IDENT='wireguard:peer_2002'


class Walk(StepBase):
    """Owner 23.11.2026 (2nd decision): FIRST ALL servers of the protocol, only then the other protocol. No attempt limit per episode; every failed
    candidate leaves the walk to the next one (live first, then unverified); known dead ones are skipped; the total limit is a guard (default none)."""
    def setUp(self):
        super().setUp()
        self.mem.files.pop('/run/'+S.CHANGE,None)
        cands=[{'profile':'10004_2002','alive':True,'latency_ms':10},{'profile':'10004_2000','alive':True,'latency_ms':20},
               {'profile':'10004_2003','alive':True,'latency_ms':30},{'profile':'10004_2004','alive':None,'latency_ms':None},
               {'profile':'10004_2005','alive':False,'latency_ms':None}]
        self.mem.files['/run/'+S.RESULT]=json.dumps({'time':99.0,'tunnels':[{'tunnel_id':5841,'protocol':'wireguard','interface':IFACE,'current':'10004_2002','candidates':cands}]})
        io=self.mem.io();io['persist']='/etc/hv';io['exec']=lambda argv,t=None:(0,UCI_RP) if argv[:4]==['uci','-q','-X','show'] else (1,'')
        p=patch.object(pair,'SERVER_IO',io);p.start();self.addCleanup(p.stop)
        p=patch.object(pair,'server_first_refusal',return_value=None);p.start();self.addCleanup(p.stop)
        self.tried=[];self.io=io

    def fake_start(self,*a,**k):
        rows=[r for r in S.hand_rows(self.io['read']('/run/'+S.CHANGE)) if r['interface']==k['first']]
        row=rows[0];self.tried.append(row['to'])
        S.reject(self.io,row['tunnel_id'],row['to'],row['time'],count=False);S.record(self.io,row['tunnel_id'],row['time'],taken=row['time'],count=False)
        k['outcome']['failed']=True
        return False

    def walk(self,settings=None,step=1.0,passes=20):
        for i in range(passes):
            with patch.object(pair,'server_start',side_effect=self.fake_start):
                if not pair.server_first_step(Mock(),self.state,settings or self.SETTINGS,1,{},IDENT,IFACE,100.0+i*step):return i
        return None

    def test_every_server_of_the_channel_is_tried_in_turn_then_the_pair_switches(self):
        self.assertEqual(self.walk(),3,'three passes keep the pair, the fourth finds no server left')
        self.assertEqual(self.tried,['10004_2000','10004_2003','10004_2004'],'live by latency first, then the unverified; the dead (alive false) never')
        self.assertFalse(any('SERVER-PICK-EXHAUSTED' in x or 'SERVER-PICK-LIMIT' in x for x in self.logs),'a12-71: a failed server is skipped, never counted towards the exhaustion: only an empty list ends the walk')

    def test_a_server_known_dead_by_the_background_check_is_skipped(self):
        import server_health as H
        st,_=H.fail(H.load(None),5841,'wireguard','10004_2000','WG-SERVER-SILENT',95)
        self.mem.files['/etc/hv/server-health.json']=H.encode(st)
        self.assertEqual(self.walk(),2);self.assertEqual(self.tried,['10004_2003','10004_2004'])
        self.assertTrue(any('no live or unverified server left' in x for x in self.logs),self.logs)
        st,_,_=H.ok(st,5841,'wireguard','10004_2000',98)  # it answered after the failure: alive again
        self.mem.files['/etc/hv/server-health.json']=H.encode(st);pair.server_first_reset();self.tried.clear()
        self.assertEqual(self.walk(),1);self.assertEqual(self.tried,['10004_2000'],'alive again; the two tried before stay rejected')

    def test_the_budget_of_changes_spent_and_the_exhaustion_do_not_stop_the_walk(self):
        """a12-71 (owner 23.11.2026, golden rule): the 4-per-hour limit and the 3-failures-per-hour stop belong to the better-server change only."""
        self.mem.files['/run/'+S.STATE]=json.dumps({'changes':{'5841':[90.0,91.0,92.0,93.0]},'exhausted':{'5841':90.0}})
        self.assertEqual(self.walk(),3);self.assertEqual(self.tried,['10004_2000','10004_2003','10004_2004'])
        self.assertFalse(any('SERVER-PICK-LIMIT' in x or 'SERVER-PICK-EXHAUSTED' in x for x in self.logs),self.logs)

    def test_no_ceiling_on_the_attempts_of_a_walk(self):
        """a12-71: MAX_FIRST_ATTEMPTS (12) is gone: a channel of 15 servers is walked through to its end (14 candidates), then the pair switches."""
        cands=[{'profile':'10004_%d'%(2002+i),'alive':None,'latency_ms':None} for i in range(15)]
        self.mem.files['/run/'+S.RESULT]=json.dumps({'time':99.0,'tunnels':[{'tunnel_id':5841,'protocol':'wireguard','interface':IFACE,'current':'10004_2002','candidates':cands}]})
        self.mem.files['/run/'+S.STATE]=json.dumps({'changes':{'5841':[90.0,91.0,92.0,93.0]},'exhausted':{'5841':90.0}})
        self.assertEqual(self.walk(passes=40),14);self.assertEqual(len(self.tried),14);self.assertEqual(len(set(self.tried)),14,'no server twice')
        self.assertTrue(any('no live or unverified server left' in x for x in self.logs),self.logs)

    def test_the_total_limit_is_a_guard_off_by_default(self):
        self.assertEqual(CM.server_first_total({}),0);self.assertEqual(CM.server_first_total({'server_first_total':'9'}),0)
        self.assertEqual(CM.server_first_total({'server_first_total':'60'}),60)
        s=dict(self.SETTINGS,server_first_total='10')
        self.assertEqual(self.walk(s,step=6.0),2,'the walk ends at the guard (12 s >= 10 s), not at the end of the list');self.assertEqual(self.tried,['10004_2000','10004_2003'])
        self.assertEqual(CM.server_first_decide({'on':True,'wan_ok':True,'evidence':'alive','elapsed':9999,'wait':None,'proof':True}),'WAIT')

    def test_wan_down_does_not_walk(self):
        with patch.object(S,'wan_ok',return_value=False):self.assertEqual(self.walk(),0)
        self.assertEqual(self.tried,[])

    def test_the_options_of_the_fresh_window_and_the_background_check(self):
        self.assertEqual([CM.server_first_fresh(x) for x in ({},{'server_first_fresh_s':'119'},{'server_first_fresh_s':901},{'server_first_fresh_s':'200'})],[300,300,300,200])
        self.assertEqual([CM.server_warm_on(x) for x in ({},{'server_warm':'0'},{'server_warm':False},{'server_warm':'1'})],[True,False,False,True])
        self.assertEqual([CM.server_warm_every(x) for x in ({},{'server_warm_every':'59'},{'server_warm_every':'100'},{'server_warm_every':'900'},{'server_warm_every':'900','server_first_fresh_s':'200'})],
                         [240,240,100,240,140],'the pace is never longer than the fresh window less 60 s')
        self.assertEqual(CM.server_first_wait({}),25)


class Warm(unittest.TestCase):
    """Owner 23.11.2026: the background check of the candidates (server_pick.warm_job): the best 2 alive candidates of every carrying WireGuard
    channel get the probe handshake; successes AND failures are the evidence the walk and the probe skip read; the account budget is kept."""
    PEERS=''.join("wireguard.peer_%d=peers\nwireguard.peer_%d.group_id='10004'\nwireguard.peer_%d.location='X'\nwireguard.peer_%d.end_point='5.6.7.%d:51820'\n"
                  "wireguard.peer_%d.public_key='P%d='\nwireguard.peer_%d.private_key='K%d='\nwireguard.peer_%d.address_v4='10.5.0.2/16'\nwireguard.peer_%d.allowed_ips='0.0.0.0/0'\n"
                  %((n,)*3+(n,n%250)+(n,n,n,n,n,n)) for n in (2002,2000,2003,2004))

    def setUp(self):
        self.files={'/run/ntp-synced':'1','/etc/vpn_profiles.d/profile5841':'10004_2002\n10004_2000\n10004_2003\n10004_2004\n'}
        self.probes=[];self.rc={}
        cands=[{'profile':'10004_2002','alive':True,'latency_ms':10},{'profile':'10004_2000','alive':True,'latency_ms':20},
               {'profile':'10004_2003','alive':True,'latency_ms':30},{'profile':'10004_2004','alive':True,'latency_ms':40}]
        self.published={'time':99900.0,'tunnels':[{'tunnel_id':5841,'protocol':'wireguard','interface':'wgclient1','current':'10004_2002','candidates':cands}],
                        'accounts':[{'account':'wireguard:10004','used':3,'limit':10}]}
        def run(argv,seconds):
            if argv[:4]==['uci','-q','-X','show']:return (0,UCI_RP if argv[4]=='route_policy' else self.PEERS.replace('\\n','\n') if argv[4]=='wireguard' else '')
            if argv[3:4]==['wg_probe']:self.probes.append((argv[4],argv[-1]));return self.rc.get(argv[4],0),''
            return 1,''
        self.io={'runtime':'/run','persist':'/etc/hv','read':self.files.get,'write':lambda p,t:self.files.__setitem__(p,t) is None,'exec':run,'wan':lambda:'eth1'}
        self.req={'warm':True,'warm_only':True,'enabled':True,'pair':['wgclient1','ovpnclient1'],'every':240,'failed':[]}

    def go(self,**over):
        self.files['/run/'+S.RESULT]=json.dumps(self.published)
        return S.job(self.io,dict(self.req,**over),100000.0)

    def health(self):
        import server_health as H
        return H.read(self.io)['servers']

    def test_the_best_two_alive_candidates_are_probed_and_recorded_without_waiting_for_the_lock(self):
        out=self.go()
        self.assertEqual(self.probes,[('peer_2000','0'),('peer_2003','0')],'best by latency, the current server and the third never; lock_wait 0')
        h=self.health();self.assertEqual(h['5841:10004_2000']['last_ok'],100000);self.assertNotIn('5841:10004_2004',h)
        self.assertIsNone(out['skip']);self.assertIn('/run/'+S.WARM_STAMP,self.files)

    def test_a_success_younger_than_one_pace_is_not_probed_again(self):
        import server_health as H
        st,_,_=H.ok(H.load(None),5841,'wireguard','10004_2000',99900);self.files['/etc/hv/server-health.json']=H.encode(st)
        self.go();self.assertEqual([p[0] for p in self.probes],['peer_2003'])

    def test_a_failed_probe_is_the_evidence_that_the_walk_skips_it(self):
        import server_health as H
        self.rc={'peer_2000':1}
        self.go();self.assertTrue(H.fresh_fail(self.io,5841,'10004_2000',100000,300));self.assertFalse(H.fresh_ok(self.io,5841,'10004_2000',100000,300))
        self.assertTrue(H.fresh_ok(self.io,5841,'10004_2003',100000,300),'the second candidate answered')

    def test_the_account_budget_is_kept_one_session_stays_for_the_change(self):
        self.published['accounts']=[{'account':'wireguard:10004','used':9,'limit':10}]
        self.go();self.assertEqual(self.probes,[],'9 of 10 used: the probe would take the last session the change itself needs')
        self.published['accounts']=[{'account':'wireguard:10004','used':8,'limit':10}]
        self.go();self.assertEqual(len(self.probes),2)

    def test_no_background_probe_while_a_channel_fails_without_wan_or_a_fresh_round_or_when_off(self):
        self.assertEqual(self.go(failed=['wgclient1'])['skip'],'failing')
        self.io['wan']=lambda:None;self.assertEqual(self.go()['skip'],'wan');self.io['wan']=lambda:'eth1'
        self.assertEqual(self.go(warm=False)['skip'],'off');self.assertEqual(self.go(enabled=False)['skip'],'off')
        self.files['/run/'+S.RESULT]=json.dumps(dict(self.published,time=1.0))
        self.assertEqual(S.job(self.io,self.req,100000.0)['skip'],'no-fresh-round')
        self.assertEqual(self.probes,[])

    def test_openvpn_is_not_probed_in_the_background(self):
        self.go(pair=['ovpnclient1']);self.assertEqual(self.probes,[],'no WireGuard tunnel in the pair: nothing (a12-69: an OpenVPN test opens a session)')


if __name__=='__main__':unittest.main()
