"""HomenS.AI VPN · © 2026 Serhii Khomenko · https://homensai.com/
experiment.py: the on-router experiment engine (2.1.0-alpha11; R8 alpha12: all 20 scientific methods). Pure functions and small classes; no router writes.
experiment_control.py owns the RPCs, the runner process, the settings writes and Telegram.

Design (router/tests/EXPERIMENT-PAGE-NOTE.md):
  * Catalogue experiment_methods.json: every scientific method with its kind, design, pre-registered primary metric,
    secondary metrics and the smallest effect worth detecting; the science curve (one slider over all of them).
  * Designs. 'shadow' (detectors): the alternative detector runs on the SAME live probes as ours (channel_model.step,
    the product's own HMM code) without switching anything - zero risk, paired comparison. 'crossover' (timing and
    policy methods, which must act to be measured): randomised alternating periods A (the owner's settings) / B (the
    method), balanced in blocks of two (AB or BA, seeded), each period opens with a washout whose data is not counted;
    a boundary waits for a calm moment (traffic on the primary, nothing switching) and is recorded where it happened.
  * Reference outages (pre-registered labelling): a run of failed observations of one channel lasting >= REF_OUTAGE s
    (the 20 s a switch costs, channel_model.COST) is an outage; shorter runs are transients. A detector that fires in a
    transient raises a false alarm; fire time - outage start is the detection delay; an outage without a fire is missed.
  * Statistics: Wilson / Newcombe for shares, log rate ratio for Poisson counts (shadow), cluster (period) bootstrap
    for crossover metrics and paired bootstrap for detection delays (seeded, deterministic), Holm for the secondary
    metrics. Fixed horizon: interim numbers are provisional, the verdict is given at the end. Verdict rule (owner):
    better if the whole interval of the advantage is above 0, worse if below 0, same if it lies within +-effect/2,
    otherwise inconclusive. Every advantage is normalised so that higher = better for the scientific arm.
  * Storage: raw events in a RAM ring (runtime), compact bucket/period aggregates on flash at most once per
    FLASH_EVERY s, at period switches and at the end, bounded to FLASH_MAX bytes (flash wear).
"""
import hashlib
import json
import math
import random
from pathlib import Path
from statistics import NormalDist

HERE=Path(__file__).resolve().parent
CATALOGUE='experiment_methods.json'
STATE_NAME='experiment.json'          # flash (persist): config, schedule, compact aggregates
LIVE_NAME='experiment-live.json'      # RAM (runtime): the runner's newest aggregates, raw ring and report
LOCK_NAME='experiment.lock'           # RAM: one runner
STATE_LOCK='experiment-state.lock'    # RAM: state transitions (runner, start, stop)
TICK=10.0
FLASH_EVERY=3600.0
FLASH_MAX=96*1024
MAX_BUCKETS=336
MAX_PERIODS=336
LIST_CAP=40                           # delays kept per bucket / period (bootstrap material)
MULTI_MAX=3                           # a12-71 (owner after-install rule): detector methods of ONE shadow experiment
RAW_MAX=400
WASHOUT=600.0
REF_OUTAGE=20.0
UNNECESSARY_S=60.0
CALM_WAIT_MAX=1800.0
FRESH_S=60.0                          # status.json older than this: no observation (a gap)
DURATIONS=(3600,)+tuple(86400*d for d in range(1,15))
REPORTS=(3600,6*3600,86400)
TELEGRAM=(0,3600,6*3600,86400)
BOOT=400
ACTIVE=('running','paused','stopping')   # stopping: the owner's settings are being put back (a detached step)
ENDED=('completed','interrupted','failed')
ARM_NAMES={'o':('наши настройки','our settings'),'s':('научный метод','scientific method')}
OPTION_INVENTORY={'flap_model':'recovery_flap_model'}


def load_catalogue(path=None):
    return json.loads(Path(path or HERE/CATALOGUE).read_text(encoding='utf-8'))


def method(cat,identifier):
    return next((m for m in cat['methods'] if m['id']==identifier),None)


def finite(x):
    return type(x) in (int,float) and not isinstance(x,bool) and math.isfinite(x)


# ---------------------------------------------------------------- power calculation
def zq(p):
    return NormalDist().inv_cdf(p)


def baseline(cat,journal=None):
    """Planning rates: the router's own journal (>= 3 days) or the catalogue priors (marked 'prior')."""
    base=dict(cat['baseline_prior'])
    if isinstance(journal,dict) and type(journal.get('days')) is int and journal['days']>=3:
        days=journal['days'];pair=journal.get('pair') or {}
        outages=sum(t.get('outages',0) for t in (journal.get('tunnels') or {}).values() if isinstance(t,dict))
        if outages>0:base['outages_per_day']=outages/days
        if pair.get('switches'):base['departures_per_day']=pair['switches']/days
        if pair.get('unnecessary'):base['unnecessary_per_day']=pair['unnecessary']/days
        base['source']='router';base['days']=days
    return base


def _metric_rate(cat,metric,base):
    if metric=='false_rate':return base['transients_per_day']/24.0
    if metric=='departures':return base['departures_per_day']/24.0
    if metric=='unnecessary':return base['unnecessary_per_day']/24.0
    if metric=='probe_load':return base['probes_per_hour']
    return None


def hours_needed(cat,m,base,alpha=None,power=None,period=3600.0):
    """Experiment hours needed to detect the method's pre-registered effect on its primary metric with a two-sided
    test at alpha and the given power. Formulas (normal approximations):
      Poisson rates lambda0 -> lambda1 = lambda0 (1 - effect): T per arm = (z_a/2 + z_b)^2 (l0 + l1) / (l0 - l1)^2
        (probe load: per-period counts with coefficient of variation cv: T = 2 (z) ^2 cv^2 / effect^2 periods);
      mean delay (sd s, mean mu): outages per arm n = 2 (z)^2 s^2 / (effect mu)^2, paired (shadow) n (1 - rho);
      missed share p0 -> p1: n = (z_a sqrt(2 pbar qbar) + z_b sqrt(p0 q0 + p1 q1))^2 / (p0 - p1)^2 outages.
    Shadow: both arms see the same hours. Crossover: two arms alternate and each period loses its washout."""
    alpha=cat.get('alpha',0.05) if alpha is None else alpha
    power=cat.get('power',0.8) if power is None else power
    za=zq(1-alpha/2);zb=zq(power);z2=(za+zb)**2
    effect=float(m['effect']);metric=m['primary'];shadow=m['design']=='shadow'
    outage_h=base['outages_per_day']/24.0
    if metric=='probe_load':
        periods=2*z2*base['probes_cv']**2/effect**2
        arm=periods*period/3600.0
    elif metric in ('false_rate','departures','unnecessary'):
        l0=_metric_rate(cat,metric,base);l1=l0*(1-effect)
        arm=z2*(l0+l1)/(l0-l1)**2
    elif metric=='delay':
        sd=base['delay_sd_s'];mu=base['delay_mean_s']
        n=2*z2*sd**2/(effect*mu)**2
        if shadow:n*=1-base['pair_correlation']
        arm=n/outage_h
    elif metric=='return_s':  # one return per departure: n returns per arm at the departure rate
        sd=base['return_sd_s'];mu=base['return_mean_s']
        n=2*z2*sd**2/(effect*mu)**2
        arm=n/(base['departures_per_day']/24.0)
    elif metric=='missed':
        p0=0.1;p1=p0*(1-effect);pb=(p0+p1)/2
        n=(za*math.sqrt(2*pb*(1-pb))+zb*math.sqrt(p0*(1-p0)+p1*(1-p1)))**2/(p0-p1)**2
        arm=n/outage_h
    else:  # reserve_share: departures drive it
        l0=base['departures_per_day']/24.0;l1=l0*(1-effect)
        arm=z2*(l0+l1)/(l0-l1)**2
    if shadow:total=arm
    else:
        wash=min(washout_for(m),period/3)
        total=2*arm/(1-wash/period)
    return {'hours':max(1.0,round(total,1)),'metric':metric,'effect':effect,'alpha':alpha,'power':power,
            'design':m['design'],'baseline':base.get('source','prior')}


def washout_for(m):
    return 1800.0 if m.get('settings') and 'flap_model' in m['settings'] else WASHOUT


# ---------------------------------------------------------------- the science curve
def curve_values(cat,t):
    """t in [0, 1] -> ({option: value} of the components switched on, [method ids]). See catalogue 'curve'."""
    comps=cat['curve']['components'];n=len(comps);values={};methods=[]
    if not finite(t) or not 0<=t<=1:raise ValueError('EXPERIMENT-CURVE-RANGE')
    for i,c in enumerate(comps):
        u=min(1.0,max(0.0,(t-i/n)*n))
        if u<0.5-1e-9:continue
        if c['type']=='numeric':
            raw=c['from']+(c['to']-c['from'])*(u-0.5)/0.5
            v=int(round(raw/c['step'])*c['step'])
            values[c['option']]=v
        else:values[c['option']]=c['value']
        methods.append(c['method'])
    return values,methods


def curve_table(cat):
    steps=cat['curve']['steps']
    rows=[]
    for i in range(steps):
        t=round(i/(steps-1),4);values,methods=curve_values(cat,t)
        rows.append({'t':t,'values':values,'methods':methods})
    return rows


# ---------------------------------------------------------------- arms
def effective(settings,option):
    return settings.get(OPTION_INVENTORY.get(option,option))


# Which validated save path writes an option (R8, alpha12): 'detector' setup_config.save(..,'detector'), 'recovery'
# setup_config.save(..,'recovery') (the whole recovery block, Auto off), 'response' setup_config.save(..,'response'),
# 'advisor' advisor_control.settings_reply (mode + the owner's window), 'slider' advisor_control: a slider position
# {'slider_t': t} through advisor_control.apply (the advisor's own safety rules), or the owner's exact raw values of the
# slider options back (SLIDER_KEYS, advisor_control.restore_raw). Lua twin: lua/experiment_plan.lua (shared cases).
SLIDER_KEYS=('slider_t','hmm_theta','hmm_dur_b','return_pg','recovery_primary_stable','recovery_rescue_stable','hmm_or_failures','turbo_beats')
GROUP={'failure_model':'recovery','flap_model':'recovery','recovery_primary_stable':'recovery','recovery_return_policy':'recovery',
       'server_pick':'response','server_pick_model':'response','advisor_mode':'advisor'}


def save_kind(option):
    return GROUP.get(option,'detector')


STOP_OPTIONS=('retry_backoff','parallel_recheck','auto_event_wake','flap_model','failure_model','recovery_primary_stable','recovery_return_policy')


def groups(values):
    """{option: value} -> [(group, {option: value})] in a fixed order. A dict with 'slider_t' is one 'slider' write (the
    position, or the owner's raw slider values back): the slider owns recovery_primary_stable / rescue_stable there."""
    if 'slider_t' in values:return [('slider',dict(values))]
    out=[]
    for g in ('detector','recovery','response','advisor'):
        part={k:v for k,v in values.items() if save_kind(k)==g}
        if part:out.append((g,part))
    return out


def needs_stop(values):
    """Auto must be off while these options change (configuration_guard): never for a slider write (advisor rule)."""
    return 'slider_t' not in values and any(k in STOP_OPTIONS for k in values)


def availability(m,settings):
    """None when the method can run on this router now, else {'code', 'why': [ru, en]}: 'unavailable' in the catalogue
    (no product setting switches it), or 'requires' an owner setting the program never sets (turbo: the owner types the
    acknowledgement himself on the Settings page)."""
    if m.get('unavailable'):return {'code':m['unavailable']['code'],'why':m['unavailable']['why']}
    req=m.get('requires')
    if req and settings.get(req['setting'])!=req['value']:return {'code':req['code'],'why':req['why']}
    return None


def arms(cat,spec,settings):
    """spec {'method': id} or {'curve': t} -> the experiment's arms, or raises ValueError(code).
    ours = the owner's effective values of the touched options; science = the method's values. When the owner already
    runs the method's values a live design has nothing to compare: EXPERIMENT-NO-DIFFERENCE, unless the method names an
    'inverse' (a12-65, D1/D3: the owner accepted the method, e.g. rtt_watch on or the factory hold_reserve): then science =
    the inverse values and inverted=True (the verdict then speaks of the inverse values; the page reads it the other way)."""
    if 'method' in spec:
        m=method(cat,spec['method'])
        if m is None:raise ValueError('EXPERIMENT-METHOD-UNKNOWN')
        off=availability(m,settings)
        if off:raise ValueError(off['code'])
        values=dict(m['settings'] or {});ids=[m['id']];design=m['design'];primary=m['primary'];inverse=m.get('inverse')
        secondary=list(m.get('secondary') or []);effect=m['effect'];detector=m.get('detector')
    else:
        values,ids=curve_values(cat,spec['curve']);inverse=None
        if not values:raise ValueError('EXPERIMENT-CURVE-ZERO')
        design='crossover';primary='departures';secondary=['unnecessary','reserve_share','probe_load','return_s']
        effect=min(method(cat,i)['effect'] for i in ids)
        detector={'type':'hmm','model':values['failure_model']} if 'failure_model' in values else None
    # a slider position is compared with the owner's exact slider values (attached position or own detector values)
    ours={k:settings.get(k) for k in SLIDER_KEYS} if 'slider_t' in values else {k:effective(settings,k) for k in values}
    inverted=False
    if design!='shadow' and all(effective(settings,k)==v for k,v in values.items()):
        if not inverse or all(effective(settings,k)==v for k,v in inverse.items()):raise ValueError('EXPERIMENT-NO-DIFFERENCE')
        values=dict(inverse);inverted=True
    stop=needs_stop(values)
    return {'methods':ids,'design':design,'primary':primary,'secondary':secondary,'effect':effect,
            'ours':ours,'science':values,'inverted':inverted,'detector':detector,'stop':stop,
            'washout':max([washout_for(method(cat,i)) for i in ids]+[0.0]) if design!='shadow' else 0.0}


def conflicts(cat,science,settings):
    """The first catalogue rule that refuses the science values on these settings: 'when' (exact values) or 'when_keys'
    (any of these options is written), and the owner setting 'and_setting' is on (or equals 'and_value')."""
    for rule in cat.get('conflicts',[]):
        if 'when_keys' in rule:hit=any(k in science for k in rule['when_keys'])
        else:hit=all(science.get(k)==v for k,v in rule['when'].items())
        if not hit:continue
        value=settings.get(rule['and_setting'])
        if 'and_value' in rule:
            if value==rule['and_value']:return rule['code']
        elif value not in (None,False,0,'0',''):return rule['code']
    return None


# ---------------------------------------------------------------- schedule
def seed_of(identifier):
    return int(hashlib.sha256(identifier.encode()).hexdigest()[:12],16)


def plan(identifier,duration,design,washout):
    """-> {'period': s, 'washout': s, 'order': 'ABBA...'}; shadow: one period 'S'."""
    if design=='shadow':return {'period':float(duration),'washout':0.0,'order':'S'}
    period=3600.0 if duration>=2*3600 else duration/2.0
    if duration>=4*86400:period=7200.0
    n=max(2,int(duration//period)//2*2)
    rng=random.Random(seed_of(identifier));order=''
    for _ in range(n//2):order+=rng.choice(('AB','BA'))
    return {'period':period,'washout':min(washout,period/3.0),'order':order}


def scheduled_index(state,now):
    p=state['plan']
    if p['order']=='S':return 0
    return min(int((now-state['started'])//p['period']),len(p['order'])-1)


def scheduled_arm(state,now):
    """The planned arm at now: 'o', 's', 'S' (shadow) or None after the end."""
    p=state['plan'];start=state['started']
    if now>=state['ends']:return None
    if p['order']=='S':return 'S'
    i=int((now-start)//p['period'])
    i=min(i,len(p['order'])-1)
    return 'o' if p['order'][i]=='A' else 's'


# ---------------------------------------------------------------- detectors on the live probes (shadow)
class Detector:
    """One streaming detector: 'hmm' (channel_model.step / persist with the given constants, optional 'or k failed
    samples in a row') or 'consecutive' (k failed samples in a row). feed() returns the fire time (when the result
    became known) on the transition to 'failed', else None; it re-arms when the channel is no longer failed."""
    def __init__(self,spec):
        import channel_model as CM
        self.CM=CM;self.spec=spec;self.pi=[1.0,0.0,0.0,0.0,0.0,0.0];self.seen=None;self.previous=None
        self.streak=0;self.failed=False

    def feed(self,sample):
        CM=self.CM;t=sample['time'];obs=CM.observation(sample)
        if obs is None:self.previous=t;return None
        dense=sample.get('dense')
        if type(dense) is not bool:dense=self.previous is not None and t-self.previous<=CM.DENSE_GAP
        known=t+CM.delay(sample.get('code'),dense)
        self.streak=self.streak+1 if obs else 0
        if self.spec['type']=='consecutive':
            now_failed=self.streak>=self.spec['k']
        else:
            p=self.spec['p']
            dt=CM.FIRST_DT if self.seen is None else min(max(known-self.seen,0.0),CM.DT_MAX)
            self.pi=CM.step(self.pi,dt,obs,dense,p)
            now_failed=CM.persist(self.pi,p)>=p['theta'] or bool(self.spec.get('or_k') and self.streak>=self.spec['or_k'])
        self.seen=known;self.previous=t
        fired=now_failed and not self.failed
        self.failed=now_failed
        return known if fired else None


def detector_spec(settings,override=None):
    """The detector Auto decides with (settings), or the override of a method ({'type','model','or_k'})."""
    import channel_model as CM
    from recovery_settings import normalized
    k=normalized(settings)['failures']
    if override is None:
        model=CM.name(settings)
        if model=='consecutive':return {'type':'consecutive','k':k}
        try:or_k=CM.or_failures(settings)
        except Exception:or_k=None
        return {'type':'hmm','p':CM.resolve(settings),'or_k':or_k or None}
    if override['type']=='consecutive':return {'type':'consecutive','k':k}
    if 'model' in override:
        healthy=CM.numeric(settings,'return_pg')
        pr=CM.PRESETS[override['model']]
        return {'type':'hmm','p':CM.custom(pr['theta'],pr['dur_b'],override['model'],healthy),'or_k':override.get('or_k')}
    base=detector_spec(settings)
    if base['type']!='hmm':base={'type':'hmm','p':CM.params('hmm'),'or_k':None}
    return dict(base,or_k=override.get('or_k'))


def new_counters():
    return {'ref':0,'det':0,'miss':0,'fa':0,'dl':[]}


class Shadow:
    """Both detectors on every channel's samples + the reference-outage labelling."""
    def __init__(self,spec_o,spec_s):
        self.specs={'o':spec_o,'s':spec_s};self.ch={}

    def channel(self,identifier):
        if identifier not in self.ch:
            self.ch[identifier]={'d':{a:Detector(s) for a,s in self.specs.items()},'ep':None,'last':None}
        return self.ch[identifier]

    def feed(self,sample,out):
        """sample (one channel, ascending time) -> updates out = {'o': counters, 's': counters, 'pd': pairs}."""
        import channel_model as CM
        c=self.channel(sample['id']);t=sample['time']
        if c['last'] is not None and t<=c['last']:return
        c['last']=t;obs=CM.observation(sample)
        fires={a:d.feed(sample) for a,d in c['d'].items()}
        if obs is None:return
        if obs:
            if c['ep'] is None:c['ep']={'start':t,'fires':{}}
            for a,f in fires.items():
                if f is not None and a not in c['ep']['fires']:c['ep']['fires'][a]=f
        elif c['ep'] is not None:
            self.close(c,t,out)

    def close(self,c,t,out):
        ep=c['ep'];c['ep']=None
        outage=t-ep['start']>=REF_OUTAGE
        delays={}
        for a in ('o','s'):
            k=out[a];f=ep['fires'].get(a)
            if outage:
                k['ref']+=1
                if f is not None:
                    k['det']+=1;delays[a]=max(0.0,f-ep['start'])
                    if len(k['dl'])<LIST_CAP:k['dl'].append(round(delays[a],1))
                else:k['miss']+=1
            elif f is not None:k['fa']+=1
        if len(delays)==2 and len(out['pd'])<LIST_CAP:out['pd'].append([round(delays['o'],1),round(delays['s'],1)])

    def finish(self,now,out):
        for c in self.ch.values():
            if c['ep'] is not None and now-c['ep']['start']>=REF_OUTAGE:self.close(c,now,out)


# ---------------------------------------------------------------- live metrics (crossover periods)
def new_period(i,arm,start,k=None,wash=0.0):
    return {'i':i,'k':k,'w':wash,'arm':arm,'s':round(start,1),'e':round(start,1),'exp':0.0,'dep':0,'uns':0,'res':0.0,'probes':0,
            'rn':0,'rs':0.0,'dl':[],'note':None}


class Live:
    """Route transitions, departures, unnecessary departures (the primary answered healthy within UNNECESSARY_S after
    leaving it), time on the reserve, returns, detection delay of a departure (first failed observation of the primary
    to the departure) and the probe count, attributed to the current period unless it is in its washout."""
    def __init__(self):
        self.route=None;self.dep_at=None;self.pending=[];self.bad_since=None

    def tick(self,route,primary,samples,now,dt,period,counting):
        import channel_model as CM
        if counting:
            period['exp']+=dt
            if route=='target':period['res']+=dt
            period['probes']+=len(samples)
        for s in samples:
            if s.get('id')!=primary:continue
            obs=CM.observation(s)
            if obs is None:continue
            if obs:
                if self.bad_since is None:self.bad_since=s['time']
            else:
                self.bad_since=None
                for d in list(self.pending):
                    if d<s['time']<=d+UNNECESSARY_S:
                        if counting:period['uns']+=1
                        self.pending.remove(d)
        self.pending=[d for d in self.pending if now<=d+UNNECESSARY_S+3*TICK]
        if self.route=='source' and route=='target':
            self.dep_at=now;self.pending.append(now)
            if counting:
                period['dep']+=1
                if self.bad_since is not None and now-self.bad_since<=600 and len(period['dl'])<LIST_CAP:
                    period['dl'].append(round(now-self.bad_since,1))
        if self.route=='target' and route=='source' and self.dep_at is not None:
            if counting:period['rn']+=1;period['rs']+=now-self.dep_at
            self.dep_at=None
        if route in ('source','target'):self.route=route
        period['e']=round(now,1)


# ---------------------------------------------------------------- statistics
def wilson(k,n,z=1.959964):
    if n<=0:return (None,None)
    p=k/n;den=1+z*z/n;centre=(p+z*z/(2*n))/den;half=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/den
    return (max(0.0,centre-half),min(1.0,centre+half))


def newcombe(k1,n1,k2,n2,z=1.959964):
    """CI of p1 - p2 (Newcombe hybrid score, method 10)."""
    if n1<=0 or n2<=0:return (None,None)
    p1=k1/n1;p2=k2/n2;l1,u1=wilson(k1,n1,z);l2,u2=wilson(k2,n2,z)
    d=p1-p2
    return (d-math.sqrt((p1-l1)**2+(u2-p2)**2),d+math.sqrt((u1-p1)**2+(p2-l2)**2))


def p_from_z(zv):
    return 2*(1-NormalDist().cdf(abs(zv)))


def rate_advantage(x_o,t_o,x_s,t_s,z=1.959964):
    """Lower is better: advantage = (1 - rate_s / rate_o) * 100 with the log rate-ratio interval (0.5 added)."""
    if t_o<=0 or t_s<=0:return None
    a=x_o+0.5;b=x_s+0.5
    lr=math.log((b/t_s)/(a/t_o));se=math.sqrt(1/a+1/b)
    return {'adv':(1-math.exp(lr))*100,'lo':(1-math.exp(lr+z*se))*100,'hi':(1-math.exp(lr-z*se))*100,'p':p_from_z(lr/se)}


def _pct(lo,hi,values):
    values=sorted(values);n=len(values)
    return values[max(0,int(math.floor(lo*(n-1))))],values[min(n-1,int(math.ceil(hi*(n-1))))]


def bootstrap(stat,groups,seed,b=BOOT,alpha=0.05):
    """Percentile bootstrap of stat(*resampled groups); groups resampled independently (clusters / pairs)."""
    rng=random.Random(seed);est=stat(*groups);sims=[]
    if est is None or any(len(g)<2 for g in groups):return None
    for _ in range(b):
        res=stat(*[[g[rng.randrange(len(g))] for _ in g] for g in groups])
        if res is not None and math.isfinite(res):sims.append(res)
    if len(sims)<b//2:return None
    lo,hi=_pct(alpha/2,1-alpha/2,sims)
    below=sum(1 for v in sims if v<=0)/len(sims);above=sum(1 for v in sims if v>=0)/len(sims)
    return {'adv':est,'lo':lo,'hi':hi,'p':min(1.0,2*min(below,above)+1.0/len(sims))}


def _mean(x):
    return sum(x)/len(x) if x else None


def delay_paired(pairs,seed):
    def stat(p):
        mo=_mean([a for a,_ in p]);ms=_mean([b for _,b in p])
        return None if not mo else (mo-ms)/mo*100
    return bootstrap(stat,[pairs],seed)


def mean_unpaired(o,s,seed):
    def stat(a,b):
        mo=_mean(a);ms=_mean(b)
        return None if not mo else (mo-ms)/mo*100
    return bootstrap(stat,[o,s],seed)


def ratio_clusters(key,expo,o,s,seed,scale=1.0):
    """Crossover rate / share: sum(key)/sum(exposure) per arm over periods (cluster bootstrap); lower is better."""
    def rate(rows):
        t=sum(r[expo] for r in rows)
        return None if t<=0 else sum(r[key] for r in rows)/t*scale
    def stat(a,b):
        ra=rate(a);rb=rate(b)
        if ra is None or rb is None:return None
        if ra==0:return 0.0 if rb==0 else -100.0
        return (1-rb/ra)*100
    return bootstrap(stat,[o,s],seed)


def holm(pvalues):
    """{name: p} -> {name: Holm-adjusted p}."""
    items=sorted((p,k) for k,p in pvalues.items() if p is not None);m=len(items);out={};run=0.0
    for i,(p,k) in enumerate(items):
        run=max(run,min(1.0,(m-i)*p));out[k]=run
    return out


def verdict(result,effect):
    if not result or result.get('lo') is None:return 'inconclusive'
    margin=effect*50.0
    if result['lo']>0:return 'better'
    if result['hi']<0:return 'worse'
    if result['lo']>-margin and result['hi']<margin:return 'same'
    return 'inconclusive'


def recommend(result):
    """Owner rule: experimental only when the whole interval is above 0, standard when below 0, else wait."""
    if not result or result.get('lo') is None:return 'wait'
    if result['lo']>0:return 'experimental'
    if result['hi']<0:return 'standard'
    return 'wait'


# ---------------------------------------------------------------- metrics from aggregates
def _sum_shadow(buckets):
    tot={'exp':0.0,'o':new_counters(),'s':new_counters(),'pd':[]}
    for b in buckets:
        tot['exp']+=b['exp']
        for a in ('o','s'):
            for k in ('ref','det','miss','fa'):tot[a][k]+=b[a][k]
            tot[a]['dl']+=b[a]['dl']
        tot['pd']+=b['pd']
    return tot


def shadow_metric(name,tot,seed):
    o=tot['o'];s=tot['s'];days=tot['exp']/86400.0
    if name=='false_rate':
        r=rate_advantage(o['fa'],days,s['fa'],days)
        raw=(o['fa']/days if days>0 else None,s['fa']/days if days>0 else None)
    elif name=='missed':
        lo,hi=newcombe(o['miss'],o['ref'],s['miss'],s['ref'])
        r=None if lo is None else {'adv':(o['miss']/o['ref']-s['miss']/s['ref'])*100,'lo':lo*100,'hi':hi*100,'p':None}
        raw=(o['miss']/o['ref']*100 if o['ref'] else None,s['miss']/s['ref']*100 if s['ref'] else None)
    elif name=='delay':
        r=delay_paired(tot['pd'],seed) if len(tot['pd'])>=2 else None
        raw=(_mean(o['dl']),_mean(s['dl']))
    else:return None
    return dict(r or {'adv':None,'lo':None,'hi':None,'p':None},ours=raw[0],science=raw[1])


LIVE_KEYS={'departures':('dep','exp',86400.0),'unnecessary':('uns','exp',86400.0),'reserve_share':('res','exp',100.0),
           'probe_load':('probes','exp',3600.0)}


def live_metric(name,periods,seed):
    o=[p for p in periods if p['arm']=='o' and p['exp']>0];s=[p for p in periods if p['arm']=='s' and p['exp']>0]
    def rate(rows,key,expo,scale):
        t=sum(r[expo] for r in rows)
        return None if t<=0 else sum(r[key] for r in rows)/t*scale
    if name in LIVE_KEYS:
        key,expo,scale=LIVE_KEYS[name]
        r=ratio_clusters(key,expo,o,s,seed,scale)
        raw=(rate(o,key,expo,scale),rate(s,key,expo,scale))
    elif name=='return_s':
        ro=[r['rs']/r['rn'] for r in o if r['rn']];rs=[r['rs']/r['rn'] for r in s if r['rn']]
        r=mean_unpaired(ro,rs,seed);raw=(_mean(ro),_mean(rs))
    elif name=='delay':
        do=[d for r in o for d in r['dl']];ds=[d for r in s for d in r['dl']]
        r=mean_unpaired(do,ds,seed);raw=(_mean(do),_mean(ds))
    else:return None
    return dict(r or {'adv':None,'lo':None,'hi':None,'p':None},ours=raw[0],science=raw[1])


def metric(name,state,buckets=None,periods=None,seed=None):
    seed=seed if seed is not None else seed_of(state['id'])
    if name in ('false_rate','missed') or (name=='delay' and state['design']=='shadow'):
        return shadow_metric(name,_sum_shadow(state['buckets'] if buckets is None else buckets),seed)
    return live_metric(name,state['periods'] if periods is None else periods,seed)


def report(state,now):
    """The page's and Telegram's numbers: per metric ours / science / advantage [lo, hi] / p (Holm for secondary),
    per reporting bucket the same for the chart (up = better), the verdict and the recommendation."""
    names=[state['primary']]+[m for m in state['secondary'] if m!=state['primary']]
    if state['design']=='shadow':names=[n for n in names if n in ('delay','false_rate','missed')]
    elif not state.get('shadow'):names=[n for n in names if n not in ('false_rate','missed')]
    out={}
    for n in names:
        out[n]=metric(n,state)
    adj=holm({n:out[n]['p'] for n in names[1:] if out[n] and out[n].get('p') is not None})
    for n in names[1:]:
        if out[n] is not None:out[n]['p_holm']=adj.get(n)
    step=state['report'];start=state['started'];buckets=[]
    end=min(now,state['ends']);count=max(1,int(math.ceil((end-start)/step)))
    for i in range(min(count,MAX_BUCKETS)):
        a=start+i*step;b=a+step
        bs=[x for x in state['buckets'] if a<=x['t']<b];ps=[x for x in state['periods'] if a<=x['s']<b]
        row={'t':a,'m':{}}
        for n in names:
            r=metric(n,state,bs,ps,seed_of(state['id'])+i)
            if r is not None:row['m'][n]=[r['adv'],r['lo'],r['hi'],r['ours'],r['science']]
        buckets.append(row)
    primary=out.get(state['primary'])
    final=state['status'] in ENDED
    return {'metrics':out,'order':names,'buckets':buckets,'primary':state['primary'],'provisional':not final,
            'verdict':verdict(primary,state['effect']),'recommend':recommend(primary),'generated':now}


# ---------------------------------------------------------------- the state record
def new_state(identifier,spec,arm,cat,duration,report_s,telegram_s,auto_was_on,now,settings,shadow_specs=None):
    p=plan(identifier,duration,arm['design'],arm['washout'])
    extra=new_extra(cat,spec['methods'][1:]) if arm['design']=='shadow' and isinstance(spec.get('methods'),list) else []
    return {'extra':extra,'v':1,'id':identifier,'spec':spec,'methods':arm['methods'],'design':arm['design'],'primary':arm['primary'],
            'secondary':arm['secondary'],'effect':arm['effect'],'ours':arm['ours'],'science':arm['science'],
            'inverted':bool(arm.get('inverted')),'stop_needed':arm['stop'],'auto_was_on':bool(auto_was_on),'detector':arm['detector'],
            'shadow':arm['design']=='shadow' or arm['detector'] is not None,
            'started':now,'ends':now+duration,'duration':duration,'report':report_s,'telegram':telegram_s,'plan':p,
            'status':'running','arm':'S' if p['order']=='S' else None,'buckets':[],'periods':[],'gaps':[],'notes':[],
            'telegram_last':None,'telegram_code':None,'restored':None,'ended':None,'end_code':None,'saved':now}


def bucket_for(state,now,buckets=None):
    """The reporting bucket of now in state['buckets'] (or in the given list: an extra method of a multi-method shadow)."""
    rows=state['buckets'] if buckets is None else buckets
    step=state['report'];t=state['started']+int((now-state['started'])//step)*step
    if rows and rows[-1]['t']==t:return rows[-1]
    b={'t':t,'exp':0.0,'o':new_counters(),'s':new_counters(),'pd':[]}
    rows.append(b)
    return b


# ---------------------------------------------------------------- a12-71: several detectors in ONE shadow experiment
def new_extra(cat,ids):
    """The extra methods (all after the first) of a multi-method shadow -> [{'method','detector','primary','secondary',
    'effect','buckets'}]; each one gets its own buckets (ours vs that method on the same probes), bounded like the main ones."""
    out=[]
    for i in ids:
        m=method(cat,i)
        out.append({'method':i,'detector':m.get('detector') or {'type':'hmm'},'primary':m['primary'],
                    'secondary':list(m.get('secondary') or []),'effect':m['effect'],'buckets':[]})
    return out


def extra_view(state,e):
    """An extra method seen as a single-method shadow state (report() and metric() read it unchanged)."""
    return dict(state,buckets=e['buckets'],methods=[e['method']],primary=e['primary'],secondary=e['secondary'],effect=e['effect'],
                detector=e['detector'],spec={'method':e['method']},extra=[])


def reports(state,now):
    """Multi-method shadow: {method id: report} for every method (the first one is report(state)); None otherwise."""
    extra=state.get('extra') or []
    if not extra:return None
    out={state['methods'][0]:report(state,now)}
    for e in extra:out[e['method']]=report(extra_view(state,e),now)
    return out


def compact(state):
    """Bound the flash record: merge the oldest buckets/periods pairwise until within MAX_* and FLASH_MAX."""
    def merge_b(a,b):
        m={'t':a['t'],'exp':a['exp']+b['exp'],'pd':(a['pd']+b['pd'])[:LIST_CAP]}
        for k in ('o','s'):
            m[k]={x:a[k][x]+b[k][x] for x in ('ref','det','miss','fa')};m[k]['dl']=(a[k]['dl']+b[k]['dl'])[:LIST_CAP]
        return m
    lists=[state['buckets']]+[e['buckets'] for e in state.get('extra') or []]   # a12-71: the extra methods are bounded too
    for rows in lists:
        while len(rows)>MAX_BUCKETS:rows[0:2]=[merge_b(rows[0],rows[1])]
    while len(state['periods'])>MAX_PERIODS:
        state['periods'].pop(0);state['notes']=(state['notes']+['EXPERIMENT-PERIODS-TRIMMED'])[-8:]
    while len(encode(state))>FLASH_MAX and (any(len(rows)>1 for rows in lists) or state['periods']):
        for rows in lists:
            for b in rows:
                for k in ('o','s'):b[k]['dl']=b[k]['dl'][:len(b[k]['dl'])//2]
                b['pd']=b['pd'][:len(b['pd'])//2]
        for p in state['periods']:p['dl']=p['dl'][:len(p['dl'])//2]
        if len(encode(state))>FLASH_MAX and any(len(rows)>1 for rows in lists):
            for rows in lists:
                if len(rows)>1:rows[0:2]=[merge_b(rows[0],rows[1])]
        elif len(encode(state))>FLASH_MAX and state['periods']:state['periods'].pop(0)
    return state


def encode(state):
    return json.dumps(state,ensure_ascii=True,separators=(',',':'),allow_nan=False).encode()


def valid_state(state):
    return (isinstance(state,dict) and state.get('v')==1 and isinstance(state.get('id'),str)
            and isinstance(state.get('buckets'),list) and isinstance(state.get('periods'),list)
            and (state.get('extra') is None or (isinstance(state['extra'],list) and len(state['extra'])<MULTI_MAX
                 and all(isinstance(e,dict) and isinstance(e.get('buckets'),list) and isinstance(e.get('method'),str) for e in state['extra'])))
            and finite(state.get('started')) and finite(state.get('ends')) and isinstance(state.get('plan'),dict))


# ---------------------------------------------------------------- Telegram text (codes and numbers only)
def fmt_span(seconds,ru):
    seconds=max(0,int(seconds));h=seconds//3600;m=seconds%3600//60
    if h>=48:return ('%d сут %d ч'%(h//24,h%24)) if ru else ('%d d %d h'%(h//24,h%24))
    return ('%d ч %02d мин'%(h,m)) if ru else ('%d h %02d min'%(h,m))


def fmt_adv(r):
    if not r or r.get('adv') is None:return '—'
    half=(r['hi']-r['lo'])/2 if r.get('lo') is not None else None
    return '%+.0f %%'%r['adv']+(' ± %.0f %%'%half if half is not None else '')+(' [%+.0f…%+.0f %%]'%(r['lo'],r['hi']) if r.get('lo') is not None else '')


RECOMMEND_TEXT={'experimental':('оставить экспериментальные настройки','keep the experimental settings'),
                'standard':('оставить стандартные настройки','keep the standard settings'),
                'wait':('данных пока недостаточно','not enough data yet')}


def _code_line(code,lang):
    """a12-54 E1: the code as the database line (errdb.code_line); the bare code when the table is not on this machine."""
    try:
        import errdb
        return errdb.code_line(code,lang)
    except Exception:
        return code


def method_names(state):
    """a12-71 (MISC-71 item 4): every detector method of the experiment, in order. A multi-method shadow (spec 'methods',
    fix/a12-70-provider 8fee5c39) gives all of them, a single-method one [method], a curve experiment []."""
    spec=state.get('spec') if isinstance(state.get('spec'),dict) else {}
    many=spec.get('methods')
    if isinstance(many,list) and many and all(isinstance(x,str) for x in many):return list(many)
    many=state.get('methods')
    if isinstance(many,list) and len(many)>1 and all(isinstance(x,str) for x in many) and isinstance(state.get('extra'),list):return list(many)
    return [spec['method']] if isinstance(spec.get('method'),str) else []


def extra_lines(state,now,cat,ru):
    """a12-71: one line per extra method of a multi-method shadow (its own report on the same probes). Works with and without
    the multi-method runner: without extra_view() (a base before 8fee5c39) or without state['extra'] there are no such lines."""
    view=globals().get('extra_view');out=[]
    if not callable(view):return out
    for e in state.get('extra') or []:
        try:
            r=report(view(state,e),now);title=cat['metrics'][r['primary']]['title'][0 if ru else 1]
            out.append('· %s: %s%s%s'%(e['method'],title,' — преимущество: ' if ru else ' — advantage: ',fmt_adv(r['metrics'].get(r['primary']))))
        except Exception:  # noqa: BLE001 - a report line only; the message itself is always sent
            out.append('· %s: %s'%(e.get('method') if isinstance(e,dict) else '?','нет данных' if ru else 'no data'))
    return out


def telegram_text(state,rep,now,cat=None,final=False):
    cat=cat or load_catalogue()
    names=method_names(state)
    name=' + '.join(names) if names else ('curve t=%.2f'%state['spec']['curve'])
    m=rep['metrics'].get(rep['primary']);title=cat['metrics'][rep['primary']]['title']
    elapsed=min(now,state['ends'])-state['started'];left=max(0.0,state['ends']-now) if not final else 0.0
    interrupted=state['status']=='interrupted'
    rec=RECOMMEND_TEXT[rep['recommend']]
    rule=('правило: экспериментальные — только если весь интервал выше 0; стандартные — если весь ниже 0',
          'rule: experimental only if the whole interval is above 0; standard if the whole interval is below 0')
    lines=[]
    for ru,i in ((True,0),(False,1)):
        head=('Эксперимент HomenS.AI Auto VPN' if ru else 'HomenS.AI Auto VPN experiment')+': '+name
        if final:head+=(' — прерван' if interrupted else ' — завершён') if ru else (' — interrupted' if interrupted else ' — finished')
        lines+=[head,
                ('Код: ' if ru else 'Code: ')+_code_line('EXPERIMENT-FINISHED' if final else 'EXPERIMENT-PROGRESS','ru' if ru else 'en'),
                ('Начат: ' if ru else 'Started: ')+fmt_time(state['started']),
                ('Прошло: ' if ru else 'Elapsed: ')+fmt_span(elapsed,ru)+' · '+('осталось: ' if ru else 'remaining: ')+fmt_span(left,ru),
                title[i]+(' — преимущество над стандартными настройками: ' if ru else ' — advantage over the standard settings: ')+fmt_adv(m),
                ('Рекомендация: ' if ru else 'Recommendation: ')+rec[i]+' ('+rule[i]+')']
        if len(names)>1:   # a12-71: a multi-method shadow names every method; the lines above are the first one's
            lines.append(('Методы (одни и те же пробы, выше — по первому, %s): ' if ru else 'Methods (the same probes; above: the first one, %s): ')
                         %names[0]+', '.join(names))
            lines+=extra_lines(state,now,cat,ru)
        if state.get('inverted'):   # a12-65 (Nano X1): the experimental arm is the method's inverse values
            values=', '.join('%s=%s'%(k,state['science'][k]) for k in sorted(state.get('science') or {}))
            lines.append(('Обратная рука: ваша настройка уже равна методу, поэтому «экспериментальные» здесь — обратные значения: '
                          if ru else 'Inverse arm: your setting already equals the method, so «experimental» here means the inverse values: ')+values)
        if final and interrupted:lines.append('Результат частичный: эксперимент остановлен досрочно.' if ru else 'Partial result: the experiment was stopped early.')
        lines.append('')
    return '\n'.join(lines).strip()


def fmt_time(ts):
    import time as _t
    return _t.strftime('%Y-%m-%d %H:%M',_t.localtime(ts))


def telegram_due(state,now):
    """Periodic message due: the owner's period has passed since the last one (or since the start)."""
    period=state.get('telegram') or 0
    if not period or state['status'] not in ACTIVE:return False
    last=state.get('telegram_last') or state['started']
    return now-last>=period
