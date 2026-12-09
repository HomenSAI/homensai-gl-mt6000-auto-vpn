"""On-router experiment engine and runner (experiment.py, experiment_control.py; 2.1.0-alpha11). No router: a fake
Router over a temporary runtime/persist pair. Covers the power calculation with fixed inputs, the science curve, the
schedule (balanced randomised crossover), shadow evaluation on synthetic probes, statistics (Wilson, Newcombe, rate
ratio, bootstrap, Holm), verdict / recommendation rules, the runner (alternation, washout, flash-write bound), stop
with partial data and exact restore, reboot resume, guard refusals, Auto restarted only when it was on, Telegram
schedule and message builder. Design note: router/tests/EXPERIMENT-PAGE-NOTE.md.
"""
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent/'files/usr/lib/homensai-vpn'
sys.path.insert(0,str(ROOT))
import experiment as X  # noqa: E402
import experiment_control as C  # noqa: E402

CAT=X.load_catalogue()
T0=1_800_000_000.0
BASE_SETTINGS={'failure_model':'hmm','reserve_probe_interval':0,'heartbeat_quorum':False,'parallel_recheck':False,
               'retry_backoff':'fibonacci','recovery_flap_model':'double','probe_spread':True,
               # R8: the options of the 12 further methods, as inventory.lua reads them on a fresh install
               'recovery_primary_stable':120,'recovery_rescue_stable':10,'recovery_return_policy':'healthy_primary',
               'cusum_trigger':False,'rtt_watch':False,'server_pick':False,'server_pick_model':'simple','response_metric':'icmp-1.1.1.1',
               'response_compare':False,'fast_switch':True,'advisor_mode':'advice','advisor_window':7,'slider_fast':False,'slider_turbo':False}


class FakeRouter(C.Router):
    def __init__(self,tmp,settings=None,auto=False):
        self.tmp=Path(tmp);(self.tmp/'run').mkdir();(self.tmp/'etc').mkdir()
        self.s=dict(BASE_SETTINGS,**(settings or {}));self.auto=auto;self.calls=[];self.writes={};self.sent=[]
        self.st={'time':T0,'samples':[],'native_failover':{'source':'p1','target':'p2'},'auto_control':{'control_revision':'a'*32}}
        self.route_now='source';self.calm_code=None;self.maint=None;self.telegram_code=None;self.save_code=None;self.start_ok=True

    def paths(self):return self.tmp/'run',self.tmp/'etc'
    def write(self,path,value):
        self.writes[str(path)]=self.writes.get(str(path),0)+1
        Path(path).write_text(json.dumps(value),encoding='utf-8')
    def settings(self):return dict(self.s)
    def status(self):return self.st
    def save(self,kind,arguments):
        self.calls.append(('save',kind,dict(arguments)))
        if self.save_code:return {'saved':False,'code':self.save_code}
        if kind=='slider':
            if set(arguments)=={'slider_t'}:
                self.s.update(slider_t=arguments['slider_t'],hmm_theta=0.6,hmm_dur_b=3,return_pg=0.8,recovery_rescue_stable=5)
            else:
                for k,v in arguments.items():
                    if v is None:self.s.pop(k,None)
                    else:self.s[k]=v
            return {'saved':True}
        if kind=='advisor':self.s['advisor_mode']=arguments['mode'];return {'saved':True}
        for k,v in arguments.items():
            if kind=='detector':self.s[k]=v
            elif kind=='response':self.s[{'metric':'response_metric','compare':'response_compare'}.get(k,k)]=v
            elif k=='flap_model':self.s['recovery_flap_model']=v
            elif k=='failure_model':self.s['failure_model']=v
            elif k in ('primary_stable','return_policy'):self.s['recovery_'+k]=v
        return {'saved':True}
    def auto_on(self):return self.auto
    def config_blocked(self):return 'CONFIG-STOP-AUTO-FIRST' if self.auto else None
    def auto_stop(self):self.calls.append(('stop',));self.auto=False;return {'queued':True}
    def auto_start(self):
        self.calls.append(('start',))
        if self.start_ok:self.auto=True;return {'accepted':True}
        return {'accepted':False}
    def maintenance(self):return self.maint
    def journal(self):return None
    def route(self,status,now):return self.route_now
    def calm(self,status,now):return self.calm_code
    def telegram(self,text):self.sent.append(text);return self.telegram_code,300
    def spawn(self,*args):self.calls.append(('spawn',)+args)
    def log(self,line):self.calls.append(('log',line))
    def allow(self,name,seconds):return True


def sample(identifier,t,ok=True,code='VPN-003'):
    if ok:return {'id':identifier,'time':t,'code':None,'dns_ok':True,'https_success':3}
    return {'id':identifier,'time':t,'code':code,'dns_ok':False,'https_success':0}


class Power(unittest.TestCase):
    def test_fixed_inputs(self):
        base=dict(CAT['baseline_prior'])
        z2=(1.959963984540054+0.8416212335729143)**2
        # consecutive (shadow, false alarms): transients 6/day -> 0.25/h, effect 0.3
        l0=0.25;l1=0.175
        want=round(z2*(l0+l1)/(l0-l1)**2,1)
        got=X.hours_needed(CAT,X.method(CAT,'consecutive'),base)
        self.assertAlmostEqual(got['hours'],want,places=1);self.assertAlmostEqual(got['hours'],593.0,places=0)
        # flap-halflife (crossover, departures 1.5/day, effect 0.3): 2 arms and a washout of a third of each 1 h period
        l0=1.5/24;l1=l0*0.7
        want=round(2*z2*(l0+l1)/(l0-l1)**2/(1-1/3),1)
        self.assertAlmostEqual(X.hours_needed(CAT,X.method(CAT,'flap-halflife'),base)['hours'],want,places=1)
        # probe load: low variance, a few hours
        self.assertLess(X.hours_needed(CAT,X.method(CAT,'reserve-probe-60'),base)['hours'],5)
        # shadow delay with paired correlation 0.5
        n=2*z2*4.0**2/(0.25*9.0)**2*0.5
        self.assertAlmostEqual(X.hours_needed(CAT,X.method(CAT,'hmm-fast'),base)['hours'],round(n/(2.0/24),1),places=1)

    def test_router_baseline_replaces_priors(self):
        journal={'days':5,'pair':{'switches':10,'unnecessary':2},'tunnels':{'a':{'outages':20},'b':{'outages':5}}}
        b=X.baseline(CAT,journal)
        self.assertEqual(b['source'],'router');self.assertAlmostEqual(b['outages_per_day'],5.0);self.assertAlmostEqual(b['departures_per_day'],2.0)
        self.assertEqual(X.baseline(CAT,{'days':2})['source'],'prior')

    def test_every_method_has_a_state_and_hours(self):
        for m in CAT['methods']:
            self.assertIn(m['state'],CAT['states']);self.assertGreaterEqual(X.hours_needed(CAT,m,CAT['baseline_prior'])['hours'],1.0)
            self.assertIn(m['primary'],CAT['metrics'])


class Curve(unittest.TestCase):
    def test_formula(self):
        self.assertEqual(X.curve_values(CAT,0.0),({},[]))
        v,m=X.curve_values(CAT,0.1);self.assertEqual(v,{'reserve_probe_interval':120});self.assertEqual(m,['reserve-probe-60'])
        v,_=X.curve_values(CAT,0.15);self.assertEqual(v['reserve_probe_interval'],90)
        v,m=X.curve_values(CAT,1.0);self.assertEqual(len(m),5);self.assertEqual(v['failure_model'],'hmm-fast')
        self.assertEqual(len(X.curve_table(CAT)),21)
        with self.assertRaises(ValueError):X.curve_values(CAT,1.5)

    def test_curve_validation_and_conflict(self):
        arm=X.arms(CAT,{'curve':1.0},BASE_SETTINGS)
        self.assertEqual(arm['design'],'crossover');self.assertTrue(arm['stop']);self.assertEqual(arm['detector']['model'],'hmm-fast')
        self.assertIsNone(X.conflicts(CAT,arm['science'],BASE_SETTINGS))
        self.assertEqual(X.conflicts(CAT,arm['science'],dict(BASE_SETTINGS,hmm_or_failures=2)),'EXPERIMENT-UNSAFE-COMBINATION')
        # the product's own validators see the payloads
        jobs=dict(C.payloads(arm['science'],BASE_SETTINGS))
        self.assertEqual(jobs['detector'],{'reserve_probe_interval':60,'heartbeat_quorum':True,'parallel_recheck':True})
        self.assertEqual(jobs['recovery']['flap_model'],'halflife');self.assertEqual(jobs['recovery']['failure_model'],'hmm-fast')
        from setup_config import detector_payload
        from recovery_settings import payload
        detector_payload(jobs['detector']);payload(jobs['recovery'])
        with self.assertRaises(ValueError):X.arms(CAT,{'curve':0.0},BASE_SETTINGS)

    def test_no_difference(self):
        with self.assertRaises(ValueError) as e:X.arms(CAT,{'method':'reserve-probe-60'},dict(BASE_SETTINGS,reserve_probe_interval=60))
        self.assertEqual(str(e.exception),'EXPERIMENT-NO-DIFFERENCE')


class Schedule(unittest.TestCase):
    def test_balanced_randomised_crossover(self):
        p=X.plan('abc',86400,'crossover',600)
        self.assertEqual(p['period'],3600);self.assertEqual(len(p['order']),24);self.assertEqual(p['order'].count('A'),12)
        for i in range(0,24,2):self.assertIn(p['order'][i:i+2],('AB','BA'))
        self.assertEqual(p,X.plan('abc',86400,'crossover',600))
        self.assertNotEqual(p['order'],X.plan('abd',86400*7,'crossover',600)['order'][:24]+'x')
        one=X.plan('x',3600,'crossover',1800);self.assertEqual(one['period'],1800);self.assertEqual(one['washout'],600)
        self.assertEqual(X.plan('x',86400,'shadow',0)['order'],'S')


class Shadow(unittest.TestCase):
    def stream(self):
        rows=[];t=T0
        for i in range(30):rows.append(sample('p1',t));t+=10
        for i in range(8):rows.append(sample('p1',t,False));t+=5     # 40 s outage
        for i in range(10):rows.append(sample('p1',t));t+=10
        rows.append(sample('p1',t,False));t+=4;rows.append(sample('p1',t,False));t+=4           # 8 s transient
        for i in range(10):rows.append(sample('p1',t));t+=10
        return rows

    def run_pair(self,spec_o,spec_s):
        sh=X.Shadow(spec_o,spec_s);out={'o':X.new_counters(),'s':X.new_counters(),'pd':[]}
        for s in self.stream():sh.feed(s,out)
        return out

    def test_same_probes_both_detectors(self):
        import channel_model as CM
        out=self.run_pair({'type':'hmm','p':CM.params('hmm'),'or_k':None},{'type':'consecutive','k':2})
        self.assertEqual(out['o']['ref'],1);self.assertEqual(out['s']['ref'],1)
        self.assertEqual(out['o']['det']+out['o']['miss'],1)
        self.assertEqual(out['s']['det'],1);self.assertEqual(out['s']['fa'],1)   # 2 in a row fires on the transient
        self.assertEqual(len(out['pd']),out['o']['det'])

    def test_detector_spec_follows_settings(self):
        self.assertEqual(X.detector_spec(dict(BASE_SETTINGS,failure_model='consecutive'))['type'],'consecutive')
        s=X.detector_spec(BASE_SETTINGS,{'type':'hmm','model':'hmm-fast'});self.assertAlmostEqual(s['p']['theta'],0.7)


class Stats(unittest.TestCase):
    def test_wilson_newcombe(self):
        lo,hi=X.wilson(5,10);self.assertAlmostEqual(lo,0.2366,places=3);self.assertAlmostEqual(hi,0.7634,places=3)
        self.assertEqual(X.wilson(0,0),(None,None))
        lo,hi=X.newcombe(56,70,48,80);self.assertAlmostEqual(lo,0.0524,places=3);self.assertAlmostEqual(hi,0.3339,places=3)  # Newcombe 1998 example

    def test_rate_and_holm(self):
        r=X.rate_advantage(20,10,10,10);self.assertGreater(r['adv'],40);self.assertLess(r['lo'],r['adv']);self.assertGreater(r['hi'],r['adv'])
        h=X.holm({'a':0.01,'b':0.04,'c':0.03});self.assertAlmostEqual(h['a'],0.03);self.assertAlmostEqual(h['c'],0.06);self.assertAlmostEqual(h['b'],0.06)

    def test_bootstrap_deterministic(self):
        pairs=[[10+i%3,7+i%4] for i in range(20)]
        a=X.delay_paired(pairs,7);b=X.delay_paired(pairs,7)
        self.assertEqual(a,b);self.assertGreater(a['adv'],0);self.assertLessEqual(a['lo'],a['adv']);self.assertGreaterEqual(a['hi'],a['adv'])

    def test_verdict_and_recommendation(self):
        self.assertEqual(X.verdict({'lo':2,'hi':20},0.2),'better');self.assertEqual(X.verdict({'lo':-20,'hi':-1},0.2),'worse')
        self.assertEqual(X.verdict({'lo':-5,'hi':6},0.2),'same');self.assertEqual(X.verdict({'lo':-30,'hi':40},0.2),'inconclusive')
        self.assertEqual(X.recommend({'lo':1,'hi':9}),'experimental');self.assertEqual(X.recommend({'lo':-9,'hi':-1}),'standard')
        self.assertEqual(X.recommend({'lo':-1,'hi':9}),'wait');self.assertEqual(X.recommend(None),'wait')


class Runner(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)

    def router(self,**kw):return FakeRouter(self.tmp.name,**kw)

    def start(self,r,spec,duration=86400,telegram=0):
        res=C.start_reply(dict(spec,duration=duration,report=3600,telegram=telegram),r,now=T0)
        self.assertTrue(res['started'],res);return res

    def drive(self,r,seconds,step=10.0,feed=None):
        clock=[T0];C.X.TICK  # noqa
        state=C.load_state(r);runner=C.Runner(r,state,clock=lambda:clock[0],wait=lambda s:None)
        t=T0;alive=True
        while t<T0+seconds and alive:
            r.st=dict(r.st,time=t,samples=(feed(t) if feed else [sample('p1',t),sample('p2',t)]))
            clock[0]=t;alive=runner.tick();t+=step
        return runner

    def test_crossover_alternates_with_washout_and_bounded_flash(self):
        r=self.router()
        self.start(r,{'method':'reserve-probe-60'})
        self.assertIn(('spawn','run'),r.calls)
        runner=self.drive(r,86400+20)
        st=C.load_state(r)
        self.assertEqual(st['status'],'completed')
        arms=[p['arm'] for p in st['periods']]
        self.assertEqual(arms.count('o'),arms.count('s'))
        self.assertEqual(''.join('A' if a=='o' else 'B' for a in arms),st['plan']['order'])
        for p in st['periods']:self.assertLessEqual(p['exp'],3600-p['w']+20)   # the washout is not counted
        self.assertEqual(sum(1 for p in st['periods'] if p['w']>0),1+sum(1 for a,b in zip(arms,arms[1:]) if a!=b))
        # back to the owner's value at the end, through the validated detector path
        self.assertEqual(r.s['reserve_probe_interval'],0);self.assertIsNotNone(st['restored'])
        # flash: hourly + every period switch + start/end; never per tick
        flash=r.writes[str(C.state_path(r))]
        self.assertLessEqual(flash,24*2+4);self.assertGreater(flash,10)
        self.assertLessEqual(len(X.encode(st)),X.FLASH_MAX)
        rep=X.report(st,T0+86400+30)
        self.assertEqual(rep['primary'],'probe_load');self.assertFalse(rep['provisional'])
        self.assertEqual(len(rep['buckets']),24)

    def test_auto_restarted_only_when_it_was_on(self):
        r=self.router(auto=False);self.start(r,{'method':'parallel-recheck'})
        self.drive(r,3*3600)
        self.assertNotIn(('start',),r.calls);self.assertNotIn(('stop',),r.calls)
        r2=FakeRouter(tempfile.mkdtemp(dir=self.tmp.name),auto=True)
        self.start(r2,{'method':'parallel-recheck'})
        self.drive(r2,3*3600)
        self.assertEqual(r2.calls.count(('stop',)),r2.calls.count(('start',)));self.assertGreater(r2.calls.count(('start',)),0)
        self.assertTrue(r2.auto)

    def test_stop_keeps_data_and_restores(self):
        r=self.router();self.start(r,{'method':'reserve-probe-60'})
        runner=self.drive(r,5*3600);runner.write_live(T0+5*3600,force=True)
        st=C.load_state(r);st['arm']='s';C.apply(r,st['science']);C.save_state(r,st,T0+5*3600)   # a method period is open
        res=C.stop_reply({},r,now=T0+5*3600)
        # restoring may stop/start Auto: never inside the rpc call, a detached step finishes it
        self.assertTrue(res['stopped']);self.assertTrue(res['pending']);self.assertIn(('spawn','stop-finish'),r.calls)
        self.assertEqual(C.load_state(r)['status'],'stopping')
        self.assertEqual(C.start_reply({'method':'hmm-fast','duration':3600},r,now=T0+5*3600)['code'],'EXPERIMENT-ACTIVE')
        self.assertTrue(C.stop_reply({},r,now=T0+5*3600)['pending'])
        self.assertIsNone(C.stop_finish(r,now=T0+5*3600+30))
        st=C.load_state(r);self.assertIsNotNone(st['restored'])
        self.assertEqual(st['status'],'interrupted');self.assertGreaterEqual(len(st['periods']),4);self.assertEqual(r.s['reserve_probe_interval'],0)
        self.assertIn(('spawn','telegram-final'),r.calls)
        self.assertFalse(runner.tick())   # the runner sees the stop and exits without writing
        self.assertEqual(C.stop_reply({},r)['code'],'EXPERIMENT-NONE')
        rep=X.report(st,T0+5*3600);self.assertIn('probe_load',rep['metrics'])

    def test_reboot_resume_restores_owner_settings_first(self):
        r=self.router();self.start(r,{'method':'reserve-probe-60'})
        self.drive(r,2*3600+100)
        st=C.load_state(r)
        if st['arm']!='s':   # make sure the method's period is the open one
            C.apply(r,st['science']);st['arm']='s';C.save_state(r,st,T0+2*3600)
        r.remove(C.live_path(r))   # RAM is gone after a reboot
        self.assertIsNone(C.boot(r,now=T0+3*3600))
        st=C.load_state(r)
        self.assertIn('EXPERIMENT-REBOOT-GAP',st['notes']);self.assertEqual(r.s['reserve_probe_interval'],0);self.assertIsNone(st['arm'])
        self.assertEqual(st['status'],'running');self.assertIn(('spawn','run'),r.calls)
        self.assertEqual(C.boot(r,now=T0+90000),'EXPERIMENT-ENDED-OFFLINE')
        self.assertEqual(C.load_state(r)['status'],'completed')

    def test_guard_refusals(self):
        r=self.router();r.maint='MAINTENANCE-IN-PROGRESS'
        self.assertEqual(C.start_reply({'method':'reserve-probe-60','duration':3600},r,now=T0)['code'],'MAINTENANCE-IN-PROGRESS')
        r.maint=None;r.st['time']=T0-1000
        self.assertEqual(C.start_reply({'method':'hmm-fast','duration':3600},r,now=T0)['code'],'EXPERIMENT-MONITOR-DOWN')
        r.st['time']=T0;r.st['integrity']={'mode':'no-auto'}
        self.assertEqual(C.start_reply({'method':'reserve-probe-60','duration':3600},r,now=T0)['code'],'EXPERIMENT-INTEGRITY-NO-AUTO')
        self.assertTrue(C.start_reply({'method':'hmm-fast','duration':3600},r,now=T0)['started'])   # shadow changes nothing
        self.assertEqual(C.start_reply({'method':'reserve-probe-60','duration':3600},r,now=T0)['code'],'EXPERIMENT-ACTIVE')
        r2=FakeRouter(tempfile.mkdtemp(dir=self.tmp.name));r2.st['auto_control']['pair']={'code':'PAIR-OUTSIDE-CHANGE-HELD'}
        self.assertEqual(C.start_reply({'method':'reserve-probe-60','duration':3600},r2,now=T0)['code'],'PAIR-OUTSIDE-CHANGE-HELD')
        r2.st['auto_control']={'control_revision':'a'*32};r2.calm_code='SPEED-BUSY'
        self.assertEqual(C.start_reply({'method':'reserve-probe-60','duration':3600},r2,now=T0)['code'],'SPEED-BUSY')
        r2.calm_code=None
        self.assertEqual(C.start_reply({'curve':1.0,'duration':3600},FakeRouter(tempfile.mkdtemp(dir=self.tmp.name),settings={'hmm_or_failures':2}),now=T0)['code'],'EXPERIMENT-UNSAFE-COMBINATION')
        for bad in ({'method':'x','duration':5},{'duration':3600},{'method':'hmm-fast','curve':0.5,'duration':3600},{'curve':0,'duration':3600},
                    {'method':'hmm-fast','duration':3600,'report':86400},{'method':'hmm-fast','duration':3600,'telegram':60}):
            self.assertFalse(C.start_reply(bad,r2,now=T0)['started'],bad)
        self.assertEqual(C.start_reply({'method':'nope','duration':3600},r2,now=T0)['code'],'EXPERIMENT-METHOD-UNKNOWN')

    def test_shadow_never_writes_settings(self):
        r=self.router();self.start(r,{'method':'hmm-fast'},duration=3600)
        def feed(t):
            k=int((t-T0)//10)%60
            return [sample('p1',t,ok=not 20<=k<26)]
        self.drive(r,3700,feed=feed)
        self.assertFalse([c for c in r.calls if c[0] in ('save','stop','start')])
        st=C.load_state(r);self.assertEqual(st['status'],'completed')
        self.assertGreater(sum(b['o']['ref'] for b in st['buckets']),0)

    def test_shadow_stop_is_immediate(self):
        r=self.router();self.start(r,{'method':'hmm-fast'},duration=3600)
        self.drive(r,600)
        res=C.stop_reply({},r,now=T0+600)
        self.assertTrue(res['stopped']);self.assertNotIn('pending',res);self.assertEqual(C.load_state(r)['status'],'interrupted')

    def test_failed_applies_never_loop(self):
        r=self.router(auto=True);self.start(r,{'method':'parallel-recheck'});r.save_code='SETUP-SAVE-FAILED'
        self.drive(r,6*3600)
        st=C.load_state(r)
        self.assertEqual(st['status'],'failed');self.assertIn('EXPERIMENT-APPLY-FAILED',st['notes'])
        self.assertLessEqual(r.calls.count(('stop',)),8)   # 3 refused periods + their restores, never one per tick
        self.assertEqual(r.calls.count(('stop',)),r.calls.count(('start',)));self.assertTrue(r.auto)

    def test_restore_failure_is_reported(self):
        r=self.router();self.start(r,{'method':'reserve-probe-60'})
        self.drive(r,4000);r.save_code='SETUP-SAVE-FAILED'
        st=C.load_state(r);st['ours']={'reserve_probe_interval':0};r.s['reserve_probe_interval']=60
        self.assertEqual(C.restore(r,st),'SETUP-SAVE-FAILED');self.assertIsNone(st['restored'])

    def test_telegram_schedule_and_text(self):
        r=self.router();self.start(r,{'method':'reserve-probe-60'},telegram=3600)
        self.drive(r,3*3600+20)
        self.assertGreaterEqual(len(r.sent),2);self.assertLessEqual(len(r.sent),4)
        text=r.sent[0]
        for word in ('Эксперимент','experiment','reserve-probe-60','Рекомендация','Recommendation','правило','rule'):self.assertIn(word,text)
        self.assertNotRegex(text,r'[0-9]+:[A-Za-z0-9_-]{20,}')   # never a token
        r.telegram_code='TELEGRAM-RATE-LIMIT';n=len(r.sent)
        self.drive(r,60)
        st=C.load_state(r)
        if C.stop_reply({},r,now=T0+4*3600).get('pending'):C.stop_finish(r,now=T0+4*3600+2)
        r.telegram_code=None
        self.assertIsNone(C.telegram_final(r,now=T0+4*3600+5))
        self.assertIn('прерван',r.sent[-1]);self.assertIn('Partial result',r.sent[-1])
        self.assertEqual(C.telegram_final(r),'EXPERIMENT-NONE')   # once

    def test_message_builder_rules(self):
        st=X.new_state('f'*32,{'method':'hmm-fast'},X.arms(CAT,{'method':'hmm-fast'},BASE_SETTINGS),CAT,86400,3600,3600,False,T0,BASE_SETTINGS)
        rep={'metrics':{'delay':{'adv':10.0,'lo':1.0,'hi':19.0}},'primary':'delay','recommend':'experimental'}
        text=X.telegram_text(st,rep,T0+3600,CAT)
        self.assertIn('+10 % ± 9 %',text);self.assertIn('оставить экспериментальные настройки',text);self.assertIn('keep the experimental settings',text)
        rep['recommend']='wait';self.assertIn('not enough data yet',X.telegram_text(st,rep,T0+3600,CAT))
        self.assertTrue(X.telegram_due(st,T0+3600));self.assertFalse(X.telegram_due(st,T0+100))

    def test_flash_bound_compaction(self):
        st=X.new_state('e'*32,{'method':'hmm-fast'},X.arms(CAT,{'method':'hmm-fast'},BASE_SETTINGS),CAT,14*86400,3600,0,False,T0,BASE_SETTINGS)
        for i in range(600):
            b=X.bucket_for(st,T0+i*3600) if i<14*24 else {'t':T0+i*3600,'exp':3600.0,'o':X.new_counters(),'s':X.new_counters(),'pd':[]}
            if i>=14*24:st['buckets'].append(b)
            for k in ('o','s'):b[k]['dl']=[float(j) for j in range(X.LIST_CAP)]
            b['pd']=[[1.0,2.0]]*X.LIST_CAP
        X.compact(st)
        self.assertLessEqual(len(st['buckets']),X.MAX_BUCKETS);self.assertLessEqual(len(X.encode(st)),X.FLASH_MAX)

    def test_multi_method_shadow_three_detectors(self):
        """a12-71 (owner after-install rule): ONE shadow experiment carries hmm-fast + consecutive + hmm-or-2, all fed the
        same probes, each with its own report; the single-method API is unchanged; nothing is written to the settings."""
        r=self.router();ids=['hmm-fast','consecutive','hmm-or-2']
        res=self.start(r,{'methods':ids},duration=3600)
        self.assertEqual(res['design'],'shadow')
        st=C.load_state(r);self.assertEqual(st['methods'],ids);self.assertEqual([e['method'] for e in st['extra']],ids[1:])
        self.assertEqual(C.start_reply({'method':'hmm-fast','duration':3600},r,now=T0+60)['code'],'EXPERIMENT-ACTIVE')
        def feed(t):
            k=int((t-T0)//10)%60
            return [sample('p1',t,ok=not 20<=k<26),sample('p2',t,ok=not k in (40,41))]
        runner=self.drive(r,3700,feed=feed)
        self.assertEqual(len(runner.extra),2)
        self.assertFalse([c for c in r.calls if c[0] in ('save','stop','start')])
        st=C.load_state(r);self.assertEqual(st['status'],'completed')
        refs=[sum(b['o']['ref'] for b in st['buckets'])]+[sum(b['o']['ref'] for b in e['buckets']) for e in st['extra']]
        self.assertGreater(refs[0],0);self.assertEqual(len(set(refs)),1,'the same probes, the same reference outages')
        exp=[sum(b['exp'] for b in st['buckets'])]+[sum(b['exp'] for b in e['buckets']) for e in st['extra']]
        self.assertEqual(len(set(exp)),1)
        data=C.read_reply(r,now=T0+3800)
        self.assertEqual(sorted(data['reports']),sorted(ids))
        for i in ids:self.assertIn('metrics',data['reports'][i]);self.assertIn('verdict',data['reports'][i])
        self.assertEqual([e['method'] for e in data['experiment']['extra']],ids[1:])
        # every extra method runs its own detector (consecutive k; hmm OR 2 failures in a row) on the same probes
        self.assertEqual(runner.extra[0].specs['s']['type'],'consecutive')
        self.assertEqual((runner.extra[1].specs['s']['type'],runner.extra[1].specs['s']['or_k']),('hmm',2))
        self.assertEqual(runner.shadow.specs['s']['p']['theta'],0.7,'the first method stays hmm-fast')

    def test_multi_method_refusals_and_single_api(self):
        r=self.router()
        for bad in ({'methods':['hmm-fast']},{'methods':['hmm-fast','hmm-fast']},{'methods':'hmm-fast'},
                    {'methods':['hmm-fast','consecutive','hmm-or-2','hmm-fast-x']},{'methods':['hmm-fast'],'method':'hmm-fast'}):
            self.assertEqual(C.start_reply(dict(bad,duration=3600),r,now=T0)['code'],'EXPERIMENT-FIELDS',bad)
        self.assertEqual(C.start_reply({'methods':['hmm-fast','nope'],'duration':3600},r,now=T0)['code'],'EXPERIMENT-METHOD-UNKNOWN')
        self.assertEqual(C.start_reply({'methods':['hmm-fast','Bad!'],'duration':3600},r,now=T0)['code'],'EXPERIMENT-METHOD-UNKNOWN')
        self.assertEqual(C.start_reply({'methods':['hmm-fast','reserve-probe-60'],'duration':3600},r,now=T0)['code'],'EXPERIMENT-FIELDS','live designs never share')
        self.assertEqual(C.start_reply({'methods':['reserve-probe-60','hmm-fast'],'duration':3600},r,now=T0)['code'],'EXPERIMENT-FIELDS')
        self.assertIsNone(C.load_state(r),'a refusal writes nothing')
        self.start(r,{'method':'hmm-fast'},duration=3600)
        st=C.load_state(r);self.assertEqual(st['extra'],[]);self.assertIsNone(X.reports(st,T0+60))
        self.assertIsNone(C.read_reply(r,now=T0+60)['reports'])

    def test_multi_method_flash_bound(self):
        ids=['hmm-fast','consecutive','hmm-or-2']
        st=X.new_state('e'*32,{'method':ids[0],'methods':ids},dict(X.arms(CAT,{'method':ids[0]},BASE_SETTINGS),methods=ids),CAT,14*86400,3600,0,False,T0,BASE_SETTINGS)
        self.assertTrue(X.valid_state(st))
        for i in range(600):
            for rows in [st['buckets']]+[e['buckets'] for e in st['extra']]:
                b=X.bucket_for(st,T0+i*3600,rows)
                for k in ('o','s'):b[k]['dl']=[float(j) for j in range(X.LIST_CAP)]
                b['pd']=[[1.0,2.0]]*X.LIST_CAP
        X.compact(st)
        self.assertLessEqual(len(X.encode(st)),X.FLASH_MAX)
        for e in st['extra']:self.assertLessEqual(len(e['buckets']),X.MAX_BUCKETS)
        self.assertEqual(sorted(X.reports(st,T0+14*86400)),sorted(ids))

    def test_read_reply(self):
        r=self.router()
        data=C.read_reply(r,now=T0)
        self.assertEqual(len(data['catalogue']['methods']),len(CAT['methods']))
        self.assertTrue(all('hours' in m['needed'] for m in data['catalogue']['methods']))
        self.assertEqual(len(data['catalogue']['curve']),21);self.assertIsNone(data['experiment'])
        self.start(r,{'method':'hmm-fast'},duration=3600)
        data=C.read_reply(r,now=T0+60);self.assertEqual(data['experiment']['status'],'running');self.assertIn('buckets',data['report'])



R8_RUNNABLE=('primary-stable-30','return-hold-reserve','probe-spread-off','slider-zero','slider-reliable','server-pick-bayes',
             'cusum-trigger','rtt-watch')


class TwentyMethods(unittest.TestCase):
    """R8 (alpha12): every one of the 20 scientific methods is in the catalogue (a12-65: 19 + advisor-advice in 'removed'); 16 start on a fresh install (advisor-advice
    needs an owner on another advisor mode, turbo needs the owner's own typed consent), flow-reset and lua-fast-detect
    show an honest refusal: no product setting switches them."""
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)

    def router(self,**kw):return FakeRouter(tempfile.mkdtemp(dir=self.tmp.name),**kw)

    def test_twenty_methods_each_with_a_science_card(self):
        sys.path.insert(0,str(HERE.parents[1]/'scripts'))
        import experiments_lib as L
        _,data=L.load_catalogue()
        self.assertEqual(len(CAT['methods'])+len(CAT['removed']),20)
        for m in CAT['methods']:
            card=next((c for c in data['cards'] if m['id'] in c['experiments']),None)
            self.assertIsNotNone(card,m['id'])
            for key in ('name','science','what'):self.assertTrue(card[key]['ru'] and card[key]['en'],(m['id'],key))

    def test_availability(self):
        off={m['id']:X.availability(m,BASE_SETTINGS) for m in CAT['methods']}
        self.assertEqual(off['flow-reset']['code'],'EXPERIMENT-NOT-SWITCHABLE');self.assertEqual(off['lua-fast-detect']['code'],'EXPERIMENT-NOT-SWITCHABLE')
        self.assertEqual(off['turbo']['code'],'EXPERIMENT-TURBO-ACK-OWNER')
        self.assertEqual(sorted(k for k,v in off.items() if v),['flow-reset','lua-fast-detect','turbo'])
        for k,v in off.items():
            if v:self.assertEqual(len(v['why']),2);self.assertRegex(v['why'][0],'[А-Яа-я]')
        # the owner unlocked turbo himself (typed consent on the Settings page): the turbo experiment may run
        self.assertIsNone(X.availability(X.method(CAT,'turbo'),dict(BASE_SETTINGS,slider_turbo=True,slider_fast=True)))
        self.assertIn('никогда',X.method(CAT,'turbo')['requires']['why'][0])

    def test_refusals_write_nothing(self):
        for mid,code,settings in (('flow-reset','EXPERIMENT-NOT-SWITCHABLE',{}),('lua-fast-detect','EXPERIMENT-NOT-SWITCHABLE',{}),
                                  ('turbo','EXPERIMENT-TURBO-ACK-OWNER',{}),('cusum-trigger','EXPERIMENT-NO-DIFFERENCE',{'cusum_trigger':True}),
                                  ('advisor-advice','EXPERIMENT-METHOD-UNKNOWN',{}),
                                  ('slider-zero','EXPERIMENT-ADVISOR-AUTO',{'advisor_mode':'auto'}),
                                  ('primary-stable-30','EXPERIMENT-ADVISOR-AUTO',{'advisor_mode':'auto'})):
            r=self.router(settings=settings)
            res=C.start_reply({'method':mid,'duration':86400,'report':3600,'telegram':0},r,now=T0)
            self.assertEqual((res['started'],res['code']),(False,code),mid)
            self.assertFalse([c for c in r.calls if c[0] in ('save','stop','start','spawn')],mid)
            self.assertFalse(Path(C.state_path(r)).exists())

    def test_payloads_pass_the_product_validators(self):
        from setup_config import detector_payload,response_payload
        from recovery_settings import payload as recovery_payload
        seen=set()
        for mid in R8_RUNNABLE:
            settings=BASE_SETTINGS
            arm=X.arms(CAT,{'method':mid},settings)
            self.assertEqual(arm['design'],'crossover')
            for kind,args in C.payloads(arm['science'],settings)+C.payloads(arm['ours'],settings):
                seen.add(kind)
                if kind=='detector':detector_payload(args)
                elif kind=='recovery':recovery_payload(args)
                elif kind=='response':response_payload(args)
                elif kind=='advisor':self.assertEqual(set(args),{'mode','window'})
                else:self.assertEqual(kind,'slider')
        self.assertEqual(seen,{'detector','recovery','response','slider'})
        # a12-65: advisor-advice left the catalogue; the advisor save path itself stays (restore of the owner's mode)
        self.assertEqual(set(dict(C.payloads({'advisor_mode':'auto'},BASE_SETTINGS))['advisor']),{'mode','window'})
        jobs=dict(C.payloads({'recovery_primary_stable':30},BASE_SETTINGS))
        self.assertEqual((jobs['recovery']['primary_stable'],jobs['recovery']['return_policy']),(30,'healthy_primary'))
        self.assertTrue(X.arms(CAT,{'method':'primary-stable-30'},BASE_SETTINGS)['stop'])
        self.assertFalse(X.arms(CAT,{'method':'slider-reliable'},BASE_SETTINGS)['stop'])
        self.assertEqual(dict(C.payloads({'server_pick':True,'server_pick_model':'bayes'},BASE_SETTINGS))['response'],
                         {'metric':'icmp-1.1.1.1','compare':False,'fast_switch':True,'server_pick':True,'server_pick_model':'bayes'})

    def test_experiment_arms_inverse(self):
        """a12-65 (D1/D3): the owner already runs the method's values -> the method's 'inverse' values are the science arm
        (inverted=True); a method without an inverse still answers EXPERIMENT-NO-DIFFERENCE."""
        owner=dict(BASE_SETTINGS,recovery_return_policy='hold_reserve',rtt_watch=True)
        arm=X.arms(CAT,{'method':'return-hold-reserve'},owner)
        self.assertEqual((arm['science'],arm['inverted'],arm['ours']),({'recovery_return_policy':'healthy_primary'},True,{'recovery_return_policy':'hold_reserve'}))
        self.assertTrue(arm['stop'])
        arm=X.arms(CAT,{'method':'rtt-watch'},owner)
        self.assertEqual((arm['science'],arm['inverted'],arm['ours']),({'rtt_watch':False},True,{'rtt_watch':True}))
        arm=X.arms(CAT,{'method':'rtt-watch'},BASE_SETTINGS)
        self.assertEqual((arm['science'],arm['inverted']),({'rtt_watch':True},False))
        with self.assertRaises(ValueError) as e:X.arms(CAT,{'method':'cusum-trigger'},dict(BASE_SETTINGS,cusum_trigger=True))
        self.assertEqual(str(e.exception),'EXPERIMENT-NO-DIFFERENCE')
        with self.assertRaises(ValueError) as e:X.arms(CAT,{'method':'advisor-advice'},BASE_SETTINGS)
        self.assertEqual(str(e.exception),'EXPERIMENT-METHOD-UNKNOWN')
        removed={r['id']:r for r in CAT['removed']}
        self.assertIn('сравнивать не с чем',removed['advisor-advice']['why'][0])
        st=X.new_state('a'*32,{'method':'rtt-watch'},X.arms(CAT,{'method':'rtt-watch'},owner),CAT,86400,3600,0,False,T0,owner)
        self.assertTrue(st['inverted']);self.assertTrue(C.public_state(st)['inverted'])
        rep=X.report(st,T0+3600)   # Nano X1: the Telegram text names the inverse arm
        text=X.telegram_text(st,rep,T0+3600,CAT)
        self.assertIn('Обратная рука',text);self.assertIn('Inverse arm',text);self.assertIn('rtt_watch=False',text)

    def test_slider_compares_with_the_owner_exact_values(self):
        owner=dict(BASE_SETTINGS,hmm_theta=0.8,hmm_dur_b=4,return_pg=0.9)   # own detector values, no slider position
        arm=X.arms(CAT,{'method':'slider-zero'},owner)
        self.assertEqual(arm['science'],{'slider_t':0})
        self.assertEqual(set(arm['ours']),set(X.SLIDER_KEYS));self.assertIsNone(arm['ours']['slider_t']);self.assertEqual(arm['ours']['hmm_theta'],0.8)
        with self.assertRaises(ValueError) as e:X.arms(CAT,{'method':'slider-zero'},dict(owner,slider_t=0.0))
        self.assertEqual(str(e.exception),'EXPERIMENT-NO-DIFFERENCE')

    def test_slider_runner_restores_exactly(self):
        owner={'hmm_theta':0.8,'hmm_dur_b':4,'return_pg':0.9}
        r=self.router(settings=owner,auto=True)
        res=C.start_reply({'method':'slider-zero','duration':86400,'report':3600,'telegram':0},r,now=T0)
        self.assertTrue(res['started'],res)
        Runner.drive(self,r,86400+20)
        st=C.load_state(r)
        self.assertEqual(st['status'],'completed');self.assertIsNotNone(st['restored'])
        self.assertNotIn('slider_t',r.s);self.assertEqual((r.s['hmm_theta'],r.s['hmm_dur_b'],r.s['return_pg'],r.s['recovery_rescue_stable']),(0.8,4,0.9,10))
        self.assertNotIn(('stop',),r.calls)   # a slider write never needs Auto off (advisor rule)
        kinds={c[1] for c in r.calls if c[0]=='save'};self.assertEqual(kinds,{'slider'})

    def test_recovery_method_runner_and_stop(self):
        r=self.router(auto=True)
        res=C.start_reply({'method':'primary-stable-30','duration':86400,'report':3600,'telegram':0},r,now=T0)
        self.assertTrue(res['started'],res)
        Runner.drive(self,r,5*3600)
        out=C.stop_reply({},r,now=T0+5*3600,wait=lambda s:None)
        self.assertTrue(out['stopped'])
        if out.get('pending'):C.stop_finish(r,now=T0+5*3600+1,wait=lambda s:None)
        st=C.load_state(r)
        self.assertEqual(st['status'],'interrupted');self.assertEqual(r.s['recovery_primary_stable'],120);self.assertTrue(r.auto)
        self.assertEqual(r.calls.count(('stop',)),r.calls.count(('start',)))
        self.assertGreater(len(st['periods']),0)   # the partial data is kept

    def test_every_runnable_method_runs_and_restores(self):
        # a12-65: + the inverse arms of rtt-watch / return-hold-reserve (the owner already runs the method's value)
        for mid,settings in [(m,{}) for m in R8_RUNNABLE]+[('turbo',{'slider_turbo':True,'slider_fast':True}),('rtt-watch',{'rtt_watch':True}),
                                                           ('return-hold-reserve',{'recovery_return_policy':'hold_reserve'})]:
            r=self.router(settings=settings)
            res=C.start_reply({'method':mid,'duration':3600,'report':3600,'telegram':0},r,now=T0)
            self.assertTrue(res['started'],(mid,res))
            Runner.drive(self,r,3600+20)
            st=C.load_state(r)
            self.assertEqual(st['status'],'completed',mid);self.assertIsNotNone(st['restored'],mid)
            for k,v in st['ours'].items():self.assertEqual(r.s.get(X.OPTION_INVENTORY.get(k,k)),v,(mid,k))
            rep=X.report(st,T0+3600+30)
            self.assertEqual(rep['primary'],X.method(CAT,mid)['primary']);self.assertIn(rep['verdict'],('better','worse','same','inconclusive'))

    def test_return_hours_formula(self):
        base=dict(CAT['baseline_prior'])
        z2=(1.959963984540054+0.8416212335729143)**2
        n=2*z2*60.0**2/(0.25*142.0)**2;arm=n/(1.5/24)
        want=round(2*arm/(1-600/3600),1)
        self.assertAlmostEqual(X.hours_needed(CAT,X.method(CAT,'primary-stable-30'),base)['hours'],want,places=1)

    def test_read_reply_marks_availability(self):
        data=C.read_reply(self.router(),now=T0)
        rows={m['id']:m for m in data['catalogue']['methods']}
        self.assertEqual(len(rows),19)
        self.assertFalse(rows['flow-reset']['available']);self.assertEqual(rows['flow-reset']['unavailable']['code'],'EXPERIMENT-NOT-SWITCHABLE')
        self.assertFalse(rows['turbo']['available']);self.assertTrue(rows['slider-zero']['available'])
        self.assertNotIn('advisor-advice',rows);self.assertIsNone(rows['cusum-trigger']['note'])


class AdvisorExperimentWrites(unittest.TestCase):
    def test_restore_raw_and_codes(self):
        import advisor_control as AC
        from contextlib import nullcontext
        got=[]
        deps={'lock':nullcontext,'save':lambda payload:got.append(payload) or None,'log':lambda line:None}
        out=AC.restore_raw({'slider_t':None,'hmm_theta':0.8,'hmm_dur_b':4,'return_pg':None,'recovery_primary_stable':120,
                            'recovery_rescue_stable':10,'hmm_or_failures':None,'turbo_beats':None},deps)
        self.assertTrue(out['saved'])
        self.assertEqual(got[0]['delete'],['slider_t'])
        self.assertEqual(got[0]['main'],{'hmm_theta':'0.8','hmm_dur_b':'4','recovery_primary_stable':'120','recovery_rescue_stable':'10',
                                         'return_pg':'0','hmm_or_failures':'0','turbo_beats':'0'})
        self.assertEqual(AC.restore_raw({'hmm_theta':2},deps)['code'],'ADVISOR-RANGE')
        self.assertEqual(AC.restore_raw({'interval':10},deps)['code'],'ADVISOR-FIELDS')
        self.assertIsNone(AC.position_code(0,BASE_SETTINGS));self.assertIsNone(AC.position_code(1,BASE_SETTINGS))
        self.assertEqual(AC.position_code(-0.5,BASE_SETTINGS),'ADVISOR-FAST-OFF')
        self.assertEqual(AC.position_code(0,dict(BASE_SETTINGS,failure_model='consecutive')),'ADVISOR-MODEL-CONSECUTIVE')


if __name__=='__main__':
    unittest.main()
