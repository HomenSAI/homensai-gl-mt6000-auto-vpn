"""boot_resume.py: the owner's Start comes back after a power cut (owner decision 31.10.2026, soak trial)."""
import json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'files/usr/lib/homensai-vpn'))
import agent,auto_control,boot_resume as br,pair_auto


class BootResume(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.runtime=Path(temp.name)/'run';self.persist=Path(temp.name)/'etc';self.runtime.mkdir();self.persist.mkdir()
        for module in (agent,auto_control):
            p=patch.object(module,'RUNTIME',self.runtime);p.start();self.addCleanup(p.stop)
            if hasattr(module,'PERSIST'):p=patch.object(module,'PERSIST',self.persist);p.start();self.addCleanup(p.stop)
        self.mode={'mode':'off'}
        p=patch.object(pair_auto,'intent',side_effect=lambda:self.mode);p.start();self.addCleanup(p.stop)
        self.replies=[{'accepted':True,'queued':True}];self.calls=[]
        def start(**kw):
            self.calls.append(kw);reply=self.replies[min(len(self.calls),len(self.replies))-1]
            if reply.get('accepted'):self.mode={'mode':'on','id':'%032x'%len(self.calls)};self.begun(self.mode['id'])
            return reply
        p=patch.object(auto_control,'start',side_effect=start);p.start();self.addCleanup(p.stop)
        p=patch.object(auto_control,'current_revision',return_value='a'*32);p.start();self.addCleanup(p.stop)

    def state(self):return json.loads((self.runtime/br.STATE).read_text())

    def begun(self,ident):
        """P5: the pair session of request ident began (begin() wrote RUNNING, ran) - the proof RESUMED needs."""
        data={'id':ident,'phase':'RUNNING','ran':True,'started':1000.0}
        agent.atomic_json(self.persist/br.PAIR_STATE,{'data':data,'sha256':agent.checksum(data)})
        # owner decision 10.11.2026 (RESUMED only with traffic): the supervisor's proof that its channel carries traffic
        agent.atomic_json(self.runtime/br.TRAFFIC,{'session':ident,'started':1000.0,'role':'source','time':1000.0})

    def traffic(self,ident,started=1000.0):
        agent.atomic_json(self.runtime/br.TRAFFIC,{'session':ident,'started':started,'role':'source','time':1000.0})

    def test_review_v009_resumed_only_with_the_traffic_record_of_this_session_instance(self):
        """Review a12-3 v009: the traffic rule must be able to fail. Begun without a traffic record, with the record of another request,
        or of an earlier instance (another begin stamp): never RESUMED; the record of this instance: RESUMED."""
        br.remember(self.persist,now=500)
        for label,write,want in (('no record',lambda i:None,'FAILED'),('another request',lambda i:self.traffic('f'*32),'FAILED'),
                                 ('earlier instance',lambda i:self.traffic(i,999.0),'FAILED'),('this instance',lambda i:self.traffic(i),'RESUMED')):
            with self.subTest(label=label):
                for name in (br.STATE,br.TRAFFIC):
                    try:(self.runtime/name).unlink()
                    except OSError:pass
                self.calls.clear();self.mode={'mode':'off'}
                def begun(ident,write=write):
                    data={'id':ident,'phase':'RUNNING','ran':True,'started':1000.0}
                    agent.atomic_json(self.persist/br.PAIR_STATE,{'data':data,'sha256':agent.checksum(data)});write(ident)
                with patch.object(self,'begun',side_effect=begun):
                    self.assertEqual(self.run_once(),want,label)
                if want=='FAILED':self.assertEqual(self.state()['code'],'AUTO-RESUME-UNCONFIRMED',label)

    def test_review_v008_a_restart_resume_keeps_watching_a_begun_session_for_its_channel(self):
        """Review a12-3 v008: a supervisor-restart resume (not slow) whose session began but whose channel is proven only after the
        window ends RESUMED (FAILED/AUTO-RESUME-UNCONFIRMED shown meanwhile), not FAILED for good."""
        br.remember(self.persist,now=500)
        clock=[0.0];shown=[]
        def begun(ident):
            data={'id':ident,'phase':'RUNNING','ran':True,'started':1000.0}
            agent.atomic_json(self.persist/br.PAIR_STATE,{'data':data,'sha256':agent.checksum(data)})
        def sleep(seconds):
            clock[0]+=seconds
            try:shown.append(self.state()['state'])
            except (OSError,ValueError):pass
            if clock[0]>=br.WINDOW+120 and not (self.runtime/br.TRAFFIC).exists():self.traffic(self.mode['id'])
        with patch.object(self,'begun',side_effect=begun):
            got=br._resume(self.runtime,self.persist,sleep,lambda:clock[0],br.WINDOW,'supervisor-restart')
        self.assertEqual(got[0],'RESUMED');self.assertIn('FAILED',shown,'the window ended without proof first')
        self.assertEqual(self.state()['state'],'RESUMED')

    def run_once(self,**kw):
        clock=[0.0]
        def sleep(seconds):clock[0]+=seconds
        return br.run(self.runtime,self.persist,sleep=sleep,uptime=kw.get('uptime',60),clock=lambda:clock[0])

    def test_a1233_reserve_hold_at_the_cut_resumes_by_itself(self):
        """a12-33 (real power cut on the MT3000 15.11.2026, series a1231 3113/3114): the cut came while the reserve was held (journal
        COMMITTED, RESTART-INTERRUPTED-RESERVE-HOLD), Auto on. After the boot Start is refused for minutes (TRANSACTION-IN-PROGRESS,
        PAIR-RECOVERY-REQUIRED while the supervisor recovers); the resume keeps trying and Auto comes back without any owner Start
        (owner rule 31.10.2026). Lua twin: test_boot_resume.lua 'a12-33: reserve hold at the cut'."""
        br.remember(self.persist,now=500)
        tip={'accepted':False,'blockers':['TRANSACTION-IN-PROGRESS']};held={'accepted':False,'blockers':['PAIR-RECOVERY-REQUIRED']}
        self.replies=[tip,tip]+[held]*40+[{'accepted':True,'queued':True}]
        self.assertEqual(self.run_once(),'RESUMED')
        self.assertEqual(len(self.calls),43)
        self.assertTrue(all(call=={'control_revision':'a'*32,'request_source':'programmatic'} for call in self.calls))
        row=self.state();self.assertEqual((row['state'],row['trigger']),('RESUMED','boot'))

    def test_owner_start_before_the_cut_is_resumed_once(self):
        br.remember(self.persist,now=500)
        self.assertEqual(self.run_once(),'RESUMED')
        self.assertEqual(self.calls,[{'control_revision':'a'*32,'request_source':'programmatic'}])
        self.assertEqual(self.state()['state'],'RESUMED')
        self.assertIsNone(self.run_once())  # once per boot
        self.assertEqual(len(self.calls),1)

    def test_a_later_stop_wins_an_older_one_does_not(self):
        br.remember(self.persist,now=500)
        agent.atomic_json(self.persist/'native-stop.json',{'requested':600.0,'trial':None})
        self.assertEqual(self.run_once(),'SKIPPED');self.assertEqual(self.state()['code'],'AUTO-RESUME-STOPPED');self.assertEqual(self.calls,[])
        (self.runtime/br.STATE).unlink()
        agent.atomic_json(self.persist/'native-stop.json',{'requested':400.0,'trial':None})
        self.assertEqual(self.run_once(),'RESUMED')

    def test_no_marker_or_old_boot_does_nothing(self):
        self.assertEqual(self.run_once(),'SKIPPED');self.assertEqual(self.state()['code'],'AUTO-RESUME-NOT-REQUESTED')
        (self.runtime/br.STATE).unlink();br.remember(self.persist,now=500)
        self.assertIsNone(self.run_once(uptime=5000));self.assertEqual(self.calls,[])

    def test_refusals_retry_and_a_final_code_stops(self):
        br.remember(self.persist,now=500)
        self.replies=[{'accepted':False,'blockers':['TRANSACTION-IN-PROGRESS']},{'accepted':True}]
        self.assertEqual(self.run_once(),'RESUMED');self.assertEqual(len(self.calls),2)
        (self.runtime/br.STATE).unlink();self.calls.clear();self.mode={'mode':'off'}
        self.replies=[{'accepted':False,'blockers':['JOURNAL-INTEGRITY-FAILED']}]
        self.assertEqual(self.run_once(),'FAILED');self.assertEqual(self.state()['code'],'JOURNAL-INTEGRITY-FAILED')

    def test_integrity_auto_blocked_is_final(self):
        # IR-03 (integration review 07.11.2026): BH-04's refusal holds for the whole service run, no retry every 5 s
        br.remember(self.persist,now=500)
        self.replies=[{'accepted':False,'blockers':['INTEGRITY-AUTO-BLOCKED']},{'accepted':True}]
        clock=[0.0]
        def sleep(s):clock[0]+=s
        self.assertEqual(br.run(self.runtime,self.persist,sleep=sleep,uptime=60,clock=lambda:clock[0]),'FAILED');self.assertEqual(self.state()['code'],'INTEGRITY-AUTO-BLOCKED')
        self.assertEqual(len(self.calls),1,'Start is pressed once, not every 5 s for the window')

    def test_maintenance_in_progress_keeps_waiting(self):
        # IR-03: a package operation ends within the window, so MAINTENANCE-IN-PROGRESS is not final
        self.assertNotIn('MAINTENANCE-IN-PROGRESS',br.FINAL)
        br.remember(self.persist,now=500)
        self.replies=[{'accepted':False,'blockers':['MAINTENANCE-IN-PROGRESS']}]*3+[{'accepted':True}]
        self.assertEqual(self.run_once(),'RESUMED');self.assertEqual(len(self.calls),4)

    def test_marker_matches_the_lua_format(self):
        br.remember(self.persist,now=500)
        row=json.loads((self.persist/br.MARKER).read_text())
        self.assertEqual(row,{'enabled':True,'time':500.0,'request_source':'manual'})

    # Owner decision extension 31.10.2026: an unintended supervisor restart (kill -9, crash) without a reboot
    def supervisor_start(self,ident):
        self.mode={'mode':'off'}  # the restarted supervisor's recovery fenced the intent
        agent.atomic_json(self.runtime/br.SUPERVISOR,{'id':ident*32,'time':1.0})

    def test_supervisor_killed_in_idle_is_resumed_once_per_supervisor_start(self):
        br.remember(self.persist,now=500);self.supervisor_start('1')
        state,handled=br._boot(self.runtime,self.persist,lambda s:None,60,lambda:0.0)
        self.assertEqual((state,handled),('RESUMED','1'*32))
        br.watch(self.runtime,self.persist,sleep=lambda s:None,handled=handled,rounds=2)
        self.assertEqual(len(self.calls),1,'the same supervisor start is never resumed twice')
        self.supervisor_start('2')
        br.watch(self.runtime,self.persist,sleep=lambda s:None,handled=handled,rounds=2)
        self.assertEqual(len(self.calls),2)
        self.assertEqual((self.state()['state'],self.state()['trigger'],self.state()['supervisor']),('RESUMED','supervisor-restart','2'*32))

    def test_supervisor_killed_after_a_stop_stays_off(self):
        br.remember(self.persist,now=500);self.supervisor_start('1')
        agent.atomic_json(self.persist/'native-stop.json',{'requested':600.0,'trial':None})
        self.supervisor_start('2')
        br.watch(self.runtime,self.persist,sleep=lambda s:None,handled='1'*32,rounds=1)
        self.assertEqual(self.calls,[]);self.assertEqual(self.state()['code'],'AUTO-RESUME-STOPPED')

    def test_a_crash_loop_is_bounded(self):
        """P5: a supervisor restart during the watch of a resume fences the intent; the same run presses Start again only after
        BACKOFF (15, 30, 60, ... s - never a burst), and a new run per token stays bounded by RESTART_LIMIT."""
        br.remember(self.persist,now=500)
        clock=[0.0];slept=[0];pressed_at=[]
        real=auto_control.start.side_effect
        def start(**kw):pressed_at.append(clock[0]);return real(**kw)
        auto_control.start.side_effect=start
        def sleep(s):
            clock[0]+=s;slept[0]+=1
            if slept[0]<=15:self.supervisor_start('0123456789abcdef'[slept[0]%16])  # a crash every pass for a while
        br.watch(self.runtime,self.persist,sleep=sleep,clock=lambda:clock[0],rounds=1)
        gaps=[b-a for a,b in zip(pressed_at,pressed_at[1:])]
        self.assertTrue(2<=len(pressed_at)<=8,pressed_at)
        self.assertTrue(all(g>=br.BACKOFF[0] for g in gaps),gaps)
        self.assertEqual(self.state()['state'],'RESUMED','the crashes stopped: the last Start runs and is proven')

    # 01.11.2026 (BOOT-RECOVERY-2026-11-01.ru.md): Stop wins before every attempt; a failed pair start is retried
    def test_every_is_five_seconds_and_a_stop_during_the_window_wins(self):
        self.assertEqual(br.EVERY,5)
        br.remember(self.persist,now=500)
        self.replies=[{'accepted':False,'blockers':['PAIR-RECOVERY-REQUIRED']},{'accepted':True}]
        def sleep(seconds):
            agent.atomic_json(self.persist/'native-stop.json',{'requested':600.0,'trial':None})  # the owner's Stop
        self.assertEqual(br.run(self.runtime,self.persist,sleep=sleep,uptime=60),'SKIPPED')
        self.assertEqual(len(self.calls),1);self.assertEqual(self.state()['code'],'AUTO-RESUME-STOPPED')

    def failing(self):
        """start() queues a request with an id; fail() is pair.fail_request for it."""
        def start(**kw):
            self.calls.append(kw);self.mode={'mode':'on','id':'%032x'%len(self.calls),'revision':'a'*32};self.begun(self.mode['id']);return {'accepted':True}
        p=patch.object(auto_control,'start',side_effect=start);p.start();self.addCleanup(p.stop)
        def fail():
            self.mode={'mode':'off','failed_request_id':self.mode['id'],'failure_code':'VENDOR-WORKER-QUIET-UNVERIFIED','revision':'a'*32}
        return fail

    def test_an_accepted_start_whose_pair_start_fails_is_pressed_again_bounded(self):
        br.remember(self.persist,now=500);fail=self.failing()
        clock=[0.0];slept=[0]
        def sleep(seconds):
            clock[0]+=seconds;slept[0]+=1
            if slept[0]%3==0 and self.mode.get('mode')=='on':fail()  # each queued start fails ~15 s later
        state=br._resume(self.runtime,self.persist,sleep,lambda:clock[0],br.WINDOW,'boot')[0]
        self.assertEqual(state,'FAILED');self.assertEqual(self.state()['code'],'VENDOR-WORKER-QUIET-UNVERIFIED')
        # plug-cut test 09.11.2026: pressed again inside the window (every RETRY_PAUSE after START_RETRIES), FAILED only after it
        self.assertGreater(len(self.calls),1+br.START_RETRIES)
        self.assertGreater(clock[0],br.WINDOW)

    def test_a_start_that_fails_three_times_then_works_resumes_inside_the_window(self):
        """Plug-cut test 09.11.2026 (MT3000): the reserve's provider refused it ~3 min after the boot, three Starts failed
        VENDOR-WORKER-QUIET-UNVERIFIED; the fourth (still inside the window) works -> RESUMED, not FAILED."""
        br.remember(self.persist,now=500);fail=self.failing()
        clock=[0.0];slept=[0]
        def sleep(seconds):
            clock[0]+=seconds;slept[0]+=1
            if slept[0]%3==0 and self.mode.get('mode')=='on' and len(self.calls)<=1+br.START_RETRIES:fail()
        state=br._resume(self.runtime,self.persist,sleep,lambda:clock[0],br.WINDOW,'boot')[0]
        self.assertEqual(state,'RESUMED');self.assertEqual(len(self.calls),2+br.START_RETRIES)

    def run_failing(self,fail_until,stop_at=None,slow=False):
        """Owner decision 09.11.2026: every queued start fails ~15 s later while fail_until(clock) is true."""
        br.remember(self.persist,now=500);fail=self.failing()
        clock=[0.0];starts=[];states=[]
        def sleep(seconds):
            clock[0]+=seconds
            if self.mode.get('mode')=='on' and fail_until(clock[0]):fail()
            if len(self.calls)>len(starts):starts.append(clock[0])
            states.append((clock[0],self.state().get('state') if (self.runtime/br.STATE).exists() else None))
            if stop_at is not None and clock[0]>=stop_at:
                agent.atomic_json(self.persist/'native-stop.json',{'requested':900.0,'trial':None})  # the owner's Stop
        result=br._resume(self.runtime,self.persist,sleep,lambda:clock[0],br.HOUR,'boot',slow)[0]
        return result,starts,states,clock[0]

    def test_vendor_busy_for_20_minutes_then_ok_resumes_without_a_burst(self):
        result,starts,states,_=self.run_failing(lambda now:now<1200)
        self.assertEqual(result,'RESUMED')
        self.assertNotIn('FAILED',[st for _,st in states])
        gaps=[b-a for a,b in zip(starts,starts[1:])]
        self.assertTrue(all(g>=15 for g in gaps),gaps)
        self.assertTrue(8<=len(self.calls)<=25,len(self.calls))

    def test_never_ok_fails_after_the_hour_then_retries_slowly_until_the_owner_stop(self):
        result,starts,states,end=self.run_failing(lambda now:True,stop_at=br.HOUR+3*br.SLOW_EVERY,slow=True)
        self.assertEqual(result,'SKIPPED');self.assertEqual(self.state()['code'],'AUTO-RESUME-STOPPED')
        first_failed=min(t for t,st in states if st=='FAILED')
        self.assertGreaterEqual(first_failed,br.HOUR)
        late=[t for t in starts if t>br.HOUR]
        self.assertTrue(2<=len(late)<=4,late)
        # run() (not the boot thread): the call returns FAILED at the hour with the last code
        self.calls.clear()
        (self.runtime/br.STATE).unlink()
        result,_,_,_=self.run_failing(lambda now:True)
        self.assertEqual(result,'FAILED');self.assertEqual(self.state()['code'],'VENDOR-WORKER-QUIET-UNVERIFIED')

    def test_a_running_start_is_watched_for_the_window_and_a_later_failure_is_pressed_again(self):
        """P5 (plug-cut test 09.11.2026): RESUMED only on proof at the end of the window; a failure after the old 240 s watch, a
        re-adopted request (new id) that fails, or a lost Start is pressed again; only the owner's Stop ends it at once."""
        br.remember(self.persist,now=500);fail=self.failing()
        clock=[0.0]
        def sleep(seconds):clock[0]+=seconds
        self.assertEqual(br._resume(self.runtime,self.persist,sleep,lambda:clock[0],br.WINDOW,'boot')[0],'RESUMED')
        self.assertEqual(len(self.calls),1);self.assertGreaterEqual(clock[0],br.WINDOW)
        # the pair start fails after 300 s (begin quiet + ifup): pressed again, then proven
        self.calls.clear();(self.runtime/br.STATE).unlink();self.mode={'mode':'off'};clock[0]=0.0
        def sleep(seconds):
            clock[0]+=seconds
            if len(self.calls)==1 and clock[0]>=300 and self.mode.get('mode')=='on':fail()
        self.assertEqual(br._resume(self.runtime,self.persist,sleep,lambda:clock[0],br.WINDOW,'boot')[0],'RESUMED')
        self.assertEqual(len(self.calls),2)
        # a failed request that is not one this resume saw, or an off row without a newer Stop (lost): pressed again
        for row in ({'mode':'off','failed_request_id':'f'*32,'failure_code':'X','revision':'a'*32},{'mode':'off','revision':'a'*32}):
            self.calls.clear();(self.runtime/br.STATE).unlink();self.mode={'mode':'off'};clock[0]=0.0
            def sleep(seconds,row=row):
                clock[0]+=seconds
                if len(self.calls)==1 and clock[0]>=100:self.mode=dict(row)
            self.assertEqual(br._resume(self.runtime,self.persist,sleep,lambda:clock[0],br.WINDOW,'boot')[0],'RESUMED')
            self.assertEqual(len(self.calls),2,row)
        # the owner's Stop (a newer latch) wins at once
        self.calls.clear();(self.runtime/br.STATE).unlink();self.mode={'mode':'off'};clock[0]=0.0
        def sleep(seconds):
            clock[0]+=seconds
            if clock[0]>=100 and self.mode.get('mode')=='on':
                agent.atomic_json(self.persist/'native-stop.json',{'requested':900.0,'trial':None});self.mode={'mode':'off','request_source':'manual'}
        self.assertEqual(br._resume(self.runtime,self.persist,sleep,lambda:clock[0],br.WINDOW,'boot')[0],'SKIPPED')
        self.assertEqual(len(self.calls),1);self.assertEqual(self.state()['code'],'AUTO-RESUME-STOPPED')

    def test_a_retry_after_a_failed_pair_start_respects_the_window(self):
        br.remember(self.persist,now=500);fail=self.failing()
        clock=[0.0]
        def sleep(seconds):
            clock[0]+=seconds
            if self.mode.get('mode')=='on':clock[0]+=br.WINDOW;fail()
        self.assertEqual(br._resume(self.runtime,self.persist,sleep,lambda:clock[0],br.WINDOW,'boot')[0],'FAILED')
        self.assertEqual(len(self.calls),1,'no press after the window')

    def test_a_monitor_restart_keeps_the_token_its_boot_decision_handled(self):
        br.remember(self.persist,now=500);self.supervisor_start('1')
        agent.atomic_json(self.runtime/br.STATE,{'state':'RESUMED','supervisor':'1'*32})
        self.assertEqual(br._boot(self.runtime,self.persist,lambda s:None,60,lambda:0.0),(None,'1'*32))

    def test_a1241_a_cut_waiting_boot_episode_only_watches_then_resumes_once_by_the_marker(self):
        """a12-41 (Nano round 9, P3 boot-resume-state-exists): a monitor restart in a boot episode still WAITING. The new boot thread
        starts nothing itself (test_boot_notice Kill: it only watches), hands watch() no handled start, and watch() resumes once
        with the current supervisor start, the durable marker deciding. A decided row and a Stop stay as before. Lua twin:
        test_boot_resume.lua 'a12-41: a cut WAITING boot episode'."""
        br.remember(self.persist,now=500);self.supervisor_start('1')
        agent.atomic_json(self.runtime/br.STATE,{'state':'WAITING','code':'TRANSACTION-IN-PROGRESS','attempts':3,'trigger':'boot','supervisor':'1'*32})
        self.assertEqual(br._boot(self.runtime,self.persist,lambda s:None,60,lambda:0.0),(None,None))
        self.assertEqual(self.calls,[],'the restarted boot thread itself starts nothing')
        br.watch(self.runtime,self.persist,sleep=lambda s:None,handled=None,rounds=2)
        self.assertEqual(len(self.calls),1,'resumed once')
        self.assertEqual((self.state()['state'],self.state()['trigger']),('RESUMED','supervisor-restart'))
        # a supervisor-restart row still WAITING: only a new supervisor start is served (bounded as before)
        agent.atomic_json(self.runtime/br.STATE,{'state':'WAITING','code':'X','attempts':1,'trigger':'supervisor-restart','supervisor':'1'*32})
        self.assertEqual(br._boot(self.runtime,self.persist,lambda s:None,60,lambda:0.0),(None,'1'*32))
        # the owner's Stop after the cut wins: nothing is started
        self.calls.clear();self.mode={'mode':'off'}
        agent.atomic_json(self.persist/'native-stop.json',{'requested':600.0,'trial':None})
        agent.atomic_json(self.runtime/br.STATE,{'state':'WAITING','code':'X','attempts':1,'trigger':'boot','supervisor':'1'*32})
        self.assertEqual(br._boot(self.runtime,self.persist,lambda s:None,60,lambda:0.0),(None,None))
        br.watch(self.runtime,self.persist,sleep=lambda s:None,handled=None,rounds=1)
        self.assertEqual(self.calls,[]);self.assertEqual(self.state()['code'],'AUTO-RESUME-STOPPED')


if __name__=='__main__':
    unittest.main()
