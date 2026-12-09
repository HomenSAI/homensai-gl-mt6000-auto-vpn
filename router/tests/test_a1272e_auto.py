"""a12-72e (stand test of -72d 24.11.2026, Auto S1-S5; private/fix-a1270/test72d-auto/REPORT.ru.md, report private/fix-a1270/FIX-72E-AUTO.ru.md).
Lua twin: tests/lua/test_a1272e_auto.lua (shared cases: tests/a1272e_cases.json).

A2  S3 (every WireGuard server blocked) took 364 s: the walk changed the carrying tunnel to one candidate after another without a probe (the candidates
    had answered the background probe BEFORE the block), 20 s without a handshake each, and the kept record of each failed attempt refused the next
    attempt (server-change-pending). Now: a kept failed in-channel attempt does not refuse the walk (kept_first); after a failed WireGuard change of
    the walk a probe success older than that failure no longer skips the probe (FIRST_DISTRUST / first_distrusted)
A4  right after a Start the walk of the failed carrying primary waited for blockers that only wait for GL (the reserve connecting): early_walk
A5  a server excluded 10-15 min earlier (30 min skip) was never re-verified: the second failure went to OpenVPN with live WireGuard servers. Now the skip
    holds a failure walk only server_first_fresh s or inside the episode (rejected_walk); older exclusions are re-verified last (first_next 'recheck')
E7  the return waited a doubled hold after two separate outages: only a failover AFTER a return (a flap) counts towards the damping (flap_events,
    the ledger's 'returns'); the damped hold is named once (PAIR-RETURN-DAMPED VPN-PAIR-404)
"""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'files/usr/lib/homensai-vpn'))
sys.path.insert(0,str(HERE))
import agent  # noqa: E402
import auto_control  # noqa: E402
import native_switch as native  # noqa: E402
import pair_auto as pair  # noqa: E402
import server_health  # noqa: E402
import server_pick as S  # noqa: E402
import test_failure_order_review as fo  # noqa: E402
import test_server_pick as tsp  # noqa: E402

CASES=json.loads((HERE/'a1272e_cases.json').read_text(encoding='utf-8'))
IFACE='wgclient1'


def none_of(v):
    return None if v is None else v


class A5FirstNext(unittest.TestCase):
    """A5: the walk's candidates - an exclusion expires (server_first_fresh) unless it belongs to this episode; re-verified ones go last."""
    def io(self,case):
        files={'/run/'+S.RESULT:json.dumps(case['round']),'/run/'+S.STATE:'x' if case['state'] is None else json.dumps(case['state'])}
        return {'runtime':'/run','read':files.get,'write':lambda p,t:True,'exec':lambda argv,t=None:(0,CASES['uci']) if argv[0]=='uci' else (1,'')}

    def test_shared_cases(self):
        for case in CASES['first_next']:
            with self.subTest(case['name']):
                got=S.first_next(self.io(case),IFACE,case['now'],case['fresh'],'fastest',case['since'])
                self.assertEqual(got['known'],True)
                self.assertEqual(got['hand']['to'] if got['hand'] else None,case['expect']['to'])
                self.assertEqual(got['candidates'],case['expect']['candidates'])
                self.assertEqual(got['recheck'],case['expect']['recheck'])

    def test_a_re_verified_server_is_never_proven(self):
        """a recheck candidate is probed before any change (proven False even with an old probe success on record)"""
        case=CASES['first_next'][1]
        with patch.object(server_health,'fresh_ok',return_value=True):
            got=S.first_next(self.io(case),IFACE,case['now'],case['fresh'],'fastest',case['since'])
        self.assertEqual(got['recheck'],3);self.assertEqual(got['hand']['to'],'10004_2000')

    def test_rejected_walk_and_hold_of(self):
        for case in CASES['rejected_walk']:
            with self.subTest(case['name']):
                self.assertEqual(S.rejected_walk(case['state'],5841,case['now'],case['hold'],case['since']),case['expect'])
        for raw,want in CASES['hold_of']:
            self.assertEqual(S.hold_of(raw),want,raw)

    def test_the_round_of_a_failed_tunnel_re_admits_an_old_failure_with_the_owners_fresh(self):
        """job: the 30 min skip of a failed server of a FAILED tunnel lasts server_first_fresh s (request 'fresh'); without it as before"""
        base=json.loads((HERE/'server_pick_cases.json').read_text(encoding='utf-8'))['job'][13]  # wireguard failed and idle: Frankfurt (10004_2000)
        now=base['now']
        def run(fresh):
            c=json.loads(json.dumps(base))
            c['files']['/run/'+S.STATE]=json.dumps({'rejected':{'5841:10004_2000':now-1000}})
            req=dict(c['request']);req.pop('fresh',None)
            if fresh is not None:req['fresh']=fresh
            w=tsp.World(c);res=S.job(w.io,req,now)
            row=next(r for r in res['tunnels'] if r['interface']=='wgclient1')
            return next(x for x in row['candidates'] if x['profile']=='10004_2000'),row
        old,row_old=run(None)
        self.assertTrue(old.get('rejected'),'without the owner value the 30 min skip stays')
        new,row_new=run(300)
        self.assertNotIn('rejected',new);self.assertEqual(row_new['code'],S.REQUESTED)
        young,_=run(1200)
        self.assertTrue(young.get('rejected'),'1000 s < 1200 s: still held')

    def test_the_request_carries_the_owners_fresh(self):
        for path in ('files/usr/lib/homensai-vpn/agent.py','files/usr/lib/homensai-vpn/lua/monitor.lua'):
            text=(HERE.parent/path).read_text(encoding='utf-8')
            self.assertIn('server_first_fresh(settings)',text,path)


class A2Walk(fo.StepBase):
    """A2: the kept record of a failed attempt and the stale proofs."""
    def test_a_kept_failed_attempt_of_this_tunnel_does_not_refuse_the_walk(self):
        backend=Mock();backend.attest_policy.return_value={'verified':True,'role':'source'}
        kept={'first':True,'kept':True,'phase':'SETTLING','interface':'wgclient2','rolled_back':False}
        state={'phase':'RUNNING','server_change':kept,'policy_roles':{'source_id':'a','target_id':'b'}}
        with patch.object(pair,'server_interfaces',return_value=('wgclient2','ovpnclient1',{'wgclient2','ovpnclient1'})),patch('native_switch.key_unaccepted',return_value=None):
            self.assertIsNone(pair.server_first_refusal(backend,state,{},{},'wgclient2'))
            for other in (dict(kept,interface='ovpnclient1'),dict(kept,kept=None),dict(kept,phase='CONNECTING'),dict(kept,first=None)):
                state['server_change']=other
                self.assertEqual(pair.server_first_refusal(backend,state,{},{},'wgclient2'),'server-change-pending',other)

    def test_first_distrusted(self):
        pair.server_first_reset()
        self.assertFalse(pair.first_distrusted('wgclient2',100.0),'no failure yet: a proof is a proof')
        pair.FIRST_DISTRUST['wgclient2']=200.0
        self.assertTrue(pair.first_distrusted('wgclient2',150.0));self.assertTrue(pair.first_distrusted('wgclient2',200.0))
        self.assertTrue(pair.first_distrusted('wgclient2',None))
        self.assertFalse(pair.first_distrusted('wgclient2',201.0),'a probe success after the failure is trusted')
        self.assertFalse(pair.first_distrusted('ovpnclient1',150.0))
        pair.server_first_reset('wgclient2');self.assertFalse(pair.first_distrusted('wgclient2',150.0),'the distrust ends with the episode')

    def test_a_failed_kept_wireguard_attempt_makes_the_older_proofs_stale(self):
        pair.server_first_reset()
        pending={'phase':'CONNECTING','first':True,'protocol':'wireguard','interface':'wgclient2','tunnel_id':2,'section':'cfg','role':'source',
                 'from':{'group_id':'10004','profile_id':'2000'},'to':{'group_id':'10004','profile_id':'2001','id':'wireguard:peer_2001'},
                 'started':100.0,'deadline':125.0,'change':{'to':'10004_2001'},'request':99.0}
        state={'server_change':dict(pending)}
        backend=Mock();backend.health.return_value=False;backend.last_health={}
        with patch('time.time',return_value=121.0),patch.object(pair,'save'),patch.object(pair,'_server_publish'),\
                patch.object(pair,'server_health_note',return_value=None),patch.object(pair,'server_reject'),patch.object(S,'event'),\
                patch.object(S,'handshake_since',return_value=False):
            self.assertTrue(pair.server_pending(backend,state,{},1))
        self.assertEqual(pair.FIRST_DISTRUST.get('wgclient2'),121.0)
        self.assertTrue(state['server_change'].get('kept'));self.assertTrue(pair.kept_first(state['server_change'],'wgclient2'))


class A2Probe(fo.VirtualClock):
    """A2: a candidate proven BEFORE the last blind failure of the walk is probed (the virtual clock of the review LOGIC-71 harness)."""
    def test_a_proof_older_than_the_last_failure_is_probed(self):
        self.fresh=True;self.verdict=('ok','');self.duration=1.0
        with patch.object(server_health,'last_ok',return_value=90.0):
            pair.FIRST_DISTRUST['wgclient2']=95.0
            got=self.run_step({'server_pick':'1','server_first_wait':'25'})
        self.assertTrue(got);self.assertEqual(len(self.probes),1,'the stale proof does not skip the probe')

    def test_a_proof_newer_than_the_last_failure_skips_the_probe(self):
        self.fresh=True
        with patch.object(server_health,'last_ok',return_value=99.0):
            pair.FIRST_DISTRUST['wgclient2']=95.0
            got=self.run_step({'server_pick':'1','server_first_wait':'25'})
        self.assertTrue(got);self.assertEqual(self.probes,[])

    def test_the_walk_goes_on_past_its_own_kept_record(self):
        """the next attempt of the same tunnel is not DEFERRED by the kept record of the previous one"""
        self.verdict=('ok','');self.duration=1.0
        self.state['server_change']={'first':True,'kept':True,'phase':'SETTLING','interface':'wgclient2','started':90.0,'deadline':200.0,
                                     'from':{'group_id':'10004','profile_id':'1999'},'to':{'group_id':'10004','profile_id':'2000'},'role':'source'}
        got=self.run_step({'server_pick':'1','server_first_wait':'25'})
        self.assertTrue(got);self.assertEqual(len(self.probes),1)
        pending=[s for s in self.saved if 'server_change' in s][-1]['server_change']
        self.assertEqual(pending['to']['profile_id'],'2001','the new attempt replaced the kept record')


class A4Early(unittest.TestCase):
    """A4: the walk of the failed carrying primary does not wait for blockers that only wait for GL."""
    SEL={'source':{'id':'wireguard:peer_2002'},'target':{'id':'openvpn:40354_2037'},'vendor_identity':'x','coordination':{}}

    def run_early(self,blockers,kernel=None,rule='model',state=None,walked=True):
        with patch.object(pair,'server_first_guarded',return_value=walked) as g,patch('channel_model.leave_rule',return_value=rule),\
                patch('failure_diagnosis.diagnose',return_value={'suppress_switch':False}),patch.object(pair,'source_unstable',return_value=False),\
                patch.object(pair,'server_interfaces',return_value=('wgclient1','ovpnclient1',set())):
            got=pair.early_walk(Mock(),state or {'id':'s'},{},1,{},{'samples':[]},blockers,self.SEL,
                                kernel if kernel is not None else {'verified':True,'role':'source'})
        return got,g

    def test_the_reserve_connecting_does_not_hold_the_walk(self):
        got,g=self.run_early(['VENDOR-WORKER-BUSY','RESERVE-NOT-CONNECTED'])
        self.assertTrue(got);g.assert_called_once()
        self.assertEqual(g.call_args[0][6],'wireguard:peer_2002');self.assertEqual(g.call_args[0][7],'wgclient1')

    def test_only_waiting_blockers_a_carrying_primary_and_a_met_rule(self):
        for blockers,kernel,rule,state in ((['KERNEL-POLICY-UNVERIFIED'],None,'model',None),(['RESERVE-NOT-CONNECTED'],{'verified':True,'role':'target'},'model',None),
                                           (['RESERVE-NOT-CONNECTED'],{'verified':False,'role':'source'},'model',None),(['RESERVE-NOT-CONNECTED'],None,None,None),
                                           (['RESERVE-NOT-CONNECTED'],None,'model',{'manual_hold':'source'}),([],None,'model',None)):
            with self.subTest(blockers=blockers,kernel=kernel,rule=rule,state=state):
                got,g=self.run_early(blockers,kernel,rule,state)
                self.assertFalse(got);g.assert_not_called()

    def test_a_walk_that_ends_gives_the_pass_back(self):
        got,g=self.run_early(['RESERVE-NOT-CONNECTED'],walked=False)
        self.assertFalse(got);g.assert_called_once()


class E7Flaps(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        root=Path(self.temp.name);self.runtime=root/'run';self.persist=root/'persist';self.runtime.mkdir();self.persist.mkdir()
        for module in (agent,auto_control,native):
            for name,value in (('RUNTIME',self.runtime),('PERSIST',self.persist)):
                if hasattr(module,name):
                    p=patch.object(module,name,value);p.start();self.addCleanup(p.stop)
        self.path=self.persist/'pair-auto-budget.json'

    def write(self,row):agent.atomic_json(self.path,row)
    def read(self):return agent.read_json(self.path,{})

    def test_shared_cases(self):
        for case in CASES['flap']:
            with self.subTest(case['name']):
                self.assertEqual(pair.flap_events(case['failovers'],case['returns'],case['window']),case['expect'])

    def test_the_stand_return_waits_primary_stable(self):
        """stand -72d: S3-1 failover, return, S3-2 failover 13 min later: the planned return waits primary_stable 120 s, not 240 s"""
        now=10000.0
        self.write({'events':[now-1800,now-300],'returns':[now-1200]})
        self.assertEqual(pair.ledger_hold({},now),120)
        self.write({'events':[now-1800,now-300]})
        self.assertEqual(pair.ledger_hold({},now),240,'a ledger written before a12-72e: as it was')
        self.write({'events':[now-900,now-600,now-300],'returns':[now-700,now-400]})
        self.assertEqual(pair.ledger_hold({},now),240,'a flapping primary: two failures after a return double the hold')

    def test_a_return_is_recorded_and_every_writer_keeps_it(self):
        self.write({'events':[100.0],'others':[100.0],'aborted':[]})
        pair.ledger_return(200.0)
        self.assertEqual(self.read()['returns'],[200.0]);self.assertEqual(self.read()['others'],[100.0])
        pair.ledger_charge([100.0],300.0,failover=True)
        self.assertEqual(self.read()['returns'],[200.0]);self.assertEqual(self.read()['events'],[100.0,300.0])
        self.path.unlink();pair.ledger_return(400.0)
        self.assertEqual(self.read(),{'events':[],'returns':[400.0]},'no ledger yet: a valid one with no charge')
        self.write({'events':'bad'});pair.ledger_return(500.0)
        self.assertEqual(self.read(),{'events':'bad'},'a damaged ledger is never rewritten here')
        self.write({'events':[],'returns':[float(x) for x in range(20)]});pair.ledger_return(30.0)
        self.assertEqual(len(self.read()['returns']),pair.RETURNS_KEEP);self.assertEqual(self.read()['returns'][-1],30.0)

    def test_a_refund_keeps_the_returns(self):
        self.write({'events':[100.0],'returns':[50.0]})
        journal={'phase':'ROLLED-BACK','failure_code':'VENDOR-SETTLING','confirmed':None,'pair_transition':{},'started':90.0,
                 'rtp_dispatched':False,'forward_policy_touched':False}
        with patch.object(native,'journal_read',return_value=journal),patch.object(pair.time,'time',return_value=120.0):
            self.assertTrue(pair.refund_abort(100.0,'VENDOR-SETTLING'))
        self.assertEqual(self.read()['returns'],[50.0]);self.assertEqual(self.read()['events'],[])

    def test_the_damped_hold_is_named_once(self):
        logs=[]
        now=10000.0
        self.write({'events':[now-900,now-600,now-300],'returns':[now-700,now-400]})
        with patch.object(pair,'_log',logs.append):
            pair.damped_note({},{'source':'wireguard:peer_2002','started':1.0},240,now)
            pair.damped_note({},{'source':'wireguard:peer_2002','started':1.0},240,now+10)
            pair.damped_note({},{'source':'wireguard:peer_2002','started':1.0},120,now)
        self.assertEqual(len(logs),1,logs)
        self.assertIn('PAIR-RETURN-DAMPED VPN-PAIR-404 (005-001-404)',logs[0]);self.assertIn('waits 240 s',logs[0]);self.assertIn('2 time(s)',logs[0])


if __name__=='__main__':
    unittest.main()
