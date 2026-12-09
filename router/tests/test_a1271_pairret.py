"""a12-71 pairret (stand -71 test71e T3, 23.11.2026 15:27-15:35): every OpenVPN server blocked, the WireGuard primary alive again, the pair stayed
on the dead OpenVPN reserve for 8 minutes (DEGRADED-ON-RESERVE / RESERVE-IDENTITY-UNKNOWN, LAN dead): the unknown-identity branch of
committed_recovery_decision had no rescue under hold_reserve. Lua twin: tests/lua/test_a1271_pairret.lua over the same pairret_cases.json.
Also: the note names the real window, the failed-change log line carries its numeric code, the window of ONE in-channel attempt counts from its
start, the window of a connected OpenVPN attempt goes on once, and the walk of a failed channel never charges the return budget (scenario C)."""
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'files/usr/lib/homensai-vpn'))
sys.path.insert(0,str(HERE))
import agent  # noqa: E402
import channel_model as CM  # noqa: E402
import native_switch as native  # noqa: E402
import pair_auto as pair  # noqa: E402
import server_pick as S  # noqa: E402
import test_ovwalk as OW  # noqa: E402
from recovery_settings import stable_seconds  # noqa: E402

DATA=json.loads((HERE/'pairret_cases.json').read_text(encoding='utf-8'))
PRIMARY='wireguard:peer_2081';RESERVE='openvpn:40354_2063'


def decide(case,now=10000.0):
    D=dict(DATA['defaults']);D.update(case)
    backend=MagicMock()
    backend.health.return_value=D['health']
    backend.recovery_ready.side_effect=lambda identifier,settings:identifier==PRIMARY and D['primary_ready']
    journal={'source':PRIMARY,'target':RESERVE,'confirmed':now-600,'vendor_profiles':{}}
    settings={'failure_model':'consecutive','interval':'30','recovery_return_policy':D['policy']}
    resolved={'coordination':{'state':D['coordination']},'target':None,'source':None}
    with patch('failure_diagnosis.resolve_pair',return_value=resolved),patch('fault_control.testing_profile',return_value=False),\
         patch('channel_model.channel_failed',**({'side_effect':IndexError('broken samples')} if D['failed']=='raise' else {'return_value':D['failed']})),patch('channel_model.return_ready',return_value=True),\
         patch.object(native,'key_unaccepted',return_value='SERVER-KEY-UNACCEPTED' if D['pinned'] else None):
        result=native.committed_recovery_decision(backend,journal,settings,[],now,{},hold=D['hold'],**({'reserve_dead':True} if D['dead'] else {}))
    return result,backend


class SharedCases(unittest.TestCase):
    def test_unknown_identity_decisions(self):
        for case in DATA['decisions']:
            with self.subTest(case['name']):
                result,backend=decide(case)
                want=case['expect']
                self.assertEqual((result['action'],result['reason']),(want['action'],want['reason']))
                if 'reserve_healthy' in want:self.assertEqual(result.get('reserve_healthy'),want['reserve_healthy'])
                self.assertEqual(backend.health.called,case['health_asked'])


class Notes(unittest.TestCase):
    def test_the_note_names_the_window_really_given(self):
        self.assertIn('within 25 s',S.ovpn_change_note(True,25.0))
        self.assertIn('did not connect within 50 s',S.ovpn_change_note(False,49.6))
        self.assertIn('within 60 s',S.ovpn_change_note(True),'no window: the classic CONNECT_WAIT')
        self.assertIn('within 60 s',S.ovpn_change_note(True,float('nan')))

    def test_the_failed_change_line_carries_its_numeric_code(self):
        tunnel={'tunnel_id':4192,'protocol':'openvpn'}
        line=S.log_line(S.FAILED,tunnel,None)
        self.assertTrue(line.startswith('SERVER-PICK-FAILED VPN-SRV-017 (005-010-017): server change of the channel failed (tunnel 4192 openvpn)'),line)
        self.assertTrue(S.log_line(S.PICKED,tunnel,None).startswith('SERVER-PICKED VPN-SRV-022 (005-010-022): '))


class WindowOfOneAttempt(OW.Base):
    """Stand 71e: "14.7 s left of the limit, a change needs 15 s: not begun" cancelled a failure walk - the window counted from the start of the
    pass (the diagnostics before it took ~10 s), not from the start of the attempt."""
    def start_and_walk(self,now):
        seen=[]
        def start(*a,**k):
            seen.append(k.get('first_deadline'));return True
        with patch.object(pair,'server_start',side_effect=start):
            got=pair.committed_reserve_walk(self.backend,self.state,{'server_pick':'1'},1,self.journal,OW.HOLD_FAILED,False,{},now)
        self.assertEqual(got,(True,None))
        return seen[0]

    def test_the_window_counts_from_the_start_of_the_attempt(self):
        deadline=self.start_and_walk(time.time()-8.0)
        self.assertGreaterEqual(deadline,time.time()+24.0,'25 s from now, not 25 s from the start of the pass (17 s)')
        self.assertLessEqual(deadline,time.time()+25.5)

    def test_a_fake_clock_far_from_the_wall_clock_is_not_stretched(self):
        self.assertEqual(self.start_and_walk(100.0),125.0)


class OneExtension(unittest.TestCase):
    """The window of a connected in-channel OpenVPN attempt goes on once (stand 71e: 4 of 5 changes ended SERVER-PICK-FAILED "the tunnel connected,
    but DNS/HTTPS did not pass" while the new server carried the traffic seconds later and was rejected for 30 minutes)."""
    def setUp(self):
        pair.server_first_reset()
        self.saved=[]
        self.pending={'phase':'CONNECTING','first':True,'protocol':'openvpn','interface':'ovpnclient3','started':100.0,'deadline':125.0}
        for p in (patch.object(pair,'save',side_effect=lambda st:self.saved.append(dict(st['server_change']))),patch.object(S,'interface_up',return_value=True)):
            p.start();self.addCleanup(p.stop)

    def extend(self,pending=None,settings=None,now=126.0):
        state={'server_change':pending or dict(self.pending)}
        return pair.server_first_extend(state,state['server_change'],settings or {},{},now),state

    def test_a_connected_attempt_goes_on_once(self):
        ok,state=self.extend()
        self.assertTrue(ok);self.assertEqual(state['server_change']['deadline'],126.0+S.FIRST_EXTEND);self.assertTrue(state['server_change']['extended'])
        again,_=self.extend(state['server_change'],now=160.0)
        self.assertFalse(again,'no second extension: no loop')

    def test_nothing_to_extend_without_the_connect_or_for_other_attempts(self):
        with patch.object(S,'interface_up',return_value=False):self.assertFalse(self.extend()[0])
        with patch.object(S,'interface_up',return_value=None):self.assertFalse(self.extend()[0])
        self.assertFalse(self.extend(dict(self.pending,protocol='wireguard'))[0])
        self.assertFalse(self.extend(dict(self.pending,first=None))[0],'a change for quality keeps CONNECT_WAIT')
        self.assertEqual(self.saved,[])

    def test_never_past_the_protective_total_limit(self):
        pair.SERVER_FIRST_STATE['ovpnclient3']={'since':100.0}
        ok,state=self.extend(settings={'server_first_total':'30'},now=126.0)
        self.assertTrue(ok);self.assertEqual(state['server_change']['deadline'],130.0)
        self.assertFalse(self.extend(settings={'server_first_total':'30'},now=131.0)[0],'the total limit is over')


class ReturnBudgetScenario(OW.Base):
    """Scenario C (stand 71e): every WireGuard server dead, the OpenVPN reserve walked server after server, then the WireGuard primary is alive -
    the failure walk never touches the return budget, and the return follows the configured time (primary_stable, no flap damping from the walk)."""
    def test_the_walk_charges_nothing_and_the_return_comes_within_the_configured_time(self):
        with patch.object(pair,'ledger_charge',side_effect=AssertionError('a failure walk charged the ledger')),\
             patch.object(pair,'charge_attempt',side_effect=AssertionError('a failure walk charged an attempt')):
            for i in range(3):self.assertEqual(self.walk(now=100.0+i),(True,None))
            self.assertEqual(self.walk(now=103.0),(False,CM.NO_LIVE_CODE))
        now=10000.0
        settings={'recovery_return_policy':'healthy_primary','recovery_primary_stable':'60','failure_model':'consecutive'}
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp)/'pair-auto-budget.json').write_text(json.dumps({'events':[now-1200.0]}))  # one earlier failover; the walk left no event
            with patch.object(agent,'PERSIST',Path(tmp)),patch.object(pair,'effective_events',side_effect=lambda ledger,t:ledger['events']):
                hold=pair.ledger_hold(settings,now)
        self.assertEqual(hold,60,'the return waits primary_stable: the walk added no flap damping')
        asked=[]
        backend=MagicMock();backend.health.return_value=True
        backend.recovery_ready.side_effect=lambda identifier,st:asked.append(stable_seconds(st)) or True
        journal={'source':OW.SOURCE,'target':OW.RESERVE,'confirmed':now-900.0,'vendor_profiles':{}}
        resolved={'coordination':{'state':'READY'},'target':{'id':OW.RESERVE},'source':{'id':OW.SOURCE}}
        with patch('failure_diagnosis.resolve_pair',return_value=resolved),patch('fault_control.testing_profile',return_value=False),\
             patch('channel_model.channel_failed',return_value=False),patch('channel_model.return_ready',return_value=True),\
             patch.object(native,'key_unaccepted',return_value=None):
            got=native.committed_recovery_decision(backend,journal,dict(settings),[],now,{},hold=hold)
        self.assertEqual((got['action'],got['reason']),('RESTORE-PRIMARY','PRIMARY-STABLY-RECOVERED'))
        self.assertEqual(asked,[60])


class IdleWaitIsBounded(unittest.TestCase):
    """Stand 71e 15:59-16:06: BLOCKED VENDOR-WORKER-QUIET-UNVERIFIED, the LAN alive, 7 minutes, only Stop ended it; and PAIR-GAP-BROKEN of a failure
    episode (stand 71e 15:09) ended nothing in an idle session: the idle diagnostic of the same pass blocked it again."""
    SELECTION={'vendor_identity':'a'*64,'coordination':{'state':'READY'},'source':{'id':'wireguard:peer_2081'},'target':{'id':'openvpn:40354_2063'}}

    def setUp(self):
        pair.GAP_STARVE.clear();pair.server_first_reset()
        p=patch.object(pair,'_log');p.start();self.addCleanup(p.stop)

    def test_quiet_unverified_waits_gap_starve_then_ends(self):
        s={'gap_starve':'30'}
        for now,want in ((100.0,False),(129.0,False),(130.0,True),(400.0,True)):
            self.assertEqual(pair.gap_broken(s,{},['VENDOR-WORKER-QUIET-UNVERIFIED'],now),want,now)

    def test_a_hard_blocker_never_ends_and_restarts_the_run(self):
        s={'gap_starve':'30'}
        pair.gap_broken(s,{},['VENDOR-WORKER-QUIET-UNVERIFIED'],100.0)
        self.assertFalse(pair.gap_broken(s,{},['UNSUPPORTED-BOARD'],140.0))
        self.assertFalse(pair.gap_broken(s,{},['VENDOR-WORKER-QUIET-UNVERIFIED'],141.0),'the run started again')

    def test_waived_needs_a_complete_selection(self):
        s={'gap_starve':'30'}
        pair.gap_broken(s,{},['VENDOR-WORKER-BUSY'],100.0)
        with patch.object(pair.time,'time',return_value=140.0):
            self.assertTrue(pair.waived_blockers(s,{},['VENDOR-WORKER-BUSY'],self.SELECTION))
            self.assertFalse(pair.waived_blockers(s,{},['VENDOR-WORKER-BUSY'],None))
            self.assertFalse(pair.waived_blockers(s,{},['VENDOR-WORKER-BUSY'],{'source':{}}))
            self.assertFalse(pair.waived_blockers(s,{},['VENDOR-WORKER-BUSY'],dict(self.SELECTION,vendor_identity=None)),'an explicit null is no identity (Nano D2)')
            self.assertFalse(pair.waived_blockers(s,{},['VENDOR-WORKER-BUSY'],dict(self.SELECTION,coordination=None)))

    def reapply(self,blockers,age):
        state={'id':'s1','policy_roles':{'source_id':'wireguard:peer_2081','target_id':'openvpn:40354_2063'},'started':0.0}
        published=[]
        with patch.object(pair,'intent',return_value={'mode':'on','revision':'r','id':'s1'}),patch.object(pair,'idle_diagnostic',return_value=(blockers,self.SELECTION)),             patch.object(pair,'view_reused',return_value=False),patch.object(pair,'verify_gap_publish',return_value=False),patch.object(pair,'busy_fields',side_effect=lambda b,x,v:v),             patch('native_switch.publish',side_effect=published.append),patch.object(pair.time,'time',return_value=1000.0+age):
            pair.GAP_STARVE.clear();pair.GAP_STARVE['since']=1000.0
            got=pair.reapply_missing_policy(MagicMock(),state,{'gap_starve':'30'},'r',{},{})
        return got,published

    def test_the_idle_pass_publishes_blocked_only_inside_the_wait(self):
        got,published=self.reapply(['VENDOR-WORKER-QUIET-UNVERIFIED'],5.0)
        self.assertTrue(got);self.assertEqual(published[0]['state'],'BLOCKED')
        got,published=self.reapply(['VENDOR-WORKER-QUIET-UNVERIFIED'],45.0)
        self.assertFalse(got,'after gap_starve s the pass goes on and decides');self.assertEqual(published,[])


if __name__=='__main__':unittest.main()
