"""a12-71 ovwalk (owner 23.11.2026, golden rule: the servers of the SAME channel one after another, another protocol only when the channel has none
left; stand -71 test71-P2 O1: the OpenVPN reserve carried after an automatic switch, its server was blocked, every WireGuard server blocked too -
9 live OpenVPN servers and no change in 9 minutes, the LAN dead 10.7 min). The walk of the carrying reserve is entered from the committed decision
HOLD (the primary is not ready), not only from RESTORE-PRIMARY; the end of both channels is the honest code PAIR-NO-LIVE-SERVER.
Lua twin: tests/lua/test_ovwalk.lua over the same ovwalk_cases.json (reserve_failed_hold)."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'files/usr/lib/homensai-vpn'))
import channel_model as CM  # noqa: E402
import native_switch as native  # noqa: E402
import pair_auto as pair  # noqa: E402
import server_pick as S  # noqa: E402

CASES=json.loads((HERE/'ovwalk_cases.json').read_text(encoding='utf-8'))
RESERVE='openvpn:40354_2043'
SOURCE='wireguard:peer_2078'
UCI="""route_policy.cfgov=rule
route_policy.cfgov.tunnel_id='4192'
route_policy.cfgov.via_type='openvpn'
route_policy.cfgov.via='ovpnclient3'
route_policy.cfgov.group_id='40354'
route_policy.cfgov.client_id='2043'
route_policy.cfgov.mark='0x3000'
route_policy.cfgov.profiles='/etc/vpn_profiles.d/profile4192'
"""
HOLD_FAILED={'action':'HOLD','reason':'RESERVE-FAILED','reserve_healthy':False}


def round_text(now,wg_alive=False,ov_alive=(True,True,True)):
    ov=[{'profile':'40354_2043','alive':False}]+[{'profile':p,'alive':a,'latency_ms':l} for p,a,l in zip(('40354_2065','40354_2041','40354_2060'),ov_alive,(27,28,35))]
    wg=[{'profile':'10004_2078','alive':False}]+[{'profile':'10004_%d'%i,'alive':wg_alive and i==2081} for i in (2079,2080,2081,2074)]
    return json.dumps({'time':now-0.5,'tunnels':[{'interface':'ovpnclient3','tunnel_id':4192,'protocol':'openvpn','current':'40354_2043','candidates':ov},
                                                 {'interface':'wgclient1','tunnel_id':5841,'protocol':'wireguard','current':'10004_2078','candidates':wg}]})


class Base(unittest.TestCase):
    def setUp(self):
        pair.server_first_reset()
        self.files={};self.logs=[];self.tried=[];self.calls=[]
        io={'runtime':'/run','persist':'/etc/hv','read':self.files.get,'write':lambda p,t:self.files.__setitem__(p,t) is None,
            'exec':lambda argv,t=None:(0,UCI) if argv[:4]==['uci','-q','-X','show'] else (1,''),'log':self.logs.append}
        self.io=io
        self.backend=Mock();self.backend.attest_policy.return_value={'verified':True,'role':'target'}
        self.state={'id':'s1','phase':'RUNNING','policy_roles':{'source_id':SOURCE,'target_id':RESERVE}}
        self.journal={'phase':'COMMITTED','source':SOURCE,'target':RESERVE}
        for p in (patch.object(pair,'SERVER_IO',io),patch.object(pair,'_log',self.logs.append),patch.object(S,'wan_ok',return_value=True),
                  patch.object(pair,'server_interfaces',return_value=('wgclient1','ovpnclient3',set())),patch('pair_policy.current_role',return_value='target'),
                  patch('native_switch.key_unaccepted',return_value=None),patch('failure_diagnosis.diagnose',return_value={'suppress_switch':False})):
            p.start();self.addCleanup(p.stop)
        self.files['/run/'+S.RESULT]=round_text(100.0)

    def fake_start(self,*a,**k):
        """a change that did not come up (the old server is dead too): the candidate is rejected, the walk goes on with the next one"""
        self.calls.append(k.get('first'))
        rows=[r for r in S.hand_rows(self.files.get('/run/'+S.CHANGE)) if r['interface']==k['first']]
        row=rows[0];self.tried.append(row['to'])
        S.reject(self.io,row['tunnel_id'],row['to'],row['time'],count=False);S.record(self.io,row['tunnel_id'],row['time'],taken=row['time'],count=False)
        k['outcome']['failed']=True
        return False

    def walk(self,decision=HOLD_FAILED,dead=False,now=100.0,journal=None):
        self.files['/run/'+S.RESULT]=self.files['/run/'+S.RESULT]  # one round, as published
        with patch.object(pair,'server_start',side_effect=self.fake_start):
            return pair.committed_reserve_walk(self.backend,self.state,{'server_pick':'1'},1,journal or self.journal,decision,dead,{},now)


class Hold(unittest.TestCase):
    def test_reserve_failed_hold_on_the_shared_cases(self):
        for c in CASES['hold']:
            with self.subTest(c['name']):self.assertEqual(pair.reserve_failed_hold(c['decision'],c['dead'],c.get('monitor',False)),c['expect'])


class O1(Base):
    def test_the_failed_openvpn_reserve_walks_to_the_next_openvpn_server_while_every_wireguard_server_is_dead(self):
        got=self.walk()
        self.assertEqual(got,(True,None),'the pair does not switch: the next server of the same channel is tried');self.assertEqual(self.calls,['ovpnclient3'])
        self.assertEqual(self.tried,['40354_2065'],'the live server with the best latency first')

    def test_the_walk_goes_through_every_openvpn_server_then_the_honest_code_and_nothing_is_repeated(self):
        results=[self.walk(now=100.0+i) for i in range(3)]
        self.assertEqual(results,[(True,None)]*3);self.assertEqual(self.tried,['40354_2065','40354_2041','40354_2060'])
        self.assertFalse(any(CM.NO_LIVE_CODE in x for x in self.logs))
        got=self.walk(now=103.0)
        self.assertEqual(got,(False,CM.NO_LIVE_CODE),'no live server in either channel: an honest code, the reserve stays');self.assertEqual(len(self.calls),3)
        self.assertTrue(any(x.startswith(CM.NO_LIVE_CODE) for x in self.logs),self.logs)
        again=[self.walk(now=104.0+i) for i in range(5)]
        self.assertEqual(again,[(False,CM.NO_LIVE_CODE)]*5);self.assertEqual(len(self.calls),3,'no loop: no change is started again')
        self.assertEqual(sum(1 for x in self.logs if x.startswith(CM.NO_LIVE_CODE)),1,'one line per episode')
        self.assertEqual(sum(1 for x in self.logs if 'no live or unverified server left in the channel' in x),1)

    def test_a_live_wireguard_server_means_no_honest_code_the_pair_returns_when_the_primary_is_ready(self):
        self.files['/run/'+S.RESULT]=round_text(100.0,wg_alive=True)
        for i in range(3):self.walk(now=100.0+i)
        self.assertEqual(self.walk(now=103.0),(False,None),'the other protocol is the way out: the committed decision returns to it')

    def test_the_owner_hold_of_the_reserve_walks_too(self):
        held={'phase':'HELD-ON-RESERVE','manual_request_id':'m1','source':SOURCE,'target':RESERVE}
        self.assertEqual(self.walk(journal=held),(True,None));self.assertEqual(self.calls,['ovpnclient3'])

    def test_the_healthy_primary_keeps_the_return_after_the_walk(self):
        """the old path: RESTORE-PRIMARY (the primary is ready) - the walk first, the return only when the channel has none left"""
        restore={'action':'RESTORE-PRIMARY','reason':'RESERVE-FAILED-PRIMARY-VERIFIED'}
        self.assertEqual(self.walk(restore),(True,None))
        for i in range(1,3):self.walk(restore,now=100.0+i)
        self.assertEqual(self.walk(restore,now=103.0),(False,None),'the channel is empty: the pair returns to the primary (no honest code: it is not dead)')

    def test_an_observing_reserve_is_never_touched(self):
        for decision in ({'action':'OBSERVE','reason':'CLIENT-CONFIRMED'},{'action':'RESTORE-PRIMARY','reason':'PRIMARY-STABLY-RECOVERED'},
                         {'action':'HOLD','reason':'RESERVE-IDENTITY-UNKNOWN','reserve_healthy':None}):
            with self.subTest(decision):
                self.assertEqual(self.walk(decision),(False,None));self.assertEqual(self.calls,[])

    def test_an_unknown_identity_walks_only_on_the_live_data_plane_verdict(self):
        unknown={'action':'HOLD','reason':'RESERVE-IDENTITY-UNKNOWN','reserve_healthy':None}
        self.assertEqual(self.walk(unknown,dead=True),(True,None));self.assertEqual(self.calls,['ovpnclient3'])

    def test_a_health_unknown_reserve_walks_like_a_failed_one(self):
        unknown={'action':'HOLD','reason':'RESERVE-HEALTH-UNKNOWN','reserve_healthy':None}
        self.assertEqual(self.walk(unknown),(True,None));self.assertEqual(self.calls,['ovpnclient3'])

    def test_a_wan_class_diagnosis_neither_walks_nor_names_a_dead_channel(self):
        with patch('failure_diagnosis.diagnose',return_value={'suppress_switch':True}):
            self.assertEqual(self.walk(),(False,None))
        self.assertEqual(self.calls,[])

    def test_a_transition_in_progress_is_still_refused(self):
        got=self.walk(journal={'phase':'RESTORING','source':SOURCE,'target':RESERVE})
        self.assertEqual(got,(False,None));self.assertEqual(self.calls,[]);self.assertTrue(any('role-not-allowed' in x for x in self.logs))


class Nano(Base):
    """Nano review of OVWALK (ovwalk1): D1 an episode of a held reserve that ended LAPSED (protective total limit) is begun again; D2 the log of a held
    reserve does not say the pair switches; D3 the verdict of the data plane is a bool."""
    def walk_total(self,now,total='10'):
        with patch.object(pair,'server_start',side_effect=self.fake_start):
            return pair.committed_reserve_walk(self.backend,self.state,{'server_pick':'1','server_first_total':total},1,self.journal,HOLD_FAILED,False,{},now)

    def test_d1_a_lapsed_episode_of_the_held_reserve_is_begun_again_after_a_minute(self):
        self.files['/run/'+S.RESULT]=round_text(100.0)
        self.assertEqual(self.walk_total(100.0),(True,None))
        self.files['/run/'+S.RESULT]=round_text(112.0)
        self.assertEqual(self.walk_total(112.0),(False,None),'the total limit of 10 s is over: the walk of this episode ends')
        calls=len(self.calls)
        self.files['/run/'+S.RESULT]=round_text(150.0)
        self.assertEqual(self.walk_total(150.0),(False,None));self.assertEqual(len(self.calls),calls,'inside the minute nothing is started')
        self.files['/run/'+S.RESULT]=round_text(175.0)
        self.assertEqual(self.walk_total(175.0),(True,None),'a new episode: a live server of the channel is changed to');self.assertEqual(len(self.calls),calls+1)

    def test_d2_the_end_of_the_walk_of_a_held_reserve_does_not_say_the_pair_switches(self):
        for i in range(3):self.walk(now=100.0+i)
        self.walk(now=103.0)
        ended=[x for x in self.logs if x.startswith(CM.SERVER_FIRST_CODE) and 'no live or unverified server left' in x]
        self.assertEqual(len(ended),1);self.assertIn('the pair stays on it',ended[0]);self.assertNotIn('the pair switches',ended[0])

    def test_d2_a_return_to_a_ready_primary_still_says_the_pair_switches(self):
        restore={'action':'RESTORE-PRIMARY','reason':'RESERVE-FAILED-PRIMARY-VERIFIED'}
        for i in range(3):self.walk(restore,now=100.0+i)
        self.walk(restore,now=103.0)
        ended=[x for x in self.logs if x.startswith(CM.SERVER_FIRST_CODE) and 'no live or unverified server left' in x]
        self.assertEqual(len(ended),1);self.assertIn('the pair switches',ended[0])

    def test_d3_the_tick_passes_a_bool_to_the_walk(self):
        import inspect
        self.assertIn('dead_reserve is True,status,now)',inspect.getsource(pair.tick))


class QuickChange(Base):
    """Coordinator 23.11 (stand -71 test71-P1d d3: 22 s after the previous change the held reserve gave TUNNEL-DATA-SILENT, the monitor's hand-off was
    refused SERVER-PICK-CARRYING and nothing walked: BLOCKED / DEGRADED-ON-RESERVE RESERVE-IDENTITY-UNKNOWN). The monitor's own word that the carrying
    tunnel failed (an untaken hand-off of its interface, or TUNNEL-DATA-SILENT in the round) is evidence enough for the walk even when the identity of the
    reserve is unknown right after a change."""
    HELD={'phase':'HELD-ON-RESERVE','manual_request_id':'m1','source':SOURCE,'target':RESERVE}
    UNKNOWN={'action':'HOLD','reason':'RESERVE-IDENTITY-UNKNOWN','reserve_healthy':None}

    def round_after_change(self,now,silent=False):
        row={'interface':'ovpnclient3','tunnel_id':4192,'protocol':'openvpn','current':'40354_2065',
             'candidates':[{'profile':'40354_2065','alive':False},{'profile':'40354_2041','alive':True,'latency_ms':28},{'profile':'40354_2060','alive':True,'latency_ms':35},
                           {'profile':'40354_2043','alive':False}]}
        if silent:row['data_silent']={'profile':'40354_2065','time':now-1}
        wg={'interface':'wgclient1','tunnel_id':5841,'protocol':'wireguard','current':'10004_2078','candidates':[{'profile':'10004_2078','alive':False},{'profile':'10004_2079','alive':False}]}
        self.files['/run/'+S.RESULT]=json.dumps({'time':now-0.5,'tunnels':[row,wg]})

    def hand_off(self,now):
        self.files['/run/'+S.CHANGE]=json.dumps({'rows':{'4192':{'time':now-1,'tunnel_id':4192,'interface':'ovpnclient3','protocol':'openvpn','from':'40354_2065','to':'40354_2041','group_id':'40354','profile_id':'2041'}}})

    def start_ok(self,*a,**k):
        """the change of the server comes up: the hand-off is taken, the old server is skipped"""
        self.calls.append(k.get('first'))
        row=[r for r in S.hand_rows(self.files.get('/run/'+S.CHANGE)) if r['interface']==k['first']][0]
        self.tried.append(row['to'])
        S.reject(self.io,row['tunnel_id'],row['from'],row['time'],count=False);S.record(self.io,row['tunnel_id'],row['time'],taken=row['time'],count=False)
        return True

    def go(self,decision,now,start):
        with patch.object(pair,'server_start',side_effect=start):
            return pair.committed_reserve_walk(self.backend,self.state,{'server_pick':'1'},1,self.HELD,decision,False,{},now)

    def test_a_change_right_after_the_previous_change_walks_on_the_monitors_hand_off(self):
        # t=100: the first server of the held reserve failed -> the change to 2065 comes up
        self.files['/run/'+S.RESULT]=round_text(100.0)
        self.assertEqual(self.go(HOLD_FAILED,100.0,self.start_ok),(True,None));self.assertEqual(self.tried,['40354_2065'])
        # t=122 (22 s later): 2065 is silent too; identity of the reserve unknown; the monitor wrote a new hand-off
        self.round_after_change(122.0);self.hand_off(122.0)
        self.assertEqual(self.go(self.UNKNOWN,122.0,self.start_ok),(True,None),'the walk goes on: the next server of the same channel')
        self.assertEqual(self.calls,['ovpnclient3','ovpnclient3']);self.assertEqual(self.tried[1],'40354_2041')

    def test_tunnel_data_silent_in_the_round_is_the_monitors_word_too(self):
        self.round_after_change(122.0,silent=True)
        self.assertEqual(self.go(self.UNKNOWN,122.0,self.fake_start),(True,None));self.assertEqual(self.calls,['ovpnclient3'])

    def test_an_unknown_identity_without_any_word_of_the_monitor_does_not_walk(self):
        self.round_after_change(122.0)
        self.assertEqual(self.go(self.UNKNOWN,122.0,self.fake_start),(False,None));self.assertEqual(self.calls,[])

    def test_a_round_taken_before_the_last_change_speaks_about_the_old_server(self):
        """Nano ovwalk4 X1: the old server was marked silent, the server was changed afterwards: no evidence about the new one"""
        self.round_after_change(120.0,silent=True)
        self.files['/run/'+S.STATE]=json.dumps({'last':{'4192':{'from':'40354_2065','to':'40354_2041','time':125.0}}})
        self.assertFalse(S.monitor_failed(self.io,'ovpnclient3',126.0))
        self.files['/run/'+S.STATE]=json.dumps({'last':{'4192':{'from':'40354_2062','to':'40354_2065','time':110.0}}})
        self.assertTrue(S.monitor_failed(self.io,'ovpnclient3',126.0),'the round is younger than the change: the new server is silent')

    def test_a_taken_or_old_hand_off_is_no_evidence(self):
        self.round_after_change(122.0);self.hand_off(122.0)
        self.files['/run/'+S.STATE]=json.dumps({'taken_by':{'4192':122.0}})
        self.assertFalse(S.monitor_failed(self.io,'ovpnclient3',122.0),'acted on already')
        self.files['/run/'+S.STATE]='{}'
        self.assertTrue(S.monitor_failed(self.io,'ovpnclient3',122.0))
        self.assertFalse(S.monitor_failed(self.io,'ovpnclient3',122.0+S.REQUEST_AGE+10),'a stale row and a stale round say nothing')
        self.assertFalse(S.monitor_failed(self.io,'wgclient1',122.0),'another interface')


class RealDecision(Base):
    """the real committed decision of a failed OpenVPN reserve with a primary that is not ready is HOLD, and the walk is entered from it"""
    def decide(self,health):
        backend=Mock();backend.recovery_ready.return_value=False;backend.health.return_value=health
        journal={'source':SOURCE,'target':RESERVE,'confirmed':900,'phase':'COMMITTED'}
        with patch('failure_diagnosis.resolve_pair',return_value={'coordination':{'state':'READY'},'target':{'id':RESERVE},'source':{'id':SOURCE}}), \
             patch('fault_control.testing_profile',return_value=False), patch.object(native,'streak',return_value=False), \
             patch('channel_model.channel_failed',return_value=False), patch('channel_model.return_ready',return_value=True):
            return native.committed_recovery_decision(backend,journal,{'recovery_return_policy':'hold_reserve'},[],1000,{},reserve_dead=True)

    def test_the_hold_of_a_dead_reserve_with_a_dead_primary_starts_the_walk(self):
        for health,reason in ((False,'RESERVE-FAILED'),(None,'RESERVE-HEALTH-UNKNOWN')):
            with self.subTest(health=health):
                decision=self.decide(health)
                self.assertEqual((decision['action'],decision['reason']),('HOLD',reason))
                pair.server_first_reset();self.calls.clear();self.tried.clear()
                self.assertEqual(self.walk(decision,dead=True),(True,None));self.assertEqual(self.calls,['ovpnclient3'])


class Wiring(unittest.TestCase):
    def test_the_committed_branch_of_the_tick_enters_the_walk_for_every_decision(self):
        import inspect
        src=inspect.getsource(pair.tick)
        self.assertIn('committed_reserve_walk(backend,state,settings,revision,journal,decision,dead_reserve is True,status,now)',src)
        committed=src.split('applied_target and current_role(journal)',1)[1].split("blockers, selection = idle_diagnostic(backend)",1)[0]
        self.assertNotIn('server_first_guarded',committed,'the committed branch no longer calls the walk only for RESTORE-PRIMARY')
        self.assertIn('hold_reason or decision',committed,'the honest code is the published reason')


if __name__=='__main__':unittest.main()
