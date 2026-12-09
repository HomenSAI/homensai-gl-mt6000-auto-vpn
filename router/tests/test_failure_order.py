"""a12-71 (owner 22.11.2026 21:00, private/fix-a1270/LOGIC-71.ru.md): "a hop between protocols AND inside each protocol a hop between
servers". E1/E2: the failed server of the carrying channel is changed inside the channel first (channel_model.server_first_*,
server_pick.gate/role_of/rebind/first_evidence, pair_auto.server_first_step); E3: the live data-plane verdict "the carrying reserve
carries nothing" is never held back by a waiting blocker (channel_model.plane_dead_target, pair_auto.gap_broken,
native_switch.committed_recovery_decision reserve_dead). Lua twin: tests/lua/test_failure_order.lua over the same
failure_order_cases.json (and the two server_first cases of server_pick_cases.json 'job')."""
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

CASES=json.loads((HERE/'failure_order_cases.json').read_text(encoding='utf-8'))
PICK=json.loads((HERE/'server_pick_cases.json').read_text(encoding='utf-8'))
def canonical(value):return json.dumps(value,sort_keys=True,separators=(',',':'))


class Options(unittest.TestCase):
    def test_options(self):
        for c in CASES['options']:
            with self.subTest(c['name']):
                self.assertEqual((CM.server_first_on(c['settings']),CM.server_first_wait(c['settings'])),(c['on'],c['wait']))

    def test_decide(self):
        for c in CASES['decide']:
            with self.subTest(c['name']):self.assertEqual(CM.server_first_decide(c['ctx']),c['expect'])

    def test_plane_dead_target_on_the_a1_2_row(self):
        for c in CASES['plane']:
            with self.subTest(c['name']):
                self.assertEqual(CM.plane_dead_target(c['row'],c['target'],c['settings'],c['now'],c.get('source'),c.get('samples'),c.get('max_age'),None,c.get('wan_ok')),c['expect'])

    def test_plane_dead_target_without_the_evidence_is_false(self):
        """Nano p71c: the old call without samples/max_age (no fresh failed probe of the reserve) is no verdict."""
        c=CASES['plane'][0]
        self.assertTrue(CM.plane_dead_target(c['row'],c['target'],c['settings'],c['now'],c['source'],c['samples'],c['max_age']))
        self.assertFalse(CM.plane_dead_target(c['row'],c['target'],c['settings'],c['now'],c['source']))


class ServerPick(unittest.TestCase):
    def test_first_evidence(self):
        for c in CASES['evidence']:
            with self.subTest(c['name']):self.assertEqual(S.first_evidence(c['text'],c['interface'],c['now']),c['expect'])

    def test_gate_and_role_of_for_the_carrying_tunnel(self):
        for c in CASES['gate']:
            with self.subTest(c['name']):self.assertEqual((S.gate(c['ctx']),S.role_of(c['ctx'])),(c['gate'],c['role']))

    def test_rebind_of_the_carrying_reserve_under_a_committed_switch(self):
        for c in CASES['rebind']:
            with self.subTest(c['name']):
                state,journal=S.rebind(c['state'],c['journal'],c['order'],c['hash'],c['target_id'],c['role'],True)
                with self.assertRaises(ValueError,msg='not carrying: a switch to the reserve is not re-bound (as before)'):
                    S.rebind(c['state'],c['journal'],c['order'],c['hash'],c['target_id'],c['role'])
                self.assertEqual(canonical(state),canonical(c['expect']['state']));self.assertEqual(canonical(journal),canonical(c['expect']['journal']))

    def test_the_manual_selection_of_an_owner_hold_follows_the_server_change(self):
        """a12-71 held-reserve: the owner's hold keeps its manual_selection valid after the rebind (hash == policy_hash, the same rules, the new
        server id of the changed role), else the saved session fails its own check (PAIR-STATE-UNVERIFIED) and the hold sees another profile."""
        from failure_diagnosis import profile_identity
        held=[c for c in CASES['rebind'] if 'HELD-ON-RESERVE' in c['name']]
        self.assertTrue(held)
        for c in held:
            with self.subTest(c['name']):
                state,journal=S.rebind(c['state'],c['journal'],c['order'],c['hash'],c['target_id'],c['role'],True)
                chosen=state['manual_selection']
                self.assertEqual((chosen['hash'],state['policy_hash']),(c['hash'],c['hash']))
                self.assertEqual(sorted(chosen['order']),sorted(state['order']));self.assertEqual(chosen['order'],journal['after'])
                self.assertEqual(chosen['profiles'][c['role']]['id'],c['target_id']);self.assertEqual(state['policy_roles'][c['role']+'_id'],c['target_id'])
                for role in ('source','target'):self.assertEqual(profile_identity(chosen['profiles'][role]),chosen['profiles'][role])
                self.assertEqual((journal['phase'],journal['manual_request_id']),('HELD-ON-RESERVE',c['journal']['manual_request_id']))
                self.assertEqual(journal['target'],c['target_id']);self.assertEqual(journal['pair_transition']['target_id'],c['target_id'])

    def test_hand_off_of_a_failed_carrying_pair_tunnel(self):
        """The job writes the hand-off of the failed CARRYING pair tunnel only with server_first (else SERVER-PICK-CARRYING as before)."""
        import test_server_pick as base
        for c in PICK['job']:
            if not c['name'].startswith('a12-71 server_first'):continue
            with self.subTest(c['name']):
                w=base.World(c);res=S.job(w.io,c['request'],c['now'])
                self.assertEqual([t.get('code') for t in res['tunnels']],[t.get('code') for t in c['expect']['result']['tunnels']])


class Memory:
    def __init__(self,result=None):self.files={}
    def io(self):return {'runtime':'/run','read':self.files.get,'write':lambda p,t:self.files.__setitem__(p,t) is None}


class ServerFirstStep(unittest.TestCase):
    """pair_auto.server_first_step: True = the pair does not switch in this pass."""
    SETTINGS={'server_pick':'1'}

    def setUp(self):
        pair.server_first_reset()
        self.mem=Memory();self.published=[];self.logs=[]
        self.p=[patch.object(pair,'SERVER_IO',self.mem.io()),patch.object(pair,'_log',self.logs.append),
                patch('native_switch.publish',side_effect=self.published.append),patch.object(S,'wan_ok',return_value=True)]
        for p in self.p:p.start()
        self.addCleanup(lambda:[p.stop() for p in self.p])
        self.state={'id':'s1','policy_roles':{'source_id':'wireguard:peer_2074','target_id':'openvpn:40354_2037'}}
        # F2: the monitor's hand-off of the failed tunnel is the proof that a change is possible
        self.mem.files['/run/'+S.CHANGE]=json.dumps({'rows':{'2':{'time':99.0,'tunnel_id':2,'interface':'wgclient2'}}})

    def step(self,now,settings=None,started=False):
        with patch.object(pair,'server_start',return_value=started) as ss:
            got=pair.server_first_step(Mock(),self.state,settings if settings is not None else self.SETTINGS,1,{},'wireguard:peer_2074','wgclient2',now)
        return got,ss

    def test_every_measured_neighbour_dead_the_pair_switches_at_once(self):
        self.mem.files['/run/'+S.RESULT]=json.dumps({'time':99.0,'tunnels':[{'interface':'wgclient2','current':'10004_2000',
            'candidates':[{'profile':'10004_2000','alive':False},{'profile':'10004_2001','alive':False}]}]})
        got,ss=self.step(100.0)
        self.assertFalse(got);ss.assert_not_called()

    def test_option_off_or_server_pick_off_keeps_the_old_order(self):
        self.assertFalse(self.step(100.0,{'server_pick':'1','server_first':'0'})[0])
        self.assertFalse(self.step(100.0,{})[0])

    def test_wan_down_is_never_our_move(self):
        with patch.object(S,'wan_ok',return_value=False):self.assertFalse(self.step(100.0)[0])


class GapBroken(unittest.TestCase):
    """E3 (stand 22.11 A1-2): a waiting blocker never starves the committed decision against the live traffic verdict."""
    ROW=CASES['plane'][0]['row'];NOW=CASES['plane'][0]['now']
    JOURNAL={'target':ROW['target'],'source':ROW['id']}

    def setUp(self):
        pair.GAP_STARVE.clear()
        self.logs=[];p=patch.object(pair,'_log',self.logs.append);p.start();self.addCleanup(p.stop)

    SAMPLES=CASES['plane'][0]['samples']

    def broken(self,blockers,settings,row,now,samples=None,wan=True):
        samples=self.SAMPLES if samples is None else samples
        with patch.object(pair,'plane_row',return_value=row), patch('agent.read_json',return_value={'samples':samples}),              patch.object(pair,'_server_io',return_value={'wan':(lambda:'wan') if wan else (lambda:None)}):
            return pair.gap_broken(settings,self.JOURNAL,blockers,now)

    def test_the_verdict_breaks_the_gap_at_once(self):
        self.assertTrue(self.broken(['VENDOR-WORKER-BUSY'],{'dataplane_verdict':'1'},self.ROW,self.NOW))
        self.assertTrue(any(x.startswith('PAIR-GAP-BROKEN') and 'carries nothing' in x for x in self.logs))

    def test_a_wan_outage_or_no_failed_probe_of_the_reserve_is_no_verdict(self):
        """Nano p71c: like plane_failed - both channels silent with no uplink, or no fresh failed full probe of the reserve, hold the gap as before."""
        s={'dataplane_verdict':'1'}
        self.assertFalse(self.broken(['VENDOR-WORKER-BUSY'],s,self.ROW,self.NOW,wan=False),'no uplink: a WAN outage never counts')
        self.assertFalse(self.broken(['VENDOR-WORKER-BUSY'],s,self.ROW,self.NOW,samples=[]),'no failed probe of the reserve')
        self.assertFalse(any(x.startswith('PAIR-GAP-BROKEN') for x in self.logs))
        pair.GAP_STARVE.clear()
        self.assertTrue(self.broken(['VENDOR-WORKER-BUSY'],s,self.ROW,self.NOW),'a live uplink and a failed probe: the verdict')

    def test_reserve_dead_reads_the_evidence_itself(self):
        s={'dataplane_verdict':'1'};j=self.JOURNAL
        with patch.object(pair,'plane_row',return_value=self.ROW), patch.object(pair,'_server_io',return_value={}):
            self.assertTrue(pair.reserve_dead(s,j,self.NOW,self.SAMPLES))
            self.assertFalse(pair.reserve_dead(s,j,self.NOW,[]))
            self.assertFalse(pair.reserve_dead({},j,self.NOW,self.SAMPLES),'the option is off')
            self.assertFalse(pair.reserve_dead(s,None,self.NOW,self.SAMPLES))
            with patch('agent.read_json',return_value={'samples':self.SAMPLES}):self.assertTrue(pair.reserve_dead(s,j,self.NOW))
            with patch('agent.read_json',side_effect=OSError):self.assertFalse(pair.reserve_dead(s,j,self.NOW))

    def test_without_the_verdict_the_gap_is_held_for_a_bounded_time_only(self):
        s={'dataplane_verdict':'1'}
        self.assertFalse(self.broken(['PROFILE-IDENTITY-CHANGED'],s,{},100.0))
        self.assertFalse(self.broken(['PROFILE-IDENTITY-CHANGED','VENDOR-WORKER-BUSY'],s,{},129.0))
        self.assertTrue(self.broken(['VENDOR-WORKER-BUSY'],s,{},130.0),'30 s of waiting blockers never hold a committed decision')

    def test_a_hard_blocker_or_a_clean_pass_restarts_the_run(self):
        s={}
        self.assertFalse(self.broken(['VENDOR-WORKER-BUSY'],s,{},100.0))
        self.assertFalse(self.broken(['KERNEL-POLICY-UNVERIFIED'],s,{},131.0))
        self.assertFalse(self.broken(['VENDOR-WORKER-BUSY'],s,{},132.0))
        self.assertFalse(self.broken([],s,{},500.0))

    def test_the_decision_takes_the_verdict_as_the_failure_of_the_reserve(self):
        backend=Mock();backend.recovery_ready.return_value=True;backend.health.return_value=False
        journal={'source':'wireguard:peer_2074','target':self.ROW['target'],'confirmed':900}
        def decide(dead):
            with patch('failure_diagnosis.resolve_pair',return_value={'coordination':{'state':'READY'},'target':{'id':journal['target']},'source':{'id':journal['source']}}), \
                 patch('fault_control.testing_profile',return_value=False), patch.object(native,'streak',return_value=False), \
                 patch('channel_model.channel_failed',return_value=False), patch('channel_model.return_ready',return_value=True):
                return native.committed_recovery_decision(backend,journal,{'recovery_return_policy':'hold_reserve'},[],1000,{},reserve_dead=dead)
        self.assertEqual(decide(False)['action'],'OBSERVE','the monitor history says healthy, no verdict: as before')
        got=decide(True)
        self.assertEqual((got['action'],got['reason']),('RESTORE-PRIMARY','RESERVE-FAILED-PRIMARY-VERIFIED'))


class Wiring(unittest.TestCase):
    """Nano review p71c (logic branch saw no callers): in the final tree every E1-E3 function is connected; this pins the call sites."""
    def src(self,fn):
        import inspect
        return inspect.getsource(fn)

    def test_tick_hands_the_verdict_to_the_committed_decision(self):
        text=self.src(pair.tick)
        self.assertIn('reserve_dead(settings,journal,now,status.get(',text);self.assertIn("'reserve_dead':True",text)
        self.assertIn('n.committed_recovery_decision(',text);self.assertIn('server_first_guarded(',text)
        self.assertIn('reserve_dead is True',self.src(native.committed_recovery_decision))

    def test_the_waiting_blockers_and_the_walk_use_the_model(self):
        self.assertIn('gap_broken(settings,journal,blockers,episode=',self.src(pair.reapply_missing_policy))
        self.assertIn('reserve_dead(settings,journal,now)',self.src(pair.gap_broken));self.assertIn('gap_starve_seconds(settings)',self.src(pair.gap_broken))
        self.assertIn('CM.server_first_decide(',self.src(pair.server_first_step))
        self.assertIn('plane_dead_target(',self.src(pair.reserve_dead));self.assertIn('target_series(settings)',self.src(CM.plane_dead_target))


if __name__=='__main__':unittest.main()
