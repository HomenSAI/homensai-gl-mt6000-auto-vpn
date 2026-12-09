"""Fix P5 (plug-cut test on the MT3000 alpha12, 09.11.2026): the boot resume says RESUMED only on proof and keeps pressing Start
for the hour while the owner's Start is the newer action. Shared cases: resume_proof_cases.json (replayed by
tests/lua/test_resume_proof.lua with the same expected table)."""
import json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'files/usr/lib/homensai-vpn'))
import agent,auto_control,boot_resume as br,pair_auto  # noqa: E402

CASES=json.loads((Path(__file__).resolve().parent/'resume_proof_cases.json').read_text(encoding='utf-8'))
SEEDED=json.loads((Path(__file__).resolve().parent/'resume_seeded_cases.json').read_text(encoding='utf-8'))
LIMIT=br.HOUR+120


class _End(Exception):
    pass


def press_id(n):return ('%x'%n)*32


class World:
    """The router of one scenario: the intent row, the flash pair record, the marker and the latch, on a simulated clock."""
    def __init__(self,case,runtime,persist):
        self.case=case;self.runtime=runtime;self.persist=persist;self.clock=0.0;self.presses=[];self.pending=[];self.snapshot=None
        self.intent={'mode':'off','request_source':'programmatic'}  # the fence of the boot recovery
        if case.get('marker',500) is not None:br.remember(persist,now=case.get('marker',500))
        latch=case.get('latch',400)
        if latch is not None:agent.atomic_json(persist/'native-stop.json',{'requested':float(latch),'request_source':'manual'})
        if case.get('flash_state'):self.write_state(case['flash_state'],None)
        for k,at in enumerate(case.get('readopt_at') or []):self.schedule(at,('readopt',k,None))

    def write_state(self,row,press):
        data={'id':press_id(press) if row['id']=='@press' else row['id'] if row['id']!='@id' else press,'phase':row['phase'],'ran':row['ran'],'started':1000.0}
        agent.atomic_json(self.persist/br.PAIR_STATE,{'data':data,'sha256':agent.checksum(data)})
        # owner decision 10.11.2026: a session that runs carries traffic (the supervisor's proof) unless the row says traffic false
        if row['phase']=='RUNNING' and row.get('traffic',True) is not False:self.write_traffic(data['id'])

    def write_traffic(self,ident):
        agent.atomic_json(self.runtime/br.TRAFFIC,{'session':ident,'started':1000.0,'role':'source','time':1000.0})

    def schedule(self,at,action):self.pending.append((at,len(self.pending),action))

    def start(self,**kw):
        n=len(self.presses)+1;self.presses.append(self.clock)
        spec=dict((self.case.get('presses') or {}).get('*',{}));spec.update((self.case.get('presses') or {}).get(str(n),{}))
        on_after=spec.get('on_after',0)
        row={'mode':'on','id':press_id(n),'request_source':'programmatic'}
        if on_after==0:self.intent=row
        elif on_after is not None:self.schedule(self.clock+on_after,('intent',row,n))
        if spec.get('fail_after') is not None:
            self.schedule(self.clock+spec['fail_after'],('fail',{'mode':'off','failed_request_id':press_id(n),'failure_code':spec['failure_code'],
                                                                 'request_source':'programmatic'},n))
        for event in self.case['events']:
            if event['press']==n:self.schedule(self.clock+event['after'],('event',event,n))
        if 'ok_at' in self.case:self.outcome(press_id(n))
        return {'accepted':True,'queued':True}

    def outcome(self,ident):
        """seeded timelines: the pair start of request ident begins 60 s later when the reserve is accepted by then, else fails after 45 s."""
        ok_at=self.case['ok_at']
        if ok_at is not None and self.clock+60>=ok_at:
            self.schedule(self.clock+60,('event',{'state':{'id':'@id','phase':'RUNNING','ran':True}},ident))
        else:
            self.schedule(self.clock+45,('fail',{'mode':'off','failed_request_id':ident,'failure_code':self.case['fail_code'],
                                                 'request_source':'programmatic'},None))

    def apply(self):
        due=sorted(item for item in self.pending if item[0]<=self.clock)
        self.pending=[item for item in self.pending if item[0]>self.clock]
        for _,_,(kind,value,n) in due:
            if kind=='intent':self.intent=value
            elif kind=='readopt':
                if self.intent.get('mode')=='on':  # an outside change: pair.readopt_running re-requests with a new id
                    ident=('%02x'%(0xe0+value))*16;self.intent={'mode':'on','id':ident,'request_source':'programmatic'};self.outcome(ident)
            elif kind=='fail':
                if self.intent.get('id')==value['failed_request_id']:self.intent=value
            else:
                if value.get('stop'):agent.atomic_json(self.persist/'native-stop.json',{'requested':900.0,'request_source':'manual'})
                if 'intent' in value:
                    row=dict(value['intent'])
                    for key in ('id','failed_request_id'):
                        if row.get(key)=='@press':row[key]=press_id(n)
                    self.intent=row
                if 'state' in value:self.write_state(value['state'],n)
                if 'traffic' in value:self.write_traffic(press_id(n) if value['traffic']=='@press' else value['traffic'])

    def sleep(self,seconds):
        self.clock+=seconds;self.apply()
        at=self.case.get('snapshot_at')
        if at is not None and self.snapshot is None and self.clock>=at:
            row=json.loads((self.runtime/br.STATE).read_text());self.snapshot={'state':row['state'],'code':row['code']}
        if self.clock>LIMIT:raise _End()


def replay(case,runtime,persist):
    """-> {'state','code','presses'} of one scenario (the boot thread, slow=True)."""
    world=World(case,runtime,persist)
    with patch.object(pair_auto,'intent',side_effect=lambda:dict(world.intent)), \
            patch.object(auto_control,'start',side_effect=world.start), \
            patch.object(auto_control,'current_revision',return_value='a'*32):
        try:br._resume(runtime,persist,world.sleep,lambda:world.clock,br.HOUR,'boot',True)
        except _End:pass
    row=json.loads((runtime/br.STATE).read_text())
    return {'state':row['state'],'code':row['code'],'presses':len(world.presses),'snapshot':world.snapshot}


class ResumeProof(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        for module in (agent,auto_control):
            for name in ('RUNTIME','PERSIST'):
                if hasattr(module,name):
                    p=patch.object(module,name,self.root/name.lower());p.start();self.addCleanup(p.stop)

    def dirs(self,name):
        runtime=self.root/name/'run';persist=self.root/name/'etc';runtime.mkdir(parents=True);persist.mkdir(parents=True)
        return runtime,persist

    def test_shared_scenarios(self):
        for index,case in enumerate(CASES['scenarios']):
            with self.subTest(case=case['name']):
                runtime,persist=self.dirs('s%d'%index)
                with patch.object(agent,'PERSIST',persist),patch.object(agent,'RUNTIME',runtime):
                    got=replay(case,runtime,persist)
                want=case['expect']
                self.assertEqual((got['state'],got['code']),(want['state'],want['code']),(case['name'],got))
                if 'presses' in want:self.assertEqual(got['presses'],want['presses'],(case['name'],got))
                else:self.assertGreaterEqual(got['presses'],want['presses_min'],(case['name'],got))
                if 'snapshot' in want:self.assertEqual(got['snapshot'],want['snapshot'],(case['name'],got))

    def test_seeded_timelines(self):
        """50 fictitious plug-cut timelines (resume_seeded_cases.json, gen_resume_seeded_cases.py): our oracle for the state, the
        presses recorded once from this run (the Lua twin must give the same)."""
        for index,case in enumerate(SEEDED['scenarios']):
            with self.subTest(case=case['name']):
                runtime,persist=self.dirs('seed%d'%index)
                with patch.object(agent,'PERSIST',persist),patch.object(agent,'RUNTIME',runtime):
                    got=replay(case,runtime,persist)
                want=case['expect']
                self.assertEqual((got['state'],got['code']),(want['state'],want['code']),(case['name'],got))
                self.assertEqual(got['presses'],want['presses'],(case['name'],got))

    def test_stop_label_shared_cases(self):
        for index,case in enumerate(CASES['stop_label']):
            with self.subTest(case=case['name']):
                runtime,persist=self.dirs('l%d'%index)
                if case['marker'] is not None:br.remember(persist,now=case['marker'])
                if case['latch'] is not None:agent.atomic_json(persist/'native-stop.json',{'requested':float(case['latch'])})
                if case['resume'] is not None:agent.atomic_json(runtime/br.STATE,case['resume'])
                with patch.object(agent,'PERSIST',persist),patch.object(agent,'RUNTIME',runtime):
                    reason,row=br.stop_label(persist,runtime)
                self.assertEqual(reason,case['expect'],case['name'])
                self.assertEqual(row,case['resume'] if reason!='CLIENT-STOP' else None)

    def test_session_running_needs_the_id_ran_a_live_phase_and_the_checksum(self):
        runtime,persist=self.dirs('sr')
        def write(data,digest=None):agent.atomic_json(persist/br.PAIR_STATE,{'data':data,'sha256':digest or agent.checksum(data)})
        rid='1'*32
        self.assertFalse(br.session_running(persist,rid),'no file')
        write({'id':rid,'phase':'RUNNING','ran':True});self.assertTrue(br.session_running(persist,rid))
        self.assertTrue(br.session_running(persist,rid) and not br.session_running(persist,'2'*32),'another id')
        self.assertFalse(br.session_running(persist,None))
        write({'id':rid,'phase':'RUNNING','ran':True},'0'*64);self.assertFalse(br.session_running(persist,rid),'bad checksum')
        for phase,ran in (('STARTING',False),('STOPPED',True),('FAILED',True),('HELD',False)):
            write({'id':rid,'phase':phase,'ran':ran});self.assertFalse(br.session_running(persist,rid),phase)
        write({'id':rid,'phase':'HELD','ran':True});self.assertTrue(br.session_running(persist,rid),'held after it ran')
        (persist/br.PAIR_STATE).write_text('{not json');self.assertFalse(br.session_running(persist,rid))

    def test_proof_level_needs_the_traffic_record_of_the_same_session(self):
        """Owner decision 10.11.2026 ("RESUMED only with traffic"): begun is 'running', begun plus the supervisor's traffic record
        of the same session is 'carrying'; another session's record, a bad role or a broken file: not carrying."""
        runtime,persist=self.dirs('pl')
        rid='1'*32;data={'id':rid,'phase':'RUNNING','ran':True,'started':1000.0}
        self.assertIsNone(br.proof_level(persist,runtime,rid),'not begun')
        agent.atomic_json(persist/br.PAIR_STATE,{'data':data,'sha256':agent.checksum(data)})
        self.assertEqual(br.proof_level(persist,runtime,rid),'running','begun, no proof')
        agent.atomic_json(runtime/br.TRAFFIC,{'session':'2'*32,'started':1000.0,'role':'source','time':1.0})
        self.assertEqual(br.proof_level(persist,runtime,rid),'running','another session')
        agent.atomic_json(runtime/br.TRAFFIC,{'session':rid,'started':1000.0,'role':'other','time':1.0})
        self.assertEqual(br.proof_level(persist,runtime,rid),'running','bad role')
        agent.atomic_json(runtime/br.TRAFFIC,{'session':rid,'started':999.0,'role':'target','time':1.0})
        self.assertEqual(br.proof_level(persist,runtime,rid),'running','review a12-3 v007: a proof of an earlier session instance of the same request')
        agent.atomic_json(runtime/br.TRAFFIC,{'session':rid,'role':'target','time':1.0})
        self.assertEqual(br.proof_level(persist,runtime,rid),'running','a proof without the begin stamp')
        agent.atomic_json(runtime/br.TRAFFIC,{'session':rid,'started':1000.0,'role':'target','time':1.0})
        self.assertEqual(br.proof_level(persist,runtime,rid),'carrying')
        (runtime/br.TRAFFIC).write_text('{not json');self.assertEqual(br.proof_level(persist,runtime,rid),'running')


if __name__=='__main__':
    unittest.main()
